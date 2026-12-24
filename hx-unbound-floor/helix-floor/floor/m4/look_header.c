/* look_header.c - Look A, stage 1: the new title bar, drawn over the stock one (dev mode: RAM only).
 *
 * Takes the home view node's paint pointer (stock registry node at *0x2818dbd8, word 1; the meter module's dm_paint):
 * lh_paint runs the old paint, then draws rows 0..60 into the same frame: three cards on black - the preset's number,
 * name and edited dot; the snapshot's number and name in a yellow outline; each path's DSP use. It draws only while the
 * stock title shows the preset number and name (not "Bypass Assign" / "Controller Assign") and the font is loaded; a
 * frame buffer that held the new header and no longer should is wiped black and the stock title widgets marked dirty,
 * before the old paint. Everything shown is read from the firmware's own copies: nothing is stored, no setting changed.
 *
 * Stage 2, block tiles: after the old paint each path block's 48 x 48 frame in the home view is covered round its 36 x 36
 * picture (the installed build's block pictures, m4/focus_emmc.s) by a dark tile with the category colour as an underline
 * and a dot (grey when bypassed, selected or not); the selected block gets a 54 x 54 ring in its colour. Colour and bypass come from the
 * installed picture store's tables, so nothing is read from the frame to find them. Not in Focus View.
 *
 * Inputs and outputs: each shown input / output picture is covered by a tile like the blocks': IN or OUT, a small
 * drawing and the source's or destination's name; a selected one (the stock's lit picture) gets a white border. Which
 * one it is comes from the stock's picture table; where several share a picture, from the path's input / output type.
 * Path 2 fed from path 1 (the stock's hook arrow) reads "From 1". Not in Focus View.
 *
 * A preset name has at most 16 characters, a snapshot name 10; one wider than its card is drawn narrower.
 *
 * Linked at VA: +0 the entry branch, +4 the old paint (set at install), +8 the font blob's address (look_header.py),
 * +12 bits: which frame buffer holds our header, +16 / +20 the last and the longest time one drawing of it took (the
 * firmware's timer, 10 us a tick), +40 the text colour table, +72 tiles on (1), +76 the meter module's settings bytes
 * (set at install: byte 2 is Focus View), +80 the last time the tiles took, +88 the header's drawing, which the screen
 * module (look_panel.c) calls on screens of its own: it names a screen in place of the preset. */
typedef unsigned char u8;
typedef signed char s8;
typedef unsigned short u16;
typedef unsigned int u32;

#define R8(a) (*(volatile u8 *)(a))
#define R32(a) (*(volatile u32 *)(a))

#define HOME_VIEW 0x2818c21cu
#define W_NUMBER (HOME_VIEW + 0x16c0)   /* text widgets: +0 string, +0x2a shown, +0x2c surface */
#define W_NAME (HOME_VIEW + 0x16f0)
#define W_BYPASS (HOME_VIEW + 0x1720)
#define W_CONTROL (HOME_VIEW + 0x1750)
#define I_EDITED (HOME_VIEW + 0x1820)   /* image widgets: +0x1d visible, +0x20 surface */
#define I_SNAPCAM (HOME_VIEW + 0x1870)
#define I_SNAPNUM (HOME_VIEW + 0x18bc)
#define SNAP_NOW 0x2818f2b3u            /* the current snapshot, 0..7 */
#define SNAP_NAMES 0x2818deaeu
#define SNAP_STRIDE 0x2d4u
#define FB0 0x285a3f50u
#define DSP_MODEL 0x284e5758u
#define NODES 0x5060u
#define ID_PATHS 122                    /* "DSP Meter / Paths": 0 Off */

#define DSP_LOCK ((void (*)(int))0x2813e63d)
#define DSP_UNLOCK ((void (*)(int))0x2813e655)
#define GET_VALUE ((int (*)(int, u32 *))0x28150829)
#define WLOCK ((void (*)(void))0x2808ee39)
#define WUNLOCK ((void (*)(void))0x2808ee45)
#define DIRTY ((void (*)(u32))0x2808ee29)
#define TICK ((u32 (*)(void))0x28156c79)

