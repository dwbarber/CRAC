// boot_fsm.sv: power-up flash loader (v1 single-object and v2 multi-object/textured images).
// Owns P2 and CSR master 0 until boot_done: validates 64 B header, loads palette/shader/table/models/textures,
// then configures CSRs and enables CTRL.run (or CTRL.test_pattern on header error).
`default_nettype none
module boot_fsm #(
  parameter bit          EN          = 1'b1,     // 0: boot_done right after mem_ready, no CSR writes
  parameter logic [24:0] IMG_BASE    = crac_mem_pkg::MEM_FLASH_BASE,
  parameter logic [24:0] DST_BASE    = crac_mem_pkg::TRI_DEFAULT,
  parameter logic [23:0] MAX_PAYLOAD = 24'h03_C000
) (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        mem_ready,
  output logic             boot_done,
  output logic [7:0]       status,
  // CSR master (OBI subset)
  output logic             csr_req,
  input  wire logic        csr_gnt,
  output logic             csr_we,
  output logic [11:0]      csr_addr,
  output logic [31:0]      csr_wdata,
  input  wire logic        csr_rvalid,
  // mem port (P2)
  output logic             req_valid,
  input  wire logic        req_ready,
  output logic             req_we,
  output logic [24:0]      req_addr,
  output logic [7:0]       req_len,
  output logic [7:0]       wdata,
  input  wire logic        wready,
  input  wire logic [7:0]  rdata,
  input  wire logic        rvalid,
  input  wire logic        mdone
);
  localparam logic [31:0] CTRL_RUN  = 32'h00FF_0035;   // CTRL reset value | run
  localparam logic [31:0] CTRL_GEOM = 32'h00FF_0435;   // | geom_en (CTRL[10])
  localparam logic [31:0] CTRL_BARS = 32'h00FF_003C;   // | test_pattern, run = 0

  typedef enum logic [4:0] {B_WAIT, B_HDR, B_PAL, B_PAL_RD, B_SHD, B_SHD_RD, B_SLEN,
                            B_TBL_RD, B_TBL_WR, B_COPY_RD, B_COPY_WR, B_TEX_RD, B_TEX_WR,
                            B_TBASE, B_OCTRL, B_NTRI, B_DIST, B_CTRL, B_DONE} bst_e;
  typedef enum logic [2:0] {M_IDLE, M_REQ, M_DATA, C_REQ, C_WAIT} mst_e;
  bst_e        bst;
  mst_e        mst;
  logic [31:0] w;                 // word buffer (little-endian)
  logic [3:0]  widx;              // header word index
  logic [1:0]  bi;                // byte index
  logic        geom, ver2;
  logic [11:0] ntri;
  logic [23:0] size, off;
  logic [15:0] cam_dist;
  logic [5:0]  slen;
  logic [7:0]  ntex;
  logic [3:0]  err;

  assign status  = {err, 3'd0, boot_done};
  assign req_len = 8'd3;
  assign wdata   = w[8*bi +: 8];
  assign csr_req = (mst == C_REQ);
  assign csr_we  = 1'b1;

  // header checks on word widx (w): 1 magic, 2 version (1 or 2), 3 payload too large,
  // 4 geometry triangle count (> 4095 / > payload) or v2 object count (0 / > 16)
  logic [3:0] hdr_err;
  always @(*) begin
    hdr_err = 4'd0;
    case (widx)
      4'd0: if (w != 32'h4341_5243) hdr_err = 4'd1;                   // "CRAC"
      4'd1: if (w[7:0] != 8'd1 && w[7:0] != 8'd2) hdr_err = 4'd2;
            else if (w[7:0] == 8'd1 && w[8] && w[31:28] != 4'd0) hdr_err = 4'd4;
            else if (w[7:0] == 8'd2 && (!w[8] || w[31:16] == 16'd0 || w[31:16] > 16'd16)) hdr_err = 4'd4;
      4'd2: if (w > {8'd0, MAX_PAYLOAD}) hdr_err = 4'd3;
            else if (!ver2 && geom && {7'd0, ntri, 5'd0} > w[23:0]) hdr_err = 4'd4;
      default: ;
    endcase
  end

  // start a word read / write / CSR write; 'mst' returns to M_IDLE when it is complete
  `define BOOT_MEM(we_, a) begin req_addr <= (a); req_we <= (we_); req_valid <= 1'b1; bi <= '0; mst <= M_REQ; end
  `define BOOT_CSR(a, d)   begin csr_addr <= (a); csr_wdata <= (d); mst <= C_REQ; end

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      bst <= B_WAIT; mst <= M_IDLE; w <= '0; widx <= '0; bi <= '0; geom <= 1'b0; ver2 <= 1'b0; ntri <= '0;
      size <= '0; off <= '0; cam_dist <= '0; slen <= '0; ntex <= '0; err <= '0; boot_done <= 1'b0;
      csr_addr <= '0; csr_wdata <= '0; req_valid <= 1'b0; req_we <= 1'b0; req_addr <= '0;
    end else begin
      // ---------------- memory / CSR micro-ops
      case (mst)
        M_REQ:  if (req_ready) begin req_valid <= 1'b0; mst <= M_DATA; end
        M_DATA: begin
          if (rvalid) begin w[8*bi +: 8] <= rdata; bi <= bi + 1'b1; end
          if (wready) bi <= bi + 1'b1;
          if (mdone) mst <= M_IDLE;
        end
        C_REQ:  if (csr_gnt) mst <= C_WAIT;
        C_WAIT: if (csr_rvalid) mst <= M_IDLE;
        default: ;
      endcase

      // ---------------- boot sequence (advances when the micro-op is idle)
      if (mst == M_IDLE)
        case (bst)
          B_WAIT: if (mem_ready) begin
            if (!EN) begin boot_done <= 1'b1; bst <= B_DONE; end
            else begin widx <= '0; `BOOT_MEM(1'b0, IMG_BASE); bst <= B_HDR; end
          end
          B_HDR: begin                                  // w = header word widx
            case (widx)
              4'd0: ;
              4'd1: begin ver2 <= (w[7:0] == 8'd2); geom <= w[8]; ntri <= w[27:16]; end
              4'd2: size <= w[23:0];
              default: begin
                cam_dist <= w[15:0];
                slen     <= (w[23:16] > 8'd32) ? 6'd32 : w[21:16];
                ntex     <= w[31:24];
              end
            endcase
            if (hdr_err != 4'd0) begin err <= hdr_err; bst <= B_CTRL; end          // -> colour bars
            else begin
              widx <= widx + 1'b1;
              `BOOT_MEM(1'b0, IMG_BASE + {19'd0, widx + 4'd1, 2'b00});
              if (widx == 4'd3) begin bi <= '0; bst <= B_PAL; end
            end
          end
          B_PAL: begin                                  // w = palette word widx-4, byte bi
            `BOOT_CSR(crac_pkg::CSR_PALETTE0 + {6'd0, widx[1:0], bi, 2'b00}, {26'd0, w[8*bi +: 6]})
            bi <= bi + 1'b1;
            if (bi == 2'd3) bst <= B_PAL_RD;
          end
          B_PAL_RD: begin
            widx <= widx + 1'b1;
            `BOOT_MEM(1'b0, IMG_BASE + {19'd0, widx + 4'd1, 2'b00})
            bst <= (widx == 4'd7) ? B_SHD : B_PAL;
          end
          B_SHD: begin                                  // w = shader word widx-8
            `BOOT_CSR(crac_pkg::CSR_SHADER_PROG0 + {7'd0, widx[2:0], 2'b00}, w)
            bst <= B_SHD_RD;
          end
          B_SHD_RD: begin
            widx <= widx + 1'b1;
            if (widx == 4'd15) bst <= B_SLEN;
            else begin `BOOT_MEM(1'b0, IMG_BASE + {19'd0, widx + 4'd1, 2'b00}) bst <= B_SHD; end
          end
          B_SLEN: begin
            `BOOT_CSR(crac_pkg::CSR_SHADER_LEN, {26'd0, slen});
            off <= '0; bst <= ver2 ? B_TBL_RD : B_COPY_RD;
          end
          B_TBL_RD:
            if (off >= 24'd512) begin off <= '0; bst <= B_COPY_RD; end
            else begin `BOOT_MEM(1'b0, IMG_BASE + 25'h40 + {1'b0, off}); bst <= B_TBL_WR; end
          B_TBL_WR: begin
            `BOOT_MEM(1'b1, crac_mem_pkg::TABLE0_DEFAULT + {1'b0, off}); off <= off + 24'd4; bst <= B_TBL_RD;
          end
          B_COPY_RD:
            if (off >= size) begin
              off <= '0;
              bst <= ver2 ? ((ntex != 8'd0) ? B_TEX_RD : B_TBASE) : (geom ? B_NTRI : B_CTRL);
            end else begin
              `BOOT_MEM(1'b0, IMG_BASE + (ver2 ? 25'h240 : 25'h40) + {1'b0, off});
              bst <= B_COPY_WR;
            end
          B_COPY_WR: begin
            `BOOT_MEM(1'b1, DST_BASE + {1'b0, off}); off <= off + 24'd4; bst <= B_COPY_RD;
          end
          B_TEX_RD:
            if (off >= {1'b0, ntex, 15'd0}) bst <= B_TBASE;
            else begin
              `BOOT_MEM(1'b0, IMG_BASE + 25'h240 + {1'b0, size} + {1'b0, off});
              bst <= B_TEX_WR;
            end
          B_TEX_WR: begin
            `BOOT_MEM(1'b1, crac_mem_pkg::TEX_DEFAULT + {1'b0, off}); off <= off + 24'd4; bst <= B_TEX_RD;
          end
          B_TBASE: begin
            `BOOT_CSR(crac_pkg::CSR_TABLE_BASE0, {7'd0, crac_mem_pkg::TABLE0_DEFAULT});
            bst <= B_OCTRL;
          end
          B_OCTRL: begin
            `BOOT_CSR(crac_pkg::CSR_OBJ_CTRL, {20'd0, 2'b11, 2'b00, 3'd0, ntri[4:0]});
            bst <= B_DIST;
          end
          B_NTRI: begin `BOOT_CSR(crac_pkg::CSR_NTRI, {20'd0, ntri}); bst <= B_DIST; end
          B_DIST: begin `BOOT_CSR(crac_pkg::CSR_DIST, {16'd0, cam_dist}); bst <= B_CTRL; end
          B_CTRL: begin
            `BOOT_CSR(crac_pkg::CSR_CTRL, (err != 4'd0) ? CTRL_BARS : (geom ? CTRL_GEOM : CTRL_RUN));
            bst <= B_DONE;
          end
          B_DONE: boot_done <= 1'b1;
          default: ;
        endcase
    end
  `undef BOOT_MEM
  `undef BOOT_CSR
endmodule
`default_nettype wire
