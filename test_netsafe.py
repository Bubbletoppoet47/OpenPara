"""test_netsafe.py - downloads that work on a Windows that does not have every certificate authority yet (netsafe.py), and say plainly why they fail.

A local HTTPS server with a chain of three certificates (root -> intermediate -> leaf, the server sends leaf + intermediate) stands in for GitHub:
  * Python's own default list does not know the root: the exact error of a freshly wiped Windows ("unable to get local issuer certificate")
  * with the root in the bundled list (netsafe.bundle_path), or in the file named by OPARA_CA_BUNDLE, the download works
  * an unrelated list still fails, and so does the wrong host name: the check is never switched off
  * after netsafe.install() a plain urllib.request.urlopen works too (an add-on's own download)
  * what the update check, the add-on download and the OpenPara Updater say for each kind of failure, and that the Updater's own small copy agrees with netsafe
Needs the 'cryptography' package for the made-up certificates and says so (and passes nothing) without it.
"""
import faulthandler; faulthandler.dump_traceback_later(120, exit=True)
import datetime
import http.server
import json
import os
import socket
import ssl
import sys
import tempfile
import threading
import urllib.error
import urllib.request

try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
except ImportError:
    print("test_netsafe: the 'cryptography' package is not installed here, so the made-up certificates cannot be built: nothing was checked")
    sys.exit(0)

tmp = tempfile.mkdtemp()
os.environ["OPARA_USER_DIR"] = os.path.join(tmp, "user")
for k in ("NO_PROXY", "no_proxy"):
    os.environ[k] = "*"                                   # the server is on this machine: no proxy in between
for k in ("OPARA_CA_BUNDLE", "OPARA_GITHUB_TOKEN"):
    os.environ.pop(k, None)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "updater_tool"))
import addons
import netsafe
import ou_core
import updater

# ---------------------------------------------------------------------------------------------------- the made-up certificates
def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _cert(subject, issuer_cert, issuer_key, key, ca, san=None):
    now = datetime.datetime.now(datetime.timezone.utc)
    issuer_name = issuer_cert.subject if issuer_cert is not None else _name(subject)
    b = (x509.CertificateBuilder().subject_name(_name(subject)).issuer_name(issuer_name).public_key(key.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
         .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key((issuer_cert.public_key() if issuer_cert is not None else key.public_key())), critical=False)
         .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False, data_encipherment=False, key_agreement=False,
                                      key_cert_sign=ca, crl_sign=ca, encipher_only=False, decipher_only=False), critical=True))
    if san:
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(san)]), critical=False)
        b = b.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
    return b.sign(issuer_key if issuer_key is not None else key, hashes.SHA256())


def _pem(cert):
    return cert.public_bytes(serialization.Encoding.PEM)


