"""qtk.py - the small Qt helpers the annotator window uses (message boxes, simple input dialogs, thread hand-over, key names).

Everything the old Tk version did with messagebox / simpledialog / filedialog / root.after / key events is here in one place.
"""
import os

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QKeySequence
from PyQt6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

import hotkeys as hk


# ------------------------------------------------------------------ message boxes (parent = a widget or None)
def info(parent, title, text):
    QMessageBox.information(parent, title, text)


def warn(parent, title, text):
    QMessageBox.warning(parent, title, text)


def error(parent, title, text):
    QMessageBox.critical(parent, title, text)


def yesno(parent, title, text, default_no=False):
    B = QMessageBox.StandardButton
    r = QMessageBox.question(parent, title, text, B.Yes | B.No, B.No if default_no else B.Yes)
    return r == B.Yes


# ------------------------------------------------------------------ input dialogs; None = cancelled
def ask_string(parent, title, label, initial=""):
    s, ok = QInputDialog.getText(parent, title, label, text=initial)
    return s if ok else None


def ask_int(parent, title, label, initial=1, minimum=1, maximum=1_000_000):
    v, ok = QInputDialog.getInt(parent, title, label, initial, minimum, maximum)
    return v if ok else None


def ask_float(parent, title, label, initial=0.0, minimum=0.0, maximum=1.0, decimals=3):
    v, ok = QInputDialog.getDouble(parent, title, label, initial, minimum, maximum, decimals)
    return v if ok else None


def ask_dir(parent, title, initial=None):
    d = QFileDialog.getExistingDirectory(parent, title, initial or "")
    return os.path.normpath(d) if d else None


def dirs_dialog(parent, title, initial=None):
    """A folder picker in which several folders can be picked at once (Ctrl-click, Shift-click).  Windows' own folder picker takes one folder only, so this is Qt's own dialog
    with extended selection switched on in both of its lists (the way Qt allows it).  Not shown yet: dlg.exec() shows it, dlg.selectedFiles() holds what was picked."""
    from PyQt6.QtWidgets import QAbstractItemView, QListView, QTreeView
    dlg = QFileDialog(parent, title, initial or "")
    dlg.setFileMode(QFileDialog.FileMode.Directory)
    dlg.setOption(QFileDialog.Option.ShowDirsOnly, True)
    dlg.setOption(QFileDialog.Option.DontUseNativeDialog, True)
    for view in dlg.findChildren(QListView) + dlg.findChildren(QTreeView):
        if view.objectName() in ("listView", "treeView"):                      # the dialog's two file lists (not the side bar, not the completer's)
            view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    return dlg


def picked_dirs(dlg):
    """The folders picked in a dirs_dialog, sorted, each once, only those that are folders."""
    return sorted({os.path.normpath(p) for p in dlg.selectedFiles() if os.path.isdir(p)})


def ask_dirs(parent, title, initial=None):
    """One or more folders ([] when cancelled): Ctrl-click and Shift-click pick several."""
    dlg = dirs_dialog(parent, title, initial)
    if dlg.exec() != int(QFileDialog.DialogCode.Accepted):
        return []
    return picked_dirs(dlg)


def ask_files(parent, title, pattern):
    files, _ = QFileDialog.getOpenFileNames(parent, title, "", pattern)
    return [os.path.normpath(f) for f in files]


# ------------------------------------------------------------------ work from other threads: post(fn) runs fn in the GUI thread
class Poster(QObject):
    call = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(lambda fn: fn())

    def __call__(self, fn):
        self.call.emit(fn)


def later(ms, fn):
    QTimer.singleShot(ms, fn)


# ------------------------------------------------------------------ keys: stored text ("d", "Delete", "Ctrl+z", "Left" ...) <-> Qt
_TO_QT = {"Delete": "Del", "BackSpace": "Backspace", "Return": "Return", "Prior": "PgUp", "Next": "PgDown", "space": "Space",
          "plus": "+", "Escape": "Esc"}
_FROM_QT = {"Del": "Delete", "Backspace": "BackSpace", "Return": "Return", "Enter": "Return", "PgUp": "Prior", "PgDown": "Next",
            "Space": "space", "Esc": "Escape"}
_MODIFIER_KEYS = {Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_AltGr, Qt.Key.Key_CapsLock,
                  Qt.Key.Key_NumLock, Qt.Key.Key_ScrollLock, Qt.Key.Key_Super_L, Qt.Key.Key_Super_R}


def to_qt_sequence(binding):
    """QKeySequence for a stored shortcut."""
    mods, key = hk.split(binding)
    k = _TO_QT.get(key, key.upper() if len(key) == 1 and key.isalpha() else key)
    parts = [{"Ctrl": "Ctrl", "Shift": "Shift", "Alt": "Alt"}.get(m, m) for m in mods]
    return QKeySequence("+".join(parts + [k]))


def from_qt_event(ev):
    """The stored text for a QKeyEvent, or None for a bare modifier key (wait for the real key)."""
    if ev.key() in _MODIFIER_KEYS or ev.key() == 0:
        return None
    name = QKeySequence(ev.key()).toString()
    if not name:
        return None
    key = _FROM_QT.get(name, name)
    if len(key) == 1 and key.isalpha():
        key = key.lower()
    M = Qt.KeyboardModifier
    mods = []
    if ev.modifiers() & M.ControlModifier:
        mods.append("Ctrl")
    if (ev.modifiers() & M.ShiftModifier) and (len(key) > 1 or key.isalpha()):
        mods.append("Shift")
    return "+".join(mods + [key])
