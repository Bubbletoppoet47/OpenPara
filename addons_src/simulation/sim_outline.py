"""
sim_outline.py - the left column of the analysis windows (FEA, CFD, thermal, Coupled Physics, Study) and the ribbon above their view.

The steps of a model are the buttons of a RIBBON along the top of the window, left to right in the order a model is built (geometry, material, joints, mesh, supports, loads, ... solver,
results); a mark on a button says how the step stands.  A click on a button opens that step in the column on the left: its name, the rows of what it holds (every support, load or condition
with its lettered colour tag, at the top), and its page.  What the view shows follows the step: only the part for the pages about the part, only the supports for Supports.

It replaces the Outline (a tree of the steps with the Details of the chosen one below it), which replaced the long column of numbered fold-down sections (sim_ui.Section).  The sections are
not rewritten: every section becomes a step and its body is the page the column shows for it, so every button, table and field of a window works as before.

What a window gets without doing anything: the conditions of its table (cond_table: supports, loads, thermal conditions) become rows of their step, each with a lettered colour tag
(sim_tags); the marks on the buttons follow what exists (geometry, mesh, conditions, result); and the view shows only what the chosen step or row is about.
A window may offer (all optional, looked at a few times a second while it is shown):
    outline_items()            -> {step key: [(text, tag)]}   instead of the conditions found in cond_table; tag is a dict:  {"kind", "colour", "letter", "item", "select": callable}
    outline_marks()            -> {step key: "ok" | "update" | "incomplete"}   instead of the generic marks (a check, a lightning bolt, a question mark)
    outline_selected(key, tag) the step (and the row, or None) that is chosen now
    condition_refs()           -> [(group, item)] in the order of the rows of cond_table, when the window keeps them somewhere unusual
    condition_anchor(item)     -> where the condition sits in the model's own coordinates (the tag is drawn there), or None
    view_focus(focus, item, tags)   the view of a window that is not a plain canvas (the 3D windows): what to show (see FOCUS_OF), which row, which tags
A plain canvas (window.canvas) gets .focus, .focus_item and .tag_list and is repainted.
There is no legend and no explaining text: the pages are the same fields the window always had.
"""
import time

from PyQt6.QtCore import QPointF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import QFrame, QLabel, QListWidget, QListWidgetItem, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

import sim_step_icons
import sim_tags
import ui_kit

ORDER = ("geometry", "material and analysis", "fluid and flow", "domain", "joints", "ties", "mesh", "supports", "loads", "conditions", "solver", "results", "test and diagnostics")
MARK_COLOURS = {"ok": "#2e7d32", "update": "#c98a00", "incomplete": "#1c6fd1"}
KIND_COLOURS = sim_tags.KIND_COLOURS
ROW_H = 24
# what the view shows for a node: the bare part for the pages about the part itself, the mesh alone, the supports alone, the loads alone, the solution alone
FOCUS_OF = {"geometry": "geometry", "material and analysis": "geometry", "fluid and flow": "geometry", "domain": "domain", "joints": "joints", "ties": "ties", "mesh": "mesh",
            "supports": "supports", "loads": "loads", "conditions": "conditions", "solver": "results", "results": "results", "test and diagnostics": "results"}
EXPECT_SECONDS = 600


def focus_of(key):
    return FOCUS_OF.get((key or "").strip().lower(), "geometry")


def rank(section):
    """Where a section goes in the outline: the order of ORDER, a title it does not know after the known ones that come before the solution, by its old number."""
    t = (section.title or "").strip().lower()
    if t in ORDER:
        return (ORDER.index(t), 0)
    return (ORDER.index("solver") - 1, getattr(section, "number", 0))


