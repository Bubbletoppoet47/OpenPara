import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path[:0] = ["/home/claude/openpara", "/tmp/wear_rec/icons"]
import numpy as np, cv2
from skimage.morphology import skeletonize
from scipy.ndimage import distance_transform_edt
from scipy.optimize import minimize
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor, QFont, QPen, QPolygonF
from PyQt6.QtCore import Qt, QRect, QPointF
app = QApplication([])
import icon_kit
icon_kit._ensure()
C30 = np.cos(np.radians(30)); S30 = 0.5

# A true I-beam in true isometric: equal flanges, web centred, everything flush.  Sizes from the picture (its own pixels).
W, L, H, TF, TW = 24.5, 87.7, 89.7, 6.2, 6.8


def faces(OX, OY, k=1.0, W=W, L=L, H=H, TF=TF, TW=TW):
    w, l, h, tf, tw = W * k, L * k, H * k, TF * k, TW * k
    a, b = (w - tw) / 2, (w + tw) / 2
    S = lambda u, v, z: (OX + C30 * (u + v), OY + S30 * (u - v) - z)
    return [
        [S(b, 0, tf), S(b, l, tf), S(b, l, h - tf), S(b, 0, h - tf)],                          # web, the long face
        [S(b, 0, tf), S(w, 0, tf), S(w, l, tf), S(b, l, tf)],                                  # bottom flange, upper face
        [S(w, 0, 0), S(w, l, 0), S(w, l, tf), S(w, 0, tf)],                                    # bottom flange, outer side
        [S(w, 0, h - tf), S(w, l, h - tf), S(w, l, h), S(w, 0, h)],                            # top flange, outer side
        [S(0, 0, h), S(w, 0, h), S(w, l, h), S(0, l, h)],                                      # top flange, upper face
        [S(u, 0, z) for u, z in [(0, 0), (w, 0), (w, tf), (b, tf), (b, h - tf), (w, h - tf), (w, h), (0, h), (0, h - tf), (a, h - tf), (a, tf), (0, tf)]],   # the I
    ]


# ---- place it on the picture: only position and size are fitted (3 numbers); the shape is not touched
im = cv2.imread("/mnt/user-data/uploads/145e2a22-image.png", 0)
SC = 4
big = cv2.resize(im, None, fx=SC, fy=SC, interpolation=cv2.INTER_CUBIC)
ref = (big < 110); ref[:80, :] = False
ref_sk = skeletonize(ref); D_ref = distance_transform_edt(~ref_sk); Hh, Ww = ref.shape


def edges(fs):
    cv = np.full((Hh, Ww), 255, np.uint8)
    for f in fs:
        pts = (np.array(f) * SC).astype(np.int32)
        cv2.fillPoly(cv, [pts], 255); cv2.polylines(cv, [pts], True, 0, 3)
    return cv < 128


def cost(q):
    sk = skeletonize(edges(faces(q[0], q[1], q[2])))
    return (D_ref[sk].mean() + distance_transform_edt(~sk)[ref_sk].mean()) / SC / 2     # mean gap in picture pixels


if __name__ == "__main__":
    x = np.array([75.0, 158.0, 1.0])
    for it in range(3):
        x = minimize(cost, x, method="Powell", options={"xtol": 1e-3, "ftol": 1e-4}).x
    print("place", np.round(x, 3), "mean gap (picture px)", round(cost(x), 2))
    np.save("/tmp/wear_rec/icons/acc_place.npy", x)
