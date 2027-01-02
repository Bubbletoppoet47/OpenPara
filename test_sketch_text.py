"""Text in a Part sketch (sketch_text.py, sketch_text_panel.py, sketch_text_ui.py): Tools > Text opens a side panel (no pop-up) and puts a text into the OPEN sketch;
the letters are closed outlines that Extrude / Cut use (letters with holes work); the text is an object of the sketch (reopen it to edit, it is made again when the
sketch is solved); dragging the letters moves it (on a curve: slides it along the curve); the round handle turns straight text about its centre; "Follow a curve" puts
the letters on an arc, a circle, a spline or a closed outline (an oval too), outside or inside, bent with the curve or not; OK is one undoable edit, Cancel / Esc /
another tool leave the sketch as it was.
python test_sketch_text.py"""
import faulthandler
faulthandler.dump_traceback_later(170, exit=True)
import math
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtWidgets import QApplication, QToolButton

app = QApplication([])
import pm_app
import pm_model as pm
import sketch_text as st
import sketcher_core as sc
import sk_tools as sk

BAD = []


def ok(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        BAD.append(what)


w = pm_app.MainWindow()
ed = w.ed
ed.size_fn = lambda: (1000.0, 700.0)
MSG = []
w.say = lambda t: MSG.append(t)
w.doc = pm.Document()
w.sel = None
w.update_all(fit=True)

# ---- the entry: Tools > Text, Part only, not on the Sketch tab
tools = next(b for b in w.ribbon.findChildren(QToolButton) if b.text().replace("\n", " ").strip() == "Tools" and b.menu() is not None)
ok([a.text() for a in tools.menu().actions()] == ["Part Generator", "Flat Pattern", "Text", "Weld"], "Tools menu: Part Generator, Flat Pattern, Text, Weld")
ok(not any("text" in k.lower() for k in w.act), "no Text button on the Sketch tab or anywhere else in the ribbon")
ok(tools.menu().actions()[2].icon().isNull() is False, "the Text entry has its icon")
w.command("text")
ok("Open a sketch" in MSG[-1] and ed.tx is None, "with no sketch open it says so and opens nothing")

w.sel_plane = "Front"
w.command("sketch")


def px(u, v):
    return tuple(ed.to_screen(ed.to_world((u, v)))[0])


def press(u, v, shift=False):
    w.shift = shift
    ed.press(*px(u, v))


def drag(u0, v0, u1, v1):
    ed.press(*px(u0, v0))
    for k in (0.3, 0.6, 1.0):
        ed.move(*px(u0 + (u1 - u0) * k, v0 + (v1 - v0) * k))
    ed.release(*px(u1, v1))


def ui():
    return w.panel_widgets


def rec():
    return ed.m.texts[ed.tx["id"]] if ed.tx else None


def bbox(m):
    a = np.vstack(list(m.tl.values()))
    return a.min(axis=0), a.max(axis=0)


# ---- the panel
undo0 = len(w.undo)
w.command("text")
ok(ed.tx is not None and ed.tool == "text" and ed.tx["new"], "Tools > Text opens the panel inside the open sketch (a new text)")
ok(len(ed.m.texts) == 1 and len(ed.m.tl) > 0, "a text is already in the sketch (live): its letters are there")
u = ui()
ok(u["text"] is not None and u["font"] is not None and u["bold"] is not None and u["italic"] is not None, "boxes: Text, Font, Bold, Italic")
ok(set(u["fields"]) == {"h", "w", "sp", "ang", "x", "y"}, f"boxes: height, width %, spacing %, angle, centre X, centre Y ({sorted(u['fields'])})")
ok(u["follow"] is not None and u["curve"] is None, "Follow a curve is a tick; its curve box appears when it is ticked")
ok(u["ok"].isEnabled() and u["cancel"] is not None and u["delete"] is None, "OK and Cancel (no Delete for a new text)")
ok(MSG[-1].startswith("Type the text, then press OK. Drag the letters to move, the round handle to turn"), "prompt: " + MSG[-1])
ok(len(w.undo) == undo0, "opening the panel is not an undo step")

u["text"].setPlainText("Open Para")
ok(rec()["text"] == "Open Para", "typing changes the text")
u["fields"]["h"].setText("10")
lo, hi = bbox(ed.m)
cap = max(float(q[:, 1].max() - q[:, 1].min()) for q in (ed.m.tl[i] for i in ed.m.tinfo[ed.tx["id"]]["ids"]) if q[:, 1].max() - q[:, 1].min() > 8)
ok(abs(cap - 10.0) < 1.0 and (hi[0] - lo[0]) > 40, f"letter height 10: the tallest letter is {cap:.1f} high (the word {hi[1] - lo[1]:.1f} with the descender of the p), {hi[0] - lo[0]:.0f} wide")
regs = sk.regions(ed.m)
ok(len(regs) >= 6 and any(r["holes"] for r in regs), f"the letters are regions; O, P, a, e have holes ({len(regs)} regions)")
w0 = hi[0] - lo[0]
u["fields"]["w"].setText("150")
lo, hi = bbox(ed.m)
ok(abs((hi[0] - lo[0]) / w0 - 1.5) < 0.02, "letter width 150 % makes the word 1.5 times as wide")
u["fields"]["w"].setText("100")
u["fields"]["sp"].setText("200")
lo, hi = bbox(ed.m)
ok((hi[0] - lo[0]) > w0 * 1.15, "letter spacing 200 % spreads the letters")
u["fields"]["sp"].setText("100")
u["fields"]["h"].setText("abc")
ok(bool(u["error"].text()) and rec()["h"] == 10.0, "a height that is not a number shows a message and changes nothing")
u["fields"]["h"].setText("10")
u["bold"].setChecked(True)
ok(rec()["bold"] is True, "Bold")
u["bold"].setChecked(False)
u["font"].setCurrentText("NoSuchFont123") if u["font"].findText("NoSuchFont123") >= 0 else rec().update(font="NoSuchFont123")
ed.tx_regen()
ed.text_sync_note()
ok("not installed" in " ".join(ed.m.tmsg), "a font that is not installed says so: " + " ".join(ed.m.tmsg))
rec()["font"] = st.default_family()
ed.tx_regen()

# ---- moving and turning
rec().update(x=0.0, y=0.0, ang=0.0)
ed.tx_regen()
ed.redraw()
info = ed.m.tinfo[ed.tx["id"]]
ok(info["mode"] == "straight" and abs(info["centre"][0]) < 1e-6, "straight text: its centre is the middle of its frame")
lo, hi = bbox(ed.m)
# a point on a letter: the first vertex of the first loop
q = ed.m.tl[min(ed.m.tl)][0]
drag(q[0], q[1], q[0] + 12.0, q[1] - 7.0)
ok(abs(rec()["x"] - 12.0) < 0.2 and abs(rec()["y"] + 7.0) < 0.2, f"dragging the letters moves the text ({rec()['x']:.2f}, {rec()['y']:.2f})")
ok(abs(float(u["fields"]["x"].text()) - rec()["x"]) < 0.01, "the Centre X box follows the drag")
ok(len(w.undo) == undo0, "a drag in the panel is not an undo step by itself")
fr = ed.text_frame(ed.tx["id"])
ok(fr is not None and fr["handle"][1] > fr["top"][1], "a round handle stands above the top of the frame")
h0 = np.array(fr["handle"])
c = np.array(fr["centre"])
drag(h0[0], h0[1], c[0] + 30.0, c[1])
ok(abs(rec()["ang"] + 90.0) < 0.6, f"dragging the round handle to the right of the centre turns the text to -90 degrees ({rec()['ang']:.1f})")
c2 = np.array(ed.m.tinfo[ed.tx["id"]]["centre"])
ok(np.hypot(*(c2 - c)) < 1e-6, "turning is about the centre of the text: the centre stays")
u["fields"]["ang"].setText("0")
ok(rec()["ang"] == 0.0, "the Angle box turns it back")

# ---- follow a circle
cid = None


def add_circle_and_oval():
    m = ed.m
    c0 = m.add_point(0.0, 0.0)
    ci = m.add_circle(c0, 40.0)
    m.texts[ed.tx["id"]]["x"] = 0.0
    sk.add_slot_straight(m, (100, 0), (160, 0), (130, 25))
    m.solve()
    return ci


ci = add_circle_and_oval()
ed.redraw()
u["follow"].setChecked(True)
u = ui()
ok(u["curve"] is not None and u["auto"] is not None and set(u["sides"]) == {"out", "in"} and u["bend"] is not None and "pos" in u["fields"] and "ang" not in u["fields"],
   "Follow a curve: the curve box, Auto closed loop, Outside / Inside, Bend, Position along the curve (no angle or centre)")
ok(MSG[-1].startswith("Click the curve the text follows"), "prompt asks for the curve: " + MSG[-1])
rec()["h"] = 6.0
press(40.0, 0.0)
ed.release(*px(40.0, 0.0))
u = ui()
ok(rec()["curve"] == [["ci", ci]] and abs(rec()["pos"]) < 1.0, f"a click on the circle picks it; the text starts where it was clicked (pos {rec()['pos']:.2f})")
allp = np.vstack(list(ed.m.tl.values()))
r = np.hypot(*allp.T)
ok(r.min() > 36.5 and r.max() < 48.0, f"outside: the letters stand on the circle, tops away from the centre (radius {r.min():.1f} to {r.max():.1f})")
u["sides"]["in"].click()
allp = np.vstack(list(ed.m.tl.values()))
r = np.hypot(*allp.T)
ok(r.max() < 42.5 and r.min() > 30.0, f"inside: the tops point to the centre (radius {r.min():.1f} to {r.max():.1f})")
u["sides"]["out"].click()
p_before = rec()["pos"]
L = 2 * math.pi * 40.0
u["fields"]["pos"].setText(str(L / 4))
ok(abs(rec()["pos"] - L / 4) < 1e-6, "typing the position along the curve sets it")
lo, hi = bbox(ed.m)
ok(lo[1] > -5 and (hi[0] + lo[0]) / 2 < 20 and (hi[1] + lo[1]) / 2 > 20, "a quarter of the way round (anti-clockwise from the right) the text is at the top, reading left to right")
# sliding with the letters
q = ed.m.tl[min(ed.m.tl)][0]
pos0 = rec()["pos"]
ang0 = math.atan2(q[1], q[0])
tq = 25.0 * math.pi / 180
nq = (40.0 * math.cos(ang0 + tq), 40.0 * math.sin(ang0 + tq))
drag(q[0], q[1], nq[0] * (np.hypot(*q) / 40.0), nq[1] * (np.hypot(*q) / 40.0))
slide = (rec()["pos"] - pos0 + L / 2) % L - L / 2
ok(abs(slide - 40.0 * tq) < 1.5 or abs(slide + 40.0 * tq) < 1.5, f"dragging the letters slides them round the circle ({slide:.1f} mm for {40.0 * tq:.1f})")
ok(abs(float(ui()["fields"]["pos"].text()) - rec()["pos"]) < 0.01, "the Position box follows the slide")
# bend off
n_loops = len(ed.m.tl)
u["bend"].setChecked(False)
ok(len(ed.m.tl) == n_loops and rec()["bend"] is False, "Bend off: the same letters, each standing straight on the curve")
u["bend"].setChecked(True)

# ---- follow an oval (Slot outline): one click takes the whole outline
pieces = [("ln", i) for i in ed.m.lns if ("ln", i) not in ed.m.constr] + [("ar", i) for i in ed.m.ars]
ed.text_drop_curve()
u = ui()
ok(rec()["curve"] is None and ed.tx["follow"], "removing the curve from its box lets a new one be picked")
press(130.0, 25.0)
ed.release(*px(130.0, 25.0))
ok(sorted(tuple(k) for k in rec()["curve"]) == sorted(pieces), f"Auto closed loop: one click on the oval takes its whole outline ({len(rec()['curve'])} pieces)")
ok(abs(rec()["pos"] - ed.m.tinfo[ed.tx["id"]]["path"].project((130.0, 25.0))) < 1e-3, "the text starts where the outline was clicked")
path = ed.m.tinfo[ed.tx["id"]]["path"]
ok(path.closed and abs(path.L - (2 * 60 + 2 * math.pi * 25)) < 0.5, f"the outline is one closed curve of the right length ({path.L:.1f})")
# the right end (tight), outside
rec().update(side="out", h=6.0, pos=path.project((185.0, 0.0)), text="open para")
ed.tx_regen()
lo, hi = bbox(ed.m)
ok(lo[0] > 160 - 1 and hi[0] < 160 + 25 + 7 and lo[1] < -15 and hi[1] > 15, f"'open para' on the tight right end, outside: round the end of the oval ({lo.round(0)} to {hi.round(0)})")
pts = np.vstack(list(ed.m.tl.values()))
d_end = np.hypot(pts[:, 0] - 160, pts[:, 1])
ok(np.count_nonzero(pts[:, 0] > 160) > 0 and d_end[pts[:, 0] > 160].min() > 21.5, "outside: no letter point comes inside the end of the oval")
rec().update(pos=path.project((130.0, -25.0)))                      # the bottom: upside down, like any text walked round the outside
ed.tx_regen()
lo, hi = bbox(ed.m)
ok(lo[1] < -25 and hi[1] < -15, "anywhere round the loop: at the bottom the letters stand outside, upside down")
rec().update(side="in", pos=path.project((130.0, -25.0)), h=5.0)
ed.tx_regen()
lo, hi = bbox(ed.m)
ok(hi[1] < -10 and lo[1] > -30, "inside at the bottom: the letters stand inside the oval, reading left to right")
rec().update(side="out", h=6.0)
# a tick off: only one piece
u["auto"].setChecked(False)
ed.text_drop_curve()
press(130.0, 25.0)
ed.release(*px(130.0, 25.0))
ok(len(rec()["curve"]) == 1, "without Auto closed loop a click takes just the piece")
# the text is in the sketch, not in the wires: the solver does not see it
ok(len(ed.m.pts) < 30 and len(ed.m.tl) > 5, f"the letters are not points or lines of the sketch ({len(ed.m.pts)} points, {len(ed.m.tl)} outlines)")
u["auto"].setChecked(True)
ed.text_drop_curve()
press(130.0, 25.0)
ed.release(*px(130.0, 25.0))
rec().update(pos=path.project((185.0, 0.0)))
ed.tx_regen()

# ---- OK is one undo step; Cancel / Esc / another tool leave everything as it was
n_texts = len(ed.m.texts)
ok(ed.text_ok() is True and ed.tx is None and ed.tool == "select", "OK keeps the text and closes the panel")
ok(len(w.undo) == undo0 + 1, f"OK is one undoable edit ({len(w.undo) - undo0})")
sid = ed.sk_id
ok(len(w.doc.models[sid].texts) == 1 and "texts" in w.doc.feature(sid)["model"], "the text is saved with the sketch")
js = w.doc.to_json()
d2 = pm.Document.from_json(js)
d2.rebuild()
m2 = d2.models[d2.features[0]["id"]]
ok(len(m2.tl) == len(ed.m.tl) and all(np.allclose(m2.tl[k], ed.m.tl[k]) for k in m2.tl), "saved and opened again: the same letters")
ok(all(np.allclose(m2.tl[k], w.doc.models[sid].tl[k]) for k in m2.tl), "... and the rebuilt sketch has them too")

# ---- Select tool: click a letter, drag, delete, double-click to edit
tid = next(iter(ed.m.texts))
q = ed.m.tl[min(ed.m.tl)][0]
n_undo = len(w.undo)
press(q[0], q[1])
ed.release(*px(q[0], q[1]))
ok(("tx", tid) in ed.sel, "the Select tool picks a text by its letters")
w.shift = False
c0 = dict(ed.m.texts[tid])
drag(q[0], q[1], q[0] + 5.0, q[1] + 0.0)
ok(len(w.undo) == n_undo + 1, "dragging a text with the Select tool is one undoable edit")
ok(ed.m.texts[tid]["pos"] != c0["pos"], "... and it slid along its curve")
ed.double_click()
ok(ed.tx is not None and not ed.tx["new"] and ed.tx["id"] == tid, "double-click opens the panel for that text (Edit Text)")
ok(ui()["delete"] is not None and ui()["follow"].isChecked() and ui()["curve"] is not None, "the panel shows its curve and a Delete button")
pos_was = rec()["pos"]
rec()["text"] = "changed"
ed.tx_regen()
ed.text_cancel()
ok(ed.m.texts[tid]["text"] == "open para" and ed.m.texts[tid]["pos"] == pos_was, "Cancel puts the text back as it was")
ok(len(w.undo) == n_undo + 1, "Cancel is no undo step")
ed.open_text(tid)
ed.reset_tool("line")
ok(ed.tx is None and ed.tool == "line", "choosing another tool closes the panel")
ed.reset_tool("select")
ed.open_text(tid)
ed.cancel()
ok(ed.tx is None, "Esc closes the panel")

# ---- the curve is deleted: the text stays where it is
circ = next(iter(ed.m.cis))
tid2 = None
w.command("text")
ed.tx["follow"] = True
tid2 = ed.tx["id"]
rec().update(curve=[["ci", circ]], pos=0.0, h=5.0)
ed.tx_regen()
ed.text_ok()
k_before = len(ed.m.tl)
bb = lambda m, t: (lambda a: (a.min(axis=0) + a.max(axis=0)) / 2)(np.vstack([m.tl[k] for k in m.tinfo[t]["ids"]]))
where = bb(ed.m, tid2)
ed.sel = [("ci", circ)]
ed.delete_selected()
m_ = w.doc.models[ed.sk_id]
ok(m_.texts[tid2]["curve"] is None, "delete the circle a text follows: the text becomes plain text where it was")
where2 = bb(m_, tid2)
ok(np.allclose(where, where2, atol=0.05), f"... with its middle at the same place ({where.round(1)} -> {where2.round(1)})")

# ---- the Select tool deletes a text
ed.sel = [("tx", tid)]
ed.delete_selected()
ok(tid not in w.doc.models[ed.sk_id].texts and not any(k // 1000 == tid for k in w.doc.models[ed.sk_id].tl), "Delete removes the selected text and its letters")
w.do_undo()
ok(tid in w.doc.models[ed.sk_id].texts, "Undo brings it back")

# ---- a curve that runs through the letters is still picked by a click (the letters are not grabbed while the curve is awaited)
ed.command_text()
tid3 = ed.tx["id"]
ed.m.texts[tid3].update(text="Open Para", h=10.0, x=0.0, y=0.0)
ed.text_toggle("follow", True)
small = ed.m.add_circle(ed.m.add_point(0.0, 0.0), 12.0)
ed.m.solve()
ed.redraw()
ok(st.hit(ed.m, tid3, (12.0, 0.0), 0.5) or st.hit(ed.m, tid3, (0.0, 12.0), 0.5) or st.hit(ed.m, tid3, (-12.0, 0.0), 0.5),
   "(the small circle of 12 mm runs through the letters of the straight text)")
press = None
for uv_ in ((12.0, 0.0), (-12.0, 0.0), (0.0, 12.0), (0.0, -12.0)):
    if st.hit(ed.m, tid3, uv_, ed.tx_tol(5.0)):
        press = uv_
        break
ok(press is not None, f"a point of the circle that lies on a letter {press}")
ed.press(*px(*press))
ed.release(*px(*press))
ok(ed.tx_rec()["curve"] == [["ci", small]] and ed.txd is None, "a click there picks the circle; it does not start dragging the letters")
ed.text_escape()

# ---- units: the size follows a change of unit
mm_ = sc.Model()
mm_.texts[3] = st.new_record("A", h=10.0, x=5.0, y=7.0)
mm_.scale_all(2.0)
ok(mm_.texts[3]["h"] == 20.0 and mm_.texts[3]["x"] == 10.0 and mm_.texts[3]["y"] == 14.0, "scaling the sketch scales its texts")

# ---- Extrude and Cut use the letters
d3 = pm.Document()
m3 = sk.new_model()
sk.add_rect_corner(m3, (-60, -25), (60, 25))
f0 = d3.add(pm.new_feature("sketch", plane={"base": "Front"}, model=m3.to_json()))
e0 = d3.add(pm.new_feature("extrude", sketch=f0["id"], depth="10"))
m4 = sk.new_model()
m4.texts[7] = st.new_record("Open Para", h=10.0)
f1 = d3.add(pm.new_feature("sketch", plane={"base": "Front"}, model=m4.to_json()))
e1 = d3.add(pm.new_feature("cut", sketch=f1["id"], depth="2"))
d3.rebuild()
v0, v1 = d3.after[e0["id"]].volume, d3.after[e1["id"]].volume
mm3 = d3.models[f1["id"]]
regs = sk.regions(mm3)


def loop_area(loop):
    q = np.vstack([mm3.tl[it[1]] for it in loop])
    return abs(0.5 * float(np.sum(q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1])))


A = sum(loop_area(rg["outer"]) - sum(loop_area(h) for h in rg["holes"]) for rg in regs)
ok(d3.status.get(e1["id"]) in (None, "", "ok"), "Cut builds with no error: " + str(d3.status.get(e1["id"])))
ok(abs((v0 - v1) - A * 2.0) < 0.5 and v1 < v0, f"Cut 2 deep removes the letters: {v0 - v1:.1f} mm3 = {A:.1f} mm2 x 2 (holes of O, P, a, e stay)")
d4 = pm.Document()
m5 = sk.new_model()
m5.texts[7] = st.new_record("Open Para", h=10.0)
g1 = d4.add(pm.new_feature("sketch", plane={"base": "Front"}, model=m5.to_json()))
g2 = d4.add(pm.new_feature("extrude", sketch=g1["id"], depth="3"))
d4.rebuild()
ok(abs(d4.after[g2["id"]].volume - A * 3.0) < 1.0, f"Extrude boss of the letters alone: {d4.after[g2['id']].volume:.1f} mm3 = {A:.1f} mm2 x 3 (the letters' holes are holes)")
ok(len(d3.sketch_lines(d3.feature(f1["id"]))) >= len(mm3.tl), "the part window draws the letters of the sketch")

# ---- letters that stand on the circle they follow: the circle's face has them as notches (they touch its outline), not as holes that touch the outline
for side_ in ("in", "out"):
    d5 = pm.Document()
    m6 = sk.new_model()
    sk.add_rect_corner(m6, (-60, -35), (60, 35))
    h0 = d5.add(pm.new_feature("sketch", plane={"base": "Top"}, model=m6.to_json()))
    h1 = d5.add(pm.new_feature("extrude", sketch=h0["id"], depth="10"))
    m7 = sk.new_model()
    cid7 = m7.add_circle(m7.add_point(0.0, 0.0), 25.0)
    m7.texts[1] = st.new_record("OPEN PARA", h=9.0, curve=[["ci", cid7]], side=side_, pos=0.0)
    h2 = d5.add(pm.new_feature("sketch", plane={"base": "Top", "offset": "10"}, model=m7.to_json()))
    h3 = d5.add(pm.new_feature("cut", sketch=h2["id"], depth="2"))
    d5.rebuild()
    sol = d5.after[h3["id"]]
    disc = math.pi * 25.0 ** 2 * 2.0
    mm7 = d5.models[h2["id"]]
    def shoelace(q):
        return abs(0.5 * float(np.sum(q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1])))

    def inside_poly(pt, q):
        x, y = pt
        x2, y2 = np.roll(q[:, 0], -1), np.roll(q[:, 1], -1)
        cross = ((q[:, 1] > y) != (y2 > y)) & (x < (x2 - q[:, 0]) * (y - q[:, 1]) / np.where(y2 != q[:, 1], y2 - q[:, 1], 1.0) + q[:, 0])
        return bool(np.count_nonzero(cross) % 2)

    letters = 0.0                                              # the net area of the letters: a counter (the inside of an O) takes away
    for k, q in mm7.tl.items():
        depth_ = sum(1 for k2, q2 in mm7.tl.items() if k2 != k and inside_poly(q[len(q) // 3], q2))
        letters += shoelace(q) * (1 if depth_ % 2 == 0 else -1)
    ok(d5.status.get(h3["id"]) in (None, "", "ok") and sol.is_valid, f"text {side_}side its circle: Cut gives a valid solid ({d5.status.get(h3['id'])})")
    try:
        meshed = sum(1 for _ in d5.mesh(sol)) > 0
    except Exception as ex_:
        meshed = False
    ok(meshed, f"... and the part window can draw it (every face can be meshed)")
    removed = d5.after[h1["id"]].volume - sol.volume
    want = (disc - 2.0 * letters) if side_ == "in" else (disc + 2.0 * letters)
    ok(abs(removed - want) < 2.0, f"... it removed {removed:.1f} mm3 = the disc {'less' if side_ == 'in' else 'plus'} the letters ({want:.1f})")

print()
print("ALL OK" if not BAD else f"{len(BAD)} FAILED: {BAD}")
sys.exit(1 if BAD else 0)
