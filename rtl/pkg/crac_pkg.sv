// crac_pkg.sv: shared raster FIFO record formats, CSR offsets, and palette constants.
`default_nettype none

/* verilator lint_off UNUSEDPARAM */
package crac_pkg;

  // Raster FIFO record layouts (7 words untextured, 10 words with UV).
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
    logic [11:0] tri_id;     // [11:0]   END_FRAME bit 0 = present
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

  // CSR byte offsets: 0x000-0x160 core/PHY/display/shader, 0x200-0x224 geometry/boot.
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
  localparam logic [11:0] CSR_PARTNER_BASE   = 12'h200;
  localparam logic [11:0] CSR_GEOM_CTRL      = 12'h200;  // [0] spin_en, [1] pad_en
  localparam logic [11:0] CSR_MODEL_BASE     = 12'h204;
  localparam logic [11:0] CSR_NTRI           = 12'h208;
  localparam logic [11:0] CSR_DIST           = 12'h20C;  // Q8.8
  localparam logic [11:0] CSR_POSE           = 12'h210;  // {al, ay, ax}
  localparam logic [11:0] CSR_SPIN           = 12'h214;  // {al, ay, ax} s8/frame
  localparam logic [11:0] CSR_PAD            = 12'h218;  // RO {present, buttons[11:0]}
  localparam logic [11:0] CSR_GEOM_STAT      = 12'h21C;  // RO {rejected, emitted}
  localparam logic [11:0] CSR_GEOM_CYCLES    = 12'h220;  // RO
  localparam logic [11:0] CSR_BOOT_STATUS    = 12'h224;  // RO {err[3:0], 3'b0, done}

  localparam logic [31:0] CRAC_ID = 32'h4352_4143;       // "CRAC"

  // Default 16-entry RGB222 palette packed as 16 x 6-bit {R,G,B} entries (4 ramps x 4 levels).
  localparam logic [95:0] PALETTE_DEFAULT = 96'h6C7081B9C204E74810FEA540;
  localparam int SCAN_FIFO_DEPTH = 64;
  localparam int SRC_W = 320, SRC_H = 240, SRC_ROW_BYTES = 160;

endpackage
/* verilator lint_on UNUSEDPARAM */

`default_nettype wire
