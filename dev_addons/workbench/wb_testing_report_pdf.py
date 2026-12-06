"""wb_testing_report_pdf.py - the LiDAR network report (wb_testing_report.build) as a PDF.  Letter pages, vector text and charts (Qt's QPdfWriter, as the Drawings add-on writes its sheets), the
pictures of the worst and best frames as images.  Nothing is worked out here: every number comes from `rep`.

    write_pdf(rep, path, pictures=None)      pictures: wb_testing_report_pdf.Pictures (or anything with .panels(i) -> {"camera", "heat", "signed"} arrays); None leaves the section out

Page order: the summary (the share within the tolerance, the numbers, what they say), what to work on next, the error by distance range, the charts, the error across the photo and along the
recording, the pictures, the box test, what the network file says about its training, and what the reader must know to trust the numbers (and how to repeat them).
"""
import math
import os

import numpy as np
from PyQt6.QtCore import QMarginsF, QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QImage, QLinearGradient, QPageLayout, QPageSize, QPainter, QPainterPath, QPdfWriter, QPen, QPolygonF

import wb_testing_report as wr

PAGE_W, PAGE_H, MARGIN = 612.0, 792.0, 54.0                     # Letter, in points
WIDTH = PAGE_W - 2 * MARGIN
DPI = 600
INK, MUTED, NAVY, TEAL, BLUE, SAND, ORANGE = "#1f2a3c", "#5a6577", "#10204d", "#0e9488", "#2d60c4", "#dabe8f", "#e0702f"
GRID, PANEL, RULE, FAINT = "#e1e5ec", "#f3f5f8", "#c9d0db", "#9aa5b8"
PICS_WORST, PICS_BEST = 5, 3
MAX_CLASSES = 7                                                  # the box test is shown by class for this many classes (the ones with most boxes)
FAMILIES = ["Segoe UI", "Inter", "Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"]
SCALE = DPI / 72.0


def qcolor(c, alpha=1.0):
    q = QColor(c)
    q.setAlphaF(alpha)
    return q


