"""The chosen Workbench block icons (ICN-3, icon_blocks.py, planning/design/icons/block-icons/): the kit draws an icon made of layers (a gradient, a second hue in one icon, a finished SVG), the 19
chosen drawings are the pictures of their kinds of block in the toolbox, the menus and the schematic, the tabs and trees keep their own drawings, the Chain Generator keeps its original, and a core
without the drawings keeps the old pictures.   python test_icon_blocks.py"""
import faulthandler
faulthandler.dump_traceback_later(200, exit=True)
import importlib.util
import os
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "dev_addons", "workbench"), os.path.join(HERE, "shared")]
from PyQt6.QtWidgets import QApplication

app = QApplication([])
import icon_blocks
import icon_kit
import icon_set
import wb_icons as ic
import wb_kit as kit
import wb_project as wp
import wb_tab as wt

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def rgb(img, x, y):
    c = img.pixelColor(x, y)
    return c.red(), c.green(), c.blue(), c.alpha()


def count(img, pred):
    return sum(1 for x in range(img.width()) for y in range(img.height()) if pred(*rgb(img, x, y)))


def raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


KINDS = icon_blocks.KINDS
# ------------------------------------------------------------------------------------------------------------------------ the data
ok(len(KINDS) == 19 and len(set(KINDS)) == 19 and "chain" not in KINDS, "19 chosen drawings: the Chain Generator keeps its original")
ok(set(icon_blocks.LAYERS) == {"wbk_" + k for k in KINDS}, "one icon of layers per kind, keyed wbk_<kind>")
ok(all(k in wp.KINDS for k in KINDS), "every one is a kind of block the Workbench has")
ok(all(a in ("frag", "svg") and isinstance(t, str) and len(t) > 100 for ls in icon_blocks.LAYERS.values() for a, t, _h in ls), "every layer is a drawing")
two_hue = {k for k, ls in icon_blocks.LAYERS.items() if len({h for a, _t, h in ls if a == "frag"}) >= 2}
ok(two_hue == {"wbk_thermal3d", "wbk_thermal", "wbk_coupled"} or two_hue == {"wbk_thermal3d", "wbk_coupled"}, f"the thermal blocks and the coupled block mix two hues in one icon ({sorted(two_hue)})")
# the file is what the generator writes from drawings/ (so a change of a drawing is regenerated, never edited by hand)
gen = os.path.join(HERE, "planning", "design", "icons", "block-icons", "build_icon_blocks.py")
if os.path.exists(gen):
    spec = importlib.util.spec_from_file_location("build_icon_blocks", gen)
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    same = all(icon_blocks.LAYERS["wbk_" + k] == [(a, open(os.path.join(b.D, fn), encoding="utf-8").read().strip(), h) for a, fn, h in ls] for k, ls in b.TABLE)
    ok(same and tuple(k for k, _ in b.TABLE) == KINDS, "icon_blocks.py is what build_icon_blocks.py writes from the saved drawings")
else:
    print("skip the generator check (no planning folder)")

# ------------------------------------------------------------------------------------------------------------------------ the kit
ok(kit.ready(), "the Workbench kit is ready with the layered icons")
ok(all(kit.KIND[k] == "wbk_" + k for k in KINDS) and kit.KIND["chain"] == "wb_chain", "the kinds point at them; the Chain Generator at its own")
ok(all(icon_kit.has(kit.KIND[k]) for k in KINDS) and "wbk_part" in icon_kit.keys(), "the kit has them and lists them")
ok(not any("~" in k for k in icon_kit.keys()), "the layers of an icon are not listed as icons of their own")
for k in KINDS:
    for size, ratio in ((16, 1), (18, 1), (24, 1), (48, 1), (18, 2), (24, 2)):
        im = icon_kit.image("wbk_" + k, size, ratio)
        W = size * ratio
        if im.width() != W or im.height() != W or count(im, lambda r, g, b, a: a > 0) < 0.04 * W * W:
            ok(False, f"{k} draws at {size} px x{ratio} ({im.width()} px, {count(im, lambda r, g, b, a: a > 0)} drawn)")
            break
else:
    ok(True, "every one draws at 16, 18, 24 and 48 px (and at twice the pixels) and fills at least 4% of its square")
imgs = {k: icon_kit.image("wbk_" + k, 48, 1) for k in KINDS}
ok(all(imgs[a] != imgs[b] for i, a in enumerate(KINDS) for b in KINDS[i + 1:]), "no two kinds have the same picture")
# colours: the purple beam, the red thermometer, the blue waves, the green sheet, the teal circuit, the teal block of the assembly
big = {k: icon_kit.image("wbk_" + k, 96, 1) for k in KINDS}
purple = lambda r, g, b, a: a > 200 and b > r + 25 and r > g + 25 and b > 120
red = lambda r, g, b, a: a > 200 and r > 150 and g < 120 and b < 120
blue = lambda r, g, b, a: a > 200 and b > 130 and r < 90 and b > g + 40
green = lambda r, g, b, a: a > 200 and g > r + 30 and g > b + 15
teal = lambda r, g, b, a: a > 200 and g > r + 60 and b > r + 60 and abs(g - b) < 40
ok(count(big["solid"], purple) > 400 and count(big["solid"], red) == 0, "3D Static Structural: a purple beam")
ok(count(big["thermal3d"], purple) > 300 and count(big["thermal3d"], red) > 80, "3D Thermal: a purple beam and a red thermometer (two hues in one icon)")
ok(count(big["thermal"], red) > 60 and count(big["fluid3d"], blue) > 150 and count(big["cfd"], blue) > 150, "2D Thermal has the red thermometer, both fluid icons the blue waves (a gradient)")
ok(count(big["coupled"], purple) > 200 and count(big["coupled"], red) > 40 and count(big["coupled"], blue) > 100, "Coupled Physics: the beam, the waves and the thermometer together")
ok(count(big["sheets"], green) > 600 and count(big["circuits"], teal) > 80 and count(big["assembly"], teal) > 300, "Sheets green, Circuits and the Assembly cube teal")
# the layer order: the thermometer is in front of the beam, the waves over the section
t3 = big["thermal3d"]
cx = [x for x in range(t3.width()) if any(red(*rgb(t3, x, y)) for y in range(t3.height()))]
ok(cx and count(t3, lambda r, g, b, a: a > 200) > 0.15 * 96 * 96, "the thermometer shows over the beam (it is drawn last)")

