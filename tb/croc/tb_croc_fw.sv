// tb_croc_fw.sv: full RV32I C firmware (37 MHz clk_cpu) -> crac_croc_top (50 MHz clk_core) -> golden FB.
`timescale 1ns/1ps
`default_nettype none
module tb_croc_fw (
  input  wire logic        rst_n,
  input  wire logic        croc_rst_strap,
  output logic [31:0]      sentinel,
  output logic             mem_ready,
  output logic             cpu_irq,
  output logic             frame_done
);
  logic clk_cpu = 1'b0, clk_core = 1'b0, clk_pix = 1'b0;
  always #13.5   clk_cpu  = ~clk_cpu;   // ~37 MHz async CPU domain
  always #10.0   clk_core = ~clk_core;  // 50 MHz GPU core domain
  always #19.875 clk_pix  = ~clk_pix;   // 25.175 MHz VGA pixel domain

  logic rst_cpu_n, rst_core_n, rst_pix_n;
  rst_sync u_rcpu  (.clk(clk_cpu),  .arst_n(rst_n && !croc_rst_strap), .rst_n(rst_cpu_n));
  rst_sync u_rcore (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rpix  (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  logic        obi_req, obi_gnt, obi_we, obi_rvalid, obi_err;
  logic [3:0]  obi_be, obi_aid, obi_rid;
  logic [31:0] obi_addr, obi_wdata, obi_rdata;

  rv32i_obi_cpu #(.INIT_HEX("boot_ring.hex")) u_cpu (
    .clk(clk_cpu), .rst_n(rst_cpu_n),
    .obi_req, .obi_gnt, .obi_we, .obi_be, .obi_addr, .obi_wdata, .obi_aid,
    .obi_rvalid, .obi_rdata, .obi_rid, .obi_err, .sentinel
  );

  logic sck, hs_n, vs_n, de, underrun, boot_done, gpu_irq;
  logic [2:0] cs_n;
  logic [3:0] sd_o, sd_oe, sd_i;
  logic [5:0] rgb;
  logic [71:0] ids;

  crac_croc_top #(.T_PU_US(1), .BOOT_EN(1'b0), .CMDPROC_EN(1'b1), .ASYNC_CDC(1'b1)) u_top (
    .clk_cpu, .rst_cpu_n, .croc_rst_strap,
    .obi_req, .obi_gnt, .obi_we, .obi_be, .obi_addr, .obi_wdata, .obi_aid,
    .obi_rvalid, .obi_rdata, .obi_rid, .obi_err, .cpu_irq,
    .clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .spi_req(1'b0), .spi_gnt(), .spi_we(1'b0), .spi_addr(12'd0), .spi_wdata(32'd0),
    .spi_rvalid(), .spi_rdata(), .gpu_irq,
    .mem_ready, .boot_done,
    .force_bars(1'b0), .btn_pause(1'b0), .btn_step(1'b0), .btn_next(1'b0),
    .pad_latch(), .pad_clk(), .pad_data(1'b1),
    .qspi_sck(sck), .qspi_cs_n(cs_n), .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .qspi1_sck(), .qspi1_cs_n(), .qspi1_sd_o(), .qspi1_sd_oe(), .qspi1_sd_i(4'd0),
    .vga_hs_n(hs_n), .vga_vs_n(vs_n), .vga_de(de), .vga_rgb(rgb),
    .dbg_ids(ids), .dbg_frame_done(frame_done), .dbg_underrun(underrun)
  );

  logic [3:0] fo, foe, ao, aoe, bo, boe;
  qspi_fake #(.KIND(1), .AW(16)) u_f (.clk(clk_core), .sck, .cs_n(cs_n[0]), .din(sd_o), .dout(fo), .doe(foe));
  qspi_fake #(.KIND(0), .AW(19)) u_a (.clk(clk_core), .sck, .cs_n(cs_n[1]), .din(sd_o), .dout(ao), .doe(aoe));
  qspi_fake #(.KIND(0), .AW(16)) u_b (.clk(clk_core), .sck, .cs_n(cs_n[2]), .din(sd_o), .dout(bo), .doe(boe));
  assign sd_i = (foe & fo) | (aoe & ao) | (boe & bo);

  always @(posedge clk_core) begin
    if (frame_done) begin
      if (u_top.u_gpu.u_core.front) $writememh("frame_0.mem", u_a.mem, 32'h00000, 32'h0EFFF);
      else                          $writememh("frame_0.mem", u_a.mem, 32'h10000, 32'h1EFFF);
    end
  end
endmodule
`default_nettype wire
