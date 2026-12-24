"""
gpd_app.py - the program window: File / Edit / View menus and one tab per open document (parts and assemblies).

Run:  python gpd_app.py [file.gpd | file.gpa ...]
"""
import os
import sys
import time
import contextlib

import streams
streams.ensure()          # started by pythonw.exe (no console): sys.stdout / sys.stderr are None and any write to them would stop the program

import channel
import perf
import runstate

if __name__ == "__main__":
    runstate.begin()        # run_state.json ("this start is under way", read by the OpenPara Updater), gpd_crash.log, and a message for an error before the window is up

if __name__ == "__main__":
    perf.startup()          # the core limit (Settings > Performance) before numpy and the other libraries are loaded

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QActionGroup, QKeySequence
from PyQt6.QtWidgets import (QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QStackedWidget,
                             QTabWidget, QVBoxLayout, QWidget)

SPLASH = None
APP = None               # kept alive here: if the QApplication were dropped, Qt would delete the card with it


def _step(text, frac):
    if SPLASH is not None:
        SPLASH.step(text, frac)


def _early():
    """Started as the program: make the window system and the start-up card FIRST, so the card is on the screen while the slow imports
    below (geometry kernel, 3D view) run.  Importing this module from a test or another script does none of this."""
    global SPLASH, APP
    if sys.platform == "win32":                      # own taskbar icon / grouping instead of python's
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("OpenPara.Playground" if channel.is_playground() else "OpenPara.CAD")
        except Exception:
            pass
    app = APP = QApplication.instance() or QApplication(sys.argv)
    try:
        import splash
        SPLASH = splash.show(app)
    except Exception:
        import traceback
        print("splash: not available:\n" + traceback.format_exc(), file=sys.stderr)
        SPLASH = None


if __name__ == "__main__":
    _early()

_step("Loading add-ons...", 0.08)
import addons
addons.startup()          # puts the shipped add-ons in place (or upgrades them) and makes the installed ones importable
import ext
addons.register_extensions(ext)          # the Part window and the Assembly window learn which add-ons are there

_step("Loading geometry kernel...", 0.2)
import pm_app
_step("Loading settings and units...", 0.8)
import settings
import unitctl
import pm_model as pm


