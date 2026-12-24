# Floor editor workflow reconciliation

> **Legacy document.** This workflow and its test status belong to the previous script-based Windows app. Windows now
> runs the Electron app: see [README-WINDOWS.md](README-WINDOWS.md).

Owner decision: November 12, 2026. Maintain **Suddl3/hx-edit-unbound** (named hx-edit-nam until November 16) as the editor
companion to **Suddl3/hx-unbound-floor**. Review and selectively integrate useful
upstream work; contribute separable fixes upstream later. Nothing in this
decision authorizes publishing the current changes or changing firmware.

Branch: `main` (developed as `floor-navigation`), based on upstream
`97d2783d28f4aeb95a326cf815127570cf58e1c7` (v0.6.0). `origin` is
`Suddl3/hx-edit-unbound`; `upstream` is `andreidevs/hx-edit-nam` (credit; no longer a GitHub fork). The older public
preview is the `floor` branch; this branch is the newer navigation work. See
[FLOOR-SETUP.md](FLOOR-SETUP.md) to run it and [PRODUCT-VISION.md](PRODUCT-VISION.md)
for the complete product scope. This document is the workflow contract.

## Status, November 26

Run on one Helix Floor with HX Unbound Floor firmware (NAM A2 Lite), Windows 11, on a spare preset, nothing saved:

- All four layouts, switching between them, and Focus Mode on and off.
- The block picker: a click lines up, a double-click replaces (picker, Classic+ list, input chooser), "+" adds on one click; Undo and Redo, also over several previews in a row; snapshots.
- TONE3000: a preview on the only NAM block; the "Plays on" choice with two NAM blocks; moving a playing preview to another block; knob edits on another block while it plays; the popped-out window with the banner (Back to TONE3000, Stop); closing the window or changing preset ends the preview and gives the block its capture back; Load on Floor into a free slot.
- The NAM library: Preview on a NAM block, clearing a Floor slot, deleting a capture from this PC.
- Level presets: a scan of one preset (not applied).
- Start-up: no HX Edit screen before the Workbench; title and icon "HX Edit Unbound".
- A fresh install from GitHub with `setup.ps1` and `start.ps1`, with its own empty settings: the Workbench with the 3D art at first launch, and TONE3000 opening.

Not tested: stock Floor firmware, the NAM Pedal firmware (NAM Pedal blocks are covered by tests only), Windows 10, other Helix units, a PC without Python or Git (the messages were read, not seen).

Known limits: start-up takes about 8 seconds, as HX Edit's own does once the Floor is connected. Loading a full library capture onto a NAM Pedal block switches it to the full NAM block without checking DSP room first.

Known issue (v0.7.1): a new or swapped NAM A2 Lite block is judged at the firmware's declared cost, 36 of 75 units (48% of a DSP), as HX Edit judges it, even though a capture really uses about 36%. So a NAM block can be refused on a DSP that looks like it has room. The editor now marks those captures as full and says how much room is needed and how much is free. The figure comes from the firmware: firmware from the [HX Unbound Floor builder](https://suddl3.github.io/hx-unbound-floor/) declares 3250 (43% of a DSP), and the editor follows what the Floor declares, so on that firmware a capture that fits is accepted.

## How Classic differs from stock HX Edit

In Classic, some of HX Edit's own controls work differently from stock HX Edit. None of this changes your presets or the Floor until you act, and every change on the chain can be undone with Undo.

**Every launch**

