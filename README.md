<p align="center"><img src="assets/openpara-logo.svg" width="140" alt="OpenPara logo"></p>

# OpenPara

An open-source parametric CAD modeller written in Python (working title: *Gen Parametric Designer*).

- Parametric parts: sketches with a constraint solver, extrude / cut / revolve / sweep / loft (boss and cut; sweeps can twist), fillet / chamfer, configurations, STEP and STL export of parts and assemblies, and STEP import (File > Open, a .step / .stp file dropped on the window or given on the command line, or File > Import STEP... - Export is under File too; an imported body is the first feature of a new part, a file in inches, feet or metres comes in as the right size, and a STEP with several solids can open as one assembly), and Section Properties (Evaluate tab: cut a part with the Front, Top or Right plane, a reference plane or a flat face you click, and read the area, centroid and area moments of inertia of the cut)
- Sketches can use geometry of other sketches (ribbon: Other Sketch): a point, a line, or the point where a sweep path pierces the sketch plane, so a profile can be tied to its path with normal relations and follows it when the path changes
- Assemblies with mates, sub-assemblies and their own Globals (positions, mate values and pattern spacing take formulas)
- One program-wide unit system (File > Units: mm, cm, m, in, ft, N, kN, kip, ... and a separate speed unit)

The core is **Sketch/Part and Assembly** (with STEP / STL exchange, units, settings, materials and AutoSave). Everything else is an **add-on** (File > Add-ons..., or the question that appears when you use one), downloaded from the GitHub release of your version:

- **Part Generator**: spur, helical, herringbone and internal ring gears with true involute teeth; a Gear systems tab sizes a train of up to three gears from centre distances or ratios, or a planetary sun / planet / ring set, and opens each gear as its own part.
- **Truss Generator**: builds the members of a truss from the lines of a sketch (profile, longest length, angled end cuts) and writes a cut list.
- **Simulation**: 1D FEA of frames and trusses (member profiles from basic shapes or from your own sketches of the cross-section), 2D FEA of flat parts (plane stress / strain, linear and nonlinear; every closed region of the sketch is tinted and named in the view and has its own material, fully bonded to the regions it touches; Supports and Loads have a page and a table each) and 2D CFD of the flow around a profile (with the temperature of the fluid, forced convection), on a sketch or a slice of a part or assembly; results can be saved as animations.
- **Parametric Studies**: varies the inputs of a simulation project over a table of design points and records the outputs (CSV export).

Parts that use the Part Generator keep their data without the add-on and say that they need it. Uninstalling an add-on never touches your files or your material library. Installing needs an internet connection; once installed an add-on works offline. The renderer (Visualize) is not part of this version yet; it is being reworked and will follow as an add-on.

