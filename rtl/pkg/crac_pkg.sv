// crac_pkg.sv: shared raster FIFO record formats, CSR offsets, and display constants.
`default_nettype none

/* verilator lint_off UNUSEDPARAM */
package crac_pkg;

  // Raster FIFO record: 7 words untextured, 10 words with UVs
  localparam int REC_WORD_W   = 32;
  localparam int REC_WORDS    = 7;
  localparam int REC_WORDS_UV = 10;

  typedef enum logic [3:0] {
    OP_NOP       = 4'd0,
    OP_TRI       = 4'd1,
    OP_END_FRAME = 4'd2,
    OP_END_ANIM  = 4'd3
  } rec_op_e;

  typedef struct packed {
    rec_op_e     op;         // [31:28]
    logic [3:0]  pal_base;   // [27:24]
    logic [1:0]  ramp_log2;  // [23:22]  levels = 2^(n+1)
    logic        has_uv;     // [21]
    logic        gouraud;    // [20]
    logic        z_test;     // [19]
    logic        z_write;    // [18]
    logic        dither;     // [17]
    logic        shader;     // [16]
    logic        cull_back;  // [15]
    logic [2:0]  rsvd;       // [14:12]
    logic [11:0] tri_id;     // [11:0]  END_FRAME: bit 0 = present
  } rec_hdr_t;

  typedef struct packed {
    logic signed [15:0] y;   // s11.4
    logic signed [15:0] x;   // s11.4
  } rec_xy_t;

  typedef struct packed {
    logic [15:0] z;          // u0.16, 0 = near
    logic [7:0]  i;          // u0.8
    logic [7:0]  rsvd;
  } rec_zi_t;

  typedef struct packed {
    logic [15:0] v;          // u8.8
    logic [15:0] u;          // u8.8
  } rec_uv_t;

  // CSR byte offsets
  localparam logic [11:0] CSR_ID             = 12'h000;
  localparam logic [11:0] CSR_VERSION        = 12'h004;
  localparam logic [11:0] CSR_CTRL           = 12'h008;
  localparam logic [11:0] CSR_STATUS         = 12'h00C;
  localparam logic [11:0] CSR_IRQ_STATUS     = 12'h010;
  localparam logic [11:0] CSR_IRQ_EN         = 12'h014;
  localparam logic [11:0] CSR_FRAME_COUNT    = 12'h018;
  localparam logic [11:0] CSR_VSYNC_COUNT    = 12'h01C;
  localparam logic [11:0] CSR_UNDERRUN_COUNT = 12'h020;
  localparam logic [11:0] CSR_RASTER_CYCLES  = 12'h024;
  localparam logic [11:0] CSR_SCK_DIV        = 12'h040;
  localparam logic [11:0] CSR_SAMPLE_DLY     = 12'h044;
  localparam logic [11:0] CSR_BURST_CAP      = 12'h048;
  localparam logic [11:0] CSR_SCANOUT_CFG    = 12'h04C;
  localparam logic [11:0] CSR_CS_GAP         = 12'h050;
  localparam logic [11:0] CSR_FB0_BASE       = 12'h060;
  localparam logic [11:0] CSR_FB1_BASE       = 12'h064;
  localparam logic [11:0] CSR_Z_BASE         = 12'h068;
  localparam logic [11:0] CSR_FEED_BASE      = 12'h06C;
  localparam logic [11:0] CSR_FEED_CFG       = 12'h070;
  localparam logic [11:0] CSR_PORT3_ADDR     = 12'h080;
  localparam logic [11:0] CSR_PORT3_WDATA    = 12'h084;
  localparam logic [11:0] CSR_PORT3_RDATA    = 12'h088;
  localparam logic [11:0] CSR_PORT3_CTRL     = 12'h08C;
  localparam logic [11:0] CSR_RASTER_PUSH    = 12'h0A0;
  localparam logic [11:0] CSR_PALETTE0       = 12'h0C0;
  localparam logic [11:0] CSR_RAW_CTRL       = 12'h100;
  localparam logic [11:0] CSR_SHADER_PROG0   = 12'h140;  // 0x140-0x15C: 32 program bytes, LE
  localparam logic [11:0] CSR_SHADER_LEN     = 12'h160;
  localparam logic [11:0] CSR_RASTER_OPT     = 12'h164;  // [0]=bayer2_en, [1]=tex_jitter_en
  localparam logic [11:0] CSR_DISP_OPT       = 12'h168;  // [0]=scanline_en, [1]=soft_h_en
  localparam logic [11:0] CSR_SCREENDOOR     = 12'h16C;  // [15:0]=sd_mask (1=skip), [19:16]=sd_pal, [20]=sd_pal_match
  localparam logic [11:0] CSR_PALETTE_LO0    = 12'h180;  // 0x180-0x1BC: RGB444 low 6 bits {R1,R0,G1,G0,B1,B0}
  localparam logic [11:0] CSR_PERF_CTRL      = 12'h1C0;  // [0]=en, [1]=clr(W1P), [2]=auto_freeze, [3]=frozen(RO)
  localparam logic [11:0] CSR_PERF_RASTER_CYC  = 12'h1C4;
  localparam logic [11:0] CSR_PERF_GEOM_CYC    = 12'h1C8;
  localparam logic [11:0] CSR_PERF_TEX_STALL   = 12'h1CC;
  localparam logic [11:0] CSR_PERF_SHADER_BUSY = 12'h1D0;
  localparam logic [11:0] CSR_PERF_LINK_P0     = 12'h1D4;
  localparam logic [11:0] CSR_PERF_LINK_P1     = 12'h1D8;
  localparam logic [11:0] CSR_PERF_LINK_P2     = 12'h1DC;
  localparam logic [11:0] CSR_PERF_LINK_P3     = 12'h1E0;
  localparam logic [11:0] CSR_PERF_LINK_P4     = 12'h1E4;
  localparam logic [11:0] CSR_ANIM_CTRL        = 12'h1E8;  // [0]=pad_scene, [1]=flipbook, [2]=bounce, [3]=tex_scroll, [4]=clr(W1P), [15:8]=scene(RO), [23:16]=fb_idx(RO)
  localparam logic [11:0] CSR_ANIM_VEL         = 12'h1EC;  // [15:0]=vx(s16), [31:16]=vy(s16)
  localparam logic [11:0] CSR_ANIM_BOUNDS      = 12'h1F0;  // [15:0]=bx(u16), [31:16]=by(u16)
  localparam logic [11:0] CSR_ANIM_FLIPBOOK    = 12'h1F4;  // [15:0]=stride_256, [23:16]=nframes, [31:24]=period
  localparam logic [11:0] CSR_ANIM_TEX_SCROLL  = 12'h1F8;  // [7:0]=du(s8), [15:8]=dv(s8), [23:16]=cur_u(RO), [31:24]=cur_v(RO)
  localparam logic [11:0] CSR_PARTNER_BASE   = 12'h200;  // 0x200-0x2FF: geometry/boot/object registers
  localparam logic [11:0] CSR_GEOM_CTRL      = 12'h200;  // [0] spin_en [1] pad_en [2] near_clip_en (NEAR_CLIP_EN=1)
  localparam logic [11:0] CSR_MODEL_BASE     = 12'h204;
  localparam logic [11:0] CSR_NTRI           = 12'h208;
  localparam logic [11:0] CSR_DIST           = 12'h20C;  // Q8.8
  localparam logic [11:0] CSR_POSE           = 12'h210;  // {al, ay, ax}
  localparam logic [11:0] CSR_SPIN           = 12'h214;  // {al, ay, ax} s8 per frame
  localparam logic [11:0] CSR_PAD            = 12'h218;  // RO {present, buttons[11:0]}
  localparam logic [11:0] CSR_GEOM_STAT      = 12'h21C;  // RO {rejected, emitted}
  localparam logic [11:0] CSR_GEOM_CYCLES    = 12'h220;  // RO
  localparam logic [11:0] CSR_BOOT_STATUS    = 12'h224;  // RO {err[3:0], 3'b0, done}
  localparam logic [11:0] CSR_GEOM_ZNEAR     = 12'h228;  // Q8.8 near-plane Z (NEAR_CLIP_EN=1, default 0x0100)
  // Multi-object table & texture registers
  localparam logic [11:0] CSR_OBJ_W0         = 12'h240;  // model_base[24:0]
  localparam logic [11:0] CSR_OBJ_W1         = 12'h244;  // {pal_offset[7:0], flags[7:0], 4'b0, ntri[11:0]}
  localparam logic [11:0] CSR_OBJ_W2         = 12'h248;  // {pos_y[15:0], pos_x[15:0]}
  localparam logic [11:0] CSR_OBJ_W3         = 12'h24C;  // {scale[15:0], pos_z[15:0]}
  localparam logic [11:0] CSR_OBJ_W4         = 12'h250;  // {sp_ax[7:0], az[7:0], ay[7:0], ax[7:0]}
  localparam logic [11:0] CSR_OBJ_W5         = 12'h254;  // {tex_base_u16[15:0], sp_az[7:0], sp_ay[7:0]}
  localparam logic [11:0] CSR_OBJ_W6         = 12'h258;  // {24'b0, shader_sel[7:0]}
  localparam logic [11:0] CSR_OBJ_W7         = 12'h25C;  // reserved
  localparam logic [11:0] CSR_OBJ_CTRL       = 12'h260;  // [4:0] obj_count [8] table_sel_next [9] RO cur [10] obj_block_en [11] walker_en
  localparam logic [11:0] CSR_TABLE_BASE0    = 12'h264;
  localparam logic [11:0] CSR_TABLE_BASE1    = 12'h268;
  localparam logic [11:0] CSR_TEX_BASE       = 12'h26C;  // RO active texture PSRAM address
  // Command processor & extended IRQ controller (0x300-0x31C)
  localparam logic [11:0] CSR_CP_CTRL        = 12'h300;  // [0]=en, [1]=rst_ptrs(W1P), [2]=busy(RO), [3]=err(RO)
  localparam logic [11:0] CSR_CP_RB_BASE     = 12'h304;  // 25-bit ring buffer PSRAM base
  localparam logic [11:0] CSR_CP_RB_SIZE     = 12'h308;  // [4:0]=size_log2 (6..16, default 12 = 4 KiB)
  localparam logic [11:0] CSR_CP_RB_WPTR     = 12'h30C;  // [15:0]=host write byte offset
  localparam logic [11:0] CSR_CP_RB_RPTR     = 12'h310;  // [15:0]=GPU read byte offset (RO)
  localparam logic [11:0] CSR_CP_FENCE       = 12'h314;  // [31:0]=last completed FENCE value (RO)
  localparam logic [11:0] CSR_IRQ_EXT_STATUS = 12'h318;  // RW1C [0]=fence,[1]=dma,[2]=dispatch,[3]=mac,[4]=rt
  localparam logic [11:0] CSR_IRQ_EXT_EN     = 12'h31C;  // RW [4:0] enable mask
  // Copy/fill DMA engine (addon/11-copy-engine)
  localparam logic [11:0] CSR_COPY_CTRL      = 12'h320;  // [0]=go(W1P),[1]=fill_mode,[2]=busy(RO),[3]=done(W1C),[4]=err(W1C),[5]=flash_mode
  localparam logic [11:0] CSR_COPY_SRC       = 12'h324;  // 25-bit PSRAM/flash src addr (COPY/FLASH_COPY) or 32-bit pattern (FILL)
  localparam logic [11:0] CSR_COPY_DST       = 12'h328;  // 25-bit PSRAM dst addr
  localparam logic [11:0] CSR_COPY_LEN       = 12'h32C;  // [19:0]=byte count
  // Compute dispatcher, LSU & 16-bit kernel core (addon/12-compute)
  localparam logic [11:0] CSR_COMP_CTRL      = 12'h340;  // [0]=go(W1P),[1]=busy(RO),[2]=done(W1C)
  localparam logic [11:0] CSR_COMP_GRID      = 12'h344;  // [15:0]=grid_w,[31:16]=grid_h
  localparam logic [11:0] CSR_COMP_BASE0     = 12'h348;  // 25-bit PSRAM base 0
  localparam logic [11:0] CSR_COMP_BASE1     = 12'h34C;  // 25-bit PSRAM base 1
  localparam logic [11:0] CSR_COMP_ARG01     = 12'h350;  // [15:0]=arg0,[31:16]=arg1
  localparam logic [11:0] CSR_COMP_ARG23     = 12'h354;  // [15:0]=arg2,[31:16]=arg3
  localparam logic [11:0] CSR_COMP_PIDX      = 12'h358;  // [5:0]=prog write index (auto-inc on PDATA)
  localparam logic [11:0] CSR_COMP_PDATA     = 12'h35C;  // [15:0]=16-bit instruction write
  // Tensor streaming int8 MAC unit (addon/13-tensor)
  localparam logic [11:0] CSR_MAC_CTRL       = 12'h360;  // [0]=go(W1P),[1]=accumulate,[2]=busy(RO),[3]=done(W1C)
  localparam logic [11:0] CSR_MAC_WBASE      = 12'h364;  // 25-bit PSRAM int8 weight matrix base
  localparam logic [11:0] CSR_MAC_XBASE      = 12'h368;  // 25-bit PSRAM int8 input vector base
  localparam logic [11:0] CSR_MAC_YBASE      = 12'h36C;  // 25-bit PSRAM int32 output vector base
  localparam logic [11:0] CSR_MAC_DIMS       = 12'h370;  // [15:0]=rows,[31:16]=cols (1..64)
  localparam logic [11:0] CSR_MAC_STRIDE     = 12'h374;  // [15:0]=W row byte stride (0=cols)
  // Ray-tracing BVH2 + fixed-point MT unit (addon/14-rt-unit)
  localparam logic [11:0] CSR_RT_CTRL        = 12'h380;  // [0]=go(W1P),[1]=busy(RO),[2]=done(W1C),[31:16]=t_min
  localparam logic [11:0] CSR_RT_BVH_BASE    = 12'h384;  // 25-bit PSRAM BVH2 node base
  localparam logic [11:0] CSR_RT_TRI_BASE    = 12'h388;  // 25-bit PSRAM triangle base
  localparam logic [11:0] CSR_RT_RAY_BASE    = 12'h38C;  // 25-bit PSRAM ray-in buffer base
  localparam logic [11:0] CSR_RT_HIT_BASE    = 12'h390;  // 25-bit PSRAM hit-out buffer base
  localparam logic [11:0] CSR_RT_COUNT       = 12'h394;  // [15:0]=ray count
  // RT frame mode (addon/16b-rt-frame, RT_FRAME_EN)
  localparam logic [11:0] CSR_RT_CAM_BASE    = 12'h398;  // 25-bit PSRAM camera record base (32 B)
  localparam logic [11:0] CSR_RT_SPAN        = 12'h39C;  // [7:0]=x0/2,[15:8]=y0,[23:16]=w/2,[31:24]=h
  // Mipmap LOD control (addon/16-mipmaps)
  localparam logic [11:0] CSR_MIP_CTRL       = 12'h3A0;  // [0]=mip_en,[2:1]=max_lod,[5:3]=lod_bias(s3)
  // Overlay plane (addon/17-overlay, OVERLAY_EN); CTRL/BASE/WIN take effect at the next vsync
  localparam logic [11:0] CSR_OVL_CTRL       = 12'h3A4;  // [0]=en,[2:1]=key,[19:4]=map (4b per value, v0 at [7:4])
  localparam logic [11:0] CSR_OVL_BASE       = 12'h3A8;  // [24:7]=PSRAM base of overlay row 0 (128 B row stride)
  localparam logic [11:0] CSR_OVL_WIN        = 12'h3AC;  // [7:0]=y0,[15:8]=h (source rows)
  localparam logic [11:0] CSR_OVL_STATUS     = 12'h3B0;  // [15:0]=misses (RO, write clears),[16]=frame_on,[17]=dma_running

  localparam logic [31:0] CRAC_ID = 32'h4352_4143;       // "CRAC"

  // Default 16-entry RGB222 palette: 4 ramps x 4 levels (grey, red, green, blue), 6b/entry packed
  localparam logic [95:0] PALETTE_DEFAULT = 96'h6C7081B9C204E74810FEA540;
  localparam int SCAN_FIFO_DEPTH = 64;
  localparam int SRC_W = 320, SRC_H = 240, SRC_ROW_BYTES = 160;

  // Chip iteration profiles (crac_top STAGE parameter). STAGE_NONE uses the individual *_EN parameters;
  // every named stage is a strict superset of the previous one and ORs its features onto those parameters.
  //   C: screen-door, perf counters, tiled texture cache, mipmaps, animation (RGB444 via PAL_RGB_BITS=12)
  //   D: C + command processor, copy/fill DMA, 1 bpp overlay (Croc CPU through crac_croc_top)
  //   E: D + compute, 2-thread compute, tensor MAC
  //   F: E + RT unit, RT frame mode, 2 bpp overlay (second PSRAM bus: build on crac_chip_core_bus2)
  localparam int STAGE_NONE = 0;
  localparam int STAGE_C    = 3;
  localparam int STAGE_D    = 4;
  localparam int STAGE_E    = 5;
  localparam int STAGE_F    = 6;

endpackage
/* verilator lint_on UNUSEDPARAM */

`default_nettype wire
