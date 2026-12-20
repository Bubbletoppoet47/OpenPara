"""Builds the native chain physics: python build.py [linux|windows]  (a compiler is only needed for this; users get the finished chain_phys.so / chain_phys.dll).
Linux: gcc -O3.  Windows: a cross-build with a C compiler that targets x86_64-windows: mingw-w64 when it is installed, else zig cc (pip install ziglang), a plain C
library that needs nothing but the Windows runtime every Windows 10 / 11 has.  No -march=native: the files must run on any x86-64 computer.
CC_WINDOWS overrides the Windows compiler command, e.g.  CC_WINDOWS="x86_64-w64-mingw32-gcc -static".
Both finished files are kept in the add-on folder, so the add-on update carries them and nothing has to be built or installed on the user's computer."""
import hashlib
import os
import shlex
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def windows_compiler():
    if os.environ.get("CC_WINDOWS"):
        return shlex.split(os.environ["CC_WINDOWS"])
    if shutil.which("x86_64-w64-mingw32-gcc"):
        return ["x86_64-w64-mingw32-gcc", "-static"]
    return [sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu"]       # pip install ziglang


STAMP = os.path.join(HERE, "built_from.txt")      # "<library file> <sha256 of chain_phys.c it was built from>", one line a library; the test compares it with the source


def write_stamp(library, source):
    with open(source, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    lines = {}
    if os.path.exists(STAMP):
        for line in open(STAMP).read().splitlines():
            if line.strip():
                name, _, value = line.partition(" ")
                lines[name] = value
    lines[library] = digest
    with open(STAMP, "w", newline="\n") as f:
        f.write("".join(f"{k} {lines[k]}\n" for k in sorted(lines)))


def build(target):
    src = os.path.join(HERE, "chain_phys.c")
    if target == "windows":
        cmd = windows_compiler() + ["-O3", "-shared", "-o", os.path.join(HERE, "chain_phys.dll"), src]
    else:
        cmd = ["gcc", "-O3", "-Wall", "-Wno-misleading-indentation", "-shared", "-fPIC", "-o", os.path.join(HERE, "chain_phys.so"), src, "-lm"]
    print(" ".join(cmd))
    subprocess.check_call(cmd, cwd=HERE)
    write_stamp("chain_phys.dll" if target == "windows" else "chain_phys.so", src)
    if target == "windows":
        for extra in ("chain_phys.lib", "chain_phys.pdb"):             # zig cc leaves an import library and debug symbols next to the DLL
            if os.path.exists(os.path.join(HERE, extra)):
                os.remove(os.path.join(HERE, extra))


if __name__ == "__main__":
    for t in (sys.argv[1:] or ["linux"]):
        build(t)
