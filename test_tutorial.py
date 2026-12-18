"""The Tutorial add-on (addons_src/tutorial): the lessons that ship with it (every file valid, every picture there, every numbered mark inside its picture, the text and
the marks naming the same numbers), what makes a lesson file wrong, the filter and the groups of the list, the bold / italic / mark numbers of a step text, the progress
file (kept, tolerant of a damaged one), the window (list -> lesson -> steps -> finished, the circles, Back / Next / Finish, the saved step, the marks drawn on the
picture, a lesson without a picture, lesson files that cannot be read) and Help > Tutorial... at the top of the Help menu, one window at a time.
python test_tutorial.py"""
import faulthandler
import json
import os
import shutil
import struct
import sys
import tempfile

faulthandler.dump_traceback_later(200, exit=True)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "addons_src", "tutorial"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_NO_UPDATE"] = "1"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
T = tempfile.mkdtemp(prefix="opara_tut_")
FAILS = []


def ok(cond, msg):
    if not cond:
        FAILS.append(msg)
        print("FAIL:", msg)


def png_size(path):
    """(width, height) of a PNG from its header."""
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24]) if head[:8] == b"\x89PNG\r\n\x1a\n" else None


import tutorial_core as tc

# ---------------------------------------------------------------- 1. the lessons that ship with the add-on
lessons, bad = tc.load_lessons()
ok(not bad, f"every shipped lesson file can be used: {bad}")
ok(lessons and "workbench" in [l.id for l in lessons], "the Workbench lesson is there")
ok(len({l.id for l in lessons}) == len(lessons), "lesson ids are unique")
for l in lessons:
    ok(l.description.strip(), f"{l.id}: it has a one-line description for its page")
    ok(l.group in tc.GROUPS, f"{l.id}: its group is one of the groups of the list")
    for i, s in enumerate(l.steps, 1):
        at = f"{l.id} step {i}"
        ok(len(s.text) < 700, f"{at}: the text is short enough to read at a glance ({len(s.text)} characters)")
        if s.image:
            wh = png_size(s.image)
            ok(wh is not None, f"{at}: the picture is a PNG")
            for m in s.marks:
                x0, y0, x1, y1 = tc.mark_bounds(m)
                ok(wh and x0 >= 0 and y0 >= 0 and x1 <= wh[0] and y1 <= wh[1],
                   f"{at}: mark {m.get('n')} with its number lies inside the {wh} picture (it covers {x0:g},{y0:g} to {x1:g},{y1:g})")
img_dir = tc.IMAGE_DIR
used = {s.image_name for l in lessons for s in l.steps if s.image_name}
ok(all(f in used for f in os.listdir(img_dir) if f.endswith(".png")), f"no picture is left unused in lessons/img: {sorted(set(os.listdir(img_dir)) - used)}")

# ---------------------------------------------------------------- 2. what makes a lesson file wrong
LD = os.path.join(T, "lessons")
os.makedirs(os.path.join(LD, "img"))
open(os.path.join(LD, "img", "a.png"), "wb").write(b"x")


def good(**kw):
    d = {"id": "one", "title": "One", "group": "Geometry", "steps": [{"title": "S", "text": "Do it."}]}
    d.update(kw)
    return d


