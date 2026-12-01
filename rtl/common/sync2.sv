// sync2.sv: W-bit 2-flop CDC synchronizer for single-bit, quasi-static, or Gray-coded signals.
`default_nettype none

module sync2 #(
  parameter int          W     = 1,
  parameter logic [W-1:0] RESET = '0
) (
  input  wire logic         clk,
  input  wire logic         rst_n,   // async assert, sync deassert done outside
  input  wire logic [W-1:0] d,       // from another clock domain
  output logic      [W-1:0] q
);
  (* ASYNC_REG = "TRUE" *) logic [W-1:0] meta;
  (* ASYNC_REG = "TRUE" *) logic [W-1:0] sync;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      meta <= RESET;
      sync <= RESET;
    end else begin
      meta <= d;
      sync <= meta;
    end
  end

  assign q = sync;
endmodule

`default_nettype wire
