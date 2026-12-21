import cv2, numpy as np
from skimage.morphology import skeletonize
from scipy.ndimage import distance_transform_edt
from scipy.optimize import minimize
im = cv2.imread("/mnt/user-data/uploads/145e2a22-image.png", 0)
SC = 4
big = cv2.resize(im, None, fx=SC, fy=SC, interpolation=cv2.INTER_CUBIC)
ref = (big < 110); ref[:80, :] = False
ref_sk = skeletonize(ref)
D_ref = distance_transform_edt(~ref_sk)          # distance (big px) to the reference's centre lines
H_, W_ = ref.shape


def model_edges(p, setback=True):
    OX, OY, Ux, Uy, Vx, Vy, H, FT, WA, WB, SB = p
    S = lambda u, v, z: (OX + Ux * u + Vx * v, OY + Uy * u + Vy * v - z)
    vw = 1 - (SB if setback else 0)
    faces = [
        [S(WB, 0, FT), S(WB, vw, FT), S(WB, vw, H - FT), S(WB, 0, H - FT)],
        [S(WB, 0, FT), S(1, 0, FT), S(1, 1, FT), S(WB, 1, FT)],
        [S(1, 0, 0), S(1, 1, 0), S(1, 1, FT), S(1, 0, FT)],
        [S(1, 0, H - FT), S(1, 1, H - FT), S(1, 1, H), S(1, 0, H)],
        [S(0, 0, H), S(1, 0, H), S(1, 1, H), S(0, 1, H)],
        [S(u, 0, z) for u, z in [(0, 0), (1, 0), (1, FT), (WB, FT), (WB, H - FT), (1, H - FT), (1, H), (0, H), (0, H - FT), (WA, H - FT), (WA, FT), (0, FT)]],
    ]
    cv = np.full((H_, W_), 255, np.uint8)
    for f in faces:
        pts = (np.array(f) * SC).astype(np.int32)
        cv2.fillPoly(cv, [pts], 255)
        cv2.polylines(cv, [pts], True, 0, 3)
    return cv < 128


def cost(p, setback):
    m = model_edges(p, setback)
    sk = skeletonize(m)
    D_m = distance_transform_edt(~sk)
    a = D_ref[sk].mean() if sk.any() else 1e3        # my lines lie on the picture's lines
    b = D_m[ref_sk].mean()                            # the picture's lines lie on mine
    return a + b


p0 = np.array([73, 158, 22, 11.5, 76, -42.5, 88, 7.5, 0.335, 0.665, 0.08])
for setback in (False, True):
    best = None
    x = p0.copy()
    for it in range(3):
        r = minimize(lambda q: cost(q, setback), x, method="Powell", options={"xtol": 1e-2, "ftol": 1e-3, "maxiter": 3000})
        x = r.x
    print("setback free" if setback else "flush", "cost", round(cost(x, setback), 2), np.round(x, 3))
    np.save(f"fit_{'sb' if setback else 'flush'}.npy", x)
