/* io_meter.c - input / output level meters for Look A (RAM trial).
 *
 * A bar under each input and output tile on the home screen, and at the foot of the first strip of an input's or an
 * output's settings: green with the level, red for a second after clipping. The levels are the audio the second core
 * receives for USB (m0_idle.s keeps it coming with no PC stream): channels 1/2 the main output,
 * channel 7 the guitar jack. So only an input that reads the guitar and an output that is the main one have a meter.
 *
 * +0 the frame present's branch (chained as look_panel's old present), +4 the old one; +8 the delay's branch, +12 the
 * stock delay. The loader sets +4 and +12.
 *
 * The paint task (present) records where the meters are; the tick, once a millisecond in the foot switch task (the
 * system's own tick comes every 10 us: far too often for this, which froze a Floor), samples the receive ring (it
 * holds 1 ms of audio) and every DRAW_EVERY ticks redraws the bars. Both draw only where the tile (or strip) they belong to is in that
 * frame and the bar's pixels are black, the card's or their own: another screen is never drawn over. */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

#define R8(a) (*(volatile u8 *)(a))
#define R32(a) (*(volatile u32 *)(a))
#define C5(r, g, b) ((r) << 10 | (g) << 5 | (b))
#define STR_(x) #x
#define STR(x) STR_(x)

#define FB0 0x285a3f50u
#define FB_SIZE 0xbb800u
#define HOME_VIEW 0x2818c21cu
#define IO_FIRST (HOME_VIEW + 0x9e4)    /* eight picture widgets, 0x4c apart: inputs 1A 1B 2A 2B, then outputs */
#define IO_ARROW (HOME_VIEW + 0x1908)
#define IO_PICTURES ((const volatile u32 *)0x280d794cu)
#define PRESET_OBJ ((u32 (*)(void))0x28114a1d)
#define IN_TYPE ((int (*)(u32, u32, u8 *))0x28139a25)
#define OUT_TYPE ((int (*)(u32, u32, u8 *))0x28139bb1)
#define MODELS_NODE 0x28175358u
#define KEYS_VIEW 0x28188eb8u

#define RING 0x20007ba0u                /* eight entries of 32 bytes: +0x10 data, +0x18 its bytes */
#define DATA_LO 0x200058c4u
#define DATA_HI 0x20005fc4u
#define SAMPLES (*(volatile u32 *)(0x20006af8u + 0x50))     /* counts every sample received */

#define TILE_CARD C5(4, 5, 6)
#define TILE_EDGE C5(8, 9, 11)
#define TILE_INK C5(29, 29, 30)
#define STRIP_CARD C5(2, 3, 4)
#define CHOSEN_EDGE C5(22, 14, 28)
#define GREEN C5(7, 25, 12)             /* the bar's colours: nothing else uses these exact ones */
#define RED C5(28, 8, 7)
#define TRACK C5(5, 6, 9)

#define DRAW_EVERY 33
#define LOOP_A 0x280a1f95              /* the foot switch loop's two delay calls: their return addresses */
#define LOOP_B 0x280a1fff
#define FULL 160                        /* the bar's range: 16 steps an octave, 10 octaves (60 dB) */
#define FALL 5                          /* steps a drawing: about 55 dB a second */
#define HOLD 30                         /* drawings red stays: about a second */
#define STALE 100                       /* ticks with nothing received: silence */
#define CLIP 0x7e800000u                /* -0.1 dB of full scale */
#define PLACES 9                        /* the eight tiles, then the strip */
#define STRIP 8

struct place {
    volatile u16 x, y, ax, ay;          /* the bar, and the tile's or strip's anchor */
    volatile u8 w, h, source, valid;    /* source 0 main output, 1 guitar */
};

static struct place place[PLACES] __attribute__((section(".data"), used)) = { { 0 } };
static u32 peak[2] __attribute__((section(".data"), used)) = { 0 };
static int shown[2] __attribute__((section(".data"), used)) = { 0 };
static int red[2] __attribute__((section(".data"), used)) = { 0 };
static u32 last_count __attribute__((section(".data"), used)) = 0;
static u32 quiet __attribute__((section(".data"), used)) = 0;
static u32 phase __attribute__((section(".data"), used)) = 0;

static u16 background(int k) { return k == STRIP ? STRIP_CARD : 0; }

