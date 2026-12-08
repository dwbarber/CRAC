// tb_perf_core.sv: crac_core #(.PERF_EN(1)) + qspi_fake for end-to-end CSR perf counter check.
`timescale 1ns/1ps
`default_nettype none
module tb_perf_core (
  input  wire logic        rst_n,
  input  wire logic        csr_req,
  output logic             csr_gnt,
  input  wire logic        csr_we,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic             csr_rvalid,
  output logic [31:0]      csr_rdata,
  output logic             mem_ready,
  output logic             frame_done
);
  logic clk_core = 1'b0, clk_pix = 1'b0;
  always #10     clk_core = ~clk_core;
  always #19.875 clk_pix  = ~clk_pix;

  logic rst_core_n, rst_pix_n;
  rst_sync u_rc (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  logic sck, hs_n, vs_n, de, underrun;
  logic [2:0] cs_n;
  logic [3:0] sd_o, sd_oe, sd_i;
  logic [5:0] rgb;
  logic [71:0] ids;

  crac_core #(.T_PU_US(1), .PERF_EN(1'b1)) dut (
    .clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .csr_req, .csr_gnt, .csr_we, .csr_addr, .csr_wdata, .csr_rvalid, .csr_rdata, .irq(),
    .ext_req(), .ext_we(), .ext_addr(), .ext_wdata(), .ext_rdata(32'd0),
    .boot_done(1'b1), .boot_status(8'd0), .pad_btn(12'd0), .pad_present(1'b0),
    .boot_req_valid(1'b0), .boot_req_ready(), .boot_req_we(1'b0), .boot_req_addr(25'd0),
    .boot_req_len(8'd0), .boot_wdata(8'd0), .boot_wready(), .boot_rvalid(), .boot_mdone(),
    .boot_fcopy_req(), .boot_fcopy_ack(1'b0), .mem_ready,
    .p4_req_valid(1'b0), .p4_req_ready(), .p4_req_we(1'b0), .p4_req_addr(25'd0), .p4_req_len(8'd0),
    .p4_wdata(8'd0), .p4_wready(), .p4_rvalid(), .p4_done(), .mem_rdata(),
    .force_bars(1'b0), .btn_pause(1'b0), .btn_step(1'b0), .btn_next(1'b0),
    .qspi_sck(sck), .qspi_cs_n(cs_n), .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .qspi1_sck(), .qspi1_cs_n(), .qspi1_sd_o(), .qspi1_sd_oe(), .qspi1_sd_i(4'd0),
    .vga_hs_n(hs_n), .vga_vs_n(vs_n), .vga_de(de), .vga_rgb(rgb),
    .dbg_ids(ids), .dbg_frame_done(frame_done), .dbg_underrun(underrun));

  logic [3:0] fo, foe, ao, aoe, bo, boe;
  qspi_fake #(.KIND(1), .AW(16)) u_f (.clk(clk_core), .sck, .cs_n(cs_n[0]), .din(sd_o), .dout(fo), .doe(foe));
  qspi_fake #(.KIND(0), .AW(19)) u_a (.clk(clk_core), .sck, .cs_n(cs_n[1]), .din(sd_o), .dout(ao), .doe(aoe));
  qspi_fake #(.KIND(0), .AW(16)) u_b (.clk(clk_core), .sck, .cs_n(cs_n[2]), .din(sd_o), .dout(bo), .doe(boe));
  assign sd_i = (foe & fo) | (aoe & ao) | (boe & bo);

  // Independent trace counters latched while perf counters are active
  logic [31:0] mon_raster = 0, mon_p1 = 0;
  logic        mon_en = 1'b0;
  always @(posedge clk_core) begin
    if (!rst_core_n) begin
      mon_raster <= 0; mon_p1 <= 0; mon_en <= 1'b0;
    end else begin
      if (dut.perf_wr && (dut.perf_addr == crac_pkg::CSR_PERF_CTRL)) begin
        mon_en <= dut.perf_wdata[0];
        if (dut.perf_wdata[1]) begin mon_raster <= 0; mon_p1 <= 0; end
      end else if (mon_en) begin
        if (dut.raster_busy) mon_raster <= mon_raster + 1;
        if (dut.m_port_busy[1]) mon_p1 <= mon_p1 + 1;
        if (dut.frame_done) mon_en <= 1'b0;
      end
    end
  end
endmodule
`default_nettype wire
