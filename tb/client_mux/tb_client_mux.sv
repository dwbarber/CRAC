// tb_client_mux.sv: standalone unit wrapper around client_mux #(N, HIGH_PRI_0).
`timescale 1ns/1ps
`default_nettype none
module tb_client_mux #(
  parameter int N          = 7,
  parameter bit HIGH_PRI_0 = 1'b1
) (
  input  wire logic              rst_n,

  input  wire logic [N-1:0]      c_valid,
  output logic      [N-1:0]      c_ready,
  input  wire logic [N-1:0]      c_we,
  input  wire logic [N*25-1:0]   c_addr,
  input  wire logic [N*8-1:0]    c_len,
  input  wire logic [N*8-1:0]    c_wdata,
  output logic      [N-1:0]      c_wready,
  output logic      [N-1:0]      c_rvalid,
  output logic      [N-1:0]      c_done,

  output logic                   m_valid,
  input  wire logic              m_ready,
  output logic                   m_we,
  output logic      [24:0]       m_addr,
  output logic      [7:0]        m_len,
  output logic      [7:0]        m_wdata,
  input  wire logic              m_wready,
  input  wire logic              m_rvalid,
  input  wire logic              m_done
);
  logic clk = 1'b0;
  always #10 clk = ~clk;

  client_mux #(.N(N), .HIGH_PRI_0(HIGH_PRI_0)) dut (
    .clk, .rst_n,
    .c_valid, .c_ready, .c_we, .c_addr, .c_len, .c_wdata,
    .c_wready, .c_rvalid, .c_done,
    .m_valid, .m_ready, .m_we, .m_addr, .m_len, .m_wdata,
    .m_wready, .m_rvalid, .m_done
  );
endmodule
`default_nettype wire
