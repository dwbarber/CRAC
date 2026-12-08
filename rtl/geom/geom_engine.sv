// geom_engine.sv: hardware transform, lighting, optional near-plane clipping, and perspective
// projection engine on arbiter port P2.
// Updates pose (gamepad/spin), builds Rx(ax)*Ry(ay) in Q1.14, transforms 32 B/48 B model triangles,
// and emits 7-word (untextured) or 10-word (UV) raster FIFO records using a shared MAC and serial divider.
`default_nettype none
module geom_engine #(
  parameter bit NEAR_CLIP_EN = 1'b0
) (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        en,
  output logic             busy,
  // Object table / walker override interface
  input  wire logic        obj_en,
  input  wire logic        obj_ext_ctrl,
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
  input  wire logic        reg_wr,
  input  wire logic [3:0]  reg_idx,
  input  wire logic [31:0] reg_wdata,
  output logic [31:0]      reg_rdata,
  input  wire logic [11:0] pad_btn,
  input  wire logic        pad_present,
  input  wire logic        rf_full,
  output logic             push,
  output logic [31:0]      push_data,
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

  localparam int MA_W   = NEAR_CLIP_EN ? 21 : 18;
  localparam int PROD_W = MA_W + 18;
  localparam int DIV_NW = NEAR_CLIP_EN ? 37 : 32;
  localparam int DIV_DW = NEAR_CLIP_EN ? 20 : 18;

  // Register file (0x200..0x220; 0x228 ZNEAR when NEAR_CLIP_EN=1)
  logic        spin_en, pad_en;
  logic [24:0] model_base;
  logic [11:0] ntri;
  logic [15:0] cam_dist;
  logic [7:0]  ax, ay, al, sp_ax, sp_ay, sp_al;
  logic [15:0] st_emit, st_rej, cnt_emit, cnt_rej;
  logic [31:0] cycles, cyc_cnt;
  logic        sel_prev;

  // Near-plane clipper interface wires (tied off when NEAR_CLIP_EN=0)
  logic               clip_ctrl_bit;
  logic [31:0]        clip_znear_rdata;
  logic               tri_clip;
  logic [1:0]         clip_n_in;
  logic [19:0]        clip_dz_num, clip_dz_den;
  logic signed [20:0] clip_lerp_ma;
  logic signed [17:0] clip_lerp_mb;
  logic signed [19:0] clip_sel_x, clip_sel_y, clip_sel_z;
  logic [7:0]         clip_sel_i;
  logic [31:0]        emit_uv0, emit_uv1, emit_uv2;
  logic               clip_edge_done, clip_has_second;

  always @(*) begin
    case (reg_idx)
      4'd0: reg_rdata = {29'd0, clip_ctrl_bit, pad_en, spin_en};
      4'd1: reg_rdata = {7'd0, model_base};
      4'd2: reg_rdata = {20'd0, ntri};
      4'd3: reg_rdata = {16'd0, cam_dist};
      4'd4: reg_rdata = {8'd0, al, ay, ax};
      4'd5: reg_rdata = {8'd0, sp_al, sp_ay, sp_ax};
      4'd6: reg_rdata = {pad_present, 19'd0, pad_btn};
      4'd7: reg_rdata = {st_rej, st_emit};
      4'd8: reg_rdata = cycles;
      4'd10: reg_rdata = clip_znear_rdata;
      default: reg_rdata = 32'd0;
    endcase
  end

  // FSM: pose/spin -> matrix -> fetch triangle -> MAC transform/light -> [near-clip] -> div X/Y -> emit words
  typedef enum logic [3:0] {
    S_IDLE, S_POSE, S_SPIN, S_MAT, S_TRI, S_READ, S_CALC, S_DIV1, S_DIV2, S_EMIT, S_EOF,
    S_CLIP_CHK, S_CLIP_DIV, S_CLIP_LERP, S_CLIP_PROJ
  } st_e;
  st_e         st;
  logic [4:0]  j;
  logic [11:0] k;
  logic [1:0]  v;
  logic [5:0]  bcnt;
  logic [255:0] tbuf;
  logic [95:0]  uvbuf;
  logic [3:0]   wi;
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

  // Time-shared sin ROM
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

  // MAC operand schedule: j 0..8 vertex (Q1.14*Q8.8), 9..17 normal (Q1.14*Q1.7), 18..20 light dot
  logic [1:0] row, col;
  always @(*) begin
    if (j < 5'd9)       begin row = 2'(j / 5'd3);           col = 2'(j % 5'd3); end
    else if (j < 5'd18) begin row = 2'((j - 5'd9) / 5'd3);  col = 2'((j - 5'd9) % 5'd3); end
    else                begin row = 2'd0;                    col = 2'(j - 5'd18); end
  end

  logic signed [15:0] mval;
  always @(*) begin
    case ({row, col})
      4'b00_00: mval = cy_;  4'b00_01: mval = 16'sd0; 4'b00_10: mval = sy_;
      4'b01_00: mval = m10;  4'b01_01: mval = cx_;    4'b01_10: mval = m12;
      4'b10_00: mval = m20;  4'b10_01: mval = sx_;    default:  mval = m22;
    endcase
  end

  logic signed [15:0] vcomp;
  logic signed [7:0]  ncomp;
  assign vcomp = crac_mem_pkg::mt_vert(tbuf, {30'd0, v}, {30'd0, col});
  assign ncomp = crac_mem_pkg::mt_norm(tbuf, {30'd0, v}, {30'd0, col});

  logic signed [17:0]       ma18, mb18;
  logic signed [MA_W-1:0]   ma;
  logic signed [17:0]       mb;
  logic signed [PROD_W-1:0] prod;
  logic signed [35:0]       prod36;
  logic        [7:0]        inten_next;
  always @(*) begin
    ma18 = 18'sd0; mb18 = 18'sd0;
    if (st == S_SPIN) begin
      ma18 = $signed({10'd0, spin_tick});
      mb18 = (j == 5'd0) ? $signed({10'd0, obj_sp_ax}) : $signed({10'd0, obj_sp_ay});
    end else if (st == S_MAT) begin
      case (j)
        5'd6:  begin ma18 = 18'(sx_); mb18 = 18'(sy_); end
        5'd7:  begin ma18 = 18'(sx_); mb18 = 18'(cy_); end
        5'd8:  begin ma18 = 18'(cx_); mb18 = 18'(sy_); end
        5'd9:  begin ma18 = 18'(cx_); mb18 = 18'(cy_); end
        5'd10: begin ma18 = 18'(lx);  mb18 = 18'sd13107; end
        5'd11: begin ma18 = 18'(lz);  mb18 = 18'sd13107; end
        default: ;
      endcase
    end else if (j < 5'd9)  begin ma18 = 18'(mval); mb18 = 18'(vcomp); end
    else if (j < 5'd18) begin ma18 = 18'(mval); mb18 = 18'(ncomp); end
    else if (j < 5'd21) begin
      ma18 = (col == 2'd0) ? r0 : (col == 2'd1) ? r1 : r2;
      mb18 = (col == 2'd0) ? 18'(lx) : (col == 2'd1) ? 18'sd9830 : 18'(lz);
    end else if (j == 5'd21) begin
      ma18 = dotv[17] ? 18'sd0 : dotv; mb18 = 18'sd209;
    end else begin
      ma18 = (j == 5'd22) ? tx[17:0] : (j == 5'd23) ? ty[17:0] : tz[17:0];
      mb18 = $signed({2'b00, obj_scale});
    end
  end
  assign prod       = ma * mb;
  assign prod36     = prod[35:0];
  assign inten_next = ((prod36 >>> 14) > 36'sd209) ? 8'd255 : 8'(36'sd46 + (prod36 >>> 14));
  logic signed [37:0] acc_n;
  assign acc_n = ((col == 2'd0) ? 38'sd0 : acc) + 38'(prod36);

  // Perspective projection (f = 4160 = 4096 + 64) and optional near-clip intersection divider
  logic signed [DIV_NW-1:0] div_num;
  logic        [DIV_DW-1:0] div_den;
  logic signed [31:0]       div_q;
  logic                     div_busy;
  raster_div #(.NW(DIV_NW), .DW(DIV_DW)) u_div (.clk, .rst_n, .start(div_go), .num(div_num),
    .den(div_den), .busy(div_busy), .q(div_q));

  // Record packing & memory fetch controls (eff_tex declared before g_clip for Icarus)
  logic [24:0] eff_model_base;
  logic [11:0] eff_ntri;
  logic        eff_tex;
  assign eff_model_base = obj_en ? obj_model_base : model_base;
  assign eff_ntri       = obj_en ? (obj_visible ? obj_ntri : 12'd0) : ntri;
  assign eff_tex        = obj_en && obj_textured;

  generate if (NEAR_CLIP_EN) begin : g_clip
    logic               near_clip_en;
    logic [15:0]        z_near;
    logic signed [19:0] z_near_s;
    logic signed [19:0] vx [0:2];
    logic signed [19:0] vy [0:2];
    logic signed [19:0] vz [0:2];
    logic [7:0]         vi [0:2];
    logic signed [19:0] px [0:1];
    logic signed [19:0] py [0:1];
    logic [7:0]         pi [0:1];
    logic [15:0]        pu [0:1];
    logic [15:0]        pv [0:1];
    logic [16:0]        t_q16;
    logic [1:0]         clip_mode;
    logic [1:0]         i0, i1, i2;
    logic               edge_idx, tri_idx;

    assign clip_ctrl_bit    = near_clip_en;
    assign clip_znear_rdata = {16'd0, z_near};
    assign z_near_s         = $signed({4'd0, z_near});

    logic in0, in1, in2;
    assign in0       = (vz[0] >= z_near_s);
    assign in1       = (vz[1] >= z_near_s);
    assign in2       = (vz[2] >= z_near_s);
    assign clip_n_in = {1'b0, in0} + {1'b0, in1} + {1'b0, in2};

    logic [1:0]         ia, ib;
    logic signed [19:0] xa, xb, ya, yb, za, zb;
    logic [7:0]         inta, intb;
    logic [15:0]        ua, ub, va, vb;
    assign ia   = i0;
    assign ib   = edge_idx ? i2 : i1;
    assign xa   = (ia == 2'd0) ? vx[0] : (ia == 2'd1) ? vx[1] : vx[2];
    assign xb   = (ib == 2'd0) ? vx[0] : (ib == 2'd1) ? vx[1] : vx[2];
    assign ya   = (ia == 2'd0) ? vy[0] : (ia == 2'd1) ? vy[1] : vy[2];
    assign yb   = (ib == 2'd0) ? vy[0] : (ib == 2'd1) ? vy[1] : vy[2];
    assign za   = (ia == 2'd0) ? vz[0] : (ia == 2'd1) ? vz[1] : vz[2];
    assign zb   = (ib == 2'd0) ? vz[0] : (ib == 2'd1) ? vz[1] : vz[2];
    assign inta = (ia == 2'd0) ? vi[0] : (ia == 2'd1) ? vi[1] : vi[2];
    assign intb = (ib == 2'd0) ? vi[0] : (ib == 2'd1) ? vi[1] : vi[2];
    assign ua   = (ia == 2'd0) ? uvbuf[15:0]  : (ia == 2'd1) ? uvbuf[47:32] : uvbuf[79:64];
    assign ub   = (ib == 2'd0) ? uvbuf[15:0]  : (ib == 2'd1) ? uvbuf[47:32] : uvbuf[79:64];
    assign va   = (ia == 2'd0) ? uvbuf[31:16] : (ia == 2'd1) ? uvbuf[63:48] : uvbuf[95:80];
    assign vb   = (ib == 2'd0) ? uvbuf[31:16] : (ib == 2'd1) ? uvbuf[63:48] : uvbuf[95:80];

    logic signed [20:0] dz_num_s, dz_den_s;
    assign dz_num_s    = (clip_mode == 2'd1) ? ({za[19], za} - {z_near_s[19], z_near_s})
                                             : ({z_near_s[19], z_near_s} - {za[19], za});
    assign dz_den_s    = (clip_mode == 2'd1) ? ({za[19], za} - {zb[19], zb})
                                             : ({zb[19], zb} - {za[19], za});
    assign clip_dz_num = dz_num_s[19:0];
    assign clip_dz_den = dz_den_s[19:0];

    logic signed [20:0] lerp_base, lerp_diff, lerp_delta, lerp_res;
    always @(*) begin
      case (j)
        5'd0:    begin lerp_base = {xa[19], xa};           lerp_diff = {xb[19], xb} - {xa[19], xa}; end
        5'd1:    begin lerp_base = {ya[19], ya};           lerp_diff = {yb[19], yb} - {ya[19], ya}; end
        5'd2:    begin lerp_base = $signed({13'd0, inta}); lerp_diff = $signed({13'd0, intb}) - $signed({13'd0, inta}); end
        5'd3:    begin lerp_base = $signed({5'd0, ua});    lerp_diff = $signed({5'd0, ub}) - $signed({5'd0, ua}); end
        default: begin lerp_base = $signed({5'd0, va});    lerp_diff = $signed({5'd0, vb}) - $signed({5'd0, va}); end
      endcase
    end
    assign clip_lerp_ma = lerp_diff;
    assign clip_lerp_mb = $signed({1'b0, t_q16});
    assign ma           = (st == S_CLIP_LERP) ? clip_lerp_ma : {{(MA_W-18){ma18[17]}}, ma18};
    assign mb           = (st == S_CLIP_LERP) ? clip_lerp_mb : mb18;
    assign lerp_delta   = $signed(prod[36:16]);
    assign lerp_res     = lerp_base + lerp_delta;

    logic [7:0]  lerp_clamp8;
    logic [15:0] lerp_clamp16;
    assign lerp_clamp8  = lerp_res[20] ? 8'd0  : ((lerp_res > 21'sd255)   ? 8'd255   : lerp_res[7:0]);
    assign lerp_clamp16 = lerp_res[20] ? 16'd0 : ((lerp_res > 21'sd65535) ? 16'd65535 : lerp_res[15:0]);

    logic signed [36:0] tx37, ty37;
    assign tx37    = {{17{tx[19]}}, tx};
    assign ty37    = {{17{ty[19]}}, ty};
    assign div_num = (st == S_CLIP_DIV) ? $signed({1'b0, clip_dz_num, 16'd0})
                   : (st == S_DIV2)     ? ((ty37 <<< 12) + (ty37 <<< 6))
                   :                      ((tx37 <<< 12) + (tx37 <<< 6));
    assign div_den = (st == S_CLIP_DIV) ? clip_dz_den : tz[19:0];

    logic [2:0] vid0, vid1, vid2, cur_vid;
    always @(*) begin
      case (clip_mode)
        2'd1: begin vid0 = {1'b0, i0}; vid1 = 3'd3; vid2 = 3'd4; end
        2'd2: begin
          if (!tri_idx) begin vid0 = 3'd3; vid1 = {1'b0, i1}; vid2 = {1'b0, i2}; end
          else          begin vid0 = 3'd3; vid1 = {1'b0, i2}; vid2 = 3'd4; end
        end
        default: begin vid0 = 3'd0; vid1 = 3'd1; vid2 = 3'd2; end
      endcase
    end
    assign cur_vid = (v == 2'd0) ? vid0 : (v == 2'd1) ? vid1 : vid2;

    always @(*) begin
      case (cur_vid)
        3'd0:    begin clip_sel_x = vx[0]; clip_sel_y = vy[0]; clip_sel_z = vz[0]; clip_sel_i = vi[0]; end
        3'd1:    begin clip_sel_x = vx[1]; clip_sel_y = vy[1]; clip_sel_z = vz[1]; clip_sel_i = vi[1]; end
        3'd2:    begin clip_sel_x = vx[2]; clip_sel_y = vy[2]; clip_sel_z = vz[2]; clip_sel_i = vi[2]; end
        3'd3:    begin clip_sel_x = px[0]; clip_sel_y = py[0]; clip_sel_z = z_near_s; clip_sel_i = pi[0]; end
        default: begin clip_sel_x = px[1]; clip_sel_y = py[1]; clip_sel_z = z_near_s; clip_sel_i = pi[1]; end
      endcase
    end

    always @(*) begin
      if (!tri_clip) begin
        emit_uv0 = uvbuf[31:0];
        emit_uv1 = uvbuf[63:32];
        emit_uv2 = uvbuf[95:64];
      end else begin
        case (vid0)
          3'd0:    emit_uv0 = uvbuf[31:0];
          3'd1:    emit_uv0 = uvbuf[63:32];
          3'd2:    emit_uv0 = uvbuf[95:64];
          3'd3:    emit_uv0 = {pv[0], pu[0]};
          default: emit_uv0 = {pv[1], pu[1]};
        endcase
        case (vid1)
          3'd0:    emit_uv1 = uvbuf[31:0];
          3'd1:    emit_uv1 = uvbuf[63:32];
          3'd2:    emit_uv1 = uvbuf[95:64];
          3'd3:    emit_uv1 = {pv[0], pu[0]};
          default: emit_uv1 = {pv[1], pu[1]};
        endcase
        case (vid2)
          3'd0:    emit_uv2 = uvbuf[31:0];
          3'd1:    emit_uv2 = uvbuf[63:32];
          3'd2:    emit_uv2 = uvbuf[95:64];
          3'd3:    emit_uv2 = {pv[0], pu[0]};
          default: emit_uv2 = {pv[1], pu[1]};
        endcase
      end
    end

    assign clip_edge_done  = edge_idx;
    assign clip_has_second = tri_clip && (clip_mode == 2'd2) && !tri_idx;

    integer cq;
    always_ff @(posedge clk or negedge rst_n)
      if (!rst_n) begin
        near_clip_en <= 1'b0;
        z_near       <= 16'h0100;
        tri_clip     <= 1'b0;
        t_q16        <= 17'd0;
        clip_mode    <= 2'd0;
        i0 <= 2'd0; i1 <= 2'd1; i2 <= 2'd2;
        edge_idx     <= 1'b0;
        tri_idx      <= 1'b0;
        for (cq = 0; cq < 3; cq = cq + 1) begin
          vx[cq] <= 20'sd0; vy[cq] <= 20'sd0; vz[cq] <= 20'sd0; vi[cq] <= 8'd0;
        end
        for (cq = 0; cq < 2; cq = cq + 1) begin
          px[cq] <= 20'sd0; py[cq] <= 20'sd0; pi[cq] <= 8'd0; pu[cq] <= 16'd0; pv[cq] <= 16'd0;
        end
      end else begin
        if (reg_wr) begin
          if (reg_idx == 4'd0)  near_clip_en <= reg_wdata[2];
          if (reg_idx == 4'd10) z_near       <= (reg_wdata[15:0] == 16'd0) ? 16'd1 : reg_wdata[15:0];
        end
        case (st)
          S_READ:
            if (done) tri_clip <= near_clip_en;
          S_CALC: begin
            if (tri_clip && !obj_en && (j == 5'd21)) begin
              vx[v] <= tx; vy[v] <= ty; vz[v] <= tz; vi[v] <= inten_next;
            end else if (tri_clip && obj_en && (j == 5'd25)) begin
              vx[v] <= tx; vy[v] <= ty; vz[v] <= tz; vi[v] <= inten;
            end
          end
          S_CLIP_CHK: begin
            if (clip_n_in == 2'd3) begin
              clip_mode <= 2'd3; tri_idx <= 1'b0;
            end else if (clip_n_in == 2'd1) begin
              clip_mode <= 2'd1; edge_idx <= 1'b0;
              if (in0)      begin i0 <= 2'd0; i1 <= 2'd1; i2 <= 2'd2; end
              else if (in1) begin i0 <= 2'd1; i1 <= 2'd2; i2 <= 2'd0; end
              else          begin i0 <= 2'd2; i1 <= 2'd0; i2 <= 2'd1; end
            end else if (clip_n_in == 2'd2) begin
              clip_mode <= 2'd2; edge_idx <= 1'b0;
              if (!in0)      begin i0 <= 2'd0; i1 <= 2'd1; i2 <= 2'd2; end
              else if (!in1) begin i0 <= 2'd1; i1 <= 2'd2; i2 <= 2'd0; end
              else           begin i0 <= 2'd2; i1 <= 2'd0; i2 <= 2'd1; end
            end
          end
          S_CLIP_DIV:
            if (div_wait && !div_busy && !div_go) t_q16 <= div_q[16:0];
          S_CLIP_LERP: begin
            case (j)
              5'd0: px[edge_idx] <= lerp_res[19:0];
              5'd1: py[edge_idx] <= lerp_res[19:0];
              5'd2: pi[edge_idx] <= lerp_clamp8;
              5'd3: pu[edge_idx] <= lerp_clamp16;
              5'd4: begin
                pv[edge_idx] <= lerp_clamp16;
                if (!edge_idx) edge_idx <= 1'b1;
                else           tri_idx  <= 1'b0;
              end
              default: ;
            endcase
          end
          S_EMIT:
            if (!rf_full && (wi == (eff_tex ? 4'd9 : 4'd6)) && clip_has_second)
              tri_idx <= 1'b1;
          default: ;
        endcase
      end

    logic unused_clip;
    assign unused_clip = ^{prod[PROD_W-1:37], dz_num_s[20], dz_den_s[20]};
  end else begin : g_noclip
    assign ma               = ma18;
    assign mb               = mb18;
    logic signed [31:0] tx32, ty32;
    assign tx32             = 32'(tx);
    assign ty32             = 32'(ty);
    assign div_num          = (st == S_DIV2) ? ((ty32 <<< 12) + (ty32 <<< 6)) : ((tx32 <<< 12) + (tx32 <<< 6));
    assign div_den          = tz[17:0];
    assign clip_ctrl_bit    = 1'b0;
    assign clip_znear_rdata = 32'd0;
    assign tri_clip         = 1'b0;
    assign clip_n_in        = 2'd0;
    assign clip_dz_num      = 20'd0;
    assign clip_dz_den      = 20'd0;
    assign clip_lerp_ma     = 21'sd0;
    assign clip_lerp_mb     = 18'sd0;
    assign clip_sel_x       = 20'sd0;
    assign clip_sel_y       = 20'sd0;
    assign clip_sel_z       = 20'sd0;
    assign clip_sel_i       = 8'd0;
    assign emit_uv0         = {crac_mem_pkg::mt_v(uvbuf, 0), crac_mem_pkg::mt_u(uvbuf, 0)};
    assign emit_uv1         = {crac_mem_pkg::mt_v(uvbuf, 1), crac_mem_pkg::mt_u(uvbuf, 1)};
    assign emit_uv2         = {crac_mem_pkg::mt_v(uvbuf, 2), crac_mem_pkg::mt_u(uvbuf, 2)};
    assign clip_edge_done   = 1'b0;
    assign clip_has_second  = 1'b0;
    logic unused_noclip;
    assign unused_noclip = ^{clip_dz_num, clip_dz_den, clip_lerp_ma, clip_lerp_mb};
  end endgenerate

  function automatic logic signed [15:0] clamp16(input logic signed [32:0] x);
    if (x > 33'sd32767)       clamp16 = 16'sh7FFF;
    else if (x < -33'sd32768) clamp16 = 16'sh8000;
    else                      clamp16 = x[15:0];
  endfunction

  logic signed [25:0] zlin;
  logic        [15:0] zq;
  assign zlin = (26'(tz) - 26'sd512) <<< 6;
  assign zq   = zlin[25] ? 16'd0 : (|zlin[25:16] ? 16'hFFFF : zlin[15:0]);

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
      4'd7: push_data = emit_uv0;
      4'd8: push_data = emit_uv1;
      default: push_data = emit_uv2;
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
              st <= st_e'(obj_frame_begin ? S_POSE : S_SPIN);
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
          j <= '0; st <= st_e'(obj_en ? S_SPIN : S_MAT);
        end
        S_SPIN: begin
          if (j == 5'd0) begin
            eff_ax <= obj_ax + (obj_spin_en ? prod36[7:0] : 8'd0) + (obj_pad_en ? pad_ax : 8'd0);
            j <= 5'd1;
          end else begin
            eff_ay <= obj_ay + (obj_spin_en ? prod36[7:0] : 8'd0) + (obj_pad_en ? pad_ay : 8'd0);
            j <= 5'd0;
            st <= S_MAT;
          end
        end
        S_MAT: begin
          case (j)
            5'd0: sx_ <= rom_s;  5'd1: cx_ <= rom_s;  5'd2: sy_ <= rom_s;  5'd3: cy_ <= rom_s;
            5'd4: lx <= rom_s;   5'd5: lz <= rom_s;
            5'd6: m10 <= prod36[29:14];
            5'd7: m12 <= -$signed(prod36[29:14]);
            5'd8: m20 <= -$signed(prod36[29:14]);
            5'd9: m22 <= prod36[29:14];
            5'd10: lx <= prod36[29:14];
            5'd11: lz <= -$signed(prod36[29:14]);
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
              inten <= inten_next;
              if (!obj_en) begin
                if (NEAR_CLIP_EN && tri_clip) begin
                  j <= '0;
                  if (v == 2'd2) st <= S_CLIP_CHK;
                  else begin v <= v + 1'b1; st <= S_CALC; end
                end else if (tz < 20'sd256) begin          // Near-plane reject (tz < 1.0 Q8.8)
                  cnt_rej <= cnt_rej + 1'b1; k <= k + 1'b1; st <= S_TRI;
                end else begin div_go <= 1'b1; div_wait <= 1'b0; st <= S_DIV1; end
              end
            end
            // Object mode: apply Q8.8 scale (>>> 8) and world offset
            5'd22: tx <= 20'(prod36 >>> 8) + {{4{obj_pos_x[15]}}, obj_pos_x};
            5'd23: ty <= 20'(prod36 >>> 8) + {{4{obj_pos_y[15]}}, obj_pos_y};
            5'd24: tz <= 20'(prod36 >>> 8) + {{4{obj_pos_z[15]}}, obj_pos_z} + $signed({4'd0, cam_dist});
            5'd25: begin
              if (NEAR_CLIP_EN && tri_clip) begin
                j <= '0;
                if (v == 2'd2) st <= S_CLIP_CHK;
                else begin v <= v + 1'b1; st <= S_CALC; end
              end else if (tz < 20'sd256) begin
                cnt_rej <= cnt_rej + 1'b1; k <= k + 1'b1; st <= S_TRI;
              end else begin div_go <= 1'b1; div_wait <= 1'b0; st <= S_DIV1; end
            end
            default: ;
          endcase
        end
        S_CLIP_CHK: if (NEAR_CLIP_EN) begin
          if (clip_n_in == 2'd0) begin
            cnt_rej <= cnt_rej + 1'b1; k <= k + 1'b1; st <= S_TRI;
          end else if (clip_n_in == 2'd3) begin
            v <= 2'd0; st <= S_CLIP_PROJ;
          end else begin
            div_go <= 1'b1; div_wait <= 1'b0; st <= S_CLIP_DIV;
          end
        end else st <= S_IDLE;
        S_CLIP_DIV: if (NEAR_CLIP_EN) begin
          div_wait <= 1'b1;
          if (div_wait && !div_busy && !div_go) begin
            j <= 5'd0; st <= S_CLIP_LERP;
          end
        end else st <= S_IDLE;
        S_CLIP_LERP: if (NEAR_CLIP_EN) begin
          j <= j + 1'b1;
          if (j == 5'd4) begin
            j <= 5'd0;
            if (!clip_edge_done) begin
              div_go <= 1'b1; div_wait <= 1'b0; st <= S_CLIP_DIV;
            end else begin
              v <= 2'd0; st <= S_CLIP_PROJ;
            end
          end
        end else st <= S_IDLE;
        S_CLIP_PROJ: if (NEAR_CLIP_EN) begin
          tx <= clip_sel_x; ty <= clip_sel_y; tz <= clip_sel_z; inten <= clip_sel_i;
          div_go <= 1'b1; div_wait <= 1'b0; st <= S_DIV1;
        end else st <= S_IDLE;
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
            else begin v <= v + 1'b1; st <= st_e'((NEAR_CLIP_EN && tri_clip) ? S_CLIP_PROJ : S_CALC); end
          end
        end
        S_EMIT: if (!rf_full) begin
          wi <= wi + 1'b1;
          if (wi == (eff_tex ? 4'd9 : 4'd6)) begin
            cnt_emit <= cnt_emit + 1'b1;
            if (NEAR_CLIP_EN && clip_has_second) begin
              v <= 2'd0; st <= S_CLIP_PROJ;
            end else begin
              k <= k + 1'b1; st <= S_TRI;
            end
          end
        end
        S_EOF: if (!rf_full || !eof_has_push) begin
          if (eof_has_push) begin
            st_emit <= cnt_emit; st_rej <= cnt_rej; cycles <= cyc_cnt;
          end
          if (obj_en && obj_ext_ctrl) begin
            obj_done <= 1'b1;
            st <= S_IDLE;
          end else begin
            st <= st_e'(en ? S_POSE : S_IDLE);
          end
        end
        default: st <= S_IDLE;
      endcase
    end
  logic unused;
  assign unused = ^{reg_wdata[31:25], pb[9], pb[1], obj_pal_offset[7:6], acc[37:0]};
endmodule
`default_nettype wire
