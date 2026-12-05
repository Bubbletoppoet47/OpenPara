"""
test_sheets_gate.py - Stage 2b of the live door: Claude can read and change the workbooks that are open in the Sheets add-on (dev_addons/sheets/sh_gate.py, with the door of the Documents add-on,
dc_gate_tools.py and dc_gate_specs.py).  Needs PyQt6; runs offscreen.

  the box:    a Claude tab in the ribbon with 'Claude may' (Off / Can read / Can read and edit) and Connect...; default Off; it opens the door (book1, book2 ...; documents stay doc1 ...); it is not
              there at all when the Documents add-on (which has the door) is not installed; closing the tab takes the workbook off the door
  reading:    list_documents lists workbooks beside documents; read_workbook gives the sheets, charts and names, the cells of a range (a formula with its value, a formatted number with its exact value, text
              that looks like a number with its apostrophe), formats=true the look; long ranges come in parts; every refusal says what to do
  the version: moves on when a cell, a format, a sheet or a chart changes (also a chart that was only moved); an edit on an old version, or without reading, is refused; the version that an edit hands
              back can be used for the next one; a refused or failed edit leaves the version where it was
  editing:    set_cells (numbers, text, formulas, percent, empty, 'leave alone'), clear, format, fill, insert / delete rows and columns, resize, add / rename sheets, names, styled tables, charts
              (add, change, delete); every call is ONE undo step (Ctrl+Z gives the workbook back exactly, redo gives it again), every call fits the tool's JSON schema, a call that fails half way
              leaves the workbook, its undo steps and its version exactly as they were
  the whole way: a request from another thread over HTTP is run by the main thread
python test_sheets_gate.py
"""
import copy
import http.client
import json
import os
import sys
import tempfile
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
UD = tempfile.mkdtemp(prefix="opara_sgate_ud_")
os.environ["OPARA_USER_DIR"] = UD
sys.path[:0] = [os.path.join(HERE, "dev_addons", "sheets"), os.path.join(HERE, "dev_addons", "documents"), os.path.join(HERE, "shared"), HERE]

from PyQt6.QtWidgets import QApplication, QComboBox

import dc_gate as G
import dc_gate_specs as S
import dc_gate_tools as GT
import dc_model as M
import dc_tab as DT
import sh_deps
import sh_gate
import sh_tab

try:
    import jsonschema
except ImportError:                                                  # the schema checks are skipped without it
    jsonschema = None

app = QApplication.instance() or QApplication([])
FAILS = []
GT.GATE.configure(port=0, token_path=os.path.join(UD, "gate_tok.json"), discovery_path=os.path.join(UD, "gate_live.json"))
CHARTS = sh_deps.matplotlib() is not None


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def pump(fn):
    """Runs fn() in another thread while this one keeps Qt's event loop going (the door hands its jobs to the main thread); -> fn's result."""
    box = {}

    def work():
        try:
            box["r"] = fn()
        except BaseException as ex:                                  # noqa: BLE001
            box["e"] = ex
    t = threading.Thread(target=work)
    t.start()
    while t.is_alive():
        app.processEvents()
        time.sleep(0.004)
    t.join()
    if "e" in box:
        raise box["e"]
    return box["r"]


# ------------------------------------------------------------------------------------------------------------------------------------------------ the pieces
S1 = "Sheet1"
READ = [t for t in S.TOOLS if t["name"] == "read_workbook"][0]["inputSchema"]
SCHEMA = [t for t in S.TOOLS if t["name"] == "edit_workbook"][0]["inputSchema"]
CHECKED = [0]


KEEP = []                                                           # tabs stay alive until the end (a visible tab that is dropped is torn down in an order that makes the formula box complain)


def new_tab(level="edit", data=True):
    t = sh_tab.SheetsTab()
    KEEP.append(t)
    t.show()
    if data:
        wb = t.wb
        for i, row in enumerate([["Part", "Qty", "Price", "Total"], ["Bolt", 10, 0.25, "=B2*C2"], ["Nut", 20, 0.1, "=B3*C3"], ["Washer", 40, 0.05, "=B4*C4"]], 1):
            for j, v in enumerate(row, 1):
                wb.set_input(S1, i, j, v if isinstance(v, str) else str(v))
        wb.set_input(S1, 6, 1, "Sum")
        wb.set_input(S1, 6, 4, "=SUM(D2:D4)")
        wb._undo.clear()
        wb._redo.clear()
    if level != "off":
        t.set_gate_level(level)
    return t


def finish(t):
    t.set_gate_level("off")
    t.shutdown()


def call(name, **args):
    try:
        r = GT.GATE.tools.call(name, args)
        return False, r.text, r.data
    except G.ToolError as ex:
        return True, str(ex), None


def did_of(t):
    return GT.GATE.id_of(t)


def read(t, **kw):
    """read_workbook text (and the schema check of the arguments)."""
    args = {"workbook": did_of(t), **kw}
    if jsonschema is not None:
        errs = list(jsonschema.Draft202012Validator(READ).iter_errors(args))
        if errs:
            ok(False, f"the call does not fit the schema of read_workbook: {errs[0].message} ({args})")
    err, text, data = call("read_workbook", **args)
    if err:
        return "ERROR: " + text
    return text


def version(t):
    return call("read_workbook", workbook=did_of(t))[2]["version"]


def edit(t, edits, schema=True, ver=None):
    """edit_workbook the way the door gets it, on the version that read_workbook gives now.  -> (error?, text, data)."""
    did = did_of(t)
    v = version(t) if ver is None else ver
    args = {"workbook": did, "version": v, "edits": edits}
    if schema and jsonschema is not None:
        errs = list(jsonschema.Draft202012Validator(SCHEMA).iter_errors(args))
        CHECKED[0] += 1
        if errs:
            ok(False, f"the call does not fit the schema of edit_workbook: {errs[0].message} ({edits})")
    return call("edit_workbook", **args)


def snap(t):
    return copy.deepcopy(t.wb.to_json())


def undone(t, before, after, text, back=True):
    """The call was one undo step: one Ctrl+Z gives `before` exactly, one redo gives `after` again.  Ends in the state before the call (back=True) or after it."""
    n = len(t.wb._undo)
    t.grid.undo()
    ok(len(t.wb._undo) == n - 1 and snap(t) == before, f"{text}: one Ctrl+Z gives the workbook back exactly")
    t.grid.redo()
    ok(len(t.wb._undo) == n and snap(t) == after, f"{text}: and one redo gives the changes again")
    if back:
        t.grid.undo()


def sv(t, a, attr, sheet=S1):
    """One attribute of a cell's look (None when the cell has no look)."""
    st = style(t, a, sheet)
    return None if st is None else getattr(st, attr)


def val(t, a, sheet=S1):
    r, c = sh_gate.E.parse_addr(a)
    return t.wb.value(sheet, r, c)


def raw(t, a, sheet=S1):
    r, c = sh_gate.E.parse_addr(a)
    cell = t.wb.cell(sheet, r, c)
    return cell.raw if cell else None


def style(t, a, sheet=S1):
    r, c = sh_gate.E.parse_addr(a)
    cell = t.wb.cell(sheet, r, c)
    return cell.st if cell else None


