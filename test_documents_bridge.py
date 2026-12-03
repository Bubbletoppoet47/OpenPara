"""
test_documents_bridge.py - the document model in a Qt text document and back (dev_addons/documents/dc_qt.py).  Needs PyQt6; runs without a screen (offscreen).

  1. A document with every kind of block loads into a QTextDocument and comes back the same (text, formats, lists, table cells, picture size, ids, where-it-came-from).
  2. The model that comes back is valid and survives a second trip unchanged.
  3. Editing: splitting a paragraph gives the second half a fresh id and no prov; a heading style change keeps the id; typing adds text; deleting a block removes it.
  4. What the model cannot keep (a picture in a line) is dropped and reported in plain words.
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "dev_addons", "documents"))

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice
from PyQt6.QtGui import QColor, QGuiApplication, QImage, QTextCursor, QTextDocument
from PyQt6.QtWidgets import QApplication

import dc_model as M
import dc_qt as Q

app = QApplication.instance() or QApplication([])


def png(w, h, colour="#2f6fed"):
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(colour))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def sample():
    d = M.new_document("Sample")
    d["blocks"] = [
        M.new_block(d, "title", "A Study of Things"),
        M.new_block(d, "heading", "1 Introduction", level=1),
        M.new_block(d, "paragraph", runs=[M.run("Plain, "), M.run("bold", b=True), M.run(" "), M.run("italic", i=True), M.run(" "), M.run("under", u=True), M.run(" x"),
                                           M.run("2", sup=True), M.run(" H"), M.run("2", sub=True), M.run("O "), M.run("marked", hl="#dabe8f"), M.run(" "),
                                           M.run("red", color="#ab4340"), M.run(" "), M.run("serif", font="Times New Roman"), M.run(" "), M.run("big", size=16.0)]),
        M.new_block(d, "paragraph", "Centered line.", align="center"),
        M.new_block(d, "paragraph", "Indented first line.", indent=18.0),
        M.new_block(d, "heading", "1.1 Details", level=2),
        M.new_block(d, "list_item", "bullet one"),
        M.new_block(d, "list_item", "nested bullet", depth=1),
        M.new_block(d, "list_item", "bullet two"),
        M.new_block(d, "list_item", "step one", ordered=True),
        M.new_block(d, "list_item", "step two", ordered=True),
        M.new_block(d, "paragraph", "Between lists."),
        M.new_block(d, "list_item", "bullet after", ordered=False),
    ]
    tb = M.new_block(d, "table", rows=3, cols=3, header=True)
    for c in tb["cells"]:
        c["runs"] = [M.run(f"r{c['r']}c{c['c']}")]
    tb["cells"][1]["fill"] = "#cfe3fb"
    tb["cells"][4]["align"] = "right"
    # a cell that spans two columns in the last row
    tb["cells"] = [c for c in tb["cells"] if not (c["r"] == 2 and c["c"] == 1) and not (c["r"] == 2 and c["c"] == 2)]
    for c in tb["cells"]:
        if c["r"] == 2 and c["c"] == 0:
            c["cs"] = 3
            c["runs"] = [M.run("spans all three")]
    d["blocks"].append(tb)
    d["blocks"].append(M.new_block(d, "paragraph", "After the table."))
    fig = M.new_block(d, "figure", image="media/fig1.png", w=180.0, h=90.0, alt="a blue box")
    d["blocks"].append(fig)
    d["blocks"].append(M.new_block(d, "caption", "Figure 1. A blue box."))
    d["blocks"].append(M.new_block(d, "page_break"))
    d["blocks"].append(M.new_block(d, "paragraph", "On the next page."))
    d["blocks"][2]["prov"] = {"page": 1, "bbox": [72.0, 100.0, 540.0, 130.0]}
    d["blocks"][2]["notes"] = ["Reading order was guessed here."]
    d["blocks"][5]["prov"] = {"page": 2, "bbox": [72.0, 200.0, 300.0, 220.0]}
    return d, {"media/fig1.png": png(360, 180)}


def norm_runs(runs):
    return [{k: v for k, v in r.items()} for r in M.normalize_runs(runs)]


def same_block(a, b, where):
    assert a["kind"] == b["kind"], (where, a["kind"], b["kind"])
    assert a["id"] == b["id"], (where, a["id"], b["id"])
    k = a["kind"]
    if k in M.TEXT_KINDS:
        assert norm_runs(a["runs"]) == norm_runs(b["runs"]), (where, a["runs"], b["runs"])
        da = "center" if k == "title" else "left"
        assert a.get("align", da) == b.get("align", da), (where, "align", a.get("align"), b.get("align"))
        if k == "heading":
            assert a["level"] == b["level"], where
        if k == "list_item":
            assert bool(a.get("ordered")) == bool(b.get("ordered")), (where, "ordered")
            assert a.get("depth", 0) == b.get("depth", 0), (where, "depth", a.get("depth"), b.get("depth"))
        assert round(a.get("indent", 0)) == round(b.get("indent", 0)), (where, "indent", a.get("indent"), b.get("indent"))
    elif k == "table":
        assert (a["rows"], a["cols"], bool(a["header"])) == (b["rows"], b["cols"], bool(b["header"])), (where, "shape")
        ca = {(c["r"], c["c"]): c for c in a["cells"]}
        cb = {(c["r"], c["c"]): c for c in b["cells"]}
        # a cell that was merged is covered: only the cells that start something are compared
        for key, c in ca.items():
            d = cb.get(key)
            assert d is not None, (where, "cell missing", key)
            assert M.runs_text(c["runs"]) == M.runs_text(d["runs"]), (where, key, c["runs"], d["runs"])
            assert (c.get("rs", 1), c.get("cs", 1)) == (d.get("rs", 1), d.get("cs", 1)), (where, key, "span")
            assert (c.get("fill") or None) == (d.get("fill") or None), (where, key, "fill", c.get("fill"), d.get("fill"))
            assert c.get("align", "left") == d.get("align", "left"), (where, key, "align")
    elif k == "figure":
        assert a["image"] == b["image"], where
        assert abs(a["w"] - b["w"]) < 0.5 and abs(a["h"] - b["h"]) < 0.5, (where, a["w"], b["w"], a["h"], b["h"])
        assert a.get("alt", "") == b.get("alt", ""), (where, "alt")
    assert a.get("prov") == b.get("prov"), (where, "prov", a.get("prov"), b.get("prov"))
    assert a.get("notes", []) == b.get("notes", []), (where, "notes")


def main():
    doc, media = sample()
    M.validate(doc)
    q = QTextDocument()
    Q.load_into(q, doc, media)
    assert not q.isModified()
    assert not q.isUndoAvailable()
    back = Q.to_model(q, doc, media)
    M.validate(back)
    assert len(back["blocks"]) == len(doc["blocks"]), (len(back["blocks"]), len(doc["blocks"]), [b["kind"] for b in back["blocks"]])
    for i, (a, b) in enumerate(zip(doc["blocks"], back["blocks"])):
        same_block(a, b, f"block {i} ({a['kind']})")
    assert back["title"] == "Sample" and back["page"] == doc["page"]
    assert M.document_text(back) == M.document_text(doc)

    # a second trip changes nothing
    q2 = QTextDocument()
    Q.load_into(q2, back, media)
    again = Q.to_model(q2, back, media)
    for i, (a, b) in enumerate(zip(back["blocks"], again["blocks"])):
        same_block(a, b, f"second trip block {i}")
    assert len(again["blocks"]) == len(back["blocks"])

    # the lists are real lists: two separate numbered/bulleted runs, one nested
    lists = []
    blk = q.begin()
    while blk.isValid():
        if blk.textList() is not None:
            lists.append((blk.text(), blk.textList().format().indent()))
        blk = blk.next()
    assert [t for t, _ in lists] == ["bullet one", "nested bullet", "bullet two", "step one", "step two", "bullet after"], lists
    assert [i for _, i in lists] == [1, 2, 1, 1, 1, 1], lists

    # editing: split the first paragraph in the middle
    ids_before = [b["id"] for b in back["blocks"]]
    cur = QTextCursor(q)
    blk = q.begin()
    while blk.isValid() and blk.text() != "Centered line.":
        blk = blk.next()
    cur.setPosition(blk.position() + 4)
    cur.insertBlock()
    cur.insertText("TYPED ")
    edited = Q.to_model(q, back, media)
    M.validate(edited)
    ids = [b["id"] for b in edited["blocks"]]
    assert len(ids) == len(set(ids)), ids
    assert len(ids) == len(ids_before) + 1
    i = [M.block_text(b) for b in edited["blocks"]].index("Cent")
    assert edited["blocks"][i]["id"] == back["blocks"][3]["id"]
    assert edited["blocks"][i + 1]["id"] not in ids_before, "the new half needs a fresh id"
    assert M.block_text(edited["blocks"][i + 1]) == "TYPED ered line."
    assert edited["blocks"][i + 1]["align"] == "center"

    # the half of a split block that is not first has no prov
    cur = QTextCursor(q)
    blk = q.begin()
    while blk.isValid() and not blk.text().startswith("Plain, "):
        blk = blk.next()
    cur.setPosition(blk.position() + 6)
    cur.insertBlock()
    e2 = Q.to_model(q, back, media)
    k = [M.block_text(b).startswith("Plain,") for b in e2["blocks"]].index(True)
    assert e2["blocks"][k].get("prov") == doc["blocks"][2]["prov"]
    assert e2["blocks"][k + 1].get("prov") is None and not e2["blocks"][k + 1].get("notes")

    # a style change keeps the id and the text
    cur = QTextCursor(q)
    blk = q.begin()
    while blk.isValid() and blk.text() != "After the table.":
        blk = blk.next()
    cur.setPosition(blk.position())
    Q.apply_style(cur, "heading", 3)
    e3 = Q.to_model(q, back, media)
    h = [b for b in e3["blocks"] if M.block_text(b) == "After the table."][0]
    assert h["kind"] == "heading" and h["level"] == 3, h
    assert h["id"] == [b for b in back["blocks"] if M.block_text(b) == "After the table."][0]["id"]
    assert h["runs"] == [M.run("After the table.")], h["runs"]            # the style's own size and weight are not stored as direct formats
    Q.apply_style(cur, "paragraph")
    e4 = Q.to_model(q, back, media)
    p = [b for b in e4["blocks"] if M.block_text(b) == "After the table."][0]
    assert p["kind"] == "paragraph" and p["runs"] == [M.run("After the table.")], p

    # deleting a block removes it
    cur = QTextCursor(q)
    blk = q.begin()
    while blk.isValid() and blk.text() != "On the next page.":
        blk = blk.next()
    cur.setPosition(blk.position())
    cur.select(QTextCursor.SelectionType.BlockUnderCursor)
    cur.removeSelectedText()
    e5 = Q.to_model(q, back, media)
    assert "On the next page." not in M.document_text(e5)

    # a picture in the middle of a line cannot be kept, and the editor says so
    q3 = QTextDocument()
    Q.load_into(q3, doc, media)
    c3 = QTextCursor(q3)
    c3.setPosition(5)
    c3.insertImage("media/fig1.png")
    assert Q.losses(q3) and "middle of a line" in Q.losses(q3)[0], Q.losses(q3)
    kept = Q.to_model(q3, doc, media)
    M.validate(kept)
    assert not Q.losses(q), Q.losses(q)
    # tables at the start, tables side by side, a table at the end, and an empty document
    d2 = M.new_document("Edge")
    t1, t2 = M.new_block(d2, "table", rows=1, cols=2), M.new_block(d2, "table", rows=2, cols=1)
    t1["cells"][0]["runs"] = [M.run("one")]
    t2["cells"][1]["runs"] = [M.run("two")]
    d2["blocks"] = [t1, t2, M.new_block(d2, "paragraph", "between"), M.new_block(d2, "table", rows=1, cols=1)]
    q4 = QTextDocument()
    Q.load_into(q4, d2, {})
    b2 = Q.to_model(q4, d2, {})
    M.validate(b2)
    assert [b["kind"] for b in b2["blocks"]] == ["table", "table", "paragraph", "table"], [b["kind"] for b in b2["blocks"]]
    for i, (a, b) in enumerate(zip(d2["blocks"], b2["blocks"])):
        same_block(a, b, f"edge block {i}")
    q5 = QTextDocument()
    Q.load_into(q5, b2, {})
    b3 = Q.to_model(q5, b2, {})
    assert [b["kind"] for b in b3["blocks"]] == ["table", "table", "paragraph", "table"]
    empty = M.new_document("Empty")
    q6 = QTextDocument()
    Q.load_into(q6, empty, {})
    e = Q.to_model(q6, empty, {})
    M.validate(e)
    assert M.document_text(e) == "" and len(e["blocks"]) <= 1
    # an id that was in the base document and was deleted is not handed out again
    d3 = M.new_document("Ids")
    d3["blocks"] = [M.new_block(d3, "paragraph", "a"), M.new_block(d3, "paragraph", "b")]
    q7 = QTextDocument()
    Q.load_into(q7, d3, {})
    c7 = QTextCursor(q7)
    c7.movePosition(QTextCursor.MoveOperation.End)
    c7.insertBlock()
    c7.insertText("new")
    e7 = Q.to_model(q7, d3, {})
    assert [b["id"] for b in e7["blocks"]] == ["b1", "b2", "b3"], [b["id"] for b in e7["blocks"]]
    print("test_documents_bridge OK")


if __name__ == "__main__":
    main()
