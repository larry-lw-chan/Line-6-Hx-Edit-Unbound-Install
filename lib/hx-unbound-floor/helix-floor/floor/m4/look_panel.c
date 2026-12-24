/* look_panel.c - Look A, stage 4: knob dials, a taller knob panel and closer signal chain rows (prototype, not yet run
 * on a Floor).
 *
 * Positions: each of five stock widget setters is to start with `ldr.w pc, [pc]; .word <our branch>` over its first 8
 * bytes. A hook changes the y (or, for a line's size, the height) it was given, runs the displaced instructions and goes
 * on in the stock setter. Which widget it is decides the change:
 *   - the six knob sliders at y 425 go to SLIDER_Y, inside their dial's box (the dial covers them);
 *   - the six value texts at y 398 go to VALUE_Y, under the dials; the names stay at 457;
 *   - the title row (category and model texts, their pictures) moves up by TITLE_LIFT, clear of the dials;
 *   - every other panel widget at y 340..440 moves up by LIFT;
 *   - home view widgets at y 62..339 (blocks, path lines, joins) are mapped onto closer rows: 90 -> 88, 306 -> 286.
 * Not covered: a stock routine that reads a moved widget's position back and sets another from it moves that one twice.
 *
 * Other screens (preset list, model list, Global Settings...) use the same panel widgets and reach down to row 345, so
 * the panel is lifted only while the home view is shown. The hooks keep each panel widget's stock y; the home view's
 * show / hide handler (its layer node's pointer, changed at install to lp_handler) flips LIFTED and sets them all again.
 *
 * Colours: every stock line, box and clear is one rectangle routine (r3 width; on the stack height, 24-bit colour,
 * anchor). Its greys become HX Edit Unbound's: separators dark, path lines soft, slider tracks dark with a purple fill
 * and thumb, the white page marker purple. Black and category colours stay.
 *
 * The paths' rounded corners are small stock pictures: their greys are brought to the lines' colour as they are drawn.
 * In move mode the lifted block's 68-row picture reaches, on the closer rows, over the line below it: before a frame is
 * shown, that line is drawn on where it shows on both sides of the picture. The installed block picture module wipes the
 * outline's straight sides as a block is first lifted: they are drawn again from the corner above; and the picture's black
 * corners over the title bar take the colour beside them.
 *
 * Buttons: the six menu buttons over the knobs are 128 x 85 pictures (grey, label and icon in them). After the stock
 * has drawn one, its greys become a dark rounded card with a border; white stays, the greys between follow.
 *
 * Preset list: a header bar, the setlists in a narrow rail and the eight presets as cards read across in rows of two,
 * number over name (lp_window keeps the first shown even). The stock places those widgets once: lp_pl, in the list's show / hide handler pointer, sets them again as
 * the list shows, and moves the knob panel's title (setlist and current preset) into the header while it is shown
 * (PL_ON). The folder icons and the setlist arrow are drawn as hidden. The selected preset's card (its name widget in
 * the bold style) is purple, the selected setlist gets a pill. lp_presets stands in the list's layer node for its
 * paint, runs it, then colours what is still black or an old card colour; the rectangle hook gives the stock's clears
 * inside a card the card's colour, so text drawn later sits on it.
 *
 * Global Settings: a dark title bar with the mark, the title and the version smaller; six wide cards, each category's
 * picture in a dark box at the left and its name beside it, the chosen one (its name widget white) purple; "Page n of m"
 * (from the knob panel's page marker) beside the knobs' title. lp_gs places the widgets as the view shows and puts them
 * back as it hides; lp_settings stands in the view's layer node for its paint.
 *
 * With the joystick left of the models the stock takes them away: the grid then shows the category's first eight from
 * the model table, and the bar its types. In both, and with the joystick on the types, only what the DSP has no room for
 * is grey.
 *
 * What the stock writes grey (no room on the DSP) is grey in the grid, its picture faded in both layouts.
 *
 * The joystick on the model grid and the preset list goes to the neighbour on screen (lp_keys, lp_pkeys, in those views'
 * key routine pointers, taken over with a frame shown while the list is up).
 *
 * Model list: its knobs are dials too (lp_ml, in that view's show / hide handler pointer, ML_ON), under the top line
 * moved up to the list's end; the panel's title is left out there.
 *
 * Model list: the chosen category (its name widget in the bold style) gets a pill in its colour, the chosen type a plain
 * pill, every model a card, the chosen one in the category's colour (lp_models, in that view's layer node). The knob
 * panel's title, moved back to its stock place as the list opens, clears from its old place down over the lowest rows
 * after they are drawn: the rectangle hook starts that clear under them. A model's picture (the block picture, found by
 * the row's name in the stock's model table) is at the left of its card, its name moved right of it. With the Grid setting on the
 * list is a grid instead: a title bar with the types, the categories in a rail, eight cards with each picture at twice its
 * size over the name (the stock's own name texts are moved under the cards and painted over).
 *
 * Global Settings also gets the lifted panel with purple dials (lp_gs in its layer node's show / hide handler pointer,
 * GS_ON). Bypass and Controller Assign (the home view with their title shown) get the same purple dials.
 *
 * Command Center, Global EQ, Rename and the two Assign screens get Global Settings' title bar, their titles placed and
 * sized like its (once, while a title is as the stock builds it); the Command Center a card behind each picture.
 *
 * Global EQ: a curve estimated from its values in the place of the rack picture.
 *
 * Tuner: its bars become rounded segments (greys bluish; lit colours stay) and the note sits on a card.
 *
 * On the home screen the selected block's picture (the installed build's block pictures, as on its tile) is drawn over
 * the title's category icon. A NAM block, or one without a picture, keeps the icon.
 *
 * Dials: lp_present runs before the stock frame present and draws a dial for each shown slider (its value and bright
 * colour), only on the home screen. A frame holding a dial whose slider is gone has
 * its leftover pixels wiped black.
 *
 * Two parts: this one in spare local SRAM, and the functions marked FAR in SDRAM (look_panel.py), which runs code about
 * seven times slower and holds what runs only on menu screens and screen changes. Calls between the two go through the
 * linker's long branches.
 *
 * Linked at VA: +0 .. +16 the five hooks' branches, +20 the present's, +24 the old present (set at install), +28 bits:
 * which dials each frame buffer holds, +32 / +36 the last and longest drawing time (10 us a tick), +40 the handler's
 * branch, +44 the old handler (set at install), +48 LIFTED: 1 while the home view is shown, +52 the rectangle's, +56 the picture's, +60 the preset list paint's, +64 the old one (set at install), +68 / +72 the same for Global Settings, +76 / +80 for the model
 * list, +84 / +88 for Global Settings' show / hide handler, +92 GS_ON: 1 while it is shown, +96 / +100 the preset
 * list's show / hide handler and the old one, +104 PL_ON: 1 while it is shown. */
#include "look_dial.h"

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

#define FAR __attribute__((section(".far"), noinline))     /* in slow memory: menu screens and screen changes only */
#define NEAR __attribute__((noinline))  /* a pixel loop FAR code calls: kept in the fast memory */
#define R8(a) (*(volatile u8 *)(a))
#define R32(a) (*(volatile u32 *)(a))

#define HOME_VIEW 0x2818c21cu
#define HOME_SIZE 0x16c0u               /* the title widgets start here */
#define ARROW (HOME_VIEW + 0x1908u)     /* path 2's input hook arrow: a picture 48 above its row */
#define SCREEN0 0x281737d8u             /* bit 0: the home screen is the active one */
#define STATE60 0x281852b4u             /* 1 in the Action menu / move mode */
#define PANEL_LO 0x281b8900u
#define PANEL_HI 0x281b97c0u
#define TITLE_PICTURES 0x281b899cu      /* four image widgets, 0x24 apart */
#define TITLE_TEXTS 0x281b8accu         /* three text widgets, 0x30 apart */
#define VALUES 0x281b8ff0u              /* six text widgets, 0x30 apart */
#define SLIDERS 0x281b9200u             /* six slider widgets, 0x5c apart: +4 y, +0x1c colour, +0x30 value, +0x3d shown */
#define FB0 0x285a3f50u
#define FB_SIZE 0xbb800u
#define TICK ((u32 (*)(void))0x28156c79)

#define DRAWN R32(VA + 28)
#define LAST_TICKS R32(VA + 32)
#define MAX_TICKS R32(VA + 36)
#define LIFTED R32(VA + 48)
#define GS_ON R32(VA + 92)
#define PL_ON R32(VA + 104)
#define ML_ON R32(VA + 124)             /* 1 while the model list is shown: its knobs are dials, under a line at ML_TOP */
#define ML_TOP 336
#define GRID_ID 118                     /* a spare Global Setting, a number 0..1 (default 1), shown on Preferences by the
                                         * loader as "Model List / View": Grid (1, the default) or List (0). The settings' store: 40
                                         * bytes an id, +0xc its value */
#define GRID (R32(0x284e80acu + 40 * GRID_ID + 0xc) != 0)       /* the model list as a grid of pictures */
#define PL_TITLE_LIFT 354               /* the title row from y 359 into the preset list's header */
#define SETTINGS_NODE 0x281753b8u       /* Global Settings' layer node: +0 bit 0 shown */
#define C5(r, g, b) ((r) << 10 | (g) << 5 | (b))
#define GS_VIEW 0x2818884cu             /* Global Settings' widgets, to the model list's view */
#define GS_SIZE 0x66cu

#define LIFT 24
#define TOP_LIFT 50                     /* the panel's top line (stock y 350) and the gain meter beside the title */
#define TOP_BELOW 380
#define TITLE_LIFT 56
#define TITLE_STOCK 359
#define TOP_RECTS 0x281b8914u           /* the panel's top line and its page marker, two rect widgets 0x1c apart */
#define TOP_STOCK 350
#define VALUE_Y 411                     /* menus use the same widgets with two-line names from 434: end above them */
#define SLIDER_Y 369                    /* the stock slider clears 40 rows from here: all above the values */
#define DIAL_Y 345
#define DIAL_ROWS 65                    /* a dial's lit rows (it is open at the bottom): the value starts right under */
#define DIAL_X(i) (64 + 134 * (i) - DIAL / 2)           /* even: rows are stored a word at a time */
#define STRIP 26                        /* the track is 119 wide: this much shows each side */
#define TRACK_FIRST (-3)                /* the rows, from SLIDER_Y, the stock slider paints or clears: the track (0..3), */
#define TRACK_LAST 7                    /* two black rows each side of it and the controller marks */

__attribute__((naked, section(".text.entry"))) void entry(void)
{
    __asm__("b.w hook_text\n b.w hook_image\n b.w hook_rect\n b.w hook_size\n b.w hook_slider\n b.w lp_present\n"
            " .word 0\n .word 0\n .word 0\n .word 0\n b.w lp_handler\n .word 0\n .word 1\n b.w hook_fill\n b.w lp_picture\n b.w lp_presets\n .word 0\n b.w lp_settings\n .word 0\n b.w lp_models\n .word 0\n b.w lp_gs\n .word 0\n .word 0\n"
            " b.w lp_pl\n .word 0\n .word 0\n b.w lp_text\n .word 0\n b.w lp_ml\n .word 0\n .word 0\n b.w lp_keys\n .word 0\n b.w lp_pkeys\n .word 0\n"
            " b.w lp_home\n .word 0\n .word 0\n b.w lp_post\n .word 0\n b.w lp_hkeys\n .word 0\n b.w lp_window\n b.w lp_ekeys\n .word kb_row\n");
}

/* the home view's rows 90, 162, 234, 306 (72 apart) -> 88, 149, 211, 272. The first stays at 88 or lower: the header
 * module draws a block's tile only from row 64 */
static int row(int y) { return 88 + ((y - 90) * 23 + (y >= 90 ? 13 : -13)) / 27; }
static int unrow(int y) { return 90 + ((y - 88) * 27 + (y >= 88 ? 11 : -11)) / 23; }
static int in_home(u32 w) { return w - HOME_VIEW < HOME_SIZE; }

enum { TEXT, SLIDER, IMAGE, RECT };            /* a panel widget's kind: its setter, where it keeps x and its surface */
static const u32 SETTER[4] = { 0x2808e009, 0x2808db29, 0x2808e679, 0x2808eab5 };
static const u8 X_AT[4] = { 8, 0, 0xc, 4 }, SURFACE_AT[4] = { 0x2c, 0x58, 0x20, 0x18 };

#define KNOWN 64
/* a panel widget a word: bits 0..15 its offset from PANEL_LO, 16..29 its stock y, 30..31 its kind; 0 none */
static u32 known[KNOWN] __attribute__((section(".data"))) = { 0 };

/* keep (or, kind < 0, drop) panel widget w's stock y */
static void note(u32 w, int y, int kind)
{
    u32 at = w - PANEL_LO;
    int free = -1;
    for (int k = 0; k < KNOWN; k++) {
        if (known[k] && (known[k] & 0xffff) == at) {
            free = k;
            break;
        }
        if (!known[k] && free < 0)
            free = k;
    }
    if (free < 0)
        return;
    if (kind >= 0)
        known[free] = at | (u32)y << 16 | (u32)kind << 30;
    else if (known[free])
        known[free] = 0;
}

__attribute__((used)) static int move_y(u32 w, int y, int kind)
{
    if (w == ARROW)
        return row(y + 48) - 48;
    if (in_home(w))
        return y >= 62 && y < 340 ? row(y) : y;
    if (w - PANEL_LO >= PANEL_HI - PANEL_LO)
        return y;
    int title = w - TITLE_PICTURES < 4 * 0x24 || w - TITLE_TEXTS < 3 * 0x30;
    if (title && y == TITLE_STOCK - TITLE_LIFT) /* the stock copied a lifted title row's y */
        y = TITLE_STOCK;
    if (title && y >= 0 && y < 100)             /* or a header title row's */
        y += PL_TITLE_LIFT;
    if (kind == RECT && w - TOP_RECTS < 2 * 0x1c && (y == TOP_STOCK - TOP_LIFT || y == ML_TOP))  /* likewise the */
        y = TOP_STOCK;                                                                           /* top line's */
    if (y < 340 || y > 440) {
        note(w, 0, -1);
        return y;
    }
    note(w, y, kind);
    if (ML_ON) {                /* the model list: the knobs lifted for their dials, the top line over them */
        if (kind == SLIDER && w - SLIDERS < 6 * 0x5c && y == 425)
            return SLIDER_Y;
        if (w - VALUES < 6 * 0x30 && y == 398)
            return VALUE_Y;
        return kind == RECT && w - TOP_RECTS < 2 * 0x1c && y == TOP_STOCK ? ML_TOP : y;
    }
    if (title && PL_ON)
        return y - PL_TITLE_LIFT;
    if (!LIFTED)
        return y;
    if (kind == SLIDER && w - SLIDERS < 6 * 0x5c && y == 425)
        return SLIDER_Y;
    if (w - VALUES < 6 * 0x30 && y == 398)
        return VALUE_Y;
    if (title)
        return y - TITLE_LIFT;
    return y - (y < TOP_BELOW ? TOP_LIFT : LIFT);
}

/* a line's height on the closer rows; thin (horizontal) lines keep theirs. w: the rect widget (+8 its moved y) */
__attribute__((used)) static int move_h(u32 w, int h)
{
    if (!in_home(w) || h <= 6)
        return h;
    int top = (int)R32(w + 8);
    if (top < 60 || top >= 340)
        return h;
    return row(unrow(top) + h) - top;
}

