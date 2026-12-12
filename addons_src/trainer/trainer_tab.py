"""The Trainer as a program tab: merge annotator zips into a ".training" project, choose training / validation sets and distortions,
train a model in the background (the window stays usable) and save it as a new version the annotator lists.

All the logic is in trainer_core.py; this file is the window.
"""
import importlib.util
import os
import shutil
import sys
import threading
import time

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                             QProgressBar,
                             QListWidget,
                             QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QSplitter, QStackedWidget, QTableWidget,
                             QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import chart_data as cd  # noqa: E402
import trainer_charts as tch  # noqa: E402
import trainer_core as tc  # noqa: E402
import trainer_preview as tpv  # noqa: E402
import ui_kit  # noqa: E402


HINTS = {
    "brightness": "Randomly makes pictures lighter or darker, so the model copes with different lighting.",
    "contrast": "Randomly flattens or sharpens the difference between light and dark areas.",
    "saturation": "Randomly washes colours out or boosts them, like a different camera sensor.",
    "blur": "Randomly softens pictures, like a camera that is slightly out of focus. Radius is in pixels; chance is how often it is applied (0 to 1).",
    "noise": "Adds random grain, like a camera in low light. Higher numbers are grainier.",
    "jpeg": "Re-saves the picture at lower JPEG quality so it picks up compression blocks. Lower numbers look worse (100 = no loss).",
    "haze": "Blends the picture toward a light grey-blue, like fog or a dirty window: 0 changes nothing, 1 is all grey. One even wash over the whole picture (real fog gets thicker with distance).",
    "shift": "Moves the picture and its LiDAR dots up or down together by a share of the picture's height (0.05 = 5 %), as if the camera were tilted a little. The network then cannot lean on the "
             "row alone to tell how far a thing is. The rows that come in at the edge have no dots. Keep it small: a large tilt makes the dots' distances a little wrong.",
    "share": "How many of the training pictures are changed each time they are used (0 to 1). The rest are left as they are, so the network still sees pictures like the ones it is scored on.",
    "count": "How many distorted versions are made of each training picture. 3 copies means about 4 times as many training pictures, and every epoch takes about 4 times as long.",
    "type": "Distance only: no boxes are found. The model is told a box (where it is and how big) and answers how far away it is. A formula and four regressors "
            "(k / height, log-linear, nearest neighbours, gradient boosting, Gaussian process), or a small neural network on a ladder of recipes from 1986 to today. "
            "They train in seconds to minutes on the processor, need no torch, and are kept in this project (the Annotator cannot use them: it needs a detector).\n\n"
            "Classes + boxes: a YOLO model that finds objects and says what they are. "
            "Classes + boxes + distance: two models trained one after the other. First that same YOLO model; then a separate, small distance "
            "model that is told a box and its class and answers how far away it is, in metres. It learns that from the LiDAR distances picked on "
            "boxes in the Annotator. Each is scored by itself, then both together, and they are saved as one model (the kind the Gimble uses to "
            "show distance). Every model starts from random weights: nothing pretrained is used, so it needs many pictures and epochs.",
    "size": "Bigger models can be more accurate but are slower to train and run, and need more GPU memory. n = nano (smallest), s = small, m = medium, l = large.\n"
            "For a distance-only model this chooses what is trained: which of the formula and regressors, or which rung of the ladder of network recipes.",
    "seeds": "How many times each network is trained from different random weights. 1 is a quick look; 5 shows how much of a result is luck, and is what a claim should rest on.",
    "lrs": "The learning rate is the size of each step. Default: the one the rung starts with. The grid: eight rates (five for Adam) from very small to very large, which shows "
           "which rates work and which make the training blow up. The one with the best median error is kept.",
    "epochs": "One epoch is one pass over all the training pictures. More epochs train longer; it usually helps until the validation score stops improving.",
    "patience": "Training ends early when the validation score has not improved for this many epochs.",
    "batch": "How many pictures the GPU handles at once. Higher is faster but needs more GPU memory. If training runs out of memory, lower it.",
    "imgsz": "Every picture is resized to this many pixels wide before training. Bigger sizes find small objects better but need more GPU memory and time. 640 is the usual choice.",
    "continue": "Train further from a model you already made (here or in the annotator's models, or a .pt file). It keeps its size and must "
                "know the same classes you have ticked. A Classes + boxes model can also get a distance model on top: choose the "
                "Classes + boxes + distance type.",
    "dist_only": "Ticked: the detector of the model you continue from is used exactly as it is, and only the distance model is trained "
                 "(a new one, or the model's own trained further). This is quick, and the detector's scores do not change. "
                 "Unticked: the detector is trained further first, then the distance model.",
    "name": "Optional name for the finished model. It is shown in the annotator's AI model box with the size and date. Left empty, it is named after you.",
    "layers": "The layers of the network: the six numbers of a box go in, each hidden layer has the neurons you type (the blue numbers), and one number, the distance, comes out. "
              "Parameters are the weights and biases (and, with batch norm, the scale and shift of every hidden layer).",
    "net_loss": "How a wrong answer is scored while training. Mean squared error punishes big misses hardest; smooth L1 (beta 0.1) treats big misses gently.",
    "net_opt": "How the weights change after each batch. Plain: a step against the gradient. With momentum: part of the last step is kept. Adam: a step size for every weight. "
               "AdamW: Adam with the weight decay done on its own.",
    "net_lr": "The size of each step. The Train tab can try a whole grid of rates instead of this one.",
    "net_mom": "How much of the last step is kept (0 to 0.99). Only with the momentum optimiser.",
    "net_wd": "Pulls the weights a little towards zero at every step, so the network does not fit noise. 0 is off.",
    "net_act": "What each hidden unit does with its sum: sigmoid and tanh squash it, ReLU cuts everything below zero, SiLU is a smooth ReLU.",
    "net_init": "How the weights start: a small uniform range (the 1986 way), Glorot (keeps the signal's spread level for sigmoid and tanh) or He (for ReLU).",
    "net_target": "What the network is asked to answer: the distance divided by 20 metres, or the standardised natural logarithm of the distance (a miss then counts as a ratio).",
    "net_patience": "Training ends early when the validation error has not improved for this many epochs, and the weights of the best epoch are kept. Never = it runs all its epochs.",
    "net_batch": "How many boxes are used for each step of the weights.",
    "net_bn": "Batch normalisation: the numbers of each hidden layer are re-centred and re-scaled over the batch before the activation.",
    "cl_folds": "The k nearest neighbours and gradient boosting choose their settings by cross-validation, in folds that keep a recording whole.",
    "cl_width": "The log-linear regression normally uses the height of the box; ticked, it uses the width too.",
    "cl_blr": "Gradient boosting tries each of these learning rates (separated by commas) and keeps the one that cross-validates best.",
    "cl_bdepth": "Gradient boosting tries each of these tree depths (separated by commas) and keeps the one that cross-validates best.",
    "cl_biter": "The most boosting rounds (trees) gradient boosting may use.",
    "cl_gprows": "The Gaussian process gets slow with many boxes: it is fitted on at most this many (a random choice of the training boxes).",
    "cl_gprest": "How many times the Gaussian process restarts its search for its settings.",
    "python": "The Python that runs the training. It needs torch (the CUDA build, for your GPU) and ultralytics. "
              "When OpenPara's own Python is the one chosen and it has neither, OpenPara can download them for you.",
}


def hint(key_or_text):
    lab = QLabel(HINTS.get(key_or_text, key_or_text))
    lab.setWordWrap(True)
    lab.setStyleSheet("color:#6a7790; font-size:11px;")
    return lab


HINTS.update({
    "lid_range": "The farthest distance the network is asked for. A dot at or beyond it counts as \"range or more\" (an answer of the range is right for it). Leave it at the first setting and the "
                 "range is taken from the dots: the distance that 99 dots in 100 are within, rounded up to 5 m. The histogram on the right shows where it falls.",
    "lid_share": "About how much of the pictures to hold out, in per cent. Whole recordings are held out (the table on the Data page says which), so the share can only come close: "
                 "the window says what it got. A recording you mark Training or Validation there is not moved by it.",
    "lid_stride_train": "Of each recording that trains, use the 1st picture, then every Nth one (1 = every picture, 11 = one in eleven, ten left out between two used ones). "
                        "Neighbouring pictures are nearly the same picture, so thinning them out costs little and the run is many times shorter. Nothing is deleted.",
    "lid_stride_val": "The same for the recordings that are held out: only every Nth picture is scored. It can be larger than the one for training, since scoring needs fewer pictures.",
    "lid_cores": "How many of this computer's cores to use for the work before and between epochs: looking at and linking the pictures, reading the statistics, and the helpers that load "
                 "and change the pictures while the network trains (the training itself runs on the graphics card). Automatic uses most of them: up to 16 threads for the files and, for loading, "
                 "4 helpers on a small computer and up to 12 on a big one. A number here is used for both.",
    "lid_slam": "SLAM map dots. Each recording is placed by the SLAM engine (from all its pictures) and its map keeps the places the LiDAR saw again and again, at the same spot and never "
                "seen through afterwards. With this on, the training frames of the run's copy also get the map's dots that are at least this sure (the cutoff), added to their own dots: the own "
                "dots are never moved or removed, and the held-out frames stay as recorded. The first run places each recording (minutes, several at a time); the maps are kept in the project "
                "and read from then on. Stride works as before: it chooses the frames, the map only adds dots to them.",
    "lid_fixes": "The dot corrections you confirmed in Correct dots... (Data page, LiDAR). With this on, a run makes them in its own copy of the pictures: a corrected training picture trains with "
                 "its corrected dots, a corrected held-out picture is scored against them, each on the side it is on. The corrected scores are not comparable with scores made against the original dots. "
                 "Your pictures, annotations and the Annotator's files are never changed; off, the run uses the dots as recorded and keeps the corrections for later.",
    "lid_calibration": "The Gimble's calibration file (gimble_calibration.json from its settings folder: the lens and where the LiDAR sits, found with the wall squares). When one is chosen, the depth images of "
                       "every recording that was made with another calibration are done again with it as the run starts, so the LiDAR dots land on the right pixels, also toward the corners. Only the run's own "
                       "copy is changed: your pictures, annotations and project are never touched, and a recording made with the same calibration is used as it is. A recording that kept its raw LiDAR points "
                       "is done exactly; one that did not is done from its depth image alone (a dot the first lens drew in the wrong place stays wrong). The file is copied into the project, so the run "
                       "does not need the Gimble's thumb drive. Leave it empty to use the depth images as they were recorded.",
    "lid_seed": "The seed for choosing what is held out, for the order of the pictures and for the weights the network starts from. The same seed gives the same run.",
    "lid_epochs": "How many times the network goes through all the training frames.",
    "lid_patience": "The run ends early when the held-out score has not improved for this many epochs, and the best epoch is kept as the model. Epochs only count once the learning rate has come "
                    "down to half of its largest value (about 58 % of the way through the run), because the score often goes flat while the rate is high and improves as it falls. "
                    "Never = it runs all its epochs. A good start: about a fifth of the epochs.",
    "lid_batch": "How many pictures the GPU handles at once. If training runs out of memory, lower it.",
    "lid_width": "How many pixels across the network sees the picture (the height follows the picture's shape, in multiples of 16). Smaller is faster; the network cannot see what is smaller than a pixel of it.",
    "lid_lr": "The largest learning rate of the cycle (it rises, then falls to nearly nothing).",
    "lid_wd": "How hard every weight of the network is pulled back toward zero at each step. A weight stays large only if the training keeps asking for it, which favours what holds for many "
              "pictures over what fits a few of them: a way to hold back a network that does far better on the pictures it trains on than on the ones it has not seen. "
              "Soft (1e-4) is what every run used before this setting. Moderate is 0.01 and Aggressive is 0.05; too strong a level makes the training error rise and the held-out score worse. "
              "The pull of each step is the learning rate times this number, so a higher learning rate pulls harder at the same level, and a run with more pictures (more steps) pulls harder in all.",
    "lid_weights": "Ticked, a cell of the target pulls on the training as hard as it can be trusted: a cell with one dot, or with dots that lie far apart in distance (an edge, or the LiDAR "
                   "seeing through something), pulls less than a cell with several dots that agree, and never less than a fifth of it. The two limits are set from your own frames "
                   "and printed in the log. It changes how the network trains, not what it is or how it is scored: the held-out score counts every dot once, so a run compares directly "
                   "with one made without the weights. The log also shows the error split by how far the cells could be trusted. Unticked, every cell that holds a dot pulls the same.",
    "lid_support": "Ticked, the network also says where it cannot tell: for every cell it gives a chance that LiDAR dots lie close enough around it for a distance there to mean something, and a cell "
                   "below one half is left blank (black on the heat map): \"insufficient LiDAR support\". That is not \"far\" and not \"nothing there\": it is the network saying it is outside what it "
                   "can predict, for any reason (beyond the range, dots too sparse, the corner of the lens, glass, a dark surface). It learns this from your own pictures: a cell with a dot near it is "
                   "supported, a cell with no dot anywhere near it (how near is set from the gaps between dots in your frames, and printed in the log) is not, and a cell in between is not asked. "
                   "The distances are trained as before and the held-out score still counts every dot once; the log adds how many dots fall in blank cells and the error at the dots that were answered. "
                   "Unticked, the network gives a distance in every cell, as every run did before. A file made with this ticked cannot be read by an older Trainer.",
    "lid_head": "What the network answers with for every cell. Distance ranges: a chance for each of a few dozen ranges of distance, trained against a bell of credit around the true distance "
                "(the ranges next to the right one are partly right), so a wrong cell costs a limited amount and a cell that could be near or far can say so; the distance shown on the heat map is the "
                "median of the chances. One number: the distance itself, as before. The heat map, Model testing and the score work the same with both. A file made with distance ranges "
                "cannot be opened by an older Trainer.",
    "lid_bins": "How many ranges the distance is split into, from the nearest the LiDAR answers to the maximum range. Each is the same per cent wider than the one before, so a range at 1 m is "
                "as wide, in per cent, as one at 20 m. More ranges read finer; fewer train faster.",
    "lid_soft": "How wide the bell of credit around the true distance is, in per cent of the distance: 10 means a range 10 % away still gets about 60 % of the credit of the right one. Wider is "
                "more forgiving of a LiDAR dot that is a little off; narrower asks the network to be exact. Keep it near the width of one range or more.",
})


def tip(widget, key):
    widget.setToolTip(HINTS[key])
    return widget


def same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def pane_head(text):
    """The small heading of a pane ("RUN"), the same as in the rest of the program."""
    lb = QLabel(text.upper())
    lb.setStyleSheet("color:#4a5872; font-size:11px; font-weight:600; letter-spacing:1px;")
    return lb


class Num(QLineEdit):
    """A number box: right-aligned, shows the number as short as it can ("0.001"), and says (changed) when a new one was typed."""
    changed = pyqtSignal()

    def __init__(self, value=0.0, lo=0.0, hi=1e9):
        super().__init__()
        self.lo, self.hi, self._v = lo, hi, float(value)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.setValue(value)
        self.editingFinished.connect(self._done)

    def value(self):
        return self._v

    def setValue(self, v):
        self._v = min(self.hi, max(self.lo, float(v)))
        self.setText(f"{self._v:g}")

    def _done(self):
        try:
            v = float(self.text().replace(",", "."))
        except ValueError:
            v = self._v
        old = self._v
        self.setValue(v)
        if self._v != old:
            self.changed.emit()


class Poster:
    """Runs a function in the window's thread (for work done in a background thread)."""

    def __init__(self):
        from PyQt6.QtCore import QObject, pyqtSignal

        class _P(QObject):
            call = pyqtSignal(object)

        self._p = _P()
        self._p.call.connect(lambda fn: fn())

    def __call__(self, fn):
        self._p.call.emit(fn)


def make_tab(path=None):
    if importlib.util.find_spec("PIL") is None or importlib.util.find_spec("numpy") is None:
        return MissingPackages("The Trainer needs these packages first:\n\n    pip install pillow numpy opencv-python")
    if not os.path.isdir(tc.ANNOTATOR_APP):
        return MissingPackages("The Trainer uses the Annotator add-on's code for its dataset merge and model files.\n\n"
                               "Install the Annotator add-on first (File > Add-ons).")
    if path:
        os.makedirs(path, exist_ok=True)
        return TrainerTab(path)
    return TrainerTab(tc.untitled_dir(), temp=True)


class MissingPackages(QWidget):
    def __init__(self, text):
        super().__init__()
        self.path = None
        self.host = None
        lay = QVBoxLayout(self)
        lab = QLabel(text)
        lab.setWordWrap(True)
        lay.addWidget(lab)
        lay.addStretch(1)

    def title(self):
        return "Trainer"


