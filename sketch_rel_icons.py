"""
sketch_rel_icons.py - the icons of the Add Relation / Dimension panel of a sketch: one drawing per relation type and per dimension type, in the program's icon
look (icon_kit.py).  Keys are sr_<type>  (sr_horizontal ... sr_pierce, sr_dim_h ... sr_dim_ang).  The core registers them (icon_kit._ensure), so the panel
has its icons whichever add-ons are loaded.

    icon(type) -> QIcon          pixmap(type, size) -> QPixmap          NAMES  the types that have a drawing
Dimension drawings are worked out from points (arrowheads and extension lines follow the direction of the dimension), so every one is drawn the same way.
"""
import math

import icon_kit


def _f(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _arrow(tip, toward, size=3.4, half=2.2):
    """An open arrowhead at `tip` whose two barbs go back toward `toward` (a direction): 'Mx yLx yMx yLx y'."""
    n = math.hypot(*toward)
    ux, uy = toward[0] / n, toward[1] / n
    bx, by = tip[0] + size * ux, tip[1] + size * uy
    px, py = -uy, ux
    return (f"M{_f(tip[0])} {_f(tip[1])}L{_f(bx + half * px)} {_f(by + half * py)}"
            f"M{_f(tip[0])} {_f(tip[1])}L{_f(bx - half * px)} {_f(by - half * py)}")


def _line(a, b):
    return f"M{_f(a[0])} {_f(a[1])}L{_f(b[0])} {_f(b[1])}"


def _dim_between(p1, p2, off, dots=True):
    """Two points, the dimension line drawn `off` away from them (to the left of p1 -> p2 when off > 0): extension lines, arrows, the two points."""
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    n = math.hypot(dx, dy)
    ux, uy = dx / n, dy / n
    nx, ny = uy, -ux                                           # to the left of the direction of travel (y runs down)
    q1 = (p1[0] + off * nx, p1[1] + off * ny)
    q2 = (p2[0] + off * nx, p2[1] + off * ny)
    s = ('<path class="l" stroke-width="1.4" d="' + _line(p1, q1) + _line(p2, q2) + '"/>'
         '<path class="n" stroke-width="1.8" d="' + _line(q1, q2) + _arrow(q1, (ux, uy)) + _arrow(q2, (-ux, -uy)) + '"/>')
    if dots:
        s += f'<circle class="d" cx="{_f(p1[0])}" cy="{_f(p1[1])}" r="1.9"/><circle class="d" cx="{_f(p2[0])}" cy="{_f(p2[1])}" r="1.9"/>'
    return s


def _angle():
    c = (3.0, 20.0)
    R = 11.0
    a = math.radians(45)
    e = (c[0] + R * math.cos(a), c[1] - R * math.sin(a))
    s = ('<path class="l" stroke-width="2" d="M3 20h19M3 20L19 4"/>'
         f'<path class="n" stroke-width="1.8" d="M{_f(c[0] + R)} {_f(c[1])}A{_f(R)} {_f(R)} 0 0 0 {_f(e[0])} {_f(e[1])}'
         + _arrow((c[0] + R, c[1]), (0, -1)) + _arrow(e, (math.sin(a), math.cos(a))) + '"/>')
    return s


def _round_dim(diameter):
    if diameter:
        c, R, k = (12.0, 12.0), 8.5, math.sqrt(0.5)
        a, b = (c[0] - R * k, c[1] + R * k), (c[0] + R * k, c[1] - R * k)
        return ('<circle class="p" cx="12" cy="12" r="8.5"/>'
                '<path class="n" stroke-width="1.8" d="' + _line(a, b) + _arrow(a, (k, -k)) + _arrow(b, (-k, k)) + '"/>')
    c, R, k = (10.5, 13.5), 8.0, math.sqrt(0.5)
    tip = (c[0] + R * k, c[1] - R * k)
    return ('<circle class="p" cx="10.5" cy="13.5" r="8"/><circle class="d" cx="10.5" cy="13.5" r="1.6"/>'
            '<path class="n" stroke-width="1.8" d="' + _line(c, (tip[0] + 4, tip[1] - 4)) + _arrow(tip, (-k, k), 3.6, 2.3) + '"/>')


ICONS = {
    # ---- relations
    "sr_horizontal": ('<path class="l" stroke-width="2.4" d="M4 12h16"/><circle class="a" cx="4" cy="12" r="2.6"/><circle class="a" cx="20" cy="12" r="2.6"/>', "feat"),
    "sr_vertical": ('<path class="l" stroke-width="2.4" d="M12 4v16"/><circle class="a" cx="12" cy="4" r="2.6"/><circle class="a" cx="12" cy="20" r="2.6"/>', "feat"),
    "sr_parallel": ('<path class="l" stroke-width="2.4" d="M6 20L14 4"/><path class="n" stroke-width="2.4" d="M12 20L20 4"/>', "feat"),
    "sr_perpendicular": ('<path class="l" stroke-width="2.4" d="M3 20h18"/><path class="n" stroke-width="2.4" d="M12 20V4"/><rect class="a" x="12" y="15" width="4.5" height="5"/>', "feat"),
    "sr_collinear": ('<path class="l" stroke-width="2.4" d="M3 18L10 12M14 8.6L21 2.6"/><path class="n" stroke-width="1.6" stroke-dasharray="1.6 1.6" d="M10 12L14 8.6"/>', "feat"),
    "sr_coincident": ('<path class="l" stroke-width="2.4" d="M3 17h18"/><path class="n" stroke-width="2.4" d="M12 17L18 5"/><circle class="a" cx="12" cy="17" r="3"/><circle class="d" cx="12" cy="17" r="1.2"/>', "feat"),
    "sr_concentric": ('<circle class="p" cx="12" cy="12" r="9"/><circle class="a" cx="12" cy="12" r="4.8"/><circle class="d" cx="12" cy="12" r="1.5"/>', "feat"),
    "sr_tangent": ('<circle class="b" cx="9" cy="14" r="6.5"/><path class="l" stroke-width="2.2" d="M3 7.5h18"/><circle class="d" cx="9" cy="7.5" r="1.9"/>', "feat"),
    "sr_equal": ('<path class="n" stroke-width="2.6" d="M5 8h14M5 16h14"/><path class="l" stroke-width="1.6" d="M5 5v6M19 5v6M5 13v6M19 13v6"/>', "feat"),
    "sr_fixed": ('<circle class="a" cx="12" cy="8.5" r="4"/><circle class="d" cx="12" cy="8.5" r="1.4"/><path class="l" stroke-width="2.2" d="M12 12.5V16M3.5 16h17"/>'
                 '<path class="l" stroke-width="1.5" d="M5.5 21l3-5M10.5 21l3-5M15.5 21l3-5"/>', "feat"),
    "sr_midpoint": ('<path class="l" stroke-width="2.4" d="M3 16h18"/><path class="n" stroke-width="1.8" d="M7.5 12.5v7M16.5 12.5v7"/><circle class="a" cx="12" cy="16" r="3"/>'
                    '<circle class="d" cx="12" cy="16" r="1.1"/><path class="n" stroke-width="1.5" stroke-dasharray="1.5 1.5" d="M12 6.5v6"/><circle class="d" cx="12" cy="4.8" r="1.8"/>', "feat"),
    "sr_pierce": ('<path class="p" d="M2.5 17.5l4.5-8h14.5l-4.5 8z"/><path class="n" stroke-width="2.2" d="M12 2.5v19"/><circle class="d" cx="12" cy="13.5" r="2.2"/>', "feat"),
    # ---- dimensions
    "sr_dim_h": (_dim_between((4, 19), (20, 19), 11), "feat"),
    "sr_dim_v": (_dim_between((19, 20), (19, 4), 11), "feat"),
    "sr_dim_len": (_dim_between((6, 21), (20, 7), 4.5), "feat"),
    "sr_dim_rad": (_round_dim(False), "feat"),
    "sr_dim_dia": (_round_dim(True), "feat"),
    "sr_dim_ang": (_angle(), "feat"),
}
NAMES = tuple(k[3:] for k in ICONS)


def register():
    icon_kit.register(ICONS)


def pixmap(name, size=48, ratio=2):
    return icon_kit.pixmap("sr_" + name, size, ratio)


def icon(name, px=24):
    """The QIcon of one of NAMES (needs a QApplication)."""
    return icon_kit.qicon("sr_" + name, px)
