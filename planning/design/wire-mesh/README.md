# Design: the Part Generator in a side panel, and the Wire mesh part

> **2026-12-13: the Wire mesh moved out of the Part Generator into the Fencing add-on** (`../fencing/README.md`, `FNC-1`): an assembly in, an assembly out, and the wires are solids now. What this note says about the geometry (the plane, the boundary, the tube centre, the offset, the patterns, the raw edge) is unchanged; what it says about the mesh being only a picture, and about where the code is, is out of date.

Asked for by Ian, Sat 2026-12-12 08:01 ("the part generator ... open up the side panel ... a new general part, which would be like chicken wire or wire fencing"). He saw four concept renders (`1` to `4` in this folder, drawn from a scratch prototype, **not** from the program; they show a border wire all round the mesh, which he said is wrong and which is not built) and answered at 08:16: "the first version should cover plane and edge boundary offset. It should also include the tube center. Tube side ... was a little bit too much ... the tube center plus an offset ... the edges aren't raw ... if you cut it, there's gonna be this raw edge ... I don't want you to represent it, but I do want it to be that raw edge ... go for it. Test locally ... push to dev." Built the same morning (`PRT-3`, `PRT-4`). `5` and `6` are off-screen renders of the **built** panel and view (a welded square-tube frame, 600 x 400, tube centre, 20 inward; then the three patterns close up): the raw cut at the boundary is the thing to look at. They are not screenshots from Ian's Windows screen.

## The Part Generator is a panel (`PRT-3`)

- The ribbon button *Part Generator* adds a part feature and opens **its panel in the left column of the Part window**, with the usual OK and Cancel. The window with its own 3D preview is gone. A gear is shown **faded blue in the main view** while its panel is open, exactly as an extrude is; OK keeps it, Cancel takes it back (the whole part, however much was typed).
- Top of the panel: **Part type** (Spur, Helical, Herringbone, Ring gear; Wire mesh). It can be changed while the part is new; each type keeps what was typed for it. A part that is already there keeps its type. The name follows (`Spur-gear1` becomes `Helical-gear1`).
- Gear boxes are the Part window's own number boxes (formulas, Globals, units, live). *Advanced* and *Placement* fold. The numbers worked out (pitch diameter and the rest) and the warnings are under *Calculated* and follow every change.
- **Gear systems stays a window**, opened from a *Gear systems...* button (only while a part is new). It is a calculator that makes several parts, one tab each, with its own 3D preview; folding that into the panel was not done. When it makes the parts, the empty part it was opened from is dropped. The new parts open with their Part Generator panel showing.
- Where: `addons_src/partgen/partgen_panel.py` (the panel), `partgen_ext.py` (build, tool for the preview, edit, pick, draw), `partgen_dialog.py` (now only `GearSystemsDialog`). Core: `ext.py` (four new optional hooks `tool`, `pick`, `pick_tree`, `draw`), `pm_app.py` (`partgen_open`, `partgen_pick`, `draw_partgen`; **Cancel on a new feature now goes back to before it, however many edits were made in its panel**; a box with a stored value (`store=`) is live too), `part_preview.py` (a part-generator feature is previewed), `pm_model.py` (`doc.ext_out`).

## Wire mesh (`PRT-4`)

A wire mesh is **not a solid**. The feature leaves the part's solid as it is and keeps the mesh as data (`doc.ext_out`), drawn as a light picture of the wires. It does not take part in the section, the mass properties, the selection, the BOM or the STEP export in this first version (`PRT-5`).

**How it is defined** (the panel, top to bottom):

1. **Where**: the **Plane** box (click a plane or a flat face) and the **Boundary** box (click edges or flat faces), **Boundary from** *Outline* or *Tube centre*.
   - *Outline*: the edges, or the outlines of the flat faces, you pick close up into the area (holes inside it stay holes). Every edge of the outline has to be picked; the status says when it does not close.
   - *Tube centre*: pick the tubes. A tube is its **flat face that lies along the plane** (the middle line is the long way through the face), its **round face** (the axis), or - for a welded frame, whose top is one ring-shaped face - the **frame's top** (the middle line all round the ring; each side through the middle of its own tube). The mesh spans the middle lines.
   - Click a pick again to take it out. Clicking a box makes it the one that waits; its cross empties it. Each pick is one step of Undo.
2. **Offset**: a length (formulas and units as everywhere) and *Inward* / *Outward*. The tube centre plus an offset gives "the opening between the tubes" (half the tube width inward) or "out to the tube's outside" (half the width outward). A negative offset goes the other way. An offset that eats the whole area is refused with a message.
3. **Pattern**: *Chicken wire* (twisted hexagons), *Welded mesh* (wires crossing at right angles), *Chain link* (a diamond weave); **Mesh size**, **Wire diameter**, **Turn the pattern by**. *Advanced*: twists per side, and *Show the twists* (the twisted wires drawn as two strands).

**The edge is raw (Ian's rule).** The mesh is the pattern cut at the boundary, nothing more: **no wire is added round the edge**, the wires simply stop where the cut is. A welded mesh is a set of loose sticks, a chicken wire has cut hexagon sides with loose ends, as the real material would after cutting, so each is tacked on one by one. The *Calculated* block counts them (**Loose cut ends**). `test_wiremesh.py` and `test_wiremesh_ui.py` check that no wire lies along the boundary and that every wire ends inside it or on it.

**Calculated**: mesh area, wire in the mesh (length), wires (pieces), loose cut ends, open area, mass (from the part's density and the wire diameter, in the current units).

**In the view**: blue while the panel is open (like an added body), steel afterwards; the plane and boundary picks are orange; the area the mesh covers (after the offset) is outlined in teal.

Where: `wiremesh.py` (the geometry: area from edges or tube middle lines, offset, the three patterns, the raw cut, the picture; numpy and scipy only, because the release has no shapely), `wiremesh_feature.py` (picks to area, cache, drawing, the click), `partgen_panel.py`.

## Not done (`PRT-5`)

See `../../ISSUES.md`: real wire solids, the section, mass and BOM, the exact look of a twist, L- and U-shaped tube faces, uneven tubes within one side, not seen on Ian's screen.
