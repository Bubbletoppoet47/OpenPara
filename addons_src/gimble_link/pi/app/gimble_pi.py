#!/usr/bin/env python3
"""
gimble_pi.py - the whole LiDAR + camera pipeline on the Raspberry Pi (touchscreen friendly).

What it does
------------
  * Shows the live USB-camera picture with the LiDAR dots drawn on it (using the saved
    calibration in lidar_camera_extrinsics.json and the lens model in camera_intrinsics.json).
  * REC saves a training dataset: for every sample a camera image plus a metric depth map
    made from the LiDAR (and optionally the raw LiDAR points), so a vision-only depth model
    can be trained to predict what the LiDAR measures.
  * CALIB runs the wall-target calibration (the four ArUco squares) right on the Pi.

Buttons (right-hand panel, all big enough for a finger)
-------------------------------------------------------
  Live screen, AUTO:    REC / STOP   MODE   SNAP   GAP/HANG   DOTS   RANGE   CALIB   CAM   QUIT (tap twice)
  Live screen, MANUAL:  REC / STOP   MODE   SNAP KEY   CLEAR   DOTS   RANGE   CALIB   CAM   QUIT (tap twice)
  Calib screen:         CAPTURE   UNDO   AUTO   DOTS   SAVE   BACK
Keyboard (optional):  r rec/stop, a mode, d dots, m range (type min / max in metres), q quit;
                      AUTO: s snap, t timing (gap / hang), c calibrate;   MANUAL: your snap key, c clear.

Press REC first, then work in either mode, then STOP. Every sample of the session goes into the same dataset folder.
  AUTO (sparse, like before): a sample every GAP seconds, each made from the last HANG seconds of LiDAR.
  MANUAL (dense): hold the rig still while the LiDAR dots pile up (the screen shows how much of the picture is filled),
      then press the snap key: one sample holding everything that piled up since the last sample. Move, hold, press again.
      Tap SNAP KEY, then press the key you want to use (default Space). CLEAR (key C) starts the pile over.
RANGE: only LiDAR points between min and max metres are drawn and written into the depth maps; the colours
span that range. The raw LiDAR .npz always keeps every point. The setting is remembered (gimble_settings.json),
and so are the mode, gap, hang and snap key.

Where files go: next to this script (so on the USB drive itself):
    dataset/<date_time>/images/000001.jpg      camera frame (raw, as the camera delivered it)
    dataset/<date_time>/depth/000001.png       16-bit PNG, depth in millimetres, 0 = no LiDAR return
                                               (looks almost black in a normal image viewer - that is normal)
    dataset/<date_time>/depth_vis/000001.jpg   the same depth as coloured dots on the dimmed picture, for looking at
    dataset/<date_time>/lidar/000001.npz       raw LiDAR points x,y,z,intensity (LiDAR frame, metres)
    dataset/<date_time>/index.csv, meta.json   timestamps, camera model, extrinsics, settings
Depth is the z-distance along the camera's optical axis (what depth-estimation networks predict)
in the same pixel grid as the raw image. Use view_dataset.py to page through a session.

Run:  python3 gimble_pi.py            (see README_PI.md for one-time setup)
"""
import argparse
import csv
import datetime
import json
import os
import queue
import shutil
import sys
import threading
import time

import numpy as np

try:
    import cv2
except ImportError:
    sys.exit("OpenCV missing: sudo apt install -y python3-opencv")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import gimble_paths as gpaths  # noqa: E402   (where the settings, recordings, model and log are on the drive)

from lidar_camera_overlay import Extrinsics, Intrinsics, draw_dots, project, rot_adj  # noqa: E402
from lidar_receiver import LidarReceiver  # noqa: E402

PANEL_W = 118
BTN_H = 50           # button height (px) - compact but still fine for a finger
DEFAULT_RANGE = (0.15, 10.0)   # metres: LiDAR points outside this are not drawn / not put in depth maps
BTN_BG = (70, 70, 70)
BTN_ON = (60, 140, 60)
BTN_RED = (40, 40, 200)
BTN_WARN = (0, 130, 220)
TXT = (255, 255, 255)
SUB = (220, 200, 185)          # the small second line on a button
MAX_GAP_S = 3600.0             # AUTO: longest time between samples you can type
MAX_HANG_S = 20.0              # AUTO: longest HANG you can type
MANUAL_MAX_S = 120.0           # MANUAL: the pile stops growing after this long (memory); save it or CLEAR
PREVIEW_MAX_S = 1.0            # AUTO: the live dots show at most this much LiDAR (the saved sample uses the whole HANG)
SNAP_LOCK_S = 0.7              # MANUAL: a held-down snap key saves one sample, not thirty
DEFAULT_SNAP_KEY = 32          # Space
RESERVED_KEYS = set("radmqc")  # keys the live screen already uses; the snap key cannot be one of them


def log(msg):
    line = f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line)
    try:
        with open(gpaths.LOG_FILE, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def shadow_text(img, text, org, scale=0.55, color=TXT, thick=1):
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thick + 2, cv2.LINE_AA)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)


def fmt_s(x):
    """Seconds as short text: 5 -> '5', 0.3333 -> '0.333', 1.0 -> '1'."""
    return f"{round(float(x), 3):g}"


def key_name(k):
    """What the snap key is called on the button: 32 -> 'SPACE', 120 -> 'X'."""
    if k == 32:
        return "SPACE"
    if k == 13:
        return "ENTER"
    if k == 9:
        return "TAB"
    return chr(k).upper() if 33 <= k <= 126 else f"KEY {k}"


def fold_key(k):
    """Capital letters count as the small ones, so Caps Lock does not change which key saves."""
    return k + 32 if 65 <= k <= 90 else k


