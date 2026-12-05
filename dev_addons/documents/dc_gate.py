"""
dc_gate.py - the door that lets Claude (or any other MCP client) read and change the documents that are open in the Documents add-on.  No Qt in here: what the tools do to a document
is dc_gate_tools.py's business; this file is the protocol and the safety of the door.

It is an MCP server (the Model Context Protocol that Claude Code and Claude Desktop speak) on the "Streamable HTTP" transport, handshake era (protocol versions 2024-11-05 ... 2025-11-25;
a client that tries the newer 2026-07-28 `server/discover` first is told the method is not there and falls back to `initialize`, as the MCP client library does).  Every message is one
POST to http://127.0.0.1:<port>/mcp and is answered with one JSON object (no streams, no sessions).

The door is shut unless the person opened it (a document set to "Can read" / "Can read and edit" in its ribbon), and when it is open:
  * it listens on 127.0.0.1 only (never on the network);
  * a request needs the secret token (Authorization: Bearer ...), compared in constant time; the token is made once and kept in the user folder;
  * a request whose Host is not 127.0.0.1 / localhost with this port is refused (a web page that rebinds a name to 127.0.0.1 cannot get in), and so is any request that carries an Origin
    (programs do not send one; a web page always does) -- and no CORS header is ever sent;
  * only POST to /mcp, JSON only, at most 4 MB;
  * what a tool does runs through `runner`, which the program points at its main thread (Qt is not thread safe), with a time limit.

    Gate(tools, token, port=DEFAULT_PORT, runner=None)    .start() -> the URL   .stop()
    tools: an object with  instructions (text)  specs() -> [tool dict]  call(name, arguments) -> ToolResult   (raise ToolError(text) for a refusal the model should read)
    load_token(path) / new_token(path)                   the secret, kept as {"token": ...}
    write_discovery(path, url, token)                    what the bridge (dc_gate_bridge.py) reads, so that a changed port or token needs no new setup
"""
import base64
import hmac
import http.server
import json
import os
import secrets
import socketserver
import threading

SUPPORTED = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
SERVER_NAME = "openpara-documents"
SERVER_VERSION = "1"
MAX_BODY = 4 * 1024 * 1024
DEFAULT_PORT = 47625
PATH = "/mcp"
CALL_SECONDS = 25.0
HEADER_MISMATCH = -32020


class ToolError(Exception):
    """A refusal or a failure that the model should read (it becomes a tool result with isError)."""


class ToolResult:
    def __init__(self, text, data=None):
        self.text, self.data = text, data


# ---------------------------------------------------------------------------------------------------- the secret
def new_token(path):
    tok = secrets.token_urlsafe(32)
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"token": tok}, f)
        os.chmod(path, 0o600)
    except OSError:
        pass
    return tok


def load_token(path):
    """The token kept in `path`, a new one when there is none (or it cannot be read)."""
    try:
        with open(path, encoding="utf-8") as f:
            tok = json.load(f).get("token")
        if isinstance(tok, str) and len(tok) >= 24:
            return tok
    except (OSError, ValueError, AttributeError):
        pass
    return new_token(path)


def write_discovery(path, url, token):
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"url": url, "token": token, "pid": os.getpid()}, f)
        os.chmod(path, 0o600)
        return True
    except OSError:
        return False


def remove_discovery(path):
    try:
        os.remove(path)
    except OSError:
        pass


# ---------------------------------------------------------------------------------------------------- JSON-RPC
def rpc_error(code, message, rid=None, data=None):
    e = {"code": code, "message": message}
    if data is not None:
        e["data"] = data
    return {"jsonrpc": "2.0", "id": rid, "error": e}


def decode_header_value(v):
    """Mcp-Name may be sent as =?base64?...?= when it is not plain ASCII."""
    if isinstance(v, str) and v.startswith("=?base64?") and v.endswith("?="):
        try:
            return base64.b64decode(v[9:-2]).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return None
    return v


