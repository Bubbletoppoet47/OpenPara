import faulthandler; faulthandler.dump_traceback_later(290, exit=True)
"""The two smaller LiDAR network sizes (TRN-14): k "Speck" (4 channels in the first layer) and t "Tiny" (8), below Nano (16), Small (24), Medium (32) and Large (48).

What it checks: the table of widths and names and their order (no PyTorch needed: the model file's module and the names the Trainer's window offers), that every size builds with the number of
parameters worked out when it was made (a change to the network shows here), that each answers in metres between 0.3 m and the range at the size asked for, that a .oplm file of the new
sizes is written, read and loaded back as the same network, and that a short training run of each new size finishes and writes a model file that says its size.
python test_lidar_sizes.py"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
TR = os.path.join(ADD, "trainer")
sys.path.insert(0, TR)
import lidar_model as lm

TMP = tempfile.mkdtemp()
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


ok(lm.SIZES == ("k", "t", "n", "s", "m", "l"), f"the sizes, smallest first: {lm.SIZES}")
ok([lm.SIZE_NAMES[k] for k in lm.SIZES] == ["Speck", "Tiny", "Nano", "Small", "Medium", "Large"], "and their names: Speck, Tiny, Nano, Small, Medium, Large")
ok(lm.SIZE_NAMES["baseline"].startswith("Plain interpolation"), "the plain-interpolation size is still named")
cam = {"image_size": [64, 48], "camera_matrix": None, "warnings": [], "consistent": True}
for k in ("k", "t"):
    p = lm.write(os.path.join(TMP, f"{k}.oplm"), lm.make_header(k, (64, 48), (64, 48), 30.0, 0.3, camera=cam, params=1), b"w")
    h = lm.read_header(p)
    ok(h is not None and h["size"] == k and lm.describe(h).startswith("LiDAR network " + lm.SIZE_NAMES[k]), f"a file of size {k!r} is read back and described as {lm.SIZE_NAMES[k]}: {lm.describe(h)}")

try:
    import torch
except ImportError:
    print("PyTorch is not installed in this Python: the networks were not built or trained (the names above are all that was tested)")
    print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar sizes (names only, no PyTorch): all passed")
    shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(1 if FAILS else 0)

import lidar_data as ld
import lidar_net as lnet
import train_lidar_job as tj

ok(lnet.WIDTHS == {"k": 4, "t": 8, "n": 16, "s": 24, "m": 32, "l": 48}, f"the first layer's channels: {lnet.WIDTHS}")
ok(sorted(lnet.WIDTHS) == sorted(lm.SIZES) and list(lnet.WIDTHS) == list(lm.SIZES), "the network's sizes and the model file's are the same, in the same order")
PARAMS = {"k": 78628, "t": 312168, "n": 1244176, "s": 2796088, "m": 4967904, "l": 11171248}      # 64 distance ranges, as built when the sizes were made
count = {}
for k in lm.SIZES:
    m = lnet.build(k, True, ld.DMIN, 30.0, 64)
    count[k] = lnet.count_params(m)
ok(count == PARAMS, f"the parameters of every size (64 distance ranges): {count}")
ok(all(count[a] < count[b] for a, b in zip(lm.SIZES, lm.SIZES[1:])), "each size is bigger than the one before it")
with_support = {k: lnet.count_params(lnet.build(k, True, ld.DMIN, 30.0, 64, True)) for k in lm.SIZES}
ok(all(with_support[k] == PARAMS[k] + lnet.WIDTHS[k] + 1 for k in lm.SIZES), "the support answer (\"insufficient LiDAR support\") adds one 1 x 1 layer: the first layer's channels plus one parameters")
ok(count["k"] < 0.1e6 and 0.3e6 < count["t"] < 0.32e6, "Speck is under a tenth of a million parameters and Tiny about 0.31 million")

torch.manual_seed(0)
for k in ("k", "t"):
    for bins in (64, 0):
        m = lnet.build(k, True, ld.DMIN, 30.0, bins).eval()
        with torch.no_grad():
            depth = m.depth(torch.rand(2, 3, 48, 64))
        ok(tuple(depth.shape) == (2, 48, 64) and float(depth.min()) >= ld.DMIN * 0.99 and float(depth.max()) <= 30.0 * 1.01, f"size {k!r} with {'64 ranges' if bins else 'one number'} answers at the picture's size, in metres from 0.3 to 30")

# a file of a new size is loaded back as the same network
for k in ("k", "t"):
    m = lnet.build(k, True, ld.DMIN, 30.0, 64).eval()
    path = lm.write(os.path.join(TMP, f"net_{k}.oplm"), lm.make_header(k, (64, 48), (64, 48), 30.0, ld.DMIN, camera=cam, params=lnet.count_params(m), head={"type": "bins", "bins": 64, "softness": 0.1}),
                    lnet.state_bytes(m.state_dict()))
    back, header = lnet.load(path, torch.device("cpu"))
    x = torch.rand(1, 3, 48, 64)
    with torch.no_grad():
        same = torch.allclose(m.depth(x), back.depth(x), atol=1e-6)
    ok(header["size"] == k and same, f"a file of size {k!r} loads back as a network that answers the same")

# a short training run of each new size
for k in ("k", "t"):
    fd = os.path.join(TMP, "run_" + k)
    job = tj.make_selftest_job(fd, frames=16, size=k, epochs=2)
    said = []
    code = tj.run(job, say=said.append)
    res = json.load(open(os.path.join(fd, "result.json"), encoding="utf-8"))
    h = lm.read_header(res["saved"][0])
    ok(code == 0 and res["ok"] and h["size"] == k and h["params"] == PARAMS[k] + lnet.WIDTHS[k] + 1 and h["support"], f"a run of size {k!r} ({lm.SIZE_NAMES[k]}) finishes and its model file says size {h['size']!r} with {h['params']:,} parameters (the support answer is on by default)")
    ok(os.path.basename(res["saved"][0]).startswith(f"lidar_{k}_"), f"and is saved as {os.path.basename(res['saved'][0])}")

shutil.rmtree(TMP, ignore_errors=True)
print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar sizes: all passed")
sys.exit(1 if FAILS else 0)
