"""
icon_common.py - the pictures the whole program shares: one drawing for one idea, wherever the idea appears (the ribbon of Drawings, of 2D Assembly, of Sheets, of
Documents, the 3D views).  A picture that stands for the same thing in two windows must be the same picture, so the person learns it once.

The drawings are in the program's icon look (icon_kit.py): a 24 x 24 grid, elements with a role in their class (b body, p paper, a accent, l ink line, n accent line,
d dot, k solid ink) and a hue (feat blue, cut red, ref amber, asm teal, ana purple, cfg grey, ai magenta, dat green).  The conventions follow what CAD and office
programs have long used, drawn here from scratch:
    new = a page with a folded corner and a plus           open = an open folder            save = a diskette            save as = a diskette with a pencil
    undo / redo = a hooked arrow that turns back / forward delete = a red cross             fit = four corner brackets   refresh = a circular arrow
    cut = scissors   copy = two pages   paste = a clipboard with a page       select = the arrow pointer
    the standard views = a cube whose face (or corner) is looked at is the accent one       the display styles = a box drawn as wire, with hidden lines, or shaded

    COMMON[name] -> (svg elements, hue)   NAMES   the names
    VIEWS, STYLES                          the names of the six standard views plus the three axonometric ones, and of the five display styles
    register()                             hands them to the icon kit as c_<name> (icon_kit._ensure does it); a family keeps its own keys (dr_undo, a2_undo, s_undo)
                                           and points them at the same drawing with alias()
    alias(prefix, names)                   {prefix + name: COMMON[name]} for the families to merge into their own dictionary
"""
import icon_kit

# ---- the cube of the view icons: three faces seen from a corner; the face the view looks at is the accent one.  (x, y) on the 24 grid, flipped for the views from the far side.
_TOP = [(12, 3), (20, 7.5), (12, 12), (4, 7.5)]
_LEFT = [(4, 7.5), (12, 12), (12, 21), (4, 16.5)]
_RIGHT = [(12, 12), (20, 7.5), (20, 16.5), (12, 21)]


def _path(pts, flipx=False, flipy=False):
    q = [((24 - x) if flipx else x, (24 - y) if flipy else y) for x, y in pts]
    return "M" + "L".join(f"{x:g} {y:g}" for x, y in q) + "z"


def cube(face, flipx=False, flipy=False):
    """The three faces of a cube; `face` ("top" | "left" | "right") is the one drawn as the accent (the side the view looks at)."""
    return "".join(f'<path class="{"a" if name == face else "p"}" d="{_path(pts, flipx, flipy)}"/>' for name, pts in (("left", _LEFT), ("right", _RIGHT), ("top", _TOP)))


# ---- the box of the display-style icons: a front square and the back one, shifted up and to the right
_STYLE = {
    "wireframe": '<path class="l" d="M4 9h11v11H4zM9 4h11v11H9zM4 9l5-5M15 9l5-5M15 20l5-5"/>',
    "hlv": ('<path class="l" d="M4 9h11v11H4zM4 9l5-5h11M15 9l5-5M15 20l5-5V4"/>'
            '<path class="l" stroke-dasharray="2 1.500" d="M9 4v11h11M4 20l5-5"/>'),
    "hlr": '<path class="l" d="M4 9h11v11H4zM4 9l5-5h11v11l-5 5M15 9l5-5"/>',
    "shaded_edges": '<path class="b" d="M4 9h11v11H4z"/><path class="p" d="M4 9l5-5h11l-5 5z"/><path class="a" d="M15 9l5-5v11l-5 5z"/>',
    "shaded": '<path class="b" stroke="none" d="M4 9h11v11H4z"/><path class="p" stroke="none" d="M4 9l5-5h11l-5 5z"/><path class="a" stroke="none" d="M15 9l5-5v11l-5 5z"/>',
}
STYLES = ("wireframe", "hlv", "hlr", "shaded_edges", "shaded")
STYLE_HUE = {"wireframe": "cfg", "hlv": "cfg", "hlr": "cfg", "shaded_edges": "feat", "shaded": "feat"}
VIEWS = ("front", "right", "top", "back", "left", "bottom", "iso", "dimetric", "trimetric")

