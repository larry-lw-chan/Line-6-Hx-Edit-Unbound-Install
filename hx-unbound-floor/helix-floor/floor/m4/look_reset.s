@ look_reset.s - Look A's parts in SDRAM copied into place at reset (stage_look.py).
@
@ The build appends them to segment 2, which ends where the zeroed data begins: the reset code's call that zeroes it
@ (bl 0x10000144 at 0x10000118; r0, r1 the range) comes here first. Layout at SRC: u32 MAGIC, u32 parts, then per part
@ u32 address, u32 words, the words. The zeroing then wipes SRC, so a second run of the reset code (0x1000012c) finds
@ no magic and copies nothing. Only registers are saved on the reset stack.
        .syntax unified
        .thumb
        .text
        .global look_reset
look_reset:
        push {r0, r1, r2, r3, r4, lr}
        ldr r0, =SRC
        ldr r1, [r0]
        ldr r2, =MAGIC
        cmp r1, r2
        bne 3f
        ldr r3, [r0, #4]
        adds r0, #8
1:      ldmia r0!, {r1, r2}
2:      ldr r4, [r0], #4
        str r4, [r1], #4
        subs r2, #1
        bne 2b
        subs r3, #1
        bne 1b
        dsb
        isb
3:      pop {r0, r1, r2, r3, r4, lr}
        ldr pc, =ZERO
        .pool
