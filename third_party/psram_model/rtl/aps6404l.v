// ============================================================================
// aps6404l.v -- timing-accurate behavioral model of the AP Memory APS6404L-3SQR
//               64 Mbit (8 MB) SPI/QPI PSRAM, as used on the Tiny Tapeout
//               QSPI Pmod (github.com/mole99/qspi-pmod).
//
// Simulation only (not synthesizable). Verilog-2005; tested with Icarus 12.
// Timing numbers: APS6404L-3SQR datasheet rev 2.3 (2020-04-30), Table 10.
//
// HOW THE READ DELAY IS MODELLED
//   The datasheet gives a *range*, not a single delay: after each SCK falling
//   edge the old data is held for at least tKOH (1.5 ns) and the new data is
//   valid no later than tACLK (2.0 .. 5.5 ns). Between those two points the
//   line is undefined. The model drives exactly that:
//
//      SCK fall ──┬── +tKOH ──────────── +tACLK ─────────────── next fall
//      SIO        │ old data │  INVALID (X)  │  new data  ...
//
//   A controller that samples inside the invalid window reads X (or, with
//   INVALID_MODE=1/2, wrong-but-defined bits for 2-state simulators, e.g.
//   VL 5), so a bad sample point fails deterministically instead of
//   passing by luck. tACLK itself is the max (DELAY_MODE=0), the min (1), or
//   drawn uniformly per edge from [min,max] (2).
//
//   Board / FPGA I/O delays are NOT in this file; they are added per net by
//   qspi_pmod.v so the model's pins are the chip's pins.
//
// CHECKERS (count into errc[], see aps6404l_defs.vh)
//   power-up tPU, mandatory reset (66h->99h), tRST, tCEM, tCPH, tCSP, tCHD,
//   input setup/hold tSP/tHD, SCK period per command, SCK duty cycle,
//   bad / wrong-mode opcodes, bus contention, X on inputs, page crossing,
//   partial write bytes.
// ============================================================================
`timescale 1ns/1ps
`include "aps6404l_defs.vh"

