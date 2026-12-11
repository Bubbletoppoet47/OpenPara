"""
test_asm_pattern_tree.py - the pattern rows of the assembly tree (linear, circular and mirror patterns share one path).

A click, an arrow key or a click in the small tree only SELECTS a pattern row (it used to open the pattern editor at once, which switched the left
panel away from the tree, added an undo step and left nothing to Delete, Suppress or Rename).  Double-click or right-click > Edit opens the editor,
the right-click menu shows, and the Delete key (with the tree in focus) deletes the selected pattern with its copies - one Undo brings it back.

Headless (offscreen Qt).  An offscreen window is never 'active', so the tree's focus is stood in for where the Delete key asks for it.
"""
import faulthandler; faulthandler.dump_traceback_later(250, exit=True)
import os, sys, tempfile
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("OPARA_USER_DIR", tempfile.mkdtemp())
os.environ.setdefault("OPARA_NO_UPDATE", "1")
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMenu
app = QApplication([])
import pm_model as pm, sk_tools as sk, gpd_app, asm_patterns

FAILS = []


def ok(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


tmp = tempfile.mkdtemp()


def make_part(name, rect, depth):
    d = pm.Document(); s = d.add(pm.new_feature("sketch", plane={"base": "Top"})); d.rebuild(); m = d.models[s["id"]]
    sk.add_rect_corner(m, rect[0], rect[1]); sk.solve_model(m); d.store_sketch(s["id"])
    d.add(pm.new_feature("extrude", sketch=s["id"], depth=str(depth))); d.rebuild()
    p = os.path.join(tmp, name); open(p, "w").write(d.to_json()); return p


pa = make_part("base.gpd", ((0, 0), (60, 40)), 10); pb = make_part("block.gpd", ((0, 0), (10, 10)), 10)
sh = gpd_app.AppShell(); sh.new_assembly()
A = sh.tabs.currentWidget(); A.resize(1200, 800); A.show()
A.insert_files([pa, pb]); A.update_all(fit=True)
app.processEvents()
mt = A.mini


def find(kind, key=None):
    stack = [mt.tree.topLevelItem(0)]
    while stack:
        it = stack.pop(); dt = it.data(0, Qt.ItemDataRole.UserRole)
        if dt and dt[0] == kind and (key is None or dt[1] == key):
            return it
        stack += [it.child(i) for i in range(it.childCount())]


blk = A.asm.components[1]
A.sel_comp = blk["id"]
for kind in ("linear", "mirror", "circular"):
    A.pattern_start(kind); asm_patterns.ok(A)
app.processEvents()
ok([p["type"] for p in A.asm.patterns] == ["linear", "mirror", "circular"], f"a linear, a mirror and a circular pattern made ({[p['name'] for p in A.asm.patterns]})")


def right_click(win, item):
    """Press and release the right button on a tree row, then the context-menu event that follows it."""
    pos = win.tree.visualItemRect(item).center()
    QTest.mouseClick(win.tree.viewport(), Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, pos)
    app.processEvents()
    ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos, win.tree.viewport().mapToGlobal(pos))
    QApplication.sendEvent(win.tree.viewport(), ev)
    app.processEvents()


def pattern_rows(win):
    out, stack = [], [win.tree.invisibleRootItem()]
    while stack:
        n = stack.pop()
        for i in range(n.childCount()):
            c = n.child(i); stack.append(c)
            d = c.data(0, Qt.ItemDataRole.UserRole)
            if d and d[0] == "pattern":
                out.append(c)
    return sorted(out, key=lambda c: c.text(0))


rows = pattern_rows(A)
ok(len(rows) == 3, "three pattern rows in the tree")
n_comp, n_pat, undo0 = len(A.asm.components), len(A.asm.patterns), len(A.undo)
A.tree.setCurrentItem(rows[0]); app.processEvents()
ok(A.mode is None and A.pat is None and A.left.currentIndex() == 0, "selecting a pattern row only selects it (the tree stays, no editor)")
ok(len(A.undo) == undo0, "  ... and adds no undo step")
rows = pattern_rows(A)
rect = A.tree.visualItemRect(rows[1])
QTest.mouseClick(A.tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rect.center()); app.processEvents()
ok(A.mode is None and A.left.currentIndex() == 0 and A.tree.currentItem() is not None and A.tree.currentItem().text(0) == rows[1].text(0), "a real click on a pattern row: selected, nothing opened")
# every kind of pattern behaves the same way
for pat in list(A.asm.patterns):
    row = next(r for r in pattern_rows(A) if r.data(0, Qt.ItemDataRole.UserRole)[1] == pat["id"])
    A.tree.setCurrentItem(row); app.processEvents()
    ok(A.mode is None and A.left.currentIndex() == 0, f"a {pat['type']} pattern row is only selected by a click")
    row = next(r for r in pattern_rows(A) if r.data(0, Qt.ItemDataRole.UserRole)[1] == pat["id"])
    A.tree_double(row, 0); app.processEvents()
    ok(A.mode == "pattern" and A.pat is not None and A.pat["data"]["id"] == pat["id"], f"  ... and a double-click opens it ({pat['type']})")
    asm_patterns.cancel(A, quiet=True); app.processEvents()
