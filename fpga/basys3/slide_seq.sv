// slide_seq.sv: standalone slide sequencer for the Basys 3 presentation (no PC, no UART).
// btnR / btnL (debounced pulses next_p / prev_p) pick a slide; the sequencer then plays that slide's
// CSR script from a ROM built by slides/standalone.py ($readmemh). Scripts point FB0/FB1_BASE at a
// slide image stored in the QSPI flash (scanout reads it directly), load the palette, and stop or
// start rendering. It is a CSR master on the host port (top_gpu arbitrates it ahead of the UART bridge).
//
// ROM layout (32-bit words): [0] = slide count N, [1..N] = word address of each slide's script.
// LOAD_EN: after boot the ROM is reloaded from flash at ROM_FLASH ({"SLID" magic, word count, words...})
// through PORT3 reads, so editing slides needs only a flash write, no new bitstream. No magic = keep the
// built-in ROM_FILE contents.
// Script ops, op = word[31:28]; a1 / a2 are the following ROM words:
//   0 END                            slide shown, back to idle
//   1 WR      addr=[11:0], a1=data    CSR write
//   2 RMW     addr, a1=and, a2=or     CSR read, write (rd & and) | or
//   3 WAITCLR addr, a1=mask           poll until (rd & mask) == 0, or timeout ([27:12] x 4096 cycles)
//   4 SKIPCLR addr, a1=mask           if (rd & mask) == 0 skip the next [27:20] ROM words
//   5 WAITCHG addr                    poll until rd differs from its first value, or timeout ([27:12] x 4096)
//   6 RESET                           pulse core_rst, then wait for mem_ready && boot_done (2^27 cycle cap)
//   7 DELAY   [27:0] cycles
//   8 COPY    [27:12]=words, a1=src, a2=dst0, a3=dst1 (FFFFFFFF = none)
//             word-by-word through PORT3 (flash or PSRAM -> PSRAM), then PORT3_CTRL flush
`default_nettype none
module slide_seq #(
  parameter int    ROM_AW   = 11,
  parameter string ROM_FILE = "slide_rom.mem",
  parameter int    RST_CYC  = 64,
  parameter bit    LOAD_EN  = 1'b1,
  parameter logic [24:0] ROM_FLASH = 25'h0BF_0000
) (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        next_p,
  input  wire logic        prev_p,
  input  wire logic        mem_ready,
  input  wire logic        boot_done,
  // CSR master (OBI subset, same handshake as uart_csr_bridge)
  output logic             req,
  output logic             we,
  output logic [11:0]      addr,
  output logic [31:0]      wdata,
  input  wire logic        gnt,
  input  wire logic        rvalid,
  input  wire logic [31:0] rdata,
  output logic             core_rst,     // high = hold crac_top in reset (RESET op)
  output logic [7:0]       cur,          // slide on screen (valid when shown)
  output logic             shown,
  output logic             busy
);
  localparam logic [3:0] OP_END = 4'd0, OP_WR = 4'd1, OP_RMW = 4'd2, OP_WAITCLR = 4'd3,
                         OP_SKIPCLR = 4'd4, OP_WAITCHG = 4'd5, OP_RESET = 4'd6, OP_DELAY = 4'd7,
                         OP_COPY = 4'd8;
  localparam logic [11:0] P3_ADDR = 12'h080, P3_WDATA = 12'h084, P3_RDATA = 12'h088, P3_CTRL = 12'h08C;
  // COPY steps: src addr, read, dst0 addr, write, dst1 addr, write, (next word | flush)
  localparam logic [2:0] C_SA = 3'd0, C_RD = 3'd1, C_D0 = 3'd2, C_W0 = 3'd3, C_D1 = 3'd4, C_W1 = 3'd5,
                        C_FL = 3'd6;
  localparam logic [4:0] S_BOOT = 5'd0, S_CNT = 5'd1, S_IDLE = 5'd2, S_TBL = 5'd3, S_OP = 5'd4,
                         S_A1 = 5'd5, S_A2 = 5'd6, S_EXEC = 5'd7, S_REQ = 5'd8, S_RSP = 5'd9,
                         S_RST = 5'd10, S_RSTW = 5'd11, S_DLY = 5'd12, S_ROMW = 5'd13, S_A3 = 5'd14,
                         S_CPY = 5'd15, S_LD = 5'd16, S_LREQ = 5'd17, S_LRSP = 5'd18;
  localparam logic [31:0] MAGIC = 32'h534C_4944;   // "SLID"

  logic [31:0] rom [0:(1 << ROM_AW) - 1];
  initial $readmemh(ROM_FILE, rom);

  logic [ROM_AW-1:0] ra, pc;
  logic [31:0]       rq, opw, a1, a2, a3, saved, cdat;
  logic [2:0]        cstep;
  logic [15:0]       ccnt;
  logic [4:0]        st, ret;
  logic [1:0]        lstep;
  logic [ROM_AW:0]   lcnt, li;
  logic              rom_we;
  logic [ROM_AW-1:0] rom_wa;
  logic [31:0]       rom_wd;
  logic [7:0]        n, tgt;
  logic [27:0]       timer;
  logic              phase;

  always_ff @(posedge clk) begin
    if (rom_we) rom[rom_wa] <= rom_wd;
    rq <= rom[ra];
  end

  wire [3:0]  op      = opw[31:28];
  wire [27:0] tmo     = {opw[27:12], 12'd0};
  wire        t_out   = (timer == 28'd0);

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      st <= S_BOOT; ret <= S_BOOT; ra <= '0; pc <= '0; opw <= '0; a1 <= '0; a2 <= '0; saved <= '0;
      a3 <= '0; cdat <= '0; cstep <= C_SA; ccnt <= '0;
      lstep <= '0; lcnt <= '0; li <= '0; rom_we <= 1'b0; rom_wa <= '0; rom_wd <= '0;
      n <= '0; tgt <= '0; cur <= '0; shown <= 1'b0; timer <= '0; phase <= 1'b0;
      req <= 1'b0; we <= 1'b0; addr <= '0; wdata <= '0; core_rst <= 1'b0;
    end else begin
      // Buttons move the target at any time; the idle state catches up (fast presses coalesce).
      if (st != S_BOOT && st != S_CNT && n != 8'd0) begin
        if (next_p && !prev_p && tgt != n - 8'd1) tgt <= tgt + 8'd1;
        if (prev_p && !next_p && tgt != 8'd0)     tgt <= tgt - 8'd1;
      end
      if (timer != 28'd0) timer <= timer - 28'd1;
      if (req && gnt) req <= 1'b0;
      rom_we <= 1'b0;

      case (st)
        S_BOOT: if (mem_ready && boot_done) begin
                  if (LOAD_EN) begin lstep <= 2'd0; st <= S_LD; end
                  else begin ra <= '0; ret <= S_CNT; st <= S_ROMW; end
                end
        S_LD: begin                                             // ROM reload from flash via PORT3
          req <= 1'b1; st <= S_LREQ;
          if (lstep == 2'd0) begin we <= 1'b1; addr <= P3_ADDR; wdata <= {7'd0, ROM_FLASH}; end
          else begin we <= 1'b0; addr <= P3_RDATA; end
        end
        S_LREQ: if (req && gnt) st <= S_LRSP;
        S_LRSP: if (rvalid) begin
          st <= S_LD;
          case (lstep)
            2'd0: lstep <= 2'd1;
            2'd1: if (rdata == MAGIC) lstep <= 2'd2;
                  else begin ra <= '0; ret <= S_CNT; st <= S_ROMW; end      // no image: built-in ROM
            2'd2: begin
                    lstep <= 2'd3; li <= '0;
                    lcnt <= (rdata > (32'd1 << ROM_AW)) ? (ROM_AW+1)'(1 << ROM_AW) : rdata[ROM_AW:0];
                    if (rdata == 32'd0) begin ra <= '0; ret <= S_CNT; st <= S_ROMW; end
                  end
            default: begin
                    rom_we <= 1'b1; rom_wa <= li[ROM_AW-1:0]; rom_wd <= rdata; li <= li + 1'b1;
                    if (li + 1'b1 == lcnt) begin ra <= '0; ret <= S_CNT; st <= S_ROMW; end
                  end
          endcase
        end
        S_ROMW: st <= ret;                                       // one-cycle ROM read latency
        S_CNT:  begin n <= rq[7:0]; st <= S_IDLE; end
        S_IDLE: if (n != 8'd0 && (!shown || tgt != cur)) begin
                  cur <= tgt; shown <= 1'b0; ra <= ROM_AW'(tgt) + 1'b1; ret <= S_TBL; st <= S_ROMW;
                end
        S_TBL:  begin pc <= rq[ROM_AW-1:0]; ra <= rq[ROM_AW-1:0]; ret <= S_OP; st <= S_ROMW; end
        S_OP: begin
          opw <= rq; pc <= pc + 1'b1; ra <= pc + 1'b1; phase <= 1'b0;
          case (rq[31:28])
            OP_WR, OP_RMW, OP_WAITCLR, OP_SKIPCLR, OP_COPY: begin ret <= S_A1; st <= S_ROMW; end
            default:                               st <= S_EXEC;
          endcase
        end
        S_A1: begin
          a1 <= rq; pc <= pc + 1'b1; ra <= pc + 1'b1;
          if (op == OP_RMW || op == OP_COPY) begin ret <= S_A2; st <= S_ROMW; end
          else st <= S_EXEC;
        end
        S_A2: begin
          a2 <= rq; pc <= pc + 1'b1; ra <= pc + 1'b1;
          if (op == OP_COPY) begin ret <= S_A3; st <= S_ROMW; end
          else st <= S_EXEC;
        end
        S_A3: begin a3 <= rq; pc <= pc + 1'b1; ra <= pc + 1'b1; st <= S_EXEC; end
        S_EXEC: begin
          addr <= opw[11:0];
          case (op)
            OP_END:   begin shown <= 1'b1; st <= S_IDLE; end
            OP_WR:    begin req <= 1'b1; we <= 1'b1; wdata <= a1; st <= S_REQ; end
            OP_RESET: begin core_rst <= 1'b1; timer <= 28'(RST_CYC); st <= S_RST; end
            OP_DELAY: begin timer <= opw[27:0]; st <= S_DLY; end
            OP_COPY:  begin ccnt <= opw[27:12]; cstep <= (opw[27:12] == 16'd0) ? C_FL : C_SA; st <= S_CPY; end
            default:  begin                                     // reads: RMW, WAITCLR, SKIPCLR, WAITCHG
              req <= 1'b1; we <= 1'b0;
              if (!phase && (op == OP_WAITCLR || op == OP_WAITCHG)) timer <= tmo;
              st <= S_REQ;
            end
          endcase
        end
        S_CPY: begin                                            // issue the CSR access of this COPY step
          req <= 1'b1; st <= S_REQ;
          case (cstep)
            C_SA:    begin we <= 1'b1; addr <= P3_ADDR;  wdata <= a1; end
            C_RD:    begin we <= 1'b0; addr <= P3_RDATA; end
            C_D0:    begin we <= 1'b1; addr <= P3_ADDR;  wdata <= a2; end
            C_W0:    begin we <= 1'b1; addr <= P3_WDATA; wdata <= cdat; end
            C_D1:    begin we <= 1'b1; addr <= P3_ADDR;  wdata <= a3; end
            C_W1:    begin we <= 1'b1; addr <= P3_WDATA; wdata <= cdat; end
            default: begin we <= 1'b1; addr <= P3_CTRL;  wdata <= 32'd1; end
          endcase
        end
        S_REQ: if (req && gnt) st <= S_RSP;
        S_RSP: if (rvalid) begin
          st <= S_ROMW; ret <= S_OP; ra <= pc;                   // default: fetch the next op
          case (op)
            OP_COPY: if (cstep != C_FL) begin
                       st <= S_CPY;
                       case (cstep)
                         C_RD:    begin cdat <= rdata; cstep <= C_D0; end
                         C_W0:    cstep <= (a3 == 32'hFFFF_FFFF) ? C_SA : C_D1;
                         default: cstep <= cstep + 3'd1;
                       endcase
                       if (cstep == C_W1 || (cstep == C_W0 && a3 == 32'hFFFF_FFFF)) begin
                         a1 <= a1 + 32'd4; a2 <= a2 + 32'd4; a3 <= (a3 == 32'hFFFF_FFFF) ? a3 : a3 + 32'd4;
                         ccnt <= ccnt - 16'd1;
                         if (ccnt == 16'd1) cstep <= C_FL;
                         else cstep <= C_SA;
                       end
                     end
            OP_RMW: if (!phase) begin
                      phase <= 1'b1; req <= 1'b1; we <= 1'b1; wdata <= (rdata & a1) | a2; st <= S_REQ;
                    end
            OP_WAITCLR: if ((rdata & a1) != 32'd0 && !t_out) begin
                          phase <= 1'b1; st <= S_EXEC;
                        end
            OP_SKIPCLR: if ((rdata & a1) == 32'd0) begin
                          pc <= pc + ROM_AW'(opw[27:20]); ra <= pc + ROM_AW'(opw[27:20]);
                        end
            OP_WAITCHG: if (!phase) begin
                          phase <= 1'b1; saved <= rdata; st <= S_EXEC;
                        end else if (rdata == saved && !t_out) st <= S_EXEC;
            default: ;
          endcase
        end
        S_RST:  if (t_out) begin core_rst <= 1'b0; timer <= 28'h7FF_FFFF; st <= S_RSTW; end
        S_RSTW: if ((mem_ready && boot_done) || t_out) begin ra <= pc; ret <= S_OP; st <= S_ROMW; end
        S_DLY:  if (t_out) begin ra <= pc; ret <= S_OP; st <= S_ROMW; end
        default: st <= S_BOOT;
      endcase
    end

  assign busy = (st != S_IDLE);
endmodule
`default_nettype wire
