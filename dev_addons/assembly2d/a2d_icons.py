"""a2d_icons.py - the drawings of the 2D Assembly icons (ribbon, outline), registered with the program's icon kit (icon_kit.py): the same flat look as the Drawings and Part icons.  Keys start with a2_.

    icon(key, px) -> QIcon          pixmap(key, px, ratio, enabled) -> QPixmap          has(key)         keys()
    REL_ICON[type]                  the key of the icon of a relation
    VIEW_ICON[name]                 the key of the cube icon of a view ("Top" -> "a2_top")
"""
import icon_kit

_TOP = [(12, 3), (20, 7.5), (12, 12), (4, 7.5)]
_LEFT = [(4, 7.5), (12, 12), (12, 21), (4, 16.5)]
_RIGHT = [(12, 12), (20, 7.5), (20, 16.5), (12, 21)]


def _path(pts, flipx=False, flipy=False):
    q = [((24 - x) if flipx else x, (24 - y) if flipy else y) for x, y in pts]
    return "M" + "L".join(f"{x:g} {y:g}" for x, y in q) + "z"


def cube(face, flipx=False, flipy=False):
    """The three faces of a cube; `face` ("top" | "left" | "right") is the one drawn as the accent (the side the view looks at)."""
    return "".join(f'<path class="{"a" if name == face else "p"}" d="{_path(pts, flipx, flipy)}"/>' for name, pts in (("left", _LEFT), ("right", _RIGHT), ("top", _TOP)))


