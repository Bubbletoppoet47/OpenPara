"""
updater.py - checks GitHub for a newer OpenPara and installs it.

A release on GitHub carries  OpenPara-app-<version>.zip  (the program files, a few MB; it has runtime.json inside) and the full installer
OpenPara-Setup-<version>.exe.  An installed copy (folder with  python\\  and  app\\ ) replaces its app folder from the zip; when the zip needs
another bundled runtime (version.RUNTIME) the full installer is needed instead.  No GitHub account is needed while the repository is public;
while it is private, the environment variable OPARA_GITHUB_TOKEN (a read token) is used.
The functions here have no Qt in them (tested with a local fake server); gpd_app.py shows the dialogs.
"""
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
import zipfile

import channel
import netsafe
import paths
import version

REPO = "Bubbletoppoet47/OpenPara"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
API_DEV_LIST = f"https://api.github.com/repos/{REPO}/releases?per_page=30"      # the playground channel: the newest "dev-<version>" pre-release
RELEASES_PAGE = f"https://github.com/{REPO}/releases"


def feed_url():
    return API_DEV_LIST if channel.is_playground() else API_LATEST


def parse_version(text):
    """'v1.2.3' -> (1, 2, 3); anything that is not a number counts as 0."""
    nums = re.findall(r"\d+", str(text).split("-")[0])
    return tuple(int(n) for n in nums[:4]) or (0,)


def is_newer(latest, current=None):
    return parse_version(latest) > parse_version(current or version.__version__)


def token():
    return os.environ.get("OPARA_GITHUB_TOKEN") or None


def _request(url, accept=None, tok=None):
    h = {"User-Agent": "OpenPara-updater"}
    if accept:
        h["Accept"] = accept
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return urllib.request.Request(url, headers=h)


class _NoAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """GitHub redirects asset downloads to another host; that host must not get our token."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        r = super().redirect_request(req, fp, code, msg, headers, newurl)
        if r is not None:
            r.headers.pop("Authorization", None)
            r.unredirected_hdrs.pop("Authorization", None)
        return r


def _open(req, timeout):
    return netsafe.build_opener(_NoAuthOnRedirect).open(req, timeout=timeout)       # netsafe: Windows' certificate list plus the bundled one


def _vkey(v):
    return tuple(int(p) if p.isdigit() else 0 for p in str(v).replace("-", ".").split("."))


last_error = ""            # why the last fetch_latest() gave nothing, in plain words ("" when it worked or when there is simply no release); the update window shows it
last_error_short = ""      # the same without the technical text in brackets (for the status bar)


def _failed(ex):
    global last_error, last_error_short
    last_error, last_error_short = netsafe.explain(ex), netsafe.explain(ex, detail=False)


def fetch_latest(url=None, tok=None, timeout=8, cache=None):
    """The newest release as {'version','notes','page','app':asset|None,'setup':asset|None}, or None when there is none / no network.

    cache: a dict kept by the caller ({"etag", "rel"}).  With it the request is a conditional one: when nothing changed GitHub answers 304 (and does not
    count it against the rate limit), and the release from the last answer is returned."""
    global last_error, last_error_short
    last_error = last_error_short = ""
    tok = tok or token()
    req = _request(url or feed_url(), "application/vnd.github+json", tok)
    if cache is not None and cache.get("etag") and cache.get("rel") is not None:
        req.add_header("If-None-Match", cache["etag"])
    etag = None
    try:
        with _open(req, timeout) as r:
            etag = r.headers.get("ETag")
            rel = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as ex:
        if ex.code == 304 and cache is not None and cache.get("rel") is not None:
            return cache["rel"]
        _failed(ex)
        return None
    except (urllib.error.URLError, OSError) as ex:
        _failed(ex)
        return None
    except ValueError:
        last_error = last_error_short = "GitHub's answer could not be read."
        return None
    if isinstance(rel, list):                       # the playground feed is a list of releases, newest first: take the newest dev build
        devs = [x for x in rel if isinstance(x, dict) and not x.get("draft") and str(x.get("tag_name", "")).startswith(channel.DEV_PREFIX)]
        # GitHub does not list the releases in version order (0.8.5.9 came before 0.8.5.12), so the newest is found by its version number
        rel = max(devs, key=lambda x: _vkey(channel.version_of_tag(x["tag_name"])), default=None)
    if not isinstance(rel, dict) or not rel.get("tag_name") or rel.get("draft"):
        return None
    out = {"version": channel.version_of_tag(rel["tag_name"]), "notes": rel.get("body") or "", "page": rel.get("html_url") or RELEASES_PAGE,
           "app": None, "setup": None}
    for a in rel.get("assets", []):
        n = a.get("name", "")
        pre = channel.asset_prefix()
        if n.startswith(pre + "app-") and n.endswith(".zip"):
            out["app"] = a
        elif n.startswith(pre + "Setup-") and n.endswith(".exe"):
            out["setup"] = a
    if cache is not None and etag:
        cache["etag"], cache["rel"] = etag, out
    return out


def download(asset, dest, tok=None, progress=None, timeout=30):
    """Saves a release asset; progress(done_bytes, total_bytes) may return False to cancel."""
    tok = tok or token()
    url = asset["url"] if tok else asset["browser_download_url"]
    req = _request(url, "application/octet-stream", tok)
    done = 0
    with _open(req, timeout) as r, open(dest, "wb") as fh:
        total = int(r.headers.get("Content-Length") or asset.get("size") or 0)
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if progress and progress(done, total) is False:
                raise InterruptedError("cancelled")
    return dest


def installed_layout():
    """(root, app_dir) when this copy was installed by the installer (root has python\\ and app\\), else None."""
    app_dir = paths.CODE_DIR
    root = os.path.dirname(app_dir)
    if os.path.basename(app_dir).lower() == "app" and os.path.isdir(os.path.join(root, "python")):
        return root, app_dir
    return None


def zip_info(zip_path):
    """{'runtime': int, 'version': str} from the runtime.json inside an app zip (raises ValueError for a zip that is not an app zip)."""
    try:
        with zipfile.ZipFile(zip_path) as z:
            names = z.namelist()
            if "gpd_app.py" not in names or "version.py" not in names or "runtime.json" not in names:
                raise ValueError("this is not an OpenPara program zip")
            if z.testzip() is not None:
                raise ValueError("the download is damaged")
            return json.loads(z.read("runtime.json").decode("utf-8"))
    except zipfile.BadZipFile as ex:
        raise ValueError(f"the download is damaged ({ex})")


def install_app_zip(zip_path, app_dir):
    """Replaces the files in app_dir with the zip's.  The old folder is kept as app.old until the next update; a failure puts it back."""
    info = zip_info(zip_path)
    if int(info.get("runtime", 0)) != int(version.RUNTIME):
        raise RuntimeError("runtime changed")
    new, old = app_dir + ".new", app_dir + ".old"
    for d in (new,):
        if os.path.exists(d):
            shutil.rmtree(d)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(new)
    if os.path.exists(old):
        shutil.rmtree(old, ignore_errors=True)
    try:
        os.replace(app_dir, old)
    except OSError:                                      # Windows refuses to rename a folder that is some program's current folder:
        shutil.copytree(new, app_dir, dirs_exist_ok=True)  # then the files are replaced one by one (.py files are not locked)
        shutil.rmtree(new, ignore_errors=True)
        return None
    try:
        os.replace(new, app_dir)
    except OSError:
        os.replace(old, app_dir)
        raise
    return old


