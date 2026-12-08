// display_top.sv: scanout DMA (clk_core) -> 64 B async FIFO -> 2x scaler, palette, and VGA (clk_pix).
// CDC boundaries: async_fifo for pixel bytes, toggle pulse_sync for vsync/underrun, 2-flop sync for controls.
// OVERLAY_EN adds a 2 bpp (or 1 bpp) overlay plane fetched as a lower-priority sub-request on P0
// (ovl_port_mux), mixed ahead of the palette; OVERLAY_EN=0 wires P0 and the palette as before.
`default_nettype none
module display_top
#(
  parameter bit ASSERT_NO_UNDERRUN = 1'b0,
  parameter int PAL_RGB_BITS       = 6,
  parameter bit OVERLAY_EN         = 1'b0,
  parameter int OVL_BPP            = 2,      // 2 or 1
  parameter bit OVL_REPLAY         = 1'b1    // 1: replay line register; 0: refetch (OVL_BPP=1 only)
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
  // Overlay frame shadow (core domain; latched by the CSR block at vsync_evt, en = en && scan_en,
  // ovl_h = n_rows already clamped to 240 - y0)
  input  wire logic        ovl_en,
  input  wire logic [1:0]  ovl_key,
  input  wire logic [15:0] ovl_map,
  input  wire logic [24:7] ovl_base,
  input  wire logic [7:0]  ovl_y0,
  input  wire logic [7:0]  ovl_h,
  output logic             ovl_underrun_evt,
  output logic             ovl_frame_on,
  output logic             ovl_running,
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

  logic        s_req_valid, s_req_ready, s_req_we, s_rvalid, s_done;
  logic [24:0] s_req_addr;
  logic [7:0]  s_req_len;
  scanout_dma u_dma (
    .clk(clk_core), .rst_n(rst_core_n), .en(scan_en), .front_base, .chunk, .wm,
    .frame_evt(vsync_evt), .fifo_level(f_level), .fifo_wr_en(f_wr_en), .fifo_wdata(f_wdata),
    .req_valid(s_req_valid), .req_ready(s_req_ready), .req_we(s_req_we), .req_addr(s_req_addr),
    .req_len(s_req_len), .rvalid(s_rvalid), .rdata, .done(s_done));

  async_fifo #(.W(8), .DEPTH(crac_pkg::SCAN_FIFO_DEPTH)) u_fifo (
    .wclk(clk_core), .wrst_n(rst_core_n), .wr_en(f_wr_en), .wdata(f_wdata),
    .full(f_full), .wr_level(f_level),
    .rclk(clk_pix), .rrst_n(rst_pix_n), .rd_en(f_rd_en), .rdata(f_rdata), .empty(f_empty));

  logic [3:0] ctl_pix;
  sync2 #(.W(4)) u_ctl_sync (
    .clk(clk_pix), .rst_n(rst_pix_n),
    .d({soft_h_en, scanline_en, scan_en, test_pattern}), .q(ctl_pix));

  logic [3:0] pal_idx, pal_idx2, rd_idx, rd_idx2;
  logic [PAL_RGB_BITS-1:0] pal_rgb, pal_rgb2;
  palette #(.PAL_RGB_BITS(PAL_RGB_BITS)) u_pal (
    .clk_core, .rst_core_n, .wr_en(pal_wr_en), .wr_idx(pal_wr_idx), .wr_data(pal_wr_data),
    .lo_wr_en(pal_lo_wr_en), .lo_wr_idx(pal_lo_wr_idx), .lo_wr_data(pal_lo_wr_data),
    .rd_idx(rd_idx), .rd_data(pal_rgb),
    .rd_idx2(rd_idx2), .rd_data2(pal_rgb2));

  logic frame_pix, underrun_pix, underrun_evt;
  logic [9:0] hc_pix, vc_pix;
  logic       active0_pix, armed_pix, drain_pix;
  pix_out #(.ASSERT_NO_UNDERRUN(ASSERT_NO_UNDERRUN), .PAL_RGB_BITS(PAL_RGB_BITS)) u_pix (
    .clk(clk_pix), .rst_n(rst_pix_n), .test_pattern(ctl_pix[0]), .scan_en(ctl_pix[1]),
    .scanline_en(ctl_pix[2]), .soft_h_en(ctl_pix[3]),
    .fifo_rdata(f_rdata), .fifo_empty(f_empty), .fifo_rd_en(f_rd_en),
    .pal_idx, .pal_rgb, .pal_idx2, .pal_rgb2, .hs_n, .vs_n, .de, .rgb,
    .frame_pulse(frame_pix), .underrun_pulse(underrun_pix),
    .hc_o(hc_pix), .vc_o(vc_pix), .active0_o(active0_pix), .armed_o(armed_pix), .drain_o(drain_pix));

  pulse_sync u_frame_sync (.src_clk(clk_pix), .src_rst_n(rst_pix_n), .src_pulse(frame_pix),
                           .dst_clk(clk_core), .dst_rst_n(rst_core_n), .dst_pulse(vsync_evt));
  pulse_sync u_ur_sync (.src_clk(clk_pix), .src_rst_n(rst_pix_n), .src_pulse(underrun_pix),
                        .dst_clk(clk_core), .dst_rst_n(rst_core_n), .dst_pulse(underrun_evt));

  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) underrun_count <= '0;
    else if (underrun_evt && underrun_count != 16'hFFFF) underrun_count <= underrun_count + 1'b1;

  generate if (OVERLAY_EN) begin : g_ovl
    localparam int ODEPTH = OVL_REPLAY ? 32 * OVL_BPP : 32;
    localparam int OAW    = $clog2(ODEPTH);

    // ovl_* are the frame shadow (crac_core latches them at vsync_evt; ovl_h = clamped n_rows)
    logic [7:0] yend_q;
    always_ff @(posedge clk_core or negedge rst_core_n)
      if (!rst_core_n) yend_q <= '0;
      else             yend_q <= ovl_y0 + ovl_h;
    assign ovl_frame_on = ovl_en;

    // Overlay DMA and FIFO (core -> pix)
    logic           o_wr_en, o_full, o_rd_en, o_empty, o_want, o_acc, o_rvalid, o_done, drain_core;
    logic [7:0]     o_wdata, o_rdata, o_len;
    logic [24:0]    o_addr;
    logic [OAW:0]   o_level;
    logic           drain_q_pix;
    ovl_dma #(.OVL_BPP(OVL_BPP), .OVL_REPLAY(OVL_REPLAY), .DEPTH(ODEPTH)) u_odma (
      .clk(clk_core), .rst_n(rst_core_n), .frame_evt(vsync_evt), .drain(drain_core),
      .cfg_en(ovl_en), .cfg_base(ovl_base), .cfg_nrows(ovl_h),
      .fifo_level(o_level), .fifo_wr_en(o_wr_en), .fifo_wdata(o_wdata),
      .want(o_want), .addr(o_addr), .len(o_len), .acc(o_acc),
      .rvalid(o_rvalid), .rdata, .done(o_done), .running(ovl_running));

    async_fifo #(.W(8), .DEPTH(ODEPTH)) u_ofifo (
      .wclk(clk_core), .wrst_n(rst_core_n), .wr_en(o_wr_en), .wdata(o_wdata),
      .full(o_full), .wr_level(o_level),
      .rclk(clk_pix), .rrst_n(rst_pix_n), .rd_en(o_rd_en), .rdata(o_rdata), .empty(o_empty));

    ovl_port_mux u_omux (
      .clk(clk_core), .rst_n(rst_core_n), .f_level, .wm,
      .main_req_valid(s_req_valid), .main_req_ready(s_req_ready), .main_req_we(s_req_we),
      .main_req_addr(s_req_addr), .main_req_len(s_req_len), .main_rvalid(s_rvalid), .main_done(s_done),
      .ovl_want(o_want), .ovl_addr(o_addr), .ovl_len(o_len), .ovl_acc(o_acc),
      .ovl_rvalid(o_rvalid), .ovl_done(o_done),
      .req_valid, .req_ready, .req_we, .req_addr, .req_len, .rvalid, .done);

    // Shadow -> pixel domain (changes only at vsync, >= 34 lines before use)
    logic [34:0] cfg_pix;
    sync2 #(.W(35), .RESET(35'h0_7030_0000)) u_ocfg_sync (
      .clk(clk_pix), .rst_n(rst_pix_n),
      .d({ovl_en, ovl_key, ovl_map, ovl_y0, yend_q}), .q(cfg_pix));
    sync2 #(.W(1)) u_odrain_sync (.clk(clk_core), .rst_n(rst_core_n), .d(drain_q_pix), .q(drain_core));

    logic       opq1, miss_pix;
    logic [3:0] oidx1;
    ovl_pix #(.OVL_BPP(OVL_BPP), .OVL_REPLAY(OVL_REPLAY)) u_opix (
      .clk(clk_pix), .rst_n(rst_pix_n),
      .hc(hc_pix), .vc(vc_pix), .active0(active0_pix), .armed(armed_pix), .drain(drain_pix),
      .test_pattern(ctl_pix[0]),
      .cfg_en(cfg_pix[34]), .cfg_key(cfg_pix[33:32]), .cfg_map(cfg_pix[31:16]),
      .cfg_y0(cfg_pix[15:8]), .cfg_yend(cfg_pix[7:0]),
      .fifo_rdata(o_rdata), .fifo_empty(o_empty), .fifo_rd_en(o_rd_en),
      .opq1, .oidx1, .miss_pulse(miss_pix), .drain_q(drain_q_pix));

    pulse_sync u_omiss_sync (.src_clk(clk_pix), .src_rst_n(rst_pix_n), .src_pulse(miss_pix),
                             .dst_clk(clk_core), .dst_rst_n(rst_core_n), .dst_pulse(ovl_underrun_evt));

    // Stage-1 mix ahead of the palette: an opaque overlay pixel replaces both reads (no soft_h blend)
    assign rd_idx  = opq1 ? oidx1 : pal_idx;
    assign rd_idx2 = opq1 ? oidx1 : pal_idx2;

    logic unused_ovl;
    assign unused_ovl = o_full;
  end else begin : g_no_ovl
    assign req_valid   = s_req_valid;
    assign s_req_ready = req_ready;
    assign req_we      = s_req_we;
    assign req_addr    = s_req_addr;
    assign req_len     = s_req_len;
    assign s_rvalid    = rvalid;
    assign s_done      = done;
    assign rd_idx      = pal_idx;
    assign rd_idx2     = pal_idx2;
    assign ovl_underrun_evt = 1'b0;
    assign ovl_frame_on     = 1'b0;
    assign ovl_running      = 1'b0;
    logic unused_ovl;
    assign unused_ovl = ^{ovl_en, ovl_key, ovl_map, ovl_base, ovl_y0, ovl_h,
                          hc_pix, vc_pix, active0_pix, armed_pix, drain_pix};
  end endgenerate

`ifndef SYNTHESIS
  initial
    if (OVERLAY_EN && !((OVL_BPP == 2 && OVL_REPLAY) || OVL_BPP == 1))
      $fatal(1, "display_top: unsupported overlay build OVL_BPP=%0d OVL_REPLAY=%0d", OVL_BPP, OVL_REPLAY);
`endif

  logic unused;
  assign unused = f_full;
endmodule
`default_nettype wire
