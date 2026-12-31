"""Biblioteca do computador: jogos do próprio usuário em pasta local ou NAS montado.

Duas fontes: uma pasta escolhida no diálogo nativo, ou o NAS do usuário por WebDAV
(``core/webdav.py``: só HTTPS e só rede local ou VPN). Não há catálogo nem site.

Regras deste módulo:

- Nada aqui roda sob ``OP_LOCK``. Os arquivos vêm primeiro para uma pasta
  temporária no computador; a gravação no cartão é da importação normal.
- Toda leitura da origem acontece em uma thread daemon. Uma leitura em NAS que
  caiu pode ficar presa no sistema operacional, sem timeout possível: quem espera
  desiste (cancelamento ou falta de progresso) e a janela continua a fechar.
- A UI recebe só ids e nomes. O caminho e o endereço da fonte não saem do Python.
- A senha do NAS fica só na memória e some ao fechar o app.
- As cópias passam por ``core/library_store.py``: retomada e limite de espaço.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Callable, Iterable, Iterator, Optional
from urllib.parse import quote

from core import library_store
from core.archive_roms import is_archive_path
from core.cache import CACHE_DIR, _sha256_file, ensure_cache_dir
from core.privacy import redact_text, remember_network_mounts
from core.progress import OperationCancelled, ProgressTracker
from core.rom_cleaner import PLATFORM_BY_EXT, companion_index_keys, is_save_ext

BATCH_PREFIX = "library:"
MAX_SOURCES = 20
MAX_ITEMS = 20_000
MAX_BATCH_ITEMS = 500
STALL_SEC = 60.0
_POLL_SEC = 0.1
_SHUTDOWN_WAIT_SEC = 3.0
_CHUNK = 1024 * 1024
_MIN_FREE_BYTES = 512 * 1024 * 1024
_STAGING_PREFIX = "host_library_"
_STALE_STAGING_SEC = 24 * 3600
CACHE_CHOICES_GB = (0, 2, 4, 8, 16)
_DEFAULT_CACHE_GB = 4

TARGETS = ("dspico", "twilight")


class LibraryError(Exception):
    """Falha com mensagem pronta para a UI (sem caminho da fonte)."""


class SourceOffline(LibraryError):
    """A origem parou de responder: vale tentar de novo e retomar."""


@dataclass(frozen=True)
class _Item:
    item_id: str
    rel: str
    size: int
    platform: str
    targets: tuple[str, ...]
    companions: tuple[str, ...]


@dataclass
class _Job:
    """Trabalho em curso na thread de leitura."""

    abort: threading.Event = field(default_factory=threading.Event)
    beat: float = field(default_factory=time.monotonic)
    done: threading.Event = field(default_factory=threading.Event)
    result: Any = None
    error: Optional[BaseException] = None
    quiet: bool = False  # sem sinal de progresso, por um motivo que não é a pasta
    committing: bool = False  # o resultado está sendo promovido
    committed: Any = None  # resposta de um resultado que já existe no disco
    gone: bool = False  # quem esperava saiu depois de ``commit``
    staging: str = ""
    proc: Optional[subprocess.Popen] = None

    def step(self) -> None:
        """Marca progresso e para a thread se quem esperava já desistiu."""
        if self.abort.is_set():
            raise OperationCancelled()
        self.beat = time.monotonic()

    def commit(self) -> None:
        """Último ponto para desistir: depois dele o arquivo pode passar a existir."""
        with _STATE_LOCK:
            self.step()
            self.committing = True

    @contextmanager
    def no_stall(self) -> Iterator[None]:
        """Suspende o limite de travamento (download); o cancelamento continua valendo."""
        self.quiet = True
        try:
            yield
        finally:
            self.beat = time.monotonic()
            self.quiet = False


_JOB_LOCK = threading.Lock()
_STATE_LOCK = threading.Lock()
_current: Optional[_Job] = None
# Threads de leitura ainda vivas, inclusive as que ninguém espera mais.
_live: list[_Job] = []
_index: dict[str, dict[str, _Item]] = {}
# token → (pasta temporária ou None, caminhos prontos para a importação)
_batches: dict[str, tuple[Optional[str], list[str]]] = {}
# id da fonte → senha do NAS. Nunca vai para disco, log ou resposta.
_passwords: dict[str, str] = {}


# ------------------------------------------------------------------ fontes


def _store_path() -> str:
    from core import prefs

    return os.path.join(prefs.user_data_dir(), "library.json")


def _quote_url(url: str) -> str:
    """Formato antigo (caminho decodificado) → codificado. ``#`` e ``%`` são do nome."""
    scheme, sep, rest = url.partition("://")
    host, slash, path = rest.partition("/")
    return f"{scheme}{sep}{host}{slash}{quote(path)}"


