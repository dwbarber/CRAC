`timescale 1ns/1ps
`default_nettype none
// Wrapper: SAME_CLK ties rclk to wclk (core = pix case).
module tb_async_fifo #(parameter bit SAME_CLK = 1'b0) (
  input  wire logic wclk, input wire logic rclk_in, input wire logic wrst_n, input wire logic rrst_n,
  input  wire logic wr_en, input wire logic [7:0] wdata, output logic full, output logic [6:0] wr_level,
  input  wire logic rd_en, output logic [7:0] rdata, output logic empty);
  wire logic rclk = SAME_CLK ? wclk : rclk_in;
  async_fifo #(.W(8), .DEPTH(64)) u (.wclk, .wrst_n, .wr_en, .wdata, .full, .wr_level,
                                      .rclk, .rrst_n, .rd_en, .rdata, .empty);
endmodule
`default_nettype wire
