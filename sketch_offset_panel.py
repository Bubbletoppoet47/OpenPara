"""
sketch_offset_panel.py - the Offset Entities side panel of a sketch: what the editor does while the panel is open (SketchEditor takes this class as a base).

Pressing Offset Entities opens the panel (sketch_offset_ui.py draws it); nothing happens until the entities are picked - or were selected already, then they go
straight in.  A click on a line or arc of a closed outline takes the whole outline ("Auto closed loop", on by default; Shift+click takes just that piece), a box
takes what it holds.  The distance is a number, a global or a formula; "Reverse direction" turns the offset round (outward is the default), "Both sides" makes
a copy on each side.  A light preview of the result is drawn on the sketch.  OK makes the copies as ONE undoable edit and closes the panel.

The copies are ALWAYS held to their originals by an offset dimension (sketcher_offset.apply_plan): there is no switch for it.  When the sketch changes (an edge
it was converted from moves, a dimension is edited) the offsets move with it as long as the solver can satisfy them.

State: self.off = {"items": [keys], "dist": text, "reverse": bool, "both": bool, "auto": bool, "error": text, "prev_key", "prev"}   (None while closed)
"""
import math

import numpy as np

import sk_tools as sk
import sketcher_offset as skoff
import unitctl

PROMPT_EMPTY = "Click the lines, arcs or circles to offset, or drag a box"
PROMPT_READY = "Set the distance, then press OK"


def path_points(p, per_turn=64):
    """A drawing item of sketcher_offset.plan_paths -> the points (N, 2) of its polyline."""
    if p[0] == "ln":
        return np.array([p[1], p[2]], float)
    if p[0] == "ci":
        a = np.linspace(0.0, 2 * math.pi, per_turn + 1)
        return np.column_stack([p[1][0] + p[2] * np.cos(a), p[1][1] + p[2] * np.sin(a)])
    _k, c, r, a0, span = p
    n = max(6, int(per_turn * span / (2 * math.pi)) + 2)
    a = a0 + np.linspace(0.0, span, n)
    return np.column_stack([c[0] + r * np.cos(a), c[1] + r * np.sin(a)])