ok(A.mode is None and len(A.undo) == undo0, "  ... Cancel leaves no undo step behind")
# the small tree
mrow = find("pattern", A.asm.patterns[0]["id"])
mt.clicked(mrow); app.processEvents()
ok(A.mode is None and A.left.currentIndex() == 0, "a click on a pattern in the small tree only selects it as well")
# arrow keys through the rows do not open anything either
A.tree.setFocus(); QTest.keyClick(A.tree, Qt.Key.Key_Down); QTest.keyClick(A.tree, Qt.Key.Key_Up); app.processEvents()
ok(A.mode is None, "arrow keys over the rows open nothing")
# right-click: the menu appears with Edit / Suppress / Delete
MENU = []
orig_exec = QMenu.exec
QMenu.exec = lambda self, *a, **k: (MENU.append([x.text() for x in self.actions() if not x.isSeparator()]) or None)
rows = pattern_rows(A)
right_click(A, rows[0])
QMenu.exec = orig_exec
flat = " | ".join(MENU[0]) if MENU else ""
ok(bool(MENU) and any(t.startswith("Edit") for t in MENU[0]) and any(t.startswith("Suppress") for t in MENU[0]) and any(t.startswith("Delete") for t in MENU[0]),
   f"right-click on a pattern row: the menu shows ({flat})")
ok(A.mode is None and A.left.currentIndex() == 0, "  ... and the editor did not open")
# double-click opens it; Cancel brings the tree back
rows = pattern_rows(A)
pid0 = next(p["id"] for p in A.asm.patterns if p["name"] == rows[0].text(0).split("  ")[-1].strip() or rows[0].text(0).endswith(p["name"]) or p["name"] in rows[0].text(0))
A.tree_double(rows[0], 0); app.processEvents()
ok(A.mode == "pattern" and A.pat is not None and A.pat["data"]["id"] == pid0 and A.left.currentIndex() == 1, "double-click on a pattern row opens its editor")
ok(len(A.undo) == undo0 + 1, "  ... as one undo step")
asm_patterns.cancel(A, quiet=True); app.processEvents()
ok(A.mode is None and A.left.currentIndex() == 0 and len(A.undo) == undo0, "Cancel: back to the tree, the undo step is dropped")
# right-click > Edit goes the same way
rows = pattern_rows(A)
MENU2 = []
QMenu.exec = lambda self, *a, **k: (MENU2.append({x.text(): x for x in self.actions() if not x.isSeparator()}) or None)
right_click(A, rows[1])
QMenu.exec = orig_exec
edit = next((a for t, a in MENU2[0].items() if t.startswith("Edit")), None) if MENU2 else None
edit.trigger() if edit is not None else None
app.processEvents()
ok(A.mode == "pattern" and A.left.currentIndex() == 1, "right-click > Edit opens the editor")
asm_patterns.cancel(A, quiet=True); app.processEvents()
# a double-click while another command is running does not break into it
A.set_mode("mate") if hasattr(A, "set_mode") else None
A.tree_double(pattern_rows(A)[0], 0)
ok(A.mode != "pattern", "a double-click on a pattern row while a mate is being made does not open the pattern editor")
A.set_mode(None); app.processEvents()
# Delete with a pattern selected removes the PATTERN (and its copies), not the component that was selected before
A.sel_comp = blk["id"]                                           # a component was selected earlier: it must not be the one that goes
rows = pattern_rows(A)
A.activateWindow(); A.tree.setCurrentItem(rows[0]); A.tree.setFocus(Qt.FocusReason.MouseFocusReason); app.processEvents()
real_focus = A.tree.hasFocus
A.tree.hasFocus = lambda: False                                  # an offscreen window is never 'active', so the focus is stood in for here
A.delete_selected(); app.processEvents()
ok(len(A.asm.patterns) == n_pat, "Delete pressed while the focus is not in the tree leaves the patterns alone")
A.tree.hasFocus = lambda: True
pid_del = rows[0].data(0, Qt.ItemDataRole.UserRole)[1]
copies_of = sum(1 for c in A.asm.components if (c.get("derived") or {}).get("pat") == pid_del)
base_ids = [c["id"] for c in A.asm.components if not c.get("derived")]
A.delete_selected(); app.processEvents()
ok(len(A.asm.patterns) == n_pat - 1 and all(p["id"] != pid_del for p in A.asm.patterns), "Delete with a pattern row selected deletes that pattern")
ok(len(A.asm.components) == n_comp - copies_of and copies_of > 0, f"  ... and its {copies_of} copies with it")
ok([c["id"] for c in A.asm.components if not c.get("derived")] == base_ids, "  ... the original components stay (the one selected earlier was not deleted)")
A.do_undo(); app.processEvents()
ok(len(A.asm.patterns) == n_pat and len(A.asm.components) == n_comp, "one Undo brings the pattern and its copies back")
A.tree.hasFocus = real_focus
# Suppress still works from the menu path (the way to switch a pattern off for now)
pid1 = A.asm.patterns[0]["id"]
A.toggle_suppress("pattern", pid1); app.processEvents()
ok(A.asm.patterns[0].get("suppressed") and not any((c.get("derived") or {}).get("pat") == pid1 for c in A.asm.components), "Suppress still takes the pattern's copies out")
A.toggle_suppress("pattern", pid1); app.processEvents()
ok(not A.asm.patterns[0].get("suppressed") and any((c.get("derived") or {}).get("pat") == pid1 for c in A.asm.components), "  ... and Unsuppress brings them back")

print()
if FAILS:
    print("FAILED:", len(FAILS))
    for f in FAILS:
        print("  -", f)
    sys.stdout.flush()
    os._exit(1)
print("PASS test_asm_pattern_tree")
sys.stdout.flush()
os._exit(0)