/* the tile or strip the place belongs to is in this frame */
static int anchored(const volatile u16 *fb, int k)
{
    const struct place *p = &place[k];
    if (k == STRIP) {
        int column = R8(KEYS_VIEW + 0x43);
        return (R32(MODELS_NODE) & 1) && (column == 4 || column == 5) && fb[250 * 800 + 9] == CHOSEN_EDGE;
    }
    u16 top = fb[p->ay * 800 + p->ax];
    return R32(HOME_VIEW) == 1 && (top == TILE_EDGE || top == TILE_INK) &&
           fb[(p->ay + 14) * 800 + p->ax - 19] == TILE_CARD;
}

static int ours(u16 v) { return v == GREEN || v == RED || v == TRACK; }

/* the bar's pixels are free to draw on */
static int clear(const volatile u16 *fb, int k)
{
    const struct place *p = &place[k];
    u16 bg = background(k);
    for (int j = 0; j < p->h; j++) {
        const volatile u16 *row = fb + (p->y + j) * 800 + p->x;
        for (int i = 0; i < p->w; i += 3)
            if (row[i] != bg && !ours(row[i]))
                return 0;
    }
    return 1;
}

static void bar(volatile u16 *fb, int k)
{
    const struct place *p = &place[k];
    int s = p->source, clipped = red[s] > 0;
    int lit = clipped ? p->w : shown[s] * p->w / FULL;
    for (int j = 0; j < p->h; j++) {
        volatile u16 *row = fb + (p->y + j) * 800 + p->x;
        for (int i = 0; i < p->w; i++)
            row[i] = i < lit ? (clipped ? RED : GREEN) : TRACK;
    }
}

/* our pixels back to what is beside them: the bar's tile or strip has gone from this frame */
static void wipe(volatile u16 *fb, int k)
{
    const struct place *p = &place[k];
    for (int j = 0; j < p->h; j++) {
        volatile u16 *row = fb + (p->y + j) * 800 + p->x;
        u16 bg = row[-1];
        for (int i = 0; i < p->w; i++)
            if (ours(row[i]))
                row[i] = bg;
    }
}

static void put(int k, int x, int y, int w, int h, int ax, int ay, int source)
{
    struct place *p = &place[k];
    if (p->x != x || p->y != y || p->source != source || !p->w) {
        p->valid = 0;
        __asm__ volatile("" ::: "memory");
        if (p->w) {                     /* the tile moved (another preset): its old bar off both frames */
            wipe((volatile u16 *)FB0, k);
            wipe((volatile u16 *)(FB0 + FB_SIZE), k);
        }
        p->x = (u16)x, p->y = (u16)y, p->w = (u8)w, p->h = (u8)h;
        p->ax = (u16)ax, p->ay = (u16)ay, p->source = (u8)source;
        __asm__ volatile("" ::: "memory");
    }
}

/* tile k: its meter's source, or -1; *cy its centre row. As the header module chooses the tile's name */
static int tile(int k, int *cy)
{
    u32 w = IO_FIRST + 0x4c * k, image = R32(w);
    int out = k >> 2, path = k >> 1 & 1, at = 0;
    while (at < 180 && IO_PICTURES[at] != image)
        at++;
    *cy = (int)R32(w + 0x10);
    if (!R8(w + 0x1d) || at >= 180 || *cy < 85 || *cy > 262)
        return -1;
    int g = at / 6;
    if (g < 29 && IO_PICTURES[6 * g] == IO_PICTURES[6 * g + 6]) {       /* a shared picture: ask the type */
        u8 type = 0xff;
        int ok = (out ? OUT_TYPE : IN_TYPE)(PRESET_OBJ(), 20 * path + 10 * (k & 1) + (out ? 9 : 0), &type);
        int want = type + (out ? 17 : 0);
        if (ok >= 0 && type < (out ? 13 : 17) && IO_PICTURES[6 * want] == IO_PICTURES[6 * g])
            g = want;
    }
    if (!out && path && R8(IO_ARROW + 0x24 * (k & 1) + 0x1d) && !g)
        return -1;                      /* "From 1" */
    if (g == 1 || g == 2)
        return 1;                       /* Multi, Guitar */
    if (g == 17 + 1 || g == 17 + 10)
        return 0;                       /* Multi, USB 1/2 */
    return -1;
}

