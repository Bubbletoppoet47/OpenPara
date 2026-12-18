"""a2d_canvas.py - the workspace of a 2D assembly: the bodies drawn as flat lines (each from its own side, hidden lines removed), a faint grid, and the mouse.

    Select       (no tool)   click a body to select it, drag it to move it: it SNAPS (an orange mark, like the sketcher) where a point of it meets a point of another body, or a line; let go
                             there and the two are made coincident (a point on a line when it met a line), as an `auto` relation that can be deleted.  What the relations leave free is
                             followed (a body tied to a line slides along it); a fixed body does not move.  The wheel zooms, the middle button (or Space + drag) pans, F fits.
    Insert       (begin_place(mid, view))   a ghost of the model follows the pointer, a click puts a body down there (the next one too), Esc ends; a right click asks for its side or ends
    Rotate       (tool "rotate")   click a point of a body (its corners and middle show as handles): the body turns about that point as the pointer goes round it, a click ends; it snaps square
    Relation     (tool "relation", rel_type)   click what the relation takes (the hint says what), as in the sketcher: a point snaps first, then a line or a circle; the outline of a body
                             (its box: corners, middles, sides) can be picked too.  A distance or an angle asks its number.  The tool stays open for the next relation.

Signals:  selection_changed(bid or None)   changed(what)  the document changed ("move", "rotate", "relation") - the window makes it one undo step   hint(text)   status(text, level)
          coords(x, y)  the pointer, mm   place_requested(mid, x, y)   tool_changed(name or None)   delete_requested(bid)   context_requested(bid or None, global point)   placing(on)
"""
import math

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QTransform
from PyQt6.QtWidgets import QInputDialog, QWidget

import a2d_model as M

CANVAS = QColor("#ffffff")
GRID = QColor("#cfe3fb")
GRID_MAIN = QColor("#cbd3e0")
AXIS = QColor("#b2b8c0")
INK = QColor("#10204d")
FREE = QColor("#2d60c4")                           # a body that can still move is blue, as the sketcher shows what is not defined yet
BAD = QColor("#d6453d")
SELECT = QColor("#2f6fed")
SNAP = QColor("#ff7300")
PICKED = QColor("#1d8b84")
SNAP_PX = 10.0                                     # how near (pixels) a point of a dragged body must come to a point or a line to snap to it
PICK_PX = 7.0                                      # how near the pointer must be to a point / a line to pick it
LINE_PX = 6.0
DRAG_PX = 3.0                                      # a press that moves less than this is a click
SQUARE_DEG = 2.0                                   # a turn snaps to a multiple of 90 degrees within this
GLYPH = {"coincident": "C", "concentric": "O", "collinear": "L", "parallel": "∥", "perpendicular": "⊥", "horizontal": "H", "vertical": "V", "tangent": "T", "distance": "D",
         "angle": "A", "pin": "P"}


