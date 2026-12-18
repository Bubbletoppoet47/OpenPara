"""The Mesh page in every 2D and 3D analysis window (2D FEA, 2D Thermal, 2D CFD, 3D FEA, 3D Thermal, 3D Fluid): the Details start at the top of their area and take only the
height they need (they are not stretched over the whole column), and "Advanced mesh options" makes the page longer: the column scrolls it, up and down only, and the ribbon of the steps
stays in view."""
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
HERE = os.path.dirname(os.path.abspath(__file__))
SIM = next(p for p in (os.path.join(HERE, "addons_src", "simulation"), os.path.join(HERE, "dev_addons", "simulation")) if os.path.isdir(p))
sys.path[:0] = [HERE, SIM, os.path.join(HERE, "dev_addons", "thermal2d"), os.path.join(HERE, "dev_addons", "solid_fea"), os.path.join(HERE, "dev_addons", "thermal3d"),
                os.path.join(HERE, "dev_addons", "cfd3d"), os.path.join(HERE, "addons_src", "parametric"), os.path.join(HERE, "shared")]
from PyQt6.QtWidgets import QApplication, QMessageBox
app = QApplication([])
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: None)

import cfd3d_tab as c3
import layoutprobe
import cfd_tab
import physics_tab
import sim_outline
import sim_tab
import solid_tab
import thermal3d_tab as t3
import thermal_tab as tt


def host():
    h = sim_tab.SimHost.__new__(sim_tab.SimHost)
    h.doc = None
    h.m = sim_tab._HostModel()
    h._restoring = False
    h.status = lambda t: None
    h.sim = None
    h.sketch_list = lambda: []
    return h


def ok(c, msg):
    assert c, msg
    print("ok:", msg)


def settle():
    for _ in range(3):
        app.processEvents()


WINS = {"2D FEA": physics_tab.PhysicsTab(host()), "2D Thermal": tt.ThermalTab(host()), "2D CFD": cfd_tab.CFDTab(host()),
        "3D FEA": solid_tab.SolidWindow(threaded=False), "3D Thermal": t3.ThermalWindow(threaded=False), "3D Fluid": c3.FluidWindow(threaded=False)}
for name, w in WINS.items():
    w.resize(1300, 1000)
    w.show()
    settle()
    ol = w.outline
    mesh_key = next(k for k in ol.keys() if k.strip().lower() == "mesh")
    sec = ol.nodes[mesh_key]["section"]
    others = [k for k in ol.keys() if k != mesh_key]

    # advanced options off: the page starts at the top and is as tall as its content
    ol.select(mesh_key)
    settle()
    top = sec.mapTo(ol.holder, sec.rect().topLeft()).y()
    ok(top <= 12, f"{name}: the Mesh page starts at the top of the Details (y = {top})")
    ok(sec.height() <= sec.sizeHint().height() + 4, f"{name}: and takes only the height it needs ({sec.height()} of {sec.sizeHint().height()}, the Details are {ol.scroll.viewport().height()} high)")
    ok(sec.height() < ol.scroll.viewport().height() - 100, f"{name}: so there is empty space below it, not a page spread over the whole Details")
    ok(ol.ribbon.isVisible() and ol.ribbon.current() == mesh_key, f"{name}: the ribbon is over the page, with the Mesh step lit")

    # advanced options on: the page is longer, the column scrolls it (up and down only); the ribbon stays where it is
    w.cb_adv.setChecked(True)
    settle()
    ok(ol.ribbon.isVisible() and ol.scroll.horizontalScrollBar().maximum() == 0, f"{name}: ticking Advanced mesh options keeps the ribbon in view and needs no sideways scroll bar "
       f"(ribbon shown {ol.ribbon.isVisible()}, sideways {ol.scroll.horizontalScrollBar().maximum()} px; {layoutprobe.report(ol.holder, 200)})")
    ok(w.adv_box.isVisibleTo(w) and sec.mapTo(ol.holder, sec.rect().topLeft()).y() <= 12, f"{name}: the advanced options are shown, the page is still at the top")
    ol.scroll.verticalScrollBar().setValue(ol.scroll.verticalScrollBar().maximum())
    settle()
    ok(ol.scroll.verticalScrollBar().value() == ol.scroll.verticalScrollBar().maximum(), f"{name}: the page scrolls to its end")

    # another page: its own, from the top; back on the Mesh page the options are still ticked
    ol.select(others[0])
    settle()
    sec0 = ol.nodes[others[0]]["section"]
    ok(sec0.mapTo(ol.holder, sec0.rect().topLeft()).y() <= 12, f"{name}: another page ('{others[0]}') starts at the top")
    ol.select(mesh_key)
    settle()
    ok(w.cb_adv.isChecked() and w.adv_box.isVisibleTo(w), f"{name}: back on the Mesh page the options are still ticked and shown")
    w.cb_adv.setChecked(False)
    settle()
    ok(not w.adv_box.isVisibleTo(w), f"{name}: unticked: the advanced options are gone again")

    # every page starts at the top and is not stretched
    for k in ol.keys():
        ol.select(k)
        settle()
        s_ = ol.nodes[k]["section"]
        ok(s_.mapTo(ol.holder, s_.rect().topLeft()).y() <= 12 and s_.height() <= s_.sizeHint().height() + 40, f"{name}: the page '{k}' starts at the top ({s_.height()} high)")
    w.hide()

print("OK mesh page layout in all six windows")
