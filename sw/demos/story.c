/* story: greedy decoding of a toy int8 character model on the tensor MAC, driven by libcrac.
 *
 * Model (tools/story_model.py, preloaded by the bench): embeddings E (ST_V x ST_EMB), W1
 * (ST_HID x 2*ST_EMB), W2 (ST_V x ST_HID), all int8. Per token:
 *   COPY E[c1], E[c2] -> x;  MAC y1 = W1 x;  CPU h = clamp(y1 >> ST_SHIFT, 0, 127) -> PSRAM;
 *   MAC logits = W2 h;  CPU next = first argmax.
 * Each character is drawn on the overlay as it is produced (text row ST_TEXT_ROW, after the prompt),
 * and the generated characters are written to ST_TEXT_OFF (NUL padded).
 * Status: word 0 = tokens generated, word 1 = last logit maximum.
 */
#include "demo.h"
#include "story_data.h"

#ifdef CRAC_HOST
#define main story_main
#endif

#define A(off) DEMO_A(off)

static crac_ring_t ring;
static const char vocab[] = ST_VOCAB;

static unsigned vidx(char c)
{
    for (unsigned i = 0; i < ST_V; i++)
        if (vocab[i] == c)
            return i;
    return 0;
}

int main(void)
{
    crac_ring_t *r = &ring;
    static uint32_t text[(ST_N_TOKENS + 4) / 4];
    char out[2] = { 0, 0 };
    int32_t best = 0;

    if (crac_wait_ready() != 0)
        return demo_fail(DEMO_BAD_ID);
    crac_ring_init(r, A(DEMO_RING_OFF), DEMO_RING_LOG2);
    demo_overlay_on(r);
    if (demo_caption(r, ST_CAPTION_COL, ST_CAPTION_ROW, "INT8 MAC STORY") < 0 ||
        demo_caption(r, ST_TEXT_COL, ST_TEXT_ROW, ST_PROMPT) < 0)
        return demo_fail(DEMO_BAD_TXT);

    const crac_mac_t l1 = { A(ST_W1_OFF), A(ST_X_OFF), A(ST_Y1_OFF), ST_HID, 2 * ST_EMB, 0, 0 };
    const crac_mac_t l2 = { A(ST_W2_OFF), A(ST_H_OFF), A(ST_Y2_OFF), ST_V, ST_HID, 0, 0 };
    unsigned c1 = vidx(ST_PROMPT[0]), c2 = vidx(ST_PROMPT[1]);

    for (unsigned t = 0; t < ST_N_TOKENS; t++) {
        uint32_t y[ST_HID], h[ST_HID / 4];
        crac_copy(r, A(ST_E_OFF) + c1 * ST_EMB, A(ST_X_OFF), ST_EMB);
        crac_copy(r, A(ST_E_OFF) + c2 * ST_EMB, A(ST_X_OFF) + ST_EMB, ST_EMB);
        crac_mac(r, &l1);
        crac_finish(r);

        crac_mem_read(A(ST_Y1_OFF), y, ST_HID);
        for (unsigned i = 0; i < ST_HID; i++) {
            int32_t v = (int32_t)y[i] >> ST_SHIFT;
            uint32_t q = v < 0 ? 0u : v > 127 ? 127u : (uint32_t)v;
            if (i & 3u)
                h[i >> 2] |= q << (8 * (i & 3u));
            else
                h[i >> 2] = q;
        }
        crac_mem_write(A(ST_H_OFF), h, ST_HID / 4);
        crac_mac(r, &l2);
        crac_finish(r);

        crac_mem_read(A(ST_Y2_OFF), y, ST_V);
        unsigned nxt = 0;
        best = (int32_t)y[0];
        for (unsigned i = 1; i < ST_V; i++)
            if ((int32_t)y[i] > best) {
                best = (int32_t)y[i];
                nxt = i;
            }
        out[0] = vocab[nxt];
        if (t & 3u)
            text[t >> 2] |= (uint32_t)(unsigned char)out[0] << (8 * (t & 3u));
        else
            text[t >> 2] = (unsigned char)out[0];
        if (crac_text(r, A(DEMO_OVL_FONT_OFF), A(DEMO_OVL_BUF_OFF), ST_TEXT_COL + 2 + t, ST_TEXT_ROW, out, DEMO_OVL_BPP) < 0)
            return demo_fail(DEMO_BAD_TXT);
        c1 = c2;
        c2 = nxt;
    }
    crac_mem_write(A(ST_TEXT_OFF), text, sizeof text / 4);
    return demo_finish(r, ST_N_TOKENS, (uint32_t)best);
}
