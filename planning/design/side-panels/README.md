# Design: the ribbon opens a side panel, and the work is done in the panel

Asked for by Ian, Fri 2026-12-11 23:27-23:53, in stages. **One format for every window**: the ribbon along the top holds the steps (a plain button each, no drop-downs); pressing one opens that step in the panel on the left; the panel is where the inputs are. The Mate panel of an assembly (WB-4, `assembly.py` `show_mate_panel`) is the model; its parts are reused (`mate_slots.py`: the prompt line, the labelled pick boxes), so every window looks and behaves the same.

## Stage 1: Add Relation and Dimension in a Part sketch (`PRT-1`)

Before: both ribbon buttons had a drop-down; you chose a type from the list and the program then waited for clicks with nothing on screen saying what it wanted; a dimension's value was asked in a pop-up.

Now:

- **Two plain ribbon buttons**, Add Relation and Dimension. Pressing one opens the Properties tab's panel, titled *Add Relation* or *Dimension*, with **no type chosen**. The button is lit while its panel is open. The tab's own OK / Cancel are hidden meanwhile (the panel has its own).
- **The panel, top to bottom:** a green *added* line (after an OK); the prompt line with the step ("Pick the second line", "2 of 2"); one labelled box per item the type needs; for a dimension the value; OK / Cancel / Clear picks; the types as buttons with icons (two columns); the type's one-line help; a red line for a refused click, an amber one for a relation that conflicts.
- **Boxes.** Horizontal, Vertical, Length: *Line or first point* (a line fills the only box, a point asks for a second); Parallel, Perpendicular, Collinear, Angle: *First line*, *Second line*; Coincident, Tangent, Midpoint: *First item*, *Second item*; Concentric: *First circle or arc*, *Second circle or arc*; Fix: *Point*; Radius, Diameter: *Circle or arc*; Pierce: *Point of this sketch*, *Item of another sketch*; **Equal takes as many as you like**, a new empty box after each pick. The teal box is the one waiting; a click on a box makes it the one the next click on the sketch goes into (to pick it again); its cross drops the pick; clicking a picked item in the sketch takes it back. A click that fits nothing is refused and the red line says what to pick instead; a full type refuses a further click and says so (it never replaces silently). Picked items are lit in the sketch.
- **Items already selected** when the button is pressed go into the boxes (those that fit; the rest are left out, and the red line says how many).
- **Types.** With no type chosen any item can be picked, as long as some type could still take them. Choosing a type keeps the picks it takes and drops the rest (the red line says how many). The button of another group (Dimension while Add Relation is open) switches the panel and keeps the picks that fit.
- **OK** adds the relation or dimension and **keeps the panel open** (same type, empty boxes, green line); **OK with nothing picked closes it**; **Cancel** closes it (what was added stays); **Esc** drops the picks, and with none closes the panel; choosing any other sketch tool closes it; leaving the sketch closes it. One Undo step per OK.
- **A dimension's value is typed in the panel**, not in a pop-up: a number (in the current unit), a name (makes a symbol) or a formula (`Width/2`), shown as what the geometry measures now; *Driven* turns the box into the dimension's name and the dimension only measures; for two lines that cross, two radio buttons (acute / obtuse) with the angle of each, the chosen sector lit in the sketch, replace the "Which angle?" pop-up. Enter in the value box is OK.

Where: `sketch_rel.py` (the rules, no Qt), `sketch_rel_ui.py` (the panel's widgets), `sketch_rel_icons.py` (18 drawings, `sr_<type>`, registered by the icon kit), `SketchEditor.panel_*` (state), `pm_app.py` (`relation_panel`, `show_props`). Tests: `test_sketch_panel.py`.

## Stage 2: Visualize (`VIS-2`) and Stage 3: the FEA / CFD windows (`SIM-1`)

Added to this note as they are built.
