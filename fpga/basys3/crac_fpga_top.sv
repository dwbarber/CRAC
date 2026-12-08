// crac_fpga_top.sv: Basys 3 top-level wrapping crac_top (QSPI Pmod on JA, SNES pad on JB, 1 Mbaud UART CSR bridge, PRBS soak on P4).
// Controls: btnC reset | btnU pause | btnL step | btnR next_anim | sw0 test_pattern.
`default_nettype none
module crac_fpga_top #(
  parameter int BAUD_DIV = 50          // 50 MHz / 1 Mbaud
) (
  input  wire logic       clk,
  input  wire logic       btnC, btnU, btnL, btnR,
  input  wire logic [0:0] sw,
  output logic      [5:0] led,
  input  wire logic       RsRx,
  output logic            RsTx,
  inout  wire logic [7:0] JA,          // Pmod: 1 CS0, 2 SD0, 3 SD1, 4 SCK, 7 SD2, 8 SD3, 9 CS1, 10 CS2
  inout  wire logic [2:0] JB,          // SNES pad: JB1 latch, JB2 clock, JB3 data (pulled down)
  output logic      [3:0] vgaRed, vgaGreen, vgaBlue,
  output logic            Hsync, Vsync
);
  logic clk_core, clk_pix, locked, rst_core_n, rst_pix_n;
  clocks u_clk (.clk100(clk), .rst(btnC), .clk_core, .clk_pix, .locked);
  rst_sync u_rc (.clk(clk_core), .arst_n(locked && !btnC), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(locked && !btnC), .rst_n(rst_pix_n));

  // ---------------- Pmod pins (JA[0..7] = Pmod 1,2,3,4,7,8,9,10)
  logic       sck;
  logic [2:0] cs_n;
  logic [3:0] sd_o, sd_oe, sd_i;
  assign JA[0] = cs_n[0];
  assign JA[3] = sck;
  assign JA[6] = cs_n[1];
  assign JA[7] = cs_n[2];
  assign JA[1] = sd_oe[0] ? sd_o[0] : 1'bz;
  assign JA[2] = sd_oe[1] ? sd_o[1] : 1'bz;
  assign JA[4] = sd_oe[2] ? sd_o[2] : 1'bz;
  assign JA[5] = sd_oe[3] ? sd_o[3] : 1'bz;
  assign sd_i  = {JA[5], JA[4], JA[2], JA[1]};

  // ---------------- UART: banner first, then the bridge
  logic       rx_v, b_tx_v, n_tx_v, tx_ready, active, banner_busy, mem_ready;
  logic [7:0] rx_d, b_tx_d, n_tx_d;
  uart_rx #(.DIV(BAUD_DIV)) u_rx (.clk(clk_core), .rst_n(rst_core_n), .rx(RsRx), .valid(rx_v), .data(rx_d));
  uart_tx #(.DIV(BAUD_DIV)) u_tx (.clk(clk_core), .rst_n(rst_core_n), .valid(banner_busy ? n_tx_v : b_tx_v),
                                  .data(banner_busy ? n_tx_d : b_tx_d), .ready(tx_ready), .tx(RsTx));

  logic        csr_req, csr_gnt, csr_we, csr_rvalid;
  logic [11:0] csr_addr;
  logic [31:0] csr_wdata, csr_rdata;
  uart_csr_bridge u_br (.clk(clk_core), .rst_n(rst_core_n), .rx_valid(rx_v && !banner_busy), .rx_data(rx_d),
    .tx_valid(b_tx_v), .tx_data(b_tx_d), .tx_ready(tx_ready && !banner_busy), .active,
    .req(csr_req), .gnt(csr_gnt), .we(csr_we), .addr(csr_addr), .wdata(csr_wdata),
    .rvalid(csr_rvalid), .rdata(csr_rdata));

  logic [71:0] dbg_ids;   // from crac_top; declared before its first use (Icarus)
  id_banner u_ban (.clk(clk_core), .rst_n(rst_core_n), .start(mem_ready), .quiet(active),
    .jedec(dbg_ids[71:48]), .sr(dbg_ids[47:32]), .ida(dbg_ids[31:16]), .idb(dbg_ids[15:0]), .tx_valid(n_tx_v), .tx_data(n_tx_d), .tx_ready, .busy(banner_busy));

  // ---------------- buttons
  logic p_pause, p_step, p_next, paused;
  btn_pulse u_b0 (.clk(clk_core), .rst_n(rst_core_n), .btn(btnU), .pulse(p_pause));
  btn_pulse u_b1 (.clk(clk_core), .rst_n(rst_core_n), .btn(btnL), .pulse(p_step));
  btn_pulse u_b2 (.clk(clk_core), .rst_n(rst_core_n), .btn(btnR), .pulse(p_next));
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) paused <= 1'b0; else if (p_pause) paused <= ~paused;

  // ---------------- soak engine on P4 + its CSR window (0x300)
  logic        ext_req, ext_we, s_en;
  logic [11:0] ext_addr;
  logic [31:0] ext_wdata, ext_rdata, s_passes, s_errors;
  logic [24:0] s_base, s_fe;
  logic [23:0] s_size;
  logic [7:0]  s_burst;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) begin s_en <= 1'b0; s_base <= 25'h180_0000; s_size <= 24'h80_0000; s_burst <= 8'd32; ext_rdata <= '0; end
    else begin
      if (ext_req && ext_we)
        case (ext_addr)
          12'h300: s_en <= ext_wdata[0];
          12'h304: s_base <= ext_wdata[24:0];
          12'h308: s_size <= ext_wdata[23:0];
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
        default: ext_rdata <= 32'h0;              // 0x240-0x2FF: reserved (0x200-0x23F live in crac_core)
      endcase
    end

  logic        p4_valid, p4_ready, p4_we, p4_wready, p4_rvalid, p4_done;
  logic [24:0] p4_addr;
  logic [7:0]  p4_len, p4_wdata, mem_rdata;
  prbs_soak u_soak (.clk(clk_core), .rst_n(rst_core_n), .en(s_en && mem_ready), .base(s_base), .size(s_size),
    .burst(s_burst), .req_valid(p4_valid), .req_ready(p4_ready), .req_we(p4_we), .req_addr(p4_addr),
    .req_len(p4_len), .wdata(p4_wdata), .wready(p4_wready), .rdata(mem_rdata), .rvalid(p4_rvalid),
    .done(p4_done), .passes(s_passes), .errors(s_errors), .first_err_addr(s_fe));

  // ---------------- the chip
  logic        irq, hs_n, vs_n, de, frame_done, underrun, boot_done, pad_latch, pad_clk;
  logic [5:0]  rgb;
  crac_top u_core (.clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .host_req(csr_req), .host_gnt(csr_gnt), .host_we(csr_we), .host_addr(csr_addr), .host_wdata(csr_wdata),
    .host_rvalid(csr_rvalid), .host_rdata(csr_rdata), .irq,
    .ext_req, .ext_we, .ext_addr, .ext_wdata, .ext_rdata, .mem_ready, .boot_done,
    .pad_latch, .pad_clk, .pad_data(JB[2]),
    .p4_req_valid(p4_valid), .p4_req_ready(p4_ready), .p4_req_we(p4_we), .p4_req_addr(p4_addr),
    .p4_req_len(p4_len), .p4_wdata(p4_wdata), .p4_wready(p4_wready), .p4_rvalid(p4_rvalid),
    .p4_done(p4_done), .mem_rdata,
    .force_bars(sw[0]), .btn_pause(paused), .btn_step(p_step), .btn_next(p_next),
    .qspi_sck(sck), .qspi_cs_n(cs_n), .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .qspi1_sck(), .qspi1_cs_n(), .qspi1_sd_o(), .qspi1_sd_oe(), .qspi1_sd_i(4'd0),
    .vga_hs_n(hs_n), .vga_vs_n(vs_n), .vga_de(de), .vga_rgb(rgb),
    .dbg_ids, .dbg_frame_done(frame_done), .dbg_underrun(underrun));

  assign vgaRed   = {rgb[5:4], 2'b00};
  assign vgaGreen = {rgb[3:2], 2'b00};
  assign vgaBlue  = {rgb[1:0], 2'b00};
  assign Hsync = hs_n;
  assign Vsync = vs_n;

  logic [24:0] hb;
  logic        ftog;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) begin hb <= '0; ftog <= 1'b0; end
    else begin hb <= hb + 1'b1; if (frame_done) ftog <= ~ftog; end
  assign led = {ftog, locked, s_errors != 0, hb[24], mem_ready, underrun};
  logic unused;
  assign unused = ^{irq, de, boot_done, ext_wdata[31:25]};
  assign JB[0] = pad_latch;
  assign JB[1] = pad_clk;
  assign JB[2] = 1'bz;
endmodule
`default_nettype wire
