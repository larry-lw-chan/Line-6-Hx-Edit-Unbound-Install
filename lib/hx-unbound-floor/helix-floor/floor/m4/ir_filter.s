@ ir_filter.s: on the Floor, knob 1 of an IR block steps only through IR slots, and knob 1 of a NAM block only through
@ NAM captures (env NAM_IR_FILTER=1, ir_filter.py).
@
@ if_cls holds a class per User IR slot: 0 empty, 1 an IR, 2 a NAM capture, 3 a NAM Pedal model. if_send keeps it: the
@ DSP send veneer (0x281567b0, ldr.w pc,[pc] with its word at 0x281567b4) names if_send instead of the kernel's send.
@ Every User IR reaches the DSPs as message 0xf0 {6, buffer} (at boot and on every import; buffer = {n*ch+3, slot, n,
@ ch, samples}) and every clear as 0xf1 {2, slot}, so if_send reads the slot and the capture header there, then goes on
@ to the kernel's send with r0-r3 and lr as they came. A NAM capture starts 0.5, -0.5, 3.0 (tools/nam2ir.py) and a NAM
@ Pedal model the same with word 4 = 627/1024 (nam_pedal.py).
@
@ if_step replaces the window 0x2814ae30 (add r1,sp,#0x4c; mov r0,sb; bl 0x28122a48: the parameter step of a knob
@ turn, in 0x2814ad70) by a jump. It does those, then for the slot knob of an IR block (category 15: index 0, or index
@ 6 of a Dual IR) or of a NAM block (category 12, a preset id from if_pids / if_pedal, index 0) moves the new value on,
@ in the direction of the turn, to the next slot of the block's class; with none that way the value stays. The stock
@ code then stores the value and loads it as before. HX Edit and preset loads set the value elsewhere: not filtered.
@
@ if_assign / if_assign1 replace the 8-byte stubs 0x28148a84 / 0x28148a8c (movs r3,#0 / #1; b.w 0x28148908; nop) the
@ model choices go through (the model browser, the joystick on a selected block, the inspector's restore default, the
@ editor's set-model command; not preset loads, not snapshots, not favourites' own path). After the stock
@ assignment it adjusts knob 1 with a step of 0 through the knob's own path (0x2814b134), and if_step, seeing a step
@ of 0, settles the slot: when it is not of the block's class, the first slot of the class (from 1 up); with none
@ of the class on the unit, the first empty slot (silent: never one of the other kind, so an IR block never plays a
@ NAM capture as an IR); with no empty slot either it stays. So a new IR block starts on the first IR and a new NAM
@ block on the first NAM capture. Blocks of other kinds see a step of 0 too, which changes nothing.
@ A knob turn with no slot of the class that way leaves the value as it is (also when there is none at all).
@ Position independent: the build places it anywhere in RAM and writes if_pids / if_pedal.
.syntax unified
.thumb

.equ KERNEL_SEND, 0x1000dfa1        @ the veneer's stock target
.equ STEP_FN, 0x28122a49            @ the stock parameter step (its stack arguments stay in the caller's frame)
.equ STEP_RET, 0x2814ae39           @ after the window
.equ NAM_W0, 0x3f000000             @ 0.5
.equ NAM_W1, 0xbf000000             @ -0.5
.equ NAM_W2, 0x40400000             @ 3.0
.equ PEDAL_W4, 0x3f1cc000           @ 627 / 1024
.equ ASSIGN_BODY, 0x28148909        @ the model assignment's body (the stub at 0x28148a84 enters it with r3 = 0)
.equ CORE_ADJUST, 0x2814b135        @ the knob's parameter adjust (ctx, block, query, delta; [sp] accel)
.equ CORE_REST, 0x28147dd1          @ 0x28147dc8 after its first 8 bytes
.equ CORE7_REST, 0x28147e9d         @ 0x28147e94 after its first 8 bytes
.equ SAVED, 20                      @ push {r0, r4-r7} in if_step: the caller's frame is at sp + SAVED
.equ F_DELTA, 0x1c                  @ the caller's frame: the step (its r3 argument)
.equ F_OLD, 0x34                    @ the current value
.equ F_NEW, 0x3c                    @ the new value (the step's output)
.equ F_PID, 0x80                    @ the block's preset id
.equ F_CAT, 0x88                    @ its category
.equ F_SUB, 0x89                    @ its subcategory

    .text
    .align 2
if_send:                            @ r0 dsp, r1 message id, r2 -> value {u8 tag, -, -, -, u32}
    cmp r1, #0xf0
    beq if_load
    cmp r1, #0xf1
    beq if_clear
if_go:
    ldr pc, =KERNEL_SEND

if_load:
    push {r0-r3}
    ldrb r3, [r2]
    cmp r3, #6                      @ a blob
    bne if_done
    ldr r3, [r2, #4]                @ the IR buffer
    ldr r0, [r3, #4]                @ its slot (0-based)
    cmp r0, #128
    bhs if_done
    adds r3, #16                    @ sample 0
    movs r1, #1                     @ an IR, unless the NAM header is there
    ldr r2, [r3]
    ldr r12, =NAM_W0
    cmp r2, r12
    bne if_store
    ldr r2, [r3, #4]
    ldr r12, =NAM_W1
    cmp r2, r12
    bne if_store
    ldr r2, [r3, #8]
    ldr r12, =NAM_W2
    cmp r2, r12
    bne if_store
    movs r1, #2                     @ a NAM capture
    ldr r2, [r3, #16]
    ldr r12, =PEDAL_W4
    cmp r2, r12
    bne if_store
    movs r1, #3                     @ a NAM Pedal model
if_store:
    adr r2, if_cls
    strb r1, [r2, r0]
if_done:
    pop {r0-r3}
    b if_go

if_clear:
    push {r0-r3}
    ldrb r3, [r2]
    cmp r3, #2                      @ an int: the slot (0-based)
    bne if_done
    ldr r0, [r2, #4]
    cmp r0, #128
    bhs if_done
    movs r1, #0
    b if_store

if_step:                            @ jumped to from 0x2814ae30; sp is the caller's frame, r4 its query, sb the meta context
    add r1, sp, #0x4c               @ the window's instructions
    mov r0, r9
    ldr r12, =STEP_FN
    blx r12                         @ the stock step
    cmp r0, #0
    blt if_back
    push {r0, r4-r7}
    ldrb r5, [r4, #5]               @ the parameter index (query + 4, read by bytes as the caller does)
    ldrb r6, [r4, #6]
    orrs r5, r6
    ldrb r6, [r4, #7]
    orrs r5, r6
    bne if_keep
    ldrb r5, [r4, #4]
    ldrb r6, [sp, #SAVED + F_CAT]
    movs r7, #1                     @ an IR block wants IR slots
    cmp r6, #15
    bne if_amp
    cbz r5, if_filter               @ the IR (Single, or a Dual's first)
    cmp r5, #6
    bne if_keep
    ldrb r6, [sp, #SAVED + F_SUB]
    cmp r6, #1                      @ a Dual IR's second IR
    beq if_filter
    b if_keep
if_amp:
    cmp r6, #12
    bne if_keep
    cmp r5, #0
    bne if_keep
    ldrh r6, [sp, #SAVED + F_PID]
    adr r2, if_pedal
    ldrh r5, [r2]
    movs r7, #3                     @ the NAM Pedal block wants pedal models
    cbz r5, if_nam
    cmp r6, r5
    beq if_filter
if_nam:
    adr r2, if_pids
    movs r7, #2                     @ a NAM block wants NAM captures
if_pid:
    ldrh r5, [r2], #2
    cbz r5, if_keep
    cmp r6, r5
    beq if_filter
    b if_pid

if_filter:                          @ r7: the class wanted
    movs r3, #0                     @ (r3 = 1 when settling; set before the compare: movs sets the flags)
    ldr r5, [sp, #SAVED + F_NEW]
    ldr r6, [sp, #SAVED + F_OLD]
    cmp r5, r6
    bne if_turn
    ldr r1, [sp, #SAVED + F_DELTA]  @ no change: only a step of 0 (if_assign's settle) goes on
    cmp r1, #0
    bne if_keep
    adr r0, if_cls
    subs r2, r6, #1
    cmp r2, #128
    bhs if_first                    @ (0 or out of range: not a slot)
    ldrb r1, [r0, r2]
    cmp r1, r7
    beq if_keep                     @ already on a slot of its class
if_first:
    movs r5, #1                     @ from slot 1 upwards to the first of its class
    movs r4, #1
    movs r3, #1                     @ (settling: with none of its class, an empty slot, never one of the other kind)
    b if_scan
if_turn:
    ite gt
    movgt r4, #1                    @ the turn's direction
    mvnle r4, #0
    adr r0, if_cls
if_scan:                            @ r5 the slot tried, r4 the direction, r6 the value to keep when none is found
    cmp r5, #1
    blt if_none
    cmp r5, #128
    bgt if_none
    adds r2, r0, r5
    ldrb r1, [r2, #-1]
    cmp r1, r7
    beq if_found
    adds r5, r5, r4
    b if_scan
if_none:
    cbz r3, if_stay                 @ a turn with none that way: the value stays
    cbz r7, if_stay                 @ settling, and no empty slot either: stays
    movs r7, #0                     @ settling with none of its class: the first empty slot (silent)
    movs r5, #1
    b if_scan
if_stay:
    mov r5, r6
if_found:
    str r5, [sp, #SAVED + F_NEW]
if_keep:
    pop {r0, r4-r7}
if_back:
    ldr pc, =STEP_RET

if_assign:                          @ replaces the stub 0x28148a84 (movs r3,#0; b.w the body): (ctx, block, model)
    movs r3, #0
    b if_assign_any
if_assign1:                         @ replaces its twin 0x28148a8c (movs r3,#1; b.w the body): the joystick on a
    movs r3, #1                     @ selected block (app.c) and the editor's set-model command
if_assign_any:
    push {r0, r1, r4, lr}
    ldr r12, =ASSIGN_BODY
    blx r12                         @ the model goes on the block as before
if_settle:                          @ r0 the assignment's result; the stack: ctx, block, r4, the caller's lr
    mov r4, r0
    cmp r0, #0
    blt if_assigned
    sub sp, #24                     @ [sp] accel; sp+8: the query {-2: the block's model, 0: knob 1, 0}
    movs r2, #1
    str r2, [sp]
    mvn r2, #1
    str r2, [sp, #8]
    movs r2, #0
    str r2, [sp, #12]
    str r2, [sp, #16]
    ldr r0, [sp, #24]               @ ctx, block (pushed)
    ldr r1, [sp, #28]
    add r2, sp, #8
    movs r3, #0                     @ a step of 0: if_step settles the slot on the block's class
    ldr r12, =CORE_ADJUST
    blx r12                         @ as a knob turn: stored, loaded to the DSP, shown (other blocks: no change)
    add sp, #24
if_assigned:
    mov r0, r4
    add sp, #8
    pop {r4, pc}

@ The core's own assignments, which favourites, the joystick's favourites mode and the editor's parameter commands call
@ directly: their first 8 bytes become a jump here, which replays them with lr = the settle, then runs the rest.
if_core:                            @ 0x28147dc8 (ctx, block, model)
    push {r0, r1, r4, lr}
    adr r12, if_core_back
    orr lr, r12, #1
    push {r4, r5, r6, r7, lr}       @ its first 8 bytes
    sub sp, #0x14
    movs r3, #0
    mov r4, r0
    ldr pc, =CORE_REST
if_core_back:
    b if_settle

if_core7:                           @ 0x28147e94 (ctx, block, model): the same for block kind 7
    push {r0, r1, r4, lr}
    adr r12, if_core_back
    orr lr, r12, #1
    push.w {r4, r5, r6, r7, r8, lr} @ its first 8 bytes
    sub sp, #0x20
    movs r7, #0
    ldr pc, =CORE7_REST

    .ltorg
    .align 2
if_pedal:
    .hword 0                        @ the NAM Pedal block's preset id (the build writes it; 0: none)
    .hword 0
if_pids:
    .hword 0, 0, 0, 0, 0, 0, 0, 0   @ the NAM capture blocks' preset ids (the build writes them; 0 ends the list)
    .align 2
if_cls:
    .space 128                      @ per User IR slot (0-based): 0 empty, 1 IR, 2 NAM capture, 3 NAM Pedal model
