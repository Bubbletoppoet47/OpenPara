"""
sketch_text_panel.py - the Text side panel of a sketch and the text objects in the editor (SketchEditor takes this class as a base).

Tools > Text (Part only, while a sketch is open) opens the panel (sketch_text_ui.py draws it) and puts a text into the sketch at once, in the middle of the view:
what is typed, chosen or dragged changes that text live, so what the sketch shows is what OK keeps.  The text is a record of the sketch model (sketch_text.py) whose
letter outlines are made again whenever the sketch is solved, so the text stays editable, follows the curve it sits on, and Extrude / Cut take its letters like any
closed profile.

    Drag the letters                     straight text: moves it;  on a curve: slides it along the curve ("Position along the curve" follows)
    Drag the round handle above the text turns a straight text about its centre (Shift: in steps of 15 degrees)
    Follow a curve                       click an arc, a circle, a spline or a closed outline (Auto closed loop takes a whole outline; Shift+click adds a piece)
    OK                                   one undoable edit;  Cancel / Esc / another tool: the sketch is as it was

A text is also picked with the Select tool (click a letter; Delete removes it; drag moves it; double-click opens the panel again).

State: self.tx = {"id": text id, "new": bool, "before": copy of m.texts at the start, "error": text, "follow": bool, "auto": bool} (None while closed),
       self.txd = the drag going on ({"mode": "move" | "rot", "uv0", "rec0", "s0", "store"}), self.tx_mem = what the next new text starts from.
"""
import copy
import math

import numpy as np

import sk_tools as sk
import sketch_text as st
import unitctl

PROMPT_TEXT = "Type the text, then press OK. Drag the letters to move, the round handle to turn"
PROMPT_PICK = "Click the curve the text follows"
PROMPT_CURVE = "Type the text, then press OK. Drag the letters to slide them along the curve"
NUMBERS = {"h": ("Letter height (mm)", True), "w": ("Letter width (% of normal)", False), "sp": ("Letter spacing (% of normal)", False),
           "ang": ("Angle (°)", False), "x": ("Centre X (mm)", True), "y": ("Centre Y (mm)", True), "pos": ("Position along the curve (mm)", True)}
HEIGHTS = (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 80, 100, 150, 200, 300, 500, 1000)


def _fmt(v):
    return f"{v:.6g}"


def _wrap180(a):
    return (a + 180.0) % 360.0 - 180.0


