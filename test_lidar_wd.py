import faulthandler; faulthandler.dump_traceback_later(290, exit=True)
"""The weight decay setting of the LiDAR network (TRN-13): soft (1e-4, what every run used before the setting existed), moderate (0.01) and aggressive (0.05).

What it checks: the levels and what a made-up or missing level means (soft, always); that the training loop hands the level's number to AdamW (the optimizer is replaced by a
recorder, so the number is read from what was really passed, not from a table), that a config with no level trains exactly as before (1e-4), that the log and the result say which
level was used, and that the job takes the level from its settings, writes it into the model file's header and falls back to soft for a job saved before the setting existed.
(The dropdown of the window, and that it is saved, are in test_trainer_lidar_qt.py.)  Needs PyTorch for the training part; says so and passes nothing it did not run.
python test_lidar_wd.py"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ADD = os.path.join(HERE, "addons") if os.path.isdir(os.path.join(HERE, "addons")) else os.path.join(HERE, "addons_src")
TR = os.path.join(ADD, "trainer")
sys.path.insert(0, TR)
import json
import shutil

import lidar_data as ld

FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text, flush=True)
    if not cond:
        FAILS.append(text)


# ---------------------------------------------------------------- the levels (no PyTorch needed)
ok(ld.WEIGHT_DECAY == {"soft": 1e-4, "moderate": 1e-2, "aggressive": 5e-2}, f"the three levels and their numbers: {ld.WEIGHT_DECAY}")
ok(ld.WEIGHT_DECAY_DEFAULT == "soft" and ld.WEIGHT_DECAY["soft"] == 1e-4, "soft is the default and is exactly 1e-4, the number every run used before the setting existed")
for given, want in (("soft", "soft"), ("moderate", "moderate"), ("aggressive", "aggressive"), ("Moderate", "moderate"), ("  AGGRESSIVE ", "aggressive"), (None, "soft"), ("", "soft"),
                    ("medium", "soft"), ("hard", "soft"), (0.01, "soft"), (5e-2, "soft"), (True, "soft"), ({}, "soft")):
    ok(ld.clean_weight_decay(given) == want, f"clean_weight_decay({given!r}) is {want!r}: {ld.clean_weight_decay(given)!r}")
ok(all(ld.clean_weight_decay(k) == k for k in ld.WEIGHT_DECAY), "every level is its own clean value")
ok(sorted(ld.WEIGHT_DECAY.values()) == [ld.WEIGHT_DECAY[k] for k in ("soft", "moderate", "aggressive")], "the levels get stronger in the order soft, moderate, aggressive")

try:
    import torch
except ImportError:
    print("PyTorch is not installed in this Python: the training loop and the job were not run (the levels above are all that was tested)")
    print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar weight decay (levels only, no PyTorch): all passed")
    sys.exit(1 if FAILS else 0)

import lidar_model as lm
import lidar_net as lnet
import train_lidar_job as tj

TMP = tempfile.mkdtemp()
folder = os.path.join(TMP, "run")
job = tj.make_selftest_job(folder, frames=16, size="n", epochs=1)
fr = json.load(open(os.path.join(folder, "lidar", "frames.json"), encoding="utf-8"))
rows_t, rows_v = fr["train"], fr["val"]
pw, ph = ld.net_size(64, 48, 64)
cfg = {"size": "n", "width": pw, "height": ph, "range_m": 30.0, "epochs": 1, "batch": 4, "lr": 3e-3, "seed": 0, "workers": 0, "patience": 0, "probe": 0}

# ---------------------------------------------------------------- what AdamW is given
REAL = torch.optim.AdamW
seen = []


class Recorder(REAL):
    """The real AdamW, which also remembers the weight decay and the learning rate it was built with."""

    def __init__(self, params, lr=1e-3, **kw):
        seen.append({"weight_decay": kw.get("weight_decay"), "lr": lr})
        super().__init__(params, lr=lr, **kw)


torch.optim.AdamW = Recorder
try:
    logs, results = {}, {}
    for name, extra, want in (("no level", {}, "soft"), ("soft", {"weight_decay": "soft"}, "soft"), ("moderate", {"weight_decay": "moderate"}, "moderate"),
                              ("aggressive", {"weight_decay": "aggressive"}, "aggressive"), ("a made-up level", {"weight_decay": "extreme"}, "soft"), ("None", {"weight_decay": None}, "soft")):
        del seen[:]
        logs[name] = []
        results[name] = lnet.train(rows_t, rows_v, dict(cfg, **extra), log=logs[name].append)
        got = seen[0]["weight_decay"] if seen else None
        ok(len(seen) == 1 and got == ld.WEIGHT_DECAY[want] and abs(seen[0]["lr"] - 3e-3) < 1e-12,
           f"{name}: AdamW is built once with weight_decay {ld.WEIGHT_DECAY[want]:g} ({want}) and the learning rate of the settings: {seen}")
        ok(results[name]["weight_decay"] == want, f"{name}: the result says {want!r}: {results[name]['weight_decay']!r}")
        line = [s for s in logs[name] if s.startswith("weight decay:")]
        ok(len(line) == 1 and f"{want} ({ld.WEIGHT_DECAY[want]:g})" in line[0], f"{name}: the log says which level was used: {line}")
finally:
    torch.optim.AdamW = REAL

ok(seen and REAL is torch.optim.AdamW, "the recorder is removed again")

# ---------------------------------------------------------------- the level changes the network, and soft is what it was
res_soft = lnet.train(rows_t, rows_v, dict(cfg, weight_decay="soft"), log=lambda _s: None)
res_old = lnet.train(rows_t, rows_v, dict(cfg), log=lambda _s: None)
same = all(bool(torch.equal(res_soft["state"][k], res_old["state"][k])) for k in res_soft["state"])
ok(same, "soft gives exactly the same network as a config with no level (the same seed): a run made before the setting existed is repeated by soft")
res_agg = lnet.train(rows_t, rows_v, dict(cfg, weight_decay="aggressive"), log=lambda _s: None)
differs = any(not bool(torch.equal(res_soft["state"][k], res_agg["state"][k])) for k in res_soft["state"] if res_soft["state"][k].dtype.is_floating_point)
ok(differs, "aggressive does change the network that is trained (the same seed and data)")


def norm(state):
    return float(sum(float((v.float() ** 2).sum()) for k, v in state.items() if k.endswith("weight") and v.dim() == 4) ** 0.5)


ok(norm(res_agg["state"]) < norm(res_soft["state"]), f"and the convolution weights end smaller with aggressive than with soft: {norm(res_agg['state']):.4f} against {norm(res_soft['state']):.4f}")

# ---------------------------------------------------------------- the job
for name, params, want in (("default (a job saved before the setting)", {}, "soft"), ("soft", {"weight_decay": "soft"}, "soft"), ("moderate", {"weight_decay": "moderate"}, "moderate"),
                           ("aggressive", {"weight_decay": "aggressive"}, "aggressive"), ("a made-up level", {"weight_decay": "heavy"}, "soft")):
    fd = os.path.join(TMP, "job_" + name.split()[0])
    jb = tj.make_selftest_job(fd, frames=16, size="n", epochs=1)
    jb["params"] = dict(jb["params"], **params)
    said = []
    code = tj.run(jb, say=said.append)
    res = json.load(open(os.path.join(fd, "result.json"), encoding="utf-8"))
    hh = lm.read_header(res["saved"][0])
    ok(code == 0 and res["ok"] and hh["trained"]["weight_decay"] == want, f"the job with {name}: the model file's header says {want!r}: {hh['trained'].get('weight_decay')!r}")
ok(tj.DEFAULTS["weight_decay"] == "soft", "the job's own default is soft")

shutil.rmtree(TMP, ignore_errors=True)
print("FAILED: " + "; ".join(FAILS) if FAILS else "lidar weight decay: all passed")
sys.exit(1 if FAILS else 0)