ok(tc.problems_in(good(), LD) == [], "a plain lesson is fine")
ok(tc.problems_in([], LD) and tc.problems_in("x", LD), "a file that is not one lesson is refused")
ok(any("'id'" in p for p in tc.problems_in(good(id=""), LD)), "a missing id is named")
ok(any("may only have" in p for p in tc.problems_in(good(id="Has Space"), LD)), "an id with capitals or spaces is refused")
ok(any("not one of" in p for p in tc.problems_in(good(group="Tools"), LD)), "a group that is not in the list is refused")
ok(any("no steps" in p for p in tc.problems_in(good(steps=[]), LD)), "a lesson without steps is refused")
ok(any("'text'" in p for p in tc.problems_in(good(steps=[{"title": "S", "text": " "}]), LD)), "a step without text is refused")
ok(any("not in lessons/img" in p for p in tc.problems_in(good(steps=[{"title": "S", "text": "t", "image": "no.png"}]), LD)), "a picture that is not there is named")
ok(any("no picture" in p for p in tc.problems_in(good(steps=[{"title": "S", "text": "t {1}", "marks": [{"n": 1, "x": 1, "y": 1}]}]), LD)), "marks need a picture")
st = {"title": "S", "text": "a {1} b {2}", "image": "a.png", "marks": [{"n": 1, "x": 1, "y": 1}, {"n": 2, "rect": [1, 2, 3, 4]}]}
ok(tc.problems_in(good(steps=[st]), LD) == [], "a point mark and a rectangle mark are fine")
ok(any("same number" in p for p in tc.problems_in(good(steps=[dict(st, text="{1}", marks=[{"n": 1, "x": 1, "y": 1}, {"n": 1, "x": 2, "y": 2}])]), LD)), "two marks with one number are refused")
ok(any("no mark 3" in p for p in tc.problems_in(good(steps=[dict(st, text="a {1} {2} {3}")]), LD)), "a number in the text without a mark is named")
ok(any("does not name it" in p for p in tc.problems_in(good(steps=[dict(st, text="a {1}")]), LD)), "a mark the text does not name is named")
ok(any("needs a number" in p for p in tc.problems_in(good(steps=[dict(st, marks=[{"n": 1}, {"n": 2, "rect": [1, 2, 3]}], text="{1}{2}")]), LD)), "a mark without a place or with a short rect is refused")

# load_lessons: a broken file never stops the others; the order is group, order, title
def put(name, d):
    json.dump(d, open(os.path.join(LD, name), "w"))


put("b.json", good(id="b", title="Banana", group="Analysis Systems", order=1))
put("a.json", good(id="a", title="Apple", group="Analysis Systems", order=1))
put("c.json", good(id="c", title="Cherry", group="Start here", order=5))
put("d.json", good(id="d", title="Date", group="Start here", order=2))
put("dup.json", good(id="a", title="Apple again", group="Geometry"))
put("bad.json", {"id": "bad"})
open(os.path.join(LD, "broken.json"), "w").write("{ not json")
open(os.path.join(LD, "notes.txt"), "w").write("ignored")
ls, bad = tc.load_lessons(LD)
ok([l.id for l in ls] == ["d", "c", "a", "b"], f"order: group, then order, then title: {[l.id for l in ls]}")
ok(len(bad) == 3 and any("used by another lesson" in b for b in bad) and any("bad.json" in b for b in bad) and any("broken.json" in b and "cannot be read" in b for b in bad), f"the three unusable files are reported: {bad}")
ok(tc.load_lessons(os.path.join(T, "nowhere")) == ([], []), "a missing folder is no lessons, not an error")

# ---------------------------------------------------------------- 3. the planned list: 19 lessons in the groups of the Toolbox
PLAN = [("Start here", ["Getting around", "The Workbench", "Your first part", "Your first assembly"]),
        ("Geometry", ["Part", "Assembly", "2D Assembly"]),
        ("Analysis Systems", ["3D Static Structural", "3D Thermal", "3D Fluid Flow", "2D Static Structural", "2D Thermal", "2D Fluid Flow", "1D Beam / Truss", "Coupled Physics"]),
        ("Design Exploration", ["Parametric Study"]),
        ("Component Tools", ["Truss Generator", "Fencing Generator", "Chain Generator"])]
plan = []
n = 0
for g, titles in reversed(PLAN):                                  # made in the wrong order on purpose
    for k, t in reversed(list(enumerate(titles))):
        n += 1
        plan.append(tc.Lesson(good(id=f"p{n}", title=t, group=g, order=k + 1), LD))
ok(len(plan) == 19, "the planned list has 19 lessons")
ok([(g, [l.title for l in ls_]) for g, ls_ in tc.grouped(sorted(plan, key=lambda l: (tc.GROUPS.index(l.group), l.order)))] == PLAN, "the list follows the Toolbox: groups in order, lessons in order")
ok(tc.GROUPS == tuple(g for g, _t in PLAN), "the groups are the five of the Workbench Toolbox, with 'Start here' first")