def lerp(a, b, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def qimage(arr):
    arr = np.ascontiguousarray(arr, np.uint8)
    h, w = arr.shape[:2]
    return QImage(arr.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


# ------------------------------------------------------------------------------------------------------------------ the pictures of a frame
class Pictures:
    """The three panels of a picture: the photo with its LiDAR dots (teal within the tolerance, orange outside it), the network's depth map, and the signed error of each dot on a dark ground
    (blue: the network says nearer than the LiDAR, orange: farther; grey: about right)."""

    WIDTH_PX = 480

    def __init__(self, session, maps, dt, tol):
        self.session, self.maps, self.dt, self.tol = session, maps, dt, float(tol)

    def panels(self, i):
        """{"camera", "heat", "signed"} (each an (h, w, 3) uint8 array of the same size) for picture `i` (from 0), or None when it cannot be made."""
        from PIL import Image
        import wb_testing_lidar as wtl
        _ld, lv, _le, _tc = wtl._t()
        f = self.dt.frames[i] if 0 <= i < len(self.dt.frames) else None
        size = self.dt.sizes[i] if 0 <= i < len(self.dt.sizes) else None
        if f is None or size is None:
            return None
        W, H = size
        w = min(self.WIDTH_PX, W)
        h = max(1, int(round(H * w / W)))
        try:
            with Image.open(self.session.frames[i].image) as im:
                cam = np.asarray(im.convert("RGB").resize((w, h), Image.BILINEAR))
        except (OSError, ValueError, IndexError):
            cam = np.full((h, w, 3), (35, 39, 46), np.uint8)
        zc, pc, rel, _err = self.dt._errors(f)
        sgn = (pc - zc) / zc
        x = np.clip((f[2].astype(np.float64) * w / W).astype(int), 0, w - 1)
        y = np.clip((f[3].astype(np.float64) * h / H).astype(int), 0, h - 1)
        good = rel <= self.tol + 1e-9

        def dots(base, colours):
            out = base.copy()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    out[np.clip(y + dy, 0, h - 1), np.clip(x + dx, 0, w - 1)] = colours
            return out
        teal, orange = np.array(rgb(TEAL), np.uint8), np.array(rgb(ORANGE), np.uint8)
        camera = dots((cam * 0.75).astype(np.uint8), np.where(good[:, None], teal, orange))
        m = self.maps.get(i) if self.maps is not None else None
        if m is not None:
            heat = lv.colorize(m, self.maps.range_m)
            heat = np.asarray(Image.fromarray(np.ascontiguousarray(heat, np.uint8)).resize((w, h), Image.BILINEAR))
        else:
            heat = np.full((h, w, 3), (128, 138, 156), np.uint8)
        t = np.clip(sgn / 0.5, -1.0, 1.0)
        grey = np.array((205, 210, 218), float)
        target = np.where(t[:, None] < 0, np.array(rgb(BLUE), float), np.array(rgb(ORANGE), float))
        cols = (grey + (target - grey) * np.abs(t)[:, None]).astype(np.uint8)
        signed = dots(np.full((h, w, 3), (35, 39, 46), np.uint8), cols)
        return {"camera": camera, "heat": heat, "signed": signed}


class Ready:
    """The panels of the pictures the report shows, made beforehand (they need only numpy and Pillow, so a worker thread can make them while the window's thread draws the page)."""

    def __init__(self, panels=None):
        self.d = dict(panels or {})

    def panels(self, i):
        return self.d.get(i)


def prepare_pictures(rep, pictures):
    """A Ready with the panels of the pictures the report will show (the worst and the best), made with `pictures` (a Pictures).  None when there is nothing to show."""
    if pictures is None or rep.get("empty"):
        return None
    out = {}
    for w in rep["worst"][:PICS_WORST] + rep["best"][:PICS_BEST]:
        i = w["frame"] - 1
        if i not in out:
            made = pictures.panels(i)
            if made:
                out[i] = made
    return Ready(out) if out else None


# ------------------------------------------------------------------------------------------------------------------ the page
class Doc:
    def __init__(self, path, title, header_text):
        self.path = path
        self.header_text = header_text
        self.writer = QPdfWriter(path)
        self.writer.setResolution(DPI)
        self.writer.setCreator("OpenPara Model testing")
        self.writer.setTitle(title)
        self.writer.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.Letter), QPageLayout.Orientation.Portrait, QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter))
        self.p = QPainter()
        if not self.p.begin(self.writer):
            raise OSError(f"{path} could not be written.")
        self.p.scale(SCALE, SCALE)
        self.p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        self.page = 1
        self.y = MARGIN
        self.pages_with_header = False
        self.chrome()

    # ---- fonts and text
    @staticmethod
    def font(size, bold=False, italic=False):
        f = QFont()
        f.setFamilies(FAMILIES)
        f.setPointSizeF(size / SCALE)                                   # (the painter is scaled: one unit of a page is one point)
        f.setBold(bold)
        f.setItalic(italic)
        return f

    def text_h(self, text, w, size=9.5, bold=False):
        self.p.setFont(self.font(size, bold))
        return self.p.boundingRect(QRectF(0, 0, w, 100000), int(Qt.TextFlag.TextWordWrap), text).height()

    def draw_text(self, text, x, y, w, size=9.5, bold=False, color=INK, align=Qt.AlignmentFlag.AlignLeft, italic=False, h=None):
        self.p.setFont(self.font(size, bold, italic))
        self.p.setPen(qcolor(color))
        height = h if h is not None else self.text_h(text, w, size, bold)
        self.p.drawText(QRectF(x, y, w, height + 2), int(Qt.TextFlag.TextWordWrap | align | Qt.AlignmentFlag.AlignTop), text)
        return height

    # ---- pages
    def chrome(self):
        p = self.p
        p.setPen(QPen(qcolor(RULE), 0.5))
        p.drawLine(QPointF(MARGIN, PAGE_H - MARGIN + 8), QPointF(PAGE_W - MARGIN, PAGE_H - MARGIN + 8))
        self.draw_text("OpenPara  ·  Model testing  ·  LiDAR network report", MARGIN, PAGE_H - MARGIN + 12, WIDTH * 0.7, 7.5, color=MUTED, h=10)
        self.draw_text(f"page {self.page}", PAGE_W - MARGIN - 80, PAGE_H - MARGIN + 12, 80, 7.5, color=MUTED, align=Qt.AlignmentFlag.AlignRight, h=10)
        if self.page > 1:
            self.draw_text(self.header_text, MARGIN, MARGIN - 30, WIDTH, 7.5, color=MUTED, h=10)
            p.setPen(QPen(qcolor(RULE), 0.5))
            p.drawLine(QPointF(MARGIN, MARGIN - 17), QPointF(PAGE_W - MARGIN, MARGIN - 17))

    def new_page(self):
        self.writer.newPage()
        self.page += 1
        self.y = MARGIN
        self.chrome()

    def need(self, h):
        """Room for `h` more points on this page, or a new page."""
        if self.y + h > PAGE_H - MARGIN:
            self.new_page()

    def gap(self, h):
        self.y += h

    # ---- blocks
    def title(self, text, sub):
        self.y += self.draw_text(text, MARGIN, self.y, WIDTH, 24, bold=True, color=NAVY) + 4
        self.y += self.draw_text(sub, MARGIN, self.y, WIDTH, 9.5, color=MUTED) + 10

    def heading(self, text, level=1, keep=0.0):
        """keep: the room (pt) the heading and what follows it (a table) should have together: they go to the next page rather than part."""
        size = 14 if level == 1 else 10.5
        h = self.text_h(text, WIDTH, size, True)
        self.need(max(h + (30 if level == 1 else 22), keep))
        self.y += 10 if level == 1 else 6
        self.y += self.draw_text(text, MARGIN, self.y, WIDTH, size, bold=True, color=NAVY) + 2
        if level == 1:
            self.p.setPen(QPen(qcolor(TEAL), 1.2))
            self.p.drawLine(QPointF(MARGIN, self.y), QPointF(MARGIN + 36, self.y))
            self.y += 7
        else:
            self.y += 2

    def para(self, text, size=9.5, color=INK, gap=5, italic=False, x=MARGIN, w=WIDTH):
        h = self.text_h(text, w, size)
        self.need(h + gap)
        self.draw_text(text, x, self.y, w, size, color=color, italic=italic, h=h)
        self.y += h + gap

    def bullets(self, items, size=9.5, gap=3.5):
        for t in items:
            h = self.text_h(t, WIDTH - 14, size)
            self.need(h + gap)
            self.p.setPen(Qt.PenStyle.NoPen)
            self.p.setBrush(qcolor(TEAL))
            self.p.drawRect(QRectF(MARGIN + 1, self.y + size * 0.42, 4, 4))
            self.draw_text(t, MARGIN + 14, self.y, WIDTH - 14, size, h=h)
            self.y += h + gap

    def table(self, headers, rows, widths, align=None, size=8, flags=None, note=""):
        """headers: [str]; rows: [[str, ...]]; widths: relative widths; align: 'l', 'r' or 'c' per column; flags: {row index: color of its text} (a row to draw in another colour)."""
        total = float(sum(widths))
        ws = [WIDTH * w / total for w in widths]
        align = align or ["l"] + ["r"] * (len(headers) - 1)
        flags = flags or {}
        amap = {"l": Qt.AlignmentFlag.AlignLeft, "r": Qt.AlignmentFlag.AlignRight, "c": Qt.AlignmentFlag.AlignHCenter}
        pad = 4.0

        def row_h(cells, bold):
            return max(self.text_h(str(c), w - 2 * pad, size, bold) for c, w in zip(cells, ws)) + 5

        show_head = any(str(c) for c in headers)

        def head():
            if not show_head:
                return
            h = row_h(headers, True)
            x = MARGIN
            for c, w, al in zip(headers, ws, align):
                self.draw_text(str(c), x + pad, self.y + 2.5, w - 2 * pad, size, bold=True, color=NAVY, align=amap[al], h=h - 5)
                x += w
            self.y += h
            self.p.setPen(QPen(qcolor(NAVY), 0.8))
            self.p.drawLine(QPointF(MARGIN, self.y), QPointF(MARGIN + WIDTH, self.y))
        self.need((row_h(headers, True) if show_head else 0) + (row_h(rows[0], False) if rows else 0) + 6)
        head()
        for k, r in enumerate(rows):
            h = row_h(r, False)
            if self.y + h > PAGE_H - MARGIN:
                self.new_page()
                head()
            if k % 2 == 1:
                self.p.setPen(Qt.PenStyle.NoPen)
                self.p.setBrush(qcolor(PANEL))
                self.p.drawRect(QRectF(MARGIN, self.y, WIDTH, h))
            x = MARGIN
            for c, w, al in zip(r, ws, align):
                self.draw_text(str(c), x + pad, self.y + 2.5, w - 2 * pad, size, color=flags.get(k, INK), align=amap[al], h=h - 5)
                x += w
            self.y += h
        self.p.setPen(QPen(qcolor(RULE), 0.5))
        self.p.drawLine(QPointF(MARGIN, self.y), QPointF(MARGIN + WIDTH, self.y))
        self.y += 4
        if note:
            self.para(note, 7.5, MUTED, gap=6)
        else:
            self.y += 4

    def figure_row(self, draws, height, titles=None, gap=14):
        """Charts side by side: draws = [fn(painter, QRectF)]; each in an equal share of the width, `height` high, under its title (which wraps)."""
        n = len(draws)
        w = (WIDTH - gap * (n - 1)) / n
        th = max([self.text_h(t, w, 8.5, True) for t in (titles or []) if t] or [0.0])
        self.need(th + height + 14)
        top = self.y
        for k, fn in enumerate(draws):
            x = MARGIN + k * (w + gap)
            if titles and titles[k]:
                self.draw_text(titles[k], x, top, w, 8.5, bold=True, color=NAVY)
            self.p.save()
            fn(self.p, QRectF(x, top + th + 4, w, height))
            self.p.restore()
        self.y = top + th + 4 + height + 8

    def close(self):
        self.p.end()


