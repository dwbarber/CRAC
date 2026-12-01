// vga_capture.sv: testbench-only VGA monitor. NOT synthesizable.
// Watches the registered VGA pins on the pixel clock and writes every complete frame as a
// binary PPM (P6) <out_dir>/frame_%03d.ppm.
//
// The active region is found from the sync edges and the porch parameters only:
//   hcnt = pixel clocks since the last hsync assertion (0 at the assertion),
//   vcnt = hsync assertions since the last vsync assertion,
//   active <=> hcnt in [H_SYNC+H_BP, +H_ACTIVE) and vcnt in [V_SYNC+V_BP, +V_ACTIVE).
// `de` (the chip's video_on pin) is only a cross-check: every pixel where it disagrees is counted.
// A frame runs from one vsync assertion to the next; the partial frame before the first vsync
// assertion after `enable` is never written. Colour: RGB222 {R1 R0 G1 G0 B1 B0}, each 2-bit
// channel x 85 (0..3 -> 0..255).
// Checks per frame: pixel count == H_ACTIVE*V_ACTIVE, hsync/vsync pulse widths and periods.
// Plusargs: +OUT=<dir> (default "."), +FRAMES=N ($finish after N frames when FINISH_AT_MAX; else
// MAX_FRAMES, 0 = never).
`timescale 1ns/1ps
`default_nettype none
module vga_capture #(
  parameter int H_ACTIVE = 640, H_FP = 16, H_SYNC = 96, H_BP = 48,
  parameter int V_ACTIVE = 480, V_FP = 10, V_SYNC = 2,  V_BP = 33,
  parameter bit HS_NEG = 1'b1, VS_NEG = 1'b1,
  parameter int MAX_FRAMES = 0,
  parameter bit FINISH_AT_MAX = 1'b1   // 0: the parent ends the run (it watches `frames`)
) (
  input  wire logic       clk,
  input  wire logic       rst_n,
  input  wire logic       enable,      // start capturing at the next vsync assertion
  input  wire logic       hs,
  input  wire logic       vs,
  input  wire logic       de,
  input  wire logic [5:0] rgb,
  output int              frames,      // complete frames written
  output int              errors       // timing / pixel-count / de mismatches, all frames
);
  localparam int H_TOTAL = H_ACTIVE + H_FP + H_SYNC + H_BP;
  localparam int V_TOTAL = V_ACTIVE + V_FP + V_SYNC + V_BP;
  localparam int H0 = H_SYNC + H_BP, V0 = V_SYNC + V_BP;

  string out_dir, fname;
  int    max_frames;
  initial begin
    if (!$value$plusargs("OUT=%s", out_dir)) out_dir = ".";
    if (!$value$plusargs("FRAMES=%d", max_frames)) max_frames = MAX_FRAMES;
    frames = 0; errors = 0;
  end

  logic hs_a, vs_a, hs_q, vs_q;
  assign hs_a = HS_NEG ? !hs : hs;
  assign vs_a = VS_NEG ? !vs : vs;

  int     hcnt, vcnt, fd, npix, nde_bad, nlines_seen;
  // sync measurement (in pixel clocks), -1 = not seen yet
  longint clk_n, hs_rise_t, hs_fall_t, vs_rise_t, vs_fall_t;
  bit     capturing, prev_line_active;
  initial begin
    hcnt = 0; vcnt = 0; fd = 0; npix = 0; nde_bad = 0; nlines_seen = 0; clk_n = 0;
    hs_rise_t = -1; hs_fall_t = -1; vs_rise_t = -1; vs_fall_t = -1; capturing = 1'b0;
    hs_q = 1'b0; vs_q = 1'b0; prev_line_active = 1'b0;
  end

  function automatic bit in_active(int h, int v);
    return (h >= H0) && (h < H0 + H_ACTIVE) && (v >= V0) && (v < V0 + V_ACTIVE);
  endfunction

  task automatic fail(input string msg);
    errors = errors + 1;
    if (errors <= 20) $display("[vga_capture %0t] ERROR: %s", $time, msg);
  endtask

  task automatic end_frame();
    if (npix != H_ACTIVE * V_ACTIVE)
      fail($sformatf("frame %0d: %0d pixels (want %0d), %0d active lines (want %0d)",
                     frames, npix, H_ACTIVE * V_ACTIVE, nlines_seen, V_ACTIVE));
    if (nde_bad != 0)
      fail($sformatf("frame %0d: de disagrees with the sync-derived active region on %0d clocks",
                     frames, nde_bad));
    $fclose(fd); fd = 0;
    $display("[vga_capture %0t] frame %0d: %0d px, %0d lines, de mismatches %0d -> %s",
             $time, frames, npix, nlines_seen, nde_bad, fname);
    frames = frames + 1;
    if (FINISH_AT_MAX && max_frames > 0 && frames >= max_frames) begin
      $display("[vga_capture] %0d frames captured, %0d errors", frames, errors);
      $finish;
    end
  endtask

  always @(posedge clk) begin
    if (!rst_n) begin
      hs_q <= 1'b0; vs_q <= 1'b0;
    end else begin
      clk_n = clk_n + 1;
      // ---- hsync: width and period
      if (hs_a && !hs_q) begin
        if (hs_rise_t >= 0 && vs_rise_t >= 0 && clk_n - hs_rise_t != H_TOTAL)
          fail($sformatf("hsync period %0d clocks (want %0d)", clk_n - hs_rise_t, H_TOTAL));
        hs_rise_t = clk_n;
      end
      if (!hs_a && hs_q && hs_rise_t >= 0 && clk_n - hs_rise_t != H_SYNC)
        fail($sformatf("hsync pulse %0d clocks (want %0d)", clk_n - hs_rise_t, H_SYNC));
      // ---- vsync: width and period (in pixel clocks)
      if (vs_a && !vs_q) begin
        if (vs_rise_t >= 0 && clk_n - vs_rise_t != longint'(H_TOTAL) * V_TOTAL)
          fail($sformatf("vsync period %0d clocks (want %0d)", clk_n - vs_rise_t, H_TOTAL * V_TOTAL));
        vs_rise_t = clk_n;
      end
      if (!vs_a && vs_q && vs_rise_t >= 0 && clk_n - vs_rise_t != longint'(H_TOTAL) * V_SYNC)
        fail($sformatf("vsync pulse %0d clocks (want %0d)", clk_n - vs_rise_t, H_TOTAL * V_SYNC));

      // ---- counters
      if (hs_a && !hs_q) begin hcnt = 0; vcnt = vcnt + 1; end
      else hcnt = hcnt + 1;
      if (vs_a && !vs_q) begin
        vcnt = 0;
        if (capturing) end_frame();
        capturing = enable;
        if (capturing) begin
          fname = $sformatf("%s/frame_%03d.ppm", out_dir, frames);
          fd = $fopen(fname, "wb");
          if (fd == 0) begin fail($sformatf("cannot open %s", fname)); capturing = 1'b0; end
          else $fwrite(fd, "P6\n%0d %0d\n255\n", H_ACTIVE, V_ACTIVE);
          npix = 0; nde_bad = 0; nlines_seen = 0;
        end
      end

      // ---- pixels
      if (capturing) begin
        if (in_active(hcnt, vcnt)) begin
          if (hcnt == H0) nlines_seen = nlines_seen + 1;
          if (npix < H_ACTIVE * V_ACTIVE)
            $fwrite(fd, "%c%c%c", 8'(rgb[5:4] * 85), 8'(rgb[3:2] * 85), 8'(rgb[1:0] * 85));
          npix = npix + 1;
        end
        if (in_active(hcnt, vcnt) != de) nde_bad = nde_bad + 1;
      end
      hs_q <= hs_a; vs_q <= vs_a;
    end
  end

  final if (capturing && fd != 0) $fclose(fd);
endmodule
`default_nettype wire
