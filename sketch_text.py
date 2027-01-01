"""
sketch_text.py - text in a sketch: letters as closed outlines that Extrude / Cut can use.

A text is kept in the sketch model as a small record (m.texts[id]) - what it says, the font, the size, where it sits or which curve it follows.  The letter
outlines are MADE from the record every time the sketch is solved (regen): they are closed polygons in m.tl[id * 1000 + k], not points and lines of the
sketch, so they never become unknowns of the solver and a long text costs nothing there.  sk_tools.regions() takes every outline as a closed loop (a letter
with a hole, an "O", is a region with a hole), so Extrude, Cut, Revolve and the others see the letters like any other closed profile.

Record (all lengths in the units of the sketch):
    "text"   what it says (new lines make lines)          "font"  family name         "bold", "italic"
    "h"      height of the capital letters                "w"     letter width in % of normal         "sp"  letter spacing in % of normal
    straight text:   "x", "y" centre of the text, "ang" turn in degrees about that centre
    on a curve:      "curve" [["ar", 3], ...] the pieces of the curve (one arc / circle / spline, or the lines and arcs of one outline),
                     "side" "out" | "in" (outside or inside of the curve), "bend" (bend the letters with the curve), "pos" (distance from the start
                     of the curve to the middle of the text; None = the middle of the curve)

Letters on a curve: the baseline lies on the curve and every point of a letter is pushed along the normal of the curve by its height.  Outside = the text is
walked clockwise round a closed curve (tops away from the inside), inside = anti-clockwise (tops toward the inside).  An open curve is walked so that the tops
point away from (outside) or toward (inside) the side the curve bends to.  A curve that bends hard at one place (the end of an oval) bends the letters
harder there.

regen(m) is called by Model.solve().  The outlines of the fonts are cached, so moving a text or the curve under it is cheap.
"""
import functools
import math

import numpy as np

MAX_CHARS = 300                     # a text this long or longer is refused (each letter is one or two closed loops; ids are id * 1000 + k)
PER_TEXT = 1000
SINK = 0.003                                                    # how far letters on a curve are sunk into it, as a part of the letter height
PAD_FRAC = 0.16                     # the frame round straight text: this part of the letter height on every side
FONT_FALLBACKS = ("Arial", "Segoe UI", "Liberation Sans", "DejaVu Sans", "Helvetica")


