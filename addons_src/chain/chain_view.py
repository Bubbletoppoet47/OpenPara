"""chain_view.py - the 3D view of the Chain Generator: the input assembly (faded so that the chain is easy to see), the rough path with its control points, the pins, the floor and the links.

The links drawn are the ones the window has: the result of the last Solve, or the locked ones.  A click in the view while a pick is armed (a path point, a pin point) takes the point on the
surface of the input that is under the cursor, or, where there is none, on the floor plane (or the plane z = 0).  Nothing in this file knows about solving: the window (chain_tab.py) decides what to
do with a click."""
import numpy as np
from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget, QWidgetAction

import paths
import chain_core as cc
import chain_solver as cs
import ui_kit as K
import view3d
import viewpick

try:
    import navview                           # the part window's mouse in a plain pyvista view
except Exception:                            # noqa: BLE001
    navview = None

BODY_COL = (0.74, 0.78, 0.84)
LOCK_COL = (0.55, 0.60, 0.68)
LIVE_COL = (0.95, 0.62, 0.18)
PATH_COL = (0.17, 0.49, 0.91)
KEY_COL = (0.0, 0.54, 0.48)                           # a key link on the path (teal, as a held link)
START_COL = (0.96, 0.75, 0.40)                        # the links before they are solved: the live colour, lighter
PIN_COL = (0.85, 0.15, 0.15)
LOCKPIN_COL = (0.0, 0.54, 0.48)                       # a locked link: teal (a pin is red)
FLOOR_COL = (0.60, 0.80, 0.62)
FADE = 0.35
SETTINGS_KEYS = (("input", "The input assembly", "1", "Draws the assembly the chain touches"), ("fade", "Fade the input", "1", "Draws the input faded so that the chain is easier to see"),
                 ("path", "The path and its key links", "1", "The line you laid and its key links"), ("start", "Links on the path", "1", "Draws the links where the solver starts them, until the chain is solved"),
                 ("pins", "Pins", "1", "Where the chain is held"),
                 ("floor", "The floor", "1", "The plane the chain rests on, when it is on"))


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


