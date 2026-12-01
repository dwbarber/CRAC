// pix_out.sv: pixel-domain 2x horizontal scaler (even x in low nibble), underrun debt tracker, and 3-stage VGA output pipeline.
// Stage 0 runs timing/FIFO drain, stage 1 selects nibble or test pattern, stage 2 registers VGA pins.
`default_nettype none
module pix_out #(
  parameter bit ASSERT_NO_UNDERRUN = 1'b0   // sim only: $fatal on the first underrun
) (
  input  wire logic       clk,
  input  wire logic       rst_n,
  input  wire logic       test_pattern,      // already synchronized to clk
  input  wire logic       scan_en,           // already synchronized to clk
  // FIFO read side (FWFT)
  input  wire logic [7:0] fifo_rdata,
  input  wire logic       fifo_empty,
  output logic            fifo_rd_en,
  // palette lookup (combinational)
  output logic [3:0]      pal_idx,
  input  wire logic [5:0] pal_rgb,
  // VGA pins (registered)
  output logic            hs_n,
  output logic            vs_n,
  output logic            de,
  output logic [5:0]      rgb,               // {R1 R0 G1 G0 B1 B0}
  // events (pixel domain, single cycle)
  output logic            frame_pulse,
  output logic            underrun_pulse
);
  localparam int V_ACTIVE = 480, V_FP = 10;

  // ---------------- stage 0: timing
  logic [9:0] hc, vc;
  logic       active0, hs0_n, vs0_n;
  vga_timing u_timing (.clk, .rst_n, .hc, .vc, .active(active0), .hs_n(hs0_n), .vs_n(vs0_n));

  logic       need, drain, armed, vs_start;
  logic [7:0] debt;
  assign vs_start = (hc == 10'd0) && (vc == 10'(V_ACTIVE + V_FP));
  assign need  = armed && active0 && (hc[1:0] == 2'd0);
  assign drain = (vc >= 10'(V_ACTIVE)) && (vc < 10'(V_ACTIVE + V_FP));
  assign fifo_rd_en = !fifo_empty && (need || debt != 8'd0 || drain);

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
      else if (fifo_rd_en && !need)           debt <= debt - 1'b1;  // debt != 0 here
    end

  // ---------------- stage 1: nibble select / test pattern
  logic [4:0] hc1_hi;      // hc[9:5]: bar number and checker
  logic       hc1_b1;      // hc[1]: which nibble
  logic [9:0] vc1;
  logic       active1, hs1_n, vs1_n;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      hc1_hi <= '0; hc1_b1 <= 1'b0; vc1 <= '0; active1 <= 1'b0; hs1_n <= 1'b1; vs1_n <= 1'b1;
    end else begin
      hc1_hi <= hc[9:5]; hc1_b1 <= hc[1]; vc1 <= vc; active1 <= active0; hs1_n <= hs0_n; vs1_n <= vs0_n;
    end

  logic [3:0] bars;
  // Hardware color bars (CTRL.test_pattern): top half 10 bars of 64 px (indices 0..9),
  // bottom half a 32-px checkerboard of indices 3 and 0. Mirrored in cracmodel.display.
  assign bars = (vc1 < 10'd240) ? hc1_hi[4:1] : ((hc1_hi[0] ^ vc1[5]) ? 4'd3 : 4'd0);
  assign pal_idx = test_pattern ? bars
                 : (!cur_valid ? 4'd0 : (hc1_b1 ? cur_byte[7:4] : cur_byte[3:0]));

  // ---------------- stage 2: registered pins
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      hs_n <= 1'b1; vs_n <= 1'b1; de <= 1'b0; rgb <= '0;
    end else begin
      hs_n <= hs1_n; vs_n <= vs1_n; de <= active1;
      rgb  <= active1 ? pal_rgb : 6'd0;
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