def number_setting(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return v if lo <= v <= hi else default


# ---------------------------------------------------------------------------
# Dataset writer (background thread so saving never freezes the picture)
# ---------------------------------------------------------------------------


def depth_vis(frame, depth_mm, background=0.45, near=0.5, far=6.0):
    """Human-viewable depth: the picture dimmed, with each LiDAR return drawn as a coloured 3x3 dot.
    (The real depth PNG is 16-bit millimetres, so image viewers show it as almost black.)"""
    img = (frame.astype(np.float32) * background).astype(np.uint8)
    vi, ui = np.nonzero(depth_mm)
    if len(vi):
        z = depth_mm[vi, ui] / 1000.0
        t = np.clip((z - near) / (far - near), 0, 1)
        col = cv2.applyColorMap((255 * (1 - t)).astype(np.uint8).reshape(-1, 1), cv2.COLORMAP_TURBO).reshape(-1, 3)
        order = np.argsort(-z)
        h, w = depth_mm.shape
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                img[np.clip(vi[order] + dy, 0, h - 1), np.clip(ui[order] + dx, 0, w - 1)] = col[order]
    return img


class SessionWriter:
    def __init__(self, root, meta, save_points, rng=(0.5, 6.0)):
        self.rng = rng
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.dir = os.path.join(root, stamp)
        n = 2
        while os.path.exists(self.dir):              # two sessions in the same second never share a folder
            self.dir = os.path.join(root, f"{stamp}_{n}")
            n += 1
        for sub in ("images", "depth", "depth_vis", "lidar"):
            os.makedirs(os.path.join(self.dir, sub), exist_ok=True)
        self.meta = meta
        self._write_meta()
        self.csv_f = open(os.path.join(self.dir, "index.csv"), "w", newline="")
        self.csv = csv.writer(self.csv_f)
        self.csv.writerow(["idx", "time_unix", "image", "depth", "lidar", "lidar_points_total",
                           "depth_pixels", "sharpness"])
        self.save_points = save_points
        self.q = queue.Queue(maxsize=40)
        self.count = 0          # samples handed over (some may still be waiting in the queue)
        self.written = 0        # samples that are on the drive
        self.failed = 0         # samples that could not be written
        self.dropped = 0        # samples refused because the queue was full (not counted in count)
        self.t0 = time.time()
        self._th = threading.Thread(target=self._run, daemon=True)
        self._th.start()

    def _write_meta(self):
        with open(os.path.join(self.dir, "meta.json"), "w") as f:
            json.dump(self.meta, f, indent=2)

    def note_sampling(self, entry):
        """AUTO / MANUAL, gap or hang changed during the session: written into meta.json, so it is known which samples were which."""
        self.meta.setdefault("sampling_history", []).append(entry)
        try:
            self._write_meta()
        except OSError as e:
            log(f"meta.json write error: {e}")

    def pending(self):
        return self.q.qsize()

    def add(self, t, frame, depth_mm, pts, n_depth, sharp, block=False):
        """Hands one sample to the writer thread.  False when the queue stays full (the sample is then not counted)."""
        self.count += 1
        item = (self.count, t, frame, depth_mm, pts, n_depth, sharp)
        try:
            if block:
                self.q.put(item, timeout=10)
            else:
                self.q.put_nowait(item)
        except queue.Full:
            self.dropped += 1
            self.count -= 1
            return False
        return True

    def _run(self):
        while True:
            item = self.q.get()
            if item is None:
                break
            i, t, frame, depth, pts, n_depth, sharp = item
            try:
                name = f"{i:06d}"
                cv2.imwrite(os.path.join(self.dir, "images", name + ".jpg"), frame,
                            [cv2.IMWRITE_JPEG_QUALITY, 95])
                cv2.imwrite(os.path.join(self.dir, "depth", name + ".png"), depth)
                cv2.imwrite(os.path.join(self.dir, "depth_vis", name + ".jpg"), depth_vis(frame, depth, near=self.rng[0], far=self.rng[1]),
                            [cv2.IMWRITE_JPEG_QUALITY, 90])
                lid = ""
                if self.save_points:
                    lid = f"lidar/{name}.npz"
                    np.savez_compressed(os.path.join(self.dir, lid), points=pts.astype(np.float32))
                self.csv.writerow([i, f"{t:.4f}", f"images/{name}.jpg", f"depth/{name}.png", lid,
                                   len(pts), n_depth, f"{sharp:.1f}"])
                self.csv_f.flush()
                self.written += 1
            except Exception as e:  # noqa: BLE001  (one bad sample must not stop the others, or leave STOP waiting for ever)
                self.failed += 1
                log(f"write error on sample {i}: {e}")

    def close(self):
        """Waits until every queued sample is on the drive, then closes the files.  There is no time limit: a sample that was counted is saved."""
        self.q.put(None)
        self._th.join()
        try:
            self.csv_f.close()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------


class Button:
    def __init__(self, key, rect):
        self.key, self.rect = key, rect


class App:
    def __init__(self, args):
        self.args = args
        self.intr = Intrinsics(args.intrinsics)
        self.K, self.dist = self.intr.K, self.intr.dist
        self.w, self.h = self.intr.width, self.intr.height
        sw, sh = (int(v) for v in args.screen.lower().split("x"))
        self.sw, self.sh = sw, sh
        self.scale = min((sw - PANEL_W) / self.w, sh / self.h)
        self.vw, self.vh = int(self.w * self.scale), int(self.h * self.scale)
        self.vx = (sw - PANEL_W - self.vw) // 2
        self.vy = (sh - self.vh) // 2
        self.mode = "live"
        self.running = True
        self.show_dots = True
        self.cap = None
        self.cam_idx = args.camera
        self.cam_try_t = 0.0
        self.frame = None
        self.frame_t = 0.0
        self.rx = None
        self.msg, self.msg_until = "", 0.0
        self.quit_armed = 0.0
        self.writer = None
        self.rec = False
        self.next_sample = 0.0
        self.session_root = os.path.join(gpaths.ROOT, args.data_dir)
        self.cal = None
        self.pending_calib = args.calibrate
        self.last_depth_px = None
        self.last_lidar_pts = 0
        self.mouse = (0, 0)
        self.settings_path = gpaths.setting("gimble_settings.json")
        st = {}
        try:
            with open(self.settings_path) as f:
                st = json.load(f)
        except (OSError, ValueError):
            pass
        self.settings = st if isinstance(st, dict) else {}      # everything in the file is kept when one setting is saved
        self.rmin, self.rmax = DEFAULT_RANGE
        try:
            self.rmin, self.rmax = float(self.settings["range_min_m"]), float(self.settings["range_max_m"])
        except (KeyError, TypeError, ValueError):
            pass
        if args.range_min is not None:
            self.rmin = args.range_min
        if args.range_max is not None:
            self.rmax = args.range_max
        if not (0 <= self.rmin < self.rmax):
            self.rmin, self.rmax = DEFAULT_RANGE
        # how samples are taken.  AUTO: one every GAP seconds, each from the last HANG seconds of LiDAR.
        # MANUAL: LiDAR piles up while you hold still; the snap key saves everything piled up since the last sample.
        self.smode = args.mode or (self.settings.get("mode") if self.settings.get("mode") in ("auto", "manual") else "auto")
        self.gap = args.gap if args.gap is not None else number_setting(self.settings.get("gap_s"), 0.05, MAX_GAP_S, 1.0 / max(args.hz, 0.1))
        self.hang = args.hang if args.hang is not None else number_setting(self.settings.get("hang_s"), 0.05, MAX_HANG_S, args.window)
        self.gap = min(max(self.gap, 0.05), MAX_GAP_S)
        self.hang = min(max(self.hang, 0.05), MAX_HANG_S)
        try:
            self.snap_key = fold_key(int(self.settings.get("snap_key", DEFAULT_SNAP_KEY)))
        except (TypeError, ValueError):
            self.snap_key = DEFAULT_SNAP_KEY
        if not (self.snap_key in (9, 13) or 32 <= self.snap_key <= 126) or chr(self.snap_key) in RESERVED_KEYS:
            self.snap_key = DEFAULT_SNAP_KEY
        self.key_capture = False    # True after a tap on SNAP KEY: the next key pressed becomes the snap key
        self.snap_lock_until = 0.0
        self.finishing = []         # (writer, thread) of sessions that are still saving their last samples in the background
        self._kx = -1               # the whole key code of the last key (waitKeyEx), to tell letters from arrow keys
        self._layer, self._mask, self._layer_rev, self._layer_t = None, None, -1, 0.0
        self.pile_rev = 0
        self.pile_clear()
        self.edit = None            # range / timing entry dialog state while open
        self.load_extrinsics()
        self.layout_buttons()
        # Test model (gimble_detect.py) lays out its own buttons and records videos, not samples: for it nothing here changes
        self.sampling = "mode" in self.live_keys
        if not self.sampling:
            self.smode, self.gap, self.hang = "auto", 1.0 / max(args.hz, 0.1), args.window

    # ---- setup ----
    def flash(self, text, secs=3.0):
        self.msg, self.msg_until = text, time.time() + secs
        log(text)

    def load_extrinsics(self):
        path = self.args.extrinsics
        self.calib_note = "NOT CALIBRATED - using default axes"
        ext = Extrinsics(np.array([[-1, 0, 0], [0, -1, 0], [0, 0, 1.0]]), [0.0955, 0.0, 0.0])
        self.ext_json = None
        if os.path.exists(path):
            try:
                with open(path) as f:
                    d = json.load(f)
                ext = Extrinsics.from_json(d)
                self.ext_json = d
                c = d.get("calibration")
                self.calib_note = (f"Calibrated {c['saved'][:10]}, {c['views']} views" if c
                                   else "Alignment saved by hand")
            except (OSError, KeyError, ValueError) as e:
                log(f"couldn't read {path}: {e}")
        Radj = rot_adj(*ext.ang)
        self.R = Radj @ ext.M
        self.t = -Radj @ ext.c

    def start_lidar(self):
        try:
            self.rx = LidarReceiver(self.args.local_ip, self.args.local_port, 0.3, keep_seconds=MAX_HANG_S + 5.0)   # AUTO can hang up to MAX_HANG_S
            self.rx.start()
        except OSError as e:
            self.rx = None
            self.flash(f"LiDAR socket error: {e}", 8)

    def open_cam(self, idx):
        cap = cv2.VideoCapture(idx, cv2.CAP_V4L2)
        if not cap.isOpened():
            return None
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.w)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.h)
        cap.set(cv2.CAP_PROP_FPS, 30)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        ok, fr = cap.read()
        if not ok or fr is None:
            cap.release()
            return None
        if fr.shape[1] != self.w or fr.shape[0] != self.h:
            self.flash(f"Camera gives {fr.shape[1]}x{fr.shape[0]}, calibration is for {self.w}x{self.h}", 8)
        return cap

    def find_cam(self, start=None, skip=None):
        order = [start] if start is not None else list(range(0, 16))
        for idx in order:
            if idx == skip:
                continue
            cap = self.open_cam(idx)
            if cap is not None:
                return cap, idx
        return None, None

    def next_cam(self):
        cur = self.cam_idx if self.cam_idx is not None else -1
        for k in range(1, 17):
            idx = (cur + k) % 16
            if idx == cur:
                continue
            cap = self.open_cam(idx)
            if cap is not None:
                if self.cap is not None:
                    self.cap.release()
                self.cap, self.cam_idx = cap, idx
                self.flash(f"Camera /dev/video{idx}")
                return
        self.flash("No other camera found")

    # ---- buttons ----
    def layout_buttons(self):
        # the live screen has nine buttons in either mode: AUTO has SNAP and GAP/HANG where MANUAL has SNAP KEY and CLEAR
        self.live_auto_keys = ["rec", "mode", "snap", "timing", "dots", "range", "calib", "cam", "quit"]
        self.live_manual_keys = ["rec", "mode", "snapkey", "clear", "dots", "range", "calib", "cam", "quit"]
        self.calib_keys = ["capture", "undo", "auto", "dots", "save", "back"]
        self.sync_keys()
        self.rects = {}
        x0 = self.sw - PANEL_W

        def column(n):
            bh = min(BTN_H + 8, self.sh // n)
            return [(x0 + 5, i * bh + 4, self.sw - 5, i * bh + 4 + bh - 8) for i in range(n)]
        self.btn_rects = column(len(self.live_auto_keys))
        self.calib_rects = column(7)                      # the calibration screen keeps its own button size

    def sync_keys(self):
        """The live screen's buttons: AUTO has SNAP and GAP/HANG, MANUAL has SNAP KEY and CLEAR."""
        self.live_keys = self.live_manual_keys if self.smode == "manual" else self.live_auto_keys

    def keys(self):
        return self.live_keys if self.mode == "live" else self.calib_keys

    def button_rects(self):
        calib = getattr(self, "calib_rects", None)          # Test model (gimble_detect.py) has one set of buttons for both screens
        return calib if (self.mode != "live" and calib is not None) else self.btn_rects

    def label_for(self, key):
        c = self.cal
        if key == "rec":
            return ("STOP", BTN_RED) if self.rec else ("REC", BTN_BG)
        if key == "snap":
            return "SNAP", BTN_BG
        if key == "mode":
            return [("MODE", 0.38, SUB), ("MANUAL" if self.smode == "manual" else "AUTO", 0.55, TXT)], BTN_BG
        if key == "timing":
            open_now = self.edit is not None and self.edit["kind"] == "timing"
            return [(f"GAP {fmt_s(self.gap)} s", 0.46, TXT), (f"HANG {fmt_s(self.hang)} s", 0.46, TXT)], (BTN_WARN if open_now else BTN_BG)
        if key == "snapkey":
            if self.key_capture:
                return [("SNAP KEY", 0.5, TXT), ("press a key", 0.4, (180, 255, 255))], BTN_WARN
            return [("SNAP KEY", 0.5, TXT), (key_name(self.snap_key), 0.5, (226, 242, 226))], BTN_ON
        if key == "clear":
            return [("CLEAR", 0.5, TXT), ("key: C", 0.38, SUB)], BTN_BG
        if key == "dots":
            return ("DOTS on", BTN_ON) if self.show_dots else ("DOTS off", BTN_BG)
        if key == "range":
            return f"{self.rmin:g}-{self.rmax:g} m", BTN_BG
        if key == "calib":
            return "CALIBRATE", BTN_BG
        if key == "cam":
            return f"CAM {self.cam_idx if self.cam_idx is not None else '?'}", BTN_BG
        if key == "quit":
            return ("TAP AGAIN", BTN_WARN) if time.time() < self.quit_armed else ("QUIT", BTN_BG)
        if key == "capture":
            busy = c is not None and c.cap_state is not None
            return ("CAPTURING" if busy else "CAPTURE"), (BTN_WARN if busy else BTN_ON)
        if key == "undo":
            return "UNDO", BTN_BG
        if key == "auto":
            return ("AUTO on", BTN_ON) if (c and c.auto) else ("AUTO off", BTN_BG)
        if key == "save":
            ok = c is not None and c.est is not None
            return "SAVE", (BTN_ON if ok else BTN_BG)
        if key == "back":
            return "BACK", BTN_BG
        return key, BTN_BG

    def press(self, key):
        c = self.cal
        if key != "snapkey":
            self.key_capture = False
        if key == "rec":
            self.stop_rec() if self.rec else self.start_rec()
        elif key == "snap":
            self.snap()
        elif key == "mode":
            self.toggle_mode()
        elif key == "timing":
            self.open_timing_dialog()
        elif key == "snapkey":
            self.key_capture = not self.key_capture          # the screen says "Press the key you want for SNAP" while it waits
            if not self.key_capture:
                self.flash("Snap key unchanged", 2)
        elif key == "clear":
            self.pile_clear()
            self.flash("Cleared - hold still and the dots pile up again", 2)
        elif key == "dots":
            self.show_dots = not self.show_dots
            if c:
                c.show_dots = self.show_dots
        elif key == "range":
            self.open_range_dialog()
        elif key == "calib":
            self.enter_calib()
        elif key == "cam":
            self.next_cam()
        elif key == "quit":
            if time.time() < self.quit_armed:
                self.running = False
            else:
                self.quit_armed = time.time() + 3
        elif key == "capture":
            c.start_capture()
        elif key == "undo":
            c.undo()
        elif key == "auto":
            c.auto = not c.auto
        elif key == "save":
            c.save_extrinsics()
        elif key == "back":
            self.exit_calib()

    def on_mouse(self, event, x, y, flags, _):
        self.mouse = (x, y)
        if event != cv2.EVENT_LBUTTONDOWN:
            return
        if self.edit is not None:
            for i, (x0, y0, x1, y1) in enumerate(self.edit["rects"]):
                if x0 <= x <= x1 and y0 <= y <= y1:
                    self.edit["sel"], self.edit["fresh"] = i, True
            return
        for key, (x0, y0, x1, y1) in zip(self.keys(), self.button_rects()):
            if x0 <= x <= x1 and y0 <= y <= y1:
                self.press(key)
                return

    def capture_snap_key(self, k):
        """The key pressed right after a tap on SNAP KEY becomes the snap key."""
        if k == 27:
            self.key_capture = False
            self.flash("Snap key unchanged", 2)
            return
        k = fold_key(k)
        special = self._kx >= 0 and (self._kx & 0xFFFF) > 255        # an arrow key, F1 ...: its low byte looks like a letter
        if special or not (k in (9, 13) or 32 <= k <= 126):
            self.flash("That key cannot be used - try another (Esc cancels)", 3)
            return
        if chr(k) in RESERVED_KEYS:
            self.flash(f"{key_name(k)} is already used on this screen - try another", 3)
            return
        self.snap_key, self.key_capture = k, False
        self.save_settings()
        self.flash(f"Snap key is now {key_name(k)}", 3)

    def on_key(self, k):
        if k in (255, 0xFF) or k < 0:
            return
        ch = chr(k) if 0 < k < 128 else ""
        if self.edit is not None:
            self.edit_key(k, ch)
            return
        if self.mode == "live" and self.key_capture:
            self.capture_snap_key(k)
            return
        if self.mode == "live" and self.smode == "manual" and fold_key(k) == self.snap_key:
            self.manual_snap()
            return
        if self.mode == "live":
            m = {"r": "rec", "a": "mode", "d": "dots", "m": "range", "q": "quit"}
            m.update({"c": "clear"} if self.smode == "manual" else {"s": "snap", "t": "timing", "c": "calib"})
        else:
            m = {" ": "capture", "u": "undo", "a": "auto", "d": "dots", "s": "save", "q": "back"}
        if k == 27:
            self.press("quit" if self.mode == "live" else "back")
        elif ch in m:
            if ch == "q" and self.mode == "live":
                self.running = False
            else:
                self.press(m[ch])

    # ---- range entry ----
    def open_range_dialog(self):
        self.edit = dict(kind="range", vals=[f"{self.rmin:g}", f"{self.rmax:g}"], sel=0, fresh=True, rects=[(0, 0, 0, 0)] * 2)

    def open_timing_dialog(self):
        self.edit = dict(kind="timing", vals=[fmt_s(self.gap), fmt_s(self.hang)], sel=0, fresh=True, rects=[(0, 0, 0, 0)] * 2)

    def save_settings(self):
        """Writes the settings file; whatever else is in it stays."""
        self.settings.update(range_min_m=self.rmin, range_max_m=self.rmax, mode=self.smode,
                             gap_s=round(self.gap, 3), hang_s=round(self.hang, 3), snap_key=self.snap_key)
        try:
            with open(self.settings_path, "w") as f:
                json.dump(self.settings, f)
        except OSError:
            pass

    def apply_range(self, e):
        try:
            lo, hi = float(e["vals"][0]), float(e["vals"][1])
        except ValueError:
            self.flash("Type numbers in metres, e.g. 0.2 and 15", 3)
            return
        if not (0 <= lo < hi <= 200):
            self.flash("Need 0 <= min < max <= 200 m", 3)
            return
        self.rmin, self.rmax = lo, hi
        self.save_settings()
        self.pile_rebuild()                        # what has piled up is cut to the new range
        self._layer = None
        self.edit = None
        self.flash(f"Dot range set to {lo:g} - {hi:g} m", 3)

    def apply_timing(self, e):
        try:
            gap, hang = float(e["vals"][0]), float(e["vals"][1])
        except ValueError:
            self.flash("Type numbers in seconds, e.g. 5 and 1", 3)
            return
        if not (0.05 <= gap <= MAX_GAP_S):
            self.flash(f"Gap: 0.05 to {MAX_GAP_S:g} s", 3)
            return
        if not (0.05 <= hang <= MAX_HANG_S):
            self.flash(f"Hang: 0.05 to {MAX_HANG_S:g} s", 3)
            return
        self.gap, self.hang = gap, hang
        self.next_sample = min(self.next_sample, time.time() + gap)      # a shorter gap takes effect now, not after the old one runs out
        self.save_settings()
        self.note_sampling()
        self.edit = None
        self.flash(f"AUTO: a sample every {fmt_s(gap)} s from the last {fmt_s(hang)} s of LiDAR", 4)

    def edit_key(self, k, ch):
        e = self.edit
        if k == 27:
            self.edit = None
        elif k in (13, 10):
            self.apply_timing(e) if e["kind"] == "timing" else self.apply_range(e)
        elif k == 9:
            e["sel"], e["fresh"] = 1 - e["sel"], True
        elif k in (8, 127):
            e["vals"][e["sel"]] = "" if e["fresh"] else e["vals"][e["sel"]][:-1]
            e["fresh"] = False
        elif ch and (ch.isdigit() or ch == "."):
            e["vals"][e["sel"]] = (ch if e["fresh"] else e["vals"][e["sel"]] + ch)[:8]
            e["fresh"] = False

    def draw_edit_dialog(self, canvas):
        e = self.edit
        if e["kind"] == "timing":
            title, names, unit, (bw, bh) = "Timing", ("Gap", "Hang"), "s", (340, 176)
        else:
            title, names, unit, (bw, bh) = "Dot range (metres)", ("Min", "Max"), "m", (330, 170)
        x0 = max((self.sw - PANEL_W - bw) // 2, 4)
        y0 = max((self.sh - bh) // 2, 4)
        cv2.rectangle(canvas, (x0, y0), (x0 + bw, y0 + bh), (40, 40, 40), -1)
        cv2.rectangle(canvas, (x0, y0), (x0 + bw, y0 + bh), (200, 200, 200), 1)
        shadow_text(canvas, title, (x0 + 14, y0 + 26), 0.65)
        for i, name in enumerate(names):
            yy = y0 + 45 + i * 38
            shadow_text(canvas, name, (x0 + 14, yy + 22), 0.6)
            r = (x0 + 70, yy, x0 + 200, yy + 30)
            e["rects"][i] = r
            cv2.rectangle(canvas, r[:2], r[2:], (255, 255, 255) if e["sel"] == i else (120, 120, 120), 2 if e["sel"] == i else 1)
            txt = e["vals"][i] + ("|" if e["sel"] == i and int(time.time() * 2) % 2 == 0 else "")
            shadow_text(canvas, txt, (r[0] + 8, r[1] + 22), 0.6, (0, 255, 255))
            shadow_text(canvas, unit, (r[2] + 8, r[1] + 22), 0.55)
        shadow_text(canvas, "Tab: switch   Enter: apply   Esc: cancel", (x0 + 14, y0 + bh - 14), 0.45, (200, 200, 200))

    # ---- calibration mode ----
    def enter_calib(self):
        if self.rec:
            self.stop_rec()
        import calibrate_lidar_camera as cc
        cargs = cc.build_parser().parse_args([])
        cargs.intrinsics, cargs.layout, cargs.extrinsics = self.args.intrinsics, self.args.layout, self.args.extrinsics
        cargs.data_dir = gpaths.CALIBRATION
        cargs.scale = self.scale
        try:
            self.cal = cc.Calibrator(cargs, hardware=False)
        except Exception as e:  # noqa: BLE001
            self.flash(f"Calibrator error: {e}", 8)
            return
        self.cal.receiver = self.rx
        self.cal.scale = self.scale
        self.cal.show_dots = self.show_dots
        self.mode = "calib"
        self.flash("Face the wall squares from ~1 m, all 4 in view", 6)

    def exit_calib(self):
        self.cal = None
        self.mode = "live"
        self.load_extrinsics()
        self.pile_clear()                          # a new calibration: what piled up before no longer lines up
        self.flash("Back to live view (calibration reloaded)")

    # ---- dataset ----
    def meta(self):
        return dict(created=datetime.datetime.now().isoformat(timespec="seconds"),
                    image_size=[self.w, self.h], camera_matrix=self.K.tolist(),
                    distortion=self.dist.tolist(),
                    R_camera_from_lidar=self.R.tolist(), t_camera_from_lidar_m=self.t.tolist(),
                    calibration_note=self.calib_note,
                    extrinsics_file=self.ext_json,
                    depth_png="uint16 millimetres, z-depth along optical axis in the raw image pixel grid, 0=no data",
                    lidar_window_s=self.hang if self.smode == "auto" else "MANUAL: everything that piled up since the last sample",
                    sample_rate_hz=round(1.0 / self.gap, 4) if self.smode == "auto" else None,
                    sampling=self.sampling_entry(1),
                    sampling_history=[self.sampling_entry(1)],
                    lidar_frame="Unitree L2, metres; p_cam = R @ p_lidar + t",
                    camera_lag_s=self.args.cam_lag,
                    depth_range_m=[self.rmin, self.rmax])

    def sampling_entry(self, from_sample):
        """How samples are taken from sample number from_sample on (written to meta.json)."""
        if self.smode == "manual":
            return dict(from_sample=from_sample, mode="manual",
                        note="each sample holds all LiDAR points that piled up since the previous sample (or since REC / CLEAR), nearest return per pixel")
        return dict(from_sample=from_sample, mode="auto", gap_s=round(self.gap, 3), hang_s=round(self.hang, 3))

    def note_sampling(self):
        if self.writer is not None:
            self.writer.note_sampling(self.sampling_entry(self.writer.count + 1))

    def ensure_session(self):
        if self.writer is None:
            os.makedirs(self.session_root, exist_ok=True)
            self.writer = SessionWriter(self.session_root, self.meta(), not self.args.no_points)
            log(f"Session {self.writer.dir}")
        return self.writer

    def start_rec(self):
        if self.rx is None or not self.rx.alive():
            self.flash("No LiDAR data - not recording", 5)
            return
        self.close_session()
        self.ensure_session()
        self.rec = True
        self.next_sample = 0.0
        self.pile_clear()                          # MANUAL: the hang starts now
        if self.smode == "manual":
            self.flash(f"Recording (MANUAL): hold still, then press {key_name(self.snap_key)} to save", 5)
        else:
            self.flash("Recording")

    def stop_rec(self):
        self.rec = False
        n = self.writer.count if self.writer else 0
        self.close_session()
        self.flash(f"Stopped: saving {n} samples..." if n else "Stopped: no samples were taken", 4)

    def close_session(self):
        """Ends the session.  The last samples may still be waiting to be written, so that happens in the background (poll_finishing
        says when it is done); a program that is closed waits for it."""
        wr, self.writer = self.writer, None
        if wr is None:
            return
        th = threading.Thread(target=self._finish_writer, args=(wr,), daemon=False)
        self.finishing.append((wr, th))
        th.start()

    def _finish_writer(self, wr):
        wr.close()
        log(f"Session {wr.dir}: {wr.written} of {wr.count} samples saved" + (f", {wr.failed} could not be written" if wr.failed else ""))

    def poll_finishing(self):
        for item in list(self.finishing):
            wr, th = item
            if not th.is_alive():
                self.finishing.remove(item)
                self.flash(f"Saved {wr.written} samples to {os.path.basename(wr.dir)}"
                           + (f" ({wr.failed} could not be written)" if wr.failed else ""), 5)

    def snap(self):
        if self.rx is None or self.frame is None:
            return
        self.take_sample(self.frame, self.frame_t)
        self.flash(f"Snapshot saved ({self.writer.count} in session)", 2)

    def project_pts(self, pts):
        """LiDAR points -> (u, v, z): pixel columns, rows and depth (m) of the points inside the picture and inside the dot range."""
        if not len(pts):
            return np.empty(0, int), np.empty(0, int), np.empty(0)
        pc = pts[:, :3] @ self.R.T + self.t
        u, v, z = project(pc, self.K, self.dist, self.w, self.h, zmin=0.02)
        keep = (z >= self.rmin) & (z <= self.rmax)
        u, v, z = u[keep], v[keep], z[keep]
        ui = np.clip(np.round(u).astype(int), 0, self.w - 1)
        vi = np.clip(np.round(v).astype(int), 0, self.h - 1)
        return ui, vi, z

    def depth_map(self, pts):
        """LiDAR points -> uint16 mm depth image in the raw camera pixel grid (nearest return wins)."""
        depth = np.zeros((self.h, self.w), np.uint16)
        n = 0
        ui, vi, z = self.project_pts(pts)
        if len(ui):
            order = np.argsort(-z)                       # far first, near overwrites
            depth[vi[order], ui[order]] = np.clip(z[order] * 1000, 1, 65535).astype(np.uint16)
            n = int((depth > 0).sum())
        return depth, n

    def take_sample(self, frame, t_img):
        """AUTO (and the SNAP button): one sample from the last HANG seconds of LiDAR."""
        pts = self.rx.snapshot(window=self.hang, t_end=t_img - self.args.cam_lag)
        depth, n = self.depth_map(pts)
        self.submit_sample(frame, t_img, pts, depth, n)

    def submit_sample(self, frame, t_img, pts, depth, n, block=False):
        """Gives one finished sample to the writer.  False when the writer could not take it."""
        g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        sharp = float(cv2.Laplacian(g, cv2.CV_64F).var())
        self.last_depth_px = n
        self.last_lidar_pts = len(pts)
        if n == 0:
            self.flash("WARNING: sample has NO depth (LiDAR points: %d) - check LiDAR / calibration" % len(pts), 4)
        wr = self.ensure_session()
        wr.rng = (self.rmin, self.rmax)
        return wr.add(t_img, frame.copy(), depth, pts, n, sharp, block=block)

    # ---- MANUAL: the pile ----
    def pile_clear(self):
        """Starts a new pile: nothing in it, the hang counts from now."""
        self.pile_chunks = []                        # (time, float32 points): the raw points of the sample
        self.pile_depth = np.zeros((self.h, self.w), np.uint16)   # nearest return per pixel, millimetres: the sample's depth map
        self.pile_points = 0                         # points inside the picture and the dot range
        self.pile_t = time.time()                    # only packets that arrive after this are added
        self.pile_t0 = self.pile_t                   # when the hang started
        self.pile_full = False
        self.pile_rev += 1
        self._layer = None

    def pile_add(self, ui, vi, z):
        zmm = np.clip(z * 1000, 1, 65535).astype(np.uint16)
        idx = vi * self.w + ui
        order = np.argsort(zmm, kind="stable")       # near first ...
        idx, zmm = idx[order], zmm[order]
        first = np.unique(idx, return_index=True)[1]  # ... so the first of every pixel is its nearest point
        idx, zmm = idx[first], zmm[first]
        flat = self.pile_depth.reshape(-1)
        prev = flat[idx]
        flat[idx] = np.where((prev == 0) | (zmm < prev), zmm, prev)   # a nearer return replaces a farther one, never the other way
        self.pile_rev += 1

    def pile_rebuild(self):
        """Projects everything piled up again (the dot range or the calibration changed)."""
        self.pile_depth[:] = 0
        self.pile_points = 0
        if self.pile_chunks:
            ui, vi, z = self.project_pts(np.concatenate([a for _t, a in self.pile_chunks]))
            self.pile_points = len(ui)
            if len(ui):
                self.pile_add(ui, vi, z)
        self.pile_rev += 1

    def update_pile(self):
        """Takes in the LiDAR packets that arrived since the last call (MANUAL mode)."""
        if self.rx is None:
            return
        chunks = self.rx.chunks_after(self.pile_t)
        if not chunks:
            return
        self.pile_t = chunks[-1][0]
        if time.time() - self.pile_t0 > MANUAL_MAX_S:
            if not self.pile_full:
                self.pile_full = True
                self.flash(f"The pile holds {MANUAL_MAX_S:g} s at most - save it or CLEAR", 6)
            return
        arrays = [np.asarray(a, np.float32) for _t, a in chunks]
        self.pile_chunks.extend((t, a) for (t, _a), a in zip(chunks, arrays))
        ui, vi, z = self.project_pts(np.concatenate(arrays))
        self.pile_points += len(ui)
        if len(ui):
            self.pile_add(ui, vi, z)

    def pile_fill(self):
        """The share of the picture that has a LiDAR dot (0 to 1)."""
        return float(np.count_nonzero(self.pile_depth)) / float(self.w * self.h)

    def manual_snap(self):
        """The snap key: saves one sample holding everything that piled up since the last sample, then starts a new pile."""
        now = time.time()
        if now < self.snap_lock_until:
            return
        if not self.rec or self.writer is None:
            self.flash(f"Press REC first, then {key_name(self.snap_key)} saves a sample", 3)
            return
        if self.frame is None or self.rx is None:
            self.flash("No camera picture yet", 3)
            return
        self.update_pile()
        n = int(np.count_nonzero(self.pile_depth))
        if n == 0:
            self.flash("Nothing has piled up yet - no LiDAR dots in the picture", 3)
            return
        pts = np.concatenate([a for _t, a in self.pile_chunks])
        hang, fill = now - self.pile_t0, n / float(self.w * self.h)
        if not self.submit_sample(self.frame, self.frame_t, pts, self.pile_depth.copy(), n, block=True):
            self.flash("The drive is too slow - this sample was NOT saved (the pile is kept)", 6)
            return
        self.snap_lock_until = now + SNAP_LOCK_S
        self.flash(f"Sample {self.writer.count} saved: hang {hang:.1f} s, fill {fill * 100:.1f} %", 4)
        self.pile_clear()
        self.check_disk()

    def check_disk(self):
        if self.writer is None:
            return
        try:
            free = shutil.disk_usage(self.writer.dir).free
        except OSError:
            return
        if free < 300 * 1024 * 1024:
            self.stop_rec()
            self.flash("Drive nearly full - recording stopped", 8)

    def toggle_mode(self):
        self.smode = "manual" if self.smode == "auto" else "auto"
        self.sync_keys()
        self.key_capture = False
        self.pile_clear()                            # MANUAL starts piling up now; leaving it lets go of the pile
        self.next_sample = 0.0
        self.save_settings()
        self.note_sampling()
        if self.smode == "manual":
            self.flash(f"MANUAL: hold still, then press {key_name(self.snap_key)} to save", 4)
        else:
            self.flash(f"AUTO: a sample every {fmt_s(self.gap)} s from the last {fmt_s(self.hang)} s of LiDAR", 4)

    # ---- drawing ----
    def draw_panel(self, canvas):
        for key, (x0, y0, x1, y1) in zip(self.keys(), self.button_rects()):
            label, col = self.label_for(key)
            cv2.rectangle(canvas, (x0, y0), (x1, y1), col, -1)
            cv2.rectangle(canvas, (x0, y0), (x1, y1), (150, 150, 150), 1)
            lines = [(label, 0.5, TXT)] if isinstance(label, str) else label       # a button label is one line or a list of (text, size, colour)
            sizes = [cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, sc, 1)[0] for t, sc, _c in lines]
            gap = 8
            y = y0 + ((y1 - y0) - (sum(th for _tw, th in sizes) + gap * (len(lines) - 1))) // 2
            for (t, sc, c), (tw, th) in zip(lines, sizes):
                y += th
                cv2.putText(canvas, t, (x0 + (x1 - x0 - tw) // 2, y), cv2.FONT_HERSHEY_SIMPLEX, sc, c, 1, cv2.LINE_AA)
                y += gap

    def draw_pile(self, img):
        """MANUAL: the dots of everything piled up so far.  Drawn a few times a second, not on every picture: with a lot piled up
        that would be slow, and the picture in between is the same dots."""
        now = time.time()
        if self._layer is None or (self._layer_rev != self.pile_rev and now - self._layer_t >= 0.2):
            layer = np.zeros_like(img)
            vi, ui = np.nonzero(self.pile_depth)
            if len(vi):
                z = self.pile_depth[vi, ui] / 1000.0
                draw_dots(layer, ui * self.scale, vi * self.scale, z, self.rmin, self.rmax, 1 if self.scale < 1.2 else 2)
            self._layer, self._mask = layer, layer.any(axis=2)
            self._layer_rev, self._layer_t = self.pile_rev, now
        if self._mask.shape == img.shape[:2]:
            img[self._mask] = self._layer[self._mask]
        return self.pile_points

    def draw_pile_readout(self, img, y):
        """MANUAL: how long it has hung, how many points, how much of the picture is filled; returns the next free line."""
        fill = self.pile_fill()
        hang = min(time.time() - self.pile_t0, MANUAL_MAX_S)
        shadow_text(img, f"HANG {hang:.1f} s   {self.pile_points} points   fill {fill * 100:.1f} %", (8, y), 0.5, TXT)
        y += 10
        x0, x1 = 8, 248
        cv2.rectangle(img, (x0, y), (x1, y + 8), (58, 58, 58), -1)
        cv2.rectangle(img, (x0, y), (x0 + int((x1 - x0) * min(fill, 1.0)), y + 8), (52, 177, 242), -1)
        cv2.rectangle(img, (x0, y), (x1, y + 8), (150, 150, 150), 1)
        shadow_text(img, "100 %", (x1 + 6, y + 9), 0.38, (220, 220, 220))
        y += 26
        if self.key_capture:
            hint = "Press the key you want for SNAP.  Esc cancels."
        elif self.rec:
            hint = f"Hold still, then press {key_name(self.snap_key)} to save. C starts over."
        else:
            hint = f"Press REC to start. Then hold still and press {key_name(self.snap_key)} to save."
        shadow_text(img, hint, (8, y), 0.42, (220, 220, 220))
        return y + 18

    def video_live(self, frame):
        img = cv2.resize(frame, (self.vw, self.vh), interpolation=cv2.INTER_LINEAR)
        manual = self.smode == "manual"
        if manual:
            self.update_pile()
        n = 0
        if self.show_dots and self.rx is not None:
            if manual:
                n = self.draw_pile(img)
            else:
                pts = self.rx.snapshot(window=min(self.hang, PREVIEW_MAX_S))
                if len(pts):
                    u, v, d = project(pts[:, :3] @ self.R.T + self.t, self.K, self.dist, self.w, self.h, zmin=0.02)
                    keep = (d >= self.rmin) & (d <= self.rmax)
                    n = draw_dots(img, u[keep] * self.scale, v[keep] * self.scale, d[keep],
                                  self.rmin, self.rmax, 1 if self.scale < 1.2 else 2)
            shadow_text(img, f"dots {n}   range {self.rmin:g}-{self.rmax:g} m   (M to change)",
                        (self.vw - 300, self.vh - 10), 0.42, (220, 220, 220))
        y = 20
        if self.rec and self.writer:
            el = time.time() - self.writer.t0
            cv2.circle(img, (16, 16), 7, (0, 0, 255), -1)
            shadow_text(img, f"REC {int(el // 60):02d}:{int(el % 60):02d}  {self.writer.count} samples"
                             + (f"  (dropped {self.writer.dropped})" if self.writer.dropped else "")
                             + (f"  depth px {self.last_depth_px}" if self.last_depth_px is not None and not manual else ""),
                        (30, 21), 0.55, (120, 120, 255))
            y += 20
            if not manual:
                shadow_text(img, f"AUTO: gap {fmt_s(self.gap)} s, hang {fmt_s(self.hang)} s", (8, y), 0.42, (220, 220, 220))
                y += 18
        if manual:
            y = self.draw_pile_readout(img, y + (6 if self.rec else 4))
        if self.finishing:
            left = sum(wr.pending() for wr, th in self.finishing)
            shadow_text(img, f"Saving the last samples to the drive ({left} left) - do not unplug it", (8, y), 0.45, (0, 255, 255))
            y += 18
        if self.rx is None or not self.rx.alive():
            shadow_text(img, "NO LIDAR DATA - check cable / power / eth0 = 192.168.1.2", (8, y), 0.45,
                        (0, 165, 255))
            y += 18
        shadow_text(img, f"{self.calib_note}", (8, self.vh - 10), 0.45, (0, 255, 0) if "Calibrated" in self.calib_note else (0, 165, 255))
        if time.time() < self.msg_until:
            shadow_text(img, self.msg, (8, y), 0.5, (0, 255, 255))
        return img

    def video_calib(self, frame):
        c = self.cal
        c.process_frame(frame)
        img = c.render(frame)
        img = img[:self.vh, :self.vw]
        n = len(c.views)
        line = f"views {n} (need {c.args.min_views}+)"
        cov = c.coverage()
        if cov:
            line += f" | span yaw {cov[0]:.0f} pitch {cov[1]:.0f} deg, dist {cov[2]:.2f} m"
        bar = np.zeros((44, img.shape[1], 3), np.uint8)
        shadow_text(bar, line, (6, 16), 0.42)
        if c.est is not None:
            e = c.est
            good = e["chi2_red"] < 3 and max(e["sigma_rot_deg"]) < 0.6 and max(e["sigma_t_mm"]) < 25
            shadow_text(bar, f"+/-{max(e['sigma_rot_deg']):.1f} deg, +/-{max(e['sigma_t_mm']):.0f} mm  "
                             + ("GOOD - tap SAVE" if good else "keep capturing"), (6, 36), 0.45,
                        (0, 255, 0) if good else (0, 200, 255))
        else:
            shadow_text(bar, "Tilt / turn the rig 10-20 deg between captures", (6, 36), 0.42, (200, 200, 200))
        img[-44:, :] = bar
        return img

    def compose(self, frame):
        canvas = np.full((self.sh, self.sw, 3), 30, np.uint8)
        if frame is None:
            shadow_text(canvas, "Waiting for camera...", (20, self.sh // 2), 0.8)
            shadow_text(canvas, "Plug in the USB camera, or tap CAM", (20, self.sh // 2 + 30), 0.6, (0, 165, 255))
        else:
            img = self.video_calib(frame) if self.mode == "calib" else self.video_live(frame)
            canvas[self.vy:self.vy + img.shape[0], self.vx:self.vx + img.shape[1]] = img
        self.draw_panel(canvas)
        if self.edit is not None:
            self.draw_edit_dialog(canvas)
        return canvas

    # ---- main loop ----
    def run(self):
        self.start_lidar()
        win = "Gimble"
        cv2.namedWindow(win, cv2.WINDOW_NORMAL)
        if not self.args.windowed:
            cv2.setWindowProperty(win, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
        else:
            cv2.resizeWindow(win, self.sw, self.sh)
        cv2.setMouseCallback(win, self.on_mouse)
        waitkey = getattr(cv2, "waitKeyEx", cv2.waitKey)       # the whole key code: an arrow key is not a letter
        log(f"Started. screen {self.sw}x{self.sh}, video scale {self.scale:.2f}, {self.calib_note}")
        try:
            while self.running:
                if self.cap is None:
                    if time.time() - self.cam_try_t > 2.0:
                        self.cam_try_t = time.time()
                        self.cap, self.cam_idx = self.find_cam(self.args.camera)
                        if self.cap is not None:
                            log(f"Camera /dev/video{self.cam_idx}")
                else:
                    ok, fr = self.cap.read()
                    if ok:
                        self.frame, self.frame_t = fr, time.time()
                    else:
                        self.cap.release()
                        self.cap, self.frame = None, None
                        self.flash("Camera lost - reconnecting", 4)
                if self.pending_calib and self.frame is not None:
                    self.pending_calib = False
                    self.enter_calib()
                if self.frame is not None and self.mode == "live" and self.rec and self.writer is not None and self.smode == "auto":
                    if time.time() >= self.next_sample and self.rx is not None:
                        self.next_sample = time.time() + self.gap
                        self.take_sample(self.frame, self.frame_t)
                        self.check_disk()
                self.poll_finishing()
                cv2.imshow(win, self.compose(self.frame))
                self._kx = waitkey(1)
                self.on_key(self._kx & 0xFF)
                if not self.args.windowed:
                    pass
                elif cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
                    break
        finally:
            self.close_session()
            if self.rx is not None:
                self.rx.stop()
            if self.cap is not None:
                self.cap.release()
            cv2.destroyAllWindows()
            left = sum(wr.pending() for wr, th in self.finishing if th.is_alive())
            if left:
                log(f"Waiting for the last {left} samples to be written to the drive...")
            for _wr, th in self.finishing:           # the samples that were counted are on the drive before the program ends
                th.join()
            log("Stopped.")


def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--screen", default="800x480", help="Screen size WxH (default 800x480, the official 7in touchscreen)")
    ap.add_argument("--windowed", action="store_true", help="Normal window instead of fullscreen")
    ap.add_argument("--camera", type=int, default=None, help="/dev/videoN to use (default: auto-detect)")
    ap.add_argument("--calibrate", action="store_true", help="Open straight into the calibration screen")
    ap.add_argument("--hz", type=float, default=3.0, help="Dataset samples per second while recording (the first GAP; GAP is then remembered)")
    ap.add_argument("--window", type=float, default=0.2, help="Seconds of LiDAR accumulated per sample/frame (the first HANG; HANG is then remembered)")
    ap.add_argument("--mode", choices=["auto", "manual"], default=None, help="Start in AUTO or MANUAL (default: the one used last)")
    ap.add_argument("--gap", type=float, default=None, help="AUTO: seconds between samples (default: the one used last)")
    ap.add_argument("--hang", type=float, default=None, help="AUTO: seconds of LiDAR in each sample (default: the one used last)")
    ap.add_argument("--cam-lag", type=float, default=0.0, help="Camera delay to compensate (s)")
    ap.add_argument("--no-points", action="store_true", help="Don't save raw LiDAR points (depth maps only)")
    ap.add_argument("--range-min", type=float, default=None, help="Nearest LiDAR distance to show/record, metres")
    ap.add_argument("--range-max", type=float, default=None, help="Farthest LiDAR distance to show/record, metres")
    ap.add_argument("--data-dir", default="dataset")
    ap.add_argument("--intrinsics", default=gpaths.setting("camera_intrinsics.json"))
    ap.add_argument("--extrinsics", default=gpaths.setting("lidar_camera_extrinsics.json"))
    ap.add_argument("--layout", default=gpaths.setting("target_layout.json"))
    ap.add_argument("--local-ip", default="0.0.0.0")
    ap.add_argument("--local-port", type=int, default=6201)
    return ap


def main():
    args = build_parser().parse_args()
    try:
        App(args).run()
    except Exception:  # noqa: BLE001
        import traceback
        log("CRASH:\n" + traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
