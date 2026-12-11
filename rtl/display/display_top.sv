// display_top.sv: scanout DMA (clk_core) -> 64 B async FIFO -> 2x scaler, palette, and VGA (clk_pix).
// CDC boundaries: async_fifo for pixel bytes, toggle pulse_sync for vsync/underrun, 2-flop sync for controls.
`default_nettype none
module display_top
#(
  parameter bit ASSERT_NO_UNDERRUN = 1'b0,
  parameter int PAL_RGB_BITS       = 6
) (
  // Core clock domain
  input  wire logic        clk_core,
  input  wire logic        rst_core_n,
  input  wire logic        scan_en,
  input  wire logic        test_pattern,
  input  wire logic        scanline_en,    // DISP_OPT[0]
  input  wire logic        soft_h_en,      // DISP_OPT[1]
  input  wire logic [24:0] front_base,
  input  wire logic [6:0]  chunk,
  input  wire logic [6:0]  wm,
  input  wire logic        pal_wr_en,
  input  wire logic [3:0]  pal_wr_idx,
  input  wire logic [5:0]  pal_wr_data,
  input  wire logic        pal_lo_wr_en,
  input  wire logic [3:0]  pal_lo_wr_idx,
  input  wire logic [5:0]  pal_lo_wr_data,
  output logic             vsync_evt,
  output logic [15:0]      underrun_count,
  output logic             req_valid,
  input  wire logic        req_ready,
  output logic             req_we,
  output logic [24:0]      req_addr,
  output logic [7:0]       req_len,
  input  wire logic        rvalid,
  input  wire logic [7:0]  rdata,
  input  wire logic        done,
  // Pixel clock domain
  input  wire logic        clk_pix,
  input  wire logic        rst_pix_n,
  output logic             hs_n,
  output logic             vs_n,
  output logic             de,
  output logic [PAL_RGB_BITS-1:0] rgb
);
  logic       f_wr_en, f_full, f_rd_en, f_empty;
  logic [7:0] f_wdata, f_rdata;
  logic [6:0] f_level;

  scanout_dma u_dma (
    .clk(clk_core), .rst_n(rst_core_n), .en(scan_en), .front_base, .chunk, .wm,
    .frame_evt(vsync_evt), .fifo_level(f_level), .fifo_wr_en(f_wr_en), .fifo_wdata(f_wdata),
    .req_valid, .req_ready, .req_we, .req_addr, .req_len, .rvalid, .rdata, .done);

  async_fifo #(.W(8), .DEPTH(crac_pkg::SCAN_FIFO_DEPTH)) u_fifo (
    .wclk(clk_core), .wrst_n(rst_core_n), .wr_en(f_wr_en), .wdata(f_wdata),
    .full(f_full), .wr_level(f_level),
    .rclk(clk_pix), .rrst_n(rst_pix_n), .rd_en(f_rd_en), .rdata(f_rdata), .empty(f_empty));

  logic [3:0] ctl_pix;
  sync2 #(.W(4)) u_ctl_sync (
    .clk(clk_pix), .rst_n(rst_pix_n),
    .d({soft_h_en, scanline_en, scan_en, test_pattern}), .q(ctl_pix));

  logic [3:0] pal_idx, pal_idx2;
  logic [PAL_RGB_BITS-1:0] pal_rgb, pal_rgb2;
  palette #(.PAL_RGB_BITS(PAL_RGB_BITS)) u_pal (
    .clk_core, .rst_core_n, .wr_en(pal_wr_en), .wr_idx(pal_wr_idx), .wr_data(pal_wr_data),
    .lo_wr_en(pal_lo_wr_en), .lo_wr_idx(pal_lo_wr_idx), .lo_wr_data(pal_lo_wr_data),
    .rd_idx(pal_idx), .rd_data(pal_rgb),
    .rd_idx2(pal_idx2), .rd_data2(pal_rgb2));

  logic frame_pix, underrun_pix, underrun_evt;
  pix_out #(.ASSERT_NO_UNDERRUN(ASSERT_NO_UNDERRUN), .PAL_RGB_BITS(PAL_RGB_BITS)) u_pix (
    .clk(clk_pix), .rst_n(rst_pix_n), .test_pattern(ctl_pix[0]), .scan_en(ctl_pix[1]),
    .scanline_en(ctl_pix[2]), .soft_h_en(ctl_pix[3]),
    .fifo_rdata(f_rdata), .fifo_empty(f_empty), .fifo_rd_en(f_rd_en),
    .pal_idx, .pal_rgb, .pal_idx2, .pal_rgb2, .hs_n, .vs_n, .de, .rgb,
    .frame_pulse(frame_pix), .underrun_pulse(underrun_pix));

  pulse_sync u_frame_sync (.src_clk(clk_pix), .src_rst_n(rst_pix_n), .src_pulse(frame_pix),
                           .dst_clk(clk_core), .dst_rst_n(rst_core_n), .dst_pulse(vsync_evt));
  pulse_sync u_ur_sync (.src_clk(clk_pix), .src_rst_n(rst_pix_n), .src_pulse(underrun_pix),
                        .dst_clk(clk_core), .dst_rst_n(rst_core_n), .dst_pulse(underrun_evt));

  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) underrun_count <= '0;
    else if (underrun_evt && underrun_count != 16'hFFFF) underrun_count <= underrun_count + 1'b1;

  logic unused;
  assign unused = f_full;
endmodule
`default_nettype wire
