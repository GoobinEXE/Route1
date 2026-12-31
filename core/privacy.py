"""Redação de PII em logs/UI: home do usuário e origem de rede (NAS).

``redact_path`` só troca o home por ``~`` porque o seletor de arquivos devolve o
resultado à UI e ele volta como caminho utilizável (``expand_user_path``).
``redact_text`` é de mão única: também oculta servidor, usuário e
compartilhamento, além dos identificadores do Nintendo 3DS (número de série e
pastas ID0/ID1), e deve ser usado em todo log, erro ou mensagem.
``redact_console_text`` acrescenta as regras largas da área 3DS.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from functools import lru_cache

NETWORK_PLACEHOLDER = "[NAS]"

_NETWORK_FS = frozenset(
    {
        "smbfs", "cifs", "smb3", "nfs", "nfs4", "afpfs", "webdav", "davfs",
        "fuse.sshfs", "fuse.davfs", "fuse.davfs2", "fuse.rclone", "ftp",
    }
)
_MOUNT_TTL_SEC = 5.0
_MOUNT_TIMEOUT_SEC = 3
_mount_lock = threading.Lock()
# Acumula durante a sessão: quando o NAS cai, a montagem some da tabela
# justamente antes de o erro com o caminho dela ser registrado.
_seen_network: set[str] = set()
_last_mount_scan: float | None = None

_NET_URL_RE = re.compile(
    r"\b(smb|cifs|afp|nfs|ftps?|sftp|ssh|davs?|webdavs?)://(?!\[NAS\])[^\s/'\"]+(?:/[^\s/'\"]+)?",
    re.IGNORECASE,
)
_URL_USERINFO_RE = re.compile(r"\b(https?://)[^\s/'\"@]+@", re.IGNORECASE)
_SMB_SOURCE_RE = re.compile(r"(?<![:\w/])//[^\s/'\"@]+@[^\s/'\"]+(?:/[^\s/'\"]+)?")
_GVFS_RE = re.compile(r"/(?:run/user/\d+/gvfs|[^\s'\"]*/\.gvfs)/[^/'\"\n]+")
_UNC_SERVER = r"(?![.?])[^\\/\s'\"<>|:*?]+"
_UNC_SHARE = r"(?:[^\\/'\"<>|:*?\n]+(?=[\\'\"])|[^\\/\s'\"<>|:*?]+)"
# Forma normal (\\srv\share) e forma repr, com barras dobradas, dos OSError.
_UNC_RE = re.compile(
    r"(?<!\\)\\{2}(?:\?\\UNC\\)?" + _UNC_SERVER + r"\\(?!\\)" + _UNC_SHARE
)
_UNC_REPR_RE = re.compile(
    r"(?<!\\)\\{4}(?:\?\\{2}UNC\\{2})?" + _UNC_SERVER + r"\\{2}(?!\\)" + _UNC_SHARE
)


CONSOLE_BACKUP_PLACEHOLDER = "[backup do console]"
CONSOLE_ID_PLACEHOLDER = "[id do console]"

# Backups do GodMode9: "241231_CW12345678_sysnand_00.bin", "CW12345678_nand.bin".
_CONSOLE_SERIAL_NAME_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:\d{6,8}_)?[A-Z]{2,3}\d{8,9}_[^\s/\\'\"]+"
)
# ID0/ID1 dentro de "Nintendo 3DS/": 32 dígitos hex. Um SHA-256 tem 64 e não casa.
_CONSOLE_DIR_RE = re.compile(r"(?<![0-9A-Za-z])[0-9A-Fa-f]{32}(?![0-9A-Za-z])")
# Só na área 3DS: também pega nomes sem o número de série reconhecível.
_CONSOLE_LOOSE_NAME_RE = re.compile(
    r"[^\s/\\'\"]+_(?:sysnand|emunand|essential|nand|movable|otp|secureinfo|"
    r"localfriendcodeseed)[^\s/\\'\"]*",
    re.IGNORECASE,
)
_CONSOLE_SERIAL_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2,3}\d{8,9}(?![A-Za-z0-9])")


@lru_cache(maxsize=1)
def _home_prefixes() -> tuple[str, ...]:
    """Prefixes absolutos do home (abspath + realpath), mais longos primeiro."""
    found: list[str] = []
    try:
        home = os.path.expanduser("~")
    except Exception:
        return ()
    if not home or home == "~":
        return ()
    for candidate in (home,):
        try:
            found.append(os.path.abspath(candidate))
        except OSError:
            pass
        try:
            found.append(os.path.realpath(candidate))
        except OSError:
            pass
    # Dedup case-sensitive; no Windows também variantes de barra.
    uniq: list[str] = []
    seen: set[str] = set()
    for p in found:
        key = p.rstrip("\\/")
        if sys.platform == "win32":
            key = key.lower()
        if key in seen or not p:
            continue
        seen.add(key)
        uniq.append(p.rstrip("\\/"))
    uniq.sort(key=len, reverse=True)
    return tuple(uniq)


def _parse_mount_table(text: str, *, proc: bool) -> set[str]:
    """Origem e ponto de montagem de cada volume de rede da tabela do sistema."""
    found: set[str] = set()
    for line in text.splitlines():
        if proc:  # /proc/self/mounts: origem destino tipo opções…
            parts = line.split(" ")
            if len(parts) < 3:
                continue
            source, target, fstype = (
                re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), p)
                for p in parts[:3]
            )
        else:  # macOS: "origem on destino (tipo, opções)"
            head, sep, opts = line.rpartition(" (")
            source, sep2, target = head.partition(" on ")
            if not sep or not sep2:
                continue
            fstype = opts.split(",")[0].rstrip(")").strip()
        if fstype.lower() not in _NETWORK_FS:
            continue
        found.update(p for p in (source, target) if len(p) > 3)
    return found


def _read_mount_table() -> set[str]:
    try:
        if sys.platform == "darwin":
            proc = subprocess.run(
                ["/sbin/mount"],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=_MOUNT_TIMEOUT_SEC,
                check=False,
            )
            return _parse_mount_table(proc.stdout, proc=False)
        if sys.platform.startswith("linux"):
            with open("/proc/self/mounts", encoding="utf-8", errors="replace") as f:
                return _parse_mount_table(f.read(), proc=True)
    except (OSError, subprocess.SubprocessError):
        pass
    return set()


def remember_network_mounts(*, force: bool = False) -> tuple[str, ...]:
    """Atualiza e devolve as montagens de rede vistas na sessão, mais longas primeiro."""
    global _last_mount_scan
    with _mount_lock:
        now = time.monotonic()
        if force or _last_mount_scan is None or now - _last_mount_scan >= _MOUNT_TTL_SEC:
            _seen_network.update(_read_mount_table())
            _last_mount_scan = time.monotonic()
        return tuple(sorted(_seen_network, key=len, reverse=True))


def _redact_network(text: str) -> str:
    """Oculta servidor, usuário e compartilhamento; mantém o resto do caminho."""
    if "/" in text:
        for prefix in remember_network_mounts():
            for form in {prefix, *(unicodedata.normalize(f, prefix) for f in ("NFC", "NFD"))}:
                text = re.sub(
                    re.escape(form) + r"(?![\w-]|\.\w)",
                    NETWORK_PLACEHOLDER,
                    text,
                    flags=re.IGNORECASE,
                )
        text = _NET_URL_RE.sub(lambda m: f"{m.group(1)}://{NETWORK_PLACEHOLDER}", text)
        text = _URL_USERINFO_RE.sub(r"\1", text)
        text = _SMB_SOURCE_RE.sub(NETWORK_PLACEHOLDER, text)
        text = _GVFS_RE.sub(NETWORK_PLACEHOLDER, text)
    if "\\\\" in text:
        text = _UNC_REPR_RE.sub(lambda _m: NETWORK_PLACEHOLDER, text)
        text = _UNC_RE.sub(lambda _m: NETWORK_PLACEHOLDER, text)
    return text


def redact_path(path: str | None) -> str:
    """Substitui o prefixo do home por ~ (path único)."""
    if not path or not isinstance(path, str):
        return path or ""
    text = path
    for home in _home_prefixes():
        if sys.platform == "win32":
            if text.lower().startswith(home.lower()):
                rest = text[len(home) :]
                if not rest:
                    return "~"
                if rest[0] in "\\/":
                    return "~" + rest.replace("\\", "/")
                break
        else:
            if text == home or text.startswith(home + os.sep):
                rest = text[len(home) :]
                return "~" + rest if rest else "~"
            # Também /Users/x via realpath vs abspath já coberto por _home_prefixes
    return text


def redact_text(msg: object) -> str:
    """Redige home e dados de rede dentro de mensagens de log/erro."""
    text = str(msg)
    if not text:
        return text
    text = _redact_network(text)
    text = _CONSOLE_SERIAL_NAME_RE.sub(CONSOLE_BACKUP_PLACEHOLDER, text)
    text = _CONSOLE_DIR_RE.sub(CONSOLE_ID_PLACEHOLDER, text)
    for home in _home_prefixes():
        if sys.platform == "win32":
            # Case-insensitive; normaliza barras no resultado
            pattern = re.compile(re.escape(home), re.IGNORECASE)
            text = pattern.sub("~", text)
            text = text.replace("~\\", "~/").replace("~/", "~/")
        else:
            text = text.replace(home, "~")
    return text


def redact_console_text(msg: object) -> str:
    """``redact_text`` mais as regras largas para nomes de backup e número de série.

    Só para a área 3DS e para cópias do cartão inteiro: em um log comum, um jogo
    chamado "algo_essential.nds" perderia o nome.
    """
    text = _CONSOLE_LOOSE_NAME_RE.sub(CONSOLE_BACKUP_PLACEHOLDER, redact_text(msg))
    return _CONSOLE_SERIAL_RE.sub(CONSOLE_ID_PLACEHOLDER, text)


def expand_user_path(path: str) -> str:
    """Expande ~ só no início; paths absolutos ficam intactos."""
    if not isinstance(path, str):
        return ""
    cleaned = path.strip()
    if not cleaned:
        return ""
    if cleaned.startswith("~"):
        return os.path.normpath(os.path.expanduser(cleaned))
    return cleaned
