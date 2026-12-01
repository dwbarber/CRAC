// uart_rx.sv: 8N1 UART receiver with 2-flop RX sync and mid-bit sampling (DIV = clk / baud).
`default_nettype none
module uart_rx #(parameter int DIV = 50) (
  input  wire logic       clk,
  input  wire logic       rst_n,
  input  wire logic       rx,
  output logic            valid,
  output logic [7:0]      data
);
  logic rx_s;
  sync2 #(.W(1), .RESET(1'b1)) u_s (.clk, .rst_n, .d(rx), .q(rx_s));
  logic [15:0] cnt;
  logic [3:0]  bitn;
  logic        busy;
  logic [7:0]  sr;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin cnt <= '0; bitn <= '0; busy <= 1'b0; sr <= '0; valid <= 1'b0; data <= '0; end
    else begin
      valid <= 1'b0;
      if (!busy) begin
        if (!rx_s) begin busy <= 1'b1; cnt <= 16'(DIV / 2); bitn <= '0; end
      end else if (cnt != 0) cnt <= cnt - 1'b1;
      else begin
        cnt <= 16'(DIV - 1);
        bitn <= bitn + 1'b1;
        if (bitn == 4'd0) begin if (rx_s) busy <= 1'b0; end          // false start
        else if (bitn <= 4'd8) sr <= {rx_s, sr[7:1]};
        else begin busy <= 1'b0; if (rx_s) begin valid <= 1'b1; data <= sr; end end
      end
    end
endmodule
`default_nettype wire
