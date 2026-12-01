// mem_fake.sv: fast behavioural mem-port slave for raster/feeder unit tests (no timing model).
// Covers unified addresses [BASE, BASE + SIZE). Reads return one byte every BYTE_CYC clocks
// after LAT; writes take one byte every BYTE_CYC clocks (wready pulses). Optional
// pseudo-random extra latency (JITTER) shakes out handshake assumptions.
`timescale 1ns/1ps
module mem_fake #(
  parameter integer SIZE = 1 << 18,
  parameter [24:0]  BASE = 25'h100_0000,
  parameter integer LAT = 6,
  parameter integer BYTE_CYC = 2,
  parameter integer JITTER = 0
) (
  input  wire        clk,
  input  wire        rst_n,
  input  wire        req_valid,
  output wire        req_ready,
  input  wire        req_we,
  input  wire [24:0] req_addr,
  input  wire [7:0]  req_len,
  input  wire [7:0]  wdata,
  output reg         wready,
  output reg  [7:0]  rdata,
  output reg         rvalid,
  output reg         done
);
  reg [7:0] mem [0:SIZE-1];
  reg busy, we;
  reg [24:0] a;
  reg [8:0]  left;
  integer    wait_c;
  reg [31:0] lfsr;
  assign req_ready = !busy;
  initial lfsr = 32'h1;
  always @(posedge clk) begin
    wready <= 0; rvalid <= 0; done <= 0;
    lfsr <= {lfsr[30:0], lfsr[31] ^ lfsr[21] ^ lfsr[1] ^ lfsr[0]};
    if (!rst_n) busy <= 0;
    else if (!busy) begin
      if (req_valid) begin
        busy <= 1; we <= req_we; a <= req_addr; left <= req_len + 9'd1;
        wait_c <= LAT + (JITTER ? (lfsr % (JITTER + 1)) : 0);
      end
    end else if (wait_c > 0) wait_c <= wait_c - 1;
    else begin
      if ((a - BASE) >= SIZE) $fatal(1, "mem_fake: address %h out of range", a);
      if (we) begin
        // wdata is valid now; pulse wready to consume it (as the PHY's w_take)
        mem[a - BASE] <= wdata; wready <= 1;
      end else begin
        rdata <= mem[a - BASE]; rvalid <= 1;
      end
      a <= a + 1; left <= left - 1; wait_c <= BYTE_CYC - 1;
      if (left == 1) begin busy <= 0; done <= 1; end
    end
  end
endmodule
