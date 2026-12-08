/* rt_scene: progressive ray-traced region of the cracmodel.rt_frame demo scene, driven by libcrac.
 *
 * The bench preloads only the scene (BVH2 + triangles), camera record, shade table and the 2 bpp
 * overlay font at the cracmodel.rt_frame / overlay regions. Everything else goes through the
 * cmd_proc ring: overlay setup + caption (COPY of glyph rows), the shade kernel, then per span
 * raygen (mode 1) -> shadow pass (mode 2) -> shade kernel dispatch, each span closed by a fence.
 *
 * Status words at the top of Croc SRAM (above the stack):
 *   0x1000_0FF0 CP_CTRL at the end   0x1000_0FF4 OVL_CTRL readback
 *   0x1000_0FF8 sentinel             0x1000_0FFC last fence value
 */
#include "crac.h"
#include "rt_scene_cfg.h"
#include "rt_scene_data.h"

#ifdef CRAC_HOST
#define FW_WORD(i, v) crac_host_wr(0x1000u + ((i) << 2), (v))
#define main rt_scene_main
#else
#define FW_WORD(i, v) (*(volatile uint32_t *)(0x10000FF0u + ((i) << 2)) = (v))
#endif

#define SENTINEL_OK      0x600DF00Du
#define SENTINEL_BAD_ID  0xDEAD0001u
#define SENTINEL_BAD_TXT 0xDEAD0002u
#define SENTINEL_CP_ERR  0xDEAD0003u

#define A(off) (RTS_RAMA + (off))

static crac_ring_t ring;

int main(void)
{
    crac_ring_t *r = &ring;

    if (crac_wait_ready() != 0) {
        FW_WORD(2, SENTINEL_BAD_ID);
        return 1;
    }
    crac_ring_init(r, A(RTS_RING_OFF), RTS_RING_LOG2);

    /* Scanout on (contends with RT / compute on PSRAM), overlay on with the default map. */
    crac_rb_set_reg(r, CRAC_CSR_CTRL, CRAC_CTRL_SCANOUT_EN);
    const crac_ovl_t ovl = { A(RTS_OVL_BUF_OFF), 0, 240, 0, CRAC_OVL_MAP_DEFAULT };
    crac_ovl_enable(r, &ovl);

    /* Caption: clear its text row, then draw it glyph row by glyph row. */
    crac_fill(r, 0, A(RTS_OVL_BUF_OFF) + (RTS_CAPTION_ROW << 10), 8 * CRAC_OVL_ROW_STRIDE);
    if (crac_text(r, A(RTS_OVL_FONT_OFF), A(RTS_OVL_BUF_OFF), RTS_CAPTION_COL, RTS_CAPTION_ROW,
                  RTS_CAPTION, 2) < 0) {
        FW_WORD(2, SENTINEL_BAD_TXT);
        return 1;
    }
    crac_fence(r);
    crac_submit(r);

    /* Shade kernel and RT bases (hit window shared by all spans). */
    crac_load_kernel(r, rts_shade_kernel, RTS_KERNEL_LEN);
    crac_rt_bases(r, A(RTS_BVH_OFF), A(RTS_TRI_OFF), A(RTS_CAM_OFF), A(RTS_HITWIN_OFF));

    uint32_t last = 0;
    for (uint32_t ys = RTS_Y0; ys < RTS_Y0 + RTS_H; ys += RTS_SPAN_ROWS) {
        uint32_t hh = RTS_Y0 + RTS_H - ys;
        if (hh > RTS_SPAN_ROWS)
            hh = RTS_SPAN_ROWS;
        uint32_t span = crac_rt_span(RTS_X0, ys, RTS_W, hh);
        crac_rt_raygen(r, span, RTS_T_MIN, 0);
        crac_rt_shadow(r, span, RTS_T_MIN);
        crac_dispatch_t d = {
            .grid_w = RTS_W / 2, .grid_h = (uint16_t)hh,
            .base0 = A(RTS_HITWIN_OFF),
            .base1 = A(RTS_FB0_OFF) + (ys << RTS_FB_STRIDE_LOG2) + (RTS_X0 / 2),
            .arg = { RTS_TBL_OFF, RTS_BG, 1u << RTS_FB_STRIDE_LOG2, 0 },
        };
        crac_dispatch(r, &d);
        last = crac_fence(r);
        crac_submit(r);          /* span k runs while span k+1 is being queued */
    }
    crac_fence_wait(r, last);

    uint32_t cp = crac_rd(CRAC_CSR_CP_CTRL);
    FW_WORD(0, cp);
    FW_WORD(1, crac_rd(CRAC_CSR_OVL_CTRL));
    FW_WORD(3, crac_rd(CRAC_CSR_CP_FENCE));
    FW_WORD(2, (cp & CRAC_CP_ERR) ? SENTINEL_CP_ERR : SENTINEL_OK);
    return 0;
}
