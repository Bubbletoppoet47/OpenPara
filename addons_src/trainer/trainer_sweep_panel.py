"""trainer_sweep_panel.py - what the study window adds when a Trainer's LiDAR network is wired into it (the panel of a sweep).

The study window (parametric/study_tab.py) asks its adapter for an `extension()`; the Trainer's adapter (trainer_study.py) offers this Extension, and no other study has one.  It adds:
    * a panel above the table of design points: the quick fill (size buttons, lists for Epochs, Train on and Score on), the output folder and the sweep's name
    * a Resume unfinished button under Run
It keeps what was typed in the study file (StudyData.sweep), switches Run off while the Train on and Score on lists cannot be paired, and says in words where a run's folder is when its row is clicked.
What a run does is in trainer_study.py and lidar_sweep.py; this module only fills the table and holds the folder settings (they are SweepTab.config, the same dict as StudyData.sweep).
"""
import os

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QToolButton, QVBoxLayout

import lidar_sweep as sw
import study_core as core
import trainer_study as ts

DEFAULT = {"sizes": [], "epochs": "", "train": "", "score": "", "out": "", "name": "", "last": "", "resume": False}
FIRST_INPUTS = ("size", "epochs", "stride_train", "stride_val")                 # ticked in a new sweep study (Seed and the rest are offered, not ticked)
NOTE = "color:#53647c; font-size:11px;"
RED = "color:#b00020; font-size:11px;"
AMBER = "color:#a05000; font-size:11px;"
REPORT_NOTE = "One text about the last sweep (what was set, every run, its numbers and files, and what looks wrong) to paste into a message."


def entries(text, pid):
    """(count, None) of a list typed for the setting `pid`, or (None, the sentence) when an entry cannot be used; an empty text is (0, None)."""
    if not str(text).strip():
        return 0, None
    try:
        return len(sw.parse_list(text, pid)), None
    except ValueError as ex:
        return None, str(ex)


