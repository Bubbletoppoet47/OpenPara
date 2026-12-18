"""The packages the build installs (requirements.txt, read by the Playground and release builds): build123d is held below 0.15, because 0.15.0 stopped installing the OCP
package the program imports and the Playground build of 2026-12-18 failed on it (GEN-13).  Raise the limit on purpose, after the program runs on the newer build123d.
python test_requirements.py"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


lines = [ln.split("#")[0].strip() for ln in open(os.path.join(HERE, "requirements.txt"), encoding="utf8").read().splitlines()]
lines = [ln for ln in lines if ln]
b = [ln for ln in lines if re.match(r"build123d\b", ln)]
ok(len(b) == 1, "requirements.txt names build123d once")
spec = b[0] if b else ""
ok("<0.15" in spec.replace(" ", ""), f"build123d has an upper limit below 0.15 ({spec!r})")
ok(">=0.14" in spec.replace(" ", ""), "build123d keeps the lower limit 0.14, the last build that was tried")
for name in ("pyvista", "pyvistaqt", "PyQt6", "scipy", "numpy"):
    ok(any(re.match(name + r"\b", ln) for ln in lines), f"requirements.txt still names {name}")
if FAILS:
    print("FAILED:", len(FAILS))
    sys.exit(1)
print("PASS")
