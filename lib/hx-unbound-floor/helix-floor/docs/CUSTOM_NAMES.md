# Custom model names

The Floor build can show your own names for the stock amps, cabs and effects instead of Line 6's. Text only:
model ids, presets and code are unchanged.

The repository ships the mechanism, a neutral example (`helix-floor/names/names.example.csv`) and one ready-made
list, `helix-floor/names/real_names.csv` (533 models, drafted from Line 6's public "Based on" list). The browser
builder (`floor-web/`) has an unchecked box, "Show real-gear names", that builds with that list. For a local build,
point `NAM_NAMES` at it, or at your own copy. Real-gear names are third-party product names: see `NOTICE`.
Pictures of the real gear to go with them are not in this repository; if you have a local pack, see
[PICTURES.md](PICTURES.md#real-gear-pictures-when-real-gear-names-are-chosen).

## Use

1. Copy `names.example.csv` to `names.csv` (git ignores it) and edit the `real_name` column.
   - `internal` is the model's internal name and picks the row. Keep it as is.
   - `floor_name` is Line 6's name, for reference only.
   - `real_name` is what the unit shows: ASCII only, at most 16 characters.
2. Build with `NAM_NAMES` pointing at your file:

   ```
   set NAM_NAMES=helix-floor\names\names.csv
   set PYTHONUTF8=1
   python helix-floor\floor\build_floor2.py path\to\Helix_Floor_v3.80.0_0x7d01f5efb.hxf -o Helix_Floor_v3.80.0_NAM2.hxf
   ```

Names are written into the main program's Table 2 short name (16 bytes) and the browser list item (25 usable
bytes), so the same name appears in the add-block catalog and in a path.

## Drafting a full list (optional)

Three small scripts in `helix-floor/names/` draft a `real_name` for every model. They ship no data: each reads a
file you provide and writes to a folder you choose (keep it git-ignored; `names.csv` already is).

```
python helix-floor/names/dump_models.py Helix_Floor_v3.80.0_0x7d01f5efb.hxf -o my_names/models_stock.csv
python helix-floor/names/read_based_on.py saved_line6_models_page.html -o my_names/line6_based_on.csv
python helix-floor/names/draft_names.py --stock my_names/models_stock.csv --based-on my_names/line6_based_on.csv ^
       [--overrides my_names/overrides.csv] --out my_names
```

1. `dump_models.py` lists the models in your own stock Floor firmware (internal name, category, display names).
2. `read_based_on.py` reads Line 6's public Helix model list ("Based on" column), which you save from your browser
   as a `.html` file. It does not download anything.
3. `draft_names.py` matches the two, shortens to 16 ASCII characters and writes `names_map.csv` (give it to
   `NAM_NAMES`) and `real_names_draft.csv` (one row per display name; review the flagged rows: names cut to 16
   characters, duplicates, non-ASCII). Models without a match, and Line 6 originals, keep their names.
   `overrides.csv` (`floor_name,real_name`) is optional and wins over the draft.

The scripts ship no data of their own; `real_names.csv` is what they produced for firmware 3.80.0.

## Cost labels (experiment)

`NAM_COST_LABELS=1` appends each model's DSP cost as a percentage of one DSP, for example `Some Drive 10%`.
Not hardware-verified for the 16-character limit in every list.
