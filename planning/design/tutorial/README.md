# Design: the Tutorial add-on (lessons in a window of their own)

Asked for by Ian, Fri 2026-12-18 14:04: "make a tutorial. This would be in program as an addon but not a node. You would be able to access it in the help dropdown." His first answers: a panel beside the work, text and pictures only (no recorded video), all four kinds of lesson, and "It would be best if it was a separate page (ideally a new window) that had you could navigate."

Then, with mock-ups in between:

- 14:08 "I plan on putting every node in this program, so the tile options take up a lot of space. Any other ideas?" -> a **list**, not tiles. 14:11 "I like B more."
- 14:18 "In general your design choices are very hand-holdy. Please simplify it." and "remove the bottom progress bar" (keep the circles); "The tutorial should still do a good job at explaining things but you are redundant". So: say each thing once, show each piece of information in one place, still explain (what to do and why).
- 15:18 on the numbered marks: "I think that proximity would be fine" -> a number touches the thing it names, no leader line.
- 15:53 the lessons: the four starter lessons, then the Toolbox's own groups, but of the component tools only the Truss, Fencing and Chain Generators ("Everything else, let's just leave out"); "go ahead and start mocking up the guy. Create the tests. And then we'll talk about pushing it to dev." At 16:09 he asked for the full test run here, then a push to `dev`.

## What it is

`addons_src/tutorial`, id `tutorial`, not a node and not a tab: it adds one command, **Help > Tutorial...**, first in the Help menu, above *Check for updates...* with a line under it (`ext.add_command("help.top", ...)`). It is in `addons.NOT_RELEASED`, so only the Playground in Full dev mode offers it.

| Page | What is on it |
|---|---|
| List (`2-lesson-list.png`) | a filter box; the lessons under the five groups of the Workbench Toolbox (*Start here*, *Geometry*, *Analysis Systems*, *Design Exploration*, *Component Tools*); a check mark for a finished lesson. Enter or double-click opens a lesson. |
| Lesson (`3-lesson-page.png`) | title, one line, the numbered list of steps, one **Start** (or **Continue** when a step was saved) button. |
| Step (`4-step-add-blocks.png`, `5-step-read-marks.png`) | *All lessons* and the lesson's name; one row of clickable circles (filled up to the step you are on); the title; the text; the picture with its numbered marks; Back and Next (Finish on the last step). Left and Right keys. |

Nothing else is on the step page: no bar, no tip box, no "you stopped here", no finished page. Finish returns to the list with the lesson checked.

The window is a normal top-level window, so it can sit beside the program. One at a time: choosing the command again brings the open one forward; closing it deletes it.

## A lesson is a file

`addons_src/tutorial/lessons/<id>.json`:

```json
{"id": "workbench", "title": "The Workbench", "group": "Start here", "order": 2, "description": "One line.",
 "steps": [{"title": "Add the blocks",
            "text": "Drag **Part** {1} from Geometry ...",
            "image": "workbench_toolbox.png",
            "marks": [{"n": 1, "rect": [38, 241, 180, 22]}, {"n": 2, "x": 223, "y": 94}]}]}
```

- `text`: `**bold**`, `*italic*`, and `{n}` where the picture's mark `n` is named (shown as an orange number). Nothing else is HTML.
- `marks`: picture pixels. `{"n", "x", "y"}` is a ring with its number at the upper right (`r`, `dx`, `dy` change that); `{"n", "rect": [x, y, w, h]}` is a box with its number at the right end. The marks are drawn onto the picture when the step is shown; the PNG is never changed.
- A file with a mistake is skipped and the list says how many could not be used; `test_tutorial.py` fails on any shipped file that is wrong, including a mark whose number would fall outside its picture.
- Unwritten lessons are not listed.

Pictures are real screenshots of the program: `tools/tutorial_pictures.py` builds the Workbench in a temporary folder and crops the Toolbox, the two blocks, the wired blocks and the top bar. Where a lesson needs a picture of a 3D view the cloud machine cannot draw one (no OpenGL); see TUT-3 in `planning/ISSUES.md`.

Progress (the step reached in each lesson, which lessons are finished) is `tutorial.json` in the user's data folder.

## Not decided / not done

See TUT-2 to TUT-5 in `planning/ISSUES.md`: the other 18 lessons, pictures of 3D views, a look on Windows, and whether the window should open at the step you left instead of on the list.
