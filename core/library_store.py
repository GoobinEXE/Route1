"""Cópias guardadas da biblioteca: retomada de cópia interrompida e limite de espaço.

Cada arquivo é gravado em blocos. Depois que um bloco chega ao disco, o SHA-256
dele vai para um arquivo ``.sum``. Ao retomar, só valem os blocos que ainda
conferem; o resto é copiado de novo.

O nome no armazenamento inclui tamanho e versão (data ou ETag) da origem. Se o
arquivo mudar, o nome muda junto e a cópia começa do zero.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, BinaryIO, Callable, Iterator, Protocol

STORE_DIR = "library_cache"
BLOCK = 4 * 1024 * 1024
_CHUNK = 512 * 1024
_DIGEST = 32
_RETRY_WAIT_SEC = 2.0

_lock = threading.Lock()
# Cópias em uso. Uma leitura presa em um NAS que caiu continua dona da sua até acordar.
_active: set[str] = set()


class SourceLost(Exception):
    """A origem parou de responder no meio; o que já foi copiado vale."""


class SourceChanged(Exception):
    """O arquivo da origem mudou durante a cópia."""


class SourceFile(Protocol):
    name: str
    ident: str
    retries: int

    def stat(self) -> tuple[int, str]:
        """Tamanho e versão. Versão vazia: a origem não informa, então não há retomada."""

    def open_at(self, offset: int) -> tuple[BinaryIO, int]:
        """Abre em ``offset``. Devolve também a posição real (0 se não deu para retomar)."""


def _store(root: str) -> str:
    path = os.path.join(root, STORE_DIR)
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def _remove(*paths: str) -> None:
    for p in paths:
        try:
            os.remove(p)
        except OSError:
            pass


@contextmanager
def _claim(root: str, key: str, keep: bool) -> Iterator[str]:
    with _lock:
        if not keep or key in _active:
            key, keep = f"{key}-{uuid.uuid4().hex[:8]}", False
        _active.add(key)
    base = os.path.join(root, STORE_DIR, key)
    try:
        _store(root)  # dentro do try: se falhar, a chave não fica presa
        yield base
    finally:
        if not keep:
            _remove(f"{base}.part", f"{base}.sum", f"{base}.bin")
        with _lock:
            _active.discard(key)


def _valid_bytes(path: str, sums: str, step: Callable[[], None]) -> int:
    """Quantos bytes, do início, ainda batem com os blocos registrados."""
    total = 0
    try:
        with open(path, "rb") as f, open(sums, "rb") as s:
            while len(digest := s.read(_DIGEST)) == _DIGEST:
                step()
                data = f.read(BLOCK)
                if not data or hashlib.sha256(data).digest() != digest:
                    break
                total += len(data)
                if len(data) < BLOCK:
                    break
    except FileNotFoundError:
        return 0
    return total


def _copy_blocks(
    src: SourceFile, base: str, size: int, step: Callable[[], None], progress: Callable[[int], None]
) -> None:
    part, sums = f"{base}.part", f"{base}.sum"
    have = _valid_bytes(part, sums, step)
    if have > size or (have < size and have % BLOCK):
        have = 0
    progress(have)
    if have == size and os.path.exists(part):
        return
    stream, start = src.open_at(have)
    with stream:
        if start != have:
            have = 0
            progress(0)
        with open(part, "ab") as fout, open(sums, "ab") as fsum:
            fout.truncate(have)
            fsum.truncate(have // BLOCK * _DIGEST)
            while have < size:
                digest = hashlib.sha256()
                filled = 0
                want = min(BLOCK, size - have)
                while filled < want:
                    step()
                    chunk = stream.read(min(_CHUNK, want - filled))
                    step()  # quem esperava pode ter desistido durante a leitura
                    if not chunk:
                        raise EOFError
                    fout.write(chunk)
                    digest.update(chunk)
                    filled += len(chunk)
                    progress(have + filled)
                fout.flush()
                os.fsync(fout.fileno())
                fsum.write(digest.digest())
                fsum.flush()
                have += want


def _wait(seconds: float, step: Callable[[], None]) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        step()
        time.sleep(0.05)


def pull(
    src: SourceFile,
    dst: str,
    root: str,
    *,
    keep: bool,
    step: Callable[[], None],
    progress: Callable[[int], None],
) -> None:
    """Deixa ``src`` em ``dst``, aproveitando o que já estiver guardado e conferido.

    ``progress`` recebe o total de bytes prontos deste arquivo.
    """
    for _round in range(2):
        size, version = src.stat()
        raw = json.dumps([src.ident, size, version]).encode("utf-8", "surrogatepass")
        key = f"{src.ident.split(':', 1)[0]}-{hashlib.sha256(raw).hexdigest()[:32]}"
        with _claim(root, key, keep and bool(version)) as base:
            done, part, sums = f"{base}.bin", f"{base}.part", f"{base}.sum"
            if os.path.exists(done):
                if _valid_bytes(done, sums, step) == size:
                    progress(size)
                    _place(done, sums, dst)
                    return
                _remove(done, sums)
            tries = src.retries
            while True:
                try:
                    _copy_blocks(src, base, size, step, progress)
                    break
                except EOFError:
                    if src.stat() != (size, version):
                        break  # encolheu: a comparação abaixo recomeça do zero
                    lost: Exception = SourceLost()
                except SourceLost as e:
                    lost = e
                if tries <= 0:
                    raise SourceLost() from lost
                tries -= 1
                _wait(_RETRY_WAIT_SEC, step)
            if src.stat() != (size, version):
                _remove(part, sums)
                progress(0)
                continue
            if _valid_bytes(part, sums, step) != size:
                _remove(part, sums)
                raise OSError("a cópia não conferiu")
            os.replace(part, done)
            _place(done, sums, dst)
            return
    raise SourceChanged(src.name)


def _place(done: str, sums: str, dst: str) -> None:
    try:
        os.link(done, dst)
        os.utime(done)  # usado agora: sai por último na limpeza
    except OSError:
        # Sem hardlink neste disco: entrega o arquivo em vez de duplicar.
        os.replace(done, dst)
        _remove(sums)


# ------------------------------------------------------------------ limite de espaço


def _entries(root: str) -> list[tuple[float, int, str, list[str]]]:
    """(último uso, bytes, chave, arquivos), do mais antigo ao mais novo."""
    groups: dict[str, list[Any]] = {}
    try:
        with os.scandir(os.path.join(root, STORE_DIR)) as it:
            for e in it:
                stem, ext = os.path.splitext(e.name)
                if ext not in (".bin", ".part", ".sum") or not e.is_file(follow_symlinks=False):
                    continue
                st = e.stat(follow_symlinks=False)
                g = groups.setdefault(stem, [0.0, 0, stem, []])
                g[0], g[1] = max(g[0], st.st_mtime), g[1] + st.st_size
                g[3].append(e.path)
    except OSError:
        return []
    return sorted((tuple(g) for g in groups.values()), key=lambda g: g[0])


def used_bytes(root: str) -> int:
    return sum(e[1] for e in _entries(root))


def trim(root: str, limit: int) -> None:
    """Apaga as cópias usadas há mais tempo até caber em ``limit``."""
    entries = _entries(root)
    total = sum(e[1] for e in entries)
    for _used, size, key, paths in entries:
        if total <= limit:
            return
        with _lock:
            if key in _active:
                continue
            _remove(*paths)
        total -= size


def forget(root: str, owner: str) -> None:
    """Apaga as cópias de uma fonte."""
    for _used, _size, key, paths in _entries(root):
        with _lock:
            if key.startswith(f"{owner}-") and key not in _active:
                _remove(*paths)
