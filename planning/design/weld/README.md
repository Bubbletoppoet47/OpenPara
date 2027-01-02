# Weld (PRT-14, PRT-15)

Asked for by Ian, Fri 2027-01-01 17:04 ("welds ... dropping dimes ... any angle between flat or curved faces, at part and at assembly level"), and shaped at 17:17, 17:36, 18:00, 18:19 and 19:09. This page says what was decided and what is built; the Word record with pictures is `handoff/35_Weld_Part_Level.docx`.

## Decided

- The bead is **real geometry**. At part level it is part of the part's solid (a feature in the tree, patterned and mirrored by the existing linear pattern and mirror); at assembly level it will be its own component, the way the Truss Generator's output is. Drawings and weld symbols are left out for now.
- **Tools > Weld** in the Part ribbon (Tools holds Part Generator, Flat Pattern, Text, Weld). The Assembly ribbon gets a Tools drop-down later.
- **Panel A, version 2** (18:19): Path (Edge, Auto closed loop, Face 1, Face 2, the angle between the faces), Split (Point, Plane, Equal parts), Size (nominal profile by name, Width on face 1, Height on face 2), Ripple (waveform by name, a window with a side view and a top view, Pitch, Depth, Sharpness %, Skew %, Ripple bow, Taper start / end ticks, Taper length), Direction (Reference pick box, Reverse direction tick), Result (Name). No Pattern dropdown, no Rock.
- The nominal section is drawn first (concave fillet, flat or convex) and the waveform is laid on it afterwards. Past 180 degrees between the faces the weld is a **round** that takes the corner's material, with no ripple.
- **Walking the cup is left out** (19:09: "For now, let's just leave the walk beat out of it"). It would be another option on the same waveform.

## UI standard (`ui-standards/README.md`): rules followed

S1 frame (prompt line with the step, pick boxes, fields, ticks); S2 typed numbers, no sliders, a number, a Global or a formula; S3 Reverse direction is a tick; S4 the profile and the waveform are dropdowns of names only; S5 pick boxes with a cross; S6 Auto closed loop (on by default); S7 a Reference pick box (an edge, an axis or a plane) with Reverse under it; S8 units follow File > Units; S10 each thing said once; S12 colours from `ui_kit`; S13 references by name (the feature keeps persistent names); S15 caption above its box.
**Differences on purpose:** OK and Cancel are the Part tab's shared ones at the top (UIS-5, still open); the numbers are applied when the box is left or Enter is pressed, not while typing, because a rippled weld takes seconds to build.

## How it is built

- `weld.py` (no Qt): frames along the edge chain, the section, the ripple, the skirt that keeps the tool off the part's faces, mitres at corners and splits, smooth splits merged into one solid with a ripple dip, the round past 180 degrees, `volume` (adaptive: the default volume of a solid trimmed out of B-spline faces can be off by half), `check_join`, `joint_faces`.
- `pm_model.py`: the `weld` feature (`run_weld`, `feature_tool`, patterns and mirrors of a weld, naming class "weak").
- `part_weld.py`: the panel, the wave window, the picks (edge, faces, split points and planes, the Reference), the travel arrow. `part_preview.py` shows the bead in blue on the part before OK.
- Tests: `test_weld.py` (hand calculations: a flat bead is a triangle, a loop round a post is the triangle's area times the path of its centre; every waveform valid; splits give the unsplit volume; ring, saddle, round; mirror and pattern; save and load) and `test_weld_panel.py`.

## Limits (PRT-15)

- Built and tested **only headless** (offscreen Qt, no screen to look at). Not seen or clicked on Ian's Windows screen.
- A rippled loop with corners takes about 10 seconds to build (four runs fused into the part one after another); a single rippled edge takes under a second. The window waits while it builds (wait cursor, "Building the weld ...").
- Past 180 degrees the weld is a kernel round with no ripple. Round corners of a chain are mitred, with the ripple fading out near each corner.
- One weld is either beads (all angles under 180) or a round (all over 180); a chain that crosses 180 is refused and has to be picked in two welds.
- An angle under 15 degrees (a knife edge) is refused. A very curved joint with a big bead is refused with a message ("try a smaller width or height").
- **Not built:** the assembly-level weld (own component, Tools drop-down in the Assembly window), walking the cup, weld symbols in drawings.
- Open questions for Ian: what the Round profile's taper should mean; Convex past 180 degrees; what Sharpness and Skew should feel like on his screen; corners of a chain at assembly level.
