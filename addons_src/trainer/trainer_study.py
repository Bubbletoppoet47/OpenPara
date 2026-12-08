"""trainer_study.py - the Trainer as a member of a Parametric Study: the LiDAR sweep (the study window of the Workbench; the logic is lidar_sweep.py, which has no window).

The Workbench wires the Parameters cell of a Trainer into the Parameters cell of a Parametric Study, as it wires the Setup of an analysis.  The study window then offers every LiDAR setting
of the Trainer as an input, the numbers of a run as outputs, and a row of its table is one run of the network:
    * the data and every setting that is not ticked are the Trainer's, as they stand when Run is pressed (the Annotator's folder is read again first, the settings are read from the window);
      the Trainer's own settings are never changed by a study
    * a row is run the way Start training runs, one row after another, with "Stop early" off; its heavy results (the model, the maps, every dot, the log) go to the output folder, and the study
      keeps only the small table of numbers (lidar_sweep has what is in the folder)
    * the Trainer's window is locked while a study runs (nothing else may train meanwhile)
The study window asks the Trainer's window for `study_member()`: this module's SweepMember, which stands where the window of an analysis stands (path, tab, host) and offers the study adapter
(study_iface's interface, as study_fea.py has it for an FEA window).  No widget is made here for a plain study: the panel of the sweep (quick fills, output folder) is in trainer_sweep_panel.py.
"""
import json
import os
import platform
import sys
import traceback
import types

import lidar_sweep as sw

KEY = "lidar_net"
POLL = 1.0                                                         # seconds between looks at a running training (a test makes it shorter)


def trainer_core():
    import trainer_core as tc
    return tc


def refusal(model_label):
    """The sentence when the Trainer's model is not the LiDAR network."""
    return (f"The Trainer's model is '{model_label}'. A sweep needs the model '{sw.SHORT_LABEL}': choose it under Model in the Trainer, then open the study again (or press Refresh inputs).")


def model_label(model_type):
    tc = trainer_core()
    return (tc.model_types().get(model_type) or {}).get("label") or str(model_type)


def default_out():
    """Where a sweep's folders go unless the person chose another place."""
    home = os.path.expanduser("~")
    docs = os.path.join(home, "Documents")
    return os.path.join(docs if os.path.isdir(docs) else home, "OpenPara LiDAR sweeps")


def report_header():
    """The lines put first in a sweep's report: the versions of the program and of the Trainer add-on, and the program's Python."""
    try:
        import version
        program = version.__version__
    except Exception:                                              # noqa: BLE001
        program = "?"
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "addon.json"), encoding="utf-8") as f:
            addon = json.load(f).get("version", "?")
    except (OSError, ValueError):
        addon = "?"
    return [f"OpenPara {program}, Trainer add-on {addon}, the program's Python {sys.version.split()[0]}, {platform.platform()}"]


class SweepTab:
    """What the study window asks of `sw.tab` (wb_multi.MultiTab calls it for every wired analysis): the adapter, the lock during a run, the states to put back after a case was shown."""

    def __init__(self, trainer):
        self.trainer = trainer
        self.config = {"out": "", "name": "", "last": "", "resume": False}          # set by the panel of the study window (it keeps them in the study file)

    def study_adapter(self):
        return TrainerSweepAdapter(self)

    def setEnabled(self, on):
        try:
            self.trainer.setEnabled(bool(on))
        except RuntimeError:                                                          # (the window was closed)
            pass

    def export_state(self):
        return {}

    def import_state(self, state):
        pass


class SweepMember:
    """Stands in for the window of an analysis (wb_multi.StudyHost keeps one per wired block): the Trainer's own window is `trainer`."""

    def __init__(self, trainer):
        self.trainer = trainer
        self.tab = SweepTab(trainer)
        self.host = types.SimpleNamespace(_restoring=False)
        self.path = getattr(trainer, "path", None)
        self.shell = None


