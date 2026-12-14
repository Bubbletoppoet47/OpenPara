"""save_as.py - Save As for a part and an assembly (CFG-3): our own file, a STEP file or an STL file, of the configuration on screen, of several or of all of them.

File > Save As... (Ctrl+Shift+S) is the one place that writes a document out.  Its file box offers three types:
  Part (*.gpd) / Assembly (*.gpa)     the document's own file (the document moves to the new file)
  STEP, exact solid (*.step)           an export: the document stays where it is
  STL, triangle mesh (*.stl)           an export: the document stays where it is
A STEP or STL file asks its options in a second small box (fuse, one STL per component, tolerance, angle) and, when the document has more than one
configuration, WHICH configurations: the one on screen, the ones that are ticked, or all.  A configuration that is not on screen is built from a copy of the
document (the window is not touched): <name>_<configuration>.step next to the name that was typed.

In the editor of a Workbench block (the project keeps the document) Save As writes a copy that is not linked to anything: an assembly has its links to the
project's parts removed, the project's own copy is left alone, and this tab stays on the block's file.

Data functions (no windows):  kind_of, clean_name, file_for, folder_for, config_names, items_in, write, native_copy_text.
Windows: ask (the file box and the options box), do_export, save_copy.  Tests replace `ask_options` (the options box) and QFileDialog.getSaveFileName."""
import os
import re

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QLabel, QListWidget, QListWidgetItem,
                             QMessageBox, QRadioButton, QVBoxLayout)

import asm_links as al
import exchange as ex
import settings
import unitctl

STEP_EXTS = (".step", ".stp")
STL_EXTS = (".stl",)
STEP_FILTER = "STEP, exact solid (*.step *.stp)"
STL_FILTER = "STL, triangle mesh (*.stl)"

_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


# ------------------------------------------------------------------ names
def is_asm(win):
    return hasattr(win, "asm") and hasattr(win, "solid_of")


def kind_of(path, selected_filter=""):
    """"step" | "stl" | "native" for the file name that was typed (its extension wins) and the type the box had selected."""
    low = str(path).lower()
    if low.endswith(STEP_EXTS):
        return "step"
    if low.endswith(STL_EXTS):
        return "stl"
    if low.endswith((".gpd", ".gpa")):
        return "native"
    s = str(selected_filter or "")
    return "step" if s.startswith("STEP") else "stl" if s.startswith("STL") else "native"


