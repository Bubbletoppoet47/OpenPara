"""
test_documents_gate.py - the live door into the Documents add-on (dev_addons/documents/dc_gate.py, dc_gate_tools.py, dc_gate_bridge.py).  Needs PyQt6 and PyMuPDF; runs offscreen.

  the door (no Qt):   it listens on 127.0.0.1 only, needs the token, refuses a wrong Host, any Origin, other methods and paths, other content types, bad JSON and big bodies; speaks the MCP
                      handshake, tool list and tool calls (and a batch); a tool's refusal is a result with isError; the token and the discovery file are kept and removed; a busy port moves on
  the tools (real tabs): list / read (ids, tables, paging), the version check (typing, saving), read-only access, every edit (set_text, replace, insert at the start / after a block / a list item /
                      after a table, delete, set_cell, set_kind) keeps the formatting, is ONE undo step, and a batch that fails half way leaves the page exactly as it was
  the whole way:      requests from another thread are run by the main thread; the real MCP client library (when installed) and the stdio bridge get answers from the live page
python test_documents_gate.py
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import http.client

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
UD = tempfile.mkdtemp(prefix="opara_gate_ud_")
os.environ["OPARA_USER_DIR"] = UD
sys.path.insert(0, os.path.join(HERE, "dev_addons", "documents"))
sys.path.insert(0, HERE)

from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QApplication

import dc_gate as G
import dc_gate_specs as S
import dc_gate_tools as GT
import dc_model as M
import dc_qt as Q
import dc_tab as T

app = QApplication.instance() or QApplication([])
FAILS = []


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


# ------------------------------------------------------------------------------------------------------------------------------------------------ the door, with a stub behind it
class Stub:
    instructions = "stub instructions"

    def specs(self):
        return S.TOOLS

    def call(self, name, args):
        if name == "list_documents":
            return G.ToolResult("one document", {"documents": [1]})
        if name == "read_document":
            raise G.ToolError("no such document")
        raise RuntimeError("boom")


TOKEN = "t" * 40


def post(port, body, token=TOKEN, host=None, origin=None, ctype="application/json", method="POST", path="/mcp", extra=None, raw=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    h = {"Content-Type": ctype}
    if token is not None:
        h["Authorization"] = "Bearer " + token
    if host is not None:
        h["Host"] = host
    if origin is not None:
        h["Origin"] = origin
    h.update(extra or {})
    data = raw if raw is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    txt = r.read()
    c.close()
    try:
        return r.status, (json.loads(txt) if txt else None), dict(r.getheaders())
    except ValueError:
        return r.status, txt, dict(r.getheaders())


def rpc(method, params=None, rid=1):
    m = {"jsonrpc": "2.0", "method": method}
    if rid is not None:
        m["id"] = rid
    if params is not None:
        m["params"] = params
    return m


g = G.Gate(Stub(), TOKEN, port=0)
url = g.start()
port = g.port
ok(g.running() and url == f"http://127.0.0.1:{port}/mcp" and g.server.server_address[0] == "127.0.0.1", f"the door listens on 127.0.0.1 only ({g.server.server_address})")
st, body, _ = post(port, rpc("initialize", {"protocolVersion": "2025-06-18"}))
ok(st == 200 and body["result"]["protocolVersion"] == "2025-06-18" and body["result"]["serverInfo"]["name"] == "openpara-documents" and body["result"]["instructions"] == "stub instructions"
   and "tools" in body["result"]["capabilities"], "initialize answers with the version the client asked for, the server, the instructions")
st, body, _ = post(port, rpc("initialize", {"protocolVersion": "2099-01-01"}))
ok(body["result"]["protocolVersion"] == G.SUPPORTED[-1], "an unknown version gets the newest one this door speaks")
st, body, hd = post(port, rpc("notifications/initialized", rid=None))
ok(st == 202 and body is None, "a notification is accepted with 202 and no body")
ok(post(port, rpc("ping"))[1]["result"] == {}, "ping")
st, body, _ = post(port, rpc("tools/list"))
names = [t["name"] for t in body["result"]["tools"]]
ok(names == ["list_documents", "read_document", "edit_document", "read_workbook", "edit_workbook"] and all(t["inputSchema"]["type"] == "object" for t in body["result"]["tools"]), f"tools/list has the five tools ({names})")
ok(body["result"]["tools"][0]["annotations"]["readOnlyHint"] and not body["result"]["tools"][2]["annotations"]["readOnlyHint"], "and says which ones only read")
st, body, _ = post(port, rpc("tools/call", {"name": "list_documents", "arguments": {}}))
ok(body["result"]["isError"] is False and body["result"]["content"][0]["text"] == "one document" and body["result"]["structuredContent"] == {"documents": [1]}, "a tool call gives text and structured content")
st, body, _ = post(port, rpc("tools/call", {"name": "read_document", "arguments": {"document": "doc9"}}))
ok(st == 200 and body["result"]["isError"] is True and "no such document" in body["result"]["content"][0]["text"], "a tool's refusal is a result with isError (the model reads it)")
st, body, _ = post(port, rpc("tools/call", {"name": "edit_document", "arguments": {}}))
ok(body["result"]["isError"] is True and "RuntimeError" in body["result"]["content"][0]["text"], "a tool that fails says so, as a result")
st, body, _ = post(port, rpc("tools/call", {"name": "nonsense", "arguments": {}}))
ok(body["error"]["code"] == -32602, "an unknown tool is an invalid-params error")
st, body, _ = post(port, rpc("server/discover"))
ok(st == 404 and body["error"]["code"] == -32601, "server/discover (the newest handshake) is not here: 404 with -32601, so a client falls back to initialize")
st, body, _ = post(port, [rpc("ping", rid=1), rpc("notifications/initialized", rid=None), rpc("ping", rid=2)])
ok(st == 200 and [m["id"] for m in body] == [1, 2], "a batch is answered message by message (a notification has no answer)")
st, body, _ = post(port, rpc("tools/call", {"name": "list_documents"}), extra={"Mcp-Method": "tools/list"})
ok(st == 400 and body["error"]["code"] == -32020, "an Mcp-Method header that is not the method is a HeaderMismatch")
st, body, _ = post(port, rpc("tools/call", {"name": "list_documents"}), extra={"Mcp-Method": "tools/call", "Mcp-Name": "list_documents"})
ok(st == 200, "the right headers pass")

# safety
st, body, hd = post(port, rpc("ping"), token=None)
ok(st == 401 and "Bearer" in hd.get("WWW-Authenticate", ""), "no token: 401")
ok(post(port, rpc("ping"), token="x" * 40)[0] == 401 and post(port, rpc("ping"), token=TOKEN[:-1])[0] == 401 and post(port, rpc("ping"), token=TOKEN + "x")[0] == 401, "a wrong token: 401 (also one character short or long)")
ok(post(port, rpc("ping"), extra={"Authorization": "Basic " + TOKEN})[0] == 401, "a token under another scheme: 401")
ok(post(port, rpc("ping"), host="evil.example.com")[0] == 403 and post(port, rpc("ping"), host=f"evil.example.com:{port}")[0] == 403 and post(port, rpc("ping"), host="127.0.0.1:1")[0] == 403,
   "a Host that is not 127.0.0.1 / localhost with this port: 403 (a rebound name cannot get in)")
ok(post(port, rpc("ping"), host=f"localhost:{port}")[0] == 200, "localhost with this port is fine")
st, body, hd = post(port, rpc("ping"), origin="https://evil.example.com")
ok(st == 403 and not any(k.lower().startswith("access-control") for k in hd), "any Origin (a web page): 403, and no CORS header is ever sent")
ok(post(port, rpc("ping"), origin="http://127.0.0.1:%d" % port)[0] == 403, "even an Origin of the door itself")
ok(post(port, None, method="GET")[0] == 405 and post(port, None, method="DELETE")[0] == 405 and post(port, None, method="PUT")[0] == 405, "GET, DELETE and PUT: 405")
ok(post(port, rpc("ping"), path="/other")[0] == 404 and post(port, rpc("ping"), path="/")[0] == 404, "another path: 404")
ok(post(port, rpc("ping"), path="/mcp?x=1")[0] == 200, "a query string on /mcp is ignored")
ok(post(port, rpc("ping"), ctype="text/plain")[0] == 415 and post(port, rpc("ping"), ctype="application/x-www-form-urlencoded")[0] == 415, "another content type: 415")
st, body, _ = post(port, None, raw=b"{not json")
ok(st == 400 and body["error"]["code"] == -32700, "bad JSON: 400 with -32700")
ok(post(port, None, raw=b'"just a string"')[0] == 400 and post(port, None, raw=b'{"id": 1, "method": "ping"}')[0] == 400, "JSON that is not a JSON-RPC 2.0 message: 400")
c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
c.putrequest("POST", "/mcp")
for k, v in (("Content-Type", "application/json"), ("Authorization", "Bearer " + TOKEN), ("Content-Length", str(G.MAX_BODY + 1))):
    c.putheader(k, v)
c.endheaders()
r = c.getresponse()
ok(r.status == 413, "a body over 4 MB: 413 (it is not even read)")
c.close()

# a second door on the same port moves on; the first still answers
g2 = G.Gate(Stub(), TOKEN, port=port)
g2.start()
ok(g2.port != port and g2.port > 0 and post(g2.port, rpc("ping"))[0] == 200 and post(port, rpc("ping"))[0] == 200, f"a busy port: the next free one is used ({port} and {g2.port})")
g2.stop()
ok(not g2.running() and g2.url == "", "stopping shuts it")
ok(post(port, rpc("ping"))[0] == 200, "(the first door still answers)")

# a runner that cannot get to the program in time
g.runner = lambda fn: (_ for _ in ()).throw(TimeoutError())
st, body, _ = post(port, rpc("tools/call", {"name": "list_documents", "arguments": {}}))
ok(body["result"]["isError"] and "did not answer in time" in body["result"]["content"][0]["text"], "when the program does not get to a call in time the model is told that nothing was changed")
g.stop()
try:
    post(port, rpc("ping"))
    answered = True
except OSError:
    answered = False
ok(not answered, "after stop() nothing answers on the port")

# the token and the discovery file
tp, dp = os.path.join(UD, "tok.json"), os.path.join(UD, "live.json")
t1 = G.load_token(tp)
ok(len(t1) >= 40 and G.load_token(tp) == t1 and json.load(open(tp))["token"] == t1, "the token is made once and kept")
t2 = G.new_token(tp)
ok(t2 != t1 and G.load_token(tp) == t2, "a new token replaces it")
open(tp, "w").write("junk")
ok(len(G.load_token(tp)) >= 40, "a token file that cannot be read is replaced")
ok(G.write_discovery(dp, "http://127.0.0.1:1/mcp", "abc") and json.load(open(dp))["url"] == "http://127.0.0.1:1/mcp", "the discovery file says where the door is")
G.remove_discovery(dp)
ok(not os.path.exists(dp), "and is removed")
if os.name == "posix":
    ok(oct(os.stat(tp).st_mode & 0o777) == "0o600", "the token file is private to the user")


# ------------------------------------------------------------------------------------------------------------------------------------------------ the tools, on real tabs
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


def new_tab(doc=None, title="Bracket report"):
    t = T.make_tab()
    t.problem = lambda title_, text: None
    d = doc or make_doc()
    t.load_document(d, {}, None, None, False, title)
    t.show()
    return t


def texts(t):
    doc, _m = t.current_model()
    return [(b["id"], b["kind"], M.block_text(b)) for b in doc["blocks"]]


def kinds_texts(t):
    doc, _m = t.current_model()
    return [(b["kind"], M.block_text(b)) for b in doc["blocks"]]


def call(name, **args):
    """A tool call as the door makes it (here directly: the same code, on this thread)."""
    try:
        r = GT.GATE.tools.call(name, args)
        return False, r.text, r.data
    except G.ToolError as ex:
        return True, str(ex), None


GT.GATE.configure(port=0, token_path=os.path.join(UD, "gate_tok.json"), discovery_path=os.path.join(UD, "gate_live.json"))
tab = new_tab()
ok(tab.version > 0 and GT.GATE.access(tab) == "off" and not GT.GATE.status()["running"], "a tab is closed to Claude, and the door is shut, until the person says otherwise")
err, text, data = call("list_documents")
ok(not err and "No document is open to you" in text and data == {"documents": []}, "list_documents with nothing shared says how to share")
err, text, _ = call("read_document", document="doc1")
ok(err and "There is no document 'doc1'" in text, "read_document of a document that is not shared is refused")

tab.set_gate_level("read")
st = GT.GATE.status()
ok(GT.GATE.access(tab) == "read" and st["running"] and st["url"].startswith("http://127.0.0.1:") and st["documents"] == 1, "setting a document to 'Can read' opens the door")
ok(os.path.exists(os.path.join(UD, "gate_live.json")) and json.load(open(os.path.join(UD, "gate_live.json")))["url"] == st["url"], "and writes where it is, for the bridge")
ok(tab.gate_box.currentData() == "read", "(the box shows it)")
err, text, data = call("list_documents")
row = data["documents"][0]
ok(not err and row["id"] == "doc1" and row["access"] == "read" and row["blocks"] == 8 and row["version"] == tab.version and row["where"] == "not saved yet" and not row["unsaved"],
   f"list_documents lists it ({text})")
err, text, data = call("read_document", document="doc1")
lines = text.splitlines()
ok(not err and "version %d" % tab.version in lines[0] and "8 blocks" in lines[0] and "can read" in lines[0].lower(), f"read_document starts with the version and the access ({lines[0][:100]})")
ok("1. [b1] title: Bracket report" in text and "2. [b2] heading 1: Introduction" in text and "3. [b3] paragraph: The bracket holds the hinge. It is made of steel." in text, "every block has its number, id, kind and text")
ok("5. [b5] list item (bullet, depth 0): first item" in text and "7. [b7] table 2 rows x 2 columns (the first row is a header)" in text and "r0: Part | Mass" in text and "r1: Bracket | 12 g" in text, "a list item and a table are shown")
ok("8. [b8] paragraph: After the table, steel again." in text and data["next_start"] is None and data["version"] == tab.version, "up to the last block")
err, text2, data2 = call("read_document", document="doc1", start=3, max_chars=1000)
ok(not err and "1. [b1]" not in text2 and text2.count("\n") < text.count("\n") and "3. [b3]" in text2, "start= reads from a block on")
long = M.new_document("Long")
long["blocks"] = [M.new_block(long, "paragraph", f"Paragraph number {i} " + "word " * 60) for i in range(1, 41)]
tl = new_tab(long, "Long")
tl.set_gate_level("read")
err, text3, data3 = call("read_document", document="doc2", max_chars=1000)
ok(not err and data3["next_start"] and "call read_document again with start=%d" % data3["next_start"] in text3 and "[b1]" in text3, "a long document comes in parts, and says where to read on")
err, text4, data4 = call("read_document", document="doc2", start=data3["next_start"], max_chars=1000)
ok(not err and ("[b%d]" % data3["next_start"]) in text4 and "[b1]" not in text4, "and the next part starts there")
err, text5, _ = call("read_document", document="doc1", start=0)
ok(err and "start" in text5, "a bad start is refused in words")
tl.set_gate_level("off")
tl.shutdown()
ok(GT.GATE.access(tl) == "off" and GT.GATE.status()["documents"] == 1, "a closed or switched-off document leaves the door")

# read access cannot edit
snap_v = call("read_document", document="doc1")[2]["version"]
err, text, _ = call("edit_document", document="doc1", version=snap_v, edits=[{"op": "set_text", "block": "b4", "text": "x"}])
ok(err and "reading only" in text and texts(tab)[3][2].startswith("Second paragraph"), "edit_document on a document that is open for reading only is refused, and nothing changes")

# edit access; the version check
tab.set_gate_level("edit")
ver = call("read_document", document="doc1")[2]["version"]
before = texts(tab)
tab.edit.moveCursor(QTextCursor.MoveOperation.End)
tab.edit.textCursor().insertText("!")
ok(tab.version != ver, "typing moves the version on")
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "set_text", "block": "b4", "text": "x"}])
ok(err and "changed since version" in text and "Read it again" in text and "!" in texts(tab)[-1][2], f"an edit based on an older version is refused ({text[:60]})")
err, text, _ = call("edit_document", document="doc1", version="3", edits=[{"op": "set_text", "block": "b4", "text": "x"}])
ok(err and "'version' must be" in text, "a version that is not a number is refused")
tab.edit.undo()                                                                    # (take the typed ! back)
ver = call("read_document", document="doc1")[2]["version"]
ids_read = [i for i, _k, _t in texts(tab)]
ok(texts(tab)[-1][2] == "After the table, steel again.", "(the typed ! is gone again)")
# saving in between does not make ids move
f_ = os.path.join(UD, "saved.opdoc")
tab.ask_save_path = lambda default: f_
ok(tab.save() and tab.version == ver, "saving is not a change of the page: the version stays")
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "set_text", "block": "b4", "text": "Second paragraph, rewritten."}])
ok(not err and data["touched"] and texts(tab)[3][2] == "Second paragraph, rewritten." and data["version"] == tab.version, f"after a save the same ids still work ({text[:90]})")
tab.edit.undo()
ok(texts(tab)[3][2] == "Second paragraph about steel and aluminium.", "(put back)")

# the edits
ver = call("read_document", document="doc1")[2]["version"]
# set_text keeps the formatting (b3 starts with bold text)
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "set_text", "block": "b3", "text": "The part holds the hinge."}])
doc, _m = tab.current_model()
b3 = [b for b in doc["blocks"] if b["kind"] == "paragraph"][0]
ok(not err and M.block_text(b3) == "The part holds the hinge." and b3["runs"] == [M.run("The part holds the hinge.", b=True)], f"set_text keeps the formatting of the first character ({b3['runs']})")
ok(tab.is_dirty() and "one undo step" in text and "b3" in data["touched"], f"the tab is 'unsaved', and the answer names the block ({text[:80]})")
ok(len(tab.edit.extraSelections()) >= 1, "the touched block is shown with a light background")
tab.edit.undo()
ok(texts(tab)[2][2] == "The bracket holds the hinge. It is made of steel.", "one Ctrl+Z takes the edit back")
doc, _m = tab.current_model()
ok(doc["blocks"][2]["runs"][0] == M.run("The bracket", b=True), "with its bold start")

# several edits are one undo step
ver = call("read_document", document="doc1")[2]["version"]
base = kinds_texts(tab)
edits = [{"op": "set_text", "block": "b2", "text": "Overview"}, {"op": "replace", "find": "aluminium", "with": "titanium"},
         {"op": "insert", "after": "b4", "kind": "paragraph", "text": "A new paragraph."}, {"op": "delete", "block": "b5"}]
err, text, data = call("edit_document", document="doc1", version=ver, edits=edits)
now = kinds_texts(tab)
ok(not err and now[1] == ("heading", "Overview") and "titanium" in now[3][1] and now[4] == ("paragraph", "A new paragraph.") and now[5] == ("list_item", "second item") and len(now) == len(base),
   f"four edits in one call ({now})")
tab.edit.undo()
ok(kinds_texts(tab) == base, "ONE Ctrl+Z takes all four back")
tab.edit.redo()
ok(kinds_texts(tab) == now, "and one redo does them again")
tab.edit.undo()

# the failures leave the page as it was
for label, edits_, why in (
        ("an id that is not there", [{"op": "set_text", "block": "b99", "text": "x"}], "no block 'b99'"),
        ("an unknown op", [{"op": "explode", "block": "b3"}], "'op' must be one of"),
        ("a line break", [{"op": "set_text", "block": "b3", "text": "a\nb"}], "line break"),
        ("a table where text is needed", [{"op": "set_text", "block": "b7", "text": "x"}], "is a table"),
        ("a cell that is not there", [{"op": "set_cell", "block": "b7", "row": 5, "col": 0, "text": "x"}], "rows 0..1"),
        ("a second edit of a deleted block", [{"op": "delete", "block": "b4"}, {"op": "set_text", "block": "b4", "text": "x"}], "deleted by an earlier edit"),
        ("an empty list", [], "at least one edit"),
        ("too many", [{"op": "delete", "block": "b4"}] * 201, "At most 200"),
        ("a heading level", [{"op": "insert", "after": "start", "kind": "heading", "level": 9, "text": "x"}], "level is 1 to 6"),
        ("an unknown kind", [{"op": "insert", "after": "b3", "kind": "table", "text": "x"}], "'kind' must be one of")):
    ver = call("read_document", document="doc1")[2]["version"]
    base, v0 = texts(tab), tab.version
    err, text, _ = call("edit_document", document="doc1", version=ver, edits=edits_)
    ok(err and why in text and "Nothing was changed" in text and texts(tab) == base and tab.version == v0, f"{label}: refused with the reason, nothing touched")
# a failure half way (checked only when it is applied) is rolled back
ver = call("read_document", document="doc1")[2]["version"]
base, v0 = texts(tab), tab.version
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "set_text", "block": "b2", "text": "Changed first"}, {"op": "replace", "find": "steel", "with": "iron"}])
ok(err and "occurs" in text and "times" in text and texts(tab) == base, f"an edit that fails half way (an ambiguous replace) undoes the ones before it ({text[:70]})")
ok(not tab.qdoc.isRedoAvailable() and "Read the document again" in text, "and leaves nothing to redo, and says to read again")
ver = call("read_document", document="doc1")[2]["version"]
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "replace", "find": "x"}])
ok(err and "'with'" in text, "a replace without 'with' is refused")
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "replace", "find": "zzz", "with": "y"}])
ok(err and "is not in the document" in text, "a text that is not found is said")

# replace
ver = call("read_document", document="doc1")[2]["version"]
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "replace", "find": "aluminium", "with": "copper"}])
ok(not err and "copper" in texts(tab)[3][2], "replace of a text that occurs once")
ver = call("read_document", document="doc1")[2]["version"]
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "replace", "find": "steel", "with": "iron", "all": True}])
tx = [t for _i, _k, t in texts(tab)]
ok(not err and not any("steel" in t for t in tx) and sum(t.count("iron") for t in tx) == 3, f"replace with all=true does every one ({sum(t.count('iron') for t in tx)} times, the table included if it had one)")
tab.edit.undo()
tab.edit.undo()
ver = call("read_document", document="doc1")[2]["version"]
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "replace", "find": "STEEL", "with": "iron", "block": "b8"}])
ok(err and "is not in block b8" in text, "the match is case sensitive by default")
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "replace", "find": "STEEL", "with": "iron", "block": "b8", "match_case": False}])
ok(not err and texts(tab)[-1][2] == "After the table, iron again.", f"match_case=false ignores the case, and the block limits it ({err}, {text[:90]}, {texts(tab)[-1][2]!r})")
ver = call("read_document", document="doc1")[2]["version"]
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "replace", "find": "bracket", "with": "support", "block": "b3"}])
doc, _m = tab.current_model()
runs3 = doc["blocks"][2]["runs"]
ok(not err and M.block_text(doc["blocks"][2]) == "The support holds the hinge. It is made of steel." and runs3[0] == M.run("The support", b=True), f"replace keeps the formatting of the text it replaces ({runs3})")
err, text, _ = call("edit_document", document="doc1", version=tab.version, edits=[{"op": "replace", "find": "steel", "with": "iron", "block": "b3"}, {"op": "replace", "find": "iron", "with": "tin", "block": "b3"}])
ok(not err and "tin" in texts(tab)[2][2], "two replaces in one call see each other's result")
tab.edit.undo()
tab.edit.undo()
tab.edit.undo()

# insert
ver = call("read_document", document="doc1")[2]["version"]
before_ids = [i for i, _k, _t in texts(tab)]
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "insert", "after": "b2", "kind": "heading", "level": 2, "text": "Scope"}])
now = texts(tab)
ok(not err and now[2][1:] == ("heading", "Scope") and [i for i, _k, _t in now][:2] == before_ids[:2] and now[3][0] == before_ids[2], f"insert a heading after a block ({now[2]})")
doc, _m = tab.current_model()
ok(doc["blocks"][2].get("level") == 2 and len(data["touched"]) == 1, "of level 2")
tab.edit.undo()
ver = call("read_document", document="doc1")[2]["version"]
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "insert", "after": "start", "kind": "paragraph", "text": "Before everything."}])
now = texts(tab)
ok(not err and now[0][1:] == ("paragraph", "Before everything.") and now[1][0:3] == ("b1", "title", "Bracket report") and len(now) == 9, f"insert at the start: the old first block keeps its id ({now[:2]})")
tab.edit.undo()
ver = call("read_document", document="doc1")[2]["version"]
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "insert", "after": "b6", "kind": "list_item", "text": "third item"}])
doc, _m = tab.current_model()
li = [b for b in doc["blocks"] if b["kind"] == "list_item"]
ok(not err and [M.block_text(b) for b in li] == ["first item", "second item", "third item"] and all(not b["ordered"] and b["depth"] == 0 for b in li), "a list item after a list item joins that list")
tab.edit.undo()
ver = call("read_document", document="doc1")[2]["version"]
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "insert", "after": "b4", "kind": "list_item", "text": "numbered", "ordered": True, "depth": 1}])
doc, _m = tab.current_model()
nb = [b for b in doc["blocks"] if M.block_text(b) == "numbered"][0]
ok(not err and nb["kind"] == "list_item" and nb["ordered"] and nb["depth"] == 1, f"a numbered, nested list item starts a list of its own ({nb.get('ordered')}, {nb.get('depth')})")
tab.edit.undo()
ver = call("read_document", document="doc1")[2]["version"]
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "insert", "after": "b7", "kind": "paragraph", "text": "Right after the table."}])
now = kinds_texts(tab)
ok(not err and now[6][0] == "table" and now[7] == ("paragraph", "Right after the table.") and now[8] == ("paragraph", "After the table, steel again.") and len(now) == 9, f"insert after a table ({now[6:]})")
tab.edit.undo()
ver = call("read_document", document="doc1")[2]["version"]
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "insert", "after": "b8", "kind": "caption", "text": "Last line."}])
now = kinds_texts(tab)
ok(not err and now[-1] == ("caption", "Last line.") and len(now) == 9, "insert after the last block")
tab.edit.undo()

# delete
ver = call("read_document", document="doc1")[2]["version"]
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "delete", "block": "b4"}])
now = texts(tab)
ok(not err and [i for i, _k, _t in now] == ["b1", "b2", "b3", "b5", "b6", "b7", "b8"] and data["deleted"] == 1, "delete a block in the middle")
tab.edit.undo()
ver = call("read_document", document="doc1")[2]["version"]
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "delete", "block": "b5"}])
doc, _m = tab.current_model()
ok(not err and [M.block_text(b) for b in doc["blocks"] if b["kind"] == "list_item"] == ["second item"], "delete a list item")
tab.edit.undo()
ver = call("read_document", document="doc1")[2]["version"]
base = texts(tab)
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "delete", "block": "b8"}])
ok(not err and texts(tab) == base[:-1] and base[-2][1] == "table", "delete the last block, the one right after a table (Qt keeps an empty block there; the model does not show it)")
tab.edit.undo()
ver = call("read_document", document="doc1")[2]["version"]
base = texts(tab)
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "delete", "block": "b6"}])
ok(err and "next to a table" in text and texts(tab) == base, "a block next to a table cannot be removed (it says to empty it), and nothing changes")

# set_cell
ver = call("read_document", document="doc1")[2]["version"]
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "set_cell", "block": "b7", "row": 1, "col": 1, "text": "15 g"}, {"op": "set_cell", "block": "b7", "row": 0, "col": 1, "text": "Weight"}])
doc, _m = tab.current_model()
tb = [b for b in doc["blocks"] if b["kind"] == "table"][0]
cell = {(c["r"], c["c"]): c for c in tb["cells"]}
ok(not err and M.runs_text(cell[(1, 1)]["runs"]) == "15 g" and M.runs_text(cell[(0, 1)]["runs"]) == "Weight" and M.runs_text(cell[(1, 0)]["runs"]) == "Bracket", "set_cell sets cells and leaves the others")
ok(bool(cell[(0, 1)]["runs"][0].get("b")) == bool(cell[(0, 0)]["runs"][0].get("b")), "(a header cell keeps the look of the header)")
ok("b7" in data["touched"], "the table is the touched block")
tab.edit.undo()
ver = call("read_document", document="doc1")[2]["version"]
err, text, data = call("edit_document", document="doc1", version=ver, edits=[{"op": "set_cell", "block": "b7", "row": 1, "col": 0, "text": ""}])
doc, _m = tab.current_model()
tb = [b for b in doc["blocks"] if b["kind"] == "table"][0]
ok(not err and M.runs_text({(c["r"], c["c"]): c for c in tb["cells"]}[(1, 0)]["runs"]) == "", "an empty text empties the cell")
tab.edit.undo()

# set_kind
ver = call("read_document", document="doc1")[2]["version"]
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "set_kind", "block": "b4", "kind": "heading", "level": 2}])
doc, _m = tab.current_model()
ok(not err and doc["blocks"][3]["kind"] == "heading" and doc["blocks"][3]["level"] == 2 and M.block_text(doc["blocks"][3]).startswith("Second paragraph"), "set_kind: a paragraph becomes a heading 2")
tab.edit.undo()
ver = call("read_document", document="doc1")[2]["version"]
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "set_kind", "block": "b5", "kind": "paragraph"}])
doc, _m = tab.current_model()
ok(not err and doc["blocks"][4]["kind"] == "paragraph" and doc["blocks"][5]["kind"] == "list_item", "a list item becomes a paragraph")
tab.edit.undo()
ver = call("read_document", document="doc1")[2]["version"]
err, text, _ = call("edit_document", document="doc1", version=ver, edits=[{"op": "set_kind", "block": "b4", "kind": "list_item", "ordered": True}])
doc, _m = tab.current_model()
ok(not err and doc["blocks"][3]["kind"] == "list_item" and doc["blocks"][3]["ordered"], "a paragraph becomes a numbered list item")
tab.edit.undo()

# what is saved is a valid document, with what Claude changed
ver = call("read_document", document="doc1")[2]["version"]
call("edit_document", document="doc1", version=ver, edits=[{"op": "set_text", "block": "b2", "text": "Overview"}, {"op": "insert", "after": "b4", "kind": "paragraph", "text": "Added by Claude."}])
out = os.path.join(UD, "after.opdoc")
tab.ask_save_path = lambda default: out
ok(tab.save(as_new=True), "the document with Claude's changes saves")
import dc_file as F
op = F.load(out)
ok(M.document_text(op.doc).count("Added by Claude.") == 1 and "Overview" in M.document_text(op.doc) and M.validate(op.doc), "and opens again, valid, with them")
ok(tab.gate_box.currentData() == "edit", "(the box in the ribbon shows the access)")

# a new document that Claude is shown while the user closes it
tab2 = new_tab(title="Second")
tab2.set_gate_level("read")
err, text, data = call("list_documents")
ok(not err and [r["id"] for r in data["documents"]] == ["doc1", "doc3"], f"a second document gets its own id, and an id is never used twice ({[r['id'] for r in data['documents']]})")
id2 = [r["id"] for r in data["documents"] if r["id"] != "doc1"][0]
tab2.shutdown()
ok(GT.GATE.status()["documents"] == 1, "a document that is closed is no longer offered")
err, text, _ = call("read_document", document=id2)
ok(err and "There is no document" in text, "and cannot be read any more")

# a tab that is deleted without being shut first leaves the door too
from PyQt6.QtCore import QEvent
tab3 = new_tab(title="Third")
tab3.set_gate_level("read")
ok(GT.GATE.status()["documents"] == 2, "(a third document is open to Claude)")
tab3.deleteLater()
app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
app.processEvents()
ok(GT.GATE.status()["documents"] == 1 and len(call("list_documents")[2]["documents"]) == 1, "a tab that is deleted without being shut first is no longer offered, and listing does not fail")

# edits in the wrong shape are refused in words (not with a Python error)
ver = call("read_document", document="doc1")[2]["version"]
for label, e_ in (("a block that is not text", {"op": "set_text", "block": ["b3"], "text": "x"}), ("a level that is not a number", {"op": "insert", "after": "b3", "kind": "heading", "level": "big", "text": "x"}),
                  ("a depth that is not a number", {"op": "insert", "after": "b3", "kind": "list_item", "depth": [1], "text": "x"}), ("edits that are not a list", "set_text b3")):
    base = texts(tab)
    err, text, _ = call("edit_document", document="doc1", version=ver, edits=[e_] if not isinstance(e_, str) else e_)
    ok(err and "Nothing was changed" in text and "Traceback" not in text and texts(tab) == base, f"{label}: refused in words ({text[:80]})")

# switching off the last document shuts the door and removes the discovery file
tab.set_gate_level("off")
ok(not GT.GATE.status()["running"] and not os.path.exists(os.path.join(UD, "gate_live.json")), "setting the last document to Off shuts the door and removes the discovery file")
tab.set_gate_level("read")
ok(GT.GATE.status()["running"], "(and it opens again)")
DID = GT.GATE.id_of(tab)
ok(DID not in ("", "doc1"), f"(a document that was switched off and on again has a new id, {DID}: an id is never used twice)")


# ------------------------------------------------------------------------------------------------------------------------------------------------ the whole way
st = GT.GATE.status()
tab.set_gate_level("edit")
tok = GT.GATE.get_token()
u = st["url"]
ok(GT.GATE.status()["running"] and u.endswith("/mcp"), "the real door is open for the rest")


def over_http(name, args):
    r = post(GT.GATE.gate.port, rpc("tools/call", {"name": name, "arguments": args}), token=tok)
    return r[0], r[1]


s_, b_ = pump(lambda: over_http("list_documents", {}))
ok(s_ == 200 and b_.get("result", {}).get("isError") is False and b_["result"]["structuredContent"]["documents"][0]["id"] == DID, f"a request from another thread is run by the main thread and answers from the live page ({s_}, {str(b_)[:200]})")
ver = b_["result"]["structuredContent"]["documents"][0]["version"]
s_, b_ = pump(lambda: over_http("read_document", {"document": DID}))
ver = b_["result"]["structuredContent"]["version"]
s_, b_ = pump(lambda: over_http("edit_document", {"document": DID, "version": ver, "edits": [{"op": "replace", "find": "Overview", "with": "Summary"}]}))
ok(s_ == 200 and b_["result"]["isError"] is False and texts(tab)[1][2] == "Summary", "an edit that comes over the wire changes the page")
tab.edit.undo()
count0 = GT.GATE.status()["calls"]
ok(count0 >= 3, f"(the dialog's counter counts the requests: {count0})")
s_, b_, _h = pump(lambda: post(GT.GATE.gate.port, rpc("tools/list"), token="wrong" * 8))
ok(s_ == 401, "the real door refuses a wrong token too")
s_, b_, _h = pump(lambda: post(GT.GATE.gate.port, rpc("tools/list"), token=tok, origin="https://evil.example"))
ok(s_ == 403, "and a web page's request")

# a dialog that is open: the call waits and then says so, and does nothing
from PyQt6.QtWidgets import QDialog
dlg = QDialog()
dlg.setModal(True)
dlg.show()
G.CALL_SECONDS = 1.0
ver = call("read_document", document=DID)[2]["version"]
base = texts(tab)
s_, b_ = pump(lambda: over_http("edit_document", {"document": DID, "version": ver, "edits": [{"op": "set_text", "block": "b2", "text": "While a dialog is open"}]}))
ok(b_["result"]["isError"] and "did not answer in time" in b_["result"]["content"][0]["text"] and texts(tab) == base,
   f"while a dialog is open in the program a call is not run, and the model is told that nothing was changed ({str(b_)[:300]}; modal: {QApplication.activeModalWidget()}; {base} / {texts(tab)})")
dlg.close()
G.CALL_SECONDS = 25.0

# the real MCP client library, when it is installed (a separate program: it finds the door as Claude Code would)
CLIENT = r'''
import asyncio, json, sys
from mcp.client import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
async def main(url, token, did):
    out = {}
    http = create_mcp_http_client(headers={"Authorization": "Bearer " + token})
    async with Client(streamable_http_client(url, http_client=http), mode="auto") as c:
        tools = await c.list_tools()
        out["tools"] = sorted(t.name for t in tools.tools)
        r = await c.call_tool("list_documents", {})
        out["list"] = r.content[0].text
        r = await c.call_tool("read_document", {"document": sys.argv[3]})
        out["read"] = r.content[0].text[:60]
        r = await c.call_tool("read_document", {"document": "doc77"})
        out["bad"] = [bool(r.is_error), r.content[0].text[:40]]
    print(json.dumps(out))
asyncio.run(main(sys.argv[1], sys.argv[2], sys.argv[3]))
'''
try:
    import mcp                                                       # noqa: F401
    have_sdk = True
except ImportError:
    have_sdk = False
if have_sdk:
    cp = os.path.join(UD, "sdk_client.py")
    open(cp, "w").write(CLIENT)

    def run_client():
        p = subprocess.run([sys.executable, "-I", cp, GT.GATE.status()["url"], tok, DID], capture_output=True, text=True, timeout=90)
        return p.returncode, p.stdout, p.stderr
    rc, so, se = pump(run_client)
    try:
        res = json.loads(so.strip().splitlines()[-1])
    except (ValueError, IndexError):
        res = {}
        print(se[-1500:])
    ok(rc == 0 and res.get("tools") == ["edit_document", "edit_workbook", "list_documents", "read_document", "read_workbook"] and res.get("list", "").startswith(DID + ":") and ("Document " + DID) in res.get("read", "") and res.get("bad", [0])[0] is True,
       f"the real MCP client library connects (discover is refused, initialize is used), lists the tools and calls them ({res})")
else:
    print("(the MCP client library is not installed here: its test is skipped)")

# the stdio bridge (for Claude Desktop): handshake and tool list on its own, calls forwarded to the door
bridge = os.path.join(HERE, "dev_addons", "documents", "dc_gate_bridge.py")
door_file = os.path.join(UD, "gate_live.json")


def bridge_session(messages, door):
    p = subprocess.run([sys.executable, "-I", bridge, "--door", door], input="\n".join(json.dumps(m) for m in messages) + "\n", capture_output=True, text=True, timeout=60)
    return [json.loads(x) for x in p.stdout.splitlines() if x.strip()]


msgs = [rpc("initialize", {"protocolVersion": "2025-06-18"}, 1), rpc("notifications/initialized", rid=None), rpc("tools/list", rid=2), rpc("tools/call", {"name": "list_documents", "arguments": {}}, 3),
        rpc("nonsense", rid=4)]
out = bridge_session(msgs, os.path.join(UD, "no_such_door.json"))
ok([m["id"] for m in out] == [1, 2, 3, 4] and out[0]["result"]["protocolVersion"] == "2025-06-18" and len(out[1]["result"]["tools"]) == 5, "the bridge answers the handshake and the tool list itself (OpenPara need not be running)")
ok(out[2]["result"]["isError"] and "door is shut" in out[2]["result"]["content"][0]["text"] and out[3]["error"]["code"] == -32601, "a call while the door is shut says so; an unknown method is an error")
out = pump(lambda: bridge_session(msgs[:1] + msgs[3:4], door_file))
ok(out[1]["result"]["isError"] is False and DID in out[1]["result"]["content"][0]["text"], "with the door open the bridge forwards the call and gives the answer from the live page")
GT.GATE.new_token()
out = pump(lambda: bridge_session(msgs[3:4], door_file))
ok(out[0]["result"]["isError"] is False, "(a new token is written to the discovery file at once, so the bridge goes on working)")
ok(post(GT.GATE.gate.port, rpc("ping"), token=tok)[0] == 401 and post(GT.GATE.gate.port, rpc("ping"), token=GT.GATE.get_token())[0] == 200, "the old token no longer works, the new one does")

# the dialog
import dc_gate_dialog as GD
d = tab.connect_dialog()
ok("claude mcp add --transport http openpara-documents http://127.0.0.1:" in d.cc_text.toPlainText() and GT.GATE.get_token() in d.cc_text.toPlainText(), "the Connect dialog shows the line for Claude Code, with the token")
cfg = json.loads(d.cd_text.toPlainText())
ok(cfg["mcpServers"]["openpara-documents"]["args"][0].endswith("dc_gate_bridge.py") and cfg["mcpServers"]["openpara-documents"]["args"][2] == door_file and "OPEN" in d.state.text(), "and the JSON for Claude Desktop, with the bridge and the discovery file; it says the door is open")
d.close()

# the end
tab.shutdown()
GT.GATE.shutdown()
ok(not GT.GATE.status()["running"] and not os.path.exists(door_file), "closing the tab shuts the door")

print("FAILED: " + "; ".join(FAILS) if FAILS else "documents gate: all passed")
sys.exit(1 if FAILS else 0)
