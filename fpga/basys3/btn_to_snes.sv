// btn_to_snes.sv: FPGA-only bridge mapping Basys 3 buttons/switches onto crac_top's SNES pad
// serial interface (pad_latch, pad_clk, pad_data), so snes_pad.sv sees a live gamepad with
// zero changes to chip RTL.
//   sw_mod = 0: btnU/D/L/R -> D-pad Up/Down/Left/Right (rotate X/Y)
//   sw_mod = 1: btnU/D -> A/B (zoom in/out), btnL/R -> L/R (move light)
//   sw_spin:    Select (toggles auto-spin on rising edge)
//   sw_rst_pose: Start (resets pose to default)
// SNES order in raw[15:0]: {4'b1111, ~btn[11:0]} where btn[11:0] = {R,L,X,A,Right,Left,Down,Up,Start,Select,Y,B}.
`default_nettype none
module btn_to_snes (
  input  wire logic clk,
  input  wire logic rst_n,
  input  wire logic btnU, btnD, btnL, btnR,
  input  wire logic sw_mod,
  input  wire logic sw_spin,
  input  wire logic sw_rst_pose,
  input  wire logic pad_latch,
  input  wire logic pad_clk,
  output logic      pad_data
);
  logic [6:0] ctl_s;
  sync2 #(.W(7)) u_sync (
    .clk, .rst_n,
    .d({sw_rst_pose, sw_spin, sw_mod, btnR, btnL, btnD, btnU}),
    .q(ctl_s)
  );
  logic b_u, b_d, b_l, b_r, s_mod, s_spin, s_rst;
  assign {s_rst, s_spin, s_mod, b_r, b_l, b_d, b_u} = ctl_s;

  logic [11:0] btn;
  assign btn[0]  = s_mod  && b_d;     // B: zoom out
  assign btn[1]  = 1'b0;              // Y
  assign btn[2]  = s_spin;            // Select: toggle spin
  assign btn[3]  = s_rst;             // Start: reset pose
  assign btn[4]  = !s_mod && b_u;     // Up: rot X-
  assign btn[5]  = !s_mod && b_d;     // Down: rot X+
  assign btn[6]  = !s_mod && b_l;     // Left: rot Y-
  assign btn[7]  = !s_mod && b_r;     // Right: rot Y+
  assign btn[8]  = s_mod  && b_u;     // A: zoom in
  assign btn[9]  = 1'b0;              // X
  assign btn[10] = s_mod  && b_l;     // L: light-
  assign btn[11] = s_mod  && b_r;     // R: light+

  logic [15:0] sh;
  logic        clk_q;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      sh    <= 16'hFFFF;
      clk_q <= 1'b1;
    end else begin
      clk_q <= pad_clk;
      if (pad_latch)            sh <= {4'b1111, ~btn};
      else if (pad_clk && !clk_q) sh <= {1'b1, sh[15:1]};
    end

  assign pad_data = sh[0];
endmodule
`default_nettype wire
