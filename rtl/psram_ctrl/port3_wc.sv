// port3_wc.sv: host port (P3) posted writer with 16 B write-combine buffer and 4 B synchronous read path.
// Flushes buffered writes when full (16 B), on non-contiguous write address, on explicit flush, or before any read.
`default_nettype none
module port3_wc (
  input  wire logic        clk,
  input  wire logic        rst_n,
  // CSR side
  input  wire logic        wr,              // PORT3_WDATA write (held until wr_ack)
  input  wire logic [24:0] wr_addr,
  input  wire logic [31:0] wr_data,
  output logic             wr_ack,
  input  wire logic        flush,           // pulse
  input  wire logic        rd,              // PORT3_RDATA read (held until rd_ack)
  input  wire logic [24:0] rd_addr,
  output logic             rd_ack,
  output logic [31:0]      rd_data,
  output logic             busy,
  // mem-port master (P3)
  output logic             req_valid,
  input  wire logic        req_ready,
  output logic             req_we,
  output logic [24:0]      req_addr,
  output logic [7:0]       req_len,
  output logic [7:0]       wdata,
  input  wire logic        wready,
  input  wire logic [7:0]  rdata,
  input  wire logic        rvalid,
  input  wire logic        done
);
  logic [127:0] buf_q;
  logic [24:0]  base;
  logic [4:0]   count;          // bytes buffered, 0..16
  logic         flushing, reading, waiting;
  logic [3:0]   idx;
  logic [1:0]   ridx;

  logic contiguous;
  assign contiguous = (count == 5'd0) || (wr_addr == base + 25'(count));
  assign busy       = flushing || reading || (count != 5'd0);
  assign wdata      = buf_q[idx*8 +: 8];

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      buf_q <= '0; base <= '0; count <= '0; flushing <= 1'b0; reading <= 1'b0; waiting <= 1'b0;
      idx <= '0; ridx <= '0; req_valid <= 1'b0; req_we <= 1'b0; req_addr <= '0; req_len <= '0;
      wr_ack <= 1'b0; rd_ack <= 1'b0; rd_data <= '0;
    end else begin
      wr_ack <= 1'b0; rd_ack <= 1'b0;
      if (req_valid && req_ready) begin req_valid <= 1'b0; waiting <= 1'b1; end
      if (wready) idx <= idx + 1'b1;
      if (rvalid && reading) begin rd_data[ridx*8 +: 8] <= rdata; ridx <= ridx + 1'b1; end
      if (waiting && done) begin
        waiting <= 1'b0;
        if (flushing) begin flushing <= 1'b0; count <= '0; end
        if (reading)  begin reading <= 1'b0; rd_ack <= 1'b1; end
      end

      if (!flushing && !reading && !waiting && !req_valid && !wr_ack && !rd_ack) begin
        if (count != 5'd0 && (flush || count == 5'd16 || (wr && !contiguous) || rd)) begin
          flushing <= 1'b1; req_valid <= 1'b1; req_we <= 1'b1; req_addr <= base;
          req_len <= {3'd0, count - 5'd1}; idx <= '0;
        end else if (wr) begin
          if (count == 5'd0) base <= wr_addr;
          buf_q[count[3:0]*8 +: 32] <= wr_data;          // count is 0/4/8/12 here
          count  <= count + 5'd4;
          wr_ack <= 1'b1;
        end else if (rd && count == 5'd0) begin
          reading <= 1'b1; req_valid <= 1'b1; req_we <= 1'b0; req_addr <= rd_addr;
          req_len <= 8'd3; ridx <= '0;
        end
      end
    end
endmodule
`default_nettype wire
