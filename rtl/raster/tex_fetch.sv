// tex_fetch.sv: 4bpp texture reader on arbiter port P4.
// Default (TEX_CACHE_EN=0 or tiled_en=0): 1-byte last-read linear cache (tex_base + {v, u[7:1]}).
// With TEX_CACHE_EN=1 and tiled_en=1 (RASTER_OPT[2]): 4-entry direct-mapped 4x4 tiled block cache
// (8 B/tile, 2D-XOR slot index u[3:2]^v[3:2], auto-invalidated on frame_clear or tex_base change).
// With MIPMAP_EN=1 (addon/16-mipmaps): supports 4-level mip chain (256/128/64/32 at +0/+8000/+A000/+A800).
`default_nettype none
module tex_fetch #(
  parameter bit TEX_CACHE_EN = 1'b0,
  parameter bit MIPMAP_EN    = 1'b0
) (
  input  wire logic        clk,
  input  wire logic        rst_n,
  input  wire logic        frame_clear,
  input  wire logic        tiled_en,
  // lookup from raster_top
  input  wire logic        req_valid,
  input  wire logic [24:0] tex_base,
  input  wire logic [7:0]  req_u,
  input  wire logic [7:0]  req_v,
  input  wire logic [1:0]  req_lod,
  output logic             resp_valid,
  output logic [3:0]       texel_data,
  output logic             busy,
  // mem-port master on P4 (read only)
  output logic             m_req_valid,
  input  wire logic        m_req_ready,
  output logic [24:0]      m_req_addr,
  output logic [7:0]       m_req_len,
  input  wire logic        m_rvalid,
  input  wire logic [7:0]  m_rdata,
  input  wire logic        m_done
);
  typedef enum logic [1:0] {T_IDLE, T_REQ, T_DATA} tst_e;
  tst_e        st;
  logic        c_valid, q_odd;
  logic [24:0] c_addr, q_addr;
  logic [7:0]  c_data;

  logic [1:0]  eff_lod;
  logic [7:0]  mu, mv;
  logic [24:0] lookup_addr, tile_addr;
  assign eff_lod = MIPMAP_EN ? req_lod : 2'd0;

  always @(*) begin
    case (eff_lod)
      2'd1: begin
        mu          = {1'b0, req_u[7:1]};
        mv          = {1'b0, req_v[7:1]};
        lookup_addr = tex_base + 25'h008000 + {12'd0, req_v[7:1], req_u[7:2]};
        tile_addr   = tex_base + 25'h008000 + {12'd0, req_v[7:3], req_u[7:3], 3'b000};
      end
      2'd2: begin
        mu          = {2'd0, req_u[7:2]};
        mv          = {2'd0, req_v[7:2]};
        lookup_addr = tex_base + 25'h00A000 + {14'd0, req_v[7:2], req_u[7:3]};
        tile_addr   = tex_base + 25'h00A000 + {14'd0, req_v[7:4], req_u[7:4], 3'b000};
      end
      2'd3: begin
        mu          = {3'd0, req_u[7:3]};
        mv          = {3'd0, req_v[7:3]};
        lookup_addr = tex_base + 25'h00A800 + {16'd0, req_v[7:3], req_u[7:4]};
        tile_addr   = tex_base + 25'h00A800 + {16'd0, req_v[7:5], req_u[7:5], 3'b000};
      end
      default: begin
        mu          = req_u;
        mv          = req_v;
        lookup_addr = crac_mem_pkg::tex_addr(tex_base, req_u, req_v);
        tile_addr   = tex_base + {10'd0, req_v[7:2], req_u[7:2], 3'b000};
      end
    endcase
  end

  assign m_req_addr  = q_addr;
  assign busy        = (st != T_IDLE) || m_req_valid;

  generate if (TEX_CACHE_EN) begin : g_tc
    localparam int TAG_W = MIPMAP_EN ? 12 : 10;
    logic [3:0]         tc_valid;
    logic [TAG_W-1:0]   tc_tag  [0:3];
    logic [63:0]        tc_data [0:3];
    logic [17:0]        tc_base_hi;

    logic               q_tiled;
    logic [1:0]         q_slot;
    logic [TAG_W-1:0]   q_tag;
    logic [2:0]         q_in_byte, fill_cnt;

    logic [1:0]         req_slot;
    logic [TAG_W-1:0]   req_tag;
    logic [3:0]         req_nib;
    logic               base_match, tc_hit;
    logic [7:0]         done_byte;

    assign req_slot   = mu[3:2] ^ mv[3:2];
    logic [11:0]        req_tag_full;
    assign req_tag_full = {eff_lod, mv[7:2], mu[7:4]};
    assign req_tag    = req_tag_full[TAG_W-1:0];   // MIPMAP_EN=0: {mv[7:2], mu[7:4]}, as in the parent
    if (!MIPMAP_EN) begin : g_tag_nomip
      logic unused_tag_hi;
      assign unused_tag_hi = ^req_tag_full[11:10];
    end
    assign req_nib    = {mv[1:0], mu[1:0]};
    assign base_match = (tex_base[24:7] == tc_base_hi);   // obj_tex_base is 128 B aligned
    assign tc_hit     = !frame_clear && base_match && tc_valid[req_slot] && (tc_tag[req_slot] == req_tag);
    assign m_req_len  = q_tiled ? 8'd7 : 8'd0;
    assign done_byte  = (m_rvalid && (fill_cnt == q_in_byte)) ? m_rdata : tc_data[q_slot][q_in_byte * 8 +: 8];

    always_ff @(posedge clk or negedge rst_n)
      if (!rst_n) begin
        st <= T_IDLE; c_valid <= 1'b0; c_addr <= '0; c_data <= '0;
        q_odd <= 1'b0; q_addr <= '0; resp_valid <= 1'b0; texel_data <= '0; m_req_valid <= 1'b0;
        tc_valid <= 4'd0; tc_base_hi <= 18'd0;
        for (int i = 0; i < 4; i++) begin tc_tag[i] <= '0; tc_data[i] <= 64'd0; end
        q_tiled <= 1'b0; q_slot <= 2'd0; q_tag <= '0; q_in_byte <= 3'd0; fill_cnt <= 3'd0;
      end else begin
        resp_valid <= 1'b0;
        if (frame_clear) begin
          c_valid  <= 1'b0;
          tc_valid <= 4'd0;
        end

        case (st)
          T_IDLE: if (req_valid) begin
            q_odd <= mu[0];
            if (tiled_en) begin
              if (tc_hit) begin
                resp_valid <= 1'b1;
                texel_data <= tc_data[req_slot][req_nib * 4 +: 4];
              end else begin
                if (!base_match) begin
                  tc_valid   <= 4'd0;
                  tc_base_hi <= tex_base[24:7];
                end
                q_tiled     <= 1'b1;
                q_addr      <= tile_addr;
                q_slot      <= req_slot;
                q_tag       <= req_tag;
                q_in_byte   <= {mv[1:0], mu[1]};
                fill_cnt    <= 3'd0;
                m_req_valid <= 1'b1;
                st          <= T_REQ;
              end
            end else begin
              q_tiled <= 1'b0;
              q_addr  <= lookup_addr;
              if (!frame_clear && c_valid && (c_addr == lookup_addr)) begin
                resp_valid <= 1'b1;
                texel_data <= mu[0] ? c_data[7:4] : c_data[3:0];
              end else begin
                m_req_valid <= 1'b1;
                st          <= T_REQ;
              end
            end
          end
          T_REQ: if (m_req_ready) begin
            m_req_valid <= 1'b0;
            st          <= T_DATA;
          end
          T_DATA: begin
            if (q_tiled) begin
              if (m_rvalid) begin
                tc_data[q_slot][fill_cnt * 8 +: 8] <= m_rdata;
                fill_cnt <= fill_cnt + 3'd1;
              end
              if (m_done) begin
                tc_valid[q_slot] <= 1'b1;
                tc_tag[q_slot]   <= q_tag;
                resp_valid       <= 1'b1;
                texel_data       <= q_odd ? done_byte[7:4] : done_byte[3:0];
                st               <= T_IDLE;
              end
            end else begin
              if (m_rvalid) begin
                c_data  <= m_rdata;
                c_addr  <= q_addr;
                c_valid <= 1'b1;
              end
              if (m_done) begin
                resp_valid <= 1'b1;
                texel_data <= q_odd ? (m_rvalid ? m_rdata[7:4] : c_data[7:4])
                                    : (m_rvalid ? m_rdata[3:0] : c_data[3:0]);
                st <= T_IDLE;
              end
            end
          end
          default: st <= T_IDLE;
        endcase
      end
  end else begin : g_notc
    assign m_req_len = 8'd0;
    always_ff @(posedge clk or negedge rst_n)
      if (!rst_n) begin
        st <= T_IDLE; c_valid <= 1'b0; c_addr <= '0; c_data <= '0;
        q_odd <= 1'b0; q_addr <= '0; resp_valid <= 1'b0; texel_data <= '0; m_req_valid <= 1'b0;
      end else begin
        resp_valid <= 1'b0;
        if (frame_clear) c_valid <= 1'b0;

        case (st)
          T_IDLE: if (req_valid) begin
            q_odd  <= mu[0];
            q_addr <= lookup_addr;
            if (!frame_clear && c_valid && (c_addr == lookup_addr)) begin
              resp_valid <= 1'b1;
              texel_data <= mu[0] ? c_data[7:4] : c_data[3:0];
            end else begin
              m_req_valid <= 1'b1;
              st          <= T_REQ;
            end
          end
          T_REQ: if (m_req_ready) begin
            m_req_valid <= 1'b0;
            st          <= T_DATA;
          end
          T_DATA: begin
            if (m_rvalid) begin
              c_data  <= m_rdata;
              c_addr  <= q_addr;
              c_valid <= 1'b1;
            end
            if (m_done) begin
              resp_valid <= 1'b1;
              texel_data <= q_odd ? (m_rvalid ? m_rdata[7:4] : c_data[7:4])
                                  : (m_rvalid ? m_rdata[3:0] : c_data[3:0]);
              st <= T_IDLE;
            end
          end
          default: st <= T_IDLE;
        endcase
      end
    logic unused_tc;
    assign unused_tc = ^{tiled_en, tile_addr, mu[7:1], mv};
  end endgenerate

  logic unused_mip;
  assign unused_mip = ^{req_lod};
endmodule
`default_nettype wire
