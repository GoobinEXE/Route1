"""Extração segura de ROMs a partir de .zip / .7z para importação."""

from __future__ import annotations

import os
import shutil
import tempfile
import zipfile
from typing import Any, Callable, Iterable, Optional

from core.cache import CACHE_DIR, ensure_cache_dir
from core.privacy import redact_text
from core.progress import OperationCancelled
from core.twilight import _audit_extracted_tree, _is_safe_archive_member

ARCHIVE_EXTS = frozenset({".zip", ".7z", ".7zip"})
_MAX_ROMS_PER_ARCHIVE = 200
_MAX_ARCHIVE_BYTES = 4 * 1024 * 1024 * 1024  # 4 GiB
# Limite do conteúdo descompactado: um .zip de poucos KB pode declarar terabytes.
_MAX_EXTRACTED_BYTES = 4 * 1024**3
_EXTRACT_MARGIN_BYTES = 64 * 1024**2

_RAR_MAGIC = b"Rar!"
RAR_MESSAGE = (
    "Arquivos .rar não são abertos diretamente pelo app. "
    "Extraia o jogo e importe o arquivo solto ou em .zip/.7z."
)


def is_archive_path(path: str) -> bool:
    low = (path or "").lower()
    if low.endswith(".7zip"):
        return True
    return os.path.splitext(low)[1] in ARCHIVE_EXTS


def _archive_kind(path: str) -> Optional[str]:
    low = (path or "").lower()
    if low.endswith(".7zip") or low.endswith(".7z"):
        return "7z"
    if low.endswith(".zip"):
        return "zip"
    return None


def _is_rar(path: str) -> bool:
    """True para .rar, inclusive renomeado para outra extensão."""
    if path.lower().endswith(".rar"):
        return True
    try:
        with open(path, "rb") as f:
            return f.read(len(_RAR_MAGIC)) == _RAR_MAGIC
    except OSError:
        return False


def _check_extracted_size(total: int, tmp: str) -> None:
    """Recusa antes de extrair o que passa do limite ou não cabe no computador."""
    if total > _MAX_EXTRACTED_BYTES:
        raise RuntimeError(
            "O conteúdo descompactado passa do limite de "
            f"{_MAX_EXTRACTED_BYTES / 1024**3:.0f} GB. "
            "Extraia o jogo no computador e importe o arquivo solto."
        )
    need = total + _EXTRACT_MARGIN_BYTES
    if shutil.disk_usage(tmp).free < need:
        raise RuntimeError(
            "Não há espaço livre no computador para descompactar o arquivo "
            f"(precisa de ~{need / 1024**2:.0f} MB)."
        )


def _forged_size_error() -> RuntimeError:
    return RuntimeError(
        "O arquivo descompacta mais dados do que declara e foi recusado."
    )


def _collect_roms_under(
    root: str, allowed_exts: frozenset[str], *, limit: int
) -> list[str]:
    out: list[str] = []
    root_real = os.path.realpath(root)
    for walk_root, dirs, files in os.walk(root):
        # Evitar lixo de SO / macOS
        dirs[:] = [
            d
            for d in dirs
            if d not in (".", "..", "__MACOSX", ".DS_Store") and not d.startswith(".")
        ]
        for name in files:
            if name.startswith(".") or name.startswith("._"):
                continue
            full = os.path.join(walk_root, name)
            try:
                if os.path.islink(full) or not os.path.isfile(full):
                    continue
                real = os.path.realpath(full)
                if os.path.commonpath([root_real, real]) != root_real:
                    continue
            except (OSError, ValueError):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in allowed_exts:
                continue
            out.append(real)
            if len(out) >= limit:
                return out
    return out


def _extract_zip_safe(
    archive_path: str, tmp: str, cancel_check: Optional[Callable[[], None]] = None
) -> None:
    with zipfile.ZipFile(archive_path, "r") as zf:
        members = zf.infolist()
        for info in members:
            name = info.filename
            if not _is_safe_archive_member(name, tmp):
                raise RuntimeError(
                    f"Arquivo zip rejeitado (caminho inseguro): {name!r}"
                )
            if info.is_dir():
                continue
            # Symlinks / atributos Unix
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise RuntimeError(f"Symlink rejeitado na extração: {name!r}")
        declared = sum(info.file_size for info in members if not info.is_dir())
        _check_extracted_size(declared, tmp)
        written = 0
        for info in members:
            if cancel_check is not None:
                cancel_check()
            target = zf.extract(info, path=tmp)
            if info.is_dir():
                continue
            written += os.path.getsize(target)
            if written > declared:
                raise _forged_size_error()
    _audit_extracted_tree(tmp)


def _extract_7z_safe(archive_path: str, tmp: str) -> None:
    try:
        import py7zr
        from py7zr.exceptions import DecompressionBombError
    except ImportError as e:
        raise RuntimeError(
            "Pacote py7zr não instalado. Execute: pip install -r requirements.txt"
        ) from e

    with py7zr.SevenZipFile(archive_path, mode="r") as archive:
        members = archive.list()
    for info in members:
        if not _is_safe_archive_member(info.filename, tmp):
            raise RuntimeError(
                f"Arquivo 7z rejeitado (caminho inseguro): {info.filename!r}"
            )
        if info.is_symlink:
            raise RuntimeError(f"Symlink rejeitado na extração: {info.filename!r}")
    declared = sum(max(0, int(i.uncompressed or 0)) for i in members if not i.is_directory)
    _check_extracted_size(declared, tmp)
    # O próprio py7zr conta os bytes que grava e para no limite.
    with py7zr.SevenZipFile(archive_path, mode="r", max_extract_size=declared) as archive:
        try:
            archive.extractall(path=tmp)
        except DecompressionBombError as e:
            raise _forged_size_error() from e
    _audit_extracted_tree(tmp)


