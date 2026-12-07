"""st_project.py - the pictures and depth images of a dataset, read in place and never changed.

Two kinds of dataset are read:
    * an Annotator project folder (the .annotator folder: manifest.json, images/, depth/ ...), the one the Annotator and the Trainer open;
    * a zip of the "folder-v2" kind the Annotator exports (index.json, images/<id>.jpg, depth/<id>.png).  The zip is NOT unpacked: its pictures are stored without compression, so
      one picture is found by its place in the zip and read from there (a 12 GB zip opens in a few seconds and costs no disk space).

A dataset is made of RECORDINGS (the Annotator calls them sessions): the pictures of one run of the Gimble in order, 8 a second.  The program works on one recording at a time.
Pictures that were turned in the Annotator (quarter_turns_cw) are turned back, so the picture and its depth image are the way the camera made them.
"""
import json
import os
import struct
import threading
import zipfile
from collections import OrderedDict, namedtuple

import numpy as np

Frame = namedtuple("Frame", "uid session index t width height turns")


def _read_png_depth(data):
    import io
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        return np.array(im).astype(np.uint16)


def _read_jpg_rgb(data):
    import io
    from PIL import Image
    with Image.open(io.BytesIO(data)) as im:
        return np.ascontiguousarray(np.asarray(im.convert("RGB"), np.uint8))


def _turn_back(a, turns):
    """The picture / depth image as the camera made it (the Annotator turned it `turns` quarter turns clockwise)."""
    k = int(turns) % 4
    return np.ascontiguousarray(np.rot90(a, k=k)) if k else a


