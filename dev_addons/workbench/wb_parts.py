"""wb_parts.py - the Part and Assembly blocks of the workbench.

A PART block holds one part (the JSON of a .gpd file).  Double-click: the part is written to the project's workspace as an ordinary .gpd and opened in the usual part window; what
is edited there is read back into the block (when the project is saved, when the Workbench tab is shown again, before Update Project).  The block is READY when the part has a solid.

An ASSEMBLY block holds one assembly (the JSON of a .gpa file) with its own COPY of every part in it (core/asm_embed.py), so its data is self-contained.  Double-click opens the usual
assembly window in embed mode.  Its Parts cell takes the Part (and Assembly) blocks that are WIRED into it; the wire only OFFERS them: Insert Component lists them first and inserts
each as a LINKED component (the copy in the assembly remembers which block it follows, core/asm_links.py).  The other parts of the project, and "Browse for a file...", are inserted as
plain COPIES that nothing follows.  When a wired part changed, the Parts cell says refresh; coming back to the assembly's tab (or opening it) asks "Rebuild?" (Rebuild / Not now), the
Rebuild button renews the copies without asking, and Refresh Project does too; all of it is one undo step in the open assembly.  Edit Component on a linked component opens the Part
block's own editor.  A link whose block was deleted or unwired is "lost": the component keeps its last copy, and wiring the block in again follows it again.  Both kinds can be saved
out as a .gpd / .gpa file of their own (self-contained, with no links), and such a file can be imported as a block (wb_import).
"""
import copy
import json
import os

import asm_links as al
import wb_nodes as nodes
import wb_project as wp


def unique_path(folder, stem, ext):
    """folder/stem.ext, or folder/stem (2).ext ... when that exists (a file is never overwritten)."""
    p = os.path.join(folder, stem + ext)
    i = 2
    while os.path.exists(p):
        p = os.path.join(folder, f"{stem} ({i}){ext}")
        i += 1
    return p


def write_text(path, text):
    try:
        import fileio
        fileio.write_text(path, text)
    except ImportError:                                      # noqa: BLE001
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)


class DocAdapter(nodes.Adapter):
    """What a part and an assembly have in common: one file in the workspace, one window."""
    ext = ""
    key = ""                                                 # the field of node.data that holds the JSON object ("doc" / "asm")
    first_cell = "geometry"

    # ---- the file of the node in the workspace
    def path_of(self, tab, node):
        return os.path.join(nodes.workspace_of(tab, node), nodes.safe_stem(node.title) + self.ext)

    def empty(self):
        raise NotImplementedError

    def created(self, tab, node):
        """A new block starts as an empty part / assembly (so that opening it for the first time is not a change); one made with content is judged now."""
        if node.data.get(self.key) is None:
            node.data[self.key] = json.loads(self.empty())
            return
        # a block made with content (an import, the example): it says at once whether it is ready
        tab.project.set_ready(node.id, self.first_cell, bool(self.ready_of(tab, node, None, node.data[self.key])))

    def state(self, tab, node):
        return tab.node_state.setdefault(node.id, {})

    def materialize(self, tab, node):
        """Writes the block's content to its file in the workspace; -> the path.  (Only when its editor is not open: an open editor owns the file.)"""
        st = self.state(tab, node)
        p = self.path_of(tab, node)
        old = st.get("file")
        if old and old != p and os.path.exists(old):             # the block was renamed: its file follows
            try:
                os.replace(old, p)
            except OSError:
                pass
        st["file"] = p
        obj = node.data.get(self.key)
        write_text(p, json.dumps(obj, indent=1) if obj is not None else self.empty())
        return p

    def window_for(self, tab, node, path):
        raise NotImplementedError

    def open_cell(self, tab, node, key):
        w = tab.editor_of(node.id)
        if w is not None:
            h = tab.host
            if h is not None and hasattr(h, "tabs"):
                h.tabs.setCurrentWidget(w)
            return w
        tab.sync_editors()                                       # edits made in an editor that was closed since are taken first: the file is only a cache
        p = self.materialize(tab, node)
        w = self.window_for(tab, node, p)
        if w is None:
            return None
        st = self.state(tab, node)
        text = self.live_text(w)                                 # what the editor makes of the file is the baseline: opening a block is not a change
        st["base"] = json.loads(text)
        write_text(p, text)
        tab.show_editor(node, w)
        tab.say(f"{node.label} {node.title}: edit it in its tab. The project takes the changes when you save it or come back here.")
        return w

    # ---- reading back
    def live_text(self, w):
        raise NotImplementedError

    def ready_of(self, tab, node, w, obj):
        raise NotImplementedError

    def sync(self, tab, node):
        st = tab.node_state.get(node.id)
        if not st or "base" not in st:
            return None                                          # never opened: there is nothing to read back
        w = tab.editor_of(node.id)
        try:
            if w is not None:
                text = self.live_text(w)
            elif st.get("file") and os.path.isfile(st["file"]):
                with open(st["file"], encoding="utf-8") as f:
                    text = f.read()
            else:
                return None
            obj = json.loads(text)
        except Exception as ex:                                  # noqa: BLE001
            tab.say(f"'{node.title}' could not be read back: {ex}")
            return None
        if w is not None:                                        # the project has it now: the editor is not 'unsaved' any more
            try:
                if w.is_dirty():
                    w.save()
            except Exception:                                    # noqa: BLE001
                pass
        if obj == st["base"]:
            return None
        st["base"] = obj
        node.data[self.key] = obj
        tab.project.set_ready(node.id, self.first_cell, bool(self.ready_of(tab, node, w, obj)))
        return self.first_cell

    def closed(self, tab, node):
        w = tab.editor_of(node.id)
        h = tab.host
        if w is not None and h is not None and hasattr(h, "tabs"):
            try:
                if w.is_dirty():
                    w.save()                                     # (the block is going: no question about its unsaved changes)
            except Exception:                                    # noqa: BLE001
                pass
            i = h.tabs.indexOf(w)
            if i >= 0:
                h.close_tab(i)
        tab.node_state.pop(node.id, None)

    def export(self, tab, node, folder):
        if node.data.get(self.key) is None:
            raise ValueError(f"'{node.title}' is empty: there is nothing to save yet.")
        p = unique_path(folder, nodes.safe_stem(node.title), self.ext)
        write_text(p, json.dumps(node.data[self.key], indent=1))
        return p


