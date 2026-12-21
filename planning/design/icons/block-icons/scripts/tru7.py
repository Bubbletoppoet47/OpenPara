import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from tru6 import *

def warren_sk(outline=0.35, tc=1.6, tw=1.15, lw=0.5, nodes=None, dashed=False, x0=3.0, x1=21.0, y0=5.0, y1=19.0, n=3, line_col=None, node_r=0.75):
    line_col = line_col or FEAT
    outer = Pg2([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    frm = frame(outer, tc)
    ci = outer.buffer(-tc / 2, join_style=2); xa, ya, xb, yb = ci.bounds
    xs = [xa + (xb - xa) * i / n for i in range(n + 1)]
    diag = [((xs[i], yb), (xs[i + 1], ya)) if i % 2 == 0 else ((xs[i], ya), (xs[i + 1], yb)) for i in range(n)]
    wb = [bar(a, b, tw).intersection(outer) for a, b in diag]
    s = hollow([frm] + wb, outline=outline)
    segs = [((xa, ya), (xb, ya)), ((xb, ya), (xb, yb)), ((xb, yb), (xa, yb)), ((xa, yb), (xa, ya))] + diag
    dash = ' stroke-dasharray="1.1 0.8"' if dashed else ""
    for a, b in segs:
        s += f'<path d="M{a[0]:.2f} {a[1]:.2f}L{b[0]:.2f} {b[1]:.2f}" fill="none" stroke="{line_col}" stroke-width="{lw}" stroke-linecap="round"{dash}/>'
    if nodes:
        pts = {(round(p[0], 2), round(p[1], 2)) for sg in segs for p in sg}
        for (x, y) in sorted(pts):
            if nodes == "solid": s += f'<circle cx="{x}" cy="{y}" r="{node_r}" fill="{line_col}" stroke="none"/>'
            else: s += f'<circle cx="{x}" cy="{y}" r="{node_r}" fill="#ffffff" stroke="{line_col}" stroke-width="0.4"/>'
    return svg(s)

OPT = [("1  thin outline, sketch lines", warren_sk(0.2, lw=0.5)),
       ("2  with sketch points", warren_sk(0.2, lw=0.5, nodes="solid", node_r=0.7)),
       ("3  open sketch points", warren_sk(0.2, tc=1.7, tw=1.2, lw=0.5, nodes="open", node_r=0.75)),
       ("4  dashed sketch lines", warren_sk(0.2, lw=0.5, dashed=True))]
if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    cols, cw, rh = 2, 330, 330
    img = QImage(cw * cols, rh * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10)); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for k, (t, s) in enumerate(OPT):
        x = (k % cols) * cw; y = (k // cols) * rh
        open(f"/tmp/wear_rec/icons/truss_sk_{k+1}.svg", "w").write(s)
        p.drawImage(x + 35, y + 5, px(s, 260, 1)); p.drawImage(x + 105, y + 270, px(s, 24, 1)); p.drawImage(x + 145, y + 278, px(s, 16, 1))
        p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 300, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
    p.end(); img.save("/tmp/wear_rec/icons/b18_truss_k.png"); print("ok")
