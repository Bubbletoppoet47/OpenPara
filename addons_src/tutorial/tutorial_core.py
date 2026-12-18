"""tutorial_core.py - the Tutorial's lessons and the place you reached in each.  No window in it.

A LESSON is one file, lessons/<id>.json:

    {"id": "workbench", "title": "The Workbench", "group": "Start here", "order": 2,
     "description": "one line that says what the lesson is about",
     "steps": [{"title": "Add the blocks",
                "text": "Drag **Part** {1} onto the schematic.   (**bold**, *italic*, {1} = the mark numbered 1 on the picture)",
                "image": "toolbox.png",                                   (optional: a picture in lessons/img/, a real screenshot of the program)
                "marks": [{"n": 1, "x": 120, "y": 60}, {"n": 2, "rect": [10, 20, 90, 24]}]}]}      (optional: numbered marks drawn ON the picture when it is shown)

A mark is data, not part of the picture: a picture can be taken again from the program without drawing the marks again.  {"n", "x", "y"} puts a ring on a point with its number
touching it; {"n", "rect": [x, y, w, h]} outlines a box with its number at the right end.  Every mark is named in the text of its step as {n}, and every {n} in the text has its mark.

The group of a lesson is one of GROUPS (the same names as the Workbench's Toolbox, plus "Start here"); lessons are listed in that order and then by "order".  The list is the files in lessons/:
a lesson that is not written is not listed.  A file that cannot be read is skipped and reported (load_lessons gives the problems), it never stops the others.

PROGRESS is kept in the user's data folder (tutorial.json): for each lesson the step you stopped at and whether you finished it.  Nothing else is remembered."""
import html
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
LESSON_DIR = os.path.join(HERE, "lessons")
IMAGE_DIR = os.path.join(LESSON_DIR, "img")
PROGRESS_FILE = "tutorial.json"

GROUPS = ("Start here", "Geometry", "Analysis Systems", "Design Exploration", "Component Tools")
GROUP_COLOR = {"Start here": "#5e6877", "Geometry": "#0b7a70", "Analysis Systems": "#6a3fb8", "Design Exploration": "#2a62d4", "Component Tools": "#2a7a4f"}
MARK_COLOR = "#c27a00"
RING_R, BADGE_R = 12, 11                  # the ring of a point mark, the round number badge (picture pixels)
ID_RE = re.compile(r"^[a-z0-9_]+$")


class Step:
    def __init__(self, d, folder):
        self.title = d.get("title", "")
        self.text = d.get("text", "")
        self.image_name = d.get("image") or None
        self.image = os.path.join(folder, "img", self.image_name) if self.image_name else None
        self.marks = list(d.get("marks") or [])


class Lesson:
    def __init__(self, d, folder=LESSON_DIR):
        self.id = d["id"]
        self.title = d["title"]
        self.group = d["group"]
        self.order = d.get("order", 0)
        self.description = d.get("description", "")
        self.steps = [Step(s, folder) for s in d["steps"]]

    def __repr__(self):
        return f"<Lesson {self.id}: {len(self.steps)} steps>"


def mark_numbers(text):
    """The numbers named as {n} in a text."""
    return [int(n) for n in re.findall(r"\{(\d+)\}", text)]


def mark_geometry(m):
    """Where a mark is drawn, in picture pixels: ("rect", x, y, w, h, badge x, badge y) or ("ring", x, y, r, badge x, badge y).  Its number touches it:
    at the right end of a rectangle, at the upper right of a ring (dx, dy, r in the mark change that)."""
    if "rect" in m:
        x, y, w, h = m["rect"]
        return ("rect", x, y, w, h, x + w + BADGE_R + 2 + m.get("dx", 0), y + h / 2 + m.get("dy", 0))
    r = m.get("r", RING_R)
    return ("ring", m["x"], m["y"], r, m["x"] + m.get("dx", r + 8), m["y"] + m.get("dy", -(r + 5)))


def mark_bounds(m):
    """The box (x0, y0, x1, y1) a mark covers with its number - all of it must lie inside the picture."""
    g = mark_geometry(m)
    if g[0] == "rect":
        _k, x, y, w, h, bx, by = g
        x0, y0, x1, y1 = x, y, x + w, y + h
    else:
        _k, x, y, r, bx, by = g
        x0, y0, x1, y1 = x - r, y - r, x + r, y + r
    return (min(x0, bx - BADGE_R), min(y0, by - BADGE_R), max(x1, bx + BADGE_R), max(y1, by + BADGE_R))


