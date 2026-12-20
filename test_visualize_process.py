"""The renderer runs as a separate Python (python render_core.py scene.json out): it must find the packages of the add-on in its own  site/  folder
(Mitsuba, Drjit, imageio-ffmpeg are installed there, not in the program's Python), as the program does.  The reported failure was
"ModuleNotFoundError: No module named 'mitsuba'" at the first render of an installed Renderer add-on."""
import os, sys, json, shutil, subprocess, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "addons_src", "render")
n_ok = 0


def ok(c, msg=""):
    global n_ok
    assert c, msg
    n_ok += 1


tmp = tempfile.mkdtemp()
# an installed add-on folder: the modules and, in site/, a stand-in for the pip --target packages (a Mitsuba that cannot start: its own message tells
# that the import worked)
inst = os.path.join(tmp, "addons", "render")
os.makedirs(os.path.join(inst, "site", "mitsuba"))
os.makedirs(os.path.join(inst, "site", "imageio_ffmpeg"))
for n in ("render_core.py", "render_wear.py"):
    shutil.copy(os.path.join(SRC, n), inst)
open(os.path.join(inst, "site", "mitsuba", "__init__.py"), "w").write(
    "__version__ = 'stand-in'\n\ndef set_variant(v):\n    raise RuntimeError('stand-in Mitsuba imported from site/')\n")
open(os.path.join(inst, "site", "imageio_ffmpeg", "__init__.py"), "w").write("def get_ffmpeg_exe():\n    return 'stand-in-ffmpeg'\n")
sc = {"cameras": [{"name": "A", "origin": [1, 1, 1], "target": [0, 0, 0], "up": [0, 0, 1], "fov": 35}], "bodies": [],
      "render": {"width": 8, "height": 8, "spp": 1}}
scp = os.path.join(tmp, "scene.json")
json.dump(sc, open(scp, "w"))
env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
res = subprocess.run([sys.executable, "-I", "-u", os.path.join(inst, "render_core.py"), scp, os.path.join(tmp, "out")], cwd=inst, env=env,
                     capture_output=True, text=True, timeout=120)
out = res.stdout + res.stderr
ok("No module named" not in out, out[-400:])
ok("stand-in Mitsuba imported from site/" in out or "could not start in any mode" in out, out[-400:])
ok(res.returncode != 0, "the stand-in cannot render, so the run ends with an error, in words")

# from another working folder too (the program starts it with the add-on's folder as the working folder, but the path must not depend on it)
res = subprocess.run([sys.executable, "-I", "-u", os.path.join(inst, "render_core.py"), scp, os.path.join(tmp, "out")], cwd=tmp, env=env,
                     capture_output=True, text=True, timeout=120)
ok("No module named" not in res.stdout + res.stderr)

# without a site/ folder (a development run: the packages are in the program's own Python) nothing is added and nothing fails
shutil.rmtree(os.path.join(inst, "site"))
code = (f"import sys; sys.path.insert(0, {inst!r}); import render_core as rc; before = list(sys.path); s = rc.use_addon_packages(); "   # (the add-on's folder is put on the path here: a Python that ignores the working folder, such as the embedded one, does not)
        "assert sys.path == before and s.endswith('site'), (s, sys.path[:3]); print('no site ok')")
res = subprocess.run([sys.executable, "-c", code], cwd=inst, env=env, capture_output=True, text=True, timeout=60)
ok("no site ok" in res.stdout, res.stdout + res.stderr)

# in this process: the folder is put on the path once, and the module it came from is the add-on's
sys.path.insert(0, SRC)
import render_core as rc
site = os.path.join(SRC, "site")
os.makedirs(site, exist_ok=True)
try:
    rc.use_addon_packages(); rc.use_addon_packages()
    ok(sys.path.count(site) == 1, "once, however often it is asked")
finally:
    sys.path[:] = [q for q in sys.path if q != site]
    shutil.rmtree(site, ignore_errors=True)
shutil.rmtree(tmp, ignore_errors=True)
print(f"visualize process ok ({n_ok} checks)")
