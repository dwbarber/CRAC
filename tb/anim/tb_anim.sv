// tb_anim.sv: unit bench for anim_ctrl.sv.
`timescale 1ns/1ps
`default_nettype none
module tb_anim (
  input  wire logic               rst_n,
  input  wire logic               csr_wr,
  input  wire logic [11:0]        csr_addr,
  input  wire logic [31:0]        csr_wdata,
  output logic [31:0]             csr_rdata,
  input  wire logic               evt_frame_done,
  input  wire logic [11:0]        pad_btn,
  input  wire logic               pad_present,
  output logic                    scene_ovr,
  output logic                    scene_sel,
  output logic [24:0]             model_off,
  output logic signed [15:0]      pos_dx,
  output logic signed [15:0]      pos_dy,
  output logic [7:0]              scroll_u,
  output logic [7:0]              scroll_v
);
  logic clk = 1'b0;
  always #10 clk = ~clk;

  anim_ctrl dut (
    .clk, .rst_n, .csr_wr, .csr_addr, .csr_wdata, .csr_rdata,
    .evt_frame_done, .pad_btn, .pad_present,
    .scene_ovr, .scene_sel, .model_off, .pos_dx, .pos_dy, .scroll_u, .scroll_v);
endmodule
`default_nettype wire
