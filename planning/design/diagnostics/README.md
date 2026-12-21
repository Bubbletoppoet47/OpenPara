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

## Open items

GEN-15: tried only headless on Linux, never on Ian's laptop, never with a real solver freeze.
