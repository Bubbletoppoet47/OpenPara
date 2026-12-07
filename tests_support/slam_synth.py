"""st_synth.py - a made-up room and a made-up walk through it, with the true path known: pictures and depth images the way the dataset has them, to test the program with.

A room with pillars and boxes is seen by a camera with the Gimble's lens that walks, turns and sways; every picture gets about 14,000 LiDAR dots (random pixels, noise of about a centimetre)
and a picture made of the colours and textures of the surfaces.  Not real data: it shows only that the maths finds a path it was not told.
"""
import math

import numpy as np

import lidar_calib as lc
import st_core as sc


def default_lens():
    K = [[241.449, 0.0, 295.583], [0.0, 240.603, 216.484], [0.0, 0.0, 1.0]]
    D = [0.2187587571358332, 0.5440303048785518, -0.5400908356610566, 0.20382236933660933]
    return lc.Fisheye(K, D, (640, 480), 64.02)


class World:
    """An inside box (the room) and boxes standing in it, axis aligned; y points down (floor at +1.4, ceiling at -1.6).
    With movers=True two person-sized boxes are added that are there only for a while: a "stayer" that stands to the left of the path for the first 1.6 s and is gone after, and a "crosser"
    that walks from left to right in front of the wall piece between 5 and 8 s."""

    def __init__(self, movers=False):
        self.movers = []
        if movers == "near":                                                                     # the two movers below, and a thin panel that stands 0.4 m in front of a wall piece from 1 s to 3 s
            movers = True
            near = {"lo": np.array([-5.9, -0.3, 6.45]), "hi": np.array([-5.0, 1.4, 6.6]), "vel": np.zeros(3), "t0": 1.0, "t1": 3.0, "colour": (40, 200, 120), "name": "panel"}
        else:
            near = None
        if movers:
            self.movers = [
                {"lo": np.array([-5.8, -0.3, 2.8]), "hi": np.array([-5.3, 1.4, 3.3]), "vel": np.zeros(3), "t0": 0.0, "t1": 1.6, "colour": (230, 60, 60), "name": "stayer"},
                {"lo": np.array([-6.0, -0.3, 5.8]), "hi": np.array([-5.5, 1.4, 6.3]), "vel": np.array([0.8, 0.0, 0.0]), "t0": 5.0, "t1": 8.0, "colour": (60, 60, 230), "name": "crosser"},
            ]
        if near is not None:
            self.movers.append(near)
        self.room = (np.array([-7.0, -1.6, -4.0]), np.array([7.0, 1.4, 16.0]))
        self.boxes = [
            (np.array([-3.0, -1.6, 4.0]), np.array([-2.4, 1.4, 4.6]), (200, 90, 80)),          # pillar
            (np.array([2.0, -1.6, 7.0]), np.array([2.6, 1.4, 7.6]), (90, 160, 200)),           # pillar
            (np.array([-1.0, 0.4, 9.0]), np.array([1.2, 1.4, 10.0]), (120, 200, 110)),         # a low box
            (np.array([6.0, -0.2, 11.0]), np.array([6.9, 1.4, 12.5]), (210, 190, 90)),         # a bigger one
            (np.array([-6.0, -1.6, 7.0]), np.array([-4.5, 1.4, 8.0]), (160, 110, 190)),        # a wall piece
            (np.array([0.0, -1.6, 13.0]), np.array([0.5, 1.4, 13.5]), (80, 80, 80)),           # a far pillar
        ]
        self.base = {"floor": (150, 140, 120), "ceiling": (225, 225, 225), "wall": (185, 175, 160)}

    def mover_boxes(self, t):
        """The boxes of the movers that are there at time t (seconds): (lo, hi, colour)."""
        out = []
        for m in self.movers:
            if t is not None and m["t0"] <= t < m["t1"]:
                shift = m["vel"] * (t - m["t0"])
                out.append((m["lo"] + shift, m["hi"] + shift, m["colour"]))
        return out

    def cast(self, o, d, t=None):
        """Rays from point o with directions d (N,3): -> (distance t (N,), colour (N,3) float).  Distance is inf when nothing is hit.  t = the time (s), for the movers."""
        d = np.asarray(d, float)
        n = len(d)
        t_best = np.full(n, np.inf)
        col = np.zeros((n, 3))
        lo, hi = self.room
        with np.errstate(divide="ignore", invalid="ignore"):
            inv = 1.0 / d
            t1 = (lo - o) * inv
            t2 = (hi - o) * inv
            tfar = np.where(d > 0, t2, t1)
            axis = np.argmin(tfar, axis=1)
            t_room = tfar[np.arange(n), axis]
        t_best = t_room.copy()
        floor = (axis == 1) & (d[:, 1] > 0)
        ceil = (axis == 1) & (d[:, 1] < 0)
        wall = axis != 1
        base = np.where(floor[:, None], np.array(self.base["floor"]), np.where(ceil[:, None], np.array(self.base["ceiling"]), np.array(self.base["wall"]))).astype(float)
        col = base.copy()
        for blo, bhi, c in list(self.boxes) + self.mover_boxes(t):
            with np.errstate(divide="ignore", invalid="ignore"):
                a1 = (blo - o) * inv
                a2 = (bhi - o) * inv
                tn = np.minimum(a1, a2).max(axis=1)
                tf = np.maximum(a1, a2).min(axis=1)
            ok = (tn <= tf) & (tf > 0) & (tn > 0.05) & (tn < t_best)
            t_best = np.where(ok, tn, t_best)
            col = np.where(ok[:, None], np.array(c, float), col)
        hit = o[None, :] + d * np.where(np.isfinite(t_best), t_best, 0)[:, None]
        tex = 0.5 + 0.5 * np.sin(hit[:, 0] * 6.0) * np.sin(hit[:, 2] * 5.0 + hit[:, 1] * 4.0)
        col = np.clip(col * (0.75 + 0.25 * tex[:, None]), 0, 255)
        return t_best, col


