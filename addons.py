"""
addons.py - optional parts of OpenPara that are installed (downloaded) and removed on request; the core (modelling, sketching, assemblies,
STEP / STL exchange, units, settings, the updater) is always there.

An add-on is a folder with  addon.json  and its Python modules, and may list pip packages that only it needs ("requires").
    <user folder>/addons/<id>/          the installed add-on; this folder and its  site/  sub-folder are on sys.path while it is installed
    <user folder>/addons/<id>/site/     the packages it needs that the base does not have (pip --target, so uninstalling removes them too)
    <user folder>/addons.json           {"removed": [ids]}   (only used for add-ons that ship inside the program, see below)

Where an add-on comes from:
  * download: the GitHub release of this version has  addons-index.json  and one  addon-<id>.zip  per add-on (built by tools/build_addons.py).
    OPARA_ADDON_BASE overrides the release address (tests, mirrors; a file:// address works).
  * the program folder: a  addons_src/<id>/  folder next to this file (a source checkout) is used first and, at start, installed or upgraded
    by startup(), so a developer's copy keeps working without a network.
Your own files (simulation project folders, .gpr, the material library) are never touched by installing or uninstalling.
"""
import hashlib
import importlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.request
import zipfile

import channel
import netsafe
import paths

SRC_DIR = os.path.join(paths.CODE_DIR, "addons_src")
MANIFEST = "addon.json"
REPO = "Bubbletoppoet47/OpenPara"

# Add-ons that are in addons_src/ (so the Playground builds and offers them) but are NOT part of a normal OpenPara yet.  A normal OpenPara -
# and the Playground in Testing mode, which shows exactly what the next release is - does not know them: no menu, no ribbon tab, no download.
# The Playground in Full dev mode offers them like any other add-on.  To release one, take its id out of this list.
NOT_RELEASED = ("render", "motor", "remote", "gimble_link", "autotune", "slicer", "chain", "tutorial")

