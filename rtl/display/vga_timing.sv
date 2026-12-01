// vga_timing.sv: 640x480@60 (800x525 total) pixel-domain timing generator producing active, hs_n, vs_n.
`default_nettype none
module vga_timing #(
  parameter int H_ACTIVE = 640, H_FP = 16, H_SYNC = 96, H_BP = 48,
  parameter int V_ACTIVE = 480, V_FP = 10, V_SYNC = 2,  V_BP = 33
) (
  input  wire logic       clk,
  input  wire logic       rst_n,
  output logic [9:0]      hc,
  output logic [9:0]      vc,
  output logic            active,
  output logic            hs_n,
  output logic            vs_n
);
  localparam int H_TOTAL = H_ACTIVE + H_FP + H_SYNC + H_BP;
  localparam int V_TOTAL = V_ACTIVE + V_FP + V_SYNC + V_BP;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      hc <= '0; vc <= '0;
    end else if (hc == 10'(H_TOTAL - 1)) begin
      hc <= '0;
      vc <= (vc == 10'(V_TOTAL - 1)) ? '0 : vc + 1'b1;
    end else begin
      hc <= hc + 1'b1;
    end

  assign active = (hc < 10'(H_ACTIVE)) && (vc < 10'(V_ACTIVE));
  assign hs_n   = !((hc >= 10'(H_ACTIVE + H_FP)) && (hc < 10'(H_ACTIVE + H_FP + H_SYNC)));
  assign vs_n   = !((vc >= 10'(V_ACTIVE + V_FP)) && (vc < 10'(V_ACTIVE + V_FP + V_SYNC)));
endmodule
`default_nettype wire
