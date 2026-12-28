# 3D view: look, hover and the geometry selector

**Status:** asked for by Ian on 2026-11-27 and confirmed by him the same day ("Yes, go for it"). **Built** the same day as VW-1 to VW-4 (see `../../ISSUES.md`); pushed to `dev`, not yet looked at by Ian in a running window. There are no boards for this one: Ian's reference was screenshots of another CAD program's window, which are not filed here. What was agreed is written below.

## What Ian asked for

1. **A neutral colour.** Parts and assemblies were drawn in colours (an assembly cycled through six: blue-grey, tan, green, purple, yellow, teal; a part window used one blue-grey). Modern parametric programs use one neutral grey with ordinary lighting. Ian chose **60 % grey**.
2. **Hover shows an outline, a click fills.** The cursor over a face draws an outline along its edges (the holes included); an edge or a point lights up itself; a click fills the face solid. Ian chose **orange** for the outline and **blue** for the fill.
3. **A soft shadow on the floor under the part**, as in the reference pictures. On by default.
4. **Every one of these is a setting** that can be turned off or recoloured (File > Settings > 3D View).
5. **A geometry selector**, as in Ansys: **General, Point, Edge, Face, Body**. The chosen kind gets a wider pick distance, so a corner or an edge is easy to hit without the other kinds getting in the way. Beside the **Show** button in the part and assembly windows, and in the 3D simulation windows. In the simulation windows **Body** chooses a whole part (its material and mesh size), and points and edges can carry supports, loads and heat.

## Settings (File > Settings > 3D View, and Picking & Snapping)

| Setting | Key | Default |
|---|---|---|
| Highlight what is under the cursor | `hover` | on |
| Also with the General selector | `hover_general` | on |
| Shadow under the part | `shadow` | on |
| Part colour | `part_color` | `#999999` (60 % grey) |
| Hover outline colour | `hover_color` | `#ff7300` (the selected-dimension orange) |
| Selected face colour | `select_color` | `#00b4ff` |
| Rotation point colour (middle button down) | `pivot_color` | `#1fb85a` |
| Point pick distance (Point selected) | `pick_point_px` | 14 px |
| Edge pick distance (Edge selected) | `pick_edge_px` | 10 px |
| 3D pick distance (General) | `pick3d_px` | 4 px (as before) |

A colour set on one part (Display tab) or on one component of an assembly still wins over `part_color`.

## How the selector behaves

- **General** (the default) is what the windows did before: a point close to the cursor wins over an edge, an edge over a face.
- **Point, Edge, Face** pick only that kind, with the wider distance for points and edges. A click that is not on that kind picks nothing.
- **Body** picks the whole part (or component). Hover outlines the whole body; a click selects it.
- **Tools** that pick geometry of more than one kind. In the part window Measure starts with the bar on General (and Fillet and Chamfer always pick by General, whatever the bar says). In the assembly the tools (Mate, Reference geometry, Pattern, Mirror plane, Axis pick, Measure) take the bar back from Body to General, because a whole body means nothing to them; Point, Edge and Face stay as chosen. In a sketch the sketch editor does its own picking and the bar is greyed.
- In the assembly's normal mode a click still selects a component, whatever the bar says. The hover outline follows the bar (Body, Face, Edge, Point) and, with General, outlines the point, edge or face under the cursor as the part window does (VW-6); the setting `hover_general` leaves the General outline out. A General click on a component still selects the whole component.
- The old Faces / Edges / Points toggles in the Mate panel are replaced by this bar, so there is one place. (The assembly already had a Show button; the bar sits beside it, as in the part window.)

## The shadow

A soft contact shadow is drawn on a floor under the lowest point of the model (Z up): the model's shape is flattened onto the floor along a light that comes from above and a little from the front left, blurred, and drawn as a transparent picture. It is made again when the model changes, not on every turn of the view, and it is hidden when the view looks from below the floor. It is a picture, not a real-time shadow, so it costs almost nothing while rotating. Models with more than a set number of triangles use a coarser picture.

## The 3D simulation windows (VW-3, VW-4)

The Structural, Thermal 3D and CFD 3D windows have the same bar, beside the Show button, with the same pick distances. What each window takes on what is picked:

