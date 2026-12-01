// csr_arb.sv: 2-master priority arbiter (m0 > m1) onto one OBI-subset CSR slave.
// Tracks the granted master until rvalid returns so responses route back to the requester.
`default_nettype none
module csr_arb (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        m0_req, m0_we,
  input  wire logic [11:0] m0_addr,
  input  wire logic [31:0] m0_wdata,
  output logic             m0_gnt, m0_rvalid,
  input  wire logic        m1_req, m1_we,
  input  wire logic [11:0] m1_addr,
  input  wire logic [31:0] m1_wdata,
  output logic             m1_gnt, m1_rvalid,
  output logic [31:0]      rdata,          // shared, qualified by mX_rvalid
  output logic             s_req, s_we,
  output logic [11:0]      s_addr,
  output logic [31:0]      s_wdata,
  input  wire logic        s_gnt, s_rvalid,
  input  wire logic [31:0] s_rdata
);
  logic busy, owner, sel;
  assign sel     = !m0_req;                // 0 -> m0, 1 -> m1
  assign s_req   = !busy && (m0_req || m1_req);
  assign s_we    = sel ? m1_we    : m0_we;
  assign s_addr  = sel ? m1_addr  : m0_addr;
  assign s_wdata = sel ? m1_wdata : m0_wdata;
  assign m0_gnt  = s_req && s_gnt && !sel;
  assign m1_gnt  = s_req && s_gnt &&  sel;
  assign m0_rvalid = busy && s_rvalid && !owner;
  assign m1_rvalid = busy && s_rvalid &&  owner;
  assign rdata   = s_rdata;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin busy <= 1'b0; owner <= 1'b0; end
    else begin
      if (s_req && s_gnt) begin busy <= 1'b1; owner <= sel; end
      else if (s_rvalid)  busy <= 1'b0;
    end
endmodule
`default_nettype wire