# ---------------------------------------------------------------- 4. the filter
by = {l.title: l for l in plan}
ok(tc.matches(by["3D Thermal"], "thermal") and tc.matches(by["3D Thermal"], "3d thermal") and not tc.matches(by["3D Thermal"], "fluid"), "the filter finds a title, every word of it")
ok(tc.matches(by["3D Thermal"], "analysis") and tc.matches(by["3D Thermal"], "ANALYSIS thermal"), "the filter also finds the name of the group, in any case")
ok([g for g, _l in tc.grouped(plan, "chain")] == ["Component Tools"] and [l.title for l in tc.grouped(plan, "chain")[0][1]] == ["Chain Generator"], "a filter leaves only the groups that have a match")
ok(tc.grouped(plan, "zzz") == [] and len(tc.grouped(plan, "  ")) == 5, "no match = no groups; blanks = everything")
plan_sorted = sorted(plan, key=lambda l: (tc.GROUPS.index(l.group), l.order))
ok([l.title for l in tc.grouped(plan_sorted, "geometry")[0][1]] == ["Part", "Assembly", "2D Assembly"], "the name of a group lists its lessons")

# ---------------------------------------------------------------- 5. the text of a step
ok(tc.rich("Drag **Part** {1} on <the> *page* & go") == "Drag <b>Part</b> <b style='color:" + tc.MARK_COLOR + "'>(1)</b> on &lt;the&gt; <i>page</i> &amp; go", tc.rich("Drag **Part** {1} on <the> *page* & go"))
ok(tc.rich("2 * 3 and 4 * 5") == "2 * 3 and 4 * 5", "a lone star is just a star")
ok("<script>" not in tc.rich("<script>x</script>"), "nothing in a text is HTML")
ok(tc.mark_numbers("a {1} b {12} c {1}") == [1, 12, 1], "the numbers a text names")

# ---------------------------------------------------------------- 6. the progress file
pf = os.path.join(T, "progress", "tutorial.json")
pr = tc.Progress(pf)
ok(pr.step("x") == 0 and not pr.done("x"), "nothing is known about a lesson never opened")
pr.set_step("x", 3)
ok(tc.Progress(pf).step("x") == 3 and tc.Progress(pf).step("x", 2) == 1, "the step is kept in the file and cannot go past the last step")
pr.finish("x")
p2 = tc.Progress(pf)
ok(p2.done("x") and p2.step("x") == 0, "Finish marks the lesson done and the next visit starts at step 1")
ok(p2.finished(plan[:1] + [tc.Lesson(good(id="x"), LD)]) == 1, "finished() counts the lessons done")
p2.set_step("y", 2)
p2.reset("y")
ok("y" not in tc.Progress(pf).data and tc.Progress(pf).done("x"), "reset of one lesson leaves the others")
p2.reset()
ok(tc.Progress(pf).data == {}, "reset of all")
for text in ("", "{ not json", "[1, 2]", '{"lessons": 5}', '{"lessons": {"a": {"step": "two"}, "b": 7, "c": {"step": -4, "done": 1}}}'):
    open(pf, "w").write(text)
    q = tc.Progress(pf)
    ok(q.step("c") == 0 and q.step("a") == 0 and q.step("zz") == 0, f"a damaged file ({text[:20]!r}) is no reason to stop")
ok(os.path.isfile(pf) and not os.path.exists(pf + ".tmp"), "the progress file is written whole (no leftover .tmp)")
blocked = tc.Progress(os.path.join(T, "tutorial.json", "x.json"))               # a place that cannot be written (a file is in the way)
open(os.path.join(T, "tutorial.json"), "w").write("")
blocked.data = {"a": {"step": 1, "done": False}}
ok(blocked.save() is False, "a place that cannot be written is reported by save(), not raised")
default = tc.Progress()
ok(default.file() == os.path.join(UD, "tutorial.json"), "without a path the file is in the user's data folder")

# ---------------------------------------------------------------- 7. the window
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication, QPushButton

app = QApplication([])
import tutorial_window as tw


def settle():
    for _ in range(3):
        app.processEvents()


# a picture with a known white background and lessons that use it
WD = os.path.join(T, "win")
os.makedirs(os.path.join(WD, "img"))
im = QImage(240, 120, QImage.Format.Format_RGB32)
im.fill(QColor("white"))
im.save(os.path.join(WD, "img", "white.png"))
big = QImage(1040, 100, QImage.Format.Format_RGB32)
big.fill(QColor("white"))
big.save(os.path.join(WD, "img", "wide.png"))


def wl(lid, title, group, order, steps, **kw):
    d = dict({"id": lid, "title": title, "group": group, "order": order, "description": f"About {title}.", "steps": steps}, **kw)
    json.dump(d, open(os.path.join(WD, lid + ".json"), "w"))


