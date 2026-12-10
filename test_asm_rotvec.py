"""The rotation vector of a rotation matrix is accurate at every angle, half a turn included.

rotvec() used to take the angle from acos(trace): next to 180 degrees that loses half the digits, so a component turned over (a flipped part: very common) was placed
about 3e-8 rad off, and a turn within 1e-4 of half a turn up to 1e-3 rad.  A circle that should be seen exactly edge-on in a drawing then came out as a hair-thin
ellipse (the Top view of a truss with flipped plugs died on it).  Three copies of the conversion: asm_model.rotvec, the Constraint Lab's and pose_math.matrix_rotvec."""
import os, sys, tempfile, math
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_ud_")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "shared"), os.path.join(HERE, "dev_addons", "constraint_lab")]
import numpy as np
import asm_model as am
import asm_sub
import lab_engine as le
import pose_math as pmx

COPIES = (("asm_model.rotvec", am.rotvec), ("constraint lab rotvec", le.rotvec), ("pose_math.matrix_rotvec", pmx.matrix_rotvec))
n_ok = 0


def ok(cond, what):
    global n_ok
    assert cond, what
    n_ok += 1


def axis(rng):
    k = rng.normal(size=3)
    return k / np.linalg.norm(k)


rng = np.random.default_rng(11)
angles = [0.0, 1e-12, 1e-9, 1e-6, 1e-3, 0.5, 1.0, math.pi / 2, 2.0, 3.0, math.pi - 1e-2, math.pi - 1e-3, math.pi - 1e-4, math.pi - 1e-5, math.pi - 1e-6, math.pi - 1e-7,
          math.pi - 1e-8, math.pi - 1e-10, math.pi - 1e-12, math.pi]
angles += [math.radians(a) for a in range(0, 181, 5)]                      # the angles a user types (80, 120, 180 ...)
angles += list(rng.uniform(0.0, math.pi, 200))
worst = {nm: 0.0 for nm, _f in COPIES}
tiny = {nm: 0.0 for nm, _f in COPIES}
for th in angles:
    for _ in range(10):
        R = am.rodrigues(axis(rng) * th)
        for nm, f in COPIES:
            rv = f(R)
            ang = float(np.linalg.norm(rv))
            ok(0.0 <= ang <= math.pi + 1e-12, (nm, th, ang))                # an angle from 0 to 180 degrees, the same way round
            R2 = am.rodrigues(rv)
            d = float(np.abs(R - R2).max())
            if th > 1e-8:
                worst[nm] = max(worst[nm], d)
            else:                                                            # a turn under a nanoradian is no turn (the old cutoff stays): the matrix is off by that turn at most
                tiny[nm] = max(tiny[nm], d)
for nm, w in worst.items():
    ok(w < 1e-12, f"{nm}: the matrix of its rotation vector is off by {w:.2e}")            # before: up to 1e-3 next to half a turn
    ok(tiny[nm] < 2e-9, nm)
    print(f"ok  {nm}: round trip matrix -> rotation vector -> matrix, worst entry off by {w:.1e}")

# the vector itself, not only its matrix: away from half a turn it is the very vector that made the matrix
for nm, f in COPIES:
    for _ in range(300):
        rv = axis(rng) * rng.uniform(1e-3, math.pi - 1e-3)
        ok(np.abs(f(am.rodrigues(rv)) - rv).max() < 1e-12, nm)
    ok(np.allclose(f(np.eye(3)), 0.0), nm)
    ok(np.allclose(f(am.rodrigues([0.3, -0.2, 0.1])), [0.3, -0.2, 0.1], atol=1e-14), nm)
print("ok  the vector that made the matrix comes back (away from 180 degrees), the identity gives zero")

# exactly half a turn, either way round: the same rotation
for nm, f in COPIES:
    k = np.array([0.0871557427476582, 0.9961946980917455, 0.0])
    R = am.rodrigues(k * math.pi)
    rv = f(R)
    ok(abs(np.linalg.norm(rv) - math.pi) < 1e-12 and abs(abs(np.dot(rv / np.linalg.norm(rv), k)) - 1) < 1e-12, (nm, rv))
    ok(np.abs(am.rodrigues(rv) - R).max() < 1e-12, nm)
print("ok  half a turn about a tilted axis")

# a matrix a hair off a true rotation (a solver result carries 1e-12 or so) does not blow up
for nm, f in COPIES:
    R = am.rodrigues(axis(rng) * 2.5) + rng.normal(size=(3, 3)) * 1e-12
    rv = f(R)
    ok(np.all(np.isfinite(rv)) and abs(np.linalg.norm(rv) - 2.5) < 1e-9, nm)
print("ok  a matrix 1e-12 off a rotation")

# placing: a solid turned over (180 degrees about an axis lying in the XY plane, 5 degrees off Y: the apex plugs of a truss) keeps its circles exactly edge-on to the Z axis
from build123d import Cylinder
cyl = Cylinder(5.0, 20.0)                                                      # circles in planes z = +-10: their normals are +-Z
for deg in (180.0, 179.9999999, 90.0, 80.0, 120.0):
    k = np.array([math.sin(math.radians(5.0)), math.cos(math.radians(5.0)), 0.0])
    M = np.eye(4); M[:3, :3] = am.rodrigues(k * math.radians(deg)); M[:3, 3] = [10.0, 20.0, 30.0]
    placed = asm_sub.place(cyl, M)
    Rm = M[:3, :3]
    want = Rm @ np.array([0.0, 0.0, 1.0])
    for e in placed.edges():
        if e.geom_type.name == "CIRCLE":
            nrm = np.array(tuple(e.normal()))
            ok(min(np.abs(nrm - want).max(), np.abs(nrm + want).max()) < 1e-12, (deg, nrm, want))     # before: 3e-8 off at 180 degrees
print("ok  asm_sub.place keeps the circles of a turned-over solid true (180, 179.9999999, 90, 80, 120 degrees)")

print(f"ALL OK ({n_ok} checks)")
os._exit(0)