k_root, k_mid, k_leaf = (ec.generate_private_key(ec.SECP256R1()) for _ in range(3))
root = _cert("Test Root CA", None, None, k_root, True)
mid = _cert("Test Intermediate CA", root, k_root, k_mid, True)
leaf = _cert("localhost", mid, k_mid, k_leaf, False, san="localhost")
ROOT_PEM = os.path.join(tmp, "root.pem")
CHAIN_PEM = os.path.join(tmp, "chain.pem")
KEY_PEM = os.path.join(tmp, "key.pem")
open(ROOT_PEM, "wb").write(_pem(root))
open(CHAIN_PEM, "wb").write(_pem(leaf) + _pem(mid))                 # the server sends the leaf and the intermediate, never the root (as GitHub does)
open(KEY_PEM, "wb").write(k_leaf.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
JUNK_PEM = os.path.join(tmp, "junk.pem")
open(JUNK_PEM, "w").write("this is not a certificate list\n")

# ---------------------------------------------------------------------------------------------------- the server
RELEASE = {"tag_name": "v9.9.9", "body": "notes", "html_url": "https://example.invalid/r", "assets": []}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        code, body = 200, b"the file"
        if self.path.startswith("/release"):
            body = json.dumps(RELEASE).encode()
        elif self.path.startswith("/limit"):
            code, body = 403, b"{}"
        elif self.path.startswith("/missing"):
            code, body = 404, b"{}"
        elif self.path.startswith("/garbage"):
            body = b"{not json"
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Srv(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *a):
        pass


sctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
sctx.load_cert_chain(CHAIN_PEM, KEY_PEM)
httpd = Srv(("127.0.0.1", 0), H)
httpd.socket = sctx.wrap_socket(httpd.socket, server_side=True)
PORT = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
URL = f"https://localhost:{PORT}"
IP_URL = f"https://127.0.0.1:{PORT}"
CLOSED = socket.socket(); CLOSED.bind(("127.0.0.1", 0)); CLOSED_PORT = CLOSED.getsockname()[1]; CLOSED.close()      # a port nobody listens on
CLOSED_URL = f"https://localhost:{CLOSED_PORT}"

REAL_BUNDLE = netsafe.bundle_path
assert REAL_BUNDLE() and os.path.isfile(REAL_BUNDLE()), "certifi's list should be there (it is in the program's requirements)"


def trust(path):
    """netsafe's bundled list is `path` from now on (None: no bundled list)."""
    netsafe.bundle_path = (lambda: path)
    netsafe.reset()
    ou_core._bundle_path = (lambda: path)
    ou_core._CTX = None


def get(url, opener=None):
    req = urllib.request.Request(url, headers={"User-Agent": "test"})
    with netsafe.urlopen(req, timeout=10) as r:
        return r.read()


def fails_with(fn, *needles):
    try:
        fn()
    except Exception as ex:                                         # noqa: BLE001
        text = str(ex)
        assert all(n in text for n in needles), f"{needles} not in: {text}"
        return ex
    raise AssertionError("it should have failed")


# ---------------------------------------------------------------------------------------------------- (A) the failure of a freshly wiped Windows
trust(None)                                                         # only Python's default list, as on the PC that failed
ex = fails_with(lambda: get(URL + "/x"), "unable to get local issuer certificate")
assert netsafe.classify(ex) == "certificate"
fails_with(lambda: urllib.request.urlopen(URL + "/x", timeout=10), "unable to get local issuer certificate")     # and plain urllib, before install()
print("OK  (A) the default list alone fails with 'unable to get local issuer certificate'")

# ---------------------------------------------------------------------------------------------------- (B) the bundled list makes it work, checking stays on
trust(ROOT_PEM)
assert get(URL + "/x") == b"the file"
ctx = netsafe.context()
assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname is True
print("OK  (B) with the authority in the bundled list the download works; verification is on (CERT_REQUIRED, host name checked)")

# ---------------------------------------------------------------------------------------------------- (C) an unrelated list does not help, (D) the wrong host name fails
trust(REAL_BUNDLE())                                                # certifi's real list: does not know the made-up root
fails_with(lambda: get(URL + "/x"), "CERTIFICATE_VERIFY_FAILED")
trust(ROOT_PEM)
ex = fails_with(lambda: get(IP_URL + "/x"), "CERTIFICATE_VERIFY_FAILED")          # the certificate is for "localhost", not for 127.0.0.1
assert netsafe.classify(ex) == "certificate"
print("OK  (C, D) an unrelated list still fails and so does a certificate made for another address: nothing is switched off")

# ---------------------------------------------------------------------------------------------------- (E) OPARA_CA_BUNDLE
trust(None)
os.environ["OPARA_CA_BUNDLE"] = ROOT_PEM
netsafe.reset()
assert get(URL + "/x") == b"the file"
os.environ["OPARA_CA_BUNDLE"] = JUNK_PEM                            # an unreadable list is skipped, the others still count
trust(ROOT_PEM)
assert get(URL + "/x") == b"the file"
del os.environ["OPARA_CA_BUNDLE"]
trust(None)
fails_with(lambda: get(URL + "/x"), "CERTIFICATE_VERIFY_FAILED")
print("OK  (E) OPARA_CA_BUNDLE adds a certificate file; a file that cannot be read is skipped")

# ---------------------------------------------------------------------------------------------------- (F) install(): plain urllib (an add-on's own download) works too
trust(ROOT_PEM)
saved = ssl._create_default_https_context
try:
    netsafe.install()
    with urllib.request.urlopen(URL + "/x", timeout=10) as r:
        assert r.read() == b"the file"
finally:
    ssl._create_default_https_context = saved
    urllib.request._opener = None                                   # (urllib's shared opener keeps the context it was built with)
fails_with(lambda: urllib.request.urlopen(URL + "/x", timeout=10), "CERTIFICATE_VERIFY_FAILED")      # restored: the default list alone fails again
print("OK  (F) after netsafe.install() a plain urllib.request.urlopen works too")

# ---------------------------------------------------------------------------------------------------- (G) classify and explain
SSL_TEXT = "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate (_ssl.c:1000)"
SAMPLES = {
    "certificate": urllib.error.URLError(ssl.SSLCertVerificationError(1, SSL_TEXT)),
    "expired": urllib.error.URLError(ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: certificate has expired (_ssl.c:1000)")),
    "rate_limit": urllib.error.HTTPError("u", 403, "Forbidden", {}, None),
    "rate_limit429": urllib.error.HTTPError("u", 429, "Too Many", {}, None),
    "not_found": urllib.error.HTTPError("u", 404, "Not Found", {}, None),
    "other500": urllib.error.HTTPError("u", 500, "Server", {}, None),
    "offline": urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed")),
    "timeout": urllib.error.URLError(socket.timeout("timed out")),
    "refused": urllib.error.URLError(ConnectionRefusedError(10061, "refused")),
    "other": ValueError("something else"),
}
want = {"certificate": "certificate", "expired": "certificate", "rate_limit": "rate_limit", "rate_limit429": "rate_limit", "not_found": "not_found", "other500": "other",
        "offline": "offline", "timeout": "timeout", "refused": "refused", "other": "other"}
for k, ex in SAMPLES.items():
    assert netsafe.classify(ex) == want[k], (k, netsafe.classify(ex))
e = netsafe.explain(SAMPLES["certificate"])
assert "does not trust GitHub's security certificate" in e and "Windows Update" in e and "unable to get local issuer certificate" in e and "internet connection" not in e, e
e = netsafe.explain(SAMPLES["certificate"], detail=False)
assert "does not trust" in e and "unable to get local issuer" not in e, e
e = netsafe.explain(SAMPLES["expired"])
assert "date and time" in e and "expired" in e, e
assert "limiting" in netsafe.explain(SAMPLES["rate_limit"]) and "limiting" in netsafe.explain(SAMPLES["rate_limit429"])
assert "OPARA_GITHUB_TOKEN" in netsafe.explain(SAMPLES["not_found"])
assert "no internet connection" in netsafe.explain(SAMPLES["offline"]).lower()
assert "did not answer" in netsafe.explain(SAMPLES["timeout"]) and "refused" in netsafe.explain(SAMPLES["refused"])
assert netsafe.explain(SAMPLES["other"]) == "something else" and netsafe.explain(SAMPLES["other500"]) == "HTTP 500"
print("OK  (G) every kind of failure is told apart and explained in plain words (a certificate problem does not say 'no internet')")

# ---------------------------------------------------------------------------------------------------- (H) the add-on download
trust(REAL_BUNDLE())
dest = os.path.join(tmp, "dl.bin")
ex = fails_with(lambda: addons._download(URL + "/x", dest, None, "The add-on list"), "Could not download the add-on list", "does not trust GitHub's security certificate")
assert "needs an internet connection" not in str(ex) and isinstance(ex, addons.AddonError), str(ex)
ex = fails_with(lambda: addons._download(CLOSED_URL + "/x", dest, None, "The add-on list"), "Could not download the add-on list", "needs an internet connection")
trust(ROOT_PEM)
addons._download(URL + "/x", dest, None, "The add-on list")
assert open(dest, "rb").read() == b"the file"
print("OK  (H) the add-on download works where the authority is trusted; says 'does not trust' for a certificate and 'needs an internet connection' for a dead network")

# ---------------------------------------------------------------------------------------------------- (I) the update check
trust(REAL_BUNDLE())
assert updater.fetch_latest(URL + "/release") is None
assert "does not trust GitHub's security certificate" in updater.last_error and "unable to get local issuer" in updater.last_error
assert "does not trust" in updater.last_error_short and "unable to get local issuer" not in updater.last_error_short
trust(ROOT_PEM)
rel = updater.fetch_latest(URL + "/release")
assert rel and rel["version"] == "9.9.9" and updater.last_error == "" and updater.last_error_short == "", (rel, updater.last_error)
assert updater.fetch_latest(URL + "/limit") is None and "limiting" in updater.last_error
assert updater.fetch_latest(URL + "/missing") is None and "OPARA_GITHUB_TOKEN" in updater.last_error
assert updater.fetch_latest(URL + "/garbage") is None and "could not be read" in updater.last_error
assert updater.fetch_latest(CLOSED_URL + "/release") is None and "refused" in updater.last_error
assert updater.fetch_latest(URL + "/release") and updater.last_error == ""                     # cleared by the next success
print("OK  (I) the update check keeps the reason (certificate, rate limit, 404, unreadable answer, refused) and clears it on success")

# ---------------------------------------------------------------------------------------------------- (J) the Updater's own copy agrees
for k, ex in SAMPLES.items():
    assert ou_core.classify(ex) == netsafe.classify(ex), k
    assert ou_core.explain(ex) == netsafe.explain(ex), k
    assert ou_core.explain(ex, detail=False) == netsafe.explain(ex, detail=False), k
trust(ROOT_PEM)
with ou_core._open(ou_core._request(URL + "/x"), 10) as r:
    assert r.read() == b"the file"
trust(REAL_BUNDLE())
fails_with(lambda: ou_core._open(ou_core._request(URL + "/x"), 10).read(), "CERTIFICATE_VERIFY_FAILED")
ou_core.API = URL + "/release"
ex = fails_with(lambda: ou_core.list_builds(None), "Could not reach GitHub", "does not trust GitHub's security certificate")
assert isinstance(ex, ou_core.UpdaterError) and "Check the internet connection" not in str(ex), str(ex)
ou_core.API = CLOSED_URL + "/release"
fails_with(lambda: ou_core.list_builds(None), "Could not reach GitHub", "Check the internet connection")
print("OK  (J) the OpenPara Updater's small copy classifies, explains and trusts exactly like netsafe, and says the same plain things")

# ---------------------------------------------------------------------------------------------------- (K) the real bundled list is found and loads
trust(None)
netsafe.bundle_path = REAL_BUNDLE
netsafe.reset()
assert netsafe.bundle_path() and netsafe.context().cert_store_stats()["x509_ca"] > 100, netsafe.context().cert_store_stats()
print("OK  (K) the bundled list (certifi) is found and adds its authorities")

httpd.shutdown()
print("test_netsafe OK")