- **The IR list drags differently.** Drop a slot on the middle of a block to replace that block (stock HX Edit only inserts). Drop on a block's edge to insert beside it, as before. The block that would be replaced dims while you hover, and blocks slide aside a little faster.
- **NAM slots become NAM blocks.** A NAM capture slot dragged or double-clicked from the IR list makes a NAM block on that slot, not an IR block. NAM slots show in violet in the IR list (switch this off in Classic's UNBOUND menu).
- **Drag captures onto the chain** from the NAM tab or the library window. On a NAM block, it changes the capture. On an empty cell or another block, that cell becomes a NAM block.
- **A NAM block is only added where the DSP has room.** Drag a capture over a DSP that cannot fit another NAM block and its picture goes grey with a red outline and "Not enough DSP room here". A drop there changes nothing, and the DSP meter says which DSP is full.
- **Clearing an IR slot asks first** when presets you have opened still use it.
- **The window keeps its size and place** when the Floor reconnects.

**In the block picker**

- **One click selects; it does not change the block.** Double-click a model, or press Enter, to put it on the block. The Up and Down arrows only move the selection. In stock HX Edit, every click and arrow press changes the block.
- **The model the block is playing is shown in yellow.** Click away, or select another block, and the selection goes back to it.
- **Drag any model from the picker onto the chain.** Drop it on a block to replace it, on an empty cell to add it, or between blocks to insert it.
- **NAM categories** (NAM Amp, NAM Amp + cab, NAM Cab, NAM Pedal, NAM Other) list your captures, and Amp > NAM is removed. Amp and Preamp gain an All / Guitar / Bass filter.
- **A padlock on the Model control** keeps a NAM block on its capture. Click it to unlock.


## Status, November 14

Added on this branch since November 13, each checked on one Helix Floor:

- **Capture icons.** 108 angled product pictures (no logos or text), picked from a capture's
  name, with a stable generic per category when nothing matches. Shown in the NAM tab, the
  expanded library and, with `--nam-category`, the NAM model lists. All 30 of the test Floor's
  captures matched as expected; 48/48 cases in the matcher check.
- **Change icon…** in the expanded library: choose any of the 108, Automatic, or **Upload icon…**
  (PNG, JPEG, WebP, GIF or BMP, shrunk to 128 px and kept with the library). Your uploads appear
  under "Your icons"; their × asks first, naming the captures that use one, which go back to
  Automatic. Checked in a headless browser with awkward files (wide/tall/tiny, animated GIF, a
  text file named .png, SVG, 26 MB): 27/27. The Windows file dialog itself was not driven on screen.
- **NAM tab.** Readable names when the pane is narrow, dates as 11/9/26, and Expand always opens
  the library.
- **DSP meter** right of the toolbar, by the tempo: "DSP 1 27/75" with a bar (green, yellow from
  60 %, red above 90 %), or "DSP1 36%" coloured text where bars do not fit, hidden when even that
  does not fit. The figures are the Floor's own: HX Edit's unused dspLoad code asks the device;
  shown less the Floor's 15 % base, of the 75 blocks may use (the same as the Floor's on-screen
  meter). Declared block costs, not measured load. Checked: preset edits (36 → 44.5 → 47.8 → 71.9
  and back), 3,274 requests at 20× the meter's rate during edits with no errors, window sizes
  (maximized, 1700, 1440, 1380 px, minimize and restore), and the Floor switched off (hidden) and
  on again (back).
- **Window kept across reconnects.** HX Edit used to take a maximized window out of maximize when
  the Floor reconnected. Now a reconnect leaves the window as it is: maximized, a custom size and
  position, or minimized (without popping up or taking focus). Checked with smart-plug power
  cycles of the Floor; startup is unchanged.
- **Favorites are HX Edit's own.** The library keeps no stars of its own. A NAM block saved with
  HX Edit's star (block editor) goes into HX Edit's Favorites, which live on the Floor, and
  brings back its capture: checked on the Floor (a favorite saved on 127 Deluxe Reverb added a
  NAM block on 127). A favorite keeps the IR slot number, so it follows the slot, not the capture.