class TextError(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------- fonts
def _gui():
    from PyQt6.QtGui import QGuiApplication
    if QGuiApplication.instance() is None:
        raise TextError("text needs the program window (no display here)")


def families():
    """The font families installed (sorted)."""
    try:
        _gui()
        from PyQt6.QtGui import QFontDatabase
        return sorted(set(QFontDatabase.families()))
    except Exception:
        return []


def default_family():
    fams = families()
    low = {f.lower(): f for f in fams}
    for f in FONT_FALLBACKS:
        if f.lower() in low:
            return low[f.lower()]
    return fams[0] if fams else "Arial"


def resolved_family(name):
    """The family that will really draw `name` (Qt picks another when it is not installed): -> (family, installed?)"""
    _gui()
    from PyQt6.QtGui import QFont, QFontInfo
    got = QFontInfo(QFont(name)).family()
    return got, got.lower() == str(name).lower() or str(name).lower() in got.lower()


def new_record(text="", **kw):
    rec = {"text": text, "font": default_family(), "bold": False, "italic": False, "h": 10.0, "w": 100.0, "sp": 100.0,
           "x": 0.0, "y": 0.0, "ang": 0.0, "curve": None, "side": "out", "bend": True, "pos": None}
    rec.update(kw)
    return rec


# ---------------------------------------------------------------------------------------------------------- outlines of the letters
def _rdp(pts, tol):
    """Douglas-Peucker on an open polyline (iterative)."""
    n = len(pts)
    if n < 3:
        return pts
    keep = np.zeros(n, bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        ab = pts[b] - pts[a]
        L = float(np.hypot(ab[0], ab[1]))
        v = pts[a + 1:b] - pts[a]
        d = np.abs(ab[0] * v[:, 1] - ab[1] * v[:, 0]) / L if L > 1e-12 else np.hypot(v[:, 0], v[:, 1])
        j = int(np.argmax(d))
        if d[j] > tol:
            keep[a + 1 + j] = True
            stack += [(a, a + 1 + j), (a + 1 + j, b)]
    return pts[keep]


def _simplify_loop(p, tol):
    """A closed loop (first point not repeated) simplified to `tol`."""
    q = _rdp(np.vstack([p, p[:1]]), tol)[:-1]
    return q


@functools.lru_cache(maxsize=64)
def _outline(text, family, bold, italic, sp):
    """The letters of `text` in the font, in units of the capital letter height, each line centred on x = 0 and the first baseline on y = 0 (y up).
    -> {"lines": [[ (glyph loops [(N, 2) closed, first point not repeated], x_left, x_right) ...] per line], "line_h": distance between baselines,
    "family": the family that drew it, "installed": bool}"""
    _gui()
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QFont, QFontInfo, QFontMetricsF, QPainterPath
    f = QFont(family)
    f.setPixelSize(400)
    f.setBold(bool(bold))
    f.setItalic(bool(italic))
    f.setLetterSpacing(QFont.SpacingType.PercentageSpacing, float(sp))
    fm = QFontMetricsF(f)
    cap = fm.capHeight() or 0.7 * fm.ascent()
    got = QFontInfo(f).family()
    out = {"lines": [], "line_h": fm.lineSpacing() / cap, "family": got,
           "installed": got.lower() == family.lower() or family.lower() in got.lower()}
    tol = 0.0015
    for line in text.split("\n"):
        width = fm.horizontalAdvance(line) if line else 0.0
        glyphs = []
        for i, ch in enumerate(line):
            if ch.isspace():
                continue
            x_i = fm.horizontalAdvance(line[:i + 1]) - fm.horizontalAdvance(ch)     # where this letter starts (kerning with the one before included)
            path = QPainterPath()
            path.addText(QPointF(x_i - width / 2.0, 0.0), f, ch)
            loops = []
            for poly in path.simplified().toSubpathPolygons():
                p = np.array([(q.x(), -q.y()) for q in poly], float) / cap
                if len(p) > 1 and np.allclose(p[0], p[-1]):
                    p = p[:-1]
                if len(p) < 3:
                    continue
                p = _simplify_loop(p, tol)
                if len(p) >= 3 and abs(_area(p)) > 1e-7:
                    loops.append(p)
            if loops:
                xs = np.concatenate([l[:, 0] for l in loops])
                glyphs.append((loops, float(xs.min()), float(xs.max())))
        out["lines"].append(glyphs)
    return out


def _area(p):
    return 0.5 * float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]))


def _densify(p, step):
    """A closed loop with no edge longer than `step`."""
    q = np.roll(p, -1, axis=0)
    n = np.maximum(1, np.ceil(np.hypot(*(q - p).T) / step).astype(int))
    if int(n.sum()) == len(p):
        return p
    idx = np.repeat(np.arange(len(p)), n)
    t = np.concatenate([np.arange(k) / k for k in n])
    return p[idx] + (q[idx] - p[idx]) * t[:, None]


def _clean(p, eps):
    """Drop corners closer than eps to the one before (a face cannot have an edge that short)."""
    keep = [0]
    for k in range(1, len(p)):
        if math.hypot(*(p[k] - p[keep[-1]])) > eps:
            keep.append(k)
    while len(keep) > 2 and math.hypot(*(p[keep[-1]] - p[keep[0]])) <= eps:
        keep.pop()
    return p[keep]