def clean_name(text):
    """A configuration name as part of a file name: the characters Windows does not allow become _, no trailing dots or spaces, never a device name (CON, NUL ...)."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(text)).strip().rstrip(". ")
    if not s:
        return "config"
    return s + "_" if s.split(".")[0].upper() in _RESERVED else s


def file_for(path, cfg, ext=None):
    """<folder>/<name>_<configuration><ext> for the name that was typed (path)."""
    stem, e = os.path.splitext(path)
    return f"{stem}_{clean_name(cfg)}{ext or e}"


def folder_for(path, cfg=None):
    """The folder that holds the STL files of a document written one file per component: <folder>/<name> (or <name>_<configuration>) next to the name that was typed."""
    stem = os.path.splitext(path)[0]
    return stem if cfg is None else f"{stem}_{clean_name(cfg)}"


def config_names(win):
    """([configuration names], the active one) of a part or an assembly window."""
    m = win.asm if is_asm(win) else win.doc
    return list(m.cfg["names"]), m.cfg["active"]


# ------------------------------------------------------------------ what to write
def items_now(win):
    import exchange_dialog as xd
    return xd.export_items(win)


def items_in(win, name):
    """[(name, solid placed in the world)] of the part or assembly in configuration `name`, built from a COPY: the window, its document and its undo history stay as they are."""
    names, active = config_names(win)
    if name not in names:
        raise ValueError(f"There is no configuration called {name}.")
    if is_asm(win):
        import asm_model as am
        import asm_patterns
        import asm_sub
        win.sync_embedded()
        a = am.Assembly.from_json(win.asm.to_json())
        path = getattr(win, "path", None)
        stack = (asm_sub._ident(path),) if path else ()
        L = asm_sub.Loader(path, getattr(win, "shell", None), stack)
        L.asm = a
        L.wire(a)
        if name != a.cfg["active"]:
            a.cfg_apply(name)
        try:
            asm_patterns.rebuild_derived(L)
            a.solve()
            asm_patterns.rebuild_derived(L)
        except am.MateError:
            pass
        out = []
        for c in a.components:
            if c.get("hidden") or c.get("suppressed"):
                continue
            s = L.solid_of(c)
            if s is not None:
                out.append((c["name"], ex.place(s, a.T4(c))))
        return out
    if hasattr(win, "ensure_built"):
        win.ensure_built()
    base = os.path.splitext(win.title())[0]
    if name == active:
        return [(base, win.doc.solid)] if win.doc.solid is not None else []
    d = win.doc.copy()
    d.cfg_apply(name)
    d.rebuild()
    return [(base, d.solid)] if d.solid is not None else []


def write(win, path, v):
    """Writes a STEP or STL export.  v: {"step": bool, "fuse", "each", "tol" (mm), "ang", "configs": None (what is on screen) | [names]}.
    -> ([files and folders written], [configurations that have no solid and were left out])."""
    asm = is_asm(win)
    jobs = [(None, None)] if not v.get("configs") else [(n, file_for(path, n)) for n in v["configs"]]
    out, skipped = [], []
    for cfg, target in jobs:
        if cfg is None:
            items, _a, _b = items_now(win)
            if items is None:
                raise ValueError("Open a part or an assembly tab first.")
        else:
            items = items_in(win, cfg)
        items = [(n, s) for n, s in items if s is not None]
        if not items:
            if cfg is None:
                raise ValueError("There is nothing to export yet (no solid).")
            skipped.append(cfg)
            continue
        p = path if cfg is None else target
        if v["step"]:
            ex.export_step(p, items, v.get("fuse", False))
            out.append(p)
        elif asm and v.get("each"):
            d = folder_for(path, cfg)
            ex.export_stl_each(d, items, v["tol"], v["ang"])
            out.append(d)
        else:
            from build123d import Compound
            shape = items[0][1] if len(items) == 1 else Compound([s for _n, s in items])
            ex.export_stl(p, shape, v["tol"], v["ang"])
            out.append(p)
    if not out:
        raise ValueError("None of the configurations has a solid yet.")
    return out, skipped


def native_copy_text(win, path):
    """The text of the document as a file of its own for `path`: a part as it is; an assembly with no links, and the paths of its components made relative to the new place."""
    if not is_asm(win):
        win.ensure_built()
        return win.doc.to_json()
    import asm_model as am
    win.sync_embedded()
    a = am.Assembly.from_json(win.asm.to_json())
    al.strip(a.parts)
    base = os.path.dirname(os.path.abspath(path))
    for c in a.components:
        if am.is_embedded(c["path"]):
            continue
        try:
            ap = win.abs(c["path"]) if not os.path.isabs(c["path"]) else c["path"]
            c["path"] = os.path.relpath(ap, base)
        except ValueError:
            pass
    return a.to_json()


# ------------------------------------------------------------------ the options box
class ExportOptions(QDialog):
    """The options of a STEP or STL export, and which configurations to write."""

    def __init__(self, parent, step, asm, names, active):
        super().__init__(parent)
        self.step, self.names, self.active = bool(step), list(names), active
        self.setWindowTitle("Save as STEP" if step else "Save as STL")
        lay = QVBoxLayout(self)
        self.cfg_box = None
        if len(self.names) > 1:
            self.r_cur = QRadioButton(f"The configuration on screen ({active})")
            self.r_pick = QRadioButton("The configurations I tick")
            self.r_all = QRadioButton(f"All {len(self.names)} configurations")
            self.r_cur.setChecked(True)
            grp = QButtonGroup(self)
            for r in (self.r_cur, self.r_pick, self.r_all):
                grp.addButton(r)
                lay.addWidget(r)
            self.list = QListWidget()
            self.list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
            for n in self.names:
                it = QListWidgetItem(n)
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Unchecked)
                self.list.addItem(it)
            self.list.setMaximumHeight(110)
            lay.addWidget(self.list)
            self.r_cur.toggled.connect(self.sync)
            self.r_pick.toggled.connect(self.sync)
            self.r_all.toggled.connect(self.sync)
            self.list.itemChanged.connect(lambda _i: self.sync())
        form = QFormLayout()
        lay.addLayout(form)
        self.fuse = QCheckBox("Fuse everything into one solid")
        self.each = QCheckBox("One STL file per component (into a folder)")
        self.tol = QDoubleSpinBox()
        self.tol.setDecimals(5)
        self.tol.setRange(unitctl.to_disp(0.0005), unitctl.to_disp(5.0))            # shown in the program's unit (File > Units); the exporter gets mm
        self.tol.setSingleStep(unitctl.to_disp(0.005))
        self.tol.setValue(unitctl.to_disp(float(settings.get("surf_gap")) / 2.5 if settings.get("surf_gap") else 0.02))
        self.tol.setSuffix(" " + unitctl.length_unit())
        self.tol.setToolTip("How far the mesh may lie from the true surface. Smaller = finer mesh, bigger file.")
        self.ang = QDoubleSpinBox()
        self.ang.setDecimals(2)
        self.ang.setRange(0.02, 1.0)
        self.ang.setSingleStep(0.05)
        self.ang.setValue(0.2)
        self.ang.setSuffix(" rad")
        self.ang.setToolTip("The largest turn between neighbouring facets of a curved surface.")
        if step and asm:
            form.addRow(self.fuse)
        if not step:
            if asm:
                form.addRow(self.each)
            form.addRow("Surface tolerance", self.tol)
            form.addRow("Angle between facets", self.ang)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.ok_button = bb.button(QDialogButtonBox.StandardButton.Ok)
        self.sync()

    def sync(self, *_a):
        pick = self.cfg_box_mode() == "pick"
        if len(self.names) > 1:
            self.list.setEnabled(pick)
        many = self.cfg_box_mode() != "current"
        base = "STEP keeps the exact geometry; an assembly is written as separate named solids in their assembled positions." if self.step else \
            "STL is a mesh in mm; an assembly is written as one combined mesh in its assembled pose."
        if many:
            base += " One file for each configuration, named <name>_<configuration>."
        self.note.setText(base)
        self.ok_button.setEnabled(not (pick and not self.picked()))

    def cfg_box_mode(self):
        if len(self.names) < 2:
            return "current"
        return "all" if self.r_all.isChecked() else "pick" if self.r_pick.isChecked() else "current"

    def picked(self):
        return [self.list.item(i).text() for i in range(self.list.count()) if self.list.item(i).checkState() == Qt.CheckState.Checked]

    def values(self):
        mode = self.cfg_box_mode()
        return {"step": self.step, "fuse": self.step and self.fuse.isChecked(), "each": (not self.step) and self.each.isChecked(),
                "tol": unitctl.from_disp(self.tol.value()), "ang": self.ang.value(),
                "configs": None if mode == "current" else list(self.names) if mode == "all" else self.picked()}


def ask_options(win, step):
    """The options box of a STEP / STL export -> the values (see write), or None (cancelled).  (The program's tests replace this.)"""
    names, active = config_names(win)
    dlg = ExportOptions(win, step, is_asm(win), names, active)
    return dlg.values() if dlg.exec() else None


# ------------------------------------------------------------------ the file box
def native_filter(win, block):
    asm = is_asm(win)
    if block:
        return "Assembly on its own, no links (*.gpa)" if asm else "Part on its own (*.gpd)"
    return "Assembly (*.gpa)" if asm else "Part (*.gpd)"


def ask(win, as_new, start, block=False):
    """The file box.  as_new (Save As): the document's own type, STEP and STL; otherwise (the first Save of a document that has no file yet) only the document's own type.
    -> None (cancelled) | {"export": False, "path"} | {"export": True, "path", "v": the options}."""
    asm = is_asm(win)
    own = native_filter(win, block)
    filters = [own] + ([STEP_FILTER, STL_FILTER] if as_new else [])
    title = ("Save a copy of the assembly" if asm else "Save a copy of the part") if block else ("Save assembly" if not as_new and asm else "Save part" if not as_new else "Save As")
    p, sel = QFileDialog.getSaveFileName(win, title, start, ";;".join(filters))
    if not p:
        return None
    kind = kind_of(p, sel) if as_new else "native"
    if kind == "native":
        ext = ".gpa" if asm else ".gpd"
        return {"export": False, "path": p if p.endswith(ext) else p + ext}
    if kind == "step" and not p.lower().endswith(STEP_EXTS):
        p += ".step"
    if kind == "stl" and not p.lower().endswith(STL_EXTS):
        p += ".stl"
    v = ask_options(win, kind == "step")
    if v is None:
        return None
    return {"export": True, "path": p, "v": v}


def _busy(win, text):
    import contextlib
    b = getattr(getattr(win, "shell", None), "busy", None)
    return b(text) if callable(b) else contextlib.nullcontext()


def do_export(win, r):
    """Writes the STEP / STL export that `ask` returned.  The document is not changed (and is not 'saved').  -> True, or False when it failed (a message says why)."""
    from PyQt6.QtWidgets import QApplication
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        with _busy(win, "Writing " + os.path.basename(r["path"])):
            out, skipped = write(win, r["path"], r["v"])
    except Exception as e:                                           # noqa: BLE001 - a message, never a dead window
        QApplication.restoreOverrideCursor()
        QMessageBox.warning(win, "Save As", f"The export failed: {e}")
        return False
    QApplication.restoreOverrideCursor()
    win.__dict__["_copy_only"] = True                                # (the shell: nothing was saved, so the AutoSave text and the title stay as they are)
    kind = "STEP" if r["v"]["step"] else "STL"
    if len(out) == 1:
        msg = f"Exported {out[0]}"
    else:
        msg = f"Exported {len(out)} {kind} files next to {os.path.basename(r['path'])} ({', '.join(os.path.basename(p) for p in out[:3])}{' ...' if len(out) > 3 else ''})"
    if skipped:
        msg += f". Left out, no solid yet: {', '.join(skipped)}"
    win.say(msg)
    return True


def save_copy(win, start=""):
    """Save As in the editor of a Workbench block: a copy of the document that is not linked to anything, or a STEP / STL export.  The block keeps its document and this tab stays on
    the block's file.  -> True when something was written."""
    if not start:
        base = os.path.splitext(str(win.title()))[0] or ("assembly" if is_asm(win) else "part")
        start = base + (".gpa" if is_asm(win) else ".gpd")
    r = ask(win, True, start, block=True)
    if r is None:
        return False
    if r["export"]:
        return do_export(win, r)
    try:
        import fileio
        fileio.write_text(r["path"], native_copy_text(win, r["path"]))
    except Exception as e:                                           # noqa: BLE001
        QMessageBox.warning(win, "Save As", f"The copy could not be saved: {e}")
        return False
    win.__dict__["_copy_only"] = True
    win.say(f"A copy was saved to {r['path']}" + (" with no links to the project" if is_asm(win) else "") + ". The project keeps its own.")
    return True
