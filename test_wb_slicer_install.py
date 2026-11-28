"""The Slicer block when the engine is not there, and installing the engine from a file (the reason a Windows copy could not use the Slicer: SLC-4/SLC-5).

What it checks, without the compiled engine (fake engine files, so it runs on every computer): a file that is not the engine is refused in words and changes nothing; the zip that
GitHub gives for the workflow's artifact (it holds the wheel) and the wheel itself both install; a wheel for another Python or another system is refused with both named; a new install
replaces the old one; in the real program window opening the Slicer block with no engine says why in the status line and opens the box that offers the file, the toolbox shows the block
greyed with the reason, and choosing a file in that box installs it and refreshes the toolbox.   python test_wb_slicer_install.py"""
import atexit
import faulthandler
faulthandler.dump_traceback_later(60, exit=True)
import os
import shutil
import sys
import sysconfig
import tempfile
import zipfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
for k in ("ORCA_CORE_BUILD_DIR", "ORCA_CORE_RESOURCES", "ORCA_CORE_PROFILES", "OPARA_ORCA_CORE_PYTHON"):
    os.environ.pop(k, None)
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "truss", "annotator", "annotator_gimble", "trainer", "simulation", "parametric", "render", "motor"]}')
os.environ["OPARA_NO_UPDATE"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
DEV = tempfile.mkdtemp(prefix="opara_dev_")
shutil.copytree(os.path.join(HERE, "dev_addons", "workbench"), os.path.join(DEV, "workbench"), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "dev_addons", "workbench"))
T = tempfile.mkdtemp(prefix="opara_wbi_")
atexit.register(shutil.rmtree, UD, True)
atexit.register(shutil.rmtree, DEV, True)
atexit.register(shutil.rmtree, T, True)

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
import addons
import ext
addons.startup()
addons.register_extensions(ext)

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


import gpd_app
import wb_nodes
import wb_project as wp
import wb_slicer as ws

PLAT = sysconfig.get_platform().replace("-", "_").replace(".", "_")
PYTAG = "cp%d%d" % sys.version_info[:2]
EXT = ".pyd" if os.name == "nt" else ".so"


def make_wheel(folder, name=None, compiled=True, profiles=True, inside=False, marker="one"):
    """A wheel-shaped zip with a fake engine in it (the module is not loaded by the install: only its files are looked at), or the artifact zip that holds one."""
    name = name or f"orca_core-0.0.1-{PYTAG}-{PYTAG}-{PLAT}.whl"
    path = os.path.join(folder, name)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("orca_core/__init__.py", f"__version__ = '0.0.1'\nMARK = '{marker}'\n")
        if compiled:
            z.writestr(f"orca_core/_orca_core.{PYTAG}-x{EXT}", b"not really a module")
        if profiles:
            z.writestr("orca_core/resources/profiles.zip", b"PK")
        z.writestr("orca_core-0.0.1.dist-info/METADATA", "Name: orca_core\n")
    if not inside:
        return path
    outer = os.path.join(folder, "orca_core-windows.zip")
    with zipfile.ZipFile(outer, "w") as z:
        z.write(path, name)
    return outer


def refused(path, home, words):
    before = sorted(os.listdir(home)) if os.path.isdir(home) else None
    try:
        ws.install_engine_file(path, home=home)
    except ws.SlicerError as ex:
        good = all(w in str(ex) for w in words)
        same = (sorted(os.listdir(home)) if os.path.isdir(home) else None) == before
        return good and same, str(ex)
    return False, "it was accepted"


# ------------------------------------------------------------------------------------------------------------------------------------ the install, without a window
H = os.path.join(T, "home")
bad = os.path.join(T, "notes.txt")
open(bad, "w").write("not an engine")
good, msg = refused(bad, H, ("not a zip",))
ok(good, f"a text file is refused in words and nothing is made: {msg}")
good, msg = refused(os.path.join(T, "nothing.whl"), H, ("no file",))
ok(good, f"a file that is not there is refused: {msg}")
empty = os.path.join(T, "empty.zip")
with zipfile.ZipFile(empty, "w") as z:
    z.writestr("readme.txt", "hello")
good, msg = refused(empty, H, ("does not hold the slicing engine",))
ok(good, f"a zip with no engine in it is refused: {msg}")
good, msg = refused(make_wheel(T, name="orca_core-0.0.1-py3-none-any.whl", compiled=False), H, ("compiled slicing engine",))
ok(good, f"a wheel without the compiled module is refused: {msg}")
other = f"cp{sys.version_info[0]}{sys.version_info[1] + 1}"
good, msg = refused(make_wheel(T, name=f"orca_core-0.0.1-{other}-{other}-{PLAT}.whl"), H, (f"Python {sys.version_info[0]}.{sys.version_info[1] + 1}", f"Python {sys.version_info[0]}.{sys.version_info[1]}"))
ok(good, f"an engine built for another Python names both versions: {msg}")
os.remove(os.path.join(T, f"orca_core-0.0.1-{other}-{other}-{PLAT}.whl"))
good, msg = refused(make_wheel(T, name=f"orca_core-0.0.1-{PYTAG}-{PYTAG}-plan9_mips.whl"), H, ("plan9_mips", PLAT))
ok(good, f"an engine built for another system names both: {msg}")
os.remove(os.path.join(T, f"orca_core-0.0.1-{PYTAG}-{PYTAG}-plan9_mips.whl"))

