# Design: the Fencing Generator add-on (wire mesh moved out of the Part Generator)

Asked for by Ian, Sat 2026-12-12 23:48: "right now in the part generator, we have the stuff for like chicken wire and welded wire, fencing ... I actually want that to be its own add-on, because then the workflow would be essentially the parts with like the 3D or 2D sketch, and then we can go to trusses, and then you would have this other fencing add-on that would accept ... an assembly input, and it would also output just another assembly ... it lives specifically in its own environment." He read the plan and answered at 23:57: "That is a perfect plan. Go ahead and change the code. I want you to please test it or run the tests on the computer so that you have access to more cores, and then push to dev." Built the same night (`FNC-1`). It replaces the wire mesh of `PRT-3` / `PRT-4` (`../wire-mesh/README.md`, which still describes the geometry and the raw edge, both unchanged).

## The workflow

Part (3D or 2D sketch) -> Truss Generator -> **Fencing Generator** -> Assembly. Fencing Generator takes an assembly in and gives an assembly out.

- **Input**: a part, an assembly or a truss. In the Workbench the block wired into the Fencing Generator block's **Source** cell (a Part, an Assembly, a 2D Assembly, a Truss Generator or another Fencing Generator block); on its own, the window's *Input* button (the parts and assemblies open in other tabs, or a `.gpd` / `.gpa` file). The input is kept **inside** the fence project (`source.gpa`, a part is wrapped as an assembly of one component), so the project never depends on a file somewhere else.
- **Output**: one assembly, **the frame and the fence together, in the frame's own coordinates**. Each mesh panel is a component, a **part** with one `fencemesh` feature, fixed at the origin. The *Output* switch in the window has **Frame and fence** (the default) and **Fence only**. *Save assembly* writes a `.gpa` with everything inside it (no file names).
- **Fence project**: its own folder `<name>.fence` with `project.json` (format `openpara-fence`: the panels, their picks and parameters) and `source.gpa`; its own tab (kind `fence`), opened from *File > Open*, from *Add > Fencing Generator* in a part or assembly window (the part or assembly on screen becomes the input), or from a Workbench block.

## The window (`fence_tab.py`, `fence_view.py`, `fence_icons.py`)

Rebuilt on Sun 2026-12-13 (`FNC-3` to `FNC-6`; Ian, 14:10 to 14:23: "the top ribbon ... allows us to go into the side panel", "more explicit in terms of selection, like with mates", "the assembly you import is grayed out ... the full visualization", "a show drop down ... to see planes", "each edge its own offset", "height and width" for welded mesh and chain link).

**Layout.** A **ribbon** on top (`ui_kit.StepRibbon`: **Input, Plane, Boundary, Offset, Pattern, Output**), under it the **side panel** (left: the panel list, the prompt line, the step page) and the **3D view** (right). A click on a ribbon step shows that step's boxes (`StepStack`, one persistent page per step, rebuilt when the panel changes); the steps are not a wizard (any order, the numbers are always live). **Several panels** in one project, each with its own plane, boundary and pattern.

**Selection, as in the mates** (`mate_slots.PromptBar`, `SlotBox`): the prompt line says what to pick; the **Plane** box and the **Boundary** (*Outline* edges and faces, or *Tubes*) box show what is picked, with a remove button; the face, edge or plane under the cursor **lights up before the click** (a hover layer); a **General / Edge / Face** selector narrows the pick; a click that cannot be used writes a **red refusal line** that says why (wrong kind of face, a plane while the boundary is asked, an edge in a tube pick, an eaten area) and changes nothing; **Esc** leaves the pick; a click on a picked edge takes it out. A pick is stored as before (component id and the persistent face / edge reference, 2 mm tolerance), so it survives a changed input.

**The input is drawn in full** (parts and assemblies as in their own windows, with their colours, not grey); **Fade the input** (Show menu) pales it. **Show drop-down** (as in the part and assembly windows): **Planes** (default on) draws the **base planes** (Front, Top, Right) and the **assembly's reference planes**; either can be picked as the plane of a panel (a reference plane is stored as `{"k": "aref", ...}` with its id, so it follows the reference plane; one that is gone or suppressed is refused on that panel with a message). Where a plane and a face are under the cursor the nearer wins; with Planes off only faces are picked. *Fit* fits the input bodies, not the plane squares. The Show choices are kept in the settings (`fence_show_planes`, `fence_show_fade`).

