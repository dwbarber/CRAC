// tensor_mac.sv: streaming int8 W x int8 x -> int32 y MAC engine (VEC_BYTES=64 default).
// Streams weights in <=32B PSRAM bursts via client_mux slot 4; supports flags.accumulate
// and row stride for chunking long rows (e.g. stories260K w2 cols=172 as 64+64+44).
// Additive CSRs 0x360..0x374; gated by TENSOR_EN in crac_core.sv. Yosys 0.33 compliant.
`default_nettype none
module tensor_mac #(
  parameter int VEC_BYTES = 64
) (
  input  wire logic        clk,
  input  wire logic        rst_n,

  // CSR interface (0x360..0x374)
  input  wire logic        csr_wr,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,

  // Status / IRQ
  output logic             busy,
  output logic             done_evt,

  // Memory client interface (client_mux slot 4)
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
  localparam logic [3:0]
    S_IDLE      = 4'd0,
    S_X_REQ     = 4'd1,
    S_X_DATA    = 4'd2,
    S_ROW_START = 4'd3,
    S_YRD_REQ   = 4'd4,
    S_YRD_DATA  = 4'd5,
    S_W_REQ     = 4'd6,
    S_W_DATA    = 4'd7,
    S_YWR_REQ   = 4'd8,
    S_YWR_DATA  = 4'd9;

  logic [3:0]  st;
  logic        accum_reg, done_f;
  logic [24:0] w_base_reg, x_base_reg, y_base_reg;
  logic [15:0] rows_reg, cols_reg, stride_reg;

  // Local int8 input vector buffer
  logic signed [7:0] x_buf [0:VEC_BYTES-1];

  // Active state
  logic [24:0] row_w_addr, cur_w_addr, cur_x_addr, cur_y_addr;
  logic [15:0] rows_rem;
  logic [6:0]  rem_c, idx_c;
  logic [5:0]  chunk;
  logic [1:0]  y_bidx;
  logic signed [31:0] acc;

  logic [15:0] eff_stride;
  assign eff_stride = (stride_reg != 16'd0) ? stride_reg : cols_reg;

  assign busy = (st != S_IDLE);

  always @(*) begin
    case (csr_addr)
      crac_pkg::CSR_MAC_CTRL:   csr_rdata = {28'd0, done_f, busy, accum_reg, 1'b0};
      crac_pkg::CSR_MAC_WBASE:  csr_rdata = {7'd0, w_base_reg};
      crac_pkg::CSR_MAC_XBASE:  csr_rdata = {7'd0, x_base_reg};
      crac_pkg::CSR_MAC_YBASE:  csr_rdata = {7'd0, y_base_reg};
      crac_pkg::CSR_MAC_DIMS:   csr_rdata = {cols_reg, rows_reg};
      crac_pkg::CSR_MAC_STRIDE: csr_rdata = {16'd0, stride_reg};
      default:                  csr_rdata = 32'd0;
    endcase
  end

  // Signed 8x8 -> 16 product for streaming MAC lane
  logic signed [7:0]  w_byte_s, x_byte_s;
  logic signed [15:0] prod16;
  assign w_byte_s = $signed(m_rdata);
  assign x_byte_s = x_buf[idx_c[5:0]];
  assign prod16   = w_byte_s * x_byte_s;

  // Memory request mux
  always @(*) begin
    m_req_valid = 1'b0;
    m_req_we    = 1'b0;
    m_req_addr  = 25'd0;
    m_req_len   = 8'd0;
    case (st)
      S_X_REQ:   begin m_req_valid = 1'b1; m_req_we = 1'b0; m_req_addr = cur_x_addr; m_req_len = {2'd0, chunk} - 8'd1; end
      S_YRD_REQ: begin m_req_valid = 1'b1; m_req_we = 1'b0; m_req_addr = cur_y_addr; m_req_len = 8'd3; end
      S_W_REQ:   begin m_req_valid = 1'b1; m_req_we = 1'b0; m_req_addr = cur_w_addr; m_req_len = {2'd0, chunk} - 8'd1; end
      S_YWR_REQ: begin m_req_valid = 1'b1; m_req_we = 1'b1; m_req_addr = cur_y_addr; m_req_len = 8'd3; end
      default: ;
    endcase
  end
  assign m_wdata = acc[{y_bidx, 3'b000} +: 8];

  logic [6:0] rem_c_next;
  assign rem_c_next = rem_c - {1'b0, chunk};

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st         <= S_IDLE;
      accum_reg  <= 1'b0;
      done_f     <= 1'b0;
      done_evt   <= 1'b0;
      w_base_reg <= 25'd0; x_base_reg <= 25'd0; y_base_reg <= 25'd0;
      rows_reg   <= 16'd0; cols_reg   <= 16'd0; stride_reg <= 16'd0;
      row_w_addr <= 25'd0; cur_w_addr <= 25'd0; cur_x_addr <= 25'd0; cur_y_addr <= 25'd0;
      rows_rem   <= 16'd0; rem_c <= 7'd0; idx_c <= 7'd0; chunk <= 6'd0;
      y_bidx     <= 2'd0;  acc <= 32'sd0;
      for (int i = 0; i < VEC_BYTES; i++) x_buf[i] <= 8'sd0;
    end else begin
      done_evt <= 1'b0;

      if (csr_wr) begin
        case (csr_addr)
          crac_pkg::CSR_MAC_CTRL: begin
            if (csr_wdata[3]) done_f <= 1'b0;
            if (!busy) begin
              accum_reg <= csr_wdata[1];
              if (csr_wdata[0]) begin
                if ((rows_reg == 16'd0) || (cols_reg == 16'd0)) begin
                  done_f   <= 1'b1;
                  done_evt <= 1'b1;
                end else begin
                  row_w_addr <= w_base_reg;
                  cur_x_addr <= x_base_reg;
                  cur_y_addr <= y_base_reg;
                  rows_rem   <= rows_reg;
                  rem_c      <= cols_reg[6:0];
                  idx_c      <= 7'd0;
                  chunk      <= (cols_reg[6:0] > 7'd32) ? 6'd32 : cols_reg[5:0];
                  st         <= S_X_REQ;
                end
              end
            end
          end
          crac_pkg::CSR_MAC_WBASE:  if (!busy) w_base_reg <= csr_wdata[24:0];
          crac_pkg::CSR_MAC_XBASE:  if (!busy) x_base_reg <= csr_wdata[24:0];
          crac_pkg::CSR_MAC_YBASE:  if (!busy) y_base_reg <= csr_wdata[24:0];
          crac_pkg::CSR_MAC_DIMS:   if (!busy) begin
            rows_reg <= csr_wdata[15:0];
            cols_reg <= (csr_wdata[31:16] > VEC_BYTES[15:0]) ? VEC_BYTES[15:0] : csr_wdata[31:16];
          end
          crac_pkg::CSR_MAC_STRIDE: if (!busy) stride_reg <= csr_wdata[15:0];
          default: ;
        endcase
      end

      case (st)
        S_X_REQ: begin
          if (m_req_ready) st <= S_X_DATA;
        end
        S_X_DATA: begin
          if (m_rvalid) begin
            x_buf[idx_c[5:0]] <= $signed(m_rdata);
            idx_c             <= idx_c + 7'd1;
          end
          if (m_done) begin
            if (rem_c <= {1'b0, chunk}) begin
              st <= S_ROW_START;
            end else begin
              cur_x_addr <= cur_x_addr + {19'd0, chunk};
              rem_c      <= rem_c_next;
              chunk      <= (rem_c_next > 7'd32) ? 6'd32 : rem_c_next[5:0];
              st         <= S_X_REQ;
            end
          end
        end

        S_ROW_START: begin
          cur_w_addr <= row_w_addr;
          idx_c      <= 7'd0;
          rem_c      <= cols_reg[6:0];
          chunk      <= (cols_reg[6:0] > 7'd32) ? 6'd32 : cols_reg[5:0];
          if (accum_reg) begin
            y_bidx <= 2'd0;
            st     <= S_YRD_REQ;
          end else begin
            acc <= 32'sd0;
            st  <= S_W_REQ;
          end
        end

        S_YRD_REQ: begin
          if (m_req_ready) st <= S_YRD_DATA;
        end
        S_YRD_DATA: begin
          if (m_rvalid) begin
            acc[{y_bidx, 3'b000} +: 8] <= m_rdata;
            y_bidx                     <= y_bidx + 2'd1;
          end
          if (m_done) st <= S_W_REQ;
        end

        S_W_REQ: begin
          if (m_req_ready) st <= S_W_DATA;
        end
        S_W_DATA: begin
          if (m_rvalid) begin
            acc   <= acc + {{16{prod16[15]}}, prod16};
            idx_c <= idx_c + 7'd1;
          end
          if (m_done) begin
            if (rem_c <= {1'b0, chunk}) begin
              y_bidx <= 2'd0;
              st     <= S_YWR_REQ;
            end else begin
              cur_w_addr <= cur_w_addr + {19'd0, chunk};
              rem_c      <= rem_c_next;
              chunk      <= (rem_c_next > 7'd32) ? 6'd32 : rem_c_next[5:0];
              st         <= S_W_REQ;
            end
          end
        end

        S_YWR_REQ: begin
          if (m_req_ready) st <= S_YWR_DATA;
        end
        S_YWR_DATA: begin
          if (m_wready) y_bidx <= y_bidx + 2'd1;
          if (m_done) begin
            if (rows_rem <= 16'd1) begin
              done_f   <= 1'b1;
              done_evt <= 1'b1;
              st       <= S_IDLE;
            end else begin
              rows_rem   <= rows_rem - 16'd1;
              row_w_addr <= row_w_addr + {9'd0, eff_stride};
              cur_y_addr <= cur_y_addr + 25'd4;
              st         <= S_ROW_START;
            end
          end
        end

        default: ;
      endcase
    end
  end
endmodule
`default_nettype wire
