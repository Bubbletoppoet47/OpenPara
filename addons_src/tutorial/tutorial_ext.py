"""tutorial_ext.py - plugs the Tutorial add-on into the program (see ext.py): Help > Tutorial... opens the lessons in a window of their own."""
_WIN = None


def open_window(shell=None):
    """Show the Tutorial window (one at a time: an open one is brought to the front).  -> the window."""
    global _WIN
    if _WIN is not None:
        try:
            _WIN.show()
            _WIN.raise_()
            _WIN.activateWindow()
            return _WIN
        except RuntimeError:                                  # the window was closed and deleted
            _WIN = None
    import tutorial_window as tw
    from PyQt6.QtCore import Qt
    _WIN = tw.TutorialWindow()
    _WIN.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)       # closed = gone; the next Help > Tutorial makes a fresh one
    _WIN.destroyed.connect(_forget)
    _WIN.show()
    return _WIN


def _forget(*_a):
    global _WIN
    _WIN = None


def register(ext):
    ext.add_command("help.top", "Tutorial...", open_window, tip="Lessons for the Workbench, parts, assemblies and analyses, with pictures of the program")
