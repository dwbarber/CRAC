// snes_pad.sv: serial SNES gamepad poller (latch, 16-bit shift clock, active-low data).
// Samples 12 active-low buttons and checks signature bits [15:12] == 4'hF for pad presence.
`default_nettype none
module snes_pad #(
  parameter int HALF = 150,           // 3 us half-period @ 50 MHz
  parameter int POLL = 50_000         // 1 ms poll interval @ 50 MHz
) (
  input  wire logic        clk,
  input  wire logic        rst_n,
  output logic             pad_latch,
  output logic             pad_clk,
  input  wire logic        pad_data,
  output logic [11:0]      btn,
  output logic             present
);
  logic data_s;
  sync2 u_sync (.clk, .rst_n, .d(pad_data), .q(data_s));

  localparam int CW = $clog2(POLL + 1);
  logic [CW-1:0] cnt;
  logic [5:0]    ph;
  logic [15:0]   raw;
  logic          active;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      cnt <= '0; ph <= '0; raw <= '0; active <= 1'b0; pad_latch <= 1'b0; pad_clk <= 1'b1;
      btn <= '0; present <= 1'b0;
    end else if (!active) begin
      cnt <= cnt + 1'b1;
      if (cnt == CW'(POLL - 1)) begin cnt <= '0; active <= 1'b1; ph <= '0; pad_latch <= 1'b1; end
    end else begin
      cnt <= cnt + 1'b1;
      if (cnt == CW'(HALF - 1)) begin
        cnt <= '0;
        ph  <= ph + 1'b1;
        if (ph == 6'd1) pad_latch <= 1'b0;
        // Shift data bit on bit 0 after latch and at the end of each clock-high phase
        if (ph == 6'd2 || (ph >= 6'd4 && !ph[0])) raw <= {data_s, raw[15:1]};
        if (ph >= 6'd2) pad_clk <= ph[0];
        if (ph == 6'd32) begin
          active <= 1'b0; pad_clk <= 1'b1;
          btn <= ~raw[12:1] & {12{&{data_s, raw[15:13]}}};
          present <= &{data_s, raw[15:13]};
        end
      end
    end
  logic unused;
  assign unused = raw[0];
endmodule
`default_nettype wire
