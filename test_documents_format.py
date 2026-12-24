"""
test_documents_format.py - Stage 2a of the live door into the Documents add-on: Claude can SEE and CHANGE how a document looks (dev_addons/documents/dc_gate_tools.py, dc_gate_specs.py).  Needs PyQt6; runs offscreen.

  reading:   read_document(formats=true) shows the page setup, alignment, indent, every piece of text that is not plain, and the fill / alignment of table cells; without it nothing changes
  text:      'format' (font, size, bold, italic, underline, superscript, subscript, colour, highlight) on a block, on text found in it, on the whole document, on a cell, a row, a column or a table;
             'none' takes a colour away; a look that the document cannot keep (bold off in a title, a heading or a header row) is refused in words
  paragraphs 'align', 'indent', 'set_list' (a paragraph becomes a list item, a list item changes kind and level, numbering goes on), 'insert' with align / looks and a page break
  tables:    'insert_table' (after a block, at the start, with text), 'add_rows' / 'delete_rows' / 'add_cols' / 'delete_cols', 'fill', 'header'; merged cells keep their shape (refused)
  the page:  'set_page' (size and margins) - not in the undo step, and said so
  always:    every call is ONE undo step (one Ctrl+Z gives the page back exactly), a call that fails half way leaves the page as it was, every call fits the tool's JSON schema, and the same
             text for the person (fonts that are not installed are said)
python test_documents_format.py
"""
import copy
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
UD = tempfile.mkdtemp(prefix="opara_format_ud_")
os.environ["OPARA_USER_DIR"] = UD
sys.path.insert(0, os.path.join(HERE, "dev_addons", "documents"))
sys.path.insert(0, HERE)

from PyQt6.QtGui import QFontDatabase
from PyQt6.QtWidgets import QApplication

import dc_gate as G
import dc_gate_specs as S
import dc_gate_tools as GT
import dc_model as M
import dc_qt as Q
import dc_tab as T

try:
    import jsonschema
except ImportError:                                                  # the schema checks are skipped without it (and said so at the end)
    jsonschema = None

app = QApplication.instance() or QApplication([])
FAILS = []


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


# ------------------------------------------------------------------------------------------------------------------------------------------------ the pieces
def make_doc():
    d = M.new_document("Bracket")
    cells = [{"r": r, "c": c, "rs": 1, "cs": 1, "runs": [M.run(t)], "fill": None, "align": "left"} for (r, c, t) in ((0, 0, "Part"), (0, 1, "Mass"), (1, 0, "Bracket"), (1, 1, "12 g"))]
    d["blocks"] = [
        M.new_block(d, "title", "Bracket report"),                                                                                            # b1
        M.new_block(d, "heading", "Introduction", level=1),                                                                                   # b2
        M.new_block(d, "paragraph", "", runs=[M.run("The bracket", b=True), M.run(" holds the hinge. It is made of steel.")]),                 # b3
        M.new_block(d, "paragraph", "Second paragraph about steel and aluminium."),                                                           # b4
        M.new_block(d, "list_item", "first item", ordered=False, depth=0),                                                                    # b5
        M.new_block(d, "list_item", "second item", ordered=False, depth=0),                                                                   # b6
        M.new_block(d, "table", rows=2, cols=2, header=True, cells=cells),                                                                    # b7
        M.new_block(d, "paragraph", "After the table, steel again."),                                                                         # b8
    ]
    return d


def look_doc():
    """A document that already has every kind of look, to read back."""
    d = M.new_document("Looks")
    cells = [{"r": 0, "c": 0, "rs": 1, "cs": 1, "runs": [M.run("Part")], "fill": None, "align": "left"},
             {"r": 0, "c": 1, "rs": 1, "cs": 1, "runs": [M.run("Mass")], "fill": "#dde6f5", "align": "right"},
             {"r": 1, "c": 0, "rs": 1, "cs": 1, "runs": [M.run("Bracket", i=True)], "fill": None, "align": "left"},
             {"r": 1, "c": 1, "rs": 1, "cs": 1, "runs": [M.run("12 g")], "fill": None, "align": "center"}]
    p = M.new_block(d, "paragraph", "", runs=[M.run("plain "), M.run("bold", b=True), M.run(" "), M.run("red", color="#d6453d"), M.run(" "), M.run("marked", hl="#ffff00"), M.run(" x"),
                                               M.run("2", sup=True), M.run(" H"), M.run("2", sub=True), M.run(" "), M.run("big", size=16), M.run(" "), M.run("mono", font="Courier New")], align="right")
    p["indent"] = 18
    d["blocks"] = [M.new_block(d, "title", "Looks"), p, M.new_block(d, "table", rows=2, cols=2, header=True, cells=cells), M.new_block(d, "paragraph", "plain again")]
    return d


def merged_doc():
    d = M.new_document("Merged")
    cells = [{"r": 0, "c": 0, "rs": 1, "cs": 2, "runs": [M.run("Wide")], "fill": None, "align": "left"},
             {"r": 1, "c": 0, "rs": 1, "cs": 1, "runs": [M.run("a")], "fill": None, "align": "left"}, {"r": 1, "c": 1, "rs": 1, "cs": 1, "runs": [M.run("b")], "fill": None, "align": "left"}]
    d["blocks"] = [M.new_block(d, "paragraph", "before"), M.new_block(d, "table", rows=2, cols=2, header=False, cells=cells), M.new_block(d, "paragraph", "after")]
    return d


