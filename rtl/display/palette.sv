// palette.sv: 16 x 6-bit RGB222 LUT, written in clk_core and combinationally read in clk_pix.
`default_nettype none
module palette
(
  input  wire logic       clk_core,
  input  wire logic       rst_core_n,
  input  wire logic       wr_en,
  input  wire logic [3:0] wr_idx,
  input  wire logic [5:0] wr_data,
  input  wire logic [3:0] rd_idx,       // pixel domain, combinational read
  output logic      [5:0] rd_data
);
  logic [95:0] pal;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) pal <= crac_pkg::PALETTE_DEFAULT;
    else if (wr_en)  pal[wr_idx * 6 +: 6] <= wr_data;
  assign rd_data = pal[rd_idx * 6 +: 6];
endmodule
`default_nettype wire
