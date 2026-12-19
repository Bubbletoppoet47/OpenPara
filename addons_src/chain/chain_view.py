"""chain_view.py - the 3D view of the Chain Generator: the input assembly (faded so that the chain is easy to see), the rough path with its control points, the pins, the floor and the links.

The links drawn are the ones the window has: the result of the last Solve, or the locked ones.  A click in the view while a pick is armed (a path point, a pin point) takes the point on the
surface of the input that is under the cursor, or, where there is none, on the floor plane (or the plane z = 0).  Nothing in this file knows about solving: the window (chain_tab.py) decides what to
do with a click."""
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

BODY_COL = (0.74, 0.78, 0.84)
LOCK_COL = (0.55, 0.60, 0.68)
LIVE_COL = (0.95, 0.62, 0.18)
PATH_COL = (0.17, 0.49, 0.91)
KEY_COL = (0.0, 0.54, 0.48)                           # a key link on the path (teal, as a held link)
START_COL = (0.96, 0.75, 0.40)                        # the links before they are solved: the live colour, lighter
PIN_COL = (0.85, 0.15, 0.15)
BAD_COL = (0.86, 0.16, 0.16)                          # a link where the path bends more than two links ever can
GHOST_COL = (0.23, 0.29, 0.39)                        # the path as it was before the key link was changed (dashed)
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