class PartAdapter(DocAdapter):
    kind = "part"
    ext = ".gpd"
    key = "doc"

    def empty(self):
        import pm_model as pm
        return pm.Document().to_json()

    def window_for(self, tab, node, path):
        import pm_app
        return pm_app.MainWindow(path)

    def live_text(self, w):
        return w.doc.to_json()

    def ready_of(self, tab, node, w, obj):
        """A part is ready when it has a solid, or is only sketches (a frame, a profile: what a 1D analysis takes): the live Document says; a part that is not open is built
        once from its text."""
        if w is not None and getattr(w, "doc", None) is not None:
            return part_ready(w.doc)
        return doc_of_text(json.dumps(obj)) is not None and part_ready(doc_of_text(json.dumps(obj)))


SKETCH_ONLY = ("sketch", "refplane", "refaxis", "refpoint")


def part_ready(d):
    """True when the Document has a solid, or has nothing but sketches (and reference geometry) and at least one of them has something drawn in it."""
    if d.solid is not None:
        return True
    feats = [f for f in d.features if not f.get("suppressed")]
    if not feats or any(f.get("kind") not in SKETCH_ONLY for f in feats):
        return False
    return any(f.get("kind") == "sketch" and d.models.get(f["id"]) is not None and (d.models[f["id"]].pts or d.models[f["id"]].lns) for f in feats)


def doc_of_text(text):
    import pm_model as pm
    try:
        d = pm.Document.from_json(text)
        d.rebuild()
        return d
    except Exception:                                            # noqa: BLE001
        return None


def solid_of_text(text):
    d = doc_of_text(text)
    return d.solid if d is not None else None