**Offset step.** One **general offset** (inward positive, outward negative, number or formula, any unit) and, for an outline made of picked edges or faces, **one box per edge** (blank = the general offset): the offset is **square to the edge, in the plane**, so a **vertical edge moves sideways** and a **horizontal edge up or down**, an inclined edge square to itself. The edge whose box has the focus lights up in the view. The value is stored in the pick (`"off"`). The corners are the **mitre** intersections of the moved sides; sides that lie on one line give a step, a very sharp corner a bevel. A side moved past the sides next to it, or an offset that eats the area, is **refused with a message** (`wiremesh.offset_ring_each`, `offset_region_each`; `fence_core.edge_insets`, `edge_note`). Tube centres keep one offset.

**Pattern step.** Welded mesh and chain link have **Opening width** and **Opening height** (blank = the mesh size as before; width alone = square; the box shows the default and only what is typed is stored, `mesh_w` / `mesh_h`). Welded: the two families at the width and the height. Chain link: the diamond has the diagonal widths W x H, the two families at +/- atan2(H, W), spacing W x H / hypot(W, H); the mesh size is still the side of the old square diamond (W = H = mesh x sqrt 2), so a blank opening is the old picture. **A chain link is still a straight-wire diamond lattice**, not the zigzag, hooked wire of real chain link. Chicken wire does not take them. **Chicken-wire picture:** the twisted side is drawn with a smoothstep twist (`wiremesh.twist_profile`, ramp over a fifth of the twisted length at each end), strands that leave the joint on the line of the side and spread to lie round each other, a ball at every bend (not in the coarsest level of detail), and a level of detail for big panels; the solids of FNC-1 are unchanged.

**Output step.** *Frame and fence* or *Fence only*, *Save assembly*, and the Workbench / Part-window entry points as before.

## The wires are solids now (`FNC-1`)

The wire mesh of the Part Generator was a picture. In Fencing Generator every wire is a **solid**, so the fence is in the section, the mass properties, the BOM, STEP / STL and the picks of an assembly.

- A wire is a **six-sided prism** with the **same cross-section area as the round wire** (plain wire: R = r * sqrt(2 pi / (3 sqrt 3)); the twisted side of chicken wire carries the helix length: R = r * sqrt(4 pi * helix / (3 sqrt 3))), its flats facing the plane normal so that welded families lie one on the other. Round wires would make 3 to 10 times the faces and the time for nothing the eye or the mass can tell; the measured mass of the solids equals the mass of the mesh data (2.159 kg against 2.159 kg for a 2400 x 1200 welded panel; 6.389 against 6.392 kg for chicken wire).
- One template prism for each (length rounded to 0.01 mm, R rounded to 0.001 mm), then moved to every wire's place, so thousands of equal wires share one shape. A 2400 x 1200 chicken-wire panel with a 50 mm mesh is 4,060 wires: solids in 0.8 s, tessellation (the first picture) about 7 s (81 thousand triangles); a 25 mm mesh is 15,991 wires, solids 3.2 s, tessellation 27 s (320 thousand triangles).
- **Limit: 20,000 wires for a panel that is turned into solids** (`MAX_SOLIDS`). A bigger panel is still shown in the window (the light picture) but is **left out of the output with the message** (use a larger mesh size or split the panel).
- The **raw edge** of Ian's rule is kept: the wires are cut at the boundary and nothing is added round it.

## How a panel travels: a part with one `fencemesh` feature

A panel in the output assembly is a normal part document whose only feature is a `fencemesh` feature holding the **recipe** (the plane frame, the closed region rings and the parameters, as text). The wires are made again when the part is rebuilt, by the Fencing Generator add-on. So:

- the output assembly is **self-contained** and small (recipes, not 4,000 solids per panel);
- a part that holds a fence panel **opens without the add-on**: the feature says *this feature was made by the Fencing Generator add-on, which is not installed (File > Add-ons)*, and the recipe is kept in the file;
- the Part window shows a short read-only summary for such a feature (type, pattern, area, wires, mass) - nothing to edit there: the panel is edited in the Fencing Generator window.

Core change (small and general): `ext.KIND_ADDON = {"partgen": "partgen", "fencemesh": "fence"}` maps a feature kind to the add-on that builds it; `pm_model.Document.run` builds a kind of that map through `ext.feature(kind)["build"]` (or raises the message above); `pm_app.py` shows `addon_feature_panel` for them; `ext.OPTIONAL` has the Fencing Generator entry. The Part Generator no longer has any wire mesh code.

