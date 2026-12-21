import numpy as np, math
from PIL import Image, ImageDraw
from scipy.optimize import minimize
im = Image.open("/mnt/user-data/uploads/df0ada96-image.png").convert("RGB")
a = np.array(im).astype(int)
# the photo: white background; the motor is dark navy with a light grey shaft
dist_white = 255 * 3 - a.sum(axis=2)
mask = dist_white > 150          # anything clearly not white
ys, xs = np.nonzero(mask)
print("size", im.size, "mask bbox x", xs.min(), xs.max(), "y", ys.min(), ys.max(), "area", mask.sum())
Image.fromarray((mask * 255).astype(np.uint8)).resize((im.width * 4, im.height * 4)).save("ref_mask.png")
np.save("ref_mask.npy", mask)
