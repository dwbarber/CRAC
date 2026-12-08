/* libcrac implementation (freestanding: no libc; memset/memcpy provided for gcc on the target). */
#include "crac.h"

#ifdef CRAC_HOST
crac_host_wr_fn crac_host_wr;
crac_host_rd_fn crac_host_rd;
void crac_host_set_hooks(crac_host_wr_fn wr, crac_host_rd_fn rd)
{
    crac_host_wr = wr;
    crac_host_rd = rd;
}
/* Exported copies of the inline helpers for the ctypes tests. */
uint32_t crac_host_rt_span(uint32_t x0, uint32_t y0, uint32_t w, uint32_t h) { return crac_rt_span(x0, y0, w, h); }
uint32_t crac_host_rt_ctrl(uint32_t mode, uint32_t t_min, uint32_t flags) { return crac_rt_ctrl(mode, t_min, flags); }
#else
/* gcc may emit calls to these for struct copies / clears even with -ffreestanding. */
void *memset(void *d, int c, unsigned long n)
{
    unsigned char *p = (unsigned char *)d;
    while (n--)
        *p++ = (unsigned char)c;
    return d;
}

void *memcpy(void *d, const void *s, unsigned long n)
{
    unsigned char *p = (unsigned char *)d;
    const unsigned char *q = (const unsigned char *)s;
    while (n--)
        *p++ = *q++;
    return d;
}
#endif

/* ---------------------------------------------------------------- packet encoders */
unsigned crac_enc_nop(uint32_t *out)
{
    out[0] = crac_pkt_hdr(CRAC_OP_NOP, 0, 0);
    return 1;
}

unsigned crac_enc_set_reg(uint32_t *out, uint32_t addr, uint32_t val)
{
    out[0] = crac_pkt_hdr(CRAC_OP_SET_REG, 2, 0);
    out[1] = addr & 0xFFFu;
    out[2] = val;
    return 3;
}

unsigned crac_enc_push_words(uint32_t *out, const uint32_t *words, unsigned n)
{
    out[0] = crac_pkt_hdr(CRAC_OP_PUSH_WORDS, n, 0);
    for (unsigned i = 0; i < n; i++)
        out[1 + i] = words[i];
    return 1 + n;
}

unsigned crac_enc_wait_vsync(uint32_t *out)
{
    out[0] = crac_pkt_hdr(CRAC_OP_WAIT_VSYNC, 0, 0);
    return 1;
}

unsigned crac_enc_wait_idle(uint32_t *out, uint32_t mask)
{
    out[0] = crac_pkt_hdr(CRAC_OP_WAIT_IDLE, 1, 0);
    out[1] = mask & 0xFFu;
    return 2;
}

unsigned crac_enc_fence(uint32_t *out, uint32_t value)
{
    out[0] = crac_pkt_hdr(CRAC_OP_FENCE, 1, 0);
    out[1] = value;
    return 2;
}

unsigned crac_enc_swap(uint32_t *out)
{
    out[0] = crac_pkt_hdr(CRAC_OP_SWAP, 0, 0);
    return 1;
}

/* ---------------------------------------------------------------- direct PSRAM access */
static void p3_flush(void)
{
    crac_wr(CRAC_CSR_PORT3_CTRL, 1u);
    while (crac_rd(CRAC_CSR_PORT3_CTRL) & 2u) {
    }
}

void crac_mem_write(uint32_t addr, const uint32_t *words, unsigned n)
{
    crac_wr(CRAC_CSR_PORT3_ADDR, addr);
    for (unsigned i = 0; i < n; i++)
        crac_wr(CRAC_CSR_PORT3_WDATA, words[i]);
    p3_flush();
}

void crac_mem_read(uint32_t addr, uint32_t *words, unsigned n)
{
    crac_wr(CRAC_CSR_PORT3_ADDR, addr);
    for (unsigned i = 0; i < n; i++)
        words[i] = crac_rd(CRAC_CSR_PORT3_RDATA);
}

