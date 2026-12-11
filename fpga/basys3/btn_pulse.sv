// btn_pulse.sv: debounce a push button (~10 ms at 50 MHz) and emit one pulse per press.
`default_nettype none
module btn_pulse #(parameter int CYC = 500_000) (
  input  wire logic clk, input wire logic rst_n, input wire logic btn, output logic pulse);
  logic s, st;
  logic [19:0] cnt;
  sync2 #(.W(1)) u_s (.clk, .rst_n, .d(btn), .q(s));
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin st <= 1'b0; cnt <= '0; pulse <= 1'b0; end
    else begin
      pulse <= 1'b0;
      if (s == st) cnt <= '0;
      else if (cnt == 20'(CYC)) begin st <= s; cnt <= '0; pulse <= s; end
      else cnt <= cnt + 1'b1;
    end
endmodule
`default_nettype wire
