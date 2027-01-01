# Visualize node

**Status:** drawn 2026-11-26 from Ian's decisions on VIS-1 (`../../ISSUES.md`). **Waiting for Ian to approve** before anything is built. Not *Approved* yet.

Hosted copy, interactive, on Ian's Claude account: <https://claude.ai/artifact/6CUNc7WPchrP1nXatpZpDo>

## Boards

| Picture | Board title | What it shows |
|---|---|---|
| `1-workbench-two-nodes.png` | 1 · Workbench: two Visualize nodes | A part wired to a Visualize node (render studio) and Coupled Physics wired to another (result view). A second analysis wired to the same input is refused. The cells of the node and what each can show. |
| `2-result-window.png` | 2 · Visualize window: a simulation result | The result view: the dark vacuum picture, the colour bar, the Result, Look and Rotation cards, and one timeline for the result frames and the turn. |
| `3-render-studio-window.png` | 3 · Visualize window: a part or an assembly | Today's render studio, with the two differences that come from the wire. |
| `4-export-tab.png` | 4 · Visualize window: Export | Format, size, speed, file name, the dashed picture frame, the summary and a progress bar. |
| `5-what-moves.png` | 5 · What moves out of the simulation windows | The Animate box before and after, and each simulation window with the button that moves. |

The numbers and the picture on the boards are examples.

## What the boards decide

