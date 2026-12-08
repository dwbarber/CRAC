#ifndef CRAC_REGS_H
#define CRAC_REGS_H

#include <stdint.h>

#define CRAC_CSR_BASE   0x20001000u
#define CRAC_REG(off)   (*(volatile uint32_t *)(CRAC_CSR_BASE + (off)))

#define CSR_ID              0x000u
#define CSR_CTRL            0x008u
#define CSR_STATUS          0x00Cu
#define CSR_PORT3_ADDR      0x080u
#define CSR_PORT3_WDATA     0x084u
#define CSR_PORT3_RDATA     0x088u
#define CSR_PORT3_CTRL      0x08Cu
#define CSR_CP_CTRL         0x300u
#define CSR_CP_RB_BASE      0x304u
#define CSR_CP_RB_SIZE      0x308u
#define CSR_CP_RB_WPTR      0x30Cu
#define CSR_CP_RB_RPTR      0x310u
#define CSR_CP_FENCE        0x314u
#define CSR_IRQ_EXT_STATUS  0x318u
#define CSR_IRQ_EXT_EN      0x31Cu

#define OP_NOP          0u
#define OP_SET_REG      1u
#define OP_PUSH_WORDS   2u
#define OP_WAIT_VSYNC   3u
#define OP_WAIT_IDLE    4u
#define OP_FENCE        5u
#define OP_SWAP         6u

static inline uint32_t cp_hdr(uint32_t op, uint32_t nwords) {
    return (op & 0xFFu) | ((nwords & 0xFFFFu) << 16);
}

static inline void crac_port3_write_words(uint32_t psram_addr, const uint32_t *words, uint32_t n) {
    CRAC_REG(CSR_PORT3_ADDR) = psram_addr;
    for (uint32_t i = 0; i < n; i++) {
        CRAC_REG(CSR_PORT3_WDATA) = words[i];
    }
    CRAC_REG(CSR_PORT3_CTRL) = 1u; /* flush */
    while (CRAC_REG(CSR_PORT3_CTRL) & 2u) {
        /* wait !p3_busy */
    }
}

#endif
