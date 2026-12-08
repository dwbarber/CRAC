/* libcrac: freestanding C driver for the CRAC GPU (Croc RV32I side, or a host build for tests).
 *
 * Register offsets come from crac_regs.h (generated from rtl/pkg/crac_pkg.sv). Most calls queue
 * packets into the cmd_proc ring buffer in PSRAM (packet format of rtl/feeder/cmd_proc.sv and
 * cracmodel.cmdproc); nothing reaches the GPU until crac_submit() publishes CP_RB_WPTR.
 * Engine starts are followed by WAIT_IDLE on that engine, so queued work runs strictly in order.
 *
 * Build: target  -> CSRs at CRAC_CSR_BASE (default 0x2000_1000, the Croc OBI window).
 *        CRAC_HOST -> every CSR access goes through crac_host_wr/crac_host_rd (set by the test).
 */
#ifndef CRAC_H
#define CRAC_H

#include <stdint.h>
#include "crac_regs.h"

/* ---------------------------------------------------------------- CSR access */
#ifdef CRAC_HOST
typedef void (*crac_host_wr_fn)(uint32_t off, uint32_t val);
typedef uint32_t (*crac_host_rd_fn)(uint32_t off);
extern crac_host_wr_fn crac_host_wr;
extern crac_host_rd_fn crac_host_rd;
void crac_host_set_hooks(crac_host_wr_fn wr, crac_host_rd_fn rd);
static inline void crac_wr(uint32_t off, uint32_t val) { crac_host_wr(off, val); }
static inline uint32_t crac_rd(uint32_t off) { return crac_host_rd(off); }
#else
#ifndef CRAC_CSR_BASE
#define CRAC_CSR_BASE 0x20001000u
#endif
static inline void crac_wr(uint32_t off, uint32_t val) { *(volatile uint32_t *)(CRAC_CSR_BASE + off) = val; }
static inline uint32_t crac_rd(uint32_t off) { return *(volatile uint32_t *)(CRAC_CSR_BASE + off); }
#endif

/* ---------------------------------------------------------------- address map / bit fields */
#define CRAC_RAMA               0x01000000u   /* PSRAM chip A offset 0 (25-bit address space) */
#define CRAC_RAMB               0x01800000u

#define CRAC_CTRL_RUN           (1u << 0)
#define CRAC_CTRL_SCENE_OWNER   (1u << 1)
#define CRAC_CTRL_SCANOUT_EN    (1u << 2)
#define CRAC_STATUS_MEM_READY   (1u << 0)
#define CRAC_STATUS_BOOT_DONE   (1u << 7)

#define CRAC_CP_EN              (1u << 0)
#define CRAC_CP_RST_PTRS        (1u << 1)
#define CRAC_CP_BUSY            (1u << 2)
#define CRAC_CP_ERR             (1u << 3)

/* cmd_proc opcodes; header = {len_words[31:16], sub[15:8], op[7:0]} */
#define CRAC_OP_NOP             0x00u
#define CRAC_OP_SET_REG         0x01u
#define CRAC_OP_PUSH_WORDS      0x02u
#define CRAC_OP_WAIT_VSYNC      0x03u
#define CRAC_OP_WAIT_IDLE       0x04u
#define CRAC_OP_FENCE           0x05u
#define CRAC_OP_SWAP            0x06u

/* WAIT_IDLE mask = cmd_proc busy_vec {rt, mac, compute, dma, geom, raster} */
#define CRAC_BUSY_RASTER        (1u << 0)
#define CRAC_BUSY_GEOM          (1u << 1)
#define CRAC_BUSY_DMA           (1u << 2)
#define CRAC_BUSY_COMPUTE       (1u << 3)
#define CRAC_BUSY_MAC           (1u << 4)
#define CRAC_BUSY_RT            (1u << 5)
#define CRAC_BUSY_ALL           0x3Fu

/* IRQ_EXT_STATUS / IRQ_EXT_EN */
#define CRAC_IRQX_FENCE         (1u << 0)
#define CRAC_IRQX_DMA           (1u << 1)
#define CRAC_IRQX_DISPATCH      (1u << 2)
#define CRAC_IRQX_MAC           (1u << 3)
#define CRAC_IRQX_RT            (1u << 4)

#define CRAC_COPY_GO            (1u << 0)
#define CRAC_COPY_FILL          (1u << 1)
#define CRAC_COPY_BUSY          (1u << 2)
#define CRAC_COPY_DONE          (1u << 3)   /* W1C */