# ------------------------------------------------------------------------------------------------------------------------ the pictures of the program
g = icon_kit.pixmap("wbk_thermal3d", 24, 1, enabled=False).toImage()
sat = lambda r, gg, b, a: a > 0 and max(r, gg, b) - min(r, gg, b) > 24
ok(count(g, sat) == 0 and count(g, lambda r, gg, b, a: a > 0) > 100, "the switched-off picture is grey")
ok(icon_kit.qicon("wbk_part", 24) is not None and not icon_kit.qicon("wbk_part", 24).isNull(), "and a QIcon of it")
ok(icon_kit._SHAPES["tab_part"] == icon_set.PICKS["tab_part"] and icon_set.for_tab("part") is not None, "the tabs and trees keep their own Part drawing")
ok(kit.cell_key("part", "geometry") == "tab_part" and kit.cell_key("assembly", "geometry") == "assembly" and kit.cell_key("sheets", "document") == "wbk_sheets", "the Geometry cells keep theirs; the Sheets document cell has the chosen sheet")
for kind in KINDS:
    pm = ic.kind_icon(kind, 18).pixmap(18, 18).toImage()
    ref = icon_kit.pixmap(kit.KIND[kind], 18, 1).toImage()
    if pm != ref:
        ok(False, f"the picture of {kind} is the chosen drawing")
        break
else:
    ok(True, "kind_icon gives exactly the chosen drawing of each kind")
tab = wt.WorkbenchTab(None)
tab.resize(1200, 800)
tab.show()
app.processEvents()
tb = tab.toolbox
tb.fill()
seen = {}
for i in range(tb.topLevelItemCount()):
    gi = tb.topLevelItem(i)
    for j in range(gi.childCount()):
        it = gi.child(j)
        seen[it.data(0, 0x100)] = it.icon(0).pixmap(18, 18).toImage()
ok(all(seen[k] == icon_kit.pixmap(kit.KIND[k], 18, 1).toImage() for k in KINDS), "the toolbox shows the chosen drawing of each of the 19 kinds")
ok(seen["chain"] == icon_kit.pixmap("wb_chain", 18, 1).toImage(), "and the Chain Generator's own")
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage, QPainter

blank = QImage(40, 40, QImage.Format.Format_ARGB32)
blank.fill(0)
p = QPainter(blank)
ic.paint_kind(p, "thermal3d", QRectF(4, 4, 32, 32))
p.end()
ok(count(blank, red) > 10 and count(blank, purple) > 50, "a block of the schematic is drawn with it too")

# ------------------------------------------------------------------------------------------------------------------------ errors and an older core
ok(raises(lambda: icon_kit.register_layered({"wbk_part": [("frag", "<path class=\"b\" d=\"M1 1h2v2z\"/>", "feat")]})), "a layered key that holds another drawing is an error")
ok(not raises(lambda: icon_kit.register_layered({"wbk_part": icon_blocks.LAYERS["wbk_part"]})), "registering the same drawing again is fine")
ok(raises(lambda: icon_kit.register_layered({"wbk_zzz": []})) and raises(lambda: icon_kit.register_layered({"wbk_zzz": [("png", "x", None)]})), "no layers, or a layer that is not frag or svg, is an error")
ok(raises(lambda: icon_kit.register_layered({"tab_part": icon_blocks.LAYERS["wbk_part"]})), "a key of an ordinary drawing cannot become a layered one")
ok(raises(lambda: icon_kit.register({"wbk_part": ('<path class="b" d="M1 1h2v2z"/>', "feat")})), "nor the other way round")
# a core without icon_blocks (an older one): the kinds keep the old pictures
saved = sys.modules.get("icon_blocks")
sys.modules["icon_blocks"] = None
try:
    spec = importlib.util.spec_from_file_location("wb_kit_old_core", os.path.join(HERE, "dev_addons", "workbench", "wb_kit.py"))
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    ok(old.KIND["part"] == "tab_part" and old.KIND["thermal3d"] == "wb_thermal3d" and old.KIND["fluid3d"] == "wb_fluid3d", "with no icon_blocks the kinds keep the old pictures")
finally:
    sys.modules["icon_blocks"] = saved

print()
print("FAILURES:" if FAILS else "all passed", len(FAILS) if FAILS else "")
for f in FAILS:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if FAILS else 0)
