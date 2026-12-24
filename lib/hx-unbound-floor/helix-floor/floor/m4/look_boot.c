/* look_boot.c - Look A switched on by the firmware itself (look_boot.py builds it; stage_look.py puts it in a build).
 *
 * The three RAM loaders (auto/look_header_live.py, auto/look_panel_live.py, auto/io_meter_live.py) as one routine on
 * the unit, with the same checks and the same writes in the same order. Every check runs before the first write: a unit
 * that is not as expected stays stock.
 *
 * It starts from the system delay's branch in SDRAM (the build points it at lb_delay): the foot switch task calls that
 * once a millisecond. When the home screen has been up for SETTLE of those calls, a task of its own is started (that
 * task's stack is 1 KB; the work gets 6 KB). A unit in update mode never shows the home screen, so never runs it.
 *
 * look_boot_cfg.h holds every address and table; look_boot.py writes it from the loaders' own constants. */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

#define R8(a) (*(volatile u8 *)(a))
#define R32(a) (*(volatile u32 *)(a))
#define STR_(x) #x
#define STR(x) STR_(x)

#include "look_boot_cfg.h"

#define SETTLE 3000
#define STACK_BYTES 0x1800
#define TASK_CREATE ((int (*)(void (*)(void), u32, void *, u32, u32))0x28156771u)
#define TASK_START ((int (*)(int))0x28156ac9u)  /* a task is made stopped */
#define TASK_PRIORITY 0x10              /* the foot switch task's */
#define DELAY ((void (*)(u32))0x28156af1u)
#define TCB 0x10086280u                 /* forty tasks of 48 bytes, +0x14 bit 0: taken */
#define SCREEN0 0x281737d8u             /* bit 0: the home screen is the active one */
#define STATE60 0x281852b4u             /* 1 in the Action menu / move mode */
#define POST ((void (*)(const u32 *))0x2808b669u)   /* the UI's event post */
#define HOME_KEY 2
#define LDR_PC 0xf000f85fu              /* ldr.w pc, [pc] */

/* what a test reads: 0 waiting, 1 started, 2 on, 0x100 + n refused by check n, 3 no free task,
 * 4 the task did not start */
volatile u32 lb_status __attribute__((section(".data"), used)) = 0;
volatile u32 lb_ticks __attribute__((section(".data"), used)) = 0;
volatile u32 lb_background __attribute__((section(".data"), used)) = 0;   /* 1: Focus View's rows set */
static u32 moves[MOVES_MAX][4] __attribute__((section(".data"))) = { { 0 } };   /* widget, x, y, kind */
static u32 moved __attribute__((section(".data"))) = 0;
static u8 stack[STACK_BYTES] __attribute__((section(".data"), aligned(8))) = { 1 };

/* up to four words written with interrupts masked: no task sees half of it */
static void patch(u32 at, const u32 *w, int n)
{
    u32 mask;
    __asm__ volatile("mrs %0, primask\n cpsid i" : "=r"(mask) :: "memory");
    for (int i = 0; i < n; i++)
        R32(at + 4 * i) = w[i];
    __asm__ volatile("dsb\n isb\n msr primask, %0" :: "r"(mask) : "memory");
}

static void patch1(u32 at, u32 w) { patch(at, &w, 1); }

static void copy(u32 to, const u8 *from, int n)
{
    for (int i = 0; i < n; i++)
        R8(to + i) = from[i];
}

static int same(u32 at, const u8 *want, int n)
{
    for (int i = 0; i < n; i++)
        if (R8(at + i) != want[i])
            return 0;
    return 1;
}

static int zero(u32 at, int n)
{
    for (int i = 0; i < n; i++)
        if (R8(at + i))
            return 0;
    return 1;
}

static int local_code(u32 v) { return v >= 0x10000000u && v < 0x10100000u && (v & 1); }

/* a setter writes through the widget's surface pointer: none, or just behind the widget */
static int is_widget(u32 w, int kind)
{
    u32 s = R32(w + SURFACE[kind]);
    return s == 0 || (w < s && s <= w + 0x400);
}

static void move(u32 w, int x, int y, int kind)
{
    if (moved < MOVES_MAX) {
        moves[moved][0] = w, moves[moved][1] = (u32)x, moves[moved][2] = (u32)y, moves[moved][3] = (u32)kind;
        moved++;
    } else
        moved = MOVES_MAX + 1;          /* more than there is room for: refused */
}

