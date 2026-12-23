"""wb_linked.py - parts and assemblies that FOLLOW a standalone file that another project publishes (LNK-1).

The original of a part or an assembly is the block in the project where it is made (the ORIGIN).  That project can SAVE IT AS A LINKED STANDALONE: a .gpd / .gpa file that the project
rewrites every time it is saved and the item changed, so the file is always the origin's last saved version.  Another project brings the file in (dropped on the workspace, or inserted
into an assembly) and the copy it makes FOLLOWS the file: it is read-only there, it renews itself when the file changes, and to edit it you open the origin project.

  ORIGIN project A          node.data["pub"] = {"file": link, "fp", "project"}     the block is published; `fp` is what the file held when it was last written
  standalone file           the ordinary .gpd / .gpa object plus one more field, MARK: {"version", "origin": {"project", "node", "title", "kind"}, "fp", "saved"}
  USING project B           node.data["src"] = {"file": link, "fp", "origin": {"project": link, "node", "title", "kind"}, "lost"?}    the block is a linked copy
                            an assembly's component can follow a file too: its entry in the assembly's "parts" has "file": link and "link": "file:<token>", so asm_links.py
                            (stale / pull / lost) and the Insert Component and Rebuild flow of the assembly window work on it as they do on a part wired in from the project

A "link" is {"abs": the full path, "rel": the path from the folder of a base file}: the base is the project file, or the standalone file an assembly came from, so a folder that was moved or
copied still finds its files.  The copy always stays INSIDE the project (or the assembly file): a project opens complete on its own, and a file that is not there any more only makes the link
"lost" (the copy stays).  Nothing here computes: a changed block only makes the cells downstream say refresh, as an edit in its own editor does.

  fingerprint(obj)  marker_of(obj)  without_marker(obj)        the object without MARK is what is compared
  find(link, *bases)  link_to(target, base)                      resolve / make a link
  publish(tab, node, path)  unpublish(node)  publish_all(tab)    the origin side (publish_all runs after every save of the project)
  import_linked(tab, path, obj, kind, x, y)                      a standalone dropped on the workspace becomes a linked copy block
  check(tab)  pull_node(tab, node)  break_link(tab, node)        the using side
  open_origin(tab, node)  open_origin_of_file(tab, path)         the edit path: the origin project opens at the block
  file_sources(parts, bases)  ensure_links(obj)  refresh_chain(asm_obj, bases)    an assembly that keeps parts' file paths (the chain: part file, assembly file, project)
  fix_paths(project, old_path, new_path)                         the links of a project that is saved somewhere else
"""
import copy
import hashlib
import json
import os
import tempfile
import time

import asm_links as al
import wb_project as wp

MARK = "opara_link"
VERSION = 1
KEYS = {"part": "doc", "assembly": "asm"}               # block kind -> the field of node.data that holds the JSON object
EXTS = {"part": ".gpd", "assembly": ".gpa"}
FILE_LINK = "file:"                                       # the link id of a component that follows a file