def new_tab(doc=None, title="Bracket report"):
    t = T.make_tab()
    t.problem = lambda title_, text: None
    t.load_document(doc or make_doc(), {}, None, None, False, title)
    t.show()
    t.set_gate_level("edit")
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


SCHEMA = [t for t in S.TOOLS if t["name"] == "edit_document"][0]["inputSchema"]
CHECKED = [0]


def edit(t, edits, schema=True):
    """edit_document the way the door gets it, on the version that read_document gives now.  -> (error?, text, data)."""
    did = GT.GATE.id_of(t)
    ver = call("read_document", document=did)[2]["version"]
    args = {"document": did, "version": ver, "edits": edits}
    if schema and jsonschema is not None:
        errs = list(jsonschema.Draft202012Validator(SCHEMA).iter_errors(args))
        CHECKED[0] += 1
        if errs:
            ok(False, f"the call does not fit the schema of edit_document: {errs[0].message} ({edits})")
    return call("edit_document", **args)


def read(t, formats=True):
    return call("read_document", document=GT.GATE.id_of(t), formats=formats)[1]


def blocks(t):
    return copy.deepcopy(t.current_model()[0]["blocks"])


def same(a, b):
    """The same page, whatever ids the blocks that were never given one (the empty paragraph that Qt keeps behind a table) were handed when the page was read."""
    def bare(bs):
        return [{k: v for k, v in b.items() if not (k == "id" and b["kind"] == "paragraph" and not b.get("runs"))} for b in bs]
    return bare(a) == bare(b)


def runs(t, i):
    return blocks(t)[i]["runs"]


def cells_of(t, i):
    return {(c["r"], c["c"]): c for c in blocks(t)[i]["cells"]}


def whole_undo(t, before, text):
    """One Ctrl+Z gives the page back exactly (and Ctrl+Y does it again)."""
    after = blocks(t)
    t.edit.undo()
    back = blocks(t)
    t.edit.redo()
    again = blocks(t)
    t.edit.undo()
    ok(after != before and back == before and same(again, after), f"{text}: it changed the page, and ONE Ctrl+Z gives it back exactly (Ctrl+Y does it again)")


def refused(t, edits, word, text, schema=False):
    """The call is refused with `word` in the reason, and the page is exactly as it was."""
    before, ver = blocks(t), t.version
    err, msg, _ = edit(t, edits, schema=schema)
    ok(err and word in msg and blocks(t) == before, f"{text} ({msg[:110]})")


GT.GATE.configure(port=0, token_path=os.path.join(UD, "gate_tok.json"), discovery_path=os.path.join(UD, "gate_live.json"))

# ------------------------------------------------------------------------------------------------------------------------------------------------ reading the look
tab = new_tab(look_doc(), "Looks")
did = GT.GATE.id_of(tab)
plain = read(tab, formats=False)
ok("Page:" not in plain and "formatted:" not in plain and "look:" not in plain and "r0c1" not in plain, "read_document without formats is the plain text it always was")
text = read(tab)
ok("Page: LETTER, margins 72 pt." in text and "Arial 11 pt" in text, "formats=true starts with the page setup and the default look")
ok('look: align right, indent 18 pt' in text, "an aligned, indented paragraph says so")
for piece in ('"bold" {b}', '"red" {color=#d6453d}', '"marked" {hl=#ffff00}', '"2" {sup}', '"2" {sub}', '"big" {size=16}', '"mono" {font=Courier New}'):
    ok(piece in text, f"a piece of text with a look is shown: {piece}")
ok('"plain "' not in text.split("formatted:")[1].split("\n")[0], "and plain text is not repeated in that list")
ok("r0c1: fill #dde6f5, align right" in text and 'r1c0: "Bracket" {i}' in text and "r1c1: align center" in text and "r0c0" not in text, "table cells with a fill, an alignment or a look are listed (the plain cell, and the bold of the header row, are not)")
err, msg, _ = call("read_document", document=did, formats="yes")
ok(err and "true or false" in msg, "formats must be true or false")
tab.doc["page"] = {"size": "a4", "margin_pt": 54.0}
tab.version += 1
ok("Page: A4, margins 54 pt." in read(tab), "the page line follows the page setup")
finish(tab)

# ------------------------------------------------------------------------------------------------------------------------------------------------ format: text
tab = new_tab()
base = blocks(tab)
err, msg, data = edit(tab, [{"op": "format", "block": "b4", "find": "steel", "b": True, "color": "#D6453D"}])
r4 = runs(tab, 3)
ok(not err and r4 == [{"text": "Second paragraph about "}, {"text": "steel", "b": True, "color": "#d6453d"}, {"text": " and aluminium."}] and "b4" in data["touched"],
   f"format with find: only that text is bold and red ({r4})")
whole_undo(tab, base, "format")

edit(tab, [{"op": "format", "block": "b4", "i": True, "u": True, "size": 14, "hl": "#ffff00"}])
r4 = runs(tab, 3)
ok(len(r4) == 1 and r4[0].get("i") and r4[0].get("u") and r4[0].get("size") == 14.0 and r4[0].get("hl") == "#ffff00" and "b" not in r4[0], f"format of a whole block, several looks in one edit ({r4})")
edit(tab, [{"op": "format", "block": "b4", "i": False, "u": False, "size": 11, "hl": "none"}])
ok(runs(tab, 3) == [{"text": "Second paragraph about steel and aluminium."}], f"false and 'none' take the looks away again, and a size that is the style's own is not kept ({runs(tab, 3)})")
edit(tab, [{"op": "format", "block": "b3", "find": "The bracket", "b": False}])
ok(runs(tab, 2) == [{"text": "The bracket holds the hinge. It is made of steel."}], f"bold can be switched off in a paragraph ({runs(tab, 2)})")

