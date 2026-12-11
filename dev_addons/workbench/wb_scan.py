"""wb_scan.py - the Scan map and Mesh blocks of the workbench: a raw recording of the Gimble rig becomes a point cloud, and the point cloud becomes a surface (a mesh whose volume can be
read).

    A Scan map  --Scan-->  B Mesh

Scan map  (the Scan map add-on, in its own tab)
    Recording  data   a LINK to the recording folder (a raw recording is hundreds of MB: never copied into the project).  Ready while the folder is where the link says.
    Scan       data   the point cloud and the path of the rig that the map built in the window gave: written as scan.ply and scan_path.csv in a folder BESIDE the project file
                      ("<project> scans/<block>"), or in the program's data folder when the project has no file yet.  Only links and a few numbers are kept in the project file.
                      Gives the cloud to a Mesh block (kind "pointcloud").  A new map in the window replaces the files and makes the Mesh blocks after it say "refresh".

Mesh  (the Mesh viewer add-on, in its own tab)
    Scan       import (optional)  the Scan of the Scan map wired into it; Refresh takes its link.  The block works without a wire too: Open scan... in the window reads any cloud.
    Mesh       data   the mesh that is on the screen of the window (Build surface, a file opened, a repair): written as mesh.stl (mm) in "<project> meshes/<block>" beside the project
                      file, with the number of triangles, whether it is one closed shell and, when it is, the volume.  The test shapes that the window loads on its own are not the block's mesh.

Both blocks read their window back whenever the Workbench tab is shown again (the way every block does); nothing is computed by Update Project (a map takes minutes: the person presses Build map).

What the project file keeps of a block (node.data):  Scan map: recording {"abs","rel"}, scan {"cloud": link, "path": link, "points", "text"};  Mesh: scan_src {"cloud": link, "path": link}, mesh {"file": link,
"triangles", "closed", "volume_mm3", "text"}.  A link looks for the file beside the project file first, then at the full path: a folder that was moved together with the project still works.
"""
import json
import os

import wb_nodes as nodes
import wb_project as wp


def addon_ok(kind, name):
    """(True, "") when the add-on that gives the tab `kind` is installed and switched on, else (False, why not)."""
    try:
        import addons
        ok = kind in addons.tab_kinds()
    except Exception:                                            # noqa: BLE001
        ok = False
    if not ok:
        return False, f"This block needs the add-on '{name}', which is not installed or is switched off (Add-ons)."
    return True, ""


def out_folder(tab, node, suffix):
    """The folder where a block writes its big files: the one it already has, else '<project> <suffix>/<title>' beside the project file (a block of the same title that already owns that folder
    makes this one take '<title> <id>'), else a folder of the program's data when the project has no file yet.  Made when asked for."""
    key, link = ("scan", "cloud") if suffix == "scans" else ("mesh", "file")
    have = link_path(tab, node.data.get(key), link)
    if have:
        return os.path.dirname(have)
    title = nodes.safe_stem(node.title) or node.id
    if tab.path:
        stem = os.path.splitext(os.path.basename(tab.path))[0]
        base = os.path.join(os.path.dirname(os.path.abspath(tab.path)), f"{stem} {suffix}")
    else:
        import paths
        base = os.path.join(paths.user_dir(), "Workbench", suffix)
    d = os.path.join(base, title)
    owner = os.path.join(d, "block.json")
    try:
        with open(owner, encoding="utf-8") as f:
            other = (json.load(f) or {}).get("node")
    except (OSError, ValueError):
        other = None
    if other and other != node.id:
        d = os.path.join(base, f"{title} {node.id}")
    os.makedirs(d, exist_ok=True)
    try:
        with open(os.path.join(d, "block.json"), "w", encoding="utf-8") as f:
            json.dump({"node": node.id, "title": node.title, "kind": node.kind}, f)
    except OSError:
        pass
    return d


def is_recording(folder):
    """True for a raw recording of the Gimble rig: a folder with meta.json and udp.bin in it."""
    return bool(folder) and os.path.isfile(os.path.join(folder, "meta.json")) and os.path.isfile(os.path.join(folder, "udp.bin"))