# ------------------------------------------------------------------------------------------------------------------ charts
class Axes:
    """A plot area in a QRectF with the axes drawn: x and y are mapped linearly or logarithmically."""

    def __init__(self, p, rect, xlim, ylim, xlog=False, ylog=False, left=34, bottom=26, top=6, right=8):
        self.p = p
        self.r = QRectF(rect.left() + left, rect.top() + top, rect.width() - left - right, rect.height() - bottom - top)
        self.xlim, self.ylim, self.xlog, self.ylog = xlim, ylim, xlog, ylog

    def sx(self, x):
        a, b = self.xlim
        t = (math.log(max(x, 1e-12)) - math.log(a)) / (math.log(b) - math.log(a)) if self.xlog else (x - a) / (b - a)
        return self.r.left() + t * self.r.width()

    def sy(self, y):
        a, b = self.ylim
        t = (math.log(max(y, 1e-12)) - math.log(a)) / (math.log(b) - math.log(a)) if self.ylog else (y - a) / (b - a)
        return self.r.bottom() - t * self.r.height()

    def clip_on(self):
        self.p.setClipRect(self.r.adjusted(-1, -1, 1, 1))

    def clip_off(self):
        self.p.setClipping(False)

    def frame(self, xticks, yticks, xlabel="", ylabel="", grid=True):
        p = self.p
        for v, lab in yticks:
            y = self.sy(v)
            if grid:
                p.setPen(QPen(qcolor(GRID), 0.5))
                p.drawLine(QPointF(self.r.left(), y), QPointF(self.r.right(), y))
            p.setPen(qcolor(MUTED))
            p.setFont(Doc.font(7))
            p.drawText(QRectF(self.r.left() - 32, y - 6, 28, 12), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), lab)
        for v, lab in xticks:
            x = self.sx(v)
            if grid:
                p.setPen(QPen(qcolor(GRID), 0.5))
                p.drawLine(QPointF(x, self.r.top()), QPointF(x, self.r.bottom()))
            p.setPen(qcolor(MUTED))
            p.setFont(Doc.font(7))
            p.drawText(QRectF(x - 20, self.r.bottom() + 3, 40, 10), int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop), lab)
        p.setPen(QPen(qcolor(FAINT), 0.7))
        p.drawLine(QPointF(self.r.left(), self.r.bottom()), QPointF(self.r.right(), self.r.bottom()))
        p.drawLine(QPointF(self.r.left(), self.r.top()), QPointF(self.r.left(), self.r.bottom()))
        p.setFont(Doc.font(7.5))
        p.setPen(qcolor(INK))
        if xlabel:
            p.drawText(QRectF(self.r.left(), self.r.bottom() + 13, self.r.width(), 11), int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop), xlabel)
        if ylabel:
            p.save()
            p.translate(self.r.left() - 26, self.r.center().y())
            p.rotate(-90)
            p.drawText(QRectF(-self.r.height() / 2, -9, self.r.height(), 10), int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop), ylabel)
            p.restore()

    def line(self, xs, ys, color=TEAL, width=1.4, dash=False, alpha=1.0):
        pen = QPen(qcolor(color, alpha), width)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        if dash:
            pen.setStyle(Qt.PenStyle.DashLine)
        self.p.setPen(pen)
        self.p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        first = True
        for x, y in zip(xs, ys):
            if x is None or y is None:
                first = True
                continue
            pt = QPointF(self.sx(x), self.sy(y))
            if first:
                path.moveTo(pt)
                first = False
            else:
                path.lineTo(pt)
        self.p.drawPath(path)

    def band(self, xs, lo, hi, color, alpha):
        pts = [(x, a, b) for x, a, b in zip(xs, lo, hi) if x is not None and a is not None and b is not None]
        if len(pts) < 2:
            return
        poly = QPolygonF([QPointF(self.sx(x), self.sy(b)) for x, a, b in pts] + [QPointF(self.sx(x), self.sy(a)) for x, a, b in reversed(pts)])
        self.p.setPen(Qt.PenStyle.NoPen)
        self.p.setBrush(qcolor(color, alpha))
        self.p.drawPolygon(poly)

    def dot(self, x, y, color, r=2.6, ring=True):
        self.p.setPen(QPen(qcolor("#ffffff"), 0.8) if ring else Qt.PenStyle.NoPen)
        self.p.setBrush(qcolor(color))
        self.p.drawEllipse(QPointF(self.sx(x), self.sy(y)), r, r)


def pct0(v):
    return f"{100 * v:.0f}%"


def nice_ticks(hi, n=5):
    """Round tick values from 0 up to about `hi`."""
    raw = hi / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw), default=raw)
    out, v = [], 0.0
    while v <= hi + 1e-9:
        out.append(v)
        v += step
    return out


def text_note(p, rect, text, color=MUTED, size=8):
    p.setFont(Doc.font(size))
    p.setPen(qcolor(color))
    p.drawText(rect, int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), text)