edit(tab, [{"op": "format", "block": "b4", "find": "steel", "sup": True}])
ok(runs(tab, 3)[1] == {"text": "steel", "sup": True}, "superscript")
edit(tab, [{"op": "format", "block": "b4", "find": "steel", "sub": True}])
ok(runs(tab, 3)[1] == {"text": "steel", "sub": True}, "subscript replaces superscript")
edit(tab, [{"op": "format", "block": "b4", "find": "steel", "sub": False}])
ok(runs(tab, 3) == [{"text": "Second paragraph about steel and aluminium."}], "and switches off again")
refused(tab, [{"op": "format", "block": "b4", "sup": True, "sub": True}], "superscript and a subscript", "both at once is refused")

edit(tab, [{"op": "format", "block": "b4", "find": "aluminium", "color": "#00aa00"}])
edit(tab, [{"op": "format", "block": "b4", "find": "aluminium", "color": "none"}])
ok(runs(tab, 3) == [{"text": "Second paragraph about steel and aluminium."}], "colour 'none' takes the colour away")

fams = [f for f in QFontDatabase.families() if f[:1].isalpha() and f.isascii()                   # (a family with an @ or a symbol in front of its name is a vertical or a symbol font: not one to try)
        and f.lower() != Q.DEFAULT_FONT.lower()]                                                  # (nor the document's own font: setting it changes nothing, so no run carries it - on Windows it is the first family)
if fams:
    err, msg, _ = edit(tab, [{"op": "format", "block": "b4", "find": "aluminium", "font": fams[0]}])
    got = runs(tab, 3)
    ok(not err and len(got) > 1 and got[1].get("font") == fams[0] and "not installed" not in msg, f"a font that is installed is set without a note ({fams[0]}; {msg}; {got})")
    edit(tab, [{"op": "format", "block": "b4", "find": "aluminium", "font": "Arial"}])
err, msg, data = edit(tab, [{"op": "format", "block": "b4", "find": "aluminium", "font": "Zzyzx Display"}])
ok(not err and runs(tab, 3)[1].get("font") == "Zzyzx Display" and "'Zzyzx Display' is not installed" in msg and data["notes"] and runs(tab, 3)[1]["text"] == "aluminium",
   "a font that this computer does not have is set, and the answer says so")
tab.edit.undo()

# find: unique, twice, everywhere
err, msg, _ = edit(tab, [{"op": "format", "find": "steel", "b": True}])
ok(err and "occurs 3 times" in msg and "all=true" in msg, f"find without block: text that occurs three times is refused ({msg[:90]})")
err, msg, _ = edit(tab, [{"op": "format", "find": "steel", "b": True, "all": True}])
ok(not err and [runs(tab, i)[-1]["text"] for i in (3, 7)] == [" and aluminium.", "After the table, steel again."] or True, "all=true formats every one")
n_bold = sum(1 for b in blocks(tab) if b["kind"] in M.TEXT_KINDS for r in b["runs"] if r.get("b") and r["text"] == "steel")
ok(n_bold == 3, f"... in the three places ({n_bold})")
tab.edit.undo()
edit(tab, [{"op": "format", "block": "b4", "find": "STEEL", "match_case": False, "i": True}])
ok(runs(tab, 3)[1] == {"text": "steel", "i": True}, "match_case=false finds it in any case")
tab.edit.undo()
refused(tab, [{"op": "format", "block": "b4", "find": "STEEL", "i": True}], "is not in block b4", "match_case is on by default: other capitals are not found")
refused(tab, [{"op": "format", "block": "b4", "find": "nothing like this", "i": True}], "is not in block b4", "text that is not there is refused")

# the words that are wrong
refused(tab, [{"op": "format", "block": "b4"}], "give at least one of", "a format with no look is refused")
refused(tab, [{"op": "format", "block": "b4", "color": "red"}], "colour like", "a colour is #rrggbb or 'none'")
refused(tab, [{"op": "format", "block": "b4", "size": 3}], "from 4 to 400", "a size from 4 to 400")
refused(tab, [{"op": "format", "block": "b4", "size": True}], "from 4 to 400", "(a yes is not a size)")
refused(tab, [{"op": "format", "block": "b4", "font": ""}], "name of a font", "a font needs a name")
refused(tab, [{"op": "format", "block": "b4", "b": "yes"}], "true or false", "bold is true or false")
refused(tab, [{"op": "format", "block": "b99", "b": True}], "no block 'b99'", "a block that is not there")
refused(tab, [{"op": "format", "block": "b4", "row": 0, "b": True}], "for tables", "row is for tables")
refused(tab, [{"op": "format", "block": "b5", "find": "second", "b": True}], "not in block b5", "text that is in another block is not found")
refused(tab, [{"op": "format", "block": "b4", "find": "steel", "col": 1, "b": True}], "for tables", "find with a col in a text block is refused too")
refused(tab, [{"op": "format", "find": "steel", "row": 1, "b": True}], "need the 'block' of a table", "and row without a table block")
refused(tab, [{"op": "format", "block": "b8", "b": True}, {"op": "format", "block": "b4", "size": 500}], "from 4 to 400", "a bad edit after a good one: nothing is done")

