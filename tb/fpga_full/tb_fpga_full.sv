// crac_fpga_top with the Xilinx stubs (100 MHz in -> 50 / 25 MHz), the APS6404L timing model
// and the W25Q128 model on the JA inout pins, and a UART pin driven by cocotb.
`timescale 1ns/1ps
`default_nettype none
module tb_fpga_full #(
  parameter real T_SCK_OUT = 0.0, T_CS_OUT = 0.0, T_SD_OUT = 0.0, T_SD_IN = 0.0
) (input wire logic btnC, input wire logic rx);
  logic clk = 1'b0;
  always #5 clk = ~clk;
  wire  [7:0] JA;
  wire  [2:0] JB;
  logic [5:0] led;
  logic [3:0] r, g, b;
  logic hs, vs, tx;
  crac_fpga_top #(.BAUD_DIV(50)) dut (.clk, .btnC, .btnU(1'b0), .btnL(1'b0), .btnR(1'b0), .sw(1'b0),
    .led, .RsRx(rx), .RsTx(tx), .JA, .JB, .vgaRed(r), .vgaGreen(g), .vgaBlue(b), .Hsync(hs), .Vsync(vs));
  // Pmod adapter: split signals for the timing model; the model drives JA when the FPGA doesn't
  logic [3:0] sd_i_m;
  qspi_pmod #(.T_SCK_OUT(T_SCK_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_OUT(T_SD_OUT), .T_SD_IN(T_SD_IN), .DELAY_MODE(0))
    pmod (.sck(JA[3]), .cs_n({JA[7], JA[6], JA[0]}), .sd_o({JA[5], JA[4], JA[2], JA[1]}),
          .sd_oe(dut.sd_oe), .sd_i(sd_i_m));
  assign JA[1] = dut.sd_oe[0] ? 1'bz : sd_i_m[0];
  assign JA[2] = dut.sd_oe[1] ? 1'bz : sd_i_m[1];
  assign JA[4] = dut.sd_oe[2] ? 1'bz : sd_i_m[2];
  assign JA[5] = dut.sd_oe[3] ? 1'bz : sd_i_m[3];
  assign JB[2] = 1'b0;                       // no gamepad
  w25q128 #(.QE(1'b0)) flash (.cs_n(pmod.cs_p[0]), .sck(pmod.sck_p), .io(pmod.bus));
endmodule
`default_nettype wire
