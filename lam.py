"""
lam.py - Large Assembly Mode: a plainer, faster view for a big assembly (the idea of SolidWorks' mode of the same name).

Whether the mode is on belongs to the assembly window (not to the file).  It is turned on by hand with the button on the Assembly Features ribbon, or by
itself when the assembly has more drawn components than File > Settings > Assembly says (until the button is pressed: then the choice is the person's).
What it does is chosen in File > Settings > Assembly > Large Assembly Mode; each of the six switches can be left off:

    lam_flat     the surfaces are drawn flat (no Shading and lighting)           lam_edges    no edge lines (neither the lines of a moving view nor the
    lam_shadow   no soft shadow on the floor                                                  outline picture of a still one)
    lam_hover    nothing is outlined under the cursor                            lam_hide     the planes, the origin and the reference geometry are not drawn
    lam_coarse   while the camera moves, the parts are drawn from a coarser mesh (Coarse below)

    count(asm)                 how many components are drawn
    forced(on)                 the settings the mode overrides in what the window draws (use with settings.overriding)
    coarse_gap()               the surface accuracy (mm) of the coarse meshes
    Mixin                      what AssemblyWindow gets: lam_on, lam_set / lam_toggle / lam_follow, the label in the status bar
    Coarse                     the second, coarser actor of each part and the watch over the camera that swaps them
"""
import numpy as np

import icon_lam
import icon_set
import settings

try:
    from PyQt6.QtCore import QTimer
except Exception:                                    # pragma: no cover - only without Qt
    QTimer = None

icon_lam.register()          # the picture of the button (the kit draws icons made of layers; the consumer registers them, as the Workbench does its block icons)
icon_set.LABELS["large assembly mode"] = "large_assembly"     # and the ribbon finds it by the button's words

COARSE_X = 8.0               # the coarse meshes use this many times the surface accuracy, at most the Settings maximum (1 mm)
MIN_GAIN = 1.15              # a part whose coarse mesh has fewer than this much less triangles than the fine one keeps the fine one while moving (no second actor)
QUIET_MS = 150               # the camera must stand still this long before the fine surfaces come back

LABEL = "Large Assembly Mode"
LABEL_CSS = "padding:0 10px; color:#10204d; background:#dabe8f; border-left:1px solid #c27a00;"
TIP = ("Large Assembly Mode: a faster, plainer view for big assemblies. It switches on by itself above the number of components set in Settings > Assembly; "
       "what it turns off is listed there.")

# (setting, text in File > Settings, longer help)
SWITCHES = (
    ("lam_flat", "No shading and lighting (the flat look, no soft darkening)", "The surfaces are drawn flat and light, whatever Shading and lighting says."),
    ("lam_shadow", "No soft shadow on the floor", "The picture of the shadow under the parts is not made."),
    ("lam_edges", "No edge lines in shaded view", "No edge lines are drawn, neither while the view moves nor when it is still. Parts of one colour then run together."),
    ("lam_coarse", "Coarser surfaces while the view moves",
     "While you turn, pan or zoom, the parts are drawn from rougher meshes (curved surfaces in fewer pieces); the fine surfaces come back when the view stops. "
     "A part gets its rough mesh a moment after the assembly is drawn."),
    ("lam_hover", "Do not outline what is under the cursor", "Selecting still works; only the outline that follows the cursor is left out."),
    ("lam_hide", "Hide planes, the origin and reference geometry", "The same as unticking Planes, Origin and Reference geometry in the Show menu, for as long as the mode is on."),
)


def count(asm):
    """How many components are drawn (not hidden, not suppressed): what the automatic switch-on looks at."""
    return sum(1 for c in asm.components if not c.get("hidden") and not c.get("suppressed"))


def forced(on):
    """{setting: value} the mode puts over File > Settings in what the window draws; {} while the mode is off."""
    out = {}
    if not on:
        return out
    if settings.get("lam_flat"):
        out["shading"] = False
    if settings.get("lam_shadow"):
        out["shadow"] = False
    if settings.get("lam_hover"):
        out["hover"] = False
    return out


def coarse_gap():
    """The surface accuracy (mm) of the coarse meshes: COARSE_X times File > Settings > Surface accuracy, never more than its largest value."""
    lo, hi = settings.SPEC["surf_gap"][1], settings.SPEC["surf_gap"][2]
    return float(min(hi, max(lo, settings.get("surf_gap") * COARSE_X)))


