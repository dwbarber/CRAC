// tb_window.v -- sweep the read sample point S (ns after the controller's
// internal SCK fall) across a whole SCK period and record where QPI EBh reads
// return correct data. The passing span is the model's capture window; the
// run script compares it with tools/qspi_timing.py.
`timescale 1ns/1ps
`include "aps6404l_defs.vh"
`ifndef DMODE
`define DMODE 0
`endif
`ifndef IMODE
`define IMODE 0
`endif
module tb_window #(
    parameter real P = 40.0,          // SCK period
    parameter real T_SCK_OUT = 0.0, parameter real T_SD_OUT = 0.0,
    parameter real T_CS_OUT = 0.0,  parameter real T_SD_IN = 0.0,
    parameter real STEP = 0.25
);
    wire [3:0] m_i;
    `include "qspi_master_bfm.vh"
    qspi_pmod #(.T_SCK_OUT(T_SCK_OUT), .T_SD_OUT(T_SD_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_IN(T_SD_IN),
                .DELAY_MODE(`DMODE), .INVALID_MODE(`IMODE), .SEED(5), .VERBOSE(1)) pmod (
        .sck(m_sck), .cs_n(m_cs), .sd_o(m_o), .sd_oe(m_oe), .sd_i(m_i));

    integer k, j, nbad, first_pass, last_pass, in_win, nwin;
    real S;
    initial begin
        #(150000);
        reset_seq(1, 0);
        spi_cmd(1, 8'h35);
        for (j = 0; j < 32; j = j + 1) wbuf[j] = (j * 73 + 29) ^ (j >> 1);   // every nibble value, both edges
        qpi_write(1, 24'h000100, 32, P);
        first_pass = -1; last_pass = -1; in_win = 0; nwin = 0;
        for (k = 0; STEP * k + STEP / 2 < P + 40.0; k = k + 1) begin
            S = STEP * k + STEP / 2;                // off-grid: never ties with an edge
            qpi_read(1, 24'h000100, 32, P, S);
            nbad = 0;
            for (j = 0; j < 32; j = j + 1) if (rbuf[j] !== wbuf[j]) nbad = nbad + 1;
            if (nbad == 0) begin
                if (!in_win) begin nwin = nwin + 1; if (first_pass < 0) first_pass = k; end
                in_win = 1; last_pass = k;
            end else in_win = 0;
        end
        if (first_pass < 0) $display("WINDOW none");
        else $display("WINDOW %0.4f %0.4f %0d", STEP * first_pass + STEP / 2, STEP * last_pass + STEP / 2, nwin);
        $display("ERRORS %0d", pmod.ram_a.err_total + pmod.ram_b.err_total);
        $finish;
    end
endmodule
