"""dr_tabledit.py - editing a table where it lies on the sheet (DRW-6): the cells are selected, typed in, copied, pasted and cleared on the canvas itself, rows and columns are added with a
"+" that shows on the rules at the left and the top of the table, a whole row or column is picked by its grip in the strip beside it and taken away with a right click.  The Details only
hold the looks of the picked cells (family, size, bold, italic, underline, colour, highlight, alignment) and the width of a column.

    TableEditor(canvas)       one for the canvas; the canvas hands it the mouse and the keys while no tool is open (press / move / release / double_click / key / context_menu) and asks it to paint
                              its overlay (paint) - the overlay is never in a PDF: it is drawn by the canvas, not by the renderer
    te.tid                    the table that is being worked in (the selected annotation when it is a table), te.kind None (the whole table is selected: Delete takes it away) | "cells" | "rows" | "cols"
    te.a, te.b                the corner the pick started at and the cell it reaches to: (row, column) each; the picked cells are the box between them (a row or a column: the whole of it)
    te.cells()                the picked cells [(row, column)]; all the cells of the table when none is picked
    te.zone(t, x, y)          what is under a sheet point: ("cell", r, c) | ("border",) | ("grip",) | ("row", r) | ("col", c) | ("plus_row", i) | ("plus_col", j) | None
    te.start_edit(r, c, text) a text box over the cell: Enter / Tab / the arrows keep it and move on, Esc drops it, a click elsewhere keeps it
    te.menu_items() / te.do(name)     what the right click offers, and doing one of them
    te.merge() / te.unmerge()         the picked cells joined into one (a title row), or the merged cells in the pick taken apart; te.can_merge() / te.can_unmerge() (DRW-12)
    te.apply_format(**style) / te.format_state()      the looks of the picked cells (one undo step); what the picked cells look like now (for the buttons of the Details)

Every change goes through the document and ends with canvas.changed("table"): one step to undo, which is how the tab already commits the Details' edits.
"""
from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPen
from PyQt6.QtWidgets import QLineEdit, QMenu

import dr_items as IT
from dr_model import DrawingError

GUT_PX = 11.0                      # the strips beside a table (rows on the left, columns above): their width on the screen
PLUS_PX = 7.0                      # the radius of the "+"
EDGE_PX = 3.0                      # a table is moved by its outer rules: this close to them
ACCENT = QColor("#2f6fed")
SEL_FILL = QColor(47, 111, 237, 46)
GUT_FILL, GUT_LINE, GUT_SEL = QColor("#ffffff"), QColor("#b2b8c0"), QColor("#cfe3fb")
NAV = {Qt.Key.Key_Left: (0, -1), Qt.Key.Key_Right: (0, 1), Qt.Key.Key_Up: (-1, 0), Qt.Key.Key_Down: (1, 0)}


