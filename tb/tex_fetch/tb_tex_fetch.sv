// tb_tex_fetch.sv: tex_fetch + PSRAM-calibrated mem_fake (LAT=32, BYTE_CYC=4 => 1B=36 clk, 8B=64 clk).
`timescale 1ns/1ps
`default_nettype none
module tb_tex_fetch #(
  parameter bit TEX_CACHE_EN = 1'b1,
  parameter     MEM_FILE = "tex.mem"
) (
  input  wire logic        rst_n,
  input  wire logic        frame_clear,
  input  wire logic        tiled_en,
  input  wire logic        req_valid,
  input  wire logic [24:0] tex_base,
  input  wire logic [7:0]  req_u,
  input  wire logic [7:0]  req_v,
  output logic             resp_valid,
  output logic [3:0]       texel_data,
  output logic             busy,
  output logic [31:0]      mem_reqs,
  output logic [31:0]      cyc_cnt
);
  logic clk = 1'b0;
  always #10 clk = ~clk;

  logic        m_req_valid, m_req_ready, m_rvalid, m_done;
  logic [24:0] m_req_addr;
  logic [7:0]  m_req_len, m_rdata;

  tex_fetch #(.TEX_CACHE_EN(TEX_CACHE_EN)) dut (
    .clk, .rst_n, .frame_clear, .tiled_en,
    .req_valid, .tex_base, .req_u, .req_v, .req_lod(2'd0),
    .resp_valid, .texel_data, .busy,
    .m_req_valid, .m_req_ready, .m_req_addr, .m_req_len,
    .m_rvalid, .m_rdata, .m_done);

  mem_fake #(.SIZE(1 << 16), .BASE(25'h100_0000), .LAT(32), .BYTE_CYC(4), .JITTER(0)) mem (
    .clk, .rst_n, .req_valid(m_req_valid), .req_ready(m_req_ready), .req_we(1'b0),
    .req_addr(m_req_addr), .req_len(m_req_len), .wdata(8'd0), .wready(),
    .rdata(m_rdata), .rvalid(m_rvalid), .done(m_done));

  initial $readmemh(MEM_FILE, mem.mem);

  always @(posedge clk) begin
    if (!rst_n) begin
      mem_reqs <= 32'd0;
      cyc_cnt  <= 32'd0;
    end else begin
      cyc_cnt <= cyc_cnt + 32'd1;
      if (m_req_valid && m_req_ready) mem_reqs <= mem_reqs + 32'd1;
    end
  end
endmodule
`default_nettype wire