def trajectory(n, fps=8.0, speed=0.9, sway=True, seed=1):
    """n camera poses (the camera in the world, camera axes x right, y down, z forward): walks forward, turns right, walks, turns left, walks on (all inside the room, clear of the boxes)."""
    dt = 1.0 / fps
    psi, pos = 0.0, np.array([-4.5, 0.0, -3.0])
    poses = []
    for k in range(n):
        t = k * dt
        rate = 0.0
        if 7.0 <= t < 11.0:
            rate = math.radians(90.0) / 4.0
        elif 16.0 <= t < 20.0:
            rate = -math.radians(90.0) / 4.0
        psi += rate * dt
        fwd = np.array([math.sin(psi), 0.0, math.cos(psi)])
        pos = pos + fwd * speed * dt
        pitch = math.radians(2.5) * math.sin(2 * math.pi * t / 1.1) if sway else 0.0
        roll = math.radians(1.5) * math.sin(2 * math.pi * t / 1.7 + 1.0) if sway else 0.0
        zc = fwd
        yc0 = np.array([0.0, 1.0, 0.0])
        xc = np.cross(yc0, zc)
        xc /= np.linalg.norm(xc)
        yc = np.cross(zc, xc)
        R0 = np.stack([xc, yc, zc], axis=1)
        R = R0 @ sc.rot_exp(np.array([pitch, 0.0, roll]))
        T = np.eye(4)
        T[:3, :3] = R
        T[:3, 3] = pos + np.array([0.0, 0.03 * math.sin(2 * math.pi * t * 1.8), 0.0])
        poses.append(T)
    return np.array(poses)


def path_is_clear(poses, world, clearance=0.4):
    """True when the camera stays inside the room and at least `clearance` from every box."""
    lo, hi = world.room
    for T in poses:
        p = T[:3, 3]
        if np.any(p < lo + clearance) or np.any(p > hi - clearance):
            return False
        for blo, bhi, _c in world.boxes:
            if np.all(p > blo - clearance) and np.all(p < bhi + clearance):
                return False
    return True


