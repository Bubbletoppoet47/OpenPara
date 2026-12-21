import sys, json
sys.path[:0] = ["/tmp/wear_rec/icons"]
from b1d4 import memt, node, icon_kit, QImage, QPainter, QColor, QFont, QRect, Qt
XL, XR, YT, YB, R = 9.2, 14.8, 2.6, 21.4, 1.0
XM = 12
d = f"M{XL} {YT}H{XR}M{XL} {YB}H{XR}M{XM} {YT}V{YB}"
svg = memt(d, 2.2, 1.2) + "".join(node(x, y, R) for x, y in ((XL, YT), (XR, YT), (XL, YB), (XR, YB)))
icon_kit.register({"d6": (svg, "ana")})
open("final_07_beam_1d.svgfrag", "w").write(svg)
json.dump({"key": "tab_beam / 1D Beam/Truss", "status": "chosen 2026-12-20 22:20, not applied",
           "decision": "I-beam from 1D elements: top flange, bottom flange and web as bars (outer line 2.2, fill line 1.2, hue ana); nodes only at the 4 flange ends (r 1.0); section proportions of the 2D icon (flange width 5.6, height 18.8)",
           "svg_fragment": "final_07_beam_1d.svgfrag", "params": {"xl": XL, "xr": XR, "yt": YT, "yb": YB, "r": R}}, open("final_07_beam_1d.json", "w"), indent=1)
img = QImage(520, 340, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
p.drawPixmap(10, 5, 300, 300, icon_kit.pixmap("d6", 300, 2))
x = 340
for sz in (96, 64, 40, 24, 16):
    p.drawPixmap(x if sz > 40 else x, 10, sz, sz, icon_kit.pixmap("d6", sz, 2)) if False else None
y = 10
for sz in (96, 64, 40, 24, 16):
    p.drawPixmap(360, y, sz, sz, icon_kit.pixmap("d6", sz, 2)); y += sz + 8
p.setPen(QColor("#10204d")); p.drawText(QRect(0, 312, 520, 24), Qt.AlignmentFlag.AlignHCenter, "1D Beam/Truss: I-beam from 1D elements, nodes at the four ends")
p.end(); img.save("/tmp/wear_rec/icons/b7_beam1d_f.png"); print("ok")
