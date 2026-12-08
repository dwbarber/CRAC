/* vtx_cull (S5): two-pass compute vertex-transform and backface/frustum culling demo on libcrac.
 *
 * Pass 1 (vc_xform_kernel, grid = VC_N_VERTS x 1): transforms 3D signed-int8 vertices (x, y, z)
 * by Q4.12 Y-rotation (VC_COS_Q412, VC_SIN_Q412) + screen bias (VC_CX_BIAS, VC_CY_BIAS) and
 * computes the 4-bit Cohen-Sutherland frustum outcode for each vertex.
 * Pass 2 (vc_cull_kernel, grid = VC_N_TRIS x 1): tests 4-plane frustum reject (oc0 & oc1 & oc2)
 * and 2D signed-area backface cull (cross <= 0), writing 1=visible, 0=backface, 2=frustum to
 * VC_FLAGS_OFF. Caption "COMPUTE VTX CULL" on the overlay.
 * Status: word 0 = visible triangles, word 1 = (frustum_culled << 16) | backface_culled.
 */
#include "demo.h"
#include "vtx_cull_data.h"

#ifdef CRAC_HOST
#define main vtx_cull_main
#endif

static crac_ring_t ring;

int main(void)
{
    crac_ring_t *r = &ring;
    uint32_t fwords[(VC_N_TRIS + 3u) / 4u];

    if (crac_wait_ready() != 0)
        return demo_fail(DEMO_BAD_ID);
    crac_ring_init(r, DEMO_A(DEMO_RING_OFF), DEMO_RING_LOG2);
    demo_overlay_on(r);
    if (demo_caption(r, VC_CAPTION_COL, VC_CAPTION_ROW, "COMPUTE VTX CULL") < 0)
        return demo_fail(DEMO_BAD_TXT);

    /* Upload input 3D vertices over Port 3, then run transform -> cull on compute_core. */
    crac_mem_write(DEMO_A(VC_IN_OFF), vc_verts, VC_N_VERTS);

    crac_load_kernel(r, vc_xform_kernel, VC_XFORM_LEN);
    crac_dispatch_t d_xform = {
        .grid_w = VC_N_VERTS, .grid_h = 1,
        .base0 = DEMO_A(VC_IN_OFF),
        .base1 = DEMO_A(VC_XFORM_OFF),
        .arg = { (uint16_t)VC_COS_Q412, (uint16_t)VC_SIN_Q412, VC_CX_BIAS, VC_CY_BIAS },
    };
    crac_dispatch(r, &d_xform);

    crac_load_kernel(r, vc_cull_kernel, VC_CULL_LEN);
    crac_dispatch_t d_cull = {
        .grid_w = VC_N_TRIS, .grid_h = 1,
        .base0 = DEMO_A(VC_XFORM_OFF),
        .base1 = DEMO_A(VC_FLAGS_OFF),
        .arg = { 0, 0, 0, 0 },
    };
    crac_dispatch(r, &d_cull);
    crac_finish(r);

    /* Tally per-triangle cull flags written by compute_core. */
    crac_mem_read(DEMO_A(VC_FLAGS_OFF), fwords, (VC_N_TRIS + 3u) / 4u);
    uint32_t n_vis = 0, n_back = 0, n_frust = 0;
    for (uint32_t i = 0; i < VC_N_TRIS; i++) {
        uint32_t f = (fwords[i >> 2] >> (8u * (i & 3u))) & 0xFFu;
        if (f == 1u)
            n_vis++;
        else if (f == 2u)
            n_frust++;
        else
            n_back++;
    }
    return demo_finish(r, n_vis, (n_frust << 16) | n_back);
}
