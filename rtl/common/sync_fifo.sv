// sync_fifo.sv: single-clock FWFT FIFO with occupancy counter.
`default_nettype none
module sync_fifo #(
  parameter int W = 32,
  parameter int DEPTH = 8,
  localparam int AW = $clog2(DEPTH)
) (
  input  wire logic         clk,
  input  wire logic         rst_n,
  input  wire logic         wr_en,
  input  wire logic [W-1:0] wdata,
  output logic              full,
  input  wire logic         rd_en,
  output logic [W-1:0]      rdata,     // FWFT
  output logic              empty,
  output logic [AW:0]       count
);
  logic [W-1:0] mem [0:DEPTH-1];
  logic [AW-1:0] wp, rp;
  assign full  = (count == (AW + 1)'(DEPTH));
  assign empty = (count == '0);
  assign rdata = mem[rp];
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin wp <= '0; rp <= '0; count <= '0; end
    else begin
      if (wr_en && !full) begin mem[wp] <= wdata; wp <= wp + 1'b1; end
      if (rd_en && !empty) rp <= rp + 1'b1;
      count <= count + {{AW{1'b0}}, wr_en && !full} - {{AW{1'b0}}, rd_en && !empty};
    end
endmodule
`default_nettype wire