class Mixin:
    """The mode for an assembly window (class AssemblyWindow(lam.Mixin, ...)); lam_init() is called before the window is built."""
    lam_on = False
    lam_user = None                  # None: the count decides (File > Settings); True / False: the person pressed the button
    lam_label = None
    lam_coarse = None

    def lam_init(self):
        self.lam_on, self.lam_user, self.lam_label, self.lam_coarse = False, None, None, None
        self.lod_cache = {}          # (part path, id(solid)) -> the coarse mesh of that part

    def lam_view(self):
        """with self.lam_view(): the window draws with the mode's overrides of the settings (shading, shadow, hover)."""
        return settings.overriding(forced(self.lam_on))

    def lam_flag(self, key):
        """True when the mode is on and this one of its switches (lam_edges, lam_coarse, lam_hide, lam_hover ...) is ticked in File > Settings."""
        return bool(self.lam_on and settings.get(key))

    def lam_make_label(self):
        lab = self.lam_label
        if lab is None:
            from PyQt6.QtWidgets import QLabel
            lab = QLabel(LABEL)
            lab.setStyleSheet(LABEL_CSS)
            lab.setVisible(False)
            self.statusBar().addPermanentWidget(lab)
            self.lam_label = lab
        return lab

    def lam_sync_ui(self):
        """The button is lit and the label shows exactly while the mode is on."""
        b = self.act.get("toggle_lam")
        if b is not None and b.isChecked() != self.lam_on:
            b.blockSignals(True)
            b.setChecked(self.lam_on)
            b.blockSignals(False)
        lab = self.lam_make_label()
        lab.setVisible(self.lam_on)
        auto = self.lam_on and self.lam_user is None
        lab.setToolTip("Large Assembly Mode is on" + (": the assembly has more than %d components. " % settings.get("lam_count") if auto else ". ")
                       + "The button on the Assembly Features ribbon turns it off. What it does is set in Settings > Assembly.")

    def lam_set(self, on, user=True):
        """Turn the mode on or off (user: by the button, which then wins over the count) and draw the view again."""
        on = bool(on)
        if user:
            self.lam_user = on
        changed = on != self.lam_on
        self.lam_on = on
        self.lam_sync_ui()
        if changed:
            self.say("Large Assembly Mode is " + ("on: a plainer view that keeps big assemblies fast." if on else "off."))
            self.rebuild_scene()

    def lam_toggle(self):
        self.lam_set(not self.lam_on)

    def lam_follow(self):
        """Called as the scene is drawn: without a choice by the person, the mode follows the number of components (File > Settings > Assembly).
        Only the state changes here; the caller is drawing the scene anyway."""
        if self.lam_user is not None:
            return
        want = bool(settings.get("lam_auto")) and count(self.asm) > settings.get("lam_count")
        if want != self.lam_on:
            self.lam_on = want
            self.lam_sync_ui()
            self.say("Large Assembly Mode is " + ("on: more than %d components." % settings.get("lam_count") if want else "off."))

    def lam_exact(self):
        """A pick that reads cell numbers of the parts' meshes is about to run: the fine surfaces are on show for it (they are the pickable ones)."""
        c = self.lam_coarse
        if c is not None:
            c.exact()