def mark_icon(kind):
    """A 14 px picture for a mark: a green check, an amber lightning bolt or a blue question mark (drawn, so it looks the same everywhere)."""
    pm = QPixmap(14, 14)
    pm.fill(Qt.GlobalColor.transparent)
    if kind not in MARK_COLOURS:
        return QIcon(pm)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    col = QColor(MARK_COLOURS[kind])
    if kind == "ok":
        p.setPen(QPen(col, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(2.5, 7.5), QPointF(5.8, 10.8), QPointF(11.5, 3.5)]))
    elif kind == "update":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawPolygon(QPolygonF([QPointF(8.5, 0.8), QPointF(3, 7.6), QPointF(6.6, 7.6), QPointF(5.2, 13.2), QPointF(11.2, 5.6), QPointF(7.4, 5.6)]))
    else:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawEllipse(1, 1, 12, 12)
        p.setPen(QColor("white"))
        f = QFont()
        f.setPixelSize(10)
        f.setBold(True)
        p.setFont(f)
        p.drawText(pm.rect(), int(Qt.AlignmentFlag.AlignCenter), "?")
    p.end()
    return QIcon(pm)


def swatch_icon(colour, letter=""):
    """A small coloured square for an inserted item (its colour is the colour of its tag on the model), with the tag's letter when it has one."""
    pm = QPixmap(14, 14)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(colour))
    p.drawRoundedRect(0, 0, 14, 14, 3, 3)
    if letter:
        p.setPen(QColor("white"))
        f = QFont()
        f.setPixelSize(9)
        f.setBold(True)
        p.setFont(f)
        p.drawText(pm.rect(), int(Qt.AlignmentFlag.AlignCenter), letter[:1])
    p.end()
    return QIcon(pm)



# ------------------------------------------------------------------------------------------------------------------------------ what every window gives without code of its own
def condition_refs(w):
    """[(group, item)] in the order of the rows of the window's conditions table: the supports first, then the loads (group "Supports" / "Loads"), or all of them under
    "Conditions" for a window that keeps them in one list."""
    fn = getattr(w, "condition_refs", None)
    if callable(fn):
        return list(fn())
    st = getattr(w, "setup", None)
    sup, lds = getattr(w, "supports", None), getattr(w, "loads", None)
    if isinstance(st, dict):
        sup = st.get("supports") if sup is None else sup
        lds = st.get("loads") if lds is None else lds
    if sup is not None and lds is not None:
        return [("Supports", s_) for s_ in sup] + [("Loads", l_) for l_ in lds]
    rows = getattr(w, "cond_rows", None)
    if callable(rows) and isinstance(st, dict):
        return [("Conditions", st[k][i]) for k, i in rows()]
    return []


def node_of(group, nodes):
    """The node of the outline the conditions of `group` are listed under."""
    if group in nodes:
        return group
    if "Conditions" in nodes:
        return "Conditions"
    return None


def select_row(table, r):
    try:
        table.setCurrentCell(r, 0)
        table.selectRow(r)
    except Exception:                                    # noqa: BLE001
        pass


def condition_tags(w):
    """The conditions of the window with their letters, colours and places: [tag dict] (see sim_tags), in the order of the table.  [] when the table and the lists do not agree
    (they are being refilled)."""
    t = getattr(w, "cond_table", None)
    refs = condition_refs(w)
    if t is None or not refs or t.rowCount() != len(refs):
        return []
    anchor = getattr(w, "condition_anchor", None)
    out = []
    for r, (group, item) in enumerate(refs):
        def cell(c, r=r):
            it = t.item(r, c)
            return it.text() if it is not None else ""
        typ = cell(1)
        kind = sim_tags.kind_of(group, typ)
        try:
            at = anchor(item) if callable(anchor) else None
        except Exception:                               # noqa: BLE001 - a place that cannot be found is no place
            at = None
        out.append({"letter": sim_tags.letter(r), "name": cell(0) or f"{group} {r + 1}", "type": typ, "where": cell(2), "value": cell(3), "group": group, "kind": kind,
                    "colour": sim_tags.colour_of(kind), "item": item, "row": r, "anchor": at, "select": (lambda r=r, t=t: select_row(t, r))})
    return out


