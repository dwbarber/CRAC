/* Croc-compatible SRAM startup for CRAC firmware.
 * Matches Croc bootrom ABI (rtl/bootrom/bootrom.S):
 * - Vector table at 0x1000_0000: jump to _start + exception/interrupt handler pointers.
 * - Clears .bss (real Croc tc_sram is uninitialized on power-up).
 * - Sets sp to _stack_top (0x1000_0FF0, preserving 0x1000_0FF0..0x1000_0FFF for status words).
 * - Tail-calls main() so returning from main jumps to ra (&_eoc in bootrom -> CORESTATUS).
 */
    .section .vectors, "ax", @progbits
    .option push
    .option norvc
    .align 2
    jal     x0, _start
    .word   croc_exception_handler
    .word   croc_interrupt_handler
    .option pop

    .section .text._start, "ax", @progbits
    .globl _start
_start:
    .option push
    .option norelax
    la      gp, __global_pointer$
    .option pop
    la      sp, _stack_top

    /* Zero .bss */
    la      t0, __bss_start
    la      t1, __bss_end
1:
    bgeu    t0, t1, 2f
    sw      zero, 0(t0)
    addi    t0, t0, 4
    j       1b
2:
    tail    main

    .section .text
    .weak   croc_exception_handler
    .globl  croc_exception_handler
croc_exception_handler:
    ret

    .weak   croc_interrupt_handler
    .globl  croc_interrupt_handler
croc_interrupt_handler:
    ret