class Gate:
    def __init__(self, tools, token, port=DEFAULT_PORT, runner=None):
        self.tools, self.token, self.want_port = tools, token, port
        self.runner = runner or (lambda fn: fn())
        self.server = None
        self.thread = None
        self.port = 0
        self.calls = 0                                                  # how many requests were answered (the person sees it in the dialog)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}{PATH}" if self.server else ""

    def running(self):
        return self.server is not None

    # ------------------------------------------------------------------------------------------ start and stop
    def start(self):
        if self.server is not None:
            return self.url
        gate = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server_version = "OpenParaGate"
            sys_version = ""
            timeout = 30                                                 # (a client that stops talking is dropped, not waited for)

            def log_message(self, *a):                                   # (no output on the console)
                pass

            def reply(self, status, body=None, headers=None):
                data = b"" if body is None else json.dumps(body).encode("utf-8")
                self.send_response(status)
                if body is not None:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if data:
                    self.wfile.write(data)

            def refuse(self, status, text, headers=None):
                self.close_connection = True                             # (the body of a refused request is not read, so the connection is not used again)
                self.reply(status, rpc_error(-32600, text), dict(headers or {}, Connection="close"))

            def do_GET(self):
                self.guard_then(self.method_not_allowed)

            do_DELETE = do_PUT = do_PATCH = do_GET

            def method_not_allowed(self):
                self.refuse(405, "Use POST.", {"Allow": "POST"})

            def guard_then(self, fn):
                if not gate.allowed_host(self.headers.get("Host", "")):
                    return self.refuse(403, "This door answers only to 127.0.0.1.")
                if self.headers.get("Origin") is not None:
                    return self.refuse(403, "A web page may not use this door.")
                if not gate.good_token(self.headers.get("Authorization", "")):
                    return self.refuse(401, "The token is missing or wrong.", {"WWW-Authenticate": 'Bearer realm="openpara"'})
                if self.path.split("?")[0] != PATH:
                    return self.refuse(404, f"There is nothing here: the door is {PATH}.")
                fn()

            def do_POST(self):
                self.guard_then(self.post)

            def post(self):
                ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype != "application/json":
                    return self.refuse(415, "Send application/json.")
                try:
                    n = int(self.headers.get("Content-Length") or "-1")
                except ValueError:
                    n = -1
                if n < 0:
                    return self.refuse(411, "Content-Length is needed.")
                if n > MAX_BODY:
                    self.close_connection = True
                    return self.refuse(413, "The message is too big (4 MB at most).")
                raw = self.rfile.read(n)
                try:
                    msg = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    return self.reply(400, rpc_error(-32700, "That is not JSON."))
                status, body = gate.handle(msg, self.headers)
                self.reply(status, body)

        class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = False

        last = None
        ports = [self.want_port + i for i in range(20)] + [0] if self.want_port else [0]
        for p in ports:
            try:
                self.server = Server(("127.0.0.1", p), Handler)
                break
            except OSError as ex:
                last = ex
        if self.server is None:
            raise OSError(f"No port was free for the door ({last}).")
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, name="opara-gate", daemon=True)
        self.thread.start()
        return self.url

    def stop(self):
        s, self.server = self.server, None
        if s is not None:
            try:
                s.shutdown()
                s.server_close()
            except OSError:
                pass
        self.port = 0

    # ------------------------------------------------------------------------------------------ the checks
    def allowed_host(self, host):
        return host.lower() in (f"127.0.0.1:{self.port}", f"localhost:{self.port}")

    def good_token(self, auth):
        scheme, _, tok = auth.partition(" ")
        return scheme.lower() == "bearer" and hmac.compare_digest(tok.strip().encode("utf-8"), self.token.encode("utf-8"))

    # ------------------------------------------------------------------------------------------ one message
    def handle(self, msg, headers=None):
        """-> (HTTP status, the JSON to send or None)."""
        if isinstance(msg, list):                                       # (a batch, as the 2025-03-26 protocol allowed)
            out = []
            for m in msg:
                st, body = self.handle(m, headers)
                if body is not None:
                    out.append(body)
            return (200, out) if out else (202, None)
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return 400, rpc_error(-32600, "That is not a JSON-RPC 2.0 message.")
        method, rid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
        if not isinstance(method, str):
            return (202, None) if "result" in msg or "error" in msg else (400, rpc_error(-32600, "The message has no method.", rid))
        if not isinstance(params, dict):
            return 400, rpc_error(-32602, "params must be an object.", rid)
        if headers is not None:
            hm = headers.get("Mcp-Method")
            if hm is not None and hm != method:
                return 400, rpc_error(HEADER_MISMATCH, f"Header mismatch: Mcp-Method is {hm!r} but the message is {method!r}.", rid)
            hn = headers.get("Mcp-Name")
            if hn is not None and method in ("tools/call", "resources/read", "prompts/get") and decode_header_value(hn) != (params.get("name") or params.get("uri")):
                return 400, rpc_error(HEADER_MISMATCH, "Header mismatch: Mcp-Name is not the name in the message.", rid)
        if "id" not in msg:                                             # a notification: accepted, nothing to say
            return 202, None
        self.calls += 1
        try:
            if method == "initialize":
                want = params.get("protocolVersion")
                return 200, {"jsonrpc": "2.0", "id": rid, "result": {
                    "protocolVersion": want if want in SUPPORTED else SUPPORTED[-1],
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                    "instructions": self.tools.instructions}}
            if method == "ping":
                return 200, {"jsonrpc": "2.0", "id": rid, "result": {}}
            if method == "tools/list":
                return 200, {"jsonrpc": "2.0", "id": rid, "result": {"tools": self.tools.specs()}}
            if method == "tools/call":
                return self.call_tool(rid, params)
        except Exception as ex:                                         # noqa: BLE001
            return 200, rpc_error(-32603, f"The door failed: {type(ex).__name__}: {ex}", rid)
        return 404, rpc_error(-32601, f"The method {method!r} is not here.", rid)

    def call_tool(self, rid, params):
        name, args = params.get("name"), params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(args, dict):
            return 200, rpc_error(-32602, "A tool call needs a name and an arguments object.", rid)
        if name not in {t["name"] for t in self.tools.specs()}:
            return 200, rpc_error(-32602, f"There is no tool called {name!r}.", rid)
        box = {}

        def work():
            try:
                box["r"] = self.tools.call(name, args)
            except ToolError as ex:
                box["e"] = str(ex)
            except Exception as ex:                                     # noqa: BLE001
                box["e"] = f"{type(ex).__name__}: {ex}"

        try:
            self.runner(work)
        except TimeoutError:
            box["e"] = "The program did not answer in time (a dialog may be open in it). Nothing was changed."
        if "e" in box:
            return 200, {"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": box["e"]}], "isError": True}}
        r = box["r"]
        res = {"content": [{"type": "text", "text": r.text}], "isError": False}
        if isinstance(r.data, dict):
            res["structuredContent"] = r.data
        return 200, {"jsonrpc": "2.0", "id": rid, "result": res}
