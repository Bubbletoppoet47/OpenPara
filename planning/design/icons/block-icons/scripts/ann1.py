import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons", "/home/claude/openpara", "/home/claude/openpara/dev_addons/workbench"]
from fen1 import *
import icon_kit, wb_kit
AI = icon_kit._tone("ai")["acc"]; print("ai", AI)
DARK = "#9aa6bb"     # BODY pulled toward ink, for objects inside the photo
def rr(x, y, w, h, r, fill, stroke=INK, sw=0.53, extra=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"{extra}/>'
def photo(x=2.5, y=4.0, w=19.0, h=16.0): return rr(x, y, w, h, 1.5, BODY)
def box(x0, y0, x1, y1, col=AI, sw=0.9, handles=True, hs=1.5):
    s = f'<rect x="{x0}" y="{y0}" width="{x1-x0}" height="{y1-y0}" fill="none" stroke="{col}" stroke-width="{sw}" stroke-linejoin="miter"/>'
    if handles:
        for (x, y) in [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]:
            s += f'<rect x="{x-hs/2}" y="{y-hs/2}" width="{hs}" height="{hs}" fill="#ffffff" stroke="{col}" stroke-width="0.5" stroke-linejoin="round"/>'
    return s
def tag(x, y, w=5.6, h=1.8, col=AI):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{col}" stroke="none"/><path d="M{x+0.8} {y+h/2}H{x+w-1.4}" stroke="#ffffff" stroke-width="0.6" stroke-linecap="round" fill="none"/>'

# A  an object in the photo with its box and a class tag
bottle = rr(9.4, 9.4, 5.2, 8.4, 1.3, DARK, sw=0.4) + rr(10.6, 7.6, 2.8, 2.3, 0.7, DARK, sw=0.4)
A_ = svg(photo() + bottle + box(7.9, 6.9, 16.1, 18.4) + tag(7.9, 5.0))
# B  a landscape photo with a box round the peak
land = ('<circle cx="17.6" cy="8.6" r="1.5" fill="#ffffff" stroke="none"/>'
        f'<path d="M3.3 19.2L9 10.4L13 16L16 12.6L20.7 19.2z" fill="{DARK}" stroke="{INK}" stroke-width="0.4" stroke-linejoin="round"/>')
B_ = svg(photo() + land + box(5.6, 8.9, 12.4, 19.0) + tag(5.6, 7.0, 5.0))
# C  two objects, two boxes
C_ = svg(photo() + rr(6.2, 9.0, 5.0, 7.0, 1.0, DARK, sw=0.4) + rr(13.0, 11.0, 5.0, 5.2, 1.0, DARK, sw=0.4)
         + box(4.9, 7.0, 12.6, 17.4) + box(11.8, 9.4, 19.4, 17.6, col="#d27aa9") + tag(4.9, 5.2, 4.6))
# D  a LiDAR distance picked to a boxed object
ruler = (f'<path d="M5 12H11" stroke="{INK}" stroke-width="0.6" stroke-linecap="round"/><path d="M5 10.6V13.4M11 10.6V13.4" stroke="{INK}" stroke-width="0.6" stroke-linecap="round"/>'
         '<path d="M6.2 12L7.4 11.2M6.2 12L7.4 12.8M9.8 12L8.6 11.2M9.8 12L8.6 12.8" stroke="#10204d" stroke-width="0.0" fill="none"/>')
D_ = svg(photo() + rr(12.6, 9.4, 5.0, 7.2, 1.0, DARK, sw=0.4) + box(11.5, 7.8, 18.7, 18.0) + ruler + f'<rect x="6.2" y="8.2" width="3.6" height="1.6" fill="{AI}"/>')
# E  a video frame (film sprockets) with a box
sp = "".join(rr(3.3, 5.3 + i * 3.6, 1.5, 2.0, 0.4, "#ffffff", sw=0.4) + rr(19.2, 5.3 + i * 3.6, 1.5, 2.0, 0.4, "#ffffff", sw=0.4) for i in range(4))
E_ = svg(photo() + sp  + rr(10.2, 9.0, 4.2, 7.0, 1.0, DARK, sw=0.4) + box(8.6, 7.2, 15.8, 17.6))
OPT = [("original", None), ("A  boxed object with a class tag", A_), ("B  landscape, box round the peak", B_), ("C  two objects, two boxes", C_), ("D  a LiDAR distance to a boxed object", D_), ("E  video frame with a box", E_)]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    wb_kit.ready()
    cols, cw, rh = 3, 330, 380
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t_, s) in enumerate(OPT):
        x = (k % cols) * cw; y = (k // cols) * rh
        if s is None:
            p.drawPixmap(x + 15, y + 5, 300, 300, icon_kit.pixmap("wb_annotator", 300, 1)); p.drawPixmap(x + 115, y + 315, 24, 24, icon_kit.pixmap("wb_annotator", 24, 1)); p.drawPixmap(x + 160, y + 323, 16, 16, icon_kit.pixmap("wb_annotator", 16, 1))
        else:
            open(f"/tmp/wear_rec/icons/annot_{k}.svg", "w").write(s)
            p.drawImage(x + 15, y + 5, px(s, 300, 1)); p.drawImage(x + 115, y + 315, px(s, 24, 1)); p.drawImage(x + 160, y + 323, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 350, cw, 24), Qt.AlignmentFlag.AlignHCenter, t_)
    p.end(); img.save("/tmp/wear_rec/icons/b21_annotator_b.png"); print("ok")
