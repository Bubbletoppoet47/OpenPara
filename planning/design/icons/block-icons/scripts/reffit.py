import numpy as np, math
from PIL import Image, ImageDraw
from scipy.optimize import minimize
from shapely.geometry import MultiPoint
mask = np.load("ref_mask.npy"); H, W = mask.shape
valid = np.ones_like(mask, bool); valid[105:, :45] = False      # leave the shaft out of the body fit

def ell(cx, cy, A, B, phi, n=90):
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    x, y = A * np.cos(t), B * np.sin(t)
    c, s = math.cos(phi), math.sin(phi)
    return np.stack([cx + c * x - s * y, cy + s * x + c * y], 1)

def sil(p):
    cx, cy, A, B, phi, dx, dy = p
    P = np.vstack([ell(cx, cy, A, B, phi), ell(cx + dx, cy + dy, A, B, phi)])
    h = MultiPoint(P).convex_hull
    img = Image.new("L", (W, H), 0); ImageDraw.Draw(img).polygon(list(h.exterior.coords), fill=1)
    return np.array(img, bool)

def loss(p):
    m = sil(p)
    inter = (m & mask & valid).sum(); uni = ((m | mask) & valid).sum()
    return 1 - inter / uni

best = None
for phi0 in (0.3, 0.6, 1.0, 1.4):
    for A0, B0 in ((38, 28), (28, 38)):
        r = minimize(loss, [50, 100, A0, B0, phi0, 65, -35], method="Nelder-Mead", options=dict(maxiter=4000, xatol=0.05, fatol=1e-5))
        if best is None or r.fun < best.fun: best = r
p = best.x
print("IoU %.4f" % (1 - best.fun))
cx, cy, A, B, phi, dx, dy = p
print("face ellipse centre (%.1f, %.1f)  semi-axes %.1f, %.1f  rotation %.1f deg  body displacement (%.1f, %.1f)" % (cx, cy, A, B, math.degrees(phi), dx, dy))
print("axis angle %.1f deg above horizontal, length %.1f px" % (math.degrees(math.atan2(-dy, dx)), math.hypot(dx, dy)))
# the same numbers for the isometric model with radius r: ellipse of a circle in the (u, z) plane
# screen x = 0.866 (u+v)/..., see mot2: S0(u,v,z) = ((u+v)/1.1547, -z + (u-v)/2)
M = np.array([[1 / 1.1547, 0], [0.5, -1]])        # columns act on (u, z)
U, S, Vt = np.linalg.svd(M)
print("iso ellipse semi-axes for r=1:", S, " ratio minor/major %.3f" % (S[1] / S[0]), " major axis angle %.1f deg (from +x, y down)" % math.degrees(math.atan2(U[1, 0], U[0, 0])))
print("photo ellipse ratio minor/major %.3f" % (min(A, B) / max(A, B)))
np.save("ref_fit.npy", p)
Image.fromarray((np.where(sil(p), 120, 0) + np.where(mask, 120, 0)).astype(np.uint8)).resize((W * 4, H * 4)).save("ref_fit.png")
print("body length / face radius (major semi-axis):", math.hypot(dx, dy) / max(A, B))