# what the dialog and the "install it?" questions show before anything is downloaded (tests keep it equal to addons_src/*/addon.json)
CATALOG = {
    "partgen": {"name": "Part Generator",
                "description": "Gears (spur, helical, herringbone), gear systems and other parts made from a few parameters. Parts made with it "
                               "need it to be rebuilt."},
    "truss": {"project_marker": {"marker": "project.json", "format": "openpara-truss"},
              "name": "Truss Generator",
              "description": "Builds the members of a truss from the lines of a sketch: each member is a profile extruded to its longest length with "
                             "angled cuts. Exports a cut list. Opens .truss files and truss project folders."},
    "fence": {"project_marker": {"marker": "project.json", "format": "openpara-fence"},
              "name": "Fencing Generator",
              "description": "Wire mesh fencing (chicken wire, welded mesh, chain link) laid over the parts of an assembly: it takes an assembly (a part, an assembly or a truss) and gives back an "
                             "assembly with the frame and the fence together. Opens .fence project folders."},
    "chain": {"project_marker": {"marker": "project.json", "format": "openpara-chain"},
              "name": "Chain Generator",
              "description": "Chains of links that hang the way a real chain does: lay a rough path (a straight line, a 3D spline, points picked in the view), pin the ends or any link, and let the chain hang under gravity over an input assembly and a floor until it is at rest, then lock that position. "
                             "It takes an assembly (optional) and gives back an assembly with the input and the links together, which the Visualize block shows. Opens .chain project folders."},
    "tutorial": {"name": "Tutorial",
                 "description": "Lessons inside the program, in a window of their own beside your work: how the Workbench, parts, assemblies, analyses and the generators are used, step by step with pictures of the program. "
                                "Open it from Help > Tutorial. It remembers the step you reached in each lesson. Playground only."},
    "annotator": {"project_marker": {"marker": "manifest.json"},
                  "name": "General Classification Annotator",
                  "description": "Draw boxes on photos and video frames, pick LiDAR distances, pre-label with YOLO models downloaded from GitHub, hand a "
                                 "dataset to someone as a zip (and merge theirs into yours), annotate from a tablet. An annotator project is a folder "
                                 "with its dataset inside."},
    "render": {"project_marker": {"marker": "visualize.json", "format": "openpara-visualize"},
               "name": "Renderer",
               "description": "Visualize: Previs, a live lit Preview and ray-traced Renders (pictures and videos) of a part or assembly, with sun, lights, floor and cameras. A Visualize project is a folder (.gpv) with its own copy of the model."},
    "motor": {"project_marker": {"marker": "motor.json", "format": "openpara-motor"},
              "name": "Motor Control",
              "description": "Motor Control: connect to an ODESC / ODrive-style motor board, set up and calibrate the motor and its Hall sensors or encoder, run tests, see live plots and what the sensor can do. A project is a folder (.motor)."},
    "simulation": {"name": "Simulation (1D FEA, 2D FEA, 2D CFD)",
                   "description": "Frames and trusses (1D FEA), plane stress / strain FEA (2D FEA, with a material for every closed region of the sketch, "
                                  "fully bonded where regions touch) and 2D CFD of a sketch or a slice of a part or "
                                  "assembly, with animation export. Each simulation is a project folder (.gpb, .gpf, .gpc) with its own copy of the part. "
                                  "Needs gmsh for meshing.",
                   "project_marker": {"marker": "simulation.json"}},
    "parametric": {"name": "Parametric Studies",
                   "description": "Parametric studies of a simulation project (1D FEA, 2D FEA, 2D CFD): a design-point table, grid fill, outputs "
                                  "to record, early-exit conditions and a results table with CSV export. The study is saved inside the "
                                  "simulation's project folder (study/). Needs the Simulation add-on."},
    "annotator_gimble": {"name": "Gimble sessions for the Annotator",
                         "description": "Adds Data > Import Gimble session... to the Annotator: sessions recorded by the Gimble rig (camera + LiDAR) "
                                        "become sets of photos with their depth. Needs the Annotator add-on."},
    "remote": {"name": "Remote Computer",
               "description": "See the screen of another computer on your network, use its keyboard and mouse, copy files to and from it and run "
                              "commands there - a Raspberry Pi, or a laptop whose screen is broken. The other computer runs a small helper "
                              "program and has an access code. Playground only."},
    "gimble_link": {"name": "Gimble connection for the Annotator",
                    "description": "Adds Gimble buttons to the Annotator (Models and Data tabs): send a trained model to the Gimble rig's Raspberry Pi in the form its "
                                   "Detect program reads, download its recordings and see its status, over the network. Needs the Annotator and "
                                   "Remote Computer add-ons, and the Remote helper running on the Pi. Playground only."},
    "autotune": {"name": "Autotune",
                 "description": "Live autotune: sing or speak into a microphone and hear yourself pulled onto the notes of a key and scale, with a "
                                "tuner display. Wear headphones. Mainly for fun. Playground only."},
    "slicer": {"name": "Slicer",
               "description": "Slicer: slice a part or an assembly with Orca Slicer's slicing engine, built into OpenPara, and use the toolpaths and G-code in a Workbench (for example as the print data of an anisotropic 3D analysis). Needs the slicing engine (a compiled Windows file with Orca's printer profiles in it, chosen from a file the first time: there is no automatic download yet). Playground only."},
    "trainer": {"project_marker": {"marker": "training.json", "format": "openpara-training"},
                "name": "Trainer",
                "description": "Merge annotator datasets (zips) into one training project, choose training and validation sets and distortions, and "
                               "train a YOLO model in the background; the result is saved as a model version the Annotator lists. Needs the Annotator "
                               "add-on, and torch, ultralytics and (to be practical) a GPU in the Python you train with. A training project is a "
                               ".training folder."},
}


LOAD_ERRORS = {}             # {add-on id: traceback text}: add-ons whose extension module failed at the last register_extensions
STARTUP_ERRORS = {}          # {add-on id: text}: add-ons that could not be put in place (or upgraded) at the start of this run


def _warn(text):
    """A line for the console.  The shortcut starts the program without one (pythonw.exe: sys.stderr is None), and a message must never stop the start."""
    try:
        sys.stderr.write(text)
    except Exception:                                 # noqa: BLE001
        pass


# files the program opens through an add-on although the add-on has no document tab of its own: extension -> (add-on id, name in the Open dialog)
OPENABLE = {}


