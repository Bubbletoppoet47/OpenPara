# Toolbar block: Save, Undo, Redo, the stoplight and the gear

**Status:** asked for by Ian 2026-12-14 13:55 (a ribbon from another CAD program was the model), pictures approved 14:03 to 14:06, plan approved 14:19 ("This looks good. Go ahead ... Do each seperately with full suite testing"). Built in two pushes: BLK-1 (Part, Assembly, Workbench) and BLK-2 (every other program, a later push). Issue numbers are in `../../ISSUES.md` (section CFG). The mock-ups he approved are not filed here (they were shown in the chat: `mock3_file_menu`, `mock4_save_as`, `mock6_ribbon_tabs`, `mock7_part_window_top`, `mock8_light_states`, `mock9_workbench_assembly`).

## What the block is

| Part | What it does |
|---|---|
| Save ▾ | The button saves. The arrow lists Save, Save As..., Save All. Save As also writes STEP and STL (Export is part of it). |
| Undo, Redo | The window's own. Left out of the Workbench row (the Workbench has nothing to undo). |
| Stoplight | **Update.** Green: up to date. Amber: needs a refresh or an update. Red: the last update failed. Lights off: incomplete (nothing to update yet). A click updates. |
| Gear ▾ | Settings..., Units..., Add-ons.... |

The File menu keeps New, Open, Open Project Folder, Open Recent, Import STEP, Add-ons, Units, Settings, Close Tab and Exit. It has **no** Export (CFG-3). In this push it still lists Save, Save As and Save All for a tab that has no block; BLK-2 takes them out. The shortcuts Ctrl+S, Ctrl+Shift+S and Ctrl+Alt+S work on every tab.

## BLK-1: Part, Assembly, Workbench

`1-the-block.png`: the Part ribbon (block at the left, over every ribbon tab, the tab row full width under it), the Workbench strip (one row), and the four light states.

- **Part:** red if a feature failed, lights off with no features, amber when edits are not built yet, else green. A click rebuilds.
- **Assembly:** lights off with no components, red when a component cannot be drawn, amber when a linked part changed since it was read, else green. A click rebuilds.
- **Workbench:** from the status of the blocks: any failed is red, any refresh or update is amber, all incomplete (or no blocks) lights off, else green. A click is Update Project. The strip loses its New, Open, Save, Save As and Update Project buttons (Refresh Project stays).
- **A Part or Assembly editor opened from a Workbench block:** its light updates that block and every block that feeds it (and nothing else).
