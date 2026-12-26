"""wb_tools.py - the tools that work on ONE document: Sheets (.opsheet), Documents (.opdoc), Controls (.opctl), Circuits (.opcirc) and the Truss Generator (.truss), as blocks of the workbench.

A block keeps the document as it would be saved on its own: node.data["file"] holds the bytes of the file (as text when they are text); the Truss Generator's document is a
FOLDER (project.json and the sketch), so node.data["files"] holds the files in it.  Double-click: the document is written to the project's workspace and opened in the tool's usual
tab (a new, empty one is made and saved there first); what is done in the tab is read back (when the project is saved, when the Workbench is shown again, before Update Project).
Saved on its own, the block is the ordinary file (or folder), which opens in the program like any other.  The cell is ready once the document has something in it (it was changed
in the tab).

Motor Control is a block with no wires, its document a FOLDER (motor.json and the last test's recording).  Visualize takes ONE Part or Assembly wired into its Model cell and keeps its own copy
of it in its project (a .gpv FOLDER: visualize.json, the copy in source/); the pictures and videos it renders (output/) are NOT packed into the project file (see VisualizeAdapter).

Two blocks have no wires in or out yet: the PDF Editor and the Annotator.  The PDF Editor's document is a FOLDER of the PDFs and page projects that are open in its tab (a file opened
from anywhere else is copied into it, so the project never depends on a file somewhere else).  The Annotator's dataset is too big to be packed into a project file: the block keeps a
LINK to the project folder (a folder with manifest.json) that the annotator window works in; the window of a new block starts a project in a temporary folder, and the block takes the
folder once the project is saved.  dataset_folder() gives that folder: it is what a Trainer block will be wired to later.
"""
import hashlib
import importlib
import json
import os
import shutil
import zipfile

import wb_nodes as nodes
import wb_parts
import wb_project as wp

# (block kind, tab kind of the add-on, extension, add-on, the document is a folder)
TOOLS = (("sheets", "sheets", ".opsheet", "Sheets", False), ("document", "documents", ".opdoc", "Documents", False), ("drawing", "drawing", ".opdraw", "Drawings", False), ("controls", "controls", ".opctl", "Systems and Controls", False), ("circuits", "circuits", ".opcirc", "Circuits", False),
         ("truss", "truss", ".truss", "Truss Generator", True), ("fence", "fence", ".fence", "Fencing Generator", True), ("assembly2d", "assembly2d", ".op2da", "2D Assembly", False),
         ("motor", "motor", ".motor", "Motor Control", True), ("chain", "chain", ".chain", "Chain Generator", True))


def fingerprint(path):
    """A fast fingerprint of a file or folder: names, sizes and times only (the contents of PDFs are not read each time the project looks at the block)."""
    h = hashlib.sha1()
    if os.path.isdir(path):
        for root, dirs, files in os.walk(path):
            dirs.sort()
            for fn in sorted(files):
                full = os.path.join(root, fn)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                h.update(f"{os.path.relpath(full, path).replace(os.sep, '/')}\0{st.st_size}\0{st.st_mtime_ns}\1".encode("utf-8"))
    else:
        st = os.stat(path)
        h.update(f"{st.st_size}\0{st.st_mtime_ns}".encode("utf-8"))
    return h.hexdigest()


def digest(path):
    """A fingerprint of a file, or of everything in a folder (names and bytes)."""
    h = hashlib.sha1()
    if os.path.isdir(path):
        for root, dirs, files in os.walk(path):
            dirs.sort()
            for fn in sorted(files):
                full = os.path.join(root, fn)
                h.update(os.path.relpath(full, path).replace(os.sep, "/").encode("utf-8") + b"\0")
                with open(full, "rb") as f:
                    h.update(f.read())
                h.update(b"\1")
    else:
        with open(path, "rb") as f:
            h.update(f.read())
    return h.hexdigest()


class FileToolAdapter(nodes.Adapter):
    first_cell = "document"

    def __init__(self, kind, tab_kind, ext, addon, folder=False):
        self.kind, self.tab_kind, self.ext, self.addon, self.folder = kind, tab_kind, ext, addon, folder
        self.slot = "files" if folder else "file"                # where the document is in node.data

    def available(self, tab):
        try:
            import addons
            ok = self.tab_kind in addons.tab_kinds()
        except Exception:                                        # noqa: BLE001
            ok = False
        return (True, "") if ok else (False, f"This tool needs the add-on '{self.addon}', which is not installed or is switched off (Add-ons).")

    def state(self, tab, node):
        return tab.node_state.setdefault(node.id, {})

    def file_of(self, tab, node):
        return os.path.join(nodes.workspace_of(tab, node), nodes.safe_stem(node.title) + self.ext)

    def exists(self, path):
        return os.path.isdir(path) if self.folder else os.path.isfile(path)

    def remove(self, path):
        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
            elif os.path.exists(path):
                os.remove(path)
        except OSError:
            pass

    def write(self, node, f):
        """The block's document into the workspace as `f`."""
        if self.folder:
            wp.unpack_folder(node.data[self.slot], f)
        else:
            wp.unpack_file(node.data[self.slot], os.path.dirname(f), os.path.basename(f))

    def pack(self, f):
        return wp.pack_folder(f) if self.folder else wp.pack_file(f)

    def open_cell(self, tab, node, key):
        w = tab.editor_of(node.id)
        h = tab.host
        if w is not None:
            if h is not None and hasattr(h, "tabs"):
                h.tabs.setCurrentWidget(w)
            return w
        if h is None or not hasattr(h, "new_addon_tab"):
            tab.say(f"'{node.title}' opens in the program window; there is none here.")
            return None
        tab.sync_editors()
        st = self.state(tab, node)
        f = self.file_of(tab, node)
        old = st.get("file")
        if old and old != f:
            self.remove(old)
        w = self.make_editor(h, node, f)
        if w is None:
            return None
        tab.adopt_editor(node, w)
        st["file"] = f
        st["base"] = self.fingerprint(f) if self.exists(f) else ""
        tab.say(f"{node.label} {node.title}: work in its tab. The project takes the changes when you save it or come back here.")
        return w

    def make_editor(self, h, node, f):
        """The tool's tab on the block's document `f` (written into the workspace from the block, or a new one that is saved there first)."""
        if node.data.get(self.slot):
            self.remove(f)                                       # (nothing left over from before is mixed into the document)
            self.write(node, f)
            return h.new_addon_tab(self.tab_kind, f)
        w = h.new_addon_tab(self.tab_kind, None)                 # a new document: the tool makes an empty one, which is saved in the workspace so that there is a file
        if w is not None:
            w.path = f
            w.save()
        return w

    def fingerprint(self, path):
        return digest(path)

    def sync(self, tab, node):
        st = tab.node_state.get(node.id)
        if not st or "base" not in st:
            return None
        w = tab.editor_of(node.id)
        f = st.get("file")
        if w is not None:
            try:
                if w.is_dirty():
                    w.save()
            except Exception as ex:                              # noqa: BLE001
                tab.say(f"'{node.title}' could not be saved into the project: {ex}")
        if not f or not self.exists(f):
            return None
        d = self.fingerprint(f)
        if d == st["base"]:
            return None
        st["base"] = d
        node.data[self.slot] = self.pack(f)
        tab.project.set_ready(node.id, self.first_cell, True)
        return [self.first_cell]

    def closed(self, tab, node):
        w = tab.editor_of(node.id)
        h = tab.host
        if w is not None and h is not None and hasattr(h, "tabs"):
            try:
                if w.is_dirty():
                    w.save()
            except Exception:                                    # noqa: BLE001
                pass
            i = h.tabs.indexOf(w)
            if i >= 0:
                h.close_tab(i)
        tab.node_state.pop(node.id, None)

    def export(self, tab, node, folder):
        tab.sync_editors()
        if not node.data.get(self.slot):
            raise ValueError(f"'{node.title}' has nothing in it yet: open it and make something first.")
        p = wb_parts.unique_path(folder, nodes.safe_stem(node.title), self.ext)
        os.makedirs(folder, exist_ok=True)
        self.write(node, p)
        return p


