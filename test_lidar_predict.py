import faulthandler; faulthandler.dump_traceback_later(200, exit=True)
"""lidar_predict.py and trainer_core.lidar_predict: the depth map of a LiDAR network made by the training Python for the heat-map viewer.  The real script is run without PyTorch (it says so
in one line and exits with 2; the viewer shows that line); stand-in scripts in its place give a map, an error for the picture, a failure with a message, a crash, a hang and noise on the
output, and each is answered in words and leaves no folder behind.  Where PyTorch is installed the real script is also run on a network file.   python test_lidar_predict.py"""
import os
import subprocess
import sys
import tempfile
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
ADD = os.path.join(HERE, "addons_src")
TR = os.path.join(ADD, "trainer")
sys.path.insert(0, TR)
import numpy as np

import lidar_model as lm
import trainer_core as tc

TMP = tempfile.mkdtemp()
FAILS = []
try:
    import torch  # noqa: F401
    HAVE_TORCH = True
except ImportError:
    HAVE_TORCH = False


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


def stub(name, body):
    p = os.path.join(TMP, name)
    open(p, "w").write(textwrap.dedent(body))
    return p


model = lm.write(os.path.join(TMP, "net.oplm"), lm.make_header("n", (64, 48), (64, 48), 30.0, 0.3), b"weights")
picture = os.path.join(TMP, "pic.jpg")
open(picture, "wb").write(b"not really a picture")
script = os.path.join(TR, "lidar_predict.py")

# ---- the real script
p = subprocess.run([sys.executable, script], capture_output=True, text=True)
ok(p.returncode == 1 and p.stdout.startswith("usage: lidar_predict.py MODEL.oplm OUT_DIR PICTURE"), "without its arguments it says how to use it and exits with 1")
if not HAVE_TORCH:
    p = subprocess.run([sys.executable, script, model, os.path.join(TMP, "out"), picture], capture_output=True, text=True)
    ok(p.returncode == 2 and p.stdout.startswith("PyTorch is not installed in this Python") and "does not need it" in p.stdout and "Traceback" not in p.stderr, "without PyTorch: one line that says so, exit 2, no traceback")
    m, msg = tc.lidar_predict(sys.executable, model, picture)
    ok(m is None and msg.startswith("PyTorch is not installed in this Python") and "plain interpolation" in msg, "and the Trainer's helper hands that line on: " + msg[:80])
else:
    p = subprocess.run([sys.executable, script, os.path.join(TMP, "gone.oplm"), os.path.join(TMP, "out"), picture], capture_output=True, text=True)
    ok(p.returncode == 1 and p.stdout.startswith("The network file could not be used"), "a network file that is not there: exit 1 and a sentence")
    print("note: PyTorch is installed here; a real network was not trained in this test", flush=True)

# ---- a list file in place of the pictures (a whole recording is more pictures than a Windows command line holds)
sys.path.insert(0, TR)
import lidar_predict as lp
lst = os.path.join(TMP, "pictures.txt")
open(lst, "w", encoding="utf-8").write("a.jpg\n\r\nb c.jpg\r\n   \nd.jpg")
ok(lp.pictures_of(["@" + lst]) == ["a.jpg", "b c.jpg", "d.jpg"], "a name that starts with @ is a file with a picture on each line (blank lines and the line ends of Windows do not count)")
ok(lp.pictures_of(["x.jpg", "@" + lst, "y.jpg"]) == ["x.jpg", "a.jpg", "b c.jpg", "d.jpg", "y.jpg"], "it can be mixed with pictures named on the command line, in order")
ok(lp.pictures_of(["@"]) == ["@"], "a lone @ is a picture's name")
p = subprocess.run([sys.executable, script, model, os.path.join(TMP, "out"), "@" + os.path.join(TMP, "no_such_list.txt")], capture_output=True, text=True)
ok(p.returncode == 1 and p.stdout.startswith("The list of pictures could not be read") and "Traceback" not in p.stderr, "a list file that is not there: exit 1 and a sentence")
if not HAVE_TORCH:
    p = subprocess.run([sys.executable, script, model, os.path.join(TMP, "out"), "@" + lst], capture_output=True, text=True)
    ok(p.returncode == 2 and p.stdout.startswith("PyTorch is not installed in this Python"), "a list file that is there is read before PyTorch is asked for: the usual answer without it")

