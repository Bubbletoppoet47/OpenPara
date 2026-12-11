"""Left-drag must never move the view (only the middle button does), also after clicks and double-clicks.

Before the fix pyvista's double-click handler put its own orbiting interactor style back (it did not know NavHook had replaced it), so after two quick left clicks a left
drag orbited the camera as well as the middle drag.  Tested in the Part window and in the Assembly window."""
import faulthandler; faulthandler.dump_traceback_later(200, exit=True)
import os, shutil, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
_ud = tempfile.mkdtemp(prefix="opara_ud_"); os.environ["OPARA_USER_DIR"] = _ud
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "shared")]
import numpy as np
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication
from vtkmodules.vtkInteractionStyle import vtkInteractorStyleUser
app = QApplication([])
import gpd_app, pm_app

L, M = Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton
checks = 0


def check(cond, what):
    global checks
    checks += 1
    if not cond:
        print("FAIL:", what); sys.exit(1)


def send(widget, typ, x, y, btn, btns):
    ev = QMouseEvent(typ, QPointF(x, y), QPointF(widget.mapToGlobal(QPointF(x, y).toPoint())), btn, btns, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, ev); app.processEvents()


def drag(pl, btn, x0, y0, x1, y1, steps=8):
    send(pl, QEvent.Type.MouseButtonPress, x0, y0, btn, btn)
    for i in range(1, steps + 1):
        send(pl, QEvent.Type.MouseMove, x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps, Qt.MouseButton.NoButton, btn)
    send(pl, QEvent.Type.MouseButtonRelease, x1, y1, btn, Qt.MouseButton.NoButton)


def click(pl, x, y, double=False):
    send(pl, QEvent.Type.MouseButtonPress, x, y, L, L); send(pl, QEvent.Type.MouseButtonRelease, x, y, L, Qt.MouseButton.NoButton)
    if double:
        send(pl, QEvent.Type.MouseButtonDblClick, x, y, L, L); send(pl, QEvent.Type.MouseButtonRelease, x, y, L, Qt.MouseButton.NoButton)


def cam(pl):
    c = pl.camera
    return np.round(np.array(c.GetPosition() + c.GetFocalPoint()), 4)


def style(pl):
    return type(pl.iren.interactor.GetInteractorStyle()).__name__


def run(name, pl):
    check(isinstance(pl.iren.interactor.GetInteractorStyle(), vtkInteractorStyleUser), f"{name}: the empty style is not there at the start ({style(pl)})")
    check(isinstance(pl.iren.style, vtkInteractorStyleUser), f"{name}: pyvista does not know the empty style ({type(pl.iren.style).__name__})")
    steps = (("a plain left drag", lambda: drag(pl, L, 40, 40, 160, 100)),
             ("one click then a left drag", lambda: (click(pl, 40, 40), drag(pl, L, 40, 40, 160, 100))),
             ("two quick clicks then a left drag", lambda: (click(pl, 40, 40), click(pl, 40, 40), drag(pl, L, 40, 40, 160, 100))),
             ("a double click then a left drag", lambda: (click(pl, 40, 40, double=True), drag(pl, L, 40, 40, 160, 100))),
             ("clicks at three places then a left drag", lambda: (click(pl, 40, 40), click(pl, 41, 41), click(pl, 42, 40), drag(pl, L, 60, 60, 180, 120))))
    for label, act in steps:
        c0 = cam(pl); act(); c1 = cam(pl)
        check(style(pl) == "vtkInteractorStyleUser", f"{name}: after {label} the style is {style(pl)}")
        check(not (c0 != c1).any(), f"{name}: after {label} the left drag moved the camera")
        check(isinstance(pl.iren.style, vtkInteractorStyleUser), f"{name}: after {label} pyvista has a different style: {type(pl.iren.style).__name__}")
    c0 = cam(pl); drag(pl, M, 40, 40, 160, 100); c1 = cam(pl)
    check((c0 != c1).any(), f"{name}: the middle drag no longer moves the camera")
    print(f"  {name}: left drag stays still, middle drag moves")


w = pm_app.MainWindow(); w.resize(1100, 760); w.show()
for _ in range(5): app.processEvents()
run("part window", w.plotter)
w.close()

sh = gpd_app.AppShell([]); a = sh.new_assembly(); sh.resize(1300, 820); sh.show()
for _ in range(5): app.processEvents()
run("assembly window", a.plotter)
sh.close()

shutil.rmtree(_ud, ignore_errors=True)
print(f"OK left drag never moves the view ({checks} checks)")
os._exit(0)
