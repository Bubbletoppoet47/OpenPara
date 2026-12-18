"""The remembered view choices (Show > Planes, Lock view, ...) of a run with OPARA_USER_DIR set stay in that folder.  Before, they were read from (and written to) the person's own
settings -- the registry on Windows -- so a test found the planes hidden and failed (test_ref_asm, test_planetag, test_nav_pivot on the machine of someone who had hidden
them), and a test that set Lock view changed the real program.   python test_settings_isolated.py"""
import faulthandler; faulthandler.dump_traceback_later(200, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_USER_DIR"] = UD; os.environ["OPARA_NO_UPDATE"] = "1"
if sys.platform != "win32":                                    # a person's own choice: planes hidden (the registry on Windows is not written to by a test)
    xdg = tempfile.mkdtemp(prefix="opara_xdg_"); os.environ["XDG_CONFIG_HOME"] = xdg
    os.makedirs(os.path.join(xdg, "GenParametricDesigner"))
    open(os.path.join(xdg, "GenParametricDesigner", "Modeller.conf"), "w").write("[General]\nasm_show_planes=0\nshow_planes=0\nlock_view=1\nfence_show_planes=0\nchain_show_planes=0\n")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import paths, pm_app, asm_refs, nav
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


native = lambda k: QSettings("GenParametricDesigner", "Modeller").value(k)
before = {k: native(k) for k in ("show_planes", "asm_show_planes", "lock_view", "show_edges")}
qs = paths.qsettings()
same = lambda p: os.path.normcase(os.path.normpath(os.path.realpath(p)))                  # (Qt gives the path with / and Windows may give the short form of a folder: compare them as paths)
ok(same(qs.fileName()).startswith(same(UD)), f"the choices are kept in the run's folder ({os.path.basename(qs.fileName())})")
w = pm_app.MainWindow()
ok(w.vis["planes"] is True and w.vis["edges"] is True, "a new Part window shows the planes and the edges: the person's own choices are not read")
ok(not w.nav.lock, "and does not have Lock view on")
class Win:
    def __getattr__(self, name):                                 # (what set_show asks of a window after saving: redraw)
        return lambda *a, **k: None
a = Win(); asm_refs.init_vis(a)
ok(a.vis["planes"] is True, "a new Assembly window shows the planes")
w.nav.set_lock(True); asm_refs.set_show(a, "planes", False)
qs.sync()
ok(w.nav.lock and paths.qsettings().value("lock_view") == "1" and paths.qsettings().value("asm_show_planes") == "0", "Lock view and the hidden planes are kept, in the run's own file")
after = {k: native(k) for k in before}
ok(after == before, f"the person's own settings are untouched ({before} then {after})")
ok(os.path.exists(qs.fileName()), "the file is there")
print("\n" + ("FAILED: " + "; ".join(FAILS) if FAILS else "PASS")); sys.stdout.flush(); os._exit(1 if FAILS else 0)
