# Design: the Chain Generator add-on (a chain that hangs along a path, locked, one assembly out)

Asked for by Ian, Wed 2026-12-16 09:39 ("a chain generator ... in many parametric modeling tools, making linked chain is difficult to make look natural"). Reshaped by him the same morning:

- 10:02: "I want this to work similar to a motion study, where I can lay the general path, have it crunch how it would hang in steady state, then lock in that position."
- 10:32: "It will really be a mixture of a lot of different scenarios so the solver should be robust and cover different situations. Also the chain initial condition should be able to handle 3D splines/lines/curves."
- 10:35: "the chain node would be able to input an assembly, so the chain is a finishing touch. The output should also be an assembly so then the final render would be the visualize node."
- 10:54: "I think that this should be good for initial testing. Lets go ahead and make the node, create the tests so that I can test them locally, then I will confirm with you after the tests and push to dev."

Built the same day on the local branch `chain` (commit `0b23a73`), run on Ian's computer (479 jobs: no chain test fails on Windows) and **pushed to `dev` at his go (12:35)**. Then, 13:05 to 13:25, Ian said that wiring the block "buffers and is slow to open", that it "is also not an addon like the other optional node options", and asked for the load to happen "on a different thread" and for the chain generator to be an add-on: see **The add-on and the load** below (CHN-4, CHN-5; local branch `chain2`, commit `096633f`, **not in `dev` until Ian has run the tests and confirms**).

## The workflow

Part / Assembly / Truss / Fence (optional) -> **Chain Generator** -> Assembly or Visualize.

- **Input** (optional): an assembly, or a part, truss or fence block wired into the **Source** cell. The chain hangs over it, rests on it and can be pinned to it. With nothing wired, the chain hangs in empty space (or over a floor).
- **Output**: ONE assembly, the input plus the links. Every link is a component, **all instances of one embedded part "Link"** (a swept stadium, one `imported` feature), so the assembly stays small and Visualize, the drawing and the mass properties take it as they take any assembly. The links are in the **chain's own coordinates = the input's coordinates**.
- **Lock**: Solve lays the chain down; **Lock this position** keeps those links in the project. The block gives nothing to other blocks until it is locked (Visualize says why). If the input or a setting changes after the lock, the window says the lock is **out of date**; the locked links stay what the block gives until the chain is solved and locked again.
- **Chain project**: its own folder `<name>.chain` with `project.json` (format `openpara-chain`: path, link, pins, lock) and `source.gpa` (the input). Opens from *File > Open*; in the Workbench the block holds the same files.

## The window (`chain_tab.py`, `chain_view.py`, `chain_icons.py`)

Ribbon on top (**Input, Path, Link, Pins, Solve, Output**), side panel left, 3D view right (the same pieces as the Fencing Generator window). Picture `2-chain-window-steps.png` (steps 1 to 4) and `1-chain-window-solve.png` (step 5 after a solve).

1. **Input**: *Input...* / *Load example* / *New project...*; the parts of the assembly the chain may touch (checkboxes); a floor at a Z; friction.
2. **Path**: the rough line the chain starts along: a table of 3D points (typed, or *Add points in the view*: a click in the 3D view), through them as a **smooth curve** (3D spline) or **straight pieces**. Any 3D line, spline or curve works; it need not be near where the chain will rest.
3. **Link**: *Short / Standard / Long / Stud* link (the wire, opening length, opening width and bend limit it sets, each can be typed), and how many links (as many as fit the path, or a number).
4. **Pins**: where the chain is held: its start, its end, or **any link** (the table counts links from 1), at a point typed or picked in the view, with an optional peg direction.
5. **Solve**: gravity direction, *Move crossing wires apart afterwards*, a time and a step limit, **Solve** (runs in a thread, with a progress bar and **Cancel**), the checks in words, **Lock this position** / **Unlock**.
6. **Output**: what the block gives, *Save assembly...* (a .gpa anywhere).

*Show* menu in the view: the input (fade it), the path, the pins, the floor, the links (and the locked links).

## The solver (`chain_solver.py`)

