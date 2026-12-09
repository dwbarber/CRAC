// sw_flip.sv: one pulse per debounced slide-switch flip, either direction (~10 ms at 50 MHz).
// The position at reset is taken silently, so a switch left up at power-up does not fire.
`default_nettype none
module sw_flip #(parameter int CYC = 500_000) (
  input  wire logic clk, input wire logic rst_n, input wire logic sw, output logic pulse);
  logic s, st, init;
  logic [19:0] cnt;
  sync2 #(.W(1)) u_s (.clk, .rst_n, .d(sw), .q(s));
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin st <= 1'b0; init <= 1'b0; cnt <= '0; pulse <= 1'b0; end
    else begin
      pulse <= 1'b0;
      if (!init) begin                              // let sync2 fill, then take the position
        cnt <= cnt + 1'b1;
        if (cnt == 20'd7) begin st <= s; init <= 1'b1; cnt <= '0; end
      end
      else if (s == st) cnt <= '0;
      else if (cnt == 20'(CYC)) begin st <= s; cnt <= '0; pulse <= 1'b1; end
      else cnt <= cnt + 1'b1;
    end
endmodule
`default_nettype wire
