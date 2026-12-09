"""
dc_file.py - the .opdoc file: a zip with document.json, the pictures in media/, and (for a document that was imported from a PDF) original.pdf.  No Qt.

    save(path, doc, media, original=None)   writes the file (a temporary file first, then it replaces the old one, so a failed save never leaves half a file)
    load(path)                              -> Opened(doc, media, original, path)   the document checked (dc_model.validate), the pictures as {name: bytes}, the PDF or None
    peek(path)                              -> {"title", "blocks", "pages", "source"}   without reading the pictures (for lists)

A file that is not a zip, has no document.json, has names that point outside the zip, or is far too big is refused with a plain sentence (DocError), never a traceback.
"""
import json
import os
import tempfile
import zipfile
from collections import namedtuple

import dc_model as M

DOC_NAME, ORIGINAL_NAME = "document.json", "original.pdf"
MAX_JSON = 200 * 1024 * 1024               # document.json
MAX_MEDIA = 1024 * 1024 * 1024             # all pictures together
MAX_FILE = 100 * 1024 * 1024               # one picture or the PDF
Opened = namedtuple("Opened", "doc media original path")


def _plain(doc):
    """The document as it goes into the file: without the private working keys (those that start with an underscore are not saved)."""
    return {k: v for k, v in doc.items() if not k.startswith("_")}


def _check(doc, media):
    M.validate(doc)
    missing = sorted(M.media_used(doc) - set(media))
    if missing:
        raise M.DocError("A picture is missing from the document: " + ", ".join(missing[:3]) + ("." if len(missing) <= 3 else " and more."))


def _fill(z, doc, media, original, indent=1):
    z.writestr(DOC_NAME, json.dumps(_plain(doc), ensure_ascii=False, indent=indent))
    for name in sorted(M.media_used(doc)):
        z.writestr(name, media[name], compress_type=zipfile.ZIP_STORED)                   # pictures are PNG or JPEG already
    if original:
        z.writestr(ORIGINAL_NAME, original, compress_type=zipfile.ZIP_STORED)


def to_bytes(doc, media, original=None):
    """The .opdoc file as bytes (the recovery copy): the same zip that save() writes, made in memory."""
    import io
    _check(doc, media)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        _fill(z, doc, media, original, indent=None)
    return buf.getvalue()


def save(path, doc, media, original=None):
    _check(doc, media)
    folder = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(prefix=".opdoc-", suffix=".tmp", dir=folder)
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            _fill(z, doc, media, original)
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _open_zip(path):
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as ex:
        raise M.DocError(f"{os.path.basename(path)} cannot be opened as an OpenPara document ({ex}).")
    for n in z.namelist():
        if n.startswith(("/", "\\")) or ".." in n.replace("\\", "/").split("/") or ":" in n:
            z.close()
            raise M.DocError("The file has a name that points outside the document, so it was not opened.")
    if DOC_NAME not in z.namelist():
        z.close()
        raise M.DocError(f"{os.path.basename(path)} has no {DOC_NAME}, so it is not an OpenPara document.")
    return z


def _read_doc(z):
    info = z.getinfo(DOC_NAME)
    if info.file_size > MAX_JSON:
        raise M.DocError("The document's text is far too big to open.")
    try:
        doc = json.loads(z.read(DOC_NAME).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as ex:
        raise M.DocError(f"{DOC_NAME} cannot be read ({ex}).")
    return M.validate(doc)


def load(path):
    z = _open_zip(path)
    with z:
        doc = _read_doc(z)
        media, total = {}, 0
        for name in sorted(M.media_used(doc)):
            try:
                info = z.getinfo(name)
            except KeyError:
                raise M.DocError(f"A picture is missing from the file: {name}.")
            total += info.file_size
            if info.file_size > MAX_FILE or total > MAX_MEDIA:
                raise M.DocError("The pictures in this document are far too big to open.")
            media[name] = z.read(name)
        original = None
        if ORIGINAL_NAME in z.namelist():
            if z.getinfo(ORIGINAL_NAME).file_size > MAX_FILE:
                raise M.DocError("The original PDF kept in this document is far too big to open.")
            original = z.read(ORIGINAL_NAME)
    return Opened(doc, media, original, path)


def peek(path):
    z = _open_zip(path)
    with z:
        doc = _read_doc(z)
    src = doc.get("source") or {}
    return {"title": doc.get("title", ""), "blocks": len(doc["blocks"]), "pages": src.get("pages"), "source": src.get("name")}
