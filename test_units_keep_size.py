"""Switching File > Units must not change the model.  The element size 6 mm is shown as 0.23622047 in; reading that text back gave 5.99999994 mm, and the mesh of the same part
came out with other numbers of elements (349 or 355) and the stress changed in the third digit.  The table now keeps the exact size it showed until somebody types over it.
Also the label of the geometry says '1 body' and '1 face', not '1 bodies' and '1 faces'."""
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
UDIR = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_USER_DIR"] = UDIR
HERE = os.path.dirname(os.path.abspath(__file__))
SIM = next(p for p in (os.path.join(HERE, "addons_src", "simulation"), os.path.join(HERE, "dev_addons", "simulation")) if os.path.isdir(p))
sys.path[:0] = [HERE, SIM, os.path.join(HERE, "dev_addons", "solid_fea"), os.path.join(HERE, "addons_src", "parametric"), os.path.join(HERE, "shared")]
from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
import pm_model as pm, sk_tools as sk
import solid_base
import unitctl

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


class Bare(solid_base.SolidBase):
    kind = "solid"
    label = "Bare window"

    def show_field(self, mesh_only=False):
        pass


T = tempfile.mkdtemp(prefix="opara_keep_size_")
d = pm.Document(); d.params = {"T": "10"}
s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
r = sk.add_rect_corner(m, (0, 0), (100, 10))
m.add_con("dim_h", [("ln", r["lns"][0])], value=100.0); m.add_con("dim_v", [("ln", r["lns"][1])], value=10.0)
sk.solve_model(m); d.store_sketch(s["id"])
d.add(pm.new_feature("extrude", sketch=s["id"], depth="T")); d.rebuild()
part = os.path.join(T, "bar.gpd"); open(part, "w").write(d.to_json())

METRIC, US = "Metric (mm, kg, N, s, MPa)", "US (in, lbf, psi)"
unitctl.set_units(METRIC, notify=False, persist=False)
w = Bare(threaded=False)
ok(w.create_project(os.path.join(T, "bar_base")) and w.import_file(part), "a project with the part")
w.set_size("6")
w.inputs_changed()
ok(w.read_sizes()[0] == 6.0, f"the size typed as 6 mm is 6 mm: {w.read_sizes()[0]!r}")
for system in (US, METRIC, US, US, METRIC):
    unitctl.set_units(system, notify=False, persist=False)
    w.units_changed()
    w.inputs_changed()
    h = w.read_sizes()[0]
    ok(h == 6.0 and w.setup["h"] == 6.0, f"in {system} the size is still exactly 6 mm: read {h!r}, setup {w.setup['h']!r}")
unitctl.set_units(US, notify=False, persist=False)
w.units_changed()
ok(w.size_table.item(0, 1).text() == "0.23622047", f"in inches the table shows {w.size_table.item(0, 1).text()}")
w.size_table.item(0, 1).setText("0.25")                          # typed over: now the text is what counts
ok(abs(w.read_sizes()[0] - 6.35) < 1e-9, f"0.25 in typed over it is 6.35 mm: {w.read_sizes()[0]!r}")
w.size_table.item(0, 1).setText("auto (0.2362)")
ok(w.read_sizes()[0] == 0.0, "'auto' is automatic")
w.set_size("")
w.inputs_changed()
ok(w.read_sizes()[0] == 0.0, "a blank size is automatic and stays so after a change of units")
unitctl.set_units(METRIC, notify=False, persist=False)
w.units_changed()
ok(w.read_sizes()[0] == 0.0, "automatic stays automatic")

g0 = w.geom
txt = w.geo_lbl.text()
ok("6 faces" in txt and "bod" not in txt, f"a part: {txt}")
g1 = dict(g0); g1["faces"] = list(g0["faces"][:1]); g1.pop("orig", None)
w.geom = g1; w.set_geo_text()
ok("1 face," in w.geo_lbl.text() and "1 faces" not in w.geo_lbl.text(), f"one face is not '1 faces': {w.geo_lbl.text()}")
g2 = dict(g0); g2["bodies"] = [{"name": "A"}]; g2["faces"] = [dict(f, interface=False) for f in g0["faces"]]
w.geom = g2; w.set_geo_text()
ok("1 body" in w.geo_lbl.text() and "1 bodies" not in w.geo_lbl.text(), f"one body is not '1 bodies': {w.geo_lbl.text()}")
g3 = dict(g2); g3["bodies"] = [{"name": "A"}, {"name": "B"}]
w.geom = g3; w.set_geo_text()
ok("2 bodies" in w.geo_lbl.text(), f"two bodies: {w.geo_lbl.text()}")
w.geom = g0

print(f"\n{len(FAILS)} failed")
sys.exit(1 if FAILS else 0)
