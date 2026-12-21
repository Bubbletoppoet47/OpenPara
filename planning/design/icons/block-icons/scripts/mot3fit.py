import sys
sys.path[:0] = ["/tmp/wear_rec/icons"]
from mot3 import *
from scipy.optimize import minimize
mask = np.load("/tmp/wear_rec/icons/ref_mask.npy"); H, W = mask.shape
def iou_for(x):
    cx, cy, rpx, L, ph, tip, rp = x
    p = dict(P, L=L, plate_h=ph, shaft_tip=tip, plate_r=rp)
    sh = silhouette(CamR(rpx, cx, cy), p)
    im = Image.new("L", (W, H), 0); ImageDraw.Draw(im).polygon(list(sh.exterior.coords), fill=1)
    m = np.array(im, bool)
    return (m & mask).sum() / (m | mask).sum()
x0 = [52.5, 103.6, 36.2, 1.97, 0.30, 1.36, 0.84]
r = minimize(lambda x: 1 - iou_for(x), x0, method="Nelder-Mead", options=dict(maxiter=1500, xatol=0.01, fatol=1e-6))
x = r.x; print("IoU %.4f  at centre (%.1f, %.1f), r = %.1f px, L = %.2f r, plate_h = %.2f r, shaft tip = %.2f r, plate_r = %.2f r" % ((1 - r.fun, *x)))
np.save("mot3fit.npy", x)
