"""wb_parts.py - the Part and Assembly blocks of the workbench.

A PART block holds one part (the JSON of a .gpd file).  Double-click: the part is written to the project's workspace as an ordinary .gpd and opened in the usual part window; what
is edited there is read back into the block (when the project is saved, when the Workbench tab is shown again, before Update Project).  The block is READY when the part has a solid.

An ASSEMBLY block holds one assembly (the JSON of a .gpa file) with its own COPY of every part in it (core/asm_embed.py), so its data is self-contained.  Double-click opens the usual
assembly window in embed mode.  Its Parts cell takes the Part (and Assembly) blocks that are WIRED into it; the wire only OFFERS them: Insert Component lists them first and inserts
each as a LINKED component (the copy in the assembly remembers which block it follows, core/asm_links.py).  The other parts of the project, and "Browse for a file...", are inserted as
plain COPIES that nothing follows (Browse... takes our files and STEP files).  When a wired part changed, the Parts cell says refresh; coming back to the assembly's tab (or opening it) asks "Rebuild?" (Rebuild / Not now), the
Rebuild button renews the copies without asking, and Refresh Project does too; all of it is one undo step in the open assembly.  Edit Component on a linked component opens the Part
block's own editor.  A link whose block was deleted or unwired is "lost": the component keeps its last copy, and wiring the block in again follows it again.  Both kinds can be saved
out as a .gpd / .gpa file of their own (self-contained, with no links), and such a file can be imported as a block (wb_import).

LINKED STANDALONES (wb_linked.py): a block can be saved as a linked standalone (the project rewrites the file whenever it is saved and the block changed).  A block that was made from such
a file FOLLOWS it: it is read-only (a double-click opens the project that made it, at that block), and it renews itself when the file changes.  An assembly component inserted from such a file
follows the file the same way (link id "file:...", the entry keeps the file's path), so a chain part file -> assembly file -> project stays current.
"""
import copy
import json
import os

import asm_cfg_follow
import asm_links as al
import wb_linked as wl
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
        if wl.is_linked_copy(node):                              # it follows a file: the edit path is the project that made it
            return wl.open_origin(tab, node)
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

    def head_key(self, node):
        return "geometry"                                    # the first cell is the Sheets table: a double-click on the name opens the part

    def open_cell(self, tab, node, key):
        """The geometry cell opens the part; the Sheets table cell opens the Sheets block that is wired into it (its window, with the table)."""
        if key != "table":
            return super().open_cell(tab, node, key)
        return open_table_sheet(tab, node)

    def refresh(self, tab, node, key):
        """The Sheets table cell: the part takes the table section of the wired sheet (wb_partsheet.py)."""
        if key != "table":
            return None
        if wl.is_linked_copy(node):
            return f"'{node.title}' follows a file made by another project, so a sheet here cannot change it: break the link to make it an editable copy first."
        import wb_partsheet
        return wb_partsheet.pull(tab, node, self)

    def relink(self, tab, node):
        """A wire was removed: a part that no sheet drives any more owns its table again."""
        import wb_partsheet
        wb_partsheet.relink_part(tab, node, self)

    def ready_of(self, tab, node, w, obj):
        """A part is ready when it has a solid, or is only sketches (a frame, a profile: what a 1D analysis takes): the live Document says; a part that is not open is built
        once from its text."""
        if w is not None and getattr(w, "doc", None) is not None:
            return part_ready(w.doc)
        return doc_of_text(json.dumps(obj)) is not None and part_ready(doc_of_text(json.dumps(obj)))


