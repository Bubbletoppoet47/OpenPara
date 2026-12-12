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
- **T-slot sections are an approximation**: the slot, pocket, bore and the hollow between cells are **drawn to match the published cross-section area and the second moments of area (both axes)** of the real section, because the makers' drawings (slot depth, bore and so on) were not available. Checked against 80/20 and metric framing figures: 2020, 2040, 3060, 4040, 4080, 4545, 1010, 1020, 1515 and 1530 all within **1.1 %** on area and **0.7 %** on each moment of area. Every T-slot section is **one piece with webs of at least 0.8 mm** (an earlier fit matched the numbers but left pieces unattached, so a connected section was made a condition of the fit). The slot opening and the bore are the usual ones for each series (part from memory), so **the picture is close to the real extrusion, not a copy of its drawing**; **3030 has no published figure to check, its numbers follow the 3060 fit** (area 311 mm2), and the cards say so.
- **Fixing a T-slot to another member:** another member that butts on a T-slot, channel or I-beam is cut to the **outside rectangle** of it (the square end sits on the face, not in the slot or between the flanges). Angle and tee are cut to their own shape.

## What was not built (shapes drawn in the boards as "later")

Oval tube, hex bar, zee, lipped channel (purlin), V-slot, strut channel, slotted angle, lumber and the Wood family, S shapes, bar tees, MC channels, HEA, 3030 in inches, alignment by a corner or the centre of gravity (the members have Center / Right / Left only), and the cut list showing the size name (it shows the kind). They need no change to what is built here, only more entries in `profile_lib.py` (shapes and sizes) and, for a new section, a drawing in `ops`.

## Where in the code

`addons_src/truss/profile_lib.py` (new: families, shapes, size lists, the T-slot series, the drawing `ops` / `outline`; no Qt, no build123d), `truss_core.py` (four new kinds in `PROFILES`, `_face` draws them from `ops`), `truss_tab.py` (`ProfileEditor` rebuilt; `ShapeCard`; `FlowLayout` no longer leaves room for hidden cards). Checked by `test_truss_lib.py` (new) and `test_truss_profiles.py` (the editor part updated).

## Pictures

`5-built-tube-and-pipe.png`, `6-built-t-slot-with-detail.png`, `7-built-structural.png`: the profile box as built (offscreen, on a Linux machine). `8-t-slot-sections.png`: the eleven T-slot sections as drawn.
