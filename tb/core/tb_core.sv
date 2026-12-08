// crac_core + APS6404L timing model + W25Q128 model. cocotb drives the CSR bus.
// Optional back-door preload of RAM A (PRELOAD file at FB0) and a prbs_soak on P4 as
// GPU-like contention. The pixel pins are dumped like tb/display.
`timescale 1ns/1ps
`default_nettype none
module tb_core #(
  parameter real    T_SCK_OUT = 0.0, T_CS_OUT = 0.0, T_SD_OUT = 0.0, T_SD_IN = 0.0,
  parameter integer DELAY_MODE = 0,
  parameter bit     ASSERT_NO_UNDERRUN = 1'b1,
  parameter integer SOAK_BURST = 32,
  parameter         PRELOAD = "fb.mem",
  parameter         DUMP = "dump.txt",
  parameter         FLASH_INIT = "",
  parameter bit     FLASH_QE = 1'b1,
  parameter         BAKE_PSRAM = ""          // preloaded at RAM A offset 0x40000
) (
  input  wire logic        rst_n,
  input  wire logic        csr_req, csr_we,
  output logic             csr_gnt, csr_rvalid,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,
  input  wire logic        soak_en
);
  logic clk_core = 1'b0, clk_pix = 1'b0;
  always #10     clk_core = ~clk_core;
  always #19.875 clk_pix  = ~clk_pix;
  logic rst_core_n, rst_pix_n;
  rst_sync u_rc (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  logic        irq, ext_req, ext_we, mem_ready, sck, hs_n, vs_n, de;
  logic [11:0] ext_addr;
  logic [31:0] ext_wdata;
  logic [2:0]  cs_n;
  logic [3:0]  sd_o, sd_oe, sd_i;
  logic [5:0]  rgb;
  logic        p4_valid, p4_ready, p4_we, p4_wready, p4_rvalid, p4_done;
  logic [24:0] p4_addr;
  logic [7:0]  p4_len, p4_wdata, mem_rdata;
  logic        b_ready, b_wready, b_rvalid, b_done;

  crac_core #(.T_PU_US(160), .ASSERT_NO_UNDERRUN(ASSERT_NO_UNDERRUN)) dut (
    .clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .csr_req, .csr_gnt, .csr_we, .csr_addr, .csr_wdata, .csr_rvalid, .csr_rdata, .irq,
    .ext_req, .ext_we, .ext_addr, .ext_wdata, .ext_rdata(32'hE07E_0000 | {20'd0, ext_addr}),
    .boot_done(1'b1), .boot_status(8'd0), .pad_btn(12'd0), .pad_present(1'b0), .boot_req_valid(1'b0), .boot_req_ready(b_ready), .boot_req_we(1'b0),
    .boot_req_addr(25'd0), .boot_req_len(8'd0), .boot_wdata(8'd0), .boot_wready(b_wready),
    .boot_rvalid(b_rvalid), .boot_mdone(b_done), .boot_fcopy_req(), .boot_fcopy_ack(1'b0), .mem_ready,
    .p4_req_valid(p4_valid), .p4_req_ready(p4_ready), .p4_req_we(p4_we), .p4_req_addr(p4_addr),
    .p4_req_len(p4_len), .p4_wdata(p4_wdata), .p4_wready(p4_wready), .p4_rvalid(p4_rvalid),
    .p4_done(p4_done), .mem_rdata,
    .force_bars(1'b0), .btn_pause(1'b0), .btn_step(1'b0), .btn_next(1'b0),
    .qspi_sck(sck), .qspi_cs_n(cs_n), .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .qspi1_sck(), .qspi1_cs_n(), .qspi1_sd_o(), .qspi1_sd_oe(), .qspi1_sd_i(4'd0),
    .vga_hs_n(hs_n), .vga_vs_n(vs_n), .vga_de(de), .vga_rgb(rgb), .dbg_ids(), .dbg_frame_done(), .dbg_underrun());

  qspi_pmod #(.T_SCK_OUT(T_SCK_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_OUT(T_SD_OUT), .T_SD_IN(T_SD_IN),
              .DELAY_MODE(DELAY_MODE), .VERBOSE(1)) pmod (.sck, .cs_n, .sd_o, .sd_oe, .sd_i);
  w25q128 #(.INIT_FILE(FLASH_INIT), .QE(FLASH_QE)) flash (.cs_n(pmod.cs_p[0]), .sck(pmod.sck_p), .io(pmod.bus));

  // back-door framebuffer preload (RAM A offset 0 = FB0)
  initial if (PRELOAD != "") $readmemh(PRELOAD, pmod.ram_a.mem);
  initial if (BAKE_PSRAM != "") $readmemh(BAKE_PSRAM, pmod.ram_a.mem, 32'h40000);

  // on every frame_done, dump the finished back buffer (back = front ? FB0 : FB1)
  integer nframe = 0;
  string  fname;
  always @(posedge clk_core) if (dut.frame_done) begin
    fname = $sformatf("frame_%0d.mem", nframe);
    if (dut.front) $writememh(fname, pmod.ram_a.mem, 32'h00000, 32'h0EFFF);
    else           $writememh(fname, pmod.ram_a.mem, 32'h10000, 32'h1EFFF);
    $display("[%0t] frame %0d done, %0d core cycles", $time, nframe, dut.u_raster.cyc);
    nframe = nframe + 1;
  end

  logic [31:0] soak_passes, soak_errors;
  logic [24:0] soak_fe;
  prbs_soak u_soak (.clk(clk_core), .rst_n(rst_core_n), .en(soak_en && mem_ready),
    .base(25'h180_0000), .size(24'd4096), .burst(8'(SOAK_BURST)),
    .req_valid(p4_valid), .req_ready(p4_ready), .req_we(p4_we), .req_addr(p4_addr), .req_len(p4_len),
    .wdata(p4_wdata), .wready(p4_wready), .rdata(mem_rdata), .rvalid(p4_rvalid), .done(p4_done),
    .passes(soak_passes), .errors(soak_errors), .first_err_addr(soak_fe));

  integer fd;
  initial fd = $fopen(DUMP, "w");
  always @(posedge clk_pix) $fwrite(fd, "%03x\n", {de, hs_n, vs_n, rgb});
  always @(negedge vs_n) $fflush(fd);
endmodule
`default_nettype wire