#define OLD_PAINT R32(VA + 4)
#define FONT R32(VA + 8)
#define DRAWN R32(VA + 12)
#define LAST_TICKS R32(VA + 16)
#define MAX_TICKS R32(VA + 20)
#define MARK(k) R32(VA + 24 + 4 * (k))     /* ticks into the last drawing: DSP data, cards, preset, snapshot */
#define LUT ((u16 *)(VA + 40))             /* 16 colours: text's background to ink */
#define TILES_ON R32(VA + 72)
#define DM_CFG R32(VA + 76)
#define TILE_TICKS R32(VA + 80)

#define SEL_BLOCK ((u32 (*)(u32 *))0x281043e9)
#define PRESET_OBJ ((u32 (*)(void))0x28114a1d)
#define BLOCK_DESC ((int (*)(u32, u32, void *))0x28148ccd)
#define ICONS 0x29a00000u               /* the block picture store in RAM: "HXPI", +4 u16 size, +6 u16 preset ids, +16 the */
#define ICONS_MAGIC 0x49505848u         /* bypassed frames' bitmap by image index, +144 u16 picture[preset id], */
#define ICONS_OFF (ICONS + 16)          /* +1912 the NAM block's preset id, +2304 u16 category colour by frame image */
#define ICONS_COLOUR (ICONS + 2304)

#define C555(r, g, b) ((u16)(((r) >> 3) << 10 | ((g) >> 3) << 5 | (b) >> 3))
#define CARD C555(37, 41, 51)
#define INK C555(236, 238, 242)
#define DIM C555(150, 156, 170)
#define TRACK C555(62, 68, 82)
#define EDGE C555(70, 76, 90)
#define DOT C555(240, 201, 74)          /* the edited dot, the snapshot's outline and square, the DSP label */
#define GREEN C555(63, 197, 107)
#define YELLOW C555(227, 182, 58)
#define RED C555(226, 72, 60)
#define BADGE_INK C555(13, 14, 18)

#define W 800
#define HIGH 300                        /* text stays above this row: the knob panel starts there */
#define ROWS 61                         /* the rows drawn; the stock title (to row 53) is inside */
#define MID 30                          /* capitals are centred on this row */
#define CARD_Y 3
#define CARD_H 54
#define PRESET_X 2
#define PRESET_W 424
#define SNAP_X 430
#define SNAP_W 214
#define DSP_X 648
#define DSP_W 150

#define MAGIC 0x3546414cu               /* "LAF5" */
enum { PRESET, SNAPSHOT, DIGIT, LABEL, SMALL, IO_NAME, IO_TAG, IO_ICON };

struct glyph { u8 adv, w, top, rows; u32 at; };
struct atlas { u16 h, pad; struct glyph g[95]; };
/* at[8]: the inputs' and outputs' entries, 10 bytes each: the drawing's character, the name */
struct font { u32 magic, size; s8 digit[8]; u8 centre[8]; u32 at[9]; };

__attribute__((naked, section(".text.entry"))) void entry(void)
{
    __asm__("b.w lh_paint\n .word 0\n .word 0x29f80000\n .word 0\n .word 0\n .word 0\n .word 0\n .word 0\n .word 0\n .word 0\n"
            " .space 32\n .word 1\n .word 0\n .word 0\n .word 0\n .word header\n");
}

/* n pixels of one colour (most of the title bar is flat): 16 a burst store, SDRAM's fast way */
static void span(u16 *p, int n, u16 c)
{
    u32 cc = c | (u32)c << 16;
    if (n > 0 && ((u32)p & 2)) { *p++ = c; n--; }
    u32 *q = (u32 *)p;
    if (n >= 16) {
        u32 blocks = (u32)n >> 4;
        n &= 15;
        __asm__ volatile("mov r4, %2\n mov r5, %2\n mov r6, %2\n mov r8, %2\n mov r9, %2\n mov r10, %2\n mov r11, %2\n"
                         " mov r12, %2\n"
                         "1: stmia %0!, {r4, r5, r6, r8, r9, r10, r11, r12}\n subs %1, #1\n bne 1b\n"
                         : "+r"(q), "+r"(blocks)
                         : "r"(cc)
                         : "r4", "r5", "r6", "r8", "r9", "r10", "r11", "r12", "memory", "cc");
    }
    for (; n >= 2; n -= 2) *q++ = cc;
    if (n > 0) *(u16 *)q = c;
}

