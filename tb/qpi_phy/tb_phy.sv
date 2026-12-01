// qpi_phy + APS6404L timing model (qspi_pmod: RAM A/B on CS1/CS2) + W25Q128 model on CS0.
`timescale 1ns/1ps
`default_nettype none
module tb_phy #(
  parameter real    T_SCK_OUT = 0.0, T_CS_OUT = 0.0, T_SD_OUT = 0.0, T_SD_IN = 0.0,
  parameter integer DELAY_MODE = 0,
  parameter         FLASH_INIT = "flash.mem",
  parameter         FLASH_QE   = 1'b1
) (
  input  wire logic        rst_n,
  input  wire logic [3:0]  sck_div, sample_dly, cs_gap,
  input  wire logic        d_valid,
  output logic             d_ready,
  input  wire logic [1:0]  d_cs,
  input  wire logic [7:0]  d_cmd,
  input  wire logic        d_cmd_q, d_addr_en,
  input  wire logic [23:0] d_addr,
  input  wire logic        d_addr_q, d_mode_en,
  input  wire logic [7:0]  d_mode,
  input  wire logic [3:0]  d_dummy,
  input  wire logic        d_data_q, d_we,
  input  wire logic [8:0]  d_nbytes,
  input  wire logic [7:0]  wdata,
  output logic             w_take,
  output logic [7:0]       rdata,
  output logic             rvalid, done
);
  logic clk = 1'b0;
  always #10 clk = ~clk;                       // 50 MHz core
  logic sck;
  logic [2:0] cs_n;
  logic [3:0] sd_o, sd_oe, sd_i;
  qpi_phy dut (.clk, .rst_n, .sck_div, .sample_dly, .cs_gap, .d_valid, .d_ready, .d_cs, .d_cmd,
               .d_cmd_q, .d_addr_en, .d_addr, .d_addr_q, .d_mode_en, .d_mode, .d_dummy, .d_data_q,
               .d_we, .d_nbytes, .wdata, .w_take, .rdata, .rvalid, .done,
               .sck, .cs_n, .sd_o, .sd_oe, .sd_i);
  qspi_pmod #(.T_SCK_OUT(T_SCK_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_OUT(T_SD_OUT), .T_SD_IN(T_SD_IN),
              .DELAY_MODE(DELAY_MODE), .VERBOSE(1))
    pmod (.sck, .cs_n, .sd_o, .sd_oe, .sd_i);
  // The flash sits on the Pmod's delayed bus, as qspi_pmod.v's header suggests.
  w25q128 #(.INIT_FILE(FLASH_INIT), .QE(FLASH_QE)) flash (.cs_n(pmod.cs_p[0]), .sck(pmod.sck_p), .io(pmod.bus));
endmodule
`default_nettype wire
