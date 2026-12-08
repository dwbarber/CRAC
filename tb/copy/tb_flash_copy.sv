// tb_flash_copy.sv: crac_top (with real boot_fsm + copy_engine) + W25Q128 flash model + APS6404L timing model.
// Verifies FLASH_COPY post-boot handshake, quad/1-bit flash protocol, VGA scanout 0-underrun, and COPY_EN=0 boot.
`timescale 1ns/1ps
`default_nettype none
module tb_flash_copy #(
  parameter int     STAGE      = 0,
  parameter bit     COPY_EN    = 1'b1,
  parameter bit     FLASH_QE   = 1'b1,
  parameter         FLASH_INIT = "flash.mem",
  parameter real    T_SCK_OUT  = 0.0,
  parameter real    T_CS_OUT   = 0.0,
  parameter real    T_SD_OUT   = 0.0,
  parameter real    T_SD_IN    = 0.0,
  parameter integer DELAY_MODE = 0
) (
  input  wire logic        rst_n,
  input  wire logic        host_req,
  output logic             host_gnt,
  input  wire logic        host_we,
  input  wire logic [11:0] host_addr,
  input  wire logic [31:0] host_wdata,
  output logic             host_rvalid,
  output logic [31:0]      host_rdata,
  output logic             irq,
  output logic             mem_ready,
  output logic             boot_done,
  output logic             dbg_underrun,
  output logic             vga_vs_n,
  output logic             fcopy_req_obs,
  output logic             fcopy_ack_obs,
  output logic [31:0]      flash_errs,
  output logic [31:0]      ram_a_errs,
  output logic [31:0]      ram_b_errs,
  output logic [31:0]      flash_ncmds,
  input  wire logic        dump_pulse
);
  logic clk_core = 1'b0, clk_pix = 1'b0;
  always #10     clk_core = ~clk_core;
  always #19.875 clk_pix  = ~clk_pix;

  logic rst_core_n, rst_pix_n;
  rst_sync u_rc (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  logic sck, hs_n, de, frame_done, pad_latch, pad_clk;
  logic [2:0] cs_n;
  logic [3:0] sd_o, sd_oe, sd_i;
  logic [5:0] rgb;
  logic [71:0] ids;

  crac_top #(
    .T_PU_US(160), .BOOT_EN(1'b1), .CMDPROC_EN(1'b1), .COPY_EN(COPY_EN), .STAGE(STAGE),
    .ASSERT_NO_UNDERRUN(1'b1)
  ) dut (
    .clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .host_req, .host_gnt, .host_we, .host_addr, .host_wdata, .host_rvalid, .host_rdata, .irq,
    .ext_req(), .ext_we(), .ext_addr(), .ext_wdata(), .ext_rdata(32'd0),
    .p4_req_valid(1'b0), .p4_req_ready(), .p4_req_we(1'b0), .p4_req_addr(25'd0),
    .p4_req_len(8'd0), .p4_wdata(8'd0), .p4_wready(), .p4_rvalid(), .p4_done(), .mem_rdata(),
    .mem_ready, .boot_done,
    .force_bars(1'b0), .btn_pause(1'b0), .btn_step(1'b0), .btn_next(1'b0),
    .pad_latch, .pad_clk, .pad_data(1'b0),
    .qspi_sck(sck), .qspi_cs_n(cs_n), .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .qspi1_sck(), .qspi1_cs_n(), .qspi1_sd_o(), .qspi1_sd_oe(), .qspi1_sd_i(4'd0),
    .vga_hs_n(hs_n), .vga_vs_n(vga_vs_n), .vga_de(de), .vga_rgb(rgb),
    .dbg_ids(ids), .dbg_frame_done(frame_done), .dbg_underrun
  );

  qspi_pmod #(
    .T_SCK_OUT(T_SCK_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_OUT(T_SD_OUT), .T_SD_IN(T_SD_IN),
    .DELAY_MODE(DELAY_MODE), .VERBOSE(1)
  ) pmod (.sck, .cs_n, .sd_o, .sd_oe, .sd_i);

  w25q128 #(
    .INIT_FILE(FLASH_INIT), .MEM_BYTES(1 << 14), .QE(FLASH_QE), .VERBOSE(1)
  ) flash (.cs_n(pmod.cs_p[0]), .sck(pmod.sck_p), .io(pmod.bus));

  assign fcopy_req_obs = dut.bm_fcopy_req;
  assign fcopy_ack_obs = dut.bm_fcopy_ack;
  assign flash_errs    = flash.err_total;
  assign ram_a_errs    = pmod.ram_a.err_total;
  assign ram_b_errs    = pmod.ram_b.err_total;
  assign flash_ncmds   = flash.n_cmds;

  always @(posedge clk_core) begin
    if (dump_pulse) begin
      $writememh("boot_dst.mem",      pmod.ram_a.mem, 32'h40000, 32'h400FF);
      $writememh("dst_aligned.mem",   pmod.ram_a.mem, 32'h50000, 32'h5004A);
      $writememh("dst_unaligned.mem", pmod.ram_a.mem, 32'h50105, 32'h50111);
      $writememh("dst_pagecross.mem", pmod.ram_a.mem, 32'h503E0, 32'h50468);
      $writememh("dst_preboot.mem",   pmod.ram_a.mem, 32'h51000, 32'h5101F);
      $writememh("dst_ramb.mem",      pmod.ram_b.mem, 32'h01000, 32'h011FF);
    end
  end
endmodule
`default_nettype wire
