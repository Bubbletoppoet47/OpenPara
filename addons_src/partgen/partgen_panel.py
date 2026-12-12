"""partgen_panel.py - the Part Generator as a panel in the left column of the Part window (it used to be a window of its own).

One panel for every generated part: the Part type at the top (changed while the part is new), then the boxes of that type.
  gears      Size, Advanced, Placement, and what is worked out from them (the part shows faded in the view while the panel is open)
  wire mesh  1 Where: the Plane box and the Boundary box (click them in the view)   2 Offset   3 Pattern   what is worked out
The numbers are boxes of the Part window itself (win.expr_edit) so formulas, the Globals and File > Units work as everywhere else.
"""
import re

import partgen
import wiremesh_feature as wf
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QButtonGroup, QComboBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import ui_kit as K
from mate_slots import PromptBar, SlotBox

CHOICE_TEXT = {"right": "Right hand", "left": "Left hand", "Top": "Z (Top plane)", "Front": "-Y (Front plane)", "Right": "X (Right plane)",
               "outline": "Outline", "centre": "Tube centre", "in": "Inward", "out": "Outward",
               "chicken": "Chicken wire", "welded": "Welded mesh", "chain": "Chain link", "no": "No", "yes": "Yes", **dict(partgen.SIZE_MODES)}
SEG_CSS = (f"QPushButton {{ padding:4px 10px; border:1px solid {K.LINE}; background:white; color:{K.INK}; }}"
           f"QPushButton:checked {{ background:{K.TEAL}; color:white; border-color:{K.TEAL}; font-weight:600; }}"
           f"QPushButton:hover:!checked {{ background:{K.BG}; }}")


def kind_of(f):
    return f.get("gen") if f.get("gen") in partgen.PART_TYPES else "Spur gear"


def raw_of(f):
    f.setdefault("params", {})
    for k, v in partgen.defaults(kind_of(f)).items():
        f["params"].setdefault(k, v)
    return f["params"]


def place_of(f):
    p = f.setdefault("place", {})
    for k, _l, d in partgen.PLACEMENT:
        p.setdefault(k, d)
    return p


