// tb_croc_bridge.sv: async CDC (37 MHz clk_cpu vs 50 MHz clk_core) + SPI contention + strap bench.
`timescale 1ns/1ps
`default_nettype none
module tb_croc_bridge (
  input  wire logic        rst_n,
  input  wire logic        croc_rst_strap,
  input  wire logic        obi_req,
  output logic             obi_gnt,
  input  wire logic        obi_we,
  input  wire logic [3:0]  obi_be,
  input  wire logic [31:0] obi_addr,
  input  wire logic [31:0] obi_wdata,
  input  wire logic [3:0]  obi_aid,
  output logic             obi_rvalid,
  output logic [31:0]      obi_rdata,
  output logic [3:0]       obi_rid,
  output logic             obi_err,
  output logic             cpu_irq,
  input  wire logic        spi_req,
  output logic             spi_gnt,
  input  wire logic        spi_we,
  input  wire logic [11:0] spi_addr,
  input  wire logic [31:0] spi_wdata,
  output logic             spi_rvalid,
  output logic [31:0]      spi_rdata,
  input  wire logic        gpu_irq_in
);
  logic clk_cpu = 1'b0, clk_core = 1'b0;
  always #13.5 clk_cpu  = ~clk_cpu;   // ~37.04 MHz async
  always #10.0 clk_core = ~clk_core;  // 50.00 MHz

  logic rst_cpu_n, rst_core_n;
  rst_sync u_rcpu  (.clk(clk_cpu),  .arst_n(rst_n), .rst_n(rst_cpu_n));
  rst_sync u_rcore (.clk(clk_core), .arst_n(rst_n), .rst_n(rst_core_n));

  logic        gpu_req, gpu_gnt, gpu_we, gpu_rvalid;
  logic [11:0] gpu_addr;
  logic [31:0] gpu_wdata, gpu_rdata;

  crac_croc_bridge #(.ASYNC_CDC(1'b1)) dut (
    .clk_cpu, .rst_cpu_n, .croc_rst_strap,
    .obi_req, .obi_gnt, .obi_we, .obi_be, .obi_addr, .obi_wdata, .obi_aid,
    .obi_rvalid, .obi_rdata, .obi_rid, .obi_err, .cpu_irq,
    .clk_core, .rst_core_n,
    .spi_req, .spi_gnt, .spi_we, .spi_addr, .spi_wdata, .spi_rvalid, .spi_rdata,
    .gpu_req, .gpu_gnt, .gpu_we, .gpu_addr, .gpu_wdata, .gpu_rvalid, .gpu_rdata,
    .gpu_irq(gpu_irq_in)
  );

  // Simple 64-word CSR slave with 1-cycle latency
  logic [31:0] rf [0:63];
  assign gpu_gnt = gpu_req;
  always_ff @(posedge clk_core or negedge rst_core_n) begin
    if (!rst_core_n) begin
      gpu_rvalid <= 1'b0;
      gpu_rdata  <= 32'd0;
      for (int i = 0; i < 64; i++) rf[i] <= 32'hA000_0000 | i[31:0];
    end else begin
      gpu_rvalid <= gpu_req;
      if (gpu_req) begin
        if (gpu_we) begin
          rf[gpu_addr[7:2]] <= gpu_wdata;
          gpu_rdata <= 32'd0;
        end else begin
          gpu_rdata <= rf[gpu_addr[7:2]];
        end
      end
    end
  end
endmodule
`default_nettype wire