def chart_error_by_range(rep):
    rows = [r for r in rep["ranges"] if r["n"]]

    def draw(p, rect):
        if not rows:
            return text_note(p, rect, "no dots")
        top = max(max(r["p90_rel"] for r in rows), rep["tol"]) * 1.1
        ax = Axes(p, rect, (0, len(rows)), (0, top), left=32, bottom=34)
        ticks = [(v, pct0(v)) for v in nice_ticks(top)]
        ax.frame([], ticks, "", "error (share of distance)")
        slot = ax.r.width() / len(rows)
        for k, r in enumerate(rows):
            cx = ax.r.left() + (k + 0.5) * slot
            bw = slot * 0.5
            p.setPen(QPen(qcolor(TEAL), 0.8) if r["low"] else Qt.PenStyle.NoPen)
            p.setBrush(qcolor("#ffffff") if r["low"] else qcolor(TEAL))
            p.drawRect(QRectF(cx - bw / 2, ax.sy(r["median_rel"]), bw, ax.sy(0) - ax.sy(r["median_rel"])))
            p.setPen(QPen(qcolor(NAVY), 1.2))
            p.drawLine(QPointF(cx - bw / 2, ax.sy(r["p90_rel"])), QPointF(cx + bw / 2, ax.sy(r["p90_rel"])))
            p.drawLine(QPointF(cx, ax.sy(r["median_rel"])), QPointF(cx, ax.sy(r["p90_rel"])))
            p.setFont(Doc.font(6.5))
            p.setPen(qcolor(MUTED))
            p.drawText(QRectF(cx - slot / 2, ax.r.bottom() + 3, slot, 20), int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap),
                       r["name"].replace(" or more", "+") + f"\n{r['n']:,}")
        y = ax.sy(rep["tol"])
        p.setPen(QPen(qcolor(ORANGE), 0.8, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(ax.r.left(), y), QPointF(ax.r.right(), y))
    return draw


def chart_within_by_range(rep):
    rows = [r for r in rep["ranges"] if r["n"]]

    def draw(p, rect):
        if not rows:
            return text_note(p, rect, "no dots")
        ax = Axes(p, rect, (0, len(rows)), (0, 1), left=32, bottom=34)
        ax.frame([], [(v, pct0(v)) for v in (0, 0.25, 0.5, 0.75, 1.0)], "", f"share within ±{wr.tol_text(rep['tol'])}")
        slot = ax.r.width() / len(rows)
        for k, r in enumerate(rows):
            cx = ax.r.left() + (k + 0.5) * slot
            bw = slot * 0.5
            p.setPen(QPen(qcolor(BLUE), 0.8) if r["low"] else Qt.PenStyle.NoPen)
            p.setBrush(qcolor("#ffffff") if r["low"] else qcolor(BLUE))
            p.drawRect(QRectF(cx - bw / 2, ax.sy(r["within"]), bw, ax.sy(0) - ax.sy(r["within"])))
            ci = (r.get("ci") or {}).get("within")
            if ci:
                p.setPen(QPen(qcolor(NAVY), 1.0))
                p.drawLine(QPointF(cx, ax.sy(ci[0])), QPointF(cx, ax.sy(ci[1])))
                for v in ci:
                    p.drawLine(QPointF(cx - 3, ax.sy(v)), QPointF(cx + 3, ax.sy(v)))
            p.setFont(Doc.font(6.5))
            p.setPen(qcolor(MUTED))
            p.drawText(QRectF(cx - slot / 2, ax.r.bottom() + 3, slot, 20), int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap),
                       r["name"].replace(" or more", "+") + f"\n{r['pictures']} pic.")
    return draw


def chart_density(rep):
    d = rep["density"]

    def draw(p, rect):
        edges, counts = d["edges"], d["counts"]
        hi = edges[-1]
        ax = Axes(p, rect, (edges[0], hi), (edges[0], hi), left=34, bottom=30)
        ticks = [(v, f"{v:g}") for v in nice_ticks(hi)]
        ax.frame(ticks, ticks, "LiDAR distance of the dot (m)", "network answer (m)", grid=False)
        top = float(counts.max()) or 1.0
        ramp = [rgb("#ffffff"), rgb("#9fd6cf"), rgb(TEAL), rgb(BLUE), rgb(NAVY)]
        p.setPen(Qt.PenStyle.NoPen)
        for r in range(counts.shape[0]):
            for c in range(counts.shape[1]):
                n = counts[r, c]
                if not n:
                    continue
                t = math.log1p(n) / math.log1p(top) * (len(ramp) - 1)
                k = min(int(t), len(ramp) - 2)
                p.setBrush(QColor(*lerp(ramp[k], ramp[k + 1], t - k)))
                x0, x1, y0, y1 = ax.sx(edges[c]), ax.sx(edges[c + 1]), ax.sy(edges[r + 1]), ax.sy(edges[r])
                p.drawRect(QRectF(x0, y0, x1 - x0 + 0.3, y1 - y0 + 0.3))
        xs = [edges[0], hi]
        ax.line(xs, xs, ORANGE, 1.0)
        ax.clip_on()
        tol = rep["tol"]
        ax.line(xs, [x * (1 + tol) for x in xs], ORANGE, 0.7, dash=True)
        ax.line(xs, [x * (1 - tol) for x in xs], ORANGE, 0.7, dash=True)
        ax.clip_off()
    return draw


