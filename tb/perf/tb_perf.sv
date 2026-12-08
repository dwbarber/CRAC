// tb_perf.sv: unit bench for perf_counters.sv + crac_core PERF_EN integration bench.
`timescale 1ns/1ps
`default_nettype none
module tb_perf (
  input  wire logic        rst_n,
  input  wire logic        csr_wr,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,
  input  wire logic        evt_raster_busy,
  input  wire logic        evt_geom_busy,
  input  wire logic        evt_tex_stall,
  input  wire logic        evt_shader_busy,
  input  wire logic [4:0]  evt_link_busy,
  input  wire logic        evt_frame_done
);
  logic clk = 1'b0;
  always #10 clk = ~clk;

  perf_counters dut (
    .clk, .rst_n, .csr_wr, .csr_addr, .csr_wdata, .csr_rdata,
    .evt_raster_busy, .evt_geom_busy, .evt_tex_stall, .evt_shader_busy,
    .evt_link_busy, .evt_frame_done);
endmodule
`default_nettype wire
