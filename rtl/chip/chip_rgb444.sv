// chip_rgb444.sv: additive TSMC 180 nm 48-pad ring top with 12-bit RGB444 VGA output.
// Keeps bottom_5..10 as RGB MSBs {R3,R2,G3,G2,B3,B2} (backward-compatible with chip.sv)
// and maps the 6 RGB LSBs {R1,R0,G1,G0,B1,B0} onto previously unused pads left_6..11 (+6 active pads).
`default_nettype none
module chip_rgb444 #(
  parameter bit SCREENDOOR_EN = 1'b0,
  parameter int STAGE         = 3           // crac_pkg::STAGE_*: 3 = Stage C (the tapeout build), 0 = Stage B
) (
  input  wire top_0, top_1, top_2, top_3, top_4, top_5,
  output wire top_6, top_7,
  input  wire top_8, top_9, top_10, top_11,
  input  wire left_0, left_1, left_2, left_3,
  input  wire left_4, left_5,
  output wire left_6, left_7, left_8, left_9, left_10, left_11,
  output wire bottom_0, bottom_1, bottom_2, bottom_3, bottom_4,
  output wire bottom_5, bottom_6, bottom_7, bottom_8, bottom_9, bottom_10,
  output wire right_0, right_1,
  inout  wire right_2, right_3, right_4, right_5,
  output wire right_6, right_7,
  input  wire right_8, right_9, right_10, right_11,
  inout  wire VDDPST, VSSPST, VDD, VSS
);
  wire tiehi = 1'b1;
  wire tielo = 1'b0;

  logic clk_core, rst_n, scan_en, scan_mode, clk_pix, tdi, tdo, irq;
  logic spi_sck, spi_cs_n, spi_mosi, spi_miso, pad_data, pad_latch, pad_clk;
  logic qspi_sck, hs_n, vs_n;
  logic [2:0]  qspi_cs_n;
  logic [3:0]  sd_o, sd_oe, sd_i;
  logic [11:0] rgb;

  crac_chip_core #(.PAL_RGB_BITS(12), .SCREENDOOR_EN(SCREENDOOR_EN), .STAGE(STAGE)) u_core (
    .clk_core, .rst_n, .clk_pix, .scan_mode, .scan_en, .tdi, .tdo, .irq,
    .spi_sck, .spi_cs_n, .spi_mosi, .spi_miso, .pad_latch, .pad_clk, .pad_data,
    .qspi_sck, .qspi_cs_n, .qspi_sd_o(sd_o), .qspi_sd_oe(sd_oe), .qspi_sd_i(sd_i),
    .vga_hs_n(hs_n), .vga_vs_n(vs_n), .vga_rgb(rgb));

  // TSMC tpd018nv IO pad macros (active-low OEN, active-high IE)
`define PADIN(PADNAME, SIG) \
    PDDW0812SCDG IO_``PADNAME ( .I(tielo), .OEN(tiehi), .DS(tiehi), .PE(tiehi), .PAD(PADNAME), .C(SIG), .IE(tiehi) )
`define PADUNUSED(PADNAME) \
    PDDW0812SCDG IO_``PADNAME ( .I(tielo), .OEN(tiehi), .DS(tiehi), .PE(tiehi), .PAD(PADNAME), .C(), .IE(tiehi) )
`define PADOUT(PADNAME, SIG) \
    PDDW0812SCDG IO_``PADNAME ( .I(SIG), .OEN(tielo), .DS(tiehi), .PE(tiehi), .PAD(PADNAME), .C(), .IE(tielo) )
