# TODO — live Workbench over USB (resume here)

Working notes for the uncommitted live-editor work. Read this first, then `AGENTS.md` (the live session is described
under "How the app fits together") and `docs/README-MACOS.md` ("The live Workbench over USB").

## Why this exists

The Electron app used to serve `workbench_demo.py`, an in-memory demo with no USB code, so a connected Helix Floor was
never detected (the only live feature, `Live HX Edit NAM…`, is arm64-only and never made the Workbench live — this
machine is an Intel Mac, MacBookPro16,4). Decision taken: **make the Workbench a real live editor over USB**, writing
only the unit's edit buffer (never its stored presets).

## What is done (committed in 850e0f3)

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

## Resumed 2026-12-24 (committed on top of 850e0f3)

- **1. Banner names the unit** — done: `LiveSession.model` from the link's product id (`PRODUCTS`), included in
  `device_status()`; the page's `status.model || 'Helix'` now reads `Helix Floor`.
- **2. Snapshots** — done: `helix_blob` reads/writes the current snapshot (section 10 key 6), each snapshot's value rows
  (key 2) through the section 4 parameter records, its on/off rows (key 3, 40 of them, DSP 0 then DSP 1), renames, and
  `apply_snapshot` recalls a snapshot into the grid. `floor_live` handles `snapshot`, `snapValue` (values and `@enabled`,
  the selected block only) and snapshot `rename`; a normal edit also keeps the current snapshot's record in step; the
  state's snapshot index now comes from the blob. Verified on the Floor: recall 0→1→0 round trips.
- **3. Routing ends** — done: `endpoint` (inputA/B, outputA/B route words), `route` (lane B's own input/output ↔ the
  split/mixer), `splitType`, `moveSplit`. The topology word is now derived from the split's and mixer's body key 18
  (and lane B blocks), not only from blocks. Adding/moving a block onto lane B opens the split and mixer round it (or
  widens the existing ones); removing/moving the last lane B block collapses back to `A`. Verified on the Floor.

- **5. Captures and IR slots (minimal)** — done: the live session no longer seeds the demo library (`_seed_library`
  returns {}), its library view has an empty row list plus a problem line ("The live Workbench does not read the unit’s
  NAM captures or IR slots yet."), and the `library` ask answers with that same notice (`capture`/`ir` already said
  "not available in the live session yet"). Reading the unit's IR store over 0x0B/0x0C (`nam_inventory.py`) is still
  future work.
- **6. Hardware-side sync** — done: `device_status()` (the page polls `/api/live` every 5 s) calls `_poll_unit`: it
  reads 0x17 + 0x16, and adopts the unit's state when the setlist/preset/name changed (clearing undo/redo), or when
  the edit buffer differs from what the session shows (a knob moved on the unit, or the unit normalized our write).
  A USB error becomes `{'live': False, 'error': …}` so the banner says NOT CONNECTED. Verified on the Floor: a preset
  switch 0→1 was adopted, and a direct edit-buffer edit (FcLow 435 → 0.123) showed in the state after `device_status()`.
  **Found on the way**: the unit drops its MessagePort streams after ~4 s without a heartbeat, and the old code only
  sent heartbeats while some request was polling — after 5 s idle the first `/api/live` poll timed out and the banner
  said NOT CONNECTED. Fix: `Port.lock` (all port I/O, the stream frame + sequence number included), `Port.
  start_heartbeat()/stop_heartbeat()` (a small daemon thread calls `poll(50)` every 0.4 s), started by `LiveSession`
  (not by `Editor` itself, so the floor_usb tests stay deterministic) and stopped by `LiveSession.close()` /
  `Editor.close()`. `test_the_port_heartbeat_keeps_the_streams_alive` covers it. Idle 5 s on the Floor now stays LIVE.
