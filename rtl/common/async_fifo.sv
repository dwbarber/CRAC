// async_fifo.sv: dual-clock FWFT FIFO with Gray-coded pointers across wclk/rclk domains.
// DEPTH must be a power of 2; wr_level gives a conservative write-side occupancy count.
`default_nettype none
module async_fifo #(
  parameter int W     = 8,
  parameter int DEPTH = 64,
  localparam int AW   = $clog2(DEPTH)
) (
  input  wire logic         wclk,
  input  wire logic         wrst_n,
  input  wire logic         wr_en,
  input  wire logic [W-1:0] wdata,
  output logic              full,
  output logic [AW:0]       wr_level,

  input  wire logic         rclk,
  input  wire logic         rrst_n,
  input  wire logic         rd_en,
  output logic [W-1:0]      rdata,
  output logic              empty
);
  logic [W-1:0] mem [0:DEPTH-1];
  logic [AW:0] wbin, wgray, rbin, rgray, wgray_r, rgray_w, rbin_w;

  function automatic logic [AW:0] bin2gray(input logic [AW:0] b);
    bin2gray = b ^ (b >> 1);
  endfunction
  function automatic logic [AW:0] gray2bin(input logic [AW:0] g);
    integer i;
    gray2bin[AW] = g[AW];
    for (i = AW - 1; i >= 0; i = i - 1) gray2bin[i] = gray2bin[i + 1] ^ g[i];
  endfunction

  // Write domain: binary + Gray pointer increment and synced read pointer for occupancy.
  always_ff @(posedge wclk or negedge wrst_n)
    if (!wrst_n) begin
      wbin <= '0; wgray <= '0;
    end else if (wr_en && !full) begin
      wbin  <= wbin + 1'b1;
      wgray <= bin2gray(wbin + 1'b1);
    end
  always_ff @(posedge wclk)
    if (wr_en && !full) mem[wbin[AW-1:0]] <= wdata;

  sync2 #(.W(AW + 1)) u_r2w (.clk(wclk), .rst_n(wrst_n), .d(rgray), .q(rgray_w));
  assign rbin_w   = gray2bin(rgray_w);
  assign wr_level = wbin - rbin_w;
  assign full     = (wr_level == (AW + 1)'(DEPTH));

  // Read domain: FWFT read output and synced write pointer for empty detection.
  always_ff @(posedge rclk or negedge rrst_n)
    if (!rrst_n) begin
      rbin <= '0; rgray <= '0;
    end else if (rd_en && !empty) begin
      rbin  <= rbin + 1'b1;
      rgray <= bin2gray(rbin + 1'b1);
    end

  sync2 #(.W(AW + 1)) u_w2r (.clk(rclk), .rst_n(rrst_n), .d(wgray), .q(wgray_r));
  assign empty = (rgray == wgray_r);
  assign rdata = mem[rbin[AW-1:0]];

`ifndef SYNTHESIS
  /* verilator lint_off SYNCASYNCNET */
  always @(posedge wclk)
    if (wrst_n && wr_en && full) $fatal(1, "async_fifo: write while full (overflow)");
  always @(posedge rclk)
    if (rrst_n && rd_en && empty) $fatal(1, "async_fifo: read while empty");
  /* verilator lint_on SYNCASYNCNET */
`endif
endmodule
`default_nettype wire