/* how many pixels a rounded corner of radius r cuts off each end of row j (0..h-1) */
static int cut(int j, int h, int r)
{
    int dy = r - j > j - (h - 1 - r) ? r - j : j - (h - 1 - r);
    if (dy < 0) dy = 0;
    int skip = 0;
    while (skip < r && (r - skip) * (r - skip) + dy * dy > r * r) skip++;
    return skip;
}

static void rrect(u16 *fb, int x, int y, int w, int h, u16 c, int r)
{
    for (int j = 0; j < h; j++) {
        int skip = r ? cut(j, h, r) : 0;
        span(fb + (y + j) * W + x + skip, w - 2 * skip, c);
    }
}

/* a row of a card: black outside its rounded ends */
static void slot(u16 *p, int w, int skip, u16 c)
{
    span(p, skip, 0);
    span(p + skip, w - 2 * skip, c);
    span(p + w - skip, skip, 0);
}

/* the black bar and its cards, every pixel written once */
static void cards(u16 *fb, int snap, int meters)
{
    for (int j = 0; j < ROWS; j++) {
        u16 *row = fb + j * W;
        int k = j - CARD_Y;
        if (k < 0 || k >= CARD_H) { span(row, W, 0); continue; }
        int s = cut(k, CARD_H, 9);
        span(row, PRESET_X, 0);
        slot(row + PRESET_X, PRESET_W, s, CARD);
        span(row + PRESET_X + PRESET_W, SNAP_X - PRESET_X - PRESET_W, 0);
        u16 *q = row + SNAP_X;
        if (!snap) {
            span(q, SNAP_W, 0);
        } else if (k >= 2 && k < CARD_H - 2) {      /* the yellow outline, 2 px, around the card */
            int in = 2 + cut(k - 2, CARD_H - 4, 7);
            span(q, s, 0);
            span(q + s, in - s, DOT);
            span(q + in, SNAP_W - 2 * in, CARD);
            span(q + SNAP_W - in, in - s, DOT);
            span(q + SNAP_W - s, s, 0);
        } else {
            slot(q, SNAP_W, s, DOT);
        }
        span(row + SNAP_X + SNAP_W, DSP_X - SNAP_X - SNAP_W, 0);
        if (meters) slot(row + DSP_X, DSP_W, s, CARD);
        else span(row + DSP_X, DSP_W, 0);
        span(row + DSP_X + DSP_W, W - DSP_X - DSP_W, 0);
    }
}

#include "look_tiles.h"                /* corner tables, made by look_header.py */

/* colour c at n / 16 coverage over b */
static u16 cover(u16 b, u16 c, int n)
{
    int out = 0;
    for (int sh = 10; sh >= 0; sh -= 5) {
        int from = b >> sh & 31, to = c >> sh & 31;
        out |= ((from * (16 - n) + to * n + 8) >> 4) << sh;
    }
    return (u16)out;
}

/* the margin round a block's picture, a box of side n starting `out` pixels outside the 48 x 48 frame at (x, y): the
 * quarter at the top left (column i, row m from the nearer edge) is mirrored into the other three */
static u16 margin_pixel(int i, int m, int sel, u16 c)
{
    if (!sel) {
        if (i < 9 && m < 9) return tile_corner[m][i];
        return !i || !m ? TILE_EDGE : 0;
    }
    if (i < 12 && m < 12) return cover(cover(0, c, ring_out[m][i]), 0, ring_in[m][i]);
    return i < 4 || m < 4 ? c : 0;
}

