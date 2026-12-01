// rst_sync.sv: reset synchronizer, asynchronous assert, synchronous deassert.
`default_nettype none
module rst_sync (
  input  wire logic clk,
  input  wire logic arst_n,    // asynchronous, any domain
  output logic      rst_n      // safe to use in clk's domain
);
  (* ASYNC_REG = "TRUE" *) logic [1:0] s;
  always_ff @(posedge clk or negedge arst_n)
    if (!arst_n) s <= 2'b00;
    else         s <= {s[0], 1'b1};
  assign rst_n = s[1];
endmodule
`default_nettype wire
