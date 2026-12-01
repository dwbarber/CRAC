// mem_port_split.sv: splits <=256 B client bursts into <=cap_eff sub-bursts that never cross a 1 KiB PSRAM page.
// Pass-through when idle (c_req_ready = !busy && s_req_ready) for zero-cycle arbitration handover; asserts c_done on the final sub-burst.
`default_nettype none
module mem_port_split (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic [7:0]  cap_eff,       // 1..64
  // client side
  input  wire logic        c_req_valid,
  output logic             c_req_ready,
  input  wire logic        c_req_we,
  input  wire logic [24:0] c_req_addr,
  input  wire logic [7:0]  c_req_len,     // bytes - 1
  output logic             c_done,
  // arbiter side
  output logic             s_req_valid,
  input  wire logic        s_req_ready,
  output logic             s_req_we,
  output logic [24:0]      s_req_addr,
  output logic [7:0]       s_req_len,
  input  wire logic        s_done
);
  logic        busy, issued, we_q;
  logic [24:0] addr_q;
  logic [8:0]  left_q;                     // bytes still to request after the issued sub-burst

  // the sub-burst on offer: from the client (idle) or from the stored remainder (busy)
  logic [24:0] a;
  logic [8:0]  l, sub, page_left, cap9;
  logic [10:0] to_page_end;
  assign a           = busy ? addr_q : c_req_addr;
  assign l           = busy ? left_q : ({1'b0, c_req_len} + 9'd1);
  assign cap9        = {1'b0, (cap_eff == 8'd0) ? 8'd1 : cap_eff};
  assign to_page_end = 11'd1024 - {1'b0, a[9:0]};
  assign page_left   = (to_page_end > 11'd256) ? 9'd256 : to_page_end[8:0];
  always @(*) begin   // not always_comb: Icarus 12 constant-select limitation
    sub = (l < cap9) ? l : cap9;
    if (a[24] && page_left < sub) sub = page_left;           // PSRAM only
  end

  assign s_req_valid = busy ? (!issued && left_q != 9'd0) : c_req_valid;
  assign s_req_we    = busy ? we_q : c_req_we;
  assign s_req_addr  = a;
  assign s_req_len   = 8'(sub - 9'd1);
  assign c_req_ready = !busy && s_req_ready;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      busy <= 1'b0; issued <= 1'b0; addr_q <= '0; left_q <= '0; we_q <= 1'b0; c_done <= 1'b0;
    end else begin
      c_done <= 1'b0;
      if (s_req_valid && s_req_ready) begin
        if (!busy) begin busy <= 1'b1; we_q <= c_req_we; end
        issued <= 1'b1;
        addr_q <= a + 25'(sub);
        left_q <= l - sub;
      end
      if (busy && issued && s_done) begin
        issued <= 1'b0;
        if (left_q == 9'd0) begin busy <= 1'b0; c_done <= 1'b1; end
      end
    end
endmodule
`default_nettype wire