def open_table_sheet(tab, node):
    """The Sheets table cell of a Part or Assembly block: opens the Sheets block that is wired into it (its window, with the table)."""
    import wb_partsheet
    srcs = wb_partsheet.sheets_blocks(tab, node)
    if not srcs:
        tab.say(f"{node.label} {node.title}: no Sheets block is wired into its Sheets table cell. Wire the Sheets cell of a Sheets block into it; double-click it then to open that sheet.")
        return None
    n = srcs[0]
    if len(srcs) > 1:
        tab.say(f"{node.label} {node.title}: {len(srcs)} sheets are wired into its Sheets table cell; opening {n.title}.")
    a = nodes.adapter_for("sheets")
    return tab.open_cell(n.id, (a.first_cell if a is not None else "") or "document")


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

    def head_key(self, node):
        return "geometry"                                        # the first cell is the Sheets table: a double-click on the name opens the assembly

    def open_cell(self, tab, node, key):
        if key == "table":                                       # the Sheets table cell opens the Sheets block that is wired into it (its window, with the table)
            return open_table_sheet(tab, node)
        w = super().open_cell(tab, node, key)
        if w is not None and hasattr(w, "link_rebuild"):
            w.link_rebuild(ask=True)                             # a wired part changed since the assembly was last here: "Rebuild?"
            w.refresh_tree()
        return w

    def relink_table(self, tab, node):
        """A wire was removed: an assembly that no sheet drives any more owns its table again (wb_partsheet.py)."""
        import wb_partsheet
        wb_partsheet.relink_part(tab, node, self)

    def sync(self, tab, node):
        out = super().sync(tab, node)
        self.relink(tab, node)                                   # components that were just inserted linked have taken what is wired: nothing waits
        return out

    def relink(self, tab, node):
        """A wire was made or removed (or anything else was edited in the schematic): a Parts cell that says refresh with nothing waiting is brought up to date (wiring a part in only
        OFFERS it).  An assembly whose sheet was unwired owns its table again."""
        self.relink_table(tab, node)
        prj = tab.project
        if prj.status(node.id, "parts") != wp.REFRESH:
            return
        obj = node.data.get(self.key) or {}
        if not al.stale(obj.get("parts") or {}, link_sources_of(tab, node)):
            prj.mark_refreshed(node.id, "parts")

    def refresh(self, tab, node, key):
        """The Sheets table cell: the assembly takes the assembly table of the wired sheet (wb_partsheet.py).  The Parts cell: the linked components take the new version of their parts
        (Refresh Project, or the cell's own refresh).  An open assembly renews them in its window (one undo step); a closed one in its data."""
        if key == "table":
            if wl.is_linked_copy(node):
                return f"'{node.title}' follows a file made by another project, so a sheet here cannot change it: break the link to make it an editable copy first."
            import wb_partsheet
            return wb_partsheet.pull(tab, node, self)
        if key != "parts":
            return None
        w = tab.editor_of(node.id)
        if w is not None and hasattr(w, "link_rebuild"):
            w.link_rebuild(ask=False)
            if hasattr(w, "follow_configs"):                     # the table's rows follow the configurations of the linked parts (also when no part changed: a first time)
                w.follow_configs(linked_only=True)
            return None
        tab.sync_editors(skip={node.id})
        obj = node.data.get(self.key)
        if obj is None:
            return None
        ren = {}
        import asm_model as am
        pulled = al.pull(obj.get("parts") or {}, link_sources_of(tab, node), ren)
        if ren:                                                  # a configuration the part renamed: the components (and the table's rows) that use it keep using it
            al.follow(obj.get("components") or [], obj.get("cfg") or {}, ren, lambda c: am.embed_key(c["path"]) if am.is_embedded(c.get("path", "")) else None)
        if self.follow_configs(obj) or pulled:
            st = tab.node_state.get(node.id)
            if st and "base" in st:                              # it was opened once: its file and the state it was read at are what the data is now (else the next reading takes the old file)
                self.materialize(tab, node)
                st["base"] = copy.deepcopy(obj)
            tab.project.touch(node.id, "geometry")
            tab.project.set_ready(node.id, "geometry", bool(self.ready_of(tab, node, None, obj)))
        return None

    @staticmethod
    def follow_configs(obj):
        """The table of an assembly nobody has open follows the configurations of its linked parts (asm_cfg_follow.py).  -> True when it changed."""
        import asm_model as am
        parts, cfg = obj.get("parts") or {}, obj.get("cfg")
        if not cfg:
            return False

        def ent_of(c):
            return parts.get(am.embed_key(c["path"])) if am.is_embedded(c.get("path", "")) else None
        comps = [c for c in obj.get("components") or [] if not c.get("derived") and (ent_of(c) or {}).get(al.LINK)]

        def part_cfg_of(c):
            ent = ent_of(c)
            return (ent.get(al.field_of(ent)) or {}).get("cfg") if ent else None
        before = copy.deepcopy(cfg)
        asm_cfg_follow.follow(cfg, comps, part_cfg_of)
        return cfg != before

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


