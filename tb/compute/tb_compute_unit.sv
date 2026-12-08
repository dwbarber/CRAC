// tb_compute_unit.sv: standalone unit wrapper around compute_core (+ internal compute_lsu).
`timescale 1ns/1ps
`default_nettype none
module tb_compute_unit #(
  parameter int PROG_DEPTH = 48,
  parameter bit MT_EN      = 1'b0
) (
  input  wire logic        rst_n,

  input  wire logic        csr_wr,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,

  output logic             busy,
  output logic             lsu_stall,
  output logic             done_evt,

  output logic             m_req_valid,
  input  wire logic        m_req_ready,
  output logic             m_req_we,
  output logic [24:0]      m_req_addr,
  output logic [7:0]       m_req_len,
  output logic [7:0]       m_wdata,
  input  wire logic        m_wready,
  input  wire logic [7:0]  m_rdata,
  input  wire logic        m_rvalid,
  input  wire logic        m_done
);
  logic clk = 1'b0;
  always #10 clk = ~clk;

  compute_core #(.PROG_DEPTH(PROG_DEPTH), .MT_EN(MT_EN)) dut (
    .clk, .rst_n,
    .csr_wr, .csr_addr, .csr_wdata, .csr_rdata,
    .busy, .lsu_stall, .done_evt,
    .m_req_valid, .m_req_ready, .m_req_we, .m_req_addr, .m_req_len,
    .m_wdata, .m_wready, .m_rdata, .m_rvalid, .m_done
  );
endmodule
`default_nettype wire
