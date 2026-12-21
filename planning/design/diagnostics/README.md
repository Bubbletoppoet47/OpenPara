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

## How fast the program answers (GEN-17)

Asked for by Ian, Monday 2026-12-21 15:20: "update the test so that it also checks latency. This way we can see what code/actions are causing lagging. This would help to improve user experience", and confirmed at 15:22 that it belongs in the diagnostic assessment (the recording and its report, and also the tests). The Word record with the same pictures is `GEN-17-work-record.docx` in this folder.

A long freeze is only part of what a person feels. A wheel step of 0.1 s, a button that answers in 0.15 s or a tab that opens in 0.4 s is no long freeze (below 0.2 s it is not even a stall), but the program feels slow. So every input is timed:

- The clock starts when an input reaches a widget: a mouse press (named by the button's text), a move (hover, or drag with a button held), a wheel step, a key (named "typing in a field", never by its letters), a menu entry, a tab being opened. Two inputs before one answer are one wait, named after the stronger one (a click over a hover).
- It stops when the window's event loop is idle again (`aboutToBlock`): the handler, the events queued behind it and the redrawing are done.
- While an input waits, the watcher looks at the window thread every 20 ms, so a slow answer names the program's own line, its functions, the library line under it and the timed steps that were open.
- Per action the recording keeps the count, the typical time, the 95 % time, the worst time, how many were over the limit and the function it was mostly slow in. Limits: hover and drag 50 ms, wheel 80 ms, click and key 100 ms, opening a tab 0.5 s, a menu entry or a command 1 s. The feel is smooth (never over), mostly smooth (the usual answer within), noticeable (up to 3 times over) or laggy.
- A scripted action (a test, a timer, a command the program runs itself) is timed the same way with `with diag.action("name"):`.
- Written while it happens: a `lag` entry for an answer of 0.15 s or more, with the code it was in. In the report: a line "Answers to inputs" in WHAT STANDS OUT, and the section HOW FAST THE PROGRAM ANSWERED (slow actions with their code, then the quick ones).

![Answers to inputs in What stands out](7-latency-what-stands-out.png)

![How fast the program answered](8-latency-table.png)

Both pictures come from `sample-report-latency-simulated.txt`: a window with a button, a menu entry and a wheel step that rebuild a 10-feature part (real `pm_model` code), a few quick buttons, 40 hovers and three tab clicks. It is a simulation; no real session has been recorded yet.

Tests: `test_diag.py`, section 14 (quick and slow clicks, hover, slow wheel, menu entry, tab, typing without its letters, `diag.action`, one wait for a hover and a click, the report section, nothing counted when off, a new recording starts empty). The waits in it use a real `QEventLoop`, because `QTest.qWait` and `processEvents` never reach the idle point. Cost on the cloud machine: a mouse move through the filter takes 4.7 microseconds longer with the recording on; an event-loop pass 2 microseconds.

Limits that stay: the time is measured inside the program (the short time an input waits in the operating system before Qt sees it is not in it); inside one library call the look cannot name code, only the time; the limits are first guesses, to be tightened after the first real numbers from Ian's laptop; a programmatic tab change starts its clock only when the tab-changed signal reaches the recording; nothing has run on Windows. Not done yet: a scripted scenario test that drives the real program (tab switches, part edit, assembly drag, the Workbench update) and fails on a gross over-budget; it needs his laptop's numbers first.

## Open items

GEN-15: tried only headless on Linux, never on Ian's laptop, never with a real solver freeze.
