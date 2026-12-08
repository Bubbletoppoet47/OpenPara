# General Classification Annotator (add-on)

Draw bounding boxes on photos for object detection: import Gimble sessions (camera + LiDAR, with a distance overlay and per-box distance
picking) or videos, pre-label with YOLO models, publish to a shared folder (one folder per person), annotate from a tablet in a browser.

Rebuilt in Qt from the Tkinter program in the General-Classification-Annotator repository, so it lives in a tab (and later in OpenPara).

- `app/annotator_window.py`  the window: says what each button does (class / image lists, AI assist, sharing, import, model handling)
- `app/annotator_ribbon.py`  the ribbon on top: Annotate / Data / Models / Analyse / Setup tabs of icon buttons (greyed when there is nothing to act on)
- `app/annotator_panel.py`   the side panel: the classes, then Frames (working set, thumbnails), Selected box and AI assist tabs
- `app/annotator_icons.py`   the `ann_*` drawings in OpenPara's icon look (text-only buttons when the icon kit is not there)
- `app/annotator_analysis.py` the Analyse tab's numbers (no toolkit): sessions, the LiDAR inside each box, the three comparisons, results, CSV, report, a made-up session
- `app/annotator_analyse.py` the Analyse tab's screens: setup card, Results / Boxes / Frames, the picture with its verdict colours, the scrubber, the exports
- `app/annotator_backfill.py` the Backfill tab: the saved queue of raw Gimble recordings, the picture (today's / backfilled / both), the wall check, Play, the clock, the background finder and the export into the open project
- `app/bf_queue.py`          the queue's file (add, remove, the finder's state, the rig's settings; a damaged file is kept as `.bad`), finding recordings in a folder, thumbnails
- `app/bf_*.py`              the Backfill engine, ported from the R&D scrubber (`gimble_rd/pc/rd_*.py`): `bf_format`, `bf_lidar`, `bf_rot`, `bf_session` (read a recording), `bf_engine` (move the points), `bf_delay`, `bf_auto` (find the settings), `bf_draw`, `bf_export`; `bf_sim` writes simulated recordings for the tests
- `app/distance_geo.py`      reads a Trainer's distance-only model (`.opdm`) with numpy alone, and gives the Trainer's numbers
- `app/distance_assist.py`   which LiDAR dot of a box the distance model's answer points to (numpy only)
- `app/annotator_canvas.py`  the picture area (zoom, pan, boxes, LiDAR dots, distance hover, hint and frame number)
- `app/annotator_dialogs.py` classes, hotkeys, sessions, thin out, import to edit, download models, open in browser
- `app/qtk.py`               message boxes, input dialogs, thread hand-over, key names
- the rest of `app/` is the toolkit-free code of the original, unchanged: `annotator_core` (projects, boxes, files, import, export),
  `share_zip`, `web_mode` / `web_page` (tablet page), `model_*`, `gimble_*`, `hotkeys`.

The old File / Edit / Manage menus are gone: every command has a ribbon button (Data: import video / zip, export zip, tablet mode, sessions, sync deleted files, plus the buttons add-ons bring, such as
Import Gimble session; Models: load AI model, download models, AI confidence; Setup: classes, hotkeys, my name; Annotate: confirm, previous / next, fit, rotate, delete frame, LiDAR distance, clear distance, delete box, clear and retry AI).
What is not here on purpose: *File > Check for updates* and *Update folder location* (the old self-updater); OpenPara's add-on updates take
its place. *Dataset location* reopens the new dataset in the same tab instead of restarting the program.
Tests: `test_annotator_qt.py` (projects, zips, add-on buttons), `test_annotator_ribbon.py` (ribbon, side panel, thumbnails, stand-alone fallback),
`test_annotator_analyse.py` (the Analyse tab), `test_annotator_backfill_engine.py`, `test_annotator_backfill_queue.py` and `test_annotator_backfill.py` (the Backfill tab: the engine, the queue file, the screen and the export, on simulated recordings), `test_distance_geo.py` and `test_annotator_distance_model_qt.py` (distance models), `test_distance_assist.py` and `test_annotator_distance_assist_qt.py` (distance assist).

**Import Gimble session copies several samples at once** (`annotator_core.import_workers()`: the computer's logical cores minus 2, at least 2, at most 32). Only the files of a sample are copied by the workers; the project's record is filled in in the order of `index.csv`, so the result is the same for any number of workers (`test_import_parallel.py`). The progress text is updated at most ten times a second.

**Backfill tab: raw Gimble recordings into the project.** *Add recordings* takes a recording folder (or a folder that has several in it, which asks which; folders can also be
dropped on the list) into a queue that is saved with the Annotator's settings (`backfill_queue.json`). A recording's folder is only read. Picking one reads it in the
background and shows a picture with the LiDAR dots *backfilled* (the points of the second before the picture, each moved to where it would have been measured if the rig
had stood still at that moment), *today's* (the points of the last 0.2 s as they are) or both, coloured by distance or by age, with *Play* (at the recording's own speed,
0.1x to 4x) and a slider, and a top-down *wall check* of the same points as they were and as moved with how much sharper they are. *This recording* gives its length,
LiDAR and IMU counts, losses and clock, and what the finder set (in numbers). The clock is *automatic* (the L2's own time stamps when they are good, else the arrival
times), *sensor* or *arrival*. The settings are found in the background after a recording is added (the checkbox *Find the settings when a recording is added*;
*Find now* asks again) and the row says *Settings found* / *Settings not found yet* / *Settings not found* with the reason. *Export this one* (every picture) and
*Export all* write the recordings into the open project (a recording already there is skipped; a name already used gets `_2`), with the moved LiDAR points only when
*Keep the LiDAR points too* is ticked; exported recordings leave the queue; *Stop* ends the job and discards the recording being written. Not in this tab, on purpose:
thinning out (it stays in the Annotator), an export folder, advanced settings. **Not yet tried with a real recording**; the tests use simulated ones.

**Analyse tab: how well does a model's distance agree with the LiDAR?** Open a recorded Gimble session folder (`images/`, `depth/`, `index.csv`; a dataset
folder with several sessions asks which), pick a model of the Annotator's list and press *Run analysis*. The model runs once over every frame
(down to 10 % confidence, on a background thread, with a progress bar and *Stop*, which keeps what is done). The confidence (85 % to start with),
the tolerance (+-10 %) and the way the LiDAR is read are only filters over that run, so moving them re-judges everything at once. A box is compared
with the LiDAR returns inside it three ways: *closest point* (the return nearest the prediction, which forgives the LiDAR's delay and the wall behind
the object; the one that judges the boxes to start with), *median* (what the Pi's own number is) and *average*. A box passes when the number is within
the tolerance of the predicted distance; a box with fewer than 3 returns is *no LiDAR* (neither pass nor fail), and a model that gives no distance
shows its boxes but judges none. *Middle 60 % of each box only* reads the returns as the Pi does. The side panel has Results (% passing by each way and by
distance), Boxes and Frames lists; the picture shows each box in its verdict colour (teal pass, orange fail, grey dashed no LiDAR) with the LiDAR dots,
the closest return ringed, a card with the numbers of the selected box, and under it a scrubber (arrows, Home / End, Up / Down for the boxes, a click on
the colour strip, filters *All frames / With a fail / No LiDAR*), so you can judge by eye whether the test is fair. *Save frame image*, *Export CSV* (one row
per box) and *Export report* (one self-contained page: settings, tables, the worst misses and some passing frames as pictures) are for the write-up.
*Try the example* and *Self-check* run a made-up session and a made-up model and check answers worked out by hand. The Pi needs no change.
**Not run with a real model while this was built** (no torch there): the screens and numbers are tested with made-up models, and the adapter for the
Annotator's two model kinds with stand-ins. The PC runs the `.pt` while the Pi runs the converted copy, so the two can differ slightly.

**Distance models (Models tab > *Load distance model*).** A detector finds boxes and their classes; a distance model made by the Trainer (a `.opdm` file: *geo classic*
formula, log-linear, nearest neighbours, Gaussian process, gradient boosting, or *geo network*) answers the distance of a box from where it is in the picture, how big it is
and its class. The Annotator reads these files with numpy alone (`app/distance_geo.py`; PyTorch is not needed) and `test_distance_geo.py` shows it gives the Trainer's numbers
to 1e-9. Classes are matched **by name** (any order, any case); a class the distance model was not trained on gets no distance, and the status bar's hover text and the Analyse
note say which. The file is remembered in `<user folder>/Annotator/settings.json` and loaded again at the next start, without a question. A gradient-boosting file holds a pickle,
which can run code when it is opened, so the Annotator asks first; the answer is kept for that very file (its size and date) and a changed file asks again. *Remove the distance
model* forgets it. In the **Analyse tab** a *Distance model* box sits under the model: *The model's own distance* (as before: a combined `.pt` that gives a distance keeps giving it),
the loaded file, a file picked here, or *Choose a file...*. With a distance model chosen the run uses its distances, box by box, and not the detector's own. Old combined `.pt` files
still load in the Annotator as detectors (their own distance is only used by Analyse when no distance model is chosen).

**Distance assist (Models tab > *Distance assist...*).** With a distance model loaded the Annotator holds each box's LiDAR dots against what the model says (`app/distance_assist.py`).
The model's distance for the box and its error band (the relative error that 90 % of the Trainer's validation boxes stayed inside; the level is editable, 50 to 95 %; a model file with no
bands uses a typed +- %, 25 % to start with) make an interval of metres. The dots in the box are cut into groups by distance (the person, the wall behind: neighbours further apart than
30 cm or 8 % of their distance start a new group, and a group of fewer than 3 dots is noise); a group *fits* when its median distance is inside the interval. In pick mode (LiDAR distance)
the box under the cursor shows the dots that fit with a white ring and dims the others, a chip says what the model thinks, and the hover on a dot says whether it fits. When the AI predicts
a box (the live predict, *Clear & retry AI*, the tablet's AI button) and **exactly one group fits**, one dot of it is **suggested**: the dot at the group's median distance, or the one
nearest the middle of the box (a setting). Two groups that fit (the person and something just behind) choose none, and so do no group that fits, no LiDAR and a class the model was not
trained on. A suggestion is part of the AI draft: the picture is not annotated, so nothing trains on it; the pick says `suggested`, what the model said and the band, the tag reads
*6.4 m (model)* and the ring is dashed. Clicking another dot makes an ordinary pick, and a human's pick is never replaced by the model. Changing the class of a box whose pick is still a
suggestion asks the model again (the answer depends on the class; it may end with none); confirming the picture accepts what is there (the suggestion keeps its mark in the pick file and
counts like any pick from then on). Boxes you draw yourself get the highlight but no automatic suggestion. The settings (on or off, level, which dot, the typed band) are the person's, in
`<user folder>/Annotator/settings.json`.

In the Workbench (`dev_addons/workbench`) the Annotator is a block with no wires in or out: it opens this tab and keeps a link to the project folder (no copy of the
dataset).  A new block works in a temporary project until you save it to a folder; then the block follows that folder.  A Trainer block will take a wire from it later.
Nothing in the annotator itself changed.  Test: `test_wb_pdf_annotator.py`.

Needs: pillow, numpy, opencv-python (required); qrcode (optional); torch, torchvision, ultralytics (AI pre-labeling, large). See requirements.txt.
Your dataset, models and settings stay where the original program keeps them (`~/.trash_annotator.json`, the dataset folder, `~/yolo_runs`).
