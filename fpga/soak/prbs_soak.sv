// prbs_soak.sv: PRBS write/read-back memory soak engine over the mem-port protocol (port P4).
// Advances an xorshift32 seed per pass across [base, base+size) and logs pass/error counts.
`default_nettype none
module prbs_soak (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        en,
  input  wire logic [24:0] base,
  input  wire logic [23:0] size,          // bytes, multiple of burst
  input  wire logic [7:0]  burst,         // bytes per request, 1..255
  output logic             req_valid,
  input  wire logic        req_ready,
  output logic             req_we,
  output logic [24:0]      req_addr,
  output logic [7:0]       req_len,
  output logic [7:0]       wdata,
  input  wire logic        wready,
  input  wire logic [7:0]  rdata,
  input  wire logic        rvalid,
  input  wire logic        done,
  output logic [31:0]      passes,
  output logic [31:0]      errors,
  output logic [24:0]      first_err_addr
);
  logic        writing, waiting;
  logic [23:0] off;
  logic [31:0] seed, lfsr_w, lfsr_r;
  logic [24:0] raddr;

  function automatic logic [31:0] xs32(input logic [31:0] x);   // xorshift32
    logic [31:0] y;
    y = x ^ (x << 13);
    y = y ^ (y >> 17);
    xs32 = y ^ (y << 5);
  endfunction

  assign req_we   = writing;
  assign req_addr = base + {1'b0, off};
  assign req_len  = burst - 8'd1;
  assign wdata    = lfsr_w[7:0];

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      writing <= 1'b1; waiting <= 1'b0; off <= '0; seed <= 32'h1234_5678;
      lfsr_w <= 32'h1234_5678; lfsr_r <= 32'h1234_5678; req_valid <= 1'b0;
      passes <= '0; errors <= '0; first_err_addr <= '0; raddr <= '0;
    end else begin
      if (wready) lfsr_w <= xs32(lfsr_w);
      if (rvalid && !writing) begin
        if (rdata != lfsr_r[7:0]) begin
          if (errors == 32'd0) first_err_addr <= raddr;
          errors <= errors + 1'b1;
        end
        lfsr_r <= xs32(lfsr_r);
        raddr  <= raddr + 1'b1;
      end
      if (req_valid && req_ready) begin req_valid <= 1'b0; waiting <= 1'b1; end
      if (waiting && done) begin
        waiting <= 1'b0;
        if (off + {16'd0, burst} >= size) begin
          off <= '0;
          if (writing) begin writing <= 1'b0; lfsr_r <= seed; raddr <= base; end
          else begin
            writing <= 1'b1; passes <= passes + 1'b1;
            seed <= xs32(seed ^ 32'h9E37_79B9); lfsr_w <= xs32(seed ^ 32'h9E37_79B9);
          end
        end else off <= off + {16'd0, burst};
      end
      if (en && !req_valid && !waiting) req_valid <= 1'b1;
    end
endmodule
`default_nettype wire
