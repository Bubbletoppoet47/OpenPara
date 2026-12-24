# Design: approved mock-ups and the choices behind them

This folder keeps the designs we have agreed, as pictures you can open without anything else, with a short note on what each one decides. It is for looking things up: *what did we say this window would look like, and why?* The running list of what is open and done is `../ISSUES.md`.

`planning/` is not copied into the installer, and a push that changes only files in it does not start a build.

## Index

| Area | Folder | Status | Built in | Open items |
|---|---|---|---|---|
| Trainer, Trained models, Model testing, and the four blocks wired | [`trainer/`](trainer/README.md) | Approved by Ian, 2026-11-26. Built to the boards, local and not pushed; five differences for Ian to say are in its README | `88ab86b`, `01570a9`, `b03f554`, `d37321a`, `a25d364`, `612d624`; local: `6dcdb6a`, `404d675` | TRN-1, TRN-2 (done locally) |
| Trainer: "insufficient LiDAR support" (the network says where it cannot tell, drawn black) | [`trainer-support/`](trainer-support/README.md) | Asked for and confirmed by Ian, 2026-12-11 20:42. Built and tested on made-up recordings on a CPU; not yet run on his recordings or a GPU | `a9ecd17` | TRN-23 |
| Trainer parameter sweep (LiDAR network, in the Parametric Study window) | [`trainer-sweep/`](trainer-sweep/README.md) | Confirmed by Ian, 2026-12-08 12:47. Built and tested on made-up recordings; not yet run on a GPU or on Ian's recordings | `ee50d9f`, `3aaaaf7`, `02ea285`, `8a875cb`, and the Phase 5 commit | TRN-20 (done), TRN-21 |
| Annotator redesign (ribbon, side panel, Analyse tab) | [`annotator/`](annotator/README.md) | The redesign Ian expects. Built; the window now matches board 1 (local, not pushed); three differences for Ian to say are in its README | `b828756`, `85513fc`; local: `8b39da8` | ANN-1 (done locally), ANN-2 |
| Combined Physics window (Fluid, Thermal, Structural, Coupled, Viz) | [`combined-physics/`](combined-physics/README.md) | Built | `2ffb240`, `e9a58d7`, `970764c` | CPL-1 to CPL-4 |
| 2D Static Structural (material per region, Supports and Loads pages, Mesh page) | [`static-structural-2d/`](static-structural-2d/README.md) | Built | `320c6f4` | none |
| FEA Outline and Details (every analysis window) | [`fea-outline/`](fea-outline/README.md) | Outline and Details column built; whether each analysis matches the outline board is unchecked | `6324847` | none |
| Workbench look: the quiet header | [`workbench-look/`](workbench-look/README.md) | Option 3 of 4, built | `77f5c57` | none |
| Visualize node (Workbench block, result window, render studio, Export, what moves out of the simulation windows) | [`visualize/`](visualize/README.md) | Drawn 2026-11-26. Waiting for Ian to approve. Not built | none | VIS-1 |
| Visualize: sun place, held sliders, Render items, Preview pixels, camera drag, no pixel limit | [`visualize/`](visualize/README.md) (section VIS-6) | Asked for by Ian 2026-12-14 09:40, three mock-ups approved 09:57 ("go ahead ... push to dev"). Built and tested headless; not yet seen on his screen | `4aefacc` | VIS-6 |
| Truss members that survive save and reload; the assembly says what it cannot draw (TRS-12) | [`truss-profiles/`](truss-profiles/README.md) (section TRS-12) | Asked for by Ian 2026-12-14 11:15, fix approved 11:31 ("I like this fix"), "go ahead ... push to dev" 11:38. Built and tested headless; one picture (the tree and status bar). | `78ac99d` | none |
| Visualize: Quality Custom entry, no samples limit (VIS-7) | [`visualize/`](visualize/README.md) (section VIS-7) | Asked for by Ian 2026-12-14 11:31, mock-up shown first, "go ahead" 11:38. Built and tested headless. | `78ac99d` | none |
| Visualize: Roll (deg) in Camera details, relative to the ground (VIS-8) | [`visualize/`](visualize/README.md) (section VIS-8) | Asked for by Ian 2026-12-14 12:05, mock-up shown first, "go for it" 12:14. Built and tested headless. | `6f09d89` | none |
| Configurations: stable ids (CFG-1) | [`configurations/`](configurations/README.md) (section CFG-1) | Asked for by Ian 2026-12-14 13:10; plan approved 14:19. Built and tested headless. | `e3a39ed` | none |
| Configurations: the assembly's rows follow its parts (CFG-2) | [`configurations/`](configurations/README.md) (section CFG-2) | Asked for by Ian 2026-12-14 13:10 and 13:44; picture shown. | `ab4bfee` | none |
| Save As takes over Export, STEP / STL per configuration (CFG-3) | [`configurations/`](configurations/README.md) (Push 3) | Asked for by Ian 2026-12-14 13:44 to 13:55; mock-up `mock4_save_as` approved 14:06; the options are in a second small box. | `297a18a` | none |
| Visualize: Configuration box, Render every configuration (CFG-4) | [`configurations/`](configurations/README.md) (Push 4) | Asked for by Ian 2026-12-14 14:12. Built and tested headless; no render run. | `6af5ce9` | none |
| Fence and Drawing: a configuration of the input / of each model (CFG-5) | [`configurations/`](configurations/README.md) (Push 5) | Asked for by Ian 2026-12-14 14:12. Built and tested headless. | `f14477d` | none |
| The Tutorial: lessons in a window of their own, opened from Help > Tutorial...; an add-on in `addons_src/tutorial` (TUT-1) | [`tutorial/`](tutorial/README.md) | Asked for by Ian 2026-12-18 14:04; layout B and the simplifications 14:11 to 15:18; the lessons 15:53 |
| Chain Generator: a path, a chain that hangs over an input assembly, locked, one assembly out (CHN-1); an add-on in `addons_src/chain` with a fast, threaded load of its input (CHN-4, CHN-5) | [`chain/`](chain/README.md) | Asked for by Ian 2026-12-16 09:39, reshaped 10:02 to 10:35, "make the node, create the tests ... then I will confirm with you after the tests and push to dev" at 10:54; pushed to `dev` at 12:35 after his full run. At 13:05 to 13:25: "slow to open", "not an addon like the other optional node options", "load on a different thread". Built and tested headless; **the add-on and load change is on the local branch `chain2`, not in `dev` until he confirms after his run.** | `0b23a73`, `096633f` | CHN-2, CHN-3, CHN-6, CHN-7 |
| Toolbar block on the Part, Assembly and Workbench (BLK-1) | [`toolbar-block/`](toolbar-block/README.md) | Asked for by Ian 2026-12-14 13:55; mock-ups `mock3` to `mock9` approved 14:06. Seen only headless. | `2f6811d` | none |
| Toolbar block on every other program, in the AutoSave row (BLK-2) | [`toolbar-block/`](toolbar-block/README.md) (section BLK-2) | Asked for by Ian 2026-12-14 13:55; **placement differs from the plan** (AutoSave row, not each strip). | `8579a9b` | none |
| 3D view: look, hover and the geometry selector (part, assembly and 3D simulation windows) | [`viewport/`](viewport/README.md) | Asked for and confirmed by Ian, 2026-11-27. No boards (his reference was another program's screenshots, not filed). Built and pushed to `dev` the same day; Ian has not yet looked at it in a running window | `93808e9` | VW-1 to VW-4 (done) |
| Slicer in OpenPara (Orca's engine, the Workbench block, the window, printed-part analysis) | [`slicer/`](slicer/README.md) | The plan, Draft 1 (2026-11-28, 55-page PDF). Ian asked for it and said to start the build and push to `dev`; he has not read the draft. Decisions he has not answered use the plan's defaults (chapter 14.1) | none yet | SLC-0 to SLC-12, PA-1 to PA-5 |
| Persistent names for faces, edges and points (mates, sketch on a face, fillets and the rest stop finding things by position) | [`naming/`](naming/README.md) | Plan, Draft 1 (2026-12-11). Ian asked for a permanent fix and said "go for it" for the plan; he has not read it. Not built; stage 0 waits for him. Questions he has not answered use the plan's defaults (section 10) | none yet | NAM-1 to NAM-6 |
| Ribbon opens a side panel (Part sketch Add Relation / Dimension; then Visualize and the FEA / CFD windows) | [`side-panels/`](side-panels/README.md) | Asked for and confirmed by Ian, 2026-12-11 23:27-23:53, in stages. Stages 1 to 3 built and tested headless; not yet seen on his screen | stage 1: `1f7dce0`; stage 2: `42ae0e5`; stage 3: `22ac390` | PRT-1, VIS-2, SIM-1 |
| The Part Generator as a side panel, and a Wire mesh part (chicken wire, welded mesh, chain link with a raw cut edge) | [`wire-mesh/`](wire-mesh/README.md) | Asked for by Ian, 2026-12-12 08:01; first version fixed by him at 08:16 after four concept renders (in the folder; they show a border wire that he said is wrong). Built and tested headless; not yet seen on his screen | `4cec4d2` | PRT-3, PRT-4, PRT-5 |
| Profile families in the Truss Generator (tubes and pipe, solid, structural, T-slot extrusions; a card for each shape, a size list with search) | [`truss-profiles/`](truss-profiles/README.md) | Asked for by Ian, 2026-12-12 10:14-10:35; he chose option D of four drawn at 10:51 ("I also like option D ... go ahead", 10:58). Built and tested headless; not yet seen on his screen. T-slot sections: parallel webs from two dimensioned drawings (1010, 3030), fitted to published area and stiffness for the rest (TRS-9, Mon 2026-12-14). Crimped ends for pipe members, loft only with Conform Connect, option B chosen by Ian at 09:33 (TRS-10, Mon 2026-12-14) | `a2e63df`, `a9f7424`, `e6e02f7` | TRS-5, TRS-6, TRS-9, TRS-10, TRS-11 |
| Settings > Diagnostics: a recording of what the program does, saved as a text file (GEN-14), the detailed watchdog that measures a long freeze (GEN-16), and the reply time of every input (GEN-17) | [`diagnostics/`](diagnostics/README.md) | Asked for by Ian 2026-12-21 07:07 and 10:33 (after his first real report). Built and tested headless; shown with simulated freezes, no real solver freeze recorded yet. | `74de50b`, `c9a386e`, `13df583` | GEN-15 |
| Icons (one drawing for one idea; the usual pictures; shared drawings in `icon_common.py`) | [`icons/`](icons/README.md) | Asked for and confirmed by Ian, 2026-12-11 23:49-23:53. Built and tested headless; before / after sheets in the folder; not yet seen on his Windows screen | stage 4: `03ef3ce` | ICN-2 |
| Block icons chosen one by one (Workbench blocks 1-20: beams, Part, assemblies, Sheets, PDF, Controls, Circuits, Motor, Visualize, Truss, Fence; Chain kept) | [`icons/block-icons/`](icons/block-icons/README.md) | Chosen by Ian 2026-12-20 to 21; saved as drawings, scripts and a contact sheet on his request 2026-12-21 09:48. **Not applied to the program**, not pushed; the Annotator (21) is still undecided | the local commit that adds the folder (`git log -- planning/design/icons/block-icons`) | ICN-3 |
| Linked standalones (a Part or Assembly block saved as a `.gpd` / `.gpa` that its project rewrites; other projects follow the file; Open original project to edit) | [`linked-standalones/`](linked-standalones/README.md) | Asked for by Ian 2026-12-23 08:56 to 09:06; built in the cloud, run on the laptop 2026-12-23 (94 checks pass), pushed to dev | the commit that adds the folder (`git log -- planning/design/linked-standalones`) | WB-11, WB-12 |
| Master sheet: one sheet names the configurations and every Part and Assembly block after it has a tab of its own (CFG-12) | [`master-sheet/`](master-sheet/README.md) | Asked for by Ian 2026-12-23 (11:59 to 12:50, diagrams shown; 16:25 "go ahead and try it"). Step 1 built, tested headless and on the laptop (no new failures); the Fence tab (step 2) not built. | pushed 2026-12-23 | CFG-13 |
| Handoff list for the next round of work: what is left to do, incorporate, edit and render (icons), with the block icons from Part to Motor Control frozen, the live-parts direction, the Motion Study scope and every failing test with its cause | [`handoff/13_OpenPara_Handoff_List.docx`](handoff/13_OpenPara_Handoff_List.docx) | Asked for by Ian 2026-12-23 21:29 before handing the code to another model; built from ISSUES.md, the reverse-engineering documents 00 to 07 and the last laptop run. A list, not a plan: nothing in it is built. |
| Theme and palette | [`theme/`](theme/README.md) | Written from the code; the plan approved by Ian 2026-11-26; swatch sheet not yet looked at by him | `tools/check_palette.py`, `test_palette.py` | GEN-5 |

**Status words.** *Approved* means Ian said so, with the date. *Built* means it is in the program, with the commit. A design that is built has no separate sign-off recorded unless it says *Approved*.

## Specifications

- [`spec/Distance_Model_Comparison_Handoff.pdf`](spec/Distance_Model_Comparison_Handoff.pdf): the distance-model comparison suite (three arms, the scoring harness, the network ladder, what the Trainer must do). Behind the Trainer boards and TRN-1.
- [`spec/OpenPara_Combined_Physics_Window_Spec.pdf`](spec/OpenPara_Combined_Physics_Window_Spec.pdf): the build specification of the Combined Physics window.

## What is in each folder

- `README.md`: status, a link to the hosted board, a table of the pictures, what the boards decide, where the build is.
- Numbered `.png` files: the boards, rendered at twice their size. These are what to look at. Example numbers on a board are example numbers.
- `source/`: the board files (HTML for the Design artifact type) and the pictures they use (`_blob/`, referred to as `/_blob/<id>` in the HTML). They need that type's runtime to open, and the runtime is not kept here. Open the hosted copy instead, or render them with `tools/render_boards.py`.

The hosted copies are on Ian's Claude account; the links open for him.

## Filing a new design

1. Render the boards with `tools/render_boards.py` (scale 2) and look at every picture. A board that rendered blank or without its pictures is not filed.
2. Make `planning/design/<area>/` with the numbered PNGs, `source/` and a `README.md` like the others: status, hosted link, pictures, what the boards decide, where the build is.
3. Add a row to the index above.
4. Point the open items in `../ISSUES.md` at the folder.
5. Run `python tools/check_palette.py` on every new icon, stylesheet or screen that goes with the design, and look at the swatches in [`theme/`](theme/README.md): the board uses the program's palette, or says in its README which colours it adds and why.
6. Write *Approved* only when Ian said so, with the date. Do not delete a design that is replaced: change its status to *Replaced by* and say what by. Git keeps the history either way.

## Not filed

Boards that show the old window (*Today* in the Annotator and Combined Physics designs), board B of the Annotator (the rail, not chosen), options 1, 2 and 4 of the Workbench look, and two design artifacts on Ian's account that were not part of this: *Annotator logo options* and *OpenPara icon looks*.