Position-based dynamics on the **link centres**, in wire diameters (d = 1), red-black Gauss-Seidel. The rules: pins; the pitch between neighbours (not further than the opening allows, not closer than the link can come: `0.75 Li` to `Li cos(bend) 0.995`); the bend limit; self-avoidance (wires of links that are not neighbours must stay apart); a tip-based hook rule (a link hangs through the opening of the next, not beside it); contact with planes, bars and **meshes** (the triangles of the input assembly) through a support function with the link's frame; friction; creep detection; at rest up to 12 rounds of crossing-wire correction; `verify()` then measures clearance, pins, bend, pitch, penetration and whether it settled, and `ok` means no problems.

Thresholds: clearance 0.94 (1.0 = wires touching), penetration 0.12 d, pin miss 0.35 d.

## The add-on and the load (CHN-4, CHN-5)

**An add-on like the others.** The Chain Generator lives in `addons_src/chain/` (it was in `dev_addons/chain/`). `addon.json` has the `id` chain and the program's version, `addons.CATALOG["chain"]` says the same as the manifest (a test keeps them equal), and `chain` is in **`addons.NOT_RELEASED`** like Motor Control: a normal OpenPara and the Playground in Testing mode do not know it, a release does not carry it (`release.yml` checks that `addon-chain.zip` is not in it), and the Playground in Full dev mode offers it (`playground.yml` installs it in its smoke test). To release it, take `chain` out of that list. Where it is not installed the Workbench block says "needs the add-on 'Chain Generator'".

**Why opening was slow.** The window loads the input assembly without a window: every part is rebuilt, and every face of every part is meshed for the 3D view. `Body.mesh()` measured the bounding box of the **whole solid again for every face** (to choose the mesh tolerance): about 78 % of the time. A wired Fence panel (a welded or chain link panel is hundreds of faces) took 1.4 to 2.7 s, every time the window was opened again.

**What changed.**

