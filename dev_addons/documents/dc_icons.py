"""
dc_icons.py - the small pictures on the Documents ribbon, drawn with QPainter so they stay crisp at any size.

    icon(key, px=24, enabled=True)  -> QIcon        keys: see DRAWERS
    pixmap(key, px=24, ratio=2)     -> QPixmap

The colours are the program's (ui_kit): ink for the strokes, blue for the part that carries the meaning.
"""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap

import ui_kit


def _pen(p, colour, w):
    pen = QPen(QColor(colour), w)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)


def _letter(p, s, text, bold=False, italic=False, underline=False, size=0.62, dx=0.0, dy=0.0, colour=None):
    f = QFont("Arial")
    f.setPixelSize(max(6, round(s * size)))
    f.setBold(bold)
    f.setItalic(italic)
    f.setUnderline(underline)
    p.setFont(f)
    p.setPen(QColor(colour or ui_kit.INK))
    p.drawText(QRectF(dx, dy, s, s), Qt.AlignmentFlag.AlignCenter, text)


def _lines(p, s, rows, x0, x1, widths=None, y0=0.22, y1=0.78):
    n = len(rows) if isinstance(rows, (list, tuple)) else rows
    for i in range(n):
        y = s * (y0 + (y1 - y0) * i / max(n - 1, 1))
        w = (widths[i] if widths else 1.0)
        p.drawLine(QPointF(s * x0, y), QPointF(s * (x0 + (x1 - x0) * w), y))


def _align(kind):
    def draw(p, s):
        _pen(p, ui_kit.INK, s * 0.07)
        widths = [1.0, 0.6, 1.0, 0.6, 1.0]
        for i, w in enumerate(widths):
            y = s * (0.2 + 0.15 * i)
            full = s * 0.64
            ww = full * w
            x = {"left": 0.18 * s, "right": 0.18 * s + full - ww, "center": 0.18 * s + (full - ww) / 2, "justify": 0.18 * s}[kind]
            if kind == "justify":
                ww = full
            p.drawLine(QPointF(x, y), QPointF(x + ww, y))
    return draw


def _list(ordered):
    def draw(p, s):
        _pen(p, ui_kit.INK, s * 0.07)
        for i in range(3):
            y = s * (0.27 + 0.23 * i)
            p.drawLine(QPointF(s * 0.42, y), QPointF(s * 0.86, y))
            if ordered:
                _letter(p, s, str(i + 1), size=0.26, dx=-s * 0.30, dy=y - s * 0.5, colour=ui_kit.ACCENT)
            else:
                p.setBrush(QColor(ui_kit.ACCENT))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(s * 0.24, y), s * 0.055, s * 0.055)
                _pen(p, ui_kit.INK, s * 0.07)
    return draw


def _indent(direction):
    def draw(p, s):
        _pen(p, ui_kit.INK, s * 0.07)
        for i in range(4):
            y = s * (0.2 + 0.2 * i)
            p.drawLine(QPointF(s * 0.5, y), QPointF(s * 0.84, y))
        _pen(p, ui_kit.ACCENT, s * 0.08)
        y = s * 0.5
        a, b = (s * 0.14, s * 0.38) if direction > 0 else (s * 0.38, s * 0.14)
        p.drawLine(QPointF(a, y), QPointF(b, y))
        p.drawLine(QPointF(b, y), QPointF(b - (s * 0.08 if direction > 0 else -s * 0.08), y - s * 0.08))
        p.drawLine(QPointF(b, y), QPointF(b - (s * 0.08 if direction > 0 else -s * 0.08), y + s * 0.08))
    return draw


def _table(extra=None):
    def draw(p, s):
        _pen(p, ui_kit.INK, s * 0.06)
        r = QRectF(s * 0.14, s * 0.2, s * 0.72, s * 0.6)
        p.drawRect(r)
        for i in (1, 2):
            p.drawLine(QPointF(r.left(), r.top() + r.height() * i / 3), QPointF(r.right(), r.top() + r.height() * i / 3))
        p.drawLine(QPointF(r.left() + r.width() / 2, r.top()), QPointF(r.left() + r.width() / 2, r.bottom()))
        p.fillRect(QRectF(r.left(), r.top(), r.width(), r.height() / 3), QColor(ui_kit.ACCENT).lighter(170))
        if extra:
            extra(p, s, r)
    return draw


