// seg7_fps.sv: always-on frame-rate readout for the Basys 3 4-digit 7-segment display.
// Counts frame_pulse (one clk-wide pulse per rendered frame) in a BCD counter over a 1 s window,
// latches the count at the end of each window, and shows it right-aligned in decimal (0..999,
// saturating) with leading zeros blanked. Display is common-anode: seg/an/dp are active low.
`default_nettype none
module seg7_fps #(
  parameter int CLK_HZ       = 50_000_000,  // clk frequency = length of the 1 s window in cycles
  parameter int REFRESH_BITS = 16           // digit switches every 2^REFRESH_BITS clks (763 Hz at 50 MHz)
) (
  input  wire logic       clk,
  input  wire logic       rst_n,
  input  wire logic       frame_pulse,
  output logic      [6:0] seg,               // {g,f,e,d,c,b,a}, active low
  output logic            dp,                // active low (kept off)
  output logic      [3:0] an                 // digit enables, active low; an[0] = rightmost
);
  localparam int TW = $clog2(CLK_HZ);
  localparam logic [TW-1:0] TLAST = TW'(CLK_HZ - 1);

  // ---------------- 1 s window, BCD frame counter
  logic [TW-1:0] tick;
  logic [11:0]   cnt, shown;                 // {hundreds, tens, ones}

  function automatic logic [11:0] bcd_inc(input logic [11:0] v);
    if (v == 12'h999)          return v;                                   // saturate
    if (v[3:0] != 4'd9)        return {v[11:4], v[3:0] + 4'd1};
    if (v[7:4] != 4'd9)        return {v[11:8], v[7:4] + 4'd1, 4'd0};
    return {v[11:8] + 4'd1, 8'h00};
  endfunction

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      tick <= '0; cnt <= '0; shown <= '0;
    end else if (tick == TLAST) begin
      tick  <= '0;
      shown <= cnt;
      cnt   <= frame_pulse ? 12'h001 : 12'h000;
    end else begin
      tick <= tick + 1'b1;
      if (frame_pulse) cnt <= bcd_inc(cnt);
    end

  // ---------------- multiplexed scan (registered outputs, no glitches)
  logic [REFRESH_BITS+1:0] rf;
  logic [1:0]              dig;
  logic [3:0]              nib;
  logic                    blank;
  assign dig = rf[REFRESH_BITS+1:REFRESH_BITS];

  always_comb begin
    case (dig)
      2'd0:    begin nib = shown[3:0];  blank = 1'b0; end
      2'd1:    begin nib = shown[7:4];  blank = (shown[11:4] == 8'h00); end
      2'd2:    begin nib = shown[11:8]; blank = (shown[11:8] == 4'h0); end
      default: begin nib = 4'h0;        blank = 1'b1; end
    endcase
  end

  function automatic logic [6:0] seg_of(input logic [3:0] d);
    case (d)
      4'd0: return 7'b100_0000;  4'd1: return 7'b111_1001;
      4'd2: return 7'b010_0100;  4'd3: return 7'b011_0000;
      4'd4: return 7'b001_1001;  4'd5: return 7'b001_0010;
      4'd6: return 7'b000_0010;  4'd7: return 7'b111_1000;
      4'd8: return 7'b000_0000;  4'd9: return 7'b001_0000;
      default: return 7'b111_1111;
    endcase
  endfunction

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      rf <= '0; seg <= 7'h7F; an <= 4'hF; dp <= 1'b1;
    end else begin
      rf  <= rf + 1'b1;
      seg <= seg_of(nib);
      an  <= blank ? 4'hF : ~(4'b0001 << dig);
      dp  <= 1'b1;
    end
endmodule
`default_nettype wire
