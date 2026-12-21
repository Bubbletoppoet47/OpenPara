# Diagnostics: a recording of what the program does (GEN-14)

Asked for by Ian, Monday 2026-12-21 07:07: the solvers seem to freeze in some places and it is hard to describe exactly what happens, so he wanted a setting that records the metadata behind what the program is doing and saves it as a text file he can send back. Built and tested the same morning. Commit `74de50b`. The Word record with the same pictures is `GEN-14-work-record.docx` in this folder.

## What it is

Settings has a page, **Diagnostics**. One tick box starts the recording and keeps it on across restarts. While it is on, the bottom right of the program window shows a red "Recording" mark.

![Settings > Diagnostics](1-settings-diagnostics.png)

![The red mark](2-recording-mark.png)

- **Mark a moment...** (also Help > Mark a moment for the recording..., Ctrl+Alt+M) puts a line in the recording with a few words typed by Ian. The report shows the 10 s before and the 3 s after each mark.
- **Save report as text file...** writes one file: the computer, what stood out, the marked moments, the run before, the timeline.
- **Open the data folder** shows where `diag_run.log` (this run), `diag_prev.log` (the run before) and `diag_stall.txt` (the stack written while a library call held the window) are kept.
- **Clear the recording** forgets all of it.

## What goes in it

Metadata only: times, names, durations, sizes. Never a model, a sketch, a dimension, typed text or a file's contents. The user's name in a path becomes `<user>`. The first column of the table is the "kind" at the start of a line in the report.

| Kind | What it says |
|---|---|
| `stall` | The window stopped answering for 0.2 s or more: how long, the tab, and the lines of code the window was in at the start and each second after, and what the other threads were doing at that moment. |
| `job`, `stage` | Every solve, mesh, load and study case: start, size (nodes, elements), stage and seconds, end or failure, the processor time of its own thread. A job that stays in one function for 5 s or more is "still in the same place" with that line of code. |
| `nav`, `render`, `pick` | Every 3D turn, pan and zoom as one gesture (steps per second, time per step and per drawing, the longest wait, the size of the scene; SLOW when under 12 steps a second or a step over 0.25 s). Hover picks and the pivot search are timed. |
| `tab`, `page`, `click`, `key` | Which tab or page, which button or menu entry, which function key, Esc, Enter, Delete, Backspace, Tab or Ctrl / Alt combination. Letters and numbers are never written. |
| `error`, `qt`, `log`, `out`, `err` | Uncaught errors (window and threads) with traceback, Qt warnings, logged warnings, the program's printed text (30 lines a second). |
| `dialog`, `status` | The text of a message box and of the status line. |
| `sample` | Every 5 s: processor of the whole program, memory, threads, jobs running, drawings per second. |

## What a report looks like

These two pictures come from a **simulated** freeze (a thread that stops working, a window blocked for 2.4 s, a 250,000-point sphere turned and zoomed, one error, one mark), made with the same Settings path Ian will use. The whole text is `sample-report-simulated.txt`.

![What stands out](3-report-what-stands-out.png)

![One solve in the timeline](4-report-solver.png)

## Where it is

`diag.py` (the recorder), `settings.py` (`diag_record`), `settings_dialog.py` (the page), `gpd_app.py` (the mark and the Help entry), `nav.py` (every 3D view), `pm_app.py` and `dev_addons/solid_fea/solid_view.py` (hover picks), `dev_addons/solid_fea/solid_base.py`, `addons_src/simulation/cfd_tab.py`, `addons_src/simulation/physics_tab.py`, `addons_src/parametric/study_tab.py` and `shared/jobs.py` (jobs). Test: `test_diag.py`.

## The detailed watchdog (GEN-16)

Asked for by Ian, Monday 2026-12-21 10:33, after he sent the first real report (`OpenPara_diagnostics_2026-12-21_1023.txt`): "a more detailed diagnostic watchdog ... as little inference as possible". The Word record with the same pictures is `GEN-16-work-record.docx` in this folder.

What the first real report could not say, and what now says it:

| Gap in the first report | Now |
|---|---|
| A stall of 167 s kept only its first 3.4 s (4 looks) | The window thread is looked at 4 times a second for the whole stall (up to 4,000 looks, 30 frames deep) and summed: by the program's own line, by function, by library line, by 10 s |
| "The computer may have been asleep" was a guess (the program used 97 % of one core) | The window thread's own processor time and the whole program's are measured; "asleep" needs both near zero |
| The stall was written only when it ended | "STILL STUCK" lines at 2 s, 10 s, 30 s, then every 30 s |
| Only the last 5 of about 100 C-level dumps were shown | All dumps of the stall are counted by the window thread's innermost line |
| The render processes' work was not counted | Processes the program starts are summed each second: processor, memory, how many |
| Which step of the program was running was inferred from lines of code | `diag.timed` names are open steps; a stall lists them with their share; counters for caches |
| Why it started | The last click, tab, dialog or mark in the 30 s before; double-clicks and right-click menus are now written |

![What stands out, with a long freeze](5-long-freeze-what-stands-out.png)

![The long freeze, measured](6-long-freeze-measured.png)

Both pictures come from `sample-report-long-freeze-simulated.txt`: a click on a menu entry, then the window thread rebuilds a 15-feature part 70 times (real `pm_model` code) while a process burns a core. It is a simulation; no real Update has been recorded yet.

Where the steps are: `pm_model.py` (each feature, each union and cut), `assembly.py`, `asm_sub.py`, `asm_model.py`, `asm_patterns.py`, `navview.py`, `dev_addons/workbench/wb_tab.py`, `addons_src/render/render_studio.py`. `render_core.py` and `render_scene.py` are not touched: they run as a separate process without the program's path, and the recording sees that process only from outside (time, processor, memory).

Limits that stay: inside one OpenCascade call Python can only show the line that made it, so the report gives the call's duration and size and not what it did inside; thread processor time on Windows moves in steps of about 15 ms; the per-thread and disk figures need psutil. Test: `test_diag.py`, section 13.

## Open items

GEN-15: tried only headless on Linux, never on Ian's laptop, never with a real solver freeze.
