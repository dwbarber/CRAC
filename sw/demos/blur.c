/* blur: 3x3 box blur of a framebuffer region on the compute engine, driven by libcrac.
 *
 * The CPU draws a BL_SRC_WB-byte x BL_SRC_H-row test pattern (checkerboard + ramp, blur_pattern() in
 * tools/gen_libcrac_headers.py) into FB0 at byte (BL_SRC_XB, BL_SRC_Y) over Port 3. One dispatch of
 * cracmodel.compute.build_blur3x3_kernel (a thread per output byte) then writes the blurred interior
 * (1-pixel border dropped) BL_DST_DXB bytes to the right. Caption "BLUR 3X3" on the overlay.
 * Status: word 0 = output pixels, word 1 = threads dispatched.
 */
#include "demo.h"
#include "blur_data.h"

#ifdef CRAC_HOST
#define main blur_main
#endif

static crac_ring_t ring;

static uint32_t pattern(uint32_t x, uint32_t y)
{
    return (((x >> 2) ^ (y >> 2)) & 1u) ? 15u : (((x + y) >> 2) & 7u);
}

int main(void)
{
    crac_ring_t *r = &ring;
    const uint32_t fb = DEMO_A(DEMO_FB0_OFF);

    if (crac_wait_ready() != 0)
        return demo_fail(DEMO_BAD_ID);
    crac_ring_init(r, DEMO_A(DEMO_RING_OFF), DEMO_RING_LOG2);
    demo_overlay_on(r);
    if (demo_caption(r, BL_CAPTION_COL, BL_CAPTION_ROW, "BLUR 3X3") < 0)
        return demo_fail(DEMO_BAD_TXT);
    crac_load_kernel(r, bl_kernel, BL_KERNEL_LEN);
    crac_submit(r);

    /* Source block, packed 4 bpp (even x in the low nibble). */
    for (uint32_t y = 0; y < BL_SRC_H; y++) {
        uint32_t row[BL_SRC_WB / 4];
        for (uint32_t i = 0; i < BL_SRC_WB / 4; i++) {
            uint32_t w = 0;
            for (uint32_t j = 0; j < 8; j++)
                w |= pattern(8 * i + j, y) << (4 * j);
            row[i] = w;
        }
        crac_mem_write(fb + (BL_SRC_Y + y) * DEMO_FB_STRIDE + BL_SRC_XB, row, BL_SRC_WB / 4);
    }

    /* base0: byte left of the interior, one row up = the block's first byte. */
    crac_dispatch_t d = {
        .grid_w = BL_SRC_WB - 2, .grid_h = BL_SRC_H - 2,
        .base0 = fb + BL_SRC_Y * DEMO_FB_STRIDE + BL_SRC_XB,
        .base1 = fb + (BL_SRC_Y + 1) * DEMO_FB_STRIDE + BL_SRC_XB + 1 + BL_DST_DXB,
        .arg = { DEMO_FB_STRIDE, 0, 0, 0 },
    };
    crac_dispatch(r, &d);
    return demo_finish(r, 2 * (BL_SRC_WB - 2) * (BL_SRC_H - 2), (BL_SRC_WB - 2) * (BL_SRC_H - 2));
}
