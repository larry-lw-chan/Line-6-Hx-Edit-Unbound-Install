# Floor firmware and editor pairing

The maintained desktop companion is **[HX Edit Unbound](https://github.com/Suddl3/hx-edit-unbound)** (formerly hx-edit-nam). Its current branch is `main`; the `floor` branch is the older source preview described below. The direct installation guide is **[FLOOR-SETUP.md](https://github.com/Suddl3/hx-edit-unbound/blob/main/docs/FLOOR-SETUP.md)**.

We keep the firmware here and desktop workflow there. That lets Suddl3 and savedadodo (Red Dragon) preserve the Floor's tested workflow while reviewing upstream features on their merits. We continue crediting the source projects and contributing useful fixes upstream. A fork is a maintained integration boundary, not a claim to have written the underlying editor or NAM engine.

## Current source-preview contract — November 12, 2026

| Component | Version/contract |
| --- | --- |
| Official desktop prerequisite | Windows Line 6 HX Edit 3.82 and drivers |
| Official firmware input | Helix Floor 3.80.0, built locally; never distribute a patched `.hxf` |
| NAM block | Normal `HD2_AmpNAMLite`, preset ID 380, original eight parameters |
| Floor editor code baseline | [`f72e7af`](https://github.com/Suddl3/hx-edit-unbound/tree/f72e7afd9ef073ef1b890fd9ad819bc9d97d0a1e), published Floor-library source with Candidate 53 tab fix |
| Setup/documentation channel | Editor `floor` branch; current docs commit `c4757ca` |
| Converter | `andreidevs/helix-lt-nam` tools at `c948347`; not LT firmware for the Floor |

The setup guide gives the clone, dependency and launch commands. Launch with `--floor-library`; generic upstream mode is different. Use your own TONE3000 account/publishable key. There is no new one-click Floor installer in this cleanup.

**Do not pair this preview with `NAM_555` / `--e555`, shortened-layer or NAM Pedal experiments without a separately verified editor change** (for `NAM_LAYERS=1`, see the section below). Kernel layout, model naming and mirror options do not by themselves change the normal eight-parameter model contract, but a matching contract is not proof that every build combination is hardware-tested.

The development Candidate 53 lineage has owner-tested workflow results. The published reconciled source also has offline test/build evidence; it was not retested as every exact firmware/editor pairing. New navigation Candidates 54–57 are withdrawn and are not installation targets. See the editor guide's verification section for the distinction.

## NAM Lite 16 / NAM Lite 14 (`NAM_LAYERS=1`) — November 29, 2026

A build with `NAM_LAYERS=1` skips the layers a light capture leaves empty (IR word 7 = layers / 32) and adds two blocks beside NAM A2 Lite. Without the flag the build is unchanged (the all-on mix stays byte-identical to `main`).

| Block | Symbol | Preset ID | DSP cost | Plays |
| --- | --- | --- | --- | --- |
| NAM Lite 16 | `HD2_AmpNAMLite16` | 516 | 2800 | captures distilled to 16 layers (`nam_refine --layers 16`) |
| NAM Lite 14 | `HD2_AmpNAMLite14` | 572 | 2575 | captures distilled to 14 layers |

A full capture on either block plays silence, by design. The costs are measured on a unit: one call takes 0.857 / 0.787 of NAM A2 Lite's cycles (meter build, 47.4K / 40.7K / 37.3K cycles), times 3250.

Pair it with HX Edit Unbound [PR #28](https://github.com/Suddl3/hx-edit-unbound/pull/28) (branch `floor-lite16`) or later. It reads the blocks and their costs from the Floor's 0x4f reply and offers each capture's **Light** (16) and **Lighter** (14) versions, putting each on its matching block. An older editor does not know blocks 516 / 572.

## Updating and cooperating

- Each maintainer uses this pairing document and the linked setup guide, rather than independently choosing the newest firmware and editor from unrelated repositories.
- Review upstream releases/commits before an integration batch and record adopt/adapt/defer decisions. No automatic merge or scheduled watcher is configured.
- Preserve the NAM sidebar, preview restoration, current-preset Clear protection and installed-slot verification when integrating a new editor feature.
- Changes to model IDs, parameter types/order, capture format or DSP variants need a paired editor change and explicit compatibility evidence.
- Record source commit, build flags and local firmware hash with hardware results. Keep author-reported and independently reproduced results distinct.
- Close all editors before using direct-USB research/mirror tools. Do not flash or change a working unit merely because documentation or a source PR was merged.

## Short collaborator note

> I'm keeping a Floor-focused HX Edit fork so the NAM workflow stays consistent with HX Unbound Floor, while still bringing in useful upstream features and contributing fixes back. The Floor repo now links to [our editor setup guide](https://github.com/Suddl3/hx-edit-unbound/blob/floor/FLOOR-SETUP.md); use its pinned Floor source preview and launch instructions rather than the newer unfinished navigation candidates.