def _plus(p, s, x, y):
    _pen(p, ui_kit.ACCENT, s * 0.09)
    p.drawLine(QPointF(x - s * 0.1, y), QPointF(x + s * 0.1, y))
    p.drawLine(QPointF(x, y - s * 0.1), QPointF(x, y + s * 0.1))


def _minus(p, s, x, y):
    _pen(p, ui_kit.BAD, s * 0.09)
    p.drawLine(QPointF(x - s * 0.1, y), QPointF(x + s * 0.1, y))


def _picture(p, s):
    _pen(p, ui_kit.INK, s * 0.06)
    r = QRectF(s * 0.14, s * 0.2, s * 0.72, s * 0.6)
    p.drawRect(r)
    p.setBrush(QColor(ui_kit.ACCENT))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QPointF(s * 0.34, s * 0.38), s * 0.06, s * 0.06)
    _pen(p, ui_kit.ACCENT, s * 0.07)
    p.drawPolyline([QPointF(s * 0.18, s * 0.74), QPointF(s * 0.42, s * 0.5), QPointF(s * 0.58, s * 0.64), QPointF(s * 0.68, s * 0.55), QPointF(s * 0.82, s * 0.74)])


def _page(p, s, fold=True):
    _pen(p, ui_kit.INK, s * 0.06)
    p.drawPolygon([QPointF(s * 0.22, s * 0.12), QPointF(s * 0.6, s * 0.12), QPointF(s * 0.8, s * 0.32), QPointF(s * 0.8, s * 0.88), QPointF(s * 0.22, s * 0.88)])
    if fold:
        p.drawPolyline([QPointF(s * 0.6, s * 0.12), QPointF(s * 0.6, s * 0.32), QPointF(s * 0.8, s * 0.32)])


def _pdf(p, s):
    _page(p, s)
    _letter(p, s, "PDF", bold=True, size=0.24, dy=s * 0.13, colour=ui_kit.BAD)


def _open(p, s):
    _pen(p, ui_kit.INK, s * 0.06)
    p.drawPolyline([QPointF(s * 0.12, s * 0.3), QPointF(s * 0.12, s * 0.8), QPointF(s * 0.76, s * 0.8), QPointF(s * 0.88, s * 0.46), QPointF(s * 0.3, s * 0.46), QPointF(s * 0.12, s * 0.8)])
    p.drawPolyline([QPointF(s * 0.12, s * 0.3), QPointF(s * 0.4, s * 0.3), QPointF(s * 0.46, s * 0.4), QPointF(s * 0.76, s * 0.4), QPointF(s * 0.76, s * 0.46)])


def _save(p, s):
    _pen(p, ui_kit.INK, s * 0.06)
    p.drawRect(QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68))
    p.drawRect(QRectF(s * 0.3, s * 0.16, s * 0.34, s * 0.22))
    p.drawRect(QRectF(s * 0.3, s * 0.52, s * 0.4, s * 0.32))


def _import(p, s):
    _page(p, s)
    _pen(p, ui_kit.ACCENT, s * 0.08)
    p.drawLine(QPointF(s * 0.5, s * 0.4), QPointF(s * 0.5, s * 0.74))
    p.drawPolyline([QPointF(s * 0.38, s * 0.62), QPointF(s * 0.5, s * 0.76), QPointF(s * 0.62, s * 0.62)])


def _undo(flip):
    def draw(p, s):
        _pen(p, ui_kit.INK, s * 0.08)
        sx = -1 if flip else 1
        c = s * 0.5
        def X(x):
            return c + sx * (x - 0.5) * s
        p.drawArc(QRectF(s * 0.26, s * 0.3, s * 0.52, s * 0.44), (30 if not flip else 150) * 16, (-250 if not flip else 250) * 16)
        _pen(p, ui_kit.ACCENT, s * 0.08)
        p.drawPolyline([QPointF(X(0.34), s * 0.2), QPointF(X(0.26), s * 0.36), QPointF(X(0.42), s * 0.4)])
    return draw


