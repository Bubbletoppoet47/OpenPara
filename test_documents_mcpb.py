"""
test_documents_mcpb.py - the Claude Desktop extension of the Documents add-on (dev_addons/documents/dc_gate_mcpb.py, dc_gate_bridge.js) and the Connect dialog that makes it.  Needs PyQt6 and PyMuPDF;
runs offscreen.  The parts that run the Node bridge need `node` (they are skipped without it); the check by Anthropic's own `mcpb` tool runs when that tool is on the PATH.

  the file:     a zip with manifest.json, server/index.js (the bridge), server/spec.json, an optional icon; the same bytes every time; written whole or not at all; the manifest says what Claude Desktop needs
                (a Node server, the door file of this computer, the three tools, Windows and macOS) and a path that Claude Desktop would take for a variable is refused
  the bridge:   the Node bridge answers exactly like the Python one (handshake, tool list, a shut door, bad input), forwards calls to a door and reports a refused or a lost door in words
  the whole way: Node bridge -> the real door -> a real open document: list, read, edit (ONE undo step); a new token does not stop it
  the dialog:   the button makes the file next to the discovery file and opens it; the line under it says Waiting, then Connected when Claude has used the door; the other ways are one click away
python test_documents_mcpb.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
UD = tempfile.mkdtemp(prefix="opara_mcpb_ud_")
os.environ["OPARA_USER_DIR"] = UD
sys.path.insert(0, os.path.join(HERE, "dev_addons", "documents"))
sys.path.insert(0, HERE)

from PyQt6.QtWidgets import QApplication

import dc_gate as G
import dc_gate_bridge as B
import dc_gate_dialog as GD
import dc_gate_mcpb as MC
import dc_gate_specs as S
import dc_gate_tools as GT
import dc_model as M
import dc_tab as T

app = QApplication.instance() or QApplication([])
FAILS = []
NODE = shutil.which("node")
DOCS = os.path.join(HERE, "dev_addons", "documents")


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


def rpc(method, params=None, rid=1):
    m = {"jsonrpc": "2.0", "method": method}
    if rid is not None:
        m["id"] = rid
    if params is not None:
        m["params"] = params
    return m


WORK = tempfile.mkdtemp(prefix="opara_mcpb_work_")
DOOR = os.path.join(UD, "documents_gate_live.json")
OUT = os.path.join(WORK, "openpara-documents.mcpb")


def read_zip(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}, z


# ------------------------------------------------------------------------------------------------------------------------------------------------ the file
MC.build(OUT, DOOR)
parts, z = read_zip(OUT)
ok(sorted(parts) == ["manifest.json", "server/index.js", "server/package.json", "server/spec.json"], f"the extension is a zip with the manifest, the bridge and its texts ({sorted(parts)})")
m = json.loads(parts["manifest.json"])
ok(all(k in m for k in ("name", "version", "description", "author", "server", "manifest_version")) and m["author"] == {"name": "OpenPara"} and m["manifest_version"] == "0.2", "the manifest has what Claude Desktop requires")
srv = m["server"]
ok(srv["type"] == "node" and srv["entry_point"] == "server/index.js" and srv["mcp_config"]["command"] == "node", "it runs a Node program (Claude Desktop brings Node along: nothing to install)")
ok(srv["mcp_config"]["args"] == ["${__dirname}/server/index.js", "--door", DOOR] and srv["mcp_config"]["env"] == {"OPARA_GATE_FILE": DOOR},
   "the program is told where this computer's door file is, in its arguments and (if a wrapper drops those) in its environment - no token or port in the extension")
ok(m["version"] == MC.VERSION == "1.0.1" and json.loads(parts["server/package.json"])["version"] == MC.VERSION, "the version is the one of this bridge (Claude Desktop sees an update, not the same extension again)")
ok([t["name"] for t in m["tools"]] == [t["name"] for t in S.TOOLS] and all(t["description"] for t in m["tools"]) and m["tools_generated"] is False, "it lists the three tools of the door")
ok(m["compatibility"]["platforms"] == ["darwin", "win32"] and "icon" not in m and "icon.png" not in parts, "Windows and macOS; no picture unless one is given")
ok(parts["server/index.js"] == open(os.path.join(DOCS, "dc_gate_bridge.js"), "rb").read(), "the program in it is dc_gate_bridge.js, byte for byte")
sp = json.loads(parts["server/spec.json"])
ok(sp["tools"] == json.loads(json.dumps(S.TOOLS)) and sp["instructions"] == S.INSTRUCTIONS and sp["shut"] == B.SHUT and sp["latest"] == B.LATEST and sp["supported"] == list(B.SUPPORTED)
   and sp["serverName"] == B.SERVER_NAME and sp["serverVersion"] == B.SERVER_VERSION, "its texts come from the same place as the Python bridge's (they cannot differ)")
ok(json.loads(parts["server/package.json"])["type"] == "commonjs", "it says that it is plain CommonJS, whatever folder it is installed under")
ok(all(i.date_time == (2020, 1, 1, 0, 0, 0) for i in z.infolist()), "every file has the same date")
MC.build(os.path.join(WORK, "again.mcpb"), DOOR)
ok(open(OUT, "rb").read() == open(os.path.join(WORK, "again.mcpb"), "rb").read(), "building twice gives the same bytes")

hard = "C:\\Users\\Ian \"Selga\"\\App Data\\Ünï\\documents_gate_live.json"
MC.build(os.path.join(WORK, "hard.mcpb"), hard, icon_png=b"\x89PNG-test")
hp, _z = read_zip(os.path.join(WORK, "hard.mcpb"))
hm = json.loads(hp["manifest.json"])
ok(hm["server"]["mcp_config"]["args"][2] == hard and hm["icon"] == "icon.png" and hp["icon.png"] == b"\x89PNG-test", "a Windows path with spaces, quotes and accents survives; a picture is added and named in the manifest")
nested = os.path.join(WORK, "a", "b", "x.mcpb")
MC.build(nested, DOOR)
ok(os.path.exists(nested) and not os.path.exists(nested + ".new"), "the folder is made when it is missing, and no half-written file is left")
bad = os.path.join(WORK, "bad.mcpb")
try:
    MC.build(bad, "C:\\x\\${HOME}\\door.json")
    raised = False
except ValueError:
    raised = True
ok(raised and not os.path.exists(bad) and not os.path.exists(bad + ".new"), "a door path that Claude Desktop would take for a variable is refused, and nothing is written")
try:
    MC.build(os.path.join(WORK, "nodir", "x.mcpb"), DOOR)
    old = open(OUT, "rb").read()
    open(os.path.join(WORK, "blocked"), "w").write("a file where a folder is needed")
    try:
        MC.build(os.path.join(WORK, "blocked", "x.mcpb"), DOOR)
        failed = False
    except OSError:
        failed = True
    ok(failed, "a folder that cannot be made is an OSError (the dialog says so in words)")
except OSError as ex:
    ok(False, f"building into a new folder failed: {ex}")

mcpb = shutil.which("mcpb")
if mcpb:
    un = os.path.join(WORK, "unpacked")
    r1 = subprocess.run([mcpb, "unpack", OUT, un], capture_output=True, text=True, timeout=120)
    r2 = subprocess.run([mcpb, "validate", os.path.join(un, "manifest.json")], capture_output=True, text=True, timeout=120)
    ok(r1.returncode == 0 and r2.returncode == 0 and "passes" in (r2.stdout + r2.stderr), f"Anthropic's mcpb tool unpacks the file and accepts the manifest ({(r2.stdout + r2.stderr).strip()[-60:]})")
else:
    print("(the mcpb tool is not on the PATH: its check is skipped)")

# ------------------------------------------------------------------------------------------------------------------------------------------------ the bridges
J = json.dumps


def run_py(lines, door):
    p = subprocess.run([sys.executable, "-I", os.path.join(DOCS, "dc_gate_bridge.py"), "--door", door], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=90)
    return [json.loads(x) for x in p.stdout.splitlines() if x.strip()], p.returncode


RUNNERS = [("Python bridge", run_py)]
run_node = None
if not NODE:
    print("(node is not installed here: the tests of the Node bridge are skipped)")
else:
    BUNDLE = os.path.join(WORK, "bundle")
    with zipfile.ZipFile(OUT) as zz:
        zz.extractall(BUNDLE)
    index = os.path.join(BUNDLE, "server", "index.js")
    r = subprocess.run([NODE, "--check", index], capture_output=True, text=True, timeout=60)
    ok(r.returncode == 0, f"the program of the extension has no syntax error ({r.stderr.strip()[:80]})")

    def run_node(lines, door):                                       # noqa: F811
        p = subprocess.run([NODE, index, "--door", door], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=90)
        return [json.loads(x) for x in p.stdout.splitlines() if x.strip()], p.returncode
    RUNNERS.append(("Node bridge", run_node))

    # Claude Desktop may load a server through a wrapper of its own that stands in for stdin and stdout (then the program is not "the main program": version 1.0.0 waited for that and stayed silent
    # for 120 seconds).  Two stand-ins: one with real streams, one that offers no more than on('data') and write() and hands over strings in halves.
    SHIM_STREAMS = """
