"""
dc_gate_dialog.py - File > Claude > Connect...: whether the door is open, the one-click extension for Claude Desktop, and (under "Other ways") the exact lines that connect Claude Code and
Claude Desktop by hand on this computer.

The extension (dc_gate_mcpb.py) is made here, on the person's computer, when they click: Claude Desktop installs it and signs in with the person's own Claude account - OpenPara never sees a
Claude credential.  The status line under the button counts the requests that Claude has made to the door since the dialog opened (or the button was clicked), so the person sees that it works.

The token is a password for the door: it is shown only here (and kept in the user folder, dc_gate.load_token); "New token" shuts out everything that had the old one (the extension does not
need it: it reads the door file, which is rewritten at once).
"""
import json
import os
import sys

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

import dc_gate_mcpb as MC
import dc_gate_tools as GT
import ui_kit

HERE = os.path.dirname(os.path.abspath(__file__))
CLAUDE_CODE_NOTE = ("Claude Code has to be installed first (if a terminal says that 'claude' is not recognized, it is not installed yet - see code.claude.com/docs). "
                    "Then paste this into a terminal once:")
DESKTOP_BY_HAND = ("Claude Desktop by hand (the button above is easier; this one needs the Python that OpenPara runs on) - add this to claude_desktop_config.json "
                   "(Settings > Developer > Edit Config), then quit Claude Desktop completely and open it again:")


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


def icon_png(px=512):
    """The picture of the extension (a page with a door, on a light tile) as PNG bytes; None when it cannot be made."""
    try:
        import dc_icons
        pm = QPixmap(px, px)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(ui_kit.BG))
        p.setPen(QPen(QColor(ui_kit.LINE), px * 0.012))
        p.drawRoundedRect(QRectF(px * 0.03, px * 0.03, px * 0.94, px * 0.94), px * 0.18, px * 0.18)
        p.translate(px * 0.12, px * 0.12)
        dc_icons.DRAWERS["claude"](p, px * 0.76)
        p.end()
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        ok = pm.save(buf, "PNG")
        buf.close()
        return bytes(ba) if ok and ba.size() > 0 else None
    except Exception:                                                # noqa: BLE001
        return None


