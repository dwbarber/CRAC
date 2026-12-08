// crac_core.sv: core GPU datapath integrating CSRs, 5-port psram_ctrl, display_top, raster_top,
// tri_feeder, geom_engine/obj_walker, port3_wc, and 4bpp tex_fetch across clk_core and clk_pix.
`default_nettype none
module crac_core #(
  parameter int F_CORE_MHZ = 50,
  parameter int T_PU_US    = 160,
  parameter bit ASSERT_NO_UNDERRUN = 1'b0,
  parameter bit SHADER_EN  = 1'b1,
  parameter bit GEOM_EN    = 1'b1,
  parameter bit STAGE_B_EN = 1'b1,
  parameter int PAL_RGB_BITS = 6,           // 6 (RGB222) or 12 (RGB444)
  parameter bit SCREENDOOR_EN = 1'b0,
  parameter bit PERF_EN       = 1'b0,
  parameter bit TEX_CACHE_EN  = 1'b0,
  parameter bit PSRAM_BUS2_EN = 1'b0,
  parameter bit ANIM_EN       = 1'b0,
  parameter bit CMDPROC_EN    = 1'b0,
  parameter bit COPY_EN       = 1'b0,
  parameter bit COMPUTE_EN    = 1'b0,
  parameter bit TENSOR_EN     = 1'b0,
  parameter bit RT_EN         = 1'b0,
  parameter bit SHADER_MT_EN  = 1'b0,
  parameter bit MIPMAP_EN     = 1'b0,
  parameter bit RT_FRAME_EN   = 1'b0,
  parameter bit OVERLAY_EN    = 1'b0,
  parameter int OVL_BPP       = 2,          // overlay plane: 2 bpp (default) or 1 bpp
  parameter bit OVL_REPLAY    = 1'b1,       // 1: replay line register; 0: refetch (OVL_BPP=1 only)
  parameter bit NEAR_CLIP_EN  = 1'b0
) (
  input  wire logic        clk_core,
  input  wire logic        rst_core_n,
  input  wire logic        clk_pix,
  input  wire logic        rst_pix_n,
  input  wire logic        csr_req,
  output logic             csr_gnt,
  input  wire logic        csr_we,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic             csr_rvalid,
  output logic [31:0]      csr_rdata,
  output logic             irq,
  // External CSR window (0x300-0x3FF)
  output logic             ext_req,
  output logic             ext_we,
  output logic [11:0]      ext_addr,
  output logic [31:0]      ext_wdata,
  input  wire logic [31:0] ext_rdata,
  // Boot FSM interface on P2 until boot_done
  input  wire logic        boot_done,
  input  wire logic [7:0]  boot_status,
  input  wire logic [11:0] pad_btn,
  input  wire logic        pad_present,
  input  wire logic        boot_req_valid,
  output logic             boot_req_ready,
  input  wire logic        boot_req_we,
  input  wire logic [24:0] boot_req_addr,
  input  wire logic [7:0]  boot_req_len,
  input  wire logic [7:0]  boot_wdata,
  output logic             boot_wready,
  output logic             boot_rvalid,
  output logic             boot_mdone,
  output logic             boot_fcopy_req,
  input  wire logic        boot_fcopy_ack,
  output logic             mem_ready,
  // External spare port P4
  input  wire logic        p4_req_valid,
  output logic             p4_req_ready,
  input  wire logic        p4_req_we,
  input  wire logic [24:0] p4_req_addr,
  input  wire logic [7:0]  p4_req_len,
  input  wire logic [7:0]  p4_wdata,
  output logic             p4_wready,
  output logic             p4_rvalid,
  output logic             p4_done,
  output logic [7:0]       mem_rdata,
  input  wire logic        force_bars,
  input  wire logic        btn_pause,
  input  wire logic        btn_step,
  input  wire logic        btn_next,
  output logic             qspi_sck,
  output logic [2:0]       qspi_cs_n,
  output logic [3:0]       qspi_sd_o,
  output logic [3:0]       qspi_sd_oe,
  input  wire logic [3:0]  qspi_sd_i,
  output logic             qspi1_sck,
  output logic             qspi1_cs_n,
  output logic [3:0]       qspi1_sd_o,
  output logic [3:0]       qspi1_sd_oe,
  input  wire logic [3:0]  qspi1_sd_i,
  output logic             vga_hs_n,
  output logic             vga_vs_n,
  output logic             vga_de,
  output logic [PAL_RGB_BITS-1:0] vga_rgb,
  output logic [71:0]      dbg_ids,
  output logic             dbg_frame_done,
  output logic             dbg_underrun
);
  // CSR register file
  logic [31:0] ctrl, feed_cfg, status, raster_cycles, push_data;
  logic [255:0] shader_prog;
  logic [5:0]  shader_len;
  logic [7:0]  frame_lsb;
  logic [3:0]  sck_div, sample_dly, cs_gap;
  logic [7:0]  burst_cap, cap_eff, flash_sr1, flash_sr2;
  logic [6:0]  scan_chunk, scan_wm;
  logic [24:0] fb0_base, fb1_base, z_base, feed_base;
  logic        pal_wr_en, pal_lo_wr_en, push_valid, push_ready;
  logic [3:0]  pal_wr_idx, pal_lo_wr_idx;
  logic [5:0]  pal_wr_data, pal_lo_wr_data;
  logic [1:0]  raster_opt, disp_opt;
  logic        tex_tiled_en;
  logic [20:0] screendoor;
  logic        perf_wr, anim_wr;
  logic [11:0] perf_addr, anim_addr;
  logic [31:0] perf_wdata, perf_rdata, anim_wdata, anim_rdata;
  logic        evt_vsync, evt_frame_done, evt_underrun;
  logic [15:0] underrun_count, ram_a_id, ram_b_id;
  logic [23:0] flash_jedec;
  logic        p3_wr, p3_wr_ack, p3_flush, p3_rd, p3_rd_ack, p3_busy;
  logic [24:0] p3_addr;
  logic [31:0] p3_wdata, p3_rd_data;
  logic        raw_go, raw_busy;
  logic [31:0] raw_op, raw_addr, raw_tx, raw_rx;

  logic        x_req, x_we, x_geom, x_cp, x_copy, x_comp, x_mac, x_rt, x_mip, x_ovl, x_geom_q, g_reg_wr;
  logic [11:0] x_addr;
  logic [31:0] x_wdata, x_rdata, g_reg_rdata, g_rd_q, cp_rdata, copy_rdata, comp_rdata, mac_rdata, rt_rdata;
  logic [31:0] ovl_rdata;
  logic [5:0]  mip_cfg;
  logic        csr_irq, cp_irq_ext, cp_busy, copy_busy, copy_done_evt;
  logic        comp_busy, comp_lsu_stall, comp_done_evt, mac_busy, mac_done_evt, rt_busy, rt_done_evt;
  logic        cp_csr_req, cp_csr_we, cp_csr_gnt, cp_csr_rvalid;
  logic [11:0] cp_csr_addr;
  logic [31:0] cp_csr_wdata;
  logic        s_csr_req, s_csr_gnt, s_csr_we, s_csr_rvalid;
  logic [11:0] s_csr_addr;
  logic [31:0] s_csr_wdata, s_csr_rdata;

  generate if (CMDPROC_EN) begin : g_cp_arb
    logic [31:0] arb_rdata;
    csr_arb u_cp_arb (
      .clk(clk_core), .rst_n(rst_core_n),
      .m0_req(csr_req), .m0_we(csr_we), .m0_addr(csr_addr), .m0_wdata(csr_wdata),
      .m0_gnt(csr_gnt), .m0_rvalid(csr_rvalid),
      .m1_req(cp_csr_req), .m1_we(cp_csr_we), .m1_addr(cp_csr_addr), .m1_wdata(cp_csr_wdata),
      .m1_gnt(cp_csr_gnt), .m1_rvalid(cp_csr_rvalid),
      .rdata(arb_rdata),
      .s_req(s_csr_req), .s_we(s_csr_we), .s_addr(s_csr_addr), .s_wdata(s_csr_wdata),
      .s_gnt(s_csr_gnt), .s_rvalid(s_csr_rvalid), .s_rdata(s_csr_rdata));
    assign csr_rdata = arb_rdata;
  end else begin : g_nocp_arb
    assign s_csr_req   = csr_req;
    assign s_csr_we    = csr_we;
    assign s_csr_addr  = csr_addr;
    assign s_csr_wdata = csr_wdata;
    assign csr_gnt     = s_csr_gnt;
    assign csr_rvalid  = s_csr_rvalid;
    assign csr_rdata   = s_csr_rdata;
    assign cp_csr_gnt    = 1'b0;
    assign cp_csr_rvalid = 1'b0;
    logic unused_cp_arb;
    assign unused_cp_arb = ^{cp_csr_req, cp_csr_we, cp_csr_addr, cp_csr_wdata};
  end endgenerate

  crac_csr #(.SCREENDOOR_EN(SCREENDOOR_EN), .PERF_EN(PERF_EN), .TEX_CACHE_EN(TEX_CACHE_EN),
             .ANIM_EN(ANIM_EN)) u_csr (.clk(clk_core), .rst_n(rst_core_n),
    .req(s_csr_req), .gnt(s_csr_gnt), .we(s_csr_we), .addr(s_csr_addr), .wdata(s_csr_wdata),
    .rvalid(s_csr_rvalid), .rdata(s_csr_rdata),
    .ctrl, .sck_div, .sample_dly, .burst_cap, .scan_chunk, .scan_wm, .cs_gap,
    .fb0_base, .fb1_base, .z_base, .feed_base, .feed_cfg, .pal_wr_en, .pal_wr_idx, .pal_wr_data,
    .pal_lo_wr_en, .pal_lo_wr_idx, .pal_lo_wr_data, .raster_opt, .tex_tiled_en, .disp_opt, .screendoor,
    .perf_wr, .perf_addr, .perf_wdata, .perf_rdata,
    .anim_wr, .anim_addr, .anim_wdata, .anim_rdata,
    .push_valid, .push_data, .push_ready, .irq(csr_irq), .shader_prog, .shader_len, .frame_lsb,
    .status, .evt_vsync, .evt_frame_done, .evt_underrun, .underrun_count, .raster_cycles, .cap_eff,
    .flash_jedec, .flash_sr1, .flash_sr2, .ram_a_id, .ram_b_id,
    .p3_wr, .p3_addr, .p3_wdata, .p3_wr_ack, .p3_flush, .p3_rd, .p3_rd_ack, .p3_rd_data, .p3_busy,
    .raw_go, .raw_op, .raw_addr, .raw_tx, .raw_rx, .raw_busy,
    .ext_req(x_req), .ext_we(x_we), .ext_addr(x_addr), .ext_wdata(x_wdata), .ext_rdata(x_rdata));
  assign irq = csr_irq || (CMDPROC_EN && cp_irq_ext);

  // 0x200-0x2FF: geom/obj; 0x300-0x31C: cp; 0x320-0x33C: copy; 0x340-0x35C: comp; 0x360-0x37C: mac; 0x380-0x39C: rt
  assign x_geom   = (x_addr[11:8] == 4'h2);
  assign x_cp     = CMDPROC_EN && (x_addr[11:5] == 7'b0011_000);
  assign x_copy   = COPY_EN    && (x_addr[11:5] == 7'b0011_001);
  assign x_comp   = COMPUTE_EN && (x_addr[11:5] == 7'b0011_010);
  assign x_mac    = TENSOR_EN  && (x_addr[11:5] == 7'b0011_011);
  assign x_rt     = RT_EN      && (x_addr[11:5] == 7'b0011_100);
  assign x_mip    = MIPMAP_EN  && (x_addr == crac_pkg::CSR_MIP_CTRL);
  // 0x3A4-0x3B0: overlay plane (word-aligned only; unaligned falls through to crac_csr)
  assign x_ovl    = OVERLAY_EN && (x_addr >= crac_pkg::CSR_OVL_CTRL) && (x_addr <= crac_pkg::CSR_OVL_STATUS)
                 && (x_addr[1:0] == 2'b00);
  assign g_reg_wr = x_req && x_we && x_geom && (x_addr[7:6] == 2'b00);
  assign ext_req  = x_req && !x_geom && !x_cp && !x_copy && !x_comp && !x_mac && !x_rt && !x_mip && !x_ovl;
  assign ext_we   = x_we;
  assign ext_addr = x_addr;
  assign ext_wdata = x_wdata;
  logic [31:0] obj_csr_rdata, obj_ctrl_rdata;
  logic [31:0] obj_csr_mux;
  logic        obj_reg_wr;
  assign obj_reg_wr = x_req && x_we && (x_addr[11:5] == 7'b0010_010); // 0x240..0x25C

  logic [4:0]  obj_count;
  logic        table_sel_next, table_sel_cur, obj_block_en, walker_en;
  logic [24:0] table_base0, table_base1;
  logic [24:0] obj_model_base, obj_tex_base;
  logic [11:0] obj_ntri;
  logic        obj_visible, obj_pad_en, obj_spin_en, obj_gouraud_ovr, obj_textured, obj_pal_ovr;
  logic [7:0]  obj_pal_offset, obj_ax, obj_ay, obj_az, obj_sp_ax, obj_sp_ay, obj_sp_az, obj_shader_sel;
  logic signed [15:0] obj_pos_x, obj_pos_y, obj_pos_z;
  logic [15:0] obj_scale;

  always @(*) begin
    case (x_addr[4:2])
      3'd0: obj_ctrl_rdata = {20'd0, walker_en, obj_block_en, table_sel_cur, table_sel_next, 3'd0, obj_count};
      3'd1: obj_ctrl_rdata = {7'd0, table_base0};
      3'd2: obj_ctrl_rdata = {7'd0, table_base1};
      3'd3: obj_ctrl_rdata = {7'd0, obj_tex_base};
      default: obj_ctrl_rdata = 32'd0;
    endcase
  end
  assign obj_csr_mux = (x_addr[7:5] == 3'b010) ? obj_csr_rdata : obj_ctrl_rdata;

  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) begin x_geom_q <= 1'b0; g_rd_q <= '0; mip_cfg <= 6'b000_11_0; end
    else begin
      if (MIPMAP_EN && x_req && x_we && x_mip) mip_cfg <= x_wdata[5:0];
      if (x_req) begin
        x_geom_q <= x_geom || x_cp || x_copy || x_comp || x_mac || x_rt || x_mip || x_ovl;
        if (x_cp)        g_rd_q <= cp_rdata;
        else if (x_copy) g_rd_q <= copy_rdata;
        else if (x_comp) g_rd_q <= comp_rdata;
        else if (x_mac)  g_rd_q <= mac_rdata;
        else if (x_rt)   g_rd_q <= rt_rdata;
        else if (x_mip)  g_rd_q <= {26'd0, mip_cfg};
        else if (x_ovl)  g_rd_q <= ovl_rdata;
        else if (x_addr[7:6] != 2'b00) g_rd_q <= obj_csr_mux;
        else g_rd_q <= (x_addr == crac_pkg::CSR_BOOT_STATUS) ? {24'd0, boot_status} : g_reg_rdata;
      end
    end
  assign x_rdata = x_geom_q ? g_rd_q : ext_rdata;

  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) begin
      obj_count      <= 5'd1;
      table_sel_next <= 1'b0;
      table_sel_cur  <= 1'b0;
      obj_block_en   <= 1'b0;
      walker_en      <= 1'b0;
      table_base0    <= crac_mem_pkg::TABLE0_DEFAULT;
      table_base1    <= crac_mem_pkg::TABLE1_DEFAULT;
    end else if (x_req && x_we && x_geom && (x_addr[7:5] == 3'b011)) begin
      case (x_addr[4:2])
        3'd0: begin
          obj_count      <= (x_wdata[4:0] > 5'd16) ? 5'd16 : x_wdata[4:0];
          table_sel_next <= x_wdata[8];
          obj_block_en   <= x_wdata[10];
          walker_en      <= x_wdata[11];
        end
        3'd1: table_base0 <= x_wdata[24:0];
        3'd2: table_base1 <= x_wdata[24:0];
        default: ;
      endcase
    end else if (evt_vsync) begin
      table_sel_cur <= table_sel_next;
    end

  // Memory controller (P0..P4)
  localparam int NP = 5;
  logic [NP-1:0]    m_valid, m_ready, m_we, m_wready, m_rvalid, m_done;
  logic [NP*25-1:0] m_addr;
  logic [NP*8-1:0]  m_len, m_wdata;
  logic [7:0]       m_rdata;
  logic             flash_quad;
  assign flash_quad = flash_sr2[1] && !feed_cfg[0];

  logic [NP-1:0]    m_port_busy, m_rvalid_b1;
  logic [7:0]       m_rdata1, m_p2_rdata, m_p3_rdata, m_p4_rdata;
  psram_ctrl #(.NP(NP), .F_CORE_MHZ(F_CORE_MHZ), .T_PU_US(T_PU_US), .PSRAM_BUS2_EN(PSRAM_BUS2_EN)) u_mem (
    .clk(clk_core), .rst_n(rst_core_n), .sck_div, .sample_dly, .cs_gap, .burst_cap, .flash_quad, .cap_eff,
    .req_valid(m_valid), .req_ready(m_ready), .req_we(m_we), .req_addr(m_addr), .req_len(m_len),
    .wdata(m_wdata), .wready(m_wready), .rdata(m_rdata), .rdata1(m_rdata1),
    .rvalid(m_rvalid), .rvalid_bus1(m_rvalid_b1), .done(m_done),
    .raw_go, .raw_cs(raw_op[28:27]), .raw_cmd(raw_op[7:0]), .raw_cmd_q(raw_op[17]),
    .raw_addr_en(raw_op[18]), .raw_addr_q(raw_op[19]), .raw_mode_en(raw_op[20]), .raw_data_q(raw_op[21]),
    .raw_we(raw_op[22]), .raw_addr(raw_addr[23:0]), .raw_mode(raw_addr[31:24]), .raw_dummy(raw_op[26:23]),
    .raw_nbytes(raw_op[31:29]), .raw_tx, .raw_rx, .raw_busy,
    .mem_ready, .flash_jedec, .flash_sr1, .flash_sr2, .ram_a_id, .ram_b_id,
    .sck(qspi_sck), .cs_n(qspi_cs_n), .sd_o(qspi_sd_o), .sd_oe(qspi_sd_oe), .sd_i(qspi_sd_i),
    .sck1(qspi1_sck), .cs1_n(qspi1_cs_n), .sd1_o(qspi1_sd_o), .sd1_oe(qspi1_sd_oe), .sd1_i(qspi1_sd_i),
    .dbg_port_busy(m_port_busy));
  assign m_p2_rdata = (PSRAM_BUS2_EN && m_rvalid_b1[2]) ? m_rdata1 : m_rdata;
  assign m_p3_rdata = (PSRAM_BUS2_EN && m_rvalid_b1[3]) ? m_rdata1 : m_rdata;
  assign m_p4_rdata = (PSRAM_BUS2_EN && m_rvalid_b1[4]) ? m_rdata1 : m_rdata;
  assign mem_rdata  = m_p4_rdata;

  logic        anim_scene_ovr, anim_scene_sel;
  logic [24:0] anim_model_off;
  logic signed [15:0] anim_pos_dx, anim_pos_dy;
  logic [7:0]  anim_scroll_u, anim_scroll_v;
  generate if (ANIM_EN) begin : g_anim
    anim_ctrl u_anim (
      .clk(clk_core), .rst_n(rst_core_n),
      .csr_wr(anim_wr), .csr_addr(anim_addr), .csr_wdata(anim_wdata), .csr_rdata(anim_rdata),
      .evt_frame_done(evt_frame_done), .pad_btn, .pad_present,
      .scene_ovr(anim_scene_ovr), .scene_sel(anim_scene_sel),
      .model_off(anim_model_off), .pos_dx(anim_pos_dx), .pos_dy(anim_pos_dy),
      .scroll_u(anim_scroll_u), .scroll_v(anim_scroll_v));
  end else begin : g_noanim
    assign anim_rdata = 32'd0;
    assign anim_scene_ovr = 1'b0; assign anim_scene_sel = 1'b0;
    assign anim_model_off = 25'd0; assign anim_pos_dx = 16'sd0; assign anim_pos_dy = 16'sd0;
    assign anim_scroll_u = 8'd0; assign anim_scroll_v = 8'd0;
    logic unused_anim;
    assign unused_anim = ^{anim_wr, anim_addr, anim_wdata};
  end endgenerate

  // Front/back framebuffer swap at vsync
  logic front, swap_pending, frame_done, swap_ack, front_next;
  assign front_next = swap_pending ? ~front : front;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) begin front <= 1'b0; swap_pending <= 1'b0; swap_ack <= 1'b0; end
    else begin
      swap_ack <= 1'b0;
      if (frame_done) swap_pending <= 1'b1;
      if (evt_vsync && swap_pending) begin front <= ~front; swap_pending <= 1'b0; swap_ack <= 1'b1; end
    end
  assign evt_frame_done = frame_done;

  // Overlay plane CSRs (0x3A4-0x3B0) and the frame shadow handed to display_top (latched at vsync)
  logic        ovl_underrun_evt, ovl_frame_on, ovl_running;
  logic        sh_ovl_en;
  logic [1:0]  sh_ovl_key;
  logic [15:0] sh_ovl_map;
  logic [24:7] sh_ovl_base;
  logic [7:0]  sh_ovl_y0, sh_ovl_nrows;
  generate if (OVERLAY_EN) begin : g_ovl_csr
    logic        ovl_wr, ovl_en;
    logic [1:0]  ovl_key;
    logic [15:0] ovl_map;
    logic [24:7] ovl_base;
    logic [7:0]  ovl_y0, ovl_h, nrows_c;
    logic [15:0] ovl_misses;
    assign ovl_wr  = x_req && x_we && x_ovl;
    assign nrows_c = (ovl_y0 >= 8'd240) ? 8'd0
                   : ((ovl_h > 8'd240 - ovl_y0) ? 8'd240 - ovl_y0 : ovl_h);
    always_ff @(posedge clk_core or negedge rst_core_n)
      if (!rst_core_n) begin
        sh_ovl_en <= 1'b0; sh_ovl_key <= 2'd0; sh_ovl_map <= 16'h7030;
        sh_ovl_base <= crac_mem_pkg::OVL_BUF_DEFAULT[24:7]; sh_ovl_y0 <= 8'd0; sh_ovl_nrows <= 8'd240;
      end else if (evt_vsync) begin
        sh_ovl_en <= ovl_en && ctrl[2]; sh_ovl_key <= ovl_key; sh_ovl_map <= ovl_map;
        sh_ovl_base <= ovl_base; sh_ovl_y0 <= ovl_y0; sh_ovl_nrows <= nrows_c;
      end
    always_ff @(posedge clk_core or negedge rst_core_n)
      if (!rst_core_n) begin
        ovl_en <= 1'b0; ovl_key <= 2'd0; ovl_map <= 16'h7030;
        ovl_base <= crac_mem_pkg::OVL_BUF_DEFAULT[24:7]; ovl_y0 <= 8'd0; ovl_h <= 8'd240;
        ovl_misses <= '0;
      end else begin
        if (ovl_wr && x_addr == crac_pkg::CSR_OVL_CTRL) begin
          ovl_en <= x_wdata[0]; ovl_key <= x_wdata[2:1]; ovl_map <= x_wdata[19:4];
        end
        if (ovl_wr && x_addr == crac_pkg::CSR_OVL_BASE) ovl_base <= x_wdata[24:7];
        if (ovl_wr && x_addr == crac_pkg::CSR_OVL_WIN) begin
          ovl_y0 <= x_wdata[7:0]; ovl_h <= x_wdata[15:8];
        end
        if (ovl_wr && x_addr == crac_pkg::CSR_OVL_STATUS) ovl_misses <= '0;
        else if (ovl_underrun_evt && ovl_misses != 16'hFFFF) ovl_misses <= ovl_misses + 1'b1;
      end
    always @(*) begin
      case (x_addr[3:2])
        2'b01:   ovl_rdata = {12'd0, ovl_map, 1'b0, ovl_key, ovl_en};          // 0x3A4
        2'b10:   ovl_rdata = {7'd0, ovl_base, 7'd0};                           // 0x3A8
        2'b11:   ovl_rdata = {16'd0, ovl_h, ovl_y0};                           // 0x3AC
        default: ovl_rdata = {14'd0, ovl_running, ovl_frame_on, ovl_misses};   // 0x3B0
      endcase
    end
  end else begin : g_no_ovl_csr
    assign sh_ovl_en = 1'b0; assign sh_ovl_key = 2'd0; assign sh_ovl_map = 16'd0;
    assign sh_ovl_base = '0; assign sh_ovl_y0 = 8'd0; assign sh_ovl_nrows = 8'd0;
    assign ovl_rdata = 32'd0;
    logic unused_ovl;
    assign unused_ovl = ^{ovl_underrun_evt, ovl_frame_on, ovl_running};
  end endgenerate

  // Display scanout (P0)
  logic [24:0] d_addr;
  logic [7:0]  d_len;
  logic        d_we;
  display_top #(.ASSERT_NO_UNDERRUN(ASSERT_NO_UNDERRUN), .PAL_RGB_BITS(PAL_RGB_BITS),
                .OVERLAY_EN(OVERLAY_EN), .OVL_BPP(OVL_BPP), .OVL_REPLAY(OVL_REPLAY)) u_disp (
    .clk_core, .rst_core_n, .scan_en(ctrl[2]), .test_pattern(ctrl[3] || force_bars),
    .scanline_en(disp_opt[0]), .soft_h_en(disp_opt[1]),
    .front_base(front_next ? fb1_base : fb0_base), .chunk(scan_chunk), .wm(scan_wm),
    .pal_wr_en, .pal_wr_idx, .pal_wr_data,
    .pal_lo_wr_en, .pal_lo_wr_idx, .pal_lo_wr_data, .vsync_evt(evt_vsync), .underrun_count,
    .req_valid(m_valid[0]), .req_ready(m_ready[0]), .req_we(d_we), .req_addr(d_addr), .req_len(d_len),
    .rvalid(m_rvalid[0]), .rdata(m_rdata), .done(m_done[0]),
    .ovl_en(sh_ovl_en), .ovl_key(sh_ovl_key), .ovl_map(sh_ovl_map), .ovl_base(sh_ovl_base),
    .ovl_y0(sh_ovl_y0), .ovl_h(sh_ovl_nrows),
    .ovl_underrun_evt, .ovl_frame_on, .ovl_running,
    .clk_pix, .rst_pix_n, .hs_n(vga_hs_n), .vs_n(vga_vs_n), .de(vga_de), .rgb(vga_rgb));
  assign m_we[0] = d_we; assign m_addr[0*25 +: 25] = d_addr; assign m_len[0*8 +: 8] = d_len;
  assign m_wdata[0*8 +: 8] = 8'h00;

  logic [15:0] ur_prev;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) ur_prev <= '0; else ur_prev <= underrun_count;
  assign evt_underrun = (underrun_count != ur_prev);

  // Rasterizer (P1) + scene source mux into raster FIFO
  logic        f_req_valid, f_req_ready, f_rvalid, f_done;
  logic [24:0] f_req_addr;
  logic [7:0]  f_req_len;
  logic        raster_busy, raster_at_hdr, rfifo_full, rf_empty, rf_pop, f_push, run;
  logic        geom_sel, geom_owns, walker_sel, walker_owns, g_push, w_push, geom_busy, walker_busy;
  logic        w_geom_owns_p2;
  logic [31:0] rf_rdata, f_push_data, g_push_data, w_push_data, scene_push_data;
  logic        scene_push_en;
  logic [3:0]  rf_count;
  assign run         = ctrl[0] && mem_ready && boot_done;
  assign geom_sel    = GEOM_EN && ctrl[10];
  assign walker_sel  = GEOM_EN && walker_en;
  assign walker_owns = GEOM_EN && (walker_en || walker_busy);
  assign geom_owns   = GEOM_EN && (ctrl[10] || geom_busy || walker_owns);
  assign scene_push_en   = ctrl[1] ? push_valid : (walker_owns ? (w_push || g_push) : (geom_owns ? g_push : f_push));
  assign scene_push_data = ctrl[1] ? push_data  : (walker_owns ? (w_push ? w_push_data : g_push_data)
                                                               : (geom_owns ? g_push_data : f_push_data));

  // Raster FIFO: fed by RASTER_PUSH (CTRL.scene_owner=1), walker/geom, or tri_feeder
  sync_fifo #(.W(32), .DEPTH(8)) u_rfifo (.clk(clk_core), .rst_n(rst_core_n),
    .wr_en(scene_push_en),
    .wdata(scene_push_data), .full(rfifo_full),
    .rd_en(rf_pop), .rdata(rf_rdata), .empty(rf_empty), .count(rf_count));
  assign push_ready = !rfifo_full;

  tri_feeder u_feed (.clk(clk_core), .rst_n(rst_core_n), .en(run && !ctrl[1] && !geom_owns), .feed_base,
    .pause(ctrl[6] || btn_pause), .step(ctrl[7] || btn_step), .next_anim(ctrl[8] || btn_next), .restart(ctrl[9]),
    .rf_free(4'd8 - rf_count), .push(f_push), .push_data(f_push_data),
    .req_valid(f_req_valid), .req_ready(f_req_ready), .req_addr(f_req_addr), .req_len(f_req_len),
    .rdata(m_p2_rdata), .rvalid(f_rvalid), .done(f_done));

  // Object table, walker, and geometry engine
  logic        g_req_valid, g_req_ready, g_rvalid, g_done, g_obj_done;
  logic [24:0] g_req_addr;
  logic [7:0]  g_req_len;
  logic        w_req_valid, w_req_ready, w_rvalid, w_done;
  logic [24:0] w_req_addr;
  logic [7:0]  w_req_len;
  logic        w_walk_wr, w_obj_start, w_obj_frame_begin;
  logic [2:0]  w_walk_idx;
  logic [31:0] w_walk_wdata;
  generate if (GEOM_EN) begin : g_geom
    obj_reg_block u_obj_blk (
      .clk(clk_core), .rst_n(rst_core_n),
      .csr_wr(obj_reg_wr), .csr_idx(x_addr[4:2]), .csr_wdata(x_wdata), .csr_rdata(obj_csr_rdata),
      .vsync_latch(evt_vsync), .walker_en(walker_owns),
      .walk_wr(w_walk_wr), .walk_idx(w_walk_idx), .walk_wdata(w_walk_wdata),
      .obj_model_base, .obj_ntri, .obj_visible, .obj_pad_en, .obj_spin_en,
      .obj_gouraud_ovr, .obj_textured, .obj_pal_ovr, .obj_pal_offset,
      .obj_pos_x, .obj_pos_y, .obj_pos_z, .obj_scale,
      .obj_ax, .obj_ay, .obj_az, .obj_sp_ax, .obj_sp_ay, .obj_sp_az,
      .obj_tex_base, .obj_shader_sel
    );
    obj_walker u_walker (
      .clk(clk_core), .rst_n(rst_core_n), .en(run && !ctrl[1] && geom_sel && walker_sel),
      .busy(walker_busy), .geom_owns_p2(w_geom_owns_p2),
      .obj_count, .table_sel_cur(anim_scene_ovr ? anim_scene_sel : table_sel_cur), .table_base0, .table_base1,
      .walk_wr(w_walk_wr), .walk_idx(w_walk_idx), .walk_wdata(w_walk_wdata),
      .obj_visible, .obj_ntri,
      .obj_start(w_obj_start), .obj_frame_begin(w_obj_frame_begin), .obj_done(g_obj_done),
      .rf_empty, .rf_full(rfifo_full), .raster_busy, .raster_at_hdr,
      .push(w_push), .push_data(w_push_data),
      .req_valid(w_req_valid), .req_ready(w_req_ready), .req_addr(w_req_addr), .req_len(w_req_len),
      .rdata(m_p2_rdata), .rvalid(w_rvalid), .done(w_done)
    );
    geom_engine #(.NEAR_CLIP_EN(NEAR_CLIP_EN)) u_geom (.clk(clk_core), .rst_n(rst_core_n), .en(run && !ctrl[1] && geom_sel && !walker_owns),
      .busy(geom_busy),
      .obj_en(obj_block_en || walker_owns), .obj_ext_ctrl(walker_owns),
      .obj_start(w_obj_start), .obj_frame_begin(walker_owns ? w_obj_frame_begin : 1'b1), .obj_emit_eof(!walker_owns),
      .obj_done(g_obj_done),
      .obj_model_base(obj_model_base + anim_model_off), .obj_ntri, .obj_visible, .obj_pad_en, .obj_spin_en,
      .obj_gouraud_ovr, .obj_textured, .obj_pal_ovr, .obj_pal_offset,
      .obj_pos_x(obj_pos_x + anim_pos_dx), .obj_pos_y(obj_pos_y + anim_pos_dy), .obj_pos_z, .obj_scale,
      .obj_ax, .obj_ay, .obj_sp_ax, .obj_sp_ay,
      .reg_wr(g_reg_wr), .reg_idx(x_addr[5:2]), .reg_wdata(x_wdata), .reg_rdata(g_reg_rdata),
      .pad_btn, .pad_present, .rf_full(rfifo_full), .push(g_push), .push_data(g_push_data),
      .req_valid(g_req_valid), .req_ready(g_req_ready), .req_addr(g_req_addr), .req_len(g_req_len),
      .rdata(m_p2_rdata), .rvalid(g_rvalid), .done(g_done));
  end else begin : g_nogeom
    assign geom_busy = 1'b0; assign walker_busy = 1'b0; assign w_geom_owns_p2 = 1'b0;
    assign g_push = 1'b0; assign g_push_data = '0; assign g_reg_rdata = '0;
    assign w_push = 1'b0; assign w_push_data = '0;
    assign g_req_valid = 1'b0; assign g_req_addr = '0; assign g_req_len = '0;
    assign w_req_valid = 1'b0; assign w_req_addr = '0; assign w_req_len = '0;
    assign w_walk_wr = 1'b0; assign w_walk_idx = '0; assign w_walk_wdata = '0;
    assign w_obj_start = 1'b0; assign w_obj_frame_begin = 1'b0;
    assign obj_csr_rdata = '0; assign g_obj_done = 1'b0;
    assign obj_model_base = '0; assign obj_tex_base = '0; assign obj_ntri = '0;
    assign obj_visible = 1'b0; assign obj_pad_en = 1'b0; assign obj_spin_en = 1'b0;
    assign obj_gouraud_ovr = 1'b0; assign obj_textured = 1'b0; assign obj_pal_ovr = 1'b0;
    assign obj_pal_offset = '0; assign obj_pos_x = '0; assign obj_pos_y = '0; assign obj_pos_z = '0;
    assign obj_scale = '0; assign obj_ax = '0; assign obj_ay = '0; assign obj_az = '0;
    assign obj_sp_ax = '0; assign obj_sp_ay = '0; assign obj_sp_az = '0; assign obj_shader_sel = '0;
    logic unused_g;
    assign unused_g = ^{g_req_ready, g_rvalid, g_done, w_req_ready, w_rvalid, w_done, g_reg_wr, pad_btn, pad_present};
  end endgenerate

  logic        r_we;
  logic [24:0] r_addr;
  logic [7:0]  r_len, r_wdata;
  logic        tex_frame_clr, tex_req_v, tex_resp_v, tex_busy, raster_sh_active;
  logic [7:0]  tex_u, tex_v;
  logic [1:0]  tex_lod;
  logic [3:0]  tex_data;
  raster_top #(.SHADER_EN(SHADER_EN), .UV_EN(STAGE_B_EN), .TEX_EN(STAGE_B_EN),
               .SCREENDOOR_EN(SCREENDOOR_EN), .MIPMAP_EN(MIPMAP_EN)) u_raster (
    .clk(clk_core), .rst_n(rst_core_n), .run, .swap_ack, .frame_done,
    .shader_prog, .shader_len, .frame_num(frame_lsb),
    .busy(raster_busy), .at_hdr(raster_at_hdr), .dbg_sh_active(raster_sh_active), .cycles(raster_cycles),
    .back_base(front ? fb0_base : fb1_base), .z_base, .clear_color_en(ctrl[4]), .clear_z_en(ctrl[5]),
    .clear_color(ctrl[15:12]), .clear_z(ctrl[23:16]),
    .bayer2_en(raster_opt[0]), .tex_jitter_en(raster_opt[1]), .sd_cfg(screendoor), .mip_cfg(mip_cfg),
    .rf_valid(!rf_empty), .rf_data(rf_rdata), .rf_ready(rf_pop),
    .tex_frame_clear(tex_frame_clr), .tex_req_valid(tex_req_v), .tex_u(tex_u), .tex_v(tex_v), .tex_lod(tex_lod),
    .tex_resp_valid(tex_resp_v), .tex_data(tex_data),
    .req_valid(m_valid[1]), .req_ready(m_ready[1]), .req_we(r_we), .req_addr(r_addr), .req_len(r_len),
    .wdata(r_wdata), .wready(m_wready[1]), .rdata(m_rdata), .rvalid(m_rvalid[1]), .done(m_done[1]));
  assign m_we[1] = r_we; assign m_addr[1*25 +: 25] = r_addr; assign m_len[1*8 +: 8] = r_len;
  assign m_wdata[1*8 +: 8] = r_wdata;

  // P2 mux: boot FSM until boot_done, then walker, geom_engine, or tri_feeder
  logic p2_is_walker, p2_is_geom;
  assign p2_is_walker        = walker_owns && !w_geom_owns_p2;
  assign p2_is_geom          = geom_owns && (!walker_owns || w_geom_owns_p2);
  assign m_valid[2]          = boot_done ? (p2_is_walker ? w_req_valid : (p2_is_geom ? g_req_valid : f_req_valid)) : boot_req_valid;
  assign m_we[2]             = boot_done ? 1'b0        : boot_req_we;
  assign m_addr[2*25 +: 25]  = boot_done ? (p2_is_walker ? w_req_addr  : (p2_is_geom ? g_req_addr  : f_req_addr))  : boot_req_addr;
  assign m_len[2*8 +: 8]     = boot_done ? (p2_is_walker ? w_req_len   : (p2_is_geom ? g_req_len   : f_req_len))   : boot_req_len;
  assign m_wdata[2*8 +: 8]   = boot_done ? 8'h00       : boot_wdata;
  assign f_req_ready         = boot_done && !geom_owns && m_ready[2];
  assign f_rvalid            = boot_done && !geom_owns && m_rvalid[2];
  assign f_done              = boot_done && !geom_owns && m_done[2];
  assign g_req_ready         = boot_done && p2_is_geom && m_ready[2];
  assign g_rvalid            = boot_done && p2_is_geom && m_rvalid[2];
  assign g_done              = boot_done && p2_is_geom && m_done[2];
  assign w_req_ready         = boot_done && p2_is_walker && m_ready[2];
  assign w_rvalid            = boot_done && p2_is_walker && m_rvalid[2];
  assign w_done              = boot_done && p2_is_walker && m_done[2];
  assign boot_req_ready      = !boot_done && m_ready[2];
  assign boot_wready         = !boot_done && m_wready[2];
  assign boot_rvalid         = !boot_done && m_rvalid[2];
  assign boot_mdone          = !boot_done && m_done[2];

  // Port 3 write-combine bridge
  port3_wc u_p3 (.clk(clk_core), .rst_n(rst_core_n),
    .wr(p3_wr), .wr_addr(p3_addr), .wr_data(p3_wdata), .wr_ack(p3_wr_ack), .flush(p3_flush),
    .rd(p3_rd), .rd_addr(p3_addr), .rd_ack(p3_rd_ack), .rd_data(p3_rd_data), .busy(p3_busy),
    .req_valid(m_valid[3]), .req_ready(m_ready[3]), .req_we(m_we[3]), .req_addr(m_addr[3*25 +: 25]),
    .req_len(m_len[3*8 +: 8]), .wdata(m_wdata[3*8 +: 8]), .wready(m_wready[3]), .rdata(m_p3_rdata),
    .rvalid(m_rvalid[3]), .done(m_done[3]));

  // P4 mux: 4bpp texel cache (when active) or external spare port
  logic        t_m_valid, t_m_ready, t_m_rvalid, t_m_done;
  logic [24:0] t_m_addr;
  logic [7:0]  t_m_len;
  generate if (STAGE_B_EN) begin : g_tex
    tex_fetch #(.TEX_CACHE_EN(TEX_CACHE_EN), .MIPMAP_EN(MIPMAP_EN)) u_tex (
      .clk(clk_core), .rst_n(rst_core_n), .frame_clear(tex_frame_clr), .tiled_en(tex_tiled_en),
      .req_valid(tex_req_v), .tex_base(obj_tex_base),
      .req_u(tex_u + anim_scroll_u), .req_v(tex_v + anim_scroll_v), .req_lod(tex_lod),
      .resp_valid(tex_resp_v), .texel_data(tex_data), .busy(tex_busy),
      .m_req_valid(t_m_valid), .m_req_ready(t_m_ready), .m_req_addr(t_m_addr), .m_req_len(t_m_len),
      .m_rvalid(t_m_rvalid), .m_rdata(m_p4_rdata), .m_done(t_m_done)
    );
  end else begin : g_notex
    assign tex_resp_v = 1'b0; assign tex_data = 4'd0; assign tex_busy = 1'b0;
    assign t_m_valid = 1'b0; assign t_m_addr = '0; assign t_m_len = '0;
    logic unused_tex;
    assign unused_tex = ^{tex_frame_clr, tex_tiled_en, tex_req_v, tex_u, tex_v, tex_lod, t_m_ready, t_m_rvalid, t_m_done};
  end endgenerate

  // Command processor (optional, off by default)
  logic        cp_m_valid, cp_m_ready, cp_m_rvalid, cp_m_done;
  logic [24:0] cp_m_addr;
  logic [7:0]  cp_m_len;
  generate if (CMDPROC_EN) begin : g_cp
    cmd_proc u_cp (
      .clk(clk_core), .rst_n(rst_core_n),
      .csr_wr(x_req && x_we && x_cp), .csr_addr(x_addr), .csr_wdata(x_wdata), .csr_rdata(cp_rdata),
      .evt_vsync,
      .busy_vec({rt_busy, mac_busy, comp_busy, copy_busy, geom_busy || walker_busy, raster_busy}),
      .ext_irq_evts({rt_done_evt, mac_done_evt, comp_done_evt, copy_done_evt}),
      .irq_ext(cp_irq_ext), .cp_busy,
      .m_csr_req(cp_csr_req), .m_csr_we(cp_csr_we), .m_csr_addr(cp_csr_addr), .m_csr_wdata(cp_csr_wdata),
      .m_csr_gnt(cp_csr_gnt), .m_csr_rvalid(cp_csr_rvalid),
      .m_req_valid(cp_m_valid), .m_req_ready(cp_m_ready), .m_req_addr(cp_m_addr), .m_req_len(cp_m_len),
      .m_rvalid(cp_m_rvalid), .m_rdata(m_p4_rdata), .m_done(cp_m_done));
  end else begin : g_nocp
    assign cp_rdata = 32'd0; assign cp_irq_ext = 1'b0; assign cp_busy = 1'b0;
    assign cp_csr_req = 1'b0; assign cp_csr_we = 1'b0; assign cp_csr_addr = 12'd0; assign cp_csr_wdata = 32'd0;
    assign cp_m_valid = 1'b0; assign cp_m_addr = 25'd0; assign cp_m_len = 8'd0;
    logic unused_cp;
    assign unused_cp = ^{cp_m_ready, cp_m_rvalid, cp_m_done, cp_csr_gnt, cp_csr_rvalid};
  end endgenerate

  // Copy/fill DMA engine (optional, off by default)
  logic        cpy_m_valid, cpy_m_ready, cpy_m_we, cpy_m_wready, cpy_m_rvalid, cpy_m_done;
  logic [24:0] cpy_m_addr;
  logic [7:0]  cpy_m_len, cpy_m_wdata;
  generate if (COPY_EN) begin : g_copy
    copy_engine u_copy (
      .clk(clk_core), .rst_n(rst_core_n),
      .csr_wr(x_req && x_we && x_copy), .csr_addr(x_addr), .csr_wdata(x_wdata), .csr_rdata(copy_rdata),
      .busy(copy_busy), .done_evt(copy_done_evt),
      .flash_quad(flash_quad), .fcopy_req(boot_fcopy_req), .fcopy_ack(boot_fcopy_ack),
      .m_req_valid(cpy_m_valid), .m_req_ready(cpy_m_ready), .m_req_we(cpy_m_we),
      .m_req_addr(cpy_m_addr), .m_req_len(cpy_m_len), .m_wdata(cpy_m_wdata),
      .m_wready(cpy_m_wready), .m_rdata(m_p4_rdata), .m_rvalid(cpy_m_rvalid), .m_done(cpy_m_done)
    );
  end else begin : g_nocopy
    assign copy_rdata = 32'd0; assign copy_busy = 1'b0; assign copy_done_evt = 1'b0;
    assign boot_fcopy_req = 1'b0;
    assign cpy_m_valid = 1'b0; assign cpy_m_we = 1'b0; assign cpy_m_addr = 25'd0;
    assign cpy_m_len = 8'd0; assign cpy_m_wdata = 8'd0;
    logic unused_cpy;
    assign unused_cpy = ^{cpy_m_ready, cpy_m_wready, cpy_m_rvalid, cpy_m_done, boot_fcopy_ack};
  end endgenerate

  // Compute unit (optional, off by default)
  logic        cmp_m_valid, cmp_m_ready, cmp_m_we, cmp_m_wready, cmp_m_rvalid, cmp_m_done;
  logic [24:0] cmp_m_addr;
  logic [7:0]  cmp_m_len, cmp_m_wdata;
  generate if (COMPUTE_EN) begin : g_comp
    compute_core #(.MT_EN(SHADER_MT_EN)) u_comp (
      .clk(clk_core), .rst_n(rst_core_n),
      .csr_wr(x_req && x_we && x_comp), .csr_addr(x_addr), .csr_wdata(x_wdata), .csr_rdata(comp_rdata),
      .busy(comp_busy), .lsu_stall(comp_lsu_stall), .done_evt(comp_done_evt),
      .m_req_valid(cmp_m_valid), .m_req_ready(cmp_m_ready), .m_req_we(cmp_m_we),
      .m_req_addr(cmp_m_addr), .m_req_len(cmp_m_len), .m_wdata(cmp_m_wdata),
      .m_wready(cmp_m_wready), .m_rdata(m_p4_rdata), .m_rvalid(cmp_m_rvalid), .m_done(cmp_m_done)
    );
  end else begin : g_nocomp
    assign comp_rdata = 32'd0; assign comp_busy = 1'b0;
    assign comp_lsu_stall = 1'b0; assign comp_done_evt = 1'b0;
    assign cmp_m_valid = 1'b0; assign cmp_m_we = 1'b0; assign cmp_m_addr = 25'd0;
    assign cmp_m_len = 8'd0; assign cmp_m_wdata = 8'd0;
    logic unused_cmp;
    assign unused_cmp = ^{cmp_m_ready, cmp_m_wready, cmp_m_rvalid, cmp_m_done};
  end endgenerate

  // Tensor streaming int8 MAC unit (optional, off by default)
  logic        mac_m_valid, mac_m_ready, mac_m_we, mac_m_wready, mac_m_rvalid, mac_m_done;
  logic [24:0] mac_m_addr;
  logic [7:0]  mac_m_len, mac_m_wdata;
  generate if (TENSOR_EN) begin : g_mac
    tensor_mac u_mac (
      .clk(clk_core), .rst_n(rst_core_n),
      .csr_wr(x_req && x_we && x_mac), .csr_addr(x_addr), .csr_wdata(x_wdata), .csr_rdata(mac_rdata),
      .busy(mac_busy), .done_evt(mac_done_evt),
      .m_req_valid(mac_m_valid), .m_req_ready(mac_m_ready), .m_req_we(mac_m_we),
      .m_req_addr(mac_m_addr), .m_req_len(mac_m_len), .m_wdata(mac_m_wdata),
      .m_wready(mac_m_wready), .m_rdata(m_p4_rdata), .m_rvalid(mac_m_rvalid), .m_done(mac_m_done)
    );
  end else begin : g_nomac
    assign mac_rdata = 32'd0; assign mac_busy = 1'b0; assign mac_done_evt = 1'b0;
    assign mac_m_valid = 1'b0; assign mac_m_we = 1'b0; assign mac_m_addr = 25'd0;
    assign mac_m_len = 8'd0; assign mac_m_wdata = 8'd0;
    logic unused_mac;
    assign unused_mac = ^{mac_m_ready, mac_m_wready, mac_m_rvalid, mac_m_done};
  end endgenerate

  // Ray-tracing unit (optional, off by default)
  logic        rt_m_valid, rt_m_ready, rt_m_we, rt_m_wready, rt_m_rvalid, rt_m_done;
  logic [24:0] rt_m_addr;
  logic [7:0]  rt_m_len, rt_m_wdata;
  generate if (RT_EN) begin : g_rt
    rt_unit #(.RT_FRAME_EN(RT_FRAME_EN)) u_rt (
      .clk(clk_core), .rst_n(rst_core_n),
      .csr_wr(x_req && x_we && x_rt), .csr_addr(x_addr), .csr_wdata(x_wdata), .csr_rdata(rt_rdata),
      .busy(rt_busy), .done_evt(rt_done_evt),
      .m_req_valid(rt_m_valid), .m_req_ready(rt_m_ready), .m_req_we(rt_m_we),
      .m_req_addr(rt_m_addr), .m_req_len(rt_m_len), .m_wdata(rt_m_wdata),
      .m_wready(rt_m_wready), .m_rdata(m_p4_rdata), .m_rvalid(rt_m_rvalid), .m_done(rt_m_done)
    );
  end else begin : g_nort
    assign rt_rdata = 32'd0; assign rt_busy = 1'b0; assign rt_done_evt = 1'b0;
    assign rt_m_valid = 1'b0; assign rt_m_we = 1'b0; assign rt_m_addr = 25'd0;
    assign rt_m_len = 8'd0; assign rt_m_wdata = 8'd0;
    logic unused_rt_g;
    assign unused_rt_g = ^{rt_m_ready, rt_m_wready, rt_m_rvalid, rt_m_done};
  end endgenerate

  // Shared Port 4 client_mux (0=tex, 1=cp, 2=copy, 3=lsu, 4=mac, 5=rt, 6=ext_p4)
  logic [6:0]    cm_valid, cm_ready, cm_we, cm_wready, cm_rvalid, cm_done;
  logic [7*25-1:0] cm_addr;
  logic [7*8-1:0]  cm_len, cm_wdata;

  assign cm_valid = {p4_req_valid, rt_m_valid, mac_m_valid, cmp_m_valid, cpy_m_valid, cp_m_valid, t_m_valid};
  assign cm_we    = {p4_req_we,    rt_m_we,    mac_m_we,    cmp_m_we,    cpy_m_we,    1'b0,       1'b0};
  assign cm_addr  = {p4_req_addr,  rt_m_addr,  mac_m_addr,  cmp_m_addr,  cpy_m_addr,  cp_m_addr,  t_m_addr};
  assign cm_len   = {p4_req_len,   rt_m_len,   mac_m_len,   cmp_m_len,   cpy_m_len,   cp_m_len,   t_m_len};
  assign cm_wdata = {p4_wdata,     rt_m_wdata, mac_m_wdata, cmp_m_wdata, cpy_m_wdata, 8'd0,       8'd0};

  client_mux #(.N(7), .HIGH_PRI_0(1'b1)) u_p4_mux (
    .clk(clk_core), .rst_n(rst_core_n),
    .c_valid(cm_valid), .c_ready(cm_ready), .c_we(cm_we), .c_addr(cm_addr),
    .c_len(cm_len), .c_wdata(cm_wdata), .c_wready(cm_wready), .c_rvalid(cm_rvalid), .c_done(cm_done),
    .m_valid(m_valid[4]), .m_ready(m_ready[4]), .m_we(m_we[4]),
    .m_addr(m_addr[4*25 +: 25]), .m_len(m_len[4*8 +: 8]), .m_wdata(m_wdata[4*8 +: 8]),
    .m_wready(m_wready[4]), .m_rvalid(m_rvalid[4]), .m_done(m_done[4])
  );

  assign t_m_ready    = cm_ready[0]; assign t_m_rvalid   = cm_rvalid[0]; assign t_m_done   = cm_done[0];
  assign cp_m_ready   = cm_ready[1]; assign cp_m_rvalid  = cm_rvalid[1]; assign cp_m_done  = cm_done[1];
  assign cpy_m_ready  = cm_ready[2]; assign cpy_m_wready = cm_wready[2];
  assign cpy_m_rvalid = cm_rvalid[2]; assign cpy_m_done  = cm_done[2];
  assign cmp_m_ready  = cm_ready[3]; assign cmp_m_wready = cm_wready[3];
  assign cmp_m_rvalid = cm_rvalid[3]; assign cmp_m_done  = cm_done[3];
  assign mac_m_ready  = cm_ready[4]; assign mac_m_wready = cm_wready[4];
  assign mac_m_rvalid = cm_rvalid[4]; assign mac_m_done  = cm_done[4];
  assign rt_m_ready   = cm_ready[5]; assign rt_m_wready  = cm_wready[5];
  assign rt_m_rvalid  = cm_rvalid[5]; assign rt_m_done   = cm_done[5];
  assign p4_req_ready = cm_ready[6]; assign p4_wready    = cm_wready[6];
  assign p4_rvalid    = cm_rvalid[6]; assign p4_done     = cm_done[6];
  logic unused_cm;
  assign unused_cm = ^{cm_wready[1:0]};

  // Performance counters (optional, off by default)
  generate if (PERF_EN) begin : g_perf
    perf_counters u_perf (
      .clk(clk_core), .rst_n(rst_core_n),
      .csr_wr(perf_wr), .csr_addr(perf_addr), .csr_wdata(perf_wdata), .csr_rdata(perf_rdata),
      .evt_raster_busy(raster_busy),
      .evt_geom_busy(geom_busy || walker_busy),
      .evt_tex_stall(tex_busy || comp_lsu_stall),
      .evt_shader_busy(raster_sh_active || comp_busy),
      .evt_link_busy(m_port_busy),
      .evt_frame_done(frame_done));
  end else begin : g_noperf
    assign perf_rdata = 32'd0;
    logic unused_perf_c;
    assign unused_perf_c = ^{perf_wr, perf_addr, perf_wdata, raster_sh_active, m_port_busy, comp_lsu_stall};
  end endgenerate

  // Status & debug outputs
  logic ur_sticky;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) ur_sticky <= 1'b0; else if (evt_underrun) ur_sticky <= 1'b1;
  assign dbg_ids = {flash_jedec, flash_sr2, flash_sr1, ram_a_id, ram_b_id};
  assign dbg_frame_done = frame_done;
  assign dbg_underrun = ur_sticky;
  assign status = {23'd0, geom_busy || walker_busy, boot_done, flash_sr2[1], rfifo_full, ur_sticky, swap_pending, front,
                   raster_busy, mem_ready};

  logic unused;
  assign unused = ^{m_wready[0], m_wready[2], ctrl[31:24], ctrl[11], feed_cfg[31:1], raw_op[16:8],
                    g_obj_done, obj_az, obj_sp_az, obj_shader_sel, tex_busy, m_rvalid_b1[1:0], m_rdata1,
                    cp_busy, copy_busy, copy_done_evt, comp_busy, comp_done_evt, mac_busy, mac_done_evt,
                    rt_busy, rt_done_evt};
endmodule
`default_nettype wire