class AddonError(Exception):
    pass


class Cancelled(AddonError):
    pass


def addons_dir():
    d = os.path.join(paths.user_dir(), "addons")
    os.makedirs(d, exist_ok=True)
    return d


def state_file():
    return os.path.join(paths.user_dir(), "addons.json")


def _read_state():
    try:
        with open(state_file(), encoding="utf-8") as f:
            s = json.load(f)
        if isinstance(s.get("removed"), list):
            return s
    except (OSError, ValueError, AttributeError):
        pass
    return {"removed": []}


_MEMO = {}                    # {name: (key, time, value)}: what the questions asked again and again (every tab title, every Visualize keystroke) cost without it was 30 ms a tab
MEMO_SECONDS = 2.0


def _memo(name, key, make):
    """make() the first time and again when `key` changed or MEMO_SECONDS have passed; invalidate() forgets everything (an install, a removal, a change of the state)."""
    hit = _MEMO.get(name)
    now = time.monotonic()
    if hit is not None and hit[0] == key and now - hit[1] < MEMO_SECONDS:
        return hit[2]
    val = make()
    _MEMO[name] = (key, now, val)
    return val


def invalidate():
    _MEMO.clear()


def _write_state(s):
    tmp = state_file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=1)
    os.replace(tmp, state_file())
    invalidate()


def _vkey(v):
    out = []
    for p in str(v).replace("-", ".").split("."):
        out.append(int(p) if p.isdigit() else 0)
    return tuple(out)


def _manifest(folder):
    try:
        with open(os.path.join(folder, MANIFEST), encoding="utf-8") as f:
            m = json.load(f)
        m.setdefault("id", os.path.basename(os.path.normpath(folder)))        # the folder name is the id when the file does not say
        if m.get("id") and m.get("name"):
            m.setdefault("version", "0")
            m.setdefault("description", "")
            m.setdefault("requires", [])
            return m
    except (OSError, ValueError, AttributeError):
        pass
    return None


def shipped():
    """{id: manifest} of the add-ons that sit in the program folder (a source checkout); empty for the installed program."""
    out = {}
    if os.path.isdir(SRC_DIR):
        for n in sorted(os.listdir(SRC_DIR)):
            m = _manifest(os.path.join(SRC_DIR, n))
            if m and m["id"] == n:
                out[n] = m
    return out


def dev_dir():
    """A folder of add-ons that are used where they are (never copied, never removed): set OPARA_DEV_ADDONS to it.  Used by the playground to
    run the real program with its own add-ons next to the shipped ones; a normal start does not have it."""
    d = os.environ.get("OPARA_DEV_ADDONS")
    if d and os.path.isdir(d):
        return os.path.abspath(d)
    return channel.dev_addons_dir()                      # a playground build carries its own dev_addons/ folder


RETIRED = {"page_break": "pdf_editor"}           # add-on ids that were merged into another: an update that could only copy files over the old ones leaves the old folder behind


def dev_ids():
    d = dev_dir()
    if not d:
        return []
    return list(_memo("dev_ids", d, lambda: [n for n in sorted(os.listdir(d)) if n not in RETIRED and _manifest(os.path.join(d, n)) is not None]))


def is_dev(aid):
    return aid in dev_ids()


def hidden_in_testing():
    """Ids of the add-ons that this Playground build has but hides because it is in Testing mode: the ones that sit only in its dev_addons folder (used where they
    are) and the catalog's unreleased ones.  Empty for the normal program, in Full dev mode and in a safe start.  The Add-ons window says how many there are and
    offers Full dev mode, so a new user who does not see (say) the Workbench is told why."""
    if not channel.is_playground() or channel.is_full_dev() or channel.safe_start():
        return []
    out = [a for a in NOT_RELEASED if a in CATALOG]
    d = os.path.join(channel.HERE, "dev_addons")
    if os.path.isdir(d):
        for n in sorted(os.listdir(d)):
            if n not in RETIRED and n != "dev_host" and n not in out and _manifest(os.path.join(d, n)) is not None:
                out.append(n)
    return sorted(out)


