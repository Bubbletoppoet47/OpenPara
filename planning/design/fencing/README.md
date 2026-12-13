# Design: the Fencing add-on (wire mesh moved out of the Part Generator)

Asked for by Ian, Sat 2026-12-12 23:48: "right now in the part generator, we have the stuff for like chicken wire and welded wire, fencing ... I actually want that to be its own add-on, because then the workflow would be essentially the parts with like the 3D or 2D sketch, and then we can go to trusses, and then you would have this other fencing add-on that would accept ... an assembly input, and it would also output just another assembly ... it lives specifically in its own environment." He read the plan and answered at 23:57: "That is a perfect plan. Go ahead and change the code. I want you to please test it or run the tests on the computer so that you have access to more cores, and then push to dev." Built the same night (`FNC-1`). It replaces the wire mesh of `PRT-3` / `PRT-4` (`../wire-mesh/README.md`, which still describes the geometry and the raw edge, both unchanged).

## The workflow

Part (3D or 2D sketch) -> Truss Generator -> **Fencing** -> Assembly. Fencing takes an assembly in and gives an assembly out.

- **Input**: a part, an assembly or a truss. In the Workbench the block wired into the Fencing block's **Source** cell (a Part, an Assembly, a 2D Assembly, a Truss Generator or another Fencing block); on its own, the window's *Input* button (the parts and assemblies open in other tabs, or a `.gpd` / `.gpa` file). The input is kept **inside** the fence project (`source.gpa`, a part is wrapped as an assembly of one component), so the project never depends on a file somewhere else.
- **Output**: one assembly, **the frame and the fence together, in the frame's own coordinates**. Each mesh panel is a component, a **part** with one `fencemesh` feature, fixed at the origin. The *Output* switch in the window has **Frame and fence** (the default) and **Fence only**. *Save assembly* writes a `.gpa` with everything inside it (no file names).
- **Fence project**: its own folder `<name>.fence` with `project.json` (format `openpara-fence`: the panels, their picks and parameters) and `source.gpa`; its own tab (kind `fence`), opened from *File > Open*, from *Add > Fencing* in a part or assembly window (the part or assembly on screen becomes the input), or from a Workbench block.

## The window (`fence_tab.py`)

Left: the panel list and, for the selected panel, the same boxes as the old Wire mesh (**Plane**, **Boundary** with *Outline* or *Tube centre*, **Offset**, pattern, mesh size, wire diameter, angle, *Advanced*, *Calculated*). Right: the input in a 3D view (*Fade the input*, Iso / Top / Front / Side / Fit); clicks pick the plane and the boundary exactly as in the Part Generator (a flat face, or edges; a click on a picked edge takes it out; *Or use* a plane of the assembly: Front, Top, Right). **Several panels** in one project, each with its own plane, boundary and pattern. A pick is stored as a component id plus the same persistent face / edge reference the assembly mates use (centre, normal, 2 mm tolerance), so a pick **survives a changed input** (a longer truss, a moved part); a pick that no longer finds its face says so on that panel only.

## The wires are solids now (`FNC-1`)

The wire mesh of the Part Generator was a picture. In Fencing every wire is a **solid**, so the fence is in the section, the mass properties, the BOM, STEP / STL and the picks of an assembly.

- A wire is a **six-sided prism** with the **same cross-section area as the round wire** (plain wire: R = r * sqrt(2 pi / (3 sqrt 3)); the twisted side of chicken wire carries the helix length: R = r * sqrt(4 pi * helix / (3 sqrt 3))), its flats facing the plane normal so that welded families lie one on the other. Round wires would make 3 to 10 times the faces and the time for nothing the eye or the mass can tell; the measured mass of the solids equals the mass of the mesh data (2.159 kg against 2.159 kg for a 2400 x 1200 welded panel; 6.389 against 6.392 kg for chicken wire).
- One template prism for each (length rounded to 0.01 mm, R rounded to 0.001 mm), then moved to every wire's place, so thousands of equal wires share one shape. A 2400 x 1200 chicken-wire panel with a 50 mm mesh is 4,060 wires: solids in 0.8 s, tessellation (the first picture) about 7 s (81 thousand triangles); a 25 mm mesh is 15,991 wires, solids 3.2 s, tessellation 27 s (320 thousand triangles).
- **Limit: 20,000 wires for a panel that is turned into solids** (`MAX_SOLIDS`). A bigger panel is still shown in the window (the light picture) but is **left out of the output with the message** (use a larger mesh size or split the panel).
- The **raw edge** of Ian's rule is kept: the wires are cut at the boundary and nothing is added round it.

