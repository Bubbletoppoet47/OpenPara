"""a2d_icons.py - the drawings of the 2D Assembly icons (ribbon, outline), registered with the program's icon kit (icon_kit.py): the same flat look as the Drawings and Part icons.  Keys start with a2_.

    icon(key, px) -> QIcon          pixmap(key, px, ratio, enabled) -> QPixmap          has(key)         keys()
    REL_ICON[type]                  the key of the icon of a relation
    VIEW_ICON[name]                 the key of the cube icon of a view ("Top" -> "a2_top")
"""
import icon_common
import icon_kit
import icon_set
import sketch_rel_icons

cube = icon_common.cube                 # the cube of the view icons (kept here for the code that asked this module for it)

# what 2D Assembly shares with the rest of the program is drawn once, in icon_common.py; its relations are the ones of the sketch (sketch_rel_icons.py) in the colour of assembly
SHARED = ("select", "undo", "redo", "save", "delete", "fit", "front", "right", "top", "back", "left", "bottom")
_REL = {"coincident": "coincident", "concentric": "concentric", "collinear": "collinear", "parallel": "parallel", "perpendicular": "perpendicular",
        "horizontal": "horizontal", "vertical": "vertical", "tangent": "tangent", "distance": "dim_len", "angle": "dim_ang"}


ICONS = {
    "a2_insert": ('<path class="p" d="M3 9h12v12H3z"/><path class="a" d="M3 9l4-4h12l-4 4z"/><path class="b" d="M15 9l4-4v12l-4 4z"/><path class="n" stroke-width="2.200" d="M19 1v6M16 4h6"/>', "asm"),
    "a2_rotate": ('<path class="p" d="M8 10h8v8H8z"/><path class="n" stroke-width="2" d="M19 9A8 8 0 0 0 5 8M3 5.500l2 2.800 3-1.600"/>', "feat"),
    "a2_fix": ('<path class="b" d="M7 11h10v9H7z"/><path class="n" stroke-width="2" d="M9 11V8a3 3 0 0 1 6 0v3"/><circle class="d" cx="12" cy="15.500" r="1.400"/>', "asm"),
    "a2_float": ('<path class="p" d="M7 11h10v9H7z"/><path class="n" stroke-width="2" d="M9 11V8a3 3 0 0 1 5.600-1.500"/>', "asm"),
    "a2_export": ('<path class="p" d="M3 9h12v12H3z"/><path class="a" d="M3 9l4-4h12l-4 4z"/><path class="n" stroke-width="2" d="M17 14h5m-2-2.500l2.500 2.500-2.500 2.500"/>', "asm"),
    "a2_view": ('<path class="p" d="M4 5h16v14H4z"/><path class="l" d="M7 8h10v8H7z"/><path class="n" stroke-width="1.800" d="M7 12h10M12 8v8"/>', "feat"),
    "a2_body": ('<path class="p" d="M3 8h12v12H3z"/><path class="a" d="M3 8l4-4h12l-4 4z"/><path class="b" d="M15 8l4-4v12l-4 4z"/>', "feat"),
    "a2_model": ('<path class="p" d="M3 8h18v10H3z"/><path class="l" d="M6 11h12M6 14h8"/>', "ref"),
    # the one relation the sketch has no picture for: a pin (a hinge)
    "a2_pin": ('<circle class="a" cx="12" cy="10" r="5"/><path class="n" stroke-width="2.200" d="M12 15v7"/><circle class="d" cx="12" cy="10" r="1.500"/>', "asm"),
}
ICONS.update(icon_common.alias("a2_", SHARED))
ICONS["a2_rebuild"] = icon_common.COMMON["refresh"]
ICONS["a2_relation"] = icon_set.PICKS["mate"]              # a relation of 2D Assembly is a mate: the picture of the mate of the 3D assembly
ICONS.update({"a2_" + k: (sketch_rel_icons.ICONS["sr_" + v][0], "asm") for k, v in _REL.items()})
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
