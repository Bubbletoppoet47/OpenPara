"""fence_icons.py - the icons of the three steps of the Fencing Generator's ribbon (Plane, Boundary, Pattern) in the program's icon look (icon_kit.py, a 24 grid, body / paper /
accent / ink line roles).

    icon(step) -> QIcon (None when the program has no icon_kit)      STEPS  [(key, drawing name)]
Plane and Boundary are the keys fn_plane and fn_bnd, drawn here: a lit plane with the mouse pointer on its lower edge, and a rectangle whose left and top edges are picked (blue) with the
pointer on the bottom rail.  Pattern is the Fencing Generator's own block icon of the Workbench (icon_blocks.py, wbk_fence: the chicken wire), so the tool and its block look the same; a
program without icon_blocks draws fn_pattern, a cluster of hexagons."""
try:
    import icon_kit
except ImportError:                                         # a program older than this add-on: the ribbon has no pictures
    icon_kit = None


def _cursor(tx, ty, s=0.68):
    """The mouse pointer, its tip at (tx, ty): what a step that waits for a click shows."""
    pts = [(0, 0), (0, 10.0), (2.5, 7.8), (4.2, 11.4), (6.0, 10.6), (4.3, 7.1), (7.6, 6.8)]
    return '<path class="k" d="M' + "L".join(f"{tx + s * x:.2f} {ty + s * y:.2f}" for x, y in pts) + 'Z"/>'


def _poly(pts):
    return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + "Z"


_PLANE = [(2.5, 14.5), (7.0, 3.5), (21.5, 3.5), (17.0, 14.5)]          # the plane seen at an angle: a parallelogram
_SQ = 'stroke-linecap="square" stroke-linejoin="miter"'
_DOT = '<circle class="d" cx="{}" cy="{}" r="1.35"/>'

ICONS = {
    # a lit plane (the whole parallelogram tinted, flat on the paper, one thin navy outline) with the pointer on the right end of its lower edge
    "fn_plane": (f'<path class="p" style="stroke:none" d="{_poly(_PLANE)}"/><path class="a" style="stroke:none;opacity:0.5" d="{_poly(_PLANE)}"/>'
                 f'<path class="l" stroke-width="1.0" stroke-linecap="round" stroke-linejoin="round" fill="none" d="{_poly(_PLANE)}"/>' + _cursor(14.2, 14.5), "feat"),
    # a rectangle, every line the same width: the left and top edges picked (blue, with a dot at each end), the right and bottom ones not (navy); the pointer on the bottom rail
    "fn_bnd": ('<path class="p" style="stroke:none" d="M3.5 3.5H20.5V14.5H3.5Z"/>'
               f'<path class="l" stroke-width="1.5" {_SQ} d="M3.5 14.5H20.5V3.5"/><path class="n" stroke-width="1.5" {_SQ} d="M3.5 14.5V3.5H20.5"/>'
               + _DOT.format(3.5, 3.5) + _DOT.format(20.5, 3.5) + _DOT.format(3.5, 14.5) + _cursor(11.6, 14.5), "feat"),
    # only for a program without icon_blocks: chicken wire, a little cluster of hexagons
    "fn_pattern": ('<path class="p" d="M7.500 3.800L11.500 3.800L13.500 7.250L11.500 10.700L7.500 10.700L5.500 7.250Z"/><path class="p" d="M14.500 10.700L18.500 10.700L20.500 14.150L18.500 17.600L14.500 17.600L12.500 14.150Z"/>'
                   '<path class="p" d="M5.500 14.350L9.500 14.350L11.500 17.800L9.500 21.250L5.500 21.250L3.500 17.800Z"/><path class="n" stroke-width="1.200" d="M13.500 7.250L14.500 10.700"/>', "cfg"),
}
STEPS = [("plane", "fn_plane"), ("bnd", "fn_bnd"), ("pattern", "fn_pattern")]
BLOCK = "wbk_fence"                                         # the Workbench's block icon of the Fencing Generator (icon_blocks.LAYERS)
_done = False
_block = None


def register():
    global _done, _block
    if icon_kit is None or _done:
        return
    icon_kit.register(ICONS)
    try:
        import icon_blocks
        if not icon_kit.has(BLOCK):                          # the Workbench registers the same drawing (wb_kit.py); the same content twice is not a conflict
            icon_kit.register_layered({BLOCK: icon_blocks.LAYERS[BLOCK]})
        _block = BLOCK
    except (ImportError, KeyError):
        _block = None
    _done = True


def icon(step, px=36):
    """The QIcon of a step ("plane", "bnd" or "pattern"), or None."""
    if icon_kit is None:
        return None
    register()
    if step == "pattern" and _block:
        return icon_kit.qicon(_block, px)
    return icon_kit.qicon("fn_" + step, px)