class AssemblyAdapter(DocAdapter):
    kind = "assembly"
    ext = ".gpa"
    key = "asm"

    def empty(self):
        import asm_model as am
        return am.Assembly().to_json()

    def window_for(self, tab, node, path):
        import assembly
        h = tab.host
        w = assembly.AssemblyWindow(None, shell=h)
        w.embed = True                                           # inserted parts are copied in; an old file with paths is read as copies
        w.link_hook = LinkHook(tab, node)                        # the parts wired into the Parts cell: what linked components follow
        w.open_file(path)
        w.insert_hook = lambda win, t=tab, n=node: choose_and_insert(t, n, win)
        return w

    def open_cell(self, tab, node, key):
        w = super().open_cell(tab, node, key)
        if w is not None and hasattr(w, "link_rebuild"):
            w.link_rebuild(ask=True)                             # a wired part changed since the assembly was last here: "Rebuild?"
            w.refresh_tree()
        return w

    def sync(self, tab, node):
        out = super().sync(tab, node)
        self.relink(tab, node)                                   # components that were just inserted linked have taken what is wired: nothing waits
        return out

    def relink(self, tab, node):
        """A wire was made or removed (or anything else was edited in the schematic): a Parts cell that says refresh with nothing waiting is brought up to date (wiring a part in only
        OFFERS it)."""
        prj = tab.project
        if prj.status(node.id, "parts") != wp.REFRESH:
            return
        obj = node.data.get(self.key) or {}
        if not al.stale(obj.get("parts") or {}, link_sources_of(tab, node)):
            prj.mark_refreshed(node.id, "parts")

    def refresh(self, tab, node, key):
        """The Parts cell: the linked components take the new version of their parts (Refresh Project, or the cell's own refresh).  An open assembly renews them in its window (one undo
        step); a closed one in its data."""
        if key != "parts":
            return None
        w = tab.editor_of(node.id)
        if w is not None and hasattr(w, "link_rebuild"):
            w.link_rebuild(ask=False)
            return None
        tab.sync_editors(skip={node.id})
        obj = node.data.get(self.key)
        if obj is None:
            return None
        if al.pull(obj.get("parts") or {}, link_sources_of(tab, node)):
            st = tab.node_state.get(node.id)
            if st and "base" in st:                              # it was opened once: its file and the state it was read at are what the data is now (else the next reading takes the old file)
                self.materialize(tab, node)
                st["base"] = copy.deepcopy(obj)
            tab.project.touch(node.id, "geometry")
            tab.project.set_ready(node.id, "geometry", bool(self.ready_of(tab, node, None, obj)))
        return None

    def export(self, tab, node, folder):
        """The assembly as a .gpa of its own: the links point into THIS project, so a file written out has none."""
        if node.data.get(self.key) is None:
            raise ValueError(f"'{node.title}' is empty: there is nothing to save yet.")
        obj = copy.deepcopy(node.data[self.key])
        al.strip(obj.get("parts") or {})
        p = unique_path(folder, nodes.safe_stem(node.title), self.ext)
        write_text(p, json.dumps(obj, indent=1))
        return p

    def live_text(self, w):
        w.sync_embedded()
        return w.asm.to_json()

    def ready_of(self, tab, node, w, obj):
        """An assembly is ready when at least one of its components has a solid."""
        if w is not None and hasattr(w, "asm"):
            for c in w.asm.components:
                if c.get("derived"):
                    continue
                d = w.part_doc(c)
                if d is not None and d.solid is not None:
                    return True
            return False
        return bool(obj.get("components"))


# ---------------------------------------------------------------------------------------------------------------------------- linked components
def wired_into(tab, node):
    """The ids of the Part, Assembly and Truss Generator blocks wired into the Parts cell of an assembly block."""
    return [k.a for k in tab.project.incoming_all(node.id, "parts")]


def block_object(tab, n):
    """(the JSON of what a block gives an assembly as it is now, "part" | "assembly") or (None, "") for a block with no content.  A part gives its part, an assembly its assembly, a
    Truss Generator its truss as a sub-assembly (members inside it)."""
    if n.kind == "part":
        return n.data.get("doc"), "part"
    if nodes.is_assembly(n.kind):                            # the 3D Assembly, and the 3D assembly a 2D Assembly stands for
        return n.data.get("asm"), "assembly"
    if n.kind == "truss":
        import wb_tools
        return wb_tools.truss_assembly(tab, n), "assembly"
    return None, ""


def link_sources_of(tab, node):
    """{block id: the JSON of its part / assembly / truss as the project has it now} of the blocks wired into the assembly's Parts cell (a block with no content is left out)."""
    out = {}
    for nid in wired_into(tab, node):
        n = tab.project.nodes.get(nid)
        if n is None:
            continue
        obj, _kind = block_object(tab, n)
        if obj is not None:
            out[nid] = obj
    return out


