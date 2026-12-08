// copy_engine.sv: PSRAM-to-PSRAM COPY and 32-bit repeating pattern FILL DMA engine.
// Transfers in <= 32-byte bursts via client_mux so strict-priority P0 scanout never underruns.
// Additive CSRs 0x320..0x32C; gated by COPY_EN in crac_core.sv. Yosys 0.33 compliant.
`default_nettype none
module copy_engine (
  input  wire logic        clk,
  input  wire logic        rst_n,

  // CSR interface (0x320..0x32C)
  input  wire logic        csr_wr,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,

  // Status / IRQ pulse
  output logic             busy,
  output logic             done_evt,

  // Memory client interface (plugged into client_mux slot 2)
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
    S_IDLE    = 3'd0,
    S_RD_REQ  = 3'd1,
    S_RD_DATA = 3'd2,
    S_WR_REQ  = 3'd3,
    S_WR_DATA = 3'd4;

  logic [2:0]  st;
  logic        fill_mode, done_f;
  logic [31:0] src_reg;
  logic [24:0] dst_reg;
  logic [19:0] len_reg;

  logic [24:0] cur_src, cur_dst;
  logic [19:0] rem;
  logic [5:0]  chunk;    // 1..32
  logic [4:0]  idx;      // 0..31
  logic [1:0]  fill_off; // byte lane in 32-bit repeating pattern

  logic [7:0]  buf_mem [0:31];

  assign busy = (st != S_IDLE);

  always @(*) begin
    case (csr_addr)
      crac_pkg::CSR_COPY_CTRL: csr_rdata = {28'd0, done_f, busy, fill_mode, 1'b0};
      crac_pkg::CSR_COPY_SRC:  csr_rdata = src_reg;
      crac_pkg::CSR_COPY_DST:  csr_rdata = {7'd0, dst_reg};
      crac_pkg::CSR_COPY_LEN:  csr_rdata = {12'd0, len_reg};
      default:                 csr_rdata = 32'd0;
    endcase
  end

  logic [19:0] rem_next;
  assign rem_next = rem - {14'd0, chunk};

  assign m_req_valid = (st == S_RD_REQ) || (st == S_WR_REQ);
  assign m_req_we    = (st == S_WR_REQ);
  assign m_req_addr  = (st == S_RD_REQ) ? cur_src : cur_dst;
  assign m_req_len   = {2'd0, chunk} - 8'd1;
  assign m_wdata     = fill_mode ? src_reg[{fill_off, 3'b000} +: 8] : buf_mem[idx];

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st        <= S_IDLE;
      fill_mode <= 1'b0;
      done_f    <= 1'b0;
      done_evt  <= 1'b0;
      src_reg   <= 32'd0;
      dst_reg   <= 25'd0;
      len_reg   <= 20'd0;
      cur_src   <= 25'd0;
      cur_dst   <= 25'd0;
      rem       <= 20'd0;
      chunk     <= 6'd0;
      idx       <= 5'd0;
      fill_off  <= 2'd0;
      for (int i = 0; i < 32; i++) buf_mem[i] <= 8'd0;
    end else begin
      done_evt <= 1'b0;

      // CSR writes
      if (csr_wr) begin
        case (csr_addr)
          crac_pkg::CSR_COPY_CTRL: begin
            if (csr_wdata[3]) done_f <= 1'b0; // W1C done
            if (!busy) begin
              fill_mode <= csr_wdata[1];
              if (csr_wdata[0]) begin
                if (len_reg == 20'd0) begin
                  done_f   <= 1'b1;
                  done_evt <= 1'b1;
                end else begin
                  cur_src  <= src_reg[24:0];
                  cur_dst  <= dst_reg;
                  rem      <= len_reg;
                  chunk    <= (len_reg > 20'd32) ? 6'd32 : len_reg[5:0];
                  idx      <= 5'd0;
                  fill_off <= 2'd0;
                  st       <= csr_wdata[1] ? S_WR_REQ : S_RD_REQ;
                end
              end
            end
          end
          crac_pkg::CSR_COPY_SRC: if (!busy) src_reg <= csr_wdata;
          crac_pkg::CSR_COPY_DST: if (!busy) dst_reg <= csr_wdata[24:0];
          crac_pkg::CSR_COPY_LEN: if (!busy) len_reg <= csr_wdata[19:0];
          default: ;
        endcase
      end

      // DMA FSM
      case (st)
        S_RD_REQ: begin
          if (m_req_ready) begin
            idx <= 5'd0;
            st  <= S_RD_DATA;
          end
        end
        S_RD_DATA: begin
          if (m_rvalid) begin
            buf_mem[idx] <= m_rdata;
            idx          <= idx + 5'd1;
          end
          if (m_done) begin
            idx <= 5'd0;
            st  <= S_WR_REQ;
          end
        end
        S_WR_REQ: begin
          if (m_req_ready) begin
            idx <= 5'd0;
            st  <= S_WR_DATA;
          end
        end
        S_WR_DATA: begin
          if (m_wready) begin
            idx      <= idx + 5'd1;
            fill_off <= fill_off + 2'd1;
          end
          if (m_done) begin
            if (rem <= {14'd0, chunk}) begin
              rem      <= 20'd0;
              done_f   <= 1'b1;
              done_evt <= 1'b1;
              st       <= S_IDLE;
            end else begin
              cur_src <= cur_src + {19'd0, chunk};
              cur_dst <= cur_dst + {19'd0, chunk};
              rem     <= rem_next;
              chunk   <= (rem_next > 20'd32) ? 6'd32 : rem_next[5:0];
              idx     <= 5'd0;
              st      <= fill_mode ? S_WR_REQ : S_RD_REQ;
            end
          end
        end
        default: ;
      endcase
    end
  end
endmodule
`default_nettype wire
