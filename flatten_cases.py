"""
flatten_cases.py - sheet-metal parts for the tests of the Flat Pattern feature (flatten.py), with the flat length worked out by hand.

sheet(points, t, r_in, w)       a sheet of thickness t and width w bent along the centre line `points` (x, z pairs), inner radius r_in at every bend
hand_length(points, t, r_in, k) the length of the flat pattern from the centre line: the straight runs (the centre line shortened by the tangent length of each bend)
                                plus, for each bend of angle a, a * (r_in + k t).  The same number comes from any side of the sheet.
"""
import math

import numpy as np
from build123d import Box, Cylinder, Pos, Polyline, extrude, make_face


def _turn(p0, p1, p2):
    """The angle (radians, 0 .. pi) a centre line turns at p1."""
    a = np.array(p1, float) - np.array(p0, float)
    b = np.array(p2, float) - np.array(p1, float)
    c = float(a @ b) / (np.linalg.norm(a) * np.linalg.norm(b))
    return math.acos(max(-1.0, min(1.0, c)))


def hand_length(points, t, r_in, k):
    rm = r_in + t / 2
    total = 0.0
    P = [np.array(p, float) for p in points]
    cut = [0.0] * len(P)                                    # how much of each end of a segment the bends before / after it take (the tangent length)
    for i in range(1, len(P) - 1):
        cut[i] = rm * math.tan(_turn(P[i - 1], P[i], P[i + 1]) / 2)
    for i in range(len(P) - 1):
        total += float(np.linalg.norm(P[i + 1] - P[i])) - cut[i] - cut[i + 1]
    for i in range(1, len(P) - 1):
        total += _turn(P[i - 1], P[i], P[i + 1]) * (r_in + k * t)
    return total


def _outline(points, t):
    """The sharp profile of the sheet round the centre line: flat ends, mitred corners (the offset point of a corner lies t/2 / cos(half the turn) away)."""
    P = [np.array(p, float) for p in points]
    unit = [(P[i + 1] - P[i]) / np.linalg.norm(P[i + 1] - P[i]) for i in range(len(P) - 1)]
    nor = [np.array([-u[1], u[0]]) for u in unit]
    left, right = [], []
    for i, p in enumerate(P):
        if i == 0:
            m = nor[0]
        elif i == len(P) - 1:
            m = nor[-1]
        else:
            m = (nor[i - 1] + nor[i]) / (1 + float(nor[i - 1] @ nor[i]))
        left.append(tuple(p + m * t / 2))
        right.append(tuple(p - m * t / 2))
    return left + right[::-1]


def sheet(points, t=2.0, r_in=2.0, w=60.0):
    """The bent sheet as a solid (build123d): the profile in the XZ plane, `w` wide along Y (centred on Y = 0)."""
    xy = _outline(points, t)
    f = make_face(Polyline(*[(x, 0, z) for x, z in xy], close=True)).face()
    P = np.array(points, float)
    inner, outer = [], []
    for i in range(1, len(P) - 1):
        d1 = P[i] - P[i - 1]
        d1 /= np.linalg.norm(d1)
        d2 = P[i + 1] - P[i]
        d2 /= np.linalg.norm(d2)
        toward = d2 - d1                                  # points to the inside of the turn
        near = sorted(xy, key=lambda q: (q[0] - P[i][0]) ** 2 + (q[1] - P[i][1]) ** 2)[:2]
        a, b = sorted(near, key=lambda q: (q[0] - P[i][0]) * toward[0] + (q[1] - P[i][1]) * toward[1])
        outer.append(a)
        inner.append(b)

    def pick(face, pts):
        return [min(face.vertices(), key=lambda v: (v.X - p[0]) ** 2 + (v.Z - p[1]) ** 2) for p in pts]
    f = f.fillet_2d(r_in, pick(f, inner))
    f = f.fillet_2d(r_in + t, pick(f, outer))
    body = extrude(f, amount=w / 2, both=True, dir=(0, 1, 0))
    solids = body.solids()
    return solids[0] if len(solids) == 1 else body


def holes(body, *spots):
    """Cut round holes (x, z, diameter) through the sheet along Z (a hole in a flat run that faces up) or along X (spots of three: x, z, d, 'x')."""
    for s in spots:
        x, z, d = s[:3]
        along = s[3] if len(s) > 3 else "z"
        if along == "z":
            body = body - Pos(x, 0, z) * Cylinder(d / 2, 20)
        else:
            from build123d import Rot
            body = body - Pos(x, 0, z) * (Rot(0, 90, 0) * Cylinder(d / 2, 20))
    return body


HAT = [(-16.0, 30.0), (0.0, 30.0), (0.0, 0.0), (50.0, 0.0), (50.0, 30.0), (66.0, 30.0)]        # toe, leg, base, leg, toe
L_BRACKET = [(0.0, 40.0), (0.0, 0.0), (60.0, 0.0)]
U_CHANNEL = [(0.0, 30.0), (0.0, 0.0), (40.0, 0.0), (40.0, 30.0)]
Z_BRACKET = [(-30.0, 0.0), (0.0, 0.0), (0.0, 25.0), (30.0, 25.0)]
ANGLED = [(0.0, 0.0), (40.0, 0.0), (60.0, 34.64)]                          # a 60 degree bend
OBTUSE = [(0.0, 0.0), (40.0, 0.0), (60.0, -20.0)]                           # a 45 degree bend the other way
HAIRPIN = [(0.0, 0.0), (40.0, 0.0), (45.0, 20.0), (-5.0, 20.0)]            # two bends that turn through more than 90 degrees together
