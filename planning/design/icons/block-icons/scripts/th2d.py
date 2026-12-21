import sys, pickle, re
sys.path[:0] = ["/tmp/wear_rec/icons"]
import thermal3 as t3
from thermal3 import thermometer, icon_kit, QImage, QPainter, QColor, QFont, QPixmap, Qt, QRect
from realmesh import svg4, PUR
from s2d2 import px

res = pickle.load(open("/tmp/wear_rec/icons/realmesh_res.pkl", "rb"))
SEC = res[0][1]                       # the chosen 2D section (R1)
inner = re.search(r"<svg[^>]*>(.*)</svg>", SEC, re.S).group(1)
K = 0.60; RB = 3.1 * K; WSEC = 5.74
BOT = 20.93


def build(overlap, key):
    left = 12.0 - (WSEC + 2 * RB - overlap) / 2
    dx = (left + WSEC / 2) - 12.0
    cx = left + WSEC - overlap + RB
    top = BOT - 19.1 * K
    th, box = thermometer(cx, top, K)
    icon_kit.register({key: (th, "cut")})
    sec = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24"><g transform="translate({dx:.3f} 0)">{inner}</g></svg>'
    return sec


def comp(key, sec, size, ratio):
    a = px(sec, size, ratio)
    b = icon_kit.image(key, size, ratio)
    out = QImage(a); p = QPainter(out); p.drawImage(0, 0, b); p.end(); return out


if __name__ == "__main__":
    opts = [(1.5, "t2a", "overlap 1.5"), (2.5, "t2b", "overlap 2.5"), (3.5, "t2c", "overlap 3.5")]
    secs = {k: build(ov, k) for ov, k, _ in opts}
    cw = 300
    img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for i, (ov, k, t) in enumerate(opts):
        x = i * cw
        p.drawImage(x + 20, 10, comp(k, secs[k], 260, 1))
        p.drawImage(x + 90, 276, comp(k, secs[k], 24, 1)); p.drawImage(x + 130, 284, comp(k, secs[k], 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b5_thermal2d_a.png"); print("ok")
