# TODO — live Workbench over USB (resume here)

Working notes for the uncommitted live-editor work. Read this first, then `AGENTS.md` (the live session is described
under "How the app fits together") and `docs/README-MACOS.md` ("The live Workbench over USB").

## Why this exists

The Electron app used to serve `workbench_demo.py`, an in-memory demo with no USB code, so a connected Helix Floor was
never detected (the only live feature, `Live HX Edit NAM…`, is arm64-only and never made the Workbench live — this
machine is an Intel Mac, MacBookPro16,4). Decision taken: **make the Workbench a real live editor over USB**, writing
only the unit's edit buffer (never its stored presets).

## What is done (uncommitted, in the working tree)

| File | State |
|---|---|
| `backend/src/floor_usb.py` (556 lines, new) | USB link (pyusb + HX Edit's own `libusb-1.0.0.dylib`), Line 6 MessagePort streams (SYN/DATA/WIN/heartbeat/FIN, editor + librarian + notify ports with routing), `Channel.request`, `Editor`: `0x14` load preset, `0x15` set / `0x16` get edit buffer, `0x17` current preset, `0x4f` HX Unbound identify, librarian `0x01` preset names. Reports a busy interface as "close HX Edit" |
| `backend/src/helix_blob.py` (249, new) | "l6-helix" edit-buffer blob: decode/encode + offset table (untouched sections copied byte for byte), two DSP grids of 20 entries, blocks (model/kind/enabled/values), snapshots, tempo |
| `backend/src/floor_live.py` (691, new) | `LiveSession(DemoSession)`: page state built from the edit buffer; asks written back with `0x15`. Model ids from `res/Helix.sym` (index = id) + the NAM blocks the firmware's `0x4f` reply declares |
| `backend/src/workbench_demo.py` | `--live` serves `LiveSession` (falls back to the demo with `live_error` when no unit answers or HX Edit holds the link), live page + banner, `/api/live` |
| `frontend/src/main.js`, `frontend/src/menu.js` | app starts the backend with `--live`; **File → Reload From Helix Floor** |
| `backend/src/build-windows.py` | packs the three new modules |
| `backend/tests/test_floor_usb.py`, `test_helix_blob.py`, `test_floor_live.py`, `test_workbench_live.py` (new) | 48 tests, all pass |
| `AGENTS.md`, `docs/CHANGES.md`, `docs/README-MACOS.md`, `frontend/README.md` | document the live session, what it can do, what is still a notice |

Cleanup already done: a duplicated ~208-line block that an interrupted run had appended to `floor_usb.py` was removed
(the second copy was shadowing the first; `Editor.close` was the stale one).

## Verified against the real unit (Intel Mac, Helix Floor on USB, HX Edit closed)

- interface 0 claimed; editor service handshake; `0x17` → `US Double Nrm`, setlist 0 preset 0, not modified.
- `0x16` → 7440-byte edit buffer; live `/api/boot` state has all 20 blocks (`HD2_AmpUSDoubleNrm`, `HD2_ReverbHxSpring`,
  …), snapshots, tempo; `/api/live` → `{"live": true, "name": "US Double Nrm", …}`.
- `select` and `reload` round trip; `0x14` load preset switches 0 → 1 (`Essex A30`) → 0 in ~2.5 s each, no timeouts.
- An edit-buffer write (`0x15`) was pushed and read back (blob 7440 → 7459 bytes).

Not yet verified: the Electron window itself (only the headless live server + its page/API were exercised).

## How to resume

```bash
# the app, live when HX Edit is closed (HX Edit holds the same USB interface)
cd frontend && npm start

# the live backend by itself (bundled runtime has pyusb; .venv does not)
cd backend/src && ../../frontend/vendor/backend/runtime/bin/python3.13 workbench_demo.py \
    --live --port 8807 --resources "/Applications/Line6/HX Edit.app/Contents/Resources"
#   page:     http://127.0.0.1:8807/            (and /focus)
#   status:   GET  /api/live
#   boot:     GET  /api/boot
#   asks:     POST /api/action   {"name": "select", "value": {"dsp": 0, "id": "block4"}}
#                                {"name": "set", "value": {"dsp": 0, "id": "block4", "key": "Drive", "value": 0.5}}
#                                {"name": "reload"} / {"name": "preset", "value": {"setlist": 0, "number": 1}}
```

```bash
# tests
.venv/bin/python -m pytest backend/tests/test_floor_usb.py backend/tests/test_helix_blob.py \
    backend/tests/test_floor_live.py backend/tests/test_workbench_live.py -q     # 48 pass
.venv/bin/python -m pytest -q --tb=no        # 1183 passed, 9 failed (pre-existing), 49 skipped
cd frontend && npm test                      # 43 pass
```

The 9 failures are the known baseline, not ours: `test_device_connection_watch.py` (1), `test_nam_modes.py` (3),
`test_reveal_polish.py` (3), `test_tone_import_pipeline.py` (1), `test_workbench_floor_send.py` (1).

## Hardware / protocol facts worth not re-learning

- Helix Floor: VID `0x0E41`, PID `0x4248` (Helix LT `0x424A`); interface 0, class `0xFF`, bulk IN `0x81` / OUT `0x01`,
  MTU 512. libusb: `/Applications/Line6/HX Edit.app/Contents/MacOS/libusb-1.0.0.dylib` (universal).
- **HX Edit must be closed**: it holds interface 0, `claim_interface` then fails with "Access denied" (that is what
  `--live` reports as the fallback reason).
- Streams: editor `0x1000↔0x03ED` mode 2 svc 6, librarian `0x1001↔0x03EF` mode 3 svc 2, notify `0x1002↔0x03F0`
  mode 5 svc 4. Messages `{u16 1, u16 svc, u32 len}` + MessagePack `{0x66 seq, 0x64 cmd, 0x65 params}`.
- The notify stream must be read (drained) after `0x14`/`0x15`; unread it piles up in the unit and hangs it (~31
  writes). `Editor._settle` does this.
- `0x14` takes ~2.5 s to switch; do not shorten `load_preset`'s timeout.
- `res/Helix.sym` is the model-id table (id = position); the reference for the blob layout is
  `lib_backup/helix-lt-nam/tools/hx_ctl.py` (Stomp-oriented, same "l6-helix" format).
- The unit is on preset setlist 0 / preset 0 (`US Double Nrm`); preset load does not write flash, and `0x15` only
  changes the edit buffer.

## Open items (in the order I would take them)

1. **Banner names the unit** — `floor_live.LiveSession.device_status()` returns no `model`, and the page's script reads
   `status.model || 'Helix'`. `floor_usb.detect()`/`devices()` already know the product name ("Helix Floor" / "Helix
   LT"); carry it into `LiveSession` and add it to `device_status()` so the banner matches what `docs/README-MACOS.md`
   promises (`LIVE · Helix Floor · setlist 1 preset 1 · US Double Nrm`).
2. **Snapshots** — `snapshot`, `snapValue` and the snapshot names in the blob (`_device_snapshots` reads them back
   only); needs the blob's snapshot value sections located the way `hx_ctl.py` writes values, and a guard test.
3. **Routing ends** — `endpoint`, `route`, `splitType`, `moveSplit` (`@input`/`@output` route words, the split/join
   models). `_route_input`/`_route_output` already read them out; writing them back is the missing half.
4. **Save to the unit** — `save` currently answers with a notice ("not available in the live session yet"). It needs
   HX Edit's own save command; it writes flash, so it wants an explicit confirmation in the page and a test that never
   sends it.
5. **Captures and IR slots** — `capture`, `ir`, `library` asks: the live session has no capture slots in its state yet
   (the demo seeds sample entries). Needs reading the unit's IR store over `0x0B`/`0x0C` (see `nam_inventory.py`) or
   at least reporting none.
6. **Hardware-side changes** — the session re-reads the edit buffer on `reload` only; polling `/api/live` every 5 s
   shows `modified` but a preset switched on the Floor's own footswitches/knobs is not picked up. Consider reading
   `0x17` on a timer and re-syncing.
7. **Electron window check** — launch `npm start` with the Floor connected and HX Edit closed, confirm the banner, a
   knob edit that the Floor audibly follows, and **File → Reload From Helix Floor**.
8. **Commit** — nothing is committed yet. Review `git status` (the pre-existing untracked `lib_backup/` is not ours;
   `lib/` shows as deleted and was already so before this work) and commit the live session with its tests and docs.

## Notes for tomorrow's self

- The live goal record was lost when the session was interrupted (`goal: null`); re-create it if goal mode is wanted.
- Scratch probes from today are in `/tmp/hxprobe` (outside the repo) and will be gone; everything needed is in the
  "How to resume" commands above.
- Guard tests pin exact snippets in `workbench_demo.py`, the C# sources and the pages — read the matching
  `backend/tests/test_workbench*.py` file before rewriting a block they cover.
- Tests never touch the player's data (`backend/tests/conftest.py` isolates `LOCALAPPDATA` and `HX_EDIT_NAM_*`); the
  new tests use a fake link/editor, so no hardware is needed for pytest.