def hidden_name(aid):
    """The name of an add-on that hidden_in_testing() lists (from the catalog, or from the manifest in the Playground's dev_addons folder)."""
    if aid in CATALOG:
        return CATALOG[aid]["name"]
    m = _manifest(os.path.join(channel.HERE, "dev_addons", aid))
    return (m or {}).get("name") or aid


def released(aid):
    return aid not in NOT_RELEASED


def offered(aid):
    """True for an add-on this copy of the program offers: every released one, and the unreleased ones only in the Playground's Full dev mode."""
    return released(aid) or channel.is_full_dev()


def known():
    """All add-on ids that can be installed: the catalog plus anything in the program folder (and the development folder, when set) -
    without the add-ons this copy does not offer (see NOT_RELEASED)."""
    ids = [a for a in CATALOG if offered(a)]
    for a in list(shipped()) + dev_ids():
        if a not in ids and (offered(a) or is_dev(a)):
            ids.append(a)
    return ids


def project_hint(folder):
    """The id of a catalog add-on that is NOT installed and whose project folder `folder` looks like (by its marker file), else None."""
    for aid, c in CATALOG.items():
        pm = c.get("project_marker")
        if not pm or not offered(aid) or is_installed(aid):
            continue
        mk = os.path.join(folder, pm["marker"])
        if not os.path.isfile(mk):
            continue
        if pm.get("format"):
            try:
                with open(mk, encoding="utf-8") as f:
                    if json.load(f).get("format") != pm["format"]:
                        continue
            except (OSError, ValueError, AttributeError):
                continue
        return aid
    return None


def info(aid):
    """{'name','description'} for the dialogs."""
    m = shipped().get(aid) or CATALOG.get(aid) or installed_manifest(aid) or {"name": aid, "description": ""}     # (a Playground add-on has only its own manifest)
    return {"name": m["name"], "description": m.get("description", "")}


def target_version():
    """The add-on version that fits this copy of the program."""
    s = shipped()
    if s:
        return max((m["version"] for m in s.values()), key=_vkey)
    import version
    return version.__version__


def installed_path(aid):
    if is_dev(aid):
        return os.path.join(dev_dir(), aid)
    return os.path.join(addons_dir(), aid)


def installed_manifest(aid):
    return _manifest(installed_path(aid))


def is_installed(aid):
    return installed_manifest(aid) is not None


def is_active(aid):
    """Installed and its folder is on sys.path (the modules can be imported).  Never in a safe start (the updater's "Start safely")."""
    return not channel.safe_start() and is_installed(aid) and installed_path(aid) in sys.path


PRINTS_FILE = "addon_prints.json"               # {"api", "addons": {id: fingerprint}} of this build's add-ons, written into the program by the build (addon_print.py)
_PRINTS = {}


def _prints():
    """{id: fingerprint} of the add-ons that belong to this copy of the program; empty when the program does not carry the file (a source checkout)."""
    p = os.path.join(paths.CODE_DIR, PRINTS_FILE)
    try:
        st = os.stat(p)
        key = (p, st.st_mtime_ns, st.st_size)
        if _PRINTS.get("key") != key:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            _PRINTS.update(key=key, data={k: v for k, v in (d.get("addons") or {}).items() if isinstance(v, str)})
        return _PRINTS["data"]
    except (OSError, ValueError, AttributeError):
        _PRINTS.clear()
        return {}


def target_print(aid):
    """The fingerprint the add-on `aid` of this copy of the program has (None when the program does not know it)."""
    return _prints().get(aid)


def status(aid):
    """'installed', 'update' (the add-on differs from the one that belongs to this program) or 'not installed'.

    An add-on whose fingerprint (a hash of its code) is the one this program knows is up to date, whatever version number it carries: a program
    update only changes the add-ons that really changed.  An add-on installed before fingerprints existed (no fingerprint in its addon.json) or a
    program that does not carry the list (a source checkout) falls back to the version number: older than the program = update."""
    m = installed_manifest(aid)
    if m is None:
        return "not installed"
    if is_dev(aid):
        return "installed"
    want, have = target_print(aid), m.get("fingerprint")
    if want is not None and have is not None:
        return "installed" if have == want else "update"
    if _vkey(target_version()) > _vkey(m["version"]):
        return "update"
    return "installed"