class TrainerSweepAdapter:
    """study_iface.StudyAdapter's interface for the LiDAR network of a Trainer window."""
    key = "trainer"
    label = "LiDAR sweep"
    alone = True                                                   # a sweep runs by itself: no other analysis and no part in the same study
    has_geometry = False                                           # there is no part to change

    def __init__(self, stab):
        self.tab = stab
        self.t = stab.trainer

    # ---- what the study window shows
    def model(self):
        s = self.t.tp.settings.get("model") or {}
        return s.get("type"), s.get("size")

    def ready(self):
        t, tc = self.t, trainer_core()
        mtype, _size = self.model()
        if mtype != KEY:
            return refusal(model_label(mtype))
        if t.running() or t.preparing():
            return "The Trainer is training now. Wait until it has finished (or stop it), then run the study."
        if t.env is None:
            return "The Trainer has not found a Python to train with yet (its Setup tab shows what it is looking for)."
        problems = tc.env_problems(t.env, tc.model_types().get(KEY), "n")[0]
        if problems:
            return "The Trainer cannot train with this Python yet: " + problems[0]
        try:
            n = t.tp.lidar_counts()["frames"]
        except Exception as ex:                                    # noqa: BLE001
            return f"The Trainer's pictures could not be read: {ex}"
        if not n:
            return "None of the pictures has a LiDAR depth image: wire an Annotator that has a Gimble recording into the Trainer (or import one into it) first."
        return None

    def params(self):
        _t, size = self.model()
        return sw.study_params(self.t.tp.lidar_params(), size)

    def outputs(self):
        return [{"id": o["id"], "group": "the run", "label": o["label"], "numeric": o["numeric"]} for o in sw.OUTPUTS]

    def mesh_refinement(self):
        return None

    def set_live(self, pid, text):
        raise ValueError("The LiDAR settings are changed in the Trainer's own window.")

    def base_state(self):
        return {}

    def show(self, case):
        pass                                                       # (a case has no result to show on screen: its pictures are in its folder)

    def case_outputs(self, case, keys):
        return sw.case_outputs(case, keys)

    def extension(self):
        """The panel of the sweep that the study window adds (see trainer_sweep_panel.py); None where it is not there."""
        try:
            import trainer_sweep_panel as panel
        except ImportError:
            return None
        return panel.Extension(self.tab)

    # ---- one study run
    def begin(self, ctx, values=None):
        """The first row of a study run (main thread): the Trainer's window is read, the Annotator's folder is read again, the sweep's folder is made.  -> the state every row of the run shares.
        `values` (the first row's) says which settings the study varies."""
        if ctx.get("sweep"):
            return ctx["sweep"]
        why = self.ready()
        if why:
            raise ValueError(why)
        t = self.t
        t._model_changed()                                         # the widgets into the settings (what Start training does first)
        supply = (getattr(t, "workbench_block", None) or {}).get("supply")
        if callable(supply):
            err = supply("lidar")
            if err:
                raise ValueError(err)
        me = t._ensure_me()
        if not me:
            raise ValueError("The Trainer has no name to put on the model.")
        cfg = self.tab.config
        out = (cfg.get("out") or "").strip() or default_out()
        try:
            os.makedirs(out, exist_ok=True)
        except OSError as ex:
            raise ValueError(f"The output folder cannot be made: {out} ({ex})") from None
        if cfg.get("resume") and cfg.get("last") and os.path.isdir(os.path.join(out, cfg["last"])):
            name, resumed = cfg["last"], True
        else:
            name, resumed = sw.unique_sweep_name(out, cfg.get("name")), False
        cfg["resume"] = False                                      # (a Resume is for this run only)
        base = sw.snapshot(t.tp)
        state = {"out": out, "name": name, "resumed": resumed, "base": base, "python": t.env["python"], "me": me["name"], "tp": t.tp, "rows": 0}
        state["meta"] = {"trainer": t.title() if callable(getattr(t, "title", None)) else "Trainer", "model": sw.LIDAR_LABEL, "size_in_the_trainer": base["size"],
                         "settings_in_the_trainer": base["params"], "fixed_in_every_run": sw.ALWAYS, "data": base["data"], "python": state["python"],
                         "varied": sorted(values or {}), "rows_started_from": "the study window"}
        ctx["sweep"] = state                                       # (the folder of the sweep is made when its first run starts: a table that is refused leaves nothing behind)
        return state

    def prepare(self, values, ctx, state=None):
        """MAIN thread.  values = {setting id: text} of the ticked inputs of one row."""
        spec = {"error": None, "run": None}
        try:
            S = self.begin(ctx, values)
            sw.effective(S["base"]["params"], S["base"]["size"], values)             # refused here, in words, when a value cannot be used
        except ValueError as ex:
            spec["error"] = str(ex)
            return spec
        except Exception:                                          # noqa: BLE001
            spec["error"] = traceback.format_exc()
            return spec
        S["rows"] += 1
        label = str(ctx.get("label") or "")
        index = int(label) if label.isdigit() else S["rows"]
        vals = dict(values)

        def run(progress, cancel):
            from study_iface import StudyCancelled
            try:
                sw.begin_sweep(S["out"], S["name"], S["meta"])                       # (the first run makes the folder, sweep.json and README.txt; a resumed sweep keeps its own)
                self.tab.config["last"] = S["name"]
                rec = sw.run_case(S["tp"], vals, index=index, out_root=S["out"], sweep=S["name"], python=S["python"], me_name=S["me"], progress=progress, cancel=cancel, base=S["base"],
                                  extra={"row": label}, poll=POLL)
            except sw.Stopped:
                raise StudyCancelled() from None
            try:
                sw.update_sweep_files(S["out"], S["name"])                                # runs.csv and the sheet of maps are whole after every run
            except Exception:                                      # noqa: BLE001
                pass
            return case_of(rec)
        spec["run"] = run
        return spec


def case_of(rec):
    """The case the study keeps of a run (small: numbers and where the folder is; it is pickled into the project)."""
    keys = ("status", "error", "index", "values", "folder", "metrics", "maps", "parameters", "seconds", "pictures", "size_name", "resumed", "key")
    case = {k: rec.get(k) for k in keys}
    case["status"] = "ok" if rec.get("status") == "ok" else "failed"
    case["result"] = None
    return case