class SheetsSource:
    """What a Document block takes from the Sheets blocks wired into its Sheets data cell: their NAMED RANGES (as tables) and their CHARTS (as pictures), see sh_share.py.  `fetch()` is what
    the Document's window and Refresh work from: {Sheets block id: {"title", "tables", "charts", "notes", "skipped_tables", "skipped_charts"}}, read from the file each block keeps (what is
    open in a Sheets window is read back first), and kept while that file is the same."""

    def __init__(self, tab, node):
        self.tab, self.node = tab, node

    def blocks(self):
        prj = self.tab.project
        out = []
        for k in prj.incoming_all(self.node.id, "sheets"):
            n = prj.nodes.get(k.a)
            if n is not None and n.kind == "sheets" and n not in out:
                out.append(n)
        return out

    def fetch(self):
        self.tab.sync_editors(skip={self.node.id})
        return {n.id: (self.items(n) if n.data.get("file") else {"title": n.title, "tables": {}, "charts": {}, "skipped_tables": [], "skipped_charts": [],
                                                                "notes": [f"'{n.title}' has nothing in it yet: open it and put something in."]}) for n in self.blocks()}

    def items(self, n):
        sig = hashlib.sha1(json.dumps(n.data["file"], sort_keys=True).encode("utf-8")).hexdigest()
        st = self.tab.node_state.setdefault(n.id, {})
        cached = st.get("share")
        if cached and cached[0] == sig:
            return dict(cached[1], title=n.title)
        try:
            import sh_share
        except ImportError:
            return {"title": n.title, "tables": {}, "charts": {}, "notes": ["The Sheets add-on is not available here: nothing can be taken from this sheet."], "skipped_tables": [], "skipped_charts": []}
        folder = os.path.join(nodes.workspace_of(self.tab, n), "share")
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder, exist_ok=True)
        try:
            wp.unpack_file(n.data["file"], folder, "share.opsheet")
            out = sh_share.items_of(os.path.join(folder, "share.opsheet"))
        except Exception as ex:                                  # noqa: BLE001 - a sheet that cannot be read gives nothing, and says why
            out = {"tables": {}, "charts": {}, "notes": [f"The sheet could not be read: {type(ex).__name__}: {ex}"], "skipped_tables": [], "skipped_charts": []}
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        st["share"] = (sig, out)
        return dict(out, title=n.title)


class DocumentAdapter(FileToolAdapter):
    """Document: the block keeps ONE .opdoc (a zip: the text, the pictures, the PDF it was read from).  The window works on the block's own file: Save writes it, a PDF or an .opdoc
    that is opened or read in it replaces what is in it (after asking), Save as makes a copy elsewhere and leaves the block as it is (see DocumentsTab.attach_block_file).  The file
    can hold the PDF it was read from, so the block is fingerprinted by size and time and not read each time the project looks at it.

    The Sheets data cell takes any number of Sheets blocks.  The window puts their named ranges in as tables and their charts in as pictures that FOLLOW the sheet (dc_link.py); Refresh /
    Update Project writes the ones whose sheet changed again - in the open window as ONE undo step, in a document that is closed in the file."""

    def fingerprint(self, path):
        return fingerprint(path)

    def open_cell(self, tab, node, key):
        w = super().open_cell(tab, node, key)
        if w is not None and hasattr(w, "attach_sheets_source"):
            w.attach_sheets_source(SheetsSource(tab, node))
        return w

    def refresh(self, tab, node, key):
        if key != "sheets":
            return None
        sources = SheetsSource(tab, node).fetch()
        w = tab.editor_of(node.id)
        if w is not None and hasattr(w, "sync_links"):
            rep = w.sync_links(sources)
            for k in self.sync(tab, node) or []:                 # the window saved what it holds: the block takes it now
                tab.project.touch(node.id, k)
        else:
            rep = self.refresh_file(tab, node, sources)
        if rep.changed or rep.missing:
            tab.note(f"{node.label} {node.title}: " + rep.text())
        return None

    def refresh_file(self, tab, node, sources):
        """The linked tables and pictures of a document that is not open are written again from the wired Sheets blocks, and the document is saved back into the block."""
        import dc_link
        if not node.data.get(self.slot):
            return dc_link.Report()                              # never opened: nothing is linked yet
        f = os.path.join(nodes.workspace_of(tab, node), "refresh" + self.ext)
        self.write(node, f)
        try:
            rep = dc_link.sync_file(f, sources)
            if rep.changed:
                node.data[self.slot] = self.pack(f)
                tab.project.touch(node.id, self.first_cell)
        finally:
            self.remove(f)
        return rep

    def make_editor(self, h, node, f):
        w = super().make_editor(h, node, f)
        if w is not None and hasattr(w, "attach_block_file"):
            w.attach_block_file(f)
        return w

    @staticmethod
    def check_file(path):
        """An .opdoc that is imported must be a zip with an OpenPara document.json in it; ValueError says why not."""
        try:
            with zipfile.ZipFile(path) as z:
                if z.getinfo("document.json").file_size > 200 * 1024 * 1024:
                    raise ValueError("its text is far too big")
                doc = json.loads(z.read("document.json").decode("utf-8"))
        except (zipfile.BadZipFile, KeyError, UnicodeDecodeError, json.JSONDecodeError, OSError):
            raise ValueError("it is not a Documents file (a zip with a document.json in it)")
        if not isinstance(doc, dict) or doc.get("format") != "openpara-document":
            raise ValueError("it is not an OpenPara document")


class TrussHook:
    """What the Truss Generator window of a block asks the Workbench: the sketches of the Part wired into its Sketch cell, that part's document, and where to export."""

    def __init__(self, tab, node):
        self.tab, self.node = tab, node

    def part_block(self):
        """The Part block wired into the Sketch cell that has something in it, or None."""
        prj = self.tab.project
        for k in prj.incoming_all(self.node.id, "sketch"):
            n = prj.nodes.get(k.a)
            if n is not None and n.kind == "part" and n.data.get("doc") is not None:
                return n
        return None

    def take_text(self):
        """The wired part's document as it is now (what was edited in its own tab is read back first), or None when no part is wired."""
        self.tab.sync_editors(skip={self.node.id})
        n = self.part_block()
        return json.dumps(n.data["doc"]) if n is not None else None

    def sketch_choices(self):
        text = self.take_text()
        n = self.part_block()
        if text is None or n is None:
            return []
        import truss_core as tc
        sks = tc.sketch_ids(text)
        return [(f"Wired Part: {n.title}" + (f" - {nm}" if len(sks) > 1 else ""), text, sid) for sid, nm in sks]

    def export_folder(self, start=""):
        """The folder the person picks to export into ("" when cancelled).  The files go there and nowhere in the project: a truss is exported as it always was."""
        from PyQt6.QtWidgets import QFileDialog
        return QFileDialog.getExistingDirectory(self.tab, "Export the truss into a folder (nothing is added to the project)", "") or ""