__attribute__((used)) static void present(u32 frame)
{
    if (frame != FB0 && frame != FB0 + FB_SIZE)
        return;
    volatile u16 *fb = (volatile u16 *)frame;
    for (int k = 0; k < PLACES; k++) {
        int source = -1, cy = 0;
        if (k < STRIP) {
            if (R32(HOME_VIEW) == 1 && !(R32(MODELS_NODE) & 1))
                source = tile(k, &cy);
            if (source >= 0) {
                int cx = k >> 2 ? 772 : 28;
                put(k, cx - 24, cy + 28, 48, 5, cx, cy - 24, source);
            }
        } else {
            int column = R8(KEYS_VIEW + 0x43), index = R8(KEYS_VIEW + 0x4f);
            if ((R32(MODELS_NODE) & 1) && column == 4 && (index == 1 || index == 2))
                source = 1;
            if ((R32(MODELS_NODE) & 1) && column == 5 && (index == 1 || index == 10))
                source = 0;
            if (source >= 0)
                put(k, 13, 466, 104, 6, 9, 250, source);
        }
        if (source >= 0 && anchored(fb, k) && clear(fb, k)) {
            place[k].valid = 1;
            bar(fb, k);
        } else {
            if (source < 0)
                place[k].valid = 0;
            if (place[k].w && !(source >= 0 && anchored(fb, k)))
                wipe(fb, k);
        }
    }
}

static u32 magnitude(int v) { return v < 0 ? 0u - (u32)v : (u32)v; }

static void sample(void)
{
    u32 main = peak[0], guitar = peak[1];
    for (int e = 0; e < 8; e++) {
        u32 data = R32(RING + 32 * e + 0x10), bytes = R32(RING + 32 * e + 0x18);
        if (data < DATA_LO || bytes > 0xe0 || data + bytes > DATA_HI || (data & 3))
            continue;
        const volatile int *s = (const volatile int *)data;
        for (u32 f = 0; f + 8 <= bytes / 4; f += 8) {
            u32 l = magnitude(s[f]), r = magnitude(s[f + 1]), g = magnitude(s[f + 6]);
            if (l > main) main = l;
            if (r > main) main = r;
            if (g > guitar) guitar = g;
        }
    }
    peak[0] = main, peak[1] = guitar;
}

static int steps(u32 v)                 /* 0 .. FULL: 60 dB up to full scale */
{
    if (!v)
        return 0;
    int n = __builtin_clz(v);
    int l = (31 - n) * 16 + (int)(v << n >> 27 & 15) - (31 * 16 - FULL);   /* full scale is 2^31 */
    return l < 0 ? 0 : l > FULL ? FULL : l;
}

__attribute__((used)) static void tick(void)
{
    u32 count = SAMPLES;
    if (count != last_count)
        last_count = count, quiet = 0;
    else if (quiet < STALE)
        quiet++;
    if (quiet < STALE)
        sample();
    if (++phase < DRAW_EVERY)
        return;
    phase = 0;
    for (int s = 0; s < 2; s++) {
        int now = steps(peak[s]);
        shown[s] = now > shown[s] - FALL ? now : shown[s] - FALL;
        if (shown[s] < 0)
            shown[s] = 0;
        red[s] = peak[s] >= CLIP ? HOLD : red[s] > 0 ? red[s] - 1 : 0;
        peak[s] = 0;
    }
    for (int k = 0; k < PLACES; k++)
        if (place[k].valid)
            for (int n = 0; n < 2; n++) {
                volatile u16 *fb = (volatile u16 *)(FB0 + n * FB_SIZE);
                if (anchored(fb, k) && clear(fb, k))
                    bar(fb, k);
            }
}

__attribute__((naked, used, section(".text.entry"))) void entry(void)
{
    __asm__("b.w im_present\n .word 0\n b.w im_delay\n .word 0\n");
}

__attribute__((naked, used)) void im_present(void)      /* r0 the finished frame */
{
    __asm__("push {r0, r1, r2, r3, r4, lr}\n bl present\n pop.w {r0, r1, r2, r3, r4, lr}\n"
            " ldr.w r12, 1f\n ldr.w pc, [r12]\n .p2align 2\n 1: .word " STR(VA) " + 4\n");
}

/* in the place of the system's delay (r0 microseconds), through its branch in SDRAM: the call from the foot switch
 * task's loop, once a millisecond, runs a tick first; every other caller goes straight on */
__attribute__((naked, used)) void im_delay(void)
{
    __asm__("ldr.w r12, 2f\n cmp lr, r12\n beq 1f\n ldr.w r12, 3f\n cmp lr, r12\n bne 4f\n"
            " 1: push {r0, lr}\n bl tick\n pop.w {r0, lr}\n"
            " 4: ldr.w r12, 5f\n ldr.w pc, [r12]\n .p2align 2\n"
            " 2: .word " STR(LOOP_A) "\n 3: .word " STR(LOOP_B) "\n 5: .word " STR(VA) " + 12\n");
}
