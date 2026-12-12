PARAMETRIC MODELLER PROTOTYPE (SolidWorks-style workflow)
Run: double-click run_modeller.bat  (installs build123d, pyvista, pyvistaqt, PyQt6 the first time).

Workflow
  1. Click a plane in the tree (or in the view), or a flat face of the part, then press "Sketch". The view turns to face the plane.
  2. Draw in the 3D view with the Sketch ribbon: Line (chains; Esc or double-click ends), Rectangle, Circle, Select (Delete removes).
     The whole part stays visible behind the sketch. Alt+left drag orbits, middle drag pans, wheel zooms; "Normal To" turns back to the
     plane. Clicks snap to the origin and to existing end points / corners / centres. Closed loops of lines make a profile.
     Exact numbers are still editable (as expressions) in the Properties panel. "Exit Sketch" (or Esc with Select) leaves the sketch;
     double-click a sketch in the tree to edit it again.
  3. Press "Extruded Boss" or "Extruded Cut"; set depth / through all / reverse / mid plane in Properties.
  4. "Fillet" / "Chamfer": press, then click edges in the view (click again to remove); set the size.
  5. Globals (right panel): name = expression (e.g. HoleD = Width/4). Change one and the whole part rebuilds.
  6. Tree right-click: Roll back to here / Roll forward / Suppress / Delete. A failing feature turns red; later ones are "not built".
  Ctrl+Z / Ctrl+Y undo and redo, Ctrl+S saves a .gpd file (JSON).

Files
  pm_model.py   the document: feature tree, rebuild, expressions, stable face/edge references (no UI)
  pm_app.py     the window
  viewpick.py   picking helper copied from the sketcher project
  navpivot.py   the maths of turning about a feature and of zooming to the cursor (no UI); nav.py is the mouse hook that uses it
  navview.py    the same mouse for views that are plain pyvista (the Mesh, FEA, Thermal, Fluid and Visualize windows, the Truss and Part Generator previews, the slice dialog)
  sketch_edit.py   sketching in the 3D view: plane maths, tools, snapping, the drawing layer
  test_model.py, test_app.py, test_sketch.py   self-checks (python test_model.py)

Face and edge references are stored as position + direction and re-matched on every rebuild (not as "Face7"), so edits upstream
usually keep downstream sketches and fillets attached. They can still land on the wrong face after big changes.
Next: sketch constraints and Smart Dimension (the solver), snapping / Convert Entities to the part's edges, arcs, then revolve, patterns, assemblies.


SKETCH TOOLS AND CONSTRAINTS (new)
----------------------------------
The sketch now runs on the real constraint solver from the sketcher (sketcher_core.py): every sketch is a set of points, lines, circles,
arcs, relations and dimensions.  Document globals (Equations tab) can be used in dimensions, e.g. type  Length/2  in a dimension.

Ribbon > Sketch (drop-down groups: the button repeats the last choice, the arrow opens the list):
  Line / Centerline / Midpoint Line
  Rectangle: Corner, Center, 3 Point Corner, 3 Point Center, Parallelogram
  Circle / Perimeter Circle        Arc: Centerpoint (move round the centre to pick the direction), Tangent, 3 Point
  Slot: Straight, Centerpoint Straight, Centerpoint Arc, 3 Point Arc        Polygon (asks the number of sides)        Point
  Sketch Fillet (asks the radius, click the corner)    Trim Entities (click the piece to remove)
  Offset Entities / Mirror Entities / Sketch Pattern (Linear, Circular) / Move Entities / Convert Entities   (select first, then press)
  Add Relation and Dimension (two plain buttons, no drop-downs): each opens a side panel on the left, like the Mate panel of an assembly.
    The panel lists the types as buttons with icons (Add Relation: Horizontal, Vertical, Parallel, Perpendicular, Collinear, Coincident,
    Concentric, Tangent, Equal, Fix, Midpoint, Pierce.  Dimension: Horizontal, Vertical, Length / distance, Radius, Diameter, Angle), one
    labelled box per item the type needs (Equal takes as many as you like) and a prompt line saying what to click next.  Click the items in the
    sketch (items already selected when you press the button go into the boxes), click a box to pick that one again, press its cross to drop it.
    OK adds the relation or dimension and keeps the panel open for the next one; OK with nothing picked (or Cancel, or Esc) closes it.
    A dimension's value is typed in the panel: a number, a symbol name or an equation such as Length/2; tick Driven to measure instead.
  Double-click a dimension label to edit it.