def truss_assembly(tab, node):
    """The truss of a Truss Generator block as ONE sub-assembly with its members inside it (every configuration of the sketch in it): the JSON-able dict an assembly takes as a linked
    component.  Built once for the same content (kept in the block's state).  None when the truss has no sketch or no member that could be built, or the add-on is missing."""
    files = node.data.get("files")
    if not files:
        return None
    sig = hashlib.md5(json.dumps(files, sort_keys=True).encode("utf-8")).hexdigest()
    st = tab.node_state.setdefault(node.id, {})
    c = st.get("asm_cache")
    if c and c[0] == sig:
        return c[1]
    obj, why = None, ""
    folder = os.path.join(nodes.workspace_of(tab, node), "build.truss")
    shutil.rmtree(folder, ignore_errors=True)
    try:
        import truss_core as tc
        wp.unpack_folder(files, folder)
        p = tc.load(folder)
        sk = p.get("sketch")
        if sk and sk.get("doc") and p["members"]:
            obj, errs = tc.embedded_assembly(p, tc.source_of(p))
            if obj is None:
                why = "no member could be built: " + "; ".join(f"{k}: {v}" for k, v in list(errs.items())[:3])
        else:
            why = "it has no sketch or no member yet"
    except Exception as ex:                                      # noqa: BLE001
        why = f"{type(ex).__name__}: {ex}"
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    st["asm_cache"] = (sig, obj)
    st["asm_why"] = why
    return obj


class TrussAdapter(FileToolAdapter):
    """Truss Generator: ONE optional input, the Sketch cell, that takes the sketch of the Part wired into it (Refresh reads it again: the members, joints and profiles stay), and ONE
    output, the truss as a sub-assembly that an assembly takes in its Parts cell (linked: it follows the truss).  Exporting is the window's own and asks for a folder."""

    def open_cell(self, tab, node, key):
        w = super().open_cell(tab, node, key)
        if w is not None and hasattr(w, "attach_workbench"):
            w.attach_workbench(TrussHook(tab, node))
        return w

    def refresh(self, tab, node, key):
        if key != "sketch":
            return None
        hook = TrussHook(tab, node)
        text = hook.take_text()
        if text is None:
            return "The part wired into this cell is empty: there is no sketch to take."
        w = tab.editor_of(node.id)
        if w is not None and hasattr(w, "refresh_from_wired"):
            if getattr(w, "wb", None) is None:
                w.attach_workbench(hook)
            if w.refresh_from_wired(text) is None:
                return "the sketch could not be taken (see the message in the truss tab)"
            for k in self.sync(tab, node) or []:                 # the truss window saved what it holds: the block takes it now (what is wired to the truss follows)
                tab.project.touch(node.id, k)
            return None
        return self.refresh_closed(tab, node, text)

    def refresh_closed(self, tab, node, text):
        """The sketch of a truss that is not open is taken from the wired part, and the block keeps the result."""
        try:
            import truss_core as tc
        except ImportError:
            return "The Truss Generator add-on is not available here: the sketch was not taken."
        folder = os.path.join(nodes.workspace_of(tab, node), "refresh.truss")
        shutil.rmtree(folder, ignore_errors=True)
        try:
            if node.data.get(self.slot):
                wp.unpack_folder(node.data[self.slot], folder)
                p = tc.load(folder)
            else:
                p = tc.new_project(nodes.safe_stem(node.title))
            rep = tc.take_sketch(p, text)
            tc.save(p, folder)
            node.data[self.slot] = self.pack(folder)
        except Exception as ex:                                  # noqa: BLE001
            return f"{type(ex).__name__}: {ex}"
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        tab.project.touch(node.id, self.first_cell)
        tab.project.set_ready(node.id, self.first_cell, True)
        if rep.get("first"):
            tab.note(f"{node.label} {node.title}: sketch '{rep['name']}' taken from the wired part." + (f" It has more sketches ({', '.join(rep['others'])}): open the truss and tick them in Sketches in this truss to add their lines." if rep["others"] else ""))
        elif rep.get("missing_lines"):
            tab.note(f"{node.label} {node.title}: members whose sketch line is gone: " + ", ".join(rep["missing_lines"]) + ".")
        return None


class FenceHook:
    """What the Fencing Generator window of a block asks the Workbench: the assembly wired into its Source cell, and where to export the output."""

    def __init__(self, tab, node):
        self.tab, self.node = tab, node

    def source_block(self):
        """The block wired into the Source cell that has something in it (a Part, an Assembly, a 2D Assembly, a Truss Generator or another Fencing Generator block), or None."""
        prj = self.tab.project
        for k in prj.incoming_all(self.node.id, "source"):
            n = prj.nodes.get(k.a)
            if n is not None and n.id != self.node.id and wb_parts.block_object(self.tab, n)[0] is not None:
                return n
        return None

    def source(self):
        """(JSON text of the wired block as it is now, its name, "part" | "assembly") - what is edited in the wired block's own tab is read back first - or None when nothing is wired."""
        self.tab.sync_editors(skip={self.node.id})
        n = self.source_block()
        if n is None:
            return None
        obj, kind = wb_parts.block_object(self.tab, n)
        return json.dumps(obj), nodes.safe_stem(n.title), kind

    def export_file(self, start=""):
        """The .gpa file the person picks to save the output assembly as ("" when cancelled).  It goes there and nowhere in the project."""
        from PyQt6.QtWidgets import QFileDialog
        return QFileDialog.getSaveFileName(self.tab, "Save the output assembly (nothing is added to the project)", start, "Assembly (*.gpa)")[0] or ""


def fence_assembly(tab, node):
    """The output of a Fencing Generator block as ONE assembly (the frame and the fence together, the fence panels as parts): the JSON-able dict an assembly takes as a linked component.  Built
    once for the same content (kept in the block's state).  None when the block has no input or no panel that could be built, or the add-on is missing."""
    files = node.data.get("files")
    if not files:
        return None
    sig = hashlib.md5(json.dumps(files, sort_keys=True).encode("utf-8")).hexdigest()
    st = tab.node_state.setdefault(node.id, {})
    c = st.get("asm_cache")
    if c and c[0] == sig:
        return c[1]
    obj, why = None, ""
    folder = os.path.join(nodes.workspace_of(tab, node), "build.fence")
    shutil.rmtree(folder, ignore_errors=True)
    try:
        import fence_core as fc
        wp.unpack_folder(files, folder)
        p = fc.load(folder)
        if p.get("source") and p["panels"]:
            obj, errs = fc.make_output(p)
            if errs:
                why = "left out: " + "; ".join(f"{k}: {v}" for k, v in list(errs.items())[:3])
                if len([k for k in errs if k in {q["name"] for q in p["panels"]}]) >= len(p["panels"]):      # no panel could be built (one that only failed in some configurations is in it): there is no fence to give
                    obj = None
        else:
            why = "it has no input assembly or no panel yet"
    except Exception as ex:                                      # noqa: BLE001
        why = f"{type(ex).__name__}: {ex}"
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    st["asm_cache"] = (sig, obj)
    st["asm_why"] = why
    return obj


