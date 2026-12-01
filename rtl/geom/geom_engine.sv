// geom_engine.sv: integer 3D transform, directional lighting, and perspective projection engine on P2.
// Computes M = Rx(ax)Ry(ay) per frame, reads 32 B/48 B triangles, applies scale/translate/Q8.8 projection via shared 18x18 mul + serial divider, and emits raster records.
`default_nettype none
module geom_engine (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        en,            // run && CTRL.geom_en: start frames
  output logic             busy,
  // Object block interface (obj_en == 0 runs legacy single-object register path)
  input  wire logic        obj_en,
  input  wire logic        obj_ext_ctrl,  // 1 = wait for obj_start, pulse obj_done
  input  wire logic        obj_start,
  input  wire logic        obj_frame_begin,
  input  wire logic        obj_emit_eof,
  output logic             obj_done,
  input  wire logic [24:0] obj_model_base,
  input  wire logic [11:0] obj_ntri,
  input  wire logic        obj_visible,
  input  wire logic        obj_pad_en,
  input  wire logic        obj_spin_en,
  input  wire logic        obj_gouraud_ovr,
  input  wire logic        obj_textured,
  input  wire logic        obj_pal_ovr,
  input  wire logic [7:0]  obj_pal_offset,
  input  wire logic signed [15:0] obj_pos_x,
  input  wire logic signed [15:0] obj_pos_y,
  input  wire logic signed [15:0] obj_pos_z,
  input  wire logic [15:0] obj_scale,
  input  wire logic [7:0]  obj_ax,
  input  wire logic [7:0]  obj_ay,
  input  wire logic [7:0]  obj_sp_ax,
  input  wire logic [7:0]  obj_sp_ay,
  // registers
  input  wire logic        reg_wr,
  input  wire logic [3:0]  reg_idx,
  input  wire logic [31:0] reg_wdata,
  output logic [31:0]      reg_rdata,     // combinational on reg_idx
  // gamepad
  input  wire logic [11:0] pad_btn,       // 1 = pressed
  input  wire logic        pad_present,
  // raster FIFO
  input  wire logic        rf_full,
  output logic             push,
  output logic [31:0]      push_data,
  // mem-port master (read only)
  output logic             req_valid,
  input  wire logic        req_ready,
  output logic [24:0]      req_addr,
  output logic [7:0]       req_len,
  input  wire logic [7:0]  rdata,
  input  wire logic        rvalid,
  input  wire logic        done
);
  localparam logic [7:0]  AX0 = 8'd24, AY0 = 8'd0, AL0 = 8'd229;
  localparam logic [15:0] DIST0 = 16'd1152, DIST_MIN = 16'd640, DIST_MAX = 16'd4096;

  // ------------------------------------------------------------ registers
  logic        spin_en, pad_en;
  logic [24:0] model_base;
  logic [11:0] ntri;
  logic [15:0] cam_dist;
  logic [7:0]  ax, ay, al, sp_ax, sp_ay, sp_al;
  logic [15:0] st_emit, st_rej, cnt_emit, cnt_rej;
  logic [31:0] cycles, cyc_cnt;
  logic        sel_prev;            // Select last frame (edge -> toggle spin)

  always @(*) begin
    case (reg_idx)
      4'd0: reg_rdata = {30'd0, pad_en, spin_en};
      4'd1: reg_rdata = {7'd0, model_base};
      4'd2: reg_rdata = {20'd0, ntri};
      4'd3: reg_rdata = {16'd0, cam_dist};
      4'd4: reg_rdata = {8'd0, al, ay, ax};
      4'd5: reg_rdata = {8'd0, sp_al, sp_ay, sp_ax};
      4'd6: reg_rdata = {pad_present, 19'd0, pad_btn};
      4'd7: reg_rdata = {st_rej, st_emit};
      4'd8: reg_rdata = cycles;
      default: reg_rdata = 32'd0;
    endcase
  end

  // ------------------------------------------------------------ state
  typedef enum logic [3:0] {S_IDLE, S_POSE, S_SPIN, S_MAT, S_TRI, S_READ, S_CALC, S_DIV1, S_DIV2, S_EMIT, S_EOF} st_e;
  st_e         st;
  logic [4:0]  j;                 // micro-step
  logic [11:0] k;                 // triangle index
  logic [1:0]  v;                 // vertex
  logic [5:0]  bcnt;
  logic [255:0] tbuf;             // the triangle being processed, byte i = tbuf[8i +: 8]
  logic [95:0]  uvbuf;            // triangle UVs (bytes 32..43): u0,v0,u1,v1,u2,v2 u16 LE
  logic [3:0]   wi;               // emit word index (0..6 or 0..9)
  logic        div_go, div_wait;

  logic [7:0]  spin_tick, pad_ax, pad_ay, eff_ax, eff_ay;
  logic signed [15:0] sx_, cx_, sy_, cy_, m10, m12, m20, m22, lx, lz;
  logic signed [19:0] tx, ty, tz;
  logic signed [17:0] r0, r1, r2, dotv;
  logic signed [37:0] acc;
  logic        [7:0]  inten;
  logic signed [15:0] ox [0:2];
  logic signed [15:0] oy [0:2];
  logic        [15:0] oz [0:2];
  logic        [7:0]  oi [0:2];

  // ------------------------------------------------------------ sin ROM (one, time-shared)
  logic [7:0]         rom_a, mat_ax, mat_ay;
  logic signed [15:0] rom_s;
  assign mat_ax = obj_en ? eff_ax : ax;
  assign mat_ay = obj_en ? eff_ay : ay;
  sin_rom u_sin (.a(rom_a), .s(rom_s));
  always @(*) begin
    case (j[2:0])
      3'd0: rom_a = mat_ax;       3'd1: rom_a = mat_ax + 8'd64;
      3'd2: rom_a = mat_ay;       3'd3: rom_a = mat_ay + 8'd64;
      3'd4: rom_a = al;           default: rom_a = al + 8'd64;
    endcase
  end

  // ------------------------------------------------------------ operand fetch
  logic [1:0] row, col;
  always @(*) begin
    // j 0..8 position rows, 9..17 normal rows, 18..20 dot
    if (j < 5'd9)       begin row = 2'(j / 5'd3);           col = 2'(j % 5'd3); end
    else if (j < 5'd18) begin row = 2'((j - 5'd9) / 5'd3);  col = 2'((j - 5'd9) % 5'd3); end
    else                begin row = 2'd0;                    col = 2'(j - 5'd18); end
  end

  logic signed [15:0] mval;       // M[row][col]
  always @(*) begin
    case ({row, col})
      4'b00_00: mval = cy_;  4'b00_01: mval = 16'sd0; 4'b00_10: mval = sy_;
      4'b01_00: mval = m10;  4'b01_01: mval = cx_;    4'b01_10: mval = m12;
      4'b10_00: mval = m20;  4'b10_01: mval = sx_;    default:  mval = m22;
    endcase
  end

  logic signed [15:0] vcomp;      // vertex v / normal v component col (crac_mem_pkg layout)
  logic signed [7:0]  ncomp;
  assign vcomp = crac_mem_pkg::mt_vert(tbuf, {30'd0, v}, {30'd0, col});
  assign ncomp = crac_mem_pkg::mt_norm(tbuf, {30'd0, v}, {30'd0, col});

  logic signed [17:0] ma, mb;
  logic signed [35:0] prod;
  always @(*) begin
    ma = 18'sd0; mb = 18'sd0;
    if (st == S_SPIN) begin
      ma = $signed({10'd0, spin_tick});
      mb = (j == 5'd0) ? $signed({10'd0, obj_sp_ax}) : $signed({10'd0, obj_sp_ay});
    end else if (st == S_MAT) begin
      case (j)
        5'd6:  begin ma = 18'(sx_); mb = 18'(sy_); end
        5'd7:  begin ma = 18'(sx_); mb = 18'(cy_); end
        5'd8:  begin ma = 18'(cx_); mb = 18'(sy_); end
        5'd9:  begin ma = 18'(cx_); mb = 18'(cy_); end
        5'd10: begin ma = 18'(lx);  mb = 18'sd13107; end   // lx holds sin(al) here
        5'd11: begin ma = 18'(lz);  mb = 18'sd13107; end   // lz holds cos(al) here
        default: ;
      endcase
    end else if (j < 5'd9)  begin ma = 18'(mval); mb = 18'(vcomp); end
    else if (j < 5'd18) begin ma = 18'(mval); mb = 18'(ncomp); end
    else if (j < 5'd21) begin
      ma = (col == 2'd0) ? r0 : (col == 2'd1) ? r1 : r2;
      mb = (col == 2'd0) ? 18'(lx) : (col == 2'd1) ? 18'sd9830 : 18'(lz);
    end else if (j == 5'd21) begin
      ma = dotv[17] ? 18'sd0 : dotv; mb = 18'sd209;
    end else begin
      ma = (j == 5'd22) ? tx[17:0] : (j == 5'd23) ? ty[17:0] : tz[17:0];
      mb = $signed({2'b00, obj_scale});
    end
  end
  assign prod = ma * mb;
  logic signed [37:0] acc_n;      // running sum including this step's product
  assign acc_n = ((col == 2'd0) ? 38'sd0 : acc) + 38'(prod);

  // ------------------------------------------------------------ divider (projection)
  logic signed [31:0] div_num, div_q;
  logic               div_busy;
  logic signed [31:0] tx32, ty32;
  assign tx32 = 32'(tx);
  assign ty32 = 32'(ty);
  assign div_num = (st == S_DIV2) ? ((ty32 <<< 12) + (ty32 <<< 6)) : ((tx32 <<< 12) + (tx32 <<< 6));
  raster_div #(.NW(32), .DW(18)) u_div (.clk, .rst_n, .start(div_go), .num(div_num),
    .den(tz[17:0]), .busy(div_busy), .q(div_q));

  function automatic logic signed [15:0] clamp16(input logic signed [32:0] x);
    if (x > 33'sd32767)       clamp16 = 16'sh7FFF;
    else if (x < -33'sd32768) clamp16 = 16'sh8000;
    else                      clamp16 = x[15:0];
  endfunction

  logic signed [25:0] zlin;
  logic        [15:0] zq;
  assign zlin = (26'(tz) - 26'sd512) <<< 6;
  assign zq   = zlin[25] ? 16'd0 : (|zlin[25:16] ? 16'hFFFF : zlin[15:0]);

  // ------------------------------------------------------------ output words
  logic [24:0] eff_model_base;
  logic [11:0] eff_ntri;
  logic        eff_tex;
  assign eff_model_base = obj_en ? obj_model_base : model_base;
  assign eff_ntri       = obj_en ? (obj_visible ? obj_ntri : 12'd0) : ntri;
  assign eff_tex        = obj_en && obj_textured;

  logic [31:0] hdr;
  logic [7:0]  a0, a1;
  logic [3:0]  eff_pal;
  logic [1:0]  eff_ramp;
  logic        eff_gouraud;
  assign a0          = crac_mem_pkg::mt_attr0(tbuf);
  assign a1          = crac_mem_pkg::mt_attr1(tbuf);
  assign eff_pal     = (obj_en && obj_pal_ovr) ? obj_pal_offset[3:0] : a0[3:0];
  assign eff_ramp    = (obj_en && obj_pal_ovr) ? obj_pal_offset[5:4] : a0[5:4];
  assign eff_gouraud = (obj_en && obj_gouraud_ovr) ? 1'b1 : a0[crac_mem_pkg::MT_A0_GOURAUD];
  assign hdr = {4'd1, eff_pal, eff_ramp, eff_tex, eff_gouraud, 1'b1, 1'b1,
                a0[crac_mem_pkg::MT_A0_DITHER], a1[crac_mem_pkg::MT_A1_SHADER] || eff_tex,
                ~a1[crac_mem_pkg::MT_A1_TWO_SIDED], 3'd0, k};
  always @(*) begin
    case (wi)
      4'd0: push_data = hdr;
      4'd1: push_data = {oy[0], ox[0]};  4'd2: push_data = {oz[0], oi[0], 8'd0};
      4'd3: push_data = {oy[1], ox[1]};  4'd4: push_data = {oz[1], oi[1], 8'd0};
      4'd5: push_data = {oy[2], ox[2]};  4'd6: push_data = {oz[2], oi[2], 8'd0};
      4'd7: push_data = {crac_mem_pkg::mt_v(uvbuf, 0), crac_mem_pkg::mt_u(uvbuf, 0)};
      4'd8: push_data = {crac_mem_pkg::mt_v(uvbuf, 1), crac_mem_pkg::mt_u(uvbuf, 1)};
      default: push_data = {crac_mem_pkg::mt_v(uvbuf, 2), crac_mem_pkg::mt_u(uvbuf, 2)};
    endcase
    if (st == S_EOF) push_data = 32'h2000_0001;          // END_FRAME, present
  end
  logic eof_has_push;
  assign eof_has_push = !(obj_en && obj_ext_ctrl && !obj_emit_eof);
  assign push = ((st == S_EMIT) || (st == S_EOF && eof_has_push)) && !rf_full;

  assign req_addr = eff_tex ? crac_mem_pkg::mt_uv_addr(eff_model_base, k)
                            : crac_mem_pkg::mt_addr(eff_model_base, k);
  assign req_len  = eff_tex ? 8'(crac_mem_pkg::MT_UV_BYTES - 1) : 8'(crac_mem_pkg::MT_BYTES - 1);
  assign busy     = (st != S_IDLE);

  // pad buttons this frame (masked by pad_en / present)
  logic [11:0] pb;
  assign pb = (pad_en && pad_present) ? pad_btn : 12'd0;
  logic [7:0] ax_p, ay_p, al_p;   // after the pad step
  always @(*) begin
    ax_p = pb[3] ? AX0 : ax;  ay_p = pb[3] ? AY0 : ay;  al_p = pb[3] ? AL0 : al;
    ay_p = ay_p + {6'd0, pb[7], 1'b0} - {6'd0, pb[6], 1'b0};
    ax_p = ax_p + {6'd0, pb[5], 1'b0} - {6'd0, pb[4], 1'b0};
    al_p = al_p + (pb[11] ? 8'd3 : 8'd0) - (pb[10] ? 8'd3 : 8'd0);
  end
  logic spin_n;
  assign spin_n = spin_en ^ (pb[2] && !sel_prev);

  integer q;
  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      spin_en <= 1'b1; pad_en <= 1'b1; model_base <= crac_mem_pkg::TRI_DEFAULT; ntri <= '0; cam_dist <= DIST0;
      ax <= AX0; ay <= AY0; al <= AL0; sp_ax <= 8'd1; sp_ay <= 8'd3; sp_al <= 8'd0;
      spin_tick <= 8'd0; pad_ax <= 8'd0; pad_ay <= 8'd0; eff_ax <= AX0; eff_ay <= AY0;
      st_emit <= '0; st_rej <= '0; cnt_emit <= '0; cnt_rej <= '0; cycles <= '0; cyc_cnt <= '0;
      sel_prev <= 1'b0; st <= S_IDLE; j <= '0; k <= '0; v <= '0; bcnt <= '0; wi <= '0;
      div_go <= 1'b0; div_wait <= 1'b0; req_valid <= 1'b0; obj_done <= 1'b0;
      sx_ <= '0; cx_ <= '0; sy_ <= '0; cy_ <= '0; m10 <= '0; m12 <= '0; m20 <= '0; m22 <= '0;
      lx <= '0; lz <= '0; tx <= '0; ty <= '0; tz <= '0; r0 <= '0; r1 <= '0; r2 <= '0; dotv <= '0;
      acc <= '0; inten <= '0;
      tbuf <= '0; uvbuf <= '0;
      for (q = 0; q < 3; q = q + 1) begin ox[q] <= '0; oy[q] <= '0; oz[q] <= '0; oi[q] <= '0; end
    end else begin
      div_go   <= 1'b0;
      obj_done <= 1'b0;
      if (st != S_IDLE && !(((st == S_EMIT) || (st == S_EOF && eof_has_push)) && rf_full))
        cyc_cnt <= cyc_cnt + 1'b1;   // FIFO stalls excluded
      if (reg_wr)
        case (reg_idx)
          4'd0: begin spin_en <= reg_wdata[0]; pad_en <= reg_wdata[1]; end
          4'd1: model_base <= reg_wdata[24:0];
          4'd2: ntri <= reg_wdata[11:0];
          4'd3: cam_dist <= reg_wdata[15:0];
          4'd4: begin ax <= reg_wdata[7:0]; ay <= reg_wdata[15:8]; al <= reg_wdata[23:16]; end
          4'd5: begin sp_ax <= reg_wdata[7:0]; sp_ay <= reg_wdata[15:8]; sp_al <= reg_wdata[23:16]; end
          default: ;
        endcase

      case (st)
        S_IDLE:
          if (obj_en && obj_ext_ctrl) begin
            if (obj_start) begin
              j <= '0;
              st <= obj_frame_begin ? S_POSE : S_SPIN;
            end
          end else if (en) begin
            st <= S_POSE;
          end
        S_POSE: begin
          ax <= spin_n ? ax_p + sp_ax : ax_p;
          ay <= spin_n ? ay_p + sp_ay : ay_p;
          al <= spin_n ? al_p + sp_al : al_p;
          pad_ax <= pb[3] ? 8'd0 : (pad_ax + {6'd0, pb[5], 1'b0} - {6'd0, pb[4], 1'b0});
          pad_ay <= pb[3] ? 8'd0 : (pad_ay + {6'd0, pb[7], 1'b0} - {6'd0, pb[6], 1'b0});
          spin_tick <= pb[3] ? (spin_n ? 8'd1 : 8'd0) : (spin_n ? (spin_tick + 8'd1) : spin_tick);
          if (pb[8] && !pb[0]) cam_dist <= (cam_dist < DIST_MIN + 16'd16) ? DIST_MIN : cam_dist - 16'd16;
          if (pb[0] && !pb[8]) cam_dist <= (cam_dist > DIST_MAX - 16'd16) ? DIST_MAX : cam_dist + 16'd16;
          spin_en <= spin_n; sel_prev <= pb[2];
          cnt_emit <= '0; cnt_rej <= '0; cyc_cnt <= 32'd1;
          j <= '0; st <= obj_en ? S_SPIN : S_MAT;
        end
        S_SPIN: begin
          if (j == 5'd0) begin
            eff_ax <= obj_ax + (obj_spin_en ? prod[7:0] : 8'd0) + (obj_pad_en ? pad_ax : 8'd0);
            j <= 5'd1;
          end else begin
            eff_ay <= obj_ay + (obj_spin_en ? prod[7:0] : 8'd0) + (obj_pad_en ? pad_ay : 8'd0);
            j <= 5'd0;
            st <= S_MAT;
          end
        end
        S_MAT: begin
          case (j)
            5'd0: sx_ <= rom_s;  5'd1: cx_ <= rom_s;  5'd2: sy_ <= rom_s;  5'd3: cy_ <= rom_s;
            5'd4: lx <= rom_s;   5'd5: lz <= rom_s;
            5'd6: m10 <= prod[29:14];
            5'd7: m12 <= -$signed(prod[29:14]);
            5'd8: m20 <= -$signed(prod[29:14]);
            5'd9: m22 <= prod[29:14];
            5'd10: lx <= prod[29:14];
            5'd11: lz <= -$signed(prod[29:14]);
            default: ;
          endcase
          j <= j + 1'b1;
          if (j == 5'd11) begin k <= '0; st <= S_TRI; end
        end
        S_TRI: begin
          if (k >= eff_ntri) st <= S_EOF;
          else if (!req_valid) req_valid <= 1'b1;
          else if (req_ready) begin req_valid <= 1'b0; bcnt <= '0; st <= S_READ; end
        end
        S_READ: begin
          if (rvalid) begin
            if (!bcnt[5]) tbuf[{bcnt[4:0], 3'b000} +: 8] <= rdata;
            else if (bcnt[3:0] < 4'd12) uvbuf[{bcnt[3:0], 3'b000} +: 8] <= rdata;
            bcnt <= bcnt + 1'b1;
          end
          if (done) begin v <= '0; j <= '0; st <= S_CALC; end
        end
        S_CALC: begin
          acc <= acc_n;
          j <= j + 1'b1;
          case (j)
            5'd2:  tx <= 20'(acc_n >>> 14);
            5'd5:  ty <= 20'(acc_n >>> 14);
            5'd8:  tz <= obj_en ? 20'(acc_n >>> 14) : (20'(acc_n >>> 14) + $signed({4'd0, cam_dist}));
            5'd11: r0 <= 18'(acc_n >>> 7);
            5'd14: r1 <= 18'(acc_n >>> 7);
            5'd17: r2 <= 18'(acc_n >>> 7);
            5'd20: dotv <= 18'(acc_n >>> 14);
            5'd21: begin
              inten <= ((prod >>> 14) > 36'sd209) ? 8'd255 : 8'(36'sd46 + (prod >>> 14));
              if (!obj_en) begin
                if (tz < 20'sd256) begin                   // near-plane reject: skip the triangle
                  cnt_rej <= cnt_rej + 1'b1; k <= k + 1'b1; st <= S_TRI;
                end else begin div_go <= 1'b1; div_wait <= 1'b0; st <= S_DIV1; end
              end
            end
            5'd22: tx <= 20'(prod >>> 8) + {{4{obj_pos_x[15]}}, obj_pos_x};
            5'd23: ty <= 20'(prod >>> 8) + {{4{obj_pos_y[15]}}, obj_pos_y};
            5'd24: tz <= 20'(prod >>> 8) + {{4{obj_pos_z[15]}}, obj_pos_z} + $signed({4'd0, cam_dist});
            5'd25: begin
              if (tz < 20'sd256) begin
                cnt_rej <= cnt_rej + 1'b1; k <= k + 1'b1; st <= S_TRI;
              end else begin div_go <= 1'b1; div_wait <= 1'b0; st <= S_DIV1; end
            end
            default: ;
          endcase
        end
        S_DIV1: begin
          div_wait <= 1'b1;
          if (div_wait && !div_busy && !div_go) begin
            ox[v] <= clamp16(33'sd2560 + 33'(div_q));
            div_go <= 1'b1; div_wait <= 1'b0; st <= S_DIV2;
          end
        end
        S_DIV2: begin
          div_wait <= 1'b1;
          if (div_wait && !div_busy && !div_go) begin
            oy[v] <= clamp16(33'sd1920 - 33'(div_q));
            oz[v] <= zq; oi[v] <= inten;
            j <= '0;
            if (v == 2'd2) begin wi <= '0; st <= S_EMIT; end
            else begin v <= v + 1'b1; st <= S_CALC; end
          end
        end
        S_EMIT: if (!rf_full) begin
          wi <= wi + 1'b1;
          if (wi == (eff_tex ? 4'd9 : 4'd6)) begin cnt_emit <= cnt_emit + 1'b1; k <= k + 1'b1; st <= S_TRI; end
        end
        S_EOF: if (!rf_full || !eof_has_push) begin
          if (eof_has_push) begin
            st_emit <= cnt_emit; st_rej <= cnt_rej; cycles <= cyc_cnt;
          end
          if (obj_en && obj_ext_ctrl) begin
            obj_done <= 1'b1;
            st <= S_IDLE;
          end else begin
            st <= en ? S_POSE : S_IDLE;
          end
        end
        default: st <= S_IDLE;
      endcase
    end
  logic unused;
  assign unused = ^{reg_wdata[31:25], pb[9], pb[1], obj_pal_offset[7:6], acc[37:0]};   // X, Y spare buttons
endmodule
`default_nettype wire