class AppShell(QMainWindow):
    _project_hint_busy = False                       # True while "install the add-on, then open the folder" runs, so it is asked only once
    def __init__(self, files=None):
        super().__init__()
        self.tab_counts = {}
        self._session_on = False                      # session.py: the list of open tabs is written once restore_session has run (and not after the window closed)
        self._session_last = None
        self._restart_asked = False                   # the window is being closed FOR a restart (an update, a changed mode): the next start puts the tabs back
        self.setWindowTitle(channel.title())
        self.resize(1400, 860)
        self.tabs = QTabWidget()
        self.tabs.setTabPosition(QTabWidget.TabPosition.South)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        from PyQt6.QtCore import QSize
        self.tabs.setIconSize(QSize(16, 16))
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.tab_changed)
        import start_page
        self.acts = {}                                # the menu entries that are greyed out when they do not apply (see update_window)
        self.closed = []                              # paths of the tabs closed in this session, newest last (Window > Reopen closed tab)
        self._recent_seen = set()                     # paths noted in the recent list during this session (see note_recent)
        self.blank = self.start = start_page.StartPage(self)          # shown while no document is open: ways to start, recent files
        self.stack = QStackedWidget()
        self.stack.addWidget(self.blank)
        self.stack.addWidget(self.tabs)
        self.setCentralWidget(self.stack)
        self.setAcceptDrops(True)                     # a file or a project folder dropped on the window is opened
        bar = self.tabs.tabBar()
        bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        bar.customContextMenuRequested.connect(self.tab_menu)
        bar.installEventFilter(self)                  # a middle click on a tab closes it
        self.restore_window()
        self.add_gl_anchor()
        self._busy_depth = 0
        self._busy_veil = None
        import update_ui
        self.updates = update_ui.UpdateController(self)
        ext.installer = lambda aid, parent: self.need_addon(aid, "This")
        self.build_menus()
        import autosave
        self.autosave = autosave.AutoSave(self)           # the AutoSave switch at the top
        self.make_top_block()
        unitctl.on_change(self.units_changed)
        unitctl.on_heat_change(self.heat_changed)
        settings.on_change(self.settings_changed)
        opened = False
        for f in files or []:
            if os.path.exists(f):
                self.open_path(f)
                opened = True
        self.show_stack()
        self.timer = QTimer(self)                     # a star after the tab name while a document has unsaved changes
        self.timer.timeout.connect(self.tick_titles)
        self.timer.start(1500)
        self._title_next = 0.0
        perf.follow_settings()                        # the core limit and the slow-moment log follow Settings > Performance
        self.rec_label = QLabel("  \u25cf Recording  ")
        self.rec_label.setStyleSheet("color:#d6453d;font-weight:bold;")
        self.rec_label.setToolTip("The diagnostic recording is on (Settings > Diagnostics). Ctrl+Alt+M marks a moment. Turn it off or save the report in Settings > Diagnostics.")
        self.statusBar().addPermanentWidget(self.rec_label)
        import diag
        diag.follow_settings()                        # Settings > Diagnostics: the recording of what the program does (diag.py)
        self.update_rec_indicator()

    def add_gl_anchor(self):
        """The first 3D tab used to make the whole window close and open again: Qt re-creates a window that is already on screen the first time
        a GPU-drawn widget is added to it.  A tiny GPU widget (kept outside the visible area) is added BEFORE the window is first shown, so the
        window is made the right way from the start and the first tab just opens in it."""
        self.gl_anchor = None
        try:
            from PyQt6.QtOpenGLWidgets import QOpenGLWidget
            a = QOpenGLWidget(self)
            a.setFixedSize(2, 2)
            a.move(-4, -4)                                         # outside the window: never seen, but part of it
            a.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.gl_anchor = a
        except Exception:
            pass

    @contextlib.contextmanager
    def busy(self, text):
        """A small card over a dimmed window while something slow is built ("Opening a new part...").  Nested uses show one card."""
        self._busy_depth += 1
        first = self._busy_depth == 1
        if first:
            self.show_busy(text)
        try:
            yield
        finally:
            self._busy_depth -= 1
            if first:
                self.hide_busy()

    def show_busy(self, text):
        try:
            veil = QWidget(self)
            veil.setStyleSheet("background: rgba(0, 0, 0, 90);")
            veil.setGeometry(self.rect())
            lay = QVBoxLayout(veil)
            lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card = QLabel(text + "\n\nJust a second...")
            card.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card.setStyleSheet("background: #2b2f36; color: #f0f0f0; border: 1px solid #5a6270; border-radius: 8px; padding: 22px 34px; font-size: 14px;")
            lay.addWidget(card)
            veil.show()
            veil.raise_()
            self._busy_veil = veil
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            QApplication.processEvents()                        # paint the card before the slow work starts
        except Exception:
            self._busy_veil = None

    def hide_busy(self):
        v, self._busy_veil = self._busy_veil, None
        if v is not None:
            QApplication.restoreOverrideCursor()
            v.hide()
            v.deleteLater()

    def show_stack(self):
        self.stack.setCurrentWidget(self.tabs if self.tabs.count() else self.blank)

    # ------------------------------------------------------------------ the window itself: size, drops, the tab strip
    WINDOW_FILE = "window.json"

    def restore_window(self):
        """The size and place the window had when it was last closed (only when it still fits a screen that is connected)."""
        import json
        import paths
        try:
            with open(os.path.join(paths.user_dir(), self.WINDOW_FILE), encoding="utf-8") as f:
                d = json.load(f)
            w, h, x, y = int(d["w"]), int(d["h"]), int(d["x"]), int(d["y"])
        except (OSError, ValueError, KeyError, TypeError):
            return
        if not (400 <= w <= 20000 and 300 <= h <= 20000):
            return
        self.resize(w, h)
        from PyQt6.QtCore import QRect
        frame = QRect(x, y, w, h)
        if any(s.availableGeometry().intersected(frame).width() > 200 and s.availableGeometry().intersected(frame).height() > 150
               for s in QApplication.screens()):
            self.move(x, y)
        if d.get("max"):
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

    def save_window(self):
        import json
        import paths
        try:
            g = self.normalGeometry() if self.isMaximized() else self.geometry()
            with open(os.path.join(paths.user_dir(), self.WINDOW_FILE), "w", encoding="utf-8") as f:
                json.dump({"w": g.width(), "h": g.height(), "x": g.x(), "y": g.y(), "max": bool(self.isMaximized())}, f)
        except OSError:
            pass

    # ------------------------------------------------------------------ the tabs that were open (session.py)
    def session_tabs(self):
        """([{"path", "kind"}] of the tabs that have a file or a project folder, in tab order, the path of the tab in front)."""
        out, cur = [], ""
        front = self.tabs.currentIndex()
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            p = getattr(w, "path", None)
            if not (isinstance(p, str) and p and os.path.exists(p)) or getattr(w, "no_session", False) or is_workspace_path(p):       # (an editor a Workbench project opened lives in its workspace)
                continue
            p = os.path.abspath(p)
            try:
                kind = self.kind_label(w)
            except Exception:                         # noqa: BLE001
                kind = ""
            out.append({"path": p, "kind": kind})
            if i == front:
                cur = p
        return out, cur

    def save_session(self):
        """Writes the list of open tabs when it changed (cheap: it is called after every tab change and from the title timer)."""
        if not self._session_on:
            return
        import session
        import version
        tabs, cur = self.session_tabs()
        key = (tuple(t["path"] for t in tabs), cur, self._restart_asked)
        if key == self._session_last:
            return
        self._session_last = key
        session.write(tabs, cur, version.__version__, self._restart_asked)

    def restore_session(self):
        """At the start: after an update (or a restart the program asked for) the tabs that were open are opened again, in the same order, and the one that
        was in front is shown (Settings > General > Reopen my tabs after an update).  From now on the list of open tabs is kept up to date.
        -> how many tabs were opened."""
        import session
        import version
        tabs, cur = session.to_restore(session.read(), version.__version__, bool(settings.get("reopen_tabs")))
        opened, failed = 0, []
        if tabs:
            with self.busy("Reopening your tabs..."):
                for t in tabs:
                    p = t["path"]
                    try:
                        w = self.open_path(p) if os.path.exists(p) else None
                    except Exception:                 # noqa: BLE001 - one tab that cannot come back must not stop the others
                        import traceback
                        log_error("A tab could not be reopened (" + p + "):\n" + traceback.format_exc())
                        w = None
                    if w is None:
                        failed.append(p)
                    else:
                        opened += 1
                i = self.find_tab(cur) if cur else None
                if i is not None:
                    self.tabs.setCurrentIndex(i)
        self._session_on = True
        self._session_last = None
        self.save_session()
        if failed:
            QMessageBox.information(self, "Reopen my tabs", "These could not be opened again (moved, renamed, on a drive that is not connected, or an add-on "
                                    "that is not installed):\n\n" + "\n".join(failed))
        return opened

    # ------------------------------------------------------------------ unsaved work that a crash left (recovery.py, recovery_keeper.py)
    def ask_recovery(self, entries):
        """The question at the start when recovery copies were found.  -> "restore" | "copies" | "discard" | None (not now: they are offered again next time)."""
        import time as _t
        lines = []
        for e in entries[:12]:
            when = _t.strftime("%b %d, %I:%M %p", _t.localtime(e.time)).replace(" 0", " ")
            if e.path:
                lines.append(f"   {os.path.basename(e.path)}  -  unsaved changes from {when}" + ("" if os.path.exists(e.path) else "  (the file is not there any more)"))
            else:
                lines.append(f"   {e.title or 'A document'}  -  never saved, from {when}")
        if len(entries) > 12:
            lines.append(f"   ... and {len(entries) - 12} more")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Recover unsaved work")
        box.setText("OpenPara found work that was not saved when it last stopped:\n\n" + "\n".join(lines))
        box.setInformativeText("Restore puts each one back in a tab, marked as not saved (your file stays as it is until you save).  \"Open as separate tabs\" brings it "
                               "back as a new document that has no file yet.")
        b_restore = box.addButton("Restore", QMessageBox.ButtonRole.AcceptRole)
        b_copies = box.addButton("Open as separate tabs", QMessageBox.ButtonRole.ActionRole)
        b_discard = box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_restore)
        box.exec()
        c = box.clickedButton()
        return "restore" if c is b_restore else "copies" if c is b_copies else "discard" if c is b_discard else None

    def offer_recovery(self):
        """At the start: the recovery copies a crash left are offered back (Restore / Open as separate tabs / Discard / Not now).  -> how many tabs came back."""
        import recovery
        try:
            entries = recovery.scan()
        except Exception:                                 # noqa: BLE001 - never worth stopping the start
            return 0
        if not entries:
            return 0
        choice = self.ask_recovery(entries)
        if choice is None:
            return 0
        if choice == "discard":
            for e in entries:
                recovery.drop(e.id)
            recovery.flush(5.0)
            return 0
        opened, notes, failed = 0, [], []
        for e in entries:
            try:
                w, note = self.autosave.keeper.restore(e, as_copy=(choice == "copies"))
            except Exception:                             # noqa: BLE001 - one copy that cannot come back must not stop the others (it stays for next time)
                import traceback
                log_error("A recovery copy could not be brought back (" + e.id + "):\n" + traceback.format_exc())
                w, note = None, ""
            if w is None:
                failed.append(e.title or e.id)
            else:
                opened += 1
                if note:
                    notes.append(note)
        if notes or failed:
            QMessageBox.information(self, "Recover unsaved work", "\n\n".join(notes + (["These could not be brought back (the copies are kept): " + ", ".join(failed)] if failed else [])))
        return opened

    def close_for_restart(self):
        """Closes the window so that the program can start again (open documents are asked about first); the tabs are noted so that the next start puts
        them back.  -> True when the window closed (False: the user cancelled, the program keeps running as it was)."""
        self._restart_asked = True
        self.save_session()
        self.close()
        if self.isVisible():
            self._restart_asked = False
            self.save_session()
            return False
        return True

    @staticmethod
    def dropped_paths(mime):
        # (Qt writes a local file with forward slashes on Windows too; the program's own paths have the system's, so a dropped file gets them as well)
        return [os.path.normpath(u.toLocalFile()) for u in mime.urls() if u.isLocalFile() and u.toLocalFile()] if mime.hasUrls() else []

    def dragEnterEvent(self, ev):
        if self.dropped_paths(ev.mimeData()):
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        paths_ = self.dropped_paths(ev.mimeData())
        if paths_:
            ev.acceptProposedAction()
            QTimer.singleShot(0, lambda: [self.open_path(p) for p in paths_ if os.path.exists(p)])     # after the drop is over (a question may be asked)

    def eventFilter(self, obj, ev):
        from PyQt6.QtCore import QEvent
        if obj is self.tabs.tabBar() and ev.type() == QEvent.Type.MouseButtonRelease and ev.button() == Qt.MouseButton.MiddleButton:
            i = obj.tabAt(ev.position().toPoint())
            if i >= 0:
                self.close_tab(i)
                return True
        return super().eventFilter(obj, ev)

    def tab_actions(self, i):
        """[(text, fn)] of the right-click menu of tab i (None = a separator)."""
        w = self.tabs.widget(i)
        if w is None:
            return []
        out = [("Close", lambda: self.close_tab(self.tabs.indexOf(w))),
               ("Close the other tabs", lambda: self.close_tabs(keep=w)),
               ("Close all tabs", lambda: self.close_tabs())]
        if self.saveable(w):
            out += [None, ("Save", lambda: self.save_widget(w))]
        p = getattr(w, "path", None)
        if isinstance(p, str) and p:
            import start_page
            out += [None, ("Copy the path", lambda: QApplication.clipboard().setText(os.path.abspath(p))),
                    ("Show in folder", lambda: start_page.show_in_folder(p))]
        return out

    def tab_menu(self, pos):
        from PyQt6.QtWidgets import QMenu
        bar = self.tabs.tabBar()
        i = bar.tabAt(pos)
        if i < 0:
            return
        m = QMenu(self)
        for it in self.tab_actions(i):
            if it is None:
                m.addSeparator()
            else:
                m.addAction(it[0], it[1])
        m.exec(bar.mapToGlobal(pos))

    def close_tabs(self, keep=None):
        """Closes every tab (but `keep`), asking about unsaved changes; stops at the first Cancel.  True when all were closed."""
        for w in [self.tabs.widget(i) for i in range(self.tabs.count())]:
            i = self.tabs.indexOf(w)
            if w is keep or i < 0:                     # (a tab that belonged to another one is already gone)
                continue
            if keep is not None and keep in self.dependents(w):
                continue                                  # the tab that is kept needs this one
            if not self.close_tab(i):
                return False
        return True

    # ------------------------------------------------------------------ menus
    def build_menus(self):
        mb = self.menuBar()
        mb.clear()

        def add(menu, text, fn, key=None):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(lambda _c=False, f=fn: f())
            menu.addAction(a)
            return a
        fm = mb.addMenu("&File")
        add(fm, "New Part", lambda: self.new_part(), "Ctrl+N")
        add(fm, "New Assembly", self.new_assembly, "Ctrl+Shift+N")
        kinds = addons.tab_kinds()
        for kind, spec in kinds.items():
            if not addons.lives_in_workbench(kind):                                     # (a simulation is made in the Workbench)
                add(fm, "New " + spec.get("label", kind), lambda k=kind: self.new_addon_tab(k))
        self.addon_commands(fm, "file.new", add)                                     # what add-ons put with the New entries
        fm.addSeparator()
        add(fm, "Open...", self.open_dialog, "Ctrl+O")
        add(fm, "Open Project Folder...", self.open_project_folder_dialog)          # always there: it offers the add-on that opens the folder
        self.recent_menu = fm.addMenu("Open Recent")
        self.recent_menu.aboutToShow.connect(self.fill_recent_menu)
        # Save, Save As and Save All: the actions (and their shortcuts) belong to the window; every tab has the fixed block (ui_kit.QuickBlock) - its own on the Part, the Assembly and the
        # Workbench, the one in the AutoSave row on every other tab - so the File menu does not list them.
        for old in getattr(self, "save_actions", []):
            self.removeAction(old)
        self.save_actions = []
        for key, text, fn, short, tip in (("save", "Save", lambda: self.save_now(), "Ctrl+S", None),
                                          ("save_as", "Save As...", lambda: self.save_now(True), "Ctrl+Shift+S", "Save under another name, or write a STEP or STL file"),
                                          ("save_all", "Save All", self.save_all, "Ctrl+Alt+S", None)):
            a = QAction(text, self)
            a.setShortcut(QKeySequence(short))
            if tip:
                a.setStatusTip(tip)
            a.triggered.connect(lambda _c=False, f=fn: f())
            self.addAction(a)
            self.acts[key] = a
            self.save_actions.append(a)
        fm.addSeparator()
        add(fm, "Import STEP...", self.import_step)
        self.addon_commands(fm, "file", add)
        fm.addSeparator()
        add(fm, "Add-ons...", self.addons_dialog)
        add(fm, "Units...", self.units_dialog)
        add(fm, "Settings...", self.settings_dialog)
        fm.addSeparator()
        self.acts["close"] = add(fm, "Close Tab", lambda: self.close_tab(self.tabs.currentIndex()), "Ctrl+W")
        add(fm, "Exit", self.close)
        if ext.present("render") or ext.commands("add"):                       # only when an add-on has something to add
            am = mb.addMenu("&Add")
            if ext.present("render"):
                add(am, "Visualize: Preview / Render (lit view, pictures and videos)", lambda: self.add_render())
                am.addSeparator()
            if ext.commands("add") and am.actions():
                am.addSeparator()
            self.addon_commands(am, "add", add)
        em = mb.addMenu("&Edit")
        self.acts["undo"] = add(em, "Undo", lambda: self.cur_call("do_undo"), "Ctrl+Z")
        self.acts["redo"] = add(em, "Redo", lambda: self.cur_call("do_redo"), "Ctrl+Y")
        self.acts["rebuild"] = add(em, "Rebuild", self.rebuild, "Ctrl+B")
        vm = mb.addMenu("&View")
        self.acts["zoom_fit"] = add(vm, "Zoom to Fit", self.zoom_fit, "F")
        self.flip_act = QAction("Zoom: wheel toward you = in", self)
        self.flip_act.setCheckable(True)
        self.flip_act.setChecked(True)
        self.flip_act.toggled.connect(self.flip_changed)
        vm.addAction(self.flip_act)
        self.addon_commands(vm, "view", add)
        wm = self.window_menu = mb.addMenu("&Window")
        self.acts["next"] = add(wm, "Next tab", lambda: self.step_tab(1), "Ctrl+Tab")
        self.acts["prev"] = add(wm, "Previous tab", lambda: self.step_tab(-1), "Ctrl+Shift+Tab")
        self.acts["reopen"] = add(wm, "Reopen closed tab", self.reopen_closed, "Ctrl+Shift+T")
        self.acts["close_all"] = add(wm, "Close all tabs", lambda: self.close_tabs())
        self.window_sep = wm.addSeparator()               # below it: the open tabs, filled when the menu opens
        wm.aboutToShow.connect(self.fill_window_menu)
        hm = mb.addMenu("&Help")
        if ext.commands("help.top"):                                   # what an add-on puts first (the Tutorial), set apart from the program's own entries
            self.addon_commands(hm, "help.top", add)
            hm.addSeparator()
        add(hm, "Check for updates...", lambda: self.updates.check_now())
        self.auto_upd = QAction("Check for updates at start-up", self)
        self.auto_upd.setCheckable(True)
        self.auto_upd.setChecked(self.updates.auto_enabled())
        self.auto_upd.toggled.connect(lambda on: self.updates.set_auto(on))
        hm.addAction(self.auto_upd)
        if channel.is_playground():
            self.watch_upd = QAction("Watch for new builds", self)
            self.watch_upd.setCheckable(True)
            self.watch_upd.setEnabled(self.updates.watch_available())
            self.watch_upd.setChecked(self.updates.watch_enabled())
            self.watch_upd.setToolTip("Looks for a newer Playground build every few minutes, like Check for updates, and asks if you want it. Nothing is "
                                      "installed without your answer.")
            self.watch_upd.toggled.connect(lambda on: self.updates.set_watch(on))
            hm.addAction(self.watch_upd)
        if self.updates.updater_available():
            add(hm, "Open the updater (earlier builds, repair)...", lambda: self.updates.open_updater())
        add(hm, "Open the data folder", self.open_data_folder)
        add(hm, "Show the error log...", self.show_error_log)
        import diag
        self.acts["mark"] = add(hm, "Mark a moment for the recording...", lambda: diag.mark_dialog(self), "Ctrl+Alt+M")
        self.acts["mark"].setEnabled(diag.is_on())
        self.addon_commands(hm, "help", add)
        if channel.is_playground():
            hm.addSeparator()
            grp = QActionGroup(self)
            for m, label in (("testing", "Playground mode: Testing (exactly the next release)"), ("full", "Playground mode: Full dev (all experimental add-ons)")):
                a = QAction(label, self)
                a.setCheckable(True)
                a.setChecked(channel.mode() == m)
                a.setActionGroup(grp)
                a.triggered.connect(lambda _c=False, m=m: self.set_playground_mode(m))
                hm.addAction(a)
        hm.addSeparator()
        add(hm, "About " + channel.app_name(), lambda: self.updates.about())
        self.update_window()

    # ------------------------------------------------------------------ the window follows the tab on screen
    def update_window(self):
        """The title bar names the document on screen, and the menu entries that cannot do anything right now are greyed out.  (Undo and Redo
        only look at whether the tab can undo at all: greying them by the undo history could swallow a Ctrl+Z pressed right after an edit.)"""
        w = self.cur() if self.tabs.count() else None
        i = self.tabs.currentIndex()
        title = channel.title()
        if w is not None and i >= 0:
            title = f"{self.tabs.tabText(i)} - {title}"
        if self.windowTitle() != title:
            self.setWindowTitle(title)
        n = self.tabs.count()
        can = {"save": callable(getattr(w, "save", None)), "save_as": callable(getattr(w, "save", None)), "save_all": any(self.saveable(self.tabs.widget(k)) for k in range(n)),
               "close": n > 0, "close_all": n > 0, "next": n > 1, "prev": n > 1, "reopen": bool(self.closed),
               "undo": callable(getattr(w, "do_undo", None)), "redo": callable(getattr(w, "do_redo", None)),
               "rebuild": w is not None and (hasattr(w, "refresh_parts") or hasattr(w, "update_all")),
               "zoom_fit": w is not None and getattr(w, "plotter", None) is not None}
        for name, a in self.acts.items():
            try:
                if name in can and a.isEnabled() != bool(can[name]):
                    a.setEnabled(bool(can[name]))
            except RuntimeError:
                pass                                      # (an entry of a menu that was rebuilt)
        has_block = w is not None and getattr(w, "quick_block", None) is not None
        self.show_top_block(w is not None and not has_block)
        rb = getattr(w, "refresh_block", None)
        if callable(rb):
            rb()                                          # the light and the greyed buttons of the fixed block follow the tab on screen

    # ------------------------------------------------------------------ the fixed block of the tabs that have none of their own
    def make_top_block(self):
        """The one-row block (Save ▾, the gear ▾, and the stoplight when the tab has one) at the left of the AutoSave row: every tab that does not carry the block itself (the Part, the Assembly and
        the Workbench do) finds it there, in the same place.  Its owner is the window: what it asks for it answers for the tab on screen (block_*)."""
        import ui_kit
        bar = self.autosave.bar
        first = bar.actions()[0]
        self.top_block = ui_kit.QuickBlock(self, row=True, undo=False)
        self.top_block_act = bar.insertWidget(first, self.top_block)
        self.top_block_sep = bar.insertSeparator(first)
        self.show_top_block(False)

    def show_top_block(self, on):
        blk = getattr(self, "top_block", None)
        if blk is None:
            return
        for a in (self.top_block_act, self.top_block_sep):
            if a.isVisible() != bool(on):
                a.setVisible(bool(on))
        if on:
            blk.refresh()

    def block_can_save(self):
        w = self.cur()
        return w is not None and callable(getattr(w, "save", None))

    def block_has_light(self):
        return callable(getattr(self.cur(), "block_light", None))

    def block_light(self):
        fn = getattr(self.cur(), "block_light", None)
        return fn() if callable(fn) else ("off", None)

    def block_update(self):
        fn = getattr(self.cur(), "block_update", None)
        return fn() if callable(fn) else None

    def step_tab(self, d):
        n = self.tabs.count()
        if n > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + d) % n)

    def reopen_closed(self):
        """Opens the file / project folder of the tab that was closed last (and is not open again already)."""
        while self.closed:
            p = self.closed.pop()
            if os.path.exists(p) and self.find_tab(p) is None:
                w = self.open_path(p)
                self.update_window()
                return w
        self.update_window()
        return None

    def fill_window_menu(self):
        """The open tabs under the separator of the Window menu: a click shows one; the one on screen is ticked."""
        m = self.window_menu
        acts = m.actions()
        for a in acts[acts.index(self.window_sep) + 1:]:
            m.removeAction(a)
        for i in range(self.tabs.count()):
            t = self.tabs.tabText(i).replace("&", "&&")
            a = m.addAction((f"&{i + 1}  " if i < 9 else "") + t)
            a.setCheckable(True)
            a.setChecked(i == self.tabs.currentIndex())
            w = self.tabs.widget(i)
            a.triggered.connect(lambda _c=False, w=w: self.tabs.setCurrentWidget(w))
        self.window_sep.setVisible(self.tabs.count() > 0)

    def save_all(self):
        """Saves every document that has unsaved changes (one without a file yet is shown and asks for its name).  Returns how many were saved."""
        done = 0
        for w in [self.tabs.widget(i) for i in range(self.tabs.count())]:
            if not self.saveable(w) or self.project_of(w) is not None or not self.tab_dirty(w):
                continue                                  # (a block's editor is saved with its project)
            if not getattr(w, "path", None):
                self.tabs.setCurrentWidget(w)             # the name window is about the document that is on screen
            if not self.save_widget(w):
                break                                     # cancelled or failed: stop here, nothing else is touched
            done += 1
        self.refresh_titles()
        self.statusBar().showMessage(f"Saved {done} document{'s' if done != 1 else ''}." if done else "Nothing to save.", 6000)
        return done

    def addon_commands(self, menu, place, add):
        """The commands add-ons registered for this place of the menus (ext.add_command).  A command gets the program window; an error in it is
        shown like any other, it never takes the window down."""
        for c in ext.commands(place):
            a = add(menu, c["text"], lambda c=c: c["fn"](self), c.get("key"))
            if c.get("tip"):
                a.setStatusTip(c["tip"])

    def start_actions(self):
        """What the start page offers: [{"text", "fn", "tip", "group"}] - the program's own ways to start, then (group "addon") the documents
        and commands of the installed add-ons, the same things as the top of the File menu."""
        out = [{"text": "New Part", "fn": lambda: self.new_part(), "tip": "A part: sketches, extrudes, revolves ...  (Ctrl+N)"},
               {"text": "New Assembly", "fn": self.new_assembly, "tip": "Parts put together with mates  (Ctrl+Shift+N)"},
               {"text": "Open...", "fn": self.open_dialog, "tip": "A part, an assembly, a STEP file or a file of an add-on  (Ctrl+O)"},
               {"text": "Open Project Folder...", "fn": self.open_project_folder_dialog, "tip": "The project folder of a simulation, a truss or another add-on"}]
        for kind, spec in addons.tab_kinds().items():
            if addons.lives_in_workbench(kind):
                continue
            out.append({"text": "New " + spec.get("label", kind), "fn": lambda k=kind: self.new_addon_tab(k), "group": "addon",
                        "tip": addons.info(spec["aid"])["name"] + " add-on"})
        for c in ext.commands("file.new"):
            out.append({"text": c["text"], "fn": lambda c=c: c["fn"](self), "tip": c.get("tip"), "group": "addon"})
        return out

    # ------------------------------------------------------------------ recent files
    def tab_kind(self, w):
        """The kind of a tab: "part", "assembly", or the kind its add-on gave it (its manifest "kind", or the tab's own  kind  attribute)."""
        if isinstance(w, pm_app.MainWindow):
            return "part"
        if hasattr(w, "asm"):
            return "assembly"
        k = getattr(w, "kind", None)
        if isinstance(k, str) and k:
            return k
        try:                                              # a tab the add-on opened itself: the kind of its add-on's (first) document
            aid = addons.owner_of_module(type(w).__module__)
            return next((kind for kind, spec in addons.tab_kinds().items() if spec.get("aid") == aid), "")
        except Exception:
            return ""

    def tab_icon(self, w):
        """The small icon of a tab (icon_set): the one its add-on names (the tab's  tab_icon  or the manifest's "icon"), else by kind."""
        try:
            import icon_set
            kind = self.tab_kind(w)
            spec = addons.tab_kinds().get(kind) or {}
            return icon_set.for_tab(kind, getattr(w, "tab_icon", None) or spec.get("icon"))
        except Exception:
            return None

    def kind_label(self, w):
        """What a tab is, in a word or two, for the recent list: Part, Assembly, or the label of the add-on's document (+ "project" for a folder)."""
        if isinstance(w, pm_app.MainWindow):
            return "Part"
        if hasattr(w, "asm"):
            return "Assembly"
        spec = addons.tab_kinds().get(getattr(w, "kind", None))
        if spec is None:                                  # a tab its add-on opened itself (Visualize of a part): the add-on's (first) document
            try:
                aid = addons.owner_of_module(type(w).__module__)
                spec = next((sp for sp in addons.tab_kinds().values() if sp.get("aid") == aid), None)
            except Exception:
                spec = None
        label = spec.get("label", "") if spec else ""
        p = getattr(w, "path", None)
        return (label + " project").strip() if isinstance(p, str) and os.path.isdir(p) else label

    def note_recent(self, w):
        """A tab that has a file or a project folder goes to the top of the recent list the first time it is seen with that path (so a new
        document appears when it is first saved, and a project made by an add-on needs nothing from the add-on)."""
        p = getattr(w, "path", None)
        if not isinstance(p, str) or not p or getattr(w, "no_session", False) or is_workspace_path(p) or os.path.basename(p).startswith(".opara-recovered-"):
            return
        try:
            key = os.path.normcase(os.path.abspath(p))
            if key in self._recent_seen or not os.path.exists(p):
                return
            import recent
            self._recent_seen.add(key)
            recent.add(p, self.kind_label(w))
            recent.set_last_folder(p)
        except Exception:
            pass                                          # never worth an error

    def open_recent(self, path):
        import recent
        if not os.path.exists(path):
            r = QMessageBox.question(self, "Open Recent", f"{path}\n\nis not there right now (moved, renamed, or on a drive that is not connected).\n\n"
                                     "Remove it from the list?")
            if r == QMessageBox.StandardButton.Yes:
                recent.remove(path)
            return None
        w = self.open_path(path)
        if w is not None:
            self._recent_seen.discard(os.path.normcase(os.path.abspath(path)))          # opened again: back to the top of the list
            self.note_recent(w)
        return w

    def fill_recent_menu(self):
        import recent
        m = self.recent_menu
        m.clear()
        its = recent.items()
        for k, it in enumerate(its):
            a = m.addAction((f"&{k + 1}  " if k < 9 else "") + it["name"].replace("&", "&&") + (f"   ({it['kind']})" if it["kind"] else "")
                            + ("   - not found" if it["missing"] else ""))
            a.setToolTip(it["path"])
            a.setStatusTip(it["path"])
            a.triggered.connect(lambda _c=False, p=it["path"]: self.open_recent(p))
        if not its:
            a = m.addAction("Nothing opened yet")
            a.setEnabled(False)
        else:
            m.addSeparator()
            m.addAction("Clear the list", lambda: (recent.clear(), self.start.fill_recent()))

    def show_error_log(self):
        show_error_text(self, None)

    def report_addon_errors(self):
        """After the start: say once which add-ons could not be loaded (they are off for this session; everything else works)."""
        errs = addons.load_errors()
        if errs:
            names = ", ".join(addons.info(a)["name"] for a in errs)
            show_error_text(self, "\n\n".join(f"=== {addons.info(a)['name']} ({a}) ===\n{t}" for a, t in errs.items()), title="Add-ons",
                            head=f"These add-ons could not be loaded and are switched off for now: {names}.\nEverything else works. "
                                 "Updating or reinstalling them in File > Add-ons usually fixes it.")

    def settings_dialog(self):
        import settings_dialog
        settings_dialog.SettingsDialog(self).exec()

    def update_rec_indicator(self):
        """The red 'Recording' mark in the status bar and the Help entry that marks a moment follow the recording."""
        import diag
        on = diag.is_on()
        if hasattr(self, "rec_label"):
            self.rec_label.setVisible(on)
        a = self.acts.get("mark")
        if a is not None:
            a.setEnabled(on)

    def settings_changed(self, keys):
        """File > Settings was applied: every open document redraws with the new values."""
        if "diag_record" in keys:
            QTimer.singleShot(0, self.update_rec_indicator)               # (the recording is switched on / off by a listener that runs after this one)
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if hasattr(w, "settings_changed"):
                try:
                    w.settings_changed(keys)
                except Exception:
                    import traceback
                    traceback.print_exc()

    def units_dialog(self):
        import units_dialog
        d = units_dialog.UnitsDialog(self)
        if d.exec():
            sysname, speed = d.choice()
            heat, custom = d.heat_choice()
            unitctl.set_heat(heat, custom)                 # tells heat_changed() below (first: with 'Follow the unit system' the new system decides next)
            unitctl.set_units(sysname, speed)              # tells units_changed() below

    def units_changed(self, old_s, new_s, old_v, new_v):
        """The program's units were changed: every open document shows / converts to the new ones."""
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if hasattr(w, "units_changed"):
                try:
                    w.units_changed(old_s, new_s, old_v, new_v)
                except Exception:
                    import traceback
                    traceback.print_exc()
        self.statusBar().showMessage(f"Units: {new_s}   speed: {new_v}", 8000)

    def heat_changed(self, old, new):
        """The heat-transfer units (File > Units) were changed: the thermal tabs show and read their numbers in them."""
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if hasattr(w, "heat_changed"):
                try:
                    w.heat_changed(old, new)
                except Exception:
                    import traceback
                    traceback.print_exc()
        self.statusBar().showMessage(f"Heat transfer units: {new[0]}", 8000)

    def open_data_folder(self):
        import paths
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(paths.user_dir()))

    def cur(self):
        return self.tabs.currentWidget()

    def cur_call(self, name, *args):
        w = self.cur()
        if w is not None and hasattr(w, name):
            return getattr(w, name)(*args)

    def rebuild(self):
        w = self.cur()
        if w is None:
            return
        if hasattr(w, "refresh_parts"):
            if getattr(w, "links_on_rebuild", False):
                w.refresh_parts(manual=True)                # the Rebuild button: the linked parts are renewed without a question
            else:
                w.refresh_parts()
        else:
            w.update_all()

    def zoom_fit(self):
        w = self.cur()
        if w is not None and w.plotter is not None:
            if callable(getattr(w, "zoom_fit", None)):          # the Part window fits the part and the open sketch, not the origin planes
                w.zoom_fit()
                return
            w.plotter.reset_camera()
            w.plotter.render()

    def flip_changed(self, on):
        w = self.cur()
        if w is not None and getattr(w, "nav", None) is not None:
            w.nav.flip_zoom(not on)

    @staticmethod
    def saveable(w):
        """Parts, assemblies and add-on documents that have a file of their own to save."""
        return w is not None and callable(getattr(w, "save", None)) and callable(getattr(w, "is_dirty", None))

    @staticmethod
    def unsaved(w):
        """True when the tab has unsaved changes (may raise).  A tab that was brought back from a recovery copy counts as unsaved until it is saved."""
        return bool(w.__dict__.get("_force_dirty")) or bool(w.is_dirty())

    def tab_dirty(self, w):
        try:
            return self.unsaved(w)
        except Exception:
            return False

    def save_widget(self, w, as_new=False):
        """Save one tab (asks for a name when it has none).  True when it was saved.  The text beside the AutoSave switch says "Saved 1:52:07 PM" (or why not)."""
        had_path = bool(getattr(w, "path", None))
        w.__dict__.pop("_copy_only", None)
        try:
            ok = w.save(as_new) if as_new else w.save()
        except Exception as ex:
            QMessageBox.warning(self, "Save", f"Could not save: {ex}")
            self.autosave.note_failed(w, str(ex) or type(ex).__name__)
            return False
        self.refresh_titles()
        if w.__dict__.pop("_copy_only", False):
            return ok is not False                         # a STEP / STL file, or a copy from a block's editor: the document itself was not saved, so AutoSave has nothing to note
        if ok is not False and getattr(w, "path", None):
            self.autosave.note_saved(w)
        elif ok is False and had_path and not as_new:
            self.autosave.note_failed(w, "")               # (a name that was asked for and cancelled says nothing; a file that could not be written does)
        return ok is not False

    def project_of(self, w):
        """The project tab that tab `w` lives in (the editor of a Workbench block, or a tab that belongs to one: a part opened from an assembly's Edit Component), else None.
        Such a tab has no file of its own: the project keeps its document, so Save, AutoSave and the recovery copy are the project's."""
        for _ in range(8):
            fn = getattr(w, "depends_on", None)
            if not callable(fn):
                return None
            try:
                w = fn()
            except Exception:                              # noqa: BLE001
                return None
            if w is None or self.tabs.indexOf(w) < 0:
                return None
            if getattr(w, "owns_editors", False):
                return w
        return None

    def read_back_projects(self):
        """Every project tab takes what is in its blocks' editors into the project (before a question about unsaved work, before the program closes)."""
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if getattr(w, "owns_editors", False):
                try:
                    w.sync_editors()
                except Exception:                          # noqa: BLE001
                    pass

    def save_now(self, as_new=False):
        """Ctrl+S (Ctrl+Shift+S): saves the tab on screen at once - whatever the AutoSave timer is doing, whether or not it looks changed - and the text beside
        the AutoSave switch says when.  A tab that has no file of its own to save keeps what it always did.  In the editor of a Workbench block Ctrl+S saves the
        PROJECT (the block's document lives in it); Ctrl+Shift+S there is still the tool's own Save As (a copy elsewhere, for the tools that make one)."""
        w = self.cur()
        if w is None:
            return None
        if not as_new:
            owner = self.project_of(w)
            if owner is not None:
                w = owner
        if not self.saveable(w):
            return self.cur_call("save", True) if as_new else self.cur_call("save")
        return self.save_widget(w, as_new)

    def has_docs(self):
        return self.tabs.count() > 0

    def tab_changed(self, _i):
        w = self.cur()
        if w is None:
            self.update_window()
            return
        if getattr(w, "nav", None) is not None:
            self.flip_act.blockSignals(True)
            self.flip_act.setChecked(w.nav.wheel_sign == 1)
            self.flip_act.blockSignals(False)
        if hasattr(w, "refresh_parts"):
            w.refresh_parts()                     # parts may have been edited in another tab
        self.refresh_titles()
        self.update_window()
        self.save_session()

    # ------------------------------------------------------------------ documents
    def add_tab(self, w):
        i = self.tabs.addTab(w, w.title())
        ic = self.tab_icon(w)
        if ic is not None:
            self.tabs.setTabIcon(i, ic)                   # what kind of document the tab is, at a glance
        self.tabs.setCurrentIndex(i)
        self.show_stack()
        self.note_recent(w)
        self.save_session()
        return w

    def need_addon(self, aid, what):
        """True when the add-on is installed; otherwise offer to install it (downloaded from GitHub)."""
        if addons.is_active(aid):
            return True
        info = addons.info(aid)
        if aid not in addons.known():
            QMessageBox.information(self, "Add-on", f"{what} needs '{aid}', which is not part of this version of OpenPara.")
            return False
        if QMessageBox.question(self, "Add-on needed", f"{what} needs the add-on '{info['name']}'.\n\nDownload and install it now? "
                                "(It is fetched from GitHub, so this needs an internet connection.)") != QMessageBox.StandardButton.Yes:
            return False
        import addons_dialog
        if not addons_dialog.install_with_progress(self, aid):
            return False
        self.addons_changed()
        return True

    def addon_tabs(self, aid):
        """Indexes of the open tabs whose class comes from the add-on."""
        return [i for i in range(self.tabs.count()) if addons.owner_of_module(type(self.tabs.widget(i)).__module__) == aid]

    def close_addon_tabs(self, aid):
        """Close the tabs of an add-on (asks about unsaved changes); False when the user cancelled."""
        for i in reversed(self.addon_tabs(aid)):
            if not self.close_tab(i):
                return False
        return True

    def offer_addon_updates(self):
        """At start: add-ons you installed that CHANGED in this version of the program (it was just updated) are offered an update, with their
        packages; add-ons whose code is the same are left alone.  'Not now' is remembered for this version of the program; File > Add-ons > Update
        still works."""
        if os.environ.get("OPARA_NO_UPDATE") or addons.update_prompt_declined():
            return
        old = addons.outdated()
        if not old:
            return
        names = ", ".join(addons.info(a)["name"] for a in old)
        r = QMessageBox.question(self, "Add-ons need an update",
                                 f"OpenPara was updated. These add-ons changed in this version: {names}.\n\nUpdate them now? This downloads what they need from "
                                 "GitHub (an add-on with AI support can be a few hundred MB, so it may take a few minutes) and needs an internet connection. "
                                 "Your own files are not touched.\n\nIf you choose No, they keep working as they are and you can update them later in File > Add-ons.")
        if r != QMessageBox.StandardButton.Yes:
            addons.set_update_prompt_declined()
            return
        import addons_dialog
        for a in old:
            if not addons_dialog.install_with_progress(self, a):
                break
        self.addons_changed()

    def restart_program(self):
        """Closes the window (open documents are asked about first) and starts the program again."""
        import subprocess
        import updater
        lay = updater.installed_layout()
        if self.close_for_restart():
            subprocess.Popen(updater.restart_command(), cwd=lay[0] if lay else os.getcwd())
            QApplication.quit()

    def set_playground_mode(self, m):
        if m == channel.mode():
            return
        channel.set_mode(m)
        what = "Testing: exactly what the next release would be" if m == "testing" else "Full dev: everything, including the experimental add-ons"
        r = QMessageBox.question(self, "Playground mode", f"Mode set to {what}.\n\nRestart now to use it? (open documents are asked about first)")
        if r == QMessageBox.StandardButton.Yes:
            self.restart_program()

    def offer_first_run(self):
        """First start of a Playground: offer to bring over the OpenPara settings and to install the add-ons OpenPara offers, so it behaves like OpenPara.
        The settings are asked about once; the add-on offer is made again at the next start when an install did not work (it is done once the add-ons are
        installed or the offer is declined).  The add-ons can always be installed later in File > Add-ons."""
        import playground
        if os.environ.get("OPARA_NO_UPDATE") or not playground.first_run_pending():
            return
        copied = []
        names = playground.copyable_settings() if playground.settings_offer_pending() else []
        playground.mark_settings_offered()                    # the settings are asked about once, whatever the answer
        if names:
            r = QMessageBox.question(self, "Welcome to the Playground",
                                     "This is a separate copy of OpenPara for trying the next version, with its own settings.\n\nCopy your settings and material "
                                     f"library from OpenPara so it feels the same? ({len(names)} file(s); OpenPara's own files are not changed.)")
            if r == QMessageBox.StandardButton.Yes:
                copied = playground.copy_settings()
        todo = playground.addons_to_offer()
        installed = False
        if not todo:
            playground.record_addon_offer(True)
        else:
            lst = ", ".join(addons.info(a)["name"] for a in todo)
            again = ("Last time the download did not work, so this is offered again. (If it keeps failing, File > Add-ons shows the reason.)\n\n"
                     if playground.last_offer_failed() else "")
            r = QMessageBox.question(self, "Add-ons",
                                     again + f"OpenPara offers these add-ons: {lst}.\n\nInstall them here too, so the Playground can do the same things? This downloads them "
                                     "from GitHub (the Annotator brings the AI packages and is a few hundred MB, so it may take a few minutes) and needs an internet "
                                     "connection.\n\nIf you choose No, you can install them later in File > Add-ons.")
            if r == QMessageBox.StandardButton.Yes:
                import addons_dialog
                finished = True
                for a in todo:
                    if not addons_dialog.install_with_progress(self, a):
                        finished = not addons_dialog.last_failed      # a cancel is an answer; a failure is not: the offer comes back at the next start
                        break
                    installed = True
                self.addons_changed()
                playground.record_addon_offer(finished)
            else:
                playground.record_addon_offer(True)
        if copied:
            r = QMessageBox.question(self, "Settings copied", "Restart now so the copied settings are used?")
            if r == QMessageBox.StandardButton.Yes:
                self.restart_program()

    def addons_changed(self):
        """Menus and buttons that depend on an add-on follow it: the core is told again which add-ons are there, the menus are rebuilt."""
        addons.register_extensions(ext)
        self.build_menus()
        self.start.refresh()                              # the start page offers what the installed add-ons offer
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if hasattr(w, "update_all") and hasattr(w, "refresh_tree"):
                try:
                    w.refresh_tree()
                except Exception:
                    pass

    def addons_dialog(self):
        import addons_dialog
        addons_dialog.AddonsDialog(self).exec()

    def add_render(self):
        """A Visualize tab for the part or assembly that is on screen, saved or not (or for the model of the Visualize tab that is on screen).
        With nothing to show - no part on screen, or a part without a solid yet - the tab opens on its guidance page, which offers the import."""
        if not self.need_addon("render", "A render"):
            return None
        import render_studio
        src = self.cur()
        if isinstance(src, render_studio.RenderStudio):
            src = src.original()[1] if src.original()[0] == "tab" else None
        is_asm = src is not None and hasattr(src, "asm")
        is_part = isinstance(src, pm_app.MainWindow)
        try:
            if not (is_asm or is_part) or not render_studio.rs.bodies_from_widget(src):
                w = render_studio.RenderStudio(shell=self)
                w.candidate = src if (is_asm or is_part) else None
                if is_asm or is_part:
                    w.statusBar().showMessage("There is no solid to show yet: add a feature to the part (or a part to the assembly), then Import part or assembly...")
            else:
                with self.busy("Opening Visualize"):
                    w = render_studio.RenderStudio(shell=self, src_widget=src)
        except Exception as ex:
            import traceback
            log_error(f"Could not start Visualize:\n{traceback.format_exc()}")
            QMessageBox.warning(self, "Visualize", f"Could not start Visualize: {ex}\n\nThe details are in Help > Show the error log.")
            return None
        return self.add_tab(w)

    def new_addon_tab(self, kind, path=None, title=None):
        """A document tab of an add-on (File > New <label>, or opening one of its files / project folders).  The add-on's manifest says how:
        module + factory (or class), the arguments to give it (host, path, quiet, threaded), and whether the tab needs w.host."""
        spec = addons.tab_kinds().get(kind)
        if spec is None:
            return None
        import importlib
        ctx = {"host": self, "path": path, "quiet": False, "threaded": True}
        with self.busy("Opening " + (os.path.basename(path.rstrip("/\\")) if path else "a new " + spec.get("short", spec.get("label", kind)))):
            return self._new_addon_tab(spec, kind, path, title, ctx, importlib)

    def _new_addon_tab(self, spec, kind, path, title, ctx, importlib):
        try:
            mod = importlib.import_module(spec["module"])
            if spec.get("factory"):
                w = getattr(mod, spec["factory"])(*[ctx[k] for k in spec.get("args", [])])
            else:
                w = getattr(mod, spec["class"])(*[ctx[k] for k in spec.get("args", [])], **{k: ctx[k] for k in spec.get("kwargs", [])})
            if spec.get("set_host"):
                w.host = self
            w.kind = kind
        except Exception as ex:
            import traceback
            log_error(f"Could not start {spec.get('label', kind)} (add-on {spec.get('aid', '?')}):\n{traceback.format_exc()}")
            QMessageBox.warning(self, "Open", f"Could not start {spec.get('label', kind)}: {ex}\n\nThe details are in Help > Show the error log.")
            return None
        self.tab_counts[kind] = self.tab_counts.get(kind, 0) + 1
        name = title or (os.path.basename(path.rstrip("/\\")) if path else f"{spec.get('short', spec.get('label', kind))} {self.tab_counts[kind]}")
        if not callable(getattr(w, "title", None)):              # an add-on tab need not know how the tab strip names it
            w.title = lambda w=w, name=name: os.path.basename(w.path.rstrip("/\\")) if getattr(w, "path", None) else name
        return self.add_tab(w)

    def workbench_tab(self, ask=True):
        """The Workbench project that takes what is opened: the one on screen, else the first one open; with none open (and ask) a new one after a question.
        -> the tab or None."""
        import wb_tab
        cur = self.tabs.currentWidget()
        if isinstance(cur, wb_tab.WorkbenchTab):
            return cur
        for i in range(self.tabs.count()):
            if isinstance(self.tabs.widget(i), wb_tab.WorkbenchTab):
                return self.tabs.widget(i)
        if not ask:
            return None
        r = QMessageBox.question(self, "Workbench", "Simulations and their files live in a Workbench project, and none is open.\n\nStart a new Workbench project and put it in?")
        return self.new_addon_tab("workbench", None) if r == QMessageBox.StandardButton.Yes else None

    def open_in_workbench(self, path):
        """A simulation file or project folder that is opened (File > Open, a drop, Open Recent) becomes a block of the Workbench project (wb_import): its setup and
        results, nothing else - the geometry comes from a wire.  -> the Workbench tab, or None when it was not taken."""
        w = self.workbench_tab()
        if w is None:
            return None
        self.tabs.setCurrentWidget(w)
        return w if w.import_file(path) is not None else None

    def open_project_folder_dialog(self):
        import recent
        folder = QFileDialog.getExistingDirectory(self, "Open Project Folder", recent.last_folder())
        if folder:
            self.open_project_folder(folder)

    def open_project_folder(self, folder):
        """Open a project folder in the tab of the add-on that handles it (found from the marker file in it); None, with a message, when none does."""
        import json
        folder = os.path.abspath(folder.rstrip("/\\") or folder)
        for kind, spec in addons.tab_kinds().items():
            pf = spec.get("project_folder")
            mk = os.path.join(folder, (pf or {}).get("marker", "project.json"))
            if not pf or not os.path.isfile(mk):
                continue
            try:
                fmt = json.load(open(mk, encoding="utf-8")).get("format")
            except Exception:
                fmt = None
            if pf.get("format") in (None, fmt):                # a spec without a format is recognised by its marker file alone
                i = self.find_tab(folder)
                if i is not None:
                    self.tabs.setCurrentIndex(i)
                    return self.tabs.widget(i)
                if addons.in_workbench(kind) and not is_workspace_path(folder):
                    return self.open_in_workbench(folder)
                return self.new_addon_tab(kind, folder)
        aid = addons.project_hint(folder)
        if aid and not self._project_hint_busy:
            name = addons.info(aid)["name"]
            r = QMessageBox.question(self, "Open Project Folder",
                                     f"{os.path.basename(folder)} looks like a project of the '{name}' add-on, which is not installed.\n\nInstall it now? This "
                                     "downloads it from GitHub and needs an internet connection.")
            if r == QMessageBox.StandardButton.Yes:
                import addons_dialog
                if addons_dialog.install_with_progress(self, aid):
                    self.addons_changed()
                    self._project_hint_busy = True
                    try:
                        return self.open_project_folder(folder)
                    finally:
                        self._project_hint_busy = False
            return None
        QMessageBox.information(self, "Open Project Folder", f"{os.path.basename(folder)} is not a project that an installed add-on can open.")
        return None

    def new_part(self, demo=False):
        with self.busy("Opening a new part"):
            w = pm_app.MainWindow()
            if not demo:
                w.doc = pm.Document()
                w.update_all(fit=True)
                w.saved_json = w.doc.to_json()
            return self.add_tab(w)

    def new_assembly(self):
        import assembly
        with self.busy("Opening a new assembly"):
            return self.add_tab(assembly.AssemblyWindow(shell=self))

    def import_step(self):
        import exchange_dialog
        exchange_dialog.run_import(self)

    def open_filter(self):
        """The file-type filter of File > Open: parts, assemblies, STEP files (they open as a new part, like File > Import STEP), what the active add-ons open themselves, and the files of add-ons the program
        opens through them (.gpr render files; simulation projects are folders, opened with File > Open Project Folder) whenever that add-on is available (installed, or one click away)."""
        extra = sorted({t for sp in addons.tab_kinds().values() for t in sp.get("file_types", [])})
        own = [(ext, label) for ext, (aid, label) in addons.OPENABLE.items() if aid in addons.known() and ext not in extra]
        every = ["*.gpd", "*.gpa", "*.step", "*.stp"] + ["*" + t for t in extra] + ["*" + e for e, _ in own]
        parts = ["All supported files (" + " ".join(every) + ")", "Part (*.gpd)", "Assembly (*.gpa)", "STEP (*.step *.stp)"]
        parts += [f"{label} (*{ext})" for ext, label in own]
        return ";;".join(parts)

    def open_dialog(self):
        import recent
        files, _ = QFileDialog.getOpenFileNames(self, "Open", recent.last_folder(), self.open_filter())
        for f in files:
            self.open_path(f)

    def open_sketches(self):
        """The open part tabs that have a sketch, for any add-on that imports one:
        [{"title": tab name, "tab": widget, "doc": the part's JSON text, "sketches": [(feature id, sketch name), ...]}]."""
        out = []
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            d = getattr(w, "doc", None)
            feats = getattr(d, "features", None)
            if not feats or not callable(getattr(d, "to_json", None)):
                continue
            sk = [(f["id"], f["name"]) for f in feats if f["kind"] == "sketch"]
            if sk:
                t = self.tabs.tabText(i)
                out.append({"title": t[:-2] if t.endswith(" *") else t, "tab": w, "doc": d.to_json(), "sketches": sk})
        return out

    def find_tab(self, path):
        norm = os.path.normcase(os.path.abspath(path))
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if getattr(w, "path", None) and os.path.normcase(os.path.abspath(w.path)) == norm:
                return i
        return None

    def open_path(self, path):
        import exchange_dialog
        if exchange_dialog.is_step(path) and os.path.isfile(path):
            r = exchange_dialog.run_import(self, path)           # a STEP file is not edited in place: it opens as a new, unsaved part (the questions and the
            return r[0] if isinstance(r, list) and r else r      # busy card are this flow's own)
        i = self.find_tab(path)
        if i is not None:
            self.tabs.setCurrentIndex(i)
            return self.tabs.widget(i)
        w = self.adopted_by_tab(path)
        if w is not None:
            return w
        with self.busy("Opening " + os.path.basename(path)):
            return self._open_path(path)

    def adopted_by_tab(self, path):
        """A tab that holds several documents of its own (the PDF editor) may take a file that is opened from anywhere, as one more document of its
        own, instead of the program opening a second tab of that kind: tab.adopt_path(path) -> True when it took it.  -> that tab, else None."""
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            fn = getattr(w, "adopt_path", None)
            if not callable(fn):
                continue
            try:
                if fn(path):
                    self.tabs.setCurrentIndex(i)
                    return w
            except Exception:                           # noqa: BLE001 - a tab that cannot take the file leaves it to the program
                import traceback
                log_error("A tab could not take " + path + ":\n" + traceback.format_exc())
        return None

    def _open_path(self, path):
        spec = next((sp for sp in addons.tab_kinds().values() if path.lower().endswith(tuple(sp.get("file_types", [])) or ("\0",))), None)
        if spec is not None:
            return self.new_addon_tab(next(k for k, v in addons.tab_kinds().items() if v is spec or v == spec), path)
        if os.path.isdir(path):
            return self.open_project_folder(path)
        if path.lower().endswith(".gpa"):
            import assembly
            w = assembly.AssemblyWindow(path, shell=self)
        else:
            w = pm_app.MainWindow(path)
        return self.add_tab(w)

    def open_part(self, path):
        """Edit Component: show the part in its tab (opening it when needed)."""
        return self.open_path(path)

    def part_doc(self, path):
        """The live Document of a part that is open in a tab (so an assembly sees edits at once), else None."""
        i = self.find_tab(path)
        if i is None:
            return None
        w = self.tabs.widget(i)
        return getattr(w, "doc", None) if isinstance(w, pm_app.MainWindow) else None

    TITLE_DUTY = 0.03           # the timer's "has it changed?" test may take at most this share of the time, however big the document is

    def tick_titles(self):
        """What the timer does: the star after the name of the tab ON SCREEN.  The test costs time that grows with the size of the document, so
        it is skipped during a drag or a dialog, and spaced out so that it never takes more than TITLE_DUTY of the time.  The other tabs are
        looked at when a tab is switched to or a file is saved (refresh_titles)."""
        now = time.monotonic()
        if now < self._title_next:
            return
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton or QApplication.activeModalWidget() is not None:
            self._title_next = now + 0.5
            return
        t0 = time.perf_counter()
        i = self.tabs.currentIndex()
        if i >= 0:
            self.refresh_titles(only=i)
        cost = time.perf_counter() - t0
        self._title_next = now + cost * (1.0 / self.TITLE_DUTY - 1.0)

    def refresh_titles(self, only=None):
        for i in (range(self.tabs.count()) if only is None else [only]):
            w = self.tabs.widget(i)
            try:
                t = w.title() + (" *" if self.unsaved(w) else "")
            except Exception:
                t = w.title()
            if self.tabs.tabText(i) != t:
                self.tabs.setTabText(i, t)
            p = getattr(w, "path", None)
            if isinstance(p, str) and p:                  # hovering a tab says what it is and where its file is
                tip = (self.kind_label(w) + "\n" if self.kind_label(w) else "") + p
                if self.tabs.tabToolTip(i) != tip:
                    self.tabs.setTabToolTip(i, tip)
            self.note_recent(w)                           # a document saved under a (new) name, a project folder just made
        self.update_window()
        self.save_session()

    def close_tab(self, i):
        w = self.tabs.widget(i)
        if w is None:
            return False
        for d in self.dependents(w):                     # e.g. the parametric study of a simulation: it cannot live without its simulation tab
            if not self.close_tab(self.tabs.indexOf(d)):
                return False
        i = self.tabs.indexOf(w)
        if not self.confirm_close(w):
            return False
        p = getattr(w, "path", None)
        if isinstance(p, str) and p and os.path.exists(p) and not getattr(w, "no_session", False) and not is_workspace_path(p):
            self.closed.append(p)                         # Window > Reopen closed tab (not an editor a Workbench project made: its file is a temporary one)
            del self.closed[:-20]
        self.tabs.removeTab(i)
        self.autosave.keeper.forget(w)                    # saved or discarded: the recovery copy of the tab is not needed any more
        if hasattr(w, "shutdown"):
            try:
                w.shutdown()
            except Exception:
                pass
        w.deleteLater()
        self.show_stack()
        self.update_window()
        self.save_session()
        return True

    def confirm_exit(self):
        """Before the program closes: tabs with work running are asked first; then ONE question for all the documents with unsaved changes
        (Save All / Discard / Cancel) instead of one question per document.  A single unsaved document gets the usual question."""
        tabs = [self.tabs.widget(i) for i in range(self.tabs.count())]
        for w in tabs:
            ask = getattr(w, "can_close", None)
            if callable(ask) and not ask():
                return False
        self.read_back_projects()
        dirty = [w for w in tabs if self.project_of(w) is None and self.tab_dirty(w)]       # (the editors of a project's blocks are saved with the project)
        if len(dirty) == 1:
            return self.confirm_close(dirty[0], asked=True)
        if len(dirty) > 1:
            names = "\n".join("   " + w.title() for w in dirty[:12]) + (f"\n   ... and {len(dirty) - 12} more" if len(dirty) > 12 else "")
            r = QMessageBox.question(self, "Exit", f"{len(dirty)} documents have unsaved changes:\n\n{names}\n\nSave them before closing?",
                                     QMessageBox.StandardButton.SaveAll | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
            if r == QMessageBox.StandardButton.Cancel:
                return False
            if r == QMessageBox.StandardButton.SaveAll:
                for w in dirty:
                    if not getattr(w, "path", None):
                        self.tabs.setCurrentWidget(w)
                    if not self.save_widget(w):
                        return False                      # a save that was cancelled or failed keeps the program open
        return True

    def is_open(self, w):
        """True when `w` is one of the open tabs.  Safe for a tab that was closed (Qt deletes it; touching a deleted tab raises): add-ons use
        this before they reuse a tab they remembered."""
        try:
            return w is not None and self.tabs.indexOf(w) >= 0
        except RuntimeError:
            return False

    def dependents(self, w):
        """The open tabs that say they belong to tab `w` (a tab of an add-on may offer  depends_on() -> the tab it cannot live without)."""
        out = []
        for i in range(self.tabs.count()):
            t = self.tabs.widget(i)
            fn = getattr(t, "depends_on", None)
            try:
                if t is not w and callable(fn) and fn() is w:
                    out.append(t)
            except Exception:
                pass
        return out

    def confirm_close(self, w, asked=False):
        ask = getattr(w, "can_close", None)               # a tab with work running in the background asks for itself
        if not asked and callable(ask) and not ask():
            return False
        owner = self.project_of(w)
        if owner is not None:                             # the editor of a block: what it holds goes into the project now, and the project asks about saving
            try:
                owner.sync_editors()
            except Exception:                             # noqa: BLE001
                pass
            return True
        dirty = self.tab_dirty(w)
        if not dirty:
            return True
        r = QMessageBox.question(self, "Close", f"Save changes to {w.title()}?",
                                 QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
        if r == QMessageBox.StandardButton.Cancel:
            return False
        if r == QMessageBox.StandardButton.Save:
            return bool(w.save())
        return True

    def closeEvent(self, ev):
        if not self.confirm_exit():
            ev.ignore()
            return
        self.autosave.timer.stop()                        # (nothing is looked at, saved or copied from here on)
        self.autosave.keeper.forget_all()                 # the person has decided (saved or discarded) about every tab: no recovery copy is left behind
        import recovery
        recovery.flush(5.0)
        for i in range(self.tabs.count()):
            if hasattr(self.tabs.widget(i), "shutdown"):
                try:
                    self.tabs.widget(i).shutdown()
                except Exception:
                    pass
        for i in range(self.tabs.count()):
            self.tabs.widget(i).saved_json = getattr(self.tabs.widget(i), "saved_json", None)
        unitctl.off_change(self.units_changed)
        unitctl.off_heat_change(self.heat_changed)
        self.save_window()
        self.save_session()
        self._session_on = False                          # the tabs go away with the window: that must not empty the list
        ev.accept()


ERROR_LOG = "gpd_error.log"


WORKSPACE_PREFIXES = ("opara_emb_", "opara_wb_")      # the temporary folders of an assembly's Edit Component and of a Workbench project


def is_workspace_path(p):
    """True for a file in one of those temporary folders: it is not the person's file, so it is never listed as recent or brought back with the session."""
    try:
        return any(seg.startswith(WORKSPACE_PREFIXES) for seg in os.path.abspath(p).replace("\\", "/").split("/"))
    except Exception:                                 # noqa: BLE001
        return False


def log_error(text):
    """Appends an error text to gpd_error.log in the data folder (Help > Show the error log)."""
    import datetime
    try:
        import paths
        with open(os.path.join(paths.user_dir(), ERROR_LOG), "a", encoding="utf-8") as fh:
            fh.write(f"--- {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n{text}\n")
    except OSError:
        pass


def error_log_tail(max_chars=60000):
    """The newest part of gpd_error.log ("" when there is none)."""
    try:
        import paths
        with open(os.path.join(paths.user_dir(), ERROR_LOG), encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return ""
    if len(text) > max_chars:
        text = text[-max_chars:]
        text = "(older entries left out)\n" + text[text.find("\n--- ") + 1:] if "\n--- " in text else text
    return text


def program_info():
    """One line that says which program this is (it goes on top of a copied error, so a report always carries the version)."""
    try:
        import platform
        import version
        on = [a for a in addons.known() if addons.is_active(a)]
        return (f"{channel.app_name()} {version.__version__}" + (f" ({channel.mode()} mode)" if channel.is_playground() else "")
                + f" - Python {platform.python_version()} on {platform.system()} {platform.release()} - add-ons: {', '.join(on) or 'none'}")
    except Exception:
        return channel.app_name()


class ErrorDialog(QDialog):
    """An error (or the error log) as text that can be read, selected and copied in one click, with the program version on top."""
    def __init__(self, parent=None, text=None, title="Error", head=None):
        super().__init__(parent)
        self.setWindowTitle(title if text is not None else "Error log")
        self.resize(760, 460)
        lay = QVBoxLayout(self)
        if text is None:
            text = error_log_tail()
            head = head or ("Errors the program caught, newest at the bottom (gpd_error.log in the data folder)." if text
                            else "No errors have been logged.")
        self.head = QLabel(head or "")
        self.head.setWordWrap(True)
        lay.addWidget(self.head)
        self.text = program_info() + "\n\n" + text if text else ""
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.view.setStyleSheet("font-family: Consolas, 'DejaVu Sans Mono', monospace; font-size: 11px;")
        self.view.setPlainText(self.text)
        self.view.moveCursor(self.view.textCursor().MoveOperation.End)
        self.view.setVisible(bool(self.text))
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        self.b_copy = QPushButton("Copy")
        self.b_copy.setEnabled(bool(self.text))
        self.b_copy.clicked.connect(self.copy)
        row.addWidget(self.b_copy)
        self.b_folder = QPushButton("Open the data folder")
        self.b_folder.clicked.connect(self.open_folder)
        row.addWidget(self.b_folder)
        self.note = QLabel("")
        self.note.setStyleSheet("color:#2e7d32;")
        row.addWidget(self.note)
        row.addStretch(1)
        self.b_close = QPushButton("Close")
        self.b_close.setDefault(True)
        self.b_close.clicked.connect(self.accept)
        row.addWidget(self.b_close)
        lay.addLayout(row)

    def copy(self):
        QApplication.clipboard().setText(self.text)
        self.note.setText("Copied - paste it into your message.")

    def open_folder(self):
        import paths
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(paths.user_dir()))


def show_error_text(parent, text, title="Error", head=None):
    """Shows an error text (None: the error log) in the copyable window.  Tests replace this function."""
    dlg = ErrorDialog(parent, text, title, head)
    dlg.exec()
    return dlg


def install_excepthook():
    """A Python error inside a button / menu handler would close a PyQt6 program at once; show it (and write it to gpd_error.log) instead."""
    import traceback

    showing = [False]

    def hook(et, ev, tb):
        text = "".join(traceback.format_exception(et, ev, tb))
        log_error(text)
        try:
            sys.stderr.write(text)
        except Exception:                                 # no console (pythonw.exe): the log and the window below carry it
            pass
        if showing[0]:                                   # an error while the error window is open (a redraw that keeps failing): logged, not stacked
            return
        showing[0] = True
        try:
            show_error_text(QApplication.activeWindow(), text, head="Something went wrong in the last action (the program keeps running).\n"
                            "Press Copy and send me the text; it is also kept in Help > Show the error log.")
        except Exception:
            pass
        finally:
            showing[0] = False
    sys.excepthook = hook


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    ico = os.path.join(os.path.dirname(os.path.abspath(__file__)), "OpenPara.ico")
    if os.path.exists(ico):
        from PyQt6.QtGui import QIcon
        app.setWindowIcon(QIcon(ico))
    install_excepthook()
    try:
        import netsafe
        netsafe.install()                                  # every download of this program (an add-on's own too) trusts Windows' certificate list plus the bundled one
    except Exception:                                      # noqa: BLE001 - never a reason not to start
        pass
    try:
        import updater
        updater.seed_tool()                                # an install updated inside the program gets the OpenPara Updater from the program folder
    except Exception:                                      # noqa: BLE001 - never a reason not to start
        pass
    pm_app.apply_theme(app)
    _step("Opening the window...", 0.92)
    shell = type("Shell", (*ext.SHELL_MIXINS, AppShell), {}) if ext.SHELL_MIXINS else AppShell     # add-ons may give the window helpers their tabs use
    w = shell(sys.argv[1:])
    w.show()
    if SPLASH is not None:
        SPLASH.finish(w)                              # the card goes away when the window is up
    w.updates.check_later()

    def after_start():
        if channel.safe_start():                           # the updater's "Start safely": no add-ons, no questions, the last tabs stay in the list for a normal start
            QMessageBox.information(w, channel.app_name(), "Safe start: every add-on is switched off and nothing was installed or updated in this run.\n\n"
                                    "To get them back, close the program and start it the normal way.")
            return
        w.offer_recovery()                                 # unsaved work that a crash left (a copy of it) is offered first, so that it can come back into the right tab ...
        w.restore_session()                                # ... the tabs of the last run (after an update) come back ...
        for fn in ext.hooks("shell.start"):                # ... an add-on may put a home tab of its own (the dev Workbench) ...
            try:
                fn(w)
            except Exception:                              # noqa: BLE001 - a home tab that cannot open never stops the start
                import traceback
                log_error("An add-on could not open its start tab:\n" + traceback.format_exc())
        QTimer.singleShot(2500, lambda: (w.report_addon_errors(), w.offer_first_run(), w.offer_addon_updates()))          # ... then one question after the other, never two at once
    QTimer.singleShot(300, after_start)
    QTimer.singleShot(4000, runstate.mark_ok)              # the window is up and the event loop has run for a few seconds: "started fine" (the updater waits for this)
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
