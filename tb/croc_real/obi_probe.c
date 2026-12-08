/* Real-Croc OBI protocol, error response, .bss init, and fast-IRQ cross-check firmware.
 * Exercises crac_croc_bridge inside Croc's user_domain (0x2000_1000..0x2000_1FFF).
 *
 * Status words at 0x1000_0FF0..0x1000_0FFC:
 *   FW_WORD(0): pass_mask (expected 0x0000_01FF)
 *   FW_WORD(1): (exc_count << 16) | (irq_count << 8) | last_irq_id
 *   FW_WORD(2): sentinel (0x600DF00D on pass, 0xDEADxxxx on fail)
 *   FW_WORD(3): CSR_CP_FENCE readback (expected 0xCAFEBABE)
 */
#include "crac_regs.h"

#define FW_WORD(i, v)  (*(volatile uint32_t *)(0x10000FF0u + ((uint32_t)(i) << 2)) = (v))
#define SENTINEL_OK    0x600DF00Du
#define FENCE_MAGIC    0xCAFEBABEu
#define RB_PSRAM_ADDR  0x01038000u

/* Uninitialized globals in .bss: real Croc tc_sram has SimInit="none", so crt0_croc.S must zero them. */
static uint32_t bss_canary[4];

static volatile uint32_t exc_count;
static volatile uint32_t last_mcause;
static volatile uint32_t irq_count;
static volatile uint32_t last_irq_id;

void croc_exception_handler(uint32_t mcause) {
    last_mcause = mcause;
    exc_count++;
    uint32_t mepc;
    asm volatile("csrr %0, mepc" : "=r"(mepc));
    asm volatile("csrw mepc, %0" ::"r"(mepc + 4u));
}

void croc_interrupt_handler(uint32_t irq_id) {
    last_irq_id = irq_id;
    irq_count++;
    if (irq_id == 20u) {
        CRAC_REG(CSR_IRQ_EXT_STATUS) = 1u; /* W1C fence IRQ */
    }
}

static const uint32_t fence_pkt[] = {
    (OP_FENCE | (1u << 16)), FENCE_MAGIC,
};

