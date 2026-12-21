import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from realmesh import *
V = [("R1  even, size 1.2", (1.2, 1.2), 4.0), ("R2  finer at the junctions 0.7 to 1.5", (0.7, 1.5), 4.5), ("R3  finer at the junctions 0.6 to 1.1", (0.6, 1.1), 4.0)]
res = []
for t, (hmn, hmx), R in V:
    best = None
    for seed in range(1, 9):
        d, q = make(hmn, hmx, R=R, seed=seed)
        score = q["min_angle"]
        if best is None or score > best[0]: best = (score, seed, d, q)
    print(t, "seed", best[1], best[3])
    res.append((t, svg4(PUR, best[2]), best[1]))
cw = 230
img = QImage(cw * 3, 560, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, (t, s, sd) in enumerate(res):
    x = i * cw
    big = px(s, 520, 1).copy(160, 0, 200, 520)
    p.drawImage(x + 15, 0, big)
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 524, cw, 34), Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, t)
p.end(); img.save("/tmp/wear_rec/icons/b4_static2d_check.png"); print("ok")
import pickle; pickle.dump(res, open("/tmp/wear_rec/icons/realmesh_res.pkl", "wb"))
