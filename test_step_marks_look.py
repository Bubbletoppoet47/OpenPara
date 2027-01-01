"""The marks of a ribbon step (ui_kit.StepButton): done is a thin green line round the whole button, started and not finished (or carrying a warning) is a thin amber
one, red is only for a real error, and a step with nothing in it has no line at all. The lightning bolt ("the step can be done now") is still kept on the button but
is not drawn until ui_kit.SHOW_BOLT is switched on (then it is yellow)."""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import faulthandler; faulthandler.dump_traceback_later(120, exit=True)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QColor
app = QApplication([])
import ui_kit

n_ok = 0


def ok(c, msg=""):
    global n_ok
    assert c, msg
    n_ok += 1


def near(px, hexcol, tol=12):
    a, b = QColor(px), QColor(hexcol)
    return abs(a.red() - b.red()) <= tol and abs(a.green() - b.green()) <= tol and abs(a.blue() - b.blue()) <= tol


def edge_pixel(btn):
    """The colour of the button's left edge, half way down, and of the top right corner where the old badge was."""
    btn.resize(90, 74)
    btn.show()
    app.processEvents()
    img = btn.grab().toImage()
    return img.pixel(1, img.height() // 2), img.pixel(img.width() - 10, 9)


ok(ui_kit.SHOW_BOLT is False, "the bolt is held back")
ok(ui_kit.mark_colour("check") == ui_kit.GOOD and ui_kit.mark_colour("ask") == ui_kit.BAD, "green for done, red for a real error")
ok(ui_kit.mark_colour("warn") == ui_kit.AMBER and ui_kit.AMBER not in (ui_kit.GOOD, ui_kit.BAD, ui_kit.WARN), "amber for started and not finished, or a warning: not the red, not the held-back yellow")
ok(ui_kit.mark_colour("bolt") is None and ui_kit.mark_colour(None) is None and ui_kit.mark_colour("zzz") is None, "nothing drawn for the bolt or for no mark")

rib = ui_kit.StepRibbon()
for k in ("a", "b", "c", "d"):
    rib.add(k, k.upper())
rib.add("e", "E")
rib.set_mark("a", "check"); rib.set_mark("b", "ask"); rib.set_mark("c", "bolt"); rib.set_mark("e", "warn")
ok([rib.button(k).mark for k in "abcde"] == ["check", "ask", "bolt", None, "warn"], "the bolt stays on the button: the windows still work it out")

edge, corner = edge_pixel(rib.button("a"))
ok(near(edge, ui_kit.GOOD), f"a done step has a green line round it ({QColor(edge).name()})")
ok(not near(corner, ui_kit.GOOD), "and no tick badge in the top right corner")
edge, corner = edge_pixel(rib.button("b"))
ok(near(edge, ui_kit.BAD), f"a step that misses something has a red line round it ({QColor(edge).name()})")
ok(not near(corner, ui_kit.BAD), "and no question mark badge")
edge, corner = edge_pixel(rib.button("e"))
ok(near(edge, ui_kit.AMBER) and not near(edge, ui_kit.BAD), f"a step that is started and not finished has an amber line round it, not a red one ({QColor(edge).name()})")
ok(not near(corner, ui_kit.AMBER), "and no badge in the corner")
edge, corner = edge_pixel(rib.button("c"))
ok(not near(edge, ui_kit.GOOD) and not near(edge, ui_kit.BAD) and not near(edge, ui_kit.WARN) and not near(edge, ui_kit.AMBER), f"a bolt step draws nothing ({QColor(edge).name()})")
edge, corner = edge_pixel(rib.button("d"))
ok(not near(edge, ui_kit.GOOD) and not near(edge, ui_kit.BAD) and not near(edge, ui_kit.AMBER), "a step without a mark draws nothing: a step with nothing in it has no line, and is never red")

ui_kit.SHOW_BOLT = True                                   # the switch for later: the held-back mark comes back as a yellow line
ok(ui_kit.mark_colour("bolt") == ui_kit.WARN, "with the switch on the bolt is the yellow line")
rib.button("c").update()
edge, corner = edge_pixel(rib.button("c"))
ok(near(edge, ui_kit.WARN), f"drawn round the button ({QColor(edge).name()})")
ui_kit.SHOW_BOLT = False

rib.set_mark("a", None)
edge, _ = edge_pixel(rib.button("a"))
ok(not near(edge, ui_kit.GOOD), "taking the mark away takes the line away")
rib.set_mark("e", None)
edge, _ = edge_pixel(rib.button("e"))
ok(not near(edge, ui_kit.AMBER), "and the same for the amber line")

print("ALL OK", n_ok, "checks")