- **A NAM favorite looks like its capture.** Save As Favorite suggests the capture's name
  (16 characters, without the hidden spaces that tag the NAM rows; those used to end up in the
  name). A favorite whose slot is known shows its capture's category picture in the favorites
  lists (block picker, sidebar, Save dialog, including its new entry: NAM Amp + cab for an
  amp-and-cab capture, and so on) and the capture's own picture in the picker's grid view. HX Edit
  re-reads its favorites from the Floor on every save and whenever the Save dialog opens, and
  points each NAM favorite at NAM Other then; the editor corrects them in that reload, before any
  list is drawn. The look of each favorite is kept with the editor's memory, so it is right at
  launch, before the slot check.
- **A cleared capture takes its favorites with it.** When a NAM favorite is saved (or replaced,
  or renamed) here, the editor notes which slot it plays. Clearing or replacing that slot then
  deletes those favorites the way HX Edit's own Clear… does, without another question; the
  "used by presets" warning names them when it shows. Favorites saved before this, on another
  computer, or under a name used twice are left alone (the Floor does not tell the editor which
  slot a favorite plays). Checked on the Floor: a test favorite on a test slot went when the slot
  was cleared; the others stayed.
- **NAM Cab in the block picker.** Cab captures (set by hand to "Cab capture") have their own
  category; they used to land in NAM Other.