static void tile(u16 *fb, int x, int y, int sel, u16 c, u16 mark)
{
    int out = sel ? 3 : 0, n = 48 + 2 * out, side = 6 + out;  /* side: the margin's width left and right of the picture */
    u16 *top = fb + (y - out) * W + x - out;
    for (int j = 0; j < n; j++) {
        u16 *row = top + j * W;
        int m = j < n / 2 ? j : n - 1 - j;
        int full = m < side;                    /* above or below the picture: the whole row */
        int upto = full ? 12 : side;
        for (int i = 0; i < upto; i++) {
            u16 v = margin_pixel(i, m, sel, c);
            row[i] = v;
            row[n - 1 - i] = v;
        }
        if (full) span(row + 12, n - 24, sel ? (m < 4 ? c : 0) : (m ? 0 : TILE_EDGE));
    }
    /* the underline, 36 x 3 with soft ends. Row 43, not 42: the installed build takes any lit pixel on screen row 180
     * (x 150 .. 700, every 50th) for a leftover of Focus View and blanks the paths, and a row B frame's row 42 is there */
    for (int j = 0; j < 3; j++) {
        u16 *row = fb + (y + 43 + j) * W + x + 6;
        for (int i = 0; i < 2; i++) {
            u16 v = cover(0, mark, line_end[j][i]);
            row[i] = v;
            row[35 - i] = v;
        }
        span(row + 2, 32, mark);
    }
    for (int j = 0; j < 6; j++) {               /* the dot, over the tile and the picture's corner */
        u16 *row = fb + (y + 4 + j) * W + x + 4;
        for (int i = 0; i < 6; i++)
            if (dot[j][i]) row[i] = cover(row[i], mark, dot[j][i]);
    }
}

/* whether the picture module draws block `id`: only then does it also clean up outside the frame afterwards */
static int pictured(u32 id)
{
    u32 d[13];
    for (int k = 0; k < 13; k++) ((volatile u32 *)d)[k] = 0;
    if (BLOCK_DESC(PRESET_OBJ(), id, d) < 0) return 0;
    u32 pid = d[0] >> 8 | (u32)((u8 *)d)[4] << 24;
    if (pid >= *(volatile u16 *)(ICONS + 6)) return 0;
    return pid == *(volatile u16 *)(ICONS + 1912) || *(volatile u16 *)(ICONS + 144 + 2 * pid) != 0xffff;
}

static void tiles(u16 *fb)
{
    if (R32(ICONS) != ICONS_MAGIC || *(volatile u16 *)(ICONS + 4) > 36 || !DM_CFG || R8(DM_CFG + 2)) return;
    u32 spare;
    u32 selected = SEL_BLOCK(&spare);
    for (int i = 0; i < 32; i++) {
        u32 w = HOME_VIEW + 0x64 + 0x4c0 * (i >> 4) + 0x4c * (i & 15);
        if (!R8(w + 0x1d) || R32(w + 0x14) != 48 || R32(w + 0x18) != 48) continue;
        u32 image = R32(w);
        if (image >= 1024) continue;
        u16 colour = *(volatile u16 *)(ICONS_COLOUR + 2 * image);
        if (!colour) continue;                  /* not a block's frame (moves, splits, inputs, outputs) */
        int anchor = R8(w + 0x1c);
        int x = (int)R32(w + 0xc) - (anchor % 3) * 24, y = (int)R32(w + 0x10) - (anchor / 3) * 24;
        if (anchor > 8 || x < 3 || x > W - 51 || y < ROWS + 3 || y > 480 - 51) continue;
        int off = R8(ICONS_OFF + (image >> 3)) >> (image & 7) & 1;
        u32 id = 10 * (2 * (i >> 4) + ((i & 15) >> 3)) + (i & 7) + 1;
        int sel = id == selected && pictured(id);
        tile(fb, x, y, sel, colour, off ? TILE_GREY : colour);   /* selected too: the ring keeps the colour */
    }
}

static u16 blend(u16 b, u16 c, int v)
{
    int out = 0;
    for (int sh = 10; sh >= 0; sh -= 5) {
        int bg = b >> sh & 31, fg = c >> sh & 31;
        out |= (fg >= bg ? bg + ((fg - bg) * v + 7) / 15 : bg - ((bg - fg) * v + 7) / 15) << sh;
    }
    return (u16)out;
}

