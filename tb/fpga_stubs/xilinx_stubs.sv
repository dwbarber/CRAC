// Behavioural stand-ins for Xilinx primitives, for Verilator lint / Icarus sim of fpga/ tops only.
// Not models: MMCME2_BASE just divides by 2 / 4 so a 100 MHz input gives 50 / 25 MHz.
`default_nettype none
/* verilator lint_off UNUSEDPARAM */
/* verilator lint_off UNUSEDSIGNAL */
module BUFG (input wire logic I, output logic O); assign O = I; endmodule
module MMCME2_BASE #(
  parameter real CLKIN1_PERIOD = 10.0, parameter int DIVCLK_DIVIDE = 1,
  parameter real CLKFBOUT_MULT_F = 1.0, parameter real CLKOUT0_DIVIDE_F = 1.0,
  parameter int CLKOUT1_DIVIDE = 1
) (
  input  wire logic CLKIN1, input wire logic CLKFBIN, input wire logic RST, input wire logic PWRDWN,
  output logic CLKFBOUT, output logic CLKFBOUTB, output logic LOCKED,
  output logic CLKOUT0, output logic CLKOUT0B, output logic CLKOUT1, output logic CLKOUT1B,
  output logic CLKOUT2, output logic CLKOUT2B, output logic CLKOUT3, output logic CLKOUT3B,
  output logic CLKOUT4, output logic CLKOUT5, output logic CLKOUT6
);
  logic [1:0] div = 2'b00;
  always @(posedge CLKIN1) div <= div + 1'b1;
  assign CLKOUT1 = div[0]; assign CLKOUT0 = div[1]; assign CLKFBOUT = CLKIN1; assign LOCKED = !RST;
  assign {CLKFBOUTB, CLKOUT0B, CLKOUT1B, CLKOUT2, CLKOUT2B, CLKOUT3, CLKOUT3B, CLKOUT4, CLKOUT5, CLKOUT6} = '0;
endmodule
/* verilator lint_on UNUSEDSIGNAL */
/* verilator lint_on UNUSEDPARAM */
`default_nettype wire
