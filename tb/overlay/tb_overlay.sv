// tb_overlay.sv: frame-level harness for display_top with the overlay plane (OVERLAY_EN).
// Same clocks, GPU contention emulator and pin-dump format as tb/display/tb_display.sv.
// mem_rom covers 0x100_0000..0x10C_FFFF so it holds both the framebuffer (FB0) and the
// overlay buffer (0x10C_0000); its link timing is the same as in tb_display.
// The ovl_* CSR values come from cocotb and are shadowed on vsync_evt as crac_core does
// (sh_en = en && scan_en, n_rows clamped to 240 - y0); before the first vsync_evt the
// shadow follows the inputs so a configuration set during reset is live from frame 0.
// Extra outputs: overlay miss count (ovl_underrun_evt pulses), and a P0 event trace
// (accept/done with the core-cycle number) for the feature-off identity check.
`timescale 1ns/1ps
`default_nettype none
module tb_overlay #(
  parameter int    LAT_CYC   = 32,
  parameter int    BYTE_CYC  = 4,
  parameter int    GPU_CYC   = 160,
  parameter int    CHUNK     = 16,
  parameter int    WM        = 48,
  parameter bit    ASSERT_NO_UNDERRUN = 1'b1,
  parameter int    PAL_RGB_BITS = 6,
  parameter bit    OVERLAY_EN = 1'b1,
  parameter int    OVL_BPP    = 2,
  parameter bit    OVL_REPLAY = 1'b1,
  parameter        INIT_FILE = "mem.mem",
  parameter        DUMP      = "dump.txt",
  parameter        TRACE     = "bus.txt"
) (
  input  wire logic        rst_n,
  input  wire logic        test_pattern,
  input  wire logic        scan_en,
  input  wire logic        gpu_en,
  input  wire logic        stall_force,
  input  wire logic        c_ovl_en,
  input  wire logic [1:0]  c_ovl_key,
  input  wire logic [15:0] c_ovl_map,
  input  wire logic [24:0] c_ovl_base,
  input  wire logic [7:0]  c_ovl_y0,
  input  wire logic [7:0]  c_ovl_h
);
  logic clk_core = 1'b0, clk_pix = 1'b0;
  always #10    clk_core = ~clk_core;    // 50 MHz
  always #19.875 clk_pix = ~clk_pix;     // 25.157 MHz

  logic rst_core_n, rst_pix_n;
  rst_sync u_rc (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  logic        req_valid, req_ready, req_we, rvalid, done, vsync_evt;
  logic [24:0] req_addr;
  logic [7:0]  req_len, rdata;
  logic [15:0] underrun_count;
  logic        hs_n, vs_n, de;
  logic [PAL_RGB_BITS-1:0] rgb;
  logic        pal_wr_en = 1'b0, pal_lo_wr_en = 1'b0;
  logic        scanline_en = 1'b0, soft_h_en = 1'b0;
  logic [3:0]  pal_wr_idx = 4'd0, pal_lo_wr_idx = 4'd0;
  logic [5:0]  pal_wr_data = 6'd0, pal_lo_wr_data = 6'd0;

  // ---------------- crac_core-style shadow of the overlay CSRs
  logic        seen_evt;
  logic        sh_en;
  logic [1:0]  sh_key;
  logic [15:0] sh_map;
  logic [24:7] sh_base;
  logic [7:0]  sh_y0, sh_h;
  logic [7:0]  nrows;
  assign nrows = (c_ovl_y0 >= 8'd240) ? 8'd0 : ((c_ovl_h < 8'd240 - c_ovl_y0) ? c_ovl_h : 8'd240 - c_ovl_y0);
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) seen_evt <= 1'b0;
    else if (vsync_evt) seen_evt <= 1'b1;
  always_ff @(posedge clk_core)
    if (!seen_evt || vsync_evt) begin
      sh_en <= c_ovl_en && scan_en; sh_key <= c_ovl_key; sh_map <= c_ovl_map;
      sh_base <= c_ovl_base[24:7]; sh_y0 <= c_ovl_y0; sh_h <= nrows;
    end

  logic ovl_underrun_evt, ovl_frame_on, ovl_running;

  display_top #(.ASSERT_NO_UNDERRUN(ASSERT_NO_UNDERRUN), .PAL_RGB_BITS(PAL_RGB_BITS),
                .OVERLAY_EN(OVERLAY_EN), .OVL_BPP(OVL_BPP), .OVL_REPLAY(OVL_REPLAY)) dut (
    .clk_core, .rst_core_n, .scan_en, .test_pattern,
    .scanline_en, .soft_h_en,
    .front_base(25'h100_0000), .chunk(7'(CHUNK)), .wm(7'(WM)),
    .pal_wr_en, .pal_wr_idx, .pal_wr_data,
    .pal_lo_wr_en, .pal_lo_wr_idx, .pal_lo_wr_data,
    .vsync_evt, .underrun_count,
    .ovl_en(sh_en), .ovl_key(sh_key), .ovl_map(sh_map), .ovl_base(sh_base),
    .ovl_y0(sh_y0), .ovl_h(sh_h),
    .ovl_underrun_evt, .ovl_frame_on, .ovl_running,
    .req_valid, .req_ready, .req_we, .req_addr, .req_len, .rvalid, .rdata, .done,
    .clk_pix, .rst_pix_n, .hs_n, .vs_n, .de, .rgb);

  // ---------------- link emulation (identical to tb_display)
  logic [15:0] gpu_left;
  logic        gpu_busy, rom_free;
  assign gpu_busy = (gpu_left != 0);
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) gpu_left <= '0;
    else if (gpu_busy) gpu_left <= gpu_left - 1'b1;
    else if (gpu_en && rom_free && !req_valid) gpu_left <= 16'(GPU_CYC);

  logic rom_ready;
  mem_rom #(.SIZE('hD_0000), .INIT_FILE(INIT_FILE), .LAT_CYC(LAT_CYC), .BYTE_CYC(BYTE_CYC)) u_rom (
    .clk(clk_core), .rst_n(rst_core_n), .stall(gpu_busy || stall_force),
    .req_valid, .req_ready(rom_ready), .req_we, .req_addr, .req_len, .rvalid, .rdata, .done);
  assign req_ready = rom_ready;
  assign rom_free  = !u_rom.busy;

  // ---------------- pin dump (same format as tb_display) + counters + P0 trace
  integer fd, ft;
  initial begin fd = $fopen(DUMP, "w"); ft = $fopen(TRACE, "w"); end
  always @(posedge clk_pix) begin
    if (PAL_RGB_BITS == 12) $fwrite(fd, "%04x\n", {1'b0, de, hs_n, vs_n, rgb});
    else                    $fwrite(fd, "%03x\n", {de, hs_n, vs_n, rgb});
  end
  always @(negedge vs_n) begin $fflush(fd); $fflush(ft); end

  logic [31:0] cyc_total = 0, cyc_scan = 0, cyc_gpu = 0, cyc_ovl = 0, ovl_misses = 0;
  logic [31:0] ovl_bytes = 0, ovl_reqs = 0, ovl_rows_seen = 0;
  logic        ovl_tag = 1'b0;     // the burst in flight was issued to the overlay region
  logic        any_frame_on = 1'b0;
  always @(posedge clk_core) if (rst_core_n) begin
    cyc_total <= cyc_total + 1;
    if (u_rom.busy) cyc_scan <= cyc_scan + 1;
    if (u_rom.busy && ovl_tag) cyc_ovl <= cyc_ovl + 1;
    if (gpu_busy)   cyc_gpu  <= cyc_gpu + 1;
    if (ovl_underrun_evt) ovl_misses <= ovl_misses + 1;
    if (ovl_frame_on) any_frame_on <= 1'b1;
    if (req_valid && req_ready) begin
      ovl_tag <= (req_addr >= 25'h10C_0000);
      if (req_addr >= 25'h10C_0000) ovl_reqs <= ovl_reqs + 1;
      $fwrite(ft, "%0d A %07x %02x %0d\n", cyc_total, req_addr, req_len, req_we);
    end
    if (rvalid && ovl_tag) ovl_bytes <= ovl_bytes + 1;
    if (done) $fwrite(ft, "%0d D\n", cyc_total);
  end
endmodule
`default_nettype wire
