// pix_out.sv: pixel-domain VGA output pipeline (2x horizontal scaler, underrun debt tracking,
// palette lookup, optional odd-X soft_h neighbor average, and odd-Y 5/8 scanlines).
`default_nettype none
module pix_out #(
  parameter bit ASSERT_NO_UNDERRUN = 1'b0,
  parameter int PAL_RGB_BITS       = 6
) (
  input  wire logic       clk,
  input  wire logic       rst_n,
  input  wire logic       test_pattern,
  input  wire logic       scan_en,
  input  wire logic       scanline_en,       // DISP_OPT[0]
  input  wire logic       soft_h_en,         // DISP_OPT[1]
  input  wire logic [7:0] fifo_rdata,
  input  wire logic       fifo_empty,
  output logic            fifo_rd_en,
  output logic [3:0]              pal_idx,
  input  wire logic [PAL_RGB_BITS-1:0] pal_rgb,
  output logic [3:0]              pal_idx2,
  input  wire logic [PAL_RGB_BITS-1:0] pal_rgb2,
  output logic                    hs_n,
  output logic                    vs_n,
  output logic                    de,
  output logic [PAL_RGB_BITS-1:0] rgb,
  output logic            frame_pulse,
  output logic            underrun_pulse,
  // Stage-0 timing for an attached overlay plane (read-only taps, no logic)
  output logic [9:0]      hc_o,
  output logic [9:0]      vc_o,
  output logic            active0_o,
  output logic            armed_o,
  output logic            drain_o
);
  localparam int V_ACTIVE = 480, V_FP = 10;

  // Stage 0: VGA timing + FIFO pop / underrun debt + blanking drain
  logic [9:0] hc, vc;
  logic       active0, hs0_n, vs0_n;
  vga_timing u_timing (.clk, .rst_n, .hc, .vc, .active(active0), .hs_n(hs0_n), .vs_n(vs0_n));

  logic       need, drain, armed, vs_start;
  logic [7:0] debt;
  assign vs_start = (hc == 10'd0) && (vc == 10'(V_ACTIVE + V_FP));
  assign need  = armed && active0 && (hc[1:0] == 2'd0);
  assign drain = (vc >= 10'(V_ACTIVE)) && (vc < 10'(V_ACTIVE + V_FP));
  assign fifo_rd_en = !fifo_empty && (need || debt != 8'd0 || drain);
  assign hc_o = hc; assign vc_o = vc; assign active0_o = active0;
  assign armed_o = armed; assign drain_o = drain;

  logic [7:0] cur_byte;
  logic       cur_valid;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      cur_byte <= '0; cur_valid <= 1'b0; debt <= '0; armed <= 1'b0;
      frame_pulse <= 1'b0; underrun_pulse <= 1'b0;
    end else begin
      frame_pulse    <= vs_start;
      if (!scan_en)       armed <= 1'b0;
      else if (vs_start)  armed <= 1'b1;
      if (!armed && active0) cur_valid <= 1'b0;
      underrun_pulse <= need && fifo_empty;
      if (need) begin
        cur_byte  <= fifo_rdata;
        cur_valid <= !fifo_empty;
      end
      if (drain)                              debt <= '0;
      else if (need && fifo_empty)            debt <= (debt == 8'hFF) ? debt : debt + 1'b1;
      else if (fifo_rd_en && !need)           debt <= debt - 1'b1;
    end

  // Stage 1: nibble select (even X in low nibble), test pattern, and neighbor index for soft_h
  logic [4:0] hc1_hi;
  logic       hc1_b1;
  logic       hc1_b0;
  logic       hc1_last_x;
  logic [9:0] vc1;
  logic       active1, hs1_n, vs1_n;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      hc1_hi <= '0; hc1_b1 <= 1'b0; hc1_b0 <= 1'b0; hc1_last_x <= 1'b0;
      vc1 <= '0; active1 <= 1'b0; hs1_n <= 1'b1; vs1_n <= 1'b1;
    end else begin
      hc1_hi <= hc[9:5]; hc1_b1 <= hc[1]; hc1_b0 <= hc[0];
      hc1_last_x <= (hc[9:1] == 9'd319);
      vc1 <= vc; active1 <= active0; hs1_n <= hs0_n; vs1_n <= vs0_n;
    end

  logic [3:0] bars;
  assign bars = (vc1 < 10'd240) ? hc1_hi[4:1] : ((hc1_hi[0] ^ vc1[5]) ? 4'd3 : 4'd0);
  assign pal_idx = test_pattern ? bars
                 : (!cur_valid ? 4'd0 : (hc1_b1 ? cur_byte[7:4] : cur_byte[3:0]));
  assign pal_idx2 = (test_pattern || !cur_valid) ? pal_idx
                  : (!hc1_b1 ? cur_byte[7:4]
                             : ((!hc1_last_x && !fifo_empty) ? fifo_rdata[3:0] : cur_byte[7:4]));

  logic [PAL_RGB_BITS-1:0] pix_rgb;
  generate if (PAL_RGB_BITS == 12) begin : g_pix12
    logic do_soft_h;
    logic [4:0] r_sum, g_sum, b_sum;
    logic [3:0] r_pre, g_pre, b_pre;
    logic [6:0] r_5, g_5, b_5;
    // Odd-X soft_h blends current pixel with right neighbor; odd VGA lines scale by 5/8
    assign do_soft_h = soft_h_en && !test_pattern && hc1_b0;
    assign r_sum = {1'b0, pal_rgb[11:8]} + {1'b0, pal_rgb2[11:8]};
    assign g_sum = {1'b0, pal_rgb[7:4]}  + {1'b0, pal_rgb2[7:4]};
    assign b_sum = {1'b0, pal_rgb[3:0]}  + {1'b0, pal_rgb2[3:0]};
    assign r_pre = do_soft_h ? r_sum[4:1] : pal_rgb[11:8];
    assign g_pre = do_soft_h ? g_sum[4:1] : pal_rgb[7:4];
    assign b_pre = do_soft_h ? b_sum[4:1] : pal_rgb[3:0];
    assign r_5 = {3'b000, r_pre} + {1'b0, r_pre, 2'b00};
    assign g_5 = {3'b000, g_pre} + {1'b0, g_pre, 2'b00};
    assign b_5 = {3'b000, b_pre} + {1'b0, b_pre, 2'b00};
    assign pix_rgb = (scanline_en && vc1[0]) ? {r_5[6:3], g_5[6:3], b_5[6:3]}
                                             : {r_pre, g_pre, b_pre};
    logic unused_lsb;
    assign unused_lsb = ^{r_sum[0], g_sum[0], b_sum[0], r_5[2:0], g_5[2:0], b_5[2:0]};
  end else begin : g_pix6
    assign pix_rgb = (scanline_en && vc1[0]) ? 6'd0 : pal_rgb;
    logic unused_opt;
    assign unused_opt = ^{soft_h_en, pal_rgb2, hc1_b0, hc1_last_x};
  end endgenerate

  // Stage 2: registered VGA output pins
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      hs_n <= 1'b1; vs_n <= 1'b1; de <= 1'b0; rgb <= '0;
    end else begin
      hs_n <= hs1_n; vs_n <= vs1_n; de <= active1;
      rgb  <= active1 ? pix_rgb : {PAL_RGB_BITS{1'b0}};
    end

`ifndef SYNTHESIS
  /* verilator lint_off SYNCASYNCNET */
  always @(posedge clk)
    if (rst_n && ASSERT_NO_UNDERRUN && need && fifo_empty)
      $fatal(1, "pix_out: scanout FIFO underrun at hc=%0d vc=%0d", hc, vc);
  /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
