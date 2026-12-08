/* Linker script targeting real Croc SRAM (2 x 512 words = 4 KiB @ 0x1000_0000..0x1000_0FFF).
 * Top 16 bytes (0x1000_0FF0..0x1000_0FFF) are reserved above _stack_top for CRAC firmware status words.
 */
OUTPUT_ARCH("riscv")
ENTRY(_start)

MEMORY {
    SRAM (rwx) : ORIGIN = 0x10000000, LENGTH = 4K
}

SECTIONS {
    /DISCARD/ : {
        *(.riscv.attributes)
        *(.comment)
    }

    . = ORIGIN(SRAM);

    .vectors : ALIGN(4) {
        KEEP(*(.vectors))
    } > SRAM

    .text._start : ALIGN(4) {
        *(.text._start)
    } > SRAM

    .text : ALIGN(4) {
        *(.text)
        *(.text.*)
        *(.rodata)
        *(.rodata.*)
    } > SRAM

    .data : ALIGN(4) {
        *(.sdata)
        *(.sdata.*)
        *(.data)
        *(.data.*)
    } > SRAM

    .bss : ALIGN(4) {
        __bss_start = .;
        *(.sbss)
        *(.sbss.*)
        *(.bss)
        *(.bss.*)
        *(COMMON)
        . = ALIGN(4);
        __bss_end = .;
    } > SRAM

    __global_pointer$ = ADDR(.data) + 0x800;
    _stack_top = ORIGIN(SRAM) + LENGTH(SRAM) - 16;
}
