"""a2d_panels.py - the column on the left of the 2D Assembly window: the Outline (the models, the bodies with what is left free of them, the relations) and the Details of what is picked
(a body: its name, the side it is seen from, where it is, whether it is fixed; a relation: what it ties, its number).  Both talk to the window (a2d_tab.Assembly2DTab) and know nothing else.
"""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QLabel, QLineEdit, QPushButton, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import a2d_icons as I
import a2d_model as M

ROLE = Qt.ItemDataRole.UserRole
RED = QColor("#d6453d")
GREY = QColor("#7a869c")


class OutlinePanel(QTreeWidget):
    """Models / Bodies / Relations.  A click on a body or a relation picks it in the window; Delete takes it away; the right click is the window's menu."""

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self.setHeaderHidden(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.itemSelectionChanged.connect(self.on_select)
        self.customContextMenuRequested.connect(lambda pt: tab.outline_menu(self.pick_of(self.itemAt(pt)), self.viewport().mapToGlobal(pt)))
        self.groups = {}
        self._quiet = False
        for key, label in (("models", "Models"), ("bodies", "Bodies"), ("relations", "Relations")):
            g = QTreeWidgetItem([label])
            g.setFlags(Qt.ItemFlag.ItemIsEnabled)
            f = g.font(0)
            f.setBold(True)
            g.setFont(0, f)
            self.addTopLevelItem(g)
            g.setExpanded(True)
            self.groups[key] = g

    @staticmethod
    def pick_of(item):
        return item.data(0, ROLE) if item is not None else None

    def on_select(self):
        if self._quiet:
            return
        its = self.selectedItems()
        pk = self.pick_of(its[0]) if its else None
        self.tab.on_outline_pick(pk)

    def select(self, pick):
        """Show `pick` ((kind, id) or None) as the picked row, without telling the window."""
        self._quiet = True
        try:
            self.clearSelection()
            if pick is not None:
                for g in self.groups.values():
                    for i in range(g.childCount()):
                        if g.child(i).data(0, ROLE) == pick:
                            g.child(i).setSelected(True)
                            self.scrollToItem(g.child(i))
        finally:
            self._quiet = False

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            its = self.selectedItems()
            if its and self.pick_of(its[0]) is not None:
                self.tab.delete_pick(self.pick_of(its[0]))
                ev.accept()
                return
        super().keyPressEvent(ev)

    def rebuild(self):
        a, tab = self.tab.a, self.tab
        rep = a.report()
        sel = self.pick_of(self.selectedItems()[0]) if self.selectedItems() else None
        self._quiet = True
        try:
            for g in self.groups.values():
                g.takeChildren()
            stale, lost = (a.link_state(tab.link_sources(fresh=False)) if tab.link_hook is not None and any(m.get("src") for m in a.models) else ([], []))
            for m in a.models:
                bits = [m["kind"]]
                if m.get("src"):
                    bits.append("link lost: keeps its last copy" if m["id"] in lost else "changed: Rebuild" if m["id"] in stale else "follows its block")
                it = QTreeWidgetItem([f"{m['name']}   ({', '.join(bits)})"])
                it.setIcon(0, I.icon("a2_model", 18))
                it.setData(0, ROLE, ("model", m["id"]))
                if m["id"] in lost or m["id"] in stale:
                    it.setForeground(0, QBrush(RED))
                self.groups["models"].addChild(it)
            bad = {x["body"] for r in a.relations if r["id"] in rep["conflicts"] for x in r["refs"]}
            for b in a.bodies:
                dof = rep["bodies"].get(b["id"])
                state = "fixed" if b["fixed"] else "fully defined" if dof == 0 else f"{dof} free"
                it = QTreeWidgetItem([f"{b['name']}   ({b.get('view', M.DEFAULT_VIEW)}, {state})"])
                it.setIcon(0, I.icon("a2_fix" if b["fixed"] else "a2_body", 18))
                it.setData(0, ROLE, ("body", b["id"]))
                if b["id"] in bad:
                    it.setForeground(0, QBrush(RED))
                self.groups["bodies"].addChild(it)
            for r in a.relations:
                it = QTreeWidgetItem([a.label(r) + ("  (auto)" if r.get("auto") else "")])
                it.setIcon(0, I.icon(I.REL_ICON.get(r["type"], "a2_relation"), 18))
                it.setData(0, ROLE, ("rel", r["id"]))
                if r.get("lost") or r["id"] in rep["conflicts"]:
                    it.setForeground(0, QBrush(RED))
                elif r.get("auto"):
                    it.setForeground(0, QBrush(GREY))
                self.groups["relations"].addChild(it)
            for g in self.groups.values():
                g.setExpanded(True)
        finally:
            self._quiet = False
        self.select(sel)


class DetailsPanel(QStackedWidget):
    """What is picked: a body (name, X, Y, angle, fixed) or a relation (what it ties, its number).  Typing a number moves the body as far as its relations let it."""

    def __init__(self, tab):
        super().__init__()
        self.tab = tab
        self._quiet = False
        self.addWidget(QLabel("  Pick a body or a relation."))
        # ---- a body
        w = QWidget()
        f = QFormLayout(w)
        self.name = QLineEdit()
        self.model_lbl = QLabel("")
        self.side = QComboBox()
        for v in M.VIEWS:
            self.side.addItem(I.icon(I.VIEW_ICON[v], 18), v, v)
        self.side.setToolTip("The side of this part or assembly that is shown (only this one changes).  The same choice is on its right-click menu: Select View.")
        self.x, self.y = (self._spin(" mm") for _ in range(2))
        self._exact = {}                                              # what a box showed last -> the exact mm behind it (see exact_mm)
        self.rot = self._spin(" °")
        self.rot.setRange(-180.0, 180.0)
        self.fixed = QCheckBox("Fixed (does not move)")
        self.free_lbl = QLabel("")
        self.free_lbl.setWordWrap(True)
        self.btn_del = QPushButton("Delete body")
        f.addRow("Name", self.name)
        f.addRow("Model", self.model_lbl)
        f.addRow("Side", self.side)
        f.addRow("X", self.x)
        f.addRow("Y", self.y)
        f.addRow("Angle", self.rot)
        f.addRow("", self.fixed)
        f.addRow("", self.free_lbl)
        f.addRow("", self.btn_del)
        self.addWidget(w)
        self.name.editingFinished.connect(self.on_name)
        for s in (self.x, self.y, self.rot):
            s.editingFinished.connect(self.on_pose)
        self.fixed.toggled.connect(self.on_fixed)
        self.side.activated.connect(self.on_side)
        self.btn_del.clicked.connect(lambda: self.tab.delete_pick(("body", self.bid)))
        # ---- a relation
        r = QWidget()
        g = QFormLayout(r)
        self.r_text = QLabel("")
        self.r_text.setWordWrap(True)
        self.r_value = self._spin("")
        self.r_value.setRange(0.0, 1e6)
        self.r_state = QLabel("")
        self.r_state.setWordWrap(True)
        self.r_btn = QPushButton("Delete relation")
        g.addRow(self.r_text)
        g.addRow("Value", self.r_value)
        g.addRow(self.r_state)
        g.addRow("", self.r_btn)
        self.addWidget(r)
        self.r_value.editingFinished.connect(self.on_value)
        self.r_btn.clicked.connect(lambda: self.tab.delete_pick(("rel", self.rid)))
        self.bid = self.rid = None

    @staticmethod
    def _spin(suffix):
        s = QDoubleSpinBox()
        s.setRange(-1e6, 1e6)
        s.setDecimals(3)
        s.setSuffix(suffix)
        s.setKeyboardTracking(False)
        return s

    def refresh_units(self):
        """File > Units changed: the boxes of a length say the new unit (the numbers are put in again by show_for)."""
        k, u = M.length_k(), M.length_unit()
        for s in (self.x, self.y):                                    # (the box of a relation is set by show_for: it is a length for a distance only)
            s.setDecimals(3 if abs(k - 1.0) < 1e-12 else 5)
            s.setSuffix(f" {u}")
            s.setRange(-1e6 / k, 1e6 / k)

    def exact_mm(self, key, spin):
        """mm of the length in `spin`: the exact number it was filled from while the box still shows it (a unit change rounds the text: 160 mm is 6.29921 in, and reading that back
        would move the body), else what was typed."""
        ex = self._exact.get(key)
        return ex[1] if ex is not None and spin.value() == ex[0] else spin.value() * M.length_k()

    def put_mm(self, key, spin, mm):
        spin.setValue(mm / M.length_k())
        self._exact[key] = (spin.value(), mm)

    def show_for(self, pick):
        a = self.tab.a
        self._quiet = True
        try:
            if pick is not None and pick[0] == "body" and a.has_body(pick[1]):
                b = a.body(pick[1])
                self.bid = b["id"]
                self.name.setText(b["name"])
                self.model_lbl.setText(a.model(b["model"])["name"])
                self.side.setCurrentIndex(max(0, self.side.findData(b.get("view", M.DEFAULT_VIEW))))
                self.refresh_units()
                self.put_mm("x", self.x, b["x"])
                self.put_mm("y", self.y, b["y"])
                self.rot.setValue(b["rot"])
                self.fixed.setChecked(b["fixed"])
                for s in (self.x, self.y, self.rot):
                    s.setEnabled(not b["fixed"])
                dof = a.report()["bodies"].get(b["id"])
                self.free_lbl.setText("Fixed: it stays where it is." if b["fixed"] else "Fully defined: its relations hold it." if dof == 0 else f"{dof} degree{'s' if dof != 1 else ''} of freedom left.")
                self.setCurrentIndex(1)
            elif pick is not None and pick[0] == "rel" and any(r["id"] == pick[1] for r in a.relations):
                r = a.relation(pick[1])
                self.rid = r["id"]
                self.r_text.setText(a.label(r))
                valued = r["type"] in M.VALUED
                self.r_value.setEnabled(valued)
                self.r_value.setSuffix(f" {M.length_unit()}" if r["type"] == "distance" else " °" if r["type"] == "angle" else "")
                self.r_value.setDecimals(3 if abs(M.length_k() - 1.0) < 1e-12 or r["type"] != "distance" else 5)
                self.r_value.setRange(0.0 if r["type"] == "distance" else -1e6, 1e6 / (M.length_k() if r["type"] == "distance" else 1.0))
                if r["type"] == "distance" and valued:
                    self.put_mm("value", self.r_value, r.get("value", 0.0))
                else:
                    self._exact.pop("value", None)
                    self.r_value.setValue(r.get("value", 0.0) if valued else 0.0)
                rep = a.report()
                self.r_state.setText("It is lost: its lines are not on the side this body is seen from now.  Delete it, or turn the body back." if r.get("lost") else
                                     "It does not hold with the others." if r["id"] in rep["conflicts"] else "Made by a snap." if r.get("auto") else "")
                self.setCurrentIndex(2)
            else:
                self.bid = self.rid = None
                self.setCurrentIndex(0)
        finally:
            self._quiet = False

    def on_name(self):
        if not self._quiet and self.bid is not None:
            self.tab.rename_body(self.bid, self.name.text())

    def on_pose(self):
        if not self._quiet and self.bid is not None:
            self.tab.set_pose(self.bid, self.exact_mm("x", self.x), self.exact_mm("y", self.y), self.rot.value())

    def on_side(self, _i):
        if not self._quiet and self.bid is not None:
            self.tab.set_body_view(self.bid, self.side.currentData())

    def on_fixed(self, flag):
        if not self._quiet and self.bid is not None:
            self.tab.set_fixed(self.bid, flag)

    def on_value(self):
        if not self._quiet and self.rid is not None:
            r = self.tab.a.relation(self.rid)
            v = self.exact_mm("value", self.r_value) if r["type"] == "distance" else self.r_value.value()
            self.tab.set_relation_value(self.rid, v)