def _load_store() -> dict[str, Any]:
    try:
        with open(_store_path(), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError) as e:
        # Nunca regravar por cima de uma lista que não foi possível ler.
        raise LibraryError(
            "Não foi possível ler a lista de pastas da biblioteca (library.json)."
        ) from e
    if not isinstance(data, dict):
        data = {}
    raw = data.get("sources")
    sources = []
    for s in raw if isinstance(raw, list) else []:
        if not isinstance(s, dict):
            continue
        keys = ("id", "label", "url", "user", "pin") if "url" in s else ("id", "label", "path")
        if all(isinstance(s.get(k), str) for k in keys) and all(s[k] for k in keys[:3]):
            entry = {k: s[k] for k in keys}
            if "url" in entry:
                if s.get("enc") != "1":
                    entry["url"] = _quote_url(entry["url"])
                entry["enc"] = "1"
            sources.append(entry)
    limit = data.get("cache_gb")
    if isinstance(limit, bool) or limit not in CACHE_CHOICES_GB:
        limit = _DEFAULT_CACHE_GB
    return {"sources": sources[:MAX_SOURCES], "cache_gb": limit}


def _load_sources() -> list[dict[str, str]]:
    return _load_store()["sources"]


def _save_store(store: dict[str, Any]) -> None:
    path = _store_path()
    partial = f"{path}.partial"
    try:
        fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": 1, **store}, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(partial, path)
    except OSError as e:
        try:
            os.remove(partial)
        except OSError:
            pass
        raise LibraryError("Não foi possível salvar a lista de pastas.") from e


def _save_sources(sources: list[dict[str, str]]) -> None:
    _save_store({**_load_store(), "sources": sources})


def _public(source: dict[str, str]) -> dict[str, Any]:
    """Sem caminho, endereço nem usuário."""
    remote = "url" in source
    return {
        "id": source["id"],
        "label": source["label"],
        "remote": remote,
        "locked": remote and bool(source["user"]) and source["id"] not in _passwords,
    }


def list_sources() -> list[dict[str, Any]]:
    with _STATE_LOCK:
        return [_public(s) for s in _load_sources()]


def _new_source(sources: list[dict[str, str]], label: str, **where: str) -> dict[str, str]:
    if len(sources) >= MAX_SOURCES:
        raise LibraryError(f"Limite de {MAX_SOURCES} pastas atingido.")
    taken = {s["label"] for s in sources}
    base, n = label, 2
    while label in taken:
        label = f"{base} ({n})"
        n += 1
    return {"id": uuid.uuid4().hex[:12], "label": label, **where}


def add_source(folder: str) -> dict[str, Any]:
    """Guarda uma pasta escolhida no diálogo nativo. Repetida devolve a existente."""
    if not isinstance(folder, str) or not folder.strip() or "\x00" in folder:
        raise LibraryError("Pasta inválida.")
    path = os.path.abspath(folder)
    with _STATE_LOCK:
        sources = _load_sources()
        for s in sources:
            if "path" in s and os.path.normcase(s["path"]) == os.path.normcase(path):
                return _public(s)
        source = _new_source(
            sources, os.path.basename(path.rstrip("\\/")) or "Pasta", path=path
        )
        _save_sources([*sources, source])
    return _public(source)


