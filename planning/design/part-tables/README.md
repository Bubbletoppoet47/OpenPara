# Part tables: a sheet drives the configurations of a part

Asked for by Ian, 2026-12-22 (10:35 to 10:54, "yes we should make it fully capable before running the tests" at 11:55). Parts only; assemblies are held. Code: `3fc8761` (the contract, the Sheets side, the Workbench wire) and `0c12983` (the Part table group, the guide strip, the locked part table, units, open tabs).

## What was decided

- **Feed-forward only.** The sheet drives the part's values. Nothing is written back into the sheet except the stable ids of rows the sheet introduced.
- **The part keeps values only**, never a formula of the sheet. A sheet formula gives its value to the part.
- **The sheet owns the declarations** (type, unit, min, max, choices, default, hint). The part stores a copy, so a part saved on its own keeps its configurations and the declarations, and a new sheet can be filled from it again.
- **Held:** assemblies, bolt-or-screw variants, and offering the same table to the other engineering blocks.

## How it fits together

| Piece | Where |
|---|---|
| The contract (section format, declarations, checks, units, apply / preview / release) | `cfg_link.py` |
| Table sections in a sheet (write, read, merge, find, delete, guide) | `dev_addons/sheets/sh_partlink.py` |
| The Data > Part table group, guide strip, red cells, dialogs | `sh_tab.py`, `sh_dialogs.py`, `sh_grid.py`, `sh_icons.py` |
| The Part window while it is driven (chip, padlocks, read-only cells and globals) | `config_panels.py`, `pm_app.py`, `pm_model.py` |
| The Workbench (pull, populate, PartSource, double-click) | `dev_addons/workbench/wb_partsheet.py`, `wb_parts.py`, `wb_nodes.py`, `wb_tab.py`, `wb_tools.py` |

A table section is a block of cells under the defined name `PartTable_<name>`: row 1 `Part table | <name>`, nine declaration rows (Item, Key, Type, Unit, Min, Max, Choices, Default, Hint), then one row per configuration (id, name, one value per column). A column key is `g:<global>`, `d:<sketch>:<constraint>`, `f:<feature>:<field>` or `s:<feature>` (suppressed).

## Pictures

1. `1-part-block.png`: the Part block has a Sheets table cell above its Part cell.
2. `2-sheets-part-table-group.png`: the Part table group, the table, the guide strip and a red cell.
3. `3-part-window-locked.png`: the part's Configurations tab while a sheet drives it.

The full record, with the tests, is `08_Sheet_Driven_Part_Configurations.docx`.

## Limits

See CFG-8 and CFG-9 in `planning/ISSUES.md`.
