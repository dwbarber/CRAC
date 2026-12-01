// crac_core.sv: core GPU datapath integrating CSRs, 5-port PSRAM controller, display scanout,
// double-buffer swap, rasterizer, geometry engine, and triangle feeder.
`default_nettype none
module crac_core #(
  parameter int F_CORE_MHZ = 50,
  parameter int T_PU_US    = 160,
  parameter bit ASSERT_NO_UNDERRUN = 1'b0,
  parameter bit SHADER_EN  = 1'b1,
  parameter bit GEOM_EN    = 1'b1
) (
  input  wire logic        clk_core,
  input  wire logic        rst_core_n,
  input  wire logic        clk_pix,
  input  wire logic        rst_pix_n,
  // CSR bus (OBI subset)
  input  wire logic        csr_req,
  output logic             csr_gnt,
  input  wire logic        csr_we,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic             csr_rvalid,
  output logic [31:0]      csr_rdata,
  output logic             irq,
  // External CSR window (0x240-0x3FF)
  output logic             ext_req,
  output logic             ext_we,
  output logic [11:0]      ext_addr,
  output logic [31:0]      ext_wdata,
  input  wire logic [31:0] ext_rdata,
  // Boot loader interface (owns P2 until boot_done)
  input  wire logic        boot_done,
  input  wire logic [7:0]  boot_status,
  // Gamepad inputs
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
  output logic             mem_ready,
  // Auxiliary port P4
  input  wire logic        p4_req_valid,
  output logic             p4_req_ready,
  input  wire logic        p4_req_we,
  input  wire logic [24:0] p4_req_addr,
  input  wire logic [7:0]  p4_req_len,
  input  wire logic [7:0]  p4_wdata,
  output logic             p4_wready,
  output logic             p4_rvalid,
  output logic             p4_done,
  output logic [7:0]       mem_rdata,       // shared read data (P2 boot, P4)
  // board controls (FPGA buttons / switches; tie off on the ASIC)
  input  wire logic        force_bars,      // ORed into CTRL.test_pattern
  input  wire logic        btn_pause,
  input  wire logic        btn_step,
  input  wire logic        btn_next,
  // QSPI pins
  output logic             qspi_sck,
  output logic [2:0]       qspi_cs_n,
  output logic [3:0]       qspi_sd_o,
  output logic [3:0]       qspi_sd_oe,
  input  wire logic [3:0]  qspi_sd_i,
  // VGA (pixel domain)
  output logic             vga_hs_n,
  output logic             vga_vs_n,
  output logic             vga_de,
  output logic [5:0]       vga_rgb,
  // debug (FPGA LEDs / banner; unconnected on the ASIC)
  output logic [71:0]      dbg_ids,         // {flash JEDEC, SR2, SR1, RAM A id, RAM B id}
  output logic             dbg_frame_done,
  output logic             dbg_underrun
);
  // ------------------------------------------------------------ CSR
  logic [31:0] ctrl, feed_cfg, status, raster_cycles, push_data;
  logic [255:0] shader_prog;
  logic [5:0]  shader_len;
  logic [7:0]  frame_lsb;
  logic [3:0]  sck_div, sample_dly, cs_gap;
  logic [7:0]  burst_cap, cap_eff, flash_sr1, flash_sr2;
  logic [6:0]  scan_chunk, scan_wm;
  logic [24:0] fb0_base, fb1_base, z_base, feed_base;
  logic        pal_wr_en, push_valid, push_ready;
  logic [3:0]  pal_wr_idx;
  logic [5:0]  pal_wr_data;
  logic        evt_vsync, evt_frame_done, evt_underrun;
  logic [15:0] underrun_count, ram_a_id, ram_b_id;
  logic [23:0] flash_jedec;
  logic        p3_wr, p3_wr_ack, p3_flush, p3_rd, p3_rd_ack, p3_busy;
  logic [24:0] p3_addr;
  logic [31:0] p3_wdata, p3_rd_data;
  logic        raw_go, raw_busy;
  logic [31:0] raw_op, raw_addr, raw_tx, raw_rx;

  logic        x_req, x_we, x_geom, x_geom_q, g_reg_wr;
  logic [11:0] x_addr;
  logic [31:0] x_wdata, x_rdata, g_reg_rdata, g_rd_q;

  crac_csr u_csr (.clk(clk_core), .rst_n(rst_core_n),
    .req(csr_req), .gnt(csr_gnt), .we(csr_we), .addr(csr_addr), .wdata(csr_wdata),
    .rvalid(csr_rvalid), .rdata(csr_rdata),
    .ctrl, .sck_div, .sample_dly, .burst_cap, .scan_chunk, .scan_wm, .cs_gap,
    .fb0_base, .fb1_base, .z_base, .feed_base, .feed_cfg, .pal_wr_en, .pal_wr_idx, .pal_wr_data,
    .push_valid, .push_data, .push_ready, .irq, .shader_prog, .shader_len, .frame_lsb,
    .status, .evt_vsync, .evt_frame_done, .evt_underrun, .underrun_count, .raster_cycles, .cap_eff,
    .flash_jedec, .flash_sr1, .flash_sr2, .ram_a_id, .ram_b_id,
    .p3_wr, .p3_addr, .p3_wdata, .p3_wr_ack, .p3_flush, .p3_rd, .p3_rd_ack, .p3_rd_data, .p3_busy,
    .raw_go, .raw_op, .raw_addr, .raw_tx, .raw_rx, .raw_busy,
    .ext_req(x_req), .ext_we(x_we), .ext_addr(x_addr), .ext_wdata(x_wdata), .ext_rdata(x_rdata));

  // Decode 0x200-0x23F locally (geometry + BOOT_STATUS); forward 0x240-0x3FF on ext_*.
  assign x_geom   = (x_addr[11:6] == 6'b0010_00);
  assign g_reg_wr = x_req && x_we && x_geom;
  assign ext_req  = x_req && !x_geom;
  assign ext_we   = x_we;
  assign ext_addr = x_addr;
  assign ext_wdata = x_wdata;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) begin x_geom_q <= 1'b0; g_rd_q <= '0; end
    else if (x_req) begin
      x_geom_q <= x_geom;
      g_rd_q   <= (x_addr == crac_pkg::CSR_BOOT_STATUS) ? {24'd0, boot_status} : g_reg_rdata;
    end
  assign x_rdata = x_geom_q ? g_rd_q : ext_rdata;

  // ------------------------------------------------------------ memory controller
  localparam int NP = 5;
  logic [NP-1:0]    m_valid, m_ready, m_we, m_wready, m_rvalid, m_done;
  logic [NP*25-1:0] m_addr;
  logic [NP*8-1:0]  m_len, m_wdata;
  logic [7:0]       m_rdata;
  logic             flash_quad;
  assign flash_quad = flash_sr2[1] && !feed_cfg[0];

  psram_ctrl #(.NP(NP), .F_CORE_MHZ(F_CORE_MHZ), .T_PU_US(T_PU_US)) u_mem (
    .clk(clk_core), .rst_n(rst_core_n), .sck_div, .sample_dly, .cs_gap, .burst_cap, .flash_quad, .cap_eff,
    .req_valid(m_valid), .req_ready(m_ready), .req_we(m_we), .req_addr(m_addr), .req_len(m_len),
    .wdata(m_wdata), .wready(m_wready), .rdata(m_rdata), .rvalid(m_rvalid), .done(m_done),
    .raw_go, .raw_cs(raw_op[28:27]), .raw_cmd(raw_op[7:0]), .raw_cmd_q(raw_op[17]),
    .raw_addr_en(raw_op[18]), .raw_addr_q(raw_op[19]), .raw_mode_en(raw_op[20]), .raw_data_q(raw_op[21]),
    .raw_we(raw_op[22]), .raw_addr(raw_addr[23:0]), .raw_mode(raw_addr[31:24]), .raw_dummy(raw_op[26:23]),
    .raw_nbytes(raw_op[31:29]), .raw_tx, .raw_rx, .raw_busy,
    .mem_ready, .flash_jedec, .flash_sr1, .flash_sr2, .ram_a_id, .ram_b_id,
    .sck(qspi_sck), .cs_n(qspi_cs_n), .sd_o(qspi_sd_o), .sd_oe(qspi_sd_oe), .sd_i(qspi_sd_i));
  assign mem_rdata = m_rdata;

  // ------------------------------------------------------------ swap (front/back) at vsync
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

  // ------------------------------------------------------------ display (P0)
  logic [24:0] d_addr;
  logic [7:0]  d_len;
  logic        d_we;
  display_top #(.ASSERT_NO_UNDERRUN(ASSERT_NO_UNDERRUN)) u_disp (
    .clk_core, .rst_core_n, .scan_en(ctrl[2]), .test_pattern(ctrl[3] || force_bars),
    .front_base(front_next ? fb1_base : fb0_base), .chunk(scan_chunk), .wm(scan_wm),
    .pal_wr_en, .pal_wr_idx, .pal_wr_data, .vsync_evt(evt_vsync), .underrun_count,
    .req_valid(m_valid[0]), .req_ready(m_ready[0]), .req_we(d_we), .req_addr(d_addr), .req_len(d_len),
    .rvalid(m_rvalid[0]), .rdata(m_rdata), .done(m_done[0]),
    .clk_pix, .rst_pix_n, .hs_n(vga_hs_n), .vs_n(vga_vs_n), .de(vga_de), .rgb(vga_rgb));
  assign m_we[0] = d_we; assign m_addr[0*25 +: 25] = d_addr; assign m_len[0*8 +: 8] = d_len;
  assign m_wdata[0*8 +: 8] = 8'h00;

  logic [15:0] ur_prev;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) ur_prev <= '0; else ur_prev <= underrun_count;
  assign evt_underrun = (underrun_count != ur_prev);

  // ------------------------------------------------------------ raster (P1) + feeder (P2)
  logic        f_req_valid, f_req_ready, f_rvalid, f_done;
  logic [24:0] f_req_addr;
  logic [7:0]  f_req_len;
  logic        raster_busy, rfifo_full, rf_empty, rf_pop, f_push, run, geom_sel, geom_owns, g_push, geom_busy;
  logic [31:0] rf_rdata, f_push_data, g_push_data;
  logic [3:0]  rf_count;
  assign run = ctrl[0] && mem_ready && boot_done;
  // Hand off P2 and raster FIFO ownership cleanly when CTRL[10] (geom_en) clears.
  assign geom_sel  = GEOM_EN && ctrl[10];
  assign geom_owns = GEOM_EN && (ctrl[10] || geom_busy);

  // Raster FIFO mux: host RASTER_PUSH (CTRL[1]) | geom_engine | tri_feeder.
  sync_fifo #(.W(32), .DEPTH(8)) u_rfifo (.clk(clk_core), .rst_n(rst_core_n),
    .wr_en(ctrl[1] ? push_valid : (geom_owns ? g_push : f_push)),
    .wdata(ctrl[1] ? push_data : (geom_owns ? g_push_data : f_push_data)), .full(rfifo_full),
    .rd_en(rf_pop), .rdata(rf_rdata), .empty(rf_empty), .count(rf_count));
  assign push_ready = !rfifo_full;

  tri_feeder u_feed (.clk(clk_core), .rst_n(rst_core_n), .en(run && !ctrl[1] && !geom_owns), .feed_base,
    .pause(ctrl[6] || btn_pause), .step(ctrl[7] || btn_step), .next_anim(ctrl[8] || btn_next), .restart(ctrl[9]),
    .rf_free(4'd8 - rf_count), .push(f_push), .push_data(f_push_data),
    .req_valid(f_req_valid), .req_ready(f_req_ready), .req_addr(f_req_addr), .req_len(f_req_len),
    .rdata(m_rdata), .rvalid(f_rvalid), .done(f_done));

  // Geometry engine shares the raster FIFO and P2 seat with tri_feeder.
  logic        g_req_valid, g_req_ready, g_rvalid, g_done;
  logic [24:0] g_req_addr;
  logic [7:0]  g_req_len;
  generate if (GEOM_EN) begin : g_geom
    geom_engine u_geom (.clk(clk_core), .rst_n(rst_core_n), .en(run && !ctrl[1] && geom_sel), .busy(geom_busy),
      .reg_wr(g_reg_wr), .reg_idx(x_addr[5:2]), .reg_wdata(x_wdata), .reg_rdata(g_reg_rdata),
      .pad_btn, .pad_present, .rf_full(rfifo_full), .push(g_push), .push_data(g_push_data),
      .req_valid(g_req_valid), .req_ready(g_req_ready), .req_addr(g_req_addr), .req_len(g_req_len),
      .rdata(m_rdata), .rvalid(g_rvalid), .done(g_done));
  end else begin : g_nogeom
    assign geom_busy = 1'b0; assign g_push = 1'b0; assign g_push_data = '0; assign g_reg_rdata = '0;
    assign g_req_valid = 1'b0; assign g_req_addr = '0; assign g_req_len = '0;
    logic unused_g;
    assign unused_g = ^{g_req_ready, g_rvalid, g_done, g_reg_wr, pad_btn, pad_present};
  end endgenerate

  logic        r_we;
  logic [24:0] r_addr;
  logic [7:0]  r_len, r_wdata;
  raster_top #(.SHADER_EN(SHADER_EN)) u_raster (.clk(clk_core), .rst_n(rst_core_n), .run, .swap_ack, .frame_done,
    .shader_prog, .shader_len, .frame_num(frame_lsb),
    .busy(raster_busy), .cycles(raster_cycles),
    .back_base(front ? fb0_base : fb1_base), .z_base, .clear_color_en(ctrl[4]), .clear_z_en(ctrl[5]),
    .clear_color(ctrl[15:12]), .clear_z(ctrl[23:16]),
    .rf_valid(!rf_empty), .rf_data(rf_rdata), .rf_ready(rf_pop),
    .req_valid(m_valid[1]), .req_ready(m_ready[1]), .req_we(r_we), .req_addr(r_addr), .req_len(r_len),
    .wdata(r_wdata), .wready(m_wready[1]), .rdata(m_rdata), .rvalid(m_rvalid[1]), .done(m_done[1]));
  assign m_we[1] = r_we; assign m_addr[1*25 +: 25] = r_addr; assign m_len[1*8 +: 8] = r_len;
  assign m_wdata[1*8 +: 8] = r_wdata;

  // P2: boot FSM until boot_done, then the geometry engine (CTRL.geom_en) or the feeder
  assign m_valid[2]          = boot_done ? (geom_owns ? g_req_valid : f_req_valid) : boot_req_valid;
  assign m_we[2]             = boot_done ? 1'b0        : boot_req_we;
  assign m_addr[2*25 +: 25]  = boot_done ? (geom_owns ? g_req_addr : f_req_addr) : boot_req_addr;
  assign m_len[2*8 +: 8]     = boot_done ? (geom_owns ? g_req_len : f_req_len) : boot_req_len;
  assign m_wdata[2*8 +: 8]   = boot_done ? 8'h00       : boot_wdata;
  assign f_req_ready         = boot_done && !geom_owns && m_ready[2];
  assign f_rvalid            = boot_done && !geom_owns && m_rvalid[2];
  assign f_done              = boot_done && !geom_owns && m_done[2];
  assign g_req_ready         = boot_done && geom_owns && m_ready[2];
  assign g_rvalid            = boot_done && geom_owns && m_rvalid[2];
  assign g_done              = boot_done && geom_owns && m_done[2];
  assign boot_req_ready      = !boot_done && m_ready[2];
  assign boot_wready         = !boot_done && m_wready[2];
  assign boot_rvalid         = !boot_done && m_rvalid[2];
  assign boot_mdone          = !boot_done && m_done[2];

  // ------------------------------------------------------------ port 3
  port3_wc u_p3 (.clk(clk_core), .rst_n(rst_core_n),
    .wr(p3_wr), .wr_addr(p3_addr), .wr_data(p3_wdata), .wr_ack(p3_wr_ack), .flush(p3_flush),
    .rd(p3_rd), .rd_addr(p3_addr), .rd_ack(p3_rd_ack), .rd_data(p3_rd_data), .busy(p3_busy),
    .req_valid(m_valid[3]), .req_ready(m_ready[3]), .req_we(m_we[3]), .req_addr(m_addr[3*25 +: 25]),
    .req_len(m_len[3*8 +: 8]), .wdata(m_wdata[3*8 +: 8]), .wready(m_wready[3]), .rdata(m_rdata),
    .rvalid(m_rvalid[3]), .done(m_done[3]));

  // ------------------------------------------------------------ P4 spare (exported)
  assign m_valid[4] = p4_req_valid; assign m_we[4] = p4_req_we; assign m_addr[4*25 +: 25] = p4_req_addr;
  assign m_len[4*8 +: 8] = p4_req_len; assign m_wdata[4*8 +: 8] = p4_wdata;
  assign p4_req_ready = m_ready[4]; assign p4_wready = m_wready[4]; assign p4_rvalid = m_rvalid[4];
  assign p4_done = m_done[4];

  // ------------------------------------------------------------ status
  logic ur_sticky;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) ur_sticky <= 1'b0; else if (evt_underrun) ur_sticky <= 1'b1;
  assign dbg_ids = {flash_jedec, flash_sr2, flash_sr1, ram_a_id, ram_b_id};
  assign dbg_frame_done = frame_done;
  assign dbg_underrun = ur_sticky;
  assign status = {23'd0, geom_busy, boot_done, flash_sr2[1], rfifo_full, ur_sticky, swap_pending, front,
                   raster_busy, mem_ready};

  logic unused;
  assign unused = ^{m_wready[0], m_wready[2], ctrl[31:24], ctrl[11], feed_cfg[31:1], raw_op[16:8]};
endmodule
`default_nettype wire