def remove_source(source_id: str) -> None:
    """Esquece a pasta. Nenhum arquivo dela é apagado."""
    with _STATE_LOCK:
        sources = _load_sources()
        kept = [s for s in sources if s["id"] != source_id]
        if len(kept) == len(sources):
            raise LibraryError("Pasta não encontrada na biblioteca.")
        _save_sources(kept)
        _index.pop(source_id, None)
        _passwords.pop(source_id, None)
    library_store.forget(CACHE_DIR, source_id)


def _source(source_id: str) -> dict[str, str]:
    with _STATE_LOCK:
        for s in _load_sources():
            if s["id"] == source_id:
                return s
    raise LibraryError("Pasta não encontrada na biblioteca.")


def _client(source: dict[str, str], password: Optional[str] = None):
    from core.webdav import Client

    if password is None:
        with _STATE_LOCK:
            password = _passwords.get(source["id"], "")
        if source["user"] and not password:
            raise LibraryError("Informe a senha do NAS para continuar.")
    return Client(source["url"], source["user"], password, source["pin"])


def connect_webdav(url: str, user: str, password: str, trust: str = "") -> dict[str, Any]:
    """Testa o acesso e guarda o NAS. Certificado desconhecido devolve ``needs_trust``.

    ``trust`` é a impressão digital que o usuário acabou de confirmar.
    """
    from core.webdav import NeedsTrust, parse_url

    clean_trust = re.sub(r"[\s:]", "", trust).lower() if isinstance(trust, str) else ""
    if clean_trust and not re.fullmatch(r"[0-9a-f]{64}", clean_trust):
        raise LibraryError("Impressão digital do certificado inválida.")
    host, port, root = parse_url(url)
    clean = f"https://{f'[{host}]' if ':' in host else host}:{port}{quote(root)}"
    with _STATE_LOCK:
        known = next(
            (s for s in _load_sources() if s.get("url") == clean and s["user"] == user), None
        )
    pin = clean_trust or (known["pin"] if known else "")
    probe = {"id": "", "url": clean, "user": user, "pin": pin}
    try:
        _run(lambda job: _client(probe, password).list_folder("", job.step))
    except NeedsTrust as e:
        return {"needs_trust": e.fingerprint, "changed": bool(pin)}
    with _STATE_LOCK:
        sources = _load_sources()
        source = next((s for s in sources if known and s["id"] == known["id"]), None)
        if source is None:
            source = _new_source(
                sources,
                root.strip("/").rsplit("/", 1)[-1] or "NAS",
                url=clean,
                user=user,
                pin=pin,
                enc="1",
            )
            sources = [*sources, source]
        source["pin"] = pin
        _save_sources(sources)
        _passwords[source["id"]] = password
        return {"source": _public(source)}


def unlock_source(source_id: str, password: str) -> dict[str, Any]:
    """Pede de novo a senha de um NAS já cadastrado."""
    source = _source(source_id)
    if "url" not in source:
        raise LibraryError("Esta pasta não usa senha.")
    return connect_webdav(source["url"], source["user"], password)


# ------------------------------------------------------------------ cópias guardadas


def cache_info() -> dict[str, int]:
    with _STATE_LOCK:
        limit = _load_store()["cache_gb"]
    return {"limit_gb": limit, "used": library_store.used_bytes(CACHE_DIR)}


def set_cache_limit(limit_gb: Any) -> dict[str, int]:
    if isinstance(limit_gb, bool) or limit_gb not in CACHE_CHOICES_GB:
        raise LibraryError("Limite inválido.")
    with _STATE_LOCK:
        _save_store({**_load_store(), "cache_gb": int(limit_gb)})
    library_store.trim(CACHE_DIR, int(limit_gb) * 1024**3)
    return cache_info()