1. The bounding box is measured **once per body**; the meshes are made when the input is loaded.
2. The **last three loaded inputs are kept**, by the digest of the input text: opening again, refreshing a wire or a second chain on the same input is instant (0.02 s).
3. A new input is loaded on a **thread of its own** (`LoadJob`, like the solver's `SolveJob`). The window is there at once; the Input step says "loading the parts..."; Solve is off until the input is there. If the input is replaced while it loads, the old answer is not used (a generation counter). Closing the window waits for the thread (`shutdown()`, which the program already calls). A script that asks for a job while the input loads waits for it (`wait_input()`).
4. **Where a thread cannot be used** (`OPARA_CHAIN_SYNC_LOAD=1`, a thread that cannot start, or one that fails with an error that is not "the input is broken") the window loads the input itself, which only takes longer.
5. `exchange.mesh_solid` has a lock now: two threads can rebuild parts.

Why not only a thread: OpenCascade keeps Python's lock while it works, so a plain thread does not keep the window smooth (measured: the longest pause of the window was 0.45 to 0.5 s with a thread alone). The bounding box fix and the cache come first; the thread then takes what is left off the window's own thread.

![The window while the input loads, and a moment later](4-chain-loading.png)

**Measured** (cloud machine, 2 cores, headless; the same input assemblies before and after; Windows numbers will differ):

| Input | Window stuck, before (first open) | Longest pause now | Input there and drawn, now | Opened again, before / now |
|---|---|---|---|---|
| 4 Rail Combo Panel (4 parts) | 0.81 s | 0.05 s | 0.53 s | 0.77 s / 0.02 s |
| Welded mesh panel, 50 mm | 1.42 s | 0.17 s | 0.40 s | 1.38 s / 0.02 s |
| Chain link panel, 50 mm | 2.69 s | 0.23 s | 0.69 s | 2.67 s / 0.02 s |

![Before and after](5-chain-load-times.png)

**Tests.** `test_chain_load.py` (new, 39 checks: the add-on and its catalog entry, the release and Playground zips, the bounding box asked for once, the cache of three, the window's call coming back at once while a 150-face plate loads, the label and the Solve button, the result equal to a load on one thread, a replaced input not used, a broken input, the three fallbacks, a job asked for while loading, closing during a load); `test_chain_core.py`, `test_chain_tab.py`, `test_wb_chain_link.py` follow the new folder and wait for the input where they read it.

**Limits.** Seen only headless on Linux, not on Ian's Windows computer. The window can still **pause for a moment** while the input loads (the pauses above). If that is noticeable on Windows, the next step is a separate process for the load (CHN-7). The icon of the block and the tab is still open (CHN-6): three options were drawn and Ian has not picked.

## The icon (CHN-6)

![The Chain Generator icon, before and after](6-chain-icon.png)

Ian did not want the first three options (a diagonal of three links, a chain between two posts, a chain from a bar), nor a second drawing of flat rings whose links only touched. He gave a photo of a three-link coupling set as the reference ("make sure that the chain links are connected"). The icon is made from **three real 3D links**: a round wire swept round an oval, the middle one flat and the outer two hanging down as in the photo, each threaded through the next (the centre lines of the wires never come closer than one wire's width, so they touch and never cross). They are seen from the front and above and turned on the diagonal so that three links fill the 24-unit grid, and drawn in the icon kit's own look (navy line, the middle link in the teal of assembly structure). At every crossing of two wires the one nearer the camera is drawn over the other with a small gap round it, which is what makes the links read as joined.

One drawing, `tab_chain` in `icon_set.py`. The tab of kind `chain` uses it (before, the tab had no icon) and the Workbench block takes it through `TWIN` in `wb_kit.py`. The ribbon icons inside the window are unchanged (CHN-8). Test: `test_icon_kit.py`.

## What the tests say (and what they do not)

`test_chain_core.py`, run on the cloud machine (2 cores, 230 s):

- **Named scenes**: level line, over a bar, rough starts (three), stud link: all come out clean. Floor and wall: clean. **Helix** (clearance 0.906, bend 26.8 deg) and **heap** (clearance 0.916, three crossing pairs) are **not clean** and are only reported.
- **Catenary**: the sag of 23.13 against the analytic 23.29 (0.7 %).
- **The built-in example** (two posts and a bar, chain pinned to the post tops): 30 links, clearance 0.97, bend 20.3 deg, rests on the bar, 33 components out, about 15 s.
- **40 mixed cases on all cores**: kinds A (two pins at random 3D points, random 3D spline), B (one pin, the chain falls to the floor and wanders in 3D), C (two pins and a bar), D (a free chain dropped on the floor), E (two pins, a floor under them and a bar between); 8 of each. **27 of 40 clean**: A 8/8, B 4/8, C 8/8, D 6/8, **E 1/8**. The test passes at 24 or more; the ones that do not come out clean are named with what the checks found (crossing wires, creeping that did not finish, one penetration of 0.12 d). The E cases (a long chain over a bar and a floor) are the weak spot; the window says so on the Solve step when the checks fail, and **Lock** then asks first.

**Limits Ian should know before he trusts it:**

- The chain is a set of **points with orientation rules**, not rigid bodies with real collision shapes: links that are tight, or heaped, can cross wires. This is what the failing cases are.
- Seen **only headless** (offscreen Qt, and a virtual screen with software GL for the pictures); **not seen on Ian's Windows screen**; 3D point picking with a real mouse is tested by calling the pick, not by clicking.
- The weak spots are named in `planning/ISSUES.md` (CHN-2 and CHN-3).

## Where

`addons_src/chain/` (`addon.json`, `chain_solver.py`, `chain_scenes.py`, `chain_core.py`, `chain_tab.py`, `chain_view.py`, `chain_icons.py`; `addons.py` has its catalog entry and `NOT_RELEASED`; `exchange.py` the lock); the Workbench side in `dev_addons/workbench/wb_tools.py` (`ChainAdapter`, `chain_assembly`, Visualize's Model cell), `wb_project.py`, `wb_parts.py`, `wb_import.py`, `wb_kit.py`, `wb_icons.py`. Tests: `test_chain_core.py`, `test_chain_tab.py`, `test_wb_chain_link.py`, `test_chain_load.py` (and `test_wb_motor_visualize.py`, whose Model cell now takes `("geometry", "chain")`).

Word records with the pictures: `CHN-1-work-record.docx` (the node) and `CHN-4-5-work-record.docx` (the add-on and the load).

**2026-12-19 (CHN-16): the chain is a live physics simulation.** The Solve step is gone (ribbon Input | Chain | Output); the Chain page has a Simulation fold (Float | Run, Gravity, Damping, Settle now, Lock this position, Unlock), the chain can be locked at any moment, and the view moves and turns links as the part and assembly windows do (view cube, F, X / Y / Z). See `CHN-16-work-record.docx` and `8-chain-sim-*.png`; the sections above describe the older Solve window.
