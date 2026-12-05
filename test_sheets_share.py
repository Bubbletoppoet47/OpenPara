"""
test_sheets_share.py - what a Sheets document gives to a Document block of the Workbench (dev_addons/sheets/sh_share.py): its named ranges as tables and its charts as pictures.
Needs PyQt6 (Sheets imports it) and, for the charts, matplotlib; runs offscreen.

  tables:  a name of the workbook (or of one sheet: keyed "Sheet!Name") that refers to a block of two or more cells; a name of one cell, a whole column, a formula or a sheet that is gone
           is left out and says why; a range that is too big is left out; every cell says what it SHOWS (a formatted number as shown), its alignment (numbers right), fill, bold, italic
           and colour; the first row is bold; the 'sig' changes exactly when something in the table changed
  charts:  every chart of every sheet as a PNG (twice as sharp as it is shown) with its size in points and a key "Sheet!id"; stable 'sig'; a chart that cannot be drawn is left out and
           says why; without matplotlib the sheet still gives its tables and says why there are no charts
  files:   items_of(path) reads an .opsheet file and changes nothing
python test_sheets_share.py
"""
import hashlib
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["OPARA_USER_DIR"] = tempfile.mkdtemp(prefix="opara_share_ud_")
sys.path[:0] = [os.path.join(HERE, "dev_addons", "sheets"), os.path.join(HERE, "shared"), HERE]

from PyQt6.QtWidgets import QApplication

import sh_book as B
import sh_chart
import sh_deps
import sh_presets
import sh_share

app = QApplication.instance() or QApplication([])
FAILS = []
CHARTS = sh_deps.matplotlib() is not None


def ok(cond, text):
    print(("ok   " if cond else "FAIL ") + text)
    if not cond:
        FAILS.append(text)


def book():
    wb = B.Workbook()
    for i, row in enumerate([["Part", "Qty", "Price", "Total"], ["Bolt", 10, 0.25, "=B2*C2"], ["Nut", 20, 0.1, "=B3*C3"], ["Washer", 40, 0.05, "=B4*C4"]], 1):
        for j, v in enumerate(row, 1):
            wb.set_input("Sheet1", i, j, v if isinstance(v, str) else str(v))
    return wb


def chart(wb, sheet, rect, title="", size=None):
    s = wb.get_sheet(sheet)
    ch = sh_chart.from_rects(wb, sheet, [rect], s.charts, sh_presets.get(sh_presets.default_name()))
    if title:
        ch["title"] = title
    if size:
        ch["size"] = list(size)
    s.charts.append(ch)
    return ch


# ------------------------------------------------------------------------------------------------------------------------------------------------ tables
wb = book()
ok(sh_share.items_of_book(wb) == {"tables": {}, "charts": {}, "notes": [], "skipped_tables": [], "skipped_charts": []}, "a workbook with no names and no charts gives nothing")
wb.set_name("Prices", "=Sheet1!$A$1:$D$4")
it = sh_share.items_of_book(wb)
t = it["tables"].get("Prices")
ok(list(it["tables"]) == ["Prices"] and t["name"] == "Prices" and t["sheet"] == "Sheet1" and t["ref"] == "Sheet1!A1:D4" and t["title"] == "Prices (Sheet1!A1:D4)" and t["rows"] == 4 and t["cols"] == 4,
   f"a name of the workbook that refers to a block is a table ({t and t['title']})")
texts = [[c["text"] for c in row] for row in t["cells"]]
ok(texts == [["Part", "Qty", "Price", "Total"], ["Bolt", "10", "0.25", "2.5"], ["Nut", "20", "0.1", "2"], ["Washer", "40", "0.05", "2"]], f"each cell says what it shows (a formula its value): {texts[1]}")
ok([c["align"] for c in t["cells"][1]] == ["left", "right", "right", "right"], "numbers are aligned right, text left")
ok(all(c["b"] for c in t["cells"][0]) and not any(c["b"] for c in t["cells"][1]), "the first row is bold (it is the header row of the table in the document)")
wb.set_style("Sheet1", (2, 3, 4, 3), fmt="0.00", fg="#d6453d", bg="#cfe3fb", italic=True)
wb.set_style("Sheet1", (3, 1, 3, 1), bold=True, align="center")
t2 = sh_share.items_of_book(wb)["tables"]["Prices"]
ok([r[2]["text"] for r in t2["cells"][1:]] == ["0.25", "0.10", "0.05"], "a number format shows in the table as the sheet shows it")
ok(t2["cells"][1][2]["fill"] == "#cfe3fb" and t2["cells"][1][2]["color"] == "#d6453d" and t2["cells"][1][2]["i"] and t2["cells"][2][0]["b"] and t2["cells"][2][0]["align"] == "center" and t2["cells"][1][1]["fill"] is None,
   "fill, text colour, italic, bold and alignment come with the cell")
