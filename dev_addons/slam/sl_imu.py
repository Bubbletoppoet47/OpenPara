"""sl_imu.py - what the scan map takes from the IMU of a recording (numpy and scipy only: no Qt).

A raw recording of the Gimble holds, besides the LiDAR points, the L2's own IMU: how fast it turns (gyro, rad/s) and the push on it (accelerometer, m/s^2), both in the IMU's axes.  The scan
map uses it for two things:

    gravity   when the rig is held still or moves smoothly the accelerometer says which way is up.  Every scan then has a direction that the map's up must agree with, and that is what
              keeps a long run from tilting (the LiDAR alone has nothing to tell a slowly growing tilt from a real slope).
    turns     how far the rig turned between two scans, from the gyro.  Compared with how far the LiDAR placed it turned, this gives the way the IMU is mounted on the LiDAR (its axes are
              not known beforehand: see sl_graph.estimate_mounting), and says whether the IMU can be trusted at all in this recording.

No claim is made that the IMU is right: sl_graph checks that its turns agree with the LiDAR's before using any of it, and the summary says what was used.
"""
import math

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

MIN_SAMPLES = 20                     # fewer IMU samples than this and the recording is taken to have none
MAX_OUTSIDE_S = 0.5                  # a scan this far outside the time the IMU covers has no IMU data
G_SIGMA = 0.06                       # an accelerometer reading whose size is this share off the usual (the rig being pushed about) counts less


def _integrate(t, w):
    """Orientation at every sample from the angular rates: (n,4) quaternions x,y,z,w, the turn since the first sample (about the rig's own axes)."""
    n = len(t)
    q = np.zeros((n, 4))
    q[:, 3] = 1.0
    x, y, z, s = 0.0, 0.0, 0.0, 1.0
    tt = t.tolist()
    ww = w.tolist()
    for k in range(1, n):
        dt = tt[k] - tt[k - 1]
        if dt > 0.0:
            wx = 0.5 * (ww[k - 1][0] + ww[k][0])
            wy = 0.5 * (ww[k - 1][1] + ww[k][1])
            wz = 0.5 * (ww[k - 1][2] + ww[k][2])
            rate = math.sqrt(wx * wx + wy * wy + wz * wz)
            ang = rate * dt
            if ang > 1e-12:
                h = 0.5 * ang
                c, sn = math.cos(h), math.sin(h) / rate
                dx, dy, dz, dw = wx * sn, wy * sn, wz * sn, c
                nx = s * dx + x * dw + y * dz - z * dy
                ny = s * dy - x * dz + y * dw + z * dx
                nz = s * dz + x * dy - y * dx + z * dw
                ns = s * dw - x * dx - y * dy - z * dz
                m = math.sqrt(nx * nx + ny * ny + nz * nz + ns * ns)
                x, y, z, s = nx / m, ny / m, nz / m, ns / m
        q[k] = (x, y, z, s)
    return q


class ImuTrack:
    """The IMU of one recording, ready to be asked about a stretch of time (the recording's internal seconds, the same ones as its LiDAR packets)."""

    def __init__(self, t, w, a):
        t = np.asarray(t, float).reshape(-1)
        w = np.asarray(w, float).reshape(-1, 3)
        a = np.asarray(a, float).reshape(-1, 3)
        keep = np.isfinite(t) & np.isfinite(w).all(axis=1) & np.isfinite(a).all(axis=1)
        t, w, a = t[keep], w[keep], a[keep]
        order = np.argsort(t, kind="stable")
        t, w, a = t[order], w[order], a[order]
        if len(t) > 1:                                                    # strictly rising time (a repeated stamp is dropped)
            up = np.concatenate([[True], np.diff(t) > 0.0])
            t, w, a = t[up], w[up], a[up]
        self.t, self.w, self.a = t, w, a
        self._ca = np.concatenate([np.zeros((1, 3)), np.cumsum(a, axis=0)]) if len(t) else np.zeros((1, 3))
        self._slerp = None
        mag = np.linalg.norm(a, axis=1) if len(t) else np.zeros(0)
        self.g_ref = float(np.median(mag)) if len(mag) else 0.0           # the usual size of the reading: gravity, in whatever unit the IMU gives

    @classmethod
    def of(cls, rec):
        """The IMU of a bf_session.Recording, or None when it has none (or too few samples)."""
        t = getattr(rec, "imu_t", None)
        if t is None or len(t) < MIN_SAMPLES or getattr(rec, "imu_w", None) is None or getattr(rec, "imu_a", None) is None:
            return None
        tr = cls(t, rec.imu_w, rec.imu_a)
        return tr if len(tr.t) >= MIN_SAMPLES and tr.g_ref > 1e-6 else None

    def covers(self, t):
        return len(self.t) > 1 and self.t[0] - MAX_OUTSIDE_S <= t <= self.t[-1] + MAX_OUTSIDE_S

    def _orientation(self):
        if self._slerp is None:
            self._slerp = Slerp(self.t, Rotation.from_quat(_integrate(self.t, self.w)))
        return self._slerp

    def rotation_between(self, ta, tb):
        """How the IMU turned from time ta to time tb: the matrix R with  (axes at tb) = (axes at ta) @ R  - or None when that time is not covered."""
        if not (self.covers(ta) and self.covers(tb)):
            return None
        sl = self._orientation()
        ra, rb = sl(np.clip([ta, tb], self.t[0], self.t[-1]))
        return (ra.inv() * rb).as_matrix()

    def up_between(self, t0, t1):
        """(unit vector, weight 0..1): which way the accelerometer pushes on average over the stretch (when still, that is UP), and how far it can be trusted: 1 when what it reads is
        the usual size of gravity (the rig is not being accelerated), less as it differs.  (None, 0.0) when nothing is known."""
        if not (self.covers(t0) and self.covers(t1)) or len(self.t) < 2:
            return None, 0.0
        i = int(np.searchsorted(self.t, t0, "left"))
        j = int(np.searchsorted(self.t, t1, "left"))
        if j <= i:                                                        # no sample inside: the nearest one
            i = min(max(int(np.searchsorted(self.t, 0.5 * (t0 + t1))), 1), len(self.t) - 1)
            m = self.a[i]
        else:
            m = (self._ca[j] - self._ca[i]) / (j - i)
        r = float(np.linalg.norm(m))
        if r < 0.2 * self.g_ref:
            return None, 0.0
        off = (r - self.g_ref) / (G_SIGMA * self.g_ref)
        return m / r, float(1.0 / (1.0 + off * off))