static const struct atlas *atlas(int k)
{
    const struct font *f = (const struct font *)FONT;
    return (const struct atlas *)(FONT + f->at[k]);
}

static const struct glyph *glyph(const struct atlas *a, u8 ch)
{
    return &a->g[(ch >= 32 && ch <= 126 ? ch : '?') - 32];
}

static int width(int k, const volatile char *s, int n)
{
    const struct atlas *a = atlas(k);
    int sum = 0;
    while (n-- > 0 && *s) sum += glyph(a, (u8)*s++)->adv;
    return sum;
}

static int nibble(const u32 *row, int i, int wide)
{
    return i < 0 || i >= wide ? 0 : (int)(row[i >> 3] >> 4 * (i & 7) & 15);
}

/* a word of glyph pixels onto the flat background at p: nothing is read from the slow SDRAM frame or stack */
static void put8(u16 *p, u32 bits, const u16 *lut)
{
    u32 v;
    if (!bits) return;
    __asm__ volatile("1: ands %1, %0, #15\n itt ne\n ldrhne %1, [%3, %1, lsl #1]\n strhne %1, [%2]\n"
                     " adds %2, #2\n lsrs %0, %0, #4\n bne 1b\n"
                     : "+r"(bits), "=&r"(v), "+r"(p)
                     : "r"(lut)
                     : "memory", "cc");
}

/* s (n characters at most, NUL ends it), capitals centred on row MID + dy, on the flat colour bg, letters scale / 256 as
 * wide, stopping before a glyph passes limit -> where it ended. The font is in SDRAM, where a read is slow: at full
 * width its rows come a word (8 pixels) at a time; the frame is only read where a glyph reaches into its left
 * neighbour's box (everywhere else it is still bg). */
static int text(u16 *fb, int k, int x, int dy, const volatile char *s, int n, u16 c, u16 bg, int limit, int scale)
{
    const struct font *f = (const struct font *)FONT;
    const struct atlas *a = atlas(k);
    int y = MID + dy - f->centre[k];
    u16 *lut = LUT;             /* in local SRAM, beside the code */
    for (int v = 1; v < 16; v++) lut[v] = blend(bg, c, v);
    int drawn = 0;              /* the columns left of this may already hold a glyph's pixels */
    for (int m = 0; m < n && s[m]; m++) {
        const struct glyph *g = glyph(a, (u8)s[m]);
        int adv = g->adv * scale >> 8, wide = g->w, top = y + g->top, rows = g->rows;
        int out = (wide * scale + 255) >> 8;
        if (x + adv > limit) break;
        const u32 *p = (const u32 *)(FONT + g->at);
        int words = (wide + 7) / 8;
        for (int j = 0; j < rows && top + j < HIGH; j++, p += words) {
            if (top + j < 0) continue;
            u16 *row = fb + (top + j) * W;
            if (scale == 256) {
                for (int q = 0; q < words; q++) {
                    u32 bits = p[q];
                    int i = x + 8 * q;
                    if (i >= drawn && i + 8 <= W) {
                        put8(row + i, bits, lut);
                        continue;
                    }
                    for (; bits; i++, bits >>= 4) {
                        int v = bits & 15;
                        if (v && i < W) row[i] = i < drawn && row[i] != bg ? blend(row[i], c, v) : lut[v];
                    }
                }
            } else {            /* narrower: each column between the two source columns under its centre */
                for (int d = 0; d < out; d++) {
                    int pos = (2 * d + 1) * 32768 / scale - 128, at = pos >> 8, frac = pos & 255;
                    int v = (nibble(p, at, wide) * (256 - frac) + nibble(p, at + 1, wide) * frac + 128) >> 8;
                    int i = x + d;
                    if (v && i < W) row[i] = i < drawn && row[i] != bg ? blend(row[i], c, v) : lut[v];
                }
            }
        }
        if (x + out > drawn) drawn = x + out;
        x += adv;
    }
    return x;
}