HANDOVER_NODES = ("Loads", "Conditions", "Fluid and flow")        # where the rows of what the coupling hands over are listed: the first of these the window has


def handover_node(nodes):
    return next((k for k in HANDOVER_NODES if k in nodes), None)


def handover_items(w, nodes):
    """{node key: [(text, tag)]}: the rows of what a Coupled Physics window hands over to this analysis (w.handover: a list of dicts with "name", "type", "where", "value", "note"
    and "keys", set by that window; nothing for a window that is not shown inside one).  They are locked rows in green; their letters go on after those of the conditions."""
    rows = getattr(w, "handover", None) or ()
    k = handover_node(nodes)
    if not rows or k is None:
        return {}
    first = len(condition_tags(w))
    anchor = getattr(w, "handover_anchor", None)
    out = []
    for i, row in enumerate(rows):
        try:
            at = anchor(row) if callable(anchor) else None
        except Exception:                               # noqa: BLE001 - a place that cannot be found is no place
            at = None
        out.append((f"{row['name']} · {row['type']}", {"letter": sim_tags.letter(first + i), "name": row["name"], "type": row["type"], "where": row.get("where", ""), "value": row.get("value", ""),
                                                       "group": "Loads" if k == "Loads" else k, "kind": "handover", "colour": sim_tags.colour_of("handover"), "item": row, "row": first + i,
                                                       "anchor": at, "note": row.get("note", ""), "tip": row.get("note", ""), "details_title": row["name"]}))
    return {k: out}


def generic_items(w, nodes):
    """{node key: [(text, tag)]} from the conditions of the table, the rows handed over by a Coupled Physics window, and the local element sizes of the Mesh (3D)."""
    items = {}
    for tg in condition_tags(w):
        k = node_of(tg["group"], nodes)
        if k is not None:
            items.setdefault(k, []).append((tg["name"], tg))
    for k, v in handover_items(w, nodes).items():
        items.setdefault(k, []).extend(v)
    return items


def _has_geometry(w):
    if getattr(w, "geom", None) is not None:
        return True
    return bool(getattr(w, "members", None))


def generic_marks(w, nodes):
    """The mark in front of every node: a check when it is as it should be, a lightning bolt when it can be done now (mesh, solve), a question mark when something it needs is not
    there yet (no geometry, no support or load)."""
    geom = _has_geometry(w)
    refs = condition_refs(w)
    n = {}
    for g, _it in refs:
        n[g] = n.get(g, 0) + 1
    needs_mesh = hasattr(w, "b_mesh")
    mesh = (getattr(w, "mesh", None) is not None) or (getattr(w, "mesh_q", None) is not None)
    result = getattr(w, "result", None) is not None
    marks = {}
    for key in nodes:
        low = key.strip().lower()
        if low == "mesh":
            marks[key] = "ok" if (mesh or (geom and not needs_mesh)) else ("update" if geom else "incomplete")
        elif low in ("supports", "loads", "conditions"):
            have = len(refs) if low == "conditions" else n.get(key, 0)
            if low == "loads" and getattr(w, "handover", None) and handover_node(nodes) == key:      # what a Coupled Physics window hands over is a load of this analysis
                have += len(w.handover)
            if low == "loads" and not have:                              # a support that moves its points by a given amount drives the analysis as a load does
                try:
                    import sim_disp
                    have = 1 if sim_disp.has_imposed(getattr(w, "supports", None)) else 0
                except ImportError:
                    pass
            marks[key] = "ok" if have else "incomplete"
        elif low not in ("results", "solver"):
            marks[key] = "ok" if geom else "incomplete"
    can_solve = geom and all(marks[k] == "ok" for k in marks if k.strip().lower() in ("supports", "loads", "conditions"))
    for key in nodes:
        if key.strip().lower() in ("results", "solver"):
            marks[key] = "ok" if result else ("update" if can_solve else "incomplete")
    return marks


