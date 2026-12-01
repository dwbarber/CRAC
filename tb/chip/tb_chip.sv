// tb_chip.sv: the pad-ring top (rtl/chip/chip.sv + TSMC pad stubs) on the board models:
// APS6404L timing models + W25Q128 behind the qspi_pmod wrapper, a SNES pad model, and an SPI
// host driven by cocotb. The QSPI data pads are driven from the Pmod model whenever the chip
// isn't driving them (the chip's output enable is peeked); everything crosses the pad cells.
`timescale 1ns/1ps
`default_nettype none
module tb_chip #(
  parameter real    T_SCK_OUT = 0.0, T_CS_OUT = 0.0, T_SD_OUT = 0.0, T_SD_IN = 0.0,
  parameter integer DELAY_MODE = 0,
  parameter         FLASH_INIT = "",
  parameter bit     FLASH_QE = 1'b1
) (
  input  wire logic        rst_n,
  input  wire logic        spi_sck, spi_cs_n, spi_mosi,
  output wire              spi_miso,
  input  wire logic [11:0] pad_buttons,       // 1 = pressed
  input  wire logic        pad_connected
);
  logic clk_core = 1'b0, clk_pix = 1'b0;
  always #10     clk_core = ~clk_core;
  always #19.875 clk_pix  = ~clk_pix;

  wire        sck, cs0, cs1, cs2, latch, pclk, hs_n, vs_n, irq, tdo;
  wire [3:0]  sd;
  wire [5:0]  rgb;
  wire        pad_data_w;
  wire VDDPST, VSSPST, VDD, VSS;
  chip dut (
    .top_0(clk_core), .top_1(rst_n), .top_2(1'b0), .top_3(1'b0), .top_4(clk_pix), .top_5(1'b0),
    .top_6(tdo), .top_7(irq), .top_8(1'b0), .top_9(1'b0), .top_10(1'b0), .top_11(1'b0),
    .left_0(spi_sck), .left_1(spi_cs_n), .left_2(spi_mosi), .left_3(pad_data_w),
    .left_4(1'b0), .left_5(1'b0), .left_6(1'b0), .left_7(1'b0), .left_8(1'b0), .left_9(1'b0),
    .left_10(1'b0), .left_11(1'b0),
    .bottom_0(spi_miso), .bottom_1(latch), .bottom_2(pclk), .bottom_3(hs_n), .bottom_4(vs_n),
    .bottom_5(rgb[5]), .bottom_6(rgb[4]), .bottom_7(rgb[3]), .bottom_8(rgb[2]), .bottom_9(rgb[1]), .bottom_10(rgb[0]),
    .right_0(sck), .right_1(cs0), .right_2(sd[0]), .right_3(sd[1]), .right_4(sd[2]), .right_5(sd[3]),
    .right_6(cs1), .right_7(cs2), .right_8(1'b0), .right_9(1'b0), .right_10(1'b0), .right_11(1'b0),
    .VDDPST, .VSSPST, .VDD, .VSS);

  logic [3:0] oe, sd_from_mem;
  assign oe = dut.u_core.u_top.u_core.qspi_sd_oe;
  qspi_pmod #(.T_SCK_OUT(T_SCK_OUT), .T_CS_OUT(T_CS_OUT), .T_SD_OUT(T_SD_OUT), .T_SD_IN(T_SD_IN),
              .DELAY_MODE(DELAY_MODE), .VERBOSE(1)) pmod (.sck, .cs_n({cs2, cs1, cs0}), .sd_o(sd), .sd_oe(oe),
              .sd_i(sd_from_mem));
  w25q128 #(.INIT_FILE(FLASH_INIT), .QE(FLASH_QE)) flash (.cs_n(pmod.cs_p[0]), .sck(pmod.sck_p), .io(pmod.bus));
  genvar g;
  for (g = 0; g < 4; g++) begin : g_sd
    assign sd[g] = oe[g] ? 1'bz : sd_from_mem[g];
  end

  // SNES pad: 16-bit shift register, active low, bits 12..15 read 1; absent -> pad pulls low
  logic [15:0] sr = 16'hFFFF;
  always @(posedge latch) sr <= {4'hF, ~pad_buttons};
  always @(posedge pclk) if (!latch) sr <= {1'b1, sr[15:1]};
  assign pad_data_w = pad_connected ? sr[0] : 1'bz;

  // frame dumps (back buffer at each frame_done)
  integer nframe = 0;
  always @(posedge clk_core) if (dut.u_core.u_top.u_core.frame_done) begin
    if (dut.u_core.u_top.u_core.front) $writememh($sformatf("frame_%0d.mem", nframe), pmod.ram_a.mem, 32'h00000, 32'h0EFFF);
    else                               $writememh($sformatf("frame_%0d.mem", nframe), pmod.ram_a.mem, 32'h10000, 32'h1EFFF);
    $display("[%0t] frame %0d done", $time, nframe);
    nframe = nframe + 1;
  end
endmodule
`default_nettype wire