Drawing snaps to existing points (shapes join) and onto lines/circles (a coincident relation is added).  Lines that are nearly horizontal or
vertical get that relation.  Drag a point in Select mode and the solver moves the rest.  Colours: blue = has freedom, green = fully
defined, red = conflicting relations, orange = selected, grey = construction.  Properties shows the degrees of freedom, a dimension
table (edit values/equations) and the list of relations (delete one).

Not done / not tested in the real window: Spline, Ellipse, Text (left out on purpose); Offset has no live preview; Convert Entities
copies the part's edges that lie in the sketch plane (sketch on a face of the part).  The headless tests drive the tools through
simulated clicks; the on-screen drawing (VTK second layer, dimension labels) has not been seen by the author.


SELECTING EDGES AND FACES, EXTRUDE / CUT OPTIONS (new)
-------------------------------------------------------
Selecting in the 3D view (no feature open): click close to an edge to pick the edge, in the middle of a face to pick the face.  Shift-click
adds edges, clicking a picked edge again removes it.  Then press Fillet or Chamfer: the picked edges are used at once.
While sketching the same clicks work (a click on empty sketch space with the Select tool picks part geometry): pick edges or a face, then
Convert Entities copies them into the sketch (projected on the sketch plane, fixed where they are, joined to existing points).  With
nothing picked it converts the part edges that lie in the sketch plane.  Drawing also snaps to corners of the part (position only).
Boss-Extrude / Cut-Extrude panel: contours (tick regions of a sketch), end condition (Blind, Mid Plane, Through All, Up To Face),
Reverse, Direction 2, Draft (angle, outward), Thin feature (wall inside / outside / both), Merge result (boss), Flip side to cut.
A cut chooses once the direction that removes material and says so if it does not touch the part.
Not done: Up To Next, hover highlight of edges, thin features with open profiles, linking converted geometry to the part.