def chart_curve(rep):
    c = rep["curve"]

    def draw(p, rect):
        ax = Axes(p, rect, (0.01, 1.0), (0, 1), xlog=True, left=34, bottom=30)
        ax.frame([(v, f"{100 * v:g}%") for v in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0)], [(v, pct0(v)) for v in (0, 0.25, 0.5, 0.75, 1.0)], "tolerance (share of the distance)", "share of dots within it")
        ax.line(c["tol"], c["within"], TEAL, 1.8)
        for t in (0.05, 0.10, 0.20):
            w = wr_value_at(c, t)
            ax.dot(t, w, NAVY, 2.2)
            p.setFont(Doc.font(6.5))
            p.setPen(qcolor(NAVY))
            p.drawText(QRectF(ax.sx(t) + 3, ax.sy(w) + 1, 40, 9), int(Qt.AlignmentFlag.AlignLeft), pct0(w))
        x = ax.sx(rep["tol"])
        p.setPen(QPen(qcolor(ORANGE), 0.8, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(x, ax.r.top()), QPointF(x, ax.r.bottom()))
    return draw


def wr_value_at(curve, t):
    return float(np.interp(math.log(t), np.log(curve["tol"]), curve["within"]))


def chart_bias(rep):
    f = rep["fine"]
    edges = f["edges"]
    mids = [math.sqrt(a * b) for a, b in zip(edges[:-1], edges[1:])]

    def draw(p, rect):
        ax = Axes(p, rect, (edges[0], edges[-1]), (-0.6, 0.6), xlog=True, left=34, bottom=30)
        ticks = [v for v in (1, 2, 5, 10, 20, 50, 100, 200) if edges[0] <= v <= edges[-1]]
        ax.frame([(v, f"{v:g}") for v in ticks], [(v, f"{100 * v:+.0f}%" if v else "0") for v in (-0.5, -0.25, 0, 0.25, 0.5)], "LiDAR distance of the dot (m)", "network minus LiDAR (share)")
        ax.clip_on()
        ax.band(mids, f["q10"], f["q90"], TEAL, 0.14)
        ax.band(mids, f["q25"], f["q75"], TEAL, 0.28)
        ax.line([edges[0], edges[-1]], [0, 0], FAINT, 0.8)
        ax.line(mids, f["median"], NAVY, 1.6)
        ax.clip_off()
        p.setFont(Doc.font(6.5))
        p.setPen(qcolor(MUTED))
        p.drawText(QRectF(ax.r.left() + 4, ax.r.top() + 1, ax.r.width(), 9), int(Qt.AlignmentFlag.AlignLeft), "above 0: the network says farther")
        p.drawText(QRectF(ax.r.left() + 4, ax.r.bottom() - 10, ax.r.width(), 9), int(Qt.AlignmentFlag.AlignLeft), "below 0: nearer.  Bands: middle half and 80 %")
    return draw


def chart_histogram(rep):
    h = rep["histogram"]

    def draw(p, rect):
        counts = np.asarray(h["counts"], float)
        share = counts / max(counts.sum(), 1.0)
        top = share.max() * 1.1 if share.size else 1.0
        ax = Axes(p, rect, (-1, 1), (0, top), left=34, bottom=30)
        ax.frame([(v, f"{100 * v:+.0f}%" if v else "0") for v in (-1, -0.5, 0, 0.5, 1)], [(v, pct0(v)) for v in nice_ticks(top, 4)], "network minus LiDAR, as a share of the distance", "share of dots")
        edges = h["edges"]
        p.setPen(Qt.PenStyle.NoPen)
        for k, s in enumerate(share):
            mid = (edges[k] + edges[k + 1]) / 2
            p.setBrush(qcolor(TEAL if abs(mid) <= rep["tol"] else ORANGE))
            p.drawRect(QRectF(ax.sx(edges[k]) + 0.3, ax.sy(s), ax.sx(edges[k + 1]) - ax.sx(edges[k]) - 0.6, ax.sy(0) - ax.sy(s)))
        if h["beyond"] > 0.005:
            p.setFont(Doc.font(6.5))
            p.setPen(qcolor(MUTED))
            p.drawText(QRectF(ax.r.left() + 4, ax.r.top() + 1, ax.r.width() - 8, 9), int(Qt.AlignmentFlag.AlignRight), f"{pct0(h['beyond'])} lie beyond ±100% (in the end cells)")
    return draw


def chart_position(rep):
    pos = rep["position"]

    def draw(p, rect):
        nx, ny = pos["nx"], pos["ny"]
        cw, ch = rect.width() / nx, min(rect.height() / ny, rect.width() / nx * 0.75)
        vals = [v for row in pos["median_rel"] for v in row if v is not None]
        if not vals:
            return text_note(p, rect, "too few dots to say where in the picture")
        lo, hi = min(vals), max(vals)
        stops = [rgb("#e8f4f2"), rgb(TEAL), rgb(BLUE), rgb(NAVY)]
        for r in range(ny):
            for c in range(nx):
                v = pos["median_rel"][r][c]
                cell = QRectF(rect.left() + c * cw, rect.top() + r * ch, cw - 1.5, ch - 1.5)
                if v is None:
                    p.setPen(QPen(qcolor(RULE), 0.5, Qt.PenStyle.DashLine))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRect(cell)
                    continue
                t = 0.0 if hi == lo else (v - lo) / (hi - lo) * (len(stops) - 1)
                k = min(int(t), len(stops) - 2)
                col = lerp(stops[k], stops[k + 1], t - k)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(*col))
                p.drawRect(cell)
                p.setFont(Doc.font(7, bold=True))
                p.setPen(QColor(255, 255, 255) if sum(col) < 450 else QColor(INK))
                p.drawText(cell, int(Qt.AlignmentFlag.AlignCenter), f"{100 * v:.0f}%")
        p.setFont(Doc.font(6.5))
        p.setPen(qcolor(MUTED))
        p.drawText(QRectF(rect.left(), rect.top() + ny * ch + 2, rect.width(), 20), int(Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap),
                   "Median error of the dots in each part of the photo (top of the photo at the top). Empty: fewer than 100 dots.")
    return draw


def chart_series(rep):
    rows = rep["series"]

    def draw(p, rect):
        if len(rows) < 2:
            return text_note(p, rect, "too few pictures")
        xs = [r["frame"] for r in rows]
        ys = [r["within"] for r in rows]
        ax = Axes(p, rect, (min(xs), max(xs)), (0, 1), left=34, bottom=30)
        ax.frame([(v, f"{v:g}") for v in nice_ticks(max(xs), 6) if v >= min(xs)], [(v, pct0(v)) for v in (0, 0.25, 0.5, 0.75, 1.0)], "picture number along the recording", f"share within ±{wr.tol_text(rep['tol'])}")
        ax.clip_on()
        for x, y in zip(xs, ys):
            ax.dot(x, y, FAINT, 1.4, ring=False)
        k = max(1, min(9, len(ys) // 5)) | 1
        half = k // 2
        sm = [float(np.median(ys[max(0, i - half):i + half + 1])) for i in range(len(ys))]
        ax.line(xs, sm, TEAL, 1.6)
        for w in rep["worst"][:3]:
            ax.dot(w["frame"], w["within"], ORANGE, 2.8)
        ax.clip_off()
    return draw


def chart_box_runs(runs, highlight=None):
    rows = [r for r in runs if r["n"]]

    def draw(p, rect):
        if not rows:
            return text_note(p, rect, "no boxes judged")
        n = len(rows)
        row_h = min(26.0, rect.height() / n)
        label_w = rect.width() * 0.42
        for k, r in enumerate(rows):
            y = rect.top() + k * row_h
            p.setFont(Doc.font(7))
            p.setPen(qcolor(INK))
            p.drawText(QRectF(rect.left(), y, label_w - 4, row_h), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap), r["name"])
            x0, w = rect.left() + label_w, rect.width() - label_w - 30
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qcolor(PANEL))
            p.drawRect(QRectF(x0, y + row_h * 0.22, w, row_h * 0.56))
            p.setBrush(qcolor(TEAL if r["name"] == highlight else BLUE))
            p.drawRect(QRectF(x0, y + row_h * 0.22, w * r["pass"], row_h * 0.56))
            if r["ci"]:
                p.setPen(QPen(qcolor(NAVY), 1.0))
                yy = y + row_h / 2
                p.drawLine(QPointF(x0 + w * r["ci"][0], yy), QPointF(x0 + w * r["ci"][1], yy))
                for v in r["ci"]:
                    p.drawLine(QPointF(x0 + w * v, yy - 3), QPointF(x0 + w * v, yy + 3))
            p.setFont(Doc.font(7, bold=True))
            p.setPen(qcolor(INK))
            p.drawText(QRectF(x0 + w + 3, y, 28, row_h), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), pct0(r["pass"]))
    return draw