class TrainerTab(QWidget):
    def __init__(self, root, temp=False):
        super().__init__()
        self.kind = "trainer"
        self.host = None
        self.temp_root = root if temp else None
        self.path = None if temp else root
        self.post = Poster()
        self.setAcceptDrops(True)                              # model files (.pt) dropped on the window are imported
        self.job = None
        self.env = None
        self._bg = False
        self._pkg = None                                       # while torch / ultralytics are being downloaded: {'stop', 't0', 'text'}
        self._offered = False                                  # the download was offered once on its own (the button stays)
        self._prep = None                                      # while a run is being prepared: {'stop', 'stage', 'done', 'total', 't0', ...}
        self._closed = False
        self._distort_pictures = 0
        self._counted = False                                  # the boxes (and the LiDAR split) are counted only when "Count" is pressed or a run takes its pictures: reading every label file is what makes a big project slow to open
        self._count_cache = {}                                 # {picture id: [(class id, has a distance), ...]} so a click that changes the sides does not read the files again
        self._loading = False
        self.workbench_block = None                            # set by the Workbench block that opened this window (set_workbench_block)
        self.ac, self.dz, self.sz, self.ml = tc.libs()
        self.cfg = self.sz.load_config()
        self.me = self.sz.identity(self.cfg)
        self.tp = tc.TrainingProject(root)
        self._loading = True                                   # building the widgets must not write their empty values into the settings
        self._build()
        self._loading = False
        self._infos = {}
        t0 = time.perf_counter()
        self.refresh_all()
        self._opened_note(time.perf_counter() - t0)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(500)
        QTimer.singleShot(400, self.check_env)

    # ------------------------------------------------------------------ the tab protocol
    def title(self):
        if self.path:
            b = os.path.basename(self.path.rstrip("/\\"))
            return b[:-len(".training")] if b.lower().endswith(".training") else b
        return "Trainer"

    def is_dirty(self):
        return self.temp_root is not None and bool(self.tp.data.manifest["images"])

    def running(self):
        return self.job is not None and self.job.poll() is None

    def preparing(self):
        """True between pressing Start training and the training program starting (distorted copies, the run's copy of the data)."""
        return self._prep is not None

    def can_close(self):
        if self.running():
            r = QMessageBox.question(self, "Training is running", "A model is still training. Closing this tab stops it and nothing is saved from the run.\n\nStop training and close?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                return False
            self.job.stop()
        if self.preparing():
            QMessageBox.information(self, "Please wait", "The training data is still being prepared. Press Cancel to stop that, then close the tab.")
            return False
        if self._pkg:
            r = QMessageBox.question(self, "Download running", "torch and ultralytics are still being downloaded. Closing this tab cancels the download.\n\nCancel it and close?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                return False
            self._pkg["stop"] = True
        if self._bg:
            QMessageBox.information(self, "Please wait", "An import or export is still running. Close the tab when it has finished.")
            return False
        return True

    def shutdown(self):
        self.timer.stop()
        self._closed = True
        if self._prep:
            self._prep["stop"] = True                          # the preparation thread ends at its next picture
        if self._pkg:
            self._pkg["stop"] = True                           # so does the download
        if self.running():
            self.job.stop()
        if self.temp_root:
            shutil.rmtree(self.temp_root, ignore_errors=True)

    def save(self, as_new=False):
        """Gives an unsaved project its folder (everything is copied there); Save As copies a saved one."""
        if self.temp_root is None and not as_new:
            return True
        if self.running() or self._bg or self.preparing():
            QMessageBox.information(self, "Save", "Wait for the training / import to finish, then save.")
            return False
        start = (self.path or "Trainer") if as_new else "Trainer.training"
        path, _ = QFileDialog.getSaveFileName(self, "Save the training project (a folder)", start, "Training project (*.training)")
        if not path:
            return False
        if not path.lower().endswith(".training"):
            path += ".training"
        if self.path and same_path(path, self.path):
            return True
        try:
            self.tp.data.save_manifest()
            self.tp.save()
            shutil.copytree(self.tp.root, path, dirs_exist_ok=True)
        except OSError as e:
            QMessageBox.critical(self, "Save", f"Could not save the project: {e}")
            return False
        old, self.temp_root = self.temp_root, None
        self.path = path
        self.tp = tc.TrainingProject(path)
        if old:
            shutil.rmtree(old, ignore_errors=True)
        self.refresh_all()
        return True

    def _busy(self, text):
        fn = getattr(self.host, "busy", None)
        import contextlib
        return fn(text) if callable(fn) else contextlib.nullcontext()

    # ------------------------------------------------------------------ the window
    KIND_BUTTONS = {                                       # model type -> ribbon text, icon, what it is
        "yolo": ("Detector", "trn_detector", "Classes + boxes: a YOLO model that finds objects in a picture and says what they are."),
        "yolo_distance": ("Detector +\ndistance", "trn_detector_dist", "Classes + boxes + distance: that detector, then a separate model that says how far each box is."),
        "classical_regress": ("Distance:\nclassic", "trn_dist_classic", "Distance only: the formula k / height and four regressors; they train in seconds on the processor."),
        "nn_ladder": ("Distance:\nnetwork", "trn_dist_network", "Distance only: a small neural network, on a ladder of recipes from 1986 to today."),
        "lidar_net": ("Distance:\nLiDAR", "trn_lidar", "Distance for every part of the picture: a network that learns from the LiDAR dots of your recordings and then needs only the camera."),
    }
    ABOUT = {
        "yolo": "Classes + boxes.\n\nA YOLO model that finds objects in a picture and says what they are. It starts from random weights: nothing pretrained is used, so it needs many "
                "pictures and epochs.\n\nChoose its size and the number of epochs on the left. To train further from a model you already made, tick Continue from existing model.",
        "yolo_distance": "Classes + boxes + distance.\n\nTwo models trained one after the other. First that same YOLO model; then a separate, small distance model that is told a box and "
                         "its class and answers how far away it is, in metres. It learns that from the LiDAR distances picked on boxes in the Annotator.\n\nEach is scored by itself, "
                         "then both together, and they are saved as one model (the kind the Gimble uses to show distance).",
        "classical_regress": "Distance only: classic.\n\nNo boxes are found. The model is told a box (where it is and how big) and answers how far away it is. The formula k / height, a "
                             "log-linear regression, k nearest neighbours, gradient boosting and a Gaussian process.\n\nThey train in seconds to minutes on the processor, need no torch, "
                             "and are kept in this project. Choose one on the left, or all five to compare them.",
        "lidar_net": "Distance: LiDAR network.\n\nNo boxes. The network is given the picture and nothing else and answers, for every pixel, how far away it is: a depth heat map. It learns that "
                     "from the LiDAR dots of every frame with a depth image (annotated or not), from random weights, and is scored at dots it has not seen: whole recordings, or blocks of "
                     "pictures, are held out.\n\nThe size \"Plain interpolation only\" trains nothing and needs no PyTorch: it fills in hidden dots from the other dots, which is what a "
                     "network has to beat. The run always prints that baseline first.",
    }

    def _build(self):
        import annotator_ribbon as rib                      # the Annotator's ribbon: tabs of big buttons, as in the Part window
        self._rib = rib
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.ribbon = rib.Ribbon()
        outer.addWidget(self.ribbon)
        self.pages = QStackedWidget()                        # one page for each ribbon tab: Data, Model, Train, Setup
        outer.addWidget(self.pages, 1)
        foot = QWidget()                                     # the status bar: the project and where its data comes from, what is going on, what the page is about
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(8, 2, 8, 2)
        self.foot_lbl = QLabel("")
        self.foot_lbl.setStyleSheet(f"color:{ui_kit.MUTED};")
        self.status = QLabel("")
        self.status.setStyleSheet(f"color:{ui_kit.WARN};")
        self.foot_info = QLabel("")
        self.foot_info.setStyleSheet(f"color:{ui_kit.MUTED};")
        fl.addWidget(self.foot_lbl)
        fl.addWidget(self.status, 1)
        fl.addWidget(self.foot_info)
        outer.addWidget(foot)
        self._rows = []                                      # the Model page's rows: (kinds it is for, label, field)
        self._kind_buttons = {}
        self._start_buttons, self._stop_buttons = [], []
        self._own_lrs = []
        self.net_hidden = [32, 32]
        self.type_box = QComboBox(self)                      # the kind of model is held by this box; the ribbon's kind buttons set it (it is never shown)
        self.type_box.hide()
        for k, spec in tc.model_types().items():
            self.type_box.addItem(spec["label"], k)
        self.type_box.currentIndexChanged.connect(lambda _i: self._sync_kind_buttons())
        self.type_box.currentIndexChanged.connect(lambda _i: self._type_changed())
        self.data_page = self._build_data_page()
        self.model_page = self._build_model_page()
        self.train_page = self._build_train_page()
        self.setup_page = self._build_setup_page()
        for p in (self.data_page, self.model_page, self.train_page, self.setup_page):
            self.pages.addWidget(p)
        self.panel_pages = [self.data_page, self.model_page]  # what waits while a run is being prepared
        self._build_ribbon()
        self.ribbon.currentChanged.connect(self._on_ribbon_tab)
        self._live_reset()

    def _pane(self, head=None):
        """A bordered panel with a small heading, as on the boards; returns it and its layout."""
        f = QFrame()
        f.setObjectName("pane")
        f.setStyleSheet(f"QFrame#pane{{border:1px solid {ui_kit.LINE};}}")
        v = QVBoxLayout(f)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)
        if head:
            v.addWidget(pane_head(head))
        return f, v

    @staticmethod
    def _scrolled(layout_owner_margins=(0, 0, 0, 0)):
        """A scroll area with a widget in it; returns (area, the widget's layout)."""
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(*layout_owner_margins)
        iv.setSpacing(6)
        sc.setWidget(inner)
        return sc, iv

    # ---- Data: the sets and the classes, and the distortions
    def _build_data_page(self):
        page = QWidget()
        h = QHBoxLayout(page)
        h.setContentsMargins(6, 6, 6, 4)
        h.setSpacing(6)
        left, gv = self._pane("Data")
        self.sets_table = QTableWidget(0, 5)
        self.sets_table.setHorizontalHeaderLabels(["Set", "Pictures", "Annotated", "Use as", "Now"])
        hh = self.sets_table.horizontalHeader()                    # the set's name takes what is left; "Use as" is never cut off
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.sets_table.setColumnWidth(3, 140)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.sets_table.setColumnHidden(4, True)                  # (the LiDAR network only: what the settings make of each recording)
        self.sets_table.verticalHeader().setVisible(False)
        self.sets_table.setMinimumHeight(120)
        gv.addWidget(self.sets_table, 1)
        gv.addWidget(ui_kit.note("A set marked Validation is never trained on: it is only used for the scores, so they say how the model does on pictures it has not seen. "
                                 "Split in blocks does the same for part of a set: Auto split... gives blocks of pictures in a row to training or validation, balanced."))
        self.data_info = QLabel("")
        self.data_info.setWordWrap(True)
        gv.addWidget(self.data_info)
        gv.addWidget(pane_head("Classes to train on"))
        self.class_list = QListWidget()
        self.class_list.setMaximumHeight(130)
        self.class_list.itemChanged.connect(lambda _i: self._classes_changed())
        gv.addWidget(self.class_list)
        right, rv = self._pane("Distortions")
        sc, dv = self._scrolled()
        rv.addWidget(sc, 1)
        self.dist_intro = ui_kit.note("")
        dv.addWidget(self.dist_intro)
        self.dist_on = QCheckBox("")
        self.dist_on.toggled.connect(lambda _c: self._dist_changed())
        dv.addWidget(self.dist_on)
        self.dist_box = QWidget()
        form = QFormLayout(self.dist_box)
        self.dist_checks, self.dist_spins, self.dist_rows = {}, {}, {}
        lx = tc.lidar_distort()
        self._lidar_keys = tuple(t[0] for t in lx.TYPES)                       # haze and shift: the LiDAR network's own
        for key, label, rk, lo, hi, dec, _neutral in tuple(tc.DISTORTION_TYPES) + tuple(lx.TYPES):
            holder = QWidget()
            hv = QVBoxLayout(holder)
            hv.setContentsMargins(0, 0, 0, 0)
            hv.setSpacing(2)
            row = QHBoxLayout()
            cb = QCheckBox(label)
            cb.toggled.connect(lambda _c: self._dist_changed())
            lo_s, hi_s = self._spin(lo, hi, dec), self._spin(lo, hi, dec)
            if key in self._lidar_keys:
                lo_s.setSingleStep(0.01)
                hi_s.setSingleStep(0.01)
            lo_s.valueChanged.connect(lambda _v: self._dist_changed())
            hi_s.valueChanged.connect(lambda _v: self._dist_changed())
            row.addWidget(cb, 1)
            row.addWidget(QLabel("from"))
            row.addWidget(lo_s)
            row.addWidget(QLabel("to"))
            row.addWidget(hi_s)
            if key == "blur":
                ch = self._spin(0.0, 1.0, 2)
                ch.valueChanged.connect(lambda _v: self._dist_changed())
                row.addWidget(QLabel("chance"))
                row.addWidget(ch)
                self.dist_spins["blur_chance"] = ch
            for wdg in (cb, lo_s, hi_s):
                wdg.setToolTip(HINTS[key])
            hv.addLayout(row)
            hv.addWidget(hint(key))
            form.addRow(holder)
            self.dist_checks[key] = cb
            self.dist_spins[key] = (lo_s, hi_s)
            self.dist_rows[key] = holder
        self.dist_share_w = QWidget()                                          # the LiDAR network: how many of the pictures are changed
        sv = QVBoxLayout(self.dist_share_w)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(2)
        srow = QHBoxLayout()
        srow.addWidget(QLabel("Share of the pictures changed:"), 1)
        self.dist_share = self._spin(0.0, 1.0, 2)
        self.dist_share.valueChanged.connect(lambda _v: self._dist_changed())
        srow.addWidget(self.dist_share)
        sv.addLayout(srow)
        sv.addWidget(hint("share"))
        tip(self.dist_share, "share")
        form.addRow(self.dist_share_w)
        self.dist_count_w = QWidget()                                          # the other types: copies made once, before the training
        cv = QVBoxLayout(self.dist_count_w)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(2)
        crow = QHBoxLayout()
        crow.addWidget(QLabel("Copies per training picture:"), 1)
        self.dist_count = QSpinBox()
        self.dist_count.setRange(1, 30)
        self.dist_count.valueChanged.connect(lambda _v: self._dist_changed())
        tip(self.dist_count, "count")
        crow.addWidget(self.dist_count)
        cv.addLayout(crow)
        cv.addWidget(hint("count"))
        form.addRow(self.dist_count_w)
        self.dist_preview = tpv.DistortionPreview()
        self._prev_timer = QTimer(self)
        self._prev_timer.setSingleShot(True)
        self._prev_timer.setInterval(150)
        self._prev_timer.timeout.connect(self._dist_preview_now)
        side = QHBoxLayout()
        side.setSpacing(10)
        side.addWidget(self.dist_box, 1)
        side.addWidget(self.dist_preview, 0, Qt.AlignmentFlag.AlignTop)
        dv.addLayout(side)
        self.dist_foot = ui_kit.note("")
        dv.addWidget(self.dist_foot)
        self.dist_note = QLabel("")                            # how much work the next start has: the copies still to make
        self.dist_note.setWordWrap(True)
        dv.addWidget(self.dist_note)
        self.dist_clear = QPushButton("Delete the distorted copies")
        self.dist_clear.clicked.connect(self.clear_distortions)
        dv.addWidget(self.dist_clear)
        dv.addStretch(1)
        h.addWidget(left, 1)
        h.addWidget(right, 1)
        return page

    # ---- Model: what is trained (the kind is chosen in the ribbon)
    def _build_model_page(self):
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(6, 6, 6, 4)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        lay.addWidget(split)
        left, lv = self._pane()
        sc, iv = self._scrolled()
        lv.addWidget(sc, 1)
        # the layers of a network
        self.layers_box = QWidget()
        lb = QVBoxLayout(self.layers_box)
        lb.setContentsMargins(0, 0, 0, 0)
        lb.setSpacing(4)
        hrow = QHBoxLayout()
        hrow.addWidget(pane_head("Layers"))
        hrow.addStretch(1)
        self.layer_add, self.layer_del = QPushButton("+ layer"), QPushButton("- layer")
        for b, t in ((self.layer_add, "Adds a hidden layer (as wide as the last one)."), (self.layer_del, "Takes the last hidden layer away (one stays).")):
            b.setToolTip(t)
            hrow.addWidget(b)
        self.layer_add.clicked.connect(lambda _c=False: self._layer_add())
        self.layer_del.clicked.connect(lambda _c=False: self._layer_del())
        lb.addLayout(hrow)
        self.layers_table = QTableWidget(0, 4)
        self.layers_table.setHorizontalHeaderLabels(["Layer", "Neurons", "Activation", "Parameters"])
        hh = self.layers_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2, 3):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.layers_table.verticalHeader().setVisible(False)
        self.layers_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.layers_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        tip(self.layers_table, "layers")
        lb.addWidget(self.layers_table)
        iv.addWidget(self.layers_box)
        self.learn_head = pane_head("Settings")
        iv.addWidget(self.learn_head)
        mf = self.model_form = QFormLayout()
        mf.setVerticalSpacing(6)
        iv.addLayout(mf)

        def row(kinds, label, field, key=None):
            lab = None
            if label is None:
                mf.addRow(field)
            else:
                lab = label if isinstance(label, QLabel) else QLabel(label)
                mf.addRow(lab, field)
            if key:
                tip(field, key)
                if lab is not None:
                    lab.setToolTip(HINTS[key])
            self._rows.append((kinds, lab, field))
            return lab

        ALL, YOLO, NET, CLS, LID = ("yolo", "net", "classic", "lidar"), ("yolo",), ("net",), ("classic",), ("lidar",)
        self.size_box = QComboBox()
        self.size_box.currentIndexChanged.connect(lambda _i: self._size_changed())
        self.size_label = row(ALL, "Size", self.size_box, "size")
        # -- the network
        self.net_loss = self._combo((("Mean squared error", "mse"), ("Smooth L1 (beta 0.1)", "smooth_l1")), "net_loss")
        row(NET, "Loss", self.net_loss)
        self.net_opt = self._combo((("Plain gradient descent", "plain"), ("With momentum", "momentum"), ("Adam", "adam"), ("AdamW", "adamw")), "net_opt")
        row(NET, "Optimiser", self.net_opt)
        self.net_lr = Num(0.001, 1e-7, 10.0)
        self.net_lr.changed.connect(self._net_changed)
        row(NET, "Learning rate", self.net_lr, "net_lr")
        self.net_mom = Num(0.9, 0.0, 0.999)
        self.net_mom.changed.connect(self._net_changed)
        row(NET, "Momentum", self.net_mom, "net_mom")
        self.net_wd = Num(0.0, 0.0, 1.0)
        self.net_wd.changed.connect(self._net_changed)
        row(NET, "Weight decay", self.net_wd, "net_wd")
        self.net_act = self._combo((("Sigmoid", "sigmoid"), ("tanh", "tanh"), ("ReLU", "relu"), ("SiLU", "silu")), "net_act")
        row(NET, "Activation", self.net_act)
        self.net_init = self._combo((("Uniform (-0.1, 0.1)", "uniform"), ("Glorot", "glorot"), ("He", "he")), "net_init")
        row(NET, "Initialisation", self.net_init)
        self.net_target = self._combo((("Distance / 20", "d20"), ("Standardised ln distance", "log_std")), "net_target")
        row(NET, "Target", self.net_target)
        # -- the classic regressors
        self.cl_folds = self._spinbox(2, 10, 5, "cl_folds")
        row(CLS, "Cross-validation folds", self.cl_folds)
        self.cl_width = QCheckBox("Log-linear: use the box width too")
        self.cl_width.toggled.connect(lambda _c: self._model_changed())
        row(CLS, None, self.cl_width, "cl_width")
        self.cl_blr = QLineEdit("0.03, 0.1")
        self.cl_blr.editingFinished.connect(self._model_changed)
        row(CLS, "Boosting learning rates", self.cl_blr, "cl_blr")
        self.cl_bdepth = QLineEdit("2, 3, 4")
        self.cl_bdepth.editingFinished.connect(self._model_changed)
        row(CLS, "Boosting depths", self.cl_bdepth, "cl_bdepth")
        self.cl_biter = self._spinbox(10, 5000, 500, "cl_biter")
        row(CLS, "Boosting rounds (at most)", self.cl_biter)
        self.cl_gprows = self._spinbox(100, 100000, 6000, "cl_gprows")
        row(CLS, "Gaussian process: most boxes", self.cl_gprows)
        self.cl_gprest = self._spinbox(0, 20, 2, "cl_gprest")
        row(CLS, "Gaussian process: restarts", self.cl_gprest)
        # -- the LiDAR network
        self.lid_range = self._spinbox(0, 200, 0, "lid_range")
        self.lid_range.setSpecialValueText("from the dots")
        self.lid_range.setSuffix(" m")
        row(LID, "Maximum range", self.lid_range, "lid_range")
        self.lid_share = self._spinbox(1, 90, 20, "lid_share")
        self.lid_share.setSuffix(" %")
        row(LID, "Held out (recordings)", self.lid_share, "lid_share")
        self.lid_stride_train = self._spinbox(1, 100000, 1, "lid_stride_train")
        self.lid_stride_train.setPrefix("one in ")
        self.lid_stride_train.setSpecialValueText("every picture")
        row(LID, "Train on", self.lid_stride_train, "lid_stride_train")
        self.lid_stride_val = self._spinbox(1, 100000, 1, "lid_stride_val")
        self.lid_stride_val.setPrefix("one in ")
        self.lid_stride_val.setSpecialValueText("every picture")
        row(LID, "Score on", self.lid_stride_val, "lid_stride_val")
        self.lid_epochs = self._spinbox(1, 5000, 40, "lid_epochs")
        row(LID, "Epochs", self.lid_epochs, "lid_epochs")
        self.lid_patience = self._spinbox(0, 1000, 0, "lid_patience")
        self.lid_patience.setSpecialValueText("never")
        row(LID, "Stop early after (epochs)", self.lid_patience, "lid_patience")
        self.lid_batch = self._spinbox(1, 256, 8, "lid_batch")
        row(LID, "Batch size", self.lid_batch, "lid_batch")
        self.lid_width = self._spinbox(64, 1024, 320, "lid_width")
        self.lid_width.setSuffix(" px")
        row(LID, "Picture width", self.lid_width, "lid_width")
        self.lid_lr = Num(0.002, 1e-6, 1.0)
        self.lid_lr.changed.connect(self._model_changed)
        row(LID, "Learning rate", self.lid_lr, "lid_lr")
        self.lid_wd = QComboBox()
        for text, data in (("Soft (1e-4, as before)", "soft"), ("Moderate (0.01)", "moderate"), ("Aggressive (0.05)", "aggressive")):
            self.lid_wd.addItem(text, data)
        self.lid_wd.currentIndexChanged.connect(lambda _i: self._model_changed())
        row(LID, "Weight decay", self.lid_wd, "lid_wd")
        self.lid_head = QComboBox()
        for text, data in (("Distance ranges (a spread of chances)", "bins"), ("One number per cell", "number")):
            self.lid_head.addItem(text, data)
        self.lid_head.currentIndexChanged.connect(lambda _i: self._lid_head_changed())
        row(LID, "Answer with", self.lid_head, "lid_head")
        self.lid_bins = self._spinbox(8, 256, 64, "lid_bins")
        row(LID, "Distance ranges", self.lid_bins, "lid_bins")
        self.lid_soft = self._spinbox(1, 50, 10, "lid_soft")
        self.lid_soft.setSuffix(" %")
        row(LID, "Softness", self.lid_soft, "lid_soft")
        self.lid_weights = QCheckBox("Weight cells by how well their dots agree")
        self.lid_weights.setChecked(True)
        self.lid_weights.toggled.connect(lambda _c: self._model_changed())
        row(LID, None, self.lid_weights, "lid_weights")
        self.lid_support = QCheckBox("Say \"insufficient LiDAR support\" where it cannot tell")
        self.lid_support.setChecked(True)
        self.lid_support.toggled.connect(lambda _c: self._model_changed())
        row(LID, None, self.lid_support, "lid_support")
        self.lid_seed = self._spinbox(0, 999999, 0, "lid_seed")
        row(LID, "Seed", self.lid_seed, "lid_seed")
        self.lid_cores = self._spinbox(0, 64, 0, "lid_cores")
        self.lid_cores.setSpecialValueText("automatic")
        row(LID, "Cores to use", self.lid_cores, "lid_cores")
        self._cal_path = ""
        cal_box = QWidget()
        cal_lay = QHBoxLayout(cal_box)
        cal_lay.setContentsMargins(0, 0, 0, 0)
        self.lid_cal_label = QLabel("")
        self.lid_cal_label.setWordWrap(True)
        self.lid_cal_choose = QPushButton("Choose file ...")
        self.lid_cal_choose.clicked.connect(self._cal_choose)
        self.lid_cal_clear = QPushButton("Clear")
        self.lid_cal_clear.clicked.connect(self._cal_clear)
        cal_lay.addWidget(self.lid_cal_label, 1)
        cal_lay.addWidget(self.lid_cal_choose)
        cal_lay.addWidget(self.lid_cal_clear)
        row(LID, "Calibration", cal_box, "lid_calibration")
        self._cal_show()
        slam_box = QWidget()
        slam_lay = QHBoxLayout(slam_box)
        slam_lay.setContentsMargins(0, 0, 0, 0)
        self.lid_slam = QComboBox()
        self.lid_slam.addItem("Off: the dots as recorded", "off")
        self.lid_slam.addItem("Add the map's sure dots to the training frames", "add")
        self.lid_slam.currentIndexChanged.connect(lambda _i: (self._slam_show(), self._model_changed()))
        self.lid_slam_cut = QDoubleSpinBox()
        self.lid_slam_cut.setRange(0.0, 1.0)
        self.lid_slam_cut.setSingleStep(0.05)
        self.lid_slam_cut.setDecimals(2)
        self.lid_slam_cut.setValue(0.75)
        self.lid_slam_cut.setPrefix("at least ")
        self.lid_slam_cut.valueChanged.connect(lambda _v: self._model_changed())
        slam_lay.addWidget(self.lid_slam, 1)
        slam_lay.addWidget(self.lid_slam_cut)
        row(LID, "SLAM map dots", slam_box, "lid_slam")
        self._slam_show()
        self.lid_fixes = QCheckBox("Use the dot corrections I confirmed")
        self.lid_fixes.setChecked(True)
        self.lid_fixes.toggled.connect(lambda _c: self._model_changed())
        row(LID, "Dot corrections", self.lid_fixes, "lid_fixes")
        # -- what every trained kind has
        self.epochs = QSpinBox()
        self.epochs.setRange(1, 5000)
        self.epochs.valueChanged.connect(lambda _v: self._model_changed())
        self.epochs.setAlignment(Qt.AlignmentFlag.AlignRight)
        row(("yolo", "net"), "Epochs", self.epochs, "epochs")
        self.net_patience = self._spinbox(0, 1000, 50, "net_patience", net=True)
        self.net_patience.setSpecialValueText("never")
        row(NET, "Stop early after", self.net_patience)
        self.more = {}
        for key, label, lo, hi in (("patience", "Stop early after", 1, 1000), ("batch", "Batch size", 1, 512), ("imgsz", "Picture size (pixels)", 64, 2048)):
            sp = self._spinbox(lo, hi, lo, key)
            self.more[key] = sp
            row(YOLO, label, sp)
        self.net_batch = self._spinbox(1, 4096, 32, "net_batch", net=True)
        row(NET, "Batch size", self.net_batch)
        self.net_bn = QCheckBox()
        self.net_bn.toggled.connect(lambda _c: self._net_changed())
        row(NET, "Batch norm", self.net_bn, "net_bn")
        self.cont_on = QCheckBox("Continue from existing model")
        self.cont_on.toggled.connect(lambda _c: self._continue_changed())
        tip(self.cont_on, "continue")
        row(YOLO, None, self.cont_on)
        crow = QHBoxLayout()
        self.cont_box = QComboBox()
        self.cont_box.setMinimumWidth(200)
        self.cont_box.currentIndexChanged.connect(lambda _i: self._continue_changed())
        crow.addWidget(self.cont_box, 1)
        self.cont_browse = QPushButton("Browse...")
        self.cont_browse.clicked.connect(self.browse_model)
        crow.addWidget(self.cont_browse)
        self.cont_row = QWidget()
        self.cont_row.setLayout(crow)
        crow.setContentsMargins(0, 0, 0, 0)
        row(YOLO, None, self.cont_row)
        self.dist_only = QCheckBox("Keep the detector as it is: train only the distance model")
        self.dist_only.toggled.connect(lambda _c: self._model_changed())
        tip(self.dist_only, "dist_only")
        mf.addRow(self.dist_only)
        self._row_visible(self.dist_only, False)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("(optional)")
        self.name_edit.textChanged.connect(lambda _t: self._model_changed())
        row(ALL, "Model name", self.name_edit, "name")
        iv.addStretch(1)
        # the right side: the neurons of every layer (a network), or what the kind is; and the data
        right, rv = self._pane()
        self.kind_stack = QStackedWidget()
        net_page = QWidget()
        nv = QVBoxLayout(net_page)
        nv.setContentsMargins(0, 0, 0, 0)
        nv.addWidget(pane_head("Neurons per layer"))
        self.layer_bars = tch.LayerBars()
        nv.addWidget(self.layer_bars, 1)
        about = QWidget()
        av = QVBoxLayout(about)
        av.setContentsMargins(0, 0, 0, 0)
        av.addWidget(pane_head("About this kind"))
        self.about_label = QLabel("")
        self.about_label.setWordWrap(True)
        self.about_label.setAlignment(Qt.AlignmentFlag.AlignTop)
        av.addWidget(self.about_label)
        av.addStretch(1)
        self.kind_stack.addWidget(net_page)
        self.kind_stack.addWidget(about)
        lid_page = QWidget()
        lp = QVBoxLayout(lid_page)
        lp.setContentsMargins(0, 0, 0, 0)
        lp.addWidget(pane_head("The LiDAR dots"))
        self.lid_hist = tch.LidarHist()
        lp.addWidget(self.lid_hist, 1)
        self.lid_info = QLabel("")
        self.lid_info.setWordWrap(True)
        self.lid_info.setAlignment(Qt.AlignmentFlag.AlignTop)
        lp.addWidget(self.lid_info)
        self.lid_suggest = QPushButton("Use the suggested range")
        self.lid_suggest.setToolTip("Sets the maximum range to the one the dots suggest (99 dots in 100 are within it, rounded up to 5 m).")
        self.lid_suggest.clicked.connect(lambda _c=False: self._lidar_use_suggested())
        self.lid_view = QPushButton("View heat map...")
        self.lid_view.setToolTip("Look at a frame with the depth map over it: made by plain interpolation of the frame's own LiDAR dots, or by a network of the list below (it needs the training "
                                 "Python to have PyTorch). The dots, the boxes with a distance and the distance under the pointer can be shown.")
        self.lid_view.clicked.connect(lambda _c=False: self._lidar_view_open())
        self.lid_diag = QPushButton("Diagnostic...")
        self.lid_diag.setToolTip("The diagnostic report of the network chosen in the list of models below: where its error sits (by distance, recording, place in the picture, scale, alignment), "
                                 "written when it finished training. It can be copied (to paste into the chat) or saved as a text file where you choose.")
        self.lid_diag.clicked.connect(lambda _c=False: self._lidar_diag_open())
        brow = QHBoxLayout()
        brow.addWidget(self.lid_suggest)
        brow.addWidget(self.lid_view)
        brow.addWidget(self.lid_diag)
        brow.addStretch(1)
        lp.addLayout(brow)
        self.lid_fix = QPushButton("Correct dots...")
        self.lid_fix.setToolTip("The pictures the last run was furthest off on, worst first, on the training and the held-out side. Select the dots that are not where the photo shows them, move, stretch, "
                                "bend or delete them, and confirm the picture: the next run uses the corrected dots (the distances stay the ones the LiDAR measured).")
        self.lid_fix.clicked.connect(lambda _c=False: self._lidar_fix_open())
        self.lid_export = QPushButton("Export corrected data...")
        self.lid_export.setToolTip("Writes every picture of the LiDAR data, with your corrections in the dots, as a dataset: one folder for each recording, wholly training or wholly held out. "
                                   "Import it into another Trainer, or into the Annotator, to train on it again.")
        self.lid_export.clicked.connect(lambda _c=False: self._lidar_export())
        self.lid_import = QPushButton("Import corrected data...")
        self.lid_import.setToolTip("Takes in a dataset made by Export corrected data...: its recordings come with the side they were on (training or held out), whatever the share and seed say. "
                                   "It can be corrected further and exported again.")
        self.lid_import.clicked.connect(lambda _c=False: self._lidar_import())
        brow2 = QHBoxLayout()
        brow2.addWidget(self.lid_fix)
        brow2.addWidget(self.lid_export)
        brow2.addWidget(self.lid_import)
        brow2.addStretch(1)
        lp.addLayout(brow2)
        self.kind_stack.addWidget(lid_page)
        rv.addWidget(self.kind_stack, 1)
        rv.addWidget(pane_head("Data"))
        self.data_table = QTableWidget(1, 4)
        self.data_table.setHorizontalHeaderLabels(["Pictures", "Boxes", "Distance boxes", "Validation distance boxes"])
        self.data_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.data_table.verticalHeader().setVisible(False)
        self.data_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.data_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.data_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.data_table.setFixedHeight(self.data_table.horizontalHeader().sizeHint().height() + self.data_table.verticalHeader().defaultSectionSize() + 4)
        rv.addWidget(self.data_table)
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        left.setMinimumWidth(400)
        split.setSizes([440, 900])
        return page

    def _combo(self, items, key=None):
        box = QComboBox()
        for text, data in items:
            box.addItem(text, data)
        box.currentIndexChanged.connect(lambda _i: self._net_changed())
        if key:
            tip(box, key)
        return box

    def _spinbox(self, lo, hi, value, key=None, net=False):
        sp = QSpinBox()
        sp.setRange(lo, hi)
        sp.setValue(value)
        sp.setAlignment(Qt.AlignmentFlag.AlignRight)
        sp.valueChanged.connect((lambda _v: self._net_changed()) if net else (lambda _v: self._model_changed()))
        if key and key in HINTS:
            tip(sp, key)
        return sp

    # ---- Train: the runs, the numbers of the run that is training, the charts and the log
    def _build_train_page(self):
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(6, 6, 6, 4)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        lay.addWidget(split)
        left, lv = self._pane("Runs")
        self.runs_table = QTableWidget(0, 2)
        self.runs_table.horizontalHeader().setVisible(False)
        self.runs_table.verticalHeader().setVisible(False)
        self.runs_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.runs_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.runs_table.setColumnWidth(1, 150)
        self.runs_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.runs_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.runs_table.setMinimumHeight(150)
        lv.addWidget(self.runs_table, 2)
        self.now_head = pane_head("Now")
        lv.addWidget(self.now_head)
        self.now_table = QTableWidget(4, 2)
        for r, text in enumerate(("Epoch", "Validation median error", "Training median error", "Target reached at epoch")):
            it = QTableWidgetItem(text)
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.now_table.setItem(r, 0, it)
            self.now_table.setItem(r, 1, self._right_item("-"))
        self.now_table.horizontalHeader().setVisible(False)
        self.now_table.verticalHeader().setVisible(False)
        self.now_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.now_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.now_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.now_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.now_table.setFixedHeight(4 * self.now_table.verticalHeader().defaultSectionSize() + 4)
        lv.addWidget(self.now_table)
        lv.addWidget(pane_head("Models made here"))
        self.models_note = ui_kit.note("The Trained models window lists every model; right-click one here to export or remove it.")
        lv.addWidget(self.models_note)
        self.models_list = QListWidget()
        self.models_list.setMaximumHeight(110)
        self.models_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.models_list.customContextMenuRequested.connect(self._models_menu)
        lv.addWidget(self.models_list)
        right, rv = self._pane()
        self.prep_bar = QProgressBar()                         # shown while a run is being prepared (before the training program starts)
        self.prep_bar.setTextVisible(True)
        self.prep_bar.setVisible(False)
        rv.addWidget(self.prep_bar)
        self.run_label = QLabel("")
        self.run_label.setWordWrap(True)
        rv.addWidget(self.run_label)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log.setStyleSheet("font-family: Consolas, monospace;")
        self.charts = tch.ChartsPane()                         # the figures of a finished distance-network run (learning curves, learning rates, layer by layer, ...)
        live = QWidget()
        liv = QVBoxLayout(live)
        liv.setContentsMargins(0, 0, 0, 0)
        liv.setSpacing(2)
        self.live_note = ui_kit.note("")
        liv.addWidget(self.live_note)
        self.live_plots = {}
        for key in ("error", "grad", "units"):
            pw = tch.PlotWidget()
            pw.setMinimumSize(300, 170)
            self.live_plots[key] = pw
            liv.addWidget(pw, 1)
        self.live_plots["units"].setVisible(False)
        self.run_tabs = QTabWidget()
        self.run_tabs.setDocumentMode(True)
        self.run_tabs.addTab(live, "Live charts")
        self.run_tabs.addTab(self.log, "Log")
        self.run_tabs.addTab(self.charts, "Finished runs")
        self.run_tabs.setTabToolTip(2, "Charts of a finished distance-network run: learning curves, the learning-rate sweep, layer by layer, the error and the epochs by rung, a momentum toy.")
        self.live_tab = live
        rv.addWidget(self.run_tabs, 1)
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        left.setMinimumWidth(340)
        split.setSizes([420, 900])
        self.chk_error = QCheckBox("Error and loss curves")
        self.chk_grad = QCheckBox("Gradient norm per layer")
        self.chk_units = QCheckBox("Saturated and dead units")
        self.chk_error.setChecked(True)
        self.chk_grad.setChecked(True)
        for chk, key in ((self.chk_error, "error"), (self.chk_grad, "grad"), (self.chk_units, "units")):
            chk.toggled.connect(lambda on, k=key: self._live_visibility(k, on))
        self._live = {"rows": [], "mtime": None, "runs": [], "epochs": 0, "n_hidden": 1, "target": 0.075}
        return page

    @staticmethod
    def _right_item(text):
        it = QTableWidgetItem(text)
        it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
        it.setTextAlignment(int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
        return it

    # ---- Setup: the Python that trains, and what it has
    def _build_setup_page(self):
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(6, 6, 6, 4)
        pane, rv = self._pane("Training Python")
        prow = QHBoxLayout()
        self.py_box = QComboBox()
        self.py_box.setMinimumWidth(260)
        tip(self.py_box, "python")
        self.py_box.currentIndexChanged.connect(lambda _i: self._python_chosen())
        prow.addWidget(self.py_box, 1)
        rv.addLayout(prow)
        rv.addWidget(hint("python"))
        self.env_label = QLabel("Looking for a Python with torch, ultralytics and a GPU ...")
        self.env_label.setWordWrap(True)
        self.env_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        rv.addWidget(self.env_label)
        self.pkg_box = QWidget()                               # downloading torch / ultralytics for OpenPara's own Python: what it is doing
        pk = QHBoxLayout(self.pkg_box)
        pk.setContentsMargins(0, 0, 0, 0)
        self.pkg_bar = QProgressBar()
        self.pkg_bar.setRange(0, 0)                            # it does not know how far it is: it moves to show it is alive
        self.pkg_bar.setMaximumWidth(160)
        self.pkg_text = QLabel("")
        self.pkg_text.setWordWrap(True)
        self.pkg_cancel = QPushButton("Cancel")
        self.pkg_cancel.clicked.connect(lambda _c=False: self.cancel_download())
        pk.addWidget(self.pkg_bar)
        pk.addWidget(self.pkg_text, 1)
        pk.addWidget(self.pkg_cancel)
        self.pkg_box.setVisible(False)
        rv.addWidget(self.pkg_box)
        rv.addStretch(1)
        lay.addWidget(pane)
        return page

    # ---- the ribbon: a page of buttons for each tab
    def _build_ribbon(self):
        rib = self._rib
        B = rib.button
        R = self.ribbon
        made = R.add_page("Data", [
            B("import_zip", "ann_import_zip", "Import\ndataset zip...", "Adds the pictures and boxes of a dataset zip (made by the Annotator or another Trainer) to this project.", self.import_zip),
            B("take", "ann_sync", "Take from\nAnnotator", "Takes the annotated pictures, boxes and distances of the Annotator wired into this block now (Start training does it by itself, for the models that need them; the Workbench's Refresh does the same).", self.take_from_annotator),
            B("save_as", "ann_export_zip", "Save project\nas...", "Gives the project a .training folder of its own (or copies it to a new one).", lambda: self.save(True)),
            "|",
            B("count", "ann_an_check", "Count\nboxes", "Counts the boxes per class, the boxes with a distance and the distorted copies the next start makes (it reads every label file once). For the LiDAR network it also looks at every frame's files and works out the split and the range histogram. Nothing is read until you press it, so a big project opens quickly; Start training does not need it.", self.count_data),
            "|",
            B("split", "ann_sessions", "Auto split\ntrain / val...", "Cuts sets into blocks of pictures in a row and gives each block to training or validation, balanced on pictures, boxes, distances and distance ranges.", lambda: self.open_split()),
            "|",
            B("clear_dist", "ann_clear_dist", "Delete distorted\ncopies", "Deletes the distorted copies of the training pictures (they are made again when training starts).", self.clear_distortions),
        ])
        self.take_btn, self.save_as_btn = made["take"], made["save_as"]
        self.take_btn.setVisible(False)                      # only a block that has an Annotator wired into it
        self.bar_buttons = [made["import_zip"], made["take"], made["save_as"], made["count"], made["split"], made["clear_dist"]]
        # Model: the kind of model, what the network comes to, and Start / Stop
        items = []
        for i in range(self.type_box.count()):
            k = self.type_box.itemData(i)
            text, icon, tip_text = self.KIND_BUTTONS.get(k, (rib.two_lines(self.type_box.itemText(i)), "trn_detector", self.type_box.itemText(i)))
            items.append(B(f"kind_{k}", icon, text, tip_text, group="kind"))
        self.rd_params, self.rd_shape = rib.readout("-"), rib.readout("-", 130)
        block, self.model_caption = rib.field_block([("Parameters", self.rd_params), ("Shape", self.rd_shape)], "")
        items += ["|", rib.widget("readouts", block), "|"] + self._run_items(B)
        made = R.add_page("Model", items)
        for i in range(self.type_box.count()):
            k = self.type_box.itemData(i)
            b = made[f"kind_{k}"]
            self._kind_buttons[k] = b
            b.toggled.connect(lambda on, idx=i: self._kind_pressed(idx, on))
        self._model_start, self._model_stop = made["start"], made["stop"]
        self.bar_buttons += list(self._kind_buttons.values())
        # Train: Start / Stop, how many runs, and which charts
        self.seeds = QSpinBox()
        self.seeds.setRange(1, 10)
        self.seeds.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.seeds.valueChanged.connect(lambda _v: self._model_changed())
        tip(self.seeds, "seeds")
        self.lrs_box = QComboBox()
        self.lrs_box.addItem("The Model tab's rate", None)
        self.lrs_box.addItem("The grid (8 values, 5 for Adam)", "grid")
        self.lrs_box.addItem("Own values ...", "own")
        self.lrs_box.setMinimumWidth(200)
        self.lrs_box.currentIndexChanged.connect(lambda _i: self._model_changed())
        self.lrs_box.activated.connect(lambda _i: self._lrs_picked())
        tip(self.lrs_box, "lrs")
        block, self.runs_caption = rib.field_block([("Seeds", self.seeds), ("Learning rates", self.lrs_box)], "", label_px=100)
        made = R.add_page("Train", self._run_items(B) + ["|", rib.widget("runs", block), "|", rib.widget("charts", rib.check_column([self.chk_error, self.chk_grad, self.chk_units]))])
        self.btn_train, self.btn_stop = made["start"], made["stop"]
        self._start_buttons = [self._model_start, self.btn_train]
        self._stop_buttons = [self._model_stop, self.btn_stop]
        for b in self._stop_buttons:
            b.setEnabled(False)                              # (nothing runs yet)
        made = R.add_page("Setup", [
            B("scan", "ann_sync", "Scan\nagain", "Looks again for a Python with torch and ultralytics.", self.check_env),
            B("browse_python", "ann_model_load", "Browse\nPython...", "Pick the python.exe that has torch and ultralytics.", self.browse_python),
            B("download", "ann_model_dl", "Download\npackages...", "Downloads torch and ultralytics for OpenPara's own Python.", self.offer_download),
            B("remove_pkgs", "ann_delete_box", "Remove\npackages", "Removes the packages OpenPara downloaded.", self.remove_downloaded),
        ])
        self.pkg_install_btn, self.pkg_remove_btn = made["download"], made["remove_pkgs"]
        self.btn_pkg_install, self.btn_pkg_remove = self.pkg_install_btn, self.pkg_remove_btn      # (shown when the Python has what to download / remove)
        for b in (self.btn_pkg_install, self.btn_pkg_remove):
            b.setVisible(False)
        corner = QWidget()                                   # what this is and which project, beside the tabs
        cl = QHBoxLayout(corner)
        cl.setContentsMargins(0, 0, 8, 0)
        cl.setSpacing(8)
        cl.addWidget(ui_kit.kind_chip("Trainer", "#b83280"))
        self.bar_lbl = QLabel("")
        self.bar_lbl.setStyleSheet(f"color:{ui_kit.MUTED};")
        cl.addWidget(self.bar_lbl)
        R.setCornerWidget(corner, Qt.Corner.BottomRightCorner)

    def _run_items(self, B):
        return [B("start", "trn_start", "Start\ntraining", "Starts training with the settings of this window. Nothing else starts a training: updating the Workbench project never does.", self.start, bold=True),
                B("stop", "trn_stop", "Stop", "Stops the run (while it is being prepared: Cancel). A distance network with several runs first offers to stop after the run that is going.", self.stop)]

    def _set_run_buttons(self, start=None, stop=None, stop_text=None):
        for b in self._start_buttons:
            if start is not None:
                b.setEnabled(start)
        for b in self._stop_buttons:
            if stop is not None:
                b.setEnabled(stop)
            if stop_text is not None:
                b.setText(stop_text)

    @staticmethod
    def _spin(lo, hi, dec):
        s = QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(dec)
        s.setSingleStep(0.1 if dec else 1)
        return s

    # ------------------------------------------------------------------ the kind of model, and the Model page
    def _kind(self):
        """'net' (a distance network), 'classic' (the formula and regressors), 'lidar' (the LiDAR network) or 'yolo' (a detector, with or without distance, and the types add-ons bring)."""
        return {"nn_ladder": "net", "classical_regress": "classic", "lidar_net": "lidar"}.get(self.type_box.currentData() or "yolo", "yolo")

    def _sync_kind_buttons(self):
        cur = self.type_box.currentData()
        for k, b in self._kind_buttons.items():
            b.blockSignals(True)
            b.setChecked(k == cur)
            b.setEnabled(self.type_box.isEnabled() and not self.preparing())
            b.blockSignals(False)

    def _kind_pressed(self, idx, on):
        if on and self.type_box.currentIndex() != idx:
            self.type_box.setCurrentIndex(idx)

    def _size_changed(self):
        self._cl_enable()                                    # (each tuning row of the classic regressors follows the regressor chosen, also when it is set from the project)
        if self._loading:
            return
        if self._kind() == "net":
            self._net_recipe_reset()
        self._model_changed()

    def _show_kind_rows(self):
        kind = self._kind()
        for kinds, lab, field in self._rows:
            on = kind in kinds
            self._row_visible(field, on)
            if lab is not None:
                lab.setVisible(on)
        if kind != "yolo":
            self._row_visible(self.dist_only, False)
        self.size_label.setText({"net": "Recipe", "classic": "Regressor"}.get(kind, "Size"))
        self.layers_box.setVisible(kind == "net")
        self.learn_head.setText({"net": "LEARNING", "classic": "REGRESSOR", "yolo": "TRAINING", "lidar": "LIDAR NETWORK"}[kind])
        self.kind_stack.setCurrentIndex({"net": 0, "lidar": 2}.get(kind, 1))
        if kind == "lidar":
            self.about_label.setText(self.ABOUT["lidar_net"])
        elif kind != "net":
            spec = self._spec()
            self.about_label.setText(self.ABOUT.get(self.type_box.currentData() or "", f"{spec.get('label', '')}\n\nA model type added by an add-on."))
        self._cl_enable()

    def _cl_enable(self):
        """Each tuning row of the classic regressors is for the regressors that use it."""
        which = self.size_box.currentData() or "all"
        use = {"cl_folds": ("all", "knn", "boosting"), "cl_width": ("all", "loglinear"), "cl_blr": ("all", "boosting"), "cl_bdepth": ("all", "boosting"), "cl_biter": ("all", "boosting"),
               "cl_gprows": ("all", "gp"), "cl_gprest": ("all", "gp")}
        for name, kinds in use.items():
            getattr(self, name).setEnabled(which in kinds)

    # ---- the network: layers, learning, and what they come to
    NET_N_IN = 6                                              # the six numbers a box gives (dist_data.FEATURE_NAMES)

    def _rung(self):
        """The rung (0 - 8 or a demo's name) the Recipe stands for, or None for the whole ladder."""
        d = self.size_box.currentData()
        if self._kind() != "net" or d is None or d == "ladder":
            return None
        return d if str(d).startswith("demo") else int(d)

    def _net_base(self):
        import np_net as nn
        r = self._rung()
        return nn.rung_config(6 if r is None else r, **({"depth": 8, "width": 32} if isinstance(r, str) else {}))

    def _net_fill(self, cfg):
        """The learning controls and the layers from a recipe's settings (no change is saved)."""
        was = self._loading
        self._loading = True
        try:
            opt = cfg["optimizer"]
            kind = opt if opt in ("adam", "adamw") else ("momentum" if (cfg.get("momentum") or 0) > 0 else "plain")
            for box, val in ((self.net_loss, cfg["loss"]), (self.net_opt, kind), (self.net_act, cfg["activation"]), (self.net_init, cfg["init"]), (self.net_target, cfg["target"])):
                box.setCurrentIndex(max(0, box.findData(val)))
            self.net_lr.setValue(cfg.get("lr") or 0.001)
            self.net_mom.setValue(cfg.get("momentum") or 0.9)
            self.net_wd.setValue(cfg.get("weight_decay") or 0.0)
            self.net_batch.setValue(int(cfg["batch"]))
            self.net_bn.setChecked(bool(cfg["batch_norm"]))
            self.net_patience.setValue(int(cfg["patience"]) if cfg.get("early_stopping") else 0)
            self.net_hidden = [int(x) for x in cfg["hidden"]]
        finally:
            self._loading = was
        self._net_enable()
        self._layers_fill()

    def _net_recipe_reset(self):
        """A new recipe: its own settings fill the controls (what was changed by hand is replaced)."""
        self._net_fill(self._net_base())

    def _net_enable(self):
        single = self._rung() is not None
        for w in (self.net_loss, self.net_opt, self.net_lr, self.net_wd, self.net_act, self.net_init, self.net_target, self.net_patience, self.net_batch, self.net_bn,
                  self.layer_add, self.layer_del, self.layers_table):
            w.setEnabled(single and not self.preparing())
        self.net_mom.setEnabled(single and self.net_opt.currentData() == "momentum" and not self.preparing())

    def _net_changed(self, *_a):
        if self._loading:
            return
        sender = self.sender()
        if sender is self.net_opt:                              # the optimiser brings its usual step size
            import np_net as nn
            opt = self.net_opt.currentData()
            self._loading = True
            self.net_lr.setValue(nn.default_lr({"optimizer": "sgd" if opt in ("plain", "momentum") else opt}))
            if opt == "momentum" and self.net_mom.value() <= 0:
                self.net_mom.setValue(0.9)
            self._loading = False
        elif sender is self.net_act and self.net_act.currentData() == "silu" and self.net_init.currentData() == "he":
            self._loading = True                               # (SiLU goes with Glorot, as in the recipes)
            self.net_init.setCurrentIndex(self.net_init.findData("glorot"))
            self._loading = False
        self._net_enable()
        self._layers_fill()
        self._model_changed()

    def _layer_add(self):
        self.net_hidden.append(self.net_hidden[-1] if self.net_hidden else 32)
        self._layers_fill()
        self._model_changed()

    def _layer_del(self):
        if len(self.net_hidden) > 1:
            self.net_hidden.pop()
            self._layers_fill()
            self._model_changed()

    def _layer_params(self):
        """[(name, neurons, activation, parameters)] of the network as it is set, and the total."""
        import np_net as nn
        n_in, hidden, bn = self.NET_N_IN, list(self.net_hidden), self.net_bn.isChecked()
        act = self.net_act.currentText()
        rows, prev = [("Input", n_in, "none", 0)], n_in
        for i, w in enumerate(hidden):
            rows.append((f"Hidden {i + 1}", w, act, prev * w + w + (2 * w if bn else 0)))
            prev = w
        rows.append(("Output", 1, "linear", prev + 1))
        total = nn.count_params(n_in, hidden, bn)
        return rows, total

    def _layers_fill(self):
        """The layers table (neurons of the hidden layers can be typed), the bar chart, and the read-outs of the ribbon."""
        rows, total = self._layer_params()
        t = self.layers_table
        was = self._loading
        self._loading = True
        try:
            t.setRowCount(len(rows) + 1)
            for r, (name, n, act, params) in enumerate(rows):
                hidden = 0 < r < len(rows) - 1
                t.setItem(r, 0, self._text_item(name))
                if hidden:
                    sp = QSpinBox()
                    sp.setRange(1, 4096)
                    sp.setValue(n)
                    sp.setAlignment(Qt.AlignmentFlag.AlignRight)
                    sp.setFrame(False)
                    sp.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
                    sp.setStyleSheet(f"color:{ui_kit.ACCENT_DARK};")
                    sp.setEnabled(self._rung() is not None and not self.preparing())
                    sp.valueChanged.connect(lambda v, i=r - 1: self._hidden_typed(i, v))
                    t.setCellWidget(r, 1, sp)
                else:
                    t.removeCellWidget(r, 1)
                    t.setItem(r, 1, self._right_item(str(n)))
                t.setItem(r, 2, self._text_item(act))
                t.setItem(r, 3, self._right_item(f"{params:,}"))
            last = len(rows)
            for c, text in enumerate(("Total", "", "", f"{total:,}")):
                it = self._text_item(text) if c < 3 else self._right_item(text)
                f = it.font()
                f.setBold(True)
                it.setFont(f)
                t.setItem(last, c, it)
            t.removeCellWidget(last, 1)
            t.setFixedHeight(min(t.rowCount(), 12) * 30 + t.horizontalHeader().height() + 6)
        finally:
            self._loading = was
        self._model_view_update()

    def _hidden_typed(self, i, v):
        if self._loading or i >= len(self.net_hidden):
            return
        self.net_hidden[i] = int(v)
        rows, total = self._layer_params()
        for r, (_n, _w, _a, params) in enumerate(rows):                  # (only the numbers change: the box being typed in stays)
            self.layers_table.item(r, 3).setText(f"{params:,}")
        self.layers_table.item(len(rows), 3).setText(f"{total:,}")
        self._model_view_update()
        self._model_changed()

    @staticmethod
    def _text_item(text):
        it = QTableWidgetItem(text)
        it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
        return it

    def _shape_text(self):
        h = self.net_hidden
        return f"{h[0]} x {len(h)}" if len(set(h)) == 1 else " - ".join(str(x) for x in h)

    def _model_view_update(self):
        """What the kind comes to: the parameters and the shape in the ribbon, the bars, the line in the status bar."""
        if getattr(self, "layer_bars", None) is None:
            return
        if self._kind() == "net":
            _rows, total = self._layer_params()
            h = self.net_hidden
            self.rd_params.setText(f"{total:,}")
            self.rd_shape.setText(self._shape_text())
            self.model_caption.setText(f"{len(h)} hidden layer{'s' if len(h) != 1 else ''}" + (f" of {h[0]}" if len(set(h)) == 1 else ""))
            self.layer_bars.set_layers([self.NET_N_IN] + list(h) + [1])
        else:
            self.rd_params.setText("-")
            self.rd_shape.setText("-")
            self.model_caption.setText(self._spec().get("label", ""))
            if self._kind() == "lidar":
                self._lidar_view()
        for w in (self.rd_params, self.rd_shape):
            w.setEnabled(self._kind() == "net")                          # (the numbers of a network)
        self._runs_caption()
        self._foot_info()

    def _runs_caption(self):
        """Seeds x learning rates (x rungs) = the number of runs."""
        if getattr(self, "runs_caption", None) is None:
            return
        n = self._run_count()
        if self._kind() != "net":
            self.runs_caption.setText("One run: the seeds and learning rates are for a network.")
        else:
            seeds, lrs, rungs = self.seeds.value(), self._lr_count(), self._rung_count()
            grid_all = rungs > 1 and self.lrs_box.currentData() == "grid"           # (the grid of each rung is its own: 8 for gradient descent, 5 for Adam)
            self.runs_caption.setText(f"{seeds} seed{'s' if seeds != 1 else ''} x " + ("the learning-rate grid of each rung" if grid_all else f"{lrs} learning rate{'s' if lrs != 1 else ''}")
                                      + (f" x {rungs} rungs" if rungs != 1 and not grid_all else "") + f" = {n} run{'s' if n != 1 else ''}")
        for w in (self.seeds, self.lrs_box):
            w.setEnabled(self._kind() == "net" and not self.preparing() and not self.running())
        for c in (self.chk_error, self.chk_grad, self.chk_units):
            c.setEnabled(self._kind() == "net")
        self.live_note.setText("The charts fill in while the network trains." if self._kind() == "net" else "Live charts are drawn for a distance network. Follow this run in the Log tab.")
        if self._kind() == "lidar":
            self.runs_caption.setText("One run: the log shows the baseline first, then each epoch with its error at the held-out dots.")

    def _rung_count(self):
        d = self.size_box.currentData()
        return 9 if d == "ladder" else 1

    def _lr_count(self):
        sel = self.lrs_box.currentData()
        if sel == "grid":
            import np_net as nn
            return len(nn.lr_grid(self._net_cfg_now()))
        if sel == "own":
            return max(1, len(self._own_lrs))
        return 1

    def _run_count(self):
        if self._kind() != "net":
            return 1
        if self._rung_count() > 1 and self.lrs_box.currentData() == "grid":
            import np_net as nn
            return self.seeds.value() * sum(len(nn.lr_grid(nn.rung_config(r))) for r in range(self._rung_count()))
        return self.seeds.value() * self._lr_count() * self._rung_count()

    def _net_cfg_now(self):
        """The settings of the network as they are on screen (a rung's settings with the controls' values over them)."""
        import np_net as nn
        base = self._net_base()
        try:
            return nn.rung_config(base["rung"], **({"depth": 8, "width": 32} if isinstance(base["rung"], str) else {}), **self._net_overrides())
        except (ValueError, KeyError):
            return base

    def _net_values(self):
        opt = self.net_opt.currentData()
        return {"optimizer": "sgd" if opt in ("plain", "momentum") else opt, "momentum": self.net_mom.value() if opt == "momentum" else 0.0, "loss": self.net_loss.currentData(),
                "lr": self.net_lr.value(), "weight_decay": self.net_wd.value(), "activation": self.net_act.currentData(), "init": self.net_init.currentData(),
                "target": self.net_target.currentData(), "batch": self.net_batch.value(), "batch_norm": self.net_bn.isChecked(), "patience": self.net_patience.value(),
                "hidden": list(self.net_hidden)}

    def _net_overrides(self):
        """What differs from the chosen recipe, in the names the job takes (np_net.rung_config / train_nn_job.OVERRIDES); nothing for the whole ladder."""
        if self._rung() is None:
            return {}
        base, v, over = self._net_base(), self._net_values(), {}
        for k in ("activation", "init", "loss", "target", "weight_decay", "batch_norm", "batch", "optimizer", "momentum"):
            if v[k] != base[k]:
                over[k] = v[k]
        early = v["patience"] > 0
        if early != bool(base["early_stopping"]):
            over["early_stopping"] = early
        if early and v["patience"] != base["patience"]:
            over["patience"] = v["patience"]
        if tuple(v["hidden"]) != tuple(base["hidden"]):
            over["hidden"] = list(v["hidden"])
        return over

    def _params(self):
        """The settings only a distance model reads (the job gets them as params)."""
        kind = self._kind()
        if kind == "net":
            import np_net as nn
            over = self._net_overrides()
            sel = self.lrs_box.currentData()
            lrs = None
            if sel == "grid":
                lrs = "grid"
            elif sel == "own" and self._own_lrs:
                lrs = list(self._own_lrs)
            elif self._rung() is not None and abs(self.net_lr.value() - nn.default_lr(self._net_cfg_now())) > 1e-12:
                lrs = float(self.net_lr.value())
            return dict(over, seeds=self.seeds.value(), lrs=lrs)
        if kind == "classic":
            out = {"folds": self.cl_folds.value(), "loglinear_width": self.cl_width.isChecked(), "boosting_max_iter": self.cl_biter.value(),
                   "gp_max_rows": self.cl_gprows.value(), "gp_restarts": self.cl_gprest.value()}
            lrs, depths = self._floats(self.cl_blr.text()), self._floats(self.cl_bdepth.text(), integer=True)
            if lrs:
                out["boosting_learning_rates"] = lrs
            if depths:
                out["boosting_depths"] = depths
            return out
        if kind == "lidar":
            return {"range_m": float(self.lid_range.value()) or None, "share": self.lid_share.value(), "stride_train": self.lid_stride_train.value(),
                    "stride_val": self.lid_stride_val.value(), "seed": self.lid_seed.value(), "lr": float(self.lid_lr.value()), "epochs": self.lid_epochs.value(), "batch": self.lid_batch.value(),
                    "width": self.lid_width.value(), "patience": self.lid_patience.value(), "weights": self.lid_weights.isChecked(), "support": self.lid_support.isChecked(), "head": self.lid_head.currentData(),
                    "bins": self.lid_bins.value(), "softness": self.lid_soft.value(), "cores": self.lid_cores.value(), "calibration": self._cal_path,
                    "weight_decay": self.lid_wd.currentData(), "slam": self.lid_slam.currentData(), "slam_cutoff": float(self.lid_slam_cut.value()),
                    "fixes": "on" if self.lid_fixes.isChecked() else "off"}
        return {}

    @staticmethod
    def _floats(text, integer=False):
        try:
            vals = [float(x) for x in text.replace(";", ",").split(",") if x.strip()]
        except ValueError:
            return None
        vals = [v for v in vals if v > 0]
        return [int(v) for v in vals] if integer else vals

    def _params_restore(self, prm):
        """The controls from the settings saved in the project (the saved differences, over the recipe's own)."""
        kind = self._kind()
        if kind == "net":
            import np_net as nn
            r = self._rung()
            base = self._net_base()
            over = {k: v for k, v in (prm or {}).items() if k in ("activation", "init", "loss", "target", "weight_decay", "batch_norm", "batch", "optimizer", "momentum",
                                                                      "early_stopping", "patience", "hidden")}
            try:
                cfg = nn.rung_config(base["rung"], **({"depth": 8, "width": 32} if isinstance(base["rung"], str) else {}), **over)
            except (ValueError, KeyError):
                cfg = base
            lrs = (prm or {}).get("lrs")
            if r is not None and isinstance(lrs, (int, float)) and not isinstance(lrs, bool):
                cfg = dict(cfg, lr=float(lrs))
            self._net_fill(cfg)
            self._own_lrs = [float(x) for x in lrs] if isinstance(lrs, list) else []
            self.lrs_box.setCurrentIndex(max(0, self.lrs_box.findData("grid" if lrs == "grid" else "own" if self._own_lrs else None)))
            self._own_lrs_text()
        elif kind == "classic":
            p = prm or {}
            self.cl_folds.setValue(int(p.get("folds", 5)))
            self.cl_width.setChecked(bool(p.get("loglinear_width", False)))
            self.cl_blr.setText(", ".join(f"{x:g}" for x in p.get("boosting_learning_rates", [0.03, 0.1])))
            self.cl_bdepth.setText(", ".join(str(int(x)) for x in p.get("boosting_depths", [2, 3, 4])))
            self.cl_biter.setValue(int(p.get("boosting_max_iter", 500)))
            self.cl_gprows.setValue(int(p.get("gp_max_rows", 6000)))
            self.cl_gprest.setValue(int(p.get("gp_restarts", 2)))
        elif kind == "lidar":
            p = dict(tc.LIDAR_DEFAULTS, **{k: v for k, v in (prm or {}).items() if v is not None})
            self.lid_range.setValue(int(round(p["range_m"] or 0)))
            for spin, key in ((self.lid_share, "share"), (self.lid_stride_train, "stride_train"), (self.lid_stride_val, "stride_val"), (self.lid_seed, "seed"), (self.lid_epochs, "epochs"),
                              (self.lid_batch, "batch"), (self.lid_width, "width"), (self.lid_patience, "patience"), (self.lid_cores, "cores")):
                spin.setValue(int(p[key]))
            self.lid_lr.setValue(float(p["lr"]))
            self.lid_wd.setCurrentIndex(max(0, self.lid_wd.findData(tc.lidar_data().clean_weight_decay(p.get("weight_decay")))))
            self.lid_weights.setChecked(bool(p["weights"]))
            self.lid_support.setChecked(bool(p["support"]))
            self.lid_head.setCurrentIndex(max(0, self.lid_head.findData(p["head"])))
            self.lid_bins.setValue(int(p["bins"]))
            self.lid_soft.setValue(int(round(float(p["softness"]))))
            self._cal_path = str(p.get("calibration") or "")
            self._cal_show()
            self.lid_slam.setCurrentIndex(max(0, self.lid_slam.findData("add" if str(p.get("slam") or "") == "add" else "off")))
            self.lid_slam_cut.setValue(float(p.get("slam_cutoff", 0.75)))
            self._slam_show()
            self.lid_fixes.setChecked(str(p.get("fixes") or "on") != "off")
            self._lid_head_view()

    def _slam_show(self):
        """The cutoff matters only while the option is on."""
        self.lid_slam_cut.setEnabled(self.lid_slam.currentData() == "add")

    def _cal_show(self):
        """The calibration row: what file is chosen (or that none is), and a plain sentence when it cannot be used."""
        if not self._cal_path:
            self.lid_cal_label.setText("none: the depth images are used as they were recorded")
        else:
            try:
                cal = tc.lidar_calib().load_file(self._cal_path)
                self.lid_cal_label.setText(f"{cal.name or os.path.basename(self._cal_path)}: {cal.lens.model} lens, {cal.lens.size[0]}x{cal.lens.size[1]}, id {cal.id}"
                                           + (f" ({cal.note})" if cal.note else ""))
            except ValueError as e:
                self.lid_cal_label.setText("Problem: " + str(e))
        self.lid_cal_clear.setEnabled(bool(self._cal_path))

    def _cal_choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Calibration file (gimble_calibration.json from the Gimble's settings folder)", "", "Gimble calibration (*.json);;All files (*)")
        if path:
            self._cal_take(path)

    def _cal_take(self, path):
        """Checks a calibration file and keeps a copy of it in the project; says why when it cannot be used."""
        try:
            kept = self.tp.keep_calibration(path)
        except (ValueError, OSError) as e:
            QMessageBox.warning(self, "Calibration", str(e))
            return False
        self._cal_path = kept
        self._cal_show()
        self._model_changed()
        return True

    def _cal_clear(self):
        self._cal_path = ""
        self._cal_show()
        self._model_changed()

    def _own_lrs_text(self):
        i = self.lrs_box.findData("own")
        n = len(self._own_lrs)
        self.lrs_box.setItemText(i, f"{n} value{'s' if n != 1 else ''}, {min(self._own_lrs):g} to {max(self._own_lrs):g}" if n else "Own values ...")

    def _lrs_picked(self):
        if self.lrs_box.currentData() == "own":
            from PyQt6.QtWidgets import QInputDialog
            text, ok = QInputDialog.getText(self, "Learning rates", "The learning rates to try, separated by commas (for example 0.0003, 0.001, 0.003):",
                                            text=", ".join(f"{x:g}" for x in self._own_lrs) or "0.0003, 0.001, 0.003")
            vals = self._floats(text) if ok else None
            if vals:
                self._own_lrs = vals
            elif not self._own_lrs:
                self.lrs_box.setCurrentIndex(0)
            self._own_lrs_text()
        self._model_changed()

    def _foot_info(self):
        """What the page is about, at the right of the status bar."""
        idx = self.ribbon.currentIndex() if getattr(self, "ribbon", None) is not None else 0
        name = self.ribbon.tabText(idx) if idx >= 0 else "Data"
        if name == "Model":
            if self._kind() == "net":
                _rows, total = self._layer_params()
                h = self.net_hidden
                text = f"{len(h)} hidden layer{'s' if len(h) != 1 else ''}" + (f" of {h[0]}" if len(set(h)) == 1 else "") + f", {total:,} parameters"
            else:
                text = self._spec().get("label", "")
        elif name == "Train":
            text = self._live_text()
        elif name == "Data":
            text = self.data_info.text().split("\n")[0]
        else:
            text = ""
        self.foot_info.setText(text)

    def _data_table_fill(self, s, total):
        boxes = sum(s["boxes"]["train"]) + sum(s["boxes"]["val"]) if total else 0
        vals = (s["train"] + s["val"], boxes, s["dist"]["train"], s["dist"]["val"])
        for c, v in enumerate(vals):
            self.data_table.setItem(0, c, self._right_item(f"{v:,}" if c == 0 or s.get("counted", True) else "-"))      # (the boxes wait for Count)

    def _models_menu(self, pos):
        from PyQt6.QtWidgets import QMenu
        if self.models_list.itemAt(pos) is None:
            return
        menu = QMenu(self)
        menu.addAction("Export ...", self.export_model)
        menu.addAction("Remove", self.remove_model)
        menu.exec(self.models_list.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ the run that is training (live.json of the run folder)
    def _live_visibility(self, key, on):
        self.live_plots[key].setVisible(on)

    def _live_reset(self):
        self._live = {"rows": [], "mtime": None, "runs": [], "epochs": 0, "n_hidden": len(self.net_hidden), "target": 0.075, "k": 0, "n": 0}
        self.runs_table.setRowCount(0)
        self._runs_cache = []
        for r in range(4):
            self.now_table.item(r, 1).setText("-")
        self.now_head.setText("NOW")
        self._live_charts()

    def _runs_single(self, status):
        """A kind without a list of runs (a detector, the classic regressors): one row says what is going on."""
        t = self.runs_table
        t.setRowCount(1)
        t.setItem(0, 0, self._text_item(self.type_box.currentText()))
        t.removeCellWidget(0, 1)
        t.setItem(0, 1, self._right_item(status))
        self.now_head.setText("NOW")

    def _log_progress(self, text):
        """The epoch a detector (or anything that prints 'epoch N / M') has reached, from its log."""
        import re
        found = re.findall(r"epoch\s+(\d+)\s*(?:/\s*(\d+))?", text, flags=re.I)
        if found:
            n, total = found[-1]
            self.now_table.item(0, 1).setText(f"{n} of {total}" if total else n)
            if self.ribbon.tabText(self.ribbon.currentIndex()) == "Train":
                self.foot_info.setText(f"epoch {n}" + (f" of {total}" if total else ""))

    def _live_charts(self):
        lv = self._live
        self.live_plots["error"].set_spec(cd.live_error(lv["rows"], lv["epochs"], lv["target"]))
        self.live_plots["grad"].set_spec(cd.live_grad(lv["rows"], lv["epochs"], lv["n_hidden"]))
        self.live_plots["units"].set_spec(cd.live_units(lv["rows"], lv["epochs"], lv["n_hidden"]))
        self.live_note.setVisible(not lv["rows"] or self._kind() != "net")

    def _live_text(self):
        lv = getattr(self, "_live", None)
        if not lv or not lv.get("n"):
            return self.runs_caption.text() if getattr(self, "runs_caption", None) is not None and self._kind() == "net" else ""
        last = lv["rows"][-1]["epoch"] if lv["rows"] else 0
        return f"Run {lv['k']} of {lv['n']}   |   epoch {int(last)} of {lv['epochs']}"

    def _live_poll(self, run_dir):
        """Reads live.json when it changed: the list of runs, the numbers of the one that is going, and its curves."""
        path = os.path.join(run_dir, "live.json")
        try:
            mt = os.stat(path).st_mtime_ns
        except OSError:
            return
        if mt == self._live.get("mtime"):
            return
        try:
            import json
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return                                           # (being written: the next look gets it)
        self._live.update(mtime=mt, runs=data.get("runs") or [], epochs=int(data.get("epochs") or 0), rows=(data.get("current") or {}).get("rows") or [],
                          n_hidden=int(data.get("n_hidden") or len(self.net_hidden)), target=float(data.get("target_err") or 0.075))
        runs = self._live["runs"]
        self._live["n"] = len(runs)
        running = [i for i, r in enumerate(runs) if r.get("status") == "running"]
        self._live["k"] = (running[0] + 1) if running else sum(1 for r in runs if r.get("status") not in ("queued", None))
        self._runs_fill(runs)
        self._now_fill()
        self._live_charts()
        self._foot_info()

    def _runs_fill(self, runs):
        t = self.runs_table
        cache = self._runs_cache
        multi = len({r.get("rung") for r in runs}) > 1
        if len(cache) != len(runs):
            t.setRowCount(len(runs))
            cache[:] = [None] * len(runs)
        running_row = None
        for i, r in enumerate(runs):
            st = r.get("status", "queued")
            sig = (st, int(r.get("epoch") or 0), r.get("val_err"))
            if st == "running":
                running_row = i
            if cache[i] == sig:
                continue
            cache[i] = sig
            name = (f"{r.get('rung', '')}  " if multi else "") + f"{r['lr']:g}, seed {r['seed']}"
            t.setItem(i, 0, self._text_item(name))
            if st == "running":
                bar = t.cellWidget(i, 1)
                if not isinstance(bar, QProgressBar):
                    bar = QProgressBar()
                    bar.setTextVisible(True)
                    t.setCellWidget(i, 1, bar)
                bar.setRange(0, max(1, int(r.get("epochs") or 1)))
                bar.setValue(int(r.get("epoch") or 0))
                bar.setFormat("Running  %v / %m")
            else:
                t.removeCellWidget(i, 1)
                text = {"queued": "Queued", "diverged": "Diverged", "failed": "Failed"}.get(st)
                if text is None:
                    ve = r.get("val_err")
                    text = f"{ve * 100:.1f} %" if isinstance(ve, (int, float)) else "Done"
                t.setItem(i, 1, self._right_item(text))
        if running_row is not None and running_row != getattr(self, "_runs_scrolled", None):
            self._runs_scrolled = running_row
            t.scrollToItem(t.item(running_row, 0))

    def _now_fill(self):
        lv, rows = self._live, self._live["rows"]
        self.now_head.setText(f"NOW, RUN {lv['k']} OF {lv['n']}" if lv["n"] else "NOW")
        if not rows:
            return
        last = rows[-1]

        def pct(v):
            return f"{float(v) * 100:.1f} %" if isinstance(v, (int, float)) and v == v else "-"
        reached = next((int(r["epoch"]) for r in rows if isinstance(r.get("val_median_rel_err"), (int, float)) and r["val_median_rel_err"] <= lv["target"]), None)
        self.now_table.item(0, 1).setText(f"{int(last['epoch'])} of {lv['epochs']}")
        self.now_table.item(1, 1).setText(pct(last.get("val_median_rel_err")))
        self.now_table.item(2, 1).setText(pct(last.get("train_median_rel_err")))
        self.now_table.item(3, 0).setText(f"Reached {lv['target'] * 100:g} % at epoch")
        self.now_table.item(3, 1).setText(str(reached) if reached else "not yet")

    # ------------------------------------------------------------------ showing the project
    def _data_changed(self):
        """The pictures or their labels changed (opened, imported, taken from the Annotator): what was counted is no longer known."""
        self._counted = False
        self._count_cache = {}
        self._lid_stats = None

    def _opened_note(self, seconds):
        """The time the window took to show the project, in the status line (so a big project's wait can be read, and compared after a change)."""
        try:
            n = len(self.tp.data.manifest["images"])
            self.status.setText(f"Showed {n:,} pictures in {seconds:.1f} s." if n else "")
        except (AttributeError, RuntimeError):
            pass

    def count_data(self):
        """Count: reads the label and distance files once (and, for the LiDAR network, looks at every frame's files and works out the split and the range histogram)."""
        if self._bg or self.preparing():
            return
        self._counted = True
        t0 = time.perf_counter()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.refresh_data()
        finally:
            QApplication.restoreOverrideCursor()
        if self._kind() != "lidar":                             # (the LiDAR numbers arrive from the background thread)
            self.status.setText(f"Counted in {time.perf_counter() - t0:.1f} s.")

    def refresh_all(self):
        self._data_changed()
        self._loading = True
        try:
            st = self.tp.settings
            d, m = st["distortions"], st["model"]
            self.dist_on.setChecked(d["enabled"])
            lx = tc.lidar_distort()
            for key, *_r in tc.DISTORTION_TYPES:
                self.dist_checks[key].setChecked(d["types"].get(key, True))
            for key, *_r in lx.TYPES:
                self.dist_checks[key].setChecked(d["types"].get(key, False))
            ac_ranges = dict(self.ac.DEFAULT_DISTORTION_RANGES, **lx.DEFAULT_RANGES)
            for key, _l, rk, _lo, _hi, _dec, _n in tuple(tc.DISTORTION_TYPES) + tuple(lx.TYPES):
                lo, hi = d["ranges"].get(key, ac_ranges[rk])
                self.dist_spins[key][0].setValue(lo)
                self.dist_spins[key][1].setValue(hi)
            self.dist_share.setValue(d.get("share", lx.DEFAULT_SHARE))
            self.dist_spins["blur_chance"].setValue(d.get("blur_chance", 0.5))
            self.dist_count.setValue(d["count"])
            self.dist_box.setEnabled(d["enabled"])
            i = self.type_box.findData(m["type"])
            self.type_box.setCurrentIndex(max(0, i))
            self._fill_sizes(m["size"])
            self._sizes_type = self.type_box.currentData() or "yolo"
            self._show_kind_rows()
            self.epochs.setValue(m["epochs"])
            for k, s in self.more.items():
                s.setValue(m[k])
            self._fill_continue(m.get("continue_from"))
            self.cont_on.setChecked(bool(m.get("continue_from")))
            self.dist_only.setChecked(bool(m.get("distance_only", True)))
            self.name_edit.setText(m.get("name") or "")
            prm = m.get("params") or {}
            self.seeds.setValue(int(prm.get("seeds") or 1))
            self._params_restore(prm)
            self._continue_enable()
        finally:
            self._loading = False
        self.refresh_data()
        self.refresh_models()
        self.setWindowTitle(self.title())

    def _fill_sizes(self, want=None):
        spec = tc.model_types().get(self.type_box.currentData() or "yolo", {})
        names = dict({"n": "Nano", "s": "Small", "m": "Medium", "l": "Large"}, **(spec.get("size_names") or {}))
        sizes = tuple(spec.get("sizes", ()))
        if self.type_box.currentData() == "nn_ladder":                 # the ladder in its order, each rung with its name
            import np_net as nn
            names.update({str(k): f"{r['name']} (rung {k})" for k, r in nn.RUNGS.items()})
            order = ("ladder",) + tuple(str(k) for k in range(9)) + ("demo_sigmoid", "demo_relu_he", "demo_bn")
            sizes = tuple(x for x in order if x in sizes)
        self.size_box.blockSignals(True)
        self.size_box.clear()
        for s in sizes:
            self.size_box.addItem(names.get(s, s), s)
        i = self.size_box.findData(want)
        if i < 0:
            i = self.size_box.findData(spec.get("default_size"))
        self.size_box.setCurrentIndex(max(0, i))
        self.size_box.blockSignals(False)

    def refresh_bar(self):
        """The ribbon's corner says which project this is, the status bar where its data comes from, and the folded steps their one-line summary."""
        try:
            wb = self.workbench_block
            if wb:
                self.bar_lbl.setText(f"<b>{wb['label']} {wb['title']}</b>")
                self.foot_lbl.setText("A block of a Workbench project   |   " + (f"Fed by {wb['annotator']}" if wb.get("annotator") else
                                                                                 "No Annotator is wired into it: import a dataset zip here, or wire an Annotator's Dataset in the Workbench"))
            else:
                self.bar_lbl.setText(f"<b>{self.title()}</b>" if self.path else "A new project (not saved yet)")
                self.foot_lbl.setText(f"Project: {self.path}" if self.path else "")
            self._foot_info()
        except (AttributeError, RuntimeError):
            pass

    def refresh_data(self):
        was = self._loading
        self._loading = True
        try:
            data = self.tp.data
            self.sets_table.setRowCount(0)
            lid = self._kind() == "lidar"
            self.sets_table.setColumnHidden(4, not lid)
            self.sets_table.setHorizontalHeaderLabels(["Recording" if lid else "Set", "Pictures", "Annotated", "Use as", "Now"])
            if lid:
                rows, _alloc = self.tp.lidar_sets(self._params())                  # (the recordings the run reads, from the manifest: where there is a wired Annotator, its own)
            else:
                rows = self.tp.sets()
            self.sets_table.setRowCount(len(rows))
            for r, row in enumerate(rows):
                for c, v in enumerate((row["session_id"], row["samples"], row["annotated"], "")[:3 if not lid else 4]):
                    it = QTableWidgetItem(str(v))
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    self.sets_table.setItem(r, c if c < 3 else 4, it)
                box = QComboBox()
                if lid:
                    box.addItem("Automatic", "auto")
                    box.addItem("Training", "train")
                    box.addItem("Validation", "val")
                    box.setItemData(0, "Left to the share held out (the Now column says where it went).", Qt.ItemDataRole.ToolTipRole)
                    box.setCurrentIndex({"auto": 0, "train": 1, "val": 2}.get(row["role"], 0))
                    box.currentIndexChanged.connect(lambda _i, sid=row["session_id"], b=box: self._lid_role_changed(sid, b.currentData()))
                else:
                    box.addItem("Training", "train")
                    box.addItem("Validation", "val")
                    box.addItem("Split in blocks", "split")
                    box.setItemData(2, "Cut the set into blocks of pictures in a row and give each block to training or validation, balanced (Auto split...).", Qt.ItemDataRole.ToolTipRole)
                    box.setCurrentIndex({"train": 0, "val": 1, "split": 2}.get(row["role"], 0))
                    box.currentIndexChanged.connect(lambda _i, sid=row["session_id"], b=box: self._role_changed(sid, b.currentData()))
                self.sets_table.setCellWidget(r, 3, box)
            sel = self._chosen_classes()
            saved = self.tp.settings["model"].get("classes")
            self.class_list.clear()
            for c in data.classes:
                it = QListWidgetItem(c)
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                on = (c in sel) if sel is not None else (saved is None or c in saved)
                it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
                self.class_list.addItem(it)
        finally:
            self._loading = was
        self._summary()

    # ---- the LiDAR network: what the project has for it (counted in the background: reading depth images takes a moment)
    def _lidar_view(self):
        """The histogram with the maximum range now chosen, and the words under it."""
        st = getattr(self, "_lid_stats", None)
        self.lid_hist.set_data(st, self._lidar_range())
        self.lid_suggest.setEnabled(bool(st and st.get("dots")))
        self.lid_view.setEnabled(bool(st and st.get("dots")))
        listed = bool(getattr(self, "_lid_listed", False) or (st and st.get("dots")))       # (the correction window and the export do the Count themselves when it was not pressed)
        self.lid_fix.setEnabled(listed)
        self.lid_export.setEnabled(listed)

    def _lidar_range(self):
        st = getattr(self, "_lid_stats", None)
        return float(self.lid_range.value()) or (float(st["suggested_range"]) if st and st.get("dots") else None)

    def _lidar_view_open(self):
        """The heat-map viewer on this project's frames, with the network chosen in the models list (when one is) as the source of the map."""
        import lidar_view_dialog as lvd
        sel = self.models_list.currentItem()
        path = sel.data(Qt.ItemDataRole.UserRole) if sel else None
        dlg = lvd.LidarViewDialog(self, self.tp, python=self.env["python"] if self.env else None, range_m=self._lidar_range(),
                                  model_path=path if path and str(path).lower().endswith(tc.LIDAR_EXT) else None)
        self._view_dialog = dlg
        dlg.show()
        return dlg

    def _lidar_diag_open(self):
        """The window with the diagnostic report kept in the LiDAR network chosen in the models list (with Copy all and Save as).  -> the window, or None."""
        import lidar_diag_dialog as ldd
        sel = self.models_list.currentItem()
        path = sel.data(Qt.ItemDataRole.UserRole) if sel else None
        if not path or not str(path).lower().endswith(tc.LIDAR_EXT):
            QMessageBox.information(self, "Diagnostic", "Choose a LiDAR network (.oplm) in the list of models first.")
            return None
        text = tc.lidar_diagnostic(path)
        if not text:
            QMessageBox.information(self, "Diagnostic", f"{os.path.basename(path)} has no diagnostic report: it was trained before the Trainer made one (or the report could not be made). "
                                                        "Train it again to get one.")
            return None
        dlg = ldd.LidarDiagnosticDialog(self, text, model_path=path)
        self._diag_dialog = dlg
        dlg.show()
        return dlg

    def _fix_lines(self):
        """The line about the dot corrections for the LiDAR page (none when there are none)."""
        try:
            text = tc.lidar_fix().plan_text(self.tp.fix_store())
        except Exception:  # noqa: BLE001
            return []
        if not text:
            return []
        return [text + ("" if self.lid_fixes.isChecked() else " Not used: Use the dot corrections is off.")]

    def _lidar_need_count(self, after):
        """The correction window and the export work from the plan Count makes.  Pressed before Count, they make it first (the same work, in the background) and go on with `after` when it is there.
        -> True when they have to wait."""
        if getattr(self, "_lid_plan", None):
            return False
        if self._bg or self.preparing() or getattr(self, "_lid_after", None):
            self.status.setText("The pictures are being looked at already: press this again when the status line says it is done.")
            return True
        self._lid_after = after
        self.status.setText("Looking at the pictures first (this is what Count does); it goes on by itself.")
        self.count_data()
        return True

    def _lidar_fix_open(self):
        """The window in which the dots of the worst pictures are corrected by hand (TRN-17).  -> the window, or None (None also while it waits for the count)."""
        import lidar_fix_dialog as lfd
        if self._lidar_need_count(self._lidar_fix_open):
            return None
        plan = getattr(self, "_lid_plan", None) or self.tp.lidar_plan(self._params())
        if not plan["frames"]:
            QMessageBox.information(self, "Correct dots", self._lidar_none_text())
            return None
        dlg = lfd.LidarFixDialog(self, self.tp, plan=plan, range_m=self._lidar_range())
        self._fix_dialog = dlg
        dlg.finished.connect(lambda _r=0: self._lidar_refresh())
        dlg.show()
        return dlg

    def _lidar_export_folder(self, base):
        """The new folder an export goes into: the chosen one when it is empty, else a new one made in it."""
        if not os.path.isdir(base) or not os.listdir(base):
            return base
        n = self.tp.fix_store().exports() + 1
        stem = f"{os.path.basename(os.path.normpath(self.tp.root)).replace('.training', '') or 'lidar'}_corrected_v{n}"
        dest, k = os.path.join(base, stem), 1
        while os.path.exists(dest):
            k += 1
            dest = os.path.join(base, f"{stem}_{k}")
        return dest

    def _lidar_export(self, dest=None):
        """Writes the corrected data as a dataset (in the background).  `dest` skips the question (tests)."""
        if self._bg:
            return
        if dest is None:
            base = QFileDialog.getExistingDirectory(self, "Where should the corrected dataset go? (an empty folder, or a folder to make a new one in)")
            if not base:
                return
            dest = self._lidar_export_folder(base)
        if self._lidar_need_count(lambda: self._lidar_export(dest)):
            return
        plan = getattr(self, "_lid_plan", None) or self.tp.lidar_plan(self._params())

        def done(res):
            self._bg = False
            extra = f" {res['skipped_other_lens']:,} pictures corrected with another calibration were written as recorded." if res.get("skipped_other_lens") else ""
            missing = f" {res['missing']:,} pictures whose files are gone were left out." if res.get("missing") else ""
            self.status.setText(f"Exported version {res['version']}: {res['pictures']:,} pictures in {len(res['recordings'])} recordings to {res['dataset']}.{extra}{missing}")
            self._lidar_refresh()
        self._bg_run(lambda: self.tp.export_lidar_dataset(dest, plan=plan, progress_cb=self._progress("Exporting")), done, "Exporting the corrected data ...")

    def _lidar_import(self, folder=None):
        """Takes a corrected dataset in (in the background).  `folder` skips the question (tests)."""
        if self._bg:
            return
        if folder is None:
            folder = QFileDialog.getExistingDirectory(self, "The corrected dataset (the folder Export corrected data... made)")
            if not folder:
                return

        def done(res):
            self._bg = False
            new, skipped = sum(r["new"] for r in res), sum(r["skipped"] for r in res)
            sides = {s: sum(1 for r in res if r["side"] == s) for s in ("train", "val")}
            self.status.setText(f"Imported {len(res)} recordings ({sides['train']} training, {sides['val']} held out): {new:,} pictures added, {skipped:,} were already here.")
            self._data_changed()
            self.refresh_data()
        self._bg_run(lambda: self.tp.import_lidar_dataset(folder, progress_cb=self._progress("Importing")), done, "Importing the corrected data ...")

    def _lidar_use_suggested(self):
        st = getattr(self, "_lid_stats", None)
        if st and st.get("dots"):
            self.lid_range.setValue(int(round(st["suggested_range"])))

    def _lidar_refresh(self):
        if getattr(self, "_lid_busy", False):
            self._lid_again = True
            return
        self._lid_busy, self._lid_again = True, False
        prm, tp = self._params(), self.tp

        def run():
            try:
                plan = tp.lidar_plan(prm)
                ld = tc.lidar_data()
                train = [f for f in plan["frames"] if plan["assign"].get(f.id) == "train"]
                key = hash(tuple(f.id for f in train))
                cache = getattr(self, "_lid_cache", None)
                stats = cache[1] if cache and cache[0] == key else ld.range_stats(train, workers=plan["timing"]["threads"])
                res = (plan, stats, tp.lidar_camera(plan), key, None)
            except Exception as e:  # noqa: BLE001
                res = (None, None, None, None, f"{type(e).__name__}: {e}")
            self.post(lambda: self._lidar_done(res))
        threading.Thread(target=run, daemon=True).start()

    def _lidar_done(self, res):
        self._lid_busy = False
        if self._closed:
            return
        plan, stats, cam, key, err = res
        if err:
            self.lid_info.setText("Could not read the LiDAR frames: " + err)
            self.data_info.setText("Could not read the LiDAR frames: " + err)
        else:
            self._lid_cache, self._lid_stats, self._lid_plan = (key, stats), stats, plan
            ld = tc.lidar_data()
            n = len(plan["frames"])
            self._lid_listed = bool(n)
            sp = plan["split"]
            sess = len({f.session for f in plan["frames"]})
            if not n:
                text = self._lidar_none_text()
                self.lid_info.setText(text)
                self.data_info.setText(text)
            else:
                lines = [f"{n:,} frames with LiDAR in {sess} recording{'s' if sess != 1 else ''} ({sum(1 for f in plan['frames'] if f.annotated):,} annotated; the network needs no boxes). "
                         + ld.allocation_text(sp)]
                lines += ld.hist_text(stats, self._lidar_range())
                lines += tc.lidar_calib().plan_text(plan.get("calibration"))
                lines += tc.lidar_slam().plan_text(plan)
                lines += self._fix_lines()
                lines += ["Warning: " + w for w in cam.get("warnings", [])]
                self.lid_info.setText("\n".join(lines))
                self.data_info.setText("\n".join(lines[:1]))
            self._lidar_view()
        after = self.__dict__.pop("_lid_after", None)                                       # (what was pressed before Count: it goes on now that the pictures are looked at)
        if after and not err and plan and plan["frames"]:
            self.post(after)
        if self._lid_again:
            self._lidar_refresh()

    def _chosen_classes(self):
        if self.class_list.count() == 0:
            return None
        return [self.class_list.item(i).text() for i in range(self.class_list.count()) if self.class_list.item(i).checkState() == Qt.CheckState.Checked]

    def _lidar_none_text(self):
        return ("No picture in the Annotator has a LiDAR depth image. Import a Gimble recording there (Data > Import session)." if self.tp.lidar_data_project() is not self.tp.data else
                "No picture has a LiDAR depth image. Import a Gimble recording in the Annotator (Data > Import session) and take the data again here.")

    def _lidar_uncounted(self, alloc=None):
        """The LiDAR page before Count: the manifest's numbers only (no frame's file is looked at, no histogram)."""
        c = self.tp.lidar_counts()
        self._lid_stats = None
        self._lid_listed = bool(c["frames"])
        if not c["frames"]:
            text = self._lidar_none_text()
        else:
            r = c["recordings"]
            if alloc is None:
                rows, alloc = self.tp.lidar_sets(self._params())
                self._lidar_table_update(rows, alloc)
            text = (f"{c['frames']:,} frames with LiDAR in {r} recording{'s' if r != 1 else ''} ({c['annotated']:,} annotated; the network needs no boxes). "
                    + tc.lidar_data().allocation_text(alloc) + " The range histogram, and the pictures' files, are looked at when you press Count on the Data page.")
            text = "\n".join([text] + self._fix_lines())
        self.lid_info.setText(text)
        self.data_info.setText(text)
        self._lidar_view()

    def _summary(self):
        chosen = self._chosen_classes()
        counted = self._counted
        s = self.tp.summary(chosen, count=counted, cache=self._count_cache if counted else None)
        total = s["train"] + s["val"] + s["unused"]                         # (every annotated picture is on one side or in the gap)
        self._distort_pictures = s["distort_pictures"]
        self._data_table_fill(s, total)
        self._dist_note()
        if self._kind() == "lidar":
            if counted:
                self._lidar_refresh()
            else:
                self._lidar_uncounted()
            self.refresh_bar()
            return
        if not total:
            wb = self.workbench_block or {}
            self.data_info.setText((f"No pictures here yet. They are taken from {wb['annotator']} when you press Start training (Take from Annotator above does it now)." if wb.get("annotator") and callable(wb.get("supply"))
                                    else "No pictures yet. Import a dataset zip made by the Annotator (or another Trainer): Import dataset zip... above."))
            self.refresh_bar()
            return
        if not counted:                                                     # the pictures per side are known from the manifest; the boxes are counted on request
            left = f", {s['unused']} left out as gaps" if s["unused"] else ""
            warn = ("\nNo validation pictures: mark at least one set as Validation, or split a set in blocks (Auto split...)." if s["val"] == 0 else
                    "\nNo training pictures: keep at least one set as Training." if s["train"] == 0 else "")
            pend = f"\n{s['pending']} annotated pictures of the split sets are not in a block yet (they train): open Auto split... and Apply to decide them." if s["pending"] else ""
            self.data_info.setText(f"{s['train']} training and {s['val']} validation pictures{left}.\nThe boxes, the boxes with a distance and the distorted copies are not counted yet: press Count above "
                                   f"(reading every label file is slow with many pictures; Start training does not need it).{warn}{pend}")
            self.refresh_bar()
            return
        tr = ", ".join(f"{n}: {c}" for n, c in zip(s["classes"], s["boxes"]["train"]))
        va = ", ".join(f"{n}: {c}" for n, c in zip(s["classes"], s["boxes"]["val"]))
        warn = ""
        if s["val"] == 0:
            warn = "\nNo validation pictures: mark at least one set as Validation, or split a set in blocks (Auto split...)."
        elif s["train"] == 0:
            warn = "\nNo training pictures: keep at least one set as Training."
        dist = ""
        wants = bool(tc.model_types().get(self.type_box.currentData() or "yolo", {}).get("distance"))
        if wants or s["dist"]["train"] or s["dist"]["val"]:
            dist = f"\nBoxes with a distance - training: {s['dist']['train']}, validation: {s['dist']['val']}"
        if wants and not warn:
            if s["dist"]["train"] == 0:
                warn = ("\nNone of the training boxes has a distance, so a distance model cannot be trained from this data. "
                        "Pick distances in the Annotator (on pictures recorded with LiDAR), or choose a \"Classes + boxes\" model type.")
            elif s["dist"]["val"] == 0:
                warn = "\nNo validation box has a distance: the model still learns distance, but its distance error cannot be scored."
        left = f", {s['unused']} left out as gaps" if s["unused"] else ""
        pend = ""
        if s["pending"]:
            pend = f"\n{s['pending']} annotated pictures of the split sets are not in a block yet (they train): open Auto split... and Apply to decide them."
        self.data_info.setText(f"{s['train']} training and {s['val']} validation pictures{left}.\nBoxes in training - {tr}\nBoxes in validation - {va}{dist}{warn}{pend}")
        self.refresh_bar()

    def refresh_models(self):
        if getattr(self, "charts", None) is not None:
            self.charts.set_runs_dir(self.tp.runs_dir)
        self.models_list.clear()
        for v in self.tp.list_models():
            sc = v.get("scores") or {}
            if v.get("kind") == "distance" and v.get("family") == "lidar_net":
                lm = tc.lidar_model()
                h = v.get("header") or {}
                it = QListWidgetItem(f"LiDAR network {lm.SIZE_NAMES.get(v.get('size'), v.get('size'))}   the picture only   {time.strftime('%Y-%m-%d %H:%M', time.localtime(v['ts']))}"
                                     + self.ml.distance_text(sc, "   ") + f"   up to {h.get('range_m', 0):g} m")
                it.setData(Qt.ItemDataRole.UserRole, v["path"])
                it.setToolTip(v["file"] + "\n" + lm.describe(h) + "\nCamera: " + lm.camera_text(h) + "\nIt gives a depth heat map from a picture: look at it with \"View heat map\" on the Model page. The Annotator does not use it yet.")
                self.models_list.addItem(it)
                continue
            if v.get("kind") == "distance":
                what = tc.model_types().get("nn_ladder" if v.get("family") == "mlp" else "classical_regress", {}).get("size_names", {})
                name = (f"network, rung {(v.get('info') or {}).get('rung')}" if v.get("family") == "mlp" else what.get(v.get("family"), v.get("family")))
                eh = tc.eval_harness()
                b90, _src = eh.band_value(v.get("bands"), None, 0.9)
                it = QListWidgetItem(f"{name}   distance only   {time.strftime('%Y-%m-%d %H:%M', time.localtime(v['ts']))}" + self.ml.distance_text(sc, "   ")
                                     + (f"   90% within {b90 * 100:.0f}%" if b90 is not None else ""))
                it.setData(Qt.ItemDataRole.UserRole, v["path"])
                lines = eh.bands_text(v.get("bands"))
                it.setToolTip(v["file"] + ("\nThis file holds a pickle: it is opened only if you say you trust it." if v.get("pickled") else "")
                              + ("\nError bands on the validation boxes (the error, relative to the labelled distance, that this share of the boxes stays inside):\n" + "\n".join(lines)
                                 if lines else "\nNo error bands in this file (it was made before the Trainer saved them)."))
                self.models_list.addItem(it)
                continue
            kind = {"two": "classes + boxes + distance", "old": "classes + boxes + distance (earlier kind)"}.get(tc.checkpoint_kind(v["path"]), "classes + boxes")
            it = QListWidgetItem(f"{self.ml.mr.SIZE_NAMES.get(v['size'], '?')}   {kind}   {time.strftime('%Y-%m-%d %H:%M', time.localtime(v['ts']))}"
                                 + (f"   mAP50 {sc['map50']}" if "map50" in sc else "") + self.ml.distance_text(sc))
            it.setData(Qt.ItemDataRole.UserRole, v["path"])
            it.setToolTip(v["file"])
            self.models_list.addItem(it)

    # ------------------------------------------------------------------ the ribbon, a block of the Workbench, the models
    def _on_ribbon_tab(self, index):
        """Each tab of the ribbon shows its page: Data, Model, Train, Setup."""
        self.pages.setCurrentIndex(index)
        self._foot_info()

    def set_workbench_block(self, info):
        """Called by the Workbench block that opened this window.  Its models are kept in the Workbench project (they are not also put in the Annotator's Models folder), the
        project is the block's own (no Save project as), and `info` says what the status bar shows: {"label", "title", "annotator": the Annotator wired in or "",
        "take": a function that takes that Annotator's dataset again (-> None or what went wrong), "changed": a function that tells the Workbench a model was made or removed}."""
        self.workbench_block = info
        self.tp.publish_shared = False
        self.tp.lidar_source = info.get("lidar_source")                 # the LiDAR network reads its frames from the wired Annotator where it is (annotated or not)
        self.save_as_btn.setVisible(False)
        self.take_btn.setVisible(bool(info.get("annotator")) and callable(info.get("take")))
        self.models_note.setText("They are kept in the Workbench project, inside its file.")
        self.refresh_bar()
        self._summary()                                                 # (the Data page says where the pictures will come from; the LiDAR page counts the Annotator's frames)

    def study_member(self):
        """What a Parametric Study of the Workbench keeps as this window: it runs the LiDAR network again and again with other settings (trainer_study.py, lidar_sweep.py)."""
        if getattr(self, "_study_member", None) is None:
            import trainer_study
            self._study_member = trainer_study.SweepMember(self)
        return self._study_member

    def _models_changed_here(self):
        fn = (self.workbench_block or {}).get("changed")
        if callable(fn):
            try:
                fn()
            except Exception:  # noqa: BLE001
                pass

    def take_from_annotator(self):
        fn = (self.workbench_block or {}).get("take")
        if not callable(fn) or self.running() or self._bg or self.preparing():
            return
        err = fn()
        self.status.setText("")
        if err:
            QMessageBox.warning(self, "Take from Annotator", err)
        else:
            self._data_changed()
            self.refresh_data()

    def _chosen_model(self):
        it = self.models_list.currentItem()
        if it is None and self.models_list.count() == 1:
            it = self.models_list.item(0)
        return it.data(Qt.ItemDataRole.UserRole) if it is not None else None

    def export_model(self):
        path = self._chosen_model()
        if not path:
            QMessageBox.information(self, "Export model", "Choose a model in the list of models first.")
            return
        dest, _ = QFileDialog.getSaveFileName(self, "Export the model as a file", os.path.basename(path), ("LiDAR network (*.oplm)" if path.lower().endswith(tc.LIDAR_EXT) else "Distance model (*.opdm)") if tc.is_distance_file(path) else "Model (*.pt)")
        if not dest:
            return
        try:
            out = self.tp.export_model(path, dest)
        except OSError as e:
            QMessageBox.critical(self, "Export model", f"Could not write the model: {e}")
            return
        self.status.setText(f"Exported {os.path.basename(out)}." if tc.is_distance_file(out)
                            else f"Exported {os.path.basename(out)}, with its information in {os.path.basename(self.ml.info_path(out))}.")

    def import_model(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Import model file(s)", "", "Models (*.pt *.opdm *.oplm);;Model (*.pt);;Distance model (*.opdm);;LiDAR network (*.oplm)")
        if paths:
            self.import_model_files(paths)

    def import_model_files(self, paths):
        """Takes model files into the project (the Workbench block then keeps each inside its project file up to 500 MB, or linked).  A .pt file can run code when it is loaded:
        the person is asked once."""
        paths = [p for p in paths if p.lower().endswith((".pt",) + tc.DISTANCE_EXTS) and os.path.isfile(p)]
        if not paths:
            return 0
        if any(p.lower().endswith(".pt") for p in paths):                  # (a distance model is numbers, and is only copied here; the one with a pickle asks when it is opened)
            r = QMessageBox.question(self, "Import model", "A model file (.pt) can contain code that runs when it is loaded.\n\nImport only models you made or trust. Import " + (
                f"these {len(paths)} files?" if len(paths) > 1 else os.path.basename(paths[0]) + "?"), QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if r != QMessageBox.StandardButton.Yes:
                return 0
        done, failed = [], []
        for p in paths:
            try:
                done.append(os.path.basename(self.tp.import_model(p)))
            except Exception as e:  # noqa: BLE001
                failed.append(f"{os.path.basename(p)}: {e}")
        self.refresh_models()
        self._models_changed_here()
        self.status.setText((f"Imported {', '.join(done)}. " if done else "") + ("; ".join(failed)))
        return len(done)

    def remove_model(self):
        path = self._chosen_model()
        if not path:
            QMessageBox.information(self, "Remove model", "Choose a model in the list of models first.")
            return
        r = QMessageBox.question(self, "Remove model", f"Remove {os.path.basename(path)} from this project?\n\nIt cannot be got back from here (export it first to keep a copy).",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if r != QMessageBox.StandardButton.Yes:
            return
        self.tp.remove_model(path)
        self.refresh_models()
        self._models_changed_here()

    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith((".pt",) + tc.DISTANCE_EXTS) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.import_model_files([u.toLocalFile() for u in e.mimeData().urls()])

    # ------------------------------------------------------------------ settings changes
    def _role_changed(self, sid, role):
        if self._loading:
            return
        if role == "split":
            self.open_split([sid])                              # nothing is written until the plan is applied there
            return
        removed = self.tp.set_role(sid, role)
        self.refresh_data()
        if role == "val" and removed:
            self.status.setText(f"{removed} distorted copies of that set were removed.")

    def _lid_role_changed(self, sid, role):
        """The LiDAR network: a recording marked by hand (Training or Validation) or given back to the share (Automatic).  Kept with the settings, by name."""
        if self._loading:
            return
        self.tp.set_lidar_pin(sid, role)
        self._lidar_after_change()

    def _lidar_after_change(self):
        """What the settings or a mark make of the recordings: the Now column and the words, at once (manifest only); the counted numbers follow in the background."""
        rows, alloc = self.tp.lidar_sets(self._params())
        self._lidar_table_update(rows, alloc)
        if self._counted:
            self._lidar_refresh()
        else:
            self._lidar_uncounted(alloc)

    def _lidar_table_update(self, rows, alloc):
        ld = tc.lidar_data()
        by = {r["session_id"]: r for r in rows}
        for r in range(self.sets_table.rowCount()):
            name = self.sets_table.item(r, 0)
            it = self.sets_table.item(r, 4)
            if name is not None and it is not None and name.text() in by:
                it.setText(ld.recording_now_text(by[name.text()], alloc))

    def open_split(self, preselect=()):
        """The Auto split window (trainer_split.SplitDialog); the Data page is refreshed afterwards."""
        try:
            import trainer_split as tsp
        except Exception as e:                                   # the annotator add-on (its split code) is missing
            QMessageBox.warning(self, "Auto split", f"The automatic split is not available: {e}")
            self.refresh_data()
            return None
        if not self.tp.annotated_ids():
            QMessageBox.information(self, "Auto split", "There are no annotated pictures to split yet. Import a dataset zip first.")
            self.refresh_data()
            return None
        dlg = tsp.SplitDialog(self, preselect)
        self._split_dialog = dlg
        dlg.exec()
        self._split_dialog = None
        self.refresh_data()
        if dlg.applied:
            n = dlg.removed
            self.status.setText("Split applied." + (f" {n} distorted copies of pictures that left training were removed." if n else ""))
        elif dlg.ended:
            self.status.setText("The split was ended: its sets train again.")
        return dlg

    def _classes_changed(self):
        if self._loading:
            return
        self.tp.set_settings({"model": {"classes": self._chosen_classes()}})
        self._summary()

    def _dist_changed(self):
        if self._loading:
            return
        ranges = {k: [self.dist_spins[k][0].value(), self.dist_spins[k][1].value()] for k in self.dist_checks}
        self.dist_box.setEnabled(self.dist_on.isChecked())
        self.tp.set_settings({"distortions": {"enabled": self.dist_on.isChecked(), "count": self.dist_count.value(), "ranges": ranges,
                                              "blur_chance": self.dist_spins["blur_chance"].value(), "share": self.dist_share.value(),
                                              "types": {k: c.isChecked() for k, c in self.dist_checks.items()}}})
        self._dist_note()

    LIDAR_INTRO = ("Each time a training picture is loaded it is changed at random within these ranges (lighter, blurred, noisy, hazy, moved up or down ...), with new changes in every epoch, "
                   "so the network copes with pictures that are not perfect. Nothing is stored. Unticked, the network still gets a small built-in change of brightness, contrast and colour.")
    LIDAR_FOOT = ("Held-out pictures, and the training pictures that are scored after every epoch, are never changed. The picture is mirrored half of the time whatever is set here. "
                  "The sample shows a made-up scene, not your pictures; the dots of a shifted picture move with it.")

    def _dist_view(self):
        """What the distortion page shows for the chosen kind: the LiDAR network changes pictures as it loads them (haze and shift, a share changed, no copies), the others make copies."""
        if getattr(self, "type_box", None) is None or getattr(self, "dist_preview", None) is None:
            return
        lidar = self._kind() == "lidar"
        self.dist_intro.setText(self.LIDAR_INTRO if lidar else "Extra, slightly changed copies of the training pictures (lighter, blurred, noisy ...), so the model copes with pictures that are not perfect.")
        self.dist_on.setText("Distort the training pictures as they are loaded" if lidar else "Train on distorted copies of the training pictures")
        for key in self._lidar_keys:
            self.dist_rows[key].setVisible(lidar)
        self.dist_share_w.setVisible(lidar)
        self.dist_count_w.setVisible(not lidar)
        self.dist_clear.setVisible(not lidar)
        self.dist_foot.setText(self.LIDAR_FOOT if lidar else "Copies are made when training starts (and again if you change these settings). Validation pictures are never distorted.")
        self._prev_timer.start()

    def _dist_preview_now(self):
        """Draws the sample window again from the settings as they are."""
        try:
            d = self.tp.settings["distortions"]
            lidar = self._kind() == "lidar"
            cfg = tc.distortion_preview_config(d, lidar) if d["enabled"] else None
            self.dist_preview.set_config(cfg, "" if cfg else "Tick the box above to see what the changes do.")
        except Exception as e:  # noqa: BLE001 - a sample that cannot be drawn must not stop the page
            self.dist_preview.set_config(None, f"No sample: {e}")

    def _dist_note(self):
        """Says what the next start has to make, so a long wait is known before Start training is pressed."""
        self._dist_view()
        p = self.tp.distortion_plan(self._distort_pictures)
        if self._spec().get("lidar"):
            self.dist_note.setText("The LiDAR network is changed as its pictures are loaded: no copies are made or stored." if p["enabled"] else "")
        elif self._spec().get("numpy_only") and p["enabled"]:
            self.dist_note.setText("This model type learns from the original pictures' boxes: no distorted copies are made for it, whatever is set here. (They are made again for a YOLO type.)")
        elif p["enabled"] and not self._counted:
            self.dist_note.setText("Press Count on the Data page to see how many distorted copies the next start makes.")
        elif not p["enabled"] or not p["pictures"]:
            self.dist_note.setText("")
        elif p["to_make"] == 0:
            self.dist_note.setText(f"All {p['pictures'] * p['count']:,} copies are made ({p['pictures']:,} training pictures x {p['count']}). "
                                   "The next training starts without making any.")
        else:
            some = f" {p['ready']:,} pictures already have theirs." if p["ready"] else ""
            self.dist_note.setText(f"The next training first makes {p['to_make']:,} copies ({p['pictures'] - p['ready']:,} training pictures x {p['count']}).{some} "
                                   "That can take minutes; it shows its progress and can be cancelled, and it is only done once.")

    def _type_changed(self):
        if self._loading:
            return
        types = tc.model_types()
        now = self.type_box.currentData() or "yolo"
        before = getattr(self, "_sizes_type", "yolo")
        mixed = before != now and (types.get(before, {}).get("lidar") or types.get(now, {}).get("lidar"))
        self._fill_sizes(None if mixed else self.size_box.currentData())          # (a size is kept from type to type, but a detector's "m" is not a LiDAR network's "m": that one starts at its own default)
        self._sizes_type = now
        self._show_kind_rows()
        self._dist_view()
        if self._kind() == "net":
            self._net_recipe_reset()
        self._continue_enable()
        self._model_changed()
        self.refresh_data()                                       # (the table lists the recordings the LiDAR network reads, or the sets of the project)

    def _lid_head_view(self):
        """The number of ranges and the softness only mean something when the network answers with distance ranges."""
        on = self.lid_head.currentData() == "bins"
        self.lid_bins.setEnabled(on)
        self.lid_soft.setEnabled(on)

    def _lid_head_changed(self):
        self._lid_head_view()
        self._model_changed()

    def _model_changed(self):
        if self._loading:
            return
        m = {"type": self.type_box.currentData(), "size": self.size_box.currentData(), "epochs": self.epochs.value(),
             "name": self.name_edit.text().strip(), "continue_from": self.cont_box.currentData() if self.cont_on.isChecked() else None,
             "distance_only": self.dist_only.isChecked()}
        m.update({k: s.value() for k, s in self.more.items()})
        m["params"] = self._params()
        self.tp.meta["settings"].setdefault("model", {})["params"] = {}      # (the settings are merged: a difference taken back must not stay in the old ones)
        self.tp.set_settings({"model": m})
        self._update_env_view()
        self._model_view_update()
        if self._kind() == "lidar":                             # (before Count no file is read: the words and the Now column come from the manifest, the files are looked at when Count is pressed or the run starts)
            self._lidar_after_change()

    def _fill_continue(self, want=None):
        was = self._loading
        self._loading = True
        self.cont_box.clear()
        seen = set()
        for label, d in (("this project", self.tp.models_dir), ("annotator", tc.annotator_models_dir())):
            for key in self.ml.FOLDERS:
                for v in self.ml.list_versions(d, key):
                    if v["path"] not in seen:
                        seen.add(v["path"])
                        kind = {"two": ", with distance", "old": ", with distance, earlier kind"}.get(tc.checkpoint_kind(v["path"]), "")
                        self.cont_box.addItem(f"{v['file'][:-3]}   ({label}{kind})", v["path"])
        if want and want not in seen:
            self.cont_box.addItem(os.path.basename(want), want)
        i = self.cont_box.findData(want) if want else -1
        self.cont_box.setCurrentIndex(i if i >= 0 else (0 if self.cont_box.count() else -1))
        self._loading = was

    def _row_visible(self, wdg, on):
        if hasattr(self.model_form, "setRowVisible"):                # Qt 6.4 and later
            self.model_form.setRowVisible(wdg, on)
        else:
            wdg.setVisible(on)

    def _spec(self):
        return tc.model_types().get(self.type_box.currentData() or "yolo", {})

    def _type_rows(self):
        """What the chosen kind uses: a distance-only model is trained from random weights (nothing to continue from) on the processor, from the original pictures."""
        numeric = bool(self._spec().get("numpy_only") or self._spec().get("lidar"))
        self.cont_on.setEnabled(not numeric)
        for wdg in (self.cont_row, self.cont_box, self.cont_browse):
            wdg.setEnabled(not numeric and self.cont_on.isChecked())
        self._show_kind_rows()

    def _continue_enable(self):
        self._type_rows()
        numeric = bool(self._spec().get("numpy_only") or self._spec().get("lidar"))
        on = self.cont_on.isChecked() and not numeric
        path = self.cont_box.currentData() if on else None
        kind = tc.checkpoint_kind(path) if path and os.path.isfile(path) else "plain"
        builtin = (self.type_box.currentData() or "") in ("yolo", "yolo_distance")
        self.cont_row.setEnabled(on)
        self.size_box.setEnabled(not on)
        # a classes + boxes model can go on as it is or get a distance model on top; one with a distance model keeps it
        self.type_box.setEnabled(not on or (kind == "plain" and builtin))
        self._sync_kind_buttons()
        show = on and self.type_box.currentData() == "yolo_distance" and kind != "old"
        if show != (not self.dist_only.isHidden()):
            self._row_visible(self.dist_only, show)                    # a whole row: the form gives its height back and lays itself out again

    def _continue_changed(self):
        self._type_follows_model()
        self._continue_enable()
        self._model_changed()

    def _type_follows_model(self):
        """A model that has a distance model is continued with it: choosing one switches the type to Classes + boxes + distance.
        A classes + boxes model leaves the type as it is (it can go on as it is, or get a distance model on top)."""
        path = self.cont_box.currentData() if self.cont_on.isChecked() else None
        cur = self.type_box.currentData()
        spec = tc.model_types().get(cur or "", {})
        if self._loading or not path or not os.path.isfile(path) or spec.get("script") not in (tc.HELPER_SCRIPT, tc.DISTANCE_SCRIPT):
            return
        want = tc.type_for_checkpoint(path, cur)
        if want != cur:
            self._loading = True
            try:
                self.type_box.setCurrentIndex(max(0, self.type_box.findData(want)))
                self._fill_sizes(self.size_box.currentData())
            finally:
                self._loading = False
            self._summary()

    def browse_model(self):
        path, _ = QFileDialog.getOpenFileName(self, "Model to continue from", "", "Model (*.pt)")
        if path:
            path = os.path.normpath(path)
            self._fill_continue(path)
            self.cont_on.setChecked(True)
            self._type_follows_model()
            self._continue_enable()
            self._model_changed()

    def clear_distortions(self):
        if self.preparing() or self.running():
            QMessageBox.information(self, "Distorted copies", "Wait for the training to finish (or stop it) first.")
            return
        if QMessageBox.question(self, "Distorted copies", "Delete all distorted copies? They are made again when the next training starts.") \
                == QMessageBox.StandardButton.Yes:
            self.tp.clear_distortions()
            self.tp.meta.pop("distortion_sig", None)
            self.tp.save()
            self.status.setText("Distorted copies deleted.")
            self._dist_note()

    def _ensure_me(self):
        if not self.me:
            self.me = tc.default_me()
        return self.me

    # ------------------------------------------------------------------ import (in the background)
    def _bg_run(self, work, done, text):
        """work() runs in a thread; done(result) / failure message run in the window's thread."""
        self._bg = True
        self.status.setText(text)

        def run():
            try:
                res = work()
            except Exception as e:  # noqa: BLE001
                err = e
                self.post(lambda: self._bg_failed(err))
                return
            self.post(lambda: done(res))
        threading.Thread(target=run, daemon=True).start()

    def _bg_failed(self, err):
        self._bg = False
        self.status.setText("")
        QMessageBox.critical(self, "Trainer", f"That did not work:\n\n{err}")

    def _progress(self, label):
        return lambda d, t: self.post(lambda: self.status.setText(f"{label}: {d}/{t}"))

    def import_zip(self):
        if self._bg:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "Import dataset zip(s) (made by the annotator or a Trainer)", "", "Dataset zip (*.zip)")
        me = self._ensure_me() if paths else None
        if not me:
            return
        queue = list(paths)
        report = []

        def next_zip():
            if not queue:
                self._bg = False
                self._imports_done(report)
                return
            z = queue.pop(0)
            self._bg_run(lambda: self.tp.plan_import(z, me, self._progress("Reading " + os.path.basename(z))),
                         lambda plan: self._planned(plan, me, report, next_zip), f"Reading {os.path.basename(z)} ...")
        next_zip()

    def _planned(self, plan, me, report, nxt):
        self._bg = False
        choices = None                                           # None = whoever edited last wins
        n = len(plan["conflicts"])
        if n:
            box = QMessageBox(self)
            box.setWindowTitle("Same pictures, annotated differently")
            box.setText(f"{n} picture(s) in {os.path.basename(plan['_zip'])} are annotated differently from your copy.\n\nWhich version should be kept?")
            mine = box.addButton("Keep mine", QMessageBox.ButtonRole.AcceptRole)
            theirs = box.addButton("Take the zip's", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("Newest edit wins", QMessageBox.ButtonRole.AcceptRole)
            cancel = box.addButton("Skip this zip", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked is cancel or clicked is None:
                self.tp.discard_plan(plan)
                self.status.setText("")
                nxt()
                return
            if clicked is mine:
                choices = {c["uid"]: "mine" for c in plan["conflicts"]}
            elif clicked is theirs:
                choices = {c["uid"]: "theirs" for c in plan["conflicts"]}

        def done(res):
            self._bg = False
            report.append((os.path.basename(plan["_zip"]), res))
            nxt()
        self._bg_run(lambda: self.tp.apply_import(plan, choices, me, self._progress("Importing")), done, "Importing ...")

    def _imports_done(self, report):
        self.status.setText("")
        self._data_changed()
        self.refresh_data()
        if report:
            lines = []
            for name, r in report:
                bits = [f"{r['new']} new" if r["new"] else "", f"{r['updated']} updated" if r["updated"] else "",
                        f"{r['duplicates']} already there" if r["duplicates"] else "",
                        f"classes added: {', '.join(r['added_classes'])}" if r["added_classes"] else ""]
                lines.append(f"{name}: " + (", ".join(b for b in bits if b) or "nothing new"))
            QMessageBox.information(self, "Import finished", "\n".join(lines) + "\n\nMark which sets are Validation before you train.")

    # ------------------------------------------------------------------ training
    def check_env(self):
        """Looks for Pythons with torch / ultralytics (in the background) and offers them in the Training Python box."""
        self.env_label.setText("Looking for a Python with torch, ultralytics and a GPU ... (this takes a few seconds)")
        saved = self.tp.settings.get("python")

        def run():
            paths = tc.find_pythons()
            if saved and saved not in paths:
                paths.insert(0, saved)
            infos = tc.probe_all(paths) if paths else []
            self.post(lambda: self._pythons_found(infos, saved))
        threading.Thread(target=run, daemon=True).start()

    def _pythons_found(self, infos, saved):
        self._infos = {i["python"]: i for i in infos}
        was = self._loading
        self._loading = True
        self.py_box.clear()
        for i in infos:
            what = (f"torch {i['torch']}" + (f", GPU {i['gpu']}" if i["cuda"] else ", no GPU")) if i["torch"] else "no torch"
            self.py_box.addItem(f"{i['python']}   ({what}{'' if i['ultralytics'] else ', no ultralytics'})", i["python"])
        want = saved if saved in self._infos else (infos[0]["python"] if infos else None)
        if want:
            self.py_box.setCurrentIndex(self.py_box.findData(want))
        self._loading = was
        self._python_chosen(save=bool(saved) and want == saved)
        if not self._offered and not self._closed and self.env and tc.can_download(self.env) and not self._spec().get("numpy_only"):
            self._offered = True                               # asked once on its own; the button below the text asks again
            QTimer.singleShot(300, self.offer_download)

    def _python_chosen(self, save=True):
        if self._loading:
            return
        p = self.py_box.currentData()
        self.env = getattr(self, "_infos", {}).get(p)
        if p and save:
            self.tp.set_settings({"python": p})
        self._update_env_view()

    def browse_python(self):
        path, _ = QFileDialog.getOpenFileName(self, "Python to train with (python.exe)", "", "Python (python.exe python python3);;All files (*)")
        if not path:
            return
        path = os.path.normpath(path)
        self.env_label.setText("Checking that Python ...")

        def run():
            info = tc.check_env(path)
            self.post(lambda: self._added_python(info))
        threading.Thread(target=run, daemon=True).start()

    def _added_python(self, info):
        infos = dict(getattr(self, "_infos", {}))
        infos[info["python"]] = info
        self.tp.set_settings({"python": info["python"]})
        self._pythons_found(list(infos.values()), info["python"])

    # ------------------------------------------------------------------ downloading torch and ultralytics
    def _pkg_buttons(self, offer):
        """The download button (when OpenPara's own Python lacks something) and the remove button (when something was downloaded)."""
        names = ""
        if self.env:
            need_t, need_u = tc.missing_packages(self.env)
            names = " and ".join(n for n, need in (("torch", need_t), ("ultralytics", need_u)) if need)
        self.btn_pkg_install.setText(f"Download {names}..." if names else "Download torch and ultralytics...")
        self.btn_pkg_install.setVisible(bool(offer))
        self.btn_pkg_remove.setVisible(tc.has_packages() and not self._pkg)
        self.btn_pkg_remove.setEnabled(not self.running())

    def _ask_download(self, text, choices):
        """Asks which download to make: choices = [(button text, kind)]; returns the kind, or None for Not now."""
        box = QMessageBox(self)
        box.setWindowTitle("Download what training needs")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(text)
        buttons = {box.addButton(label, QMessageBox.ButtonRole.AcceptRole): kind for label, kind in choices}
        box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return buttons.get(box.clickedButton())

    def offer_download(self):
        """Asks (once, with the size) whether to download what OpenPara's own Python lacks, then does it in the background."""
        if self._pkg or self._closed or not self.env or not tc.can_download(self.env):
            return
        need_t, need_u = tc.missing_packages(self.env)
        names = " and ".join(n for n, need in (("torch", need_t), ("ultralytics", need_u)) if need)
        text = f"Training needs {names}, and the Python OpenPara runs on does not have {'it' if not (need_t and need_u) else 'them'} yet.\n\n"
        if need_t:
            gpu = tc.nvidia_gpu()
            if gpu:
                text += (f"This computer has an NVIDIA GPU ({gpu}). The GPU version trains much faster:\n    {tc.DOWNLOAD_TEXT['cuda']}.\n"
                         f"The CPU version works on any computer but is slow:\n    {tc.DOWNLOAD_TEXT['cpu']}.\n\n")
                choices = [("Download the GPU version", "cuda"), ("Download the CPU version", "cpu")]
            else:
                text += f"No NVIDIA GPU was found, so this is the CPU version: slow, but it works.\n    {tc.DOWNLOAD_TEXT['cpu']}.\n\n"
                choices = [("Download", "cpu")]
        else:
            text += "It is a small download (about 0.2 GB).\n\n"
            choices = [("Download", "cpu")]
        text += "It is done once, needs an internet connection, and you can keep working while it downloads."
        kind = self._ask_download(text, choices)
        if kind:
            self.start_download(kind)

    def start_download(self, kind):
        if self._pkg or not self.env:
            return
        python = self.env["python"]
        need_t, need_u = tc.missing_packages(self.env)
        state = self._pkg = {"stop": False, "t0": time.time(), "text": "Starting ...", "kind": kind}
        self.pkg_box.setVisible(True)
        self.pkg_cancel.setEnabled(True)
        self._update_env_view()
        self._pkg_show()

        def say(t):
            self.post(lambda: state.update(text=t))

        def run():
            err, cancelled = None, False
            try:
                tc.install_packages(kind, need_t, need_u, progress=say, stop=lambda: state["stop"])
            except tc.Cancelled:
                cancelled = True
            except tc.InstallError as e:
                err = str(e)
            except Exception as e:  # noqa: BLE001
                err = f"The download failed unexpectedly: {e}"
            info = None if (err or cancelled) else tc.check_env(python)
            self.post(lambda: self._download_done(python, info, err, cancelled))
        threading.Thread(target=run, daemon=True).start()

    def cancel_download(self):
        if self._pkg:
            self._pkg["stop"] = True
            self._pkg["text"] = "Cancelling ..."
            self.pkg_cancel.setEnabled(False)

    def _pkg_show(self):
        if self._pkg:
            n = int(time.time() - self._pkg["t0"])
            self.pkg_text.setText(f"{self._pkg['text']}   ({n // 60}:{n % 60:02d})")

    def _download_done(self, python, info, err, cancelled):
        if self._closed:
            return
        self._pkg = None
        self.pkg_box.setVisible(False)
        if err:
            QMessageBox.warning(self, "Download", err)
        elif cancelled:
            self.status.setText("The download was cancelled; nothing was installed.")
        elif info is not None:
            self._added_python(info)
            if info["ok"]:
                gpu = f"GPU: {info['gpu']}" if info.get("cuda") else "This is the CPU version, so training is slow (fine for a try)."
                QMessageBox.information(self, "Download", f"Done. torch {info['torch']} and ultralytics {info['ultralytics']} are installed.\n\n{gpu}")
            else:
                QMessageBox.warning(self, "Download", "The download finished, but the Trainer still cannot use it:\n\n" + tc.env_text(info))
        self._update_env_view()

    def remove_downloaded(self):
        """Deletes the packages the Trainer downloaded (the way back to how it was; they can be downloaded again)."""
        if self._pkg or self.running() or not tc.has_packages():
            return
        r = QMessageBox.question(self, "Remove the downloaded packages", "Delete the torch and ultralytics that OpenPara downloaded for its own Python? "
                                 "They can be downloaded again, but training needs them.",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if r != QMessageBox.StandardButton.Yes:
            return
        try:
            tc.remove_packages()
        except tc.InstallError as e:
            QMessageBox.warning(self, "Remove", str(e))
        self._offered = True                                   # taken away on purpose: not asked again unasked (the button stays)
        self.check_env()

    def _update_env_view(self):
        if self.env is None:
            if not self.py_box.count():
                self.env_label.setText("No Python was found. Use Browse... to pick the python.exe that has torch and ultralytics.")
            self._pkg_buttons(False)
            return
        spec = self._spec()
        size = self.size_box.currentData()
        problems, warnings = tc.env_problems(self.env, spec, size)
        text = tc.env_text(self.env, spec, size)
        if problems:
            self.env_label.setStyleSheet("color: #b00020;")
            text = "Training is not possible with this Python yet:\n" + text
        elif warnings:
            self.env_label.setStyleSheet("color: #b36b00;")
        else:
            self.env_label.setStyleSheet("")
        offer = tc.can_download(self.env) and not self._pkg and not spec.get("numpy_only") and not tc.lidar_baseline_only(spec, size)
        if offer:
            text += "\nOpenPara can download what is missing: press the button below."
        self.env_label.setText(text)
        self._pkg_buttons(offer)
        self._set_run_buttons(start=not self.running() and not self.preparing())

    def start(self):
        """Prepares the run in a background thread (the distorted copies and the run's copy of the data can take minutes), showing what
        it is doing; the window stays usable and Cancel ends it.  Then the training program starts."""
        if self.running() or self._bg or self.preparing():
            return
        if self.env is None or tc.env_problems(self.env, self._spec(), self.size_box.currentData())[0]:
            QMessageBox.warning(self, "Training", tc.env_text(self.env, self._spec(), self.size_box.currentData()) if self.env else "No usable Python yet. Wait for the scan to finish, or use Browse... to pick one.")
            return
        me = self._ensure_me()
        if not me:
            return
        self._model_changed()
        prep = self._prep = {"stop": False, "stage": "", "done": 0, "total": 0, "t0": time.time(), "stage_t0": time.time(), "first": None,
                             "finished": [], "count": int(self.tp.settings["distortions"]["count"])}
        python = self.env["python"]

        def progress(stage, done, total):                      # called from the thread: only notes the numbers, _tick shows them
            if stage != prep["stage"]:
                if prep["total"]:                              # the stage that just ended, for a line in the log
                    prep["finished"].append((prep["stage"], prep["total"], time.time() - prep["stage_t0"]))
                prep.update(stage=stage, stage_t0=time.time(), first=None, done=0, total=0)
            if prep["first"] is None and total:
                prep["first"] = done                           # where this stage began (copies made by an earlier start are not timed)
            prep["done"], prep["total"] = done, total

        def run():
            try:
                job = self.tp.start_run(me["name"], progress_cb=progress, python=python, stop=lambda: prep["stop"])
            except BaseException as e:  # noqa: BLE001
                err = e
                self.post(lambda: self._prep_failed(prep, err))
                return
            self.post(lambda: self._prep_done(prep, job))

        self.log.clear()
        self.log.appendPlainText("Preparing the training data ...")
        self._live_reset()
        self.ribbon.show_page("Train")                         # (the runs, the numbers and the charts are on the Train page)
        self._prep_view(True)
        self._prep_show()
        if not self._supply(prep, progress):                   # a Workbench block takes what this model needs from its Annotator first (said and ended here when it cannot)
            return
        threading.Thread(target=run, daemon=True).start()

    def _supply(self, prep, progress):
        """A Trainer block of the Workbench opens with no pictures: what the chosen model needs is taken from the wired Annotator now, when Start training is pressed.
        The LiDAR network reads every picture with depth where the Annotator keeps it (nothing is copied here first; the run links or copies them), the other models take the annotated
        pictures, boxes and distances (what has not changed since the last time is not taken again).  Runs in the window's thread: the numbers go to the bar.
        -> True to go on; False after saying what went wrong (or that it was cancelled), the window is then as it was before Start."""
        fn = (self.workbench_block or {}).get("supply")
        if not callable(fn):
            return True

        def note(label, done, total):
            prep["take"] = label
            progress("take", done, total)
            self._prep_show()
            QApplication.processEvents()
            if prep["stop"]:
                raise tc.Cancelled()
        kind = "lidar" if self._spec().get("lidar") else "boxes"
        try:
            err = fn(kind, note)
        except BaseException as e:  # noqa: BLE001
            self._prep_failed(prep, e)
            return False
        if err:
            self._prep_failed(prep, ValueError(err))
            return False
        if kind == "boxes":
            self._data_changed()
            self._counted = True                               # (the run just took them: the numbers are counted now, as before)
            self.refresh_data()                                # (the pictures are here now: the Data page, the classes and the numbers)
        return True

    def _prep_view(self, on):
        """The window while a run is being prepared: the left panel and the bar's commands wait, Stop is Cancel, the bar shows."""
        for pg in self.panel_pages:
            pg.setEnabled(not on)
        for b in self.bar_buttons:
            b.setEnabled(not on)
        self.py_box.setEnabled(not on)
        self._set_run_buttons(start=not on and not self.running(), stop=on or self.running(), stop_text="Cancel" if on else "Stop")
        self.prep_bar.setVisible(on)
        self._run_state_changed()

    def _run_state_changed(self):
        """What can be changed follows what is going on: the kind buttons, the recipe's controls, the seeds and learning rates."""
        self._sync_kind_buttons()
        self._net_enable()
        self._runs_caption()

    @staticmethod
    def _dur(secs):
        secs = int(round(secs))
        return f"{secs} s" if secs < 60 else f"{secs // 60} min {secs % 60:02d} s" if secs < 3600 else f"{secs // 3600} h {secs % 3600 // 60:02d} min"

    def _prep_text(self, p):
        """(text, done, total) for the stage the preparation is in; total 0 = no count to show."""
        stage, done, total = p["stage"], p["done"], p["total"]
        if stage == "model":
            return "Reading the model to continue from ...", 0, 0
        if stage == "distortions":
            if not total:
                return "Looking which training pictures still need distorted copies ...", 0, 0
            text = f"Making distorted copies: {done:,} of {total:,} training pictures ({p['count']} copies each)"
            made, secs = done - (p["first"] or 0), time.time() - p["stage_t0"]
            if made >= 5 and secs >= 3 and done < total:
                text += f" - about {self._dur((total - done) * secs / made)} left"
            return text, done, total
        if stage == "copy":
            return (f"Putting the run's copy of the data together: {done:,} of {total:,} pictures" if total
                    else "Putting the run's copy of the data together ..."), done, total
        if stage == "slam":
            return (f"Placing the recordings in the SLAM map: {done:,} of {total:,} recordings (the first run makes each map, the next ones read it)" if total
                    else "Looking for the SLAM maps of the recordings ..."), done, total
        if stage == "take":
            what = {"reading": "Reading the annotated pictures of the Annotator", "comparing": "Comparing them with what is here", "taking": "Taking the pictures from the Annotator"}.get(p.get("take"), "Taking the pictures from the Annotator")
            return (f"{what}: {done:,} of {total:,}" if total else what + " ..."), done, total
        if stage == "start":
            return "Starting the training program ...", 0, 0
        return "Preparing the training data ...", 0, 0

    def _prep_show(self):
        p = self._prep
        if p is None:
            return
        text, done, total = self._prep_text(p)
        if p["stop"]:
            text = "Cancelling ..."
        self._prep_log(p)
        self.prep_bar.setRange(0, total if total else 0)       # 0, 0 = a moving bar: busy, nothing to count
        if total:
            self.prep_bar.setValue(done)
            self.prep_bar.setFormat(f"{done * 100 // total}%")
        self.run_label.setText(text)

    def _prep_log(self, p):
        """A line in the log for every stage that has ended since the last look."""
        while p["finished"]:
            stage, total, secs = p["finished"].pop(0)
            if stage == "distortions":
                self.log.appendPlainText(f"Distorted copies ready for {total:,} training pictures ({self._dur(secs)}).")
            elif stage == "take":
                self.log.appendPlainText(f"The pictures of the Annotator are here: {total:,} ({self._dur(secs)}).")
            elif stage == "slam":
                self.log.appendPlainText(f"The SLAM maps are ready for {total:,} recordings ({self._dur(secs)}).")
            elif stage == "copy":
                self.log.appendPlainText(f"The run's copy of the data is ready: {total:,} pictures ({self._dur(secs)}).")

    def _prep_end(self, prep):
        if self._prep is not prep:
            return False
        self._prep = None
        if self._closed:
            return False
        self._prep_view(False)
        self._dist_note()
        return True

    def _prep_done(self, prep, job):
        if not self._prep_end(prep):
            job.stop()                                         # the tab was closed meanwhile
            return
        self._prep_log(prep)
        self.job = job
        self._job_net = self._kind() == "net"
        self._stop_after = self._job_net and self._run_count() > 1          # a sweep can be stopped after the run that is going
        self._stop_after_asked = False
        self._set_run_buttons(start=False, stop=True, stop_text="Stop after\nthis run" if self._stop_after else "Stop")
        self._run_state_changed()
        if not self._job_net:
            self._runs_single("Running")
        self.run_label.setText(f"Training ... ({os.path.basename(job.run_dir)})")
        self.log.appendPlainText(f"Prepared in {self._dur(time.time() - prep['t0'])}. The training program is starting "
                                 "(loading PyTorch takes a moment before its first lines appear).\n")

    def _prep_failed(self, prep, err):
        if not self._prep_end(prep):
            return
        if isinstance(err, tc.Cancelled):
            self.run_label.setText("Cancelled before training started. " + ("The pictures taken from the Annotator so far are kept, so the next start goes on from there."
                                                                              if prep["stage"] == "take" else "Distorted copies that were made are kept, so the next start goes on from there."))
            self.log.appendPlainText("Cancelled.")
            return
        self.run_label.setText("Training did not start.")
        self.log.appendPlainText(f"Training did not start: {err}")
        if isinstance(err, ValueError):
            QMessageBox.warning(self, "Training", str(err))
        else:
            QMessageBox.critical(self, "Training", f"Could not start training:\n\n{err}")

    def stop(self):
        if self.preparing():
            self._prep["stop"] = True
            self._set_run_buttons(stop=False)
            self._prep_show()
        elif self.running():
            if getattr(self, "_stop_after", False) and not self._stop_after_asked:
                self._stop_after_asked = True                  # the run that is going ends, the rest are not started, and a model is made from the runs that finished
                self.job.stop_after_run()
                self._set_run_buttons(stop_text="Stop now")
                self.status.setText("Stopping after the run that is going: the runs that finished are kept. Press Stop now to end it at once (nothing is saved then).")
            else:
                self.job.stop()

    def _tick(self):
        if self._prep is not None:
            self._prep_show()
        if self._pkg is not None:
            self._pkg_show()
        if self.job is None:
            return
        text = self.job.read_log()
        if text:
            self.log.appendPlainText(text.rstrip("\n"))
            if not getattr(self, "_job_net", False):
                self._log_progress(text)
        if getattr(self, "_job_net", False):
            self._live_poll(self.job.run_dir)
        code = self.job.poll()
        if code is None:
            return
        job, self.job = self.job, None
        text = job.read_log()
        if text:
            self.log.appendPlainText(text.rstrip("\n"))
        if getattr(self, "_job_net", False):
            self._live_poll(job.run_dir)
        else:
            self._runs_single("Stopped" if job.stopped else "Done")
        self._set_run_buttons(start=True, stop=False, stop_text="Stop")
        self._run_state_changed()
        if self.status.text().startswith("Stopping after"):
            self.status.setText("")
        res = job.result()
        if res and res.get("ok") and res.get("kind") == "nn_ladder" and not job.stopped:
            self.charts.set_runs_dir(self.tp.runs_dir)
            if self.charts.load(job.run_dir):
                self.run_tabs.setCurrentWidget(self.charts)      # (a network run has charts to look at)
        if job.stopped:
            self.run_label.setText("Stopped. Nothing was saved from this run.")
        elif res and res.get("ok") and res.get("warning"):
            self.run_label.setText("Finished, but not with what was asked for - see the end of the log. " + res["warning"])
            self.refresh_models()
            self._models_changed_here()
            self._tell_annotators()
        elif res and res.get("ok") and res.get("kind") == "lidar_net" and res.get("message"):
            self.run_label.setText(res["message"])
        elif res and res.get("ok") and res.get("stopped_early"):
            self.run_label.setText(f"Stopped after the run that was going ({res['stopped_early']} of {res.get('planned')} runs). The model is made from the runs that finished and saved"
                                   + (" in this project." if self.workbench_block else " and the annotator lists it."))
            self.refresh_models()
            self._models_changed_here()
            self._tell_annotators()
        elif res and res.get("ok"):
            self.run_label.setText("Finished. The new model is saved" + (" in this project." if self.workbench_block else " and the annotator lists it."))
            self.refresh_models()
            self._models_changed_here()
            self._tell_annotators()
        else:
            self.run_label.setText("Training did not finish - see the log. Nothing was saved from this run.")

    def _tell_annotators(self):
        tabs = getattr(self.host, "tabs", None)
        if tabs is None:
            return
        for i in range(tabs.count()):
            w = tabs.widget(i)
            fn = getattr(w, "_models_changed", None)
            if callable(fn):
                try:
                    fn()
                except Exception:  # noqa: BLE001
                    pass
