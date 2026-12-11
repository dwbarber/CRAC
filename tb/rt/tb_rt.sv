// tb_rt.sv: crac_core #(.CMDPROC_EN(1), .RT_EN(1)) + qspi_fake for BVH2 + MT ray tracing tests.
// BUS2=1: PSRAM_BUS2_EN with a second RAM B on the bus-2 pins; the RT scene and hits then live there
// (RAM B base 0x180_0000), which exercises the bus-2 read path (m_done after the last byte).
`timescale 1ns/1ps
`default_nettype none
module tb_rt #(
  parameter bit BUS2 = 1'b0
) (
  input  wire logic        rst_n,
  input  wire logic        csr_req,
  output logic             csr_gnt,
  input  wire logic        csr_we,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic             csr_rvalid,
  output logic [31:0]      csr_rdata,
  output logic             irq,
  output logic             mem_ready,
  input  wire logic        dump_pulse
);
  logic clk_core = 1'b0, clk_pix = 1'b0;
  always #10     clk_core = ~clk_core;
  always #19.875 clk_pix  = ~clk_pix;

  logic rst_core_n, rst_pix_n;
  rst_sync u_rc (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  logic sck, hs_n, vs_n, de, frame_done, underrun;
  logic [2:0] cs_n;
  logic [3:0] sd_o, sd_oe, sd_i;
  logic [5:0] rgb;
  logic [71:0] ids;
  logic sck1, cs1_n;
  logic [3:0] sd1_o, sd1_oe, sd1_i, b1o, b1oe;

  crac_core #(.T_PU_US(1), .CMDPROC_EN(1'b1), .RT_EN(1'b1), .PSRAM_BUS2_EN(BUS2)) dut (
    .clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .csr_req, .csr_gnt, .csr_we, .csr_addr, .csr_wdata, .csr_rvalid, .csr_rdata, .irq,
    .ext_req(), .ext_we(), .ext_addr(), .ext_wdata(), .ext_rdata(32'd0),
    .boot_done(1'b1), .boot_status(8'd0), .pad_btn(12'd0), .pad_present(1'b0),
    .boot_req_valid(1'b0), .boot_req_ready(), .boot_req_we(1'b0), .boot_req_addr(25'd0),
    .boot_req_len(8'd0), .boot_wdata(8'd0), .boot_wready(), .boot_rvalid(), .boot_mdone(), .boot_fcopy_req(), .boot_fcopy_ack(1'b0), .mem_ready,
    .p4_req_valid(1'b0), .p4_req_ready(), .p4_req_we(1'b0), .p4_req_addr(25'd0),
    .p4_req_len(8'd0), .p4_wdata(8'd0), .p4_wready(), .p4_rvalid(), .p4_done(), .mem_rdata(),
    .force_bars(1'b0), .btn_pause(1'b0), .btn_step(1'b0), .btn_next(1'b0),
    .qspi_sck(sck), .qspi_cs_n(cs_n), .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .qspi1_sck(sck1), .qspi1_cs_n(cs1_n), .qspi1_sd_o(sd1_o), .qspi1_sd_oe(sd1_oe), .qspi1_sd_i(sd1_i),
    .vga_hs_n(hs_n), .vga_vs_n(vs_n), .vga_de(de), .vga_rgb(rgb),
    .dbg_ids(ids), .dbg_frame_done(frame_done), .dbg_underrun(underrun)
  );

  logic [3:0] fo, foe, ao, aoe, bo, boe;
  qspi_fake #(.KIND(1), .AW(16)) u_f (.clk(clk_core), .sck, .cs_n(cs_n[0]), .din(sd_o), .dout(fo), .doe(foe));
  qspi_fake #(.KIND(0), .AW(19)) u_a (.clk(clk_core), .sck, .cs_n(cs_n[1]), .din(sd_o), .dout(ao), .doe(aoe));
  qspi_fake #(.KIND(0), .AW(16)) u_b (.clk(clk_core), .sck, .cs_n(cs_n[2]), .din(sd_o), .dout(bo), .doe(boe));
  assign sd_i = (foe & fo) | (aoe & ao) | (boe & bo);

  // RAM B on bus 2 (only driven when BUS2)
  qspi_fake #(.KIND(0), .AW(19)) u_b1 (.clk(clk_core), .sck(sck1), .cs_n(cs1_n), .din(sd1_o), .dout(b1o), .doe(b1oe));
  assign sd1_i = b1oe & b1o;

  initial begin
    if (BUS2) $readmemh("rt_scene.mem", u_b1.mem, 32'h40000);
    else      $readmemh("rt_scene.mem", u_a.mem,  32'h40000);
  end

  always @(posedge clk_core) begin
    if (dump_pulse) begin
      if (BUS2) $writememh("hits_out.mem", u_b1.mem, 32'h41000, 32'h410FF); // up to 32 hits x 8B
      else      $writememh("hits_out.mem", u_a.mem,  32'h41000, 32'h410FF);
    end
  end
endmodule
`default_nettype wire