def module_names(aid):
    """Top-level module names of the add-on's own code (not its packages)."""
    names = set()
    for d in (installed_path(aid), os.path.join(SRC_DIR, aid)):
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.endswith(".py"):
                    names.add(f[:-3])
    return names


def owner_of_module(name):
    """The id of the add-on that provides module `name` (a class's __module__), or None."""
    top = name.split(".")[0]
    for aid in known():
        if top in module_names(aid):
            return aid
    return None


def _remove_dir(path):
    """Delete a folder; when a file is in use (Windows) move the folder aside, or at least leave it without a manifest: start-up finishes."""
    shutil.rmtree(path, ignore_errors=True)
    if not os.path.exists(path):
        return True
    n = 0
    while True:
        trash = os.path.join(os.path.dirname(path), f".trash-{os.path.basename(path)}-{n}")
        if not os.path.exists(trash):
            break
        n += 1
    try:
        os.replace(path, trash)
        shutil.rmtree(trash, ignore_errors=True)
        return not os.path.exists(path)
    except OSError:
        return False


def _clean_leftovers():
    """Folders of removed add-ons that could not be deleted while the program ran, and unfinished installs."""
    d = addons_dir()
    for n in os.listdir(d):
        p = os.path.join(d, n)
        if not os.path.isdir(p):
            continue
        if n.startswith(".trash-") or n.endswith(".new") or n.startswith(".dl-") or _manifest(p) is None:
            shutil.rmtree(p, ignore_errors=True)
    for n in os.listdir(d):
        if n.startswith(".dl-") and os.path.isfile(os.path.join(d, n)):
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass


def activate():
    invalidate()
    if channel.safe_start():                             # "Start safely": no add-on code is imported in this run
        return
    sh = channel.shared_dir()                            # code the playground's dev add-ons share
    if sh and sh not in sys.path:
        sys.path.insert(0, sh)
    for aid in known():
        p = installed_path(aid)
        if is_installed(aid):
            for q in (os.path.join(p, "site"), p):
                if os.path.isdir(q) and q not in sys.path:
                    sys.path.insert(0, q)
    importlib.invalidate_caches()
    invalidate()


def outdated():
    """Ids of the installed add-ons that are older than this program (they are not updated by themselves)."""
    if channel.safe_start():
        return []
    return [a for a in known() if not is_dev(a) and status(a) == "update"]


def update_prompt_declined():
    """True when the person already said 'not now' to the start-up update question for this version of the program."""
    import version
    return _read_state().get("declined_update") == version.__version__


def set_update_prompt_declined(on=True):
    import version
    s = _read_state()
    if on:
        s["declined_update"] = version.__version__
    else:
        s.pop("declined_update", None)
    _write_state(s)


def startup():
    """Called once when the program starts: tidy, put add-ons that ship in the program folder in place (or upgrade them), activate."""
    STARTUP_ERRORS.clear()
    if channel.safe_start():                             # nothing is installed, upgraded or tidied in a safe start
        return
    try:
        _clean_leftovers()
        removed = set(_read_state()["removed"])
        for aid in shipped():
            if aid in removed or not offered(aid):
                continue
            if status(aid) in ("not installed", "update"):
                try:
                    install(aid, activate_now=False)
                except Exception as ex:
                    STARTUP_ERRORS[aid] = f"The add-on could not be installed or updated: {ex}"
                    _warn(f"add-on {aid}: could not install: {ex}\n")
    finally:
        activate()


def register_extensions(ext):
    """Tell the core (ext.py) which add-ons are active and let those that extend the Part / Assembly windows register.  Safe to call again
    after an add-on was installed or removed."""
    ext.FEATURES.clear()
    ext.HOOKS.clear()
    ext.COMMANDS.clear()
    ext.MENU_ITEMS.clear()                # (an add-on that was removed takes its items with it; none is listed twice)
    LOAD_ERRORS.clear()
    for aid in known():
        on = is_active(aid)
        ext.mark_present(aid, on)
        m = installed_manifest(aid) if on else None
        if m and m.get("extension"):
            try:                                          # one add-on that cannot load never stops the program or the other add-ons
                mod = importlib.import_module(m["extension"])
                mod.register(ext)
            except Exception:
                LOAD_ERRORS[aid] = traceback.format_exc()
                _warn(f"add-on {aid}: could not be loaded:\n{LOAD_ERRORS[aid]}\n")