import importlib
for n in [k for k in sys.modules if k == "orca_core" or k.startswith("orca_core.")]:
    sys.modules.pop(n, None)
w1 = make_wheel(os.path.join(T), marker="one")
try:
    ws.install_engine_file(w1, home=H)
    ok(False, "the fake engine was accepted but cannot be loaded")
except ws.SlicerError as ex:
    ok("cannot be loaded" in str(ex) and os.path.isfile(os.path.join(H, "orca_core", "__init__.py")),
       f"the files are installed, and an engine that cannot be loaded is said so in words: {str(ex)[:90]}")
ok(os.path.isfile(os.path.join(H, "orca_core", "resources", "profiles.zip")), "the profile bundle came with it")
ok(not os.path.exists(H + ".new"), "no half-made folder is left")
os.remove(w1)

# the artifact zip (the wheel inside a zip) and a second install over the first
shutil.rmtree(H)
art = make_wheel(T, marker="two", inside=True)
try:
    ws.install_engine_file(art, home=H)
except ws.SlicerError:
    pass
ok(open(os.path.join(H, "orca_core", "__init__.py")).read().find("'two'") > 0, "the zip that GitHub gives for the artifact installs (the wheel is found inside it)")
art2 = make_wheel(os.path.join(T), marker="three", inside=True)
try:
    ws.install_engine_file(art2, home=H)
except ws.SlicerError:
    pass
ok("'three'" in open(os.path.join(H, "orca_core", "__init__.py")).read() and "'two'" not in open(os.path.join(H, "orca_core", "__init__.py")).read(), "a second install replaces the first")
ok(ws._engine_paths.__code__ is not None and ws.engine_home().startswith(UD), "the engine's home is in the user folder, where an add-on update does not reach")

# ------------------------------------------------------------------------------------------------------------------------------------ the window
for n in [k for k in sys.modules if k == "orca_core" or k.startswith("orca_core.")]:
    sys.modules.pop(n, None)
app = QApplication([])
shell = gpd_app.AppShell()
shell.show()
for fn in ext.hooks("shell.start"):
    fn(shell)
W = shell.tabs.widget(0)
ws.engine = lambda: (None, ws.NOT_INSTALLED)                                  # a copy with no engine, whatever this computer has
ws.engine_package = lambda: (None, ws.NOT_INSTALLED)
W.toolbox.fill()
item = W.toolbox.item_of("slicer")
ok(item is not None and "not installed" in item.toolTip(0), "the toolbox lists the Slicer, greyed, and its tip says why")
n = W.add_block("slicer", 100, 100, title="Print")
ok(n is not None, "a Slicer block can be added without the engine (it is saved and can wait)")
W.open_cell(n.id, "setup")
ok("not installed" in W.line.text(), f"opening it says in the status line what is missing: {W.line.text()[:80]}")
box = getattr(W, "_slicer_engine_box", None)
ok(box is not None and box.isVisible(), "and the box that offers the engine file is open")
txt = (box.text() + box.informativeText()) if box is not None else ""
ok(ws.engine_home() in txt and "orca_core-windows" in txt and "Actions" in txt, "the box says where the file comes from and where it is installed")
labels = [b.text() for b in box.buttons()] if box is not None else []
ok(any("Choose the engine file" in t for t in labels), f"it has the button to choose the file: {labels}")

# choosing a file in the box installs it and the toolbox is made again
ws.engine_home = lambda: os.path.join(T, "home2")
real_install = ws.install_engine_file
asked = []
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (asked.append(a) or (art2, "")))
fills = []
fill0 = W.toolbox.fill
W.toolbox.fill = lambda: (fills.append(1), fill0())[1]
choose = [b for b in box.buttons() if "Choose" in b.text()][0]
ws.install_engine_file = lambda p: real_install(p, home=ws.engine_home())      # the engine really installs; the fake one cannot be loaded, which is said
warned = []
QMessageBox.warning = staticmethod(lambda *a, **k: warned.append(a[2] if len(a) > 2 else ""))
choose.click()
app.processEvents()
ok(asked and os.path.isfile(os.path.join(T, "home2", "orca_core", "__init__.py")), "the button opens the file chooser and the chosen file is installed")
ok(warned and "cannot be loaded" in warned[0], f"a file that installs but cannot load is said so in a message, not silently: {warned[:1]}")

ok(wp.spec_of("slicer") is not None and wb_nodes.adapter_for("slicer") is not None, "the kind and its adapter are still registered")

print("FAILED: " + ", ".join(FAILS) if FAILS else "Slicer engine install: all passed")
sys.exit(1 if FAILS else 0)
