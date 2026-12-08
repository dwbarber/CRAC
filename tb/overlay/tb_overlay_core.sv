// tb_overlay_core.sv: crac_core #(.OVERLAY_EN(1), .COPY_EN(1)) + APS6404L timing model + W25Q128.
// Back-door preloads into RAM A: FB0 (PRELOAD), the baked scene at 0x40000 (BAKE_PSRAM) and a
// zeroed overlay buffer at 0xC0000 (OVL_CLEAR). The font is loaded by cocotb through PORT3 and the
// text is drawn with COPY. Pixel pins are dumped like tb/display; each finished raster frame is
// written to frame_<n>.mem (as tb/core); dump_pulse writes the overlay buffer to ovl_buf.mem.
`timescale 1ns/1ps
`default_nettype none
module tb_overlay_core #(
  parameter real    T_SCK_OUT = 0.0, T_CS_OUT = 0.0, T_SD_OUT = 0.0, T_SD_IN = 0.0,
  parameter integer DELAY_MODE = 0,
  parameter bit     OVERLAY_EN = 1'b1,
  parameter int     OVL_BPP    = 2,
  parameter bit     OVL_REPLAY = 1'b1,
  parameter         PRELOAD    = "fb.mem",
  parameter         BAKE_PSRAM = "bake.mem",
  parameter         OVL_CLEAR  = "ovl_clear.mem",
  parameter         DUMP       = "dump.txt"
) (
  input  wire logic        rst_n,
  input  wire logic        csr_req, csr_we,
  output logic             csr_gnt, csr_rvalid,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,
  input  wire logic        dump_pulse
);
  logic clk_core = 1'b0, clk_pix = 1'b0;
  always #10     clk_core = ~clk_core;
  always #19.875 clk_pix  = ~clk_pix;
  logic rst_core_n, rst_pix_n;
  rst_sync u_rc (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  logic        irq, mem_ready, sck, hs_n, vs_n, de, dbg_underrun, dbg_frame_done;
  logic [2:0]  cs_n;
  logic [3:0]  sd_o, sd_oe, sd_i;
  logic [5:0]  rgb;

  crac_core #(.T_PU_US(160), .ASSERT_NO_UNDERRUN(1'b1), .COPY_EN(1'b1),
              .OVERLAY_EN(OVERLAY_EN), .OVL_BPP(OVL_BPP), .OVL_REPLAY(OVL_REPLAY)) dut (
    .clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .csr_req, .csr_gnt, .csr_we, .csr_addr, .csr_wdata, .csr_rvalid, .csr_rdata, .irq,
    .ext_req(), .ext_we(), .ext_addr(), .ext_wdata(), .ext_rdata(32'd0),
    .boot_done(1'b1), .boot_status(8'd0), .pad_btn(12'd0), .pad_present(1'b0),
    .boot_req_valid(1'b0), .boot_req_ready(), .boot_req_we(1'b0), .boot_req_addr(25'd0),
    .boot_req_len(8'd0), .boot_wdata(8'd0), .boot_wready(), .boot_rvalid(), .boot_mdone(), .boot_fcopy_req(), .boot_fcopy_ack(1'b0), .mem_ready,
    .p4_req_valid(1'b0), .p4_req_ready(), .p4_req_we(1'b0), .p4_req_addr(25'd0), .p4_req_len(8'd0),
    .p4_wdata(8'd0), .p4_wready(), .p4_rvalid(), .p4_done(), .mem_rdata(),
    .force_bars(1'b0), .btn_pause(1'b0), .btn_step(1'b0), .btn_next(1'b0),
    .qspi_sck(sck), .qspi_cs_n(cs_n), .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .qspi1_sck(), .qspi1_cs_n(), .qspi1_sd_o(), .qspi1_sd_oe(), .qspi1_sd_i(4'd0),
    .vga_hs_n(hs_n), .vga_vs_n(vs_n), .vga_de(de), .vga_rgb(rgb),
    .dbg_ids(), .dbg_frame_done, .dbg_underrun);

  qspi_pmod #(.T_SCK_OUT(T_SCK_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_OUT(T_SD_OUT), .T_SD_IN(T_SD_IN),
              .DELAY_MODE(DELAY_MODE), .VERBOSE(1)) pmod (.sck, .cs_n, .sd_o, .sd_oe, .sd_i);
  w25q128 #(.INIT_FILE(""), .QE(1'b1)) flash (.cs_n(pmod.cs_p[0]), .sck(pmod.sck_p), .io(pmod.bus));

  initial if (PRELOAD != "")    $readmemh(PRELOAD,    pmod.ram_a.mem);
  initial if (PRELOAD != "")    $readmemh(PRELOAD,    pmod.ram_a.mem, 32'h10000);   // FB1 = FB0 at start
  initial if (BAKE_PSRAM != "") $readmemh(BAKE_PSRAM, pmod.ram_a.mem, 32'h40000);
  initial if (OVL_CLEAR != "")  $readmemh(OVL_CLEAR,  pmod.ram_a.mem, 32'hC0000);

  integer nframe = 0;
  string  fname;
  always @(posedge clk_core) if (dut.frame_done) begin
    fname = $sformatf("frame_%0d.mem", nframe);
    if (dut.front) $writememh(fname, pmod.ram_a.mem, 32'h00000, 32'h0EFFF);
    else           $writememh(fname, pmod.ram_a.mem, 32'h10000, 32'h1EFFF);
    nframe = nframe + 1;
  end
  always @(posedge clk_core) if (dump_pulse)
    $writememh("ovl_buf.mem", pmod.ram_a.mem, 32'hC0000, 32'hC77FF);

  integer fd;
  initial fd = $fopen(DUMP, "w");
  always @(posedge clk_pix) $fwrite(fd, "%03x\n", {de, hs_n, vs_n, rgb});
  always @(negedge vs_n) $fflush(fd);
endmodule
`default_nettype wire
