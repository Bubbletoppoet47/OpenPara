"""The items a STEP / STL export writes (export_items; the Save As dialog itself is save_as.py), and the File > Import STEP flow (Qt side of exchange.py).  The same flow opens a .step / .stp file chosen in File > Open,
dropped on the window or given on the command line: run_import(shell, path)."""
import contextlib
import os

from PyQt6.QtWidgets import QFileDialog, QMessageBox

import exchange as ex


def export_items(win):
    """[(name, solid placed in the world)], whether it is an assembly, and a default file name - for the current tab (None if it is not a part or assembly)."""
    if hasattr(win, "asm") and hasattr(win, "solid_of"):
        items = []
        for c in win.asm.components:
            if c.get("hidden") or c.get("suppressed"):
                continue
            s = win.solid_of(c)
            if s is not None:
                items.append((c["name"], ex.place(s, win.asm.T4(c))))
        base = os.path.splitext(win.title())[0]
        return items, True, base
    if hasattr(win, "ensure_built"):
        win.ensure_built()                       # edits made inside a sketch are built into the part first
    if hasattr(win, "doc") and hasattr(win.doc, "solid"):
        return [(os.path.splitext(win.title())[0], win.doc.solid)], False, os.path.splitext(win.title())[0]
    return None, False, ""


def import_doc(name, solid, source):
    """A new part document whose first feature is the imported body."""
    import pm_model as pm
    d = pm.Document()
    d.add(pm.new_feature("imported", brep=ex.pack(solid), source=source, name=name))
    d.rebuild()
    return d


STEP_EXTS = (".step", ".stp")


def is_step(path):
    return str(path).lower().endswith(STEP_EXTS)


def _busy(shell, text):
    """The "Just a second..." card of the program window while something slow runs (nothing when the shell has none)."""
    b = getattr(shell, "busy", None)
    return b(text) if callable(b) else contextlib.nullcontext()


# The Insert Component window of an assembly: Browse... takes our files and STEP files.
INSERT_FILTER = "All supported files (*.gpd *.gpa *.step *.stp);;Part (*.gpd);;Assembly (*.gpa);;STEP (*.step *.stp)"


