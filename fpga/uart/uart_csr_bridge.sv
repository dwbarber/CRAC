// uart_csr_bridge.sv: host <-> CSR bus (FPGA-only master of crac_core's OBI-subset port).
// Protocol (binary, little-endian):
//   'W' a0 a1 d0 d1 d2 d3   write  -> replies 'K'
//   'R' a0 a1               read   -> replies d0 d1 d2 d3
// Unknown command bytes are ignored, so a host can resync by sending a few zeros.
// tools/crac_uart.py speaks this.
`default_nettype none
module uart_csr_bridge (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        rx_valid,
  input  wire logic [7:0]  rx_data,
  output logic             tx_valid,
  output logic [7:0]       tx_data,
  input  wire logic        tx_ready,
  output logic             active,          // a host has talked to us
  output logic             req,
  input  wire logic        gnt,
  output logic             we,
  output logic [11:0]      addr,
  output logic [31:0]      wdata,
  input  wire logic        rvalid,
  input  wire logic [31:0] rdata
);
  logic [2:0]  n;          // payload bytes received
  logic        cmd_w, in_cmd, waiting, sending;
  logic [31:0] rsp;
  logic [2:0]  nsend;      // bytes left to send
  logic [11:0] a;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      n <= '0; cmd_w <= 1'b0; in_cmd <= 1'b0; waiting <= 1'b0; sending <= 1'b0; rsp <= '0; nsend <= '0;
      a <= '0; req <= 1'b0; we <= 1'b0; addr <= '0; wdata <= '0; tx_valid <= 1'b0; tx_data <= '0; active <= 1'b0;
    end else begin
      if (tx_valid && tx_ready) tx_valid <= 1'b0;
      if (rx_valid && !in_cmd && !waiting && !sending) begin
        if (rx_data == "W" || rx_data == "R") begin
          in_cmd <= 1'b1; cmd_w <= (rx_data == "W"); n <= '0; active <= 1'b1;
        end
      end else if (rx_valid && in_cmd) begin
        n <= n + 1'b1;
        case (n)
          3'd0: a[7:0] <= rx_data;
          3'd1: a[11:8] <= rx_data[3:0];
          3'd2: wdata[7:0] <= rx_data;
          3'd3: wdata[15:8] <= rx_data;
          3'd4: wdata[23:16] <= rx_data;
          default: wdata[31:24] <= rx_data;
        endcase
        if ((!cmd_w && n == 3'd1) || (cmd_w && n == 3'd5)) begin
          in_cmd <= 1'b0; waiting <= 1'b1; req <= 1'b1; we <= cmd_w;
          addr <= (n == 3'd1) ? {rx_data[3:0], a[7:0]} : a[11:0];
        end
      end
      if (req && gnt) req <= 1'b0;
      if (waiting && !req && rvalid) begin
        waiting <= 1'b0; sending <= 1'b1;
        if (we) begin rsp <= {24'd0, "K"}; nsend <= 3'd1; end
        else    begin rsp <= rdata;        nsend <= 3'd4; end
      end
      if (sending && !tx_valid) begin
        if (nsend == 3'd0) sending <= 1'b0;
        else begin tx_valid <= 1'b1; tx_data <= rsp[7:0]; rsp <= {8'd0, rsp[31:8]}; nsend <= nsend - 1'b1; end
      end
    end
endmodule
`default_nettype wire
