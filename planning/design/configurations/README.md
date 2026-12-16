# Configurations: part, truss, assembly, and the programs that use them

**Status:** asked for by Ian 2026-12-14 (13:10 to 14:19). The plan was shown as a document (five parts, seven pushes), he said "This looks good. Go ahead, test locally for more cores, push to dev. Do each seperately with full suite testing" at 14:19. Each push below has its own issue number in `../../ISSUES.md` (section CFG).

Pictures for the toolbar block (Part 5) were approved earlier the same day: `mock3_file_menu`, `mock4_save_as`, `mock6_ribbon_tabs`, `mock7_part_window_top`, `mock8_light_states`, `mock9_workbench_assembly` (shown in the chat; the finished window gets its own picture here when it is built).

## What Ian asked for

- A configuration made in the part file should create the matching configuration in the truss and in the assembly by itself, because the pipeline (part, truss, assembly) is the same one ("Does that make sense?").
- In the assembly, "save as" an assembly file of the assembly plus its configurations, separate from the chain; a file saved on its own is unlinked from everything before it.
- Save and Save As in each program, Export folded into Save As, a fixed block at the left of the ribbon (Save, Undo, Redo, the stoplight as Update, the gear).
- Stable configuration ids, STEP and STL export of single configurations, configuration choice in Visualize, Fence and Drawing, and ordinary parts (not from the pipeline) handled the same way.

## The pushes

| Push | Issue | What it is |
|---|---|---|
| 1 | CFG-1 | Stable configuration ids. A configuration keeps its id when it is renamed, so a rename in the part is followed by the truss, the assembly's table and the components. |
| 2 | CFG-2 | The assembly's configuration table follows its parts: a row per configuration of each part or truss, added on insert and on Refresh Project, also when the assembly is closed. |
| 3 | CFG-3 | Save As takes over Export; an unlinked copy from a block; STEP and STL per configuration (current, a ticked list, or all). |
| 4 | CFG-4 | Visualize chooses the configuration (a Configuration box, "Render every configuration"). |
| 5 | CFG-5 | Fence and Drawing choose the configuration. |
| 6 | BLK-1 | The fixed toolbar block on the Part, Assembly and Workbench windows. |
| 7 | BLK-2 | The block on the other programs. |

Analyses (FEA and the rest) stay out of this update.

## CFG-1: how the ids work

- Every configuration has an id. A configuration made before ids existed has the id `legacy:<name>` (the same in every copy of the old file, so an old file is not changed by opening it). Only a new configuration (a random `c` and 10 hex digits) or a renamed old one stores an id, under `cfg["ids"]`.
- A copy of a configuration is a new configuration with its own id. Deleting one and adding another with the same name is a new configuration.
- Part and assembly tables rename in one step (`cfg_rename`, already there); what is new is that other copies of the same part see the rename by the id: `asm_links.pull` reports `{old: new}`, `asm_links.follow` renames the component's `config` and the cells of its `c:<id>` column, the truss re-keys its part names and placements, and the Workbench does the same on a closed assembly.
- A component remembers `config_id` next to `config`; if its name is not found, the id finds the configuration.
- Test: `test_cfg_ids.py`.

## CFG-2: how the rows follow

- `asm_cfg_follow.py` (pure data): for each component with a `c:<id>` column, one row per configuration of its part, the row's cell is the part's configuration name. `cfg["follow"]` remembers, per row and component, which part configuration (by id) the row follows, so a rename in the part renames the row unless the row was renamed by hand (then only its cell follows).
- Nothing is ever overwritten: a row made by hand, a cell edited by hand, a row deleted by hand (it is not made again).
- A configuration the part loses leaves its row, marked "(no longer in the part)" in the tree.
- Linked parts and trusses follow on Refresh Project; a part from a file gets its rows when it is inserted and from the "Add Rows for Parts" button, and never follows by itself.
- Test: `test_asm_config_follow.py`.

`2-assembly-rows-follow.png`: the Configuration(s) panel of an assembly: Default (follows the part), Mine (made by hand, kept as it is) and Broad (a row for a configuration the part has lost, marked "(no longer in the part)" in the tree and in italics in the table).

## CFG-3: Save As takes over Export

- File > Save As... offers the document's own type, **STEP and STL**. File > Export is gone (the Save As entry in the block, and Ctrl+Shift+S, reach the same dialog).
- A STEP or STL file asks its options after the file is named: fuse the solids, one STL per component, tolerance and angle. When the document has more than one configuration it also asks **which**: the one on screen, the ticked ones, or all. Each configuration is one file, named `<name>_<configuration>`; characters a file name cannot hold are cleaned. It is built from a copy, so the window and the file stay as they were. A configuration without a solid is left out and the dialog says which.
- In the editor of a Workbench block, Save As writes a **copy with no links to the project** (also inside sub-assemblies) and leaves the block alone.
- **Differs from `mock4_save_as`:** the mock-up had the options in the file dialog. The system file dialog cannot hold them, so they are in a second small box (`3-save-as-options.png`, the STEP and the STL box).
- Test: `test_save_as_types.py`.

## CFG-4: Visualize picks the configuration

- The Scene step has a **Configuration** box when the model has more than one configuration (`4-visualize-configuration.png`). The choice is kept in the project (`visualize.json`, key `config`: the id and the name), is followed through a rename in the part, survives "Update from original" and a Workbench block's Refresh, and falls back to the model as it is, with a line in the status bar, when the configuration is gone. The project's own copy of the model keeps every configuration.
- **Render > Render every configuration** takes one picture from the selected camera for each configuration, named `<name>_<configuration>_<camera>`, and puts the model back where it was, also when stopped.
- `cfg_model.py` builds a part or an assembly in one of its configurations (found by id, then by name) from a copy, so neither the window nor the file is touched. Save As (CFG-3) uses it too.
- **Not seen with a render:** there is no Mitsuba on the cloud machine, so no picture was rendered; the window was checked headless.
- Test: `test_cfg_pick.py`.

## CFG-5: Fence and Drawing pick the configuration

- **Fence:** the Input step has a **Configuration** box when the input has more than one. `fence_core.Scene(text, cfg)` applies the configuration (by id, then name; one that is gone is shown as the input is) before the input is solved, and the output assembly gets the configuration the panels were made on. The choice is kept in `project["source"]["config"]`, kept by a Workbench refresh, and reported when it is gone.
- **Drawing:** every model has its own choice (`m["config"]`, by id). The Model View panel has a Configuration box for the model that is picked; changing it is one undo step and projects the views again. The drawing stays as it was when the model cannot be built in that configuration. A Workbench change keeps the choice, follows a rename and reports a configuration that is gone.
- Test: `test_cfg_pick.py` (Fence and Drawing sections).