def link_path(tab, d, key):
    """The file that the link d[key] points to now, or None."""
    link = d.get(key) if isinstance(d, dict) else None
    return wp.resolve_link(link, tab.path) if isinstance(link, dict) else None


def bring_to_front(tab, w):
    h = tab.host
    if h is not None and hasattr(h, "tabs"):
        h.tabs.setCurrentWidget(w)


def close_editor(tab, node):
    w = tab.editor_of(node.id)
    h = tab.host
    if w is not None and getattr(w, "busy", False) and hasattr(w, "cancel_job"):
        try:                                                     # (the Mesh viewer has no guard of its own: a job that runs in its thread is stopped first)
            w.cancel_job()
            w.wait_idle(15.0)
        except Exception:                                        # noqa: BLE001
            pass
    if w is not None and h is not None and hasattr(h, "tabs"):
        i = h.tabs.indexOf(w)
        if i >= 0:
            h.close_tab(i)                                       # (the program asks about what was not saved, as it does on its own)
    tab.node_state.pop(node.id, None)


def block_state(tab, node):
    """What the block remembers while the project is open (not saved): the state of a block of an earlier project with the same id is not this block's."""
    st = tab.node_state.setdefault(node.id, {})
    if st.get("project") != id(tab.project):
        st.clear()
        st["project"] = id(tab.project)
    return st


# ---------------------------------------------------------------------------------------------------------------------------- Scan map
class ScanMapAdapter(nodes.Adapter):
    kind = "scan_map"
    first_cell = "recording"
    tab_kind = "slam"
    addon = "Scan map"

    def available(self, tab):
        return addon_ok(self.tab_kind, self.addon)

    # ------------------------------------------------------------------ what there is
    def recording_folder(self, tab, node):
        """The recording the block links to, as it is now; None when the block has none yet or the folder is not where it was."""
        folder = link_path(tab, node.data, "recording")
        return folder if is_recording(folder) else None

    def scan_files(self, tab, node):
        """(the cloud file, the path file) of the scan the block gave last; None for what is not there (any more)."""
        d = node.data.get("scan")
        return link_path(tab, d, "cloud"), link_path(tab, d, "path")

    # ------------------------------------------------------------------ what the cells say
    def look(self, tab, node):
        """Reads the window (when it is open) into the block, and the files into the cells.  -> the keys of the cells whose content changed."""
        st = block_state(tab, node)
        prj = tab.project
        keys = []
        w = tab.editor_of(node.id)
        if w is not None and hasattr(w, "built"):
            folder = getattr(w, "path", None)
            if is_recording(folder):
                cur = self.recording_folder(tab, node)
                if cur is None or os.path.normcase(os.path.abspath(cur)) != os.path.normcase(os.path.abspath(folder)):
                    node.data["recording"] = wp.rel_link(folder, tab.path)
                    keys.append("recording")
            res = w.result
            if w.built != st.get("built", 0):
                st["built"] = w.built
                if res is not None and len(res.points):
                    if self.write_scan(tab, node, w):
                        keys.append("scan")
        prj.set_ready(node.id, "recording", self.recording_folder(tab, node) is not None)
        cloud, _path = self.scan_files(tab, node)
        prj.set_ready(node.id, "scan", cloud is not None)
        return keys

    def write_scan(self, tab, node, w):
        """The map that was just built in the window goes to disk (next to the project file) and the block links to it.  -> True when it was written."""
        try:
            folder = out_folder(tab, node, "scans")
            cloud = w.save_cloud(os.path.join(folder, "scan.ply"))
            path = w.save_path(os.path.join(folder, "scan_path.csv"))
        except OSError as ex:
            tab.say(f"'{node.title}': the scan could not be written ({ex}).")
            return False
        if cloud is None:
            tab.say(f"'{node.title}': the scan could not be written.")
            return False
        res = w.result
        node.data["scan"] = {"cloud": wp.rel_link(cloud, tab.path), "path": wp.rel_link(path, tab.path) if path else None, "points": int(len(res.points)),
                             "text": res.summary()}
        try:
            with open(os.path.join(folder, "scan.json"), "w", encoding="utf-8") as f:
                json.dump({"recording": os.path.basename(str(getattr(w, "path", "") or "").rstrip("/\\")), "points": int(len(res.points)), "text": res.summary()}, f, indent=1)
        except OSError:
            pass
        tab.say(f"{node.label} {node.title}: {len(res.points):,} points and the path of the rig saved in {folder} (kept as a link: the project file does not hold them).")
        return True

    def created(self, tab, node):
        self.look(tab, node)

    def sync(self, tab, node):
        return self.look(tab, node) or None

    def relink(self, tab, node):
        self.look(tab, node)

    # ------------------------------------------------------------------ the window
    def open_cell(self, tab, node, key):
        w = tab.editor_of(node.id)
        h = tab.host
        if w is not None:
            bring_to_front(tab, w)
            return w
        if h is None or not hasattr(h, "new_addon_tab"):
            tab.say(f"'{node.title}' opens in the program window; there is none here.")
            return None
        tab.sync_editors()
        folder = self.recording_folder(tab, node)
        lost = bool(node.data.get("recording")) and folder is None
        w = h.new_addon_tab(self.tab_kind, folder)                  # no folder: the person chooses a recording in the window
        if w is None:
            return None
        tab.adopt_editor(node, w)
        block_state(tab, node)["built"] = getattr(w, "built", 0)
        self.look(tab, node)
        cloud, _p = self.scan_files(tab, node)
        tab.say(f"{node.label} {node.title}: work in its tab. " + ("The recording it linked to is not where it was: choose it again (Open recording...). " if lost else
                "Open a recording of the rig (Open recording...), then press Build map. " if folder is None else "Its recording is being read: press Build map. ")
                + ("The scan of the last map is kept." if cloud else "The scan is saved beside the project when a map is built."))
        return w

    def closed(self, tab, node):
        close_editor(tab, node)