# ------------------------------------------------------------------------------------------------------------------ the sections
def tiles(doc, rep):
    o, tol = rep["overall"], rep["tol"]
    lean = "" if abs(o["bias_median_rel"]) < 0.005 else f" ({wr._direction(o['bias_median_rel'])})"
    items = [("Median error", wr.pct(o["median_rel"]), "of the distance"), ("Mean error", f"{o['mae_m']:.2f} m", f"AbsRel {wr.pct(o['absrel'])}"),
             ("RMSE", f"{o['rmse_m']:.2f} m", f"log RMSE {o['rmse_log']:.3f}"), ("Bias (median)", f"{100 * o['bias_median_rel']:+.1f} %", "network minus LiDAR" + lean),
             ("90th percentile", wr.pct(o["p90_rel"], 0), "9 dots in 10 are better"), ("95th percentile", wr.pct(o["p95_rel"], 0), "19 dots in 20 are better"),
             ("Within ×1.25", wr.pct(o["d1"], 0), "answer within 1/1.25 to 1.25 times"), ("Within ×1.25²", wr.pct(o["d2"], 0), "and 1.25³: " + wr.pct(o["d3"], 0))]
    cols, gap, h = 4, 8.0, 50.0
    w = (WIDTH - gap * (cols - 1)) / cols
    doc.need(2 * h + gap + 6)
    p = doc.p
    for k, (label, value, hint) in enumerate(items):
        x = MARGIN + (k % cols) * (w + gap)
        y = doc.y + (k // cols) * (h + gap)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor(PANEL))
        p.drawRoundedRect(QRectF(x, y, w, h), 3, 3)
        doc.draw_text(label, x + 7, y + 5, w - 12, 7.5, color=MUTED, h=10)
        doc.draw_text(value, x + 7, y + 16, w - 12, 15, bold=True, color=NAVY, h=18)
        doc.draw_text(hint, x + 7, y + 36, w - 12, 6.5, color=MUTED, h=9)
    doc.y += 2 * h + gap + 8


def headline(doc, rep):
    o = rep["overall"]
    doc.need(70)
    p = doc.p
    top = doc.y
    big = f"{100 * o['within']:.0f} %"
    doc.draw_text(big, MARGIN, top - 4, 150, 46, bold=True, color=TEAL, h=54)
    ci = (o.get("ci") or {}).get("within")
    line = f"of {o['n']:,} LiDAR dots are within ±{wr.tol_text(rep['tol'])} of the distance the dot says"
    sub = f"{wr.pct(ci[0], 0)} to {wr.pct(ci[1], 0)} (95 % interval)" if ci else "no interval (too few pictures)"
    x = MARGIN + 140
    doc.draw_text(line, x, top + 6, WIDTH - 140, 11, bold=True, color=INK, h=28)
    doc.draw_text(sub + f"  ·  {rep['pictures_with_dots']} of {rep['pictures']} pictures had dots  ·  range {rep['range_m']:g} m", x, top + 34, WIDTH - 140, 8.5, color=MUTED, h=12)
    doc.y = top + 56


def summary_pages(doc, rep):
    doc.title("LiDAR network report", f"{rep['network'] or 'LiDAR network'}  on  {rep['session']}  ·  {rep['made']}")
    if rep["empty"]:
        doc.heading("Nothing to report")
        doc.para("There are no LiDAR dots to compare with: the session has no depth pictures, or the network gave no maps for them.")
        return
    headline(doc, rep)
    tiles(doc, rep)
    doc.heading("What the numbers say")
    doc.bullets(rep["findings"])
    doc.heading("What to work on next")
    doc.bullets(rep["next_steps"])


def range_section(doc, rep):
    doc.need(340)                                                       # (the heading, its words, the charts and the table start together)
    doc.heading("The error by distance")
    doc.para(f"Dots are grouped by the distance the LiDAR gives. Hollow bars are ranges with fewer than {wr.LOW_DOTS} dots or dots in fewer than {wr.LOW_PICS} pictures: too little to trust. "
             "The dark tick on each left bar is the 90th percentile; the whiskers on the right are the 95 % interval.", 8.5, MUTED)
    doc.figure_row([chart_error_by_range(rep), chart_within_by_range(rep)], 150, [f"Median error (bar) and 90th percentile (tick); orange line: the tolerance", f"Share within ±{wr.tol_text(rep['tol'])}"])
    has_train = any(r.get("train_share") is not None for r in rep["ranges"])
    head = ["Range", "Dots", "Pictures", "Within", "Interval", "Median", "Mean (m)", "Bias", "90th pct"] + (["Training dots", "Error at training"] if has_train else [])
    rows, flags = [], {}
    for k, r in enumerate([r for r in rep["ranges"] if r["n"]]):
        ci = (r.get("ci") or {}).get("within")
        cells = [r["name"] + ("  (too few)" if r["low"] else ""), f"{r['n']:,}", str(r["pictures"]), wr.pct(r["within"], 0), "-" if not ci else f"{wr.pct(ci[0], 0)} - {wr.pct(ci[1], 0)}",
                 wr.pct(r["median_rel"]), f"{r['mae_m']:.2f}", f"{100 * r['bias_median_rel']:+.1f} %", wr.pct(r["p90_rel"], 0)]
        if has_train:
            cells += [wr.pct(r.get("train_share")) if r.get("train_share") is not None else "-", wr.pct(r.get("train_median_rel")) if r.get("train_median_rel") is not None else "-"]
        rows.append(cells)
        if r["low"]:
            flags[k] = MUTED
    o = rep["overall"]
    rows.append(["All", f"{o['n']:,}", str(rep["pictures_with_dots"]), wr.pct(o["within"], 0), "-" if not (o.get("ci") or {}).get("within") else
                 f"{wr.pct(o['ci']['within'][0], 0)} - {wr.pct(o['ci']['within'][1], 0)}", wr.pct(o["median_rel"]), f"{o['mae_m']:.2f}", f"{100 * o['bias_median_rel']:+.1f} %", wr.pct(o["p90_rel"], 0)]
        + (["100 %", wr.pct((rep["training"] or {}).get("median_rel"))] if has_train and (rep["training"] or {}).get("median_rel") is not None else (["-", "-"] if has_train else [])))
    note = "Bias: the median of (network - LiDAR) / LiDAR; below 0 the network says nearer. "
    if has_train:
        note += "Training dots: the share of the dots the network trained on that lay in that range. Error at training: its median error at the dots it was held out on."
    doc.table(head, rows, ([2.1, 1, 1.2, 1, 1.8, 1, 1, 1.25, 1, 1.2, 1.3] if has_train else [2.3, 1, 1.1, 1, 1.9, 1, 1, 1.2, 1]), flags=flags, note=note)


def charts_section(doc, rep):
    doc.need(260)
    doc.heading("How the answers spread")
    doc.figure_row([chart_density(rep), chart_curve(rep)], 190, ["The network's answer against the LiDAR distance (every dot; darker = more dots). Solid: a perfect answer. Dashed: the tolerance.",
                                                                    "How the share within the tolerance changes with the tolerance"])
    doc.figure_row([chart_bias(rep), chart_histogram(rep)], 190, ["The error with its sign, by distance", "How the errors are spread (teal: within the tolerance)"])
    doc.heading("Across the photo and along the recording")
    pos = rep["position"]
    doc.figure_row([chart_position(rep), chart_series(rep)], 175, ["Where in the photo the error is", "The share within the tolerance, picture by picture (orange: the worst three)"])
    rows = [[c["name"], f"{c['n']:,}", wr.pct(c["median_rel"]), wr.pct(c["within"], 0)] for c in pos["down"] + pos["across"] if c["median_rel"] is not None]
    if rows:
        doc.table(["Part of the photo", "Dots", "Median", "Within"], rows, [3, 1.2, 1.2, 1.2])
    c = rep.get("concentration")
    if c:
        doc.para(f"The worst {c['worst_pictures']} of {c['pictures']} pictures hold {wr.pct(c['failed_share'], 0)} of the {c['failed']:,} dots outside the tolerance, and {wr.pct(c['dots_share'], 0)} of all dots.", 8.5, MUTED)


def pictures_section(doc, rep, pictures):
    if pictures is None or not (rep["worst"] or rep["best"]):
        return
    todo = [("worst", w) for w in rep["worst"][:PICS_WORST]] + [("best", b) for b in rep["best"][:PICS_BEST]]
    made = []
    for kind, w in todo:
        panels = pictures.panels(w["frame"] - 1)
        if panels:
            made.append((kind, w, panels))
    if not made:
        return
    doc.new_page()
    doc.heading("The pictures where it did worst and best")
    doc.para("Left: the photo with each LiDAR dot teal where the network is within the tolerance and orange where it is not. Middle: the network's depth map. "
             "Right: the signed error of each dot (blue: the network says nearer than the LiDAR, orange: farther, grey: about right; full colour at 50 %).", 8.5, MUTED)
    legend(doc, rep)
    gap = 6.0
    for kind, w, panels in made:
        h0, w0 = panels["camera"].shape[:2]
        pw = (WIDTH - 2 * gap) / 3
        ph = pw * h0 / w0
        doc.need(ph + 24)
        label = f"{'Worst' if kind == 'worst' else 'Best'}:  picture {w['frame']}" + (f"  ({w['image']})" if w.get("image") else "") + f"  ·  {w['dots']:,} dots  ·  {wr.pct(w['within'], 0)} within  ·  median error {wr.pct(w['median_rel'])}"
        doc.y += doc.draw_text(label, MARGIN, doc.y, WIDTH, 8.5, bold=True, color=NAVY) + 2
        for k, key in enumerate(("camera", "heat", "signed")):
            doc.p.drawImage(QRectF(MARGIN + k * (pw + gap), doc.y, pw, ph), qimage(panels[key]))
        doc.y += ph + 9


def legend(doc, rep):
    doc.need(26)
    p = doc.p
    y = doc.y + 2
    x = MARGIN
    for colour, text in ((TEAL, "dot within the tolerance"), (ORANGE, "dot outside it")):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qcolor(colour))
        p.drawRect(QRectF(x, y + 2, 7, 7))
        doc.draw_text(text, x + 11, y, 110, 7.5, color=MUTED, h=10)
        x += 118
    x += 14
    grad = QLinearGradient(x + 40, 0, x + 140, 0)
    stops = ["#dabe8f", "#0e9488", "#2d60c4", "#10204d"]
    for k, c in enumerate(stops):
        grad.setColorAt(k / (len(stops) - 1), QColor(c))
    p.setBrush(QBrush(grad))
    p.drawRect(QRectF(x + 40, y + 1, 100, 8))
    doc.draw_text("0.3 m", x - 2, y, 40, 7.5, color=MUTED, align=Qt.AlignmentFlag.AlignRight, h=10)
    doc.draw_text(f"{rep['range_m']:g} m  (depth map)", x + 144, y, 110, 7.5, color=MUTED, h=10)
    doc.y += 18