wl("alpha", "Alpha", "Start here", 1, [{"title": "First", "text": "Open **it** {1}", "image": "white.png", "marks": [{"n": 1, "x": 100, "y": 60}]},
                                       {"title": "Second", "text": "Then this."},
                                       {"title": "Third", "text": "A box {1} on a wide picture", "image": "wide.png", "marks": [{"n": 1, "rect": [100, 20, 200, 30]}]}])
wl("beta", "Beta", "Geometry", 1, [{"title": "Only", "text": "One step."}])
wl("gamma", "Gamma", "Analysis Systems", 1, [{"title": "A", "text": "a"}, {"title": "B", "text": "b"}])
open(os.path.join(WD, "broken.json"), "w").write("[")
lessons_w, problems_w = tc.load_lessons(WD)
ok(len(lessons_w) == 3 and len(problems_w) == 1, "three lessons and one unusable file in the test folder")

PF = os.path.join(T, "win_progress.json")
w = tw.TutorialWindow(lessons=lessons_w, progress=tc.Progress(PF))
w.load_problems = problems_w
w.show_list()
w.show()
settle()
ok(w.windowTitle().endswith("Tutorial"), f"the window is named for the program: {w.windowTitle()!r}")
ok(w.page() == "list" and w.titles_in_list() == [("Start here", ["Alpha"]), ("Geometry", ["Beta"]), ("Analysis Systems", ["Gamma"])], f"the list: {w.titles_in_list()}")
ok(w.list_note.isVisibleTo(w) and "1 lesson file could not be used" in w.list_note.text() and "broken.json" in w.list_note.text(), "an unusable lesson file is said on the list")
ok(w.tree.currentItem() is w.rows["alpha"], "the first lesson is selected")
ok(w.tree.topLevelItem(0).isFirstColumnSpanned() and not (w.tree.topLevelItem(0).flags() & Qt.ItemFlag.ItemIsSelectable), "a group row spans the list and cannot be selected")

# filter
w.filter.setText("gam")
ok(w.titles_in_list() == [("Analysis Systems", ["Gamma"])], "typing in the filter narrows the list")
w.filter.setText("nothing like this")
ok(w.titles_in_list() == [] and "No lesson matches" in w.list_note.text(), "no match is said")
w.filter.setText("")
ok(len(w.titles_in_list()) == 3, "clearing the filter brings every lesson back")

# open a lesson
w.tree.itemActivated.emit(w.rows["alpha"], 0)
ok(w.page() == "lesson" and w.l_title.text() == "Alpha" and w.l_desc.text() == "About Alpha." and w.start_btn.text().startswith("Start"), "double-click / Enter on a lesson opens its page")
ok(all(t in w.l_steps.text() for t in ("First", "Second", "Third")), "the page lists the steps")
ok("Alpha" in w.windowTitle(), "the window title names the lesson")
w.tree.itemActivated.emit(w.tree.topLevelItem(0), 0)                            # a group row does nothing (it is not a lesson)
ok(w.page() == "lesson", "activating a group row opens nothing")


def back_link():
    return next(b for b in w.stack.currentWidget().findChildren(QPushButton) if "All lessons" in b.text())


back_link().click()
ok(w.page() == "list" and w.tree.currentItem() is w.rows["alpha"], "'All lessons' goes back to the list with that lesson selected")
w.open_lesson("alpha")
w.start_btn.click()
ok(w.page() == "step" and w.step_index == 0 and w.s_title.text() == "First" and w.s_lesson.text() == "Alpha", "Start opens step 1")
ok(len(w.dots) == 3 and [d.text() for d in w.dots] == ["\u25cf", "\u25cb", "\u25cb"], f"one circle per step, filled up to the current one: {[d.text() for d in w.dots]}")
ok(not w.back_btn.isEnabled() and w.next_btn.text().startswith("Next"), "no Back on step 1; Next")
ok("<b>it</b>" in w.s_text.text() and "(1)" in w.s_text.text(), "the text shows bold and the number of the mark")
ok(w.s_pic.isVisibleTo(w) and w.s_pic.pixmap() is not None and w.s_pic.pixmap().width() == 240, "the picture is shown at its own size when it is narrow")