def restart_command():
    """argv that starts the program again the way it was started."""
    return [sys.executable] + sys.argv


# ---------------------------------------------------------------------------------------------------- the OpenPara Updater (updater_tool\\)
TOOL_NAME = "updater_tool"
TOOL_SCRIPT = "openpara_updater.py"


def tool_script():
    """Path of the OpenPara Updater's start script (<install folder>\\updater_tool\\openpara_updater.py), or None: a copy that runs from source, or an install
    from before the updater existed (that one keeps updating inside the program, see update_ui)."""
    lay = installed_layout()
    if lay is None:
        return None
    p = os.path.join(lay[0], TOOL_NAME, TOOL_SCRIPT)
    return p if os.path.isfile(p) else None


def tool_command(*args):
    """argv that starts the updater with the program's own Python (None when there is no updater)."""
    s = tool_script()
    return None if s is None else [sys.executable, s, *args]


def seed_tool():
    """An install that has no updater yet (it was updated inside the program from a build without it) gets it from the program folder, which carries
    app\\updater_tool\\.  The installer puts the same folder in place and adds the Start menu entry.  -> True when the folder was put in place."""
    lay = installed_layout()
    if lay is None:
        return False
    src, dst = os.path.join(lay[1], TOOL_NAME), os.path.join(lay[0], TOOL_NAME)
    if os.path.isfile(os.path.join(dst, TOOL_SCRIPT)) or not os.path.isfile(os.path.join(src, TOOL_SCRIPT)):
        return False
    new = dst + ".new"
    try:
        shutil.rmtree(new, ignore_errors=True)
        shutil.copytree(src, new, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.rmtree(dst, ignore_errors=True)
        os.replace(new, dst)
        return True
    except OSError:
        shutil.rmtree(new, ignore_errors=True)
        return False
