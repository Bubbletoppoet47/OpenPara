"""Part Generator and File > Units: the Calculated list under the boxes of a gear (diameters, pitches, lead) is in the length unit of the program, like the boxes above it.
(It stayed in millimetres whatever File > Units said.)  The module is defined in mm and stays in mm."""
import os as _o, sys as _s
_s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.abspath(__file__)), "addons_src", "partgen"))
import tempfile
_o.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
_o.environ["QT_QPA_PLATFORM"] = "offscreen"
import ext, partgen_ext; partgen_ext.register(ext)
import faulthandler; faulthandler.dump_traceback_later(200, exit=True)
from PyQt6.QtWidgets import QApplication, QFormLayout, QLabel
app = QApplication([])
import partgen, pm_app, unitctl

MM, IN = "Metric (mm, kg, N, s, MPa)", "US (in, lbf, psi)"
n_ok = 0


def ok(c, m):
    global n_ok
    assert c, m
    n_ok += 1


# the numbers alone (no window)
unitctl.set_units(MM, notify=False, persist=False)
v = partgen.numbers("Spur gear", partgen.defaults("Spur gear"), float)
r = dict(partgen.readouts("Spur gear", v))
ok(r["Pitch diameter"] == "40.0000 mm" and r["Module (normal)"] == "2 mm", f"mm: {r}")
unitctl.set_units(IN, notify=False, persist=False)
r = dict(partgen.readouts("Spur gear", v))
ok(r["Pitch diameter"] == "1.5748 in" and r["Outside diameter"].endswith(" in") and r["Circular pitch"].endswith(" in") and r["Base pitch"].endswith(" in"), f"in: {r}")
ok(r["Module (normal)"] == "2 mm" and r["Diametral pitch"].endswith("/in"), "the module stays in mm, the diametral pitch is per inch")
h = partgen.defaults("Helical gear")
rh = dict(partgen.readouts("Helical gear", partgen.numbers("Helical gear", h, float)))
ok(rh["Lead"].endswith(" in") and rh["Transverse module"].endswith(" mm"), f"helical: {rh}")
rr = dict(partgen.readouts("Ring gear", partgen.numbers("Ring gear", partgen.defaults("Ring gear"), float)))
ok(all(rr[k].endswith(" in") for k in ("Pitch diameter", "Outside diameter", "Base diameter", "Circular pitch")), f"ring: {rr}")
unitctl.set_units(MM, notify=False, persist=False)

# in the panel, flipped while it is open
w = pm_app.MainWindow(); w.new_doc()
partgen_ext.edit(w, None); app.processEvents()


def reads():
    out = {}
    for lay in w.props.findChildren(QFormLayout):
        for i in range(lay.rowCount()):
            li, fi = lay.itemAt(i, QFormLayout.ItemRole.LabelRole), lay.itemAt(i, QFormLayout.ItemRole.FieldRole)
            if li is not None and fi is not None and isinstance(li.widget(), QLabel) and isinstance(fi.widget(), QLabel):
                out[li.widget().text()] = fi.widget().text()
    return out


ok(reads().get("Pitch diameter") == "40.0000 mm", f"the panel in mm: {reads()}")
unitctl.set_units(IN, notify=True, persist=False); w.units_changed(); app.processEvents()      # (the program window tells each tab)
ok(reads().get("Pitch diameter") == "1.5748 in", f"the panel after File > Units flipped to inches: {reads()}")
unitctl.set_units(MM, notify=True, persist=False); w.units_changed(); app.processEvents()
ok(reads().get("Pitch diameter") == "40.0000 mm", "and back to mm")
print("OK", n_ok, "checks")