## How a panel travels: a part with one `fencemesh` feature

A panel in the output assembly is a normal part document whose only feature is a `fencemesh` feature holding the **recipe** (the plane frame, the closed region rings and the parameters, as text). The wires are made again when the part is rebuilt, by the Fencing add-on. So:

- the output assembly is **self-contained** and small (recipes, not 4,000 solids per panel);
- a part that holds a fence panel **opens without the add-on**: the feature says *this feature was made by the Fencing add-on, which is not installed (File > Add-ons)*, and the recipe is kept in the file;
- the Part window shows a short read-only summary for such a feature (type, pattern, area, wires, mass) - nothing to edit there: the panel is edited in the Fencing window.

Core change (small and general): `ext.KIND_ADDON = {"partgen": "partgen", "fencemesh": "fence"}` maps a feature kind to the add-on that builds it; `pm_model.Document.run` builds a kind of that map through `ext.feature(kind)["build"]` (or raises the message above); `pm_app.py` shows `addon_feature_panel` for them; `ext.OPTIONAL` has the Fencing entry. The Part Generator no longer has any wire mesh code.

## The Part Generator is gears only again

`partgen.PART_TYPES` has the four gears. An older part file that holds a feature of type **Wire mesh** still opens: it builds (the part is **unchanged** by it: the old mesh added no solid), and its panel says *The wire mesh is not made in the Part Generator any more: it is made in the Fencing add-on*. The old mesh data stays in the file but is **inert** (not drawn, not converted): to get the fence, make the panel again in Fencing from the part. Not converted automatically on purpose (the old picks pointed at faces of the part itself, and the new project works on an assembly).

## Workbench block (`dev_addons/workbench`)

Kind `fence` ("Fencing", group Component Tools, saved on its own as `.fence`): cells **Source** (import, optional, one wire; takes `geometry`, `truss` or `fence`) and **Fencing** (data; gives `fence`). The Assembly and 2D Assembly **Parts** cells take `fence` like `truss`: a wired fence is offered by *Insert Component* as **Fences** (linked: the component follows the block, Refresh renews it). Refresh on the Source cell reads the wired block again - with the window open it keeps the panels and the picks that still find their faces, with the window closed the block's files are updated - and whatever is wired to the Fencing cell follows (an assembly that took it linked is renewed by its own Refresh). A fence can take another fence as its input (a second layer, a gate). A `.fence` folder dropped on the Workbench is imported as a block. Files: `wb_project.py` (the kind and the accepted wires), `wb_tools.py` (`FenceHook`, `fence_assembly`, `FenceAdapter`), `wb_parts.py` (`block_object`, `project_sources`, the Fences mode), `wb_import.py`, `wb_kit.py` / `wb_icons.py` / `icon_set.py` (the icon `tab_fence`: a frame with a diamond lattice).

## Where the code is

`addons_src/fence/`: `addon.json`, `wiremesh.py` (the geometry, moved from the Part Generator, unchanged), `fence_core.py` (project, input, picks, panels, wires as solids, output; no Qt), `fence_ext.py` (the `fencemesh` feature, *Add > Fencing*), `fence_tab.py` (the window). Tests: `test_fence_mesh.py` (the geometry), `test_fence_core.py`, `test_fence_tab.py`, `test_wb_fence_link.py`, `test_partgen.py` (the moved mesh), `test_addon_ext.py`.

## Not done (`FNC-2`)

See `../../ISSUES.md`: not seen on Ian's screen, the old mesh features are inert, the 20,000-wire limit, prism wires, and what the fence does not do yet (no clamps or posts, no gates, the wires are not tied to the frame by mates).
