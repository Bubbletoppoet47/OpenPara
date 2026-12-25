"""fence_view.py - the 3D view of the Fencing Generator.

The input assembly is drawn as the Part and Assembly windows draw it: each part in its own colour and opacity, the program's shading, edge lines (dark where the
faces meet at an angle, lighter where they meet smoothly), the soft floor shadow and the hover outline of what a click would take.  On top of it the fence panels
(wires), the picks and the area of the selected panel.

The bar above the view has the same Show menu as the assembly's - here with Planes (the Front / Top / Right planes of the assembly and the reference planes it was given, its origin
and its reference axes; a plane is picked by clicking its square) and "Fade the input" - and the General / Point / Edge / Face selector.

What a click would take is found here (item_at): the face under the cursor (a ray through the pixel), the edge nearest the cursor on the screen (measured in pixels, as the
assembly does), or a plane.  The window (fence_tab.py) decides what to do with it.  Nothing in this file knows about panels or picks beyond drawing them."""
import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget, QWidgetAction

import paths
import fence_core as fc
import motionlines
import outlines
import planetag
import settings
import ui_kit as K
import view3d
import viewpick

try:
    import navview                           # the part window's mouse in a plain pyvista view
except Exception:                            # noqa: BLE001
    navview = None

PLANE_COL = {"Front": (0.35, 0.60, 0.95), "Top": (0.45, 0.80, 0.45), "Right": (0.90, 0.55, 0.40)}      # as the assembly draws them
REF_COL = (0.20, 0.68, 0.74)
MESH_COL = (0.74, 0.78, 0.84)
MESH_SEL = (0.20, 0.45, 0.95)
PICK_COL = (1.0, 0.45, 0.0)
PLANE_PICK_COL = (0.20, 0.45, 0.95)
AXIS_COL = (0.85, 0.50, 0.15)                # as the assembly draws a reference axis
ORIGIN_COL = (0.80, 0.15, 0.55)
DASH = (0.05, 0.025)                         # a plane that is made, not picked: its outline is dashed - (dash, gap) as a part of the size of the view
REGION_COL = (0.05, 0.62, 0.58)
FADE = 0.3                                   # the opacity of the input when it is faded
SETTINGS_KEYS = (("planes", "Planes", "1", "The Front, Top and Right planes of the assembly, the reference planes it has, its origin and its reference axes.  Click one to use it for the plane."),
                 ("fade", "Fade the input", "0", "Draws the input assembly faded so that the fence is easier to see"))


def to_poly(V, F):
    import pyvista as pv
    return pv.PolyData(np.asarray(V, float), np.hstack([np.full((len(F), 1), 3), np.asarray(F, np.int64)]).ravel())


def lines_poly(polys):
    """One PolyData of lines for polylines [(K, 3)], or None."""
    import pyvista as pv
    pts, cells, n = [], [], 0
    for p in polys:
        p = np.asarray(p, float).reshape(-1, 3)
        if len(p) < 2:
            continue
        cells += [len(p)] + list(range(n, n + len(p)))
        pts.append(p)
        n += len(p)
    if not pts:
        return None
    m = pv.PolyData()
    m.points = np.vstack(pts)
    m.lines = np.array(cells)
    return m


def dashed(poly, dash, gap):
    """A closed or open polyline [(3,)] as short pieces (polylines) with gaps between them."""
    out = []
    pts = np.asarray(poly, float).reshape(-1, 3)
    for a, b in zip(pts[:-1], pts[1:]):
        L = float(np.linalg.norm(b - a))
        if L < 1e-9:
            continue
        d = (b - a) / L
        t = 0.0
        while t < L:
            out.append(np.array([a + d * t, a + d * min(L, t + dash)]))
            t += dash + gap
    return out


def seg_dist(P, a, b):
    ab = b - a
    t = np.clip(((P - a) @ ab) / max(float(ab @ ab), 1e-12), 0.0, 1.0)
    return np.linalg.norm(P - (a + ab * t[:, None]), axis=1)


