// compute_lsu.sv: single-outstanding Load/Store Unit with 16-byte contiguous
// write-combine buffer for compute_core. Connects to client_mux slot 3.
// Yosys 0.33 compliant.
`default_nettype none
module compute_lsu (
  input  wire logic        clk,
  input  wire logic        rst_n,

  // Core request interface (level-valid until op_done pulse)
  input  wire logic        req_valid,
  input  wire logic [1:0]  req_op,    // 2'd0=LD8, 2'd1=ST8, 2'd2=FLUSH
  input  wire logic [24:0] req_addr,
  input  wire logic [7:0]  req_wdata,
  output logic             op_done,
  output logic [7:0]       ld_data,

  // Memory client interface (client_mux slot 3)
  output logic             m_req_valid,
  input  wire logic        m_req_ready,
  output logic             m_req_we,
  output logic [24:0]      m_req_addr,
  output logic [7:0]       m_req_len,
  output logic [7:0]       m_wdata,
  input  wire logic        m_wready,
  input  wire logic [7:0]  m_rdata,
  input  wire logic        m_rvalid,
  input  wire logic        m_done
);
  localparam logic [2:0]
    S_IDLE       = 3'd0,
    S_FLUSH_REQ  = 3'd1,
    S_FLUSH_DATA = 3'd2,
    S_LD_REQ     = 3'd3,
    S_LD_DATA    = 3'd4;

  logic [2:0]  st;
  logic [1:0]  pend_op;
  logic [24:0] pend_addr;
  logic [7:0]  pend_wdata;

  // 16-byte contiguous write-combine buffer
  logic [7:0]  wc_buf [0:15];
  logic [24:0] wc_base;
  logic [4:0]  wc_cnt;  // 0..16
  logic [3:0]  wr_idx;

  logic st_hit;
  assign st_hit = (wc_cnt != 5'd0) && (wc_cnt < 5'd16) &&
                  (req_addr == (wc_base + {20'd0, wc_cnt}));

  assign m_req_valid = (st == S_FLUSH_REQ) || (st == S_LD_REQ);
  assign m_req_we    = (st == S_FLUSH_REQ);
  assign m_req_addr  = (st == S_FLUSH_REQ) ? wc_base : pend_addr;
  assign m_req_len   = (st == S_FLUSH_REQ) ? ({3'd0, wc_cnt} - 8'd1) : 8'd0;
  assign m_wdata     = wc_buf[wr_idx];

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st         <= S_IDLE;
      pend_op    <= 2'd0;
      pend_addr  <= 25'd0;
      pend_wdata <= 8'd0;
      wc_base    <= 25'd0;
      wc_cnt     <= 5'd0;
      wr_idx     <= 4'd0;
      op_done    <= 1'b0;
      ld_data    <= 8'd0;
      for (int i = 0; i < 16; i++) wc_buf[i] <= 8'd0;
    end else begin
      op_done <= 1'b0;
      case (st)
        S_IDLE: begin
          if (req_valid) begin
            pend_op    <= req_op;
            pend_addr  <= req_addr;
            pend_wdata <= req_wdata;
            if (req_op == 2'd1) begin
              // ST8
              if (wc_cnt == 5'd0) begin
                wc_base   <= req_addr;
                wc_buf[0] <= req_wdata;
                wc_cnt    <= 5'd1;
                op_done   <= 1'b1;
              end else if (st_hit) begin
                wc_buf[wc_cnt[3:0]] <= req_wdata;
                wc_cnt              <= wc_cnt + 5'd1;
                op_done             <= 1'b1;
              end else begin
                st <= S_FLUSH_REQ;
              end
            end else if (req_op == 2'd0) begin
              // LD8: flush WC first if dirty so loads see prior stores
              if (wc_cnt != 5'd0) st <= S_FLUSH_REQ;
              else                st <= S_LD_REQ;
            end else begin
              // FLUSH
              if (wc_cnt != 5'd0) st <= S_FLUSH_REQ;
              else                op_done <= 1'b1;
            end
          end
        end

        S_FLUSH_REQ: begin
          if (m_req_ready) begin
            wr_idx <= 4'd0;
            st     <= S_FLUSH_DATA;
          end
        end

        S_FLUSH_DATA: begin
          if (m_wready) wr_idx <= wr_idx + 4'd1;
          if (m_done) begin
            if (pend_op == 2'd1) begin
              // Start new WC run with the pending store byte
              wc_base   <= pend_addr;
              wc_buf[0] <= pend_wdata;
              wc_cnt    <= 5'd1;
              op_done   <= 1'b1;
              st        <= S_IDLE;
            end else if (pend_op == 2'd0) begin
              wc_cnt <= 5'd0;
              st     <= S_LD_REQ;
            end else begin
              wc_cnt  <= 5'd0;
              op_done <= 1'b1;
              st      <= S_IDLE;
            end
          end
        end

        S_LD_REQ: begin
          if (m_req_ready) st <= S_LD_DATA;
        end

        S_LD_DATA: begin
          if (m_rvalid) ld_data <= m_rdata;
          if (m_done) begin
            op_done <= 1'b1;
            st      <= S_IDLE;
          end
        end

        default: st <= S_IDLE;
      endcase
    end
  end
endmodule
`default_nettype wire
