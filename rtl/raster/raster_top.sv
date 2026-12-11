// raster_top.sv: edge-function triangle rasterizer on arbiter port P1.
// Clears color/Z rows, sets up 12-bit fractional Z/I/U/V planes, walks 16-pixel spans with
// optional Bayer dithering / sub-texel jitter / pixel shader, and bursts Z/color updates to PSRAM.
`default_nettype none
module raster_top #(
  parameter bit SHADER_EN     = 1'b1,
  parameter bit UV_EN         = 1'b0,
  parameter bit TEX_EN        = 1'b0,
  parameter bit SCREENDOOR_EN = 1'b0,
  parameter bit MIPMAP_EN     = 1'b0
) (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        run,
  input  wire logic        swap_ack,
  output logic             frame_done,
  output logic             busy,
  output logic             at_hdr,
  output logic             dbg_sh_active,
  output logic [31:0]      cycles,
  input  wire logic [24:0] back_base,
  input  wire logic [24:0] z_base,
  input  wire logic        clear_color_en,
  input  wire logic        clear_z_en,
  input  wire logic [3:0]  clear_color,
  input  wire logic [7:0]  clear_z,
  input  wire logic        bayer2_en,
  input  wire logic        tex_jitter_en,
  input  wire logic [20:0] sd_cfg,
  input  wire logic [5:0]  mip_cfg,
  input  wire logic [255:0] shader_prog,
  input  wire logic [5:0]  shader_len,
  input  wire logic [7:0]  frame_num,
  input  wire logic        rf_valid,
  input  wire logic [31:0] rf_data,
  output logic             rf_ready,
  output logic             tex_frame_clear,
  output logic             tex_req_valid,
  output logic [7:0]       tex_u,
  output logic [7:0]       tex_v,
  output logic [1:0]       tex_lod,
  input  wire logic        tex_resp_valid,
  input  wire logic [3:0]  tex_data,
  output logic             req_valid,
  input  wire logic        req_ready,
  output logic             req_we,
  output logic [24:0]      req_addr,
  output logic [7:0]       req_len,
  output logic [7:0]       wdata,
  input  wire logic        wready,
  input  wire logic [7:0]  rdata,
  input  wire logic        rvalid,
  input  wire logic        done
);
  localparam int FB = 12;   // plane fraction bits

  // Main FSM states: clear -> header/vertex fetch -> setup -> row/span walk -> span Z/color bursts
  localparam logic [4:0]
    S_WAIT = 5'd0,  S_CLR_C = 5'd1, S_CLR_Z0 = 5'd2, S_CLR_Z1 = 5'd3, S_CLR_NEXT = 5'd4,
    S_HDR = 5'd5,   S_VTX = 5'd6,   S_SKIP = 5'd7,   S_SETUP = 5'd8,  S_ROW = 5'd9,
    S_WALK = 5'd10, S_NEXTROW = 5'd11, S_SP_Z = 5'd12, S_SP_EVAL = 5'd13, S_SP_CRD = 5'd14,
    S_SP_ZWR = 5'd15, S_SP_CWR = 5'd16, S_SP_DONE = 5'd17, S_MEM = 5'd18, S_END = 5'd19;
  logic [4:0] st, ret;

  // ------------------------------------------------------------------ frame / config regs
  logic        start_pend;
  logic [24:0] bb, zb;
  logic        cce, cze;
  logic [3:0]  ccol;
  logic [7:0]  cz;
  logic [7:0]  cy;           // clear row

  // header + vertices
  logic [3:0]  pal_base;
  logic [1:0]  ramp_log2;
  logic        has_uv, gouraud, z_test, z_write, dither, cull, shade_en;
  logic [7:0]  tri_id;
  logic signed [15:0] vx [0:2], vy [0:2];
  logic [15:0] vz [0:2];
  logic [7:0]  vi [0:2];
  logic [15:0] vu [0:2], vv [0:2];          // U/V slot (u8.8), UV_EN only
  logic        uv_on;                       // this triangle has U/V and the slot is built
  logic [3:0]  wcnt_v;       // vertex words received / words to skip

  // ------------------------------------------------------------------ setup datapath
  logic signed [16:0] dX1, dY1, dX2, dY2;
  assign dX1 = vx[1] - vx[0], dY1 = vy[1] - vy[0];
  assign dX2 = vx[2] - vx[0], dY2 = vy[2] - vy[0];

  // bbox
  logic signed [15:0] minx, maxx, miny, maxy;
  always @(*) begin
    minx = vx[0]; maxx = vx[0]; miny = vy[0]; maxy = vy[0];
    for (int k = 1; k < 3; k++) begin
      if (vx[k] < minx) minx = vx[k];
      if (vx[k] > maxx) maxx = vx[k];
      if (vy[k] < miny) miny = vy[k];
      if (vy[k] > maxy) maxy = vy[k];
    end
  end
  logic signed [12:0] bx0r, bx1r, by0r, by1r;   // ceil / floor pixel bounds (unclamped)
  assign bx0r = 13'((17'(minx) + 17'sd7) >>> 4);
  assign bx1r = 13'((17'(maxx) - 17'sd8) >>> 4);
  assign by0r = 13'((17'(miny) + 17'sd7) >>> 4);
  assign by1r = 13'((17'(maxy) - 17'sd8) >>> 4);
  logic signed [12:0] bx0c, bx1c, by0c, by1c;
  assign bx0c = (bx0r < 0) ? 13'sd0 : bx0r;
  assign bx1c = (bx1r > 13'sd319) ? 13'sd319 : bx1r;
  assign by0c = (by0r < 0) ? 13'sd0 : by0r;
  assign by1c = (by1r > 13'sd239) ? 13'sd239 : by1r;

  logic [8:0] xmin, xmax, ymin, ymax;       // latched bbox
  logic signed [16:0] pcx0, pcy0;           // first pixel centre, 1/16 px
  assign pcx0 = $signed({4'd0, xmin, 4'd8});
  assign pcy0 = $signed({4'd0, ymin, 4'd8});

  // shared multiplier
  logic signed [17:0] ma, mb;
  logic signed [35:0] prod;
  assign prod = ma * mb;

  logic signed [51:0] acc;
  logic [5:0]  su;                           // setup step
  logic [1:0]  attr;                         // plane being set up: 0 Z, 1 I, 2 U, 3 V
  logic signed [34:0] area2;
  logic        div_start, div_busy;
  logic signed [31:0] div_q;
  raster_div #(.NW(52), .DW(36)) u_div (.clk, .rst_n, .start(div_start), .num(acc <<< 16),
                                        .den({1'b0, area2}), .busy(div_busy), .q(div_q));

  // edge registers (k = 0: v0->v1, 1: v1->v2, 2: v2->v0)
  logic signed [35:0] erow [0:2], ecur [0:2];
  logic signed [21:0] estx [0:2], esty [0:2];
  logic signed [16:0] edx, edy;              // of the edge being set up
  logic [1:0]  ek;                           // edge index during setup
  logic [1:0]  ea, eb;
  assign ea = ek;
  assign eb = (ek == 2'd2) ? 2'd0 : ek + 2'd1;
  assign edx = vx[eb] - vx[ea];
  assign edy = vy[eb] - vy[ea];

  // planes
  logic signed [31:0] gxa, gya;              // of the attribute being set up
  logic signed [31:0] gxz, gyz, gxi, gyi;
  logic signed [47:0] zrow, zc, irow, ic;
  logic signed [31:0] gxu, gyu, gxv, gyv;    // U/V slot planes (stay 0 unless UV_EN)
  logic signed [47:0] urow, uc, vrow, vc;
  logic signed [16:0] dA1, dA2;
  // explicit 17-bit operands: a u8 or u16 difference needs 10 / 17 signed bits
  logic [15:0] av0, av1, av2;                // the attribute's vertex values (u16 or zero-extended u8)
  always @(*) begin
    case (attr)
      2'd0:    begin av0 = vz[0];          av1 = vz[1];          av2 = vz[2]; end
      2'd1:    begin av0 = {8'd0, vi[0]};  av1 = {8'd0, vi[1]};  av2 = {8'd0, vi[2]}; end
      2'd2:    begin av0 = vu[0];          av1 = vu[1];          av2 = vu[2]; end
      default: begin av0 = vv[0];          av1 = vv[1];          av2 = vv[2]; end
    endcase
  end
  assign dA1 = $signed({1'b0, av1}) - $signed({1'b0, av0});
  assign dA2 = $signed({1'b0, av2}) - $signed({1'b0, av0});
  logic signed [16:0] ox, oy;                // pixel-centre offsets from v0
  assign ox = pcx0 - 17'(vx[0]);
  assign oy = pcy0 - 17'(vy[0]);

  always @(*) begin
    ma = '0; mb = '0;
    case (su)
      6'd0:  begin ma = 18'(dX1); mb = 18'(dY2); end
      6'd1:  begin ma = 18'(dY1); mb = 18'(dX2); end
      6'd4:  begin ma = 18'(edx); mb = 18'(pcy0 - 17'(vy[ea])); end
      6'd5:  begin ma = 18'(edy); mb = 18'(pcx0 - 17'(vx[ea])); end
      6'd11: begin ma = 18'(dA1); mb = 18'(dY2); end
      6'd12: begin ma = 18'(dA2); mb = 18'(dY1); end
      6'd14: begin ma = 18'(dA2); mb = 18'(dX1); end
      6'd15: begin ma = 18'(dA1); mb = 18'(dX2); end
      6'd17: begin ma = 18'($signed(gxa[31:16])); mb = 18'(ox); end   // part-selects are unsigned: re-sign
      6'd18: begin ma = $signed({2'b0, gxa[15:0]}); mb = 18'(ox); end
      6'd19: begin ma = 18'($signed(gya[31:16])); mb = 18'(oy); end
      6'd20: begin ma = $signed({2'b0, gya[15:0]}); mb = 18'(oy); end
      default: ;
    endcase
  end

  // ------------------------------------------------------------------ walker / shading
  logic [8:0]  x, y;
  logic [4:0]  cnt;                          // pixels stored in the current span (0..16)
  logic [8:0]  xl;
  logic [4:0]  sw;                           // span width
  logic        row_cont;
  logic [7:0]  z8n [0:15], zold [0:15];
  logic [7:0]  u8n [0:15], v8n [0:15];       // U/V slot, per span pixel (UV_EN only)
  logic [3:0]  idxn [0:15];
  logic [7:0]  cold [0:8];

  logic cov;
  assign cov = !ecur[0][35] && !ecur[1][35] && !ecur[2][35];

  logic signed [47:0] zsh, ish;               // full width, clamped as in the model
  logic [15:0] z16;
  logic [7:0]  z8p, i8p;
  assign zsh = zc >>> FB;
  assign ish = ic >>> FB;
  assign z16 = zsh[47] ? 16'd0 : ((zsh > 48'sd65535) ? 16'hFFFF : zsh[15:0]);
  assign z8p = z16[15:8];
  assign i8p = ish[47] ? 8'd0 : ((ish > 48'sd255) ? 8'hFF : ish[7:0]);
  logic signed [47:0] ush, vsh;
  logic [15:0] u16p, v16p;
  logic [7:0]  bu, bv;
  logic signed [17:0] uj, vj;
  logic [7:0]  u8p, v8p;                      // U16 >> 8, V16 >> 8 (clamped + optional Bayer sub-texel jitter)
  // Sub-texel ordered Bayer jitter (+/-0.5 texel) applied to u16/v16 before truncating to u8/v8
  assign ush  = uc >>> FB;
  assign vsh  = vc >>> FB;
  assign u16p = ush[47] ? 16'd0 : ((ush > 48'sd65535) ? 16'hFFFF : ush[15:0]);
  assign v16p = vsh[47] ? 16'd0 : ((vsh > 48'sd65535) ? 16'hFFFF : vsh[15:0]);
  assign bu   = {bayer(y[1:0], x[1:0]), 4'd8};
  assign bv   = {bayer(y[1:0] ^ 2'd2, x[1:0] ^ 2'd1), 4'd8};
  assign uj   = $signed({2'b00, u16p}) + (tex_jitter_en ? ($signed({10'd0, bu}) - 18'sd128) : 18'sd0);
  assign vj   = $signed({2'b00, v16p}) + (tex_jitter_en ? ($signed({10'd0, bv}) - 18'sd128) : 18'sd0);
  assign u8p  = uj[17] ? 8'd0 : ((uj > 18'sd65535) ? 8'hFF : uj[15:8]);
  assign v8p  = vj[17] ? 8'd0 : ((vj > 18'sd65535) ? 8'hFF : vj[15:8]);

  function automatic logic [3:0] bayer(input logic [1:0] yy, input logic [1:0] xx);
    case ({yy, xx})
      4'h0: bayer = 4'd0;  4'h1: bayer = 4'd8;  4'h2: bayer = 4'd2;  4'h3: bayer = 4'd10;
      4'h4: bayer = 4'd12; 4'h5: bayer = 4'd4;  4'h6: bayer = 4'd14; 4'h7: bayer = 4'd6;
      4'h8: bayer = 4'd3;  4'h9: bayer = 4'd11; 4'hA: bayer = 4'd1;  4'hB: bayer = 4'd9;
      4'hC: bayer = 4'd15; 4'hD: bayer = 4'd7;  4'hE: bayer = 4'd13; default: bayer = 4'd5;
    endcase
  endfunction
  logic [11:0] q;
  logic [8:0]  dth;
  logic [12:0] qs;
  logic [4:0]  lvl, lmax;
  logic [3:0]  idxp;
  function automatic logic [1:0] bayer2(input logic yy, input logic xx);
    case ({yy, xx})
      2'b00:   bayer2 = 2'd0;
      2'b01:   bayer2 = 2'd2;
      2'b10:   bayer2 = 2'd3;
      default: bayer2 = 2'd1;
    endcase
  endfunction

  // Ordered intensity dither: 2x2 Bayer (bayer2_en) or 4x4 Bayer, mapped onto 2^(ramp_log2+1) levels
  assign q    = ({4'd0, i8p} << ({1'b0, ramp_log2} + 3'd1)) - {4'd0, i8p};
  assign dth  = dither ? (bayer2_en ? {1'b0, bayer2(y[0], x[0]), 6'd32}
                                    : {1'b0, bayer(y[1:0], x[1:0]), 4'd8})
                       : 9'd128;
  assign qs   = {1'b0, q} + {4'd0, dth};
  assign lmax = (5'd2 << ramp_log2) - 5'd1;
  assign lvl  = (qs[12:8] > lmax) ? lmax : qs[12:8];
  assign idxp = pal_base + lvl[3:0];

  // ------------------------------------------------------------------ screendoor mask
  logic [20:0] sd_cfg_i;
  logic [15:0] sd_mask, keep_c, live_c;
  logic [3:0]  sd_pal, sd_row4, sd_rot4;
  logic        sd_match, sd_tri, sd_none, zrd;
  assign sd_cfg_i = SCREENDOOR_EN ? sd_cfg : 21'd0;
  assign sd_mask  = sd_cfg_i[15:0];
  assign sd_pal   = sd_cfg_i[19:16];
  assign sd_match = sd_cfg_i[20];
  assign sd_tri   = SCREENDOOR_EN && (sd_mask != 16'd0) && (!sd_match || (pal_base == sd_pal));
  always @(*) begin
    case (y[1:0])
      2'd0:    sd_row4 = sd_mask[3:0];
      2'd1:    sd_row4 = sd_mask[7:4];
      2'd2:    sd_row4 = sd_mask[11:8];
      default: sd_row4 = sd_mask[15:12];
    endcase
    case (xl[1:0])
      2'd0:    sd_rot4 = sd_row4;
      2'd1:    sd_rot4 = {sd_row4[0], sd_row4[3:1]};
      2'd2:    sd_rot4 = {sd_row4[1:0], sd_row4[3:2]};
      default: sd_rot4 = {sd_row4[2:0], sd_row4[3]};
    endcase
  end
  assign keep_c  = sd_tri ? ~{4{sd_rot4}} : 16'hFFFF;

  // ------------------------------------------------------------------ span evaluation
  logic [15:0] pass;
  logic [3:0]  pl, pr;
  logic        anyp, holes, need_cr;
  logic [8:0]  bx0, xpl;
  logic [3:0]  nb;                           // color bytes - 1 (0..8)
  logic [15:0] pass_c;
  logic [3:0]  pl_c, pr_c;
  logic        any_c, holes_c;
  always @(*) begin
    live_c = '0;
    pass_c = '0; any_c = 1'b0; pl_c = 4'd0; pr_c = 4'd0; holes_c = 1'b0;
    for (int i = 0; i < 16; i++) begin
      live_c[i] = (5'(i) < sw) && keep_c[i];
      pass_c[i] = live_c[i] && (!z_test || (z8n[i] < zold[i]));
    end
    for (int i = 15; i >= 0; i--) if (pass_c[i]) pl_c = 4'(i);
    for (int i = 0; i < 16; i++)  if (pass_c[i]) begin pr_c = 4'(i); any_c = 1'b1; end
    for (int i = 0; i < 16; i++)
      if (5'(i) >= {1'b0, pl_c} && 5'(i) <= {1'b0, pr_c} && !pass_c[i]) holes_c = 1'b1;
  end
  assign sd_none = sd_tri && !(|live_c);
  assign zrd     = z_test || (sd_tri && z_write);
  assign xpl = xl + {5'd0, pl};

  // ------------------------------------------------------------------ memory port
  localparam logic [1:0] W_CLRC = 2'd0, W_CLRZ = 2'd1, W_Z = 2'd2, W_C = 2'd3;
  logic [1:0] wsrc;
  logic       rd_c;                          // read target: 0 zold, 1 cold
  logic [7:0] wcnt, rcnt;

  // write data, combinational from wcnt
  logic [4:0]  zi;
  logic [10:0] d0;                           // 2*(bx0+j) - xl, true range -1..17
  logic signed [6:0] i0, i1;
  logic [3:0] n0, n1;
  logic [7:0] cb;
  always @(*) begin
    zi = {1'b0, pl} + wcnt[4:0];
    cb = cold[wcnt[3:0]];
    d0 = {1'b0, bx0, 1'b0} + {6'd0, wcnt[3:0], 1'b0} - {2'd0, xl};
    i0 = $signed(d0[6:0]);
    i1 = i0 + 7'sd1;
    n0 = (i0 >= $signed({3'd0, pl}) && i0 <= $signed({3'd0, pr}) && pass[i0[3:0]]) ? idxn[i0[3:0]] : cb[3:0];
    n1 = (i1 >= $signed({3'd0, pl}) && i1 <= $signed({3'd0, pr}) && pass[i1[3:0]]) ? idxn[i1[3:0]] : cb[7:4];
    case (wsrc)
      W_CLRC:  wdata = {ccol, ccol};
      W_CLRZ:  wdata = cz;
      W_Z:     wdata = pass[zi[3:0]] ? z8n[zi[3:0]] : zold[zi[3:0]];
      default: wdata = {n1, n0};
    endcase
  end

  // Pixel shader & 4bpp texel pipeline (textured spans wait for Z test before fetching texels)
  logic       sh_active, sh_go, sh_busy, sh_done, tex_span_en, tex_need_fetch, sh_tex_wait;
  logic [3:0] sh_i, sh_color, sh_texel;
  assign tex_span_en   = TEX_EN && UV_EN && SHADER_EN && uv_on && shade_en;
  assign tex_u         = UV_EN ? u8n[sh_i] : 8'd0;
  assign tex_v         = UV_EN ? v8n[sh_i] : 8'd0;
  assign tex_req_valid = TEX_EN && tex_span_en && sh_active && tex_need_fetch && pass[sh_i];

  // Per-triangle mipmap LOD selection from UV plane derivatives (1 texel/px = 1<<20).
  // MIP_CTRL is sampled between triangles (S_HDR), so a CSR write mid-triangle takes effect from the
  // next triangle instead of changing the LOD mid-span; tex_lod is registered (stable long before the
  // first texel request of the triangle) to keep the gradient compare out of the tex_fetch path.
  generate if (MIPMAP_EN && UV_EN) begin : g_mip
    logic [31:0] agxu, agyu, agxv, agyv, rho_u, rho_v, rho;
    logic [1:0]  raw_lod, lod_c;
    logic signed [3:0] biased_lod;
    logic [5:0]  mip_q;
    always_ff @(posedge clk or negedge rst_n) begin
      if (!rst_n) begin
        mip_q   <= 6'd0;
        tex_lod <= 2'd0;
      end else begin
        if (st == S_HDR) mip_q <= mip_cfg;
        tex_lod <= lod_c;
      end
    end
    assign agxu = gxu[31] ? (-gxu) : gxu;
    assign agyu = gyu[31] ? (-gyu) : gyu;
    assign agxv = gxv[31] ? (-gxv) : gxv;
    assign agyv = gyv[31] ? (-gyv) : gyv;
    assign rho_u = (agxu > agyu) ? agxu : agyu;
    assign rho_v = (agxv > agyv) ? agxv : agyv;
    assign rho   = (rho_u > rho_v) ? rho_u : rho_v;
    logic unused_rho_lo;
    assign unused_rho_lo = ^rho[20:0];
    always @(*) begin
      if (rho[31:23] != 9'd0) raw_lod = 2'd3;
      else if (rho[22])       raw_lod = 2'd2;
      else if (rho[21])       raw_lod = 2'd1;
      else                    raw_lod = 2'd0;
      biased_lod = $signed({2'b00, raw_lod}) + $signed({mip_q[5], mip_q[5:3]});
      if (!mip_q[0])                                lod_c = 2'd0;
      else if (biased_lod < 4'sd0)                  lod_c = 2'd0;
      else if (biased_lod > $signed({2'b00, mip_q[2:1]})) lod_c = mip_q[2:1];
      else                                          lod_c = biased_lod[1:0];
    end
  end else begin : g_nomip
    assign tex_lod = 2'd0;
    logic unused_mip_cfg;
    assign unused_mip_cfg = ^mip_cfg;
  end endgenerate
  generate if (SHADER_EN) begin : g_sh
    shader_core u_sh (.clk, .rst_n, .start(sh_go), .prog(shader_prog), .len(shader_len),
      .shade(idxn[sh_i]), .x(8'(xl + {5'd0, sh_i})), .y(y[7:0]), .z8(z8n[sh_i]), .tri_id, .frame(frame_num),
      .u(UV_EN ? u8n[sh_i] : 8'd0), .v(UV_EN ? v8n[sh_i] : 8'd0),
      .texel(tex_span_en ? sh_texel : 4'd0),            // untextured triangles read 0, never a stale texel
      .busy(sh_busy), .done(sh_done), .color(sh_color));
  end else begin : g_nosh
    assign sh_busy = 1'b0; assign sh_done = 1'b0; assign sh_color = 4'd0;
    logic unused_sh;
    assign unused_sh = ^{shader_prog, frame_num, tri_id, sh_go, sh_texel};
  end endgenerate

  // ------------------------------------------------------------------ main FSM
  // after the I plane: U/V planes next when the triangle uses the slot, else zero them
  `define RT_UV_NEXT \
    if (uv_on) begin attr <= 2'd2; su <= 6'd11; end \
    else begin \
      if (UV_EN) begin urow <= '0; gxu <= '0; gyu <= '0; vrow <= '0; gxv <= '0; gyv <= '0; end \
      su <= 6'd22; \
    end
  assign at_hdr        = (st == S_HDR);
  assign dbg_sh_active = sh_active;
  assign rf_ready      = (st == S_HDR) || (st == S_VTX) || (st == S_SKIP);
  logic [31:0] cyc;

  always_ff @(posedge clk or negedge rst_n)
    if (!rst_n) begin
      st <= S_WAIT; ret <= S_WAIT; start_pend <= 1'b1; frame_done <= 1'b0; busy <= 1'b0;
      cycles <= '0; cyc <= '0; bb <= '0; zb <= '0; cce <= 1'b0; cze <= 1'b0; ccol <= '0; cz <= '0; cy <= '0;
      pal_base <= '0; ramp_log2 <= '0; has_uv <= 1'b0; gouraud <= 1'b0; z_test <= 1'b0; z_write <= 1'b0;
      dither <= 1'b0; cull <= 1'b0; wcnt_v <= '0; shade_en <= 1'b0; tri_id <= '0;
      sh_active <= 1'b0; sh_go <= 1'b0; sh_i <= '0;
      tex_need_fetch <= 1'b0; sh_tex_wait <= 1'b0; sh_texel <= 4'd0; tex_frame_clear <= 1'b0;
      for (int k = 0; k < 3; k++) begin
        vx[k] <= '0; vy[k] <= '0; vz[k] <= '0; vi[k] <= '0; vu[k] <= '0; vv[k] <= '0; erow[k] <= '0; ecur[k] <= '0;
        estx[k] <= '0; esty[k] <= '0;
      end
      xmin <= '0; xmax <= '0; ymin <= '0; ymax <= '0; acc <= '0; su <= '0; attr <= 2'd0; area2 <= '0;
      uv_on <= 1'b0; gxu <= '0; gyu <= '0; gxv <= '0; gyv <= '0; urow <= '0; uc <= '0; vrow <= '0; vc <= '0;
      for (int k = 0; k < 16; k++) begin u8n[k] <= '0; v8n[k] <= '0; end
      div_start <= 1'b0; ek <= '0; gxa <= '0; gya <= '0; gxz <= '0; gyz <= '0; gxi <= '0; gyi <= '0;
      zrow <= '0; zc <= '0; irow <= '0; ic <= '0; x <= '0; y <= '0; cnt <= '0; xl <= '0; sw <= '0;
      row_cont <= 1'b0; pass <= '0; pl <= '0; pr <= '0; anyp <= 1'b0; holes <= 1'b0; need_cr <= 1'b0;
      bx0 <= '0; nb <= '0; wsrc <= W_CLRC; rd_c <= 1'b0; wcnt <= '0; rcnt <= '0;
      req_valid <= 1'b0; req_we <= 1'b0; req_addr <= '0; req_len <= '0;
    end else begin
      frame_done <= 1'b0;
      div_start  <= 1'b0;
      tex_frame_clear <= 1'b0;
      if (swap_ack) start_pend <= 1'b1;
      if (busy) cyc <= cyc + 1'b1;
      if (wready) wcnt <= wcnt + 1'b1;
      sh_go <= 1'b0;
      if (sh_active) begin
        if (tex_span_en) begin
          if (tex_need_fetch) begin
            if (pass[sh_i]) begin
              tex_need_fetch <= 1'b0;
              sh_tex_wait    <= 1'b1;
            end else if (sh_i == pr) begin
              sh_active      <= 1'b0;
              tex_need_fetch <= 1'b0;
            end else begin
              sh_i <= sh_i + 1'b1;
            end
          end else if (sh_tex_wait) begin
            if (tex_resp_valid) begin
              sh_tex_wait <= 1'b0;
              sh_texel    <= tex_data;
              sh_go       <= 1'b1;
            end
          end else if (sh_done) begin
            idxn[sh_i] <= sh_color;
            if (({1'b0, sh_i} + 5'd1 == sw) || (sh_i == pr)) sh_active <= 1'b0;
            else begin sh_i <= sh_i + 1'b1; tex_need_fetch <= 1'b1; end
          end
        end else if (sh_done) begin
          idxn[sh_i] <= sh_color;
          if ({1'b0, sh_i} + 5'd1 == sw) sh_active <= 1'b0;
          else begin sh_i <= sh_i + 1'b1; sh_go <= 1'b1; end
        end
      end
      if (rvalid) begin
        if (rd_c) cold[rcnt[3:0]] <= rdata; else zold[rcnt[3:0]] <= rdata;
        rcnt <= rcnt + 1'b1;
      end

      case (st)
        // ------------------------------------------------ frame start / clear
        S_WAIT: if (run && start_pend) begin
          start_pend <= 1'b0; busy <= 1'b1; cyc <= '0; tex_frame_clear <= 1'b1;
          bb <= back_base; zb <= z_base; cce <= clear_color_en; cze <= clear_z_en;
          ccol <= clear_color; cz <= clear_z; cy <= '0;
          st <= (clear_color_en || clear_z_en) ? S_CLR_C : S_HDR;
        end
        S_CLR_C: if (cce) begin
            req_valid <= 1'b1; req_we <= 1'b1; req_addr <= bb + {8'd0, cy, 8'd0}; req_len <= 8'd159;
            wsrc <= W_CLRC; wcnt <= '0; st <= S_MEM; ret <= S_CLR_Z0;
          end else st <= S_CLR_Z0;
        S_CLR_Z0: if (cze) begin
            req_valid <= 1'b1; req_we <= 1'b1; req_addr <= zb + {7'd0, cy, 9'd0}; req_len <= 8'd159;
            wsrc <= W_CLRZ; wcnt <= '0; st <= S_MEM; ret <= S_CLR_Z1;
          end else st <= S_CLR_NEXT;
        S_CLR_Z1: begin
            req_valid <= 1'b1; req_we <= 1'b1; req_addr <= zb + {7'd0, cy, 9'd0} + 25'd160; req_len <= 8'd159;
            wsrc <= W_CLRZ; wcnt <= '0; st <= S_MEM; ret <= S_CLR_NEXT;
          end
        S_CLR_NEXT: if (cy == 8'd239) st <= S_HDR; else begin cy <= cy + 1'b1; st <= S_CLR_C; end

        // ------------------------------------------------ record fetch
        S_HDR: if (rf_valid) begin
          case (rf_data[31:28])
            4'd1: begin
              pal_base <= rf_data[27:24]; ramp_log2 <= rf_data[23:22]; has_uv <= rf_data[21];
              uv_on <= UV_EN && rf_data[21];
              gouraud <= rf_data[20]; z_test <= rf_data[19]; z_write <= rf_data[18];
              dither <= rf_data[17]; cull <= rf_data[15]; wcnt_v <= '0; st <= S_VTX;
              shade_en <= rf_data[16] && SHADER_EN && (shader_len != 6'd0); tri_id <= rf_data[7:0];
            end
            4'd2: st <= S_END;
            default: ;                                   // NOP, END_ANIM: ignore
          endcase
        end
        S_VTX: if (rf_valid) begin
          case (wcnt_v)
            4'd0: begin vx[0] <= rf_data[15:0]; vy[0] <= rf_data[31:16]; end
            4'd1: begin vz[0] <= rf_data[31:16]; vi[0] <= rf_data[15:8]; end
            4'd2: begin vx[1] <= rf_data[15:0]; vy[1] <= rf_data[31:16]; end
            4'd3: begin vz[1] <= rf_data[31:16]; vi[1] <= rf_data[15:8]; end
            4'd4: begin vx[2] <= rf_data[15:0]; vy[2] <= rf_data[31:16]; end
            default: begin vz[2] <= rf_data[31:16]; vi[2] <= rf_data[15:8]; end
          endcase
          wcnt_v <= wcnt_v + 1'b1;
          if (wcnt_v == 4'd5) begin
            if (has_uv) begin wcnt_v <= '0; st <= S_SKIP; end
            else begin su <= '0; st <= S_SETUP; end
          end
        end
        S_SKIP: if (rf_valid) begin                       // U/V words: kept only when UV_EN
          if (UV_EN) begin vu[wcnt_v[1:0]] <= rf_data[15:0]; vv[wcnt_v[1:0]] <= rf_data[31:16]; end
          wcnt_v <= wcnt_v + 1'b1;
          if (wcnt_v == 4'd2) begin su <= '0; st <= S_SETUP; end
        end

        // ------------------------------------------------ setup
        S_SETUP: begin
          case (su)
            6'd0: begin acc <= 52'(prod); su <= 6'd1; end
            6'd1: begin acc <= acc - 52'(prod); su <= 6'd2; end
            6'd2: begin
              if (acc == '0) st <= S_HDR;                                   // degenerate
              else if (acc[51]) begin
                if (cull) st <= S_HDR;                                       // back face
                else begin                                                   // swap v1/v2
                  vx[1] <= vx[2]; vx[2] <= vx[1]; vy[1] <= vy[2]; vy[2] <= vy[1];
                  vz[1] <= vz[2]; vz[2] <= vz[1]; vi[1] <= vi[2]; vi[2] <= vi[1];
                  if (UV_EN) begin vu[1] <= vu[2]; vu[2] <= vu[1]; vv[1] <= vv[2]; vv[2] <= vv[1]; end
                  su <= 6'd0;
                end
              end else begin area2 <= acc[34:0]; su <= 6'd3; end
            end
            6'd3: begin
              if (bx0c > bx1c || by0c > by1c) st <= S_HDR;                  // off screen
              else begin
                xmin <= bx0c[8:0]; xmax <= bx1c[8:0]; ymin <= by0c[8:0]; ymax <= by1c[8:0];
                ek <= 2'd0; su <= 6'd4;
              end
            end
            6'd4: begin acc <= 52'(prod); su <= 6'd5; end
            6'd5: begin
              erow[ek] <= 36'(acc - 52'(prod)) - ((edy < 0 || (edy == 0 && edx > 0)) ? 36'sd0 : 36'sd1);
              estx[ek] <= -(22'(edy) <<< 4);
              esty[ek] <=  (22'(edx) <<< 4);
              if (ek == 2'd2) begin attr <= 2'd0; su <= 6'd11; end
              else begin ek <= ek + 1'b1; su <= 6'd4; end
            end
            // plane for attr: Z (attr 0) then I (attr 1, gouraud only)
            6'd11: begin acc <= 52'(prod); su <= 6'd12; end
            6'd12: begin acc <= acc - 52'(prod); su <= 6'd13; end
            6'd13: begin div_start <= 1'b1; su <= 6'd31; end
            6'd31: su <= 6'd32;                                              // divider picks up start
            6'd32: if (!div_busy) begin gxa <= div_q; su <= 6'd14; end
            6'd14: begin acc <= 52'(prod); su <= 6'd15; end
            6'd15: begin acc <= acc - 52'(prod); su <= 6'd16; end
            6'd16: begin div_start <= 1'b1; su <= 6'd33; end
            6'd33: su <= 6'd34;
            6'd34: if (!div_busy) begin gya <= div_q; su <= 6'd17; end
            6'd17: begin acc <= 52'(prod) <<< 16; su <= 6'd18; end
            6'd18: begin acc <= acc + 52'(prod); su <= 6'd19; end
            6'd19: begin acc <= acc + (52'(prod) <<< 16); su <= 6'd20; end
            6'd20: begin acc <= acc + 52'(prod); su <= 6'd21; end
            6'd21: begin
              // after Z (and I): the U/V slot planes when this triangle uses it, else zero them
              case (attr)
                2'd0: begin
                  zrow <= $signed({20'd0, vz[0], 12'd0}) + 48'(acc >>> 4); gxz <= gxa; gyz <= gya;
                  if (gouraud) begin attr <= 2'd1; su <= 6'd11; end
                  else begin
                    irow <= $signed({28'd0, vi[0], 12'd0}); gxi <= '0; gyi <= '0;
                    `RT_UV_NEXT
                  end
                end
                2'd1: begin
                  irow <= $signed({28'd0, vi[0], 12'd0}) + 48'(acc >>> 4); gxi <= gxa; gyi <= gya;
                  `RT_UV_NEXT
                end
                2'd2: begin
                  if (UV_EN) begin urow <= $signed({20'd0, vu[0], 12'd0}) + 48'(acc >>> 4); gxu <= gxa; gyu <= gya; end
                  attr <= 2'd3; su <= 6'd11;
                end
                default: begin
                  if (UV_EN) begin vrow <= $signed({20'd0, vv[0], 12'd0}) + 48'(acc >>> 4); gxv <= gxa; gyv <= gya; end
                  su <= 6'd22;
                end
              endcase
            end
            6'd22: begin y <= ymin; st <= S_ROW; end
            default: su <= 6'd0;
          endcase
        end

        // ------------------------------------------------ rows / walk
        S_ROW: begin
          for (int k = 0; k < 3; k++) ecur[k] <= erow[k];
          zc <= zrow; ic <= irow; x <= xmin; cnt <= '0; st <= S_WALK;
          if (UV_EN) begin uc <= urow; vc <= vrow; end
        end
        S_WALK: begin
          if (cov) begin
            z8n[cnt[3:0]] <= z8p; idxn[cnt[3:0]] <= idxp;
            if (UV_EN) begin u8n[cnt[3:0]] <= u8p; v8n[cnt[3:0]] <= v8p; end
            if (cnt == 5'd0) xl <= x;
            cnt <= cnt + 1'b1;
          end
          for (int k = 0; k < 3; k++) ecur[k] <= ecur[k] + 36'(estx[k]);
          zc <= zc + 48'(gxz); ic <= ic + 48'(gxi); x <= x + 1'b1;
          if (UV_EN) begin uc <= uc + 48'(gxu); vc <= vc + 48'(gxv); end
          if ((cov && cnt == 5'd15) || (!cov && cnt != 5'd0) || x == xmax) begin
            if (cov || cnt != 5'd0) begin
              sw       <= cov ? cnt + 1'b1 : cnt;
              row_cont <= cov && cnt == 5'd15 && x != xmax;
              st       <= S_SP_Z;
            end else st <= S_NEXTROW;
          end
        end
        S_NEXTROW: begin
          if (y == ymax) st <= S_HDR;
          else begin
            y <= y + 1'b1;
            for (int k = 0; k < 3; k++) erow[k] <= erow[k] + 36'(esty[k]);
            zrow <= zrow + 48'(gyz); irow <= irow + 48'(gyi);
            if (UV_EN) begin urow <= urow + 48'(gyu); vrow <= vrow + 48'(gyv); end
            st <= S_ROW;
          end
        end

        // ------------------------------------------------ span memory ops
        S_SP_Z: if (sd_none) begin
            st <= S_SP_DONE;
          end else if (zrd) begin
            if (shade_en && !tex_span_en) begin sh_active <= 1'b1; sh_i <= '0; sh_go <= 1'b1; end
            req_valid <= 1'b1; req_we <= 1'b0; req_addr <= zb + {7'd0, y, 9'd0} + {16'd0, xl};
            req_len <= {3'd0, sw - 5'd1}; rd_c <= 1'b0; rcnt <= '0; st <= S_MEM; ret <= S_SP_EVAL;
          end else begin
            if (shade_en && !tex_span_en) begin sh_active <= 1'b1; sh_i <= '0; sh_go <= 1'b1; end
            st <= S_SP_EVAL;
          end
        S_SP_EVAL: begin
          pass <= pass_c; pl <= pl_c; pr <= pr_c; anyp <= any_c; holes <= holes_c;
          need_cr <= holes_c || (xl[0] ^ pl_c[0]) || !(xl[0] ^ pr_c[0]);
          bx0 <= (xl + {5'd0, pl_c}) >> 1;
          nb  <= 4'(((xl + {5'd0, pr_c}) >> 1) - ((xl + {5'd0, pl_c}) >> 1));
          if (tex_span_en && any_c) begin
            sh_active <= 1'b1; sh_i <= pl_c; tex_need_fetch <= 1'b1; sh_tex_wait <= 1'b0;
          end
          st  <= any_c ? S_SP_CRD : S_SP_DONE;
        end
        S_SP_CRD: if (need_cr) begin
            req_valid <= 1'b1; req_we <= 1'b0; req_addr <= bb + {8'd0, y[7:0], 8'd0} + {16'd0, bx0};
            req_len <= {4'd0, nb}; rd_c <= 1'b1; rcnt <= '0; st <= S_MEM; ret <= S_SP_ZWR;
          end else st <= S_SP_ZWR;
        S_SP_ZWR: if (z_write) begin
            req_valid <= 1'b1; req_we <= 1'b1; req_addr <= zb + {7'd0, y, 9'd0} + {16'd0, xpl};
            req_len <= {4'd0, pr - pl}; wsrc <= W_Z; wcnt <= '0; st <= S_MEM; ret <= S_SP_CWR;
          end else st <= S_SP_CWR;
        S_SP_CWR: if (!sh_active) begin                  // shaded colors are ready
            req_valid <= 1'b1; req_we <= 1'b1; req_addr <= bb + {8'd0, y[7:0], 8'd0} + {16'd0, bx0};
            req_len <= {4'd0, nb}; wsrc <= W_C; wcnt <= '0; st <= S_MEM; ret <= S_SP_DONE;
          end
        S_SP_DONE: if (!sh_active) begin                 // the walker reuses idxn[]
          cnt <= '0;
          st  <= row_cont ? S_WALK : S_NEXTROW;
        end

        // ------------------------------------------------ one memory request
        S_MEM: begin
          if (req_valid && req_ready) req_valid <= 1'b0;
          if (!req_valid && done) st <= ret;
        end

        // ------------------------------------------------ end of frame
        S_END: begin
          frame_done <= 1'b1; busy <= 1'b0; cycles <= cyc; st <= S_WAIT;
        end
        default: st <= S_WAIT;
      endcase
    end

  `undef RT_UV_NEXT
  logic unused;
  assign unused = ^{ush[7:0], vsh[7:0], anyp, holes, i1[6:4], z16[7:0], qs[7:0], lvl[4], zi[4], d0[10:7],
                    sh_busy, tex_resp_valid, tex_data, sd_cfg};
endmodule
`default_nettype wire