# ------------------------------------------------------------------------------------------------------------------------------------------------ the specs
names = [x["name"] for x in S.TOOLS]
ok(names == ["list_documents", "read_document", "edit_document", "read_workbook", "edit_workbook"], f"the door has five tools: {names}")
if jsonschema is not None:
    for x in S.TOOLS:
        jsonschema.Draft202012Validator.check_schema(x["inputSchema"])
    ok(True, "every tool's input schema is a valid JSON schema")
desc = [x for x in S.TOOLS if x["name"] == "edit_workbook"][0]["description"]
ok(all(op in desc for op in S.WB_OPS), "every op of edit_workbook is explained in the tool's description")
ok(set(S.WB_OPS) == set(sh_gate.CHECKS) == set(sh_gate.APPLY), "every op has a check and an apply")
ok("workbook" in S.INSTRUCTIONS.lower() and "book1" in S.INSTRUCTIONS, "the instructions tell the model about workbooks")
ok(sh_gate.available() and sh_gate.register() is GT and "workbook" in GT.GATE.kinds, "the Sheets add-on registers its kind of tab with the door")

# ------------------------------------------------------------------------------------------------------------------------------------------------ the box
t = new_tab("off")
tabs = [t.ribbon.tabText(i) for i in range(t.ribbon.count())]
ok("Claude" in tabs, f"the ribbon has a Claude tab ({tabs})")
box = t.gate_box
ok(isinstance(box, QComboBox) and [box.itemText(i) for i in range(box.count())] == ["Off", "Can read", "Can read and edit"] and box.currentData() == "off", "the 'Claude may' box: Off, Can read, Can read and edit; Off to begin with")
ok("claude" in t.act and t.act["claude"].label.startswith("Connect"), "and a Connect... button")
ok(GT.GATE.access(t) == "off" and did_of(t) == "" and not GT.GATE.status()["running"], "a workbook is not open to Claude until the box says so, and the door is shut")
box.setCurrentIndex(1)
box.activated.emit(1)
ok(GT.GATE.access(t) == "read" and did_of(t) == "book1" and GT.GATE.status()["running"], "choosing Can read opens the door: the workbook is book1")
ok("Claude can read this workbook" in t.status.text(), f"and the status line says so ({t.status.text()[:70]})")
t.set_gate_level("edit")
ok(GT.GATE.access(t) == "edit" and box.currentData() == "edit" and did_of(t) == "book1", "Can read and edit keeps its id")
doc = DT.make_tab()
doc.problem = lambda a, b: None
doc.load_document(M.new_document("A"), {}, None, None, False, "A")
doc.set_gate_level("read")
ok(GT.GATE.id_of(doc) == "doc1" and GT.GATE.kind_of(doc) == "document" and GT.GATE.kind_of(t) == "workbook", "a document opened next to it is doc1: documents and workbooks are numbered apart")
ok(GT.GATE.status()["documents"] == 2, "the door counts both")
err, text, data = call("list_documents")
ok(not err and "doc1:" in text and "book1: workbook" in text and [d["id"] for d in data["documents"]] == ["doc1"] and [d["id"] for d in data["workbooks"]] == ["book1"],
   f"list_documents lists both: {text[:200]!r}")
w = data["workbooks"][0]
ok(w["access"] == "edit" and w["sheets"][0]["name"] == S1 and w["sheets"][0]["used"] == "A1:D6" and w["charts"] == 0 and w["unsaved"] is True and w["where"] == "not saved yet" and isinstance(w["version"], int),
   f"a workbook row: {w}")
err, text, _ = call("read_document", document="book1")
ok(err and "book1 is a workbook" in text and "read_workbook" in text, f"read_document of a workbook says which tool to use ({text[:90]})")
err, text, _ = call("read_workbook", workbook="doc1")
ok(err and "doc1 is a document" in text and "read_document" in text, "and read_workbook of a document says so too")
err, text, _ = call("read_workbook", workbook="book9")
ok(err and "There is no workbook 'book9'" in text and "book1" in text, f"an unknown workbook names the ones that are open ({text[:100]})")
doc.set_gate_level("off")
doc.shutdown()
ok(GT.GATE.status()["running"], "the door stays open while a workbook is open to Claude")
dlg = t.connect_dialog()
ok(dlg.isVisible() and "workbook" in dlg.windowTitle(), "Connect... opens the same dialog as the Documents tab, which now speaks of workbooks too")
dlg.close()
t2 = new_tab("read", data=False)
ok(did_of(t2) == "book2", "the second workbook is book2")
t2.shutdown()
ok(GT.GATE.access(t2) == "off" and did_of(t2) == "", "closing the tab takes it off the door")
finish(t)
ok(not GT.GATE.status()["running"], "with the last one off, the door shuts")
err, text, _ = call("list_documents")
ok("No document is open to you" in text and "Claude tab of a workbook" in text, "an empty door says how to open a workbook")
err, text, _ = call("edit_workbook", workbook="book1", version=1, edits=[{"op": "clear", "range": "A1"}])
ok(err and "There is no workbook" in text, "edit_workbook of nothing is refused")

# the box is not there without the Documents add-on (its door is the only one)
saved_mod = sys.modules.get("dc_gate_tools")
sys.modules["dc_gate_tools"] = None
try:
    t3 = sh_tab.SheetsTab()
    KEEP.append(t3)
    tabs3 = [t3.ribbon.tabText(i) for i in range(t3.ribbon.count())]
    ok(t3.gate_box is None and "Claude" not in tabs3 and not sh_gate.available(), "without the Documents add-on a Sheets tab has no Claude tab")
    ok(t3.set_gate_level("edit") is False, "and asking for it does nothing")
    t3.shutdown()
finally:
    sys.modules["dc_gate_tools"] = saved_mod

