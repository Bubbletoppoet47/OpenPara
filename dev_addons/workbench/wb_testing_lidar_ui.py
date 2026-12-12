"""wb_testing_lidar_ui.py - the LiDAR network side of the Model testing window (wb_testing_tab.py).

    LidarSide   one for the window: the LIDAR NETWORK card (the Python that runs the network and whether it has PyTorch, the part of a box the network is asked, a download of PyTorch),
                the maps of the networks run on the open session (kept, so that nothing is run twice), the dot test, the layers over the picture and the pane of the dot test.
                its CSV and its REPORT (a PDF: wb_testing_report.py makes the numbers and the sentences, wb_testing_report_pdf.py draws the pages).  The report is made on a worker thread
                (the numbers, the intervals and the pictures) and drawn on the window's, from the kept dots and maps and the box runs the window holds: the network is not run for it.

The network is run once per session and network (wb_testing_lidar.run_maps); everything the person moves afterwards (the tolerance, the part of the box, the layers) works on the
kept maps.  A run of the window's own Run analysis and the Run dot test share the maps.  What runs on a worker thread says so in the Analyse tab's progress bar.
"""
import os
import shutil
import tempfile
import threading
import time
from collections import OrderedDict

from PyQt6.QtCore import QObject
from PyQt6.QtWidgets import QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget

import ui_kit
import wb_models
import wb_testing_lidar as wtl
import wb_testing_report as wrp
import wb_testing_report_pdf as wpdf
import wb_testing_view as wtv

KEEP_RUNS = 2                                               # the maps of this many (network, session) pairs are kept on disk
NO_TRAINER = "A LiDAR network is run by a program of the Trainer add-on: install the Trainer first (Add-ons)."
NO_DETECTOR = ("A LiDAR network gives the distance of the boxes of a detector: pick the model that finds the boxes in 'Boxes from' (a model of the list that is not distance only: wire a "
               "Trainer or a Trained models block that has one into this block, or drop a .pt file on it). The dot test needs no detector.")
NO_SESSION = "Open a recorded session first (Test > Open session)."
MIDDLE_TIP = ("The network's distance for a box is the median of its map over the middle of the box: this share of its width and of its height (50 % = the middle half), "
              "so that the wall behind an object and its edge count less.")


def file_stamp(path):
    try:
        st = os.stat(path)
        return (st.st_size, st.st_mtime_ns)
    except OSError:
        return (0, 0)


def python_text(info):
    """What a probe found in a Python, for a list."""
    if info is None:
        return "checking ..."
    if not info.get("started", True):
        return "cannot be started"
    if not info.get("torch"):
        return "no PyTorch"
    return f"PyTorch {info['torch']}" + (", GPU" if info.get("cuda") else ", no GPU")


class PyCombo(QComboBox):
    """The list of Pythons: it looks for the others on this computer the first time it is opened."""

    def __init__(self, side):
        super().__init__()
        self.side = side

    def showPopup(self):
        self.side.search()
        super().showPopup()