/* r0 widget, r1 x, r2 y: change r2, then the setter's own first instructions and on past our 8 bytes */
#define HOOK(name, kind, sub, add, back)                                                                            \
    __attribute__((naked, used)) void name(void)                                                                      \
    {                                                                                                                 \
        __asm__("push {r0, r1, r3, lr}\n mov r1, r2\n movs r2, #" #kind "\n bl move_y\n mov r2, r0\n"               \
                " pop.w {r0, r1, r3, lr}\n push {r4, r5, lr}\n mov r4, r0\n sub sp, #" #sub "\n " add "\n"            \
                " ldr.w pc, 1f\n .p2align 2\n 1: .word " #back "\n");                                                 \
    }

HOOK(hook_text, 0, 0x1c, "add r5, sp, #0x10", 0x2808e011)
HOOK(hook_image, 2, 0x1c, "add r5, sp, #0x10", 0x2808e681)
HOOK(hook_rect, 3, 0x1c, "add r5, sp, #0x10", 0x2808eabd)
HOOK(hook_slider, 1, 0xc, "mov r5, sp", 0x2808db31)

__attribute__((naked, used)) void hook_size(void)   /* r1 width, r2 height */
{
    __asm__("push {r0, r1, r3, lr}\n mov r1, r2\n bl move_h\n mov r2, r0\n pop.w {r0, r1, r3, lr}\n"
            " push {r4, r5, lr}\n mov r4, r0\n sub sp, #0x1c\n add r5, sp, #0x10\n ldr.w pc, 1f\n .p2align 2\n"
            " 1: .word 0x2808eb2d\n");
}

/* a widget set through its stock setter (the hooks may move it on). Its surface keeps the area it repaints (twice: w, h,
 * x, y), which the setter grows over the old place and the new, and the next paint would wipe all of it: set it to the
 * area it had, moved as far as the widget */
FAR static void set(u32 w, int kind, u32 x, int y)
{
    u32 s = R32(w + SURFACE_AT[kind]), at = w + X_AT[kind], area[4];
    if (s && !(w < s && s <= w + 0x400))        /* not such a widget: a setter would write to a wild address */
        return;
    for (int i = 0; i < 4; i++)
        area[i] = s ? R32(s + 16 + 4 * i) : 0;
    u32 ox = R32(at), oy = R32(at + 4);
    ((void (*)(u32, u32, int))SETTER[kind])(w, x, y);
    area[2] += R32(at) - ox;
    area[3] += R32(at + 4) - oy;
    if (s && area[0] <= 800 && area[1] <= 480 && area[2] < 800 && area[3] < 480)
        for (int i = 0; i < 4; i++)
            R32(s + 4 * i) = R32(s + 16 + 4 * i) = area[i];
}

/* every panel widget set again from its stock y, so the hooks place it for LIFTED and PL_ON now */
FAR static void replace(void)
{
    ((void (*)(void))0x2808ee39)();             /* the UI's lock for the whole move (recursive: the setters take it too): */
    for (int k = 0; k < KNOWN; k++) {           /* no paint comes between a setter and its area being set right */
        u32 e = known[k], w = PANEL_LO + (e & 0xffff), kind = e >> 30;
        if (e)
            set(w, (int)kind, R32(w + X_AT[kind]), (int)(e >> 16 & 0x3fff));
    }
    ((void (*)(void))0x2808ee45)();
}

/* in place of the home view's handler (event 0: being shown or hidden), which it calls. The panel goes back to stock
 * before a hide, so that its old places are cleared before the next screen paints (not over the model list), and is
 * lifted after a show */
FAR __attribute__((used)) static u32 lp_handler(u32 event, u32 shown, u32 view)
{
    if (!event && !shown && LIFTED && !GS_ON) {
        LIFTED = 0;
        replace();
    }
    u32 result = ((u32 (*)(u32, u32, u32))R32(VA + 44))(event, shown, view);
    u32 on = R32(HOME_VIEW) == 1 || GS_ON;
    if (!event && on != LIFTED) {
        LIFTED = on;
        replace();
    }
    return result;
}

#define GS_TITLE 0x281888f0u            /* its title and version texts: +0x14 height, +0x18 font style */
#define GS_VERSION 0x28188870u
#define GS_LABELS 0x28188b10u           /* the six category names, 0x30 apart, and their pictures, 0x24 apart */
#define GS_PICTURES 0x28188948u
#define TAB_X(i) (16 + 260 * ((i) % 3))
#define TAB_Y(i) (68 + 116 * ((i) / 3))
#define TAB_W 248
#define TAB_H 104

static void set_font(u32 w, u32 height, u32 style, int x, int y)
{
    R32(w + 0x14) = height;
    R32(w + 0x18) = style;
    set(w, TEXT, (u32)x, y);
}

/* the settings view's widgets as design A places them (ours 1), or back where the stock has them */
FAR static void place_gs(int ours)
{
    ((void (*)(void))0x2808ee39)();
    for (int i = 0; i < 6; i++) {
        int x = 199 + 201 * (i % 3), y = i < 3 ? 124 : 249;
        set(GS_PICTURES + 0x24 * i, IMAGE, (u32)(ours ? TAB_X(i) + 46 : x), ours ? TAB_Y(i) + 52 : y);
        set(GS_LABELS + 0x30 * i, TEXT, (u32)(ours ? TAB_X(i) + 166 : x), ours ? TAB_Y(i) + 40 : y + 34);
    }
    set_font(GS_TITLE, ours ? 30 : 50, ours ? 1 : 4, ours ? 44 : 4, ours ? 12 : 4);
    set_font(GS_VERSION, ours ? 23 : 30, ours ? 0 : 3, ours ? 788 : 780, ours ? 16 : 20);
    ((void (*)(void))0x2808ee45)();
}

/* in place of Global Settings' show / hide handler, which it calls: its widgets placed, the panel lifted there too */
FAR __attribute__((used)) static u32 lp_gs(u32 event, u32 shown, u32 view)
{
    if (!event && shown)
        place_gs(1);
    u32 result = ((u32 (*)(u32, u32, u32))R32(VA + 88))(event, shown, view);
    if (!event && !shown)
        place_gs(0);
    if (!event) {
        GS_ON = shown != 0;
        u32 on = GS_ON || R32(HOME_VIEW) == 1;
        if (on != LIFTED) {
            LIFTED = on;
            replace();
        }
    }
    return result;
}

/* in place of the model list's show / hide handler, which it calls: the panel's knobs lifted while it is shown */
FAR __attribute__((used)) static u32 lp_ml(u32 event, u32 shown, u32 view)
{
    if (!event && !shown && ML_ON) {
        ML_ON = 0;
        replace();
    }
    u32 result = ((u32 (*)(u32, u32, u32))R32(VA + 120))(event, shown, view);
    if (!event && shown) {
        ML_ON = 1;
        replace();
    }
    return result;
}

/* The joystick. The stock's lists get {class, key, 0, 0, value 1: pressed} in a key routine the view keeps; ours stands in
 * its place and sends the stock the keys it knows, with the choice moved first where one step is not enough. Keys 8 up,
 * 9 down, 10 left, 11 right; turning the joystick is another routine, one step at a time, left as it is. */
enum { UP = 8, DOWN, LEFT, RIGHT };
#define HOME_KEYS_SLOT 0x2818c248u      /* the home view's key routine */
#define HOME_KEYS_STOCK 0x280d5215u
#define SPLITS 3                        /* the model list's columns for the pickers of a split, an input and an output */
#define INPUTS 4
#define OUTPUTS 5
#define KEYS_SLOT 0x28188edcu           /* the model list view's key routine: set once the list has shown */
#define KEYS_STOCK 0x280cb231u
#define KEYS_VIEW 0x28188eb8u           /* that view: +0x43 the column the joystick is in */
#define PKEYS_SLOT 0x2818adacu          /* the preset list view's likewise */
#define PKEYS_STOCK 0x280d0f8du
static int chosen(int side, int i);

#define SEL_BLOCK ((u32 (*)(u32 *))0x281043e9)

#define MODEL_COUNT ((int (*)(int, int))0x2814781d)    /* models in a category's type */
#define FAVORITE_COUNT (((int (*)(u32))0x280b20f1)(((u32 (*)(void))0x280b2dd9)()))

FAR static void send(u32 old, u32 event, u32 view, int key, int times)
{
    volatile u32 copy[2];
    copy[0] = R32(event);
    copy[1] = R32(event + 4);
    ((volatile u8 *)copy)[1] = (u8)key;
    while (times--)
        ((void (*)(u32, u32))old)((u32)copy, view);
}

/* one stock step from `from`, with `top` the first model shown: if the stock finds nothing it can offer that way it
 * moves nothing, and the choice and the view are put back as they were */
FAR static void move(u32 old, u32 event, u32 view, int key, u32 at, int from, int top)
{
    u32 chosen = R32(at);
    int shown = R8(view + 0x49);
    R32(at) = (u32)from;
    R8(view + 0x49) = (u8)top;
    send(old, event, view, key, 1);
    if (R32(at) == (u32)from) {
        R32(at) = chosen;
        R8(view + 0x49) = (u8)shown;
    }
}

/* The model list as a grid, two lines of four in reading order. view +0x43: the column the stock has focused (0
 * categories, 1 types, 2 models, 6 favorites), +0x49 the first model shown, +0x54 the chosen one (a word a DSP; the
 * favorites' is the first), +0x4f / +0x51 the category and type (a byte a DSP). The categories stay a column (right: into
 * the models). The types lie in the bar: left and right choose, down goes to the models. In the models the four keys go
 * to the neighbouring card; left of the first column are the categories, over the first line of the list the types.
 * The favorites move the same way, with no types over them */
static u32 slid __attribute__((section(".data"))) = 0;    /* the strips' row changed with no stock page to turn */

FAR __attribute__((used)) static void lp_keys(u32 event, u32 view)
{
    u32 old = KEYS_STOCK;
    int key = R8(event + 1), col = R8(view + 0x43);
    if (slid) {
        slid = 0;
        ((void (*)(int, int))0x2808a061)(1, 0);
        return;
    }
    if ((key == 6 || key == 7) && R32(event + 4) == 2 && col >= SPLITS && col <= OUTPUTS) {
        send(old, event, view, key, 1);         /* the panel's page keys: a paint can run between its widgets' change */
        ((void (*)(int, int))0x2808a061)(1, 0); /* and the page's, leaving the old row's layout: ask for one after */
        return;
    }
    if (!GRID || R32(event + 4) != 1 || key < UP || key > RIGHT || (col > 2 && col != 6)) {
        send(old, event, view, key, 1);
        return;
    }
    u32 which = 0;
    SEL_BLOCK(&which);
    int dsp = which & 0xff, cat = R8(view + 0x4f + dsp), type = R8(view + 0x51 + dsp);
    if (col == 0) {                                     /* right goes past the types, which are not beside it here */
        send(old, event, view, key, key == RIGHT && cat > 1 ? 2 : 1);
    } else if (col == 1) {
        if (key == DOWN) {
            send(old, event, view, RIGHT, 1);
        } else if (key == LEFT) {
            send(old, event, view, type ? UP : LEFT, 1);
            if (type && R8(view + 0x51 + dsp) == type)  /* none offered before this type: to the categories */
                send(old, event, view, LEFT, 1);
        } else if (key == RIGHT) {
            send(old, event, view, DOWN, 1);
        }
    } else {
        u32 at = view + 0x54 + (col == 2 ? 4 * dsp : 0);
        int chosen = (int)R32(at), top = R8(view + 0x49), place = chosen - top, out = col == 2 ? 2 : 1;
        if (key == LEFT) {
            if (place & 3) {
                send(old, event, view, UP, 1);
                if ((int)R32(at) == chosen)             /* nothing offered before it: out to the categories */
                    send(old, event, view, LEFT, out);
            } else {
                send(old, event, view, LEFT, out);
            }
        } else if (key == RIGHT) {
            if ((place & 3) != 3)
                send(old, event, view, DOWN, 1);
        } else if (key == UP) {
            if (chosen < 4) {
                if (col == 2)                           /* the favorites have no types over them */
                    send(old, event, view, LEFT, 1);
                return;
            }
            move(old, event, view, UP, at, chosen - 3, place < 4 ? (top >= 4 ? top - 4 : 0) : top);
            if ((int)R32(at) == chosen && col == 2)     /* nothing offered above: the types */
                send(old, event, view, LEFT, 1);
        } else {
            int last = (col == 2 ? MODEL_COUNT(cat, type) : FAVORITE_COUNT) - 1;
            int to = chosen + 4 > last ? last : chosen + 4;
            if (to <= chosen || (to - top) >> 2 <= place >> 2)
                return;                                 /* no line below */
            move(old, event, view, DOWN, at, to - 1, place >= 4 ? top + 4 : top);
        }
    }
}

/* The preset list reads in rows of two (1 2 / 3 4 / ...): up and down go a row, two presets; left and right go
 * across, one; left of the first column the stock goes to the setlists. view +0x6c: 0 setlists, 1 presets; +0x59 the
 * chosen preset, 0..127. The stock's own key then moves the last step */
FAR __attribute__((used)) static void lp_pkeys(u32 event, u32 view)
{
    u32 old = PKEYS_STOCK;
    int key = R8(event + 1), preset = R8(view + 0x59);
    if (R32(event + 4) == 1 && R8(view + 0x6c) == 1) {
        if (key == UP || key == DOWN) {
            int to = preset + (key == DOWN ? 2 : -2);
            if (to >= 0 && to <= 127) {                     /* none above or below: nothing */
                R8(view + 0x59) = (u8)((preset + to) / 2);
                send(old, event, view, key, 1);
            }
            return;
        }
        if (key == RIGHT && !(preset & 1) && preset < 127) {
            send(old, event, view, DOWN, 1);
            return;
        }
        if (key == LEFT && (preset & 1)) {
            send(old, event, view, UP, 1);
            return;
        }
    }
    send(old, event, view, key, 1);
}

/* before the stock sets the first preset shown (view +0x5c) and fills the eight from it: kept even, so a preset keeps
 * its column however the list is moved (knobs too), the chosen one among the eight, so the stock leaves it */
FAR __attribute__((used)) static void window_top(u32 view)
{
    int preset = R8(view + 0x59), top = (int)R32(view + 0x5c) & ~1;
    if (preset > 127)
        return;
    if (preset < top)
        top = preset & ~1;
    if (preset > top + 7)
        top = (preset - 6) & ~1;
    R32(view + 0x5c) = (u32)(top < 0 ? 0 : top > 120 ? 120 : top);
}

/* in front of that stock routine: window_top, then its first two instructions and on into it */
__attribute__((naked, used)) void lp_window(void)
{
    __asm__("push {r0, lr}\n bl window_top\n pop.w {r0, lr}\n push.w {r4, r5, r6, r7, r8, sb, sl, lr}\n"
            " add.w r6, r0, #0x12e0\n ldr.w pc, 1f\n .p2align 2\n 1: .word 0x280d0c81\n");
}

#define MODELS_NODE 0x28175358u         /* the model list's layer node */
#define PRESETS_NODE 0x28175370u        /* the preset list's layer node: +0 bit 0 shown */
#define KB_ID 119                       /* a spare Global Setting, 0..1, default 1: 1 the keyboard, 0 the stock's wheel */
#define KB_ON (R32(0x284e80acu + 40 * KB_ID + 0xc) != 0)
#define EDIT_NODE 0x28175328u           /* the name editor's layer node (Rename and Save): +0 bit 0 shown */
#define EDIT_VIEW 0x2818a380u           /* its view: +1 the cursor, +0x3c the name's longest, +0x48 the name, */
#define EDIT_KEYS_SLOT (EDIT_VIEW + 0x28)       /* and its key routine, set as it opens */
#define EDIT_KEYS_STOCK 0x280cf791u

/* a list shown: its keys come to ours, if the stock's routine is there */
FAR static void take_keys(void)
{
    if ((R32(MODELS_NODE) & 1) && R32(KEYS_SLOT) == KEYS_STOCK)
        R32(KEYS_SLOT) = (VA + 128) | 1;
    if (R32(HOME_VIEW) == 1 && R32(HOME_KEYS_SLOT) == HOME_KEYS_STOCK)
        R32(HOME_KEYS_SLOT) = (VA + 164) | 1;
    if ((R32(PRESETS_NODE) & 1) && R32(PKEYS_SLOT) == PKEYS_STOCK)
        R32(PKEYS_SLOT) = (VA + 136) | 1;
    if ((R32(EDIT_NODE) & 1) && R32(EDIT_KEYS_SLOT) == EDIT_KEYS_STOCK)
        R32(EDIT_KEYS_SLOT) = (VA + 176) | 1;
}

#define ACCENT 0xb072e0u                /* Unbound's purple */
#define SEPARATOR 0x262932u

__attribute__((used)) static u32 recolour(u32 w, u32 h, u32 colour)
{
    int line = w <= 2 || h <= 2;
    switch (colour) {
    case 0xb1b1b1: return line ? SEPARATOR : ACCENT;    /* else a slider's thumb */
    case 0x979797: return line ? SEPARATOR : colour;
    case 0x6b6b6b: return line && w == 800 ? SEPARATOR : 0x6a4690;      /* else a slider's filled part */
    case 0x4d4d4d: return 0x2b2e37;                     /* a slider's track */
    case 0x808080: return 0x4a4e59;                     /* the signal paths */
    case 0xffffff: return line && w >= 100 ? ACCENT : colour;           /* the page marker */
    }
    return colour;
}

#define SET_ROWS 0x2818b6f0u            /* the eight setlist name widgets, 0x30 apart: +0x18 style, 1 bold */
#define PRESET_ROWS 0x2818bdb8u         /* the eight preset name widgets, likewise */
#define BOLD 1
#define C888(c) ((u32)(((c) >> 10 & 31) << 19 | ((c) >> 5 & 31) << 11 | ((c) & 31) << 3))
#define CARD C5(2, 3, 4)                /* HX Edit Unbound's cards */
#define CHOSEN C5(5, 3, 7)              /* the selected preset's */
#define CHOSEN_EDGE C5(22, 14, 28)      /* its purple border */
#define RAIL C5(5, 5, 7)                /* the selected setlist's pill */
#define SECOND C5(13, 22, 31)           /* the B path's and the split drawings' blue */
#define DARK C5(1, 1, 2)
#define PALE C5(29, 29, 30)
#define MUTED C5(12, 12, 14)

#define PL_BAR 40                       /* the header's rows */
#define SET_NUMBERS 0x2818b0acu         /* the setlists' numbers, 0x30 apart like their names */
#define PRESET_NUMBERS 0x2818ba20u
#define PL_ICONS 0x2818adf4u            /* the eight folder pictures, 0x24 apart */
#define PL_ARROW 0x2818b39cu            /* the selected setlist's arrow, then the scroll arrows up and down */
#define PL_UP 0x2818b3e4u
#define PL_DOWN 0x2818b408u
#define PL_LINE 0x2818c0e0u             /* the upright line between setlists and presets, a rect widget */

/* row i of side 0 (setlists) or 1 (presets, four rows of two, read across): its card's box */
static void box_of(int side, int i, int *x, int *y, int *w, int *h)
{
    *x = side ? 236 + 282 * (i & 1) : 4;
    *y = side ? 54 + 70 * (i >> 1) : 52 + 36 * i;
    *w = side ? 278 : 224;
    *h = side ? 62 : 32;
}

/* the list's widgets into the rail and the cards (the stock places them as it builds the view) */
FAR static void place_presets(void)
{
    ((void (*)(void))0x2808ee39)();
    for (int i = 0; i < 8; i++) {
        int x, y, w, h;
        box_of(0, i, &x, &y, &w, &h);
        set(SET_NUMBERS + 0x30 * i, TEXT, 206, y + 1);
        set(SET_ROWS + 0x30 * i, TEXT, 16, y + 1);
        box_of(1, i, &x, &y, &w, &h);
        set(PRESET_NUMBERS + 0x30 * i, TEXT, (u32)x + 14, y + 3);
        set(PRESET_ROWS + 0x30 * i, TEXT, (u32)x + 14, y + 29);
    }
    set(PL_UP, IMAGE, 506, 41);
    set(PL_DOWN, IMAGE, 506, 330);
    set(PL_LINE, RECT, 232, PL_BAR);
    ((void (*)(u32, int, int))0x2808eb25)(PL_LINE, 1, 350 - PL_BAR);
    ((void (*)(void))0x2808ee45)();
}

static int chosen(int side, int i) { return R8((side ? PRESET_ROWS : SET_ROWS) + 0x30 * i + 0x18) == BOLD; }
static u16 ground(int side, int i) { return side ? chosen(1, i) ? CHOSEN : CARD : chosen(0, i) ? RAIL : 0; }

#define LABELS 0x28188b10u              /* its six category names, 0x30 apart: +0x1c colour, white for the chosen */
#define PICTURES 0x28188948u            /* their pictures, 0x24 apart: +0xc centre x, +0x10 centre y, +0x14 w, +0x18 h */
#define TOPBAR C5(2, 2, 3)
#define BAR_ROWS 55

/* category i's card */
static void tab_box(int i, int *x, int *y)
{
    *x = TAB_X(i);
    *y = TAB_Y(i);
}

static u16 tab_ground(int i) { return R32(LABELS + 0x30 * i + 0x1c) == 0xffffff ? CHOSEN : CARD; }

#define CATEGORIES 0x281897ccu          /* its text widgets, eight rows 0x30 apart: +0x18 style (1 chosen), +0x1c colour, */
#define TYPES 0x28189c14u               /* +0x2a shown, +0x2c surface */
#define MODELS 0x28189ff4u

static u16 tint[8] __attribute__((section(".data"))) = { 0 };   /* each category's dim and full colour, as last read */
static u16 edge_of[8] __attribute__((section(".data"))) = { 0 };

static void colours(void)
{
    for (int i = 0; i < 8; i++) {
        u32 c = R32(CATEGORIES + 0x30 * i + 0x1c);
        int r = c >> 19 & 31, g = c >> 11 & 31, b = c >> 3 & 31;
        tint[i] = (u16)(C5(r / 6 + 1, g / 6 + 1, b / 6 + 2));
        edge_of[i] = (u16)(C5(r, g, b) ^ 1);    /* a step off the letters' colour, so cards never take letters for edge */
    }
}

static u16 blend(u16 under, u16 over, int a);

static int category(void)
{
    for (int i = 0; i < 8; i++)
        if (R8(CATEGORIES + 0x30 * i + 0x18) == BOLD)
            return i;
    return 0;
}

/* row i of side (0 categories, 1 types, 2 models): its box. As a grid: the categories in a narrow rail under a title
 * bar, the types in the bar, the models in two lines of four cards, column after column. 0: it has none */
FAR static int cell(int side, int i, int *x, int *y, int *w, int *h)
{
    if (!GRID) {
        *x = side == 0 ? 4 : side == 1 ? 252 : 472;
        *y = 22 + 39 * i;
        *w = side == 0 ? 240 : side == 1 ? 208 : 324;
        *h = 36;
    } else if (side == 0) {
        *x = 2, *y = 55 + 33 * i, *w = 192, *h = 32;
    } else if (side == 1) {
        *x = 200 + 149 * i, *y = 11, *w = 145, *h = 32;
        return i < 4;
    } else {
        *x = 198 + 150 * (i & 3), *y = 58 + 138 * (i >> 2), *w = 146, *h = 134;
    }
    return 1;
}

/* row i of column side: its colour (0: none) and its edge's */
FAR static u16 model_ground(int side, int i, u16 *edge)    /* a few reads: slow memory will do */
{
    u32 widget = (side == 0 ? CATEGORIES : side == 1 ? TYPES : MODELS) + 0x30 * i;
    int sel = R8(widget + 0x18) == BOLD, cat = category();
    u16 c = 0;
    if (R8(widget + 0x2a) == 1)
        c = side == 1 ? (sel ? RAIL : 0) : sel ? tint[cat] : side == 2 ? CARD : 0;
    if (side == 2 && c) {
        u32 s = R32(widget);
        if (s - 0x28000000 >= 0x2000000 || !R8(s))     /* emptied (no name): the joystick is left of this column */
            c = 0;
    }
    *edge = sel && c && side != 1 ? edge_of[cat] : c;
    return c;
}

static int inside(int x, int y, u32 w, u32 h, int bx, int by, int bw, int bh)
{
    return x >= bx && x + (int)w <= bx + bw && y >= by && y + (int)h <= by + bh;
}

/* regs: the rectangle routine's saved r0..r3, r4, lr, then its stack: height, colour, anchor */
__attribute__((used)) static void fill(u32 *regs)
{
    u32 w = regs[3], h = regs[6], colour = regs[7];
    if (!colour && !(u8)regs[8]) {
        int x = (int)regs[1], y = (int)regs[2], bx, by, bw;
        if (R32(PRESETS_NODE) & 1) {
            if (inside(x, y, w, h, 0, 0, 800, PL_BAR))
                regs[7] = C888(TOPBAR);
            for (int i = 0; i < 8; i++)
                for (int side = 0; side < 2; side++) {
                    int bh;
                    box_of(side, i, &bx, &by, &bw, &bh);
                    if (inside(x, y, w, h, bx + 2, by + 1, bw - 4, bh - 2))
                        regs[7] = C888(ground(side, i));
                }
        }
        if (R32(MODELS_NODE) & 1) {
            /* the knob panel's title clearing from its lifted place down to its stock one, after the lowest rows are
             * drawn: start it under them */
            if (y >= 300 && y < 340 && y + (int)h > 346 && x < 252) {
                regs[2] = 346;
                regs[6] = (u32)(y + (int)h - 346);
                return;
            }
            colours();
            for (int i = 0; i < 8; i++)
                for (int side = 0; side < (GRID ? 2 : 3); side++) {     /* a grid card is drawn anew instead */
                    u16 e;
                    int by0, bh;
                    if (cell(side, i, &bx, &by0, &bw, &bh) && inside(x, y, w, h, bx + 2, by0 + 1, bw - 4, bh - 2))
                        regs[7] = C888(model_ground(side, i, &e));
                }
        }
        if (R32(SETTINGS_NODE) & 1) {
            if (inside(x, y, w, h, 0, 0, 800, BAR_ROWS))
                regs[7] = C888(TOPBAR);
            for (int i = 0; i < 6; i++) {
                tab_box(i, &bx, &by);
                if (inside(x, y, w, h, bx + 2, by + 2, TAB_W - 4, TAB_H - 4) && !inside(x, y, w, h, bx + 12, by + 24, 68, 56))
                    regs[7] = C888(tab_ground(i));
            }
        }
        return;
    }
    regs[7] = recolour(w, h, colour);
}

__attribute__((naked, used)) void hook_fill(void)
{
    __asm__("push {r0, r1, r2, r3, r4, lr}\n mov r0, sp\n bl fill\n pop.w {r0, r1, r2, r3, r4, lr}\n sub sp, #8\n"
            " push.w {r4, r5, r6, r7, r8, sb, sl, lr}\n sub sp, #8\n ldr.w pc, 1f\n .p2align 2\n 1: .word 0x2808cfe1\n");
}

static int ours(u16 c, int border)
{
    if (!c || c == CARD || c == CHOSEN || c == CHOSEN_EDGE || c == RAIL || c == TOPBAR)
        return 1;
    for (int i = 0; i < 8; i++)
        if (c == tint[i] || (border && c == edge_of[i]))
            return 1;
    return 0;
}

/* n pixels of a row to `to` where black or an old card colour, two at a time: nearly all of a card, and most of them
 * done already, so a pair like the last one costs no look-up */
NEAR static void span(volatile u16 *p, int n, u16 to, int border)
{
    if (n && ((u32)p & 2)) {
        if (ours(*p, border))
            *p = to;
        p++, n--;
    }
    u32 two = to * 0x10001u, seen = two, made = two;
    for (; n >= 2; n -= 2, p += 2) {
        u32 v = *(volatile u32 *)p;
        if (v == two)
            continue;
        if (v != seen) {
            u16 a = (u16)v, b = (u16)(v >> 16);
            if (ours(a, border))
                a = to;
            if (ours(b, border))
                b = to;
            seen = v, made = a | (u32)b << 16;
        }
        if (made != v)
            *(volatile u32 *)p = made;
    }
    if (n && ours(*p, border))
        *p = to;
}

/* a card of colour c with a 2 px edge (radius 9), only where the frame is black or an old card colour; bar: the pill's
 * purple bar at its left. Between the corners a row is one colour */
NEAR static void rounded(u16 *fb, int x, int y, int w, int h, u16 c, u16 edge, int bar)
{
    volatile u16 *p = fb + y * 800 + x;
    for (int j = 0; j < h; j++, p += 800)
        for (int k = 0; k < w; k++) {
            if (k == 9 && w > 18) {
                int rim = j < 2 || j >= h - 2;
                span(p + 9, w - 18, c ? rim ? edge : c : 0, !c || rim);
                k = w - 10;
                continue;
            }
            u16 v = p[k];
            int cx = k < 9 ? 9 - k : k - (w - 10), cy = j < 9 ? 9 - j : j - (h - 10), out = c ? 0 : 1;
            u16 to = c;
            if (cx > 0 && cy > 0) {
                int d2 = (2 * cx - 1) * (2 * cx - 1) + (2 * cy - 1) * (2 * cy - 1);
                if (d2 > 324)
                    out = 1;
                else if (d2 > 230)
                    to = edge;
            } else if (k < 2 || j < 2 || k >= w - 2 || j >= h - 2) {
                to = edge;
            }
            if (!ours(v, out || to != c || k < 2 || j < 2 || k >= w - 2 || j >= h - 2))
                continue;
            if (bar && k >= 3 && k < 7 && j >= 8 && j < h - 8)
                to = CHOSEN_EDGE;
            p[k] = out ? 0 : to;
        }
}

/* a black pixel in n of a row: the stock draws every letter on a black box, which a card or the bar then fills */
NEAR static int holes(const volatile u16 *p, int n)
{
    for (int k = 0; k < n; k++)
        if (!p[k])
            return 1;
    return 0;
}

/* row i of side's card, unless it is there */
FAR static void row_card(u16 *fb, int side, int i)
{
    int x, y, w, h;
    box_of(side, i, &x, &y, &w, &h);
    u16 c = ground(side, i), edge = side && chosen(1, i) ? CHOSEN_EDGE : c;
    volatile u16 *p = fb + y * 800 + x;
    if (p[h / 2 * 800 + 2] != c || p[h / 2 * 800] != edge || p[2 * 800 + w / 2] != c ||
        (c && (holes(p + (side ? 10 : 16) * 800 + 2, w - 4) || (side && holes(p + 44 * 800 + 2, w - 4)))))
        rounded(fb, x, y, w, h, c, edge, !side && c);
}

/* rows 0..rows-1 where black: the title bar's colour */
NEAR static void bar(u16 *fb, int rows)
{
    volatile u16 *p = fb;
    for (int k = 0; k < rows * 800; k++)
        if (!p[k])
            p[k] = TOPBAR;
}

/* the mark beside the title: two chevrons, purple and blue */
FAR static void mark(u16 *fb)
{
    for (int j = 0; j < 20; j++) {
        int k = (j < 10 ? j : 19 - j) * 6 / 10;
        for (int t = 0; t < 3; t++) {
            fb[(17 + j) * 800 + 14 + k + t] = C5(21, 14, 28);
            fb[(17 + j) * 800 + 31 - k - t] = C5(13, 21, 30);
        }
    }
}

/* the title bar and its mark, unless it is there: two of its pixels and three rows through the texts tell (the stock
 * draws every letter on a black box) */
FAR static void title_bar(u16 *fb)
{
    volatile u16 *top = fb;
    if (top[2 * 800 + 360] != TOPBAR || top[52 * 800 + 700] != TOPBAR || holes(top + 16 * 800 + 44, 744) ||
        holes(top + 28 * 800 + 44, 744) || holes(top + 40 * 800 + 44, 744))
        bar(fb, BAR_ROWS);
    mark(fb);
}

/* the title bar and the six category cards, each unless it is there: the card's own pixels tell, and a row through its
 * text. A card holds a black box for its picture */
FAR static void corners(u16 *p, int w, int h, u16 c, int black);

FAR static void settings_cards(u16 *fb)
{
    title_bar(fb);
    for (int i = 0; i < 6; i++) {
        int x, y;
        tab_box(i, &x, &y);
        u16 c = tab_ground(i), edge = c == CHOSEN ? CHOSEN_EDGE : c;
        volatile u16 *p = fb + y * 800 + x;
        /* the knob panel, painted after this view, clears the title's old place over a card: its lower corners tell */
        if (p[52 * 800 + 4] != c || p[52 * 800] != edge || p[100 * 800 + 4] != c || p[100 * 800 + TAB_W - 5] != c ||
            p[8 * 800 + 124] != c || holes(p + 52 * 800 + 90, TAB_W - 96))
            rounded(fb, x, y, TAB_W, TAB_H, c, edge, 0);
        if (p[52 * 800 + 13] == c)                          /* the picture's box: black behind and round the picture */
            for (int j = 24; j < 80; j++)
                for (int k = 12; k < 80; k++)
                    if (p[j * 800 + k] == c)
                        p[j * 800 + k] = 0;
        corners((u16 *)p + 24 * 800 + 12, 68, 56, c, 1);    /* its corners the card's */
    }
}

#define FONT 0x29f80000u                /* the header module's font ("LAF5"): +16 + k atlas k's capital centre row, +24 + 4k
                                         * its place; an atlas: 4 bytes, then per character from ' ' 8: advance, width,
                                         * first row, rows, u32 place of its pixels (4 bits each, 8 a word) */
#define MARKER 0x281b8930u              /* the knob panel's page marker, a rect widget: +4 x, +0xc width (800 / pages) */

NEAR static void plain(u16 *p, int w, int h, u16 c);

/* "Page n of m" in the font's small letters, ending at right, its middle on row mid, over a black box from left to
 * right + 2 and half rows each way; with one page nothing, or with `wipe` the box left black */
FAR static void page_number(u16 *fb, int left, int right, int mid, int half, int wipe)
{
    int x = (int)R32(MARKER + 4), w = (int)R32(MARKER + 0xc);
    if (R32(FONT) != 0x3546414c)
        return;
    if (w < 89 || w > 400 || x < 0 || x >= 800) {
        if (wipe)
            plain(fb + (mid - half) * 800 + left, right + 2 - left, 2 * half, 0);
        return;
    }
    char s[] = "Page 1 of 2";
    s[5] = (char)('1' + (x + w / 2) / w);
    s[10] = (char)('0' + (800 + w / 2) / w);
    u32 atlas = FONT + R32(FONT + 24 + 4 * 4);
    int at = right;
    for (int i = 0; s[i]; i++)
        at -= R8(atlas + 4 + 8 * (s[i] - 32));
    plain(fb + (mid - half) * 800 + left, right + 2 - left, 2 * half, 0);
    for (int i = 0; s[i]; i++) {
        u32 g = atlas + 4 + 8 * (s[i] - 32);
        int wide = R8(g + 1), rows = R8(g + 3);
        const volatile u32 *p = (const volatile u32 *)(FONT + R32(g + 4));
        u16 *row = fb + (mid - R8(FONT + 16 + 4) + R8(g + 2)) * 800 + at;
        for (int j = 0; j < rows; j++, row += 800, p += (wide + 7) / 8)
            for (int k = 0; k < wide; k++) {
                int v = (int)(p[k >> 3] >> 4 * (k & 7) & 15), l = (v * 18 + 7) / 15;
                if (v)
                    row[k] = (u16)C5(l, l, l + 1);
            }
        at += R8(g);
    }
}

#define COMMAND_NODE 0x28175388u        /* the Command Center's, Global EQ's and Rename's layer nodes: +0 bit 0 shown */
#define GEQ_NODE 0x281753a0u
#define RENAME_NODE 0x28175328u
#define COMMAND_ICONS 0x281973acu       /* its 24 pictures, 0x24 apart, 347..356: the chosen one's is the even one */
/* the titles of those screens, then Bypass Assign's and Controller Assign's (home view texts) */
static const u32 TITLES[5] = { 0x2819737c, 0x28188778, 0x2818a3dc, HOME_VIEW + 0x1720, HOME_VIEW + 0x1750 };

/* each title where Global Settings' is, and as small: only while it is as the stock builds it (big, in the corner) */
FAR static void place_titles(void)
{
    for (int i = 0; i < 5; i++) {
        u32 w = TITLES[i];
        if (R32(w + 8) == 4 && R32(w + 0xc) == 4 && R32(w + 0x14) == 50 && R32(w + 0x18) == 4) {
            ((void (*)(void))0x2808ee39)();
            set_font(w, 30, 1, 44, 12);
            ((void (*)(void))0x2808ee45)();
        }
    }
}

/* a card behind each of the Command Center's pictures, the chosen one's purple */
FAR static void command_cards(u16 *fb)
{
    for (int i = 0; i < 24; i++) {
        u32 w = COMMAND_ICONS + 0x24 * i, id = R32(w);
        int tall = i >= 19 && i < 22;                       /* the three pedals */
        int x = (int)R32(w + 0xc) - 40, y = tall ? 177 : (int)R32(w + 0x10) - 40, h = tall ? 172 : 80;
        if (R8(w + 0x1d) != 1 || id - 347 >= 10 || x < 0 || x > 720 || y < BAR_ROWS || y > 349 - h)
            continue;
        u16 c = id & 1 ? CARD : CHOSEN, edge = id & 1 ? CARD : CHOSEN_EDGE;
        volatile u16 *p = fb + y * 800 + x;
        if (p[2 * 800 + 40] != c || p[40 * 800] != edge || holes(p + 40 * 800 + 2, 76))
            rounded(fb, x, y, 80, h, c, edge, 0);
    }
}

#define TUNER_NODE 0x28175340u
#define TUNER_RECTS 0x2971d7e4u         /* its bars: 20 rect widgets 0x1c apart: +0 colour, +4 x, +8 bottom y, +0xc w,
                                         * +0x10 h, +0x14 anchor (6 left, 7 centred) */

/* a bar the stock has just painted (its top left pixel has its own colour): corners rounded, a grey one bluish */
NEAR static void pill(u16 *fb, int x, int y, int w, int h, u16 was, u16 to)
{
    volatile u16 *p = fb + y * 800 + x;
    if (*p != was)
        return;
    for (int j = 0; j < h; j++, p += 800)
        for (int k = 0; k < w; k++) {
            if (p[k] != was)
                continue;
            int cx = k < 8 ? 8 - k : k - (w - 9), cy = j < 8 ? 8 - j : j - (h - 9);
            p[k] = cx > 0 && cy > 0 && (2 * cx - 1) * (2 * cx - 1) + (2 * cy - 1) * (2 * cy - 1) > 256 ? 0 : to;
        }
}

/* the tuner: its bars as rounded segments, a card behind the note */
FAR static void tuner(u16 *fb)
{
    for (int i = 0; i < 20; i++) {
        u32 r = TUNER_RECTS + 0x1c * i, c = R32(r);
        int w = (int)R32(r + 0xc), h = (int)R32(r + 0x10);
        int x = (int)R32(r + 4) - (R8(r + 0x14) % 3) * w / 2, y = (int)R32(r + 8) - h;
        if (w < 16 || w > 100 || h < 16 || h > 200 || x < 0 || x > 800 - w || y < 0 || y > 340 - h)
            continue;
        int red = c >> 19 & 31, green = c >> 11 & 31, blue = c >> 3 & 31;
        u32 d = recolour((u32)w, (u32)h, c);                /* as the rectangle hook has drawn it */
        u16 was = (u16)C5(d >> 19 & 31, d >> 11 & 31, d >> 3 & 31);
        int grey = red == green && green == blue;
        pill(fb, x, y, w, h, was, grey ? (u16)C5(red * 10 / 16, red * 10 / 16, red * 13 / 16) : was);
    }
    volatile u16 *p = fb + 12 * 800 + 316;                  /* the note and its sharp sit on black boxes */
    if (p[2 * 800 + 92] != CARD || holes(p + 70 * 800 + 2, 180) || holes(p + 130 * 800 + 2, 180))
        rounded(fb, 316, 12, 184, 156, CARD, CARD, 0);
}

/* Global EQ's curve, in the place of the stock's rack picture. The twelve values are global settings 0xbe..0xc9, 44
 * bytes each, a float at +8: low, mid and high frequency, Q and gain, the cuts and the level; 0xcb: on. The curve is an
 * estimate, in integers (no float routines here): octaves in 1/256 from the floats' own bits, gains in 1/256 dB */
#define GEQ_VALUES 0x284e6998u
#define GEQ_RACK 0x28188754u            /* the rack picture's widget: drawn as hidden */
#define GEQ_STATE 0x29fa0000u           /* SDRAM the watch left alone: what each frame's columns show, a word each */
#define PLOT_X 18
#define PLOT_N 764
#define PLOT_TOP 72
#define PLOT_MID 202
#define PLOT_END 333

NEAR static void plain(u16 *p, int w, int h, u16 c);

FAR static u32 geq_bits(int k) { return R32(GEQ_VALUES + 0x2c * k); }

/* a float (0 or at least 2^-8) in 1/256 */
FAR static int q8(u32 b)
{
    int e = (int)(b >> 23 & 255), m = (int)(b & 0x7fffff) | 0x800000, shift = 142 - e;
    if (e < 119 || e > 149)
        return 0;
    int v = shift >= 0 ? m >> shift : m << -shift;
    return b >> 31 ? -v : v;
}

/* log2 of a positive float in 1/256: its exponent and mantissa, the mantissa's bend put back */
FAR static int octaves(u32 b)
{
    int m = (int)(b >> 15 & 255);
    return (int)(b >> 15) - (127 << 8) + (m * (256 - m) * 88 >> 16);
}

/* what a cut takes at o octaves into it: nothing an octave before, 3 dB at it, then 12 dB an octave */
FAR static int cut(int o)
{
    if (o <= -256)
        return 0;
    return o >= 256 ? 12 * o : 3 * (o + 256) * (o + 256) >> 8;
}

/* the curve's gain at f octaves */
FAR static int gain(int f)
{
    int sum = q8(geq_bits(11));
    for (int band = 0; band < 3; band++) {
        int o = f - octaves(geq_bits(3 * band)), t = (o * q8(geq_bits(3 * band + 1)) >> 8) * 3 / 2;
        t = t > 30000 ? 30000 : t < -30000 ? -30000 : t;
        sum += q8(geq_bits(3 * band + 2)) * 65536 / (65536 + t * t);
    }
    if (q8(geq_bits(9)) >= 20 * 256)                    /* below 20 Hz the low cut is off, above 20 kHz the high one */
        sum -= cut(octaves(geq_bits(9)) - f);
    if (q8(geq_bits(10)) <= 20000 * 256)
        sum -= cut(f - octaves(geq_bits(10)));
    return sum;
}

FAR static int height(int db)
{
    int y = PLOT_MID - ((db * 17 + 256) >> 9);
    return y < PLOT_TOP ? PLOT_TOP : y > PLOT_END - 2 ? PLOT_END - 2 : y;
}

/* one column: the grid, the area between the curve (rows from..to) and 0 dB shaded, the curve over it */
NEAR static void column(u16 *p, int from, int to, int upright, u16 line, u16 shade)
{
    for (int y = PLOT_TOP - 2; y < PLOT_END + 1; y++) {
        u16 c = CARD;
        if (upright || y == PLOT_MID - 102 || y == PLOT_MID - 51 || y == PLOT_MID + 51 || y == PLOT_MID + 102)
            c = C5(4, 5, 6);
        if ((y >= from && y <= PLOT_MID) || (y <= to && y >= PLOT_MID))
            c = shade;
        if (y == PLOT_MID)
            c = C5(8, 9, 11);
        if (y >= from - 1 && y <= to + 1)
            c = line;
        p[(y - (PLOT_TOP - 2)) * 800] = c;
    }
}

/* a band's dot: white rim, filled with c */
NEAR static void dot(u16 *fb, int x, int y, u16 c)
{
    for (int j = -8; j <= 8; j++)
        for (int i = -8; i <= 8; i++) {
            int d = i * i + j * j;
            if (d <= 68)
                fb[(y + j) * 800 + x + i] = d > 40 ? C5(31, 31, 31) : c;
        }
}

/* the card, then each column that changed or that the stock drew over, then the dots again if any column did */
FAR static void geq_curve(u16 *fb, int n)
{
    volatile u32 *seen = (volatile u32 *)(GEQ_STATE + n * 4 * PLOT_N);
    volatile u16 *card_at = fb + 64 * 800 + 14;
    int fresh = card_at[0] != CARD || card_at[771] != CARD;
    if (fresh) {
        plain(fb + 60 * 800 + 8, 784, 285, 0);
        rounded(fb, 10, 62, 780, 280, CARD, CARD, 0);
    }
    int on = R32(GEQ_VALUES + 0x2c * 13) & 255;
    u16 line = on ? CHOSEN_EDGE : C5(14, 14, 17), shade = on ? C5(7, 5, 10) : C5(5, 5, 7);
    int dx[3], dy[3], redrawn = 0;
    for (int band = 0; band < 3; band++) {
        int f = octaves(geq_bits(3 * band)), x = PLOT_X + (f - 1106) * PLOT_N / 2551;
        dx[band] = x < PLOT_X + 8 ? PLOT_X + 8 : x > PLOT_X + PLOT_N - 9 ? PLOT_X + PLOT_N - 9 : x;
        dy[band] = height(gain(f));
        dy[band] = dy[band] < PLOT_TOP + 8 ? PLOT_TOP + 8 : dy[band] > PLOT_END - 10 ? PLOT_END - 10 : dy[band];
    }
    int before = height(gain(1106)), here = before;
    for (int i = 0; i < PLOT_N; i++) {
        int x = PLOT_X + i, next = i + 1 < PLOT_N ? height(gain(1106 + (i + 1) * 2551 / PLOT_N)) : here;
        int a = (before + here) >> 1, b = (here + next) >> 1;     /* the curve joins the neighbouring columns */
        int from = a < here ? a : here, to = a > here ? a : here;
        from = b < from ? b : from;
        to = b > to ? b : to;
        u32 key = (u32)from << 20 ^ (u32)to << 10 ^ on;
        for (int band = 0; band < 3; band++)
            if ((u32)(x - dx[band] + 8) <= 16)
                key = key * 31 + (u32)(dy[band] * 32 + x - dx[band] + 8);
        volatile u16 *p = fb + x;
        if (fresh || seen[i] != key || !p[PLOT_TOP * 800] || !p[140 * 800] || !p[196 * 800] || !p[250 * 800] ||
            !p[(PLOT_END - 2) * 800]) {
            /* the frequencies 50, 100, 200, 500 Hz, 1, 2, 5, 10 kHz: lines every so many columns from 20 Hz */
            int upright = i == 101 || i == 178 || i == 254 || i == 356 || i == 433 || i == 509 || i == 611 || i == 687;
            column(fb + (PLOT_TOP - 2) * 800 + x, from, to, upright, line, shade);
            seen[i] = key;
            redrawn = 1;
        }
        before = here;
        here = next;
    }
    if (redrawn)
        for (int band = 0; band < 3; band++)
            dot(fb, dx[band], dy[band], line);
}

#define LH 0x1008cd00u                  /* the header module: +8 its font, +88 its header's drawing */
#define LH_END 0x1008e540u
#define LH_NUMBER (HOME_VIEW + 0x16c0)  /* the home view's preset number and name (text: +0 string), the edited dot and */
#define LH_NAME (HOME_VIEW + 0x16f0)    /* the snapshot number (pictures: +0x1d shown) */
#define LH_EDITED (HOME_VIEW + 0x1820)
#define LH_SNAPSHOT (HOME_VIEW + 0x18bc)

/* the home screen's header, with the screen's name in the preset's place, on a screen whose own title showed the
 * snapshot: 0 if the header module is not there. It reads the home view's widgets: they say this for the one call */
FAR static int home_header(u16 *fb, u32 title)
{
    u32 draw = R32(LH + 88), font = R32(LH + 8);
    if (draw <= LH || draw >= LH_END || !(draw & 1) || font != FONT || R32(font) != 0x3546414c || !title)
        return 0;
    u32 number = R32(LH_NUMBER), name = R32(LH_NAME);
    u8 edited = R8(LH_EDITED + 0x1d), snapshot = R8(LH_SNAPSHOT + 0x1d);
    R32(LH_NUMBER) = (u32)"";
    R32(LH_NAME) = title;
    R8(LH_EDITED + 0x1d) = 0;
    R8(LH_SNAPSHOT + 0x1d) = 1;
    ((void (*)(u16 *))draw)(fb);
    R32(LH_NUMBER) = number;
    R32(LH_NAME) = name;
    R8(LH_EDITED + 0x1d) = edited;
    R8(LH_SNAPSHOT + 0x1d) = snapshot;
    return 1;
}

/* the title bar on the other titled screens, the Command Center's cards, the tuner. The Command Center and the two
 * Assign screens (the home view under another title) have the home screen's header instead */
FAR static void titled(u16 *fb)
{
    place_titles();
    int command = R32(COMMAND_NODE) & 1, assign = 0;
    if (R32(HOME_VIEW) == 1)
        assign = R8(TITLES[3] + 0x2a) == 1 ? 3 : R8(TITLES[4] + 0x2a) == 1 ? 4 : 0;
    int other = (R32(GEQ_NODE) & 1) || (R32(RENAME_NODE) & 1);
    if (command || assign || other)
        if (other || !home_header(fb, command ? (u32)"Command Center" : R32(TITLES[assign])))
            title_bar(fb);
    if (command)
        command_cards(fb);
    if (R32(TUNER_NODE) & 1)
        tuner(fb);
    if (R32(GEQ_NODE) & 1)
        geq_curve(fb, fb != (u16 *)FB0);
}

FAR __attribute__((used)) static u32 lp_settings(u32 frame, u32 b, u32 c, u32 d)
{
    u32 result = ((u32 (*)(u32, u32, u32, u32))R32(VA + 72))(frame, b, c, d);
    if (frame == FB0 || frame == FB0 + FB_SIZE)
        settings_cards((u16 *)frame);
    return result;
}

#define ICONS 0x29a00000u               /* the block picture store in RAM (m4/focus_emmc.s): "HXPI", +4 u16 size, +6 u16
                                         * preset ids, +12 u16 pictures, +14 u16 sectors a picture, +144 u16 picture[id],
                                         * +1912 the NAM block's id; the pictures from 5120 on */

/* preset id's picture in the store (its address and side), or 0; the NAM block has none of its own */
FAR static u32 stored_picture(u32 id, int *side)
{
    int s = *(volatile u16 *)(ICONS + 4);
    if (R32(ICONS) != 0x49505848u || s < 1 || s > 38 || id >= *(volatile u16 *)(ICONS + 6) ||
        id == *(volatile u16 *)(ICONS + 1912))
        return 0;
    u32 p = *(volatile u16 *)(ICONS + 144 + 2 * id);
    if (p >= *(volatile u16 *)(ICONS + 12))
        return 0;
    *side = s;
    return ICONS + 5120 + p * *(volatile u16 *)(ICONS + 14) * 512;
}

#define MODEL_TABLE 0x28134220u         /* the stock's models: a list per category and type (19 x 4) of 48-byte entries, */
#define MODEL_COUNTS 0x28134350u        /* +0xc u16 preset id, +0xe the name; and the lists' lengths */
#define NAME_X 524                      /* the model names, moved from 483 to make room for the pictures */
#define NAME_STOCK 483

static u32 named[8] __attribute__((section(".data"))) = { 0 };          /* each row's name, hashed, and its picture */
static u32 pictured[8] __attribute__((section(".data"))) = { 0 };

/* the picture of the first model called name (0: none) */
FAR static u32 picture_of_name(u32 name)
{
    for (int k = 0; k < 19 * 4; k++) {
        u32 e = R32(MODEL_TABLE + 4 * k), n = R32(MODEL_COUNTS + 4 * k);
        if ((e - 0x28000000 >= 0x1000000 && e - 0x10000000 >= 0x100000) || n > 200)    /* amps: local */
            continue;
        for (; n; n--, e += 48) {
            int j = 0;
            while (j < 25 && R8(name + j) && R8(e + 14 + j) == R8(name + j))
                j++;
            if (R8(name + j) || R8(e + 14 + j))
                continue;
            int side = 0;
            u32 at = stored_picture(*(volatile u16 *)(e + 12), &side);
            return side == 36 ? at : 0;
        }
    }
    return 0;
}

/* rows 2..33 of a 36-pixel picture (0: none) on ground, from 4 pixels left of it up to the name: the stock leaves
 * parts of a name there that it once drew at its own place */
NEAR static void thumb(u16 *p, const volatile u16 *src, u16 ground)
{
    for (int j = 2; j < 34; j++, p += 800)
        for (int i = -4; i < 40; i++) {
            u16 v = src && (u32)i < 36 ? src[36 * j + i] : 0;
            p[i] = v ? v : ground;
        }
}

#define MIX(a, b) ((u16)((((a) & 0x7bde) >> 1) + (((b) & 0x7bde) >> 1) + ((a) & (b) & 0x0421)))

/* a 36-pixel picture at twice its size on ground, the pixels between its own halfway */
NEAR static void enlarge(u16 *p, const volatile u16 *src, u16 ground)
{
    for (int j = 0; j < 72; j++, p += 800)
        for (int i = 0; i < 72; i++) {
            int x = i >> 1, y = j >> 1, x1 = x + (i & 1 && x < 35), y1 = y + (j & 1 && y < 35);
            u16 a = src[36 * y + x], b = src[36 * y + x1], c = src[36 * y1 + x], d = src[36 * y1 + x1];
            a = a ? a : ground;
            b = b ? b : ground;
            c = c ? c : ground;
            d = d ? d : ground;
            u16 top = MIX(a, b), bottom = MIX(c, d);
            p[i] = MIX(top, bottom);
        }
}

static u32 clip_lo __attribute__((section(".data"))) = 0;      /* drawing leaves alone what lies outside these */
static u32 clip_span __attribute__((section(".data"))) = 0xffffffffu;   /* bytes from clip_lo: whole rows */
#define SHOWN(q) ((u32)(q) - clip_lo < clip_span)

NEAR static void plain(u16 *p, int w, int h, u16 c)
{
    for (int j = 0; j < h; j++, p += 800)
        if (SHOWN(p))
            for (int i = 0; i < w; i++)
                p[i] = c;
}

static u16 ink __attribute__((section(".data"))) = C5(31, 31, 31);     /* the grid's letters now */

/* a box faded half way to ground */
NEAR static void fade(u16 *p, int w, int h, u16 ground)
{
    for (int j = 0; j < h; j++, p += 800)
        for (int i = 0; i < w; i++)
            p[i] = MIX(p[i], ground);
}

/* the stock writes a model or type it cannot offer (no room left on the DSP) in this grey */
static int offered(u32 widget) { return (R32(widget + 0x1c) & 0xffffff) != 0x666666; }

/* a glyph's pixels (4 bits each, 8 a word) in ink over ground */
NEAR static void glyph(u16 *p, const volatile u32 *bits, int wide, int rows, u16 ground)
{
    for (int j = 0; j < rows; j++, p += 800, bits += (wide + 7) / 8)
        for (int k = 0; SHOWN(p) && k < wide; k++) {
            int v = (int)(bits[k >> 3] >> 4 * (k & 7) & 15);
            if (v)
                p[k] = blend(ground, ink, v);
        }
}

#define SNAPSHOT_SIZE 1                 /* the header font's atlas the grid writes with: condensed, all of ASCII */

/* the face written with: 0, the header font's condensed atlas; else an atlas laid out like it, its pixels' places
 * counted from its own start: the cards' smaller names (look_dial.h) */
static u32 lettering __attribute__((section(".data"))) = 0;

/* the first of n characters at s that fit wide pixels, and their width */
FAR static int fits(u32 s, int n, int wide, int *width)
{
    u32 atlas = lettering ? lettering : FONT + R32(FONT + 24 + 4 * SNAPSHOT_SIZE);
    int k = 0, at = 0;
    for (; k < n; k++) {
        int c = R8(s + k), a = R8(atlas + 4 + 8 * (c >= 32 && c < 127 ? c - 32 : 31));
        if (at + a > wide)
            break;
        at += a;
    }
    *width = at;
    return k;
}

/* n characters at s in one line, its capitals' middle on row y, left end at x */
FAR static void line_of(u16 *fb, u32 s, int n, int x, int y, u16 ground)
{
    u32 atlas = lettering ? lettering : FONT + R32(FONT + 24 + 4 * SNAPSHOT_SIZE);
    u32 base = lettering ? lettering : FONT;
    int top = y - (lettering ? NAME_CENTRE : R8(FONT + 16 + SNAPSHOT_SIZE));
    for (int k = 0; k < n; k++) {
        int c = R8(s + k);
        u32 g = atlas + 4 + 8 * (c >= 32 && c < 127 ? c - 32 : 31);
        int row = top + R8(g + 2);
        if (row >= 0 && row + R8(g + 3) <= 480 && x >= 0 && x + R8(g + 1) <= 800)
            glyph(fb + row * 800 + x, (const volatile u32 *)(base + R32(g + 4)), R8(g + 1), R8(g + 3), ground);
        x += R8(g);
    }
}

#define PICTURE_Y 8                     /* a card's picture from its top, and its name's lines: always the same rows */
#define NAME_LINE 95
#define NAME_NEXT 21

/* a model's name centred under its picture in the smaller face, in a second line if it must (cut at a space), what does
 * not fit left off */
FAR static void card_name(u16 *fb, u32 s, int x, int y, u16 ground)
{
    int n = 0, width, cut = 0;
    if (R32(FONT) != 0x3546414c)
        return;
    while (n < 25 && R8(s + n))
        n++;
    lettering = (u32)name_font;
    int most = fits(s, n, 138, &width), first = n, from = n;
    if (most < n) {
        for (int k = 1; k <= most; k++)
            if (R8(s + k) == ' ')
                cut = k;
        first = cut ? cut : most;
        from = cut ? cut + 1 : most;
        fits(s, first, 138, &width);
    }
    line_of(fb, s, first, x + 73 - width / 2, y + NAME_LINE, ground);
    if (from < n) {
        int second = fits(s + from, n - from, 138, &width);
        line_of(fb, s + from, second, x + 73 - width / 2, y + NAME_LINE + NAME_NEXT, ground);
    }
    lettering = 0;
}

/* row i's name, hashed, and its picture, looked up when the name changes; 0: no name */
FAR static u32 row_name(int i, u32 *hash)
{
    u32 s = R32(MODELS + 0x30 * i), h = 5381;
    if (s - 0x28000000 >= 0x2000000)
        return 0;
    for (int j = 0; j < 26 && R8(s + j); j++)
        h = h * 33 + R8(s + j);
    if (named[i] != h) {
        named[i] = h;
        pictured[i] = picture_of_name(s);
    }
    *hash = h;
    return s;
}

/* each shown model's picture at the left of its card */
FAR static void model_pictures(u16 *fb)
{
    for (int i = 0; i < 8; i++) {
        u16 e, ground = model_ground(2, i, &e);
        u32 hash;
        if (ground && row_name(i, &hash)) {
            u16 *at = fb + (24 + 39 * i) * 800 + 484;
            thumb(at, (const volatile u16 *)pictured[i], ground);
            if (!offered(MODELS + 0x30 * i))
                fade(at, 36, 32, ground);
        }
    }
}

/* the stock's names of a category's types, 26 bytes each, and how many it has: read for while it takes them away */
#define TYPE_NAMES 0x281344ccu
#define TYPE_COUNTS 0x28134480u
#define CATEGORY_COUNT 19
#define FAVORITES 1                     /* the Favorites' category: its models are the favorites' own */

#define FITS 0x28                       /* in a model's entry: the stock's own answer, 0 when the DSP has no room */
#define TYPE_BITS 0x284e6660u           /* 19 words a DSP, a bit for each of a category's types with room for one */

FAR static int type_fits(int cat, int type)
{
    u32 which = 0, dsp = (SEL_BLOCK(&which) & 0xff) / 20;
    return R32(TYPE_BITS + 4 * (19 * (dsp & 1) + cat)) >> type & 1;
}

/* the category and type the list is at, for the selected block's DSP */
FAR static int listed(int *type)
{
    u32 which = 0;
    SEL_BLOCK(&which);
    int dsp = which & 0xff, cat = R8(KEYS_VIEW + 0x4f + dsp);
    *type = R8(KEYS_VIEW + 0x51 + dsp);
    return cat < CATEGORY_COUNT && *type < 4 ? cat : -1;
}

static u32 carded[2][8] __attribute__((section(".data"))) = { { 0 } };  /* what each frame's grid card shows */

/* a favorite's model (the row's place in the favorites): its entry in the model table, or 0 */
FAR static u32 favorite_entry(int row)
{
    volatile u32 out[16];
    for (int k = 0; k < 16; k++)
        out[k] = 0;
    if (row < 0 || row >= FAVORITE_COUNT)
        return 0;
    ((void (*)(u32, int, volatile u32 *))0x280b21d1)(((u32 (*)(void))0x280b2dd9)(), row, out);
    u32 cat = ((volatile u8 *)out)[12], type = ((volatile u8 *)out)[13], at = out[4];
    if (cat >= CATEGORY_COUNT || type >= 4 || at >= R32(MODEL_COUNTS + 4 * (4 * cat + type)))
        return 0;
    return R32(MODEL_TABLE + 4 * (4 * cat + type)) + 48 * at;
}

static u32 liked[8] __attribute__((section(".data"))) = { 0 };      /* each favorite row's name hash and picture */
static u32 liked_picture[8] __attribute__((section(".data"))) = { 0 };

/* a card's pixels, one row in twelve, folded: another number once anything else has drawn there */
NEAR static u32 marks(const volatile u16 *p, int w, int h)
{
    u32 v = 0;
    for (int j = 10; j < h - 4; j += 12)
        for (int k = 4; k < w - 4; k++)
            v = v * 31 + p[j * 800 + k];
    return v;
}

/* for a strip: every step-th row, every twenty-fourth pixel, so a box of the stock's drawn over it tells (its meter,
 * values and sliders are far wider than that, and four rows high or more). Few reads: each costs far more than a
 * write */
NEAR static u32 watched(const volatile u16 *p, int h, int step)
{
    u32 v = 0;
    for (int j = 0; j < h; j += step)
        for (int k = 6; k < 124; k += 24)
            v = v * 31 + p[j * 800 + k];
    return v;
}

static u32 inked[2][8] __attribute__((section(".data"))) = { { 0 } };   /* each card's marks as we left it */

/* the grid's cards, each anew when its model or choice changed or the stock drew over it (its black boxes, or old
 * pixels it copies back) */
FAR static void model_grid(u16 *fb, int n)
{
    int type, cat = listed(&type), column = R8(KEYS_VIEW + 0x43), preview = column < 2 && cat >= 0;
    if (column >= SPLITS && column <= OUTPUTS) {            /* the pickers' own screens */
        for (int i = 0; i < 8; i++)
            carded[n][i] = 0;
        return;
    }
    for (int i = 0; i < 8; i++) {
        int x, y, w, h;
        cell(2, i, &x, &y, &w, &h);
        u16 edge = CARD, ground = 0;
        u32 hash = 0, s = 0, picture = 0;
        int can = 0;
        if (preview) {                                      /* the stock has taken the models away: the first eight */
            u32 list = 4 * cat + type, e = R32(MODEL_TABLE + 4 * list), m = 0;
            if (cat == FAVORITES)
                m = favorite_entry(i);
            else if ((e - 0x28000000 < 0x1000000 || e - 0x10000000 < 0x100000) && i < (int)R32(MODEL_COUNTS + 4 * list))
                m = e + 48 * i;
            if (m) {
                int side = 0;
                s = m + 14;
                picture = stored_picture(*(volatile u16 *)(m + 12), &side);
                picture = side == 36 ? picture : 0;
                ground = CARD;
                if (cat == FAVORITES)                       /* by the name it was saved under */
                    s = ((u32 (*)(void))0x280b2dd9)() + 0x150 * i + 1;
                hash = s;
                can = R8(m + FITS) != 0;
            }
        } else {
            ground = model_ground(2, i, &edge);
            s = ground ? row_name(i, &hash) : 0;
            picture = pictured[i];
            can = offered(MODELS + 0x30 * i);
            if (s && column == 6) {                         /* a favorite may be named anything: by its model */
                if (liked[i] != hash) {
                    u32 e = favorite_entry(R8(KEYS_VIEW + 0x49) + i);
                    int side = 0;
                    u32 at = e ? stored_picture(*(volatile u16 *)(e + 12), &side) : 0;
                    liked_picture[i] = side == 36 ? at : 0;
                    liked[i] = hash;
                }
                if (liked_picture[i])
                    picture = liked_picture[i];
            }
        }
        volatile u16 *p = fb + y * 800 + x;
        if (!ground) {                                      /* no card: nothing of the stock's stays there either */
            plain(fb + (y - 2) * 800 + x - 4, w + ((i & 3) < 3 ? 4 : 6), h + 4, 0);
            carded[n][i] = 0;
            continue;
        }
        u32 now = (((hash * 31 + ground) * 31 + edge) * 31 + can) * 31 + picture + 1;
        if (carded[n][i] == now && inked[n][i] == marks(p, w, h))
            continue;
        carded[n][i] = now;
        plain(fb + (y - 2) * 800 + x - 4, w + ((i & 3) < 3 ? 4 : 6), h + 4, 0);     /* and the gaps round it */
        rounded(fb, x, y, w, h, ground, edge, 0);
        if (picture) {
            enlarge(fb + (y + PICTURE_Y) * 800 + x + 37, (const volatile u16 *)picture, ground);
            if (!can)
                fade(fb + (y + PICTURE_Y) * 800 + x + 37, 72, 72, ground);
        }
        ink = can ? C5(31, 31, 31) : C5(12, 12, 13);
        if (s)
            card_name(fb, s, x, y, ground);
        ink = C5(31, 31, 31);
        inked[n][i] = marks(p, w, h);
    }
}

#define BUTTON C5(5, 5, 7)              /* a type's button, its outline, and those of one with no room */
#define BUTTON_EDGE C5(12, 12, 15)
#define BUTTON_OFF_EDGE C5(6, 6, 8)

static u32 keyed[2][4] __attribute__((section(".data"))) = { { 0 } };   /* what each frame's button shows */
static u32 pressed[2][4] __attribute__((section(".data"))) = { { 0 } }; /* its marks as we left it */

/* the types as buttons in the bar: outlined, the chosen one in the category's colour, edged purple with the joystick on
 * it. With the joystick on the categories the stock takes the types away: they come from its table then, the one whose
 * models the grid shows as chosen */
FAR static void type_buttons(u16 *fb, int n)
{
    if (R32(FONT) != 0x3546414c)
        return;
    int type, cat = listed(&type), column = R8(KEYS_VIEW + 0x43), gone = column == 0 && cat >= 0;
    for (int i = 0; i < 4; i++) {
        int x, y, w, h, length = 0, width, sel = 0, can = 0;
        cell(1, i, &x, &y, &w, &h);
        u32 widget = TYPES + 0x30 * i, s = R32(widget), hash = 5381;
        if (gone) {
            s = TYPE_NAMES + 0x68 * cat + 26 * i;
            if (i >= (int)R32(TYPE_COUNTS + 4 * cat))
                s = 0;
            else
                sel = i == type, can = type_fits(cat, i);
        } else if (R8(widget + 0x2a) != 1 || s - 0x28000000 >= 0x2000000) {
            s = 0;
        } else {
            sel = R8(widget + 0x18) == BOLD, can = offered(widget);
        }
        while (s && length < 16 && R8(s + length))
            hash = hash * 33 + R8(s + length++);
        u16 ground = TOPBAR, edge = TOPBAR;
        if (length) {
            int row = category();
            ground = sel ? tint[row] : can ? BUTTON : CARD;
            edge = sel && column == 1 ? CHOSEN_EDGE : sel ? edge_of[row] : can ? BUTTON_EDGE : BUTTON_OFF_EDGE;
        } else {
            hash = 0;
        }
        volatile u16 *p = fb + y * 800 + x;
        u32 now = ((hash * 31 + ground) * 31 + edge) * 31 + can + 1;
        if (keyed[n][i] == now && pressed[n][i] == marks(p, w, h))
            continue;
        keyed[n][i] = now;
        plain(fb + y * 800 + x, w, h, TOPBAR);
        if (length) {
            rounded(fb, x, y, w, h, ground, edge, 0);
            int shown = fits(s, length, 139, &width);
            ink = can ? C5(31, 31, 31) : C5(12, 12, 13);
            line_of(fb, s, shown, x + w / 2 - width / 2, 27, ground);
            ink = C5(31, 31, 31);
        }
        pressed[n][i] = marks(p, w, h);
    }
}

FAR static void label(u16 *fb, u32 s, int len, int cx, int y, int wide, u16 colour, u16 ground);

FAR static void page_text(u16 *fb, int n, int fresh);

/* the grid's title over the bar */
FAR static void grid_bar(u16 *fb, int n)
{
    bar(fb, BAR_ROWS - 1);
    mark(fb);
    if (R32(FONT) != 0x3546414c)
        return;
    static const char titles[4][13] = { "Change model", "Split", "Input", "Output" };
    int column = R8(KEYS_VIEW + 0x43), k = column >= SPLITS && column <= OUTPUTS ? column - SPLITS + 1 : 0, length = 0;
    while (titles[k][length])
        length++;
    line_of(fb, (u32)titles[k], length, 44, 27, TOPBAR);
    if (k)
        page_text(fb, n, 1);
}

static void place_models(void);

#define CATEGORY_ICONS 0x28189164u      /* eight pictures, 0x24 apart: +0xc x, +0x10 y */
#define MODEL_ARROWS 0x28188f9cu        /* the columns' scroll arrows and the chosen ones' marks, six pictures */
#define TYPE_ICONS 0x281893ecu

/* the model list's widgets where the shown layout has them: each is set when it is elsewhere. Before each of the list's
 * paints, and with the frames shown: the stock draws some names before the first paint */
FAR static void place_models(void)
{
    ((void (*)(void))0x2808ee39)();
    for (int i = 0; i < 8; i++) {
        int low = 25 + 39 * i, grid = GRID != 0;
        for (int k = 0; k < 4; k++) {
            u32 w = k == 0 ? MODELS + 0x30 * i : k == 1 ? CATEGORIES + 0x30 * i : k == 2 ? TYPES + 0x30 * i
                    : CATEGORY_ICONS + 0x24 * i;
            int kind = k < 3 ? TEXT : IMAGE;
            int x = k == 0 ? NAME_X : k == 1 ? (grid ? 39 : 50) : k == 2 ? 265 : grid ? 20 : 25, y = low;
            if (grid && k == 0)
                y = 100 + 27 * i;                   /* out of the bar, under cards */
            if (grid && (k == 1 || k == 3))
                y = 57 + 33 * i;
            if (grid && k == 2 && i < 4)
                x = 418 + 98 * i, y = 12;
            if (R32(w) && ((int)R32(w + X_AT[kind]) != x || (int)R32(w + X_AT[kind] + 4) != y)) { /* built, elsewhere */
                set(w, kind, (u32)x, y);
                u32 sf = R32(w + SURFACE_AT[kind]);
                if (w < sf && sf <= w + 0x400)
                    ((void (*)(u32))0x2808ee29)(sf);    /* drawn again: the layout may have changed since it last was */
            }
        }
    }
    ((void (*)(void))0x2808ee45)();
}

FAR static void wipes_nothing(u32 w);

/* the pills and cards of the columns drawn as boxes, from side first (the grid's model cards are drawn by model_grid) */
FAR static void model_pills(u16 *fb, int first)
{
    int grid = GRID != 0;
    for (int i = 0; i < 8; i++)
        for (int side = first; side < 3 - grid; side++) {
            int x, y, w, h;
            u16 e, col = model_ground(side, i, &e);
            if (!cell(side, i, &x, &y, &w, &h) || (grid && side == 1))      /* the grid's types: buttons */
                continue;
            /* the grid has no arrows: the joystick's column (categories, types) has its choice edged in purple */
            int column = R8(KEYS_VIEW + 0x43);
            if (grid && column >= SPLITS && column <= OUTPUTS)      /* the pickers draw themselves */
                continue;
            if (grid && col && side == column && R8((side ? TYPES : CATEGORIES) + 0x30 * i + 0x18) == BOLD)
                e = CHOSEN_EDGE;
            volatile u16 *p = fb + y * 800 + x;
            /* the list draws its category picture and its arrow on black: their corners tell */
            /* in the grid's bar, just filled, the chosen type's pill is drawn every time */
            int hole = col && side < 2 &&
                       (grid ? side == 1 || holes(p + 8 * 800 + 3, w - 6) || holes(p + (h - 9) * 800 + 3, w - 6)
                             : !p[4 * 800 + (side ? 189 : 219)] || (!side && !p[4 * 800 + 8]));
            for (int k = 2; grid && !side && !col && !hole && k < w - 2; k++)  /* a part of an old pill: */
                hole = p[2 * 800 + k] || p[(h - 3) * 800 + k];                  /* letters do not reach these rows */
            if (hole || p[18 * 800 + 3] != col || p[18 * 800] != e || p[2 * 800 + w / 2] != col)
                rounded(fb, x, y, w, h, col, e, !grid && side == 1 && col);
        }
}

/* the category column's pictures and names, those the stock marked to be drawn again: its paint does this only with
 * the joystick in that column, though it rewrites them (the rail scrolls back) on the way out of it */
FAR static void places(u16 *fb);
FAR static void label(u16 *fb, u32 s, int len, int cx, int y, int wide, u16 colour, u16 ground);

FAR static void paint_rail(u32 canvas)
{
    u32 pictures = KEYS_VIEW + 0x50c, names = KEYS_VIEW + 0xbd4;
    ((void (*)(void))0x2808ee39)();
    ((void (*)(u32, u32, u32))0x2808e7bd)(canvas, canvas, pictures);        /* cleared, */
    ((void (*)(u32, u32, u32))0x2808e22d)(canvas, canvas, names);
    ((void (*)(u32, u32, u32))0x2808e811)(canvas, canvas, pictures);        /* then drawn */
    ((void (*)(u32, u32, u32))0x2808e27d)(canvas, canvas, names);
    ((void (*)(void))0x2808ee45)();
}

/* ---- the input, output, split and merge settings as channel strips ------------------------------------------- */

#define INPUT_NAMES 0x28082e00u         /* the stock's names of the inputs and outputs, 0x40 apart, by the picker's */
#define OUTPUT_NAMES 0x28083240u        /* index (view +0x4f; 0 "None", where a path offers it) */
#define NAMES 0x281b8b5cu               /* the knobs' name widgets, 0x30 apart like their values' */
#define STRIP_Y 60
#define STRIP_H 416
#define MERGED 6                        /* strips() for the merge, which has no column */

#define LOW 240                         /* the strip's row from which the stock draws over it: watched in bands */
#define BAND 24
#define BANDS ((STRIP_H - LOW + BAND - 1) / BAND)
#define SLOW __attribute__((section(".far.data")))      /* in SDRAM: the fast memory is full */
static u32 drew SLOW = 0;                           /* a strip was drawn this time */
static u32 stripped[2][6] SLOW = { { 0 } };         /* each frame's strips: their value, */
static u32 strip_look[2][6] SLOW = { { 0 } };       /* what of them a value does not change, */
static u32 strip_up[2][6] SLOW = { { 0 } };         /* and their marks as we left them: above row LOW, */
static u32 strip_band[2][6][BANDS] SLOW = { { { 0 } } };        /* and each band below */
static u32 merging __attribute__((section(".data"))) = 0;                   /* the merge's strips are up */
static u32 merge_view __attribute__((section(".data"))) = 0;                /* Focus View as it was then, + 1 */
static u32 merge_clear __attribute__((section(".data"))) = 0;               /* frames still to be cleared */
static u32 row_sub __attribute__((section(".data"))) = 0;      /* page 0's second row: its sixth setting's */
static u32 row_extra __attribute__((section(".data"))) = 0;    /* page 0 has that row */
static u32 row_key[2] __attribute__((section(".data"))) = { 0 };    /* what joystick up / down stand for, held */

#define PAGE_BYTE 0x281852b6u           /* the knob panel's page, from 0 */
#define PAGE_LEFT 6                     /* its keys */
#define PAGE_RIGHT 7
#define NO_KNOB 63                      /* a knob no routine acts on */
#define STRIP_X(c) (3 + 131 * (c))
#define BAR_X 791                       /* the rows' bar, right of the sixth strip */

FAR static int pages_now(void)
{
    int w = (int)R32(MARKER + 0xc);
    return w >= 89 && w <= 400 ? (800 + w / 2) / w : 1;
}

#define REPAINT ((void (*)(int, int))0x2808a061)    /* the stock's keys ask for a paint with (1, 0) */

/* the knob panel's widgets marked to be drawn again: the stock draws them only when they change */
FAR static void panel_again(void)
{
    static const u32 sets[][4] = { { 0x281b899cu, 4, 0x24, IMAGE }, { 0x281b8accu, 3, 0x30, TEXT },
                                   { NAMES, 6, 0x30, TEXT }, { VALUES, 6, 0x30, TEXT }, { TOP_RECTS, 2, 0x1c, RECT },
                                   { SLIDERS, 6, 0x5c, SLIDER } };
    ((void (*)(void))0x2808ee39)();
    for (int k = 0; k < 6; k++)
        for (u32 i = 0; i < sets[k][1]; i++) {
            u32 w = sets[k][0] + sets[k][2] * i, surface = R32(w + SURFACE_AT[sets[k][3]]);
            if (w < surface && surface <= w + 0x400)
                ((void (*)(u32))0x2808ee29)(surface);
        }
    ((void (*)(void))0x2808ee45)();
}

/* the screen drawn whole from the next paint; down: from black, the strips having covered what the stock does not
 * paint over. A key routine then asks for the paint (REPAINT, as the stock's keys do); with a frame shown one is under
 * way, and the call, which takes a lock, is not made from there */
FAR static void repaint(int down)
{
    if (down) {
        merging = 0;
        plain((u16 *)FB0 + (STRIP_Y - 5) * 800, 800, 480 - STRIP_Y + 5, 0);             /* both frames, under the */
        plain((u16 *)(FB0 + FB_SIZE) + (STRIP_Y - 5) * 800, 800, 480 - STRIP_Y + 5, 0); /* header: as the installed */
        panel_again();                                                                  /* build blanks them */
    }
    R8(HOME_VIEW + 0x5f) = 1;                   /* the stock draws everything */
}

static int icon_of(int outputs, int i)
{
    if (!i)
        return ICON_NONE;
    if (outputs)
        return i == 1 ? ICON_OUTS : i <= 4 ? ICON_PATH : i == 5 ? ICON_JACK : i == 6 ? ICON_XLR : i <= 8 ? ICON_SEND
               : i == 9 ? ICON_DIGITAL : ICON_USB;
    return i == 1 ? ICON_MULTI : i == 2 ? ICON_GUITAR : i == 3 ? ICON_AUX : i == 4 ? ICON_VARIAX : i == 5 ? ICON_MAGS
           : i == 6 ? ICON_MIC : i <= 12 ? ICON_RETURN : i == 13 ? ICON_DIGITAL : i <= 16 ? ICON_USB : ICON_NONE;
}

static int root(int v);

/* drawing k (look_panel.py) at (x, y) in `colour` over `ground`; flip 1: mirrored, 2: upside down */
FAR static void art_draw(u16 *fb, int k, int x, int y, u16 colour, u16 ground, int flip)
{
    int w = art_w[k], h = art_h[k];
    const u8 *p = art + art_at[k];
    for (int at = 0; at < w * h;) {
        int b = *p++, run = (b >> 4) + 1, v = b & 15;
        if (!v) {
            at += run;
            continue;
        }
        u16 c = blend(ground, colour, v);
        for (; run--; at++) {
            int i = at % w, j = at / w;
            u16 *q = fb + (y + (flip & 2 ? h - 1 - j : j)) * 800 + x + (flip & 1 ? w - 1 - i : i);
            if (SHOWN(q))
                *q = c;
        }
    }
}

/* the text at s (len of it, or to its end or " (" if len < 0) in the small face, centred on cx, cut to wide */
FAR static void label(u16 *fb, u32 s, int len, int cx, int y, int wide, u16 colour, u16 ground)
{
    int width;
    if (R32(FONT) != 0x3546414c)
        return;
    if (len < 0)
        for (len = 0; len < 30 && R8(s + len) && !(R8(s + len) == ' ' && R8(s + len + 1) == '('); len++)
            ;
    lettering = (u32)name_font;
    len = fits(s, len, wide, &width);
    ink = colour;
    line_of(fb, s, len, cx - width / 2, y, ground);
    ink = C5(31, 31, 31);
    lettering = 0;
}

FAR static int holds(u32 s, const char *word)       /* word anywhere in the text at s */
{
    for (int k = 0; k < 30 && R8(s + k); k++) {
        int j = 0;
        while (word[j] && R8(s + k + j) == (u8)word[j])
            j++;
        if (!word[j])
            return 1;
    }
    return 0;
}

FAR static int says(u32 s, const char *word)        /* the text at s is word */
{
    int j = 0;
    while (word[j] && R8(s + j) == (u8)word[j])
        j++;
    return !word[j] && !R8(s + j);
}

#define KEEP 0xffffu                    /* slab()'s `under`: what is there already */

/* a rounded box of colour c with an edge `t` wide, smooth corners of radius r (one of look_panel.py's) over `under`.
 * The straight parts are rectangles; only the corners are mixed pixel by pixel */
FAR static void slab(u16 *fb, int x, int y, int w, int h, int r, int t, u16 c, u16 edge, u16 under)
{
    u16 *p = fb + y * 800 + x;
    const u8 *outer = corner_cover + corner_at[r], *inner = corner_cover + corner_at[r - t];
    for (int j = 0; j < r; j++) {
        u16 *top = p + j * 800, *bottom = p + (h - 1 - j) * 800;
        if (!SHOWN(top) && !SHOWN(bottom)) {
            outer += r;
            continue;
        }
        for (int i = 0; i < r; i++) {
            int a = *outer++;
            int in = !t ? 15 : i < t || j < t ? 0 : inner[(j - t) * (r - t) + i - t];
            if (!a && under == KEEP)
                continue;
            u16 over = !a ? 0 : in >= 15 ? c : !in ? edge : blend(edge, c, in);
            if (under != KEEP) {                    /* one colour for the four corners' pixel */
                over = !a ? under : a >= 15 ? over : blend(under, over, a);
                if (SHOWN(top))
                    top[i] = top[w - 1 - i] = over;
                if (SHOWN(bottom))
                    bottom[i] = bottom[w - 1 - i] = over;
                continue;
            }
            for (int q = 0; q < 4; q++) {
                u16 *at = (q & 2 ? bottom : top) + (q & 1 ? w - 1 - i : i);
                if (SHOWN(at))
                    *at = blend(*at, over, a);
            }
        }
    }
    for (int low = 0; low < 2; low++) {                 /* between the corners, along the top and the bottom */
        plain(p + (low ? h - t : 0) * 800 + r, w - 2 * r, t, edge);
        plain(p + (low ? h - r : t) * 800 + r, w - 2 * r, r - t, c);
    }
    p += r * 800;
    plain(p, t, h - 2 * r, edge);
    plain(p + t, w - 2 * t, h - 2 * r, c);
    plain(p + w - t, t, h - 2 * r, edge);
}

/* a round dot of radius r on what is there */
FAR static void disc(u16 *fb, int cx, int cy, int r, u16 c)
{
    slab(fb, cx - r, cy - r, 2 * r, 2 * r, r, 0, c, c, KEEP);
}

/* an arrow pointing up or down, 32 wide, centred on cx */
FAR static void chevron(u16 *fb, int cx, int y, int down, u16 c, u16 ground)
{
    art_draw(fb, ART_CHEVRON, cx - 16, y, c, ground, down ? 2 : 0);
}

/* where a pan or a route stands: a smooth half ring from left over the top to right, lit from the middle to the value
 * (0..256), and a needle */
FAR static void arc_of(u16 *fb, int cx, int cy, int value, u16 colour)
{
    int at = value / 4;                             /* 0..64 over the half turn */
    int n = 2 * at - 64, s = dial_sin[n < 0 ? -n : n], co = dial_sin[64 - (n < 0 ? -n : n)];    /* from the top */
    for (int j = -48; j < 4; j++)
        for (int i = -48; i < 48; i++) {
            int hx = 2 * i + 1, hy = 2 * j + 1, v = hx * hx + hy * hy;      /* in half pixels */
            if (v < 78 * 78 || v > 98 * 98)
                continue;
            int d = root(v / 4) * 2;                                        /* root() reaches 127 */
            d += (d + 1) * (d + 1) <= v;
            int a = (97 - d) * 8, b = (d - 79) * 8;
            a = a < b ? a : b;
            if (a <= 0)
                continue;
            u16 *q = fb + (cy + j) * 800 + cx + i;
            int ax = hx < 0 ? -hx : hx;
            int lit = (at < 30 || at > 34) && (n < 0) == (hx < 0) && hy < 0 && ax * co <= -hy * s;
            if (SHOWN(q))
                *q = blend(*q, lit ? colour : DARK, a > 15 ? 15 : a);
        }
    for (int r = 0; r <= 34; r += 2)
        disc(fb, cx + (n < 0 ? -r : r) * s / 16384, cy - r * co / 16384, 2, PALE);
    disc(fb, cx, cy, 7, PALE);
}

/* a switch: a pill, its round handle up and the pill lit when on */
FAR static void toggle(u16 *fb, int cx, int y, int on, u16 colour)
{
    u16 pill = on ? colour : DARK;
    slab(fb, cx - 23, y, 46, 96, 23, on ? 0 : 2, pill, on ? colour : MUTED, CARD);
    disc(fb, cx, y + (on ? 23 : 73), 17, on ? PALE : MUTED);
}

/* the value at v reads as a number with its unit ("100 ms"), not as a choice ("57 Dynamic") */
FAR static int measured(u32 v)
{
    int first = R8(v);
    if (!((first >= '0' && first <= '9') || first == '-' || first == '+' || first == '['))
        return 0;
    for (int k = 0; k < 20 && R8(v + k); k++)
        if (R8(v + k) == ' ') {
            int n = 0;
            while (R8(v + k + 1 + n) && n < 8)
                n++;
            return n <= 3;
        }
    return 1;
}

/* a fader at cx, its cap at the value (0..256) */
FAR static void fader(u16 *fb, int cx, int at, u16 colour)
{
    int y = 402 - 270 * at / 256;
    for (int k = 0; k <= 6; k++)
        plain(fb + (132 + 270 * k / 6) * 800 + cx - 26, 11, 2, C5(6, 7, 9));
    slab(fb, cx - 3, 129, 6, 277, 3, 0, DARK, DARK, CARD);
    slab(fb, cx - 3, y - 3, 6, 409 - y, 3, 0, colour, colour, DARK);
    slab(fb, cx - 23, y - 11, 46, 28, 8, 0, C5(0, 0, 1), C5(0, 0, 1), CARD);                /* the cap's shadow */
    slab(fb, cx - 23, y - 14, 46, 28, 8, 2, C5(9, 10, 13), C5(18, 19, 23), CARD);
    slab(fb, cx - 13, y - 2, 26, 4, 2, 0, PALE, PALE, C5(9, 10, 13));
}

enum { EMPTY, ARC, SWITCH, FADER, LIST };

/* the rows of strip c in frame n drawn over since we left it: bands, a bit each */
FAR static u32 damaged(const volatile u16 *p, int n, int c)
{
    u32 mask = 0;
    for (int b = 0; b < BANDS; b++) {
        int y = LOW + BAND * b, h = STRIP_H - y < BAND ? STRIP_H - y : BAND;
        if (strip_band[n][c][b] != watched(p + y * 800, h, 4))
            mask |= 1u << b;
    }
    return mask;
}

/* drawing kept to the bands from the first to the last of mask; with none, anywhere */
FAR static void clip_to(u16 *fb, u32 mask)
{
    int first = 0, end = BANDS;
    while (mask && !(mask >> first & 1))
        first++;
    while (mask && !(mask >> (end - 1) & 1))
        end--;
    int y = LOW + BAND * first - 4, under = LOW + BAND * end + 4;     /* the rows beside a band's watched ones */
    under = under < STRIP_H ? under : STRIP_H;
    clip_lo = mask ? (u32)(fb + (STRIP_Y + y) * 800) : 0;
    clip_span = mask ? (u32)(under - y) * 1600 : 0xffffffffu;
}

/* a strip as we leave it */
FAR static void remember(const volatile u16 *p, int n, int c)
{
    strip_up[n][c] = watched(p, LOW, 8);
    for (int b = 0; b < BANDS; b++) {
        int y = LOW + BAND * b, h = STRIP_H - y < BAND ? STRIP_H - y : BAND;
        strip_band[n][c][b] = watched(p + y * 800, h, 4);
    }
}

/* setting i (none if i < 0) as a strip in column at: its name, a fader, switch, arc or picker by what it is, its
 * value. Drawn again only where it must: whole for another setting, its lower part where the stock drew over that,
 * its control and value where only the value changed */
FAR static void strip(u16 *fb, int n, int i, int at_column)
{
    int x = STRIP_X(at_column), cx = x + 62;
    u32 slider = SLIDERS + 0x5c * i, name = NAMES + 0x30 * i, value = VALUES + 0x30 * i;
    u32 s = i < 0 ? 0 : R32(name), v = i < 0 ? 0 : R32(value);
    int there = i >= 0 && R8(slider + 0x3d) == 1 && R8(name + 0x2a) == 1 && s - 0x28000000 < 0x2000000 &&
                v - 0x28000000 < 0x2000000;
    int dim = there && (R32(name + 0x1c) >> 16 & 255) < 0x90, at = 0, kind = EMPTY, on = 0;
    u32 look = 5381, hash = 0;
    u16 colour = MUTED;
    if (there) {
        at = q8(R32(slider + 0x30));
        at = at < 0 ? 0 : at > 256 ? 256 : at;
        for (int k = 0; k < 20 && R8(s + k); k++)
            look = look * 33 + R8(s + k);
        for (int k = 0; k < 20 && R8(v + k); k++)
            hash = hash * 33 + R8(v + k);
        hash = hash * 31 + (u32)at;
        on = says(v, "On") || holds(v, "Invert");
        int list = holds(s, "In-Z") || holds(s, "Pad");     /* choices, though some read as numbers or On / Off */
        kind = !list && (holds(s, "Pan") || holds(s, "Balance") || holds(s, "Route")) ? ARC
               : !list && (on || says(v, "Off") || says(v, "Normal")) ? SWITCH : !list && measured(v) ? FADER : LIST;
        if (!dim)
            colour = R8(s) == 'B' && R8(s + 1) == ' ' ? SECOND : says(s, "Level") ? PALE : CHOSEN_EDGE;
    }
    look = (look * 31 + (u32)kind) * 31 + (u32)dim * 2 + 1;
    volatile u16 *p = fb + STRIP_Y * 800 + x;
    int whole = strip_look[n][at_column] != look || strip_up[n][at_column] != watched(p, LOW, 8);
    u32 mask = whole ? 0 : damaged(p, n, at_column);
    int low = whole || mask, changed = whole || stripped[n][at_column] != hash;
    if (!low && !changed)
        return;
    drew = 1;
    strip_look[n][at_column] = look, stripped[n][at_column] = hash;
    if (low) {                                              /* the card: all of it, or where the stock drew */
        clip_to(fb, mask);
        slab(fb, x, STRIP_Y, 124, STRIP_H, 10, 0, CARD, CARD, 0);
    }
    if (there) {
        if (whole) {
            int split = 0;
            while (split < 20 && R8(s + split) && R8(s + split) != '\n')
                split++;
            if (R8(s + split) == '\n') {                    /* a two-line name */
                label(fb, s, split, cx, 74, 116, dim ? MUTED : PALE, CARD);
                label(fb, s + split + 1, -1, cx, 95, 116, dim ? MUTED : PALE, CARD);
            } else {
                label(fb, s, -1, cx, 78, 116, dim ? MUTED : PALE, CARD);
            }
        }
        if (changed) {                                      /* the control from nothing, wherever it lies */
            clip_to(fb, 0);
            if (!whole && kind == FADER)
                plain(fb + 116 * 800 + cx - 27, 54, 306, CARD);
            if (!whole && kind == ARC)
                plain(fb + 196 * 800 + cx - 52, 104, 90, CARD);
            if (!whole && kind == SWITCH)
                plain(fb + 164 * 800 + cx - 56, 112, 172, CARD);
        }
        if (kind == ARC) {
            arc_of(fb, cx, 250, at, colour);
            int route = holds(s, "Route");
            label(fb, (u32)(route ? "A" : "L"), 1, cx - 46, 272, 30, MUTED, CARD);
            label(fb, (u32)(route ? "B" : "R"), 1, cx + 46, 272, 30, MUTED, CARD);
        } else if (kind == SWITCH) {
            int polarity = holds(s, "Polarity");
            label(fb, (u32)(polarity ? "Invert" : "On"), -1, cx, 176, 110, on ? colour : MUTED, CARD);
            toggle(fb, cx, 200, on, colour);
            label(fb, (u32)(polarity ? "Normal" : "Off"), -1, cx, 322, 110, on ? MUTED : colour, CARD);
        } else if (kind == FADER) {
            fader(fb, cx, at, colour);
        } else {
            chevron(fb, cx, 186, 0, MUTED, CARD);
            slab(fb, cx - 52, 216, 104, 80, 8, 2, DARK, colour, CARD);
            art_draw(fb, holds(s, "In") ? ART_GUITAR : ART_JACK, cx - SMALL_PX / 2, 228, colour, DARK, 0);
            label(fb, v, -1, cx, 276, 96, PALE, DARK);
            chevron(fb, cx, 312, 1, MUTED, CARD);
        }
        slab(fb, x + 10, 426, 104, 36, 8, 0, DARK, DARK, CARD);
        label(fb, v, -1, cx, 444, 100, colour, DARK);
    }
    clip_to(fb, 0);
    remember(p, n, at_column);
}

/* the first strip, like the others: what the block is, the one before and after, changed by the first knob. The merge
 * has the one kind */
FAR static void kind_strip(u16 *fb, int n, int column)
{
    int x = STRIP_X(0), cx = x + 62, k = 0, count = 0, at = 0;
    u32 names = 0, s = 0, before = 0, after = 0;
    if (column == MERGED) {
        s = (u32)"Mixer";
    } else if (column == SPLITS) {
        for (int i = 0; i < 4; i++) {
            u32 w = MODELS + 0x30 * i, t = R32(w);
            if (R8(w + 0x2a) != 1 || t - 0x28000000 >= 0x2000000)
                continue;
            count++;
            if (R8(w + 0x18) == BOLD)
                k = i, s = t;
        }
        at = k + 1;
        for (int d = -1; d <= 1; d += 2) {
            u32 w = MODELS + 0x30 * (k + d), t = k + d >= 0 && k + d < count ? R32(w) : 0;
            *(d < 0 ? &before : &after) = t;
        }
    } else {
        int outputs = column == OUTPUTS, last = outputs ? 12 : 16;
        k = R8(KEYS_VIEW + 0x4f);
        names = outputs ? OUTPUT_NAMES : INPUT_NAMES;
        if (k <= 17)
            s = names + 0x40 * k;
        at = k, count = last;
        before = k > 1 && k <= last ? names + 0x40 * (k - 1) : 0;
        after = k < last ? names + 0x40 * (k + 1) : 0;
    }
    u32 hash = 5381;
    for (int i = 0; s && i < 20 && R8(s + i); i++)
        hash = hash * 33 + R8(s + i);
    hash = (hash * 31 + (u32)k) * 31 + (u32)column + 7;
    volatile u16 *p = fb + STRIP_Y * 800 + x;
    int whole = strip_look[n][0] != hash || strip_up[n][0] != watched(p, LOW, 8);
    u32 mask = whole ? 0 : damaged(p, n, 0);
    if (!whole && !mask)
        return;
    drew = 1;
    strip_look[n][0] = hash;
    clip_to(fb, mask);
    slab(fb, x, STRIP_Y, 124, STRIP_H, 10, 0, CARD, CARD, 0);
    label(fb, (u32)(column == SPLITS ? "Split" : column == INPUTS ? "Source" : column == OUTPUTS ? "Output" : "Merge"),
          -1, cx, 78, 116, PALE, CARD);
    u32 skip = column == SPLITS ? 6 : 0;            /* "Split ..." */
    if (column != MERGED) {
        chevron(fb, cx, 104, 0, MUTED, CARD);
        chevron(fb, cx, 394, 1, MUTED, CARD);
    }
    if (before)
        label(fb, before + skip, -1, cx, 142, 112, MUTED, CARD);
    slab(fb, x + 6, 160, 112, 196, 8, 2, DARK, CHOSEN_EDGE, CARD);
    if (column == MERGED || (s && column == SPLITS)) {
        int shape = column == MERGED ? 0 : k, flip = column == MERGED;
        art_draw(fb, ART_SPLIT + 2 * shape, cx - SPLIT_W / 2, 196, CHOSEN_EDGE, DARK, flip);
        art_draw(fb, ART_SPLIT + 2 * shape + 1, cx - SPLIT_W / 2, 196, SECOND, DARK, flip);
        label(fb, s + skip, -1, cx, 318, 106, PALE, DARK);
    } else if (s) {
        art_draw(fb, icon_of(column == OUTPUTS, k), cx - ICON_PX / 2, 212, CHOSEN_EDGE, DARK, 0);
        label(fb, s, -1, cx, 318, 106, PALE, DARK);
    }
    if (after)
        label(fb, after + skip, -1, cx, 376, 112, MUTED, CARD);
    if (at && count) {
        char t[8] = { 0 };
        int j = 0;
        if (at >= 10)
            t[j++] = (char)('0' + at / 10);
        t[j++] = (char)('0' + at % 10);
        t[j++] = ' ', t[j++] = '/', t[j++] = ' ';
        if (count >= 10)
            t[j++] = (char)('0' + count / 10);
        t[j++] = (char)('0' + count % 10);
        slab(fb, x + 10, 426, 104, 36, 8, 0, DARK, DARK, CARD);
        label(fb, (u32)t, j, cx, 444, 100, CHOSEN_EDGE, DARK);
    }
    clip_to(fb, 0);
    remember(p, n, 0);
}

static u32 page_shown[2] __attribute__((section(".data"))) = { 0 };    /* the page and pages in each title */

/* "Page n of m" at the right of a picker's title: with the title (fresh), and again when the page is another */
FAR static void page_text(u16 *fb, int n, int fresh)
{
    int pages = pages_now(), at = R8(PAGE_BYTE);
    u32 now = (u32)(at * 16 + pages);
    if (R32(FONT) != 0x3546414c || (!fresh && page_shown[n] == now))
        return;
    page_shown[n] = now;
    plain(fb + 14 * 800 + 686, 108, 27, TOPBAR);
    if (pages > 1 && at < pages) {
        char page[] = "Page 1 of 2";
        page[5] = (char)('1' + at);
        page[10] = (char)('0' + pages);
        label(fb, (u32)page, 11, 740, 27, 100, MUTED, TOPBAR);
    }
}

/* more rows above or below: arrows, and a track with a thumb at row r of `rows` */
FAR static void rows_bar(u16 *fb, int r, int rows)
{
    art_draw(fb, ART_TRIANGLE, BAR_X - 7, 68, r > 0 ? CHOSEN_EDGE : MUTED, 0, 0);
    art_draw(fb, ART_TRIANGLE, BAR_X - 7, 460, r < rows - 1 ? CHOSEN_EDGE : MUTED, 0, 2);
    int tall = 366 / rows;
    slab(fb, BAR_X - 3, 85, 6, 366, 3, 0, C5(3, 4, 5), 0, 0);
    slab(fb, BAR_X - 3, 85 + tall * r, 6, tall, 3, 0, CHOSEN_EDGE, 0, C5(3, 4, 5));
}

/* what the strips are laid out from: the page and each setting's presence and name (a value's change comes with a paint
 * of its own) */
FAR static u32 panel_now(void)
{
    u32 hash = R8(PAGE_BYTE) + 1;
    for (int i = 0; i < 6; i++) {
        u32 w = R32(NAMES + 0x30 * i);
        hash = hash * 33 + R8(SLIDERS + 0x5c * i + 0x3d);
        for (int k = 0; w - 0x28000000 < 0x2000000 && k < 20 && R8(w + k); k++)
            hash = hash * 33 + R8(w + k);
    }
    return hash;
}

FAR static void strips_once(u16 *fb, int n, int column, int fresh);

/* the strips, drawn again if the panel changed under them: a page turn comes from another task while they are drawn,
 * and no paint may follow it */
FAR static void strips(u16 *fb, int n, int column, int fresh)
{
    for (int k = 0; k < 3; k++) {
        u32 before = panel_now();
        strips_once(fb, n, column, fresh && !k);
        if (panel_now() == before)
            break;
    }
}

/* the strips over frame n for the picker of column 3, 4 or 5, or the merge; fresh: from a cleared screen. Six a row:
 * the type, then the page's settings (a sixth setting of the first page alone on a second row), a page a row after */
FAR static void strips_once(u16 *fb, int n, int column, int fresh)
{
    if (R32(FONT) != 0x3546414c)
        return;
    if (fresh) {
        plain(fb + (STRIP_Y - 5) * 800, 800, 5, 0);   /* the strips and the gaps cover the rest */
        for (int i = 0; i < 6; i++)
            strip_look[n][i] = 0;
    }
    drew = 0;
    int page = R8(PAGE_BYTE), pages = pages_now();
    if (!page) {
        row_extra = R8(SLIDERS + 0x5c * 5 + 0x3d) == 1;
        if (!row_extra)
            row_sub = 0;
    }
    int first = !page && !row_sub;
    if (first)
        kind_strip(fb, n, column);
    for (int c = first; c < 6; c++)
        strip(fb, n, first ? c - 1 : page ? c : c ? -1 : 5, c);
    if (!fresh && !drew)                    /* nothing of the stock's showed: what lies between the strips stands */
        return;
    for (int i = 0; i <= 6; i++) {          /* between the strips, where the stock's names and line show through */
        int x = i ? STRIP_X(i) - 7 : 0;
        plain(fb + STRIP_Y * 800 + x, !i ? 3 : i < 6 ? 7 : 800 - x, 480 - STRIP_Y, 0);
    }
    plain(fb + (STRIP_Y + STRIP_H) * 800, 800, 480 - STRIP_Y - STRIP_H, 0);
    int rows = pages + (int)row_extra, r = page ? page + (int)row_extra : (int)row_sub;
    if (rows > 1 && r < rows)
        rows_bar(fb, r, rows);
}

/* the merge is the block chosen: the knob panel's title says so */
FAR static int merge_chosen(void)
{
    for (int i = 0; i < 3; i++) {
        u32 s = R32(TITLE_TEXTS + 0x30 * i);
        if (s - 0x28000000 < 0x2000000 && says(s, "Merge"))
            return 1;
    }
    return 0;
}

/* in front of the UI event post (every event passes, from whichever task: only this state and the event itself). While
 * strips are up: on the first row the first knob turns the type (as the joystick's ring does; the merge has one) and
 * knob k + 1 is setting k; on the first page's second row knob 1 is setting 5. Joystick up / down go a row: within the
 * first page at once, else as the panel's page keys. Left and right have nothing to do */
FAR __attribute__((used)) static void moved(volatile u8 *event)
{
    int kind = event[0], code = event[1], column;
    volatile u32 *value = (volatile u32 *)(event + 4);
    if (kind != 1 && kind != 2)
        return;
    if (kind == 1)
        slid = 0;                                   /* the listener after takes it, or no one */
    if (kind == 1 && (code == 2 || code == 19))
        row_sub = 0;                                /* opened or left: the first row next */
    if (!GRID)
        return;
    if (R32(MODELS_NODE) & 1) {
        column = R8(KEYS_VIEW + 0x43);
        if (column < SPLITS || column > OUTPUTS)
            return;
    } else if (merging && R32(HOME_VIEW) == 1 && merge_chosen()) {
        column = MERGED;
    } else {
        return;
    }
    int page = R8(PAGE_BYTE);
    if (!page) {
        row_extra = R8(SLIDERS + 0x5c * 5 + 0x3d) == 1;
        if (!row_extra)
            row_sub = 0;
    }
    if (kind == 2) {
        if (code == 7) {
            if (column == MERGED)
                event[1] = NO_KNOB;                 /* else it would move over the home screen's blocks */
            else
                row_sub = 0;                        /* another type: from its first row */
        } else if (code < 6 && !page) {
            event[1] = (u8)(row_sub ? code ? NO_KNOB : 5 : code ? code - 1 : column == MERGED ? NO_KNOB : 7);
        }
    } else if (code >= 12 && code <= 17) {
        if (page)
            return;
        int to = row_sub ? code == 12 ? 17 : 0 : code > 12 ? code - 1 : 0;
        if (to)
            event[1] = (u8)to;
        else
            *value = 0;
    } else if (code == LEFT || code == RIGHT) {
        *value = 0;
    } else if (code == UP || code == DOWN) {
        int down = code == DOWN;
        if (*value == 1) {
            int to = 0;
            if (!down) {
                if (page)
                    to = PAGE_LEFT, row_sub = page == 1 && row_extra;
                else if (row_sub)
                    row_sub = 0, slid = 1;
            } else if (!page && !row_sub && row_extra) {
                row_sub = 1, slid = 1;
            } else if (page + 1 < pages_now()) {
                to = PAGE_RIGHT, row_sub = 0;
            }
            row_key[down] = (u32)to;
        }
        if (row_key[down])
            event[1] = (u8)row_key[down];           /* its release too */
        else
            *value = 0;
    }
}

static volatile u8 *focus_byte(void)
{
    u32 settings = R32(VA + 152);
    return settings ? (volatile u8 *)(settings + 2) : 0;
}

/* in place of the home view's key routine: a joystick press on the merge puts its strips up; another key takes them
 * down (Home too, in draw: the installed build turns it into Focus View before it gets here) */
FAR __attribute__((used)) static void lp_hkeys(u32 event, u32 view)
{
    u32 settings = R32(VA + 152);
    int key = R8(event + 1), posted = settings && (R8(settings + 3) & 2);
    if (slid) {                                 /* the rows moved: only drawn again */
        slid = 0;
        REPAINT(1, 0);
        return;
    }
    if (GRID && R32(event + 4) == 1 && !posted) {
        if (merging) {
            if (key == 19)
                return;
            repaint(1);
            REPAINT(1, 0);
            if (key == 2) {                     /* Home only leaves: Focus View stays as it was */
                volatile u8 *focus = focus_byte();
                if (merge_view && focus)
                    *focus = (u8)(merge_view - 1);
                return;
            }
        } else if (key == 19 && merge_chosen()) {
            volatile u8 *focus = focus_byte();
            merging = 1, merge_clear = 3;
            merge_view = focus ? *focus + 1u : 0;
            repaint(0);
            REPAINT(1, 0);                      /* nothing else changes: ask, so the strips show now */
            return;
        }
    }
    send(HOME_KEYS_STOCK, event, view, key, 1);
}



/* the model list's paint, its widgets placed first, then its cards and pictures (or the title bar and the grid) */
FAR __attribute__((used)) static u32 lp_models(u32 frame, u32 b, u32 c, u32 d)
{
    place_models();
    wipes_nothing(MODEL_ARROWS + 0x24);         /* the lower scroll arrows, which would lie on the panel's top line */
    wipes_nothing(MODEL_ARROWS + 5 * 0x24);
    u32 result = ((u32 (*)(u32, u32, u32, u32))R32(VA + 80))(frame, b, c, d);
    if (frame != FB0 && frame != FB0 + FB_SIZE)
        return result;
    u16 *fb = (u16 *)frame;
    int grid = GRID != 0;
    int column = R8(KEYS_VIEW + 0x43), picking = column >= SPLITS && column <= OUTPUTS;
    if (grid && column && !picking)
        paint_rail(frame);
    colours();
    if (grid)
        plain(fb, 800, BAR_ROWS - 1, TOPBAR);
    model_pills(fb, 0);
    if (grid) {
        grid_bar(fb, frame != FB0);
        if (!picking)
            type_buttons(fb, frame != FB0);
        model_grid(fb, frame != FB0);
        if (picking)
            strips(fb, frame != FB0, column, 1);
        else
            places(fb);
        plain(fb + 54 * 800, 800, 2, 0);        /* and the ends of the stock's lines above the cards */
    }
    else
        model_pictures(fb);
    return result;
}

/* a picture drawn as hidden still erases its place: shrink that to the frame's corner pixel */
FAR static void wipes_nothing(u32 w)
{
    u32 s = R32(w + 0x20);
    if (w < s && s <= w + 0x400)
        for (int i = 0; i < 8; i++)
            R32(s + 4 * i) = (i & 3) < 2 ? 1 : (i & 3) == 2 ? 0 : 479;
}

/* the preset list's paint, then its cards */
FAR __attribute__((used)) static u32 lp_presets(u32 frame, u32 b, u32 c, u32 d)
{
    /* the pictures not drawn still erase their places, over rail and cards: shrink that to the frame's corner pixel */
    for (u32 w = PL_ICONS; w <= PL_ARROW; w += w == PL_ICONS + 7 * 0x24 ? PL_ARROW - w : 0x24)
        wipes_nothing(w);
    u32 result = ((u32 (*)(u32, u32, u32, u32))R32(VA + 64))(frame, b, c, d);
    if (frame != FB0 && frame != FB0 + FB_SIZE)
        return result;
    volatile u16 *top = (u16 *)frame;
    /* the title's picture and texts are drawn on black over the header: two rows through them and a corner tell */
    if (!top[2 * 800 + 4] || holes(top + 12 * 800, 800) || holes(top + 28 * 800, 800))
        bar((u16 *)frame, PL_BAR);
    for (int i = 0; i < 8; i++) {
        row_card((u16 *)frame, 0, i);
        row_card((u16 *)frame, 1, i);
    }
    return result;
}

/* in place of the preset list's show / hide handler, which it calls. The title goes back to the panel before a hide;
 * as the list shows, its widgets are placed and the title moves up */
FAR __attribute__((used)) static u32 lp_pl(u32 event, u32 shown, u32 view)
{
    if (!event && !shown && PL_ON) {
        PL_ON = 0;
        replace();
    }
    if (!event && shown)                        /* first: the stock handler draws the lines as it shows the list */
        place_presets();
    u32 result = ((u32 (*)(u32, u32, u32))R32(VA + 100))(event, shown, view);
    if (!event && shown) {
        PL_ON = 1;
        replace();
    }
    return result;
}

#define METER_SCALE 0x281b9518u         /* the level meter's scale, a picture beside the knobs' title */
#define BUTTONS 0x281b8e28u             /* the six button picture widgets, 0x24 apart: +0xc x, +0x10 y, +0x14 w,
                                         * +0x18 h, +0x1c anchor, +0x1d shown, +0x20 surface (+0x24 to be drawn) */
#define GREY(l) ((u16)((l) << 10 | (l) << 5 | ((l) < 30 ? (l) + 2 : 31)))  /* no pure grey but white, none of the dial's */
#define BORDER ((u16)(6 << 10 | 6 << 5 | 8))

/* the four corners of the w x h box at p rounded (radius 9): the pixels outside become c, only the black ones if
 * `black` */
FAR static void corners(u16 *p, int w, int h, u16 c, int black)
{
    for (int j = 0; j < 9; j++)
        for (int i = 0; i < 9; i++) {
            int cx = 17 - 2 * i, cy = 17 - 2 * j;
            if (cx * cx + cy * cy <= 324)
                continue;
            for (int q = 0; q < 4; q++) {
                volatile u16 *at = p + (q & 2 ? h - 1 - j : j) * 800 + (q & 1 ? w - 1 - i : i);
                if (!black || !*at)
                    *at = c;
            }
        }
}

/* the button just drawn at (x, y) made a card. Doing it again changes nothing: it changes pure greys only */
static void card(u16 *fb, int x, int y)
{
    u16 side = fb[(y + 40) * 800 + x + 2];
    int ground = side & 31;                             /* 9 on a button that can be pressed, 4 on a dimmed one */
    int on = ground > 6;
    if (!ground && side)                                /* a coloured one (OK is green): its corners only */
        corners(fb + y * 800 + x, 128, 85, 0, 0);
    if (!ground || ground > 12)
        return;                                         /* not the stock's button (drawn over, or a card already) */
    for (int j = 0; j < 85; j++) {
        volatile u16 *p = fb + (y + j) * 800 + x;
        int base = on ? 5 - j / 43 : 3;
        for (int i = 0; i < 128; i++) {
            int v = p[i] & 31;
            if (p[i] == (v << 10 | v << 5 | v)) {
                int level = v >= ground ? base + (v - ground) * (31 - base) / (31 - ground) : base * v / ground;
                p[i] = GREY(level);
            }
            int cx = i < 8 ? 8 - i : i - 119, cy = j < 8 ? 8 - j : j - 76;
            if (cx > 0 && cy > 0) {                     /* a corner: radius 8 */
                int d2 = (2 * cx - 1) * (2 * cx - 1) + (2 * cy - 1) * (2 * cy - 1);
                if (d2 > 256)
                    p[i] = 0;
                else if (d2 > 188)
                    p[i] = BORDER;
            } else if (!i || !j || i == 127 || j == 84) {
                p[i] = BORDER;
            }
        }
    }
}

__attribute__((naked, used)) static void stock_picture(u32 canvas, u32 clip, u32 w)
{
    __asm__("push {r4, r5, r6, lr}\n mov r4, r2\n sub sp, #0x18\n mov r5, r0\n ldr.w pc, 1f\n .p2align 2\n"
            " 1: .word 0x2808e575\n");
}

#define SOFT C5(9, 9, 11)               /* the signal paths' colour (recolour's 0x4a4e59) */

/* a path corner picture just drawn: its greys to the lines' colour (the stock's line grey, 16, becomes SOFT). Doing it
 * again changes nothing that shows */
FAR static void soften(u16 *fb, u32 w)      /* a few small pictures a paint: slow memory will do */
{
    int a = R8(w + 0x1c), wide = (int)R32(w + 0x14), high = (int)R32(w + 0x18);
    int x = (int)R32(w + 0xc) - a % 3 * wide / 2, y = (int)R32(w + 0x10) - a / 3 * high / 2;
    if (a > 8 || wide > 16 || high > 16 || x < 0 || x > 800 - wide || y < 0 || y > 480 - high)
        return;
    for (int j = 0; j < high; j++) {
        u16 *p = fb + (y + j) * 800 + x;
        for (int i = 0; i < wide; i++) {
            int v = p[i] & 31;
            if (v && p[i] == (v << 10 | v << 5 | v)) {
                int to = v > 16 ? 16 : v;
                p[i] = (u16)C5(to * 9 / 16, to * 9 / 16, to * 11 / 16);
            }
        }
    }
}

/* move mode, each lifted block: the rows its picture leaves black under it where a line runs on both sides; its
 * outline's sides; its corners in the title bar's rows */
static void bridge(u16 *fb)
{
    for (u32 w = HOME_VIEW + 0x64; w < HOME_VIEW + 0x64 + 32 * 0x4c; w += 0x4c) {
        if (R8(w + 0x1d) != 1 || R32(w + 0x14) != 52 || R32(w + 0x18) != 68)
            continue;
        int x = (int)R32(w + 0xc) - 26, y = (int)R32(w + 0x10);
        if (x < 1 || x > 800 - 53 || y < 40 || y > 300 - 34)
            continue;
        u16 white = fb[(y - 28) * 800 + x];                     /* the left side, just under the top corner */
        for (int j = y - 27; white && j <= y + 19; j++) {      /* the sides, then the lower curve's pixels */
            static const u8 curve[7][4] = { { 25, 31, 31, 25 }, { 17, 31, 31, 17 }, { 12, 27, 27, 14 }, { 4, 16, 16, 6 },
                                            { 0, 15, 16, 0 }, { 0, 12, 14, 0 }, { 0, 3, 6, 0 } };
            u16 *p = fb + j * 800 + x;
            for (int i = 0; i < 4; i++) {                       /* columns 0, 1, 50, 51 */
                int v = j < y + 13 ? 31 : curve[j - y - 13][i];
                u16 *at = p + (i < 2 ? i : 48 + i);
                if (v && (!*at || *at == SOFT))
                    *at = (u16)(v << 10 | v << 5 | v);
            }
        }
        for (int j = y - 34; j < 58; j++) {                     /* in the title bar: black in from each edge */
            u16 *p = fb + j * 800 + x;
            for (int i = 0; i < 12 && !p[i]; i++)
                p[i] = p[-1];
            for (int i = 51; i > 39 && !p[i]; i--)
                p[i] = p[52];
        }
        for (int j = y + 24; j < y + 34; j++) {
            u16 *p = fb + j * 800 + x;
            if (p[-1] == SOFT && p[52] == SOFT)
                for (int i = 0; i < 52; i++)
                    if (!p[i])
                        p[i] = SOFT;
        }
    }
}

/* the stock picture widget's drawing, then the card if it drew a button; the preset list's folders and setlist arrow
 * are drawn as hidden widgets (the stock then only passes on their cleared area) */
__attribute__((used)) static void lp_picture(u32 canvas, u32 clip, u32 w)
{
    if (w == METER_SCALE && ML_ON)      /* the panel's level meter has no place over the model list's dials */
        return;
    /* as a grid the model list's arrows and type pictures have no place */
    if (w - PL_ICONS < 8 * 0x24 || w == PL_ARROW || w == GEQ_RACK || w == MODEL_ARROWS + 0x24 ||
        w == MODEL_ARROWS + 5 * 0x24 ||
        (GRID && (w - MODEL_ARROWS < 6 * 0x24 || w - TYPE_ICONS < 8 * 0x24))) {
        u8 shown = R8(w + 0x1d);
        R8(w + 0x1d) = 0;
        stock_picture(canvas, clip, w);
        R8(w + 0x1d) = shown;
        return;
    }
    int button = w - BUTTONS < 6 * 0x24 && R32(w + 0x14) == 128 && R32(w + 0x18) == 85 && R8(w + 0x1d) == 1 &&
                 R8(w + 0x1c) == 1 && R32(w + 0x20) && R8(R32(w + 0x20) + 0x24) == 1;
    stock_picture(canvas, clip, w);
    if (w - HOME_VIEW < HOME_SIZE && R32(w) - 563 < 6)          /* the six corner pictures */
        soften((u16 *)canvas, w);
    if (button) {
        int x = (int)R32(w + 0xc) - 64, y = (int)R32(w + 0x10);
        if (x >= 0 && x <= 800 - 128 && y >= 0 && y <= 480 - 85)
            card((u16 *)canvas, x, y);
    }
}

static u16 blend(u16 under, u16 over, int a)    /* a 0..15 */
{
    if (a >= 15)                                /* most pixels: no arithmetic */
        return over;
    u32 out = 0;
    for (int sh = 0; sh <= 10; sh += 5) {
        int u = under >> sh & 31, o = over >> sh & 31;
        out |= (u32)((u * (15 - a) + o * a + 7) / 15) << sh;
    }
    return (u16)out;
}

static int root(int v)
{
    int r = 0;
    for (int b = 64; b; b >>= 1)
        if ((r + b) * (r + b) <= v)
            r += b;
    return r;
}

/* sine of a (256 a turn) in 1/16384, from the quarter table */
static int sine(int a)
{
    int q = a & 127;
    int v = dial_sin[q > 64 ? 128 - q : q];
    return a & 128 ? -v : v;
}

/* the value 0..255 as the pointer's place, 0..192 of 256 a turn */
static int place(int value) { return (value * 192 + 127) / 255; }

/* the dial's quarter at (qx, qy) from the centre */
static u16 quarter(int qx, int qy) { return dial_q[qy * (DIAL / 2) + qx]; }

/* rows first..last of one dial into the frame at (x, y): value 0..255 along the 270 degrees from bottom left clockwise.
 * erase: black instead, only where the frame still holds this dial's pixel (what the stock drew since stays) */
static void dial(u16 *fb, int x, int y, int value, u16 colour, int first, int last, int erase)
{
    int end = place(value);
    int sx = sine(96 + 64 + end), sy = sine(96 + end);      /* from 135 degrees past three o'clock, y down */
    for (int j = first; j <= last; j++) {
        u32 line[DIAL / 2];                     /* a row built in fast memory, stored a word (two pixels) at a time */
        u16 *p = (u16 *)line;
        int low = j >= DIAL / 2, qy = low ? j - DIAL / 2 : DIAL / 2 - 1 - j;
        int py = 2 * j + 1 - DIAL;              /* half pixels from the centre */
        for (int i = 0; i < DIAL; i++) {
            int right = i >= DIAL / 2, qx = right ? i - DIAL / 2 : DIAL / 2 - 1 - i;
            u16 q = quarter(qx, qy), c = 0;
            int ring = q & 15, disc = q >> 4 & 15;
            if (ring) {
                int a = q >> 8 & 127;           /* 0..64 from straight down or up towards the side */
                /* the angle clockwise from bottom left */
                int ang = low ? (right ? 224 - a : a - 32) : (right ? 96 + a : 96 - a);
                if (ang >= 0 && ang <= 192)
                    c = blend(0, end && ang <= end ? colour : DIAL_TRACK, ring);   /* nothing lit at zero */
            } else if (disc) {
                c = blend(0, q & 0x8000 ? DIAL_RIM : dial_face[j][i & 1], disc);
                int wide = ((2 * qx + 1) * DIAL_ASPECT + 128) >> 8, px = right ? wide : -wide;
                int t = (px * sx + py * sy) >> 14;      /* along the pointer, half pixels */
                t = t < 2 * DIAL_FROM ? 2 * DIAL_FROM : t > 2 * DIAL_LEN ? 2 * DIAL_LEN : t;
                int ex = px - (t * sx >> 14), ey = py - (t * sy >> 14);
                int d2 = ex * ex + ey * ey;
                if (d2 < 36) {
                    int cover = (5 - root(d2)) * 8 + 7;
                    c = blend(c, DIAL_INK, cover > 15 ? 15 : cover);
                }
            }
            p[i] = c;
        }
        volatile u32 *to = (volatile u32 *)(fb + (y + j) * 800 + x);    /* x is even */
        if (erase) {
            volatile u16 *at = (volatile u16 *)to;
            for (int i = 0; i < DIAL; i++)
                if (p[i] && at[i] == p[i])
                    at[i] = 0;
            continue;
        }
        for (int i = 0; i < DIAL / 2; i++)
            to[i] = line[i];
    }
}

/* the slider's value, a float 0..1, as 0..255 (in integers: no soft-float routines here) */
static int scale(u32 bits)
{
    if (bits >> 31)
        return 0;
    u32 e = bits >> 23;
    if (e >= 127)
        return 255;
    u32 shift = 150 - e;                        /* 24 and up */
    if (shift > 31)
        return 0;
    return (int)((((bits & 0x7fffff) | 0x800000) * 255 + (1u << (shift - 1))) >> shift);
}

/* a few pixels of dial i's box, mixed, away from the stock slider's track: the ring left, right and top, two inside */
static u32 probe(const u16 *fb, int i)
{
    const u16 *p = fb + DIAL_Y * 800 + DIAL_X(i);
    int mid = DIAL / 2 * 800;
    u32 h = p[mid + 4];
    h = h * 31 + p[mid + DIAL - 5];
    h = h * 31 + p[2 * 800 + DIAL / 2];
    h = h * 31 + p[mid + 12];
    return h * 31 + p[mid + 800 + DIAL - 13];
}

/* the track's own pixels: a change there alone means the stock slider painted */
static u32 probe_track(const u16 *fb, int i)
{
    const u16 *p = fb + (SLIDER_Y + 1) * 800 + DIAL_X(i);
    u32 h = p[-STRIP + 4];
    h = h * 31 + p[2];
    h = h * 31 + p[DIAL - 3];
    h = h * 31 + p[4 * 800 + 2];                /* and the row under the track, which the stock clears */
    h = h * 31 + p[4 * 800 + DIAL / 2];
    return h * 31 + p[DIAL + STRIP - 5];
}

/* the rows that differ between the dial at places a and b: both pointers and the stretch of ring between them */
static void changed(int a, int b, int *first, int *last)
{
    int lo = DIAL / 2 - 4, hi = DIAL / 2 + 4;
    int from = a < b ? a : b, to = a < b ? b : a;
    for (int n = from;; n += 4) {
        if (n > to)
            n = to;
        int s = sine(96 + n);
        int y[3] = { DIAL / 2 + (s * (DIAL / 2 - DIAL_RING - 1) >> 14), DIAL / 2 + (s * (DIAL / 2) >> 14),
                     DIAL / 2 + (s * DIAL_LEN >> 14) };
        for (int k = 0; k < (n == a || n == b ? 3 : 2); k++) {  /* the pointer only at the two ends */
            if (y[k] - 4 < lo) lo = y[k] - 4;
            if (y[k] + 4 > hi) hi = y[k] + 4;
        }
        if (n == to)
            break;
    }
    *first = lo < 0 ? 0 : lo;
    *last = hi > DIAL_ROWS - 1 ? DIAL_ROWS - 1 : hi;
}

/* black either side of dial i where the stock slider's track shows */
static void hide_track(u16 *fb, int i)
{
    for (int j = TRACK_FIRST; j <= TRACK_LAST; j++) {
        volatile u32 *p = (volatile u32 *)(fb + (SLIDER_Y + j) * 800 + DIAL_X(i));
        for (int k = 1; k <= STRIP / 2; k++) {
            p[-k] = 0;
            p[DIAL / 2 + k - 1] = 0;
        }
    }
}

static u32 seen[2][6][3] __attribute__((section(".data"))) = { { { 0 } } };

/* dial i left frame n: black the pixels that are still ours, from either frame's drawing (the stock may copy across) */
static void gone(u16 *fb, int n, int i)
{
    for (int m = 0; m < 2; m++)
        if (m == n || DRAWN >> (8 * m + i) & 1)
            dial(fb, DIAL_X(i), DIAL_Y, (int)(seen[m][i][0] >> 16), (u16)seen[m][i][0], 0, DIAL_ROWS - 1, 1);
}

#define PRESET_OBJ ((u32 (*)(void))0x28114a1d)
#define BLOCK_DESC ((int (*)(u32, u32, void *))0x28148ccd)
#define THUMB_X 8
#define THUMB_Y 303

static u32 thumbed[2] __attribute__((section(".data"))) = { 0, 0 };     /* the picture each frame shows */

/* the selected block's picture (its address and side), or 0 */
static u32 picture_of_selected(int *side)
{
    if (R32(ICONS) != 0x49505848u || R8(TITLE_PICTURES + 0x1d) != 1)
        return 0;
    u32 spare, d[13];
    for (int k = 0; k < 13; k++)
        ((volatile u32 *)d)[k] = 0;
    u32 id = SEL_BLOCK(&spare);
    if (BLOCK_DESC(PRESET_OBJ(), id, d) < 0)
        return 0;
    return stored_picture(d[0] >> 8 | (u32)((u8 *)d)[4] << 24, side);
}

/* another screen or none: black what is still our picture (what the stock drew over it stays), and on the home view's
 * menus ask for the stock icon again */
FAR static int empty_selected(void);

static void unthumb(u16 *fb, int n)
{
    if (!thumbed[n])
        return;
    const volatile u16 *src = (const volatile u16 *)thumbed[n];
    u16 *at = fb + THUMB_Y * 800 + THUMB_X;
    int s = *(volatile u16 *)(ICONS + 4);
    int all = 0, same = 0;
    for (int j = 0; j < s && s <= 38; j++)
        for (int i = 0; i < s; i++)
            if (src[j * s + i]) {
                all++;
                same += at[j * 800 + i] == src[j * s + i];
            }
    /* under a quarter of it left off the home screen: another screen is drawn there now, and a pixel like ours is not
     * ours to erase. With an empty block chosen on the home screen it is that title's hand icon drawn over ours: the
     * rest of ours shows round it, so goes */
    int home = R32(HOME_VIEW) == 1 && empty_selected();
    for (int j = 0; (home || 4 * same >= all) && j < s && s <= 38; j++)
        for (int i = 0; i < s; i++)
            if (at[j * 800 + i] == src[j * s + i])
                at[j * 800 + i] = 0;
    thumbed[n] = 0;
    if (R32(HOME_VIEW) == 1) {
        ((void (*)(void))0x2808ee39)();
        ((void (*)(u32))0x2808ee29)(R32(TITLE_PICTURES + 0x20));
        ((void (*)(void))0x2808ee45)();
    }
}

static void thumbnail(u16 *fb, int n)
{
    int s = 36;
    u32 from = picture_of_selected(&s);
    u16 *at = fb + THUMB_Y * 800 + THUMB_X;
    if (!from) {                                /* ours goes, what the stock drew there since stays */
        unthumb(fb, n);
        return;
    }
    const volatile u16 *src = (const volatile u16 *)from;
    int q = s / 4;
    if (thumbed[n] == from && at[q * 800 + q] == src[q * s + q] && at[2 * q * 800 + 2 * q] == src[2 * q * s + 2 * q] &&
        at[3 * q * 800 + 3 * q] == src[3 * q * s + 3 * q])
        return;
    for (int j = 0; j < 38; j++)
        for (int i = 0; i < 38; i++)
            at[j * 800 + i] = i < s && j < s ? src[j * s + i] : 0;
    thumbed[n] = from;
}

/* the model list has no room for the panel's title over its dials (the chosen model is marked in the list): what the
 * stock draws in the dials' rows, between the dials and where there is none, black */
NEAR static void untitle(u16 *fb)
{
    for (int i = -1; i < 6; i++) {
        int from = i < 0 ? 0 : DIAL_X(i) + (R8(SLIDERS + 0x5c * i + 0x3d) == 1 ? DIAL : 0);
        int to = i < 5 ? DIAL_X(i + 1) : 800;
        volatile u16 *p = fb + DIAL_Y * 800;
        for (int j = 0; j < DIAL_ROWS; j++, p += 800)
            for (int k = from; k < to; k++)
                if (p[k])
                    p[k] = 0;
    }
}

#define TRACK C5(4, 4, 6)
#define THUMB C5(15, 15, 19)

/* a thin bar h rows down from (x, y): where the shown of total items from first stand; black when all show */
FAR static void position(u16 *fb, int x, int y, int h, int first, int total, int shown)
{
    if (total <= shown || total > 4000 || first < 0) {
        plain(fb + y * 800 + x, 3, h, 0);
        return;
    }
    int size = h * shown / total, at = h * first / total;
    if (size < 12)
        size = 12;
    if (at > h - size || first + shown >= total)
        at = h - size;
    plain(fb + y * 800 + x, 3, h, TRACK);
    plain(fb + (y + at) * 800 + x, 3, size, THUMB);
}

/* beside the grid's columns, as the stock's arrows told it: how far down the categories (or a picker's rows) and the
 * models stand; under them the knobs' page */
FAR static void places(u16 *fb)
{
    int type, cat = listed(&type), column = R8(KEYS_VIEW + 0x43), first = R8(KEYS_VIEW + 0x47);
    if (column < SPLITS || column > OUTPUTS) {
        position(fb, 195, 57, 260, first, CATEGORY_COUNT, 8);
        int count = 0, from = column < 2 ? 0 : R8(KEYS_VIEW + 0x49);
        if (column == 6)
            count = FAVORITE_COUNT;
        else if (cat >= 0)
            count = (int)R32(MODEL_COUNTS + 4 * (4 * cat + type));
        if (cat == FAVORITES && column < 2)
            count = FAVORITE_COUNT;
        position(fb, 796, 60, 272, from >> 2, (count + 3) >> 2, 2);     /* in lines of four, two shown */
    }
    page_number(fb, 2, 132, 326, 9, 1);      /* the box to the g's tail */
}

/* the level meter's bar (an input block's, beside the title it has no more) lies across the last two dials' rows and
 * shows inside their boxes, where a dial draws nothing: such a dial is blacked and drawn whole again */
FAR static void unmetered(u16 *fb, int n)
{
    for (int i = 4; i < 6; i++) {
        u16 *row = fb + SLIDER_Y * 800 + DIAL_X(i);
        if (R8(SLIDERS + 0x5c * i + 0x3d) == 1 && (row[1] || row[801])) {
            plain(fb + DIAL_Y * 800 + DIAL_X(i), DIAL, SLIDER_Y - DIAL_Y + TRACK_LAST + 1, 0);
            DRAWN &= ~(1u << (8 * n + i));
        }
    }
}

/* with every frame shown too: the stock paints only what it changed, so one of the two frames can keep an old pill */
FAR static void keep_grid(u16 *fb, int n)
{
    colours();
    int column = R8(KEYS_VIEW + 0x43);
    if (column >= SPLITS && column <= OUTPUTS) {
        model_grid(fb, n);
        strips(fb, n, column, 0);
        page_text(fb, n, 0);
        return;
    }
    model_pills(fb, 0);
    type_buttons(fb, n);
    model_grid(fb, n);
    places(fb);
}

static void timed(u32 began)
{
    u32 took = TICK() - began;
    LAST_TICKS = took;
    if (took > MAX_TICKS)
        MAX_TICKS = took;
}

/* ---- the keyboard on the Rename and Save screens ----------------------------------------------------------------- */

#define SLOW_CONST __attribute__((section(".far.rodata")))
#define EDIT_CHAR ((void (*)(int, u32))0x280cf529)      /* the character under the cursor moved on by r0, shown */
#define EDIT_DELETE ((void (*)(u32))0x280cf669)         /* the character under the cursor taken out */
#define JOY_PRESS 19

#define KB_SHIFT 1                      /* the keys that are no character */
#define KB_CAPS 2
#define KB_BACK 3
#define KB_LEFT 4                       /* the cursor along the name */
#define KB_RIGHT 5
#define KB_ROWS 5
#define KB_KEYS 49
#define KB_Y 136
#define KB_STEP 51
#define KB_HIGH 48
#define KB_BIG 0                        /* the header font's atlases: the preset name's, for the characters, */
#define KB_WORD 1                       /* and the snapshot name's, for the keys with words */

/* the rows' keys, plain and shifted; every character is one a name can hold */
static const char kb_plain[KB_ROWS][14] SLOW_CONST = { "1234567890-=\3", "qwertyuiop", "\2asdfghjkl'", "\1zxcvbnm,./",
                                                       "\4 \5" };
static const char kb_other[KB_ROWS][14] SLOW_CONST = { "!@#$56&8()_+\3", "QWERTYUIOP", "\2ASDFGHJKL\"", "\1ZXCVBNM:.?",
                                                       "\4 \5" };
static const u8 kb_count[KB_ROWS] SLOW_CONST = { 13, 10, 11, 11, 3 };
static const char kb_word[4][6] SLOW_CONST = { "Shift", "Caps", "Back", "space" };

__attribute__((used)) static u8 kb_row SLOW = 1, kb_at SLOW = 4;   /* the key chosen: t; +180 says where (the test) */
static u8 kb_shift SLOW = 0, kb_caps SLOW = 0;
static u8 kb_full SLOW = 0;             /* the last place was typed: back takes that one, not the one before */
static u32 kb_drawn[2][KB_KEYS] SLOW = { { 0 } };       /* each frame's keys as drawn */
static u32 kb_name[2] SLOW = { 0 };                     /* and its name field */
static u32 kb_hid SLOW = 0;             /* the stock's widgets we hid: 1 bit a widget (22 letters, 1 picture) */

/* widget k of those, its shown flag: the name's 16 letters, the wheel's 6, its picture */
FAR static volatile u8 *kb_flag(int k)
{
    u32 at = k < 16 ? 0xb4 + 0x30 * k + 0x2a : k < 22 ? 0x634 + 0x30 * (k - 16) + 0x2a : 0x870 + 0x1d;
    return (volatile u8 *)(EDIT_VIEW + at);
}

/* the stock's widgets drawn again as it opens the screen next, or with the keyboard off */
FAR static void kb_restore(void)
{
    for (int k = 0; k < 23; k++)
        if (kb_hid >> k & 1)
            *kb_flag(k) = 1;
    kb_hid = 0;
}

FAR static int kb_width(int c)
{
    return c == ' ' ? 420 : c == KB_BACK ? 88 : c >= KB_SHIFT && c <= KB_RIGHT ? 96 : 54;     /* the numbers' row fits */
}

/* key (row, at): its character now, and its box's left edge */
FAR static int kb_key(int row, int at, int *x)
{
    int wide = 5 * (kb_count[row] - 1), left = 0;
    for (int k = 0; k < kb_count[row]; k++) {
        if (k == at)
            left = wide - 5 * (kb_count[row] - 1);
        wide += kb_width((u8)kb_plain[row][k]);
    }
    left = 0;
    for (int k = 0; k < at; k++)
        left += kb_width((u8)kb_plain[row][k]) + 5;
    *x = (800 - wide) / 2 + left;
    int c = (u8)kb_plain[row][at];
    int letter = c >= 'a' && c <= 'z';
    return (letter ? kb_shift ^ kb_caps : kb_shift) ? (u8)kb_other[row][at] : c;
}

/* n characters at s in the header font's atlas k, centred on (cx, cy) */
FAR static void kb_text(u16 *fb, int k, const char *s, int cx, int cy, u16 colour, u16 ground)
{
    u32 atlas = FONT + R32(FONT + 24 + 4 * k);
    int wide = 0, top = cy - R8(FONT + 16 + k);
    for (int i = 0; s[i]; i++)
        wide += R8(atlas + 4 + 8 * (s[i] - 32));
    int x = cx - wide / 2;
    ink = colour;
    for (int i = 0; s[i]; i++) {
        u32 g = atlas + 4 + 8 * (s[i] - 32);
        if (R8(g + 3))
            glyph(fb + (top + R8(g + 2)) * 800 + x, (const volatile u32 *)(FONT + R32(g + 4)), R8(g + 1), R8(g + 3), ground);
        x += R8(g);
    }
    ink = C5(31, 31, 31);
}

FAR static void kb_draw_key(u16 *fb, int row, int at, int c, int x, int chosen)
{
    int w = kb_width(c), y = KB_Y + KB_STEP * row, lit = (c == KB_SHIFT && kb_shift) || (c == KB_CAPS && kb_caps);
    u16 ground = lit ? CHOSEN_EDGE : chosen ? CHOSEN : CARD;
    plain(fb + (y + KB_HIGH) * 800 + x, w, KB_STEP - KB_HIGH, 0);       /* a letter's tail may reach under */
    slab(fb, x, y, w, KB_HIGH, 8, chosen ? 2 : 0, ground, chosen ? (lit ? PALE : CHOSEN_EDGE) : ground, 0);
    char one[2] = { (char)(c == KB_LEFT ? '<' : c == KB_RIGHT ? '>' : c), 0 };
    const char *s = c == KB_SHIFT ? kb_word[0] : c == KB_CAPS ? kb_word[1] : c == KB_BACK ? kb_word[2]
                    : c == ' ' ? kb_word[3] : one;
    kb_text(fb, s == one ? KB_BIG : KB_WORD, s, x + w / 2, y + (s == one ? 22 : 24), c == ' ' ? MUTED : PALE, ground);
}

/* the name in cells, the cursor's lit */
FAR static void kb_draw_name(u16 *fb)
{
    int length = R8(EDIT_VIEW + 0x3c), cursor = R8(EDIT_VIEW + 1);
    length = length > 16 ? 16 : length;
    slab(fb, 10, 62, 780, 67, 10, 0, CARD, CARD, 0);
    for (int i = 0; i < length; i++) {
        int x = 400 - 24 * length + 48 * i + 24;
        u16 ground = CARD;
        if (i == cursor) {
            ground = CHOSEN;
            slab(fb, x - 20, 70, 40, 51, 8, 2, ground, CHOSEN_EDGE, CARD);
        }
        char one[2] = { (char)R8(EDIT_VIEW + 0x48 + i), 0 };
        if (one[0] > ' ')
            kb_text(fb, KB_BIG, one, x, 90, PALE, ground);
        plain(fb + 119 * 800 + x - 14, 28, 2, i == cursor ? PALE : MUTED);
    }
}

/* over the stock's wheel and its Delete button (Back does that), what changed since this frame was last drawn */
FAR static void keyboard(u16 *fb, int n)
{
    if (R32(FONT) != 0x3546414c)
        return;
    for (int k = 0; k < 23; k++)            /* the stock's letters and picture: not drawn by the stock any more */
        if (*kb_flag(k) == 1) {
            *kb_flag(k) = 0;
            kb_hid |= 1u << k;
        }
    if (fb[66 * 800 + 20] != CARD || fb[124 * 800 + 780] != CARD || fb[134 * 800 + 400]) {   /* not ours: all of it */
        plain(fb + 55 * 800, 800, 336, 0);
        kb_name[n] = 0;
        for (int i = 0; i < KB_KEYS; i++)
            kb_drawn[n][i] = 0;
    }
    if (fb[440 * 800 + 197])                /* the Delete button */
        plain(fb + 391 * 800 + 133, 130, 89, 0);
    u32 hash = 5381 + R8(EDIT_VIEW + 1) * 31 + R8(EDIT_VIEW + 0x3c);
    for (int i = 0; i < 16; i++)
        hash = hash * 33 + R8(EDIT_VIEW + 0x48 + i);
    if (kb_name[n] != hash || fb[66 * 800 + 400] != CARD) {
        kb_draw_name(fb);
        kb_name[n] = hash;
    }
    for (int row = 0, k = 0; row < KB_ROWS; row++)
        for (int at = 0; at < kb_count[row]; at++, k++) {
            int x, c = kb_key(row, at, &x), chosen = row == kb_row && at == kb_at;
            int y = KB_Y + KB_STEP * row, lit = (c == KB_SHIFT && kb_shift) || (c == KB_CAPS && kb_caps);
            u32 state = 0x10000u | (u32)(c << 2) | (u32)(chosen << 1) | (u32)lit;
            u16 ground = lit ? CHOSEN_EDGE : chosen ? CHOSEN : CARD;
            if (kb_drawn[n][k] != state || fb[(y + 5) * 800 + x + 6] != ground ||
                fb[(y + KB_HIGH - 5) * 800 + x + kb_width(c) - 7] != ground) {
                kb_draw_key(fb, row, at, c, x, chosen);
                kb_drawn[n][k] = state;
            }
        }
}

/* the key of row `row` nearest under the middle of the one chosen */
FAR static void kb_move_row(int row)
{
    int x, best = 0, off = 10000;
    int middle = (kb_key(kb_row, kb_at, &x), x) + kb_width((u8)kb_plain[kb_row][kb_at]) / 2;
    for (int at = 0; at < kb_count[row]; at++) {
        kb_key(row, at, &x);
        int d = x + kb_width((u8)kb_plain[row][at]) / 2 - middle;
        d = d < 0 ? -d : d;
        if (d < off)
            off = d, best = at;
    }
    kb_row = (u8)row, kb_at = (u8)best;
}

FAR static void kb_press(u32 event, u32 view)
{
    int x, c = kb_key(kb_row, kb_at, &x), cursor = R8(view + 1), length = R8(view + 0x3c);
    if (c == KB_SHIFT) {
        kb_shift ^= 1;
        return;
    }
    if (c == KB_CAPS) {
        kb_caps ^= 1;
        return;
    }
    if (c == KB_LEFT || c == KB_RIGHT) {          /* the stock's own cursor keys: round at the ends */
        send(EDIT_KEYS_STOCK, event, view, c == KB_LEFT ? LEFT : RIGHT, 1);
        kb_full = 0;
        return;
    }
    if (c == KB_BACK) {
        if (kb_full && cursor == length - 1) {
            EDIT_DELETE(view);
        } else if (cursor > 0) {
            send(EDIT_KEYS_STOCK, event, view, LEFT, 1);
            EDIT_DELETE(view);
        }
        kb_full = 0;
        return;
    }
    if (cursor >= length || cursor >= 16)
        return;
    R8(view + 0x48 + cursor) = (u8)c;
    EDIT_CHAR(0, view);
    if (cursor < length - 1)
        send(EDIT_KEYS_STOCK, event, view, RIGHT, 1);   /* on a place, the stock filling any gap */
    kb_full = cursor == length - 1;
    kb_shift = 0;
}

/* in place of the name editor's key routine: with the keyboard the joystick moves over its keys and a press types the
 * one chosen; every other key is the stock's */
FAR __attribute__((used)) static void lp_ekeys(u32 event, u32 view)
{
    int key = R8(event + 1), press = R32(event + 4) == 1;
    if (!KB_ON || view != EDIT_VIEW || !((key >= UP && key <= RIGHT) || key == JOY_PRESS)) {
        ((void (*)(u32, u32))EDIT_KEYS_STOCK)(event, view);
        return;
    }
    if (!press)
        return;
    if (key == LEFT || key == RIGHT) {
        int n = kb_count[kb_row];
        kb_at = (u8)((kb_at + (key == RIGHT ? 1 : n - 1)) % n);
    } else if (key == UP || key == DOWN) {
        kb_move_row((kb_row + (key == DOWN ? 1 : KB_ROWS - 1)) % KB_ROWS);
    } else {
        kb_press(event, view);
    }
    REPAINT(1, 0);
}

__attribute__((used)) static void draw(u32 frame)
{
    int n = frame == FB0 ? 0 : frame == FB0 + FB_SIZE ? 1 : -1;
    if (n < 0)
        return;
    u32 began = TICK();
    titled((u16 *)frame);
    take_keys();
    if ((R32(EDIT_NODE) & 1) && KB_ON) {            /* the name editor: the keyboard, nothing of the rest */
        keyboard((u16 *)frame, frame != FB0);
        DRAWN &= ~(63u << (8 * n));
        timed(began);
        return;
    }
    if (kb_hid)
        kb_restore();
    if ((R32(MODELS_NODE) & 1) && GRID)
        keep_grid((u16 *)frame, frame != FB0);
    place_models();
    if ((R32(MODELS_NODE) & 1) && GRID && R8(KEYS_VIEW + 0x43) >= SPLITS && R8(KEYS_VIEW + 0x43) <= OUTPUTS) {
        DRAWN &= ~(63u << (8 * n));
        timed(began);
        return;
    }
    if (merging) {
        volatile u8 *focus = focus_byte();
        if (merge_view && focus && *focus + 1u != merge_view) {     /* Home: Focus View stays as it was */
            *focus = (u8)(merge_view - 1);
            repaint(1);
        } else if (R32(HOME_VIEW) == 1 && (R8(SCREEN0) & 1) && merge_chosen()) {
            unthumb((u16 *)frame, n);
            DRAWN &= ~(63u << (8 * n));
            strips((u16 *)frame, n, MERGED, merge_clear != 0);
            if (merge_clear)
                merge_clear--;
            if (!merging) {                 /* left while we drew (the key's task): over the screen it cleared, */
                repaint(1);                 /* so cleared and asked for again */
                REPAINT(1, 0);
            }
            timed(began);
            return;
        } else if (R32(HOME_VIEW) != 1 || !merge_chosen()) {
            repaint(1);
        }
    }
    if (R8(STATE60) && R32(HOME_VIEW) == 1)
        bridge((u16 *)frame);
    int settings = R32(SETTINGS_NODE) & GS_ON;
    if (settings)
        page_number((u16 *)frame, 660, 788, 319, 13, 0);
    /* Bypass and Controller Assign are the home view under another title, the knob panel raised: dials there too */
    if (R32(HOME_VIEW) == 1 && (R8(TITLES[3] + 0x2a) == 1 || R8(TITLES[4] + 0x2a) == 1))
        settings = 1;                   /* drawn as on the settings: no title picture, purple dials */
    int list = R32(MODELS_NODE) & ML_ON;
    if (!settings && !list && (!(R8(SCREEN0) & 1) || R32(HOME_VIEW) != 1 || R8(STATE60))) {
        for (int i = 0; i < 6; i++)             /* a menu leaves parts of the panel unpainted */
            if (DRAWN >> (8 * n + i) & 1)
                gone((u16 *)frame, n, i);
        DRAWN &= ~(63u << (8 * n));
        unthumb((u16 *)frame, n);
        return;
    }
    u32 start = TICK();
    u32 had = DRAWN >> (8 * n) & 63, now = 0;
    u16 *fb = (u16 *)frame;
    if (settings || list)
        unthumb(fb, n);
    else
        thumbnail(fb, n);
    if (list) {
        untitle(fb);
        unmetered(fb, n);
        had = DRAWN >> (8 * n) & 63;
    }
    for (int i = 0; i < 6; i++) {
        u32 s = SLIDERS + 0x5c * i;
        u32 *c = seen[n][i];                    /* what we drew, and a few of its pixels */
        int ours = had >> i & 1 && probe(fb, i) == c[1];
        int x = DIAL_X(i);
        if (R8(s + 0x3d) == 1) {
            int value = scale(R32(s + 0x30));
            u32 rgb = R32(s + 0x1c);
            /* one step off in blue, as DIAL_INK is: no stock text has these exact colours, so erasing ours spares it */
            u16 colour = (u16)(((rgb >> 19 & 31) << 10 | (rgb >> 11 & 31) << 5 | (rgb >> 3 & 31)) ^ 1);
            if (settings)
                colour = (u16)(C5(22, 14, 28) ^ 1);     /* Unbound's purple: the stock's sliders there are grey */
            u32 key = (u32)value << 16 | colour;
            int painted = ours && probe_track(fb, i) != c[2];
            if (!ours || (c[0] & 0xffff) != colour) {   /* new here, or the stock painted over it: the whole dial */
                hide_track(fb, i);
                dial(fb, x, DIAL_Y, value, colour, 0, DIAL_ROWS - 1, 0);
            } else {                                    /* else only the rows that differ */
                if (c[0] != key) {
                    int first, last;
                    changed(place((int)(c[0] >> 16)), place(value), &first, &last);
                    dial(fb, x, DIAL_Y, value, colour, first, last, 0);
                }
                if (painted) {
                    hide_track(fb, i);
                    dial(fb, x, DIAL_Y, value, colour, SLIDER_Y - DIAL_Y + TRACK_FIRST,
                         SLIDER_Y - DIAL_Y + TRACK_LAST, 0);
                }
            }
            c[0] = key;
            c[1] = probe(fb, i);
            c[2] = probe_track(fb, i);
            now |= 1u << i;
        } else if (had >> i & 1) {              /* the slider went, perhaps after the stock painted over part of the dial */
            gone(fb, n, i);
        }
    }
    DRAWN = (DRAWN & ~(63u << (8 * n))) | now << (8 * n);
    u32 took = TICK() - start;
    LAST_TICKS = took;
    if (took > MAX_TICKS)
        MAX_TICKS = took;
}

/* the Grid switch's value as words. The stock has none for a spare id: it calls itself until its stack overflows (the
 * Floor froze, 2026-11-30), so the entry must be in place before the switch is */
FAR __attribute__((used)) static int grid_text(u32 id, const volatile u32 *value, char *out, int size)
{
    static const char words[4][7] __attribute__((section(".far.rodata"))) = { "List", "Grid", "Wheel", "QWERTY" };
    const char *s = words[(id == 119 ? 2 : 0) + (value[1] != 0)];
    int k = 0;
    for (; k < size - 1 && s[k]; k++)
        out[k] = s[k];
    if (size > 0)
        out[k] = 0;
    return 0;
}

FAR static int empty_selected(void)
{
    u32 spare, d[13];
    for (int k = 0; k < 13; k++)
        ((volatile u32 *)d)[k] = 0;
    u32 id = SEL_BLOCK(&spare);
    if (BLOCK_DESC(PRESET_OBJ(), id, d) < 0)
        return 0;
    return (d[0] >> 8 | (u32)((u8 *)d)[4] << 24) == 0xffffffffu;     /* no model in it */
}

/* in place of the home view's paint, which it calls: Focus View (the installed build's, the meter's settings byte 2)
 * has no picture for an empty block and showed black where the paths are, so for such a paint it reads off: the paths
 * are drawn, and the block chosen can be seen */
FAR __attribute__((used)) static u32 lp_home(u32 a, u32 b, u32 c, u32 d)
{
    u32 settings = R32(VA + 152);
    volatile u8 *focus = (volatile u8 *)(settings + 2);
    int hidden = settings && *focus == 1 && empty_selected();
    if (hidden)
        *focus = 0;
    u32 result = ((u32 (*)(u32, u32, u32, u32))R32(VA + 148))(a, b, c, d);
    if (hidden && *focus == 0)                  /* pressed meanwhile: left as pressed */
        *focus = 1;
    return result;
}

__attribute__((naked, used)) void lp_post(void)       /* r0 the event */
{
    __asm__("push {r0, r1, r2, r3, r4, lr}\n bl moved\n pop.w {r0, r1, r2, r3, r4, lr}\n"
            " ldr.w r12, 1f\n ldr.w pc, [r12]\n .p2align 2\n 1: .word " XSTR(VA) " + 160\n");
}

/* in place of the value-text routine's first jump (the DSP meter's hook): ours for the switch, else that one */
__attribute__((naked, used)) void lp_text(void)
{
    __asm__("cmp r0, #" XSTR(GRID_ID) "\n it ne\n cmpne r0, #" XSTR(KB_ID) "\n bne 2f\n b.w grid_text\n"
            " 2: ldr.w r12, 1f\n ldr.w pc, [r12]\n .p2align 2\n"
            " 1: .word " XSTR(VA) " + 112\n");
}

__attribute__((naked, used)) void lp_present(void)   /* r0 the finished frame */
{
    __asm__("push {r0, r1, r2, r3, r4, lr}\n bl draw\n pop.w {r0, r1, r2, r3, r4, lr}\n"
            " ldr.w r12, 1f\n ldr.w pc, [r12]\n .p2align 2\n 1: .word " XSTR(VA) " + 24\n");
}
