// rt_unit.sv: wavefront BVH2 + fixed-point Moller-Trumbore ray-tracing engine.
// Bit-exact with model/cracmodel/rt_unit.py and Track M formats (.claude/work/reports/models/rt.md).
// Single shared signed 25x17 multiplier + single 45-bit serial restoring divider + 16-entry stack.
// Plugs into client_mux slot 5; additive CSRs 0x380..0x394; gated by RT_EN. Yosys 0.33 compliant.
// RT_FRAME_EN (addon/16b-rt-frame): CTRL[4:3] mode (0 ray buffer, 1 raygen, 2 shadow pass,
// 3 reserved), CTRL[5] fp_en, [6] rg_any_hit, [7] rg_cull_back, [15:8] ovf_cnt (RO);
// CSR_RT_CAM_BASE 0x398, CSR_RT_SPAN 0x39C. RT_FRAME_EN=0 compiles all of it out.
`default_nettype none
module rt_unit #(
  parameter bit RT_FRAME_EN = 1'b0
) (
  input  wire logic        clk,
  input  wire logic        rst_n,

  // CSR interface (0x380..0x394)
  input  wire logic        csr_wr,
  input  wire logic [11:0] csr_addr,
  input  wire logic [31:0] csr_wdata,
  output logic [31:0]      csr_rdata,

  // Status / IRQ
  output logic             busy,
  output logic             done_evt,

  // Memory client interface (client_mux slot 5)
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
  localparam logic [31:0] EMPTY_REF = 32'hFFFF_FFFF;

  localparam logic [4:0]
    S_IDLE       = 5'd0,
    S_RAY_REQ    = 5'd1,
    S_RAY_DATA   = 5'd2,
    S_INVD_INIT  = 5'd3,
    S_POP        = 5'd4,
    S_NODE_REQ   = 5'd5,
    S_NODE_DATA  = 5'd6,
    S_SLAB       = 5'd7,
    S_NODE_DEC   = 5'd8,
    S_LEAF_NEXT  = 5'd9,
    S_TRI_REQ    = 5'd10,
    S_TRI_DATA   = 5'd11,
    S_MT_CALC    = 5'd12,
    S_MT_TEST    = 5'd13,
    S_MT_ACC     = 5'd14,
    S_FINAL_U    = 5'd15,
    S_FINAL_V    = 5'd16,
    S_HIT_REQ    = 5'd17,
    S_HIT_DATA   = 5'd18,
    S_DIV_RUN    = 5'd19,
    // RT_FRAME_EN states
    S_CAM_REQ    = 5'd20,
    S_CAM_DATA   = 5'd21,
    S_RG_CALC    = 5'd22,
    S_SH_HREQ    = 5'd23,
    S_SH_HDATA   = 5'd24,
    S_SH_PT      = 5'd25,
    S_SH_LMAX    = 5'd26,
    S_SH_DIR     = 5'd27,
    S_SH_WREQ    = 5'd28,
    S_SH_WDATA   = 5'd29,
    S_NEXT_PIX   = 5'd30;

  localparam bit FE = RT_FRAME_EN;

  logic [4:0]  st, div_ret_st;
  logic        done_f;
  logic [15:0] t_min_reg;
  logic [24:0] bvh_base, tri_base, ray_base, hit_base;
  logic [15:0] ray_count, ray_idx;

  // Byte transfer buffer (max 32 B for BVH2 node)
  logic [7:0]  io_buf [0:31];
  logic [4:0]  io_idx;

  // Current ray fields
  logic signed [15:0] ox, oy, oz, dx, dy, dz;
  logic [15:0]        t_max, ray_flags;
  logic               any_hit, cull_back;
  logic [2:0]         d_zero;
  logic signed [23:0] inv_d [0:2];
  logic [1:0]         inv_ax;

  // Closest hit tracking
  logic               best_hit;
  logic [20:0]        t_best_q;
  logic [15:0]        best_tri, out_t, out_u, out_v;
  logic signed [43:0] best_det, best_un, best_vn;

  // 16-entry traversal stack: node_idx[11:0] + t_near[15:0]
  logic [11:0] stk_node [0:15];
  logic [15:0] stk_tn   [0:15];
  logic [4:0]  stk_sp;
  logic [11:0] cur_node;

  // Current BVH2 node decoded
  logic signed [15:0] box0 [0:5];
  logic signed [15:0] box1 [0:5];
  logic [31:0]        ref0, ref1;

  // Slab test state
  logic        slab_child;
  logic [1:0]  slab_ax;
  logic        slab_hi;
  logic        slab_miss;
  logic        slab_rdy;   // slab_mlo/slab_mhi hold (bound - origin) for slab_ax
  logic        slab_upd;   // both bound products registered; apply min/max to tn/tf
  logic        slab_fin;   // all axes applied; derive h/tn from registered tn/tf
  logic signed [19:0] slab_tn, slab_tf, slab_p0, slab_p1;
  logic signed [16:0] slab_mlo, slab_mhi;
  logic        h0, h1;
  logic [15:0] tn0, tn1;

  // Pending leaf queue (up to 2 leaves from one BVH node, visited near-first)
  logic [31:0] leaf_q0, leaf_q1;
  logic [1:0]  leaf_cnt;
  logic [26:0] cur_tri_idx;
  logic [4:0]  leaf_rem;

  // Current triangle decoded
  logic signed [15:0] e1x, e1y, e1z, e2x, e2y, e2z;
  logic [15:0]        tri_id;
  logic signed [16:0] tx, ty, tz;

  // Ordered BVH2 node decision wires (near child = a, far child = b)
  logic        nd_ha, nd_hb;
  logic [15:0] nd_tna, nd_tnb;
  logic [31:0] nd_ra, nd_rb;
  always @(*) begin
    if (h0 && h1 && (tn1 < tn0)) begin
      nd_ha = h1; nd_tna = tn1; nd_ra = ref1;
      nd_hb = h0; nd_tnb = tn0; nd_rb = ref0;
    end else begin
      nd_ha = h0; nd_tna = tn0; nd_ra = ref0;
      nd_hb = h1; nd_tnb = tn1; nd_rb = ref1;
    end
  end

  // MT state
  logic [4:0]         mt_step;
  logic signed [31:0] p_acc;
  logic signed [23:0] px, py, pz, qx, qy, qz;
  logic signed [43:0] det_r, un_r, vn_r, tn_r;

  // Shared 45-bit serial restoring divider: floor(N / D) clamped to W bits
  logic [44:0] div_rem;
  logic [43:0] div_den;
  logic [20:0] div_low, div_q;
  logic [4:0]  div_cnt;
  logic        div_neg;

  // RT_FRAME_EN state (constant and optimised away when RT_FRAME_EN=0)
  logic [1:0]         fr_mode;                  // CTRL[4:3]
  logic               fr_fp_en, fr_rg_any, fr_rg_cull; // CTRL[5], [6], [7]
  logic [7:0]         ovf_cnt;                  // CTRL[15:8]
  logic               ovf_ray;
  logic [24:0]        cam_base, hit_ptr;
  logic [7:0]         sp_x0h, sp_y0, sp_wh, sp_h; // RT_SPAN
  logic [9:0]         pix_x;                    // absolute screen x
  logic [8:0]         pix_y;                    // absolute screen y
  logic signed [15:0] cam_pos [0:2];
  logic signed [15:0] cam_blc [0:2];
  logic signed [15:0] cam_rh  [0:2];
  logic signed [15:0] cam_rv  [0:2];
  logic signed [15:0] cam_lt  [0:2];
  logic [15:0]        cam_tmax;
  logic [16:0]        sh_m;                     // max |L_c|
  logic [17:0]        sh_pow2;                  // 2^(17-n)
  logic signed [16:0] sh_l_q [0:2];             // registered L_c = light_c - P_c from S_SH_LMAX

  assign busy = (st != S_IDLE);

  always @(*) begin
    case (csr_addr)
      crac_pkg::CSR_RT_CTRL:     csr_rdata = FE ? {t_min_reg, ovf_cnt, fr_rg_cull, fr_rg_any, fr_fp_en, fr_mode, done_f, busy, 1'b0}
                                                : {t_min_reg, 13'd0, done_f, busy, 1'b0};
      crac_pkg::CSR_RT_BVH_BASE: csr_rdata = {7'd0, bvh_base};
      crac_pkg::CSR_RT_TRI_BASE: csr_rdata = {7'd0, tri_base};
      crac_pkg::CSR_RT_RAY_BASE: csr_rdata = {7'd0, ray_base};
      crac_pkg::CSR_RT_HIT_BASE: csr_rdata = {7'd0, hit_base};
      crac_pkg::CSR_RT_COUNT:    csr_rdata = {16'd0, ray_count};
      crac_pkg::CSR_RT_CAM_BASE: csr_rdata = FE ? {7'd0, cam_base} : 32'd0;
      crac_pkg::CSR_RT_SPAN:     csr_rdata = FE ? {sp_h, sp_wh, sp_y0, sp_x0h} : 32'd0;
      default:                   csr_rdata = 32'd0;
    endcase
  end

  // Frame-mode helper wires (all operands come from flops)
  logic [10:0] pix_x_end;
  logic [9:0]  pix_y_end;
  assign pix_x_end = {2'd0, sp_x0h, 1'b0} + {2'd0, sp_wh, 1'b0};
  assign pix_y_end = {2'd0, sp_y0} + {2'd0, sp_h};

  // Raygen / shadow axis select from mt_step (0..2 = x, 3..5 = y, 6..8 = z for raygen; 0..2 for shadow)
  logic [1:0] rg_ax, sh_ax;
  always @(*) begin
    if (mt_step < 5'd3)      rg_ax = 2'd0;
    else if (mt_step < 5'd6) rg_ax = 2'd1;
    else                     rg_ax = 2'd2;
    sh_ax = mt_step[1:0];
  end

  logic signed [15:0] sh_o_c, sh_d_c, sh_lt_c, sh_pos_c;
  always @(*) begin
    case (sh_ax)
      2'd0:    begin sh_o_c = ox; sh_d_c = dx; end
      2'd1:    begin sh_o_c = oy; sh_d_c = dy; end
      default: begin sh_o_c = oz; sh_d_c = dz; end
    endcase
    sh_lt_c  = (sh_ax == 2'd0) ? cam_lt[0]  : ((sh_ax == 2'd1) ? cam_lt[1]  : cam_lt[2]);
    sh_pos_c = (sh_ax == 2'd0) ? cam_pos[0] : ((sh_ax == 2'd1) ? cam_pos[1] : cam_pos[2]);
  end

  // L_c = light_c - P_c (s17) and |L_c|
  logic signed [16:0] sh_l;
  logic [16:0]        sh_l_abs;
  assign sh_l     = {sh_lt_c[15], sh_lt_c} - {sh_o_c[15], sh_o_c};
  assign sh_l_abs = sh_l[16] ? (17'd0 - sh_l) : sh_l;

  // n = bitlen(sh_m) (0..17)
  logic [4:0] sh_n;
  always @(*) begin
    sh_n = 5'd0;
    for (int i = 0; i < 17; i++) if (sh_m[i]) sh_n = 5'(i + 1);
  end

  // from_prim skip: mode 0 (fp_en, ray flags[15:2] = from_prim + 1) or mode 2 (tri_field[14:0])
  logic [13:0] fp_m0;
  logic        fp_match;
  assign fp_m0    = ray_flags[15:2] - 14'd1;
  assign fp_match = FE && (((fr_mode == 2'd0) && fr_fp_en && (ray_flags[15:2] != 14'd0) && (tri_id == {2'd0, fp_m0})) ||
                           ((fr_mode == 2'd2) && (tri_id == {1'b0, ray_flags[14:0]})));

  // Shared single time-multiplexed signed 25x17 -> 42 multiplier
  logic signed [24:0] mul_a;
  logic signed [16:0] mul_b;
  logic signed [41:0] mul_p;

  logic signed [15:0] cur_oval;
  always @(*) begin
    case (slab_ax)
      2'd0: cur_oval = ox;
      2'd1: cur_oval = oy;
      default: cur_oval = oz;
    endcase
  end

  always @(*) begin
    mul_a = 25'sd0;
    mul_b = 17'sd0;
    if (st == S_SLAB) begin
      mul_a = {inv_d[slab_ax][23], inv_d[slab_ax]};
      mul_b = slab_hi ? slab_mhi : slab_mlo;
    end else if (st == S_MT_CALC) begin
      case (mt_step)
        5'd0:  begin mul_a = {{9{e2z[15]}}, e2z}; mul_b = {dy[15], dy}; end
        5'd1:  begin mul_a = {{9{e2y[15]}}, e2y}; mul_b = {dz[15], dz}; end
        5'd2:  begin mul_a = {{9{e2x[15]}}, e2x}; mul_b = {dz[15], dz}; end
        5'd3:  begin mul_a = {{9{e2z[15]}}, e2z}; mul_b = {dx[15], dx}; end
        5'd4:  begin mul_a = {{9{e2y[15]}}, e2y}; mul_b = {dx[15], dx}; end
        5'd5:  begin mul_a = {{9{e2x[15]}}, e2x}; mul_b = {dy[15], dy}; end
        5'd6:  begin mul_a = {{9{e1z[15]}}, e1z}; mul_b = ty; end
        5'd7:  begin mul_a = {{9{e1y[15]}}, e1y}; mul_b = tz; end
        5'd8:  begin mul_a = {{9{e1x[15]}}, e1x}; mul_b = tz; end
        5'd9:  begin mul_a = {{9{e1z[15]}}, e1z}; mul_b = tx; end
        5'd10: begin mul_a = {{9{e1y[15]}}, e1y}; mul_b = tx; end
        5'd11: begin mul_a = {{9{e1x[15]}}, e1x}; mul_b = ty; end
        5'd12: begin mul_a = {px[23], px}; mul_b = {e1x[15], e1x}; end
        5'd13: begin mul_a = {py[23], py}; mul_b = {e1y[15], e1y}; end
        5'd14: begin mul_a = {pz[23], pz}; mul_b = {e1z[15], e1z}; end
        5'd15: begin mul_a = {px[23], px}; mul_b = tx; end
        5'd16: begin mul_a = {py[23], py}; mul_b = ty; end
        5'd17: begin mul_a = {pz[23], pz}; mul_b = tz; end
        5'd18: begin mul_a = {qx[23], qx}; mul_b = {dx[15], dx}; end
        5'd19: begin mul_a = {qy[23], qy}; mul_b = {dy[15], dy}; end
        5'd20: begin mul_a = {qz[23], qz}; mul_b = {dz[15], dz}; end
        5'd21: begin mul_a = {qx[23], qx}; mul_b = {e2x[15], e2x}; end
        5'd22: begin mul_a = {qy[23], qy}; mul_b = {e2y[15], e2y}; end
        5'd23: begin mul_a = {qz[23], qz}; mul_b = {e2z[15], e2z}; end
        default: ;
      endcase
    end else if (FE && (st == S_RG_CALC)) begin
      // acc_c = (blc_c <<< 8) + x*rh_c + y*rv_c
      case (mt_step)
        5'd0: begin mul_a = {{9{cam_rh[0][15]}}, cam_rh[0]}; mul_b = {7'd0, pix_x}; end
        5'd1: begin mul_a = {{9{cam_rv[0][15]}}, cam_rv[0]}; mul_b = {8'd0, pix_y}; end
        5'd3: begin mul_a = {{9{cam_rh[1][15]}}, cam_rh[1]}; mul_b = {7'd0, pix_x}; end
        5'd4: begin mul_a = {{9{cam_rv[1][15]}}, cam_rv[1]}; mul_b = {8'd0, pix_y}; end
        5'd6: begin mul_a = {{9{cam_rh[2][15]}}, cam_rh[2]}; mul_b = {7'd0, pix_x}; end
        5'd7: begin mul_a = {{9{cam_rv[2][15]}}, cam_rv[2]}; mul_b = {8'd0, pix_y}; end
        default: ;
      endcase
    end else if (FE && (st == S_SH_PT)) begin
      // t * d_c
      mul_a = {9'd0, t_max};
      mul_b = {sh_d_c[15], sh_d_c};
    end else if (FE && (st == S_SH_DIR)) begin
      // L_c * 2^(17-n) using sh_l_q registered during S_SH_LMAX
      mul_a = {7'd0, sh_pow2};
      mul_b = (sh_ax == 2'd0) ? sh_l_q[0] : ((sh_ax == 2'd1) ? sh_l_q[1] : sh_l_q[2]);
    end
  end
  assign mul_p = mul_a * mul_b;

  // Raygen accumulate: first product of an axis adds blc_c <<< 8, second adds p_acc
  logic signed [15:0] rg_blc_c;
  logic signed [31:0] rg_base, rg_sum;
  logic signed [23:0] rg_sh;
  logic signed [15:0] rg_d;
  assign rg_blc_c = (rg_ax == 2'd0) ? cam_blc[0] : ((rg_ax == 2'd1) ? cam_blc[1] : cam_blc[2]);
  assign rg_base  = (mt_step == 5'd0 || mt_step == 5'd3 || mt_step == 5'd6) ? {{8{rg_blc_c[15]}}, rg_blc_c, 8'd0} : p_acc;
  assign rg_sum   = rg_base + mul_p[31:0];
  assign rg_sh    = p_acc[31:8];
  assign rg_d     = (rg_sh < -24'sd16384) ? -16'sd16384 : ((rg_sh > 24'sd16384) ? 16'sd16384 : rg_sh[15:0]);

  // Shadow hit point: sat_s16(pos_c + ((t * d_c) >>> 14))
  logic signed [27:0] sh_psum;
  logic signed [15:0] sh_p;
  assign sh_psum = mul_p[41:14] + {{12{sh_pos_c[15]}}, sh_pos_c};
  assign sh_p    = (sh_psum < -28'sd32768) ? -16'sd32768 : ((sh_psum > 28'sd32767) ? 16'sd32767 : sh_psum[15:0]);

  // Slab product scaled >>> 10 and clamped to [-65536, 65535]
  logic signed [31:0] slab_sh;
  logic signed [19:0] slab_clamped;
  assign slab_sh = mul_p[41:10];
  assign slab_clamped = (slab_sh < -32'sd65536) ? -20'sd65536 :
                        (slab_sh >  32'sd65535) ?  20'sd65535 : slab_sh[19:0];

  // Cross-product difference for MT P and Q
  logic signed [31:0] cross_diff;
  assign cross_diff = p_acc - mul_p[31:0];

  // Serial divider step
  logic [45:0] div_try;
  assign div_try = {div_rem, div_low[20]};

  // Memory request mux
  always @(*) begin
    m_req_valid = 1'b0;
    m_req_we    = 1'b0;
    m_req_addr  = 25'd0;
    m_req_len   = 8'd0;
    case (st)
      S_RAY_REQ:  begin m_req_valid = 1'b1; m_req_we = 1'b0; m_req_addr = ray_base + {5'd0, ray_idx, 4'd0};     m_req_len = 8'd15; end
      S_NODE_REQ: begin m_req_valid = 1'b1; m_req_we = 1'b0; m_req_addr = bvh_base + {8'd0, cur_node, 5'd0};    m_req_len = 8'd31; end
      S_TRI_REQ:  begin m_req_valid = 1'b1; m_req_we = 1'b0; m_req_addr = tri_base + {cur_tri_idx[19:0], 5'd0}; m_req_len = 8'd19; end
      S_HIT_REQ:  begin m_req_valid = 1'b1; m_req_we = 1'b1;
                        m_req_addr = (FE && fr_mode != 2'd0) ? hit_ptr : (hit_base + {6'd0, ray_idx, 3'd0}); m_req_len = 8'd7; end
      S_CAM_REQ:  if (FE) begin m_req_valid = 1'b1; m_req_we = 1'b0; m_req_addr = cam_base;          m_req_len = 8'd31; end
      S_SH_HREQ:  if (FE) begin m_req_valid = 1'b1; m_req_we = 1'b0; m_req_addr = hit_ptr;           m_req_len = 8'd3;  end
      S_SH_WREQ:  if (FE) begin m_req_valid = 1'b1; m_req_we = 1'b1; m_req_addr = hit_ptr + 25'd2;   m_req_len = 8'd1;  end
      default: ;
    endcase
  end

  // Hit write bytes (shadow pass writes {tri_lo, occ, tri_hi[6:0]})
  always @(*) begin
    if (FE && st == S_SH_WDATA)
      m_wdata = io_idx[0] ? {best_hit, ray_flags[14:8]} : ray_flags[7:0];
    else case (io_idx[2:0])
      3'd0: m_wdata = out_t[7:0];
      3'd1: m_wdata = out_t[15:8];
      3'd2: m_wdata = best_tri[7:0];
      3'd3: m_wdata = best_tri[15:8];
      3'd4: m_wdata = out_u[7:0];
      3'd5: m_wdata = out_u[15:8];
      3'd6: m_wdata = out_v[7:0];
      default: m_wdata = out_v[15:8];
    endcase
  end

  // Helper wires for MT test
  logic signed [43:0] det_s, un_s, vn_s, tn_s;
  assign det_s = (det_r < 44'sd0) ? -det_r : det_r;
  assign un_s  = (det_r < 44'sd0) ? -un_r  : un_r;
  assign vn_s  = (det_r < 44'sd0) ? -vn_r  : vn_r;
  assign tn_s  = (det_r < 44'sd0) ? -tn_r  : tn_r;

  logic [16:0] t_best_grid;
  assign t_best_grid = t_best_q[20:4];
  logic [20:0] t_min_q;
  assign t_min_q = {1'b0, t_min_reg, 4'd0};

  // Current direction component for 1/d setup
  logic signed [15:0] cur_d_ax;
  logic [15:0]        abs_d_ax;
  always @(*) begin
    case (inv_ax)
      2'd0: cur_d_ax = dx;
      2'd1: cur_d_ax = dy;
      default: cur_d_ax = dz;
    endcase
    abs_d_ax = cur_d_ax[15] ? (-cur_d_ax) : cur_d_ax;
  end

  // Slab axis update wires
  logic signed [19:0] sl_lo, sl_hi, sl_tn_next, sl_tf_next;
  assign sl_lo = ((slab_p0 < slab_p1) ? slab_p0 : slab_p1) - 20'sd2;
  assign sl_hi = ((slab_p0 > slab_p1) ? slab_p0 : slab_p1) + 20'sd2;

  // Child hit / entry distance from the registered slab interval
  logic        slab_h;
  logic [15:0] slab_tn16;
  assign slab_h    = (slab_tn <= slab_tf) && (slab_tf >= $signed({4'd0, t_min_reg})) && (slab_tn <= $signed({3'd0, t_best_grid}));
  assign slab_tn16 = (slab_tn < 20'sd0) ? 16'd0 : ((slab_tn > 20'sd65535) ? 16'hFFFF : slab_tn[15:0]);
  assign sl_tn_next = (sl_lo > slab_tn) ? sl_lo : slab_tn;
  assign sl_tf_next = (sl_hi < slab_tf) ? sl_hi : slab_tf;

  logic signed [15:0] cur_bmin_ax, cur_bmax_ax;
  always @(*) begin
    if (!slab_child) begin
      case (slab_ax)
        2'd0: begin cur_bmin_ax = box0[0]; cur_bmax_ax = box0[3]; end
        2'd1: begin cur_bmin_ax = box0[1]; cur_bmax_ax = box0[4]; end
        default: begin cur_bmin_ax = box0[2]; cur_bmax_ax = box0[5]; end
      endcase
    end else begin
      case (slab_ax)
        2'd0: begin cur_bmin_ax = box1[0]; cur_bmax_ax = box1[3]; end
        2'd1: begin cur_bmin_ax = box1[1]; cur_bmax_ax = box1[4]; end
        default: begin cur_bmin_ax = box1[2]; cur_bmax_ax = box1[5]; end
      endcase
    end
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st <= S_IDLE; div_ret_st <= S_IDLE;
      done_f <= 1'b0; done_evt <= 1'b0;
      t_min_reg <= 16'd8;
      bvh_base <= 25'd0; tri_base <= 25'd0; ray_base <= 25'd0; hit_base <= 25'd0;
      ray_count <= 16'd0; ray_idx <= 16'd0;
      io_idx <= 5'd0;
      ox <= 16'sd0; oy <= 16'sd0; oz <= 16'sd0; dx <= 16'sd0; dy <= 16'sd0; dz <= 16'sd0;
      t_max <= 16'd0; ray_flags <= 16'd0; any_hit <= 1'b0; cull_back <= 1'b0;
      d_zero <= 3'd0; inv_ax <= 2'd0;
      for (int i = 0; i < 3; i++) inv_d[i] <= 24'sd0;
      best_hit <= 1'b0; t_best_q <= 21'd0; best_tri <= 16'hFFFF;
      out_t <= 16'hFFFF; out_u <= 16'd0; out_v <= 16'd0;
      best_det <= 44'sd1; best_un <= 44'sd0; best_vn <= 44'sd0;
      stk_sp <= 5'd0; cur_node <= 12'd0;
      for (int i = 0; i < 16; i++) begin stk_node[i] <= 12'd0; stk_tn[i] <= 16'd0; end
      for (int i = 0; i < 6; i++) begin box0[i] <= 16'sd0; box1[i] <= 16'sd0; end
      ref0 <= EMPTY_REF; ref1 <= EMPTY_REF;
      slab_child <= 1'b0; slab_ax <= 2'd0; slab_hi <= 1'b0; slab_miss <= 1'b0;
      slab_rdy <= 1'b0; slab_upd <= 1'b0; slab_fin <= 1'b0;
      slab_mlo <= 17'sd0; slab_mhi <= 17'sd0;
      slab_tn <= 20'sd0; slab_tf <= 20'sd0; slab_p0 <= 20'sd0; slab_p1 <= 20'sd0;
      h0 <= 1'b0; h1 <= 1'b0; tn0 <= 16'hFFFF; tn1 <= 16'hFFFF;
      leaf_q0 <= EMPTY_REF; leaf_q1 <= EMPTY_REF; leaf_cnt <= 2'd0;
      cur_tri_idx <= 27'd0; leaf_rem <= 5'd0;
      e1x <= 16'sd0; e1y <= 16'sd0; e1z <= 16'sd0;
      e2x <= 16'sd0; e2y <= 16'sd0; e2z <= 16'sd0;
      tri_id <= 16'd0; tx <= 17'sd0; ty <= 17'sd0; tz <= 17'sd0;
      mt_step <= 5'd0; p_acc <= 32'sd0;
      px <= 24'sd0; py <= 24'sd0; pz <= 24'sd0; qx <= 24'sd0; qy <= 24'sd0; qz <= 24'sd0;
      det_r <= 44'sd0; un_r <= 44'sd0; vn_r <= 44'sd0; tn_r <= 44'sd0;
      div_rem <= 45'd0; div_den <= 44'd1; div_low <= 21'd0; div_q <= 21'd0;
      div_cnt <= 5'd0; div_neg <= 1'b0;
      for (int i = 0; i < 32; i++) io_buf[i] <= 8'd0;
      fr_mode <= 2'd0; fr_fp_en <= 1'b0; fr_rg_any <= 1'b0; fr_rg_cull <= 1'b0;
      ovf_cnt <= 8'd0; ovf_ray <= 1'b0;
      cam_base <= 25'd0; hit_ptr <= 25'd0;
      sp_x0h <= 8'd0; sp_y0 <= 8'd0; sp_wh <= 8'd0; sp_h <= 8'd0;
      pix_x <= 10'd0; pix_y <= 9'd0;
      for (int i = 0; i < 3; i++) begin
        cam_pos[i] <= 16'sd0; cam_blc[i] <= 16'sd0; cam_rh[i] <= 16'sd0;
        cam_rv[i]  <= 16'sd0; cam_lt[i]  <= 16'sd0; sh_l_q[i] <= 17'sd0;
      end
      cam_tmax <= 16'd0; sh_m <= 17'd0; sh_pow2 <= 18'd0;
    end else begin
      done_evt <= 1'b0;

      if (csr_wr) begin
        case (csr_addr)
          crac_pkg::CSR_RT_CTRL: begin
            if (csr_wdata[2]) done_f <= 1'b0;
            if (!busy) begin
              if (csr_wdata[31:16] != 16'd0) t_min_reg <= csr_wdata[31:16];
              if (FE) begin
                fr_mode    <= csr_wdata[4:3];
                fr_fp_en   <= csr_wdata[5];
                fr_rg_any  <= csr_wdata[6];
                fr_rg_cull <= csr_wdata[7];
                if (csr_wdata[0]) ovf_cnt <= 8'd0;
              end
              if (csr_wdata[0]) begin
                if (FE && csr_wdata[4:3] != 2'd0) begin
                  // Mode 3 (reserved) or empty span: immediate done, no memory traffic
                  if (csr_wdata[4:3] == 2'd3 || sp_wh == 8'd0 || sp_h == 8'd0) begin
                    done_f   <= 1'b1;
                    done_evt <= 1'b1;
                  end else begin
                    st <= S_CAM_REQ;
                  end
                end else if (ray_count == 16'd0) begin
                  done_f   <= 1'b1;
                  done_evt <= 1'b1;
                end else begin
                  ray_idx <= 16'd0;
                  st      <= S_RAY_REQ;
                end
              end
            end
          end
          crac_pkg::CSR_RT_BVH_BASE: if (!busy) bvh_base <= csr_wdata[24:0];
          crac_pkg::CSR_RT_TRI_BASE: if (!busy) tri_base <= csr_wdata[24:0];
          crac_pkg::CSR_RT_RAY_BASE: if (!busy) ray_base <= csr_wdata[24:0];
          crac_pkg::CSR_RT_HIT_BASE: if (!busy) hit_base <= csr_wdata[24:0];
          crac_pkg::CSR_RT_COUNT:    if (!busy) ray_count <= csr_wdata[15:0];
          crac_pkg::CSR_RT_CAM_BASE: if (FE && !busy) cam_base <= csr_wdata[24:0];
          crac_pkg::CSR_RT_SPAN:     if (FE && !busy) begin
            sp_x0h <= csr_wdata[7:0];   sp_y0 <= csr_wdata[15:8];
            sp_wh  <= csr_wdata[23:16]; sp_h  <= csr_wdata[31:24];
          end
          default: ;
        endcase
      end

      case (st)
        // 1. Fetch 16 B ray
        S_RAY_REQ: if (m_req_ready) begin io_idx <= 5'd0; st <= S_RAY_DATA; end
        S_RAY_DATA: begin
          if (m_rvalid) begin
            io_buf[io_idx] <= m_rdata;
            io_idx         <= io_idx + 5'd1;
          end
          if (m_done) begin
            ox        <= $signed({io_buf[1],  io_buf[0]});
            oy        <= $signed({io_buf[3],  io_buf[2]});
            oz        <= $signed({io_buf[5],  io_buf[4]});
            dx        <= $signed({io_buf[7],  io_buf[6]});
            dy        <= $signed({io_buf[9],  io_buf[8]});
            dz        <= $signed({io_buf[11], io_buf[10]});
            t_max     <= {io_buf[13], io_buf[12]};
            ray_flags <= {(m_rvalid ? m_rdata : io_buf[15]), io_buf[14]};
            any_hit   <= io_buf[14][0];
            cull_back <= io_buf[14][1];
            best_hit  <= 1'b0;
            best_tri  <= 16'hFFFF;
            t_best_q  <= {1'b0, io_buf[13], io_buf[12], 4'd0};
            inv_ax    <= 2'd0;
            d_zero    <= 3'd0;
            st        <= S_INVD_INIT;
          end
        end

        // 2. Compute inv_d[0..2] = sign(d) * floor((1<<24) / |d|) via shared divider
        S_INVD_INIT: begin
          if (abs_d_ax < 16'd16) begin
            d_zero[inv_ax] <= 1'b1;
            inv_d[inv_ax]  <= 24'sd0;
            if (inv_ax == 2'd2) begin
              stk_node[0] <= 12'd0;
              stk_tn[0]   <= 16'd0;
              stk_sp      <= 5'd1;
              st          <= S_POP;
            end else begin
              inv_ax <= inv_ax + 2'd1;
            end
          end else begin
            d_zero[inv_ax] <= 1'b0;
            div_rem        <= 45'd8; // (1<<24) >> 21 = 8
            div_den        <= {28'd0, abs_d_ax};
            div_low        <= 21'd0;
            div_q          <= 21'd0;
            div_cnt        <= 5'd21;
            div_neg        <= cur_d_ax[15];
            div_ret_st     <= S_INVD_INIT;
            st             <= S_DIV_RUN;
          end
        end

        // Shared restoring divider
        S_DIV_RUN: begin
          if (div_cnt != 5'd0) begin
            if (div_try >= {2'd0, div_den}) begin
              div_rem <= div_try[44:0] - {1'b0, div_den};
              div_q   <= {div_q[19:0], 1'b1};
            end else begin
              div_rem <= div_try[44:0];
              div_q   <= {div_q[19:0], 1'b0};
            end
            div_low <= {div_low[19:0], 1'b0};
            div_cnt <= div_cnt - 5'd1;
          end else begin
            // Done dividing; route result based on div_ret_st
            if (div_ret_st == S_INVD_INIT) begin
              inv_d[inv_ax] <= div_neg ? -$signed({3'd0, div_q}) : $signed({3'd0, div_q});
              if (inv_ax == 2'd2) begin
                stk_node[0] <= 12'd0;
                stk_tn[0]   <= 16'd0;
                stk_sp      <= 5'd1;
                st          <= S_POP;
              end else begin
                inv_ax <= inv_ax + 2'd1;
                st     <= S_INVD_INIT;
              end
            end else if (div_ret_st == S_MT_ACC) begin
              st <= S_MT_ACC;
            end else if (div_ret_st == S_FINAL_U) begin
              out_u <= div_q[15:0];
              st    <= S_FINAL_V;
            end else begin
              out_v <= div_q[15:0];
              st    <= S_HIT_REQ;
            end
          end
        end

        // 3. Pop BVH node from traversal stack
        S_POP: begin
          if (stk_sp == 5'd0) begin
            if (FE) begin
              if (ovf_ray && ovf_cnt != 8'hFF) ovf_cnt <= ovf_cnt + 8'd1;
              ovf_ray <= 1'b0;
            end
            if (FE && fr_mode == 2'd2) begin
              st <= S_SH_WREQ; // shadow pass: occluded = best_hit, no u/v divides
            end else if (!best_hit) begin
              out_t    <= 16'hFFFF;
              best_tri <= 16'hFFFF;
              out_u    <= 16'd0;
              out_v    <= 16'd0;
              st       <= S_HIT_REQ;
            end else begin
              out_t <= (t_best_grid >= 17'hFFFE) ? 16'hFFFE : t_best_grid[15:0];
              st    <= S_FINAL_U;
            end
          end else begin
            stk_sp <= stk_sp - 5'd1;
            if ({1'b0, stk_tn[stk_sp[3:0] - 4'd1]} <= t_best_grid) begin
              cur_node <= stk_node[stk_sp[3:0] - 4'd1];
              st       <= S_NODE_REQ;
            end
          end
        end

        // 4. Fetch 32 B BVH2 node
        S_NODE_REQ: if (m_req_ready) begin io_idx <= 5'd0; st <= S_NODE_DATA; end
        S_NODE_DATA: begin
          if (m_rvalid) begin
            io_buf[io_idx] <= m_rdata;
            io_idx         <= io_idx + 5'd1;
          end
          if (m_done) begin
            for (int k = 0; k < 6; k++) begin
              box0[k] <= $signed({io_buf[k*2 + 1],      io_buf[k*2]});
              box1[k] <= $signed({io_buf[12 + k*2 + 1], io_buf[12 + k*2]});
            end
            ref0 <= {io_buf[27], io_buf[26], io_buf[25], io_buf[24]};
            ref1 <= {(m_rvalid ? m_rdata : io_buf[31]), io_buf[30], io_buf[29], io_buf[28]};
            h0 <= 1'b0; h1 <= 1'b0; tn0 <= 16'hFFFF; tn1 <= 16'hFFFF;
            slab_child <= 1'b0;
            slab_ax    <= 2'd0;
            slab_hi    <= 1'b0;
            slab_rdy   <= 1'b0;
            slab_upd   <= 1'b0;
            slab_fin   <= 1'b0;
            slab_miss  <= ({io_buf[27], io_buf[26], io_buf[25], io_buf[24]} == EMPTY_REF);
            slab_tn    <= {4'd0, t_min_reg};
            slab_tf    <= {3'd0, t_best_grid};
            st         <= S_SLAB;
          end
        end

        // 5. Conservative integer AABB slab test for child 0, then child 1.
        //    Per non-degenerate axis: (bound - origin) -> lo product -> hi product -> min/max
        //    update (4 cycles);
        //    after the last axis one more cycle derives h/tn from the registered interval.
        S_SLAB: begin
          if (slab_miss) begin
            // Finish current child immediately as miss
            if (!slab_child) begin
              h0 <= 1'b0; tn0 <= 16'hFFFF;
              slab_child <= 1'b1; slab_ax <= 2'd0; slab_hi <= 1'b0;
              slab_rdy   <= 1'b0; slab_upd <= 1'b0; slab_fin <= 1'b0;
              slab_miss  <= (ref1 == EMPTY_REF);
              slab_tn    <= {4'd0, t_min_reg};
              slab_tf    <= {3'd0, t_best_grid};
            end else begin
              h1 <= 1'b0; tn1 <= 16'hFFFF;
              st <= S_NODE_DEC;
            end
          end else if (slab_fin) begin
            // Child complete
            if (!slab_child) begin
              h0  <= slab_h;
              tn0 <= slab_tn16;
              slab_child <= 1'b1; slab_ax <= 2'd0; slab_hi <= 1'b0;
              slab_rdy   <= 1'b0; slab_upd <= 1'b0; slab_fin <= 1'b0;
              slab_miss  <= (ref1 == EMPTY_REF);
              slab_tn    <= {4'd0, t_min_reg};
              slab_tf    <= {3'd0, t_best_grid};
            end else begin
              h1  <= slab_h;
              tn1 <= slab_tn16;
              st  <= S_NODE_DEC;
            end
          end else if (slab_upd) begin
            slab_tn  <= sl_tn_next;
            slab_tf  <= sl_tf_next;
            slab_upd <= 1'b0;
            slab_rdy <= 1'b0;
            slab_hi  <= 1'b0;
            if (slab_ax == 2'd2) slab_fin <= 1'b1;
            else                 slab_ax  <= slab_ax + 2'd1;
          end else if (slab_rdy) begin
            if (!slab_hi) begin
              slab_p0 <= slab_clamped;
              slab_hi <= 1'b1;
            end else begin
              slab_p1  <= slab_clamped;
              slab_upd <= 1'b1;
            end
          end else if (d_zero[slab_ax]) begin
            if ((cur_oval < cur_bmin_ax) || (cur_oval > cur_bmax_ax)) begin
              slab_miss <= 1'b1;
            end else if (slab_ax == 2'd2) begin
              slab_fin <= 1'b1;
            end else begin
              slab_ax <= slab_ax + 2'd1;
              slab_hi <= 1'b0;
            end
          end else begin
            slab_mlo <= {cur_bmin_ax[15], cur_bmin_ax} - {cur_oval[15], cur_oval};
            slab_mhi <= {cur_bmax_ax[15], cur_bmax_ax} - {cur_oval[15], cur_oval};
            slab_rdy <= 1'b1;
          end
        end

        // 6. Decide near-first leaf queue + inner node stack pushes (exact match to rt_unit.py)
        S_NODE_DEC: begin
          // Push inner nodes far-first so near is on top of stack
          if (nd_ha && !nd_ra[31] && nd_hb && !nd_rb[31]) begin
            if (stk_sp < 5'd15) begin
              stk_node[stk_sp[3:0]]          <= nd_rb[11:0];
              stk_tn[stk_sp[3:0]]            <= nd_tnb;
              stk_node[stk_sp[3:0] + 4'd1]   <= nd_ra[11:0];
              stk_tn[stk_sp[3:0] + 4'd1]     <= nd_tna;
              stk_sp                         <= stk_sp + 5'd2;
            end else if (FE) begin
              ovf_ray <= 1'b1;
            end
          end else if (nd_hb && !nd_rb[31]) begin
            if (stk_sp < 5'd16) begin
              stk_node[stk_sp[3:0]] <= nd_rb[11:0];
              stk_tn[stk_sp[3:0]]   <= nd_tnb;
              stk_sp                <= stk_sp + 5'd1;
            end else if (FE) begin
              ovf_ray <= 1'b1;
            end
          end else if (nd_ha && !nd_ra[31]) begin
            if (stk_sp < 5'd16) begin
              stk_node[stk_sp[3:0]] <= nd_ra[11:0];
              stk_tn[stk_sp[3:0]]   <= nd_tna;
              stk_sp                <= stk_sp + 5'd1;
            end else if (FE) begin
              ovf_ray <= 1'b1;
            end
          end

          // Queue leaf children near-first
          if (nd_ha && nd_ra[31] && nd_hb && nd_rb[31]) begin
            leaf_q0  <= nd_ra;
            leaf_q1  <= nd_rb;
            leaf_cnt <= 2'd2;
            leaf_rem <= 5'd0;
            st       <= S_LEAF_NEXT;
          end else if (nd_ha && nd_ra[31]) begin
            leaf_q0  <= nd_ra;
            leaf_cnt <= 2'd1;
            leaf_rem <= 5'd0;
            st       <= S_LEAF_NEXT;
          end else if (nd_hb && nd_rb[31]) begin
            leaf_q0  <= nd_rb;
            leaf_cnt <= 2'd1;
            leaf_rem <= 5'd0;
            st       <= S_LEAF_NEXT;
          end else begin
            leaf_cnt <= 2'd0;
            st       <= S_POP;
          end
        end

        // 7. Iterate triangles in queued leaves
        S_LEAF_NEXT: begin
          if (leaf_rem != 5'd0) begin
            leaf_rem <= leaf_rem - 5'd1;
            st       <= S_TRI_REQ;
          end else if (leaf_cnt != 2'd0) begin
            cur_tri_idx <= leaf_q0[26:0];
            leaf_rem    <= {1'b0, leaf_q0[30:27]}; // count - 1 remaining after this first tri
            leaf_q0     <= leaf_q1;
            leaf_cnt    <= leaf_cnt - 2'd1;
            st          <= S_TRI_REQ;
          end else begin
            st <= S_POP;
          end
        end

        // 8. Fetch 20 B active triangle data
        S_TRI_REQ: if (m_req_ready) begin io_idx <= 5'd0; st <= S_TRI_DATA; end
        S_TRI_DATA: begin
          if (m_rvalid) begin
            io_buf[io_idx] <= m_rdata;
            io_idx         <= io_idx + 5'd1;
          end
          if (m_done) begin
            e1x    <= $signed({io_buf[7],  io_buf[6]});
            e1y    <= $signed({io_buf[9],  io_buf[8]});
            e1z    <= $signed({io_buf[11], io_buf[10]});
            e2x    <= $signed({io_buf[13], io_buf[12]});
            e2y    <= $signed({io_buf[15], io_buf[14]});
            e2z    <= $signed({io_buf[17], io_buf[16]});
            tri_id <= {(m_rvalid ? m_rdata : io_buf[19]), io_buf[18]};
            tx     <= {ox[15], ox} - $signed({io_buf[1][7], io_buf[1], io_buf[0]});
            ty     <= {oy[15], oy} - $signed({io_buf[3][7], io_buf[3], io_buf[2]});
            tz     <= {oz[15], oz} - $signed({io_buf[5][7], io_buf[5], io_buf[4]});
            mt_step <= 5'd0;
            det_r   <= 44'sd0; un_r <= 44'sd0; vn_r <= 44'sd0; tn_r <= 44'sd0;
            cur_tri_idx <= cur_tri_idx + 27'd1;
            st      <= S_MT_CALC;
          end
        end

        // 9. 24-cycle shared-multiplier Moller-Trumbore
        S_MT_CALC: if (FE && mt_step == 5'd0 && fp_match) begin
          st <= S_LEAF_NEXT; // from_prim: skip this triangle before MT
        end else begin
          case (mt_step)
            5'd0, 5'd2, 5'd4, 5'd6, 5'd8, 5'd10: p_acc <= mul_p[31:0];
            5'd1:  px <= cross_diff[30:7];
            5'd3:  py <= cross_diff[30:7];
            5'd5:  pz <= cross_diff[30:7];
            5'd7:  qx <= cross_diff[31:8];
            5'd9:  qy <= cross_diff[31:8];
            5'd11: qz <= cross_diff[31:8];
            5'd12, 5'd13, 5'd14: det_r <= det_r + {{2{mul_p[41]}}, mul_p};
            5'd15, 5'd16, 5'd17: un_r  <= un_r  + {{2{mul_p[41]}}, mul_p};
            5'd18, 5'd19, 5'd20: vn_r  <= vn_r  + {{2{mul_p[41]}}, mul_p};
            5'd21, 5'd22, 5'd23: tn_r  <= tn_r  + {{2{mul_p[41]}}, mul_p};
            default: ;
          endcase
          if (mt_step == 5'd23) st <= S_MT_TEST;
          else                  mt_step <= mt_step + 5'd1;
        end

        // 10. Barycentric test + deferred t divide only on hit candidates
        S_MT_TEST: begin
          if ((det_r < 44'sd0 && cull_back) || (det_s <= 44'sd0) ||
              (un_s < 44'sd0) || (vn_s < 44'sd0) ||
              ((un_s + (vn_s <<< 1)) > det_s) || (tn_s <= 44'sd0)) begin
            st <= S_LEAF_NEXT;
          end else begin
            // Save signed-flipped values and compute tq = floor((tn_s << 19) / det_s) clamped to 21b
            det_r <= det_s;
            un_r  <= un_s;
            vn_r  <= vn_s;
            if ({3'd0, tn_s[43:2]} >= {1'b0, det_s}) begin
              div_q <= 21'h1F_FFFF;
              st    <= S_MT_ACC;
            end else begin
              div_rem    <= {3'd0, tn_s[43:2]};
              div_den    <= det_s[43:0];
              div_low    <= {tn_s[1:0], 19'd0};
              div_q      <= 21'd0;
              div_cnt    <= 5'd21;
              div_ret_st <= S_MT_ACC;
              st         <= S_DIV_RUN;
            end
          end
        end

        // 11. Accept closer hit
        S_MT_ACC: begin
          if ((div_q > t_min_q) && (div_q < t_best_q)) begin
            t_best_q <= div_q;
            best_hit <= 1'b1;
            best_tri <= tri_id;
            best_det <= det_r;
            best_un  <= un_r;
            best_vn  <= vn_r;
            if (any_hit) begin
              stk_sp   <= 5'd0;
              leaf_cnt <= 2'd0;
              leaf_rem <= 5'd0;
              st       <= S_POP;
            end else begin
              st <= S_LEAF_NEXT;
            end
          end else begin
            st <= S_LEAF_NEXT;
          end
        end

        // 12. Final u16 = floor((best_un << 16) / best_det), v16 = floor((best_vn << 17) / best_det)
        S_FINAL_U: begin
          if (best_un >= best_det) begin
            out_u <= 16'hFFFF;
            st    <= S_FINAL_V;
          end else begin
            div_rem    <= {1'b0, best_un[43:0]};
            div_den    <= best_det[43:0];
            div_low    <= 21'd0;
            div_q      <= 21'd0;
            div_cnt    <= 5'd16;
            div_ret_st <= S_FINAL_U;
            st         <= S_DIV_RUN;
          end
        end

        S_FINAL_V: begin
          if ((best_vn <<< 1) >= best_det) begin
            out_v <= 16'hFFFF;
            st    <= S_HIT_REQ;
          end else begin
            div_rem    <= {best_vn[43:0], 1'b0};
            div_den    <= best_det[43:0];
            div_low    <= 21'd0;
            div_q      <= 21'd0;
            div_cnt    <= 5'd16;
            div_ret_st <= S_FINAL_V;
            st         <= S_DIV_RUN;
          end
        end

        // 13. Write 8 B hit record
        S_HIT_REQ: if (m_req_ready) begin io_idx <= 5'd0; st <= S_HIT_DATA; end
        S_HIT_DATA: begin
          if (m_wready) io_idx <= io_idx + 5'd1;
          if (m_done) begin
            if (FE && fr_mode != 2'd0) begin
              st <= S_NEXT_PIX;
            end else if (ray_idx + 16'd1 >= ray_count) begin
              done_f   <= 1'b1;
              done_evt <= 1'b1;
              st       <= S_IDLE;
            end else begin
              ray_idx <= ray_idx + 16'd1;
              st      <= S_RAY_REQ;
            end
          end
        end

        // ---- RT_FRAME_EN: modes 1 (raygen) and 2 (shadow pass) ----
        // F1. Fetch the 32 B camera record once per go
        S_CAM_REQ: if (FE && m_req_ready) begin io_idx <= 5'd0; st <= S_CAM_DATA; end
        S_CAM_DATA: if (FE) begin
          if (m_rvalid) begin
            io_buf[io_idx] <= m_rdata;
            io_idx         <= io_idx + 5'd1;
          end
          if (m_done) begin
            for (int k = 0; k < 3; k++) begin
              cam_pos[k] <= $signed({io_buf[k*2 + 1],      io_buf[k*2]});
              cam_blc[k] <= $signed({io_buf[6 + k*2 + 1],  io_buf[6 + k*2]});
              cam_rh[k]  <= $signed({io_buf[12 + k*2 + 1], io_buf[12 + k*2]});
              cam_rv[k]  <= $signed({io_buf[18 + k*2 + 1], io_buf[18 + k*2]});
              cam_lt[k]  <= $signed({io_buf[24 + k*2 + 1], io_buf[24 + k*2]});
            end
            cam_tmax <= {(m_rvalid ? m_rdata : io_buf[31]), io_buf[30]};
            pix_x    <= {1'b0, sp_x0h, 1'b0};
            pix_y    <= {1'b0, sp_y0};
            hit_ptr  <= hit_base;
            mt_step  <= 5'd0;
            st       <= (fr_mode == 2'd1) ? S_RG_CALC : S_SH_HREQ;
          end
        end

        // F2. Primary direction d_c = clamp((blc_c<<<8 + x*rh_c + y*rv_c) >>> 8, +-16384), 9 clk
        S_RG_CALC: if (FE) begin
          if (fr_mode == 2'd2 && mt_step == 5'd0 && ray_flags == 16'hFFFF) begin
            st <= S_NEXT_PIX; // shadow pass: primary miss, no trace, no write
          end else begin
            case (mt_step)
              5'd0, 5'd1, 5'd3, 5'd4, 5'd6, 5'd7: p_acc <= rg_sum;
              5'd2: dx <= rg_d;
              5'd5: dy <= rg_d;
              5'd8: dz <= rg_d;
              default: ;
            endcase
            if (mt_step == 5'd8) begin
              mt_step <= 5'd0;
              if (fr_mode == 2'd1) begin
                ox        <= cam_pos[0];
                oy        <= cam_pos[1];
                oz        <= cam_pos[2];
                t_max     <= cam_tmax;
                any_hit   <= fr_rg_any;
                cull_back <= fr_rg_cull;
                best_hit  <= 1'b0;
                best_tri  <= 16'hFFFF;
                t_best_q  <= {1'b0, cam_tmax, 4'd0};
                inv_ax    <= 2'd0;
                d_zero    <= 3'd0;
                st        <= S_INVD_INIT;
              end else begin
                st <= S_SH_PT;
              end
            end else begin
              mt_step <= mt_step + 5'd1;
            end
          end
        end

        // F3. Read t and tri_field (4 B) of the primary hit record
        S_SH_HREQ: if (FE && m_req_ready) begin io_idx <= 5'd0; st <= S_SH_HDATA; end
        S_SH_HDATA: if (FE) begin
          if (m_rvalid) begin
            io_buf[io_idx] <= m_rdata;
            io_idx         <= io_idx + 5'd1;
          end
          if (m_done) begin
            t_max     <= {io_buf[1], io_buf[0]};
            ray_flags <= {(m_rvalid ? m_rdata : io_buf[3]), io_buf[2]};
            mt_step   <= 5'd0;
            st        <= S_RG_CALC;
          end
        end

        // F4. Hit point P_c = sat_s16(pos_c + ((t * d_c) >>> 14)) into ox..oz, 3 clk
        S_SH_PT: if (FE) begin
          case (mt_step[1:0])
            2'd0:    ox <= sh_p;
            2'd1:    oy <= sh_p;
            default: oz <= sh_p;
          endcase
          if (mt_step == 5'd2) begin
            mt_step <= 5'd0;
            st      <= S_SH_LMAX;
          end else begin
            mt_step <= mt_step + 5'd1;
          end
        end

        // F5. m = max |light_c - P_c| (3 clk), then n = bitlen(m), 2^(17-n), t_max_s
        S_SH_LMAX: if (FE) begin
          if (mt_step == 5'd0) begin
            sh_l_q[0] <= sh_l;
            sh_m      <= sh_l_abs;
            mt_step   <= mt_step + 5'd1;
          end else if (mt_step != 5'd3) begin
            if (mt_step == 5'd1) sh_l_q[1] <= sh_l;
            else                 sh_l_q[2] <= sh_l;
            if (sh_l_abs > sh_m) sh_m <= sh_l_abs;
            mt_step <= mt_step + 5'd1;
          end else begin
            mt_step  <= 5'd0;
            sh_pow2  <= 18'd1 << (5'd17 - sh_n);
            t_best_q <= (sh_n >= 5'd16) ? {1'b0, 16'hFFFF, 4'd0} : {1'b0, 16'd1 << sh_n, 4'd0};
            if (sh_n == 5'd0) begin
              best_hit <= 1'b0; // light at P: not occluded, no trace
              st       <= S_SH_WREQ;
            end else begin
              st <= S_SH_DIR;
            end
          end
        end

        // F6. ds_c = (L_c * 2^(17-n)) >>> 3 into dx..dz, then trace (any_hit, no cull, from_prim)
        S_SH_DIR: if (FE) begin
          case (mt_step[1:0])
            2'd0:    dx <= mul_p[18:3];
            2'd1:    dy <= mul_p[18:3];
            default: dz <= mul_p[18:3];
          endcase
          if (mt_step == 5'd2) begin
            mt_step   <= 5'd0;
            any_hit   <= 1'b1;
            cull_back <= 1'b0;
            best_hit  <= 1'b0;
            best_tri  <= 16'hFFFF;
            inv_ax    <= 2'd0;
            d_zero    <= 3'd0;
            st        <= S_INVD_INIT;
          end else begin
            mt_step <= mt_step + 5'd1;
          end
        end

        // F7. Write {tri_lo, occluded, tri_hi[6:0]} to hit record bytes 2-3
        S_SH_WREQ: if (FE && m_req_ready) begin io_idx <= 5'd0; st <= S_SH_WDATA; end
        S_SH_WDATA: if (FE) begin
          if (m_wready) io_idx <= io_idx + 5'd1;
          if (m_done)   st     <= S_NEXT_PIX;
        end

        // F8. Advance the span row-major (x fastest)
        S_NEXT_PIX: if (FE) begin
          hit_ptr <= hit_ptr + 25'd8;
          mt_step <= 5'd0;
          if ({1'b0, pix_x} + 11'd1 == pix_x_end) begin
            pix_x <= {1'b0, sp_x0h, 1'b0};
            if ({1'b0, pix_y} + 10'd1 == pix_y_end) begin
              done_f   <= 1'b1;
              done_evt <= 1'b1;
              st       <= S_IDLE;
            end else begin
              pix_y <= pix_y + 9'd1;
              st    <= (fr_mode == 2'd1) ? S_RG_CALC : S_SH_HREQ;
            end
          end else begin
            pix_x <= pix_x + 10'd1;
            st    <= (fr_mode == 2'd1) ? S_RG_CALC : S_SH_HREQ;
          end
        end

        default: ;
      endcase
    end
  end

  logic unused_rt;
  assign unused_rt = ^{t_max, ray_flags, cur_tri_idx[26:20], cross_diff[31], cross_diff[6:0], div_try[45], leaf_q0[31]};
endmodule
`default_nettype wire
