// tex_fetch.sv: 4 bpp texture fetch unit on arbiter port P4 with 1-byte last-read cache.
// Maps (tex_base, u[7:0], v[7:0]) -> tex_base + {10'd0, v, u[7:1]} (even u = low nibble); cache invalidates on frame_clear.
`default_nettype none
module tex_fetch (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        frame_clear,
  // lookup from raster_top
  input  wire logic        req_valid,
  input  wire logic [24:0] tex_base,
  input  wire logic [7:0]  req_u,
  input  wire logic [7:0]  req_v,
  output logic             resp_valid,
  output logic [3:0]       texel_data,
  output logic             busy,
  // mem-port master on P4 (read only)
  output logic             m_req_valid,
  input  wire logic        m_req_ready,
  output logic [24:0]      m_req_addr,
  output logic [7:0]       m_req_len,
  input  wire logic        m_rvalid,
  input  wire logic [7:0]  m_rdata,
  input  wire logic        m_done
);
  typedef enum logic [1:0] {T_IDLE, T_REQ, T_DATA} tst_e;
  tst_e        st;
  logic        c_valid, q_odd;
  logic [24:0] c_addr, q_addr;
  logic [7:0]  c_data;

  logic [24:0] lookup_addr;
  assign lookup_addr = crac_mem_pkg::tex_addr(tex_base, req_u, req_v);
  assign m_req_addr  = q_addr;
  assign m_req_len   = 8'd0;              // 1 byte
  assign busy        = (st != T_IDLE) || m_req_valid;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      st <= T_IDLE; c_valid <= 1'b0; c_addr <= '0; c_data <= '0;
      q_odd <= 1'b0; q_addr <= '0; resp_valid <= 1'b0; texel_data <= '0; m_req_valid <= 1'b0;
    end else begin
      resp_valid <= 1'b0;
      if (frame_clear) c_valid <= 1'b0;

      case (st)
        T_IDLE: if (req_valid) begin
          q_odd  <= req_u[0];
          q_addr <= lookup_addr;
          if (!frame_clear && c_valid && (c_addr == lookup_addr)) begin
            resp_valid <= 1'b1;
            texel_data <= req_u[0] ? c_data[7:4] : c_data[3:0];
          end else begin
            m_req_valid <= 1'b1;
            st          <= T_REQ;
          end
        end
        T_REQ: if (m_req_ready) begin
          m_req_valid <= 1'b0;
          st          <= T_DATA;
        end
        T_DATA: begin
          if (m_rvalid) begin
            c_data  <= m_rdata;
            c_addr  <= q_addr;
            c_valid <= 1'b1;
          end
          if (m_done) begin
            resp_valid <= 1'b1;
            texel_data <= q_odd ? (m_rvalid ? m_rdata[7:4] : c_data[7:4])
                                : (m_rvalid ? m_rdata[3:0] : c_data[3:0]);
            st <= T_IDLE;
          end
        end
        default: st <= T_IDLE;
      endcase
    end
endmodule
`default_nettype wire