/* look_panel_live.stock_positions: read before any hook */
static void stock_positions(void)
{
    moved = 0;
    for (u32 r = 0; r < sizeof PANEL / sizeof PANEL[0]; r++)
        for (u32 i = 0; i < PANEL[r][2]; i++) {
            u32 w = PANEL[r][0] + PANEL[r][1] * i, at = PANEL[r][4];
            int x = (int)R32(w + at), y = (int)R32(w + at + 4);
            if (340 <= y && y <= 440 && is_widget(w, PANEL[r][3]))
                move(w, x, y, PANEL[r][3]);
        }
    for (u32 r = 0; r < sizeof CATEGORY / sizeof CATEGORY[0]; r++)
        for (u32 i = 0; i < CATEGORY[r][2]; i++) {
            u32 w = CATEGORY[r][0] + CATEGORY[r][1] * i, at = CATEGORY[r][4];
            int x = (int)R32(w + at), y = (int)R32(w + at + 4);
            if (90 <= y && y < 290 && 0 <= x && x < 800 && is_widget(w, CATEGORY[r][3]))
                move(w, x, y, CATEGORY[r][3]);
        }
    for (u32 r = 0; r < sizeof PRESET_LIST / sizeof PRESET_LIST[0]; r++)
        for (u32 i = 0; i < PRESET_LIST[r][2]; i++) {
            u32 w = PRESET_LIST[r][0] + PRESET_LIST[r][1] * i, at = PRESET_LIST[r][4];
            int x = (int)R32(w + at), y = (int)R32(w + at + 4), kind = PRESET_LIST[r][3];
            if (x == (int)PRESET_LIST[r][5] && 0 <= y && y < 340 && is_widget(w, kind)) {
                move(w, x, y, kind);
                if (kind == KIND_RECT)
                    move(w, (int)R32(w + 0xc), (int)R32(w + 0x10), KIND_SIZE);
            }
        }
    {
        int x = (int)R32(ARROW + 0xc), y = (int)R32(ARROW + 0x10);
        if (150 <= y && y <= 240 && is_widget(ARROW, KIND_IMAGE))
            move(ARROW, x, y, KIND_IMAGE);
    }
    /* every line of the home view: a rectangle widget with its surface just behind it */
    for (u32 r = HOME_VIEW; r < HOME_VIEW + HOME_SIZE; r += 4) {
        if (R32(r + 0x18) != r + 0x1c)
            continue;
        int x = (int)R32(r + 4), y = (int)R32(r + 8), wide = (int)R32(r + 12), high = (int)R32(r + 16);
        if (0 <= x && x < 800 && 60 <= y && y < 340 && 0 < wide && wide <= 800 && 0 < high && high <= 200) {
            move(r, x, y, KIND_RECT);
            if (wide <= 6 && 6 < high)
                move(r, wide, high, KIND_SIZE);
        }
    }
}

/* a widget's surface keeps the area it repaints, grown over every place the widget has been: set to the widget's now */
static void settle(u32 w, int kind)
{
    u32 s = R32(w + SURFACE[kind == KIND_SIZE ? KIND_RECT : kind]);
    if (!s)
        return;
    for (int i = 0; i < 4; i++)
        if (R32(s + 16 + 4 * i) > 800)
            return;
    for (int i = 0; i < 4; i++)
        R32(s + 4 * i) = R32(s + 16 + 4 * i);
}

static void reposition(void)
{
    for (u32 i = 0; i < moved; i++)
        ((void (*)(u32, int, int))(HOOK_AT[moves[i][3]] | 1))(moves[i][0], (int)moves[i][1], (int)moves[i][2]);
    for (u32 i = 0; i < moved; i++)
        settle(moves[i][0], (int)moves[i][3]);
}