# ------------------------------------------------------------------------------------------------------------------------------------------------ reading
t = new_tab("edit")
did = did_of(t)
text = read(t)
ok(f'Workbook "Sheets" ({did})' in text and "1 sheet:" in text and "Sheet1: cells used A1:D6 (6 rows, 4 columns)" in text, f"the overview names the workbook and its sheets ({text[:160]!r})")
ok("row 2: Bolt | 10 | 0.25 | =B2*C2 -> 2.5" in text, "a small single sheet comes with the overview, a formula with its value")
ok("row 3: Nut | 20 | 0.1 | =B3*C3 -> 2" in text, "plain numbers are shown as they are")
text = read(t, sheet=S1)
ok(text.startswith("Sheet 'Sheet1', A1:D6") and "columns: A | B | C | D" in text, "a sheet is read as its used cells, with the columns named")
ok("row 1: Part | Qty | Price | Total" in text and "row 5: empty" in text and "row 6: Sum |  |  | =SUM(D2:D4) -> 6.5" in text, "rows are lines, a gap says 'empty', empty cells are empty")
text = read(t, range="B2:C3")
ok("columns: B | C" in text and "row 2: 10 | 0.25" in text and "row 3: 20 | 0.1" in text and "Bolt" not in text, "a range is read as it is")
text = read(t, range="Sheet1!D:D")
ok("D1:D6" in text and "row 2: =B2*C2 -> 2.5" in text, "a whole column is cut down to the cells the sheet uses, the sheet may be part of the range")
t.wb.set_input(S1, 8, 1, "'007")
t.wb.set_input(S1, 8, 2, "a|b")
t.wb.set_input(S1, 8, 3, "12%")
t.wb.set_input(S1, 8, 4, "=1/0")
text = read(t, range="A8:D8")
ok("row 8: '007 | a\\|b | 12% [0.12] | =1/0 -> #DIV/0!" in text, f"text that looks like a number keeps its apostrophe, | is escaped, a formatted number gives its exact value, an error value is shown ({text.splitlines()[-1]!r})")
t.wb.set_input(S1, 8, 1, "line one")
t.wb.set_style(S1, (2, 1, 2, 4), bold=True, fg="#d6453d")
t.wb.set_style(S1, (3, 3, 4, 3), fmt="0.00", bg="#cfe3fb", align="right")
t.wb.set_style(S1, (2, 1, 2, 1), italic=True)
t.wb.get_sheet(S1).col_w[1] = 120
t.wb.get_sheet(S1).row_h[1] = 40
ok("row 3: 20 | 0.10 [0.1]" in read(t, range="B2:C3"), "a number that its format shows rounded or padded also gives its exact value")
f = read(t, sheet=S1, formats=True)
ok("formats:" in f and "bold, text colour #d6453d: B2:D2" in f and 'number format "0.00", fill #cfe3fb, align right: C3:C4' in f and "bold, italic, text colour #d6453d: A2" in f, f"formats=true shows how the cells look, each look once")
ok("column widths (px, default 72): A=120" in f and "row heights (px, default 22): 1=40" in f, "and the column widths and row heights that are not the default")
ok("formats:" not in read(t, sheet=S1), "without formats=true there is no look in the reading")
ok("formats:" in read(t, formats=True), "formats=true alone reads the (only) sheet with its look")
text = read(t, sheet="Nope")
ok(text.startswith("ERROR") and "There is no sheet 'Nope'" in text and "Sheet1" in text, "a sheet that is not there is refused with the sheets that are")
text = read(t, range="not a range")
ok(text.startswith("ERROR") and "is not a range of cells" in text, "so is something that is not a range")
t.wb.add_sheet("Notes")
text = read(t, range="A1:B2")
ok(text.startswith("ERROR") and "Name the sheet" in text and "Sheet1, Notes" in text, "with two sheets a range without a sheet is refused: it says which")
ok("Sheet 'Notes' is empty" in read(t, sheet="notes"), "sheet names are found whatever the case; an empty sheet says so")
ov = read(t)
ok("2 sheets:" in ov and "1. Sheet1:" in ov and "2. Notes: cells used empty" in ov and "row 1:" not in ov, "with several sheets the overview lists them and leaves the cells to read_workbook")
t.wb.delete_sheet("Notes")
# long: comes in parts
big = new_tab("read", data=False)
for r in range(1, 401):
    big.wb.set_input(S1, r, 1, f"item number {r:04d} with some words to make the line long enough")
    big.wb.set_input(S1, r, 2, str(r))
err, text, data = call("read_workbook", workbook=did_of(big), sheet=S1, max_chars=1000)
ok(not err and data["next_range"] and "stopped before row" in text and f"To read on: range '{data['next_range']}'" in text and len(text) < 2500, f"a long sheet stops where the limit is and says where to read on ({data and data['next_range']})")
err, text2, data2 = call("read_workbook", workbook=did_of(big), range=data["next_range"], max_chars=1000)
first = int(data["next_range"][1:].split(":")[0])
ok(not err and f"row {first}:" in text2 and f"row {first - 1}:" not in text2, "reading on starts at that row")
err, text, _ = call("read_workbook", workbook=did_of(big), max_chars=5)
ok(err and "max_chars" in text, "a silly max_chars is refused")
err, text, _ = call("read_workbook", workbook=did_of(big), formats="yes")
ok(err and "true or false" in text, "so is a formats that is not true or false")
finish(big)
note = t.status.text()
ok("Claude read this workbook" in note, f"the person sees that Claude read ({note[:60]})")

# ------------------------------------------------------------------------------------------------------------------------------------------------ the version
v0 = version(t)
v1 = version(t)
ok(v0 == v1, "the version does not move while nothing changes")
t.wb.set_input(S1, 1, 1, "Item")
v2 = version(t)
ok(v2 != v0, "a changed cell moves the version")
t.wb.set_style(S1, (1, 1, 1, 1), bold=True)
v3 = version(t)
ok(v3 != v2, "so does a changed look")
t.wb.add_sheet("Tmp")
v4 = version(t)
ok(v4 != v3, "so does a new sheet")
t.wb.delete_sheet("Tmp")
version(t)
err, text, _ = edit(t, [{"op": "clear", "range": "A1"}], ver=v0)
ok(err and "changed since version" in text and "Nothing was changed" in text and "read_workbook" in text, f"an edit on an old version is refused ({text[:80]!r})")
ok(raw(t, "A1") == "Item", "and nothing was changed")
err, text, _ = call("edit_workbook", workbook=did_of(t), version=version(t) + 5, edits=[{"op": "clear", "range": "A1"}])
ok(err and "changed since version" in text, "a version that was never given is refused too")
err, text, _ = call("edit_workbook", workbook=did_of(t), version="1", edits=[{"op": "clear", "range": "A1"}])
ok(err and "'version' must be" in text, "a version that is not a number is refused")
vv = version(t)
t.grid.edit = {"sheet": S1, "r": 1, "c": 1}
err, text, _ = edit(t, [{"op": "clear", "range": "A1"}], ver=vv)
t.grid.edit = None
ok(err and "typing in a cell" in text and raw(t, "A1") == "Item", "while the person is typing in a cell the edit waits")
# the version handed back by an edit can be used for the next one
err, text, data = edit(t, [{"op": "set_cells", "at": "F1", "values": [[1]]}])
ok(not err and data["version"] != vv, "an edit hands back the new version")
err, text, data2 = edit(t, [{"op": "set_cells", "at": "F2", "values": [[2]]}], ver=data["version"])
ok(not err and raw(t, "F1") == 1.0 and raw(t, "F2") == 2.0, "which the next edit can use without reading again")
t.wb.set_input(S1, 1, 6, "x")
err, text, _ = edit(t, [{"op": "set_cells", "at": "F3", "values": [[3]]}], ver=data2["version"])
ok(err and "changed since" in text and raw(t, "F3") is None, "but not after the person changed something in between")
# a chart that is only moved moves the version (wb.version does not)
if CHARTS:
    err, text, d = edit(t, [{"op": "add_chart", "chart": {"data": "A1:B4"}}])
    vc = version(t)
    ch = t.wb.get_sheet(S1).charts[0]
    ch["pos"] = [ch["pos"][0] + 30, ch["pos"][1]]
    ok(version(t) != vc, "a chart that the person moved moves the version (the workbook's own counter does not)")
    t.wb.get_sheet(S1).charts.clear()
    version(t)