# the marks are really drawn on the picture: the ring of (100, 60), radius 12, is orange where the plain picture is white
shown = w.s_pic.pixmap().toImage()
c = shown.pixelColor(112, 60)
mc = QColor(tc.MARK_COLOR)
ok(abs(c.red() - mc.red()) < 40 and abs(c.green() - mc.green()) < 40 and abs(c.blue() - mc.blue()) < 60, f"the ring is drawn in the colour of the marks: {c.name()} (want {mc.name()})")
ok(shown.pixelColor(30, 100).name() == "#ffffff" and shown.pixelColor(100, 60).name() == "#ffffff", "the rest of the picture is untouched, the inside of the ring too")
bx, by = 100 + 12 + 8, 60 - 12 - 5
ok(shown.pixelColor(bx, by - 8).name() != "#ffffff" and shown.pixelColor(bx, by + 8).name() != "#ffffff", "the number badge is drawn touching the ring")
plain = QImage(os.path.join(WD, "img", "white.png"))
ok(plain.pixelColor(112, 60).name() == "#ffffff", "the picture file itself is not changed")

# a click on a circle, Next, Back, the saved place
w.dots[2].click()
ok(w.step_index == 2 and w.s_title.text() == "Third" and w.next_btn.text() == "Finish" and w.back_btn.isEnabled(), "a circle goes to its step; the last step says Finish")
ok([d.text() for d in w.dots] == ["\u25cf"] * 3, "all the circles are filled on the last step")
ok(tc.Progress(PF).step("alpha") == 2, "the step reached is written to the progress file at once")
pm = w.s_pic.pixmap()
ok(pm.width() == 520 and pm.height() == 50, f"a picture wider than the window's column is scaled to 520 wide ({pm.width()}x{pm.height()})")
w.prev_step()
ok(w.step_index == 1 and w.s_title.text() == "Second", "Back goes one step back")
ok(not w.s_pic.isVisibleTo(w) and w.s_pic.pixmap() is None or w.s_pic.pixmap().isNull(), "a step without a picture shows none (and not the last one's)")
w.back_btn.click()
w.back_btn.click()
ok(w.step_index == 0, "Back at step 1 does nothing")
w._right()
ok(w.step_index == 1, "the Right key is Next")
w._left()
ok(w.step_index == 0, "the Left key is Back")
w.next_btn.click()
w.next_btn.click()
ok(w.step_index == 2, "Next, Next")

# close and open again: Continue at the saved step
back_link().click()
w2 = tw.TutorialWindow(lessons=lessons_w, progress=tc.Progress(PF))
w2.open_lesson("alpha")
ok(w2.start_btn.text().startswith("Continue"), "a lesson left half way says Continue")
w2.start_lesson()
ok(w2.step_index == 2, "Continue opens the step you left")
w2.close()
w2.deleteLater()

# Finish
w.start_lesson()
ok(w.step_index == 2, "the first window, too, comes back to the step it left")
w.next_btn.click()
ok(w.page() == "list" and w.tree.currentItem() is w.rows["alpha"], "Finish goes back to the list")
ok(w.rows["alpha"].text(1) == "\u2713" and w.rows["beta"].text(1) == "", "a finished lesson has a check mark in the list, the others none")
ok(tc.Progress(PF).done("alpha") and tc.Progress(PF).step("alpha") == 0, "Finish is written to the progress file")
w.open_lesson("alpha")
ok(w.start_btn.text().startswith("Start"), "a finished lesson starts again from step 1")
w._right()
ok(w.page() == "lesson", "the arrow keys do nothing outside the steps")
back_link().click()

# a one-step lesson: Finish at once, no Back; a lesson that does not exist
w.open_lesson("beta")
w.start_lesson()
ok(w.next_btn.text() == "Finish" and not w.back_btn.isEnabled() and len(w.dots) == 1, "a lesson of one step: Finish, no Back, one circle")
w.next_btn.click()
ok(w.rows["beta"].text(1) == "\u2713", "it is finished")
ok(w.open_lesson("nope") is False and w.page() == "list", "a lesson that does not exist opens nothing")

# the picture of a step is missing after all (the file was removed): the step still shows
os.remove(os.path.join(WD, "img", "white.png"))
w.open_lesson("alpha")
w.go_step(0)
ok(w.page() == "step" and not w.s_pic.isVisibleTo(w) and "Open" in w.s_text.text(), "a picture that is gone leaves the step readable")

# empty and unreadable
we = tw.TutorialWindow(lessons=[], progress=tc.Progress(os.path.join(T, "e.json")))
ok("no lessons" in we.list_note.text() and we.titles_in_list() == [], "no lessons at all is said, not an empty window")
we.close()
we.deleteLater()
w.close()
w.deleteLater()

