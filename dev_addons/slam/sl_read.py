"""sl_read.py - opens a raw LiDAR recording of the Gimble rig for the scan map (no Qt).

The reading itself is the Annotator add-on's  bf_session.Recording  (it reads udp.bin: every LiDAR and IMU packet with its time, and puts the L2's clock and the Pi's clock
in line); this file only finds that code and says in plain words when it cannot be had.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))


class NeedsAnnotator(RuntimeError):
    pass


def annotator_app():
    """The Annotator add-on's  app  folder (where bf_session.py is), or None.  Looked for where an installed add-on lives, beside this folder, and in the source tree."""
    found = []
    try:
        import addons
        found.append(os.path.join(addons.installed_path("annotator"), "app"))
    except Exception:                                    # noqa: BLE001
        pass
    found.append(os.path.join(os.path.dirname(HERE), "annotator", "app"))
    found.append(os.path.join(ROOT, "addons_src", "annotator", "app"))
    for d in found:
        if os.path.isfile(os.path.join(d, "bf_session.py")):
            return d
    return None


def session_module():
    """The module that reads recordings (bf_session); raises NeedsAnnotator when the Annotator add-on is not there."""
    d = annotator_app()
    if d is None:
        raise NeedsAnnotator("The scan map reads the recordings with the Annotator add-on's code, and that add-on is not installed.")
    if d not in sys.path:
        sys.path.insert(0, d)
    import bf_session
    return bf_session


def looks_like_recording(folder):
    """True when `folder` holds what a raw recording holds (its meta.json and its udp.bin of LiDAR packets)."""
    return bool(folder) and os.path.isdir(folder) and os.path.isfile(os.path.join(folder, "meta.json")) and os.path.isfile(os.path.join(folder, "udp.bin"))


def open_recording(folder, progress=None):
    """The recording in `folder` (a bf_session.Recording).  Raises NeedsAnnotator, or ValueError saying in words what is wrong with the folder."""
    if not looks_like_recording(folder):
        raise ValueError("This folder is not a raw recording: it needs a meta.json and a udp.bin (the recordings of Record raw data are in rd_dataset on the Gimble's drive).")
    bs = session_module()
    try:
        return bs.Recording.load(folder, progress=progress)
    except (KeyError, OSError) as e:
        raise ValueError(f"The recording could not be read ({type(e).__name__}: {e}).") from e