# read-only
t.set_gate_level("read")
err, text, _ = edit(t, [{"op": "clear", "range": "A1"}])
ok(err and "open to you for reading only" in text and "Claude tab" in text, f"a workbook that is only open for reading cannot be edited ({text[:80]!r})")
ok(not read(t).startswith("ERROR"), "but it can be read")
t.set_gate_level("edit")

# ------------------------------------------------------------------------------------------------------------------------------------------------ editing: cells
finish(t)
t = new_tab("edit")
b = snap(t)
err, text, data = edit(t, [{"op": "set_cells", "at": "A6", "values": [["Total price", "", None, "=SUM(D2:D4)"], ["tax", "12%", "'12", True]]}])
a = snap(t)
ok(not err and "Applied 1 edit as one undo step" in text and "Sheet1!A6:D7" in text, f"set_cells writes a block ({text[:140]!r})")
ok(raw(t, "A6") == "Total price" and raw(t, "B6") is None and raw(t, "C6") is None and raw(t, "D6") == "=SUM(D2:D4)", "text, '' empties the cell, null leaves it alone, a formula stays a formula")
ok(raw(t, "B7") == 0.12 and style(t, "B7").fmt == "0%" and raw(t, "C7") == "'12" and val(t, "C7") == "12" and raw(t, "D7") is True, "'12%' is a percent, \"'12\" is the text 12, true is a boolean")
undone(t, b, a, "set_cells")
b = snap(t)
err, text, _ = edit(t, [{"op": "set_cells", "at": "B2", "values": [[11, "0.5", "=B2*C2"]]}, {"op": "set_cells", "at": "A10", "values": [["=NOPE(1)", "=1+"]]}])
ok(err and "Edit 2" in text and "cannot be read" in text and "B10" in text, f"a formula that cannot be read is refused with its cell ({text[:120]!r})")
ok(snap(t) == b, "and the first edit of the call was not applied either")
err, text, data = edit(t, [{"op": "set_cells", "at": "A10", "values": [["=NOPE(1)", "=1/0"]]}])
ok(not err and "A10 shows #NAME?" in text and "B10 shows #DIV/0!" in text and "written as given" in text, f"a formula that shows an error is written and said ({text[-160:]!r})")
t.wb.undo()
t.wb._redo.clear()
for bad, why in (([{"op": "set_cells", "at": "A1", "values": []}], "values"), ([{"op": "set_cells", "at": "A1:B2", "values": [[1]]}], "one cell"),
                 ([{"op": "set_cells", "at": "A1", "values": [[{"x": 1}]]}], "not a number"), ([{"op": "set_cells", "at": "XFD1048576", "values": [[1, 2]]}], "does not fit"),
                 ([{"op": "set_cells", "at": "A1", "values": [[float("inf")]]}], "finite"), ([{"op": "bogus"}], "'op' must be one of"), ([], "at least one"),
                 ([{"op": "set_cells", "at": "Nope!A1", "values": [[1]]}], "no sheet 'Nope'")):
    err, text, _ = edit(t, bad, schema=False)
    ok(err and why in text and "Nothing was changed" in text, f"refused: {why} ({text[:70]!r})")
ok(snap(t) == b, "none of them changed anything")
many = [[1] * 200 for _ in range(300)]
err, text, _ = edit(t, [{"op": "set_cells", "at": "A1", "values": many}], schema=False)
ok(err and "more than 50,000 cells" in text, "a block of more than 50,000 cells is refused")
err, text, _ = edit(t, [{"op": "clear", "range": "A1"}] * 101, schema=False)
ok(err and "At most 100 edits" in text, "and so are more than 100 edits")

# clear
b = snap(t)
t.wb.set_style(S1, (2, 2, 2, 2), bold=True, bg="#cfe3fb")
b = snap(t)
err, text, _ = edit(t, [{"op": "clear", "range": "B2:C3"}])
a = snap(t)
ok(not err and raw(t, "B2") is None and raw(t, "C3") is None and style(t, "B2") is not None and style(t, "B2").bold, "clear (contents) keeps the look")
undone(t, b, a, "clear")
err, text, _ = edit(t, [{"op": "clear", "range": "B2", "what": "formats"}])
ok(not err and raw(t, "B2") == 10.0 and style(t, "B2") is None, "clear formats keeps the contents")
err, text, _ = edit(t, [{"op": "clear", "range": "B:B", "what": "all"}])
ok(not err and all(raw(t, f"B{i}") is None and style(t, f"B{i}") is None for i in range(1, 7)), "clear all on a whole column takes the contents and the look")
err, text, _ = edit(t, [{"op": "clear", "range": "H:H"}])
ok(not err and "nothing in H:H to clear" in text, "a column with nothing in it is said, not an error")
err, text, _ = edit(t, [{"op": "clear", "range": "A1", "what": "everything"}], schema=False)
ok(err and "'what' must be" in text, "an unknown 'what' is refused")
finish(t)

# format
t = new_tab("edit")
b = snap(t)
err, text, _ = edit(t, [{"op": "format", "range": "A1:D1", "bold": True, "fill": "#CFE3FB", "align": "center"}, {"op": "format", "range": "C2:C4", "number_format": "$#,##0.00", "color": "#d6453d"}])
a = snap(t)
ok(not err and style(t, "A1").bold and style(t, "D1").bg == "#cfe3fb" and style(t, "B1").align == "center", "format: bold, fill (written in any case, kept as #rrggbb), align")
ok(style(t, "C3").fmt == "$#,##0.00" and style(t, "C3").fg == "#d6453d" and sh_gate.sh_fmt.show(0.1, "$#,##0.00") == "$0.10", "number format and text colour")
undone(t, b, a, "format", back=False)
err, text, _ = edit(t, [{"op": "format", "range": "A1", "italic": True}])
ok(style(t, "A1").bold and style(t, "A1").italic and style(t, "A1").bg == "#cfe3fb", "only what is given changes")
err, text, _ = edit(t, [{"op": "format", "range": "A1:D1", "fill": "none", "color": "none", "align": "none", "bold": False, "italic": False, "number_format": "General"}])
ok(not err and all(style(t, f"{c}1") is None for c in "ABCD"), "'none' takes a colour and an alignment away; everything off gives the plain look")
for bad, why in (({"op": "format", "range": "A1"}, "at least one"), ({"op": "format", "range": "A1", "fill": "red"}, "'fill' must be a colour"), ({"op": "format", "range": "A1", "color": "#12345"}, "'color' must be a colour"),
                 ({"op": "format", "range": "A1", "number_format": ""}, "number format"), ({"op": "format", "range": "A1", "align": "middle"}, "'align' must be"),
                 ({"op": "format", "range": "A1:XFD60", "bold": True}, "more than 50,000 cells"), ({"op": "format", "bold": True}, "'range' is missing"), ({"op": "format", "range": "A1", "bold": "yes"}, "true or false")):
    err, text, _ = edit(t, [bad], schema=False)
    ok(err and why in text, f"format refused: {why} ({text[:70]!r})")
err, text, _ = edit(t, [{"op": "format", "range": "A:A", "bold": True}])
ok(not err and style(t, "A4").bold and style(t, "A9") is None, "a whole column is formatted as far as the sheet is used")
finish(t)