# ---------------------------------------------------------------------------------------------------------- a curve to walk along
class Path:
    """A polyline seen as a curve: s = distance from its start.  at(s) -> points and unit tangents (natural direction); a closed one wraps round, an open
    one goes on straight beyond its ends."""

    def __init__(self, pts, closed):
        P = np.asarray(pts, float)
        if closed and len(P) > 1 and np.allclose(P[0], P[-1]):
            P = P[:-1]
        keep = [0]
        for k in range(1, len(P)):
            if np.hypot(*(P[k] - P[keep[-1]])) > 1e-9:
                keep.append(k)
        P = P[keep]
        self.P, self.closed = P, bool(closed)
        Q = np.vstack([P, P[:1]]) if closed else P
        d = Q[1:] - Q[:-1]
        self.seg = np.hypot(d[:, 0], d[:, 1])
        self.s = np.concatenate([[0.0], np.cumsum(self.seg)])                 # distance of every corner (one more than P when closed)
        self.L = float(self.s[-1])
        t = d / np.maximum(self.seg, 1e-300)[:, None]                         # tangent of every piece
        self.t = t
        nseg = len(t)
        # tangent at the corners: smooth where the direction changes little, a true corner (two tangents) where it changes a lot
        self.t0, self.t1 = t.copy(), t.copy()
        for j in range(nseg):
            prev = t[j - 1] if (j > 0 or closed) else None
            nxt = t[(j + 1) % nseg] if (j < nseg - 1 or closed) else None
            if prev is not None and float(prev @ t[j]) > math.cos(math.radians(25)):
                m_ = prev + t[j]
                self.t0[j] = m_ / max(float(np.hypot(*m_)), 1e-300)
            if nxt is not None and float(nxt @ t[j]) > math.cos(math.radians(25)):
                m_ = nxt + t[j]
                self.t1[j] = m_ / max(float(np.hypot(*m_)), 1e-300)
        turn = 0.0                                                            # total turning (anti-clockwise positive)
        for j in range(nseg if closed else nseg - 1):
            a, b = t[j], t[(j + 1) % nseg]
            turn += math.atan2(a[0] * b[1] - a[1] * b[0], float(a @ b))
        self.turn = turn
        self.ccw = (_area(P) > 0) if closed and len(P) >= 3 else None

    def at(self, s):
        s = np.asarray(s, float)
        if self.closed:
            s = np.mod(s, self.L)
        j = np.clip(np.searchsorted(self.s, s, side="right") - 1, 0, len(self.seg) - 1)
        u = np.where(self.seg[j] > 0, (s - self.s[j]) / np.maximum(self.seg[j], 1e-300), 0.0)
        Pa = self.P[j]
        Pb = self.P[(j + 1) % len(self.P)] if self.closed else self.P[np.minimum(j + 1, len(self.P) - 1)]
        pt = Pa + (Pb - Pa) * np.clip(u, 0.0, 1.0)[:, None] if s.ndim else Pa + (Pb - Pa) * min(max(float(u), 0.0), 1.0)
        T = self.t0[j] * (1 - np.clip(u, 0, 1))[..., None] + self.t1[j] * np.clip(u, 0, 1)[..., None]
        T = T / np.maximum(np.hypot(T[..., 0], T[..., 1]), 1e-300)[..., None]
        if not self.closed:                                                   # beyond the ends: straight on
            lo, hi = s < 0, s > self.L
            if np.any(lo):
                pt = np.where(lo[..., None], self.P[0] + self.t[0] * s[..., None], pt)
                T = np.where(lo[..., None], self.t[0], T)
            if np.any(hi):
                pt = np.where(hi[..., None], self.P[-1] + self.t[-1] * (s - self.L)[..., None], pt)
                T = np.where(hi[..., None], self.t[-1], T)
        return pt, T

    def project(self, uv):
        """The distance along the curve of the spot nearest to uv."""
        uv = np.asarray(uv, float)
        A = self.P
        B = np.vstack([self.P[1:], self.P[:1]]) if self.closed else self.P[1:]
        A = A[:len(B)]
        ab = B - A
        den = np.maximum((ab ** 2).sum(axis=1), 1e-300)
        u = np.clip(((uv - A) * ab).sum(axis=1) / den, 0.0, 1.0)
        q = A + ab * u[:, None]
        j = int(np.argmin(((q - uv) ** 2).sum(axis=1)))
        return float(self.s[j] + u[j] * self.seg[j])

    def min_radius(self, s0, s1):
        """The smallest radius of curvature between two distances (an estimate from the turning of the pieces); inf for a straight stretch."""
        nseg = len(self.t)
        best = math.inf
        for j in range(nseg):
            if not (self.s[j + 1] >= min(s0, s1) and self.s[j] <= max(s0, s1)) and not self.closed:
                continue
            a, b = self.t[j], self.t[(j + 1) % nseg]
            ang = abs(math.atan2(a[0] * b[1] - a[1] * b[0], float(a @ b)))
            if ang > 1e-6 and ang < math.radians(25):
                best = min(best, 0.5 * (self.seg[j] + self.seg[(j + 1) % nseg]) / ang)
        return best


