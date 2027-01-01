"""
vis_icons.py - the icons of the Visualize ribbon: the five steps (Scene, Appearance, Environment, Spot light, Cameras), the two ways of looking
(Previs, Preview) and Render, and the small buttons of the camera list, in the program's icon look (icon_kit.py, "2000 bevel": grid of 24, body / paper /
accent / ink line roles).

    icon(step) -> QIcon (None when the program has no icon_kit)      STEPS  [(key, drawing name)]
Keys are vz_<step>.  Scene is the XYZ compass (a picture, vis_compass.py); Appearance a painter's palette; Environment a sun and a cloud; Spot light a lamp on its
yoke; Cameras a still camera; Previs the cube of the Part window drawn as thin black lines; Preview the same cube shaded, lit from the left, with its shadow on the
floor; Render a finished picture.  There is no step for the Floor: it is a fold of the Scene page.
The camera list buttons are vz_cl_add, vz_cl_del, vz_cl_up, vz_cl_dn and vz_cl_more: one ink, one size.
"""
try:
    import icon_kit
except ImportError:                                         # a program older than this add-on: the ribbon has no pictures
    icon_kit = None

try:
    import vis_compass
except ImportError:                                         # (only when the module is missing from a broken copy of the add-on)
    vis_compass = None

ICONS = {
    # the finished picture: a frame with hills and a sun
    "vz_render": ('<rect class="p" x="2.500" y="4" width="19" height="16" rx="1.500"/>'
                  '<path class="a" d="M2.500 18.500L9 11.200L13.200 15.600L16 12.800L21.500 18.500V20H2.500Z"/><circle class="d" cx="17" cy="8.600" r="1.900"/>', "ana"),
}

_PLUS = "M10.8 5v5.8H5v2.4h5.8V19h2.4v-5.8H19v-2.4h-5.8V5z"
_CROSS = "M10.8 3.5v7.3H3.5v2.4h7.3v7.3h2.4v-7.3h7.3v-2.4h-7.3V3.5z"           # the plus, turned 45 degrees and a little longer: the same weight as the plus