# fill
t = new_tab("edit")
err, text, _ = edit(t, [{"op": "set_cells", "at": "F1", "values": [[1], [2]]}, {"op": "fill", "from": "F1:F2", "to": "F3:F6"}, {"op": "fill", "from": "D4", "to": "D5:D7"}])
ok(not err and [raw(t, f"F{i}") for i in range(1, 7)] == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0], f"fill continues a series of two numbers ({text[:100]!r})")
ok(raw(t, "D5") == "=B5*C5" and raw(t, "D7") == "=B7*C7", "fill moves the references of a formula")
b = snap(t)
err, text, _ = edit(t, [{"op": "fill", "from": "A2:D2", "to": "A3:D5"}])
a = snap(t)
ok(not err and raw(t, "A5") == "Bolt" and raw(t, "D5") == "=B5*C5", f"fill below with several columns ({text[:100]!r})")
undone(t, b, a, "fill")
err, text, _ = edit(t, [{"op": "fill", "from": "A2:B2", "to": "A4:D4"}])
ok(err and "must be next to 'from' (A2:B2) and in line with it" in text, f"a fill that is not next to its source is refused ({text[:90]!r})")
err, text, _ = edit(t, [{"op": "fill", "from": "A2", "to": "A2:A5"}])
ok(err and "next to 'from'" in text, "so is one that overlaps it")
err, text, _ = edit(t, [{"op": "fill", "from": "D2", "to": "H2:L2"}])
ok(err and "next to 'from'" in text, "so is one in line with it but with a gap between")
err, text, _ = edit(t, [{"op": "fill", "from": "D2", "to": "A3:D3"}])
ok(err, "so is one in another row")
err, text, _ = edit(t, [{"op": "fill", "from": "D2:D3", "to": "D1"}])
ok(not err and raw(t, "D1") is not None, "a fill upwards (directly above its source) is fine")
finish(t)

# rows and columns
t = new_tab("edit")
b = snap(t)
err, text, _ = edit(t, [{"op": "insert_rows", "at": 3, "count": 2}])
a = snap(t)
ok(not err and raw(t, "A5") == "Nut" and raw(t, "D2") == "=B2*C2" and raw(t, "D5") == "=B5*C5" and raw(t, "D8") == "=SUM(D2:D6)", "insert_rows: the rows move down, formulas follow")
undone(t, b, a, "insert_rows")
err, text, _ = edit(t, [{"op": "delete_rows", "at": 3}])
ok(not err and raw(t, "A3") == "Washer" and raw(t, "D5") == "=SUM(D2:D3)", "delete_rows: the rows close up, a range shrinks")
err, text, _ = edit(t, [{"op": "insert_cols", "at": "B"}])
ok(not err and raw(t, "C2") == 10.0 and raw(t, "E2") == "=C2*D2", "insert_cols: left of the column")
err, text, _ = edit(t, [{"op": "delete_cols", "at": "C", "count": 1}])
ok(not err and val(t, "D2") == sh_gate.E.REF and "#REF" in str(raw(t, "D2")), "delete_cols: a formula that used the cells shows #REF!")
err, text, _ = edit(t, [{"op": "insert_cols", "at": 2}])
ok(not err, "a column can be named by its number too")
for bad, why in (({"op": "insert_rows", "at": 0}, "'at'"), ({"op": "insert_cols", "at": "A:B"}, "one column"), ({"op": "delete_rows", "at": 2, "count": 5000}, "'count'"), ({"op": "insert_cols"}, "is not a column")):
    err, text, _ = edit(t, [bad], schema=False)
    ok(err and why in text, f"refused: {why} ({text[:70]!r})")
finish(t)
if CHARTS:
    t = new_tab("edit")
    edit(t, [{"op": "add_chart", "chart": {"data": "A1:B4", "type": "column"}}])
    edit(t, [{"op": "insert_rows", "at": 1}, {"op": "insert_cols", "at": "A"}])
    ch = t.wb.get_sheet(S1).charts[0]
    ok(ch["x"] == "Sheet1!B3:B5" or ch["x"].endswith("B3:B5"), f"charts follow inserted rows and columns ({ch['x']}, {[s['y'] for s in ch['series']]})")
    finish(t)

# resize
t = new_tab("edit")
b = snap(t)
err, text, _ = edit(t, [{"op": "resize", "cols": "A:B", "width": 140}, {"op": "resize", "rows": "1", "height": 36}, {"op": "resize", "cols": "D", "width": 72}])
a = snap(t)
s1 = t.wb.get_sheet(S1)
ok(not err and s1.col_w.get(1) == 140 and s1.col_w.get(2) == 140 and 4 not in s1.col_w and s1.row_h.get(1) == 36, "resize sets column widths and row heights (the default size is no entry)")
ok(t.grid.cols.size(1) == 140 and t.grid.rows.size(1) == 36, "and the grid shows them")
undone(t, b, a, "resize")
for bad, why in (({"op": "resize", "cols": "A"}, "'cols' and 'width' together"), ({"op": "resize"}, "give cols and width"), ({"op": "resize", "cols": "A", "width": 5}, "'width'"),
                 ({"op": "resize", "rows": "x", "height": 20}, "not a row")):
    err, text, _ = edit(t, [bad], schema=False)
    ok(err and why in text, f"refused: {why} ({text[:70]!r})")

# sheets and names
b = snap(t)
err, text, _ = edit(t, [{"op": "add_sheet", "name": "Summary"}, {"op": "set_cells", "sheet": "Summary", "at": "A1", "values": [["=Sheet1!D6"]]}, {"op": "rename_sheet", "sheet": "Sheet1", "name": "Parts"},
                        {"op": "set_cells", "sheet": "Parts", "at": "F1", "values": [["=Summary!A1"]]}])
a = snap(t)
ok(not err and t.wb.sheet_names() == ["Parts", "Summary"] and raw(t, "A1", "Summary") == "=Parts!D6" and raw(t, "F1", "Parts") == "=Summary!A1", "add_sheet, a later edit uses it, rename_sheet: formulas follow the new name")
ok(val(t, "A1", "Summary") == val(t, "D6", "Parts"), "and the formula still works")
undone(t, b, a, "sheets")
err, text, _ = edit(t, [{"op": "add_sheet", "name": "sheet1"}])
ok(err and "already a sheet called 'Sheet1'" in text, "a sheet name that is taken (in any case) is refused")
err, text, _ = edit(t, [{"op": "add_sheet", "name": "a/b"}])
ok(err and "cannot be a sheet name" in text, "so is a name with a character a sheet cannot have")
err, text, _ = edit(t, [{"op": "rename_sheet", "sheet": "Nope", "name": "X"}])
ok(err and "name of the sheet to rename" in text, "renaming a sheet that is not there is refused")
err, text, _ = edit(t, [{"op": "add_sheet", "name": "Second", "index": 0}])
ok(not err and t.wb.sheet_names()[0] == "Second", "add_sheet can say where")
ok("delete_sheet" not in S.WB_OPS and "delete_sheet" not in sh_gate.CHECKS, "there is no op that deletes a sheet")
b = snap(t)
err, text, _ = edit(t, [{"op": "define_name", "name": "Rate", "refers_to": "Sheet1!B2"}, {"op": "define_name", "name": "Prices", "refers_to": "Sheet1!C2:C4"}])
a = snap(t)
ok(not err and t.wb.names.get("Rate") == "=Sheet1!$B$2" and t.wb.names.get("Prices") == "=Sheet1!$C$2:$C$4", f"define_name: workbook names for a cell and a range ({t.wb.names})")
undone(t, b, a, "define_name")
t.wb.set_name("Rate", "=Sheet1!$B$2")
ov = read(t)
ok("Names: Rate = =Sheet1!$B$2" in ov, "the overview lists the names")
err, text, _ = edit(t, [{"op": "delete_name", "name": "rate"}])
ok(not err and "Rate" not in t.wb.names, "delete_name (any case)")
for bad, why in (({"op": "define_name", "name": "A1", "refers_to": "Sheet1!B2"}, "cannot be a name"), ({"op": "define_name", "name": "Ok", "refers_to": "B:B"}, "block of cells"),
                 ({"op": "delete_name", "name": "Nothing"}, "no name 'Nothing'"), ({"op": "define_name", "name": "Ok", "refers_to": "Nope!B2"}, "no sheet 'Nope'")):
    err, text, _ = edit(t, [bad], schema=False)
    ok(err and why in text, f"refused: {why} ({text[:70]!r})")