# ---------------------------------------------------------------------------------------------------------------------------- Mesh
class MeshAdapter(nodes.Adapter):
    kind = "mesh"
    first_cell = "mesh"
    tab_kind = "mesh"
    addon = "Mesh viewer"

    def available(self, tab):
        return addon_ok(self.tab_kind, self.addon)

    # ------------------------------------------------------------------ what there is
    def source(self, tab, node):
        """The Scan map block wired into the Scan cell, or None."""
        ks = tab.project.incoming_all(node.id, "scan")
        return tab.project.nodes.get(ks[0].a) if ks else None

    def source_files(self, tab, node):
        """(the cloud file, the path file) of the scan the block took by its last Refresh; (None, None) when it has taken none or the files are not there."""
        d = node.data.get("scan_src")
        return link_path(tab, d, "cloud"), link_path(tab, d, "path")

    def mesh_file(self, tab, node):
        d = node.data.get("mesh")
        return link_path(tab, d, "file")

    # ------------------------------------------------------------------ what the cells say
    def look(self, tab, node):
        """Reads the window (when it is open): a new mesh on its screen is written beside the project file.  -> the keys of the cells whose content changed."""
        st = block_state(tab, node)
        prj = tab.project
        keys = []
        w = tab.editor_of(node.id)
        if w is not None and hasattr(w, "mesh_version") and w.mesh_version != st.get("version", 0) and not w.busy and w.mesh is not None:
            st["version"] = w.mesh_version
            if w.mesh_origin == "shape" or (w.mesh_origin == "file" and self.is_own_file(tab, node, w.mesh_source)):
                pass                                                  # (a test shape of the window, or the very file the block links to: not a change)
            elif self.write_mesh(tab, node, w):
                keys.append("mesh")
        prj.set_ready(node.id, "mesh", self.mesh_file(tab, node) is not None)
        return keys

    def is_own_file(self, tab, node, path):
        """True when `path` is the mesh file that the block links to."""
        own = self.mesh_file(tab, node)
        if not own or not path:
            return False
        try:
            return os.path.samefile(own, path)
        except OSError:
            return False

    def write_mesh(self, tab, node, w):
        """The mesh on the window's screen goes to mesh.stl beside the project file and the block links to it.  -> True when it was written."""
        m = w.mesh
        d = w.diagnosis or {}
        try:
            folder = out_folder(tab, node, "meshes")
            path = os.path.join(folder, "mesh.stl")
            m.save(path)
        except Exception as ex:                                       # noqa: BLE001 - a full disk, a folder that cannot be written
            tab.say(f"'{node.title}': the mesh could not be written ({ex}).")
            return False
        n = int(m.n_cells)
        closed = bool(d.get("closed"))
        vol = d.get("volume")
        bits = [f"{n:,} triangles", "one closed shell" if d.get("ok") else ("closed" if closed else "open")]
        if vol is not None:
            bits.append(f"volume {float(vol) / 1e9:.4g} m3")
        node.data["mesh"] = {"file": wp.rel_link(path, tab.path), "triangles": n, "closed": closed, "volume_mm3": None if vol is None else float(vol), "text": ", ".join(bits)}
        tab.say(f"{node.label} {node.title}: the mesh ({', '.join(bits)}) is saved as {path} (kept as a link: the project file does not hold it).")
        return True

    def created(self, tab, node):
        self.look(tab, node)

    def sync(self, tab, node):
        return self.look(tab, node) or None

    def relink(self, tab, node):
        self.look(tab, node)

    def refresh(self, tab, node, key):
        """The Scan cell takes the link to the scan of the wired Scan map.  -> None when done, else the text of what went wrong."""
        if key != "scan":
            return None
        src = self.source(tab, node)
        if src is None:
            node.data.pop("scan_src", None)
            return None
        tab.sync_editors()
        d = src.data.get("scan")
        if not isinstance(d, dict) or link_path(tab, d, "cloud") is None:
            return f"The Scan map '{src.title}' has no scan yet: open it, open a recording and press Build map."
        node.data["scan_src"] = {"cloud": d["cloud"], "path": d.get("path"), "points": d.get("points"), "text": d.get("text", "")}
        w = tab.editor_of(node.id)
        if w is not None and getattr(w, "scan", None) is not None:        # (the window shows a scan: Build surface would use the old one)
            w.open_scan(self.source_files(tab, node)[0])
        return None

    # ------------------------------------------------------------------ the window
    def what_to_open(self, tab, node):
        """What the window starts with: the saved mesh, else the scan of the wired Scan map (taken by Refresh, else as it is now), else nothing (the window shows its own test shape)."""
        m = self.mesh_file(tab, node)
        if m:
            return m, "mesh"
        cloud, _p = self.source_files(tab, node)
        if cloud:
            return cloud, "scan"
        src = self.source(tab, node)
        if src is not None:
            tab.sync_editors()
            cloud = ScanMapAdapter().scan_files(tab, src)[0]
            if cloud:
                return cloud, "scan"
        return None, ""

    def open_cell(self, tab, node, key):
        w = tab.editor_of(node.id)
        h = tab.host
        if w is not None:
            bring_to_front(tab, w)
            return w
        if h is None or not hasattr(h, "new_addon_tab"):
            tab.say(f"'{node.title}' opens in the program window; there is none here.")
            return None
        tab.sync_editors()
        path, what = self.what_to_open(tab, node)
        w = h.new_addon_tab(self.tab_kind, path)
        if w is None:
            return None
        tab.adopt_editor(node, w)
        block_state(tab, node)["version"] = getattr(w, "mesh_version", 0)
        tab.say(f"{node.label} {node.title}: work in its tab. " + ("Its mesh is being opened. " if what == "mesh" else
                "The scan is open: press Build surface (it needs the path of the rig, found next to the scan). " if what == "scan" else
                "It has no scan yet: wire a Scan map into it (then Refresh), or use Open scan... in the window. ")
                + "The mesh on the screen is saved beside the project file when it changes.")
        return w

    def closed(self, tab, node):
        close_editor(tab, node)


nodes.register(ScanMapAdapter())
nodes.register(MeshAdapter())
