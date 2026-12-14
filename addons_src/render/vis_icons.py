"""
vis_icons.py - the icons of the Visualize ribbon: the six steps (Scene, Appearance, Sun and sky, Spot light, Floor, Cameras), the two ways of looking
(Previs, Preview) and Render, in the
program's icon look (icon_kit.py, "2000 bevel": grid of 24, body / paper / accent / ink line roles).

    icon(step) -> QIcon (None when the program has no icon_kit)      STEPS  [(key, drawing name)]
Keys are vz_<step>.  Each picture says what the step is about in a few strokes: the model and its up direction, a shiny ball (its material), the sun, a spot light, the ground
plane, a camera, a wire cube (the simple Previs view), an eye (the live Preview), a finished picture.
"""
try:
    import icon_kit
except ImportError:                                         # a program older than this add-on: the ribbon has no pictures
    icon_kit = None

ICONS = {
    # the model (a cube seen from a corner) and which way is up (the arrow at its side)
    "vz_scene": ('<path class="a" d="M14.500 3.500L21.800 7.800L14.500 12L7.200 7.800Z"/><path class="b" d="M7.200 7.800L14.500 12V20.500L7.200 16.300Z"/>'
                 '<path class="b" d="M14.500 12L21.800 7.800V16.300L14.500 20.500Z"/><path class="n" stroke-width="2" d="M3.500 21V5M1 8l2.500-3L6 8"/>', "ana"),
    # a shiny ball: its colour and its highlight
    "vz_appearance": ('<circle class="a" cx="12" cy="12" r="9.500"/><ellipse class="p" cx="8.800" cy="8.400" rx="2.800" ry="1.900"/>'
                      '<path class="n" stroke-width="1.400" d="M17.800 15.200A7 7 0 0 1 15.200 18.400"/>', "ana"),
    # the sun with its rays
    "vz_sun": ('<path class="l" stroke-width="1.700" d="M12 1.800V5M12 19V22.200M1.800 12H5M19 12H22.200M4.800 4.800L7 7M17 17L19.200 19.200M4.800 19.200L7 17M17 7L19.200 4.800"/>'
               '<circle class="a" cx="12" cy="12" r="4.600"/>', "ref"),
    # a spot light: the lamp in its shade and the cone of light under it
    "vz_spot": ('<path class="n" stroke-width="1.500" d="M7.500 14.500L3 21.500M16.500 14.500L21 21.500M12 15.500V21.500"/>'
                '<path class="b" d="M9.200 2.500H14.800L19 11.500H5Z"/><circle class="a" cx="12" cy="12.200" r="2.300"/>', "ref"),
    # the ground: a plane seen at an angle, with its grid
    "vz_floor": ('<path class="b" d="M2 19.500L6.500 8.500H22L17.500 19.500Z"/>'
                 '<path class="l" stroke-width="0.900" d="M11.670 8.500L7.170 19.500M16.830 8.500L12.330 19.500M4.250 14H19.750"/>', "cfg"),
    # a camera: body, lens and the viewfinder
    "vz_cameras": ('<rect class="b" x="2" y="7" width="14" height="11" rx="2"/><circle class="a" cx="9" cy="12.500" r="3.300"/>'
                   '<path class="b" d="M16 11L22.200 7.800V17.200L16 14Z"/>', "ana"),
    # Previs, the simple fast view: a cube drawn as lines
    "vz_previs": ('<path class="n" stroke-width="1.700" d="M12 2.800L20.500 7.600V16.400L12 21.200L3.500 16.400V7.600Z"/>'
                  '<path class="n" stroke-width="1.700" d="M3.500 7.600L12 12.400L20.500 7.600M12 12.400V21.200"/>', "ana"),
    # an eye: the live view
    "vz_preview": ('<path class="p" d="M1.800 12C5 6.200 9 4.800 12 4.800C15 4.800 19 6.200 22.200 12C19 17.800 15 19.200 12 19.200C9 19.200 5 17.800 1.800 12Z"/>'
                   '<circle class="a" cx="12" cy="12" r="4.200"/><circle class="k" cx="12" cy="12" r="1.600"/>', "ana"),
    # the finished picture: a frame with hills and a sun
    "vz_render": ('<rect class="p" x="2.500" y="4" width="19" height="16" rx="1.500"/>'
                  '<path class="a" d="M2.500 18.500L9 11.200L13.200 15.600L16 12.800L21.500 18.500V20H2.500Z"/><circle class="d" cx="17" cy="8.600" r="1.900"/>', "ana"),
}
STEPS = [("scene", "vz_scene"), ("appearance", "vz_appearance"), ("sun", "vz_sun"), ("spot", "vz_spot"), ("floor", "vz_floor"), ("cameras", "vz_cameras"),
         ("previs", "vz_previs"), ("preview", "vz_preview"), ("render", "vz_render")]
_done = False


def register():
    global _done
    if icon_kit is not None and not _done:
        icon_kit.register(ICONS)
        _done = True


def icon(step, px=36):
    """The QIcon of a step ("scene" ... "render"), or None."""
    if icon_kit is None:
        return None
    register()
    return icon_kit.qicon("vz_" + step, px)
