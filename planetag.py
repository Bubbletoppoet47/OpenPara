"""
planetag.py - the letters F, T and R on the Front, Top and Right planes (SolidWorks' way of telling the three origin planes apart).

The part window and the assembly window both draw the three origin planes as translucent squares.  With only their colours to go by, nothing in
the view says which square is which - a problem when a mate or a sketch asks for "a plane".  A letter in the plane's own (darker) colour sits at
whichever corner of the square is top right ON THE SCREEN, a little inside the square, and moves to another corner as the view turns.

Only the three origin planes get a letter: reference planes keep their names (Plane1 ...) and a component's own planes are not drawn in the view.

How a window uses it:
    tags = planetag.tags_for(win)                      # one PlaneTags per window, kept as win.plane_tags
    tags.set([(name, rgb, corners_xyz_4x3), ...])      # after the planes were drawn (the scene was cleared first, which removes the old letters)
    tags.set_scale(k)                                  # the part window grows the planes about the origin; the letters follow
"""
import numpy as np

import viewpick

LETTER = {"Front": "F", "Top": "T", "Right": "R"}
FONT = 17                   # pixels
PAD = 16.0                  # pixels from the corner towards the middle of the square
MIN_DIAGONAL = 26.0         # a square drawn smaller than this (pixels, corner to middle) gets no letter: it would only be clutter
DARKEN = 0.66               # the plane colours are pale; the letter wears a deeper shade of the same hue so it reads on the light background


def letter_colour(rgb):
    return tuple(min(1.0, max(0.0, float(c) * DARKEN)) for c in rgb)


def corners_of(mesh):
    """The four corners of a square plane mesh (the points farthest from its middle)."""
    pts = np.asarray(mesh.points, float)
    c = pts.mean(axis=0)
    d = np.linalg.norm(pts - c, axis=1)
    far = pts[d >= 0.999 * d.max()]
    out = []
    for p in far:
        if not any(np.linalg.norm(p - q) < 1e-6 * max(1.0, d.max()) for q in out):
            out.append(p)
    return np.array(out[:4], float)


def square_corners(centre, x, y, h):
    """Corners of the square with the middle `centre`, in-plane axes x and y and half side h."""
    p, x, y = (np.asarray(v, float) for v in (centre, x, y))
    return np.array([p - x * h - y * h, p + x * h - y * h, p + x * h + y * h, p - x * h + y * h])


def screen_spot(P, centre_px):
    """Where the letter of a square goes: P (4, 2) are its corners in pixels, centre_px its middle.  Returns (x, y) or None when it cannot be placed."""
    if not np.all(np.isfinite(P)) or not np.all(np.isfinite(centre_px)):
        return None
    k = int(np.argmax(P[:, 0] + P[:, 1]))              # top right on the screen (y grows upwards in display coordinates)
    corner = P[k]
    v = np.asarray(centre_px, float) - corner
    n = float(np.linalg.norm(v))
    if n < MIN_DIAGONAL:
        return None
    return tuple(corner + v / n * min(PAD, 0.45 * n))


class PlaneTags:
    """The letters of one window.  They are text actors in screen coordinates, repositioned just before every render of the view."""

    def __init__(self, plotter):
        self.pl = plotter
        self.items = []             # {"name", "actor", "corners" (4, 3), "centre" (3,)}
        self.scale = 1.0
        self.obs = None             # (renderer, observer id)

    # ----------------------------------------------------------------------------------------- setting up
    def clear(self):
        for it in self.items:
            try:
                self.pl.remove_actor(it["actor"], render=False)
            except Exception:
                pass
        self.items = []
        self.scale = 1.0

    def set(self, specs):
        """specs: (name, rgb, corners (4, 3)) for each plane that is drawn.  The letters of the planes not listed are removed."""
        self.clear()
        for nm, rgb, corners in specs:
            if nm not in LETTER:
                continue
            corners = np.asarray(corners, float).reshape(4, 3)
            try:
                actor = self.pl.add_text(LETTER[nm], position=(0, 0), font_size=FONT, color=letter_colour(rgb), name="planetag_" + nm,
                                         shadow=False, render=False)
                tp = actor.GetTextProperty()
                tp.SetBold(True)
                tp.SetJustificationToCentered()
                tp.SetVerticalJustificationToCentered()
                actor.SetPickable(False)
                actor.SetVisibility(False)
            except Exception:
                continue
            self.items.append({"name": nm, "actor": actor, "corners": corners, "centre": corners.mean(axis=0)})
        self.hook()
        self.place()

    def set_scale(self, k):
        """The planes were scaled by k about the origin."""
        self.scale = float(k)
        self.place()

    def hook(self):
        """Reposition the letters before every render, so they follow the camera exactly (no lag, no extra render)."""
        try:
            ren = self.pl.renderer
            if self.obs is not None:
                try:
                    self.obs[0].RemoveObserver(self.obs[1])
                except Exception:
                    pass
                self.obs = None
            if self.items:
                self.obs = (ren, ren.AddObserver("StartEvent", self.place))
        except Exception:
            self.obs = None

    # ----------------------------------------------------------------------------------------- placing
    def place(self, *_a):
        try:
            if not self.items:
                return
            w, h = self.pl.renderer.GetSize()
            if w < 2 or h < 2:                  # the window is not sized yet (the first render): the next render places the letters
                for it in self.items:
                    it["actor"].SetVisibility(False)
                return
            k = self.scale
            pts = np.vstack([it["corners"] * k for it in self.items] + [it["centre"][None, :] * k for it in self.items])
            P = viewpick.project_display(self.pl, pts)
            n = len(self.items)
            for i, it in enumerate(self.items):
                spot = screen_spot(P[4 * i:4 * i + 4], P[4 * n + i])
                it["spot"] = spot
                if spot is None:
                    it["actor"].SetVisibility(False)
                else:
                    it["actor"].SetPosition(spot[0], spot[1])
                    it["actor"].SetVisibility(True)
        except Exception:
            pass

    def visible(self):
        """The letters now shown: {'Front': 'F', ...}."""
        return {it["name"]: LETTER[it["name"]] for it in self.items if it["actor"].GetVisibility()}


def tags_for(win):
    """The window's PlaneTags (made the first time)."""
    t = getattr(win, "plane_tags", None)
    if t is None or t.pl is not win.plotter:
        t = PlaneTags(win.plotter)
        win.plane_tags = t
    return t
