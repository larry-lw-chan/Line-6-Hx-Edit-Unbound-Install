# The Floor's picture, icon and background stores

What the Focus View firmware (`NAM_EMMC_ART=1`, `m4/focus_emmc.s`) reads from the Floor's eMMC, and what
`auto/floor_emmc_art.py` + `bg_store.py` write. Everything sits **past the last partition**, in sectors of 512 bytes. All
numbers are little-endian. Nothing here is shared with Line 6's own data: never write below `0x400000`.

This page is the reference for both sides (firmware tools and the editor). If code and page disagree, the code is right: fix
the page. The test vectors at the bottom are checked by `test_picture_store_doc.py`.

## Areas

| Area | First sector | Written by | What |
|---|---|---|---|
| Picture store | `0x400000` | `floor_emmc_art.py write SIZE [--scenes DIR --assign JSON [--theme JSON]]` | gear pictures for Focus View, composited on their backgrounds, plus the header that maps models to pictures and backgrounds to models |
| Icon store | `0x440000` | `floor_emmc_art.py icons` | 36 px (up to 44 px) pictures for the block frames in the signal-flow view, one per model and one per capture picture on the Floor |
| Manifest | `0x45fff0` (8 sectors) | `floor_look.py send` (last), `status --backfill` | what the last finished send put on the Floor (art packs, captures, scenes), for HX Edit Unbound's Art packs tab |
| Scene table | `0x45fffe` (2 sectors) | `floor_emmc_art.py stored` | which scene each stored preset (setlist x 128 + preset) shows behind its gear |
| Background store | `0x460000` | `floor_emmc_art.py write --scenes` | the scenes: 288 rows of 800 pixels each, 900 sectors a scene |

The picture store may grow up to the icon store; `write` refuses when it would. The backgrounds must end before sector
`0x760000` (the card).

## Picture store header (12 sectors = 6144 bytes at `0x400000`)

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | `"HXPC"` |
| 4 | u16 | format, 1 |
| 6 | u16 | number of pictures |
| 8 | 8 | zero |
| 16 | u16 | S: the pictures' side in pixels (at most 256) |
| 18 | u16 | N: number of preset ids covered (at most 1000) |
| 20 | u32 | sector of picture 0 (`0x400000 + 12`) |
| 24 | u16 x N | `map[preset id]` = picture index, `0xffff` none |
| 1784 | u16 | the NAM block's preset id + 1 (0: this store has no per-capture pictures) |
| 1792 | u16 x 128 | `nam[capture slot - 1]` = picture index, `0xffff` none: the NAM block's own picture per capture. A look rewrites it ([The capture set](#the-capture-set)) |
| 2048 | | background section, below |
| 3072 | u16 x N | set B: `map[preset id]` (theme pack) |
| 5072 | u8 x N | set B: `slot[preset id]` |

A picture is S x S RGB555 pixels (red in bits 14-10, green 9-5, blue 4-0; **bit 15 set = see-through**: the firmware leaves the pixel as it is, which is the scene behind the gear), rows from the top, each picture
starting on a whole sector: `ceil(S * S * 2 / 512)` sectors. Picture k is at `first + k * sectors`.

The pictures are stored **already composited** on the crop of the background they are shown on (the firmware copies
pixels, no blending), so a picture used by two models with different backgrounds is stored twice. A model without an entry
(`0xffff`) shows nothing; a store without a background section is drawn on plain black, as before.

## Background section (from byte 2048 of the same header)

| Offset | Size | Field |
|---|---|---|
| 2048 | 4 | `"HXBG"` |
| 2052 | u16 | number of backgrounds (at most 250) |
| 2054 | u16 | sectors a background takes (900 for 288 rows) |
| 2056 | u32 | sector of background 0 (`0x460000`) |
| 2060 | u16 | y0: first frame row drawn (52) |
| 2062 | u16 | rows (288) |
| 2064 | u16 | mode: 0 = set A, 1 = set B (anything else counts as set A) |
| 2072 | u8 x N | `slot[preset id]` of set A = background index, `0xff` none |

A background is `rows` rows of 800 RGB555 pixels, ordered dither anchored at absolute frame coordinates (see
`bg_store.rgb555`), from row `y0` of the 800 x 480 frame. Everything the header says is range checked by the firmware
before it reads (magic, count, slot, rows, sectors); a bad header draws no background and the picture still shows.

