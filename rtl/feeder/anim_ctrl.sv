// anim_ctrl.sv: front-end animation engine (gamepad scene select, flipbook, velocity/bounce, tex scroll).
// Pure additive block (CSRs 0x1E8..0x1F8) wired in crac_core without touching partner rtl/geom/*.
`default_nettype none
module anim_ctrl (
  input  wire logic               clk,
  input  wire logic               rst_n,
  input  wire logic               csr_wr,
  input  wire logic [11:0]        csr_addr,
  input  wire logic [31:0]        csr_wdata,
  output logic [31:0]             csr_rdata,
  input  wire logic               evt_frame_done,
  input  wire logic [11:0]        pad_btn,
  input  wire logic               pad_present,
  output logic                    scene_ovr,
  output logic                    scene_sel,
  output logic [24:0]             model_off,
  output logic signed [15:0]      pos_dx,
  output logic signed [15:0]      pos_dy,
  output logic [7:0]              scroll_u,
  output logic [7:0]              scroll_v
);
  logic        pad_scene_en, flipbook_en, bounce_en, tex_scroll_en;
  logic [7:0]  cur_scene, cur_fb_idx, fb_div, nframes, period;
  logic        prev_l, prev_r;
  logic signed [15:0] vx, vy, cur_vx, cur_vy, off_x, off_y;
  logic [14:0] bx, by;
  logic [15:0] stride_256;
  logic [24:0] fb_off;
  logic [7:0]  du, dv, su, sv;

  logic l_now, r_now, l_rise, r_rise;
  assign l_now  = pad_present && pad_btn[10];
  assign r_now  = pad_present && pad_btn[11];
  assign l_rise = l_now && !prev_l;
  assign r_rise = r_now && !prev_r;

  logic signed [16:0] nx, ny, bxs, bys;
  assign bxs = $signed({2'b00, bx});
  assign bys = $signed({2'b00, by});
  assign nx  = {off_x[15], off_x} + {cur_vx[15], cur_vx};
  assign ny  = {off_y[15], off_y} + {cur_vy[15], cur_vy};

  logic [7:0] lim;
  assign lim = (period != 8'd0) ? (period - 8'd1) : 8'd0;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      pad_scene_en <= 1'b0; flipbook_en <= 1'b0; bounce_en <= 1'b0; tex_scroll_en <= 1'b0;
      cur_scene <= 8'd0; prev_l <= 1'b0; prev_r <= 1'b0;
      vx <= 16'sd0; vy <= 16'sd0; cur_vx <= 16'sd0; cur_vy <= 16'sd0;
      off_x <= 16'sd0; off_y <= 16'sd0; bx <= 15'd0; by <= 15'd0;
      stride_256 <= 16'd0; nframes <= 8'd0; period <= 8'd0;
      fb_div <= 8'd0; cur_fb_idx <= 8'd0; fb_off <= 25'd0;
      du <= 8'd0; dv <= 8'd0; su <= 8'd0; sv <= 8'd0;
    end else begin
      prev_l <= l_now;
      prev_r <= r_now;
      if (csr_wr) begin
        case (csr_addr)
          crac_pkg::CSR_ANIM_CTRL: begin
            pad_scene_en  <= csr_wdata[0];
            flipbook_en   <= csr_wdata[1];
            bounce_en     <= csr_wdata[2];
            tex_scroll_en <= csr_wdata[3];
            if (csr_wdata[4]) begin
              cur_scene  <= 8'd0;
              off_x      <= 16'sd0; off_y <= 16'sd0;
              cur_vx     <= vx;     cur_vy <= vy;
              fb_div     <= 8'd0;   cur_fb_idx <= 8'd0; fb_off <= 25'd0;
              su         <= 8'd0;   sv <= 8'd0;
            end
          end
          crac_pkg::CSR_ANIM_VEL: begin
            vx     <= $signed(csr_wdata[15:0]);
            vy     <= $signed(csr_wdata[31:16]);
            cur_vx <= $signed(csr_wdata[15:0]);
            cur_vy <= $signed(csr_wdata[31:16]);
          end
          crac_pkg::CSR_ANIM_BOUNDS: begin
            bx <= csr_wdata[14:0];
            by <= csr_wdata[30:16];
          end
          crac_pkg::CSR_ANIM_FLIPBOOK: begin
            stride_256 <= csr_wdata[15:0];
            nframes    <= csr_wdata[23:16];
            period     <= csr_wdata[31:24];
          end
          crac_pkg::CSR_ANIM_TEX_SCROLL: begin
            du <= csr_wdata[7:0];
            dv <= csr_wdata[15:8];
          end
          default: ;
        endcase
      end else begin
        if (pad_scene_en) begin
          if (r_rise)      cur_scene <= cur_scene + 8'd1;
          else if (l_rise) cur_scene <= cur_scene - 8'd1;
        end
        if (evt_frame_done) begin
          if (flipbook_en && (nframes > 8'd1)) begin
            if (fb_div >= lim) begin
              fb_div <= 8'd0;
              if ((cur_fb_idx + 8'd1) >= nframes) begin
                cur_fb_idx <= 8'd0;
                fb_off     <= 25'd0;
              end else begin
                cur_fb_idx <= cur_fb_idx + 8'd1;
                fb_off     <= fb_off + {1'b0, stride_256, 8'd0};
              end
            end else begin
              fb_div <= fb_div + 8'd1;
            end
          end
          if (bounce_en) begin
            if (nx > bxs) begin
              off_x  <= $signed({1'b0, bx});
              cur_vx <= -cur_vx;
            end else if (nx < -bxs) begin
              off_x  <= -$signed({1'b0, bx});
              cur_vx <= -cur_vx;
            end else begin
              off_x <= nx[15:0];
            end
            if (ny > bys) begin
              off_y  <= $signed({1'b0, by});
              cur_vy <= -cur_vy;
            end else if (ny < -bys) begin
              off_y  <= -$signed({1'b0, by});
              cur_vy <= -cur_vy;
            end else begin
              off_y <= ny[15:0];
            end
          end
          if (tex_scroll_en) begin
            su <= su + du;
            sv <= sv + dv;
          end
        end
      end
    end
  end

  assign scene_ovr = pad_scene_en;
  assign scene_sel = pad_scene_en ? cur_scene[0] : 1'b0;
  assign model_off = flipbook_en ? fb_off : 25'd0;
  assign pos_dx    = bounce_en ? off_x : 16'sd0;
  assign pos_dy    = bounce_en ? off_y : 16'sd0;
  assign scroll_u  = tex_scroll_en ? su : 8'd0;
  assign scroll_v  = tex_scroll_en ? sv : 8'd0;

  always @(*) begin
    csr_rdata = 32'd0;
    case (csr_addr)
      crac_pkg::CSR_ANIM_CTRL:       csr_rdata = {8'd0, cur_fb_idx, cur_scene, 4'd0, tex_scroll_en, bounce_en, flipbook_en, pad_scene_en};
      crac_pkg::CSR_ANIM_VEL:        csr_rdata = {vy, vx};
      crac_pkg::CSR_ANIM_BOUNDS:     csr_rdata = {1'b0, by, 1'b0, bx};
      crac_pkg::CSR_ANIM_FLIPBOOK:   csr_rdata = {period, nframes, stride_256};
      crac_pkg::CSR_ANIM_TEX_SCROLL: csr_rdata = {sv, su, dv, du};
      default:                       csr_rdata = 32'd0;
    endcase
  end

  logic unused;
  assign unused = ^{pad_btn[9:0]};
endmodule
`default_nettype wire