const { Readable, Writable } = require("stream");
const entry = process.argv[2];
const realIn = process.stdin, realOut = process.stdout;
const stdin = new Readable({ read() {} });
const stdout = new Writable({ write(chunk, enc, cb) { realOut.write(chunk, cb); } });
realIn.on("data", function (c) { stdin.push(c); });
realIn.on("end", function () { stdin.push(null); });
Object.defineProperty(process, "stdin", { value: stdin, configurable: true });
Object.defineProperty(process, "stdout", { value: stdout, configurable: true });
process.argv = [process.argv[0], entry].concat(process.argv.slice(3));
require(entry);
"""
    SHIM_MINIMAL = """
const EventEmitter = require("events");
const entry = process.argv[2];
const realIn = process.stdin, realOut = process.stdout;
const stdin = new EventEmitter();
const stdout = { write: function (s) { realOut.write(s); return true; } };
realIn.setEncoding("utf8");
realIn.on("data", function (t) { const h = Math.floor(t.length / 2); stdin.emit("data", t.slice(0, h)); setTimeout(function () { stdin.emit("data", t.slice(h)); }, 20); });
realIn.on("end", function () { setTimeout(function () { stdin.emit("end"); }, 150); });
Object.defineProperty(process, "stdin", { value: stdin, configurable: true });
Object.defineProperty(process, "stdout", { value: stdout, configurable: true });
process.argv = [process.argv[0], entry].concat(process.argv.slice(3));
require(entry);
"""
    for label_, code_ in (("a wrapper with streams", SHIM_STREAMS), ("a wrapper with nothing but on('data') and write()", SHIM_MINIMAL)):
        shim_file = os.path.join(WORK, "shim_%d.js" % len(RUNNERS))

        def run_shim(lines, door, _f=shim_file, _c=code_):                      # noqa: B023
            if not os.path.exists(_f):
                open(_f, "w").write(_c)
            p = subprocess.run([NODE, _f, index, "--door", door], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=90)
            return [json.loads(x) for x in p.stdout.splitlines() if x.strip()], p.returncode
        RUNNERS.append(("Node bridge behind " + label_, run_shim))


def by_id(msgs):
    return sorted(msgs, key=lambda x: json.dumps(x.get("id"), sort_keys=True))


def each(lines, door):
    """-> {name: answers} of every bridge that can run here."""
    return {name: run(lines, door) for name, run in RUNNERS}


def alike(outs):
    """Do all the bridges give the same answers (in any order)?"""
    vals = [by_id(o[0]) for o in outs.values()]
    return all(v == vals[0] for v in vals)


no_door = os.path.join(WORK, "no_such_door.json")
session = [J(rpc("initialize", {"protocolVersion": "2025-06-18"}, 1)), J(rpc("notifications/initialized", rid=None)), J(rpc("tools/list", rid=2)), J(rpc("ping", rid=3)),
           J(rpc("tools/call", {"name": "list_documents", "arguments": {}}, 4)), J(rpc("nonsense", rid=5)), J(rpc("initialize", {"protocolVersion": "1999-01-01"}, 6)),
           "", "this is not json", J(rpc("initialize", [], "str-id")), J(rpc("tools/list", None, 0)), J([1, 2, 3]), J({"id": 9}), J(rpc("initialize", None, 7)), J(rpc("server/discover", {}, "probe"))]
outs = each(session, no_door)
for name, (out, rc) in outs.items():
    ids = sorted(str(x["id"]) for x in out)
    byid = {x["id"]: x for x in out}
    ok(rc == 0 and ids == sorted(["1", "2", "3", "4", "5", "6", "7", "0", "str-id", "probe"]), f"{name}: every request got an answer; notifications, blank lines and rubbish got none and did no harm ({ids})")
    ok(byid[1]["result"]["protocolVersion"] == "2025-06-18" and byid[6]["result"]["protocolVersion"] == B.LATEST and len(byid[2]["result"]["tools"]) == 3 and byid["str-id"]["result"]["serverInfo"]["name"] == B.SERVER_NAME,
       f"{name}: speaks the version the client asked for, or the newest it knows, and lists the tools (even while OpenPara is not running)")
    ok(byid[4]["result"]["isError"] is True and "door is shut" in byid[4]["result"]["content"][0]["text"] and byid[5]["error"]["code"] == -32601 and "'nonsense'" in byid[5]["error"]["message"],
       f"{name}: a call while OpenPara is not running says that the door is shut; an unknown method is an error")
    ok(byid["probe"]["error"]["code"] == -32601 and "server/discover" in byid["probe"]["error"]["message"], f"{name}: the probe that a newer client sends first (server/discover) is answered with an error for ITS id, so the client knows this is a server of the older kind")
    ok(run_py([], no_door) == ([], 0) and (run_node is None or run_node([], no_door) == ([], 0)), f"{name}: ends quietly when Claude Desktop closes its end")
ok(alike(outs), "the Node bridge answers exactly like the Python one: handshake, tool list, ping, a shut door, unknown methods, odd input")


# a stub behind a real door (no Qt): what is forwarded, what a refusal or a lost door looks like
class Stub:
    instructions = "stub"

    def specs(self):
        return S.TOOLS

    def call(self, name, args):
        if name == "list_documents":
            return G.ToolResult("one document", {"documents": [1]})
        raise G.ToolError("no such document")


TOKEN = "t" * 40
gate = G.Gate(Stub(), TOKEN, port=0)
url = gate.start()
d_ok = os.path.join(WORK, "door_ok.json")
G.write_discovery(d_ok, url, TOKEN)
call = [J(rpc("tools/call", {"name": "list_documents", "arguments": {}}, 1)), J(rpc("tools/call", {"name": "read_document", "arguments": {"document": "doc9"}}, 2))]
outs = each(call, d_ok)
for name, (out, rc) in outs.items():
    nb = {x["id"]: x for x in out}
    ok(nb[1]["result"]["isError"] is False and nb[1]["result"]["content"][0]["text"] == "one document" and nb[1]["result"]["structuredContent"] == {"documents": [1]}, f"{name}: a call is passed to the door and the answer comes back")
    ok(nb[2]["result"]["isError"] is True and "no such document" in nb[2]["result"]["content"][0]["text"], f"{name}: a refusal of a tool arrives as a result with isError (the model reads it)")
ok(alike(outs), "(the same from both bridges)")

if run_node:
    def talk(pieces, args=None, env=None, gap=0.2):
        """The Node bridge as Claude Desktop runs it, with its input arriving in pieces -> (answers, exit code, what it wrote to stderr)."""
        e = dict(os.environ)
        e.pop("OPARA_GATE_FILE", None)
        e.update(env or {})
        pr = subprocess.Popen([NODE, index] + (["--door", d_ok] if args is None else args), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=e)
        for piece in pieces:
            pr.stdin.write(piece)
            pr.stdin.flush()
            time.sleep(gap)
        pr.stdin.close()
        o, er = pr.communicate(timeout=60)
        return [json.loads(x) for x in o.decode("utf-8").splitlines() if x.strip()], pr.returncode, er.decode("utf-8", "replace")

    first = (J(rpc("initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "\u00dcn\u00ef Desktop", "version": "1"}}, 0), ensure_ascii=False) + "\n").encode("utf-8")
    cut = first.index("\u00dc".encode("utf-8")) + 1                                         # in the middle of the two bytes of a letter
    second = (J(rpc("tools/list", None, 2)) + "\r\n").encode("utf-8")
    third = (J(rpc("tools/call", {"name": "list_documents", "arguments": {}}, 3)) + "\n").encode("utf-8")
    out, rc, err = talk([first[:cut], first[cut:], second[:5], second[5:], third])
    ids = sorted(x["id"] for x in out)
    ok(rc == 0 and ids == [0, 2, 3], f"the Node bridge reads its input the way the MCP SDK does: pieces of any size (even half a letter), a line ends at a line feed, CRLF is fine ({ids})")
    ok(any(x["id"] == 3 and x["result"]["content"][0]["text"] == "one document" for x in out), "...and a call that comes in pieces still reaches the door")
    ok("[openpara-documents] started" in err and "main program: yes" in err and "<- initialize id=0" in err and "-> id=0 ok" in err and "<- tools/call list_documents id=3" in err and "-> id=3 ok" in err,
       "it says in its log (stderr) when it started, what it received and how it answered (Claude Desktop keeps that in the log of the extension)")
    ok(TOKEN not in err and "one document" not in err and "Bearer" not in err and "documents\": [1]" not in err, "...and the log never has the token or what a document or a tool answered")
    out, rc, err = talk([(J(rpc("tools/call", {"name": "list_documents", "arguments": {}}, 1)) + "\n").encode("utf-8")], args=[], env={"OPARA_GATE_FILE": d_ok})
    ok(rc == 0 and out[0]["result"]["content"][0]["text"] == "one document", "without --door the door file comes from OPARA_GATE_FILE (the extension sets both)")
    out, rc, err = talk([(J(rpc("tools/call", {"name": "list_documents", "arguments": {}}, 1)) + "\n").encode("utf-8")], args=["--door=" + d_ok])
    ok(rc == 0 and out[0]["result"]["content"][0]["text"] == "one document", "--door=<file> works too")
    out, rc, err = talk([(J(rpc("initialize", {}, 1)) + "\n").encode("utf-8")], args=["--door", no_door])
    ok(rc == 0 and out[0]["id"] == 1 and "not there: OpenPara is not running" in err, "when the door file is not there the log says so (and the handshake works all the same)")
    out, rc, err = talk([b"not json at all\n", (J(rpc("ping", None, 4)) + "\n").encode("utf-8")], args=["--door", no_door])
    ok(rc == 0 and [x["id"] for x in out] == [4] and "ignored a line that is not JSON" in err, "a line that is not JSON is ignored (and logged); the next one is answered")
    out, rc, err = talk([(J(rpc("ping", None, 5))).encode("utf-8")], args=["--door", no_door])                    # the last line has no line feed: Claude Desktop closed its end
    ok(rc == 0 and [x["id"] for x in out] == [5] and "stdin ended" in err, "a last line without a line feed is still answered when Claude Desktop closes its end")
    src_js = open(os.path.join(DOCS, "dc_gate_bridge.js"), encoding="utf-8").read()
    ok("if (require.main" not in src_js and "\nmain(process.argv.slice(2));" in src_js, "the program starts itself whenever it is loaded (it does not wait to be 'the main program': a wrapper of Claude Desktop is the main program then)")

d_bad = os.path.join(WORK, "door_bad_token.json")
G.write_discovery(d_bad, url, "w" * 40)
outs = each(call[:1], d_bad)
for name, (out, rc) in outs.items():
    ok(out[0]["id"] == 1 and out[0]["error"]["code"] == -32600 and "token" in out[0]["error"]["message"], f"{name}: a wrong token is reported in words, for the id of the request (a client waits for that id)")
ok(alike(outs), "(the same from both bridges)")
gate.stop()
d_gone = os.path.join(WORK, "door_gone.json")
G.write_discovery(d_gone, url, TOKEN)
outs = each(call[:1], d_gone)
ok(all("door is shut" in out[0]["result"]["content"][0]["text"] for out, rc in outs.values()) and alike(outs), "a door that has gone (OpenPara closed, the file left behind) is reported as shut")
for label, content in (("junk", "not json"), ("no url", json.dumps({"token": "x"})), ("a bad url", json.dumps({"url": "nonsense", "token": "x"})), ("a list", "[1]"),
                       ("an address on another computer", json.dumps({"url": "http://192.0.2.1:9/mcp", "token": "x"})),
                       ("a https address", json.dumps({"url": "https://127.0.0.1:9/mcp", "token": "x"})), ("a number for a url", json.dumps({"url": 5, "token": "x"}))):
    dd = os.path.join(WORK, "door_x.json")
    open(dd, "w").write(content)
    outs = each(call[:1], dd)
    ok(all(rc == 0 and "door is shut" in out[0]["result"]["content"][0]["text"] for out, rc in outs.values()) and alike(outs), f"a door file with {label} counts as a shut door (and the bridge does not crash or send the token anywhere)")

import http.server                                                   # a server that is not the door: answers 200 with something that is not JSON


class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):                                               # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        body = b"<html>not json</html>"
        self.send_response(200 if self.path == "/mcp" else 500)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


srv_ = http.server.HTTPServer(("127.0.0.1", 0), H)
th = threading.Thread(target=srv_.serve_forever, daemon=True)
th.start()
d_g = os.path.join(WORK, "door_garbage.json")
G.write_discovery(d_g, f"http://127.0.0.1:{srv_.server_address[1]}/mcp", "x")
outs = each(call[:1], d_g)
ok(all("could not be read" in out[0]["result"]["content"][0]["text"] for out, rc in outs.values()) and alike(outs), "an answer that is not JSON is reported in words")
G.write_discovery(d_g, f"http://127.0.0.1:{srv_.server_address[1]}/other", "x")
outs = each(call[:1], d_g)
ok(all("HTTP 500" in out[0]["result"]["content"][0]["text"] for out, rc in outs.values()) and alike(outs), "a server error is reported in words (HTTP 500)")
srv_.shutdown()
srv_.server_close()

# ------------------------------------------------------------------------------------------------------------------------------------------------ the whole way: bridge -> the real door -> a real open document
BRIDGE_NAME, run_bridge = ("Node bridge", run_node) if run_node else RUNNERS[0]          # the Node bridge (what the extension runs) when node is here


def make_doc():
    d = M.new_document("Bracket")
    d["blocks"] = [M.new_block(d, "title", "Bracket report"), M.new_block(d, "heading", "Introduction", level=1), M.new_block(d, "paragraph", "The bracket holds the hinge.")]
    return d


def new_tab():
    t = T.make_tab()
    t.problem = lambda title_, text: None
    t.load_document(make_doc(), {}, None, None, False, "Bracket report")
    t.show()
    return t


def texts(t):
    doc, _m = t.current_model()
    return [(b["id"], M.block_text(b)) for b in doc["blocks"]]


GT.GATE.configure(port=0, token_path=os.path.join(UD, "gate_tok.json"), discovery_path=DOOR)
tab = new_tab()
ok(not GT.GATE.status()["running"] and not os.path.exists(DOOR), "OpenPara's door is shut until a document is opened to Claude")
dlg = GD.GateDialog()
ok(dlg.cc_text.toPlainText() != "" and "Waiting for Claude" in dlg.ext_status.text() and "shut" in dlg.ext_status.text(), "the dialog says Waiting, and why (the door is shut)")
opened = []
dlg.open_path = lambda p: opened.append(p) or True
ok(dlg.install_extension() is True and dlg.mcpb_file == os.path.join(UD, MC.FILE_NAME) and os.path.exists(dlg.mcpb_file) and opened == [dlg.mcpb_file], "the button makes the extension next to the door file and opens it")
mp, _z2 = read_zip(dlg.mcpb_file)
dm = json.loads(mp["manifest.json"])
ok(dm["server"]["mcp_config"]["args"][2] == DOOR and dm.get("icon") == "icon.png" and mp["icon.png"][:8] == b"\x89PNG\r\n\x1a\n" and len(mp["icon.png"]) > 1000, "it carries this computer's door file and the picture")
ok(not dlg.ext_file.isHidden() and dlg.mcpb_file in dlg.ext_file.text() and "Install Extension" in dlg.ext_file.text() and not dlg.show_btn.isHidden(), "the dialog says where the file is and what to do if Claude Desktop did not open it")
dlg.show_btn.click()
ok(opened[-1] == UD, "'Show the file' opens the folder")

tab.set_gate_level("edit")
DID = GT.GATE.id_of(tab)
ok(GT.GATE.status()["running"] and os.path.exists(DOOR), "setting a document to 'Can read and edit' opens the door and writes the door file")
dlg.tick()
ok("Waiting for Claude" in dlg.ext_status.text() and "shut" not in dlg.ext_status.text(), "the dialog still waits: Claude has not used the door yet")
out, _ = pump(lambda: run_bridge([J(rpc("tools/call", {"name": "list_documents", "arguments": {}}, 2))], DOOR))
ok(out[0]["result"]["isError"] is False and DID in out[0]["result"]["content"][0]["text"] and "Bracket report" in out[0]["result"]["content"][0]["text"], f"through the {BRIDGE_NAME} Claude sees the open document ({DID})")
dlg.tick()
ok("Connected" in dlg.ext_status.text() and "1 time" in dlg.ext_status.text(), f"the dialog says Connected as soon as Claude has used the door ({dlg.ext_status.text()})")
out, _ = pump(lambda: run_bridge([J(rpc("tools/call", {"name": "read_document", "arguments": {"document": DID}}, 3))], DOOR))
txt = out[0]["result"]["content"][0]["text"]
ok(out[0]["result"]["isError"] is False and "b3" in txt and "The bracket holds the hinge." in txt, "it reads the document block by block")
base = texts(tab)
edit = {"name": "edit_document", "arguments": {"document": DID, "version": tab.version, "edits": [{"op": "set_text", "block": "b3", "text": "The bracket holds the hinge and the latch."},
                                                                                               {"op": "replace", "find": "Introduction", "with": "Overview"}]}}
out, _ = pump(lambda: run_bridge([J(rpc("tools/call", edit, 4))], DOOR))
ok(out[0]["result"]["isError"] is False, f"it edits the document ({out[0]['result']['content'][0]['text'][:80]})")
now = dict(texts(tab))
ok(now["b3"] == "The bracket holds the hinge and the latch." and now["b2"] == "Overview", "the text in OpenPara changed")
tab.edit.undo()
ok(texts(tab) == base, "ONE Ctrl+Z puts both edits back")
stale = {"name": "edit_document", "arguments": {"document": DID, "version": 1, "edits": [{"op": "set_text", "block": "b1", "text": "x"}]}}
out, _ = pump(lambda: run_bridge([J(rpc("tools/call", stale, 5))], DOOR))
ok(out[0]["result"]["isError"] is True and texts(tab) == base, "an edit that is based on an old version is refused, and nothing changed")
GT.GATE.new_token()
out, _ = pump(lambda: run_bridge([J(rpc("tools/call", {"name": "list_documents", "arguments": {}}, 6))], DOOR))
ok(out[0]["result"]["isError"] is False and DID in out[0]["result"]["content"][0]["text"], "a new token does not stop the extension (it reads the door file again on every call)")
dlg.tick()
ok("Connected" in dlg.ext_status.text() and "5 time" in dlg.ext_status.text(), f"(the dialog counts the calls: {dlg.ext_status.text()})")

# the dialog's other parts
ok(dlg.more.isHidden() and dlg.more_btn.text().startswith("Other ways"), "the lines for Claude Code and for editing the config by hand are behind 'Other ways to connect'")
dlg.more_btn.setChecked(True)
ok(not dlg.more.isHidden() and "installed" in dlg.more.findChildren(type(dlg.state))[0].text() and "claude mcp add --transport http openpara-documents" in dlg.cc_text.toPlainText(),
   "opening it shows the Claude Code line, with a note that Claude Code has to be installed first")
cfg = json.loads(dlg.cd_text.toPlainText())
ok(cfg["mcpServers"]["openpara-documents"]["args"][0].endswith("dc_gate_bridge.py") and cfg["mcpServers"]["openpara-documents"]["args"][2] == DOOR, "and the JSON for Claude Desktop by hand")
dlg.show()
ok(dlg.timer.isActive(), "while the dialog is shown it looks at the door every second")
dlg.hide()
ok(not dlg.timer.isActive(), "and stops when it is hidden")
dlg.close()

# the door shuts: the dialog says so, and the count starts again when it opens
tab.set_gate_level("off")
dlg2 = GD.GateDialog()
ok("shut" in dlg2.ext_status.text(), "after the last document is closed to Claude the dialog says that the door is shut")
tab.set_gate_level("read")
dlg2.calls0 = 99
dlg2.tick()
ok(dlg2.calls0 == 0 and "Waiting" in dlg2.ext_status.text(), "when the door opens again its count starts again, and the dialog waits again")
dlg2.close()
tab.shutdown()
GT.GATE.shutdown()
ok(not os.path.exists(DOOR), "closing the tab shuts the door and removes the door file")

png = GD.icon_png(64)
ok(png is not None and png[:8] == b"\x89PNG\r\n\x1a\n", "the picture of the extension is a PNG")

print("FAILED: " + "; ".join(FAILS) if FAILS else "documents mcpb: all passed")
sys.exit(1 if FAILS else 0)
