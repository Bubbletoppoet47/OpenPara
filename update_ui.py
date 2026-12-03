"""
update_ui.py - the Help menu entries and the dialogs of the updater (the logic is in updater.py).
"""
import json
import os
import subprocess
import sys
import tempfile
import time

from PyQt6.QtCore import QObject, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QApplication, QMessageBox, QProgressDialog

import channel
import paths
import channel
import updater
import version


def _state_path():
    return os.path.join(paths.user_dir(), "update_state.json")


def load_state():
    try:
        with open(_state_path(), "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_state(st):
    try:
        with open(_state_path(), "w", encoding="utf-8") as fh:
            json.dump(st, fh)
    except OSError:
        pass


class CheckThread(QThread):
    got = pyqtSignal(object)

    def __init__(self, parent=None, cache=None):
        super().__init__(parent)
        self.cache = cache

    def run(self):
        self.got.emit(updater.fetch_latest(cache=self.cache))


class DownloadThread(QThread):
    progress = pyqtSignal(int, int)
    done = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, asset, dest, parent=None):
        super().__init__(parent)
        self.asset, self.dest, self.cancel = asset, dest, False

    def run(self):
        try:
            updater.download(self.asset, self.dest, progress=lambda d, t: (self.progress.emit(d, t), not self.cancel)[1])
            self.done.emit(self.dest)
        except InterruptedError:
            self.failed.emit("")
        except Exception as ex:
            self.failed.emit(str(ex))