def clear_cache() -> dict[str, int]:
    library_store.trim(CACHE_DIR, 0)
    return cache_info()


# ------------------------------------------------------------------ thread de leitura


def _run(work: Callable[[_Job], Any], *, stall_sec: Optional[float] = None) -> Any:
    """Executa ``work`` em thread daemon e espera, sem nunca ficar preso a ela."""
    global _current
    limit = STALL_SEC if stall_sec is None else stall_sec
    if not _JOB_LOCK.acquire(blocking=False):
        raise LibraryError("A biblioteca já está lendo uma pasta. Aguarde.")
    job = _Job()

    def runner() -> None:
        try:
            job.result = work(job)
        except BaseException as e:  # devolvido a quem espera
            job.error = e
        finally:
            with _STATE_LOCK:
                _live.remove(job)
            job.done.set()

    try:
        with _STATE_LOCK:
            _current = job
            _live.append(job)
        threading.Thread(target=runner, name="host-library", daemon=True).start()
        while not job.done.wait(_POLL_SEC):
            asked = job.abort.is_set()
            stalled = not job.quiet and time.monotonic() - job.beat > limit
            if not (asked or stalled):
                continue
            with _STATE_LOCK:
                job.abort.set()
            # Lido depois do abort: a partir dele ``commit`` não começa mais.
            if job.committing:
                if not stalled:
                    continue  # desistir agora não desfaz o arquivo: espera o fim
                with _STATE_LOCK:
                    job.gone = True
                    if job.committed is not None:
                        return job.committed
                raise SourceOffline(
                    "A pasta de destino parou de responder enquanto o arquivo era salvo. "
                    "Confira a pasta antes de tentar de novo."
                )
            if asked:
                if job.done.wait(_POLL_SEC):
                    break  # terminou junto com o pedido: vale o resultado dela
                raise OperationCancelled()
            raise SourceOffline(
                "A pasta parou de responder. Confira a conexão com o NAS e tente de novo."
            )
        if job.committed is not None:
            return job.committed  # o arquivo existe: o que veio depois não muda isso
        if isinstance(job.error, OSError):
            if job.error.errno == errno.ENOSPC:
                raise LibraryError("O disco do computador ficou sem espaço.") from job.error
            raise SourceOffline(
                "Não foi possível ler a pasta. Confira se ela ainda está conectada."
            ) from job.error
        if isinstance(job.error, library_store.SourceLost):
            raise SourceOffline(
                "A conexão com a pasta caiu. Confira a rede e o NAS."
            ) from job.error
        if isinstance(job.error, library_store.SourceChanged):
            raise LibraryError(f"{job.error} mudou durante a cópia. Tente de novo.")
        if job.error is not None:
            raise job.error
        return job.result
    finally:
        with _STATE_LOCK:
            _current = None
        _JOB_LOCK.release()


def request_cancel() -> bool:
    """Interrompe a leitura em curso. False se não havia nenhuma."""
    with _STATE_LOCK:
        if _current is None:
            return False
        _current.abort.set()
        return True


# ------------------------------------------------------------------ índice


def _targets_for(name: str, ext: str) -> tuple[str, ...]:
    from core.dspico import IMPORT_EXTS
    from core.rom_manager import IMPORTABLE_EXTS

    if is_archive_path(name):
        return TARGETS
    out = []
    if ext in IMPORT_EXTS:
        out.append("dspico")
    if ext in IMPORTABLE_EXTS:
        out.append("twilight")
    return tuple(out)


def _skip_dir(name: str) -> bool:
    return name.startswith((".", "$", "@", "#")) or name.lower().endswith(".app")


