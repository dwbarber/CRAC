// tb_cmdproc_unit.sv: standalone unit wrapper around cmd_proc for exhaustive opcode, wrap, and malformed-packet tests (T8).
`timescale 1ns/1ps
`default_nettype none
module tb_cmdproc_unit (
  input  wire logic        rst_n,

  input  wire logic        csr_wr,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,

  input  wire logic        evt_vsync,
  input  wire logic [5:0]  busy_vec,
  input  wire logic [3:0]  ext_irq_evts,
  output logic             irq_ext,
  output logic             cp_busy,

  // Internal CSR master (captured by cocotb)
  output logic             m_csr_req,
  output logic             m_csr_we,
  output logic [11:0]      m_csr_addr,
  output logic [31:0]      m_csr_wdata,
  input  wire logic        m_csr_gnt,
  input  wire logic        m_csr_rvalid,

  // Memory master (served by cocotb)
  output logic             m_req_valid,
  input  wire logic        m_req_ready,
  output logic [24:0]      m_req_addr,
  output logic [7:0]       m_req_len,
  input  wire logic        m_rvalid,
  input  wire logic [7:0]  m_rdata,
  input  wire logic        m_done
);
  logic clk = 1'b0;
  always #10 clk = ~clk;

  cmd_proc dut (
    .clk, .rst_n,
    .csr_wr, .csr_addr, .csr_wdata, .csr_rdata,
    .evt_vsync, .busy_vec, .ext_irq_evts, .irq_ext, .cp_busy,
    .m_csr_req, .m_csr_we, .m_csr_addr, .m_csr_wdata, .m_csr_gnt, .m_csr_rvalid,
    .m_req_valid, .m_req_ready, .m_req_addr, .m_req_len, .m_rvalid, .m_rdata, .m_done
  );
endmodule
`default_nettype wire
