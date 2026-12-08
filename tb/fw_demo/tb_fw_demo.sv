// tb_fw_demo.sv: RV32I stand-in CPU (SRAM_WORDS of SRAM) running fw.hex -> OBI -> crac_croc_top with
// cmd_proc, copy, compute, tensor MAC and overlay on. Chip A (AW=20, 1 MiB) is preloaded from mem_a.mem;
// cocotb dumps byte ranges via dump_pulse. Every raster frame_done writes frame_<n>.mem (the buffer
// just rendered, 240 x 256 B). fw_word[0..3] mirror the four status words at the top of SRAM.
`timescale 1ns/1ps
`default_nettype none
module tb_fw_demo #(
  parameter int SRAM_WORDS = 1024,
  parameter int STAGE      = 0      // 0: CMDPROC/COPY/COMPUTE/TENSOR/OVERLAY on; else crac_pkg::STAGE_* profile only
) (
  input  wire logic        rst_n,
  output logic [31:0]      sentinel,
  output logic [31:0]      fw_word0,
  output logic [31:0]      fw_word1,
  output logic [31:0]      fw_fence,
  output logic             mem_ready,
  output logic             dbg_underrun,
  input  wire logic        dump_pulse,
  input  wire logic [19:0] dump_lo,
  input  wire logic [19:0] dump_hi,
  output logic [31:0]      cyc,
  output logic [7:0]       nframes
);
  logic clk_cpu = 1'b0, clk_core = 1'b0, clk_pix = 1'b0;
  always #13.5   clk_cpu  = ~clk_cpu;   // ~37 MHz async CPU domain
  always #10.0   clk_core = ~clk_core;  // 50 MHz GPU core domain
  always #19.875 clk_pix  = ~clk_pix;   // 25.175 MHz VGA pixel domain

  logic rst_cpu_n, rst_core_n, rst_pix_n;
  rst_sync u_rcpu  (.clk(clk_cpu),  .arst_n(rst_n), .rst_n(rst_cpu_n));
  rst_sync u_rcore (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rpix  (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  logic        obi_req, obi_gnt, obi_we, obi_rvalid, obi_err, cpu_irq;
  logic [3:0]  obi_be, obi_aid, obi_rid;
  logic [31:0] obi_addr, obi_wdata, obi_rdata;

  rv32i_obi_cpu #(.INIT_HEX("fw.hex"), .SRAM_WORDS(SRAM_WORDS)) u_cpu (
    .clk(clk_cpu), .rst_n(rst_cpu_n),
    .obi_req, .obi_gnt, .obi_we, .obi_be, .obi_addr, .obi_wdata, .obi_aid,
    .obi_rvalid, .obi_rdata, .obi_rid, .obi_err, .sentinel
  );
  assign fw_word0 = u_cpu.sram[SRAM_WORDS-4];
  assign fw_word1 = u_cpu.sram[SRAM_WORDS-3];
  assign fw_fence = u_cpu.sram[SRAM_WORDS-1];

  logic sck, hs_n, vs_n, de, boot_done, gpu_irq, frame_done;
  logic [2:0] cs_n;
  logic [3:0] sd_o, sd_oe, sd_i;
  logic [5:0] rgb;
  logic [71:0] ids;

  localparam bit ALL = (STAGE == 0);
  crac_croc_top #(.T_PU_US(1), .BOOT_EN(1'b0), .CMDPROC_EN(ALL), .COPY_EN(ALL), .COMPUTE_EN(ALL),
                  .TENSOR_EN(ALL), .OVERLAY_EN(ALL), .ASYNC_CDC(1'b1), .STAGE(STAGE)) u_top (
    .clk_cpu, .rst_cpu_n, .croc_rst_strap(1'b0),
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
    .dbg_ids(ids), .dbg_frame_done(frame_done), .dbg_underrun
  );

  logic [3:0] fo, foe, ao, aoe, bo, boe;
  qspi_fake #(.KIND(1), .AW(16)) u_f (.clk(clk_core), .sck, .cs_n(cs_n[0]), .din(sd_o), .dout(fo), .doe(foe));
  qspi_fake #(.KIND(0), .AW(20)) u_a (.clk(clk_core), .sck, .cs_n(cs_n[1]), .din(sd_o), .dout(ao), .doe(aoe));
  qspi_fake #(.KIND(0), .AW(16)) u_b (.clk(clk_core), .sck, .cs_n(cs_n[2]), .din(sd_o), .dout(bo), .doe(boe));
  assign sd_i = (foe & fo) | (aoe & ao) | (boe & bo);

  initial begin
    for (int i = 0; i < (1 << 20); i++) u_a.mem[i] = 8'h00;   // sparse image: unlisted bytes are 0
    $readmemh("mem_a.mem", u_a.mem);
  end

  initial begin cyc = '0; nframes = '0; end
  always @(posedge clk_core) begin
    cyc <= cyc + 32'd1;
    if (dump_pulse) $writememh("dump.mem", u_a.mem, dump_lo, dump_hi);
    if (frame_done) begin
      // The buffer just rendered is the back buffer (front only flips at the next vsync).
      if (u_top.u_gpu.u_core.front) $writememh($sformatf("frame_%0d.mem", nframes), u_a.mem, 20'h00000, 20'h0EFFF);
      else                          $writememh($sformatf("frame_%0d.mem", nframes), u_a.mem, 20'h10000, 20'h1EFFF);
      nframes <= nframes + 8'd1;
    end
  end

  logic unused_tb;
  assign unused_tb = ^{cpu_irq, gpu_irq, boot_done, hs_n, vs_n, de, rgb, ids};
endmodule
`default_nettype wire
