"""
dc_gate_bridge.py - runs on its own, with nothing but the standard library: lets a client that only STARTS local programs (Claude Desktop) use the door of the Documents add-on.

The client starts this program and talks to it over its standard input and output (the MCP "stdio" transport: one JSON-RPC message per line); the bridge passes each tool call on to the
door (http://127.0.0.1:<port>/mcp, found in the file the program writes while the door is open, with the token in it) and gives the answer back.  It answers the handshake and the tool list
itself, so the client connects even while OpenPara is not running; a tool call then says that the door is shut and what to do.

    python dc_gate_bridge.py --door <the file the program writes while the door is open>

(The Connect dialog of the Documents add-on writes the exact line for this computer.)  The same bridge, written for Node.js, is dc_gate_bridge.js: it is what the Claude Desktop
extension (dc_gate_mcpb.py) runs, because Claude Desktop brings Node.js along and needs no Python on the computer.  The two must answer alike; test_documents_mcpb.py checks it.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dc_gate_specs as S                                              # noqa: E402

LATEST = "2025-11-25"
SUPPORTED = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
SERVER_NAME = "openpara-documents-bridge"
SERVER_VERSION = "1"
SHUT = ("OpenPara's door is shut. In OpenPara open a document in the Documents tab, open the File tab and set 'Claude may' to 'Can read' or 'Can read and edit'; then try again. "
        "(The door is shut while no document is open to Claude, and while OpenPara is not running.)")


def door_info(path):
    """(url, token) from the door file, or None when there is no door (no file, not what OpenPara writes, or an address that is not on this computer: the token goes nowhere else)."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        url, token = d["url"], d["token"]
        if not isinstance(url, str) or not isinstance(token, str):
            return None
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "localhost"):
            return None
        return url, token
    except (OSError, ValueError, KeyError, TypeError):
        return None


def reply(rid, result=None, error=None):
    m = {"jsonrpc": "2.0", "id": rid}
    if error is not None:
        m["error"] = error
    else:
        m["result"] = result
    return m


def tool_text(rid, text, is_error=True):
    return reply(rid, {"content": [{"type": "text", "text": text}], "isError": is_error})


def forward(msg, door):
    info = door_info(door)
    if info is None:
        return tool_text(msg.get("id"), SHUT)
    url, token = info
    try:
        req = urllib.request.Request(url, data=json.dumps(msg).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "Accept": "application/json", "Authorization": "Bearer " + token})
    except ValueError:
        return tool_text(msg.get("id"), SHUT)
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            body = r.read()
    except urllib.error.HTTPError as ex:
        body = ex.read()
        try:
            out = json.loads(body.decode("utf-8"))
            if isinstance(out, dict) and ("error" in out or "result" in out):
                if out.get("id") is None:                              # the door answers a refusal (a wrong token) without knowing the id: the client waits for ITS id
                    out["id"] = msg.get("id")
                return out
        except ValueError:
            pass
        return tool_text(msg.get("id"), f"OpenPara's door refused the request (HTTP {ex.code}). If the token was renewed, restart this connection.")
    except (urllib.error.URLError, OSError):
        return tool_text(msg.get("id"), SHUT)
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError:
        return tool_text(msg.get("id"), "OpenPara's door gave an answer that could not be read.")


def handle(msg, door):
    """-> the message to send back, or None."""
    if not isinstance(msg, dict) or "method" not in msg:
        return None
    method, rid = msg["method"], msg.get("id")
    if rid is None:
        return None                                                    # a notification
    params = msg.get("params")
    if not isinstance(params, dict):
        params = {}
    if method == "initialize":
        want = params.get("protocolVersion")
        return reply(rid, {"protocolVersion": want if want in SUPPORTED else LATEST, "capabilities": {"tools": {"listChanged": False}},
                           "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}, "instructions": S.INSTRUCTIONS})
    if method == "ping":
        return reply(rid, {})
    if method == "tools/list":
        return reply(rid, {"tools": S.TOOLS})
    if method == "tools/call":
        return forward(msg, door)
    return reply(rid, error={"code": -32601, "message": f"The method {method!r} is not here."})


def main(argv):
    door = argv[argv.index("--door") + 1] if "--door" in argv and argv.index("--door") + 1 < len(argv) else os.environ.get("OPARA_GATE_FILE", "")
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        out = handle(msg, door)
        if out is not None:
            sys.stdout.write(json.dumps(out) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
