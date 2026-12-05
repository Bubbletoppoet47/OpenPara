"""
dc_gate_dialog.py - File > Claude > Connect...: whether the door is open, and the exact lines that connect Claude Code and Claude Desktop to it on this computer.

The token is a password for the door: it is shown only here (and kept in the user folder, dc_gate.load_token); "New token" shuts out everything that had the old one.
"""
import json
import os
import sys

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout

import dc_gate_tools as GT
import ui_kit

HERE = os.path.dirname(os.path.abspath(__file__))


def python_exe():
    try:
        import paths
        return paths.python_exe()
    except Exception:                                                # noqa: BLE001
        return sys.executable or "python"


def lines_for(url, token, door_file):
    """-> (the Claude Code command, the Claude Desktop JSON) for this computer."""
    cc = f'claude mcp add --transport http openpara-documents {url} --header "Authorization: Bearer {token}"'
    cd = json.dumps({"mcpServers": {"openpara-documents": {"command": python_exe(), "args": [os.path.join(HERE, "dc_gate_bridge.py"), "--door", door_file]}}}, indent=2)
    return cc, cd


class GateDialog(QDialog):
    def __init__(self, tab=None):
        super().__init__(tab)
        self.setWindowTitle("Let Claude use the open documents")
        self.resize(720, 560)
        v = QVBoxLayout(self)
        self.state = QLabel("")
        self.state.setWordWrap(True)
        v.addWidget(self.state)
        info = QLabel("Only programs on this computer can reach the door, and only with the token. A document is visible to Claude only while its 'Claude may' box (File tab) says "
                      "'Can read' or 'Can read and edit'. Claude's changes are one undo step each (Ctrl+Z).")
        info.setWordWrap(True)
        info.setStyleSheet(f"color:{ui_kit.MUTED};")
        v.addWidget(info)
        self.cc_text = self.block(v, "Claude Code (on this computer) - paste this into a terminal once:")
        self.cd_text = self.block(v, "Claude Desktop - add this to claude_desktop_config.json (Settings > Developer > Edit Config), then quit Claude Desktop completely and open it again:")
        row = QHBoxLayout()
        self.new_btn = QPushButton("New token…")
        self.new_btn.setToolTip("Makes a new password for the door. Everything that was set up with the old one has to be set up again.")
        self.new_btn.clicked.connect(self.renew)
        row.addWidget(self.new_btn)
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        row.addWidget(close)
        v.addLayout(row)
        self.refresh()

    def block(self, v, title):
        lab = QLabel(title)
        lab.setWordWrap(True)
        v.addWidget(lab)
        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        f = QFont("Consolas")
        f.setStyleHint(QFont.StyleHint.Monospace)
        box.setFont(f)
        v.addWidget(box, 1)
        cp = QPushButton("Copy")
        cp.clicked.connect(lambda _c=False, b=box: QApplication.clipboard().setText(b.toPlainText()))
        h = QHBoxLayout()
        h.addWidget(cp)
        h.addStretch(1)
        v.addLayout(h)
        return box

    def refresh(self):
        st = GT.GATE.status()
        tp, dp = GT.GATE.paths()
        token = GT.GATE.get_token()
        url = st["url"] or f"http://127.0.0.1:{GT.GATE.port}/mcp"
        if st["running"]:
            self.state.setText(f"The door is OPEN at {st['url']}: {st['documents']} document(s) are open to Claude; {st['calls']} request(s) answered since it opened.")
        else:
            self.state.setText("The door is SHUT: no document is open to Claude. Set a document's 'Claude may' box to 'Can read' or 'Can read and edit' to open it. "
                               "The lines below are the same either way.")
        cc, cd = lines_for(url, token, dp)
        self.cc_text.setPlainText(cc)
        self.cd_text.setPlainText(cd)

    def renew(self):
        r = QMessageBox.question(self, "New token", "Make a new token? Claude Code and Claude Desktop will stop working until they are set up again with the new lines.",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if r == QMessageBox.StandardButton.Yes:
            GT.GATE.new_token()
            self.refresh()