class LinkError(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------------------------- the object
def without_marker(obj):
    if not isinstance(obj, dict) or MARK not in obj:
        return obj
    return {k: v for k, v in obj.items() if k != MARK}


def fingerprint(obj):
    return hashlib.sha1(json.dumps(without_marker(obj), sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def marker_of(obj):
    m = obj.get(MARK) if isinstance(obj, dict) else None
    return m if isinstance(m, dict) and isinstance(m.get("origin"), dict) else None


def kind_of_path(path):
    ext = os.path.splitext(str(path))[1].lower()
    return "part" if ext == ".gpd" else "assembly" if ext == ".gpa" else ""


def read_file(path):
    """The JSON object of a .gpd / .gpa file (with its MARK, if it has one)."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            obj = json.load(f)
    except (OSError, ValueError) as ex:
        raise LinkError(f"'{os.path.basename(str(path))}' could not be read: {ex}")
    if not isinstance(obj, dict):
        raise LinkError(f"'{os.path.basename(str(path))}' is not a part or assembly file.")
    return obj


def write_file(path, obj, origin):
    """Writes the standalone: the object and MARK (the folder is made when it is not there; the old file is replaced whole or not at all).  -> the fingerprint written."""
    body = without_marker(obj)
    fp = fingerprint(body)
    out = dict(body)
    out[MARK] = {"version": VERSION, "origin": origin, "fp": fp, "saved": time.strftime("%Y-%m-%dT%H:%M:%S")}
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".opara-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(json.dumps(out, indent=1, ensure_ascii=False).encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return fp


def is_linked_file(path):
    """True for a .gpd / .gpa that a project published (it has MARK).  A file that cannot be read is not one."""
    if not kind_of_path(path) or not os.path.isfile(path):
        return False
    try:
        return marker_of(read_file(path)) is not None
    except LinkError:
        return False


# ---------------------------------------------------------------------------------------------------------------------------- links to files
def link_to(target, base_file=None):
    return wp.rel_link(target, base_file)


def find(link, *bases):
    """The path a link points to now: relative to each base file in turn, then the full path; None when none of them exists."""
    if not isinstance(link, dict):
        return None
    for b in bases:
        if b and link.get("rel"):
            p = wp.resolve_link({"rel": link["rel"]}, b)
            if p:
                return p
    p = link.get("abs")
    return p if p and os.path.exists(p) else None


def file_token(link):
    key = os.path.normcase(str((link or {}).get("abs") or (link or {}).get("rel") or ""))
    return FILE_LINK + hashlib.md5(key.encode("utf-8")).hexdigest()[:10]


def _rebase(link, old_bases, new_base):
    """The same file with its relative part worked out from `new_base` (when the file is found now; a file that is not there keeps its link)."""
    p = find(link, *old_bases)
    if p is None:
        return link
    return wp.rel_link(p, new_base)


# ---------------------------------------------------------------------------------------------------------------------------- what a block holds
def obj_of(node):
    key = KEYS.get(node.kind)
    return node.data.get(key) if key else None


def has_content(node):
    """A part with a feature, an assembly with a component: an empty block is not worth a file."""
    obj = obj_of(node)
    if not isinstance(obj, dict):
        return False
    return bool(obj.get("features")) if node.kind == "part" else bool(obj.get("components"))


def is_linked_copy(node):
    return isinstance(node.data.get("src"), dict)


def is_published(node):
    return isinstance(node.data.get("pub"), dict)


def badge_of(node):
    """The little tag on a block: "linked" (it follows a file), "link lost" (the file or the origin cannot be found), "published" (its project writes a file), or None."""
    if is_linked_copy(node):
        return "link lost" if node.data["src"].get("lost") else "linked"
    if is_published(node):
        return "published"
    return None


def _entries(parts):
    for ent in (parts or {}).values():
        if isinstance(ent, dict):
            yield ent


def has_file_entries(obj):
    """True when an assembly's parts (also the sub-assemblies inside it) follow a file."""
    for ent in _entries((obj or {}).get("parts")):
        if isinstance(ent.get("file"), dict):
            return True
        if isinstance(ent.get("asm"), dict) and has_file_entries(ent["asm"]):
            return True
    return False


def ensure_links(obj):
    """An entry of the assembly itself that follows a file has the link id asm_links.py works with (a file written out without links, al.strip, has the "file" only).  -> how many it gave one."""
    n = 0
    for ent in _entries((obj or {}).get("parts")):
        if isinstance(ent.get("file"), dict) and not ent.get(al.LINK):
            ent[al.LINK] = file_token(ent["file"])
            n += 1
    return n                                                  # (the parts inside a sub-assembly follow their files without an id: refresh_chain reads the files)


def unlink_entries(obj):
    """Every entry that follows a file becomes a plain copy.  -> how many."""
    n = 0
    for ent in _entries((obj or {}).get("parts")):
        if ent.pop("file", None) is not None:
            n += 1
            if str(ent.get(al.LINK) or "").startswith(FILE_LINK):
                ent.pop(al.LINK, None)
        if isinstance(ent.get("asm"), dict):
            n += unlink_entries(ent["asm"])
    return n


def refresh_chain(asm_obj, bases, _depth=0):
    """The parts of an assembly that follow files take what the files hold now (and the sub-assemblies inside them, the same way).  `bases`: the files the links are relative to.
    -> how many entries changed."""
    if _depth > 8:
        return 0
    n = 0
    for ent in _entries((asm_obj or {}).get("parts")):
        f = ent.get("file")
        if isinstance(f, dict):
            p = find(f, *bases)
            if p:
                try:
                    body = without_marker(read_file(p))
                except LinkError:
                    continue
                field = al.field_of(ent)
                if ent.get("kind") == "assembly":
                    refresh_chain(body, [p] + list(bases), _depth + 1)
                if body != ent.get(field):
                    ent[field] = body
                    n += 1
        elif isinstance(ent.get("asm"), dict):
            n += refresh_chain(ent["asm"], bases, _depth + 1)
    return n


def file_sources(parts, bases):
    """{link id: the JSON of the file's object as it is now} for the entries of `parts` that follow a file (the ones whose file is not found are left out: their link is lost)."""
    out, cache = {}, {}
    for ent in _entries(parts):
        lid, f = ent.get(al.LINK), ent.get("file")
        if not (lid and str(lid).startswith(FILE_LINK) and isinstance(f, dict)):
            continue
        p = find(f, *bases)
        if not p:
            continue
        if p not in cache:
            try:
                body = without_marker(read_file(p))
                if ent.get("kind") == "assembly":
                    refresh_chain(body, [p] + list(bases))
            except LinkError:
                body = None
            cache[p] = body
        if cache[p] is not None:
            out[lid] = cache[p]
    return out


def bases_of(tab, node=None):
    """The files the links inside a block are relative to: the project file, and (for a block that follows a file) that file."""
    out = [getattr(tab, "path", None)]
    if node is not None and is_linked_copy(node):
        out.insert(0, find(node.data["src"].get("file"), getattr(tab, "path", None)))
    return [b for b in out if b]


# ---------------------------------------------------------------------------------------------------------------------------- the origin side
def origin_of(tab, node):
    return {"project": os.path.abspath(tab.path), "node": node.id, "title": node.title, "kind": node.kind}


def obj_for_file(tab, node, target):
    """What the standalone holds: the block's object; for an assembly the links to blocks of THIS project are taken out (they mean nothing in a file), the links to files stay,
    with their paths worked out from the standalone's own folder."""
    obj = copy.deepcopy(obj_of(node))
    if node.kind == "assembly" and isinstance(obj, dict):
        parts = obj.get("parts") or {}
        _rebase_entries(obj, bases_of(tab, node), target)
        al.strip(parts)
    return obj


def _rebase_entries(obj, old_bases, new_base):
    """The links of the assembly's own parts worked out from another file (the ones inside a sub-assembly keep their full path, which finds them wherever they are)."""
    for ent in _entries((obj or {}).get("parts")):
        if isinstance(ent.get("file"), dict):
            ent["file"] = _rebase(ent["file"], old_bases, new_base)


def publish(tab, node, path):
    """The block is saved as a linked standalone at `path` (and rewritten whenever the project is saved and the block changed).  -> the path.  Raises LinkError."""
    if node.kind not in KEYS:
        raise LinkError("Only a Part or an Assembly block can be saved as a linked standalone.")
    if is_linked_copy(node):
        raise LinkError(f"'{node.title}' follows a file made by another project: open that project to publish it from there, or break the link first.")
    if not getattr(tab, "path", None):
        raise LinkError("Save the project first: the standalone remembers which project it came from.")
    path = os.path.abspath(path)
    if not path.lower().endswith(EXTS[node.kind]):
        path += EXTS[node.kind]
    for o in tab.project.nodes.values():
        if o is not node and is_published(o) and os.path.normcase(find(o.data["pub"]["file"], tab.path) or o.data["pub"]["file"].get("abs", "")) == os.path.normcase(path):
            raise LinkError(f"'{o.title}' already writes {os.path.basename(path)}.")
    if os.path.normcase(path) == os.path.normcase(os.path.abspath(tab.path)):
        raise LinkError("The standalone cannot be the project file.")
    tab.sync_editors()
    if not has_content(node):
        raise LinkError(f"'{node.title}' is empty: there is nothing to save yet.")
    node.data["pub"] = {"file": link_to(path, tab.path), "fp": "", "project": ""}
    tab.project.changed()
    write_pub(tab, node)
    return path


def unpublish(tab, node):
    """The block stops writing its file (the file stays where it is, and what follows it keeps following it).  -> True when it was published."""
    if node.data.pop("pub", None) is None:
        return False
    tab.project.changed()
    return True


def write_pub(tab, node, force=False):
    """Writes the block's standalone when it is not there, when the block changed since, or when the project was saved somewhere else.  -> "written" | "taken over" (another
    project wrote it until now: Save As, or the file moved) | "same"."""
    pub = node.data["pub"]
    target = find(pub["file"], tab.path) or pub["file"].get("abs")
    obj = obj_for_file(tab, node, target)
    fp = fingerprint(obj)
    here = os.path.abspath(tab.path)
    if not force and os.path.isfile(target) and pub.get("fp") == fp and pub.get("project") == here:
        return "same"
    before = pub.get("project") or ""
    pub["fp"] = write_file(target, obj, origin_of(tab, node))
    pub["project"] = here
    pub["file"] = link_to(target, tab.path)
    return "taken over" if before and os.path.normcase(before) != os.path.normcase(here) else "written"


def publish_all(tab):
    """After the project was saved: every published block writes its file when it changed.  -> [(node, path, "written" | "taken over" | "same" | the text of what went wrong)]."""
    out = []
    if not getattr(tab, "path", None):
        return out
    for n in list(tab.project.nodes.values()):
        if not is_published(n):
            continue
        try:
            what = write_pub(tab, n)
            out.append((n, find(n.data["pub"]["file"], tab.path), what))
        except (OSError, LinkError, ValueError, TypeError) as ex:
            out.append((n, n.data["pub"]["file"].get("abs"), f"{ex}"))
    return out


# ---------------------------------------------------------------------------------------------------------------------------- the using side
def import_linked(tab, path, obj, kind, x=None, y=None):
    """A standalone dropped on the workspace: a block that follows the file.  -> the node."""
    m = marker_of(obj) or {}
    body = copy.deepcopy(without_marker(obj))
    if kind == "assembly":
        ensure_links(body)
        refresh_chain(body, [path, getattr(tab, "path", None)])
    origin = dict(m.get("origin") or {})
    src = {"file": link_to(path, getattr(tab, "path", None)), "fp": fingerprint(obj),
           "origin": {"project": link_to(origin.get("project") or "", getattr(tab, "path", None)) if origin.get("project") else {}, "node": origin.get("node", ""),
                      "title": origin.get("title", ""), "kind": origin.get("kind", kind)}}
    return tab.add_block(kind, x, y, title=os.path.splitext(os.path.basename(path))[0], data={KEYS[kind]: body, "src": src})


def pull_node(tab, node):
    """A block that follows a file takes the file's new version.  -> True when the block changed.  A file that cannot be found makes the link "lost" (the copy stays)."""
    src = node.data["src"]
    path = find(src.get("file"), getattr(tab, "path", None))
    if path is None:
        src["lost"] = True
        return False
    src.pop("lost", None)
    obj = read_file(path)
    body = without_marker(obj)
    fp = fingerprint(obj)
    key = KEYS[node.kind]
    changed = False
    if fp != src.get("fp"):
        node.data[key] = copy.deepcopy(body)
        src["fp"] = fp
        src["file"] = link_to(path, getattr(tab, "path", None))
        m = marker_of(obj)
        if m:
            o = m["origin"]
            src["origin"] = {"project": link_to(o.get("project") or "", getattr(tab, "path", None)) if o.get("project") else (src.get("origin") or {}).get("project", {}),
                             "node": o.get("node", ""), "title": o.get("title", ""), "kind": o.get("kind", node.kind)}
        if node.kind == "assembly":
            ensure_links(node.data[key])
        changed = True
    if node.kind == "assembly" and refresh_chain(node.data[key], [path, getattr(tab, "path", None)]):
        changed = True
    if changed:
        import wb_nodes as nodes
        a = nodes.adapter_for(node.kind)
        ready = bool(a.ready_of(tab, node, None, node.data[key])) if a is not None else True
        tab.project.set_ready(node.id, a.first_cell if a is not None else "geometry", ready)
        tab.project.touch(node.id, a.first_cell if a is not None else "geometry")
    return changed


def check(tab, say=True):
    """Looks at every file that something in the project follows and brings in what is newer: blocks that follow a file, and the components of an assembly that follow one.  Run when
    the project opens, when its tab is shown again, when the program comes back to the front, and when a file it follows changed.  Never solves.  -> [node id] of the blocks that changed."""
    import wb_nodes as nodes
    changed, names = [], []
    for n in list(tab.project.nodes.values()):
        try:
            if n.kind in KEYS and is_linked_copy(n):
                before = n.data["src"].get("lost")
                if pull_node(tab, n):
                    changed.append(n.id)
                    names.append(n.title)
                elif n.data["src"].get("lost") != before:
                    changed.append(n.id)                              # (the mark on the block changes)
            elif n.kind == "assembly" and has_file_entries(obj_of(n)):
                a = nodes.adapter_for("assembly")
                obj = obj_of(n)
                ensure_links(obj)
                from wb_parts import link_sources_of
                if al.stale(obj.get("parts") or {}, link_sources_of(tab, n)):
                    a.refresh(tab, n, "parts")
                    tab.project.mark_refreshed(n.id, "parts")
                    changed.append(n.id)
                    names.append(n.title)
        except Exception as ex:                                       # noqa: BLE001
            tab.say(f"'{n.title}' could not be looked at: {ex}")
    if changed:
        tab.scene.refresh()
        if say and names:
            tab.say("Brought up to date from their files: " + ", ".join(names) + ". Nothing was solved: the cells after them say refresh or update.")
    return changed


def watch_sig(tab):
    """What the files that something follows look like now (modified time and size): the same value twice means there is nothing to look at."""
    sig = []
    bases = [getattr(tab, "path", None)]
    for n in tab.project.nodes.values():
        if n.kind not in KEYS:
            continue
        if is_linked_copy(n):
            p = find(n.data["src"].get("file"), *bases)
            sig.append((n.id, p, _stat(p)))
            if n.kind == "assembly":
                sig.extend(_chain_sig(obj_of(n), [p] + bases))
        elif n.kind == "assembly" and has_file_entries(obj_of(n)):
            sig.extend(_chain_sig(obj_of(n), bases))
    return tuple(sig)


def _stat(p):
    try:
        s = os.stat(p)
        return (s.st_mtime_ns, s.st_size)
    except (OSError, TypeError):
        return None


def _chain_sig(asm_obj, bases):
    out = []
    for ent in _entries((asm_obj or {}).get("parts")):
        f = ent.get("file")
        p = None
        if isinstance(f, dict):
            p = find(f, *bases)
            out.append((ent.get(al.LINK), p, _stat(p)))
        if isinstance(ent.get("asm"), dict):
            out.extend(_chain_sig(ent["asm"], ([p] if p else []) + list(bases)))
    return out


def make_plain(node):
    """A block that was copied out of another project: it neither writes a file nor follows one (and an assembly's components that followed files are plain copies)."""
    node.data.pop("pub", None)
    node.data.pop("src", None)
    if node.kind == "assembly" and isinstance(node.data.get("asm"), dict):
        unlink_entries(node.data["asm"])


def break_link(tab, node):
    """The block becomes an ordinary copy: it keeps what it holds and can be edited.  -> True when it followed a file."""
    if node.data.pop("src", None) is None:
        return False
    if node.kind == "assembly":
        unlink_entries(obj_of(node))
    tab.project.changed()
    return True


# ---------------------------------------------------------------------------------------------------------------------------- the edit path
def origin_project_path(tab, node):
    src = node.data.get("src") or {}
    return find((src.get("origin") or {}).get("project"), getattr(tab, "path", None))


def open_origin(tab, node):
    """Opens the project where the block was made, at that block (to change it there: save, and the file and then this project follow).  -> the origin's tab, or None."""
    src = node.data.get("src") or {}
    o = src.get("origin") or {}
    p = origin_project_path(tab, node)
    if p is None:
        tab.say(f"The original project of '{node.title}' was not found" + (f" (it was '{os.path.basename((o.get('project') or {}).get('abs', ''))}')" if (o.get("project") or {}).get("abs") else " (the file does not say where it came from)")
                + ". Break the link to make this an editable copy, or put the project back where it was.")
        return None
    return _open_project(tab, p, o.get("node"), node.title)


def open_origin_of_file(tab, path, title=""):
    """The same for a component that follows a file: the file says which project made it."""
    try:
        m = marker_of(read_file(path)) if path else None
    except LinkError:
        m = None
    if m is None:
        tab.say(f"'{os.path.basename(str(path))}' does not say which project made it.")
        return None
    o = m["origin"]
    p = o.get("project")
    if not p or not os.path.isfile(p):
        tab.say(f"The project that made '{os.path.basename(str(path))}' was not found ({p or 'unknown'}).")
        return None
    return _open_project(tab, p, o.get("node"), title or os.path.basename(str(path)))


def _open_project(tab, project_path, nid, title):
    try:
        w = tab.open_path(project_path)
    except Exception as ex:                                           # noqa: BLE001
        tab.say(f"The original project could not be opened: {ex}")
        return None
    prj = getattr(w, "project", None)
    sc = getattr(w, "scene", None)
    if prj is not None and sc is not None and nid in prj.nodes:
        it = sc.items_by_id.get(nid)
        if it is not None:
            sc.clearSelection()
            it.setSelected(True)
            try:
                w.view.centerOn(it)
            except Exception:                                         # noqa: BLE001
                pass
        n = prj.nodes[nid]
        w.say(f"This is where '{title}' is made: block {n.label} {n.title}. Change it here and save: its standalone file is rewritten and the projects that follow it update.")
    elif w is not None and hasattr(w, "say"):
        w.say(f"Opened the project that made '{title}' (its block is not in it any more).")
    return w


# ---------------------------------------------------------------------------------------------------------------------------- a project saved somewhere else
def fix_paths(project, old_path, new_path):
    """The relative parts of every link of the project worked out from the file it is saved to (done just before the save; the full paths are what finds a file that moved)."""
    for n in project.nodes.values():
        if n.kind not in KEYS:
            continue
        old = [old_path] if old_path else []
        pub, src = n.data.get("pub"), n.data.get("src")
        bases = list(old)
        if isinstance(pub, dict) and isinstance(pub.get("file"), dict):
            pub["file"] = _rebase(pub["file"], old, new_path)
        if isinstance(src, dict):
            f = find(src.get("file"), *old)
            if isinstance(src.get("file"), dict):
                src["file"] = _rebase(src["file"], old, new_path)
            o = src.get("origin") or {}
            if isinstance(o.get("project"), dict):
                o["project"] = _rebase(o["project"], old, new_path)
            if f:
                bases.insert(0, f)
        if n.kind == "assembly" and isinstance(n.data.get("asm"), dict):
            _rebase_entries(n.data["asm"], bases, new_path)


# ---------------------------------------------------------------------------------------------------------------------------- the menu of a block
def menu(tab, m, node):
    """Adds the entries about links to the context menu of a Part or Assembly block."""
    if node.kind not in KEYS:
        return
    m.addSeparator()
    if is_linked_copy(node):
        m.addAction("Open original project", lambda: open_origin(tab, node))
        m.addAction("Break link (make this an editable copy)...", lambda: break_link_ask(tab, node))
    elif is_published(node):
        p = find(node.data["pub"]["file"], getattr(tab, "path", None)) or node.data["pub"]["file"].get("abs", "")
        m.addAction(f"Linked standalone: {os.path.basename(p)}  (show where)", lambda: tab.say(f"'{node.title}' is saved as a linked standalone at {p}. It is rewritten when you save this project and the block changed."))
        m.addAction("Stop saving it as a linked standalone", lambda: (unpublish(tab, node), tab.say(f"'{node.title}' no longer writes {os.path.basename(p)}; what follows the file keeps following it.")))
    else:
        m.addAction("Save as linked standalone...", lambda: publish_dialog(tab, node))


def publish_dialog(tab, node):
    from PyQt6.QtWidgets import QFileDialog, QMessageBox
    if not getattr(tab, "path", None):
        QMessageBox.information(tab, "Linked standalone", "Save the project first: the standalone remembers which project it came from.")
        if not tab.save():
            return None
    stem = "".join(ch if ch.isalnum() or ch in " -_()." else "_" for ch in node.title).strip(" .") or "part"
    start = os.path.join(os.path.dirname(tab.path), stem + EXTS[node.kind])
    f, _ = QFileDialog.getSaveFileName(tab, "Save as a linked standalone", start, f"{'Part' if node.kind == 'part' else 'Assembly'} (*{EXTS[node.kind]})")
    if not f:
        return None
    try:
        p = publish(tab, node, f)
    except (LinkError, OSError) as ex:
        QMessageBox.warning(tab, "Linked standalone", str(ex))
        return None
    tab.scene.refresh()
    tab.say(f"'{node.title}' is saved as a linked standalone: {p}. Other projects can drop it in or insert it; they follow it, and it is rewritten each time this project is saved and the block changed.")
    return p


def break_link_ask(tab, node):
    from PyQt6.QtWidgets import QMessageBox
    r = QMessageBox.question(tab, "Break link", f"'{node.title}' stops following its file and becomes an ordinary copy in this project that you can edit.\n\nBreak the link?")
    if r == QMessageBox.StandardButton.Yes and break_link(tab, node):
        tab.scene.refresh()
        tab.say(f"'{node.title}' is an ordinary copy now.")
        return True
    return False
