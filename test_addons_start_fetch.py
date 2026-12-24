"""What the start of the program does for the add-ons of the program folder (a source copy), and three small things next to it.

1. Each add-on is compared with ITS OWN version in the program folder.  The Trainer and the Annotator count their own versions (0.23.1, 0.8.8 next to
   a program 0.8.6); before, every add-on was compared with the highest number of them all, so 15 of 16 read "update" in a source copy for ever.
2. A copy that is told to fetch nothing by itself (OPARA_NO_UPDATE=1: a source copy, the runner of All Tests) downloads no packages at its start.  The
   add-on's code is still put in place, the packages it lacks are listed (addons.PACKAGES_HELD, a line on the console, the reason first in the text of
   an add-on that cannot load), an old copy's packages are kept, and File > Add-ons (addons.install) downloads them when asked.
   Before, a test that started the program in a clean home on a Python without torch waited for pip to download it: 5 to 15 minutes, 70 times.
3. OPARA_ADDON_BASE takes a folder, also written the Windows way (file://C:\\folder).
4. The address checks of the palette tool work on a computer without git.
No network: the one package is a wheel in a local folder, and pip is told to look nowhere else."""
import faulthandler; faulthandler.dump_traceback_later(170, exit=True)
import io, json, os, subprocess, sys, tempfile, zipfile, contextlib
HERE = os.path.dirname(os.path.abspath(__file__))
UD = tempfile.mkdtemp(prefix="opara_ud_")
os.environ["OPARA_USER_DIR"] = UD
os.environ["QT_QPA_PLATFORM"] = "offscreen"
for k in ("OPARA_CHANNEL", "OPARA_PLAYGROUND_MODE", "OPARA_DEV_ADDONS", "OPARA_SAFE_START", "OPARA_ADDON_FORCE_PIP"):
    os.environ.pop(k, None)
sys.path.insert(0, HERE)
import addons, version

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


