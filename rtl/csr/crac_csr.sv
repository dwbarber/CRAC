// crac_csr.sv: OBI-subset CSR register file (0x000-0x1FC local, 0x200-0x3FF external window).
// Stalls gnt while a port-3 write/read, RASTER_PUSH, or external access is pending.
`default_nettype none
module crac_csr #(
  parameter bit SCREENDOOR_EN = 1'b0,
  parameter bit PERF_EN       = 1'b0,
  parameter bit TEX_CACHE_EN  = 1'b0,
  parameter bit ANIM_EN       = 1'b0
) (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        req,
  output logic             gnt,
  input  wire logic        we,
  input  wire logic [11:0] addr,
  input  wire logic [31:0] wdata,
  output logic             rvalid,
  output logic [31:0]      rdata,
  output logic [31:0]      ctrl,
  output logic [3:0]       sck_div,
  output logic [3:0]       sample_dly,
  output logic [7:0]       burst_cap,
  output logic [6:0]       scan_chunk,
  output logic [6:0]       scan_wm,
  output logic [3:0]       cs_gap,
  output logic [24:0]      fb0_base, fb1_base, z_base, feed_base,
  output logic [31:0]      feed_cfg,
  output logic             pal_wr_en,
  output logic [3:0]       pal_wr_idx,
  output logic [5:0]       pal_wr_data,
  output logic             pal_lo_wr_en,
  output logic [3:0]       pal_lo_wr_idx,
  output logic [5:0]       pal_lo_wr_data,
  output logic [1:0]       raster_opt,
  output logic             tex_tiled_en,
  output logic [1:0]       disp_opt,
  output logic [20:0]      screendoor,
  output logic             perf_wr,
  output logic [11:0]      perf_addr,
  output logic [31:0]      perf_wdata,
  input  wire logic [31:0] perf_rdata,
  output logic             anim_wr,
  output logic [11:0]      anim_addr,
  output logic [31:0]      anim_wdata,
  input  wire logic [31:0] anim_rdata,
  output logic             push_valid,
  output logic [31:0]      push_data,
  input  wire logic        push_ready,
  output logic             irq,
  output logic [255:0]     shader_prog,
  output logic [5:0]       shader_len,
  output logic [7:0]       frame_lsb,
  input  wire logic [31:0] status,
  input  wire logic        evt_vsync, evt_frame_done, evt_underrun,
  input  wire logic [15:0] underrun_count,
  input  wire logic [31:0] raster_cycles,
  input  wire logic [7:0]  cap_eff,
  input  wire logic [23:0] flash_jedec,
  input  wire logic [7:0]  flash_sr1, flash_sr2,
  input  wire logic [15:0] ram_a_id, ram_b_id,
  output logic             p3_wr,
  output logic [24:0]      p3_addr,
  output logic [31:0]      p3_wdata,
  input  wire logic        p3_wr_ack,
  output logic             p3_flush,
  output logic             p3_rd,
  input  wire logic        p3_rd_ack,
  input  wire logic [31:0] p3_rd_data,
  input  wire logic        p3_busy,
  output logic             raw_go,
  output logic [31:0]      raw_op,         // {nbytes[2:0], cs[1:0], dummy[3:0], we, data_q, mode_en, addr_q, addr_en, cmd_q, rsvd[8:0], cmd[7:0]}
  output logic [31:0]      raw_addr,       // {mode[7:0], addr[23:0]}
  output logic [31:0]      raw_tx,
  input  wire logic [31:0] raw_rx,
  input  wire logic        raw_busy,
  output logic             ext_req,
  output logic             ext_we,
  output logic [11:0]      ext_addr,
  output logic [31:0]      ext_wdata,
  input  wire logic [31:0] ext_rdata
);
  localparam logic [31:0] VERSION    = 32'h0002_0000;
  // Reset value: scanout_en | clear_color_en | clear_z_en | clear_z=0xFF (run=0)
  localparam logic [31:0] CTRL_RESET = 32'h00FF_0034;

  logic [31:0] irq_status, irq_en, frame_count, vsync_count;
  logic        pend_rd3, pend_wr3, pend_push, pend_ext;
  logic [31:0] rd_q;
  logic        rv_q;

  // Read mux
  logic [31:0] rmux;
  always @(*) begin
    rmux = 32'h0;
    case (addr)
      crac_pkg::CSR_ID:             rmux = crac_pkg::CRAC_ID;
      crac_pkg::CSR_VERSION:        rmux = VERSION;
      crac_pkg::CSR_CTRL:           rmux = ctrl;
      crac_pkg::CSR_STATUS:         rmux = status;
      crac_pkg::CSR_IRQ_STATUS:     rmux = irq_status;
      crac_pkg::CSR_IRQ_EN:         rmux = irq_en;
      crac_pkg::CSR_FRAME_COUNT:    rmux = frame_count;
      crac_pkg::CSR_VSYNC_COUNT:    rmux = vsync_count;
      crac_pkg::CSR_UNDERRUN_COUNT: rmux = {16'd0, underrun_count};
      crac_pkg::CSR_RASTER_CYCLES:  rmux = raster_cycles;
      12'h030:                      rmux = {8'd0, flash_jedec};
      12'h034:                      rmux = {ram_b_id, ram_a_id};
      12'h038:                      rmux = {16'd0, flash_sr2, flash_sr1};
      crac_pkg::CSR_SCK_DIV:        rmux = {28'd0, sck_div};
      crac_pkg::CSR_SAMPLE_DLY:     rmux = {28'd0, sample_dly};
      crac_pkg::CSR_BURST_CAP:      rmux = {8'd0, cap_eff, 8'd0, burst_cap};
      crac_pkg::CSR_SCANOUT_CFG:    rmux = {17'd0, scan_wm, 1'b0, scan_chunk};
      crac_pkg::CSR_CS_GAP:         rmux = {28'd0, cs_gap};
      crac_pkg::CSR_FB0_BASE:       rmux = {7'd0, fb0_base};
      crac_pkg::CSR_FB1_BASE:       rmux = {7'd0, fb1_base};
      crac_pkg::CSR_Z_BASE:         rmux = {7'd0, z_base};
      crac_pkg::CSR_FEED_BASE:      rmux = {7'd0, feed_base};
      crac_pkg::CSR_FEED_CFG:       rmux = feed_cfg;
      crac_pkg::CSR_PORT3_ADDR:     rmux = {7'd0, p3_addr};
      crac_pkg::CSR_PORT3_CTRL:     rmux = {30'd0, p3_busy, 1'b0};
      crac_pkg::CSR_RAW_CTRL:       rmux = {30'd0, raw_busy, 1'b0};
      12'h104:                      rmux = raw_op;
      12'h108:                      rmux = raw_addr;
      12'h10C:                      rmux = raw_tx;
      12'h110:                      rmux = raw_rx;
      crac_pkg::CSR_SHADER_LEN:     rmux = {26'd0, shader_len};
      crac_pkg::CSR_RASTER_OPT:     rmux = {29'd0, TEX_CACHE_EN ? tex_tiled_en : 1'b0, raster_opt};
      crac_pkg::CSR_DISP_OPT:       rmux = {30'd0, disp_opt};
      crac_pkg::CSR_SCREENDOOR:     rmux = SCREENDOOR_EN ? {11'd0, screendoor} : 32'h0;
      default:
        if (addr >= crac_pkg::CSR_PALETTE0 && addr < crac_pkg::CSR_PALETTE0 + 12'h040)
          rmux = 32'h0;
        else if (addr >= crac_pkg::CSR_SHADER_PROG0 && addr < crac_pkg::CSR_SHADER_PROG0 + 12'h020)
          rmux = shader_prog[addr[4:2]*32 +: 32];
        else if (PERF_EN && addr >= crac_pkg::CSR_PERF_CTRL && addr <= crac_pkg::CSR_PERF_LINK_P4)
          rmux = perf_rdata;
        else if (ANIM_EN && addr >= crac_pkg::CSR_ANIM_CTRL && addr <= crac_pkg::CSR_ANIM_TEX_SCROLL)
          rmux = anim_rdata;
    endcase
  end

  logic is_ext, is_wd3, is_rd3, is_push;
  assign is_ext  = (addr >= 12'h200);
  assign is_wd3  = (addr == crac_pkg::CSR_PORT3_WDATA);
  assign is_rd3  = (addr == crac_pkg::CSR_PORT3_RDATA);
  assign is_push = (addr == crac_pkg::CSR_RASTER_PUSH);

  logic busy_slot;
  assign busy_slot = pend_rd3 || pend_wr3 || pend_push || pend_ext || rv_q;
  assign gnt = req && !busy_slot;

  assign p3_wr      = pend_wr3;
  assign p3_rd      = pend_rd3;
  assign push_valid = pend_push;
  assign rvalid     = rv_q;
  assign rdata      = rd_q;
  assign irq        = |(irq_status & irq_en);
  assign frame_lsb  = frame_count[7:0];
  assign ext_req    = gnt && is_ext;
  assign ext_we     = we;
  assign ext_addr   = addr;
  assign ext_wdata  = wdata;
  assign perf_wr    = PERF_EN && gnt && we && (addr >= crac_pkg::CSR_PERF_CTRL) && (addr <= crac_pkg::CSR_PERF_LINK_P4);
  assign perf_addr  = addr;
  assign perf_wdata = wdata;
  assign anim_wr    = ANIM_EN && gnt && we && (addr >= crac_pkg::CSR_ANIM_CTRL) && (addr <= crac_pkg::CSR_ANIM_TEX_SCROLL);
  assign anim_addr  = addr;
  assign anim_wdata = wdata;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      ctrl <= CTRL_RESET; sck_div <= 4'd1; sample_dly <= 4'd3; burst_cap <= 8'd0;
      scan_chunk <= 7'd16; scan_wm <= 7'd48; cs_gap <= 4'd1;
      fb0_base <= crac_mem_pkg::FB0_DEFAULT; fb1_base <= crac_mem_pkg::FB1_DEFAULT;
      z_base <= crac_mem_pkg::Z_DEFAULT; feed_base <= crac_mem_pkg::TRI_DEFAULT; feed_cfg <= '0;
      pal_wr_en <= 1'b0; pal_wr_idx <= '0; pal_wr_data <= '0; push_data <= '0;
      pal_lo_wr_en <= 1'b0; pal_lo_wr_idx <= '0; pal_lo_wr_data <= '0;
      raster_opt <= 2'd0; disp_opt <= 2'd0;
      irq_status <= '0; irq_en <= '0; frame_count <= '0; vsync_count <= '0;
      p3_addr <= '0; p3_wdata <= '0; p3_flush <= 1'b0;
      raw_go <= 1'b0; raw_op <= '0; raw_addr <= '0; raw_tx <= '0; shader_prog <= '0; shader_len <= '0;
      pend_rd3 <= 1'b0; pend_wr3 <= 1'b0; pend_push <= 1'b0; pend_ext <= 1'b0;
      rd_q <= '0; rv_q <= 1'b0;
    end else begin
      pal_wr_en <= 1'b0; pal_lo_wr_en <= 1'b0; p3_flush <= 1'b0; raw_go <= 1'b0; rv_q <= 1'b0;
      // W1P bits: step, next_anim, feed_restart
      ctrl[7] <= 1'b0; ctrl[8] <= 1'b0; ctrl[9] <= 1'b0;
      if (evt_vsync)      vsync_count <= vsync_count + 1'b1;
      if (evt_frame_done) frame_count <= frame_count + 1'b1;
      irq_status <= irq_status | {29'd0, evt_underrun, evt_frame_done, evt_vsync};

      if (pend_wr3 && p3_wr_ack)  begin pend_wr3 <= 1'b0; p3_addr <= p3_addr + 25'd4; rv_q <= 1'b1; rd_q <= '0; end
      if (pend_rd3 && p3_rd_ack)  begin pend_rd3 <= 1'b0; p3_addr <= p3_addr + 25'd4; rv_q <= 1'b1; rd_q <= p3_rd_data; end
      if (pend_push && push_ready) begin pend_push <= 1'b0; rv_q <= 1'b1; rd_q <= '0; end
      if (pend_ext)               begin pend_ext <= 1'b0; rv_q <= 1'b1; rd_q <= ext_rdata; end

      if (gnt) begin
        if (is_ext)                 pend_ext <= 1'b1;
        else if (we && is_wd3)      begin pend_wr3 <= 1'b1; p3_wdata <= wdata; end
        else if (!we && is_rd3)     pend_rd3 <= 1'b1;
        else if (we && is_push)     begin pend_push <= 1'b1; push_data <= wdata; end
        else begin
          rv_q <= 1'b1;
          rd_q <= we ? 32'h0 : rmux;
          if (we) begin
            case (addr)
              crac_pkg::CSR_CTRL:        ctrl <= wdata;
              crac_pkg::CSR_IRQ_STATUS:  irq_status <= (irq_status & ~wdata) | {29'd0, evt_underrun, evt_frame_done, evt_vsync};  // new events win over the W1C
              crac_pkg::CSR_IRQ_EN:      irq_en <= wdata;
              crac_pkg::CSR_SCK_DIV:     sck_div <= (wdata[3:0] == 4'd0) ? 4'd1 : ((wdata[3:0] > 4'd8) ? 4'd8 : wdata[3:0]);
              crac_pkg::CSR_SAMPLE_DLY:  sample_dly <= wdata[3:0];
              crac_pkg::CSR_BURST_CAP:   burst_cap <= wdata[7:0];
              crac_pkg::CSR_SCANOUT_CFG: begin scan_chunk <= wdata[6:0]; scan_wm <= wdata[14:8]; end
              crac_pkg::CSR_CS_GAP:      cs_gap <= wdata[3:0];
              crac_pkg::CSR_FB0_BASE:    fb0_base <= wdata[24:0];
              crac_pkg::CSR_FB1_BASE:    fb1_base <= wdata[24:0];
              crac_pkg::CSR_Z_BASE:      z_base <= wdata[24:0];
              crac_pkg::CSR_FEED_BASE:   feed_base <= wdata[24:0];
              crac_pkg::CSR_FEED_CFG:    feed_cfg <= wdata;
              crac_pkg::CSR_PORT3_ADDR:  p3_addr <= wdata[24:0];
              crac_pkg::CSR_PORT3_CTRL:  p3_flush <= wdata[0];
              crac_pkg::CSR_RAW_CTRL:    raw_go <= wdata[0];
              12'h104:                   raw_op <= wdata;
              12'h108:                   raw_addr <= wdata;
              12'h10C:                   raw_tx <= wdata;
              crac_pkg::CSR_SHADER_LEN:  shader_len <= (wdata[5:0] > 6'd32) ? 6'd32 : wdata[5:0];
              crac_pkg::CSR_RASTER_OPT:  raster_opt <= wdata[1:0];
              crac_pkg::CSR_DISP_OPT:    disp_opt   <= wdata[1:0];
              default:
                if (addr >= crac_pkg::CSR_PALETTE0 && addr < crac_pkg::CSR_PALETTE0 + 12'h040) begin
                  pal_wr_en <= 1'b1; pal_wr_idx <= addr[5:2]; pal_wr_data <= wdata[5:0];
                end else if (addr >= crac_pkg::CSR_PALETTE_LO0 && addr < crac_pkg::CSR_PALETTE_LO0 + 12'h040) begin
                  pal_lo_wr_en <= 1'b1; pal_lo_wr_idx <= addr[5:2]; pal_lo_wr_data <= wdata[5:0];
                end else if (addr >= crac_pkg::CSR_SHADER_PROG0 && addr < crac_pkg::CSR_SHADER_PROG0 + 12'h020)
                  shader_prog[addr[4:2]*32 +: 32] <= wdata;
            endcase
          end
        end
      end
    end
  generate if (SCREENDOOR_EN) begin : g_sd
    logic [20:0] sd_q;
    always_ff @(posedge clk or negedge rst_n)
      if (!rst_n) sd_q <= 21'd0;
      else if (gnt && we && (addr == crac_pkg::CSR_SCREENDOOR)) sd_q <= wdata[20:0];
    assign screendoor = sd_q;
  end else begin : g_nosd
    assign screendoor = 21'd0;
  end endgenerate
  generate if (TEX_CACHE_EN) begin : g_tc_csr
    logic tex_tiled_q;
    always_ff @(posedge clk or negedge rst_n)
      if (!rst_n) tex_tiled_q <= 1'b0;
      else if (gnt && we && (addr == crac_pkg::CSR_RASTER_OPT)) tex_tiled_q <= wdata[2];
    assign tex_tiled_en = tex_tiled_q;
  end else begin : g_notc_csr
    assign tex_tiled_en = 1'b0;
  end endgenerate
  logic unused_perf;
  assign unused_perf = ^{perf_rdata, anim_rdata};
endmodule
`default_nettype wire