/* the scale that makes s fit into room pixels */
static int fit(int k, const volatile char *s, int n, int room)
{
    int w = width(k, s, n);
    return w > room ? room * 256 / w : 256;
}

static int number(char *out, int v)     /* v 0..999 in decimal -> its length */
{
    int n = v >= 100 ? 3 : v >= 10 ? 2 : 1;
    for (int i = n - 1; i >= 0; i--, v /= 10) out[i] = (char)('0' + v % 10);
    return n;
}

/* each path's blocks' declared costs in per cent of what blocks may use (75% of its DSP), as the meter module sums them */
static int dsp(int used[2])
{
    u32 m = R32(DSP_MODEL);
    if (!m) return 0;
    DSP_LOCK(0);
    for (int p = 0; p < 2; p++) {
        u32 sum = 0;
        for (int i = 16 * p; i < 16 * p + 16; i++) {
            u32 h = R32(m + i * 0x54 + 0x14);
            if (h > 0x4b) continue;
            u32 node = R32(R32(m + NODES) + h * 4 + 0x24);
            if (!node || R8(node + 5) != 1) continue;
            u32 cost = R32(node + 0x44);
            if ((int)cost >= 0) sum += (cost + 50) / 100;
        }
        if (sum > 749) sum = 749;
        used[p] = (int)((sum * 100 + 37) / 75);
    }
    DSP_UNLOCK(0);
    return 1;
}

__attribute__((used, noinline)) static void header(u16 *fb)
{
    u32 t0 = TICK();
    const struct font *f = (const struct font *)FONT;
    int used[2];
    u32 value[2] = { 0, 1 };
    int meters = !(GET_VALUE(ID_PATHS, value) >= 0 && value[1] == 0) && dsp(used);
    u32 snap = R8(SNAP_NOW);
    int shown = R8(I_SNAPNUM + 0x1d) && snap < 8;
    MARK(0) = TICK() - t0;
    cards(fb, shown, meters);
    MARK(1) = TICK() - t0;

    int x = text(fb, PRESET, 10, 0, (const char *)R32(W_NUMBER), 3, INK, CARD, W, 256) + 10;
    const volatile char *name = (const char *)R32(W_NAME);
    int room = PRESET_X + PRESET_W - 20 - x;            /* what is left of the card, less the edited dot */
    int end = text(fb, PRESET, x, 0, name, 20, INK, CARD, x + room, fit(PRESET, name, 20, room));
    if (R8(I_EDITED + 0x1d)) rrect(fb, end + 5, MID - 5, 10, 10, DOT, 5);
    MARK(2) = TICK() - t0;

    if (shown) {
        const volatile char *called = (const char *)(SNAP_NAMES + snap * SNAP_STRIDE);
        char digit[2] = { (char)('1' + snap), 0 };
        rrect(fb, SNAP_X + 7, 11, 38, 38, DOT, 6);
        text(fb, DIGIT, SNAP_X + 7 + f->digit[snap], 0, digit, 1, BADGE_INK, DOT, SNAP_X + 45, 256);
        text(fb, SNAPSHOT, SNAP_X + 51, 0, called, 10, INK, CARD, SNAP_X + 208, fit(SNAPSHOT, called, 10, 157));
    }
    MARK(3) = TICK() - t0;

    if (!meters) return;
    text(fb, LABEL, DSP_X + 7, 0, "DSP", 3, DOT, CARD, W, 256);
    rrect(fb, DSP_X + 42, 11, 2, 38, EDGE, 0);
    for (int p = 0; p < 2; p++) {
        int u = used[p], dy = p ? 13 : -12;
        char label[3] = { 'P', (char)('1' + p), 0 };
        text(fb, SMALL, DSP_X + 49, dy, label, 2, DIM, CARD, W, 256);
        rrect(fb, DSP_X + 70, MID + dy - 5, 36, 10, TRACK, 4);
        if (u) {
            u16 c = u <= 60 ? GREEN : u <= 90 ? YELLOW : RED;
            int fill = 36 * (u < 100 ? u : 100) / 100;
            rrect(fb, DSP_X + 70, MID + dy - 5, fill > 8 ? fill : 8, 10, c, 4);
        }
        char pct[6];
        int n = number(pct, u > 999 ? 999 : u);
        pct[n] = '%';
        pct[n + 1] = 0;
        text(fb, SMALL, 796 - width(SMALL, pct, 5), dy, pct, 5, INK, CARD, W, 256);
    }
}

