"""Names through sub-assemblies: a mate in the top assembly that points at a face of a part INSIDE a sub-assembly (a face there is called <component>/<its name in the part>, one more
component name for every level) follows the part when the part changes, one level and two levels down, and says so when the face is gone.

  level 1   top assembly = [sub-assembly (plate with holes + a block on it, a file of its own)] + a pin; Concentric with a hole, Coincident with the plate top (a face of the part inside)
  level 2   top2 assembly = [top (a sub-assembly that holds the sub-assembly)] + a pin; the same two mates, one level deeper
The plate (a file) is edited on disk (the parameters of naming_cases.plate_holes), the Rebuild button of the TOP assembly is pressed, and the pin must stand where it is worked out by hand
(W/2 - OFF, H/2 - OFF, T), as it does when the same mates are made again from scratch.  With the hole taken away: the Concentric says it cannot find its face, the Coincident follows."""
import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtWidgets import QApplication, QMessageBox

app = QApplication.instance() or QApplication([])
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)

import asm_model as am
import gpd_app
import naming_cases as nc


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    assert cond, msg


tmp = tempfile.mkdtemp(prefix="opara_sub_")
P = lambda n: os.path.join(tmp, n)
DEFAULT = dict(nc.DEFAULT["plate_holes"])


def write_plate(**over):
    open(P("plate.gpd"), "w", encoding="utf-8").write(nc.build("plate_holes", **dict(DEFAULT, **over)).to_json())


def write_flat_plate():
    open(P("plate.gpd"), "w", encoding="utf-8").write(nc.build("plate", W=DEFAULT["W"], H=DEFAULT["H"], T=DEFAULT["T"]).to_json())


def item(w, c, kind, el):
    solid = w.solid_of(c)
    pool = {"face": solid.faces(), "edge": solid.edges(), "vertex": solid.vertices()}[kind]
    idx = next(i for i, x in enumerate(pool) if x == el)
    return {"cid": c["id"], "kind": kind, "idx": idx, "pt": None, "ref": {"c": c["id"], "k": kind, "r": {"face": am.face_ref, "edge": am.edge_ref, "vertex": am.vertex_ref}[kind](el, solid)}, "label": kind.title()}


def make_mate(w, mtype, ca, ela, cb, elb, kind="face"):
    w.mate_start()
    w.set_mate_type(mtype)
    for c, el in ((ca, ela), (cb, elb)):
        it = item(w, c, kind, el)
        w.add_mate_ref(it["ref"], it)
    w.mate_preview()
    assert not w.mate_error, w.mate_error
    w.mate_ok()
    w.mate_ok()


def plate_top(solid):                                           # the biggest face that looks up (the plate's top, whatever else stands on it)
    return max(nc.faces_where(solid, "PLANE", (0, 0, 1)), key=lambda f: f.area)


def assembly_of(paths, save_as=None):
    sh = gpd_app.AppShell([])
    w = sh.new_assembly()
    w.insert_files(paths)
    if save_as:
        w.path = save_as
        w.save()
    return sh, w


def build_level(depth):
    """-> (shell, top window, component of the sub-assembly, pin component)."""
    write_plate()
    open(P("blk.gpd"), "w", encoding="utf-8").write(nc.block(10.0, 10.0, 6.0).to_json())
    open(P("pin.gpd"), "w", encoding="utf-8").write(nc.pin(2.0, 20.0).to_json())
    sh_s, w_s = assembly_of([P("plate.gpd"), P("blk.gpd")])
    cp, cb = w_s.asm.components[:2]
    make_mate(w_s, "coincident", cp, plate_top(w_s.solid_of(cp)), cb, nc.role_bottom(w_s.solid_of(cb)))
    assert all(v == "ok" for v in w_s.asm.status.values()), w_s.asm.status
    w_s.path = P("sub.gpa")
    w_s.save()
    inner = "sub.gpa"
    if depth == 2:
        sh_m, w_m = assembly_of([P("sub.gpa")], save_as=P("mid.gpa"))
        inner = "mid.gpa"
    sh, w = assembly_of([P(inner), P("pin.gpd")])
    cs, cpin = w.asm.components[:2]
    solid = w.solid_of(cs)
    hole = nc.role_holes(solid)[-1]
    make_mate(w, "concentric", cs, hole, cpin, nc.role_cyl(w.solid_of(cpin)))
    make_mate(w, "coincident", cs, plate_top(solid), cpin, nc.role_bottom(w.solid_of(cpin)))
    return sh, w, cs, cpin