- **Guitar, bass or both.** Each capture is Guitar, Bass or Both. Automatic: Bass when the name
  says so (the word "bass", or SVT, Darkglass, B7K, Aguilar, Gallien-Krueger, Markbass; a Fender
  Bassman or Bassbreaker stays guitar); otherwise Guitar for amps and cabs and Both for pedals,
  studio gear and the rest. Change it in the library's Instrument column or the NAM tab's
  right-click menu (or Edit…). Filters: "All / Guitar / Bass" (Both captures show under each).
  In the block picker every NAM category, and HX Edit's own Amp and Preamp, have an All /
  Guitar / Bass dropdown (Preamp keeps its Mic side; Amp+Cab, which HX Edit builds from Amp,
  gets All and All+Legacy beside its Guitar/Bass and +Legacy sides, and remembers its side too). A category opens on All the first time,
  then on the side you last picked there, remembered between launches (`floor-memory.json`).
  Selecting a block opens its category on that remembered side when its capture or model is on
  it, otherwise on All. Checked on the Floor: first open on All, a side remembered across
  categories, stock Amp's All listing guitar and bass amps, NAM and stock amp blocks opening on
  their side (or All when the block's model is not on it). Known edge: right after launch, the
  block HX Edit already has selected keeps HX Edit's own side until another block is selected.
  The library window and NAM tab remember their filters, grid/list and sort between launches
  (`library-view.json`); search text and selection start empty.
- **Grid views.** The block picker's own grid view now shows each capture's picture (it showed
  the NAM rack for all of them), lists every capture when a NAM block is selected (it showed only
  NAM A2 Lite), and clicking a capture tile loads that capture (it loaded slot 1). The expanded
  library has its own grid view (⊞ by the filters): picture, name, IR slot and type per tile.
- **Warning before clearing a slot other presets use.** Each preset opened or saved in this editor
  is recorded with the IR slots it uses (`floor-memory.json`, read from the preset HX Edit loaded;
  nothing is sent to the Floor). Clear (IR tab or NAM tab) then lists the opened presets that use
  a slot and asks first, with No as the default; Replace in the library window does the same.
  The current preset is still refused outright, as before. Presets never opened here are not
  known, and the warning says so. Remove in the library window now says the capture stays on the
  Floor. Checked on the Floor: presets 003, 012, 028 and 030 recorded (028 uses slot 16); the
  Clear and Replace dialogs themselves were not run on the Floor, since a wrong step there would
  delete a capture.
- **Slot numbers right after connecting** (see "Remembered slots show as soon as the Floor
  connects" below).

The offline suite is 301 tests.

## Status, November 13

This source is the owner's Candidate63 test build. On one Helix Floor, each of
these has run at least once: preview and a second preview on the same block;
Close / End preview putting the original capture back; Use on Floor from the NAM
tab; Save to PC + Floor from the tone card; a preview replacing the content of
User IR 128; recovery of a preview left on a block when the editor was closed;
and a launch that reads no slots back because they were remembered.

The offline suite is 249 tests. It is not a substitute for the checks below.

### NAM categories in the block selector (opt-in, `--nam-category`)

An experiment added after Candidate63, off unless the launcher is given
`--nam-category`. With it:

- the block selector gains five categories after Looper (NAM Amp, NAM Amp + cab,
  NAM Cab, NAM Pedal, NAM Other), under a thin line; Amp > NAM is removed;
- each lists the NAM A2 Lite block and the captures of that type that are on the
  Floor; picking a capture sets the block to it;
- the block in the signal path shows the icon of its capture's type;
- the open list follows the selected block: it shows the block's own category with
  its capture highlighted, and refills when the startup slot check finishes, a block
  is added or selected, or a capture's type is changed in the NAM tab;
- **Model lock:** a padlock left of the Model value. A NAM block from a preset, or
  one whose capture was picked from a NAM category, is locked: the Model control
  ignores clicks, drags and the mouse wheel. Click the padlock to unlock (and again
  to lock). A plain NAM A2 Lite block picked from its own row starts unlocked and
  has no padlock. The lock belongs to the editor, per block of the loaded preset; it
  is never saved in the preset and resets when another preset is loaded. Picks from
  a NAM category, the NAM tab and previews still change a locked block.

Seen on one Floor: all of the above, on both DSPs, across snapshot changes and a
block drag. The Model caption is shortened by its measured width so it always ends
before the padlock. A right click on a locked Model still opens HX Edit's own menu
(controller assignment); undoing a plain NAM A2 Lite pick brings the block's earlier
lock state back. Known limits: a capture that is not in the PC library shows as NAM
Other; an older WAV import and the original .nam of the same capture are not
recognised as one (saving the .nam to the Floor adds a second slot). The category
icons are placeholders drawn for this project.

### Previews: tested on the Floor

Each of these ended the preview with the block back on its own capture (or on the
capture it was moved to) and User IR 128 deleted: Close, Escape, selecting another
block, a snapshot change, loading another preset, Undo, changing an unlocked Model
during the preview, switching to another profile of the tone, and closing HX Edit
during a preview (the next launch restores the block). Save to PC + Floor wrote the
capture to the lowest free slot and the NAM category list showed it at once.

Load on Floor from the NAM tab for a capture not yet on the Floor wrote it to the
lowest free slot, set the selected block to it, and the open NAM category list
showed it at once.

### Known gaps

- Remembered slots are shown by slot name, and one Floor is assumed. Since November 27 (R8) they are
  display only: see "Remembered slots are shown, not trusted" below.
- The NAM categories are an opt-in experiment (above). No storage or DSP counters yet.

This is one owner's testing on one unit, not a release.

## Owner decisions, November 13 (supersede the points they touch below)

Made by the owner (Suddl3) after the Candidate59–61 test sessions. Built into Candidate62.

- **User IR 128 is the preview slot and nothing else.** A new preview always
  replaces whatever is in it. This supersedes "unknown retained 128 must not be
  overwritten or cleared automatically" in item 4.
- **A preview left by a closed editor is recovered.** The editor records the
  block and the capture it played before; on the next launch it puts that capture
  back and releases 128. A block on 128 with no record can still take Use on
  Floor / Load on Floor.
- **No slot scan on every launch.** Each slot read is remembered with the slot's
  name (`floor-memory.json`); only new, renamed or changed slots are read again
  by the automatic check. This supersedes "invalidate session proof … never load
  disk mappings" in item 6 for what is *shown* for slots whose name is unchanged.
  Slots the Floor reports as changed are still read back.
- **Remembered slots show as soon as the Floor connects.** Each connect (and each
  full refresh from the Floor) shows the slots this PC remembers by itself, with
  no tab opened; a launch with the Floor off showed all 22 slot numbers 8 s after
  it connected. This pass never reads a slot back: a new or renamed slot still
  waits for the NAM tab or the library to ask, as before.
- **Remembered slots are shown, not trusted (November 27, review finding R8).**
  A name match says nothing about content: stock HX Edit or another tool can put
  a different capture in a slot under the same name while this editor is closed
  or the Floor is disconnected. So a remembered slot gets its number, name and
  picture at once, but is marked *remembered* (the library row says "Remembered
  from an earlier connection; read back again before Use on Floor", the Workbench
  "(remembered; read again before use)") until it is read on this connection.
  Use on Floor, and dragging a capture onto the chain, only take a slot read on
  this connection: for a remembered one they read that one slot back first and
  say "Wait for verification, then try again"; the next try uses the slot if it
  still holds the capture, and the library shows what it really holds if not.
  Memory never makes a slot count as verified across a launch or a disconnect.
- **Check Floor slots** (HX Unbound menu, and the Workbench's layout menu) reads
  every permanent slot back, ignoring what this PC remembers, including slots
  remembered as "not a library capture". It takes about half a second of HX
  Edit per used slot, so it only runs when asked; what it reads is remembered
  for the next launch.
- **Card wording:** Save to PC / Save to PC + Floor, always the lowest free slot,
  no slot picker. The NAM tab keeps Load on Floor / Use on Floor.
- Adding or removing a block, or loading another preset, does not discard slot
  proof.

## Product contract

The accepted Candidate53 workflow is the feature-preservation baseline. Later
upstream capabilities are additions; adopting them must not silently remove the
tested sidebar, preview cleanup, slot protection or import behavior.

1. **One NAM collection.** The NAM sidebar immediately lists kept PC captures
   with sortable Name, Type, IR slot and Date, search, category filtering and
   classification correction. Its contents must not wait for a USB scan.
   An optional expanded library uses the same records, selection, filters,
   verification state and actions. It is a larger view, not a second library.
   Remove the redundant All captures route once that shared sidebar is restored.
2. **Keep the familiar editor.** Retain Presets → IRs → NAM → Favorites, working
   live sidebar resizing and the original full parameter-list area. IRs remains
   the physical shared slot list. NAM is the capture-oriented library.
3. **TONE3000 is discovery.** Keep Browse TONE3000 in the top banner, with embedded
   default and optional Pop out/Dock. Automatically target the selected compatible
   NAM block. Browsing without a target is allowed; auditioning requires one.
   Keep navigation controls in a consistent location across catalog/library.
   Native block headers must not cover browser controls.
4. **Preview is temporary.** Slot128 is reserved for preview. Escape, Close and
   End preview must restore the original capture on the original block, retain
   current Input/EQ settings, and release only the preview we own. Changing block
   selection automatically ends the old preview before targeting another block.
   Neither docking nor changing library/catalog views should end or retarget it.
   Unknown retained128 must not be overwritten or cleared automatically.
5. **Make destinations explicit.** Present actions consistently as Preview,
   Keep on PC, Load on Floor / Use on Floor, and End preview. Installing a capture
   uses the lowest empty permanent slot1–127, keeps a local copy when available,
   and selects it on the target block. Using an existing verified copy avoids a
   duplicate upload. Capture installation does not Save the preset.
6. **Verify without obscuring browsing.** Opening NAM may request installed-slot
   verification, but kept local rows stay visible. Keep existing displayed slot
   results stable while a refresh runs, and commit refreshed results together.
   Only the changed row gets pending amber. Block selection, opening IRs,
   Pop out/Dock and preview128 mutations must not restart a full scan. Pause
   verification during audition/import. Recheck genuinely changed permanent
   slots; invalidate session proof after reconnect without hiding local captures.
   Unknown notifications stay conservative until their semantics are verified.
7. **Preserve protections and provenance.** Keep content-based slot matching,
   used-slot Clear protection, friendly names, recovered-date provenance and
   classification corrections. Never equate an unavailable mapping with a
   missing local capture. Metadata and captures must survive every integration.

## What the current buttons actually do

| Current label | Current implementation | Reconciled presentation |
| --- | --- | --- |
| All captures / Library | Opens the same PC library HTML page | NAM / Expand library |
| Add to library | Keeps the preview capture on the PC; no permanent device install | Keep on PC |
| Save to Helix | Copies preview to a chosen permanent slot, selects it, keeps a PC copy and attempts preview cleanup; no preset Save | Load on Floor |
| Load on Floor | Installs local capture into lowest empty1–127 and selects it | Load on Floor |
| Use on Floor | Selects an already verified installed copy | Use on Floor |
| Audition | Temporarily loads a capture into128 | Preview |

Candidate58 uses the reconciled labels. The old labels in this table document
their mapping, not separate destinations. Keep permanent installation and preset
Save distinct in both behavior and confirmation text.

## Reconciliation findings from Candidate57

- Candidate53's `NamLibrary.cs` provided the rich native sidebar. It was not
  included/launched by the current integration.
- Upstream commit `d7968d3` reimplemented features of our earlier PR#4 in its
  existing views, including the full-height HTML library. Current integration
  kept that choice and added IR-slot and Load/Use behavior there. The metadata
  remains present; the sidebar omission is our integration parity regression.
- Candidate57 trace records two26-slot scans. Ordinary
  `EditBuffer_HelixCursorChange` notifications invalidated all slot proof and
  completed-slot tracking between them. Validate this notification's native
  contract and separate selection state from storage state.
- The first scan intentionally hid installed rows until atomic commit; it then
  rendered18 rows while the NAM pane was hidden. Opening the browser afterward
  was not the cause of that successful render. An always-present local collection
  avoids the misleading blank first scan.
- The docked helper can lose native sibling z-order on block selection while its
  unchanged bounds suppress layout work. Fix layering in response to relevant
  native layout/selection events without foreground/focus work on a timer.
- Escape depended on helper/WebView focus. One close passed local
  restoration checks and deleted128; a later close failed during shutdown.
  Neither proves the owner's visible Model restoration. Treat the owner-reported
  Escape regression as requiring physical retest. Log the initiating action, cleanup rejection reason,
  original slot and observed slot separately from rendered caption state.

## Implementation and acceptance order

1. Repair storage invalidation, cleanup lifecycle and focus routing offline.
   Replay the whole reported workflow, including ordinary block selection,
   native-focus Escape, browser-focus Escape, docking with unchanged bounds,
   concurrent scan, library switching and application shutdown.
2. Restore the rich sidebar using the shared current library model. Retain the
   useful expanded upstream view, but unify its actions/navigation and remove
   duplicate destinations. Verify feature parity against Candidate53 explicitly.
3. Package one consolidated candidate only after those checks pass. One owner
   batch then checks library visibility, repeated previews, Input preservation,
   Escape, Pop out/Dock, permanent installation and used/unused Clear behavior.
   Stop if physical controls or audio fail. Unit counts alone are not acceptance.

Candidate57 is withdrawn from further owner trials. Candidate53 remains the last
accepted launcher; no automatic rollback or live launch is part of this plan.
The Floor remains untouched while these repairs are developed.

## Upstream watch and integration policy

- Keep the upstream remote and pinned baseline so new commits can be compared.
  Check releases/commits before each integration batch and when the owner asks.
  No scheduled watcher or automatic merge is configured by this document.
- Record each reviewed upstream change as adopt, adapt, defer or incompatible,
  including its commit, editor behavior and any required firmware capability.
- Do not enable LT-specific, reduced-layer or other engine features merely
  because the editor exposes them. Require a compatible tested Floor baseline.
- Run the workflow/parity checks above before replacing the accepted launcher.
- Offer focused fixes upstream after local verification and owner publication
  approval. Maintaining this fork does not require abandoning upstream cooperation.