def box_section(doc, rep):
    bx = rep["boxes"]
    if not bx["training"] and not bx["runs"]:
        return
    doc.need(300)
    doc.heading("Boxes: the distance a model gives for a box")
    t = bx["training"]
    if t:
        doc.heading("At training: held-out boxes with a confirmed distance", 2)
        doc.para(f"{t['n_boxes']:,} boxes in {t['n_frames']:,} held-out pictures, each answered from the middle half of the box and judged against the distance a person confirmed. "
                 "The interval is the narrowest the numbers could have: boxes in one picture are not independent.", 8.5, MUTED)
        rows = []
        for m in t["methods"]:
            ci10, ci20 = m.get("ci_within_10"), m.get("ci_within_20")
            rows.append([m["name"], {"network": "network", "interpolation": "interpolation", "geo": "geo model"}.get(m["kind"], m["kind"] or ""), f"{m['n']:,}", wr.pct(m["median_rel"]),
                         "-" if m["within_10"] is None else f"{wr.pct(m['within_10'], 0)}" + ("" if not ci10 else f"  ({wr.pct(ci10[0], 0)} - {wr.pct(ci10[1], 0)})"),
                         "-" if m["within_20"] is None else f"{wr.pct(m['within_20'], 0)}" + ("" if not ci20 else f"  ({wr.pct(ci20[0], 0)} - {wr.pct(ci20[1], 0)})"),
                         "-" if m["mae_m"] is None else f"{m['mae_m']:.2f}"])
        doc.table(["Way of guessing", "Kind", "Boxes", "Median error", "Within 10 %", "Within 20 %", "Mean (m)"], rows, [2.4, 1.3, 1, 1.2, 2.2, 2.2, 1], align=["l", "l", "r", "r", "r", "r", "r"],
                  note=("Note: " + "; ".join(t["notes"]) + ".") if t["notes"] else "")
    runs = bx["runs"]
    if runs:
        doc.heading("On this recording: boxes from a detector, judged against the LiDAR in the box", 2)
        doc.para(f"{len(runs)} run{'s' if len(runs) != 1 else ''} made in this window on {rep['session']}. A box passes when the LiDAR number inside it ({runs[0]['method']}) is within the tolerance of the distance the model gave. "
                 "Whiskers: 95 % interval, resampling blocks of neighbouring pictures.", 8.5, MUTED)
        usable = [r for r in runs if r["n"]]
        if usable:
            h = min(26.0, 260.0 / len(usable)) * len(usable) + 6
            doc.figure_row([chart_box_runs(usable, bx.get("network"))], h, [f"Share of boxes that pass (within ±{wr.tol_text(rep['settings']['tol'] if rep.get('settings') else rep['tol'])} of the model's distance)"])
        rows = [[r["name"], r["method"], f"{r['frames']}" + ("" if r["finished"] else " (stopped)"), f"{r['n']:,}", wr.pct(r["pass"], 0) if r["pass"] is not None else "-",
                 "-" if not r["ci"] else f"{wr.pct(r['ci'][0], 0)} - {wr.pct(r['ci'][1], 0)}", wr.pct(r["median_off"]) if r["median_off"] is not None else "-",
                 f"{r['mean_abs_m']:.2f}" if r["mean_abs_m"] is not None else "-"] for r in runs]
        doc.table(["Run", "LiDAR number", "Pictures", "Boxes judged", "Pass", "Interval", "Median off", "Mean (m)"], rows, [3.0, 2.0, 1, 1.1, 0.9, 1.7, 1.1, 1], align=["l", "l", "r", "r", "r", "r", "r", "r"])
        totals = {}
        for r in usable:
            for c in r["by_class"]:
                totals[c["name"]] = totals.get(c["name"], 0) + c["n"]
        cls = [c for c, _n in sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_CLASSES]]
        if cls:
            doc.heading("By class", 2)
            rows = []
            for r in usable:
                by = {c["name"]: c for c in r["by_class"]}
                rows.append([r["name"]] + [(f"{wr.pct(by[c]['pass'], 0)} of {by[c]['n']}" + ("*" if by[c]["low"] else "")) if c in by else "-" for c in cls])
            more = f" {len(totals) - len(cls)} more classes with fewer boxes are not shown." if len(totals) > len(cls) else ""
            doc.table(["Run"] + cls, rows, [3.2] + [1.4] * len(cls), align=["l"] + ["r"] * len(cls), note="* fewer than 10 boxes: too few to trust." + more)
        bands = [b["name"] for b in usable[0]["by_band"]]
        doc.heading("By distance (the LiDAR's, in the Analyse tab's ranges)", 2)
        rows = []
        for r in usable:
            rows.append([r["name"]] + [(f"{wr.pct(b['pass'], 0)} of {b['n']}" + ("*" if b["low"] else "")) if b["n"] else "-" for b in r["by_band"]])
        doc.table(["Run"] + bands, rows, [3.2] + [1.3] * len(bands), align=["l"] + ["r"] * len(bands), note="* fewer than 10 boxes: too few to trust.")
        if bx["paired"]:
            doc.heading("The network against each other run, on the boxes both judged", 2, keep=110)
            rows = [[p["b"], f"{p['n']:,}", wr.pct(p["a_pass"], 0), wr.pct(p["b_pass"], 0), f"{100 * p['diff']:+.0f} %", "-" if not p["ci"] else f"{100 * p['ci'][0]:+.0f} % to {100 * p['ci'][1]:+.0f} %",
                     f"{p['a_only']} / {p['b_only']}"] for p in bx["paired"]]
            doc.table(["Other run", "Boxes both judged", "Network passes", "Other passes", "Difference", "Interval", "Only network / only other"], rows, [3.0, 1.2, 1.1, 1.1, 1.3, 1.9, 1.5], align=["l", "r", "r", "r", "r", "r", "r"],
                      note="A difference whose interval does not include 0 is one the recording supports; an interval that does is one it cannot tell from chance.")


