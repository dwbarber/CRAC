// top_raster.sv: Basys 3 standalone rasterizer + scanout top (RGB444) feeding scenes from scene_rom into PSRAM.
// Controls: sw[2:0] scene | sw[3] bars | sw[4] SCK 25/12.5 MHz | sw[8:5] sample_dly | btnC reset.
`default_nettype none
module top_raster #(
  parameter int F_CORE_MHZ = 50,
  parameter int T_PU_US    = 160
) (
  input  wire logic       clk,
  input  wire logic       btnC,
  input  wire logic [8:0] sw,
  output logic      [7:0] led,
  inout  wire logic [7:0] JB,
  output logic      [3:0] vgaRed, vgaGreen, vgaBlue,
  output logic            Hsync, Vsync
);
  logic clk_core, clk_pix, locked, rst_core_n, rst_pix_n;
  clocks u_clk (.clk100(clk), .rst(btnC), .clk_core, .clk_pix, .locked);
  rst_sync u_rc (.clk(clk_core), .arst_n(locked && !btnC), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(locked && !btnC), .rst_n(rst_pix_n));

  logic [8:0] sw_s;
  sync2 #(.W(9)) u_sw_sync (.clk(clk_core), .rst_n(rst_core_n), .d(sw), .q(sw_s));

  // ---------------- QSPI Pmod on JB (pins 1..4 = JB[0..3], pins 7..10 = JB[4..7])
  logic       sck;
  logic [2:0] cs_n;
  logic [3:0] sd_o, sd_oe, sd_i;
  assign JB[0] = cs_n[0];
  assign JB[1] = sd_oe[0] ? sd_o[0] : 1'bz;
  assign JB[2] = sd_oe[1] ? sd_o[1] : 1'bz;
  assign JB[3] = sck;
  assign JB[4] = sd_oe[2] ? sd_o[2] : 1'bz;
  assign JB[5] = sd_oe[3] ? sd_o[3] : 1'bz;
  assign JB[6] = cs_n[1];
  assign JB[7] = cs_n[2];
  assign sd_i  = {JB[5], JB[4], JB[2], JB[1]};

  // ---------------- PSRAM controller (NP=5; P0 scanout, P1 raster, P2..P4 tied off)
  localparam int NP = 5;
  logic [NP-1:0]    m_valid, m_ready, m_we, m_wready, m_rvalid, m_done;
  logic [NP*25-1:0] m_addr;
  logic [NP*8-1:0]  m_len, m_wdata;
  assign m_valid[4:2]          = 3'b000;
  assign m_we[4:2]             = 3'b000;
  assign m_addr[2*25 +: 3*25]  = {3*25{1'b0}};
  assign m_len[2*8 +: 3*8]     = {3*8{1'b0}};
  assign m_wdata[2*8 +: 3*8]   = {3*8{1'b0}};
  logic [7:0]       m_rdata, cap_eff, flash_sr1, flash_sr2;
  logic [23:0]      flash_jedec;
  logic [15:0]      ram_a_id, ram_b_id;
  logic [31:0]      raw_rx;
  logic             raw_busy, mem_ready;

  logic [3:0] sck_div, sample_dly;
  assign sck_div    = sw_s[4] ? 4'd2 : 4'd1;
  assign sample_dly = (sw_s[8:5] == 4'd0) ? 4'd3 : sw_s[8:5];

  psram_ctrl #(.NP(NP), .F_CORE_MHZ(F_CORE_MHZ), .T_PU_US(T_PU_US)) u_mem (
    .clk(clk_core), .rst_n(rst_core_n),
    .sck_div, .sample_dly, .cs_gap(4'd1), .burst_cap(8'd0), .flash_quad(1'b0), .cap_eff,
    .req_valid(m_valid), .req_ready(m_ready), .req_we(m_we), .req_addr(m_addr), .req_len(m_len),
    .wdata(m_wdata), .wready(m_wready), .rdata(m_rdata), .rdata1(), .rvalid(m_rvalid), .rvalid_bus1(), .done(m_done),
    .raw_go(1'b0), .raw_cs(2'd0), .raw_cmd(8'd0), .raw_cmd_q(1'b0),
    .raw_addr_en(1'b0), .raw_addr_q(1'b0), .raw_mode_en(1'b0), .raw_data_q(1'b0),
    .raw_we(1'b0), .raw_addr(24'd0), .raw_mode(8'd0), .raw_dummy(4'd0),
    .raw_nbytes(3'd0), .raw_tx(32'd0), .raw_rx, .raw_busy,
    .mem_ready, .flash_jedec, .flash_sr1, .flash_sr2, .ram_a_id, .ram_b_id,
    .sck, .cs_n, .sd_o, .sd_oe, .sd_i,
    .sck1(), .cs1_n(), .sd1_o(), .sd1_oe(), .sd1_i(4'd0), .dbg_port_busy());

  // ---------------- Front / back buffer swap at vsync
  logic front, swap_pending, frame_done, swap_ack, front_next, evt_vsync;
  assign front_next = swap_pending ? ~front : front;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) begin
      front <= 1'b0; swap_pending <= 1'b0; swap_ack <= 1'b0;
    end else begin
      swap_ack <= 1'b0;
      if (frame_done) swap_pending <= 1'b1;
      if (evt_vsync && swap_pending) begin
        front <= ~front; swap_pending <= 1'b0; swap_ack <= 1'b1;
      end
    end

  // ---------------- Display scanout (P0)
  logic [24:0] d_addr;
  logic [7:0]  d_len;
  logic        d_we, vga_hs_n, vga_vs_n, vga_de;
  logic [11:0] vga_rgb;
  logic [15:0] underrun_count, ur_prev;
  logic        ur_sticky;

  display_top #(.ASSERT_NO_UNDERRUN(1'b0), .PAL_RGB_BITS(12)) u_disp (
    .clk_core, .rst_core_n, .scan_en(1'b1), .test_pattern(sw_s[3]),
    .scanline_en(1'b0), .soft_h_en(1'b0),
    .front_base(front_next ? crac_mem_pkg::FB1_DEFAULT : crac_mem_pkg::FB0_DEFAULT),
    .chunk(7'd16), .wm(7'd48),
    .pal_wr_en(1'b0), .pal_wr_idx(4'd0), .pal_wr_data(6'd0),
    .pal_lo_wr_en(1'b0), .pal_lo_wr_idx(4'd0), .pal_lo_wr_data(6'd0),
    .ovl_en(1'b0), .ovl_key(2'd0), .ovl_map(16'd0), .ovl_base(18'd0), .ovl_y0(8'd0), .ovl_h(8'd0),
    .ovl_underrun_evt(), .ovl_frame_on(), .ovl_running(),
    .vsync_evt(evt_vsync), .underrun_count,
    .req_valid(m_valid[0]), .req_ready(m_ready[0]), .req_we(d_we), .req_addr(d_addr), .req_len(d_len),
    .rvalid(m_rvalid[0]), .rdata(m_rdata), .done(m_done[0]),
    .clk_pix, .rst_pix_n, .hs_n(vga_hs_n), .vs_n(vga_vs_n), .de(vga_de), .rgb(vga_rgb));
  assign m_we[0]             = d_we;
  assign m_addr[0*25 +: 25]  = d_addr;
  assign m_len[0*8 +: 8]     = d_len;
  assign m_wdata[0*8 +: 8]   = 8'h00;

  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) begin ur_prev <= 16'd0; ur_sticky <= 1'b0; end
    else begin
      ur_prev <= underrun_count;
      if (underrun_count != ur_prev) ur_sticky <= 1'b1;
    end

  assign vgaRed   = vga_rgb[11:8];
  assign vgaGreen = vga_rgb[7:4];
  assign vgaBlue  = vga_rgb[3:0];
  assign Hsync    = vga_hs_n;
  assign Vsync    = vga_vs_n;

  // ---------------- Scene ROM + Feeder FSM
  localparam logic [1:0] S_INIT = 2'd0, S_RENDER = 2'd1, S_SWAP = 2'd2, S_IDLE = 2'd3;
  logic [1:0]  st;
  logic [2:0]  scene_cur;
  logic [9:0]  rom_start, rom_addr;
  logic [3:0]  rom_clear, cur_clear;
  logic [31:0] rom_word;
  logic        rom_eof, scene_done;

  scene_rom u_rom (
    .scene_sel(sw_s[2:0]), .start_addr(rom_start), .clear_color(rom_clear),
    .addr(rom_addr), .data(rom_word));

  logic raster_run, rf_valid, rf_ready;
  assign raster_run = (st == S_RENDER);
  assign rf_valid   = (st == S_RENDER) && !rom_eof;

  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) begin
      st <= S_INIT; scene_cur <= 3'd0; rom_addr <= 10'd0;
      cur_clear <= 4'd0; rom_eof <= 1'b0; scene_done <= 1'b0;
    end else begin
      case (st)
        S_INIT: if (mem_ready) begin
          scene_cur <= sw_s[2:0]; rom_addr <= rom_start; cur_clear <= rom_clear;
          rom_eof <= 1'b0; scene_done <= 1'b0; st <= S_RENDER;
        end
        S_RENDER: begin
          if (rf_valid && rf_ready) begin
            if (rom_word[31:28] == crac_pkg::OP_END_FRAME) rom_eof <= 1'b1;
            else rom_addr <= rom_addr + 10'd1;
          end
          if (frame_done) st <= S_SWAP;
        end
        S_SWAP: if (swap_ack) begin
          scene_done <= 1'b1; st <= S_IDLE;
        end
        S_IDLE: if (sw_s[2:0] != scene_cur) begin
          scene_cur <= sw_s[2:0]; rom_addr <= rom_start; cur_clear <= rom_clear;
          rom_eof <= 1'b0; scene_done <= 1'b0; st <= S_RENDER;
        end
      endcase
    end

  // ---------------- Rasterizer (P1)
  logic        r_we, raster_busy;
  logic [24:0] r_addr;
  logic [7:0]  r_len, r_wdata;
  logic [31:0] raster_cycles;

  raster_top #(.SHADER_EN(1'b1)) u_raster (
    .clk(clk_core), .rst_n(rst_core_n), .run(raster_run), .swap_ack, .frame_done,
    .shader_prog(256'd0), .shader_len(6'd0), .frame_num(8'd0),
    .busy(raster_busy), .at_hdr(), .dbg_sh_active(), .cycles(raster_cycles),
    .back_base(front ? crac_mem_pkg::FB0_DEFAULT : crac_mem_pkg::FB1_DEFAULT),
    .z_base(crac_mem_pkg::Z_DEFAULT),
    .clear_color_en(1'b1), .clear_z_en(1'b0), .clear_color(cur_clear), .clear_z(8'hFF),
    .bayer2_en(1'b0), .tex_jitter_en(1'b0), .sd_cfg(21'd0), .mip_cfg(6'd0),
    .rf_valid, .rf_data(rom_word), .rf_ready,
    .tex_frame_clear(), .tex_req_valid(), .tex_u(), .tex_v(), .tex_lod(), .tex_resp_valid(1'b0), .tex_data(4'd0),
    .req_valid(m_valid[1]), .req_ready(m_ready[1]), .req_we(r_we), .req_addr(r_addr), .req_len(r_len),
    .wdata(r_wdata), .wready(m_wready[1]), .rdata(m_rdata), .rvalid(m_rvalid[1]), .done(m_done[1]));
  assign m_we[1]             = r_we;
  assign m_addr[1*25 +: 25]  = r_addr;
  assign m_len[1*8 +: 8]     = r_len;
  assign m_wdata[1*8 +: 8]   = r_wdata;

  // ---------------- LEDs & unused tie-off
  logic [24:0] hb;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) hb <= 25'd0; else hb <= hb + 1'b1;

  logic ram_a_ok;
  assign ram_a_ok = mem_ready && (ram_a_id[7:0] == 8'h5D);
  assign led = {hb[24], front, locked, ur_sticky, ram_a_ok, mem_ready, scene_done, raster_busy};

  logic unused;
  assign unused = ^{m_wready[0], m_wready[4:2], m_ready[4:2], m_rvalid[4:2], m_done[4:2],
                    cap_eff, flash_jedec, flash_sr1, flash_sr2, ram_a_id[15:8], ram_b_id,
                    raw_rx, raw_busy, raster_cycles, vga_de};
endmodule
`default_nettype wire