def block_object(tab, n, into=None):
    """(the JSON of what a block gives an assembly as it is now, "part" | "assembly") or (None, "") for a block with no content.  A part gives its part, an assembly its assembly, a
    Truss Generator its truss as a sub-assembly (members inside it), a Fencing Generator block its frame and fence as one assembly, a Chain Generator block its input and its locked links as one assembly.
    into: the block that takes it.  A truss is laid flat in the XY plane for a 2D Assembly and stands on the plane of its sketch for everything else (a 3D Assembly, the Fence and the Chain blocks, no consumer)."""
    if n.kind == "part":
        return n.data.get("doc"), "part"
    if nodes.is_assembly(n.kind):                            # the 3D Assembly, and the 3D assembly a 2D Assembly stands for
        return n.data.get("asm"), "assembly"
    if n.kind == "truss":
        import wb_tools
        return wb_tools.truss_assembly(tab, n, flat=into is not None and into.kind == "assembly2d"), "assembly"
    if n.kind == "fence":
        import wb_tools
        return wb_tools.fence_assembly(tab, n), "assembly"
    if n.kind == "chain":
        import wb_tools
        return wb_tools.chain_assembly(tab, n), "assembly"
    return None, ""


def link_sources_of(tab, node):
    """{block id: the JSON of its part / assembly / truss / fence as the project has it now} of the blocks wired into the assembly's Parts cell (a block with no content is left out)."""
    out = {}
    for nid in wired_into(tab, node):
        n = tab.project.nodes.get(nid)
        if n is None:
            continue
        obj, _kind = block_object(tab, n, into=node)
        if obj is not None:
            out[nid] = obj
    own = node.data.get("asm")
    if isinstance(own, dict) and wl.has_file_entries(own):        # the components that follow a file: what the files hold now
        out.update(wl.file_sources(own.get("parts") or {}, wl.bases_of(tab, node)))
    return out


LOST_TEXT = "The part this component followed is not wired to this assembly any more (or was deleted). The component keeps its last copy; wire the part in again to follow it."


def file_entry(win, lid):
    """The entry of the assembly window's parts that follows the file with link id `lid`."""
    parts = getattr(getattr(win, "asm", None), "parts", None) or {}
    for ent in parts.values():
        if isinstance(ent, dict) and ent.get(al.LINK) == lid:
            return ent
    return None