# ---- OpenPara's own Python ignores PYTHONPATH: the PyTorch the Trainer downloaded for it is handed over in OPARA_TRAIN_SITE.  The training jobs and the Trainer's check of a Python put that
# folder on the path; this script did not, so Model testing said "PyTorch is not installed" on a PC where a network had just been trained (the card said PyTorch 2.6 with the GPU).
if True:
    site = os.path.join(TMP, "site")
    os.makedirs(os.path.join(site, "torch"))
    open(os.path.join(site, "torch", "__init__.py"), "w").write("__version__ = 'stand-in'\n")
    hide = os.path.join(TMP, "hide")                                  # (a PyTorch that cannot be loaded, first on the ordinary path: this computer's own PyTorch, if any, is out of the way)
    os.makedirs(os.path.join(hide, "torch"))
    open(os.path.join(hide, "torch", "__init__.py"), "w").write("raise ImportError(\"No module named 'torch' (hidden by the test)\")\n")
    env_with = dict(os.environ, OPARA_TRAIN_SITE=site, PYTHONPATH=hide)
    env_without = {k: v for k, v in os.environ.items() if k != "OPARA_TRAIN_SITE"}
    env_without["PYTHONPATH"] = hide
    p = subprocess.run([sys.executable, script, model, os.path.join(TMP, "out"), picture], capture_output=True, text=True, env=env_with)
    ok(p.returncode != 2 and "PyTorch is not installed" not in p.stdout and "hidden by the test" not in p.stdout + p.stderr,
       "a PyTorch that is only in the folder named by OPARA_TRAIN_SITE is found (the stand-in is not a real one, so the run ends later: " + (p.stdout + p.stderr).strip().splitlines()[-1][:90] + ")")
    p = subprocess.run([sys.executable, script, model, os.path.join(TMP, "out"), picture], capture_output=True, text=True, env=env_without)
    ok(p.returncode == 2 and p.stdout.startswith("PyTorch is not installed in this Python"), "without that variable the folder is not looked at: the usual answer")

# ---- the helper, with stand-in scripts
good = stub("good.py", """
    import json, os, sys
    import numpy as np
    model, out, pic = sys.argv[1:4]
    open(os.environ["SEEN_OUT"], "w").write(out)
    print("some noise from a library, not json")
    os.makedirs(out, exist_ok=True)
    np.save(os.path.join(out, "0.npy"), np.arange(12, dtype=np.float64).reshape(3, 4))
    print(json.dumps({"picture": pic, "map": os.path.join(out, "0.npy"), "w": 4, "h": 3, "range_m": 30.0}))
    """)
os.environ["SEEN_OUT"] = os.path.join(TMP, "seen_out.txt")                      # (the helper's child gets the environment of this program)
m, msg = tc.lidar_predict(sys.executable, model, picture, script=good)
ok(msg == "" and m.dtype == np.float32 and m.shape == (3, 4) and (m == np.arange(12).reshape(3, 4)).all(), "a map comes back as float32 numbers, whatever noise was printed before it")
seen = open(os.path.join(TMP, "seen_out.txt")).read()
ok(seen and not os.path.exists(seen), "the folder the script wrote into is removed")

bad_pic = stub("badpic.py", """
    import json, sys
    print(json.dumps({"picture": sys.argv[3], "error": "OSError: cannot identify image file"}))
    """)
m, msg = tc.lidar_predict(sys.executable, model, picture, script=bad_pic)
ok(m is None and msg == "OSError: cannot identify image file", "a picture that cannot be read: the reason, no map")

fail = stub("fail.py", """
    print("The network file could not be used: ValueError: size mismatch")
    raise SystemExit(1)
    """)
m, msg = tc.lidar_predict(sys.executable, model, picture, script=fail)
ok(m is None and msg == "The network file could not be used: ValueError: size mismatch", "a program that fails with a message: that message")

crash = stub("crash.py", """
    raise RuntimeError("out of memory")
    """)
m, msg = tc.lidar_predict(sys.executable, model, picture, script=crash)
ok(m is None and msg == "RuntimeError: out of memory", "a crash: the last line of what it printed to the error output")

silent = stub("silent.py", """
    raise SystemExit(3)
    """)
m, msg = tc.lidar_predict(sys.executable, model, picture, script=silent)
ok(m is None and msg == "The network program ended with code 3.", "a program that ends with a code and no words: the code")

nothing = stub("nothing.py", """
    print("hello")
    """)
m, msg = tc.lidar_predict(sys.executable, model, picture, script=nothing)
ok(m is None and msg == "The network program gave no map.", "a program that ends well and gives no map")

hang = stub("hang.py", """
    import time
    time.sleep(60)
    """)
m, msg = tc.lidar_predict(sys.executable, model, picture, script=hang, timeout=1)
ok(m is None and msg == "The network took more than 1 seconds for one picture and was stopped.", "a program that hangs is stopped after the time allowed")

m, msg = tc.lidar_predict(os.path.join(TMP, "no_such_python"), model, picture, script=good)
ok(m is None and msg.startswith("The training Python could not be started"), "a Python that cannot be started: said so")

ok(tc.LIDAR_PREDICT_SCRIPT == script and os.path.isfile(script), "the helper runs lidar_predict.py from the Trainer's folder")
print("lidar predict ok" if not FAILS else "lidar predict FAILED")
sys.exit(1 if FAILS else 0)
