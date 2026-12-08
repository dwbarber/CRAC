// rst_sync.sv: 2-flop reset synchronizer (async assert, sync deassert).
`default_nettype none
module rst_sync (
  input  wire logic clk,
  input  wire logic arst_n,
  output logic      rst_n
);
  // s[1] drives asynchronous resets while s[0] shifts into it: that mix is the point of this cell
  /* verilator lint_off SYNCASYNCNET */
  (* ASYNC_REG = "TRUE" *) logic [1:0] s;
  /* verilator lint_on SYNCASYNCNET */
  always_ff @(posedge clk or negedge arst_n)
    if (!arst_n) s <= 2'b00;
    else         s <= {s[0], 1'b1};
  assign rst_n = s[1];
endmodule
`default_nettype wire
