/* Shared helpers for the demo firmware (mandel_zoom, story, blur, pong).
 *
 * Status words: four words at the top of Croc SRAM, above the stack (sw/demos/Makefile links each
 * demo for DEMO_SRAM_BYTES of SRAM; the bench sizes the stand-in CPU to match):
 *   word 0  demo-specific result      word 1  demo-specific result
 *   word 2  sentinel (DEMO_OK or an error code; the bench waits for it)
 *   word 3  CP_FENCE at the end
 * Host build (CRAC_HOST): FW_WORD(i, v) -> crac_host_wr(0x1000 + 4i, v), as rt_scene does.
 */
#ifndef DEMO_H
#define DEMO_H

#include "crac.h"

#ifndef DEMO_SRAM_BYTES
#define DEMO_SRAM_BYTES 4096u
#endif

#ifdef CRAC_HOST
#define FW_WORD(i, v) crac_host_wr(0x1000u + ((uint32_t)(i) << 2), (v))
#else
#define FW_WORD(i, v) (*(volatile uint32_t *)(0x10000000u + DEMO_SRAM_BYTES - 16u + ((uint32_t)(i) << 2)) = (v))
#endif

#ifndef DEMO_OVL_BPP
#define DEMO_OVL_BPP     2u           /* overlay build (OVL_BPP): 2, or 1 for the Stage D/E profiles */
#endif

#define DEMO_OK          0x600DF00Du
#define DEMO_BAD_ID      0xDEAD0001u
#define DEMO_BAD_TXT     0xDEAD0002u
#define DEMO_CP_ERR      0xDEAD0003u

/* Shared PSRAM layout (RAM A offsets; the PSRAM map's FB0/FB1/Z8 plus additive demo regions). */
#define DEMO_RAMA        CRAC_RAMA
#define DEMO_FB0_OFF     0x00000u
#define DEMO_FB1_OFF     0x10000u
#define DEMO_FB_STRIDE   256u
#define DEMO_RING_OFF    0xB8000u     /* clear of Z8 (0x20000..0x3DFFF) */
#define DEMO_RING_LOG2   13u          /* 8 KiB */
#define DEMO_OVL_BUF_OFF 0xC0000u     /* cracmodel.overlay.OVL_BUF_OFF */
#define DEMO_OVL_FONT_OFF 0xC8000u    /* cracmodel.overlay.OVL_FONT_OFF (DEMO_OVL_BPP font image) */
#define DEMO_A(off)      (DEMO_RAMA + (off))

/* Overlay on (default map) over the whole screen. */
static inline void demo_overlay_on(crac_ring_t *r)
{
    const crac_ovl_t ovl = { DEMO_A(DEMO_OVL_BUF_OFF), 0, 240, 0, CRAC_OVL_MAP_DEFAULT };
    crac_ovl_enable(r, &ovl);
}

/* Clear text row `row` and draw `s` at (col, row) with the DEMO_OVL_BPP font. Returns crac_text's value. */
static inline int demo_caption(crac_ring_t *r, unsigned col, unsigned row, const char *s)
{
    crac_fill(r, 0, DEMO_A(DEMO_OVL_BUF_OFF) + (row << 10), 8 * CRAC_OVL_ROW_STRIDE);
    return crac_text(r, DEMO_A(DEMO_OVL_FONT_OFF), DEMO_A(DEMO_OVL_BUF_OFF), col, row, s, DEMO_OVL_BPP);
}

/* Final status words; returns main's exit code. */
static inline int demo_finish(crac_ring_t *r, uint32_t w0, uint32_t w1)
{
    crac_finish(r);
    uint32_t cp = crac_rd(CRAC_CSR_CP_CTRL);
    FW_WORD(0, w0);
    FW_WORD(1, w1);
    FW_WORD(3, crac_rd(CRAC_CSR_CP_FENCE));
    FW_WORD(2, (cp & CRAC_CP_ERR) ? DEMO_CP_ERR : DEMO_OK);
    return 0;
}

static inline int demo_fail(uint32_t code)
{
    FW_WORD(2, code);
    return 1;
}

#endif