- **7. Electron window check** — done in a checkout: `npx electron . --remote-debugging-port=9222` (CUA had no
  Accessibility/Screen Recording permission; the page was read through CDP instead). Banner:
  `LIVE · Helix Floor · setlist 1 preset 1 · US Double Nrm`; state 20 blocks, topology A/A, snapshot 0, 8 snapshots,
  captures/IRs 0. `ask('set', …FcLow 400…)` on the page → state 400, banner `· edited`, `/api/live` live:true
  modified:true. The menu's reload expression (chrome.webview.postMessage `{"name":"reload"}`) → undoAt 1→0 and the
  state re-read (the edited block0 still FcLow 400). After closing the app a direct 0x16 read showed FcLow 400,
  modified:true; then loaded preset 0 to restore (US Double Nrm, modified:false).

Tests: the four live files now 66 pass; full pytest 1202 passed, 8 failed (the known baseline), 49 skipped; `npm test`
43 pass. Docs updated (`docs/README-MACOS.md`, `docs/CHANGES.md`).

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
  `lib/helix-lt-nam/tools/hx_ctl.py` (Stomp-oriented, same "l6-helix" format).
- The unit is on preset setlist 0 / preset 0 (`US Double Nrm`); preset load does not write flash, and `0x15` only
  changes the edit buffer.

## Open items (in the order I would take them)

1. **Save to the unit** — `save` still answers with a notice ("not available in the live session yet"). Lead found
   2026-12-24 in the community Helix protocol projects: opcode **71 (0x47) SAVE_PRESET** with
   `{107: setlist, 108: preset, 109: name + NUL}` on the same data/editor channel (the 0x14–0x17 opcodes there match
   ours exactly): `openhx/docs/protocol/presets/edit.md` and `tonepush/crates/hx-proto/src/rpc.rs` (tonepush's
   hx-usb supports the Helix Floor 3.80; openhx's doc itself says validated on HX Stomp only). **Not sent to this
   Floor** — it is a flash write. Before doing it: an explicit confirmation in the page (the Save button / Ctrl+S
   calls `ask('save')` with no dialog today), a ~750 ms settle after the reply (tonepush's `settle_flash`), and a
   test that never sends it. If the command is wrong, do not guess on the unit.
2. **Commit** — done (the commit that carries this TODO). The companion toolkits are in `lib/` (they had been
   renamed to `lib_backup`; restored to the path the app and bundler look in).

## Notes for tomorrow's self

- The live goal record was lost when the session was interrupted (`goal: null`); re-create it if goal mode is wanted.
- Scratch probes from today are in `/tmp/hxprobe` (outside the repo) and will be gone; everything needed is in the
  "How to resume" commands above.
- Guard tests pin exact snippets in `workbench_demo.py`, the C# sources and the pages — read the matching
  `backend/tests/test_workbench*.py` file before rewriting a block they cover.
- Tests never touch the player's data (`backend/tests/conftest.py` isolates `LOCALAPPDATA` and `HX_EDIT_NAM_*`); the
  new tests use a fake link/editor, so no hardware is needed for pytest.
- **The unit normalizes some 0x15 writes** — always read the edit buffer back when verifying. Found 2026-12-24:
  - topology is the split's / mixer's body key **18** (True = the node is there), combined with whether lane B has
    blocks: `SABJ`, `SAB`, `ABJ`, `AB`, else `A`;
  - removing the split (own input) or mixer (own output) only sticks when lane B has a route: the unit restores the
    node when `inputB`/`outputB` is 0 (inputB 0 is accepted only when path 1 feeds path 2: path 1 always; path 2 when
    path 1's output A is 2, 3 or 4). `route` therefore copies inputA's/outputA's route into a zero lane B route (or
    uses 1 = Multi); this matches the presets on the unit (e.g. Stereo Mixer: inB 11, outB 1);
  - a present split at gap 0 is normalized to **1** (even with a lane B block at place 0); `route` puts a returning
    split at 1 and `moveSplit` refuses 0 for the split. When lane B opens at place 0, `_lane_b_ready` uses split 1 and
    join 2. `moveSplit`'s demo-style straddle rule is slightly stricter than the unit in that edge case;
  - after an accepted write the unit can renumber things (it rewrote a preset's section 3 names once); read back.
