// tb_shader_mt_unit.sv: standalone compute_core #(.MT_EN(1)) + configurable-latency 16 KiB SRAM
// for fast, thorough MT contention, asymmetric-exit, Mandelbrot, and Game of Life tests (T6).
`timescale 1ns/1ps
`default_nettype none
module tb_shader_mt_unit #(
  parameter int MEM_LAT = 10
) (
  input  wire logic        rst_n,

  input  wire logic        csr_wr,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,

  output logic             busy,
  output logic             lsu_stall,
  output logic             done_evt,

  // Sideband SRAM access for fast test setup & verification
  input  wire logic        tb_we,
  input  wire logic [13:0] tb_addr,
  input  wire logic [7:0]  tb_wdata,
  output logic [7:0]       tb_rdata,

  // Telemetry counters for MT contention & cycle checks
  output logic [31:0]      cyc_busy,
  output logic [31:0]      cyc_stall,
  output logic [31:0]      cnt_both_lsu_wait
);
  logic clk = 1'b0;
  always #10 clk = ~clk;

  logic        m_req_valid, m_req_ready, m_req_we;
  logic [24:0] m_req_addr;
  logic [7:0]  m_req_len, m_wdata, m_rdata;
  logic        m_wready, m_rvalid, m_done;

  compute_core #(.PROG_DEPTH(48), .MT_EN(1'b1)) dut (
    .clk, .rst_n,
    .csr_wr, .csr_addr, .csr_wdata, .csr_rdata,
    .busy, .lsu_stall, .done_evt,
    .m_req_valid, .m_req_ready, .m_req_we, .m_req_addr, .m_req_len,
    .m_wdata, .m_wready, .m_rdata, .m_rvalid, .m_done
  );

  // 16 KiB behavioral SRAM with MEM_LAT-cycle access latency to exercise MT latency hiding
  logic [7:0] sram [0:16383];
  assign tb_rdata = sram[tb_addr];

  localparam logic [1:0] S_IDLE = 2'd0, S_WAIT = 2'd1, S_XFER = 2'd2;
  logic [1:0]  sst;
  logic        s_we;
  logic [13:0] s_addr;
  logic [7:0]  s_rem, s_lat;

  assign m_req_ready = (sst == S_IDLE);
  assign m_wready    = (sst == S_XFER) && s_we;
  assign m_rvalid    = (sst == S_XFER) && !s_we;
  assign m_rdata     = ((sst == S_XFER) && !s_we) ? sram[s_addr] : 8'd0;
  assign m_done      = (sst == S_XFER) && (s_rem == 8'd0);

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      sst    <= S_IDLE;
      s_we   <= 1'b0;
      s_addr <= 14'd0;
      s_rem  <= 8'd0;
      s_lat  <= 8'd0;
      cyc_busy          <= 32'd0;
      cyc_stall         <= 32'd0;
      cnt_both_lsu_wait <= 32'd0;
    end else begin
      if (tb_we) sram[tb_addr] <= tb_wdata;

      if (busy) begin
        cyc_busy <= cyc_busy + 32'd1;
        if (lsu_stall) cyc_stall <= cyc_stall + 32'd1;
        // Count cycles where one thread is waiting on LSU while the other thread is trying to issue an LSU op
        if (dut.lsu_busy && dut.any_run && dut.is_mem_op)
          cnt_both_lsu_wait <= cnt_both_lsu_wait + 32'd1;
      end else if (csr_wr && csr_addr == crac_pkg::CSR_COMP_CTRL && csr_wdata[0]) begin
        cyc_busy          <= 32'd0;
        cyc_stall         <= 32'd0;
        cnt_both_lsu_wait <= 32'd0;
      end

      case (sst)
        S_IDLE: begin
          if (m_req_valid) begin
            s_we   <= m_req_we;
            s_addr <= m_req_addr[13:0];
            s_rem  <= m_req_len;
            if (MEM_LAT > 0) begin
              s_lat <= MEM_LAT[7:0] - 8'd1;
              sst   <= S_WAIT;
            end else begin
              sst <= S_XFER;
            end
          end
        end
        S_WAIT: begin
          if (s_lat == 8'd0) sst <= S_XFER;
          else               s_lat <= s_lat - 8'd1;
        end
        S_XFER: begin
          if (s_we) sram[s_addr] <= m_wdata;
          if (s_rem == 8'd0) sst <= S_IDLE;
          else begin
            s_addr <= s_addr + 14'd1;
            s_rem  <= s_rem - 8'd1;
          end
        end
        default: sst <= S_IDLE;
      endcase
    end
  end
endmodule
`default_nettype wire