def load_errors():
    """{add-on id: error text} of the add-ons that could not be put in place at the start or whose extension could not be loaded at the last
    register_extensions (shown after the start and in File > Add-ons)."""
    return {**STARTUP_ERRORS, **LOAD_ERRORS}


def adds(aid):
    """Short plain lines saying what the add-on puts into the program, read from its manifest (the installed one, else the shipped one):
    its document tabs, the files and project folders it opens, whether it extends other windows, and how many packages it downloads."""
    m = installed_manifest(aid) or shipped().get(aid) or {}
    out = []
    tabs = [t for t in m.get("tabs", []) if t.get("in_program") is not False]
    if tabs:
        out.append("File > New " + ", ".join(t.get("label", t["kind"]) for t in tabs))
    types = sorted({ft for t in tabs for ft in t.get("file_types", [])})
    if types:
        out.append("opens " + " ".join(types) + " files")
    if any(t.get("project_folder") for t in tabs):
        out.append("opens its project folders")
    if m.get("extension"):
        out.append("adds to other windows")
    n = len(m.get("requires", []))
    if n:
        out.append(f"downloads {n} package{'s' if n != 1 else ''}")
    return out


def tab_kinds():
    """{kind: spec} of the document tabs the active add-ons offer (their manifest "tabs"); spec has aid, label, short, module, factory, file_types ..."""
    def make():
        out = {}
        for aid in known():
            m = installed_manifest(aid) if is_active(aid) else None
            for t in (m or {}).get("tabs", []):
                if t.get("in_program") is False:                   # a tab that only the playground's own window needs (the program has Part / Assembly itself)
                    continue
                out[t["kind"]] = dict(t, aid=aid)
        return out
    return {k: dict(v) for k, v in _memo("tab_kinds", (dev_dir(), addons_dir(), tuple(sys.path), channel.safe_start()), make).items()}


def lives_in_workbench(kind):
    """True when documents of this tab kind are made in a Workbench project (its manifest says  "home": "workbench"): the program has no File > New and no ribbon
    button for it - a simulation gets its geometry by a wire from a Part or Assembly block."""
    return (tab_kinds().get(kind) or {}).get("home") == "workbench"


def in_workbench(kind):
    """lives_in_workbench and the Workbench add-on is active: a file or project folder of this kind that is opened goes into the Workbench as a block."""
    return lives_in_workbench(kind) and "workbench" in tab_kinds()


# ---------------------------------------------------------------- getting an add-on

def release_base():
    b = os.environ.get("OPARA_ADDON_BASE")
    if b:
        return b if b.endswith("/") else b + "/"
    import version
    return f"https://github.com/{REPO}/releases/download/{channel.tag_for(version.__version__)}/"


def _open(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "OpenPara"})
    return netsafe.urlopen(req, timeout=timeout)         # checks the certificate against Windows' list and the bundled one


def _why(ex):
    """Why a download failed, in plain words.  A missing or unreadable network says that the add-ons need the internet; a certificate or rate-limit
    problem says what it is instead (the internet works there, so "needs an internet connection" would only mislead)."""
    why = netsafe.explain(ex)
    if netsafe.classify(ex) in ("offline", "timeout", "refused", "other"):
        why = why.rstrip(".") + ". Add-ons are downloaded from GitHub, so this needs an internet connection."
    return why


def _say(progress, text, frac=None):
    if progress is not None and progress(text, frac) is False:
        raise Cancelled("cancelled")


