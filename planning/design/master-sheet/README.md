# Master sheet: one sheet names the configurations, a tab for every block

Asked for by Ian, 2026-12-23 (11:59 "I really would like to be able to control the final assembly from just the first sheet", 12:10 the first sheet compiles the whole chain, 12:17 "different tables perhaps on different sheets that are auto labeled", 12:50 "the master sheets really does less then what is shown ... only have names and tell the other sheets that a new is added", chain node left alone, fence settings per row; two diagrams shown in the chat; 16:25 "Yeah, go ahead and try it, and then update the candidate tests"). Builds on `planning/design/part-tables/` (CFG-7) and `planning/design/assembly-tables/` (CFG-10).

**Status:** built (step 1), tested headless and on the laptop (no new failures), pushed to dev 2026-12-23. Ian has not looked at it on screen yet. Step 2 (a Fence tab) is not built.

## What was decided

- **The Master holds names only.** One sheet called *Master* in the Sheets block at the head of a chain: Name, Sent as. No values.
- **Every other change happens in a tab of its own, one per Part or Assembly block**, named after the block and made by the program. A tab holds that block's table (the part table or the assembly table of CFG-7 and CFG-10), one row for every name of the Master.
- **A new name reaches every tab.** Typed in the Master (or *Add configuration name...*), it is sent at the next Update Project: each tab gets a row, copied from the row above. In an assembly's tab the part configuration of each component that follows its part is the one of the same name, so picking a name in the last assembly picks the same-named configuration of every block before it.
- **Renaming a name renames it everywhere** (rows and the `c:` cells that named it). A block renamed in the Workbench keeps its tab.
- **The Truss Generator needs no tab** (it builds every configuration of the sketch of the part it follows). **The Chain Generator is left alone** (a locked chain passes through). **The Fencing Generator has no tab yet**: its mesh options could be one row each (step 2); its boundary picks stay face and edge ids.

## How it fits together

| Piece | Where |
|---|---|
| The Master, the tabs, the wires, the sync, the menu entries, `fill_ids`, `renew_upstream` | `dev_addons/workbench/wb_master.py` (new) |
| The Sheets table cell pulls the Master first; an assembly renews what is before it and its parts first; rows get the ids of configurations that exist | `dev_addons/workbench/wb_partsheet.py` |
| Update Project looks again (up to three passes); a renamed block keeps its tab; the context menu | `dev_addons/workbench/wb_tab.py` |
| The Sheets window checks its red marks when it is attached to a block | `dev_addons/sheets/sh_tab.py` |

## Pictures

1. `1-blocks.png`: the chain Study (Sheets) > Post (Part) > Frame (Assembly) > Machine (Assembly), the Sheets block wired into the Sheets table cell of each; every cell green after one Update Project.
2. `2-master-tab.png`: the Master tab: three names, all sent.
3. `3-post-tab.png`: the tab of the part, the value typed for the new name (Tall, 50).
4. `4-machine-tab.png`: the tab of the last assembly: each row picks the configuration of the same name.
5. `5-menu.png`: the two new entries in the context menu of a Sheets block.

The full record, with the tests, is `12_Master_Sheet_Configurations.docx`.

## Limits

See CFG-13 in `planning/ISSUES.md`.
