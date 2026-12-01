// obj_walker.sv: multi-object table walker FSM reading <=16 32 B entries from PSRAM over P2.
// Loads each visible entry (ntri > 0) into obj_reg_block, hands P2 to geom_engine until obj_done, then pushes one OP_END_FRAME.
`default_nettype none
module obj_walker (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        en,            // run && !ctrl[1] && geom_sel && walker_en
  output logic             busy,
  output logic             geom_owns_p2,  // 1 while geom_engine holds P2
  // config (from CSRs 0x260..0x268; table_sel_cur is latched on vsync)
  input  wire logic [4:0]  obj_count,
  input  wire logic        table_sel_cur,
  input  wire logic [24:0] table_base0,
  input  wire logic [24:0] table_base1,
  // obj_reg_block direct loader + fields
  output logic             walk_wr,
  output logic [2:0]       walk_idx,
  output logic [31:0]      walk_wdata,
  input  wire logic        obj_visible,
  input  wire logic [11:0] obj_ntri,
  // geom_engine handshake
  output logic             obj_start,
  output logic             obj_frame_begin,
  input  wire logic        obj_done,
  // raster drain sync & END_FRAME FIFO push
  input  wire logic        rf_empty,
  input  wire logic        rf_full,
  input  wire logic        raster_busy,
  input  wire logic        raster_at_hdr,
  output logic             push,
  output logic [31:0]      push_data,
  // mem-port master on P2 (read only)
  output logic             req_valid,
  input  wire logic        req_ready,
  output logic [24:0]      req_addr,
  output logic [7:0]       req_len,
  input  wire logic [7:0]  rdata,
  input  wire logic        rvalid,
  input  wire logic        done
);
  typedef enum logic [2:0] {
    W_IDLE, W_DRAIN, W_READ_REQ, W_READ, W_CHECK, W_RUN_OBJ, W_EOF, W_EOF_SYNC
  } wst_e;
  wst_e        st;
  logic [4:0]  cur_cnt, idx, bcnt;
  logic [24:0] cur_table_base;
  logic [23:0] cur_w;
  logic        need_drain;

  assign busy         = (st != W_IDLE);
  assign geom_owns_p2 = (st == W_RUN_OBJ);
  assign push         = (st == W_EOF) && !rf_full;
  assign push_data    = 32'h2000_0001;   // OP_END_FRAME, present=1
  assign req_addr     = cur_table_base + {16'd0, idx[3:0], 5'd0};
  assign req_len      = 8'(crac_mem_pkg::OBJ_ENTRY_BYTES - 1);

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      st <= W_IDLE; cur_cnt <= '0; idx <= '0; bcnt <= '0;
      cur_table_base <= crac_mem_pkg::TABLE0_DEFAULT;
      cur_w <= '0; need_drain <= 1'b0; walk_wr <= 1'b0; walk_idx <= '0; walk_wdata <= '0;
      obj_start <= 1'b0; obj_frame_begin <= 1'b0; req_valid <= 1'b0;
    end else begin
      walk_wr   <= 1'b0;
      obj_start <= 1'b0;

      case (st)
        W_IDLE: begin
          if (en) begin
            cur_table_base  <= table_sel_cur ? table_base1 : table_base0;
            cur_cnt         <= (obj_count > 5'd16) ? 5'd16 : obj_count;
            idx             <= 5'd0;
            obj_frame_begin <= 1'b1;
            st              <= (obj_count == 5'd0) ? W_EOF : W_DRAIN;
          end
        end
        W_DRAIN: begin
          if (!need_drain || (rf_empty && (raster_at_hdr || !raster_busy))) begin
            need_drain <= 1'b0;
            bcnt       <= 5'd0;
            st         <= W_READ_REQ;
          end
        end
        W_READ_REQ: begin
          if (!req_valid) req_valid <= 1'b1;
          else if (req_ready) begin
            req_valid <= 1'b0;
            bcnt      <= 5'd0;
            st        <= W_READ;
          end
        end
        W_READ: begin
          if (rvalid) begin
            if (bcnt[1:0] == 2'd3) begin
              walk_wr    <= 1'b1;
              walk_idx   <= bcnt[4:2];
              walk_wdata <= {rdata, cur_w};
            end else begin
              cur_w[{bcnt[1:0], 3'b000} +: 8] <= rdata;
            end
            bcnt <= bcnt + 1'b1;
          end
          if (done) st <= W_CHECK;
        end
        W_CHECK: begin
          if (!obj_visible || obj_ntri == 12'd0) begin
            if (idx + 5'd1 >= cur_cnt) st <= W_EOF;
            else begin
              idx <= idx + 5'd1;
              st  <= W_READ_REQ;
            end
          end else begin
            obj_start  <= 1'b1;
            need_drain <= 1'b1;
            st         <= W_RUN_OBJ;
          end
        end
        W_RUN_OBJ: begin
          if (obj_done) begin
            obj_frame_begin <= 1'b0;
            if (idx + 5'd1 >= cur_cnt) st <= W_EOF;
            else begin
              idx <= idx + 5'd1;
              st  <= W_DRAIN;
            end
          end
        end
        W_EOF: if (!rf_full) begin
          need_drain <= 1'b1;
          st         <= W_EOF_SYNC;
        end
        W_EOF_SYNC: begin
          if (rf_empty && (raster_at_hdr || !raster_busy)) begin
            need_drain <= 1'b0;
            st         <= W_IDLE;
          end
        end
        default: st <= W_IDLE;
      endcase
    end
endmodule
`default_nettype wire
