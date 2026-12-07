// compute_core.sv: 2D compute dispatcher + 16-bit scalar kernel core + 48x16b program store.
// Executes Mandelbrot (Q4.12) and Game of Life (LDG8/STG8) kernels bit-exact with model/cracmodel/compute.py.
// Additive CSRs 0x340..0x35C; gated by COMPUTE_EN in crac_core.sv. Yosys 0.33 compliant.
`default_nettype none
module compute_core #(
  parameter int PROG_DEPTH = 48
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
    S_EXEC  = 2'd1,
    S_LSU   = 2'd2,
    S_FLUSH = 2'd3;

  logic [1:0]  st;
  logic        done_f;
  logic [15:0] grid_w, grid_h;
  logic [24:0] base0, base1;
  logic [15:0] arg0, arg1, arg2, arg3;
  logic [5:0]  pidx;

  logic [15:0] prog [0:PROG_DEPTH-1];
  logic [15:0] r [0:7];
  logic [5:0]  pc;
  logic        pred;
  logic [15:0] tid_x, tid_y;

  // LSU signals
  logic        lsu_req_v, lsu_done;
  logic [1:0]  lsu_op;
  logic [24:0] lsu_addr;
  logic [7:0]  lsu_wdata, lsu_rdata;
  logic [2:0]  lsu_rd_q;

  compute_lsu u_lsu (
    .clk, .rst_n,
    .req_valid(lsu_req_v), .req_op(lsu_op), .req_addr(lsu_addr), .req_wdata(lsu_wdata),
    .op_done(lsu_done), .ld_data(lsu_rdata),
    .m_req_valid, .m_req_ready, .m_req_we, .m_req_addr, .m_req_len,
    .m_wdata, .m_wready, .m_rdata, .m_rvalid, .m_done
  );

  assign busy      = (st != S_IDLE);
  assign lsu_stall = (st == S_LSU) || (st == S_FLUSH);

  // CSR reads
  always @(*) begin
    case (csr_addr)
      crac_pkg::CSR_COMP_CTRL:  csr_rdata = {29'd0, done_f, busy, 1'b0};
      crac_pkg::CSR_COMP_GRID:  csr_rdata = {grid_h, grid_w};
      crac_pkg::CSR_COMP_BASE0: csr_rdata = {7'd0, base0};
      crac_pkg::CSR_COMP_BASE1: csr_rdata = {7'd0, base1};
      crac_pkg::CSR_COMP_ARG01: csr_rdata = {arg1, arg0};
      crac_pkg::CSR_COMP_ARG23: csr_rdata = {arg3, arg2};
      crac_pkg::CSR_COMP_PIDX:  csr_rdata = {26'd0, pidx};
      default:                  csr_rdata = 32'd0;
    endcase
  end

  // Decode current instruction
  logic [15:0] ins;
  logic [3:0]  op;
  logic [2:0]  rd, ra, rb, sub;
  assign ins = (pc < PROG_DEPTH[5:0]) ? prog[pc] : 16'hF000;
  assign op  = ins[15:12];
  assign rd  = ins[11:9];
  assign ra  = ins[8:6];
  assign rb  = ins[5:3];
  assign sub = ins[2:0];

  logic [15:0] va, vb, alu_out, mul_out;
  logic signed [31:0] mul_prod;
  logic        cmp_out, br_take;
  logic [15:0] simm6, simm9;

  assign va    = r[ra];
  assign vb    = r[rb];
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

  assign br_take = (ra == 3'd0) || ((ra == 3'd1) && pred) || ((ra == 3'd2) && !pred);

  // Drive registered 1-cycle strobe lsu_go into compute_lsu
  logic [24:0] eff_addr;
  assign eff_addr = (sub[0] ? base1 : base0) + {9'd0, va};

  logic        lsu_go;
  logic [1:0]  lsu_op_q;
  logic [24:0] lsu_addr_q;
  logic [7:0]  lsu_wdata_q;
  assign lsu_req_v = lsu_go;
  assign lsu_op    = lsu_op_q;
  assign lsu_addr  = lsu_addr_q;
  assign lsu_wdata = lsu_wdata_q;

  logic last_x, last_y;
  assign last_x = (tid_x + 16'd1 >= grid_w);
  assign last_y = (tid_y + 16'd1 >= grid_h);

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st          <= S_IDLE;
      done_f      <= 1'b0;
      done_evt    <= 1'b0;
      grid_w      <= 16'd1;
      grid_h      <= 16'd1;
      base0       <= 25'd0;
      base1       <= 25'd0;
      arg0        <= 16'd0; arg1 <= 16'd0; arg2 <= 16'd0; arg3 <= 16'd0;
      pidx        <= 6'd0;
      pc          <= 6'd0;
      pred        <= 1'b0;
      tid_x       <= 16'd0; tid_y <= 16'd0;
      lsu_go      <= 1'b0;
      lsu_op_q    <= 2'd0; lsu_addr_q <= 25'd0; lsu_wdata_q <= 8'd0; lsu_rd_q <= 3'd0;
      for (int i = 0; i < 8; i++) r[i] <= 16'd0;
      for (int i = 0; i < PROG_DEPTH; i++) prog[i] <= 16'hF000;
    end else begin
      done_evt <= 1'b0;
      lsu_go   <= 1'b0;

      // CSR writes
      if (csr_wr) begin
        case (csr_addr)
          crac_pkg::CSR_COMP_CTRL: begin
            if (csr_wdata[2]) done_f <= 1'b0;
            if (!busy && csr_wdata[0]) begin
              if ((grid_w == 16'd0) || (grid_h == 16'd0)) begin
                done_f   <= 1'b1;
                done_evt <= 1'b1;
              end else begin
                tid_x <= 16'd0; tid_y <= 16'd0;
                pc    <= 6'd0;  pred  <= 1'b0;
                r[0]  <= 16'd0; r[1]  <= 16'd0; r[2] <= grid_w; r[3] <= grid_h;
                r[4]  <= arg0;  r[5]  <= arg1;  r[6] <= arg2;   r[7] <= arg3;
                st    <= S_EXEC;
              end
            end
          end
          crac_pkg::CSR_COMP_GRID:  if (!busy) begin grid_w <= csr_wdata[15:0]; grid_h <= csr_wdata[31:16]; end
          crac_pkg::CSR_COMP_BASE0: if (!busy) base0 <= csr_wdata[24:0];
          crac_pkg::CSR_COMP_BASE1: if (!busy) base1 <= csr_wdata[24:0];
          crac_pkg::CSR_COMP_ARG01: if (!busy) begin arg0 <= csr_wdata[15:0]; arg1 <= csr_wdata[31:16]; end
          crac_pkg::CSR_COMP_ARG23: if (!busy) begin arg2 <= csr_wdata[15:0]; arg3 <= csr_wdata[31:16]; end
          crac_pkg::CSR_COMP_PIDX:  pidx <= csr_wdata[5:0];
          crac_pkg::CSR_COMP_PDATA: begin
            if (pidx < PROG_DEPTH[5:0]) prog[pidx] <= csr_wdata[15:0];
            pidx <= pidx + 6'd1;
          end
          default: ;
        endcase
      end

      // Execution FSM
      case (st)
        S_EXEC: begin
          case (op)
            4'h0: begin r[rd] <= alu_out; pc <= pc + 6'd1; end
            4'h1: begin r[rd] <= va + simm6; pc <= pc + 6'd1; end
            4'h2: begin r[rd] <= simm9; pc <= pc + 6'd1; end
            4'h3: begin r[rd] <= {ins[7:0], r[rd][7:0]}; pc <= pc + 6'd1; end
            4'h4: begin r[rd] <= mul_out; pc <= pc + 6'd1; end
            4'h5: begin pred  <= cmp_out; pc <= pc + 6'd1; end
            4'h6: begin pc    <= br_take ? ins[5:0] : (pc + 6'd1); end
            4'h7: begin // LDG8
              lsu_go     <= 1'b1;
              lsu_op_q   <= 2'd0;
              lsu_addr_q <= eff_addr;
              lsu_rd_q   <= rd;
              st         <= S_LSU;
            end
            4'h8: begin // STG8
              lsu_go      <= 1'b1;
              lsu_op_q    <= 2'd1;
              lsu_addr_q  <= eff_addr;
              lsu_wdata_q <= vb[7:0];
              st          <= S_LSU;
            end
            4'hF: begin // EXIT thread -> next (tid_x, tid_y) or flush
              if (last_x && last_y) begin
                lsu_go   <= 1'b1;
                lsu_op_q <= 2'd2;
                st       <= S_FLUSH;
              end else begin
                pc   <= 6'd0;
                pred <= 1'b0;
                if (last_x) begin
                  tid_x <= 16'd0;
                  tid_y <= tid_y + 16'd1;
                  r[0]  <= 16'd0;
                  r[1]  <= tid_y + 16'd1;
                end else begin
                  tid_x <= tid_x + 16'd1;
                  r[0]  <= tid_x + 16'd1;
                  r[1]  <= tid_y;
                end
                r[2] <= grid_w; r[3] <= grid_h;
                r[4] <= arg0;   r[5] <= arg1; r[6] <= arg2; r[7] <= arg3;
              end
            end
            default: pc <= pc + 6'd1;
          endcase
        end

        S_LSU: begin
          if (lsu_done) begin
            if (lsu_op_q == 2'd0) r[lsu_rd_q] <= {8'd0, lsu_rdata};
            pc <= pc + 6'd1;
            st <= S_EXEC;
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
  assign unused_comp = ^{mul_prod[31:28]};
endmodule
`default_nettype wire
