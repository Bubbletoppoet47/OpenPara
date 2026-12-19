"""chain_drag.py - dragging a key link of the Chain Generator in the 3D view the way a component is dragged in the assembly (assembly.DragHook, AssemblyWindow.drag_begin / drag_move).

Left-drag moves, right-drag rotates (with the Move or Rotate tool on, the left button does that tool's action).  Free, a move slides in the plane across the view and a rotation turns by the
way the mouse moves; hold X, Y or Z and a move slides along that world axis and a rotation turns about it (the lock lasts while the key is held).  The maths is the assembly's own,
for the three things a key link has: its centre, the direction the chain runs through it and, for a locked link, the way its flat side faces.  Nothing here knows about Qt or the window:
the camera comes in as `ray(x, y)` -> (origin, direction) and `to_screen(P)` -> pixels, and the vectors of the view (d: into the screen, right, up), so it can be tested without a window."""
import math

import numpy as np

import pose_math as pm

AXIS_NAMES = ("X", "Y", "Z")
AXIS_COLORS = ((0.90, 0.20, 0.20), (0.20, 0.70, 0.25), (0.20, 0.40, 0.95))        # the assembly's (AssemblyWindow.AXIS_COLORS)
TURN_PER_PIXEL = 0.01                                                              # radians: a free rotation turns this much for each pixel the mouse moves


def unit(v):
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else v


def along_axis(origin, a, ray_o, ray_d):
    """How far along the line origin + s*a the mouse ray comes closest (a, ray_d unit vectors); the assembly's AssemblyWindow.along_axis."""
    w0 = origin - ray_o
    b, dd, e = float(a @ ray_d), float(a @ w0), float(ray_d @ w0)
    den = 1.0 - b * b
    if den < 1e-6:
        return 0.0
    return (b * e - dd) / den


def rotation(axis, rad):
    return pm.axis_matrix(unit(axis), math.degrees(rad))


def view_vectors(camera):
    """(d, right, up): the way the view looks and the two axes across it, from a pyvista camera (as AssemblyWindow.view_vectors)."""
    pos, foc, up = np.array(camera.position, float), np.array(camera.focal_point, float), np.array(camera.up, float)
    d = unit(foc - pos)
    right = unit(np.cross(d, up))
    return d, right, np.cross(right, d)


class KeyDrag:
    """One drag.  kind: "move" or "rotate".  pt, v, f: the centre of the key link, the direction the chain runs through it and the way its flat side faces (None when that does not count).
    (x, y): the pixel the press was at.  step(x, y, axis) takes the mouse to a pixel with axis None (free) or 0 / 1 / 2 (X / Y / Z held) and returns the new (pt, v, f)."""

    def __init__(self, kind, pt, v, f, x, y, view, ray, to_screen):
        self.kind = kind
        self.d, self.right, self.up = view
        self.ray, self.to_screen = ray, to_screen
        self.cur = (np.array(pt, float), unit(v), None if f is None else unit(f))
        self.base = self.cur
        self.x, self.y = x, y
        self.lock = None
        self.p0, self.s0 = None, 0.0
        self.anchor(x, y)

    def anchor(self, x, y):
        """Where the mouse is now counts as the start of the move: nothing jumps when the lock comes or goes."""
        pt = self.base[0]
        if self.kind != "move":
            return
        o, dirn = self.ray(x, y)
        dirn = unit(dirn)
        if self.lock is None:
            den = float(dirn @ self.d)
            self.p0 = o + dirn * (float((pt - o) @ self.d) / den) if abs(den) > 1e-9 else pt
        else:
            self.s0 = along_axis(pt, np.eye(3)[self.lock], o, dirn)

    def step(self, x, y, axis=None):
        if axis != self.lock:                                        # the lock was engaged or released: carry on from where the key link is now
            self.base = self.cur
            self.x, self.y = x, y
            self.lock = axis
            self.anchor(x, y)
        pt0, v0, f0 = self.base
        a = None if axis is None else np.eye(3)[axis]
        if self.kind == "move":
            o, dirn = self.ray(x, y)
            dirn = unit(dirn)
            if a is None:
                den = float(dirn @ self.d)
                if abs(den) < 1e-9:
                    return self.cur
                delta = o + dirn * (float((pt0 - o) @ self.d) / den) - self.p0
            else:
                delta = a * (along_axis(pt0, a, o, dirn) - self.s0)
            self.cur = (pt0 + delta, v0, f0)
        else:
            if a is None:
                Rd = rotation(self.up, (x - self.x) * TURN_PER_PIXEL) @ rotation(self.right, -(y - self.y) * TURN_PER_PIXEL)
            else:
                sc = np.asarray(self.to_screen(pt0), float).reshape(-1, 2)[0]
                s0 = np.array([self.x - sc[0], self.y - sc[1]])
                s1 = np.array([x - sc[0], y - sc[1]])
                sgn = 1.0 if float(-(a @ self.d)) > 0 else -1.0         # an axis pointing at the viewer turns anticlockwise on screen
                if np.linalg.norm(s0) > 5.0 and np.linalg.norm(s1) > 1e-6:
                    ang = math.atan2(s0[0] * s1[1] - s0[1] * s1[0], float(s0 @ s1))
                else:
                    ang = (x - self.x) * TURN_PER_PIXEL
                Rd = rotation(a, ang * sgn)
            self.cur = (pt0, unit(Rd @ v0), None if f0 is None else unit(Rd @ f0))
        return self.cur

    def say(self):
        """The status text of the drag (the assembly's words)."""
        what = "Move" if self.kind == "move" else "Rotate"
        if self.lock is None:
            return f"{what} freely  (hold X, Y or Z to lock to an axis)"
        return f"{what} {'along' if self.kind == 'move' else 'about'} {AXIS_NAMES[self.lock]}"