/* ---------------------------------------------------------------- ring buffer */
int crac_wait_ready(void)
{
    while (!(crac_rd(CRAC_CSR_STATUS) & CRAC_STATUS_MEM_READY)) {
    }
    return crac_rd(CRAC_CSR_ID) == CRAC_ID_VALUE ? 0 : -1;
}

void crac_ring_init(crac_ring_t *r, uint32_t base, unsigned size_log2)
{
    if (size_log2 < 6)
        size_log2 = 6;
    if (size_log2 > 15)
        size_log2 = 15;
    crac_wr(CRAC_CSR_CP_CTRL, CRAC_CP_RST_PTRS);
    crac_wr(CRAC_CSR_CP_RB_BASE, base);
    crac_wr(CRAC_CSR_CP_RB_SIZE, size_log2);
    crac_wr(CRAC_CSR_CP_CTRL, CRAC_CP_EN | CRAC_CP_RST_PTRS);
    r->base = base;
    r->size = 1u << size_log2;
    r->wptr = 0;
    r->pub = 0;
    r->fence = crac_rd(CRAC_CSR_CP_FENCE);
    r->nstage = 0;
}

static void rb_publish(crac_ring_t *r)
{
    if (r->pub != r->wptr) {
        r->pub = r->wptr;
        crac_wr(CRAC_CSR_CP_RB_WPTR, r->wptr);
    }
}

void crac_rb_flush(crac_ring_t *r)
{
    uint32_t mask = r->size - 1u;
    const uint32_t *p = r->stage;
    uint32_t n = r->nstage;
    while (n) {
        /* Wait for at least one free word; publish what is already in PSRAM so the reader can
         * advance (cmd_proc waits inside a packet whose words are not published yet). */
        uint32_t room;
        for (;;) {
            room = r->size - ((r->wptr - crac_rd(CRAC_CSR_CP_RB_RPTR)) & 0xFFFFu);
            if (room >= 4u)
                break;
            rb_publish(r);
        }
        uint32_t off = r->wptr & mask;
        uint32_t k = (r->size - off) >> 2;     /* words before the wrap */
        if (k > (room >> 2))
            k = room >> 2;
        if (k > n)
            k = n;
        crac_mem_write(r->base + off, p, k);
        p += k;
        n -= k;
        r->wptr = (r->wptr + (k << 2)) & 0xFFFFu;
    }
    r->nstage = 0;
}

void crac_rb_put(crac_ring_t *r, const uint32_t *words, unsigned n)
{
    if (r->nstage + n > CRAC_RB_STAGE_WORDS)
        crac_rb_flush(r);
    for (unsigned i = 0; i < n; i++)
        r->stage[r->nstage++] = words[i];
}

void crac_submit(crac_ring_t *r)
{
    crac_rb_flush(r);
    rb_publish(r);
}

uint32_t crac_fence(crac_ring_t *r)
{
    uint32_t p[2];
    r->fence++;
    crac_rb_put(r, p, crac_enc_fence(p, r->fence));
    return r->fence;
}

int crac_fence_done(uint32_t value)
{
    return (int32_t)(crac_rd(CRAC_CSR_CP_FENCE) - value) >= 0;
}

void crac_fence_wait(crac_ring_t *r, uint32_t value)
{
    crac_submit(r);
    while (!crac_fence_done(value)) {
    }
}

void crac_finish(crac_ring_t *r)
{
    crac_fence_wait(r, crac_fence(r));
}

void crac_rb_set_reg(crac_ring_t *r, uint32_t addr, uint32_t val)
{
    uint32_t p[3];
    crac_rb_put(r, p, crac_enc_set_reg(p, addr, val));
}

void crac_rb_push_words(crac_ring_t *r, const uint32_t *words, unsigned n)
{
    uint32_t p[CRAC_RB_MAX_PKT];
    while (n) {
        unsigned k = n < CRAC_RB_MAX_PKT - 1u ? n : CRAC_RB_MAX_PKT - 1u;
        crac_rb_put(r, p, crac_enc_push_words(p, words, k));
        words += k;
        n -= k;
    }
}

void crac_rb_wait_idle(crac_ring_t *r, uint32_t mask)
{
    uint32_t p[2];
    crac_rb_put(r, p, crac_enc_wait_idle(p, mask));
}

