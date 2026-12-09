// top_gpu.sv: Basys 3 full-GPU top-level instantiating 12-bit RGB444 crac_top, QSPI Pmod on JB,
// 1 Mbaud UART CSR bridge, PRBS soak on P4, button-to-SNES gamepad bridge (btnU/D/L/R + sw[3:1]),
// and an always-on FPS readout on the 7-segment display (seg7_fps).
// SLIDES_EN=1: standalone presentation. slide_seq plays per-slide CSR scripts from a ROM (slides/standalone.py)
// on btnR (next) / btnL (previous); btnL/btnR then no longer reach the SNES pad bridge.
`default_nettype none
module top_gpu #(
  parameter int BAUD_DIV = 50,
  parameter int T_PU_US  = 160,
  parameter int PAD_HALF   = 150,
  parameter int PAD_POLL   = 50_000,
  parameter bit STAGE_B_EN = 1'b1,
  parameter int STAGE      = 0,         // crac_pkg::STAGE_* profile; make bit TOP=top_gpu STAGE=3
  parameter bit SLIDES_EN  = 1'b0,      // standalone button-driven slide sequencer (off = original top)
  parameter string SLIDE_ROM = "slide_rom.mem",
  parameter int SLIDE_ROM_AW = 12        // must match slides/standalone.py ROM_AW (tb/slide_seq checks)
) (
  input  wire logic       clk,
  input  wire logic       btnC, btnU, btnD, btnL, btnR,
  input  wire logic [3:0] sw,
  output logic      [7:0] led,
  input  wire logic       RsRx,
  output logic            RsTx,
  inout  wire logic [7:0] JB,
  output logic      [3:0] vgaRed, vgaGreen, vgaBlue,
  output logic            Hsync, Vsync,
  output logic      [6:0] seg,
  output logic            dp,
  output logic      [3:0] an
);
  logic clk_core, clk_pix, locked, rst_core_n, rst_pix_n;
  clocks u_clk (.clk100(clk), .rst(btnC), .clk_core, .clk_pix, .locked);
  rst_sync u_rc (.clk(clk_core), .arst_n(locked && !btnC), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(locked && !btnC), .rst_n(rst_pix_n));

  // crac_top reset: the board reset, plus slide_seq's RESET op (re-runs the flash boot) when SLIDES_EN
  logic seq_core_rst, rst_cc_n, rst_cp_n;
  if (SLIDES_EN) begin : g_crst
    rst_sync u_rcc (.clk(clk_core), .arst_n(locked && !btnC && !seq_core_rst), .rst_n(rst_cc_n));
    rst_sync u_rcp (.clk(clk_pix),  .arst_n(locked && !btnC && !seq_core_rst), .rst_n(rst_cp_n));
  end else begin : g_crst_off
    assign rst_cc_n = rst_core_n;
    assign rst_cp_n = rst_pix_n;
  end

  logic sw0_s;
  sync2 u_sw0 (.clk(clk_core), .rst_n(rst_core_n), .d(sw[0]), .q(sw0_s));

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

  // ---------------- UART: ID banner at power-up, then CSR bridge
  logic        rx_v, b_tx_v, n_tx_v, tx_ready, active, banner_busy, mem_ready;
  logic [7:0]  rx_d, b_tx_d, n_tx_d;
  logic [71:0] dbg_ids;
  uart_rx #(.DIV(BAUD_DIV)) u_rx (
    .clk(clk_core), .rst_n(rst_core_n), .rx(RsRx), .valid(rx_v), .data(rx_d));
  uart_tx #(.DIV(BAUD_DIV)) u_tx (
    .clk(clk_core), .rst_n(rst_core_n),
    .valid(banner_busy ? n_tx_v : b_tx_v),
    .data(banner_busy ? n_tx_d : b_tx_d),
    .ready(tx_ready), .tx(RsTx));

  logic        csr_req, csr_gnt, csr_we, csr_rvalid;       // UART bridge side
  logic [11:0] csr_addr;
  logic [31:0] csr_wdata, csr_rdata;
  logic        h_req, h_gnt, h_we, h_rvalid;               // crac_top host port
  logic [11:0] h_addr;
  logic [31:0] h_wdata, h_rdata;
  uart_csr_bridge u_br (
    .clk(clk_core), .rst_n(rst_core_n),
    .rx_valid(rx_v && !banner_busy), .rx_data(rx_d),
    .tx_valid(b_tx_v), .tx_data(b_tx_d), .tx_ready(tx_ready && !banner_busy), .active,
    .req(csr_req), .gnt(csr_gnt), .we(csr_we), .addr(csr_addr), .wdata(csr_wdata),
    .rvalid(csr_rvalid), .rdata(csr_rdata));

  id_banner u_ban (
    .clk(clk_core), .rst_n(rst_core_n), .start(mem_ready), .quiet(active),
    .jedec(dbg_ids[71:48]), .sr(dbg_ids[47:32]), .ida(dbg_ids[31:16]), .idb(dbg_ids[15:0]),
    .tx_valid(n_tx_v), .tx_data(n_tx_d), .tx_ready, .busy(banner_busy));

  // ---------------- PRBS soak engine on P4 (CSR window 0x300..0x318)
  logic        ext_req, ext_we, s_en;
  logic [11:0] ext_addr;
  logic [31:0] ext_wdata, ext_rdata, s_passes, s_errors;
  logic [24:0] s_base, s_fe;
  logic [23:0] s_size;
  logic [7:0]  s_burst;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) begin
      s_en <= 1'b0; s_base <= 25'h180_0000; s_size <= 24'h80_0000; s_burst <= 8'd32; ext_rdata <= 32'd0;
    end else begin
      if (ext_req && ext_we)
        case (ext_addr)
          12'h300: s_en    <= ext_wdata[0];
          12'h304: s_base  <= ext_wdata[24:0];
          12'h308: s_size  <= ext_wdata[23:0];
          12'h30C: s_burst <= ext_wdata[7:0];
          default: ;
        endcase
      case (ext_addr)
        12'h300: ext_rdata <= {31'd0, s_en};
        12'h304: ext_rdata <= {7'd0, s_base};
        12'h308: ext_rdata <= {8'd0, s_size};
        12'h30C: ext_rdata <= {24'd0, s_burst};
        12'h310: ext_rdata <= s_passes;
        12'h314: ext_rdata <= s_errors;
        12'h318: ext_rdata <= {7'd0, s_fe};
        default: ext_rdata <= 32'd0;
      endcase
    end

  logic        p4_valid, p4_ready, p4_we, p4_wready, p4_rvalid, p4_done;
  logic [24:0] p4_addr;
  logic [7:0]  p4_len, p4_wdata, mem_rdata;
  prbs_soak u_soak (
    .clk(clk_core), .rst_n(rst_core_n), .en(s_en && mem_ready),
    .base(s_base), .size(s_size), .burst(s_burst),
    .req_valid(p4_valid), .req_ready(p4_ready), .req_we(p4_we), .req_addr(p4_addr),
    .req_len(p4_len), .wdata(p4_wdata), .wready(p4_wready), .rdata(mem_rdata), .rvalid(p4_rvalid),
    .done(p4_done), .passes(s_passes), .errors(s_errors), .first_err_addr(s_fe));

  // ---------------- Standalone slide sequencer (SLIDES_EN) or the UART bridge alone on the host CSR port
  logic       pad_l, pad_r, boot_done;
  logic [7:0] slide_cur;
  logic       slide_shown, slide_busy;
  if (SLIDES_EN) begin : g_slides
    logic nxt_p, prv_p, s_req, s_gnt, s_we, s_rvalid;
    logic [11:0] s_addr;
    logic [31:0] s_wdata, a_rdata;
    btn_pulse u_bn (.clk(clk_core), .rst_n(rst_core_n), .btn(btnR), .pulse(nxt_p));
    btn_pulse u_bp (.clk(clk_core), .rst_n(rst_core_n), .btn(btnL), .pulse(prv_p));
    slide_seq #(.ROM_AW(SLIDE_ROM_AW), .ROM_FILE(SLIDE_ROM)) u_seq (
      .clk(clk_core), .rst_n(rst_core_n), .next_p(nxt_p), .prev_p(prv_p), .mem_ready, .boot_done,
      .req(s_req), .we(s_we), .addr(s_addr), .wdata(s_wdata), .gnt(s_gnt), .rvalid(s_rvalid), .rdata(a_rdata),
      .core_rst(seq_core_rst), .cur(slide_cur), .shown(slide_shown), .busy(slide_busy));
    // slide_seq (m0) ahead of the UART bridge (m1); a RESET op only runs between CSR transactions
    csr_arb u_harb (.clk(clk_core), .rst_n(rst_cc_n),
      .m0_req(s_req), .m0_we(s_we), .m0_addr(s_addr), .m0_wdata(s_wdata), .m0_gnt(s_gnt), .m0_rvalid(s_rvalid),
      .m1_req(csr_req), .m1_we(csr_we), .m1_addr(csr_addr), .m1_wdata(csr_wdata), .m1_gnt(csr_gnt),
      .m1_rvalid(csr_rvalid), .rdata(a_rdata),
      .s_req(h_req), .s_we(h_we), .s_addr(h_addr), .s_wdata(h_wdata), .s_gnt(h_gnt), .s_rvalid(h_rvalid),
      .s_rdata(h_rdata));
    assign csr_rdata = a_rdata;
    assign pad_l = 1'b0;
    assign pad_r = 1'b0;
  end else begin : g_noslides
    assign h_req = csr_req;  assign h_we = csr_we;  assign h_addr = csr_addr;  assign h_wdata = csr_wdata;
    assign csr_gnt = h_gnt;  assign csr_rvalid = h_rvalid;  assign csr_rdata = h_rdata;
    assign seq_core_rst = 1'b0;
    assign slide_cur = 8'd0;  assign slide_shown = 1'b0;  assign slide_busy = 1'b0;
    assign pad_l = btnL;
    assign pad_r = btnR;
  end

  // ---------------- Basys 3 buttons -> SNES pad bridge
  logic pad_latch, pad_clk, pad_data;
  btn_to_snes u_pad_br (
    .clk(clk_core), .rst_n(rst_core_n),
    .btnU, .btnD, .btnL(pad_l), .btnR(pad_r),
    .sw_mod(sw[1]), .sw_spin(sw[2]), .sw_rst_pose(sw[3]),
    .pad_latch, .pad_clk, .pad_data);

  // Full GPU core (12-bit RGB444 VGA output)
  logic        irq, hs_n, vs_n, de, frame_done, underrun;
  logic [11:0] rgb;
  crac_top #(.F_CORE_MHZ(50), .T_PU_US(T_PU_US), .PAD_HALF(PAD_HALF), .PAD_POLL(PAD_POLL),
             .STAGE_B_EN(STAGE_B_EN), .PAL_RGB_BITS(12), .STAGE(STAGE)) u_core (
    .clk_core, .rst_core_n(rst_cc_n), .clk_pix, .rst_pix_n(rst_cp_n),
    .host_req(h_req), .host_gnt(h_gnt), .host_we(h_we), .host_addr(h_addr), .host_wdata(h_wdata),
    .host_rvalid(h_rvalid), .host_rdata(h_rdata), .irq,
    .ext_req, .ext_we, .ext_addr, .ext_wdata, .ext_rdata, .mem_ready, .boot_done,
    .pad_latch, .pad_clk, .pad_data,
    .p4_req_valid(p4_valid), .p4_req_ready(p4_ready), .p4_req_we(p4_we), .p4_req_addr(p4_addr),
    .p4_req_len(p4_len), .p4_wdata(p4_wdata), .p4_wready(p4_wready), .p4_rvalid(p4_rvalid),
    .p4_done(p4_done), .mem_rdata,
    .force_bars(sw0_s), .btn_pause(1'b0), .btn_step(1'b0), .btn_next(1'b0),
    .qspi_sck(sck), .qspi_cs_n(cs_n), .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .qspi1_sck(), .qspi1_cs_n(), .qspi1_sd_o(), .qspi1_sd_oe(), .qspi1_sd_i(4'd0),
    .vga_hs_n(hs_n), .vga_vs_n(vs_n), .vga_de(de), .vga_rgb(rgb),
    .dbg_ids, .dbg_frame_done(frame_done), .dbg_underrun(underrun));

  assign vgaRed   = rgb[11:8];
  assign vgaGreen = rgb[7:4];
  assign vgaBlue  = rgb[3:0];
  assign Hsync    = hs_n;
  assign Vsync    = vs_n;

  logic [24:0] hb;
  logic        ftog, ram_a_ok;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) begin hb <= 25'd0; ftog <= 1'b0; end
    else begin hb <= hb + 1'b1; if (frame_done) ftog <= ~ftog; end

  assign ram_a_ok = mem_ready && (dbg_ids[23:16] == 8'h5D);
  assign led      = {hb[24], ftog, locked, s_errors != 0, ram_a_ok, boot_done, mem_ready, underrun};

  // Always-on frame rate (rendered frames per second) on the 4-digit 7-segment display
  seg7_fps #(.CLK_HZ(50_000_000)) u_fps (
    .clk(clk_core), .rst_n(rst_core_n), .frame_pulse(frame_done), .seg, .dp, .an);

  logic unused;
  assign unused = ^{irq, de, ext_wdata[31:25], slide_cur, slide_shown, slide_busy, seq_core_rst, rst_pix_n};
endmodule
`default_nettype wire