def chain_of(m, keys):
    """The pieces `keys` (lines, arcs, one circle or one spline) as ONE curve: -> Path.  Raises TextError when they are not one connected curve."""
    import sk_tools as sk
    import sketcher_offset as skoff
    keys = [tuple(k) for k in keys if (k[0] == "ln" and k[1] in m.lns) or (k[0] == "ar" and k[1] in m.ars) or (k[0] == "ci" and k[1] in m.cis)
            or (k[0] == "sp" and k[1] in m.sps)]
    if not keys:
        raise TextError("the curve it followed is gone")
    if len(keys) == 1 and keys[0][0] in ("ci", "sp"):
        k = keys[0]
        if k[0] == "ci":
            return Path(sk.polyline(m, k, 720), True)
        p = sk.polyline(m, k, 400)
        pid = m.sps[k[1]]["pts"]
        closed = len(pid) > 2 and (pid[0] == pid[-1] or math.dist(m.pts[pid[0]], m.pts[pid[-1]]) < 1e-9)
        return Path(p, closed)
    if any(k[0] in ("ci", "sp") for k in keys):
        raise TextError("a circle or spline is followed on its own, not together with other pieces")
    chains = skoff.find_chains(m, keys)
    if len(chains) != 1:
        raise TextError("the pieces of the curve are not one connected outline")
    ch = chains[0]
    pts = []
    for key, fwd in ch["items"]:
        q = sk.polyline(m, key, 720)
        if not fwd:
            q = q[::-1]
        pts += q.tolist() if not pts else q[1:].tolist()
    return Path(np.array(pts), ch["closed"])


# ---------------------------------------------------------------------------------------------------------- making the letters
def walk_direction(path, side, h):
    """(d, drop): d = +1 walk the curve the way it is drawn, -1 the other way; drop = how far the baseline is moved along the normal (hanging text)."""
    if path.closed:
        sigma = 1.0 if path.ccw else -1.0
    else:
        sigma = 0.0 if abs(path.turn) < 0.05 else (1.0 if path.turn > 0 else -1.0)
    if sigma == 0.0:                                               # a straight stretch: read from left to right, inside = hanging below the line
        t = path.P[-1] - path.P[0]
        d = 1.0 if (t[0] > 1e-9 or (abs(t[0]) <= 1e-9 and t[1] >= 0)) else -1.0
        return d, (h if side == "in" else 0.0)
    return (-sigma if side == "out" else sigma), 0.0


