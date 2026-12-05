"use strict";
/*
 dc_gate_bridge.js - the Claude Desktop extension of the Documents add-on (the same bridge as dc_gate_bridge.py, written for Node.js, which Claude Desktop brings along).

 Claude Desktop starts this program and talks to it over its standard input and output (the MCP "stdio" transport: one JSON-RPC message per line).  Each tool call is passed on to the
 door of OpenPara (http://127.0.0.1:<port>/mcp, found in the file that OpenPara writes while the door is open, with the token in it) and the answer is given back.  The handshake and the
 tool list are answered here, so Claude Desktop connects even while OpenPara is not running; a tool call then says that the door is shut and what to do.

     node index.js --door <the file that OpenPara writes while the door is open>        (or the same file in the environment variable OPARA_GATE_FILE)

 dc_gate_mcpb.py puts this file into the extension as server/index.js, with server/spec.json next to it (the tools, the instructions and the texts, made from dc_gate_specs.py and
 dc_gate_bridge.py, so that the Python and the Node bridge cannot say different things).  Only Node's own modules are used, and only syntax that old versions of Node know.

 This program starts itself whenever it is loaded - it does NOT ask "am I the main program?" (require.main === module).  Claude Desktop may load a server through a wrapper of its own that
 stands in for stdin and stdout; then the main program is the wrapper, and a program that waits to be the main one never starts and never answers (the 120 seconds of silence in the log).
 It reads process.stdin with plain 'data' events and writes with process.stdout.write, nothing more, so that a stand-in needs to offer no more than that.

 It writes one line to its standard error for each message it gets and each answer it gives (the method and the id - never a token, never the text of a document): Claude Desktop keeps
 that in the log of the extension (Settings > Extensions > OpenPara Documents > the log, or the folder 'logs' of Claude: mcp-server-OpenPara Documents.log).
*/
const fs = require("fs");
const http = require("http");
const path = require("path");

const SPEC = JSON.parse(fs.readFileSync(path.join(__dirname, "spec.json"), "utf8"));
const CALL_TIMEOUT_MS = 40000;                                           // the door itself gives up after 25 s; this is for a door that does not answer at all


/* one line for the log of the extension; a log that cannot be written is no reason to stop */
function note(text) {
  try { process.stderr.write("[openpara-documents] " + text + "\n"); } catch (e) { /* no log */ }
}

/* { url, token } from the door file, or null when there is no door: no file, not what OpenPara writes, or an address that is not on this computer (the token goes nowhere else) */
function doorInfo(file) {
  try {
    const d = JSON.parse(fs.readFileSync(file, "utf8"));
    if (d && typeof d.url === "string" && typeof d.token === "string") {
      const u = new URL(d.url);
      if (u.protocol === "http:" && (u.hostname === "127.0.0.1" || u.hostname === "localhost")) return { url: d.url, token: d.token };
    }
  } catch (e) {
    /* no door file: the door is shut */
  }
  return null;
}

function reply(id, result, error) {
  const m = { jsonrpc: "2.0", id: id };
  if (error !== undefined) m.error = error; else m.result = result;
  return m;
}

function toolText(id, text, isError) {
  return reply(id, { content: [{ type: "text", text: text }], isError: isError === undefined ? true : isError });
}

function parseJson(buf) {
  try { return { ok: true, value: JSON.parse(buf.toString("utf8")) }; } catch (e) { return { ok: false }; }
}

function forward(msg, door) {
  return new Promise(function (resolve) {
    const info = doorInfo(door);
    if (!info) return resolve(toolText(msg.id, SPEC.shut));
    let u;
    try { u = new URL(info.url); } catch (e) { return resolve(toolText(msg.id, SPEC.shut)); }
    const body = Buffer.from(JSON.stringify(msg), "utf8");
    let done = false;
    const finish = function (m) { if (!done) { done = true; resolve(m); } };
    const req = http.request({
      hostname: u.hostname, port: u.port, path: u.pathname + u.search, method: "POST", agent: false,
      headers: { "Content-Type": "application/json", "Accept": "application/json", "Authorization": "Bearer " + info.token, "Content-Length": body.length }
    }, function (res) {
      const chunks = [];
      res.on("data", function (c) { chunks.push(c); });
      res.on("error", function () { finish(toolText(msg.id, SPEC.shut)); });
      res.on("end", function () {
        const parsed = parseJson(Buffer.concat(chunks));
        if (res.statusCode >= 400) {
          const v = parsed.value;
          if (parsed.ok && v && typeof v === "object" && ("error" in v || "result" in v)) {
            if (v.id === undefined || v.id === null) v.id = msg.id;      // the door answers a refusal (a wrong token) without knowing the id: the client waits for ITS id
            return finish(v);
          }
          return finish(toolText(msg.id, "OpenPara's door refused the request (HTTP " + res.statusCode + "). If the token was renewed, restart this connection."));
        }
        if (!parsed.ok) return finish(toolText(msg.id, "OpenPara's door gave an answer that could not be read."));
        finish(parsed.value);
      });
    });
    req.setTimeout(CALL_TIMEOUT_MS, function () { req.destroy(); });
    req.on("error", function () { finish(toolText(msg.id, SPEC.shut)); });
    req.end(body);
  });
}

