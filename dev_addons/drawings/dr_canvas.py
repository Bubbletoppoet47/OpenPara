"""dr_canvas.py - the drawing area: a grey canvas with the white sheet on it, the views drawn at their scale, and the mouse: click a view to select it, drag it to move it (every view
moves where it is put), the wheel zooms, the middle button (or Space + drag) pans.

Placing (like SolidWorks): begin_model(vid)       the view `vid` (just made by the document) follows the pointer; a click puts it down, Esc / right click takes it away again
                           begin_projected(pid)  pick a side of the view `pid` by moving the pointer to it: the projected view appears there and slides along its axis; a click puts it
                                                 down as a view of its own (DRW-2: it moves, turns and changes independently; the next one can be placed from the same parent),
                                                 Esc / right click ends

Annotation tools (tool_begin(name): "dim" Dimension, "center_mark", "centerline", "note", "balloon", "table", "note_pattern"; the Sketch tools "line", "rect", "circle", "arc"):
          dim          the person picks the TYPE first (set_dim_type: Horizontal, Vertical, Length / distance, Diameter, Radius, Angle, as in the Part sketcher); the clicks must fit the type
                       (A.dim_check) or the hint says what to click; the dimension follows the pointer until a click puts it down, and what it measures is fixed by the type.
                       Esc / right click: takes away what is half done, then ends the tool
          center_mark  click a circle or an arc (or its centre)
          centerline   click two parallel lines
          note         (with a leader) click what the leader points at, then where the text goes; (without) click where the text goes.  The text, size and leader come from `opts`
          balloon      click what the balloon points at (an edge: an arrow; a face: a dot), then where the circle goes; the number counts on
          note_pattern click a note: it is repeated along a direction (the panel sets the direction, the spacing and the number; "pick a line" takes the direction from a line of a view)
          line, rect, circle, arc    drawn on the sheet by clicking points (they snap to the corners of the views and to the ends of what is already drawn); a line carries on from its end
          A click on a dimension / mark / note / balloon / drawn item with no tool selects it (blue); drag it to move it, drag the squares on it (a leader's tip, the ends of a line, the radius of a
          circle ...) to change it; double-click a note or a balloon to edit its text; Delete removes it.
          A table is edited where it lies (dr_tabledit.TableEditor, `canvas.te`): click a cell to pick it (type to replace, F2 / Enter / double-click to change what it says, Tab / Enter / the arrows
          move on), the strips beside the table pick a whole row or column, the "+" on its rules adds one, the right click is the menu (cut, copy, paste, insert, delete, clear), Delete clears the
          picked cells, and the grip at its corner (or its outer rule) moves it.  Delete with the whole table picked (the grip) takes it away.

Signals:  edit_requested(id)  a note, a balloon or a dimension was double-clicked   options_changed()  the canvas changed an option of a tool (the next balloon number)
          selection_changed(vid or None)   changed(what)  the document changed ("move", "place", "delete", "dim", "mark", "annot_move", "annot_delete" ...)   hint(text)
          coords(x, y)  the pointer on the sheet, mm   placing(on)  True while a view follows the pointer   annot_selected(id or None)   tool_changed(name or None)
"""
import math

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QWidget

import dr_annot as A
import dr_items as IT
import dr_render as R
from dr_model import DrawingError
from dr_tabledit import TableEditor

CANVAS = QColor("#a9b1bf")
SHEET = QColor("#ffffff")
SHADOW = QColor(0, 0, 0, 55)
PICK_PX = 6.0                                       # how close the pointer must be to a line to pick the view, pixels
MIN_LINE_PX = 1.25