class ChainView(QWidget):
    """A pyvista view with the Show bar over it; if the view cannot start, a label says so."""

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.plotter = self.navview = self.nav = self.hook = None
        self.mode = None                                     # "path" / "pin" / "dir": what a click takes now (None: nothing)
        self.groups = []                                     # [(actor, mesh)] of the input's surfaces
        self.fit_bounds = None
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
                    self.navview = navview.attach(self.plotter)               # installed last: it sees the mouse first
                    self.nav = self.navview.hook
                except Exception:                                            # noqa: BLE001
                    self.navview = self.nav = None
            row = QHBoxLayout()
            row.setContentsMargins(4, 2, 4, 2)
            for text, which in (("Iso", "iso"), ("Top", "xy"), ("Front", "xz"), ("Side", "yz"), ("Fit", "fit")):
                b = QPushButton(text)
                b.clicked.connect(lambda _c=False, w=which: self.set_view(w))
                row.addWidget(b)
            row.addStretch(1)
            lay.addLayout(row)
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
        b = self.fit_bounds
        if b is not None:
            self.plotter.reset_camera(bounds=b)
            self.plotter.camera.zoom(1.2)
        else:
            self.plotter.reset_camera()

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
                    a = pl.add_mesh(m, color=BODY_COL, opacity=0.12 if ignored else (FADE if self.vis["fade"] else 1.0), smooth_shading=False, pickable=True, show_edges=False,
                                    reset_camera=False, **view3d.surface_style())
                    self.groups.append((a, m))
                    shadow.append((m, None))
                    allb.append(np.array(m.bounds, float))
            pts = np.array(tab.p["path"]["points"], float).reshape(-1, 3)
            if len(pts):
                allb.append(np.array([pts[:, 0].min(), pts[:, 0].max(), pts[:, 1].min(), pts[:, 1].max(), pts[:, 2].min(), pts[:, 2].max()]))
            size = max(max((b[1::2] - b[0::2]).max() for b in allb) if allb else 100.0, 40.0)
            if self.vis["path"] and len(pts) >= 2:
                try:
                    pl.add_mesh(line_poly(cc.path_polyline(tab.p)), color=PATH_COL, line_width=3, pickable=False, reset_camera=False)
                except cc.ChainError:
                    pass
                import pyvista as pv
                pl.add_mesh(pv.PolyData(pts), color=PATH_COL, point_size=11, render_points_as_spheres=True, pickable=False, reset_camera=False)
            if self.vis["pins"]:
                try:
                    held = cc.pins_mm(tab.p)
                except cc.ChainError:
                    held = []
                import pyvista as pv
                pp = [h["P"] for h in held if h["mode"] == "pin"]
                if pp:
                    pl.add_mesh(pv.PolyData(np.array(pp)), color=PIN_COL, point_size=15, render_points_as_spheres=True, pickable=False, reset_camera=False)
                lp = [h["P"] for h in held if h["mode"] == "lock"]
                if lp:
                    pl.add_mesh(pv.PolyData(np.array(lp)), color=LOCKPIN_COL, point_size=15, render_points_as_spheres=True, pickable=False, reset_camera=False)
                    try:
                        reach = 1.5 * cc.link_params(tab.p)["li"]
                    except cc.ChainError:
                        reach = 30.0
                    for h in held:
                        if h["mode"] == "lock" and h["dir"] is not None:
                            D = h["dir"] / max(float(np.linalg.norm(h["dir"])), 1e-12)
                            pl.add_mesh(line_poly(np.array([h["P"] - D * reach, h["P"] + D * reach])), color=LOCKPIN_COL, line_width=4, pickable=False, reset_camera=False)
            fl = tab.p["contacts"].get("floor", {})
            if self.vis["floor"] and fl.get("on"):
                import pyvista as pv
                c = np.mean([(b[0::2] + b[1::2]) / 2 for b in allb], axis=0) if allb else np.zeros(3)
                pl.add_mesh(pv.Plane(center=(c[0], c[1], float(fl.get("z", 0.0))), direction=(0, 0, 1), i_size=size * 1.6, j_size=size * 1.6), color=FLOOR_COL, opacity=0.35,
                            pickable=False, reset_camera=False)
            links = tab.shown_links()
            if not links and self.vis.get("start") and len(pts) >= 2:                  # nothing solved yet: the links where the solver will start them, the key links among them
                try:
                    lay = cc.path_layout(tab.p)
                    x0 = lay["x0"]
                    fr = cs.frames(x0, cs.width_ref(x0))
                    allp = cc.placements({"x": x0, "frames": fr})
                    kn = set(int(i) for i in lay["kn"])
                    for pick, col in (([l for i, l in enumerate(allp) if i not in kn], START_COL), ([l for i, l in enumerate(allp) if i in kn], KEY_COL)):
                        V, F = cc.chain_mesh(tab.p, pick)
                        if len(F):
                            m = to_poly(V, F)
                            try:
                                m = m.compute_normals(cell_normals=False, point_normals=True, split_vertices=False, inplace=False)
                            except Exception:                                    # noqa: BLE001
                                pass
                            pl.add_mesh(m, color=col, smooth_shading=True, pickable=False, reset_camera=False, ambient=0.3, diffuse=0.8, specular=0.4, specular_power=30)
                            shadow.append((m, None))
                    r = tab.tbl_path.currentRow()
                    if 0 <= r < len(lay["kn"]) and tab.step == "path":                      # the picked key link: the direction the chain leaves it in
                        dirs = cc.key_directions(tab.p)
                        reach = 2.2 * cc.link_params(tab.p)["li"]
                        c0 = np.array(tab.p["path"]["points"][r], float)
                        pl.add_mesh(line_poly(np.array([c0, c0 + dirs[r] * reach])), color=KEY_COL, line_width=5, pickable=False, reset_camera=False)
                        import pyvista as pv
                        pl.add_mesh(pv.Sphere(radius=0.18 * reach / 2.2 * 2, center=c0 + dirs[r] * reach), color=KEY_COL, pickable=False, reset_camera=False)
                except cc.ChainError:
                    pass
            if links:
                V, F = cc.chain_mesh(tab.p, links)
                if len(F):
                    m = to_poly(V, F)
                    try:
                        m = m.compute_normals(cell_normals=False, point_normals=True, split_vertices=False, inplace=False)
                    except Exception:                                        # noqa: BLE001
                        pass
                    pl.add_mesh(m, color=LOCK_COL if tab.shown_locked() else LIVE_COL, smooth_shading=True, pickable=False, reset_camera=False, ambient=0.3, diffuse=0.8, specular=0.45,
                                specular_power=30)
                    allb.append(np.array(m.bounds, float))
                    shadow.append((m, None))
            self.fit_bounds = None
            if allb:
                bb = np.array(allb)
                self.fit_bounds = (bb[:, 0].min(), bb[:, 1].max(), bb[:, 2].min(), bb[:, 3].max(), bb[:, 4].min(), bb[:, 5].max())
            self.lighting.apply(float(size))
            try:
                self.shadow.update(shadow)
            except Exception:                                                # noqa: BLE001
                pass
            if fit or cam is None:
                self.set_view("iso")
                self.fit_view()
            else:
                pl.camera_position = cam
            pl.render()
        except Exception:                                                    # noqa: BLE001
            import traceback
            tab.last_view_error = traceback.format_exc()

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
