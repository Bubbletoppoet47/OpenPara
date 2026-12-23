# Assembly tables: a sheet picks the part configurations and the suppression of an assembly

Asked for by Ian, 2026-12-22 (21:36 "how can we make this work for assemblies", 21:55 "a separate link is made for an assembly ... you would only be able to change part configurations and suppressions", 22:12 "This looks good. Go ahead"). Builds on `planning/design/part-tables/`.

## What was decided

- **A separate sheet and a separate table for an assembly.** Even when a part goes into an assembly, the assembly gets a Sheets block of its own, wired into its own Sheets table cell. The part's sheet and the assembly's sheet never mix.
- **The assembly's sheet only picks part configurations and sets suppression.** Keys: `c:<component>` (which configuration of the part that component uses), `x:<component>` (component suppressed), `m:<mate>` (mate suppressed). Mate values (`v:`), pattern counts (`n:`) and the assembly's globals (`g:`) stay typed in the assembly, and a column with one of those keys is refused with that reason.
- **Feed-forward only, values only**, exactly as for parts. Nothing flows from the assembly into the parts.
- A `c:` column is a choice whose list is the part's configuration names, asked of the part live; `x:` and `m:` columns are yes/no.

## How it fits together

| Piece | Where |
|---|---|
| Contract: `ASM_KEYS`, `key_problem`, assembly declarations, `target: "assembly"`, `Report.unused`, the target check | `cfg_link.py` |
| The assembly's table: driven guards, drift, part names and ids of a closed assembly, `cfg_unused`, `copy` | `asm_model.py`, `asm_cfg_follow.py`, `assembly.py`, `config_panels.py` |
| Sections in a sheet (`AssemblyTable_<name>`, title `Assembly table`), live choices | `dev_addons/sheets/sh_partlink.py` |
| Data > Assembly table group (From assembly, Add item, Select table, Delete table), guide strip, red cells | `dev_addons/sheets/sh_tab.py`, `sh_dialogs.py` |
| Workbench: the Assembly block's Sheets table cell, pull, populate, PartSource for assemblies | `dev_addons/workbench/wb_project.py`, `wb_parts.py`, `wb_partsheet.py` |

## Pictures

1. `1-assembly-block.png`: the Assembly block has a Sheets table cell above Parts and its own; Machine sheet feeds Machine, Frame sheet feeds Frame.
2. `2-sheets-assembly-table-group.png`: the Assembly table group, a table of c: and x: columns, the guide strip and a red cell (a configuration name the part does not have).
3. `3-assembly-window-locked.png`: the assembly's Configurations tab while a sheet drives it: the chip, padlocks, read-only cells.

The full record, with the tests, is `09_Sheet_Driven_Assembly_Configurations.docx`.

## Limits

See CFG-11 in `planning/ISSUES.md`.