SHORT = {"geometry": "Geometry", "material and analysis": "Material", "fluid and flow": "Fluid", "domain": "Domain", "joints": "Joints", "ties": "Ties", "mesh": "Mesh", "supports": "Supports",
         "loads": "Loads", "conditions": "Conditions", "solver": "Solver", "results": "Results", "test and diagnostics": "Tests",
         "inputs to vary": "Inputs", "outputs to record": "Outputs", "stop early when": "Stop early",
         "coupling": "Coupling", "options": "Options", "solve": "Solve", "self-check": "Self-check", "diagnostics report": "Diagnostics",
         "layers": "Layers", "tracers": "Tracers", "animation and export": "Animation"}
MARK_STEP = {"ok": "check", "update": "bolt"}                                            # the marks of a window -> the marks of ui_kit.StepRibbon ("incomplete": see StepColumn.ribbon_mark)
MARK_TIP = {"ok": "as it should be", "update": "can be done now", "incomplete": "needs something that is not there yet"}
ROWS_MAX = 6                                                                             # the rows of a step that show before the list scrolls


def short_name(title):
    """The name on the ribbon button (the page keeps the whole name): 'Material and analysis' is 'Material' there."""
    return SHORT.get((title or "").strip().lower(), title)


class StepColumn(QWidget):
    """The left column of an analysis window: the name of the chosen step, the rows of what it holds (supports, loads, conditions, regions: each with its lettered colour tag), and the
    page of the step.  The steps themselves are the buttons of `.ribbon` (a ui_kit.StepRibbon the window puts along the top of its view); the marks of the steps are on them."""
    selected = pyqtSignal(str, object)               # (step key, the tag of the row or None)

    def __init__(self, kind="sim", parent=None):
        super().__init__(parent)
        self.kind = kind
        self.nodes = {}                              # key -> {"section", "button", "number"}
        self.items = {}                              # step key -> [(text, tag)] shown now
        self.marks = {}
        self.window = None
        self.current = None                          # (key, tag)
        self.tags = []                               # the lettered tags of the conditions now (see sim_tags)
        self.expect = None                           # (step key, time): a step to show as soon as it is ready (the Solve / Mesh button was pressed)
        self._auto = False                           # True while the column chooses a step itself
        self.touched = False                         # True once somebody chose a step (until then a result that turns up is shown at once)
        self._busy = False
        self._rows_for = None                        # (step key, signature of its rows) the list shows now
        self.ribbon = ui_kit.StepRibbon()
        self.ribbon.setObjectName("simribbon")
        self.ribbon.picked.connect(self.select)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.head = QLabel("")
        self.head.setStyleSheet("background:#e4ebf2; color:#16324f; font-weight:bold; padding:4px 8px; border-top:1px solid #c9d3df; border-bottom:1px solid #c9d3df;")
        lay.addWidget(self.head)
        self.rows = QListWidget()
        self.rows.setObjectName("simrows")
        self.rows.setIconSize(QSize(14, 14))
        self.rows.setUniformItemSizes(True)
        self.rows.setFrameShape(QFrame.Shape.NoFrame)
        self.rows.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.rows.setStyleSheet("QListWidget#simrows { background:#ffffff; border:none; border-bottom:1px solid #c9d3df; outline:0; } QListWidget#simrows::item { height:%dpx; padding-left:6px; } "
                                "QListWidget#simrows::item:selected { background:#cfe8ea; color:#12323a; } QListWidget#simrows::item:hover { background:#e8f3f4; }" % ROW_H)
        self.rows.currentItemChanged.connect(self._row_changed)
        self.rows.hide()
        lay.addWidget(self.rows)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.holder = QWidget()
        self.holder.setObjectName("simcontent")
        self.hl = QVBoxLayout(self.holder)
        self.hl.setContentsMargins(6, 6, 6, 6)
        self.hl.setSpacing(0)
        self.holder.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.hl.addStretch(1)                         # a page takes the height it needs and starts at the top; the rest of the height is empty space below it
        self.note = QLabel("")                        # the page of a row that is handed over by a Coupled Physics window: a locked row has no page to edit, only this text
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setStyleSheet("color:#1d5e3a; padding:6px 4px;")
        self.note.hide()
        self.hl.insertWidget(0, self.note)
        self.scroll.setWidget(self.holder)
        lay.addWidget(self.scroll, 1)
        self.timer = QTimer(self)
        self.timer.setInterval(350)
        self.timer.timeout.connect(self.sync)

    # ------------------------------------------------------------------ the steps
    def add_section(self, section):
        """The section becomes a step of the ribbon; its body is the page the column shows for it."""
        key = section.title
        section.embed(lambda k=key: self.select(k))
        number = len(self.nodes) + 1
        b = self.ribbon.add(key, short_name(key), sim_step_icons.icon(key), key, number)
        self.nodes[key] = {"section": section, "button": b, "number": number}
        section.hide()
        self.hl.insertWidget(max(0, self.hl.count() - 1), section)        # (before the stretch that keeps the page at the top)
        return b

    def keys(self):
        return list(self.nodes)

    def select(self, key, tag=None):
        """Chooses a step (or one of its rows, by tag): the column shows its page.  -> False when there is no such step."""
        n = self.nodes.get(key)
        if n is None:
            return False
        if tag is not None and not any(tg is tag for _t, tg in self.items.get(key, [])):
            tag = None                                                     # (a row that is not there: the step itself)
        if self.current is not None and self.current[0] == key and self.current[1] is tag:
            self.ribbon.select(key, emit=False)
            return True
        self._show(key, tag)
        return True

    def _row_changed(self, cur, _prev):
        if cur is None or self._busy or self.current is None:
            return
        rows = self.items.get(self.current[0], [])
        i = self.rows.row(cur)
        if 0 <= i < len(rows):
            self._show(self.current[0], rows[i][1])

    def _show(self, key, tag):
        if self._busy:
            return
        if not self._auto:
            self.expect = None
            self.touched = True
        self.current = (key, tag)
        self.ribbon.select(key, emit=False)
        handed = tag is not None and tag.get("kind") == "handover"
        for k, n in self.nodes.items():
            n["section"].setVisible(k == key and not handed)
        self.note.setVisible(handed)
        if handed:
            self.note.setText(tag.get("note") or "")
        self.head.setText(key)
        self._fill_rows(tag)
        self.holder.adjustSize()
        if tag is not None and callable(tag.get("select")):
            try:
                tag["select"]()
            except Exception:                         # noqa: BLE001 - a row that cannot be selected must not break the panel
                pass
        self._push_view()
        self.selected.emit(key, tag)
        w = self.window
        fn = getattr(w, "outline_selected", None) if w is not None else None
        if callable(fn):
            try:
                fn(key, tag)
            except Exception:                         # noqa: BLE001
                pass

    # ------------------------------------------------------------------ the rows of the chosen step
    @staticmethod
    def _rows_sig(rows):
        return tuple((t, tg.get("kind"), tg.get("letter", ""), tg.get("value", ""), tg.get("colour")) for t, tg in rows)

    def _fill_rows(self, tag=None):
        """Shows the rows of the chosen step at the top of its page (none: the list is hidden), with the row of `tag` chosen.  The list is made again only when its rows changed."""
        if self.current is None:
            return
        key = self.current[0]
        rows = self.items.get(key, [])
        sig = (key, self._rows_sig(rows))
        self._busy = True
        try:
            if self._rows_for != sig:
                self.rows.clear()
                for text, tg in rows:
                    it = QListWidgetItem(swatch_icon(tg.get("colour") or KIND_COLOURS.get(tg.get("kind"), "#8b95a8"), tg.get("letter", "")), text)
                    if tg.get("tip"):
                        it.setToolTip(tg["tip"])
                    self.rows.addItem(it)
                self._rows_for = sig
            at = -1
            if tag is not None:
                for i, (_t, tg) in enumerate(rows):
                    if tg is tag or tg.get("item") is tag.get("item"):
                        at = i
                        break
            if at >= 0:
                self.rows.setCurrentRow(at)
            else:
                self.rows.setCurrentRow(-1)
                self.rows.clearSelection()
        finally:
            self._busy = False
        self.rows.setVisible(bool(rows))
        if rows:
            self.rows.setFixedHeight(min(len(rows), ROWS_MAX) * ROW_H + 3)

    # ------------------------------------------------------------------ what the window says
    def attach(self, window):
        """The window that offers outline_items / outline_marks / outline_selected / view_focus; they are asked for while the column is shown."""
        self.window = window
        for attr, node in (("b_solve", "Results"), ("b_mesh", "Mesh")):
            b = getattr(window, attr, None)
            if b is not None and node in self.nodes:
                b.clicked.connect(lambda _=False, n=node: self.expect_node(n))
        t = getattr(window, "cond_table", None)
        if t is not None:
            m = t.model()
            for sig in (m.rowsInserted, m.rowsRemoved, m.modelReset, m.dataChanged):
                sig.connect(self._soon)
        self.sync()
        self.timer.start()

    def _soon(self, *_a):
        QTimer.singleShot(0, self.sync)

    def expect_node(self, key):
        """The Solve / Mesh button was pressed: the step that shows its outcome is chosen as soon as it is ready."""
        if key in self.nodes:
            self.expect = (key, time.monotonic())

    def showEvent(self, ev):
        super().showEvent(ev)
        if self.window is not None:
            self.timer.start()
            self._view_current()

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self.timer.stop()

    def sync(self):
        w = self.window
        if w is None:
            return
        try:
            marks = w.outline_marks() if callable(getattr(w, "outline_marks", None)) else generic_marks(w, self.nodes)
        except Exception:                              # noqa: BLE001
            marks = {}
        before = dict(self.marks)
        self.set_marks(marks or {})
        res_key = next((k for k in self.nodes if k.strip().lower() == "results"), None)
        if res_key and not self.touched and before.get(res_key) != "ok" and self.marks.get(res_key) == "ok":
            self._select_auto(res_key)                  # a solved project is opened (or its solution arrives) and nobody looked elsewhere yet: show it
        try:
            if callable(getattr(w, "outline_items", None)):
                items = w.outline_items()
            else:
                items = generic_items(w, self.nodes)
        except Exception:                              # noqa: BLE001
            items = {}
        self.set_items(items or {})
        if self.expect is not None:
            key, t0 = self.expect
            if time.monotonic() - t0 > EXPECT_SECONDS:
                self.expect = None
            elif self.marks.get(key) == "ok":
                self.expect = None
                if not (self.current and self.current[0] == key and self.current[1] is None):
                    self._select_auto(key)
        self._view_current()

    def _select_auto(self, key):
        self._auto = True
        try:
            self.select(key)
        finally:
            self._auto = False

    # ------------------------------------------------------------------ the view
    def focus(self):
        """What the view shows now: a word of FOCUS_OF, and the item (the dict of the condition) when a row is chosen, else None."""
        if self.current is None:
            return None, None
        key, tag = self.current
        if tag is not None and tag.get("kind") == "handover":
            return "handover", tag.get("item")
        return focus_of(key), (tag.get("item") if tag else None)

    def visible_tags(self):
        """The tags the view draws now: those of the chosen step (all of its conditions) or just the chosen row; none for the steps that are not about conditions."""
        f, item = self.focus()
        if f == "handover":
            return [t for t in self.tags if t["item"] is item]
        if f not in ("supports", "loads", "conditions"):
            return []
        want = {"supports": "Supports", "loads": "Loads"}.get(f)
        out = [t for t in self.tags if (want is None or t.get("group") == want)]
        if item is not None:
            out = [t for t in out if t["item"] is item]
        return out

    def _push_view(self):
        """Tells the view what to show.  -> True when there was a view to tell."""
        w = self.window
        if w is None or self.current is None:
            return False
        f, item = self.focus()
        tags = self.visible_tags()
        fn = getattr(w, "view_focus", None)
        try:
            if callable(fn):
                fn(f, item, tags)
            else:
                c = getattr(w, "canvas", None)
                if c is None:
                    return False
                c.focus, c.focus_item, c.tag_list = f, item, tags
                c.update()
        except RuntimeError:                           # the window is being closed
            return False
        self._pushed = (f, id(item), tuple((t["letter"], t.get("anchor")) for t in tags))
        return True

    def _view_current(self):
        """Tells the view again when what it was told is not what it should show now (the canvas was made after the column, a condition moved)."""
        f, item = self.focus()
        tags = self.visible_tags()
        if getattr(self, "_pushed", None) != (f, id(item), tuple((t["letter"], t.get("anchor")) for t in tags)):
            self._push_view()

    def ribbon_mark(self, key):
        """The line round a step's button: green when the step is done; yellow when it has something in it but is not finished; nothing when it has nothing in it yet (a fresh window shows no
        line at all, and none is red: the outline knows no error of a row, only what is missing); the held-back bolt for a step that can be done now."""
        m = self.marks.get(key, "")
        if m == "incomplete":
            return "warn" if self.items.get(key) else None
        return MARK_STEP.get(m)

    def paint_marks(self):
        for k, n in self.nodes.items():
            m = self.marks.get(k, "")
            rm = self.ribbon_mark(k)
            self.ribbon.set_mark(k, rm)
            n["button"].setToolTip(k + (f" ({MARK_TIP[m]})" if m in MARK_TIP and not (m == "incomplete" and rm is None) else ""))

    def set_marks(self, marks):
        if marks == self.marks:
            return
        self.marks = dict(marks)
        self.paint_marks()

    def set_items(self, items):
        """The rows of the steps: {step key: [(text, tag)]}.  Only a change of the rows remakes the list, and the chosen row is kept."""
        def sig_of(d):
            return {k: self._rows_sig(v) for k, v in d.items() if k in self.nodes}
        new_tags = [tg for v in items.values() for _t, tg in v if "letter" in tg and tg.get("kind") != "region"]      # (a region's row has a number, but is not a tag drawn on the model)
        new_tags.sort(key=lambda t: t.get("row", 0))
        sig, old = sig_of(items), sig_of(self.items)
        self.tags = new_tags
        keep = self.current
        self.items = {k: list(v) for k, v in items.items() if k in self.nodes}       # (the callables and the items may have changed even when the texts did not)
        self.paint_marks()                                                           # (a step with rows that is not finished is yellow, one without rows is plain)
        if keep is not None and keep[1] is not None:
            now = next((tg for _t, tg in self.items.get(keep[0], []) if tg.get("item") is keep[1].get("item")), None)
            if now is not None:
                self.current = (keep[0], now)
        if sig == old:
            return
        if keep is None:
            return
        if keep[1] is not None and self.current[1] is keep[1] and not any(tg.get("item") is keep[1].get("item") for _t, tg in self.items.get(keep[0], [])):
            self._show(keep[0], None)                                        # the row is gone: its step is chosen
        else:
            self._fill_rows(self.current[1])

    def item_texts(self, key):
        return [t for t, _tg in self.items.get(key, [])] if key in self.nodes else []


Outline = StepColumn                                  # (the name the column had when it was a tree: windows and tests still use it)