class FenceAdapter(FileToolAdapter):
    core = "fence_core"                                          # the module of the tool's engine (the Chain Generator takes the same wire with its own)
    noun = "fence"
    """Fencing Generator: ONE optional input, the Source cell, that takes the assembly wired into it (Refresh reads it again: the panels stay and so do the picks that still find their faces), and ONE
    output, the frame and the fence as one assembly that another assembly takes in its Parts cell (linked: it follows the fence).  Exporting is the window's own."""

    def open_cell(self, tab, node, key):
        w = super().open_cell(tab, node, key)
        if w is not None and hasattr(w, "attach_workbench"):
            w.attach_workbench(FenceHook(tab, node))
        return w

    def refresh(self, tab, node, key):
        if key != "source":
            return None
        hook = FenceHook(tab, node)
        got = hook.source()
        if got is None:
            return "Nothing is wired into this cell, or what is wired into it is empty: there is no assembly to take."
        w = tab.editor_of(node.id)
        if w is not None and hasattr(w, "refresh_from_wired"):
            if getattr(w, "wb", None) is None:
                w.attach_workbench(hook)
            w.refresh_from_wired()
            for k in self.sync(tab, node) or []:                 # the fence window saved what it holds: the block takes it now (what is wired to the fence follows)
                tab.project.touch(node.id, k)
            return None
        return self.refresh_closed(tab, node, got)

    def refresh_closed(self, tab, node, got):
        """The input of a fence that is not open is taken from the wired block, and the block keeps the result."""
        try:
            fc = importlib.import_module(self.core)
        except ImportError:
            return f"The {self.addon} add-on is not available here: the assembly was not taken."
        folder = os.path.join(nodes.workspace_of(tab, node), "refresh" + self.ext)
        shutil.rmtree(folder, ignore_errors=True)
        try:
            if node.data.get(self.slot):
                wp.unpack_folder(node.data[self.slot], folder)
                p = fc.load(folder)
            else:
                p = fc.new_project(nodes.safe_stem(node.title))
            text, name, origin = got
            p["source"] = fc.source_from_text(text, name, origin)
            fc.save(p, folder)
            node.data[self.slot] = self.pack(folder)
        except Exception as ex:                                  # noqa: BLE001
            return f"{type(ex).__name__}: {ex}"
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        tab.project.touch(node.id, self.first_cell)
        tab.project.set_ready(node.id, self.first_cell, True)
        tab.note(f"{node.label} {node.title}: the assembly '{name}' was taken from the wired block.")
        return None


def chain_assembly(tab, node):
    """The output of a Chain Generator block as ONE assembly (the input and the links, all of them instances of one link part): the JSON-able dict an assembly takes as a linked component, and
    Visualize takes as its model.  Built once for the same content (kept in the block's state).  None when the chain is not locked, or the add-on is missing."""
    files = node.data.get("files")
    if not files:
        return None
    sig = hashlib.md5(json.dumps(files, sort_keys=True).encode("utf-8")).hexdigest()
    st = tab.node_state.setdefault(node.id, {})
    c = st.get("asm_cache")
    if c and c[0] == sig:
        return c[1]
    obj, why = None, ""
    folder = os.path.join(nodes.workspace_of(tab, node), "build.chain")
    shutil.rmtree(folder, ignore_errors=True)
    try:
        import chain_core as cc
        wp.unpack_folder(files, folder)
        p = cc.load(folder)
        if p.get("lock"):
            obj, errs = cc.make_output(p)
            if errs:
                why = "; ".join(f"{k}: {v}" for k, v in list(errs.items())[:3])
        else:
            why = "the chain is not locked yet"
    except Exception as ex:                                      # noqa: BLE001
        why = f"{type(ex).__name__}: {ex}"
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    st["asm_cache"] = (sig, obj)
    st["asm_why"] = why
    return obj


class ChainAdapter(FenceAdapter):
    """Chain Generator: ONE optional input, the Source cell (the assembly the chain touches), and ONE output, the input and the locked links as one assembly that another assembly takes in its Parts
    cell and Visualize takes in its Model cell.  It works as the Fencing Generator does (the same wire, the same Refresh); the window is chain_tab.py."""
    core = "chain_core"
    noun = "chain"


class StudySource:
    """What a Sheets block may import: ONLY the Parametric Studies wired into its Study Results cell (a study is never imported from anywhere else in a block).  Each is a copy
    of the study as its block keeps it, in the workspace of the Sheets block (the study window may be open on its own folder, which is never touched)."""

    def __init__(self, tab, node):
        self.tab, self.node = tab, node
        self.cache = {}

    def reset(self):
        """The next copies are taken from the studies as their blocks keep them now (what was done in a study window is read back first)."""
        self.cache = {}
        self.tab.sync_editors()

    def blocks(self):
        prj = self.tab.project
        out = []
        for k in prj.incoming_all(self.node.id, "studies"):
            n = prj.nodes.get(k.a)
            if n is not None and n.kind == "study" and n not in out:
                out.append(n)
        return out

    def folder_of(self, study):
        return os.path.join(nodes.workspace_of(self.tab, self.node), "studies", f"{nodes.safe_stem(study.title)}-{study.id}.study")

    def take(self, study):
        """The study as its block keeps it, written into its folder.  -> the folder, or None when the block has nothing saved of it yet."""
        f = self.folder_of(study)
        shutil.rmtree(f, ignore_errors=True)
        files = study.data.get("files")
        if not files:
            return None
        wp.unpack_folder(files, f)
        return f

    def projects(self):
        """[(name, folder)] of the wired studies that have something saved: a fresh copy each time."""
        self.reset()
        out = []
        for st in self.blocks():
            f = self.take(st)
            if f:
                self.cache[st.id] = f
                out.append((st.title, f))
        return out

    def path_of(self, nid):
        """The folder of the wired study `nid` in this session, or None when that study is not wired into the block (any more)."""
        st = next((b for b in self.blocks() if b.id == nid), None)
        if st is None:
            return None
        if nid not in self.cache:
            f = self.take(st)
            if f is None:
                return None
            self.cache[nid] = f
        return self.cache[nid]

    def node_of(self, project):
        """The id of the study block a folder is the copy of, or None."""
        return next((b.id for b in self.blocks() if os.path.normpath(self.folder_of(b)) == os.path.normpath(str(project))), None)

    def name_of(self, project, sub, default):
        nid = self.node_of(project)
        st = self.tab.project.nodes.get(nid) if nid else None
        base = os.path.basename(str(project).rstrip("/\\"))
        return default.replace(base, st.title, 1) if st is not None and base and default.startswith(base) else default

    def nothing_to_import(self):
        bl = self.blocks()
        if not bl:
            return "No Parametric Study is wired into this block. In the Workbench, wire the Results cell of a study into the Study Results cell of this Sheets block."
        return "The wired study has nothing saved yet: open it (double-click its Results cell) and run it, or use Update Project; then import."


class SheetsAdapter(FileToolAdapter):
    """Sheets: the Study Results cell takes the studies wired into it; in the Sheets window only these can be imported, and Refresh of the cell reads the imported tables again."""

    def open_cell(self, tab, node, key):
        w = super().open_cell(tab, node, key)
        if w is not None and hasattr(w, "attach_study_source"):
            w.attach_study_source(StudySource(tab, node))
        if w is not None and hasattr(w, "attach_part_source"):                     # Data > Part table: the Part blocks this sheet is wired into
            import wb_partsheet
            w.attach_part_source(wb_partsheet.PartSource(tab, node))
        if w is not None and hasattr(w, "attach_master_source"):                   # Data > Master: Analyze network, Add name
            import wb_master
            w.attach_master_source(wb_master.MasterSource(tab, node))
        return w

    def refresh(self, tab, node, key):
        if key != "studies":
            return None
        w = tab.editor_of(node.id)
        if w is not None and hasattr(w, "study_refresh_all"):
            if getattr(w, "study_source", None) is None:
                w.attach_study_source(StudySource(tab, node))
            done, notes = w.study_refresh_all()
        else:
            done, notes = self.refresh_file(tab, node, StudySource(tab, node))
        if notes:
            tab.note(f"{node.label} {node.title}: " + " ".join(notes))
        return None

    def refresh_file(self, tab, node, src):
        """The imported tables of a document that is not open are read again from the wired studies, and the document is saved back into the block."""
        if not node.data.get(self.slot):
            return 0, []
        try:
            import sh_book
            import sh_study
        except ImportError:
            return 0, ["The Sheets add-on is not available here: the imported tables were not read again."]
        f = os.path.join(nodes.workspace_of(tab, node), "refresh" + self.ext)
        self.write(node, f)
        try:
            wb = sh_book.Workbook.load(f)
            done, notes = sh_study.refresh_all(wb, lambda ln: src.path_of(ln["wb"]), lambda ln: bool(ln.get("wb")))
            if done:
                wb.save(f)
                node.data[self.slot] = self.pack(f)
                tab.project.touch(node.id, self.first_cell)
        finally:
            self.remove(f)
        return done, notes


