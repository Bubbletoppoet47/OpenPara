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

Tests (repository root): `test_documents_core.py` (no Qt), `test_documents_bridge.py` (model <-> Qt), `test_documents_tab.py` (the tab, driven like the ribbon).