class LidarSide(QObject):
    def __init__(self, win, ana):
        super().__init__(win)
        self.win = win
        self.rows = {}                                      # label -> row of the LiDAR networks of the list
        self.python, self.chosen = "", ""                   # the Python that runs the network (plain strings: worker threads read them);  what the person picked (kept with the block)
        self.info = None                                    # the probe of self.python
        self.known = {}                                     # python -> probe
        self.share = wtl.MIDDLE
        self.script = None                                  # a stand-in for the Trainer's lidar_predict.py (tests)
        self.runs = OrderedDict()                           # (network id, its file's stamp, session folder, pictures) -> MapRun
        self.shown, self.dot = None, None                   # the maps the layers show;  the dot test made last
        self.missing = False                                # the last run stopped for want of PyTorch
        self._lock = threading.Lock()
        self._work, self._n, self._last = None, 0, 0.0
        self._began = self._searched = self._searching = self._probing = self._closed = False
        self._pkg = None
        self._auto_heat = False
        self._img, self._err = None, None
        self._seen = None                                   # the folder of the session the layers and the pane were last made for
        self.card = self._build_card(ana)
        self.bar = wtv.LayerBar(self._layers_changed)
        self.pane = wtv.DotPane(lambda i: self.win.analyse.goto(i), self.export_csv, self.export_pdf)
        self.reporting = False                              # a report is being made
        self.pane.hide()
        self.card.hide()
        self.bar.hide()

    # ------------------------------------------------------------------ the window puts the pieces in
    def install(self):
        """The layers: the bar over the Analyse tab's picture and the picture that draws them."""
        view = self.win.analyse.view
        lay = view.layout()
        old = view.canvas
        canvas = wtv.LayerCanvas(self.win.analyse, self.win)
        lay.replaceWidget(old, canvas)
        old.hide()
        old.deleteLater()
        lay.setStretchFactor(canvas, 1)
        view.canvas = canvas
        lay.insertWidget(0, self.bar)

    def _build_card(self, ana):
        box = QFrame()
        box.setObjectName("lidarnet")
        box.setStyleSheet("QFrame#lidarnet{background:#ffffff; border:1px solid #ababab;}")
        v = QVBoxLayout(box)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(4)
        h = QLabel("LIDAR NETWORK")
        h.setStyleSheet(ana.HEADING)
        v.addWidget(h)
        row = QHBoxLayout()
        self.py_combo = PyCombo(self)
        self.py_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.py_combo.setMinimumContentsLength(14)
        self.py_combo.setToolTip("The Python that runs a LiDAR network (it needs PyTorch). It is the one the wired Trainer trains with, else the one OpenPara trains with; "
                                 "open this list to look for others on this computer, or Browse for a python.exe.")
        self.py_combo.activated.connect(lambda _i: self.choose(self.py_combo.currentData()))
        row.addWidget(self.py_combo, 1)
        self.browse_btn = QPushButton("Browse…")
        self.browse_btn.clicked.connect(lambda _c=False: self.browse())
        row.addWidget(self.browse_btn)
        v.addLayout(row)
        self.py_status = QLabel("")
        self.py_status.setWordWrap(True)
        v.addWidget(self.py_status)
        self.dl_btn = QPushButton("Download PyTorch…")
        self.dl_btn.setToolTip("Downloads PyTorch for the Python OpenPara itself runs on (once; it asks which version first).")
        self.dl_btn.clicked.connect(lambda _c=False: self.offer_download())
        self.dl_btn.hide()
        v.addWidget(self.dl_btn)
        self.dl_row = QWidget()
        dl = QHBoxLayout(self.dl_row)
        dl.setContentsMargins(0, 0, 0, 0)
        self.dl_text = QLabel("")
        self.dl_text.setWordWrap(True)
        dl.addWidget(self.dl_text, 1)
        self.dl_cancel = QPushButton("Cancel")
        self.dl_cancel.clicked.connect(lambda _c=False: self.cancel_download())
        dl.addWidget(self.dl_cancel)
        self.dl_row.hide()
        v.addWidget(self.dl_row)
        row = QHBoxLayout()
        lab = QLabel("Answer from the middle")
        lab.setToolTip(MIDDLE_TIP)
        row.addWidget(lab)
        row.addStretch(1)
        self.mid_spin = QSpinBox()
        self.mid_spin.setRange(10, 100)
        self.mid_spin.setSingleStep(5)
        self.mid_spin.setValue(int(round(wtl.MIDDLE * 100)))
        self.mid_spin.setSuffix(" % of a box")
        self.mid_spin.setToolTip(MIDDLE_TIP)
        self.mid_spin.valueChanged.connect(self._middle_changed)
        row.addWidget(self.mid_spin)
        v.addLayout(row)
        return box

    @staticmethod
    def _muted(text):
        lab = QLabel(text)
        lab.setWordWrap(True)
        lab.setStyleSheet(f"color:{ui_kit.MUTED}; font-size:11px;")
        return lab

    def buttons(self, B):
        """The ribbon page of the LiDAR network (B = annotator_ribbon.button)."""
        return [B("dot_test", "ann_an_dots_all", "Run\ndot test", "The network's depth map at every LiDAR dot of the open session, against the dot: the share within the tolerance, the error by distance, "
                  "the pictures where it did worst. Needs no detector.", self.run_dot_test, bold=True),
                B("dot_pane", "ann_an_report", "Dot test\nresults", "Show or hide the numbers of the dot test.", checkable=True),
                B("dot_csv", "ann_an_csv", "Export\ndot test", "The dot test as a CSV file: the settings, the numbers for all dots and for each distance range, and one row for each picture.", self.export_csv),
                B("dot_pdf", "wb_pdf", "Export\nreport (PDF)", "A report of the dot test as a PDF: the numbers with intervals, the error by distance, across the photo and along the recording, the pictures where it "
                  "did worst and best, the box test of the runs made here, what the network file says about its training, and what to work on next.", self.export_pdf)]

    # ------------------------------------------------------------------ the networks of the list
    def models_changed(self, rows):
        """The window read its list again: `rows` = {label: row} of the LiDAR networks in it."""
        self.rows = dict(rows)
        on = bool(rows)
        self.card.setVisible(on)
        self.bar.setVisible(on)
        w = self.win
        w.set_lidar_page(on)
        if on and not self._began:
            self._began = True
            self.begin()
        if not on:
            self.shown = None
        self.refresh_layers()
        self.sync_buttons()

    def preload(self, s):
        """The settings of the block, before the first look at the list."""
        if "middle" in s:
            try:
                self.mid_spin.setValue(int(round(float(s["middle"]) * 100)))
            except (TypeError, ValueError):
                pass
        if s.get("python") and os.path.exists(str(s["python"])):
            self.chosen = str(s["python"])

    def settings(self):
        d = {}
        if self.rows:
            d["middle"] = round(self.share, 4)
        if self.chosen:
            d["python"] = self.chosen
        return d

    def _middle_changed(self, pct):
        self.share = pct / 100.0

    # ------------------------------------------------------------------ the Python and PyTorch
    @staticmethod
    def _tc():
        try:
            import trainer_core as tc
            return tc
        except Exception:                                   # noqa: BLE001
            return None

    def wired_python(self):
        """The Python of the Trainer wired into this block (straight, or through a Trained models block)."""
        tab, node = self.win.tab, self.win.node
        prj, seen = tab.project, set()

        def walk(nid, cell):
            for k in prj.incoming_all(nid, cell):
                src = prj.nodes.get(k.a)
                if src is None or src.id in seen:
                    continue
                seen.add(src.id)
                if src.kind == "trainer":
                    py = (src.data.get("settings") or {}).get("python")
                    if py and os.path.exists(py):
                        return py
                elif src.kind == "trained_models":
                    got = walk(src.id, "trainers")
                    if got:
                        return got
            return ""
        return walk(node.id, "models")

    def begin(self):
        """The first LiDAR network of the window: the Python is picked (what the person chose, else the wired Trainer's, else the one OpenPara trains with) and looked at."""
        tc = self._tc()
        if tc is None:
            self._refresh_card()
            return
        self.python = self.chosen or self.wired_python() or tc.train_python()
        self.check()

    def check(self):
        tc = self._tc()
        python = self.python
        if tc is None or not python:
            return
        self._probing = True
        self._refresh_card()

        def work():
            try:
                info = tc.check_env(python)
            except Exception as e:                          # noqa: BLE001
                info = {"python": python, "torch": None, "started": False, "problems": [str(e)], "warnings": []}
            self._post(lambda: self._checked(python, info))
        threading.Thread(target=work, daemon=True).start()

    def _checked(self, python, info):
        if self._closed:
            return
        self.known[python] = info
        if python == self.python:
            self._probing = False
            self.info = info
            if not info.get("torch"):
                self.search()                               # (another Python may have it; OpenPara's own may be able to download it)
        self._refresh_card()

    def search(self):
        """Looks for the Pythons of this computer (once) and probes them, on a thread."""
        tc = self._tc()
        if tc is None or self._searched or self._searching or self._closed:
            return
        self._searching = True
        self._refresh_card()

        def work():
            infos = []
            try:
                paths = list(tc.find_pythons())
                own = tc.own_python()
                if own and own not in paths and os.path.isfile(own):
                    paths.append(own)
                infos = tc.probe_all(paths) if paths else []
            except Exception:                               # noqa: BLE001
                infos = []
            self._post(lambda: self._searched_done(infos))
        threading.Thread(target=work, daemon=True).start()

    def _searched_done(self, infos):
        if self._closed:
            return
        self._searching, self._searched = False, True
        for i in infos:
            self.known.setdefault(i["python"], i)
        cur = self.known.get(self.python)
        if (cur is None or not cur.get("torch")) and not self.chosen:
            better = next((i for i in infos if i.get("torch")), None)
            if better is not None:
                self.python, self.info = better["python"], better
        self._refresh_card()

    def choose(self, python):
        if not python or python == self.python:
            return
        self.python, self.chosen = python, python
        self.info = self.known.get(python)
        if self.info is None:
            self.check()
        self._refresh_card()

    def browse(self):
        name = "python.exe" if os.name == "nt" else "python"
        path, _ = QFileDialog.getOpenFileName(self.win, "Choose the Python that has PyTorch", "", f"Python ({name});;All files (*)")
        if path:
            self.choose(path)

    def torch_ok(self):
        return bool(self.info and self.info.get("torch"))

    def downloadable(self):
        """OpenPara's own Python has none of PyTorch yet and the Trainer can download it."""
        tc = self._tc()
        if tc is None:
            return False
        oi = self.known.get(tc.own_python())
        return bool(oi and oi.get("started", True) and not oi.get("torch") and tc.can_download(oi) and tc.missing_packages(oi)[0] and not self._pkg)

    def no_torch_text(self, info):
        python = (info or {}).get("python") or self.python
        if info is not None and not info.get("started", True):
            return f"The Python chosen for the network could not be started ({python}). Choose another one in the LIDAR NETWORK card."
        err = (info or {}).get("torch_error")
        text = (f"PyTorch runs the LiDAR network, and it cannot be loaded in {python}: {err}" if err
                else f"PyTorch runs the LiDAR network, and the Python chosen in the LIDAR NETWORK card ({python}) does not have it.")
        return text + (" Press Download PyTorch in that card, or choose a Python that has it." if self.downloadable() else " Choose a Python that has it in that card.")

    def _refresh_card(self):
        if self._closed:
            return
        combo = self.py_combo
        combo.blockSignals(True)
        combo.clear()
        pys = [self.python] if self.python else []
        pys += [p for p in self.known if p != self.python]
        for p in pys:
            combo.addItem(f"{p}   ({python_text(self.known.get(p) if p != self.python or not self._probing else None)})", p)
        if pys:
            combo.setCurrentIndex(0)
        combo.blockSignals(False)
        if self._tc() is None:
            text, bad = NO_TRAINER, True
        elif not self.python:
            text, bad = "No Python chosen.", True
        elif self._probing or self.info is None:
            text, bad = "Looking at this Python for PyTorch ...", False
        elif not self.info.get("started", True):
            text, bad = "This Python cannot be started. Choose another one.", True
        elif not self.info.get("torch"):
            text, bad = self.no_torch_text(self.info), True
        else:
            gpu = self.info.get("gpu")
            text, bad = (f"PyTorch {self.info['torch']}  ·  GPU: {gpu}" if gpu else f"PyTorch {self.info['torch']}  ·  no GPU: the CPU is slow, but it works"), False
        if self._searching and not bad:
            text += "  (looking for other Pythons ...)"
        self.py_status.setText(text)
        self.py_status.setStyleSheet(f"color:{ui_kit.WARN};" if bad else f"color:{ui_kit.MUTED};")
        self.dl_btn.setVisible(self.downloadable())

    # ------------------------------------------------------------------ downloading PyTorch (as the Trainer does, for OpenPara's own Python)
    def ask_download(self, text, choices):
        """Which download: choices = [(button text, kind)] -> the kind, or None for Not now."""
        box = QMessageBox(self.win)
        box.setWindowTitle("Download PyTorch")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(text)
        buttons = {box.addButton(label, QMessageBox.ButtonRole.AcceptRole): kind for label, kind in choices}
        box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return buttons.get(box.clickedButton())

    def offer_download(self):
        tc = self._tc()
        if tc is None or self._pkg or not self.downloadable():
            return
        text = "A LiDAR network is run by PyTorch, and the Python OpenPara runs on does not have it yet.\n\n"
        gpu = tc.nvidia_gpu()
        if gpu:
            text += (f"This computer has an NVIDIA GPU ({gpu}). The GPU version is much faster:\n    {tc.DOWNLOAD_TEXT['cuda']}.\n"
                     f"The CPU version works on any computer but is slow:\n    {tc.DOWNLOAD_TEXT['cpu']}.\n\n")
            choices = [("Download the GPU version", "cuda"), ("Download the CPU version", "cpu")]
        else:
            text += f"No NVIDIA GPU was found, so this is the CPU version: slow, but it works.\n    {tc.DOWNLOAD_TEXT['cpu']}.\n\n"
            choices = [("Download", "cpu")]
        text += "It is done once, needs an internet connection, and you can keep working while it downloads."
        kind = self.ask_download(text, choices)
        if kind:
            self.start_download(kind)

    def start_download(self, kind):
        tc = self._tc()
        if tc is None or self._pkg:
            return
        python = tc.own_python()
        state = self._pkg = {"stop": False, "t0": time.time(), "text": "Starting ...", "kind": kind}
        self.dl_row.show()
        self.dl_cancel.setEnabled(True)
        self.dl_btn.hide()
        self._pkg_show()

        def say(t):
            self._post(lambda: state.update(text=t))

        def run():
            err, cancelled = None, False
            try:
                tc.install_packages(kind, True, False, progress=say, stop=lambda: state["stop"])
            except tc.Cancelled:
                cancelled = True
            except tc.InstallError as e:
                err = str(e)
            except Exception as e:                          # noqa: BLE001
                err = f"The download failed unexpectedly: {e}"
            info = None if (err or cancelled) else tc.check_env(python)
            self._post(lambda: self._download_done(python, info, err, cancelled))
        threading.Thread(target=run, daemon=True).start()

    def cancel_download(self):
        if self._pkg:
            self._pkg["stop"] = True
            self._pkg["text"] = "Cancelling ..."
            self.dl_cancel.setEnabled(False)

    def _pkg_show(self):
        if self._pkg:
            n = int(time.time() - self._pkg["t0"])
            self.dl_text.setText(f"{self._pkg['text']}   ({n // 60}:{n % 60:02d})")

    def _download_done(self, python, info, err, cancelled):
        if self._closed:
            return
        self._pkg = None
        self.dl_row.hide()
        w = self.win
        if err:
            QMessageBox.warning(w, "Download", err)
        elif cancelled:
            w.say("The download was cancelled; nothing was installed.")
        elif info is not None:
            self.known[python] = info
            if info.get("torch"):
                self.python, self.chosen, self.info, self.missing = python, python, info, False
                gpu = f"GPU: {info['gpu']}" if info.get("cuda") else "This is the CPU version, so a network runs slowly (fine for a try)."
                QMessageBox.information(w, "Download", f"Done. PyTorch {info['torch']} is installed.\n\n{gpu}")
            else:
                QMessageBox.warning(w, "Download", "The download finished, but PyTorch still cannot be used:\n\n" + "\n".join(info.get("problems") or []))
        self._refresh_card()

    def after_run(self):
        """A run ended (the window's status update): when it stopped for want of PyTorch the download is offered."""
        if self.missing:
            self.missing = False
            self.offer_download()

    def poll(self):
        """Every tick of the window: the download's clock and the buttons."""
        if self._pkg:
            self._pkg_show()
        self.sync_buttons()

    # ------------------------------------------------------------------ running the network on the session
    def _post(self, fn):
        try:
            self.win.post(fn)
        except RuntimeError:                                # (the window is gone)
            pass

    def work_dir(self):
        if self._work is None or not os.path.isdir(self._work):
            self._work = tempfile.mkdtemp(prefix="opara_lidar_maps_")
        return self._work

    def ensure_maps(self, row, label):
        """On a worker thread: the maps of the network `row` on the open session; the network is run now when they are not kept.  Raises RuntimeError with a sentence."""
        a = self.win.analyse
        session = a.session
        if session is None:
            raise RuntimeError(NO_SESSION)
        tc = self._tc()
        if tc is None:
            raise RuntimeError(NO_TRAINER)
        path = wb_models.row_path(self.win.tab, row)
        if not path or not os.path.exists(path):
            raise RuntimeError(f"'{label}' is not there (any more). Pick another model.")
        key = (row["id"], file_stamp(path), os.path.normcase(os.path.abspath(session.folder)), len(session.frames))
        with self._lock:
            hit = self.runs.get(key)
            if hit is not None and os.path.isdir(hit.folder):
                self.runs.move_to_end(key)
                return hit
        python = self.python
        info = self.known.get(python)
        if info is None or not info.get("torch"):           # (not looked at yet, or without PyTorch when last looked at: it may have been installed since)
            self._post(lambda: self._say_progress("Looking at the Python for PyTorch ..."))
            info = tc.check_env(python)
            self._post(lambda: self._checked(python, info))
        if not info.get("torch"):
            self.missing = True
            raise RuntimeError(self.no_torch_text(info))
        self._n += 1
        self._post(lambda: self._say_progress("Starting the network ..."))
        maps, errors = wtl.run_maps(python, path, session, os.path.join(self.work_dir(), f"run{self._n}"), progress=self._net_progress, stop=a._stop.is_set,
                                    script=self.script, label=label)
        maps.errors = errors
        with self._lock:
            self.runs[key] = maps
            while len(self.runs) > KEEP_RUNS:
                _k, old = self.runs.popitem(last=False)
                old.drop()
        self._post(lambda: self._maps_ready(maps))
        return maps

    def predictor(self, label, row):
        """(predict, True) of a run of the Analyse tab with a LiDAR network: the boxes of the detector of 'Boxes from', the network's distance for each."""
        w = self.win
        bf = w._bf
        if not bf:
            raise RuntimeError(NO_DETECTOR)
        detector = w._detector(bf)                          # (before the long part: a detector that cannot be loaded says so at once)
        maps = self.ensure_maps(row, label)
        w._run_info = (label, bf)
        w._run_share = self.share
        return wtl.MapOnBoxes(detector, maps, self.share), True

    def _say_progress(self, text):
        a = self.win.analyse
        if a.running:
            a.panel.progress.setFormat(text)

    def _net_progress(self, done, total):
        now = time.time()
        if now - self._last < 0.4 and done < total:
            return
        self._last = now
        self._post(lambda: self._progress_gui("Running the network", done, total))

    def _progress_gui(self, what, done, total):
        a = self.win.analyse
        if not a.running:
            return
        p = a.panel.progress
        p.setRange(0, max(total, 1))
        p.setValue(done)
        p.setFormat(f"{what} {done} / {total}")

    def _maps_ready(self, maps):
        """The network was run (or its kept maps were taken): the layers show them."""
        if self._closed:
            return
        self.shown = maps
        self.refresh_layers()
        if not self._auto_heat:                             # (the first time: the heat map is what the person came to see)
            self._auto_heat = True
            self.bar.buttons["heat"].setChecked(True)

    # ------------------------------------------------------------------ the dot test
    def network_label(self):
        """The network a dot test is made with: the one chosen in Model, else the only one there is."""
        cur = self.win.analyse.panel.model_combo.currentText()
        if cur in self.rows:
            return cur
        return next(iter(self.rows)) if len(self.rows) == 1 else ""

    def run_dot_test(self):
        w, a = self.win, self.win.analyse
        if a.running:
            return
        if not self.rows:
            w.say("There is no LiDAR network in this block's list.")
            return
        if a.session is None:
            w.say(NO_SESSION)
            return
        label = self.network_label()
        if not label:
            w.say("Choose a LiDAR network in Model (left) first.")
            return
        row, session = self.rows[label], a.session
        a.running = True
        a._stop.clear()
        self.missing = False
        p = a.panel.progress
        p.setRange(0, max(len(session), 1))
        p.setValue(0)
        p.setFormat("Loading the network ...")
        p.show()
        a.update_buttons()
        self.sync_buttons()
        last = [0.0]

        def worker():
            err, maps, dt = None, None, None
            try:
                maps = self.ensure_maps(row, label)

                def progress(d, t):
                    now = time.time()
                    if now - last[0] >= 0.4 or d >= t:
                        last[0] = now
                        self._post(lambda: self._progress_gui("Reading the dots", d, t))
                dt = wtl.DotTest.build(session, maps, label, progress=progress, stop=a._stop.is_set)
            except Exception as e:                          # noqa: BLE001
                err = str(e)
            self._post(lambda: self._dot_done(maps, dt, err))
        threading.Thread(target=worker, daemon=True).start()

    def _dot_done(self, maps, dt, err):
        if self._closed:
            return
        w, a = self.win, self.win.analyse
        a.running = False
        a.panel.progress.hide()
        a.update_buttons()
        if err:                                             # (an empty sentence: the person stopped it)
            w.say(err)
        elif dt is not None:
            self.dot = dt
            w.dot_pane_toggle(True)
            self.refresh_pane()
            s = dt.summary(a.settings.tol)
            w.say((f"Dot test: {100 * s['within']:.0f} % of {s['dots']:,} dots within ± {wtl.tol_text(a.settings.tol)}." if s["dots"] else "Dot test: no LiDAR dots to compare with in this session.")
                  + (f" {s['unanswered']:,} more dots ({100 * s['unanswered'] / (s['unanswered'] + s['dots']):.0f} % of all) fall where the network says \"insufficient LiDAR support\": not answered, not counted." if s["unanswered"] else ""))
        a.view.canvas.update()
        self.sync_buttons()
        self.after_run()

    def names(self):
        s = self.win.analyse.session
        return [os.path.basename(fr.image) for fr in s.frames] if s is not None else []

    def dot_valid(self):
        s = self.win.analyse.session
        return bool(self.dot is not None and s is not None and self.dot.folder == os.path.abspath(s.folder))

    def refresh_pane(self):
        """The pane follows the tolerance (and the session: a dot test of another session is not shown)."""
        if self.dot_valid():
            self.pane.set_result(self.dot, self.win.analyse.settings.tol, self.names())
        else:
            self.pane.clear()

    def export_csv(self):
        w, a = self.win, self.win.analyse
        if not self.dot_valid():
            w.say("Nothing to export yet: run the dot test on the open session.")
            return None
        path, _ = QFileDialog.getSaveFileName(w, "Export the dot test", "lidar_dot_test.csv", "CSV (*.csv)")
        if not path:
            return None
        self.dot.write_csv(path, a.settings.tol, self.names())
        w.say(f"Wrote {os.path.basename(path)}.")
        return path

    # ------------------------------------------------------------------ the report
    def report_runs(self):
        """[(name, Analysis)] of the runs made in the window on the open session, read the way the Analyse tab reads now (the part of the box), and the settings they are judged with."""
        import annotator_analysis as aa
        w, a = self.win, self.win.analyse
        here = os.path.abspath(a.session.folder) if a.session is not None else ""
        runs = [(k["name"], k["an"]) for k in getattr(w, "kept", {}).values() if k["folder"] == here and (k["region"] or "box") == (a.region or "box") and k["an"].analysed]
        return runs, aa.Settings(a.settings.conf, a.settings.tol, a.settings.method)

    def make_report(self, runs, settings, tol, session, dot, label, row_path, maps, names):
        """On a worker thread: the numbers of the report and the pictures it shows.  -> (rep, Ready)."""
        header, info = None, None
        if row_path and os.path.exists(row_path):
            tc = self._tc()
            if tc is not None:
                try:
                    header = tc.lidar_model().read_header(row_path)
                except Exception:                           # noqa: BLE001  (a header that cannot be read leaves out what it would have said)
                    header = None
            info = wrp.file_info(row_path)
        try:
            import version
            program = version.__version__
        except ImportError:
            program = ""
        rep = wrp.build(dot, tol, header=header, runs=runs, settings=settings, names=names, model_file=info, version=program)
        ready = wpdf.prepare_pictures(rep, wpdf.Pictures(session, maps, dot, tol))
        return rep, ready

    def kept_maps(self, label, session):
        """The kept maps of network `label` on `session` (still on disk), or None."""
        here = os.path.abspath(session.folder)
        with self._lock:
            for m in reversed(list(self.runs.values())):
                if m.label == label and m.session_folder == here and os.path.isdir(m.folder):
                    return m
        return None

    def export_pdf(self, path=None):
        """The report of the dot test as a PDF.  It is made on a worker thread (the numbers and the pictures) and written on the window's; the window says when it is done."""
        w, a = self.win, self.win.analyse
        if self.reporting:
            return None
        if not self.dot_valid():
            w.say("Nothing to export yet: run the dot test on the open session.")
            return None
        session, dot = a.session, self.dot
        if not path:
            path, _ = QFileDialog.getSaveFileName(w, "Export the report", f"{session.name}_lidar_report.pdf", "PDF (*.pdf)")
        if not path:
            return None
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        runs, settings = self.report_runs()
        row = self.rows.get(dot.label)
        row_path = wb_models.row_path(w.tab, row) if row else ""
        maps, names, tol = self.kept_maps(dot.label, session), self.names(), a.settings.tol
        self.reporting = True
        self.pane.pdf_btn.setEnabled(False)
        self.sync_buttons()
        w.say("Making the report ...")

        def work():
            rep = ready = err = None
            try:
                rep, ready = self.make_report(runs, settings, tol, session, dot, dot.label, row_path, maps, names)
            except Exception as e:                          # noqa: BLE001
                err = f"{type(e).__name__}: {e}"
            self._post(lambda: self._report_made(path, rep, ready, err))
        threading.Thread(target=work, daemon=True).start()
        return path

    def _report_made(self, path, rep, ready, err):
        if self._closed:
            return
        w = self.win
        try:
            if err:
                w.say(f"The report could not be made: {err}")
            else:
                wpdf.write_pdf(rep, path, ready)
                w.say(f"Wrote {os.path.basename(path)}.")
        except OSError as e:
            w.say(str(e))
        except Exception as e:                              # noqa: BLE001  (a drawing that fails must not take the window down)
            w.say(f"The report could not be written: {type(e).__name__}: {e}")
        finally:
            self.reporting = False
            self.pane.pdf_btn.setEnabled(self.dot_valid())
            self.sync_buttons()

    def session_check(self):
        """Another session was opened (the Analyse tab says so by updating its buttons): the heat map and the dot test of the one before are not shown on it."""
        a = self.win.analyse
        cur = os.path.abspath(a.session.folder) if a.session is not None else None
        if cur == self._seen:
            return
        self._seen = cur
        self._img = self._err = None
        self.model_selected(a.panel.model_combo.currentText())
        self.refresh_layers()
        self.refresh_pane()

    def sync_buttons(self):
        rb = getattr(self.win, "lidar_buttons", None)
        if not rb:
            return
        a = self.win.analyse
        rb["dot_test"].setEnabled(bool(self.rows) and not a.running and a.session is not None)
        rb["dot_pane"].setEnabled(bool(self.rows))
        rb["dot_csv"].setEnabled(self.dot_valid() and not a.running)
        rb["dot_pdf"].setEnabled(self.dot_valid() and not a.running and not self.reporting)

    # ------------------------------------------------------------------ the layers
    def layer_maps(self):
        """The maps the layers show: the last network run on the open session (None when there are none for this session)."""
        s = self.win.analyse.session
        m = self.shown
        if m is None or s is None or m.session_folder != os.path.abspath(s.folder) or not os.path.isdir(m.folder):
            return None
        return m

    def model_selected(self, label):
        """Another model was chosen: when the network of it has maps on this session, those are shown."""
        row = self.rows.get(label)
        s = self.win.analyse.session
        if row is None or s is None:
            return
        folder = os.path.normcase(os.path.abspath(s.folder))
        with self._lock:
            hit = next((m for k, m in reversed(self.runs.items()) if k[0] == row["id"] and k[2] == folder and os.path.isdir(m.folder)), None)
        if hit is not None and hit is not self.shown:
            self.shown = hit
            self.refresh_layers()

    def refresh_layers(self):
        m = self.layer_maps()
        if m is not None:
            text = f"Heat map of {m.label}" if m.label else ""
        else:
            text = "No heat map yet: run the dot test, or Run analysis with a LiDAR network." if self.rows else ""
        self.bar.set_maps(m is not None, m.range_m if m is not None else None, text)
        try:
            self.win.analyse.view.canvas.update()
        except RuntimeError:
            pass

    def _layers_changed(self):
        try:
            self.win.analyse.view.canvas.update()
        except RuntimeError:
            pass

    def layer_on(self, key):
        if not self.rows:
            return key in ("camera", "dots")                # (no LiDAR network in the list: the picture is the Analyse tab's own)
        if not self.bar.checked(key):
            return False
        if key in ("heat", "error"):
            return self.layer_maps() is not None
        return True

    def layer_image(self, idx, qimg):
        """The picture of frame idx with the camera and heat map layers as set (the camera picture itself when the heat map is off)."""
        cam, heat = self.layer_on("camera"), self.layer_on("heat")
        if cam and not heat:
            return qimg
        maps = self.layer_maps()
        m = maps.get(idx) if (heat and maps is not None) else None
        alpha = self.bar.alpha()
        key = (idx, cam, m is not None, alpha if cam else 1.0, id(maps), qimg.cacheKey())
        if self._img is not None and self._img[0] == key:
            return self._img[1]
        out = wtl.compose((qimg.height(), qimg.width()), wtv.rgb_of(qimg) if cam else None, m, maps.range_m if maps is not None else 30.0, alpha)
        img = wtv.qimage_rgb(out)
        self._img = (key, img)
        return img

    def paint_errors(self, p, rect, qimg, idx):
        """The Error layer: each LiDAR dot of the frame coloured by how the network did there (teal within the tolerance, orange outside it)."""
        if not self.layer_on("error"):
            return
        import numpy as np
        from PyQt6.QtCore import QPointF, Qt
        from PyQt6.QtGui import QColor, QPen
        maps = self.layer_maps()
        m = maps.get(idx)
        a = self.win.analyse
        if m is None:
            return
        u, v, z = a.frame_points(idx)
        if not len(u):
            return
        key = (idx, id(maps), qimg.width(), qimg.height())
        if self._err is None or self._err[0] != key:
            self._err = (key, wtl.dot_errors(m, u, v, z, qimg.width(), qimg.height(), maps.range_m))
        err = self._err[1]
        tol = a.settings.tol
        sx, sy = rect.width() / qimg.width(), rect.height() / qimg.height()
        p.setPen(QPen(QColor("#10204d"), 0.8))
        for good, colour in ((False, wtv.BAD), (True, wtv.GOOD)):
            sel = np.nonzero(np.isfinite(err) & ((err <= tol + 1e-9) == good))[0]
            p.setBrush(QColor(colour))
            for i in sel:
                p.drawEllipse(QPointF(rect.left() + u[i] * sx, rect.top() + v[i] * sy), 3.4, 3.4)
        p.setPen(Qt.PenStyle.NoPen)

    # ------------------------------------------------------------------ closing
    def shutdown(self):
        self._closed = True
        if self._pkg:
            self._pkg["stop"] = True
        with self._lock:
            for m in self.runs.values():
                m.drop()
            self.runs.clear()
        if self._work:
            shutil.rmtree(self._work, ignore_errors=True)