ICONS = {
    "a2_insert": ('<path class="p" d="M3 9h12v12H3z"/><path class="a" d="M3 9l4-4h12l-4 4z"/><path class="b" d="M15 9l4-4v12l-4 4z"/><path class="n" stroke-width="2.200" d="M19 1v6M16 4h6"/>', "asm"),
    "a2_select": ('<path class="k" d="M6 3l12 10h-6.500l3.500 6.500-2.800 1.500-3.500-6.500L6 19z"/>', "cfg"),
    "a2_rotate": ('<path class="p" d="M8 10h8v8H8z"/><path class="n" stroke-width="2" d="M19 9A8 8 0 0 0 5 8M3 5.500l2 2.800 3-1.600"/>', "feat"),
    "a2_fix": ('<path class="b" d="M7 11h10v9H7z"/><path class="n" stroke-width="2" d="M9 11V8a3 3 0 0 1 6 0v3"/><circle class="d" cx="12" cy="15.500" r="1.400"/>', "asm"),
    "a2_float": ('<path class="p" d="M7 11h10v9H7z"/><path class="n" stroke-width="2" d="M9 11V8a3 3 0 0 1 5.600-1.500"/>', "asm"),
    "a2_fit": ('<path class="l" d="M3 8V3h5M16 3h5v5M21 16v5h-5M8 21H3v-5"/><path class="p" d="M7 7h10v10H7z"/>', "cfg"),
    "a2_delete": ('<path class="n" stroke-width="2.600" d="M6 6l12 12M18 6L6 18"/>', "cut"),
    "a2_undo": ('<path class="n" stroke-width="2.200" d="M9 5L4 9.500 9 14M4.500 9.500H14a5.500 5.500 0 0 1 0 11h-4"/>', "feat"),
    "a2_redo": ('<path class="n" stroke-width="2.200" d="M15 5l5 4.500-5 4.500M19.500 9.500H10a5.500 5.500 0 0 0 0 11h4"/>', "feat"),
    "a2_save": ('<path class="b" d="M4 3h13l3 3v15H4z"/><rect class="a" x="7" y="3" width="9" height="6"/><rect class="p" x="7" y="13" width="10" height="8"/>', "feat"),
    "a2_rebuild": ('<path class="n" stroke-width="2.200" d="M19 12a7 7 0 1 1-2.300-5.200"/><path class="n" stroke-width="2.200" d="M19.500 3.500v4.500H15"/>', "ana"),
    "a2_export": ('<path class="p" d="M3 9h12v12H3z"/><path class="a" d="M3 9l4-4h12l-4 4z"/><path class="n" stroke-width="2" d="M17 14h5m-2-2.500l2.500 2.500-2.500 2.500"/>', "asm"),
    "a2_view": ('<path class="p" d="M4 5h16v14H4z"/><path class="l" d="M7 8h10v8H7z"/><path class="n" stroke-width="1.800" d="M7 12h10M12 8v8"/>', "feat"),
    "a2_body": ('<path class="p" d="M3 8h12v12H3z"/><path class="a" d="M3 8l4-4h12l-4 4z"/><path class="b" d="M15 8l4-4v12l-4 4z"/>', "feat"),
    "a2_model": ('<path class="p" d="M3 8h18v10H3z"/><path class="l" d="M6 11h12M6 14h8"/>', "ref"),
    "a2_relation": ('<circle class="p" cx="7" cy="12" r="3.500"/><circle class="p" cx="17" cy="12" r="3.500"/><path class="n" stroke-width="1.800" d="M10.500 12h3"/>', "ref"),
    # the relations
    "a2_coincident": ('<path class="l" d="M3 19L21 5"/><circle class="a" cx="12" cy="12" r="3.300"/><circle class="d" cx="12" cy="12" r="1.300"/>', "ref"),
    "a2_concentric": ('<circle class="p" cx="12" cy="12" r="9"/><circle class="a" cx="12" cy="12" r="5"/><circle class="d" cx="12" cy="12" r="1.300"/>', "ref"),
    "a2_collinear": ('<path class="l" stroke-width="2" d="M3 12h7M14 12h7"/><path class="n" stroke-width="1.400" stroke-dasharray="2 1.500" d="M2 12h20"/>', "ref"),
    "a2_parallel": ('<path class="l" stroke-width="2.200" d="M7 20L13 4M13 20L19 4"/>', "ref"),
    "a2_perpendicular": ('<path class="l" stroke-width="2.200" d="M4 20h16M12 20V4"/><path class="n" stroke-width="1.600" d="M12 15h5v5"/>', "ref"),
    "a2_horizontal": ('<path class="l" stroke-width="2.600" d="M3 12h18"/><path class="n" stroke-width="1.600" d="M7 8h10M7 16h10"/>', "ref"),
    "a2_vertical": ('<path class="l" stroke-width="2.600" d="M12 3v18"/><path class="n" stroke-width="1.600" d="M8 7v10M16 7v10"/>', "ref"),
    "a2_tangent": ('<circle class="p" cx="12" cy="14" r="6"/><path class="l" stroke-width="2.200" d="M2 8h20"/><circle class="d" cx="12" cy="8" r="1.500"/>', "ref"),
    "a2_distance": ('<path class="l" d="M4 4v10M20 4v10"/><path class="n" stroke-width="1.800" d="M4 10.500h16M7 8.500l-3 2 3 2M17 8.500l3 2-3 2"/><path class="k" d="M9 17h6v3H9z"/>', "ref"),
    "a2_angle": ('<path class="l" d="M4 20h17M4 20L16 5"/><path class="n" stroke-width="1.800" d="M12 20a8 8 0 0 0-1.800-5M16 20a12 12 0 0 0-3-8"/>', "ref"),
    "a2_pin": ('<circle class="a" cx="12" cy="10" r="5"/><path class="n" stroke-width="2.200" d="M12 15v7"/><circle class="d" cx="12" cy="10" r="1.500"/>', "ref"),
    # the six sides
    "a2_front": (cube("left"), "feat"), "a2_right": (cube("right"), "feat"), "a2_top": (cube("top"), "feat"),
    "a2_back": (cube("left", flipx=True), "feat"), "a2_left": (cube("right", flipx=True), "feat"), "a2_bottom": (cube("top", flipy=True), "feat"),
}
REL_ICON = {k: "a2_" + k for k in ("coincident", "concentric", "collinear", "parallel", "perpendicular", "horizontal", "vertical", "tangent", "distance", "angle", "pin")}
VIEW_ICON = {"Front": "a2_front", "Back": "a2_back", "Left": "a2_left", "Right": "a2_right", "Top": "a2_top", "Bottom": "a2_bottom"}
icon_kit.register(ICONS)


def icon(key, px=24):
    return icon_kit.qicon(key, px)


def pixmap(key, px=24, ratio=2, enabled=True):
    return icon_kit.pixmap(key, px, ratio, enabled)


def has(key):
    return key in ICONS


def keys():
    return list(ICONS)