class TableEditor(QObject):
    changed = pyqtSignal()                     # what is picked (or what the picked cells look like) changed: the Details show it

    def __init__(self, canvas):
        super().__init__(canvas)
        self.cv = canvas
        self.tid = None
        self.kind = None
        self.a = self.b = (0, 0)
        self.hover_tid = None
        self.hover = None
        self.edit = None                       # {"tid", "r", "c", "w": QLineEdit}
        self.pick = None                       # while the mouse is down on cells, rows or columns: "cells" | "rows" | "cols"
        self._cur = False                      # the pointer's shape was changed by a zone of a table

    # ------------------------------------------------------------------------------------------------------------------------ what is there
    def table(self, tid=None):
        tid = tid or self.tid
        if tid is None:
            return None
        try:
            return self.cv.d.table(tid)
        except DrawingError:
            return None

    def layout(self, t):
        return IT.table_layout(t, self.cv.r.metrics)

    def active(self):
        """True while a cell is picked or typed in: the keys go to the table (Tab does not leave the sheet)."""
        return self.tid is not None and (self.kind is not None or self.edit is not None)

    def box(self):
        """(r0, c0, r1, c1) of the picked cells; None when none is picked."""
        t = self.table()
        if t is None or self.kind is None:
            return None
        nr, nc = len(t["rows"]), len(t["rows"][0])
        r0, r1 = sorted((self.a[0], self.b[0]))
        c0, c1 = sorted((self.a[1], self.b[1]))
        bx = max(0, r0), max(0, c0), min(nr - 1, r1), min(nc - 1, c1)
        return IT.expand_box(t, bx) if self.kind == "cells" else bx            # (cells that touch a merged cell pick all of it)

    def cells(self):
        """The cells that are seen in the pick (a merged cell is one; the cells under it are not): all the table's when none is picked."""
        t = self.table()
        if t is None:
            return []
        return IT.visible_cells(t, self.box())

    def reset(self):
        self.close_edit(commit=True)
        was = self.tid is not None or self.kind is not None
        self.tid, self.kind, self.pick = None, None, None
        if was:
            self.changed.emit()

    def on_annot_selected(self, aid):
        """The canvas selected something: a table becomes the one worked in (nothing picked in it yet); anything else ends the work."""
        if aid is not None and self.table(aid) is not None:
            if aid != self.tid:
                self.close_edit(commit=True)
                self.tid, self.kind, self.a, self.b = aid, None, (0, 0), (0, 0)
                self.changed.emit()
        else:
            self.reset()

    def sync(self):
        """The document changed (an edit, an undo): what is picked is kept inside the table; a table that is gone ends the work."""
        if self.tid is None:
            return
        t = self.table()
        if t is None:
            self.reset()
            return
        self.hover_tid, self.hover = None, None                     # (the rules moved: the next movement of the pointer finds what is under it)
        nr, nc = len(t["rows"]), len(t["rows"][0])
        cl = lambda p: (min(max(p[0], 0), nr - 1), min(max(p[1], 0), nc - 1))
        self.a, self.b = cl(self.a), cl(self.b)
        if self.kind == "rows":
            self.a, self.b = (self.a[0], 0), (self.b[0], nc - 1)
        elif self.kind == "cols":
            self.a, self.b = (0, self.a[1]), (nr - 1, self.b[1])
        if self.edit is not None and (self.edit["r"] >= nr or self.edit["c"] >= nc):
            self.close_edit(commit=False)
        self.sync_editor()
        self.changed.emit()

    # ------------------------------------------------------------------------------------------------------------------------ where a point is
    def _tol(self, lay):
        k = self.cv.k
        return min(PLUS_PX / k, 0.3 * min(lay["rowhs"])), min(PLUS_PX / k, 0.3 * min(lay["colw"]))

    def zone(self, t, x, y, full=True):
        """What a sheet point (x, y) is on, for the table `t`: see the header.  Only a table that is picked or under the pointer has its strips and its "+" (full); any other has its cells and its border."""
        lay = self.layout(t)
        xs, ys = lay["xs"], lay["ys"]
        k = self.cv.k
        g, edge = GUT_PX / k, EDGE_PX / k
        left, right, top, bottom = xs[0], xs[-1], ys[0], ys[-1]
        tr, tc = self._tol(lay)
        if full and left - g <= x < left and top < y <= top + g:
            return ("grip",)
        if full and left - g <= x < left and bottom - tr <= y <= top + tr:
            i = min(range(len(ys)), key=lambda q: abs(ys[q] - y))
            if abs(ys[i] - y) <= tr:
                return ("plus_row", i)
            if bottom <= y <= top:
                return ("row", max(q for q in range(len(ys) - 1) if y <= ys[q] + 1e-12))
        if full and top < y <= top + g and left - tc <= x <= right + tc:
            j = min(range(len(xs)), key=lambda q: abs(xs[q] - x))
            if abs(xs[j] - x) <= tc:
                return ("plus_col", j)
            if left <= x <= right:
                return ("col", max(q for q in range(len(xs) - 1) if x >= xs[q] - 1e-12))
        if left <= x <= right and bottom <= y <= top:
            if x - left <= edge or right - x <= edge or top - y <= edge or y - bottom <= edge:
                return ("border",)
            r, c = IT.cell_at(t, (x, y), self.cv.r.metrics)
            return ("cell", r, c)
        return None

    def table_at(self, x, y):
        """(table, zone) of the top-most table that has something under the point; (None, None) when there is none."""
        order = list(reversed(self.cv.d.tables))
        if self.tid is not None:                                    # the one being worked in is looked at first
            order.sort(key=lambda t: t["id"] != self.tid)
        for t in order:
            z = self.zone(t, x, y, full=t["id"] in (self.tid, self.hover_tid))
            if z is not None:
                return t, z
        return None, None

    # ------------------------------------------------------------------------------------------------------------------------ the mouse
    def press(self, x, y, ev):
        """A left click with no tool open.  -> True when it was for a table (the canvas does nothing more with it)."""
        t, z = self.table_at(x, y)
        if t is None:
            return False
        cv = self.cv
        self.close_edit(commit=True)
        t = self.table(t["id"]) or t
        if self.tid != t["id"]:
            cv.set_selected_annot(t["id"])
        shift = bool(ev.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        nr, nc = len(t["rows"]), len(t["rows"][0])
        kind = z[0]
        if kind in ("grip", "border"):
            self.kind = None
            self.changed.emit()
            cv.drag = {"item": t["id"], "handle": None, "last": (x, y), "moved": False}
            cv.setCursor(Qt.CursorShape.SizeAllCursor)
        elif kind == "plus_row":
            self.insert("row", z[1], 1, pick="cell")
        elif kind == "plus_col":
            self.insert("col", z[1], 1, pick="cell")
        elif kind == "row":
            self._pick("rows", (z[1], 0), (z[1], nc - 1), shift)
        elif kind == "col":
            self._pick("cols", (0, z[1]), (nr - 1, z[1]), shift)
        else:
            self._pick("cells", (z[1], z[2]), (z[1], z[2]), shift)
        cv.update()
        return True

    def _pick(self, kind, a, b, shift):
        """A click on cells, a row strip or a column strip: it picks them; with Shift the pick that was there grows to it."""
        if shift and self.kind == kind:
            self.b = b
        else:
            self.kind, self.a, self.b = kind, a, b
        self.pick = kind
        self.sync()

    def move(self, x, y, ev):
        """The pointer moved (no tool).  While the button is down on cells, rows or columns the pick grows; otherwise the table under the pointer shows its strips.  -> True when the canvas has nothing more to do."""
        cv = self.cv
        if self.pick is not None and cv.drag is None:
            t = self.table()
            if t is None:
                return False
            lay = self.layout(t)
            nr, nc = len(t["rows"]), len(t["rows"][0])
            xs, ys = lay["xs"], lay["ys"]
            c = min(max(max((q for q in range(nc) if x >= xs[q] - 1e-12), default=0), 0), nc - 1)
            r = min(max(max((q for q in range(nr) if y <= ys[q] + 1e-12), default=0), 0), nr - 1)
            if self.pick == "cells":
                nb = (r, c)
            elif self.pick == "rows":
                nb = (r, nc - 1)
            else:
                nb = (nr - 1, c)
            if nb != self.b:
                self.b = nb
                self.sync()
                cv.update()
            return True
        if cv.drag is not None:
            return False
        t, z = self.table_at(x, y)
        tid = t["id"] if t is not None else None
        if tid != self.hover_tid or z != self.hover:
            self.hover_tid, self.hover = tid, z
            cv.update()
        if z is None:
            if self._cur:
                self._cur = False
                cv.unsetCursor()
            return False
        shape = {"plus_row": Qt.CursorShape.PointingHandCursor, "plus_col": Qt.CursorShape.PointingHandCursor, "grip": Qt.CursorShape.SizeAllCursor, "border": Qt.CursorShape.SizeAllCursor,
                 "row": Qt.CursorShape.PointingHandCursor, "col": Qt.CursorShape.PointingHandCursor}.get(z[0], Qt.CursorShape.ArrowCursor)
        cv.setCursor(shape)
        self._cur = True
        return True

    def release(self):
        self.pick = None

    def leave(self):
        if self.hover_tid is not None or self.hover is not None:
            self.hover_tid, self.hover = None, None
            self.cv.update()
        self._cur = False

    def double_click(self, x, y):
        """A double click on a cell: its text is typed in.  -> True when it was a cell of a table."""
        t, z = self.table_at(x, y)
        if t is None or z[0] != "cell":
            return False
        if self.tid != t["id"]:
            self.cv.set_selected_annot(t["id"])
        self.kind, self.a, self.b = "cells", (z[1], z[2]), (z[1], z[2])
        self.start_edit(z[1], z[2])
        return True

    # ------------------------------------------------------------------------------------------------------------------------ the keys
    def key(self, ev):
        """A key while a table is worked in and no tool is open.  -> True when the table took it."""
        if self.tid is None or self.table() is None or self.edit is not None:
            return False
        k, mods = ev.key(), ev.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        if ctrl and k == Qt.Key.Key_A:
            t = self.table()
            self.kind, self.a, self.b = "cells", (0, 0), (len(t["rows"]) - 1, len(t["rows"][0]) - 1)
            self.sync()
            self.cv.update()
            return True
        if self.kind is None:
            if k == Qt.Key.Key_Escape:
                return False
            return False
        if ctrl and k in (Qt.Key.Key_C, Qt.Key.Key_X):
            self.copy()
            if k == Qt.Key.Key_X:
                self.clear()
            return True
        if ctrl and k == Qt.Key.Key_V:
            self.paste()
            return True
        if ctrl and k in (Qt.Key.Key_B, Qt.Key.Key_I, Qt.Key.Key_U):
            self.toggle({Qt.Key.Key_B: "bold", Qt.Key.Key_I: "italic", Qt.Key.Key_U: "underline"}[k])
            return True
        if k == Qt.Key.Key_Escape:
            self.kind = None
            self.sync()
            self.cv.update()
            return True
        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.clear()
            return True
        if k in NAV:
            self.step(*NAV[k], extend=shift)
            return True
        if k in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self.step(0, -1 if (k == Qt.Key.Key_Backtab or shift) else 1, wrap=True)
            return True
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2):
            r, c = self.anchor()
            self.start_edit(r, c)
            return True
        txt = ev.text()
        if txt and not ctrl and not (mods & Qt.KeyboardModifier.AltModifier) and txt.isprintable() and k != Qt.Key.Key_Space:
            r, c = self.anchor()
            self.start_edit(r, c, txt)
            return True
        return False

    def wants(self, ev):
        """True for a key that key() takes while cells are picked (the window's shortcuts must leave it alone)."""
        if self.tid is None or self.edit is not None or self.table() is None:
            return False
        k, mods = ev.key(), ev.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        if ctrl:
            return k in (Qt.Key.Key_A, Qt.Key.Key_C, Qt.Key.Key_X, Qt.Key.Key_V, Qt.Key.Key_B, Qt.Key.Key_I, Qt.Key.Key_U) and (k == Qt.Key.Key_A or self.kind is not None)
        if self.kind is None:
            return False
        if k in NAV or k in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2, Qt.Key.Key_Delete, Qt.Key.Key_Backspace, Qt.Key.Key_Escape):
            return True
        txt = ev.text()
        return bool(txt) and txt.isprintable() and k != Qt.Key.Key_Space and not (mods & Qt.KeyboardModifier.AltModifier)

    def anchor(self):
        """The cell that typing goes to: the one the pick ended at; of a picked row or column, its first cell."""
        bx = self.box()
        if bx is None:
            return self.b
        if self.kind == "rows":
            rc = bx[0], 0
        elif self.kind == "cols":
            rc = 0, bx[1]
        else:
            rc = self.b
        return self._top_left(rc)

    def _top_left(self, rc):
        """The cell that holds the text of the cell rc: its own, or the top-left cell of the merged cell it is part of."""
        t = self.table()
        mg = IT.merge_at(t, rc[0], rc[1]) if t is not None else None
        return (mg[0], mg[1]) if mg else rc

    def step(self, dr, dc, extend=False, wrap=False):
        """Moves the picked cell (or the end of the pick when extending) by (dr, dc); with wrap, past the end of a row it goes to the next one, and past the last cell it adds a row."""
        t = self.table()
        if t is None:
            return
        nr, nc = len(t["rows"]), len(t["rows"][0])
        r, c = self.b
        mg = IT.merge_at(t, r, c)
        if mg is not None:                                          # (a merged cell is left by the edge that is on the way)
            r = mg[2] if dr > 0 else mg[0] if dr < 0 else r
            c = mg[3] if dc > 0 else mg[1] if dc < 0 else c
        r, c = r + dr, c + dc
        if wrap:
            if c >= nc:
                c, r = 0, r + 1
            elif c < 0:
                c, r = nc - 1, r - 1
        if r >= nr and wrap and nr < IT.TABLE_MAX_ROWS:
            if self.insert("row", nr, 1, pick=None):
                t = self.table()
                nr = len(t["rows"])
        r, c = min(max(r, 0), nr - 1), min(max(c, 0), nc - 1)
        if extend:
            self.b = (r, c)
            if self.kind != "cells":
                self.kind = "cells"
        else:
            self.kind, self.a, self.b = "cells", (r, c), (r, c)
        self.sync()
        self.cv.update()

    # ------------------------------------------------------------------------------------------------------------------------ typing in a cell
    def start_edit(self, r, c, text=None):
        """A text box over the cell (r, c); `text` replaces what the cell says (typing over a picked cell), without it the cell's own text is there and can be changed."""
        t = self.table()
        if t is None or not (0 <= r < len(t["rows"]) and 0 <= c < len(t["rows"][0])):
            return False
        self.close_edit(commit=True)
        t = self.table()
        r, c = self._top_left((r, c))                              # (a merged cell says what its top-left cell says)
        w = QLineEdit(self.cv)
        w.setFrame(False)
        w.setText(t["rows"][r][c] if text is None else text)
        w.setMaxLength(IT.TABLE_CELL_CHARS)
        w.installEventFilter(self)
        w.textChanged.connect(lambda _t: self.sync_editor())
        self.edit = {"tid": t["id"], "r": r, "c": c, "w": w}
        self.kind, self.a, self.b = "cells", (r, c), (r, c)
        self.sync_editor()
        w.show()
        w.setFocus()
        w.deselect()
        w.setCursorPosition(len(w.text()))
        self.changed.emit()
        return True

    def sync_editor(self):
        """The text box sits over its cell, as big as the cell (more when the text is longer), in the cell's own look: it follows the pan and the zoom."""
        e = self.edit
        if e is None:
            return
        t = self.table(e["tid"])
        if t is None or not (e["r"] < len(t["rows"]) and e["c"] < len(t["rows"][0])):
            self.close_edit(commit=False)
            return
        lay = self.layout(t)
        r, c = e["r"], e["c"]
        st, cm = lay["styles"][r][c], lay["cm"][r][c]
        k = self.cv.k
        mg = IT.merge_at(t, r, c)
        r1, c1 = (mg[2], mg[3]) if mg else (r, c)
        p0 = self.cv.to_screen(lay["xs"][c], lay["ys"][r])
        w = e["w"]
        px = max(7, int(round(cm.em * k)))
        pad = max(2, int(round(0.6 * cm.em * k)))
        look = (px, st["font"], st["bold"], st["italic"], st["underline"], st["align"], st["fill"], st["color"], pad)
        if e.get("look") != look:
            e["look"] = look
            f = QFont(st["font"]) if st["font"] else QFont()
            f.setPixelSize(px)
            f.setBold(st["bold"])
            f.setItalic(st["italic"])
            f.setUnderline(st["underline"])
            e["font"] = f
            w.setFont(f)
            w.setAlignment({"left": Qt.AlignmentFlag.AlignLeft, "center": Qt.AlignmentFlag.AlignHCenter, "right": Qt.AlignmentFlag.AlignRight}[st["align"]] | Qt.AlignmentFlag.AlignVCenter)
            # (the font is in the style sheet too: a widget with a style sheet takes its font from it)
            w.setStyleSheet("QLineEdit { font-family: '%s'; font-size: %dpx; font-weight: %s; font-style: %s; text-decoration: %s; background: %s; color: %s; border: 2px solid #2f6fed; "
                            "padding: 0 %dpx; selection-background-color: #9bb8f2; selection-color: #10204d; }"
                            % (f.family().replace("'", ""), px, "bold" if st["bold"] else "normal", "italic" if st["italic"] else "normal", "underline" if st["underline"] else "none",
                               st["fill"] or "#ffffff", st["color"] or "#10204d", pad))
        need = QFontMetrics(e["font"]).horizontalAdvance(w.text() + "  ") + 2 * pad + 4
        geo = (int(round(p0.x())), int(round(p0.y())), int(max((lay["xs"][c1 + 1] - lay["xs"][c]) * k, need)), int(max((lay["ys"][r] - lay["ys"][r1 + 1]) * k, px + 6)))
        if (w.x(), w.y(), w.width(), w.height()) != geo:
            w.setGeometry(*geo)

    def eventFilter(self, obj, ev):
        e = self.edit
        if e is None or obj is not e["w"]:
            return False
        if ev.type() == QEvent.Type.KeyPress:
            k, mods = ev.key(), ev.modifiers()
            shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.close_edit(commit=True, move=(-1, 0) if shift else (1, 0))
                return True
            if k in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                self.close_edit(commit=True, move=(0, -1) if (k == Qt.Key.Key_Backtab or shift) else (0, 1), wrap=True)
                return True
            if k == Qt.Key.Key_Escape:
                self.close_edit(commit=False)
                return True
            if k in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                self.close_edit(commit=True, move=(-1, 0) if k == Qt.Key.Key_Up else (1, 0))
                return True
        elif ev.type() == QEvent.Type.FocusOut:
            self.close_edit(commit=True, refocus=False)
        return False

    def close_edit(self, commit=True, move=None, wrap=False, refocus=True):
        """Ends the typing: the text is kept (one step to undo) or dropped; `move` goes to the next cell."""
        e = self.edit
        if e is None:
            return
        self.edit = None
        w = e["w"]
        text = w.text()
        w.removeEventFilter(self)
        w.hide()
        w.deleteLater()
        if refocus:
            self.cv.setFocus()
        t = self.table(e["tid"])
        if commit and t is not None and 0 <= e["r"] < len(t["rows"]) and 0 <= e["c"] < len(t["rows"][0]) and IT.clean_cell(text) != t["rows"][e["r"]][e["c"]]:
            self._do(lambda: self.cv.d.set_table_cells(e["tid"], {(e["r"], e["c"]): text}))
        if move is not None and self.tid == e["tid"]:
            self.b = (e["r"], e["c"])
            self.step(move[0], move[1], wrap=wrap)
        self.cv.update()

    # ------------------------------------------------------------------------------------------------------------------------ changing the table
    def _do(self, fn, what="table"):
        """One edit of the document, one step to undo; a refusal is said in the hint line and nothing changes.  -> True when it was done."""
        try:
            fn()
        except DrawingError as ex:
            self.cv.hint.emit(str(ex))
            self.cv.update()
            return False
        self.cv.changed.emit(what)
        self.cv.update()
        return True

    def insert(self, kind, at, n=1, pick="line"):
        """n new rows or columns before index `at`; pick="line": what was added is picked (a whole row, a whole column), "cell": its first cell is, None: the pick is left alone."""
        t = self.table()
        if t is None:
            return False
        nr, nc = len(t["rows"]), len(t["rows"][0])
        lim, have, name = (IT.TABLE_MAX_ROWS, nr, "rows") if kind == "row" else (IT.TABLE_MAX_COLS, nc, "columns")
        if have + n > lim:
            self.cv.hint.emit(f"A table has at most {lim} {name}.")
            return False

        def go():
            for _ in range(n):
                self.cv.d.table_insert(self.tid, kind, at)
        if not self._do(go):
            return False
        t = self.table()
        nr, nc = len(t["rows"]), len(t["rows"][0])
        if pick == "line":
            if kind == "row":
                self.kind, self.a, self.b = "rows", (at, 0), (at + n - 1, nc - 1)
            else:
                self.kind, self.a, self.b = "cols", (0, at), (nr - 1, at + n - 1)
        elif pick == "cell":
            self.kind = "cells"
            self.a = self.b = (at, 0) if kind == "row" else (0, at)
        self.sync()
        return True

    def delete(self, kind):
        """Takes away the picked rows (or the rows the picked cells are in), or the columns."""
        t, bx = self.table(), self.box()
        if t is None or bx is None:
            return False
        lo, hi = (bx[0], bx[2]) if kind == "row" else (bx[1], bx[3])
        have = len(t["rows"]) if kind == "row" else len(t["rows"][0])
        if hi - lo + 1 >= have:
            self.cv.hint.emit(f"A table keeps at least one {'row' if kind == 'row' else 'column'}: delete the table instead.")
            return False

        def go():
            for i in range(hi, lo - 1, -1):
                self.cv.d.table_remove(self.tid, kind, i)
        ok = self._do(go)
        if ok:
            t = self.table()
            nr, nc = len(t["rows"]), len(t["rows"][0])
            r, c = min(bx[0], nr - 1), min(bx[1], nc - 1)
            self.kind, self.a, self.b = "cells", (r, c), (r, c)
            self.sync()
        return ok

    def clear(self):
        """Empties the picked cells (the Delete key); with none picked the table goes."""
        if self.kind is None:
            return False
        t = self.table()
        cells = {rc: "" for rc in self.cells() if t["rows"][rc[0]][rc[1]] != ""}
        if not cells:
            return True
        return self._do(lambda: self.cv.d.set_table_cells(self.tid, cells))

    def copy(self):
        t, bx = self.table(), self.box()
        if t is None or bx is None:
            return False
        txt = "\n".join("\t".join(t["rows"][r][c] for c in range(bx[1], bx[3] + 1)) for r in range(bx[0], bx[2] + 1))
        QGuiApplication.clipboard().setText(txt)
        return True

    def paste(self):
        bx = self.box()
        txt = QGuiApplication.clipboard().text()
        if bx is None:
            return False
        done, rep = [], {}

        def go():
            done.append(self.cv.d.paste_table(self.tid, bx[0], bx[1], txt, rep))
        ok = self._do(go)
        if ok and done:
            rows, cols, clipped = done[0]
            self.kind, self.a, self.b = "cells", (bx[0], bx[1]), (bx[0] + rows - 1, bx[1] + cols - 1)
            self.sync()
            n = rep.get("skipped", 0)
            self.cv.hint.emit(f"Pasted {rows} row{'s' if rows != 1 else ''} of {cols} cell{'s' if cols != 1 else ''}." +
                              (f"  The rest did not fit: a table has at most {IT.TABLE_MAX_ROWS} rows and {IT.TABLE_MAX_COLS} columns." if clipped else "") +
                              (f"  {n} more value{'s' if n != 1 else ''} for a merged cell that had one already {'were' if n != 1 else 'was'} left out." if n else ""))
        return ok

    # ------------------------------------------------------------------------------------------------------------------------ merging cells (DRW-12)
    def can_merge(self):
        """True when the pick is two cells or more that are not one merged cell already."""
        t, bx = self.table(), self.box()
        if t is None or bx is None:
            return False
        full = IT.expand_box(t, bx)
        return (full[0], full[1]) != (full[2], full[3]) and full not in IT.table_merges(t)

    def can_unmerge(self):
        """True when the pick touches a merged cell."""
        t, bx = self.table(), self.box()
        if t is None or bx is None:
            return False
        return any(m[0] <= bx[2] and m[2] >= bx[0] and m[1] <= bx[3] and m[3] >= bx[1] for m in IT.table_merges(t))

    def merge(self):
        """Joins the picked cells into one: the top-left cell's text and look over all of it (the text of the others is dropped; one step to undo)."""
        t, bx = self.table(), self.box()
        if t is None or bx is None:
            return False
        done = []

        def go():
            done.append(self.cv.d.merge_cells(self.tid, *bx))
        ok = self._do(go)
        if ok and done:
            box, dropped = done[0]
            self.kind, self.a, self.b = "cells", (box[0], box[1]), (box[0], box[1])
            self.sync()
            self.cv.hint.emit("Cells merged." + (f"  The text of {dropped} other cell{'s' if dropped != 1 else ''} was dropped (Ctrl+Z brings it back)." if dropped else ""))
        return ok

    def unmerge(self):
        """Takes the merged cells in the pick apart (one step to undo): the cells come back empty."""
        bx = self.box()
        if self.table() is None or bx is None:
            return False
        ok = self._do(lambda: self.cv.d.unmerge_cells(self.tid, *bx))
        if ok:
            self.kind, self.a, self.b = "cells", (bx[0], bx[1]), (bx[2], bx[3])
            self.sync()
            self.cv.hint.emit("Cells unmerged.")
        return ok

    # ------------------------------------------------------------------------------------------------------------------------ how the picked cells look
    def format_state(self):
        """What the picked cells look like (the first one, or all of them when they agree): {"font", "size", "bold", "italic", "underline", "color", "fill", "align"}; None when no table."""
        t = self.table()
        if t is None:
            return None
        cs = [IT.cell_style(t, r, c) for r, c in self.cells()]
        if not cs:
            return None
        out = dict(cs[0])
        for k in ("bold", "italic", "underline"):
            out[k] = all(s[k] for s in cs)
        for k in ("font", "size", "color", "fill", "align"):
            if any(s[k] != cs[0][k] for s in cs):
                out[k] = None                                        # the cells differ in this one
        return out

    def describe(self):
        """Which cells are picked, in words: "B2", "B2:D4", "Row 3", "Rows 2-4", "Column C", "Columns B-D", "Whole table"."""
        t, bx = self.table(), self.box()
        if t is None:
            return ""
        if bx is None:
            return "Whole table"
        col = lambda c: chr(65 + c) if c < 26 else str(c + 1)
        r0, c0, r1, c1 = bx
        if self.kind == "rows":
            return f"Row {r0 + 1}" if r0 == r1 else f"Rows {r0 + 1}-{r1 + 1}"
        if self.kind == "cols":
            return f"Column {col(c0)}" if c0 == c1 else f"Columns {col(c0)}-{col(c1)}"
        return f"{col(c0)}{r0 + 1}" if (r0, c0) == (r1, c1) else f"{col(c0)}{r0 + 1}:{col(c1)}{r1 + 1}"

    def columns(self):
        """The columns the pick is in (the first one, 0, when no cell is picked: a table picked whole has all of them)."""
        t, bx = self.table(), self.box()
        if t is None:
            return []
        return list(range(len(t["rows"][0]))) if bx is None else list(range(bx[1], bx[3] + 1))

    def apply_width(self, mm):
        """The least width of the picked columns (all when the whole table is picked), mm; 0 = as wide as the text needs: one step to undo."""
        cols = self.columns()
        t = self.table()
        if not cols or t is None:
            return False
        if all(abs(float(t["widths"][c]) - float(mm)) < 1e-9 for c in cols):
            return True

        def go():
            for c in cols:
                self.cv.d.set_table_col(self.tid, c, width=mm)
        return self._do(go)

    def apply_format(self, **style):
        """Sets the looks of the picked cells (all the cells when none is picked): one step to undo.  -> True when it was done."""
        t = self.table()
        if t is None:
            return False
        cells = self.cells()
        whole = self.kind is None and style.get("size") is not None            # the size of a whole table is the table's own: its cells go back to it
        if not self._differs(t, cells, style, whole):
            return True                                                          # they look like that already: nothing to undo

        def go():
            if whole:
                self.cv.d.set_table(self.tid, size=style["size"])
                self.cv.d.set_table_format(self.tid, cells, **dict(style, size=None))
            else:
                self.cv.d.set_table_format(self.tid, cells, **style)
        return self._do(go)

    @staticmethod
    def _differs(t, cells, style, whole):
        """True when setting `style` on `cells` would change something (`whole`: the size is the table's own, and takes the cells' sizes away)."""
        if whole and abs(float(style["size"]) - float(t["size"])) > 1e-9:
            return True
        st = dict(style, size=None) if whole else style
        for r, c in cells:
            try:
                cur = dict(t["fmt"][r][c] or {})
            except (KeyError, IndexError, TypeError):
                cur = {}
            new = dict(cur)
            for k, v in st.items():
                if v is None or v is False:
                    new.pop(k, None)
                else:
                    new[k] = v
            if IT.clean_fmt(new) != IT.clean_fmt(cur):
                return True
        return False

    def toggle(self, key):
        st = self.format_state()
        if st is None:
            return False
        return self.apply_format(**{key: not st[key]})

    # ------------------------------------------------------------------------------------------------------------------------ the right click
    def menu_items(self):
        """[(name, label, enabled)] of the right-click menu for what is picked; "-" is a separator."""
        t, bx = self.table(), self.box()
        if t is None:
            return []
        nr, nc = len(t["rows"]), len(t["rows"][0])
        items = []
        if bx is not None:
            n_r, n_c = bx[2] - bx[0] + 1, bx[3] - bx[1] + 1
            s_r, s_c = ("row" if n_r == 1 else f"{n_r} rows"), ("column" if n_c == 1 else f"{n_c} columns")
            clip = bool(QGuiApplication.clipboard().text())
            items += [("cut", "Cut", True), ("copy", "Copy", True), ("paste", "Paste", clip), ("-", "", True)]
            if self.can_merge() or self.can_unmerge():
                items += ([("merge", "Merge cells", True)] if self.can_merge() else []) + ([("unmerge", "Unmerge cells", True)] if self.can_unmerge() else []) + [("-", "", True)]
            items += [("row_above", f"Insert {s_r} above", nr + n_r <= IT.TABLE_MAX_ROWS), ("row_below", f"Insert {s_r} below", nr + n_r <= IT.TABLE_MAX_ROWS),
                      ("col_left", f"Insert {s_c} left", nc + n_c <= IT.TABLE_MAX_COLS), ("col_right", f"Insert {s_c} right", nc + n_c <= IT.TABLE_MAX_COLS), ("-", "", True)]
            items += [("del_row", f"Delete {s_r}", n_r < nr), ("del_col", f"Delete {s_c}", n_c < nc), ("clear", "Clear contents", True), ("-", "", True)]
        items.append(("del_table", "Delete table", True))
        return items

    def do(self, name):
        bx = self.box()
        if name == "cut":
            self.copy()
            return self.clear()
        if name == "copy":
            return self.copy()
        if name == "paste":
            return self.paste()
        if name == "merge":
            return self.merge()
        if name == "unmerge":
            return self.unmerge()
        if name in ("row_above", "row_below") and bx:
            n = bx[2] - bx[0] + 1
            return self.insert("row", bx[0] if name == "row_above" else bx[2] + 1, n)
        if name in ("col_left", "col_right") and bx:
            n = bx[3] - bx[1] + 1
            return self.insert("col", bx[1] if name == "col_left" else bx[3] + 1, n)
        if name == "del_row":
            return self.delete("row")
        if name == "del_col":
            return self.delete("col")
        if name == "clear":
            return self.clear()
        if name == "del_table":
            self.cv.delete_selected()
            return True
        return False

    def menu_at(self, x, y):
        """A right click on a table: what is under the pointer is picked (when it is not picked already).  -> True when it was a table (then menu_items() is the menu)."""
        t, z = self.table_at(x, y)
        if t is None:
            return False
        self.close_edit(commit=True)
        if self.tid != t["id"]:
            self.cv.set_selected_annot(t["id"])
        nr, nc = len(t["rows"]), len(t["rows"][0])
        bx = self.box()
        inside = bx is not None and z[0] == "cell" and bx[0] <= z[1] <= bx[2] and bx[1] <= z[2] <= bx[3]
        if z[0] == "cell" and not inside:
            self.kind, self.a, self.b = "cells", (z[1], z[2]), (z[1], z[2])
        elif z[0] == "row" and not (self.kind == "rows" and bx and bx[0] <= z[1] <= bx[2]):
            self.kind, self.a, self.b = "rows", (z[1], 0), (z[1], nc - 1)
        elif z[0] == "col" and not (self.kind == "cols" and bx and bx[1] <= z[1] <= bx[3]):
            self.kind, self.a, self.b = "cols", (0, z[1]), (nr - 1, z[1])
        self.sync()
        self.cv.update()
        return True

    def context_menu(self, x, y, global_pos):
        """The right click: the pick, then the menu.  -> True when it was a table."""
        if not self.menu_at(x, y):
            return False
        menu = QMenu(self.cv)
        acts = {}
        for name, label, enabled in self.menu_items():
            if name == "-":
                menu.addSeparator()
                continue
            a = menu.addAction(label)
            a.setEnabled(enabled)
            acts[a] = name
        chosen = menu.exec(global_pos)
        if chosen in acts:
            self.do(acts[chosen])
        return True

    # ------------------------------------------------------------------------------------------------------------------------ the overlay
    def paint(self, p, H):
        """The strips, the pick, the "+": painted by the canvas over the sheet (p is in sheet mm, y down: H - y); never part of the drawing."""
        cv = self.cv
        if cv.tool or cv.mode != "select" or cv.drag and "pan" in cv.drag:
            return
        k = cv.k
        shown = []
        for tid in (self.tid, self.hover_tid):
            if tid is not None and tid not in shown and self.table(tid) is not None:
                shown.append(tid)
        for tid in shown:
            t = self.table(tid)
            lay = self.layout(t)
            xs, ys = lay["xs"], lay["ys"]
            g = GUT_PX / k
            left, top = xs[0], ys[0]
            bx = self.box() if tid == self.tid else None
            sel_rows = set(range(bx[0], bx[2] + 1)) if bx and self.kind in ("rows", "cells") else set()
            sel_cols = set(range(bx[1], bx[3] + 1)) if bx and self.kind in ("cols", "cells") else set()
            pen = QPen(GUT_LINE)
            pen.setWidthF(1.0 / k)
            p.setPen(pen)
            for i in range(len(ys) - 1):
                p.setBrush(GUT_SEL if i in sel_rows else GUT_FILL)
                p.drawRect(QRectF(left - g, H - ys[i], g, ys[i] - ys[i + 1]))
            for j in range(len(xs) - 1):
                p.setBrush(GUT_SEL if j in sel_cols else GUT_FILL)
                p.drawRect(QRectF(xs[j], H - (top + g), xs[j + 1] - xs[j], g))
            p.setBrush(GUT_FILL)
            p.drawRect(QRectF(left - g, H - (top + g), g, g))                       # the grip that moves the table
            gp = QPen(QColor("#5f6b7a"))
            gp.setWidthF(1.0 / k)
            p.setPen(gp)
            cx, cy, a = left - g / 2.0, H - (top + g / 2.0), g * 0.3
            p.drawLine(QPointF(cx - a, cy), QPointF(cx + a, cy))
            p.drawLine(QPointF(cx, cy - a), QPointF(cx, cy + a))
            if bx is not None and self.kind is not None:
                x0, x1, y_top, y_bot = xs[bx[1]], xs[bx[3] + 1], ys[bx[0]], ys[bx[2] + 1]
                p.setBrush(SEL_FILL)
                ap = QPen(ACCENT)
                ap.setWidthF(2.0 / k)
                p.setPen(ap)
                p.drawRect(QRectF(x0, H - y_top, x1 - x0, y_top - y_bot))
                rb, cb = min(max(self.b[0], 0), len(ys) - 2), min(max(self.b[1], 0), len(xs) - 2)
                mg = IT.merge_at(t, rb, cb)
                rb, cb, rb1, cb1 = mg if mg else (rb, cb, rb, cb)
                ap2 = QPen(ACCENT)
                ap2.setWidthF(3.0 / k)
                p.setPen(ap2)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(QRectF(xs[cb], H - ys[rb], xs[cb1 + 1] - xs[cb], ys[rb] - ys[rb1 + 1]))
            if tid == self.hover_tid and self.hover and self.hover[0] in ("plus_row", "plus_col") and self.hover[1] < len(ys if self.hover[0] == "plus_row" else xs):
                z = self.hover
                ap = QPen(ACCENT)
                ap.setWidthF(2.0 / k)
                p.setPen(ap)
                if z[0] == "plus_row":
                    y = ys[z[1]]
                    p.drawLine(QPointF(left - g, H - y), QPointF(xs[-1], H - y))
                    c = QPointF(left - g / 2.0, H - y)
                else:
                    x = xs[z[1]]
                    p.drawLine(QPointF(x, H - (top + g)), QPointF(x, H - ys[-1]))
                    c = QPointF(x, H - (top + g / 2.0))
                r = PLUS_PX / k
                p.setBrush(ACCENT)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(c, r, r)
                wp = QPen(QColor("white"))
                wp.setWidthF(1.6 / k)
                p.setPen(wp)
                a = r * 0.5
                p.drawLine(QPointF(c.x() - a, c.y()), QPointF(c.x() + a, c.y()))
                p.drawLine(QPointF(c.x(), c.y() - a), QPointF(c.x(), c.y() + a))
