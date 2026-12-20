"""chain_view.py - the 3D view of the Chain Generator: the input assembly (faded so that the chain is easy to see), the rough path with its control points, the pins, the floor and the links.

The links drawn are the ones the window has: the live chain (moving as the physics moves it), the locked ones, or - when the physics is not there - the links where the path starts them.  The
live links are not made again for each step: their meshes are made once (draw) and each step only moves their points (update_live).  The view takes the part window's mouse - middle drag turns,
Ctrl + middle pans, Shift + middle zooms, the wheel zooms toward the cursor - and its view cube; F (the main window's Zoom to Fit) fits the model.  Left- and right-drag work on the links, as
in the assembly (KeyDragHook).  A click in the view while a pick is armed (a path point) takes the point on the surface of the input that is under the cursor, or, where there is none, on the
floor plane (or the plane z = 0).  Nothing in this file decides what a click does: the window (chain_tab.py) does."""
import math
import time

import numpy as np
from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget, QWidgetAction

import paths
import chain_core as cc
import chain_drag as D
import chain_solver as cs
import ui_kit as K
import view3d
import viewpick

try:
    import navview                           # the part window's mouse in a plain pyvista view
except Exception:                            # noqa: BLE001
    navview = None

LOCK_COL = (0.55, 0.60, 0.68)
LIVE_COL = (0.95, 0.62, 0.18)
PATH_COL = (0.17, 0.49, 0.91)
KEY_COL = (0.0, 0.54, 0.48)                           # a held link (a pin or a lock): teal
START_COL = (0.96, 0.75, 0.40)                        # the links before they are solved: the live colour, lighter
PIN_COL = (0.85, 0.15, 0.15)
BAD_COL = (0.86, 0.16, 0.16)                          # a link where the path bends more than two links ever can
SEL_COL = (0.30, 0.68, 0.95)                          # the picked link (a halo round it)
GHOST_COL = (0.23, 0.29, 0.39)                        # the path as it was before the last change of a link or a point (dashed)
LOCKPIN_COL = (0.0, 0.54, 0.48)                       # a locked link: teal (a pin is red)
FLOOR_COL = (0.60, 0.80, 0.62)
FADE = 0.35
SETTINGS_KEYS = (("input", "The input assembly", "1", "Draws the assembly the chain touches"), ("fade", "Fade the input", "0", "Draws the input faded so that the chain is easier to see"),
                 ("path", "The path and its points", "1", "The line you laid and its points"), ("links", "The links", "1", "Draws the links of the chain"),
                 ("pins", "Pins", "1", "Where the chain is held"),
                 ("floor", "The floor", "1", "The plane the chain rests on, when it is on"))
HALO = 1.12                                           # the picked link's halo: the link, this much larger


def to_poly(V, F):
    import pyvista as pv
    return pv.PolyData(np.asarray(V, float), np.hstack([np.full((len(F), 1), 3), np.asarray(F, np.int64)]).ravel())


def line_poly(P):
    import pyvista as pv
    P = np.asarray(P, float).reshape(-1, 3)
    m = pv.PolyData()
    m.points = P
    m.lines = np.hstack([[len(P)], np.arange(len(P))])
    return m


def dashed_poly(P, on, off, per=6):
    """The polyline P cut into dashes `on` long with gaps `off` (same units as P), as one mesh of short lines; None when P has no length."""
    import pyvista as pv
    P = np.asarray(P, float).reshape(-1, 3)
    arc = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    if len(P) < 2 or arc[-1] <= 1e-9 or on <= 0:
        return None
    pts, lines, u = [], [], 0.0
    while u < arc[-1]:
        ss = np.linspace(u, min(u + on, arc[-1]), per)
        seg = np.column_stack([np.interp(ss, arc, P[:, k]) for k in range(3)])
        lines.append([len(seg)] + list(range(len(pts), len(pts) + len(seg))))
        pts.extend(seg)
        u += on + off
    m = pv.PolyData(np.array(pts))
    m.lines = np.hstack(lines).astype(np.int64)
    return m