module aps6404l #(
    parameter        NAME          = "psram",
    // --- output timing (ns) ---
    parameter real   T_ACLK_MIN    = 2.0,     // CLK fall -> output valid, min
    parameter real   T_ACLK_MAX    = 5.5,     // CLK fall -> output valid, max
    parameter real   T_KOH         = 1.5,     // output hold after CLK fall, min
    parameter real   T_HZ          = 5.5,     // CE# high -> output Hi-Z, max
    // --- input / control timing (ns) ---
    parameter real   T_CEM         = 8000.0,  // CE# low max (standard grade; 4000 for X grade)
    parameter real   T_CPH         = 18.0,    // CE# high between bursts, min
    parameter real   T_CSP         = 2.5,     // CE# fall -> first CLK rise, min
    parameter real   T_CHD         = 3.0,     // last CLK rise -> CE# rise, min
    parameter real   T_SP          = 2.0,     // input setup to CLK rise, min
    parameter real   T_HD          = 2.0,     // input hold after CLK rise, min
    parameter real   T_RST         = 50.0,    // end of reset -> next command, min
    parameter real   T_PU          = 150000.0,// power-up to first (reset) command, min
    // --- clock period limits (ns) ---
    parameter real   T_CLK_03      = 30.3,    // SPI Read 03h / Read ID 9Fh (33 MHz)
    parameter real   T_CLK_0B_QPI  = 15.1,    // QPI Fast Read 0Bh (66 MHz)
    parameter real   T_CLK_FAST    = 9.17,    // everything else at VDD 3.3 V (109 MHz)
    parameter real   T_CLK_CROSS   = 11.9,    // linear burst that crosses a page (84 MHz)
    // --- behaviour knobs ---
    parameter integer DELAY_MODE   = 2,       // tACLK: 0=max, 1=min, 2=random per edge
    parameter integer INVALID_MODE = 0,       // invalid window: 0=X, 1=~new data, 2=random bits
    parameter integer SEED         = 1,
    parameter integer MAX_PAGE_CROSS = 1,     // datasheet: a linear burst may cross a 1 KB page once
    parameter integer CORRUPT_ON_TCEM = 1,    // on tCEM violation, X out the burst's bytes
    parameter integer CHECK_PU     = 1,
    parameter integer VERBOSE      = 1,       // 0 quiet, 1 errors, 2 + command trace
    parameter integer STOP_ON_ERROR = 0,
    parameter [7:0]  MFID          = 8'h0D,   // Read ID: manufacturer ID (check datasheet sec. Read ID)
    parameter [7:0]  KGD           = 8'h5D,   // Read ID: known-good-die = PASS (datasheet Table 4)
    parameter        INIT_FILE     = ""
)(
    input        ce_n,
    input        sclk,
    inout  [3:0] sio          // sio[0]=SI, sio[1]=SO, sio[3:2]=SIO2/3
);
    localparam MEM_BYTES = 1 << 23;

    // ------------------------------------------------------------------ state
    localparam ST_IDLE = 0, ST_CMD = 1, ST_ADDR = 2, ST_WAIT = 3,
               ST_RD = 4, ST_WR = 5, ST_DONE = 6, ST_ID = 7;

    reg [7:0]  mem [0:MEM_BYTES-1];
    integer    errc [0:`E_NCLASSES-1];
    integer    err_total, warn_total, n_cmds;

    reg        qpi, wrap32, reset_done, rst_en;
    reg        pend_qpi, pend_spi, pend_reset, pend_wrap;
    integer    state, cnt, wait_n, wait_left, bitpos, page_cross;
    reg [7:0]  cmd, curbyte, wbyte;
    reg [23:0] addr;
    reg        addr_quad, data_quad, is_write;
    reg [63:0] idbits;
    real       tclk_min, min_period;
    integer    burst_start;                 // first byte address of this burst (for tCEM corruption)
    integer    burst_len;

    // timing bookkeeping
    realtime   t_ce_fall, t_ce_rise, t_rise, t_fall, t_rst;
    realtime   t_chg [0:3];
    reg        seen_ce_rise, first_rise, seen_rise, seen_fall, rst_valid;
    reg [3:0]  in_lines, last_in_lines;
    reg [3:0]  sio_prev;

    // output drive
    reg [3:0]  dout, doe;
    reg        drive_ok;
    integer    seed;
    genvar     gi;
    generate for (gi = 0; gi < 4; gi = gi + 1) begin : g_drv
        assign sio[gi] = (doe[gi] && drive_ok) ? dout[gi] : 1'bz;
    end endgenerate

    integer i;
    initial begin
        for (i = 0; i < `E_NCLASSES; i = i + 1) errc[i] = 0;
        err_total = 0; warn_total = 0; n_cmds = 0;
        qpi = 0; wrap32 = 0; reset_done = 0; rst_en = 0;
        pend_qpi = 0; pend_spi = 0; pend_reset = 0; pend_wrap = 0;
        state = ST_IDLE; dout = 4'b0; doe = 4'b0; drive_ok = 0;
        seen_ce_rise = 0; seen_rise = 0; seen_fall = 0; rst_valid = 0;
        last_in_lines = 0; in_lines = 0; sio_prev = 4'bzzzz;
        for (i = 0; i < 4; i = i + 1) t_chg[i] = 0;
        seed = SEED;
        if (INIT_FILE != "") $readmemh(INIT_FILE, mem);
    end

    // ---------------------------------------------------------------- helpers
    task error(input integer cls, input [8*96-1:0] msg);
        begin
            errc[cls] = errc[cls] + 1;
            err_total = err_total + 1;
            if (VERBOSE >= 1)
                $display("[%0.3f ns] %0s ERROR(%0d): %0s", $realtime, NAME, cls, msg);
            if (STOP_ON_ERROR) $stop;
        end
    endtask

    task warn(input [8*96-1:0] msg);
        begin
            warn_total = warn_total + 1;
            if (VERBOSE >= 1) $display("[%0.3f ns] %0s warning: %0s", $realtime, NAME, msg);
        end
    endtask

    function real pick_aclk(input integer dummy);
        begin
            case (DELAY_MODE)
                0: pick_aclk = T_ACLK_MAX;
                1: pick_aclk = T_ACLK_MIN;
                default: pick_aclk = T_ACLK_MIN +
                    (T_ACLK_MAX - T_ACLK_MIN) * ($dist_uniform(seed, 0, 1000) / 1000.0);
            endcase
        end
    endfunction

    function [3:0] invalid_of(input [3:0] v);
        begin
            case (INVALID_MODE)
                0: invalid_of = 4'bxxxx;
                1: invalid_of = ~v;
                default: invalid_of = $random(seed);
            endcase
        end
    endfunction

    // next burst address, with wrap32 and page-crossing bookkeeping
    task advance_addr;
        begin
            if (wrap32) addr = {addr[23:5], addr[4:0] + 5'd1};
            else begin
                if (addr[9:0] == 10'h3FF) begin
                    page_cross = page_cross + 1;
                    if (page_cross > MAX_PAGE_CROSS)
                        error(`E_PAGE, "linear burst crossed a 1 KB page boundary more than allowed");
                    if (min_period < T_CLK_CROSS - 1e-6)
                        error(`E_PAGE, "page boundary crossed with SCK faster than 84 MHz");
                end
                addr = addr + 24'd1;
            end
            addr[23] = 1'b0;                       // 8 MB device: A23 ignored
            burst_len = burst_len + 1;
        end
    endtask

    // -------------------------------------------------------- CE# falling edge
    always @(negedge ce_n) begin
        if (ce_n === 1'b0) begin
            if (CHECK_PU && $realtime < T_PU)
                error(`E_PU, "CE# asserted before tPU (150 us) after power-up");
            if (seen_ce_rise && ($realtime - t_ce_rise) < T_CPH - 1e-6)
                error(`E_TCPH, "CE# high time < tCPH");
            if (rst_valid && ($realtime - t_rst) < T_RST - 1e-6)
                error(`E_TRST, "command issued < tRST after reset");
            if (sclk !== 1'b0)
                warn("SCK not low when CE# fell (model assumes SPI mode 0)");
            t_ce_fall  = $realtime;
            state      = ST_CMD;
            cnt        = 0;
            cmd        = 8'h00;
            first_rise = 1;
            doe        = 4'b0000;
            drive_ok   = 1;
            page_cross = 0;
            min_period = 1.0e9;
            tclk_min   = T_CLK_FAST;
            in_lines   = qpi ? 4'hF : 4'h1;
            last_in_lines = 4'h0;
            seen_rise  = 0;
            seen_fall  = 0;
            burst_len  = 0;
        end else if (ce_n !== 1'b1) begin
            error(`E_XIN, "CE# is X/Z");
        end
    end

    // --------------------------------------------------------- CE# rising edge
    always @(posedge ce_n) begin
        if (state != ST_IDLE) begin
            if (($realtime - t_ce_fall) > T_CEM + 1e-6) begin
                error(`E_TCEM, "CE# low longer than tCEM -- refresh starved");
                if (CORRUPT_ON_TCEM && (state == ST_RD || state == ST_WR)) begin
                    // Data in this burst is not guaranteed: poison it so soak tests see it.
                    for (i = 0; i < burst_len; i = i + 1)
                        mem[(burst_start + i) % MEM_BYTES] = 8'hxx;
                end
            end
            if (seen_rise && ($realtime - t_rise) < T_CHD - 1e-6)
                error(`E_TCHD, "CE# rose < tCHD after last SCK rise");
            if (state == ST_WR && bitpos != 0)
                error(`E_PARTIAL, "CE# rose in the middle of a write byte (byte discarded)");
            if (state == ST_CMD && cnt != 0)
                warn("CE# rose in the middle of a command");
            // commands that take effect at CE# rise
            if (pend_qpi)  begin qpi = 1; if (VERBOSE >= 2) $display("%0s: -> QPI", NAME); end
            if (pend_spi)  begin qpi = 0; if (VERBOSE >= 2) $display("%0s: -> SPI", NAME); end
            if (pend_wrap) wrap32 = ~wrap32;
            if (pend_reset) begin
                qpi = 0; wrap32 = 0; reset_done = 1; rst_valid = 1; t_rst = $realtime;
                if (VERBOSE >= 2) $display("%0s: reset done", NAME);
            end
            pend_qpi = 0; pend_spi = 0; pend_wrap = 0; pend_reset = 0;
        end
        state        = ST_IDLE;
        t_ce_rise    = $realtime;
        seen_ce_rise = 1;
        dout         = invalid_of(dout);   // data no longer guaranteed ...
        #(T_HZ);                           // ... and Hi-Z by tHZ
        if (ce_n === 1'b1) drive_ok = 0;
    end

    // -------------------------------------------- input change -> setup / hold
    always @(sio) begin
        for (i = 0; i < 4; i = i + 1) begin
            if (sio[i] !== sio_prev[i]) begin
                t_chg[i] = $realtime;
                if (ce_n === 1'b0 && seen_rise && last_in_lines[i] && !(doe[i] && drive_ok)
                    && ($realtime - t_rise) < T_HD - 1e-6)
                    error(`E_HOLD, "input changed < tHD after SCK rise");
            end
        end
        sio_prev = sio;
    end

    // ----------------------------------------------------------- decode opcode
    task decode;
        begin
            n_cmds = n_cmds + 1;
            if (VERBOSE >= 2) $display("[%0.3f ns] %0s: cmd %02h (%0s)", $realtime, NAME, cmd, qpi ? "QPI" : "SPI");
            if (!reset_done && cmd != 8'h66 && cmd != 8'h99)
                error(`E_NORESET, "command before the mandatory power-up reset (66h,99h)");
            if (cmd != 8'h99 && cmd != 8'h66) rst_en = 0;
            addr_quad = qpi; data_quad = qpi; is_write = 0; wait_n = 0;
            cnt = 0; addr = 0;
            state = ST_ADDR;
            case (cmd)
                8'h03: begin
                    if (qpi) begin error(`E_BADCMD, "03h is SPI-only"); state = ST_DONE; end
                    tclk_min = T_CLK_03;
                end
                8'h0B: begin wait_n = qpi ? 4 : 8; tclk_min = qpi ? T_CLK_0B_QPI : T_CLK_FAST; end
                8'hEB: begin wait_n = 6; addr_quad = 1; data_quad = 1; tclk_min = T_CLK_FAST; end
                8'h02: begin is_write = 1; tclk_min = T_CLK_FAST; end
                8'h38: begin is_write = 1; addr_quad = 1; data_quad = 1; tclk_min = T_CLK_FAST; end
                8'h9F: begin
                    if (qpi) begin error(`E_BADCMD, "9Fh Read ID is SPI-only"); state = ST_DONE; end
                    tclk_min = T_CLK_03;
                end
                8'h35: begin
                    if (qpi) error(`E_BADCMD, "35h Enter Quad is SPI-only"); else pend_qpi = 1;
                    state = ST_DONE;
                end
                8'hF5: begin
                    if (!qpi) error(`E_BADCMD, "F5h Exit Quad is QPI-only"); else pend_spi = 1;
                    state = ST_DONE;
                end
                8'h66: begin rst_en = 1; state = ST_DONE; end
                8'h99: begin
                    if (rst_en) pend_reset = 1;
                    else error(`E_RSTSEQ, "99h Reset not immediately preceded by 66h Reset Enable");
                    rst_en = 0; state = ST_DONE;
                end
                8'hC0: begin pend_wrap = 1; state = ST_DONE; end
                default: begin error(`E_BADCMD, "unknown opcode"); state = ST_DONE; end
            endcase
        end
    endtask

    task enter_data_phase;
        begin
            bitpos = 0;
            burst_start = addr;
            burst_len = 0;
            if (cmd == 8'h9F) begin
                state = ST_ID;
                idbits = {MFID, KGD, 48'h0A5A_5A5A_5A5A};   // EID content is die-specific
            end else if (is_write) state = ST_WR;
            else if (wait_n == 0) state = ST_RD;
            else begin state = ST_WAIT; wait_left = wait_n; end
        end
    endtask

    // ---------------------------------------------------------- SCK rising edge
    always @(posedge sclk) begin
        if (ce_n === 1'b0 && state != ST_IDLE) begin
            // clock timing
            if (first_rise) begin
                if (($realtime - t_ce_fall) < T_CSP - 1e-6) error(`E_TCSP, "SCK rise < tCSP after CE# fall");
            end else begin
                if (($realtime - t_rise) < min_period) min_period = $realtime - t_rise;
                if (($realtime - t_rise) < tclk_min - 1e-6) error(`E_TCLK, "SCK period below the limit for this command");
            end
            if (seen_fall && ($realtime - t_fall) < 0.45 * T_CLK_FAST - 1e-6)
                error(`E_WIDTH, "SCK low phase < 0.45 x tCLK(min)");
            // setup + X checks on the lines that are inputs this cycle
            for (i = 0; i < 4; i = i + 1) if (in_lines[i]) begin
                if (sio[i] !== 1'b0 && sio[i] !== 1'b1) error(`E_XIN, "X/Z sampled on an input line");
                else if (($realtime - t_chg[i]) < T_SP - 1e-6) error(`E_SETUP, "input changed < tSP before SCK rise");
            end
            // contention: lines we drive must read back what we drive
            if (state == ST_RD || state == ST_ID)
                for (i = 0; i < 4; i = i + 1)
                    if (doe[i] && drive_ok && (dout[i] === 1'b0 || dout[i] === 1'b1) && sio[i] !== dout[i])
                        error(`E_CONTEND, "bus contention: a line driven by the PSRAM reads back wrong");
            first_rise = 0; seen_rise = 1; t_rise = $realtime;
            last_in_lines = in_lines;

            // protocol
            case (state)
                ST_CMD: begin
                    if (qpi) begin cmd = {cmd[3:0], sio}; cnt = cnt + 4; end
                    else     begin cmd = {cmd[6:0], sio[0]}; cnt = cnt + 1; end
                    if (cnt == 8) decode;
                end
                ST_ADDR: begin
                    if (addr_quad) begin addr = {addr[19:0], sio}; cnt = cnt + 4; end
                    else           begin addr = {addr[22:0], sio[0]}; cnt = cnt + 1; end
                    if (cnt == 24) begin addr[23] = 1'b0; enter_data_phase; end
                end
                ST_WAIT: begin
                    wait_left = wait_left - 1;
                    if (wait_left == 0) state = ST_RD;
                end
                ST_WR: begin
                    if (data_quad) begin wbyte = {wbyte[3:0], sio}; bitpos = bitpos + 4; end
                    else           begin wbyte = {wbyte[6:0], sio[0]}; bitpos = bitpos + 1; end
                    if (bitpos == 8) begin
                        mem[addr] = wbyte; bitpos = 0;
                        advance_addr;
                    end
                end
                ST_DONE: begin
                    if (cnt == 0) warn("extra SCK cycles after a single-byte command");
                    cnt = cnt + 1;
                end
                default: ;
            endcase
            // which lines are inputs on the NEXT rising edge
            case (state)
                ST_CMD:  in_lines = qpi ? 4'hF : 4'h1;
                ST_ADDR: in_lines = addr_quad ? 4'hF : 4'h1;
                ST_WR:   in_lines = data_quad ? 4'hF : 4'h1;
                default: in_lines = 4'h0;
            endcase
        end else if (ce_n === 1'b0 && sclk !== 1'b1) begin
            error(`E_XIN, "SCK is X/Z while selected");
        end
    end

    // ------------------------------------------------- SCK falling edge: launch
    real    taclk;
    reg [3:0] nv;
    always @(negedge sclk) begin
        if (ce_n === 1'b0 && state != ST_IDLE) begin
            if (seen_rise && ($realtime - t_rise) < 0.45 * T_CLK_FAST - 1e-6)
                error(`E_WIDTH, "SCK high phase < 0.45 x tCLK(min)");
            seen_fall = 1; t_fall = $realtime;
            if (state == ST_RD || state == ST_ID) begin
                if (state == ST_ID) begin
                    nv = {2'b00, idbits[63], 1'b0};
                    idbits = {idbits[62:0], 1'b0};
                end else begin
                    if (bitpos == 0) curbyte = mem[addr];
                    if (data_quad) begin
                        nv = (bitpos == 0) ? curbyte[7:4] : curbyte[3:0];
                        bitpos = bitpos + 4;
                    end else begin
                        nv = {2'b00, curbyte[7 - bitpos], 1'b0};
                        bitpos = bitpos + 1;
                    end
                    if (bitpos == 8) begin bitpos = 0; advance_addr; end
                end
                taclk = pick_aclk(0);
                doe  <= #(T_KOH) (data_quad && state != ST_ID) ? 4'hF : 4'b0010;
                dout <= #(T_KOH) invalid_of(nv);
                dout <= #(taclk) nv;
            end
        end
    end

    // ------------------------------------------------------------ end report
    task report;
        begin
            $display("%0s: %0d commands, %0d errors, %0d warnings", NAME, n_cmds, err_total, warn_total);
        end
    endtask
endmodule
