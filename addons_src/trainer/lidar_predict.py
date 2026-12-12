"""lidar_predict.py - the depth map of a LiDAR network for some pictures.  Run by the Trainer's heat-map viewer in the training Python (the one with PyTorch), because the Python
that shows the window may not have it:

    python lidar_predict.py MODEL.oplm OUT_DIR PICTURE [PICTURE ...]

A PICTURE that starts with @ is a text file with one picture path on each line (a whole recording is more pictures than a command line can hold): its lines are the pictures, in order.
For each picture it writes OUT_DIR/<number>.npy (float32, (h, w) metres, at the network's own size) and prints one line of JSON: {"picture", "map", "w", "h", "range_m"}.  A network that also
says where it cannot tell ("insufficient LiDAR support") gets a second file, OUT_DIR/<number>_support.npy (float16, the same shape, the chance from 0 to 1 that the cell has support), and the
line also says {"support": that path, "threshold": the chance below which a cell is blank}; the .npy of metres is the same as without it (the network's guess even where it is blank), and
the one who shows it blanks the cells (lidar_data.blank_map).  A picture that cannot be read prints {"picture", "error"} and the others go on.  Exit 0 when it ran, 2 when PyTorch is not installed (one line says so), 1 when the model file cannot be used.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


import job_common  # noqa: E402,F401 - OpenPara's own Python ignores PYTHONPATH: importing it puts the PyTorch the Trainer downloaded (OPARA_TRAIN_SITE) on the path, as the training jobs do


def pictures_of(args):
    """The pictures the command line names: a plain argument is one, an argument that starts with @ is a file with one path on each line (blank lines are skipped)."""
    out = []
    for a in args:
        if a.startswith("@") and len(a) > 1:
            with open(a[1:], encoding="utf-8") as f:
                out += [ln.rstrip("\r\n") for ln in f if ln.strip()]
        else:
            out.append(a)
    return out


def main(argv):
    if len(argv) < 4:
        print("usage: lidar_predict.py MODEL.oplm OUT_DIR PICTURE [PICTURE ...]")
        return 1
    model_path, out_dir = argv[1], argv[2]
    try:
        pictures = pictures_of(argv[3:])
    except OSError as e:
        print(f"The list of pictures could not be read: {e}")
        return 1
    try:
        import torch  # noqa: F401
    except ImportError as e:
        print(f"PyTorch is not installed in this Python ({e}), so the network cannot be run. The plain interpolation of the dots does not need it.")
        return 2
    import numpy as np
    import lidar_net as lnet
    try:
        model, header = lnet.load(model_path)
    except Exception as e:  # noqa: BLE001
        print(f"The network file could not be used: {type(e).__name__}: {e}")
        return 1
    os.makedirs(out_dir, exist_ok=True)
    for k, pic in enumerate(pictures):
        try:
            m, p = lnet.predict_both(model, header, pic)
            m = np.asarray(m, np.float32)
            path = os.path.join(out_dir, f"{k}.npy")
            np.save(path, m)
            line = {"picture": pic, "map": path, "w": int(m.shape[1]), "h": int(m.shape[0]), "range_m": header["range_m"]}
            if p is not None:
                line["support"] = os.path.join(out_dir, f"{k}_support.npy")
                line["threshold"] = lnet.threshold_of(header)
                np.save(line["support"], np.asarray(p, np.float16))
            print(json.dumps(line), flush=True)
        except Exception as e:  # noqa: BLE001
            print(json.dumps({"picture": pic, "error": f"{type(e).__name__}: {e}"}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