`define PADINOUT_PU(PADNAME, SIG_I, SIG_OE, SIG_C) \
    PDUW0812SCDG IO_``PADNAME ( .I(SIG_I), .OEN(~SIG_OE), .DS(tiehi), .PE(tiehi), .PAD(PADNAME), .C(SIG_C), .IE(~SIG_OE) )

  `PADIN    (top_0, clk_core);
  `PADIN    (top_1, rst_n);
  `PADIN    (top_2, scan_en);
  `PADIN    (top_3, scan_mode);
  `PADIN    (top_4, clk_pix);
  `PADIN    (top_5, tdi);
  `PADOUT   (top_6, tdo);
  `PADOUT   (top_7, irq);
  `PADUNUSED(top_8);
  `PADUNUSED(top_9);
  `PADUNUSED(top_10);
  `PADUNUSED(top_11);

  `PADIN    (left_0, spi_sck);
  `PADIN    (left_1, spi_cs_n);
  `PADIN    (left_2, spi_mosi);
  `PADIN    (left_3, pad_data);
  `PADUNUSED(left_4);
  `PADUNUSED(left_5);
  // RGB444 low bits: {R1, R0, G1, G0, B1, B0}
  `PADOUT   (left_6,  rgb[9]);
  `PADOUT   (left_7,  rgb[8]);
  `PADOUT   (left_8,  rgb[5]);
  `PADOUT   (left_9,  rgb[4]);
  `PADOUT   (left_10, rgb[1]);
  `PADOUT   (left_11, rgb[0]);

  `PADOUT   (bottom_0, spi_miso);
  `PADOUT   (bottom_1, pad_latch);
  `PADOUT   (bottom_2, pad_clk);
  `PADOUT   (bottom_3, hs_n);
  `PADOUT   (bottom_4, vs_n);
  // RGB444 high bits (same pinout as RGB222 chip.sv): {R3, R2, G3, G2, B3, B2}
  `PADOUT   (bottom_5,  rgb[11]);
  `PADOUT   (bottom_6,  rgb[10]);
  `PADOUT   (bottom_7,  rgb[7]);
  `PADOUT   (bottom_8,  rgb[6]);
  `PADOUT   (bottom_9,  rgb[3]);
  `PADOUT   (bottom_10, rgb[2]);

  `PADOUT      (right_0, qspi_sck);
  `PADOUT      (right_1, qspi_cs_n[0]);
  `PADINOUT_PU (right_2, sd_o[0], sd_oe[0], sd_i[0]);
  `PADINOUT_PU (right_3, sd_o[1], sd_oe[1], sd_i[1]);
  `PADINOUT_PU (right_4, sd_o[2], sd_oe[2], sd_i[2]);
  `PADINOUT_PU (right_5, sd_o[3], sd_oe[3], sd_i[3]);
  `PADOUT      (right_6, qspi_cs_n[1]);
  `PADOUT      (right_7, qspi_cs_n[2]);
  `PADUNUSED   (right_8);
  `PADUNUSED   (right_9);
  `PADUNUSED   (right_10);
  `PADUNUSED   (right_11);

  PVDD1CDG IO_VDD_top(.VDD(VDD));
  PVSS1CDG IO_VSS_top(.VSS(VSS));
  PVDD1CDG IO_VDD_left(.VDD(VDD));
  PVSS1CDG IO_VSS_left(.VSS(VSS));
  PVDD1CDG IO_VDD_right(.VDD(VDD));
  PVSS1CDG IO_VSS_right(.VSS(VSS));
  PVDD1CDG IO_VDD_bottom(.VDD(VDD));
  PVSS1CDG IO_VSS_bottom(.VSS(VSS));
  PVDD2CDG IO_VDDIO_top(.VDDPST(VDDPST));
  PVSS2CDG IO_VSSIO_top(.VSSPST(VSSPST));
  PVDD2CDG IO_VDDIO_left(.VDDPST(VDDPST));
  PVSS2CDG IO_VSSIO_left(.VSSPST(VSSPST));
  PVDD2CDG IO_VDDIO_right(.VDDPST(VDDPST));
  PVSS2CDG IO_VSSIO_right(.VSSPST(VSSPST));
  PVDD2CDG IO_VDDIO_bottom(.VDDPST(VDDPST));
  PVSS2CDG IO_VSSIO_bottom(.VSSPST(VSSPST));
  PVDD2POC IO_POC(.VDDPST(VDDPST));

  cemid_label cemid_label_inst();

`undef PADIN
`undef PADUNUSED
`undef PADOUT
`undef PADINOUT_PU
endmodule
`default_nettype wire