class DrawingAdapter(FileToolAdapter):
    """Drawing: the Parts and Assemblies wired into the Models cell are the models of the drawing (a copy of each is kept in it); the Drawing window of the block does not add models
    by itself, and Refresh of the cell takes what changed in the wired blocks (the views are drawn again, in the open window and in a drawing that is closed)."""

    def model_items(self, tab, node):
        """[{"src": block id, "name", "kind", "data"}] of the wired Part and Assembly blocks that have content (the open editors are read back first)."""
        tab.sync_editors()
        prj = tab.project
        out = []
        for k in prj.incoming_all(node.id, "models"):
            n = prj.nodes.get(k.a)
            if n is None or (n.kind != "part" and not nodes.is_assembly(n.kind)) or any(it["src"] == n.id for it in out):
                continue
            data = n.data.get("doc" if n.kind == "part" else "asm")
            if data is not None:
                out.append({"src": n.id, "name": n.title, "kind": "part" if n.kind == "part" else "assembly", "data": data})
        return out

    def open_cell(self, tab, node, key):
        w = super().open_cell(tab, node, key)
        if w is not None and hasattr(w, "sync_models"):
            w.models_from_wires = True
            out = w.sync_models(self.model_items(tab, node))
            note = self.say_of(out)
            if note:
                tab.note(f"{node.label} {node.title}: {note}")
            w.model_panel.refresh()
        return w

    @staticmethod
    def say_of(out):
        bits = [f"{k} {', '.join(out[k])}" for k in ("added", "refreshed", "removed") if out.get(k)]
        bits += [f"{n}: {why}" for n, why in out.get("failed", [])]
        if out.get("lost"):
            bits.append(f"{out['lost']} dimension{'s' if out['lost'] != 1 else ''} / mark{'s' if out['lost'] != 1 else ''} lost their geometry (open the drawing: they are red in its Outline)")
        return "; ".join(bits)

    def refresh(self, tab, node, key):
        if key != "models":
            return None
        items = self.model_items(tab, node)
        w = tab.editor_of(node.id)
        if w is not None and hasattr(w, "sync_models"):
            out = w.sync_models(items)
        else:
            out = self.refresh_file(tab, node, items)
        if out.get("lost"):
            tab.note(f"{node.label} {node.title}: {self.say_of({'lost': out['lost']})}")
        if out["failed"]:
            return "; ".join(f"{n}: {why}" for n, why in out["failed"])
        return None

    def refresh_file(self, tab, node, items):
        """The models of a drawing that is not open are brought up to date and the drawing is saved back into the block."""
        none = {"added": [], "refreshed": [], "removed": [], "failed": [], "lost": 0}
        if not node.data.get(self.slot):
            return none                                          # never opened: the models are taken when it is
        import dr_model
        f = os.path.join(nodes.workspace_of(tab, node), "refresh" + self.ext)
        self.write(node, f)
        try:
            with open(f, encoding="utf-8") as fh:
                d = dr_model.Drawing.from_json(fh.read())
            out = d.sync_models(items)
            if out["added"] or out["refreshed"] or out["removed"]:
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(d.to_json())
                node.data[self.slot] = self.pack(f)
                tab.project.touch(node.id, self.first_cell)
        finally:
            self.remove(f)
        return out


class Assembly2DAdapter(FileToolAdapter):
    """2D Assembly: wired like the Assembly block.  Its Parts cell takes the Parts, Assemblies and Trusses wired into it and only OFFERS them: Insert Component in its window lists them first and
    inserts each LINKED (the model in the 2D assembly follows its block: it is drawn again on Rebuild / Refresh, and "Rebuild?" is asked when the tab is opened while one is stale); other parts of
    the project, and "Browse for a file...", are inserted as plain copies.  What the block gives (its Assembly cell, node.data["asm"]) is a real 3D assembly made from the layout (every body a
    component, put where the 2D assembly puts it), so a Drawing, an analysis, a Slicer or another assembly takes it like the output of an Assembly block.  node.data["file"] is the .op2da."""
    first_cell = "geometry"

    def available(self, tab):
        try:
            import addons
            kinds = addons.tab_kinds()
            ok = self.tab_kind in kinds and "drawing" in kinds
        except Exception:                                        # noqa: BLE001
            ok = False
        return (True, "") if ok else (False, "This block needs the add-ons '2D Assembly' and 'Drawings' (the Drawings add-on makes its lines), which are not installed or are switched off (Add-ons).")

    # ---- the content: the .op2da, and the 3D assembly it stands for
    @staticmethod
    def text_of(blob):
        return wp.unpack_bytes(blob).decode("utf-8")

    def layout_of(self, node):
        """The 2D assembly (a2d_model.Assembly2D) in the block's file, or None."""
        if not node.data.get(self.slot):
            return None
        import a2d_model
        return a2d_model.Assembly2D.from_json(self.text_of(node.data[self.slot]))

    def take_assembly(self, tab, node, a):
        """The block's output is the 3D assembly of the layout `a`; the cell is ready when there is a body."""
        try:
            node.data["asm"] = a.to_assembly()
        except Exception as ex:                                  # noqa: BLE001
            tab.say(f"'{node.title}': the 3D assembly could not be made from the layout: {ex}")
            tab.project.set_ready(node.id, self.first_cell, False)
            return False
        tab.project.set_ready(node.id, self.first_cell, bool(a.bodies))
        return True

    def created(self, tab, node):
        """A new block starts with an empty assembly to give; one made with a file (an import) has it made from the file."""
        if node.data.get(self.slot):
            try:
                self.take_assembly(tab, node, self.layout_of(node))
            except Exception as ex:                              # noqa: BLE001
                tab.say(f"'{node.title}' could not be read: {ex}")
            return
        if node.data.get("asm") is None:
            import asm_model as am
            node.data["asm"] = json.loads(am.Assembly().to_json())

    # ---- the window
    def open_cell(self, tab, node, key):
        w = super().open_cell(tab, node, key)
        if w is not None and hasattr(w, "link_rebuild"):
            w.link_hook = wb_parts.LinkHook(tab, node)           # the parts wired into the Parts cell: what linked models follow
            w.insert_hook = lambda win, t=tab, n=node: wb_parts.choose_and_insert(t, n, win)
            w.link_rebuild(ask=True)                             # a wired part changed since the layout was last here: "Rebuild?"
            w.after_change()
        return w

    def sync(self, tab, node):
        st = tab.node_state.get(node.id)
        out = None
        if st and "base" in st:
            w = tab.editor_of(node.id)
            f = st.get("file")
            if w is not None:
                try:
                    if w.is_dirty():
                        w.save()
                except Exception as ex:                          # noqa: BLE001
                    tab.say(f"'{node.title}' could not be saved into the project: {ex}")
            if f and self.exists(f):
                d = self.fingerprint(f)
                if d != st["base"]:
                    st["base"] = d
                    node.data[self.slot] = self.pack(f)
                    try:
                        self.take_assembly(tab, node, self.layout_of(node))
                    except Exception as ex:                      # noqa: BLE001
                        tab.say(f"'{node.title}' could not be read back: {ex}")
                    out = [self.first_cell]
        self.relink(tab, node)                                   # models that were just inserted linked have taken what is wired: nothing waits
        return out

    def stale_now(self, tab, node):
        """The models of the layout that follow a block whose part is not what the copy is."""
        w = tab.editor_of(node.id)
        a = w.a if w is not None and hasattr(w, "a") else self.layout_of(node)
        if a is None:
            return []
        return a.link_state(wb_parts.link_sources_of(tab, node))[0]

    def relink(self, tab, node):
        """A wire was made or removed (or anything else was edited in the schematic): a Parts cell that says refresh with nothing waiting is brought up to date (wiring a part in only OFFERS it)."""
        prj = tab.project
        if prj.status(node.id, "parts") != wp.REFRESH:
            return
        try:
            if not self.stale_now(tab, node):
                prj.mark_refreshed(node.id, "parts")
        except Exception:                                        # noqa: BLE001
            pass

    def refresh(self, tab, node, key):
        """The Parts cell: the linked models take the new version of their parts (Refresh Project, or the cell's own refresh).  An open window renews them (one undo step); a closed layout in its data."""
        if key != "parts":
            return None
        w = tab.editor_of(node.id)
        if w is not None and hasattr(w, "link_rebuild"):
            w.link_rebuild(ask=False)
            return None
        tab.sync_editors(skip={node.id})
        if not node.data.get(self.slot):
            return None                                          # never opened: there is nothing linked yet
        a = self.layout_of(node)
        out = a.pull_links(wb_parts.link_sources_of(tab, node))
        if out["refreshed"]:
            f = os.path.join(nodes.workspace_of(tab, node), "refresh" + self.ext)
            try:
                with open(f, "w", encoding="utf-8") as fh:
                    fh.write(a.to_json())
                node.data[self.slot] = self.pack(f)
            finally:
                self.remove(f)
            st = tab.node_state.get(node.id)
            if st and "base" in st and st.get("file"):           # it was opened once: the file it was read at is what the data is now (else the next reading takes the old file)
                self.write(node, st["file"])
                st["base"] = self.fingerprint(st["file"])
            self.take_assembly(tab, node, a)
            tab.project.touch(node.id, self.first_cell)
        if out["lost"]:
            tab.note(f"{node.label} {node.title}: {out['lost']} relation{'s' if out['lost'] != 1 else ''} lost their lines (open it: they are red in its Outline)")
        if out["failed"]:
            return "; ".join(f"{n}: {why}" for n, why in out["failed"])
        return None

    def export(self, tab, node, folder):
        """The layout as an .op2da of its own: the links point into THIS project, so a file written out has none."""
        tab.sync_editors()
        a = self.layout_of(node)
        if a is None:
            raise ValueError(f"'{node.title}' has nothing in it yet: open it and make something first.")
        for m in a.models:
            m["src"] = None
        p = wb_parts.unique_path(folder, nodes.safe_stem(node.title), self.ext)
        os.makedirs(folder, exist_ok=True)
        wb_parts.write_text(p, a.to_json())
        return p


