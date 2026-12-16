# Toolbar block: Save, Undo, Redo, the stoplight and the gear

**Status:** asked for by Ian 2026-12-14 13:55 (a ribbon from another CAD program was the model), pictures approved 14:03 to 14:06, plan approved 14:19 ("This looks good. Go ahead ... Do each seperately with full suite testing"). Built in two pushes: BLK-1 (Part, Assembly, Workbench) and BLK-2 (every other program). Issue numbers are in `../../ISSUES.md` (section CFG). The mock-ups he approved are not filed here (they were shown in the chat: `mock3_file_menu`, `mock4_save_as`, `mock6_ribbon_tabs`, `mock7_part_window_top`, `mock8_light_states`, `mock9_workbench_assembly`).

## What the block is

| Part | What it does |
|---|---|
| Save ▾ | The button saves. The arrow lists Save, Save As..., Save All. Save As also writes STEP and STL (Export is part of it). |
| Undo, Redo | The window's own. Left out of the Workbench row and of the one in the AutoSave row (they have nothing to undo). |
| Stoplight | **Update.** Green: up to date. Amber: needs a refresh or an update. Red: the last update failed. Lights off: incomplete (nothing to update yet). A click updates. |
| Gear ▾ | Settings..., Units..., Add-ons.... |

The File menu keeps New, Open, Open Project Folder, Open Recent, Import STEP, Add-ons, Units, Settings, Close Tab and Exit. It has **no** Save, Save As, Save All or Export. The shortcuts Ctrl+S, Ctrl+Shift+S and Ctrl+Alt+S are windows-wide actions and work on every tab.

## BLK-1: Part, Assembly, Workbench

`1-the-block.png`: the Part ribbon (block at the left, over every ribbon tab, the tab row full width under it), the Workbench strip (one row), and the four light states.

- **Part:** red if a feature failed, lights off with no features, amber when edits are not built yet, else green. A click rebuilds.
- **Assembly:** lights off with no components, red when a component cannot be drawn, amber when a linked part changed since it was read, else green. A click rebuilds.
- **Workbench:** from the status of the blocks: any failed is red, any refresh or update is amber, all incomplete (or no blocks) lights off, else green. A click is Update Project. The strip loses its New, Open, Save, Save As and Update Project buttons (Refresh Project stays).
- **A Part or Assembly editor opened from a Workbench block:** its light updates that block and every block that feeds it (and nothing else).

## BLK-2: every other program

`2-other-programs.png`: Sheets as the example.

**Where it sits is different from the plan.** The plan said "a one-row version for programs with a top strip". About thirty programs have a strip of their own, each built differently, so instead of changing each one the shell puts the one-row block at the **left of the AutoSave row** (the row at the top of the window, above the tabs) whenever the tab on screen does not carry the block itself. It is the same piece (`ui_kit.QuickBlock(row=True)`), in the same place for all of them. It shows Save ▾ and the gear; the light is only there for a tab that reports one (`block_light` / `block_update`), and none of those programs does yet. Save is greyed for a tab that cannot save.

A program that already has Save buttons of its own in its ribbon (Sheets has New, Open, Save, Save as) keeps them; they are not removed in this update.

If the block should sit inside each program's own strip instead, that is a follow-up per program.