_TEMPLATES = {}


def template(lk):
    """(V0, F0, N0) of the link part as the window draws it: the vertices, the triangles and the unit normal of each vertex, centred at the origin (x along the link, y across, z its normal)."""
    key = (round(float(lk["d"]), 6), round(float(lk["li"]), 6), round(float(lk["wi"]), 6), bool(lk["stud"]))
    t = _TEMPLATES.get(key)
    if t is None:
        V0, F0 = cc.link_triangles(lk["d"], lk["li"], lk["wi"], lk["stud"])
        m = to_poly(V0, F0).compute_normals(cell_normals=False, point_normals=True, split_vertices=False, inplace=False)
        t = (np.asarray(V0, float), np.asarray(F0, np.int64), np.asarray(m.point_data["Normals"], float))
        if len(_TEMPLATES) > 8:
            _TEMPLATES.clear()
        _TEMPLATES[key] = t
    return t


def mats_of(Q):
    """(n, 3, 3) rotation matrices of quaternions (x, y, z, w): R[:, :, 0] is the direction of a link, R[:, :, 2] its normal."""
    Q = np.asarray(Q, float).reshape(-1, 4)
    Q = Q / np.maximum(np.linalg.norm(Q, axis=1), 1e-12)[:, None]
    x, y, z, w = Q.T
    R = np.empty((len(Q), 3, 3))
    R[:, 0, 0], R[:, 0, 1], R[:, 0, 2] = 1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)
    R[:, 1, 0], R[:, 1, 1], R[:, 1, 2] = 2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)
    R[:, 2, 0], R[:, 2, 1], R[:, 2, 2] = 2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)
    return R


def group_points(tpl, R, X, idx, scale=1.0):
    V0, _F0, N0 = tpl
    V = (np.einsum("nij,mj->nmi", R[idx], V0 * scale) + X[idx][:, None, :]).reshape(-1, 3)
    N = np.einsum("nij,mj->nmi", R[idx], N0).reshape(-1, 3)
    return V, N


def group_mesh(tpl, R, X, idx, scale=1.0):
    """(mesh, normals array) of the links `idx` merged into one mesh whose point normals are the links' own (so that moving the points needs no new normals to be computed)."""
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    F0 = tpl[1]
    V, N = group_points(tpl, R, X, idx, scale)
    F = (F0[None, :, :] + (np.arange(len(idx)) * len(tpl[0]))[:, None, None]).reshape(-1, 3)
    m = to_poly(V, F)
    arr = numpy_to_vtk(np.ascontiguousarray(N), deep=True)
    arr.SetName("Normals")
    m.GetPointData().SetNormals(arr)
    return m, vtk_to_numpy(m.GetPointData().GetNormals())


def move_group(tpl, g, R, X):
    V, N = group_points(tpl, R, X, g["idx"], g["scale"])
    m = g["mesh"]
    m.points[:] = V
    g["nrm"][:] = N
    m.GetPoints().Modified()
    m.GetPointData().GetNormals().Modified()
    m.Modified()


