# Design: everything lives in the .opara project (WB-8, WB-9)

Asked for by Ian, Sun 2026-12-13 09:04 ("right now ... I'm trying to move everything into the project ... when you have a project, right, you still have the autosave function, but it's for the Opera. Like it keeps everything together, similar to like part or assembly") and 09:16 ("we can just open up the regular screen for a lot of those programs ... just like with the assembly, where you can insert components. We could say import. You could already have the link established ... The import really is just check the link to see if there's anything attached to it, and it should be able to auto-detect that"), and "motor control doesn't have an input cell, because motor control is going to rely on COM connections ... I would like it to be saved in the workbench just the same and be tied to that workbench opera file." Confirmed by Ian at 09:55: "go ahead and make those changes. Test locally ... and push to dev."

## 1. The project is what is saved (WB-8)

A block's tab (Truss, Fencing Generator, Visualize, Part, Assembly, Sheets, Documents, Motor Control, an analysis ...) is a view of data that lives in the `.opara` file. So:

- **The switch and the status at the top always belong to the project**, also while a block's tab is on screen (`autosave.AutoSave.target`). The tab strip's tab of a block has no AutoSave of its own and never gets a remembered path (a path in the workspace would be gone after the session).
- **Every save reads the blocks back first** (`gpd_app.read_back_projects`, `WorkbenchTab.sync_editors`): Ctrl+S on a block's tab saves the project; Ctrl+Shift+S stays the tool's own Save As. Save All and closing skip the tabs of a project (the project asks when it closes); exiting reads every project back before it asks.
- **The project is dirty when a block's tab holds something it has not taken** (`WorkbenchTab.is_dirty` = the project's own changes or an editor with a change counter that moved and is dirty). Without this AutoSave never saw a change made only in a truss tab.
- **Cost:** a tab with a cheap change counter (`rec_stamp`) is asked only when the counter moved; the others are asked through their dirty flag. Only changed blocks are packed.
- **AutoSave and the recovery copy leave the blocks alone while a Refresh / Update of the project runs** (`autosave_busy` is true while `busy_now`): a read-back in the middle of an Update touched a cell and made the Coupled Physics block say "refresh" (found by `test_wb_example.py`).
- **Recovery:** the project gives one recovery copy (`rec_dump` = what the open blocks hold + the project text, `.opara`); a block's tab has none of its own (`Keeper.tick` skips it). A copy that is restored has no file name: Save asks for one, it is never written over anything.

## 2. Import by the link (WB-9)

In a block the tool's own "New project..." / "Import source..." / "Update from original" / "Save as project" go away; there is **ONE Import** that reads the wired cell and takes what is attached. Nothing wired = a message that says which cell to wire; there is no file picker and no open-tab list.

| Block | Import reads | Notes |
|---|---|---|
| Truss Generator | the Part in the **Sketch** cell | auto-imported when the block is opened and the part has exactly one sketch; with several sketches it asks which; a truss that already has a sketch re-reads it (members stay) |
| Fencing Generator | the Part / Assembly / Truss in the **Source** cell | says "already the input: nothing changed" when it is the same |
| Visualize | the Part or Assembly in the **Model** cell | asks once before it starts the cameras, looks, floor and spot light again (the sun, picture and video settings stay); same model = nothing changed; the Model cell reads ok afterwards |
| Analyses (1D / 2D / 3D FEA, thermal, CFD, coupled) | already the wire: opening a block brings its Geometry cell up to date (`refresh_geometry_on_open`) and the Geometry cell's Refresh does the same | no second button: the page that has no geometry says which cell to wire; the warning that re-reading clears supports and loads stays in Refresh (and 2D keeps the ones that still fit) |
| Parametric Study | all the wires it has (unchanged) | |

"Save assembly...", "Export...", CSV and board-settings exports stay: they are explicit exports. Save As in a block is a **copy**: the block keeps its own folder (`save_copy` of Truss, Fencing Generator, Visualize, Motor Control; Documents had it already).

## 3. Motor Control (no input cell)

Its tab saves into the block (`MotorTab.save` with `in_block`: no "Save Motor Control project (a folder)" dialog); the block's folder holds `motor.json` and the last recording; the live COM connection is never saved. `WorkbenchTab.register_editor` marks every block editor `in_block`.

## What is not done

- The analysis windows have no second Import button (see the table): a button inside the window would have to close and reopen the window it is pressed in.
- Save As (Ctrl+Shift+S) in the other block tabs (Part, Assembly, Sheets, Drawings ...) still sets the tool's own path; only Truss, Fencing Generator, Visualize, Motor Control and Documents make a copy. See WB-10.
