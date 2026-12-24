"""Big pictures (AUD-45: a 14K picture gave 'no available memory' while 12K still worked).  What was wrong: one sample per pixel of the WHOLE picture was asked for at once
(100 million samples at 14K, so the graphics card ran out), and the steps after the render made a whole-picture copy each (about 80 bytes a pixel more than the picture:
8 GB at 14K).  Now the render goes in strips of rows (the film's crop window), the passes add up in place, the finishing step works in bands with the row above and below
as context and the PNG is compressed row by row.  The results must be the same as before: finish_image is compared with the old one-go code to the last bit;
the strips are compared with one go in the renderer when Mitsuba is there.   python test_render_big.py"""
import os
import sys
import tempfile
import zlib
import struct

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "addons_src", "render"), HERE]
import numpy as np
import render_core as rc

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


# ------------------------------------------------------------------------------------------------------------------------------ the strips
for w, h, cap in ((1280, 720, None), (7680, 4320, None), (11520, 6480, None), (13440, 7560, None), (100, 1000, 2500), (100, 1001, 2500), (5000, 7, 100), (3, 3, 1000)):
    b = rc.strips(w, h, cap)
    rows = [y for y0, n in b for y in range(y0, y0 + n)]
    big = max(n for _y, n in b)
    ok(rows == list(range(h)), f"{w} x {h} (cap {cap or 'default'}): {len(b)} strip(s), every row once, in order")
    ok(big * w <= (cap or rc.WAVEFRONT) or big == 1, f"   the biggest strip is {big} rows = {big * w / 1e6:.1f} million samples (cap {(cap or rc.WAVEFRONT) / 1e6:.1f})")
ok(len(rc.strips(7680, 4320)) == 1 and len(rc.strips(11520, 6480)) == 3 and len(rc.strips(13440, 7560)) == 4, "8K is one strip, 12K three, 14K four")


# ------------------------------------------------------------------------------------------------------------------------------ finish_image: the old code, copied
def old_finish_image(sc, img, mi, say):
    rgb, a = img[..., :3], np.clip(img[..., 3:4], 0.0, 1.0)
    r = sc["render"]
    bg = r.get("background", "sky")
    if r.get("fireflies", True):
        rgb = rc.remove_fireflies(rgb)
    if bg != "sky":
        rgb = np.where(a > 1e-3, rgb / np.maximum(a, 1e-3), 0.0)
    rgb = rgb * (2.0 ** float(r.get("exposure", 0.0)))
    if bg == "color":
        bgc = rc._srgb_to_lin(np.array(r.get("bg_color", [1, 1, 1]), float))
        rgb = a * rgb + (1.0 - a) * bgc
        a = None
    elif bg != "transparent":
        a = None
    out = rc._to_srgb8(rgb)
    if a is not None:
        out = np.concatenate([out, (a * 255 + 0.5).astype(np.uint8)], axis=2)
    return out


rng = np.random.default_rng(7)
same = 0
tot = 0
for (h, w) in ((29, 37), (50, 1), (1, 64), (64, 64), (5, 9)):
    img = rng.random((h, w, 4), dtype=np.float32) * 2
    img[rng.random((h, w)) < 0.05, :3] *= 40                         # single bright pixels (fireflies), some of them on the band edges
    img[..., 3] = np.where(rng.random((h, w)) < 0.3, 0.0, img[..., 3] / 2)
    for bg in ("sky", "transparent", "color", "other"):
        for ff in (True, False):
            for ev in (0.0, 0.5, -1.0):
                sc = {"render": {"background": bg, "fireflies": ff, "exposure": ev, "bg_color": [0.2, 0.5, 0.9]}}
                ref = old_finish_image(sc, img, None, print)
                for band in (None, 1, w, 3 * w, 7 * w + 3, 10 ** 9):
                    new = rc.finish_image(sc, img, None, print, band_pixels=band)
                    tot += 1
                    same += int(new.shape == ref.shape and new.dtype == ref.dtype and np.array_equal(new, ref))
ok(same == tot, f"finish_image in bands gives exactly the old picture: {same} of {tot} (5 sizes, 4 backgrounds, fireflies on/off, 3 exposures, 6 band sizes)")

# ------------------------------------------------------------------------------------------------------------------------------ the memory of the finishing step
import tracemalloc
w, h = 2000, 1000
img = np.random.default_rng(1).random((h, w, 4), dtype=np.float32)
sc = {"render": {"background": "transparent", "fireflies": True, "exposure": 0.5}}
peaks = {}
for name, fn in (("old", lambda: old_finish_image(sc, img, None, print)), ("new", lambda: rc.finish_image(sc, img, None, print, band_pixels=1 << 18))):
    tracemalloc.start()
    fn()
    peaks[name] = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
ok(peaks["new"] < 0.3 * peaks["old"], f"finishing 2 MP: old peak {peaks['old'] / 1e6:.0f} MB ({peaks['old'] / (w * h):.0f} bytes a pixel), new {peaks['new'] / 1e6:.0f} MB with bands of 0.26 MP "
   f"({peaks['new'] / (w * h):.0f} bytes a pixel: the finished picture plus one band)")


# ------------------------------------------------------------------------------------------------------------------------------ the PNG
def read_png(path):
    data = open(path, "rb").read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, ihdr, n_idat = 8, b"", None, 0
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        t, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + n]
        crc = struct.unpack(">I", data[pos + 8 + n:pos + 12 + n])[0]
        assert crc == zlib.crc32(t + body) & 0xFFFFFFFF, "bad checksum in " + t.decode()
        if t == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif t == b"IDAT":
            idat += body
            n_idat += 1
        pos += 12 + n
    w, h, depth, ctype = ihdr[:4]
    c = 4 if ctype == 6 else 3
    raw = np.frombuffer(zlib.decompress(idat), np.uint8).reshape(h, 1 + w * c)
    assert (raw[:, 0] == 0).all()
    return raw[:, 1:].reshape(h, w, c), n_idat