# ---------------------------------------------------------------- a made-up program folder with three add-ons, and a made-up package
WH = os.path.join(UD, "wheels"); os.makedirs(WH)
with zipfile.ZipFile(os.path.join(WH, "openparaheldpkg-1.0-py3-none-any.whl"), "w") as z:
    z.writestr("opara_held_pkg.py", "VALUE = '1.0'\n")
    z.writestr("openparaheldpkg-1.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: openparaheldpkg\nVersion: 1.0\n")
    z.writestr("openparaheldpkg-1.0.dist-info/WHEEL", "Wheel-Version: 1.0\nGenerator: t\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
    z.writestr("openparaheldpkg-1.0.dist-info/RECORD", "")
os.environ["PIP_NO_INDEX"] = "1"; os.environ["PIP_FIND_LINKS"] = WH
SRC = os.path.join(UD, "program", "addons_src")
PIN = {"pip": "openparaheldpkg==1.0", "import": "opara_held_pkg"}


def put(aid, ver, requires=(), ext_code=None):
    d = os.path.join(SRC, aid); os.makedirs(d, exist_ok=True)
    m = {"id": aid, "name": aid.title(), "version": ver, "description": "t", "requires": list(requires)}
    if ext_code is not None:
        m["extension"] = aid + "_ext"
        open(os.path.join(d, aid + "_ext.py"), "w").write(ext_code)
    json.dump(m, open(os.path.join(d, "addon.json"), "w"))
    open(os.path.join(d, aid + "_mod.py"), "w").write("X = 1\n")


put("plainone", version.__version__)
put("owncount", "23.4.5")                                 # counts its own versions, far above the program's
put("needy", version.__version__, [PIN], ext_code="import opara_held_pkg\n\n\ndef register(ext):\n    ext.SEEN = opara_held_pkg.VALUE\n")
addons.SRC_DIR = SRC
addons.NOT_RELEASED = ()
for a in ("plainone", "owncount", "needy"):
    addons.CATALOG[a] = {"name": a.title(), "description": "t"}
for a in list(addons.CATALOG):
    if a not in ("plainone", "owncount", "needy"):
        del addons.CATALOG[a]
PIP = []
real_pip = addons._pip_install


def pip(pins, target, progress):
    PIP.append(list(pins))
    return real_pip(pins, target, progress)


addons._pip_install = pip

# ---------------------------------------------------------------- 1. the version an add-on is compared with is its own
ok(addons.target_version("owncount") == "23.4.5" and addons.target_version("plainone") == version.__version__, "an add-on of the program folder is compared with its own version there")
ok(addons.target_version("not_there") == version.__version__ == addons.target_version(), "one the program folder does not have, with the program's version")

# ---------------------------------------------------------------- 2. a start that fetches nothing
os.environ["OPARA_NO_UPDATE"] = "1"
ok(not addons.fetches_at_start(), "OPARA_NO_UPDATE=1: the start fetches nothing by itself")
err = io.StringIO()
with contextlib.redirect_stderr(err):
    addons.startup()
ok(PIP == [], "no package was downloaded at the start")
ok(all(addons.is_installed(a) and addons.is_active(a) for a in ("plainone", "owncount", "needy")), "the code of every add-on is in place all the same")
ok([addons.status(a) for a in ("plainone", "owncount", "needy")] == ["installed"] * 3, "and each reads 'installed' (also next to one with a far higher number of its own)")
ok(addons.PACKAGES_HELD == {"needy": ["openparaheldpkg==1.0"]} and not addons.STARTUP_ERRORS, f"the package that is missing is listed, as a note and not as a failed install ({addons.PACKAGES_HELD})")
ok("needy" in err.getvalue() and "openparaheldpkg" in err.getvalue() and "OPARA_NO_UPDATE" in err.getvalue(), "and the console says which, and why it was not downloaded")
ok(not os.path.exists(os.path.join(addons.installed_path("needy"), "site")), "nothing half done is left behind")


class Ext:
    FEATURES, HOOKS, COMMANDS, MENU_ITEMS = {}, {}, {}, {}

    @staticmethod
    def mark_present(aid, on):
        pass


with contextlib.redirect_stderr(io.StringIO()):
    addons.register_extensions(Ext)
text = addons.load_errors().get("needy", "")
ok(text.startswith("Needy: it needs 1 package") and "openparaheldpkg" in text and "File > Add-ons" in text and "No module named 'opara_held_pkg'" in text,
   "an add-on that cannot load for it says the reason first, then the error")
ok("plainone" not in addons.load_errors() and "owncount" not in addons.load_errors(), "the others load")
err = io.StringIO()
with contextlib.redirect_stderr(err):
    addons.startup()
ok(PIP == [] and addons.PACKAGES_HELD == {"needy": ["openparaheldpkg==1.0"]} and "openparaheldpkg" in err.getvalue(), "a second start downloads nothing either and still says what is missing")

# asked for by the person (File > Add-ons): the package is downloaded
addons.install("needy")
ok(PIP == [["openparaheldpkg==1.0"]] and os.path.isfile(os.path.join(addons.installed_path("needy"), "site", "opara_held_pkg.py")), "installing it again from File > Add-ons downloads the package")
ok("needy" not in addons.PACKAGES_HELD, "and the note is gone")
with contextlib.redirect_stderr(io.StringIO()):
    addons.register_extensions(Ext)
ok("needy" not in addons.load_errors() and getattr(Ext, "SEEN", None) == "1.0", "the add-on loads now")

# an update at a start that fetches nothing keeps the packages the old copy had
put("needy", "99.0.0", [PIN], ext_code="import opara_held_pkg\n\n\ndef register(ext):\n    ext.SEEN = 'new ' + opara_held_pkg.VALUE\n")
ok(addons.status("needy") == "update", "the program folder has a newer copy")
PIP.clear()
with contextlib.redirect_stderr(io.StringIO()):
    addons.startup()
    addons.register_extensions(Ext)
ok(PIP == [] and addons.installed_manifest("needy")["version"] == "99.0.0", "the start updates the code without downloading")
ok(os.path.isfile(os.path.join(addons.installed_path("needy"), "site", "opara_held_pkg.py")) and addons.PACKAGES_HELD == {}, "and the package of the old copy is still there, so nothing is missing")
ok("needy" not in addons.load_errors() and Ext.SEEN == "new 1.0", "the updated add-on loads")

# a copy that may fetch does what it always did
del os.environ["OPARA_NO_UPDATE"]
ok(addons.fetches_at_start(), "without OPARA_NO_UPDATE the start may fetch")
import shutil
shutil.rmtree(addons.installed_path("needy"), ignore_errors=True)
for n in ("opara_held_pkg", "needy_ext", "needy_mod"):
    sys.modules.pop(n, None)
state = os.path.join(UD, "addons.json")
if os.path.isfile(state):
    d = json.load(open(state)); d["removed"] = []; json.dump(d, open(state, "w"))
PIP.clear()
with contextlib.redirect_stderr(io.StringIO()):
    addons.startup()
ok(PIP == [["openparaheldpkg==1.0"]] and addons.PACKAGES_HELD == {} and os.path.isfile(os.path.join(addons.installed_path("needy"), "site", "opara_held_pkg.py")),
   "there the first start downloads what the add-on needs")

# ---------------------------------------------------------------- 3. the release address
B = addons.base_address
ok(B("https://example.org/rel") == "https://example.org/rel/" and B("https://example.org/rel/") == "https://example.org/rel/", "a web address is taken as it is")
ok(B("file:///tmp/a b/") == "file:///tmp/a b/" and B("file:///C:/a%20b") == "file:///C:/a%20b/", "so is a proper file address")
ok(B("file://C:\\Users\\ian se\\dist/") == "file:///C:/Users/ian%20se/dist/", "file:// in front of a Windows folder becomes a proper address (" + B("file://C:\\Users\\ian se\\dist/") + ")")
ok(B("E:\\school\\MAE 551\\rel") == "file:///E:/school/MAE%20551/rel/" and B("file://C:/rel/sub") == "file:///C:/rel/sub/", "a Windows folder by itself too")
import nturl2path
ok(nturl2path.url2pathname("/C:/Users/ian%20se/dist/addons-index.json") == "C:\\Users\\ian se\\dist\\addons-index.json", "and Windows reads that address back as the folder that was meant")
REL = os.path.join(UD, "rel folder")
os.makedirs(REL); json.dump({"addons": {}}, open(os.path.join(REL, "addons-index.json"), "w"))
os.environ["OPARA_ADDON_BASE"] = REL                      # a plain folder, with a space in its name
got = os.path.join(UD, "got.json")
addons._download(addons.release_base() + "addons-index.json", got, None, "The add-on list")
ok(json.load(open(got)) == {"addons": {}}, "a plain folder in OPARA_ADDON_BASE is read (" + addons.release_base() + ")")
del os.environ["OPARA_ADDON_BASE"]

# ---------------------------------------------------------------- 4. the palette tool without git
sys.path.insert(0, os.path.join(HERE, "tools"))
import check_palette as cp
with_git = cp.tracked()
real_run = subprocess.run


def no_git(cmd, *a, **k):
    if cmd and cmd[0] == "git":
        raise FileNotFoundError(2, "The system cannot find the file specified")
    return real_run(cmd, *a, **k)


cp.subprocess.run = no_git
try:
    ok(cp._git("ls-files") is None, "no git on the computer: the tool says it cannot ask, it does not stop")
    walked = cp.tracked()
    ok(len(walked) > 100 and "addons.py" in walked and "tools/check_palette.py" not in walked, f"and it lists the program's files itself ({len(walked)} files)")
    ok(set(with_git) <= set(walked), "every file git lists is in that list")
    ok(cp.changed() == [], "what changed cannot be told without git: nothing, not an error")
finally:
    cp.subprocess.run = real_run

print()
if FAILS:
    print("FAILED:")
    for f in FAILS:
        print("  " + f)
    raise SystemExit(1)
print("OK test_addons_start_fetch")