def _add_folder(
    items: dict[str, _Item], folder: str, files: Iterable[str], size_of: Callable[[str], Optional[int]]
) -> bool:
    """Inclui os jogos de uma pasta. False quando o limite foi atingido."""
    names = sorted(n for n in files if not n.startswith("."))
    saves: dict[str, list[str]] = {}
    for name in names:
        if is_save_ext(os.path.splitext(name)[1]):
            for key, _suffix in companion_index_keys(name):
                saves.setdefault(key, []).append(name)
    for name in names:
        stem, ext = os.path.splitext(name)
        targets = _targets_for(name, ext.lower())
        size = size_of(name) if targets else None
        if size is None:
            continue
        if len(items) >= MAX_ITEMS:
            return False
        rel = f"{folder}/{name}" if folder else name
        item_id = hashlib.sha256(rel.encode("utf-8", "surrogatepass")).hexdigest()[:20]
        platform = (
            "arquivo" if is_archive_path(name) else PLATFORM_BY_EXT.get(ext.lower()) or "outros"
        )
        items[item_id] = _Item(
            item_id, rel, size, platform, targets, tuple(saves.get(stem.lower(), ()))
        )
    return True


def _scan(root: str, job: _Job) -> tuple[dict[str, _Item], bool, int]:
    """(jogos, lista incompleta, pastas não lidas)."""
    items: dict[str, _Item] = {}
    skipped = 0

    def fail_root(err: OSError) -> None:
        # Subpasta sem permissão é ignorada; a raiz inacessível é erro.
        nonlocal skipped
        if os.path.normcase(str(err.filename or "")) == os.path.normcase(root):
            raise err
        skipped += 1

    for folder, dirs, files in os.walk(root, onerror=fail_root):
        job.step()
        dirs[:] = sorted(d for d in dirs if not _skip_dir(d))

        def size_of(name: str, folder: str = folder) -> Optional[int]:
            job.step()
            full = os.path.join(folder, name)
            try:
                return None if os.path.islink(full) else os.path.getsize(full)
            except OSError:
                return None

        rel = os.path.relpath(folder, root).replace(os.sep, "/")
        if not _add_folder(items, "" if rel == "." else rel, files, size_of):
            return items, True, skipped
    return items, False, skipped


def _scan_remote(client: Any, job: _Job) -> tuple[dict[str, _Item], bool, int]:
    from core.webdav import WalkStats, walk

    items: dict[str, _Item] = {}
    stats = WalkStats()
    for rel, entries in walk(client, job.step, stats):
        sizes = {e.name: e.size for e in entries if not e.is_dir}
        if not _add_folder(items, rel, sizes, sizes.get):
            return items, True, stats.skipped
    return items, stats.limited, stats.skipped


def _run_remote(source_id: str, work: Callable[[_Job], Any]) -> Any:
    from core.webdav import BadPassword, NeedsTrust

    try:
        return _run(work)
    except BadPassword:
        with _STATE_LOCK:
            _passwords.pop(source_id, None)
        raise
    except NeedsTrust as e:
        raise LibraryError(
            "O certificado do NAS mudou. Se foi você que trocou, conecte o NAS de novo."
        ) from e


def scan_source(source_id: str) -> dict[str, Any]:
    """Lista os jogos da pasta e guarda o índice em memória para a cópia."""
    source = _source(source_id)
    if "url" in source:
        client = _client(source)
        items, truncated, skipped = _run_remote(source_id, lambda job: _scan_remote(client, job))
    else:
        remember_network_mounts(force=True)
        items, truncated, skipped = _run(lambda job: _scan(source["path"], job))
    with _STATE_LOCK:
        _index[source_id] = items
    return {
        "truncated": truncated,
        "skipped_folders": skipped,
        "items": [
            {
                "id": i.item_id,
                "name": os.path.basename(i.rel),
                "folder": os.path.dirname(i.rel),
                "size": i.size,
                "platform": i.platform,
                "targets": list(i.targets),
                "saves": len(i.companions),
            }
            for i in items.values()
        ],
    }


# ------------------------------------------------------------------ cópia temporária


def _inside(root_real: str, path: str) -> bool:
    try:
        return os.path.commonpath([root_real, os.path.realpath(path)]) == root_real
    except ValueError:
        return False


