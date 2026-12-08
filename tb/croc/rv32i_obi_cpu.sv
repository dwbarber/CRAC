// rv32i_obi_cpu.sv: compact multi-cycle RV32I OBI-master CPU harness for testing
// Croc user_domain firmware over the real OBI subordinate bridge (tb/croc only).
`timescale 1ns/1ps
`default_nettype none
module rv32i_obi_cpu #(
  parameter logic [31:0] RESET_PC   = 32'h1000_0000,
  parameter string       INIT_HEX   = "boot_ring.hex",
  parameter int          SRAM_WORDS = 1024,    // power of two; SRAM at RESET_PC, status words at the top
  parameter logic [31:0] SRAM_INIT  = 32'd0    // pre-fill value before $readmemh (nonzero tests .bss clear)
) (
  input  wire logic        clk,
  input  wire logic        rst_n,
  output logic             obi_req,
  input  wire logic        obi_gnt,
  output logic             obi_we,
  output logic [3:0]       obi_be,
  output logic [31:0]      obi_addr,
  output logic [31:0]      obi_wdata,
  output logic [3:0]       obi_aid,
  input  wire logic        obi_rvalid,
  input  wire logic [31:0] obi_rdata,
  input  wire logic [3:0]  obi_rid,
  input  wire logic        obi_err,
  output logic [31:0]      sentinel
);
  localparam int SAW = $clog2(SRAM_WORDS);
  logic [31:0] sram [0:SRAM_WORDS-1];
  logic [31:0] regs [0:31];
  logic [31:0] pc, ir;
  logic [3:0]  aid_cnt;

  initial begin
    for (int i = 0; i < SRAM_WORDS; i++) sram[i] = SRAM_INIT;
    $readmemh(INIT_HEX, sram);
  end
  assign sentinel = sram[SRAM_WORDS-2]; // 0x1000_0FF8 for 4 KiB

  // Decode fields
  logic [6:0]  op;
  logic [2:0]  f3;
  logic [6:0]  f7;
  logic [4:0]  rd, rs1, rs2;
  assign op  = ir[6:0];
  assign rd  = ir[11:7];
  assign f3  = ir[14:12];
  assign rs1 = ir[19:15];
  assign rs2 = ir[24:20];
  assign f7  = ir[31:25];

  logic [31:0] imm_i, imm_s, imm_b, imm_u, imm_j;
  assign imm_i = {{20{ir[31]}}, ir[31:20]};
  assign imm_s = {{20{ir[31]}}, ir[31:25], ir[11:7]};
  assign imm_b = {{19{ir[31]}}, ir[31], ir[7], ir[30:25], ir[11:8], 1'b0};
  assign imm_u = {ir[31:12], 12'd0};
  assign imm_j = {{11{ir[31]}}, ir[31], ir[19:12], ir[20], ir[30:21], 1'b0};

  logic [31:0] rv1, rv2;
  assign rv1 = (rs1 == 5'd0) ? 32'd0 : regs[rs1];
  assign rv2 = (rs2 == 5'd0) ? 32'd0 : regs[rs2];

  logic [31:0] alu_b, alu_res, sra_res;
  logic        is_imm_op;
  assign is_imm_op = (op == 7'b0010011);
  assign alu_b = is_imm_op ? imm_i : rv2;
  // Separate assign: inside the ?: below the unsigned operand would make >>> a logical shift.
  assign sra_res = $signed(rv1) >>> alu_b[4:0];
  always @(*) begin
    case (f3)
      3'b000: alu_res = (!is_imm_op && f7[5]) ? (rv1 - alu_b) : (rv1 + alu_b);
      3'b001: alu_res = rv1 << alu_b[4:0];
      3'b010: alu_res = ($signed(rv1) < $signed(alu_b)) ? 32'd1 : 32'd0;
      3'b011: alu_res = (rv1 < alu_b) ? 32'd1 : 32'd0;
      3'b100: alu_res = rv1 ^ alu_b;
      3'b101: alu_res = f7[5] ? sra_res : (rv1 >> alu_b[4:0]);
      3'b110: alu_res = rv1 | alu_b;
      3'b111: alu_res = rv1 & alu_b;
    endcase
  end

  logic br_take;
  always @(*) begin
    case (f3)
      3'b000: br_take = (rv1 == rv2);
      3'b001: br_take = (rv1 != rv2);
      3'b100: br_take = ($signed(rv1) <  $signed(rv2));
      3'b101: br_take = ($signed(rv1) >= $signed(rv2));
      3'b110: br_take = (rv1 <  rv2);
      3'b111: br_take = (rv1 >= rv2);
      default: br_take = 1'b0;
    endcase
  end

  localparam logic [1:0]
    S_FETCH    = 2'd0,
    S_EXEC     = 2'd1,
    S_OBI_REQ  = 2'd2,
    S_OBI_WAIT = 2'd3;
  logic [1:0]  st;
  logic        mem_is_load;
  logic [2:0]  mem_f3;
  logic [1:0]  mem_off;
  logic [4:0]  mem_rd;
  logic [31:0] eff_addr, ld_word;
  logic        in_sram;
  assign in_sram = ((eff_addr - RESET_PC) >> (SAW + 2)) == 32'd0;

  function automatic logic [31:0] fmt_load(input logic [31:0] w, input logic [2:0] lf3, input logic [1:0] loff);
    logic [7:0]  b;
    logic [15:0] h;
    begin
      b = w[loff*8 +: 8];
      h = loff[1] ? w[31:16] : w[15:0];
      case (lf3)
        3'b000: fmt_load = {{24{b[7]}}, b};
        3'b001: fmt_load = {{16{h[15]}}, h};
        3'b010: fmt_load = w;
        3'b100: fmt_load = {24'd0, b};
        3'b101: fmt_load = {16'd0, h};
        default: fmt_load = w;
      endcase
    end
  endfunction

  logic [3:0] st_be;
  logic [31:0] st_wdata;
  always @(*) begin
    eff_addr = (op == 7'b0100011) ? (rv1 + imm_s) : (rv1 + imm_i);
    case (f3[1:0])
      2'b00: begin st_be = 4'b0001 << eff_addr[1:0]; st_wdata = {4{rv2[7:0]}}; end
      2'b01: begin st_be = eff_addr[1] ? 4'b1100 : 4'b0011; st_wdata = {2{rv2[15:0]}}; end
      default: begin st_be = 4'b1111; st_wdata = rv2; end
    endcase
  end

  assign obi_req = (st == S_OBI_REQ);

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st <= S_FETCH; pc <= RESET_PC; ir <= 32'h0000_0013;
      aid_cnt <= 4'd0;
      obi_we <= 1'b0; obi_be <= 4'hF; obi_addr <= 32'd0; obi_wdata <= 32'd0; obi_aid <= 4'd0;
      mem_is_load <= 1'b0; mem_f3 <= 3'd0; mem_off <= 2'd0; mem_rd <= 5'd0;
      for (int i = 0; i < 32; i++) regs[i] <= 32'd0;
    end else begin
      regs[0] <= 32'd0;
      case (st)
        S_FETCH: begin
          ir <= sram[pc[SAW+1:2]];
          st <= S_EXEC;
        end
        S_EXEC: begin
          case (op)
            7'b0110111: begin if (rd != 0) regs[rd] <= imm_u; pc <= pc + 32'd4; st <= S_FETCH; end
            7'b0010111: begin if (rd != 0) regs[rd] <= pc + imm_u; pc <= pc + 32'd4; st <= S_FETCH; end
            7'b1101111: begin if (rd != 0) regs[rd] <= pc + 32'd4; pc <= pc + imm_j; st <= S_FETCH; end
            7'b1100111: begin if (rd != 0) regs[rd] <= pc + 32'd4; pc <= (rv1 + imm_i) & ~32'd1; st <= S_FETCH; end
            7'b1100011: begin pc <= br_take ? (pc + imm_b) : (pc + 32'd4); st <= S_FETCH; end
            7'b0010011, 7'b0110011: begin
              if (rd != 0) regs[rd] <= alu_res;
              pc <= pc + 32'd4; st <= S_FETCH;
            end
            7'b0000011: begin // LOAD
              if (in_sram) begin
                ld_word = sram[eff_addr[SAW+1:2]];
                if (rd != 0) regs[rd] <= fmt_load(ld_word, f3, eff_addr[1:0]);
                pc <= pc + 32'd4; st <= S_FETCH;
              end else begin
                obi_we <= 1'b0; obi_be <= 4'hF; obi_addr <= eff_addr; obi_wdata <= 32'd0;
                obi_aid <= aid_cnt; aid_cnt <= aid_cnt + 4'd1;
                mem_is_load <= 1'b1; mem_f3 <= f3; mem_off <= eff_addr[1:0]; mem_rd <= rd;
                st <= S_OBI_REQ;
              end
            end
            7'b0100011: begin // STORE
              if (in_sram) begin
                for (int b = 0; b < 4; b++)
                  if (st_be[b]) sram[eff_addr[SAW+1:2]][b*8 +: 8] <= st_wdata[b*8 +: 8];
                pc <= pc + 32'd4; st <= S_FETCH;
              end else begin
                obi_we <= 1'b1; obi_be <= st_be; obi_addr <= eff_addr; obi_wdata <= st_wdata;
                obi_aid <= aid_cnt; aid_cnt <= aid_cnt + 4'd1;
                mem_is_load <= 1'b0;
                st <= S_OBI_REQ;
              end
            end
            default: begin pc <= pc + 32'd4; st <= S_FETCH; end
          endcase
        end
        S_OBI_REQ: begin
          if (obi_gnt) st <= S_OBI_WAIT;
        end
        S_OBI_WAIT: begin
          if (obi_rvalid) begin
            if (mem_is_load && (mem_rd != 0))
              regs[mem_rd] <= fmt_load(obi_rdata, mem_f3, mem_off);
            pc <= pc + 32'd4;
            st <= S_FETCH;
          end
        end
      endcase
    end
  end
  logic unused_cpu;
  assign unused_cpu = ^{obi_rid, obi_err};
endmodule
`default_nettype wire