# the draw function on its own
pmx = tw.draw_marks(__import__("PyQt6.QtGui", fromlist=["QPixmap"]).QPixmap(im), [{"n": 3, "rect": [20, 40, 100, 30]}])
ci = pmx.toImage()
ok(ci.pixelColor(20, 55).name() != "#ffffff" and ci.pixelColor(70, 55).name() == "#ffffff", "a rectangle mark outlines the box and leaves its inside")
ok(tw.render_picture(os.path.join(T, "nothing.png"), []) is None and tw.render_picture(None, []) is None, "no picture, no pixmap")

# ---------------------------------------------------------------- 8. Help > Tutorial... in the program
DEV = tempfile.mkdtemp(prefix="opara_dev_")
shutil.copytree(os.path.join(HERE, "addons_src", "tutorial"), os.path.join(DEV, "tutorial"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
open(os.path.join(UD, "addons.json"), "w").write(json.dumps({"removed": ["partgen", "truss", "fence", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor", "remote", "gimble_link", "autotune", "slicer", "chain"]}))
import addons
import ext
addons.startup()
addons.register_extensions(ext)
ok(not addons.load_errors().get("tutorial"), f"the add-on loads: {addons.load_errors().get('tutorial')}")
ok([c["text"] for c in ext.commands("help.top")] == ["Tutorial..."], "the add-on puts one command at the top of Help")
import gpd_app
shell = gpd_app.AppShell()


def help_actions():
    m = next(a.menu() for a in shell.menuBar().actions() if a.text().replace("&", "") == "Help")
    return m.actions()


ha = help_actions()
ok(ha[0].text() == "Tutorial..." and ha[1].isSeparator() and ha[2].text() == "Check for updates...", f"Help starts with Tutorial..., a line, then the program's own entries: {[a.text() or '-' for a in ha[:4]]}")
ok(ha[0].statusTip().startswith("Lessons"), "the command has its one-line tip")
tut_ext = sys.modules["tutorial_ext"]
ha[0].trigger()
settle()
first = tut_ext._WIN
ok(first is not None and first.isVisible() and first.page() == "list", "Help > Tutorial... shows the window on the list")
ok("workbench" in first.rows, "the shipped Workbench lesson is in it")
first.open_lesson("workbench")
ha[0].trigger()
ok(tut_ext._WIN is first and first.page() == "lesson", "choosing it again brings the same window forward, as it was")
first.close()
app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
settle()
ok(tut_ext._WIN is None, "a closed window is forgotten")
ha[0].trigger()
settle()
ok(tut_ext._WIN is not None and tut_ext._WIN is not first and tut_ext._WIN.isVisible(), "the next Help > Tutorial... opens a new one")
tut_ext._WIN.close()
app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

# without the add-on nothing is added: the first entry of Help is the program's own, and there is no line above it
ext.COMMANDS.pop("help.top", None)
shell.build_menus()
ha = help_actions()
ok(ha[0].text() == "Check for updates..." and not any(a.text() == "Tutorial..." for a in ha), f"without the add-on Help is as it was: {[a.text() or '-' for a in ha[:3]]}")
ok(ha[0].text() != "" and not ha[0].isSeparator(), "no line at the top of Help")
try:
    ext.add_command("help.top", "x", lambda s: None)
    ok("help.top" in ext.PLACES, "help.top is a place")
finally:
    ext.COMMANDS.pop("help.top", None)

# ---------------------------------------------------------------- 9. what the add-on is
mani = json.load(open(os.path.join(HERE, "addons_src", "tutorial", "addon.json")))
ok(mani["id"] == "tutorial" and mani["extension"] == "tutorial_ext" and mani.get("requires") == [] and not mani.get("tabs"), "a command add-on: no tab, no requirement")
ok(mani["description"] == addons.CATALOG["tutorial"]["description"] and "tutorial" in addons.NOT_RELEASED, "its catalog text is its manifest text, and a release does not carry it")

shutil.rmtree(T, ignore_errors=True)
shutil.rmtree(UD, ignore_errors=True)
shutil.rmtree(DEV, ignore_errors=True)
print("\nFAILED: " + str(len(FAILS)) + "\n  " + "\n  ".join(FAILS) if FAILS else "\nall ok")
print("OK tutorial" if not FAILS else "FAIL tutorial")
sys.stdout.flush()
os._exit(1 if FAILS else 0)