class TextPanel:
    # ------------------------------------------------------------------ open / close
    def tx_rec(self):
        return self.m.texts[self.tx["id"]]

    def tx_regen(self):
        st.regen(self.m)

    def command_text(self):
        """Tools > Text: open the panel with a new text (a text that is selected in the sketch is opened instead)."""
        tid = next((i for k, i in self.sel if k == "tx" and i in self.m.texts), None)
        self.open_text(tid)

    def tx_tol(self, px=6.0):
        """A distance on the screen of `px` pixels in the units of the sketch."""
        try:
            return px * self.view_height() / max(float(self.size_fn()[1]), 1.0)
        except Exception:
            return 0.5

    def open_text(self, tid=None):
        m = self.m
        self.reset_tool("text")
        before = copy.deepcopy(m.texts)
        mem = self.tx_mem
        if tid is None:
            tid = m._id()
            W, H = self.size_fn()
            c = self.to_plane(W / 2.0, H / 2.0) or (0.0, 0.0)
            vh = self.view_height()
            h = mem.get("h") or min(HEIGHTS, key=lambda v: abs(v - 0.07 * vh))
            rec = st.new_record("Text", h=float(h), x=round(c[0], 1), y=round(c[1], 1))
            for k in ("font", "bold", "italic", "w", "sp", "side", "bend"):
                if k in mem:
                    rec[k] = mem[k]
            m.texts[tid] = rec
            new = True
        else:
            rec, new = m.texts[tid], False
        self.tx = {"id": tid, "new": new, "before": before, "error": "", "follow": bool(rec.get("curve")), "auto": True}
        self.txd = None
        self.sel = []
        self.picks = []
        self.tx_regen()
        self.app.left.setCurrentIndex(1)
        self.app.sync_tool()
        self.app.show_props()
        self.redraw()
        self.say_prompt()

    def close_text(self, restore=True):
        """End the panel.  restore: put the texts back as they were when it opened."""
        tx = self.tx
        if tx is None:
            return
        if restore:
            self.m.texts = tx["before"]
            self.tx_regen()
        self.tx, self.txd = None, None
        self.tx_ui = None
        if self.tool == "text":
            self.tool = "select"
        self.app.sync_tool()
        self.app.show_props()
        self.redraw()

    def text_cancel(self):
        self.close_text(restore=True)
        self.app.say("Closed. The sketch is as it was.")

    def text_escape(self):
        self.text_cancel()

    def text_delete(self):
        """Delete (a text that exists): take it out of the sketch as one undoable edit."""
        tx = self.tx
        if tx is None or tx["new"]:
            return
        tid = tx["id"]
        self.m.texts = tx["before"]
        self.tx, self.txd, self.tx_ui = None, None, None
        self.tool = "select"
        self.commit(lambda m: m.texts.pop(tid, None))
        self.app.sync_tool()
        self.app.show_props()
        self.app.say("Text deleted.")

    def text_ok(self):
        """OK: keep the text (one undoable edit) and close the panel."""
        tx = self.tx
        if tx is None:
            return False
        r = self.tx_rec()
        if not str(r["text"]).strip():
            tx["error"] = "Type the text first."
        elif tx["follow"] and not r.get("curve"):
            tx["error"] = "Click the curve the text follows first, or untick Follow a curve."
        elif not (self.m.tinfo.get(tx["id"]) or {}).get("ids"):
            tx["error"] = "There are no letters to make: " + (" ".join(self.m.tmsg) or "check the text and the font") + "."
        if tx["error"]:
            self.app.say(tx["error"])
            self.app.show_props()
            return False
        tid, mem = tx["id"], self.tx_mem
        mem.update({k: r[k] for k in ("font", "bold", "italic", "h", "w", "sp", "side", "bend")})
        msgs = [t for t in self.m.tmsg]
        self.tx, self.txd, self.tx_ui = None, None, None
        if self.tool == "text":
            self.tool = "select"
        self.commit(lambda m: None)
        self.app.sync_tool()
        self.app.say(("Text made. " + msgs[0]) if msgs else "Text made. Select it and drag to move it, or double-click it to change it.")
        return True

    # ------------------------------------------------------------------ the panel's boxes
    def text_set(self, key, value):
        """A box of the panel was changed: change the text and redraw it (the panel itself is not rebuilt, so typing goes on)."""
        tx = self.tx
        if tx is None:
            return
        r = self.tx_rec()
        tx["error"] = ""
        if key in ("text", "font"):
            r[key] = str(value)
        elif key in ("bold", "italic", "bend"):
            r[key] = bool(value)
        elif key == "side":
            r["side"] = value if value in ("out", "in") else "out"
        elif key in NUMBERS:
            label, length = NUMBERS[key]
            try:
                v, _expr = self.eval_field(str(value), unitctl.label(label))
            except ValueError as ex:
                tx["error"] = "Type a number, a global or a formula." if str(ex) == "empty" else str(ex)
                return
            v = unitctl.from_disp(v) if length else float(v)
            if key == "h" and v <= 1e-9:
                tx["error"] = "The letter height must be more than zero."
                return
            if key in ("w", "sp") and not 5.0 <= v <= 1000.0:
                tx["error"] = "Type a percentage between 5 and 1000."
                return
            if key == "ang":
                v = _wrap180(v)
            r[key] = v
        else:
            return
        self.tx_regen()
        self.text_sync_note()
        self.redraw_dyn()

    def text_toggle(self, key, on):
        tx = self.tx
        if tx is None:
            return
        r = self.tx_rec()
        if key == "auto":
            tx["auto"] = bool(on)
            return
        if key != "follow":
            return
        tx["error"] = ""
        tx["follow"] = bool(on)
        if not on and r.get("curve"):
            info = self.m.tinfo.get(tx["id"]) or {}
            if info.get("mode") == "curve":                       # stay where the letters are
                lo, hi = info["lo"], info["hi"]
                r["x"], r["y"] = round((lo[0] + hi[0]) / 2.0, 3), round((lo[1] + hi[1]) / 2.0, 3)
            r["curve"], r["pos"] = None, None
        self.picks = []
        self.tx_regen()
        self.app.show_props()
        self.redraw()
        self.say_prompt()

    def text_drop_curve(self):
        tx = self.tx
        if tx is None:
            return
        r = self.tx_rec()
        info = self.m.tinfo.get(tx["id"]) or {}
        if info.get("mode") == "curve":
            lo, hi = info["lo"], info["hi"]
            r["x"], r["y"] = round((lo[0] + hi[0]) / 2.0, 3), round((lo[1] + hi[1]) / 2.0, 3)
        r["curve"], r["pos"] = None, None
        tx["error"] = ""
        self.picks = []
        self.tx_regen()
        self.app.show_props()
        self.redraw()
        self.say_prompt()

    # ------------------------------------------------------------------ what the panel shows
    def text_prompt(self):
        tx = self.tx
        if tx["follow"] and not self.tx_rec().get("curve"):
            return PROMPT_PICK, "2 of 2"
        return (PROMPT_CURVE, "2 of 2") if tx["follow"] else (PROMPT_TEXT, "")

    def text_curve_text(self):
        keys = self.tx_rec().get("curve") or []
        if not keys:
            return ""
        if len(keys) == 1:
            return self.describe_key(tuple(keys[0]))
        info = self.m.tinfo.get(self.tx["id"]) or {}
        p = info.get("path")
        return f"{len(keys)} pieces" + (" (closed loop)" if p is not None and p.closed else "")

    def text_info(self):
        """Everything the panel draws, as plain data (None when it is closed)."""
        tx = self.tx
        if tx is None:
            return None
        r = self.tx_rec()
        info = self.m.tinfo.get(tx["id"]) or {}
        d = unitctl.to_disp
        pos = info.get("pos") if info.get("mode") == "curve" else None
        out = {"title": "Text" if tx["new"] else "Edit Text", "new": tx["new"], "text": r["text"], "font": r["font"], "bold": r["bold"], "italic": r["italic"],
               "families": st.families() or [r["font"]], "h": _fmt(d(r["h"])), "w": _fmt(r["w"]), "sp": _fmt(r["sp"]), "follow": tx["follow"],
               "curve": self.text_curve_text(), "auto": tx["auto"], "side": r["side"], "bend": r["bend"],
               "pos": _fmt(d(pos if pos is not None else (r["pos"] or 0.0))), "x": _fmt(d(r["x"])), "y": _fmt(d(r["y"])), "ang": _fmt(r["ang"])}
        out["prompt"], out["step"] = self.text_prompt()
        out["error"] = tx["error"]
        out["note"] = " ".join(self.m.tmsg)
        out["ready"] = bool(str(r["text"]).strip()) and not (tx["follow"] and not r.get("curve"))
        return out

    def text_sync_note(self):
        """What the last rebuild of the letters has to say (the font is missing, the text runs past the curve) under the boxes."""
        ui = getattr(self, "tx_ui", None)
        if not ui or self.tx is None or ui.get("note") is None:
            return
        note = " ".join(self.m.tmsg)
        ui["note"].setText(note)
        ui["note"].setVisible(bool(note))

    def text_sync_fields(self):
        """A drag changed the place of the text: show the new numbers in the boxes (without rebuilding the panel)."""
        ui = getattr(self, "tx_ui", None)
        if not ui or self.tx is None:
            return
        info = self.text_info()
        for key, e in ui["fields"].items():
            if key in info and e.text() != info[key]:
                e.blockSignals(True)
                e.setText(info[key])
                e.blockSignals(False)
        self.text_sync_note()

    # ------------------------------------------------------------------ picking and dragging
    def text_frame(self, tid):
        """The frame, the handle and the centre of a straight text, in sketch coordinates (None for a text on a curve)."""
        info = self.m.tinfo.get(tid) or {}
        if info.get("mode") != "straight":
            return None
        unit = max(info["hh"] * 2.0, self.tx_tol(24.0))
        fp = st.frame_points(self.m, tid, 0.16 * unit)
        if fp is None:
            return None
        handle = fp["top"] + fp["up"] * 0.9 * unit
        fp.update(handle=handle, hr=0.2 * unit, unit=unit)
        return fp

    def text_pick(self, px, py):
        """The text whose letters are under the pixel, or None."""
        m = self.m
        if m is None or not m.texts:
            return None
        uv = self.to_plane(px, py)
        return None if uv is None else st.hit_any(m, uv, self.tx_tol(5.0))

    def pick_any_or_text(self, px, py):
        """The entity under the pixel; with none of this sketch there, a letter of a text; then geometry of another sketch (as pick_any)."""
        own = self.pick(px, py)
        if own is None:
            tid = self.text_pick(px, py)
            if tid is not None:
                return ("tx", tid)
        return self.pick_any(px, py)

    def text_start_drag(self, px, py, tid, store):
        uv = self.to_plane(px, py)
        if uv is None or tid not in self.m.texts:
            return False
        info = self.m.tinfo.get(tid) or {}
        path = info.get("path")
        self.txd = {"mode": "move", "tid": tid, "uv0": uv, "rec0": copy.deepcopy(self.m.texts[tid]), "moved": False, "store": store,
                    "s0": path.project(uv) if path is not None else 0.0, "px0": (px, py)}
        return True

    def text_press(self, px, py, shift):
        """A click while the panel is open: the round handle or a letter starts a drag; with Follow a curve on, a click on a curve picks it."""
        tx = self.tx
        uv = self.to_plane(px, py)
        if uv is None:
            return True
        tid = tx["id"]
        fr = self.text_frame(tid)
        if fr is not None and math.dist(uv, fr["handle"]) <= max(fr["hr"] * 1.8, self.tx_tol(9.0)):
            self.txd = {"mode": "rot", "tid": tid, "uv0": uv, "rec0": copy.deepcopy(self.tx_rec()), "moved": False, "store": False, "px0": (px, py)}
            return True
        if tx["follow"] and not self.tx_rec().get("curve"):           # still waiting for the curve: a curve under the click is picked, even where the letters lie over it
            key = self.pick(px, py, ("ln", "ci", "ar", "sp"))
            if key is not None:
                self.text_pick_curve(key, uv, shift)
                return True
        if st.hit(self.m, tid, uv, self.tx_tol(5.0)):
            self.text_start_drag(px, py, tid, False)
            return True
        if tx["follow"]:
            key = self.pick(px, py, ("ln", "ci", "ar", "sp"))
            if key is not None:
                self.text_pick_curve(key, uv, shift)
        return True

    def text_pick_curve(self, key, uv, shift):
        tx = self.tx
        r = self.tx_rec()
        have = [tuple(k) for k in (r.get("curve") or [])]
        if key[0] in ("ci", "sp"):
            group = [key]
        else:
            group = [key] if shift else self.offset_extend([key]) if tx["auto"] else [key]
            if shift and have and all(k[0] in ("ln", "ar") for k in have):
                group = have + [k for k in group if k not in have]
        try:
            path = st.chain_of(self.m, group)
        except st.TextError as ex:
            tx["error"] = f"That is not one curve: {ex}."
            self.app.show_props()
            return
        tx["error"] = ""
        single_open = len(group) == 1 and group[0][0] in ("ln", "ar")
        r["curve"] = [list(k) for k in group]
        r["pos"] = None if single_open else round(path.project(uv), 6)
        self.tx_regen()
        self.app.show_props()
        self.redraw()
        self.say_prompt()

    def text_drag(self, px, py):
        d = self.txd
        uv = self.to_plane(px, py)
        if d is None or uv is None or d["tid"] not in self.m.texts:
            return
        if not d["moved"]:
            if math.hypot(px - d["px0"][0], py - d["px0"][1]) <= 4 * self.pl.devicePixelRatioF():
                return
            d["moved"] = True
            if d["store"]:
                self.app.snapshot()
        r = self.m.texts[d["tid"]]
        r0 = d["rec0"]
        info = self.m.tinfo.get(d["tid"]) or {}
        if d["mode"] == "rot":
            c = info.get("centre")
            if c is None:
                return
            a = math.degrees(math.atan2(uv[1] - c[1], uv[0] - c[0])) - 90.0
            if getattr(self.app, "shift", False):
                a = round(a / 15.0) * 15.0
            r["ang"] = _wrap180(a)
        elif r.get("curve"):
            path = info.get("path")
            if path is None:
                return
            ds = path.project(uv) - d["s0"]
            base = r0["pos"] if r0.get("pos") is not None else path.L / 2.0
            if path.closed:
                ds = (ds + path.L / 2.0) % path.L - path.L / 2.0
                r["pos"] = (base + ds) % path.L
            else:
                r["pos"] = min(max(base + ds, 0.0), path.L)
        else:
            r["x"] = round(r0["x"] + uv[0] - d["uv0"][0], 6)
            r["y"] = round(r0["y"] + uv[1] - d["uv0"][1], 6)
        self.tx_regen()
        self.text_sync_fields()
        self.redraw_dyn()

    def text_release(self):
        """The mouse button went up: a drag from the Select tool is kept as one undoable edit."""
        d, self.txd = self.txd, None
        if d is not None and d["moved"] and d["store"]:
            self.finish_drag()
        return True

    # ------------------------------------------------------------------ drawing
    def polylines(self, loops, color, width):
        """Many closed or open polylines (sketch coordinates) as ONE actor."""
        import pyvista as pv
        loops = [np.asarray(q, float) for q in loops if len(q) >= 2]
        if not loops:
            return
        pts = self.to_world(np.vstack(loops))
        cells, n0 = [], 0
        for q in loops:
            n = len(q)
            cells += [n] + list(range(n0, n0 + n))
            n0 += n
        mesh = pv.PolyData(pts)
        mesh.lines = np.array(cells)
        self.actor(mesh, color, width)

    def draw_texts(self):
        """The letters of every text of the sketch (the one being edited in the preview colour, a selected one lit), and the frame with the round handle and the
        cross at the centre of a straight text that is being edited or selected."""
        m = self.m
        if m is None or not m.texts:
            return
        from sketch_edit import COL_FIXED, COL_FREE, COL_PREVIEW, COL_SEL
        editing = self.tx["id"] if self.tx is not None else None
        for tid in sorted(m.texts):
            ids = (m.tinfo.get(tid) or {}).get("ids", [])
            lit = ("tx", tid) in self.sel
            col, w = (COL_PREVIEW, 2.0) if tid == editing else (COL_SEL, 3.0) if lit else (COL_FIXED, 2.0)
            self.polylines([sk.polyline(m, ("tx", i)) for i in ids if i in m.tl], col, w)
            if tid != editing and not lit:
                continue
            fr = self.text_frame(tid)
            if fr is not None:
                self.polyline(fr["frame"], COL_FREE, 1.5)
                self.polyline(np.array([fr["top"], fr["handle"]]), COL_FREE, 1.5)
                a = np.linspace(0.0, 2 * math.pi, 25)
                self.polyline(np.column_stack([fr["handle"][0] + fr["hr"] * np.cos(a), fr["handle"][1] + fr["hr"] * np.sin(a)]), COL_SEL, 2.5)
                c, k = fr["centre"], 0.35 * fr["unit"]
                self.polyline(np.array([(c[0] - k, c[1]), (c[0] + k, c[1])]), COL_SEL, 2.0)
                self.polyline(np.array([(c[0], c[1] - k), (c[0], c[1] + k)]), COL_SEL, 2.0)
            else:
                info = m.tinfo.get(tid) or {}
                if info.get("mode") == "curve":
                    lo, hi = info["lo"], info["hi"]
                    self.polyline(np.array([lo, (hi[0], lo[1]), hi, (lo[0], hi[1]), lo]), COL_FREE, 1.5)
