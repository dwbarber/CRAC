// client_mux.sv: N-client round-robin multiplexer onto a single psram_ctrl arbiter port.
// Optional HIGH_PRI_0 gives client 0 (tex_fetch) strict priority; clients 1..N-1 round-robin.
// Holds ownership from m_valid && m_ready until m_done. Yosys 0.33 compliant.
`default_nettype none
module client_mux #(
  parameter int N          = 7,
  parameter bit HIGH_PRI_0 = 1'b1
) (
  input  wire logic              clk,
  input  wire logic              rst_n,

  // Client-side packed ports (N clients)
  input  wire logic [N-1:0]      c_valid,
  output logic      [N-1:0]      c_ready,
  input  wire logic [N-1:0]      c_we,
  input  wire logic [N*25-1:0]   c_addr,
  input  wire logic [N*8-1:0]    c_len,
  input  wire logic [N*8-1:0]    c_wdata,
  output logic      [N-1:0]      c_wready,
  output logic      [N-1:0]      c_rvalid,
  output logic      [N-1:0]      c_done,

  // Downstream psram_ctrl port
  output logic                   m_valid,
  input  wire logic              m_ready,
  output logic                   m_we,
  output logic      [24:0]       m_addr,
  output logic      [7:0]        m_len,
  output logic      [7:0]        m_wdata,
  input  wire logic              m_wready,
  input  wire logic              m_rvalid,
  input  wire logic              m_done
);
  localparam int SW = $clog2(N);

  logic          busy;
  logic [SW-1:0] owner;
  logic [SW-1:0] rr_ptr; // round-robin start pointer in [0..N-1]
  logic [SW-1:0] sel;
  logic          any_req;

  // Combinational arbitration: slot 0 priority (if HIGH_PRI_0), else round-robin from rr_ptr
  logic [SW:0] rr_sum;
  logic [SW-1:0] rr_idx;
  always @(*) begin
    sel     = '0;
    any_req = 1'b0;
    rr_sum  = '0;
    rr_idx  = '0;
    if (HIGH_PRI_0 && c_valid[0]) begin
      sel     = '0;
      any_req = 1'b1;
    end else begin
      for (int k = 0; k < N; k++) begin
        rr_sum = {1'b0, rr_ptr} + k[SW:0];
        if (rr_sum >= N[SW:0]) rr_idx = rr_sum[SW-1:0] - N[SW-1:0];
        else                   rr_idx = rr_sum[SW-1:0];
        if (!any_req && c_valid[rr_idx]) begin
          sel     = rr_idx;
          any_req = 1'b1;
        end
      end
    end
  end

  logic [SW-1:0] cur;
  assign cur = busy ? owner : sel;

  always @(*) begin
    m_valid = 1'b0;
    m_we    = 1'b0;
    m_addr  = 25'd0;
    m_len   = 8'd0;
    m_wdata = 8'd0;
    c_ready  = '0;
    c_wready = '0;
    c_rvalid = '0;
    c_done   = '0;

    if (busy || any_req) begin
      for (int i = 0; i < N; i++) begin
        if (cur == i[SW-1:0]) begin
          m_valid     = !busy && c_valid[i];
          m_we        = c_we[i];
          m_addr      = c_addr[i*25 +: 25];
          m_len       = c_len[i*8 +: 8];
          m_wdata     = c_wdata[i*8 +: 8];
          c_ready[i]  = !busy && m_ready;
          c_wready[i] = (!busy || (owner == i[SW-1:0])) && m_wready;
          c_rvalid[i] = busy && (owner == i[SW-1:0]) && m_rvalid;
          c_done[i]   = busy && (owner == i[SW-1:0]) && m_done;
        end
      end
    end
  end

  logic [SW-1:0] next_rr;
  always @(*) begin
    if ({1'b0, sel} + {{SW{1'b0}}, 1'b1} >= N[SW:0]) next_rr = '0;
    else                                             next_rr = sel + {{(SW-1){1'b0}}, 1'b1};
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      busy   <= 1'b0;
      owner  <= '0;
      rr_ptr <= '0;
    end else begin
      if (!busy && any_req && m_valid && m_ready) begin
        busy  <= 1'b1;
        owner <= sel;
        if (!HIGH_PRI_0 || (sel != '0)) rr_ptr <= next_rr;
      end else if (busy && m_done) begin
        busy <= 1'b0;
      end
    end
  end
endmodule
`default_nettype wire
