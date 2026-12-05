"use strict";
/*
 dc_gate_bridge.js - the Claude Desktop extension of the Documents add-on (the same bridge as dc_gate_bridge.py, written for Node.js, which Claude Desktop brings along).

 Claude Desktop starts this program and talks to it over its standard input and output (the MCP "stdio" transport: one JSON-RPC message per line).  Each tool call is passed on to the
 door of OpenPara (http://127.0.0.1:<port>/mcp, found in the file that OpenPara writes while the door is open, with the token in it) and the answer is given back.  The handshake and the
 tool list are answered here, so Claude Desktop connects even while OpenPara is not running; a tool call then says that the door is shut and what to do.

     node index.js --door <the file that OpenPara writes while the door is open>

 dc_gate_mcpb.py puts this file into the extension as server/index.js, with server/spec.json next to it (the tools, the instructions and the texts, made from dc_gate_specs.py and
 dc_gate_bridge.py, so that the Python and the Node bridge cannot say different things).  Only Node's own modules are used, and only syntax that old versions of Node know.
*/
const fs = require("fs");
const http = require("http");
const path = require("path");
const readline = require("readline");

const SPEC = JSON.parse(fs.readFileSync(path.join(__dirname, "spec.json"), "utf8"));
const CALL_TIMEOUT_MS = 40000;                                           // the door itself gives up after 25 s; this is for a door that does not answer at all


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
  return Promise.resolve(reply(id, undefined, { code: -32601, message: "The method '" + method + "' is not here." }));
}

function main(argv) {
  const i = argv.indexOf("--door");
  const door = (i >= 0 && i + 1 < argv.length) ? argv[i + 1] : (process.env.OPARA_GATE_FILE || "");
  process.stdout.on("error", function () { process.exit(0); });          // Claude Desktop closed the pipe
  const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
  rl.on("line", function (line) {
    line = line.trim();
    if (!line) return;
    let msg;
    try { msg = JSON.parse(line); } catch (e) { return; }
    handle(msg, door).then(function (out) {
      if (out) process.stdout.write(JSON.stringify(out) + "\n");
    }, function () { /* never let one message end the program */ });
  });
}

if (require.main === module) main(process.argv.slice(2));
module.exports = { handle: handle, doorInfo: doorInfo };
