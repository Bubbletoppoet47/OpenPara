import cv2, numpy as np
from skimage.morphology import skeletonize
from scipy.ndimage import distance_transform_edt
from scipy.optimize import minimize
im = cv2.imread("/mnt/user-data/uploads/145e2a22-image.png", 0)
SC = 4
big = cv2.resize(im, None, fx=SC, fy=SC, interpolation=cv2.INTER_CUBIC)
ref = (big < 110); ref[:80, :] = False
ref_sk = skeletonize(ref)
D_ref = distance_transform_edt(~ref_sk)
H_, W_ = ref.shape
NAMES = "OX OY Ux Uy Vx Vy H FTt FTb WA WB SB BL BR".split()


def faces_of(p):
    OX, OY, Ux, Uy, Vx, Vy, H, FTt, FTb, WA, WB, SB, BL, BR = p
    S = lambda u, v, z: (OX + Ux * u + Vx * v, OY + Uy * u + Vy * v - z)
    vw = 1 - SB
    return [
        [S(WB, 0, FTb), S(WB, vw, FTb), S(WB, vw, H - FTt), S(WB, 0, H - FTt)],
        [S(WB, 0, FTb), S(BR, 0, FTb), S(BR, 1, FTb), S(WB, 1, FTb)],
        [S(BR, 0, 0), S(BR, 1, 0), S(BR, 1, FTb), S(BR, 0, FTb)],
        [S(1, 0, H - FTt), S(1, 1, H - FTt), S(1, 1, H), S(1, 0, H)],
        [S(0, 0, H), S(1, 0, H), S(1, 1, H), S(0, 1, H)],
        [S(u, 0, z) for u, z in [(BL, 0), (BR, 0), (BR, FTb), (WB, FTb), (WB, H - FTt), (1, H - FTt), (1, H), (0, H), (0, H - FTt), (WA, H - FTt), (WA, FTb), (BL, FTb)]],
    ]


def edges(p):
    cv = np.full((H_, W_), 255, np.uint8)
    for f in faces_of(p):
        pts = (np.array(f) * SC).astype(np.int32)
        cv2.fillPoly(cv, [pts], 255); cv2.polylines(cv, [pts], True, 0, 3)
    return cv < 128


def cost(p):
    sk = skeletonize(edges(p))
    if not sk.any(): return 1e3
    return D_ref[sk].mean() + distance_transform_edt(~sk)[ref_sk].mean()


if __name__ == "__main__":
    b = np.load("fit_sb.npy")   # OX OY Ux Uy Vx Vy H FT WA WB SB
    x = np.array([b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7], b[7], b[8], b[9], b[10], -0.1, 1.2])
    for it in range(4):
        r = minimize(cost, x, method="Powell", options={"xtol": 1e-2, "ftol": 1e-3, "maxiter": 5000}); x = r.x
    print("cost", round(cost(x), 2))
    print({n: round(float(v), 3) for n, v in zip(NAMES, x)})
    np.save("fit_bw.npy", x)