static int check(void)
{
    u32 node = R32(NODE_PTR);
    /* the header */
    if (node < 0x28100000u || node >= 0x28200000u || (node & 3)) return 1;
    if (R32(node + 8) != HANDLER_STOCK || R32(node + 12) != HOME_VIEW) return 2;
    if (R32(node + 4) != HOME_PAINT) return 3;
    if (R32(FE_CFG) != DM_CFG) return 4;
    /* the code the build put in place */
    if (R32(HEADER_VA) != HEADER_WORD || R32(PANEL_VA) != PANEL_WORD || R32(PANEL_FAR) != FAR_WORD) return 5;
    if (R32(METER_VA) != METER_WORD || R32(FONT_VA) != FONT_WORD) return 6;
    /* the screens */
    for (u32 n = 0; n < HOOKS; n++)
        if (R32(HOOK_AT[ORDER[n]]) != HOOK_STOCK[ORDER[n]][0] || R32(HOOK_AT[ORDER[n]] + 4) != HOOK_STOCK[ORDER[n]][1])
            return 7;
    if (R32(PRESENT_LITERAL - 4) != LDR_PC || !local_code(R32(PRESENT_LITERAL))) return 8;
    if (R32(PROBE_AT) != PROBE_OLD) return 9;
    if (R32(PICTURE_AT) != PICTURE_OLD || R32(WIPE_AT) != WIPE_OLD || (R32(WIPE_WORD) && R32(WIPE_WORD) != WIPE_SIZE))
        return 10;
    for (int e = 0; e < 2; e++) {
        u32 slot = R8(SLOT_AT + 2 * e) | R8(SLOT_AT + 2 * e + 1) << 8;
        if (slot != NO_SETTING && slot != SETTING_ID[e]) return 11;
        for (int t = 0; t < 2; t++) {
            u32 at = LABEL_TABLE[t] + LABEL * SETTING_ID[e];
            if (!zero(at, LABEL) && !same(at, SETTING_LABEL[e], LABEL)) return 12;
        }
    }
    if (R32(TEXT_FN) != LDR_PC || !local_code(R32(TEXT_LITERAL))) return 13;
    if (R32(HOME_VIEW) != 1) return 14;
    if (R32(POST_LITERAL - 4) != LDR_PC || !local_code(R32(POST_LITERAL))) return 15;
    for (u32 n = 0; n < PAINTS; n++) {
        if (R32(PAINT[n][0]) != PAINT[n][1]) return 16;
        if (PAINT[n][2] && R32(PAINT[n][0] + 8) != PAINT[n][2]) return 17;
    }
    if (R32(FILL_AT) >> 16 != (FILL_OLD & 0xffff) || (R32(FILL_AT + 4) & 0xffff) != FILL_OLD >> 16) return 18;
    stock_positions();
    if (moved > MOVES_MAX) return 19;
    return 0;
}

/* Focus View's background header, read by the stock the first time Focus View shows */
static void background(void)
{
    if (R32(BG_AT) == 0x47425848u && R32(BG_AT + 12) == (52u | 288u << 16)) {   /* "HXBG", y0 52, 288 rows */
        patch1(BG_AT + 12, 52u | 248u << 16);
        lb_background = 1;
    }
}

/* everything drawn again the stock's own way: the Home key twice (Focus View and back), which also has the stock load
 * Focus View's background. The events as the stock's key task posts them */
static void redraw(void)
{
    static u32 event[2] __attribute__((section(".data"))) = { 1 | HOME_KEY << 8, 0 };
    for (int tap = 0; tap < 2; tap++) {
        for (u32 value = 1; value <= 2; value++) {      /* pressed, released */
            event[1] = value;
            POST(event);
            DELAY(value == 1 ? 100000 : 700000);
        }
        background();
    }
}

