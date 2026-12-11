// tb_display.sv: frame-level harness for display_top + mem_rom (BRAM framebuffer fake).
// Clocks are generated here (not from Python) for speed. Every pixel clock is dumped to
// DUMP as {de, hs_n, vs_n, rgb[5:0]} in hex; pytest rebuilds frames from it.
// GPU contention emulator: when the link is free and scanout isn't requesting, a "GPU burst"
// holds the link (mem_rom.stall) for GPU_CYC core clocks (scanout top priority, GPU always ready).
`timescale 1ns/1ps
`default_nettype none
module tb_display #(
  parameter int    LAT_CYC   = 32,
  parameter int    BYTE_CYC  = 4,
  parameter int    GPU_CYC   = 160,
  parameter int    CHUNK     = 16,
  parameter int    WM        = 48,
  parameter bit    ASSERT_NO_UNDERRUN = 1'b1,
  parameter int    PAL_RGB_BITS = 6,
  parameter        INIT_FILE = "testfb.mem",
  parameter        DUMP      = "dump.txt"
) (
  input  wire logic rst_n,          // from cocotb
  input  wire logic test_pattern,
  input  wire logic scan_en,
  input  wire logic gpu_en,         // contention on/off
  input  wire logic stall_force     // extra stall (fault injection)
);
  logic clk_core = 1'b0, clk_pix = 1'b0;
  always #10    clk_core = ~clk_core;    // 50 MHz
  always #19.875 clk_pix = ~clk_pix;     // 25.157 MHz (Basys 3 MMCM: 1000 MHz / 39.75)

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

  display_top #(.ASSERT_NO_UNDERRUN(ASSERT_NO_UNDERRUN), .PAL_RGB_BITS(PAL_RGB_BITS)) dut (
    .clk_core, .rst_core_n, .scan_en, .test_pattern,
    .scanline_en, .soft_h_en,
    .front_base(25'h100_0000), .chunk(7'(CHUNK)), .wm(7'(WM)),
    .pal_wr_en, .pal_wr_idx, .pal_wr_data,
    .pal_lo_wr_en, .pal_lo_wr_idx, .pal_lo_wr_data,
    .vsync_evt, .underrun_count,
    .req_valid, .req_ready, .req_we, .req_addr, .req_len, .rvalid, .rdata, .done,
    .clk_pix, .rst_pix_n, .hs_n, .vs_n, .de, .rgb);

  // ---------------- link emulation: one GPU burst whenever the link is free and P0 is idle
  logic [15:0] gpu_left;
  logic        gpu_busy, rom_free;
  assign gpu_busy = (gpu_left != 0);
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) gpu_left <= '0;
    else if (gpu_busy) gpu_left <= gpu_left - 1'b1;
    else if (gpu_en && rom_free && !req_valid) gpu_left <= 16'(GPU_CYC);

  logic rom_ready;
  mem_rom #(.INIT_FILE(INIT_FILE), .LAT_CYC(LAT_CYC), .BYTE_CYC(BYTE_CYC)) u_rom (
    .clk(clk_core), .rst_n(rst_core_n), .stall(gpu_busy || stall_force),
    .req_valid, .req_ready(rom_ready), .req_we, .req_addr, .req_len, .rvalid, .rdata, .done);
  assign req_ready = rom_ready;
  assign rom_free  = !u_rom.busy;

  // ---------------- pin dump + bus-share counters
  integer fd;
  initial fd = $fopen(DUMP, "w");
  always @(posedge clk_pix) begin
    if (PAL_RGB_BITS == 12) $fwrite(fd, "%04x\n", {1'b0, de, hs_n, vs_n, rgb});
    else                    $fwrite(fd, "%03x\n", {de, hs_n, vs_n, rgb});
  end
  always @(negedge vs_n) $fflush(fd);

  logic [31:0] cyc_total = 0, cyc_scan = 0, cyc_gpu = 0;   // Icarus: longint is not VPI-visible
  always @(posedge clk_core) if (rst_core_n) begin
    cyc_total <= cyc_total + 1;
    if (u_rom.busy) cyc_scan <= cyc_scan + 1;
    if (gpu_busy)   cyc_gpu  <= cyc_gpu + 1;
  end
endmodule
`default_nettype wire
