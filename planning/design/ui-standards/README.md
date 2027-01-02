# UI standard: what repeats must look and behave the same

Asked for by Ian, Fri 2027-01-01 18:19: "non-similar design choices across different features and across different nodes ... go through all the nodes ... part, assembly, truss, fencing, chain generator ... 3D FEA, CFD, Visualize ... reversing directions, references, numerical inputs versus sliders ... that should be noted every single time we do a rendering. I can make that command explicit: reference our design documents in the creation of this new side panel."

This page is that document. It has three jobs: **the rules** (what is decided), **the patterns** (the one implementation to copy), and **the register** (where the program still differs, so the differences are tracked and fixed later, as `UIS-n` in `../../ISSUES.md`). Nothing in the register has been fixed yet.

## Using it when a panel is made or drawn

Every new side panel, dialog or picture of one starts here. Before drawing: read **Rules**, copy the **Patterns**, and in the reply say which rules the panel follows and **name any place where it differs on purpose** and why. A difference nobody chose is a new entry in the register. Ian can say "follow the UI standard" as the whole instruction.

Checklist (the same list, for a quick pass):

1. Frame: title, prompt line with the step, pick boxes, fields, ticks, error line, OK / Cancel (S1).
2. Numbers are typed boxes in the current unit; no slider for a value (S2, S8).
3. A list of named choices is a dropdown of names; no pictures in it (S4).
4. A reversal is a tick called **Reverse direction**; a direction that can follow something has a **Reference** box (S3, S7).
5. Things to pick are pick boxes with a cross; nothing "Pick ..." as a button (S5).
6. Each fact is said once, in one place; the note under a box is short or a tooltip (S10).
7. Colours from `ui_kit` (`K.INK`, `K.MUTED`, `K.BAD`...), not new hex values (S12).

## Rules

**Decided by Ian** (with the date; quotes are his words):

