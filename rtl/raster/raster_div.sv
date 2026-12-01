// raster_div.sv: serial signed divider for raster plane setup (1 quotient bit per clock).
//   q = sat32(trunc(num / den)), num signed (NW bits), den > 0 (DW bits)
// Matches cracmodel.raster.tdiv + sat32 exactly. Restoring division on |num|, sign applied
// at the end, quotient saturated to [-2^31, 2^31-1].
`default_nettype none
module raster_div #(
  parameter int NW = 52,
  parameter int DW = 36
) (
  input  wire logic                 clk,
  input  wire logic                 rst_n,
  input  wire logic                 start,
  input  wire logic signed [NW-1:0] num,
  input  wire logic        [DW-1:0] den,      // > 0
  output logic                      busy,
  output logic signed [31:0]        q
);
  logic [NW-1:0] mag, quo;
  logic [DW-1:0] rem;                       // partial remainder, always < den
  logic [6:0]    n;
  logic          neg;
  logic [DW:0]   shifted, trial;
  assign shifted = {rem, mag[NW-1]};
  assign trial   = shifted - {1'b0, den};

  // |quotient| >= 2^31 saturates (to 2^31-1 positive, -2^31 negative)
  logic ovf;
  assign ovf = |quo[NW-1:31];

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      mag <= '0; quo <= '0; rem <= '0; n <= '0; neg <= 1'b0; busy <= 1'b0; q <= '0;
    end else if (start) begin
      neg  <= num[NW-1];
      mag  <= num[NW-1] ? (~num + 1'b1) : num;
      quo  <= '0; rem <= '0; n <= 7'(NW); busy <= 1'b1;
    end else if (busy) begin
      if (n != 7'd0) begin
        if (!trial[DW]) begin rem <= trial[DW-1:0];   quo <= {quo[NW-2:0], 1'b1}; end
        else            begin rem <= shifted[DW-1:0]; quo <= {quo[NW-2:0], 1'b0}; end
        mag <= {mag[NW-2:0], 1'b0};
        n   <= n - 1'b1;
      end else begin
        busy <= 1'b0;
        if (neg) q <= ovf ? 32'sh8000_0000 : -$signed({1'b0, quo[30:0]});
        else     q <= ovf ? 32'sh7FFF_FFFF :  $signed({1'b0, quo[30:0]});
      end
    end
endmodule
`default_nettype wire