class ChainView(QWidget):
    """A pyvista view with the Show bar over it; if the view cannot start, a label says so."""

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.plotter = self.navview = self.nav = self.hook = None
        self.mode = None                                     # "path" / "pin" / "dir": what a click takes now (None: nothing)
        self.groups = []                                     # [(actor, mesh)] of the input's surfaces
        self.fit_bounds = None
        self.drag = None                                     # a drag of a link that is going on (chain_drag.KeyDrag)
        self.drag_hook = None
        self.live = None                                     # the meshes of the links that update_live moves (see build_links)
        self.dots = None                                     # (mesh, actor) of the red dots of the pins
        self.shadow_items = []
        self.last_t = 0.0
        qs = paths.qsettings()
        self.vis = {k: qs.value("chain_show_" + k, d) in ("1", 1, True, "true") for k, _l, d, _t in SETTINGS_KEYS}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.make_bar())
        try:
            from pyvistaqt import QtInteractor
            self.plotter = QtInteractor(self)
            K.view_background(self.plotter)
            try:
                self.plotter.renderer.enable_lightkit()
                self.plotter.enable_anti_aliasing("fxaa")
            except Exception:                                                # noqa: BLE001
                pass
            lay.addWidget(self.plotter.interactor, 1)
            self.shadow = view3d.Shadow(self.plotter)
            self.lighting = view3d.Lighting(self.plotter)
            self.hook = viewpick.ClickHook(self.plotter, self.on_click)
            if navview is not None:
                try:
                    self.navview = navview.attach(self.plotter, cube=True)    # installed last: it sees the mouse first.  The cube is the part window's (top right, with its arrows and Home)
                    self.nav = self.navview.hook
                except Exception:                                            # noqa: BLE001
                    self.navview = self.nav = None
            self.drag_hook = KeyDragHook(self)                                # installed after the others: it sees the mouse first, as the assembly's drag hook does
        except Exception as ex:                                              # noqa: BLE001
            lay.addWidget(QLabel(f"The 3D view could not start: {ex}"))

    # ------------------------------------------------------------------ the bar over the view
    def make_bar(self):
        bar = QWidget()
        bar.setObjectName("showbar")
        bar.setStyleSheet("#showbar{background:#cfd9ea; border:none;}")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(6, 3, 6, 0)
        bl.addStretch(1)
        sb = QToolButton()
        sb.setText("Show  ▾")
        sb.setToolTip("Choose what is drawn in the view (tick as many as you like; click elsewhere to close)")
        sb.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        sb.setStyleSheet("QToolButton{background:rgba(255,255,255,170); border:1px solid #8fa6c8; border-radius:9px; padding:2px 14px; color:#1d2a44;}"
                         "QToolButton:hover{background:rgba(255,255,255,240);} QToolButton::menu-indicator{image:none;}")
        sm = QMenu(sb)
        self.show_checks = {}
        for key, label, _d, tip in SETTINGS_KEYS:
            cbx = QCheckBox(label)
            cbx.setChecked(self.vis[key])
            cbx.setToolTip(tip)
            cbx.setStyleSheet("QCheckBox{padding:4px 14px 4px 10px;} QCheckBox:hover{background:#dbe8fa;}")
            cbx.toggled.connect(lambda on, k=key: self.set_show(k, on))
            wa = QWidgetAction(sm)
            wa.setDefaultWidget(cbx)
            sm.addAction(wa)
            self.show_checks[key] = cbx
        sb.setMenu(sm)
        bl.addWidget(sb)
        bl.addStretch(1)
        self.hint = QLabel("")
        self.hint.setStyleSheet("color:#1d2a44; padding-right:6px;")
        bl.addWidget(self.hint)
        bar.setFixedHeight(28)
        return bar

    def set_show(self, key, on):
        self.vis[key] = bool(on)
        paths.qsettings().setValue("chain_show_" + key, "1" if on else "0")
        self.tab.refresh_view(fit=False)

    def set_mode(self, mode, hint=""):
        """What a click takes: "path", "pin", "dir" (the direction of a lock) or None."""
        self.mode = mode
        self.hint.setText(hint if mode else "")

    def set_view(self, which):
        if self.plotter is None:
            return
        try:
            {"iso": self.plotter.view_isometric, "xy": self.plotter.view_xy, "xz": self.plotter.view_xz, "yz": self.plotter.view_yz, "fit": self.fit_view}[which]()
            self.plotter.render()
        except Exception:                                                    # noqa: BLE001
            pass

    def fit_view(self):
        """The model (the input, the path and the links) fills the view from the direction it looks now: the same fit as the part and assembly windows' Zoom to Fit (F)."""
        b = self.fit_bounds
        if b is not None:
            view3d.fit_box(self.plotter, (b[0], b[2], b[4]), (b[1], b[3], b[5]), 1.25)
        else:
            self.plotter.reset_camera()

    def zoom_fit(self):
        if self.plotter is not None:
            self.fit_view()
            self.plotter.render()

    def add_edges(self, pl, b):
        """The lines of a body, as the assembly window draws them over its parts: sharp edges dark, tangent ones light."""
        try:
            import motionlines
            import outlines
            import settings
            polys, sharp = b.edges()
            ml = motionlines.build(polys, sharp)
            if ml is None:
                return
            ea = pl.add_mesh(ml, scalars="rgb", rgb=True, line_width=outlines.WIDTH_PER_LINE_PX * settings.get("line_px"), pickable=False, reset_camera=False)
            try:
                pp = settings.PULL_PX                                        # lines pulled a little towards the viewer, so a joint between two parts shows its line
                ea.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(-pp, -pp)
            except Exception:                                                # noqa: BLE001
                pass
        except Exception:                                                    # noqa: BLE001
            pass

    # ------------------------------------------------------------------ drawing
    @view3d.one_draw                                         # drawn once at the end, not after every piece (AUD-2)
    def draw(self, fit=False):
        """Draw everything again: the input, the floor, the path and its points, the pins and the links."""
        pl = self.plotter
        if pl is None:
            return
        tab = self.tab
        try:
            try:
                cam = None if fit else pl.camera_position
            except Exception:                                                # noqa: BLE001
                cam = None
            pl.clear()
            pl.add_axes()
            self.groups = []
            allb = []
            sc = tab.scene
            shadow = []
            if sc is not None and self.vis["input"]:
                for b in sc.bodies:
                    V, F = b.mesh()
                    if not len(F):
                        continue
                    m = to_poly(V, F)
                    ignored = b.id in (tab.p["contacts"].get("ignore") or [])
                    faded = self.vis["fade"]
                    opa = 0.12 if ignored else b.opacity * (FADE if faded else 1.0)
                    if view3d.shading_on():                                  # the shaded look of the part and assembly windows: smooth normals, Phong
                        try:
                            m.cell_data["face"] = b.face_ids()
                            view3d.smooth_normals(m, np.asarray(m.cell_data["face"]))
                        except Exception:                                    # noqa: BLE001
                            pass
                    a = pl.add_mesh(m, color=tuple(b.color) if b.color else view3d.part_rgb(), opacity=opa, smooth_shading=False, pickable=True, show_edges=False,
                                    reset_camera=False, **view3d.surface_style())
                    if view3d.shading_on():
                        try:
                            a.prop.interpolation = "Phong"
                        except Exception:                                    # noqa: BLE001
                            pass
                    self.groups.append((a, m))
                    if not ignored and not faded:
                        self.add_edges(pl, b)
                    shadow.append((m, None))
                    allb.append(np.array(m.bounds, float))
            pts = np.array(tab.p["path"]["points"], float).reshape(-1, 3)
            if len(pts):
                allb.append(np.array([pts[:, 0].min(), pts[:, 0].max(), pts[:, 1].min(), pts[:, 1].max(), pts[:, 2].min(), pts[:, 2].max()]))
            size = max(max((b[1::2] - b[0::2]).max() for b in allb) if allb else 100.0, 40.0)
            if self.vis["path"] and len(pts) >= 2:
                ghost = getattr(tab, "ghost", None)
                if ghost is not None and len(ghost) >= 2:
                    try:
                        li0 = cc.link_params(tab.p)["li"]
                    except cc.ChainError:
                        li0 = 20.0
                    gm = dashed_poly(ghost, 0.55 * li0, 0.35 * li0)
                    if gm is not None:
                        pl.add_mesh(gm, color=GHOST_COL, line_width=2.5, pickable=False, reset_camera=False)
                try:
                    pl.add_mesh(line_poly(cc.path_polyline(tab.p)), color=PATH_COL, line_width=3, pickable=False, reset_camera=False)
                except cc.ChainError:
                    pass
                import pyvista as pv
                pl.add_mesh(pv.PolyData(pts), color=PATH_COL, point_size=11, render_points_as_spheres=True, pickable=False, reset_camera=False)
            self.dots = None
            if self.vis["pins"]:
                self.draw_pins(pl, tab)
            fl = tab.p["contacts"].get("floor", {})
            if self.vis["floor"] and fl.get("on"):
                import pyvista as pv
                c = np.mean([(b[0::2] + b[1::2]) / 2 for b in allb], axis=0) if allb else np.zeros(3)
                pl.add_mesh(pv.Plane(center=(c[0], c[1], float(fl.get("z", 0.0))), direction=(0, 0, 1), i_size=size * 1.6, j_size=size * 1.6), color=FLOOR_COL, opacity=0.35,
                            pickable=False, reset_camera=False)
            self.live = None
            got = tab.poses() if self.vis["links"] else None
            if got is not None:
                self.build_links(pl, tab, got[0], got[1], got[2], shadow, allb)
            if self.vis["path"] and tab.step == "chain":
                self.draw_drag_axis(pl, tab)
            self.fit_bounds = None
            if allb:
                bb = np.array(allb)
                self.fit_bounds = (bb[:, 0].min(), bb[:, 1].max(), bb[:, 2].min(), bb[:, 3].max(), bb[:, 4].min(), bb[:, 5].max())
            self.lighting.apply(float(size))
            if self.drag is None:                                            # (not while a handle is dragged: the shadow is made again when it is let go)
                try:
                    self.shadow.update(shadow)
                except Exception:                                            # noqa: BLE001
                    pass
            self.shadow_items = shadow
            if fit or cam is None:
                self.set_view("iso")
                self.fit_view()
            else:
                pl.camera_position = cam
            pl.render()
        except Exception:                                                    # noqa: BLE001
            import traceback
            tab.last_view_error = traceback.format_exc()

    # ------------------------------------------------------------------ the links
    def build_links(self, pl, tab, X, Q, kind, shadow, allb):
        """The links as meshes that update_live moves: one mesh for the free links, one for the held ones (teal), and a halo round the picked one.  A locked chain is grey."""
        try:
            lk = cc.link_params(tab.p)
        except cc.ChainError:
            return
        tpl = template(lk)
        n = len(X)
        R = mats_of(Q)
        try:
            held = {int(k) % n for k in cc.held_links(tab.p, n)}
        except cc.ChainError:
            held = set()
        free = np.array([i for i in range(n) if i not in held], int)
        keys = np.array(sorted(held), int)
        base = {"live": LIVE_COL, "start": START_COL, "locked": LOCK_COL}[kind]
        groups = []
        for idx, col in ((free, base), (keys, LOCK_COL if kind == "locked" else KEY_COL)):
            if not len(idx):
                continue
            m, nrm = group_mesh(tpl, R, X, idx)
            a = pl.add_mesh(m, color=col, smooth_shading=True, pickable=False, reset_camera=False, ambient=0.3, diffuse=0.8, specular=0.45, specular_power=30)
            groups.append({"idx": idx, "mesh": m, "nrm": nrm, "scale": 1.0, "actor": a})
            shadow.append((m, None))
            allb.append(np.array(m.bounds, float))
        sl = getattr(tab, "sel_link", None)
        if sl is not None and 0 <= sl < n:                                    # the picked link: a halo a little larger than the link
            idx = np.array([sl], int)
            m, nrm = group_mesh(tpl, R, X, idx, HALO)
            a = pl.add_mesh(m, color=SEL_COL, opacity=0.5, smooth_shading=True, pickable=False, reset_camera=False)
            groups.append({"idx": idx, "mesh": m, "nrm": nrm, "scale": HALO, "actor": a})
        self.live = {"tpl": tpl, "n": n, "groups": groups}

    def update_live(self, X, Q):
        """The links have moved: their meshes take the new poses (the points are written in place, so nothing is made again) and the view is drawn."""
        lv = self.live
        if lv is None or self.plotter is None or len(X) != lv["n"]:
            return
        try:
            R = mats_of(Q)
            for g in lv["groups"]:
                move_group(lv["tpl"], g, R, X)
            self.update_pins()
            self.plotter.render()
        except Exception:                                                    # noqa: BLE001
            import traceback
            self.tab.last_view_error = traceback.format_exc()

    def refresh_shadow(self):
        """The soft shadow under the model again (made when the chain comes to rest, not at each step)."""
        try:
            self.shadow.update(self.shadow_items)
        except Exception:                                                    # noqa: BLE001
            pass

    def draw_pins(self, pl, tab):
        """A red dot at the held end of each pin; update_pins moves them while a pin is dragged."""
        import pyvista as pv
        P = self.pin_points(tab)
        if len(P):
            m = pv.PolyData(P)
            a = pl.add_mesh(m, color=PIN_COL, point_size=15, render_points_as_spheres=True, pickable=False, reset_camera=False)
            self.dots = (m, a)

    @staticmethod
    def pin_points(tab):
        try:
            held = cc.pins_mm(tab.p)
        except cc.ChainError:
            held = []
        pp = [h["P"] for h in held if h["mode"] == "pin"]
        return np.array(pp, float).reshape(-1, 3)

    def update_pins(self):
        d = getattr(self, "dots", None)
        if d is None:
            return
        P = self.pin_points(self.tab)
        if len(P) == d[0].n_points:
            d[0].points[:] = P
            d[0].GetPoints().Modified()
            d[0].Modified()

    # ------------------------------------------------------------------ the axis a drag is held to
    def draw_drag_axis(self, pl, tab):
        """While X, Y or Z holds a drag: a line through the picked link along that axis."""
        if self.drag is None or self.drag.lock is None:
            return
        c = tab.sel_centre()
        if c is None:
            return
        a = np.eye(3)[self.drag.lock]
        L = 0.6 * float(pl.camera.GetDistance())
        pl.add_mesh(line_poly(np.array([c - a * L, c + a * L])), color=D.AXIS_COLORS[self.drag.lock], line_width=3, pickable=False, reset_camera=False)

    # ------------------------------------------------------------------ picking and dragging links
    def ed(self):
        """What turns a pixel into a ray and a point into a pixel (None when the view could not start)."""
        if self.plotter is None or navview is None:
            return None
        return self.navview.ed if self.navview is not None else navview.ViewEd(self.plotter)

    def can_drag(self):
        return self.plotter is not None and self.ed() is not None and self.mode is None and self.tab.drag_ok()

    def link_at(self, x, y):
        """The index of the link whose centre is nearest to the pixel, if it lies within about half a link of it on the screen, else None."""
        xs = self.tab.link_centres()
        ed = self.ed()
        if ed is None or xs is None or not len(xs):
            return None
        try:
            li = cc.link_params(self.tab.p)["li"]
            _d, right, _u = D.view_vectors(self.plotter.camera)
        except Exception:                                                    # noqa: BLE001
            return None
        scr = ed.to_screen(xs)
        reach = np.maximum(10.0, np.linalg.norm(ed.to_screen(xs + right * 0.55 * li) - scr, axis=1))
        dist = np.linalg.norm(scr - np.array([x, y], float), axis=1)
        ok = np.nonzero(dist <= reach)[0]
        return int(ok[np.argmin(dist[ok] / reach[ok])]) if len(ok) else None

    def side_at(self, i, x, y):
        """-1 when the pixel is nearer the end of link i that points to the start of the chain, +1 when it is nearer the other end; None when that cannot be told."""
        got = self.tab.link_frame(i)
        ed = self.ed()
        if got is None or ed is None:
            return None
        c, d = got
        try:
            half = cc.link_params(self.tab.p)["len"] / 2.0
            a, b = ed.to_screen(np.array([c - d * half, c + d * half]))
        except Exception:                                                    # noqa: BLE001
            return None
        q = np.array([x, y], float)
        return -1 if np.linalg.norm(a - q) <= np.linalg.norm(b - q) else 1

    def drag_begin(self, x, y, kind):
        """A drag of a link starts at the pixel: the link under it is picked, and then moved or rotated by what follows.  False when there is none (the press is left alone)."""
        i = self.link_at(x, y)
        if i is None:
            return False
        ed = self.ed()
        kd = self.tab.link_drag_begin(i, kind)
        if kd is None:
            return False
        pt, v, f = kd
        self.drag = D.KeyDrag(kind, pt, v, f, x, y, D.view_vectors(self.plotter.camera), ed.ray, ed.to_screen)
        self.last_t = 0.0
        d0 = self.tab.drag0 or {}
        self.tab.say(self.drag.say() + ("  The link is now a lock." if d0.get("made_lock") else "  The pin stays: this turns the link about its pin." if d0.get("pin_turn") else ""))
        return True

    def drag_move(self, x, y, axis=None, force=False):
        """The mouse (or a key) moved during a drag: the link follows, at most about 14 times a second (the last place is used when the button is let go)."""
        dr = self.drag
        if dr is None:
            return
        before = dr.lock
        dr.step(x, y, axis)
        if dr.lock != before:
            self.tab.say(dr.say())
            force = True
        now = time.monotonic()
        if force or now - self.last_t >= 0.07:
            self.last_t = now
            self.tab.link_drag_apply(*dr.cur)

    def drag_end(self, commit=True):
        dr, self.drag = self.drag, None
        if dr is None:
            return
        if commit:
            self.tab.link_drag_apply(*dr.cur)
        self.tab.link_drag_end(commit)
        if commit:
            self.tab.say(self.tab.IDLE_HINT)
        self.refresh_shadow()

    # ------------------------------------------------------------------ picking
    def ray(self, x, y):
        o, d = self.navview.ed.ray(x, y)
        return o, d / max(1e-12, float(np.linalg.norm(d)))

    def point_at(self, x, y):
        """The point under the pixel: on the input's surface, or else on the floor plane (z = 0 when there is no floor); None when the ray misses both."""
        if self.plotter is None or self.navview is None:
            return None
        if self.groups:
            got = viewpick.pick_among(self.plotter, x, y, [a for a, _m in self.groups])
            if got is not None:
                return np.array(got[0], float)
        o, d = self.ray(x, y)
        fl = self.tab.p["contacts"].get("floor", {})
        z0 = float(fl.get("z", 0.0)) if fl.get("on") else 0.0
        if abs(d[2]) < 1e-9:
            return None
        t = (z0 - o[2]) / d[2]
        return None if t < 0 else o + d * t

    def on_click(self, x, y):
        if self.mode is None:
            return
        pt = self.point_at(x, y)
        if pt is not None:
            self.tab.view_picked(self.mode, pt)