def ask_link_or_copy(win, path, title):
    """A file that a project saved as a linked standalone is inserted: follow it, or take a plain copy?  -> "link" | "copy" | None (cancel).  (Replaced in the tests.)"""
    from PyQt6.QtWidgets import QMessageBox
    box = QMessageBox(win)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle("Insert component")
    box.setText(f"{os.path.basename(path)} is a linked standalone: another project keeps it up to date.")
    box.setInformativeText("Follow it (the component renews itself when the file changes; to edit it, open the project that made it), or take a plain copy that you can edit here?")
    b_link = box.addButton("Follow the file", QMessageBox.ButtonRole.AcceptRole)
    b_copy = box.addButton("Copy, don't link", QMessageBox.ButtonRole.ActionRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.exec()
    return "link" if box.clickedButton() is b_link else "copy" if box.clickedButton() is b_copy else None


class LinkHook:
    """What an assembly window in the workbench asks about the parts that its linked components follow (assembly.AssemblyWindow.link_hook)."""
    def __init__(self, tab, node):
        self.tab, self.node = tab, node

    def sources(self, win, fresh=True):
        if fresh:
            self.tab.sync_editors(skip={self.node.id})            # a part edited in its own tab goes into the project first
        out = link_sources_of(self.tab, self.node)
        parts = getattr(getattr(win, "asm", None), "parts", None)
        if parts and wl.has_file_entries({"parts": parts}):       # (the open window may hold components that follow a file and are not in the block's data yet)
            out.update(wl.file_sources(parts, wl.bases_of(self.tab, self.node)))
        return out

    def file_item(self, win, path):
        """A file brought into the open assembly: -> the item that follows the file (a linked standalone, when the person says follow), None for an ordinary file or a copy, False to skip it."""
        if not wl.is_linked_file(path):
            return None
        obj = wl.read_file(path)
        m = wl.marker_of(obj)
        origin = (m.get("origin") or {}).get("project") or ""
        if self.tab.path and origin and os.path.normcase(os.path.abspath(origin)) == os.path.normcase(os.path.abspath(self.tab.path)):
            return None                                           # this project writes that file: following it would be a loop
        kind = wl.kind_of_path(path)
        title = os.path.splitext(os.path.basename(path))[0]
        how = ask_link_or_copy(win, path, title)
        if how is None:
            return False
        body = wl.without_marker(obj)
        if kind == "assembly":
            wl.refresh_chain(body, [path, self.tab.path])         # (the parts of an assembly file are the files they follow, as they are now)
        if how == "copy":
            return {"name": title, "kind": kind, "text": json.dumps(body), "link": None}
        link = wl.link_to(path, self.tab.path)
        return {"name": title, "kind": kind, "text": json.dumps(body), "link": wl.file_token(link), "extra": {"file": link}}

    def edit_note(self, win, lid):
        """What the assembly says after Edit Component on a component that follows a file (None: its usual text)."""
        if str(lid).startswith(wl.FILE_LINK):
            return "This component follows a file: the project that made it is open. Change it there and save; this project brings the change in when you come back."
        return None

    def lost_text(self, win, lid):
        ent = file_entry(win, lid) if str(lid).startswith(wl.FILE_LINK) else None
        if ent is None:
            return LOST_TEXT
        f = ent.get("file") or {}
        return (f"The file this component follows ({os.path.basename(str(f.get('abs') or f.get('rel') or ''))}) was not found. The component keeps its last copy; put the file back where it was "
                "and it follows it again.")

    def edit(self, win, lid):
        if str(lid).startswith(wl.FILE_LINK):
            ent = file_entry(win, lid)
            f = (ent or {}).get("file")
            p = wl.find(f, self.tab.path) if f else None
            if p is None:
                self.tab.say("The file this component follows was not found.")
                return None
            return wl.open_origin_of_file(self.tab, p, (ent or {}).get("name", ""))
        n = self.tab.project.nodes.get(lid)
        a = nodes.adapter_for(n.kind) if n is not None else None
        return self.tab.open_cell(lid, getattr(a, "first_cell", "") or "geometry")

    def describe(self, win, lid):
        if str(lid).startswith(wl.FILE_LINK):
            ent = file_entry(win, lid)
            f = (ent or {}).get("file") or {}
            return "the file " + os.path.basename(str(f.get("abs") or f.get("rel") or lid))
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
        if n.id == exclude or (n.kind not in ("part", "truss", "fence", "chain") and not nodes.is_assembly(n.kind)):
            continue
        if n.kind in ("truss", "fence", "chain") and n.id not in wired:  # a truss, a fence or a chain is built to be offered: only the ones wired into this assembly
            continue
        obj, kind = block_object(tab, n, into=tab.project.nodes.get(exclude))
        if obj is None:
            continue
        out.append({"name": nodes.safe_stem(n.title), "kind": kind, "text": json.dumps(obj), "node": n.id, "linked": n.id in wired, "what": n.kind if n.kind in ("truss", "fence", "chain") else kind})
    return sorted(out, key=lambda it: not it["linked"])


ROW_H = 38


class InsertDialog:
    """The Insert Component window.  A drop-down chooses what the list shows: Linked (the parts wired into this assembly: they are inserted linked, they follow their block), Whole Project,
    Parts, Assemblies, Trusses (the modes that have something).  Rows are ticked; Insert puts the ticked ones in (a tick stays when the drop-down is changed), Browse... opens a file
    dialog for our files and STEP files, Cancel closes.  The class builds the dialog (.dlg); choose_sources runs it."""

    def __init__(self, tab, items, parent=None):
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget)
        import ui_kit
        self.items = items
        self.how = None
        d = self.dlg = QDialog(parent)
        d.setWindowTitle("Insert Component")
        d.setStyleSheet("QDialog { background:#ffffff; } QLabel { background:transparent; }"
                        f"QComboBox {{ border:none; border-bottom:1px solid {ui_kit.LINE}; padding:6px 2px; background:#ffffff; font-weight:600; color:{ui_kit.INK}; }}"
                        "QComboBox::drop-down { border:none; width:22px; }"
                        "QScrollArea { border:none; background:#ffffff; }"
                        "QScrollBar:vertical { width:8px; background:transparent; }"
                        "QScrollBar::handle:vertical { background:#cfd6e0; border-radius:4px; min-height:30px; }"
                        "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }")
        v = QVBoxLayout(d)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(6)
        self.modes = [(label, pred) for label, pred in (("Linked", lambda it: it.get("linked", False)), ("Whole Project", lambda it: True),
                                                        ("Parts", lambda it: it.get("what", it["kind"]) == "part"), ("Assemblies", lambda it: it.get("what", it["kind"]) == "assembly"),
                                                        ("Trusses", lambda it: it.get("what") == "truss"), ("Fences", lambda it: it.get("what") == "fence"),
                                                        ("Chains", lambda it: it.get("what") == "chain")) if any(pred(it) for it in items)]
        self.combo = QComboBox()
        for label, pred in self.modes:
            self.combo.addItem(f"{label}   ({sum(1 for it in items if pred(it))})", label)
        v.addWidget(self.combo)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        inner = QWidget()
        self.col = QVBoxLayout(inner)
        self.col.setContentsMargins(0, 0, 0, 0)
        self.col.setSpacing(0)
        self.rows = []                                       # [(item, row widget, check box, "linked" dot)]
        for it in items:
            f = QFrame()
            f.setObjectName("row")
            f.setFixedHeight(ROW_H)
            f.setStyleSheet("QFrame#row { background:#ffffff; }")
            f.setCursor(Qt.CursorShape.PointingHandCursor)
            h = QHBoxLayout(f)
            h.setContentsMargins(4, 0, 6, 0)
            h.setSpacing(10)
            cb = QCheckBox()
            h.addWidget(cb)
            dot = QLabel("●")
            dot.setFixedWidth(10)
            dot.setStyleSheet(f"color:{ui_kit.TEAL if it.get('linked') else 'transparent'}; font-size:9px;")
            dot.setToolTip("Linked: it follows its block" if it.get("linked") else "")
            h.addWidget(dot)
            node = tab.project.nodes.get(it["node"])
            name = QLabel(it["name"])
            name.setToolTip(f"{node.label}  {it['name']}" if node is not None else it["name"])
            h.addWidget(name, 1)
            kind = QLabel((it.get("what") or ("part" if it["kind"] == "part" else "assembly")) + (f"  ·  ×{it['here']} here" if it.get("here") else ""))
            kind.setStyleSheet(f"color:{ui_kit.FAINT}; font-size:11px;")
            h.addWidget(kind)
            cb.toggled.connect(lambda on, f=f: (f.setStyleSheet(f"QFrame#row {{ background:{'#f1f6ff' if on else '#ffffff'}; }}"), self.sync()))
            f.mousePressEvent = lambda ev, cb=cb: cb.toggle()          # a click anywhere on the row ticks it
            self.col.addWidget(f)
            self.rows.append((it, f, cb, dot))
        self.col.addStretch(1)
        self.area.setWidget(inner)
        v.addWidget(self.area)
        self.note = QLabel("Linked parts follow their block. The rest are inserted as copies.")
        self.note.setStyleSheet(f"color:{ui_kit.FAINT}; font-size:11px; padding:4px 2px 0 2px;")
        v.addWidget(self.note)
        v.addSpacing(4)
        h = QHBoxLayout()
        h.setSpacing(6)
        flat = f"QPushButton {{ border:none; color:{ui_kit.MUTED}; padding:7px 12px; }} QPushButton:hover {{ color:{ui_kit.INK}; }}"
        self.b_browse = QPushButton("Browse...")
        self.b_browse.setToolTip("Pick a part (.gpd), an assembly (.gpa) or a STEP file (.step, .stp) from a folder. It comes in as a copy.")
        self.b_browse.setStyleSheet(flat)
        self.b_cancel = QPushButton("Cancel")
        self.b_cancel.setStyleSheet(flat)
        self.b_ins = ui_kit.primary(QPushButton("Insert"))
        h.addWidget(self.b_browse)
        h.addStretch(1)
        h.addWidget(self.b_cancel)
        h.addWidget(self.b_ins)
        v.addLayout(h)
        self.b_ins.clicked.connect(lambda: (setattr(self, "how", "project"), d.accept()))
        self.b_browse.clicked.connect(lambda: (setattr(self, "how", "browse"), d.accept()))
        self.b_cancel.clicked.connect(d.reject)
        self.combo.currentIndexChanged.connect(self.show_mode)
        self.b_ins.setDefault(True)
        d.setFixedWidth(440)
        self.show_mode()
        self.sync()

    def mode(self):
        return self.combo.currentData()

    def shown(self):
        """The items the list shows in the chosen mode."""
        pred = dict(self.modes)[self.mode()]
        return [it for it in self.items if pred(it)]

    def show_mode(self, *_a):
        shown = {id(it) for it in self.shown()}
        for it, f, cb, dot in self.rows:
            f.setVisible(id(it) in shown)
            dot.setVisible(self.mode() != "Linked")                  # (in the Linked list every row is linked)
        n = len(shown)
        self.area.setFixedHeight(ROW_H * min(6, max(1, n)) + 2)
        self.note.setVisible(self.mode() != "Linked")
        self.dlg.adjustSize()

    def chosen(self):
        """The ticked items, in the order of the list (also the ones the drop-down is not showing now)."""
        return [it for it, f, cb, dot in self.rows if cb.isChecked()]

    def sync(self):
        n = len(self.chosen())
        self.b_ins.setText(f"Insert ({n})" if n else "Insert")
        self.b_ins.setEnabled(n > 0)


