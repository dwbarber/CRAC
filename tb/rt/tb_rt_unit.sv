// tb_rt_unit.sv: standalone unit wrapper around rt_unit #(.RT_FRAME_EN(1)) with fast 64 KiB SRAM.
`timescale 1ns/1ps
`default_nettype none
module tb_rt_unit #(
  parameter bit RT_FRAME_EN = 1'b1
) (
  input  wire logic        rst_n,
  input  wire logic        csr_wr,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,
  output logic             busy,
  output logic             done_evt,
  input  wire logic        dump_pulse
);
  logic clk = 1'b0;
  always #10 clk = ~clk;

  logic        m_req_valid, m_req_ready, m_req_we;
  logic [24:0] m_req_addr;
  logic [7:0]  m_req_len, m_wdata, m_rdata;
  logic        m_wready, m_rvalid, m_done;

  rt_unit #(.RT_FRAME_EN(RT_FRAME_EN)) dut (
    .clk, .rst_n,
    .csr_wr, .csr_addr, .csr_wdata, .csr_rdata,
    .busy, .done_evt,
    .m_req_valid, .m_req_ready, .m_req_we, .m_req_addr, .m_req_len,
    .m_wdata, .m_wready, .m_rdata, .m_rvalid, .m_done
  );

  // Fast 64 KiB behavioral SRAM serving 1 byte/clock matching psram_ctrl protocol
  logic [7:0] sram [0:65535];
  initial $readmemh("rt_extra_in.mem", sram);

  logic        s_active, s_we;
  logic [15:0] s_addr;
  logic [7:0]  s_rem; // bytes remaining after current beat (0 = last beat)

  assign m_req_ready = !s_active;
  assign m_wready    = s_active && s_we;
  assign m_rvalid    = s_active && !s_we;
  assign m_rdata     = (s_active && !s_we) ? sram[s_addr] : 8'd0;
  assign m_done      = s_active && (s_rem == 8'd0);

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      s_active <= 1'b0;
      s_we     <= 1'b0;
      s_addr   <= 16'd0;
      s_rem    <= 8'd0;
    end else begin
      if (!s_active) begin
        if (m_req_valid) begin
          s_active <= 1'b1;
          s_we     <= m_req_we;
          s_addr   <= m_req_addr[15:0];
          s_rem    <= m_req_len;
        end
      end else begin
        if (s_we) sram[s_addr] <= m_wdata;
        if (s_rem == 8'd0) begin
          s_active <= 1'b0;
        end else begin
          s_addr <= s_addr + 16'd1;
          s_rem  <= s_rem - 8'd1;
        end
      end
    end
  end

  always @(posedge clk) begin
    if (dump_pulse) begin
      $writememh("rt_extra_out.mem", sram);
    end
  end
endmodule
`default_nettype wire
