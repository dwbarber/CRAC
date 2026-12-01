// palette.sv: 16-entry dual-read palette (6-bit RGB222 or 12-bit RGB444 via PAL_RGB_BITS).
// Written in clk_core (PALETTE0 clears pal_lo; PALETTE_LO0 sets RGB444 low bits), read combinationally in clk_pix.
`default_nettype none
module palette #(
  parameter int PAL_RGB_BITS = 6
) (
  input  wire logic                    clk_core,
  input  wire logic                    rst_core_n,
  input  wire logic                    wr_en,
  input  wire logic [3:0]              wr_idx,
  input  wire logic [5:0]              wr_data,
  input  wire logic                    lo_wr_en,
  input  wire logic [3:0]              lo_wr_idx,
  input  wire logic [5:0]              lo_wr_data,
  input  wire logic [3:0]              rd_idx,
  output logic [PAL_RGB_BITS-1:0]      rd_data,
  input  wire logic [3:0]              rd_idx2,
  output logic [PAL_RGB_BITS-1:0]      rd_data2
);
  logic [95:0] pal;
  always_ff @(posedge clk_core or negedge rst_core_n)
    if (!rst_core_n) pal <= crac_pkg::PALETTE_DEFAULT;
    else if (wr_en)  pal[wr_idx * 6 +: 6] <= wr_data;

  // RGB444 mode packs hi={R3:2,G3:2,B3:2} and lo={R1:0,G1:0,B1:0}; RGB222 ignores lo
  generate if (PAL_RGB_BITS == 12) begin : g_pal12
    logic [95:0] pal_lo;
    always_ff @(posedge clk_core or negedge rst_core_n)
      if (!rst_core_n) begin
        pal_lo <= 96'd0;
      end else begin
        if (wr_en)    pal_lo[wr_idx * 6 +: 6]    <= 6'd0;
        if (lo_wr_en) pal_lo[lo_wr_idx * 6 +: 6] <= lo_wr_data;
      end
    logic [5:0] hi, lo, hi2, lo2;
    assign hi  = pal[rd_idx * 6 +: 6];
    assign lo  = pal_lo[rd_idx * 6 +: 6];
    assign rd_data  = {hi[5:4], lo[5:4], hi[3:2], lo[3:2], hi[1:0], lo[1:0]};
    assign hi2 = pal[rd_idx2 * 6 +: 6];
    assign lo2 = pal_lo[rd_idx2 * 6 +: 6];
    assign rd_data2 = {hi2[5:4], lo2[5:4], hi2[3:2], lo2[3:2], hi2[1:0], lo2[1:0]};
  end else begin : g_pal6
    assign rd_data  = pal[rd_idx * 6 +: 6];
    assign rd_data2 = pal[rd_idx2 * 6 +: 6];
    logic unused_lo;
    assign unused_lo = ^{lo_wr_en, lo_wr_idx, lo_wr_data};
  end endgenerate
endmodule
`default_nettype wire