/* -> a promise of the message to send back, or of null */
function handle(msg, door) {
  if (!msg || typeof msg !== "object" || Array.isArray(msg) || !("method" in msg)) return Promise.resolve(null);
  const method = msg.method;
  const id = msg.id;
  if (id === undefined || id === null) return Promise.resolve(null);   // a notification
  const params = (msg.params && typeof msg.params === "object" && !Array.isArray(msg.params)) ? msg.params : {};
  if (method === "initialize") {
    const want = params.protocolVersion;
    return Promise.resolve(reply(id, {
      protocolVersion: SPEC.supported.indexOf(want) >= 0 ? want : SPEC.latest,
      capabilities: { tools: { listChanged: false } },
      serverInfo: { name: SPEC.serverName, version: SPEC.serverVersion },
      instructions: SPEC.instructions
    }));
  }
  if (method === "ping") return Promise.resolve(reply(id, {}));
  if (method === "tools/list") return Promise.resolve(reply(id, { tools: SPEC.tools }));
  if (method === "tools/call") return forward(msg, door);
  return Promise.resolve(reply(id, undefined, { code: -32601, message: "The method '" + String(method) + "' is not here." }));   // also "server/discover": a client that asks it then knows this is a server of the older kind
}

/* what the log says about a message that came in: the method, the id and (for a tool call) the name of the tool - nothing of its arguments */
function describe(msg) {
  if (!msg || typeof msg !== "object" || Array.isArray(msg)) return "something that is not a request";
  let s = typeof msg.method === "string" ? msg.method : "(no method)";
  if (msg.method === "tools/call" && msg.params && typeof msg.params.name === "string") s += " " + msg.params.name.slice(0, 40);
  if (msg.id !== undefined && msg.id !== null) s += " id=" + JSON.stringify(msg.id).slice(0, 40);
  return s;
}

/* what the log says about an answer: how it ended, not what it says */
function outcome(out) {
  if (out && out.error) return "error " + out.error.code;
  if (out && out.result && out.result.isError === true) return "a tool error (the door is shut, or refused it)";
  return "ok";
}

function argValue(argv, name) {
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === name && i + 1 < argv.length) return argv[i + 1];
    if (typeof argv[i] === "string" && argv[i].indexOf(name + "=") === 0) return argv[i].slice(name.length + 1);
  }
  return null;
}

function main(argv) {
  const fromArgs = argValue(argv, "--door");
  const door = fromArgs !== null ? fromArgs : (process.env.OPARA_GATE_FILE || "");
  const versions = process.versions || {};
  note("started (bridge " + SPEC.serverVersion + ", node " + process.version + (versions.electron ? ", electron " + versions.electron : "") + "; main program: " + (require.main === module ? "yes" : "no")
       + "; stdin: " + (process.stdin ? "yes" : "NO") + "; process: " + String(process.type || "node") + (process.parentPort ? " with a parent port" : "") + "; door file: " + (door || "NONE GIVEN") + (door && !fs.existsSync(door) ? " (not there: OpenPara is not running or has not opened a document yet)" : "") + ")");

  if (process.stdout && typeof process.stdout.on === "function") process.stdout.on("error", function () { process.exit(0); });       // Claude Desktop closed the pipe
  process.on("uncaughtException", function (e) { note("an error that was not expected: " + (e && e.message ? e.message : String(e))); });
  process.on("unhandledRejection", function (e) { note("an error that was not expected: " + (e && e.message ? e.message : String(e))); });

  function send(out) {
    const text = JSON.stringify(out) + "\n";
    process.stdout.write(text);
    note("-> id=" + String(JSON.stringify(out.id)).slice(0, 40) + " " + outcome(out) + " (" + Buffer.byteLength(text) + " bytes)");
  }

  function onLine(line) {
    line = line.trim();
    if (!line) return;
    let msg;
    try { msg = JSON.parse(line); } catch (e) { note("ignored a line that is not JSON (" + line.length + " characters)"); return; }
    note("<- " + describe(msg));
    handle(msg, door).then(function (out) {
      if (out) send(out);
    }, function (e) { note("a message could not be answered: " + (e && e.message ? e.message : String(e))); });       // never let one message end the program
  }

  /* lines the way the MCP SDK reads them: 'data' events of any size, a line ends at a line feed (a carriage return before it is white space) */
  let pending = Buffer.alloc(0);
  function onData(chunk) {
    pending = Buffer.concat([pending, Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk)]);
    let at = pending.indexOf(10);
    while (at >= 0) {
      const line = pending.slice(0, at).toString("utf8");
      pending = pending.slice(at + 1);
      onLine(line);
      at = pending.indexOf(10);
    }
  }
  if (!process.stdin || typeof process.stdin.on !== "function") { note("there is no standard input to read: nothing can be answered"); return; }
  process.stdin.on("data", onData);
  process.stdin.on("end", function () {
    if (pending.length) { const last = pending.toString("utf8"); pending = Buffer.alloc(0); onLine(last); }
    note("Claude Desktop closed its end (stdin ended)");
  });
  process.stdin.on("error", function (e) { note("stdin error: " + (e && e.message ? e.message : String(e))); });
}

main(process.argv.slice(2));
module.exports = { handle: handle, doorInfo: doorInfo };