def _on_system_disk(path: str) -> bool:
    """True só para arquivo no mesmo volume do home: dispensa a cópia temporária."""
    try:
        return os.stat(path).st_dev == os.stat(os.path.expanduser("~")).st_dev
    except OSError:
        return False


def _new_staging() -> str:
    try:
        ensure_cache_dir()
        parent: Optional[str] = CACHE_DIR
    except OSError:
        parent = None
    return tempfile.mkdtemp(prefix=_STAGING_PREFIX, dir=parent)


def _clean_stale_staging() -> None:
    """Remove sobras de uma sessão que terminou sem limpar."""
    with _STATE_LOCK:
        active = {b[0] for b in _batches.values()}
    try:
        names = os.listdir(CACHE_DIR)
    except OSError:
        return
    for name in names:
        full = os.path.join(CACHE_DIR, name)
        if not name.startswith(_STAGING_PREFIX) or full in active or os.path.islink(full):
            continue
        try:
            if time.time() - os.path.getmtime(full) > _STALE_STAGING_SEC:
                shutil.rmtree(full, ignore_errors=True)
        except OSError:
            continue


def _copy_in(src: str, dst: str, job: _Job, tracker: ProgressTracker) -> None:
    """Traz um arquivo e confere: origem estável durante a leitura e SHA-256 do gravado."""
    before = os.stat(src)
    digest = hashlib.sha256()
    copied = 0
    with open(src, "rb") as fin, open(dst, "xb") as fout:
        while True:
            job.step()
            chunk = fin.read(_CHUNK)
            if not chunk:
                break
            if copied + len(chunk) > before.st_size:
                # Arquivo ainda sendo gravado: sem este limite a leitura não acaba.
                raise LibraryError(
                    f"{os.path.basename(src)} mudou durante a cópia. Tente de novo."
                )
            fout.write(chunk)
            digest.update(chunk)
            copied += len(chunk)
            job.step()
            tracker.add_bytes(len(chunk))
            tracker.tick()
        fout.flush()
        os.fsync(fout.fileno())
    after = os.stat(src)
    if copied != before.st_size or (before.st_size, before.st_mtime_ns) != (
        after.st_size,
        after.st_mtime_ns,
    ):
        raise LibraryError(f"{os.path.basename(src)} mudou durante a cópia. Tente de novo.")
    if _sha256_file(dst) != digest.hexdigest():
        raise LibraryError(f"A cópia de {os.path.basename(src)} não conferiu.")
    job.step()


class _LocalFile:
    """Arquivo de pasta local ou NAS montado para ``library_store.pull``."""

    retries = 0

    def __init__(self, owner: str, path: str) -> None:
        self.path = path
        self.name = os.path.basename(path)
        self.ident = f"{owner}:{path}"

    def stat(self) -> tuple[int, str]:
        st = os.stat(self.path)
        return st.st_size, str(st.st_mtime_ns)

    def open_at(self, offset: int) -> tuple[BinaryIO, int]:
        f = open(self.path, "rb")  # noqa: SIM115 — fechado por quem recebe
        f.seek(offset)
        return f, offset


def _safe_name(name: str) -> str:
    """Nome vindo do servidor, válido em qualquer sistema (``:`` no Windows cria um stream)."""
    clean = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in name).rstrip(" .")
    stem = clean.split(".", 1)[0].upper()
    reserved = {"CON", "PRN", "AUX", "NUL"} | {f"{d}{n}" for d in ("COM", "LPT") for n in range(1, 10)}
    return f"_{clean}" if stem in reserved or not clean else clean


