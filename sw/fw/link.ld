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
        *(.srodata*)
    } > SRAM
    .data : {
        . = ALIGN(4);
        __data_start = .;
        *(.data*)
        *(.sdata*)
        . = ALIGN(4);
        __data_end = .;
    } > SRAM
    __data_load = LOADADDR(.data);
    .bss (NOLOAD) : {
        . = ALIGN(4);
        __bss_start = .;
        *(.bss*)
        *(.sbss*)
        *(COMMON)
        *(.scommon)
        . = ALIGN(4);
        __bss_end = .;
    } > SRAM
    _stack_top = ORIGIN(SRAM) + LENGTH(SRAM) - 16;
}