class Walk:
    """The pictures of a made-up recording: depth images (uint16 mm) and pictures (uint8 RGB), made when asked for, with the true poses."""

    def __init__(self, n=160, lens=None, dots=14000, seed=3, rgb=True, movers=False, window_s=0.0, fps=8.0):
        self.window_s = float(window_s)                                                          # 0: every dot of a depth image is measured at the picture's own instant (the first, simplest world)
        self.fps = float(fps)                                                                    # > 0: a dot is measured at a random moment of the last window_s seconds, from where the rig was then
        self.lens = lens or default_lens()
        self.grid = sc.RayGrid(self.lens, 640, 480)
        self.world = World(movers=movers)
        self.poses = trajectory(n, seed=seed)
        self.dots = int(dots)
        self.rng = np.random.default_rng(seed)
        self.n = n
        self.want_rgb = rgb
        self._rays = self.grid.rays.reshape(-1, 3).astype(float)
        self._ok = np.flatnonzero(self.grid.ok.ravel())

    def depth_only(self, k):
        return self.frame(k, want_rgb=False)[0]

    def _depth_window(self, k, rng):
        """The depth image of picture k when its dots were measured over the last window_s seconds: each dot is cast from the rig's place at its own moment (and the movers are where they were
        then), and put into picture k's camera where it falls."""
        T = self.poses[k]
        back = max(int(round(self.window_s * self.fps)), 0)
        pick = rng.choice(self._ok, size=min(self.dots, len(self._ok)), replace=False)
        src = np.maximum(k - rng.integers(0, back + 1, size=len(pick)), 0)
        depth = np.zeros((480, 640), np.uint16)
        for j in np.unique(src):
            m = src == j
            Tj = self.poses[j]
            d = self._rays[pick[m]] @ Tj[:3, :3].T
            tt, _c = self.world.cast(Tj[:3, 3], d, j / self.fps)
            ok = np.isfinite(tt)
            if not ok.any():
                continue
            W = Tj[:3, 3] + d[ok] * tt[ok, None]
            Pk = (W - T[:3, 3]) @ T[:3, :3]
            uv, inside = self.grid.lens.project(Pk)
            z = Pk[:, 2] + rng.normal(0.0, 0.01, len(Pk))
            u = np.rint(uv[:, 0]).astype(np.int64)
            v = np.rint(uv[:, 1]).astype(np.int64)
            good = inside & (z > 0.2) & (z < 10.0) & (u >= 0) & (u < 640) & (v >= 0) & (v < 480)
            depth[v[good], u[good]] = np.clip(np.rint(z[good] * 1000.0), 1, 65535).astype(np.uint16)
        return depth

    def frame(self, k, want_rgb=None):
        T = self.poses[k]
        rng = np.random.default_rng(1000 + k)
        if self.window_s > 0:
            depth = self._depth_window(k, rng)
            return self._finish(k, T, depth, want_rgb)
        pick = rng.choice(self._ok, size=min(self.dots, len(self._ok)), replace=False)
        rc = self._rays[pick]
        t, _col = self.world.cast(T[:3, 3], rc @ T[:3, :3].T, k / 8.0)
        z = t * rc[:, 2] + rng.normal(0.0, 0.01, len(pick))
        keep = np.isfinite(z) & (z > 0.2) & (z < 10.0)
        depth = np.zeros(640 * 480, np.uint16)
        depth[pick[keep]] = np.clip(np.rint(z[keep] * 1000.0), 1, 65535).astype(np.uint16)
        depth = depth.reshape(480, 640)
        return self._finish(k, T, depth, want_rgb)

    def _finish(self, k, T, depth, want_rgb):
        if not (self.want_rgb if want_rgb is None else want_rgb):
            return depth, None
        allr = self._rays[self._ok]
        t2, col = self.world.cast(T[:3, 3], allr @ T[:3, :3].T, k / 8.0)
        img = np.zeros((640 * 480, 3), np.uint8)
        img[self._ok] = np.where(np.isfinite(t2)[:, None], col, 0).astype(np.uint8)
        return depth, img.reshape(480, 640, 3)


class FakeProject:
    """Stands in for st_project.Project over a Walk (one recording called "walk")."""

    def __init__(self, walk, fps=8.0):
        from st_project import Frame
        self.walk = walk
        self.name = "made-up walk"
        self.kind = "made-up"
        self.fingerprint = "made-up-walk"
        t0 = 1.8e9
        fr = [Frame(f"w{k:05d}", "walk", k + 1, t0 + k / fps, 640, 480, 0) for k in range(walk.n)]
        self.sessions = {"walk": fr}
        self._cache = {}

    def frames_of(self, s):
        return self.sessions[s]

    def count(self):
        return self.walk.n

    def seconds_of(self, s):
        return (self.walk.n - 1) / 8.0

    def read_depth(self, f):
        return self.walk.depth_only(f.index - 1)

    def read_picture(self, f):
        d, img = self.walk.frame(f.index - 1)
        return img if img is not None else np.zeros((480, 640, 3), np.uint8)

    def close(self):
        pass


def write_zip(walks, path, turns=0):
    """A zip of the Annotator's export kind ("gimble-folder-v2": index.json, images/<uid>.jpg, depth/<uid>.png, everything stored) holding one recording per entry of `walks` = {name: Walk}.
    With turns = 1 the pictures are stored turned a quarter clockwise, as the Annotator does for a picture turned there."""
    import io
    import json
    import zipfile
    from PIL import Image

    def png(a):
        b = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(a)).save(b, format="PNG")
        return b.getvalue()

    def jpg(a):
        b = io.BytesIO()
        Image.fromarray(np.ascontiguousarray(a)).save(b, format="JPEG", quality=92)
        return b.getvalue()
    images = []
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        for name, walk in walks.items():
            for k in range(walk.n):
                uid = f"{name[:6]}{k:05d}"
                d, img = walk.frame(k)
                if img is None:
                    img = np.zeros((480, 640, 3), np.uint8)
                npx = int((d > 0).sum())
                if turns:
                    d, img = np.rot90(d, -turns), np.rot90(img, -turns)
                h, w = (480, 640) if not turns % 2 else (640, 480)
                images.append({"uid": uid, "set": name, "sample_index": k + 1, "time_unix": 1.8e9 + k / 8.0, "width": 640, "height": 480, "has_depth": True,
                               "depth_pixels": npx, "quarter_turns_cw": int(turns)})
                z.writestr(f"images/{uid}.jpg", jpg(img))
                z.writestr(f"depth/{uid}.png", png(d))
        z.writestr("index.json", json.dumps({"format": "gimble-folder-v2", "images": images}))
    return path


def write_lens_file(lens, path):
    """A lens file the program reads (the Gimble's camera_lens.json kind)."""
    import json
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(lens.to_json(), fh)
    return path