void crac_rb_wait_vsync(crac_ring_t *r)
{
    uint32_t p[1];
    crac_rb_put(r, p, crac_enc_wait_vsync(p));
}

void crac_rb_swap(crac_ring_t *r)
{
    uint32_t p[1];
    crac_rb_put(r, p, crac_enc_swap(p));
}

/* ---------------------------------------------------------------- engines */
static void copy_go(crac_ring_t *r, uint32_t src, uint32_t dst, uint32_t ctrl)
{
    crac_rb_set_reg(r, CRAC_CSR_COPY_SRC, src);
    crac_rb_set_reg(r, CRAC_CSR_COPY_DST, dst);
    crac_rb_set_reg(r, CRAC_CSR_COPY_CTRL, ctrl | CRAC_COPY_DONE | CRAC_COPY_GO);
    crac_rb_wait_idle(r, CRAC_BUSY_DMA);
}

void crac_copy(crac_ring_t *r, uint32_t src, uint32_t dst, uint32_t len)
{
    crac_rb_set_reg(r, CRAC_CSR_COPY_LEN, len);
    copy_go(r, src, dst, 0);
}

void crac_fill(crac_ring_t *r, uint32_t pattern, uint32_t dst, uint32_t len)
{
    crac_rb_set_reg(r, CRAC_CSR_COPY_LEN, len);
    copy_go(r, pattern, dst, CRAC_COPY_FILL);
}

void crac_load_kernel(crac_ring_t *r, const uint16_t *prog, unsigned n)
{
    if (n > CRAC_COMP_MAX_PROG)
        n = CRAC_COMP_MAX_PROG;
    crac_rb_set_reg(r, CRAC_CSR_COMP_PIDX, 0);
    for (unsigned i = 0; i < n; i++)
        crac_rb_set_reg(r, CRAC_CSR_COMP_PDATA, prog[i]);
}

void crac_dispatch(crac_ring_t *r, const crac_dispatch_t *d)
{
    crac_rb_set_reg(r, CRAC_CSR_COMP_GRID, ((uint32_t)d->grid_h << 16) | d->grid_w);
    crac_rb_set_reg(r, CRAC_CSR_COMP_BASE0, d->base0);
    crac_rb_set_reg(r, CRAC_CSR_COMP_BASE1, d->base1);
    crac_rb_set_reg(r, CRAC_CSR_COMP_ARG01, ((uint32_t)d->arg[1] << 16) | d->arg[0]);
    crac_rb_set_reg(r, CRAC_CSR_COMP_ARG23, ((uint32_t)d->arg[3] << 16) | d->arg[2]);
    crac_rb_set_reg(r, CRAC_CSR_COMP_CTRL, CRAC_COMP_DONE | CRAC_COMP_GO | CRAC_COMP_CTRL_EXTRA);
    crac_rb_wait_idle(r, CRAC_BUSY_COMPUTE);
}

void crac_mac(crac_ring_t *r, const crac_mac_t *m)
{
    crac_rb_set_reg(r, CRAC_CSR_MAC_WBASE, m->wbase);
    crac_rb_set_reg(r, CRAC_CSR_MAC_XBASE, m->xbase);
    crac_rb_set_reg(r, CRAC_CSR_MAC_YBASE, m->ybase);
    crac_rb_set_reg(r, CRAC_CSR_MAC_DIMS, ((uint32_t)m->cols << 16) | m->rows);
    crac_rb_set_reg(r, CRAC_CSR_MAC_STRIDE, m->stride);
    crac_rb_set_reg(r, CRAC_CSR_MAC_CTRL, CRAC_MAC_DONE | (m->accumulate ? CRAC_MAC_ACCUM : 0u) | CRAC_MAC_GO);
    crac_rb_wait_idle(r, CRAC_BUSY_MAC);
}

void crac_rt_bases(crac_ring_t *r, uint32_t bvh, uint32_t tri, uint32_t cam, uint32_t hit)
{
    crac_rb_set_reg(r, CRAC_CSR_RT_BVH_BASE, bvh);
    crac_rb_set_reg(r, CRAC_CSR_RT_TRI_BASE, tri);
    crac_rb_set_reg(r, CRAC_CSR_RT_CAM_BASE, cam);
    crac_rb_set_reg(r, CRAC_CSR_RT_HIT_BASE, hit);
}