# ------------------------------------------------------------------------------------------- small controls
def seg(options, current, on_pick):
    """A row of buttons of which one is on: options [(value, text)]."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)
    grp = QButtonGroup(w)
    grp.setExclusive(True)
    for i, (v, text) in enumerate(options):
        b = QPushButton(text)
        b.setCheckable(True)
        b.setChecked(v == current)
        b.setStyleSheet(SEG_CSS)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setProperty("value", v)
        b.clicked.connect(lambda _c=False, v=v: on_pick(v))
        grp.addButton(b)
        h.addWidget(b, 1)
    w.group = grp
    return w


def section(title, number=None, open_=True, summary=None, help_text=None):
    s = K.Section("partgen", number, title, open_=open_, help_text=help_text, summary=summary)
    inner = QWidget()
    form = QFormLayout(inner)
    form.setContentsMargins(0, 0, 0, 0)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    s.body.addWidget(inner)
    return s, form


def set_params(win, f, **kv):
    """Change parameters (a step to undo) and rebuild."""
    win.snapshot()
    f["params"].update(kv)
    win.update_all()


def combo_row(win, form, f, k, label, options, tip=""):
    cb = QComboBox()
    for v in options:
        cb.addItem(CHOICE_TEXT.get(v, v), v)
    cb.setCurrentIndex(max(0, cb.findData(str(f["params"].get(k)))))
    cb.setToolTip(tip)
    cb.activated.connect(lambda _i: cb.currentData() != str(f["params"].get(k)) and set_params(win, f, **{k: cb.currentData()}))
    K.tame_combo(cb, 12)
    form.addRow(label, cb)
    return cb


def param_rows(win, form, f, defs):
    """The boxes of a list of parameters (partgen's (key, label, default, kind, tip))."""
    for k, label, _d, t, tip in defs:
        if t.startswith("choice"):
            opts = t.split(":")[1].split("|")
            if k in ("src", "side", "pattern"):                  # few and short: a row of buttons shows all of them at once
                w = seg([(v, CHOICE_TEXT.get(v, v)) for v in opts], str(f["params"].get(k)), lambda v, k=k: set_params(win, f, **{k: v}) if v != str(f["params"].get(k)) else None)
                w.setToolTip(tip)
                form.addRow(label, w)
            else:
                combo_row(win, form, f, k, label, opts, tip)
        else:
            e = win.expr_edit(form, label, f, k, store=f["params"], kind="length" if t == "length" else "number")
            e.setToolTip(tip + "\n" + e.toolTip())


# ------------------------------------------------------------------------------------------- read-outs
def fill_rows(lay, rows):
    while lay.rowCount():
        lay.removeRow(0)
    for lab, txt in rows:
        v = QLabel(txt)
        v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addRow(lab, v)


def mesh_rows(win, f):
    import unitctl
    s = wf.stats(win.doc, f)
    if s is None:
        return []
    L, mu, _du, per_kg, _dd = unitctl.mass_units()
    return [("Mesh area", unitctl.area_text(s["area"], 5)), ("Wire in the mesh", unitctl.length_text(s["length"], 5)),
            ("Wires (pieces)", f"{s['pieces']:,}"), ("Loose cut ends", f"{s['ends']:,}"),
            ("Open area", f"{100.0 * s['open']:.1f} %"), ("Mass", f"{s['mass'] * per_kg:.4g} {mu}")]


def gear_rows(win, f):
    v = partgen.numbers(kind_of(f), f.get("params") or {}, win.doc.num)
    return partgen.readouts(kind_of(f), v), partgen.warnings(kind_of(f), v)


# ------------------------------------------------------------------------------------------- the panel
def pick_text(win, spec):
    try:
        import part_refgeo
        return part_refgeo.describe(win, spec)
    except Exception:
        return spec.get("k", "pick")


def switch_kind(win, f, kind):
    """The part type was changed (only while the part is new): each type keeps what was typed while the panel is open."""
    old = kind_of(f)
    if kind == old:
        return
    win.snapshot()
    stash = win.__dict__.setdefault("pg_raw", {}).setdefault(f["id"], {})
    stash[old] = dict(f.get("params") or {})
    m = re.fullmatch(re.escape(old.replace(" ", "-")) + r"(\d+)", f.get("name") or "")
    f["gen"] = kind
    f["params"] = dict(stash.get(kind) or partgen.defaults(kind))
    if m:
        f["name"] = kind.replace(" ", "-") + m.group(1)
    win.pg = None
    win.update_all()


def panel(win, form, f):
    kind = kind_of(f)
    raw_of(f)
    place_of(f)
    new = win.created_new == f["id"]
    win.pg_upd = None
    # ---- the part type
    cb = QComboBox()
    group = None
    for name, spec in partgen.PART_TYPES.items():
        if spec["group"] != group:
            group = spec["group"]
            cb.addItem(group)
            cb.model().item(cb.count() - 1).setEnabled(False)
        cb.addItem("   " + name, name)
        if name == kind:
            cb.setCurrentIndex(cb.count() - 1)
    cb.setEnabled(new)
    cb.setToolTip("What to make.  A part keeps its type; to make another type, add a new part." if not new else "What to make")
    cb.activated.connect(lambda _i: cb.currentData() and switch_kind(win, f, cb.currentData()))
    form.addRow("Part type", cb)
    if new and partgen.is_solid(kind):
        b = QPushButton("Gear systems...")
        b.setToolTip("A gear train or a planetary set: works out the gears together and opens each one as a part (a new tab each).")
        b.clicked.connect(lambda: open_systems(win, f))
        form.addRow(b)
    if partgen.is_solid(kind):
        gear_panel(win, form, f, kind)
    else:
        mesh_panel(win, form, f, kind)


def open_systems(win, f):
    import partgen_dialog
    dlg = partgen_dialog.GearSystemsDialog(win.doc, win)
    dlg.exec()
    if dlg.systems_done:                                # the parts are open in their own tabs: this empty one goes
        win.pm_cancel()


def gear_panel(win, form, f, kind):
    main, adv = partgen.param_defs(kind)
    s1, f1 = section(kind, "1")
    param_rows(win, f1, f, main)
    form.addRow(s1)
    raw = f["params"]
    s2, f2 = section("Advanced", None, open_=any(str(raw.get(k, dd)) != str(dd) for k, _l, dd, _t, _tip in adv))
    param_rows(win, f2, f, adv)
    form.addRow(s2)
    s3, f3 = section("Placement", None, open_=False)
    pl = place_of(f)
    cb = QComboBox()
    for v in ("Top", "Front", "Right"):
        cb.addItem(CHOICE_TEXT[v], v)
    cb.setCurrentIndex(max(0, cb.findData(pl.get("plane", "Top"))))
    cb.activated.connect(lambda _i: cb.currentData() != pl.get("plane") and (win.snapshot(), pl.__setitem__("plane", cb.currentData()), win.update_all()))
    f3.addRow("Axis along", cb)
    for k, label, _d in partgen.PLACEMENT[1:]:
        win.expr_edit(f3, label, f, k, store=pl, kind="length")
    form.addRow(s3)
    s4, f4 = section("Calculated", None)
    form.addRow(s4)
    msg = QLabel("")
    msg.setWordWrap(True)
    form.addRow(msg)

    def upd():
        st = win.doc.status.get(f["id"], "")
        try:
            rows, warns = gear_rows(win, f)
        except Exception as ex:
            rows, warns = [], [str(ex) or type(ex).__name__]
        fill_rows(f4, rows)
        msg.setStyleSheet(f"color:{K.BAD};" if st.startswith("error") else f"color:{K.WARN};")
        msg.setText(st[7:] if st.startswith("error") else "\n".join(warns))
    upd()
    win.pg_upd = upd


def mesh_panel(win, form, f, kind):
    pk = wf.picks_of(f)
    st = win.pg if isinstance(win.pg, dict) and win.pg.get("fid") == f["id"] else None
    if st is None:                                      # opened: the first pick that is still missing waits for a click
        st = win.pg = {"fid": f["id"], "slot": "plane" if not pk["plane"] else "bnd" if not pk["bnd"] else None}
    src = f["params"].get("src", "outline")
    # ---- the prompt
    done = bool(pk["plane"] and pk["bnd"])
    if st["slot"] == "plane":
        bar = PromptBar("Pick the plane the mesh lies in: click a plane or a flat face", "1 of 2")
    elif st["slot"] == "bnd" and not pk["bnd"]:
        bar = PromptBar("Pick the boundary: click edges or flat faces" if src == "outline" else "Pick the tubes: click a flat face of each one, its round face, or the top of a frame", "2 of 2")
    elif done and st["slot"] == "bnd":
        bar = PromptBar("Mesh laid.  Click more to add to the boundary, or press OK", "", tone="done")
    elif done:
        bar = PromptBar("Mesh laid.  Press OK, or click a box below to change it", "", tone="done")
    else:
        bar = PromptBar("Click the Plane or the Boundary box, then click in the view", "")
    form.addRow(bar)
    # ---- 1 Where
    s1, f1 = section("Where", "1")
    box = QWidget()
    bl = QVBoxLayout(box)
    bl.setContentsMargins(0, 0, 0, 0)
    bl.setSpacing(6)
    ptxt = pick_text(win, pk["plane"]) if pk["plane"] else ""
    sp = SlotBox(0, "Plane", ptxt, "click a plane or a flat face", st["slot"] == "plane")
    btxt = ""
    if pk["bnd"]:
        btxt = pick_text(win, pk["bnd"][0]) if len(pk["bnd"]) == 1 else f"{len(pk['bnd'])} picked"
    sb = SlotBox(1, "Boundary" if src == "outline" else "Tubes", btxt,
                 "click edges or flat faces" if src == "outline" else "click a flat face of each tube, or a frame's top", st["slot"] == "bnd")
    if len(pk["bnd"]) > 1:
        sb.frame.setToolTip("\n".join(pick_text(win, q) for q in pk["bnd"]))
    for sbx in (sp, sb):
        bl.addWidget(sbx)

    def activate(i):
        st["slot"] = "plane" if i == 0 else "bnd"
        win.say("Click a plane or a flat face." if i == 0 else "Click an edge or a face." if src == "outline" else "Click a flat face of a tube, its round face, or the top of a frame.")
        win.show_props()
        win.draw()

    def clear(i):
        win.snapshot()
        if i == 0:
            pk["plane"] = None
        else:
            pk["bnd"] = []
        st["slot"] = "plane" if i == 0 else "bnd"
        win.update_all()
    sp.picked.connect(activate)
    sb.picked.connect(activate)
    sp.cleared.connect(clear)
    sb.cleared.connect(clear)
    f1.addRow(box)
    w = seg([("outline", CHOICE_TEXT["outline"]), ("centre", CHOICE_TEXT["centre"])], src, lambda v: change_src(win, f, v))
    w.setToolTip(dict((k, tip) for k, _l, _d, _t, tip in partgen.MESH_PARAMS)["src"])
    f1.addRow("Boundary from", w)
    form.addRow(s1)
    # ---- 2 Offset
    byk = {k: (k, label, dd, t, tip) for k, label, dd, t, tip in partgen.MESH_PARAMS}
    s2, f2 = section("Offset", "2")
    param_rows(win, f2, f, [byk["offset"], byk["side"]])
    form.addRow(s2)
    # ---- 3 Pattern
    s3, f3 = section("Pattern", "3")
    param_rows(win, f3, f, [byk["pattern"], byk["mesh"], byk["wire"], byk["angle"]])
    form.addRow(s3)
    s4, f4 = section("Advanced", None, open_=str(f["params"].get("detail", "no")) != "no" or str(f["params"].get("twists", "1.5")) != "1.5")
    param_rows(win, f4, f, partgen.MESH_ADVANCED)
    form.addRow(s4)
    s5, f5 = section("Calculated", None)
    form.addRow(s5)
    msg = QLabel("")
    msg.setWordWrap(True)
    form.addRow(msg)

    def upd():
        fill_rows(f5, mesh_rows(win, f))
        msg.setStyleSheet(f"color:{K.WARN};")
        msg.setText("")
    upd()
    win.pg_upd = upd


def change_src(win, f, v):
    if v == f["params"].get("src", "outline"):
        return
    win.snapshot()
    f["params"]["src"] = v
    wf.picks_of(f)["bnd"] = []                          # what is picked means something else now
    win.pg = {"fid": f["id"], "slot": "bnd"}
    win.update_all()