ok(t2["sig"] != t["sig"], "the signature moved with the change")
ok(sh_share.items_of_book(wb)["tables"]["Prices"]["sig"] == t2["sig"], "and is the same while nothing changes")
wb.set_input("Sheet1", 2, 2, "11")
t3 = sh_share.items_of_book(wb)["tables"]["Prices"]
ok(t3["cells"][1][1]["text"] == "11" and t3["cells"][1][3]["text"] == "2.75" and t3["sig"] != t2["sig"], "a changed cell (and the formula that uses it) changes the table and its signature")
wb.set_input("Sheet1", 20, 20, "x")
ok(sh_share.items_of_book(wb)["tables"]["Prices"]["sig"] == t3["sig"], "a change outside the range does not")

# which names are tables
wb.add_sheet("Other")
wb.set_input("Other", 1, 1, "a")
wb.set_input("Other", 1, 2, "b")
wb.set_input("Other", 2, 1, "1")
wb.set_input("Other", 2, 2, "2")
wb.set_name("Mine", "=Other!$A$1:$B$2", sheet="Other")
wb.set_name("One", "=Sheet1!$A$1")
wb.set_name("Col", "=Sheet1!$A:$A")
wb.set_name("Sum", "=SUM(Sheet1!B2:B4)")
wb.set_name("Gone", "=Nowhere!$A$1:$B$2")
wb.set_name("Huge", "=Sheet1!$A$1:$A$900")
wb.set_name("Wide", "=Sheet1!$A$1:$AZ$2")
it = sh_share.items_of_book(wb)
ok(sorted(it["tables"]) == ["Other!Mine", "Prices"], f"a name of one sheet is keyed with the sheet ({sorted(it['tables'])})")
sk = dict(it["skipped_tables"])
ok(set(sk) == {"One", "Col", "Sum", "Gone", "Huge", "Wide"}, f"names that are no table are left out ({sorted(sk)})")
ok("one cell" in sk["One"] and "block of cells" in sk["Col"] and "block of cells" in sk["Sum"] and "no sheet 'Nowhere'" in sk["Gone"] and "bigger than 500 rows" in sk["Huge"] and "bigger than 500 rows" in sk["Wide"],
   f"and each says why ({sk})")
m = it["tables"]["Other!Mine"]
ok(m["sheet"] == "Other" and m["name"] == "Mine" and [[c["text"] for c in r] for r in m["cells"]] == [["a", "b"], ["1", "2"]], "the table of a sheet's own name reads that sheet")
wb.rename_sheet("Sheet1", "Parts")
it = sh_share.items_of_book(wb)
ok(it["tables"]["Prices"]["ref"] == "Parts!A1:D4" and it["tables"]["Prices"]["sheet"] == "Parts", "a renamed sheet is followed by the name (the ref says the new name)")
ok(it["tables"]["Prices"]["cells"] == t3["cells"], "and the cells are the same")

# a name that points at a sheet's first sheet when it has no sheet in it
wb2 = book()
wb2.names["Plain"] = "=A1:B2"
t = sh_share.items_of_book(wb2)["tables"]
ok("Plain" in t and t["Plain"]["sheet"] == "Sheet1", "a name without a sheet reads the first sheet")