COMMON = {
    # ---- the file
    "new": ('<path class="p" d="M5 2.500h9.500L19 7v14.500H5z"/><path class="l" d="M14.500 2.500V7H19"/><path class="n" stroke-width="2" d="M12 11.500v7M8.500 15h7"/>', "feat"),
    "open": ('<path class="b" d="M3 6h6l2 2h9v11H3z"/><path class="a" d="M3 19l3-8h16l-3 8z"/>', "ref"),
    "save": ('<path class="b" d="M4 3h13l3 3v15H4z"/><rect class="a" x="7" y="3" width="9" height="6"/><rect class="p" x="7" y="13" width="10" height="8"/>', "feat"),
    "save_as": ('<path class="b" d="M3 3h11l3 3v11H3z"/><rect class="a" x="5.500" y="3" width="7" height="5"/><rect class="p" x="5.500" y="11" width="8" height="6"/>'
                '<path class="a" d="M14 21l1-3.500 5-5 2.500 2.500-5 5z"/>', "feat"),
    # ---- doing and undoing
    "undo": ('<path class="n" stroke-width="2.200" d="M9 5L4 9.500 9 14M4.500 9.500H14a5.500 5.500 0 0 1 0 11h-4"/>', "feat"),
    "redo": ('<path class="n" stroke-width="2.200" d="M15 5l5 4.500-5 4.500M19.500 9.500H10a5.500 5.500 0 0 0 0 11h4"/>', "feat"),
    "delete": ('<path class="n" stroke-width="2.600" d="M6 6l12 12M18 6L6 18"/>', "cut"),
    "refresh": ('<path class="n" stroke-width="2.200" d="M19 12a7 7 0 1 1-2.300-5.200"/><path class="n" stroke-width="2.200" d="M19.500 3.500v4.500H15"/>', "feat"),
    "fit": ('<path class="l" d="M3 8V3h5M16 3h5v5M21 16v5h-5M8 21H3v-5"/><path class="p" d="M7 7h10v10H7z"/>', "cfg"),
    # ---- the clipboard
    "cut": ('<path class="l" d="M8.500 14.500L17 3M15.500 14.500L7 3"/><circle class="p" cx="7" cy="18" r="3"/><circle class="p" cx="17" cy="18" r="3"/>', "cut"),
    "copy": ('<path class="p" d="M4 3h9l3 3v11H4z"/><path class="p" d="M9 8h9l3 3v11H9z"/><path class="l" d="M11.500 14h6M11.500 17.500h6"/>', "cfg"),
    "paste": ('<rect class="b" x="4" y="4" width="14" height="17" rx="1.500"/><rect class="a" x="8" y="2.500" width="6" height="4" rx="1"/><path class="p" d="M10 10h11v11H10z"/>', "ref"),
    # ---- the pointer
    "select": ('<path class="b" d="M6 3.500l12 9.500-5.500 1 3.200 5.800-2.600 1.400-3.200-5.800-3.900 3.800z"/>', "feat"),
    # ---- the standard views: the cube is seen from a corner, the face looked at is the accent one (Back, Left and Bottom: the cube seen from the far side)
    "front": (cube("left"), "feat"),
    "right": (cube("right"), "feat"),
    "top": (cube("top"), "feat"),
    "back": (cube("left", flipx=True), "feat"),
    "left": (cube("right", flipx=True), "feat"),
    "bottom": (cube("top", flipy=True), "feat"),
    # the axonometric views: a cube with all three faces seen (the angles are what differs)
    "iso": ('<path class="b" d="M4 7.500L12 12v9l-8-4.500z"/><path class="p" d="M12 12l8-4.500v9L12 21z"/><path class="a" d="M12 3l8 4.500-8 4.500-8-4.500z"/>', "feat"),
    "dimetric": ('<path class="b" d="M3 9l10 3v9L3 17z"/><path class="p" d="M13 12l8-3v8l-8 4z"/><path class="a" d="M10 4l11 5-8 3L3 9z"/>', "feat"),
    "trimetric": ('<path class="b" d="M3 8.500l9 4v8.500l-9-4.500z"/><path class="p" d="M12 12.500l9-5.500v10l-9 4z"/><path class="a" d="M8 3.500l13 3.500-9 5.500-9-4z"/>', "feat"),
}
for _s in STYLES:
    COMMON[_s] = (_STYLE[_s], STYLE_HUE[_s])
NAMES = tuple(COMMON)


def alias(prefix, names):
    """{prefix + name: drawing} for the names given: a family merges it into its own dictionary so its keys keep working and the drawing is the shared one."""
    return {prefix + n: COMMON[n] for n in names}


def register():
    icon_kit.register(alias("c_", NAMES))