def build(m, rec):
    """The outlines of one text -> ([(N, 2) loops], [messages], info dict for the editor)."""
    text = str(rec.get("text") or "")
    if not text.strip():
        return [], [], {}
    if len(text) > MAX_CHARS:
        raise TextError(f"the text is longer than {MAX_CHARS} letters")
    h = float(rec.get("h") or 0.0)
    if h <= 0:
        raise TextError("the letter height must be more than zero")
    msgs = []
    fam = rec.get("font") or default_family()
    o = _outline(text, fam, bool(rec.get("bold")), bool(rec.get("italic")), float(rec.get("sp") or 100.0))
    if not o["installed"]:
        msgs.append(f"The font {fam} is not installed here; {o['family']} is used instead.")
    wk = float(rec.get("w") or 100.0) / 100.0
    lines = o["lines"]
    info = {"family": o["family"]}
    curve = rec.get("curve")
    if not curve:
        loops = []
        for li, glyphs in enumerate(lines):
            for loops_g, _x0, _x1 in glyphs:
                for p in loops_g:
                    loops.append(np.column_stack([p[:, 0] * wk * h, (p[:, 1] - li * o["line_h"]) * h]))
        if not loops:
            return [], msgs, {}
        allp = np.vstack(loops)
        lo, hi = allp.min(axis=0), allp.max(axis=0)
        c0 = (lo + hi) / 2.0
        a = math.radians(float(rec.get("ang") or 0.0))
        ca, sa = math.cos(a), math.sin(a)
        ctr = np.array([float(rec.get("x") or 0.0), float(rec.get("y") or 0.0)])
        out = []
        for p in loops:
            q = p - c0
            out.append(np.column_stack([q[:, 0] * ca - q[:, 1] * sa, q[:, 0] * sa + q[:, 1] * ca]) + ctr)
        info.update(mode="straight", centre=(float(ctr[0]), float(ctr[1])), ang=float(rec.get("ang") or 0.0), hw=float((hi - lo)[0] / 2), hh=float((hi - lo)[1] / 2))
        return [_clean(p, 1e-6 * h) for p in out], msgs, info
    # ---- on a curve
    path = chain_of(m, curve)
    side = rec.get("side") or "out"
    d, drop = walk_direction(path, side, h)
    pos = rec.get("pos")
    pos = path.L / 2.0 if pos is None else float(pos)
    widths = []
    for glyphs in lines:
        if glyphs:
            widths.append((max(g[2] for g in glyphs) - min(g[1] for g in glyphs)) * wk * h)
    span = max(widths) if widths else 0.0
    if path.closed and span > path.L * 1.0001:
        msgs.append("The text is longer than the curve it follows: the end overlaps the start.")
    if not path.closed and (pos - span / 2 < -1e-6 or pos + span / 2 > path.L + 1e-6):
        msgs.append("The text runs past the end of the curve.")
    r = path.min_radius(pos - span / 2, pos + span / 2)
    if side == "in" and drop == 0.0 and r < h * 1.02:
        msgs.append("The letters are taller than the curve is wide there: they fold over. Use a smaller height or the outside.")
    step = 0.04 * h
    sink = SINK * h                                                # the baseline lies this far INTO the curve: letters that only touch the curve they stand on leave slivers and
    out = []                                                       # pinched faces when the sketch is cut or extruded; letters that cross it leave clean notches
    for li, glyphs in enumerate(lines):
        yoff = -li * o["line_h"] * h - drop - sink
        for loops_g, x0, x1 in glyphs:
            if rec.get("bend", True):
                for p in loops_g:
                    q = _densify(np.column_stack([p[:, 0] * wk * h, p[:, 1] * h]), step)
                    s = pos + d * q[:, 0]
                    P, T = path.at(s)
                    Tw = T * d
                    N = np.column_stack([-Tw[:, 1], Tw[:, 0]])
                    out.append(P + (q[:, 1] + yoff)[:, None] * N)
            else:                                                  # every letter stays as it is, standing on the curve at its own middle
                xg = (x0 + x1) / 2.0 * wk * h
                P, T = path.at(np.array([pos + d * xg]))
                Tw = T[0] * d
                N = np.array([-Tw[1], Tw[0]])
                for p in loops_g:
                    q = np.column_stack([(p[:, 0] * wk * h - xg), p[:, 1] * h + yoff])
                    out.append(P[0] + q[:, :1] * Tw + q[:, 1:] * N)
    lo = np.min([p.min(axis=0) for p in out], axis=0) if out else np.zeros(2)
    hi = np.max([p.max(axis=0) for p in out], axis=0) if out else np.zeros(2)
    info.update(mode="curve", path=path, d=d, span=span, lo=tuple(lo), hi=tuple(hi), pos=pos)
    rec["x"], rec["y"] = round(float((lo[0] + hi[0]) / 2.0), 6), round(float((lo[1] + hi[1]) / 2.0), 6)      # where it stays when its curve is deleted
    return [_clean(p, 1e-6 * h) for p in out if len(p) >= 3], msgs, info