int main(void) {
    uint32_t pass = 0u;

    /* Bit 0: .bss zero-init check */
    if ((bss_canary[0] | bss_canary[1] | bss_canary[2] | bss_canary[3]) == 0u &&
        exc_count == 0u && irq_count == 0u) {
        pass |= (1u << 0);
    }

    /* Wait for GPU mem_ready (bit 0) and boot_done (bit 7) */
    while ((CRAC_REG(CSR_STATUS) & 0x81u) != 0x81u) {
    }

    /* Bit 1: CRAC_ID word read */
    if (CRAC_REG(CSR_ID) == 0x43524143u) {
        pass |= (1u << 1);
    }

    /* Bit 2: Back-to-back CSR write/read burst across async CDC + obi_xbar/obi_demux
     * (also overlaps with concurrent JTAG SBA reads of CSR_ID in tb_croc_real) */
    int burst_ok = 1;
    for (uint32_t i = 0; i < 128u; i++) {
        uint32_t addr_val = (0x01000000u + (i << 8)) & 0x01FFFFFFu;
        uint32_t size_val = 6u + (i & 7u);
        CRAC_REG(CSR_CP_RB_BASE) = addr_val;
        CRAC_REG(CSR_CP_RB_SIZE) = size_val;
        CRAC_REG(CSR_PORT3_ADDR) = addr_val ^ 0x000000FCu;
        uint32_t r_base = CRAC_REG(CSR_CP_RB_BASE);
        uint32_t r_size = CRAC_REG(CSR_CP_RB_SIZE);
        uint32_t r_p3   = CRAC_REG(CSR_PORT3_ADDR);
        if (r_base != addr_val || r_size != size_val || r_p3 != (addr_val ^ 0x000000FCu)) {
            burst_ok = 0;
            break;
        }
    }
    if (burst_ok) {
        pass |= (1u << 2);
    }

    /* Bit 3: Sub-word halfword write (be=4'b0011) -> obi_err=1 -> Store Access Fault (mcause=7) */
    last_mcause = 0u;
    uint32_t prev_exc = exc_count;
    *(volatile uint16_t *)(CRAC_CSR_BASE + CSR_PORT3_ADDR) = 0x1234u;
    if (exc_count == prev_exc + 1u && last_mcause == 7u) {
        pass |= (1u << 3);
    }

    /* Bit 4: Sub-word byte write (be=4'b0010) -> obi_err=1 -> Store Access Fault (mcause=7) */
    last_mcause = 0u;
    prev_exc = exc_count;
    *(volatile uint8_t *)(CRAC_CSR_BASE + CSR_PORT3_ADDR + 1u) = 0x5Au;
    if (exc_count == prev_exc + 1u && last_mcause == 7u) {
        pass |= (1u << 4);
    }

    /* Bit 5: Out-of-window read at 0x2000_2000 (inside UserDesign, caught by obi_to_csr) -> mcause=5 */
    last_mcause = 0u;
    prev_exc = exc_count;
    volatile uint32_t dummy1 = *(volatile uint32_t *)0x20002000u;
    (void)dummy1;
    if (exc_count == prev_exc + 1u && last_mcause == 5u) {
        pass |= (1u << 5);
    }

    /* Bit 6: Out-of-UserAddrMap read at 0x3000_0000 (caught by Croc i_user_err) -> mcause=5 */
    last_mcause = 0u;
    prev_exc = exc_count;
    volatile uint32_t dummy2 = *(volatile uint32_t *)0x30000000u;
    (void)dummy2;
    if (exc_count == prev_exc + 1u && last_mcause == 5u) {
        pass |= (1u << 6);
    }

    /* Bit 7: Sub-word reads on CSR_ID (0x43524143) succeed without error */
    prev_exc = exc_count;
    uint8_t b0 = *(volatile uint8_t *)(CRAC_CSR_BASE + CSR_ID + 0u);
    uint8_t b1 = *(volatile uint8_t *)(CRAC_CSR_BASE + CSR_ID + 1u);
    uint8_t b2 = *(volatile uint8_t *)(CRAC_CSR_BASE + CSR_ID + 2u);
    uint8_t b3 = *(volatile uint8_t *)(CRAC_CSR_BASE + CSR_ID + 3u);
    if (exc_count == prev_exc && b0 == 0x43u && b1 == 0x41u && b2 == 0x52u && b3 == 0x43u) {
        pass |= (1u << 7);
    }

    /* Bit 8: GPU fence IRQ -> crac_croc_bridge.cpu_irq -> Croc interrupts_i[0] -> CVE2 IRQ 20 */
    crac_port3_write_words(RB_PSRAM_ADDR, fence_pkt, 2u);
    CRAC_REG(CSR_CP_RB_BASE) = RB_PSRAM_ADDR;
    CRAC_REG(CSR_CP_RB_SIZE) = 10u;
    CRAC_REG(CSR_IRQ_EXT_STATUS) = 1u; /* clear any stale pending */
    CRAC_REG(CSR_IRQ_EXT_EN) = 1u;
    CRAC_REG(CSR_CP_CTRL) = 3u;

    /* Enable fast IRQ 20 (mie[20]) and global MIE (mstatus[3]) */
    uint32_t mie_bit = 1u << 20;
    asm volatile("csrs mie, %0" ::"r"(mie_bit));
    asm volatile("csrsi mstatus, 8");

    CRAC_REG(CSR_CP_RB_WPTR) = 8u; /* publish 2-word FENCE packet */

    while (CRAC_REG(CSR_CP_FENCE) != FENCE_MAGIC) {
    }
    /* Wait briefly for synchronized IRQ pulse to reach CVE2 */
    for (volatile uint32_t spin = 0; spin < 64u && irq_count == 0u; spin++) {
    }
    asm volatile("csrci mstatus, 8");
    asm volatile("csrc mie, %0" ::"r"(mie_bit));

    if (irq_count == 1u && last_irq_id == 20u && CRAC_REG(CSR_CP_FENCE) == FENCE_MAGIC) {
        pass |= (1u << 8);
    }

    FW_WORD(0, pass);
    FW_WORD(1, (exc_count << 16) | ((irq_count & 0xFFu) << 8) | (last_irq_id & 0xFFu));
    FW_WORD(3, CRAC_REG(CSR_CP_FENCE));
    if (pass == 0x1FFu) {
        FW_WORD(2, SENTINEL_OK);
        return 0;
    } else {
        FW_WORD(2, 0xDEAD0000u | pass);
        return 1;
    }
}