#define IO_FIRST (HOME_VIEW + 0x9e4)    /* eight picture widgets, 0x4c apart: inputs 1A 1B 2A 2B, then outputs */
#define IO_ARROW (HOME_VIEW + 0x1908)   /* path 2's hook arrows (rows A, B), 0x24 apart */
#define IO_PICTURES ((const volatile u32 *)0x280d794cu)     /* the stock's: 17 inputs and 13 outputs, 6 pictures each */
#define IN_TYPE ((int (*)(u32, u32, u8 *))0x28139a25)       /* a block id's input type, 0..16 */
#define OUT_TYPE ((int (*)(u32, u32, u8 *))0x28139bb1)      /* ... output type, 0..12 */
#define FROM_1 30                       /* the entry after the 30 types */

/* [k + 8 buffer]: the centre row of tile k in that buffer, 0 none */
static u16 io_row[16] __attribute__((section(".data"), aligned(4))) = { 0 };

/* a widget's repaint area made black, below the title bar */
static void blank(u16 *fb, u32 w)
{
    const volatile int *a = (const volatile int *)(R32(w + 0x20) + 16);     /* w, h, x, y */
    if (!R32(w + 0x20)) return;
    int wide = a[0], high = a[1], x = a[2], y = a[3];
    if (y < ROWS) { high -= ROWS - y; y = ROWS; }
    if (x >= 0 && wide > 0 && wide <= 64 && x + wide <= W && high > 0 && y + high <= HIGH)
        rrect(fb, x, y, wide, high, 0, 0);
}

/* s centred on (cx, cy), narrower if wider than a tile's inside */
static void label(u16 *fb, int k, int cx, int cy, const volatile char *s, u16 c)
{
    int scale = fit(k, s, 9, 44);
    text(fb, k, cx - (width(k, s, 9) * scale >> 9), cy - MID, s, 9, c, CARD, cx + 24, scale);
}

static void io_tiles(u16 *fb, int buffer)
{
    if (R32(ICONS) != ICONS_MAGIC || R32(FONT) != MAGIC || !DM_CFG || R8(DM_CFG + 2)) return;
    const struct font *f = (const struct font *)FONT;
    for (int n = 0; n < 16; n++) {      /* first every erasing, then the tiles: none cuts another */
        int k = n & 7;
        u32 w = IO_FIRST + 0x4c * k, image = R32(w), arrow = IO_ARROW + 0x24 * (k & 1);
        u16 *was = &io_row[k + 8 * buffer];
        int out = k >> 2, path = k >> 1 & 1, at = 0;
        int cx = out ? 772 : 28, cy = (int)R32(w + 0x10);
        while (at < 180 && IO_PICTURES[at] != image) at++;
        int shown = R8(w + 0x1d) && at < 180 && cy >= ROWS + 24 && cy <= HIGH - 24;
        int fed = !out && path && R8(arrow + 0x1d);     /* path 2's input under a hook arrow */
        if (n < 8) {
            if (*was && (!shown || *was != cy)) {       /* gone, or moved with its path: the old tile wiped */
                rrect(fb, cx - 24, *was - 24, 48, 48, 0, 0);
                *was = 0;
            }
            if (shown) blank(fb, w);
            if (shown && fed) blank(fb, arrow);
            continue;
        }
        if (!shown) continue;
        int g = at / 6, selected = image - IO_PICTURES[6 * g] >= 3;
        if (g < 29 && IO_PICTURES[6 * g] == IO_PICTURES[6 * g + 6]) {      /* a shared picture: ask the type */
            u8 type = 0xff;
            int ok = (out ? OUT_TYPE : IN_TYPE)(PRESET_OBJ(), 20 * path + 10 * (k & 1) + (out ? 9 : 0), &type);
            int want = type + (out ? 17 : 0);
            if (ok >= 0 && type < (out ? 13 : 17) && IO_PICTURES[6 * want] == IO_PICTURES[6 * g]) g = want;
        }
        if (fed && !g) g = FROM_1;
        const volatile char *e = (const volatile char *)(FONT + f->at[8] + 10 * g);
        int x = cx - 24, y = cy - 24, edge = selected ? 3 : 1;
        rrect(fb, x, y, 48, 48, selected ? INK : EDGE, 9);
        rrect(fb, x + edge, y + edge, 48 - 2 * edge, 48 - 2 * edge, CARD, 9 - edge);
        char drawing[2] = { e[0], 0 };
        label(fb, IO_TAG, cx, cy - 15, out ? "OUT" : "IN", DIM);
        label(fb, IO_ICON, cx, cy - 2, drawing, INK);
        label(fb, IO_NAME, cx, cy + 13, e + 1, INK);
        *was = (u16)cy;
    }
}

