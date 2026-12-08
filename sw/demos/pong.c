/* pong: the tools/crac_game.py Pong loop as Croc firmware, driven by libcrac.
 *
 * Same game state machine and scene as crac_game.PongGame (paddles, ball, borders, centre dashes and
 * 7-segment scores as flat screen-space triangles). Per frame: step the game with the scripted
 * input, then queue PUSH_WORDS (two triangles per rectangle), SWAP, WAIT_IDLE(raster), a fence and,
 * between frames, WAIT_VSYNC so the swap lands before the next frame renders. The first frame also
 * sets CTRL (run, scene owner, colour clear; scanout stays on). The CPU builds frame k+1 while the
 * GPU renders frame k. Input script (pad bits UP/DOWN): PONG_SCRIPT, two bits per frame.
 * Status: word 0 = ball_x | ball_y << 16, word 1 = p1_y | p2_y << 16 (after the last frame).
 *
 * PONG_HUD (sw/demos/stage_d.c, the Stage D demo): also turns on the 1 bpp text overlay and the perf
 * counters. Each frame redraws a HUD line (text row 0) with the score and frame number through the
 * copy engine, and clears the counters before the scene; status word 1 is then PERF_RASTER_CYC of the
 * last frame instead of the paddle positions (the paddles are in the compared frames).
 */
#include "demo.h"

#ifdef CRAC_HOST
#define main pong_main
#endif

#ifndef PONG_FRAMES
#define PONG_FRAMES 4
#endif
#ifndef PONG_SCRIPT
#define PONG_SCRIPT 0x5Au      /* frame f: bit 2f = up, bit 2f+1 = down (up, up, down, down) */
#endif

#define W 320
#define H 240
#define PAD_H 44
#define PAD_W 8
#define BALL 8
#define CTRL_GAME (CRAC_CTRL_RUN | CRAC_CTRL_SCENE_OWNER | CRAC_CTRL_SCANOUT_EN | (1u << 4) | (0xFFu << 16))
#define TRI_HDR(color, id) ((1u << 28) | (((uint32_t)(color) & 0xFu) << 24) | ((uint32_t)(id) & 0xFFFu))

static crac_ring_t ring;

#ifdef PONG_HUD
#define HUD_COL 1
#define HUD_ROW 0
/* "P1 s1  P2 s2  FRAME f" (single digits: scores wrap at 10, PONG_FRAMES <= 10) */
static void hud(crac_ring_t *r, int s1, int s2, unsigned f)
{
    char t[] = "P1 0  P2 0  FRAME 0";
    t[3] = (char)('0' + s1);
    t[9] = (char)('0' + s2);
    t[18] = (char)('0' + f % 10u);
    crac_fill(r, 0, DEMO_A(DEMO_OVL_BUF_OFF) + (HUD_ROW << 10), 8 * CRAC_OVL_ROW_STRIDE);
    crac_text(r, DEMO_A(DEMO_OVL_FONT_OFF), DEMO_A(DEMO_OVL_BUF_OFF), HUD_COL, HUD_ROW, t, 1);
}
#endif

static const uint8_t seg7[10] = { 0x7E, 0x30, 0x6D, 0x79, 0x33, 0x5B, 0x5F, 0x70, 0x7F, 0x7B };

typedef struct {
    int p1_y, p2_y, ball_x, ball_y, ball_vx, ball_vy, score1, score2;
} game_t;

static int imax(int a, int b) { return a > b ? a : b; }
static int imin(int a, int b) { return a < b ? a : b; }
static int iabs(int a) { return a < 0 ? -a : a; }
static int clampi(int v, int lo, int hi) { return imax(lo, imin(hi, v)); }

static uint32_t vtx(int x, int y)
{
    return ((uint32_t)(y * 16) & 0xFFFFu) << 16 | ((uint32_t)(x * 16) & 0xFFFFu);
}

/* crac_game.rect_tris: two CCW triangles (v00 v10 v11), (v00 v11 v01), clamped to the screen. */
static void rect(crac_ring_t *r, int x0, int y0, int x1, int y1, unsigned color, unsigned id)
{
    x0 = clampi(x0, 0, W - 1);
    x1 = clampi(x1, 0, W - 1);
    y0 = clampi(y0, 0, H - 1);
    y1 = clampi(y1, 0, H - 1);
    if (x1 <= x0 || y1 <= y0)
        return;
    uint32_t h = TRI_HDR(color, id);
    uint32_t v00 = vtx(x0, y0), v10 = vtx(x1, y0), v11 = vtx(x1, y1), v01 = vtx(x0, y1);
    const uint32_t w[14] = { h, v00, 0, v10, 0, v11, 0, h, v00, 0, v11, 0, v01, 0 };
    crac_rb_push_words(r, w, 14);
}

static void digit(crac_ring_t *r, int d, int x, int y, unsigned color)
{
    const int t = 2, w = 10, h = 16;
    const int8_t s[7][4] = {
        { 0, 0, w, t }, { w - t, 0, w, h / 2 }, { w - t, h / 2, w, h }, { 0, h - t, w, h },
        { 0, h / 2, t, h }, { 0, 0, t, h / 2 }, { 0, h / 2 - 1, w, h / 2 + 1 },
    };
    unsigned bits = seg7[d % 10];
    for (unsigned i = 0; i < 7; i++)
        if (bits & (1u << (6 - i)))
            rect(r, x + s[i][0], y + s[i][1], x + s[i][2], y + s[i][3], color, i);
}