- **Block on the Workbench.** `Visualize` stays in *Component Tools* and becomes a block with cells *Input*, *Setup*, *Kept copy* and *Export*. *Input* takes one wire. A small label on the title row says which mode it is in (*Render studio* or *Result view*). Board 1.
- **One input, enforced.** A second wire to the same input is refused, and the block says why. To show two analyses together, wire both into one Coupled Physics block (VIS-1 point 1).
- **Two modes, by the input** (VIS-1 point 2). A part, geometry or assembly opens the render studio. A simulation result opens the result view.
- **Its own copy** (VIS-1 point 3). *Kept copy* shows what the copy adds to the project file. When the simulation was run again the cell shows an orange *source changed* mark; the node changes only when the person updates it (the node's Update, or Update Project). Opening a project changes nothing.
- **Result view** (board 2). A ribbon with *Play*, *Loop*, *Speed*; the start views *Iso*, *Front*, *Top*, *Right*, *Fit to screen*; *Update result* and *Open simulation*. Two tabs: *View* and *Export*.
  - *Result* card: the one field the node took (read-only), its source, frame count, size in the project, when it was copied, and *Update from simulation* (VIS-1 point 4).
  - *Look* card: *Dark*, *White* or *Custom* background, colour bar, edges, axis symbol. No lights, no sky, no floor: the vacuum look.
  - *Rotation* card: animation length, number of rotations (0 gives a still picture in the chosen view), axis X, Y, Z or a direction entered as x, y, z, and the start view (VIS-1 point 6).
  - One timeline holds the result frames (a tick for each saved frame, no cap: VIS-1 point 7) and the turn (0 to 360 degrees), with one playhead.
- **Render studio** (board 3) is today's window: Scene, Appearance, Sun and sky, Spot light, Floor, Cameras, Preview, Render (renamed and regrouped in VIS-12 below). Two things change: *Import source...* goes, because the wire is the source; and the Scene section shows the size of the copy in the project.
- **Export** (board 4). *Animation* or *Still picture*. Formats are the six `anim_export.py` writes today: MP4, GIF, WebP and APNG (the last two with a transparent background), PNG pictures one per frame, PNG pictures with a transparent background. Size, frames per second, quality, playback (once, loop, back and forth), file name and folder (inside the project by default). A summary says the size, frames and time before writing; a progress bar and Cancel show while it writes.
- **What moves** (board 5, VIS-1 point 5). The seven simulation windows keep the basic view, the field choice and the Animate preview. *Export animation...* (and in the Coupled Physics Viz tab *Save image* and *Save animation...*) moves to the node. The auto-turn of the Viz tab goes (CPL-5).
- **Style** (VIS-1 point 9). The boards use the program's palette (`../theme/`) and the ribbon of the Annotator window. The one colour not in the palette is the dark picture background `#1b1f27` and the viridis colour bar, which are the picture, not the window.

## For Ian to say

1. **Background of the vacuum look.** The boards draw it dark. Today's simulation windows draw on white. The *Look* card has *Dark / White / Custom...* so either can be the default. Which should it open with?
2. **Open simulation** in the ribbon of the result view is mine, not in your list: it opens the window the result came from, to change the field before updating. Keep or drop?
3. **Two tabs** (*View* and *Export*), with the rotation settings on *View*. Or a third tab for *Rotation*?
4. **Estimates** on the Export tab (size about 9 MB, about 25 s to write) are examples. They would be worked out from the frames and the format; say if you would rather not see them.

## The 3D view's cameras, sun and spot light (`VIS-3`)

**Status:** approved by Ian 2026-12-12 13:51 (option D) and built (`8940ffe`). Mock-ups, drawn with scratch code before it was built:

| Picture | What it shows |
|---|---|
| `6-markers-compare.png` | Close-ups of a camera, the sun and a spot light: what the program drew until now, option C (line symbols) and option D (solid shapes). |
| `7-markers-option-d.png` | The Cameras step of the window with option D, the one that was built. |

Ian's words (12:23): the cameras were "just like little polygons" and the sun "just an arrow"; they should say what they are and what they point at, "for functionality, they would do exactly the same thing". Then (13:19): about half the size of anything shown so far, and very simple.

- **Camera:** a small body with a lens and a faint solid pyramid from the lens to the picture frame (3.2 body lengths deep, the body is 0.11 of the model's diagonal long). The selected camera is orange, the others blue; the name is next to it. A camera whose position is its target has no direction and is not drawn (as before).
- **Sun:** a disc with a soft glow, 0.06 of the diagonal in radius, and one arrow 0.25 of the diagonal long in the direction the light travels (the old arrow was 0.5).
- **Spot light:** a small lamp, a faint light cone with its ring, and a thin line from the cone on to the target. The cone has the real half-angle; it is drawn up to 0.3 of the diagonal long, shorter for a wide angle (so the ring stays within 0.2 of the diagonal up to 45 degrees) and never past the target.
- **As before:** positions, aim, field of view, the selection colours, the green video path, never pickable, hidden in Preview. Nothing is drawn for a light or a camera that is switched off.
- Option C (the same things as thin line symbols, with the sun as a disc with ray stubs) was not chosen; its builders were scratch code and are not in the repository.

## The ribbon, Cameras and Render pages simplified (`VIS-4`)

**Status:** approved by Ian 2026-12-13 20:45 after two rounds of mock-ups, built (`eebf385`). Ian's words (20:23): "we've overcomplicated the visualize node a little bit", no numbers and no arrows between the steps ("we should already give it that natural flow"), a button that just says what it does, "a lot of button clutter" in Cameras, and Previs and Preview as "its own ribbon buttons" so it is easy to switch between the two; at 20:45 the Render button at the bottom and no explanation under each heading ("going into the appearance ribbon gives you enough context"); at 20:49 "Render items" instead of "What to render".

- **Ribbon:** Scene, Appearance, Sun and sky, Spot light, Floor, Cameras | Previs, Preview | Render. No numbers, no arrows; thin dividers between the three groups. Previs and Preview are lit (teal) while they are the mode; Preview shows its settings page, Previs leaves the side panel on the step it was.
- **Pages:** a heading and the controls, no explanation line. Hints that tell how to do something stay.
- **Appearance:** the last button is **Restore original**.
- **Cameras:** list with + (From the current view, or a standard view), x, up, down, ... (Export cameras, Import cameras) beside it; under it Look through and Set from current view; Camera details (position, looks at, field of view) and Video path are folds, closed at first.
- **Render:** Render items, video file, size, quality, samples, exposure, background, file name and folder, then the big **Render** button, the progress bar with Stop, the last picture with Open, and the log.
- **Scope:** only Visualize loses the arrows and numbers; the other windows with a ribbon (simulation windows, Fencing Generator) keep them until Ian says otherwise.
- **The renderer:** the render process imports mitsuba from the add-on's own `site/` folder (`render_core.use_addon_packages`). This was the "No module named 'mitsuba'" error.

Where: `ui_kit.py` (`StepRibbon` `arrows`, `add_mode`, `add_gap`, `set_mode_lit`, `Fold`), `addons_src/render/` (`render_studio.py`, `render_core.py`, `vis_icons.py`, `vis_guide.py`). Tests: `test_visualize_process.py` (new), `test_visualize_studio.py`, `test_visualize_look.py`.

## The Previs viewport in the Blender Light look, with move handles (`VIS-5`)

**Status:** approved by Ian 2026-12-13 21:57 (option B, "Blender Light", with the same kind of icons as Blender) and 22:06 ("Let's go ahead and run it ... test it inside of your environment ... push to dev"). Built after the mock-ups below; the code commit is in `../../ISSUES.md`. Ian's asks (21:41): a viewport that looks and works more like Blender's, cameras and lights moved by dragging with X / Y / Z locks, a target lock (the camera swings round its target) against no lock (camera and aim move together), and no dots on the projection or the spot light's cone.

| Picture | What it shows |
|---|---|
| `8-previs-blender-light.png` | The approved mock-up (drawn with scratch code before the build). |
| `9-previs-built.png` | The built window: the real studio's helper drawing, drawn offscreen onto the window. |
| `10-previs-move-and-target-lock.png` | The mock-up of a drag with handles, the X / Y / Z lock and the target lock. |

- **Look:** a light grey-blue gradient background, a ground grid on the plane across the up axis (its step is 1, 2 or 5 times a power of ten, about an eighth of the model's diagonal; it fades out in four bands; the world axes are drawn in colour), and Blender's axis colours (X red, Y green, Z blue). Unselected glyphs are dark, the selected one is orange.
- **Glyphs (as Blender's defaults, drawn from memory):** a camera is a pyramid with its frame and the up triangle (filled when selected); a light is a ring with a dot; a spot light has its cone with an end ring, a soft-edge ring, two outline lines, an axis and a dashed line to the ground; the sun is a ring with 12 rays, a direction line and a ground line; a target is a plain-axes cross with a dashed line to its camera.
- **Dots:** `pv.PolyData(points)` gives every point a vertex cell, and the view drew those as dots on the cone and the video path. Every line mesh is now built from points and lines only (`vis_glyphs.polyline`); `test_visualize_markers.py` fails for any mesh with a vertex cell.
- **Move:** the Move button in the corner of the view (on at first). Clicking a camera, target, spot light or sun selects it and shows its ribbon page; the handles appear on the selected one. The handles are Blender's: three arrows, three plane squares and a centre circle, drawn in a second layer over the model (so the model never hides them) and about the same size on the screen at any zoom. A left drag on an arrow moves along that axis, on a square in that plane, on the circle freely; a left drag on the glyph itself moves it freely in the view plane (and selects it). **X, Y or Z held** locks the drag to that axis while the key is held; **Esc** cancels the drag and puts everything back. A drag starts after 4 px, as in the assembly.
- **Target lock** (the button beside Move, and a box in Camera details; one per camera, on at first and saved in the project): locked, dragging the camera swings it round its fixed target and dragging the target turns the camera; unlocked, the camera and its aim move together, no target cross is drawn and the label says "(free)". A spot light: dragging the lamp keeps its aim; its aim point is dragged when the spot light is selected. The sun can be picked but not moved: its place comes from the date, time and place.
- **Not offered:** no handles with Move off, in Preview, while looking through a camera or the video path, or for a spot light that is switched off. The axis gizmo (top right), the hint line and the axis note are display only; a click on the gizmo does nothing.
- **As before:** the mouse is the part window's (middle drag turns, wheel zooms); a left drag on nothing moves nothing. The render ignores the lock.
- **Seen only headless:** the cloud has no graphics card, so the real 3D view could not draw; the window picture is the studio's own helper meshes drawn offscreen and laid over the window. The mouse code ran with synthetic Qt events, not a real mouse, and nothing was seen on Ian's Windows screen.

Where: `addons_src/render/vis_glyphs.py` (new: the geometry, no Qt), `vis_move.py` (new: picking, the drag maths, the second layer and the mouse hook), `render_studio.py` (state, drawing, the window's drag methods). Tests: `test_visualize_markers.py` (rewritten for the new builders), `test_visualize_move.py` (new).

## Sun place, faster controls, Render items, Preview pixels, camera drag, no pixel limit (`VIS-6`)

**Status:** asked for by Ian 2026-12-14 09:40 and approved at 09:57 ("This looks good, go ahead, test local for more cores, push to dev") after three mock-ups drawn with scratch code (nothing built before he saw them). His answers that fixed the design: the Sun gets a **Now button and a city list**; the poor picture is the **Preview** (the Previs view is fine); Render items are **ticks for items and for cameras**; the camera glitch is **flicker or stutter while dragging**. The code commit is in `../../ISSUES.md`.

| Picture | What it shows |
|---|---|
| `11-vis6-sun-and-sky.png` | The Sun page with the Now button, the Place list and the typed numbers. |
| `12-vis6-render-items-cameras-pixels.png` | The Render page: Pictures / Video ticks, the camera checklist with All / None, the Quick previews row, the picture size with the memory line. |
| `13-vis6-preview-pixels.png` | The Preview page with Preview pixels and its note. |

- **Sun (Environment, VIS-12):** *Computer date and time* fills date, time and UTC offset from the clock. *Place* fills latitude, longitude and the UTC offset (daylight saving at that date and time); typing a latitude or longitude switches it to *Custom*. A new project starts at Mesa; existing projects keep their numbers.
- **Typed boxes:** no slider is left in the window (VIS-12); a typed box commits on Enter or when left. Lights-only changes redraw the lights without the model; helper-only changes redraw the helpers.
- **Render items:** Pictures and Video are ticks; the cameras are a checklist (the tick is saved with each camera); Render makes one picture per ticked camera and then the video. *Quick still* and *Quick video* are the old Still preview and Video preview. Old projects tick the selected camera.
- **Preview pixels:** *Screen size* is as before (default). A larger number makes a still picture of the 3D view when it stands still and lays it over the live view; any press, wheel turn, key, resize or change takes it away until the view is still again. The Previs view is not changed.
- **Camera drag:** only the dragged camera's drawing is redrawn while the mouse moves; one full redraw follows the drag.
- **No pixel limit:** the boxes have no limit of their own; from 16 megapixels a line gives the memory the picture takes ("rendering needs several times that"). Memory is the limit: the renderer is not tiled.
- **Seen only headless:** the sharp picture was checked under a virtual screen with software OpenGL (ten VTK shader-error lines appear at its first picture there; cause not found), no real render was run (no Mitsuba in the cloud), and nothing was seen on Ian's Windows screen. Mock-ups are scratch drawings, not the built windows.

Where: `addons_src/render/render_studio.py` (all six; the redraw scheduler, `PLACES`, `zone_offset`, `SharpOverlay`, the Render items queue), `render_scene.py` (new-project defaults), `vis_guide.py` (the guide text). Tests: `test_visualize_speed.py` (new; `OPARA_TEST_GL=1` under `xvfb-run` also checks the sharp picture), `test_visualize_studio.py`.

## Quality: Custom, and no samples limit (`VIS-7`)

Asked for by Ian, Mon 2026-12-14 10:54 and 11:31; the mock-up `14-vis7-custom-quality.png` (Quality as it is, and with the Custom entry) was shown to him first.

- **Custom** is the last entry of *Quality*. It is chosen by itself when the number in *Samples per pixel* is not a preset; a preset sets the number; Custom leaves the number alone; opening a project with a non-preset number shows Custom.
- **No limit of ours:** the box goes to 2,147,483,647 (a spin box's largest). The renderer renders passes of at most 32 samples and averages them; the quick previews keep their own 16 and 24 samples.
- Where: `addons_src/render/render_studio.py` (`QUALITY`, `MAX_SPP`, `quality_of`, `quality_changed`, `spp_changed`), `vis_guide.py`. Test: `test_visualize_speed.py` section 8.

## Roll in Camera details (`VIS-8`)

Asked for by Ian, Mon 2026-12-14 12:05; the mock-up (Camera details now and with the row) was shown first, built as shown: `15-vis8-roll-in-camera-details.png` (the real panel, roll 15).

- **Roll (deg)** between *Looks at* and *Field of view*. 0 = level horizon relative to the project's Up direction; + turns the camera clockwise, - anticlockwise. Stored in the camera's `up` vector: no new field.
- A camera moved by its boxes or dragged keeps its roll; looking through a camera, a typed roll turns the 3D view; the video path turns the roll smoothly (the short way) from one checked camera to the next.
- Where: `addons_src/render/render_scene.py` (`camera_frame`, `camera_roll`, `set_camera_roll`, `path_cameras`), `render_studio.py`, `vis_guide.py`. Test: `test_visualize_roll.py`.

## Look groups (`VIS-10`)

Asked for by Ian, Wed 2026-12-16 08:36 ("it is rare for parts to be different colors ... group/link colors together so that changing one changes them all"); Visualize chosen at 08:39. Built the same morning on the local branch `vis10`; Ian runs the tests on his own computer and confirms before it goes to `dev`. The picture `16-vis10-look-groups.png` is the real Appearance step on Ian's `4 Rail Combo Panel.gpa` (150 % scale, headless Linux): search `Member_`, Select shown, Link selected, then one colour box turns all ten rails.

- **A group holds colour, metallic and roughness.** Transparency and shown/hidden stay per body. Editing any member edits the group; the rest of a member's look still comes from its part (Display tab, else material).
- **Making groups.** Search box and a list of all bodies; Select shown picks everything the search left; Link selected makes a group from the picked bodies (the first one's look is the group's, the others' own looks are replaced: there is no undo in Visualize, Take out is the way back and keeps the look). Add to group, Take out, Ungroup, Restore original, rename.
- **Starting groups are copies of one part, not bodies of one material.** Ian's fence is all "Steel (generic)" with ten different rail parts, so a material rule would put everything in one group. Copies of one part (`<1>`, `<2>`, `[pattern]` stripped from the path) start grouped with no look set, so nothing changes at first.
- **Stored in `visualize.json`:** `look_groups` (id, name, members, the keys the group sets) and `look_seen` (every body name met, so a body taken out on purpose does not rejoin). Old projects open with the automatic groups. Update from original / configurations keep groups; a member that is absent waits for its configuration; a new body joins the group of its copies.
- **Where:** `addons_src/render/render_scene.py` (group functions and the group-aware `effective_look`, `set_override`, `carry_looks`), `render_studio.py` (`fill_appearance` and the group buttons, `ElidedLabel`). Test: `test_visualize_groups.py`.

## Surface wear: rust and worn paint (`VIS-11`)

Asked for by Ian, Sun 2026-12-20 00:48 ("adding rust/surface imperfections to its capabilities", code not to be changed yet) and 01:03 (try it first on simple geometry with a slider, metal assumed, per look group, "I would want to see some pre-visualizations first"); after the pre-visualizations, 01:29: "go ahead and just add it to visualize ... it should be inside of appearance ... I'm gonna go to bed", so the controls follow the Appearance step's own layout and no mock-up was shown first.

- **Where.** The Appearance step, in each body's box and in each look group's box, between the name and Colour: **Surface wear** (None, Rust, Painted wear), **Amount** (slider 0 to 100 %, with the number beside it), **Pattern size** (0.25 to 4), **Seed** (1 to 9999) and, for painted wear only, **Edge wear** (0 to 3). Amount, Pattern size and Seed show only when a wear is chosen. A group shares the wear like it shares colour, metallic and roughness: change one member and the rest follow; **Restore original** clears it with the rest of what the group sets.
- **Rust** treats the body's own colour, metallic and roughness as bare metal that rusts. **Painted wear** treats the body's colour as paint: it chips first along edges and where the surface faces up, the bare steel shows and rusts, and a rust stain spreads round each chip.
- **Amount is the share of the surface that is worn**, counted over all the bodies of a look group together, so 50 % is half of the group's surface, not half on every body.
- **Where the wear goes.** Edges and creases first (how close the surface is to a sharp edge, and how much a point is shut in by its neighbours, measured with the renderer's own rays on all the bodies), then up-facing faces, with a noise that is fixed in space (not a picture laid on each part), so the wear runs on across a joint between bodies. A second noise is stretched along the model's Up direction (Scene > Up direction) for rain streaks.
- **How it is drawn.** The renderer bakes colour, roughness and metallic into three 3D grids per look group (cubes no smaller than 0.5 mm, 6 million cubes shared between the groups) and gives them to Mitsuba as volume textures on the body's material. A body without wear is drawn exactly as before. The bake runs at the start of a render, once, and is kept for the next camera or video frame (about 5 s for the 12-body plate in the pictures on the 2-core cloud machine; larger assemblies were not timed).
- **Where it shows.** Quick still, Quick video and Render. **The live Previs and Preview views do not show it** (they are the 3D view's own drawing, which cannot sample a volume); the Appearance note says "surface wear" is set, and a change to the wear does not redraw the 3D view.
- **Limits, stated in the guide.** No relief: a bump map cannot take a volume texture in Mitsuba, so the wear is colour, roughness and metallic only. The finest rust speckle is as small as the cube (0.79 mm for the plate in the pictures); the cubes share one budget of 6 million, so they grow with the size of the model. The crevice measurement needs the vectorised renderer mode (cuda or llvm); in scalar mode the wear still draws but without the edge and crevice information.
- **Pictures.** `17-vis11-surface-wear-appearance.png` is the real Appearance step with painted wear on the rail group and rust on the post; `18-vis11-rust-amounts.jpg`, `19-vis11-paint-amounts.jpg`, `20-vis11-pattern-size-and-seed.jpg` and `21-vis11-edge-wear.jpg` are the pre-visualizations (a separate prototype of the same algorithm, 128 samples, not the built code); `22-vis11-built-rust.jpg`, `23-vis11-built-paint.jpg` and `24-vis11-built-video-frames.jpg` are renders of the built code from a Visualize project of a real assembly (plate and two posts, 50 % on every body, 128 samples; the video frames are a three-frame PNG sequence at 16 samples, one bake for all three). `VIS-11-work-record.docx` has all of them with the test results.
- **Where (code).** `addons_src/render/render_wear.py` (new: the bake), `render_core.py` (`build`, `render_cameras`, `render_video`), `render_scene.py` (`wear_of`, `set_wear_field`, `scene_for_render`), `render_studio.py` (`wear_rows`), `material_look.py` (`wear`, `WEAR_DEFAULT`, `combine`). Tests: `test_render_wear.py` (new, 40 checks), `test_visualize_wear.py` (new, 60 checks).

## VIS-12: icons and layout round (2027-01-01)

**Status:** asked for by Ian Fri 2027-01-01 08:39 ("we are going to change layout and icons"); every picture was approved one by one, then the list below at 11:47 and "go ahead and change the code now" at 11:53. Built locally, not pushed.

| Picture | What it shows |
|---|---|
| `20-vis12-window.png` | The real window: the ribbon with the new icons, the Scene page with the Floor fold, the part window's view cube (top right) and compass (bottom left), no corner buttons and no hint line. |
| `21-vis12-pages.png` | Scene, Appearance, Environment and Spot light as built. |
| `22-vis12-cameras.png` | The Cameras page: the list as tall as its cameras, the five buttons in the row of Look through and Set from current view. |
| `23-vis12-icons.png` | The ribbon icons and the list-button icons. |

- **Ribbon:** Scene, Appearance, Environment, Spot light, Cameras | Previs, Preview | Render. *Sun and sky* is **Environment** (the step key is still `sun`); the **Floor** step and its button are gone (a fold of Scene). Icons (`vis_icons.py`, layered in the icon kit, no raw colours): Scene = the XYZ compass picture (`vis_compass.py`, a copy of Chain's, so Visualize does not need the Chain add-on), Appearance = a painter's palette, Environment = sun and cloud, Spot light = a yoke can with four rays, Cameras = a still camera with an amber flash, Previs = the Part cube in thin black lines (stroke 1.0, **no dashed hidden edges**), Preview = a lit purple cube with its shadow on the floor, Render unchanged.
- **Viewing window:** the Blender axis gizmo is replaced by the Part window's **view cube** (`navview.attach(..., cube=True)`, top right) and **compass** (`add_compass`, bottom left, not pickable). The background gradient, grid and world axes, the floor plane, the header and the scrub bar stay. The **Move** and **Target lock** corner buttons and the gray hint line at the bottom are gone; the colored "Move along X" note at the top during a drag stays. A press on the cube is the cube's: it never takes or selects a camera drawn behind it (`over_cube`).
- **Scene:** *Up direction of the model* is **Vertical orientation** (same six choices). The **Floor** fold (open) holds *On*, *Height* with an **Auto** tick (ticked: the height is greyed and the floor sits at the bottom of the model, also after the model or the vertical orientation changes; it is applied in `draw_scene`, so whatever changed the model is followed), *Roughness* as a typed 0 to 1 number, and *Colour* last. A new project starts with Auto ticked; a project saved before Auto existed opens with Auto off and keeps its height (`floor["auto"]`).
- **Appearance:** no gray text: the top note, the material line under each body, the "where the look comes from" line and the group's member line are gone; the search box says **Search**. What the lines said is in tooltips (Restore original; the group's name box).
- **Environment:** page title *Environment*; *Sun shadows*; *Computer date and time*; **Brightness (%)** and **Even light (%)** are typed whole numbers (5 to 400 and 0 to 100; stored as before, value / 100). **Spot light:** *Power* is a typed number (1 to 300). No slider is left in the window, so the held-slider redraw rule is gone with them: a typed number counts at Enter or when the box is left.
- **Cameras:** the list is as tall as its cameras (one row at least, eight at most, then it scrolls). The five list buttons (+, delete, up, down, more) are all 26 x 26 with the same ink (icon kit `vz_cl_*`) and sit in the row of *Look through* and *Set from current view*, right-aligned; the list has the whole width. Up and down stay: the order of the list is the order of the video path. Camera details has **Move in the view** (was the corner button; holding X, Y or Z while dragging still locks the drag to that axis) above **Target lock** (the words after it are in the tooltip). Video path: no gray notes; *Path* is **Curved** or **Straight**, *Speed* is **Constant speed** or **Ease in / out** (stored by position, so saved projects read the same); the line about the frames appears only with two ticked cameras.
- **Where (code):** `addons_src/render/render_studio.py`, `vis_icons.py`, `vis_compass.py` (new), `vis_guide.py`, `render_scene.py` (`floor["auto"]`). Tests: `test_visualize_layout.py` (new), and changed to the approved spec: `test_visualize_studio`, `_look`, `_groups`, `_wear`, `_speed`, `_move`, `_markers`, `_import`.
- **Seen only headless:** the pictures are the real window under a virtual screen (software OpenGL); nothing was seen on Ian's Windows screen.

## Where the build is

Not started. When approved it is built in steps, each with its own item (VIS-1 *Fixed when*). CPL-5 (remove the auto-turn) does not wait for this.

`source/` holds the board files for the Design artifact type. They need that type's runtime to open; open the hosted copy instead.