def regen(m):
    """Make the outlines of every text of the sketch (m.tl) again from its records and the geometry they follow."""
    m.tl, m.tmsg, m.tinfo = {}, [], {}
    for tid in sorted(m.texts):
        rec = m.texts[tid]
        try:
            loops, msgs, info = build(m, rec)
        except TextError as ex:
            if rec.get("curve") and "is gone" in str(ex):            # its curve was deleted: the text stays where it was, as straight text
                rec["curve"], rec["pos"], rec["ang"] = None, None, 0.0
                loops, msgs, info = build(m, rec)
                msgs = ["The curve it followed was deleted; the text stays where it was."] + msgs
            else:
                loops, msgs, info = [], [f"Text \"{str(rec.get('text', ''))[:20]}\": {ex}."], {}
        except Exception as ex:                                  # a font that cannot be read, a curve that is no curve: the sketch must still open
            loops, msgs, info = [], [f"Text \"{str(rec.get('text', ''))[:20]}\": {ex or type(ex).__name__}."], {}
        for k, q in enumerate(loops[:PER_TEXT - 1]):
            if len(q) >= 3:
                m.tl[tid * PER_TEXT + k] = np.asarray(q, float)
        m.tmsg += [f"Text \"{str(rec.get('text', ''))[:20]}\": {t}" if not t.startswith("Text") else t for t in msgs]
        info["ids"] = [tid * PER_TEXT + k for k in range(len(loops[:PER_TEXT - 1])) if len(loops[k]) >= 3]
        m.tinfo[tid] = info


# ---------------------------------------------------------------------------------------------------------- what the editor asks
def text_of_loop(lid):
    return lid // PER_TEXT


def _inside(pt, poly):
    x, y = pt
    xs, ys = poly[:, 0], poly[:, 1]
    x2, y2 = np.roll(xs, -1), np.roll(ys, -1)
    cross = ((ys > y) != (y2 > y)) & (x < (x2 - xs) * (y - ys) / np.where(y2 != ys, y2 - ys, 1e-300) + xs)
    return bool(np.count_nonzero(cross) % 2)


def hit(m, tid, uv, tol):
    """True when uv is on a letter of text `tid` (inside it, or within `tol` of its outline)."""
    ids = (getattr(m, "tinfo", {}).get(tid) or {}).get("ids", [])
    inside = False
    for lid in ids:
        q = m.tl.get(lid)
        if q is None:
            continue
        a, b = q, np.roll(q, -1, axis=0)
        ab = b - a
        den = np.maximum((ab ** 2).sum(axis=1), 1e-300)
        u = np.clip(((np.asarray(uv) - a) * ab).sum(axis=1) / den, 0.0, 1.0)
        if float(np.min(np.hypot(*(a + ab * u[:, None] - np.asarray(uv)).T))) <= tol:
            return True
        if _inside(uv, q):
            inside = not inside
    return inside


def hit_any(m, uv, tol):
    """The id of the text under uv, or None."""
    for tid in sorted(m.texts):
        if hit(m, tid, uv, tol):
            return tid
    return None


def frame_points(m, tid, pad):
    """The corners of the frame round a straight text (closed polygon, 5 points), the middle of its top edge and the centre - or None for a text on a curve."""
    info = (getattr(m, "tinfo", {}) or {}).get(tid) or {}
    if info.get("mode") != "straight":
        return None
    a = math.radians(info["ang"])
    ca, sa = math.cos(a), math.sin(a)
    hw, hh = info["hw"] + pad, info["hh"] + pad
    c = np.array(info["centre"])
    rot = lambda p: c + np.array([p[0] * ca - p[1] * sa, p[0] * sa + p[1] * ca])
    corners = np.array([rot(p) for p in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh), (-hw, -hh))])
    return {"frame": corners, "top": rot((0.0, hh)), "centre": c, "up": np.array([-sa, ca])}