Built on [build123d](https://github.com/gumyr/build123d) (OpenCascade), PyQt6, pyvista / VTK.

## Install (Windows)

1. Go to the [Releases](https://github.com/Bubbletoppoet47/OpenPara/releases) page and download `OpenPara-Setup-<version>.exe`.
2. Run it. It installs OpenPara for your user (no administrator rights), with its own Python and all packages inside, and adds a Start-menu entry.
3. Start **OpenPara** from the Start menu.

OpenPara looks for updates at start-up (Help > Check for updates...) and installs them for you. Your own data (error log, material library, settings)
is kept in `%LOCALAPPDATA%\OpenPara` (Help > Open the data folder) and is never touched by an update.

## Run from source


Windows: double-click `run_modeller.bat` (installs the packages the first time), or

    pip install -r requirements.txt
    python gpd_app.py

## Guides

- `docs/README_modeller.txt` - how the modeller works

## Tests

Each `test_*.py` runs on its own, for example `QT_QPA_PLATFORM=offscreen python test_links.py`.

## Status

Early and in active development. Not everything is tested on every machine. The simulation tools are 1D and 2D: they are for understanding a design early, and do not replace a full 3D analysis, a design-code check or a test.

## License

GNU General Public License v3.0 - see `LICENSE`.

## For the maintainer: making a release

1. Raise `__version__` in `version.py` (and `RUNTIME` only when the Python or the packages change).
2. Commit, then tag: `git tag v<version> && git push origin v<version>`.
3. The workflow `.github/workflows/release.yml` builds the Windows folder on GitHub, makes `OpenPara-Setup-<version>.exe` and
   `OpenPara-app-<version>.zip` (the small update zip) and publishes them as a release.

## The Playground (development builds)

OpenPara Playground is the same program built from the `dev` branch. It installs next to OpenPara (own name, own data folder) and
follows the newest `dev-<version>` pre-release instead of the newest release.

- Work on `dev`. Every push to `dev` runs `.github/workflows/playground.yml`, which builds `OpenPara-Playground-Setup-<version>.exe` and
  `OpenPara-Playground-app-<version>.zip` and publishes them as the pre-release `dev-<version>` (version = `version.py` + the run number,
  e.g. `0.8.6.37`). The newest 10 are kept.
- Install the Playground once from that setup file. After that it offers new builds at start-up (Help > Check for updates), the same way a
  normal OpenPara offers releases.
- A Playground build has two modes (Help > Playground mode; it asks to restart):
  - **Testing** (the default): exactly what the next release would be. Only the add-ons that ship are available, so the menus match
    OpenPara. Those are the add-ons in `addons_src/` except the ids in `addons.NOT_RELEASED` (now Visualize, `render`; Motor Control,
    `motor`; Remote Computer, `remote`; the Gimble connection, `gimble_link`; Autotune, `autotune`; and Slicer, `slicer`): they are built for the Playground and offered there in
    Full dev mode only, and a release carries neither their files nor their menus. Taking an id out of that list releases the add-on.
  - **Full dev**: no restrictions. It also loads `dev_addons/` (unreleased add-ons: 3D FEA of parametric parts (`solid_fea`, with a progress bar under the Solve button: the stage, the time so far and an estimated time left, learned from the solves done on the computer, and an element size for every part: a table in the Mesh section where an assembly's parts can have different sizes, still meshed as one mesh so the joints keep matching nodes), and an Adaptive mesh (h) tick box: the solve is repeated on a mesh that is refined only where the estimated error is large (an energy error estimate from the stresses) until the von Mises stress, displacement or strain energy you choose changes by less than a tolerance (1 % by default, 5 loops at most), for single parts and bonded assemblies of tetrahedra; the study inputs are the tick box, criterion, tolerance and loops, the outputs whether it converged, the loops used, the last change and the estimated error, the Constraint Lab (`constraint_lab`: the assembly window with a switchable experimental mate engine, a Mate Matrix score, a face highlight that recolours the face's own triangles instead of drawing a lifted copy, a Drag Recorder (logs a drag: camera changes with the code that made them, view size, step timing; saved as `drag_record.txt`) and a view guard (puts the empty interactor style back at every mouse press), for reworking mates and picking without touching the real assembly), a 2D thermal simulation (`thermal2d`, workshopping: steady and transient conduction with convection and radiation to the surroundings, fixed temperatures, heat flux, heat generation per region, a material per region from a thermal library, optional heat loss from the two flat faces of a plate; temperatures in °C or °F with the unit system; it plugs into Simulation as another kind of project), Coupled Physics (`coupled`, workshopping: a heat analysis and a stress analysis of the same geometry, both 2D or both 3D, solved together: the temperature of the heat analysis is the load of the stress analysis, through the thermal expansion coefficient and reference temperature that Static Structural 2D and 3D now take from the material; a Fluid Flow analysis of the same dimension can be added, 2D or 3D: the air and a solid exchange heat on the walls they share (solved until the heat flux agrees on both sides), the pressure of the flow loads the stress analysis, and the structure can move the flow (steady, small displacements: in 2D the flow is meshed again round the body, in 3D the air mesh follows the body; in 3D the fluid energy balance of a coarse mesh is a soft check that shows FAIL and says COARSE); a block of the Workbench with checks of the hand-over, a self-check that prints PASS or FAIL beside the numbers, a known answer in the example project and a diagnostics report; in 2D the window holds the setups of all the analyses behind a strip of buttons (Fluid, Thermal, Structural, Coupled, Viz) with marks, shows what one analysis hands to another as green locked rows in the Outline of the other, and has a Viz tab with the rendered result of the last solve (a 2D solve with a flow: the air temperature or pressure, the bent body, tracers; a 3D heat and stress solve: the part seen from any side and coloured by temperature, displacement or von Mises stress, drawn without OpenGL; a playback, PNG and animation export; temperatures in degC); tried only in a headless Qt, never seen on Windows; 3D analyses are not shown inside the window yet (they keep their own tabs), and the air and tracers of a 3D flow and a 2D solve without a flow are not drawn), a 3D thermal simulation (`thermal3d`, workshopping: the same conduction, convection and radiation in a part or an assembly of parts with a material and heat generation per body, steady or transient, on tetrahedra; it comes with a **test example** (a demanding four-body assembly: Load test example), a **self-check** that prints PASS or FAIL beside the numbers of problems with known answers, and a **diagnostics report** (computer, program, mesh, setup, time of every stage, solver, errors; saved as `diagnostics.txt` in the project folder); a `.gpt` project, no section planes or heat-flow arrows yet), a 3D fluid flow simulation (`cfd3d`, workshopping: steady laminar flow of air or water round one part cut out of a box of fluid, with the temperature of the fluid (wall temperature, wall heat flux, adiabatic faces), on stabilised linear tetrahedra; speed, pressure and temperature on the part, on a slice and along flow lines, the force on the part split into pressure and friction, the drag coefficient, a mass and a heat balance with a verdict in plain words, a node probe; the method is first order, so heat and drag move with the mesh; like 3D Thermal it comes with a **test example**, a **self-check** that prints PASS or FAIL beside the numbers and a **diagnostics report**; a `.gpw` project, one part only, a block of the Workbench, and part of Coupled Physics: heat exchange with 3D Thermal, wall pressure on 3D Static Structural without friction, and a structure that moves the flow; not compared with commercial CFD), voxel/mesh FEA, mesh, circuits ...; Simulation and Parametric Studies were released in 0.8.6 and live in `addons_src/`) and `shared/` (code they
    share).
  A release never contains `dev_addons/` or `shared/`.
- Putting an add-on "in testing" means moving it from `dev_addons/<id>/` to `addons_src/<id>/` with an `id`, `version` and `requires` (its pip
  packages) in its `addon.json`, a line in `addons.CATALOG`, and the id in the release workflow's smoke test. From then on it is in Testing mode
  and in the next release.
- On its first start a Playground offers to copy the settings and material library from OpenPara and to install the add-ons OpenPara offers.
- To release: raise `version.py` on `dev`, merge `dev` into `main`, and run the Release workflow as above (it builds the add-ons with
  `tools/build_addons.py dist --release`). Users on the normal program never see `dev-` pre-releases.
- What makes a build a Playground build is `channel.json` next to `channel.py` (written by the workflow); `OPARA_CHANNEL=playground` does the
  same for a source checkout.


## Remote Computer and the Gimble connection (Playground, Full dev mode)

**Remote Computer** (`addons_src/remote/`, File > New Remote Computer) shows the screen of another computer on your network, uses its
keyboard and mouse, copies files to and from it and runs commands there: a Raspberry Pi, or a laptop whose screen is broken.

- The other computer runs one file, `openpara_remote_helper.py` (Python 3.8+, standard library only). "Get the helper..." in the tab saves
  it with a read-me and a double-click set-up for Windows (`Set up (Windows).bat`) and for Linux / Raspberry Pi to a folder or USB drive.
  The set-up installs Python first when that computer has none (it asks first; the computer must be online that once: python.org on
  Windows, installed for the user only and checked for the Python Software Foundation signature; the package manager on Linux). Then
  `python3 openpara_remote_helper.py --install` shows an **access code** once
  and makes the helper start with every login; `--check` says what works there (screen, keyboard and mouse); `--new-code`, `--uninstall`,
  `--ask`, `--no-input`, `--no-files`, `--no-commands`, `--no-screen` do what they say.
- Both computers must be on the same network (home Wi-Fi, or a hotspot both joined). "Search this network" finds helpers; "Add by address"
  works where a network blocks searching. Ports: TCP 47800, UDP 47801. The helper says its addresses when it starts and with `--check`;
  the first one is the one to type.
- On Linux the helper listens on every network port by itself, so an answer leaves through the port the question came in by. This matters
  for the Gimble's Pi: its wired port has 192.168.1.2 for the LiDAR, and on a Wi-Fi that also uses 192.168.1.x a single listener answered
  through the wired port, so nothing could connect (helper 1.0; fixed in 1.1, `test_remote_link.py` rebuilds that network).
- When the helper on the other computer is older than OpenPara's, the tab offers "Update its helper": the new file is sent over, started
  there, and the tab connects again. Helper 1.0 cannot do this yet, so it has to be replaced by hand once.
- Whoever has the access code has full control of that account, so it is for computers of your own on a network you trust; never forward
  the port to the internet. Both sides prove the code with SPAKE2 (a wrong guess or a listener gets nothing to test codes against), the
  rest is encrypted and checked, five wrong codes lock an address out for five minutes, and every connection is logged on the other
  computer. It is built from standard parts but has had no security review.
- What is tested: the whole path on Linux with an X11 desktop (`test_remote_link.py`, `test_remote_tab.py`). On Windows the Playground
  build runs `--check` and that test on its build machine and prints the result (for information): there the screen is read and a key is
  sent, and the connection, files and wrong-code handling pass, but nobody has yet watched a Windows desktop being used through it. The
  Wayland back end (`grim` + `/dev/uinput`, for Raspberry Pi OS) is written but has not run on a real machine. A Mac can only be reached
  for files and commands.

**Autotune** (`addons_src/autotune/`, File > New Autotune; Playground only, `addons.NOT_RELEASED`) is live pitch correction for fun: sing or
speak into a microphone and hear yourself on the notes of a key and scale (or notes you click), with a tuner display (the note, how flat or
sharp you are, the level in and out), Retune speed (Instant = the hard robotic effect, 100 to 300 ms keeps the singer's vibrato), Amount, a
Bypass switch, a slider for how quiet a sound is ignored, and a Voice range that trades delay for how low a voice it follows. `autotune_core.py` is the engine and needs only numpy:
YIN pitch detection (FFT based, a 3-measurement vote, a quiet-sound gate), the nearest note of the scale with a little stickiness, the
correction smoothed by the retune speed, and time-domain PSOLA to move the voice (grains of two periods laid down one period of the wanted
note apart, so the vowel keeps its character; where nothing is voiced the sound passes through untouched). The output does not depend on how
the sound is cut into blocks (the tests compare them). `autotune_audio.py` is the sound-card side (the `sounddevice` package, with PortAudio
inside its Windows wheel; the add-on lists `sounddevice`, `cffi` and `pycparser` because add-on packages are fetched without their
dependencies) and `autotune_tab.py` the window. The delay is the engine's (20 to 35 ms by Voice range; shown) plus the sound card's, so
about 40 to 60 ms through headphones; WASAPI is offered first on Windows because it has the least delay. `test_autotune_core.py` runs the
engine on made-up voices (vibrato, slides, breaths, vowel resonances) and `test_autotune_tab.py` the window and the stream with a pretend sound
card. **Not yet seen on a real microphone and headphones**: the build machine has no sound hardware, so the sound-card layer (device lists,
sample-rate choice, WASAPI settings, dropout counting) is checked against a stand-in. A compiled (C) version of the engine is the next step
if the Python one crackles or is too slow on a weak computer.

**Slicer** (`addons_src/slicer/`; Playground only, `addons.NOT_RELEASED`) is the start of Orca Slicer's slicing engine inside OpenPara, so that a
part or assembly can be sliced in a Workbench and its toolpaths used as print data for an anisotropic 3D analysis. The whole plan, with its
open decisions, is `planning/design/slicer/PLAN.md` (and the PDF next to it); the work items are SLC-0 to SLC-12 and PA-1 to PA-5 in
`planning/ISSUES.md`. What exists so far: the build of the engine as a library from Orca Slicer v2.5.2 (`engines/orca_core/`: the pin, the list of files
that are left out, the patches, the CMake file and a test program that slices a cube; Orca Slicer is AGPL-3.0, so is anything built from it), this
add-on's skeleton (`slicer_engine.py` finds the engine module `orca_core` and says in words why it cannot slice when it is not there;
`test_slicer_engine.py`), the Python package around the engine (`engines/orca_core/python/orca_core/`: result tables, errors, and a worker process so that
a crash in the engine does not close OpenPara; `test_orca_core_results.py`, `test_orca_core_worker.py`, run with a stand-in engine), and in `dev_addons/solid_fea/` a material with different stiffness in different directions (an `ortho` material:
nine constants and the directions of its axes; `test_solid_ortho.py` checks it against Timoshenko beam theory and an exact patch test,
`test_solid_ortho_model.py` runs it through a real part), and `print_fabric.py` there, which takes printed paths and gives every element of a mesh
its stiffness from the plastic and the road directions around it (a `printed` material; `test_print_fabric.py` with paths made by the test, and
`test_solid_printed_model.py` through a real part). The Slicer block of the Workbench (`dev_addons/workbench/wb_slicer.py`, group Component Tools; `test_wb_slicer.py`) puts the parts wired into it on the plate of a printer and slices them with the real engine (G-code identical to Orca's own program's; a cube sliced from the names of three Orca profiles). The engine is a compiled file: built so far on Linux only; the Windows build is the GitHub workflow `slicer-engine.yml` (started by a push to dev that changes `engines/orca_core/WINDOWS_BUILD`; its result is a workflow artifact, not a release file). With no engine in a copy of OpenPara the block is greyed in the toolbox and opening it offers to install the engine from that file (`wb_slicer.install_engine_file`, into `<user folder>/slicer/engine`; `test_wb_slicer_install.py`).

**Gimble connection** (`addons_src/gimble_link/`, the Annotator's ribbon: Models > Send model to Gimble, Data > Download recordings / Gimble status) works
through that helper on the Gimble rig's Raspberry Pi, so the thumb drive stays in the Pi. It finds the Gimble folder (the one with
`gimble_pi.py` and `gimble_detect.py`), converts a model of the Annotator's Models folder (Assist or Scratch) to `gimble_model.onnx` +
`gimble_model.json` in a job of its own (`gimble_export_job.py`; the converted model is compared with the original before it is sent)
and puts it in `model/`; the model that was there moves to `model/previous/` and can be put back. A Classes + boxes model has no
distance, so the Pi shows no distance of its own for it (the LiDAR distance still shows). A Classes + boxes + distance model (the
Trainer's type below: a detector and a separate distance model) is joined into that one file by the conversion, so the Gimble runs it
like any other model and its programs do not have to be updated for it; the distance model there looks only at the boxes with a
confidence of 0.1 or more, which keeps a picture about as quick as with the detector alone. With a picture open in the Annotator the
converted model is also checked on that picture. A `.pt` dropped on the Send page is added to its list; a `.pt` copied to the Gimble
by hand cannot run there, and the Gimble says so. Recordings are copied from `dataset/` and test videos from
`test_videos/` (files already on the PC are skipped). It needs the Annotator's packages (torch, ultralytics) and downloads onnx and
onnxruntime.

**Analyse** (the Annotator's ribbon tab, `addons_src/annotator/app/annotator_analysis.py` + `annotator_analyse.py`): open a recorded Gimble session folder,
run a model of the Annotator's list over it and see how its distance agrees with the LiDAR inside each box (closest point, median and average, within an
adjustable tolerance at an adjustable confidence), scrub the frames to judge the test by eye, and save a frame picture, a CSV or a one-page report. It was
tested with made-up models (`test_annotator_analyse.py`); **not yet run with a real trained model**, which needs torch and ultralytics.

**Trainer: two kinds of model, both from random weights** (`addons_src/trainer/`). "Classes + boxes" trains a stock YOLO model
(`train_helper_job.py`, saved in `Models/Assist`). "Classes + boxes + distance" (`train_distance_job.py`, saved in `Models/Scratch`)
trains two models one after the other: that same detector, then a separate small distance model (`annotator/app/distance_model.py`)
that is told a box and its class and answers metres. The distance model learns from the LiDAR distances picked on boxes in the
Annotator, which travel in the dataset zip and into the run's frozen copy (`distances.csv`). The log scores each model by itself
(the detector's mAP; the distance error on the labelled boxes) and then both together (the distance error from the detector's own
boxes). The result is one file: the detector's `.pt` with the distance model added. Nothing pretrained is offered. "Continue from
existing model" goes on from a model you trained; a Classes + boxes model can get a distance model on top, and "Keep the detector as
it is" trains only the distance model. The earlier one-network distance models (`gimble_model.py`) still work in the Annotator and on
the Gimble but cannot be trained further.
**Trainer: distance-only models** (`addons_src/trainer/`, no torch, no GPU; numpy, and scikit-learn / scipy for two of them). Two more model types
look at a box alone (its place and size in the letterboxed picture, the six numbers of `dist_data.geometry`, and its class) and answer metres; they find no
boxes, so the Annotator cannot use them as a detector and they are kept in the project (`models/Distance/*.opdm`, or inside the Workbench project's file),
never in the Annotator's Models folder. They learn from the original pictures' labelled boxes with a distance (never from the distorted copies), are
scored on the validation boxes only (whole recordings, never distorted) with `eval_harness.py` (median relative error, within 20 %, mean error, signed bias,
by range; 95 % intervals by a bootstrap that resamples recordings first; paired differences between two models), and every run folder has the tables and
per-box predictions the figures are drawn from.
- **Distance only: formula and regressors** (`train_classical_job.py`, `dist_models.py`): `d = k / height` (2a), log-linear regression (2b), k nearest
  neighbours (2c), gradient boosting (2d, saved with a pickle: it is opened only when you say you trust the file) and a Gaussian process that also says how
  sure it is (2e). k, the boosting grid and the like are chosen by cross-validation grouped by recording, on training boxes only.
- **Distance only: neural network** (`train_nn_job.py`, `np_net.py`, written out in numpy, its gradient checked against central differences): a ladder of nine
  recipes, each changing one thing from the one before - rung 0 is the 1986 one (sigmoid units, mean squared error, plain gradient descent, uniform
  initialisation), then tanh, momentum, a log target, smooth-L1, ReLU with He initialisation, Adam, batch normalisation, weight decay with early stopping - and
  three deep demonstrations (8 layers) to see gradients vanish or not. Seeds and learning rates are asked per run (the grid is 8 rates for gradient descent, 5
  for Adam); a run that blows up is counted, not dropped; every epoch of every run is written with the per-layer diagnostics. The learning rate of a rung is
  chosen on the validation boxes the scores come from, and the run says so.
Not yet done: real runs on the Gimble recordings (the figures in the tests come from made-up pictures), the charts of the Train tab, and the comparison of
these models with the YOLO distance model on the same boxes.

**Trainer: charts of a network run** (`chart_data.py`, no Qt; `trainer_charts.py`). The run pane has a *Log* and a *Charts* tab. After a distance-network run the Charts tab opens on it (any earlier run of the project, or a run folder opened from disk, can be picked): *Learning curves* (the chosen run of each rung thick, the other seeds at its learning rate thin; validation error, training loss or validation loss), *Learning rates* (the error over the learning rates with the range over the seeds, the stable region, the chosen rate and a mark where runs diverged), *Layer by layer* (the gradient, the update / weight ratio, the weight norm, the saturated and the dead units, at the start or the end of training: a deep sigmoid network's gradient is millions of times smaller in its first layer than in its last, ReLU with He initialisation and batch normalisation keep it level), *Error by rung* (with the 95 % interval and the formula as a dashed line), *Epochs to the target*, and *Momentum (a toy)* (heavy-ball momentum on a quadratic: the steps to settle counted by running it against what the two roots of its equation predict). A rung keeps its colour in every figure (eight colours, each with its own marker shape; more rungs are left out of the chart and the note says so), hovering a point says what is behind it, and *Table* shows the numbers that are drawn. The charts read the files the job wrote (`results.csv`, `lr_sweep.csv`, `rungs.csv`, `runs/*/curve.csv`); the learning rate was chosen on the validation boxes, which the note under the chart says.

**Trainer: Auto split** (`addons_src/annotator/app/dataset_split.py`, no toolkit; the window is `addons_src/trainer/trainer_split.py`). Neighbouring Gimble pictures (about ten a second) are near-copies, so putting picture 100 in training and picture 101 in validation lets the model see what it is scored on. A set can be marked **Split in blocks** on the Trainer's Data page (or *Auto split...* in its ribbon): its pictures, in recording order, are cut into blocks of *block* pictures in a row (default 20, counted in pictures, not seconds), and a whole block goes to training or to validation. *Gap* pictures (default 5) of the training block beside a validation block are left out of both, so the validation block stays whole. The blocks are chosen so that validation holds about *share* of everything (default 20 %): pictures, boxes of each class, boxes with a distance of each class, and boxes in each distance range (under 2 m, 2 to 5, 5 to 10, 10 to 20, over 20), each measured against its own total so a rare class counts as much as a common one; a seeded random start and a local search (flip a block, swap two) make it, and the same seed gives the same split. The window shows the plan before anything is written (the balance of every count, warnings such as a class with hardly a validation box, the blocks with *Pin to validation / Pin to training*, *Re-roll* for another seed). Apply writes it into the project (`manifest['split']`): a block keeps its side when the plan is made again, pictures added later form new blocks that alone are decided, and *Decide everything again* cuts and chooses every block anew (it asks first, because scores of earlier models stop being comparable). The block grid covers every picture of the set, annotated or not, so sides do not shift as annotation goes on; a block with nothing annotated is not decided and trains. Pictures with no boxes can be split too (the picture share is balanced alone). Validation and gap pictures have no distorted copies, the exported `train.txt` / `val.txt` / `distances.csv` leave the gap out, and sets marked Training or Validation as before keep working (a whole set held out is counted in the share). Tests: `test_dataset_split.py` (the numbers), `test_annotator_split.py` (the project), `test_trainer_split_qt.py` (the window).

**Trainer: error bands of a distance model** (`eval_harness.error_bands`, saved in the `.opdm` file as `error_bands`). A distance model that says "9 m" is more useful when it also says how far off that can be, so every distance-only model the Trainer makes (geo classic and geo network) now keeps, from its errors on the **validation** boxes, the relative error |predicted - labelled| / labelled that a share of the boxes stays inside: levels 50, 60, 70, 80, 90 and 95 %, for all boxes and for each class by itself (with 90 % and 0.22 for person, nine validation boxes of ten are within 22 % of their label). A class with fewer than 20 validation boxes has no band of its own and gets the band of all boxes (the file says so). The window lists the model with `90% within x%` and its hover text gives the bands per class (50, 80 and 90 %); the run log prints the same lines; a model made before this keeps loading and says it has no bands. Any level in between is read off linearly (`band_value`, and `GeoModel.band` in the Annotator's reader, which returns the same numbers and says whether the value is the class's, all boxes', or a typed fallback in per cent for an older file). A band is only as honest as the validation set: it is a statement about recordings the model has not seen, so use *Auto split* (or whole recordings as Validation); with validation boxes taken from inside the training recordings it comes out too small. Tests: `test_distance_bands.py`, and the job tests (`test_classical_job.py`, `test_nn_job.py`) and `test_trainer_numeric_qt.py` check the file, the log and the window.
**Trainer: LiDAR frames and the plain baseline** (`addons_src/trainer/lidar_data.py`; numpy and Pillow only). This is the data side of the LiDAR network (a camera-only depth heat map, trained from scratch on the LiDAR dots; the network itself follows). Every picture of a project that has a depth image is a *frame*, annotated or not (the network needs no boxes). *Hold-out*: either whole recordings (the ones marked Validation, or chosen by a seed until about 20 % of the frames are held out) or blocks of consecutive pictures with a gap taken out of the training side next to each held-out block, as in Auto split; with fewer than five blocks' worth of pictures the blocks are made smaller so that both sides exist, and a single recording cannot be held out whole, so blocks of it are used. *Range*: the dot distances of a spread of the frames are counted in a histogram (1 m bins up to 20 m, then 5 m, then 20 m) and the suggested maximum range is the 99th percentile rounded up to 5 m (between 5 and 200 m); a dot at or beyond the range counts as "range or more" and both the label and the answer are held to the range before they are compared. *Target*: the dots of a picture at the network's size (the picture's shape, 320 pixels across, in multiples of 16) as the median of the dots in each cell, with the cells that are at the range marked; there is no zoom or scale change in the data because the distance of a thing depends on its size in the picture. *Scores*: median relative error, share within 10 % and 20 % and the mean error in metres, for all dots and by range (under 2 m, 2 to 5, 5 to 10, 10 to 20, and so on up to the range, then "range or more"). *Baseline*: a fifth of the dots of every held-out frame are hidden (the same ones for the same picture and seed), and filled in from the others by the nearest dot or by the four nearest weighted by distance, given all of the other dots, one in ten, or one in a hundred: how much a plain method can do with the LiDAR you have, and how many dots it needs to match a network that is given none. *Camera*: the size and matrix of each recording come from its `meta.json`; recordings with another picture size, a focal length more than 3 % apart, or pictures turned in the Annotator are listed as warnings, because a network trained from scratch learns one camera. Test: `test_lidar_data.py` (made-up recordings imported into a real project, answers worked out by hand).
**Trainer: the LiDAR network** (`addons_src/trainer/lidar_net.py`, `train_lidar_job.py`, `lidar_model.py`; the Trainer's fifth model type, *Distance: LiDAR network (the picture only)*, ribbon button *Distance: LiDAR*). A network that is given a picture and nothing else and answers, for every pixel, how far away it is: a depth heat map. It is a small U-Net trained from scratch on the LiDAR dots of every frame (annotated or not; no boxes are needed), with two coordinate channels and a global-context path added so that it can tell where in the picture a pixel is. It answers in ln metres held between ln 0.3 and ln of the *maximum range*; the loss is a smooth L1 at the cells that hold dots only, and a cell at or beyond the range punishes only answers below it. The only augmentations are a mirror and brightness, contrast and colour changes: no zoom, crop or scale change, because how far a thing is depends on how large it is in the picture. Sizes *Nano, Small, Medium, Large* have 16, 24, 32 and 48 channels in the first stage; AdamW with a one-cycle learning rate, mixed precision on a GPU; the epoch that is kept is the one with the lowest median relative error at the held-out dots. The Model page shows the settings (maximum range, hold-out by blocks or whole recordings, block, gap, share, epochs, batch, picture width, learning rate, seed); the right-hand page draws the histogram of the dots' distances with the range as a line and a button that sets the suggested range. The run always starts with the plain baseline (a fifth of the dots of each held-out frame are hidden and filled in from the others by the nearest dot or the four nearest, given every other dot, one in ten or one in a hundred) and prints the network's error at the same hidden dots next to it, with a sentence that says whether the network beats interpolation and how few dots interpolation may be given before it does. The size *Plain interpolation only* trains nothing: it needs numpy and Pillow, not PyTorch, and ends with the baseline in the log, `baseline.json` and `result.json` of the run. A trained network is one file, `.oplm` (a zip: `header.json`, text that records the size, the picture it is fed, the range, the camera (picture size and matrix), the scores by distance range and the baseline's, and `weights.pt`, tensors only, read with `weights_only=True`); it sits in the project's Distance folder, is listed beside the `.opdm` models and is exported, imported and removed the same way. The header is read without PyTorch. The Annotator does not use these files yet. **Not yet run on real data or on a GPU:** this part was written on a computer with no PyTorch, so the data side, the file, the job up to the network (the baseline-only run end to end) and the window are tested, while the network and its training loop have been checked by reading, not by running. Run `python train_lidar_job.py --selftest` in the training Python first (a few seconds on made-up pictures of a flat ground: it trains three epochs, writes a file, reads it back and checks the map). Tests: `test_lidar_model.py`, `test_lidar_job.py`, `test_trainer_lidar_qt.py` (and `test_lidar_data.py` for the data side). The two paragraphs below add the box-by-box judgement and the heat-map viewer.
**Trainer: the LiDAR network, box by box, and the heat-map viewer** (`addons_src/trainer/lidar_eval.py`, `lidar_view.py`, `lidar_view_dialog.py`, `lidar_predict.py`; numpy and Pillow except where a network is run). *Box by box:* a run also judges the boxes of the held-out annotated frames that have a *confirmed* distance pick (a suggestion nobody confirmed is not one). Each way of guessing answers the middle half of the box, held between 0.3 m and the maximum range like everything else: **LiDAR network** (the median of its map over the middle half of the box; it sees the picture only), **dots around the box** (plain interpolation: the four nearest LiDAR dots that are *not* inside the box, weighted by 1 / distance², asked at a 7 x 7 grid of places over the middle half and taken as the median; at least three dots must be outside the box) and each **geo model** (`.opdm`) of the project's Distance folder, named by its file, which is told the box and its class and answers metres. A geo model that holds a pickle is not opened (the log says so), a file that cannot be read is left out with its reason, and because a geo model has its own validation split it may have been trained on some of these boxes, which the log says too. The log prints, per way of guessing, how many boxes it answered, the median error, the share within 10 % and 20 %, the mean error in metres and the same by range, then one line per other way of guessing saying whether the network is better. The result is in `boxes.json` of the run, in `result.json` and in the model file's header; the plain-interpolation size runs it too (without the network). *Heat-map viewer:* the button **View heat map...** next to *Suggest* opens a window with the frames of the project on the left (the held-out ones; untick the box for all of them, each says which side it is on) and one picture on the right with a map over it. The source is either the plain interpolation of that frame's own LiDAR dots or one of the project's `.oplm` networks (the one chosen in the models list is chosen here). A network is run by `lidar_predict.py` in the *training* Python (this window's Python need not have PyTorch), one picture at a time, and its map is kept for the frame, so going back costs nothing; if it cannot run, the one-line reason is the status and the picture stays. The map can be shown over the picture (with an opacity slider), alone, or not at all; the LiDAR dots and the boxes with a confirmed distance can be drawn; under the pointer the window says what the map says there and the nearest LiDAR dot within 8 pixels. The colours are four colours of the palette (sand, teal, blue, navy) whose lightness only goes down, even in the logarithm of the distance from 0.3 m to the range (so 1 m to 2 m looks like 10 m to 20 m), grey where there is no answer; the legend names the distances between. Tests: `test_lidar_eval.py`, `test_lidar_view.py` (colours, legend, maps and words, worked out by hand), `test_lidar_view_qt.py` (the window, with a stand-in for the training Python), `test_lidar_predict.py`, and the added parts of `test_lidar_job.py` and `test_trainer_lidar_qt.py`. **Not run with a real network here** (no PyTorch): the real `lidar_predict.py` path is checked by reading, and by its refusal without PyTorch.

The Training Python box lists the Pythons the Trainer finds. When OpenPara's own Python is the one chosen and has no torch or ultralytics (a fresh Playground install), the Trainer asks once whether to download them (it says the size: a few hundred MB for the CPU version, about 3 GB with NVIDIA GPU support, which it offers only when an NVIDIA GPU is found) and does it in the background with a progress row and Cancel, into `<user folder>/Trainer/packages`; "Remove the downloaded packages" undoes it. A Python you picked yourself is never touched.
Pressing Start training prepares the run in the background (the distorted copies of the training pictures, then the run's own copy of
the data): the window shows a bar, how far it is, the time left, and Cancel; the copies are made once and kept, also after a cancel.

- Models are listed from every Annotator Models folder on the PC: OpenPara's and the Playground's (they keep separate data folders), in
  `Assist/`, `Scratch/` and directly in `Models/`; "Choose a file..." takes any `.pt`.
- **The Gimble's own programs live in `addons_src/gimble_link/pi/`** (that is their source): `app/` (start screen `gimble_menu.py`,
  Record data `gimble_pi.py`, Test model `gimble_detect.py` with REC VIDEO, calibration, viewer; `gimble_paths.py` is the one place that
  says where things are on the drive), the three launchers and the read-me. "Update the Gimble's programs" on the Status page sends them
  to the Gimble and moves the files of the old layout to `old/before_tidy/`; settings, the model and everything recorded are never
  written. Raise `pi/app/VERSION` with every change. `test_gimble_programs.py` runs them with a stand-in camera, LiDAR and model.


## For contributors
See [docs/DESIGN_PRINCIPLES.md](docs/DESIGN_PRINCIPLES.md) for the design conventions (side panels, results, animations, tables, sketching). Read it before changing how something looks.
