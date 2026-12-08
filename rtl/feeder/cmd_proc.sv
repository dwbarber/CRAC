// cmd_proc.sv: PSRAM ring-buffer command processor + fence + extended IRQ controller (0x300..0x31C).
// Fetches up to 32 B bursts from CP_RB_BASE + (rptr & rb_mask) whenever en && rptr != wptr,
// executes NOP, SET_REG, PUSH_WORDS, WAIT_VSYNC, WAIT_IDLE, FENCE, SWAP in order.
`default_nettype none
module cmd_proc (
  input  wire logic        clk,
  input  wire logic        rst_n,
  // CSR slave (0x300..0x31C)
  input  wire logic        csr_wr,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,
  // Events & engine busy vector: {rt, mac, compute, dma, geom, raster}
  input  wire logic        evt_vsync,
  input  wire logic [5:0]  busy_vec,
  input  wire logic [3:0]  ext_irq_evts, // [0]=dma, [1]=dispatch, [2]=mac, [3]=rt
  output logic             irq_ext,
  output logic             cp_busy,
  // Internal CSR master (to crac_csr via csr_arb)
  output logic             m_csr_req,
  output logic             m_csr_we,
  output logic [11:0]      m_csr_addr,
  output logic [31:0]      m_csr_wdata,
  input  wire logic        m_csr_gnt,
  input  wire logic        m_csr_rvalid,
  // Memory master (read-only ring buffer fetch)
  output logic             m_req_valid,
  input  wire logic        m_req_ready,
  output logic [24:0]      m_req_addr,
  output logic [7:0]       m_req_len,
  input  wire logic        m_rvalid,
  input  wire logic [7:0]  m_rdata,
  input  wire logic        m_done
);
  localparam logic [7:0]
    OP_NOP        = 8'h00,
    OP_SET_REG    = 8'h01,
    OP_PUSH_WORDS = 8'h02,
    OP_WAIT_VSYNC = 8'h03,
    OP_WAIT_IDLE  = 8'h04,
    OP_FENCE      = 8'h05,
    OP_SWAP       = 8'h06;

  // CSR registers
  logic        en, err_f;
  logic [24:0] rb_base;
  logic [4:0]  rb_size_log2;
  logic [15:0] rb_wptr, rb_rptr;
  logic [31:0] fence_val;
  logic [4:0]  irq_status, irq_en;

  logic [15:0] rb_mask, rptr_m, avail_b, to_wrap_b, burst_b;
  assign rb_mask   = (16'd1 << rb_size_log2) - 16'd1;
  assign rptr_m    = rb_rptr & rb_mask;
  assign avail_b   = rb_wptr - rb_rptr;
  assign to_wrap_b = (16'd1 << rb_size_log2) - rptr_m;
  always @(*) begin
    burst_b = avail_b;
    if (to_wrap_b < burst_b) burst_b = to_wrap_b;
    if (16'd32 < burst_b)    burst_b = 16'd32;
  end

  // Fetch buffer: 8 x 32-bit words (32 bytes)
  logic [31:0] fbuf [0:7];
  logic [4:0]  rx_bcnt;
  logic [3:0]  fb_cnt, fb_rd;
  logic [5:0]  fetch_bytes;

  localparam logic [3:0]
    S_IDLE       = 4'd0,
    S_FETCH_REQ  = 4'd1,
    S_FETCH_DATA = 4'd2,
    S_HDR        = 4'd3,
    S_PAY_ADDR   = 4'd4,
    S_PAY_DATA   = 4'd5,
    S_CSR_REQ    = 4'd6,
    S_CSR_WAIT   = 4'd7,
    S_WAIT_VSYNC = 4'd8,
    S_WAIT_IDLE  = 4'd9,
    S_SKIP       = 4'd10;

  logic [3:0]  st;
  logic [7:0]  cur_op;
  logic [15:0] rem_words;
  logic [11:0] csr_a_q;
  logic [31:0] csr_d_q;
  logic [7:0]  idle_mask;
  logic        need_word;
  assign need_word = (fb_rd == fb_cnt);
  logic        rst_pend;      // CP_CTRL rst_ptrs waiting for an in-flight PSRAM burst / internal CSR write

  // rst_ptrs takes effect on the first cycle with no PSRAM burst or internal CSR write in flight, so the
  // client_mux slot and csr_arb transaction always complete before the FSM is reset.
  logic rst_wr, in_flight, rst_now;
  assign rst_wr    = csr_wr && (csr_addr == crac_pkg::CSR_CP_CTRL) && csr_wdata[1];
  assign in_flight = (st == S_FETCH_REQ) || (st == S_FETCH_DATA) || (st == S_CSR_REQ) || (st == S_CSR_WAIT);
  assign rst_now   = (rst_wr || rst_pend) && !in_flight;

  // FENCE sets irq_status[0] on the same edge that updates CP_FENCE, so a host that sees the new fence
  // value and acknowledges the interrupt (W1C) cannot have the bit set again a cycle later.
  logic fence_now;
  assign fence_now = !rst_now && (st == S_PAY_DATA) && !need_word && (cur_op == OP_FENCE);

  assign cp_busy   = (st != S_IDLE) || (fb_rd != fb_cnt) || (en && (rb_rptr != rb_wptr));
  assign irq_ext   = |(irq_status & irq_en);
  assign m_csr_req = (st == S_CSR_REQ);
  assign m_csr_we  = 1'b1;
  assign m_csr_addr  = csr_a_q;
  assign m_csr_wdata = csr_d_q;
  assign m_req_valid = (st == S_FETCH_REQ);
  assign m_req_addr  = rb_base + {9'd0, rptr_m};
  assign m_req_len   = {2'd0, fetch_bytes} - 8'd1;


  logic [3:0] st_after_fetch;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      en <= 1'b0; err_f <= 1'b0;
      rb_base <= 25'h103_F000; rb_size_log2 <= 5'd12;
      rb_wptr <= 16'd0; rb_rptr <= 16'd0;
      fence_val <= 32'd0; irq_status <= 5'd0; irq_en <= 5'd0;
      st <= S_IDLE; st_after_fetch <= S_HDR;
      cur_op <= 8'd0; rem_words <= 16'd0; csr_a_q <= 12'd0; csr_d_q <= 32'd0;
      idle_mask <= 8'd0; rst_pend <= 1'b0;
      rx_bcnt <= 5'd0; fb_cnt <= 4'd0; fb_rd <= 4'd0; fetch_bytes <= 6'd0;
      for (int i = 0; i < 8; i++) fbuf[i] <= 32'd0;
    end else begin
      irq_status <= irq_status | {ext_irq_evts, fence_now};

      // CSR writes (highest priority on registers)
      if (csr_wr) begin
        case (csr_addr)
          crac_pkg::CSR_CP_CTRL: begin
            en <= csr_wdata[0];
            if (csr_wdata[1]) rb_wptr <= 16'd0;
          end
          crac_pkg::CSR_CP_RB_BASE:     rb_base <= csr_wdata[24:0];
          crac_pkg::CSR_CP_RB_SIZE:     rb_size_log2 <= (csr_wdata[4:0] < 5'd6) ? 5'd6 : ((csr_wdata[4:0] > 5'd15) ? 5'd15 : csr_wdata[4:0]);
          crac_pkg::CSR_CP_RB_WPTR:     rb_wptr <= {csr_wdata[15:2], 2'b00};
          crac_pkg::CSR_IRQ_EXT_STATUS: irq_status <= (irq_status & ~csr_wdata[4:0]) | {ext_irq_evts, fence_now};
          crac_pkg::CSR_IRQ_EXT_EN:     irq_en <= csr_wdata[4:0];
          default: ;
        endcase
      end

      if (rst_wr && in_flight) rst_pend <= 1'b1;
      if (rst_now) begin
        rst_pend <= 1'b0;
        rb_rptr  <= 16'd0;
        fb_cnt   <= 4'd0;  fb_rd <= 4'd0;
        err_f    <= 1'b0;  st    <= S_IDLE;
      end

      // Command FSM (suppressed on the cycle rst_ptrs takes effect)
      if (!rst_now) begin
        case (st)
          S_IDLE: begin
            if (en) begin
              if (!need_word) begin
                st <= S_HDR;
              end else if (avail_b >= 16'd4) begin
                fetch_bytes    <= {burst_b[5:2], 2'b00};
                st_after_fetch <= S_HDR;
                st             <= S_FETCH_REQ;
              end
            end
          end

          S_FETCH_REQ: begin
            if (m_req_ready) begin
              rx_bcnt <= 5'd0;
              st      <= S_FETCH_DATA;
            end
          end

          S_FETCH_DATA: begin
            if (m_rvalid) begin
              fbuf[rx_bcnt[4:2]][rx_bcnt[1:0] * 8 +: 8] <= m_rdata;
              rx_bcnt <= rx_bcnt + 5'd1;
            end
            if (m_done) begin
              rb_rptr <= rb_rptr + {10'd0, fetch_bytes};
              fb_cnt  <= fetch_bytes[5:2];
              fb_rd   <= 4'd0;
              st      <= st_after_fetch;
            end
          end

          S_HDR: begin
            if (need_word) begin
              if (avail_b >= 16'd4) begin
                fetch_bytes    <= {burst_b[5:2], 2'b00};
                st_after_fetch <= S_HDR;
                st             <= S_FETCH_REQ;
              end else begin
                st <= S_IDLE;
              end
            end else begin
              cur_op    <= fbuf[fb_rd[2:0]][7:0];
              rem_words <= fbuf[fb_rd[2:0]][31:16];
              fb_rd     <= fb_rd + 4'd1;
              case (fbuf[fb_rd[2:0]][7:0])
                OP_NOP:        st <= (fbuf[fb_rd[2:0]][31:16] == 16'd0) ? S_IDLE : S_SKIP;
                OP_SET_REG:    st <= (fbuf[fb_rd[2:0]][31:16] >= 16'd2) ? S_PAY_ADDR : S_SKIP;
                OP_PUSH_WORDS: st <= (fbuf[fb_rd[2:0]][31:16] == 16'd0) ? S_IDLE : S_PAY_DATA;
                OP_WAIT_VSYNC: st <= S_WAIT_VSYNC;   // payload words (none defined) skipped after
                OP_WAIT_IDLE:  st <= (fbuf[fb_rd[2:0]][31:16] >= 16'd1) ? S_PAY_DATA : S_IDLE;
                OP_FENCE:      st <= (fbuf[fb_rd[2:0]][31:16] >= 16'd1) ? S_PAY_DATA : S_IDLE;
                OP_SWAP: begin
                  csr_a_q <= crac_pkg::CSR_RASTER_PUSH;
                  csr_d_q <= 32'h2000_0001;
                  st      <= S_CSR_REQ;
                end
                default: begin
                  err_f <= 1'b1;
                  st    <= (fbuf[fb_rd[2:0]][31:16] == 16'd0) ? S_IDLE : S_SKIP;
                end
              endcase
            end
          end

          S_PAY_ADDR: begin
            if (need_word) begin
              if (avail_b >= 16'd4) begin
                fetch_bytes    <= {burst_b[5:2], 2'b00};
                st_after_fetch <= S_PAY_ADDR;
                st             <= S_FETCH_REQ;
              end
            end else begin
              csr_a_q   <= fbuf[fb_rd[2:0]][11:0];
              fb_rd     <= fb_rd + 4'd1;
              rem_words <= rem_words - 16'd1;
              st        <= S_PAY_DATA;
            end
          end

          S_PAY_DATA: begin
            if (need_word) begin
              if (avail_b >= 16'd4) begin
                fetch_bytes    <= {burst_b[5:2], 2'b00};
                st_after_fetch <= S_PAY_DATA;
                st             <= S_FETCH_REQ;
              end
            end else begin
              fb_rd     <= fb_rd + 4'd1;
              rem_words <= rem_words - 16'd1;
              case (cur_op)
                OP_SET_REG: begin
                  csr_d_q <= fbuf[fb_rd[2:0]];
                  st      <= S_CSR_REQ;
                end
                OP_PUSH_WORDS: begin
                  csr_a_q <= crac_pkg::CSR_RASTER_PUSH;
                  csr_d_q <= fbuf[fb_rd[2:0]];
                  st      <= S_CSR_REQ;
                end
                OP_WAIT_IDLE: begin
                  idle_mask <= fbuf[fb_rd[2:0]][7:0];
                  st        <= S_WAIT_IDLE;
                end
                OP_FENCE: begin
                  fence_val <= fbuf[fb_rd[2:0]];
                  st        <= (rem_words != 16'd1) ? S_SKIP : S_IDLE;
                end
                default: st <= S_IDLE;
              endcase
            end
          end

          S_CSR_REQ: begin
            if (m_csr_gnt) st <= S_CSR_WAIT;
          end

          S_CSR_WAIT: begin
            if (m_csr_rvalid) begin
              if ((cur_op == OP_PUSH_WORDS) && (rem_words != 16'd0)) st <= S_PAY_DATA;
              else if (rem_words != 16'd0) st <= S_SKIP;
              else st <= S_IDLE;
            end
          end

          S_WAIT_VSYNC: begin
            if (evt_vsync) st <= (rem_words != 16'd0) ? S_SKIP : S_IDLE;
          end

          S_WAIT_IDLE: begin
            if ((busy_vec & idle_mask[5:0]) == 6'd0) st <= (rem_words != 16'd0) ? S_SKIP : S_IDLE;
          end

          S_SKIP: begin
            if (rem_words == 16'd0) begin
              st <= S_IDLE;
            end else if (need_word) begin
              if (avail_b >= 16'd4) begin
                fetch_bytes    <= {burst_b[5:2], 2'b00};
                st_after_fetch <= S_SKIP;
                st             <= S_FETCH_REQ;
              end
            end else begin
              fb_rd     <= fb_rd + 4'd1;
              rem_words <= rem_words - 16'd1;
            end
          end

          default: st <= S_IDLE;
        endcase
      end
    end
  end

  always @(*) begin
    csr_rdata = 32'd0;
    case (csr_addr)
      crac_pkg::CSR_CP_CTRL:        csr_rdata = {28'd0, err_f, cp_busy, 1'b0, en};
      crac_pkg::CSR_CP_RB_BASE:     csr_rdata = {7'd0, rb_base};
      crac_pkg::CSR_CP_RB_SIZE:     csr_rdata = {27'd0, rb_size_log2};
      crac_pkg::CSR_CP_RB_WPTR:     csr_rdata = {16'd0, rb_wptr};
      crac_pkg::CSR_CP_RB_RPTR:     csr_rdata = {16'd0, rb_rptr};
      crac_pkg::CSR_CP_FENCE:       csr_rdata = fence_val;
      crac_pkg::CSR_IRQ_EXT_STATUS: csr_rdata = {27'd0, irq_status};
      crac_pkg::CSR_IRQ_EXT_EN:     csr_rdata = {27'd0, irq_en};
      default:                      csr_rdata = 32'd0;
    endcase
  end

  logic unused;
  assign unused = ^{idle_mask[7:6], burst_b[15:6], burst_b[1:0], csr_wdata[31:25]};
endmodule
`default_nettype wire
