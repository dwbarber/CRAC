// uart_tx.sv: 8N1 transmitter, DIV = clk / baud (FPGA-only).
// Every bit, including the stop bit, lasts DIV clocks; ready rises only after the stop bit.
`default_nettype none
module uart_tx #(parameter int DIV = 50) (
  input  wire logic       clk,
  input  wire logic       rst_n,
  input  wire logic       valid,
  input  wire logic [7:0] data,
  output logic            ready,
  output logic            tx
);
  logic [15:0] cnt;
  logic [3:0]  bitn;          // bits still to send (10 = start + 8 data + stop)
  logic [9:0]  sr;
  assign ready = (bitn == 4'd0) && (cnt == 16'd0);
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin cnt <= '0; bitn <= '0; sr <= '1; tx <= 1'b1; end
    else if (cnt != 16'd0) cnt <= cnt - 1'b1;
    else if (bitn != 4'd0) begin
      tx <= sr[0]; sr <= {1'b1, sr[9:1]}; bitn <= bitn - 1'b1; cnt <= 16'(DIV - 1);
    end else if (valid) begin
      sr <= {1'b1, data, 1'b0}; bitn <= 4'd10;
    end
endmodule
`default_nettype wire