class SheetCanvas(QWidget):
    selection_changed = pyqtSignal(object)
    changed = pyqtSignal(str)
    hint = pyqtSignal(str)
    coords = pyqtSignal(float, float)
    placing = pyqtSignal(bool)
    annot_selected = pyqtSignal(object)
    tool_changed = pyqtSignal(object)
    edit_requested = pyqtSignal(str)
    direction_picked = pyqtSignal(int, float)
    options_changed = pyqtSignal()

    def __init__(self, drawing, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(320, 240)
        self.d = drawing
        self.r = R.Renderer(drawing)
        self.k = 1.0                                # pixels per mm
        self.pan = QPointF(20, 20)                  # where the sheet's top-left corner is on the widget
        self.fitted = False
        self.sel = None                             # the selected view id
        self.hover = None
        self.mode = "select"                        # "select" | "model" | "projected"
        self.float_id = None                        # the view that follows the pointer
        self.float_side = None
        self.proj_parent = None
        self.last_placed = None                     # the view just put down by the Projected View command (the panel of the command still changes it)
        self.proj_style = None                      # the style of a new projected view (None: its parent's)
        self.proj_scale = None                      # the scale of a new projected view (None: its parent's)
        self.drag = None                            # {"vid", "last": (x, y), "moved": bool} while a view is dragged, or {"pan": last QPointF}
        self.space = False
        self.cursor_mm = None                       # the pointer on the sheet
        self.tool = None                            # an annotation tool: "dim" | "center_mark" | "centerline"
        self.picks = []                             # what the tool has picked so far: [(view id, ref)]
        self.dim_type = None                        # the type of the Dimension tool: "h" "v" "a" "dia" "rad" "ang" (A.DIM_TYPES); None until the person picks one
        self.float_annot = None                     # the dimension that follows the pointer
        self.hover_pick = None                      # (view id, ref) under the pointer, for the tool
        self.sel_annot = None                       # the selected dimension / mark
        self._last_drag = None
        self.hover_annot = None
        self.opts = {"text": "Note", "size": IT.NOTE_SIZE, "leader": "straight", "balloon": "1"}      # what the Note and Balloon tools put down (the property panel sets them)
        self.draft = None                           # a drawing item that is being clicked: {"pts": [the points so far]}
        self.tool_pt = None                         # the pointer for a drawing tool, snapped
        self.snap_mark = None                       # where it snapped to
        self.pattern_note = None                    # the note the pattern tool is working on
        self.pattern_pick = 0                       # 1 or 2: the next click on a line of a view gives the direction of that direction of the pattern
        self.detail = None                          # the Detail View tool: {"par": the view, "c": the centre in its frame, "float": the detail view that follows the pointer, or None}
        self.te = TableEditor(self)                 # the tables are edited on the sheet (cells, rows, columns, the "+"), see dr_tabledit

    # ---- coordinates
    def sheet_h(self):
        return self.d.sheet_dims()[1]

    def to_sheet(self, pos):
        return ((pos.x() - self.pan.x()) / self.k, self.sheet_h() - (pos.y() - self.pan.y()) / self.k)

    def to_screen(self, x, y):
        return QPointF(self.pan.x() + self.k * x, self.pan.y() + self.k * (self.sheet_h() - y))

    def fit(self):
        w, h = self.d.sheet_dims()
        m = 28.0
        self.k = max(0.05, min((self.width() - 2 * m) / w, (self.height() - 2 * m) / h))
        self.pan = QPointF((self.width() - self.k * w) / 2.0, (self.height() - self.k * h) / 2.0)
        self.fitted = True
        self.update()

    def zoom(self, factor, at=None):
        at = at if at is not None else QPointF(self.width() / 2.0, self.height() / 2.0)
        x, y = (at.x() - self.pan.x()) / self.k, (at.y() - self.pan.y()) / self.k
        self.k = min(60.0, max(0.05, self.k * factor))
        self.pan = QPointF(at.x() - x * self.k, at.y() - y * self.k)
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
        """The document changed from outside (a panel): paint again; reset=True forgets the converted lines (a model was refreshed, an undo)."""
        if reset:
            self.r.cache.clear()
        if self.sel is not None and not any(v["id"] == self.sel for v in self.d.views):
            self.set_selected(None)
        if self.sel_annot is not None and not any(a.get("id") == self.sel_annot for a in self.d.sheet_items()):
            self.set_selected_annot(None)
        if self.float_annot is not None and not any(a.get("id") == self.float_annot for a in self.d.sheet_items()):
            self.float_annot = None
        self.picks = [pk for pk in self.picks if any(v["id"] == pk[0] for v in self.d.views)]
        if self.detail is not None and not any(v["id"] == self.detail["par"] for v in self.d.views):
            self._detail_drop()
        self.te.on_annot_selected(self.sel_annot)
        self.te.sync()
        self.update()

    def set_selected(self, vid, emit=True):
        if vid is not None and self.sel_annot is not None:
            self.set_selected_annot(None, emit)
        if vid == self.sel:
            return
        self.sel = vid
        if emit:
            self.selection_changed.emit(vid)
        self.update()

    def set_selected_annot(self, aid, emit=True):
        if aid is not None and self.sel is not None:
            self.sel = None
            if emit:
                self.selection_changed.emit(None)
        if aid == self.sel_annot:
            return
        self.sel_annot = aid
        self.te.on_annot_selected(aid)
        if emit:
            self.annot_selected.emit(aid)
        self.update()

    # ---- placing
    def begin_model(self, vid):
        self.tool_end(emit=False)
        self.end_place(emit=False)
        self.mode, self.float_id = "model", vid
        self.set_selected(vid)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.placing.emit(True)
        self.hint.emit("Click on the sheet to put the view down.  Esc takes it away.")
        self._follow(self.cursor_mm or (self.d.sheet_dims()[0] / 2.0, self.sheet_h() / 2.0))
        self.update()

    def begin_projected(self, parent_id):
        self.tool_end(emit=False)
        self.end_place(emit=False)
        self.mode, self.proj_parent, self.float_id, self.float_side = "projected", parent_id, None, None
        self.last_placed = None
        self.set_selected(parent_id)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.placing.emit(True)
        self.hint.emit("Move the pointer to the side of the view where the projected view should go, then click.  Esc ends.")
        if self.cursor_mm:
            self._follow(self.cursor_mm)
        self.update()

    def end_place(self, emit=True):
        """Ends placing: a view still following the pointer (a model view not put down, a ghost of a projected view) is taken away."""
        was = self.mode != "select"
        if self.float_id is not None:
            try:
                self.d.remove_view(self.float_id)
            except Exception:                                      # noqa: BLE001
                pass
            if self.sel == self.float_id:
                self.sel = None
                self.selection_changed.emit(None)
        self.mode, self.float_id, self.float_side, self.proj_parent = "select", None, None, None
        self.last_placed = None
        self.unsetCursor()
        if was and emit:
            self.placing.emit(False)
            self.hint.emit("")
            self.changed.emit("place_end")
        self.update()

    def _follow(self, pt):
        x, y = pt
        if self.mode == "model" and self.float_id is not None:
            self.d.center_view(self.float_id, x, y)
        elif self.mode == "projected" and self.proj_parent is not None:
            try:
                x0, y0, x1, y1 = self.r.view_box(self.d.view(self.proj_parent))
            except Exception:                                      # noqa: BLE001
                return
            inside = x0 <= x <= x1 and y0 <= y <= y1
            side = None if inside else self.d.side_of(self.proj_parent, (x, y))
            if side != self.float_side and self.float_id is not None:
                self.d.remove_view(self.float_id)
                self.float_id = None
            if side is not None and self.float_id is None:
                v = self.d.add_projected(self.proj_parent, side, (x, y), style=self.proj_style, scale=self.proj_scale, linked=True)          # (tied to its parent while it follows the pointer)
                self.float_id = v["id"]
            self.float_side = side
            if self.float_id is not None:
                self.d.center_view(self.float_id, x, y)
        self.update()

    def _drop(self):
        """A click while placing: the view stays where it is."""
        if self.float_id is None:
            return
        vid = self.float_id
        self.float_id, self.float_side = None, None
        self.d.detach_view(vid)                                    # put down, a projected view is a view of its own (DRW-2): free to move, to turn, to change
        if self.mode == "model":
            self.mode = "select"
            self.unsetCursor()
            self.placing.emit(False)
            self.hint.emit("")
        else:
            self.last_placed = vid
            self.hint.emit("Placed.  Move to another side for another view, or press Esc to finish.")
        self.set_selected(vid)
        self.changed.emit("place")
        self.update()

    # ---- the annotation tools
    TOOL_HINT = {"dim": "Pick the type of dimension, click what it measures, then click where it goes.  Esc ends.",
                 "center_mark": "Click a circle or an arc to put a center mark on it.  Esc ends.",
                 "centerline": "Click two parallel lines to put a centerline between them.  Esc ends.",
                 "note": "Click on the sheet where the text goes.  Esc ends.",
                 "table": "Click on the sheet where the top-left corner of the table goes.  Esc ends.",
                 "balloon": "Click the edge or the face of a view that the balloon points at.  Then click where the balloon goes.  Esc ends.",
                 "line": "Click the start of the line, then its end.  The next click carries on from the end.  Esc ends the chain, then the tool.",
                 "rect": "Click one corner of the rectangle, then the opposite corner.  Esc ends.",
                 "circle": "Click the centre of the circle, then a point on it.  Esc ends.",
                 "note_pattern": "Click the note to repeat.  Then set the direction, the spacing and the number of copies in the panel.  Esc ends.",
                 "detail": "Click the centre of the detail on a view, then a point on its circle, then where the detail view goes.  Esc ends.",
                 "arc": "Click the centre of the arc, then where it starts, then where it ends (counter-clockwise from the start).  Esc ends."}
    DRAW_TOOLS = ("line", "rect", "circle", "arc")
    DRAW_NEED = {"line": 2, "rect": 2, "circle": 2, "arc": 3}
    DRAW_STEP = {"line": ["Click the end of the line.", ], "rect": ["Click the opposite corner."], "circle": ["Click a point on the circle."],
                 "arc": ["Click where the arc starts.", "Click where the arc ends (counter-clockwise from the start)."]}

    def tool_begin(self, name, dim_type=None):
        if name not in self.TOOL_HINT:
            return False
        keep = None
        if name == "note_pattern" and self.sel_annot is not None and any(n["id"] == self.sel_annot for n in self.d.notes):
            keep = self.sel_annot                                          # a note that is selected is the one the pattern is for
        self.end_place(emit=False)
        self.tool_end(emit=False)
        self.set_selected(None)
        self.set_selected_annot(None)
        self.tool, self.picks, self.hover_pick = name, [], None
        self.draft, self.tool_pt, self.snap_mark = None, None, None
        self.pattern_note, self.pattern_pick = None, 0
        if name == "dim":
            self.dim_type = dim_type if dim_type in A.DIM_LABEL else None            # each time the tool is opened the type is picked again
        if keep is not None:
            self._pattern_pick_note(keep)
        if name == "balloon":
            self.opts["balloon"] = IT.next_balloon_text(self.d.balloons)
            self.options_changed.emit()
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.tool_changed.emit(name)
        self.hint.emit(self._tool_hint(name))
        self.update()
        return True

    def set_dim_type(self, dtype):
        """The Dimension tool measures this type from now on; what was half picked or follows the pointer is taken away."""
        if dtype not in A.DIM_LABEL or self.tool != "dim":
            return False
        self._drop_float()
        self.picks, self.hover_pick = [], None
        self.dim_type = dtype
        self.options_changed.emit()
        self.hint.emit(self._tool_hint("dim"))
        self.update()
        return True

    def _tool_hint(self, name):
        if name == "dim":
            t = self.dim_type
            if t is None:
                return "Pick the type of dimension: Horizontal, Vertical, Length / distance, Diameter, Radius or Angle.  Esc ends."
            if self.picks and A.dim_check(t, [pk[1] for pk in self.picks]) == "more":
                return A.DIM_NEXT[t] + "  Esc takes the pick back."
            return f"{A.DIM_LABEL[t]}: {A.DIM_NEED[t]}, then where it goes.  Esc ends."
        if name == "note_pattern" and self.pattern_pick:
            return "Click a line of a view: the copies go along it.  Esc takes this back."
        if name == "detail" and self.detail is not None:
            if self.detail.get("float"):
                return "Click where the detail view goes.  Esc takes it back."
            return "Click a point on the circle: the circle reaches as far from the centre as that.  Esc takes the centre back."
        if name == "detail":
            return "Click the centre of the detail on a view (a corner or the middle of a circle snaps).  Esc ends."
        if name == "note" and self.opts.get("leader") in ("straight", "bent"):
            return "Click what the leader points at (an edge of a view, or anywhere).  Then click where the text goes.  Esc ends."
        return self.TOOL_HINT.get(name, "")

    def tool_end(self, emit=True):
        """Ends the tool; a dimension that is still following the pointer is taken away."""
        if self.tool is None:
            return
        self._drop_float()
        self._detail_drop()
        self.tool, self.picks, self.hover_pick = None, [], None
        self.draft, self.tool_pt, self.snap_mark = None, None, None
        self.pattern_note, self.pattern_pick = None, 0
        self.unsetCursor()
        if emit:
            self.tool_changed.emit(None)
            self.hint.emit("")
        self.update()

    def _detail_drop(self):
        """What the Detail View tool has so far (the centre, the detail view that follows the pointer) is taken away."""
        d, self.detail = self.detail, None
        if d is not None and d.get("float"):
            try:
                self.d.remove_view(d["float"])
            except Exception:                                      # noqa: BLE001
                pass

    def _drop_float(self):
        if self.float_annot is not None:
            try:
                self.d.remove_annot(self.float_annot)
            except Exception:                                      # noqa: BLE001
                pass
            self.float_annot = None

    def tool_cancel(self):
        """Esc: what is half done goes first (the dimension that follows the pointer, the first pick); then the tool ends."""
        if self.pattern_pick:
            self.pattern_pick = 0
            self.options_changed.emit()
            self.hint.emit(self._tool_hint(self.tool))
            self.update()
            return
        if self.tool == "note_pattern" and self.pattern_note is not None:
            self.pattern_note = None
            self.set_selected_annot(None)
            self.options_changed.emit()
            self.hint.emit(self._tool_hint(self.tool))
            return
        if self.detail is not None:
            self._detail_drop()
            self.hint.emit(self._tool_hint(self.tool))
            self.update()
            return
        if self.float_annot is not None or self.picks or self.draft:
            self._drop_float()
            self.picks, self.draft = [], None
            self.hint.emit(self._tool_hint(self.tool))
            self.update()
            return
        self.tool_end()

    def pick_at(self, x, y):
        """What the tool would take at a point of the sheet: (view id, ref) in the view's own frame, or None."""
        tol = PICK_PX / self.k
        vid = self.r.hit_view(x, y, tol)
        if vid is None:
            return None
        v = self.d.view(vid)
        s, (ox, oy) = v["scale"], v["origin"]
        pr = self.d.projection(v)
        q = ((x - ox) / s, (y - oy) / s)
        t = tol / s
        clip = self.d.clip_of(v)                                     # (a detail view shows what is inside its circle: only that can be picked)
        if self.tool in ("dim",):
            marks = [m for m in self.d.marks if m.get("view") == vid] if self.dim_type not in ("dia", "rad") else None        # a centerline, the cross of a center mark
            ref = A.pick(pr, q, t, points=self.dim_type in (None, "h", "v", "a"), marks=marks, s=s, clip=clip)        # a diameter, a radius or an angle is measured from lines and circles, not from corners
        elif self.tool == "center_mark":
            ref = A.pick(pr, q, t, clip=clip)
            if ref is not None and ref["k"] == "pt":                 # the centre of a circle or an arc counts
                ref = next((A.ref_of(e) for e in pr.vis if e["t"] in ("circle", "arc") and abs(e["c"][0] - ref["p"][0]) < 1e-6 and abs(e["c"][1] - ref["p"][1]) < 1e-6), None)
            if ref is not None and ref["k"] not in ("circle", "arc"):
                ref = None
        else:
            ref = A.pick(pr, q, t, points=False, clip=clip)
            if ref is not None and ref["k"] != "line":
                ref = None
        return (vid, ref) if ref is not None else None

    def _on_number(self, a, x, y):
        """True when a click at (x, y) is on the number of the dimension (the box of its digits, not its lines): dragging it then moves the whole dimension, the line with it."""
        try:
            shp = self.r.dim_shape(a)
            return A.number_distance(shp, (x, y), self.r.number_width(self.r.text_of(a))) <= 0.6
        except Exception:                                          # noqa: BLE001
            return False

    def _grab_of(self, a, x, y):
        """How far the pointer is from the part of the dimension that follows it (sheet mm): grabbed by its number, the number stays under the pointer instead of jumping to it."""
        try:
            ref = self.r.dim_shape(a).get("ref")
        except Exception:                                          # noqa: BLE001
            ref = None
        return (ref[0] - x, ref[1] - y) if ref is not None else (0.0, 0.0)

    def _tool_press(self, x, y):
        if self.tool == "detail":
            self._detail_press(x, y)
            return
        if self.tool == "note":
            self._note_press(x, y)
            return
        if self.tool == "table":
            self._table_press(x, y)
            return
        if self.tool == "balloon":
            self._balloon_press(x, y)
            return
        if self.tool in self.DRAW_TOOLS:
            self._draw_press(x, y)
            return
        if self.tool == "note_pattern":
            self._pattern_press(x, y)
            return
        hit = self.pick_at(x, y)
        if self.tool == "center_mark":
            if hit is None:
                self.hint.emit("That is not a circle or an arc.  Click one.")
                return
            self._add_mark(hit[0], [hit[1]])
        elif self.tool == "centerline":
            if hit is None:
                self.hint.emit("That is not a line.  Click a line.")
                return
            if self.picks and (self.picks[0][0] != hit[0]):
                self.picks = []
            if self.picks and A.same_ref(self.picks[0][1], hit[1]):
                return
            self.picks.append(hit)
            if len(self.picks) == 1:
                self.hint.emit("Click the second line, parallel to the first.")
                self.update()
                return
            vid, refs = self.picks[0][0], [pk[1] for pk in self.picks]
            if A.mark_kind_for(refs) is None:
                self.picks = [hit]
                self.hint.emit("Those two lines are not parallel.  Click another line, or start again from this one.")
                self.update()
                return
            self.picks = []
            self._add_mark(vid, refs)
        else:
            self._dim_press(hit, x, y)

    def _add_mark(self, vid, refs):
        try:
            m = self.d.add_mark(vid, refs)
        except Exception as ex:                                    # noqa: BLE001 (the document's own message)
            self.hint.emit(str(ex))
            return
        self.hint.emit(("Center mark" if m["type"] == "center_mark" else "Centerline") + " added.  " + self.TOOL_HINT[self.tool])
        self.changed.emit("mark")
        self.update()

    def _dim_press(self, hit, x, y):
        t = self.dim_type
        if t is None:
            self.hint.emit(self._tool_hint("dim"))
            return
        refs = [pk[1] for pk in self.picks]
        if self.float_annot is not None:
            extend = (hit is not None and len(self.picks) == 1 and hit[0] == self.picks[0][0] and not A.same_ref(refs[0], hit[1])
                      and A.dim_check(t, refs + [hit[1]]) == "ok")
            if extend:                                             # the first thing is measured to a second one
                self._drop_float()
                self.picks.append(hit)
                self._start_float(x, y)
                return
            self.d.place_annot(self.float_annot, (x, y))
            self.float_annot = None
            self.picks = []
            self.hint.emit("Dimension added.  " + self._tool_hint("dim"))
            self.changed.emit("dim")
            self.update()
            return
        if hit is None:
            self.hint.emit("Nothing to dimension there.  " + self._tool_hint("dim"))
            return
        if self.picks and hit[0] != self.picks[0][0]:
            self.picks = []                                        # the first pick was on another view: start again from this one
        if self.picks and A.same_ref(self.picks[0][1], hit[1]):
            return
        self.picks.append(hit)
        self._start_float(x, y)

    def _start_float(self, x, y):
        """The picks make a dimension of the chosen type (it follows the pointer), need one more, or do not fit (what to click instead is said)."""
        t = self.dim_type
        refs = [pk[1] for pk in self.picks]
        state = A.dim_check(t, refs)
        if state == "more":
            self.hint.emit(self._tool_hint("dim"))
            self.update()
            return
        if state == "bad":
            last = self.picks[-1:]
            keep = last if len(self.picks) > 1 and A.dim_check(t, [last[0][1]]) != "bad" else []
            self.picks = keep                                      # start again from this pick when it can be a first one
            self.hint.emit(f"That does not fit {A.DIM_LABEL[t]}: {A.DIM_NEED[t]}.")
            self.update()
            return
        kind, mode = A.dim_make(t, refs)
        try:
            dim = self.d.add_dim(self.picks[0][0], refs, kind, mode)
        except Exception as ex:                                    # noqa: BLE001
            self.hint.emit(str(ex))
            self.picks = []
            return
        self.float_annot = dim["id"]
        self.d.place_annot(dim["id"], (x, y))
        more = t in ("h", "v", "a") and len(refs) == 1
        self.hint.emit("Click where the dimension goes." + ("  Or click another point or line to measure to it." if more else ""))
        self.update()

    def _tool_move(self, x, y):
        if self.tool == "detail":
            self._detail_move(x, y)
            return
        if self.tool == "note_pattern":
            self.hover_pick = self.pick_at(x, y) if self.pattern_pick else None
        elif self.tool in self.DRAW_TOOLS:
            self.tool_pt = self._snap(x, y)
            self.snap_mark = self.tool_pt if self.tool_pt != (x, y) else None
        elif self.float_annot is not None and self.tool in ("note", "balloon"):
            self.d.place_item(self.float_annot, x, y)
            self.hover_pick = None
        elif self.tool in ("note", "balloon"):
            self.hover_pick = None
        elif self.float_annot is not None:
            self.d.place_annot(self.float_annot, (x, y))
            self.hover_pick = None
        else:
            hit = self.pick_at(x, y)
            self.hover_pick = hit
        self.update()

    # ---- the Detail View tool: the centre on a view, a point on the circle, then where the detail goes
    DETAIL_MIN = 2.0                                               # the smallest circle (radius on the sheet, mm)

    def _detail_press(self, x, y):
        d = self.detail
        tol = PICK_PX / self.k
        if d is None:
            vid = self.r.hit_view(x, y, tol)
            v = self.d.view(vid) if vid else None
            if v is None:
                self.hint.emit("That is not on a view.  Click the view the detail is of.")
                return
            if v["kind"] != "model":
                self.hint.emit("That is a detail view already.  Click the view it is a detail of, or another view." if v["kind"] == "detail" else "Put the view down first.")
                return
            s, (ox, oy) = v["scale"], v["origin"]
            q = ((x - ox) / s, (y - oy) / s)
            ref = A.pick(self.d.projection(v), q, tol / s, edges=False)            # (a corner, an end or the centre of a circle that is near: the circle is round that)
            if ref is not None:
                q = ref["p"]
            self.detail = {"par": vid, "c": (float(q[0]), float(q[1])), "float": None}
            self.hint.emit(self._tool_hint("detail"))
            self.update()
            return
        if not d.get("float"):
            try:
                par = self.d.view(d["par"])
            except DrawingError:
                self._detail_drop()
                return
            s, (ox, oy) = par["scale"], par["origin"]
            cx, cy = ox + s * d["c"][0], oy + s * d["c"][1]
            rs = math.hypot(x - cx, y - cy)
            if rs < self.DETAIL_MIN:
                self.hint.emit("Click farther from the centre: the circle is too small.")
                return
            try:
                v = self.d.add_detail(d["par"], d["c"], rs / s, pos=(x, y))
            except DrawingError as ex:
                self.hint.emit(str(ex))
                return
            d["float"] = v["id"]
            self.hint.emit(self._tool_hint("detail"))
            self.update()
            return
        vid = d["float"]                                                   # the click that puts it down
        try:
            self.d.center_view(vid, x, y)
        except DrawingError:
            return
        self.detail = None                                                 # (it stays: tool_end would take it away)
        self.tool_end()
        self.set_selected(vid)
        self.changed.emit("detail")
        self.update()

    def _detail_move(self, x, y):
        d = self.detail
        if d is not None and d.get("float"):
            try:
                self.d.center_view(d["float"], x, y)
            except DrawingError:
                pass
        self.update()

    def _paint_detail_tool(self, p, floor):
        """The centre that was clicked, and the circle that follows the pointer (the radius is as far as the pointer is from the centre)."""
        d = self.detail
        if d is None or d.get("float") or self.cursor_mm is None:
            return
        try:
            par = self.d.view(d["par"])
        except DrawingError:
            return
        H = self.sheet_h()
        s, (ox, oy) = par["scale"], par["origin"]
        cx, cy = ox + s * d["c"][0], oy + s * d["c"][1]
        r = math.hypot(self.cursor_mm[0] - cx, self.cursor_mm[1] - cy)
        pen = QPen(R.SELECT)
        pen.setWidthF(max(0.25, floor))
        pen.setDashPattern([6, 3])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, H - cy), r, r)
        half = 3.0 / self.k
        p.drawLine(QPointF(cx - half, H - cy), QPointF(cx + half, H - cy))
        p.drawLine(QPointF(cx, H - cy - half), QPointF(cx, H - cy + half))

    # ---- the pattern of a note
    def _pattern_pick_note(self, aid):
        """The note the pattern tool works on: selected, and given a first pattern if it has none."""
        self.pattern_note = aid
        self.set_selected_annot(aid)
        n = self.d.annot(aid)
        if not n.get("pattern"):
            self.d.set_pattern(aid)
            self.changed.emit("pattern")
        self.options_changed.emit()
        self.hint.emit("Set the direction, the spacing and the number of copies in the panel.  Click another note for another pattern.  Esc ends.")
        self.update()

    def _pattern_press(self, x, y):
        if self.pattern_pick:
            hit = self.pick_at(x, y)
            if hit is None:
                self.hint.emit("That is not a line of a view.  Click a line, or press Esc.")
                return
            ref = hit[1]
            ang = math.degrees(math.atan2(ref["b"][1] - ref["a"][1], ref["b"][0] - ref["a"][0])) % 180.0      # a line has no front end: 0 to 180, a negative spacing goes the other way
            ang = 0.0 if ang > 179.999999 else ang
            which, self.pattern_pick = self.pattern_pick, 0
            self.direction_picked.emit(which, ang)
            self.options_changed.emit()
            self.hint.emit("Direction taken from the line.  A negative spacing goes the other way.")
            return
        aid = self.r.hit_annot(x, y, PICK_PX / self.k)
        if aid is None or not any(n["id"] == aid for n in self.d.notes):
            self.hint.emit("That is not a note.  Click the note to repeat.")
            return
        self._pattern_pick_note(aid)

    # ---- notes, balloons, drawing items
    def _tip_at(self, x, y):
        """What a click at (x, y) points at on a view: (view id, the point in the view's frame, snapped) - snapped True when it is on a line of the view (the point is the nearest one of it);
        a point inside the view that is not near a line is (view id, point, False); None when it is on no view."""
        tol = PICK_PX / self.k
        vid = self.r.hit_view(x, y, tol)
        if vid is None:
            return None
        v = self.d.view(vid)
        s, (ox, oy) = v["scale"], v["origin"]
        q = ((x - ox) / s, (y - oy) / s)
        ref = A.pick(self.d.projection(v), q, tol / s, clip=self.d.clip_of(v))
        if ref is None:
            return (vid, q, False)
        return (vid, IT.snap_on(ref, q), True)

    def _snap(self, x, y):
        """The point a drawing tool takes for the pointer: a corner / end point of a view or an end of something drawn, when one is near; else the pointer."""
        tol = PICK_PX / self.k
        best, bd = None, tol
        for a in self.d.lines:
            for _n, q in IT.handles(a):
                dd = math.hypot(q[0] - x, q[1] - y)
                if dd <= bd:
                    best, bd = q, dd
        vid = self.r.hit_view(x, y, tol)
        if vid is not None:
            v = self.d.view(vid)
            s, (ox, oy) = v["scale"], v["origin"]
            ref = A.pick(self.d.projection(v), ((x - ox) / s, (y - oy) / s), tol / s, edges=False, clip=self.d.clip_of(v))
            if ref is not None:
                q = (ox + s * ref["p"][0], oy + s * ref["p"][1])
                dd = math.hypot(q[0] - x, q[1] - y)
                if dd <= bd:
                    best, bd = q, dd
        return (float(best[0]), float(best[1])) if best is not None else (x, y)

    def _note_press(self, x, y):
        o = self.opts
        if self.float_annot is not None:                                  # the text goes here
            self.d.place_item(self.float_annot, x, y)
            self.float_annot = None
            self.hint.emit("Note added.  " + self._tool_hint("note"))
            self.changed.emit("note")
            self.update()
            return
        lead = None
        if o.get("leader") in ("straight", "bent"):
            hit = self._tip_at(x, y)
            lead = {"kind": o["leader"], "view": hit[0], "p": hit[1]} if hit is not None else {"kind": o["leader"], "view": None, "p": (x, y)}
        try:
            n = self.d.add_note(o.get("text", ""), (x, y), o.get("size", IT.NOTE_SIZE), lead)
        except DrawingError as ex:
            self.hint.emit(str(ex))
            return
        if lead is None:
            self.hint.emit("Note added.  " + self._tool_hint("note"))
            self.changed.emit("note")
        else:
            self.float_annot = n["id"]
            self.hint.emit("Click where the text goes.")
        self.update()

    def _table_press(self, x, y):
        """A table (a bill of materials to fill in) is put down with its top-left corner here; the tool ends and the table is selected, so its cells are in the Details."""
        try:
            t = self.d.add_table((x, y))
        except DrawingError as ex:
            self.hint.emit(str(ex))
            return
        self.tool_end(emit=False)
        self.changed.emit("table")
        self.tool_changed.emit(None)
        self.set_selected_annot(t["id"])
        self.hint.emit("Table added.  Click a cell and type; the grip at its corner moves it.")
        self.update()

    def _balloon_press(self, x, y):
        if self.float_annot is not None:                                  # the circle goes here
            b = self.d.place_item(self.float_annot, x, y)
            self.float_annot = None
            self.opts["balloon"] = IT.bump_text(b["text"])
            self.options_changed.emit()
            self.hint.emit("Balloon added.  " + self.TOOL_HINT["balloon"])
            self.changed.emit("balloon")
            self.update()
            return
        hit = self._tip_at(x, y)
        if hit is None:
            self.hint.emit("Click on a view: a balloon points at something of it.")
            return
        try:
            b = self.d.add_balloon(hit[0], self.opts.get("balloon", "1"), hit[1], (x, y), hit[2])
        except DrawingError as ex:
            self.hint.emit(str(ex))
            return
        self.float_annot = b["id"]
        self.hint.emit("Click where the balloon goes.")
        self.update()

    def _draft_item(self, pts, pointer):
        """The drawing item the points so far make with the pointer as the next one (not in the document); None when they make nothing yet."""
        t = self.tool
        try:
            if t == "line" and len(pts) == 1:
                return IT.new_item("line", a=pts[0], b=pointer)
            if t == "rect" and len(pts) == 1:
                return IT.new_item("rect", a=pts[0], b=pointer)
            if t == "circle" and len(pts) == 1:
                return IT.new_item("circle", c=pts[0], through=pointer)
            if t == "arc" and len(pts) == 2:
                return IT.new_item("arc", c=pts[0], start=pts[1], end=pointer)
        except (KeyError, ValueError, IndexError):
            return None
        return None

    def _draw_press(self, x, y):
        pt = self._snap(x, y)
        pts = (self.draft["pts"] if self.draft else []) + [pt]
        t = self.tool
        need = self.DRAW_NEED[t]
        if len(pts) < need:
            self.draft = {"pts": pts}
            self.hint.emit(self.DRAW_STEP[t][len(pts) - 1])
            self.update()
            return
        if t == "circle":
            geo = {"c": pts[0], "through": pts[1]}
        elif t == "arc":
            geo = {"c": pts[0], "start": pts[1], "end": pts[2]}
        else:
            geo = {"a": pts[0], "b": pts[1]}
        try:
            self.d.add_item(t, **geo)
        except DrawingError as ex:
            self.hint.emit(str(ex))
            self.draft = {"pts": pts[:-1]}
            self.update()
            return
        self.draft = {"pts": [pt]} if t == "line" else None                # a line carries on from its end
        self.hint.emit(("Line added.  Click the next end, or press Esc." if t == "line" else {"rect": "Rectangle", "circle": "Circle", "arc": "Arc"}[t] + " added.  " + self.TOOL_HINT[t]))
        self.changed.emit("draw")
        self.update()

    def _paint_tool(self, p):
        if not self.tool:
            return
        floor = MIN_LINE_PX / self.k
        if self.tool == "detail":
            self._paint_detail_tool(p, floor)
            return
        if self.tool in self.DRAW_TOOLS:
            self._paint_draft(p, floor)
            return
        for vid, ref in self.picks:
            self.r.paint_ref(p, vid, ref, R.SELECT, 0.9, floor)
        if self.hover_pick is not None and not any(vid == self.hover_pick[0] and A.same_ref(ref, self.hover_pick[1]) for vid, ref in self.picks):
            self.r.paint_ref(p, self.hover_pick[0], self.hover_pick[1], R.HOVER, 0.9, floor)

    def _paint_draft(self, p, floor):
        H = self.sheet_h()
        if self.draft and self.tool_pt is not None:
            pts = self.draft["pts"]
            it = self._draft_item(pts, self.tool_pt)
            if self.tool == "arc" and len(pts) == 2:                        # the radius to the start is shown with the arc
                self.r.paint_shape(p, IT.item_shape({"type": "line", "p": [list(pts[0]), list(pts[1])]}), R.GHOST, floor)
            elif self.tool == "arc" and len(pts) == 1:
                it = IT.new_item("line", a=pts[0], b=self.tool_pt)
            if it is not None:
                self.r.paint_shape(p, IT.item_shape(it), R.SELECT, floor)
        if self.snap_mark is not None:
            x, y = self.snap_mark
            half = 3.5 / self.k
            pen = QPen(R.SELECT)
            pen.setWidthF(max(0.15, floor))
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(x - half, H - y - half, 2 * half, 2 * half))

    # ---- painting
    def paintEvent(self, ev):
        self.te.sync_editor()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), CANVAS)
        w, h = self.d.sheet_dims()
        sheet = QRectF(self.pan.x(), self.pan.y(), w * self.k, h * self.k)
        p.fillRect(sheet.translated(4, 5), SHADOW)
        p.fillRect(sheet, SHEET)
        p.setPen(QPen(QColor("#7d8799"), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(sheet)
        p.save()
        p.setClipRect(sheet)
        p.translate(self.pan)
        p.scale(self.k, self.k)
        ghost = (self.float_id,) if self.float_id is not None else ()
        if self.detail is not None and self.detail.get("float"):          # (the detail view that follows the pointer)
            ghost = ghost + (self.detail["float"],)
        self.r.paint(p, min_px=MIN_LINE_PX, selected=(self.sel,) if self.sel and self.sel not in ghost else (), hover=self.hover if not self.drag else None, ghost=ghost,
                     sel_annot=self.sel_annot, hover_annot=self.hover_annot if not self.drag else None, float_annot=self.float_annot)
        if self.sel_annot is not None and not self.tool:
            try:
                self.r.paint_handles(p, self.d.annot(self.sel_annot), MIN_LINE_PX / self.k, self.k)
            except DrawingError:
                pass
        self._paint_tool(p)
        self.te.paint(p, self.sheet_h())
        p.restore()
        if not self.d.views and self.float_id is None:
            self._empty(p, sheet)
        p.end()

    def _empty(self, p, sheet):
        f = QFont(self.font())
        f.setPointSizeF(11)
        p.setFont(f)
        p.setPen(QColor("#9aa3b2"))
        text = "Nothing on the sheet yet.\nOpen Model View, pick a model and a view, then click here to place it." if self.d.models else \
               "Nothing on the sheet yet.\nAdd a part or an assembly (Models), then place a view of it."
        p.drawText(sheet, Qt.AlignmentFlag.AlignCenter, text)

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
        if ev.button() == Qt.MouseButton.RightButton:
            if self.tool:
                self.tool_cancel()
            elif self.mode != "select":
                self.end_place()
            else:
                x, y = self.to_sheet(pos)
                self.te.context_menu(x, y, ev.globalPosition().toPoint())
            return
        if ev.button() != Qt.MouseButton.LeftButton:
            return
        x, y = self.to_sheet(pos)
        if self.tool:
            self._tool_press(x, y)
            return
        if self.mode != "select":
            self._follow((x, y))
            self._drop()
            return
        h = self._handle_at(x, y)
        if h is not None:                                                  # a square on the selected item: drag it to change the item
            self.drag = {"item": self.sel_annot, "handle": h, "last": (x, y), "moved": False}
            self.setCursor(Qt.CursorShape.CrossCursor)
            return
        if self.te.press(x, y, ev):                                        # a table: its cells, strips, "+" and grip
            return
        self.te.close_edit(commit=True)
        aid = self.r.hit_annot(x, y, PICK_PX / self.k)
        if aid is not None:
            self.set_selected_annot(aid)
            a = next((a for a in self.d.dims if a["id"] == aid), None)
            if a is not None:
                on_num = self._on_number(a, x, y)
                self.drag = {"aid": aid, "moved": False, "text": on_num, "grab": self._grab_of(a, x, y) if on_num else (0.0, 0.0)}
                self.setCursor(Qt.CursorShape.SizeAllCursor)
            elif any(b["id"] == aid for b in self.d.notes + self.d.balloons + self.d.lines + self.d.tables):
                self.drag = {"item": aid, "handle": None, "last": (x, y), "moved": False}
                self.setCursor(Qt.CursorShape.SizeAllCursor)
            return
        self.set_selected_annot(None)
        vid = self.r.hit_view(x, y, PICK_PX / self.k)
        self.set_selected(vid)
        if vid:
            self.drag = {"vid": vid, "last": (x, y), "moved": False}
            self.setCursor(Qt.CursorShape.SizeAllCursor)

    def _handle_at(self, x, y):
        """The name of the handle of the selected item under the pointer, None when there is none."""
        if not self.sel_annot:
            return None
        try:
            a = self.d.annot(self.sel_annot)
        except DrawingError:
            return None
        tol = 5.0 / self.k
        best, bd = None, tol
        for name, (hx, hy) in self.r.handles_of(a):
            dd = math.hypot(hx - x, hy - y)
            if dd <= bd:
                best, bd = name, dd
        return best

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton and not self.tool and self.mode == "select":
            x, y = self.to_sheet(ev.position())
            self.drag = None
            if self.te.double_click(x, y):                                 # a cell of a table: its text is typed in
                return
            aid = self.r.hit_annot(x, y, PICK_PX / self.k)
            if aid is not None and any(b["id"] == aid for b in self.d.notes + self.d.balloons + self.d.dims):
                self.drag = None
                self.set_selected_annot(aid)
                self.edit_requested.emit(aid)
                return
        super().mouseDoubleClickEvent(ev)

    def mouseMoveEvent(self, ev):
        pos = ev.position()
        x, y = self.to_sheet(pos)
        self.cursor_mm = (x, y)
        self.coords.emit(x, y)
        if self.drag and "pan" in self.drag:
            last = self.drag["pan"]
            self.pan = QPointF(self.pan.x() + pos.x() - last.x(), self.pan.y() + pos.y() - last.y())
            self.drag["pan"] = pos
            self.fitted = False
            self.update()
            return
        if self.te.pick is not None and not self.drag:                      # the button is down on cells, a row or a column of a table: the pick grows
            self.te.move(x, y, ev)
            return
        if self.drag and "aid" in self.drag:
            try:
                a = self.d.annot(self.drag["aid"])
                keep = {k: a[k] for k in ("t", "dist", "side", "mode") if k in a}
                gx, gy = self.drag.get("grab", (0.0, 0.0))
                self.d.place_annot(a["id"], (x + gx, y + gy), number=bool(self.drag["text"]))      # (an angle held by its number: the number slides along the arc)
                if a["type"] == "linear":
                    if self.drag["text"]:                          # grabbed by the number: the whole dimension moves with it; Shift holds the line and slides the number along it
                        if ev.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                            for k in ("dist", "side", "mode"):
                                a[k] = keep[k]
                    else:                                          # grabbed by a line: the line moves, the number keeps its place along it
                        a["t"] = keep["t"]
                self.drag["moved"] = True
            except Exception:                                      # noqa: BLE001
                pass
            self.update()
            return
        if self.drag and "item" in self.drag:
            dr = self.drag
            try:
                if dr["handle"] is None:
                    self.d.move_item(dr["item"], x - dr["last"][0], y - dr["last"][1])
                    dr["last"] = (x, y)
                elif dr["handle"] == "tip":
                    self.d.set_tip(dr["item"], x, y, hit=self._tip_at(x, y))
                else:
                    self.d.drag_handle(dr["item"], dr["handle"], self._snap(x, y))
                dr["moved"] = True
            except DrawingError:
                pass
            self.update()
            return
        if self.drag and "vid" in self.drag:
            lx, ly = self.drag["last"]
            if abs(x - lx) > 0 or abs(y - ly) > 0:
                self.d.shift_view(self.drag["vid"], x - lx, y - ly)
                self.drag["last"] = (x, y)
                self.drag["moved"] = True
                self.update()
            return
        if self.tool:
            self._tool_move(x, y)
            return
        if self.mode != "select":
            self._follow((x, y))
            return
        if self.te.move(x, y, ev):                                         # over a table: its strips and "+" show
            if self.hover_annot is not None or self.hover is not None:
                self.hover_annot, self.hover = None, None
                self.update()
            return
        ha = self.r.hit_annot(x, y, PICK_PX / self.k)
        if ha != self.hover_annot:
            self.hover_annot = ha
            self.update()
        h = None if ha is not None else self.r.hit_view(x, y, PICK_PX / self.k)
        if h != self.hover:
            self.hover = h
            self.update()

    def mouseReleaseEvent(self, ev):
        self.te.release()
        if self.drag:
            moved = self.drag.get("moved")
            self._last_drag, self.drag = self.drag, None
            self.unsetCursor()
            if self.mode != "select":
                self.setCursor(Qt.CursorShape.CrossCursor)
            if moved:
                self.changed.emit("annot_move" if ("aid" in (self._last_drag or {}) or "item" in (self._last_drag or {})) else "move")
            self.update()

    def leaveEvent(self, ev):
        self.te.leave()
        if self.hover is not None:
            self.hover = None
            self.update()

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_Space and not ev.isAutoRepeat():
            self.space = True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        if self.mode == "select" and not self.tool and self.te.key(ev):    # a picked cell of a table takes the keys first
            return
        if ev.key() == Qt.Key.Key_Escape:
            if self.tool:
                self.tool_cancel()
            elif self.mode != "select":
                self.end_place()
            else:
                self.set_selected(None)
                self.set_selected_annot(None)
            return
        if ev.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.mode == "select" and (self.sel or self.sel_annot):
            self.delete_selected()
            return
        if ev.key() == Qt.Key.Key_F and self.mode == "select":
            self.fit()
            return
        super().keyPressEvent(ev)

    def focusNextPrevChild(self, nxt):
        """Tab belongs to the table while a cell is picked: it moves to the next cell instead of leaving the sheet."""
        if self.te.active() and self.mode == "select" and not self.tool:
            return False
        return super().focusNextPrevChild(nxt)

    def event(self, ev):
        """The keys the table uses are not left to the shortcuts of the window (Delete, Backspace, Tab, Ctrl+C / X / V ...) while a cell is picked."""
        if ev.type() == QEvent.Type.ShortcutOverride and self.te.active() and self.mode == "select" and not self.tool and self.te.wants(ev):
            ev.accept()
            return True
        return super().event(ev)

    def keyReleaseEvent(self, ev):
        if ev.key() == Qt.Key.Key_Space and not ev.isAutoRepeat():
            self.space = False
            if not self.drag:
                self.unsetCursor()
                if self.mode != "select":
                    self.setCursor(Qt.CursorShape.CrossCursor)
            return
        super().keyReleaseEvent(ev)

    def delete_selected(self):
        if self.sel_annot:
            aid = self.sel_annot
            self.sel_annot = None
            self.te.reset()
            try:
                gone = self.d.remove_annot(aid)
            except Exception:                                      # noqa: BLE001
                return False
            self.annot_selected.emit(None)
            self.changed.emit("annot_delete")
            if gone:
                self.hint.emit(A.deleted_text(len(gone)))
            self.update()
            return True
        if not self.sel:
            return False
        vid = self.sel
        self.sel = None
        self.d.remove_view(vid)
        self.selection_changed.emit(None)
        self.changed.emit("delete")
        self.update()
        return True