class KeyDragHook(QObject):
    """Dragging links in the Chain view as components are dragged in the assembly (assembly.DragHook): left-drag moves the link under the cursor, right-drag rotates it; hold X, Y or Z during
    the drag to keep to that axis (a move slides along it, a rotation turns about it) while the key is held; Esc cancels the drag.  A press that does not move is a plain click: it picks the
    link under it.  The middle button still moves the view.  It does nothing while a click is being waited for (a new point, a new place), outside the Chain step, and while the chain is locked."""

    AXIS_KEYS = {Qt.Key.Key_X: 0, Qt.Key.Key_Y: 1, Qt.Key.Key_Z: 2}
    THRESH = 4.0

    def __init__(self, view):
        super().__init__(view.plotter)
        self.view = view
        self.press = None                 # {"btn", "x", "y"} of a button that is down
        self.on = False                   # a drag is going on
        self.held = []                    # X / Y / Z keys that are down, in the order pressed
        self.last = (0.0, 0.0)
        self.cancelled = False
        try:
            from PyQt6.QtWidgets import QWidget as _W
            for w in [view.plotter] + list(view.plotter.findChildren(_W)):
                w.installEventFilter(self)
        except Exception:                                                    # noqa: BLE001
            pass

    @staticmethod
    def xy(obj, ev):
        r = obj.devicePixelRatioF()
        p = ev.position()
        return p.x() * r, (obj.height() - p.y() - 1) * r

    def axis(self):
        return self.held[-1] if self.held else None

    def kind_for(self, btn):
        if btn == Qt.MouseButton.RightButton:
            return "rotate"
        return "move"

    def finish(self, commit=True):
        was, self.on = self.on, False
        if was:
            self.view.drag_end(commit)
        self.press = None

    def eventFilter(self, obj, ev):
        v = self.view
        try:
            t = ev.type()
            if t in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and not ev.isAutoRepeat():
                k = ev.key()
                if k in self.AXIS_KEYS:
                    ax = self.AXIS_KEYS[k]
                    if t == QEvent.Type.KeyPress:
                        if ax in self.held:
                            self.held.remove(ax)
                        self.held.append(ax)
                    elif ax in self.held:
                        self.held.remove(ax)
                    if self.on:                                            # the lock comes and goes at once, without moving the mouse
                        v.drag_move(self.last[0], self.last[1], self.axis())
                elif k == Qt.Key.Key_Escape and t == QEvent.Type.KeyPress and self.on:
                    self.cancelled = True
                    self.finish(commit=False)
                return False
            if t == QEvent.Type.FocusOut:
                self.held.clear()
                return False
            if not v.can_drag():
                return False
            if t == QEvent.Type.MouseButtonPress and ev.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
                x, y = self.xy(obj, ev)
                cube = getattr(v.nav, "cube", None)
                if cube is not None and cube.hit(x, y) is not None:               # a press on the view cube is the cube's
                    return False
                self.press = {"btn": ev.button(), "x": x, "y": y}
                self.on, self.cancelled, self.last = False, False, (x, y)
                try:
                    obj.setFocus()                                         # so that X / Y / Z reach this hook
                except Exception:                                          # noqa: BLE001
                    pass
            elif t == QEvent.Type.MouseMove and self.press is not None and not self.cancelled:
                x, y = self.xy(obj, ev)
                self.last = (x, y)
                if not (ev.buttons() & self.press["btn"]):
                    return False
                if not self.on:
                    if math.hypot(x - self.press["x"], y - self.press["y"]) < self.THRESH:
                        return False
                    if not v.drag_begin(self.press["x"], self.press["y"], self.kind_for(self.press["btn"])):
                        self.cancelled = True                              # no link here: leave this press alone
                        return False
                    self.on = True
                    if self.axis() is not None:                            # a key held before the drag: the lock starts at the press point
                        v.drag_move(self.press["x"], self.press["y"], self.axis(), force=True)
                v.drag_move(x, y, self.axis())
                return True
            elif t == QEvent.Type.MouseButtonRelease and self.press is not None and ev.button() == self.press["btn"]:
                if self.on:
                    self.finish(commit=True)
                    self.press, self.cancelled = None, False
                    return True
                if not self.cancelled and ev.button() == Qt.MouseButton.LeftButton:
                    i = v.link_at(self.press["x"], self.press["y"])           # a plain click picks the link under it
                    if i is not None:
                        v.tab.pick_link(i, self.press["x"], self.press["y"])
                self.press, self.cancelled = None, False
        except Exception:                                                    # noqa: BLE001
            import traceback
            self.on, self.press = False, None
            v.drag = None
            v.tab.last_view_error = traceback.format_exc()
        return False
