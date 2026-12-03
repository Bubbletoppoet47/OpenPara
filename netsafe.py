"""
netsafe.py - downloads that check the other side's certificate, also on a Windows that does not have every certificate yet.

Why it exists: Python on Windows trusts the certificate authorities that Windows has loaded at that moment.  A PC that was just set up (or wiped) may not have the one
that github.com needs yet - Windows adds it when a browser asks for it - so every download failed with "unable to get local issuer certificate" although the browser
worked.  OpenPara's Python ships its own list (certifi).  This module trusts Windows' list AND that list together: where either one knows the authority, the
download works.

Checking stays fully on: the certificate must be valid, signed by a trusted authority and made for the address that was asked for.  Nothing is ever switched off.
Only the number of authorities that are trusted grows (the ones Firefox trusts).  A school or work network that inspects secure traffic with its own certificate keeps
working through Windows' list; its certificate file can also be named in the OPARA_CA_BUNDLE setting.

No Qt here, so it is testable.  The OpenPara Updater tool carries its own small copy of context() and explain() (it must work when the program is broken);
test_netsafe.py checks that the two copies give the same answers.
"""
import os
import socket
import ssl
import urllib.error
import urllib.request

_CTX = None


def bundle_path():
    """The file with the bundled list of trusted authorities (certifi's, or the copy that pip carries), or None."""
    for name in ("certifi", "pip._vendor.certifi"):
        try:
            p = __import__(name, fromlist=["where"]).where()
            if p and os.path.isfile(p):
                return p
        except Exception:
            continue
    return None


def make_context():
    """A verifying SSL context: the system's authorities (on Windows: what Windows has loaded) plus the bundled list plus OPARA_CA_BUNDLE when it is set."""
    ctx = ssl.create_default_context()
    for path in (bundle_path(), os.environ.get("OPARA_CA_BUNDLE")):
        if path:
            try:
                ctx.load_verify_locations(cafile=path)
            except (ssl.SSLError, OSError):
                pass                                              # an unreadable list is skipped; the others still count
    return ctx


def context():
    global _CTX
    if _CTX is None:
        _CTX = make_context()
    return _CTX


def reset():
    """Forget the cached context (a test, or OPARA_CA_BUNDLE that changed)."""
    global _CTX
    _CTX = None


def urlopen(req, timeout=30):
    return urllib.request.urlopen(req, timeout=timeout, context=context())


def build_opener(*handlers):
    """urllib's build_opener whose https handler uses context()."""
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=context()), *handlers)


def install():
    """Makes every urllib / http.client download of this process (also an add-on's own) use context() when it names no context itself.
    (Newer Pythons build the context when urllib's shared opener is first used, so that opener is dropped and made again with the new default.)"""
    ssl._create_default_https_context = context
    urllib.request._opener = None


def classify(ex):
    """What kind of failure this is: 'certificate', 'rate_limit', 'not_found', 'offline', 'timeout', 'refused' or 'other'."""
    e = getattr(ex, "reason", None)
    if not isinstance(e, BaseException):
        e = ex
    text = str(e)
    if isinstance(ex, urllib.error.HTTPError):
        if ex.code in (403, 429):
            return "rate_limit"
        if ex.code == 404:
            return "not_found"
        return "other"
    if isinstance(e, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in text:
        return "certificate"
    if isinstance(e, socket.gaierror) or any(s in text for s in ("getaddrinfo", "Name or service not known", "Temporary failure in name resolution", "Name resolution")):
        return "offline"
    if isinstance(e, (socket.timeout, TimeoutError)) or "timed out" in text:
        return "timeout"
    if isinstance(e, ConnectionError):
        return "refused"
    return "other"


def explain(ex, detail=True):
    """One plain sentence about why a network call failed and what to do, from its exception; the technical text follows in brackets when detail is True."""
    kind = classify(ex)
    e = getattr(ex, "reason", None)
    if not isinstance(e, BaseException):
        e = ex
    raw = str(e) if not isinstance(ex, urllib.error.HTTPError) else f"HTTP {ex.code}"
    if kind == "certificate":
        if "expired" in raw or "not yet valid" in raw:
            s = "The security certificate looks expired or not valid yet. Check that this PC's date and time are right."
        else:
            s = ("This PC does not trust GitHub's security certificate. On a PC that was set up recently Windows may not have every certificate yet "
                 "(run Windows Update and try again); a network or program that inspects secure traffic can cause it too.")
    elif kind == "rate_limit":
        s = "GitHub is limiting the requests from this network (it allows only a few an hour without a sign-in). Try again later or from another network."
    elif kind == "not_found":
        s = "GitHub could not find it (404). If the project is private, an access token is needed (the OPARA_GITHUB_TOKEN setting)."
    elif kind == "offline":
        s = "There is no internet connection (the address of GitHub could not be looked up)."
    elif kind == "timeout":
        s = "GitHub did not answer in time."
    elif kind == "refused":
        s = "The connection was refused or interrupted."
    else:
        return raw or type(e).__name__
    return f"{s} ({raw[:200]})" if detail and raw else s
