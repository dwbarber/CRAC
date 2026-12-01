// Simulates fpga/basys3/crac_m1_1_top with the Xilinx stubs (100 MHz -> 50 / 25 MHz), dumping
// the board pins every pixel clock: {Hsync, Vsync, vgaRed, vgaGreen, vgaBlue}.
`timescale 1ns/1ps
`default_nettype none
module tb_fpga_top (input wire logic btnC, input wire logic [2:0] sw);
  logic clk = 1'b0;
  always #5 clk = ~clk;
  logic [3:0] led, r, g, b;
  logic hs, vs;
  crac_m1_1_top dut (.clk, .btnC, .sw, .led, .vgaRed(r), .vgaGreen(g), .vgaBlue(b), .Hsync(hs), .Vsync(vs));
  integer fd;
  initial fd = $fopen("pins.txt", "w");
  always @(posedge dut.clk_pix) $fwrite(fd, "%04x\n", {2'b00, hs, vs, r, g, b});
  always @(negedge vs) $fflush(fd);
endmodule
`default_nettype wire