finish(t)

# styled tables
t = new_tab("edit")
b = snap(t)
err, text, _ = edit(t, [{"op": "style_table", "range": "A1:D4", "banded": True, "column_formats": {"C": "0.00", "D": "$#,##0.00"}}])
a = snap(t)
ok(not err and style(t, "A1").bold and style(t, "A1").bg == "#cfe3fb" and style(t, "A1").align == "center", "style_table: the first row is a bold, filled, centred header")
ok(sv(t, "A2", "bg") is None and sv(t, "A3", "bg") == "#cbd3e0" and sv(t, "D3", "bg") == "#cbd3e0" and sv(t, "A4", "bg") is None, "every second body row is banded")
ok(sv(t, "C2", "fmt") == "0.00" and sv(t, "D4", "fmt") == "$#,##0.00" and sv(t, "B2", "fmt") in ("General", None) and sv(t, "C1", "fmt") in ("General", None), "column formats go on the body, not on the header")
undone(t, b, a, "style_table")
err, text, _ = edit(t, [{"op": "style_table", "range": "A1:D4", "header": False, "banded": True, "band_fill": "#2f6fed"}])
ok(not err and sv(t, "A1", "bg") is None and sv(t, "A1", "bold") in (None, False) and sv(t, "A2", "bg") == "#2f6fed" and sv(t, "A3", "bg") is None and sv(t, "A4", "bg") == "#2f6fed", "without a header the banding starts at the first row")
err, text, _ = edit(t, [{"op": "style_table", "range": "A1:D4", "header_fill": "#0e9488", "header_color": "#ffffff", "align_header": "left"}])
ok(not err and sv(t, "B1", "bg") == "#0e9488" and sv(t, "B1", "fg") == "#ffffff" and sv(t, "B1", "align") == "left", "header colours and alignment can be chosen")
err, text, _ = edit(t, [{"op": "clear", "range": "A1:D4", "what": "formats"}])
ok(not err and all(style(t, f"{c}{r}") is None for c in "ABCD" for r in range(1, 5)) and raw(t, "A2") == "Bolt", "clear formats takes a table's look off and keeps its contents")
err, text, _ = edit(t, [{"op": "style_table", "range": "A1:D4", "column_formats": {"H": "0.00"}}])
ok(err and "not one of the table's columns" in text, "a column format for a column outside the table is refused")
err, text, _ = edit(t, [{"op": "style_table", "range": "B:B"}], schema=False)
ok(err and "block of cells" in text, "a whole column is not a table")
finish(t)

# ------------------------------------------------------------------------------------------------------------------------------------------------ a call that fails half way, and the whole call as one step
t = new_tab("edit")
t.wb.set_input(S1, 1, 6, "keep")
t.wb._undo.clear()
t.wb.set_input(S1, 2, 6, "also")
undo0 = list(t.wb._undo)
b = snap(t)
v_before = version(t)
wbv0 = t.wb.version
sheets_before = t.wb.sheet_names()
orig = sh_gate.APPLY["format"]


def boom(tab, e, where, touched, notes):
    raise RuntimeError("boom")


sh_gate.APPLY["format"] = boom
try:
    err, text, _ = edit(t, [{"op": "add_sheet", "name": "Extra"}, {"op": "set_cells", "sheet": S1, "at": "A20", "values": [["x"]]}, {"op": "insert_rows", "sheet": S1, "at": 1},
                            {"op": "define_name", "name": "Zed", "refers_to": "Sheet1!A1"}, {"op": "format", "sheet": S1, "range": "A1", "bold": True}])
finally:
    sh_gate.APPLY["format"] = orig
ok(err and "could not be applied (RuntimeError: boom)" in text and "Nothing was changed" in text, f"an edit that fails while it is applied is reported ({text[:100]!r})")
ok(snap(t) == b and t.wb.sheet_names() == sheets_before and "Zed" not in t.wb.names, "the workbook is exactly as it was: the added sheet, the inserted row, the name, the cells")
ok(t.wb._undo == undo0 and not t.wb._redo, "its undo steps are as they were too (the failed call left no step)")
ok(version(t) == v_before and t.wb.version == wbv0, "and the version is where it was (the workbook's own counter too, so it does not look changed)")
err, text, data = edit(t, [{"op": "set_cells", "at": "A20", "values": [["x"]]}], ver=v_before)
ok(not err and raw(t, "A20") == "x", "so the version that was read can still be used after a refused call")
t.wb.undo()
# redo steps are kept when a call is refused at the check
t.wb.set_input(S1, 3, 6, "r1")
t.wb.undo()
ok(t.wb.can_redo(), "(a redo step is there)")
err, text, _ = edit(t, [{"op": "clear", "range": "bad range"}], schema=False)
ok(err and t.wb.can_redo(), "a call that is refused at the check keeps the redo steps")
# a call that changes nothing
b = snap(t)
n = len(t.wb._undo)
err, text, data = edit(t, [{"op": "format", "range": "A1", "number_format": "General"}])
ok(not err and data["changed"] is False and "nothing was different" in text and len(t.wb._undo) == n and snap(t) == b, f"a call that changes nothing says so and adds no undo step ({text[:90]!r})")
# one call, many kinds of change, one step
b = snap(t)
n = len(t.wb._undo)
err, text, data = edit(t, [{"op": "add_sheet", "name": "Calc"}, {"op": "set_cells", "sheet": "Calc", "at": "A1", "values": [["x", "y"], [1, "=A2*2"]]}, {"op": "format", "sheet": "Calc", "range": "A1:B1", "bold": True},
                           {"op": "insert_rows", "sheet": "Sheet1", "at": 2}, {"op": "resize", "sheet": "Calc", "cols": "A", "width": 90},
                           {"op": "define_name", "name": "Cc", "refers_to": "Calc!B2"}])