def problems_in(d, folder=LESSON_DIR):
    """What is wrong with the data of a lesson, in words (an empty list = fine)."""
    out = []
    if not isinstance(d, dict):
        return ["the file does not hold one lesson"]
    for k in ("id", "title", "group"):
        if not isinstance(d.get(k), str) or not d.get(k).strip():
            out.append(f"'{k}' is missing")
    if isinstance(d.get("id"), str) and not ID_RE.match(d["id"]):
        out.append(f"the id '{d['id']}' may only have a-z, 0-9 and _")
    if d.get("group") not in GROUPS:
        out.append(f"the group '{d.get('group')}' is not one of: {', '.join(GROUPS)}")
    steps = d.get("steps")
    if not isinstance(steps, list) or not steps:
        out.append("the lesson has no steps")
        return out
    for i, s in enumerate(steps, 1):
        at = f"step {i}"
        if not isinstance(s, dict):
            out.append(f"{at} is not a step")
            continue
        for k in ("title", "text"):
            if not isinstance(s.get(k), str) or not s.get(k).strip():
                out.append(f"{at}: '{k}' is missing")
        img = s.get("image")
        if img and not os.path.isfile(os.path.join(folder, "img", img)):
            out.append(f"{at}: the picture '{img}' is not in lessons/img")
        marks = s.get("marks") or []
        if marks and not img:
            out.append(f"{at}: it has marks but no picture")
        have = []
        for m in marks:
            n = m.get("n") if isinstance(m, dict) else None
            ok = isinstance(n, int) and n >= 1 and (("rect" in m and isinstance(m["rect"], list) and len(m["rect"]) == 4) or ("x" in m and "y" in m))
            if not ok:
                out.append(f"{at}: a mark needs a number n and either x and y or a rect of four numbers")
                continue
            have.append(n)
        if len(set(have)) != len(have):
            out.append(f"{at}: two marks have the same number")
        named = mark_numbers(s.get("text") or "")
        for n in sorted(set(named) - set(have)):
            out.append(f"{at}: the text says {{{n}}} but the picture has no mark {n}")
        for n in sorted(set(have) - set(named)):
            out.append(f"{at}: mark {n} is on the picture but the text does not name it as {{{n}}}")
    return out


def load_lessons(folder=None):
    """-> (lessons in the order of the list, [what could not be read]).  A broken file is skipped, never fatal."""
    folder = folder or LESSON_DIR
    lessons, bad, seen = [], [], set()
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not name.endswith(".json"):
            continue
        try:
            d = json.load(open(os.path.join(folder, name), encoding="utf-8"))
        except (OSError, ValueError) as ex:
            bad.append(f"{name}: cannot be read ({ex})")
            continue
        errs = problems_in(d, folder)
        if not errs and d["id"] in seen:
            errs = [f"the id '{d['id']}' is used by another lesson"]
        if errs:
            bad.append(f"{name}: " + "; ".join(errs))
            continue
        seen.add(d["id"])
        lessons.append(Lesson(d, folder))
    lessons.sort(key=lambda l: (GROUPS.index(l.group), l.order, l.title.lower()))
    return lessons, bad


def matches(lesson, text):
    """Does the filter text find the lesson (its title, or the name of its group)?  Every word of the text must be in one of them."""
    words = [w for w in (text or "").lower().split() if w]
    hay = (lesson.title + " " + lesson.group).lower()
    return all(w in hay for w in words)


def grouped(lessons, text=""):
    """[(group, [lessons that match])] in the order of GROUPS, without the groups that have none."""
    out = []
    for g in GROUPS:
        ls = [l for l in lessons if l.group == g and matches(l, text)]
        if ls:
            out.append((g, ls))
    return out


def rich(text):
    """The text of a step as the little HTML the window shows: **bold**, *italic*, and {n} as the number of the mark, in the colour of the marks.  Nothing else in it is HTML."""
    t = html.escape(text, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", t)
    t = re.sub(r"\{(\d+)\}", lambda m: f"<b style='color:{MARK_COLOR}'>({m.group(1)})</b>", t)
    return t


class Progress:
    """Where you are in each lesson: {lesson id: {"step": index of the step you stopped at, "done": finished once}}.  Kept in tutorial.json in the user's data folder."""

    def __init__(self, path=None):
        self.path = path
        self.data = {}
        self.load()

    def file(self):
        if self.path:
            return self.path
        import paths
        return os.path.join(paths.user_dir(), PROGRESS_FILE)

    def load(self):
        self.data = {}
        try:
            d = json.load(open(self.file(), encoding="utf-8"))
            for k, v in (d.get("lessons") or {}).items():
                if isinstance(v, dict):
                    self.data[str(k)] = {"step": max(0, int(v.get("step", 0))), "done": bool(v.get("done", False))}
        except (OSError, ValueError, TypeError, AttributeError):
            self.data = {}                                   # no file yet, or one that cannot be read: start again, never stop

    def save(self):
        try:
            p = self.file()
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"lessons": self.data}, f, indent=1)
            os.replace(tmp, p)
            return True
        except OSError:
            return False                                      # the place is kept for this session only

    def step(self, lid, count=None):
        n = self.data.get(lid, {}).get("step", 0)
        return min(n, count - 1) if count else n

    def done(self, lid):
        return self.data.get(lid, {}).get("done", False)

    def set_step(self, lid, i):
        e = self.data.setdefault(lid, {"step": 0, "done": False})
        e["step"] = max(0, int(i))
        self.save()

    def finish(self, lid):
        self.data[lid] = {"step": 0, "done": True}
        self.save()

    def reset(self, lid=None):
        if lid is None:
            self.data = {}
        else:
            self.data.pop(lid, None)
        self.save()

    def finished(self, lessons):
        return sum(1 for l in lessons if self.done(l.id))