class GateDialog(QDialog):
    def __init__(self, tab=None):
        super().__init__(tab)
        self.setWindowTitle("Let Claude use the open documents and workbooks")
        self.resize(720, 430)
        self.mcpb_file = None
        self.calls0 = GT.GATE.status()["calls"]
        v = QVBoxLayout(self)
        self.state = QLabel("")
        self.state.setWordWrap(True)
        v.addWidget(self.state)
        info = QLabel("Only programs on this computer can reach the door, and only with the token. A document or workbook is visible to Claude only while its 'Claude may' box (File tab of a document, Claude tab of a workbook) says "
                      "'Can read' or 'Can read and edit'. Claude's changes are one undo step each (Ctrl+Z).")
        info.setWordWrap(True)
        info.setStyleSheet(f"color:{ui_kit.MUTED};")
        v.addWidget(info)

        head = QLabel("<b>Claude Desktop</b> - the easy way")
        v.addWidget(head)
        steps = QLabel("1. Click the button. Claude Desktop opens its install window: click Install (once).<br>"
                       "2. Open a chat in Claude Desktop and ask: <i>Can you see my document?</i><br>"
                       "Claude Desktop signs in with your own Claude account; OpenPara never sees it. It works while OpenPara is running and a document or workbook is open to Claude.")
        steps.setWordWrap(True)
        v.addWidget(steps)
        row = QHBoxLayout()
        self.install_btn = QPushButton("Add to Claude Desktop…")
        self.install_btn.setToolTip("Makes the extension file for this computer and opens it with Claude Desktop.")
        self.install_btn.clicked.connect(self.install_extension)
        row.addWidget(self.install_btn)
        self.show_btn = QPushButton("Show the file")
        self.show_btn.setToolTip("Opens the folder that has the extension file (to drag it onto Claude Desktop by hand).")
        self.show_btn.clicked.connect(self.show_file)
        self.show_btn.hide()
        row.addWidget(self.show_btn)
        row.addStretch(1)
        v.addLayout(row)
        self.ext_status = QLabel("")
        self.ext_status.setWordWrap(True)
        v.addWidget(self.ext_status)
        self.ext_file = QLabel("")
        self.ext_file.setWordWrap(True)
        self.ext_file.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.ext_file.setStyleSheet(f"color:{ui_kit.MUTED};")
        self.ext_file.hide()
        v.addWidget(self.ext_file)

        self.more_btn = QPushButton("Other ways to connect (Claude Code, or Claude Desktop by hand)…")
        self.more_btn.setCheckable(True)
        self.more_btn.setFlat(True)
        self.more_btn.setStyleSheet(f"text-align:left; color:{ui_kit.ACCENT_DARK};")
        self.more_btn.toggled.connect(self.toggle_more)
        v.addWidget(self.more_btn)
        self.more = QWidget()
        mv = QVBoxLayout(self.more)
        mv.setContentsMargins(0, 0, 0, 0)
        self.cc_text = self.block(mv, CLAUDE_CODE_NOTE)
        self.cd_text = self.block(mv, DESKTOP_BY_HAND)
        self.more.hide()
        v.addWidget(self.more, 1)
        v.addStretch(1)

        row = QHBoxLayout()
        self.new_btn = QPushButton("New token…")
        self.new_btn.setToolTip("Makes a new password for the door. Claude Code has to be set up again with the new line; the Claude Desktop extension needs nothing.")
        self.new_btn.clicked.connect(self.renew)
        row.addWidget(self.new_btn)
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        row.addWidget(close)
        v.addLayout(row)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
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

    # ------------------------------------------------------------------------------------------------------------------------------------------------ what it says
    def tick(self):
        """The door's state and the line under the button (every second while the dialog is shown)."""
        st = GT.GATE.status()
        if st["running"]:
            self.state.setText(f"The door is OPEN at {st['url']}: {st['documents']} document(s) and workbook(s) are open to Claude; {st['calls']} request(s) answered since it opened.")
        else:
            self.state.setText("The door is SHUT: no document or workbook is open to Claude. Set its 'Claude may' box to 'Can read' or 'Can read and edit' to open it. "
                               "The lines below are the same either way.")
        calls = st["calls"]
        if calls < self.calls0:                                       # the door was shut and opened again: its count started again
            self.calls0 = 0
        n = calls - self.calls0
        if not st["running"]:
            text, colour = "Waiting for Claude. The door is shut: set a document's or workbook's 'Claude may' box (File tab or Claude tab) to 'Can read' first.", ui_kit.WARN
        elif n <= 0:
            text, colour = "Waiting for Claude… Once the extension is installed, ask Claude in a chat: \"Can you see my document?\" (or \"my workbook\")", ui_kit.MUTED
        else:
            text, colour = f"Connected: Claude has used the door {n} time(s).", ui_kit.GOOD
        self.ext_status.setText(text)
        self.ext_status.setStyleSheet(f"color:{colour};")

    def refresh(self):
        self.tick()
        st = GT.GATE.status()
        tp, dp = GT.GATE.paths()
        token = GT.GATE.get_token()
        url = st["url"] or f"http://127.0.0.1:{GT.GATE.port}/mcp"
        cc, cd = lines_for(url, token, dp)
        self.cc_text.setPlainText(cc)
        self.cd_text.setPlainText(cd)

    def showEvent(self, e):                                           # noqa: N802
        super().showEvent(e)
        self.timer.start()

    def hideEvent(self, e):                                           # noqa: N802
        self.timer.stop()
        super().hideEvent(e)

    def toggle_more(self, on):
        self.more.setVisible(on)
        self.resize(self.width(), 760 if on else 430)

    # ------------------------------------------------------------------------------------------------------------------------------------------------ the extension
    def open_path(self, path):
        """Opens a file or folder the way the system does (Claude Desktop opens a .mcpb); a test replaces this."""
        return QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def install_extension(self):
        tp, dp = GT.GATE.paths()
        dest = os.path.join(os.path.dirname(dp), MC.FILE_NAME)
        try:
            MC.build(dest, dp, icon_png=icon_png())
        except (OSError, ValueError) as ex:
            QMessageBox.warning(self, "Claude Desktop", f"The extension file could not be made: {ex}")
            return False
        self.mcpb_file = dest
        self.calls0 = GT.GATE.status()["calls"]
        self.open_path(dest)
        self.ext_file.setText(f"The extension file is {dest}. Claude Desktop should now show its install window. If it does not, drag the file onto the Claude Desktop window, "
                              f"or in Claude Desktop choose Settings > Extensions > Advanced settings > Install Extension… and pick the file.")
        self.ext_file.show()
        self.show_btn.show()
        self.tick()
        return True

    def show_file(self):
        if self.mcpb_file:
            self.open_path(os.path.dirname(self.mcpb_file))

    def renew(self):
        r = QMessageBox.question(self, "New token", "Make a new token? Claude Code will stop working until it is set up again with the new line (the Claude Desktop extension keeps working).",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if r == QMessageBox.StandardButton.Yes:
            GT.GATE.new_token()
            self.refresh()