class PdfEditorAdapter(FileToolAdapter):
    """PDF Editor (no wires): the document is a folder.  The tab opens on every PDF and page project in it; a PDF or project opened from anywhere else is copied into it (see
    PdfEditorTab.attach_block_folder), a new page project is made in it.  What changes (a saved highlight, a new file) is fingerprinted by names, sizes and times, so a big PDF is
    not read each time."""

    def __init__(self):
        super().__init__("pdf", "pdfeditor", "", "PDF editor", True)

    def fingerprint(self, path):
        return fingerprint(path)

    def make_editor(self, h, node, f):
        self.remove(f)
        if node.data.get(self.slot):
            self.write(node, f)
        os.makedirs(f, exist_ok=True)
        w = h.new_addon_tab(self.tab_kind, None)
        if w is not None and hasattr(w, "attach_block_folder"):
            w.attach_block_folder(f)
        return w


class VisualizeAdapter(FileToolAdapter):
    """Visualize: the Part or Assembly wired into the Model cell is the model (the block keeps its own copy of it in its project, a .gpv folder: visualize.json, source/ and output/).  Opening
    the block the first time takes the copy from the wire (a block with no wire says so); after that the project is the block's own.  A change in the wired block is NOT taken by itself (the
    cameras, looks and floor of the project depend on the model and would start again): opening says so, and Refresh of the Model cell takes it (an open tab changes in place and is saved; a
    closed project takes it when it is opened next).  The pictures and videos in output/ are never packed into the project file (a video is far too big): they stay in the working folder of
    the project (kept when the tab is closed and opened again, copied out by Export, gone when the Workbench is closed unless Render > Folder points somewhere else)."""
    first_cell = "document"

    def __init__(self):
        super().__init__("visualize", "visualize", ".gpv", "Renderer", True)
        self._wired = None                                       # the wired model while a tab is being made (make_editor has no tab to ask)
        self._why = ""                                           # why the tab could not be made

    # ---- the wired model
    @staticmethod
    def hash_of(data):
        return hashlib.sha1(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()

    @staticmethod
    def chain_wired(tab, node):
        """The Chain Generator block wired into the Model cell, or None."""
        k = tab.project.incoming(node.id, "model")
        n = tab.project.nodes.get(k.a) if k is not None else None
        return n if n is not None and n.kind == "chain" else None

    def empty_why(self, tab, node):
        """Why the Model cell has nothing to show."""
        n = self.chain_wired(tab, node)
        if n is not None:
            return f"the Chain Generator '{n.title}' wired into the Model cell is not locked yet: open it, solve the chain and lock it"
        return "there is no part or assembly with something in it wired into the Model cell"

    def model_item(self, tab, node):
        """{"src": block id, "name", "kind": "part" | "assembly", "data", "hash"} of the Part, Assembly or locked Chain Generator wired into the Model cell that has something in it (the open
        editors are read back first), else None."""
        tab.sync_editors()
        k = tab.project.incoming(node.id, "model")
        n = tab.project.nodes.get(k.a) if k is not None else None
        if n is None or (n.kind not in ("part", "chain") and not nodes.is_assembly(n.kind)):
            return None
        data = chain_assembly(tab, n) if n.kind == "chain" else n.data.get("doc" if n.kind == "part" else "asm")      # a chain gives its input and its locked links as one assembly
        if not data:
            return None
        return {"src": n.id, "name": n.title, "kind": "part" if n.kind == "part" else "assembly", "data": data, "hash": self.hash_of(data)}

    @staticmethod
    def record(item, pending=False):
        out = {"src": item["src"], "name": item["name"], "kind": item["kind"], "hash": item["hash"]}
        if pending:
            out["pending"] = True
        return out

    # ---- the project folder without the renders
    @staticmethod
    def renders(rel):
        return rel == "output" or rel.startswith("output/")

    def pack(self, f):
        return wp.pack_folder(f, skip=self.renders)

    def fingerprint(self, path):
        h = hashlib.sha1()
        for root, dirs, files in os.walk(path):
            dirs.sort()
            for fn in sorted(files):
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, path).replace(os.sep, "/")
                if self.renders(rel):
                    continue
                h.update(rel.encode("utf-8") + b"\0")
                with open(full, "rb") as fh:
                    h.update(fh.read())
                h.update(b"\1")
        return h.hexdigest()

    # ---- opening
    def open_cell(self, tab, node, key):
        had_tab = tab.editor_of(node.id) is not None
        item = self.model_item(tab, node)
        if not had_tab and not node.data.get(self.slot) and item is None:
            tab.say(f"'{node.title}' shows a part or an assembly: " + (self.empty_why(tab, node) if self.chain_wired(tab, node) else "wire one that has something in it into its Model cell first."))
            return None
        old, f = self.state(tab, node).get("file"), self.file_of(tab, node)
        if not had_tab and old and old != f and os.path.isdir(os.path.join(old, "output")):      # the block was renamed: its pictures follow the name
            try:
                os.makedirs(f, exist_ok=True)
                os.replace(os.path.join(old, "output"), os.path.join(f, "output"))
            except OSError:
                pass
        self._wired, self._why = item, ""
        try:
            w = super().open_cell(tab, node, key)
        finally:
            self._wired = None
        if w is None:
            if self._why:
                tab.say(self._why)
            return None
        if hasattr(w, "attach_workbench"):
            w.attach_workbench(VisualizeHook(tab, node, self))
        if not had_tab:
            m = node.data.get("model") or {}
            if item is not None and m.get("pending") and m.get("hash") != item["hash"] and hasattr(w, "replace_block_model"):
                self.take(tab, node, w, item)                    # a Refresh was asked for while the project was closed
            elif item is not None and m.get("hash") not in (None, item["hash"]):
                tab.note(f"{node.label} {node.title}: the {item['kind']} wired into it ({item['name']}) changed since this project took its model. Refresh its Model cell to take the new one "
                         "(the cameras, looks and floor start again).")
            if not node.data.get(self.slot):
                self.state(tab, node)["base"] = ""               # the project was just made from the wire: the next read-back packs it into the block
                tab.sync_editors()
        return w

    def make_editor(self, h, node, f):
        item = self._wired
        keep = self.keep_renders(f)
        self.remove(f)
        if node.data.get(self.slot):
            self.write(node, f)
            self.restore_renders(keep, f)
            w = h.new_addon_tab(self.tab_kind, f)
            if w is not None and hasattr(w, "set_block"):
                w.set_block()
            return w
        if item is None:
            return None
        w = h.new_addon_tab(self.tab_kind, None)
        if w is None:
            return None
        try:
            w.start_block_project(f, json.dumps(item["data"]), item["kind"], item["name"])
        except Exception as ex:                                  # noqa: BLE001
            self._why = f"'{node.title}' could not show {item['name']}: {ex}"
            try:
                i = h.tabs.indexOf(w)
                if i >= 0:
                    w.dirty = False
                    h.close_tab(i)
            except Exception:                                    # noqa: BLE001
                pass
            return None
        self.restore_renders(keep, f)
        node.data["model"] = self.record(item)
        return w

    @staticmethod
    def keep_renders(f):
        """The renders in the working folder of the project are put aside while the folder is written again (the tab was closed and is opened again), and put back after."""
        src = os.path.join(f, "output")
        if not os.path.isdir(src):
            return None
        side = f + ".renders"
        shutil.rmtree(side, ignore_errors=True)
        try:
            os.replace(src, side)
        except OSError:
            return None
        return side

    @staticmethod
    def restore_renders(side, f):
        if side and os.path.isdir(side):
            try:
                os.makedirs(f, exist_ok=True)
                dst = os.path.join(f, "output")
                shutil.rmtree(dst, ignore_errors=True)
                os.replace(side, dst)
            except OSError:
                pass

    # ---- the Model cell
    def take(self, tab, node, w, item):
        """The open tab takes the wired model in place (one save follows).  -> True when it was taken."""
        if not w.replace_block_model(json.dumps(item["data"]), item["kind"], item["name"]):
            return False
        node.data["model"] = self.record(item)
        tab.note(f"{node.label} {node.title}: took the new {item['kind']} {item['name']} (the cameras, looks and floor start again).")
        return True

    def refresh(self, tab, node, key):
        if key != "model":
            return None
        item = self.model_item(tab, node)
        if item is None:
            return self.empty_why(tab, node)
        w = tab.editor_of(node.id)
        if w is not None and hasattr(w, "replace_block_model"):
            if (node.data.get("model") or {}).get("hash") == item["hash"]:
                return None                                      # nothing changed
            return None if self.take(tab, node, w, item) else f"{item['name']} could not be shown in the Visualize tab (it says why)"
        if not node.data.get(self.slot):
            return None                                          # never opened: the model is taken when it is
        m = node.data.setdefault("model", {})
        if m.get("hash") != item["hash"]:
            m["pending"] = True                                  # taken when the project is opened next
            tab.project.touch(node.id, self.first_cell)
        return None

    def export(self, tab, node, folder):
        tab.sync_editors()
        if not node.data.get(self.slot):
            raise ValueError(f"'{node.title}' has nothing in it yet: wire a part or an assembly into its Model cell and open it.")
        p = wb_parts.unique_path(folder, nodes.safe_stem(node.title), self.ext)
        os.makedirs(folder, exist_ok=True)
        live = self.state(tab, node).get("file")
        if live and os.path.isdir(live):                         # what is in the working folder, pictures and videos too
            shutil.copytree(live, p)
        else:
            self.write(node, p)
        return p


