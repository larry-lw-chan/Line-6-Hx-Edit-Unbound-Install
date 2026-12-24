# Switching real-gear names on the unit (design note)

Status: design only. Nothing here is built. This note covers how the names could become a setting on the Floor
instead of a build choice, and what that collides with.

## Today

The names are fixed when the firmware is built ([CUSTOM_NAMES.md](CUSTOM_NAMES.md)).

- The builder's "Show real-gear names" box sets `NAM_NAMES` to `helix-floor/names/real_names.csv` (533 models).
- `stage_main.rename` writes each name into the main program's image in two places:
  - the Table 2 short name: 16 bytes per row, at the table `0x280E027C` points to (the add-block catalog);
  - the browser list item: 26 bytes per item, through the lists at `0x28134220` / `0x28134350` (a block in a path).
- Model ids, presets and code do not change. Only the text does.
- The editor learns which names a build has from the identify query: `"real"` in `feat` (`unbound_info.py`). HX Edit
  Unbound shows a names mismatch when its own setting differs, and the only fix is another build and flash.

## Proposal

An Unbound setting, "Model names: Helix / Real", that swaps the text at run time.

1. **Where the names live.** About 22 KB of text (533 × (16 + 26) bytes). That is too big for the code caves. Keep
   them on the eMMC as a names pack: a small header (magic, count, CRC) and rows of (name index, short name, item name),
   written by the PC like the picture store (`floor_emmc.py`, writes allowed from `0x400000`). A free spot would be
   picked the way the manifest's was (see PICTURE_STORE.md "Areas"). It can be loaded into free SDRAM at boot.
2. **Swapping.** Both tables are in the main program's RAM image (`0x28...`), so they can be rewritten at run time.
   - Before the first swap, save the stock names (same rows, about the same size) so "Helix" can come back without a
     restart.
   - Swap both tables together, between screen paints (on the UI task), so a list never shows half of each.
   - The new names show at the next redraw. Screens already drawn may keep the old text until they redraw; a restart
     always shows the new names.
3. **Cost labels** (`NAM_COST_LABELS`, experimental) append to the same fields. A swap must re-apply them, or the
   setting and the labels must not be used together.
4. **HX Edit.** The editor could flip the setting over its link (a 0x4f-style command, or #38's settings channel), so
   the names mismatch becomes one click instead of a rebuild. The identify reply's `"real"` should then follow the
   setting at run time, not the build flag. That is a change to `ui_table` (now a fixed table written by the build),
   so bump `ver` when it lands.
5. **Rights.** The names list stays a separate pack the user installs. The firmware ships only the mechanism, as today
   (see `NOTICE`).

## Where the setting goes: headnoodle's settings framework (PR #38)

PR #38 adds an "Unbound" settings page with spare setting ids (its `POOL`, claimed ids in `IDS`). A "Model names"
choice fits there: one id, two values, applied on change and at boot. It conflicts with Look A (`look_panel.py`, `auto/look_panel_live.py`, `m4/look_boot.c`,
`docs/look-a/`) in these places, which have to be settled before either lands on top of the other:

| Where | Look A | PR #38 | To settle |
|---|---|---|---|
| Spare setting ids 118, 119 | Grid and Keyboard settings | in `POOL`, not claimed in `IDS` | #38 should claim them (or Look A move) so the pool never hands them out twice |
| Global Settings page | redrawn as six wide cards (`lp_gs` / `lp_settings`, `CATEGORY` widgets); replaces the show/hide handler pointer at `0x281753C0` (stock `0x280C4131`) | a 4 × 2 grid with a 7th "Unbound" cell; hooks at `0x280C3F2C`, `0x280C4128`, `0x280C41F0`, `0x280C4420`, `0x280C2D54` | one owner of the page; Look A would need a 7th card for "Unbound" |
| Value-text hook `0x280941C0` | chains through `TEXT_LITERAL` | `fs_text` | one hook that calls the others in a fixed order (with the DSP meter's trampoline, which is there today) |
| Preferences page 2 slots | Grid / Keyboard at `SLOT_AT` `0x280C3EA0` | moves the meter's two settings out of those slots | agree which settings own the slots |
| The meter's settings | `SETTINGS_BYTES_AT` reads them at their current ids | renumbers them to 74 / 122 | Look A reads the new ids |

Order of work: settle the table above in #38 (or a follow-up), then add the names pack writer (`floor_look.py` or its own
tool, like the pictures) and the swap module, then make identify's `"real"` follow the setting.
