"""NAS por WebDAV: só HTTPS e rede local, senha só na memória, retomada por Range."""

from __future__ import annotations

import base64
import http.server
import json
import os
import shutil
import ssl
import subprocess
import threading
from pathlib import Path
from urllib.parse import quote, unquote

import pytest

import app as app_mod
from core import archive_roms, host_library as hl, library_store as ls, progress, webdav
from core.host_library import LibraryError
from tests.conftest import make_nds

OPENSSL = shutil.which("openssl")
needs_tls = pytest.mark.skipif(not OPENSSL, reason="openssl ausente")
SECRET = "s3nh@ çã"


def make_cert(folder: Path) -> tuple[str, str]:
    cert, key = str(folder / "cert.pem"), str(folder / "key.pem")
    subprocess.run(
        [OPENSSL, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj",
         "/CN=localhost", "-keyout", key, "-out", cert],
        check=True, capture_output=True, timeout=60,
    )
    return cert, key


@pytest.fixture(scope="module")
def certs(tmp_path_factory):
    return [make_cert(tmp_path_factory.mktemp(f"tls{n}")) for n in range(2)]


class Nas:
    def __init__(self, root: Path, cert) -> None:
        self.root, self.log, self.cut, self.ranges = root, [], None, True
        self.reply = None
        nas = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _ok(self):
                nas.log.append((self.command, unquote(self.path), self.headers.get("Range")))
                if nas.reply:
                    code, headers, body = nas.reply
                    self.send_response(code)
                    for k, v in headers.items():
                        self.send_header(k, v)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return False
                want = "Basic " + base64.b64encode(f"ana:{SECRET}".encode()).decode()
                if self.headers.get("Authorization") != want:
                    self.send_error(401)
                    return False
                return True

            def _path(self):
                return nas.root / unquote(self.path).removeprefix("/dav/").strip("/")

            def do_PROPFIND(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                if not self._ok():
                    return
                p = self._path()
                if not p.exists():
                    self.send_error(404)
                    return
                rows = [p, *(sorted(p.iterdir()) if p.is_dir() and self.headers["Depth"] == "1" else [])]
                xml = '<?xml version="1.0"?><D:multistatus xmlns:D="DAV:">'
                for r in rows:
                    rel = "" if r == nas.root else r.relative_to(nas.root).as_posix()
                    st = r.stat()
                    kind = "<D:collection/>" if r.is_dir() else ""
                    size = "" if r.is_dir() else f"<D:getcontentlength>{st.st_size}</D:getcontentlength>"
                    xml += (
                        f"<D:response><D:href>http://interno:80/dav/{quote(rel)}{'/' if r.is_dir() and rel else ''}</D:href>"
                        f"<D:propstat><D:prop><D:resourcetype>{kind}</D:resourcetype>{size}"
                        f"<D:getetag>&quot;{st.st_mtime_ns:x}&quot;</D:getetag></D:prop>"
                        "<D:status>HTTP/1.1 200 OK</D:status></D:propstat>"
                        "<D:propstat><D:prop><D:x/></D:prop><D:status>HTTP/1.1 404 Not Found</D:status></D:propstat></D:response>"
                    )
                body = (xml + "</D:multistatus>").encode()
                self.send_response(207)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if not self._ok():
                    return
                p = self._path()
                data, etag = p.read_bytes(), f'"{p.stat().st_mtime_ns:x}"'
                start = 0
                rng = self.headers.get("Range")
                if rng and nas.ranges and self.headers.get("If-Range") in (None, etag):
                    start = int(rng.removeprefix("bytes=").rstrip("-"))
                self.send_response(206 if start else 200)
                if start:
                    self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
                self.send_header("Content-Length", str(len(data) - start))
                self.end_headers()
                if nas.cut is not None:
                    self.wfile.write(data[start : start + nas.cut])
                    self.close_connection = True
                    return
                self.wfile.write(data[start:])

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.handle_error = lambda *a: None
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(*cert)
        self.srv.socket = ctx.wrap_socket(self.srv.socket, server_side=True)
        self.port = self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"https://127.0.0.1:{self.port}/dav"

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    for mod in (hl, archive_roms):
        monkeypatch.setattr(mod, "CACHE_DIR", str(cache))
        monkeypatch.setattr(mod, "ensure_cache_dir", lambda: str(cache))
    for name in ("_index", "_batches", "_passwords"):
        monkeypatch.setattr(hl, name, {})
    monkeypatch.setattr(ls, "_active", set())
    monkeypatch.setattr(ls, "BLOCK", 64 * 1024)
    monkeypatch.setattr(ls, "_RETRY_WAIT_SEC", 0)
    progress.end_operation()
    yield cache
    hl.shutdown()


@pytest.fixture
def nas(tmp_path, certs):
    root = tmp_path / "nas"
    (root / "DS" / "Ação & 100%").mkdir(parents=True)
    make_nds(str(root / "DS" / "Kart.nds"), title=b"KART", code=b"AMCE", maker=b"01")
    (root / "DS" / "Kart.sav").write_bytes(b"save")
    (root / "DS" / "Ação & 100%" / "Demo #1.gba").write_bytes(os.urandom(300_000))
    (root / ".lixo").mkdir()
    (root / ".lixo" / "x.nds").write_bytes(b"x")
    n = Nas(root, certs[0])
    yield n
    n.close()


@pytest.fixture
def card(tmp_path, monkeypatch):
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(app_mod, "preflight", lambda *a, **k: (True, "ok", {}))
    sd = tmp_path / "SD"
    (sd / "Games").mkdir(parents=True)
    return sd


def connect(nas, password=SECRET):
    fp = hl.connect_webdav(nas.url, "ana", password)["needs_trust"]
    return hl.connect_webdav(nas.url, "ana", password, fp)["source"]


# --- endereço


@pytest.mark.parametrize(
    "url",
    ["", "http://nas/x", "ftp://nas/x", "https://ana:senha@nas/x", "https://nas/x?a=1", "https://nas/#a",
     "https:///x", "https://nas/a/../b", "https://nas/%2e%2e/b", "https://nas:99999/", "https://n\x00as/",
     "https://nas\\@x/", None],
)
def test_bad_addresses(url):
    with pytest.raises(webdav.WebDavError):
        webdav.parse_url(url)


def test_address_is_normalized():
    assert webdav.parse_url("nas.local:5006/meus jogos") == ("nas.local", 5006, "/meus jogos/")
    assert webdav.parse_url("https://[fd00::1]/a%20b//c/") == ("fd00::1", 443, "/a b/c/")


@pytest.mark.parametrize(
    ("ip", "ok"),
    [("192.168.0.9", True), ("10.1.1.1", True), ("100.100.1.1", True), ("fd00::1", True),
     ("fe80::1%en0", True), ("::ffff:192.168.1.1", True), ("8.8.8.8", False), ("::ffff:8.8.8.8", False),
     ("2606:4700::1", False), ("0.0.0.0", False), ("224.0.0.1", False), ("172.32.0.1", False),
     ("127.0.0.1", True), ("::1", True), ("169.254.1.1", True), ("172.31.0.1", True), ("fc00::1", True),
     # ``is_private`` do Python aceita todos estes.
     ("2002:808:808::1", False), ("2001::1", False), ("64:ff9b:1::808:808", False), ("192.0.2.1", False),
     ("198.18.0.1", False), ("240.0.0.1", False), ("255.255.255.255", False), ("2001:db8::1", False)],
)
def test_only_local_network(ip, ok):
    assert webdav._is_local(ip) is ok


def test_internet_site_is_refused_before_connecting(monkeypatch):
    monkeypatch.setattr(webdav.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    monkeypatch.setattr(webdav.socket, "socket", lambda *a: pytest.fail("não pode conectar"))
    with pytest.raises(webdav.WebDavError, match="Internet"):
        hl.connect_webdav("https://site.example/roms", "", "")


@pytest.mark.parametrize(
    "xml",
    [
        b'<!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>',
        b"<a>",
        b"",
        b"lixo",
        b"<a>" * 100 + b"</a>" * 100,
        b'<?xml version="1.0" encoding="nao-existe"?><a/>',
        b'<?xml version="1.0" encoding="shift_jis"?><a/>',
    ],
)
def test_hostile_xml(xml):
    with pytest.raises(webdav.WebDavError):
        webdav._parse_xml(xml)


def test_server_names_are_safe_on_disk():
    assert hl._safe_name('a:b*?.nds') == "a_b__.nds"
    assert hl._safe_name("CON.nds") == "_CON.nds" and hl._safe_name("..") == "_"


# --- servidor


@needs_tls
def test_password_is_only_sent_after_trust(nas):
    res = hl.connect_webdav(nas.url, "ana", SECRET)
    assert len(res["needs_trust"]) == 64 and nas.log == []
    with pytest.raises(webdav.BadPassword):
        hl.connect_webdav(nas.url, "ana", "errada", res["needs_trust"])
    assert hl.list_sources() == []


@needs_tls
def test_secret_and_address_never_leave(nas):
    source = connect(nas)
    assert source == {"id": source["id"], "label": "dav", "remote": True, "locked": False}
    assert SECRET not in Path(hl._store_path()).read_text(encoding="utf-8")
    assert hl.connect_webdav(nas.url, "ana", SECRET)["source"] == source and len(hl.list_sources()) == 1
    hl._passwords.clear()  # app reaberto
    assert hl.list_sources()[0]["locked"] is True
    with pytest.raises(LibraryError, match="senha"):
        hl.scan_source(source["id"])
    assert hl.unlock_source(source["id"], SECRET)["source"]["locked"] is False
    hl.scan_source(source["id"])


@needs_tls
def test_full_flow_to_card(nas, card, env):
    api = app_mod.Api()
    fp = api.connect_library_webdav(nas.url, "ana", SECRET)["needs_trust"]
    source = api.connect_library_webdav(nas.url, "ana", SECRET, fp)["source"]
    scan = api.scan_library_source(source["id"])
    names = {i["name"]: i for i in scan["items"]}
    assert set(names) == {"Kart.nds", "Demo #1.gba"} and names["Kart.nds"]["saves"] == 1
    assert names["Demo #1.gba"]["folder"] == "DS/Ação & 100%"
    ids = [i["id"] for i in scan["items"]]
    res = api.fetch_library_items(str(card), source["id"], ids, "dspico")
    assert res["success"], res
    assert api.import_dspico_games(str(card), [res["token"]], "", {}, True, False)["success"]
    (gba,) = card.rglob("*.gba")
    assert gba.read_bytes() == (nas.root / "DS/Ação & 100%/Demo #1.gba").read_bytes()
    assert list(card.rglob("*.sav"))
    api.release_library_batch(res["token"])
    seen = json.dumps([scan, res, api.list_library_sources()], ensure_ascii=False)
    for private in (SECRET, "ana", "127.0.0.1", str(nas.port)):
        assert private not in seen
    # Segunda cópia: nada é baixado de novo.
    nas.log.clear()
    api.release_library_batch(api.fetch_library_items(str(card), source["id"], ids, "dspico")["token"])
    assert not [r for r in nas.log if r[0] == "GET"]
    info = api.list_library_sources()["cache"]
    assert info["limit_gb"] == 4 and info["used"] > 300_000
    assert api.clear_library_cache()["cache"]["used"] == 0


@needs_tls
def test_drop_then_resume_and_change(nas, card):
    source = connect(nas)
    items = {i["name"]: i["id"] for i in hl.scan_source(source["id"])["items"]}
    gba = nas.root / "DS/Ação & 100%/Demo #1.gba"

    def fetch():
        return hl.fetch_items(source["id"], [items["Demo #1.gba"]], str(card), "dspico")["token"]

    def gets():
        return [r[2] for r in nas.log if r[0] == "GET"]

    nas.cut = 100  # cada conexão avança menos que um bloco: nunca termina
    with pytest.raises(LibraryError, match="continuar de onde parou"):
        fetch()
    nas.cut, nas.log = 70_000, []
    with pytest.raises(LibraryError):
        fetch()  # quatro conexões de um bloco: 262144 de 300000
    assert gets() == [None, "bytes=65536-", "bytes=131072-", "bytes=196608-"]
    nas.cut, nas.log = None, []
    token = fetch()
    assert gets() == ["bytes=262144-"]
    assert Path(hl.resolve_batch(token)[0]).read_bytes() == gba.read_bytes()
    hl.release_batch(token)
    # Arquivo alterado no NAS: começa do zero.
    gba.write_bytes(os.urandom(300_000))
    nas.log = []
    token = fetch()
    assert gets() == [None]
    assert Path(hl.resolve_batch(token)[0]).read_bytes() == gba.read_bytes()


@needs_tls
def test_changed_certificate_blocks_access(nas, certs):
    source = connect(nas)
    nas.srv.socket.context.load_cert_chain(*certs[1])
    nas.log.clear()
    with pytest.raises(LibraryError, match="certificado do NAS mudou"):
        hl.scan_source(source["id"])
    assert hl.unlock_source(source["id"], SECRET)["changed"] is True and nas.log == []


@needs_tls
@pytest.mark.parametrize(
    ("reply", "text"),
    [
        ((302, {"Location": "https://site.example/"}, b""), "redirecionou"),
        ((403, {}, b""), "permissão"),
        ((404, {}, b""), "não encontrado"),
        ((405, {}, b""), "não oferece WebDAV"),
        ((200, {}, b"<html>"), "não oferece WebDAV"),
        ((207, {}, b"<html>"), "lista inválida"),
        ((503, {}, b""), "conexão"),
    ],
)
def test_server_errors_are_explained(nas, reply, text):
    fp = hl.connect_webdav(nas.url, "ana", SECRET)["needs_trust"]
    nas.reply = reply
    with pytest.raises((LibraryError, webdav.WebDavError), match=text) as e:
        hl.connect_webdav(nas.url, "ana", SECRET, fp)
    assert "127.0.0.1" not in hl.error_text(e.value)


@needs_tls
def test_listing_cannot_escape_the_folder(nas):
    source = connect(nas)
    rows = "".join(
        f"<D:response><D:href>{h}</D:href><D:propstat><D:prop><D:getcontentlength>5</D:getcontentlength></D:prop>"
        "<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>"
        for h in ("/dav/../x.nds", "/etc/x.nds", "/dav/a%2Fb.nds", "/dav/%2e%2e", "/dav/a%5Cb.nds", "/dav/ok.nds")
    )
    nas.reply = (207, {}, f'<D:multistatus xmlns:D="DAV:">{rows}</D:multistatus>'.encode())
    assert [i["name"] for i in hl.scan_source(source["id"])["items"]] == ["ok.nds"]


def test_api_rejects_bad_types():
    api = app_mod.Api()
    for res in (
        api.connect_library_webdav(None),
        api.connect_library_webdav("https://nas/", 1),
        api.unlock_library_source("x", None),
        api.unlock_library_source("x", "y"),
        api.set_library_cache("4"),
        api.set_library_cache(True),
        api.set_library_cache(3),
    ):
        assert res["success"] is False and res["error"]
    assert api.set_library_cache(8)["cache"]["limit_gb"] == 8
    assert api.list_library_sources()["cache"]["limit_gb"] == 8


def test_xml_element_limit(monkeypatch):
    monkeypatch.setattr(webdav, "MAX_XML_ELEMENTS", 3)
    webdav._parse_xml(b"<a><b/><c/></a>")
    with pytest.raises(webdav.WebDavError):
        webdav._parse_xml(b"<a><b/><c/><d/></a>")


def test_reconnection_never_goes_out_in_plain_http(monkeypatch):
    monkeypatch.setattr(webdav, "_tls", lambda *a: None)  # como um socket já fechado
    monkeypatch.setattr(
        webdav.http.client.HTTPConnection, "connect", lambda self: pytest.fail("conectou sem TLS")
    )
    with pytest.raises(ls.SourceLost):
        webdav.Client("https://127.0.0.1/dav", "ana", SECRET)._request("PROPFIND", "/dav/", {})


class Tree:
    """Cliente falso: três subpastas na raiz."""

    def __init__(self, errors=None):
        self.errors = errors or {}

    def list_folder(self, rel, step):
        if rel in self.errors:
            raise self.errors[rel]
        return [] if rel else [webdav.Entry(n, True, 0, "") for n in "abc"]


def walked(tree):
    stats = webdav.WalkStats()
    return [rel for rel, _entries in webdav.walk(tree, lambda: None, stats)], stats


def test_walk_skips_forbidden_folders_but_not_a_changed_certificate():
    seen, stats = walked(Tree({"b": webdav.WebDavError("sem permissão")}))
    assert seen == ["", "a", "c"] and (stats.skipped, stats.limited) == (1, False)
    with pytest.raises(webdav.NeedsTrust):
        walked(Tree({"b": webdav.NeedsTrust("00")}))


@pytest.mark.parametrize(("limit", "value", "read"), [("MAX_FOLDERS", 2, ["", "a"]), ("MAX_DEPTH", 1, [""])])
def test_walk_limits_are_reported(monkeypatch, limit, value, read):
    monkeypatch.setattr(webdav, limit, value)
    seen, stats = walked(Tree())
    assert seen == read and stats.limited and stats.skipped == 4 - len(read)


@needs_tls
def test_scan_reports_folder_limit(nas, monkeypatch):
    source = connect(nas)
    full = hl.scan_source(source["id"])
    assert (full["truncated"], full["skipped_folders"]) == (False, 0)
    monkeypatch.setattr(webdav, "MAX_FOLDERS", 2)
    res = hl.scan_source(source["id"])
    assert (res["truncated"], res["skipped_folders"]) == (True, 1)
    assert [i["name"] for i in res["items"]] == ["Kart.nds"]


@needs_tls
@pytest.mark.parametrize(
    "folder",
    ["a#b", "100%41"]
    # O Windows não cria pastas com "?", então o servidor de teste não teria o que servir.
    + ([] if os.name == "nt" else ["o que? sim"]),
)
def test_folder_with_url_characters_survives_reopening(nas, folder):
    (nas.root / folder).mkdir()
    (nas.root / folder / "certo.nds").write_bytes(b"x")
    url = f"{nas.url}/{quote(folder)}"
    fp = hl.connect_webdav(url, "ana", SECRET)["needs_trust"]
    source = hl.connect_webdav(url, "ana", SECRET, fp)["source"]
    assert source["label"] == folder
    hl._passwords.clear()  # app reaberto
    assert hl.unlock_source(source["id"], SECRET)["source"]["id"] == source["id"]
    assert [i["name"] for i in hl.scan_source(source["id"])["items"]] == ["certo.nds"]
    assert len(hl.list_sources()) == 1


def test_url_saved_in_the_old_format_is_still_read():
    old = {"id": "abc", "label": "NAS", "url": "https://[fd00::1]:443/meus jogos/100%41/Ação/", "user": "", "pin": ""}
    Path(hl._store_path()).write_text(json.dumps({"version": 1, "sources": [old]}), encoding="utf-8")
    for _reopen in range(2):
        (source,) = hl._load_sources()
        assert webdav.parse_url(source["url"]) == ("fd00::1", 443, "/meus jogos/100%41/Ação/")
        hl._save_sources([source])


@needs_tls
def test_giant_size_in_listing_is_ignored(nas):
    source = connect(nas)
    rows = "".join(
        f"<D:response><D:href>/dav/{n}</D:href><D:propstat><D:prop><D:getcontentlength>{size}</D:getcontentlength>"
        "</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>"
        for n, size in (("enorme.nds", "9" * 5000), ("grande.nds", "9" * 400), ("ok.nds", "5"))
    )
    nas.reply = (207, {}, f'<D:multistatus xmlns:D="DAV:">{rows}</D:multistatus>'.encode())
    assert [i["name"] for i in hl.scan_source(source["id"])["items"]] == ["ok.nds"]


@needs_tls
@pytest.mark.parametrize("grown", [True, False])
def test_free_space_uses_current_sizes_and_saves(nas, card, monkeypatch, grown):
    source = connect(nas)
    (kart,) = [i for i in hl.scan_source(source["id"])["items"] if i["name"] == "Kart.nds"]
    rom = nas.root / "DS" / "Kart.nds"
    if grown:
        (nas.root / "DS" / "Kart.sav").write_bytes(b"")
        rom.write_bytes(rom.read_bytes() + bytes(1000))  # cresceu depois da listagem
    monkeypatch.setattr(hl, "_MIN_FREE_BYTES", 0)
    # Cabe o que a lista mostrou (mais o save antigo de 0 byte, ou sem o save).
    monkeypatch.setattr(hl.shutil, "disk_usage", lambda p: type("U", (), {"free": kart["size"]}))
    with pytest.raises(LibraryError, match="espaço"):
        hl.fetch_items(source["id"], [kart["id"]], str(card), "dspico")


@pytest.mark.parametrize("der", [None, b""])
def test_empty_certificate_is_rejected(der):
    fake_sock = type("S", (), {"getpeercert": lambda self, binary_form=False: der})()
    with pytest.raises(webdav.WebDavError, match="certificado válido"):
        webdav._fingerprint(fake_sock)


def test_normalize_pin_accepts_colons_and_rejects_bad_hex():
    raw = "ab" * 32
    formatted = ":".join(raw[i : i + 2].upper() for i in range(0, 64, 2))
    assert webdav._normalize_pin(formatted) == raw
    assert webdav._normalize_pin("") == ""
    for bad in ("abcd", "zz" * 32, "ab" * 31):
        with pytest.raises(webdav.WebDavError, match="Impressão digital"):
            webdav._normalize_pin(bad)


def test_tls_context_is_cached_and_enforces_tls12():
    v1 = webdav._verified_ctx()
    v2 = webdav._verified_ctx()
    u1 = webdav._unverified_ctx()
    u2 = webdav._unverified_ctx()
    assert v1 is v2 and u1 is u2 and v1 is not u1
    assert v1.minimum_version == ssl.TLSVersion.TLSv1_2
    assert u1.minimum_version == ssl.TLSVersion.TLSv1_2


@needs_tls
def test_connect_webdav_normalizes_and_validates_trust(nas):
    fp = hl.connect_webdav(nas.url, "ana", SECRET)["needs_trust"]
    formatted = ":".join(fp[i : i + 2].upper() for i in range(0, 64, 2))
    with pytest.raises(LibraryError, match="Impressão digital"):
        hl.connect_webdav(nas.url, "ana", SECRET, "invalido")
    source = hl.connect_webdav(nas.url, "ana", SECRET, formatted)["source"]
    saved = hl._load_sources()[0]
    assert saved["id"] == source["id"] and saved["pin"] == fp
    assert hl.scan_source(source["id"])["items"]


def test_body_close_closes_response_and_connection():
    closed = []
    conn = type("C", (), {"close": lambda self: closed.append("conn")})()
    resp = type("R", (), {"close": lambda self: closed.append("resp")})()
    webdav._Body(conn, resp).close()
    assert closed == ["resp", "conn"]