def _clip(kind):
    def draw(p, s):
        _pen(p, ui_kit.INK, s * 0.06)
        if kind == "paste":
            p.drawRect(QRectF(s * 0.2, s * 0.22, s * 0.6, s * 0.66))
            p.fillRect(QRectF(s * 0.36, s * 0.14, s * 0.28, s * 0.14), QColor(ui_kit.ACCENT))
            _pen(p, ui_kit.INK, s * 0.05)
            _lines(p, s, 3, 0.3, 0.7, y0=0.46, y1=0.74)
        elif kind == "copy":
            p.drawRect(QRectF(s * 0.14, s * 0.14, s * 0.46, s * 0.54))
            p.fillRect(QRectF(s * 0.4, s * 0.34, s * 0.46, s * 0.54), QColor("white"))
            p.drawRect(QRectF(s * 0.4, s * 0.34, s * 0.46, s * 0.54))
        else:
            _pen(p, ui_kit.ACCENT, s * 0.07)
            p.drawLine(QPointF(s * 0.3, s * 0.14), QPointF(s * 0.66, s * 0.62))
            p.drawLine(QPointF(s * 0.7, s * 0.14), QPointF(s * 0.34, s * 0.62))
            p.drawEllipse(QPointF(s * 0.3, s * 0.76), s * 0.1, s * 0.1)
            p.drawEllipse(QPointF(s * 0.7, s * 0.76), s * 0.1, s * 0.1)
    return draw


def _find(p, s):
    _pen(p, ui_kit.INK, s * 0.08)
    p.drawEllipse(QPointF(s * 0.44, s * 0.44), s * 0.22, s * 0.22)
    _pen(p, ui_kit.ACCENT, s * 0.1)
    p.drawLine(QPointF(s * 0.6, s * 0.6), QPointF(s * 0.84, s * 0.84))


def _nav(p, s):
    _pen(p, ui_kit.INK, s * 0.06)
    p.drawRect(QRectF(s * 0.14, s * 0.16, s * 0.72, s * 0.68))
    p.drawLine(QPointF(s * 0.38, s * 0.16), QPointF(s * 0.38, s * 0.84))
    _pen(p, ui_kit.ACCENT, s * 0.06)
    _lines(p, s, 3, 0.18, 0.34, y0=0.3, y1=0.62)


def _check(p, s):
    _pen(p, ui_kit.INK, s * 0.06)
    p.drawRect(QRectF(s * 0.14, s * 0.16, s * 0.72, s * 0.68))
    _pen(p, ui_kit.GOOD, s * 0.1)
    p.drawPolyline([QPointF(s * 0.3, s * 0.52), QPointF(s * 0.44, s * 0.66), QPointF(s * 0.7, s * 0.34)])


def _pagebreak(p, s):
    _pen(p, ui_kit.INK, s * 0.06)
    p.drawRect(QRectF(s * 0.22, s * 0.1, s * 0.56, s * 0.3))
    p.drawRect(QRectF(s * 0.22, s * 0.6, s * 0.56, s * 0.3))
    _pen(p, ui_kit.ACCENT, s * 0.07)
    pen = p.pen()
    pen.setStyle(Qt.PenStyle.DashLine)
    p.setPen(pen)
    p.drawLine(QPointF(s * 0.1, s * 0.5), QPointF(s * 0.9, s * 0.5))


def _color(p, s):
    _letter(p, s, "A", bold=True, size=0.62, dy=-s * 0.08)
    p.fillRect(QRectF(s * 0.2, s * 0.76, s * 0.6, s * 0.12), QColor(ui_kit.BAD))


def _highlight(p, s):
    p.fillRect(QRectF(s * 0.14, s * 0.3, s * 0.72, s * 0.4), QColor(ui_kit.WARN).lighter(190))
    _letter(p, s, "ab", bold=True, size=0.5)