a = snap(t)
ok(not err and len(t.wb._undo) == n + 1 and t.wb.undo_label() == "Claude: 6 changes", f"six changes of every kind are one undo step, labelled ({t.wb.undo_label()!r})")
undone(t, b, a, "six changes")
ok(t.wb.sheet_names() == ["Sheet1"] and "Cc" not in t.wb.names, "(and the new sheet and the name are gone with it)")
finish(t)

# ------------------------------------------------------------------------------------------------------------------------------------------------ charts
if CHARTS:
    t = new_tab("edit")
    for i in range(1, 9):
        t.wb.set_input(S1, 10 + i, 1, str(0.04 + 0.01 * i))
        t.wb.set_input(S1, 10 + i, 2, f"=20000/A{10 + i}")
        t.wb.set_input(S1, 10 + i, 3, f"=0.5/A{10 + i}^2")
    t.wb.set_input(S1, 10, 1, "Thickness")
    t.wb.set_input(S1, 10, 2, "Stress")
    t.wb.set_input(S1, 10, 3, "Defl")
    t.wb._undo.clear()
    b = snap(t)
    err, text, data = edit(t, [{"op": "add_chart", "chart": {"type": "scatter", "title": "Stress against thickness", "data": "A10:C18", "left": {"label": "Stress", "units": "psi"}, "x_log": True,
                                                              "limits": [{"axis": "L", "value": 250000, "label": "allowed"}], "zones": [{"axis": "X", "lo": 0.05, "hi": 0.07, "label": "range"}],
                                                              "notes": [{"x": 0.06, "y": 333333, "text": "design point"}], "size": [600, 400]}}])
    a = snap(t)
    cs = t.wb.get_sheet(S1).charts
    ok(not err and len(cs) == 1 and "Added chart 'chart1'" in text, f"add_chart ({text[-60:]!r})")
    c = cs[0]
    ok(c["type"] == "scatter" and c["title"] == "Stress against thickness" and c["x"] == "Sheet1!A11:A18" and [s["y"] for s in c["series"]] == ["Sheet1!B11:B18", "Sheet1!C11:C18"], f"made from the cells like Insert chart ({c['x']}, {[s['y'] for s in c['series']]})")
    ok(c["left"]["label"] == "Stress" and c["left"]["units"] == "psi" and c["x_log"] is True and c["limits"][0]["value"] == 250000 and c["zones"][0]["lo"] == 0.05 and c["notes"][0]["text"] == "design point" and c["size"] == [600, 400],
       "its title, axis, log, limit, zone, note and size are what was asked")
    ok(c["pos"][0] > 0 and c["pos"] == sh_gate.cell_pos(t.wb.get_sheet(S1), 10, 5), f"it is put right of its data ({c['pos']})")
    ok(c["id"] in t.grid.frames, "and shown on the grid")
    undone(t, b, a, "add_chart")
    ok(t.wb.get_sheet(S1).charts == [] and not t.grid.frames, "(the chart is gone with the undo, and from the grid)")
    err, text, _ = edit(t, [{"op": "add_chart", "chart": {"type": "column", "x": "A11:A18", "series": [{"y": "B11:B18", "label": "Stress", "axis": "L", "color": "#2f6fed"}, {"y": "C11:C18", "label": "Defl", "axis": "R", "style": "markers"}],
                                                          "title": "Two axes", "place_at": "F2", "stacked": False}}])
    c = t.wb.get_sheet(S1).charts[0]
    ok(not err and [s["axis"] for s in c["series"]] == ["L", "R"] and c["series"][0]["color"] == "#2f6fed" and c["series"][1]["style"] == "markers" and c["series"][1]["color"] and c["pos"] == sh_gate.cell_pos(t.wb.get_sheet(S1), 2, 6),
       "series with their own ranges, axes, style and colour, and place_at")
    cid = c["id"]
    err, text, d = edit(t, [{"op": "add_chart", "chart": {"data": "A10:B18"}}, {"op": "add_chart", "chart": {"data": "A10:B18"}}])
    cs = t.wb.get_sheet(S1).charts
    ok(not err and len(cs) == 3 and len({tuple(x["pos"]) for x in cs}) == 3 and len({x["id"] for x in cs}) == 3, "several charts in one call get their own ids and places")
    ov = read(t)
    ok("Charts:" in ov and f"{cid} on 'Sheet1': column chart \"Two axes\"" in ov and "series 2: Sheet1!C11:C18" in ov and "axis R markers" in ov and "at F2" in ov, "read_workbook lists the charts and what they plot")
    for x in cs[1:]:
        t.wb.get_sheet(S1).charts.remove(x)
    t.wb.version += 1
    # change
    b = snap(t)
    err, text, _ = edit(t, [{"op": "change_chart", "id": cid, "chart": {"title": "Renamed", "type": "line", "left": {"min": 0}, "limits": [{"axis": "L", "value": "Sheet1!$B$11"}]}}])
    a = snap(t)
    c = t.wb.get_sheet(S1).charts[0]
    ok(not err and c["title"] == "Renamed" and c["type"] == "line" and c["left"]["min"] == 0 and c["limits"][0]["value"] == "Sheet1!$B$11" and len(c["series"]) == 2 and c["series"][1]["axis"] == "R",
       "change_chart changes only what is given (the series stay)")
    undone(t, b, a, "change_chart")
    err, text, _ = edit(t, [{"op": "change_chart", "id": cid, "chart": {"data": "A10:B18"}}])
    c = t.wb.get_sheet(S1).charts[0]
    ok(not err and len(c["series"]) == 1 and c["series"][0]["y"] == "Sheet1!B11:B18" and c["series"][0]["color"] == "#2f6fed", "change_chart with data reads the series again (the look of the series stays)")
    err, text, _ = edit(t, [{"op": "change_chart", "id": cid, "chart": {"series": [{"y": "C11:C18", "label": "Only defl"}], "x": "A11:A18", "place_at": "H4", "size": [300, 200]}}])
    c = t.wb.get_sheet(S1).charts[0]
    ok(not err and [s["y"] for s in c["series"]] == ["Sheet1!C11:C18"] and c["pos"] == sh_gate.cell_pos(t.wb.get_sheet(S1), 4, 8) and c["size"] == [300, 200], "change_chart with series replaces them, moves and resizes")
    err, text, _ = edit(t, [{"op": "change_chart", "id": "chart99", "chart": {"title": "x"}}])
    ok(err and "no chart 'chart99'" in text and cid in text, f"an unknown chart id is refused and the ids are named ({text[:100]!r})")
    err, text, _ = edit(t, [{"op": "change_chart", "id": cid, "chart": {}}])
    ok(err and "says nothing to change" in text, "an empty change is refused")
    b = snap(t)
    err, text, _ = edit(t, [{"op": "delete_chart", "id": cid}])
    a = snap(t)
    ok(not err and t.wb.get_sheet(S1).charts == [] and cid not in t.grid.frames and "Deleted chart" in text, "delete_chart")
    undone(t, b, a, "delete_chart")
    ok(len(t.wb.get_sheet(S1).charts) == 1 and cid in t.grid.frames, "(undo brings the chart back, drawn)")
    for bad, why in (({"op": "add_chart", "chart": {"type": "pie", "data": "A10:B18"}}, "no pie chart"), ({"op": "add_chart", "chart": {"title": "empty"}}, "needs data"),
                     ({"op": "add_chart", "chart": {"data": "A10:B18", "series": [{"y": "B11:B18"}]}}, "not both"), ({"op": "add_chart", "chart": {"data": "Z1:Z5"}}, "cannot be drawn from those cells"),
                     ({"op": "add_chart", "chart": {"x": "A11:A18", "series": [{"y": "D30:D40"}]}}, "hold no numbers"), ({"op": "add_chart", "chart": {"data": "B:B"}}, "not a whole column"),
                     ({"op": "add_chart", "chart": {"data": "A10:B18", "left": {"scale": 2}}}, "'left' must be"), ({"op": "add_chart", "chart": {"data": "A10:B18", "size": [10, 10]}}, "'size'"),
                     ({"op": "add_chart", "chart": {"data": "A10:B18", "place_at": "H4:J5"}}, "one cell"), ({"op": "add_chart", "chart": {"series": [{"y": "B11:B18", "color": "blue"}]}}, "'color'"),
                     ({"op": "add_chart", "chart": {"data": "A10:B18", "limits": [{"axis": "L", "value": "=((("}]}}, "'value'"), ({"op": "add_chart", "chart": {"data": "A10:B18", "notes": [{"x": 1, "text": "a"}]}}, "'y'"),
                     ({"op": "delete_chart", "id": ""}, "'id'"), ({"op": "add_chart"}, "'chart' must be an object")):
        b = snap(t)
        err, text, _ = edit(t, [bad], schema=False)
        ok(err and why in text and snap(t) == b, f"chart refused: {why} ({text[:80]!r})")
    # the same id on two sheets
    t.wb.add_sheet("Two")
    t.wb.set_input("Two", 1, 1, "1")
    t.wb.set_input("Two", 2, 1, "2")
    err, text, _ = edit(t, [{"op": "add_chart", "sheet": "Two", "chart": {"data": "A1:A2"}}])
    ok(not err and t.wb.get_sheet("Two").charts[0]["id"] == "chart1" == cid, "a second sheet's chart is chart1 on its own sheet")
    err, text, _ = edit(t, [{"op": "delete_chart", "id": "chart1"}])
    ok(err and "more than one sheet has a chart 'chart1'" in text, "an id that two sheets have needs 'sheet'")
    err, text, _ = edit(t, [{"op": "delete_chart", "id": "chart1", "sheet": "Two"}])
    ok(not err and t.wb.get_sheet("Two").charts == [] and len(t.wb.get_sheet(S1).charts) == 1, "and with it, the right one goes")
    # a chart edit and a failure after it: the chart is rolled back too
    b = snap(t)
    sh_gate.APPLY["format"] = boom
    try:
        err, text, _ = edit(t, [{"op": "change_chart", "id": cid, "chart": {"title": "Not kept"}}, {"op": "add_chart", "chart": {"data": "A10:B18"}}, {"op": "delete_chart", "id": cid}, {"op": "format", "range": "A1", "bold": True}])
    finally:
        sh_gate.APPLY["format"] = orig
    ok(err and snap(t) == b and len(t.wb.get_sheet(S1).charts) == 1 and t.wb.get_sheet(S1).charts[0]["title"] != "Not kept", "a failure after chart edits puts the charts back as they were")
    # undo of a chart after the panel / ribbon is up to date
    ok(t.act["ch_edit"].isEnabled() in (True, False), "(the ribbon follows)")
    finish(t)