def pin_at(w, cpin):
    R, t = w.asm.pose(w.asm.comp(cpin["id"]))
    return np.array(t, float), np.array(R, float)


def hand(p):
    return np.array([p["W"] / 2 - p["OFF"], p["H"] / 2 - p["OFF"], p["T"]])


EDITS = [{"T": 16.0}, {"T": 30.0}, {"OFF": 6.0}, {"OFF": 14.0}, {"D": 3.0}, {"D": 9.0}, {"W": 60.0}, {"W": 120.0}, {"H": 70.0}, {"CB": 5.0},
         {"W": 100.0, "H": 70.0, "T": 20.0, "OFF": 12.0}, {"OFF": 6.0, "D": 4.0, "T": 25.0, "W": 110.0}]
steps = 0
for depth in (1, 2):
    sh, w, cs, cpin = build_level(depth)
    t0, R0 = pin_at(w, cpin)
    check(all(v == "ok" for v in w.asm.status.values()), f"level {depth}: two mates hold at the start, the pin is at {np.round(t0, 3)}")
    check(np.allclose(t0, hand(DEFAULT), atol=1e-3), f"level {depth}: and that is where it is worked out by hand {hand(DEFAULT)}")
    nm = [m for m in w.asm.mates]
    first = [r["r"].get("name") for m in nm for r in m["refs"] if r["c"] == cs["id"]]
    check(all(n and n[0].startswith(cs["id"] + "/") for n in first), f"level {depth}: the names of the faces inside the sub-assembly start with the component: {[n[0] for n in first]}")
    if depth == 2:
        check(all(n[0].startswith("C1/C1/F") for n in first), f"level {depth}: and carry the component of every level: {[n[0] for n in first]}")
    for ed in EDITS + [dict()]:
        p = dict(DEFAULT, **ed)
        write_plate(**ed)
        w.said = []
        say = w.say
        w.refresh_parts(manual=True)
        rep = w.follow_report
        t, R = pin_at(w, cpin)
        steps += 1
        check(rep["mates"] == 2 and rep["followed"] == 2 and not rep["lost"] and not rep["ambiguous"], f"level {depth} {ed}: 2 mates followed ({rep['followed']}/{rep['mates']})")
        check(all(v == "ok" for v in w.asm.status.values()) and np.allclose(t, hand(p), atol=2e-3), f"level {depth} {ed}: the pin is at {np.round(t, 3)}, by hand {hand(p)}")
        check(np.allclose(R[:, 2], R0[:, 2], atol=1e-4), f"level {depth} {ed}: and stands the same way")
    # the hole is gone: the Concentric cannot find its face, the Coincident follows
    write_flat_plate()
    w.refresh_parts(manual=True)
    rep = w.follow_report
    check(rep["mates"] == 2 and rep["followed"] == 1 and len(rep["lost"]) == 1, f"level {depth}: no hole any more: one mate followed, one lost ({rep['followed']}/{rep['mates']}, {[x[1] for x in rep['lost']]})")
    check("no longer exists" in rep["lost"][0][1], f"level {depth}: and it says why: {rep['lost'][0][1]}")
    t, R = pin_at(w, cpin)
    check(abs(t[2] - DEFAULT["T"]) < 2e-3, f"level {depth}: the Coincident with the plate top still holds the pin at z={t[2]:.3f}")
    # saved and reopened: the names are in the file
    top_path = P(f"top{depth}.gpa")
    w.path = top_path
    w.save()
    sh2 = gpd_app.AppShell([top_path])
    w2 = sh2.cur()
    names = [r["r"].get("name") for m in w2.asm.mates for r in m["refs"] if r["c"] == cs["id"]]
    check(all(n for n in names), f"level {depth}: saved and reopened, the mates still carry their names {names}")
print(f"{steps} Rebuilds through sub-assemblies")
check(steps >= 26, "enough steps")
print("OK naming subasm")