# ------------------------------------------------------------------------------------------------------------------------------------------------ charts
if CHARTS:
    wb = book()
    ch = chart(wb, "Sheet1", (1, 2, 4, 3), "Qty and price", (600, 400))
    it = sh_share.items_of_book(wb)
    c = it["charts"].get("Sheet1!" + ch["id"])
    ok(list(it["charts"]) == ["Sheet1!chart1"] and c["id"] == "chart1" and c["sheet"] == "Sheet1" and c["title"] == "Qty and price (Sheet1)", f"a chart is a picture, keyed with its sheet and id ({list(it['charts'])})")
    ok(c["png"][:8] == b"\x89PNG\r\n\x1a\n" and c["w"] == 450.0 and c["h"] == 300.0, f"it is a PNG and its size is the chart's size in points ({c['w']} x {c['h']})")
    from PyQt6.QtGui import QImage
    img = QImage.fromData(c["png"])
    ok(img.width() == 1200 and img.height() == 800, f"drawn twice as sharp as shown (600 x 400 px is {img.width()} x {img.height()})")
    again = sh_share.items_of_book(wb)["charts"]["Sheet1!chart1"]
    ok(again["sig"] == c["sig"] and again["png"] == c["png"], "the same chart gives the same picture and signature")
    wb.set_input("Sheet1", 2, 2, "99")
    c2 = sh_share.items_of_book(wb)["charts"]["Sheet1!chart1"]
    ok(c2["sig"] != c["sig"], "a change in the data changes the picture and its signature")
    ch["title"] = "Another title"
    c3 = sh_share.items_of_book(wb)["charts"]["Sheet1!chart1"]
    ok(c3["sig"] != c2["sig"] and c3["title"] == "Another title (Sheet1)", "so does a change in the chart")
    wb.add_sheet("Two")
    for i in range(1, 4):
        wb.set_input("Two", i, 1, str(i))
        wb.set_input("Two", i, 2, str(i * i))
    chart(wb, "Two", (1, 1, 3, 2))
    it = sh_share.items_of_book(wb)
    ok(sorted(it["charts"]) == ["Sheet1!chart1", "Two!chart1"], f"every sheet's charts are given ({sorted(it['charts'])})")
    ok(it["charts"]["Two!chart1"]["title"] == "chart1 (Two)", "a chart without a title is called by its id")
    default = it["charts"]["Two!chart1"]
    ok((default["w"], default["h"]) == (sh_chart.DEFAULT_SIZE[0] * 0.75, sh_chart.DEFAULT_SIZE[1] * 0.75), "a chart with no size of its own has the default one")
    # a chart that cannot be drawn
    bad = chart(wb, "Sheet1", (1, 2, 4, 3))
    bad["series"] = [{"y": "Nowhere!A1:A3", "label": "x", "axis": "L", "style": "line", "color": "#2f6fed"}]
    it = sh_share.items_of_book(wb)
    ok("Sheet1!" + bad["id"] not in it["charts"] and dict(it["skipped_charts"]).get("Sheet1!" + bad["id"], "").startswith("The ranges hold no numbers"),
       f"a chart that shows nothing is left out and says why ({it['skipped_charts']})")
    ok(sorted(it["charts"]) == ["Sheet1!chart1", "Two!chart1"], "and the others are still given")
    # without matplotlib
    real = sh_deps.matplotlib
    sh_deps.matplotlib = lambda: None
    try:
        it = sh_share.items_of_book(wb)
    finally:
        sh_deps.matplotlib = real
    ok(it["charts"] == {} and any("matplotlib" in n for n in it["notes"]), f"without matplotlib: no charts, and it says why ({it['notes']})")
    ok(sh_share.items_of_book(book())["notes"] == [], "a workbook without charts needs no matplotlib and says nothing")

# ------------------------------------------------------------------------------------------------------------------------------------------------ a file
wb = book()
wb.set_name("Prices", "=Sheet1!$A$1:$D$4")
if CHARTS:
    chart(wb, "Sheet1", (1, 2, 4, 3), "Q")
d = tempfile.mkdtemp(prefix="opara_share_")
p = os.path.join(d, "x.opsheet")
wb.save(p)
before = hashlib.sha1(open(p, "rb").read()).hexdigest()
it = sh_share.items_of(p)
ok(list(it["tables"]) == ["Prices"] and (not CHARTS or list(it["charts"]) == ["Sheet1!chart1"]), "items_of reads an .opsheet file")
ok(hashlib.sha1(open(p, "rb").read()).hexdigest() == before, "and does not change it")
ok(it["tables"]["Prices"]["sig"] == sh_share.items_of_book(wb)["tables"]["Prices"]["sig"], "a table has the same signature read from the file as from the workbook")

print("\n%d failed" % len(FAILS) if FAILS else "\nall ok")
sys.stdout.flush()
os._exit(1 if FAILS else 0)
