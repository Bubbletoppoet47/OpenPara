"""
dr_icons.py - the drawings of the Drawings icons (ribbon, panels, outline), registered with the program's icon kit (icon_kit.py): the same flat "2000 bevel" look as the Part and
Sheets icons.  Keys start with dr_.

    icon(key, px) -> QIcon          pixmap(key, px, ratio, enabled) -> QPixmap          has(key)         keys()
    ORIENT_ICON[name]               the key of the cube icon of a standard view ("Front" -> "dr_front")
    STYLE_ICON[style]               the key of the icon of a display style ("hlr" -> "dr_hlr")
"""
import icon_common
import icon_kit
from PyQt6.QtCore import QSize

cube = icon_common.cube                 # the cube of the view icons (kept here for the code that asked this module for it)

# what Drawings shares with the rest of the program is drawn once, in icon_common.py (the file, undo / redo, delete, fit, refresh, the pointer, the views and the styles)
SHARED = ("new", "open", "save", "undo", "redo", "delete", "fit", "refresh", "select") + icon_common.VIEWS + icon_common.STYLES

DRAWINGS = {
    # the file
    "dr_pdf": ('<path class="p" d="M5 3h9l4 4v14H5z"/><path class="l" d="M14 3v4h4"/><path class="n" stroke-width="2" d="M9 14h6M9 17.500h4"/><path class="n" stroke-width="2.200" d="M20 9v8M17.500 14.500L20 17l2.500-2.500"/>', "cut"),
    "dr_sheet": ('<path class="p" d="M3 5h18v14H3z"/><path class="l" d="M5.500 7.500h13v9h-13z"/><path class="n" stroke-width="1.800" d="M9 12h6"/>', "ref"),
    "dr_portrait": ('<path class="p" d="M6 3h12v18H6z"/><path class="l" d="M8.500 5.500h7v13h-7z"/>', "ref"),
    "dr_landscape": ('<path class="p" d="M3 6h18v12H3z"/><path class="l" d="M5.500 8.500h13v7h-13z"/>', "ref"),
    # turning a view on the sheet (a square with an arrow over it that goes round to the left or to the right)
    "dr_turn_left": ('<path class="a" d="M8 13h8v8H8z"/><path class="n" stroke-width="2" d="M19 11A7 7 0 0 0 5 11M2.800 9l2.200 2.500L7.400 9"/>', "feat"),
    "dr_turn_right": ('<path class="a" d="M8 13h8v8H8z"/><path class="n" stroke-width="2" d="M5 11A7 7 0 0 1 19 11M16.600 9l2.400 2.500L21.200 9"/>', "feat"),
    # the views
    "dr_model_view": ('<path class="p" d="M3 7h12v12H3z"/><path class="a" d="M3 7l4-4h12l-4 4z"/><path class="b" d="M15 7l4-4v12l-4 4z"/>', "feat"),
    "dr_proj_view": ('<path class="a" d="M3 8h8v8H3z"/><path class="p" d="M14 8h7v8h-7z"/><path class="n" stroke-width="1.800" d="M11.500 12h2M12.500 10.500L14 12l-1.500 1.500"/><path class="l" stroke-dasharray="1.500 1.500" d="M3 20h18"/>', "feat"),
    "dr_detail": ('<path class="p" d="M2 11h11v11H2z"/><circle class="n" stroke-width="1.600" stroke-dasharray="2.500 1 1 1" cx="7.500" cy="16.500" r="3.300"/><circle class="a" cx="17" cy="7.500" r="5.500"/><path class="l" d="M10.300 13.600l3.400-3.700"/>', "feat"),
    "dr_part": ('<path class="p" d="M3 8h12v12H3z"/><path class="a" d="M3 8l4-4h12l-4 4z"/><path class="b" d="M15 8l4-4v12l-4 4z"/>', "feat"),
    "dr_assembly": ('<path class="p" d="M2 12h9v9H2z"/><path class="b" d="M2 12l3-3h9l-3 3z"/><path class="p" d="M12 4h9v9h-9z"/><path class="a" d="M12 4l3-3h9l-3 3z"/>', "asm"),
    "dr_view": ('<path class="p" d="M4 5h16v14H4z"/><path class="l" d="M7 8h10v8H7z"/><path class="n" stroke-width="1.800" d="M7 12h10M12 8v8"/>', "feat"),
    "dr_scale": ('<path class="p" d="M3 8h18v8H3z"/><path class="l" d="M6 8v3M9 8v4.500M12 8v3M15 8v4.500M18 8v3"/>', "cfg"),
    "dr_orient": ('<path class="p" d="M3 12h9v9H3z"/><path class="a" d="M3 12l3-3h9l-3 3z"/><path class="b" d="M12 12l3-3v9l-3 3z"/><path class="n" stroke-width="2" d="M13 5.500a6 6 0 0 1 8 2.500M21 4.500V8.500h-4"/>', "feat"),
    "dr_style": ('<path class="l" d="M4 9h11v11H4zM9 4h11v11H9zM4 9l5-5M15 9l5-5M15 20l5-5"/>', "cfg"),
    # the annotation tools
    "dr_dim": ('<path class="b" d="M5 14.500h14V21H5z"/><path class="l" d="M5 14.500V3.500M19 14.500V3.500"/><path class="n" stroke-width="1.800" d="M5 8h14M8 6L5 8l3 2M16 6l3 2-3 2"/>', "ref"),
    "dr_dim_h": ('<path class="l" d="M4 4v10M20 4v10"/><path class="n" stroke-width="1.800" d="M4 10.500h16M7 8.500l-3 2 3 2M17 8.500l3 2-3 2"/><path class="k" d="M9 17h6v3H9z"/>', "ref"),
    "dr_dim_v": ('<path class="l" d="M4 4h10M4 20h10"/><path class="n" stroke-width="1.800" d="M10.500 4v16M8.500 7l2-3 2 3M8.500 17l2 3 2-3"/><path class="k" d="M17 9h3v6h-3z"/>', "ref"),
    "dr_dim_len": ('<path class="l" d="M5.300 20.300L.300 15.300M17.300 8.300L12.300 3.300"/><path class="n" stroke-width="1.800" d="M1 16L13 4M1 16h3.200M1 16v-3.200M13 4H9.800M13 4v3.200"/><path class="k" d="M16 14h5v4h-5z"/>', "ref"),
    "dr_dim_dia": ('<circle class="p" cx="12" cy="12" r="8"/><path class="n" stroke-width="1.800" d="M5 19L19 5M5 19l3-.800M5 19l.8-3M19 5l-3 .8M19 5l-.8 3"/>', "ref"),
    "dr_dim_rad": ('<path class="l" stroke-width="2" d="M5 3.500A15.500 15.500 0 0 1 20.500 19"/><circle class="d" cx="5" cy="19" r="1.800"/><path class="n" stroke-width="1.800" d="M5 19L16 8M16 8l-.6 3.600M16 8l-3.600.6"/>', "ref"),
    "dr_dim_ang": ('<path class="l" d="M4 20h17M4 20L16 5"/><path class="n" stroke-width="1.800" d="M12 20a8 8 0 0 0-1.800-5M16 20a12 12 0 0 0-3-8"/>', "ref"),
    "dr_note": ('<path class="p" d="M3 4h14v11H3z"/><path class="l" d="M6 8h8M6 11.500h5"/><path class="n" stroke-width="1.800" d="M17 15l4 5M21 20l-3.200-.4M21 20l-.4-3.200"/>', "ref"),
    "dr_balloon": ('<circle class="p" cx="15" cy="9" r="6"/><path class="k" d="M13 8h1.600v-1.400l1.600 0v4.800h-1.600V9.400H13z"/><path class="n" stroke-width="1.800" d="M10.500 13.500L4 21M4 21l3.200-.8M4 21l.8-3.200"/>', "ref"),
    "dr_table": ('<path class="p" d="M3 5h18v14H3z"/><path class="a" d="M3 5h18v4H3z"/><path class="l" d="M3 14h18M9 5v14M15 5v14"/>', "ref"),
    "dr_fraction": ('<path class="a" d="M9 3.500h6v6H9z"/><path class="n" stroke-width="2.200" d="M5 12h14"/><path class="p" d="M9 14.500h6v6H9z"/>', "ref"),
    "dr_center_mark": ('<circle class="p" cx="12" cy="12" r="7"/><path class="n" stroke-width="1.800" d="M12 3v18M3 12h18"/>', "ref"),
    "dr_centerline": ('<path class="l" d="M4 4h5v16H4zM15 4h5v16h-5z"/><path class="n" stroke-width="1.800" stroke-dasharray="4 1.500 1 1.500" d="M12 2v20"/>', "ref"),
    "dr_note_pattern": ('<path class="p" d="M3 3h8v4H3z"/><path class="p" d="M3 10h8v4H3z"/><path class="p" d="M3 17h8v4H3z"/><path class="n" stroke-width="1.800" d="M14 5h7M14 12h7M14 19h7"/>', "ref"),
    "dr_draw_line": ('<path class="n" stroke-width="2.200" d="M4 20L20 4"/><circle class="d" cx="4" cy="20" r="2"/><circle class="d" cx="20" cy="4" r="2"/>', "cfg"),
    "dr_draw_rect": ('<path class="l" stroke-width="2" d="M4 6h16v12H4z"/><circle class="d" cx="4" cy="6" r="1.800"/><circle class="d" cx="20" cy="18" r="1.800"/>', "cfg"),
    "dr_draw_circle": ('<circle class="l" stroke-width="2" cx="12" cy="12" r="8"/><circle class="d" cx="12" cy="12" r="1.800"/>', "cfg"),
    "dr_draw_arc": ('<path class="l" stroke-width="2" d="M4 19a10 10 0 0 1 16-10"/><circle class="d" cx="4" cy="19" r="1.800"/><circle class="d" cx="20" cy="9" r="1.800"/>', "cfg"),
}
DRAWINGS.update(icon_common.alias("dr_", SHARED))
ORIENT_ICON = {"Front": "dr_front", "Back": "dr_back", "Left": "dr_left", "Right": "dr_right", "Top": "dr_top", "Bottom": "dr_bottom",
               "Isometric": "dr_iso", "Trimetric": "dr_trimetric", "Dimetric": "dr_dimetric"}
STYLE_ICON = {"wireframe": "dr_wireframe", "hlv": "dr_hlv", "hlr": "dr_hlr", "shaded_edges": "dr_shaded_edges", "shaded": "dr_shaded"}
icon_kit.register(DRAWINGS)


def icon(key, px=24):
    return icon_kit.qicon(key, px)


def pixmap(key, px=24, ratio=2, enabled=True):
    return icon_kit.pixmap(key, px, ratio, enabled)


def decorate(button, key, px=16):
    """An icon-only button: the drawing instead of a text character (the button's tooltip says what it does)."""
    button.setText("")
    button.setIcon(icon(key, px))
    button.setIconSize(QSize(px, px))


def has(key):
    return key in DRAWINGS


def keys():
    return list(DRAWINGS)
