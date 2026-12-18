"""The ribbon of the Mesh FEA tab: every step, Mesh included, has a picture (the Mesh step had none: it showed its name alone between steps with pictures)."""
import os, sys, tempfile
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp()
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import faulthandler; faulthandler.dump_traceback_later(120, exit=True)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "shared"), os.path.join(HERE, "dev_addons", "fea3d"), os.path.join(HERE, "dev_addons", "mesh"), os.path.join(HERE, "tests_support")]
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import vx_icons, ui_kit, icon_kit

n_ok = 0


def ok(c, msg=""):
    global n_ok
    assert c, msg
    n_ok += 1


ic = vx_icons.icon("Mesh")
ok(ic is not None and not ic.isNull(), "vx_icons.icon('Mesh') draws a picture")
ok(not vx_icons.icon("mesh").pixmap(36, 36).isNull(), "the picture has pixels")
ok(all(vx_icons.icon(k) is not None for k in ("geometry", "voxels", "material", "supports and loads", "solve", "results", "verification")), "the Voxel FEA steps keep theirs")
import meshtab
tab = meshtab.MeshFEATab()
app.processEvents()
rib = tab.ribbon
ok("mesh" in rib.keys(), f"the Mesh step is on the ribbon ({rib.keys()})")
for k in rib.keys():
    ok(not rib.button(k).icon().isNull(), f"step '{k}' has a picture")
print("OK", n_ok, "checks")
