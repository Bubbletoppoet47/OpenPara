import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
import asm1
from asm1 import centred, B_TOP, B_SIDE, B_FRONT, LW, QImage, QPainter, QColor, QFont, QRect, Qt, icon_kit
from part2 import f_tone
from s2d2 import px

INK = icon_kit.LOOK["ink"]
TEAL, LIGHT, PALE, BODY = "#12b5b0", "#8fd3f4", "#f3fbff", icon_kit.LOOK["body"]


def tone(d, br, b0=0.5):
    kind, op = f_tone(br, b0)
    if op <= 0.004: return ""
    return f'<path d="{d}" fill="{"#ffffff" if kind == "p" else "#000000"}" fill-opacity="{op}" stroke="none"/>'


def cube_raw(cx, cy, t, base, top="white"):
    P = lambda dx, dy: (cx + dx * t, cy + dy * t)
    T, RT, C, LT, LB, RB, B = P(0, -9), P(8, -4.5), P(0, 0), P(-8, -4.5), P(-8, 4.5), P(8, 4.5), P(0, 9)
    d = lambda *pts: "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "z"
    topd, left, right = d(T, RT, C, LT), d(LT, C, B, LB), d(C, RT, RB, B)
    hexd = d(T, RT, RB, B, LB, LT)
    inner = f"M{LT[0]:.2f} {LT[1]:.2f}L{C[0]:.2f} {C[1]:.2f}L{RT[0]:.2f} {RT[1]:.2f}M{C[0]:.2f} {C[1]:.2f}L{B[0]:.2f} {B[1]:.2f}"
    s = ""
    if top == "white": s += f'<path d="{topd}" fill="#ffffff" stroke="none"/>'
    else: s += f'<path d="{topd}" fill="{base}" stroke="none"/>' + tone(topd, B_TOP)
    s += f'<path d="{left}" fill="{base}" stroke="none"/>' + tone(left, B_FRONT)
    s += f'<path d="{right}" fill="{base}" stroke="none"/>' + tone(right, B_SIDE)
    s += f'<path d="{inner}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round" stroke-linecap="round"/>'
    s += f'<path d="{hexd}" fill="none" stroke="{INK}" stroke-width="0.53" stroke-linejoin="round"/>'
    return s


def scene_raw(cubes, t, cols):
    ox, oy = centred([(i, j, k, c) for i, j, k, c in cubes], t)
    out = ""
    for i, j, k, c in sorted(cubes, key=lambda q: (q[2], q[0], -q[1])):
        base, top = cols[c]
        out += cube_raw(ox + (i + j) * 8 * t, oy + (i - j) * 4.5 * t - k * 9 * t, t, base, top)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">{out}</svg>'


LAYOUTS = [("A", [(0, 0, 0, "b"), (0, 1, 0, "a")], 0.74), ("B", [(0, 0, 0, "b"), (1, 0, 0, "b"), (0, 0, 1, "a")], 0.62), ("C", [(0, 0, 0, "b"), (0, 0, 1.45, "a")], 0.66)]
PAL = [("grey-blue parts + logo teal", {"b": (BODY, "white"), "a": (TEAL, "shade")}),
       ("light blue parts + logo teal", {"b": (LIGHT, "white"), "a": (TEAL, "shade")})]
if __name__ == "__main__":
    cw, ch = 270, 330
    img = QImage(cw * 3, ch * 2, QImage.Format.Format_ARGB32); img.fill(QColor("#f4f6fa"))
    p = QPainter(img); p.setFont(QFont("DejaVu Sans", 10))
    for r, (pt, cols) in enumerate(PAL):
        for c, (nm, cubes, t) in enumerate(LAYOUTS):
            s = scene_raw(cubes, t, cols)
            x, y = c * cw, r * ch
            p.drawImage(x + 15, y + 5, px(s, 240, 1))
            p.drawImage(x + 90, y + 255, px(s, 24, 1)); p.drawImage(x + 130, y + 263, px(s, 16, 1))
            p.setPen(QColor("#10204d")); p.drawText(QRect(x, y + 290, cw, 24), Qt.AlignmentFlag.AlignHCenter, "%s  %s" % (nm, pt))
    p.end(); img.save("/tmp/wear_rec/icons/b10_assembly_b.png"); print("ok")
