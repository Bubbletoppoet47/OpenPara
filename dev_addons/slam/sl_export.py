"""sl_export.py - writes a map to files other programs read (numpy only: no Qt).

    write_ply(path, points, intensity, R)     a binary .ply: x y z (metres, float32) and intensity (0-255); CloudCompare, MeshLab, Blender and the like open it
    write_xyz(path, points, intensity, R)     a text file, one point per line: x y z intensity
    write_path(path, times, poses, R)         the path of the rig as a .csv in the TUM form: time tx ty tz qx qy qz qw (one pose per line)
    read_ply(path)                            what write_ply wrote, back as (points, intensity) - for the tests and for checking a file

`R` is the turn applied to everything on the way out (see sl_core.up_rotation: it stands the map the right way up); None writes the map as it is.
"""
import os
import struct

import numpy as np

_PLY_HEAD = ("ply\nformat binary_little_endian 1.0\ncomment OpenPara scan map, metres\nelement vertex {n}\n"
             "property float x\nproperty float y\nproperty float z\nproperty uchar intensity\nend_header\n")


def _turned(points, R):
    p = np.asarray(points, np.float64).reshape(-1, 3)
    return p if R is None else p @ np.asarray(R, float).T


def write_ply(path, points, intensity=None, R=None):
    """Writes the points as a binary .ply.  Returns how many points were written."""
    p = _turned(points, R).astype("<f4")
    n = len(p)
    inten = np.zeros(n, np.uint8) if intensity is None else np.asarray(intensity, np.uint8).reshape(-1)
    if len(inten) != n:
        raise ValueError("there must be one intensity per point")
    rec = np.empty(n, dtype=[("x", "<f4"), ("y", "<f4"), ("z", "<f4"), ("i", "u1")])
    rec["x"], rec["y"], rec["z"], rec["i"] = p[:, 0], p[:, 1], p[:, 2], inten
    with open(path, "wb") as f:
        f.write(_PLY_HEAD.format(n=n).encode("ascii"))
        f.write(rec.tobytes())
    return n


def read_ply(path):
    """(points (N,3) float32, intensity (N,) uint8) from a .ply written by write_ply."""
    with open(path, "rb") as f:
        raw = f.read()
    end = raw.find(b"end_header\n")
    if end < 0 or not raw.startswith(b"ply"):
        raise ValueError("this is not a .ply file")
    head = raw[:end].decode("ascii", "replace")
    n = int([ln for ln in head.splitlines() if ln.startswith("element vertex")][0].split()[2])
    rec = np.frombuffer(raw, dtype=[("x", "<f4"), ("y", "<f4"), ("z", "<f4"), ("i", "u1")], count=n, offset=end + len(b"end_header\n"))
    return np.stack([rec["x"], rec["y"], rec["z"]], axis=1), rec["i"].copy()


def write_xyz(path, points, intensity=None, R=None):
    """Writes "x y z intensity" lines.  Returns how many points were written."""
    p = _turned(points, R)
    inten = np.zeros(len(p), np.uint8) if intensity is None else np.asarray(intensity, np.uint8).reshape(-1)
    with open(path, "w", encoding="ascii", newline="\n") as f:
        for i in range(0, len(p), 100000):
            blk = p[i:i + 100000]
            f.write("".join("%.4f %.4f %.4f %d\n" % (x, y, z, k) for (x, y, z), k in zip(blk, inten[i:i + 100000])))
    return len(p)


def _quat(R):
    """3x3 turn matrix -> (x, y, z, w)."""
    t = float(np.trace(R))
    if t > 0:
        s = np.sqrt(t + 1.0) * 2
        return ((R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s, s / 4)
    k = int(np.argmax(np.diag(R)))
    i, j, l = k, (k + 1) % 3, (k + 2) % 3
    s = np.sqrt(1.0 + R[i, i] - R[j, j] - R[l, l]) * 2
    q = [0.0, 0.0, 0.0, 0.0]
    q[i] = s / 4
    q[j] = (R[j, i] + R[i, j]) / s
    q[l] = (R[l, i] + R[i, l]) / s
    q[3] = (R[l, j] - R[j, l]) / s
    return tuple(q)


def write_path(path, times, poses, R=None):
    """Writes the path of the rig, one pose per line: time tx ty tz qx qy qz qw (the TUM trajectory form).  Returns how many poses were written."""
    P = np.asarray(poses, float).reshape(-1, 4, 4)
    Rt = np.eye(3) if R is None else np.asarray(R, float)
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("# time_s tx ty tz qx qy qz qw   (metres; the rig in the map)\n")
        for t, T in zip(np.asarray(times, float), P):
            q = _quat(Rt @ T[:3, :3])
            tr = Rt @ T[:3, 3]
            f.write("%.4f %.4f %.4f %.4f %.6f %.6f %.6f %.6f\n" % (t, tr[0], tr[1], tr[2], q[0], q[1], q[2], q[3]))
    return len(P)


def free_name(path):
    """`path`, or `path` with " (2)", " (3)" ... before its extension when a file of that name is there."""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f"{base} ({n}){ext}"):
        n += 1
    return f"{base} ({n}){ext}"
