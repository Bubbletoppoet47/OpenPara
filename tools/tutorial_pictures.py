"""tutorial_pictures.py - takes the pictures of the lesson "The Workbench" from the program itself (offscreen, no 3D view needed) and saves them in
addons_src/tutorial/lessons/img/.  Run from the repository root:   python tools/tutorial_pictures.py

The marks on a picture are NOT drawn here: they are data in the lesson file (lessons/workbench.json), drawn when the step is shown.  A picture that changes with the program
(the Toolbox, a block, the ribbon) is taken again by running this script, and the marks are moved in the lesson file if the thing they point at moved: this script prints
the size of each picture it saves and the state of the cells the marks name, and test_tutorial.py checks that every mark lies inside its picture."""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "addons_src", "tutorial", "lessons", "img")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
os.environ["OPARA_NO_UPDATE"] = "1"
open(os.path.join(UD, "addons.json"), "w").write('{"removed": ["partgen", "annotator", "annotator_gimble", "trainer", "render", "motor"]}')
DEV = tempfile.mkdtemp(prefix="opara_dev_")
for a in sorted(os.listdir(os.path.join(ROOT, "dev_addons"))):              # every experimental add-on, as the Playground in Full dev mode has them: the Toolbox is as a user sees it
    src = os.path.join(ROOT, "dev_addons", a)
    if os.path.isdir(src):
        shutil.copytree(src, os.path.join(DEV, a), ignore=shutil.ignore_patterns("__pycache__"))
os.environ["OPARA_DEV_ADDONS"] = DEV
sys.path.insert(0, ROOT)


def box_json(rect, depth):
    """A real part: a rectangle sketch extruded (the same way the program's tests make one)."""
    import json
    import pm_model as pm
    import sk_tools as sk
    d = pm.Document()
    d.params = {"H": str(depth)}
    sketch = d.add(pm.new_feature("sketch", plane={"base": "Top"}))
    d.rebuild()
    m = d.models[sketch["id"]]
    sk.add_rect_corner(m, rect[0], rect[1])
    sk.solve_model(m)
    d.store_sketch(sketch["id"])
    d.add(pm.new_feature("extrude", sketch=sketch["id"], depth="H"))
    d.rebuild()
    return json.loads(d.to_json())


def main(keep=False):
    from PyQt6.QtWidgets import QApplication
    import addons
    import ext
    addons.startup()
    addons.register_extensions(ext)
    import gpd_app
    app = QApplication([])
    shell = gpd_app.AppShell()
    shell.resize(1280, 800)
    shell.show()
    for fn in ext.hooks("shell.start"):
        fn(shell)
    W = shell.tabs.widget(0)
    os.makedirs(OUT, exist_ok=True)

    def settle():
        W.say("")
        app.processEvents()
        app.processEvents()

    def save(name, box=None):
        pm = shell.grab()
        if box:
            pm = pm.copy(*box)
        pm.save(os.path.join(OUT, name))
        print("saved", name, pm.width(), "x", pm.height())

    # 1. an empty schematic: the Toolbox as it is (groups Analysis Systems and Geometry)
    settle()
    save("workbench_toolbox.png", (0, 88, 262, 312))
    # 2. a real part wired into an analysis: the part is up to date, the analysis geometry says refresh, the rest incomplete, the light amber
    a = W.add_block("part", 80, 90, title="Plate", data={"doc": box_json(((0, 0), (60, 40)), 10)})
    b = W.add_block("thermal3d", 380, 90, title="Plate heating")
    W.scene.make_link(a.id, "geometry", b.id, "geometry")
    settle()
    save("workbench_wired.png", (470, 320, 550, 225))
    print("cells:", {c: W.project.status(b.id, c) for c in ("geometry", "setup", "solution", "results")}, "part:", W.project.status(a.id, "geometry"), "light:", W.block_light()[0])      # the marks of workbench.json step 4 and the light of step 6 name these
    save("workbench_topbar.png", (250, 30, 520, 62))


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(UD, True)
        shutil.rmtree(DEV, True)
