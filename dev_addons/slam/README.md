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
4. **Save**: the point cloud as `.ply` (binary, with intensity and the time each point was last seen, which the Mesh viewer's Scan to surface uses to know where the rig was) or `.xyz` (text), the path of the rig as `.csv` (time, position, turn: the TUM trajectory form), and the top
   view as `.png`. Everything is saved stood the right way up (the "Up is" choice).

## How it places a scan
The first scan is the start of the map. For each next scan the rig is taken to keep the speed it had, so the first guess is "as far again as last time"; the scan is straightened
for that motion; each of its points is matched to the nearest map point (points far from any, or that are not alike, count less); the best turn and shift of the match is found;
this is repeated until it stops changing. How far a match may reach follows how wrong the guess has been so far. A scan that finds too few partners is marked "could not be
placed": it keeps the guessed place and its points are not added to the map. The guess for the scan after a lost one slows down (half as far as the last move, again and again), so a rig
that cannot be found stays where it was last seen instead of flying off at the speed it had; and a match that says the rig moved faster than 4 m/s or turned faster than 180 degrees a second
(`Params.max_speed`, `max_turn`) is not believed: the scan counts as lost.

## What has been checked, and what has not
* Checked on made-up data only: a room with a known path (the map comes out within about 3 mm of the truth, turns within 0.1 degree), and the Annotator's simulated recording of a rig walking
  0.6 m/s for 4 s (found 2.3 to 2.4 m).
* IMU and loops: checked on a made-up room with a synthetic IMU (unknown mounting, noise) and a walk in circles; also on a path that was bent on purpose (the gap of 0.28 m / 7 degrees closes to 0.02 m / 0.1 degree), and on a tilting path.
* **One real recording was tried, and it did not work.** `20261206_235423` (139 s, 4.85 M points, an L2 on a rig carried along a sidewalk past a school sign, fences and planters: OUTDOORS, 1.7 m median range, a walking
  speed of about 1 m/s). The first 8 s were placed with plausible steps (0.05 to 0.25 m a scan); then the match was lost and, before the lost-scan fix, the path ran away (3,300 m for a space about 20 m across, 205 lost scans,
  no loops, the IMU's mounting not found). With the fix the path is 146 m and 376 of 697 scans are still lost; a finer match (0.15 m) or longer scans (0.3 to 0.4 s) lose far fewer in the first 20 s (3 to 4 of 50 to 100) but
  the whole run is still a smear 57 x 82 x 78 m across. The cause is not found; the likely one is that an open sidewalk, ground and a few fences hold the match in only some directions (the Scan map is made for a STILL
  room or object, not a walk outside). All 20 recordings on the Gimble's drive (`rd_dataset`) are outdoor walks, so there is **no real room or object recording to try yet**.
* **Not checked on an indoor recording from the Gimble's L2.** The real IMU's mounting, axes, noise and clock offset are unknown, and so is how much a real walk drifts. Its real scan pattern, clocks and noise may need other settings; the first thing to try is the scan length (first choice 0.2 s: on the
  made-up recording 0.1 s left too little of the view in one scan and the path jumped about, 0.15 s and longer held steady).

## The second look: IMU and loops
After all scans are placed, the map is looked at once more (checkbox choices in the tab: "Level the map with the IMU's gravity" and "Close loops when the rig comes back").
* **IMU, how the rig's own turns and the LiDAR's turns are compared.** Where the LiDAR turned between two scans, the gyro turned the same way in the IMU's own axes. How the IMU is mounted on the LiDAR is not known,
  so it is *worked out from the recording* (needs the rig to have turned at least 20 degrees about more than one axis; if not, the IMU is not used and the notes say so). A mounting that does not fit (turns too
  unlike, scale off) is left out. The IMU is used **after** the scans were placed, never to guess where the next scan goes.
* **Gravity.** The accelerometer, in stretches where the rig is not being pushed (its size is near 1 g), says which way is down. Every scan that has such a stretch votes; if they agree once turned into the map,
  the map is levelled with it and "Up is: Automatic" uses it instead of a guess from the shape. If they do not agree (wrong mounting, a rig that is always shaken) gravity is left out.
* **Loops.** About every second the scan is tried against what was seen at least 10 s and 5 m of path earlier, near the same place. A match counts only if enough points have partners, the gap is small, and a second
  look a moment later gives the same correction. The scans are then moved the least that makes all the step links, the loops and gravity fit together (a pose graph, solved with scipy's least squares); a loop
  that still does not fit after that is dropped. The map is built again from the moved scans. The tab says how many loops were found, how many used, and how far the loop gaps closed.

## What it does not do yet
* **The IMU does not help placing a scan.** A very fast turn, or a place with nothing to hold on to (an empty field, a long smooth corridor), still loses the rig.
* **Moving things** (a person walking by) are not told from still ones and leave a smear. A static scene is assumed.
* **No colour from the camera, no loading of a saved map.** Saving is for other programs (CloudCompare, MeshLab, Blender), or the Mesh viewer's "Build surface" (it reads the saved `.ply` and the path `.csv`).
* Speed: the numbers are worked out in Python (numpy, scipy). A long recording takes minutes; Scan length and Map detail are the knobs. Loop closing adds a few seconds on a short walk.
* Which way is up falls back to a guess from the shape of the map when the IMU cannot say; a long corridor can fool it, and the "Up is" box then says it.

## Files
| file | what |
|---|---|
| `sl_core.py` | the matching: scans, the map (one point per cube), placing a scan on the map, the run, which way is up. numpy and scipy only, no Qt. |
| `sl_imu.py` | the IMU of a recording: turn between two moments from the gyro, which way is down from the accelerometer. |
| `sl_graph.py` | the second look: the IMU's mounting, gravity, finding loops, the pose graph and its solving. |
| `sl_export.py` | `.ply`, `.xyz` and path files out (and `.ply` back in for checking). No Qt. |
| `sl_render.py` | the map as a picture (3D and top), colours from the palette. numpy only, no Qt. |
| `sl_read.py` | opens a recording with the Annotator add-on's reader, and says in words when it cannot. |
| `sl_view.py` | the widget that shows the picture and takes the mouse. |
| `sl_tab.py` | the tab. `make_tab(path)` is the factory in `addon.json`. |

Tests (repository root): `test_slam_core.py` (no Qt), `test_slam_loop.py` (IMU, loops, gravity; no Qt; made-up rooms from `tests_support/scan_sim.py`), `test_slam_render.py` (no Qt), `test_slam_tab.py` (the tab found from its folder, a made-up recording opened, built, looked at and saved).
