// tb_top.sv: cocotb harness around the APS6404L timing model (third_party/psram_model).
// cocotb drives the controller-side pins directly (bit-banged SPI) to prove that the
// cocotb + Icarus 12 + timing-model flow works before qpi_phy exists (M1.3 reuses this).
`timescale 1ns/1ps
`default_nettype none
module tb_top #(
  parameter real    T_SCK_OUT  = 0.0,
  parameter real    T_CS_OUT   = 0.0,
  parameter real    T_SD_OUT   = 0.0,
  parameter real    T_SD_IN    = 0.0,
  parameter integer DELAY_MODE = 0
) (
  input  wire       sck,
  input  wire [2:0] cs_n,
  input  wire [3:0] sd_o,
  input  wire [3:0] sd_oe,
  output wire [3:0] sd_i
);
  qspi_pmod #(.T_SCK_OUT(T_SCK_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_OUT(T_SD_OUT),
              .T_SD_IN(T_SD_IN), .DELAY_MODE(DELAY_MODE), .VERBOSE(1))
    pmod (.sck(sck), .cs_n(cs_n), .sd_o(sd_o), .sd_oe(sd_oe), .sd_i(sd_i));
endmodule
`default_nettype wire
