"""
render_core.py - the renderer of the Render Studio (Mitsuba 3, a physically based path tracer).  No Qt, no CAD: it takes a scene description
and writes PNG files.  It can run in this process (render_cameras) or as a separate program:  python render_core.py scene.json out_folder
(the Render Studio uses the separate program, so a renderer problem can never close the modeller, and Cancel just stops it).

Scene description (a dict / JSON, lengths in mm, Z is up):
  bodies   [{"name", "mesh": path of a .npz (v: Nx3, n: Nx3, f: Mx3), "color": [r,g,b] 0..1, "roughness": 0..1, "metallic": 0..1}]
  cameras  [{"name", "origin": [x,y,z], "target": [x,y,z], "up": [x,y,z], "fov": vertical angle in degrees}]
  sun      {"on", "shadows", "date": "YYYY-MM-DD", "time": "HH:MM", "tz": hours from UTC, "lat", "lon", "north": degrees, "turbidity", "intensity"}
  ambient  0..1 (a plain white all-round light; useful when the sun is off)
  spot     {"on", "pos", "target", "power": 0..100, "cone": degrees, "color"}
  floor    {"on", "z", "color", "roughness"}   (a very large plane at height z)
  prefix   text put in front of every file name (optional)
  stop_file  path: when this file appears the render finishes the current pass, saves what it has and stops
  video    {"frames": [camera dicts], "fps", "file": "name.mp4"}  -> renders the frames and joins them into an MP4 (needs imageio-ffmpeg)
  render   {"denoise": true for the NVIDIA OptiX denoiser (graphics card), "fireflies": true to remove single bright pixels, "width", "height", "spp", "exposure": EV, "max_depth", "background": "sky" | "color" | "transparent", "bg_color": [r,g,b]}
"""
import datetime
import json
import math
import os
import sys

import numpy as np

# The program starts this file with its bundled Python (python render_core.py ...), which does NOT put the file's own folder on the path
# (an embedded Python reads its ._pth file and runs isolated), so the modules next to it have to be found by putting the folder there.
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import render_wear as rw  # noqa: E402


def use_addon_packages():
    """The packages this add-on needs (Mitsuba, Drjit, imageio-ffmpeg) are installed into the add-on's own  site/  folder (see addons.py), which the
    program puts on its path when it starts.  A separate program (python render_core.py ...) starts with the plain path and would not find them
    ("No module named 'mitsuba'"), so it puts the folder on its path itself.  Harmless where the folder is already there or does not exist."""
    site = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site")
    if os.path.isdir(site) and site not in sys.path:
        sys.path.insert(0, site)
    return site


# ---------------------------------------------------------------------------------------------- the sun
def sun_position(lat, lon, date, time, tz):
    """(elevation, azimuth) in degrees for a place (lat north +, lon east +), a local date 'YYYY-MM-DD', a local time 'HH:MM' and the offset of
    local time from UTC in hours.  Azimuth is measured from north, clockwise (east = 90).  NOAA's solar position formulas (good to ~0.1 deg)."""
    y, mo, d = (int(x) for x in date.split("-"))
    hh, mm = (int(x) for x in time.split(":")[:2])
    dt = datetime.datetime(y, mo, d, hh, mm)
    doy = dt.timetuple().tm_yday
    g = 2 * math.pi / 365.0 * (doy - 1 + (hh - 12) / 24.0)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    tst = (hh * 60 + mm + eqt + 4 * lon - 60 * tz) % 1440                 # true solar time, minutes
    ha = math.radians(tst / 4 - 180)
    la = math.radians(lat)
    cz = math.sin(la) * math.sin(decl) + math.cos(la) * math.cos(decl) * math.cos(ha)
    zen = math.acos(max(-1.0, min(1.0, cz)))
    el = 90 - math.degrees(zen)
    sz = math.sin(zen)
    if sz < 1e-9:
        return el, 180.0
    ca = (math.sin(la) * cz - math.sin(decl)) / (math.cos(la) * sz)
    az = math.degrees(math.acos(max(-1.0, min(1.0, ca))))
    az = (180 - az) if ha < 0 else (180 + az)      # morning: sun in the east side (az < 180); afternoon: west
    return el, az % 360


