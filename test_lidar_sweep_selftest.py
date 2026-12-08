import faulthandler; faulthandler.dump_traceback_later(600, exit=True)
"""The built-in test example of the LiDAR sweep (addons_src/trainer/lidar_sweep_selftest.py) in a real run: three rows on made-up recordings, the first again kept, a size that does not exist refused,
the report with its verdict.  Needs PyTorch, like test_lidar_sweep.py.
python test_lidar_sweep_selftest.py"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
for p in (HERE, os.path.join(ADD, "annotator", "app"), os.path.join(ADD, "trainer")):
    sys.path.insert(0, p)
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


try:
    import torch  # noqa: F401
except ImportError:
    print("skip  PyTorch is not installed")
    sys.exit(0)
import lidar_sweep_selftest as st

lines = []
rc = st.main(["--python", sys.executable], out=lines.append)
text = "\n".join(lines)
ok(rc == 0, f"the test example passes (exit code {rc})")
ok("SELFTEST PASSED" in text and "FAIL " not in text, "and says so, with no failed check")
ok("OpenPara LiDAR sweep report" in text and "run 01" in text and "run 02" in text and "VERDICT: nothing looks wrong." in text, "the report names both runs and the verdict is that nothing looks wrong")
ok("KEPT" in text and "REFUSED" in text and "held-out error: best epoch" in text, "it shows a kept row, a refused row and the numbers")
ok(not [d for d in os.listdir(os.path.dirname(os.path.abspath(__file__)) if False else ".") if d.startswith("opara_sweep_selftest_")], "it left nothing in the working folder")
import tempfile  # noqa: E402
left = [d for d in os.listdir(tempfile.gettempdir()) if d.startswith("opara_sweep_selftest_")]
ok(not left, f"and its work folder is removed ({left})")
print("\n" + ("ALL OK" if not FAILS else f"{len(FAILS)} FAILED"))
sys.exit(1 if FAILS else 0)