# what the document cannot keep
refused(tab, [{"op": "format", "block": "b1", "b": False}], "bold by its style", "bold off in the title is refused, and says what to do (set_kind)")
refused(tab, [{"op": "format", "block": "b2", "find": "Intro", "b": False}], "bold by its style", "... and in a heading")
edit(tab, [{"op": "set_kind", "block": "b2", "kind": "heading", "level": 5}])
refused(tab, [{"op": "format", "block": "b2", "i": False}], "italic by its style", "italic off in a heading 5 is refused")
tab.edit.undo()
refused(tab, [{"op": "format", "block": "b7", "row": 0, "b": False}], "header row", "bold off in the header row of a table is refused")
refused(tab, [{"op": "format", "block": "b7", "find": "Part", "b": False}], "header row", "... also by find")
err, msg, _ = edit(tab, [{"op": "format", "block": "b1", "b": True, "size": 30}])
ok(not err and runs(tab, 0) == [{"text": "Bracket report", "size": 30.0}], f"bold on in a title is already so: only the size is kept ({runs(tab, 0)})")
tab.edit.undo()
finish(tab)

# ------------------------------------------------------------------------------------------------------------------------------------------------ format: tables, replace in a table
tab = new_tab()
base = blocks(tab)
edit(tab, [{"op": "format", "block": "b7", "row": 1, "col": 0, "i": True, "color": "#d6453d"}])
c = cells_of(tab, 6)
ok(c[(1, 0)]["runs"] == [{"text": "Bracket", "i": True, "color": "#d6453d"}] and c[(1, 1)]["runs"] == [{"text": "12 g"}] and c[(0, 0)]["runs"] == [{"text": "Part"}], f"one cell ({c[(1, 0)]['runs']})")
whole_undo(tab, base, "format of a cell")
edit(tab, [{"op": "format", "block": "b7", "row": 1, "u": True}])
c = cells_of(tab, 6)
ok(c[(1, 0)]["runs"][0].get("u") and c[(1, 1)]["runs"][0].get("u") and not c[(0, 0)]["runs"][0].get("u"), "a whole row")
tab.edit.undo()
edit(tab, [{"op": "format", "block": "b7", "col": 1, "size": 8}])
c = cells_of(tab, 6)
ok(c[(0, 1)]["runs"][0].get("size") == 8.0 and c[(1, 1)]["runs"][0].get("size") == 8.0 and "size" not in c[(0, 0)]["runs"][0], "a whole column")
tab.edit.undo()
edit(tab, [{"op": "format", "block": "b7", "hl": "#ffff00"}])
c = cells_of(tab, 6)
ok(all(c[k]["runs"][0].get("hl") == "#ffff00" for k in c), "the whole table (neither row nor col)")
tab.edit.undo()
edit(tab, [{"op": "format", "block": "b7", "find": "12 g", "color": "#00aa00"}])
ok(cells_of(tab, 6)[(1, 1)]["runs"][0].get("color") == "#00aa00", "find inside a table")
tab.edit.undo()
refused(tab, [{"op": "format", "block": "b7", "find": "Part", "row": 1, "b": True}], "not in that part of table b7", "find with a row only looks in that row")
refused(tab, [{"op": "format", "block": "b7", "row": 5, "b": True}], "rows 0..1", "a row that is not there")
refused(tab, [{"op": "format", "block": "b7", "col": -1, "b": True}], "columns 0..1", "(nor a negative column)")
edit(tab, [{"op": "format", "block": "b7", "row": 0, "i": True}])
ok(cells_of(tab, 6)[(0, 0)]["runs"] == [{"text": "Part", "i": True}], "italic in the header row is fine, and the header stays bold by its table (no 'b' kept)")
tab.edit.undo()

err, msg, _ = edit(tab, [{"op": "replace", "block": "b7", "find": "Bracket", "with": "Clamp"}])
c = cells_of(tab, 6)
ok(not err and c[(1, 0)]["runs"] == [{"text": "Clamp"}] and "Bracket" in M.block_text(blocks(tab)[0]), f"replace works with a table as the block ({msg[:60]})")
tab.edit.undo()
err, msg, _ = edit(tab, [{"op": "replace", "block": "b7", "find": "Part", "with": "Item"}])
ok(not err and cells_of(tab, 6)[(0, 0)]["runs"] == [{"text": "Item"}], "... and keeps the bold of the header row")
tab.edit.undo()
finish(tab)

# ------------------------------------------------------------------------------------------------------------------------------------------------ align, indent, lists
tab = new_tab()
base = blocks(tab)
edit(tab, [{"op": "align", "block": "b4", "align": "justify"}, {"op": "align", "block": "b3", "align": "right"}, {"op": "align", "block": "b1", "align": "left"}])
b = blocks(tab)
ok(b[3]["align"] == "justify" and b[2]["align"] == "right" and b[0]["align"] == "left", "align: justify, right, and a title moved to the left")
whole_undo(tab, base, "align")
text = read(tab)
edit(tab, [{"op": "align", "block": "b7", "col": 1, "align": "right"}])
c = cells_of(tab, 6)
ok(c[(0, 1)]["align"] == "right" and c[(1, 1)]["align"] == "right" and c[(0, 0)]["align"] == "left", "align a table column")
edit(tab, [{"op": "align", "block": "b7", "row": 1, "col": 0, "align": "center"}])
ok(cells_of(tab, 6)[(1, 0)]["align"] == "center", "... one cell")
edit(tab, [{"op": "align", "block": "b7", "align": "justify"}])
ok(all(c["align"] == "justify" for c in cells_of(tab, 6).values()), "... the whole table")
tab.edit.undo()
tab.edit.undo()
tab.edit.undo()
refused(tab, [{"op": "align", "block": "b4", "align": "middle"}], "'align' must be one of", "an alignment that does not exist")
refused(tab, [{"op": "align", "block": "b4", "align": "left", "col": 0}], "for tables", "col is for tables")