class BodyData:
    """What the view needs of one body of the input, made once: its triangles in the assembly's frame (with the face each belongs to), its edge lines, which edges are
    sharp, and - when a click asks - which edges bound which face."""

    def __init__(self, body):
        self.body = body
        V, F, ids, off = [], [], [], 0
        for i, v, t in body.doc.mesh(body.solid):
            V.append(v)
            F.append(t + off)
            ids.append(np.full(len(t), i))
            off += len(v)
        self.V = body.to_world(np.vstack(V)) if V else np.zeros((0, 3))
        self.F = np.vstack(F).astype(np.int64) if F else np.zeros((0, 3), np.int64)
        self.ids = np.concatenate(ids) if ids else np.zeros(0, int)
        self.polys = [body.to_world(np.asarray(p, float).reshape(-1, 3)) for p in body.doc.edge_lines(body.solid)]
        try:
            self.sharp = motionlines.edge_sharpness(body.solid)
        except Exception:                                                    # noqa: BLE001
            self.sharp = None
        self._faces, self._edges, self._fe = None, None, None
        self._verts, self._vpts = None, None

    def vertices(self):
        if self._verts is None:
            self._verts = list(self.body.solid.vertices())
        return self._verts

    def vertex_pts(self):
        """The corners in the assembly's frame, (n, 3)."""
        if self._vpts is None:
            P = np.array([[v.center().X, v.center().Y, v.center().Z] for v in self.vertices()], float).reshape(-1, 3)
            self._vpts = self.body.to_world(P) if len(P) else P
        return self._vpts

    def faces(self):
        if self._faces is None:
            self._faces = list(self.body.solid.faces())
        return self._faces

    def edges(self):
        if self._edges is None:
            self._edges = list(self.body.solid.edges())
        return self._edges

    def face_edges(self, fi):
        """The indices (in edges()) of the edges that bound face number fi."""
        if self._fe is None:
            idx = {}
            for k, e in enumerate(self.edges()):
                try:
                    idx.setdefault(hash(e), []).append(k)
                except Exception:                                            # noqa: BLE001
                    continue
            fe = []
            for f in self.faces():
                try:
                    fe.append(sorted({k for e in f.edges() for k in idx.get(hash(e), [])}))
                except Exception:                                            # noqa: BLE001
                    fe.append([])
            self._fe = fe
        return self._fe[fi] if 0 <= fi < len(self._fe) else []

    def face_mesh(self, fi):
        sel = self.F[self.ids == fi]
        return to_poly(self.V, sel) if len(sel) else None


def data_of(body):
    d = getattr(body, "_fv", None)
    if d is None:
        d = body._fv = BodyData(body)
    return d


def body_color(body):
    disp = getattr(body.doc, "display", None) or {}
    return body.comp.get("color") or disp.get("color") or view3d.part_rgb()


def body_opacity(body):
    disp = getattr(body.doc, "display", None) or {}
    try:
        return float(body.comp.get("opacity", 1.0)) * float(disp.get("opacity", 1.0))
    except (TypeError, ValueError):
        return 1.0


