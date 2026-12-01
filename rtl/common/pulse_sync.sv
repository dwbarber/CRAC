// pulse_sync.sv: single-cycle pulse from src domain -> single-cycle pulse in dst domain.
// Toggle + 2-flop sync + edge detect. Pulses must be >= 3 dst clocks apart.
`default_nettype none
module pulse_sync (
  input  wire logic src_clk,
  input  wire logic src_rst_n,
  input  wire logic src_pulse,
  input  wire logic dst_clk,
  input  wire logic dst_rst_n,
  output logic      dst_pulse
);
  logic tog, tog_s, tog_d;
  always_ff @(posedge src_clk or negedge src_rst_n)
    if (!src_rst_n) tog <= 1'b0;
    else if (src_pulse) tog <= ~tog;
  sync2 #(.W(1)) u_sync (.clk(dst_clk), .rst_n(dst_rst_n), .d(tog), .q(tog_s));
  always_ff @(posedge dst_clk or negedge dst_rst_n)
    if (!dst_rst_n) tog_d <= 1'b0;
    else tog_d <= tog_s;
  assign dst_pulse = tog_s ^ tog_d;
endmodule
`default_nettype wire