- **S1. One frame for every panel.** The ribbon holds the steps; a click opens the step in the panel on the left; the panel is where the inputs are (2026-12-11, `side-panels/`). The frame of a pick panel is the Offset Entities panel: title, prompt line with its step, pick boxes, fields, ticks, error line, **✔ OK** and **✖ Cancel**; Return is OK; OK with nothing picked closes it (2026-12-11 to 2027-01-01, `PRT-1`, `PRT-6`, `PRT-10`).
- **S2. A number is typed.** "Sharpness and skew should be numerical inputs, since no sliders" (2027-01-01 18:19). Before that, Colour, Metallic and Roughness were typed numbers, "not sliders" (VIS-2, 2026-12-11). A number box takes a number, a global or a formula (Offset, Pattern, Text panels).
- **S3. Reverse is a tick, not a big button.** "A lot of this doesn't need to be like a huge button" (2027-01-01 18:19). The Offset panel's **Reverse direction**, **Both sides**, **Auto closed loop** are ticks (2026-12-11).
- **S4. Named choices are a dropdown of names.** "Just a drop down, and with no images, just the name" (2027-01-01 18:19, the weld waveforms). The chosen one shows where it takes effect (the waveform window).
- **S5. Picks go in pick boxes.** One labelled box per item; the teal one is waiting; its cross drops the pick; a click on a picked thing in the view takes it back (`mate_slots.SlotBox`, `PromptBar`; 2026-12-11).
- **S6. Auto closed loop.** Picking one piece of a closed outline takes the whole outline; Shift+click takes the piece ("I like the auto close", 2027-01-01 18:00).
- **S10. Say each thing once.** No redundant or hand-holding text, one place for each piece of information (one progress indicator), and nothing that looks made by an AI template (Ian's preference, Dec 2026, OpenPara site and the SOS 110 slides). Visualize lost its arrows and numbers for this (VIS-4).

**Already the program's convention** (`docs/DESIGN_PRINCIPLES.md`; not restated by Ian this session):

- **S8. Units.** Lengths are shown and typed in the unit of File > Units and kept in mm; the label names the unit (`unitctl.label("Distance (mm)")` shows "(in)" when the program is in inches).
- **S9. Wording.** Labels and buttons are short, sentence case; a command that opens a window ends in three dots: "Export animation..." (section 7).
- **S11. No hotkeys in simulation panels** (section 2). Tools finish with Enter, Esc or a double click (section 6).
- **S12. Colours** come from the icon kit's palette and `ui_kit` tokens (`theme/`); a colour not in it goes in `palette.json` with a reason (GEN-4, GEN-5, GEN-19).
- **S13. Faces, edges and points are remembered by name**, not position (section 6b); a lost pick is said in words and its box is left empty.
- **S14. The steps of a window are a ribbon** (Truss, Fence, Chain, the FEA / CFD / thermal windows, Visualize): no line for an empty step, amber started or warning, green done, red only a real error (ICN-5). Other tabs keep numbered, foldable sections.

**Proposed here, not yet agreed** (each is a question in *Decisions* below):

- **S7. Directions.** One default direction, said in words in the tooltip and drawn in the view; an optional **Reference** box (an edge, line, axis or plane normal) that decides it; the tick **Reverse direction** flips the result. Where a feature makes several runs, each can be flipped alone by clicking its arrow.
- **S15. Caption above the box** in every pick panel (Offset, Pattern, Text already do); the older property forms put the caption on the left.

## Patterns: the implementation to copy

| Need | Use | Where |
|---|---|---|
| Prompt line and step ("2 of 3") | `mate_slots.PromptBar(text, step)` | `mate_slots.py:47` |
| A pick box with a cross | `mate_slots.SlotBox(k, label, text, hint, active)` | `mate_slots.py:78` |
| A number, global or formula, with the unit in the label | `sketch_pattern_ui._field(lay, unitctl.label("Distance (mm)"), text)` then `suggest.attach(e, names)` | `sketch_pattern_ui.py:20`, `sketch_offset_ui.py:41` |
| A tick | `QCheckBox(text)` with the meaning as its tooltip | `sketch_offset_ui.py:18, 55` |
| OK / Cancel | two `QPushButton`s "✔  OK" (default, enabled only when ready) and "✖  Cancel" | `sketch_offset_ui.py:65` |
| A short note | `ui_kit.note(text)`; an error line in `K.BAD` under the fields | `ui_kit.py` |
| The steps of a window | `ui_kit.StepRibbon` + `StepStack` + `StepPage` | `ui_kit.py`, `fence_tab.py`, `truss_tab.py` |
| A foldable block (tabs that keep sections) | `ui_kit.Section(kind, number, title, open_, help, summary)` | `ui_kit.py` |
| A main action | `ui_kit.primary(button)` | `ui_kit.py` |
| Panel state | one dict on the editor (`ed.off`, `ed.pat`, `ed.tx`), drawn by a `*_ui.py` that only draws | `sketch_offset_panel.py`, `sketch_offset_ui.py` |

## Reverse direction and Reference (the spec)

What each control does, so a panel means the same thing everywhere:

| Control | Meaning | Status |
|---|---|---|
| Default direction | What happens with nothing ticked: Offset goes outward (an open line, to its left); a linear pattern goes along its axis; an extrude goes away from the sketch plane. Said in the tooltip. | Decided (Offset); stated for the rest in the register |
| **Reference** box | An edge, line, axis or plane normal. Each run, copy or step is turned so that it has a positive component along it. Example (Ian's rail-to-post weld): reference = the post's axis, so both halves of a split loop travel down. | Proposed (S7) |
| **Reverse direction** tick | Flips the result of the two above for everything the panel makes. With a reference: travel against it. | Decided as a tick (S3) |
| Flip one run | Click its arrow in the view. Only where a feature makes several runs. | Proposed (S7) |

## Register of differences (tracked as UIS-n; none fixed)

Counts come from a text scan of the source at `d0ae894` (2027-01-01) over the add-ons and windows listed under "How this was made", not from running the windows. A count says how often a pattern is written, not how often a person sees it.

| ID | What differs | Where | The standard says |
|---|---|---|---|
| **UIS-1** | **Nine sliders set a value.** Display tab transparency (`config_panels.py:524`), Confidence at least (`annotator_analyse.py:274`), Autotune gate, retune speed and amount (`autotune_tab.py:284, 363, 367`), Towers aggressiveness (`towers_tab.py:227`), Heat map covers (`wb_testing_view.py:104`), LiDAR view opacity (`lidar_view_dialog.py:189`), reader speed (`pe_reader.py:186`). Twelve more move a position or time and are probably fine (see Decisions). | 21 `QSlider` in 19 files | S2: typed number |
| **UIS-2** | **Reverse and flip are written in eight wordings.** Tick "Reverse direction" (`pm_app.py:1353, 1395, 1584, 1594`, `part_repeat.py:172, 181`, `sketch_offset_ui.py:18`); "Reverse path direction" (`pm_app.py:1462`); tick "Flip" (`part_refgeo.py:315`, `asm_refs.py:415`, `fence_tab.py:898`); "Flip (aligned / opposite side)" (`assembly.py:3454`); a **push button** "Reverse" next to a tick "Look at the cut from the other side" (`sim_slice.py:231, 245`); "Flip upside down" (`beam_dialogs.py:98`), "Head on the inside (flip the head side)" (`physics_tab.py:1870`); and "Flip side to cut (keep what is inside)" (`pm_app.py:1376, 1475, 1525`) which is not a direction at all. | Part, Assembly, Fence, simulation | S3, S7: one tick, "Reverse direction"; "Flip" only for the side of a plane or a mate |
| **UIS-3** | **Five ways to give a direction.** Axis dropdown plus a picked edge (`part_repeat.py:159-170`), a picked edge or face (`asm_patterns.py:421`), an angle in degrees (`cfd_tab.py:670` "Direction (deg)", `sketch_text_ui.py` Angle), three numbers x, y, z (`solid_tab.py:954`), an axis dropdown (`fea3d/tabs.py:1007`). None has a Reference box. | Part, Assembly, CFD, 3D FEA | S7 |
| **UIS-4** | **Picking is a button in older panels**: "Pick axis in the view" (`part_preview.py:270`), "Pick face" (`:355`), "Pick" / "Pick edge" rows (`part_repeat.py:51-61`), "Use the selected edge" (`pm_app.py:1597`), "Pick line" (`dr_panels.py:694`), "Select nodes with a box" (`fea3d/tabs.py:622`). The Mate, Offset, Pattern, Text, Relation panels and the Fence Plane and Boundary steps use pick boxes. | Part, Drawings, 3D FEA | S5 |
| **UIS-5** | **Finishing is done four ways, and the buttons sit in three places.** The Part feature panels (extrude, revolve, pattern...) change the part as you type and have "✔ OK" / "✖ Cancel" **at the top** of the Properties tab (`pm_app.py:240-242`; Cancel undoes back to before the feature, `pm_cancel`). The sketch panels and the Fence plane have them **below the fields** (`sketch_offset_ui.py:65`), the Mate panel **between the pick boxes and the mate types** (`assembly.py:3405`). The glyph is spaced "✔ OK" in one place and "✔  OK" (two spaces) in the other eleven. Dialogs use plain "OK" / "Cancel" or `QDialogButtonBox` (151 mentions). "Apply" appears in four places (`page_break_tab.py:425`, `sh_panel.py:207`, `dr_panels.py:1375`, `trainer_split.py:226`). OK with nothing picked closes a sketch panel; in the Part tab OK always closes. | everywhere | S1; where the buttons sit needs a decision |
| **UIS-6** | **A tick is built two ways.** Caption on the left with a bare box on the right (`pm_app.py:1609` `check()`, `asm_refs.py:415`, `fence_tab.py:898`), or the text on the box (`sketch_offset_ui.py:55`, `assembly.py:3454`). | Part, Assembly, Fence | one: text on the box |
| **UIS-7** | **Caption left or above.** 179 `QFormLayout` (caption left) against the four files that use `_field` (caption above): `sketch_offset_ui`, `sketch_pattern_ui`, `sketch_text_ui`, `wb_partsheet`. | all | S15 (proposed) |
| **UIS-8** | **Four kinds of heading in a panel.** Step ribbon (Truss, Fence, Chain, FEA, Visualize steps); numbered `ui_kit.Section` (Mesh, PDF editor, Autotune, Sheets chart); `QGroupBox` (24 uses in 7 files, among them the Settings and Units dialogs; not in the design principles); a bold label (`assembly.py:3389` `<b>Mate</b>`); `QTabWidget` (49). | all | S14 |
| **UIS-9** | **The formula popup is in the Part window only.** `suggest.attach` is called 7 times in 6 files, all Part window and sketch files. The Assembly number boxes take a formula (tooltips at `assembly.py:2346, 3438, 3578`) without the list of names; no generator panel offers it. **75 spin boxes** (30 double, 45 integer) in 32 files take numbers but not formulas. | Assembly, generators, simulation, Visualize | S2 |
| **UIS-10** | **Angle units are written three ways**: "(deg)" 47, "(degrees)" 14, "(°)" 7. | all | decide one |
| **UIS-11** | **Three dots or one character**: "..." in 97 labels, "…" in 15 (`dc_gate_dialog.py` 11, Annotator 4). | Documents, Annotator | S9: three dots |
| **UIS-12** | **Title case in the Part end conditions**: "Mid Plane", "Through All", "Up To Face" (`pm_app.py:1345`, `part_preview.py:345, 347`). | Part | S9: sentence case |
| **UIS-13** | **Fixed "(mm)" labels that may not follow File > Units**: 21 in the Gear generator (`gearsys_page.py`, a file that never imports `unitctl`), 5 in the Workbench example (`wb_example.py`). The scan cannot say whether the values convert; to check by running them in inches. | Part generator, Workbench | S8 |
| **UIS-14** | **Hotkey in a button label**: "Select facets  (key S)" (`mesh/viewer.py:202`), "Mirror (F)" (`circuits_tab.py:327`). | Mesh, Circuits | S11 |
| **UIS-15** | **Error and warning colours**: five reds for one meaning (`#B00020`, `#C00000`, `#B3261E`, `#C0392B`, `#D62828`) and several oranges. Already GEN-5; listed so the standard and the register agree. | all | S12 |

## Decisions (mine to ask, yours to make)

1. **Sliders that scrub** (time, frame, layer, cut position): keep them, since the value is a place in a sequence, not a setting? That is 12 of the 21 (`cfd_tab`, `thermal_tab`, `thermal3d_tab`, `coupled_viz`, `render_studio` video track, `ctl_dyn_section`, `annotator_backfill`, `wb_slicer` layer, `mesh/viewer`, `fea3d/tabs` and `meshtab` cut, `cfd3d_tab` slice). The nine in UIS-1 would become typed numbers.
2. **Where ✔ OK / ✖ Cancel sit** (UIS-5): at the top of the Part tab, below the fields (the sketch panels), or between the boxes and the types (Mate)? And do dialogs keep their own buttons?
3. **Caption above or on the left** (UIS-7) for property forms, not only pick panels.
4. **One word for an angle** (UIS-10): "(deg)" is the most used.
5. **Reverse direction, Reference and per-run flip** (S7) as written under "Reverse direction and Reference".
6. **Icon buttons or names**: S4 says a list with nothing to see is a dropdown of names. The Mate types, Relation types and Supports / Loads are icon buttons today (approved 2026-12-11) because the picture tells them apart. Keep those as they are?

## How this was made and what it can't tell

Scanned: the Part window and sketch files, Assembly, the Truss, Fencing and Chain generators, the Part generator and parametric studies, the 1D / 2D simulation windows, 3D FEA, CFD, thermal, Coupled, Mesh, Visualize, Workbench / Sheets / Documents, Drawings and the other add-ons, 17 groups, 457 files and about 235,000 lines, by pattern search plus reading the panels named above. Not done: opening each window and looking; checking the pages of the add-ons in `parked_addons/`; reading every file in the Workbench, Sheets and Annotator groups (they were counted, and only the findings above were read). A pattern that is written in one way in the code can still look different on screen, and the reverse.
