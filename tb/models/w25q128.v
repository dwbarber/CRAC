// w25q128.v: behavioural W25Q128JV model for CS0 of the QSPI Pmod (simulation only).
// Replaces picorv32 spiflash.v, which doesn't match this part: its EBh uses 8 dummy clocks
// (W25Q128JV: 4), and it has no 9Fh / 05h / 35h / 0Bh and needs ABh first
// (DECISIONS.md 2026-11-25).
// Commands (W25Q128JV datasheet): 9F JEDEC ID (EF 40 18), 05 SR1 (bit 1 = WEL), 35 SR2, 06 WREN,
// 31 write SR2, 66/99 reset, AB release power-down, 03 read, 0B fast read (8 dummy),
// EB fast read quad I/O (QE=1 only: addr + M7-0 in quad, 4 dummy clocks, quad data),
// 20 sector erase (4 KB, WEL), 02 page program (WEL; NOR: bits only clear; wraps in the
// 256 B page). Erase/program complete instantly (BUSY always 0); WEL clears at CS# rise.
// Programming without WEL counts as an error.
// Timing: data launches T_V ns after each SCK fall (tCLQV 6 ns); inputs are sampled on the
// rise. err_total counts protocol misuse: unknown op, EB with QE=0, X on inputs, overlap.
`timescale 1ns/1ps
module w25q128 #(
    parameter         INIT_FILE = "",
    parameter integer MEM_BYTES = 1 << 20,     // modelled size (address wraps), keep sims small
    parameter         QE        = 1'b0,        // factory SR2.QE (depends on the part suffix)
    parameter real    T_V       = 6.0,
    parameter integer VERBOSE   = 1
)(
    input  wire       cs_n,
    input  wire       sck,
    inout  wire [3:0] io
);
    reg [7:0] mem [0:MEM_BYTES-1];
    integer i;
    initial begin
        for (i = 0; i < MEM_BYTES; i = i + 1) mem[i] = 8'hFF;
        if (INIT_FILE != "") $readmemh(INIT_FILE, mem);
    end

    reg  [7:0]  sr1, sr2;
    reg         wel;
    integer     err_total, n_cmds;
    initial begin sr1 = 8'h00; sr2 = {6'b0, QE, 1'b0}; wel = 0; err_total = 0; n_cmds = 0; end

    localparam ST_CMD = 0, ST_ADDR = 1, ST_MODE = 2, ST_DUMMY = 3, ST_OUT = 4, ST_IN = 5, ST_DONE = 6, ST_PROG = 7;
    integer st, cnt;
    reg [7:0]  cmd, inb, outb;
    reg [23:0] addr;
    reg        quad;               // address/data phases in quad
    reg [3:0]  drv, doe;
    reg [47:0] idsr;

    assign io[0] = doe[0] ? drv[0] : 1'bz;
    assign io[1] = doe[1] ? drv[1] : 1'bz;
    assign io[2] = doe[2] ? drv[2] : 1'bz;
    assign io[3] = doe[3] ? drv[3] : 1'bz;

    task error(input [8*64-1:0] msg);
        begin
            err_total = err_total + 1;
            if (VERBOSE) $display("[%0.3f ns] w25q128 ERROR: %0s", $realtime, msg);
        end
    endtask

    always @(negedge cs_n) begin
        st = ST_CMD; cnt = 0; quad = 0; inb = 0;
    end
    integer e;
    always @(posedge cs_n) begin
        doe <= #(T_V) 4'h0;
        if (cmd == 8'h20 && st == ST_DONE && wel) begin
            for (e = 0; e < 4096; e = e + 1) mem[((addr & 24'hFFF000) + e) % MEM_BYTES] = 8'hFF;
            wel = 0;
        end
        if (cmd == 8'h02 && st == ST_PROG) wel = 0;
    end
    initial doe = 4'h0;

    function [7:0] rd(input [23:0] a); rd = mem[a % MEM_BYTES]; endfunction

    // ---------------------------------------------------------------- sample on rise
    always @(posedge sck) if (cs_n === 1'b0) begin
        case (st)
        ST_CMD: begin
            if (io[0] !== 1'b0 && io[0] !== 1'b1) error("X on IO0 during command");
            inb = {inb[6:0], io[0]}; cnt = cnt + 1;
            if (cnt == 8) begin
                cmd = inb; cnt = 0; n_cmds = n_cmds + 1;
                case (cmd)
                8'h9F: begin st = ST_OUT; idsr = {24'hEF4018, 24'hEF4018}; end
                8'h05: st = ST_OUT;
                8'h35: st = ST_OUT;
                8'h06: begin wel = 1; st = ST_DONE; end
                8'h31: st = ST_IN;
                8'h66, 8'h99, 8'hAB: st = ST_DONE;
                8'h03, 8'h0B: begin st = ST_ADDR; quad = 0; end
                8'h20, 8'h02: begin
                    if (!wel) error("erase/program without WREN");
                    st = ST_ADDR; quad = 0;
                end
                8'hEB: begin
                    if (!sr2[1]) begin error("EBh with SR2.QE = 0"); st = ST_DONE; end
                    else begin st = ST_ADDR; quad = 1; end
                end
                default: begin error("unsupported opcode"); st = ST_DONE; end
                endcase
            end
        end
        ST_ADDR: begin
            if (quad) begin addr = {addr[19:0], io}; cnt = cnt + 1; end
            else      begin addr = {addr[22:0], io[0]}; cnt = cnt + 1; end
            if (cnt == (quad ? 6 : 24)) begin
                cnt = 0;
                if (cmd == 8'hEB)      st = ST_MODE;
                else if (cmd == 8'h0B) st = ST_DUMMY;
                else if (cmd == 8'h20) st = ST_DONE;
                else if (cmd == 8'h02) begin st = ST_PROG; inb = 0; end
                else                   st = ST_OUT;
            end
        end
        ST_MODE: begin
            cnt = cnt + 1;
            if (cnt == 2) begin cnt = 0; st = ST_DUMMY; end
        end
        ST_DUMMY: begin
            cnt = cnt + 1;
            if (cnt == ((cmd == 8'hEB) ? 4 : 8)) begin cnt = 0; st = ST_OUT; end
        end
        ST_PROG: begin
            inb = {inb[6:0], io[0]}; cnt = cnt + 1;
            if (cnt == 8) begin
                cnt = 0;
                if (wel) mem[addr % MEM_BYTES] = mem[addr % MEM_BYTES] & inb;
                addr = {addr[23:8], addr[7:0] + 8'd1};           // wrap inside the 256 B page
            end
        end
        ST_IN: begin
            inb = {inb[6:0], io[0]}; cnt = cnt + 1;
            if (cnt == 8) begin
                if (cmd == 8'h31 && wel) begin sr2 = inb; wel = 0; end
                st = ST_DONE;
            end
        end
        default: ;
        endcase
    end

    // ---------------------------------------------------------------- launch on fall
    reg [3:0] nv;
    integer   bpos;
    always @(negedge sck) if (cs_n === 1'b0 && st == ST_OUT) begin
        if (cnt == 0) begin
            bpos = 0;
            case (cmd)
            8'h9F:   begin outb = idsr[47:40]; idsr = {idsr[39:0], idsr[47:40]}; end
            8'h05:   outb = {sr1[7:2], wel, 1'b0};
            8'h35:   outb = sr2;
            default: begin outb = rd(addr); addr = addr + 1; end
            endcase
        end
        if (quad) begin
            nv = (bpos == 0) ? outb[7:4] : outb[3:0];
            bpos = bpos + 4; cnt = cnt + 1;
            doe <= #(T_V) 4'hF;
        end else begin
            nv = {2'b00, outb[7 - bpos], 1'b0};
            bpos = bpos + 1; cnt = cnt + 1;
            doe <= #(T_V) 4'b0010;
        end
        drv <= #(T_V) nv;
        if (bpos == 8) cnt = 0;
    end
endmodule