def sun_vector(el, az, north=0.0):
    """Unit vector from the model towards the sun.  Model +Y points to north rotated clockwise (seen from above) by `north` degrees."""
    a = math.radians(az - north)
    e = math.radians(el)
    return np.array([math.cos(e) * math.sin(a), math.cos(e) * math.cos(a), math.sin(e)])


# ---------------------------------------------------------------------------------------------- meshes
def write_ply(path, v, n, f):
    v, n, f = np.asarray(v, np.float32), np.asarray(n, np.float32), np.asarray(f, np.uint32)
    head = ("ply\nformat binary_little_endian 1.0\nelement vertex %d\nproperty float x\nproperty float y\nproperty float z\n"
            "property float nx\nproperty float ny\nproperty float nz\nelement face %d\nproperty list uchar uint vertex_indices\nend_header\n"
            % (len(v), len(f)))
    vd = np.concatenate([v, n], axis=1).astype("<f4")
    fd = np.zeros(len(f), dtype=[("c", "u1"), ("i", "<u4", 3)])
    fd["c"], fd["i"] = 3, f
    with open(path, "wb") as fh:
        fh.write(head.encode("ascii"))
        fh.write(vd.tobytes())
        fh.write(fd.tobytes())


def _bbox(sc):
    lo, hi = np.full(3, 1e30), np.full(3, -1e30)
    for b in sc["bodies"]:
        v = np.load(b["mesh"])["v"]
        lo, hi = np.minimum(lo, v.min(0)), np.maximum(hi, v.max(0))
    return lo, hi


# ---------------------------------------------------------------------------------------------- the scene
def _rgb(c):
    return {"type": "rgb", "value": [float(x) for x in c]}


def build(sc, cam, T, tmp):
    lo, hi = _bbox(sc)
    size = max(float(np.linalg.norm(hi - lo)), 1.0)
    cen = 0.5 * (lo + hi)
    r = sc["render"]
    d = {"type": "scene"}
    d["integrator"] = {"type": "path", "max_depth": int(r.get("max_depth", 8)), "hide_emitters": r.get("background", "sky") != "sky"}
    d["sensor"] = {"type": "perspective", "fov": float(cam["fov"]), "fov_axis": "y", "near_clip": 0.01 * size, "far_clip": 1000 * size,
                   "to_world": T().look_at(origin=list(map(float, cam["origin"])), target=list(map(float, cam["target"])),
                                           up=list(map(float, cam.get("up", [0, 0, 1])))),
                   "film": {"type": "hdrfilm", "width": int(r["width"]), "height": int(r["height"]), "pixel_format": "rgba", "rfilter": {"type": "gaussian"}},
                   "sampler": {"type": "independent", "sample_count": int(r["spp"])}}
    sun, info = sc.get("sun", {}), {}
    amb = float(sc.get("ambient", 0.0))
    if sun.get("on", True):
        el, az = sun_position(sun["lat"], sun["lon"], sun["date"], sun["time"], sun.get("tz", 0))
        info["sun_elevation"], info["sun_azimuth"] = el, az
        vec = sun_vector(max(el, 0.5), az, sun.get("north", 0.0))
        k = float(sun.get("intensity", 1.0))
        night = el <= 0
        d["sky"] = {"type": "sunsky", "sun_direction": [float(x) for x in vec], "turbidity": float(sun.get("turbidity", 3.0)),
                    "sun_scale": 0.0 if (not sun.get("shadows", True) or night) else k,
                    "sky_scale": k * (1.0 if sun.get("shadows", True) else 1.0 + 4.0 * math.sin(math.radians(max(el, 0.5))) ** 0.8)
                                 * (0.02 if night else 1.0)}
    if amb > 0:
        if "sky" in d:          # a scene may have only ONE environment emitter: the even light is added to the sky's brightness instead
            d["sky"]["sky_scale"] = float(d["sky"]["sky_scale"]) + 10.0 * amb
        else:
            d["ambient"] = {"type": "constant", "radiance": _rgb([amb] * 3)}
    sp = sc.get("spot", {})
    if sp.get("on"):
        pos, tgt = np.array(sp["pos"], float), np.array(sp["target"], float)
        dist = float(np.linalg.norm(tgt - pos)) or size
        col = np.array(sp.get("color", [1, 1, 1]), float)
        d["spot"] = {"type": "spot", "cutoff_angle": float(sp.get("cone", 30)), "beam_width": float(sp.get("cone", 30)) * 0.7,
                     "intensity": _rgb(col * float(sp.get("power", 50)) * 0.02 * dist * dist),
                     "to_world": T().look_at(origin=list(pos), target=list(tgt), up=[0, 0, 1])}
    fl = sc.get("floor", {})
    if fl.get("on"):
        half = 0.5 * float(fl.get("size", 400)) * size      # huge, so its edge is the horizon (below the horizon the sky is black)
        d["floor"] = {"type": "rectangle", "to_world": T().translate([float(cen[0]), float(cen[1]), float(fl["z"])]).scale([half, half, 1]),
                      "bsdf": {"type": "principled", "base_color": _rgb(fl.get("color", [0.55, 0.55, 0.55])), "roughness": float(fl.get("roughness", 0.8)),
                               "metallic": 0.0}}
    for i, b in enumerate(sc["bodies"]):
        z = np.load(b["mesh"])
        p = os.path.join(tmp, f"body{i}.ply")
        write_ply(p, z["v"], z["n"], z["f"])
        d[f"body{i}"] = {"type": "ply", "filename": p, "bsdf": {"type": "principled", "base_color": _rgb(b["color"]), "roughness": max(0.02, float(b["roughness"])),
                                                              "metallic": float(b["metallic"])}}
        worn = rw.bsdf(sc, i, T)                       # rust / worn paint, baked by rw.prepare before the first picture (None: this body has none)
        if worn is not None:
            d[f"body{i}"]["bsdf"] = worn
    return d, info


