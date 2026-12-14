# Design: profile families in the Truss Generator (tubes and pipe, solid, structural, extrusions)

Asked for by Ian, Sat 2026-12-12: 10:14 ("add as a default profile ... aluminum extrusions"), 10:35 (general **families** of profiles: tubing and piping, hollow; solid cross sections such as round and square stock, I-beams, T-beams; a specialty subsection with extrusions "of various sizes, so that I can pick which sizes I want"), 10:51 ("show me ... the board versus the drop down"), 10:58 ("I also like option D. Go ahead ... code it up, test locally, and then push to dev").

## What he chose

Four ways of choosing were drawn inside the real Truss tab (`A` to `D` in this folder). He chose **D: the board inside the profile box**: family buttons, then one card for each shape of that family (a picture of the section and its name), then a **Size** drop-down that can be typed into, then the numbers in boxes.

| File | Option | What it is |
|---|---|---|
| `A-three-drop-downs.png` | A | Family, Shape and Size as three drop-downs |
| `B-the-board.png` | B | A board (a window of cards) for family and shape, a drop-down for the size |
| `C-search-first.png` | C | One search field over every shape and size |
| `D-board-in-the-panel.png` | **D (chosen)** | The cards sit in the profile box itself; only the size is a drop-down |

## How it works (the Profile box of the Truss tab)

Top to bottom: **Name**; the **family buttons** (Tube & pipe, Solid, Structural, Extrusions); the **cards** of the family shown; **Size**; the **numbers** of the size in two columns; a note about the shape where there is one; **Delete profile**.

- A family button only changes which cards show. **A card picks the shape and gives it its usual size** (the profile changes then, and the members that have it are built again).
- **Size** is a drop-down that is also a search box: type `3060`, `x 40` or `W8` and the list narrows to the sizes that contain it. A size typed out in full and Enter picks it. **Custom size...** keeps the numbers as they are.
- Every number stays an ordinary box (a length, or a formula of the sketch variables, in the current unit). Typing a number makes the size **Custom size**, unless the numbers are the numbers of a list size again. A formula keeps the profile as Custom size.
- The T-slot has a lot of numbers; the ones that only describe the drawing of the section (cell size, lip, pocket, depth, corner hole, the hollow between two cells) are behind **Section detail...**.
- A profile keeps, next to its kind and numbers, `lib` = `{"shape": ..., "size": ...}`, so the editor can show the family, the card and the size again when the truss is opened. A profile made before this (no `lib`) shows the first shape of its kind, and its size if the numbers are one from the list. The engine reads only `kind` and `params`: **old trusses open and build exactly as before.**

## The shapes and their sizes

| Family | Shape (card) | Kind in the engine | Sizes in the list |
|---|---|---|---|
| Tube & pipe | Square / rectangular tube | `rect_tube` | 1 x 1 to 6 x 6 in and 3 x 2 to 6 x 4 in, by wall (1/16 to 3/8); 20 x 20 to 100 x 100 mm and 40 x 20 to 100 x 50 mm |
| Tube & pipe | Rounded-corner tube | `rounded_tube` | the same list, corner radius = 2 x wall |
| Tube & pipe | Round tube | `round_tube` | 3/4 to 4 in outside diameter by wall; 20 to 89 mm |
| Tube & pipe | Pipe | `round_tube` | NPS 1/2 to 8, Schedule 40 and 80 (ASME B36.10 outside diameters and walls) |
| Solid | Round bar | `round_bar` | 1/4 to 3 in; 6 to 50 mm |
| Solid | Square / rectangular bar | `rect_bar` | 1/4 to 2 in square, four rectangles; 10 to 50 mm square |
| Solid | Flat bar | `flat_bar` | 1/8 to 1/2 in thick by 1 to 6 in wide; 20 x 3 to 100 x 10 mm |
| Structural | Angle (L) | `angle` | L1 to L6 equal and unequal (AISC names, `L2x2x1/4`); 20 to 75 mm |
| Structural | Channel (C) | `channel` (new) | C3x4.1 to C12x20.7 |
| Structural | I-beam / wide flange | `ibeam` (new) | 9 W shapes (W4x13 to W12x35), IPE 100 to 300, HEB 100 to 300 |
| Structural | Tee | `tee` (new) | WT2x6.5 to WT6x17.5 (each is half of a W shape) |
| Extrusions | T-slot, metric | `tslot` (new) | 2020, 2040, 3030, 3060, 4040, 4080, 4545 |
| Extrusions | T-slot, inch (80/20) | `tslot` (new) | 1010, 1020, 1515, 1530 |

The picture on a card is the section itself, drawn by the same code that builds it (`profile_lib.ops`), so what the card shows is what is built.

## Where the numbers come from