def _plan_local(
    owner: str, root: str, items: list[_Item], mount_path: str, job: _Job
) -> list[tuple[Optional[str], int, list[Any]]]:
    """Por jogo: caminho direto (dispensa cópia) ou None, bytes e arquivos a copiar."""
    root_real = os.path.realpath(root)
    if not os.path.isdir(root_real):
        raise LibraryError("A pasta não está acessível. Confira se o NAS está conectado.")
    mount_real = os.path.realpath(mount_path)
    if _inside(mount_real, root_real):
        raise LibraryError("Esta pasta fica no próprio cartão. Escolha uma do computador ou NAS.")
    plan: list[tuple[Optional[str], int, list[Any]]] = []
    for item in items:
        job.step()
        src = os.path.join(root_real, *item.rel.split("/"))
        if _inside(mount_real, src):
            raise LibraryError(f"{os.path.basename(src)} já está no cartão.")
        if os.path.islink(src) or not _inside(root_real, src) or not os.path.isfile(src):
            raise LibraryError(
                f"{os.path.basename(item.rel)} não está mais na pasta. Atualize a lista."
            )
        if _on_system_disk(src):
            plan.append((src, 0, []))
            continue
        folder = os.path.dirname(src)
        paths = [src]
        for name in item.companions:
            p = os.path.join(folder, name)
            if os.path.isfile(p) and not os.path.islink(p):
                paths.append(p)
        plan.append(
            (None, sum(os.path.getsize(p) for p in paths), [_LocalFile(owner, p) for p in paths])
        )
    return plan


def _plan_remote(
    owner: str, client: Any, items: list[_Item], job: _Job
) -> list[tuple[Optional[str], int, list[Any]]]:
    from core.webdav import RemoteFile

    plan: list[tuple[Optional[str], int, list[Any]]] = []
    for item in items:
        folder = item.rel.rpartition("/")[0]
        rels = [item.rel, *(f"{folder}/{n}" if folder else n for n in item.companions)]
        files = [RemoteFile(client, owner, r, job.step) for r in rels]
        # Tamanho de agora, saves inclusive: o da lista pode estar velho.
        plan.append((None, sum(f.stat()[0] for f in files), files))
    return plan


