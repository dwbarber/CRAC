// ovl_pix.sv: pixel-domain overlay plane, aligned with pix_out stage 0 (OVERLAY_EN).
// Pops one overlay byte per 4 (2 bpp) or 8 (1 bpp) source pixels inside the row window, with the
// pix_out miss-debt / blanking-drain realignment (a slot that finds debt outstanding shows the key). OVL_REPLAY=1 reads the FIFO on even VGA
// lines only and replays the row on the odd line from a shift-only RB-byte register.
// Outputs opq1/oidx1 are registered and line up with pix_out stage 1 (pal_idx).
`default_nettype none
module ovl_pix #(
  parameter int OVL_BPP    = 2,
  parameter bit OVL_REPLAY = 1'b1
) (
  input  wire logic       clk,
  input  wire logic       rst_n,
  // pix_out stage-0 taps
  input  wire logic [9:0] hc,
  input  wire logic [9:0] vc,
  input  wire logic       active0,
  input  wire logic       armed,
  input  wire logic       drain,
  input  wire logic       test_pattern,
  // Frame shadow (synchronised, quasi-static)
  input  wire logic       cfg_en,
  input  wire logic [1:0] cfg_key,
  input  wire logic [15:0] cfg_map,
  input  wire logic [7:0] cfg_y0,
  input  wire logic [7:0] cfg_yend,
  // Overlay FIFO read side
  input  wire logic [7:0] fifo_rdata,
  input  wire logic       fifo_empty,
  output logic            fifo_rd_en,
  // Stage 1
  output logic            opq1,
  output logic [3:0]      oidx1,
  output logic            miss_pulse,
  output logic            drain_q
);
  localparam int RB = 40 * OVL_BPP;
  localparam int S  = (OVL_BPP == 2) ? 2 : 3;

  logic [8:0] y;
  logic       in_win, on0, slot, need, need_line;
  assign y         = vc[9:1];
  assign in_win    = (y >= {1'b0, cfg_y0}) && (y < {1'b0, cfg_yend});
  assign on0       = armed && cfg_en && active0 && in_win;
  assign slot      = on0 && (hc[S:0] == '0);
  assign need_line = OVL_REPLAY ? !vc[0] : 1'b1;
  assign need      = slot && need_line;

  // A need slot with debt outstanding is a miss too: its pop discards a late byte owed to an
  // earlier slot, so every overlay byte shows either its own value or the key (never a shifted one).
  logic [7:0] debt;
  logic       stale, miss;
  assign stale      = (debt != 8'd0);
  assign miss       = need && (fifo_empty || stale);
  assign fifo_rd_en = !fifo_empty && (need || stale || drain);

  logic [7:0] keyfill, fbyte, sr_out, byte_in, cur, b;
  assign keyfill = (OVL_BPP == 2) ? {4{cfg_key}} : {8{cfg_key[0]}};
  assign fbyte   = (fifo_empty || stale) ? keyfill : fifo_rdata;

  generate if (OVL_REPLAY) begin : g_sr
    // Shift-only replay line: shift in the FIFO byte on even lines, rotate on odd lines
    logic [8*RB-1:0] sr;
    always_ff @(posedge clk)
      if (slot) sr <= {sr[8*RB-9:0], byte_in};
    assign sr_out  = sr[8*RB-1 -: 8];
    assign byte_in = need_line ? fbyte : sr_out;
  end else begin : g_nosr
    assign sr_out  = 8'd0;
    assign byte_in = fbyte;
    logic unused_sr;
    assign unused_sr = ^sr_out;
  end endgenerate

  assign b = slot ? byte_in : cur;

  logic [1:0] v;
  logic       opq;
  generate if (OVL_BPP == 2) begin : g_v2
    always @(*) begin
      case (hc[2:1])
        2'd0: v = b[1:0];
        2'd1: v = b[3:2];
        2'd2: v = b[5:4];
        default: v = b[7:6];
      endcase
    end
    assign opq = (v != cfg_key);
  end else begin : g_v1
    assign v   = {1'b0, b[hc[3:1]]};
    assign opq = (v[0] != cfg_key[0]);
  end endgenerate

  logic [3:0] midx;
  always @(*) begin
    case (v)
      2'd0: midx = cfg_map[3:0];
      2'd1: midx = cfg_map[7:4];
      2'd2: midx = cfg_map[11:8];
      default: midx = cfg_map[15:12];
    endcase
  end

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      cur <= '0; debt <= '0; opq1 <= 1'b0; oidx1 <= '0; miss_pulse <= 1'b0; drain_q <= 1'b0;
    end else begin
      drain_q    <= drain;
      miss_pulse <= miss;
      if (slot) cur <= byte_in;
      if (drain)                                       debt <= '0;
      else if (need && fifo_empty)                     debt <= (debt == 8'hFF) ? debt : debt + 1'b1;
      else if (fifo_rd_en && !need && (debt != 8'hFF)) debt <= debt - 1'b1;   // 8'hFF sticky until drain (never shift)
      opq1  <= on0 && !test_pattern && opq;
      oidx1 <= midx;
    end

  logic unused;
  assign unused = ^{hc[9:4], hc[3], cfg_key[1]};
endmodule
`default_nettype wire
