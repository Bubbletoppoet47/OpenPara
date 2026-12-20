"""Builds the native chain physics:  python build.py [linux|windows]   (no argument: this computer's own).  The finished libraries are NOT in the repository.
The Windows build job of GitHub (.github/workflows/playground.yml) runs this on a Windows runner before the add-ons are zipped, so addon-chain.zip carries a fresh
chain_phys.dll made from the chain_phys.c of that commit, and the add-on update brings it.  On a development computer run it yourself (the Linux library for the tests).

Linux: gcc -O3.
Windows, on Windows: Visual Studio's cl (found with vswhere), /MT so that the DLL needs nothing but KERNEL32, /Brepro so that the same source gives the same bytes (the add-on's
fingerprint is a hash of its files: a DLL that differs on every build would make the Chain add-on be offered again after every push); else MinGW's gcc if it is installed.
Windows, from another system: a MinGW cross compiler, else zig cc (pip install ziglang).
No -march=native: the files must run on any x86-64 computer.  CC_WINDOWS overrides the Windows compiler, e.g.  CC_WINDOWS="x86_64-w64-mingw32-gcc -static"."""
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "chain_phys.c")


def msvc_environment():
    """The vcvars64.bat of the newest Visual Studio with the C++ tools, or None."""
    vswhere = os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Microsoft Visual Studio", "Installer", "vswhere.exe")
    if not os.path.exists(vswhere):
        return None
    root = subprocess.run([vswhere, "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
                          capture_output=True, text=True).stdout.strip()
    bat = os.path.join(root, "VC", "Auxiliary", "Build", "vcvars64.bat") if root else ""
    return bat if os.path.exists(bat) else None


def build_msvc(bat, out):
    with tempfile.TemporaryDirectory() as work:             # cl leaves an .obj, .lib and .exp next to the DLL: they stay in the temporary folder
        cmd = f'call "{bat}" >nul && cl /nologo /O2 /MT /LD /Brepro "{SRC}" /Fe:chain_phys.dll /link /Brepro /NOLOGO'
        print(cmd)
        subprocess.check_call(cmd, shell=True, cwd=work)
        shutil.copyfile(os.path.join(work, "chain_phys.dll"), out)


def windows_gcc_command():
    if os.environ.get("CC_WINDOWS"):
        return shlex.split(os.environ["CC_WINDOWS"])
    if sys.platform.startswith("win"):
        return [shutil.which("gcc"), "-static"] if shutil.which("gcc") else None
    if shutil.which("x86_64-w64-mingw32-gcc"):
        return ["x86_64-w64-mingw32-gcc", "-static"]
    return [sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu"]       # pip install ziglang


def build(target):
    if target == "windows":
        out = os.path.join(HERE, "chain_phys.dll")
        bat = msvc_environment() if sys.platform.startswith("win") and not os.environ.get("CC_WINDOWS") else None
        if bat:
            build_msvc(bat, out)
            return
        cc = windows_gcc_command()
        if not cc:
            raise SystemExit("No Windows C compiler: install Visual Studio's C++ tools or MinGW-w64, or set CC_WINDOWS.")
        with tempfile.TemporaryDirectory() as work:           # zig cc leaves an import library and debug symbols next to the DLL
            cmd = cc + ["-O3", "-shared", "-o", os.path.join(work, "chain_phys.dll"), SRC]
            print(" ".join(cmd))
            subprocess.check_call(cmd, cwd=work)
            shutil.copyfile(os.path.join(work, "chain_phys.dll"), out)
    else:
        cmd = ["gcc", "-O3", "-Wall", "-Wno-misleading-indentation", "-shared", "-fPIC", "-o", os.path.join(HERE, "chain_phys.so"), SRC, "-lm"]
        print(" ".join(cmd))
        subprocess.check_call(cmd, cwd=HERE)


if __name__ == "__main__":
    for t in (sys.argv[1:] or ["windows" if sys.platform.startswith("win") else "linux"]):
        build(t)