class ChainView(QWidget):
    """A pyvista view with the Show bar over it; if the view cannot start, a label says so."""

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.plotter = self.navview = self.nav = self.hook = None
        self.mode = None                                     # "path" / "pin" / "dir": what a click takes now (None: nothing)
        self.groups = []                                     # [(actor, mesh)] of the input's surfaces
        self.fit_bounds = None
        self.drag = None                                     # a drag of a key link that is going on (chain_drag.KeyDrag)
        self.tool = None                                     # None | "move" | "rotate": what the left button does (the right button rotates), as in the assembly
        self.drag_hook = None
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
            self.drag_hook = KeyDragHook(self)                                # installed after the others: it sees the mouse first, as the assembly's drag hook does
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
                    bad = set()
                    try:
                        hi = cc.bend_limits(cc.link_params(tab.p))[1]
                        bad = set(int(i) for i in np.nonzero(cc.joint_bends(x0) > hi + 1e-6)[0])      # links where the path bends more than any two links can
                    except Exception:                                            # noqa: BLE001
                        pass
                    groups = (([l for i, l in enumerate(allp) if i not in kn and i not in bad], START_COL), ([l for i, l in enumerate(allp) if i in kn and i not in bad], KEY_COL),
                              ([l for i, l in enumerate(allp) if i in bad], BAD_COL))
                    for pick, col in groups:
                        if not pick:
                            continue
                        V, F = cc.chain_mesh(tab.p, pick)
                        if len(F):
                            m = to_poly(V, F)
                            try:
                                m = m.compute_normals(cell_normals=False, point_normals=True, split_vertices=False, inplace=False)
                            except Exception:                                    # noqa: BLE001
                                pass
                            pl.add_mesh(m, color=col, smooth_shading=True, pickable=False, reset_camera=False, ambient=0.3, diffuse=0.8, specular=0.4, specular_power=30)
                            shadow.append((m, None))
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
            if self.vis["path"] and tab.step == "path":
                self.draw_key_mark(pl, tab, pts)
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
            if fit or cam is None:
                self.set_view("iso")
                self.fit_view()
            else:
                pl.camera_position = cam
            pl.render()
        except Exception:                                                    # noqa: BLE001
            import traceback
            tab.last_view_error = traceback.format_exc()

    # ------------------------------------------------------------------ the picked key link: its direction, the axis a drag is held to
    def draw_key_mark(self, pl, tab, pts):
        """The picked key link of the Path step: the direction the chain leaves it in (a teal line with a ball at its end) and, while X, Y or Z holds a drag, a line through it along that axis."""
        import pyvista as pv
        r = tab.tbl_path.currentRow()
        if not (0 <= r < len(pts)):
            return
        try:
            dirs = cc.key_directions(tab.p)
            reach = 2.2 * cc.link_params(tab.p)["li"]
        except cc.ChainError:
            return
        c0 = np.array(pts[r], float)
        if len(dirs) == len(pts) and float(np.linalg.norm(dirs[r])) > 0.5:
            pl.add_mesh(line_poly(np.array([c0, c0 + dirs[r] * reach])), color=KEY_COL, line_width=5, pickable=False, reset_camera=False)
            pl.add_mesh(pv.Sphere(radius=0.18 * reach, center=c0 + dirs[r] * reach), color=KEY_COL, pickable=False, reset_camera=False)
        if self.drag is not None and self.drag.lock is not None:
            a = np.eye(3)[self.drag.lock]
            L = 0.6 * float(pl.camera.GetDistance())
            pl.add_mesh(line_poly(np.array([c0 - a * L, c0 + a * L])), color=D.AXIS_COLORS[self.drag.lock], line_width=3, pickable=False, reset_camera=False)

    # ------------------------------------------------------------------ picking and dragging key links
    def ed(self):
        """What turns a pixel into a ray and a point into a pixel (None when the view could not start)."""
        if self.plotter is None or navview is None:
            return None
        return self.navview.ed if self.navview is not None else navview.ViewEd(self.plotter)

    def can_drag(self):
        return self.plotter is not None and self.ed() is not None and self.mode is None and self.tab.step == "path"

    def key_at(self, x, y):
        """The index of the key link whose centre is nearest to the pixel, if it lies within about half a link of it on the screen, else None."""
        pts = np.array(self.tab.p["path"]["points"], float).reshape(-1, 3)
        ed = self.ed()
        if ed is None or not len(pts):
            return None
        try:
            li = cc.link_params(self.tab.p)["li"]
            _d, right, _u = D.view_vectors(self.plotter.camera)
        except Exception:                                                    # noqa: BLE001
            return None
        scr = ed.to_screen(pts)
        reach = np.maximum(16.0, np.linalg.norm(ed.to_screen(pts + right * 0.6 * li) - scr, axis=1))
        dist = np.linalg.norm(scr - np.array([x, y], float), axis=1)
        ok = np.nonzero(dist <= reach)[0]
        return int(ok[np.argmin(dist[ok])]) if len(ok) else None

    def drag_begin(self, x, y, kind):
        """A drag of a key link starts at the pixel: the key link under it is picked, and then moved or rotated by what follows.  False when there is none (the press is left alone)."""
        i = self.key_at(x, y)
        if i is None:
            return False
        ed = self.ed()
        kd = self.tab.key_drag_begin(i, kind)
        if kd is None:
            return False
        pt, v, f = kd
        self.drag = D.KeyDrag(kind, pt, v, f, x, y, D.view_vectors(self.plotter.camera), ed.ray, ed.to_screen)
        self.last_t = 0.0
        self.tab.say(self.drag.say())
        return True

    def drag_move(self, x, y, axis=None, force=False):
        """The mouse (or a key) moved during a drag: the key link follows, at most about 14 times a second (the last place is used when the button is let go)."""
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
            self.tab.key_drag_apply(*dr.cur)

    def drag_end(self, commit=True):
        dr, self.drag = self.drag, None
        if dr is None:
            return
        if commit:
            self.tab.key_drag_apply(*dr.cur)
            self.tab.say("")
        self.tab.key_drag_end(commit)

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
    """Dragging key links in the Chain view as components are dragged in the assembly (assembly.DragHook): left-drag moves the key link under the cursor, right-drag rotates it (with the Move or
    Rotate tool on, the left button does that tool's action); hold X, Y or Z during the drag to keep to that axis (a move slides along it, a rotation turns about it) while the key is held; Esc
    cancels the drag.  A press that does not move is a plain click: it picks the key link under it.  The middle button still moves the view.  It does nothing while a click is being waited
    for (a new key link, a new place) and outside the Path step."""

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
        return "rotate" if self.view.tool == "rotate" else "move"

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
                        self.cancelled = True                              # no key link here: leave this press alone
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
                    i = v.key_at(self.press["x"], self.press["y"])            # a plain click picks the key link under it
                    if i is not None:
                        v.tab.pick_key(i)
                self.press, self.cancelled = None, False
        except Exception:                                                    # noqa: BLE001
            import traceback
            self.on, self.press = False, None
            v.drag = None
            v.tab.last_view_error = traceback.format_exc()
        return False