class LinkHook:
    """What an assembly window in the workbench asks about the parts that its linked components follow (assembly.AssemblyWindow.link_hook)."""
    def __init__(self, tab, node):
        self.tab, self.node = tab, node

    def sources(self, win, fresh=True):
        if fresh:
            self.tab.sync_editors(skip={self.node.id})            # a part edited in its own tab goes into the project first
        return link_sources_of(self.tab, self.node)

    def edit(self, win, lid):
        n = self.tab.project.nodes.get(lid)
        a = nodes.adapter_for(n.kind) if n is not None else None
        return self.tab.open_cell(lid, getattr(a, "first_cell", "") or "geometry")

    def describe(self, win, lid):
        n = self.tab.project.nodes.get(lid)
        return f"{n.label} {n.title}" if n is not None else lid

    def pulled(self, win):
        """The copies were renewed in the window: the Parts cell is up to date (the geometry cell follows when the project reads the window back)."""
        prj = self.tab.project
        if self.node.id in prj.nodes:
            prj.mark_refreshed(self.node.id, "parts")
            self.tab.scene.refresh()


# ---------------------------------------------------------------------------------------------------------------------------- Insert Component from the project
def project_sources(tab, exclude=None):
    """[{"name", "kind": "part" | "assembly", "text", "node": id, "linked": wired into the assembly that asks}] of the Part and Assembly blocks of the project that have content, newest
    state (editors are read back first); the ones wired into the assembly come first."""
    tab.sync_editors(skip={exclude} if exclude else ())            # (not the assembly that is being worked on: it is the one asking)
    wired = set(wired_into(tab, tab.project.nodes[exclude])) if exclude in tab.project.nodes else set()
    out = []
    for n in tab.project.nodes.values():
        if n.id == exclude or (n.kind not in ("part", "truss") and not nodes.is_assembly(n.kind)):
            continue
        if n.kind == "truss" and n.id not in wired:             # a truss is built to be offered: only the ones wired into this assembly
            continue
        obj, kind = block_object(tab, n)
        if obj is None:
            continue
        out.append({"name": nodes.safe_stem(n.title), "kind": kind, "text": json.dumps(obj), "node": n.id, "linked": n.id in wired, "what": "truss" if n.kind == "truss" else kind})
    return sorted(out, key=lambda it: not it["linked"])


def choose_sources(tab, items, parent=None):
    """Asks which of the project's parts to insert.  -> ("project", [items chosen]) | ("browse", None) | (None, None) for Cancel.  (Replaced in the tests.)"""
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QAbstractItemView, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout
    d = QDialog(parent)
    d.setWindowTitle("Insert Component")
    v = QVBoxLayout(d)
    v.addWidget(QLabel("Parts and assemblies of this project.\nThe ones wired into this assembly are inserted LINKED: they follow the part when it changes.\nThe others are COPIED: nothing follows them."))
    lst = QListWidget()
    lst.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    heads = {True: "Wired into this assembly (linked)", False: "Other parts of the project (copies)"}
    last = None
    for it in items:
        if it.get("linked", False) != last:                      # a heading that cannot be picked starts each group
            last = it.get("linked", False)
            hd = QListWidgetItem(heads[last])
            hd.setFlags(Qt.ItemFlag.NoItemFlags)
            lst.addItem(hd)
        li = QListWidgetItem(f"{tab.project.nodes[it['node']].label}  {it['name']}   ({it.get('what') or ('part' if it['kind'] == 'part' else 'assembly')})")
        li.setData(0x100, it)
        lst.addItem(li)
    v.addWidget(lst)
    res = {"how": None}
    h = QHBoxLayout()
    b_ins, b_browse, b_cancel = QPushButton("Insert"), QPushButton("Browse for a file..."), QPushButton("Cancel")
    b_ins.clicked.connect(lambda: (res.update(how="project"), d.accept()))
    b_browse.clicked.connect(lambda: (res.update(how="browse"), d.accept()))
    b_cancel.clicked.connect(d.reject)
    h.addStretch(1)
    for b in (b_ins, b_browse, b_cancel):
        h.addWidget(b)
    v.addLayout(h)
    d.resize(460, 340)
    d.exec()
    if res["how"] == "project":
        return "project", [lst.item(i).data(0x100) for i in range(lst.count()) if lst.item(i).isSelected() and lst.item(i).data(0x100) is not None]
    return (res["how"], None)


def choose_and_insert(tab, node, win):
    """The Insert Component hook of an assembly window in the workbench.  -> True when it did the inserting (or the user cancelled), False to let the file dialog open."""
    items = project_sources(tab, exclude=node.id)
    if not items:
        return False
    how, chosen = choose_sources(tab, items, win)
    if how == "browse":
        return False
    if how == "project" and chosen:
        win.insert_files([{"name": it["name"], "kind": it["kind"], "text": it["text"], "link": it["node"] if it.get("linked") else None} for it in chosen])
    return True


nodes.register(PartAdapter())
nodes.register(AssemblyAdapter())