class UpdateController(QObject):
    """Owned by the main window: check_later() at start-up, check_now() from Help, and in the Playground the watch (Help > Watch for new builds):
    the same check every WATCH_MS, which opens the usual "Update available" window when a newer build is out."""

    WATCH_MS = 5 * 60 * 1000

    def __init__(self, shell):
        super().__init__(shell)
        self.shell = shell
        self.thread = None
        self.dl = None
        self.manual = False
        self.watching = False                       # True while the check on its way was started by the watch
        self.watched_offer = False                  # True while the "Update available" window on screen was opened by the watch
        self.etag_cache = {}                        # for the conditional requests of the checks
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.watch_tick)
        self.apply_watch()

    # ---- settings
    def auto_enabled(self):
        if os.environ.get("OPARA_NO_UPDATE") == "1":                      # the playground: a source copy never updates itself
            return False
        return load_state().get("auto", True)

    def set_auto(self, on):
        st = load_state()
        st["auto"] = bool(on)
        save_state(st)

    # ---- the watch (Playground only)
    def watch_available(self):
        """The watch exists in the Playground, in a copy that can be updated (a source copy, OPARA_NO_UPDATE=1, never updates itself)."""
        return channel.is_playground() and os.environ.get("OPARA_NO_UPDATE") != "1"

    def watch_enabled(self):
        return self.watch_available() and bool(load_state().get("watch", False))

    def set_watch(self, on):
        st = load_state()
        st["watch"] = bool(on)
        st.pop("watch_later", None)                   # switching it on asks again about a build that was put off
        save_state(st)
        self.apply_watch()
        if on and self.watch_available():
            self.watch_tick(force=True)               # look right away

    def apply_watch(self):
        if self.watch_enabled():
            self.timer.start(self.WATCH_MS)
        else:
            self.timer.stop()

    def in_the_way(self):
        """True while a question would be a nuisance: a window that must be answered, the program busy, or a 3D FEA solve / mesh running."""
        if QApplication.activeModalWidget() is not None:
            return True
        if getattr(self.shell, "_busy_depth", 0) > 0:
            return True
        try:
            tabs = self.shell.tabs
            return any(getattr(tabs.widget(i), "job", None) is not None for i in range(tabs.count()))
        except Exception:                                # noqa: BLE001 - no tabs to ask: nothing in the way
            return False

    def watch_busy(self):
        """True when the watch should not look now: something is in the way, or a check or a download is on its way."""
        if self.in_the_way():
            return True
        if self.thread is not None and self.thread.isRunning():
            return True
        if self.dl is not None and self.dl.isRunning():
            return True
        return False

    def watch_tick(self, force=False):
        if not self.watch_enabled():
            self.timer.stop()
            return
        if self.watch_busy():                         # not now: the next tick (a few minutes) asks again
            return
        self.check(False, watch=True)

    def check_later(self, ms=4000):
        """At every start-up (unless switched off in Help): look for a newer version a few seconds after the window opened."""
        if self.auto_enabled():
            QTimer.singleShot(ms, lambda: self.check(False))

    def check_now(self):
        self.check(True)

    def check(self, manual, watch=False):
        if self.thread is not None and self.thread.isRunning():
            return
        self.manual = manual
        self.watching = bool(watch)
        self.thread = CheckThread(self, self.etag_cache)
        self.thread.got.connect(self.checked)
        self.thread.start()

    # ---- result of the check
    def checked(self, rel):
        st = load_state()
        st["last"] = time.time()
        save_state(st)
        watching, self.watching = self.watching, False
        if rel is None:
            if watching:
                return                                  # the watch says nothing about a failed look; the next one tries again
            if not self.manual:
                try:
                    self.shell.statusBar().showMessage(("Could not check for updates. " + updater.last_error_short) if updater.last_error_short
                                                       else "Could not check for updates (no internet connection?).", 12000)
                except Exception:
                    pass
            if self.manual:
                QMessageBox.information(self.shell, "Updates", ("Could not look for updates.\n\n" + updater.last_error) if updater.last_error
                                        else "Could not reach GitHub to look for updates (no internet, or the project is private and no access token is set).")
            return
        if not updater.is_newer(rel["version"]):
            if self.manual:
                QMessageBox.information(self.shell, "Updates", f"{channel.app_name()} {version.__version__} is the newest version.")
            return
        if not self.manual and st.get("skip") == rel["version"]:
            return
        if watching and st.get("watch_later") == rel["version"]:
            return                                      # "Later" was chosen for this build: only a newer build asks again
        if watching and self.in_the_way():
            return                                      # a window is open or a solve is running: the next look asks again
        self.watched_offer = watching
        self.offer(rel)

    def offer(self, rel):
        box = QMessageBox(self.shell)
        box.setWindowTitle("Update available")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(f"{channel.app_name()} {rel['version']} is available (you have {version.__version__}).\n\nUpdate now?")
        notes = (rel.get("notes") or "").strip()
        if notes:
            box.setDetailedText(notes)
        lay = updater.installed_layout()
        can_app = lay is not None and rel.get("app") is not None
        b_inst = box.addButton("Update now", QMessageBox.ButtonRole.AcceptRole) if can_app else None
        b_page = box.addButton("Open download page", QMessageBox.ButtonRole.ActionRole)
        b_skip = box.addButton("Skip this version", QMessageBox.ButtonRole.RejectRole)
        b_later = box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        if lay is None:
            box.setInformativeText("This copy was not installed with the installer (it runs from source), so it cannot update itself.")
        box.exec()
        c = box.clickedButton()
        if c is b_inst:
            self.update_now(rel)
        elif c is b_page:
            QDesktopServices.openUrl(QUrl(rel.get("page") or updater.RELEASES_PAGE))
        elif c is b_skip:
            st = load_state()
            st["skip"] = rel["version"]
            save_state(st)
        elif getattr(self, "watched_offer", False):                  # Later (or the window closed): the watch does not ask about this build again
            st = load_state()
            st["watch_later"] = rel["version"]
            save_state(st)

    # ---- the OpenPara Updater (updater_tool\\): the only thing that replaces the program files, when it is installed
    def updater_available(self):
        return updater.tool_script() is not None

    def spawn_updater(self, *args):
        """Starts the updater as its own process (it outlives the program: on Windows detached)."""
        cmd = updater.tool_command(*args)
        if cmd is None:
            raise OSError("the updater is not installed")
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = 0x00000008 | 0x00000200                     # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        return subprocess.Popen(cmd, cwd=updater.installed_layout()[0], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                close_fds=True, **kw)

    def open_updater(self):
        """Help > Open the updater: earlier builds, repair, start safely.  It stays open next to the program; its buttons wait until the program is closed."""
        try:
            self.spawn_updater()
        except OSError as ex:
            QMessageBox.warning(self.shell, "Updater", f"The updater could not be started: {ex}")

    def update_now(self, rel):
        """"Update now": with the updater installed it does the whole job (the program closes first); an older install without it updates here as before."""
        if self.updater_available():
            self.hand_over(rel)
        else:
            self.install(rel)

    def hand_over(self, rel):
        """The program closes (open documents are asked about first, the tabs are noted for the next start) and the updater installs the build, starts the
        program again and waits for its "started fine" note."""
        lay = updater.installed_layout()
        if not self.shell.close_for_restart():
            return
        try:
            self.spawn_updater("--update-to", rel["version"], "--wait-pid", str(os.getpid()))
        except OSError:                                                      # the window is closed already: start the program again rather than leave nothing
            try:
                subprocess.Popen(updater.restart_command(), cwd=lay[0] if lay else os.getcwd())
            except OSError:
                pass
        QApplication.quit()

    # ---- download + install (the way before the updater existed; still used by an install that has no updater)
    def install(self, rel):
        dest = os.path.join(tempfile.mkdtemp(prefix="opara_update_"), rel["app"]["name"])
        dlg = QProgressDialog("Downloading the update...", "Cancel", 0, 100, self.shell)
        dlg.setWindowTitle("Update")
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        t = DownloadThread(rel["app"], dest, self)
        self.dl = t

        def prog(d, tot):
            dlg.setValue(int(100 * d / tot) if tot else 0)
        t.progress.connect(prog)
        dlg.canceled.connect(lambda: setattr(t, "cancel", True))
        t.done.connect(lambda p: (dlg.close(), self.apply(p, rel)))
        t.failed.connect(lambda m: (dlg.close(), QMessageBox.warning(self.shell, "Update", f"The download failed: {m}") if m else None))
        t.start()

    def apply(self, zip_path, rel):
        lay = updater.installed_layout()
        try:
            info = updater.zip_info(zip_path)
            if int(info.get("runtime", 0)) != int(version.RUNTIME):
                QMessageBox.information(self.shell, "Update", "This version needs a newer base package, which only the full installer contains.\n"
                                        "The download page opens now.")
                QDesktopServices.openUrl(QUrl(rel.get("page") or updater.RELEASES_PAGE))
                return
            updater.install_app_zip(zip_path, lay[1])
        except Exception as ex:
            QMessageBox.warning(self.shell, "Update", f"The update could not be installed: {ex}\nYour current version is unchanged.")
            return
        r = QMessageBox.question(self.shell, "Update", f"{channel.app_name()} {rel['version']} is installed.\nRestart now? (open documents are asked about first)",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if r == QMessageBox.StandardButton.Yes:
            if self.shell.close_for_restart():                  # (the tabs that are open are noted: the next start puts them back)
                subprocess.Popen(updater.restart_command(), cwd=lay[0])
                QApplication.quit()

    def about(self):
        QMessageBox.about(self.shell, "About " + channel.app_name(),
                          f"<b>{channel.title()}</b> {version.__version__}<br>An open-source parametric CAD modeller.<br><br>"
                          f"Licence: GNU GPL v3<br><a href='https://github.com/{updater.REPO}'>github.com/{updater.REPO}</a>")
