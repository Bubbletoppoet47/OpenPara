# Scan map (workshopping)

A tab that builds a 3D map from a **raw recording** of the Gimble rig (Record raw data: `rd_dataset/<date_time>/` with `meta.json` and `udp.bin`).
It places the LiDAR scans one after the other on what was seen before, so you get where the rig went and what it saw, looks at the map from every side or from above,
and saves it. Visible only in Full dev mode while it is being worked on. It reads the recording with the Annotator add-on's code (`bf_session.Recording`), so that add-on
must be installed; nothing is written next to the recording.

It is its own add-on and has no inputs or outputs in the Workbench.

## How to use it
1. **Open recording...** and choose the folder of a raw recording. The LiDAR packets are read in the background (a long recording takes a while).
2. **Build map.** Settings: scan length (how much of the recording is placed at once), map detail (one point per cube of this size), furthest and nearest point, from and to
   (seconds of the recording), and whether each scan is straightened for the motion during it.
3. Look: **3D** (drag to turn, right-drag to slide, wheel to come closer, double-click to see all) or **Top**; colour by height, by how bright the LiDAR saw a point, or one
   colour; **Up is** says which way is up (the first guess is from the shape of the map).
4. **Save**: the point cloud as `.ply` (binary, with intensity) or `.xyz` (text), the path of the rig as `.csv` (time, position, turn: the TUM trajectory form), and the top
   view as `.png`. Everything is saved stood the right way up (the "Up is" choice).

## How it places a scan
The first scan is the start of the map. For each next scan the rig is taken to keep the speed it had, so the first guess is "as far again as last time"; the scan is straightened
for that motion; each of its points is matched to the nearest map point (points far from any, or that are not alike, count less); the best turn and shift of the match is found;
this is repeated until it stops changing. How far a match may reach follows how wrong the guess has been so far. A scan that finds too few partners is marked "could not be
placed": it keeps the guessed place and its points are not added to the map.

## What has been checked, and what has not
* Checked on made-up data only: a room with a known path (the map comes out within about 3 mm of the truth, turns within 0.1 degree), and the Annotator's simulated recording of a rig walking
  0.6 m/s for 4 s (found 2.3 to 2.4 m).
* **Not checked on a real recording from the Gimble's L2.** Its real scan pattern, clocks and noise may need other settings; the first thing to try is the scan length (first choice 0.2 s: on the
  made-up recording 0.1 s left too little of the view in one scan and the path jumped about, 0.15 s and longer held steady).

## What it does not do yet
* **The IMU is not used.** Only the shape of what the LiDAR sees places the scans, so a very fast turn, or a place with nothing to hold on to (an empty field, a long smooth
  corridor) loses the rig. The IMU is the next thing to add.
* **No loop closing.** Coming back to a place already seen does not pull the map straight, so a long walk drifts a little.
* **Moving things** (a person walking by) are not told from still ones and leave a smear.
* **No colour from the camera, no surface mesh, no loading of a saved map.** Saving is for other programs (CloudCompare, MeshLab, Blender).
* Speed: the numbers are worked out in Python (numpy, scipy). A long recording takes minutes; Scan length and Map detail are the knobs.
* Which way is up is a guess from the shape of the map (rooms and streets are wider than they are high); a long corridor can fool it, and the "Up is" box then says it.

## Files
| file | what |
|---|---|
| `sl_core.py` | the matching: scans, the map (one point per cube), placing a scan on the map, the run, which way is up. numpy and scipy only, no Qt. |
| `sl_export.py` | `.ply`, `.xyz` and path files out (and `.ply` back in for checking). No Qt. |
| `sl_render.py` | the map as a picture (3D and top), colours from the palette. numpy only, no Qt. |
| `sl_read.py` | opens a recording with the Annotator add-on's reader, and says in words when it cannot. |
| `sl_view.py` | the widget that shows the picture and takes the mouse. |
| `sl_tab.py` | the tab. `make_tab(path)` is the factory in `addon.json`. |

Tests (repository root): `test_slam_core.py` (no Qt), `test_slam_render.py` (no Qt), `test_slam_tab.py` (the tab found from its folder, a made-up recording opened, built, looked at and saved).
