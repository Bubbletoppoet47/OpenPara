import sys, math, os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/tmp/wear_rec/icons"]
from mot2 import *
from PIL import Image, ImageDraw
from shapely.geometry import Polygon
from shapely.ops import unary_union

# proportions measured on the photo, in units of the body radius r = 1
P = dict(L=1.97, plate_r=0.81, plate_h=0.27, shaft_r=0.20, shaft_tip=1.36, hub_r=0.36, hole_r=0.72, hole_a=(53, 143, 233, 323), hole_d=0.06,
         mark_theta=70, mark_dv=0.08, mark_r=0.085)

class CamR:
    def __init__(self, s, ox, oy): self.s, self.ox, self.oy = s, ox, oy
    def __call__(self, u, v, z):
        x, y = S0(u, v, z); return self.s * x + self.ox, self.s * y + self.oy

def ring_pts(cam, r, v, n=73, u0=0.0, z0=0.0):
    return [cam(u0 + r * math.cos(math.radians(a)), v, z0 + r * math.sin(math.radians(a))) for a in np.linspace(0, 360, n)]

def silhouette(cam, p=P):
    L = p["L"]; hp = p["plate_h"]; rp = p["plate_r"]; rs = p["shaft_r"]; tip = p["shaft_tip"]
    pieces = []
    for r, v0, v1 in ((1.0, 0, L), (rp, -hp, 0), (rs, -tip, -hp)):
        pts = ring_pts(cam, r, v0) + ring_pts(cam, r, v1)
        pieces.append(MultiPoint(pts).convex_hull)
    return unary_union(pieces)

def draw_motor(cam, body, shaft="#e6ebf3", p=P, outline=0.53):
    """body with a chamfered front (a cone from the body radius down to a flat face), a hub ring and a D shaft"""
    L = p["L"]; hp = p["plate_h"]; rp = p["plate_r"]; rs = p["shaft_r"]; tip = p["shaft_tip"]
    nf = (0, -1, 0)
    out = ""
    # the main body, only its side
    sides, hull, face_ring = cyl(cam, 1.0, 0, L, body)
    out += sides
    # the chamfer: a cone from radius 1 at v = 0 to radius rp at v = -hp; the outward normal is (hp cos, rp - 1, hp sin)
    cam_dir = np.array([1, -1, 1]) / math.sqrt(3)
    ths = np.radians(np.linspace(-80, 170, 26))
    for a0, a1 in zip(ths[:-1], ths[1:]):
        m = (a0 + a1) / 2
        n = np.array([hp * math.cos(m), rp - 1, hp * math.sin(m)]); n = n / np.linalg.norm(n)
        if float(n @ cam_dir) <= 0: continue
        col = shade(body, bright(tuple(n)))
        sub = [cam(math.cos(a0 + (a1 - a0) * i / 2), 0, math.sin(a0 + (a1 - a0) * i / 2)) for i in range(3)] + \
              [cam(rp * math.cos(a1 - (a1 - a0) * i / 2), -hp, rp * math.sin(a1 - (a1 - a0) * i / 2)) for i in range(3)]
        out += poly(sub, col, col, 0.08)
    # the flat front face
    face = ring_pts(cam, rp, -hp)
    out += poly(face, shade(body, bright(nf) + 0.04), None)
    # the edge where the cylinder meets the chamfer (only the side that shows), and the face edge
    edge = [cam(math.cos(t), 0, math.sin(t)) for t in np.radians(np.linspace(-50, 140, 40))]
    out += f'<path d="M{"L".join(f"{x:.2f} {y:.2f}" for x, y in edge)}" fill="none" stroke="{INK}" stroke-width="0.4" stroke-linejoin="round" stroke-linecap="round"/>'
    out += poly(face, "none", INK, 0.45)
    # the outline of the whole housing
    sil = silhouette(cam, dict(p, shaft_tip=p["plate_h"] + 0.001))      # body + chamfer only
    out += poly(list(sil.exterior.coords), "none", INK, outline)
    # the hub ring round the shaft
    out += poly(ring_pts(cam, p["hub_r"], -hp), shade(shaft, bright(nf) - 0.05), INK, 0.4)
    # the D shaft
    sides_s, hull_s, _ = cyl(cam, rs, -tip, -hp, shaft, 10)
    out += sides_s + poly(hull_s, "none", INK, 0.45)
    zf = 0.62 * rs; wf = math.sqrt(rs * rs - zf * zf)
    out += poly([cam(-wf, -tip, zf), cam(wf, -tip, zf), cam(wf, -hp, zf), cam(-wf, -hp, zf)], shade(shaft, bright((0, 0, 1)) + 0.05), INK, 0.35)
    a0 = math.asin(zf / rs)
    out += poly([cam(rs * math.cos(t), -tip, rs * math.sin(t)) for t in np.linspace(math.pi - a0, 2 * math.pi + a0, 61)], shade(shaft, bright(nf) + 0.05), INK, 0.45)
    return out

def fit_cam(p=P, fit=21.0):
    """the camera that fits the whole motor into the 24 grid"""
    world = []
    for r, v0, v1 in ((1.0, 0, p["L"]), (p["plate_r"], -p["plate_h"], 0), (p["shaft_r"], -p["shaft_tip"], -p["plate_h"])):
        for a in np.linspace(0, 360, 37):
            t = math.radians(a)
            for v in (v0, v1): world.append((r * math.cos(t), v, r * math.sin(t)))
    c = Cam(world, fit)
    return CamR(c.s, c.ox, c.oy)

def icon(body, **k): return svg(draw_motor(fit_cam(), body, **k))

if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    # accuracy check: put the model over the photo at the fitted position and size
    pf = np.load("/tmp/wear_rec/icons/ref_fit.npy"); cx, cy, A, B, phi, dx, dy = pf
    r_px = max(A, B) / 1.2247
    cam = CamR(r_px, cx, cy)
    sh = silhouette(cam)
    mask = np.load("/tmp/wear_rec/icons/ref_mask.npy"); H, W = mask.shape
    im = Image.new("L", (W, H), 0); ImageDraw.Draw(im).polygon(list(sh.exterior.coords), fill=1)
    m = np.array(im, bool)
    print("silhouette IoU with the photo: %.3f   (model area %d, photo area %d)" % ((m & mask).sum() / (m | mask).sum(), m.sum(), mask.sum()))
    print("model body length %.2f r, plate %.2f r x %.2f r, shaft tip %.2f r" % (P["L"], P["plate_r"], P["plate_h"], P["shaft_tip"]))