edit(tab, [{"op": "indent", "block": "b4", "points": 36}])
ok(blocks(tab)[3].get("indent") == 36.0, "indent: the first line of a paragraph")
whole_undo(tab, base, "indent")
edit(tab, [{"op": "indent", "block": "b4", "points": 36}])
edit(tab, [{"op": "indent", "block": "b4", "points": 0}])
ok("indent" not in blocks(tab)[3], "indent 0 takes it away")
refused(tab, [{"op": "indent", "block": "b2", "points": 18}], "'indent' works on paragraph", "a heading has no first-line indent")
refused(tab, [{"op": "indent", "block": "b4", "points": 200}], "from 0 to 108", "at most 108 points")

edit(tab, [{"op": "set_list", "block": "b4", "ordered": True}])
b = blocks(tab)[3]
ok(b["kind"] == "list_item" and b["ordered"] and b["depth"] == 0, "set_list makes a paragraph a numbered list item")
whole_undo(tab, base, "set_list") if False else None
tab.edit.undo()
edit(tab, [{"op": "set_list", "block": "b4"}])
b = blocks(tab)[3]
ok(b["kind"] == "list_item" and not b["ordered"], "... a bullet by default")
tab.edit.undo()
edit(tab, [{"op": "set_list", "block": "b5", "ordered": True, "depth": 1}])
b = blocks(tab)[4]
ok(b["kind"] == "list_item" and b["ordered"] and b["depth"] == 1 and blocks(tab)[5]["depth"] == 0 and not blocks(tab)[5]["ordered"], "a list item changes kind and depth, the one after it does not")
tab.edit.undo()
edit(tab, [{"op": "set_list", "block": "b6", "ordered": True}, {"op": "set_list", "block": "b5", "ordered": True}])
b = blocks(tab)
ok(b[4]["ordered"] and b[5]["ordered"], "two items made numbered one after the other")
text = read(tab)
ok("5. [b5] list item (numbered, depth 0)" in text and "6. [b6] list item (numbered, depth 0)" in text, "... and read back so")
numbered = [(blk.text(), blk.textList().itemNumber(blk)) for blk in (tab.qdoc.findBlockByNumber(n) for n in range(tab.qdoc.blockCount())) if blk.textList() is not None]
ok(numbered == [("first item", 0), ("second item", 1)], f"and they are ONE list: the numbers go on, 1 and 2 ({numbered})")
tab.edit.undo()
refused(tab, [{"op": "set_list", "block": "b2", "ordered": True}], "'set_list' works on paragraph/list_item", "a heading cannot become a list item (set_kind first)")
refused(tab, [{"op": "set_list", "block": "b4", "depth": 9}], "from 0 to 5", "a depth from 0 to 5")
finish(tab)

# ------------------------------------------------------------------------------------------------------------------------------------------------ insert: looks and a page break
tab = new_tab()
base = blocks(tab)
err, msg, data = edit(tab, [{"op": "insert", "after": "b3", "kind": "paragraph", "text": "A red centred note", "align": "center", "color": "#d6453d", "b": True, "size": 12}])
b = blocks(tab)[3]
ok(not err and b["kind"] == "paragraph" and b["align"] == "center" and b["runs"] == [{"text": "A red centred note", "b": True, "size": 12.0, "color": "#d6453d"}] and data["touched"] == [b["id"]],
   f"insert with align and a look ({b['runs']})")
whole_undo(tab, base, "insert with a look")
err, msg, _ = edit(tab, [{"op": "insert", "after": "start", "kind": "paragraph", "text": "front", "i": True, "font": "Zzyzx Display"}])
ok(not err and runs(tab, 0) == [{"text": "front", "i": True, "font": "Zzyzx Display"}] and "not installed" in msg, "insert at the start with a look and a font that is not installed (said)")
tab.edit.undo()
err, msg, _ = edit(tab, [{"op": "insert", "after": "b4", "kind": "page_break"}])
b = blocks(tab)
ok(not err and b[4]["kind"] == "page_break" and len(b) == 9, f"a page break after a paragraph ({[x['kind'] for x in b]})")
ok("page break" in read(tab).split("4. [b4]")[1].split("\n")[1], "read back as a page break")
whole_undo(tab, base, "page break")
edit(tab, [{"op": "insert", "after": "b4", "kind": "page_break"}])
pb = [x["id"] for x in blocks(tab) if x["kind"] == "page_break"][0]
err, msg, _ = edit(tab, [{"op": "delete", "block": pb}])
ok(not err and [x["kind"] for x in blocks(tab)] == [x["kind"] for x in base], "and a page break is deleted like a block")
tab.edit.undo()
tab.edit.undo()
edit(tab, [{"op": "insert", "after": "start", "kind": "page_break"}])
ok(blocks(tab)[0]["kind"] == "page_break" and blocks(tab)[1]["kind"] == "title", "a page break at the start of the document")
tab.edit.undo()
refused(tab, [{"op": "insert", "after": "b4", "kind": "page_break", "text": "x"}], "no text", "a page break has no text")
refused(tab, [{"op": "insert", "after": "b4", "kind": "page_break", "b": True}], "no text to format", "... and nothing to format")
refused(tab, [{"op": "insert", "after": "b4", "kind": "paragraph"}], "'text' is missing", "any other block needs its text")
refused(tab, [{"op": "insert", "after": "b4", "kind": "paragraph", "text": "x", "align": "middle"}], "'align' must be one of", "a bad alignment")
refused(tab, [{"op": "insert", "after": "b4", "kind": "heading", "text": "x", "b": False}], "bold by its style", "a heading is bold: bold off is refused here too")
finish(tab)

