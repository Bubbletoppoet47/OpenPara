"""chain_icons.py - the icons of the six steps of the Chain Generator's ribbon (Input, Path, Link, Pins, Solve, Output) in the program's icon look (icon_kit.py, "2000 bevel": a 24 grid,
body / paper / accent / ink line roles).  Keys are cn_<step>.

    icon(step) -> QIcon (None when the program has no icon_kit)"""
try:
    import icon_kit
except ImportError:                                         # a program older than this add-on: the ribbon has no pictures
    icon_kit = None

ICONS = {
    # the input: a post and a bar going into a tray
    "cn_input": ('<path class="b" d="M2.500 14.500H21.500L19.500 21H4.500Z"/><path class="l" stroke-width="1.500" d="M7 12.500V5M17 12.500V5"/><path class="a" d="M5.500 6.200H18.500V8.200H5.500Z"/>'
                 '<path class="n" stroke-width="2" d="M12 1.500V4.500"/>', "asm"),
    # a curve through three points
    "cn_path": ('<path class="n" stroke-width="2" d="M3 17C7 6 12 6 14 12S19 18 21.500 7"/><circle class="d" cx="3" cy="17" r="1.800"/><circle class="a" cx="12" cy="8.200" r="1.800"/><circle class="d" cx="21.500" cy="7" r="1.800"/>', "feat"),
    # two links hooked together
    "cn_link": ('<path class="p" d="M2.500 14a4.800 3.200 0 1 1 9.600 0a4.800 3.200 0 1 1-9.600 0z"/><path class="a" d="M8.800 9.500a3.200 4.800 0 1 1 6.400 0a3.200 4.800 0 1 1-6.400 0z" transform="translate(1.500 1.200)"/>'
                '<path class="p" d="M12.500 14a4.800 3.200 0 1 1 9.600 0a4.800 3.200 0 1 1-9.600 0z" transform="translate(-0.300 1.300)"/>', "cfg"),
    # a pin (a peg through a plate)
    "cn_pins": ('<path class="b" d="M3 19.500H21V21.500H3Z"/><path class="a" d="M9.500 3.500H14.500V13H9.500Z"/><path class="n" stroke-width="2" d="M12 13V19.500"/><circle class="d" cx="12" cy="3.500" r="1.600"/>', "ref"),
    # a chain hanging in a curve
    "cn_solve": ('<path class="n" stroke-width="2.200" stroke-dasharray="1.800 1.200" d="M3 5C5 18 19 18 21 5"/><path class="l" stroke-width="1.400" d="M3 3.500V6.500M21 3.500V6.500"/><circle class="a" cx="12" cy="16.200" r="2"/>', "dat"),
    # the finished chain going out
    "cn_output": ('<rect class="p" x="2.500" y="8.500" width="13" height="11" rx="2.500"/><path class="l" stroke-width="1.200" d="M5 14H13"/><path class="n" stroke-width="2" d="M13 4.500H21.500V13M21.500 4.500L12.500 13.500"/>', "dat"),
}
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
    return icon_kit.qicon("cn_" + step, px)
