# Persistent names for faces, edges and points

**Status:** **Built 2026-12-13** (NAM-1 to NAM-5, commit `8a87ef0`; Ian asked for all five stages at once, Sun 11:06). Section 11 says what was built and where it differs from the plan; sections 1 to 10 are the plan as it was written on 2026-12-11 (Draft 1). Open: NAM-6 (Lock), NAM-7 (the Drawings add-on and the 3D FEA selections), NAM-8 (Ian's own check). Items: **NAM-1 to NAM-8** in `../../ISSUES.md`.

## 1. What Ian asked for

- 14:46: Rebuild "is not strong enough to move objects even when it is small move"; he wants it to "handle changing geometry".
- 14:53: why can a mate not just remember the relationship between face 1 and face 2, wherever they go? Vectors on faces, lines and points could fix flipped constraints, and their original direction should be kept on a rebuild.
- 18:43: "an actual permanent fix", not a patch; he has the time.
- 19:02: **what permanent means** (his words): "a solution that is robust, that it can survive, that it will most likely survive most other edits that we make to the program."
- 19:06: "go for it, test locally, push to dev." Read as: write this plan, check it, push it (planning only, so no build), and wait for his read before stage 0.

## 2. What is wrong today

### 2.1 Cause

A mate keeps its relationship (type, value, aligned or opposed, sign) but not **which** face, edge or point it was made on. It keeps only **where that thing was** when the mate was made (`asm_model.face_ref`: the face's centre, its type and, for a flat face, its normal), and every rebuild looks for the nearest thing of the same kind to that spot (`asm_model.local_entity`):

- a face must be within **2 mm** of the remembered centre, an edge within **2 mm** of its middle, a point within **1 mm**; otherwise the mate fails with "the face it refers to no longer exists" and its part stays where it was;
- the remembered spot is **never updated**, so small changes add up;
- Rebuild still says "Rebuilt with the new version of Plate." The failure shows only as an error on the mate in the tree.

### 2.2 Measured on 2026-12-11

A plate (60 x 40 x 10, corner at the origin) with a 10 mm block held by three mates (Coincident, and two Distance mates to side faces). The plate is changed and Rebuild is run (the model level, and the real Rebuild button on a linked plate with the Coincident mate).

| Change to the plate | Result |
|---|---|
| Thickness +0.5, +1, +2 mm | block follows |
| Thickness +3 mm | the Coincident mate fails, the block stays |
| Thickness +5 mm | all three mates fail |
| Width +1, +2 mm | block follows |
| Width +4, +5, +10 mm | the side mates (and, from +5, the Coincident one) fail |
| Depth +4 mm | the mate to the Y side fails |
| Depth +10 mm | all three mates fail |
| Three +1 mm steps in a row | first two follow, the third fails (the remembered spot is still the first one) |

**The solver is not the weak part.** With the 2 mm limit lifted, the block followed every change correctly (thickness to 30, width to 120, depth to 100, all three at once). The weak part is finding the face.

**Lock mates** hold the pose between the two components' origins and never look at faces; they do not follow a change of shape at all. That is a different question (NAM-6).

### 2.3 It is not only mates

Every place that points at a face, edge or point of a part does it by position. 41 places in 11 files today (Appendix C): mates, sketch on a face, "extrude up to a face", the mirror plane, fillet and chamfer edge lists, the axis of a revolve or a pattern, reference planes and axes made from faces and edges, the section view, and the Constraint Lab. A fillet or a sketch on a face is lost the same way when the part is resized. The Constraint Lab already has a better matcher (`lab_engine._nearest`: within a quarter of the part, clearly the only candidate, two equal candidates refused with a message), but it is a **position** matcher too, and only the lab uses it.

## 3. What "permanent" means here

Ian's definition (19:02) is about **our own future edits**, not only about edits to a part. So the design is judged on whether it survives:

1. a part's dimensions changing, features added, removed, suppressed or inserted before the rollback bar;
2. new feature kinds, new add-ons, a new or rewritten mate engine (the Constraint Lab exists to rework it);
3. a new build123d or OCP (CAD kernel) version;
4. new file versions (an older or newer program reading a file);
5. someone in a later chat adding a new place that points at a face.

Nothing is permanent in the absolute: if the feature that made a face is deleted, or one face is split into two that fit equally well, no program can know what was meant. **The standard here is: every parametric edit is followed; when it cannot be, the mate says exactly why and offers a Re-pick; it is never dropped silently and never moved to a wrong face without saying.**

## 4. What was tested (2026-12-11)

All in scratch scripts, not in the repository; stage 0 turns them into tests.

- **The kernel reports history.** `BRepPrimAPI_MakePrism.Generated(edge)` gives the side face of each sketch edge, and `FirstShape` / `LastShape` give the two caps. `BRepAlgoAPI_Fuse.Modified(face)` gives what a face became (a plate's top face with a boss on it came back as the same face with 100 mm2 less; the boss's bottom face inside the plate was reported deleted; faces that did not change are reported as no change). `ShapeUpgrade_UnifySameDomain.History()` follows the merge of coplanar faces (a boss flush with the plate's side: the two faces became one, and the history names it). `BRepFilletAPI_MakeFillet.Generated(edge)` gives the new rounded face. A fuse took 6 to 21 ms.
- **build123d's `+` merges coplanar faces** (a boss flush with a side: 10 faces with `+`, 11 with a raw fuse). So a history version of `+` has to do the same (fuse, then unify with history) and be shown to give the same shape.
- **Sketch entities have permanent ids**: `sketcher_core.Model` keeps lines, circles and arcs in dictionaries keyed by an id from a counter (`nid`) that is saved in the file and only grows. (Earlier in this chat I said they might be numbered by list position. They are not.)
- **Feature ids are permanent too**: `Document.add` makes `F<number>` from the sum of a per-kind counter that is saved and never goes down, so a deleted feature's id is never reused; features can be inserted at the rollback bar, which changes positions but not ids.
- **One seam.** Every feature that adds or removes material builds a **tool** shape (`run_extrude`, `run_revolve`, `run_sweep`, `run_loft`; `tool_only=True` already returns it) and then joins it in a few lines (`solid + tool`, `solid - tool`, `solid & tool`, `Compound`, then `clean`; `add_or_cut` for sweep and loft). Patterns and mirrors join moved copies of the tools (`apply_copies`). Fillet and chamfer are separate (`b.fillet` / `b.chamfer`). The Document already keeps the solid after every feature (`Document.after`).
- **The kernel's own naming framework is present** (`OCP.TNaming` imports: `TNaming_Selector`, `TNaming_Builder`, `TNaming_NamedShape`). Only the import was checked.
- Not tested: history through sweeps, lofts, revolves, patterns and mirrors; performance on a large part; anything on Windows or on Ian's GPU.

## 5. Options considered

| # | Option | Permanent? | Decision |
|---|---|---|---|
| 1 | **Name every face from the kernel's history**, carry names through every feature, store names in mates; edges named by their two faces, points by three | Yes, for every parametric edit | **Chosen** |
| 2 | Use the kernel's naming framework (TNaming / OCAF) | Same result as 1 | Not chosen: it needs the feature tree mirrored into a second document model, has little Python documentation, and is untested here; more to maintain for the same result |
| 3 | Mate to named **connectors** (planes, axes, points owned by the part, defined by its dimensions) | Yes, for the interfaces the author defines | Later, as a layer **on top of 1** (the part already supports reference planes and axes in mates); not a replacement, because it does nothing for sketch on a face or fillets |
| 4 | Smarter shape matching (scores, "clearly the only candidate", remembering the new spot) | **No**: patterns and symmetric parts have several equally good faces | Kept only as the **fallback** under 1 (tier 2) |
| 5 | Drive positions with equations from globals | A workaround | Works today, no code |

Option 1 is chosen because the kernel already does the hard part (it knows which face became which), and because it serves every place in section 2.3 with one mechanism.

## 6. The design

### 6.1 Three tiers of finding a face

1. **Name** (primary). The ref carries one or more names; the part's element map says which face of the current shape has that name.
2. **Shape** (fallback). Used when no name is found (an old ref made before names, an imported part, a name lost to a feature change). The matcher is the Constraint Lab's idea made general: same kind, same direction (planes), score on the place on the part (not an absolute spot), size and neighbours; accepted only when the best is clearly ahead of the second.
3. **Lost or ambiguous.** Never a guess. The mate is flagged with the reason and the candidates.

### 6.2 Names

A name is a short string made only from **permanent things**: the feature id and a role, plus the permanent sketch entity id where there is one. Never a face number, a list position, a coordinate or anything the kernel makes up (`hash()` of a shape).

| Where the face comes from | Name | Example |
|---|---|---|
| side of an extruded or cut profile, one per sketch piece | `<feature>/side/<kind><id>` | `F3/side/ln7`, `F3/side/ar2`, `F3/side/ci1` (a circle gives a cylinder wall) |
| the start and end cap of an extrude or cut | `<feature>/cap0`, `<feature>/cap1` | `F3/cap1` |
| thin-wall extrude | `<feature>/side/in/<kind><id>`, `.../out/...` | `F3/side/out/ln7` |
| revolve | `<feature>/rev/<kind><id>`, `<feature>/cap0`, `/cap1` for a partial revolve | `F5/rev/ln2` |
| sweep | `<feature>/side/<kind><id>` (of the profile), `<feature>/cap0`, `/cap1` | `F6/side/ln1` |
| loft | `<feature>/side/<section edge>` (one per profile edge across the sections), `<feature>/cap0`, `/cap1` | |
| fillet or chamfer | `<feature>/round/<name of the edge it rounds>` | `F8/round/(F3/side/ln7+F3/cap1)` |
| copy made by a pattern or a mirror | `<feature>/copy<i>/<name of the source face>` | `F9/copy2/F3/cap1` |
| imported STEP or mesh body | `<feature>/face/<n>` in the stored shape's order (it is fixed: the BREP text is stored in the feature) | `F1/face/12` |
| a feature that gives no names (an add-on, `partgen`) | `<feature>/face/<n>` by build order, marked **weak** | |

**Edges** are named by the sorted names of the two faces they join, joined by `+`, plus a rank when two edges join the same two faces (ranked by a position-free key: the names of the faces at their ends). **Points** are named by the sorted names of three faces. So only faces need history; edges and points come for free, and survive for as long as their faces do.

**Aliases.** A face can have more than one name (two faces merged into one by Unify, or an "extrude up to" cap that is the target face). The ref stores the primary name and the aliases it knew; any of them finds the face.

### 6.3 The element map and the seam

`Document.names[feature id]` holds, for the solid after that feature, the names of each of its faces (derived on every rebuild, **not stored in the file**; it is as stable as the feature tree is). It is built in two steps per feature:

1. **Name the tool.** Each feature kind has one small function that names the faces of its tool by role (the table above). It uses the kernel's `Generated` on the prism, the revolution, the pipe and the loft, and the sketch piece ids.
2. **Join with history.** One wrapper per operation (`fuse`, `cut`, `common`, `unify`, `fillet`, `chamfer`, `copy`) does what build123d does today, calls the kernel's history, and gives every face of the result its names from the faces it came from:
   - unchanged: keeps its names; changed one-to-one: inherits them;
   - merged (several into one): all the names, oldest feature first;
   - split (one into several): each child gets the parent's name plus `#k`, where `k` ranks the children by a position-free key (the sorted names of the faces next to each child); equal keys are marked ambiguous;
   - new faces made by the tool inside the solid (the walls of a cut): they keep the tool's names.

The wrappers must give **the same shapes** as today's operations (same faces, areas, volume, bounding box). A test shows it on every saved part (section 7, G4).

### 6.4 What a mate (or any consumer) stores

```
{"c": <component>, "k": "face", "v": 1,
 "name": ["F3/side/ln7", ...aliases],            # tier 1
 "dir":  [x, y, z],                              # the direction when the mate was made, in the part's own axes
 "r":    {"c": [...], "g": "PLANE", "n": [...]}  # the old fields, kept up to date: tier 2, and older programs read them
}
```

- **Direction vectors** (Ian's idea). A flat face's normal, a cylinder's axis, an edge's tangent, a circle's normal. After a face is found, the new entity is turned to agree with the stored `dir` (flipped if the dot product is negative). So a rebuild cannot flip an axis or a line: the orientation of the mate is the one it was made with. Normals of flat faces come out of the solid already consistent (outward); axes, lines and circles are the ones that flip. Points have no direction. `al`, `sgn` and `tk` stay as they are.
- **Re-anchoring.** After a successful Rebuild the `r` fields and `dir` are brought up to the face as it is now, so tier 2 starts from the current shape. The name is never rewritten. Done inside the Rebuild's single undo step.
- **A ref with no `name`** (every file made before this) is **legacy**: found by tier 2 as today, and stamped with its name the first time tier 2 finds it clearly. Nothing is lost by opening an old file, and an old program still reads a new file (it ignores `name`, `v` and `dir`).
- **Unknown future fields are kept**, not dropped, when a file is saved.

### 6.5 The one door

`naming.py` is the only module that turns a ref into geometry, and the only one that makes a ref from geometry:

```
naming.ref_from(doc, shape_element)   -> ref
naming.resolve(doc, ref)              -> Resolution(status, element, how, reason, candidates)
    status: "found" | "ambiguous" | "lost"      how: "name" | "alias" | "shape"
```

`Resolution` cannot be used as the element directly: a caller has to say `.require()` (raises a MateError / ModelError with the reason) or look at `.status`. That is what makes it hard to ignore a failure by accident. The Constraint Lab engine and the real engine both call it.

### 6.6 What the person sees

- Rebuild says what happened: "Rebuilt with the new version of Plate. 3 mates followed. 1 could not find its face (Plate, the side made by sketch line 7): pick it again."
- The mate in the tree shows the reason, and a **Re-pick** action starts picking for that one face. An ambiguous mate lights up the candidates.
- The reason for a lost name is specific: "Boss-Extrude1 no longer has a side made by sketch line 7" (the line was deleted), or "Boss-Extrude1 was deleted".
- Suppressing a feature can now say which mates and sketches use its faces, because the names say so (today it finds out by trying to rebuild).

### 6.7 Cost

Names are made during `Document.rebuild()` for the features that run. The budget is **no more than 15% extra** on the saved parts (measured in stage 0, with the number in the ISSUES entry); features after the rollback bar are not named. Names are plain strings, so the file grows by a few bytes per mate.

## 7. Guardrails: what keeps it working when we change the program

| | Guardrail | Test |
|---|---|---|
| G1 | **One owner of identity.** Only `naming.py` turns refs into geometry. | `test_naming_ban.py` fails if a file outside `naming.py` calls a position lookup (`resolve_face`, `resolve_edge`, `local_entity`, `face_ref`, `edge_ref`, `vertex_ref` or a new one of the same kind). It starts with today's 41 sites in a **baseline that may only shrink**, the way `tools/check_palette.py` does, so a new site fails at once and each moved site shrinks the list. |
| G2 | **A contract for every feature kind.** A kind says how it names its faces, or says `fallback` (and is then named by a before-and-after shape comparison, so nothing is left unnamed). | `test_naming_contract.py` walks every kind in `Document.add`'s table and every `ext.feature(...)`; a new kind without a declaration fails. |
| G3 | **Names built only from permanent things** (feature ids, sketch ids, roles). | `test_naming_stable.py`: rebuild after reordering features across the rollback bar, renaming features, suppressing and unsuppressing, save and reload, a different tessellation setting, and a part built in a second process: the names are identical. |
| G4 | **History wrappers prove they are the same as today's operations.** | `test_naming_same_shape.py`: on every saved part and a set of generated ones, wrapper result against build123d's: faces, edges, volume, area and bounding box equal; any difference fails. It is the test that makes a build123d or OCP upgrade safe. |
| G5 | **A versioned ref.** `v` in every ref; unknown fields kept; old refs upgraded when found; old programs still read new files. | `test_naming_files.py` with the fixtures of G7, in both directions. |
| G6 | **Failure cannot be ignored.** `Resolution` has three states; every consumer handles all three. | Part of the ban test: a consumer that calls `resolve` and uses the element without `.require()` or a status check fails a simple source scan (`test_naming_ban.py`). |
| G7 | **Saved real files.** Today's part and assembly files (a plate with a block, a stepped part, a part with holes, a pattern, a truss assembly) are kept in the repository as fixtures; every later change must keep resolving them. | `test_naming_fixtures.py`. |
| G8 | **Written rules** in `docs/DESIGN_PRINCIPLES.md` (a new section 6b after the mate rules in section 6, "Pointing at faces, edges and points"), so a later chat knows the rule before writing code. Written when stage 0 lands, not now (that file is part of the program, so a push that changes it builds). | review |

The tests join the existing run-everything-in-parallel set; none is slow (the heavy ones use small parts).

## 8. Stages

Each stage is one push to `dev` with its tests, and Ian looks at the result before the next one.

| Stage | What | Done when |
|---|---|---|
| **0 Contract and harness** (NAM-1) | `naming.py` with the ref format, `Resolution`, the tier 2 matcher (the lab's, made general, shared by both engines), the history wrappers for fuse, cut, common and unify, the fixtures, G1 to G7. **No change a user can see.** | all the tests of section 7 pass; the wrappers give the same shapes as today on every fixture; the cost is measured and under the budget |
| **1 Extrude, cut, revolve, and mates** (NAM-2) | Names for extrude, cut and revolve (thin wall, midplane, two directions, up to a face, merge off, taper), mate refs by name with direction vectors and re-anchoring, the Rebuild summary, Re-pick, legacy upgrade. | the table of section 2.2 comes out right in every row and also for 20, 50 and 100 mm; three steps in a row; a stepped part and a part with holes (a hole that moves, a hole that gets bigger); concentric, tangent, distance and angle mates; the real Rebuild button; Undo; an old file opens and still works |
| **2 Fillet and chamfer** (NAM-3) | Edge lists of fillets and chamfers (and the edge picks in the part window) by name; names for the rounded faces. | a filleted plate that is resized keeps its fillet; a mate to a filleted face follows |
| **3 Patterns, sweep, loft, imported and generated parts** (NAM-4) | Names for copies, sweeps, lofts; `face/<n>` for imports and for features without names. | a mate to a face of the third copy of a pattern follows a change of spacing; the same for a sweep and a loft |
| **4 The other places** (NAM-5) | Sketch on a face, "up to a face", mirror plane, reference geometry from faces and edges, the section view, drawings, 3D FEA selections, the Constraint Lab. | the baseline of G1 is empty |

Stage 1 is the one that fixes Ian's case. Stages 2 to 4 are listed so that the design covers them from the start (the names and the wrappers are made for all of them), not to be built together.

## 9. Test plan

- **The acceptance table**: section 2.2, turned into a test (`test_naming_follow.py`), in two forms: the model, and the real window with a linked part and the Rebuild button. It compares every block position with the position worked out by hand from the new sizes.
- **Torture parts**: every dimension of every fixture changed by 0.1, 1, 5 and 50 mm, up and down, one at a time and all at once; features added before and after, removed, suppressed, reordered across the rollback bar; two equal bosses; a symmetric plate; a hole that moves onto another face. Each name must find the face worked out by hand, or report `ambiguous` or `lost` with the right reason. A wrong face found is a failure; a flagged one is not.
- **Kernel upgrade**: G4 on the installed OCP and build123d; the versions are printed in the test output.
- **Cost**: the 15% budget measured on the fixtures.
- **Not testable in the cloud workspace**: Ian's GPU and Windows laptop (the build and the viewport). Stage 1's check by Ian is a resize of a real part with his own mates.

## 10. Open questions (defaults are used until Ian answers)

1. **Ambiguous faces.** When one face is split in two and both fit, the mate is flagged and the candidates are shown. *Default: flag; never guess.* (His rule about being honest.)
2. **Re-anchoring** at every Rebuild (inside its undo step). *Default: yes.*
3. **Lock mates** (NAM-6) hold the origin-to-origin pose. Make Lock follow a change of shape, or leave it as it is and say so in its tooltip? *Default: leave it, note it.*
4. **Constraint Lab.** The naming layer is the same for the lab's engine and the real engine; it lands in the real assembly after stage 1 passes `test_lab_engine.py` and the Mate Matrix. *Default: yes.*
5. **Imported and generated parts** are named by build order and marked weak: a mate to one survives everything except importing the body again or changing the generator's own settings. *Default: accept.*

## 11. What was built (2026-12-13) and where it differs from the plan

**Built:** `naming.py` (the one door: `face_ref`, `edge_ref`, `vertex_ref`, `resolve*`, `reanchor`, `Resolution`), `naming_tool.py` (names for what the cutting and extruding tools made), the `NAMING` table in `pm_model.py` (one row per feature kind; `test_naming_contract.py` fails when a kind has none), and every consumer: the part window (sketch on a face, up to a face, mirror plane, reference geometry, section, fillet and chamfer edge picks), both mate engines (the assembly and the Constraint Lab), sub-assemblies (one level per name: `C1/C1/F4/side/ci8`), Fencing's face and edge picks, the Rebuild message ("Rebuilt. N mates followed, M could not find ...: pick them again.", one undo step) and Re-pick. Names exist for extrude, cut, revolve, fillet, chamfer, patterns, mirror, sweep, loft, imported and generated parts. The tests are listed in `../../ISSUES.md` under NAM-1 to NAM-5.

**Where it differs from the plan:**

1. **The shape tier is strict for a named reference.** A reference that has names and finds none of them takes a face, edge or point of the same kind only when it lies within the old tolerance (2 mm, 2 mm, 1 mm); farther away it is `lost`. The plan said "never guess"; the torture test showed a suppressed feature's face being replaced by a face 6.65 mm away, so the rule is now in the code.
2. **Points are found by any name of a merged face.** A corner on a face that merged with another (a stepped part whose boss wall becomes flush at W = 60) is registered under every combination of the faces' names (up to 16, names capped at 6), so either name finds it.
3. **`resolve` hands out the part's own face.** The face kept in `Names` can be the cutting tool's face with the opposite orientation (a counterbore floor then had its normal pointing the wrong way). `_canon_face` returns the shape's own face; the torture test checks the normal of every reference against it (100 flips found before the fix, none after).
4. **The extrude, revolve, sweep, loft, move and mirror operations record no history in build123d**, so the faces of the tool they make (the solid a feature adds or removes) are named from the sketch pieces that made them (`naming_tool.py`: the face that contains the middle point of a sketch line, arc, circle or spline is `<feature>/side/<piece>`, the ends are `cap0` and `cap1`), and the names are then carried through the Boolean by its history. Fuse, cut, common, clean and fillet do give history and are asked.
5. **Faces that did not change are not asked about** (`_SKIP_ASKING`): a face that is in the result is untouched, so the history queries are skipped. This is where most of the cost saving comes from (0 differences in names over 96 builds with it on and off). `_ancestors` and `face_neighbours` use an index instead of a cast per incidence (0 differences over 246 solids).
6. **Two kernels.** The cloud runs build123d 0.13 on OCP 8 (the Playground's); the laptop run was on build123d 0.12 on OCP 7.9 (0.13 does not install on its Python 3.10). `naming.py` imports the collection classes from either place; the names are the same on both.
7. **All five stages were pushed together**, not one at a time with a look between, because Ian asked for them together.

**Measured** (three runs on the cloud, two on the laptop) on the 13 fixtures and 4 heavy generated parts: +9 to +12 % overall and +7 to +11 % on the heavy ones together, so the budget of 15 % holds; a single heavy part can be more (the pattern of many copies: +21 to +28 %, about 70 ms on a rebuild of 250 ms; a filleted part is 20 to 29 % *faster* with names, because the old program asked the kernel for the edges again). Volumes are equal in both programs.

**Not covered:** the Drawings add-on's annotations on 2D views and the 3D FEA face selections still find their faces by their own matching (NAM-7); Lock mates (NAM-6); the acceptance "Ian resizes a real part of his with his own mates and they follow" is his to check on his machine (NAM-8). Limits of the solver seen while testing and **not** caused by names: point-to-point Coincident and Concentric do not solve, Coincident between two edges from far-apart poses may fail, a Tangent mate keeps the side it started on, and the stepped part does not build at some widths in the old program either.

## Appendix A. The measurements

Scratch scripts of 2026-12-11 (not in the repository): `rb_model.py` (the model: plate and block, Coincident and two Distance mates, thirteen cases), `rb_seq.py` (three 1 mm steps, and the Lock mate), `rb_window.py` (the real Rebuild button on a linked plate), `rb_tol.py` (the 2 mm limit lifted), `spike_history.py` (the kernel's history). Stage 0 makes them tests.

## Appendix B. Where the code is today

- Refs made: `asm_model.face_ref`, `edge_ref`, `vertex_ref`; `pm_model.Document.face_ref`, `edge_ref` (a second, shorter kind: centre and normal, middle and tangent).
- Refs found: `asm_model.local_entity` (mates), `pm_model.Document.resolve_face`, `resolve_edge` (everything in the part), `lab_engine.local_entity` / `_nearest` (the lab).
- Joins: `pm_model.run_extrude` (the `+`, `-`, `&` and `Compound` lines), `run_revolve`, `add_or_cut` (sweep, loft), `apply_copies` (patterns and mirrors), the fillet branch of `run`, `clean`.
- Solids after each feature: `Document.after`; rebuild: `Document.rebuild`; ids: `Document.add`; sketch ids: `sketcher_core.Model.nid`.

## Appendix C. The 41 places that point at a face, edge or point by position (commit `8042195`)

| File | Places | What they do |
|---|---|---|
| `pm_model.py` | 9 | fillet and chamfer edges (283), extrude up to a face (612), revolve axis from an edge (745), pattern direction from an edge (1052), circular pattern axis from an edge (1089), mirror plane (1133), reference geometry from faces and edges (1288, 1304), sketch on a face (1349) |
| `assembly.py` | 6 | the mate picks: a vertex, an edge and a face made from a click (2205, 2208, 2217, 2251, 2272, 2278) |
| `pm_app.py` | 4 | the edges of the selected face for a fillet (811), the points of an edge for drawing it (1979), the picked edge (2821), the picked face (2877) |
| `part_repeat.py` | 4 | the pattern's and the mirror's face and edge picks, and their highlights (209, 223, 242, 254) |
| `part_preview.py` | 4 | the revolve axis pick (216), the fillet's face toggle (315), the face picked for "up to a face" and its highlight (389, 405) |
| `dev_addons/constraint_lab/lab_matrix.py` | 7 | the Mate Matrix makes refs from the lab's test parts (64 to 75, 189) |
| `dev_addons/constraint_lab/lab_engine.py` | 2 | the lab's own matcher |
| `part_refgeo.py` | 2 | reference geometry picks (190, 208) |
| `asm_model.py` | 1 | `local_entity` (776) |
| `sketch_edit.py` | 1 | Convert Entities, which reads edges of the part (1719) |
| `part_section.py` | 1 | the section view's face (172) |

Line numbers are those of commit `8042195` and drift; the test of G1 keeps the list true.