void crac_trace(crac_ring_t *r, uint32_t ray_base, uint32_t hit_base, uint32_t count,
                uint32_t t_min, uint32_t flags)
{
    crac_rb_set_reg(r, CRAC_CSR_RT_RAY_BASE, ray_base);
    crac_rb_set_reg(r, CRAC_CSR_RT_HIT_BASE, hit_base);
    crac_rb_set_reg(r, CRAC_CSR_RT_COUNT, count & 0xFFFFu);
    crac_rb_set_reg(r, CRAC_CSR_RT_CTRL, crac_rt_ctrl(CRAC_RT_MODE_RAYBUF, t_min, flags & CRAC_RT_FP_EN));
    crac_rb_wait_idle(r, CRAC_BUSY_RT);
}

void crac_rt_raygen(crac_ring_t *r, uint32_t span, uint32_t t_min, uint32_t flags)
{
    crac_rb_set_reg(r, CRAC_CSR_RT_SPAN, span);
    crac_rb_set_reg(r, CRAC_CSR_RT_CTRL,
                    crac_rt_ctrl(CRAC_RT_MODE_RAYGEN, t_min, flags & (CRAC_RT_RG_ANY_HIT | CRAC_RT_RG_CULL_BACK)));
    crac_rb_wait_idle(r, CRAC_BUSY_RT);
}

void crac_rt_shadow(crac_ring_t *r, uint32_t span, uint32_t t_min)
{
    crac_rb_set_reg(r, CRAC_CSR_RT_SPAN, span);
    crac_rb_set_reg(r, CRAC_CSR_RT_CTRL, crac_rt_ctrl(CRAC_RT_MODE_SHADOW, t_min, 0));
    crac_rb_wait_idle(r, CRAC_BUSY_RT);
}

/* ---------------------------------------------------------------- overlay */
static void ovl_regs(crac_ring_t *r, const crac_ovl_t *o, uint32_t en)
{
    crac_rb_set_reg(r, CRAC_CSR_OVL_BASE, o->base & 0x1FFFF80u);
    crac_rb_set_reg(r, CRAC_CSR_OVL_WIN, ((uint32_t)o->h << 8) | o->y0);
    crac_rb_set_reg(r, CRAC_CSR_OVL_CTRL,
                    en | ((uint32_t)(o->key & 3u) << CRAC_OVL_KEY_SHIFT) | ((uint32_t)o->map << CRAC_OVL_MAP_SHIFT));
}

void crac_ovl_enable(crac_ring_t *r, const crac_ovl_t *o)
{
    ovl_regs(r, o, CRAC_OVL_EN);
}

void crac_ovl_disable(crac_ring_t *r, const crac_ovl_t *o)
{
    ovl_regs(r, o, 0);
}

int crac_text(crac_ring_t *r, uint32_t font_base, uint32_t buf_base, unsigned col, unsigned row,
              const char *s, unsigned bpp)
{
    unsigned c = col, n = 0;
    unsigned gshift = (bpp == 1) ? 3u : 4u;          /* glyph bytes = 8 * bpp */
    crac_rb_set_reg(r, CRAC_CSR_COPY_LEN, bpp);
    for (; *s; s++) {
        unsigned ch = (unsigned char)*s;
        if (ch == '\n') {
            c = col;
            row++;
            continue;
        }
        if (c >= CRAC_OVL_COLS)
            return -1;
        if (ch >= 128u)
            ch = 0;
        uint32_t src = font_base + (ch << gshift);
        uint32_t dst = buf_base + (row << 10) + (c << (gshift - 3u)); /* 8 rows * 128 B per text row; c * bpp */
        for (unsigned y = 0; y < 8; y++) {
            copy_go(r, src, dst, 0);
            src += bpp;
            dst += CRAC_OVL_ROW_STRIDE;
        }
        c++;
        n++;
    }
    return (int)n;
}
