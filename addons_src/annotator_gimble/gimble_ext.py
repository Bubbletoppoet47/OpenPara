"""gimble_ext.py - Data > Import Gimble session... (a ribbon button) for the Annotator window.  A session folder recorded by gimble_pi.py (index.csv + images/ +
depth/), or the dataset folder holding several of them.  Several session folders can be picked at once (Ctrl-click, Shift-click) and are imported together.
Re-importing only adds samples that are not there yet, so annotations are never disturbed.  The annotator keeps no Gimble code of its own except the reader in
annotator_core (Project.import_gimble_session)."""
import os


def find_sessions(picked):
    """The session folders in the folders that were picked (no Qt here): a picked folder that is a session is taken as it is; one that is not, but holds sessions, gives the sessions in it;
    anything else is skipped.  -> (sessions: sorted, each once; skipped: the picked folders that are no recording and hold none; expanded: a picked folder was opened for the sessions in it)"""
    import annotator_core as ac
    found, skipped, expanded = set(), [], False
    for p in picked:
        p = os.path.normpath(p)
        if ac.is_gimble_session(p):
            found.add(p)
            continue
        try:
            sub = [os.path.join(p, d) for d in os.listdir(p) if ac.is_gimble_session(os.path.join(p, d))]
        except OSError:
            sub = []
        if sub:
            found.update(sub)
            expanded = True
        else:
            skipped.append(p)
    return sorted(found), skipped, expanded


def skipped_text(skipped, show=5):
    """One line that names the folders that were skipped, or '' when none."""
    if not skipped:
        return ""
    names = [os.path.basename(p) or p for p in skipped]
    more = f" and {len(names) - show} more" if len(names) > show else ""
    return f"Skipped {len(names)} folder(s) that are not recordings (no index.csv and images folder): {', '.join(names[:show])}{more}."


def import_gimble_session(win, path=None):
    """path: a session folder or a folder of sessions to import without asking for one (the Gimble connection add-on gives the folder it
    downloaded the recordings to).  Without it the person picks: one session folder, the folder that holds the sessions, or several session
    folders with Ctrl-click and Shift-click (those are imported together, with one question about the sample interval)."""
    import threading
    import qtk
    if not win.ensure_saved("Importing a session puts a copy of its photos in the project."):
        return
    picked = [path] if path else qtk.ask_dirs(win, "Select Gimble session folders (Ctrl or Shift to pick several), or the folder that holds them")
    if not picked:
        return
    sessions, not_recordings, expanded = find_sessions(picked)
    if not sessions:
        qtk.error(win, "Not a Gimble session", "No session in that folder (needs index.csv + images/). Pick a folder like 20260930_095437.")
        return
    if expanded and not qtk.yesno(win, "Import all sessions?", f"Found {len(sessions)} session(s) in the folder. Import all of them?"):
        return
    stride = qtk.ask_int(win, "Sample interval", "Import every Nth sample (recordings are ~3 per second, so\n"
                         "neighbouring samples are often near-duplicates; 1 = all):", 1, 1)
    if not stride:
        return
    if win._bg_job:
        qtk.info(win, "Busy", "Wait for the current import to finish first.")
        return
    win._bg_job = True
    win.set_progress("Importing samples: 0")

    def worker():
        added = skipped = 0
        missing, no_depth = [], []
        try:
            for sess in sessions:
                r = win.project.import_gimble_session(sess, stride=stride, copy_lidar=True,
                                                      progress_cb=lambda d, t: win.post(lambda: win.set_progress(f"Importing samples: {d}/{t}")))
                added += len(r['new_ids'])
                skipped += r['skipped_existing']
                missing += r['missing']
                no_depth += r['no_depth']
        except Exception as e:  # noqa: BLE001
            err = str(e)

            def failed():
                qtk.error(win, "Import failed", err)
                win.set_progress("")
                win._bg_job = False
            win.post(failed)
            return

        def done():
            win.set_progress("")
            win._bg_job = False
            win._refresh_image_list()
            if win._sessions_refresh:
                win._sessions_refresh()
            win._update_status()
            lines = [f"Added {added} new sample(s) from {len(sessions)} session(s)."]
            if not_recordings:
                lines.append(skipped_text(not_recordings))
            if skipped:
                lines.append(f"{skipped} were already in the project and were left alone.")
            if no_depth:
                lines.append(f"{len(no_depth)} sample(s) came in without usable depth data.")
            if missing:
                lines.append(f"{len(missing)} sample(s) listed in index.csv had no image file.")
            qtk.info(win, "Import complete", "\n".join(lines))
        win.post(done)
    threading.Thread(target=worker, daemon=True).start()


def register(ext):
    ext.add_menu_item("annotator.file", "Import Gimble Session...", import_gimble_session)