WAVEFRONT = 1 << 25      # samples the renderer draws at once, at most (its memory grows with it; on a graphics card this is what runs out)
MARGIN = 3               # rows a strip draws beyond what it keeps, each side: the reconstruction filter reaches 2 pixels, so a pixel at the edge of a strip gets the
                         # samples of its neighbours in the next strip just as in one go (without it the rows at every seam are drawn with half a filter: more noise, sharper)
BAND_PIXELS = 1 << 22    # pixels finished (cleaned, colour-converted) at once: the temporary arrays of that step are about 80 bytes a pixel


def strips(w, h, cap=None):
    """[(first row, rows)] - the picture cut into strips of whole rows with at most `cap` pixels each (at least one row), so that no strip needs
    more than `cap` samples at once.  A picture that fits is one strip."""
    cap = max(1, int(cap or WAVEFRONT))
    rows = max(1, min(h, cap // max(1, w)))
    return [(y, min(rows, h - y)) for y in range(0, h, rows)]


def host_memory(w, h, denoise=False):
    """About how much of the computer's own memory (bytes) a picture of w x h pixels needs at its peak: the picture as float numbers (16 bytes a
    pixel: red, green, blue, alpha), the finished 8-bit copy (4), one strip as it comes back from the renderer (at most WAVEFRONT pixels), the working
    room of one band of the finishing step and of Python itself.  The graphics card's share does not grow with the picture (a strip is at most
    WAVEFRONT samples).  The NVIDIA denoiser works on the whole picture at once and adds about 40 bytes a pixel."""
    px = int(w) * int(h)
    return int(px * (16 + 4 + (40 if denoise else 0)) + min(px, WAVEFRONT) * 16 + BAND_PIXELS * 100 + 4e8)


def render_hdr(sc, cam, tmp, mi, T, progress=None, stop=None):
    """Renders one camera in passes (so the progress is known, a Stop keeps the passes done so far, and a very high sample count does not
    need the memory of all samples at once).  A picture of more than WAVEFRONT pixels is drawn in strips of rows (the film's crop window, one
    sensor per strip in the same scene): before, one sample per pixel of the whole picture was asked for at once, and a 14K picture (100 million
    samples) ran the graphics card out of memory while 12K (75 million) still fitted.  The passes add up in place (one picture of float
    numbers, not three).  Returns (rgb premultiplied by a, a, passes done, passes planned) as one H x W x 4 array and the numbers."""
    import time
    d, info = build(sc, cam, T, tmp)
    r = sc["render"]
    w, h, spp = int(r["width"]), int(r["height"]), int(r["spp"])
    bands = strips(w, h)
    cuts = []                                                   # the rows each strip really draws: a few more each side than it keeps (see MARGIN)
    for y0, rows in bands:
        cuts.append((max(0, y0 - MARGIN), min(h, y0 + rows + MARGIN)))
    if len(bands) > 1:                                          # a sensor for each strip; the first is the whole camera's, the others copy it
        base = d.pop("sensor")
        for k, (c0, c1) in enumerate(cuts):
            sen = dict(base)
            sen["film"] = dict(base["film"], crop_offset_x=0, crop_offset_y=int(c0), crop_width=w, crop_height=int(c1 - c0))
            sen["sampler"] = dict(base["sampler"])
            d["sensor" if k == 0 else f"sensor{k}"] = sen
    scene = mi.load_dict(d)
    per = int(max(1, min(32, WAVEFRONT // max(1, w * max(c1 - c0 for c0, c1 in cuts)), spp)))   # samples per pass: at most ~33 million samples at a time
    n = (spp + per - 1) // per
    acc, done, t0 = np.zeros((h, w, 4), np.float32), 0, time.time()
    for k in range(n):
        for b, (y0, rows) in enumerate(bands):
            c0, c1 = cuts[b]
            img = mi.render(scene, sensor=b, spp=per, seed=k * len(bands) + b)
            acc[y0:y0 + rows] += np.asarray(img, dtype=np.float32).reshape(c1 - c0, w, 4)[y0 - c0:y0 - c0 + rows]
            del img
            if progress and len(bands) > 1 and b + 1 < len(bands):          # a strip of a big picture takes long: say so as it goes
                el = time.time() - t0
                f = (k * len(bands) + b + 1) / (n * len(bands))
                progress(f, el / f * (1 - f), el)
        done += 1
        if progress:
            el = time.time() - t0
            progress(done / n, el / done * (n - done), el)
        if stop is not None and stop() and done < n:
            break
    acc /= done
    return acc, done, n


def denoise(rgb, mi, say):
    """NVIDIA OptiX denoiser (graphics card only).  Returns the cleaned image, or the input if it cannot run."""
    try:
        h, w = rgb.shape[:2]
        den = mi.OptixDenoiser(input_size=[w, h], albedo=False, normals=False, temporal=False)
        out = den(mi.TensorXf(np.ascontiguousarray(rgb, dtype=np.float32)))
        out = np.array(out, dtype=np.float32).reshape(h, w, 3)
        if not np.all(np.isfinite(out)):
            raise ValueError("the denoiser returned bad numbers")
        return out
    except Exception as ex:
        say(f"(denoiser not used: {str(ex).splitlines()[0] if str(ex) else type(ex).__name__})")
        return rgb


def finish_image(sc, img, mi, say, band_pixels=None):
    """Linear rgba (rgb premultiplied by a) -> 8-bit sRGB array H x W x 3 (or 4 with transparency).  The work is done in bands of rows (with
    the row above and below as context for the firefly filter, so the result is exactly what one go over the whole picture gives): before,
    every step made a whole-picture copy, about 80 bytes a pixel on top of the picture, and a 14K picture needed over 8 GB for this step alone."""
    r = sc["render"]
    h, w = img.shape[:2]
    bg = r.get("background", "sky")
    rgb_all = img[..., :3]
    if r.get("denoise"):
        rgb_all = denoise(rgb_all, mi, say)               # the card's denoiser needs the whole picture at once
    fireflies = r.get("fireflies", True)
    gain = 2.0 ** float(r.get("exposure", 0.0))
    bgc = _srgb_to_lin(np.array(r.get("bg_color", [1, 1, 1]), float)) if bg == "color" else None
    keep_a = bg == "transparent"
    out = np.empty((h, w, 4 if keep_a else 3), np.uint8)
    rows = max(1, int(band_pixels or BAND_PIXELS) // max(1, w))
    for y0 in range(0, h, rows):
        y1 = min(h, y0 + rows)
        lo, hi = max(0, y0 - 1), min(h, y1 + 1)           # one row of context each side (none where the picture ends)
        rgb = rgb_all[lo:hi]
        a = np.clip(img[y0:y1, :, 3:4], 0.0, 1.0)
        if fireflies:
            rgb = remove_fireflies(rgb)
        rgb = rgb[y0 - lo:y0 - lo + (y1 - y0)]
        if bg != "sky":                                  # the sky is hidden from the camera (it still lights the scene): rgb is premultiplied by a
            rgb = np.where(a > 1e-3, rgb / np.maximum(a, 1e-3), 0.0)
        rgb = rgb * gain
        if bg == "color":
            rgb = a * rgb + (1.0 - a) * bgc
        px = _to_srgb8(rgb)
        if keep_a:
            px = np.concatenate([px, (a * 255 + 0.5).astype(np.uint8)], axis=2)
        out[y0:y1] = px
    return out


def remove_fireflies(rgb, k=4.0):
    """Single over-bright pixels (a path that happened to find a small bright light through a shiny surface) are pulled down to k times the
    median of their 3x3 neighbourhood.  Cheap, keeps edges and highlights that cover more than a pixel."""
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    p = np.pad(lum, 1, mode="edge")
    h, w = lum.shape
    stack = np.stack([p[i:i + h, j:j + w] for i in range(3) for j in range(3) if not (i == 1 and j == 1)], axis=0)
    med = np.median(stack, axis=0)
    lim = k * med + 0.05
    f = np.where(lum > lim, lim / np.maximum(lum, 1e-9), 1.0)
    return rgb * f[..., None]


def _srgb_to_lin(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _to_srgb8(lin):
    lin = np.clip(np.nan_to_num(lin), 0, None)
    lin = lin / (1.0 + 0.0 * lin)                    # plain clamp (no tone curve): white stays white, colours stay as set
    s = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.clip(lin, 1e-9, None), 1 / 2.4) - 0.055)
    return (np.clip(s, 0, 1) * 255 + 0.5).astype(np.uint8)


def _write_png(path, a):
    """An 8-bit RGB / RGBA picture to a PNG file, compressed row by row (a 14K picture does not need a second and third copy of itself in memory)."""
    import zlib
    import struct
    h, w, c = a.shape

    def chunk(t, data):
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)
    z = zlib.compressobj(6)
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6 if c == 4 else 2, 0, 0, 0)))
        buf = bytearray()
        for y in range(h):
            buf += z.compress(b"\x00" + a[y].tobytes())
            if len(buf) >= 1 << 20:
                fh.write(chunk(b"IDAT", bytes(buf)))
                buf.clear()
        buf += z.flush()
        fh.write(chunk(b"IDAT", bytes(buf)) + chunk(b"IEND", b""))


def load_mitsuba():
    use_addon_packages()
    import mitsuba as mi
    for v in ("cuda_ad_rgb", "llvm_ad_rgb", "scalar_rgb"):
        try:
            mi.set_variant(v)
            # a tiny test render proves the variant really works here (LLVM / CUDA libraries may be missing)
            from mitsuba import ScalarTransform4f as T
            s = mi.load_dict({"type": "scene", "integrator": {"type": "path"}, "sensor": {"type": "perspective", "film": {"type": "hdrfilm", "width": 8, "height": 8},
                              "sampler": {"type": "independent", "sample_count": 1}}, "s": {"type": "sphere"}})
            mi.render(s)
            return mi, v
        except Exception:
            continue
    raise RuntimeError("Mitsuba could not start in any mode")


def _fmt(sec):
    sec = int(max(0, sec))
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def _stopper(sc):
    f = sc.get("stop_file")
    return (lambda: bool(f) and os.path.exists(f)) if f else (lambda: False)


def render_cameras(sc, out_dir, names=None, say=print, tmp=None):
    """Renders the cameras of the scene (all, or those in `names`) to out_dir/<prefix><camera name>.png; returns the list of files.
    Prints lines 'PROGRESS <0..1> <seconds left>' for the window's progress bar."""
    import tempfile
    mi, variant = load_mitsuba()
    from mitsuba import ScalarTransform4f as T
    say(f"Renderer: Mitsuba {mi.__version__} ({variant})")
    tmp = tmp or tempfile.mkdtemp(prefix="gpd_render_")
    os.makedirs(out_dir, exist_ok=True)
    stop = _stopper(sc)
    rw.prepare(sc, tmp, mi, say)
    files = []
    cams = [c for c in sc["cameras"] if names is None or c["name"] in names]
    for k, cam in enumerate(cams):
        safe = "".join(ch if ch.isalnum() or ch in " _-." else "_" for ch in cam["name"]).strip() or f"camera{k + 1}"
        path = os.path.join(out_dir, str(sc.get("prefix", "")) + safe + ".png")
        say(f"[{k + 1}/{len(cams)}] rendering {cam['name']} ({sc['render']['width']} x {sc['render']['height']}, {sc['render']['spp']} samples) ...")
        prog = lambda f, eta, el, k=k: say(f"PROGRESS {(k + f) / len(cams):.4f} {eta + (len(cams) - k - 1) * (el + eta):.0f}")
        img, done, n = render_hdr(sc, cam, tmp, mi, T, prog, stop)
        out = finish_image(sc, img, mi, say)
        _write_png(path, out)
        files.append(path)
        say(f"[{k + 1}/{len(cams)}] saved {path}" + (f"  (stopped early: {done} of {n} passes)" if done < n else ""))
        if stop():
            break
    return files


# ---------------------------------------------------------------------------------------------- video files
# key -> (what the user reads, file extension, can keep transparency, ffmpeg encoder that is needed ("" = none))
VIDEO_FORMATS = {
    "prores": ("ProRes 4444 (.mov): for editing, keeps transparency", ".mov", True, "prores_ks"),
    "webm": ("WebM VP9 (.webm): for web pages, keeps transparency", ".webm", True, "libvpx_vp9"),
    "mp4": ("MP4 H.264 (.mp4): plays anywhere, solid background only", ".mp4", False, "libx264"),
    "png": ("Pictures in a folder (PNG sequence): keeps transparency", "", True, ""),
}


def video_formats(background):
    """The video formats offered for a background ("transparent" / "color" / "sky"), the one to start with first: a transparent picture cannot be
    an MP4 (H.264 has no transparency), so there the list holds only formats that keep it."""
    keys = ["prores", "webm", "png"] if background == "transparent" else ["mp4", "prores", "webm", "png"]
    return keys


def pick_video_format(background, wanted=None):
    """`wanted` when it can be used with this background, else the first format of the list."""
    keys = video_formats(background)
    return wanted if wanted in keys else keys[0]


def video_name(base, fmt):
    """The file (or, for a PNG sequence, folder) name of a video called `base`."""
    return base + VIDEO_FORMATS[fmt][1]


def video_command(exe, fmt, fps, pattern, out, alpha):
    """The ffmpeg command line that joins the numbered pictures `pattern` (frame_%05d.png) into the video `out`.  alpha: the pictures have a
    transparency channel (and the format keeps it).  The pictures are 8 bit sRGB; ProRes 4444 is written 10 bit, WebM 4:2:0 with alpha."""
    base = [exe, "-y", "-framerate", str(fps), "-i", pattern]
    even = "pad=ceil(iw/2)*2:ceil(ih/2)*2"                 # 4:2:0 needs even sides
    if fmt == "mp4":
        return base + ["-vf", even, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "14", "-preset", "slow", out]
    if fmt == "prores":
        return base + ["-c:v", "prores_ks", "-profile:v", "4444", "-vendor", "apl0", "-pix_fmt", "yuva444p10le" if alpha else "yuv444p10le", out]
    if fmt == "webm":
        a = ["-pix_fmt", "yuva420p", "-auto-alt-ref", "0"] if alpha else ["-pix_fmt", "yuv420p"]
        return base + ["-vf", even, "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "22", "-row-mt", "1"] + a + [out]
    raise ValueError(f"not a video format that ffmpeg writes: {fmt}")


_support = {}


def video_support(exe):
    """{format key: True when this ffmpeg can write it}: it is asked which encoders it has (once).  A PNG sequence needs none, so it always works."""
    if exe in _support:
        return _support[exe]
    import subprocess
    try:
        txt = subprocess.run([exe, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=30).stdout
    except Exception:
        txt = ""
    have = {ln.split()[1] for ln in txt.splitlines() if len(ln.split()) > 1 and ln.lstrip().startswith("V")}
    out = {k: (not v[3]) or v[3].replace("_", "-") in have or v[3] in have for k, v in VIDEO_FORMATS.items()}
    _support[exe] = out
    return out


def unused_folder(parent, name):
    """parent/name, or parent/name (2), (3) ... the first that does not exist yet: a finished picture sequence never replaces an earlier one."""
    p = os.path.join(parent, name)
    k = 2
    while os.path.exists(p):
        p = os.path.join(parent, f"{name} ({k})")
        k += 1
    return p


def frame_hash(sc):
    """Identifies the look of a video (everything but file locations), so frames left from a different setting are never reused."""
    import hashlib
    d = json.loads(json.dumps({k: v for k, v in sc.items() if k not in ("stop_file", "video", "prefix")}))
    h = hashlib.sha1()
    for b in d["bodies"]:
        h.update(str(os.path.getsize(b["mesh"])).encode())
        b["mesh"] = ""
    h.update(json.dumps(d, sort_keys=True).encode())
    h.update(json.dumps(sc["video"]["frames"], sort_keys=True).encode())
    return h.hexdigest()


def render_video(sc, out_dir, say=print, tmp=None):
    """Renders the frames of sc['video'] (a list of camera dicts, fps, file name, format) and joins them into a video with ffmpeg (MP4, ProRes 4444, WebM) or keeps them as a PNG sequence.
    Frames already rendered with the SAME settings are kept (an interrupted video continues where it stopped); they are deleted when the
    MP4 is done."""
    import shutil
    import subprocess
    import tempfile
    mi, variant = load_mitsuba()
    from mitsuba import ScalarTransform4f as T
    say(f"Renderer: Mitsuba {mi.__version__} ({variant})")
    v = sc["video"]
    frames = v["frames"]
    n = len(frames)
    tmp = tmp or tempfile.mkdtemp(prefix="gpd_render_")
    os.makedirs(out_dir, exist_ok=True)
    fdir = os.path.join(out_dir, "_frames_" + os.path.splitext(os.path.basename(v["file"]))[0])
    os.makedirs(fdir, exist_ok=True)
    hf = os.path.join(fdir, "settings.hash")
    hx = frame_hash(sc)
    old = open(hf).read().strip() if os.path.exists(hf) else None
    if old != hx:
        for fn in os.listdir(fdir):
            if fn.endswith(".png"):
                os.remove(os.path.join(fdir, fn))
        with open(hf, "w") as fh:
            fh.write(hx)
    stop = _stopper(sc)
    rw.prepare(sc, tmp, mi, say)
    import time
    t0, rendered = time.time(), 0
    for i, cam in enumerate(frames):
        path = os.path.join(fdir, f"frame_{i:05d}.png")
        if os.path.exists(path):
            continue
        say(f"frame {i + 1}/{n} ...")
        prog = lambda f, eta, el, i=i: say(f"PROGRESS {(i + f) / n:.4f} {eta + (el + eta) * (n - i - 1):.0f}")
        img, done, passes = render_hdr(sc, cam, tmp, mi, T, prog, stop)
        if done < passes:
            say("Stopped: the frames done so far are kept; render the video again to continue.")
            return None
        _write_png(path, finish_image(sc, img, mi, say))          # 3 channels, or 4 with transparency (kept for ProRes, WebM and the PNG sequence)
        rendered += 1
        say(f"frame {i + 1}/{n} saved")
        if stop():
            say("Stopped: the frames done so far are kept; render the video again to continue.")
            return None
    fmt = v.get("format", "mp4")
    if fmt == "png":                                      # the pictures themselves are the result: the working folder becomes the sequence
        final = unused_folder(out_dir, os.path.splitext(v["file"])[0])
        try:
            os.remove(hf)
        except OSError:
            pass
        os.replace(fdir, final)
        say(f"saved {final}")
        return final
    use_addon_packages()
    import imageio_ffmpeg
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    out = os.path.join(out_dir, v["file"])
    say("Joining the frames into the video ...")
    alpha = VIDEO_FORMATS[fmt][2] and sc["render"].get("background") == "transparent"
    cmd = video_command(exe, fmt, v["fps"], os.path.join(fdir, "frame_%05d.png"), out, alpha)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        say("ffmpeg failed:\n" + res.stderr[-1500:])
        return None
    shutil.rmtree(fdir, ignore_errors=True)
    say(f"saved {out}")
    return out


if __name__ == "__main__":
    scene_path, out_dir = sys.argv[1], sys.argv[2]
    names = json.loads(sys.argv[3]) if len(sys.argv) > 3 else None
    with open(scene_path, "r", encoding="utf-8") as fh:
        sc = json.load(fh)
    sys.stdout.reconfigure(line_buffering=True)
    say = lambda s: print(s, flush=True)
    if sc.get("video"):
        render_video(sc, out_dir, say=say)
    else:
        render_cameras(sc, out_dir, names, say=say)
    print("DONE", flush=True)