def _fetch(
    plan: list[tuple[Optional[str], int, list[Any]]],
    cache_bytes: int,
    job: _Job,
    tracker: ProgressTracker,
) -> tuple[Optional[str], list[str]]:
    if all(direct for direct, _size, _files in plan):
        return None, [direct for direct, _size, _files in plan if direct]
    need = sum(size for _direct, size, _files in plan)
    staging = job.staging = _new_staging()
    try:
        if shutil.disk_usage(staging).free < need + _MIN_FREE_BYTES:
            # As cópias guardadas cedem lugar antes de recusar o pedido.
            library_store.trim(CACHE_DIR, 0)
        if shutil.disk_usage(staging).free < need + _MIN_FREE_BYTES:
            raise LibraryError(
                f"Falta espaço no computador para a cópia temporária (~{need / 1024**2:.0f} MB). "
                "Escolha menos jogos."
            )
        tracker.set_totals(items=len(plan), bytes=need)
        ready = []
        for n, (direct, _size, files) in enumerate(plan):
            job.step()
            if direct:
                ready.append(direct)
                tracker.advance_item(label=os.path.basename(direct))
                continue
            # Uma pasta por jogo: nomes iguais em pastas diferentes não colidem.
            folder = os.path.join(staging, str(n))
            os.mkdir(folder)
            tracker.set_label(files[0].name)
            for f in files:
                before = tracker.bytes_done

                def progress(done: int, before: int = before) -> None:
                    # Pode recuar quando o arquivo recomeça do zero.
                    delta = before + done - tracker.bytes_done
                    if delta < 0:
                        tracker.bytes_done += delta
                    tracker.add_bytes(delta)
                    tracker.tick()

                library_store.pull(
                    f,
                    os.path.join(folder, _safe_name(f.name)),
                    os.path.dirname(staging),
                    keep=cache_bytes > 0,
                    step=job.step,
                    progress=progress,
                )
            library_store.trim(CACHE_DIR, cache_bytes)
            ready.append(os.path.join(folder, _safe_name(files[0].name)))
            tracker.advance_item(label=files[0].name)
        return staging, ready
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def fetch_items(
    source_id: str, item_ids: list[str], mount_path: str, target: str
) -> dict[str, Any]:
    """Deixa os jogos escolhidos prontos para importar. Devolve o token do lote."""
    if target not in TARGETS:
        raise LibraryError("Destino inválido.")
    source = _source(source_id)
    with _STATE_LOCK:
        cache_bytes = _load_store()["cache_gb"] * 1024**3
        known = _index.get(source_id)
    if known is None:
        raise LibraryError("Atualize a lista de jogos da pasta antes de copiar.")
    ids = list(dict.fromkeys(i for i in item_ids if isinstance(i, str)))
    if not ids:
        raise LibraryError("Nenhum jogo selecionado.")
    if len(ids) > MAX_BATCH_ITEMS:
        raise LibraryError(f"Escolha no máximo {MAX_BATCH_ITEMS} jogos por vez.")
    items = [known[i] for i in ids if i in known and target in known[i].targets]
    if len(items) != len(ids):
        raise LibraryError("A lista de jogos mudou. Atualize e escolha de novo.")

    client = _client(source) if "url" in source else None
    if client is None:
        remember_network_mounts(force=True)
    _clean_stale_staging()
    tracker = ProgressTracker(
        "library_fetch", label="Preparando a cópia…", total_items=len(items)
    )
    tracker.tick(force=True)

    def work(job: _Job) -> str:
        plan = (
            _plan_remote(source_id, client, items, job)
            if client
            else _plan_local(source_id, source["path"], items, mount_path, job)
        )
        staging, paths = _fetch(plan, cache_bytes, job, tracker)
        token = uuid.uuid4().hex
        # Registrar e conferir a desistência no mesmo lock: se quem esperava já
        # saiu, ninguém liberaria este lote.
        with _STATE_LOCK:
            if not job.abort.is_set():
                _batches[token] = (staging, paths)
                return token
        if staging:
            shutil.rmtree(staging, ignore_errors=True)
        raise OperationCancelled()

    token = None
    try:
        token = _run_remote(source_id, work) if client else _run(work)
    except SourceOffline as e:
        if not cache_bytes:
            raise
        raise SourceOffline(f"{e} Copie de novo para continuar de onde parou.") from e
    finally:
        tracker.finish("Arquivos prontos" if token else "Cópia interrompida")
    return {"token": f"{BATCH_PREFIX}{token}", "count": len(items)}


def resolve_batch(token: str) -> list[str]:
    """Caminhos de um lote; lista vazia se o token não existe."""
    with _STATE_LOCK:
        batch = _batches.get(token.removeprefix(BATCH_PREFIX))
        return list(batch[1]) if batch else []


def release_batch(token: str) -> None:
    """Apaga a cópia temporária do lote (nunca os arquivos da fonte)."""
    with _STATE_LOCK:
        batch = _batches.pop(token.removeprefix(BATCH_PREFIX), None)
    if batch and batch[0]:
        shutil.rmtree(batch[0], ignore_errors=True)


def shutdown() -> None:
    """Fechamento da janela: desiste da leitura e apaga as cópias temporárias."""
    with _STATE_LOCK:
        jobs = list(_live)
        for job in jobs:
            job.abort.set()
    end = time.monotonic() + _SHUTDOWN_WAIT_SEC
    for job in jobs:
        job.done.wait(max(0.0, end - time.monotonic()))
    for job in jobs:
        if job.proc is not None and job.proc.poll() is None:
            job.proc.kill()
            try:
                job.proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
        if job.staging and not job.done.is_set():
            shutil.rmtree(job.staging, ignore_errors=True)
    with _STATE_LOCK:
        tokens = list(_batches)
    for token in tokens:
        release_batch(token)


def error_text(e: BaseException) -> str:
    from core.webdav import WebDavError

    return redact_text(e) if isinstance(e, (LibraryError, WebDavError, OperationCancelled)) else (
        "Falha inesperada na biblioteca."
    )