class VisualizeHook:
    """What the Visualize window of a block asks the Workbench: the part / assembly wired into the Model cell, whether the project already has it, and taking it in place."""

    def __init__(self, tab, node, adapter):
        self.tab, self.node, self.adapter = tab, node, adapter

    def model(self):
        return self.adapter.model_item(self.tab, self.node)

    def same(self, item):
        return (self.node.data.get("model") or {}).get("hash") == item["hash"]

    def take(self, item):
        w = self.tab.editor_of(self.node.id)
        if w is None or not hasattr(w, "replace_block_model"):
            return False
        ok = self.adapter.take(self.tab, self.node, w, item)
        if ok:
            self.tab.project.mark_refreshed(self.node.id, "model")       # the Model cell has the wired model now (the tab is read back into the block by the next save)
            self.tab.scene.refresh()
        return ok


class AnnotatorAdapter(nodes.Adapter):
    """Annotator (no wires): the block keeps a LINK to the annotator project folder (a folder with its dataset inside; node.data["link"] = {"abs", "rel"}), never a copy: a dataset
    is photos and video frames, far too big for a project file.  A new block opens the annotator on a new project in a temporary folder, as the annotator does on its own; the
    first time the project is saved to its own folder (the annotator asks where) the block takes that folder.  The block follows the window: Save As, or a Dataset location chosen in
    the window, moves the link.  A change in the dataset (its manifest) is a change of the cell.  dataset_folder() is where a later Trainer block will get the dataset."""
    kind = "annotator"
    first_cell = "document"
    tab_kind = "annotator"
    addon = "General Classification Annotator"

    def available(self, tab):
        try:
            import addons
            ok = self.tab_kind in addons.tab_kinds()
        except Exception:                                        # noqa: BLE001
            ok = False
        if not ok:
            return False, f"This tool needs the add-on '{self.addon}', which is not installed or is switched off (Add-ons)."
        try:
            import annotator_tab
            need = annotator_tab.missing(required_only=True)
        except Exception:                                        # noqa: BLE001
            need = []
        if need:
            return False, "The annotator needs these packages first: " + ", ".join(p for _i, p, _w, _r in need) + " (pip install them, then open the block again)."
        return True, ""

    @staticmethod
    def is_project(folder):
        return bool(folder) and os.path.isfile(os.path.join(folder, "manifest.json"))

    def dataset_folder(self, tab, node):
        """The project folder the block links to, as it is now; None when the block has none yet or the folder is not where it was."""
        link = node.data.get("link")
        folder = wp.resolve_link(link, tab.path) if isinstance(link, dict) else None
        return folder if self.is_project(folder) else None

    @staticmethod
    def mark(folder):
        """What shows that the dataset changed: the folder and its manifest (rewritten by every import, box and class)."""
        try:
            st = os.stat(os.path.join(folder, "manifest.json"))
        except OSError:
            return ""
        return f"{os.path.normcase(os.path.abspath(folder))}|{st.st_size}|{st.st_mtime_ns}"

    @staticmethod
    def dmark(folder):
        """What shows that a distance was picked or changed: the number, sizes and newest time of the distance files (a pick rewrites its file, never the manifest)."""
        n = size = newest = 0
        try:
            with os.scandir(os.path.join(folder, "distances")) as it:
                for e in it:
                    if e.name.endswith(".json"):
                        st = e.stat()
                        n, size, newest = n + 1, size + st.st_size, max(newest, st.st_mtime_ns)
        except OSError:
            return ""
        return f"{n}|{size}|{newest}"

    @staticmethod
    def counts(folder):
        """{"images": annotated pictures that a Trainer can use, "boxes": their boxes, "distances": boxes with a LiDAR distance} read from the folder as it is (no annotator
        window is needed; nothing is written)."""
        import json
        out = {"images": 0, "boxes": 0, "distances": 0}
        try:
            with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as f:
                imgs = (json.load(f) or {}).get("images", {})
        except (OSError, ValueError):
            return out
        for img_id, info in imgs.items():
            if not isinstance(info, dict) or not info.get("annotated") or info.get("ai_pending"):
                continue
            out["images"] += 1
            try:
                with open(os.path.join(folder, "labels", "annotated", f"{img_id}.txt"), encoding="utf-8") as f:
                    out["boxes"] += sum(1 for ln in f if ln.strip())
            except OSError:
                pass
            try:
                with open(os.path.join(folder, "distances", f"{img_id}.json"), encoding="utf-8") as f:
                    out["distances"] += sum(1 for pk in (json.load(f) or {}).get("boxes", []) if isinstance(pk, dict) and pk.get("distance_m") is not None)
            except (OSError, ValueError, AttributeError):
                pass
        return out

    def look(self, tab, node, folder):
        """Reads the cells Dataset and Distances from the folder: ready when it has annotated pictures / boxes with a distance.  -> the keys of the cells whose content changed since the
        last look (the first look of a block only sets what there is: nothing changed yet)."""
        st = tab.node_state.setdefault(node.id, {})
        m, dm = self.mark(folder), self.dmark(folder)
        first = "seen_mark" not in st
        keys = []
        if m != st.get("seen_mark") or dm != st.get("seen_dmark") or "counts" not in st:
            st["counts"] = self.counts(folder)
        c = st["counts"]
        prj = tab.project
        prj.set_ready(node.id, self.first_cell, True)
        prj.set_ready(node.id, "dataset", c["images"] > 0)
        prj.set_ready(node.id, "distances", c["distances"] > 0)
        if not first:
            if m != st["seen_mark"]:
                keys += [self.first_cell, "dataset", "distances"]
            elif dm != st["seen_dmark"]:
                keys += ["distances"]
        st["seen_mark"], st["seen_dmark"] = m, dm
        return keys

    def locate(self, tab, node):
        """The folder of a block whose project is not where it was: the person is asked where it is now.  -> the folder or None."""
        link = node.data.get("link") or {}
        from PyQt6.QtWidgets import QFileDialog
        start = os.path.dirname(link.get("abs", "")) if link.get("abs") else ""
        p = QFileDialog.getExistingDirectory(tab, f"The annotator project of '{node.title}' is not at {link.get('abs', 'its place')} any more: choose its folder", start)
        if not p:
            tab.say(f"'{node.title}': its annotator project folder was not found, so it was not opened.")
            return None
        if not self.is_project(p):
            tab.say(f"'{os.path.basename(p)}' is not an annotator project (it has no manifest.json), so '{node.title}' was not opened.")
            return None
        node.data["link"] = wp.rel_link(p, tab.path)
        tab.project.touch(node.id, self.first_cell)
        return p

    def open_cell(self, tab, node, key):
        w = tab.editor_of(node.id)
        h = tab.host
        if w is not None:
            if h is not None and hasattr(h, "tabs"):
                h.tabs.setCurrentWidget(w)
            return w
        if h is None or not hasattr(h, "new_addon_tab"):
            tab.say(f"'{node.title}' opens in the program window; there is none here.")
            return None
        tab.sync_editors()
        folder = None
        if node.data.get("link"):
            folder = self.dataset_folder(tab, node) or self.locate(tab, node)
            if folder is None:
                return None
        w = h.new_addon_tab(self.tab_kind, folder)               # no folder: a new project in a temporary one
        if w is None:
            return None
        tab.adopt_editor(node, w)
        tab.node_state.setdefault(node.id, {})["base"] = self.mark(folder) if folder else ""
        if folder:
            self.look(tab, node, folder)
        tab.say(f"{node.label} {node.title}: work in its tab. " + ("The project folder is kept as a link, never copied." if folder else
                "Save the project into a folder of its own (File > Save) and the block keeps that folder."))
        return w

    def sync(self, tab, node):
        w = tab.editor_of(node.id)
        folder = getattr(w, "path", None) if w is not None else None
        if not self.is_project(folder):
            folder = self.dataset_folder(tab, node)               # (no window, or a project that is still in its temporary folder: the folder the block links to)
            if folder is None:
                return None
        st = tab.node_state.setdefault(node.id, {})
        keys = []
        m = self.mark(folder)
        if "base" in st and m != st["base"]:
            keys.append(self.first_cell)
            tab.project.set_ready(node.id, self.first_cell, True)
        st["base"] = m
        if w is not None and self.is_project(getattr(w, "path", None)):
            link = wp.rel_link(folder, tab.path)
            if node.data.get("link") != link:
                node.data["link"] = link
        for k in self.look(tab, node, folder):
            if k not in keys:
                keys.append(k)
        return keys or None

    def source_mark(self, tab, node):
        """What a Trainer took from this block: the dataset and its distances as they are now ("" when the block has no project folder yet)."""
        folder = self.dataset_folder(tab, node)
        return f"{self.mark(folder)}#{self.dmark(folder)}" if folder else ""

    def rebaseline(self, tab, node):
        """The program itself wrote into the project folder (reading a dataset out of it also rewrites its manifest): that is not a change for the cells."""
        folder = self.dataset_folder(tab, node)
        if folder:
            st = tab.node_state.setdefault(node.id, {})
            st["base"], st["seen_mark"], st["seen_dmark"] = self.mark(folder), self.mark(folder), self.dmark(folder)

    def closed(self, tab, node):
        w = tab.editor_of(node.id)
        h = tab.host
        if w is not None and h is not None and hasattr(h, "tabs"):
            i = h.tabs.indexOf(w)
            if i >= 0:
                h.close_tab(i)                                    # (the program asks about a project that was never saved, as it does on its own)
        tab.node_state.pop(node.id, None)

    def export(self, tab, node, folder):
        tab.sync_editors()
        src = self.dataset_folder(tab, node)
        if src is None:
            raise ValueError(f"'{node.title}' has no saved annotator project yet: open it and save the project into a folder (File > Save), then save the block on its own.")
        p = wb_parts.unique_path(folder, nodes.safe_stem(node.title), ".annotator")
        os.makedirs(folder, exist_ok=True)
        shutil.copytree(src, p)
        return p


for _k, _t, _e, _a, _f in TOOLS:
    nodes.register(SheetsAdapter(_k, _t, _e, _a, _f) if _k == "sheets" else DrawingAdapter(_k, _t, _e, _a, _f) if _k == "drawing" else TrussAdapter(_k, _t, _e, _a, _f) if _k == "truss" else FenceAdapter(_k, _t, _e, _a, _f) if _k == "fence"
                   else ChainAdapter(_k, _t, _e, _a, _f) if _k == "chain" else Assembly2DAdapter(_k, _t, _e, _a, _f) if _k == "assembly2d" else DocumentAdapter(_k, _t, _e, _a, _f) if _k == "document" else FileToolAdapter(_k, _t, _e, _a, _f))
nodes.register(PdfEditorAdapter())
nodes.register(VisualizeAdapter())
nodes.register(AnnotatorAdapter())