def choose_sources(tab, items, parent=None):
    """Asks which of the project's parts to insert (InsertDialog).  -> ("project", [items chosen]) | ("browse", None) | (None, None) for Cancel.  (Replaced in the tests.)"""
    w = InsertDialog(tab, items, parent)
    w.dlg.exec()
    if w.how == "project":
        return "project", w.chosen()
    return (w.how, None)


def placed_count(win, nid):
    """How many components (3D assembly) or bodies (2D assembly) of the window follow block nid."""
    try:
        a = getattr(win, "asm", None)
        if a is not None:
            import asm_model as am
            keys = {k for k, v in a.parts.items() if v.get("link") == nid}
            return sum(1 for c in a.components if am.is_embedded(c["path"]) and am.embed_key(c["path"]) in keys)
        a = getattr(win, "a", None)
        if a is not None:
            mids = {m["id"] for m in a.models if m.get("src") == nid}
            return sum(1 for b in a.bodies if b["model"] in mids)
    except Exception:                                        # noqa: BLE001 - a count is only a hint
        pass
    return 0


def choose_and_insert(tab, node, win):
    """The Insert Component hook of an assembly window in the workbench.  -> True when it did the inserting (or the user cancelled), False to let the file dialog open (Browse...: our files
    and STEP files)."""
    items = project_sources(tab, exclude=node.id)
    if not items:
        return False
    for it in items:
        if it.get("linked"):
            it["here"] = placed_count(win, it["node"])
    how, chosen = choose_sources(tab, items, win)
    if how == "browse":
        return False
    if how == "project" and chosen:
        win.insert_files([{"name": it["name"], "kind": it["kind"], "text": it["text"], "link": it["node"] if it.get("linked") else None} for it in chosen])
    return True


nodes.register(PartAdapter())
nodes.register(AssemblyAdapter())
