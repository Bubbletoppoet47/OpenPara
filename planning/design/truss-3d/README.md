# Design: a 3D truss (sketches on several planes, miters of three or more members)

Asked for by Ian, Sat 2026-12-12: 15:48 (look into 3D trusses and arcs), 16:55 (sketches on different planes already do the job in the Part; the gap is the Truss Generator taking several planes and connecting them; the worry is 3D miter cuts), 16:58 (a three-way miter is either two members mitred with a third butting flat, or a true three-way where all three are cut), 17:02 (Miter Connect: pick the member it applies to, **Add member** under it picks another, as many as needed, then it all calculates) and 17:07 ("Go ahead and start the coding, test locally, and push to dev"). The plan that came first is `02 OpenPara - 3D trusses and arcs, plan.txt` in the OpenPara notes folder on his laptop; this note is stage A to C of it. **Arcs and splines are the next round and are not in this build.**

## What a truss is now

A truss is made from **one or more sketches of the same part**. Each sketch has its own plane (Front, Top, Right, or a reference plane offset or tilted from one of them), and its lines are lifted into 3D with that plane: a line drawn on the Front sketch stands up, one on a plane 600 mm behind it stands 600 mm behind, one on the Top sketch lies flat. Every line is a member, as before.

- **Line ids.** The first sketch keeps its plain line ids (`3`, `6`); a line of another sketch is `s<sketch id>_<line id>`. Members are still `m1`, `m2`... in the order they were made.
- **Placement (`frame`).** `"sketch"` = every sketch on its own plane (new trusses, and any truss of several sketches). `"flat"` = every line laid in the XY plane whatever its sketch's plane, which is what a truss made before 3D did; a project with no `frame` is flat, so old trusses open and build exactly as they did. Project format is now **version 5** (an older program opens a v5 file but would ignore `frame` and the extra sketches).
- **A member's "up"** is the normal of its sketch's plane, so a member drawn in a sketch is built exactly as it was in a flat truss, in that plane. Offset and Turn work as before.
- A member can be met on its **top or bottom face** (the faces that look out of its sketch), as well as left, right, start and end. The Face list shows Top and Bottom only in a 3D truss.

## How a corner is cut

Every cut is a flat plane through the joint, so a 3D cut is the same idea as the 2D one with one more direction.

- **Butt.** The end runs out to the face it sits on and is cut flat on it. A cross member between two rails that lie in one plane, drawn on another, butts on the **top face of one rail and the bottom face of the other** and is shorter by the rail's width (600 mm between lines, 560 mm long for a 40 mm tube).
- **Miter of two.** Both members are cut on the plane that bisects the angle between them.
- **Miter of three or more (the true three-way).** The members that meet at one point form a group. **Each member is cut by one bisector plane for every other member of the group**, and keeps the part that lies on its own side of all of them. In effect every point of the corner goes to the member whose direction it lies most along, so the cut faces meet exactly: no overlap, no gap (tested for a cube corner of three, a flat Y of three, a pyramid apex of four and a flat cross of four).
- **Two mitred, the third flat.** Ian's other reading is just a Miter of two plus a Butt Connect of the third on them, so it needs nothing new; the end is set the way he describes (Butt on one of them, with Add member for the second).
- **Members in line** inside a group (the two arms of a cross) are cut square against each other.
- **Automatic.** A corner of two members of the same section **in the same plane** is still mitred by Automatic. Anything else is not guessed: the larger section runs through and the others butt on it. A corner of three or more is a miter only when you set it (Miter Connect on any one member, then Add member); the others join it without being set (an end set by hand stays as set). Group members must all end at the same point; a member whose end stops short is reported (below).
- **Miter Connect in the window.** Pick Miter Connect, then the member (on the sketch, in the Members list, or in the 3D view). **Add member** picks one more, again and again; each shows in a list with Remove. Pick on any member of the corner: the others follow.

## The section has to fit the corner

A mitred face is the cross-section of the tube cut by the bisector plane. Two cut faces coincide **only if the two sections are square to the corner**:

| Corner | Fit of the cut faces |
|---|---|
| Round tubes (equal), any angle | always 100 % |
| Equal square or rectangular tubes, sections turned square to the corner's plane | 100 % |
| The same, but each section turned as its sketch's plane has it (members in two different planes) | tested at 18-23 % |
| Three or four members, equal sections, orthogonal or a flat corner | 100 % |
| Unequal sections | 0 % (they do not touch; use a Butt Connect) |

So the build measures it: **Fit** = the share of the mitred face area that the other member's face matches. Under **99 %** the member shows a warning (`The mitred faces of A and B line up on 23 % ...`), and for members that lie in one plane the end offers **Square the sections to the corner**, which sets the Turn of every member of the corner so each sits square to it (the fit goes to 100 % and the warning goes). It is one corner at a time: turning a member for one end of it turns it for the other end too.

## The cut list

A miter gives its angle, and a compound cut gives its **bevel** as well (how far the cut leans out of the plane of the member's flats). A group gives one angle (and bevel) for each member it is cut against: `miter 45.0/45.0 bevel 45.0`. The bevel is measured from the nearer pair of the section's flats, so a tube turned a quarter turn, or turned to fit a corner, is a plain miter.

## Near misses

In a 3D truss, an end that stops **within 2 mm of another member without being joined to it** is reported (`The start of Member 2 stops 1.20 mm from Member 1 and is not joined to it. Move the point onto the other line, or set the joint by hand.`). Sketches on different planes are drawn by hand, so this is the likeliest mistake.

## What the window shows

- **Sketches in this truss** (top of the left column): the part's sketches with a tick for each; the first is fixed. Ticking one makes members of its lines (no profile yet); unticking asks first and takes them out, and any joint that met one of them is Automatic again. **Place by the sketch planes (3D)** is on for new trusses; off lays every line in the XY plane as before (not available with several sketches).
- **The picture** shows one sketch at a time (a chooser above it appears when there are several, and follows the selected member); the 3D view shows the whole truss. The Members list gets a **Sketch** column.
- **Picking a member for a joint** works on the picture, in the Members list and in the 3D view (click the member).
- The dotted sketch lines in the 3D view follow each member's own plane.

## What it does not do

- **Arcs, splines and curved members**: next round (the plan, stage B).
- **Points and lines typed as x, y, z** in the Part (stage D); today a sketch is on a plane.
- **Analysis of a 3D truss.** The 1D FEA is a plane frame (three unknowns a node); a space frame is stage E.
- **Squaring the sections** only for members of one plane; a corner of members in several planes (the cube corner with square tubes in different planes) shows its fit and a warning and is turned by hand with the Turn field.
- **Unequal sections in a group** do not fit; the warning says so.
- **Not seen on Ian's Windows screen.** Everything above was built and tested headless (offscreen Qt); the 3D click-to-pick is tested by calling the pick with a point on a member, not by a mouse.
