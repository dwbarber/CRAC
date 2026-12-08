/* mandel_zoom: Mandelbrot zoom on the compute engine, driven by libcrac.
 *
 * MZ_ZOOMS steps; step k dispatches cracmodel.compute.build_mandelbrot_kernel over a
 * MZ_TILE_W x MZ_TILE_H grid centred on (MZ_CX, MZ_CY) with pixel step MZ_DX0 >> k (Q4.12). The kernel
 * writes one iteration-count byte (0..15) per pixel to a scratch buffer; the CPU reads it back over
 * Port 3, packs pairs into 4 bpp framebuffer bytes (count = palette index) and writes tile k to FB0
 * at (MZ_TILE_X0 + k * MZ_TILE_DX, MZ_TILE_Y). The overlay caption shows the zoom factor of the step
 * being drawn. Status: word 0 = steps drawn, word 1 = sum of all iteration counts.
 */
#include "demo.h"
#include "mandel_zoom_data.h"

#ifdef CRAC_HOST
#define main mandel_zoom_main
#endif

#define TILE_BYTES (MZ_TILE_W * MZ_TILE_H)
#define ROW_WORDS  (MZ_TILE_W / 4)

static crac_ring_t ring;

int main(void)
{
    crac_ring_t *r = &ring;
    static char caption[] = "MANDELBROT ZOOM x1";
    uint32_t sum = 0;

    if (crac_wait_ready() != 0)
        return demo_fail(DEMO_BAD_ID);
    crac_ring_init(r, DEMO_A(DEMO_RING_OFF), DEMO_RING_LOG2);
    demo_overlay_on(r);
    crac_load_kernel(r, mz_kernel, MZ_KERNEL_LEN);

    for (unsigned k = 0; k < MZ_ZOOMS; k++) {
        int32_t dx = MZ_DX0 >> k;
        caption[sizeof caption - 2] = (char)('0' + (1u << k));
        if (demo_caption(r, MZ_CAPTION_COL, MZ_CAPTION_ROW, caption) < 0)
            return demo_fail(DEMO_BAD_TXT);
        uint32_t scratch = DEMO_A(MZ_SCRATCH_OFF + k * TILE_BYTES);
        crac_dispatch_t d = {
            .grid_w = MZ_TILE_W, .grid_h = MZ_TILE_H,
            .base0 = scratch, .base1 = scratch,
            .arg = { (uint16_t)(MZ_CX - (MZ_TILE_W / 2) * dx), (uint16_t)(MZ_CY - (MZ_TILE_H / 2) * dx),
                     (uint16_t)dx, (uint16_t)dx },
        };
        crac_dispatch(r, &d);
        crac_finish(r);

        /* Iteration bytes -> packed 4 bpp rows of the tile. */
        uint32_t fb = DEMO_A(DEMO_FB0_OFF) + MZ_TILE_Y * DEMO_FB_STRIDE + (MZ_TILE_X0 + k * MZ_TILE_DX) / 2;
        for (unsigned y = 0; y < MZ_TILE_H; y++) {
            uint32_t it[ROW_WORDS], px[ROW_WORDS / 2];
            crac_mem_read(scratch + y * MZ_TILE_W, it, ROW_WORDS);
            for (unsigned i = 0; i < ROW_WORDS; i++) {
                uint32_t w = it[i];          /* 4 counts, byte j = pixel 4i + j */
                uint32_t b = (w & 0xFu) | ((w >> 4) & 0xF0u) | ((w >> 8) & 0xF00u) | ((w >> 12) & 0xF000u);
                sum += (w & 0xFFu) + ((w >> 8) & 0xFFu) + ((w >> 16) & 0xFFu) + (w >> 24);
                if (i & 1u)
                    px[i >> 1] |= b << 16;
                else
                    px[i >> 1] = b;
            }
            crac_mem_write(fb + y * DEMO_FB_STRIDE, px, ROW_WORDS / 2);
        }
    }
    return demo_finish(r, MZ_ZOOMS, sum);
}