Assignment JSON (the input of `write --assign`): `{"scenes": [names in slot order], "default": name or null, "category":
{HX Edit category: name}, "preset": {model symbol: name}}`; `preset` wins over `category`. `auto/assign_default.json` is
the default look.

## Per-preset scenes (the scene table)

Each preset can name its own scene, so a background follows the preset (and moves with it when presets are reordered). The
table is **2 sectors at `0x45fffe`**, read once into free SDRAM at the first Focus View paint (a power cycle applies a change):

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | `"HXSB"` |
| 4 | u16 | N, the number of entries (at most 1016) |
| 6 | u16 | spare, 0 |
| 8 | u8 x N | `scene[stored preset]` = background index (a slot of the background section), `0xff` none |

The index is the 32-bit word at `0x281ee64c`, **setlist x 128 + preset** (both 0-based; setlist 1, preset 1 is 129). An entry
that is `0xff`, an index past N, a wrong magic, a failed read, or a scene index past the background count: that preset uses its
model's own scene as before. A store without a background section draws no background at all. The editor's assignment JSON
carries it as `"stored": {"<setlist x 128 + preset>": "<scene name>"}` beside `category` and `preset`; precedence: `stored`,
then `preset` (the model), then `category`, then `default`.

### See-through gear

A scene that differs from the model's own would show a box around a gear picture that was stored composited on its model's
scene. `floor_emmc_art.py write ... --cutout` (or `backgrounds.cutout: true` in the editor's file) stores each gear picture
alone, with bit 15 set on every pixel whose alpha is below 128; the firmware skips those pixels. Edges are hard (no
anti-aliasing against the scene). A store written without `--cutout` is drawn exactly as before.

## Icon store header (10 sectors at `0x440000`)

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | `"HXPI"` |
| 4 | u16 | S, the icons' side (at most 44) |
| 6 | u16 | N, preset ids |
| 8 | u32 | sector of picture 0 (`0x440000 + 10`) |
| 12 | u16 | number of pictures |
| 14 | u16 | sectors a picture |
| 16 | 128 | bitmap by stock frame image index: 1 = a bypassed ("Off") frame |
| 144 | u16 x N | `map[preset id]` = picture index, `0xffff` none |
| 1912 | u16 | the NAM block's preset id |
| 1920 | u16 x 128 | `nam[capture slot - 1]` = picture index. A look rewrites it ([The capture set](#the-capture-set)) |
| 2304 | u16 x 1024 | category colour (RGB555) by stock frame image index, 0 none |

## Manifest (8 sectors at `0x45fff0`)

What the last finished send put on the Floor, kept on the Floor, so HX Edit Unbound can say what art is on *this* Floor
(sent from another PC, by the command line, or before a reinstall) instead of what this PC last sent.
`auto/floor_manifest.py` writes and reads it.

| Offset | Size | Field |
|---|---|---|
| 0 | 4 | `"HXMF"` |
| 4 | u16 | format, 1 |
| 6 | u16 | n, the JSON's length (at most 4084) |
| 8 | n | UTF-8 JSON, below |
| 8 + n | u32 | CRC-32 (zlib, as `zlib.crc32`) of bytes 0 .. 8 + n |

The rest of the 8 sectors is zero.

**Why there.** Nothing else reads or writes `0x442800..0x45fffd`:
- the icon store's firmware read ends by `0x442800` (10 header sectors and at most 10230 picture sectors, `m4/focus_emmc.s` MAXSEC);
- `pedal_picture.py` stays inside that too;
- the scene table is `0x45fffe..0x45ffff`;
- the backgrounds start at `0x460000`.

**When.**
- `floor_look.py send` clears it with the store's headers, and writes it after the headers and the read-back check. So a manifest means a finished send.
- `look` rewrites it when it changes the capture slots (`packs.captures.slots` and `written`; the rest stays the send's).
- The other tools that rewrite pictures or scenes clear it: `floor_emmc_art.py write` / `bg-test` / `bg-off` / `erase`, and `pedal_picture.py`.
- `status --backfill` writes one for a Floor that has pictures but no manifest:
  - from this PC's record when its `pictures_sha` is the store's (`"backfill": "record"`);
  - else from the header alone (`"backfill": "store"`: counts, no names).

**The JSON** (keys added later are ignored by readers; `v` changes only when a key changes meaning):

```json
{"v": 1, "written": "2026-12-03T14:02:11+01:00", "by": "hx-edit-unbound 0.8.0",
 "pictures_sha": "<sha-256 of the picture header's first 1792 bytes>",
 "store": {"pictures": 429, "size": 240, "backgrounds": 25, "icons": true, "cutout": true, "look_a": true},
 "packs": {"gear": {"base": "3d", "overlay": {"id": "real-gear", "variant": "named", "version": "2026-12-02", "count": 270}},
           "captures": {"count": 22, "slots": {"9": "a1b2c3d4e5f6", "19": "0123456789ab"},
                        "set": {"id": "nam-gear-art", "version": "gear-art-2026-11-22", "count": 108, "ids_sha": "c41f…"}},
           "scenes": {"count": 25, "ids": ["desert_dusk", "studio"], "ids_sha": "5f0e…"}},
 "names": "real", "backfill": null}
```

- `pictures_sha` ties the manifest to the store: the header's first 1792 bytes (the pictures, the maps and the NAM block's id), not the capture slot table or the background section, which a look changes. A store sent before the capture set has the hash of the first 2048 bytes; readers accept both (`floor_manifest.matches`). A reader that has the header (the eMMC way in) calls a manifest whose hash matches neither "stale" and does not believe it.
- `packs.gear` comes from the editor (store input `packs.gear`). Without it, it comes from the models folder's name (`models-<variant>`, `models-3d` = no overlay). Otherwise it is null: not known.
- A capture slot's hash is the first 12 hex digits of the SHA-256 of the picture file as sent (for a slot that names a picture of the set, that png's).
- `captures.set` is the capture set on the Floor (null when the send had none): the editor's `id` and `version` (store input `packs.captures`), how many pictures, and `ids_sha` (SHA-256 of its sorted idents joined by `\n`, 12 hex digits). The full list is in the record.
- `scenes.ids` are the scenes on the Floor, in slot order. `ids_sha` is the SHA-256 of the sorted ids joined by `\n`, 12 hex digits.
- `names` is the editor's real-names choice when it sent (`"real"` / `"helix"`), or null.
- If the JSON would pass 4084 bytes, `scenes.ids` goes first, then `captures.slots` (replaced by `captures.sha`).

## What HX Edit Unbound reads

### The identify query (editor command 0x4f, no developer file)

`unbound_info.py` / `m4/unbound_info.s`. Every HX Unbound build answers 0x4f over HX Edit's own link with a MessagePack
map. From firmware `ver` 1 it is:

```
{"fmt": 1, "blocks": [[380, 3250]], "feat": ["pair", "mirror", "meter", "focus", "art", "clk", "real"],
 "ver": 1, "mf": <bin 16, 4096 bytes>}
```

- `ver`: the HX Unbound firmware's release number for HX Edit, an integer. 1 is the first with this query. It goes up
  when something HX Edit relies on changes.
- `mf`: the manifest's 8 sectors, read from the eMMC when the command comes and sent as they are (blank sectors when there
  is no manifest). The firmware does no checks; the PC parses them like the eMMC way in (magic, length, CRC).
- `feat` has `"art"` when the build has the Floor's pictures (Art packs work at all), and `"real"` when it was built with
  a names list (builder's "Show real-gear names").

A reply without `mf` (older builds) cannot say what is on the Floor; stock firmware refuses 0x4f. For those, `status`
tries the eMMC way next. A reply whose `feat` lacks `"art"` is firmware without Art packs.

### `floor_look.py status --json`

One JSON line. Every key is always there:

```json
{"event": "status", "message": "429 pictures of 240 px, 25 backgrounds; manifest written 2026-12-03T14:02:11+01:00, sent from here (live looks work)",
 "via": "identify",
 "store": true, "pictures": 429, "size": 240, "backgrounds": 25, "mode": null, "icons": true, "table": null,
 "focus_read": null, "matches_record": true, "partial": false,
 "manifest": {"v": 1, "...": "the manifest above"},
 "manifest_state": "ok", "manifest_why": "", "verified": false, "backfilled": null,
 "firmware": {"artPacks": true, "answers": true, "identify": true, "version": 1, "names": "helix",
              "feat": ["pair", "mirror", "meter", "focus", "art", "clk"]}}
```

| Key | Meaning |
|---|---|
| `via` | `"identify"`: the firmware's query (one request, well under a second). `"emmc"`: read through the poke (one peek window, about 3 s; no developer file needed). `null`: neither worked. |
| `store`, `pictures`, `size`, `backgrounds`, `icons` | The picture store. From the header via `emmc`; from the manifest's `store` via `identify`. `null` = not known. |
| `mode`, `table` | Only via `emmc` (set A / B, scene table present); else `null`. |
| `focus_read` | Only with `--full` (Focus View has read the store since the restart); else `null`. |
| `matches_record` | The store, or the manifest's `pictures_sha`, is the one `--record` says this PC sent. |
| `partial` | A send from this PC stopped part way (`RECORD.partial`). |
| `manifest` | The manifest object when `manifest_state` is `"ok"`, else `null`. |
| `manifest_state` | `ok`; `none` (no manifest); `bad` (cut, CRC, not JSON); `foreign` (something else in its sectors); `stale` (its `pictures_sha` is not the store's: via `emmc` only); `unread` (could not read). |
| `manifest_why` | Words for a state that is not `ok`. |
| `verified` | The manifest was checked against the store header (`emmc`). |
| `backfilled` | `"record"` / `"store"` when this run wrote the manifest (`--backfill`), else `null`. |
| `firmware.artPacks` | `false`: firmware without Art packs. Either its `feat` has no `"art"` (no Floor pictures), or it cannot say what art it has (no identify query, and the eMMC read did not work). |
| `firmware.answers` | The firmware answered 0x4f at all. |
| `firmware.identify` | It answered with the `mf` key (the manifest readable with no developer file, one request). |
| `firmware.version`, `names`, `feat` | From 0x4f (`null` when it does not say). `version` is `ver`, an integer. `names` is the build's: `"real"` (`"real"` in `feat`, the builder's "Show real-gear names") or `"helix"`; `null` from a build older than `ver` 1. |

A Floor that cannot be reached is an error line instead, exit code 1:

```json
{"event": "error", "message": "The Floor's USB link is in use: close HX Edit, then try again.", "code": 1, "busy": true, "why": "busy"}
```

`why` is one of:
- `"busy"`;
- `"not-connected"`;
- `"no-developer-file"` (only for `--backfill`, which writes);
- `"unsupported"` (`--backfill` on a Floor that cannot be read);
- `"error"`.

A send's `done` line carries the manifest it wrote as `manifest`.

## The capture set

A send puts every capture picture on the Floor at once, so changing which picture a capture slot shows is a look (seconds)
instead of a send.

**Store input.**
- `nam.set` = `{ident: png}`: the whole capture picture set, e.g. the 108 of the editor's nam-gear-art `full/`. The id and version go in `packs.captures` (`{"id": "nam-gear-art", "version": "gear-art-2026-11-22"}`).
- `nam.slots` = `{"<slot>": {"ident": "<a key of nam.set>"}}` or, as before, `{"<slot>": {"picture": png, "icon": png}}` for a picture of the slot's own.

**The send.**
- Each png of the set goes to the Floor once: a Focus View picture (picture store) and a chain icon (icon store, from the same png), used by a slot or not.
- Then each slot's own pictures. A file that is already there (the same bytes) is not stored twice.
- Store order: the set's pictures in ident order, then the slots' own, after the models' pictures.
- The NAM table (1784 and 1792) is written even when no slot is in use, so a look can add one.

**The record** (`--record FILE`) keeps what a look needs:

```json
"captures": {
  "set": {"id": "nam-gear-art", "version": "gear-art-2026-11-22", "ids": ["<ident>", "..."], "sha": {"<ident>": "<12 hex>"}},
  "pictures": {"<12 hex of the png>": <picture index>},
  "icons": {"<12 hex of the png>": <icon index>},
  "icon_pictures": <pictures in the icon store>,
  "slots": {"<slot>": {"picture": "<12 hex>", "icon": "<12 hex>", "ident": "<ident> | null"}}
}
```

- `set.ids` are the idents in store order.
- `pictures` and `icons` hold every capture picture on the Floor, by the file's short hash.
- `set` is null when the send had no `nam.set`.

**The look** (`floor_look.py look`, when the file has `nam.slots`) checks every slot's picture against the record:
- An ident must be in `set`, and a file's hash in `pictures` (and `icons`).
- **A capture picture missing:** that slot keeps what it shows; the rest of the look goes on, and the look event lists the missing pictures in `missing_captures` (the slots' idents or file names). Only a send puts them there.
- **A scene missing:** nothing is written. It exits with code 3 and `missing` (`missing_scenes` the scenes, `missing_captures` any capture pictures missing too).
- **Everything there:** it writes both slot tables. That is picture header sector 3 (1792..2047) and icon header sectors 3..4 (1920..2175), on the eMMC, and into the RAM copies when Focus View and the chain icons have read them:
  - `0x29900000 + 1792` (m4/focus_emmc.s `HDR`);
  - `0x29A00000 + 1920` (`TBL`).

  Both are read there at every paint (`fe_img` and `fe_hook`), so the change shows at the next paint, with no restart and no firmware change. `test_focus_emmc.py` and `test_block_icons.py` test exactly this.
- **After a change:** the look writes the manifest again with the new slots, and the record too.
- **Other cases:**
  - A file without `nam.slots` leaves the slots alone.
  - A slot that `nam.slots` does not list stays as it is: a look changes only the slots it lists. (HX Edit Unbound lists the slots it remembers; one renamed on the Floor and not read back yet must not lose its picture.) `"<slot>": null` takes a slot's picture off.
  - A store sent before the capture set (no `captures` in the record) keeps its slots, and the rest of the look goes on (editors from before the set list every slot in every look). A changed slot is named in `missing_captures`: it needs a send.
- **RAM state** in the look event: `icons_ram` says what happened to the chain icons: `live`, `next-open` (not loaded yet: they read the new header), `restart` (they show an older store) or `same`.
- Look A only reads the icon header's NAM preset id (1912), never the slot tables.

**Cost.** A Focus View picture at 240 px (Look A) is 225 sectors (115,200 bytes). A 36 px chain icon is 6 sectors (3,072 bytes).
- Today's 17 capture pictures take 2.0 MB, about 1 minute at 36 KB/s.
- The full 108 take 12.8 MB, about 6 minutes: 91 more pictures, **10.8 MB and about 5 minutes more** per send.
- At 256 px it is 12.2 MB, about 5.6 minutes more.
- Room is no problem. The picture store holds about 1160 pictures of 240 px before the icon store, and the icon RAM about 1700 icons of 36 px (MAXSEC 10230).

## What the firmware does with it

- `fe_img` (Focus View): the selected block's preset id gives the picture, via `map` (set A, or set B when the mode word is
  1). For the NAM block (preset id at 1784, minus 1) it asks the block's knob 0 for the capture slot and takes `nam[slot-1]`
  when that is not `0xffff`. The background comes from `slot[preset id]`. The header is read once, at the first call.
- `fe_hook` (signal-flow view): each block's frame gets its picture from the icon store, dimmed 0 % on a bypassed frame,
  with a category-coloured outline.
- A store that is missing, has a wrong magic or fails a read: nothing is drawn, and nothing else changes.

## Test vectors

Header, N = 4, S = 256, 2 pictures, `map = [none, 0, 1, none]`:

```
48585043 0100 0200 0000000000000000 0001 0400 0c004000 ffff 0000 0100 ffff
```

Background section for `slot = [none, 0, 0, none]`, 2 backgrounds at `0x460000`:

```
48584247 0200 8403 00004600 3400 2001 0000 0000 00000000 ff 00 00 ff
```

(The first 40 bytes of `bg_store.section(...)`; 900 sectors = `0x0384`, y0 52 = `0x34`, rows 288 = `0x120`.)

NAM table for NAM preset id 380, capture slot 2 -> picture 1, others none:

```
7d01 000000000000 ffff 0100 ffff ffff
```

Scene table for `{"0": "neon_rain", "5": "synthwave", "129": "dusk"}` with scenes `[synthwave, neon_rain, dusk]` (first 16
bytes; N = 130, scene 1 at stored preset 0, scene 0 at 5):

```
48585342 8200 0000 01ffffffff00ffff
```

Manifest for `{"v": 1, "pictures_sha": "ab"}` (compact JSON, 27 bytes; the CRC last):

```
48584d46 0100 1b00 7b2276223a312c2270696374757265735f736861223a226162227d e8ff45a0
```

