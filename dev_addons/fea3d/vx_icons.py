"""
vx_icons.py - the pictures of the steps in the ribbon of the Voxel FEA tab (Geometry, Mesh, Voxels, Material, Supports and loads, Solve, Results, Verification), in the program's icon look
(icon_kit.py, "2000 bevel": grid of 24, body / paper / accent / ink line roles).  The drawings are the ones of the other analysis windows' ribbons (the Simulation add-on's
sim_step_icons) under names of their own, so this add-on does not need that one.

    icon(step) -> QIcon, or None when the program has no icon_kit      STEPS  [(key, drawing name)]
"""
try:
    import icon_kit
except ImportError:                                         # a program older than this add-on: the ribbon has no pictures
    icon_kit = None

ICONS = {
    # the part: an angle bracket with a hole, a dimension line over it
    "vx_geometry": ('<path class="b" d="M3 7.500H14.500V12H21V21H3Z"/><circle class="p" cx="8.500" cy="15.800" r="2.600"/>'
                    '<path class="n" stroke-width="1.100" d="M3 3.300H14.500M3 2V4.600M14.500 2V4.600"/>', "feat"),
    # the shape made of small blocks: a grid with a corner missing and one block lit
    "vx_voxels": ('<rect class="b" x="2.500" y="2.500" width="5.800" height="5.800"/><rect class="b" x="9.100" y="2.500" width="5.800" height="5.800"/>'
                  '<rect class="b" x="2.500" y="9.100" width="5.800" height="5.800"/><rect class="a" x="9.100" y="9.100" width="5.800" height="5.800"/>'
                  '<rect class="b" x="15.700" y="9.100" width="5.800" height="5.800"/><rect class="b" x="2.500" y="15.700" width="5.800" height="5.800"/>'
                  '<rect class="b" x="9.100" y="15.700" width="5.800" height="5.800"/>', "feat"),
    # a block hatched as a section is drawn: the material
    "vx_material": ('<rect class="b" x="3" y="4" width="18" height="16" rx="1"/>'
                    '<path class="n" stroke-width="1.300" d="M3 12L11 4M3 19L18 4M8 20L21 7M14 20L21 13"/>', "ref"),
    # a beam held in a hatched wall with an arrow pushing on it: the supports and the loads
    "vx_supload": ('<rect class="b" x="2" y="8" width="4.500" height="14"/><path class="l" stroke-width="1" d="M2 12.500L6.500 8M2 17.500L6.500 13M2 22L6.500 17.500"/>'
                   '<rect class="a" x="6.500" y="13" width="15" height="4.500"/><path class="n" stroke-width="1.600" d="M16 2.500V9.500"/><path class="a" d="M13.500 8.500L16 12.200L18.500 8.500Z"/>', "asm"),
    # the play sign: solve
    # a patch cut into triangles (the Simulation add-on's Mesh drawing)
    "vx_mesh": ('<path class="p" d="M2.500 19L5 5L13 3L21.500 8L19.500 20Z"/>'
                '<path class="l" stroke-width="0.900" d="M5 5L9 12L13 3M9 12L2.500 19M9 12L16 13L21.500 8M16 13L19.500 20M9 12L12 20M16 13L12 20M13 3L16 13"/>'
                '<path class="a" d="M9 12L16 13L12 20Z"/>', "ana"),
    "vx_solve": ('<rect class="b" x="2.500" y="3.500" width="19" height="17" rx="2"/><path class="a" d="M9.500 7.500L17 12L9.500 16.500Z"/>', "dat"),
    # contour rings round a hole: a stress field
    "vx_results": ('<rect class="p" x="2.500" y="4" width="19" height="16" rx="1"/><ellipse class="a" cx="12" cy="12" rx="8.200" ry="6.400"/>'
                   '<ellipse class="b" cx="12" cy="12" rx="5.400" ry="4.200"/><ellipse class="p" cx="12" cy="12" rx="2.600" ry="2"/>', "ana"),
    # a clipboard with a tick: the verification
    "vx_verify": ('<rect class="b" x="4.500" y="4" width="15" height="17.500" rx="1.500"/><rect class="p" x="7" y="7" width="10" height="12.500"/>'
                  '<rect class="b" x="9" y="2.500" width="6" height="3.500" rx="1"/><path class="n" stroke-width="1.800" d="M8.800 13.500L11 15.700L15.500 10.500"/>', "dat"),
}
STEPS = [("geometry", "vx_geometry"), ("mesh", "vx_mesh"), ("voxels", "vx_voxels"), ("material", "vx_material"), ("supports and loads", "vx_supload"), ("solve", "vx_solve"), ("results", "vx_results"),
         ("verification", "vx_verify")]
_done = False


def register():
    global _done
    if icon_kit is not None and not _done:
        icon_kit.register(ICONS)
        _done = True


def icon(step, px=36):
    """The QIcon of a step by its name (any case), or None."""
    name = dict(STEPS).get((step or "").strip().lower())
    if icon_kit is None or name is None:
        return None
    register()
    return icon_kit.qicon(name, px)