class FenceView(QWidget):
    """A pyvista view with the Show bar over it; if the view cannot start, a label says so."""

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.plotter = self.navview = self.nav = self.hook = None
        self.scene = None
        self.mode = None                                     # "plane" / "bnd": what a click takes now (None: nothing)
        self.geo = []                                        # the planes drawn, for picking
        self.groups = []                                     # [(actor, mesh)] of the input's surfaces
        self.size = 100.0
        self._cache = {}
        self.focus_spec = None
        qs = paths.qsettings()
        self.vis = {k: qs.value("fence_show_" + k, d) in ("1", 1, True, "true") for k, _l, d, _t in SETTINGS_KEYS}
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
            self.hover = view3d.HoverLayer(self.plotter)
            self.focus = view3d.HoverLayer(self.plotter, colour=lambda: PLANE_PICK_COL)
            self.hook = viewpick.ClickHook(self.plotter, self.on_click, on_move=self.on_move)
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
        import asm_refs                                                      # the look of the bar is the assembly's, written once there
        bar = QWidget()
        bar.setObjectName("showbar")
        bar.setStyleSheet(asm_refs.SHOW_BAR_QSS)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(6, 3, 6, 0)
        bl.addStretch(1)
        sb = QToolButton()
        sb.setText("Show  ▾")
        sb.setToolTip("Choose what is drawn in the view (tick as many as you like; click elsewhere to close)")
        sb.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        sb.setStyleSheet(asm_refs.SHOW_BTN_QSS)
        sm = QMenu(sb)
        self.show_checks = {}
        for key, label, _d, tip in SETTINGS_KEYS:
            cbx = QCheckBox(label)
            cbx.setChecked(self.vis[key])
            cbx.setToolTip(tip)
            cbx.setStyleSheet(asm_refs.SHOW_CHECK_QSS)
            cbx.toggled.connect(lambda on, k=key: self.set_show(k, on))
            wa = QWidgetAction(sm)
            wa.setDefaultWidget(cbx)
            sm.addAction(wa)
            self.show_checks[key] = cbx
        sb.setMenu(sm)
        bl.addWidget(sb)
        self.selector = view3d.SelectorBar.make(self, self.selector_changed)
        self.selector.allow(("general", "edge", "face"), "Not used here.")
        bl.addSpacing(8)
        bl.addWidget(self.selector.widget)
        bl.addStretch(1)
        self.hint = QLabel("")
        self.hint.setStyleSheet(f"color:{asm_refs.SHOW_INK}; padding-right:6px;")
        bl.addWidget(self.hint)
        bar.setFixedHeight(28)
        return bar

    @property
    def fade(self):
        """The "Fade the input" check box of the Show menu."""
        return self.show_checks["fade"]

    def set_show(self, key, on):
        self.vis[key] = bool(on)
        paths.qsettings().setValue("fence_show_" + key, "1" if on else "0")
        self.tab.refresh_view(fit=False)

    def selector_changed(self, _kind):
        self.clear_hover(render=True)

    def set_mode(self, mode):
        """What a click takes: "plane", "bnd" or None.  The selector greys the kinds that do not apply."""
        self.mode = mode
        if mode == "plane":
            self.selector.allow(("general", "point", "edge", "face"), "Not used here.")
        elif mode == "bnd":
            self.selector.allow(("general", "edge", "face"), "Not used here.")
        else:
            self.selector.allow(("general",), "Nothing is picked in this step.")
        self.selector.set_enabled(mode is not None)
        self.clear_hover(render=False)

    def set_view(self, which):
        if self.plotter is None:
            return
        try:
            {"iso": self.plotter.view_isometric, "xy": self.plotter.view_xy, "xz": self.plotter.view_xz, "yz": self.plotter.view_yz, "fit": self.fit_view}[which]()
            self.plotter.render()
        except Exception:                                                    # noqa: BLE001
            pass

    def set_scene(self, scene):
        self.scene = scene
        self._cache = {}
        self.clear_hover(render=False)

    # ------------------------------------------------------------------ drawing
    def fit_view(self):
        """The camera takes in the input (not the big plane squares round it)."""
        b = getattr(self, "fit_bounds", None)
        if b is not None:
            self.plotter.reset_camera(bounds=b)
            self.plotter.camera.zoom(1.3)
        else:
            self.plotter.reset_camera()

    def scene_size(self):
        top = 0.0
        if self.scene is not None:
            for b in self.scene.bodies:
                V = data_of(b).V
                if len(V):
                    top = max(top, float(np.abs(V).max()))
        return max(40.0, 2.4 * top) if top else 100.0

    def _input_meshes(self, fade):
        """(groups [(mesh, opacity)], edge lines mesh or None), made once per scene and fade."""
        key = ("input", bool(fade), view3d.shading_on())
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        shaded = view3d.shading_on()
        by_op = {}
        polys, sharp = [], []
        for ci, b in enumerate(self.scene.bodies):
            d = data_of(b)
            if len(d.F):
                by_op.setdefault(round(body_opacity(b) * (FADE if fade else 1.0), 3), []).append((ci, d, b))
            polys += d.polys
            sharp += list(d.sharp) if d.sharp is not None and len(d.sharp) == len(d.polys) else [True] * len(d.polys)
        groups, gface0 = [], 0
        for op, items in by_op.items():
            Vs, Fs, comp, face, gface, rgb, off = [], [], [], [], [], [], 0
            for ci, d, b in items:
                Vs.append(d.V)
                Fs.append(d.F + off)
                comp.append(np.full(len(d.F), ci))
                face.append(d.ids)
                gface.append(d.ids + gface0)
                col = np.array([int(round(255 * float(v))) for v in body_color(b)], np.uint8)
                rgb.append(np.tile(col, (len(d.F), 1)))
                gface0 += int(d.ids.max()) + 1 if len(d.ids) else 0
                off += len(d.V)
            m = to_poly(np.concatenate(Vs), np.concatenate(Fs))
            m.cell_data["comp"], m.cell_data["face"] = np.concatenate(comp), np.concatenate(face)
            m.cell_data["rgb"] = np.concatenate(rgb)
            if shaded:
                try:
                    view3d.smooth_normals(m, np.concatenate(gface))
                except Exception:                                            # noqa: BLE001
                    pass
            groups.append((m, op))
        edges = motionlines.build(polys, np.array(sharp, bool)) if polys else None
        self._cache[key] = (groups, edges)
        return self._cache[key]

    @view3d.one_draw                                         # drawn once at the end, not after every piece (AUD-2)
    def draw(self, fit=False):
        """Draw everything again: the input, the planes, the picks, the panels' wires and the selected panel's area."""
        pl = self.plotter
        if pl is None:
            return
        tab = self.tab
        try:
            import pyvista as pv
            try:
                cam = None if fit else pl.camera_position
            except Exception:                                                # noqa: BLE001
                cam = None
            pl.clear()
            pl.add_axes()
            self.hover.actor = self.hover.key = None
            self.focus.actor = self.focus.key = None
            self.shadow.actor = None
            self.groups, self.geo = [], []
            sc = self.scene
            shadow_meshes = []
            diag = 0.0
            if sc is not None and sc.bodies:
                self.size = self.scene_size()
                groups, edges = self._input_meshes(self.vis["fade"])
                shaded = view3d.shading_on()
                for m, op in groups:
                    a = pl.add_mesh(m, scalars="rgb", rgb=True, preference="cell", opacity=op, smooth_shading=False, pickable=True, show_edges=False,
                                    reset_camera=False, **view3d.surface_style())
                    if shaded:
                        try:
                            a.prop.interpolation = "Phong"
                        except Exception:                                    # noqa: BLE001
                            pass
                    self.groups.append((a, m))
                    shadow_meshes.append((m, None))
                if edges is not None:
                    ea = pl.add_mesh(edges, scalars="rgb", rgb=True, line_width=outlines.WIDTH_PER_LINE_PX * settings.get("line_px"), pickable=False,
                                     reset_camera=False)
                    try:
                        pp = settings.PULL_PX
                        ea.mapper.SetRelativeCoincidentTopologyLineOffsetParameters(-pp, -pp)
                    except Exception:                                        # noqa: BLE001
                        pass
                diag = float(np.linalg.norm(np.array(groups[0][0].bounds[1::2]) - np.array(groups[0][0].bounds[0::2]))) if groups else 0.0
                bb = np.array([m.bounds for m, _op in groups], float) if groups else None
                self.fit_bounds = None if bb is None else (bb[:, 0].min(), bb[:, 1].max(), bb[:, 2].min(), bb[:, 3].max(), bb[:, 4].min(), bb[:, 5].max())
                if self.vis["planes"]:
                    self.draw_planes(pl, pv)
                self.draw_picks(pl, pv)
                for pn in tab.p["panels"]:
                    built = tab.built.get(pn["id"])
                    if built is None:
                        continue
                    full = str(pn["params"].get("detail", "no")) == "yes"
                    V, F = fc.picture(built["mesh"], built["frame"], full)
                    if len(V):
                        mm = to_poly(V, F)
                        if len(F) < 600000:
                            try:
                                mm = mm.compute_normals(cell_normals=False, point_normals=True, split_vertices=True, feature_angle=50.0, inplace=False)
                            except Exception:                                # noqa: BLE001
                                pass
                        pl.add_mesh(mm, color=MESH_SEL if pn["id"] == tab.sel else MESH_COL, smooth_shading=True, pickable=False, reset_camera=False,
                                    ambient=0.35, diffuse=0.75, specular=0.3, specular_power=25)
                    if pn["id"] == tab.sel:
                        lift = 0.0015 * max(sc.size(), 1.0)
                        lines = [built["frame"].xyz(np.vstack([r, r[:1]]), lift) for o, hs in built["region"] for r in [o] + list(hs)]
                        ml = lines_poly(lines)
                        if ml is not None:
                            pl.add_mesh(ml, color=REGION_COL, line_width=3, pickable=False, reset_camera=False)
            self.lighting.apply(diag)
            self.shadow.update(shadow_meshes)
            if fit or cam is None:
                self.set_view("iso")
                self.fit_view()
            else:
                pl.camera_position = cam
            pl.render()
        except Exception:                                                    # noqa: BLE001
            import traceback
            tab.last_view_error = traceback.format_exc()

    def draw_planes(self, pl, pv):
        """The origin planes and the assembly's reference planes, drawn as the assembly draws them; self.geo keeps them for picking."""
        import asm_model as am
        size = self.size
        half = size / 2
        asm = self.scene.asm
        for nm in ("Front", "Top", "Right"):
            if not asm.world_show.get(nm, True):
                continue
            x, n = np.array(am.BASE_X[nm], float), np.array(am.BASE_N[nm], float)
            planetag.draw_plane(pl, pv, nm, half, PLANE_COL[nm], 0.12, 1.25)
            self.geo.append({"type": "plane", "spec": {"k": "base", "n": nm}, "label": f"{nm} plane", "p": np.zeros(3), "x": x, "y": np.cross(n, x), "n": n, "half": half,
                             "rgb": PLANE_COL[nm]})
        if asm.world_show.get("origin", True):                              # the origin: its three axes and a dot, as the assembly draws it
            L = 0.3 * size
            for vec, col in (((L, 0, 0), (0.85, 0.2, 0.2)), ((0, L, 0), (0.2, 0.7, 0.2)), ((0, 0, L), (0.2, 0.35, 0.9))):
                pl.add_mesh(pv.Line((0, 0, 0), vec), color=col, line_width=2.5, pickable=False, reset_camera=False)
            pl.add_mesh(pv.PolyData(np.array([[0.0, 0.0, 0.0]])), color=ORIGIN_COL, point_size=9, render_points_as_spheres=True, pickable=False, reset_camera=False)
            self.geo.append({"type": "point", "ref": {"c": "@", "k": "origin", "r": None}, "label": "Origin", "p": np.zeros(3)})
        for f in asm.refs:
            if f.get("suppressed") or not f.get("show", True):
                continue
            try:
                ent = asm.ref_entity(f["id"])
            except Exception:                                                # noqa: BLE001
                continue
            if f.get("kind") != "refplane":                                  # a reference axis: a thin tube through its point, long enough to find
                if ent.get("d") is None:
                    continue
                p, d = np.asarray(ent["p"], float), np.asarray(ent["d"], float)
                L = 0.7 * size
                pl.add_mesh(pv.Tube(pointa=tuple(p - d * L), pointb=tuple(p + d * L), radius=size * 0.006), color=AXIS_COL, pickable=False, lighting=False, reset_camera=False)
                self.geo.append({"type": "line", "ref": {"c": "@", "k": "axis", "r": {"id": f["id"]}}, "label": f["name"], "p": p, "d": d, "L": L})
                continue
            p, n = np.asarray(ent["p"], float), np.asarray(ent["n"], float)
            if ent.get("x") is not None:
                x = np.asarray(ent["x"], float)
            else:
                import refgeo
                x = np.asarray(refgeo.frame_x(n), float)
            y = np.cross(n, x)
            pl.add_mesh(pv.Plane(center=tuple(p), direction=tuple(n), i_size=size, j_size=size), color=REF_COL, opacity=0.16, pickable=False, lighting=False,
                        reset_camera=False)
            cor = np.array([p - x * half - y * half, p + x * half - y * half, p + x * half + y * half, p - x * half + y * half, p - x * half - y * half])
            pl.add_mesh(lines_poly([cor]), color=REF_COL, line_width=2.5, pickable=False, reset_camera=False)
            self.geo.append({"type": "plane", "spec": {"k": "aref", "id": f["id"]}, "label": f["name"], "p": p, "x": x, "y": y, "n": n, "half": half, "rgb": REF_COL})

    def spec_geometry(self, spec):
        """(kind, mesh or lines, world polylines) of a pick spec for drawing it, or None."""
        sc = self.scene
        try:
            if spec["k"] == "base" or spec["k"] == "aref":
                want = {k: v for k, v in spec.items() if k != "off"}               # an offset does not make it another plane
                g = next((g for g in self.geo if g.get("type") == "plane" and g["spec"] == want), None)
                if g is None:
                    return None
                h = g["half"]
                cor = np.array([g["p"] - g["x"] * h - g["y"] * h, g["p"] + g["x"] * h - g["y"] * h, g["p"] + g["x"] * h + g["y"] * h, g["p"] - g["x"] * h + g["y"] * h])
                import pyvista as pv
                return "plane", pv.Plane(center=tuple(g["p"]), direction=tuple(g["n"]), i_size=2 * h, j_size=2 * h), [np.vstack([cor, cor[:1]])]
            b = sc.body(spec["c"])
            d = data_of(b)
            if spec["k"] == "face":
                face = fc.find_face(b.solid, spec["r"])
                fi = next((i for i, f in enumerate(d.faces()) if f.is_same(face)), -1)
                m = d.face_mesh(fi) if fi >= 0 else None
                return "face", m, []
            e = fc.find_edge(b.solid, spec["r"])
            return "edge", None, [b.to_world(fc._edge_pts(e))]
        except Exception:                                                    # noqa: BLE001
            return None

    def plane_square(self, p, n, x=None):
        """(mesh, closed outline) of a square of the size of the view in the plane through p with normal n."""
        import pyvista as pv
        import refgeo
        n = np.asarray(n, float)
        x = np.asarray(refgeo.frame_x(n) if x is None else x, float)
        y = np.cross(n, x)
        p, h = np.asarray(p, float), self.size / 2
        cor = np.array([p - x * h - y * h, p + x * h - y * h, p + x * h + y * h, p - x * h + y * h])
        return pv.Plane(center=tuple(p), direction=tuple(n), i_size=2 * h, j_size=2 * h), np.vstack([cor, cor[:1]])

    def ref_geometry(self, ref):
        """(kind, mesh, [polylines]) of what an assembly-style reference points at, for drawing it: kind "face" | "edge" | "point" | "plane" | "line"; None when it cannot be found."""
        sc = self.scene
        try:
            c, k = ref["c"], ref["k"]
            if c == "@" or k in ("plane", "axis", "origin"):
                ent = fc.ref_entity(sc, ref)
                if k == "plane":
                    mesh, outline = self.plane_square(ent["p"], ent["n"], ent.get("x"))
                    return "plane", mesh, [outline]
                if k == "axis":
                    p, d, L = np.asarray(ent["p"], float), np.asarray(ent["d"], float), 0.7 * self.size
                    return "line", None, [np.array([p - d * L, p + d * L])]
                return "point", None, [np.asarray(ent["p"], float).reshape(1, 3)]
            b = sc.body(c)
            if k == "vertex":
                return "point", None, [np.asarray(fc.ref_entity(sc, ref)["p"], float).reshape(1, 3)]
            if k == "face":
                return self.spec_geometry({"k": "face", "c": c, "r": ref["r"]})
            return self.spec_geometry({"k": "edge", "c": c, "r": ref["r"]})
        except Exception:                                                    # noqa: BLE001
            return None

    def draw_ref_item(self, pl, pv, kind, mesh, polys, col):
        """One picked thing, lit in the colour col."""
        if kind == "plane":
            pl.add_mesh(mesh, color=col, opacity=0.22, pickable=False, lighting=False, reset_camera=False)
            ml = lines_poly(polys)
            if ml is not None:
                pl.add_mesh(ml, color=col, line_width=4, pickable=False, reset_camera=False)
        elif kind == "face" and mesh is not None:
            a = pl.add_mesh(view3d._lift(mesh, 3e-4), color=col, opacity=0.9, smooth_shading=False, pickable=False, reset_camera=False, lighting=False)
            view3d.HoverLayer._bias(a)
        elif kind == "point":
            a = pl.add_mesh(pv.PolyData(np.vstack(polys)), color=col, point_size=13, render_points_as_spheres=True, pickable=False, reset_camera=False, lighting=False)
            view3d.HoverLayer._bias(a)
        else:
            ml = lines_poly(polys)
            if ml is not None:
                a = pl.add_mesh(ml, color=col, line_width=5, pickable=False, reset_camera=False, lighting=False)
                view3d.HoverLayer._bias(a)

    def draw_picks(self, pl, pv):
        """The picks: what the plane is made of is lit (in blue) and the plane itself is drawn with a dashed outline - as the assembly draws a reference plane that is being made; the
        boundary picks are lit in orange."""
        tab = self.tab
        pn = tab.panel()
        if pn is None or self.scene is None:
            return
        pk = pn["pick"]
        if pk["plane"]:
            spec = fc.as_ref_plane(pk["plane"])
            first = None
            for ref in spec["refs"]:
                g = self.ref_geometry(ref)
                if g is None:
                    continue
                first = first or g[0]
                self.draw_ref_item(pl, pv, *g, PLANE_PICK_COL)
            if spec["refs"]:
                try:
                    ent = fc.ref_plane(self.scene, spec)
                    t = fc.ref_type(self.scene, spec)
                    lies_on_pick = first in ("plane", "face") and (t == "coincident" or (t == "offset" and abs(fc.num(spec.get("d", "0"))) < 1e-9))
                    if not lies_on_pick:                                     # the plane is the picked one itself: nothing more to draw
                        mesh, outline = self.plane_square(ent["p"], ent["n"], ent.get("x"))
                        pl.add_mesh(mesh, color=PLANE_PICK_COL, opacity=0.10, pickable=False, lighting=False, reset_camera=False)
                        ml = lines_poly(dashed(outline, DASH[0] * self.size, DASH[1] * self.size))
                        if ml is not None:
                            pl.add_mesh(ml, color=PLANE_PICK_COL, line_width=3.5, pickable=False, reset_camera=False)
                except Exception:                                            # noqa: BLE001 - what it says is shown in the panel
                    pass
        for spec in pk["bnd"]:
            g = self.spec_geometry(spec)
            if g is not None:
                self.draw_ref_item(pl, pv, *g, PICK_COL)

    # ------------------------------------------------------------------ what is under the cursor
    def ray(self, x, y):
        o, d = self.navview.ed.ray(x, y)
        return o, d / max(1e-12, float(np.linalg.norm(d)))

    def surface_hit(self, x, y):
        """(point, body index, face index, distance along the ray) of the input's surface under the pixel, or None."""
        if self.plotter is None or not self.groups:
            return None
        got = viewpick.pick_among(self.plotter, x, y, [a for a, _m in self.groups])
        if got is None:
            return None
        pt, actor, cid = got
        m = next((m for a, m in self.groups if viewpick.same_actor(a, actor)), None)
        if m is None or cid >= m.n_cells:
            return None
        o, d = self.ray(x, y)
        return np.array(pt, float), int(m.cell_data["comp"][cid]), int(m.cell_data["face"][cid]), float((np.array(pt, float) - o) @ d)

    def plane_hit(self, x, y):
        """(distance along the ray, the plane) of the nearest plane square under the pixel (a ray test), or None."""
        if self.navview is None or not self.geo:
            return None
        o, d = self.ray(x, y)
        best = None
        for g in self.geo:
            if g.get("type") != "plane":
                continue
            den = float(d @ g["n"])
            if abs(den) < 1e-9:
                continue
            t = float((g["p"] - o) @ g["n"]) / den
            q = o + d * t
            if t < 0 or abs(float((q - g["p"]) @ g["x"])) > g["half"] or abs(float((q - g["p"]) @ g["y"])) > g["half"]:
                continue
            if best is None or t < best[0]:
                best = (t, g)
        return best

    def edge_near(self, x, y, hit):
        """The edge nearest the pixel (within the picking reach, in pixels), among the edges of the face under it - or, when no face is, among all of them."""
        if self.plotter is None or self.scene is None:
            return None
        reach = view3d.pick_px("edge")
        cand = []                                                            # (body index, edge index)
        if hit is not None:
            d = data_of(self.scene.bodies[hit[1]])
            cand = [(hit[1], k) for k in d.face_edges(hit[2])]
        else:
            total = sum(len(p) for b in self.scene.bodies for p in data_of(b).polys)
            if total <= 60000:
                cand = [(ci, k) for ci, b in enumerate(self.scene.bodies) for k in range(len(data_of(b).polys))]
        A, B, own = [], [], []
        for ci, k in cand:
            p = data_of(self.scene.bodies[ci]).polys[k]
            if len(p) >= 2:
                A.append(p[:-1])
                B.append(p[1:])
                own += [(ci, k)] * (len(p) - 1)
        if not A:
            return None
        A, B = np.vstack(A), np.vstack(B)
        sa, sb = viewpick.project_display(self.plotter, A), viewpick.project_display(self.plotter, B)
        ok = ~(np.isnan(sa).any(axis=1) | np.isnan(sb).any(axis=1))
        if not ok.any():
            return None
        dist = np.full(len(A), 1e18)
        dist[ok] = viewpick.seg_distance_px(np.array([float(x), float(y)]), sa[ok], sb[ok])
        i = int(np.argmin(dist))
        if dist[i] > reach:
            return None
        ci, k = own[i]
        return ci, k, float(dist[i])

    def vertex_near(self, x, y, hit):
        """The corner (of the input, or the origin of the assembly) nearest the pixel within the picking reach for a point: {"kind": "vertex", "body", "vi", "pt"} |
        {"kind": "origin", ...} | None.  A corner must be near the surface under the cursor (not one behind it)."""
        if self.plotter is None or self.scene is None:
            return None
        reach = view3d.pick_px("point")
        cur = np.array([float(x), float(y)])
        wpp = viewpick.world_per_pixel(self.plotter)
        near = max(1e-6, 30.0 * reach * wpp)
        best = None
        for ci, b in enumerate(self.scene.bodies):
            P = data_of(b).vertex_pts()
            if not len(P):
                continue
            S = viewpick.project_display(self.plotter, P)
            dpx = np.linalg.norm(S - cur, axis=1)
            dpx[np.isnan(dpx)] = 1e18
            if hit is not None:
                dpx[np.linalg.norm(P - hit[0], axis=1) > near] = 1e18
            i = int(np.argmin(dpx))
            if dpx[i] <= reach and (best is None or dpx[i] < best[0]):
                best = (float(dpx[i]), {"kind": "vertex", "body": b, "vi": i, "pt": P[i]})
        for g in self.geo:
            if g.get("type") != "point" or self.behind(hit, x, y, g["p"]):
                continue
            S = viewpick.project_display(self.plotter, np.asarray(g["p"], float).reshape(1, 3))
            if np.isnan(S).any():
                continue
            dd = float(np.linalg.norm(S[0] - cur))
            if dd <= reach and (best is None or dd < best[0]):
                best = (dd, {"kind": "origin", "ref": g["ref"], "label": g["label"], "pt": np.asarray(g["p"], float)})
        return None if best is None else best[1]

    def behind(self, hit, x, y, p):
        """The point p lies behind the surface under the pixel (hit, from surface_hit), so it cannot be clicked."""
        if hit is None or self.navview is None:
            return False
        o, d = self.ray(x, y)
        return float((np.asarray(p, float) - o) @ d) > hit[3] + 0.002 * max(self.size, 1.0)

    def axis_near(self, x, y, hit=None):
        """(distance in pixels, item) of the reference axis nearest the pixel within the picking reach for an edge, or None.  An axis behind the surface under the pixel is not taken."""
        if self.plotter is None:
            return None
        reach = view3d.pick_px("edge")
        cur = np.array([float(x), float(y)])
        best = None
        for g in self.geo:
            if g.get("type") != "line":
                continue
            S = viewpick.project_display(self.plotter, np.array([g["p"] - g["d"] * g["L"], g["p"] + g["d"] * g["L"]]))
            if np.isnan(S).any():
                continue
            dd = float(viewpick.seg_distance_px(cur, S[:1], S[1:])[0])
            if dd <= reach and hit is not None and self.navview is not None:
                o, dr = self.ray(x, y)                                      # where along the ray the axis comes nearest: behind the surface, it is hidden
                w, b = o - g["p"], float(dr @ g["d"])
                den = 1.0 - b * b
                if abs(den) > 1e-9 and (b * float(w @ g["d"]) - float(w @ dr)) / den > hit[3] + 0.002 * max(self.size, 1.0):
                    continue
            if dd <= reach and (best is None or dd < best[0]):
                best = (dd, {"kind": "axis", "ref": g["ref"], "label": g["label"]})
        return best

    def item_at(self, x, y, mode=None):
        """What a click at the pixel would take now: {"kind": "face", "body", "fi", "face", "pt"} | {"kind": "edge", "body", "ei", "edge"} | {"kind": "plane", "spec", "label"} - and, for the
        plane, {"kind": "vertex", "body", "vi", "pt"} | {"kind": "origin" | "axis", "ref", "label"} | None.  A corner near the cursor wins over an edge, an edge over the face under
        it; a face wins over a plane square unless the plane is in front of it."""
        mode = mode or self.mode
        if mode is None or self.scene is None or self.plotter is None:
            return None
        kind = self.selector.kind
        hit = self.surface_hit(x, y)
        if mode == "plane" and kind in ("general", "point"):
            v = self.vertex_near(x, y, hit)
            if v is not None:
                return v
        if kind in ("general", "edge") and mode in ("bnd", "plane"):
            e = self.edge_near(x, y, hit)
            ax = self.axis_near(x, y, hit) if mode == "plane" and self.vis["planes"] else None
            if ax is not None and (e is None or ax[0] < e[2]):
                return ax[1]
            if e is not None:
                b = self.scene.bodies[e[0]]
                return {"kind": "edge", "body": b, "ei": e[1], "edge": data_of(b).edges()[e[1]]}
        plane = self.plane_hit(x, y) if (mode == "plane" and self.vis["planes"] and kind in ("general", "face")) else None
        if hit is not None and kind in ("general", "face"):
            tol = 0.002 * max(self.size, 1.0)
            if plane is None or hit[3] <= plane[0] + tol:
                b = self.scene.bodies[hit[1]]
                return {"kind": "face", "body": b, "fi": hit[2], "face": data_of(b).faces()[hit[2]], "pt": hit[0]}
        if plane is not None:
            return {"kind": "plane", "spec": plane[1]["spec"], "label": plane[1]["label"]}
        return None

    def item_for_point(self, pt):
        """The item for a point on the input's surface (no pixel: the nearest triangle, and the edge of its face nearest the point if one is close).  What the tests
        and the old click did."""
        if self.scene is None or not self.scene.bodies:
            return None
        pt = np.asarray(pt, float)
        best = None
        for ci, b in enumerate(self.scene.bodies):
            d = data_of(b)
            if not len(d.F):
                continue
            tri = d.V[d.F]
            c = tri.mean(axis=1)
            k = int(np.argmin(np.linalg.norm(c - pt, axis=1)))
            dist = float(np.linalg.norm(c[k] - pt))
            if best is None or dist < best[0]:
                best = (dist, ci, int(d.ids[k]))
        if best is None:
            return None
        _dist, ci, fi = best
        b = self.scene.bodies[ci]
        d = data_of(b)
        tol = 0.012 * max(self.scene.size(), 1.0)
        near, nd = None, 1e18
        for k in d.face_edges(fi):
            p = d.polys[k]
            for i in range(len(p) - 1):
                dd = float(seg_dist(pt[None, :], p[i], p[i + 1])[0])
                if dd < nd:
                    near, nd = k, dd
        item = {"kind": "face", "body": b, "fi": fi, "face": d.faces()[fi], "pt": pt}
        item["near_edge"] = ({"kind": "edge", "body": b, "ei": near, "edge": d.edges()[near]} if near is not None and nd <= tol else None)
        return item

    # ------------------------------------------------------------------ mouse
    def on_click(self, x, y):
        it = self.item_at(x, y)
        self.tab.on_item(it)

    def on_move(self, x, y):
        if self.plotter is None or self.mode is None:
            return
        if not settings.get("hover"):
            self.clear_hover(render=True)
            return
        self.show_hover(self.item_at(x, y))

    def show_hover(self, it):
        key = None if it is None else (it["kind"], id(it.get("body")), it.get("fi"), it.get("ei"), it.get("vi"), str(it.get("spec")), str(it.get("ref")))
        if key == getattr(self.hover, "key", None) and (it is not None or self.hover.actor is None):
            return
        self.hover.clear()
        if it is not None:
            if it["kind"] == "face":
                m = data_of(it["body"]).face_mesh(it["fi"])
                if m is not None:
                    self.hover.show_outline(m, key=key)
            elif it["kind"] == "edge":
                self.hover.show_lines(lines_poly([data_of(it["body"]).polys[it["ei"]]]), key=key)
            elif it["kind"] in ("vertex", "origin"):
                self.hover.show_point(it["pt"], key=key)
            elif it["kind"] == "axis":
                g = self.ref_geometry(it["ref"])
                if g is not None:
                    self.hover.show_lines(lines_poly(g[2]), key=key)
            else:
                g = self.spec_geometry(it["spec"])
                if g is not None:
                    self.hover.show_fill(g[1], key=key)
        self.hint.setText(self.tab.describe_item(it) if it is not None else "")
        try:
            self.plotter.render()
        except Exception:                                                    # noqa: BLE001
            pass

    def clear_hover(self, render=False):
        if self.plotter is None:
            return
        self.hover.clear(render=render)
        self.hint.setText("")

    def show_focus(self, spec):
        """Light one pick (a row of the offsets list that is being edited) in the view; None puts it out."""
        if self.plotter is None:
            return
        self.focus.clear()
        if spec is not None:
            g = self.spec_geometry(spec)
            if g is not None:
                kind, mesh, polys = g
                if kind == "edge":
                    self.focus.show_lines(lines_poly(polys))
                elif kind == "face" and mesh is not None:
                    self.focus.show_outline(mesh)
        try:
            self.plotter.render()
        except Exception:                                                    # noqa: BLE001
            pass