class AsmCanvas(QWidget):
    selection_changed = pyqtSignal(object)
    changed = pyqtSignal(str)
    hint = pyqtSignal(str)
    status = pyqtSignal(str, str)
    coords = pyqtSignal(float, float)
    place_requested = pyqtSignal(str, float, float)
    placing = pyqtSignal(bool)
    tool_changed = pyqtSignal(object)
    delete_requested = pyqtSignal(str)
    context_requested = pyqtSignal(object, object)

    TOOL_HINT = {"rotate": "Click a point of a body to turn it about: its corners and middles are handles.  Then move round it and click.  Esc ends.",
                 "relation": "Pick what the relation takes.  Esc ends."}

    def __init__(self, asm, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(320, 240)
        self.a = asm
        self.k = 2.0                                # pixels per mm
        self.org = QPointF(60, 400)                 # the screen point of the world origin
        self.fitted = False
        self.sel = None                             # the selected body
        self.sel_rel = None                         # the relation picked in the list: its picks are shown
        self.hover = None                           # what the pointer is on (a pick() result), for the mark
        self.hover_body = None
        self.mode = "select"                        # "select" | "place"
        self.ghost = None                           # {"mid", "view"}: the model that follows the pointer, and the side it is drawn from
        self.tool = None                            # None | "rotate" | "relation"
        self.rel_type = None
        self.picks = []                             # [pick() result] of the relation tool so far
        self.rot = None                             # the Rotate tool: {"bid", "pivot", "a0", "orig", "ref"}
        self.drag = None                            # {"bid", "start", "orig", "moved", "snap"} or {"pan": QPointF}
        self.snap_on = True
        self.auto_relate = True                     # letting go of a body at a snap makes the relation
        self.show_relations = True
        self.snap_at = None                         # the orange mark: (x, y) in the world, its text
        self.snap_text = ""
        self.cursor = None                          # the pointer in the world
        self.space = False
        self.rep = None                             # the report (degrees of freedom) as of the last refresh: bodies are coloured by it while one is dragged
        self.paths = {}                             # (model id, side) -> QPainterPath of its lines

    # ---- coordinates
    def to_world(self, pos):
        return ((pos.x() - self.org.x()) / self.k, (self.org.y() - pos.y()) / self.k)

    def to_screen(self, x, y):
        return QPointF(self.org.x() + self.k * x, self.org.y() - self.k * y)

    def fit(self):
        bb = self.a.bbox()
        w, h = max(40, self.width()), max(40, self.height())
        if bb is None:
            self.k = 2.0
            self.org = QPointF(w / 2.0, h / 2.0)
        else:
            x0, y0, x1, y1 = bb
            m = 48.0
            bw, bh = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
            self.k = max(0.02, min(80.0, min((w - 2 * m) / bw, (h - 2 * m) / bh)))
            cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            self.org = QPointF(w / 2.0 - self.k * cx, h / 2.0 + self.k * cy)
        self.fitted = True
        self.update()

    def zoom(self, factor, at=None):
        at = at if at is not None else QPointF(self.width() / 2.0, self.height() / 2.0)
        x, y = self.to_world(at)
        self.k = min(120.0, max(0.02, self.k * factor))
        self.org = QPointF(at.x() - x * self.k, at.y() + y * self.k)
        self.fitted = False
        self.update()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.fitted or not self.isVisible():
            self.fit()

    def showEvent(self, ev):
        super().showEvent(ev)
        if not self.fitted:
            self.fit()

    # ---- what the document says changed
    def refresh(self, reset=False):
        """The document changed from outside (a panel, an undo): paint again; reset=True forgets the lines that were made (a model was renewed)."""
        if reset:
            self.paths.clear()
        if self.sel is not None and not self.a.has_body(self.sel):
            self.sel = None
            self.selection_changed.emit(None)
        self.hover = None
        self.snap_at = None
        self.rep = self.a.report()
        self.update()

    def path_of(self, mid, view=M.DEFAULT_VIEW):
        key = (mid, view)
        if key not in self.paths:
            pr = self.a.proj_of(mid, view)
            path = QPainterPath()
            for e in pr.ents:
                if e["t"] == "circle":
                    path.addEllipse(QPointF(e["c"][0], e["c"][1]), e["r"], e["r"])
                else:
                    p = e["pts"]
                    if len(p) >= 2:
                        path.moveTo(p[0][0], p[0][1])
                        for q in p[1:]:
                            path.lineTo(q[0], q[1])
            self.paths[key] = path
        return self.paths[key]

    def body_tf(self, b):
        t = QTransform()
        t.translate(self.org.x(), self.org.y())
        t.scale(self.k, -self.k)
        t.translate(b["x"], b["y"])
        t.rotate(b["rot"])
        return t

    # ---- painting
    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), CANVAS)
        self.paint_grid(p)
        a = self.a
        order = [b for b in a.bodies if b["id"] != self.sel] + [b for b in a.bodies if b["id"] == self.sel]
        for b in order:
            try:
                self.paint_body(p, b)
            except M.A2DError:
                continue
        if not a.bodies and self.mode != "place":
            p.setPen(QColor("#7a869c"))
            f = QFont(self.font())
            f.setPointSize(11)
            p.setFont(f)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Nothing here yet.\nInsert a part or an assembly (Layout > Insert).\nRight-click an item to choose the side it is shown from.")
        if self.show_relations:
            self.paint_relations(p)
        self.paint_picks(p)
        self.paint_hover(p)
        if self.ghost is not None and self.cursor is not None:
            self.paint_ghost(p)
        if self.snap_at is not None:
            self.paint_snap(p)
        p.end()

    def grid_step(self):
        """(the step of the grid in mm, the same in the unit of File > Units): 1, 2, 5 or 10 times a power of ten of THAT unit, at least 18 pixels apart."""
        ku = M.length_k()                                       # mm in one unit
        e = 10 ** math.floor(math.log10(18.0 / (self.k * ku)))
        step_u = 10 * e
        for m in (1, 2, 5, 10):
            if m * e * self.k * ku >= 18.0:
                step_u = m * e
                break
        return step_u * ku, step_u

    def paint_grid(self, p):
        w, h = self.width(), self.height()
        step, step_u = self.grid_step()
        x0, y0 = self.to_world(QPointF(0, h))
        x1, y1 = self.to_world(QPointF(w, 0))
        i0, i1 = int(math.floor(x0 / step)), int(math.ceil(x1 / step))
        j0, j1 = int(math.floor(y0 / step)), int(math.ceil(y1 / step))
        if (i1 - i0) * (j1 - j0) > 40000:
            return
        for i in range(i0, i1 + 1):
            sx = self.org.x() + self.k * i * step
            p.setPen(QPen(AXIS if i == 0 else GRID_MAIN if i % 5 == 0 else GRID, 1))
            p.drawLine(QPointF(sx, 0), QPointF(sx, h))
        for j in range(j0, j1 + 1):
            sy = self.org.y() - self.k * j * step
            p.setPen(QPen(AXIS if j == 0 else GRID_MAIN if j % 5 == 0 else GRID, 1))
            p.drawLine(QPointF(0, sy), QPointF(w, sy))
        p.setPen(QColor("#8793ad"))
        f = QFont(self.font())
        f.setPointSize(8)
        p.setFont(f)
        p.drawText(8, h - 8, f"grid {step_u:g} {M.length_unit()}")

    def color_of(self, b):
        rep = self.rep or {"bodies": {}, "conflicts": []}
        bad = {x["body"] for r in self.a.relations if r["id"] in rep.get("conflicts", []) for x in r["refs"]}
        if b["id"] in bad:
            return BAD
        dof = rep["bodies"].get(b["id"], 3)
        return FREE if dof else INK

    def paint_body(self, p, b):
        path = self.path_of(b["model"], b.get("view", M.DEFAULT_VIEW))
        tf = self.body_tf(b)
        sel = b["id"] == self.sel
        hov = b["id"] == self.hover_body and not sel
        pr = self.a.proj_of_body(b)
        if sel or hov:
            x0, y0, x1, y1 = pr.bbox
            box = QPainterPath()
            box.addRect(QRectF(x0, y0, x1 - x0, y1 - y0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(47, 111, 237, 34 if sel else 18)))
            p.drawPath(tf.map(box))
        pen = QPen(SELECT if sel else self.color_of(b), 2.0 if sel else 1.4)
        pen.setCosmetic(True)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(tf.map(path))
        x0, y0, x1, y1 = pr.bbox
        c = tf.map(QPointF((x0 + x1) / 2.0, (y0 + y1) / 2.0))
        if self.k * (x1 - x0) > 70:
            p.setPen(QColor(16, 32, 77, 110))
            f = QFont(self.font())
            f.setPointSize(8)
            p.setFont(f)
            side = b.get("view", M.DEFAULT_VIEW)
            p.drawText(QRectF(c.x() - 80, c.y() - 8, 160, 16), Qt.AlignmentFlag.AlignCenter, b["name"] if side == M.DEFAULT_VIEW else f"{b['name']} · {side}")
        if b["fixed"]:
            tl = tf.map(QPointF(x0, y1))
            r = QRectF(tl.x() - 4, tl.y() - 4, 12, 12)
            p.setPen(QPen(INK, 1))
            p.setBrush(QBrush(QColor("#ffffff")))
            p.drawRoundedRect(r, 2, 2)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "f")

    def anchor_of(self, ref):
        w = self.a.ref_world(ref)
        if w[0] == "pt":
            return w[1]
        if w[0] == "line":
            return ((w[1][0] + w[2][0]) / 2.0, (w[1][1] + w[2][1]) / 2.0)
        return (w[1][0] + w[2], w[1][1])

    def paint_relations(self, p):
        used = {}
        f = QFont(self.font())
        f.setPointSize(8)
        f.setBold(True)
        p.setFont(f)
        for rel in self.a.relations:
            try:
                x, y = self.anchor_of(rel["refs"][0])
            except (KeyError, M.A2DError, IndexError):
                continue
            s = self.to_screen(x, y)
            key = (round(s.x() / 14), round(s.y() / 14))
            n = used.get(key, 0)
            used[key] = n + 1
            r = QRectF(s.x() + 5 + 15 * n, s.y() - 19, 14, 14)
            lost = rel.get("lost")
            bad = rel["id"] in (self.rep or {}).get("conflicts", [])
            hot = rel["id"] == self.sel_rel
            col = BAD if (lost or bad) else SNAP if hot else PICKED
            p.setPen(QPen(col, 1.2))
            p.setBrush(QBrush(QColor(255, 255, 255, 230)))
            p.drawRoundedRect(r, 3, 3)
            p.setPen(col)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, GLYPH.get(rel["type"], "?"))
        if self.sel_rel is not None:
            try:
                for ref in self.a.relation(self.sel_rel)["refs"]:
                    self.paint_ref(p, ref, SNAP, 3.0)
            except M.A2DError:
                pass

    def paint_ref(self, p, ref, col, width=2.6):
        pen = QPen(col, width)
        pen.setCosmetic(True)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        try:
            w = self.a.ref_world(ref)
        except (KeyError, M.A2DError):
            return
        if w[0] == "pt":
            s = self.to_screen(*w[1])
            p.drawRect(QRectF(s.x() - 4.5, s.y() - 4.5, 9, 9))
        elif w[0] == "line":
            p.drawLine(self.to_screen(*w[1]), self.to_screen(*w[2]))
        else:
            c = self.to_screen(*w[1])
            r = w[2] * self.k
            p.drawEllipse(c, r, r)

    def paint_picks(self, p):
        for pk in self.picks:
            self.paint_ref(p, pk["ref"], PICKED, 3.0)

    def paint_hover(self, p):
        if self.tool == "relation" and self.hover is not None:
            self.paint_ref(p, self.hover["ref"], SNAP, 3.0)
        elif self.tool == "rotate" and self.rot is None and self.hover is not None and self.hover["kind"] == "pt":
            self.paint_ref(p, self.hover["ref"], SNAP, 3.0)
        if self.rot is not None:
            s = self.to_screen(*self.rot["pivot"])
            p.setPen(QPen(SNAP, 2))
            p.drawEllipse(s, 6, 6)
            p.drawLine(QPointF(s.x() - 9, s.y()), QPointF(s.x() + 9, s.y()))
            p.drawLine(QPointF(s.x(), s.y() - 9), QPointF(s.x(), s.y() + 9))

    def paint_snap(self, p):
        s = self.to_screen(*self.snap_at)
        p.setPen(QPen(SNAP, 2))
        p.setBrush(QBrush(QColor(255, 115, 0, 70)))
        p.drawRect(QRectF(s.x() - 5, s.y() - 5, 10, 10))
        if self.snap_text:
            f = QFont(self.font())
            f.setPointSize(8)
            p.setFont(f)
            p.setPen(QColor("#9c6914"))
            p.drawText(QPointF(s.x() + 10, s.y() - 8), self.snap_text)

    def paint_ghost(self, p):
        try:
            pr = self.a.proj_of(self.ghost["mid"], self.ghost["view"])
            path = self.path_of(self.ghost["mid"], self.ghost["view"])
        except M.A2DError:
            return
        x0, y0, x1, y1 = pr.bbox
        t = QTransform()
        t.translate(self.org.x(), self.org.y())
        t.scale(self.k, -self.k)
        t.translate(self.cursor[0] - (x0 + x1) / 2.0, self.cursor[1] - (y0 + y1) / 2.0)
        pen = QPen(QColor(47, 111, 237, 170), 1.6, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(t.map(path))

    # ---- placing, tools
    def begin_place(self, mid, view=M.DEFAULT_VIEW):
        self.tool_end(emit=False)
        self.ghost = {"mid": mid, "view": view}
        self.mode = "place"
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.placing.emit(True)
        self.hint.emit("Click to put the body down; the next click puts another.  Right click: choose its side, or stop.  Esc stops.")
        self.update()

    def end_place(self, emit=True):
        if self.mode != "place":
            return
        self.mode, self.ghost = "select", None
        self.unsetCursor()
        if emit:
            self.placing.emit(False)
            self.hint.emit("")
        self.update()

    def tool_begin(self, name, rel_type=None):
        self.end_place(emit=False)
        self.tool_end(emit=False)
        self.tool, self.rel_type = name, rel_type
        self.picks, self.rot = [], None
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.tool_changed.emit(name)
        self.hint.emit(self.tool_hint())
        self.update()

    def tool_hint(self):
        if self.tool == "relation":
            t = self.rel_type
            return f"{M.LABEL[t]}: pick {M.HINT[t]}.  Esc ends." if self.picks == [] else f"{M.LABEL[t]}: {len(self.picks)} picked; pick {M.HINT[t]}.  Esc takes it back."
        return self.TOOL_HINT.get(self.tool, "")

    def tool_end(self, emit=True):
        had = self.tool is not None
        if self.rot is not None:
            self._rotate_cancel()
        self.tool, self.rel_type, self.picks, self.rot = None, None, [], None
        self.hover = None
        self.unsetCursor()
        if had and emit:
            self.tool_changed.emit(None)
            self.hint.emit("")
        self.update()

    def tool_cancel(self):
        """Esc / right click: takes away what is half done, then ends the tool."""
        if self.rot is not None:
            self._rotate_cancel()
            self.hint.emit(self.tool_hint())
        elif self.picks:
            self.picks = []
            self.hint.emit(self.tool_hint())
        else:
            self.tool_end()
        self.update()

    def set_selected(self, bid):
        if bid != self.sel:
            self.sel = bid
            self.selection_changed.emit(bid)
        self.update()

    def set_rel_selected(self, rid):
        self.sel_rel = rid
        self.update()

    def ask_value(self, type_, default):
        """The number of a distance (mm; typed and shown in the unit of File > Units) or an angle (degrees); None when it is cancelled.  (Replaced in the tests.)"""
        k = M.length_k() if type_ == "distance" else 1.0
        unit = M.length_unit() if type_ == "distance" else "degrees"
        v, ok = QInputDialog.getDouble(self, M.LABEL[type_], f"{M.LABEL[type_]} ({unit}):", float(default) / k, -100000.0 if type_ == "angle" else 0.0, 100000.0, 4)
        return v * k if ok else None

    # ---- the mouse
    def wheelEvent(self, ev):
        dy = ev.angleDelta().y()
        if dy:
            self.zoom(1.15 ** (dy / 120.0), ev.position())
        ev.accept()

    def mousePressEvent(self, ev):
        self.setFocus()
        pos = ev.position()
        if ev.button() == Qt.MouseButton.MiddleButton or (ev.button() == Qt.MouseButton.LeftButton and self.space):
            self.drag = {"pan": pos}
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        x, y = self.to_world(pos)
        if ev.button() == Qt.MouseButton.RightButton:
            if self.mode == "place":
                self.context_requested.emit("ghost", ev.globalPosition().toPoint())
            elif self.tool:
                self.tool_cancel()
            else:
                bid = self.a.body_at((x, y), PICK_PX / self.k)
                if bid is not None:
                    self.set_selected(bid)
                self.context_requested.emit(bid, ev.globalPosition().toPoint())
            return
        if ev.button() != Qt.MouseButton.LeftButton:
            return
        if self.mode == "place":
            self.cursor = (x, y)
            self._place_here()
            return
        if self.tool == "relation":
            self._relation_press(x, y)
            return
        if self.tool == "rotate":
            self._rotate_press(x, y)
            return
        self._select_press(x, y)

    def set_ghost_view(self, view):
        """The side the body that follows the pointer is drawn from (and put down with)."""
        if self.ghost is not None and view in M.VIEWS:
            self.ghost["view"] = view
            self.update()

    def _place_here(self):
        pr = self.a.proj_of(self.ghost["mid"], self.ghost["view"])
        x0, y0, x1, y1 = pr.bbox
        self.place_requested.emit(self.ghost["mid"], self.cursor[0] - (x0 + x1) / 2.0, self.cursor[1] - (y0 + y1) / 2.0)

    def _select_press(self, x, y):
        bid = self.a.body_at((x, y), PICK_PX / self.k)
        self.set_selected(bid)
        if bid is None:
            return
        b = self.a.body(bid)
        if b["fixed"]:
            self.hint.emit(f"{b['name']} is fixed, so it does not move.  Float it (Relations > Float) to move it.")
            return
        self.drag = {"bid": bid, "start": (x, y), "orig": (b["x"], b["y"], b["rot"]), "moved": False, "snap": None}
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def mouseMoveEvent(self, ev):
        pos = ev.position()
        x, y = self.to_world(pos)
        self.cursor = (x, y)
        self.coords.emit(x, y)
        d = self.drag
        if d is not None and "pan" in d:
            dx, dy = pos.x() - d["pan"].x(), pos.y() - d["pan"].y()
            self.org = QPointF(self.org.x() + dx, self.org.y() + dy)
            d["pan"] = pos
            self.fitted = False
            self.update()
            return
        if d is not None and "bid" in d:
            self._drag_body(x, y)
            return
        if self.rot is not None:
            self._rotate_move(x, y)
            return
        self._hover_at(x, y)

    def _hover_at(self, x, y):
        a = self.a
        self.snap_at, self.snap_text = None, ""
        self.hover = None
        self.hover_body = None
        if self.mode == "place":
            self.update()
            return
        if self.tool in ("relation", "rotate") and a.bodies:
            kinds = ("pt",) if self.tool == "rotate" else ("pt", "line", "circle")
            self.hover = a.pick((x, y), PICK_PX / self.k, LINE_PX / self.k, kinds)
            if self.hover is not None:
                self.snap_at = self.hover["at"]
                self.snap_text = self.pick_text(self.hover)
        else:
            self.hover_body = a.body_at((x, y), PICK_PX / self.k) if a.bodies else None
        self.update()

    @staticmethod
    def pick_text(pk):
        if pk["kind"] == "pt":
            return "outline" if pk.get("outline") else "point"
        return ("side of the outline" if pk.get("outline") else "line") if pk["kind"] == "line" else "circle"

    def _drag_body(self, x, y):
        d, a = self.drag, self.a
        sx, sy = d["start"]
        if not d["moved"] and math.hypot(x - sx, y - sy) * self.k < DRAG_PX:
            return
        d["moved"] = True
        b = a.body(d["bid"])
        want = (d["orig"][0] + x - sx - b["x"], d["orig"][1] + y - sy - b["y"])
        delta, info = (a.snap_move(d["bid"], want, SNAP_PX / self.k) if self.snap_on else (want, None))
        a.pull(d["bid"], (b["x"] + delta[0], b["y"] + delta[1], b["rot"]), (1.0, 1.0, 0.0))
        d["snap"] = info
        self.snap_at = info["at"] if info else None
        self.snap_text = ("point to point" if info["kind"] == "pt" else "point on line") if info else ""
        self.update()

    def mouseReleaseEvent(self, ev):
        d = self.drag
        self.drag = None
        self.unsetCursor() if self.tool is None and self.mode == "select" else self.setCursor(Qt.CursorShape.CrossCursor)
        if d is None or "bid" not in d:
            return
        self.snap_at = None
        if not d["moved"]:
            return
        info = d["snap"]
        msg = ""
        if info is not None and self.auto_relate and self.a.has_body(d["bid"]) and self._snap_met(info) and not self._has_relation(info):
            try:
                self.a.add_relation("coincident", [info["mine"], info["other"]], auto=True)
                msg = "Made coincident." if info["kind"] == "pt" else "Made the point lie on the line."
            except M.A2DError as ex:
                self.status.emit(f"It snapped, but no relation was made: {ex}", "warn")
        self.rep = self.a.report()
        self.changed.emit("move")
        if msg:
            self.status.emit(msg + "  (It is marked auto: delete it in the Outline if you did not want it.)", "good")
        self.update()

    def _snap_met(self, info):
        """The body really got to the snap (a relation may hold it back)."""
        try:
            mine = self.a.ref_world(info["mine"])[1]
            other = self.a.ref_world(info["other"])
        except (KeyError, M.A2DError):
            return False
        if other[0] == "pt":
            return math.hypot(mine[0] - other[1][0], mine[1] - other[1][1]) < 1e-3
        (ax, ay), (bx, by) = other[1], other[2]
        L = math.hypot(bx - ax, by - ay) or 1.0
        return abs((bx - ax) * (mine[1] - ay) - (by - ay) * (mine[0] - ax)) / L < 1e-3

    def _has_relation(self, info):
        key = lambda r: (r["body"], r["k"], tuple(round(v, 6) for v in (r.get("p") or r.get("a", ()) + r.get("b", ()))))   # noqa: E731
        want = {key(info["mine"]), key(info["other"])}
        return any(r["type"] == "coincident" and {key(x) for x in r["refs"]} == want for r in self.a.relations)

    def leaveEvent(self, ev):
        self.hover, self.hover_body, self.snap_at = None, None, None
        self.update()

    # ---- the Relation tool
    def _relation_press(self, x, y):
        a = self.a
        pk = a.pick((x, y), PICK_PX / self.k, LINE_PX / self.k)
        if pk is None:
            self.hint.emit("Nothing there.  " + self.tool_hint())
            return
        refs = [p["ref"] for p in self.picks] + [pk["ref"]]
        f = M.fit(self.rel_type, refs)
        if f == "bad":
            self.status.emit(f"A {M.LABEL[self.rel_type].lower()} does not take those picks.  " + M.describe_fit(self.rel_type), "warn")
            self.picks = []
            self.hint.emit(self.tool_hint())
            self.update()
            return
        self.picks.append(pk)
        if f == "more":
            self.hint.emit(self.tool_hint())
            self.update()
            return
        self._relation_make(refs)

    def _relation_make(self, refs):
        a, t = self.a, self.rel_type
        value = None
        try:
            a.check(t, refs)
            if t in M.VALUED:
                default = M._measure(t, refs, a._P()).get("value", 0.0)
                value = self.ask_value(t, round(default, 4))
                if value is None:
                    self.picks = []
                    self.hint.emit(self.tool_hint())
                    self.update()
                    return
            a.add_relation(t, refs, value)
        except M.A2DError as ex:
            self.status.emit(str(ex), "bad")
            self.picks = []
            self.hint.emit(self.tool_hint())
            self.update()
            return
        self.picks = []
        self.rep = a.report()
        self.hint.emit(self.tool_hint())
        self.changed.emit("relation")
        self.update()

    # ---- the Rotate tool
    def _rotate_press(self, x, y):
        a = self.a
        if self.rot is not None:                                            # the second click: the turn stays
            turned = self.rot["a0"] is not None
            self.rot = None
            self.rep = a.report()
            if turned:
                self.changed.emit("rotate")
            self.hint.emit(self.tool_hint())
            self.update()
            return
        pk = a.pick((x, y), PICK_PX / self.k, LINE_PX / self.k, ("pt",))
        if pk is None:
            self.hint.emit("Click a point of the body to turn it about (a corner, an end, a middle, a centre).")
            return
        b = a.body(pk["body"])
        if b["fixed"]:
            self.status.emit(f"{b['name']} is fixed, so it does not turn.  Float it first (Relations > Float).", "warn")
            return
        px, py = pk["at"]
        self.set_selected(b["id"])
        self.rot = {"bid": b["id"], "pivot": (px, py), "a0": None, "orig": (b["x"], b["y"], b["rot"])}          # (a0: the direction the turn is measured from, taken when the pointer has left the point)
        self.hint.emit("Move the pointer away from the point, then swing it round to turn the body; click to leave it there.  Esc takes it back.")
        self.update()

    def _rotate_move(self, x, y):
        r, a = self.rot, self.a
        px, py = r["pivot"]
        if math.hypot(x - px, y - py) * self.k < 12:
            return
        if r["a0"] is None:
            r["a0"] = math.atan2(y - py, x - px)
            self.hint.emit("Swing the pointer round the point; click to leave the body there.  Esc takes it back.")
            return
        ox, oy, orot = r["orig"]
        dth = math.degrees(math.atan2(y - py, x - px) - r["a0"])
        nrot = orot + dth
        sq = round(nrot / 90.0) * 90.0
        snapped = abs(nrot - sq) < SQUARE_DEG
        if snapped:
            dth += sq - nrot
            nrot = sq
        c, s = math.cos(math.radians(dth)), math.sin(math.radians(dth))
        nx, ny = px + c * (ox - px) - s * (oy - py), py + s * (ox - px) + c * (oy - py)
        a.pull(r["bid"], (nx, ny, nrot), (1.0, 1.0, 1.0))
        b = a.body(r["bid"])
        self.snap_at, self.snap_text = None, ""
        self.hint.emit(f"{b['name']}: turned to {b['rot']:.1f}°" + ("  (square)" if snapped else "") + ".  Click to leave it.  Esc takes it back.")
        self.update()

    def _rotate_cancel(self):
        r = self.rot
        self.rot = None
        if r is not None and self.a.has_body(r["bid"]):
            b = self.a.body(r["bid"])
            b["x"], b["y"], b["rot"] = r["orig"]
            self.a.solve({r["bid"]})

    # ---- the keys
    def keyPressEvent(self, ev):
        k = ev.key()
        if k == Qt.Key.Key_Space:
            self.space = True
            return
        if k == Qt.Key.Key_Escape:
            if self.mode == "place":
                self.end_place()
            elif self.tool:
                self.tool_cancel()
            elif self.sel is not None:
                self.set_selected(None)
            ev.accept()
            return
        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.tool is None and self.mode == "select" and self.sel is not None:
            self.delete_requested.emit(self.sel)
            ev.accept()
            return
        if k == Qt.Key.Key_F and not ev.modifiers():
            self.fit()
            ev.accept()
            return
        super().keyPressEvent(ev)

    def keyReleaseEvent(self, ev):
        if ev.key() == Qt.Key.Key_Space:
            self.space = False
            return
        super().keyReleaseEvent(ev)
