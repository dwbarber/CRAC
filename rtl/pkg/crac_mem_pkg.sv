// crac_mem_pkg.sv: unified memory map, PSRAM layout, arbiter port IDs, and model/object table formats.
// Mem-port protocol: assert req_valid until req_ready with stable req_we/addr/len (bytes - 1);
// reads return bytes via rvalid/rdata with no back-pressure; writes advance on wready; done pulses once on completion.
`default_nettype none

/* verilator lint_off UNUSEDPARAM */
/* verilator lint_off UNUSEDSIGNAL */
package crac_mem_pkg;

  // ---------------------------------------------------------------- mem-port widths
  localparam int MEM_ADDR_W    = 25;
  localparam int MEM_LEN_W     = 8;      // bytes - 1
  localparam int MEM_MAX_BYTES = 256;

  typedef struct packed {
    logic                  we;
    logic [MEM_ADDR_W-1:0] addr;
    logic [MEM_LEN_W-1:0]  len;          // bytes - 1
  } mem_req_t;

  // ---------------------------------------------------------------- unified address map
  localparam logic [24:0] MEM_FLASH_BASE = 25'h000_0000;   // W25Q128 (CS0), 16 MB, read-only
  localparam logic [24:0] MEM_RAMA_BASE  = 25'h100_0000;   // APS6404L A (CS1), 8 MB
  localparam logic [24:0] MEM_RAMB_BASE  = 25'h180_0000;   // APS6404L B (CS2), 8 MB

  // ---------------------------------------------------------------- arbiter ports
  // P0 strict priority; P1..P4 round-robin. P2 routes to boot_fsm until boot_done.
  localparam int MEM_NPORTS       = 5;
  localparam int MEM_PORT_SCANOUT = 0;
  localparam int MEM_PORT_RASTER  = 1;
  localparam int MEM_PORT_SCENE   = 2;
  localparam int MEM_PORT_HOST    = 3;
  localparam int MEM_PORT_SPARE   = 4;

  // ---------------------------------------------------------------- burst limits
  localparam int MEM_CAP_25MHZ   = 32;
  localparam int MEM_PAGE_BYTES  = 1024;

  // ---------------------------------------------------------------- PSRAM map
  localparam logic [24:0] FB0_DEFAULT   = MEM_RAMA_BASE + 25'h0_0000;
  localparam logic [24:0] FB1_DEFAULT   = MEM_RAMA_BASE + 25'h1_0000;
  localparam logic [24:0] Z_DEFAULT     = MEM_RAMA_BASE + 25'h2_0000;
  localparam logic [24:0] TRI_DEFAULT   = MEM_RAMA_BASE + 25'h4_0000;
  localparam logic [24:0] MODEL_DEFAULT = TRI_DEFAULT;
  localparam logic [24:0] TABLE0_DEFAULT = MEM_RAMA_BASE + 25'h3_E000; // double-buffered object table slot 0
  localparam logic [24:0] TABLE1_DEFAULT = MEM_RAMA_BASE + 25'h3_E200; // double-buffered object table slot 1
  localparam logic [24:0] TEX_DEFAULT    = MEM_RAMB_BASE;              // 256x256 4 bpp textures (32 KiB each)
  localparam int FB_STRIDE_LOG2 = 8;     // 256 B per color row (160 used)
  localparam int Z_STRIDE_LOG2  = 9;     // 512 B per Z8 row (320 used)
  localparam int TEX_STRIDE_LOG2 = 7;    // 128 B per 256-px 4 bpp texture row
  localparam int MODEL_MAX_BYTES = 32'h3_C000;

  // ---------------------------------------------------------------- model triangle layouts
  // 32 B untextured: 0..17 v0..v2 s16 Q8.8, 18..26 n0..n2 s8 Q1.7, 27 attr0, 28 attr1, 29..31 reserved
  // 48 B textured: adds 32..43 u0,v0..u2,v2 u16 Q8.8, 44..47 reserved
  localparam int MT_BYTES     = 32;
  localparam int MT_UV_BYTES  = 48;
  localparam int MT_LOG2      = 5;
  localparam int MT_MAX_TRIS  = 4095;
  localparam int MT_V0        = 0;
  localparam int MT_N0        = 18;
  localparam int MT_ATTR0     = 27;
  localparam int MT_ATTR1     = 28;
  localparam int MT_U0        = 32;
  localparam int MT_A0_DITHER = 7, MT_A0_GOURAUD = 6;
  localparam int MT_A1_TWO_SIDED = 1, MT_A1_SHADER = 0;

  // Object table entry (32 B = 8 x 32-bit LE words):
  //   W0: model_base[24:0] | W1: {pal_offset[7:0], flags[7:0], 4'b0, ntri[11:0]}
  //   W2: {pos_y, pos_x} s16 Q8.8 | W3: {scale u16 Q8.8, pos_z s16 Q8.8}
  //   W4: {sp_ax, az, ay, ax} | W5: {tex_base_u16, sp_az, sp_ay} | W6: {24'b0, shader_sel}
  localparam int OBJ_ENTRY_BYTES = 32;
  localparam int OBJ_MAX_COUNT   = 16;

  // ---------------------------------------------------------------- flash image header
  localparam logic [24:0] IMG_BASE        = MEM_FLASH_BASE;
  localparam int          IMG_HDR_BYTES   = 64;
  localparam logic [31:0] IMG_MAGIC       = 32'h4341_5243;
  localparam int          IMG_VERSION     = 1;
  localparam int          IMG_VERSION_V2  = 2;

  // ---------------------------------------------------------------- helpers
  function automatic logic is_flash(input logic [24:0] a);
    is_flash = !a[24];
  endfunction
  function automatic logic is_psram(input logic [24:0] a);
    is_psram = a[24];
  endfunction

  function automatic logic [24:0] fb_addr(input logic [24:0] base, input logic [8:0] x, input logic [7:0] y);
    fb_addr = base + {9'd0, y, 8'd0} + {17'd0, x[8:1]};
  endfunction
  function automatic logic [24:0] z_addr(input logic [24:0] base, input logic [8:0] x, input logic [7:0] y);
    z_addr = base + {8'd0, y, 9'd0} + {16'd0, x};
  endfunction
  function automatic logic [24:0] tex_addr(input logic [24:0] base, input logic [7:0] u, input logic [7:0] v);
    tex_addr = base + {10'd0, v, u[7:1]};
  endfunction
  function automatic logic [24:0] mt_addr(input logic [24:0] base, input logic [11:0] idx);
    mt_addr = base + {8'd0, idx, 5'd0};
  endfunction
  function automatic logic [24:0] mt_uv_addr(input logic [24:0] base, input logic [11:0] idx);
    mt_uv_addr = base + {8'd0, idx, 5'd0} + {9'd0, idx, 4'd0};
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
  function automatic logic [15:0] mt_u(input logic [95:0] uv, input int k);
    mt_u = uv[32 * k +: 16];
  endfunction
  function automatic logic [15:0] mt_v(input logic [95:0] uv, input int k);
    mt_v = uv[32 * k + 16 +: 16];
  endfunction

endpackage
/* verilator lint_on UNUSEDSIGNAL */
/* verilator lint_on UNUSEDPARAM */

`default_nettype wire
