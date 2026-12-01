// tb_tinyqv.v -- cross-check the model against a controller that is known to
// work with real APS6404L chips on this Pmod: tinyQV's qspi_controller
// (github.com/MichaelBell/tinyQV, cpu/qspi_ctrl.v, Apache-2.0, commit 858986b).
// tinyQV uses QPI 0Bh reads (4 dummy cycles) and QPI 02h writes.
//
// 1. A random write/read soak on both RAMs with a scoreboard.
// 2. The model must report zero protocol/timing errors for that traffic.
// 3. The tb measures tinyQV's actual sample point S (ns after the SCK fall that
//    launched the nibble) so the run script can predict pass/fail from the
//    analytic window and compare with what the simulation did.
`timescale 1ns/1ps
`include "aps6404l_defs.vh"
`ifndef DMODE
`define DMODE 2
`endif
module tb_tinyqv #(
    parameter real TCLK = 15.625,          // core clock period; SCK = clk/2
    parameter integer CFG = 1,             // tinyQV spi_data_in[2:0] at reset: {use_neg, latency[1:0]}
    parameter real T_SCK_OUT = 0.0, parameter real T_SD_OUT = 0.0,
    parameter real T_CS_OUT = 0.0,  parameter real T_SD_IN = 0.0,
    parameter integer NTXN = 60
);
    wire [3:0] m_i;
    `include "qspi_master_bfm.vh"

    reg clk = 0, rstn = 0, sel = 0;
    always #(TCLK / 2.0) clk = ~clk;

    wire [3:0] tq_o, tq_oe; wire tq_sck, tq_fsel, tq_asel, tq_bsel;
    reg  [24:0] addr_in; reg [7:0] data_in;
    reg  start_read = 0, start_write = 0, stall_txn = 0, stop_txn = 0;
    wire [7:0] data_out; wire data_req, data_ready, busy;
    wire [3:0] tq_in = rstn ? m_i : CFG[3:0];

    qspi_controller tq (.clk(clk), .rstn(rstn),
        .spi_data_in(tq_in), .spi_data_out(tq_o), .spi_data_oe(tq_oe), .spi_clk_out(tq_sck),
        .spi_flash_select(tq_fsel), .spi_ram_a_select(tq_asel), .spi_ram_b_select(tq_bsel),
        .addr_in(addr_in), .data_in(data_in), .start_read(start_read), .start_write(start_write),
        .stall_txn(stall_txn), .stop_txn(stop_txn), .data_out(data_out), .data_req(data_req),
        .data_ready(data_ready), .busy(busy));

    qspi_pmod #(.T_SCK_OUT(T_SCK_OUT), .T_SD_OUT(T_SD_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_IN(T_SD_IN),
                .DELAY_MODE(`DMODE), .SEED(CFG * 13 + 3), .VERBOSE(1)) pmod (
        .sck  (sel ? tq_sck : m_sck),
        .cs_n (sel ? {tq_bsel, tq_asel, tq_fsel} : m_cs),
        .sd_o (sel ? tq_o  : m_o),
        .sd_oe(sel ? tq_oe : m_oe),
        .sd_i (m_i));

    // ---------------- measure tinyQV's sample point -------------------------
    realtime t_fall [0:63];
    integer  nfall, ncap; real S0, S1; reg reading;
    always @(negedge tq_sck) if (sel && (!tq_asel || !tq_bsel)) begin
        if (nfall < 64) t_fall[nfall] = $realtime; nfall = nfall + 1;
    end
    always @(posedge clk) if (sel && reading && tq.fsm_state == 5 && tq.read_cycles_count == 0) begin
        // nibble ncap was launched by SCK fall number 12 + ncap (2 cmd + 6 addr + 4 dummy)
        if (ncap == 0 && nfall > 11) S0 = $realtime - t_fall[11];
        if (ncap == 1 && nfall > 12) S1 = $realtime - t_fall[12];
        ncap = ncap + 1;
    end

    // ---------------- controller-side CE#/SCK margins (for tCSP / tCHD prediction)
    wire any_sel = !tq_asel || !tq_bsel;   // 1 while a RAM is selected
    realtime t_cs_fall, t_last_rise; reg first_r; real chd_min, csp_min;
    initial begin chd_min = 1e9; csp_min = 1e9; end
    always @(posedge any_sel) if (sel) begin t_cs_fall = $realtime; first_r = 1; end
    always @(posedge tq_sck) if (sel && any_sel) begin
        if (first_r && $realtime - t_cs_fall < csp_min) csp_min = $realtime - t_cs_fall;
        first_r = 0; t_last_rise = $realtime;
    end
    always @(negedge any_sel) if (sel && $realtime - t_last_rise < chd_min) chd_min = $realtime - t_last_rise;

    // ---------------- scoreboard over a 4 KB window of each RAM -------------
    reg [7:0] shadow [0:8191];       // [0..4095] RAM A, [4096..8191] RAM B
    reg       valid  [0:8191];
    integer i, k, n, a, ram, bad, nbytes_chk, guard;

    task tq_write(input integer ram_i, input integer off, input integer len);
        integer idx; begin
            for (idx = 0; idx < len; idx = idx + 1) wbuf[idx] = $random;
            @(negedge clk);
            addr_in = (ram_i ? 25'h1800000 : 25'h1000000) | off; data_in = wbuf[0]; start_write = 1;
            @(negedge clk); start_write = 0;
            idx = 1; guard = 0;
            while (idx <= len && guard < 10000) begin
                @(negedge clk); guard = guard + 1;
                if (data_req) begin
                    if (idx < len) data_in = wbuf[idx];
                    else stop_txn = 1;
                    idx = idx + 1;
                end
            end
            while (busy) @(negedge clk);
            stop_txn = 0;
            for (idx = 0; idx < len; idx = idx + 1) begin
                shadow[ram_i * 4096 + off + idx] = wbuf[idx]; valid[ram_i * 4096 + off + idx] = 1;
            end
        end endtask

    task tq_read(input integer ram_i, input integer off, input integer len);
        integer idx; begin
            @(negedge clk);
            addr_in = (ram_i ? 25'h1800000 : 25'h1000000) | off; start_read = 1;
            nfall = 0; ncap = 0; reading = 1;
            @(negedge clk); start_read = 0;
            idx = 0; guard = 0;
            while (idx < len && guard < 10000) begin
                @(negedge clk); guard = guard + 1;
                if (data_ready) begin
                    rbuf[idx] = data_out; idx = idx + 1;
                    if (idx == len) stop_txn = 1;
                end
            end
            while (busy) @(negedge clk);
            stop_txn = 0; reading = 0;
            for (idx = 0; idx < len; idx = idx + 1) begin
                if (valid[ram_i * 4096 + off + idx]) begin
                    nbytes_chk = nbytes_chk + 1;
                    if (rbuf[idx] !== shadow[ram_i * 4096 + off + idx]) bad = bad + 1;
                end
            end
        end endtask

    initial begin
        for (i = 0; i < 8192; i = i + 1) valid[i] = 0;
        bad = 0; nbytes_chk = 0; nfall = 0; ncap = 0; reading = 0; S0 = -1; S1 = -1;
        addr_in = 0; data_in = 0;
        // BFM puts both RAMs into QPI, as tinyQV expects
        #(150000);
        reset_seq(1, 0); reset_seq(2, 0);
        spi_cmd(1, 8'h35); spi_cmd(2, 8'h35);
        // tinyQV reset with the latency config on spi_data_in
        repeat (4) @(posedge clk);
        sel = 1; @(negedge clk); rstn = 0; repeat (3) @(posedge clk); @(negedge clk); rstn = 1;
        repeat (4) @(posedge clk);
        // soak: random bursts, including ones that cross 0x3FF -> 0x400
        for (k = 0; k < NTXN; k = k + 1) begin
            ram = $random & 1;
            n   = 1 + ({$random} % 24);
            a   = (k % 4 == 0) ? (1024 - n / 2) : ({$random} % (4096 - 32));
            tq_write(ram, a, n);
            tq_read(ram, a, n);
            a   = {$random} % (4096 - 32);                 // and an unrelated read
            tq_read(ram, a, 1 + ({$random} % 16));
        end
        $display("RESULT bad=%0d checked=%0d model_errors=%0d tchd_errs=%0d tcsp_errs=%0d S0=%0.3f S1=%0.3f CHD=%0.3f CSP=%0.3f",
                 bad, nbytes_chk, pmod.ram_a.err_total + pmod.ram_b.err_total,
                 pmod.ram_a.errc[`E_TCHD] + pmod.ram_b.errc[`E_TCHD], pmod.ram_a.errc[`E_TCSP] + pmod.ram_b.errc[`E_TCSP],
                 S0, S1, chd_min, csp_min);
        $finish;
    end
endmodule