#define KEEP ((volatile u16 *)0x29f8f000u)     /* working memory above the font (look_header.py keeps it clear) */

/* a block lifted to be moved (a 52 x 68 picture) reaches into the title bar: those rows copied away before the header is
 * drawn (back 0), and back over it after */
static void lifted(u16 *fb, int back)
{
    for (int i = 0; i < 32; i++) {
        u32 w = HOME_VIEW + 0x64 + 0x4c0 * (i >> 4) + 0x4c * (i & 15);
        if (!R8(w + 0x1d) || R32(w + 0x14) != 52 || R32(w + 0x18) != 68) continue;
        int x = (int)R32(w + 0xc) - 26, y = (int)R32(w + 0x10) - 34;
        if (x < 0 || x > W - 52 || y < ROWS - 16 || y >= ROWS) continue;
        volatile u16 *keep = KEEP;
        for (int j = y; j < ROWS; j++)
            for (u16 *p = fb + j * W + x, *end = p + 52; p < end; p++, keep++)
                if (back) *p = *keep;
                else *keep = *p;
        return;
    }
}

static int wanted(u32 view)
{
    return view == HOME_VIEW && *(volatile u32 *)FONT == MAGIC && R8(W_NUMBER + 0x2a) == 1 && R8(W_NAME + 0x2a) == 1 &&
           !R8(W_BYPASS + 0x2a) && !R8(W_CONTROL + 0x2a) && R32(W_NUMBER) && R32(W_NAME);
}

__attribute__((used)) int lh_paint(u32 frame, u32 view)
{
    u16 *fb = (u16 *)frame;
    u32 bit = frame == FB0 ? 1 : 2;
    if ((DRAWN & bit) && !wanted(view)) {   /* leaving: wipe ours first, the stock paint then redraws its title */
        rrect(fb, 0, 0, W, ROWS, 0, 0);
        WLOCK();
        for (u32 w = W_NUMBER; w <= W_CONTROL; w += 0x30) DIRTY(R32(w + 0x2c));
        DIRTY(R32(I_EDITED + 0x20));
        DIRTY(R32(I_SNAPCAM + 0x20));
        DIRTY(R32(I_SNAPNUM + 0x20));
        WUNLOCK();
        DRAWN &= ~bit;
    }
    int result = ((int (*)(u32, u32))OLD_PAINT)(frame, view);
    if (wanted(view)) {
        u32 start = TICK();
        lifted(fb, 0);
        header(fb);
        lifted(fb, 1);
        u32 took = TICK() - start;
        LAST_TICKS = took;
        if (took > MAX_TICKS) MAX_TICKS = took;
        DRAWN |= bit;
    }
    if (view == HOME_VIEW && TILES_ON) {
        u32 start = TICK();
        tiles(fb);
        io_tiles(fb, frame != FB0);
        TILE_TICKS = TICK() - start;
    }
    return result;
}