#define CRAC_COMP_GO            (1u << 0)
#define CRAC_COMP_BUSY          (1u << 1)
#define CRAC_COMP_DONE          (1u << 2)   /* W1C */
#define CRAC_COMP_MT            (1u << 3)   /* 2-thread latency hiding (SHADER_MT_EN builds) */
#ifndef CRAC_COMP_CTRL_EXTRA
#define CRAC_COMP_CTRL_EXTRA    0u          /* extra COMP_CTRL bits for every dispatch, e.g. CRAC_COMP_MT */
#endif
#define CRAC_COMP_MAX_PROG      48u

#define CRAC_MAC_GO             (1u << 0)
#define CRAC_MAC_ACCUM          (1u << 1)
#define CRAC_MAC_BUSY           (1u << 2)
#define CRAC_MAC_DONE           (1u << 3)   /* W1C */

#define CRAC_RT_GO              (1u << 0)
#define CRAC_RT_BUSY            (1u << 1)
#define CRAC_RT_DONE            (1u << 2)   /* W1C */
#define CRAC_RT_MODE_SHIFT      3u
#define CRAC_RT_MODE_RAYBUF     0u
#define CRAC_RT_MODE_RAYGEN     1u
#define CRAC_RT_MODE_SHADOW     2u
#define CRAC_RT_FP_EN           (1u << 5)
#define CRAC_RT_RG_ANY_HIT      (1u << 6)
#define CRAC_RT_RG_CULL_BACK    (1u << 7)
#define CRAC_RT_TMIN_SHIFT      16u
#define CRAC_RT_HIT_BYTES       8u

#define CRAC_OVL_EN             (1u << 0)
#define CRAC_OVL_KEY_SHIFT      1u
#define CRAC_OVL_MAP_SHIFT      4u
#define CRAC_OVL_MAP_DEFAULT    0x7030u     /* 1 -> 3 (white), 2 -> 0 (black), 3 -> 7 (orange) */
#define CRAC_OVL_ROW_STRIDE     128u
#define CRAC_OVL_COLS           40u

/* RT_SPAN word: [7:0] x0/2, [15:8] y0, [23:16] w/2, [31:24] h (x0 and w even) */
static inline uint32_t crac_rt_span(uint32_t x0, uint32_t y0, uint32_t w, uint32_t h)
{
    return ((x0 >> 1) & 0xFFu) | ((y0 & 0xFFu) << 8) | (((w >> 1) & 0xFFu) << 16) | ((h & 0xFFu) << 24);
}

/* RT_CTRL go word (done is cleared by the same write) */
static inline uint32_t crac_rt_ctrl(uint32_t mode, uint32_t t_min, uint32_t flags)
{
    return ((t_min & 0xFFFFu) << CRAC_RT_TMIN_SHIFT) | ((mode & 3u) << CRAC_RT_MODE_SHIFT)
         | (flags & (CRAC_RT_FP_EN | CRAC_RT_RG_ANY_HIT | CRAC_RT_RG_CULL_BACK)) | CRAC_RT_DONE | CRAC_RT_GO;
}

/* ---------------------------------------------------------------- packet encoders (pure) */
/* Each writes the packet to out[] and returns its length in words. */
static inline uint32_t crac_pkt_hdr(uint32_t op, uint32_t len_words, uint32_t sub)
{
    return ((len_words & 0xFFFFu) << 16) | ((sub & 0xFFu) << 8) | (op & 0xFFu);
}
unsigned crac_enc_nop(uint32_t *out);
unsigned crac_enc_set_reg(uint32_t *out, uint32_t addr, uint32_t val);
unsigned crac_enc_push_words(uint32_t *out, const uint32_t *words, unsigned n);
unsigned crac_enc_wait_vsync(uint32_t *out);
unsigned crac_enc_wait_idle(uint32_t *out, uint32_t mask);
unsigned crac_enc_fence(uint32_t *out, uint32_t value);
unsigned crac_enc_swap(uint32_t *out);

/* ---------------------------------------------------------------- ring buffer */
#ifndef CRAC_RB_STAGE_WORDS
#define CRAC_RB_STAGE_WORDS 32u
#endif
#define CRAC_RB_MAX_PKT     17u     /* largest packet staged at once (PUSH_WORDS chunk + header) */

typedef struct {
    uint32_t base;          /* 25-bit PSRAM byte address of the ring */
    uint32_t size;          /* bytes, power of two, 64..32768 */
    uint32_t wptr;          /* 16-bit byte offset where stage[0] goes */
    uint32_t pub;           /* last value written to CP_RB_WPTR */
    uint32_t fence;         /* last fence value queued */
    uint32_t nstage;
    uint32_t stage[CRAC_RB_STAGE_WORDS];
} crac_ring_t;