class Project:
    """A dataset, read only.  `sessions` maps the name of each recording to its Frames in order; reads are safe from several threads."""

    def __init__(self, path, progress=None):
        self.path = os.path.abspath(path)
        self.name = os.path.basename(self.path.rstrip("\\/"))
        self.kind = ""
        self.sessions = OrderedDict()
        self._local = threading.local()
        self._zip_entries = {}
        self._zip_prefix = ""
        self._zip_lock = threading.Lock()
        self._zip_obj = None
        self._handles = []                                   # every file handle opened for reading the zip (one per thread), so that close() lets go of all of them
        self.fingerprint = ""
        if os.path.isdir(self.path):
            self._open_folder(progress)
        elif os.path.isfile(self.path) and self.path.lower().endswith(".zip"):
            self._open_zip(progress)
        else:
            raise ValueError(f"{self.path} is neither an Annotator project folder nor a .zip of one")
        if not self.sessions:
            raise ValueError("this dataset has no pictures with a depth image")

    # ------------------------------------------------------------------------------------------------------------------ folder
    def _open_folder(self, progress):
        mp = os.path.join(self.path, "manifest.json")
        if not os.path.isfile(mp):
            raise ValueError(f"{self.path} has no manifest.json: choose the Annotator project folder (the .annotator folder), or the .zip of one")
        if progress:
            progress("Reading manifest.json ...")
        try:
            with open(mp, "rb") as fh:
                man = json.load(fh)
        except (OSError, ValueError) as e:
            raise ValueError(f"manifest.json cannot be read ({e})") from None
        imgs = man.get("images") if isinstance(man, dict) else None
        if not isinstance(imgs, dict):
            raise ValueError("manifest.json does not look like an Annotator project's (it has no list of pictures)")
        self.kind = "folder"
        rows = []
        for uid, m in imgs.items():
            if not m.get("has_depth"):
                continue
            rows.append((str(m.get("session_id") or m.get("source_name") or m.get("set_name") or ""), int(m.get("sample_index") or 0), str(uid),
                         float(m.get("time_unix") or 0.0), int(m.get("width") or 0), int(m.get("height") or 0), int(m.get("quarter_turns_cw") or 0),
                         bool(m.get("annotated"))))
        self._annotated = {r[2]: r[7] for r in rows}
        self._fill([r[:7] for r in rows])
        try:
            st = os.stat(mp)
            self.fingerprint = f"{self.name}-{len(rows)}-{st.st_size}-{int(st.st_mtime)}"
        except OSError:
            self.fingerprint = f"{self.name}-{len(rows)}"

    # ------------------------------------------------------------------------------------------------------------------ zip
    def _open_zip(self, progress):
        if progress:
            progress("Opening the zip (its list of files) ...")
        try:
            z = zipfile.ZipFile(self.path)
        except (OSError, zipfile.BadZipFile) as e:
            raise ValueError(f"the zip cannot be opened ({e})") from None
        names = z.namelist()
        idx = [n for n in names if n.split("/")[-1] == "index.json"]
        man = [n for n in names if n.split("/")[-1] == "manifest.json"]
        which = min(idx or man, key=lambda n: n.count("/")) if (idx or man) else None
        if which is None:
            z.close()
            raise ValueError("this zip has no index.json or manifest.json: it is not an export of the Annotator")
        self._zip_prefix = which[: -len(which.split("/")[-1])]
        is_index = which.endswith("index.json")
        if progress:
            progress("Reading " + which + " ...")
        try:
            data = json.loads(z.read(which))
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as e:
            z.close()
            raise ValueError(f"{which} cannot be read ({e})") from None
        rows = []
        if is_index and isinstance(data, dict) and isinstance(data.get("images"), list):
            for m in data["images"]:
                if not m.get("has_depth"):
                    continue
                rows.append((str(m.get("set") or m.get("session_id") or ""), int(m.get("sample_index") or 0), str(m.get("uid")), float(m.get("time_unix") or 0.0),
                             int(m.get("width") or 0), int(m.get("height") or 0), int(m.get("quarter_turns_cw") or 0)))
            self._layout = "share"
        elif (not is_index) and isinstance(data, dict) and isinstance(data.get("images"), dict):
            for uid, m in data["images"].items():
                if not m.get("has_depth"):
                    continue
                rows.append((str(m.get("session_id") or m.get("source_name") or ""), int(m.get("sample_index") or 0), str(uid), float(m.get("time_unix") or 0.0),
                             int(m.get("width") or 0), int(m.get("height") or 0), int(m.get("quarter_turns_cw") or 0)))
            self._layout = "folder"
        else:
            z.close()
            raise ValueError(f"{which} does not look like an Annotator export (it has no list of pictures)")
        self.kind = "zip"
        pre = self._zip_prefix
        ent = {}
        for zi in z.infolist():
            n = zi.filename
            if n.startswith(pre) and (n[len(pre):].startswith("images/") or n[len(pre):].startswith("depth/")):
                ent[n[len(pre):]] = (zi.header_offset, zi.file_size, zi.compress_type)
        self._zip_entries = ent
        self._zip_obj = z
        self._annotated = {}
        self._fill(rows)
        try:
            st = os.stat(self.path)
            self.fingerprint = f"{self.name}-{len(rows)}-{st.st_size}-{int(st.st_mtime)}"
        except OSError:
            self.fingerprint = f"{self.name}-{len(rows)}"

    def _zip_read(self, name):
        """The bytes of one file of the zip: read straight from its place when it is stored (the usual case), through zipfile when it is compressed."""
        hit = self._zip_entries.get(name)
        if hit is None:
            raise OSError(f"{name} is not in the zip")
        off, size, method = hit
        if method == 0:
            fh = getattr(self._local, "fh", None)
            if fh is None:
                fh = self._local.fh = open(self.path, "rb")
                with self._zip_lock:
                    self._handles.append(fh)
            fh.seek(off)
            head = fh.read(30)
            if len(head) < 30 or head[:4] != b"PK\x03\x04":
                raise OSError(f"{name}: the zip's entry is damaged")
            n, m = struct.unpack("<HH", head[26:30])
            fh.seek(off + 30 + n + m)
            data = fh.read(size)
            if len(data) != size:
                raise OSError(f"{name}: the zip ends too soon")
            return data
        with self._zip_lock:
            return self._zip_obj.read(self._zip_prefix + name)

    # ------------------------------------------------------------------------------------------------------------------ both
    def _fill(self, rows):
        rows = sorted(rows, key=lambda r: (r[0], r[1], r[2]))
        for r in rows:
            session, index, uid, t, w, h, turns = r[:7]
            self.sessions.setdefault(session, []).append(Frame(uid, session, index, t, w, h, turns))

    def frames_of(self, session):
        return self.sessions[session]

    def count(self):
        return sum(len(v) for v in self.sessions.values())

    def seconds_of(self, session):
        fr = self.sessions[session]
        if len(fr) < 2 or not fr[0].t or not fr[-1].t:
            return len(fr) / 8.0
        return float(fr[-1].t - fr[0].t)

    def _folder_image_path(self, f):
        ann = self._annotated.get(f.uid, False)
        first, second = ("annotated", "unannotated") if ann else ("unannotated", "annotated")
        for sub in (first, second):
            p = os.path.join(self.path, "images", sub, f.uid + ".jpg")
            if os.path.isfile(p):
                return p
        return os.path.join(self.path, "images", first, f.uid + ".jpg")

    def read_depth(self, f):
        """(H, W) uint16 millimetres (0 = no LiDAR return), the way the camera made it."""
        if self.kind == "zip":
            d = _read_png_depth(self._zip_read(f"depth/{f.uid}.png"))
        else:
            from PIL import Image
            with Image.open(os.path.join(self.path, "depth", f.uid + ".png")) as im:
                d = np.array(im).astype(np.uint16)
        return _turn_back(d, f.turns)

    def read_picture(self, f):
        """(H, W, 3) uint8 RGB, the way the camera made it."""
        if self.kind == "zip":
            a = _read_jpg_rgb(self._zip_read(f"images/{f.uid}.jpg"))
        else:
            from PIL import Image
            with Image.open(self._folder_image_path(f)) as im:
                a = np.ascontiguousarray(np.asarray(im.convert("RGB"), np.uint8))
        return _turn_back(a, f.turns)

    def close(self):
        with self._zip_lock:
            handles, self._handles = self._handles, []
        for h in handles:
            try:
                h.close()
            except OSError:
                pass
        self._local = threading.local()
        z, self._zip_obj = self._zip_obj, None
        if z is not None:
            try:
                z.close()
            except OSError:
                pass


def describe(project, session):
    """One line about a recording: pictures, length, picture rate."""
    fr = project.sessions[session]
    sec = project.seconds_of(session)
    rate = (len(fr) - 1) / sec if sec > 0 and len(fr) > 1 else 0.0
    return f"{len(fr):,} pictures, {int(sec // 60)} min {int(sec % 60):02d} s, {rate:.1f} per second"
