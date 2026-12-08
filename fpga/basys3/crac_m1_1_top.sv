// crac_m1_1_top.sv: Basys 3 display-only top driving VGA from a BRAM framebuffer (mem_rom).
// Controls: btnC reset | sw0 color bars | sw1 scanout off | sw2 force memory stall.
`default_nettype none
module crac_m1_1_top #(
  parameter INIT_FILE = "testfb.mem"
) (
  input  wire logic       clk,
  input  wire logic       btnC,
  input  wire logic [2:0] sw,
  output logic      [3:0] led,
  output logic      [3:0] vgaRed,
  output logic      [3:0] vgaGreen,
  output logic      [3:0] vgaBlue,
  output logic            Hsync,
  output logic            Vsync
);
  logic clk_core, clk_pix, locked, rst_core_n, rst_pix_n;
  clocks u_clk (.clk100(clk), .rst(btnC), .clk_core, .clk_pix, .locked);
  rst_sync u_rc (.clk(clk_core), .arst_n(locked && !btnC), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(locked && !btnC), .rst_n(rst_pix_n));

  logic [2:0] sw_s;
  sync2 #(.W(3)) u_sw (.clk(clk_core), .rst_n(rst_core_n), .d(sw), .q(sw_s));

  logic        req_valid, req_ready, req_we, rvalid, done, vsync_evt;
  logic [24:0] req_addr;
  logic [7:0]  req_len, rdata;
  logic [15:0] underrun_count;
  logic        hs_n, vs_n, de;
  logic [5:0]  rgb;

  display_top u_disp (
    .clk_core, .rst_core_n, .scan_en(!sw_s[1]), .test_pattern(sw_s[0]),
    .scanline_en(1'b0), .soft_h_en(1'b0),
    .front_base(25'h100_0000), .chunk(7'd16), .wm(7'd48),
    .pal_wr_en(1'b0), .pal_wr_idx(4'd0), .pal_wr_data(6'd0),
    .pal_lo_wr_en(1'b0), .pal_lo_wr_idx(4'd0), .pal_lo_wr_data(6'd0),
    .ovl_en(1'b0), .ovl_key(2'd0), .ovl_map(16'd0), .ovl_base(18'd0), .ovl_y0(8'd0), .ovl_h(8'd0),
    .ovl_underrun_evt(), .ovl_frame_on(), .ovl_running(),
    .vsync_evt, .underrun_count,
    .req_valid, .req_ready, .req_we, .req_addr, .req_len, .rvalid, .rdata, .done,
    .clk_pix, .rst_pix_n, .hs_n, .vs_n, .de, .rgb);

  mem_rom #(.INIT_FILE(INIT_FILE)) u_rom (
    .clk(clk_core), .rst_n(rst_core_n), .stall(sw_s[2]),
    .req_valid, .req_ready, .req_we, .req_addr, .req_len, .rvalid, .rdata, .done);

  assign vgaRed   = {rgb[5:4], 2'b00};
  assign vgaGreen = {rgb[3:2], 2'b00};
  assign vgaBlue  = {rgb[1:0], 2'b00};
  assign Hsync    = hs_n;
  assign Vsync    = vs_n;

  logic [4:0] vcount;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) vcount <= '0;
    else if (vsync_evt) vcount <= vcount + 1'b1;
  assign led = {1'b0, vcount[4], locked, underrun_count != 16'd0};
  logic unused;
  assign unused = de;
endmodule
`default_nettype wire
