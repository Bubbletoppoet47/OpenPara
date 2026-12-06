"""lidar_diag_dialog.py - the window of the LiDAR network's diagnostic report (lidar_diag): the text a training run kept in the model file, to read here, copy all of (to paste into a chat)
or save as a text file in a place the person chooses (for a report).  The text is plain and monospaced, one line per row of every table, so it pastes and prints as it looks here.
"""
import os

from PyQt6.QtCore import QStandardPaths
from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtWidgets import QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

SAVE_FILTER = "Text file (*.txt);;All files (*)"


def suggested_name(model_path):
    """The file name offered when saving: the model file's name and '_diagnostic.txt'."""
    stem = os.path.splitext(os.path.basename(str(model_path or "")))[0] or "lidar"
    return stem + "_diagnostic.txt"


class LidarDiagnosticDialog(QDialog):
    """The text of one network's diagnostic, with Copy all, Save as... and Close."""

    def __init__(self, parent, text, model_path=None):
        super().__init__(parent)
        self.text = str(text or "")
        self.model_path = model_path
        self.setWindowTitle("LiDAR network diagnostic" + (f" - {os.path.basename(str(model_path))}" if model_path else ""))
        self.resize(1000, 700)
        lines = len(self.text.splitlines())
        intro = QLabel(f"{lines:,} lines. After a full training: Copy all and paste it into the chat, or Save as to keep it as a text file for a report. "
                       "The numbers are those of the best epoch's network, the one the model file holds.")
        intro.setWordWrap(True)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.view.setFont(font)
        self.view.setPlainText(self.text)
        self.copy_btn = QPushButton("Copy all")
        self.copy_btn.setToolTip("Puts the whole report on the clipboard, to paste into the chat.")
        self.copy_btn.clicked.connect(lambda _c=False: self.copy_all())
        self.save_btn = QPushButton("Save as...")
        self.save_btn.setToolTip("Saves the whole report as a text file where you choose.")
        self.save_btn.clicked.connect(lambda _c=False: self.save_as())
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.copy_btn)
        row.addWidget(self.save_btn)
        row.addWidget(self.note, 1)
        row.addWidget(close)
        col = QVBoxLayout(self)
        col.addWidget(intro)
        col.addWidget(self.view, 1)
        col.addLayout(row)

    def copy_all(self):
        """The whole text on the clipboard.  -> the number of characters copied."""
        QApplication.clipboard().setText(self.text)
        self.note.setText(f"Copied {len(self.text.splitlines()):,} lines to the clipboard.")
        return len(self.text)

    def _pick_path(self):
        """The file the person chooses ('' when they cancel); a method of its own so that a test can answer it."""
        start = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or ""
        path, _ = QFileDialog.getSaveFileName(self, "Save the diagnostic as a text file", os.path.join(start, suggested_name(self.model_path)), SAVE_FILTER)
        return path

    def save_as(self, path=None):
        """Asks where (unless `path` is given), then writes the text there as UTF-8.  -> the path written, or None (cancelled, or it could not be written: the note beside the buttons says why)."""
        path = path or self._pick_path()
        if not path:
            return None
        if not os.path.splitext(path)[1]:
            path += ".txt"
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(self.text)
        except OSError as e:
            self.note.setText(f"Could not save: {e}")
            return None
        self.note.setText(f"Saved {len(self.text.splitlines()):,} lines to {path}")
        return path
