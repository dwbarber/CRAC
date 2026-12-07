/* Croc coprocessor boot-to-ring-buffer golden scene firmware.
 * Runs in Croc SRAM (0x1000_0000), talks to CRAC via OBI window 0x2000_1000..0x2000_1FFF.
 */
#include "crac_regs.h"

#define DONE_SENTINEL  (*(volatile uint32_t *)0x10000FF8u)
#define RB_PSRAM_ADDR  0x01038000u
#define FENCE_MAGIC    0xC0C0F00Du

/* Helper to pack one screen-space vertex word pair: {y_s11_4, x_s11_4} and {i8, z8} */
static inline uint32_t vxy(int x, int y) {
    return ((uint32_t)(x << 4) & 0xFFFFu) | (((uint32_t)(y << 4) & 0xFFFFu) << 16);
}

/* Pre-built ring-buffer command stream: 2 flat triangles matching golden model. */
static const uint32_t cmd_stream[] = {
    /* SET_REG CTRL = 0x00FF_1013 (run=1, scene_owner=1, clear_color=1, clear_color_en=1) */
    (OP_SET_REG | (2u << 16)), CSR_CTRL, 0x00FF1013u,
    /* PUSH_WORDS (14 words = 2 flat triangles) */
    (OP_PUSH_WORDS | (14u << 16)),
    /* Tri 0: pal_base=5, z_test=0, z_write=0, tri_id=0 -> 0x15000000 */
    0x15000000u,
    ((20u << 4) | ((20u << 4) << 16)), 0x00000000u,
    ((90u << 4) | ((20u << 4) << 16)), 0x00000000u,
    ((20u << 4) | ((80u << 4) << 16)), 0x00000000u,
    /* Tri 1: pal_base=11, z_test=0, z_write=0, tri_id=1 -> 0x1B000001 */
    0x1B000001u,
    ((50u << 4) | ((30u << 4) << 16)), 0x00000000u,
    ((140u << 4) | ((60u << 4) << 16)), 0x00000000u,
    ((40u << 4) | ((110u << 4) << 16)), 0x00000000u,
    /* SWAP */
    (OP_SWAP | (0u << 16)),
    /* WAIT_IDLE (raster) */
    (OP_WAIT_IDLE | (1u << 16)), 0x00000001u,
    /* FENCE */
    (OP_FENCE | (1u << 16)), FENCE_MAGIC,
};

int main(void) {
    /* 1. Wait for GPU mem_ready (bit 0) and boot_done (bit 7) */
    while ((CRAC_REG(CSR_STATUS) & 0x81u) != 0x81u) {
    }

    /* 2. Check CRAC_ID */
    uint32_t id = CRAC_REG(CSR_ID);
    if (id != 0x43524143u) {
        DONE_SENTINEL = 0xDEAD0001u;
        return 1;
    }

    /* 3. Upload ring-buffer command stream into PSRAM via Port 3 */
    uint32_t nwords = (uint32_t)(sizeof(cmd_stream) / sizeof(cmd_stream[0]));
    crac_port3_write_words(RB_PSRAM_ADDR, cmd_stream, nwords);

    /* 4. Configure and start command processor */
    CRAC_REG(CSR_CP_RB_BASE) = RB_PSRAM_ADDR;
    CRAC_REG(CSR_CP_RB_SIZE) = 10u; /* 1 KiB ring */
    CRAC_REG(CSR_IRQ_EXT_EN) = 1u;
    CRAC_REG(CSR_CP_CTRL)    = 3u;  /* en=1, rst_ptrs=1 */
    CRAC_REG(CSR_CP_RB_WPTR) = nwords * 4u;

    /* 5. Wait for fence completion */
    while (CRAC_REG(CSR_CP_FENCE) != FENCE_MAGIC) {
    }
    CRAC_REG(CSR_IRQ_EXT_STATUS) = 1u; /* W1C fence IRQ */

    /* 6. Signal success to testbench */
    DONE_SENTINEL = 0x600DF00Du;
    return 0;
}
