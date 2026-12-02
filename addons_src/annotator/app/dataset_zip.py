"""
dataset_zip.py - hand a dataset to someone else as ONE zip file, and merge such a zip into a project.  No Qt here, so it is testable.

What is in the zip: every ANNOTATED image (including confirmed ones with no objects) with its boxes (by class NAME), the per-box distance
picks and the LiDAR depth picture of the frame, plus index.json (who made it, the class names, one entry per image).  Videos, generated
distortions (they are recreated), models and every setting stay out.

    index.json   images/<uid>.jpg   depth/<uid>.png

export_zip(..., everything=True) also puts in the pictures nobody has annotated yet, each with its depth picture and NO boxes (an AI draft is not
exported: it is not anybody's annotation).  That is how a whole recorded dataset is saved or moved before it is annotated (the LiDAR network
learns from the dots and needs no boxes).  Such a zip has the format share_zip.FORMAT_ALL, so an older program refuses it instead of reading
those pictures as 'confirmed, nothing in it'; a zip with annotated pictures only keeps the old format and opens in every version.

Importing merges: the same picture (same id, or the same file bytes) is never added twice; a picture that is annotated differently on both
sides is a conflict (keep mine / take theirs / newest edit wins); class names the project does not have are added at the END of its list, so
the numbers on the labels you already have never change.  A picture the zip holds without annotations is added as not annotated, and it never
changes or takes away what you annotated.  The merge itself is share_zip's (analyze_entries / apply_import).
"""
import json
import os
import shutil
import time
import zipfile

import annotator_core as ac
import share_zip as sz

PROGRESS_STEPS = 200                       # the progress callback is called about this often, however many pictures there are
FREE_MARGIN = 64 << 20                     # room kept for the index and the file system


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _gb(n):
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


def need_bytes(project, ids):
    """About how many bytes the zip of these pictures takes (the pictures and their depth images are stored as they are)."""
    n = 0
    for i in ids:
        n += _size(project.image_path(i))
        if project.has_depth(i):
            n += _size(project.depth_path(i))
    return n


def check_room(zip_path, need):
    """Refuses, in words, when the drive the zip goes on has too little free room (a zip of tens of thousands of pictures can be many GB)."""
    try:
        free = shutil.disk_usage(os.path.dirname(os.path.abspath(zip_path)) or ".").free
    except OSError:
        return
    if free < need + FREE_MARGIN:
        raise ValueError(f"The zip needs about {_gb(need)} and the drive it goes on has {_gb(free)} free.\n\nChoose a drive with more room.")


def export_zip(project, zip_path, me, progress_cb=None, everything=False):
    """Writes the annotated images of `project` into `zip_path`; with everything=True every picture, annotated or not (the ones nobody annotated have no boxes).
    Returns {'count', 'annotated', 'unannotated', 'with_depth', 'path'}; count = annotated + unannotated.  Raises ValueError when the drive has too little room."""
    ids = sz.exportable_ids(project) if everything else sz.shareable_ids(project)
    check_room(zip_path, need_bytes(project, ids))
    people = dict(project.manifest.get("people", {}))
    people[me["id"]] = me["name"]
    entries = []
    step = max(1, len(ids) // PROGRESS_STEPS)
    tmp = zip_path + ".part"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED, allowZip64=True) as z:           # pictures are compressed already
            for n, img_id in enumerate(ids, 1):
                if sz.image_sha1(project, img_id) is not None:                               # (None: the file went away since the list was made)
                    e = sz._entry(project, img_id, me, plain=everything and not sz.is_confirmed(project, img_id))
                    z.write(project.image_path(img_id), f"images/{e['uid']}.jpg")
                    if e["has_depth"]:
                        z.write(project.depth_path(img_id), f"depth/{e['uid']}.png")
                    entries.append(e)
                if progress_cb and (n % step == 0 or n == len(ids)):
                    progress_cb(n, len(ids))
            plain_n = sum(1 for e in entries if e.get("annotated") is False)
            body = {"format": sz.FORMAT_ALL if plain_n else sz.FORMAT, "owner": {"id": me["id"], "name": me["name"]}, "updated_at": time.time(),
                    "people": people, "classes": list(project.classes),
                    "images": sorted(entries, key=lambda x: (x.get("set") or "", x.get("sample_index") or 0, x["uid"]))}
            z.writestr(sz.INDEX, json.dumps(body))
        os.replace(tmp, zip_path)
    except BaseException:
        try:
            os.remove(tmp)                                                                   # never leave half a zip beside the real one
        except OSError:
            pass
        raise
    project.manifest["people"] = people
    project.save_manifest()
    return {"count": len(entries), "annotated": len(entries) - plain_n, "unannotated": plain_n,
            "with_depth": sum(1 for e in entries if e["has_depth"]), "path": zip_path}


def read_zip(zip_path, workdir):
    """Unpacks the zip into `workdir` (a new folder) and returns the folder list the merge functions take."""
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        if sz.INDEX not in names:
            raise ValueError("This zip is not a dataset zip from the annotator (it has no index.json).")
        root = os.path.realpath(workdir)
        for n in names:
            if os.path.isabs(n) or ".." in n.replace("\\", "/").split("/") or not os.path.realpath(os.path.join(workdir, n)).startswith(root):
                raise ValueError(f"The zip holds a file with an unsafe name: {n}")
        z.extractall(workdir)
    idx = sz._read_index(workdir)
    if idx is None:
        raise ValueError("The zip's index.json cannot be read, or it is from a different program version.")
    return [{"path": workdir, "index": idx}]


def plan_zip(project, zip_path, workdir, me, progress_cb=None):
    """Looks at what importing the zip would do; nothing is changed.  Returns the share_zip plan (new / update / conflicts / duplicates ...)."""
    folders = read_zip(zip_path, workdir)
    merged = sz.merge_folders(folders)
    plan = sz.analyze_entries(project, merged["entries"], merged["people"], me, progress_cb)
    plan["pending"] = merged["pending"]
    # every class of the zip comes along (in the zip's order), also the ones no image uses yet; names are matched, new ones go at the END
    wanted = [c for c in folders[0]["index"].get("classes", []) if isinstance(c, str)]
    new = [c for c in wanted if c not in project.classes and not ac.Project.validate_class_name(c, project.classes)]
    new += [c for c in plan["new_classes"] if c not in new]
    plan["new_classes"] = new
    plan["bad_classes"] = [c for c in plan["bad_classes"] if c not in new]
    return plan


def apply_zip(project, plan, choices, me, progress_cb=None):
    """choices = {uid: 'mine' | 'theirs'} for the conflicts; None = whoever edited last wins."""
    return sz.apply_import(project, plan, choices, me, progress_cb)