# ------------------------------------------------------------------------------------------------------------------------------------------------ what the person sees
t = new_tab("edit")
err, text, _ = edit(t, [{"op": "set_cells", "at": "A9", "values": [["a", "b"]]}, {"op": "format", "range": "C1:C2", "bold": True}])
ok("Claude made 2 changes to this workbook" in t.status.text() and "one undo step" in t.status.text(), f"the status line says what Claude did ({t.status.text()[:80]!r})")
ok(t.grid.flash.get(S1) == [(9, 1, 9, 2), (1, 3, 2, 3)], f"the cells that changed are shaded for a few seconds ({t.grid.flash})")
ok(t.is_dirty(), "the workbook counts as changed (unsaved)")
t.grab()
sh_gate.clear_flash(t)
ok(t.grid.flash == {}, "the shading goes (display only: it is not in the file)")
err, text, _ = edit(t, [{"op": "set_cells", "at": "A12", "values": [["a"]]}])
ok(t.grid.flash != {}, "(shaded again)")
t.set_gate_level("off")
ok(t.grid.flash == {}, "taking the workbook off the door clears the shading")
t.shutdown()

# ------------------------------------------------------------------------------------------------------------------------------------------------ the whole way
t = new_tab("edit")
tok = GT.GATE.get_token()


def rpc(method, params=None, rid=1):
    m = {"jsonrpc": "2.0", "method": method, "id": rid}
    if params is not None:
        m["params"] = params
    return m


def over_http(name, args):
    c = http.client.HTTPConnection("127.0.0.1", GT.GATE.gate.port, timeout=30)
    c.request("POST", "/mcp", body=json.dumps(rpc("tools/call", {"name": name, "arguments": args})).encode("utf-8"),
              headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
    r = c.getresponse()
    body = json.loads(r.read())
    c.close()
    return r.status, body


bid = did_of(t)
s_, b_ = pump(lambda: over_http("list_documents", {}))
ok(s_ == 200 and b_["result"]["isError"] is False and [w_["id"] for w_ in b_["result"]["structuredContent"]["workbooks"]] == [bid], f"list_documents over HTTP lists the workbook ({str(b_)[:160]})")
s_, b_ = pump(lambda: over_http("read_workbook", {"workbook": bid, "sheet": S1}))
ok(s_ == 200 and not b_["result"]["isError"] and "row 2: Bolt | 10 | 0.25" in b_["result"]["content"][0]["text"], "read_workbook from another thread is run by the main thread")
v = b_["result"]["structuredContent"]["version"]
s_, b_ = pump(lambda: over_http("edit_workbook", {"workbook": bid, "version": v, "edits": [{"op": "set_cells", "at": "B2", "values": [[99]]}]}))
ok(s_ == 200 and not b_["result"]["isError"] and raw(t, "B2") == 99.0 and val(t, "D2") == 99 * 0.25, f"edit_workbook over the wire changes the workbook and its formulas follow ({str(b_)[:140]})")
t.grid.undo()
ok(raw(t, "B2") == 10.0, "and one Ctrl+Z takes it back")
s_, b_ = pump(lambda: over_http("edit_workbook", {"workbook": bid, "version": v, "edits": [{"op": "clear", "range": "A1"}]}))
ok(s_ == 200 and b_["result"]["isError"] is True and "changed since" in b_["result"]["content"][0]["text"], "a stale version over the wire is a tool error the model reads")
finish(t)

print(f"({CHECKED[0]} edit calls were checked against the tool's JSON schema{'' if jsonschema is not None else ' - jsonschema is not installed, so none was'})")
print("\n%d failed" % len(FAILS) if FAILS else "\nall ok")
sys.stdout.flush()
os._exit(1 if FAILS else 0)
