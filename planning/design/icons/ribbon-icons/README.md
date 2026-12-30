# Ribbon icons of the Part and Assembly windows (redrawn one button at a time, applied 2026-12-29)

Asked for by Ian, Mon 2026-12-28 03:03 ("I want to work on the assembly/part node icons ... I mean ribbon icons ... show me options first"), chosen button by button until
Tue 2026-12-29 15:33, applied at his "go for it" 15:36. Issue ICN-4; record `planning/design/handoff/26_Ribbon_Icons_Redrawn.docx`.

How it is built: each button has its own drawing under a new key `rb_<button>` (`icon_ribbon.py`, written by `build_icon_ribbon.py` from `drawings/`, one file per layer:
`.svgfrag` = a drawing in the kit's classes, dressed with the hue of the table; `.svg` = a finished SVG with its own colours and gradients). `icons.ribbon_icon(label)` looks
a button up there first and falls back to `icons.icon`, so the feature tree, the tab strip and every other window keep their pictures. Only `pm_app.ribbon_page` and
`pm_app.make_menu` (the Part and Assembly windows) call it. The hue `cutb` (icon_kit) is the cut red, toned like the blue. `icon_ribbon.py` is exempt from the palette check like
`icon_blocks.py`: the drawings were chosen icon by icon and carry gradients and fixed colours.

To change one: edit its file in `drawings/`, run `python planning/design/icons/ribbon-icons/build_icon_ribbon.py` from the OpenPara folder, run `python test_icon_ribbon.py`.

| Button (windows) | Key | What was chosen |
|---|---|---|
| Extruded Boss/Base (Part) | `rb_extrude_boss` | a large cube with a corner cube added in blue (70 % of the side), dashed navy outline |
| Extruded Cut (Part) | `rb_extrude_cut` | the same cube with the corner cut away: red faces, dashed rim |
| Revolved Boss/Base (Part) | `rb_revolve_boss` | a cylinder with a full pie slice added in blue, smooth gradient across the wall, dashed outline |
| Revolved Cut (Part) | `rb_revolve_cut` | the same cylinder with the slice cut away, red walls |
| Swept Boss/Base (Part) | `rb_sweep_boss` | a closed-in horseshoe (240 deg arc) standing on a slab, blue, solid end faces, dashed outline kept inside the top face |
| Swept Cut (Part) | `rb_sweep_cut` | the same horseshoe cut into the slab, red |
| Lofted Boss/Base (Part) | `rb_loft_boss` | a funnel from a square base to a circle on top, blue, solid top ellipse, dashed base and corner guides |
| Lofted Cut (Part) | `rb_loft_cut` | the same funnel cut into the slab, red |
| Fillet, Chamfer (Part) | `rb_fillet`, `rb_chamfer` | a block with its front vertical edge rounded (blue gradient band with tangent lines) or bevelled (flat blue band) |
| Linear Pattern (Part), Linear Component Pattern (Assembly) | `rb_pattern` | one solid cube and two faded dashed copies in a row |
| Mirror (Part), Mirror Components (Assembly) | `rb_mirror` | a solid cube, a solid teal plane line, a faded dashed copy |
| Reference Geometry (both) | `rb_reference_geometry` | two grey crossing planes, a teal axis along the crossing and one teal point at its far end |
| Part Generator (Part) | `rb_part_generator` | a spur gear, 8 teeth, blue bore, crisp mitred outlines |
| Flat Pattern (Part, entry of Tools) | `rb_flat_pattern` | the folded hat channel in isometric view, drawn from Ian's pick A of 2026-12-30 (also the tree icon, as `feat_flat_pattern` in `icon_set.LAYERED`) |
| Tools (Part) | `rb_tools` | a hammer and a screwdriver crossed, solid navy `#10204d`, traced from Ian's ChatGPT reference (option C1, 2026-12-30) |
| Insert Components (Assembly) | `rb_insert_components` | a faded dashed cube with a teal disc and a white plus |
| Move Component (Assembly) | `rb_move_component` | a solid cube with a teal four-way arrow cross at its top right |
| Mate (Assembly) | `rb_mate` | two 3D puzzle pieces about to fit, grey and teal (#12b5b0, the Assembly block's teal), 0.8 lines like the Part cube |
| Edit Component (Assembly) | `rb_edit_component` | a solid cube with a teal pencil |
| Mass Properties (both) | `rb_mass_properties` | a justice scale traced from Ian's reference picture, navy |
| Section Properties (Part) | `rb_section_properties` | the Workbench 2D Static Structural I-section without its mesh, purple, with a centroid marker (radius 3.2 of 24) |
| Measure (both) | `rb_measure` | a vernier calliper traced from Ian's reference, cut short on the right, scale ticks at the reference's pitch, navy |
| Sketch | `rb_sketch` | a blue pencil |
| Normal To | `rb_normal_to` | a cube with an outlined blue arrow (outline 0.55) pointing at its face |
| Select | `rb_select` | a white pointer with its shadow |
| Arc | `rb_arc` | a quarter arc with dashed radii and three dots |
| Slot | `rb_slot` | a stadium slot with two blue centre dots |
| Trim Entities | `rb_trim_entities` | scissors traced from Ian's reference, turned 90 deg clockwise, navy |
| Offset Entities | `rb_offset_entities` | two parallel quarter arcs, one solid with end dots, one dashed |
| Mirror Entities | `rb_mirror_entities` | a blue triangle, a faded grey copy and a dashed axis |
| Move Entities | `rb_move_entities` | a rounded square with the compass of Move Component |
| Convert Entities | `rb_convert_entities` | a grey and a blue vertical rectangle with an arrow between them |
| Dimension | `rb_dimension` | a rounded rectangle with a dimension line and two extension lines |

Kept as they were (Ian's word): Large Assembly Mode, Line, Rectangle, Circle, Spline, Polygon, Point, Sketch Fillet, Sketch Pattern, Add Relation, Construction, and the quick bar
(Save, Undo, Redo, the traffic light, the gear). Exit Sketch was not part of the review. The feature tree and tab icons are unchanged.

![Part Features, before and after](before-after-part-features.png)
![Assembly Features and Evaluate, before and after](before-after-assembly-evaluate.png)
![Sketch page, before and after](before-after-sketch.png)

Added 2026-12-30 with the Flat Pattern feature (PRT-8, record `planning/design/handoff/27_Flat_Pattern_And_Tools_Menu.docx`): `rb_flat_pattern` and `rb_tools`, 34 drawings and 36 labels in all. The entries of the Tools menu show their ribbon drawing at 20 px (`pm_app.ICON_MENUS`).