static void reset_ball(game_t *g, int dir)
{
    g->ball_x = W / 2 - BALL / 2;
    g->ball_y = H / 2 - BALL / 2;
    g->ball_vx = 4 * dir;
}

static void step(game_t *g, int up, int down)
{
    if (up)
        g->p1_y = imax(8, g->p1_y - 5);
    if (down)
        g->p1_y = imin(H - 8 - PAD_H, g->p1_y + 5);
    int mid = g->p2_y + PAD_H / 2;
    if (g->ball_y + BALL / 2 < mid - 2)
        g->p2_y = imax(8, g->p2_y - 3);
    else if (g->ball_y + BALL / 2 > mid + 2)
        g->p2_y = imin(H - 8 - PAD_H, g->p2_y + 3);

    g->ball_x += g->ball_vx;
    g->ball_y += g->ball_vy;
    if (g->ball_y <= 6) {
        g->ball_y = 6;
        g->ball_vy = iabs(g->ball_vy);
    } else if (g->ball_y + BALL >= H - 6) {
        g->ball_y = H - 6 - BALL;
        g->ball_vy = -iabs(g->ball_vy);
    }
    if (g->ball_vx < 0 && g->ball_x >= 16 && g->ball_x <= 16 + PAD_W &&
        g->ball_y >= g->p1_y - BALL && g->ball_y <= g->p1_y + PAD_H) {
        g->ball_x = 16 + PAD_W;
        g->ball_vx = iabs(g->ball_vx);
    }
    if (g->ball_vx > 0 && g->ball_x + BALL >= W - 16 - PAD_W && g->ball_x + BALL <= W - 16 &&
        g->ball_y >= g->p2_y - BALL && g->ball_y <= g->p2_y + PAD_H) {
        g->ball_x = W - 16 - PAD_W - BALL;
        g->ball_vx = -iabs(g->ball_vx);
    }
    if (g->ball_x < 0) {
        g->score2 = (g->score2 + 1) % 10;
        reset_ball(g, 1);
    } else if (g->ball_x > W) {
        g->score1 = (g->score1 + 1) % 10;
        reset_ball(g, -1);
    }
}

static void scene(crac_ring_t *r, const game_t *g)
{
    rect(r, 0, 0, W - 1, 5, 7, 1);
    rect(r, 0, H - 5, W - 1, H - 1, 7, 2);
    for (int y = 12; y < H - 12; y += 20)
        rect(r, W / 2 - 2, y, W / 2 + 2, y + 10, 8, 3);
    rect(r, 16, g->p1_y, 16 + PAD_W, g->p1_y + PAD_H, 10, 4);
    rect(r, W - 16 - PAD_W, g->p2_y, W - 16, g->p2_y + PAD_H, 12, 5);
    rect(r, g->ball_x, g->ball_y, g->ball_x + BALL, g->ball_y + BALL, 15, 6);
    digit(r, g->score1, W / 2 - 36, 16, 14);
    digit(r, g->score2, W / 2 + 26, 16, 14);
}

int main(void)
{
    crac_ring_t *r = &ring;
    game_t g = { (H - PAD_H) / 2, (H - PAD_H) / 2, W / 2, H / 2, 4, 3, 0, 0 };

    if (crac_wait_ready() != 0)
        return demo_fail(DEMO_BAD_ID);
    crac_ring_init(r, DEMO_A(DEMO_RING_OFF), DEMO_RING_LOG2);
    crac_rb_set_reg(r, CRAC_CSR_CTRL, CTRL_GAME);
#ifdef PONG_HUD
    const crac_ovl_t ovl = { DEMO_A(DEMO_OVL_BUF_OFF), 0, 240, 0, CRAC_OVL_MAP_DEFAULT };
    crac_ovl_enable(r, &ovl);
#endif

    for (unsigned f = 0; f < PONG_FRAMES; f++) {
        unsigned pad = (PONG_SCRIPT >> (2 * f)) & 3u;
        step(&g, pad & 1u, (pad >> 1) & 1u);
        if (f)
            crac_rb_wait_vsync(r);       /* previous frame's swap happens at this vsync */
#ifdef PONG_HUD
        hud(r, g.score1, g.score2, f);
        crac_rb_set_reg(r, CRAC_CSR_PERF_CTRL, 3u);   /* en + clear: count this frame only */
#endif
        scene(r, &g);
        crac_rb_swap(r);
        crac_rb_wait_idle(r, CRAC_BUSY_RASTER);
        crac_fence(r);
        crac_submit(r);
    }
#ifdef PONG_HUD
    crac_finish(r);
    return demo_finish(r, (uint32_t)g.ball_x | ((uint32_t)g.ball_y << 16), crac_rd(CRAC_CSR_PERF_RASTER_CYC));
#else
    return demo_finish(r, (uint32_t)g.ball_x | ((uint32_t)g.ball_y << 16),
                       (uint32_t)g.p1_y | ((uint32_t)g.p2_y << 16));
#endif
}