- **Pipe, W shapes, channels, angles, IPE, HEB:** published tables (ASME B36.10 for pipe; AISC tables for W shapes, channels and angles; the standard IPE / HEB tables). `test_truss_lib.py` checks the pipe numbers and the drawn **areas** of W shapes, channels, tees, angles and IPE against the published areas (HEB: no area was at hand, so only the dimensions are from the table).
- **Rolled steel shapes are drawn with parallel flanges and no root fillets** (an American standard channel really has tapered flanges, which the average thickness stands for). The drawn area is therefore **a little under the published one: W shapes and tees within 2.2 %, channels 1.9 %, angles 2 %, IPE up to 4.9 %**. Strength numbers should come from the tables, not from these pictures.
- **T-slot sections** are drawn from two dimensioned drawings (the 80/20 1010 and a metric 3030) and fitted to the published figures for the rest: see "The T-slot sections (TRS-9)" below. Within 1.0 % on area and each moment of area for the single sizes, 4080 and 1530; the double sizes 1020, 2040 and 3060 are up to 3.4 % over in area and 5.5 % over about the weak axis.
- **Fixing a T-slot to another member:** another member that butts on a T-slot, channel or I-beam is cut to the **outside rectangle** of it (the square end sits on the face, not in the slot or between the flanges). Angle and tee are cut to their own shape.

## The T-slot sections (TRS-9)

The first drawing of the T-slots (TRS-5) was fitted to the published area and stiffness only, so its webs tapered and each corner had a round hole. Ian's two drawings (Mon 08:07) showed what a real section does: **every diagonal web is a strip of one thickness at 45 degrees, and the pocket walls beside it are its faces, so they are parallel.** The section is built from that:

- Each face: a throat (slot opening) through the lips, lips with rounded tips, a pocket under them whose 45-degree walls (the web faces) end in a flat floor, filleted inside corners (`ri`), a rounded outer corner (`rc`).
- A bore in each cell; a square cavity in each outer corner where the series has one (3030: 3.8 mm with 1.5 mm walls, from the drawing; 4545).
- Between two cells, one **octagonal chamber**: the two closed pockets of the faces they share, joined (its 45-degree walls are web faces, so it has the web's thickness to the pockets by construction).
- 1010 (25.4, slot 6.35, lip 2.21, pocket 14.83, floor 8.30 below the face, web 2.21, bore 5.21, corner R 2.13) and 3030 (slot 8.2, pocket 16.5, bore 6.8, web about 2) follow the drawings: laid over them, the outline sits on the drawing's line (`9-t-slot-over-the-drawings.png`; the 2-degree slope of the 1010's floor and the little hook at the lip tips are not drawn). The other series use the same construction with lip, depth and web fitted to the 80/20 area and second moments of area, starting from the drawings scaled to the cell size.
- `9-t-slot-now-and-new.png`: all eleven sections, the old drawing and the new one side by side; `10-t-slot-cards.png`: the two cards at the size they have in the program.

| Section | Area | I strong axis | I weak axis |
|---|---|---|---|
| 2020, 3030, 4040, 4545, 1010, 1515 | within 0.8 % | within 0.9 % | same as the strong axis (square sections) |
| 4080, 1530 | within 0.3 % | within 1.0 % | within 0.9 % |
| 1020, 2040, 3060 | +2.3, +3.4, +2.6 % | +1.3, -0.2, -1.0 % | +5.5, +4.9, +4.8 % |

The three double sizes are heavier than published because a chamber with walls as thin as the published weight asks for broke into the side walls (walls of 0.1 to 0.5 mm, found by Ian on the first pictures); the sections keep at least 0.8 of the web everywhere instead (measured: 1.0 of it). The 1010's published area and stiffness are those of the 1010-S page (0.437 in2, 0.0463 in4): the drawing agrees with that one, not with the plain 1010 (0.0442 in4). The centre bore of the 1010 and 1020 is 5.21 mm (the datasheet's Ø.205), where the first drawing had 4.2.

**Old projects:** a T-slot saved before has a `corner` among its numbers and is drawn as it was. Opened in the profile box it shows the numbers of the nearest new size, and the first edit stores them.

## Crimped ends (TRS-10)

Asked for by Ian, Mon 2026-12-14 09:15, with two SolidWorks pictures: a pipe member crimped at both ends, Conform Connect at both. His sketch: a 2.00 in loft from the round pipe (about 1.25 in outside diameter) to an oval end 1.76 in wide (in the plane of the truss) and 0.55 in thick. Four pictures were drawn for him first (`11-crimped-end.png`, `12-crimped-truss-bay.png`, and the sections and the member with both ends); he said "very close" (09:27) and asked for the **short straight piece after the loft to go**: in SolidWorks it is there only to mate, because it has no conform tool; here the Conform Connect cut does that. Two ways were drawn (`13-crimp-loft-only-options.png`, `14-crimp-bay-options-A-and-B.png`) and he chose **B** at 09:33.

