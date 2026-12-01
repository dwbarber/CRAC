// clocks.sv: Basys 3 clocking (FPGA-only). 100 MHz in -> MMCM, VCO 1000 MHz:
//   clk_core = 1000 / 20    = 50.000 MHz
//   clk_pix  = 1000 / 39.75 = 25.157 MHz (VGA 25.175 nominal: -0.07 %, within tolerance)
// CLKOUT0 is the only output with a fractional divider, so it carries the pixel clock.
`default_nettype none
module clocks (
  input  wire logic clk100,
  input  wire logic rst,        // async, active high (button)
  output logic      clk_core,
  output logic      clk_pix,
  output logic      locked
);
  logic fb, fb_buf, pix_unbuf, core_unbuf;
  MMCME2_BASE #(
    .CLKIN1_PERIOD(10.0), .DIVCLK_DIVIDE(1), .CLKFBOUT_MULT_F(10.0),
    .CLKOUT0_DIVIDE_F(39.75), .CLKOUT1_DIVIDE(20)
  ) u_mmcm (
    .CLKIN1(clk100), .CLKFBIN(fb_buf), .CLKFBOUT(fb), .RST(rst), .PWRDWN(1'b0), .LOCKED(locked),
    .CLKOUT0(pix_unbuf), .CLKOUT1(core_unbuf),
    .CLKFBOUTB(), .CLKOUT0B(), .CLKOUT1B(), .CLKOUT2(), .CLKOUT2B(), .CLKOUT3(), .CLKOUT3B(),
    .CLKOUT4(), .CLKOUT5(), .CLKOUT6());
  BUFG u_bfb  (.I(fb),         .O(fb_buf));
  BUFG u_bpix (.I(pix_unbuf),  .O(clk_pix));
  BUFG u_bcor (.I(core_unbuf), .O(clk_core));
endmodule
`default_nettype wire