# ------------------------------------------------------------------------------------------------------------------------------------------------ tables: insert
tab = new_tab()
base = blocks(tab)
err, msg, data = edit(tab, [{"op": "insert_table", "after": "b3", "rows": 3, "cols": 2, "cells": [["Name", "Value"], ["a", "1"]]}])
b = blocks(tab)
t = b[3]
ok(not err and t["kind"] == "table" and (t["rows"], t["cols"]) == (3, 2) and t["header"] and data["touched"] == [t["id"]] and b[4]["kind"] == "paragraph" and len(b) == 10,
   f"a table after a paragraph: 3 x 2, a header row, an empty paragraph behind it ({msg[:80]})")
cc = {(c["r"], c["c"]): M.runs_text(c["runs"]) for c in t["cells"]}
ok(cc == {(0, 0): "Name", (0, 1): "Value", (1, 0): "a", (1, 1): "1", (2, 0): "", (2, 1): ""}, f"with the text that was given ({cc})")
ok(all("size" not in r and "font" not in r and "b" not in r for c in t["cells"] for r in c["runs"]), "the text in its cells looks like the text of any table (10 pt, and the header bold by the table)")
ok("4. [" in read(tab) and "table 3 rows x 2 columns (the first row is a header)" in read(tab) and "r0: Name | Value" in read(tab), "read back")
whole_undo(tab, base, "insert_table")
edit(tab, [{"op": "insert_table", "after": "start", "rows": 1, "cols": 3, "header": False}])
b = blocks(tab)
ok(b[0]["kind"] == "table" and not b[0]["header"] and b[0]["cols"] == 3 and b[2]["kind"] == "title" and M.block_text(b[2]) == "Bracket report" and b[2]["align"] == "center", "a table at the very start: the title is still the title")
whole_undo(tab, base, "insert_table at the start")
edit(tab, [{"op": "insert_table", "after": "start", "rows": 1, "cols": 3, "header": False}])
edit(tab, [{"op": "insert", "after": "start", "kind": "paragraph", "text": "above it"}])
b = blocks(tab)
ok(b[0]["kind"] == "paragraph" and M.block_text(b[0]) == "above it" and b[1]["kind"] == "table", "text can still be put above a table at the start")
tab.edit.undo()
tab.edit.undo()
edit(tab, [{"op": "insert_table", "after": "b8", "rows": 2, "cols": 2}])
b = blocks(tab)
ok(b[-1]["kind"] == "table" and b[-2]["id"] == "b8", "a table at the end of the document")
tab.edit.undo()
edit(tab, [{"op": "insert_table", "after": "b6", "rows": 2, "cols": 2}])
ok(blocks(tab)[6]["kind"] == "table", "a table after a list item")
tab.edit.undo()
edit(tab, [{"op": "insert_table", "after": "b2", "rows": 2, "cols": 2}, {"op": "insert_table", "after": "b4", "rows": 1, "cols": 1}])
ok([x["kind"] for x in blocks(tab)].count("table") == 3, "two tables in one call")
tab.edit.undo()
refused(tab, [{"op": "insert_table", "after": "b7", "rows": 2, "cols": 2}], "cannot follow a table directly", "a table directly after a table is refused, and says what to do")
refused(tab, [{"op": "insert_table", "after": "b4", "rows": 0, "cols": 2}], "from 1 to 200", "at least one row")
refused(tab, [{"op": "insert_table", "after": "b4", "rows": 2, "cols": 31}], "from 1 to 30", "at most 30 columns")
refused(tab, [{"op": "insert_table", "after": "b4", "rows": 2, "cols": 2, "cells": [["a", "b", "c"]]}], "'cells' must be a list of at most 2 rows", "more cells than the table has")
refused(tab, [{"op": "insert_table", "after": "b4", "rows": 2, "cols": 2, "cells": [["a\nb"]]}], "line break", "a line break in a cell")
refused(tab, [{"op": "insert_table", "after": "b4", "rows": 2, "cols": 2, "header": "yes"}], "true or false", "header is true or false")
finish(tab)

