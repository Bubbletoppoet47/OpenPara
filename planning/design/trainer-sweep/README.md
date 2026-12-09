# Trainer: parameter sweep of the LiDAR network (TRN-20)

**Status:** asked for by Ian on Tue 2026-12-08 (11:53), changed at 12:21 and 12:28, confirmed on four boards at 12:47 ("everything that you've done looks very, very good ... go ahead"). Built in five phases, Trainer 0.23.0. Built so far only on made-up recordings on a CPU: see TRN-21 in `../../ISSUES.md`.

Hosted boards, interactive, on Ian's Claude account: <https://claude.ai/artifact/9dfPgXKWTFPSSP2V73KDyi>
The board files need the Design artifact runtime to open, so they are not copied here; the picture below is the window as built.

![The study window as built](study-window-built.png)

(The numbers in the table are from the tests' made-up recordings.)

## What Ian decided

1. **The sweep is the existing Parametric Study.** No new window. The Trainer's *Setup* cell is renamed **Parameters** (same key, so saved projects open as before) and gives `analysis`, so it wires into a study's Parameters cell the way an FEA or CFD analysis does.
2. **Run is in the study window.** It runs every row of the table as a normal Trainer run, one after another, and backfills the table. Update Project never runs a sweep.
3. **Data is whatever is set in the Trainer.** Ian only picks parameters. Everything not ticked stays at the Trainer's value as it is when Run is pressed.
4. **The study window opens only when the Trainer's model is *Distance: LiDAR network*.** Otherwise it says which model is set and what to choose, and changes nothing.
5. **Train on and Score on are two lists, like Epochs**, of equal length, paired by position (`1, 10, 50` with `2, 22, 80` is three runs). A mismatch switches Fill table and Run off and says why.
6. **Maps** (median error in each cell of a 16 x 12 grid of the picture) are made in every LiDAR run, as PNG and as raw data in the run's folder. The differences Ian wants are **between every run** (all maps side by side on one sheet, one colour scale). **No tool subtracts two sweeps.**
7. **Seed is offered and not ticked.**
8. **Heavy output goes to an output folder**; the study keeps only the small table of numbers.

## What was built, and where it is

| Part | Where |
|---|---|
| The panel (size buttons, lists, Fill table, output folder, sweep name, Open folder, **Copy report**, Resume unfinished) | `addons_src/trainer/trainer_sweep_panel.py`; shown only when a Trainer is wired in, an FEA or CFD study window has none of it |
| The logic without a window | `addons_src/trainer/lidar_sweep.py` |
| The Trainer as a member of a study | `addons_src/trainer/trainer_study.py`, the Workbench's `wb_trainer.py`, `wb_study.py`, `wb_multi.py` |
| The maps | `addons_src/trainer/lidar_maps.py` |
| The built-in test example | `addons_src/trainer/lidar_sweep_selftest.py`: `python lidar_sweep_selftest.py [--python PATH]` makes its own small project, runs two real rows, checks that a finished row is kept and a bad row is refused, and prints a report that ends in `SELFTEST PASSED` or `SELFTEST FAILED` |
| The report to send back | the **Copy report** button of the panel (also saved as `report.txt` in the sweep's folder), and the same text at the end of the built-in example |

## Differences from the boards

- **Copy report** and the built-in test example were added after the boards were confirmed (standing rule: a dev add-on ships with a built-in test example, and Ian sends back a diagnostics report). They are not on the boards.
- Nothing else was knowingly changed. Ian has not yet seen the built window; if it differs from the boards, say so and it goes in TRN-21.

## Not known yet

Ian's first real sweeps (2026-12-08: three tables of four runs, his GPU, 12 of 12 runs ok) answered the GPU and his-recordings questions. A table of many rows has not been run, and a 12 to 18 run table can take many hours (a run took 2.8 to 20.5 minutes there). See TRN-21.
