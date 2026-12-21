import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
R = "/home/claude/openpara"
sys.path[:0] = [R, "/tmp/wear_rec/icons", os.path.join(R, "dev_addons/workbench")]
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont
from PyQt6.QtCore import Qt, QRect
app = QApplication([])
import icon_kit, wb_kit, light2
wb_kit.ready()
KEY4 = (-0.25, -0.80, 0.55)
LW = 'stroke-width="0.8" stroke-linejoin="round" stroke-linecap="round"'


def thermometer(x=17.6, y=5.0, w=4.2, h=11.5, bulb_cx=19.7, bulb_cy=18.6, r=2.9):
    """the thermometer of the current icon, drawn flat with the same thin outline as the beam"""
    rect = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{w / 2}"/>'
    return (f'<rect class="p" style="stroke:none" x="{x}" y="{y}" width="{w}" height="{h}" rx="{w / 2}"/>'
            f'<rect class="l" {LW} x="{x}" y="{y}" width="{w}" height="{h}" rx="{w / 2}"/>'
            f'<circle class="a" style="stroke:none" cx="{bulb_cx}" cy="{bulb_cy}" r="{r}"/>'
            f'<circle class="l" {LW} cx="{bulb_cx}" cy="{bulb_cy}" r="{r}"/>'
            f'<path class="n" stroke-width="2" d="M{bulb_cx} {y + 3}v{bulb_cy - y - 3.5}"/>')


beam_small = light2.lit2(KEY4, fit=18.0, center=(9.2, 12.4))[0]
shapes = {"t_now": icon_kit._SHAPES["wb_thermal3d"], "t_p1": (beam_small + thermometer(), "ana")}
icon_kit.register({k: v for k, v in shapes.items() if k != "t_now"} | {})
# the current icon is already registered as wb_thermal3d
import acc4
acc4.sheet("/tmp/wear_rec/icons/b2_thermal3d.png", ["wb_thermal3d", "t_p1"], ["now: 3D Thermal (cube + thermometer)", "proposal: the I-beam + the same thermometer"], cw=330)
print("ok")