## The Part Generator is gears only again

`partgen.PART_TYPES` has the four gears. An older part file that holds a feature of type **Wire mesh** still opens: it builds (the part is **unchanged** by it: the old mesh added no solid), and its panel says *The wire mesh is not made in the Part Generator any more: it is made in the Fencing Generator add-on*. The old mesh data stays in the file but is **inert** (not drawn, not converted): to get the fence, make the panel again in Fencing Generator from the part. Not converted automatically on purpose (the old picks pointed at faces of the part itself, and the new project works on an assembly).

## Workbench block (`dev_addons/workbench`)

Kind `fence` ("Fencing Generator", group Component Tools, saved on its own as `.fence`): cells **Source** (import, optional, one wire; takes `geometry`, `truss` or `fence`) and **Fencing Generator** (data; gives `fence`). The Assembly and 2D Assembly **Parts** cells take `fence` like `truss`: a wired fence is offered by *Insert Component* as **Fences** (linked: the component follows the block, Refresh renews it). Refresh on the Source cell reads the wired block again - with the window open it keeps the panels and the picks that still find their faces, with the window closed the block's files are updated - and whatever is wired to the Fencing Generator cell follows (an assembly that took it linked is renewed by its own Refresh). A fence can take another fence as its input (a second layer, a gate). A `.fence` folder dropped on the Workbench is imported as a block. Files: `wb_project.py` (the kind and the accepted wires), `wb_tools.py` (`FenceHook`, `fence_assembly`, `FenceAdapter`), `wb_parts.py` (`block_object`, `project_sources`, the Fences mode), `wb_import.py`, `wb_kit.py` / `wb_icons.py` / `icon_set.py` (the icon `tab_fence`: a frame with a diamond lattice).

## Where the code is

`addons_src/fence/`: `addon.json`, `wiremesh.py` (the geometry, moved from the Part Generator; per-edge offsets, openings and the twist profile added by FNC-4 to FNC-6), `fence_core.py` (project, input, picks, panels, wires as solids, output; no Qt), `fence_ext.py` (the `fencemesh` feature, *Add > Fencing Generator*), `fence_tab.py` (the window: ribbon, side panel, prompt, slots), `fence_view.py` (the 3D view: Show bar, hover, plane picking), `fence_icons.py` (the ribbon icons). Tests: `test_fence_mesh.py` (the geometry), `test_fence_core.py`, `test_fence_tab.py`, `test_wb_fence_link.py`, `test_partgen.py` (the moved mesh), `test_addon_ext.py`.

## Tubes with crimped ends (FNC-8)

![A rail with crimped ends meets a post: the middle line before and after](8-crimped-ends.png)

In tube mode ("Tube centre") the boundary is the middle lines of the picked tubes. A tube picked by its round face gave a line from the face's own vertices, so with the Truss Generator's **Crimped ends** (TRS-10: the pipe is lofted to an oval at each end, curved faces) the line stopped where the round part stops, about 70 mm short of the post it joins on the 4 Rail Combo Panel. The run-on past each end (one tube width) did not reach the post's middle line (a 38 mm gap) and the fence said the lines "do not close up around an area".

`fence_core._tube_reach` now looks at the faces that share an edge with the picked round face (`naming.face_neighbours`, found once per body). A neighbour that is not flat and not round (the crimp's loft) and lies within 3 tube radii of the axis moves the end of the line to its own far end, if that is not more than 4 tube widths past the round part (`CRIMP_REACH`). The line only grows. The existing run-on then crosses the post's middle line and the part of it past the crossing is dropped when the area is found, as it always was. A plain tube, flat ends, a mitre or a cope are unchanged.

Tube mode picks: the round face of every tube of the outline. Not changed: the curved face of the crimp itself is still refused as a pick. Test: `test_fence_crimp.py`. Issue entries: FNC-8 (done), FNC-9 (limit).

## Not done (`FNC-2`)

See `../../ISSUES.md` (`FNC-2`, `FNC-7`): not seen on Ian's screen, picks tested by projected pixel and not by a mouse, the old mesh features are inert, the 20,000-wire limit, prism wires, a chain link that is a straight-wire diamond lattice, per-edge offsets only on outline edges and faces (refused where a side is moved past its neighbours), and what the fence does not do yet (no clamps or posts, no gates, the wires are not tied to the frame by mates).
