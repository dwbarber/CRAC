// tb_vsim.sv: Verilator (--binary --timing) full-chip run: crac_core + qspi_fake memories.
// Boots, sets FEED_BASE / CTRL through the CSR bus, renders NFRAMES frames of the bake that is
// preloaded into RAM A at 0x40000, and writes each finished back buffer to frame_<n>.mem.
`timescale 1ns/1ps
`default_nettype none
module tb_vsim;
  parameter int NFRAMES = 2;
  parameter logic [255:0] SHPROG = '0;
  parameter int SHLEN = 0;
  parameter bit SHADER_EN = 1'b1;
  logic clk_core = 1'b0, clk_pix = 1'b0, rst_n = 1'b0;
  always #10     clk_core = ~clk_core;
  always #19.875 clk_pix  = ~clk_pix;
  logic rst_core_n, rst_pix_n;
  rst_sync u_rc (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  logic        csr_req = 1'b0, csr_we = 1'b0, csr_gnt, csr_rvalid, mem_ready;
  logic [11:0] csr_addr = '0;
  logic [31:0] csr_wdata = '0, csr_rdata;
  logic        sck, hs_n, vs_n, de, frame_done;
  logic [2:0]  cs_n;
  logic [3:0]  sd_o, sd_oe, sd_i, fo, foe, ao, aoe, bo, boe;
  logic [5:0]  rgb;
  logic [71:0] ids;

  crac_core #(.SHADER_EN(SHADER_EN)) dut (.clk_core, .rst_core_n, .clk_pix, .rst_pix_n,
    .csr_req, .csr_gnt, .csr_we, .csr_addr, .csr_wdata, .csr_rvalid, .csr_rdata, .irq(),
    .ext_req(), .ext_we(), .ext_addr(), .ext_wdata(), .ext_rdata(32'd0),
    .boot_done(1'b1), .boot_status(8'd0), .pad_btn(12'd0), .pad_present(1'b0), .boot_req_valid(1'b0), .boot_req_ready(), .boot_req_we(1'b0), .boot_req_addr(25'd0),
    .boot_req_len(8'd0), .boot_wdata(8'd0), .boot_wready(), .boot_rvalid(), .boot_mdone(),
    .boot_fcopy_req(), .boot_fcopy_ack(1'b0), .mem_ready,
    .p4_req_valid(1'b0), .p4_req_ready(), .p4_req_we(1'b0), .p4_req_addr(25'd0), .p4_req_len(8'd0),
    .p4_wdata(8'd0), .p4_wready(), .p4_rvalid(), .p4_done(), .mem_rdata(),
    .force_bars(1'b0), .btn_pause(1'b0), .btn_step(1'b0), .btn_next(1'b0),
    .qspi_sck(sck), .qspi_cs_n(cs_n), .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .qspi1_sck(), .qspi1_cs_n(), .qspi1_sd_o(), .qspi1_sd_oe(), .qspi1_sd_i(4'd0),
    .vga_hs_n(hs_n), .vga_vs_n(vs_n), .vga_de(de), .vga_rgb(rgb),
    .dbg_ids(ids), .dbg_frame_done(frame_done), .dbg_underrun());

  qspi_fake #(.KIND(1), .AW(16)) u_f (.clk(clk_core), .sck, .cs_n(cs_n[0]), .din(sd_o), .dout(fo), .doe(foe));
  qspi_fake #(.KIND(0), .AW(19)) u_a (.clk(clk_core), .sck, .cs_n(cs_n[1]), .din(sd_o), .dout(ao), .doe(aoe));
  qspi_fake #(.KIND(0), .AW(16)) u_b (.clk(clk_core), .sck, .cs_n(cs_n[2]), .din(sd_o), .dout(bo), .doe(boe));
  assign sd_i = (foe & fo) | (aoe & ao) | (boe & bo);

  initial $readmemh("bake.mem", u_a.mem, 32'h40000);

  // drive on the falling edge: gnt (combinational) and rvalid (registered) are stable there
  task automatic csr_write(input logic [11:0] a, input logic [31:0] d);
    @(negedge clk_core); csr_req = 1'b1; csr_we = 1'b1; csr_addr = a; csr_wdata = d;
    while (!csr_gnt) @(negedge clk_core);
    @(negedge clk_core); csr_req = 1'b0;              // accepted at the rising edge in between
    while (!csr_rvalid) @(negedge clk_core);
  endtask

  integer nframe = 0;
  initial begin
    #200 rst_n = 1'b1;
    #1000;
    csr_write(12'h06C, 32'h104_0000);              // FEED_BASE
    for (int i = 0; i < 8; i++) csr_write(12'h140 + 12'(4 * i), SHPROG[32 * i +: 32]);   // SHADER_PROG
    csr_write(12'h160, 32'(SHLEN));                 // SHADER_LEN
    wait (mem_ready);
    $display("ids %h", ids);
    csr_write(12'h008, 32'h00FF_0035);              // CTRL: run
  end
  always @(posedge clk_core) if (frame_done) begin
    if (dut.front) $writememh($sformatf("frame_%0d.mem", nframe), u_a.mem, 32'h00000, 32'h0EFFF);
    else           $writememh($sformatf("frame_%0d.mem", nframe), u_a.mem, 32'h10000, 32'h1EFFF);
    $display("frame %0d done at %0t, %0d cycles", nframe, $time, dut.u_raster.cyc);
    nframe = nframe + 1;
    if (nframe == NFRAMES) $finish;
  end
  initial begin #500_000_000; $display("TIMEOUT"); $finish; end
endmodule
`default_nettype wire
