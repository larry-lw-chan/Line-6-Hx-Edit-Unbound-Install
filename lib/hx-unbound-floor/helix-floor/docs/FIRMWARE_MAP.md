# Firmware map: the Helix Floor 3.80.0 as HX Unbound sees it

This is the reference for anyone about to change the Floor firmware builds: where everything lives in memory, which
stock routines our code patches, which Global Settings IDs and editor commands are taken, what is on the eMMC past
Line 6's partitions, and what each build flag does. It exists so that the next feature does not start with a week of
rediscovery, and so that two features cannot quietly claim the same memory or the same setting.

It has two halves that are kept together by a test:

- this page, the explanations, the traps and the history;
- [`firmware_map.json`](firmware_map.json), the exhaustive data: every memory region, patch site, stock routine,
  setting ID, editor command, flag and stage, with its source file and how sure we are.

The big tables on this page are made from the JSON by `python helix-floor/scripts/firmware_map.py doc`; do not edit
them by hand. [`tests/test_firmware_map.py`](../../tests/test_firmware_map.py) fails when two regions overlap, two
patches touch the same stock bytes, two features claim one setting ID or editor command (stock's commands count as
taken), the code names a setting ID the map does not give it, an SDRAM address in `helix-floor/floor` lies in no
region of the map, a build flag the code reads is missing from the map, a constant in the code no longer matches the
map, a module file has changed size since the reference mixes were measured, or these tables are out of date. With the
stock firmware file (`HX_FLOOR_HXF` set) it also checks the map against Line 6's image and rebuilds the reference
option mixes to see that every module lands where the map says. A tool's RAM buffer over Look A's code froze a Floor on
2026-12-02; that check is the reason this map is machine-readable.

What we still do not know, ranked by what an answer would unlock: [FIRMWARE_MAP_UNKNOWNS.md](FIRMWARE_MAP_UNKNOWNS.md).

### How sure each statement is

In the text, and in the "Sure" column of the region, patch-site, stock-routine, setting, command and screen tables, a
statement carries one of five tags (a few screen rows combine two, such as "emulator; Floor?"). The flag, stage, build,
builder-mix, archive-entry and known-overlap tables have no tag column: they give their evidence in words (dates,
test names, sources).

| Tag | Meaning |
|---|---|
| [Floor] | Seen on a real Helix Floor; the text says when and on which build where the sources do. |
| [emulator] | Exercised by an emulator, simulator or offline build test in this repository. |
| [code] | Read from our own source or build scripts, nothing more. |
| [stock] | Checked against Line 6's stock 3.80.0 image; where it is machine-checkable, the stock test checks it. |
| [guess] | An inference, or a statement the sources hedge. |

A tag is never upgraded: a comment in our code that says "measured on the unit" is [code] until a dated Floor note
backs it. Where sources disagree, the sections say so under "Contradictions".

### Words used on this page

| Word | Meaning |
|---|---|
| Main processor | The LPC43xx chip that runs the user interface, USB, MIDI and the eMMC: an ARM Cortex-M4 core plus a smaller Cortex-M0 core that handles the audio stream. |
| The two DSPs | The two ADSP-21469 SHARC chips that do the audio processing. |
| Segment | One piece of the main program that the boot loader copies to a fixed address before starting it. Stock has four (seg0..seg3). |
| Cave | Memory that the stock program does not use, where our build puts its own code. |
| Module | A piece of our own code or data that the build places in a cave. |
| Hook (or patch site) | A place where we change stock bytes, usually so stock code jumps into one of our modules. |
| Trampoline | A short jump written over the start of a stock routine (`ldr.w pc, [pc]` and a 4-byte target), so calls to it go somewhere else first. |
| Literal | A 4-byte address stored next to code; changing it re-points a jump without changing the instructions. |
| Sector | 512 bytes of the eMMC (the Floor's internal storage). |
| Mix | A combination of build options, as in the browser builder's letters S, P, M, N, L. |

### Credit

Look A (the redesigned screens) is savedadodo's work. The slot filter, the settings framework (open PRs #38
and #39) and `NAM_TABLES_SDRAM` are headnoodle's. The screen mirror and DSP meter were ported from HXtra
(wisemandenny). The NAM port builds on nocaseguy's hx-stomp-nam-lite. This map was put together on 2026-12-04 from
origin/main `37bfc61` by reading the sources, the stock image and the project's notes, and brought up to date with
`f30e44e` (PRs #48 and #50 merged) on 2026-12-06; it does not replace [FINDINGS.md](FINDINGS.md), which holds the
history and the measurements.

Sources, in the JSON and in the tables: a path is a file in this repository (`FINDINGS.md:N` is
[FINDINGS.md](FINDINGS.md)); `hx-edit-unbound src/…` is a file in the editor's repository; a PR number points to that
pull request. **"Project notes"** means the project's working notes and the small scripts used to read the stock
image: they are **not in this repository**, so a statement that cites only them can be checked against the code or
the stock image, not against the note.

## Memory: the main processor

The main processor has three kinds of RAM, and every feature we add has to find room in one of them without landing on
something Line 6's program or another feature already uses. Fast on-chip RAM is small and scarce: most of our firmware
code lives there, and the measurements below show how little is left. The large SDRAM has plenty of room at the top,
but our developer tools, Focus View and Look A all keep things there, and that is where the 2026-12-02 freeze happened.
For a new module, this section says where it can go and how much room a given option mix leaves.

| RAM | Addresses | Size | What is there |
|---|---|---|---|
| Local SRAM bank 1 | `0x10000000..0x10020000` | 128 KB | Stock segment 0 (fast code, eMMC routines), then the seg0 cave with our modules [stock] |
| Local SRAM bank 2 | `0x10080000..0x10092000` | 72 KB | Stock data and stacks, stock segment 1 (the RTOS kernel), then our appended modules and Look A [stock] |
| AHB SRAM | `0x20000000..0x20010000` | 64 KB | The audio core (M0): its program (segment 3), its data, two mailboxes shared with the M4 [stock] |
| SDRAM | `0x28000000..0x2a000000` | 32 MB as our tools use it | Stock segment 2 (most of the program), its zeroed data, framebuffers, buffers; the top 7.9 MB is ours [stock] |

The SDRAM's real size is not proven: the memory controller is set up by the boot loader, which is not in the firmware
archive. Our tools have read and written up to `0x29fe0000` on Floors [Floor]. See the unknowns list.

### What stock does at start-up

The reset code at `0x100000e4` sets the vector table to `0x10000000`, sets the start-up stack top to `0x100011e0`,
zeroes `0x10080280..0x10086a30` (bank 2 data) and `0x28156d20..0x285a3210` (4.3 MB of SDRAM data straight after
segment 2), and jumps to segment 1 at `0x10088a30` with the 8 KB `0x10086a30..0x10088a30` as the main task's stack
[stock]. The test checks the five literal words this rests on. Anything we place inside a zeroed range is wiped at
every boot unless it is copied out first; Look A's reset stub (`0x1008e4e0`) does exactly that for the parts it
appends to segment 2, which land at `0x28156d20` inside the zeroed range [code].

Stock has no general heap (no `malloc`): its objects are static, and 31 of the 34 places that create an RTOS task give
it a static stack [stock]. The three task stacks not yet traced (created at `0x100060ec`, `0x280e943a`, `0x280f7e76`)
are why we cannot yet say that nothing of Line 6's is allocated in the top of SDRAM at run time; nothing seen so far
points there [guess]. The stock code names no address above `0x29822b44` (the end of the last static object, a
`main.c` block of statics whose highest named word is `0x29822b28`) [stock], and none in the seg0 cave or the bank-2
tail [stock]. Both scans exclude the unused copy of the DSP program at the start of SDRAM, whose bytes are data: an
older figure in FINDINGS (`0x298f03be`) came from reading that copy as code.

### Where our modules go

`helix-floor/floor/stage_main.py` builds the main program. It grows segment 0 into the **seg0 cave**
(`0x10011870..0x10020000`, 59,280 bytes) in a fixed order: the guard hook (308 bytes), the NAM model tables, the
IR-name title, then while there is room the screen mirror, the DSP meter and the IR filter [code]. Whatever does not
fit, plus the modules that always go there, is appended **after segment 1**, from `0x1008ba38`: the Focus View reader
(2,652 bytes), the clock-stop wrappers (176 bytes), the screen mirror on pedal builds (1,572 bytes), the editor info
module (at most 404 bytes, 416 with the IR filter's name) and the IR filter when the cave is full [code]. Look A
(savedadodo's) does not move: its header module starts at `0x1008cd00`, its reset stub at `0x1008e4e0`, its panel at
`0x1008e540`, and it keeps `0x10091000..0x10092000` free [code]. `stage_look.py` refuses to add Look A when the
appended modules run past `0x1008cd00` [emulator].

`NAM_TABLES_SDRAM=1` (headnoodle's) moves the model tables into the unused DSP-program copy at `0x28001000`, freeing
55,912 bytes of the cave (`0x100119a4..0x1001f40c` in the full builder mix) [emulator]. Nothing reuses that hole yet:
the other modules stay where they were, so the cave's free space at its end does not change [emulator]. Moving the
appended modules into it is the obvious way to give Look A builds room; it has not been done.

### How much room each mix leaves

Measured by building the main program offline for each mix (`firmware_map.py measure`, 2026-12-04) [emulator]. "Bytes
left before Look A's header" counts from the end of segment 1 with our appended modules to `0x1008cd00`; a negative
number means Look A cannot be added. The letters are the browser builder's: P pedal + Lite, M DSP meter + Focus View,
N real names, L Look A.

<!-- TABLE: measured -->
| Mix | What | Seg0 cave bytes free | Bytes left before Look A's header | Look A |
|---|---|---|---|---|
| `plain` | build_floor2.py with no options (cost 3600, no mirror) | 3,576 | 4,460 | not asked |
| `base` | the builder page with every box unticked | 2,004 | 4,268 | not asked |
| `P` | builder: NAM Pedal + Lite | 2,940 | 2,676 | not asked |
| `M` | builder: DSP meter + Focus View | 16 | 1,600 | not asked |
| `PM` | builder: pedal + meter | 952 | 8 | not asked |
| `PMN` | builder: pedal + meter + real names (S, the boot picture, changes nothing here) | 952 | 4 | not asked |
| `ML` | builder: meter + Look A | 16 | 1,600 | fits |
| `PMNL` | builder: everything + Look A (the SPMNL image) | 952 | 4 | fits |
| `PMNL+tables` | everything + Look A + NAM_TABLES_SDRAM=1 (PC build only) | 952 | 4 | fits |
| `ML+filter` | meter + Look A + NAM_IR_FILTER=1 (PC build only) | 16 | 1,012 | fits |
| `PMNL+filter` | everything + Look A + NAM_IR_FILTER=1 (PC build only): DOES NOT FIT | 372 | -8 | **does not fit** |
<!-- END TABLE -->

The pedal + meter mixes leave 8 and 4 bytes; any mix with pedal, meter and the IR filter is 8 bytes over and cannot
take Look A [emulator]. So the next module of any size after segment 1 does not fit a full Look A build until something
moves (the freed table hole above, or a smaller module). Where each module landed in each mix:

<details><summary>Module placements by mix</summary>

<!-- TABLE: placements -->
| Mix | Module | Range | Bytes |
|---|---|---|---|
| `plain` | guard-hook | `0x10011870..0x100119a4` | 308 |
| `plain` | model-tables | `0x100119a4..0x1001f1b4` | 55,312 |
| `plain` | ir-title | `0x1001f1b4..0x1001f208` | 84 |
| `plain` | unbound-info | `0x1008ba38..0x1008bb94` | 348 |
| `base` | guard-hook | `0x10011870..0x100119a4` | 308 |
| `base` | model-tables | `0x100119a4..0x1001f1b4` | 55,312 |
| `base` | ir-title | `0x1001f1b4..0x1001f208` | 84 |
| `base` | screen-mirror | `0x1001f208..0x1001f82c` | 1,572 |
| `base` | clk-stop | `0x1008ba38..0x1008bae8` | 176 |
| `base` | unbound-info | `0x1008bae8..0x1008bc54` | 364 |
| `P` | guard-hook | `0x10011870..0x100119a4` | 308 |
| `P` | model-tables | `0x100119a4..0x1001f40c` | 55,912 |
| `P` | ir-title | `0x1001f40c..0x1001f484` | 120 |
| `P` | clk-stop | `0x1008ba38..0x1008bae8` | 176 |
| `P` | screen-mirror | `0x1008bae8..0x1008c10c` | 1,572 |
| `P` | unbound-info | `0x1008c10c..0x1008c28c` | 384 |
| `M` | guard-hook | `0x10011870..0x100119a4` | 308 |
| `M` | model-tables | `0x100119a4..0x1001f1b4` | 55,312 |
| `M` | ir-title | `0x1001f1b4..0x1001f208` | 84 |
| `M` | screen-mirror | `0x1001f208..0x1001f82c` | 1,572 |
| `M` | dsp-meter | `0x1001f82c..0x1001fff0` | 1,988 |
| `M` | focus-view-reader | `0x1008ba38..0x1008c494` | 2,652 |
| `M` | clk-stop | `0x1008c494..0x1008c544` | 176 |
| `M` | unbound-info | `0x1008c544..0x1008c6c0` | 380 |
| `PM` | guard-hook | `0x10011870..0x100119a4` | 308 |
| `PM` | model-tables | `0x100119a4..0x1001f40c` | 55,912 |
| `PM` | ir-title | `0x1001f40c..0x1001f484` | 120 |
| `PM` | dsp-meter | `0x1001f484..0x1001fc48` | 1,988 |
| `PM` | focus-view-reader | `0x1008ba38..0x1008c494` | 2,652 |
| `PM` | clk-stop | `0x1008c494..0x1008c544` | 176 |
| `PM` | screen-mirror | `0x1008c544..0x1008cb68` | 1,572 |
| `PM` | unbound-info | `0x1008cb68..0x1008ccf8` | 400 |
| `PMN` | guard-hook | `0x10011870..0x100119a4` | 308 |
| `PMN` | model-tables | `0x100119a4..0x1001f40c` | 55,912 |
| `PMN` | ir-title | `0x1001f40c..0x1001f484` | 120 |
| `PMN` | dsp-meter | `0x1001f484..0x1001fc48` | 1,988 |
| `PMN` | focus-view-reader | `0x1008ba38..0x1008c494` | 2,652 |
| `PMN` | clk-stop | `0x1008c494..0x1008c544` | 176 |
| `PMN` | screen-mirror | `0x1008c544..0x1008cb68` | 1,572 |
| `PMN` | unbound-info | `0x1008cb68..0x1008ccfc` | 404 |
| `ML` | guard-hook | `0x10011870..0x100119a4` | 308 |
| `ML` | model-tables | `0x100119a4..0x1001f1b4` | 55,312 |
| `ML` | ir-title | `0x1001f1b4..0x1001f208` | 84 |
| `ML` | screen-mirror | `0x1001f208..0x1001f82c` | 1,572 |
| `ML` | dsp-meter | `0x1001f82c..0x1001fff0` | 1,988 |
| `ML` | focus-view-reader | `0x1008ba38..0x1008c494` | 2,652 |
| `ML` | clk-stop | `0x1008c494..0x1008c544` | 176 |
| `ML` | unbound-info | `0x1008c544..0x1008c6c0` | 380 |
| `PMNL` | guard-hook | `0x10011870..0x100119a4` | 308 |
| `PMNL` | model-tables | `0x100119a4..0x1001f40c` | 55,912 |
| `PMNL` | ir-title | `0x1001f40c..0x1001f484` | 120 |
| `PMNL` | dsp-meter | `0x1001f484..0x1001fc48` | 1,988 |
| `PMNL` | focus-view-reader | `0x1008ba38..0x1008c494` | 2,652 |
| `PMNL` | clk-stop | `0x1008c494..0x1008c544` | 176 |
| `PMNL` | screen-mirror | `0x1008c544..0x1008cb68` | 1,572 |
| `PMNL` | unbound-info | `0x1008cb68..0x1008ccfc` | 404 |
| `PMNL+tables` | guard-hook | `0x10011870..0x100119a4` | 308 |
| `PMNL+tables` | tables-hole | `0x100119a4..0x1001f40c` | 55,912 |
| `PMNL+tables` | ir-title | `0x1001f40c..0x1001f484` | 120 |
| `PMNL+tables` | dsp-meter | `0x1001f484..0x1001fc48` | 1,988 |
| `PMNL+tables` | focus-view-reader | `0x1008ba38..0x1008c494` | 2,652 |
| `PMNL+tables` | clk-stop | `0x1008c494..0x1008c544` | 176 |
| `PMNL+tables` | screen-mirror | `0x1008c544..0x1008cb68` | 1,572 |
| `PMNL+tables` | unbound-info | `0x1008cb68..0x1008ccfc` | 404 |
| `PMNL+tables` | model-tables | `0x28001000..0x2800ea68` | 55,912 |
| `ML+filter` | guard-hook | `0x10011870..0x100119a4` | 308 |
| `ML+filter` | model-tables | `0x100119a4..0x1001f1b4` | 55,312 |
| `ML+filter` | ir-title | `0x1001f1b4..0x1001f208` | 84 |
| `ML+filter` | screen-mirror | `0x1001f208..0x1001f82c` | 1,572 |
| `ML+filter` | dsp-meter | `0x1001f82c..0x1001fff0` | 1,988 |
| `ML+filter` | focus-view-reader | `0x1008ba38..0x1008c494` | 2,652 |
| `ML+filter` | clk-stop | `0x1008c494..0x1008c544` | 176 |
| `ML+filter` | unbound-info | `0x1008c544..0x1008c6c8` | 388 |
| `ML+filter` | ir-filter | `0x1008c6c8..0x1008c90c` | 580 |
| `PMNL+filter` | guard-hook | `0x10011870..0x100119a4` | 308 |
| `PMNL+filter` | model-tables | `0x100119a4..0x1001f40c` | 55,912 |
| `PMNL+filter` | ir-title | `0x1001f40c..0x1001f484` | 120 |
| `PMNL+filter` | dsp-meter | `0x1001f484..0x1001fc48` | 1,988 |
| `PMNL+filter` | ir-filter | `0x1001fc48..0x1001fe8c` | 580 |
| `PMNL+filter` | focus-view-reader | `0x1008ba38..0x1008c494` | 2,652 |
| `PMNL+filter` | clk-stop | `0x1008c494..0x1008c544` | 176 |
| `PMNL+filter` | screen-mirror | `0x1008c544..0x1008cb68` | 1,572 |
| `PMNL+filter` | unbound-info | `0x1008cb68..0x1008cd08` | 416 |
<!-- END TABLE -->

</details>

### The top of SDRAM

Everything of ours that lives in SDRAM sits above stock's last object (`0x29822b44`):

| Range | Who | Lives |
|---|---|---|
| `0x28001000..` (about 56 KB) | NAM model tables with `NAM_TABLES_SDRAM=1`, inside the unused DSP-program copy | in the image [Floor] (headnoodle's unit, 2026-12-03) |
| `0x29900000..0x29f00000` | Focus View: store header, scene table, editor info manifest buffer, picture and background caches, chain-icon store copy | run time [Floor] |
| `0x29f00000..0x29f20000` | Developer tools' stubs and the bulk-write helper (`auto/`) | run time, until restart [code] |
| `0x29f20000..0x29f60000` | eMMC tools' transfer buffer (`auto/floor_emmc.py`) | during a transfer [Floor] |
| `0x29f60000..0x29fa17e0` | Look A: boot module, level meters, font, far panel, graphic-EQ state | run time, copied out at boot [Floor] |
| `0x29fa17e0..0x2a000000` | Nobody | free [code] |

Look A's graphic-EQ state at `0x29fa0000..0x29fa17e0` (`m4/look_panel.c`) is missing from `m4/look_a.json` and from
`auto/floor_emmc.py`'s comment, which both say Look A ends at `0x29fa0000` [code]. No tool writes there today.

### The full region list

Indentation (·) shows a region that lies inside the one above it. "When" says which build option or tool brings it.

<!-- TABLE: regions-arm -->
| Region | Range | Size | Owner | When | What | Sure |
|---|---|---|---|---|---|---|
| `local-sram-1` | `0x10000000..0x10020000` | 128 KB | hardware |  | Local SRAM bank 1 of the LPC43xx main processor (fast on-chip RAM, 128 KB). Stock loads segment 0 at its start; our build fills the rest. | code |
| · `seg0-stock` | `0x10000000..0x10011870` | 70 KB | stock |  | Segment 0 of the main program as Line 6 ships it: the vector table (0x10000000), the start-up stack (top 0x100011e0), and code and data that run from fast RAM (the eMMC … | stock |
| · · `stock-m4-vectors` | `0x10000000..0x100000e4` | 228 B | stock |  | M4 vector table (VTOR=0x10000000). | stock |
| · · `stock-m4-reset` | `0x100000e4..0x100001e0` | 252 B | stock |  | Reset code, helpers, literal pool, fault stubs. | stock |
| · · `stock-m4-msp-stack` | `0x100001e0..0x100011e0` | 4,096 B | stock |  | Handler-mode (MSP) stack, 4 KB, grows down from 0x100011e0; painted 0xFF by the seg1 entry. | stock |
| · · `stock-seg0-code` | `0x100011e0..0x10011870` | 65 KB | stock |  | Fast-RAM driver code, rodata and veneers (end of seg0). | stock |
| · `seg0-cave` | `0x10011870..0x10020000` | 57 KB | nam-core |  | The seg0 cave: the unused rest of bank 1 (59,280 bytes). stage_main.py grows segment 0 into it, in a fixed order: guard hook, model tables, IR-name title, then (while … | Floor |
| · · `nam-guard-hook` | `0x10011870..0x100119a4` | 308 B | nam-core |  | Guard HOOK (arm_guards.build), 308 B, first thing in the cave at a fixed address: DSP budget (9000 units), block cap, big-slot cap; labels hook 0x10011870, avail … | emulator |
| · · · `arm-cave-hook-guards` | `0x10011870..0x10011950` | 224 B | nam-core | NAM main-program builds | HOOK: block-count / big-slot guard code (224 B) reached from the trampoline at 0x28135070. | emulator |
| `local-sram-2` | `0x10080000..0x10092000` | 72 KB | hardware |  | Local SRAM bank 2 (72 KB). Stock keeps data, a stack and segment 1 in it; the last 26 KB are not used by stock and hold our appended modules and Look A. | code |
| · `bank2-stock-data` | `0x10080000..0x10088a30` | 34 KB | stock |  | Stock data: the eMMC card struct at 0x10080000, data the reset code zeroes (0x10080280..0x10086a30), then 0x2000 bytes handed to segment 1's entry … | stock |
| · · `stock-bank2-sdmmc-state` | `0x10080000..0x10080280` | 640 B | stock |  | Not zeroed by reset: sdmmc driver state at 0x10080000 and the main-task id at 0x1008025c. | stock |
| · · · `stock-emmc-card-struct` | `0x10080000..0x10080254` | 596 B | stock |  | eMMC card struct, MINIMUM extent: the last known field is the sector count word at +0x250; true size unknown | Floor |
| · · `stock-bank2-bss` | `0x10080280..0x10086a30` | 25 KB | stock |  | Zeroed bss: IPC pointers, sdmmc block pool 0x10080718..0x10081b20, task stacks, kernel data, TCB array 0x10086280..0x10086a30 (41 x 0x30). | stock |
| · · `stock-main-task-stack` | `0x10086a30..0x10088a30` | 8,192 B | stock |  | Main task stack, 8 KB, grows down from 0x10088a30 (PSP). | stock |
| · `seg1-stock` | `0x10088a30..0x1008ba38` | 12 KB | stock |  | Segment 1 as Line 6 ships it (12,296 bytes): code and data, entered from the reset code at 0x10088a30. | stock |
| · · `stock-seg1-kernel` | `0x10088a30..0x10089a38` | 4,104 B | stock |  | seg1: the RTOS kernel code. | stock |
| · · `stock-seg1-buffers` | `0x10089a38..0x1008ba38` | 8,192 B | stock |  | Two 0x1000 buffers at the end of seg1 used by sysEcom/USB code (0x2810bf34). | stock |
| · `seg1-tail` | `0x1008ba38..0x10092000` | 25 KB | shared |  | After segment 1: the 26,056 bytes of bank 2 that stock leaves alone. stage_main.py appends modules from its start (Focus View reader, clock-stop wrappers, screen mirror … | Floor |
| · · `focus-emmc-module` | `0x1008ba38..0x1008c494` | 2,652 B | focus-view | NAM_EMMC_ART=1 (needs NAM_DSP_METER=1) | focus_emmc module, 2652 B at the fixed address after seg1 (fe_hook +0, fe_img +0x540, literals +0x880, fp_ret +0x9f0, fe_pre +0xa00) | Floor |
| · · · `focus-emmc-dm-cfg-p` | `0x1008c2b8..0x1008c2bc` | 4 B | focus-view | NAM_EMMC_ART=1 | dm_cfg_p: the meter's dm_cfg address, written by the build (inside the focus_emmc module) | code |
| · · · `focus-emmc-focus-fill-p` | `0x1008c2bc..0x1008c2c0` | 4 B | focus-view | NAM_EMMC_ART=1 | the meter's focus_fill\|1 (inside the focus_emmc module) | code |
| · · · `focus-emmc-fi-state` | `0x1008c2c0..0x1008c2c4` | 4 B | focus-view | NAM_EMMC_ART=1 | fi_state: icon store 0/1/2 (inside the focus_emmc module) | code |
| · · · `focus-emmc-dim-table` | `0x1008c2c4..0x1008c2e4` | 32 B | focus-view | NAM_EMMC_ART=1 | dim table 4 x {shift, mask}, poked live to tune (inside the focus_emmc module) | code |
| · · · `focus-emmc-fe-fbs` | `0x1008c2e4..0x1008c2ec` | 8 B | focus-view | NAM_EMMC_ART=1 | fe_fbs: 2 framebuffers seen (inside the focus_emmc module) | code |
| · · · `focus-emmc-fe-rows` | `0x1008c2ec..0x1008c3ec` | 256 B | focus-view | NAM_EMMC_ART=1 | fe_rows: per framebuffer 32 words 'border drawn at' (inside the focus_emmc module) | code |
| · · · `focus-emmc-fe-state` | `0x1008c3ec..0x1008c3f0` | 4 B | focus-view | NAM_EMMC_ART=1 | fe_state: picture store 0/1/2 (inside the focus_emmc module) | code |
| · · · `focus-emmc-fe-cached` | `0x1008c3f0..0x1008c3f4` | 4 B | focus-view | NAM_EMMC_ART=1 | fe_cached (inside the focus_emmc module) | code |
| · · · `focus-emmc-fe-bgcached` | `0x1008c3f4..0x1008c3f8` | 4 B | focus-view | NAM_EMMC_ART=1 | fe_bgcached (inside the focus_emmc module) | code |
| · · · `focus-emmc-fe-sbstate` | `0x1008c3f8..0x1008c3fc` | 4 B | focus-view | NAM_EMMC_ART=1 | fe_sbstate (inside the focus_emmc module) | code |
| · · · `focus-emmc-fp-ret` | `0x1008c428..0x1008c42c` | 4 B | focus-view | NAM_EMMC_ART=1 | fp_ret word (fe_pre's return into the meter) (inside the focus_emmc module) | code |
| · · `look-a-header` | `0x1008cd00..0x1008e4e0` | 6,112 B | look-a | Look A | Look A header module (title bar, block tiles, I/O tiles; code, LUT, state words, io_row[16]); today 6112 B (0x17E0) = the whole room up to the reset stub, 0 bytes spare | code |
| · · `look-a-reset` | `0x1008e4e0..0x1008e540` | 96 B | look-a | Look A | look_reset copy stub run from the reset code (copies the LAA1 blob parts, then jumps to the stock zeroing 0x10000145); today 64 B, room 96 B, 32 B spare | code |
| · · `look-a-panel` | `0x1008e540..0x10091000` | 10 KB | look-a | Look A | Look A screen module near part (non-FAR code, branch table, state words, .data: known[64], tints, seen[2][6][3]); today 10892 B (0x2A8C, ends 0x10090FCC), CODE_LIMIT … | code |
| · · `seg1-tail-reserve` | `0x10091000..0x10092000` | 4,096 B | nobody | Look A | The top 4 KB of bank 2, which Look A's build keeps free on purpose (stage_look.py stops the screen module at 0x10091000). | code |
| `ahb-sram` | `0x20000000..0x20010000` | 64 KB | hardware |  | AHB SRAM (64 KB), the home of the Cortex-M0 audio core's program and data. | code |
| · `seg3-stock` | `0x20000000..0x200066c4` | 25 KB | stock |  | Segment 3 as Line 6 ships it: the audio core's program. | stock |
| · `look-a-m0` | `0x200066d0..0x20006800` | 304 B | look-a | Look A | Look A audio core (M0) hooks appended to segment 3: pre 0x200066D0, idle 0x200066F4, boot 0x20006728; today 132 B (0x84, ends 0x20006754), room 304 B to 0x20006800 (the … | code |
| · `ahb-stock-data` | `0x20006800..0x20010000` | 38 KB | stock |  | The audio core's own data (zeroed at start), and buffers named from the main core (0x2000c000, 0x2000c400). Stock code names 70 addresses from 0x20006800 up. | stock |
| · · `stock-m0-bss` | `0x20006800..0x20009570` | 11 KB | stock |  | M0 zeroed bss. | stock |
| · · `stock-m0-main-stack` | `0x20009570..0x20009970` | 1,024 B | stock |  | M0 main task stack (0x400). | stock |
| · · `stock-m0-msp-stack` | `0x2000be00..0x2000c000` | 512 B | stock |  | M0 handler (MSP) stack, top 0x2000c000. | stock |
| · · `stock-ipc-mailbox-a` | `0x2000c000..0x2000c20c` | 524 B | stock |  | IPC mailbox: 12-byte header + 0x200 payload, shared by M4 and M0. | stock |
| · · `stock-ipc-mailbox-b` | `0x2000c400..0x2000c60c` | 524 B | stock |  | Second IPC mailbox, same layout. | stock |
| `sdram` | `0x28000000..0x2a000000` | 32,768 KB | hardware |  | The SDRAM (32 MB as our tools use it). | Floor |
| · `seg2-stock` | `0x28000000..0x28156d20` | 1,371 KB | stock |  | Segment 2 as Line 6 ships it (1.34 MB): most of the main program's code and data, loaded into SDRAM. | stock |
| · · `e2-copy` | `0x28000000..0x2807bdc0` | 495 KB | stock |  | The first 507,328 bytes of segment 2: a byte-for-byte copy of the DSP program (Entry 2) that no code reads. It is data, not ARM code. | stock |
| · · · `tables-sdram-zone` | `0x28001000..0x2807bdc0` | 491 KB | nam-core | NAM_TABLES_SDRAM=1 | Where NAM_TABLES_SDRAM=1 puts the NAM model tables: inside the unused DSP-program copy, clear of its first 4 KB. | Floor |
| · · · · `arm-sdram-tables` | `0x28001000..0x28010a68` | 62 KB | nam-core | NAM_TABLES_SDRAM=1 | Table 1, Table 2 and relocated browser lists (55,912 B with NAM Pedal and Lite models; 55,312 B without) placed in the unused Entry 2 copy instead of the seg0 cave. | Floor |
| · · · · · `nam-tables-sdram-home-4models` | `0x28001000..0x2800ea68` | 54 KB | nam-core | NAM_TABLES_SDRAM=1 NAM_PEDAL=1 NAM_LAYERS=1 | NAM_TABLES_SDRAM=1 with NAM_PEDAL=1 NAM_LAYERS=1 (4 models): Table 1 0x28001000, Table 2 0x280036c4, lists 0x2800c4e8 / 0x2800d748 / folder 0x2800e9a8 (192 B); cave hole … | code |
| · · · · · · `nam-tables-sdram-home-plain` | `0x28001000..0x2800e810` | 54 KB | nam-core | NAM_TABLES_SDRAM=1 | NAM_TABLES_SDRAM=1, one-model (plain) mix: Table 1 0x28001000, Table 2 0x280036a0, lists 0x2800c440 / 0x2800d610 / folder 0x2800e7e0, copied from the cave (whose 55,312 … | code |
| · · `stock-sdram-code` | `0x2807bdc0..0x28156d20` | 875 KB | stock |  | Main M4 code, rodata and veneers (rest of seg2). | stock |
| · · · `stock-settings-long-labels` | `0x28097c58..0x28098acb` | 3,699 B | stock |  | Long setting labels, 27 bytes x IDs 0..0x88 (end computed) | code |
| · · · `stock-settings-short-labels` | `0x28098acc..0x2809993f` | 3,699 B | stock |  | Short setting labels, 27 bytes x IDs 0..0x88 (end computed) | code |
| · · · `stock-partition-table` | `0x281160dc..0x2811619c` | 192 B | stock |  | eMMC partition table, 16 records of 12 bytes; its index table starts at 0x2811619c | code |
| · `sdram-bss` | `0x28156d20..0x285a3210` | 4,401 KB | stock |  | Stock's zeroed data in SDRAM (4.3 MB), cleared by the reset code. The Global Settings store (0x284e80ac) is in here. | stock |
| · · `stock-home-view` | `0x2818c21c..0x2818e41c` | 8,704 B | stock |  | Home view object, 0x2200 bytes | Floor |
| · · `stock-file-service-table` | `0x281c500c..0x281c5214` | 520 B | stock |  | USB file service table, ten 52-byte slots (520 bytes) | code |
| · · `stock-editor-command-table` | `0x281c927c..0x281c9c2c` | 2,480 B | stock |  | Editor service command table, 20 B for each of commands 0..0x7b | code |
| · · `stock-settings-store-a` | `0x284e66fc..0x284e6990` | 660 B | stock |  | Floor settings store A: 15 records of 0x2c B for IDs 150..164 (ends where store B starts) | stock |
| · · `stock-settings-store-b` | `0x284e6990..0x284e6bf8` | 616 B | stock |  | Floor settings store B: 14 records of 0x2c B for IDs 190..203 (ends where store C starts) | stock |
| · · `stock-settings-store-c` | `0x284e6bf8..0x284e8098` | 5,280 B | stock |  | Floor settings store C: 132 records of 40 B for IDs 250..381 (ends at the settings mutex) | stock |
| · · `stock-settings-table` | `0x284e80ac..0x284e9614` | 5,480 B | stock |  | Global settings table: 137 rows of 40 bytes (IDs 0..136), value at row+0xC. | stock |
| · `sdram-stock-high` | `0x285a3210..0x29822b44` | 18,942 KB | stock |  | Stock's fixed objects above the zeroed data: the two screen framebuffers (0x285a3f50, 0x2865f750), a 16 MB region from 0x2871b950, UI and stream structures up to … | stock |
| · · `stock-isp-block-buf` | `0x285a3210..0x285a3410` | 512 B | stock |  | uiIspUpdate one-block eMMC buffer. | stock |
| · · `stock-l6linkbc-ring` | `0x285a3410..0x285a3550` | 320 B | stock |  | l6LinkBC ring, 4 x 0x50. | stock |
| · · `stock-l6linkbc-buf` | `0x285a3550..0x285a3750` | 512 B | stock |  | l6LinkBC 0x200-byte transfer buffer. | stock |
| · · `stock-variax-bufs` | `0x285a3750..0x285a3f50` | 2,048 B | stock |  | variax.c stream buffers (2 x 0x400; split GUESS, end = next object). | stock |
| · · `stock-lcd-fb0` | `0x285a3f50..0x2865f750` | 750 KB | stock |  | LCD frame buffer 0, 800x480x16 bit. | stock |
| · · `stock-lcd-fb1` | `0x2865f750..0x2871af50` | 750 KB | stock |  | LCD frame buffer 1, 800x480x16 bit. | stock |
| · · `stock-gfx-block-buf1` | `0x2871af50..0x2871b150` | 512 B | stock |  | Graphics 1-block eMMC buffer. | stock |
| · · `stock-gfx-block-buf4` | `0x2871b150..0x2871b950` | 2,048 B | stock |  | Graphics 4-block eMMC buffer. | stock |
| · · `stock-gfx-resource-image` | `0x2871b950..0x2971b950` | 16,384 KB | stock |  | 16 MB graphics resource image read from eMMC (32768 blocks from block 0x1327c). | stock |
| · · `stock-gfx-manager-table` | `0x2971b950..0x2971d764` | 7,700 B | stock |  | graphicsManager table, 0x604-byte entries (count 5 inferred from the gap). | stock |
| · · `stock-view-widgets` | `0x2971d764..0x2971dbd4` | 1,136 B | stock |  | Static UI widget objects of one full-screen view. | stock |
| · · `stock-main-image-buf` | `0x2971dbd4..0x2981dbd4` | 1,024 KB | stock |  | main.c 1 MB eMMC image buffer (2048 blocks). | stock |
| · · `stock-main-block-buf4` | `0x2981dbd4..0x2981e3d4` | 2,048 B | stock |  | main.c 4-block buffer. | stock |
| · · `stock-main-block-buf1a` | `0x2981e3d4..0x2981e5d4` | 512 B | stock |  | main.c 1-block buffer. | stock |
| · · `stock-main-block-buf32` | `0x2981e5d4..0x298225d4` | 16 KB | stock |  | main.c 32-block buffer. | stock |
| · · `stock-main-block-buf1b` | `0x298225d4..0x298227d4` | 512 B | stock |  | main.c 1-block buffer. | stock |
| · · `stock-main-block-buf1c` | `0x298227d4..0x298229d4` | 512 B | stock |  | main.c 1-block buffer. | stock |
| · · `stock-main-statics` | `0x298229d4..0x29822b44` | 368 B | stock |  | main.c statics and boot/update screen widgets; 0x29822b44 is the highest address any stock static object reaches. | stock |
| · `sdram-top` | `0x29822b44..0x2a000000` | 8,053 KB | shared |  | The top 7.9 MB of SDRAM, which no stock code names. Everything of ours that lives in SDRAM is here: the Focus View store copies and caches from 0x29900000, the developer … | Floor |
| · · `ram-art-pics` | `0x29900000..0x29eff800` | 6,142 KB | live-tools | auto/floor_ram_art.py | All HX Edit pictures in RAM (end = assert limit CODE-0x1800); read at every Focus View paint until power cycle. | Floor |
| · · `focus-hdr` | `0x29900000..0x29901800` | 6,144 B | focus-view | NAM_EMMC_ART=1 | Picture-store header copy (12 sectors), read once a boot at the first Focus View paint; kept until power cycle. | code |
| · · · `focus-hdr-capture-slots` | `0x29900700..0x29900800` | 256 B | focus-view | NAM_EMMC_ART=1; written by auto/floor_look.py | Capture slot table in the picture-store header copy: u16 picture[128] by NAM capture slot (header +1792; +1784 holds the NAM block's id + 1). | emulator |
| · · · `focus-bg-hdr` | `0x29900800..0x29901800` | 4,096 B | focus-view | NAM_EMMC_ART=1 | Background section inside HDR (HDR + BG_HDR 2048); look_panel_live/floor_look/floor_emmc_art rewrite its rows (+14) and mode (+16) in place. | code |
| · · · · `look-a-bg-header-use` | `0x29900800..0x29900810` | 16 B | look-a | Look A | BG_AT: the focus_emmc picture module's "HXBG" background header in RAM (focus_emmc's HDR copy at 0x29900000 + 2048); Look A reads the magic and rewrites the word at +12 … | code |
| · · `focus-stb` | `0x29902000..0x29902400` | 1,024 B | focus-view | NAM_EMMC_ART=1 | Per-preset scene table copy (2 sectors), read at the first background. | code |
| · · `unbound-info-mfbuf` | `0x29904000..0x29905000` | 4,096 B | unbound-info | NAM_UNBOUND_INFO=1 | Manifest copy (8 sectors) read at every editor command 0x4f; contents stay. | code |
| · · `focus-cache` | `0x29910000..0x29930000` | 128 KB | focus-view | NAM_EMMC_ART=1 | One Focus View picture, S <= 256 checked: 256 sectors at most. | code |
| · · `ram-background-cache` | `0x29940000..0x29a00000` | 768 KB | focus-view | NAM_EMMC_ART=1 | BGCACHE: one background (BGMAX 0xc0000 bytes drawn; a read is at most 1,024 sectors = 0x80000 B). | emulator |
| · · · `focus-bgcache` | `0x29940000..0x299c0000` | 512 KB | focus-view | NAM_EMMC_ART=1 (store with an HXBG section) | One background; the read is capped at 1024 sectors (0x80000), so BGMAX 0xc0000 is never reached. | code |
| · · `focus-icon-tbl` | `0x29a00000..0x29f00000` | 5,120 KB | focus-view | NAM_EMMC_ART=1 | Block-icon store copy: 10 header sectors + up to MAXSEC 10230 picture sectors; also read by Look A. | code |
| · · `sharc-img` | `0x29a00000..0x29b10000` | 1,088 KB | live-tools | auto/floor_sharc.py stage/boot | floor_sharc staged LDR image (<= 0x110000). Overlaps the icon store copy TBL: hazard on NAM_EMMC_ART builds. | Floor |
| · · · `focus-icon-capture-slots` | `0x29a00780..0x29a00880` | 256 B | focus-view | NAM_EMMC_ART=1; written by auto/floor_look.py | Capture slot table in the chain-icon store header copy: u16 picture[128] by NAM capture slot (header +1920; +1912 holds the NAM block's preset id). | emulator |
| · · `io-meter-live-stub` | `0x29e00000..0x29e00020` | 32 B | live-tools | auto/io_meter_live.py | io_meter_live.py word-copy stub (pattern-checked), during a call; inside TBL's maximum range. | code |
| · · `io-meter-live-dst` | `0x29e10000..0x29e20000` | 64 KB | live-tools | auto/io_meter_live.py | io_meter_live.py copy target (<= 0x10000, not pattern-checked), during a call; inside TBL's maximum range. | code |
| · · `live-bulk` | `0x29f00800..0x29f00868` | 104 B | live-tools | auto/floor_poke.py enable_bulk (every write tool) | live_bulk.bin (104 B), command 0x50's params check until power cycle once any tool calls enable_bulk. | Floor |
| · · `dev-emmc-art` | `0x29f01000..0x29f010ec` | 236 B | live-tools | dev mode: uploaded / used through the mirror's 0x50 poke | emmc_art module (pre-built-in Focus View picture from eMMC); alternative to dev-ram-art at the same address | Floor |
| · · `dev-ram-art` | `0x29f01000..0x29f010ac` | 172 B | live-tools | dev mode: uploaded / used through the mirror's 0x50 poke | ram_art module (Focus View picture from SDRAM table); alternative to dev-emmc-art at the same address | Floor |
| · · `ram-floor-emmc-stub` | `0x29f02000..0x29f02080` | 128 B | live-tools | auto/floor_emmc.py at run time | floor_emmc.py's stub calling the stock sector read/write (code + literals 44 B) and its result words at STUB + 0x40 (up to 16, read_many); STUB + 0x100 <= BUF is … | emulator |
| · · · `emmc-stub` | `0x29f02000..0x29f0202c` | 44 B | live-tools | auto/floor_emmc.py (and every tool using it) | floor_emmc.py sector read/write stub (44 B), during a call. | code |
| · · · `emmc-result` | `0x29f02040..0x29f02080` | 64 B | live-tools | auto/floor_emmc.py | floor_emmc.py result words (up to 16), during a call. | code |
| · · `patch-atomic-stub` | `0x29f02100..0x29f0212c` | 44 B | live-tools | auto/floor_poke.py patch_atomic (most tools) | patch_atomic's interrupt-masked store stub (44 B for 4 words), during a call. | code |
| · · `look-header-live-stub` | `0x29f02200..0x29f02220` | 32 B | live-tools | auto/look_header_live.py | look_header_live.py local-SRAM copy stub, during a call. | code |
| · · `look-panel-live-relay` | `0x29f02300..0x29f02320` | 32 B | live-tools | auto/look_panel_live.py | look_panel_live.py widget-setter relay stub, during a call. | code |
| · · `sharc-stub` | `0x29f03000..0x29f03234` | 564 B | live-tools | auto/floor_sharc.py | sharc_ramboot.bin (564 B); after `spawn` a task sleeps forever inside it until power cycle. Overlaps clk_fix: hazard. | code |
| · · `clk-fix-w1` | `0x29f03000..0x29f03080` | 128 B | live-tools | auto/clk_fix.py on | clk_fix.py wrapper 1; stock tempo sites jump here until off/power cycle. Overlaps floor_sharc's stub: hazard. | code |
| · · `clk-fix-w2` | `0x29f03080..0x29f03100` | 128 B | live-tools | auto/clk_fix.py on | clk_fix.py wrapper 2, as W1. | code |
| · · `clk-fix-counters` | `0x29f03200..0x29f03208` | 8 B | live-tools | auto/clk_fix.py on | clk_fix.py debug counters, written by the wrappers. | code |
| · · `trace-send-wrapper` | `0x29f03300..0x29f03334` | 52 B | live-tools | auto/trace_send.py on | trace_send.py wrapper of the DSP sender, hooked until off. | code |
| · · `trace-send-log` | `0x29f03400..0x29f03610` | 528 B | live-tools | auto/trace_send.py on | trace_send.py ring: index + 32 records of 16 B. | code |
| · · `sharc-ctl` | `0x29f05000..0x29f050a0` | 160 B | live-tools | auto/floor_sharc.py | floor_sharc control block, stream objects and class. | code |
| · · `evlog-ring` | `0x29f06000..0x29f06410` | 1,040 B | live-tools | auto/floor_evlog.py install | floor_evlog key-event ring. | code |
| · · `evlog-copy-dst` | `0x29f06800..0x29f06810` | 16 B | live-tools | auto/floor_evlog.py, auto/floor_homefix.py | 16-byte read-back target of copy16 (floor_evlog, floor_homefix), during a call. | code |
| · · `evlog-copy-stub` | `0x29f06c00..0x29f06c18` | 24 B | live-tools | auto/floor_evlog.py, auto/floor_homefix.py | copy16 stub, during a call. | code |
| · · `evlog-stub` | `0x29f07000..0x29f070a4` | 164 B | live-tools | auto/floor_evlog.py install | event_log.bin, jumped to from dm_event until uninstall. | code |
| · · `homefix-rt` | `0x29f07400..0x29f0745c` | 92 B | live-tools | auto/floor_homefix.py delay\\|knob\\|inval\\|refresh on | One of rt_delay/rt_knob/rt_inval/rt_refresh (max 92 B), hooked until off. | code |
| · · `homefix-swallow` | `0x29f07c00..0x29f07ccc` | 204 B | live-tools | auto/floor_homefix.py swallow on | dm_event2.bin, hooked until off. | code |
| · · `homefix-pre` | `0x29f08000..0x29f08058` | 88 B | live-tools | auto/floor_homefix.py pre on | fe_pre.bin, hooked until off. | code |
| · · `sharc-task-stack` | `0x29f10000..0x29f12000` | 8,192 B | live-tools | auto/floor_sharc.py spawn | Stack of the task floor_sharc.py spawn creates; the task never ends. | code |
| · · `focus-live-va` | `0x29f1c000..0x29f1ca5c` | 2,652 B | live-tools | NAM_EMMC_ART=1 + auto/floor_emmc_art.py bg-live | Dev-mode copy of the focus module (2652 B), veneered from the installed one until power cycle. | code |
| · · `emmc-tool-buffer` | `0x29f20000..0x29f60000` | 256 KB | live-tools | auto/floor_emmc.py at run time (developer tools, Send to … | The eMMC tools' transfer buffer (512 sectors = 256 KB): auto/floor_emmc.py copies sectors through it. It must end below Look A's boot module. | Floor |
| · · `look-header-live-copy` | `0x29f40000..0x29f42000` | 8,192 B | live-tools | auto/look_header_live.py | look_header_live.py read-back buffer (n <= 0x2000), during a call; never coexists with the eMMC buffer. | code |
| · · `look-a-boot` | `0x29f60000..0x29f68000` | 32 KB | look-a | Look A | Look A boot module (code, lb_delay 0x29F609AE, .data: lb_status/lb_ticks/lb_background, moves[192][4], moved, task stack 0x1800 B, event[2]); today 13392 B (0x3450, ends … | code |
| · · · `look-a-boot-status` | `0x29f61038..0x29f61044` | 12 B | look-a | Look A | Boot module words lb_status (0x29F61038; 0 waiting, 1 started, 2 on, 3 no free task, 4 task did not start, 0x100+n refused), lb_ticks (0x29F6103C), lb_background … | code |
| · · `look-a-meters` | `0x29f70000..0x29f72000` | 8,192 B | look-a | Look A | Look A level meter module (io_meter: +0 b.w im_present, +4 old present, +8 b.w im_delay, +12 old delay, code and data); today 4272 B (0x10B0, ends 0x29F710B0), LIMIT … | code |
| · · · `look-a-meters-data` | `0x29f71020..0x29f710b0` | 144 B | look-a | Look A | Meter variables: place[9] 0x29F71020 (12 B each), peak[2] 0x29F7108C, shown[2] 0x29F71094, red[2] 0x29F7109C, last_count 0x29F710A4, quiet 0x29F710A8, phase 0x29F710AC | code |
| · · `look-a-font` | `0x29f80000..0x29f8f000` | 60 KB | look-a | Look A | Look A header font "LAF5" (8 atlases + I/O name table, 4-bit alpha); today 56096 B (0xDB20, ends 0x29F8DB20), FONT_LIMIT 0xF000, 5344 B spare | code |
| · · `look-a-lift-keep` | `0x29f8f000..0x29f8f680` | 1,664 B | look-a | Look A | Lifted-block row keep buffer: rows of a lifted block's picture that reach into the title bar, saved before the header is drawn and put back after (max 16 rows x 52 px x … | emulator |
| · · `look-a-panel-far` | `0x29f90000..0x29fa0000` | 64 KB | look-a | Look A | Look A screen module far part (FAR menu-screen functions, dial_q quadrant table, art run-length drawings, corner tables, name_font atlas, SLOW data: strip state, … | code |
| · · `look-a-geq-state` | `0x29fa0000..0x29fa17e0` | 6,112 B | look-a | Look A | Global EQ column state GEQ_STATE: seen[i] key per plot column per frame buffer (2 frames x 764 columns x 4 B = 6112 B); outside the 0x29F60000..0x29FA0000 range other … | code |
| · · `dsp-meter-module` | (moves) |  | dsp-meter | NAM_DSP_METER=1 | DSP meter + Focus View toggle, 1988 B; e.g. 0x1001f484 in the lite16_14 / Look A SPMNL mix (others 0x1001f82c, 0x1001f2dc, 0x1001f3b0); holds RAM state dm_imgs +1592 (42 … | code |
| `screen-mirror-module` | (moves) |  | screen-mirror | NAM_SCREEN_MIRROR=1 (set in every browser-builder mix) | screen mirror 1572 B (spy variant 1752 B); seg0 cave, or after seg1 when NAM_PEDAL: e.g. 0x1008c544 in pedal mixes (0x1001f208 in FOCUS15..27); RAM state fm_seq +992 .. | Floor |
| · · `clk-stop-module` | (moves) |  | clk-stop | NAM_CLK_STOP=1 (set in every browser-builder mix) | two clock-stop wrappers, 176 B, after seg1 behind focus_emmc when present: e.g. 0x1008c494 in pedal/lite/Look A mixes (0x1008c0ac in FOCUS20); no RAM variables | Floor |
| · · `unbound-info-module` | (moves) |  | unbound-info | NAM_UNBOUND_INFO unset or != 0 (default on) | unbound info (cmd 0x4f): 308 B code + table, 368..404 B measured, budget INFO_MODULE_MAX 404 below Look A at 0x1008cd00; e.g. | code |
| `ir-filter-module` | (moves) |  | ir-filter | NAM_IR_FILTER=1 (never set by the builder) | IR / NAM slot filter 580 B (if_cls class table 128 B at +452); seg0 cave if it fits, else after seg1 behind unbound info; no build placement seen in the notes | code |
| · · `nam-table1` | `0x100119a4..0x10014044` | 9,888 B | nam-core |  | New Table 1 (model -> preset id, DSP cost), 12 B x rows: plain mix 824 rows = 9,888 B at 0x100119a4 (range given); 4-model mix 827 rows = 9,924 B at the same address. | code |
| · · `nam-table2` | `0x10014044..0x1001cde4` | 35 KB | nam-core |  | New Table 2 (model -> short name, category, class, param counts), 44 B x rows: plain mix 36,256 B at 0x10014044 (range given); 4-model mix 36,388 B at 0x10014068. | code |
| · · `nam-browser-lists` | `0x1001cde4..0x1001f1b4` | 9,168 B | nam-core |  | Relocated browser lists (11,0) and (11,2) (95 items x 48 B = 4,560 B each) and the new NAM folder (12,2) (48 B), plain mix at 0x1001cde4 / 0x1001dfb4 / 0x1001f184 (range … | code |
| · · `nam-ir-title` | `0x1001f1b4..0x1001f208` | 84 B | nam-core |  | IR-name title caves A and B (ir_title.build): plain mix 84 B (1 pid), caveA 0x1001f1b4, caveB 0x1001f1d6 (range given); 4-model mix 120 B at 0x1001f40c / 0x1001f440; … | code |
<!-- END TABLE -->

### Known overlaps between our own tools

The check allows an overlap only if it is on this list, with what happens and what would fix it. Each one is between
developer tools (`helix-floor/floor/auto/`) or between such a tool and a build feature; none is between two parts of
a normal build. They were found by reading the code on 2026-12-04 and have not been triggered on a Floor [code]. When
one is fixed, the check fails until it is taken off the list in `firmware_map.json`.

<!-- TABLE: known-overlaps -->
| One | Other | What happens | What would fix it |
|---|---|---|---|
| `ram-art-pics` | `focus-hdr` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `ram-art-pics` | `focus-bg-hdr` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `ram-art-pics` | `look-a-bg-header-use` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `ram-art-pics` | `focus-stb` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `ram-art-pics` | `unbound-info-mfbuf` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `ram-art-pics` | `focus-cache` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `ram-art-pics` | `ram-background-cache` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `ram-art-pics` | `focus-bgcache` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `ram-art-pics` | `focus-icon-tbl` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `ram-art-pics` | `sharc-img` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `ram-art-pics` | `io-meter-live-stub` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `ram-art-pics` | `io-meter-live-dst` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `focus-icon-tbl` | `sharc-img` | auto/floor_sharc.py stages a DSP image at 0x29a00000, the address where an NAM_EMMC_ART=1 build keeps its copy of the chain-icon store. | move IMG to RAM nobody claims, or make floor_sharc.py refuse while the icon store copy is loaded |
| `focus-icon-tbl` | `io-meter-live-stub` | auto/io_meter_live.py puts its stub and its copy target inside the icon store copy's reserved range. | move the tool's addresses above 0x29f00000, or check both against the free-RAM pattern |
| `focus-icon-tbl` | `io-meter-live-dst` | auto/io_meter_live.py puts its stub and its copy target inside the icon store copy's reserved range. | move the tool's addresses above 0x29f00000, or check both against the free-RAM pattern |
| `sharc-stub` | `clk-fix-w1` | auto/clk_fix.py (wrappers at 0x29f03000 / 0x29f03080, counters at 0x29f03200) and auto/floor_sharc.py (stub 0x29f03000..0x29f03234) use the same RAM, and neither checks … | give one of them another address; clk_fix.py is superseded by NAM_CLK_STOP=1 and could be retired |
| `sharc-stub` | `clk-fix-w2` | auto/clk_fix.py (wrappers at 0x29f03000 / 0x29f03080, counters at 0x29f03200) and auto/floor_sharc.py (stub 0x29f03000..0x29f03234) use the same RAM, and neither checks … | give one of them another address; clk_fix.py is superseded by NAM_CLK_STOP=1 and could be retired |
| `sharc-stub` | `clk-fix-counters` | auto/clk_fix.py (wrappers at 0x29f03000 / 0x29f03080, counters at 0x29f03200) and auto/floor_sharc.py (stub 0x29f03000..0x29f03234) use the same RAM, and neither checks … | give one of them another address; clk_fix.py is superseded by NAM_CLK_STOP=1 and could be retired |
| `clk-fix-site-1` | `clk-stop-window-28090a78` | auto/clk_fix.py is the live test version of the clock-stop fix that NAM_CLK_STOP=1 now builds in (every builder image has it). | retire clk_fix.py, or make it refuse when the site is not stock |
| `clk-fix-site-2` | `clk-stop-window-28090a90` | auto/clk_fix.py is the live test version of the clock-stop fix that NAM_CLK_STOP=1 now builds in (every builder image has it). | retire clk_fix.py, or make it refuse when the site is not stock |
| `clk-fix-site-3` | `clk-stop-window-28090aa4` | auto/clk_fix.py is the live test version of the clock-stop fix that NAM_CLK_STOP=1 now builds in (every builder image has it). | retire clk_fix.py, or make it refuse when the site is not stock |
| `clk-fix-site-4` | `clk-stop-window-28090c10` | auto/clk_fix.py is the live test version of the clock-stop fix that NAM_CLK_STOP=1 now builds in (every builder image has it). | retire clk_fix.py, or make it refuse when the site is not stock |
| `clk-fix-site-5` | `clk-stop-window-28090c28` | auto/clk_fix.py is the live test version of the clock-stop fix that NAM_CLK_STOP=1 now builds in (every builder image has it). | retire clk_fix.py, or make it refuse when the site is not stock |
| `clk-fix-site-6` | `clk-stop-window-28090c3c` | auto/clk_fix.py is the live test version of the clock-stop fix that NAM_CLK_STOP=1 now builds in (every builder image has it). | retire clk_fix.py, or make it refuse when the site is not stock |
| `dsp-meter-value-text` | `pr38-tramp-0x280941c0` | Open PR #38 (headnoodle's settings framework) puts its own trampoline on the value-text function, where main has the DSP meter's (and Look A re-points that one's literal … | PR #38 has to chain to, or take over from, the meter's hook and leave Look A a literal to re-point; see the Global Settings section |
| `pr38-tramp-0x280941c0` | `look-a-value-text-literal` | Open PR #38 (headnoodle's settings framework) puts its own trampoline on the value-text function, where main has the DSP meter's (and Look A re-points that one's literal … | PR #38 has to chain to, or take over from, the meter's hook and leave Look A a literal to re-point; see the Global Settings section |
| `ram-art-pics` | `focus-hdr-capture-slots` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `ram-art-pics` | `focus-icon-capture-slots` | auto/floor_ram_art.py, the pictures-in-RAM tool of 2026-11-14, fills 0x29900000..0x29eff800 with its pictures. | make floor_ram_art.py refuse on a build that has the Focus View module (the build's .live.json says so), or retire the tool: the eMMC picture store replaced it |
| `focus-icon-capture-slots` | `sharc-img` | auto/floor_sharc.py stages a DSP image at 0x29a00000, the address where an NAM_EMMC_ART=1 build keeps its copy of the chain-icon store. | move IMG to RAM nobody claims, or make floor_sharc.py refuse while the icon store copy is loaded |
<!-- END TABLE -->

The audio core's AHB SRAM: stock's segment 3 ends at `0x200066c4` and its data starts at `0x20006800`; Look A puts a
small part in between (`0x200066d0..0x20006800`) [code]. Nothing else of ours uses AHB SRAM.

### Before changing this

- Do not place anything in SDRAM below `0x29822b44` or in the zeroed range `0x28156d20..0x285a3210` without copying it
  out at boot: stock owns the first, and the reset code wipes the second.
- A new module after segment 1 must end before `0x1008cd00` in every mix that can take Look A; run
  `firmware_map.py measure STOCK.hxf` and look at the "before Look A" column, which is 4 bytes in the full builder mix.
- Every RAM address a tool or module uses belongs in `firmware_map.json` with a `code_check` tying it to the constant in
  the code, so moving either one into another region fails the test instead of freezing a Floor.
- The top of SDRAM is shared by run-time tools that do not check each other; add a new tool's buffer to the map first
  and let the check find the clash.
- The SDRAM size and the three untraced RTOS task stacks are unproven; until they are settled, keep new SDRAM users in
  the ranges our tools have already used on Floors.

## Hook points: where we change stock code

A hook is a place where our build (or a tool, at run time) changes Line 6's bytes so that the stock program does
something else: usually it jumps into one of our modules and comes back. Two features that change the same stock bytes
will break each other, often only in the one combination nobody tried. This section lists every such place we know of,
what stock had there and what it becomes, so a new feature can see whether its chosen site is free.

### How our hooks are made

| Way | What changes | Example |
|---|---|---|
| Trampoline | The first 8 bytes of a stock routine become `ldr.w pc, [pc]` and our address; our code replays the 8 bytes and continues. | DSP meter on the value-text routine `0x280941c0` [code] |
| Literal swap | A stored address next to an existing jump is changed; the instructions stay. | Look A re-points the meter's trampoline literal at `0x280941c4` at run time [code] |
| Window | A short run of instructions inside a routine becomes a jump to a wrapper that does the old work plus ours. | clock-stop fix, six 12-byte windows from `0x28090a78` [code] |
| Table entry | A pointer in a stock table (a view's paint or key handler, a command's check routine) is replaced. | Look A's home paint and key handlers [code] |
| Data | Stock data (a count, a table address, a label) is changed in the image. | NAM model table pointers and row count from `0x28134d70` [code] |

Build-time hooks are written by the stage scripts, almost all of which first check that the bytes are still stock and
refuse otherwise (`asserts_stock` in the JSON). Run-time hooks are written over USB by a module at boot (Look A) or by a
developer tool; those check the bytes they expect, which may be another feature's hook rather than stock. The stock
test hashes the original bytes at every build-time site in Line 6's image, so a site that does not hold what the map
says fails [stock]. Sites in our own modules or in RAM data have no stock bytes to hash ("—" below).

### Shared sites

Some sites carry two features on purpose, each named in the other's `shares_site_with`:

| Site | First | Then | How they agree |
|---|---|---|---|
| UI event post `0x2808b668` | DSP meter's Focus View toggle, or the screen mirror's event spy (one or the other) | Look A re-points the trampoline's literal at `0x2808b66c` and calls the old target | Look A checks a trampoline is there first [code] |
| Value text `0x280941c0` | DSP meter's trampoline | Look A re-points its literal at `0x280941c4` | as above [code] |
| System delay literal `0x28156af4` | Look A's tick | `auto/io_meter_live.py` checks for the stock value and refuses otherwise | [code] |
| Focus View dimming words `0x1008c2cc`, `0x1008c2dc` | Look A's boot module | `auto/look_header_live.py` refuses when already on | [code] |

Open PR #38 (headnoodle's settings framework) puts its own trampoline on `0x280941c0`, where main has the meter's;
the check lists that clash so it is visible until the PR is reconciled (see Global Settings).

### Every hook on main

<!-- TABLE: hooks -->
| Site | Bytes | Owner | Stock has | Becomes | Put in at | Sure | Stock checked |
|---|---|---|---|---|---|---|---|
| `0x10000118` | 4 | look-a | bl 0x10000144 (reset code's call of its zeroing routine, r0/r1 range) | bl 0x1008E4E0 (look_reset) | build | stock | hash |
| `0x1001f684` | 8 | focus-view | our meter code at meter+512: ldr.w r3,[pc,#x]; blx r3; str r0,[sp,#0x80] (the call of stock paint 0x280d6be8) | ldr.w pc,[pc]; .word fe_pre\|1 (double-Home exit fix; fe_pre returns to meter+520 via fp_ret) | build | code | — |
| `0x1001f6a0` | 12 | focus-view | our meter code at meter+540: adr.w r3,dm_cfg; ldrb r3,[r3,#2]; cbz; bl focus_fill | mov r0,r5; mov r1,r4; bl fe_hook; nop; nop | build | code | — |
| `0x1001f8ae` | 4 | look-a | meter module's black fill movw r3,#288 (40f22013; Focus rows 52..339) at FILL_AT+2, FILL_AT 0x1001F8AC in layout dm_cfg 0x1001FB34; written as two words at FILL_AT … | movw r3,#248 (40f2f803) | runtime | code | — |
| `0x1001f8be` | 10 | focus-view | our meter code at meter+1082 focus_img (10 B at 2 mod 4, nop first): push {r5-r7,lr}; sub sp,#0x28 | nop; ldr.w pc,[pc]; .word fe_img\|1 | build | code | — |
| `0x1001fc56` | 4 | look-a | as look-a-fill-fb34, FILL_AT 0x1001FC54 in layout dm_cfg 0x1001FEDC | movw r3,#248 (40f2f803) | runtime | code | — |
| `0x1008c0bc` | 2 | look-a | PICTURE_AT: focus_emmc movs r2,#196 (Focus View picture centre row; bytes c422) | movs r2,#177 (b122) | runtime | emulator | — |
| `0x1008c2cc` | 8 | look-a | FE_CFG+0x14: focus_emmc picture module's dimming (shift, mask) for state 1 (bypassed) | {1, 0x3DEF} = half bright | runtime | code | — |
| `0x1008c2cc` | 8 | live-tools | picture module dimming words for state 1 (FE_CFG + 0x14) | (1, 0x3def) | runtime | code | — |
| `0x1008c2dc` | 8 | look-a | FE_CFG+0x24: focus_emmc picture module's dimming (shift, mask) for state 3 (bypassed) | {1, 0x3DEF} = half bright | runtime | code | — |
| `0x1008c2dc` | 8 | live-tools | dimming words for state 3 (FE_CFG + 0x24) | (1, 0x3def) | runtime | code | — |
| `0x1008c42c` | 4 | look-a | WIPE_WORD: spare zero word before fe_pre | 248*1600 | runtime | code | — |
| `0x1008c460` | 4 | look-a | WIPE_AT: fe_pre mov.w r2,#288*1600 (cleanup on leaving Focus View; 4ff4e122) | ldr.w r2,[pc,#-0x38] (5ff83820, reads WIPE_WORD) | runtime | code | — |
| `0x1008c484` | 4 | look-a | PROBE_AT: fe_pre's PROBE0 = 180*1600+300 (Focus View leftover probe) | same value written (PROBE_NEW = PROBE_OLD); check 9 refuses otherwise | runtime | code | — |
| `0x1008e558` | 4 | live-tools | look_panel's onward present target | io_meter present entry | runtime | code | — |
| `0x200009a6` | 4 | look-a | movs r0,#1; add sp,#12 (audio core start-up's last two instructions) | bl 0x20006728 (boot: calls idle, then returns as the start-up would) | build | stock | hash |
| `0x200009b8` | 4 | look-a | literal 0x200045C9 (I2S stop pointer the start-up hands the USB audio context) | 0x200066F5 (idle\|1) | build | stock | hash |
| `0x200034b4` | 4 | look-a | bl 0x200007A8 (stream start's mutex take) | bl 0x200066D0 (pre) | build | stock | hash |
| `0x2808b668` | 8 | dsp-meter | UI event post (event*): calls every listener of the event's class under list mutex 0x28175a08 | trampoline to dm_event (Focus View Home toggle). ALTERNATIVE to screen-mirror-spy-event-post at the same site: both assert stock bytes here, so a build with both stops … | build | Floor | hash |
| `0x2808b668` | 8 | screen-mirror | UI event post (event*) | ldr.w pc,...; fm_spy (logs events to the spy ring, then the stock post). ALTERNATIVE to dsp-meter-event-post (Focus View): the spy trampoline is written first and … | build | Floor | hash |
| `0x2808b66c` | 4 | look-a | literal of the event post trampoline at 0x2808B668, installed by the DSP meter dm_event / screen mirror fm_spy (not a trampoline in stock: stock starts f8b50546); check … | lp_post (VA+156); old target at VA+160 | runtime | stock | hash |
| `0x2808cfd8` | 8 | look-a | rectangle fill routine, first 8 B 82b02de9f04782b0 | ldr.w pc,[pc]; .word 0x1008E575 (hook_fill, screen module VA+52, thumb) | runtime | stock | hash |
| `0x2808db28` | 8 | look-a | slider setter, first 8 B 30b5044683b06d46 | ldr.w pc,[pc]; .word 0x1008E551 (hook_slider, screen module VA+16, thumb) | runtime | stock | hash |
| `0x2808e008` | 8 | look-a | text widget setter (widget, x, y), first 8 B 30b5044687b004ad | ldr.w pc,[pc]; .word 0x1008E541 (hook_text, screen module VA+0, thumb) | runtime | stock | hash |
| `0x2808e56c` | 8 | look-a | picture widget paint (canvas, clip, widget), first 8 B 70b5144686b00546 | ldr.w pc,[pc]; .word 0x1008E579 (lp_picture, screen module VA+56, thumb) | runtime | stock | hash |
| `0x2808e678` | 8 | look-a | image widget setter, first 8 B 30b5044687b004ad | ldr.w pc,[pc]; .word 0x1008E545 (hook_image, screen module VA+4, thumb) | runtime | stock | hash |
| `0x2808eab4` | 8 | look-a | rect widget position setter, first 8 B 30b5044687b004ad | ldr.w pc,[pc]; .word 0x1008E549 (hook_rect, screen module VA+8, thumb) | runtime | stock | hash |
| `0x2808eb24` | 8 | look-a | rect widget size setter (widget, w, h), first 8 B 30b5044687b004ad | ldr.w pc,[pc]; .word 0x1008E54D (hook_size, screen module VA+12, thumb) | runtime | stock | hash |
| `0x28090a78` | 12 | live-tools | tempo-send call sequence (bl ...; ldrb/cmp/bne) | ldr.w pc to clk_fix W1 | runtime | code | hash |
| `0x28090a78` | 12 | clk-stop | 12-B window in clock-stop listener A (0x28090970): [movs r1][bl 0x2813ae68][ldrb r3,[r4]][cmp r3,#4][bne ...] | keeps the first 2 B (movs r1,#imm), then ldr.w pc,[pc,#4]; nop; .word wrapA\|1 (wrapper brackets the tempo revert with 0x28148154 like tap tempo) | build | Floor | hash |
| `0x28090a90` | 12 | live-tools | tempo-send call sequence (bl ...; ldrb/cmp/bne) | ldr.w pc to clk_fix W1 | runtime | code | hash |
| `0x28090a90` | 12 | clk-stop | 12-B window in clock-stop listener A (0x28090970): [movs r1][bl 0x2813ae68][ldrb r3,[r4]][cmp r3,#4][bne ...] | ldr.w pc,[pc,#4]; nop; nop; .word wrapA\|1 (wrapper brackets the tempo revert with 0x28148154 like tap tempo) | build | Floor | hash |
| `0x28090aa4` | 12 | live-tools | tempo-send call sequence (bl ...; ldrb/cmp/bne) | ldr.w pc to clk_fix W1 | runtime | code | hash |
| `0x28090aa4` | 12 | clk-stop | 12-B window in clock-stop listener A (0x28090970): [movs r1][bl 0x2813ae68][ldrb r3,[r4]][cmp r3,#4][bne ...] | keeps the first 2 B (movs r1,#imm), then ldr.w pc,[pc,#4]; nop; .word wrapA\|1 (wrapper brackets the tempo revert with 0x28148154 like tap tempo) | build | Floor | hash |
| `0x28090c10` | 12 | live-tools | tempo-send call sequence (bl ...; ldrb/cmp/bne) | ldr.w pc to clk_fix W2 | runtime | code | hash |
| `0x28090c10` | 12 | clk-stop | 12-B window in clock-stop listener B (0x28090b08): [movs r1][bl 0x2813ae68][ldrb r3,[r4]][cmp r3,#4][bne ...] | keeps the first 2 B (movs r1,#imm), then ldr.w pc,[pc,#4]; nop; .word wrapB\|1 (wrapper brackets the tempo revert with 0x28148154 like tap tempo) | build | Floor | hash |
| `0x28090c28` | 12 | live-tools | tempo-send call sequence (bl ...; ldrb/cmp/bne) | ldr.w pc to clk_fix W2 | runtime | code | hash |
| `0x28090c28` | 12 | clk-stop | 12-B window in clock-stop listener B (0x28090b08): [movs r1][bl 0x2813ae68][ldrb r3,[r4]][cmp r3,#4][bne ...] | ldr.w pc,[pc,#4]; nop; nop; .word wrapB\|1 (wrapper brackets the tempo revert with 0x28148154 like tap tempo) | build | Floor | hash |
| `0x28090c3c` | 12 | live-tools | tempo-send call sequence (bl ...; ldrb/cmp/bne) | ldr.w pc to clk_fix W2 | runtime | code | hash |
| `0x28090c3c` | 12 | clk-stop | 12-B window in clock-stop listener B (0x28090b08): [movs r1][bl 0x2813ae68][ldrb r3,[r4]][cmp r3,#4][bne ...] | keeps the first 2 B (movs r1,#imm), then ldr.w pc,[pc,#4]; nop; .word wrapB\|1 (wrapper brackets the tempo revert with 0x28148154 like tap tempo) | build | Floor | hash |
| `0x2809372c` | 4 | dsp-meter | literal 0x280d6be9 = home view paint pointer, loaded by ldr r0 at 0x28093590 and passed to the view registrar at 0x28093592 | (meter base + dm_paint) \| 1 | build | Floor | hash |
| `0x280941c0` | 8 | dsp-meter | value-text function (id, value*, out, size) -> 0: push.w {r4-r9,lr}; vpush {d8} | ldr.w pc,[pc,#-0]; .word dm_text\|1 (dm_text replays the 8 B and continues at 0x280941c8) | build | Floor | hash |
| `0x280941c4` | 4 | look-a | literal of the value-text trampoline at 0x280941C0, the DSP meter's dm_text (stock prologue 2de9f0432ded028b, not a trampoline); check 13 requires a trampoline to local … | lp_text (VA+108); old target at VA+112 | runtime | stock | hash |
| `0x28098426` | 27 | dsp-meter | long label of setting ID 74 (table 0x28097c58, 27 B per ID, IDs 0..0x88): empty | "DSP Meter\nBlocks" NUL-padded to 27 B | build | stock | hash |
| `0x280988ca` | 27 | look-a | empty (all-zero) long label of setting id 118 | "Model List\nView" padded with zeros | runtime | stock | hash |
| `0x280988e5` | 27 | look-a | empty (all-zero) long label of setting id 119 | "Name Entry\nKeyboard" padded with zeros | runtime | stock | hash |
| `0x28098936` | 27 | dsp-meter | long label of setting ID 122 (table 0x28097c58, 27 B per ID, IDs 0..0x88): empty | "DSP Meter\nPaths" NUL-padded to 27 B | build | stock | hash |
| `0x2809929a` | 27 | dsp-meter | short label of setting ID 74 (table 0x28098acc, 27 B per ID, IDs 0..0x88): empty | "DSP Meter\nBlocks" NUL-padded to 27 B | build | stock | hash |
| `0x2809973e` | 27 | look-a | empty (all-zero) short label of setting id 118 | "Model List\nView" padded with zeros | runtime | stock | hash |
| `0x28099759` | 27 | look-a | empty (all-zero) short label of setting id 119 | "Name Entry\nKeyboard" padded with zeros | runtime | stock | hash |
| `0x280997aa` | 27 | dsp-meter | short label of setting ID 122 (table 0x28098acc, 27 B per ID, IDs 0..0x88): empty | "DSP Meter\nPaths" NUL-padded to 27 B | build | stock | hash |
| `0x280ac164` | 8 | nam-core | SITE_A block title: ldrb r3,[r6,#12]; cmp r3,#15; beq.w 0x280ac374 | ldr.w pc, [pc, #0]; .word caveA\|1 | build | emulator | hash |
| `0x280ad37c` | 6 | nam-core | SITE_B knob changed: ldrb r3,[r5,#12]; cmp r3,#15; beq 0x280ad38e | b.w 0x28135078 (relay) + nop | build | emulator | hash |
| `0x280ad38e` |  | nam-core | redraw path of the block title | IR-title hook (redraws only for knob 0, or knob 6 of subcategory 1); length and current presence not given in these sources | build | code |  |
| `0x280c3e8c` |  | dsp-meter | Preferences table; page 2 slots after Auto Impedance (127) and Link Dual Cabs (136) are empty (0x17e) | first two empty page-2 slots = IDs 74 (DSP Meter / Blocks) and 122 (DSP Meter / Paths); exact entry offsets not given in the source | build | Floor |  |
| `0x280c3e9c` | 2 | dsp-meter | Preferences page 2 slot 3: 0x17e (empty) | 74 (DSP Meter Blocks) | build | stock | hash |
| `0x280c3e9e` | 2 | dsp-meter | Preferences page 2 slot 4: 0x17e (empty) | 122 (DSP Meter Paths) | build | stock | hash |
| `0x280c3ea0` | 2 | look-a | u16 382 (empty Preferences page 2 slot) | 118 (written last) | runtime | stock | hash |
| `0x280c3ea2` | 2 | look-a | u16 382 (empty Preferences page 2 slot) | 119 (written last) | runtime | stock | hash |
| `0x280d0c78` | 8 | look-a | preset list routine that sets the first preset shown (view+0x5C) and fills the eight, first 8 B 2de9f04700f59756 | ldr.w pc,[pc]; .word 0x1008E5ED (lp_window, screen module VA+172, thumb) | runtime | stock | hash |
| `0x280e01dc` | 4 | nam-core | TAB2_CNT_INSN movw ip, #823 | movw ip, #824+n | build | stock | hash |
| `0x280e027c` | 4 | nam-core | literal word TAB2_BASE_PTR = stock Table 2 base 0x280e0280 | new Table 2 address | build | stock | hash |
| `0x280ee594` | 8 | screen-mirror | editor command registrations (called once at boot from 0x28093404): push {r3,lr}; bl 0x280f0528; bl 0x280f01a4; ... | ldr.w pc,[pc,#-0]; .word fm_regall\|1 (fm_regall replays 0x280f0528, 0x280f01a4, continues at 0x280ee59e, then registers 0x52/0x51/0x50). | build | Floor | hash |
| `0x280ee594` | 8 | unbound-info | editor command registrations: push {r3,lr}; bl 0x280f0528; bl 0x280f01a4; ... | ldr.w pc,[pc,#-0]; .word ui_regall\|1 (ui_regall calls ui_impl = fm_regall when the mirror is built, else ui_stock which replays the registrations; then registers 0x4f). | build | emulator | hash |
| `0x28114d8c` |  | dfu-probe | reset tail of 0x28114d88 (only internal branches reach it) | jump to the probe, which writes "BootIntoDfu!" to 0x1001ff00, then waits 2 s and resets as stock | build | Floor |  |
| `0x28114d9c` | 8 | dfu-probe | bl 0x28110b60; b 0x28114d8c; nop (update-mode branch of the reset routine) | ldr.w pc,[pc]; .word 0x10011871 (probe writes "BootIntoDfu!" to 0x1001ff00 then continues as stock) | build | Floor | hash |
| `0x281342d0` | 4 | nam-core | BLIST_PTR_TAB slot 44 (11,0) list pointer | relocated list address | build | stock | hash |
| `0x281342d8` | 4 | nam-core | BLIST_PTR_TAB slot 46 (11,2) list pointer | relocated list address | build | stock | hash |
| `0x281342e8` | 4 | nam-core | BLIST_PTR_TAB slot 50 (12,2) list pointer (empty in stock) | new NAM folder list address | build | stock | hash |
| `0x28134400` | 4 | nam-core | BLIST_CNT_TAB slot 44 (11,0) item count | 95 plain / 98 with 4 models | build | code | hash |
| `0x28134408` | 4 | nam-core | BLIST_CNT_TAB slot 46 (11,2) item count | 95 plain / 98 with 4 models | build | code | hash |
| `0x28134418` | 4 | nam-core | BLIST_CNT_TAB slot 50 (12,2) item count | 1 plain / 4 with 4 models | build | code | hash |
| `0x281344b0` | 4 | nam-core | SUBCAT_CNT[12] (Amp) = 2 | 3 | build | stock | hash |
| `0x281349e0` | 26 | nam-core | SUBCAT_NAMES category 12 slot 2, empty (26 zero bytes) | "NAM" + zeros | build | code | hash |
| `0x28134d70` | 4 | nam-core | literal word = stock Table 1 base 0x2813520c (TAB1_BASE_PTRS) | new Table 1 address (cave 0x100119a4, or 0x28001000 with NAM_TABLES_SDRAM=1) | build | stock | hash |
| `0x28134da8` | 4 | nam-core | TAB1_CNT_M1_INSNS movw r1, #822 | movw r1, #count-1 | build | stock | hash |
| `0x28134db8` | 4 | nam-core | literal word TAB1_END_PTR = 0x281378a0 (base + 12 x 823) | new base + 12 x new count | build | stock | hash |
| `0x28134dbc` | 4 | nam-core | literal word = stock Table 1 base 0x2813520c (TAB1_BASE_PTRS) | new Table 1 address (cave 0x100119a4, or 0x28001000 with NAM_TABLES_SDRAM=1) | build | stock | hash |
| `0x28134dc0` | 4 | nam-core | TAB1_CNT_INSN movw r0, #823 | movw r0, #824+n (n extra models) | build | stock | hash |
| `0x28134dd4` | 4 | nam-core | literal word = stock Table 1 base 0x2813520c (TAB1_BASE_PTRS) | new Table 1 address (cave 0x100119a4, or 0x28001000 with NAM_TABLES_SDRAM=1) | build | stock | hash |
| `0x28134e32` | 4 | nam-core | TAB1_CNT_M1_INSNS movw r12, #822 | movw r12, #count-1 | build | stock | hash |
| `0x28134ec8` | 4 | nam-core | literal word = stock Table 1 base 0x2813520c (TAB1_BASE_PTRS) | new Table 1 address (cave 0x100119a4, or 0x28001000 with NAM_TABLES_SDRAM=1) | build | stock | hash |
| `0x28134eda` | 4 | nam-core | TAB1_CNT_M1_INSNS movw r12, #822 | movw r12, #count-1 | build | stock | hash |
| `0x28134f80` | 4 | nam-core | literal word = stock Table 1 base 0x2813520c (TAB1_BASE_PTRS) | new Table 1 address (cave 0x100119a4, or 0x28001000 with NAM_TABLES_SDRAM=1) | build | stock | hash |
| `0x28135070` | 8 | nam-core | TRAMP: head of the stock budget check (new DSP cost total <= 9000 -> 1); callers availability pass (ret 0x2814b7fe) and move/paste check 0x2811de44 (ret 0x2811de74) | ldr.w pc, [pc, #0]; .word 0x10011871 (guard HOOK) | build | emulator | hash |
| `0x28135078` | 8 | nam-core | RELAY: the old budget check's tail (movhi/movls/bx lr/nop), dead once its head jumps | ldr.w pc, [pc, #0]; .word caveB\|1 | build | emulator | hash |
| `0x2813ae68` | 8 | live-tools | the DSP message sender's first 8 bytes | ldr.w pc to 0x29f03300 | runtime | code | hash |
| `0x28147dc8` | 8 | ir-filter | core assignment: push {r4-r7,lr}; sub sp,#0x14; movs r3,#0; mov r4,r0 | ldr.w pc -> if_core (replays, rest at 0x28147dd0) | build | stock | hash |
| `0x28147e94` | 8 | ir-filter | core assignment, block kind 7: push.w {r4-r8,lr}; sub sp,#0x20; movs r7,#0 | ldr.w pc -> if_core7 (rest at 0x28147e9c) | build | stock | hash |
| `0x28148a84` | 8 | ir-filter | movs r3,#0; b.w 0x28148908; nop (model assignment stub) | ldr.w pc -> if_assign | build | stock | hash |
| `0x28148a8c` | 8 | ir-filter | movs r3,#1; b.w 0x28148908; nop (joystick on selected block, editor set-model) | ldr.w pc -> if_assign1 | build | stock | hash |
| `0x2814ae30` | 8 | ir-filter | add r1,sp,#0x4c; mov r0,sb; bl 0x28122a48 (parameter step inside 0x2814ad70) | ldr.w pc,[pc]; .word if_step\|1 (returns to 0x2814ae38) | build | stock | hash |
| `0x281567b4` | 4 | ir-filter | word of the DSP send veneer at 0x281567b0 (ldr.w pc,[pc,#-0]; .word 0x1000dfa1) | if_send\|1 (first 4 B of the veneer kept) | build | stock | hash |
| `0x28156874` | 4 | look-a | literal of the frame present trampoline at 0x28156870 (stock ldr.w pc,[pc], literal 0x100032F9); check 8 only requires the preceding ldr.w pc,[pc] and a local thumb … | lp_present (VA+20); old target saved at VA+24; then VA+24 -> im_present (meters), meter+4 = old | runtime | stock | hash |
| `0x28156af4` | 4 | look-a | literal of the system delay trampoline at 0x28156AF0 (ldr.w pc,[pc]), stock 0x1008971D | 0x29F609AF (lb_delay) | build | stock | hash |
| `0x28156af4` | 4 | live-tools | system delay branch target 0x1008971d | io_meter tick entry | runtime | code | hash |
| `0x2817535c` | 4 | look-a | model list paint 0x280CB84D (check 16 refuses if not the stock target) | lp_models (VA+76) | runtime | code | — |
| `0x28175360` | 4 | look-a | model list show/hide 0x280CBA0D (check 16 refuses if not the stock target) | lp_ml (VA+116) | runtime | code | — |
| `0x28175374` | 4 | look-a | preset list paint 0x280D12B9 (check 16 refuses if not the stock target) | lp_presets (VA+60) | runtime | code | — |
| `0x28175378` | 4 | look-a | preset list show/hide 0x280D1391 (check 16 refuses if not the stock target) | lp_pl (VA+96) | runtime | code | — |
| `0x281753bc` | 4 | look-a | Global Settings paint 0x280C40B1 (check 16 refuses if not the stock target) | lp_settings (VA+68) | runtime | code | — |
| `0x281753c0` | 4 | look-a | GS show/hide handler 0x280C4131 (check 16 refuses if not the stock target) | lp_gs (VA+84) | runtime | code | — |
| `0x28188778` |  | look-a | title text widget as stock builds it: x 4, y 4, height 50, style 4 | height 30, style 1, at (44, 12) | runtime | code | — |
| `0x28188870` |  | look-a | GS version text widget: height 30, style 3, at (780,20) | height 23, style 0, at (788,16); back on hide | runtime | code | — |
| `0x281888f0` |  | look-a | GS title text widget: height 50, style 4, at (4,4) | height 30, style 1, at (44,12); back on hide | runtime | code | — |
| `0x28188edc` | 4 | look-a | key routine pointer, stock 0x280CB231 | lp_keys (VA+128) | runtime | code | — |
| `0x2818a3a8` | 4 | look-a | key routine pointer, stock 0x280CF791 | lp_ekeys (VA+176) | runtime | code | — |
| `0x2818a3dc` |  | look-a | title text widget as stock builds it: x 4, y 4, height 50, style 4 | height 30, style 1, at (44, 12) | runtime | code | — |
| `0x2818adac` | 4 | look-a | key routine pointer, stock 0x280D0F8D | lp_pkeys (VA+136) | runtime | code | — |
| `0x2818c248` | 4 | look-a | key routine pointer, stock 0x280D5215 | lp_hkeys (VA+164) | runtime | code | — |
| `0x2818d93c` |  | look-a | title text widget as stock builds it: x 4, y 4, height 50, style 4 | height 30, style 1, at (44, 12) | runtime | code | — |
| `0x2818d96c` |  | look-a | title text widget as stock builds it: x 4, y 4, height 50, style 4 | height 30, style 1, at (44, 12) | runtime | code | — |
| `0x2819737c` |  | look-a | title text widget as stock builds it: x 4, y 4, height 50, style 4 | height 30, style 1, at (44, 12) | runtime | code | — |
| `0x281c98c4` | 4 | live-tools | command 0x50's params check pointer (NO_PARAMS 0x280f77fd) | pointer to live_bulk at 0x29f00800 | runtime | Floor | — |
| `0x2990080c` | 4 | look-a | HXBG background header word +12 in RAM: y0 52 \| rows 288<<16 (focus_emmc's copy, not stock) | 52 \| 248<<16 (every 100 ms while on, only when it still reads 52 \| 288<<16); sets lb_background = 1 | runtime | emulator | — |
| *0x2818DBD8 + 4 | 4 | look-a | home layer node +4 (node = *0x2818DBD8): home view paint, stock 0x280D6BE9; in builds already the DSP meter's dm_paint (HOME_PAINT); check 3 refuses unless it equals … | first the header entry 0x1008CD01, then lp_home 0x1008E5D1 (chain lp_home -> header -> dm_paint -> stock paint) | runtime | emulator | — |
| *0x2818DBD8 + 8 | 4 | look-a | home layer node +8: home show/hide handler 0x280D735D (check 2) | lp_handler (0x1008E540+40 = 0x1008E568, thumb) | runtime | emulator | — |
| arm: fields (x, y, w, h, surfaces) of panel / home / Global Settings / preset list wi |  | look-a | fields (x, y, w, h, surfaces) of panel / home / Global Settings / preset list widgets: stock positions | re-set through the (now hooked) stock setters; surfaces settled (area = current); at most 192 moves (check 19) | runtime | emulator | — |
| arm: name editor (EDIT_VIEW 0x2818A380) widget shown flags: 16 letter texts, 6 wheel |  | look-a | name editor (EDIT_VIEW 0x2818A380) widget shown flags: 16 letter texts, 6 wheel texts, wheel picture = 1 | 0 while the keyboard is on; restored | runtime | code | — |
| arm: picture widget surfaces (erase area) of preset list icons/arrow and model arrows |  | look-a | picture widget surfaces (erase area) of preset list icons/arrow and model arrows | shrunk to the frame's corner pixel (wipes_nothing) | runtime | code | — |
| DM_CFG + 2 | 1 | look-a | DM_CFG+2 (0x1001FB36 or 0x1001FEDE by layout): the user's Focus View on/off byte | temporarily 0 during a home paint with an empty block selected; restored on merge exit | runtime | code | — |
| rows 74 and 122 of the long and short label tables (0x28097c58 / 0x28098acc, 27 bytes a row) |  | dsp-meter | empty long/short labels of IDs 74 and 122 (tables 0x28097c58 / 0x28098acc, 27 B each) | 'DSP Meter\nBlocks' / 'DSP Meter\nPaths' labels; entry offsets id x 27 not given explicitly in the source | build | Floor | — |
| image-entry-8-9: image-entry-8-9: Entry 9 (1093 stock items, header [magic 0x2a5f3b5e, ver, count, table, data, si |  | art-stage | Entry 9 (1093 stock items, header [magic 0x2a5f3b5e, ver, count, table, data, size]) and Entry 8 (723 stock 48-byte records, magic 0x5b21255e) | appends items; 'map' layout: one item per preset id at 1093 + pid (833 ids, 0..832); template record LIKE 374; budget Entry 9 +1.89 MB, Entry 8 +5.4 KB (over that the … | build | Floor | — |
| image-entry-9: image-entry-9: Entry 9 item 372 Helix_Splash pixels, 800x350 RGB555 (560,000 B); stock pixel MD | 560000 | splash | Entry 9 item 372 Helix_Splash pixels, 800x350 RGB555 (560,000 B); stock pixel MD5 c5ce596343a3db02a5d52052b9042773 required | the user's 800x350 PNG as RGB555, in place, Entry 9 length unchanged; no code change; bootloader picture unchanged | build | code | — |
| image-entry-9: image-entry-9: Entry 9 unused images 370 HelixLT_Splash, 371 HelixRack_Splash (560,000 B each) |  | art-stage | Entry 9 unused images 370 HelixLT_Splash, 371 HelixRack_Splash (560,000 B each) and 358..369 HelixDNA_01..12 | model pictures (RGB555) written into those images first (NAM_ART_STORE=splash) | build | Floor | — |
| sharc: `0x200088` | 8 | nam-core | primitive registry record of unused id 0x128 (8 words [id, init, f2, f3, ctrl, process, dm, pm]) | [0x128, 0x61343a, 0, 0x61349e, 0x613387, kernel entry, 0x58a, 0x1be] (0x822's handlers, NAM kernel as process) | build | Floor |  |
| sharc-parcel: `0x126a48` | 75 | dsp-opt | stock SHARC code (small, /3 decimator of every 6x-oversampled amp and drive): 75 16-bit parcels at parcel addresses 0x126a48..0x126a93 (end exclusive) of Entry 2; … | nocaseguy's rewrite: 34 parcels changed in place in the loader block that last loads them (region offset 462, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x1270ff` | 48 | dsp-opt | stock SHARC code (small, kernel 0x269): 48 16-bit parcels at parcel addresses 0x1270ff..0x12712f (end exclusive) of Entry 2; SHA-256 of the range checked | nocaseguy's rewrite: 24 parcels changed in place in the loader block that last loads them (region offset 603, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x12712f` | 111 | dsp-opt | stock SHARC code (small, kernel 0x2711): 111 16-bit parcels at parcel addresses 0x12712f..0x12719e (end exclusive) of Entry 2; SHA-256 of the range checked | nocaseguy's rewrite: 14 parcels changed in place in the loader block that last loads them (region offset 603, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x1285db` | 96 | dsp-opt | stock SHARC code (small, kernel 0x420, its tail loop): 96 16-bit parcels at parcel addresses 0x1285db..0x12863b (end exclusive) of Entry 2; SHA-256 of the range checked | nocaseguy's rewrite: 69 parcels changed in place in the loader block that last loads them (region offset 603, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x12863b` | 87 | dsp-opt | stock SHARC code (small, kernel 0x40d): 87 16-bit parcels at parcel addresses 0x12863b..0x128692 (end exclusive) of Entry 2; SHA-256 of the range checked | nocaseguy's rewrite: 60 parcels changed in place in the loader block that last loads them (region offset 603, 1 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x1287fd` | 141 | dsp-opt | stock SHARC code (small, kernel 0x40e): 141 16-bit parcels at parcel addresses 0x1287fd..0x12888a (end exclusive) of Entry 2; SHA-256 of the range checked | nocaseguy's rewrite: 51 parcels changed in place in the loader block that last loads them (region offset 603, 4 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x128a3a` | 36 | dsp-opt | stock SHARC code (amp, gain stage (0x80 / 0x225, nearly every model)): 36 16-bit parcels at parcel addresses 0x128a3a..0x128a5e (end exclusive) of Entry 2; SHA-256 of … | nocaseguy's rewrite: 11 parcels changed in place in the loader block that last loads them (region offset 603, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x129160` | 48 | dsp-opt | stock SHARC code (small, dynamics / wah / filter / pitch / mix kernel 0x89): 48 16-bit parcels at parcel addresses 0x129160..0x129190 (end exclusive) of Entry 2; SHA-256 … | nocaseguy's rewrite: 19 parcels changed in place in the loader block that last loads them (region offset 735, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x1291c0` | 42 | dsp-opt | stock SHARC code (small, kernel 0x256): 42 16-bit parcels at parcel addresses 0x1291c0..0x1291ea (end exclusive) of Entry 2; SHA-256 of the range checked | nocaseguy's rewrite: 12 parcels changed in place in the loader block that last loads them (region offset 735, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x12978d` | 51 | dsp-opt | stock SHARC code (small, kernel 0x82f): 51 16-bit parcels at parcel addresses 0x12978d..0x1297c0 (end exclusive) of Entry 2; SHA-256 of the range checked | nocaseguy's rewrite: 17 parcels changed in place in the loader block that last loads them (region offset 735, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x1297db` | 129 | dsp-opt | stock SHARC code (small, kernel 0x261): 129 16-bit parcels at parcel addresses 0x1297db..0x12985c (end exclusive) of Entry 2; SHA-256 of the range checked | nocaseguy's rewrite: 55 parcels changed in place in the loader block that last loads them (region offset 735, 1 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x129a09` | 72 | dsp-opt | stock SHARC code (amp, kernel 0x80f): 72 16-bit parcels at parcel addresses 0x129a09..0x129a51 (end exclusive) of Entry 2; SHA-256 of the range checked | nocaseguy's rewrite: 8 parcels changed in place in the loader block that last loads them (region offset 735, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x129a8d` | 165 | dsp-opt | stock SHARC code (amp, bias stage (0x80e)): 165 16-bit parcels at parcel addresses 0x129a8d..0x129b32 (end exclusive) of Entry 2; SHA-256 of the range checked | nocaseguy's rewrite: 20 parcels changed in place in the loader block that last loads them (region offset 735, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x129b32` | 330 | dsp-opt | stock SHARC code (amp, power-amp stage (0x801): data through DAG2): 330 16-bit parcels at parcel addresses 0x129b32..0x129c7c (end exclusive) of Entry 2; SHA-256 of the … | nocaseguy's rewrite: 9 parcels changed in place in the loader block that last loads them (region offset 735, 28 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x129c7c` | 252 | dsp-opt | stock SHARC code (amp, power-amp waveshaper (amp kernel 0x801), as amp_shaper): 252 16-bit parcels at parcel addresses 0x129c7c..0x129d78 (end exclusive) of Entry 2; … | nocaseguy's rewrite: 204 parcels changed in place in the loader block that last loads them (region offset 735, 7 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x12a3c9` | 144 | dsp-opt | stock SHARC code (distortion, distortions' waveshaper (0x832)): 144 16-bit parcels at parcel addresses 0x12a3c9..0x12a459 (end exclusive) of Entry 2; SHA-256 of the … | nocaseguy's rewrite: 67 parcels changed in place in the loader block that last loads them (region offset 735, 4 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x12a9ab` | 273 | dsp-opt | stock SHARC code (amp, preamp triode stage (0x800): data through DAG2): 273 16-bit parcels at parcel addresses 0x12a9ab..0x12aabc (end exclusive) of Entry 2; SHA-256 of … | nocaseguy's rewrite: 24 parcels changed in place in the loader block that last loads them (region offset 735, 21 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x12aabc` | 402 | dsp-opt | stock SHARC code (amp, preamp-triode waveshaper (amp kernel 0x800): PM loads, division loop 18 instructions a pair): 402 16-bit parcels at parcel addresses … | nocaseguy's rewrite: 237 parcels changed in place in the loader block that last loads them (region offset 735, 16 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x171a96` | 102 | dsp-opt | stock SHARC code (reverb, Dynamic reverbs: loop filter): 102 16-bit parcels at parcel addresses 0x171a96..0x171afc (end exclusive) of Entry 2; SHA-256 of the range … | nocaseguy's rewrite: 102 parcels changed in place in the loader block that last loads them (region offset 3931, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x171c18` | 141 | dsp-opt | stock SHARC code (reverb, Dynamic Room / Plate: tank, second pass): 141 16-bit parcels at parcel addresses 0x171c18..0x171ca5 (end exclusive) of Entry 2; SHA-256 of the … | nocaseguy's rewrite: 132 parcels changed in place in the loader block that last loads them (region offset 3931, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x171ca5` | 27 | dsp-opt | stock SHARC code (reverb, Dynamic reverbs: counter loop): 27 16-bit parcels at parcel addresses 0x171ca5..0x171cc0 (end exclusive) of Entry 2; SHA-256 of the range … | nocaseguy's rewrite: 25 parcels changed in place in the loader block that last loads them (region offset 3931, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x171e92` | 78 | dsp-opt | stock SHARC code (reverb, Dynamic reverbs: early-reflection taps): 78 16-bit parcels at parcel addresses 0x171e92..0x171ee0 (end exclusive) of Entry 2; SHA-256 of the … | nocaseguy's rewrite: 72 parcels changed in place in the loader block that last loads them (region offset 3931, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x18423f` | 254 | dsp-opt | stock SHARC code (reverb, Dynamic reverbs: 16-way rotation): 254 16-bit parcels at parcel addresses 0x18423f..0x18433d (end exclusive) of Entry 2; SHA-256 of the range … | nocaseguy's rewrite: 237 parcels changed in place in the loader block that last loads them (region offset 6026, 0 relocated); Entry 2 length unchanged | build | code |  |
| sharc-parcel: `0x18433d` | 97 | dsp-opt | stock SHARC code (reverb, Dynamic reverbs: all-pass cascade): 97 16-bit parcels at parcel addresses 0x18433d..0x18439e (end exclusive) of Entry 2; SHA-256 of the range … | nocaseguy's rewrite: 83 parcels changed in place in the loader block that last loads them (region offset 6026, 0 relocated); Entry 2 length unchanged | build | code |  |
<!-- END TABLE -->

### Hooks in open pull requests

Not on main; listed so their clashes with main are visible.

<!-- TABLE: hooks-open-pr -->
| Site | Bytes | Owner | Stock has | Becomes | Put in at | Sure | Stock checked |
|---|---|---|---|---|---|---|---|
| `0x28083618` | 24 | pr-38 | cell positions u32[6] | positions for the 4x2 grid | build | code | hash |
| `0x28083630` | 24 | pr-38 | cell positions u32[6] | positions for the 4x2 grid | build | code | hash |
| `0x28083648` | 24 | pr-38 | cell positions u32[6] | positions for the 4x2 grid | build | code | hash |
| `0x280941c0` | 8 | pr-38 | value-text function entry (on main: the meter's trampoline) | ldr.w pc, [pc] trampoline to fs_text (dm_text no longer used, fs_next = 0) | build | code | hash |
| `0x280c2d54` |  | pr-38 | stock Global Settings category screen code | fs_slot (Unbound category) | build | code |  |
| `0x280c2f54` |  | pr-38 | stock Global Settings category screen code | fs_title (Unbound category) | build | code |  |
| `0x280c301c` | 4 | pr-38 | literal pointing at the stock page counts table | re-pointed to PR #38's page counts table | build | code | hash |
| `0x280c302c` | 4 | pr-38 | literal pointing at the stock icons table | re-pointed to PR #38's icons table | build | code | hash |
| `0x280c31ec` | 4 | pr-38 | literal pointing at the stock titles table | re-pointed to PR #38's titles table | build | code | hash |
| `0x280c31f4` | 4 | pr-38 | literal pointing at the stock icons table | re-pointed to PR #38's icons table | build | code | hash |
| `0x280c3200` |  | pr-38 | stock Global Settings category screen code | fs_repaint (Unbound category) | build | code |  |
| `0x280c3740` |  | pr-38 | stock Global Settings category screen code | fs_press (Unbound category) | build | code |  |
| `0x280c3b00` | 4 | pr-38 | literal pointing at the stock page counts table | re-pointed to PR #38's page counts table | build | code | hash |
| `0x280c3b1c` |  | pr-38 | stock Global Settings category screen code | fs_turn (Unbound category) | build | code |  |
| `0x280c3ebc` | 24 | pr-38 | category titles u32[6] | rewritten | build | code | hash |
| `0x280c3ee0` | 300 | pr-38 | category grid code (3x2, 'no cell' 6) | 4x2 grid, 'no cell' 0xff | build | code | hash |
| `0x280c3f2c` |  | pr-38 | stock Global Settings category screen code | fs_hilite (Unbound category) | build | code |  |
| `0x280c4128` |  | pr-38 | stock Global Settings category screen code | fs_paint7 (Unbound category) | build | code |  |
| `0x280c41f0` |  | pr-38 | stock Global Settings category screen code | fs_show7 (Unbound category) | build | code |  |
| `0x280c4420` |  | pr-38 | stock Global Settings category screen code | fs_init7 (Unbound category) | build | code |  |
| `0x280c4450` |  | pr-38 | grid map | 4x2 grid map | build | code |  |
| `0x280fa758` | 8 | pr-38 | Globals reset | ldr.w pc, [pc] trampoline to fs_keep (carry values over an install when the marker ID 57 declares the same ID) | build | code | hash |
| `0x2814ea2c` | 8 | pr-38 | stock limits function entry | ldr.w pc, [pc] trampoline to fs_limits (declared IDs only) | build | code | hash |
| `0x281514a4` | 8 | pr-38 | end of the settings' boot init (clears the store's state) | ldr.w pc, [pc] trampoline to fs_saved | build | code | hash |
| rows of the long and short label tables (0x28097c58 / 0x28098acc, 27 bytes a row) for each declared setting |  | pr-38 | long / short label tables 0x28097c58 / 0x28098acc | labels of declared settings | build | code | — |
<!-- END TABLE -->

### Before changing this

- Pick a new hook site from this list's gaps, add it to `firmware_map.json`, and run the test: it fails when the site
  overlaps an existing one.
- Make the stage that writes the hook check the stock bytes first, as the existing stages do; a build on a non-stock
  input must refuse, not patch blind.
- If a site must be shared, chain to the existing hook (re-point a literal and call the old target) and say so in both
  entries' `shares_site_with`.
- A run-time tool that patches a site the build already patches (for example `auto/clk_fix.py` on a `NAM_CLK_STOP=1`
  build) saves the wrong "original" bytes; check for the build's hook before patching.

## The two DSPs

The Floor makes its sound on two signal processors (DSPs), separate from the main processor that runs the screen,
footswitches and USB. Path 1 of a preset runs on one DSP and Path 2 on the other. The NAM block is a program we add
to the DSPs, so how much NAM costs, how many NAM blocks fit, and why the Floor might freeze are all decided here: what
memory the DSPs have, what our build takes from it, and how the main processor decides whether a block fits.

### What they are and how the main processor talks to them

- Both are Analog Devices ADSP-21469 SHARCs and boot the same program: Entry 2 of the .hxf, an LDR boot stream (a
  list of "put these words at this address" records ending in FINAL_INIT) [code]. Stock Entry 2 is `0x7bdc0`
  bytes; its partition holds `0x400` sectors (512 KiB), and a longer entry fails the boot check [code].
- At start-up the main processor opens two eMMC streams at sector `0x8007` and feeds one to each DSP through the
  boot routine at `0x100059e0` [code], which our SHARC RAM-boot work called on a Floor [Floor] (2026-11-16).
  Each copy learns which DSP it is from a role word at DM `0xc7360`, set from DPI pin 14 [code].
- The main processor's DSP link driver (`0x1000e000..0x1000f400`) then creates two tasks and two per-DSP contexts of
  `0xa4a8` bytes at `0x28156d28` and starts the link to each DSP [code]; the block graph (Entry 5 blobs) is pushed
  over it, and nothing reloads it short of a restart [Floor] (2026-11-16).
- The DSPs talk to each other over link port 1 (stock `LinkPortSend` / `LinkPortReceive`, 1,028-word packets at DM
  `0xc4884` / `0xc4c88`) [code]. HX Edit only reads the loads (`dspLoad0` / `dspLoad1`) [code].

### Memory map

Addresses are SHARC normal-word (32-bit) addresses unless marked PM (48-bit instruction address). A 48-bit address
converts to normal words as `base + (a - base) * 3 / 2` (`helix-floor/dsp/occupancy.py`) [code]. On chip there are
four blocks; Block 2 (`0xc0000..0xc8000`) is full on the Floor (7 words free) and Block 3 ends at `0xe8000` [code].
The base addresses of Blocks 0 and 1 are disputed (see "Contradictions").

A **heap** here is a fixed area the stock program carves into per-slot budgets at boot; its start, end and size are
immediates in Entry 2 (words 43424-43582) [code]. Heaps are not a shared pool.

| Heap | Range (stock) | Size | Where | Role |
|---|---|---|---|---|
| a | `0x96ba4..0x9ba5f` | `0x4ebb` | Block 0 | data (DM) budget of every block slot [code] |
| b | `0xe4466..0xe674a` | `0x22e4` | Block 3 | program-side (PM) budget of every block slot [code] |
| c | `0x328000..0xed7000` | `0xbaf000` | DDR2 | external-memory budget of every block slot [code] |
| d, f, g | `0x9bb60..0x9da1f` | `0x9d0`, `0xa77`, `0xa77` | Block 0 | unknown [code] |
| e | `0xb2000..0xb73b8` | `0x53b8` | Block 1 | per-slot arenas on the Stomp's twin, so no free room [guess] |
| 6 | `0x297318..0x2af64b` | `0x18334` | DDR2 | tail of the graph (Blob 0) buffer [code] |
| 7 | `0x2af64c..0x2af982` | `0x336` | DDR2 | followed by the user IR store [code] |

Heaps a, b and c equal, to the word, the larger of the two path graphs' (`0x600000`, `0x600001`) summed budgets for
their 16 **block slots** (members of composite `0x600006`). A slot is a memory reservation, not a grid position;
blocks are bound to slots at run time [code].

| Slot kind | Count per path | DM | PM | DDR2 | Used by |
|---|---|---|---|---|---|
| normal | 13 | `0x3ae` | `0x1e6` | `0x63000` | effects, cabs, IRs [code] |
| big | 3 | `0x75c` | `0x30c` | `0x63000` | amp-type blocks and Cab Dual [code] |

A big slot is the amp harness (DM `0x596`, PM `0x1fa`) plus a cab placeholder (`0x1c6` / `0x112`); the stock main
program allows two amp-type blocks per DSP, and the third big slot serves a Cab Dual [code]. The **user IR
store** follows Heap 7: `IR_FLAG` `0x2af982`, data from `0x2afa02`, `IR_TOP` `0x2b0201` [code]. DDR2 as the DSPs
see it:

| Range | User |
|---|---|
| `0x21cd06..` | graph (Blob 0) buffer; we raise its size immediate to `0x92946` [code] |
| `0x297fde..` | NAM read-only tables, appended after Blob 0 (2,812 words in the plain build) [code] |
| `0x2af64c..0x2b0201` | Heap 7, then the user IR store [code] |
| `0x30dac0..0x325df3` | Heap 6, moved here by our build [Floor] (test3, 2026-11-02); unused by stock [guess] |
| `0x328000..0xed7000` | heap c; a NAM instance block seen at `0x82d600` [Floor] (2026-11-03, corrected) |

<!-- TABLE: regions-sharc -->
| Region | Range | Size | Owner | When | What | Sure |
|---|---|---|---|---|---|---|
| `sharc-block0-occupancy-py` | `0x80000..0x88000` | 32,768 words | stock |  | Block 0 window as dsp/occupancy.py assumes it (base 0x80000, 0x8000 words); LEAST trusted: every Block 0 heap (a, d, f, g at 0x96ba4..0x9da1f) falls outside it, so this … | guess |
| `sharc-block0-inferred` | `0x92000..0x9e000` | 49,152 words | stock |  | On-chip Block 0 as FINDINGS infers it from the boot data (normal words); heaps a, d, f, g lie inside it. | guess |
| · `sharc-heap-a-stock` | `0x96ba4..0x9ba5f` | 20,155 words | stock |  | Heap a (Block 0 DM) as stock describes it, 0x4ebb words. | code |
| · · `nam-heap-a-built` | `0x96ba4..0x9b6b1` | 19,213 words | nam-core |  | Heap a after stage_slots2 (Entry 2 words w43455 end, w43461 size 0x4b0d). | Floor |
| · · `nam-kernel-r3` | `0x9b6b1..0x9ba5f` | 942 words | nam-core |  | R3: 942 words cut from the end of heap a for the NAM kernel's code/data and buffers (stage_slots2 variant; stage_slots freed 0x9aba7..0x9ba5f instead). | Floor |
| · `sharc-heap-d` | `0x9bb60..0x9c530` | 2,512 words | stock |  | Heap d (size 0x9d0), purpose unknown. | code |
| · `sharc-heap-f` | `0x9c530..0x9cfa7` | 2,679 words | stock |  | Heap f (size 0xa77 per FINDINGS.md:160; the table writes the range 0x9c530..0x9cfa7), purpose unknown. | code |
| · `sharc-heap-g` | `0x9cfa8..0x9da1f` | 2,679 words | stock |  | Heap g (size 0xa77), purpose unknown. | code |
| `sharc-block1-occupancy-py` | `0xa0000..0xa8000` | 32,768 words | stock |  | Block 1 window as dsp/occupancy.py assumes it (base 0xa0000, 0x8000 words); LEAST trusted: heap e (0xb2000..0xb73b8) falls outside it. | guess |
| `sharc-block1-inferred` | `0xb2000..0xbe000` | 49,152 words | stock |  | On-chip Block 1 as FINDINGS infers it from the boot data; heap e starts at its base. Conflicts with dsp/occupancy.py's 0xa0000 base. | guess |
| · `sharc-heap-e` | `0xb2000..0xb73b8` | 21,432 words | stock |  | Heap e (size 0x53b8, ~21K words), purpose unknown; shrinking it blind risks a boot failure. | code |
| `sharc-block2` | `0xc0000..0xc8000` | 32,768 words | stock |  | On-chip Block 2 (normal words); completely used by the Floor's stock program (0x7 words free). | code |
| `sharc-block3` | `0xe0000..0xe8000` | 32,768 words | stock |  | On-chip Block 3 (normal words): stock .bss, heap b, and a free tail at the top. | code |
| · `sharc-heap-b-stock` | `0xe4466..0xe674a` | 8,932 words | stock |  | Heap b (Block 3 PM) as stock describes it, 0x22e4 words. | code |
| · · `nam-heap-b-built` | `0xe4466..0xe6624` | 8,638 words | nam-core |  | Heap b after stage_slots2 (w43467 end, w43472 size 0x21be). | Floor |
| · · `nam-kernel-r2` | `0xe6624..0xe674a` | 294 words | nam-core |  | R2: 294 words cut from the end of heap b for the NAM kernel (stage_slots2 variant; stage_slots freed 0xe6072..0xe674a). | Floor |
| · `nam-kernel-r1` | `0xe729a..0xe8000` | 3,430 words | nam-core |  | R1: Block 3 tail, always free in stock, used by the NAM kernel. | code |
| `nam-blob0-buffer` | `0x21cd06..0x2af64c` | 600,390 words | nam-core |  | Blob 0 buffer grown by stage_model to 0x92946 words (= Heap 7 start 0x2af64c - Blob 0 base 0x21cd06; stock 0x7a612 at w38846), taking stock Heap 6's range. | code |
| `sharc-blob0-buffer-stock` | `0x21cd06..0x297318` | 501,266 words | stock |  | Blob 0 (graph) buffer in DDR2, stock size 0x7a612 words starting at the base set at Entry 2 w38850. | code |
| `sharc-heap6-stock` | `0x297318..0x2af64c` | 99,124 words | stock |  | Heap 6 as stock sets it (start 0x297318, inclusive end 0x2af64b, Entry 2 w43530/w43535); never coexists with the grown Blob 0 buffer. | code |
| `sharc-heap7` | `0x2af64c..0x2af982` | 822 words | stock |  | Heap 7 (size 0x336) in DDR2, right after Heap 6 / the Blob 0 buffer cap. | code |
| `sharc-user-ir-store` | `0x2af982..0x2b0201` | 2,175 words | stock |  | User IR store: IR_FLAG table at 0x2af982 (end of Heap 7), IR data from 0x2afa02, IR_TOP = 0x2b0201 (whether IR_TOP is inclusive is not stated); NAM captures are read … | code |
| `sharc-floor-ddr2-data-30cb73` | `0x30cb73..0x30dac0` | 3,917 words | stock |  | Floor stock DDR2 data (LDR-initialised) just below the free gap; collides with the Stomp kernel's Heap 6 home. | code |
| `nam-heap6-moved` | `0x30dac0..0x325df4` | 99,124 words | nam-core |  | Heap 6 moved by stage_model into free DDR2 below heap c (start/clear start 0x30dac0, inclusive end immediate 0x325df3). | code |
| `sharc-heap-c` | `0x328000..0xed7000` | 12,251,136 words | stock |  | Heap c (DDR2, 0xbaf000 words): every block slot's SDRAM budget (0x63000 per slot); NAM instance SDRAM blocks (0x5800 words) are carved from it. | code |
| · `nam-kernel-tables-blob0` | `0x297fde..0x298ada` | 2,812 words | nam-core |  | NAM kernel read-only tables appended to Blob 0 in Entry 5, plain build (2,812 words); pedal-only focus28 log 0x298cab..0x2997af; must end <= 0x2af64c. | code |
<!-- END TABLE -->

### What our build changes

The NAM kernel needs on-chip room the stock layout does not leave free, so `helix-floor/floor/stage_slots2.py` turns
the last big slot of each path graph (member 181 of `0x600000`, member 18 of `0x600001`) into a normal slot, and shrinks
heaps a and b by exactly the words that frees [Floor] (test2c, 2026-11-01):

| Item | Stock | Built | Freed region |
|---|---|---|---|
| heap a end / size | `0x9ba5f` / `0x4ebb` | `0x9b6b1` / `0x4b0d` | R3 `0x9b6b1..0x9ba5f`, 942 words |
| heap b end / size | `0xe674a` / `0x22e4` | `0xe6624` / `0x21be` | R2 `0xe6624..0xe674a`, 294 words |
| Block 3 tail | free | used | R1 `0xe729a..0xe8000`, 3,430 words |

After 16-word guards the pool is 926 + 3,430 + 278 = 4,634 words per DSP (`helix-floor/docs/DESIGN_2NAM.md`) [code].
`helix-floor/floor/stage_kernel.py` writes the kernel's code and data into R1/R2/R3 as LDR records placed before
FINAL_INIT, and points primitive record `0x200088` (id `0x128`) at the kernel entry (`0xe4c68` in the current layout)
with instance sizes DM `0x58a`, PM `0x1be` [code]; that record runs on the Floor [Floor] (2026-11-03). With
`nam_floor5` and PM_RECHECK the pool has 1 / 1 / 11 words spare in R3 / R1 / R2 [emulator], so a kernel change of
any size must first find words. Entry 2 grows to `0x7eb3c` bytes (5,316 B left in its partition) [code].

`helix-floor/floor/stage_model.py` adds the NAM models to the graph library: a host composite (copy of Clarity's
`0x6001aa`, member 1 = primitive `0x128`), a bigger Blob 0, and Heap 6 moved to `0x30dac0..0x325df3` to make room
for it [Floor] (test3, 2026-11-02). Each NAM instance takes a DDR2 block of `0x5800` words (`0xa400` with
NAM_PEDAL and NAM_LAYERS) inside its slot's `0x63000` [code]. The kernel keeps its far delay rings there and
streams each layer's weights from it per call; the shared read-only tables live after Blob 0 [code].

The Floor shows "Boot Failure - Entered Update Mode!" (recovery: footswitches 6 + 12 at power-on) when slot budgets
are zero (test2, and test2a with the change in Entry 5 alone), when a slot record is half the normal size (test2e), or
when heaps a/b are below the slots' summed budgets (test2d); it boots with a big slot made normal (test2b) and with
the heaps shrunk to match (test2c) [Floor] (2026-11-01/02). Only exact stock slot records are accepted.

### The budget

The main program, not the DSPs, decides whether a block fits. Each model has a declared cost in Table 1 (units of
1/100 %); a block is available when the DSP's total at `[dsp+0xa88]`, less the cost of the block being replaced, plus
the new model's cost is at most 9,000 (`0x2328`) [code]. The compare at `0x28135070` has two callers: the model
browser (`0x2814b7fa`) and the move/paste check (`0x2811de70`) [code]. The Floor also checks the budget when a
preset loads and empties the edit buffer if a DSP is over [Floor] (2026-11-12). An empty preset already counts
about 1,441-1,500 units per DSP [Floor] (2026-11-12).

Our guard (`helix-floor/floor/arm_guards.py`) replaces the compare's first 8 bytes with a jump into the main
program's cave (unused RAM we add code to) and keeps the stock rule. It adds that a DSP may hold at most two big-slot
(amp-type) blocks, because only two big slots remain, and a block-count cap (`NAM_MAX_BLOCKS`, 16 in current builds)
[emulator] (`test_arm_guards.py`, run with the 13-block rule set).

| Model | Declared cost | Basis |
|---|---|---|
| NAM A2 Lite | 3600 default (`NAM_DSP_COST`) | ~35 % a call, 2026-11-07 [Floor] |
| NAM A2 Lite, PAIR kernel | 3250 | build kept on the test Floor 2026-11-13 [Floor] |
| NAM Pedal | 750 | 9,888 cycles median vs 47,272 for NAM, 2026-11-18 [code] (source comment) |
| NAM Lite 16 / 14 | 2800 / 2575 | 0.857 / 0.787 of a full NAM, 2026-11-29 [code] (source comment) |


One audio block is about 150,000 cycles. A NAM call measured 55,064 cycles (36.7 %) on 2026-11-03, 52.8K on 11-07,
50,272 on 11-09 and 46-47K with the PAIR kernel on 11-11 [Floor]. At 3600 two NAM blocks fit on one DSP with about
300 units left; at 3250 about 1,000 [Floor] (2026-11-12). An overloaded DSP does not crackle first: audio keeps
playing, the screen and USB stop answering a few seconds later, and only a power cycle recovers [Floor]
(2026-11-07). The first declared cost, 2700, let two NAM blocks onto one path: "broken sample rate" audio [Floor].

### DMA and interrupts

The kernel moves weights and delay-ring taps between DDR2 and on-chip memory with external-port DMA channel 0, as
chained transfers with post-modify tap lists [Floor] (TLPROBE, 2026-11-07). The stock program routes neither
external-port DMA channel's interrupt anywhere, so the kernel polls and waits for the channel to be idle at every exit
[code]. Channel 1 is not used: an image with weights on it hung the Floor whenever NAM ran and needed the 6 + 12
recovery, for reasons still unknown [Floor] (CH1_METER, 2026-11-06).

The P9I story, final form: at boot the stock program writes PICR0-2 (PM `0x8c12c..0x8c133`) so that P9I is the
interrupt of link port 1, the link between the two DSPs [code]. Our P9_SHARE kernel, taking P9I for its own DMA,
masked it for each call (about 37 % of every block) and cleared its latch; the Floor froze screen and USB with audio
playing, three times in 48 minutes [Floor] (KEEPLATCH, 2026-11-06). The NOMASK kernel never touches the interrupt
mask (LIRPTL): 93 minutes of NAM with 0 freezes, then clean 2-hour soaks [Floor] (2026-11-06/07).

PR #1 (Suddl3, helix-floor-nam-lite fork, merged 2026-11-09) changed `dma_abort`: if the channel is not idle after
1,000 polls it no longer zeroes the channel's index and chain pointers mid-transfer, it only counts the timeout
[code] (code review, no forced-failure test). A DMA failure still silences every instance for 1,500 calls. PR #1 is
on by default (`NAM_PR1=0` restores the old kernel) and is not the cause or cure of the occasional clicks [code].

### Developer aids

- **Idle word**: DM `0xc3b9b` (the Stomp's is `0xc2fd5`) holds a float the stock program updates each 16-sample
  block. With one meter NAM block DSP A read 57.0 % load, of which ~21.7 % is the rest of the program (DSP B ~19.9 %),
  and one percent is about 1,525 cycles [Floor] (IDLEMETER and BURNER, 2026-11-07). It is confirmed for one-NAM
  images only, varies 54.3-57.0 % boot to boot, and goes invalid one step before overload [Floor].
- **Test images**: meter builds (`build_dsp_meter.py`, `nam_floor5m` / `nam_floor5i`) report cycles a call (EMUCLK)
  and instance addresses; diag builds report the first failing check as beeps; probe builds (TLPROBE) test one DMA
  feature; BURNER adds load until frames break [Floor] (2026-11-02 to 11-29). The ARM-side DSP meter of declared
  costs was ported from HXtra (wisemandenny) [Floor] (2026-11-13).
- **SHARC boot from RAM**: `m4/sharc_ramboot.s` with `auto/floor_sharc.py` reboots both DSPs from an Entry 2 image at
  `0x29a00000` [Floor] (2026-11-16). The boot returns 0, but audio stays silent until a power cycle because the
  graph is not pushed again; restarting the link (`sr_relink`) never returned and USB died [Floor]. The driver task
  halts the main processor (`bkpt`, interrupts off) on any failed link read [code], so no live relink is safe.

### Contradictions in the notes

1. **Block 0/1 bases**: `dsp/occupancy.py` uses B0 `0x80000`, B1 `0xa0000` (`0x8000` words each); the research log
   infers B0 `0x92000..0x9e000`, B1 `0xb2000..0xbe000`. The heaps the Floor boots with lie only in the log's ranges,
   which favours the log [guess]; the hardware reference manual's map would settle it.
2. **Interrupt vector `0x17`**: read first as DMA channel 1's handler (superseded), then as P13I (DAI); the Codex-track
   notes put P13 at `0x18` and `0x17` on UART status. All agree P9I is link port 1; none of our code uses `0x17`.
3. **Block 3 free tail**: 3,430 vs 3,431 words; `0xe8000 - 0xe729a` is 3,430, as the code uses.
4. **Heap 6 new end**: `0x325df4` vs `0x325df3`; the code writes `0x325df3`, an inclusive end like stock `0x2af64b`.
5. **Budget at preset load**: an early static read found no check; the Floor emptied an over-budget edit buffer on
   load (2026-11-12). The Floor result stands.
6. **Declared NAM cost**: a 3250 build was kept on the test Floor (2026-11-13), but `stage_main.py` defaults to 3600
   and the project notes (2026-11-26) still wait for a lower-cost build. The code supports 3600 as the default.

### Before changing this

- Never zero, halve or invent a slot record, or shrink a heap below its slots' sum: the Floor will not boot.
- Never mask or clear P9I (never write LIRPTL): it carries the inter-DSP link, and the screen and USB freeze.
- Keep NAM DMA on channel 0 and leave it idle at every exit: channel 1 hung the Floor for an unknown reason.
- Set a declared cost from a Floor measurement with margin: an overload hangs the UI instead of crackling.
- The kernel pool has about a dozen spare words: check R1/R2/R3 and the Entry 2 partition before adding code.

## Screens: how the firmware draws

The Floor's screen is a picture in memory that the main processor repaints and then shows. Line 6's firmware keeps a
list of screens ("views"); each knows how to paint itself and how to react to keys. Our additions get onto the screen
by slipping our own code in front of, or behind, those stock painting routines. Three of our modules do this today:
the DSP meter, Focus View and Look A (the "New screens"). What follows explains the stock drawing, the stock routines
a new feature can reuse, how keys and knobs arrive, and where the three modules collide.

Terms used below: a **hook** is a place where we redirect stock code to ours; a **trampoline** is an 8-byte
`ldr.w pc,[pc]` + address pair that jumps somewhere else; a **literal** is a 32-bit constant stored next to code that
the code loads (changing a literal redirects a call without touching instructions); a **surface** is the small record
inside a widget that says which area must be repainted.

### Display and framebuffers

| Fact | Value | Evidence |
|---|---|---|
| Size and format | 800 × 480, 16-bit pixels, 15-bit RGB: red bits 10-14, green 5-9, blue 0-4 | [Floor] 2026-11-13 (mirror) |
| Row length | 800 pixels = 1600 bytes (`0x640`) | [Floor] 2026-11-13 |
| Framebuffer 0 / 1 | `0x285a3f50` / `0x2865f750` (`0xbb800` = 768,000 bytes apart, end `0x2871af50`) | [Floor] 2026-11-13 |
| Which buffer is drawn | index word `0x28173654`: frame = `0x285a3f50 + 0xbb800 × index` | [Floor] |
| LCD controller | LPC43xx at `0x40008000`; UPBASE `+0x10` = frame on screen, CTRL `+0x18` reads `0x10929` | [Floor] 2026-11-13 |
| LCD init / frame swap | init in local SRAM `0x10003360`, swap `0x10003264`; boot set-up `0x2808ab56` (see Contradictions) | [code] |
| Frame present | SDRAM trampoline `0x28156870`, literal `0x28156874` → `0x100032f9`; r0 = the finished frame | [stock] |
| Pixel aspect | 1.07: a pixel is wider than tall; round shapes drawn square look stretched sideways | [Floor] (no date) |

**Who paints.** A render task (entry `0x28089e60`, loop at `0x28089e76`) waits on the object `0x281752e8`. When woken
it takes the view list at `0x28175908`, finds the **last** node whose state bit 0 is set (the topmost visible view),
calls that node's paint with the frame to draw, and then swaps buffers [Floor] (meter and Focus View images ran on it
2026-11-13..16). Only that one view paints; a view underneath does not get a call. A view node is
`{state, paint, handler, data, prev, next}`, made by the view registrar `0x2808a974(paint, handler, object)`; the
boot registers eight views from `0x28093592` [code].

**Double buffering.** The two frames are drawn in turn, and the stock paints only the widgets marked as changed, so
our drawing is tracked per frame: Look A's "drawn" bits, the meter's `dm_track`, Focus View's `fe_rows` [code]. A
drawing made in one frame only leaves a stale copy in the other [code]. What happens to the second buffer on a view
change is not stated in the notes.

**Asking for a redraw.** Four ways are known:

| Way | Address / place | Effect | Evidence |
|---|---|---|---|
| Mark one widget | `0x2808ee29` DIRTY(surface) | the widget is drawn again at the next paint | [code]; recorded in [emulator] tests |
| Redraw one layer | `0x2808a060(b, a)` (Look A calls `0x2808a061` with (1, 0), as the stock keys do) | wakes the render task | [Floor] dev mode 2026-11-16 |
| Redraw everything | `0x2808a0ac` (request bytes `0x281752f0` / `0x28175304`) | full repaint; outline lost | [Floor] dev mode 2026-11-16 |
| Full home repaint | byte home view `+0x5f` = 1 | the home paint redraws every item into both buffers | [Floor] (Focus View fix, 2026-11-16) |

There is no known "repaint now" call that keeps the selection outline and the parameter panel intact [Floor] (Focus
View work, 2026-11-16).

**Colours.** Widgets and the stock rectangle routine take 24-bit `0xRRGGBB`, converted to 15-bit when drawn [code].
Our helpers (not stock): `C5(r,g,b) = r<<10 | g<<5 | b` for 5-bit parts, `C555` from 8-bit parts, `C888` for the
widget form (`m4/look_header.c`, `m4/look_panel.c`) [code].

### The stock drawing toolkit

Addresses are as called (odd = Thumb). "Canvas" is the frame being painted. Arguments are as our source documents
them; none was taken from Line 6 documentation.

| Job | Routine | Arguments (as known) | Evidence |
|---|---|---|---|
| Fill a rectangle | `0x2808cfd8` | r0 canvas, r1 x, r2 y, r3 w; stack h, colour `0xRRGGBB`, anchor. Every stock line, box and clear goes through it | [emulator] |
| Draw a picture widget | `0x2808e56c` | (canvas, clip, widget); takes the widget lock itself; with "shown" = 0 it only clears its area | [Floor] via meter; [emulator] |
| Look up a picture | `0x2808af14` | (index, &handle, &size) → <0 missing | [code]; Focus View ran [Floor] 2026-11-14 |
| Blit a picture | `0x2808cbec` | (frame, handle, x, y; stack w, h, flag); flag 1 = x is the centre | [Floor] via Focus / meter pictures |
| Masked blit / erase picture widget | `0x2808cccc` / `0x2808e4e0` | not documented | [code] |
| Draw a group of texts / pictures | `0x2808e27d` / `0x2808e811` | (canvas, canvas, group); clear: `0x2808e22d` / `0x2808e7bd` | [emulator] (text), [code] |
| Move a text / picture widget | `0x2808e009` / `0x2808e679` | (widget, x, y); grows the surface (`+0x2c` / `+0x20`) | [emulator] |
| Move / resize a rect widget; slider | `0x2808eab5` / `0x2808eb25`; `0x2808db29` | (widget, x, y) / (widget, w, h) | [emulator] |
| Setting value text | `0x280941c0` | (id, value*, out, size) → 0 | [Floor] 2026-11-13 (meter) |
| Fill the preset list rows | `0x280d0c78` | (view): sets first preset shown (view `+0x5c`), fills eight rows | [emulator] |
| Widget lock / unlock | `0x2808ee39` / `0x2808ee45` | (); mutex `0x28178e6c`, recursive | [emulator]; meter ran [Floor] |

There is no stock "draw a string at x, y" or "measure a string" routine in the notes. Text is drawn only through
text widgets (set the widget, mark it dirty, let the view paint it). Look A and the DSP meter therefore draw text with
their own fonts and measure it from their own glyph advances [code]. `0x2808ee50` is stubbed in the tests; its job is
a guess ("widget registration") [guess].

**Widget fields** (as Look A and the meter use them): a picture widget has the image index at `+0`, x `+0xc`, y
`+0x10`, w `+0x14`, h `+0x18`, anchor `+0x1c` (0..8, a 3 × 3 grid), shown `+0x1d` [code]. A text widget: string `+0`,
x `+8`, y `+0xc`, height `+0x14`, style `+0x18` (1 = bold / chosen), colour `+0x1c`, shown `+0x2a`, surface `+0x2c`
[code]. A surface holds the area to repaint (`+0..15`: w, h, x, y), the widget's area now (`+16..31`) and a "to be
drawn" byte at `+0x24` [code]. Image widget layouts disagree between notes; see Contradictions.

<!-- TABLE: stock-symbols-ui -->
| Address | Name | Kind | What | Used by | Sure |
|---|---|---|---|---|---|
| `0x10000144` | RESET_ZEROING | function | reset code's zeroing routine (called from 0x10000118; look_reset jumps to 0x10000145 after its copy) | look-a | stock |
| `0x100032f9` | PRESENT | function | the stock's frame present body (local SRAM) | look-a | stock |
| `0x1000504d` | EMMC_READ | function | firmware eMMC sector read; NOT called by Look A (focus_emmc and tools use it) | auto/floor_emmc.py, focus-view, focus-view (fe_img, fe_bg, fe_stored, fe_hook), live-tools, picture-store, unbound-info | code |
| `0x10009ad0` | TIMER_READ | function | timer read used by the microsecond clock | screen-mirror | code |
| `0x10009bcc` | CLOCK_US | function | microsecond clock (timer 1) | screen-mirror | stock |
| `0x10089148` | STREAM_LOCK | function | stream lock (seg1) | screen-mirror, unbound-info | stock |
| `0x10089168` | STREAM_UNLOCK | function | stream unlock | screen-mirror, unbound-info | stock |
| `0x1008971d` | DELAY_BODY | function | system delay body (target of the trampoline literal 0x28156AF4) | live-tools, look-a, screen-mirror | stock |
| `0x200007a8` | M0_MUTEX_TAKE | function | audio core mutex take (stream start's call at 0x200034B4) | look-a | stock |
| `0x20004569` | M0_I2S_START | function | audio core I2S start (called by idle) | look-a | code |
| `0x200045c9` | M0_I2S_STOP | function | audio core I2S stop (called by idle; literal at 0x200009B8) | look-a | stock |
| `0x28089e60` | render_task | function | Paints only the LAST node of view list 0x28175908 whose state bit 0 is set, into framebuffer 0x285a3f50 + 0xbb800 * [0x28173654], then flips (two buffers drawn in turn) | dsp-meter, focus-view | Floor |
| `0x2808a061` | REPAINT | function | ask for a paint (as the stock's keys do) | live-tools, look-a | emulator |
| `0x2808a974` | view_register | function | View registrar (Stomp 0x28db8594); node {state, paint, handler, data, prev, next} in list 0x28175908; boot registers 8 views at 0x28093592.. | dsp-meter | code |
| `0x2808ab56` | boot_lcd_init | function | Boot LCD init: 800 x 480, BPP field 4, first framebuffer 0x285a3f50 (LPC43xx LCD at 0x40008000; local-SRAM init 0x10003360, frame swap 0x10003264) | screen-mirror | code |
| `0x2808af14` | IMAGE_STORE_LOOKUP | function | image store lookup; dsp_meter list only | dsp-meter, focus-view | code |
| `0x2808b669` | POST | function | UI event post to every listener of the event's class; events {u8 class, u8 key, 0, 0, u32 value}; trampoline at 0x2808B668 in builds | dsp-meter, focus-view, live-tools, look-a, screen-mirror | emulator |
| `0x2808bca0` | KEY_FN | function | key function | focus-view, live-tools, screen-mirror | code |
| `0x2808cbec` | IMAGE_DRAW | function | image draw (push.w {r4-r8, lr}); named only in dsp_meter's STOCK list, not called by Look A | dsp-meter, focus-view | code |
| `0x2808cccc` | image_blit_mask | function | Blit with a mask colour (tinted) | dsp-meter | code |
| `0x2808cfd8` | FILL_RECT | function | rectangle routine: every stock line, box and clear fills a rectangle into the frame; hooked (hook_fill) | look-a | emulator |
| `0x2808db29` | SETTER_SLIDER | function | slider position (+0/+4), surface +0x58 | look-a | emulator |
| `0x2808e009` | SETTER_TEXT | function | text widget position setter; writes through widget+0x2C surface (grows the repaint area); hooked by Look A at 0x2808E008 | look-a | emulator |
| `0x2808e22d` | GROUP_TEXT_CLEAR | function | clears a group of texts | look-a | code |
| `0x2808e27d` | GROUP_TEXT_DRAW | function | draws a group of texts (EMU checks calls with groups +0x50C/+0xBD4) | look-a | code |
| `0x2808e4e0` | image_widget_erase | function | Image widget erase | dsp-meter | code |
| `0x2808e56c` | PICTURE_PAINT | function | picture widget paint (stock_picture); does nothing visible if +0x1D shown = 0 except clearing its area; hooked (lp_picture); notes also give 0x2808E575 as the address … | dsp-meter, focus-view, look-a | emulator |
| `0x2808e679` | SETTER_IMAGE | function | image widget position (centre x/y at +0xC/+0x10), surface +0x20 | look-a | emulator |
| `0x2808e7bd` | GROUP_PICTURE_CLEAR | function | clears a group of picture widgets | look-a | code |
| `0x2808e811` | GROUP_PICTURE_DRAW | function | draws a group of pictures | look-a | code |
| `0x2808eab5` | SETTER_RECT | function | rect widget position (+4/+8), surface +0x18 | look-a | emulator |
| `0x2808eb25` | SETTER_SIZE | function | rect widget size (+0xC/+0x10) | look-a | emulator |
| `0x2808ee29` | DIRTY | function | marks a widget's surface to be drawn again (invalidate) | look-a | code |
| `0x2808ee39` | WLOCK | function | UI / widget lock (recursive; ldr r0,=0x28178e6c; b.w) | dsp-meter, look-a | code |
| `0x2808ee45` | WUNLOCK | function | UI unlock | dsp-meter, look-a | code |
| `0x2808ee50` | WIDGET_REGISTRATION_GUESS | function | stubbed in tests; meaning not stated (guess: widget registration) | look-a | guess |
| `0x280941c0` | VALUE_TEXT | function | settings value-text function (trampoline to dm_text in builds); has no text for a spare id and calls itself until its stack overflows | dsp-meter, look-a, pr-38 | stock |
| `0x280a1f95` | FOOTSWITCH_LOOP_A | function | return address (LR) of the foot switch loop's first delay call; lb_delay ticks only for it and LOOP_B | look-a | emulator |
| `0x280a1fff` | FOOTSWITCH_LOOP_B | function | return address (LR) of the foot switch loop's second delay call | look-a | emulator |
| `0x280b20f1` | FAVORITES_COUNT | function | favorites count | look-a | code |
| `0x280b21d1` | FAVORITE_ENTRY | function | favorite entry: out byte 12 category, 13 type, out[4] index | look-a | code |
| `0x280b2dd9` | FAVORITES_OBJ | function | favorites list; names at obj + 0x150*i + 1 | look-a | code |
| `0x280c40b1` | SETTINGS_PAINT | function | Global Settings layer node paint | look-a | code |
| `0x280c4131` | GS_HANDLER | function | Global Settings show/hide handler | look-a | code |
| `0x280cb231` | MODEL_KEYS | function | model list key routine | look-a | emulator |
| `0x280cb84d` | MODELS_PAINT | function | model list layer node paint | look-a | code |
| `0x280cba0d` | ML_HANDLER | function | model list show/hide handler | live-tools, look-a | code |
| `0x280cce6c` | TITLE_LAYOUT | function | copies the title row's y to the picture beside it | look-a | emulator |
| `0x280ce02c` | LAYOUT | function | home knob panel's layout routine (tests run it to get stock positions) | look-a | emulator |
| `0x280cf529` | EDIT_CHAR | function | the character under the cursor moved on by step, shown | look-a | code |
| `0x280cf669` | EDIT_DELETE | function | the character under the cursor taken out | look-a | code |
| `0x280cf791` | EDIT_KEYS | function | name editor key routine | look-a | emulator |
| `0x280d0c78` | PRESET_LIST_FILL | function | sets first preset shown (view+0x5C) and fills eight; hooked (lp_window), which re-enters at 0x280D0C81 after its two moved instructions | look-a | emulator |
| `0x280d0f8d` | PRESET_KEYS | function | preset list key routine | look-a | emulator |
| `0x280d12b9` | PRESETS_PAINT | function | preset list layer node paint | look-a | code |
| `0x280d1391` | PL_HANDLER | function | preset list show/hide handler | live-tools, look-a | code |
| `0x280d5215` | HOME_KEYS | function | home key routine; Look A sends it synthetic copies of events | look-a | emulator |
| `0x280d6be9` | HOME_PAINT_STOCK | function | stock home view paint (registered via literal 0x2809372C by ldr r0 at 0x28093590); wrapped by dm_paint then header | dsp-meter, focus-view, live-tools, look-a | code |
| `0x280d735d` | HOME_HANDLER | function | home show/hide handler | live-tools, look-a | code |
| `0x280ed570` | REPLY_WRITER | function | reply writer getter (service 6) | screen-mirror, unbound-info | stock |
| `0x280ed594` | PREFIX_LEN | function | reply prefix length getter | screen-mirror, unbound-info | stock |
| `0x280ed5b8` | PREFIX | function | reply prefix getter | screen-mirror, unbound-info | stock |
| `0x280ed5dc` | PREFIX_RESET | function | reply prefix reset | screen-mirror, unbound-info | stock |
| `0x280ed620` | REPLY_HEAD | function | reply map head writer | screen-mirror, unbound-info | stock |
| `0x280ee19c` | REGISTER | function | editor command table setter | screen-mirror, unbound-info | stock |
| `0x280ee594` | EDITOR_REGISTRATIONS | function | editor's command registrations, called once at boot from 0x28093404 (trampoline site) | screen-mirror, unbound-info | stock |
| `0x280ee59e` | REG_REST | function | rest of the registrations after the two calls (not a function start) | screen-mirror, unbound-info | stock |
| `0x280f01a4` | REG_PART_2 | function | second call inside the registrations, replayed | screen-mirror, unbound-info | stock |
| `0x280f0528` | REG_PART_1 | function | first call inside the registrations, replayed by fm_regall / ui_stock | screen-mirror, unbound-info | stock |
| `0x280f77fc` | NO_PARAMS | function | editor params check that accepts no params (Thumb 0x280f77fd) | live-tools, screen-mirror, unbound-info | stock |
| `0x281043e9` | SEL_BLOCK | function | selected block | dsp-meter, focus-view, live-tools, look-a | code |
| `0x28114a1d` | PRESET_OBJ | function | current preset object | dsp-meter, focus-view, live-tools, look-a, nam-core | code |
| `0x2811ce6c` | per_dsp_budget | function | Sets each DSP's preset total = 1500 + in-use block costs (17 block objects, stride 0x9f4 from +0xaf0); check <= 9000 per DSP; enforced at preset load (FLOOR 2026-11-12) | dsp-meter | Floor |
| `0x2811d63c` | NODE_LOOKUP | function | node lookup (asserted only) | dsp-meter | stock |
| `0x2811de44` | move_paste_check | function | Move/paste check, second caller of the budget check (returns at 0x2811de74; MOVE_RET 0x2811de75) | dsp-meter, nam-core | code |
| `0x28139a25` | IN_TYPE | function | a path's input type; block ids 20*path+10*row | look-a | emulator |
| `0x28139bb1` | OUT_TYPE | function | a path's output type; block ids 20*path+10*row+9 | look-a | emulator |
| `0x2813aab8` | PARAM_FN | function | block title's parameter reader (NAM capture slot via knob 0); not asserted (starts with push) | focus-view, live-tools, nam-core | code |
| `0x2813e63d` | DSP_LOCK | function | DSP model lock | clk-stop, dsp-meter, look-a | code |
| `0x2813e655` | DSP_UNLOCK | function | DSP model unlock | clk-stop, dsp-meter, look-a | code |
| `0x2814048c` | NODE_CONTAINER | function | node container at model+0x505c (asserted only) | dsp-meter | stock |
| `0x281404b8` | BLOCK_MAP | function | block map, 0x54 B records (asserted only) | dsp-meter | stock |
| `0x2814781d` | MODEL_COUNT | function | models in a category's type | look-a | code |
| `0x28148ccd` | BLOCK_DESC | function | block descriptor | dsp-meter, focus-view, live-tools, look-a | code |
| `0x2814ea2c` | SETTING_LIMITS | function | setting limits function (not patched) | dsp-meter, pr-38 | code |
| `0x28150829` | GET_VALUE | function | read a Global Setting | dsp-meter, look-a | code |
| `0x28155f34` | MEMSET | function | memset | dsp-meter, focus-view, live-tools | stock |
| `0x28156771` | TASK_CREATE | function | creates a task (stopped) | look-a | emulator |
| `0x28156870` | PRESENT_TRAMPOLINE | function | frame present trampoline in SDRAM (ldr.w pc,[pc]; literal 0x100032F9, body in local SRAM); Look A's draw runs just before it | look-a | stock |
| `0x28156ac9` | TASK_START | function | starts a task | look-a | emulator |
| `0x28156af1` | DELAY | function | system delay (SDRAM trampoline at 0x28156AF0 -> 0x1008971D) | look-a | stock |
| `0x28156c79` | TICK | function | timer, 10 us per tick | look-a | code |
<!-- END TABLE -->

### Views and pages

A stock page is a view node plus a view object. The node holds the paint pointer (`+4`) and the show/hide handler
(`+8`, called as `(event, shown, view)` with event 0 = shown/hidden), and points at the view object (`+12`). The view
object holds the page's widgets and, at a fixed slot, a pointer to its key routine `(event, view)` [code]. A page is
"on" when its node's bit 0 is set; the home view's object also has word 0 = 1 while it is the active screen [Floor].
So a feature finds a page by reading its node's bit 0, and changes its look by replacing the paint pointer, the
handler pointer or the key-routine pointer in RAM.

| Page | Node | Stock paint / handler / keys | View object | How Look A hooks it |
|---|---|---|---|---|
| Home | `*0x2818dbd8` | `0x280d6be9` / `0x280d735d` / `0x280d5215` (slot `0x2818c248`) | `0x2818c21c` | paint chain, handler, key slot |
| Model list | `0x28175358` | `0x280cb84d` / `0x280cba0d` / `0x280cb231` (slot `0x28188edc`) | `0x28188eb8` | paint, handler, key slot |
| Preset list | `0x28175370` | `0x280d12b9` / `0x280d1391` / `0x280d0f8d` (slot `0x2818adac`) | `0x2818ad84` | paint, handler, row fill, key slot |
| Global Settings | `0x281753b8` | `0x280c40b1` / `0x280c4131` / - | `0x2818884c` | paint, handler |
| Name editor (Rename, Save) | `0x28175328` | - / - / `0x280cf791` (slot `0x2818a3a8`) | `0x2818a380` | key slot, drawn at present |
| Tuner, Command Center, Global EQ | `0x28175340`, `0x28175388`, `0x281753a0` | not replaced | - | drawn at present ("titled") |

All [code]; the home node values were read on a Floor (2026-11-16). The stock handler `0x280d1391` drew stray vertical
lines when called out of turn in a 2026-11-16 dev-mode probe [Floor]: do not call handlers blindly.

<!-- TABLE: screens -->
| Screen | How stock's view is recognised | Hook | What is drawn | Sure |
|---|---|---|---|---|
| Home title bar (header) | paint called with view == HOME_VIEW; font magic; W_NUMBER/W_NAME shown (+0x2A == 1) and Bypass/Controller Assign not shown | home node paint -> lh_paint (after old paint) | rows 0..60: black bar, 3 rounded cards: preset number + name (+ edited dot), snapshot number square + name in a yellow outline (if shown), DSP card "DSP" P1/P2 bars and … | EMU (pixel-exact test); FLOOR (dev mode 2026-11-28) |
| Home block tiles | 32 block widgets 48x48 visible, image < 1024, colour from ICONS+2304 non-zero; not in Focus View (DM_CFG+2) | lh_paint | dark tile round each 36x36 picture, category underline (row 43) and dot (grey if bypassed); selected (SEL_BLOCK and pictured) a 54x54 ring | EMU; FLOOR (dev 2026-11-28) |
| Home I/O tiles | IO_FIRST widgets; IO_PICTURES table index; shared pictures resolved by IN_TYPE/OUT_TYPE; arrow -> "From 1" | lh_paint | IN/OUT tile, drawing, name; white border when selected | emulator |
| Home rows and knob panel | home widgets y 62..339 -> closer rows (90->88, 162->149, 234->211, 306->272); panel widgets 340..440 lifted (LIFT 24, top line 50, title 56); sliders 425->369, values … | 5 setter hooks; lp_handler flips LIFTED on show/hide | dials (72x72) per shown slider in lp_present on home only; slider colour (^1); selected block's picture at (8, 303) over the title icon | emulator |
| Colours | rect routine colours 0xB1B1B1, 0x979797, 0x6B6B6B, 0x4D4D4D, 0x808080, 0xFFFFFF remapped | hook_fill | separators dark, paths 0x4A4E59, slider purple | emulator |
| Menu buttons | BUTTONS widgets 128x85, shown, anchor 1, surface +0x24 == 1 | lp_picture after stock picture | rounded dark card with border | emulator |
| Path corners | home picture widgets with image id 563..568 | lp_picture | greys to the line colour | emulator |
| Move mode | STATE60 && HOME_VIEW == 1; lifted block 52x68 | lp_present (bridge) | lines under lifted block, outline sides, title-bar corners | emulator |
| Model list (list) | MODELS_NODE bit 0; GRID == 0 | lp_models (paint), lp_ml (handler, ML_ON), hook_fill | pills for categories/types, cards for models, picture at left of each card (from ICONS by name lookup in MODEL_TABLE), names moved to x 524 | emulator |
| Model list (grid) | GRID (setting 118) != 0 | same + lp_keys | title bar with mark, type buttons in the bar, categories rail, 8 cards (2x4) with picture x2 and name in the small face; joystick to on-screen neighbour; preview of a … | emulator |
| Split / Input / Output pickers | KEYS_VIEW+0x43 = 3 / 4 / 5 with grid | lp_models, lp_post (knob mapping) | channel strips: type strip + 5 setting strips (fader / switch / arc / list), rows bar, "Page n of m" | emulator |
| Merge | home view, title text "Merge", joystick press (key 19) | lp_hkeys, lp_post, draw | the same strips over home ("Mixer") until another key / Home | emulator |
| Preset list | PRESETS_NODE bit 0 (PL_ON) | lp_pl, lp_presets, hook_fill, lp_window, lp_pkeys | header bar 40 rows with the panel title moved into it, setlists rail (pill for chosen), 8 preset cards in rows of two (chosen purple), folder icons hidden | EMU; FLOOR? (preset list in rows tried from RAM, commit fedd7b1 … |
| Global Settings | SETTINGS_NODE bit 0 (GS_ON) | lp_gs, lp_settings, hook_fill | six category cards 248x104 (radius 9, 2-px edge; CHOSEN with purple edge when the name's colour is 0xFFFFFF), black 68x56 picture box, picture at (16+260*(i%3)+46, … | emulator |
| Command Center | COMMAND_NODE bit 0 | draw -> titled | home header with "Command Center" in the preset's place (via LH+88), cards behind its 24 pictures (ids 347..356; pedals tall) | emulator |
| Bypass / Controller Assign | home view with TITLES[3]/[4] shown | titled, draw | home header with their title; panel lifted, purple dials | emulator |
| Global EQ, Rename | GEQ_NODE / RENAME_NODE bit 0 | titled | Global Settings-style title bar; GEQ: estimated curve 764 columns over the rack picture (hidden), dots per band | emulator |
| Tuner | TUNER_NODE bit 0 | titled | rounded bar segments, card behind the note | emulator |
| Rename and Save keyboard | EDIT_NODE bit 0 and KB_ON (setting 119) | draw (keyboard), lp_ekeys | name in 16 cells with cursor; 5 rows, 49 keys (QWERTY, Shift, Caps, Back, < space >); stock wheel/letters hidden | emulator |
| Focus View interplay | DM_CFG+2 = Focus on | header skips tiles; boot shortens Focus View; lp_home | header skips tiles; boot shortens Focus View to rows 52..299 (248) and centres the picture on row 177; lp_home turns Focus off for a paint with an empty block; merge … | EMU (test_floor_look.py, test_look_boot.py) |
| Level meters | home: I/O tile with Multi/Guitar input or Multi/USB 1/2 output, tile pixels as drawn by header (TILE_EDGE/INK/CARD); models: column 4/5 strip | im_present (present chain) and im_delay tick (every 33 ms) | 48x5 bar under the tile (cy+28) / 104x6 at (13,466); green / red 1 s after clip (-0.1 dBFS); source: M0 receive ring (main out ch 1/2, guitar ch 7) | EMU (test_io_meter.py); FLOOR (RAM trial 2026-12-01, commit fedd7b1; … |
<!-- END TABLE -->

### Input: events, keys, knobs

Keys, knobs and footswitches reach the pages as **UI events**, 8 bytes `{u8 class, u8 code, u16 0, s32 value}`, posted
through `0x2808b668(event)`. The post calls every listener of the event's class directly, under the list mutex
`0x28175a08`; listener lists sit at `0x281759d0 + 8 × class` [Floor] (remote input and Focus View, 2026-11-13/14). Class
1 = key (value 1 press, 2 release, 3 release before hold, 5 hold), class 2 = knob (code 0..6, signed counts), class 6
= expression pedal, class 5 posted elsewhere, class 3 code 0 arrives about 70 times a second [code]. The key function
`0x2808bca0(code, down)` posts class 1 events with hold timing [Floor] 2026-11-16. While byte `0x28177adc` is set,
classes 1 and 2 are dropped [code].

| Key code | Meaning (from the home view) | Evidence |
|---|---|---|
| 0 / 1 / 2 | Save / Menu / Home (back) | [Floor] 2026-11-13 scan |
| 5 / 7 | Action / page right | [Floor] 2026-11-13 |
| 9 / 10 / 11 | joystick down / left / right | [Floor] (10 confirmed by the event spy) |
| 12..17 | knob 1..6 presses | [Floor] 2026-11-13 |
| 18 / 19 | preset knob press (preset list) / joystick press (block catalogue; the scan saw 19 as "back" from the preset list) | [Floor] event spy |
| 31 | TAP (tempo panel) | [Floor] 2026-11-13 |
| `0x20`..`0x2c` | the 13 footswitches (scan `0x2808b7e0` posts `0x20 + k`, k 0..12) | [code] |

A blind scan of codes in the Action menu saved a model's user default; do not scan past the home view [Floor]
2026-11-13. Which routine scans the footswitch matrix (`0x2808b7e0` or `0x100064a0`) is unsettled [code].

How our modules use the post:
- **Focus View** (`dm_event` in the DSP meter): trampoline at `0x2808b668`. Home (class 1, code 2) with value ≤ 1 on
  the home view flips Focus View; on release it posts the gear-menu round trip (19 press/release, 2 press/release)
  through `0x2808b669`, then continues the stock post [Floor] 2026-11-14.
- **Screen mirror**: command `0x51` posts an event built from a 16-bit word (class bits 14..12, code 11..6, value 5..0;
  classes 5..7 refused) [Floor] 2026-11-13. The spy variant traps the post to log events [Floor].
- **Look A**: replaces the trampoline's literal `0x2808b66c` with `lp_post` (knob mapping on its strip pages), points
  the home, model list, preset list and name editor key slots at its own key routines, and sends the stock routines
  synthetic copies of events [emulator]. At start-up it posts Home press/release twice to repaint [emulator].

### Three ways onto the screen

| | DSP meter (ported from HXtra, wisemandenny) | Focus View (ours) | Look A (savedadodo) |
|---|---|---|---|
| Entry | literal `0x2809372c` → `dm_paint`: stock paint, then labels | three jumps inside `dm_paint`; Home via `dm_event` | own paints in front of `dm_paint`; see below |
| Installed | build time, in the image | build time | run time, by the boot module about 3 s after Home first shows |
| Code lives | segment 0 cave, 1988 B | meter + `focus_emmc` at `0x1008ba38`, 2652 B | see the Memory section: `0x1008cd00..0x10091000` and SDRAM `0x29f60000..0x29fa0000` |
| Pictures | stock images | eMMC stores, RAM `0x29900000`, `0x29a00000` | reads the same RAM copies; its own fonts |
| Cost | labels only, small | a full 288-row blank and picture per toggle | header 5-6 ms a frame (worst 8.4), tiles 2-3 ms (worst 7.2) [Floor] dev mode 2026-11-28 |
| Status | [Floor] since 2026-11-13 | [Floor] since 2026-11-14 | [Floor] installed 2026-12-01 (one layout); builder layouts [emulator] only |

**When two want the same hook.** The home paint pointer is a chain: `lp_home` → `lh_paint` → `dm_paint` → stock
`0x280d6be9`. Look A refuses (status `0x103`) unless the node's paint is exactly this build's `dm_paint` [emulator]; a
fourth module that also rewrites the home node will either be refused or, if it writes after Look A, cut Look A out.
The event post trampoline `0x2808b668` is written by the meter (Focus View) or by the mirror's spy, never both: with
both flags the build stops on the meter's stock-byte check (inferred, untested) [guess]. Look A then takes the same
trampoline's literal and refuses (code 15) if it is not a trampoline to local code. The value-text trampoline
`0x280941c0` is the meter's; Look A chains behind it through its literal (code 13). Look A also edits the meter's and
`focus_emmc`'s own instructions (`FILL_AT`, `WIPE_AT`, `PICTURE_AT`), which is why it needs one boot module per build
layout. Headnoodle's PR #38 takes the Global Settings page, the value-text hook and the Preferences slots too
[code].

<!-- TABLE: hooks-look-a -->
| Site | Bytes | Owner | Stock has | Becomes | Put in at | Sure | Stock checked |
|---|---|---|---|---|---|---|---|
| `0x10000118` | 4 | look-a | bl 0x10000144 (reset code's call of its zeroing routine, r0/r1 range) | bl 0x1008E4E0 (look_reset) | build | stock | hash |
| `0x1001f8ae` | 4 | look-a | meter module's black fill movw r3,#288 (40f22013; Focus rows 52..339) at FILL_AT+2, FILL_AT 0x1001F8AC in layout dm_cfg 0x1001FB34; written as two words at FILL_AT … | movw r3,#248 (40f2f803) | runtime | code | — |
| `0x1001fc56` | 4 | look-a | as look-a-fill-fb34, FILL_AT 0x1001FC54 in layout dm_cfg 0x1001FEDC | movw r3,#248 (40f2f803) | runtime | code | — |
| `0x1008c0bc` | 2 | look-a | PICTURE_AT: focus_emmc movs r2,#196 (Focus View picture centre row; bytes c422) | movs r2,#177 (b122) | runtime | emulator | — |
| `0x1008c2cc` | 8 | look-a | FE_CFG+0x14: focus_emmc picture module's dimming (shift, mask) for state 1 (bypassed) | {1, 0x3DEF} = half bright | runtime | code | — |
| `0x1008c2dc` | 8 | look-a | FE_CFG+0x24: focus_emmc picture module's dimming (shift, mask) for state 3 (bypassed) | {1, 0x3DEF} = half bright | runtime | code | — |
| `0x1008c42c` | 4 | look-a | WIPE_WORD: spare zero word before fe_pre | 248*1600 | runtime | code | — |
| `0x1008c460` | 4 | look-a | WIPE_AT: fe_pre mov.w r2,#288*1600 (cleanup on leaving Focus View; 4ff4e122) | ldr.w r2,[pc,#-0x38] (5ff83820, reads WIPE_WORD) | runtime | code | — |
| `0x1008c484` | 4 | look-a | PROBE_AT: fe_pre's PROBE0 = 180*1600+300 (Focus View leftover probe) | same value written (PROBE_NEW = PROBE_OLD); check 9 refuses otherwise | runtime | code | — |
| `0x200009a6` | 4 | look-a | movs r0,#1; add sp,#12 (audio core start-up's last two instructions) | bl 0x20006728 (boot: calls idle, then returns as the start-up would) | build | stock | hash |
| `0x200009b8` | 4 | look-a | literal 0x200045C9 (I2S stop pointer the start-up hands the USB audio context) | 0x200066F5 (idle\|1) | build | stock | hash |
| `0x200034b4` | 4 | look-a | bl 0x200007A8 (stream start's mutex take) | bl 0x200066D0 (pre) | build | stock | hash |
| `0x2808b66c` | 4 | look-a | literal of the event post trampoline at 0x2808B668, installed by the DSP meter dm_event / screen mirror fm_spy (not a trampoline in stock: stock starts f8b50546); check … | lp_post (VA+156); old target at VA+160 | runtime | stock | hash |
| `0x2808cfd8` | 8 | look-a | rectangle fill routine, first 8 B 82b02de9f04782b0 | ldr.w pc,[pc]; .word 0x1008E575 (hook_fill, screen module VA+52, thumb) | runtime | stock | hash |
| `0x2808db28` | 8 | look-a | slider setter, first 8 B 30b5044683b06d46 | ldr.w pc,[pc]; .word 0x1008E551 (hook_slider, screen module VA+16, thumb) | runtime | stock | hash |
| `0x2808e008` | 8 | look-a | text widget setter (widget, x, y), first 8 B 30b5044687b004ad | ldr.w pc,[pc]; .word 0x1008E541 (hook_text, screen module VA+0, thumb) | runtime | stock | hash |
| `0x2808e56c` | 8 | look-a | picture widget paint (canvas, clip, widget), first 8 B 70b5144686b00546 | ldr.w pc,[pc]; .word 0x1008E579 (lp_picture, screen module VA+56, thumb) | runtime | stock | hash |
| `0x2808e678` | 8 | look-a | image widget setter, first 8 B 30b5044687b004ad | ldr.w pc,[pc]; .word 0x1008E545 (hook_image, screen module VA+4, thumb) | runtime | stock | hash |
| `0x2808eab4` | 8 | look-a | rect widget position setter, first 8 B 30b5044687b004ad | ldr.w pc,[pc]; .word 0x1008E549 (hook_rect, screen module VA+8, thumb) | runtime | stock | hash |
| `0x2808eb24` | 8 | look-a | rect widget size setter (widget, w, h), first 8 B 30b5044687b004ad | ldr.w pc,[pc]; .word 0x1008E54D (hook_size, screen module VA+12, thumb) | runtime | stock | hash |
| `0x280941c4` | 4 | look-a | literal of the value-text trampoline at 0x280941C0, the DSP meter's dm_text (stock prologue 2de9f0432ded028b, not a trampoline); check 13 requires a trampoline to local … | lp_text (VA+108); old target at VA+112 | runtime | stock | hash |
| `0x280988ca` | 27 | look-a | empty (all-zero) long label of setting id 118 | "Model List\nView" padded with zeros | runtime | stock | hash |
| `0x280988e5` | 27 | look-a | empty (all-zero) long label of setting id 119 | "Name Entry\nKeyboard" padded with zeros | runtime | stock | hash |
| `0x2809973e` | 27 | look-a | empty (all-zero) short label of setting id 118 | "Model List\nView" padded with zeros | runtime | stock | hash |
| `0x28099759` | 27 | look-a | empty (all-zero) short label of setting id 119 | "Name Entry\nKeyboard" padded with zeros | runtime | stock | hash |
| `0x280c3ea0` | 2 | look-a | u16 382 (empty Preferences page 2 slot) | 118 (written last) | runtime | stock | hash |
| `0x280c3ea2` | 2 | look-a | u16 382 (empty Preferences page 2 slot) | 119 (written last) | runtime | stock | hash |
| `0x280d0c78` | 8 | look-a | preset list routine that sets the first preset shown (view+0x5C) and fills the eight, first 8 B 2de9f04700f59756 | ldr.w pc,[pc]; .word 0x1008E5ED (lp_window, screen module VA+172, thumb) | runtime | stock | hash |
| `0x28156874` | 4 | look-a | literal of the frame present trampoline at 0x28156870 (stock ldr.w pc,[pc], literal 0x100032F9); check 8 only requires the preceding ldr.w pc,[pc] and a local thumb … | lp_present (VA+20); old target saved at VA+24; then VA+24 -> im_present (meters), meter+4 = old | runtime | stock | hash |
| `0x28156af4` | 4 | look-a | literal of the system delay trampoline at 0x28156AF0 (ldr.w pc,[pc]), stock 0x1008971D | 0x29F609AF (lb_delay) | build | stock | hash |
| `0x2817535c` | 4 | look-a | model list paint 0x280CB84D (check 16 refuses if not the stock target) | lp_models (VA+76) | runtime | code | — |
| `0x28175360` | 4 | look-a | model list show/hide 0x280CBA0D (check 16 refuses if not the stock target) | lp_ml (VA+116) | runtime | code | — |
| `0x28175374` | 4 | look-a | preset list paint 0x280D12B9 (check 16 refuses if not the stock target) | lp_presets (VA+60) | runtime | code | — |
| `0x28175378` | 4 | look-a | preset list show/hide 0x280D1391 (check 16 refuses if not the stock target) | lp_pl (VA+96) | runtime | code | — |
| `0x281753bc` | 4 | look-a | Global Settings paint 0x280C40B1 (check 16 refuses if not the stock target) | lp_settings (VA+68) | runtime | code | — |
| `0x281753c0` | 4 | look-a | GS show/hide handler 0x280C4131 (check 16 refuses if not the stock target) | lp_gs (VA+84) | runtime | code | — |
| `0x28188778` |  | look-a | title text widget as stock builds it: x 4, y 4, height 50, style 4 | height 30, style 1, at (44, 12) | runtime | code | — |
| `0x28188870` |  | look-a | GS version text widget: height 30, style 3, at (780,20) | height 23, style 0, at (788,16); back on hide | runtime | code | — |
| `0x281888f0` |  | look-a | GS title text widget: height 50, style 4, at (4,4) | height 30, style 1, at (44,12); back on hide | runtime | code | — |
| `0x28188edc` | 4 | look-a | key routine pointer, stock 0x280CB231 | lp_keys (VA+128) | runtime | code | — |
| `0x2818a3a8` | 4 | look-a | key routine pointer, stock 0x280CF791 | lp_ekeys (VA+176) | runtime | code | — |
| `0x2818a3dc` |  | look-a | title text widget as stock builds it: x 4, y 4, height 50, style 4 | height 30, style 1, at (44, 12) | runtime | code | — |
| `0x2818adac` | 4 | look-a | key routine pointer, stock 0x280D0F8D | lp_pkeys (VA+136) | runtime | code | — |
| `0x2818c248` | 4 | look-a | key routine pointer, stock 0x280D5215 | lp_hkeys (VA+164) | runtime | code | — |
| `0x2818d93c` |  | look-a | title text widget as stock builds it: x 4, y 4, height 50, style 4 | height 30, style 1, at (44, 12) | runtime | code | — |
| `0x2818d96c` |  | look-a | title text widget as stock builds it: x 4, y 4, height 50, style 4 | height 30, style 1, at (44, 12) | runtime | code | — |
| `0x2819737c` |  | look-a | title text widget as stock builds it: x 4, y 4, height 50, style 4 | height 30, style 1, at (44, 12) | runtime | code | — |
| `0x2990080c` | 4 | look-a | HXBG background header word +12 in RAM: y0 52 \| rows 288<<16 (focus_emmc's copy, not stock) | 52 \| 248<<16 (every 100 ms while on, only when it still reads 52 \| 288<<16); sets lb_background = 1 | runtime | emulator | — |
| *0x2818DBD8 + 4 | 4 | look-a | home layer node +4 (node = *0x2818DBD8): home view paint, stock 0x280D6BE9; in builds already the DSP meter's dm_paint (HOME_PAINT); check 3 refuses unless it equals … | first the header entry 0x1008CD01, then lp_home 0x1008E5D1 (chain lp_home -> header -> dm_paint -> stock paint) | runtime | emulator | — |
| *0x2818DBD8 + 8 | 4 | look-a | home layer node +8: home show/hide handler 0x280D735D (check 2) | lp_handler (0x1008E540+40 = 0x1008E568, thumb) | runtime | emulator | — |
| arm: fields (x, y, w, h, surfaces) of panel / home / Global Settings / preset list wi |  | look-a | fields (x, y, w, h, surfaces) of panel / home / Global Settings / preset list widgets: stock positions | re-set through the (now hooked) stock setters; surfaces settled (area = current); at most 192 moves (check 19) | runtime | emulator | — |
| arm: name editor (EDIT_VIEW 0x2818A380) widget shown flags: 16 letter texts, 6 wheel |  | look-a | name editor (EDIT_VIEW 0x2818A380) widget shown flags: 16 letter texts, 6 wheel texts, wheel picture = 1 | 0 while the keyboard is on; restored | runtime | code | — |
| arm: picture widget surfaces (erase area) of preset list icons/arrow and model arrows |  | look-a | picture widget surfaces (erase area) of preset list icons/arrow and model arrows | shrunk to the frame's corner pixel (wipes_nothing) | runtime | code | — |
| DM_CFG + 2 | 1 | look-a | DM_CFG+2 (0x1001FB36 or 0x1001FEDE by layout): the user's Focus View on/off byte | temporarily 0 during a home paint with an empty block selected; restored on merge exit | runtime | code | — |
<!-- END TABLE -->

### Look A in more detail

Parts (addresses and room in the Memory section): header module (title bar, block tiles, I/O tiles) at `0x1008cd00`
with **0 bytes** spare; reset copy `0x1008e4e0`; screen module near part `0x1008e540` (52 B spare) and far part
`0x29f90000`; level meters `0x29f70000`; header font `0x29f80000`; boot module `0x29f60000`; audio-core hooks
`0x200066d0` [code]. Sources: `helix-floor/floor/m4/look_*.c`, `io_meter.c`, `m0_idle.s`; staged by
`helix-floor/floor/stage_look.py` from the prebuilt parts listed in `m4/look_a.json`.

**Boot sequence.** (1) The image carries a blob "LAA1" at `0x28156d20` (end of segment 2) holding font, far part,
meters and boot module. (2) The reset code's call at `0x10000118` now goes to `look_reset`, which copies the blob's
parts to their addresses and then runs the stock zeroing, which wipes the blob [emulator]. (3) The system-delay
trampoline literal `0x28156af4` points at `lb_delay`; when called from the footswitch loop it counts: after 3000
consecutive calls (about 3 s) with Home shown, no menu and no move mode, it creates its own task (stack `0x1800`) or
gives up (status 3 no free task, 4 start failed) [emulator]. (4) The task runs `check()`: 19 refusal codes (status
`0x100 + n`) cover a foreign home paint, changed setter bytes, a taken Preferences slot, a non-stock view paint and
so on; when refused it writes nothing and the Floor keeps its stock look [emulator]. (5) Otherwise `switch_on()`
writes every hook with interrupts masked: `lh_paint` then `lp_home` in front of `dm_paint`, three page paints, four
show/hide handlers, the frame present, the event post and value-text literals, eight stock routines (text, picture,
rect position, rect size, slider, rectangle fill, picture paint, preset rows) and the Preferences slots last; it then
posts Home twice and sets status 2 [emulator]. Key slots are taken later, while each page is shown [code].
`lb_status` sits at `0x29f61038`. (6) The audio-core (M0) part keeps the receive ring running when no USB audio
stream is open, which feeds the level meters [emulator]; installed and soaked on a Floor 2026-12-01 [Floor].

**Font.** "LAF5" at `0x29f80000`: eight atlases (preset 46 px, snapshot 30, digit 34, label 17, small 18, I/O name
14, I/O tag 11, I/O drawings), each 95 glyphs (ASCII 32..126) of 4-bit alpha, 8 pixels to a little-endian word,
blended through a 16-entry colour table [code]. The screen module adds its own 23-px name atlas in SDRAM [code]. Fonts
come from Roboto-Bold via `look_header.py font_blob()`.

**Level meters** (`io_meter.c`): a 48 × 5 bar under a home I/O tile and a 104 × 6 bar on the model list's strip, green
then red for 1 s after a clip; drawn in the present chain and every 33 ms from the delay tick. Running on the 10 µs
system tick froze a Floor [Floor] 2026-12-01.

**Model grid and keyboard.** Setting 118 "Model List View" (0 List, 1 Grid) and 119 "Name Entry Keyboard" (0 Wheel,
1 QWERTY) are shown on Preferences page 2 (slots `0x280c3ea0` / `0x280c3ea2`, stock 382 = empty) [stock]. Look A reads
them from the main store `0x284e80ac + 40 × id + 0xc`, never writes them [code]; both defaults are "1" by source
comment only. The value-text hook must be in place before the slot is filled: showing a spare id without it froze a
Floor (the stock text routine calls itself until the stack overflows) [Floor] 2026-11-30.

**Global Settings cards.** Six cards, 248 × 104, three to a row, one per stock category; `lp_gs` moves the stock
pictures and names into them on show and puts them back on hide [emulator]. Headnoodle's PRs #38 / #39 bring seven
categories, which this layout does not yet fit, and claim id 118 too [code].

**Seen on a Floor:** header and tiles from RAM with timings, 2026-11-28; meters and the preset list in rows from RAM,
2026-12-01; a `stage_look.py` build installed with a 2-hour soak passed, 2026-12-01, built for layout `0x1001f98c`,
which is neither prebuilt layout [Floor]. The prebuilt layouts `0x1001fb34` / `0x1001fedc` used by the builder have
run only in the emulator [emulator]. A Look A build was on the owner's Floor on 2026-12-02 per the project notes, build not
stated [Floor] (not re-checked). Pictures: `helix-floor/docs/look-a/` (11 files) [Floor] (no date).

**The 22 settings report.** The test build's README says that on savedadodo's Floor 22 Global Settings went back to
their defaults after installing Look A, and asks testers to note every page first [Floor] (reported, before
2026-12-02). What the notes know: Look A's code writes no setting values, only labels and Preferences slots [code];
and any firmware install ends with boot flag 1, "restore select factory settings", which resets some Preferences on
its own [Floor] 2026-11-13. What they do not know: which 22 settings, which build, and whether the install or Look A
caused it. Linking the two is a guess [guess].

### The screen mirror as a reading tool

The mirror (`m4/floor_mirror.s`, ported from HXtra by wisemandenny) answers editor command `0x52` with the screen
rows that changed since the last request. It reads the frame on screen from LCD UPBASE (`0x40008010`), falling back to
FB0 if UPBASE looks wrong, keeps an 8-bit hash per row, and sends a 60-byte row bitmap plus each changed row, sleeping
every 32 rows [code]. A full frame takes about 1.6-2.4 s; hashing about 40 ms [Floor] 2026-11-13. Command `0x50` can
point the reader at any 128 KB-aligned window instead of the screen, so a test can read a framebuffer that is not
shown. With `0x51` (input) and `0x52` (rows), a session can press keys and compare exact pixels without a camera,
which is how the 2026-11-13 key codes and many layouts were checked [Floor]. `0x50` also pokes and calls any address;
the firmware does not restrict it, only the PC tool does [code].

### Contradictions in the notes

| Topic | Sources disagree | What the code supports |
|---|---|---|
| Picture widget fields | FINDINGS:883 "+4 image, +8 tint"; FINDINGS:909 "+0 index, +4 index again, +8 mask (-1 none)" | the meter writes `+0`/`+4` index, `+8` mask −1; Look A reads `+0` |
| Task sleep `0x1008971c` units | µs (`floor_mirror.s`), ticks × 10 (`rt_delay.s`), ms (`sharc_ramboot.s`) | Look A calls it with 100000 for 100 ms (µs); not measured |
| LCD boot init | `0x2808ab8a` (`floor_mirror.s:29`) vs `0x2808ab56` (FINDINGS:867) | unsettled; perhaps call site vs function |
| Home press value | meter comment: 0 panel, 1 mirror; FINDINGS: real press posts 1, 2, 3 | code accepts value ≤ 1 as press |
| Font format | `look_header.py` docstring "LAF4", 5 atlases | code writes and checks "LAF5", 8 atlases |
| Boot task stack | `look_boot.c` comment 1 KB | created with `0x1800`; tests check it |
| Look A extent | `floor_emmc.py`: to `0x29fa0000` | Global EQ state uses `0x29fa0000..0x29fa17e0`, unreserved |
| Present vs swap | present literal → `0x100032f9`; FINDINGS names swap `0x10003264` | not reconciled; may be two steps |

### Before changing this

- Draw into both framebuffers or track per frame what was drawn; the stock repaints only changed widgets, so a
  one-frame drawing leaves a stale copy that shows every other frame.
- Do not rewrite the home view's paint pointer, the event-post trampoline or the value-text trampoline without
  chaining to whoever holds them; Look A checks each of them and stays stock-looking (status `0x100 + n`) if they move.
- Never call a stock setter on something that is not a widget: it froze a Floor on 2026-11-29.
- Fill a Preferences slot only after its value-text handler exists; a spare id without text froze a Floor on
  2026-11-30.
- Keep work off the 10 µs system tick and out of SDRAM code where speed matters (far code is about seven times slower);
  meters on the tick froze a Floor.
- Before using SDRAM above `0x29f00000`, check the Memory section: an old picture buffer overwrote Look A's code and
  froze a Floor on 2026-12-02.

## Global Settings

A Global Setting is one of the values under the Floor's Global Settings menu (Preferences, Ins/Outs, MIDI/Tempo and
so on): it belongs to the unit, not to a preset, and it survives a restart. Every setting has a number, its ID; the
firmware keeps the values in a table indexed by that ID, and the menu, the knob handling and the save code all find a
setting by its ID. Our features add their own switches by borrowing IDs that Line 6 left unused. Two features must
never pick the same ID: there is only one value per ID, so the second feature would read and change the first one's
setting without any warning (switching one would silently switch the other).

### How the stock firmware stores them

| Part | Address | What it does | Evidence |
|---|---|---|---|
| GET_VALUE (id, out) | `0x28150828` | Reads one setting: out byte = type, out + 4 = the u32 value; returns 0, or -3 for an ID with no store. 406 call sites. | [stock] |
| Store get / setter | `0x2814f2a8` / `0x2814f448` | The setter switches on all 382 IDs (table `0x2814f4b6`); 83 IDs, every spare one among them, take the plain path `0x2814f8e4` | [stock] |
| Settings mutex | `0x284e8098` | Taken by GET_VALUE, store get and setter | [stock] |
| Main store, IDs 0..136 | `0x284e80ac` | 40-byte records: +4 ID, +8 type, **+0xc value**, +0x10/+0x14 min, +0x18/+0x1c max, +0x20/+0x24 default | [stock] |
| Floor stores A / B / C | `0x284e66fc` / `0x284e6990` / `0x284e6bf8` | IDs 150..164 and 190..203 (44-byte records, value +8); IDs 250..381 (40-byte, value +0xc) | [stock] |
| Limits function | `0x2814ea2c` | Fills type, value, min, max, default for IDs 0..136, 155 and 250..381 | [stock] |
| Labels, long / short | `0x28097c58` / `0x28098acc` | 27 bytes an ID, "Section\nName", IDs 0..136 only | [stock] |
| Value text | `0x280941c0` (id, value*, out, size) | Turns a value into the words shown ("On", "Meters"); a switch on every ID | [code] |
| Category page tables | `0x280c3e08` .. `0x280c3e8c` | u16 IDs, 6 a page; empty slot = 382 (`0x17e`); page counts u32[6] at `0x280c3e74`; titles `0x280c3ebc` | [stock] |
| Slot to ID / slot paint / knob | `0x280c2cd8` / `0x280c2da4` / `0x280c235c` | `table[page*6 + slot]`; paint; a knob turn steps the slot's setting via `0x28122a48` | [code] |

A value's address in the main store is `0x284e80ac + 40*id + 0xc`. The highest valid ID is 381 (`0x17d`); all four
accessors refuse 382 and up [stock]. IDs 137..149, 165..189 and 204..249 have no store at all [stock]. Type codes 1, 2
and 3 most likely mean bool, int and float [guess, from the value shapes]. IDs 15 and 16 (tempo) read from
`0x284e9648` instead when the byte at `0x2818a32c` is non-zero [stock].

The Preferences category has two pages: page 1 holds 73, 65, 27, 103, 104, 128; page 2 holds 127 (Auto Impedance),
136 (Link Dual Cabs) and four empty slots at `0x280c3e9c`, `0x280c3e9e`, `0x280c3ea0`, `0x280c3ea2` [stock]. Those
four slots are where our settings appear today.

**Saving and resets.** The stores themselves are RAM, zero-filled at boot [stock]; the main store is loaded from a
file ("Globals file 1") by `0x280fa8e8` [stock for the reader; the file meaning is from PR #38, code]. Which eMMC
partition holds it, and when a changed value is written back, is not found [guess]. A restart keeps the values: the DSP
meter's Paths = Meters stayed set after a restart [Floor, 2026-11-13]. A firmware install resets them to the stock
defaults: the install ends with the post-update boot flag 1, and the Globals reset `0x280fa758` deletes the Globals
files on that boot [Floor, meter v6, 2026-11-13; routine: stock]. This explains the report of 22 settings back at their
defaults on savedadodo's Floor after installing Look A, though no source proves that cause [guess].

### Who owns which ID today

| ID | Shown as | Owner (flag) | Values (default) | Hooked in | Evidence |
|---|---|---|---|---|---|
| 74 | DSP Meter / Blocks | DSP meter (`NAM_DSP_METER=1`) | 0 = On, 1 = Off (1, Off) | labels in the image, slot `0x280c3e9c`, text by `dm_text` | [Floor] 2026-11-13/15; [emulator] `test_dsp_meter.py` |
| 122 | DSP Meter / Paths | DSP meter; also read by Look A's header | 0 Off, 1 Meters, 2 Numbers (1); out of range acts as 2 | slot `0x280c3e9e`, `dm_text` | [Floor] 2026-11-13; [emulator] |
| 118 | Model List / View | Look A | 0 = List, 1 = Grid (1) | labels and slot `0x280c3ea0` written at boot by `look_boot.c`, text by `lp_text` | [code] + [emulator] |
| 119 | Name Entry / Keyboard | Look A | 0 = stock wheel, 1 = QWERTY (1) | slot `0x280c3ea2`, `lp_text` | [code] + [emulator] |

All four use the stock limits unchanged (74 and 118 int 0..1 default 1, 119 bool default 1, 122 int 0..2 default 1)
[stock, by emulating the limits function]. The meter and Look A's header read with GET_VALUE; Look A's screens read the
store word directly, without the mutex (`m4/look_panel.c:127,550`) [code].

Spare IDs were established by a scan of the stock image made for this map on 2026-12-04 (label tables, immediate
loads, the setter table; the scripts are kept with the research notes, not in the repository): an ID counts as spare if both its labels are empty, no stock code loads it as an immediate before calling
one of the five accessors, and the setter takes its plain path. That leaves 20 IDs: 57..63, 74, 118..125, 129..132
[stock]. The scan cannot see an ID computed at run time, and the save and restore code touches every record by design,
so "spare" means "no stock feature found that uses it", not proof. Free today on main, with no owner in main or in the
open pull requests: 58..63, 120, 121, 123..125, 129..132 (15 IDs).

<!-- TABLE: settings -->
| ID | Name | Owner | Status | Values | Stored | Sure |
|---|---|---|---|---|---|---|
| 57 | settings.marker | pr-38 | open-pr | 0x5E7 << 20 \| one bit per POOL ID declared (outside stock limits int 0..1023 d0); on no page | main store, value u32 at 0x284e89a0 (settings.value_addr) | code |
| 57 |  | none | free | type 2, 0..1023 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e89a0 | stock |
| 58 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 1 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e89c8 (settings.value_addr) | code |
| 58 |  | none | free | type 2, 0..1023 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e89c8 | stock |
| 59 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 2 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e89f0 (settings.value_addr) | code |
| 59 |  | none | free | type 2, 0..1023 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e89f0 | stock |
| 60 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 3 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e8a18 (settings.value_addr) | code |
| 60 |  | none | free | type 2, 0..1023 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e8a18 | stock |
| 61 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 4 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e8a40 (settings.value_addr) | code |
| 61 |  | none | free | type 2, 0..1023 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e8a40 | stock |
| 62 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 5 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e8a68 (settings.value_addr) | code |
| 62 |  | none | free | type 2, 0..1023 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e8a68 | stock |
| 63 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 6 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e8a90 (settings.value_addr) | code |
| 63 |  | none | free | type 2, 0..100 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e8a90 | stock |
| 74 | DSP meter setting (74) | dsp-meter | main |  | Look A reads it only through the DSP meter module's settings bytes (DM_CFG) | code |
| 74 | dsp_meter.blocks (DSP Meter / Blocks) | pr-38 | open-pr | ('On', 'Off') | main store, value u32 at 0x284e8c48 (settings.value_addr) | code |
| 118 | Model List View | look-a | main | 0 = List, 1 = Grid | stock main settings store 0x284E80AC + 40*118, value at +0xC (read as a store word, not via GET_VALUE); written only by the stock Global Settings UI via Preferences page … | code |
| 118 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 8 of the marker); not in IDS; PR #38 SETTINGS.md lists it free (clashes with Look A on main) | main store, value u32 at 0x284e9328 (settings.value_addr) | code |
| 118 | ir_filter.enabled (IR/NAM / Slot Filter) | pr-39 | open-pr | ('Off', 'On'); a value other than 0 counts as On; int 0..1 range (same as stock) | main store, value u32 at 0x284e9328 (settings.value_addr(118) written into ir_filter.s's if_on word, offset 460) | Floor |
| 119 | Name Entry Keyboard | look-a | main | 0 = Wheel (stock), 1 = QWERTY | stock main settings store 0x284E80AC + 40*119, value at +0xC; written only by the stock Global Settings UI via Preferences page 2 slot 0x280C3EA2; saved with the other … | code |
| 119 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 9 of the marker); not in IDS; PR #38 SETTINGS.md lists it free (clashes with Look A on main) | main store, value u32 at 0x284e9350 (settings.value_addr) | code |
| 120 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 10 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e9378 (settings.value_addr) | code |
| 120 |  | none | free | type 1, 0..1 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e9378 | stock |
| 121 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 11 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e93a0 (settings.value_addr) | code |
| 121 |  | none | free | type 2, 0..14 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e93a0 | stock |
| 122 | DSP Meter / Paths | dsp-meter | main | 0 = Off (header then draws no DSP card) | read by Look A's header via GET_VALUE 0x28150829; also through DM_CFG bytes | code |
| 122 | dsp_meter.paths (DSP Meter / Paths) | pr-38 | open-pr | ('Off', 'Meters', 'Numbers') | main store, value u32 at 0x284e93c8 (settings.value_addr) | code |
| 123 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 13 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e93f0 (settings.value_addr) | code |
| 123 |  | none | free | type 3, -14..12 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e93f0 | stock |
| 124 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 14 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e9418 (settings.value_addr) | code |
| 124 |  | none | free | type 1, 0..1 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e9418 | stock |
| 125 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 15 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e9440 (settings.value_addr) | code |
| 125 |  | none | free | type 1, 0..1 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e9440 | stock |
| 129 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 16 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e94e0 (settings.value_addr) | code |
| 129 |  | none | free | type 1, 0..1 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e94e0 | stock |
| 130 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 17 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e9508 (settings.value_addr) | code |
| 130 |  | none | free | type 2, 0..9 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e9508 | stock |
| 131 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 18 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e9530 (settings.value_addr) | code |
| 131 |  | none | free | type 2, 0..9 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e9530 | stock |
| 132 | (POOL reserve, unassigned) | pr-38 | open-pr | in POOL (bit 19 of the marker); not in IDS; PR #38 SETTINGS.md lists it free | main store, value u32 at 0x284e9558 (settings.value_addr) | code |
| 132 |  | none | free | type 1, 0..1 (stock limits function 0x2814ea2c, emulated (limits.py): type 1/2/3 (bool/int/float meaning GUESS)) | main store, value u32 at 0x284e9558 | stock |

The other 278 rows (Line 6's own settings, IDs 0..136 and the label tables) are in `firmware_map.json` under `settings.ids`.

Clashes open pull requests would add (the check requires this list to be exact):

| ID | Claimed by |
|---|---|
| 74 | dsp-meter, pr-38 |
| 118 | look-a, pr-38, pr-39 |
| 119 | look-a, pr-38 |
| 122 | dsp-meter, pr-38 |
<!-- END TABLE -->

### How to add a setting today

There is no settings framework on main. The DSP meter (`helix-floor/floor/dsp_meter.py`, `m4/floor_dsp_meter.s`) and
Look A (`m4/look_boot.c`, `auto/look_panel_live.py`) each do the same four steps by hand:

1. **Pick a spare ID whose stock limits already fit.** No limits patch exists on main, so the range and default are
   whatever the stock limits function gives; check them first (the table above, or `limits.json` in the notes).
2. **Write the two 27-byte labels** "Section\nName" at `0x28097c58 + 27*id` and `0x28098acc + 27*id`. The meter does
   it in the image after asserting both are empty (`dsp_meter.py:141-145`); Look A does it in RAM at boot after checking
   each is empty or already its own (`look_boot.c:183-190, 265-267`).
3. **Add a value-text entry.** The meter puts an 8-byte trampoline (a jump written over the start of a stock routine)
   on `0x280941c0` that goes to `dm_text`; `dm_text` answers 74 and 122 and otherwise replays the two overwritten
   instructions and continues at `0x280941c8`. Look A replaces that trampoline's literal (the address word it jumps to)
   at `0x280941c4` with `lp_text`, which answers 118 and 119 and otherwise jumps to the old literal. The chain is
   `lp_text` -> `dm_text` -> stock. Without an entry the stock value text calls itself on a spare ID until its stack
   overflows: a Floor froze this way [Floor, 2026-11-30].
4. **Put the ID into an empty page slot last** (u16, replacing 382), so the menu never shows it without a name or text
   (`look_boot.c:268`). The meter writes `0x280c3e9c` / `0x280c3e9e` in the image; Look A writes `0x280c3ea0` /
   `0x280c3ea2` at boot.

The stock code then provides the knob, the saving and Restore Global Settings. Read the value with GET_VALUE, or one
word at `0x284e80ac + 40*id + 0xc`.

### headnoodle's pull requests #38 and #39

**PR #38** (headnoodle, "Floor: on-unit settings for features", open) adds a settings framework: a
module that declares settings in a table, its own limits, labels and value text, and a seventh Global Settings
category "Unbound" drawn as a 4 x 2 grid. It trampolines the limits function `0x2814ea2c`, the Globals reset `0x280fa758`
(to carry declared values over an install, keyed by a marker in ID 57), the end of the settings boot init `0x281514a4`
and the value text `0x280941c0`, and hooks the category screen at `0x280c3f2c`, `0x280c4128`, `0x280c41f0`,
`0x280c4420`, `0x280c2d54`, `0x280c3b1c`, `0x280c3740`, `0x280c3200`, `0x280c2f54` [code]. Its ID pool (`POOL`) is all
20 spare IDs; it assigns 57 (marker, value `0x5e7 << 20` plus one bit per declared pool ID) and moves the meter's 74 and
122 to Unbound > DSP Meter. Its module (at least 1,560 bytes) goes in the segment 0 cave if there is room, otherwise
after segment 1, checked only against `0x10092000`. The owner reports values kept over restart, reinstall of the same
image and power cycle [Floor, owner-reported, 2026-12-01, image `0458809e`].

**PR #39** ("IR/NAM filter switch in Global Settings > Unbound", open, depends on #38) declares ID 118
`ir_filter.enabled`, Off/On, default 1 = On, and points `ir_filter.s`'s `if_on` word at its store value [code; the PR
reports a Floor run, owner-reported 2026-12-01].

Clashes with main:

| Where | Main | #38 / #39 | Effect |
|---|---|---|---|
| ID 118 | Look A Model List / View | #38 lists it free; #39 claims it | Both share one value: turning the filter Off would switch the model list to List [code] |
| ID 119 | Look A Keyboard | both list it free | the pool could hand it out again [code] |
| Module place | Look A's header module is fixed at `0x1008cd00`; `stage_look.py` refuses a build whose segment 1 ends past it | #38's module is appended after segment 1 | The project notes report every Look A mix refused (ML over by 132 B, PML by 1,724 B) [code] |
| Value-text chain | `lp_text` -> `dm_text` -> stock | `fs_text` replaces `dm_text` | Look A's check still passes, giving `lp_text` -> `fs_text` -> stock, so #39's text for 118 would be hidden by "List"/"Grid" [guess, not run] |
| Category screen | Look A draws six cards and replaces the show/hide pointer at `0x281753c0` | seven categories, 4 x 2 grid | one owner needed; Look A would need a seventh card [code] |
| Preferences page 2 | meter in slots 3-4, Look A in 5-6 | #38 empties the meter's slots | a #38 setting declared on Preferences would take `0x280c3e9c` [code] |

Decision recorded in the notes: the owner and savedadodo want #38 and #39 merged (2026-12-02); #38 is to be redone to fit Look
A first (IDs, module place, one value-text chain, the seventh card) before either lands.

**Suggestion (not agreed):** one place hands out IDs. The registry is the map's JSON (`firmware_map.json`, the
`settings` table): each spare ID has one row with its owner, flag and values, and the map's test fails when two
features declare the same ID, when a module's source names an ID the registry gives to someone else, or when a
framework pool includes an owned ID. A new feature claims an ID by a pull request that edits that row; #38's `POOL`
would be generated from (or checked against) the registry's free rows, so 118 and 119 never appear in it.

### Before changing this

- Check the ID against every owner, including Look A (118, 119), which writes its labels at boot and so does not show
  in the image: a shared ID silently couples two features.
- Put the value-text entry in place before the page slot: a spare ID shown without one freezes the Floor.
- Keep the value-text chain a single chain (`lp_text` -> meter or framework -> stock); a new trampoline over
  `0x280941c0` that ignores the literal Look A rewrites cuts out whichever hook was there first.
- Use only IDs whose stock limits fit, unless the limits function is patched too; there is no limits patch on main.
- Expect users to lose these values at every firmware install (the stock reset), unless #38's carry-over lands.
- Anything placed after segment 1 must end below Look A's header at `0x1008cd00`; `stage_look.py` refuses the build
  otherwise.

## Editor and Floor messages

HX Edit talks to the Floor over USB with a Line 6 protocol of its own: the PC sends a request ("load this preset",
"move this block"), the Floor answers. Our firmware adds four requests of its own to the stock list: one that tells HX
Edit Unbound which firmware and blocks the Floor has (0x4f), and three developer requests that copy the screen, press
keys and turn knobs, and read or write the Floor's memory (0x52, 0x51, 0x50). Our PC tools in `helix-floor/auto/`
use the same link. Only one program can hold it at a time, so HX Edit must be closed while a tool runs.

### How the link works

The Floor (Line 6 USB ID `0e41:4248`) has one vendor interface with a bulk endpoint each way, OUT `0x01` and IN
`0x81` [Floor, USB capture 2026-11-06]. Every transfer starts with an 8-byte transport header (type, version 2, length,
source and destination port) and an 8-byte stream header (SYN / FIN / DATA flags, an 8-bit sequence counter per
direction, a receive window, heartbeats); a gap in the counter drops the stream (`auto/hx/hx_dfu_reboot.py:17-29`)
[code]. A client opens a stream and selects a service: 6 is the editor, 2 the librarian, 4 notifications
(`auto/hx/hx_ctl.py:8-14`) [code; Floor for the mirror, 2026-11-13].

On the editor service a request is a MessagePack map (a compact binary form of JSON): `{0x66: seq, 0x64: command,
0x65: params}`. The answer is `{0x66: seq, 0x67: status, 0x68: result}`, status 0 for success and 255 for an error. A
request is at most 512 bytes; a longer one is cut without an error [Floor, 2026-11-14]. Our tools therefore send at
most 496 bytes of data a request.

Inside the firmware, the editor's command table sits at `0x281c927c`, 20 bytes a command (`{cmd, handler, params
check, 0}`), filled by the registrar `0x280ee19c` (commands 0..`0x7b`) from one registrations routine `0x280ee594`
that the boot calls once from `0x28093404` [Floor, 2026-11-13/14]. One note puts the handler and check at other offsets;
the layout above is the one the live bulk write relied on successfully [Floor, 2026-11-14]. Stock registers 112
commands; free in stock are `0x13`, `0x1d`, `0x1f`, `0x20`, `0x26`, `0x2c`, `0x36`, `0x37` and `0x4f`..`0x52`
[stock]. `0x00` is either free or the one call site the scan could not resolve [guess].

### Commands our firmware adds or changes

| Cmd | Request | Answer | Flag | Used by | Evidence |
|---|---|---|---|---|---|
| `0x4f` identify | no params | map `{"fmt": 1, "blocks": [[preset id, cost], ...], "feat": [...], "ver": 1, "mf": <4096 B>}` | on unless `NAM_UNBOUND_INFO=0` | the editor's `src/floor_firmware.py` (hx-edit-unbound) `ask_floor`; `auto/floor_info.py`; `auto/floor_look.py status` | registration at `0x4f`: [Floor]; full reply with "mf": [emulator] only |
| `0x52` screen rows | no params; a seq that does not follow the last one asks for every row | bin32: `0xf100`, width 800, height 480, row count, frame address, LCD control, u16[30] row bitmap, the changed rows (1,600 B each), three timings (µs) | `NAM_SCREEN_MIRROR=1` | `auto/floor_mirror.py` (shot / view / bench); peek readback | [Floor] 2026-11-13; [emulator] |
| `0x51` remote input | the **seq** carries the event: bit 15 set, class bits 14..12, code 11..6, signed value 5..0 | `{0x67: 0, 0x68: 0}` after posting the event through `0x2808b668` | `NAM_SCREEN_MIRROR=1` | `auto/floor_input.py` (tap / hold / turn) | [Floor] 2026-11-13; [emulator] |
| `0x50` peek / poke | seq bit 15 clear: peek window `(seq & 0x7fff) << 17`, 0 = screen. Bit 15 set: bit 14 builds a 32-bit pointer 14 bits at a time; neither 14 nor 13: write byte bits 7..0 at the pointer, pointer + 1; bit 13: **call Thumb code at the pointer** with r0 = bits 7..0 | as `0x51`; following `0x52` frames read 768,000 B from the window | `NAM_SCREEN_MIRROR=1` | `auto/floor_poke.py`, `floor_peek.py`, `floor_emmc.py`, `floor_look.py`, `floor_art.py`, `look_panel_live.py` and others | [Floor] FOCUS15_LIVE 2026-11-14 ("called with 41 -> stored 42", ~31 ms a request) |
| `0x50` bulk write | bin8/16 or str8/16 param, up to 496 B, copied to the poke pointer | as `0x50` | run time only: `m4/live_bulk.s` is uploaded to `0x29f00800` and swapped into `0x50`'s check slot `0x281c98c4`; gone at restart | `floor_poke.py bulk`, eMMC and picture tools | [Floor] ~157 KB/s, read back exact, 2026-11-14 |

Requests 0x51 and 0x50 pass through the stock "no parameters" check, so their data rides in the request's sequence
number: the tools set the sequence to the wanted value minus one, send, then restore it
(`auto/floor_input.py:40-47`) [code]. eMMC reads and writes use no new command: the tools upload a stub, call the
firmware's read `0x1000504d` or write `0x10005195` through the poke, and fetch the data by peek; the host only writes
sectors `0x400000`..`0x760000`, and the buffer `0x29f20000`..`0x29f60000` ends below Look A, whose code an older,
larger buffer overwrote and froze a Floor [Floor, 2026-12-02].

The 0x4f reply in detail (`helix-floor/floor/unbound_info.py`, `m4/unbound_info.s`):

| Key | Meaning |
|---|---|
| `fmt` | 1; changes only when a key changes meaning; unknown keys are ignored |
| `blocks` | the image's NAM blocks with their DSP costs: 380 NAM A2 Lite, 768 NAM Pedal, 516 NAM Lite 16, 572 NAM Lite 14 |
| `feat` | build flags: `pair`, `mirror`, `meter`, `focus` (also set by `NAM_EMMC_ART`), `art`, `clk`, `irfilter`, `real` (built with a names list, `NAM_NAMES` a path) |
| `ver` | the HX Unbound firmware's release number for HX Edit; 1 = first with the identify query |
| `mf` | 8 eMMC sectors at `0x45fff0` (the "HXMF" manifest: magic, format, JSON, CRC-32) read into `0x29904000` before the reply; a failed read sends whatever the buffer held, and the PC checks magic, length and CRC |

Several comments still say the command is `0x53` (`stage_main.py:377`, the editor's `floor_firmware.py:3-4`): the
first version used 0x53, but a stock handler wins that slot at boot and it never answered, so it moved to 0x4f
[Floor, commit `9c62aa8`, 2026-11-20].

<!-- TABLE: messages -->
| Command | Link | Name | Owner | Status | Request | Answer | Sure |
|---|---|---|---|---|---|---|---|
| `0x4f` | editor link, service 6 'editor' (MessagePack) | info / identify | unbound-info | main | {0x66: seq, 0x64: 0x4f, 0x65: nil} (NO_PARAMS check) | {0x66: seq, 0x67: 0, 0x68: map}, map = {'fmt': 1, 'blocks': [[preset id, cost], ...], 'feat': [...], 'ver': 1, 'mf': bin16 4096 B}; one message {u16 0, u16 6, u32 n} + … | emulator |
| `0x52` | editor link, service 6 'editor' (MessagePack) | screen frame | screen-mirror | main | no params; a seq that does not follow the last one (or seq 1) asks for every row | {0x66, 0x67: 0, 0x68: bin32}; bin32 LE: u16 0xF100, u16 width 800, u16 height 480, u16 rows n, u32 frame address (LCD UPBASE), u32 LCD CTRL, u16[30] row bitmap, n rows x … | Floor |
| `0x51` | editor link, service 6 'editor' (MessagePack) | remote input | screen-mirror | main | no params; seq carries the event: bit 15 set, class bits 14..12, code 11..6, value 5..0 (signed). | {0x66: seq, 0x67: 0, 0x68: 0} after posting {class, code, 0, 0, value} through the UI event post 0x2808b668 | Floor |
| `0x50` | editor link, service 6 'editor' (MessagePack) | peek window | screen-mirror | main | no params; seq bit 15 clear: (seq & 0x7fff) << 17 = window address (128 KB steps), 0 = back to the screen | as 0x51; following 0x52 frames are 480 rows of 1600 B (768,000 B) read from that address | emulator |
| `0x50` | editor link, service 6 'editor' (MessagePack) | bulk write (0x50 with bin/str params) | live-tools | runtime | after live_bulk is uploaded (0x29f00800, BULK_AT) and swapped into 0x50's params-check slot 0x281c98c4 (0x281c927c + 20*0x50 + 8): param msgpack bin8/16 or str8/16 … | as 0x51 (runs on as a normal 0x50; seq set to 0xffff so the peek window returns to the screen) | Floor |
| `HXMF` | eMMC store, 8 sectors at 0x45fff0; carried in 0x4f 'mf', read/written by poke | Art packs manifest | picture-store | main | 'HXMF', u16 format 1, u16 n, n B UTF-8 JSON, u32 CRC-32 (zlib) of bytes 0..8+n, zeros; JSON <= 4084 B; keys v, written, by, pictures_sha, store{...}, packs{gear, … | - | emulator |
| `capture-set` | no new command; eMMC picture store + HXMF manifest (via poke / bulk) | Capture set (PR #48, merged) | picture-store | main | no firmware change. Store-input nam.set {ident: png}; nam.slots entries may be {'ident'}; look rewrites the capture slot tables at picture header offset 1792 (u16[128]) … | - | emulator |
| `0x57` | editor link, service 6 'editor' (MessagePack) | restart / update mode (stock) | stock | stock | {0x3f: v} (u16), parser 0x280f75dc, handler 0x280f3480 -> reset 0x28114d88(v); v stored as boot flag, boot state = v << 8; bits 8..14, 16, 18, 19 factory-restore parts, … | accepted, completes later | Floor |
| `0x53` | editor link, service 6 'editor' (MessagePack) | stock command (not ours) | stock | stock | - | - | Floor |
| `0x14` | editor link, service 6 'editor' (MessagePack) | load preset (stock) | stock | stock | {0x6b: setlist, 0x6c: preset} (switches preset; no flash write) | - | code |
| `0x15` | editor link, service 6 'editor' (MessagePack) | set edit buffer (stock) | stock | stock | {0x6e: l6-helix preset blob} (edit buffer only; no save) | - | code |
| `0x16` | editor link, service 6 'editor' (MessagePack) | get edit buffer (stock) | stock | stock | - | l6-helix preset blob | code |
| `0x17` | editor link, service 6 'editor' (MessagePack) | get current preset (stock) | stock | stock | - | {0x6b: setlist, 0x6c: preset, 0x6d: name, 0x75: modified?, ...} | code |
| `0x2b` | editor link, service 6 'editor' (MessagePack) | move a block (stock) | stock | stock | {0x4b: from, 0x4c: to} | - | code |
| `0x01` | editor link, service 2 'librarian' (MessagePack) | preset list (stock) | stock | stock | {0x6b: setlist} | - | code |
| `0xff` | editor link, service 2 'librarian' (MessagePack) | begin export (stock, IR export) | stock | stock | {} | - | code |
| `0xfe` | editor link, service 2 'librarian' (MessagePack) | end export (stock, IR export) | stock | stock | {} | - | code |
| `0x0c` | editor link, service 2 'librarian' (MessagePack) | IR info (stock, IR export) | stock | stock | {0x70: slot} | {0x70: slot, 0x72: 1 if used, 0x6d: name, ...} | code |
| `0x0b` | editor link, service 2 'librarian' (MessagePack) | IR data (stock, IR export) | stock | stock | {0x70: slot, 0x65: 2} | IR payload (8192 B for a NAM profile) | code |
| `0xf0/0xf1` | internal M4 -> SHARC DSP message (not USB) | User IR load / clear | ir-filter | main | observed by ir_filter's if_send on the DSP send veneer 0x281567b0 | - | code |
| `0xf/0x10` | internal M4 -> DSP settings send (not USB) | tempo settings send | clk-stop | main | tempo send 0x2813ae68(ctx, id 0x10 or 0xf, {type 3, float}) bracketed by 0x28148154 + lock | - | code |
| `midi-cc-pc` | MIDI (winmm, auto/midi.py) | CC / Program Change | stock | stock | CC 32 = setlist, then PC | - | code |
| `midi-clock-0xf8` | MIDI | MIDI clock | stock | stock | 0xF8 | - | code |
| `sysex-identity` | MIDI sysex | universal identity request | stock | stock | F0 7E 7F 06 01 F7 | - | code |
| `0x20` | USB control pipe vendor request, RAM loader device 1209:0001 (Stomp only; not reachable on the Floor) | RB INFO | ramboot | main | IN 64: 'RAMB', version, flags, ... | - | code |
| `0x21` | USB control pipe vendor request, RAM loader device 1209:0001 (Stomp only; not reachable on the Floor) | RB ADDR | ramboot | main | OUT 0: pointer = wValue \| wIndex << 16 | - | code |
| `0x22` | USB control pipe vendor request, RAM loader device 1209:0001 (Stomp only; not reachable on the Floor) | RB DATA | ramboot | main | OUT n <= 4096: n bytes at the pointer, which moves on | - | code |
| `0x23` | USB control pipe vendor request, RAM loader device 1209:0001 (Stomp only; not reachable on the Floor) | RB LEN | ramboot | main | OUT 0: length = wValue \| wIndex << 16 | - | code |
| `0x24` | USB control pipe vendor request, RAM loader device 1209:0001 (Stomp only; not reachable on the Floor) | RB CRC | ramboot | main | IN 4: CRC-32 of SDRAM [pointer, pointer + length) | - | code |
| `0x25` | USB control pipe vendor request, RAM loader device 1209:0001 (Stomp only; not reachable on the Floor) | RB EMMC_CRC | ramboot | main | IN 8: CRC-32 of eMMC sectors [wValue \| wIndex << 16, + length), status | - | code |
| `0x26` | USB control pipe vendor request, RAM loader device 1209:0001 (Stomp only; not reachable on the Floor) | RB GO | ramboot | main | OUT 0, wValue 0x60b0: boot from the descriptor at 0x29eff000 | - | code |
| `usb_mon-0x01` | USB control pipe vendor request, RAM loader device 1209:0001 (Stomp only; not reachable on the Floor) | usb_mon text | ramboot | main | IN request 1, length 64: up to 63 bytes queued by usb_putc() | - | code |
| `usb_mon-0x02` | USB control pipe vendor request, RAM loader device 1209:0001 (Stomp only; not reachable on the Floor) | usb_mon command | ramboot | main | OUT request 2: a command for usb_command(): wValue, and wIndex above it | - | code |
| `0x51/spy-ring` | USB, HX Edit editor service 6 (framing {u16 0, u16 6, u32 len} + prefix + body) | read the spy event ring (spy builds) | screen-mirror |  | 0x51 without bit 15: bit14 = head counter, else bits 5..2 slot, bits 1..0 the 7-bit chunk | as 0x51, the answer in the reply's status 0x67 | Floor |
| `0x50/peek-set` | USB, HX Edit editor service 6 (framing {u16 0, u16 6, u32 len} + prefix + body) | set 0x52's peek window | screen-mirror |  | bit15 clear: peek window = (seq & 0x7fff) << 17 (0 = screen; window reads always send all rows) | as 0x50 | Floor |
| `0x50/pointer` | USB, HX Edit editor service 6 (framing {u16 0, u16 6, u32 len} + prefix + body) | set poke pointer | screen-mirror |  | bit15+bit14: pointer = pointer << 14 \| bits 13..0 (three requests set an address) | as 0x50 | Floor |
| `0x50/poke-byte` | USB, HX Edit editor service 6 (framing {u16 0, u16 6, u32 len} + prefix + body) | write one byte | screen-mirror |  | bit15 only: byte bits 7..0 written at pointer, pointer++ (firmware does not restrict the address; host refuses non-RAM) | as 0x50 | Floor |
| `0x50/call` | USB, HX Edit editor service 6 (framing {u16 0, u16 6, u32 len} + prefix + body) | call code at pointer | screen-mirror |  | bit15+bit13: call Thumb code at pointer with r0 = bits 7..0, in the editor task | as 0x50 | Floor |
| `0x50/bulk` | USB, HX Edit editor service 6 (framing {u16 0, u16 6, u32 len} + prefix + body) | bulk write (after live_bulk is installed) | live-tools |  | 0x50 with a bin8/16/str8/16 param: copied to fm_ptr (live_bulk replaces 0x50's check pointer at 0x281c98c4); 496-B chunks (editor request max 512 B) | as 0x50 | Floor |
| `0xf0` | ARM->SHARC DSP message (sniffed by if_send, not a USB command) | User IR load | ir-filter |  | {u8 tag 6 (blob), -, -, -, u32 buffer}; buffer {n*ch+3, slot (0-based), n, ch, samples from +16}; capture header words 0.5, -0.5, 3.0; word 4 = 627/1024 = NAM Pedal model | - | emulator |
| `0xf1` | ARM->SHARC DSP message (sniffed by if_send, not a USB command) | User IR clear | ir-filter |  | {u8 tag 2 (int), u32 slot} | - | emulator |
<!-- END TABLE -->

### The trampoline at `0x280ee594`

All four commands are registered by one 8-byte trampoline (`ldr.w pc, [pc]` plus an address) over the start of the
stock registrations routine. With the mirror alone it jumps to `fm_regall`, which replays the overwritten `push` and
two `bl` calls, continues at `0x280ee59e`, then registers 0x52, 0x51, 0x50. When the info module is built (the
default) its `ui_regall` owns the trampoline instead: it runs `fm_regall` if the mirror is built, or its own copy of
the stock registrations (`ui_stock`), then registers 0x4f. The order with both is 0x52, 0x51, 0x50, 0x4f
(`helix-floor/floor/test_unbound_info.py:209-216`) [emulator]. Both modules assert the stock bytes first; with the mirror present
the info module asserts the mirror's trampoline instead [stock].

### What HX Edit Unbound relies on

The editor sends only 0x4f, from `src/floor_firmware.py` in hx-edit-unbound (`ask_floor`, 1.5 s timeout), before stock HX Edit takes the
link. `from_identity` needs `fmt` 1 and block 380, understands blocks 380, 768, 516 and 572 with their costs, and
ignores `feat` [code]. The Art packs tab reads names, art packs ("art" in `feat`) and version from the JSON of
`floor_look.py status` [code]. A stock Floor or an older build answers 0x4f with status 255, and the editor falls back
to its own setting (`unbound_info.py:21-22`) [code]. The pairing contract (`EDITOR.md`) says that any change to model
IDs, parameter order, capture format or DSP variants needs a paired editor change and evidence; Lite 16 / 14 need editor
PR #28 or later, which reads them from 0x4f. Raise `ver` whenever something the editor relies on changes.

### Stock commands and other channels our tools depend on

- **0x57 restart / update mode**: `{0x3f: v}`, parser `0x280f75dc`, handler `0x280f3480`. The tools send only 0
  (restart, back in about 30 s) or `0x200` (update mode) [Floor, 2026-11-13]. The value becomes the persistent boot
  flag; other bits select factory-restore parts (`0xc0f00` = all), so never send other values. One older note calls
  the code at `0x280f348c` a "demo editor handler"; the boot-flag reading is the later one.
- **Update mode** also comes from MODE + TAP at power-on; it enumerates as `0e41:4248`, not as an NXP DFU device
  [Floor, 2026-11-03].
- **Librarian and stock editor commands** (load preset, edit buffer, IR export) are used unchanged by `hx_ctl.py` and
  the editor's `nam_inventory.py`. `NAM_IR_FILTER=1` changes only what happens after the stock set-model and parameter
  commands [code].
- **MIDI** is not a command channel of ours: `auto/midi.py` sends CC, PC, clock and the universal identity request.
  `NAM_CLK_STOP=1` fixes the pitch jump when MIDI clock stops (within ±5 cents against stock +43..+125) by bracketing
  internal tempo sends [Floor, 2026-11-15]. Contradiction: a static read finds an identity reply at `0x280c8a22`
  [code], but on the unit the Floor sent nothing back [Floor, 2026-11-06]; the unit result stands until retested.
- **RAM boot / DFU monitor** (`src/ramboot/`, vendor requests `0x20`..`0x26`) is Stomp only: run-from-RAM is closed on
  the Floor without hardware boot pins [Floor, 2026-11-01].

### PR #48 (capture set), merged

PR #48 (Suddl3, merged with its review fixes in PR #50) adds no firmware code and no command. It lets the store input carry a capture set, rewrites the
capture slot tables in the picture and icon store headers (offsets 1792 and 1920) on the eMMC and in their RAM copies,
narrows `pictures_sha` to header bytes 0..1791 (the old hash is still accepted), and adds `packs.captures.set` to the
manifest, which stays format 1 [code + emulator; the PRs say nothing was run on a Floor]. The two slot tables are in the memory map as `focus-hdr-capture-slots` (`0x29900700`, header +1792) and
`focus-icon-capture-slots` (`0x29a00780`, icon header +1920); `auto/floor_look.py` writes them in place, and PR #50
makes a look write the manifest and record before its RAM writes and change only the slots its file lists [code +
emulator].

### Safety

0x50 writes any address and calls any code with no check in the firmware; only the host tools refuse addresses
outside RAM [code]. 0x51 drives the menus as if keys were pressed (a remote turn once changed Duplicate PC Send
[Floor, 2026-11-13]). 0x50, 0x51, 0x52 and the bulk write are developer tools and should never be exposed by the editor.
The editor's Send to Floor runs `floor_look.py send`, which writes pictures and the manifest over the poke and eMMC
stubs; it depends on the mirror being built (every browser-builder mix has it) and on HX Edit being closed [code]. A narrower
command for it does not exist yet.

### Contradictions

- `0x4f` vs `0x53` in comments (above); code and the Floor say 0x4f.
- Command table entry layout (two notes); the live bulk swap supports `{cmd, handler, check, 0}`.
- Registrations at `0x280ee594` or `0x280ee596`: two bytes apart, likely instruction vs function start [guess].
- Mirror row hash: an early note says 16-bit; the code and later notes say 8-bit.
- `screen_mirror.py`'s docstring lists only 0x52 and 0x51; the module also registers 0x50.
- `unbound_info.s:1` says `NAM_UNBOUND_INFO=1` turns it on; the build (`unbound_info.py:42`) has it on by default.
- MIDI identity reply: static read vs unit (above).

### Before changing this

- Take a new command number only from the stock-free list and check it against our four; 0x53 looked free and was not.
- Any new module that takes the `0x280ee594` trampoline must chain the existing owner (`ui_regall` / `fm_regall`), or
  the commands registered before it disappear.
- Keep every request under 512 bytes: longer ones are cut with no error.
- Never send 0x57 values other than 0 and `0x200`: the other bits trigger factory restores.
- 0x50 can write and run anything; keep it out of the editor's normal paths and keep the host-side address checks.
- Bump `ver` (and `fmt` when a key changes meaning) when the 0x4f reply changes; the editor decides what to offer
  from it.

## The eMMC: partitions and our picture store

The Floor keeps everything on one storage chip, an eMMC card of about 3.7 GB soldered to the board. It is read and
written in sectors of 512 bytes. Line 6's firmware parts (the main program, the DSP code, the model list, the stock
pictures, the cabs) each live in a numbered *partition*, a fixed run of sectors whose start and size the main program
knows. The owner's own data (system data, IRs and NAM captures) sits in gaps between those partitions. Our Focus View
pictures, block icons and backgrounds live in a store of our own, well past the end of everything Line 6 uses. This
section says where each of these is, how one of our early builds destroyed user data by overrunning a partition, what
now stops that, and what to keep in mind before writing to the card.

### The partition table

The main program carries its own table: 16 records `{header sector, data sector, size in sectors}` at
`0x281160dc..0x28116198`, indexed by 16 records `{index, name, record}` at `0x2811619c` [stock]. Archive entry *i*
of the firmware file is written to partition *i*, header sector first, data from the next sector
(`helix-floor/floor/partition_guard.py`) [code]. The table is not in sector order: partitions 8 and 9 sit below
6 and 7 [stock]. The name word of each index record did not decode to a string, so the partitions have no
readable names [stock].

| Part | Data sector | Size | Holds | Our builds |
|---|---|---|---|---|
| 0 | `0x1` | `0x4001` sectors (8,389,120 B) | main program (copy A) [code] | changed by `stage_main`, `stage_look` |
| 1 | `0x4004` | `0x4001` (8,389,120 B) | main program copy B, byte-identical in stock [stock] | kept stock (asserted) |
| 2 | `0x8007` | `0x400` (524,288 B) | SHARC boot stream; both DSPs boot from it [code] | changed; the tight one |
| 4 | `0x890d` | `0x800` (1,048,576 B) | model database [code] | changed by `stage_model` |
| 5 | `0x9110` | `0x7bf8` (16,248,832 B) | DSP graph library (Blob 0, heaps) [code] | changed |
| 8 | `0x130e9` | `0x80` (65,536 B) | image index, 723 records of 48 B [code] | only with `NAM_ART` |
| 9 | `0x1327c` | `0x6000` (12,582,912 B) | image pixels, 1,093 items, RGB555 [code] | `NAM_ART`, `NAM_SPLASH` |
| 6, 7 | `0x1cfbd`, `0x1cffe` | 16 KB, 32 KB | I/O model database and I/O graph library [code] | no |
| 12 | `0x12086d` | `0xa0` (81,920 B) | stock factory presets (one source only) [code] | no |
| 15 | `0x2a3c07` | `0x113a00` (578,027,520 B) | stock cabs (`cabpkg`), the largest [code] | no |

<!-- TABLE: regions-emmc -->
| Region | Range | Size | Owner | When | What | Sure |
|---|---|---|---|---|---|---|
| `emmc-card` | `0x0..0x760000` | 7,733,248 sectors | stock |  | The Floor's whole eMMC: 0x760000 sectors of 512 B (3.69 GiB), the card struct's sector count; every eMMC region below sits in it. | Floor |
| · `emmc-part-0` | `0x0..0x4002` | 16,386 sectors | stock |  | Partition 0: main ARM program, copy A (l6ia Entry 0). Range = header sector 0x0 + data from 0x1, 0x4001 sectors as the stock table has it ({header sector, data sector, … | stock |
| · `emmc-part-1` | `0x4003..0x8005` | 16,386 sectors | stock |  | Partition 1: main ARM program, copy B (Entry 1; our builds keep it stock). Range = header sector 0x4003 + data from 0x4004, 0x4001 sectors as the stock table has it … | stock |
| · `emmc-part-2` | `0x8006..0x8407` | 1,025 sectors | stock |  | Partition 2: SHARC LDR boot stream (Entry 2); both DSPs boot from it. Range = header sector 0x8006 + data from 0x8007, 0x400 sectors as the stock table has it ({header … | stock |
| · `emmc-part-3` | `0x8809..0x888a` | 129 sectors | stock |  | Partition 3: Entry 3 (contents not identified in the sources). Range = header sector 0x8809 + data from 0x880a, 0x80 sectors as the stock table has it ({header sector, … | stock |
| · `emmc-part-4` | `0x890c..0x910d` | 2,049 sectors | stock |  | Partition 4: Entry 4, read by the start-up's DSP path. Range = header sector 0x890c + data from 0x890d, 0x800 sectors as the stock table has it ({header sector, data … | stock |
| · `emmc-part-5` | `0x910f..0x10d08` | 31,737 sectors | stock |  | Partition 5: Entry 5, the DSP graph and blobs. Range = header sector 0x910f + data from 0x9110, 0x7bf8 sectors as the stock table has it ({header sector, data sector, … | stock |
| · `emmc-part-8` | `0x130e8..0x13169` | 129 sectors | stock |  | Partition 8: Entry 8, the image index (723 records of 48 B). Range = header sector 0x130e8 + data from 0x130e9, 0x80 sectors as the stock table has it ({header sector, … | stock |
| · `emmc-part-9` | `0x1327b..0x1927c` | 24,577 sectors | stock |  | Partition 9: Entry 9, the image pixels (1093 RGB555 items). Range = header sector 0x1327b + data from 0x1327c, 0x6000 sectors as the stock table has it ({header sector, … | stock |
| · `emmc-part-6` | `0x1cfbc..0x1cfdd` | 33 sectors | stock |  | Partition 6: Entry 6, one of the 'I/O pair'. Range = header sector 0x1cfbc + data from 0x1cfbd, 0x20 sectors as the stock table has it ({header sector, data sector, … | stock |
| · `emmc-part-7` | `0x1cffd..0x1d03e` | 65 sectors | stock |  | Partition 7: Entry 7, one of the 'I/O pair'. Range = header sector 0x1cffd + data from 0x1cffe, 0x40 sectors as the stock table has it ({header sector, data sector, … | stock |
| · `emmc-gap-after-part7` | `0x1d03e..0x11f5c8` | 1,058,186 sectors | stock |  | Sectors after partition 7 and before partition 10's header (516.69 MiB) that no partition record covers; Line 6's system data and (by inference) the user IR store sit … | stock |
| · · `emmc-system-data-1d27e` | `0x1d27e..0x1d27f` | 1 sectors | stock |  | System data the boot opens at sector 0x1d27e (sysEcom.c, from 0x2811592a). Only the first sector is known; its length is not found, so this range is one sector. | code |
| · · `emmc-user-ir-store-suspected` | `0x1d27f..0x1eb21` | 6,306 sectors | stock |  | Suspected start of the user IR store (IRs and NAM captures, 128 slots): FOCUS11's overflow, which ended near 0x1eb21 (FINDINGS: about 0x1eb0f), lost slots 1-119 and kept … | guess |
| · `emmc-part-10` | `0x11f5c8..0x1207cb` | 4,611 sectors | stock |  | Partition 10: Entry 10 (contents not identified). Range = header sector 0x11f5c8 + data from 0x11f5c9, 0x1202 sectors as the stock table has it ({header sector, data … | stock |
| · `emmc-part-13` | `0x1207cb..0x12086c` | 161 sectors | stock |  | Partition 13: Entry 13 (contents not identified). Range = header sector 0x1207cb + data from 0x1207cc, 0xa0 sectors as the stock table has it ({header sector, data … | stock |
| · `emmc-part-12` | `0x12086c..0x12090d` | 161 sectors | stock |  | Partition 12: Entry 12 (contents not identified). Range = header sector 0x12086c + data from 0x12086d, 0xa0 sectors as the stock table has it ({header sector, data … | stock |
| · `emmc-part-11` | `0x12090d..0x1a0d0d` | 525,312 sectors | stock |  | Partition 11: Entry 11 (contents not identified). Range starts at the data sector 0x12090d: the table's header sector 0x12090c is also the last sector of partition 12's … | stock |
| · `emmc-part-14` | `0x1a134d..0x22174e` | 525,313 sectors | stock |  | Partition 14: Entry 14 (contents not identified). Range = header sector 0x1a134d + data from 0x1a134e, 0x80400 sectors as the stock table has it ({header sector, data … | stock |
| · `emmc-part-15` | `0x2a3c06..0x3b7607` | 1,128,961 sectors | stock |  | Partition 15: Entry 15 (contents not identified; the last partition). Range = header sector 0x2a3c06 + data from 0x2a3c07, 0x113a00 sectors as the stock table has it … | stock |
| · `emmc-gap-before-store` | `0x3b7607..0x400000` | 297,465 sectors | picture-store |  | Unused sectors from the last partition's end to our store; our tools never write below 0x400000 (floor_emmc.WRITE_LO). | Floor |
| · `emmc-store` | `0x400000..0x760000` | 3,538,944 sectors | picture-store | auto/floor_emmc_art.py, auto/floor_look.py, … | Our area past every partition, from floor_emmc.WRITE_LO to the card's end: picture store, icon store, manifest, scene table, backgrounds. | code |
| · · `emmc-picture-header` | `0x400000..0x40000c` | 12 sectors | picture-store | NAM_EMMC_ART=1 firmware reads it | Picture store header "HXPC" (12 sectors): S, N, first picture sector, set A map, NAM table at 1784/1792, background section at 2048, set B map 3072 / slots 5072. | Floor |
| · · `emmc-pictures` | `0x40000c..0x440000` | 262,132 sectors | picture-store |  | Focus View pictures, S x S RGB555 (bit 15 see-through), each on whole sectors (225 sectors at 240 px, 256 at 256 px); room for 262,132 sectors. | Floor |
| · · `emmc-icon-header` | `0x440000..0x44000a` | 10 sectors | picture-store |  | Icon store header "HXPI" (10 sectors): S, N, first picture sector, count, sectors a picture, Off-frame bitmap at 16, map at 144, NAM block id at 1912, slot table at … | Floor |
| · · `emmc-icons` | `0x44000a..0x442800` | 10,230 sectors | picture-store |  | Chain (block) icons, S x S RGB555 (S 1..44, 6 sectors at 36 px); at most 10,230 sectors, the firmware's MAXSEC (its RAM copy ends at 0x29f00000). | Floor |
| · · `emmc-unused-after-icons` | `0x442800..0x45fff0` | 120,816 sectors | picture-store |  | Unused: past the icon store's furthest firmware read, below the manifest. tests/test_floor_manifest.py test_place_is_free asserts the order. | emulator |
| · · `emmc-manifest` | `0x45fff0..0x45fff8` | 8 sectors | picture-store |  | Art packs manifest "HXMF": u16 format, u16 JSON length (<= 4,084), UTF-8 JSON, CRC-32; 8 sectors. | Floor |
| · · `emmc-unused-after-manifest` | `0x45fff8..0x45fffe` | 6 sectors | picture-store |  | Unused 6 sectors between the manifest and the scene table. | code |
| · · `emmc-scene-table` | `0x45fffe..0x460000` | 2 sectors | picture-store |  | Per-preset scene table "HXSB": u16 N (<= 1016), u8 scene[setlist x 128 + preset]; 2 sectors. | emulator |
| · · `emmc-backgrounds` | `0x460000..0x496ee8` | 225,000 sectors | picture-store |  | Focus View backgrounds: 288 rows of 800 RGB555 pixels = 900 sectors each, up to 250 (the firmware's count limit), so at most 0x496ee8 with 900-sector scenes (a header … | Floor |
| · · `emmc-unused-after-backgrounds` | `0x496ee8..0x760000` | 2,920,728 sectors | picture-store |  | Unused to the card's end (past the largest background set the firmware accepts at 900 sectors a scene). | code |
<!-- END TABLE -->

Partitions 3, 10, 11, 13 and 14 are not identified (one reader names Entry 3 "a program for another MCU",
another found no source; Entry 12's "factory presets" label comes from `floor/auto/hx/hx_ctl.py` only). The last
partition ends at sector `0x3b7607` (about 1.9 GB) [stock]. The card's sector count, read live from the card
structure at `0x10080000` (`+0x248` block shift 9, `+0x250` count), is `0x760000` = 3,959,422,976 B [Floor]
(2026-11-14, one unit only).

Gaps no partition covers include `0x1927c..0x1cfbc` (7.66 MiB), `0x1d03e..0x11f5c8` (516.69 MiB) and everything past
`0x3b7607` [stock]. The second gap holds the system data the main program opens at sector `0x1d27e` [code] and,
by inference from the data loss below, the start of the user IR store (IRs and NAM captures, 128 slots)
[guess]. Where presets and global settings live is not known. `FINDINGS.md` lists only three gaps and leaves out
the 516.69 MiB one where this data sits. A stock oddity: partition 12's last sector, `0x12090c`, is partition 11's
header sector; stock Entry 12 is far too small to reach it [stock].

Two statements about boot-time checks disagree: `FINDINGS.md` says `0x281135f0` compares each partition header's
length against the table at boot and fails the boot when it is over [code], and also that a NAM Entry 2 once ran
13 sectors past its partition without harm. Both cannot hold for Entry 2; this is open.

### The 2026-11-15 data loss and the partition guard

The FOCUS11 build (installed 2026-11-14) put 412 pictures of 128 px into Entry 9, making it 24,201,580 B against a
partition of 12,582,912 B. The Line 6 Updater wrote the whole entry without checking the partition size, so
11,618,668 B ran past partition 9's end at `0x1927c`, up to about sector `0x1eb21` by arithmetic (`FINDINGS.md`:
"about `0x1eb0f`") [Floor]. That overwrote the 7.66 MiB gap, partitions 6 and 7 (rewritten by later installs),
the system data at `0x1d27e` and the start of the user IR store. The unit's owner lost his IRs and NAM captures in
slots 1-119; slots 120 and up survived [Floor] (found 2026-11-15). `FINDINGS.md` records the author's unit, which
the notes take to be savedadodo's [guess]. The unit enumerated on USB but answered no command,
also after three power cycles, while the Updater reported success [Floor]. Our picture store (at `0x400000` and
up) was not the cause and was not touched [Floor].

The docstring of `partition_guard.py` says the install wrote "~3.2 MB" past the partition; `FINDINGS.md` says
~11.6 MB. The arithmetic supports 11.6 MB; about 3.4 MB of it lies past partition 7's end, which may be what the
docstring meant.

The guard (`helix-floor/floor/partition_guard.py`) now reads the table from the build's own Entry 0 and refuses any
entry whose payload is larger than its partition, every entry, no exceptions [code]. It runs inside
`floor_hxf.pack`, so no route to an `.hxf` skips it; it prints its table into every build log and exits with
"no .hxf written" on failure [code]. The one bypass is `pack(..., guard=False)`, used only by the container
self-test [code]. It passes on stock [stock], and FOCUS17/18/19/24 were installed with it passing
[Floor]. An older `FINDINGS.md` entry that lets Entry 2 run to the next header is superseded by this.

### Our store past the partitions

Everything we write sits at sector `0x400000` or above; `0x3b7607..0x3fffff` (about 37 MB) is a buffer zone. Before the
first write, about 80 sampled points past the partitions read as zeros [Floor] (2026-11-14). The record formats,
field by field, are in `helix-floor/docs/PICTURE_STORE.md`, which covers the picture header (including the background
section and the set A / set B maps), the picture and icon pixel format, the icon header, the scene table and the
manifest, with test vectors in `test_picture_store_doc.py` [emulator].

| Sectors | Size / limit | What | Written by | Read by the firmware |
|---|---|---|---|---|
| `0x400000..0x40000b` | 12 sectors | picture header `HXPC` + background section | `floor_emmc_art.py`, `floor_look.py`, `pedal_picture.py` | `fe_img`, once, at the first Focus View paint |
| `0x40000c..0x43ffff` | 262,132 sectors: 1,165 pictures of 240 px | Focus View pictures | same | `fe_img`, one picture per selection change |
| `0x440000..0x440009` | 10 sectors | icon header `HXPI` | same | `fh_icons`, once, at the first home-view paint |
| `0x44000a..0x4427ff` | at most 10,230 sectors: 1,705 icons of 36 px | block icons | same | same, with the header, in reads of up to 1,024 sectors |
| `0x442800..0x45ffef` | about 121,840 sectors | unused | - | - |
| `0x45fff0..0x45fff7` | 8 sectors | Art packs manifest `HXMF` | `floor_look.py`; cleared by the others | `unbound_info` (command `0x4f`), on request |
| `0x45fffe..0x45ffff` | 2 sectors | per-preset scene table `HXSB` | `floor_emmc_art.py stored`, `floor_look.py` | `fe_stored`, once |
| `0x460000..` | up to 250 x 900 sectors, ends by `0x496ee8` | backgrounds, 288 rows of 800 px | `floor_emmc_art.py`, `floor_look.py` | `fe_bg`, one per slot change |

All rows [code], exercised by `test_focus_emmc.py`, `test_block_icons.py`, `test_stored_scenes.py` and
`tests/test_floor_manifest.py` [emulator]; the store has been in use on a Floor since 2026-11-15 [Floor].
Pixels are raw RGB555 with bit 15 meaning see-through; nothing is compressed [code].

The firmware keeps RAM copies in SDRAM: picture header at `0x29900000` (the background section at `0x29900800`),
scene table at `0x29902000`, manifest at `0x29904000`, one picture at `0x29910000`, one background at `0x29940000`, and
the whole icon store at `0x29a00000..0x29f00000` [code]. The picture header and scene table are read once per
boot; `floor_look.py look` and `bg-mode` change the RAM copies directly so a change shows without a restart [code].

Ranges are kept apart by host-side asserts only: the writers refuse pictures that would reach `0x440000`, icons past
10,230 sectors, backgrounds past `0x760000` or below the icon area's end, writes below `0x400000`
(`floor_emmc.WRITE_LO`), and sectors that are neither blank nor already carry the expected magic; the header is written
last and read back; `test_place_is_free` checks the manifest and scene table do not overlap [code]. The firmware
checks each magic, the icon side (1..44) and size, picture side (up to 256), the background geometry and counts
[code]. It does not range-check the header's own first-sector fields or a picture index against the area, so a
corrupt header can make it read any sector of the card into its buffers (reads only, sizes capped) [code]. The
card size `0x760000` is a constant in the tools, not read from the unit; the firmware's own read is bounds-checked
against the real card [code].

### The access path

The stock routines are a sector read at `0x1000504c(buffer, sector, count)` and a sector write at
`0x10005194(buffer, sector, count)`, both in local SRAM, returning 0 or a negative value; they check bounds against
the card's sector count and take the card's lock, and every stream (both SHARC boot streams too) goes through them
[code], used live since 2026-11-14 [Floor].

The PC reaches them through the poke command: `floor_emmc.py` uploads a 24-byte stub to `0x29f02000`, moves data into
a transfer buffer with the bulk write, reads both back through a peek window and compares them before calling the
stub [code]. The buffer is `0x29f20000`, 512 sectors (256 KB), ending at `0x29f60000` where Look A starts; asserts
and `tests/test_floor_emmc_buffer.py` hold it there [emulator]. The previous buffer, `0x29f40000` for 1,280
sectors, lay over Look A's running code and froze the owner's Floor on 2026-12-02; nothing was written to the eMMC
[Floor]. `floor_emmc.py` and the project notes say Look A reaches "to `0x29fa0000`", but `look_panel.c` keeps
state at `0x29fa0000` itself, so the stated range is at least one page short (harmless for the buffer).

Speeds seen: November tools about 96-98 KB/s (a 54 MB store in 552 s) [Floor]; December tools about 36 KB/s,
a full send of 429 pictures of 240 px, 25 backgrounds and icons in 2,017 s [Floor] (from a project note, not a
repo source). The slowdown is probably the per-piece read-back checks [guess]. A firmware-side "write sectors"
command is only mentioned in `FLOOR-RELEASE-DRAFT.md`; no plan or code is in the repo.

### What survives what

| Event | Store | Evidence |
|---|---|---|
| Restart, power cycle | stays; headers re-read once per boot | [Floor] |
| Firmware install with the Updater | stayed: FOCUS16 drew stored pictures from a cold boot; FOCUS17/18/19/24 drew stored icons | [Floor] 2026-11-15/16 |
| Post-install settings reset | Preferences reset; the store still drew | [Floor] |
| User factory reset | never run with a store present in any source | unknown |

A project note says survival across a reflash is "not yet seen"; the `FINDINGS.md` entries above contradict
it and are the stronger source. Only the partition guard keeps an install inside the partitions, since the Updater
does not check sizes.

### What Look A changes for the store

Look A (savedadodo's work) changes how the store is drawn, not where it lives. Sends cap pictures at 240 px
(`LOOK_A_SIZE`) [code], run on a Floor 2026-12-02 [Floor] (project note). Pictures centre on row 177 instead of
196 (`PICTURE_NEW` patched at `0x1008c0bc`) [code]. Backgrounds stay 288 rows on the card; Look A patches the RAM copy
at `0x29900800` to 248 rows when it reads `HXBG` with y0 52 and 288 rows (`m4/look_boot.c`) [code]. Icons show only
up to 38 px, though the firmware and the tools accept up to 44 [code]. Look A reads the icon header's NAM preset id
but not its slot tables [code].

Mismatches the notes found:

- `pedal_picture.py` composites at the stock centre row 196 and never switches to Look A geometry, so a non-cut-out
  pedal picture on a Look A store would sit 19 rows off its background [code]; not reported elsewhere.
- `PICTURE_STORE.md` gives N (preset ids) up to 1,000; with a NAM table the map must end by byte 1,784, so N is at most
  880 (884 for icons); only `fe_bg` checks 1,000 [code]. Stock N is 833, so nothing breaks today.
- `PICTURES.md` describes 256 px pictures "each on its scene" and 800 x 480 backgrounds; a Look A send writes 240 px
  cut-out pictures and 288-row backgrounds [code].
- Stale comments: `bg_store.py` and `focus_emmc.s` still say the header is 8 sectors (it is 12); `FINDINGS.md` gives
  the icon header as 8 sectors (it is 10); `focus_emmc.s` says icon pixels start at `TBL + 0x1000` (the code uses
  `TBL + 0x1400`).

### Before changing this

- Never write below sector `0x400000`: the gaps between Line 6's partitions hold user IRs and system data whose exact
  extent nobody has mapped.
- Never pass `guard=False` to `floor_hxf.pack` outside the self-test: the Updater will write an oversized entry over
  whatever follows it.
- Keep live-tool RAM buffers below `0x29f60000` when Look A may be running; the old buffer froze a Floor.
- The firmware trusts the store headers' first-sector fields, so a header must be written last and read back.
- Do not assume another Floor's card has `0x760000` sectors: only one unit was read, and the tools hard-code it.
- Check picture geometry against Look A (240 px, row 177, 38 px icons) as well as the stock layout before changing a
  writer.

## The build: stages, flags and mixes

We never hand out a firmware file. Every HX Unbound image is made on the user's own PC (`build_floor2.py`) or in
their browser (`floor-web/`) from Line 6's own Helix Floor 3.80.0 file, which the build checks byte for byte before it
starts. The build is a chain of *stages*: small Python programs that each take the firmware's archive, change one part
of it (the main program, the DSP boot stream, the model list, the pictures) and check their own work. A *flag* is an
environment variable such as `NAM_PEDAL=1` that turns a feature on or sets a value; the browser builder exposes a few
of them as letters (S, P, M, N, L). The result is a new `.hxf` that the Line 6 Updater installs like a stock update.
This section lists the stages, the flags, which mixes have actually run on a Floor, and the traps.

### The archive

The `.hxf` is a `FORM`/`L6FF` container with a `HEAD` chunk (payload size and MD5), one `dinf` and a zlib-compressed
`data` chunk holding an L6IA archive of 16 entries [stock]. The stock file's MD5 is
`805caa03e8a30fd6ff7892f32ed5a9f4` and its payload 90,449,552 B [stock]. Each entry has a 0x24-byte header and a
0x200-byte sub-header with a CRC-32 and the payload length; `tools/l6ia.py` recomputes the CRCs, the Fletcher sums
and, for Entries 0 and 1, the image CRC inside the payload [code]. Our packer, `helix-floor/floor/floor_hxf.py`,
uses the stock file as donor, rewrites the size, MD5 and `dinf` length, and runs the partition guard [code].
Entry *i* goes to eMMC partition *i* (see the eMMC section).

| # | What | Processor | Stock size | Changed by |
|---|---|---|---|---|
| 0 | main program (LPC43xx image) | ARM Cortex-M4 (+ an M0 image) | 1,514,688 B | `stage_main`, `stage_look` |
| 1 | byte-identical copy of Entry 0 | M4 | 1,514,688 B | nothing (asserted stock) |
| 2 | SHARC boot stream | both DSPs | 507,328 B | `stage_slots2`, `stage_model`, `stage_kernel`, `stage_dsp_opt` |
| 4 | model database, 863 models | data for the M4 | 836,596 B | `stage_model` |
| 5 | DSP graph library, 863 blobs | data for the DSPs | 12,735,540 B | `stage_slots2`, `stage_model`, `stage_kernel` |
| 8 | image index | data | 60,104 B | `stage_art` only |
| 9 | image pixels (splash is image 372) | data | 10,685,756 B | `stage_art`, `stage_splash` |

All rows [stock] for sizes, [code] for the stage mapping. Entries 3, 6, 7 and 10-15 are never changed.

<!-- TABLE: archive-entries -->
| Entry | What | Processor | Stock size | Changed by |
|---|---|---|---|---|
| 0 | Main program, LPC43xx image (magic 0x230b0c5e), 4 load segments | ARM Cortex-M4 (+ M0 image in seg 3) | 0x171cc0 | stage_main (cave, tail, every hook; header size, image CRC, segment headers); optional stage_look (Look A) |
| 1 | Byte-identical copy of Entry 0 | ARM Cortex-M4 | 0x171cc0 | nothing: stage_main asserts it stays stock (stage_main.py:589, 599-602) |
| 2 | SHARC ADSP-21469 LDR boot stream, booted by both SHARCs from sector 0x8007 | SHARC x2 | 0x7bdc0 | stage_slots / stage_slots2 (heaps a/b), stage_model (Blob 0 size, Heap 6), stage_kernel (kernel + primitive record); stage_dsp_opt in build_floor2/web (not read). |
| 3 | Small program for another MCU (mcu/ui/src/app/app.c) | other MCU | 0x7444 | nothing |
| 4 | Model DB (magic 0x4023245e, 863 models, 4,244 strings) | data (M4) | 0xcc3f4 | stage_model (model records 863..866) |
| 5 | DSP graph library, 863 blobs, Blob 0 = 0x7a612 words | data (SHARC) | 0xc25434 | stage_slots / slots2 (slot member sizes), stage_model (new blobs, composite, Blob 0 grows), stage_kernel (tables appended to Blob 0) |
| 6 | I/O model DB (sqAudio0/1, LinkPort) |  | 0x36ac | nothing |
| 7 | I/O graph library |  | 0x5cd8 | nothing |
| 8 | Image store index |  | 0xeac8 | stage_art only (not core) |
| 9 | Image store pixels (splash image 372 in it) |  | 0xa30d3c | stage_art / stage_splash only (not core); FOCUS11 (2026-11-14) overran it (FLOOR, partition_guard.py:5-7) |
| 10 | not found |  | 0x84 | nothing |
| 11 | not found |  | 0x25a518 | nothing |
| 12 | Stock factory presets (helix-floor/floor/auto/hx/hx_ctl.py:199) |  | 0x6d54 | nothing |
| 13 | not found |  | 0x5b4 | nothing |
| 14 | not found |  | 0x57da60 | nothing |
| 15 | cabpkg, stock cabs |  | 0x33c0200 | nothing |
<!-- END TABLE -->

Entry 2 is the tight one: a two-NAM image leaves about 5 KB of its 524,288-byte partition (5,316 B on a plain build,
4,804 B on a pedal-only log, 5,820 B in `FINDINGS.md`) [code]. Entries 0, 4 and 5 grow well inside their
partitions [code].

### The stages

| # | PC (`build_floor2.py`) | Browser (`floor-worker.js`) | Entries | Self-checks |
|---|---|---|---|---|
| 0 | stock MD5 gate; flag gates | stock MD5 gate | - | MD5; `PEDAL` needs `PAIR`+`NOSENT`, `LAYERS` needs `PEDAL` |
| 1 | `hxf.py unpack` | same (after loading Pyodide) | - | - |
| 2 | `stage_slots2.py` (test2c layout) | same | 2, 5 | heap ends match the kernel's regions |
| 3 | `stage_model.py` | same | 2, 4, 5 | Blob 0 relocation, new models parse back, no stock model changed |
| 4 | `stage_kernel.py` | same, without KernelCheck | 2, 5 | KernelCheck (bit-exact SHARC simulator), sections in freed regions, Entry 2 <= `0x400` sectors |
| 5 | `stage_main.py` | same | 0 | reads everything back; stock bytes at each hooked site |
| 6 | `l6ia_verify.py` | same (not a counted step) | - | every checksum, "ALL OK" |
| 7 | partition sizes for Entries 0-5; `test_arm_guards.py`, `test_ir_title.py` | not run | - | asserts, test exit codes |
| 8 | `stage_art.py` if `NAM_ART` | not available | 8, 9 | 1,093 items in map mode |
| 9 | `stage_dsp_opt.py` if `NAM_DSP_OPT=1` | always, all groups | 2 | stock bytes hashed per group; length unchanged |
| 10 | `stage_splash.py` if `NAM_SPLASH` | if S, fixed picture | 9 | stock pixel MD5; read back |
| 11 | - (Look A is a separate run of `stage_look.py`) | `stage_look.py` if L | 0 | other entries unchanged; refuses if segment 1 is already past `0x1008cd00` |
| 12 | `CHANGES_NAM2.txt` report; `floor_hxf.py pack`; `<out>.hxf.live.json` | pack; live.json | - | partition guard |
| 13 | - | compare the MD5 with the reference list | - | download hidden if it differs |

All rows [code]; the stage scripts run offline in the repo's tests [emulator]. No stage records its run time;
KernelCheck takes about 4-5 minutes, the browser's first load about a minute.

<!-- TABLE: stages -->
| Order | Script | Entries changed | What | Self-checks | In the builder |
|---|---|---|---|---|---|
| 0 | build_floor2.py MD5 gate |  | Refuses any input but stock 3.80.0 (MD5 805caa03e8a30fd6ff7892f32ed5a9f4) | assert (build_floor.py:23) | yes |
| 1 | build_floor2.py flag gates |  | NAM_PEDAL needs PAIR+NOSENT; NAM_LAYERS needs PEDAL (build_floor2.py:30-34) | sys.exit | no |
| 2 | tools/hxf.py unpack |  | Unpack .hxf to L6IA |  | yes |
| 3 | helix-floor/floor/stage_slots2.py | 2, 5 | Normal slot sizes for each path graph's last big slot; heaps a/b shrink | heap ends match nam_floor2 regions (stage_slots2.py:32-33) | yes |
| 4 | helix-floor/floor/stage_model.py | 2, 4, 5 | Add NAM model(s) to model DB and graph library; grow Blob 0, move Heap 6 | Blob 0 relocation check, models parse back, no stock model changed (stage_model.py:280-290) | yes |
| 5 | helix-floor/floor/stage_kernel.py | 2, 5 | Assemble the NAM kernel into the SHARC boot stream and its tables; repoint primitive 0x128 | KernelCheck simulator (skipped with NAM_DIAG, so never in the builder); section placement; Entry 2 <= 0x400 sectors (stage_kernel.py:110-160) | yes |
| 6 | helix-floor/floor/stage_main.py | 0 | Seg0 cave: guards, Tables 1/2, browser lists, optional modules (mirror, meter, clk stop, info, IR filter, Focus View, names, TABLES_SDRAM); writes live.json | verify() read-back (stage_main.py:495-555); stock bytes at hooked sites; Entry 1 stock (:602) | yes |
| 7 | tools/l6ia_verify.py |  | All checksums | must print ALL OK | yes |
| 8 | build_floor.py slots() |  | Entries 0-5 against PART_SECTORS | assert (build_floor.py:39-50) | no |
| 9 | test_arm_guards.py, test_ir_title.py |  | Guard rule and IR-title tests | exit code | no |
| 10 | helix-floor/floor/stage_art.py (NAM_ART) | 8, 9 | Add pictures to the image store (map mode: Entry 9 only) | 1093 items in map mode (stage_art.py:100) | no |
| 11 | helix-floor/floor/stage_dsp_opt.py (NAM_DSP_OPT=1; builder always) | 2 | nocaseguy's 24 DSP rewrite groups | stock bytes hashed per group; Entry 2 length unchanged | yes |
| 12 | helix-floor/floor/stage_splash.py (NAM_SPLASH; builder S) | 9 | Overwrite boot image 372 | stock pixel MD5, read-back (stage_splash.py:92-109) | yes |
| 13 | helix-floor/floor/stage_look.py (separate PC step; builder L) | 0 | Look A: grows seg1 header module, SDRAM parts in seg2, hooks in seg3; needs M | other entries unchanged (stage_look.py:221-222); seg1 end <= 0x1008cd00 (:157-159); live.json hxf_md5 (:240-243) | yes |
| 14 | build_floor2.py bf.report |  | CHANGES_NAM2.txt |  | no |
| 15 | helix-floor/floor/floor_hxf.py pack |  | Pack the one-dinf .hxf with the stock file as donor | partition guard (floor_hxf.py:34-39) | yes |
| 16 | build_floor2.py live.json |  | <out>.hxf.live.json (builder hands it out as the developer file) |  | yes |
<!-- END TABLE -->

The differences matter. The builder sets `NAM_DIAG=1` in its base, so no builder image has been checked by the SHARC
simulator at build time; the PC build runs KernelCheck unless `NAM_DIAG` or `--no-check` is given [code]. The
builder always runs the DSP rewrites; the PC build only with `NAM_DSP_OPT=1` [code]. The builder has no option for
the IR slot filter, `NAM_TABLES_SDRAM`, `NAM_ART`, custom costs, a custom splash or names file, or the test images
[code]. Its Look A stage uses prebuilt parts that exist for two layouts only: `dm_cfg` `0x1001fb34` (P and M) and
`0x1001fedc` (M without P); any other layout needs `--prebuild` or `LOOK_COMPILE=1`, with zig and the Roboto font
[code]. To reproduce a builder mix on a PC: the builder's base flags, plus `NAM_DSP_OPT=1`, the S and N paths, and a
separate `stage_look.py` run for L.

### The flags

The full list, with where each is read, is the generated table below; the room each one costs in memory is in the
Memory section's table of measured sizes. Groups:

- **Everyday**: in the builder's base or one of its letters.
- **Experimental**: PC only; some ran on a Floor, several were rejected there.
- **Test images**: command-line options of `build_floor2.py` (`--diag`, `--meter`, `--probe`, `--profile`,
  `--profile2`, `--cal`, `--ch1`, `--e555`); each sets `NAM_DIAG=1` and renames the output.
- **Diagnostics**: `NAM_DIAG` (skips KernelCheck only), `NAM_GR_TEST`, `NAM_CAL_*`, `CH1_METER_SLOTS`.
- **Tool variables** that do not change the image's purpose: `LOOK_FONT`, `LOOK_COMPILE`, `HX_LIVE_JSON`,
  `HX_EDIT_RES`, `HX_FLOOR_HXF`, `PYTHONUTF8`. `HX_ART_DIR` changes Entry 9 and so the MD5.

<!-- TABLE: flags -->
| Flag | Group | Default | What | Needs | Read at | Offline | On a Floor |
|---|---|---|---|---|---|---|---|
| `NAM_KERNEL` | everyday | nam_floor (stages); build_floor2.py sets nam_floor5 or a test kernel | Kernel module assembled into Entry 2 |  | helix-floor/floor/stage_kernel.py:26 | test_nam_pedal.py, test_nam_layers.py | nam_floor5 in every build since 2026-11-03 (FINDINGS.md:580) |
| `NAM_MAX_BLOCKS` | everyday | 13 (arm_guards); build_floor2.py sets 16 | ARM guard block cap |  | helix-floor/floor/arm_guards.py:39 | test_arm_guards.py | 16 in every 2-NAM build |
| `NAM_PAIR` | everyday | off (builder on) | Pair rings: one 48-word TCB per far tap window | NAM_NOSENT | helix-floor/floor/nam_floor5.py:900 | test_nam_pedal.py, test_nam_layers.py (sim) | PROFILE PAIR 2026-11-11 (FINDINGS.md:820); d73199886666 installed 2026-11-12 (FINDINGS.md:875); every builder flash since 2026-11-27 |
| `NAM_NOSENT` | everyday | off (builder on) | No sentinel TCBs on DMA channel 0 |  | helix-floor/floor/nam_floor5.py:841 | KernelCheck bit-exact (FINDINGS.md:807) | with NAM_PAIR, as above |
| `NAM_LB_B0` | everyday | unset (builder 2) | Kernel buffer placement (1: LB to Block 0; 2: stallmap search placement) |  | helix-floor/floor/nam_floor5.py:651 | KernelCheck PASS (FINDINGS.md:757,762) | 2: PRODUCTION v2 on the Floor 2026-11-09, 4c4dac9a (FINDINGS.md:765) |
| `NAM_DSP_COST` | everyday | 3600 (builder 3250) | NAM A2 Lite Table 1 DSP cost |  | helix-floor/floor/stage_main.py:58 | tests/test_floor_tables_sdram.py | 3250 installed 2026-11-12 (FINDINGS.md:875); 0x4f [380,3250] on the owner's Floor 2026-11-28 (project notes) |
| `NAM_COST_UNSAFE` | experimental | unset | Builds a NAM cost below what the block measures, with a warning (for overload experiments) | NAM_DSP_COST | helix-floor/floor/nam_cost.py (arrives with the issue #21 cost-guard pull request) | tests/test_nam_cost_guard.py (same pull request) |  |
| `NAM_PR1` | everyday | on unless '0' | DMA abort fix (PR #1); 0 rebuilds the old NOMASK_C3600 kernel |  | helix-floor/floor/nam_floor5.py:611 | tests/test_floor_web_build.py::test_dma_abort_fix_stays_on | PR1=0 807b4dbb dropped off USB after 75 min on savedadodo's Floor (project notes); PR1 on d7d321b2 2 h soak passed, installed on the owner's Floor 2026-11-27 (git … |
| `NAM_SCREEN_MIRROR` | everyday | off (builder on) | Editor command 0x52: screen mirror, peek/poke |  | helix-floor/floor/screen_mirror.py:26 | test_screen_mirror.py, test_screen_mirror_host.py | 2026-11-13 boots, screenshots right (git 2c7454e); later repairs offline only (REVIEW-2026-11-12.md:36) |
| `NAM_CLK_STOP` | everyday | off (builder on) | MIDI clock stop keeps Tap Tempo Pitch Transparent |  | helix-floor/floor/clk_stop.py:32 | test_clk_stop.py | FOCUS20_CLKSTOP installed 2026-11-15 (FINDINGS.md:989) |
| `NAM_DSP_OPT` | everyday | off on PC; builder always runs the stage | nocaseguy's DSP rewrites (24 groups) in Entry 2 |  | helix-floor/floor/build_floor2.py:82 | test_dsp_opt.py; tests/test_dsp_opt.py (jump_faults) | 24 groups held up on a Floor, 2 h soak (DSP_OPT.md:7; git b4b3c2a); the Non-Linear pair (nonlin_taps_a/_b) froze a Floor and was dropped 2026-12-08 |
| `NAM_UNBOUND_INFO` | everyday | on unless '0' | Editor identify command 0x4f (blocks, feat, ver, mf) |  | helix-floor/floor/unbound_info.py:42 | test_unbound_info.py; test_floor_emulator.py::test_info_module_fits_before_look_a | 0x4f answered on the owner's Floor 2026-11-28 (project notes); ver/mf form not run on a Floor (git 36fce8c) |
| `NAM_SPLASH` | everyday | unset | PNG overwrites boot image 372 (800x350) in Entry 9 |  | helix-floor/floor/build_floor2.py:89 | test_stage_splash.py | boot screen on the owner's Floor 2026-11-27 (git 09c84fe) |
| `NAM_PEDAL` | everyday | off (builder P) | NAM Pedal block, preset id 768 | NAM_PAIR, NAM_NOSENT | helix-floor/floor/nam_pedal.py:9 | test_nam_pedal.py | FOCUS28_NAMPEDAL 2026-11-17 on savedadodo's Floor (helix-floor/README.md:109) |
| `NAM_PEDAL_COST` | everyday | 750 | NAM Pedal Table 1 cost | NAM_PEDAL | helix-floor/floor/stage_main.py:64 |  | measured 2026-11-18 (stage_main.py:61-62) |
| `NAM_LAYERS` | everyday | off (builder P) | Layer skipping + NAM Lite 16 (516) / Lite 14 (572) | NAM_PEDAL | helix-floor/floor/stage_main.py:74 | test_nam_layers.py | 39bac283 2026-11-28, 594067fd 2026-11-29 on the owner's Floor (project notes) |
| `NAM_LITE16_COST` | everyday | 2800 | NAM Lite 16 cost | NAM_LAYERS | helix-floor/floor/stage_main.py:75 |  | measured with meter image 88762000; c4cdd52b flashed 2026-11-29 (project notes) |
| `NAM_LITE14_COST` | everyday | 2575 | NAM Lite 14 cost | NAM_LAYERS | helix-floor/floor/stage_main.py:76 |  | as NAM_LITE16_COST |
| `NAM_DSP_METER` | everyday | off (builder M) | Home view DSP meter and Preferences page 2 settings |  | helix-floor/floor/dsp_meter.py:28 | test_dsp_meter.py | 2026-11-13 settings kept over a restart, bars drawn (git 0dc1b83) |
| `NAM_FOCUS_VIEW` | everyday | off (builder M); implied by NAM_EMMC_ART | Home enters Focus View (hooks the UI event post) | NAM_DSP_METER | helix-floor/floor/dsp_meter.py:32 | tests/test_floor_emulator.py | only with NAM_EMMC_ART (FOCUS builds); alone: no record |
| `NAM_EMMC_ART` | everyday | off (builder M) | Focus View / block icons from the eMMC picture store | NAM_DSP_METER | helix-floor/floor/focus_emmc.py:17 | test_focus_emmc.py, test_block_icons.py | FOCUS16 2026-11-15 cold boot onward (FINDINGS.md:957) |
| `NAM_NAMES` | everyday | unset (builder N: helix-floor/names/real_names.csv) | Real-gear names in Table 2 and browser items |  | helix-floor/floor/stage_main.py:592 | test_draft_names.py; tests/test_floor_tables_sdram.py | PAIR_NAMES 2026-11-11 (FINDINGS.md:851); c4cdd52b on the owner's Floor 2026-11-29 |
| `NAM_IR_FILTER` | experimental | off | Knob 1 steps only through slots of the block's kind |  | helix-floor/floor/ir_filter.py:37 | test_ir_filter.py | RAM and installed first version on headnoodle's Floor (git 99a3439) |
| `NAM_TABLES_SDRAM` | experimental | off | NAM tables to 0x28001000 in seg2's unused Entry 2 copy |  | helix-floor/floor/stage_main.py:51 | tests/test_floor_tables_sdram.py | checked on the unit 2026-12-03, without Look A (git c204993; project notes) |
| `NAM_ART` | experimental | unset | Folder of PNGs (or 'map') added to the image store |  | helix-floor/floor/build_floor2.py:77 |  | FOCUS6-14 (FINDINGS.md:918-925), FOCUS17 map 44 px (FINDINGS.md:973), FOCUS26/27 (project notes) |
| `NAM_ART_SIZE` | experimental | 128 | Picture size for stage_art | NAM_ART | helix-floor/floor/build_floor2.py:79 |  | 44 in FOCUS26/27 (project notes) |
| `NAM_ART_SIZES` | experimental | unset | Comma list of sizes per picture (folder mode) | NAM_ART | helix-floor/floor/stage_art.py:154 |  |  |
| `NAM_ART_STORE` | experimental | unset | 'splash': pixels into unused LT/Rack splash images | NAM_ART | helix-floor/floor/stage_art.py:74 |  | FOCUS12/14/20/26/27 (FINDINGS.md:923-925,989) |
| `NAM_ART_NORECORDS` | experimental | unset | Entry 8 untouched; picture index = item index | NAM_ART | helix-floor/floor/stage_art.py:189 |  |  |
| `NAM_ART_INPLACE` | experimental | unset | Repoint stock image records from an index on | NAM_ART | helix-floor/floor/stage_art.py:188 |  |  |
| `NAM_GATHER` | experimental | off | Scatter/gather TCB per far layer's taps |  | helix-floor/floor/nam_floor5.py:699 | KernelCheck PASS (FINDINGS.md:689) | NAM2_GATHER zeroed audio; NAM2_GATHER2 26aa826a works 2026-11-07 (FINDINGS.md:693,697) |
| `NAM_GATHER_W` | experimental | 1 when NAM_GATHER | Scatter write-back | NAM_GATHER | helix-floor/floor/nam_floor5.py:762 | sim PASS (FINDINGS.md:692) | in NAM2_GATHER2 (FINDINGS.md:697) |
| `NAM_LB3` | experimental | off | Three layer buffers | NAM_PAIR | helix-floor/floor/nam_floor5.py:904 | sim, no gain (FINDINGS.md:817) |  |
| `NAM_LINK` | experimental | off | Chain far taps after a weights fetch | NAM_PAIR | helix-floor/floor/nam_floor5.py:909 | sim, worse (FINDINGS.md:819) |  |
| `NAM_MID_PUMP` | experimental | 0 | Pump between pair-loop chunks |  | helix-floor/floor/nam_floor5.py:638 | sim, worse (FINDINGS.md:686,816) |  |
| `NAM_KEEP_LATCH` | experimental | off | Never clear the P9I latch (freeze test) |  | helix-floor/floor/nam_floor5.py:520 |  | NAM2_KEEPLATCH froze 2026-11-06 (FINDINGS.md:658-668) |
| `NAM_P9_MODE` | experimental | nomask | 'share' rebuilds the old P9I-masking images |  | helix-floor/floor/nam_floor5.py:586 |  | share froze; nomask fixed the freeze 2026-11-06 (FINDINGS.md:678) |
| `NAM_COST_LABELS` | experimental | off | Model names end with (NN%) |  | helix-floor/floor/stage_main.py:322 |  | catalog titles broken, removed 2026-11-11 (FINDINGS.md:851) |
| `NAM_GR_METER` | experimental | off | Gain-reduction meter chain on the NAM block |  | helix-floor/floor/stage_model.py:79 |  | GRTEST: no meter visible (FINDINGS.md:862) |
| `NAM_555` | experimental | off (--e555) | Preset id 555 experiment in build/EXPERIMENT-555 |  | helix-floor/floor/stage_main.py:80 |  | hybrid failed 2026-11-07 (stage_main.py:83); amp/fx no record |
| `NAM_555_VARIANT` | experimental | hybrid (--variant=) | hybrid / amp / fx | NAM_555 | helix-floor/floor/stage_main.py:86 |  | hybrid failed (stage_main.py:83) |
| `NAM_MIRROR_SPY` | experimental | off | Log UI events through the mirror | NAM_SCREEN_MIRROR | helix-floor/floor/screen_mirror.py:27 |  | key codes found with the spy (FINDINGS.md:908); whether as installed image unknown |
| `NAM_DSP_OPT_ONLY` | experimental | unset | --only group list for stage_dsp_opt | NAM_DSP_OPT | helix-floor/floor/build_floor2.py:84 |  |  |
| `NAM_DSP_OPT_WITHOUT` | experimental | unset | --without group list for stage_dsp_opt | NAM_DSP_OPT | helix-floor/floor/build_floor2.py:84 |  |  |
| `NAM_MAX_STEADY` | diagnostic | unset (build_floor2 sets 60000) | KernelCheck steady-state limit (simulator) |  | helix-floor/floor/stage_kernel.py:108 | simulator |  |
| `NAM_DIAG` | diagnostic | unset (builder 1; test images 1) | Skip KernelCheck |  | helix-floor/floor/stage_kernel.py:110 |  | every builder flash is a NAM_DIAG build |
| `NAM_GR_TEST` | diagnostic | off | Ramp into DM(1) for the GR meter test | NAM_GR_METER | helix-floor/floor/nam_floor5.py:402 |  | GRTEST 9b4c1514 (FINDINGS.md:855) |
| `NAM_CAL_NLOOP` | diagnostic | 1000 | Calibration kernel loop count |  | helix-floor/floor/nam_floor5c.py:32 |  | calibration on the unit 2026-11-10 (FINDINGS.md:795) |
| `NAM_CAL_AUDIO` | diagnostic | off | Calibration kernel keeps audio |  | helix-floor/floor/nam_floor5c.py:33 |  |  |
| `CH1_METER_SLOTS` | diagnostic | 2 | exp_ch1_meter slots |  | helix-floor/floor/exp_ch1_meter.py:12 |  | NAM2_CH1_METER hangs the Floor 2026-11-06 (FINDINGS.md:681) |
| `--meter` | test-image | off | build_floor2 test image: nam_floor5m meter |  | helix-floor/floor/build_floor2.py:52 |  | meter images 2026-11-06/07 (FINDINGS.md:626,699); 88762000 on the owner's Floor 2026-11-29 |
| `--diag` | test-image | off | build_floor2 test image: nam_floor5d beep codes |  | helix-floor/floor/build_floor2.py:51 |  | diag v1-v4 2026-11-02/03 (FINDINGS.md:565-580) |
| `--probe` | test-image | off | build_floor2 test image: nam_floor5t tap-list probe |  | helix-floor/floor/build_floor2.py:53 |  |  |
| `--profile` | test-image | off | build_floor2 test image: nam_floor5p |  | helix-floor/floor/build_floor2.py:54 |  | PROFILE PAIR 2026-11-11 (FINDINGS.md:820) |
| `--profile2` | test-image | off | build_floor2 test image: nam_floor5q |  | helix-floor/floor/build_floor2.py:55 |  | PROFILE 2 2026-11-08 c1fb07a6 (FINDINGS.md:751) |
| `--cal` | test-image | off | build_floor2 test image: nam_floor5c |  | helix-floor/floor/build_floor2.py:56 |  | 2026-11-10 (FINDINGS.md:795) |
| `--ch1` | test-image | off | build_floor2: weights on EP DMA channel 1 (exp_ch1_nomask / exp_ch1_meter) |  | helix-floor/floor/build_floor2.py:57 |  | CH1_METER hangs the Floor 2026-11-06 (FINDINGS.md:681) |
| `--e555` | test-image | off | build_floor2: 555 experiment (sets NAM_555, --variant=) |  | helix-floor/floor/build_floor2.py:39 |  | hybrid failed 2026-11-07 (stage_main.py:83) |
| `LOOK_COMPILE` | tool | off | Compile Look A parts fresh (zig, LOOK_FONT) | LOOK_FONT | helix-floor/floor/stage_look.py:150 |  |  |
| `LOOK_FONT` | tool | %LOCALAPPDATA% Roboto-Bold.ttf (look_header) | Font for Look A prebuild |  | helix-floor/floor/stage_look.py:90 | test_floor_web_build.py::test_look_a_parts_not_stale |  |
| `HX_LIVE_JSON` | tool | <base>.live.json | The build's live.json for stage_look and the live tools |  | helix-floor/floor/stage_look.py:241 | test_look_boot.py |  |
| `HX_EDIT_RES` | tool | C:\Program Files (x86)\Line6\HX Edit\res | HX Edit pictures for NAM_ART=map |  | helix-floor/floor/art_map.py:18 |  |  |
| `HX_ART_DIR` | tool | unset | Replacement picture set for art_map |  | helix-floor/floor/art_map.py:28 |  |  |
| `HX_FLOOR_HXF` | tool | unset | Stock file for firmware tests |  | tests/test_floor_tables_sdram.py:95 |  |  |
| `NAM_FLOOR_DIR` | tool | the parent of auto/ (helix-floor/floor) | Folder the auto/ live tools import the build modules from |  | helix-floor/floor/auto/floor_emmc_art.py:43 |  |  |
| `NAM_STOCK_L6IA` | tool | helix-floor/build/floor2_stock.l6ia | Stock L6IA the picture-store tool reads stock pictures from |  | helix-floor/floor/auto/floor_emmc_art.py:178 |  |  |
| `NAM_CAPTURE_ICONS` | tool | '' | Path to a clone of the editor repo, source of NAM capture icons for the picture store |  | helix-floor/floor/auto/floor_emmc_art.py:223 |  |  |
| `NAM_ICON_PIX` | tool | <NAM_CAPTURE_ICONS>/.../nam_capture_icons | Folder of NAM capture pictures; with NAM_CAPTURE_ICONS turns the big pictures on when no editor file is given | NAM_CAPTURE_ICONS | helix-floor/floor/auto/floor_emmc_art.py:249 |  |  |
| `NAM_PEDAL_ART` | tool | unset (own drawn stompbox) | PNG used as the NAM Pedal's picture |  | helix-floor/floor/auto/pedal_picture.py:36 |  |  |
| `NAM_FROM_06C` | diagnostic | off | namtest: take the NAM block from preset 06C on the unit instead of the saved 06C_editbuf.bin |  | helix-floor/floor/auto/namtest.py:14 |  |  |
| `NAM_06D_FILE` | diagnostic | off | namtest: use the saved 06D_editbuf.bin instead of selecting preset 06D |  | helix-floor/floor/auto/namtest.py:27 |  |  |
| `NAM_COUNT` | diagnostic | 1 | namtest / namtest555: how many NAM blocks to place in a row on path 0 |  | helix-floor/floor/auto/namtest.py:37 |  |  |
| `NAM_MODEL_SLOT` | diagnostic | 50 | namtest555: model slot value of the 555 test block | NAM_555 | helix-floor/floor/auto/namtest555.py:10 |  |  |
| `NAM_KIND` | diagnostic | 1 | namtest555: block kind of the 555 test block (17 = the amp variant) | NAM_555 | helix-floor/floor/auto/namtest555.py:11 |  |  |
| `HX_STOMP_HXF` | tool | the Stomp 3.80.0 .hxf in the repo root | Stomp stock file hx_ctl reads factory presets from |  | helix-floor/floor/auto/hx/hx_ctl.py:202 |  |  |
| `HX_NO_NOTIFY` | tool | off | hx_ctl: do not open the notify channel |  | helix-floor/floor/auto/hx/hx_ctl.py:594 |  |  |
| `HX_SHOW_NOTIFY` | tool | off | hx_ctl: print the notify messages at close |  | helix-floor/floor/auto/hx/hx_ctl.py:606 |  |  |
<!-- END TABLE -->

Everyday flags. "Default" is the stage's own default; the builder's value follows in brackets.

| Flag | Default | What it does | Needs / excludes | On a Floor |
|---|---|---|---|---|
| `NAM_KERNEL` | `nam_floor` (PC build sets `nam_floor5`) | which NAM kernel is assembled | - | `nam_floor5` since 2026-11-03 [Floor] |
| `NAM_PAIR` | off (on) | far tap windows as one 48-word transfer | needs `NOSENT` | since 2026-11-11 [Floor] |
| `NAM_NOSENT` | off (on) | no sentinel transfers on channel 0 | excludes `GATHER` | with `PAIR` [Floor] |
| `NAM_LB_B0` | unset (`2`) | kernel buffer placement by search | - | 2026-11-09, savedadodo's [Floor] |
| `NAM_DSP_COST` | 3600 (3250) | the NAM block's DSP cost | 3250 is meant for `PAIR` | 3250 since 2026-11-12 [Floor] |
| `NAM_PR1` | on | Suddl3's DMA-abort fix; `0` builds the old kernel | - | on: savedadodo's 2 h soak, the owner's 2026-11-27 [Floor] |
| `NAM_SCREEN_MIRROR` | off (on) | editor command `0x52`, mirror and peek/poke | - | 2026-11-13 [Floor] |
| `NAM_CLK_STOP` | off (on) | MIDI clock stop keeps Tap Tempo Pitch transparent | - | 2026-11-15 [Floor] |
| `NAM_DSP_OPT` | off (always run) | nocaseguy's DSP rewrites, 26 groups | - | 2 h soak; every builder flash [Floor] |
| `NAM_UNBOUND_INFO` | **on** | identify command `0x4f` | - | the owner's 2026-11-28 [Floor]; "ver"/"mf" form offline only [emulator] |
| `NAM_SPLASH` | unset (S) | replaces the boot screen, image 372 | - | the owner's 2026-11-27 [Floor] |
| `NAM_PEDAL` | off (P) | NAM Pedal block, preset id 768 | needs `PAIR`+`NOSENT`; excludes `GR_METER`, `555` | savedadodo's 2026-11-17, the owner's since 2026-11-27 [Floor] |
| `NAM_LAYERS` | off (P) | layer skipping, NAM Lite 16 and 14 | needs `PEDAL` | the owner's 2026-11-28/29 [Floor] |
| `NAM_DSP_METER` | off (M) | home-view DSP meter, Preferences page 2 | - | 2026-11-13 [Floor] |
| `NAM_FOCUS_VIEW` | off (M) | Home enters Focus View | inert without `DSP_METER` | only with `EMMC_ART` [Floor] |
| `NAM_EMMC_ART` | off (M) | pictures and icons from the eMMC store | needs `DSP_METER` | FOCUS16 on, 2026-11-15 [Floor] |
| `NAM_NAMES` | unset (N) | real-gear names in the model tables | ASCII, 16 characters | the owner's 2026-11-29 [Floor] |

The costs `NAM_PEDAL_COST` (750) and `NAM_LITE16_COST` / `NAM_LITE14_COST` (2800 / 2575) were measured on a Floor
[Floor]. The screen mirror and DSP meter were ported from HXtra (wisemandenny); the NAM kernel builds on
nocaseguy's hx-stomp-nam-lite.

Experimental flags:

| Flag | What it does | On a Floor |
|---|---|---|
| `NAM_IR_FILTER` | knob 1 steps only through slots of the block's kind (headnoodle) | headnoodle's, from RAM and installed [Floor]; not with Look A |
| `NAM_TABLES_SDRAM` | NAM tables to `0x28001000` (headnoodle) | headnoodle's 2026-12-03, without Look A [Floor] |
| `NAM_ART` (+ `_SIZE`, `_SIZES`, `_STORE`, `_NORECORDS`, `_INPLACE`) | pictures inside Entry 9 | FOCUS6-27 [Floor]; FOCUS11 caused the data loss |
| `NAM_GATHER` (+ `_W`) | one scatter/gather transfer per far layer | first image zeroed audio, the fix worked, no gain [Floor] |
| `NAM_LB3`, `NAM_LINK`, `NAM_MID_PUMP` | kernel variants | simulator only, no gain or worse [emulator] |
| `NAM_KEEP_LATCH`, `NAM_P9_MODE=share` | old latch handling | froze the Floor [Floor] |
| `NAM_COST_LABELS` | names end with "(NN%)" | broke catalogue titles, removed [Floor] |
| `NAM_GR_METER` | gain-reduction meter | no meter shown [Floor] |
| `NAM_555` (+ `_VARIANT`) | NAM at preset id 555 | hybrid failed 2026-11-07 [Floor]; amp / fx no record |
| `NAM_MIRROR_SPY` | logs UI events | used to find key codes [Floor]; installed or RAM [guess] |

### The builder's letters

| Letter | Sets |
|---|---|
| (base) | `nam_floor5`, 16 blocks, `NAM_DIAG`, `PAIR`, `NOSENT`, `LB_B0=2`, cost 3250, mirror, clock stop, DSP rewrites |
| S | `NAM_SPLASH` = `helix-floor/floor/splash/unbound_boot.png` |
| P | `NAM_PEDAL=1 NAM_LAYERS=1` (pedal and both Lite blocks together) |
| M | `NAM_DSP_METER=1 NAM_FOCUS_VIEW=1 NAM_EMMC_ART=1` |
| N | `NAM_NAMES` = `helix-floor/names/real_names.csv` |
| L | the `stage_look.py` stage (Look A, savedadodo's work); needs M |

These give 24 mixes, each with a reference MD5 of the same mix built on a PC (`REFERENCE` in `floor-worker.js`)
[code]. L meant "NAM Lite" until commit 5dc218d (2026-12-01); since then it means Look A, so "SPMNL" was
`c4cdd52b` in notes from 2026-11-29 and `21a39fdc` on 2026-12-02. The identify-query change of 36fce8c (2026-12-03)
changed every image: the current references (SPMN `9c08879e…`, SPMNL `3d1e4ede…`) are all new, `TESTED` is empty,
and **no current mix carries a tested mark** [code].

<!-- TABLE: builder-mixes -->
| Letters | Reference MD5 | Marked tested |
|---|---|---|
| (none) | `574d809dc34413ece835bb6611078217` | no |
| S | `7090592fefb02564b936f8118c9fd26c` | no |
| P | `a6ab1a494ee5fe50f42227a6c7575f9c` | no |
| M | `54b49eaa5364ff109a89948dfba5db57` | no |
| SP | `6640bf365a831b02872567e03993f7be` | no |
| SM | `55df437a9c1ffa8c288dbbc6c302fc4f` | no |
| PM | `3799f73c48edb10784b77aed1e04f24a` | no |
| SPM | `1c3ae154a83343c516b28244dc25d418` | no |
| N | `d39d1f1f6c2457a7e101e0acc21e9242` | no |
| SN | `f6cf28061797319600d6797fac80bd46` | no |
| PN | `9b584b272ddeb28f00f69347def8af8f` | no |
| MN | `332ce0a4d0cb3e230f1acd1716c9e1c0` | no |
| SPN | `d39e4f1534629a0f17a21aac8a2e206f` | no |
| SMN | `6c1c3ddb1de4ccdbda318dd822030b43` | no |
| PMN | `306bcb5268f92a639ef72109f7ff9315` | no |
| SPMN | `9c08879e2efd9a7b2d8abf5e82ef99f4` | no |
| ML | `a606d85e8f91e49a9262d28366be5f88` | no |
| SML | `c4ebbd1682ab6371e4e9187bd34a205e` | no |
| PML | `48fdcbda5d552c52d8735abbe55ca746` | no |
| SPML | `6f1907ac87e8efaf211c97cad6a696f4` | no |
| MNL | `369c318bc6a16d4e4cea30b7ebc8e0a7` | no |
| SMNL | `8695b7f9108517b8a0e5cc9e81425035` | no |
| PMNL | `aa69258c911486de42eddd510e5e58ae` | no |
| SPMNL | `3d1e4ede461155301ccaeeb68e9c4059` | no |
<!-- END TABLE -->

### Which builds have run on a Floor

| Date | Build | Flags | Whose Floor | Outcome |
|---|---|---|---|---|
| 2026-11-01/02 | test0-test2e | staged tests | savedadodo's | test1, 2b, 2c boot; 2, 2a, 2d, 2e fail [Floor] |
| 2026-11-07 | NOMASK_C3600 `f4338695` | `nam_floor5`, 16 blocks, PR1=0 | savedadodo's | 2 h soak, no freeze [Floor] |
| 2026-11-09 | NOMASK_C3600_LBB0v2 `4c4dac9a` | + `LB_B0=2` | savedadodo's | "production v2" [Floor] |
| 2026-11-12 | PAIR + names `d7319988` | PAIR NOSENT LB_B0=2 NAMES cost 3250 | savedadodo's | installed [Floor] |
| 2026-11-15/16 | FOCUS16 to FOCUS24 | EMMC_ART, meter, mirror (+ CLK_STOP) | savedadodo's [guess] | cold boot verified [Floor] |
| 2026-11-16/17 | FOCUS26, FOCUS27 | + ART=map, 44 px, splash store | savedadodo's | running [Floor] |
| 2026-11-17 | FOCUS28_NAMPEDAL | FOCUS27 + PEDAL | savedadodo's | pedal plays, 30 s steady [Floor] |
| 2026-11-27 | builder SPMN `807b4dbb` (PR1=0) | SPMN | the owner's; savedadodo's | boots; dropped off USB after 75 min of savedadodo's soak [Floor] |
| 2026-11-27 | builder SPMN `d7d321b2` | SPMN | savedadodo's soak; the owner's | soak passed [Floor] |
| 2026-11-27 | SPMN `aee26983` | + Focus View changes | savedadodo's play test | passed; whether on the owner's is disputed |
| 2026-11-28 | SPMN + Lite 16 `39bac283` | + LAYERS | the owner's | Lite plays [Floor] |
| 2026-11-29 | + Lite 14 `594067fd`; meter image `88762000` | | the owner's | both play; costs measured [Floor] |
| 2026-11-29 | SPMN `c4cdd52b` (then called SPMNL) | Lite costs 2800/2575 | the owner's | plays [Floor] |
| 2026-12-01 | savedadodo's Look A build | `stage_look` on his build | savedadodo's | 2 h soak; 22 settings reset [Floor] |
| 2026-12-02 | builder SPMNL `21a39fdc` | SPMN + Look A | the owner's | runs Look A with the store; from project notes, result field blank [guess] |
| 2026-12-03 | TABLES_SDRAM build | mirror, meter, filter, names | headnoodle's | boots, tables read back [Floor] |

Not flashed: our `focus28-pedal-38e87dc-newart` (`e52912dd`) and the flash-day plan (project notes) for FOCUS27 on the owner's Floor.
"The owner" and "the test unit" in `FINDINGS.md` mean savedadodo's Floor: stated for results up to 2026-11-12, the notes'
reading after that [guess]. The owner's Floor ran its first HX Unbound image on 2026-11-27. What the owner's Floor ran between 2026-11-27 and 2026-11-28 (`d7d321b2`, `807b4dbb` or
`aee26983`) has three accounts.

<!-- TABLE: floor-builds -->
| Build | Flags | MD5 | Date | Whose Floor | Outcome | Source |
|---|---|---|---|---|---|---|
| test0_dfu_probe v1/v2 | probe | 5a9a6044… / ba8dd56c… | 2026-11-01 | savedadodo's | boots; DFU note ignored | FINDINGS.md:486-492 |
| test1 / test2 / 2a-2e | staged | see FINDINGS | 2026-11-01/02 | savedadodo's | test1, 2b, 2c pass; 2, 2a, 2d, 2e boot failure | FINDINGS.md:493-537 |
| NOMASK_C3600 (pinned "setup page" build) | nam_floor5, MAX_BLOCKS 16, PR1=0 | f4338695c5fa965f9100a0d82e632b7e | 2026-11-07 → | savedadodo's | 2 h soak passed, 0 freezes (FINDINGS.md:717) | ROADMAP.md:169; project notes |
| NOMASK_C3600_LBB0v2 | + LB_B0=2 | 4c4dac9ae64bf0dc72eca3b5e7ade4a6 | 2026-11-09 | savedadodo's | "PRODUCTION v2 ON THE FLOOR" | FINDINGS.md:765 |
| PAIR + names, cost 3250 | PAIR NOSENT LB_B0=2 NAMES DSP_COST=3250 | d73199886666f12ebb7c02a5440a67db | 2026-11-12 | savedadodo's ("test unit") | installed | FINDINGS.md:875 |
| FOCUS16 → FOCUS24_HOMEFIX | EMMC_ART + meter/mirror (+ CLK_STOP from FOCUS20) | e.g. FOCUS20 487c3cf3…, FOCUS24 944728064fc66660ee6ef4377b9d7315 | 2026-11-15/16 | savedadodo's | installed, cold boot verified | FINDINGS.md:957-1034 |
| FOCUS26_BYPASS | KERNEL=nam_floor5 MAX_BLOCKS=16 PAIR NOSENT LB_B0=2 DSP_COST=3250 SCREEN_MIRROR DSP_METER EMMC_ART ART=map ART_SIZE=44 ART_STORE=splash CLK_STOP (+ his private NAM_NAMES) | his: 501d157c26388cdf055966c7e66fc6e5 | 2026-11-16 | savedadodo's | running | project notes |
| FOCUS27 | FOCUS26 flags + PR #9 | his: d3feb966a42761c1a2757e2cd174ff82; our rebuild 39e255de… matches entries 01-15 | 2026-11-17 | savedadodo's | running | project notes |
| FOCUS28_NAMPEDAL | FOCUS27 + NAM_PEDAL | not given | 2026-11-17 | savedadodo's | NAM unchanged, pedal plays, refusals both ways, 30 s steady | helix-floor/README.md:109; project notes |
| savedadodo's 2026-11-20 image | "PAIR, mirror, meter, art, clock stop, pedal, 0x4f" | not given (asked for; project notes) | 2026-11-20 | savedadodo's | ran | project notes |
| focus28-pedal-38e87dc-newart (our candidate) | FOCUS27 + PEDAL, new art | e52912ddb08bfe2cf824b30a8110e00b | built 2026-11-21 | - | never flashed (an older project note says otherwise) | project notes |
| SPMN (builder, main ad2ed42) | BASE with PR1=0 + SPMN | 807b4dbbecffb794eef10732361f4951 | 2026-11-27 | the owner's (and savedadodo's) | the owner: boots, meter visible. savedadodo: dropped off USB after 75 min of a 2 h soak | project notes |
| SPMN (builder, #30, PR1 on) | BASE + SPMN | d7d321b2db63f2c17323445236892212 | 2026-11-27 | savedadodo's 2 h soak; the owner's install | pass; TESTED in 09c84fe | project notes; git 09c84fe |
| SPMN (after #20) | same + #20 Focus View changes | aee26983163fa5ad9c96ca635bcfe40d | 2026-11-27 | one Floor, savedadodo's play test (no soak) | TESTED in 328d71b | git 328d71b; project notes |
| SPMN + Lite 16 | + NAM_LAYERS (Lite 16 cost 2750) | 39bac2830c0251d788baaa45e3c11968 | 2026-11-28 21:17 | the owner's | 0x4f OK; Light plays, full capture silent | project notes |
| SPMN + Lite 16 + 14 | + Lite 14 (2550) | 594067fd5c97e188edca45e7d3c16f90 | 2026-11-29 00:12 | the owner's | both pass | project notes |
| Lite meter (test image) | as 594067fd, `--meter`, NAM_DSP_OPT=1 | 8876200022d3e00e523347e8c3abbd41 | 2026-11-29 14:45 | the owner's | costs 0.857 / 0.787 measured | project notes |
| SPMN_LITE16_14_COSTS (= builder SPMN after a8e2896) | Lite costs 2800/2575 | c4cdd52bdf768402679cd664ee8211fe | 2026-11-29 15:45 | the owner's | Light/Lighter play; TESTED until 36fce8c | project notes; git a8e2896 |
| SPMNL (Look A, builder at 6e7b23e) | SPMN + L | 21a39fdc8c2fdef72eb668d283edce55 | 2026-12-02 | the owner's | runs Look A with the picture store (from project notes, not re-checked); never in TESTED | project notes (result blank) |
| savedadodo's Look A build | stage_look on his build (not a builder mix) | not given | 2026-12-01 | savedadodo's | 2 h soak passed; 22 settings reset | git 5a56d94; look-a README |
| headnoodle's TABLES_SDRAM build | mirror + meter + IR filter + names + TABLES_SDRAM | not given | 2026-12-03 | headnoodle's | boots, tables read back | git c204993; project notes |
<!-- END TABLE -->

### The address file

Each build writes `<out>.hxf.live.json` next to the image: where this build put the mirror, the meter and its config
(`dm_cfg`), the Focus View pointer, the IR-class data, and the image's own MD5 (`hxf_md5`) [code]. The live tools
in `helix-floor/floor/auto/` and `stage_look.py` read their addresses from it rather than hard-coding them, because the
addresses move with every mix and every code change. `stage_look.py` refuses a live.json whose `hxf_md5` is not the
base image's [code]. A tool run with the live.json of another build will peek or poke the wrong addresses on the
running Floor, so always keep the one that matches the image that is flashed. The builder offers it as a developer
download next to the `.hxf`.

### Install and recovery

Install with Line 6 Updater in Offline Mode, choosing the built file; the Floor then starts on a factory setlist.
To go back, hold footswitches 6 and 12 while powering on (update mode) and install the stock 3.80.0 file; presets
survive. The details, and the tip to leave the unit on a preset without a NAM block before installing, are in
`helix-floor/README.md`.

### Contradictions in the sources

- `README.md` says the defaults are "conservative: DSP cost 3600; screen mirror disabled"; that is true of
  `build_floor2.py` only, since every builder image has cost 3250 and the mirror on. `helix-floor/README.md` says no
  extra is on by default, but `NAM_UNBOUND_INFO` is, and the builder always runs the DSP rewrites.
- `stage_main.py` and the flash-day plan (project notes) name editor command `0x53`; the code uses `0x4f` (the build logs show the change).
- `build_floor2.py`'s docstring names `nam_floor4` and DSP DMA channel 1; the code uses `nam_floor5`, which reads
  weights on channel 0.
- Commit f1caaa5 claims "32 groups proven on a Floor"; `DSP_OPT.md` and the JSON list 24, because six pitch groups froze
  the Floor (26 until 2026-12-08, when the Non-Linear pair was dropped: it froze the Floor too). `index.html`'s "about 15% less DSP" rests on the 32-group figure.
- `index.html` says "Tested on one Helix Floor"; builds have run on the owner's, savedadodo's and headnoodle's Floors. Its Look A
  line ("only in the emulator") predates the 2026-12-02 flash, which is itself unconfirmed.
- `helix-floor/README.md` lists three test images; `build_floor2.py` has eight. It gives the pedal's id as "768 if
  free"; the code asserts 768 with no fallback.
- The comment in `floor-worker.js` calls `c4cdd52b` "SPMN"; commit aa9ac64 called it "SPMNL" (L then meant Lite).

### Before changing this

- Any new stage must keep Entry 2 under `0x400` sectors: about 5 KB is left, and the partition guard will stop the
  build, not shrink it.
- A change to any stage or module changes every reference MD5; rebuild the `REFERENCE` list on a PC and clear
  `TESTED` until a Floor has run the new image.
- The builder never runs KernelCheck: run a PC build without `NAM_DIAG` before trusting a kernel change.
- Look A refuses an Entry 0 whose segment 1 already reaches `0x1008cd00` (PR #38's settings module does), and has
  prebuilt parts for two meter layouts only.
- Do not reuse a builder letter for a new meaning; old notes already read "SPMNL" two ways.
- Ship the matching `.hxf.live.json` with every image that will be run with the live tools.

## Appendix: stock routines and data we use

Every stock routine, table and variable that our code or tools name, with what it does as far as we know. The
screens section has the subset the drawing code uses. Addresses with bit 0 set are Thumb code entry points. A
"+0x…" address is a field offset inside a stock object, named in the "What" column.

<!-- TABLE: stock-symbols -->
| Address | Name | Kind | What | Used by | Sure |
|---|---|---|---|---|---|
| `+0xa88` | dsp.cost_total | data | current DSP cost total compared against 9000 | nam-core | code |
| `+0xa90` | dsp.cab_units | data | cab units: types 0x13/0x1f +1, 0x14/0x15/0x20 +2, 0x21 +1; capped at 2 | nam-core | code |
| `+0xa94` | dsp.ir_units | data | types 0xf +1, 0x10 +2, 0x12 +1 (IR family, unconfirmed); capped at 2 |  | guess |
| `+0xa98` | dsp.amp_count | data | amp count (types 0x11, 0x12, 0x21 +1); at 2 the amp family is unavailable | nam-core | code |
| `+0xa9c` | dsp.looper_count | data | count of type 0x16 blocks |  | code |
| `+0xaa0` | dsp.special_model_count | data | count of models with ids 0x60a / 0x61f / 0x64c..0x660 |  | code |
| `0x10000144` | RESET_ZEROING | function | reset code's zeroing routine (called from 0x10000118; look_reset jumps to 0x10000145 after its copy) | look-a | stock |
| `0x100032f9` | PRESENT | function | the stock's frame present body (local SRAM) | look-a | stock |
| `0x1000446c` | blockbuf_init | function | Bind a RAM buffer of (1<<log2_blocks) 512-byte eMMC blocks and read them. |  | stock |
| `0x1000504d` | EMMC_READ | function | firmware eMMC sector read; NOT called by Look A (focus_emmc and tools use it) | auto/floor_emmc.py, focus-view, focus-view (fe_img, fe_bg, fe_stored, fe_hook), live-tools, picture-store, unbound-info | code |
| `0x10005194` | emmc_write_sectors | function | The firmware's sector write, same checks as the read; our tools call it only at sector >= 0x400000. | auto/floor_emmc.py, live-tools, picture-store | Floor |
| `0x100059e0` | DSP_BOOT | function | stock DSP boot (veneer 0x28156718) | live-tools | Floor |
| `0x100064a0` | footswitch_matrix_scanner | function | Older note's footswitch scanner (GPIO mux selects, paired inputs); relation to 0x2808b7e0 unsettled |  | code |
| `0x10009ad0` | TIMER_READ | function | timer read used by the microsecond clock | screen-mirror | code |
| `0x10009bcc` | CLOCK_US | function | microsecond clock (timer 1) | screen-mirror | stock |
| `0x1000cc75` | dsp_link_task | function | Loops reading the DSP via context class slot 0x38; a negative read ends in cpsid i; bkpt #0 (ARM halted for good, audio continues) |  | code |
| `0x1000dfa0` | KERNEL_SEND | function | DSP send veneer's stock target | ir-filter | code |
| `0x1000e034` | DSP_RELINK | function | sr_relink target (does not begin with push); never returned on the unit | live-tools | Floor |
| `0x1000e201` | dsp_link_driver_init | function | Creates two driver tasks (prio 0x41, stack 0xc00, entry 0x1000cc75) and per-DSP contexts (0xa4a8 B); re-running it killed USB for good (2026-11-16). | live-tools | Floor |
| `0x1000e2d0` | DSP_TEARDOWN | function | sr_full teardown | live-tools | code |
| `0x10080000` | emmc_card | data | The eMMC card struct the sector read/write check against. | floor_emmc (bounds, via the firmware), picture-store | Floor |
| `0x10086200` | RTOS_TICK | data | tick counter logged by event_log | live-tools | Floor |
| `0x10086274` | RTOS_CUR_TASK | data | current task logged by event_log | live-tools | Floor |
| `0x10086280` | TCB | table | 40 task control blocks x 48 B; +0x14 bit 0 taken | look-a | code |
| `0x10088cb4` | task_create | function | Create a task on a caller-supplied stack (filled 0xFF, 0xDEADBEEF guard). | live-tools | stock |
| `0x10088ec0` | rtos_start | function | Kernel init + create main task. |  | stock |
| `0x10089148` | STREAM_LOCK | function | stream lock (seg1) | screen-mirror, unbound-info | stock |
| `0x10089168` | STREAM_UNLOCK | function | stream unlock | screen-mirror, unbound-info | stock |
| `0x1008971d` | DELAY_BODY | function | system delay body (target of the trampoline literal 0x28156AF4) | live-tools, look-a, screen-mirror | stock |
| `0x180c` | DMAC1 | register | SHARC EP DMA channel 1 control; EIEP1..CPEP1 at 0x1830..0x1836; the Floor's stock program drives channel 1 (IVT 0x17 handler), so NAM must not use it |  | code |
| `0x200000` | sharc_primitive_registry | table | SHARC primitive registry: 290 records x 8 words [id, init, f2, f3, ctrl, process, dm, pm] (DSP word address) | nam-core | code |
| `0x200007a8` | M0_MUTEX_TAKE | function | audio core mutex take (stream start's call at 0x200034B4) | look-a | stock |
| `0x20000c50` | m0_control_callback | function | M0 USB control requests: 0x02 switches USB audio streaming, 0x67 Ecom (<= 8 bytes to M4 Ecom handler 0x2810f68c) |  | code |
| `0x20004569` | M0_I2S_START | function | audio core I2S start (called by idle) | look-a | code |
| `0x200045c9` | M0_I2S_STOP | function | audio core I2S stop (called by idle; literal at 0x200009B8) | look-a | stock |
| `0x20006af8` | M0_CTX | data | audio core context: idle clears +0x40/+0x46, sets +0x80 = 1 (sync guard); pre checks +0x81 | look-a | code |
| `0x20007ba0` | M0_RX_RING | data | audio core receive ring: 8 entries x 32 B, data 0x200058C4 + 0xE0*k, 0xC0 bytes each; rebuilt by idle; meters read it (main out ch 1/2, guitar ch 7) | look-a | code |
| `0x28082e00` | INPUT_NAMES | table | input names 0x40 apart by picker index | look-a | code |
| `0x28083240` | OUTPUT_NAMES | table | output names 0x40 apart by picker index | look-a | code |
| `0x28089e60` | render_task | function | Paints only the LAST node of view list 0x28175908 whose state bit 0 is set, into framebuffer 0x285a3f50 + 0xbb800 * [0x28173654], then flips (two buffers drawn in turn) | dsp-meter, focus-view | Floor |
| `0x2808a061` | REPAINT | function | ask for a paint (as the stock's keys do) | live-tools, look-a | emulator |
| `0x2808a0ac` | INVALIDATE_ALL | function | sets 0x281752f0 / 0x28175304 under lock 0x281752f4, gives semaphore 0x281752e8 | live-tools | Floor |
| `0x2808a974` | view_register | function | View registrar (Stomp 0x28db8594); node {state, paint, handler, data, prev, next} in list 0x28175908; boot registers 8 views at 0x28093592.. | dsp-meter | code |
| `0x2808ab56` | boot_lcd_init | function | Boot LCD init: 800 x 480, BPP field 4, first framebuffer 0x285a3f50 (LPC43xx LCD at 0x40008000; local-SRAM init 0x10003360, frame swap 0x10003264) | screen-mirror | code |
| `0x2808af14` | IMAGE_STORE_LOOKUP | function | image store lookup; dsp_meter list only | dsp-meter, focus-view | code |
| `0x2808afc0` | graphics_init | function | Opens eMMC part 8 at sector 0x130e9 and part 9 at 0x1327c via stream open 0x28156c68(obj, buffer, ?, sector) |  | code |
| `0x2808b669` | POST | function | UI event post to every listener of the event's class; events {u8 class, u8 key, 0, 0, u32 value}; trampoline at 0x2808B668 in builds | dsp-meter, focus-view, live-tools, look-a, screen-mirror | emulator |
| `0x2808b7e0` | footswitch_scan | function | Scans 13 footswitches (GPIO read 0x28156868(k)) and posts key codes 0x20 + k. Trusted for the posting layer; FLOOR-function-map.md:29 names 0x100064a0 the footswitch … |  | code |
| `0x2808bca0` | KEY_FN | function | key function | focus-view, live-tools, screen-mirror | code |
| `0x2808c034` | key_state_reader | function | Start-up key-state test; FS6 + FS12 are matrix indices 5 and 11 |  | code |
| `0x2808cbec` | IMAGE_DRAW | function | image draw (push.w {r4-r8, lr}); named only in dsp_meter's STOCK list, not called by Look A | dsp-meter, focus-view | code |
| `0x2808cccc` | image_blit_mask | function | Blit with a mask colour (tinted) | dsp-meter | code |
| `0x2808cfd8` | FILL_RECT | function | rectangle routine: every stock line, box and clear fills a rectangle into the frame; hooked (hook_fill) | look-a | emulator |
| `0x2808db29` | SETTER_SLIDER | function | slider position (+0/+4), surface +0x58 | look-a | emulator |
| `0x2808e009` | SETTER_TEXT | function | text widget position setter; writes through widget+0x2C surface (grows the repaint area); hooked by Look A at 0x2808E008 | look-a | emulator |
| `0x2808e22d` | GROUP_TEXT_CLEAR | function | clears a group of texts | look-a | code |
| `0x2808e27d` | GROUP_TEXT_DRAW | function | draws a group of texts (EMU checks calls with groups +0x50C/+0xBD4) | look-a | code |
| `0x2808e4e0` | image_widget_erase | function | Image widget erase | dsp-meter | code |
| `0x2808e56c` | PICTURE_PAINT | function | picture widget paint (stock_picture); does nothing visible if +0x1D shown = 0 except clearing its area; hooked (lp_picture); notes also give 0x2808E575 as the address … | dsp-meter, focus-view, look-a | emulator |
| `0x2808e679` | SETTER_IMAGE | function | image widget position (centre x/y at +0xC/+0x10), surface +0x20 | look-a | emulator |
| `0x2808e7bd` | GROUP_PICTURE_CLEAR | function | clears a group of picture widgets | look-a | code |
| `0x2808e811` | GROUP_PICTURE_DRAW | function | draws a group of pictures | look-a | code |
| `0x2808eab5` | SETTER_RECT | function | rect widget position (+4/+8), surface +0x18 | look-a | emulator |
| `0x2808eb25` | SETTER_SIZE | function | rect widget size (+0xC/+0x10) | look-a | emulator |
| `0x2808ee29` | DIRTY | function | marks a widget's surface to be drawn again (invalidate) | look-a | code |
| `0x2808ee39` | WLOCK | function | UI / widget lock (recursive; ldr r0,=0x28178e6c; b.w) | dsp-meter, look-a | code |
| `0x2808ee45` | WUNLOCK | function | UI unlock | dsp-meter, look-a | code |
| `0x2808ee50` | WIDGET_REGISTRATION_GUESS | function | stubbed in tests; meaning not stated (guess: widget registration) | look-a | guess |
| `0x28090970` | CLK_LISTENER_A | function | clock-stop listener A; tails 0x280909ae (else) / 0x280909f8 (eq) | clk-stop | stock |
| `0x28090b08` | CLK_LISTENER_B | function | clock-stop listener B; tails 0x28090b46 / 0x28090b90 | clk-stop | stock |
| `0x2809305c` | tempo_alt_flag_get | function | getter of byte [0x2818a32c]; when != 0 IDs 15/16 read from 0x284e9648 |  | stock |
| `0x2809372c` | HOME_PAINT_LITERAL | data | literal holding the stock home paint 0x280D6BE9, loaded by ldr r0 at 0x28093590 to register it | look-a | code |
| `0x280941c0` | VALUE_TEXT | function | settings value-text function (trampoline to dm_text in builds); has no text for a spare id and calls itself until its stack overflows | dsp-meter, look-a, pr-38 | stock |
| `0x280941ec` | settings_value_text_table | table | value text's switch table |  | code |
| `0x28097c58` | LABELS_LONG | table | long setting labels, 27 B per id, 137 ids (0..0x88); 118/119 (and 74, 122) all-zero in stock | dsp-meter, look-a, pr-38 | stock |
| `0x28098acc` | LABELS_SHORT | table | short setting labels, 27 B per id, 137 ids; 118/119 (and 74, 122) all-zero in stock | dsp-meter, look-a, pr-38 | stock |
| `0x280a1f95` | FOOTSWITCH_LOOP_A | function | return address (LR) of the foot switch loop's first delay call; lb_delay ticks only for it and LOOP_B | look-a | emulator |
| `0x280a1fff` | FOOTSWITCH_LOOP_B | function | return address (LR) of the foot switch loop's second delay call | look-a | emulator |
| `0x280ac16c` | NON_IR | function | Block title: non-IR path (after SITE_A) | nam-core | code |
| `0x280ac374` | IR_PATH | function | Block title: stock IR path | nam-core | code |
| `0x280ac8ee` | IR_NAME | function | Block title: IR name draw | nam-core | code |
| `0x280ac90a` | AFTER_READ | function | Knob-6 title variant: after-read target | nam-core | code |
| `0x280aca80` | EMPTY | function | Knob-6 title variant: empty-title target | nam-core | code |
| `0x280ad382` | B_RET | function | Knob-changed return after SITE_B | nam-core | code |
| `0x280ad38e` | B_IR | function | Knob-changed IR branch target | nam-core | code |
| `0x280ad39c` | B_REDRAW | function | Knob-6 title variant: redraw target | nam-core | code |
| `0x280b09f0` | show_dsp_full | function | shows "DSP Full!" for 2 s when the chosen model's availability byte is 0 |  | code |
| `0x280b1740` | LAYER_HANDLER | function | layer show/hide handler, data 0x28185254 (does not begin with push) | live-tools | code |
| `0x280b20f1` | FAVORITES_COUNT | function | favorites count | look-a | code |
| `0x280b21d1` | FAVORITE_ENTRY | function | favorite entry: out byte 12 category, 13 type, out[4] index | look-a | code |
| `0x280b2dd9` | FAVORITES_OBJ | function | favorites list; names at obj + 0x150*i + 1 | look-a | code |
| `0x280c235c` | gs_knob_listener | function | settings view knob listener, knob 0..6, steps by delta through 0x28122a48 |  | code |
| `0x280c2cd8` | gs_slot_to_id | function | slot -> ID = table[page*6 + slot] by category |  | code |
| `0x280c2da4` | gs_slot_paint | function | settings slot paint |  | code |
| `0x280c3e08` | gs_page_table_displays | table | Global Settings Displays page table: u16 IDs, 6 a page, empty = 382 |  | stock |
| `0x280c3e14` | gs_page_table_exp_pedals | table | Global Settings EXP Pedals page table: u16 IDs, 6 a page, empty = 382 |  | stock |
| `0x280c3e20` | gs_page_table_footswitches | table | Global Settings Footswitches page table: u16 IDs, 6 a page, empty = 382 |  | stock |
| `0x280c3e2c` | gs_page_table_ins_outs | table | Global Settings Ins/Outs page table: u16 IDs, 6 a page, empty = 382 |  | stock |
| `0x280c3e5c` | gs_page_table_midi_tempo | table | Global Settings MIDI/Tempo page table: u16 IDs, 6 a page, empty = 382 |  | stock |
| `0x280c3e74` | gs_page_counts | table | u32[6] page counts 4, 2, 2, 1, 1, 1 | pr-38 | stock |
| `0x280c3e8c` | PREFS_TABLE | table | Preferences page table: 73, 65, 27, 103, 104, 128 \| 127, 136, 382 x4 (0x17e = empty) | dsp-meter, look-a | stock |
| `0x280c3e98` | PREFS_PAGE2_SLOTS | table | Preferences page 2 slots, u16 ids: 0x7F, 0x88, then four 0x17E (382 = empty); DSP meter uses 0x280C3E9C/9E (74, 122), Look A 0x280C3EA0/A2 (118, 119) | look-a | stock |
| `0x280c3ea4` | gs_category_icons | table | category icons | pr-38 | stock |
| `0x280c3ebc` | gs_category_titles | table | category titles u32[6] | pr-38 | stock |
| `0x280c40b1` | SETTINGS_PAINT | function | Global Settings layer node paint | look-a | code |
| `0x280c4131` | GS_HANDLER | function | Global Settings show/hide handler | look-a | code |
| `0x280c7a98` | midi_ring | function | MIDI ring; calls the key function |  | code |
| `0x280cb231` | MODEL_KEYS | function | model list key routine | look-a | emulator |
| `0x280cb84d` | MODELS_PAINT | function | model list layer node paint | look-a | code |
| `0x280cba0d` | ML_HANDLER | function | model list show/hide handler | live-tools, look-a | code |
| `0x280cce6c` | TITLE_LAYOUT | function | copies the title row's y to the picture beside it | look-a | emulator |
| `0x280ce02c` | LAYOUT | function | home knob panel's layout routine (tests run it to get stock positions) | look-a | emulator |
| `0x280cf529` | EDIT_CHAR | function | the character under the cursor moved on by step, shown | look-a | code |
| `0x280cf669` | EDIT_DELETE | function | the character under the cursor taken out | look-a | code |
| `0x280cf791` | EDIT_KEYS | function | name editor key routine | look-a | emulator |
| `0x280d0c78` | PRESET_LIST_FILL | function | sets first preset shown (view+0x5C) and fills eight; hooked (lp_window), which re-enters at 0x280D0C81 after its two moved instructions | look-a | emulator |
| `0x280d0f8d` | PRESET_KEYS | function | preset list key routine | look-a | emulator |
| `0x280d12b9` | PRESETS_PAINT | function | preset list layer node paint | look-a | code |
| `0x280d1391` | PL_HANDLER | function | preset list show/hide handler | live-tools, look-a | code |
| `0x280d5215` | HOME_KEYS | function | home key routine; Look A sends it synthetic copies of events | look-a | emulator |
| `0x280d5ef4` | HOME_REFRESH | function | home view refresh | live-tools | Floor |
| `0x280d6be9` | HOME_PAINT_STOCK | function | stock home view paint (registered via literal 0x2809372C by ldr r0 at 0x28093590); wrapped by dm_paint then header | dsp-meter, focus-view, live-tools, look-a | code |
| `0x280d735d` | HOME_HANDLER | function | home show/hide handler | live-tools, look-a | code |
| `0x280d794c` | IO_PICTURES | table | stock picture table: 17 inputs + 13 outputs, 6 pictures each (180 words) | look-a | stock |
| `0x280dfc6c` | VIEW_HANDLER_2 | function | view hide/show handler, table index 2 of view_cycle | live-tools | Floor |
| `0x280e01d4` | table2_read | function | Table 2 reader | nam-core | emulator |
| `0x280e0280` | TABLE2 | table | Table 2, model -> short name etc.: 823 rows of 44 B (+0 name index, +4 short name 16 B, +21 category, +22 class, +24 3 x u32 param counts) | nam-core | stock |
| `0x280e9220` | usb_message_port_mux | function | 20-byte descriptors at 0x280f7a64 (main cb +0, initial cb +4, buffer +8, size +12); port 0 diagnostic 0x280b1b08, 1 file service 0x280eac14, 2 and 6 editor, 3 updater … |  | code |
| `0x280ed570` | REPLY_WRITER | function | reply writer getter (service 6) | screen-mirror, unbound-info | stock |
| `0x280ed594` | PREFIX_LEN | function | reply prefix length getter | screen-mirror, unbound-info | stock |
| `0x280ed5b8` | PREFIX | function | reply prefix getter | screen-mirror, unbound-info | stock |
| `0x280ed5dc` | PREFIX_RESET | function | reply prefix reset | screen-mirror, unbound-info | stock |
| `0x280ed620` | REPLY_HEAD | function | reply map head writer | screen-mirror, unbound-info | stock |
| `0x280ee19c` | REGISTER | function | editor command table setter | screen-mirror, unbound-info | stock |
| `0x280ee33a` | editor_first_message | function | Decodes a 3-field msgpack map: key 100 opcode, 101 args, 102 transaction; opcode < 124; 254 / 255 special at 0x280ee50e / 0x280ee568; continued messages 0x280ee2bc |  | code |
| `0x280ee594` | EDITOR_REGISTRATIONS | function | editor's command registrations, called once at boot from 0x28093404 (trampoline site) | screen-mirror, unbound-info | stock |
| `0x280ee59e` | REG_REST | function | rest of the registrations after the two calls (not a function start) | screen-mirror, unbound-info | stock |
| `0x280f01a4` | REG_PART_2 | function | second call inside the registrations, replayed | screen-mirror, unbound-info | stock |
| `0x280f0528` | REG_PART_1 | function | first call inside the registrations, replayed by fm_regall / ui_stock | screen-mirror, unbound-info | stock |
| `0x280f3480` | cmd57_handler | function | command 0x57 handler -> reset 0x28114d88(v) | live-tools | code |
| `0x280f75dc` | cmd57_parser | function | command 0x57 params parser {0x3f: v} |  | code |
| `0x280f77fc` | NO_PARAMS | function | editor params check that accepts no params (Thumb 0x280f77fd) | live-tools, screen-mirror, unbound-info | stock |
| `0x280fa758` | globals_reset | function | deletes the Globals files on an install's boot (boot state 0x100) | pr-38 | code |
| `0x280fa8e8` | globals_file_read | function | reads Globals file n through the file-system object 0x281db590 |  | stock |
| `0x280fb38c` | global_settings_save | function | Writes the global settings file (index entries then raw 40-byte rows at offset 0x644). |  | stock |
| `0x281043e9` | SEL_BLOCK | function | selected block | dsp-meter, focus-view, live-tools, look-a | code |
| `0x28108828` | pool_init | function | Fixed-block pool over caller memory. |  | stock |
| `0x28108888` | pool_alloc | function | Fixed-block pool allocate. |  | stock |
| `0x281088c8` | pool_free | function | Fixed-block pool free. |  | stock |
| `0x28109a84` | err_minus3 | function | returns -3 (0xfffffffd): no store / no limits |  | stock |
| `0x2810be98` | app_dsp_message_layer | function | App-level DSP message layer (task prio 0x3c, queues); per-DSP channels 0x2810bf34 (0x98-byte records at 0x2820093c), enabled by 0x2810bfc8 |  | code |
| `0x2810fbf0` | usb_midi_receiver | function | USB MIDI receiver registered by init 0x2810ff70; callback 0x2811007c (installed at 0x281106e8) walks listener list +0x0c; list select 0x28110248 (mask bit 0x02 = USB); … |  | code |
| `0x28110b60` | boot_flag_write | function | Persistent boot flag writer (older notes: 'demo setting writer', demoMode.c) | dfu-probe | Floor |
| `0x281121e8` | fs_open | function | file open (Globals reader) |  | stock |
| `0x28112338` | fs_read | function | file read (Globals reader) |  | stock |
| `0x281135f0` | boot_partition_size_check | function | Boot-time size check, as FINDINGS:458 reads it (contradicted by FINDINGS:949's Entry 2 overrun 'without harm'). | nam-core | code |
| `0x281136d0` | updater_dispatcher | function | Updater dispatcher (4-byte header; 0x28113718 picks 1 of 13 handlers); registration 0x28114110; image validator 0x281130b0; finish callback 0x28114dac |  | code |
| `0x28114a1d` | PRESET_OBJ | function | current preset object | dsp-meter, focus-view, live-tools, look-a, nam-core | code |
| `0x28114c64` | SR_FULL_28114c64 | function | DSP bring-up called by sharc_ramboot sr_full (dev mode) | live-tools | code |
| `0x28114cac` | SR_FULL_28114cac | function | sr_full step called by sharc_ramboot sr_full (dev mode) | live-tools | code |
| `0x28114d88` | reset_with_boot_flag | function | restart with boot flag v (boot state = v << 8) | dfu-probe, live-tools | code |
| `0x2811525c` | app_startup_task | function | Application start-up task (entry 0x2811525d loaded at 0x10088a56) |  | code |
| `0x281157ac` | open_sharc_streams | function | opens two eMMC streams at sector 0x8007 (both SHARCs boot the same Entry 2) |  | code |
| `0x2811592a` | open_system_data | function | Where the boot opens the system data at sector 0x1d27e (sysEcom.c). |  | code |
| `0x28115ab4` | clear_update_flag | function | clears the update-mode flag at boot (writes 0) |  | code |
| `0x28115f8e` | boot_failure_update_mode | function | "Boot Failure, Entered Update Mode!" path ("Entered Update Mode!" at 0x28115dca); boot init chain 0x28115d80..0x28115f2e fails to 0x28109ce8 + 0x281141ac |  | code |
| `0x281160dc` | partition_records | table | The eMMC partition table; partition i holds l6ia Entry i. | partition_guard, picture-store | stock |
| `0x28116124` | partition_table | table | eMMC partition sizes in sectors: E0/E1 0x4001, E2 0x400 (512 KiB), E3 0x80, E4 0x800, E5 0x7bf8; indexed through 0x2811619c | build_floor | code |
| `0x2811619c` | partition_index | table | Index into the partition records; partition_guard.table() reads it from the build's own Entry 0. | nam-core, partition_guard, picture-store | stock |
| `0x2811641c` | emmc_sector_table_a | table | eMMC start sectors of the entries (Entry 2 0x8007, 3 0x880a, 4 0x890d, 5 0x9110); companion table 0x28116438 (I/O pair 0x1cfbd/0x1cffe) |  | guess |
| `0x2811c804` | block_counter | function | Stock block counter the HOOK mirrors: DSP struct 0xb424, n = byte [+0xac4], records +0xaf0 + k*0x9f4 and +0x8c54 + j*0x9f4, in-use bit0 of [+0x24], type byte [+0x28] … | nam-core | code |
| `0x2811ce6c` | per_dsp_budget | function | Sets each DSP's preset total = 1500 + in-use block costs (17 block objects, stride 0x9f4 from +0xaf0); check <= 9000 per DSP; enforced at preset load (FLOOR 2026-11-12) | dsp-meter | Floor |
| `0x2811d63c` | NODE_LOOKUP | function | node lookup (asserted only) | dsp-meter | stock |
| `0x2811d7dc` | dsp_state_refresh | function | refreshes a DSP's state (calls 0x2811ce6c, the counter pass, 0x2811cd58); 5 callers |  | code |
| `0x2811de44` | move_paste_check | function | Move/paste check, second caller of the budget check (returns at 0x2811de74; MOVE_RET 0x2811de75) | dsp-meter, nam-core | code |
| `0x28122a48` | STEP_FN | function | parameter step called inside 0x2814ad70 | ir-filter | stock |
| `0x28125a2c` | move_caller_1 | function | Move check caller 1 (C1_RET 0x28125adf, block in r8) | nam-core | code |
| `0x28125c80` | move_caller_2 | function | Move check caller 2 (C2_RET 0x28125cf9, block in r6) | nam-core | code |
| `0x28126c3a` | subcat_get | function | Sub-category getter | nam-core | code |
| `0x28127c7c` | BLIST_11_2 | data | Stock browser list (11,2), 94 items; Clarity item 79 (btype 18) | nam-core | stock |
| `0x28128e1c` | BLIST_12_0 | data | Stock Amp list (12,0), 94 items; Clarity item 79 (btype 17, -1); not relocated, its item becomes the NAM folder item | nam-core | stock |
| `0x2812a2ec` | BLIST_11_0 | data | Stock browser list (11,0), 94 items; holds Clarity at item 79 (btype 33) | nam-core | stock |
| `0x2812e750` | BLIST_2_0 | data | Stock list (2,0), 44 items; Xenomorph Fuzz Mono item 36 (btype 1), used by the 555 experiment | nam-core | stock |
| `0x28134220` | MODEL_TABLE | table | model lists per category x type (19x4) of 48-B entries (+0xC u16 preset id, +0xE name, +0x28 fits) | look-a, nam-core | code |
| `0x28134350` | MODEL_COUNTS | table | lengths of the MODEL_TABLE lists | look-a, nam-core | code |
| `0x28134480` | TYPE_COUNTS | table | type counts per category | look-a, nam-core | emulator |
| `0x281344cc` | TYPE_NAMES | table | type names 26 B, 0x68 per category (EMU: category 3 = Mono, Stereo, Legacy) | look-a, nam-core | emulator |
| `0x28134d84` | table1_init_sort | function | Main's init: fills the reverse map 0x284c8758 and sorts Table 1 in place | nam-core | emulator |
| `0x28134de4` | TAB7_BASE | data | Literal holding 0x281378a0 (= Table 1 end) that is the base of a separate 7-entry table; not patched | nam-core | stock |
| `0x28134e30` | dsp_cost_get | function | DSP cost getter (binary search over Table 1) | nam-core | emulator |
| `0x28134fb4` | current_block_cost | function | cost of the block being replaced (used in the availability formula) |  | code |
| `0x28135070` | budget_check | function | Stock DSP budget check (new cost total <= 9000 -> 1); head replaced by TRAMP, tail by RELAY | nam-core | stock |
| `0x2813520c` | TABLE1 | table | Table 1, model -> preset id and DSP cost: 823 rows of 12 B <IHHI (name index, preset id, 0, DSP cost); sorted in place at boot | nam-core | stock |
| `0x28139a25` | IN_TYPE | function | a path's input type; block ids 20*path+10*row | look-a | emulator |
| `0x28139bb1` | OUT_TYPE | function | a path's output type; block ids 20*path+10*row+9 | look-a | emulator |
| `0x2813aab8` | PARAM_FN | function | block title's parameter reader (NAM capture slot via knob 0); not asserted (starts with push) | focus-view, live-tools, nam-core | code |
| `0x2813ae68` | DSP_MSG_SEND | function | DSP message send (called inside each patched window) | clk-stop | stock |
| `0x2813e63d` | DSP_LOCK | function | DSP model lock | clk-stop, dsp-meter, look-a | code |
| `0x2813e655` | DSP_UNLOCK | function | DSP model unlock | clk-stop, dsp-meter, look-a | code |
| `0x2814048c` | NODE_CONTAINER | function | node container at model+0x505c (asserted only) | dsp-meter | stock |
| `0x281404b8` | BLOCK_MAP | function | block map, 0x54 B records (asserted only) | dsp-meter | stock |
| `0x2814781d` | MODEL_COUNT | function | models in a category's type | look-a | code |
| `0x28147b34` | read_model_availability | function | reads model record +0x28 (availability byte) |  | code |
| `0x28147dc8` | CORE_ASSIGN | function | core assignment (rest at 0x28147dd0) | ir-filter | stock |
| `0x28147e94` | CORE_ASSIGN7 | function | core assignment, block kind 7 (rest at 0x28147e9c) | ir-filter | stock |
| `0x28148154` | TAP_TEMPO_PITCH_BRACKET | function | reads setting 65 (its only reader); in Transparent posts {2, flag} to the DSP | clk-stop | stock |
| `0x28148908` | ASSIGN_BODY | function | model assignment body (asserted) | ir-filter | stock |
| `0x28148ccd` | BLOCK_DESC | function | block descriptor | dsp-meter, focus-view, live-tools, look-a | code |
| `0x2814ad70` | PARAM_STEP_CALLER | function | knob parameter step function (if_step reads its frame) | ir-filter | code |
| `0x2814b134` | CORE_ADJUST | function | knob parameter adjust (asserted) | ir-filter | stock |
| `0x2814b680` | availability_pass | function | per DSP, sets each model record's availability byte (+0x28) from cost and the amp / cab-unit caps (limits at 0x2814b880..) | nam-core | code |
| `0x2814b7ff` | AVAIL_RET | function | Return address (Thumb) of the availability pass's call of the budget check (bl at 0x2814b7fa) | nam-core | code |
| `0x2814ea2c` | SETTING_LIMITS | function | setting limits function (not patched) | dsp-meter, pr-38 | code |
| `0x2814ea4e` | settings_limits_switch_hi | table | limits switch table for IDs 0x3f..0x17d |  | stock |
| `0x2814ece8` | settings_limits_switch_lo | table | second limits switch for IDs 0..0x3e |  | stock |
| `0x2814f2a8` | settings_store_get | function | store get, bound at 0x17e |  | stock |
| `0x2814f448` | settings_set | function | setter: movw r3,#0x17d; tbh over all 0x17e IDs at 0x2814f4b6 |  | stock |
| `0x2814f4b6` | settings_set_table | table | setter's tbh table: 83 IDs to the plain path 0x2814f8e4 (all 20 spares), 137..249 to 0x2814fa6c (no store) |  | stock |
| `0x2814f8e4` | settings_set_plain | function | setter's plain path (83 IDs, all spares) |  | stock |
| `0x2814fa6c` | settings_set_nostore | function | setter path for IDs 137..249 (no store) |  | stock |
| `0x28150829` | GET_VALUE | function | read a Global Setting | dsp-meter, look-a | code |
| `0x28150bac` | settings_class | function | settings class accessor (one of the five scanned) |  | stock |
| `0x28150be8` | settings_limits_get | function | limits getter (one of the five accessors scanned for immediate IDs) |  | stock |
| `0x28155f34` | MEMSET | function | memset | dsp-meter, focus-view, live-tools | stock |
| `0x28156771` | TASK_CREATE | function | creates a task (stopped) | look-a | emulator |
| `0x281567b0` | DSP_SEND_VENEER | function | veneer whose word is patched | ir-filter | stock |
| `0x281567e0` | mutex_take | function | takes the settings mutex (GET_VALUE / store get / setter) |  | stock |
| `0x28156870` | PRESENT_TRAMPOLINE | function | frame present trampoline in SDRAM (ldr.w pc,[pc]; literal 0x100032F9, body in local SRAM); Look A's draw runs just before it | look-a | stock |
| `0x281568b8` | SR_FULL_281568b8 | function | sr_full step called by sharc_ramboot sr_full (dev mode) | live-tools | code |
| `0x281569e8` | SR_FULL_281569e8 | function | sr_full step called by sharc_ramboot sr_full (dev mode) | live-tools | code |
| `0x281569f8` | mutex_give | function | releases the settings mutex |  | stock |
| `0x28156a48` | SR_FULL_28156a48 | function | sr_full step called by sharc_ramboot sr_full (dev mode) | live-tools | code |
| `0x28156ac9` | TASK_START | function | starts a task | look-a | emulator |
| `0x28156af1` | DELAY | function | system delay (SDRAM trampoline at 0x28156AF0 -> 0x1008971D) | look-a | stock |
| `0x28156b30` | SR_FULL_28156b30 | function | sr_full step called by sharc_ramboot sr_full (dev mode) | live-tools | code |
| `0x28156c68` | emmc_stream_open | function | Opens a stream on a partition; graphics init 0x2808afc0 opens parts 8 and 9 with it. | live-tools | code |
| `0x28156c79` | TICK | function | timer, 10 us per tick | look-a | code |
| `0x28156cb8` | SR_FULL_28156cb8 | function | sr_full step called by sharc_ramboot sr_full (dev mode) | live-tools | code |
| `0x2817298c` | SR_CLEAR_BYTES | data | bytes cleared by sr_full | live-tools | code |
| `0x28173654` | framebuffer_index | data | Which framebuffer the render task paints next (frame = 0x285a3f50 + 0xbb800 * index) | dsp-meter, focus-view | Floor |
| `0x281737d8` | SCREEN0 | data | bit 0: home screen is the active one | look-a | code |
| `0x281739e0` | layer_list | data | Layer nodes; active node 0x281737d8 (handler 0x280b1741, data 0x28185254) owns the title bar and the bottom parameter panel | focus-view | Floor |
| `0x28175328` | EDIT_NODE | data | name editor (Rename and Save) layer node, +0 bit 0 shown | look-a | code |
| `0x28175340` | TUNER_NODE | data | tuner layer node | look-a | code |
| `0x28175358` | MODELS_NODE | data | model list layer node; +4 paint slot 0x2817535C (stock 0x280CB84D), +8 handler slot 0x28175360 (stock 0x280CBA0D), +12 view 0x28188EB8 | look-a | code |
| `0x28175370` | PRESETS_NODE | data | preset list node; paint slot 0x28175374 (stock 0x280D12B9), handler slot 0x28175378 (stock 0x280D1391), view 0x2818AD84 | look-a | code |
| `0x28175388` | COMMAND_NODE | data | Command Center node | look-a | code |
| `0x281753a0` | GEQ_NODE | data | Global EQ node | look-a | code |
| `0x281753b8` | SETTINGS_NODE | data | Global Settings node; paint slot 0x281753BC (stock 0x280C40B1), handler slot 0x281753C0 (stock 0x280C4131), view 0x2818884C | look-a | code |
| `0x28175908` | view_list | data | Registered views; only the home view node 0x28175310 active on the unit (pointer kept at 0x2818dbd8) | focus-view | Floor |
| `0x281759d0` | EVENT_LISTENER_LISTS | table | listener lists, 0x281759d0 + 8 x class | dsp-meter, screen-mirror, live-tools | code |
| `0x28175a08` | EVENT_LIST_MUTEX | data | the post's list mutex literal, reloaded by our trampolines' replay | dsp-meter, screen-mirror, live-tools | code |
| `0x28175ad0` | KEY_DOWN_BITS | data | key down bits logged by event_log | live-tools | Floor |
| `0x28178e6c` | WLOCK_OBJ | data | the lock object WLOCK/WUNLOCK pass (ldr r0,=0x28178e6c) | dsp-meter, look-a | code |
| `0x28185254` | LAYER_DATA | data | layer object used with 0x280b1740 | live-tools | code |
| `0x281852b4` | STATE60 | data | byte 1 in Action menu / move mode | look-a | code |
| `0x281852b6` | PAGE_BYTE | data | knob panel page from 0 | look-a | code |
| `0x28188754` | GEQ_RACK | data | Global EQ rack picture widget | look-a | code |
| `0x28188778` | TITLE_GEQ | data | TITLES[1]: Global EQ title text | look-a | code |
| `0x2818884c` | GS_VIEW | data | Global Settings view (0x66C bytes to the model list view) | look-a | code |
| `0x28188870` | GS_VERSION | data | GS version text: +0x14 height, +0x18 font style | look-a | code |
| `0x281888f0` | GS_TITLE | data | GS title text: +0x14 height, +0x18 font style | look-a | code |
| `0x28188948` | GS_PICTURES | data | GS six category pictures (0x24 apart) | look-a | code |
| `0x28188b10` | GS_LABELS | data | GS six category names (0x30 apart; +0x1C colour, 0xFFFFFF = chosen) | look-a | code |
| `0x28188eb8` | KEYS_VIEW | data | model list view: +0x43 focused column (0 categories, 1 types, 2 models, 3 split picker, 4 inputs, 5 outputs, 6 favorites), +0x47 first category shown, +0x49 first model … | live-tools, look-a | code |
| `0x28188edc` | KEYS_SLOT | data | model list key routine pointer (stock 0x280CB231) | look-a | code |
| `0x28188f9c` | MODEL_ARROWS | data | six scroll-arrow / mark pictures | look-a | code |
| `0x28189164` | CATEGORY_ICONS | data | eight category pictures 0x24 apart | look-a | code |
| `0x281893ec` | TYPE_ICONS | data | type pictures | look-a | code |
| `0x281897cc` | CATEGORIES | data | 8 text rows 0x30 apart: +0 string, +8 x, +0xC y, +0x18 style (1 = chosen/bold), +0x1C colour (0x666666 = no DSP room), +0x2A shown, +0x2C surface | look-a | code |
| `0x28189c14` | TYPES | data | 8 type text rows 0x30 apart (same layout as CATEGORIES) | look-a | code |
| `0x28189ff4` | MODELS | data | 8 model text rows 0x30 apart (same layout as CATEGORIES) | look-a | code |
| `0x2818a32c` | tempo_alt_flag | data | byte selecting the alternate record for IDs 15/16 |  | stock |
| `0x2818a380` | EDIT_VIEW | data | name editor view: +1 cursor, +0x28 key routine slot (stock 0x280CF791), +0x3C name's longest, +0x48 name (16), +0xB4+0x30k letter texts (16), +0x634+0x30k wheel texts … | look-a | code |
| `0x2818a3a8` | EDIT_KEYS_SLOT | data | name editor key routine pointer (EDIT_VIEW+0x28, stock 0x280CF791) | look-a | code |
| `0x2818a3dc` | TITLE_RENAME | data | TITLES[2]: Rename title | look-a | code |
| `0x2818ad84` | PRESETS_VIEW | data | preset list view: +0x59 chosen preset 0..127, +0x5C first shown, +0x6C column (0 setlists, 1 presets), +0x12E0 (stock routine adds it) | live-tools, look-a | code |
| `0x2818adac` | PKEYS_SLOT | data | preset list key routine pointer (stock 0x280D0F8D) | look-a | code |
| `0x2818adf4` | PL_ICONS | data | eight folder pictures | look-a | code |
| `0x2818b0ac` | SET_NUMBERS | data | 8 texts 0x30 apart (+0x18 style 1 bold = chosen); stock x 50 | look-a | code |
| `0x2818b39c` | PL_ARROW | data | setlist arrow | look-a | code |
| `0x2818b3e4` | PL_UP | data | preset list scroll arrow up | look-a | code |
| `0x2818b408` | PL_DOWN | data | preset list scroll arrow down | look-a | code |
| `0x2818b6f0` | SET_ROWS | data | 8 texts 0x30 apart; stock x 77 | look-a | code |
| `0x2818ba20` | PRESET_NUMBERS | data | 8 texts 0x30 apart; stock x 350 | look-a | code |
| `0x2818bdb8` | PRESET_ROWS | data | 8 texts 0x30 apart; stock x 414 | look-a | code |
| `0x2818c0e0` | PL_LINE | data | upright line rect between setlists and presets (stock x 333, y 0, 1x350) | look-a | code |
| `0x2818c104` | slot_model | data | UI slot model (getter 0x280928a4): category byte at +0x4d + 16 path + slot | dsp-meter | code |
| `0x2818c21c` | HOME_VIEW | data | home view object: +0 u32 1 while shown; widgets to +0x16C0 (HOME_SIZE) are the signal chain; title widgets from +0x16C0; block 0x1A00 B; +0x64+0x4C0*path+0x4C*slot block … | dsp-meter, focus-view, live-tools, look-a | code |
| `0x2818c248` | HOME_KEYS_SLOT | data | home view's key routine pointer (stock 0x280D5215) | look-a | code |
| `0x2818dbd8` | NODE_PTR | data | holds the home view's layer node pointer ({flags, paint, show/hide handler, view}); node must be 0x28100000..0x28200000, 4-aligned | look-a | code |
| `0x2818deae` | SNAP_NAMES | table | snapshot names, stride 0x2D4 | look-a | code |
| `0x2818f2b3` | SNAP_NOW | data | current snapshot 0..7 | look-a | code |
| `0x2818f73c` | VIEW_DATA_2 | data | view object for handler 0x280dfc6c | live-tools | code |
| `0x28195684` | midi_clock_bpm_ring | data | Clock BPM ring; signal list 0x28195640; Receive MIDI Clock (setting 13) copied to byte 0x28188e98 |  | code |
| `0x2819737c` | TITLE_COMMAND | data | TITLES[0]: Command Center title | look-a | code |
| `0x281973ac` | COMMAND_ICONS | data | Command Center's 24 pictures 0x24 apart, image ids 347..356 (chosen = even) | look-a | code |
| `0x281b8900` | PANEL_LO | data | knob panel's widgets 0x281B8900..0x281B97C0 (PANEL_HI) | look-a | code |
| `0x281b8914` | TOP_RECTS | data | panel top line + page marker (2 rect widgets 0x1C apart); stock y 350 | look-a | code |
| `0x281b8930` | MARKER | data | page marker rect: +4 x, +0xC width (= 800 / pages) | look-a | code |
| `0x281b899c` | TITLE_PICTURES | data | 4 image widgets 0x24 apart (title row; +0x20 surface) | look-a | code |
| `0x281b8acc` | TITLE_TEXTS | data | 3 text widgets 0x30 apart (stock y 359); the panel row has 9 texts from here | look-a | code |
| `0x281b8b5c` | NAMES | data | six knob name texts 0x30 apart (y 457) | look-a | code |
| `0x281b8e28` | BUTTONS | data | six 128x85 button pictures 0x24 apart | look-a | code |
| `0x281b8ff0` | VALUES | data | six value texts 0x30 apart (stock y 398) | look-a | code |
| `0x281b9200` | SLIDERS | data | six sliders 0x5C apart (stock y 425): +4 y, +0x1C colour 24-bit, +0x30 value float 0..1, +0x3D shown, +0x58 surface | look-a | code |
| `0x281b9518` | METER_SCALE | data | the panel level meter's scale picture | look-a | code |
| `0x281b9630` | PANEL_SLIDERS_2 | data | 3 more sliders 0x5C apart (panel row) | look-a | code |
| `0x281c927c` | EDITOR_CMD_TABLE | table | editor command table (Floor registers 112) | live-tools, screen-mirror, unbound-info | Floor |
| `0x281c98c4` | CMD_0x50_CHECK_PTR | data | 0x50's params-check pointer, replaced by live_bulk | live-tools | Floor |
| `0x281db590` | fs_object | data | file-system object used by the Globals reader |  | stock |
| `0x281ee64c` | stored_preset_index | data | The stored preset the firmware is on; fe_stored indexes the scene table with it. | focus-view | code |
| `0x282c574c` | boot_state | data | boot state word (0x100 after an install) |  | code |
| `0x284c8758` | TABLE1_REVMAP | data | Reverse map filled from Table 1 at boot, 833 x 4 B | nam-core | code |
| `0x284e5758` | DSP_MODEL | data | pointer to the DSP model; blocks at m + i*0x54 + 0x14 (handle); nodes at *(m+0x5060) + h*4 + 0x24; node +5 = 1 active, +0x44 cost | dsp-meter, look-a | code |
| `0x284e6660` | TYPE_BITS | table | 19 words per DSP: bit per type with DSP room | look-a | code |
| `0x284e66fc` | settings_store_a | table | Floor store A, IDs 150..164, 0x2c-byte records, type +4, value +8 |  | stock |
| `0x284e6990` | settings_store_b | table | Floor store B, IDs 190..203, 0x2c-byte records |  | stock |
| `0x284e6998` | GEQ_VALUES | table | Global EQ values: ids 0xBE..0xC9 (+0xCB on), 0x2C B each, float at +8 (GEQ_VALUES + 0x2C*k, k 0..13) | look-a | code |
| `0x284e6bf8` | settings_store_c | table | Floor store C, IDs 250..381, 40-byte records, type +8, value +0xc |  | stock |
| `0x284e8098` | settings_mutex | data | settings mutex (RAM) |  | stock |
| `0x284e80ac` | SETTINGS_STORE | table | Global Settings main store: 40 B per id, value at +0xC (Look A reads 118/119 here) | dsp-meter, look-a, pr-38, pr-39 | code |
| `0x284e8ad4` | SETTING_65_RECORD | data | GET_VALUE record of setting 65 Tap Tempo Pitch (related fact, read by stock 0x28148154) | clk-stop | Floor |
| `0x284e9648` | settings_tempo_alt | data | alternate record for IDs 15/16 |  | stock |
| `0x285a3210` | EMMC_READ_BUF | data | eMMC read buffer just past segment 2's .bss | focus-view | stock |
| `0x285a3f50` | FB0 | data | frame buffer 0: 800 x 480 u16 RGB555, 0xBB800 B | dsp-meter, focus-view, look-a, screen-mirror | code |
| `0x2865f750` | FB1 | data | frame buffer 1 = FB0 + 0xBB800 (ends 0x2871AF50) | dsp-meter, focus-view, look-a, screen-mirror | code |
| `0x2971d7e4` | TUNER_RECTS | data | tuner bars: 20 rect widgets 0x1C apart (+0 colour, +4 x, +8 bottom y, +0xC w, +0x10 h, +0x14 anchor); stock heap | look-a | code |
| `0x40008000` | lcd_controller | register | LPC43xx LCD controller; CTRL reads 0x10929 on the unit | screen-mirror | Floor |
| `0x40008010` | LCD_UPBASE | register | LPC43xx LCD controller: frame on screen | screen-mirror | Floor |
| `0x40008018` | LCD_CTRL | register | LCD control register | screen-mirror | Floor |
| `0x61343a` | prim_0x822_init | function | SHARC handlers of primitive 0x822: init 0x61343a, f3 0x61349e, ctrl 0x613387 (dm 0x91 / pm 0xd); reused by the NAM registry record | nam-core | code |
| `0xC3B9B` | dsp_idle_word | data | Floor DSP idle word (Stomp DM 0xC2FD5); code sites in Entry 2 bytes 0x1f322 and 0x27fda; base ~21.7% (DSP A) / ~19.9% (DSP B); 1,525 cycles a % (100% ~152.5K); goes … | nam-core | Floor |
<!-- END TABLE -->
