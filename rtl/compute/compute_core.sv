// compute_core.sv: 2D compute dispatcher + 16-bit scalar kernel core + 48x16b program store.
// Optional MT_EN=1 (addon/15-shader-mt): 2 hardware thread contexts hiding PSRAM LDG8/STG8
// latency in compute mode (runtime selectable via CSR_COMP_CTRL[3]).
// Additive CSRs 0x340..0x35C; gated by COMPUTE_EN in crac_core.sv. Yosys 0.33 compliant.
`default_nettype none
module compute_core #(
  parameter int PROG_DEPTH = 48,
  parameter bit MT_EN      = 1'b0
) (
  input  wire logic        clk,
  input  wire logic        rst_n,

  // CSR interface (0x340..0x35C)
  input  wire logic        csr_wr,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,

  // Status / perf / IRQ
  output logic             busy,
  output logic             lsu_stall,
  output logic             done_evt,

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
  localparam logic [1:0]
    S_IDLE  = 2'd0,
    S_RUN   = 2'd1,
    S_FLUSH = 2'd2;

  logic [1:0]  st;
  logic        done_f, mt_en_reg;
  logic [15:0] grid_w, grid_h;
  logic [24:0] base0, base1;
  logic [15:0] arg0, arg1, arg2, arg3;
  logic [5:0]  pidx;

  logic [15:0] prog [0:PROG_DEPTH-1];

  // 2D work dispatcher cursor
  logic [15:0] next_x, next_y;
  logic        disp_done;

  // Thread context 0 (always present)
  logic        t0_valid, t0_wait;
  logic [5:0]  t0_pc;
  logic        t0_pred;
  logic [15:0] r0 [0:7];

  // Thread context 1 (synthesized only when MT_EN == 1)
  logic        t1_valid, t1_wait;
  logic [5:0]  t1_pc;
  logic        t1_pred;
  logic [15:0] r1 [0:7];

  logic        pref_t; // preferred thread slot (toggles on LSU launch)

  // Shared LSU signals
  logic        lsu_go, lsu_busy, lsu_owner, lsu_done;
  logic [1:0]  lsu_op_q;
  logic [24:0] lsu_addr_q;
  logic [7:0]  lsu_wdata_q, lsu_rdata;
  logic [2:0]  lsu_rd_q;

  compute_lsu u_lsu (
    .clk, .rst_n,
    .req_valid(lsu_go), .req_op(lsu_op_q), .req_addr(lsu_addr_q), .req_wdata(lsu_wdata_q),
    .op_done(lsu_done), .ld_data(lsu_rdata),
    .m_req_valid, .m_req_ready, .m_req_we, .m_req_addr, .m_req_len,
    .m_wdata, .m_wready, .m_rdata, .m_rvalid, .m_done
  );

  // Thread runnability
  logic run0, run1, any_run, exec_t;
  assign run0    = t0_valid && !t0_wait;
  assign run1    = MT_EN && t1_valid && !t1_wait;
  assign any_run = run0 || run1;
  assign exec_t  = (MT_EN && run1 && (!run0 || pref_t)) ? 1'b1 : 1'b0;

  assign busy      = (st != S_IDLE);

  // CSR reads
  always @(*) begin
    case (csr_addr)
      crac_pkg::CSR_COMP_CTRL:  csr_rdata = {28'd0, (MT_EN ? mt_en_reg : 1'b0), done_f, busy, 1'b0};
      crac_pkg::CSR_COMP_GRID:  csr_rdata = {grid_h, grid_w};
      crac_pkg::CSR_COMP_BASE0: csr_rdata = {7'd0, base0};
      crac_pkg::CSR_COMP_BASE1: csr_rdata = {7'd0, base1};
      crac_pkg::CSR_COMP_ARG01: csr_rdata = {arg1, arg0};
      crac_pkg::CSR_COMP_ARG23: csr_rdata = {arg3, arg2};
      crac_pkg::CSR_COMP_PIDX:  csr_rdata = {26'd0, pidx};
      default:                  csr_rdata = 32'd0;
    endcase
  end

  // Active thread decode
  logic [5:0]  cur_pc;
  logic        cur_pred;
  assign cur_pc   = exec_t ? t1_pc   : t0_pc;
  assign cur_pred = exec_t ? t1_pred : t0_pred;

  logic [15:0] ins;
  logic [3:0]  op;
  logic [2:0]  rd, ra, rb, sub;
  assign ins = (cur_pc < PROG_DEPTH[5:0]) ? prog[cur_pc] : 16'hF000;
  assign op  = ins[15:12];
  assign rd  = ins[11:9];
  assign ra  = ins[8:6];
  assign rb  = ins[5:3];
  assign sub = ins[2:0];

  logic [15:0] va, vb, vr, alu_out, mul_out;
  logic signed [31:0] mul_prod;
  logic        cmp_out, br_take;
  logic [15:0] simm6, simm9;

  assign va    = exec_t ? r1[ra] : r0[ra];
  assign vb    = exec_t ? r1[rb] : r0[rb];
  assign vr    = exec_t ? r1[rd] : r0[rd];
  assign simm6 = {{10{ins[5]}}, ins[5:0]};
  assign simm9 = {{7{ins[8]}},  ins[8:0]};

  always @(*) begin
    case (sub)
      3'd0: alu_out = va + vb;
      3'd1: alu_out = va - vb;
      3'd2: alu_out = va & vb;
      3'd3: alu_out = va | vb;
      3'd4: alu_out = va ^ vb;
      3'd5: alu_out = va << vb[3:0];
      3'd6: alu_out = va >> vb[3:0];
      default: alu_out = $signed(va) >>> vb[3:0];
    endcase
  end

  assign mul_prod = $signed(va) * $signed(vb);
  assign mul_out  = sub[0] ? mul_prod[27:12] : mul_prod[15:0];

  always @(*) begin
    case (sub)
      3'd0: cmp_out = (va == vb);
      3'd1: cmp_out = (va != vb);
      3'd2: cmp_out = ($signed(va) <  $signed(vb));
      3'd3: cmp_out = ($signed(va) >= $signed(vb));
      3'd4: cmp_out = (va <  vb);
      default: cmp_out = (va >= vb);
    endcase
  end

  assign br_take = (ra == 3'd0) || ((ra == 3'd1) && cur_pred) || ((ra == 3'd2) && !cur_pred);

  logic [24:0] eff_addr;
  assign eff_addr = (sub[0] ? base1 : base0) + {9'd0, va};

  logic last_x, last_y;
  assign last_x = (next_x + 16'd1 >= grid_w);
  assign last_y = (next_y + 16'd1 >= grid_h);

  logic is_mem_op;
  assign is_mem_op = (op == 4'h7) || (op == 4'h8);
  assign lsu_stall = (st == S_FLUSH) || ((st == S_RUN) && (!any_run || (is_mem_op && lsu_busy)));

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st          <= S_IDLE;
      done_f      <= 1'b0;
      done_evt    <= 1'b0;
      mt_en_reg   <= 1'b0;
      grid_w      <= 16'd1; grid_h <= 16'd1;
      base0       <= 25'd0; base1  <= 25'd0;
      arg0        <= 16'd0; arg1 <= 16'd0; arg2 <= 16'd0; arg3 <= 16'd0;
      pidx        <= 6'd0;
      next_x      <= 16'd0; next_y <= 16'd0; disp_done <= 1'b1;
      t0_valid    <= 1'b0; t0_wait <= 1'b0; t0_pc <= 6'd0; t0_pred <= 1'b0;
      t1_valid    <= 1'b0; t1_wait <= 1'b0; t1_pc <= 6'd0; t1_pred <= 1'b0;
      pref_t      <= 1'b0;
      lsu_go      <= 1'b0; lsu_busy <= 1'b0; lsu_owner <= 1'b0;
      lsu_op_q    <= 2'd0; lsu_addr_q <= 25'd0; lsu_wdata_q <= 8'd0; lsu_rd_q <= 3'd0;
      for (int i = 0; i < 8; i++) begin r0[i] <= 16'd0; r1[i] <= 16'd0; end
      for (int i = 0; i < PROG_DEPTH; i++) prog[i] <= 16'hF000;
    end else begin
      done_evt <= 1'b0;
      lsu_go   <= 1'b0;

      // CSR writes
      if (csr_wr) begin
        case (csr_addr)
          crac_pkg::CSR_COMP_CTRL: begin
            if (csr_wdata[2]) done_f <= 1'b0;
            if (!busy) begin
              if (MT_EN) mt_en_reg <= csr_wdata[3];
              if (csr_wdata[0]) begin
                if ((grid_w == 16'd0) || (grid_h == 16'd0)) begin
                  done_f   <= 1'b1;
                  done_evt <= 1'b1;
                end else begin
                  next_x    <= 16'd0;
                  next_y    <= 16'd0;
                  disp_done <= 1'b0;
                  t0_valid  <= 1'b0; t0_wait <= 1'b0;
                  t1_valid  <= 1'b0; t1_wait <= 1'b0;
                  pref_t    <= 1'b0;
                  lsu_busy  <= 1'b0;
                  st        <= S_RUN;
                end
              end
            end
          end
          crac_pkg::CSR_COMP_GRID:  if (!busy) begin grid_w <= csr_wdata[15:0]; grid_h <= csr_wdata[31:16]; end
          crac_pkg::CSR_COMP_BASE0: if (!busy) base0 <= csr_wdata[24:0];
          crac_pkg::CSR_COMP_BASE1: if (!busy) base1 <= csr_wdata[24:0];
          crac_pkg::CSR_COMP_ARG01: if (!busy) begin arg0 <= csr_wdata[15:0]; arg1 <= csr_wdata[31:16]; end
          crac_pkg::CSR_COMP_ARG23: if (!busy) begin arg2 <= csr_wdata[15:0]; arg3 <= csr_wdata[31:16]; end
          crac_pkg::CSR_COMP_PIDX:  if (!busy) pidx <= csr_wdata[5:0];
          crac_pkg::CSR_COMP_PDATA: if (!busy) begin      // the running kernel's program is read-only
            if (pidx < PROG_DEPTH[5:0]) prog[pidx] <= csr_wdata[15:0];
            pidx <= pidx + 6'd1;
          end
          default: ;
        endcase
      end

      case (st)
        S_RUN: begin
          // 1. Handle LSU completion
          if (lsu_busy && lsu_done) begin
            lsu_busy <= 1'b0;
            if (!lsu_owner) begin
              if (lsu_op_q == 2'd0) r0[lsu_rd_q] <= {8'd0, lsu_rdata};
              t0_pc   <= t0_pc + 6'd1;
              t0_wait <= 1'b0;
            end else if (MT_EN) begin
              if (lsu_op_q == 2'd0) r1[lsu_rd_q] <= {8'd0, lsu_rdata};
              t1_pc   <= t1_pc + 6'd1;
              t1_wait <= 1'b0;
            end
          end

          // 2. Dispatch a new thread into an empty slot (max 1 per cycle)
          if (!disp_done && !t0_valid) begin
            t0_valid <= 1'b1; t0_wait <= 1'b0; t0_pc <= 6'd0; t0_pred <= 1'b0;
            r0[0] <= next_x; r0[1] <= next_y; r0[2] <= grid_w; r0[3] <= grid_h;
            r0[4] <= arg0;   r0[5] <= arg1;   r0[6] <= arg2;   r0[7] <= arg3;
            if (last_x && last_y) disp_done <= 1'b1;
            else if (last_x) begin next_x <= 16'd0; next_y <= next_y + 16'd1; end
            else next_x <= next_x + 16'd1;
          end else if (MT_EN && mt_en_reg && !disp_done && !t1_valid) begin
            t1_valid <= 1'b1; t1_wait <= 1'b0; t1_pc <= 6'd0; t1_pred <= 1'b0;
            r1[0] <= next_x; r1[1] <= next_y; r1[2] <= grid_w; r1[3] <= grid_h;
            r1[4] <= arg0;   r1[5] <= arg1;   r1[6] <= arg2;   r1[7] <= arg3;
            if (last_x && last_y) disp_done <= 1'b1;
            else if (last_x) begin next_x <= 16'd0; next_y <= next_y + 16'd1; end
            else next_x <= next_x + 16'd1;
          end

          // 3. Execute 1 instruction on selected runnable thread
          if (any_run) begin
            if (is_mem_op) begin
              if (!lsu_busy) begin
                lsu_go     <= 1'b1;
                lsu_busy   <= 1'b1;
                lsu_owner  <= exec_t;
                lsu_op_q   <= (op == 4'h7) ? 2'd0 : 2'd1;
                lsu_addr_q <= eff_addr;
                lsu_wdata_q <= vb[7:0];
                lsu_rd_q   <= rd;
                if (!exec_t) t0_wait <= 1'b1;
                else if (MT_EN) t1_wait <= 1'b1;
                if (MT_EN) pref_t <= ~exec_t;
              end
            end else if (!exec_t) begin
              case (op)
                4'h0: begin r0[rd] <= alu_out; t0_pc <= t0_pc + 6'd1; end
                4'h1: begin r0[rd] <= va + simm6; t0_pc <= t0_pc + 6'd1; end
                4'h2: begin r0[rd] <= simm9; t0_pc <= t0_pc + 6'd1; end
                4'h3: begin r0[rd] <= {ins[7:0], vr[7:0]}; t0_pc <= t0_pc + 6'd1; end
                4'h4: begin r0[rd] <= mul_out; t0_pc <= t0_pc + 6'd1; end
                4'h5: begin t0_pred <= cmp_out; t0_pc <= t0_pc + 6'd1; end
                4'h6: begin t0_pc <= br_take ? ins[5:0] : (t0_pc + 6'd1); end
                4'hF: begin t0_valid <= 1'b0; end
                default: t0_pc <= t0_pc + 6'd1;
              endcase
            end else if (MT_EN) begin
              case (op)
                4'h0: begin r1[rd] <= alu_out; t1_pc <= t1_pc + 6'd1; end
                4'h1: begin r1[rd] <= va + simm6; t1_pc <= t1_pc + 6'd1; end
                4'h2: begin r1[rd] <= simm9; t1_pc <= t1_pc + 6'd1; end
                4'h3: begin r1[rd] <= {ins[7:0], vr[7:0]}; t1_pc <= t1_pc + 6'd1; end
                4'h4: begin r1[rd] <= mul_out; t1_pc <= t1_pc + 6'd1; end
                4'h5: begin t1_pred <= cmp_out; t1_pc <= t1_pc + 6'd1; end
                4'h6: begin t1_pc <= br_take ? ins[5:0] : (t1_pc + 6'd1); end
                4'hF: begin t1_valid <= 1'b0; end
                default: t1_pc <= t1_pc + 6'd1;
              endcase
            end
          end

          // 4. All threads done and LSU idle -> flush write-combine buffer
          if (disp_done && !t0_valid && !(MT_EN && t1_valid) && !lsu_busy) begin
            lsu_go   <= 1'b1;
            lsu_op_q <= 2'd2;
            st       <= S_FLUSH;
          end
        end

        S_FLUSH: begin
          if (lsu_done) begin
            done_f   <= 1'b1;
            done_evt <= 1'b1;
            st       <= S_IDLE;
          end
        end

        default: ;
      endcase
    end
  end

  logic unused_comp;
  assign unused_comp = ^{mul_prod[31:28], vr[15:8]};
endmodule
`default_nettype wire