def _download(url, dest, progress, label):
    try:
        with _open(url) as r, open(dest, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                _say(progress, f"{label} {got / 1e6:.1f} MB" + (f" of {total / 1e6:.1f} MB" if total else ""), (got / total) if total else None)
    except Cancelled:
        raise
    except Exception as ex:
        raise AddonError(f"Could not download {label.lower()} ({url}): {_why(ex)}")


def _safe_extract(zpath, dest):
    root = os.path.realpath(dest)
    with zipfile.ZipFile(zpath) as z:
        for n in z.namelist():
            t = os.path.realpath(os.path.join(dest, n))
            if t != root and not t.startswith(root + os.sep):
                raise AddonError("The add-on file contains an unsafe path.")
        z.extractall(dest)


def _importable_without(mod, aid=None):
    """Whether `mod` can be imported from somewhere other than the installed copy of add-on `aid`.  That copy (and its site/ folder) is about to be
    replaced, so what only it has does not count; modules that are already loaded do not count either (the path is searched, sys.modules is not)."""
    skip = []
    if aid:
        p = installed_path(aid)
        skip = [os.path.normcase(os.path.realpath(q)) for q in (p, os.path.join(p, "site"))]
    path = [q for q in sys.path if os.path.normcase(os.path.realpath(q or ".")) not in skip]
    return importlib.machinery.PathFinder.find_spec(mod.split(".")[0], path) is not None or mod in sys.builtin_module_names


def _missing_packages(manifest, aid=None):
    out = []
    for r in manifest.get("requires", []):
        mod = r.get("import") or r["pip"].split("=")[0].replace("-", "_")
        if os.environ.get("OPARA_ADDON_FORCE_PIP") or not _importable_without(mod, aid):
            out.append(r["pip"])
    return out


def _unpack_wheel(wheel, site):
    """Unpack a wheel into `site` the way an install would, without pip's --target (which loses a wheel's data/lib files on Windows, e.g.
    gmsh's DLL). purelib / platlib and data files all go below `site`; scripts, headers and docs are left out."""
    root = os.path.realpath(site)
    with zipfile.ZipFile(wheel) as z:
        for info_ in z.infolist():
            n = info_.filename
            if n.endswith("/"):
                continue
            parts = n.split("/")
            if parts[0].endswith(".data"):
                if len(parts) < 3 or parts[1] not in ("purelib", "platlib", "data"):
                    continue
                if parts[1] == "data" and parts[2] in ("include", "share"):
                    continue
                parts = parts[2:]
            if n.endswith(".dll.lib"):                                      # Windows import library: only needed to link against it
                continue
            dest = os.path.realpath(os.path.join(site, *parts))
            if not dest.startswith(root + os.sep):
                raise AddonError("A package file contains an unsafe path.")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with z.open(info_) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)


def _pip_install(pins, target, progress):
    """Download the wheels of `pins` (pip download, no dependencies - the add-on lists all it needs) and unpack them into `target`.
    The program's own python runs pip; it is polled so the window stays alive and can cancel."""
    os.makedirs(target, exist_ok=True)
    wheels = tempfile.mkdtemp(prefix="opara_whl_")
    try:
        cmd = [paths.python_exe(), "-m", "pip", "download", "--dest", wheels, "--no-deps", "--only-binary=:all:",
               "--disable-pip-version-check", "--no-input"] + list(pins)
        kw = {}
        if sys.platform == "win32":
            kw["creationflags"] = 0x08000000                              # CREATE_NO_WINDOW
        log = tempfile.TemporaryFile()
        p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, **kw)
        try:
            while p.poll() is None:
                _say(progress, "Downloading " + ", ".join(x.split("==")[0] for x in pins) + " ...")
                try:
                    p.wait(0.3)
                except subprocess.TimeoutExpired:
                    pass
        except BaseException:
            p.kill()
            raise
        if p.returncode != 0:
            log.seek(0)
            tail = log.read().decode("utf-8", "replace")[-1500:]
            raise AddonError("Downloading the packages failed (needs an internet connection):\n" + tail)
        for w in sorted(os.listdir(wheels)):
            if w.endswith(".whl"):
                _say(progress, f"Unpacking {w.split('-')[0]} ...")
                _unpack_wheel(os.path.join(wheels, w), target)
    finally:
        shutil.rmtree(wheels, ignore_errors=True)


unpack_wheel = _unpack_wheel                                      # also used by the Trainer's download of torch and ultralytics


