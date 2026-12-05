# Documents (workshopping)

A Word-style document tab for OpenPara. It reads a PDF into flowing, editable text and saves the result as an `.opdoc` file, or writes a PDF from it.
Visible only in Full dev mode while it is being worked on. The PDF editor add-on (`pdf_editor`) is separate and untouched.

## What it does
* **Read a PDF** (File > Read a PDF, or open a `.pdf` from this tab): titles, headings, paragraphs, bold / italic / underline / highlight / superscript, bulleted and numbered
  lists, tables (cell lines, or rebuilt from text positions), pictures, drawings and equations kept as pictures, two-column pages, running headers and page numbers dropped,
  paragraphs joined over page breaks.
* **Import check** (right-hand panel): how many of the PDF's words are in the document, reading order, scanned pages, two-column pages, and for the block under the cursor the
  original page with the block outlined, plus the importer's notes about what it was unsure of. Nothing is claimed that was not checked.
* **Edit**: font, size, bold, italic, underline, sub/superscript, highlight, colour, bullets and numbers (Tab / Shift+Tab to change level), alignment, styles (title,
  headings 1-6, caption), tables (insert, add/delete rows and columns, merge/split), pictures (insert or paste), page breaks, find, an outline pane, paper size and margin.
* **Save** as `.opdoc` (a zip: `document.json`, `media/*`, and the original PDF when there is one) or **Save as PDF** (PyMuPDF `Story`: headings become bookmarks).

## In a Workbench
The Workbench has a **Document** block (Component Tools): double-click opens this tab on the block's own `.opdoc`. In that tab Save writes into the block; opening an `.opdoc` or reading a PDF replaces what is in the block (it asks first when there is something in it); Save as writes a copy elsewhere and leaves the block as it is. Everything else is the same as here. (`DocumentsTab.attach_block_file`.)

## Claude can work in an open document (the live door)
File > **Claude** has a **Claude may** box per document: *Off* (the default), *Can read*, *Can read and edit*. While at least one document is not Off, OpenPara listens on `127.0.0.1` (this computer only) for an MCP client, and Claude Code or Claude Desktop **on this computer** can then list, read and change the open document, the way a shared Google Doc is changed while it is open. **Connect...** shows the exact lines for both.
* Three tools: `list_documents`, `read_document` (every block with an id such as `b12`, and the page's version number), `edit_document` (a list of edits that is checked first and then applied as **one undo step**: Ctrl+Z takes it all back; if one edit cannot be applied none is). Edits: `set_text`, `replace`, `insert`, `delete`, `set_cell`, `set_kind`. The text of an edit keeps the formatting that was there.
* An edit is refused when the page changed since Claude read it (also while the person types), so Claude never changes text it has not seen; the changed blocks show a light background for a few seconds.
* Safety: only `127.0.0.1`; every request needs a secret token (kept in the user folder, `New token...` renews it); a request with a wrong `Host` or any `Origin` (a web page) is refused; POST of JSON to `/mcp` only, 4 MB at most; a call waits at most 25 s for the program and is refused while a dialog is open. Nothing is open unless a document's box says so.
* Speaks MCP over Streamable HTTP (protocol versions 2024-11-05 to 2025-11-25, one JSON answer per POST, no sessions). Claude Code connects directly; Claude Desktop only starts programs, so `dc_gate_bridge.py` (standard library only) connects it to the door.
* Not yet: formatting (bold, colours) is not shown to Claude, no tables or pictures can be added or removed through the door, and a block right before a table cannot be deleted (empty it instead). A cloud Claude session cannot reach this computer's door.

## What it does not do yet
No exact page layout (a page break is a grey line, not a page edge), no zoom, no find-and-replace, no headers/footers, comments or tracked changes, no text recognition
(OCR) for scanned pages, no `.docx`. A paragraph that continues from the left column to the right is not joined, and a two-column layout that is really a table may be split.
A picture in the middle of a line, a table inside a table and text frames cannot be kept by the model; saving as PDF says so.

## Files
| file | what |
|---|---|
| `dc_model.py` | the document as plain data (blocks and runs), validation, word counts. No Qt. |
| `dc_file.py` | `.opdoc` read/write (zip, atomic save, plain-words errors). No Qt. |
| `dc_import.py` | PDF to document (PyMuPDF), with the import report. No Qt. |
| `dc_export.py` | document to HTML and to PDF. No Qt. |
| `dc_qt.py` | the document in and out of a `QTextDocument`; the editing helpers the ribbon calls. |
| `dc_tab.py` | the tab: ribbon, page, outline, import check, files. `make_tab(path)` is the factory in `addon.json`. |
| `dc_icons.py` | the ribbon pictures, drawn in code. |
| `dc_gate.py` | the live door: the MCP server, its token and its safety checks. No Qt. |
| `dc_gate_specs.py` | what the door tells a client: instructions and the three tools. Plain data. |
| `dc_gate_tools.py` | what the tools do to the open tabs (read, check, apply as one undo step) and the controller that opens and shuts the door. |
| `dc_gate_bridge.py` | stdio to door bridge for Claude Desktop (runs on its own, standard library only). |
| `dc_gate_dialog.py` | File > Claude > Connect...: whether the door is open and the lines that connect Claude. |

Tests (repository root): `test_documents_core.py` (no Qt), `test_documents_bridge.py` (model <-> Qt), `test_documents_tab.py` (the tab, driven like the ribbon), `test_documents_gate.py` (the door, its safety checks, the tools on real tabs, the real MCP client library and the bridge), `test_wb_document.py` (the Document block).