static void switch_on(void)
{
    u32 node = R32(NODE_PTR), w[2];
    /* the header: its old paint, the meter's settings; the node's paint; bypassed blocks' pictures dimmed */
    R32(HEADER_VA + 4) = HOME_PAINT;
    R32(HEADER_VA + 76) = DM_CFG;
    __asm__ volatile("dsb\n isb" ::: "memory");
    patch1(node + 4, HEADER_ENTRY);
    for (int n = 0; n < 2; n++) {
        w[0] = 1, w[1] = 0x3def;
        patch(DIM_AT[n], w, 2);
    }
    stock_positions();                  /* again: the stock has had time to move since the check */
    /* the screens */
    R32(PANEL_VA + OLD_POST_AT) = R32(POST_LITERAL);
    R32(PANEL_VA + OLD_HOME_AT) = HEADER_ENTRY;
    R32(PANEL_VA + SETTINGS_BYTES_AT) = DM_CFG;
    R32(PANEL_VA + 24) = R32(PRESENT_LITERAL);
    R32(PANEL_VA + OLD_TEXT_AT) = R32(TEXT_LITERAL);
    R32(PANEL_VA + OLD_HANDLER_AT) = HANDLER_STOCK;
    for (u32 n = 0; n < PAINTS; n++)
        R32(PANEL_VA + PAINT[n][4]) = R32(PAINT[n][0]);
    __asm__ volatile("dsb\n isb" ::: "memory");
    patch1(PROBE_AT, PROBE_NEW);
    for (u32 n = 0; n < HOOKS; n++) {
        w[0] = LDR_PC, w[1] = (PANEL_VA + HOOK_OFF[ORDER[n]]) | 1;
        patch(HOOK_AT[ORDER[n]], w, 2);
    }
    patch1(PRESENT_LITERAL, (PANEL_VA + PRESENT_AT) | 1);
    patch1(node + 8, (PANEL_VA + HANDLER_AT) | 1);
    patch1(node + 4, (PANEL_VA + HOME_AT) | 1);
    patch1(POST_LITERAL, (PANEL_VA + POST_AT) | 1);
    for (u32 n = 0; n < PAINTS; n++)
        patch1(PAINT[n][0], (PANEL_VA + PAINT[n][3]) | 1);
    reposition();
    patch1(TEXT_LITERAL, (PANEL_VA + TEXT_AT) | 1);          /* before the switch shows */
    for (int e = 0; e < 2; e++)
        for (int t = 0; t < 2; t++)
            copy(LABEL_TABLE[t] + LABEL * SETTING_ID[e], SETTING_LABEL[e], LABEL);
    for (int e = 0; e < 2; e++) {                            /* the slots last: never shown without a name */
        R8(SLOT_AT + 2 * e) = (u8)SETTING_ID[e];
        R8(SLOT_AT + 2 * e + 1) = (u8)(SETTING_ID[e] >> 8);
    }
    /* Focus View stops above the raised title (its background's rows follow once the stock has loaded them) */
    patch1(PICTURE_AT, PICTURE_NEW);
    patch1(WIPE_WORD, WIPE_SIZE);
    patch1(WIPE_AT, WIPE_NEW);
    w[0] = (R32(FILL_AT) & 0xffff) | FILL_NEW << 16;
    w[1] = (R32(FILL_AT + 4) & 0xffff0000u) | FILL_NEW >> 16;
    patch(FILL_AT, w, 2);
    /* the level meters, chained after the screens' present; the delay's branch becomes theirs */
    R32(METER_VA + METER_OLD_PRESENT_AT) = R32(PANEL_VA + 24);
    R32(METER_VA + METER_OLD_TICK_AT) = DELAY_STOCK;
    __asm__ volatile("dsb\n isb" ::: "memory");
    patch1(PANEL_VA + 24, (METER_VA + METER_PRESENT_AT) | 1);
    patch1(DELAY_SLOT, (METER_VA + METER_TICK_AT) | 1);
    redraw();
}

__attribute__((used)) static void run(void)
{
    int why = check();
    if (why)
        lb_status = 0x100 + why;
    else {
        switch_on();
        lb_status = 2;
    }
    for (;;) {
        if (lb_status == 2)
            background();
        DELAY(100000);
    }
}

__attribute__((naked, used)) static void task(void)
{
    __asm__("bl run\n b .\n");
}

static int free_tasks(void)
{
    int n = 0;
    for (int i = 0; i < 40; i++)
        n += !(R32(TCB + 48 * i + 0x14) & 1);
    return n;
}

__attribute__((used)) static void tick(void)
{
    if (lb_status)
        return;
    if (R32(HOME_VIEW) != 1 || !(R32(SCREEN0) & 1) || R8(STATE60)) {
        lb_ticks = 0;
        return;
    }
    if (++lb_ticks < SETTLE)
        return;
    if (free_tasks() < 2) {             /* the system stops for good when none is left */
        lb_status = 3;
        return;
    }
    lb_status = 1;
    int id = TASK_CREATE(task, TASK_PRIORITY, stack, STACK_BYTES, 0);
    if (id < 0 || TASK_START(id) < 0)
        lb_status = 4;
}

__attribute__((naked, used, section(".text.entry"))) void entry(void)
{
    __asm__("b.w lb_delay\n");
}

/* in the place of the system's delay (r0 microseconds): a call from the foot switch task's loop runs a tick first;
 * every caller goes on to the stock delay */
__attribute__((naked, used)) void lb_delay(void)
{
    __asm__("ldr.w r12, 2f\n cmp lr, r12\n beq 1f\n ldr.w r12, 3f\n cmp lr, r12\n bne 4f\n"
            " 1: push {r0, r1, r2, r3, r4, lr}\n bl tick\n pop.w {r0, r1, r2, r3, r4, lr}\n"
            " 4: ldr.w pc, 5f\n .p2align 2\n"
            " 2: .word " STR(LOOP_A) "\n 3: .word " STR(LOOP_B) "\n 5: .word " STR(DELAY_STOCK) "\n");
}
