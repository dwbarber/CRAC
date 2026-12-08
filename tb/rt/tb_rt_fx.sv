// tb_rt_fx.sv: crac_core #(.CMDPROC_EN(1), .COMPUTE_EN(1), .RT_EN(1), .RT_FRAME_EN(RT_FRAME_EN)) + qspi_fake
// (chip A AW=20, 1 MiB) for the RT frame tests: raygen, shadow pass, from_prim, overflow count and the
// raygen -> shadow -> shade-kernel frame flow. Chip A is preloaded from mem_a.mem; any byte range can be
// dumped to dump.mem (dump_pulse + dump_lo/dump_hi). cyc counts core clocks; irq_cyc latches cyc on each
// irq rising edge; a_cs_cnt counts chip A CS# falls (memory traffic).
`timescale 1ns/1ps
`default_nettype none
module tb_rt_fx #(
  parameter bit RT_FRAME_EN = 1'b1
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
  output logic             dbg_underrun,
  input  wire logic        dump_pulse,
  input  wire logic [19:0] dump_lo,
  input  wire logic [19:0] dump_hi,
  output logic [31:0]      cyc,
  output logic [31:0]      irq_cyc,
  output logic [31:0]      a_cs_cnt
);
  logic clk_core = 1'b0, clk_pix = 1'b0;
  always #10     clk_core = ~clk_core;
  always #19.875 clk_pix  = ~clk_pix;

  logic rst_core_n, rst_pix_n;
  rst_sync u_rc (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));
  rst_sync u_rp (.clk(clk_pix),  .arst_n(rst_n), .rst_n(rst_pix_n));

  logic sck, hs_n, vs_n, de, frame_done;
  logic [2:0] cs_n;
  logic [3:0] sd_o, sd_oe, sd_i;
  logic [5:0] rgb;
  logic [71:0] ids;

  crac_core #(.T_PU_US(1), .CMDPROC_EN(1'b1), .COMPUTE_EN(1'b1), .RT_EN(1'b1),
              .RT_FRAME_EN(RT_FRAME_EN)) dut (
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

  logic irq_q = 1'b0, csa_q = 1'b1;
  initial begin cyc = '0; irq_cyc = '0; a_cs_cnt = '0; end
  always @(posedge clk_core) begin
    cyc   <= cyc + 32'd1;
    irq_q <= irq;
    csa_q <= cs_n[1];
    if (irq && !irq_q) irq_cyc <= cyc;
    if (csa_q && !cs_n[1]) a_cs_cnt <= a_cs_cnt + 32'd1;
    if (dump_pulse) $writememh("dump.mem", u_a.mem, dump_lo, dump_hi);
  end
endmodule
`default_nettype wire