class Extension:
    key = "lidar_sweep"

    def __init__(self, sweep_tab):
        self.sweep = sweep_tab                 # trainer_study.SweepTab (its .config is the dict the adapter reads: out, name, last, resume)
        self.prefix = ""                       # the letter of the Trainer's block in the study's ids ("B/"), set by the Workbench's adapter
        self.study = None
        self.state = None
        self.busy = False
        self.box = None
        self.b_resume = None

    # ------------------------------------------------------------------ what the study window calls
    def same_as(self, other):
        return isinstance(other, Extension) and other.sweep is self.sweep

    def adopt(self, other):
        self.prefix = other.prefix

    def attach(self, study):
        self.study = study
        self.build()
        study.top_layout.insertWidget(0, self.box)
        study.runbar_layout.insertWidget(2, self.b_resume)
        self.bind()

    def detach(self):
        for w in (self.box, self.b_resume):
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.box = self.b_resume = None
        if self.study is not None and self.study.ext is self:
            self.study.ext = None
        self.study = None

    def refresh(self):
        """The study was refreshed: another study may be on screen now (its own panel state), the Run buttons are looked at again."""
        if self.study is None:
            return
        if self.study.data.sweep is not self.state:
            self.bind()
        else:
            self.update_buttons()

    def blocked(self):
        """The sentence that switches Run off, or None: Train on and Score on are both typed and cannot be paired."""
        st = self.state or {}
        if str(st.get("train", "")).strip() and str(st.get("score", "")).strip():
            try:
                sw.paired(st["train"], st["score"])
            except ValueError as ex:
                return str(ex)
        return None

    def set_busy(self, on):
        self.busy = bool(on)
        if self.box is not None:
            self.box.setEnabled(not on)
            if on:
                self.lbl_report.setText(REPORT_NOTE)                # (a report copied before is not this sweep's)
        self.update_buttons()

    def run_finished(self, stopped):
        self.refresh_warn()
        self.update_buttons()

    def case_note(self, case, full):
        """What a click on a row of the results says (the run's folder), or None for a row that has nothing of its own to say."""
        label = case.get("label")
        status = case.get("status")
        if status == "ok":
            mine = ((full or {}).get("parts") or {}).get(self.prefix.rstrip("/")) or full or {}          # (the study keeps a case as {"parts": {block letter: that block's case}})
            folder = mine.get("folder")
            if not folder:
                return None
            there = "" if os.path.isdir(folder) else " (the folder is not there any more)"
            return (f"Run {label} is in {folder}{there}. Its model, maps (error_map.png and maps.npz), every dot and its log are in it; the sweep's runs.csv and maps_sheet.png are one folder up.")
        if status == "failed":
            lines = [x for x in str(case.get("error") or "").strip().splitlines() if x.strip()]
            return f"Run {label} did not finish: " + (lines[-1].strip() if lines else "no reason was given.")
        return None

    # ------------------------------------------------------------------ the state
    def bind(self):
        """Takes the study on screen's own state (made when the panel is first used with it); a study that has none yet gets the usual ticks."""
        s = self.study
        st = s.data.sweep
        fresh = not st
        for k, v in DEFAULT.items():
            st.setdefault(k, list(v) if isinstance(v, list) else v)
        self.state = st
        self.sweep.config = st                              # the adapter reads the output folder, the name and Resume from here, and writes the sweep it made into "last"
        if fresh:
            self.first_time()
        self.load_widgets()

    def first_time(self):
        """A new sweep study: the inputs a sweep is usually about are ticked (Seed is offered, not ticked), the outputs are the two errors and the time, and the table starts with the Trainer as it is."""
        s = self.study
        ids = [self.prefix + k for k in FIRST_INPUTS if self.prefix + k in s.desc]
        outs = {o["id"] for o in s.outs}
        s.data.checked = ids
        s.data.out_checked = [self.prefix + o for o in sw.OUT_DEFAULT if self.prefix + o in outs]
        s.data.rows = [s.fresh_row()]
        s.mark()

    def set_state(self, key, value):
        self.state[key] = value
        self.study.mark()

    # ------------------------------------------------------------------ the widgets
    @staticmethod
    def note(text, style=NOTE):
        lb = QLabel(text)
        lb.setWordWrap(True)
        lb.setStyleSheet(style)
        return lb

    def build(self):
        box = QFrame()
        box.setObjectName("sweeppanel")
        box.setStyleSheet("QFrame#sweeppanel { border:1px solid #cfd6e0; border-radius:4px; }")
        v = QVBoxLayout(box)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(4)
        title = QLabel("<b>LiDAR sweep</b>")
        v.addWidget(title)
        v.addWidget(self.note("Every run uses the data and the settings in the Trainer as they are when Run is pressed; an input that is not ticked stays at the Trainer's value. "
                              "Stop early is off for every run: each one goes the whole way."))
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(3)
        g.addWidget(QLabel("Size"), 0, 0)
        row = QHBoxLayout()
        row.setSpacing(3)
        self.size_btns = {}
        for _k, name in sw.SIZE_CHOICES:
            b = QToolButton()
            b.setText(name)
            b.setCheckable(True)
            b.setToolTip(f"Try the size {name}.")
            b.setStyleSheet("QToolButton { border:1px solid #b7c0cc; border-radius:3px; padding:2px 9px; background:#ffffff; color:#27364d; }"
                            "QToolButton:hover { border-color:#53647c; }"
                            "QToolButton:checked { background:#12807f; border-color:#12807f; color:#ffffff; }"
                            "QToolButton:disabled { color:#9aa5b5; background:#f0f2f5; }")
            b.toggled.connect(lambda _on, self=self: self.sizes_changed())
            row.addWidget(b)
            self.size_btns[name] = b
        row.addStretch(1)
        g.addLayout(row, 0, 1, 1, 5)
        self.ed = {}
        self.cnt = {}
        for col, (key, label, pid, tip) in enumerate((("epochs", "Epochs", "epochs", "How many epochs each run trains, for example 20, 50, 100."),
                                                      ("train", "Train on (one in N)", "stride_train", "Train on one picture in N: 1 means every picture, 10 one in ten."),
                                                      ("score", "Score on (one in N)", "stride_val", "Score on one held-out picture in N."))):
            g.addWidget(QLabel(label), 1, col * 2)
            e = QLineEdit()
            e.setPlaceholderText("1, 10, 50" if key == "train" else "2, 22, 80" if key == "score" else "20, 50")
            e.setToolTip(tip)
            e.textChanged.connect(lambda text, key=key: self.text_changed(key, text))
            g.addWidget(e, 2, col * 2, 1, 2)
            c = QLabel("")
            c.setStyleSheet(NOTE)
            g.addWidget(c, 3, col * 2, 1, 2)
            self.ed[key], self.cnt[key] = e, c
        v.addLayout(g)
        v.addWidget(self.note("Entries are separated by commas. 1 means every picture. Train on and Score on pair by position (the first with the first, and so on), so they need the same number of "
                              "entries. Runs with a different Score on are scored on different pictures: compare their errors with care."))
        row = QHBoxLayout()
        self.b_fill = QPushButton("Fill table")
        self.b_fill.setToolTip("Replaces the table below with every combination of the sizes, the Epochs and the Train on / Score on pairs.")
        self.b_fill.clicked.connect(lambda _c=False: self.fill())
        row.addWidget(self.b_fill)
        self.lbl_makes = QLabel("")
        self.lbl_makes.setStyleSheet(NOTE)
        row.addWidget(self.lbl_makes, 1)
        v.addLayout(row)
        self.lbl_problem = self.note("", RED)
        v.addWidget(self.lbl_problem)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color:#cfd6e0;")
        v.addWidget(line)
        g = QGridLayout()
        g.setHorizontalSpacing(6)
        g.addWidget(QLabel("Output folder"), 0, 0)
        self.ed_out = QLineEdit()
        self.ed_out.setPlaceholderText(ts.default_out())
        self.ed_out.textChanged.connect(lambda text: self.folder_changed("out", text))
        g.addWidget(self.ed_out, 0, 1)
        self.b_browse = QPushButton("Browse...")
        self.b_browse.clicked.connect(lambda _c=False: self.browse())
        g.addWidget(self.b_browse, 0, 2)
        g.addWidget(QLabel("Sweep name"), 1, 0)
        self.ed_name = QLineEdit()
        self.ed_name.setPlaceholderText("sweep 1, sweep 2, ... (the next free one)")
        self.ed_name.textChanged.connect(lambda text: self.folder_changed("name", text))
        g.addWidget(self.ed_name, 1, 1)
        self.b_open = QPushButton("Open folder")
        self.b_open.clicked.connect(lambda _c=False: self.open_folder())
        g.addWidget(self.b_open, 1, 2)
        self.lbl_report = self.note(REPORT_NOTE)
        g.addWidget(self.lbl_report, 2, 0, 1, 2)
        self.b_report = QPushButton("Copy report")
        self.b_report.setToolTip("Puts the report of the last sweep on the clipboard and saves it as report.txt in the sweep's folder.")
        self.b_report.clicked.connect(lambda _c=False: self.report())
        g.addWidget(self.b_report, 2, 2)
        g.setColumnStretch(1, 1)
        v.addLayout(g)
        self.lbl_where = self.note("")
        v.addWidget(self.lbl_where)
        v.addWidget(self.note("Raw data goes here as each run finishes, so a crash loses at most one run; the study keeps only the table of numbers. A name that exists is never overwritten: "
                              "it becomes sweep 2. Both the best-epoch and the last-epoch error are recorded: the best epoch is chosen on the same held-out pictures that score it, so "
                              "the best-epoch error is optimistic."))
        self.lbl_warn = self.note("", AMBER)
        v.addWidget(self.lbl_warn)
        self.box = box
        self.b_resume = QPushButton("Resume unfinished")
        self.b_resume.setMinimumHeight(30)
        self.b_resume.setToolTip("Runs the table again into the sweep folder of the last run: a run that finished (same settings, same pictures) is kept and nothing is trained for it; "
                                 "a run that failed or was stopped is done again.")
        self.b_resume.clicked.connect(lambda _c=False: self.resume())

    def load_widgets(self):
        """The widgets show the state (no signal goes out while they are set)."""
        st = self.state
        for w in list(self.ed.values()) + [self.ed_out, self.ed_name] + list(self.size_btns.values()):
            w.blockSignals(True)
        try:
            for name, b in self.size_btns.items():
                b.setChecked(name in st["sizes"])
            for k, e in self.ed.items():
                e.setText(str(st.get(k, "")))
            self.ed_out.setText(str(st.get("out", "")))
            self.ed_name.setText(str(st.get("name", "")))
        finally:
            for w in list(self.ed.values()) + [self.ed_out, self.ed_name] + list(self.size_btns.values()):
                w.blockSignals(False)
        self.refresh_all()

    def refresh_all(self):
        self.refresh_counts()
        self.refresh_where()
        self.refresh_warn()
        self.update_buttons()

    # ------------------------------------------------------------------ what was typed
    def sizes_changed(self):
        order = [n for _k, n in sw.SIZE_CHOICES]
        self.set_state("sizes", [n for n in order if self.size_btns[n].isChecked()])
        self.refresh_counts()
        self.update_buttons()

    def text_changed(self, key, text):
        self.set_state(key, text)
        self.refresh_counts()
        self.update_buttons()

    def folder_changed(self, key, text):
        self.set_state(key, text.strip())
        self.refresh_where()
        self.update_buttons()

    def lists(self):
        """(sizes, epochs, pairs, problem): what the quick fill would make, each None when it is not used; `problem` is a sentence when it cannot be made."""
        st = self.state
        sizes = list(st["sizes"]) or None
        epochs = pairs = None
        problem = None
        try:
            if str(st["epochs"]).strip():
                epochs = sw.parse_list(st["epochs"], "epochs")
            a, b = str(st["train"]).strip(), str(st["score"]).strip()
            if a and b:
                pairs = sw.paired(st["train"], st["score"])
            elif a or b:
                problem = ("Type Score on as well: each Train on needs one Score on, paired by position." if a
                           else "Type Train on as well: each Score on needs one Train on, paired by position.")
                if a:
                    sw.parse_list(st["train"], "stride_train")
                else:
                    sw.parse_list(st["score"], "stride_val")
        except ValueError as ex:
            problem = str(ex)
        return sizes, epochs, pairs, problem

    def count(self):
        """How many rows the quick fill makes (0 when it has nothing to make)."""
        sizes, epochs, pairs, _p = self.lists()
        if sizes is None and epochs is None and pairs is None:
            return 0
        return len(sizes or [0]) * len(epochs or [0]) * len(pairs or [0])

    def refresh_counts(self):
        st = self.state
        for key, pid in (("epochs", "epochs"), ("train", "stride_train"), ("score", "stride_val")):
            n, err = entries(st.get(key, ""), pid)
            lb = self.cnt[key]
            if err:
                lb.setText(err)
                lb.setStyleSheet(RED)
            else:
                lb.setText("" if not n else f"{n} {'entry' if n == 1 else 'entries'}")
                lb.setStyleSheet(NOTE)
        sizes, epochs, pairs, problem = self.lists()
        n = self.count()
        parts = [f"{len(sizes)} size{'s' if len(sizes) != 1 else ''}"] if sizes else []
        if epochs:
            parts.append(f"{len(epochs)} epochs value{'s' if len(epochs) != 1 else ''}")
        if pairs:
            parts.append(f"{len(pairs)} Train on / Score on pair{'s' if len(pairs) != 1 else ''}")
        self.lbl_makes.setText("" if not n or problem else f"makes {' x '.join(parts)} = {n} run{'s' if n != 1 else ''}, one after another" if len(parts) > 1 else
                               f"makes {n} run{'s' if n != 1 else ''}, one after another")
        self.lbl_problem.setText(problem or "")
        self.lbl_problem.setVisible(bool(problem))

    def update_buttons(self):
        if self.box is None:
            return
        sizes, epochs, pairs, problem = self.lists()
        n = self.count()
        self.b_fill.setEnabled(not self.busy and not problem and n > 0)
        self.b_fill.setToolTip(problem or ("Choose a size or type a list first." if not n else "Replaces the table below with every combination of the sizes, the Epochs and the Train on / Score on pairs."))
        self.b_resume.setEnabled(not self.busy and bool(self.resumable()) and not self.blocked())
        self.b_open.setEnabled(bool(self.folder_now()))
        self.b_report.setEnabled(bool(self.resumable()))
        self.study.refresh_run_buttons()

    # ------------------------------------------------------------------ folders
    def out_folder(self):
        return (self.state.get("out") or "").strip() or ts.default_out()

    def folder_now(self):
        """The folder Open folder shows: the last sweep's, else the output folder, when it is there."""
        out, last = self.out_folder(), self.state.get("last")
        for p in ((os.path.join(out, last) if last else None), out):
            if p and os.path.isdir(p):
                return p
        return None

    def resumable(self):
        """The folder of the last sweep when it is still there (Resume continues it), else None."""
        last = self.state.get("last")
        p = os.path.join(self.out_folder(), last) if last else ""
        return p if p and os.path.isdir(p) else None

    def refresh_where(self):
        out = self.out_folder()
        name = sw.unique_sweep_name(out, self.state.get("name"))
        self.lbl_where.setText(f"The next run (not a resume) writes to {os.path.join(out, name)}.")

    def refresh_warn(self):
        txt = ""
        base = self.resumable()
        if base:
            try:
                txt = sw.data_warning([r for r, _d in sw.read_records(base)]) or ""
            except Exception:                                      # noqa: BLE001
                txt = ""
        self.lbl_warn.setText(txt)
        self.lbl_warn.setVisible(bool(txt))

    def browse(self):
        start = self.state.get("out") or os.path.dirname(ts.default_out())
        p = QFileDialog.getExistingDirectory(self.box, "Output folder of the sweeps", start if os.path.isdir(start) else os.path.expanduser("~"))
        if p:
            self.ed_out.setText(p)

    def open_folder(self):
        p = self.folder_now()
        if not p:
            QMessageBox.information(self.box, "Open folder", "There is no output folder yet: it is made when a sweep starts.")
            return False
        return QDesktopServices.openUrl(QUrl.fromLocalFile(p))

    def report(self):
        """The report of the last sweep goes on the clipboard and into report.txt of its folder.  -> its text (None when no sweep is there)."""
        base = self.resumable()
        if not base:
            QMessageBox.information(self.box, "Copy report", "No sweep has been run from this study yet (or its folder is not there any more).")
            return None
        text, problems = sw.report_text(base, header=ts.report_header())
        saved = ""
        try:
            with open(os.path.join(base, "report.txt"), "w", encoding="utf-8") as f:
                f.write(text)
            saved = f" It is also saved as {os.path.join(base, 'report.txt')}."
        except OSError as ex:
            saved = f" It could not be saved in the sweep's folder ({ex})."
        QApplication.clipboard().setText(text)
        self.lbl_report.setText(f"Report of {os.path.basename(base)} copied: " + ("nothing looks wrong." if not problems else f"{len(problems)} thing{'s' if len(problems) != 1 else ''} to look at (they are listed at its end).") + saved)
        return text

    # ------------------------------------------------------------------ actions
    def fill(self, confirm=True):
        """The table becomes every combination of the sizes, the Epochs and the Train on / Score on pairs (a list that is not typed is not a column).  -> True when it was filled."""
        s = self.study
        sizes, epochs, pairs, problem = self.lists()
        if problem:
            QMessageBox.warning(self.box, "Fill table", problem)
            return False
        n = self.count()
        if not n:
            QMessageBox.information(self.box, "Fill table", "Choose a size or type a list of Epochs, or of Train on and Score on, first.")
            return False
        if n > core.MAX_CASES:
            QMessageBox.warning(self.box, "Fill table", f"That makes {n:,} runs; a study has room for {core.MAX_CASES:,}.")
            return False
        used = {k: v is not None for k, v in (("size", sizes), ("epochs", epochs), ("stride_train", pairs), ("stride_val", pairs))}
        pre = self.prefix
        row0 = s.data.rows[0] if s.data.rows else {}
        fixed = {p[len(pre):]: str(row0.get(p, s.now(p))) for p in s.data.checked if p.startswith(pre) and p in s.desc and not used.get(p[len(pre):], False)}
        rows = sw.design_rows(sizes or [None], epochs or [None], pairs or [(None, None)], fixed)
        rows = [{pre + k: v for k, v in r.items()} for r in rows]
        if confirm and len(s.data.rows) > 1 and QMessageBox.question(self.box, "Fill table", f"This replaces all {len(s.data.rows)} rows of the table with {len(rows):,} new "
                                                                    f"row{'s' if len(rows) != 1 else ''}. Continue?") != QMessageBox.StandardButton.Yes:
            return False
        if confirm and len(rows) > 30 and QMessageBox.question(self.box, "Fill table", f"That makes {len(rows):,} runs, one after another: each one trains the network once. Continue?"
                                                              ) != QMessageBox.StandardButton.Yes:
            return False
        ticks = list(s.data.checked)
        for k in FIRST_INPUTS:
            if used.get(k) and pre + k not in ticks and pre + k in s.desc:
                ticks.append(pre + k)
        s.data.checked = ticks
        s.data.rows = rows
        s.mark()
        s.refresh_params()                                         # (the ticks of the input list follow, and the table is made again)
        return True

    def resume(self):
        """Runs the table again into the last sweep's folder: what finished is kept, what failed or was stopped is done again."""
        if self.busy or self.blocked():
            return False
        if not self.resumable():
            QMessageBox.information(self.box, "Resume unfinished", "No sweep has been run from this study yet (or its folder is not there any more): press Run all rows instead.")
            return False
        self.state["resume"] = True
        ok = self.study.run_all()
        if ok is False:
            self.state["resume"] = False
        return ok
