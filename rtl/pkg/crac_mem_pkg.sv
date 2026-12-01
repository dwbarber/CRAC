// crac_mem_pkg.sv: unified QSPI address map, 5-port mem-port protocol, PSRAM layout,
// 32 B model-triangle record format, flash image header layout, and address/field helpers.
`default_nettype none

/* verilator lint_off UNUSEDPARAM */
/* verilator lint_off UNUSEDSIGNAL */
package crac_mem_pkg;

  localparam int MEM_ADDR_W    = 25;
  localparam int MEM_LEN_W     = 8;      // bytes - 1 (1..256 B)
  localparam int MEM_MAX_BYTES = 256;

  typedef struct packed {
    logic                  we;
    logic [MEM_ADDR_W-1:0] addr;
    logic [MEM_LEN_W-1:0]  len;
  } mem_req_t;

  // Unified 25-bit address map: [24]=0 flash (CS0), [24:23]=2'b10 RAM A (CS1), 2'b11 RAM B (CS2).
  localparam logic [24:0] MEM_FLASH_BASE = 25'h000_0000;
  localparam logic [24:0] MEM_RAMA_BASE  = 25'h100_0000;
  localparam logic [24:0] MEM_RAMB_BASE  = 25'h180_0000;

  // Arbiter ports: P0 strict priority, P1..P4 round-robin.
  localparam int MEM_NPORTS       = 5;
  localparam int MEM_PORT_SCANOUT = 0;
  localparam int MEM_PORT_RASTER  = 1;
  localparam int MEM_PORT_SCENE   = 2;
  localparam int MEM_PORT_HOST    = 3;
  localparam int MEM_PORT_SPARE   = 4;

  // Sub-burst caps to honor APS6404L tCEM and 1 KiB page boundary.
  localparam int MEM_CAP_25MHZ   = 32;
  localparam int MEM_PAGE_BYTES  = 1024;

  // Default PSRAM RAM A buffer bases and row strides.
  localparam logic [24:0] FB0_DEFAULT   = MEM_RAMA_BASE + 25'h0_0000;
  localparam logic [24:0] FB1_DEFAULT   = MEM_RAMA_BASE + 25'h1_0000;
  localparam logic [24:0] Z_DEFAULT     = MEM_RAMA_BASE + 25'h2_0000;
  localparam logic [24:0] TRI_DEFAULT   = MEM_RAMA_BASE + 25'h4_0000;
  localparam logic [24:0] MODEL_DEFAULT = TRI_DEFAULT;
  localparam int FB_STRIDE_LOG2 = 8;     // 256 B/row (160 B used for 320 px x 4 bpp)
  localparam int Z_STRIDE_LOG2  = 9;     // 512 B/row (320 B used)
  localparam int MODEL_MAX_BYTES = 32'h3_C000;

  // 32 B little-endian model triangle: v0..v2 s16 Q8.8 [0..17], n0..n2 s8 Q1.7 [18..26], attr0 [27], attr1 [28].
  localparam int MT_BYTES     = 32;
  localparam int MT_LOG2      = 5;
  localparam int MT_MAX_TRIS  = 4095;
  localparam int MT_V0        = 0;
  localparam int MT_N0        = 18;
  localparam int MT_ATTR0     = 27;
  localparam int MT_ATTR1     = 28;
  localparam int MT_A0_DITHER = 7, MT_A0_GOURAUD = 6;
  localparam int MT_A1_TWO_SIDED = 1, MT_A1_SHADER = 0;

  // Flash boot image header at offset 0 (64 B header followed by payload).
  localparam logic [24:0] IMG_BASE        = MEM_FLASH_BASE;
  localparam int          IMG_HDR_BYTES   = 64;
  localparam logic [31:0] IMG_MAGIC       = 32'h4341_5243;  // "CRAC" LE
  localparam int          IMG_VERSION     = 1;

  function automatic logic is_flash(input logic [24:0] a);
    is_flash = !a[24];
  endfunction
  function automatic logic is_psram(input logic [24:0] a);
    is_psram = a[24];
  endfunction

  // 4 bpp pixel byte address (even x in low nibble).
  function automatic logic [24:0] fb_addr(input logic [24:0] base, input logic [8:0] x, input logic [7:0] y);
    fb_addr = base + {9'd0, y, 8'd0} + {17'd0, x[8:1]};
  endfunction
  function automatic logic [24:0] z_addr(input logic [24:0] base, input logic [8:0] x, input logic [7:0] y);
    z_addr = base + {8'd0, y, 9'd0} + {16'd0, x};
  endfunction
  function automatic logic [24:0] mt_addr(input logic [24:0] base, input logic [11:0] idx);
    mt_addr = base + {8'd0, idx, 5'd0};
  endfunction

  function automatic logic signed [15:0] mt_vert(input logic [255:0] t, input int k, input int c);
    mt_vert = $signed(t[8 * (MT_V0 + 6 * k + 2 * c) +: 16]);
  endfunction
  function automatic logic signed [7:0] mt_norm(input logic [255:0] t, input int k, input int c);
    mt_norm = $signed(t[8 * (MT_N0 + 3 * k + c) +: 8]);
  endfunction
  function automatic logic [7:0] mt_attr0(input logic [255:0] t);
    mt_attr0 = t[8 * MT_ATTR0 +: 8];
  endfunction
  function automatic logic [7:0] mt_attr1(input logic [255:0] t);
    mt_attr1 = t[8 * MT_ATTR1 +: 8];
  endfunction

endpackage
/* verilator lint_on UNUSEDSIGNAL */
/* verilator lint_on UNUSEDPARAM */

`default_nettype wire
