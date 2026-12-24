import faulthandler; faulthandler.dump_traceback_later(280, exit=True)
"""lidar_net.Frames and lidar_net.train with the Trainer's distortions (needs PyTorch; without it the test says so and passes nothing it did not run).

What it checks: with no distortions a training picture gets the built-in small colour change and a held-out picture none; with distortions the built-in change is replaced (every change at its
no-change value gives the picture exactly as it is), a vertical shift moves the picture and its dots, weights and far flags together and the shifted-in rows hold no dots, brightness, haze
and noise change the picture, held-out pictures are never changed even when settings are given, the same seed gives the same changes and another seed other ones, two workers do not make
the same changes, and a short training run logs what is done (distortions on or off) and records the settings in the model's header.
What this cannot show: the settings page (test_trainer_lidar_qt.py) or whether the changes help a real model.
python test_lidar_net_distort.py"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
TR_DIR = os.path.join(ADD, "trainer")
sys.path[:0] = [TR_DIR, os.path.join(ADD, "annotator", "app")]
try:
    import torch
except ImportError:
    print("PyTorch is not installed in this Python: the training pictures and the training loop were not run (nothing here is tested without it)")
    sys.exit(0)
import json

import numpy as np

import lidar_data as ld
import lidar_net as lnet
import train_lidar_job as tj


# Windows starts each worker process of a DataLoader by running this file again (as "__mp_main__"): the imports above are all a worker needs,
# the test itself runs only in the process that was started.
if __name__ == "__main__":
    FAILS = []


    def ok(cond, text):
        print(("ok   " if cond else "FAIL ") + text, flush=True)
        if not cond:
            FAILS.append(text)


    NEUTRAL = {"brightness": (1.0, 1.0), "contrast": (1.0, 1.0), "saturation": (1.0, 1.0), "blur_radius": (0.0, 0.0), "blur_chance": 0.0, "noise_sigma": (0.0, 0.0), "jpeg_quality": (100, 100)}


    def cfg_of(share=1.0, haze=(0.0, 0.0), shift=(0.0, 0.0), **ranges):
        return {"share": share, "ranges": dict(NEUTRAL, **ranges), "haze": haze, "shift": shift}


    TMP = tempfile.mkdtemp()
    folder = os.path.join(TMP, "run")
    tj.make_selftest_job(folder, frames=16, size="n", epochs=2)
    fr = json.load(open(os.path.join(folder, "lidar", "frames.json"), encoding="utf-8"))
    rows_t, rows_v = fr["train"], fr["val"]
    pw, ph = ld.net_size(64, 48, 64)
    cal = ld.calibrate_weights([tj.frame_of(r) for r in rows_t], pw, ph, 30.0)

    # nothing in these checks wants a mirror: the mirror's own coin is made to land on "no mirror"
    real_random = lnet.random.random
    lnet.random.random = lambda: 0.9
    try:
        plain = lnet.Frames(rows_t, pw, ph, 30.0, False, cal)
        base = [plain[i] for i in range(len(plain))]
        built_in = lnet.Frames(rows_t, pw, ph, 30.0, True, cal)
        b0 = built_in[0]
        ok(not torch.equal(b0[0], base[0][0]) and torch.equal(b0[1], base[0][1]) and torch.equal(b0[2], base[0][2]), "no distortions: a training picture has the built-in small colour change, its target is untouched")

        ident = lnet.Frames(rows_t, pw, ph, 30.0, True, cal, cfg_of())
        same = all(torch.equal(ident[i][0], base[i][0]) and all(torch.equal(ident[i][j], base[i][j]) for j in (1, 2, 3, 4)) for i in range(len(base)))
        ok(same, "distortions on with every change at its no-change value: the built-in colour change is gone too, the picture and target are exactly as they were")

        held = lnet.Frames(rows_t, pw, ph, 30.0, False, cal, cfg_of(shift=(0.2, 0.2), haze=(0.5, 0.5)))
        ok(all(torch.equal(held[i][0], base[i][0]) for i in range(len(base))), "a held-out (not training) set is never changed, even when settings are given")

        k = int(round(0.1 * ph))
        sh = lnet.Frames(rows_t, pw, ph, 30.0, True, cal, cfg_of(shift=(0.1, 0.1)))
        good = True
        for i in range(len(base)):
            img, ln, mask, far, wt = sh[i]
            bi, bln, bmask, bfar, bwt = base[i]
            good &= bool(torch.allclose(img[:, k:], bi[:, :ph - k])) and bool(torch.equal(mask[k:], bmask[:ph - k])) and bool(torch.equal(far[k:], bfar[:ph - k]))
            good &= bool(torch.allclose(wt[k:], bwt[:ph - k])) and bool(torch.allclose(ln[k:][bmask[:ph - k]], bln[:ph - k][bmask[:ph - k]])) and not bool(mask[:k].any()) and not bool(wt[:k].any())
            good &= bool(((wt > 0) == mask).all())
        ok(good, f"a shift of {k} rows (0.1 of {ph}): the picture, the dots' targets, the far flags and the weights all moved down together, the new top rows hold no dots, the weight is above 0 exactly at the dots")
        ok(sum(int(sh[i][2].sum()) for i in range(len(base))) < sum(int(b[2].sum()) for b in base) or k == 0, "dots pushed out of the bottom are lost")

        dark = lnet.Frames(rows_t, pw, ph, 30.0, True, cal, cfg_of(brightness=(0.5, 0.5)))
        ok(abs(float(dark[0][0].mean()) / float(base[0][0].mean()) - 0.5) < 0.06, "brightness 0.5 halves the light of the picture")
        hz = lnet.Frames(rows_t, pw, ph, 30.0, True, cal, cfg_of(haze=(0.6, 0.6)))
        ok(float(hz[0][0].std()) < float(base[0][0].std()) * 0.6, "haze 0.6 takes most of the contrast out of the picture")
        ns = lnet.Frames(rows_t, pw, ph, 30.0, True, cal, cfg_of(noise_sigma=(15.0, 15.0)))
        ok(float((ns[0][0] - base[0][0]).abs().mean()) > 0.02, "noise changes the picture")
        half = lnet.Frames(rows_t * 8, pw, ph, 30.0, True, cal, cfg_of(share=0.5, brightness=(0.5, 0.5)))
        n_dark = sum(1 for i in range(len(half)) if float(half[i][0].mean()) < 0.8 * float(base[i % len(base)][0].mean()))
        ok(0.3 * len(half) < n_dark < 0.7 * len(half), f"a share of 0.5 changes about half of the pictures ({n_dark} of {len(half)})")

        c = cfg_of(share=1.0, haze=(0.0, 0.5), shift=(-0.1, 0.1), brightness=(0.7, 1.3), noise_sigma=(0.0, 10.0))
        d1, d2, d3 = lnet.Frames(rows_t, pw, ph, 30.0, True, cal, c, seed=4), lnet.Frames(rows_t, pw, ph, 30.0, True, cal, c, seed=4), lnet.Frames(rows_t, pw, ph, 30.0, True, cal, c, seed=5)
        a1, a2, a3 = [d1[i % len(d1)] for i in range(6)], [d2[i % len(d2)] for i in range(6)], [d3[i % len(d3)] for i in range(6)]
        ok(all(torch.equal(x[0], y[0]) and torch.equal(x[2], y[2]) for x, y in zip(a1, a2)), "the same seed makes the same changes")
        ok(not all(torch.equal(x[0], y[0]) for x, y in zip(a1, a3)), "another seed makes other changes")
        first, again = d1[0][0], d1[0][0]
        ok(not torch.equal(first, again), "a picture loaded again gets new changes (so each epoch sees different ones)")
    finally:
        lnet.random.random = real_random

    # ---------------------------------------------------------------- the workers do not make the same changes
    loader = torch.utils.data.DataLoader(lnet.Frames(rows_t[:2] * 4, pw, ph, 30.0, True, cal, cfg_of(noise_sigma=(10.0, 10.0)), seed=1), batch_size=1, shuffle=False, num_workers=2)
    imgs = [b[0][0] for b in loader]
    noises = [imgs[i] - imgs[i % 2] for i in range(2, 8)]
    ok(len(imgs) == 8 and all(float(n.abs().mean()) > 1e-4 for n in noises), "with two workers the same picture comes out different every time: the workers do not repeat each other's changes")

    # ---------------------------------------------------------------- a short training run
    cfg = {"size": "n", "width": pw, "height": ph, "range_m": 30.0, "epochs": 2, "batch": 4, "lr": 3e-3, "seed": 0, "workers": 0, "patience": 0}
    log_off, log_on = [], []
    r_off = lnet.train(rows_t, rows_v, dict(cfg), log=log_off.append)
    dist = cfg_of(share=0.7, haze=(0.0, 0.3), shift=(-0.05, 0.05), brightness=(0.7, 1.3), noise_sigma=(0.0, 8.0))
    r_on = lnet.train(rows_t, rows_v, dict(cfg, distortions=dist), log=log_on.append)
    t_off, t_on = "\n".join(log_off), "\n".join(log_on)
    ok("distortions are off" in t_off and "built in" in t_off, "without distortions the log says the built-in small colour change is used")
    ok("distortions on, 70 % of the pictures are changed" in t_on and "vertical shift -5.0 % to +5.0 % of the height" in t_on and "haze 0.00 to 0.30" in t_on and "brightness 0.70 to 1.30" in t_on
       and "noise 0.0 to 8.0" in t_on and "contrast" not in t_on.split("changes:")[1].split("\n")[0], "with them the log says the share and lists the changes that are on (and not those at their no-change value)")
    ok(all(np.isfinite(r["loss"]) for r in r_on["history"]) and r_on["scores"]["n"] == r_off["scores"]["n"] and r_on["best_epoch"] in (1, 2), "a run with distortions trains (finite loss) and is held out on the same dots")
    ok(abs(r_on["history"][0]["loss"] - r_off["history"][0]["loss"]) > 1e-6, "the distortions change what the network trains on")

    # ---------------------------------------------------------------- the job passes the settings on and the model records them
    import subprocess

    JOB = os.path.join(TR_DIR, "train_lidar_job.py")
    for name, dist_cfg in (("with", {"share": 0.5, "ranges": {"brightness": [0.8, 1.2]}, "haze": [0.0, 0.2], "shift": [-0.02, 0.02]}), ("without", None)):
        folder2 = os.path.join(TMP, "job_" + name)
        tj.make_selftest_job(folder2, frames=16, size="n", epochs=1)
        job_path = os.path.join(folder2, "job.json")
        j = json.load(open(job_path, encoding="utf-8"))
        j["distortions"] = dist_cfg
        j["lib_dir"] = os.path.join(ADD, "annotator", "app")
        json.dump(j, open(job_path, "w", encoding="utf-8"))
        p = subprocess.run([sys.executable, JOB, job_path], capture_output=True, text=True, timeout=250, cwd=TMP)
        out = p.stdout + p.stderr
        res = json.load(open(os.path.join(folder2, "result.json"), encoding="utf-8"))
        ok(p.returncode == 0 and res.get("ok"), f"the job {name} distortions runs to the end")
        if dist_cfg:
            ok("distortions on, 50 % of the pictures are changed" in out and "brightness 0.80 to 1.20" in out and "haze 0.00 to 0.20" in out, "the job's log lists the distortions it was given")
        else:
            ok("distortions are off" in out, "the job's log says distortions are off when it was given none")
        import lidar_model as lm
        header = lm.read_header(res["best"])
        ok(header["trained"].get("distortions") == dist_cfg, f"the model's header records the distortions of the run ({'the settings' if dist_cfg else 'none'})")

    import shutil
    shutil.rmtree(TMP, ignore_errors=True)
    print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar network with distortions: all passed")
    sys.exit(1 if FAILS else 0)
