// tb_csr_cdc_rdc.sv: csr_cdc with independent CPU and GPU resets (37 MHz clk_cpu, 50 MHz clk_core).
// The core-side CSR slave counts every request it accepts, so a spurious or replayed transaction
// after a one-sided reset shows up as an extra access.
`timescale 1ns/1ps
`default_nettype none
module tb_csr_cdc_rdc (
  input  wire logic        rst_cpu_in_n,
  input  wire logic        rst_core_in_n,
  input  wire logic        m_req,
  output logic             m_gnt,
  input  wire logic        m_we,
  input  wire logic [11:0] m_addr,
  input  wire logic [31:0] m_wdata,
  output logic             m_rvalid,
  output logic [31:0]      m_rdata,
  input  wire logic        slow,        // 1: slave answers 20 core clocks after the grant
  output logic [31:0]      n_acc,       // accesses the slave accepted since its last reset
  output logic [31:0]      n_wr,
  output logic [11:0]      last_addr,
  output logic [31:0]      last_wdata
);
  logic clk_cpu = 1'b0, clk_core = 1'b0;
  always #13.5 clk_cpu  = ~clk_cpu;
  always #10.0 clk_core = ~clk_core;

  logic rst_cpu_n, rst_core_n;
  rst_sync u_rcpu  (.clk(clk_cpu),  .arst_n(rst_cpu_in_n),  .rst_n(rst_cpu_n));
  rst_sync u_rcore (.clk(clk_core), .arst_n(rst_core_in_n), .rst_n(rst_core_n));

  logic        s_req, s_gnt, s_we, s_rvalid, cpu_irq;
  logic [11:0] s_addr;
  logic [31:0] s_wdata, s_rdata;
  csr_cdc #(.ASYNC_CDC(1'b1)) dut (
    .clk_cpu, .rst_cpu_n, .m_req, .m_gnt, .m_we, .m_addr, .m_wdata, .m_rvalid, .m_rdata, .cpu_irq,
    .clk_core, .rst_core_n, .s_req, .s_gnt, .s_we, .s_addr, .s_wdata, .s_rvalid, .s_rdata, .core_irq(1'b0));

  // CSR slave: grants when idle, answers after 1 or 20 clocks; the slave itself is not reset by
  // rst_core_n so it also sees what the bridge does while the GPU side is in reset.
  logic        busy;
  logic [4:0]  wait_n;
  logic [31:0] rf [0:15];
  assign s_gnt = s_req && !busy;
  initial begin
    busy = 1'b0; s_rvalid = 1'b0; s_rdata = 32'd0; n_acc = 32'd0; n_wr = 32'd0;
    last_addr = 12'd0; last_wdata = 32'd0;
    for (int i = 0; i < 16; i++) rf[i] = 32'hC0DE_0000 | i;
  end
  always @(posedge clk_core) begin
    s_rvalid <= 1'b0;
    if (s_gnt) begin
      busy <= 1'b1;
      wait_n <= slow ? 5'd20 : 5'd0;
      n_acc <= n_acc + 32'd1;
      last_addr <= s_addr;
      if (s_we) begin
        n_wr <= n_wr + 32'd1;
        last_wdata <= s_wdata;
        rf[s_addr[5:2]] <= s_wdata;
      end
      s_rdata <= rf[s_addr[5:2]];
    end else if (busy) begin
      if (wait_n == 5'd0) begin
        busy <= 1'b0;
        s_rvalid <= 1'b1;
      end else begin
        wait_n <= wait_n - 5'd1;
      end
    end
  end
endmodule
`default_nettype wire