def ask_solids_how(parent, name, count):
    """A STEP file with several solids is inserted into an assembly: how should they come in?  -> "each" | "assembly" | "one" | None (cancelled).  (The program's tests replace this.)"""
    box = QMessageBox(parent)
    box.setWindowTitle("Insert STEP")
    box.setText(f"{name} holds {count} solids. How should they come in?")
    b_each = box.addButton("One component per solid", QMessageBox.ButtonRole.AcceptRole)
    b_asm = box.addButton("One sub-assembly", QMessageBox.ButtonRole.AcceptRole)
    b_one = box.addButton("One component with all solids", QMessageBox.ButtonRole.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.exec()
    c = box.clickedButton()
    return "each" if c is b_each else "assembly" if c is b_asm else "one" if c is b_one else None


def step_items(parent, path):
    """A STEP file as what an assembly window inserts: [{"name", "kind": "part" | "assembly", "text": the JSON, "link": None}], copies that go INTO the assembly (nothing follows the file).
    One solid is one part.  Several ask (ask_solids_how): a part per solid (they keep their places in relation to each other: they carry "group" and "group_min_x"), one sub-assembly whose
    components are the solids, or one part with all of them.  -> the list, or None (cancelled, or the file could not be read: a message says why)."""
    import json
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication
    src = os.path.basename(str(path))
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        with _busy(getattr(parent, "shell", None), "Reading " + src):
            solids = ex.read_step(path)
    except Exception as e:                                            # noqa: BLE001 - a file that is not a STEP file, or holds no solids
        QApplication.restoreOverrideCursor()
        QMessageBox.warning(parent, "Insert STEP", f"{src} could not be read: {e}")
        return None
    QApplication.restoreOverrideCursor()
    base = os.path.splitext(src)[0]

    def part(name, solid):
        return json.loads(import_doc(name, solid, src).to_json())

    if len(solids) == 1:
        return [{"name": solids[0][0], "kind": "part", "text": json.dumps(part(*solids[0])), "link": None}]
    how = ask_solids_how(parent, src, len(solids))
    if how is None:
        return None
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        if how == "one":
            from build123d import Compound
            return [{"name": base, "kind": "part", "text": json.dumps(part(base, Compound([s for _n, s in solids]))), "link": None}]
        if how == "assembly":
            import asm_model as am
            a = am.Assembly()
            for n, s in solids:
                a.add_component(a.embed_part(n, "part", part(n, s)), name=n, fixed=True)      # (the solids already sit where they belong: every component is fixed at the origin)
            return [{"name": base, "kind": "assembly", "text": a.to_json(), "link": None}]
        lo = min(s.bounding_box().min.X for _n, s in solids)
        return [{"name": n, "kind": "part", "text": json.dumps(part(n, s)), "link": None, "group": base, "group_min_x": lo} for n, s in solids]
    finally:
        QApplication.restoreOverrideCursor()


def expand_step_files(parent, files):
    """The files an assembly window was given with every STEP file replaced by its items (step_items); the rest, and the order, are kept.  A STEP file that was cancelled or could
    not be read is left out."""
    out = []
    for f in files:
        if isinstance(f, str) and is_step(f):
            out += step_items(parent, f) or []
        else:
            out.append(f)
    return out


def run_import(shell, path=None):
    """Brings a STEP file in as a new part (several solids: asks whether to make one part each, one assembly or one part).  `path` is the file
    (File > Open, a drop, the command line); without it a file dialog asks (File > Import STEP).  Returns the new tab, a list of them, or None
    (cancelled, or the file could not be read: then a message says why and no tab is made)."""
    p = path
    if not p:
        p, _ = QFileDialog.getOpenFileName(shell, "Import STEP", "", "STEP (*.step *.stp);;All files (*)")
    if not p:
        return None
    src = os.path.basename(p)
    try:
        with _busy(shell, "Reading " + src):
            items = ex.read_step(p)
    except Exception as e:
        QMessageBox.warning(shell, "Import STEP", f"That file could not be read: {e}")
        return None
    try:                                                         # (the next File > Open starts in this folder)
        import recent
        recent.set_last_folder(p)
    except Exception:
        pass
    base = os.path.splitext(src)[0]
    if len(items) == 1:
        return open_part_doc(shell, items[0][0], items[0][1], src)
    box = QMessageBox(shell)
    box.setWindowTitle("Import STEP")
    box.setText(f"{src} holds {len(items)} solids. How should they open?")
    b_each = box.addButton("One part per solid", QMessageBox.ButtonRole.AcceptRole)
    b_asm = box.addButton("One assembly (parts saved in a folder)", QMessageBox.ButtonRole.AcceptRole)
    b_one = box.addButton("One part with all solids", QMessageBox.ButtonRole.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.exec()
    c = box.clickedButton()
    if c is b_each:
        return [open_part_doc(shell, n, s, src) for n, s in items]
    if c is b_one:
        from build123d import Compound
        return open_part_doc(shell, base, Compound([s for _n, s in items]), src)
    if c is b_asm:
        return import_as_assembly(shell, items, p, base)
    return None


def open_part_doc(shell, name, solid, src):
    with _busy(shell, "Opening " + src):
        return _open_part_doc(shell, name, solid, src)


def _open_part_doc(shell, name, solid, src):
    d = import_doc(name, solid, src)
    w = shell.new_part()
    w.doc = d
    w.update_all(fit=True)
    w.saved_json = ""                                           # an unsaved new part: closing it asks
    return w


def import_as_assembly(shell, items, step_path, base):
    folder = QFileDialog.getExistingDirectory(shell, "Folder for the new parts and the assembly", os.path.dirname(step_path))
    if not folder:
        return None
    paths = []
    for n, s in items:
        fp = os.path.join(folder, ex.safe(n) + ".gpd")
        open(fp, "w", encoding="utf-8").write(import_doc(n, s, os.path.basename(step_path)).to_json())
        paths.append((n, fp))
    w = shell.new_assembly()
    w.path = os.path.join(folder, base + ".gpa")
    for n, fp in paths:
        w.asm.add_component(fp, name=n, fixed=True)           # the solids already sit where they belong, so every component is fixed at the origin
    w.solve_all()
    w.update_all(fit=True)
    w.save()
    return w