class OffsetPanel:
    # ------------------------------------------------------------------ open / close
    def command_offset(self):
        """The Offset Entities button: open the panel.  What is selected in the sketch goes in."""
        self.open_offset()

    def open_offset(self):
        carry = list(self.off["items"]) if self.off is not None else [k for k in self.sel if k[0] in ("ln", "ci", "ar")]
        mem = self.off_mem
        self.reset_tool("offset")
        if not mem.get("dist"):
            mem["dist"] = f"{round(unitctl.to_disp(0.05 * max(self.m.extent(), 1.0)), 4) or 1.0:.8g}"
        self.off = {"items": [], "dist": mem["dist"], "reverse": False, "both": False,
                    "auto": True, "error": "", "prev_key": None, "prev": None}
        self.off["items"] = self.offset_extend(carry) if self.off["auto"] else carry
        self.sel = []
        self.offset_lit()
        self.app.left.setCurrentIndex(1)
        self.app.sync_tool()
        self.app.show_props()
        self.redraw()
        self.say_prompt()

    def close_offset(self):
        """End the panel (nothing is made)."""
        if self.off is None:
            return
        self.off = None
        self.picks, self.hl = [], set()
        if self.tool == "offset":
            self.tool = "select"
        self.app.sync_tool()
        self.app.show_props()
        self.redraw()

    def offset_lit(self):
        self.picks = list(self.off["items"])

    def offset_refresh(self):
        self.offset_lit()
        self.app.show_props()
        self.redraw()
        self.say_prompt()

    def offset_escape(self):
        """Esc: drop what was picked; with nothing picked, close the panel."""
        if self.off["items"]:
            self.off.update(items=[], error="")
            self.offset_refresh()
        else:
            self.close_offset()
            self.app.say("Closed.")

    def offset_cancel(self):
        self.close_offset()
        self.app.say("Closed. Nothing was offset.")

    # ------------------------------------------------------------------ picking
    def offset_extend(self, keys):
        """The keys, and (for a line or arc of a closed outline) the rest of that outline."""
        out = []
        for k in keys:
            for j in [k] + (skoff.loop_rest(self.m, [k]) if k[0] in ("ln", "ar") else []):
                if j not in out:
                    out.append(j)
        return out

    def offset_press(self, px, py, shift):
        """A click while the panel is open: an item (with Auto closed loop the whole outline it is on, Shift: just that piece) is added - or dropped when it
        is already in; empty space starts a box."""
        o = self.off
        key = self.pick(px, py, ("ln", "ci", "ar"))
        if key is None:
            self.box = {"start": (px, py), "end": (px, py), "shift": shift, "active": False}
            return True
        o["error"] = ""
        group = [key] if shift or not o["auto"] else self.offset_extend([key])
        if all(k in o["items"] for k in group):
            o["items"] = [k for k in o["items"] if k not in group]
        else:
            o["items"] = o["items"] + [k for k in group if k not in o["items"]]
        self.offset_refresh()
        return True

    def offset_finish_box(self, b, px, py):
        """A box dragged on empty space adds what it holds (left to right: completely inside; right to left: everything it touches)."""
        if not b["active"]:
            return
        keep = list(self.sel)
        found = self.box_select(b["start"], (px, py), add=False)
        self.sel = keep
        new = [k for k in found if k[0] in ("ln", "ci", "ar") and k not in self.off["items"]]
        if not new:
            self.app.say("Nothing new in the box. Left to right takes what is completely inside; right to left everything the box touches.")
            self.redraw()
            return
        self.off["items"] = self.off["items"] + new
        self.off["error"] = ""
        self.offset_refresh()

    def offset_drop_items(self):
        self.off.update(items=[], error="")
        self.offset_refresh()

    # ------------------------------------------------------------------ the panel's boxes
    def offset_set(self, text):
        """The distance box was typed in: remember it and redraw the preview (the panel itself is not rebuilt, so typing goes on)."""
        if self.off is not None:
            self.off["dist"] = text
            self.off["error"] = ""
            self.redraw_dyn()

    def offset_toggle(self, key, on):
        """One of the three ticks: "reverse", "both", "auto" (turning Auto on completes the outlines already picked)."""
        o = self.off
        if o is None or key not in ("reverse", "both", "auto"):
            return
        o[key] = bool(on)
        o["error"] = ""
        if key == "auto" and on:
            o["items"] = self.offset_extend(o["items"])
            self.offset_refresh()
        else:
            self.redraw_dyn()

    # ------------------------------------------------------------------ what the panel shows
    def offset_prompt(self):
        """(what to do next, "n of m")"""
        return (PROMPT_EMPTY, "1 of 2") if not self.off["items"] else (PROMPT_READY, "2 of 2")

    def offset_values(self):
        """The distance box -> (signed distance in mm (negative = reversed), its formula in mm or None), or the message saying what is wrong."""
        o = self.off
        try:
            val, expr = self.eval_field(o["dist"], unitctl.label("Distance (mm)"))
        except ValueError as ex:
            return "Type the distance: a number, a global or a formula." if str(ex) == "empty" else str(ex)
        dist = unitctl.from_disp(val)
        if dist <= 1e-12:
            return "The distance must be more than zero. Tick Reverse direction to offset the other way."
        return (-dist if o["reverse"] else dist), expr

    def offset_text(self):
        """The picked entities in words: '2 lines, 2 arcs (closed loop)'."""
        o, m = self.off, self.m
        items = o["items"]
        if len(items) == 1:
            return self.describe_key(items[0])
        kinds = {"ln": "line", "ci": "circle", "ar": "arc"}
        cnt = {}
        for k, _ in items:
            cnt[k] = cnt.get(k, 0) + 1
        txt = ", ".join(f"{n} {kinds[k]}{'s' if n > 1 else ''}" for k, n in cnt.items())
        edges = [k for k in items if k[0] in ("ln", "ar")]
        if edges and all(ch["closed"] for ch in skoff.find_chains(m, edges)):
            txt += " (closed loop)"
        return txt

    def offset_info(self):
        """Everything the panel draws, as plain data (None when it is closed)."""
        o = self.off
        if o is None:
            return None
        info = {"title": "Offset Entities", "items": self.offset_text() if o["items"] else "", "dist": o["dist"], "reverse": o["reverse"],
                "both": o["both"], "auto": o["auto"], "ready": bool(o["items"])}
        info["prompt"], info["step"] = self.offset_prompt()
        v = self.offset_values() if info["ready"] else None
        info["error"] = (v if isinstance(v, str) else "") or o["error"]
        return info

    # ------------------------------------------------------------------ the offset itself
    def offset_plans(self, m, items, d, both):
        """[plan] for the entities `items` on the model m: the side of d, and (Both sides) the other one."""
        edges = [k for k in items if k[0] in ("ln", "ar") and k[1] in (m.lns if k[0] == "ln" else m.ars)]
        circles = [i for k, i in items if k == "ci" and i in m.cis]
        chains = skoff.find_chains(m, edges)
        tol = 1e-7 * max(1.0, m.extent())
        plans = [skoff.plan_offset(m, chains, circles, d, tol)]
        if both:
            plans.append(skoff.plan_offset(m, chains, circles, -d, tol))
        return plans

    def offset_ok(self):
        """OK: make the copies (one undoable edit, held to the originals by an offset dimension) and close the panel."""
        o = self.off
        if o is None:
            return False
        if not o["items"]:
            o["error"] = "Pick the lines, arcs or circles to offset first."
            self.app.show_props()
            return False
        v = self.offset_values()
        if isinstance(v, str):
            o["error"] = v
            self.app.say(v)
            self.app.show_props()
            return False
        d, expr = v
        both, items, state = o["both"], list(o["items"]), o
        self.off_mem["dist"] = o["dist"]                            # the next panel starts from this distance (the ticks start off / on as usual)

        def count():
            m = self.m
            return len(m.lns) + len(m.ars) + len(m.cis)
        n0 = count()

        def build(mm):
            plans = self.offset_plans(mm, items, d, both)
            if not any(pl["edges"] or pl["circles"] for pl in plans):
                return "Nothing was added: every piece collapses at that distance."
            used = set(self.app.doc.params) | set(mm.params)
            name = mm.next_dim_name("dim_off", used)
            skoff.apply_plan(mm, plans, True, name)
            if expr and name in mm.params:
                mm.params[name]["expr"] = expr                      # the offset follows the global / formula
        self.off = None
        self.picks, self.hl, self.sel = [], set(), []
        if self.tool == "offset":
            self.tool = "select"
        self.commit(build)
        self.app.sync_tool()
        if count() <= n0:                                           # nothing was made (commit said why): the panel comes back as it was
            self.off = state
            self.tool = "offset"
            self.offset_refresh()
            return False
        made = count() - n0
        self.app.say(f"Offset made: {made} new piece{'s' if made != 1 else ''}, held to the originals by an offset dimension.")
        return True

    def draw_offset_prev(self):
        """The copies as they will be, drawn light on the sketch while the panel is open (nothing is changed)."""
        o = self.off
        if o is None or not o["items"] or self.m is None:
            return
        v = self.offset_values()
        if isinstance(v, str):
            return
        d = v[0]
        try:
            where = tuple((q, round(self.m.pts[q][0], 9), round(self.m.pts[q][1], 9)) for q in sorted(sk.entity_points(self.m, o["items"])))
            key = (tuple(o["items"]), round(d, 9), o["both"], where, tuple((i, c["r"]) for i, c in sorted(self.m.cis.items())))
        except KeyError:                                            # something picked was deleted (undo): nothing to show
            o["prev"], o["prev_key"] = [], None
            return
        if o.get("prev_key") != key:
            try:
                o["prev"] = [path_points(p) for pl in self.offset_plans(self.m, o["items"], d, o["both"]) for p in skoff.plan_paths(pl)]
            except Exception:
                o["prev"] = []
            o["prev_key"] = key
        from sketch_edit import COL_PREVIEW
        for pl in o["prev"]:
            self.polyline(pl, COL_PREVIEW, 2.0)
