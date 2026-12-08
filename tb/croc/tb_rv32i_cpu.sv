// tb_rv32i_cpu.sv: standalone harness for rv32i_obi_cpu (direct ISA & crt0 tests).
`timescale 1ns/1ps
`default_nettype none
module tb_rv32i_cpu #(
  parameter int          SRAM_WORDS = 1024,
  parameter logic [31:0] SRAM_INIT  = 32'd0
) (
  input  wire logic        rst_n,
  input  wire logic [11:0] dbg_sram_idx,
  output logic [31:0]      dbg_sram_data,
  output logic [31:0]      sentinel
);
  logic clk = 1'b0;
  always #10.0 clk = ~clk;

  logic        obi_req, obi_we, obi_rvalid, obi_err;
  logic [3:0]  obi_be, obi_aid, obi_rid;
  logic [31:0] obi_addr, obi_wdata, obi_rdata;

  rv32i_obi_cpu #(
    .INIT_HEX("prog.hex"),
    .SRAM_WORDS(SRAM_WORDS),
    .SRAM_INIT(SRAM_INIT)
  ) u_cpu (
    .clk, .rst_n,
    .obi_req, .obi_gnt(obi_req), .obi_we, .obi_be, .obi_addr, .obi_wdata, .obi_aid,
    .obi_rvalid, .obi_rdata, .obi_rid, .obi_err, .sentinel
  );

  // Simple 1-cycle OBI responder (returns 0) so unexpected external accesses never deadlock.
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      obi_rvalid <= 1'b0;
      obi_rdata  <= 32'd0;
      obi_rid    <= 4'd0;
      obi_err    <= 1'b0;
    end else begin
      obi_rvalid <= obi_req;
      obi_rdata  <= 32'd0;
      obi_rid    <= obi_aid;
      obi_err    <= 1'b0;
    end
  end

  localparam int SAW = $clog2(SRAM_WORDS);
  assign dbg_sram_data = u_cpu.sram[dbg_sram_idx[SAW-1:0]];

  logic unused_tb;
  assign unused_tb = ^{obi_we, obi_be, obi_addr, obi_wdata, dbg_sram_idx};
endmodule
`default_nettype wire