def _claude(p, s):
    """A page with a door-shaped gap: the door Claude comes in by (a page with an arrow going in)."""
    _pen(p, ui_kit.INK, s * 0.06)
    p.drawRect(QRectF(s * 0.3, s * 0.14, s * 0.56, s * 0.72))
    _pen(p, ui_kit.ACCENT, s * 0.09)
    p.drawLine(QPointF(s * 0.08, s * 0.5), QPointF(s * 0.5, s * 0.5))
    p.drawPolyline([QPointF(s * 0.38, s * 0.36), QPointF(s * 0.52, s * 0.5), QPointF(s * 0.38, s * 0.64)])


def _linked(base):
    """An icon with the small blue dot that says "this follows another block" at its lower right."""
    def draw(p, s):
        base(p, s)
        _pen(p, ui_kit.ACCENT, max(1.2, s * 0.07))
        p.setBrush(QColor(ui_kit.ACCENT))
        p.drawEllipse(QPointF(s * 0.80, s * 0.80), s * 0.13, s * 0.13)
        p.setBrush(Qt.BrushStyle.NoBrush)
    return draw


DRAWERS = {
    "claude": _claude,
    "bold": lambda p, s: _letter(p, s, "B", bold=True),
    "italic": lambda p, s: _letter(p, s, "I", italic=True),
    "underline": lambda p, s: _letter(p, s, "U", underline=True),
    "sup": lambda p, s: (_letter(p, s, "x", size=0.5, dx=-s * 0.1, dy=s * 0.08), _letter(p, s, "2", size=0.32, dx=s * 0.22, dy=-s * 0.18, colour=ui_kit.ACCENT)),
    "sub": lambda p, s: (_letter(p, s, "x", size=0.5, dx=-s * 0.1, dy=-s * 0.04), _letter(p, s, "2", size=0.32, dx=s * 0.22, dy=s * 0.2, colour=ui_kit.ACCENT)),
    "highlight": _highlight, "color": _color,
    "bullets": _list(False), "numbers": _list(True), "indent": _indent(1), "outdent": _indent(-1),
    "left": _align("left"), "center": _align("center"), "right": _align("right"), "justify": _align("justify"),
    "table": _table(), "row_above": _table(lambda p, s, r: _plus(p, s, s * 0.5, r.top() - s * 0.02)), "row_below": _table(lambda p, s, r: _plus(p, s, s * 0.5, r.bottom() + s * 0.02)),
    "col_left": _table(lambda p, s, r: _plus(p, s, r.left() - s * 0.02, s * 0.5)), "col_right": _table(lambda p, s, r: _plus(p, s, r.right() + s * 0.02, s * 0.5)),
    "row_delete": _table(lambda p, s, r: _minus(p, s, s * 0.5, s * 0.5)), "col_delete": _table(lambda p, s, r: _minus(p, s, r.center().x(), r.bottom() + s * 0.02)),
    "merge": _table(lambda p, s, r: p.fillRect(QRectF(r.left() + 2, r.top() + r.height() / 3 + 2, r.width() - 4, r.height() / 3 - 4), QColor(ui_kit.ACCENT).lighter(190))),
    "split": _table(), "picture": _picture, "pagebreak": _pagebreak, "pdf": _pdf, "open": _open, "save": _save, "saveas": _save, "import": _import,
    "undo": _undo(False), "redo": _undo(True), "paste": _clip("paste"), "copy": _clip("copy"), "cut": _clip("cut"), "find": _find, "nav": _nav, "check": _check,
    "sheet_table": _linked(_table()), "sheet_chart": _linked(_picture), "links": _linked(_undo(True)),
}


def pixmap(key, px=24, ratio=2, enabled=True):
    pm = QPixmap(int(px * ratio), int(px * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if not enabled:
        p.setOpacity(0.35)
    DRAWERS[key](p, float(px))
    p.end()
    return pm


def icon(key, px=24):
    ic = QIcon()
    ic.addPixmap(pixmap(key, px), QIcon.Mode.Normal)
    ic.addPixmap(pixmap(key, px, enabled=False), QIcon.Mode.Disabled)
    return ic