class Coarse:
    """Coarser surfaces while the camera moves (lam_coarse).  Every part with a coarser mesh worth having gets a second actor (the twin), shown instead of
    the fine one from the first frame whose camera differs from the one before, until the camera has been still for QUIET_MS.  The two actors keep their own
    buffers on the graphics card, so swapping is only a change of what is visible.  The twins are made one part at a time after the scene is drawn
    (prepare), so a part that has no twin yet simply stays fine.  The twin is not pickable: a pick needs the fine surfaces (exact)."""

    def __init__(self, win):
        self.w = win
        self.state = "fine"
        self.seen = None
        self.obs = None
        self.queue = []
        self.gen = 0
        self.timer = None
        self.builder = None
        if QTimer is not None:
            self.timer = QTimer()
            self.timer.setSingleShot(True)
            self.timer.timeout.connect(self.settle)
            self.builder = QTimer()
            self.builder.setSingleShot(True)
            self.builder.timeout.connect(self._build_next)

    # ---- watching the camera
    def attach(self):
        pl = self.w.plotter
        if pl is None or self.obs is not None:
            return
        try:
            self.obs = pl.ren_win.AddObserver("StartEvent", self._start)
        except Exception:
            self.obs = None

    def _signature(self):
        import outlines
        return outlines._signature(self.w.plotter)

    def reset(self):
        """The scene was drawn again: the camera as it is now counts as still, and the twins are made again."""
        self.state = "fine"
        self.gen += 1
        if self.timer is not None:
            self.timer.stop()
        try:
            self.seen = self._signature()
        except Exception:
            self.seen = None
        self.prepare()

    def active(self):
        return bool(self.w.lam_flag("lam_coarse") and self.w.plotter is not None)

    def _start(self, *_a):
        """Just before a frame is drawn: a camera that is not where it was means the view moves."""
        try:
            if not self.active():
                return
            cur = self._signature()
            changed = cur != self.seen
            self.seen = cur
            if changed:
                self.show("coarse")
                if self.timer is not None:
                    self.timer.start(QUIET_MS)
        except Exception:
            pass

    # ---- the swap
    def twins(self):
        return [(e, e["lod"]) for e in self.w.entries.values() if isinstance(e.get("lod"), dict)]

    def show(self, state):
        """The coarse or the fine actors on show (no render here)."""
        if state == self.state:
            return
        self.state = state
        coarse = state == "coarse"
        for e, t in self.twins():
            try:
                t["actor"].SetVisibility(coarse)
                e["actor"].SetVisibility(not coarse)
            except Exception:
                pass

    def exact(self):
        self.show("fine")

    def settle(self):
        """The camera has been still: the fine surfaces are drawn again."""
        if self.state != "coarse":
            return
        self.show("fine")
        try:
            self.w.plotter.render()
        except Exception:
            pass

    # ---- making the twins
    def prepare(self):
        """Queue the parts that have no twin yet; they are made one by one between the events of the window."""
        self.queue = []
        if not self.active() or self.builder is None:
            return
        self.queue = [cid for cid, e in self.w.entries.items() if "lod" not in e]
        if self.queue:
            self.builder.start(0)

    def make_all(self):
        """Make every queued twin now (tests; also what a script wants before it measures)."""
        while self.queue:
            self._make(self.queue.pop(0))

    def _build_next(self):
        if not self.queue:
            return
        gen = self.gen
        cid = self.queue.pop(0)
        try:
            if gen == self.gen:
                self._make(cid)
        finally:
            if self.queue and gen == self.gen and self.builder is not None:
                self.builder.start(0)

    def _make(self, cid):
        w = self.w
        e = w.entries.get(cid)
        c = w.asm.comp(cid)
        if e is None or c is None or "lod" in e or w.plotter is None:
            return
        e["lod"] = False                                   # "no twin": until one is made (and for a part that does not gain by one)
        mc = w.coarse_mesh(c)
        m = e["mesh"]
        if mc is None or mc.n_cells == 0 or mc.n_cells * MIN_GAIN > m.n_cells:
            return
        import view3d
        with w.lam_view():
            shaded = view3d.shading_on()
            if shaded and "Normals" not in mc.point_data:
                view3d.smooth_normals(mc, np.asarray(mc.cell_data["face"]))
            mt = mc.copy(deep=False)
            rgb = np.empty((mt.n_cells, 3), np.uint8)
            rgb[:] = np.asarray(e["tint"].cell_data["rgb"])[0]
            mt.cell_data["rgb"] = rgb
            a = w.plotter.add_mesh(mt, scalars="rgb", rgb=True, preference="cell", opacity=float(e["actor"].prop.opacity), smooth_shading=False, pickable=False,
                                   show_edges=False, reset_camera=False, render=False, **view3d.surface_style())
            if shaded:
                try:
                    a.prop.interpolation = "Phong"
                except Exception:
                    pass
        a.user_matrix = e["actor"].user_matrix
        a.SetVisibility(self.state == "coarse")
        if self.state == "coarse":
            e["actor"].SetVisibility(False)
        e["lod"] = {"actor": a, "tint": mt}