- **B, loft only.** The oval is where the last edge of it reaches the member it sits on; the conform cut removes the loft everywhere it reaches earlier. On the vertical the cut is nearly square and the loft is whole; on the 56 degree diagonal it is full length (2.00 in) on the late side and about 0.8 in on the early side. (A kept a whole loft on both sides by moving the oval back; it was not chosen.)
- **Shape:** ruled loft from the circle to the ellipse, hollow with the tube's wall (the inside is the same loft with each size reduced by the wall). The width lies in the plane of the sketch, the thickness out of it; Turn rolls it.
- **Sizes:** automatic from the outside diameter, `crimp_defaults(od)`: length 1.6 od, width 1.408 od, thickness 0.44 od (the ratios of Ian's sketch; the oval's perimeter is about the tube's circumference). Each can be typed, as a number or formula; empty is automatic.
- **Member form:** *Crimped ends*, and under it *Crimp length*, *End width*, *End thickness* (`15-crimped-ends-member-form.png`, as built, offscreen on a Linux machine). The box is there for round tube and pipe only; unticking keeps the sizes typed.
- **Joints:** an automatic end on a round chord is Conform Connect (as for any member that meets a round one); a free end is crimped too. A miter end on a crimped member is refused, and so are a profile that is not round, a width under the thickness, an end too thin for the wall (0.2 mm of clear inside) and a member too short for its two crimps.
- **Saved:** member field `crimp: {on, len, w, h}`; a project without it builds as before.
- **Not exact on purpose / not seen:** the 1.25 in tube and its 0.065 in wall are read and assumed (TRS-11); a member that sits on a crimped member sits on the straight tube; not seen on Ian's Windows screen.

## What was not built (shapes drawn in the boards as "later")

Oval tube, hex bar, zee, lipped channel (purlin), V-slot, strut channel, slotted angle, lumber and the Wood family, S shapes, bar tees, MC channels, HEA, 3030 in inches, alignment by a corner or the centre of gravity (the members have Center / Right / Left only), and the cut list showing the size name (it shows the kind). They need no change to what is built here, only more entries in `profile_lib.py` (shapes and sizes) and, for a new section, a drawing in `ops`.

## Where in the code

`addons_src/truss/profile_lib.py` (new: families, shapes, size lists, the T-slot series, the drawing `ops` / `outline`; no Qt, no build123d), `truss_core.py` (four new kinds in `PROFILES`, `_face` draws them from `ops`), `truss_tab.py` (`ProfileEditor` rebuilt; `ShapeCard`; `FlowLayout` no longer leaves room for hidden cards). Checked by `test_truss_lib.py` (new) and `test_truss_profiles.py` (the editor part updated).

## Pictures

`5-built-tube-and-pipe.png`, `6-built-t-slot-with-detail.png`, `7-built-structural.png`: the profile box as built (offscreen, on a Linux machine). `8-t-slot-sections.png`: the eleven T-slot sections as first drawn (TRS-5); `9-t-slot-now-and-new.png`, `9-t-slot-over-the-drawings.png`, `10-t-slot-cards.png`: the parallel-web sections (TRS-9).

`11-crimped-end.png`, `12-crimped-truss-bay.png`: the crimped end and a truss bay with a crimped vertical and diagonal, as shown to Ian (09:24, scratch code, inches); `13-crimp-loft-only-options.png`, `14-crimp-bay-options-A-and-B.png`: the straight piece after the loft against options A and B (09:31); `15-crimped-ends-member-form.png`: the Member form with Crimped ends ticked (offscreen, as built).

## Members that survive save and reload (TRS-12)

Asked for by Ian, Mon 2026-12-14 11:15 ("4 rails in the truss generator, 3 in the assembly"). A member can be valid in memory and come back from its saved BREP text with one edge that no longer fits its face; the part loader refused it and the assembly skipped the part in silence.

- **Truss Generator:** every freshly built member is saved and read back once (`exchange.storable`); only if that fails it is repaired (`ShapeFix_Shape`), and kept only if the repaired copy reads back valid. Otherwise the member is red in the list with the reason and left out of the exports and the assembly.
- **Part loader:** `run_imported` repairs a stored shape before refusing it.
- **Assembly:** a part with no shape is marked red in the tree, a sub-assembly says "9 of 10 parts drawn" and lists the part and why under *Parts inside*, and the status bar says it (`16-trs12-assembly-says-what-it-cannot-draw.png`; the part is broken on purpose in the picture, offscreen on a Linux machine).
- Test: `test_truss_reload.py` with `test_data/truss_four_rail` (Ian's sketch and project). Limit: TRS-13.
