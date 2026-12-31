"""Cliente WebDAV de leitura para o NAS do próprio usuário (só biblioteca padrão).

- Só HTTPS e só endereços de rede local ou VPN. Um site na Internet é recusado.
- Certificado autoassinado exige que o usuário confirme a impressão digital; ela
  é conferida em toda conexão, antes de enviar a senha.
- Só ``PROPFIND`` e ``GET``: nada é escrito no servidor.
- Redirecionamentos não são seguidos: levariam a senha a outro endereço.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import io
import ipaddress
import re
import socket
import ssl
import threading
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, Callable, Iterator, Optional
from urllib.parse import quote, unquote, urlsplit
from xml.parsers import expat

from core.library_store import SourceLost

TIMEOUT_SEC = 20
MAX_LISTING_BYTES = 32 * 1024 * 1024
MAX_DEPTH = 32
MAX_FOLDERS = 20_000
MAX_XML_DEPTH = 32
MAX_XML_ELEMENTS = 500_000
_MAX_SIZE_DIGITS = 15
# A URL salva leva o caminho codificado, até três vezes maior que o digitado.
_MAX_URL_CHARS = 8000
# Lista explícita: ``is_private`` do Python também aceita 6to4, Teredo e faixas reservadas.
_LOCAL_NETS = tuple(
    ipaddress.ip_network(n)
    for n in (
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "100.64.0.0/10",  # CGNAT: Tailscale e similares
        "127.0.0.0/8",
        "169.254.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)
_PROPFIND = (
    b'<?xml version="1.0" encoding="utf-8"?><propfind xmlns="DAV:"><prop><resourcetype/>'
    b"<getcontentlength/><getetag/><getlastmodified/></prop></propfind>"
)


class WebDavError(Exception):
    """Falha com mensagem pronta para a UI, sem endereço nem usuário."""


class BadPassword(WebDavError):
    pass


class NeedsTrust(WebDavError):
    def __init__(self, fingerprint: str) -> None:
        super().__init__("O certificado do NAS precisa ser confirmado.")
        self.fingerprint = fingerprint


@dataclass(frozen=True)
class Entry:
    name: str
    is_dir: bool
    size: int
    version: str
    etag: str = ""


def parse_url(url: Any) -> tuple[str, int, str]:
    """(servidor, porta, caminho decodificado terminado em ``/``)."""
    text = url.strip() if isinstance(url, str) else ""
    if not text or len(text) > _MAX_URL_CHARS or re.search(r"[\x00-\x20\\]", text.replace(" ", "%20")):
        raise WebDavError("Endereço inválido.")
    if "://" not in text:
        text = f"https://{text}"
    try:
        parts = urlsplit(text.replace(" ", "%20"))
        host, port = parts.hostname, parts.port or 443
    except ValueError as e:
        raise WebDavError("Endereço inválido.") from e
    if parts.scheme.lower() not in ("https", "davs"):
        raise WebDavError("Use um endereço https://. Sem HTTPS, a senha trafegaria sem criptografia pela rede.")
    if not host or parts.query or parts.fragment:
        raise WebDavError("Endereço inválido.")
    if parts.username is not None or parts.password is not None:
        raise WebDavError("Informe usuário e senha nos campos próprios, fora do endereço.")
    segments = [s for s in unquote(parts.path).split("/") if s]
    if any(s in (".", "..") for s in segments):
        raise WebDavError("Endereço inválido.")
    return host, port, "/" + "".join(f"{s}/" for s in segments)


def _is_local(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return any(ip in net for net in _LOCAL_NETS)


def _connect_local(host: str, port: int) -> socket.socket:
    """Resolve e conecta ao mesmo endereço que foi conferido."""
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as e:
        raise SourceLost() from e
    local = [i for i in found if _is_local(i[4][0])]
    if not local:
        raise WebDavError(
            "Este endereço fica na Internet. O app só acessa um NAS na rede local ou por VPN."
        )
    last: Optional[OSError] = None
    for family, kind, proto, _name, addr in local:
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(TIMEOUT_SEC)
            sock.connect(addr)
            return sock
        except OSError as e:
            sock.close()
            last = e
    raise SourceLost() from last


_CTX_LOCK = threading.Lock()
_VERIFIED_CTX: Optional[ssl.SSLContext] = None
_UNVERIFIED_CTX: Optional[ssl.SSLContext] = None
_PIN_HEX_RE = re.compile(r"[0-9a-f]{64}")


def _verified_ctx() -> ssl.SSLContext:
    """Contexto TLS compartilhado (evita recarregar CAs do sistema em cada pasta)."""
    global _VERIFIED_CTX
    with _CTX_LOCK:
        if _VERIFIED_CTX is None:
            ctx = ssl.create_default_context()
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            _VERIFIED_CTX = ctx
        return _VERIFIED_CTX


def _unverified_ctx() -> ssl.SSLContext:
    global _UNVERIFIED_CTX
    with _CTX_LOCK:
        if _UNVERIFIED_CTX is None:
            ctx = ssl.create_default_context()
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            _UNVERIFIED_CTX = ctx
        return _UNVERIFIED_CTX


def _normalize_pin(pin: str) -> str:
    """Remove espaços e ':', converte para minúsculas e valida 64 caracteres hex."""
    cleaned = re.sub(r"[\s:]", "", pin).lower() if isinstance(pin, str) else ""
    if cleaned and not _PIN_HEX_RE.fullmatch(cleaned):
        raise WebDavError("Impressão digital do certificado inválida.")
    return cleaned


def _fingerprint(sock: ssl.SSLSocket) -> str:
    der = sock.getpeercert(binary_form=True)
    if not der:
        raise WebDavError("O NAS não apresentou um certificado válido.")
    return hashlib.sha256(der).hexdigest()


def _tls(host: str, port: int, pin: str) -> ssl.SSLSocket:
    expected = _normalize_pin(pin)
    raw = _connect_local(host, port)
    try:
        if expected:
            sock = _unverified_ctx().wrap_socket(raw, server_hostname=host)
            try:
                found = _fingerprint(sock)
            except BaseException:
                sock.close()
                raise
            if not hmac.compare_digest(found, expected):
                sock.close()
                raise NeedsTrust(found)
            return sock
        return _verified_ctx().wrap_socket(raw, server_hostname=host)
    except NeedsTrust:
        raise
    except ssl.SSLCertVerificationError as e:
        raw.close()
        # Só lê o certificado para mostrar a impressão digital; nada é enviado.
        probe = _connect_local(host, port)
        try:
            with _unverified_ctx().wrap_socket(probe, server_hostname=host) as sock:
                found = _fingerprint(sock)
        except OSError as e2:
            probe.close()
            raise SourceLost() from e2
        except BaseException:
            probe.close()
            raise
        raise NeedsTrust(found) from e
    except ssl.SSLError as e:
        raw.close()
        raise WebDavError("O endereço não respondeu em HTTPS. Confira a porta.") from e
    except OSError as e:
        raw.close()
        raise SourceLost() from e
    except BaseException:
        raw.close()
        raise


def _parse_xml(data: bytes) -> ET.Element:
    """XML sem DTD (impede entidades e expansão), com profundidade e tamanho limitados."""
    builder = ET.TreeBuilder()
    parser = expat.ParserCreate(namespace_separator="}")

    def refuse(*_a: Any) -> None:
        raise WebDavError("O NAS enviou uma lista inválida.")

    depth = count = 0

    def start(tag: str, _attrs: Any) -> None:
        nonlocal depth, count
        depth += 1
        count += 1
        if depth > MAX_XML_DEPTH or count > MAX_XML_ELEMENTS:
            refuse()
        builder.start(tag, {})

    def end(tag: str) -> None:
        nonlocal depth
        depth -= 1
        builder.end(tag)

    parser.StartDoctypeDeclHandler = refuse
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = builder.data
    try:
        parser.Parse(data, True)
        return builder.close()
    # LookupError e ValueError: codificação desconhecida ou não suportada.
    except (expat.ExpatError, AssertionError, LookupError, ValueError) as e:
        raise WebDavError("O NAS enviou uma lista inválida.") from e


def _close_http(
    conn: http.client.HTTPConnection, resp: Optional[http.client.HTTPResponse] = None
) -> None:
    """Fecha resposta e conexão (com ``Connection: close``, o socket pertence à resposta)."""
    if resp is not None:
        try:
            resp.close()
        except OSError:
            pass
    conn.close()


class _Body(io.RawIOBase):
    """Corpo de um GET; queda de rede vira SourceLost."""

    def __init__(self, conn: http.client.HTTPConnection, resp: http.client.HTTPResponse) -> None:
        self._conn, self._resp = conn, resp

    def read(self, n: int = -1) -> bytes:
        try:
            return self._resp.read(n)
        except (OSError, http.client.HTTPException) as e:
            raise SourceLost() from e

    def close(self) -> None:
        _close_http(self._conn, self._resp)
        super().close()


class Client:
    def __init__(self, url: str, user: str, password: str, pin: str = "") -> None:
        self.host, self.port, self.root = parse_url(url)
        self.pin = pin
        self._auth = ""
        if user or password:
            token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
            self._auth = f"Basic {token}"

    def _request(
        self, method: str, path: str, headers: dict[str, str], body: Optional[bytes] = None
    ) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=TIMEOUT_SEC)
        conn.default_port = 443
        # Uma reconexão do http.client sairia em HTTP puro, levando a senha.
        conn.auto_open = 0
        conn.sock = _tls(self.host, self.port, self.pin)
        if self._auth:
            headers = {**headers, "Authorization": self._auth}
        try:
            conn.request(method, quote(path, safe="/"), body=body, headers=headers)
            resp = conn.getresponse()
        except (OSError, http.client.HTTPException) as e:
            conn.close()
            raise SourceLost() from e
        except BaseException:
            conn.close()
            raise
        code = resp.status
        if code in (200, 206, 207, 416):
            return conn, resp
        _close_http(conn, resp)
        if code == 401:
            raise BadPassword("O NAS recusou o usuário ou a senha.")
        if code == 403:
            raise WebDavError("Este usuário não tem permissão para ler a pasta no NAS.")
        if code == 404:
            raise WebDavError("Pasta ou arquivo não encontrado no NAS.")
        if 300 <= code < 400:
            raise WebDavError("O NAS redirecionou para outro endereço. Informe o endereço final.")
        if code in (405, 501):
            raise WebDavError("Este endereço não oferece WebDAV. Confira a porta e a pasta.")
        if code >= 500 or code == 429:
            raise SourceLost()
        raise WebDavError(f"O NAS respondeu com o erro {code}.")

    def _propfind(
        self, path: str, depth: str, step: Callable[[], None]
    ) -> Iterator[tuple[str, Entry]]:
        step()
        conn, resp = self._request(
            "PROPFIND",
            path,
            {"Depth": depth, "Content-Type": 'application/xml; charset="utf-8"'},
            _PROPFIND,
        )
        data = bytearray()
        try:
            if resp.status != 207:
                raise WebDavError("Este endereço não oferece WebDAV. Confira a porta e a pasta.")
            while chunk := resp.read(256 * 1024):
                step()
                data += chunk
                if len(data) > MAX_LISTING_BYTES:
                    raise WebDavError("Uma pasta do NAS tem arquivos demais.")
        except (OSError, http.client.HTTPException) as e:
            raise SourceLost() from e
        finally:
            _close_http(conn, resp)
        for node in _parse_xml(bytes(data)).iter("DAV:}response"):
            try:
                # Só o caminho interessa: atrás de proxy, o servidor pode vir diferente.
                href = unquote(urlsplit(node.findtext("DAV:}href", "").strip()).path)
            except ValueError:
                continue
            for stat in node.findall("DAV:}propstat"):
                if " 200 " not in f"{stat.findtext('DAV:}status', '')} ":
                    continue
                prop = stat.find("DAV:}prop")
                if prop is None:
                    continue
                kind = prop.find("DAV:}resourcetype")
                is_dir = kind is not None and kind.find("DAV:}collection") is not None
                size = (prop.findtext("DAV:}getcontentlength") or "").strip()
                if not is_dir and not (
                    len(size) <= _MAX_SIZE_DIGITS and size.isascii() and size.isdigit()
                ):
                    continue
                etag = (prop.findtext("DAV:}getetag") or "").strip()
                modified = (prop.findtext("DAV:}getlastmodified") or "").strip()
                yield href, Entry(
                    href.rstrip("/").rsplit("/", 1)[-1],
                    is_dir,
                    0 if is_dir else int(size),
                    # O Apache marca como fraco o ETag de arquivo recém-gravado e depois tira.
                    f"{etag.removeprefix('W/')}|{modified}" if etag or modified else "",
                    etag,
                )
                break

    def list_folder(self, rel: str, step: Callable[[], None]) -> list[Entry]:
        """Filhos diretos de ``rel`` (``""`` é a raiz)."""
        path = self.root + (f"{rel}/" if rel else "")
        out = []
        for href, entry in self._propfind(path, "1", step):
            # Só filho direto e com nome válido entra no índice.
            if href.rstrip("/") != path + entry.name or not entry.name:
                continue
            if entry.name in (".", "..") or re.search(r"[\x00-\x1f\\]", entry.name):
                continue
            out.append(entry)
        return out

    def stat(self, rel: str) -> Entry:
        path = self.root + rel
        for href, entry in self._propfind(path, "0", lambda: None):
            if href == path and not entry.is_dir:
                return entry
        raise WebDavError("Pasta ou arquivo não encontrado no NAS.")

    def open_at(self, rel: str, offset: int, etag: str) -> tuple[_Body, int]:
        headers = {"Accept-Encoding": "identity"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
            if etag.startswith('"'):
                headers["If-Range"] = etag
        conn, resp = self._request("GET", self.root + rel, headers)
        if resp.status == 206:
            m = re.fullmatch(r"bytes (\d+)-\d+/(?:\d+|\*)", resp.getheader("Content-Range", ""))
            if offset and m and int(m.group(1)) == offset:
                return _Body(conn, resp), offset
        elif resp.status == 200:
            return _Body(conn, resp), 0
        _close_http(conn, resp)
        if offset:
            return self.open_at(rel, 0, "")
        raise WebDavError("O NAS enviou uma resposta inesperada ao baixar o arquivo.")


class RemoteFile:
    """Arquivo do NAS para ``library_store.pull``."""

    retries = 3

    def __init__(self, client: Client, owner: str, rel: str, step: Callable[[], None]) -> None:
        self._client, self._rel, self._step = client, rel, step
        self.name = rel.rsplit("/", 1)[-1]
        self.ident = f"{owner}:{rel}"
        self._etag = ""

    def stat(self) -> tuple[int, str]:
        # A rede pode cair também aqui; tenta de novo antes de desistir.
        for left in range(self.retries, -1, -1):
            self._step()
            try:
                entry = self._client.stat(self._rel)
                self._etag = entry.etag
                return entry.size, entry.version
            except SourceLost:
                if not left:
                    raise
                from core.library_store import _RETRY_WAIT_SEC, _wait

                _wait(_RETRY_WAIT_SEC, self._step)
        raise SourceLost()

    def open_at(self, offset: int) -> tuple[_Body, int]:
        return self._client.open_at(self._rel, offset, self._etag)


@dataclass
class WalkStats:
    """O que ficou de fora de ``walk``."""

    skipped: int = 0  # pastas não lidas, por erro ou por limite
    limited: bool = False  # um limite foi atingido: a lista está incompleta


def walk(
    client: Client, step: Callable[[], None], stats: Optional[WalkStats] = None
) -> Iterator[tuple[str, list[Entry]]]:
    """(pasta relativa, entradas). Subpasta sem permissão é ignorada; a raiz, não."""
    stats = WalkStats() if stats is None else stats
    queue = [""]
    seen = 0
    while queue:
        rel = queue.pop()
        seen += 1
        try:
            entries = client.list_folder(rel, step)
        except (BadPassword, NeedsTrust):
            raise
        except WebDavError:
            if not rel:
                raise
            stats.skipped += 1
            continue
        yield rel, entries
        children = sorted(
            f"{rel}/{e.name}" if rel else e.name for e in entries if e.is_dir
            and not e.name.startswith((".", "$", "@", "#")) and not e.name.lower().endswith(".app")
        )
        # A fila nunca passa do que ainda cabe no limite de pastas.
        deeper = rel.count("/") + 1 < MAX_DEPTH
        room = max(0, MAX_FOLDERS - seen - len(queue)) if deeper else 0
        if len(children) > room:
            stats.skipped += len(children) - room
            stats.limited = True
        queue += reversed(children[:room])
