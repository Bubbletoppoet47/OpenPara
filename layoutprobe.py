"""layoutprobe.py - what a test says when a panel page is wider than its panel: which widgets ask for the width, and what the program is drawn with (the style, the font).  A panel that is too
wide for a person is the same on every computer only when the style and the font are the same, so the failure line of a test carries them:  layoutprobe.report(page_widget, 200).  Used by tests only."""
from PyQt6.QtGui import QFontInfo
from PyQt6.QtWidgets import QApplication, QWidget


def widest(root, limit=0, n=6):
    """-> [(minimum width, class, text, children)] of the widgets of `root` that ask for more than `limit` px, the widest first (only those shown)."""
    rows = []
    for w in root.findChildren(QWidget):
        try:
            if not w.isVisibleTo(root):
                continue
            lay = w.layout()
            m = max(w.minimumSizeHint().width(), lay.minimumSize().width() if lay is not None else 0, w.minimumWidth())
            text = w.text()[:34] if hasattr(w, "text") and callable(w.text) else ""
        except (RuntimeError, TypeError):
            continue
        if m > limit:
            rows.append((m, type(w).__name__, text, len([c for c in w.children() if isinstance(c, QWidget)])))
    rows.sort(reverse=True)
    return rows[:n]


def setting(widget=None):
    """-> 'style windows11, font Segoe UI 12 px, scale 1.0' - what the widgets are drawn with."""
    w = widget or QApplication.activeWindow() or QApplication.topLevelWidgets()[0]
    info = QFontInfo(w.font())
    return f"style {QApplication.style().objectName()}, font {info.family()} {info.pixelSize()} px, scale {QApplication.primaryScreen().devicePixelRatio()}"


def report(root, limit=0, n=6):
    """One line for a failure message: the setting, then the widgets that ask for the most width."""
    try:
        return setting(root) + "; widest: " + "; ".join(f"{m} {c} {t!r} ({k})" for m, c, t, k in widest(root, limit, n))
    except Exception as e:                                         # noqa: BLE001 - a report must never be the failure
        return f"(no report: {e})"