def training_section(doc, rep):
    t = rep.get("training")
    if not t:
        return
    doc.heading("What the network file says about its training")
    size = {"k": "Speck", "t": "Tiny", "n": "Nano", "s": "Small", "m": "Medium", "l": "Large"}.get(str(t["size"]), str(t["size"]))
    rows = [["Size", f"{size}" + (f", {t['params']:,} parameters" if t.get("params") else "")], ["Input", f"{t['input'][0]} x {t['input'][1]} (the photo is resized to it)" if t.get("input") else "-"],
            ["Trained on photos of", f"{t['native'][0]} x {t['native'][1]}" if t.get("native") else "-"], ["Maximum range", f"{t['range_m']:g} m" if t.get("range_m") else "-"],
            ["Pictures", f"{t['frames_train']:,} to train, {t['frames_val']:,} held out" if t.get("frames_train") is not None else "-"],
            ["How they were held out", (str(t["split_mode"] or "-") + (f" ({t['split_note']})" if t.get("split_note") else ""))],
            ["Epochs", f"{t['epochs']} (best: {t['best_epoch']})" if t.get("epochs") else "-"], ["Computer", f"{t['device']}" if t.get("device") else "-"],
            ["At its held-out dots", f"median error {wr.pct(t['median_rel'])}, {wr.pct(t['within_20'], 0)} within 20 %, mean {t['mae_m']:.2f} m" if t.get("median_rel") is not None else "-"]]
    doc.table(["", ""], rows, [1.3, 4], align=["l", "l"], size=8.5)
    base = t.get("baseline") or []
    if base:
        doc.heading("Plain interpolation at the same held-out dots (no network)", 2)
        rows = [[f"{b.get('method', '')}".replace("_", " "), wr.pct(b.get("keep"), 0), f"{b.get('known_per_frame', 0):,.0f}", f"{b['n']:,}", wr.pct(b.get("median_rel")), wr.pct(b.get("within_20"), 0), f"{b['mae_m']:.2f}"] for b in base if b.get("n")]
        if rows:
            doc.table(["Method", "Dots kept", "Known per picture", "Dots", "Median error", "Within 20 %", "Mean (m)"], rows, [2.2, 1, 1.5, 1, 1.2, 1.2, 1])


def trust_section(doc, rep):
    doc.heading("What to know before trusting these numbers")
    doc.bullets(rep["caveats"])
    doc.heading("How to repeat it", 2, keep=150)
    mf = rep.get("model_file") or {}
    rows = [["Network", rep["network"] or "-"], ["Network file", (f"{mf['name']}  ·  {mf['size'] / 1e6:.1f} MB  ·  changed {mf['modified']}  ·  sha256 {mf['sha256']}…") if mf else "-"],
            ["Recording", f"{rep['session']}  ({rep['folder']})" if rep.get("folder") else rep["session"]], ["Pictures", f"{rep['pictures_with_dots']} with dots, of {rep['pictures']}"],
            ["Tolerance", f"±{wr.tol_text(rep['tol'])} of the distance"], ["Maximum range", f"{rep['range_m']:g} m"],
            ["Intervals", f"{rep['boot']} resamples of blocks of {rep.get('block', '-')} pictures, seed fixed"]]
    s = rep.get("settings")
    if s:
        from annotator_analysis import METHOD_NAMES
        rows.append(["Box test settings", f"confidence at least {100 * s['conf']:.0f} %, within {100 * s['tol']:g} %, LiDAR number: {METHOD_NAMES.get(s['method'], s['method'])}"])
    rows.append(["Made by", f"OpenPara {rep['version']}  ·  Model testing  ·  {rep['made']}" if rep.get("version") else f"OpenPara Model testing  ·  {rep['made']}"])
    doc.table(["", ""], rows, [1.2, 4.6], align=["l", "l"], size=8.5)


# ------------------------------------------------------------------------------------------------------------------ the file
def write_pdf(rep, path, pictures=None):
    """Writes the report as a PDF.  Raises OSError when it cannot be written.  -> path"""
    import os
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        raise OSError(f"The folder {folder} is not there.")
    doc = Doc(path, f"LiDAR network report - {rep['network']} - {rep['session']}", f"LiDAR network report  ·  {rep['network'] or 'network'}  ·  {rep['session']}")
    try:
        summary_pages(doc, rep)
        if not rep["empty"]:
            range_section(doc, rep)
            charts_section(doc, rep)
            pictures_section(doc, rep, pictures)
        box_section(doc, rep)
        training_section(doc, rep)
        trust_section(doc, rep)
    finally:
        doc.close()
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        raise OSError(f"{path} could not be written.")
    return path
