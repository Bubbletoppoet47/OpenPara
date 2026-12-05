"""
dc_gate_mcpb.py - the Claude Desktop extension (a .mcpb file) that connects Claude Desktop to the door of the Documents add-on.  No Qt, nothing but the standard library.

A .mcpb file is a zip with a manifest.json: Claude Desktop installs it with one click (double-click the file, or drop it on the Claude Desktop window) and then starts the program in it whenever
it needs the tools.  This one is the Node.js bridge (dc_gate_bridge.js) with the tool list: it passes each call on to the open door of OpenPara, which it finds in the discovery file
(dc_gate.write_discovery) - so it needs no token, no port and no setup, and goes on working when the token or the port changes.  Claude Desktop signs in with the person's own Claude
account; OpenPara never sees a Claude credential.

    build(dest, door_file, icon_png=None)   writes the extension to `dest` (atomically) -> dest
    manifest(door_file, icon=False)         the manifest.json as a dict
    files(door_file, icon_png=None)         {name in the zip: bytes}

The extension is made on the person's computer, when they ask for it, because the path of the discovery file on this computer is in it.  Bump VERSION when the bridge, the manifest OR THE TOOLS
(dc_gate_specs: the bridge answers tools/list from its own copy, server/spec.json) change, so that Claude Desktop sees an update and not the same extension again (1.0.1: the bridge starts itself
whenever it is loaded - 1.0.0 waited to be "the main program" and stayed silent when Claude Desktop loaded it through a wrapper; 1.1.0: edit_document can change how the document looks; 1.2.0: read_workbook and edit_workbook for the Sheets tabs).
"""
import json
import os
import zipfile

import dc_gate_bridge as B
import dc_gate_specs as S

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "1.2.0"
NAME = "openpara-documents"
FILE_NAME = "openpara-documents.mcpb"
MANIFEST_VERSION = "0.2"                                 # the version that every Claude Desktop that knows extensions reads

SHORT = {"list_documents": "Lists the documents and workbooks that are open in OpenPara and that you have opened to Claude.",
         "read_document": "Reads one of those documents as text, block by block.",
         "edit_document": "Changes a document that you allowed Claude to edit: one undo step (Ctrl+Z) per call.",
         "read_workbook": "Reads one of those Sheets workbooks: its sheets, the cells of a range (values and formulas), its charts and names.",
         "edit_workbook": "Changes a workbook that you allowed Claude to edit: cells, formulas, formats, rows and columns, sheets, tables and charts - one undo step (Ctrl+Z) per call."}


def bridge_js():
    with open(os.path.join(HERE, "dc_gate_bridge.js"), "rb") as f:
        return f.read()


def spec():
    """What server/spec.json says: the tools, the instructions and the texts of the Python bridge, so that the two bridges cannot differ."""
    return {"tools": S.TOOLS, "instructions": S.INSTRUCTIONS, "latest": B.LATEST, "supported": list(B.SUPPORTED), "shut": B.SHUT,
            "serverName": B.SERVER_NAME, "serverVersion": B.SERVER_VERSION}


def manifest(door_file, icon=False):
    if "${" in door_file:
        raise ValueError("The path of the door file has '${' in it, which Claude Desktop would take for a variable: " + door_file)
    m = {
        "manifest_version": MANIFEST_VERSION,
        "name": NAME,
        "display_name": "OpenPara Documents",
        "version": VERSION,
        "description": "Lets Claude read and edit the documents and spreadsheets that are open in OpenPara - only the ones you open to Claude.",
        "long_description": ("OpenPara is a program on this computer. In its Documents and Sheets tabs, each open document or workbook has a 'Claude may' box (Off, Can read, Can read and edit). "
                             "This extension lets Claude in Claude Desktop see the ones that are not Off, read them, and change the ones you allowed it to change. "
                             "Every change Claude makes is one undo step in OpenPara (Ctrl+Z). Nothing leaves this computer except what Claude reads or writes in your chat. "
                             "It works only while OpenPara is running and a document or workbook is open to Claude."),
        "author": {"name": "OpenPara"},
        "keywords": ["openpara", "documents", "spreadsheets", "editing"],
        "server": {"type": "node", "entry_point": "server/index.js",
                   "mcp_config": {"command": "node", "args": ["${__dirname}/server/index.js", "--door", door_file], "env": {"OPARA_GATE_FILE": door_file}}},
        "tools": [{"name": t["name"], "description": SHORT[t["name"]]} for t in S.TOOLS],
        "tools_generated": False,
        "compatibility": {"platforms": ["darwin", "win32"]},
    }
    if icon:
        m["icon"] = "icon.png"
    return m


def files(door_file, icon_png=None):
    out = {
        "manifest.json": json.dumps(manifest(door_file, bool(icon_png)), indent=2).encode("utf-8"),
        "server/index.js": bridge_js(),
        "server/spec.json": json.dumps(spec(), indent=1).encode("utf-8"),
        "server/package.json": json.dumps({"name": NAME + "-bridge", "version": VERSION, "private": True, "type": "commonjs"}, indent=1).encode("utf-8"),
    }
    if icon_png:
        out["icon.png"] = bytes(icon_png)
    return out


def build(dest, door_file, icon_png=None):
    """Writes the extension to `dest`; a half-written file is never left under that name."""
    parts = files(door_file, icon_png)
    folder = os.path.dirname(os.path.abspath(dest))
    os.makedirs(folder, exist_ok=True)
    tmp = dest + ".new"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for name in sorted(parts):
                zi = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))          # the same bytes every time
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o644 << 16
                z.writestr(zi, parts[name])
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return dest
