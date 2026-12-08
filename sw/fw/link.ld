ENTRY(_start)
MEMORY {
    SRAM (rwx) : ORIGIN = 0x10000000, LENGTH = 4K
}
SECTIONS {
    .text : {
        *(.text.start)
        *(.text*)
    } > SRAM
    .rodata : {
        *(.rodata*)
    } > SRAM
    .data : {
        *(.data*)
    } > SRAM
    .bss : {
        *(.bss*)
        *(COMMON)
    } > SRAM
    _stack_top = ORIGIN(SRAM) + LENGTH(SRAM) - 16;
}