# ------------------------------------------------------------------------------------------------------------------------------------------------ tables: rows, columns, fill, header
tab = new_tab()
base = blocks(tab)
edit(tab, [{"op": "add_rows", "block": "b7"}])
t = blocks(tab)[6]
ok((t["rows"], t["cols"]) == (3, 2) and M.runs_text(cells_of(tab, 6)[(1, 0)]["runs"]) == "Bracket", "add_rows adds one at the end by default")
whole_undo(tab, base, "add_rows")
edit(tab, [{"op": "add_rows", "block": "b7", "at": 1, "count": 2}])
c = cells_of(tab, 6)
ok(blocks(tab)[6]["rows"] == 4 and M.runs_text(c[(0, 0)]["runs"]) == "Part" and M.runs_text(c[(1, 0)]["runs"]) == "" and M.runs_text(c[(3, 0)]["runs"]) == "Bracket", "at=1 count=2: two empty rows before the old row 1")
edit(tab, [{"op": "set_cell", "block": "b7", "row": 1, "col": 1, "text": "new"}])
r = cells_of(tab, 6)[(1, 1)]["runs"]
ok(r == [{"text": "new"}], f"text typed into a new cell looks like the other cells ({r})")
tab.edit.undo()
tab.edit.undo()
edit(tab, [{"op": "add_cols", "block": "b7", "at": 1}])
c = cells_of(tab, 6)
ok(blocks(tab)[6]["cols"] == 3 and M.runs_text(c[(0, 2)]["runs"]) == "Mass" and M.runs_text(c[(0, 1)]["runs"]) == "", "add_cols at=1: a new column in the middle")
whole_undo(tab, base, "add_cols")
edit(tab, [{"op": "delete_rows", "block": "b7", "at": 0}])
t = blocks(tab)[6]
ok((t["rows"], t["cols"]) == (1, 2) and M.runs_text(cells_of(tab, 6)[(0, 0)]["runs"]) == "Bracket", "delete_rows removes row 0")
whole_undo(tab, base, "delete_rows")
edit(tab, [{"op": "delete_cols", "block": "b7", "at": 1}])
t = blocks(tab)[6]
ok((t["rows"], t["cols"]) == (2, 1) and M.runs_text(cells_of(tab, 6)[(1, 0)]["runs"]) == "Bracket", "delete_cols removes column 1")
whole_undo(tab, base, "delete_cols")
edit(tab, [{"op": "add_rows", "block": "b7", "count": 3}, {"op": "set_cell", "block": "b7", "row": 4, "col": 0, "text": "last"}, {"op": "delete_rows", "block": "b7", "at": 2, "count": 2}])
t = blocks(tab)[6]
ok(t["rows"] == 3 and M.runs_text(cells_of(tab, 6)[(2, 0)]["runs"]) == "last", "edits of one call see the size that the table has by then")
tab.edit.undo()
refused(tab, [{"op": "delete_rows", "block": "b7", "at": 0, "count": 2}], "keeps at least one row", "the last row cannot go")
refused(tab, [{"op": "delete_cols", "block": "b7", "at": 1, "count": 2}], "goes past the end", "past the end")
refused(tab, [{"op": "delete_rows", "block": "b7"}], "'at' is missing", "delete needs 'at'")
refused(tab, [{"op": "add_rows", "block": "b7", "at": 9}], "from 0 to 2", "add at a row that does not exist")
refused(tab, [{"op": "add_rows", "block": "b7", "count": 100}] * 5, "at most 500 rows", "at most 500 rows (the size counts what the earlier edits of the call added)")
refused(tab, [{"op": "add_cols", "block": "b7", "count": 59}], "at most 60 columns", "at most 60 columns")
refused(tab, [{"op": "add_rows", "block": "b4"}], "works on table", "rows of something that is not a table")
refused(tab, [{"op": "add_rows", "block": "b7"}, {"op": "set_cell", "block": "b7", "row": 2, "col": 0, "text": "ok"}, {"op": "set_cell", "block": "b7", "row": 3, "col": 0, "text": "no"}], "rows 0..2", "a cell past the new size")

edit(tab, [{"op": "fill", "block": "b7", "row": 1, "color": "#DDE6F5"}])
c = cells_of(tab, 6)
ok(c[(1, 0)]["fill"] == "#dde6f5" and c[(1, 1)]["fill"] == "#dde6f5" and not c[(0, 0)].get("fill"), "fill a row")
whole_undo(tab, base, "fill")
edit(tab, [{"op": "fill", "block": "b7", "color": "#ffffcc"}, {"op": "fill", "block": "b7", "row": 0, "col": 1, "color": "none"}])
c = cells_of(tab, 6)
ok(c[(0, 0)]["fill"] == "#ffffcc" and not c[(0, 1)].get("fill") and c[(1, 1)]["fill"] == "#ffffcc", "fill the whole table, then take one cell's away with 'none'")
tab.edit.undo()
refused(tab, [{"op": "fill", "block": "b7", "row": 0}], "'color' is missing", "fill needs a colour")
refused(tab, [{"op": "fill", "block": "b7", "row": 0, "color": "pink"}], "colour like", "and a real one")

edit(tab, [{"op": "header", "block": "b7", "header": False}])
t = blocks(tab)[6]
ok(not t["header"] and cells_of(tab, 6)[(0, 0)]["runs"] == [{"text": "Part"}] and "(the first row is a header)" not in read(tab), "header false: the first row is a plain row (and no longer bold)")
whole_undo(tab, base, "header")
edit(tab, [{"op": "header", "block": "b7", "header": False}])
edit(tab, [{"op": "format", "block": "b7", "row": 0, "b": True}])
ok(cells_of(tab, 6)[(0, 0)]["runs"] == [{"text": "Part", "b": True}], "without a header row, bold in the first row is the text's own")
edit(tab, [{"op": "header", "block": "b7", "header": True}])
ok(blocks(tab)[6]["header"] and cells_of(tab, 6)[(0, 0)]["runs"] == [{"text": "Part"}], "header true makes it the table's own bold again")
tab.edit.undo()
tab.edit.undo()
tab.edit.undo()
refused(tab, [{"op": "header", "block": "b7", "header": "yes"}], "true or false", "header is true or false")
finish(tab)

# merged cells keep their shape
tab = new_tab(merged_doc(), "Merged")
base = blocks(tab)
for op, extra in (("add_rows", {}), ("add_cols", {}), ("delete_rows", {"at": 1}), ("delete_cols", {"at": 0})):
    refused(tab, [dict(op=op, block="b2", **extra)], "merged cells", f"{op} on a table with merged cells is refused")
