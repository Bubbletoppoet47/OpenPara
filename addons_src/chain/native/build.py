"""Builds the native chain physics: python build.py [linux|windows]  (a compiler is only needed for this; users get the finished chain_phys.so / chain_phys.dll).
Linux: gcc -O3.  Windows: a cross-build with a C compiler that targets x86_64-windows (mingw-w64 or zig cc), a plain C library with its runtime linked in so it runs
without extra DLLs.  No -march=native: the files must run on any x86-64 computer.
CC_WINDOWS overrides the Windows compiler command, e.g.  CC_WINDOWS="x86_64-w64-mingw32-gcc -static"."""
import os
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def build(target):
    src = os.path.join(HERE, "chain_phys.c")
    if target == "windows":
        cc = shlex.split(os.environ.get("CC_WINDOWS", "x86_64-w64-mingw32-gcc -static"))
        cmd = cc + ["-O3", "-shared", "-o", os.path.join(HERE, "chain_phys.dll"), src]
    else:
        cmd = ["gcc", "-O3", "-Wall", "-Wno-misleading-indentation", "-shared", "-fPIC", "-o", os.path.join(HERE, "chain_phys.so"), src, "-lm"]
    print(" ".join(cmd))
    subprocess.check_call(cmd, cwd=HERE)


if __name__ == "__main__":
    for t in (sys.argv[1:] or ["linux"]):
        build(t)
