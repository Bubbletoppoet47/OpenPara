"""fence_icons.py - the icons of the six steps of the Fencing Generator's ribbon (Input, Plane, Boundary, Offset, Pattern, Output) in the program's icon look
(icon_kit.py, "2000 bevel": a 24 grid, body / paper / accent / ink line roles).

    icon(step) -> QIcon (None when the program has no icon_kit)      STEPS  [(key, drawing name)]
Keys are fn_<step>.  Each picture says what the step is about in a few strokes: the input going in, a plane with a face on it, an outline with a picked edge, an outline
moved in from another, a hexagon mesh, the finished fence going out."""
try:
    import icon_kit
except ImportError:                                         # a program older than this add-on: the ribbon has no pictures
    icon_kit = None

ICONS = {
    # the input: a framework (two posts and a cross bar) going into a tray
    "fn_input": ('<path class="b" d="M2.500 14.500H21.500L19.500 21H4.500Z"/><path class="l" stroke-width="1.500" d="M6.500 12.500V5M17.500 12.500V5M6.500 7.500H17.500"/>'
                 '<path class="n" stroke-width="2" d="M12 1.500V9.500M9 6.800L12 9.800L15 6.800"/>', "asm"),
    # a plane seen at an angle with a face standing on it picked in the accent colour
    "fn_plane": ('<path class="b" d="M1.800 18.500L6.500 8.500H22.200L17.500 18.500Z"/><path class="a" d="M9.500 15.500L11.800 10.500H16.200L13.900 15.500Z"/>'
                 '<path class="l" stroke-width="0.900" d="M4.150 13.500H19.850"/>', "feat"),
    # an outline (a rectangle with a notch) with one edge picked (the thick accent line)
    "fn_bnd": ('<path class="p" d="M3.500 5.500H20.500V12.500H14.500V18.500H3.500Z"/><path class="n" stroke-width="3" d="M3.500 18.500V5.500H20.500"/>'
               '<circle class="d" cx="3.500" cy="5.500" r="1.500"/><circle class="d" cx="20.500" cy="5.500" r="1.500"/>', "feat"),
    # the outline and, moved in from it, the smaller area the mesh covers, with the arrows that move the edges
    "fn_offset": ('<rect class="p" x="2.500" y="3.500" width="19" height="17"/><rect class="a" x="7.500" y="8.500" width="9" height="7"/>'
                  '<path class="n" stroke-width="1.600" d="M2.500 12H6.200M4.400 10.200L6.400 12L4.400 13.800M12 3.500V7.200M10.200 5.400L12 7.400L13.800 5.400"/>', "ref"),
    # chicken wire: a little cluster of hexagons
    "fn_pattern": ('<path class="p" d="M7.500 3.800L11.500 3.800L13.500 7.250L11.500 10.700L7.500 10.700L5.500 7.250Z"/><path class="p" d="M14.500 10.700L18.500 10.700L20.500 14.150L18.500 17.600L14.500 17.600L12.500 14.150Z"/>'
                   '<path class="p" d="M5.500 14.350L9.500 14.350L11.500 17.800L9.500 21.250L5.500 21.250L3.500 17.800Z"/><path class="n" stroke-width="1.200" d="M13.500 7.250L14.500 10.700"/>', "cfg"),
    # the finished fence going out: panel with its wires and an arrow leaving it
    "fn_output": ('<rect class="p" x="2.500" y="6.500" width="14" height="14"/><path class="l" stroke-width="0.900" d="M2.500 11.170H16.500M2.500 15.830H16.500M7.170 6.500V20.500M11.830 6.500V20.500"/>'
                  '<path class="n" stroke-width="2" d="M13 4.500H21.500V13M21.500 4.500L12.500 13.500"/>', "dat"),
}
STEPS = [("input", "fn_input"), ("plane", "fn_plane"), ("bnd", "fn_bnd"), ("offset", "fn_offset"), ("pattern", "fn_pattern"), ("output", "fn_output")]
_done = False


def register():
    global _done
    if icon_kit is not None and not _done:
        icon_kit.register(ICONS)
        _done = True


def icon(step, px=36):
    """The QIcon of a step ("input" ... "output"), or None."""
    if icon_kit is None:
        return None
    register()
    return icon_kit.qicon("fn_" + step, px)
