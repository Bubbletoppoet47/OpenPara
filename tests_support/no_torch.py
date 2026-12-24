"""For the tests that are about a Python WITHOUT torch (the Trainer saying so, offering the download, installing it for OpenPara's own Python).

Those tests used to count on the computer: they passed where the Python that runs them has no torch, and failed on one that has it (Ian's laptop,
2026-12-24: "this computer has no torch" was not true there).  hide_from_children() makes it true for every program the test STARTS, whatever is
installed: such a program finds torch, torchvision and ultralytics only in the Trainer's own package folder (OPARA_TRAIN_SITE, where a download of
the test puts its stand-ins), never among the Python's own packages.  The test's own process is not changed.

How: a folder with a sitecustomize.py is put first on PYTHONPATH; Python imports that file when it starts, and it adds an import finder."""
import os

CODE = '''import os, sys, importlib.abc, importlib.machinery

_HIDE = tuple(x for x in os.environ.get("OPARA_TEST_HIDE", "").split(",") if x)


class _Hide(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if path is not None or name not in _HIDE:              # only the package itself; what is inside it is found the usual way
            return None
        own = os.environ.get("OPARA_TRAIN_SITE")               # the Trainer's own package folder
        if own and os.path.isdir(own):
            spec = importlib.machinery.PathFinder.find_spec(name, [own])
            if spec is not None:
                return spec
        raise ModuleNotFoundError("No module named %r" % name, name=name)


if _HIDE:
    sys.meta_path.insert(0, _Hide())
'''


def hide_from_children(folder, names=("torch", "torchvision", "ultralytics")):
    """From now on a Python started by this process does not see `names` among its own packages (see the top of this file)."""
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "sitecustomize.py"), "w", encoding="utf-8") as f:
        f.write(CODE)
    os.environ["OPARA_TEST_HIDE"] = ",".join(names)
    old = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = folder + (os.pathsep + old if old else "")