def _fetch_folder(aid, work, progress):
    """Put the add-on's files (addon.json + modules) into `work`; from the program folder when it has them, else from the release."""
    src = os.path.join(SRC_DIR, aid)
    if os.path.isdir(src) and _manifest(src):
        shutil.copytree(src, work, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        return
    base = release_base()
    _say(progress, "Looking for the add-on ...")
    idx_path = work + ".index.json"
    _download(base + "addons-index.json", idx_path, progress, "The add-on list")
    with open(idx_path, encoding="utf-8") as f:
        idx = json.load(f)
    os.remove(idx_path)
    ent = (idx.get("addons") or {}).get(aid)
    if not ent:
        raise AddonError(f"The add-on '{aid}' is not part of this release.")
    zpath = work + ".zip"
    _download(base + ent["file"], zpath, progress, f"{info(aid)['name']} add-on")
    h = hashlib.sha256()
    with open(zpath, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    if ent.get("sha256") and h.hexdigest() != ent["sha256"]:
        os.remove(zpath)
        raise AddonError("The downloaded add-on is damaged (checksum differs). Try again.")
    os.makedirs(work)
    _safe_extract(zpath, work)
    os.remove(zpath)


def install(aid, progress=None, activate_now=True):
    """Install or update an add-on. progress(text, fraction_or_None) may return False to cancel (Cancelled is raised, nothing is changed)."""
    if aid not in known():
        raise KeyError(f"unknown add-on '{aid}'")
    if is_dev(aid):                                                        # used where it is: nothing to install
        if activate_now:
            activate()
        return
    ad = addons_dir()
    work = os.path.join(ad, f".dl-{aid}")
    shutil.rmtree(work, ignore_errors=True)
    for extra in (work + ".index.json", work + ".zip"):
        try:
            os.remove(extra)
        except OSError:
            pass
    try:
        _fetch_folder(aid, work, progress)
        m = _manifest(work)
        if not m or m["id"] != aid:
            raise AddonError(f"The downloaded file is not the add-on '{aid}'.")
        pins = _missing_packages(m, aid)           # an update must bring the packages the OLD copy had too: its folder is removed below
        if pins:
            _pip_install(pins, os.path.join(work, "site"), progress)
        dest = installed_path(aid)
        new = dest + ".new"
        shutil.rmtree(new, ignore_errors=True)
        os.replace(work, new)
        if os.path.isdir(dest):
            _unload(aid)
            if not _remove_dir(dest):
                raise AddonError("The old copy of the add-on is in use. Restart OpenPara and try again.")
        os.replace(new, dest)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(installed_path(aid) + ".new", ignore_errors=True)
        for extra in (work + ".index.json", work + ".zip"):
            try:
                os.remove(extra)
            except OSError:
                pass
        raise
    s = _read_state()
    s["removed"] = [r for r in s["removed"] if r != aid]
    _write_state(s)
    for n in module_names(aid):                      # a stale failed import must not stick
        sys.modules.pop(n, None)
    if activate_now:
        activate()


def _unload(aid):
    p = os.path.realpath(installed_path(aid))
    for q in (os.path.join(installed_path(aid), "site"), installed_path(aid)):
        while q in sys.path:
            sys.path.remove(q)
    for n, mod in list(sys.modules.items()):
        f = getattr(mod, "__file__", None)
        if f and os.path.realpath(f).startswith(p + os.sep):
            sys.modules.pop(n, None)
    importlib.invalidate_caches()
    invalidate()


def uninstall(aid):
    """Remove an installed add-on with its packages: modules dropped from memory, folder deleted. True when the folder is gone; otherwise the
    add-on is already marked as removed and the rest is deleted at the next start."""
    if is_dev(aid):                                                        # a development add-on is the folder you work in: never deleted
        return False
    p = installed_path(aid)
    _unload(aid)
    mf = os.path.join(p, MANIFEST)
    if os.path.exists(mf):
        try:
            os.remove(mf)                                                  # from now on it counts as not installed, whatever else happens
        except OSError:
            pass
    ok = _remove_dir(p) if os.path.exists(p) else True
    s = _read_state()
    if aid not in s["removed"]:
        s["removed"].append(aid)
    _write_state(s)
    return ok
