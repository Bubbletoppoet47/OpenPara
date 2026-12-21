import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
import part2 as pt
from part2 import face, B_TOP, B_SIDE, B_FRONT, LW, icon_kit, QImage, QPainter, QColor, QFont, QRect, Qt


def cube_at(cx, cy, t, cls):
    """one shaded cube whose three-face meeting point is (cx, cy); cls 'b' grey or 'a' accent"""
    P = lambda dx, dy: (cx + dx * t, cy + dy * t)
    T, RT, C, LT, LB, RB, B = P(0, -9), P(8, -4.5), P(0, 0), P(-8, -4.5), P(-8, 4.5), P(8, 4.5), P(0, 9)
    d = lambda *pts: "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "z"
    top, left, right = d(T, RT, C, LT), d(LT, C, B, LB), d(C, RT, RB, B)
    hexd, inner = d(T, RT, RB, B, LB, LT), f"M{LT[0]:.2f} {LT[1]:.2f}L{C[0]:.2f} {C[1]:.2f}L{RT[0]:.2f} {RT[1]:.2f}M{C[0]:.2f} {C[1]:.2f}L{B[0]:.2f} {B[1]:.2f}"
    topf = face("p", top, B_TOP, B_TOP) if cls == "b" else face("a", top, B_TOP)
    return (topf + face(cls, left, B_FRONT) + face(cls, right, B_SIDE) +
            f'<path class="l" {LW} fill="none" d="{inner}"/><path class="l" {LW} fill="none" d="{hexd}"/>')


def scene(cubes, t, cx0, cy0):
    """cubes: (i, j, k, cls) on the iso grid; +u (8t,4.5t), +v (8t,-4.5t), +z (0,-9t); drawn back to front"""
    out = ""
    for i, j, k, cls in sorted(cubes, key=lambda c: (c[2], c[0], -c[1])):
        out += cube_at(cx0 + (c_ := (i + j)) * 8 * t, cy0 + (i - j) * 4.5 * t - k * 9 * t, t, cls)
    return out


def centred(cubes, t):
    # find the bounding box of the drawing by placing at (0,0), then centre it in the 24 box
    xs, ys = [], []
    for i, j, k, _ in cubes:
        cx, cy = (i + j) * 8 * t, (i - j) * 4.5 * t - k * 9 * t
        xs += [cx - 8 * t, cx + 8 * t]; ys += [cy - 9 * t, cy + 9 * t]
    return 12 - (min(xs) + max(xs)) / 2, 12 - (min(ys) + max(ys)) / 2


OPT = {}
A = [(0, 0, 0, "b"), (0, 1, 0, "a")]
B = [(0, 0, 0, "b"), (1, 0, 0, "b"), (0, 0, 1, "a")]
C = [(0, 0, 0, "b"), (0, 0, 1.45, "a")]
for key, cubes, t in (("A  two parts side by side", A, 0.74), ("B  three parts, one on top", B, 0.62), ("C  exploded: one part lifted", C, 0.66)):
    ox, oy = centred(cubes, t)
    OPT[key] = scene(cubes, t, ox, oy)
icon_kit.register({"as" + k[0]: (v, "asm") for k, v in OPT.items()})
cw = 300
img = QImage(cw * 3, 330, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
for i, t in enumerate(OPT):
    key = "as" + t[0]; x = i * cw
    p.drawPixmap(x + 20, 10, 260, 260, icon_kit.pixmap(key, 260, 2))
    p.drawPixmap(x + 90, 276, 24, 24, icon_kit.pixmap(key, 24, 2)); p.drawPixmap(x + 130, 284, 16, 16, icon_kit.pixmap(key, 16, 2))
    p.setPen(QColor("#10204d")); p.drawText(QRect(x, 302, cw, 24), Qt.AlignmentFlag.AlignHCenter, t)
p.end(); img.save("/tmp/wear_rec/icons/b10_assembly_a.png"); print("ok")