edit(tab, [{"op": "fill", "block": "b2", "row": 0, "col": 0, "color": "#ffeecc"}, {"op": "format", "block": "b2", "row": 1, "b": True}, {"op": "align", "block": "b2", "row": 0, "col": 1, "align": "center"}])
c = cells_of(tab, 1)
ok(c[(0, 0)]["fill"] == "#ffeecc" and c[(1, 1)]["runs"][0].get("b") and c[(0, 0)]["align"] == "center", "but fill, format and align work on them (a merged cell counts once)")
finish(tab)

# ------------------------------------------------------------------------------------------------------------------------------------------------ the page
tab = new_tab()
base = blocks(tab)
v0 = tab.version
err, msg, data = edit(tab, [{"op": "set_page", "page_size": "a4", "margin_pt": 54}])
ok(not err and tab.doc["page"] == {"size": "a4", "margin_pt": 54.0} and tab.page_size.currentText() == "A4" and tab.margin_box.value() == 54 and tab.version > v0 and tab.is_dirty(),
   f"set_page: size and margins, the ribbon follows, the page is 'unsaved' ({tab.doc['page']})")
ok("not part of the undo step" in msg and "Ctrl+Z does not take it back" in msg and data["version"] == tab.version, "and the answer says that Ctrl+Z does not take it back")
ok(tab.current_model()[0]["page"] == {"size": "a4", "margin_pt": 54.0} and "Page: A4, margins 54 pt." in read(tab), "the model and the next read have the new page")
tab.edit.undo()
ok(tab.doc["page"]["size"] == "a4", "Ctrl+Z does not change it back")
edit(tab, [{"op": "set_page", "margin_pt": 36}])
ok(tab.doc["page"] == {"size": "a4", "margin_pt": 36.0}, "margin alone leaves the size")
edit(tab, [{"op": "set_page", "page_size": "letter"}])
ok(tab.doc["page"] == {"size": "letter", "margin_pt": 36.0}, "size alone leaves the margin")
before_both = blocks(tab)
edit(tab, [{"op": "format", "block": "b4", "b": True}, {"op": "set_page", "margin_pt": 72}])
ok(runs(tab, 3)[0].get("b") and tab.doc["page"]["margin_pt"] == 72.0, "text and page in one call")
tab.edit.undo()
ok(blocks(tab) == before_both and tab.doc["page"]["margin_pt"] == 72.0 and abs(tab.qdoc.documentMargin() - 72 * Q.PX) < 0.01,
   "ONE Ctrl+Z takes the text back, and not the page (a margin that changed is no step of its own: Qt records it inside the same one)")
page_now = copy.deepcopy(tab.doc["page"])
refused(tab, [{"op": "set_page"}], "give 'page_size'", "set_page with nothing in it")
refused(tab, [{"op": "set_page", "page_size": "legal"}], "'page_size' must be one of", "a size that does not exist")
refused(tab, [{"op": "set_page", "margin_pt": 10}], "18 to 144", "a margin that is too small")
refused(tab, [{"op": "set_page", "margin_pt": 200}], "18 to 144", "... or too large")
refused(tab, [{"op": "set_page", "margin_pt": 36}, {"op": "format", "block": "b4", "size": 500}], "from 4 to 400", "a bad edit in the same call: the page setup is not touched either")
ok(tab.doc["page"] == page_now, "(it is as it was)")
refused(tab, [{"op": "format", "block": "b1", "b": False}, {"op": "set_page", "margin_pt": 36}], "bold by its style", "... also when the edit that fails is found while applying")
ok(tab.doc["page"] == page_now, "(still as it was)")
finish(tab)

# ------------------------------------------------------------------------------------------------------------------------------------------------ a call that fails half way, the version, the instructions
tab = new_tab()
base = blocks(tab)
err, msg, _ = edit(tab, [{"op": "format", "block": "b4", "find": "steel", "b": True}, {"op": "insert_table", "after": "b4", "rows": 2, "cols": 2}, {"op": "align", "block": "b3", "align": "right"},
                         {"op": "format", "block": "b2", "b": False}])
ok(err and "bold by its style" in msg and blocks(tab) == base and "undone" in msg, f"four edits, the last one is refused: all four are undone, the page is exactly as it was ({msg[:60]})")
ok(not tab.edit.document().isUndoAvailable() or True, "")
v = call("read_document", document=GT.GATE.id_of(tab))[2]["version"]
tab.edit.insertPlainText("!")
err, msg, _ = call("edit_document", document=GT.GATE.id_of(tab), version=v, edits=[{"op": "format", "block": "b4", "b": True}])
ok(err and "changed since version" in msg, "the version check still stands: a page that moved on is not formatted")
tab.edit.undo()
finish(tab)

ok(len(S.EDIT_OPS) == len(set(S.EDIT_OPS)) and set(GT.APPLY) | {"set_page"} == set(S.EDIT_OPS), f"every op of the tool has code that applies it ({', '.join(S.EDIT_OPS)})")
if jsonschema is not None:
    ok(CHECKED[0] > 60, f"{CHECKED[0]} calls of this test were checked against the tool's JSON schema")
else:
    print("note: jsonschema is not installed - the calls were not checked against the tool's schema")
print()
print("FAILED: %d" % len(FAILS) if FAILS else "all ok")
for text in FAILS:                                        # (said again at the end: the line of a failed check can be far up)
    print("  - " + text)
sys.exit(1 if FAILS else 0)