- **Structural.** Support (fixed or a prescribed displacement) on faces, edges or points. Force on faces **or** edges (shared by area, or by length), or on one or more points (shared equally). Pressure on faces only.
- **Thermal 3D.** Temperature on faces, edges or points. Heat (power) on faces **or** edges **or** points. Flux, convection, radiation and insulation on faces only.
- **CFD 3D.** The bar has General, Face and Body; Point and Edge are greyed and their tip says why (an inlet, an outlet and a wall are faces). General picks a face; Body picks a part.

How selecting works in all three:

- **Selecting.** A plain click replaces the whole selection (faces, edges, points or a body); Ctrl or Shift adds to it or takes from it. Selected faces are filled with the selected colour; selected edges and points are drawn in the hover colour, thick, over the part.
- **Body** chooses a part: all its faces take the selected colour and its row is selected in the tables of the material and of the element size. A body cannot carry a support or a condition, and the status line says so ("a whole part is for its material and element size").
- **Edges and points are on the geometry.** A condition on an edge is applied to the mesh nodes that lie along that edge: the corner nodes on it, and the mid-edge nodes between consecutive corner nodes. The loads are shared by length (quadratic: L/6, 4L/6, L/6 per piece; linear: L/2), a point condition goes to the corner node at the vertex. Closed edges (a circle) work. The mid-edge nodes of the quadratic mesh are straight midpoints, so on a curved edge only the corner nodes lie on the curve: the window uses the corner chain and finds the mid nodes between them.
- **When the mesh has no nodes there**, the window says so and does not approximate: "this mesh has no nodes along that edge ... Use a face ..." when none lie on it, and "does not follow all of edge N (its nodes cover X % of it)" when only part of it is covered. A hexdominant mesh gives this on many edges, and Thermal does not take a hexdominant mesh at all.
- **One edge or one point alone cannot hold a part.** The solve reports that the part is free to move or turn; add a second support.
- **Marks.** Edges and points that carry a condition are drawn over the part in the colour of that condition's tag (the part window's outline focus "Conditions" shows them). The selected-face blue (#00b4ff) is near the Support tag blue; both colours are settings or tags that can be changed.
- **Assemblies** keep their per-body soft colours in the simulation windows (so the parts can be told apart where the material or mesh differs), and there is **no floor shadow** in these windows. The part colour setting colours a single-part simulation window.
- Data: a support or load keeps `"faces"` (always, possibly empty) and may add `"edges"` and `"points"` (each as a signature that is matched again after a re-import, `solid_geom.edge_sig` / `match_edge`). Old projects open as they were.

## Not changed

The render studio's materials, the drawings, the Workbench canvas and the simulation result colours are not part of this. Ian's own colours on parts stay.

## Limits

- The shadow is a picture (flattened, blurred), made again when the model changes; models above about 900 000 triangles get none. It is not drawn in the simulation windows.
- The lighting is a little brighter than before so that the grey reads as grey.
- CFD 3D keeps Face and Body: an inlet, an outlet and a wall are faces.
- A condition on an edge or a point needs mesh nodes there (above). Point and edge conditions for CFD are not part of this.
- The new colours are registered in `planning/design/theme/palette.json` (tier "viewport"): #999999, #ff7300, #00b4ff, and (VW-6) the rotation green #1fb85a.

## Turning, panning and zooming (VW-6)

Asked for by Ian on 2026-12-10 ("rotate like SolidWorks, not like Blender") and confirmed by him over three rounds the same evening; built the same night. The mouse keeps its old mapping (middle drag turns, Ctrl + middle drag pans, Shift + middle drag zooms, the wheel zooms, a left drag never moves the view); what changed is **what the view turns about** and **how the wheel zooms**.

### Rotate about a feature

- When the middle button goes down, the program picks a **rotation feature** and the view turns about its centre. The feature stays where it is on the screen while the model turns (it does not jump to the middle of the window).
- **General** selector: the nearest **point, edge or face**. **Point, Edge, Face**: only that kind. **Body**: the body (its box centre). Centres: a point is the point; an edge is the middle of its bounding box (the middle of a line, the centre of a circle); a face is its area centroid.
- **Nothing is needed near the cursor.** The nearest feature is measured in **screen pixels**, with no depth ranking and no distance limit, so the cursor can be over empty space. Only features that are **visible** count (a corner behind a surface does not). A tie within 2 px goes point, then edge, then face, then body.
- If **nothing at all** is visible (the model is out of view) the view turns about its focal point as before. In an **active sketch** it also behaves as before. Reference planes, axes and the origin are not features.
- The pick does not depend on the hover settings: with `hover_general` off the General outline is gone but the rotation feature is chosen the same way.
- **Colour.** While the middle button is down the feature is drawn in the rotation green (`pivot_color`, default `#1fb85a`), from the press (before any movement). It replaces the orange hover outline, and goes when the button is let go. Orange is the hover, blue the selection, green the rotation.

### Zoom

The wheel zooms toward the **surface point under the cursor**. Each notch moves the camera a fixed share of the distance to that point, with a floor (5 % of the model size), so the steps stay steady as you go in instead of shrinking towards nothing (the old crawl, where each notch was a share of a distance that kept getting smaller). The camera stops a little before the surface (0.3 % of the model size) and the near clipping tolerance is lowered, so the surface is not cut away at that distance. With nothing under the cursor the camera moves along the cursor's ray and does not stop.

### Where

`navpivot.py` (the maths and the choosing, no Qt: turning about a point, the zoom step, the nearest-in-pixels rule, the hidden test, a ring search around the cursor), `nav.py` (the mouse hook: press, move, release), the feature providers `nav_feature`, `nav_show`, `nav_hide` in `pm_app.py` and `assembly.py`, and `navview.py` (the same for plain pyvista views, see below). Tests: `test_nav_pivot.py` (the maths against VTK, the pivot fixed on the screen, 150 and 120 notches of zoom, nearest feature against a separate calculation, hidden corners, each selector, the colours, sketch and nothing-in-view, in the part window and the assembly); `test_nav.py`, `test_nav_left_drag.py`, `test_zoom_setting.py` still pass.

### The other 3D windows (VW-7)

Every window with a 3D view that is not the part window or the assembly has the same mouse, made by `navview.py`. It has no model of its own to ask for a feature, so it **reads the features off the meshes on show** (only visible, pickable surfaces and lines count; the things drawn over the model for information do not):

- **Faces** are smooth patches (neighbouring triangles whose normals differ by less than 30 degrees), with their area centroid. **Edges** are chains of sharp edges (more than 30 degrees) and open borders, cut at corners (where the chain meets three or more edges, or turns by more than 40 degrees); a closed rim is one edge and its centre is the centre of the circle. **Points** are the corners, the ends of lines and loose points. Coincident points are welded first. A closed smooth body (a scanned bone, say) has no edges and no corners: its patches are the faces, and the green layer fills the patch.
- The choosing is the one of the part window (`navpivot.choose`: nearest in pixels, visible only, ties point, edge, face), and a point or an edge within the General reach (4 px) beats the face under the cursor. The model is read once per change of the mesh (a mesh of 180 000 triangles: 0.23 s the first time, 0.4 s a press).
- Mouse: middle drag turns, Ctrl + middle drag pans, Shift + middle drag zooms, the wheel zooms to the cursor (Flip zoom reaches these windows through `window.nav`). **A left drag moves nothing**; a left click (no drag, 4 px) still picks, through `NavView.pick_click` (pyvista's own picking needs its own mouse style, which these windows no longer have). Nothing visible: the old turn about the focal point.

| Window | File | What counts |
|---|---|---|
| Mesh viewer | `dev_addons/mesh/viewer.py` | the mesh (not the zone sphere); zone pick and facet selection (click and box) kept |
| Voxel FEA tab | `dev_addons/fea3d/tabs.py` | the source, the voxels, the result (not the nodes drawn over them); the box that selects nodes kept |
| Truss Generator | `addons_src/truss/truss_tab.py` | the members (not the outlines, dotted sketch lines or joint marks); `enable_pick` kept |
| 3D FEA, 3D Thermal, 3D Fluid | `dev_addons/solid_fea/solid_view.py` (also `cfd3d_view.py`) | the part, the result surface, the mesh on show, the slice of a flow (not a flow line); the geometry-selector click kept |
| Visualize (Render Studio) | `addons_src/render/render_studio.py` | the bodies, in Previs and Preview (not the floor, the lights or the camera marks) |
| Part Generator, Gear systems | `addons_src/partgen/partgen_dialog.py`, `gearsys_page.py` | the generated solids (not their edge lines) |
| Slice dialog (Simulation) | `addons_src/simulation/sim_slice.py` | the model (not the planes, the cutting plane or the cut); the click that chooses a plane or face kept |

The Constraint lab probe is a diagnostic about the part window's mouse style, not a view, and is unchanged. The 2D "Sketch" view of the Mesh viewer is a 2D view and is unchanged.

One bug found on the way: pyvista hangs a left-release observer on the mouse style it finds, so after the empty style replaced it the 3D FEA face click never fired. `solid_view.py` now registers its click observers after the style is settled.

**Tested** headless (offscreen Qt, real mouse events sent to the widgets): `test_nav_view.py` (the engine: shapes, the features against a separate projection, hidden corners, the pivot fixed on the screen, the zoom steps, nothing in view, a large mesh) and `test_nav_viewers.py` (one section per window above). **Not tried** on a real Windows machine with a real mouse, and nothing was looked at with a real GL window (the lit Preview of Visualize in particular).

## Plane letters (VW-8, redone as VW-9)

Asked for by Ian, Thu 2026-12-10 23:23: while making a Symmetric mate you must pick a plane, and in the view the three origin planes are three coloured squares with nothing to say which is which. SolidWorks puts a letter at a corner of each; so does OpenPara now.

First try (VW-8, `d1d3f23`): a text label in screen coordinates, always upright and facing the viewer. Ian (23:45): not what he meant; he wanted the letter **in the plane**, as if cut out of it, with the same faint outline the blue and the green plane have, and the red plane should have that outline too. After mock-ups of three ways (letter cut out of the fill; corner notch; letter on a tab) he chose the cut-out and, after two rounds of "half the size", 8 % (23:54).

- **F, T, R** (Front, Top, Right) are **holes in the translucent fill**, in the top right corner of the square, and the **edge of the letter is outlined** with the same thin line as the square (the plane's colour). In the part window and in the assembly window. Always on while the planes are shown: it follows the plane's checkbox in the tree and Show > Planes. (Ian: "I would like to always have them on.")
- Size: the letter is **8.25 % of the plane's side** tall, **3 % of the side** from the top edge and from the right edge, DejaVu Sans Bold shapes. It is geometry of the plane, so it turns, shrinks and grows with it. It reads correctly from the side the plane's normal points to (the standard Front / Top / Right views look from there) and **mirrored from behind**, like lettering on glass.
- The plane's own frame (right, up, normal) is right-handed so that holds: Front right = +X, up = +Z (normal -Y); Top right = +X, up = +Y (normal +Z); Right right = +Y, up = +Z (normal +X). These are the same frames as `pm_model.BASE_PLANES` (x_dir, y_dir, z_dir) and, in the assembly, `asm_model.BASE_N` and `BASE_X`.
- Reference planes (Plane1 ...) get no letter: their names do not fit one, and they have names. A component's own Front / Top / Right planes are not drawn in the assembly's view (they are picked in the tree), so they have none either.
- **All three planes are outlined** in both windows. (The assembly's Right plane had no outline: `asm_model.entity` gave every world plane x = (1, 0, 0), which is along the Right plane's normal, so the in-plane frame was a line. VW-8's R therefore sat at the end of the X axis, and its test missed it because it checked the letter against corners worked out from the same collapsed frame. Each plane has its own x now, `BASE_X`.) The part window used to draw fill only; it draws the outline too now, thicker on the selected plane.
- Built by `planetag.py` (`draw_plane(pl, pv, name, half, rgb, opacity, line_width, pickable)` returns the fill and the outline actor, centred on the origin) from `planetag_glyphs.py`, numbers made by `tools/make_planetag_glyphs.py` (matplotlib and shapely are used only there, not at run time: no new dependency). Run the tool again only to change the size. `asm_refs.draw_world` and `pm_app.draw` call it; the part window scales both actors about the origin when the planes grow with the sketch (`rescale_planes`).
- **No stripes where a face lies on a plane (VW-12):** `draw_plane` draws the fill and the outline `DEPTH_PULL` (-2) depth steps nearer to the viewer, the amount the reference geometry uses. Without it, a part's face exactly on the plane (a sketch on Front, extruded) is at the same depth as the fill and the card picks one or the other pixel by pixel: stripes, worse the closer you zoom. The offset is in depth-buffer steps, so it holds at every zoom; the price is that a face on a plane always carries the plane's faint tint.
- **Picking:** the Right plane in the assembly is now bounded for picking too (a ray far outside the square no longer picks it; read from the code, it used to pick the whole infinite plane). In the part window only the fill is clickable: a click inside the letter's hole goes through to what is behind (at the usual zoom the stem of the letter is narrower than the click's reach, so it still selects the plane).

**Tested** headless in `test_planetag.py` (92 checks): the glyph numbers (size 8.25 % / 3 %, in the corner, not mirrored, fill = square minus the letter, 4000 random points near the corner agree with an independent point-in-polygon, the R's counter is fill); the frames (right-handed, equal to the part window's base planes and the assembly's world planes); the outline of every plane spans the whole square in both in-plane directions (the Right regression); `draw_plane` (flat, pickable fill only, opacity, width, colour); the part window (three planes with outline, plane off in the tree, selected plane stronger, Show > Planes, scale, reference plane); the assembly window (frame for picking, outline and fill of each plane, Right plane picked by a ray through it and not by a ray far outside, checkbox, Show > Planes, a reference plane is a plain square). The real look was seen in renders under a virtual X display (part window and assembly window, iso and the standard views, close-ups of the corners) and looked right. **Not seen on Ian's Windows laptop** (a real GL driver, display scaling, line widths on a high-DPI screen).

## Outlines in the picture (VW-10)

Asked for by Ian, Fri 2026-12-11 (07:51-08:51): next to the SolidWorks clamp the parts look "fake", because the surface and the outline are two different things (a mesh, and line actors pushed toward the viewer by `pull_px`); and zoomed out, the lines that belong to the hidden side of a part show through it. Three ways were rendered (a bigger pull, a depth-aware line shader, outlines found in a picture); Ian chose the third, "a true fix", and noted that the same picture could give picking at the pixel ("close to pixel-level selection").

**The idea.** Draw the model once more into a hidden picture in which every pixel holds **the number of the face it shows** (the face number is the colour) and the **depth**. An outline is wherever two neighbouring pixels hold different faces, or the depth jumps (a part in front of another, a torus in front of itself). Only what is visible has a pixel, so a hidden line cannot show, at any zoom. The edge is also *measured*, not guessed: a sharp edge is drawn dark, a tangent (smooth) edge, such as where a fillet meets its plane, lighter, from the B-rep (`outlines.face_pairs`: which two faces share an edge and the angle between their normals along it, 30 degrees).

**Phase 0 (spike), what was found and decided.**
- *A shader pass is not possible from Python in this VTK (9.7).* `vtkOpenGLQuadHelper` cannot be constructed from Python and a `vtkRenderPass` cannot be subclassed, so the picture is made and read back on the CPU: one extra off-screen render (about 25-35 ms for a 680 x 650 window at twice the size), the detector in numpy in a worker thread (about 50-260 ms on a 2-core Linux machine with software rendering; a real GPU only makes the render part faster), and the result shown as one image over the 3D view (a second renderer on layer 1).
- *It works while the view is still.* While the camera moves (a drag, the wheel, a turn) the old line actors are shown again, so nothing is waited for; a moment after it stops (`QUIET_MS` 140 ms) the picture is taken and the outlines come back. The overlay is hidden the very frame the view changes (an observer on the render window's StartEvent compares the camera and the window size), never a stale line over a moved model.
- *The picture is drawn larger than the window* (`hi_scale`: up to 2x, at most 9 megapixels); at 1x the lines are jagged and thick, 2x gives smooth lines. Coverage is summed per window pixel from the links between neighbouring picture pixels (a link weighs `width / scale`, a tangent link 0.45) and softened a little (sigma 0.6 px); the stroke is `0.70 x` File > Settings > Outline thickness, a figure found by matching the ink of the approved prototype.
- *Depth steps are measured in pixels' worth of depth,* not in depth: window depth is affine in 1/z and a plane is linear in it, so the step that counts as "one part in front of another" is `1.5 px x kappa x (zc - zb)` (perspective) or `1.5 px x 2 scale / H / (far - near)` (parallel). A face in front of itself (a coil, a torus) is found by the second difference of the depth at window resolution on its near side.
- *Cracks.* Faces are meshed one by one, so a pixel centre can fall into the crack between two neighbours and show a face behind it, one pixel wide. These islands are given back to the face around them (`_despeckle`). With that, a pocket under a 1.5 mm roof leaks 0 pixels at zoom 6 to 40 times, at 1x and 2x (`test_outlines.py` repeats it at three distances).
- *The model is drawn by the layer itself* from the same triangles the window draws, so what is outlined is what is seen. If anything fails (no pictures from the graphics driver, no VTK), the layer switches itself off, once, and the old lines stay; `OPARA_OUTLINES=0` switches it off by hand.
- *The speed on Ian's laptop is not known yet.* The only machine tried is a Linux one with software rendering. The Playground build shows the last picture / detect / show times at the bottom right of the part window and appends them to `outlines.log` in its user folder (Phase 1). The detector alone was timed on his laptop's CPU through the link: 53 ms (681 x 646 window), 110 ms (1280 x 720), 257 ms (1920 x 1080, picture 3840 x 2160); about half of that at 1.5x.

**Phase 3 (picking from the picture), how it works.** `pixelpick.PickView` is built from the layer's last picture (`OutlineLayer.pick_view()`, which answers only while the picture belongs to the camera and window size now on screen; otherwise `None` and the old ray / screen-distance picks run). It needs no Qt and no VTK: the camera matrix, the face-number image `F` (row 0 at the bottom), the depth image and the picture scale are enough.
- *A face* is the number under the pixel; `face_near` / `faces_within` / `face_nearest` look in a small disc (`FACE_REACH_PX` 3) and then, for the navigation picks, in a coarse global search that is refined at the end.
- *The point on the face* comes from the depth (`point_at`: unproject the pixel at its stored depth). The picture is drawn with the window's polygon offset (1.5 / 1.5), so the depth lies a few pixels' worth behind the surface; that is why `nearer(A, B)` demands a margin (`margin_px` 2.5) before one point counts as in front of another, and why a plane through a face does not win over it.
- *Is this corner or edge visible?* `visible(P)`: project P, look at the picture pixels within 1 window pixel (`SEE_RADIUS_PX`), and P is seen if one of them is at least as near as P minus a tolerance of 2.5 pixels' worth of depth (`SEE_TOL_PX`, in the same units the detector uses, `outlines._thresholds`); background counts as depth 1. A hidden corner or edge therefore cannot be picked at any zoom, which the ray picks could not promise.
- *The nearest corner / edge to the pointer* (`nearest_point`, `nearest_edge` over an `EdgeSet`, all the polylines in one array with an owner per segment): corners within the reach are tested for visibility; an edge is sampled along the part of each segment inside the reach (96 samples at most, perspective-correct), and the edge whose nearest *visible* sample is nearest wins. The navigation picks use the same with an infinite reach.
- *In the assembly* every part has a range of face numbers (`face_owner` finds the part and the face in it); `pick_item_picture` takes the components with a face within reach and tests corner, then edge, then face; the edges of each part are an `EdgeSet` (cached on the entry) moved by the part's matrix.
- *Planes and reference geometry are not in the picture,* so the part window also asks a VTK picker restricted to those actors (`viewpick.pick_among`): the exact pixel first, the wider ray only if that finds nothing, and a plane wins only if it is `nearer` than the point on the part.
- *When the picture is not used:* while the view moves or is being redrawn (the picture is rebuilt about 0.3-0.5 s after any redraw), when Show edges is off (the layer has no items), while a feature is previewed, and in the assembly when any visible part is see-through. The old code stays for those cases.
- *Constants* are at the top of `pixelpick.py`: `FACE_REACH_PX`, `SEE_TOL_PX`, `SEE_RADIUS_PX`, `MAX_SAMPLES`, `CAND_CAP`.

**Phases.** 1: the Part window (the layer, and **File > Settings > 3D View > Shading and lighting**: off = the flat light look, on = smooth normals, three lights that follow the camera, a little shine and soft darkening where surfaces come close (SSAO); the lines stay as drawn, just less visible on a dark face). 2 (done): the Assembly window: every solid part has its own range of face numbers (`shift_pairs`, `merge_pairs`), a moved part drops the picture (`set_matrices`), a see-through part keeps its drawn lines, and the part is drawn as a surface with a colour per cell and, apart from it, its line actor (what shows while the view moves). The baked / classic switch and the hidden copy that clicks landed on are gone; the pull toward the viewer stays for those moving lines and for the highlights until phase 4. 3 (done): picking from the stored face-number and depth picture, see the next section.  4 (done): the settings that no longer do anything are retired: `outline_mode` (phase 2) and `pull_px` ("Outline pull toward viewer", with its preview in the dialog); the pull itself stays as the internal constant `settings.PULL_PX` (2.0), because the old line actors that show while the view moves, and the highlights, still need to win the depth test against their own surface. A settings file that still holds `pull_px` is read without it. Kept on purpose: `line_px` (the outline thickness, now `0.70 x` in the picture), `edge_gap` / `surf_gap` (how finely curves and surfaces are drawn, nothing to do with outlines), and the three pick distances `pick3d_px`, `pick_point_px`, `pick_edge_px`, which are now the reach in pixels of the picture picks. The old ray / distance picks and the moving-line code stay, as the fallbacks named above. 5 (done `5cf4fd4`): the lines shown while the view moves look like the lines of the picture (`motionlines.py`): a colour for each line, sharp edges dark (`LINE_RGB`), tangent edges lighter (`LINE_SOFT_RGB`), a seam (a round face meeting itself) counted as tangent because the picture draws no line there, and `0.70 x` the outline thickness like the picture; the part window and the assembly window use the same `motionlines.build`. **Not done on purpose (Ian, 12:19): hiding the lines that lie behind a wall while the view moves.** It was prototyped (cut the moving lines down to the edges visible in the last picture) and dropped for now: in the renders the lines where one part runs into another (flush faces, the same depth as the surface) stay, a smaller pull makes the real lines thinner and broken without removing them, and what a turn newly shows needs the next picture. So a hidden line can still show through while the view moves, and goes when it stops.

## The picture follows the camera (VW-13)

Reported by Ian, Wed 2026-12-16 06:22: in the Part window, a new sketch on an existing part showed a full-size part (the one he sketched on) and a smaller "ghost" of it that was not being sketched on; not in the Assembly.

**Cause.** The outline layer (VW-10) lays the last picture over the view while the view is still. The picture is taken from a copy of the camera (`IdPicture.capture`), and the copy took over pyvista's remembered flag `Camera.parallel_projection`. A sketch turns the view flat with a direct VTK call (`sketch_edit.normal_to`: `cam.ParallelProjectionOn()`), which never updates that remembered flag, so the copy stayed in perspective: the hidden picture showed the part at about 77 % of its size (354 x 88 px instead of 464 x 116 for the 60 x 15 mm test part). The layer's freshness check (`_signature`) reads the real camera, judged the picture fresh and showed it about 140 ms (`QUIET_MS`) after the view stopped; it left while the view moved and came back when it stopped. The Assembly never turns its view flat, and the first sketch of a part has no solid yet (no picture), so neither showed it.

**Fix.** `capture` reads the camera's real state, `camera.GetParallelProjection()` (what every other reader in the program does), and takes the parallel scale from it.

**Picture:** [`vw13-ghost-before-after.png`](vw13-ghost-before-after.png), the Part after a second sketch on the Front plane, 1.5 s after the view stopped. Left: the thin rectangle inside the part is the ghost; right: with the fix. Drawn with software OpenGL on a Linux machine. Word record: [`VW-13-work-record.docx`](VW-13-work-record.docx).

**Tests.** `test_outline_sketch_view.py`: a camera made flat by a direct VTK call; the hidden picture and the layer's picture show the part at the size of the view (464 x 116 px, was 354 x 88, within 3 px); a real perspective camera still gives its own picture (354 px). It fails before the fix and passes after it.

**Not seen on Ian's screen.** Only software OpenGL and a plain box were tried; the same code path runs on his laptop. No other place in the program turns a view flat with a direct VTK call (searched).

## Large Assembly Mode (VW-14)

Asked for by Ian, Sun 2026-12-27 22:06: SolidWorks answers the slowdown of a big assembly with a Large Assembly Mode on the ribbon, which lowers the resolution and keeps the assembly fast. Built after "go" at 22:16 (icon: arrangement C of five cubes, 22:15; `planning/design/icons/large-assembly/`).

**What it is.** A state of one Assembly window (not saved in the file). A button after Reference Geometry on the Assembly Features ribbon turns it on and off; while it is on the button is lit and the status bar shows an amber **Large Assembly Mode** label. It turns on by itself when the assembly has more drawn components than **File > Settings > Assembly > Large Assembly Mode** says (hidden and suppressed components are not counted), until the button is pressed: after that the choice is the person's.

**What it does** (six switches in File > Settings, all ticked; any can be left off):

| Switch | While the mode is on |
|---|---|
| No shading and lighting | Parts are drawn with the flat look, whatever File > Settings > 3D View > Shading and lighting says (that setting is left alone). |
| No soft shadow on the floor | The floor shadow is not drawn or updated. |
| No edge lines in shaded view | No edge lines and no outline picture. Picks use rays. |
| Coarser surfaces while the view moves | Every part has a second, coarser surface (surface accuracy times 8, at most 1 mm). It is shown while the camera moves and the fine one comes back 150 ms after the camera stops. A part whose coarse surface is not at least 1.15 times smaller has no second surface (a plate stays as it is). The coarse ones are made one part at a time between events, so the window never waits for them. A pick that needs face numbers puts the fine surfaces back first. |
| Do not outline what is under the cursor | No outline under the cursor. |
| Hide planes, the origin and reference geometry | These are not drawn (they can still be picked from the tree). |

**Picture.** [`vw14-ribbon-and-status.png`](vw14-ribbon-and-status.png) (the button off and on, the status bar), [`vw14-view-off-on.png`](vw14-view-off-on.png) (a plate and three pins: mode off, on at rest, on while the view moves) and [`vw14-settings-group.png`](vw14-settings-group.png) (the Settings group). All three are the real window and the real dialog, drawn with software OpenGL on a Linux machine.

**Wording changed from the one shown.** The last switch was shown as "Hide reference planes, axes and sketches". An assembly has no sketches, so it says **Hide planes, the origin and reference geometry**.

**Run on the laptop.** `lam-3f0e8f1`, Sun 2026-12-27 23:39: 532 of 536 pass; the 4 that fail are the known ones (`test_palette.py`, `test_pdf_editor_aicheck.py`, `test_sheets_media.py`, `test_trainer_distance.py`).

**Not measured.** The threshold of 150 components is a placeholder: it has not been timed on the laptop. How much faster the mode makes a large assembly on Ian's graphics card is not known; only the software OpenGL of a Linux machine was used, and only with four components.

**Tests.** `test_large_assembly_mode.py` (86 checks): the eight settings and their limits; the button, label and the three ways the mode is turned on and off; each of the six switches on its own; the coarse surfaces (colour, selection colour, moves, see-through, picks, a camera that moves and then stands still); the icon; the Settings group. The camera swap was also seen in a real window under a virtual display (a move gave the coarse surfaces, standing still gave the fine ones).

## Where the build is

`outlines.py` (the face-number picture, the detector and the layer a window owns; Phase 1: part window), `pixelpick.py` (picks from that picture: faces, points, visible corners and edges), `viewpick.py` (the old ray picks, kept as the fallback, and `pick_among` for planes), `planetag.py` and `planetag_glyphs.py` (the three origin planes with the F / T / R cut-out letters), `view3d.py` (settings colours, the hover outline, the shadow, the selector bar and the pick rules), `pm_app.py`, `assembly.py`, `asm_refs.py`, `settings.py`, `settings_dialog.py`, `icon_shapes.py` (five icons); the simulation windows in `dev_addons/solid_fea/` (`solid_view.py` picking, hover and marks; `solid_base.py` the bar, selection and marks; `solid_geom.py` edges and the edge chain; `solid_model.py` resolving edge and point conditions; `solid_tab.py` Structural), `dev_addons/thermal3d/` (`thermal3d_model.py`, `thermal3d_fem.py`, `thermal3d_tab.py`) and `dev_addons/cfd3d/` (`cfd3d_tab.py`, `cfd3d_view.py`).

Tests: `test_outlines.py` (the colour code, the B-rep pairs, the detector on drawn pictures, hidden lines at three distances, a torus, the layer: show / hide / resize / failure / switch-off), `test_view3d.py` (look, settings, shadow, hover, selector, picks in the part and assembly windows), `test_view3d_sim.py` (edges and chains on tet, linear and hexdominant meshes, the bar in the three windows, picks, clicks, edge and point supports, loads and heat with solves: equilibrium, a cantilever held on four edges, heat balance, the missing-node messages, CFD faces and body, assembly Body), `test_pixelpick.py` (the picks against ray picks on drawn pictures, hidden edges never), `test_pick_picture.py` (the part window's picks with a fresh picture, planes, fallbacks), and the changed `test_solid_hooks.py`, `test_asm_outlines.py` (section 5b: assembly picks), `test_lab_highlight.py`, `test_mate_panel_ui.py`.