tmp = tempfile.mkdtemp(prefix="opara_png_")
for c in (3, 4):
    a = np.random.default_rng(3).integers(0, 256, (700, 640, c), dtype=np.uint8)           # noise does not compress: more than one IDAT chunk
    p = os.path.join(tmp, f"n{c}.png")
    rc._write_png(p, a)
    back, k = read_png(p)
    ok(np.array_equal(back, a) and k > 1, f"a {c}-channel PNG written row by row reads back the same ({k} data chunks, checksums right)")
a = np.zeros((5, 7, 3), np.uint8)
rc._write_png(os.path.join(tmp, "s.png"), a)
ok(np.array_equal(read_png(os.path.join(tmp, "s.png"))[0], a), "a tiny PNG too")
try:
    from PIL import Image
    ok(np.array_equal(np.array(Image.open(os.path.join(tmp, "n4.png"))), np.random.default_rng(3).integers(0, 256, (700, 640, 4), dtype=np.uint8)), "an ordinary reader (Pillow) opens it")
except ImportError:
    print("(Pillow not here: the ordinary-reader check is left out)")

# ------------------------------------------------------------------------------------------------------------------------------ the render in strips (needs Mitsuba)
try:
    mi, variant = rc.load_mitsuba()
except Exception as ex:
    mi = None
    print(f"(Mitsuba does not start here: {ex}; the render checks are left out)")
if mi is not None:
    from mitsuba import ScalarTransform4f as T
    v = np.array([[-3, -3, 0], [3, -3, 0], [3, 3, 0], [-3, 3, 0]], float)
    n = np.tile([0, 0, 1.0], (4, 1))
    f = np.array([[0, 1, 2], [0, 2, 3]])
    mesh = os.path.join(tmp, "quad.npz")
    np.savez(mesh, v=v, n=n, f=f)
    sc = {"bodies": [{"name": "q", "mesh": mesh, "color": [0.5, 0.5, 0.5], "roughness": 0.9, "metallic": 0.0}],
          "cameras": [{"name": "A", "origin": [0, 0, 5], "target": [0, 0, 0], "up": [0, 1, 0], "fov": 40}],
          "sun": {"on": False}, "ambient": 1.0, "render": {"width": 48, "height": 36, "spp": 128, "background": "transparent", "max_depth": 2}}
    cam = sc["cameras"][0]
    whole, d1, n1 = rc.render_hdr(sc, cam, tmp, mi, T)
    ok(whole.shape == (36, 48, 4) and whole.dtype == np.float32 and d1 == n1, f"one go: {whole.shape}, {d1} of {n1} passes ({variant})")
    old_cap = rc.WAVEFRONT
    try:
        calls = []
        rc.WAVEFRONT = 48 * 10                                  # 10 rows at a time: four strips (10 + 10 + 10 + 6)
        ok(len(rc.strips(48, 36)) == 4, "the small cap cuts the picture in four strips")
        strip, d2, n2 = rc.render_hdr(sc, cam, tmp, mi, T, progress=lambda fr, eta, el: calls.append(fr))
        rc.WAVEFRONT = 48 * 1                                   # one row at a time
        rows1, d3, n3 = rc.render_hdr(sc, cam, tmp, mi, T)
    finally:
        rc.WAVEFRONT = old_cap
    ok(strip.shape == whole.shape and d2 == n2 and calls and calls[-1] == 1.0 and calls == sorted(calls), f"in strips: same shape, {d2} of {n2} passes, progress rises to 1 ({len(calls)} reports)")
    lvl = whole[..., 3].mean()
    ok(lvl > 0.99, f"the quad fills the picture (alpha {lvl:.3f})")
    def rowstats(im):
        prof = im[..., :3].mean(axis=(1, 2))
        return prof.std() / prof.mean(), np.abs(np.diff(prof)).max() / prof.mean()
    sd0, st0 = rowstats(whole)
    for name, im in (("four strips", strip), ("one row at a time", rows1)):
        rel = abs(im[..., :3].mean() - whole[..., :3].mean()) / whole[..., :3].mean()
        ok(rel < 0.02, f"{name}: the mean light is {100 * rel:.2f} % from the one-go picture")
        sd, st = rowstats(im)                                    # a seam (rows at the strip edges drawn with half a filter) shows as more spread between the rows
        ok(sd < 1.6 * sd0 + 0.002 and st < 2.5 * st0 + 0.01, f"{name}: no seam (spread between rows {100 * sd:.2f} % against {100 * sd0:.2f} % in one go; biggest step {100 * st:.1f} % against {100 * st0:.1f} %)")
        ok(np.isfinite(im).all() and (im[..., 3] > 0.99).all(), f"{name}: every pixel is finite and covered")
    # the old way of adding up (three whole pictures) against the in-place one: the same mean
print(f"\n{len(FAILS)} failed", flush=True)
# A plain end, as the program's own render process has (render_core.py).  os._exit here made Windows report a crash (code 0xC0000409) on a computer
# that renders with CUDA although every check had passed: Mitsuba's own shut-down was cut off.  Seen and measured on Ian's laptop, 2026-12-24.
sys.exit(1 if FAILS else 0)
