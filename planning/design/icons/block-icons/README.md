# Chosen block icons (applied to the Workbench, 2026-12-23)

Asked for by Ian, Mon 2026-12-21 09:48: "save all the logos that we have done so far please, but do not push". This folder is that save. It holds the drawings Ian chose one block at a time since 2026-12-20 21:11 (the first choice, number 1), in his update of every icon ("I would like to go through each one, one at a time, and give references if needed"). Saved in one local commit; **not pushed**. **Nothing in the program uses these drawings yet**: the program still draws its own, and applying them is a separate step Ian has not asked for.

![The chosen icons, each at 96, 48, 24 and 16 px](chosen-icons.png)

## What was chosen

| # | Block | Program key | What was chosen | Drawing files (`drawings/`) |
|---|---|---|---|---|
| 1 | 3D Static Structural | `tab_solid` | I-beam in true isometric (45 deg, 35.264 deg), purple (hue ana), light from (-0.25, -0.80, 0.55) with a fill light (0.6, -0.3, 0.74), weights key 0.75 / fill 0.15 / ambient 0.15; option 4 of the shading options. Every other beam icon (2, 3, 8) reuses this light | `final_01_static_structural_3d.svgfrag` |
| 2 | 3D Thermal | `wb_thermal3d` | I-beam (option 4 light) + thermometer, scale 0.60, overlap 4.5 grid, thermometer in front; beam hue ana, thermometer hue cut (needs second-hue support in kit) | `final_02_thermal_3d_beam.svgfrag`, `final_02_thermal_3d_thermometer.svgfrag` |
| 3 | 3D Fluid Flow | `wb_fluid3d` | same I-beam as #1/#2 (beam layer = final_02_thermal_3d_beam.svgfrag) + three gradient waves (family blue -> ink navy, left to right), black (ink) border, size 0.6 of option c, anchored on the outer top-left corner of the 0.75 version | `final_03_fluid_3d_waves.svg` |
| 4 | 2D Static Structural | `tab_fea` | the 3D beam's own cross-section (W 5.74, H 21, flange 1.45, web 1.59 on the 24 grid), purple fill (kit ana tone #7352b2), irregular triangle mesh R1 (even size 1.2, seed 1, 50 elements, min angle 34.6 deg), inner lines ink 0.16, outline ink 0.53, all lines the family navy #10204d | `final_04_static_structural_2d.svg` |
| 5 | 2D Thermal | `wb_thermal2d` | 2D section (icon #4, shifted dx=-0.985) + thermometer at 0.6 size (height 11.46, hue cut), overlap 1.75, thermometer bottom at y=23.3, thermometer centre x=13.995, in front of the section | `final_05_thermal_2d_section.svg`, `final_05_thermal_2d_thermometer.svgfrag` |
| 6 | 2D Fluid Flow | `tab_cfd` | 2D section (icon #4, shifted) + the 3D Fluid Flow waves (gradient family blue to navy, black border) at 0.6 size, overlap 1.75, waves' outer bottom edge at y=23.3 (same as the 2D thermometer) | `final_06_fluid_2d_section.svg`, `final_06_fluid_2d_waves.svg` |
| 7 | 1D Beam / Truss | `tab_beam` | I-beam from 1D elements: top flange, bottom flange and web as bars (outer line 2.2, fill line 1.2, hue ana); nodes only at the 4 flange ends (r 1.0); section proportions of the 2D icon (flange width 5.6, height 18.8) | `final_07_beam_1d.svgfrag` |
| 8 | Coupled Physics | `wb_coupled` | 3D beam (icon #1 light, centred at x=12) + waves (0.6, gradient, black border) on the left + thermometer (0.6) on the right, gap 0.5 between waves and thermometer, the pair centred at x=12, both bottoms at y=20.93; draw order beam, waves, thermometer | `final_08_coupled_beam.svgfrag`, `final_08_coupled_thermometer.svgfrag`, `final_08_coupled_waves.svg` |
| 9 | Part | `tab_part` | cube, flat body fills with tone overlays from the structural beam's light (key (-0.25,-0.80,0.55), fill (0.6,-0.3,0.74), weights 0.75/0.15/0.15, B0 0.5): top face white (p), left face = the beam's front (brightness 0.79), right face = the beam's outer sides (0.24); outlines stroke-width 0.8 round joins; hue feat | `final_09_part.svgfrag` |
| 10 | Assembly | `assembly` | three shaded cubes in the stair layout (scale 0.62): top cube logo teal #12b5b0, back-left grey-blue #cbd3e0 (Part colour, white top), front-right pale white #f3fbff; tone overlays: white lighten / family navy #10204d darken, same light as the Part cube; outlines ink 0.53 round joins | `final_10_assembly.svg` |
| 11 | 2D Assembly | `wb_assembly2d` | flat stair of three blocks (8x8 on the 24 grid at (4,4) teal, (4,12) grey-blue #cbd3e0, (12,12) pale #f3fbff), no shading, outline ink 0.53 | `final_11_assembly_2d.svg` |
| 12 | Sheets | `wb_sheets` | 4x4 sheet (x 3-21, y 4-20), every cell including the header in a reversed green gradient (dark top-left to light bottom-right, 7 steps along c+r: #2c7a56 #2f9a6c #4fb085 #7cc8a4 #a9dcc3 #d6efe2 #eaf6ef), thin grid lines 0.3, outline 0.53, folded top-right corner 6x6 at 45 degrees (1.5 blocks) in white; cells and lines ... | `final_12_sheets.svg` |
| 13 | PDF Editor | `wb_pdf` | A page with PDF band, Inter Bold lettering (outlined), cap 3.4 | `final_13_pdf_editor.svg` |
| 14 | Controls | `wb_controls` | option 5 (feedback loop with block in feedback path), N3: output arrowhead 1.1, node centred at x=(18.4+21.7)/2=20.05 | `final_14_controls.svg` |
| 15 | Circuits | `wb_circuits` | S5: one sine period ring to ring, amp 5.5, x 3..21, line 2/1.5=1.33 teal #228681, rings r1.55 fill #1d8b84 outline ink 0.7 | `final_15_circuits.svg` |
| 16 | Motor Control | `wb_motor` | photo-based chamfered brushless motor, isometric, dark blue body #0f4a6e, pale shaft #f3fbff | `final_16_motor.svg` |
| 17 | Visualize | `wb_visualize` | camera aperture (6 lit purple blades, pinwheel), white hexagonal opening, Part icon cube centred, shadow at 0.35 of the accurate length, opacity 0.30 | `final_17_visualize.svg` |
| 18 | Truss Generator | `wb_truss` | Warren box truss (hollow members, thin 0.2 ink outline) with blue sketch lines, long round-ended dashes 1.6 / gap 1.0, separate corners, even dashes | `final_18_truss.svg` |
| 19 | Fencing Generator | `wb_fence` | chicken-wire hexagon mesh, sharp (mitred) corners, wire 0.45 FEAT #3369d3, cut flush to the rectangle x2..22 y3.8..20.2 (vertical/horizontal cuts), no posts | `final_19_fence.svg` |
| 20 | Chain Generator | `wb_chain` | KEEP THE ORIGINAL (three interlocked links, navy/teal) - no change | (none: the program's own icon is kept) |

Numbers 1 to 8 are the analysis blocks (one family: the same I-beam, then 2D, then the thermometer and the waves added), 9 to 11 Part and the two assemblies, 12 to 19 the other blocks.

## How the drawings are stored

- **`*.svg`** is a finished drawing on the 24 x 24 grid with its own colours (gradients, fixed fills), drawn by any SVG renderer.
- **`*.svgfrag`** is the body of a drawing in the kit's classes (`a` the hue, `b`, `p`, `k` the tones, `l` the outline, `n`), to be drawn by `icon_kit` with the hue named in `render_chosen.py` (`ana` purple for the beams, `cut` red for a thermometer, `feat` blue for Part).
- A block made of layers (2, 3, 5, 6, 8) is drawn layer by layer in the order in `render_chosen.py`.
- `*.json` is the decision of each block: the numbers it was built from, the light used, and the script that made it.
- `render_chosen.py` draws `chosen-icons.png` from `drawings/`. Run it from the OpenPara folder.
- `scripts/` holds every script and fitted array used to make and compare the options (`final*.py`, `thermal*.py`, `tru*.py`, `fen*.py`, `mot3.py`, `vis*.py` and the rest). Their paths point at the working folder and at Ian's uploaded reference pictures, so they are a record and not a tool that runs as it stands.

## Applied to the Workbench (2026-12-23, "Can you update the sidebar with the new icons that we made?")

The kit (`icon_kit.py`) now draws an icon made of **layers** (`register_layered`): a `frag` layer is a drawing in the kit's classes dressed with its own hue (so one icon can mix the purple beam and the red thermometer), an `svg` layer is a finished SVG drawn as it is (the gradient waves, the fixed colours of 10 to 19). The 19 chosen drawings are the data in `icon_blocks.py` (written by `build_icon_blocks.py` from `drawings/`, never edited by hand), registered by `wb_kit.py` under the keys `wbk_<kind of block>`; they are the picture of the kind in the **toolbox, the "Add a system" menu, the blocks of the schematic and the Sheets document cell**. The Chain Generator (20) keeps its own.

Pictures and the Word record of this step: `applied/` (`sidebar_old_and_new.png`, `kit_sheet.png`, `canvas_new.png`) and `10_Workbench_Block_Icons.docx`.

Not changed, because it was not asked: the **tab strip and the trees** keep their own drawings (`tab_part`, `tab_solid`, `tab_fea`, `tab_cfd`, `tab_beam`, `assembly`, `tab_motor`, `tab_truss`, `tab_fence`), and the Geometry cells keep the part, assembly and sketch pictures. So a Part block and a Part tab now differ until the tabs are done.

## Not chosen yet

- **21, Annotator.** The option pictures are in `annotator-options/` (`b21_annotator_a.png` to `_e.png`, the drawings `annot_*.svg`). Ian chose a plain two-box picture in OpenPara colours with the "pale photo" box, both outline boxes the same colour; the last picture (`b21_annotator_e.png`) shows that box in teal, navy and dark blue, and teal is the one recommended. He has not picked.
- **Still to do after it:** Trainer, Trained models, Model testing, Scan map, Mesh, Drawing, Document, Slicer, Parametric Study, the tab strip, the status icons, the cell icons, the sketch icons and the add-on families.