NAVIGATION, VIEW CUBE, RIGHT-CLICK (new)
----------------------------------------
Middle button drag = rotate, Ctrl + middle drag = pan, Shift + middle drag = zoom.  Wheel: rolling toward you zooms in (toward the cursor);
the toolbar item "Zoom: wheel toward you = in" reverses it (remembered).  The left button only selects / sketches, it never turns the view.
The other 3D windows (Mesh, FEA, Thermal, Fluid, Visualize, Truss, Part Generator, the slice dialog) turn the same way: about the point, edge or face nearest the cursor
(a left drag there no longer turns the view).
View cube (top right): click a face / edge / corner to snap to that view, the arrows turn the view by 90 degrees, the house = isometric.
Axes: Z up; Front looks along +Y, Top looks down.  Right click: sketch = Make construction / Normal geometry, Delete, Edit dimension, Normal To,
Exit Sketch (the entity under the cursor is selected first); part = Fillet / Chamfer / Sketch on this face.  Sketch > Construction does
the same for the selection.  The origin is drawn as a magenta dot and can be picked for relations and dimensions (e.g. Horizontal
dimension from the origin to a corner).  Box selection was left out on purpose.
Zoom to Fit (F, also View > Zoom to Fit) fits the whole part and the sketches that are shown - and, in an open sketch, the sketch - from the
direction the view looks now; only an empty part fits the origin planes.  The Front / Top / Right planes and the origin axes grow with the
part and the sketches (the origin always inside them), also while a sketch is being drawn.
Each of the three planes is a translucent square with a thin outline in its own colour and carries a letter cut out of its top right corner, with the
letter's edge outlined too: F for Front, T for Top, R for Right (planetag.py).  The letter lies in the plane, so it turns and scales with it (it reads
correctly from the side the plane faces and mirrored from behind), it is always on while the planes are shown, and the reference planes have none.
A plane is drawn a hair nearer to you than a face that lies on it (a sketch on Front, extruded), so it does not flicker into stripes when you zoom in;
the price is that such a face always carries the plane's faint tint.
The outlines of a part (and of every part in an assembly) are not lines in space: while the view is still, the model is drawn once more into a hidden
picture in which each pixel holds the number of the face it shows, and an outline is where two neighbouring pixels belong to different faces or the
depth jumps (outlines.py).  Only what is visible has a pixel, so a line of the far side never shows through a wall, however far you zoom out; a smooth
(tangent) edge, such as a fillet meeting its plane, is drawn lighter than a sharp one.  While the view moves, lines drawn in space are shown (made to look like the
picture's lines: sharp edges dark, smooth ones lighter, as thin; a line behind a wall can still show through them while the view moves) and the
picture is made again a moment after it stops.  File > Settings > 3D View > Shading and lighting (off by default) gives smooth curved surfaces, three
lights that follow the view, a little shine and soft darkening where parts come close.  If the picture cannot be made the old lines simply stay
(OPARA_OUTLINES=0 does that on purpose).
Picking uses the same picture while it is current (pixelpick.py): the face under the pointer is the face number at that pixel, a click up to 3 pixels
outside a part's outline still takes the face, and the corner or edge you are pointing at is the nearest one that is actually visible, so a hidden
edge or corner behind a wall can no longer be hovered, picked or measured.  Right after a redraw, while the view moves, with Show edges off, while a
feature is previewed and in an assembly with a see-through part, the older ray and distance picks answer instead.
Icons are drawn in the program (icons.py), light theme in pm_app.py (THEME).


SHOW / HIDE, FILLET PREVIEW (new)
---------------------------------
"Show" (right, under the ribbon): Planes, Origin, Sketches, Sketch dimensions, Part edges.  Each sketch, plane and the origin also has a
checkbox in the tree.  A sketch is hidden automatically once a feature (Extrude, Cut) uses it; tick it to show it again.  A selected or
open sketch is always shown.  While Fillet / Chamfer is open the view shows the rounded result; the edges to pick are drawn thin on top.
Live preview: while the panel of the last feature is open (Boss / Cut / Revolve / Sweep / Loft / Fillet / Chamfer / Pattern / Mirror) the view shows
what it does, faded, and a number typed in the panel (a depth, an angle, a size, a count) is applied about a fifth of a second after the last key, so the
preview follows the typing; half-typed text waits.  The whole edit is one Undo step, and typing the old value back leaves nothing to undo.
Speed: anti-aliasing is FXAA now (was supersampling), edges and sketches are drawn as one object each instead of one per line.

REVOLVE, PATTERN, MIRROR
  Revolved Boss/Base and Revolved Cut: pick the sketch, an axis (a centerline of the sketch is used automatically,
  otherwise the sketch's vertical axis; any line of the sketch can be chosen) and an angle (360 = full turn).
  The profile must not cross the axis.
  Linear Pattern / Circular Pattern (drop-down on the same button): tick the features to repeat (extrudes, cuts, revolves)
  or repeat the whole body. Linear: direction X/Y/Z or a selected edge, copies, spacing, optional second direction.
  Circular: axis X/Y/Z or a selected edge, copies, angle (360 = evenly around). Copies that miss the part are simply merged/cut where they touch.
  Mirror: tick features (or the whole body); mirror about the Front/Top/Right plane or a flat face you selected.
  Not built: Shell, Draft, Hole Wizard, Sweep, Loft, reference geometry.

SKETCH VISIBILITY
  View > Show > Sketches off hides every sketch. With it on, each sketch's checkbox in the feature tree decides whether it is drawn
  (selecting a sketch does not show it). The sketch you are editing is always drawn.

CONFIGURATIONS: FEATURE VALUES AND NAMED DIMENSIONS
  Add Column lists, besides globals and Suppress, the numbers of each feature (Depth, Depth2, Draft, Wall, Angle, Radius / Distance,
  Copies, Spacing, Offset ...). A feature with nothing to size (for example a Through All cut) has only its Suppress column.
  Sketch dimensions can be renamed: double-click the name in the sketch's dimension table. A name is unique in the part (not a global,
  a function name, or another named dimension). A named dimension is listed by its name in Add Column, and can be used in formulas of
  features and of later sketches (e.g. Depth = FlangeWidth/4). A dimension driven by a symbol shows the symbol's number in the table.

UNITS  (File > Units)
  One unit system for the whole program: sketch dimensions, feature boxes, globals, assemblies (positions, mates, pattern spacing),
  Measure and Mass Properties and the slice plane offset.
  Systems: Metric (mm, kg, N, s, MPa) [default], (cm, ... N/cm2), (m, ... Pa), (m, kN, kPa), (mm, kN, kN/mm2),
           US (in, lbf, psi), (in, kip, ksi), (ft, lbf, psf), (ft, kip, ksf).
  Speed is a separate choice (m/s, km/h, mph, ft/s, mm/s, in/s), so a wind speed can be in mph with metric lengths.
  Your files are not changed: geometry is always stored in millimetres, so switching units only changes what is shown and how
  typed numbers are read.
  Typing: a plain number in a length box is in the current unit. You can also type a unit:  3 in,  25 mm,  2 ft + 10 cm.
  Formulas: a number added or subtracted (W/2 + 3), alone (40) or inside min/max/abs/round is a length; a number that multiplies or
  divides (2*W, W/3) is just a factor. In the Globals table every global has a Type: length (default), number or angle - number and
  angle are never converted (use them for counts, ratios and degrees).
  The choice is remembered between sessions (units.json in the data folder).

EVALUATE TAB
  Mass Properties: pick a material (or type a density), units follow File > Units (mm and cm show grams, m kilograms, in and ft pounds). Shows mass, volume, surface area,
  center of mass, principal axes and moments, and the moment of inertia at the center of mass and at the origin
  (positive tensor notation). The material is saved in the .gpd file. Copy to Clipboard copies the text.
  Section Properties: cuts the part with a plane and measures the flat cut (the area moment of inertia, not the mass one). Choose the Front, Top or Right plane, a reference plane
  of the part, or click a flat face in the view (the window follows the face you click; the part is drawn see-through so the cut shows inside it). The offset moves the cut along the
  plane's normal; for a clicked face it is the distance into the part (0 measures the face itself, e.g. the end of a beam). The report gives area, centroid, Ix, Iy, Ixy and J about the
  centroid and about the origin axes, the principal moments I1, I2 and the angle of the I1 axis, radii of gyration, and the distances to the extreme fibres with the section moduli.
  Ix = integral of y^2 dA is about the section's X axis, Iy = integral of x^2 dA about its Y axis, Ixy = integral of x*y dA; the section's X and Y are the model axes named in the report (Front:
  X and Z, Top: X and Y, Right: Y and Z - the same as a sketch on that plane). The numbers are exact (curved edges and holes included). A cut that meets several separate pieces is measured as one
  section; a cut lying exactly in a face of the part carries a warning (the result may be only a part of the section). Units follow File > Units; Copy to Clipboard copies the text.
  Measure: press it, then click points (vertices), edges or faces. One item gives its coordinates / length (and radius of circles) / area.
  Two items give distances: tick Minimum, Maximum and Center to center as you like, XYZ adds the dX dY dZ split. Lengths are shown in the program's unit (File > Units).
  The measured line is drawn in orange. Maximum distance is found from points sampled along the shapes.

ASSEMBLIES AND TABS  (start with:  python gpd_app.py   or   python pm_app.py)
  The window has File / Edit / View menus and one tab per document (tabs at the bottom). File > New Part, New Assembly, Open (.gpd parts, .step / .stp files as a new part,
  .gpa assemblies), Save, Save As, Close Tab. A star after the tab name means unsaved changes.
  A part tab shows Part Features / Sketch / Evaluate. An assembly tab shows Assembly Features / Evaluate. Add-ons (File > Add-ons) can add buttons and tabs.
  The assembly file (.gpa) is readable JSON: links to the part files (relative paths), each component's position and rotation, its fixed flag,
  and the mates and patterns. It does not copy the geometry, so editing a part updates every assembly that uses it
  (Edit Component opens the part in a tab; switching back to the assembly refreshes it).
  Insert Components: choose .gpd files. The first is fixed (f); the others float (-). Right-click a component: Fix/Float, Edit, Hide, Delete.
  Move / Rotate Component: drag with the left button. A component with mates slides only where the mates allow it.
  Mate: click two items (face, edge, point - or a component's Front/Top/Right plane or Origin in the tree), pick the type, press OK.
  Each mate type has a labelled box for every item it needs (Symmetric: two items, then the Mirror plane); the line on top says what to pick next, a click on a box
  picks that one again, and its cross drops it. OK adds the mate and keeps the panel open for the next one; OK with nothing picked closes it.
    Types: Coincident, Parallel, Perpendicular, Tangent (flat face / cylinder / sphere / straight edge against a curved face),
    Concentric, Lock, Distance, Angle, Symmetric (pick two items, then the mirror plane). "Flip" switches aligned / opposite or the side.
    The tree shows (-) for components that can still move, mates in red when they cannot all be satisfied.
  Linear / Circular Component Pattern and Mirror Components: click the components to repeat (in the view or the tree; a second click takes one
  out again; the chosen ones are drawn in the selection colour), set the options, press OK. Copies are derived (shown "(pattern)" / "(mirror)",
  not mated themselves). Mirror makes a flipped copy of the same part (exact for symmetric parts).
  A copy can be used in a mate like any component: the mate sees the copy where the pattern put it, and since a copy follows its original, a mate
  between a copy and a fixed part moves the original (and with it the whole pattern); a floating part mated to a copy follows it. The copies
  can also be chosen for another pattern or mirror (a mirror of a row; not for a pattern built on them).  A Lock cannot use a mirrored copy
  (its shape is the opposite hand).  Suppress or Delete on the original takes its copies, their mates and the patterns built on them along.
  In the tree a pattern row is selected by a click like a mate; double-click or right-click > Edit opens it, right-click > Suppress / Delete
  and the Delete key (tree in focus) act on the whole pattern.  A single copy cannot be deleted; delete or suppress its pattern.
  Assembly Mass Properties: uses each part's own density.

LEFT PANEL TABS, CONFIGURATIONS, DISPLAY
  Four icon tabs: Part tree (Assembly tree in an assembly) / Properties / Configurations / Display. Equations is now an item in the tree:
  double-click "Equations" to open the table of global variables.
  Configurations: a configuration is a named row of values in the configuration table. Add Column puts items in the table; Add Configuration
  makes a row; double-click a configuration in the tree (or right-click > Activate) to switch to it. Editing a cell edits that configuration.
    Part columns: a global's equation, one sketch dimension (D1@Sketch1, a number or an equation), or $SUPPRESS@feature (tick = suppressed).
    Assembly columns: Configuration@component (which configuration of that part the component uses), $SUPPRESS@component,
    $SUPPRESS@mate, Value@mate (distance / angle mates), and pattern numbers (copies, spacing, angle).
  Configurations are saved inside the .gpd / .gpa file together with the active one. The tables are internal (no Excel link yet).
  Display: color (click the swatch, right-click resets the row), Metallic and Roughness (numbers from 0 to 1, typed; grey = not set here, the
  material's value), transparency slider and Shown checkbox for each component; a part has its own color / metallic / roughness / transparency
  (used when it is drawn alone, and in assemblies unless the component sets its own).  Metallic (0 paint or plastic, 1 bare metal) and Roughness
  (0 mirror, 1 matt) are how Visualize draws it; the 3D view shows the color.  Visualize takes color, metallic and roughness through its link
  (the component's over the part's, the part's over the material's); what is set in Visualize wins, and Update from original keeps it.

=== Starting, saving, reference geometry, the small tree ===
* The program opens with no document: File > New Part / New Assembly / Open.  Closing a tab or the program asks Save / Don't Save / Cancel
  for every document with unsaved changes (a star after the tab name marks them).
* Reference geometry (Part Features > Reference Geometry; in assemblies on the Assembly Features tab): a Plane or an Axis.
  - Pick the references (faces, edges, points, planes, axes) in the view or in the small tree; click a pick again to remove it.
  - Plane types: Offset distance, At angle, Parallel at point, Perpendicular, Mid plane, Through 3 points, Coincident.
    Axis types: One line/edge/axis, Two planes, Two points, Cylindrical face, Point and face/plane.
    The type follows what you pick until you choose one yourself.  Not included: planes tangent to a curved surface, planes from curves.
  - In a part a reference plane can be sketched on (select it, press Sketch) and mirrored about.  Double-click a plane/axis in the tree
    (or right-click > Edit references) to change its references.  The tree checkbox shows/hides it; the Show menu has "Reference geometry".
  - Sketching is for parts only.  An assembly has no sketches; its reference planes/axes are built from components and the assembly
    planes, they move with the components, and they can be mated to, mirrored about or patterned around.
* An assembly has its own Origin and Front / Top / Right planes (tree + Show menu + a checkbox for each) which can be mated to.
  They carry the same cut-out F / T / R letters and outline as in the part window, so a plane can be told apart in the view when a mate asks for one.
  A component's own reference planes/axes appear under it in the tree and can be picked for mates.
* The small tree (top left of the 3D view, "Tree" button): a see-through copy of the big tree.  While a command asks for picks (mate,
  reference plane/axis, mirror, pattern) a click on an item adds it; otherwise a click selects it in the big tree.
* Mates: tick/untick = suppress, double-click or right-click > Edit Mate, right-click > Delete Mate (Ctrl+Z undoes).

=== Assemblies inside assemblies ===
* Insert Components accepts .gpa files too.  A sub-assembly is RIGID: it moves as one body (fix / float / mate its faces, edges, points and planes
  like a part).  Its internal mates are solved from its own file and cannot be changed from the parent; the tree lists the parts inside it.
* Edit Component opens the .gpa in its tab (the parent follows its live state).  Sub-assemblies can be patterned / mirrored like parts.
* The parent's Configurations table can switch which configuration of the sub-assembly is used (Configuration@<name> column).
* An assembly cannot contain itself, directly or through others (refused with a message).  Mass properties of the parent include
  everything inside, each part with its own density.  A sub-assembly is drawn in one colour (the Display tab colour of the component).

=== Material of a part ===
* The tree entry "Material <name>" (double-click, or right-click > Edit Material...) opens the library: pick one or type your own values
  (density, E, Poisson's ratio, yield and ultimate strength).  "Save to library" keeps your own materials (gpd_materials.json next to the
  program); the built-in ones are typical textbook values - check them against your source.  The density feeds the mass properties too.

=== Add-ons (File > Add-ons) ===
The core of OpenPara is Sketch/Part and Assembly.  Everything else is an add-on that you install when you need it (it is downloaded from
the GitHub release of your version; once installed it works offline):
* Part Generator - gears and other parts from a few parameters (Part Features > Part Generator).  A part that uses it keeps its data
  without the add-on and says that it needs it; install the add-on and it rebuilds.
* Truss Generator - the members of a truss from the lines of a sketch (File > New Truss Generator, or File > Open Project Folder).
Uninstalling an add-on never touches your files.
