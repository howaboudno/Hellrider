"""app/net.py against a server whose signer Windows only knows by an expired certificate."""

import http.server
import os
import shutil
import ssl
import subprocess
import sys
import threading
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_hue import _openssl, signer  # noqa: E402

from app import net  # noqa: E402

CONF = """[ca]
default_ca = d
[d]
database = index.txt
new_certs_dir = .
serial = serial
default_md = sha256
policy = p
x509_extensions = e
unique_subject = no
[p]
organizationName = optional
commonName = supplied
[e]
basicConstraints = critical,CA:true
keyUsage = critical,keyCertSign
subjectKeyIdentifier = hash
"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """-> address, the signer's good certificate, its expired one, and one of somebody else"""
    d = tmp_path_factory.mktemp("tls")
    key = d / "root.key"
    # one signer, name and key, in two certificates: one that lasts, one that ran out in 2021
    (d / "ca.cnf").write_text(CONF)
    (d / "index.txt").write_text("")
    (d / "serial").write_text("02\n")
    _openssl("req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-subj", "/O=pretend/CN=root", "-keyout", key, "-out", d / "root.csr")
    for name, end in (("good", "20490101000000Z"), ("old", "20210101000000Z")):
        subprocess.run([shutil.which("openssl"), "ca", "-batch", "-selfsign", "-config", "ca.cnf", "-keyfile", "root.key", "-in", "root.csr", "-out", f"{name}.pem",
                        "-notext", "-startdate", "20200101000000Z", "-enddate", end], cwd=d, check=True, capture_output=True, timeout=60)
    good = d / "good.pem"
    (d / "ext").write_text("subjectAltName=DNS:localhost\nauthorityKeyIdentifier=keyid\n")
    _openssl("req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-subj", "/CN=localhost", "-keyout", d / "s.key", "-out", d / "s.csr")
    _openssl("x509", "-req", "-in", d / "s.csr", "-CA", good, "-CAkey", key, "-set_serial", 9, "-days", 30, "-extfile", d / "ext", "-out", d / "s.pem")

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(404 if self.path == "/gone" else 200)
            self.end_headers()
            self.wfile.write(b"hello")

        def log_message(self, *a):
            pass

    class Quiet(http.server.ThreadingHTTPServer):
        def handle_error(self, *a):                  # a refused handshake is what is tested
            pass
    s = Quiet(("127.0.0.1", 0), H)
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.load_cert_chain(d / "s.pem", d / "s.key")
    s.socket = c.wrap_socket(s.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"https://localhost:{s.server_port}/", good, d / "old.pem", signer(d, "somebody")[0]
    s.shutdown()


@pytest.fixture
def trust(monkeypatch):
    """What Hellrider's own list and Windows' hold."""
    def go(ours, windows):
        monkeypatch.setenv("no_proxy", "localhost")
        monkeypatch.setattr(net, "_ours", lambda: ssl.create_default_context(cafile=str(ours)))
        real = ssl.create_default_context
        monkeypatch.setattr(net.ssl, "create_default_context", lambda **k: real(**k) if k else real(cafile=str(windows)))
    return go


def test_an_expired_certificate_in_windows_is_not_in_the_way(site, trust):
    url, good, old, _ = site
    trust(old, old)                                  # what happened: only the expired one was looked at
    with pytest.raises(urllib.error.URLError, match="expired") as e:
        net.urlopen(url, 5)
    assert net.unverified(e.value)
    trust(good, old)
    assert net.urlopen(url, 5).read() == b"hello"


def test_a_signer_only_windows_knows_and_one_nobody_knows(site, trust):
    url, good, _, other = site
    trust(other, good)
    assert net.urlopen(url, 5).read() == b"hello"
    with pytest.raises(urllib.error.HTTPError):
        net.urlopen(url + "gone", 5)
    trust(other, other)
    with pytest.raises(urllib.error.URLError) as e:
        net.urlopen(url, 5)
    assert net.unverified(e.value)


def test_its_own_list_checks_names_and_is_there():
    c = net._ours()
    assert c.check_hostname and c.verify_mode == ssl.CERT_REQUIRED and len(c.get_ca_certs()) > 50


@pytest.mark.skipif(not os.environ.get("GITHUB_ACTIONS"), reason="asks the real GitHub, on its own PC")
def test_the_real_github_passes_by_its_own_list():
    for url in ("https://api.github.com/zen", "https://github.com/howaboudno/hellrider/releases/latest"):
        try:
            net.urllib.request.urlopen(url, timeout=20, context=net._ours()).close()
        except urllib.error.HTTPError:
            pass                                     # too many questions from this PC: the certificate was fine