def _extract_archive(
    archive_path: str,
    tmp: str,
    kind: str,
    cancel_check: Optional[Callable[[], None]] = None,
) -> None:
    if kind == "zip":
        _extract_zip_safe(archive_path, tmp, cancel_check)
    elif kind == "7z":
        _extract_7z_safe(archive_path, tmp)
    else:
        raise RuntimeError(f"Formato de arquivo não suportado: {kind}")


def expand_rom_sources(
    paths: Iterable[str],
    allowed_exts: Iterable[str],
    *,
    max_roms_per_archive: int = _MAX_ROMS_PER_ARCHIVE,
    cancel_check: Optional[Callable[[], None]] = None,
) -> tuple[list[str], list[str], dict[str, Any]]:
    """
    Expande ROMs soltas e compactados (.zip/.7z) para paths absolutos de ROM.
    ``.rar`` é recusado com uma mensagem em ``errors``.

    Retorna (rom_paths, errors, stats). Staging temporário é limpo no fim;
    os paths devolvidos são cópias sob um staging compartilhado que o caller
    deve usar imediatamente (ainda válido até cleanup do contexto).

    Nota: o staging vive até ``cleanup_expand_staging(stats)`` ou GC do
    TemporaryDirectory salvo em stats[\"_staging_dirs\"].

    ``cancel_check`` é chamado entre arquivos e entre membros de .zip; se
    levantar OperationCancelled, o staging é limpo antes de propagar.
    """
    allowed = frozenset(
        e.lower() if e.startswith(".") else f".{e.lower()}" for e in allowed_exts
    )
    rom_paths: list[str] = []
    errors: list[str] = []
    stats: dict[str, Any] = {
        "archives": 0,
        "direct": 0,
        "extracted_roms": 0,
        "_staging_dirs": [],
    }
    try:
        max_n = int(max_roms_per_archive)
    except (TypeError, ValueError):
        max_n = _MAX_ROMS_PER_ARCHIVE
    if max_n < 1:
        max_n = 1

    staging_parent = None
    try:
        ensure_cache_dir()
        staging_parent = CACHE_DIR
    except OSError:
        staging_parent = None
    try:
        staging_root = tempfile.mkdtemp(
            prefix="rom_import_", dir=staging_parent
        )
    except OSError:
        staging_root = tempfile.mkdtemp(prefix="rom_import_")
    stats["_staging_dirs"].append(staging_root)

    seen: set[str] = set()

    def _add_rom(path: str) -> None:
        real = os.path.realpath(path)
        if real in seen:
            return
        seen.add(real)
        rom_paths.append(real)

    for raw in paths:
        if cancel_check is not None:
            try:
                cancel_check()
            except OperationCancelled:
                cleanup_expand_staging(stats)
                raise
        if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
            continue
        src = os.path.realpath(os.path.expanduser(raw.strip()))
        if not os.path.isfile(src):
            errors.append(f"Inexistente: {redact_text(src)}")
            continue
        try:
            size = os.path.getsize(src)
        except OSError:
            errors.append(f"Inacessível: {redact_text(src)}")
            continue

        if _is_rar(src):
            errors.append(f"{os.path.basename(src)}: {RAR_MESSAGE}")
            continue

        kind = _archive_kind(src)
        if kind is None:
            ext = os.path.splitext(src)[1].lower()
            if ext not in allowed:
                errors.append(f"Extensão não suportada: {os.path.basename(src)}")
                continue
            _add_rom(src)
            stats["direct"] += 1
            continue

        if size > _MAX_ARCHIVE_BYTES:
            errors.append(f"Arquivo grande demais: {os.path.basename(src)}")
            continue

        stats["archives"] += 1
        tmp = tempfile.mkdtemp(prefix=f"arc_{kind}_", dir=staging_root)
        try:
            _extract_archive(src, tmp, kind, cancel_check)
            if cancel_check is not None:
                cancel_check()
        except OperationCancelled:
            cleanup_expand_staging(stats)
            raise
        except Exception as e:
            # Devolve já o espaço: os próximos compactados do lote precisam dele.
            shutil.rmtree(tmp, ignore_errors=True)
            errors.append(
                f"{os.path.basename(src)}: {redact_text(e)}"
            )
            continue
        found = _collect_roms_under(tmp, allowed, limit=max_n)
        if not found:
            errors.append(
                f"Sem ROMs válidas em {os.path.basename(src)}"
            )
            continue
        for rom in found:
            _add_rom(rom)
            stats["extracted_roms"] += 1
        if len(found) >= max_n:
            errors.append(
                f"{os.path.basename(src)}: limite de {max_n} ROMs por arquivo."
            )

    stats["roms"] = len(rom_paths)
    return rom_paths, errors, stats


def cleanup_expand_staging(stats: Optional[dict[str, Any]]) -> None:
    """Remove staging criado por expand_rom_sources."""
    if not isinstance(stats, dict):
        return
    dirs = stats.pop("_staging_dirs", None) or []
    allow_roots = []
    try:
        allow_roots.append(os.path.realpath(CACHE_DIR))
    except OSError:
        pass
    try:
        allow_roots.append(os.path.realpath(tempfile.gettempdir()))
    except OSError:
        pass
    for d in dirs:
        if not isinstance(d, str) or not d or not os.path.isdir(d):
            continue
        try:
            real = os.path.realpath(d)
            if not any(
                os.path.commonpath([root, real]) == root for root in allow_roots
            ):
                continue
            if "rom_import_" not in os.path.basename(real):
                continue
            shutil.rmtree(real, ignore_errors=True)
        except (OSError, ValueError):
            pass