LAYERS = {
    # Appearance: a painter's palette with four paint wells (flat paint, hairline rings)
    'vz_appearance': [
        ('frag', '<path class="b" d="M12.4 1.4C17 1.4 20.9 4.3 22.2 8.4C22.8 10.4 22.6 12.7 21.4 14.3C20.4 15.6 18.8 16.3 17.4 16.5C16 16.6 14.5 16.2 13.3 16.9C12.5 17.4 12.6 18.6 13.2 19.6C13.8 20.4 14 20.8 13.7 21.5C13.4 22.3 11.9 22.6 10.6 22.6C8.2 22.4 5.8 21 3.95 19.2C2.4 17.6 1.2 14.6 1.5 11.2C2.1 5.3 7 1.4 12.4 1.4Z"/>', 'cfg'),
        ('frag', '<circle class="a" cx="5.02" cy="9.56" r="2.0" style="stroke:none"/>', 'cutb'),
        ('frag', '<circle class="l" stroke-width="0.45" cx="5.02" cy="9.56" r="2.0"/>', 'cfg'),
        ('frag', '<circle class="a" cx="9.07" cy="5.45" r="2.0" style="stroke:none"/>', 'ref'),
        ('frag', '<circle class="l" stroke-width="0.45" cx="9.07" cy="5.45" r="2.0"/>', 'cfg'),
        ('frag', '<circle class="a" cx="15.35" cy="5.28" r="2.0" style="stroke:none"/>', 'dat'),
        ('frag', '<circle class="l" stroke-width="0.45" cx="15.35" cy="5.28" r="2.0"/>', 'cfg'),
        ('frag', '<circle class="a" cx="18.55" cy="9.92" r="2.0" style="stroke:none"/>', 'feat'),
        ('frag', '<circle class="l" stroke-width="0.45" cx="18.55" cy="9.92" r="2.0"/>', 'cfg'),
    ],
    # Environment: a flat sun behind a cloud
    'vz_sun': [
        ('frag', '<path class="n" stroke-width="1.8" d="M4.83 13.17L3.34 14.66M3.10 9.00L1.00 9.00M4.83 4.83L3.34 3.34M9.00 3.10L9.00 1.00M13.17 4.83L14.66 3.34M14.90 9.00L17.00 9.00"/><circle class="a" cx="9" cy="9" r="4.4" style="stroke:none"/>', 'ref'),
        ('frag', '<circle class="l" stroke-width="0.45" cx="9" cy="9" r="4.4"/>', 'cfg'),
        ('frag', '<path class="b" stroke-width="0.75" d="M12.00 21.40H19.40A3.00 3.00 0 0 0 19.40 15.40A4.32 4.32 0 0 0 12.00 16.20A2.60 2.60 0 0 0 12.00 21.40Z"/>', 'cfg'),
    ],
    # Spot light: a lamp on its yoke with a white rim and four rays
    'vz_spot': [
        ('frag', '<path class="l" stroke-width="0.9" d="M12.8 9.8V4.4Q12.8 2.9 11.3 2.9H8.5Q7.0 2.9 7.0 4.4V5.2"/>', 'cfg'),
        ('frag', '<path class="b" stroke-width="1.0" d="M9.89 17.45L5.94 13.78C4.02 12.14 8.87 6.16 10.87 7.69L15.28 10.79Z"/>', 'cfg'),
        ('frag', '<path class="l" stroke-width="0.9" d="M7.0 5.0V11.95"/>', 'cfg'),
        ('frag', '<circle class="p" stroke-width="0.80" cx="7.05" cy="11.95" r="0.75"/>', 'cfg'),
        ('frag', '<ellipse class="p" style="stroke:none" cx="12.58" cy="14.12" rx="2.4" ry="4.28" transform="rotate(39 12.58 14.12)"/>', 'cfg'),
        ('frag', '<ellipse class="l" stroke-width="1.0" cx="12.58" cy="14.12" rx="2.4" ry="4.28" transform="rotate(39 12.58 14.12)"/>', 'cfg'),
        ('frag', '<ellipse class="a" style="stroke:none" cx="12.58" cy="14.12" rx="1.6" ry="3.28" transform="rotate(39 12.58 14.12)"/>', 'ref'),
        ('frag', '<ellipse class="l" stroke-width="0.45" cx="12.58" cy="14.12" rx="1.6" ry="3.28" transform="rotate(39 12.58 14.12)"/>', 'cfg'),
        ('frag', '<path class="n" stroke-width="1.0" d="M17.02 14.35L20.22 14.52M16.27 16.00L19.12 17.45M15.19 17.34L17.20 19.82M13.73 18.42L14.56 21.51"/>', 'ref'),
    ],
    # Cameras: a still camera (hump, big lens, small amber flash)
    'vz_cameras': [
        ('frag', '<path class="b" d="M7.10 7.50Q6.50 7.50 6.75 6.96L7.75 4.84Q8.00 4.30 8.60 4.30L13.40 4.30Q14.00 4.30 14.25 4.84L15.25 6.96Q15.50 7.50 14.90 7.50Z"/>', 'cfg'),
        ('frag', '<rect class="b" x="2" y="7" width="20" height="13.5" rx="2.2"/>', 'cfg'),
        ('frag', '<circle class="b" cx="12" cy="13.8" r="5.2"/>', 'cfg'),
        ('frag', '<circle class="a" style="stroke:none" cx="12" cy="13.8" r="3.5"/>', 'ana'),
        ('frag', '<circle class="l" stroke-width="0.45" cx="12" cy="13.8" r="3.5"/>', 'cfg'),
        ('frag', '<ellipse class="p" style="stroke:none" cx="10.6" cy="12.4" rx="0.8" ry="0.6"/>', 'cfg'),
        ('frag', '<rect class="a" style="stroke:none" x="17.4" y="8.8" width="3" height="2" rx="0.5"/>', 'ref'),
        ('frag', '<rect class="l" stroke-width="0.45" x="17.4" y="8.8" width="3" height="2" rx="0.5"/>', 'cfg'),
    ],
    # Previs, the simple fast view: the Part cube as thin black lines
    'vz_previs': [
        ('frag', '<path class="l" stroke-width="1.0" d="M11.56 3.25Q12.00 3.00 12.44 3.25L19.56 7.25Q20.00 7.50 20.00 8.00L20.00 16.00Q20.00 16.50 19.56 16.75L12.44 20.75Q12.00 21.00 11.56 20.75L4.44 16.75Q4.00 16.50 4.00 16.00L4.00 8.00Q4.00 7.50 4.44 7.25Z"/>', 'cfg'),
        ('frag', '<path class="l" stroke-width="1.0" d="M4.00 7.50L12.00 12.00L20.00 7.50M12.00 12.00L12.00 21.00"/>', 'cfg'),
    ],
    # Preview, the live lit view: the same cube, shaded, lit from the left, its shadow on the floor
    'vz_preview': [
        ('frag', '<path class="k" style="stroke:none;opacity:0.24" d="M4.00 16.10L10.40 12.50L14.00 12.50L20.40 16.10L14.00 19.70L10.40 19.70Z"/>', 'cfg'),
        ('frag', '<path class="a" style="stroke:none" d="M4.00 8.90L10.40 5.30L16.80 8.90L10.40 12.50Z"/>', 'ana'),
        ('frag', '<path class="p" style="stroke:none;opacity:0.5" d="M4.00 8.90L10.40 5.30L16.80 8.90L10.40 12.50Z"/>', 'cfg'),
        ('frag', '<path class="a" style="stroke:none" d="M4.00 8.90L10.40 12.50L10.40 19.70L4.00 16.10Z"/>', 'ana'),
        ('frag', '<path class="a" style="stroke:none" d="M10.40 12.50L16.80 8.90L16.80 16.10L10.40 19.70Z"/>', 'ana'),
        ('frag', '<path class="k" style="stroke:none;opacity:0.3" d="M10.40 12.50L16.80 8.90L16.80 16.10L10.40 19.70Z"/>', 'cfg'),
        ('frag', '<path class="l" stroke-width="0.9" d="M9.96 5.55Q10.40 5.30 10.84 5.55L16.36 8.65Q16.80 8.90 16.80 9.40L16.80 15.60Q16.80 16.10 16.36 16.35L10.84 19.45Q10.40 19.70 9.96 19.45L4.44 16.35Q4.00 16.10 4.00 15.60L4.00 9.40Q4.00 8.90 4.44 8.65Z"/>', 'cfg'),
        ('frag', '<path class="l" stroke-width="0.65" d="M4.00 8.90L10.40 12.50L16.80 8.90M10.40 12.50L10.40 19.70"/>', 'cfg'),
    ],
    # the small buttons of the camera list: one ink, one weight
    "vz_cl_add": [("frag", f'<path class="k" style="stroke:none" d="{_PLUS}"/>', "cfg")],
    "vz_cl_del": [("frag", f'<path class="k" style="stroke:none" transform="rotate(45 12 12)" d="{_CROSS}"/>', "cfg")],
    "vz_cl_up": [("frag", '<path class="k" style="stroke:none" d="M12 6.5L19.5 17.5H4.5z"/>', "cfg")],
    "vz_cl_dn": [("frag", '<path class="k" style="stroke:none" d="M12 17.5L4.5 6.5h15z"/>', "cfg")],
    "vz_cl_more": [("frag", '<circle class="k" style="stroke:none" cx="5.5" cy="12" r="2.1"/><circle class="k" style="stroke:none" cx="12" cy="12" r="2.1"/>'
                            '<circle class="k" style="stroke:none" cx="18.5" cy="12" r="2.1"/>', "cfg")],
}
if vis_compass is not None:
    LAYERS["vz_scene"] = [("svg", '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 24 24">'
                                  f'<image x="0.5" y="0.5" width="23" height="23" xlink:href="data:image/png;base64,{vis_compass.COMPASS}"/></svg>', "cfg")]

STEPS = [("scene", "vz_scene"), ("appearance", "vz_appearance"), ("sun", "vz_sun"), ("spot", "vz_spot"), ("cameras", "vz_cameras"),
         ("previs", "vz_previs"), ("preview", "vz_preview"), ("render", "vz_render")]
_done = False


def register():
    global _done
    if icon_kit is not None and not _done:
        icon_kit.register(ICONS)
        icon_kit.register_layered(LAYERS)
        _done = True


def icon(step, px=36):
    """The QIcon of a step ("scene" ... "render") or of a camera list button ("cl_add" ...), or None."""
    if icon_kit is None:
        return None
    register()
    return icon_kit.qicon("vz_" + step, px)