/* Poll STATUS until memory is ready; returns 0 if CSR_ID reads "CRAC", else -1. */
int crac_wait_ready(void);
/* Reset and enable cmd_proc on a ring at `base` (PSRAM address) of 2^size_log2 bytes (6..15). */
void crac_ring_init(crac_ring_t *r, uint32_t base, unsigned size_log2);
void crac_rb_put(crac_ring_t *r, const uint32_t *words, unsigned n);   /* n <= CRAC_RB_MAX_PKT */
void crac_rb_flush(crac_ring_t *r);    /* staged words -> PSRAM (waits for ring space) */
void crac_submit(crac_ring_t *r);      /* flush + publish CP_RB_WPTR */
uint32_t crac_fence(crac_ring_t *r);   /* queue FENCE(++value); returns the value */
int crac_fence_done(uint32_t value);
void crac_fence_wait(crac_ring_t *r, uint32_t value);  /* submit, then poll CP_FENCE */
void crac_finish(crac_ring_t *r);      /* fence + wait */

void crac_rb_set_reg(crac_ring_t *r, uint32_t addr, uint32_t val);
void crac_rb_push_words(crac_ring_t *r, const uint32_t *words, unsigned n);
void crac_rb_wait_idle(crac_ring_t *r, uint32_t mask);
void crac_rb_wait_vsync(crac_ring_t *r);
void crac_rb_swap(crac_ring_t *r);

/* ---------------------------------------------------------------- direct PSRAM access (Port 3) */
void crac_mem_write(uint32_t addr, const uint32_t *words, unsigned n);
void crac_mem_read(uint32_t addr, uint32_t *words, unsigned n);

/* ---------------------------------------------------------------- engines (queued) */
void crac_copy(crac_ring_t *r, uint32_t src, uint32_t dst, uint32_t len);
void crac_fill(crac_ring_t *r, uint32_t pattern, uint32_t dst, uint32_t len);

typedef struct {
    uint16_t grid_w, grid_h;
    uint32_t base0, base1;   /* PSRAM addresses */
    uint16_t arg[4];
} crac_dispatch_t;
void crac_load_kernel(crac_ring_t *r, const uint16_t *prog, unsigned n);
void crac_dispatch(crac_ring_t *r, const crac_dispatch_t *d);

typedef struct {
    uint32_t wbase, xbase, ybase;   /* PSRAM addresses: int8 W, int8 x, int32 y */
    uint16_t rows, cols;            /* 1..64 cols */
    uint16_t stride;                /* W row stride in bytes, 0 = cols */
    uint8_t  accumulate;
} crac_mac_t;
void crac_mac(crac_ring_t *r, const crac_mac_t *m);

void crac_rt_bases(crac_ring_t *r, uint32_t bvh, uint32_t tri, uint32_t cam, uint32_t hit);
/* Mode 0: `count` 16 B rays at ray_base -> 8 B hits at hit_base. */
void crac_trace(crac_ring_t *r, uint32_t ray_base, uint32_t hit_base, uint32_t count,
                uint32_t t_min, uint32_t flags);
/* Mode 1 / mode 2 over RT_SPAN (RT_FRAME_EN). flags: CRAC_RT_RG_ANY_HIT / CRAC_RT_RG_CULL_BACK. */
void crac_rt_raygen(crac_ring_t *r, uint32_t span, uint32_t t_min, uint32_t flags);
void crac_rt_shadow(crac_ring_t *r, uint32_t span, uint32_t t_min);

/* ---------------------------------------------------------------- overlay (OVERLAY_EN) */
typedef struct {
    uint32_t base;      /* PSRAM address of overlay row 0 (128 B aligned) */
    uint8_t  y0, h;     /* source-row window */
    uint8_t  key;       /* transparent value */
    uint16_t map;       /* value -> palette index, 4 b each, v0 in [3:0] */
} crac_ovl_t;
void crac_ovl_enable(crac_ring_t *r, const crac_ovl_t *o);
void crac_ovl_disable(crac_ring_t *r, const crac_ovl_t *o);
/* Draw `s` at text cell (col, row) by COPYing glyph rows from the font image (font_image layout of
 * cracmodel.overlay: 8*bpp B per glyph) to the overlay rows; '\n' returns to `col` one row down.
 * Same copy order as cracmodel.overlay.text_copy_ops. Returns glyphs drawn, or -1 if a cell falls
 * outside the 40 columns (nothing after it is drawn). */
int crac_text(crac_ring_t *r, uint32_t font_base, uint32_t buf_base, unsigned col, unsigned row,
              const char *s, unsigned bpp);

#endif
