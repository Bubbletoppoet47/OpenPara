# Design: the icons (one drawing for one idea)

Asked for by Ian, Fri 2026-12-11 23:49-23:53, as stage 4 of "go for stage 1 through 4": redo the icons to the conventions the industry's programs use, in the OpenPara look, with accuracy and a professional look as the main aim. The Part and Assembly feature-tree icons stay as they are (his words, 23:50). The FEA / CFD, Sheets and Documents icons were a lighter pass (23:51). Visualize was added to the full pass (23:53).

Every drawing is **original** (drawn here on the 24 x 24 grid of `icon_kit.py`; no other program's artwork was copied or downloaded). What is borrowed is the *metaphor*, which is common property: a page with a folded corner for New, a folder for Open, a diskette for Save, a hooked arrow for Undo, scissors, two pages and a clipboard, the cube with one face lit for a standard view, the arrowed extension lines of a dimension, the "target" of a concentric relation, and so on.

## What was found

The set was already close to those metaphors. The real faults were of another kind, and those are what was fixed:

1. **The same idea was drawn twice, or three times, in different ways.** Save, Open, Undo, Redo, Delete, Fit, the pointer and the six standard views each existed once in Drawings, once in 2D Assembly and (the file ones) once in Sheets, and Documents drew its own in another technique. Relations (coincident, parallel, ...) existed as a sketch drawing, a 2D Assembly drawing and a 3D mate. The Trainer, the Motor and the Study had one picture in the tab strip and another on the Workbench.
2. **A few pictures were unclear or off the convention:** the Drawings "Orientation" (a grey bar on a square), the radius dimension (a square with an arrow), the smart Dimension looked the same as the horizontal one, the three axonometric cubes had a purple top (purple means simulation), the Wrap icon looked like a database, the Equations panel tab was "= X" while the tree shows a sigma, the Motor tab was a target, the Study tab a table of runs while the block is a set of sliders, Refresh was purple although it is not a simulation.

## What changed

| Where | Change |
|---|---|
| **`icon_common.py` (new, core)** | One drawing each of: New (page, folded corner, plus), Open, Save, Save as, Undo, Redo, Delete, Fit, Refresh, Cut, Copy, Paste, the pointer, the six standard views, the three axonometric views, the five display styles. Registered as `c_<name>`; every family keeps its own keys (`dr_undo`, `a2_undo`, `s_undo`) and points them at the same drawing with `icon_common.alias`. |
| Drawings (`dr_icons.py`) | New, pointer, Refresh and the three axonometric views are the shared ones (axonometric: blue top, not purple). **Redrawn:** Dimension (a block with a dimension over it, so it is not the horizontal one), Radius (an arc with a radius arrow from its centre), Orientation (a cube with a turn arrow). 47 of 56 kept. |
| 2D Assembly (`a2d_icons.py`) | Pointer, Undo, Redo, Save, Delete, Fit, Rebuild (= Refresh) and the six views are the shared ones. **Its relations are the sketch's** (`sketch_rel_icons`) **in assembly teal** (a relation of 2D Assembly is the same idea as one of a sketch), Relation is the mate picture of the 3D assembly, Pin is teal. 19 of 33 kept. |
| Sheets (`sh_icons.py`) | New, Open, Save, Save as, Paste, Cut, Copy, Undo, Redo, Refresh (of the study) and Remove are the shared ones. 54 of 56 kept (the Excel-like ones, B / I / fill / decimals / rows / columns / charts / pictures, are the office conventions already). |
| Documents (`dc_icons.py`) | Open, Save, Save as, Undo, Redo, Cut, Copy and Paste are the shared kit drawings (they were hand-painted flat shapes with a different Undo). The text ones (B I U, lists, alignment, tables) are Word's conventions and stay. |
| Core | `select` and `sel_general` are the one pointer. **Wrap** is a cylinder with a label wrapped round it. **Equations panel tab** is the sigma of the tree. |
| Tab strip and Workbench | **Motor** (a circle with an M), **Trainer** (a network), **Study** (sliders): the tab icon and the Workbench block are now the same drawing (`wb_kit.TWIN`; also Truss, Annotator, Mesh). |
| Visualize (`vis_icons.py`) | Scene is the model with an arrow for which way is up. The other seven (material ball, sun, spot light, floor, camera, eye, picture) are the usual pictures and stay. |

## Kept as they were, and why

Mates (12), the selection filters (5), the sketch relations and dimensions (18), the sketch tools and the tools that have a ribbon button (line, circle, arc, spline, slot, polygon, fillet, trim, offset, mirror, ...), the simulation step icons of stage 3 (30), the loads and supports (17), the FEA / CFD icons, the Workbench blocks and status marks: each was checked against the usual picture for the idea and already is it. Not touched at all: the Part and Assembly feature-tree and ribbon icons (`icon_set.PICKS` without the `tab_*` entries), the logo and the installer icon.

## Colour means one thing

Blue is the thing being made or the main action (features, sketch, new, save, undo), red is cut or delete, amber is reference and measurement (planes, dimensions), teal is assembly, purple is simulation and rendering, green is done / check, grey is configuration or a tool, magenta is data and AI. A hue belongs to a drawing, so the same picture is the same colour wherever it is.

## Before and after

`1-drawings.png`, `2-assembly2d.png`, `3-panels.png`, `4-visualize.png`: every icon of the family at 64 px, with its 24 px and 16 px size, marked *kept* (green) or *changed* (amber, with the old one to its left). They are rendered by the program's own icon kit.

## Where

`icon_common.py`, `icon_kit.py` (`_ensure` registers it), `icon_shapes.py`, `icon_set.py`, `dev_addons/{drawings/dr_icons.py, assembly2d/a2d_icons.py, sheets/sh_icons.py, documents/dc_icons.py, workbench/wb_kit.py}`, `addons_src/render/vis_icons.py`. Tests: `test_icon_kit.py` (the shared drawings are one drawing under every key).

## Block icons chosen one by one

The Workbench block icons chosen on 2026-12-20 to 21 (beams, Part, assemblies, Sheets, PDF, Controls, Circuits, Motor, Visualize, Truss, Fence) are saved in [`block-icons/`](block-icons/README.md). They are not applied to the program yet.
