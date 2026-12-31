"""I/O seguro no cartão SD: cópia verificada, sync e preflight."""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
from dataclasses import dataclass
from typing import Callable, Optional

from core.disks import get_mounted_drives, _normalize_mount
from core.logging_util import emit_log

_WRITE_TEST_NAME = ".route_1_kit_write_test"

# Aceitos na checagem genérica. As preparações de DSi, DSPico e flashcard pedem
# ``fat32_only``: o guia oficial (dsi.cfw.guide) exige FAT32 e recusa exFAT.
_ALLOWED_FS = {
    "fat",
    "fat16",
    "fat32",
    "vfat",
    "msdos",
    "ms-dos",
    "exfat",
    "msdos_fat",
}


def sync_volume(mount_path: str) -> bool:
    """Força flush dos dados para o meio físico.

    Devolve False se o sistema recusou o pedido. True significa que o pedido foi
    aceito; não prova que o cartão guardou os dados.
    """
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            GENERIC_READ = 0x80000000
            GENERIC_WRITE = 0x40000000
            FILE_SHARE_READ = 0x00000001
            FILE_SHARE_WRITE = 0x00000002
            OPEN_EXISTING = 3
            letter = mount_path.rstrip("\\/")
            if len(letter) < 2 or letter[1] != ":":
                return False
            path = f"\\\\.\\{letter[0]}:"
            kernel32 = ctypes.windll.kernel32
            CreateFileW = kernel32.CreateFileW
            CreateFileW.argtypes = [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.LPVOID,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.HANDLE,
            ]
            CreateFileW.restype = wintypes.HANDLE
            # Sem argtypes, o ctypes converte o HANDLE para int de 32 bits.
            FlushFileBuffers = kernel32.FlushFileBuffers
            FlushFileBuffers.argtypes = [wintypes.HANDLE]
            FlushFileBuffers.restype = wintypes.BOOL
            CloseHandle = kernel32.CloseHandle
            CloseHandle.argtypes = [wintypes.HANDLE]
            CloseHandle.restype = wintypes.BOOL
            handle = CreateFileW(
                path,
                GENERIC_READ | GENERIC_WRITE,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if handle is None or handle == wintypes.HANDLE(-1).value:
                return False
            try:
                return bool(FlushFileBuffers(handle))
            finally:
                CloseHandle(handle)
        except Exception:
            return False

    if sys.platform == "darwin" and _macos_sync_volume(mount_path):
        return True
    try:
        os.sync()
        return True
    except (AttributeError, OSError):
        return False


def _macos_sync_volume(mount_path: str) -> bool:
    """
    Espera o volume terminar de gravar. O os.sync() do macOS só agenda a gravação:
    um cartão puxado logo depois podia voltar com o diretório antigo.
    """
    try:
        import ctypes

        fn = ctypes.CDLL(None).sync_volume_np
        fn.argtypes = [ctypes.c_char_p, ctypes.c_int]
        fn.restype = ctypes.c_int
        full_sync, wait = 0x01, 0x02
        return fn(os.fsencode(mount_path), full_sync | wait) == 0
    except (AttributeError, OSError, ValueError, TypeError):
        return False


def uncache_fd(fd: int) -> None:
    """Pede ao sistema para não guardar em cache o que passar por ``fd``.

    Sem isso, a releitura logo após a gravação pode sair da memória e aprovar um
    cartão que não guardou os dados. Best-effort: o Windows não tem equivalente
    para um descritor já aberto, e o controlador do cartão tem cache próprio.
    """
    try:
        if sys.platform == "darwin":
            import fcntl

            fcntl.fcntl(fd, getattr(fcntl, "F_NOCACHE", 48), 1)
        elif hasattr(os, "posix_fadvise"):
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    except (OSError, ValueError):
        pass


def flush_fd(fd: int) -> None:
    """fsync que, no macOS, também pede ao dispositivo para esvaziar o cache dele."""
    if sys.platform == "darwin":
        import fcntl

        try:
            fcntl.fcntl(fd, getattr(fcntl, "F_FULLFSYNC", 51))
            return
        except OSError:
            pass  # sistema de arquivos sem suporte: usar o fsync comum
    os.fsync(fd)


def sha256_from_media(
    path: str, cancel_check: Optional[Callable[[], None]] = None
) -> str:
    """SHA-256 de um arquivo do cartão, evitando o cache do sistema quando dá."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        uncache_fd(f.fileno())
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            if cancel_check is not None:
                cancel_check()
            h.update(chunk)
    return h.hexdigest()


def copy_verified(
    src: str,
    dst: str,
    expected_sha256: Optional[str] = None,
    log_callback=None,
    cancel_check: Optional[Callable[[], None]] = None,
) -> str:
    """
    Copia src → dst de forma atômica e verifica SHA-256 no parcial
    *antes* do replace — assim um destino já existente nunca é destruído
    se a integridade falhar.
    Em falha remove apenas o `.partial`. Retorna o digest SHA-256.

    ``cancel_check`` é chamado a cada bloco e antes de promover, como em
    ``copy_fast``.
    """
    if not os.path.isfile(src):
        raise FileNotFoundError(f"Origem inexistente: {src}")

    if expected_sha256 is None:
        expected_sha256 = sha256_from_media(src, cancel_check)
    expected_sha256 = expected_sha256.lower()

    parent = os.path.dirname(dst) or "."
    os.makedirs(parent, exist_ok=True)
    partial = f"{dst}.partial"
    try:
        with open(src, "rb") as fin, open(partial, "wb") as fout:
            uncache_fd(fout.fileno())
            while True:
                if cancel_check is not None:
                    cancel_check()
                chunk = fin.read(1024 * 1024)
                if not chunk:
                    break
                fout.write(chunk)
            fout.flush()
            flush_fd(fout.fileno())
        # Verificar o parcial antes de promover — preserva dst antigo em mismatch.
        actual = sha256_from_media(partial, cancel_check)
        if actual != expected_sha256:
            raise RuntimeError(
                f"Integridade pós-cópia falhou em {dst}: "
                f"esperado {expected_sha256[:12]}…, obtido {actual[:12]}…"
            )
        os.replace(partial, dst)
        emit_log(log_callback, f"✅ Verificado no SD: {os.path.basename(dst)}")
        return actual
    except Exception:
        if os.path.exists(partial):
            try:
                os.remove(partial)
            except OSError:
                pass
        raise


def copy_fast(
    src: str,
    dst: str,
    log_callback=None,
    chunk_size: int = 8 * 1024 * 1024,
    cancel_check: Optional[Callable[[], None]] = None,
) -> int:
    """
    Cópia rápida atómica (.partial → replace) com verificação de tamanho.
    Preferível a copy_verified para ROMs grandes (sem SHA-256 completo).
    Retorna o tamanho em bytes.

    ``cancel_check`` é chamado antes de cada bloco e antes de promover; se
    levantar, o ``.partial`` é removido e o destino fica como estava.
    """
    if not os.path.isfile(src):
        raise FileNotFoundError(f"Origem inexistente: {src}")

    src_size = os.path.getsize(src)
    parent = os.path.dirname(dst) or "."
    os.makedirs(parent, exist_ok=True)
    partial = f"{dst}.partial"
    try:
        with open(src, "rb") as fin, open(partial, "wb") as fout:
            while True:
                if cancel_check is not None:
                    cancel_check()
                chunk = fin.read(chunk_size)
                if not chunk:
                    break
                fout.write(chunk)
            fout.flush()
            os.fsync(fout.fileno())
        partial_size = os.path.getsize(partial)
        if partial_size != src_size:
            raise RuntimeError(
                f"Tamanho pós-cópia não coincide em {os.path.basename(dst)}: "
                f"esperado {src_size}, obtido {partial_size}"
            )
        if cancel_check is not None:
            cancel_check()
        os.replace(partial, dst)
        return src_size
    except Exception:
        if os.path.exists(partial):
            try:
                os.remove(partial)
            except OSError:
                pass  # best-effort cleanup do parcial
        raise


def copytree_verified(src_dir: str, dst_dir: str, log_callback=None) -> int:
    """Copia árvore de arquivos com verificação SHA-256 por arquivo. Retorna contagem."""
    count = 0
    for root, _dirs, files in os.walk(src_dir):
        rel = os.path.relpath(root, src_dir)
        target_root = dst_dir if rel == "." else os.path.join(dst_dir, rel)
        os.makedirs(target_root, exist_ok=True)
        for name in files:
            if name.startswith("._") or name == ".DS_Store":
                continue
            s = os.path.join(root, name)
            d = os.path.join(target_root, name)
            copy_verified(s, d, log_callback=log_callback)
            count += 1
    return count


@dataclass(frozen=True)
class RollbackFailure:
    """Ação de rollback que falhou. ``backup`` é o original que ficou guardado."""

    error: str
    target: str = ""
    backup: str = ""


class _UndoError(Exception):
    def __init__(self, failure: RollbackFailure) -> None:
        super().__init__(failure.error)
        self.failure = failure


class UndoStack:
    """Lista de ações de rollback (callables sem argumentos), LIFO.

    O backup de um arquivo existente entra só com ``push_restore_file``, depois
    de pronto. Um ``push_remove(bak)`` empilhado antes apagaria a única cópia do
    original quando a restauração falhasse.
    """

    def __init__(self):
        self._actions: list[Callable[[], None]] = []

    def push(self, action: Callable[[], None]) -> None:
        self._actions.append(action)

    def push_remove(self, path: str) -> None:
        """Remove path no rollback se existir (arquivo ou pasta)."""

        def _undo(p=path):
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                elif os.path.lexists(p):
                    os.remove(p)
            except OSError as e:
                raise _UndoError(
                    RollbackFailure(error=str(e.strerror or e), target=p)
                ) from e

        self._actions.append(_undo)

    def push_restore_file(self, bak: str, dst: str) -> None:
        """Devolve ``bak`` ao lugar de ``dst`` no rollback; em falha, mantém ``bak``."""

        def _undo(b=bak, d=dst):
            if not os.path.exists(b):
                if os.path.isdir(os.path.dirname(d)):
                    raise RuntimeError(
                        f"a cópia do original de {os.path.basename(d)} não está mais no cartão"
                    )
                return  # cartão desconectado: quem chama confere o ponto de montagem
            try:
                os.replace(b, d)
            except OSError as e:
                raise _UndoError(
                    RollbackFailure(error=str(e.strerror or e), target=d, backup=b)
                ) from e

        self._actions.append(_undo)

    def rollback(
        self, log_callback=None, mount_path: Optional[str] = None
    ) -> list[RollbackFailure]:
        """Desfaz tudo. A lista devolvida vazia significa que o cartão voltou ao que era."""
        failures: list[RollbackFailure] = []
        while self._actions:
            action = self._actions.pop()
            try:
                action()
            except _UndoError as e:
                failures.append(e.failure)
                name = os.path.basename(e.failure.target)
                if e.failure.backup:
                    emit_log(
                        log_callback,
                        f"⚠️ Não foi possível restaurar {name}: {e.failure.error}. O "
                        f"original está em {os.path.basename(e.failure.backup)}, na mesma pasta.",
                    )
                else:
                    emit_log(
                        log_callback,
                        f"⚠️ Não foi possível remover {name}: {e.failure.error}.",
                    )
            except Exception as e:
                failures.append(RollbackFailure(error=str(e)))
                emit_log(log_callback, f"⚠️ Restauração incompleta: {e}")
        if mount_path:
            try:
                sync_volume(mount_path)
            except Exception:
                pass  # best-effort: flush após reverter o cartão
        return failures

    def rollback_error(
        self,
        error: Exception,
        log_callback=None,
        mount_path: Optional[str] = None,
    ) -> Exception:
        """Desfaz tudo e devolve o erro a informar.

        É o próprio ``error`` quando o cartão voltou ao que era. Se algo ficou para
        trás, a mensagem diz o quê, e um cancelamento continua sendo cancelamento.
        """
        from core.progress import OperationCancelled

        gone = bool(mount_path) and not os.path.isdir(str(mount_path))
        failures = self.rollback(log_callback, mount_path=mount_path)
        kept = [
            f"{os.path.basename(f.target)} (original em {os.path.basename(f.backup)})"
            for f in failures
            if f.backup
        ]
        left = [os.path.basename(f.target) for f in failures if f.target and not f.backup]
        notes = []
        if gone:
            # Sem o cartão, as ações não encontram nada e não acusam falha.
            notes.append(
                "O cartão foi desconectado antes de o app desfazer a gravação: reconecte-o "
                "e repita a operação."
            )
        if kept:
            notes.append(
                f"Não voltaram ao lugar: {_short_list(kept)}. Não apague os originais; "
                "no computador, renomeie-os para o nome de antes."
            )
        if left:
            notes.append(f"Não foi possível remover: {_short_list(left)}.")
        if failures and not (kept or left):
            notes.append("Parte da gravação não pôde ser desfeita. Veja a Atividade.")
        if not notes:
            return error
        text = " ".join([str(error).strip(), *notes]).strip()
        kind = OperationCancelled if isinstance(error, OperationCancelled) else RuntimeError
        wrapped = kind(text)
        wrapped.__cause__ = error
        return wrapped


def _short_list(names: list[str], limit: int = 5) -> str:
    extra = len(names) - limit
    text = ", ".join(names[:limit])
    return f"{text} e mais {extra}" if extra > 0 else text


def preflight(
    mount_path: str,
    *,
    min_free_mb: int = 32,
    require_fat: bool = True,
    fat32_only: bool = False,
    for_format: bool = False,
) -> tuple[bool, str, Optional[dict]]:
    """
    Checagens antes de escrever no cartão.
    Retorna (ok, mensagem, drive_entry ou None).

    ``for_format`` confere só a unidade: um cartão cheio ou com o sistema de
    arquivos danificado é justamente o que precisa ser formatado.
    """
    target = _normalize_mount(mount_path)
    if not target or not os.path.exists(mount_path):
        return False, "Caminho do cartão inexistente.", None

    # Recusar raiz do sistema / home
    forbidden = {"/", "/System", "/Users", os.path.expanduser("~")}
    if sys.platform == "win32":
        forbidden |= {"C:\\", "C:/"}
    if target in {_normalize_mount(p) for p in forbidden if p}:
        return False, "Caminho do sistema recusado.", None

    drive = None
    for d in get_mounted_drives():
        if _normalize_mount(d.get("mount_path", "")) == target:
            drive = d
            break

    if not drive:
        return (
            False,
            "Unidade não reconhecida como volume removível/USB/SD.",
            None,
        )
    if not drive.get("is_removable"):
        return (
            False,
            "Unidade listada mas não marcada como removível — operação recusada.",
            drive,
        )

    if for_format:
        return True, "ok", drive

    if require_fat:
        fs = (drive.get("fs_type") or "").lower().replace(" ", "_")
        if fat32_only and "exfat" in fs:
            return (
                False,
                "Este cartão está em exFAT, e o console só lê FAT32. "
                "Formate em FAT32 na tela Manutenção antes de gravar.",
                drive,
            )
        # Aceitar "Desconhecido" se o SO não reportou; ainda assim testamos escrita
        if fs and fs not in ("desconhecido", "unknown") and fs not in _ALLOWED_FS:
            # Alguns macOS reportam "MS-DOS (FAT32)" etc.
            normalized = fs.replace("(", "").replace(")", "").replace("-", "")
            aliases = {
                "msdosfat32": True,
                "msdosfat16": True,
                "msdosfat": True,
                "dos_fat_32": True,
            }
            ok_fs = any(tok in fs for tok in ("fat", "exfat", "msdos", "vfat"))
            if not ok_fs and not aliases.get(normalized):
                return (
                    False,
                    f"Sistema de arquivos '{drive.get('fs_type')}' não é FAT/exFAT. "
                    "Formate o cartão em FAT32 antes de continuar.",
                    drive,
                )

    free_gb = drive.get("free_size_gb") or 0
    try:
        free_gb_f = float(free_gb)
    except (TypeError, ValueError):
        free_gb_f = 0.0
    if free_gb_f * 1024 < min_free_mb:
        # A listagem de discos pode vir sem o valor: medir de novo antes de recusar.
        # shutil.disk_usage funciona no Windows, onde os.statvfs não existe.
        try:
            free_bytes = shutil.disk_usage(mount_path).free
        except OSError:
            return False, "Não foi possível ler o espaço livre do cartão.", drive
        if free_bytes < min_free_mb * 1024 * 1024:
            return (
                False,
                f"Espaço livre insuficiente (precisa de ~{min_free_mb} MB).",
                drive,
            )

    # Teste de escrita
    test_path = os.path.join(mount_path, _WRITE_TEST_NAME)
    write_err = None
    try:
        with open(test_path, "wb") as f:
            f.write(b"ok")
            f.flush()
            os.fsync(f.fileno())
    except OSError as e:
        write_err = e
    finally:
        # Sempre tentar remover o arquivo de teste (mesmo se fsync falhou).
        try:
            if os.path.exists(test_path):
                os.remove(test_path)
        except OSError:
            pass  # best-effort cleanup do probe

    if write_err is not None:
        return False, f"Cartão não gravável: {write_err}", drive
    if os.path.exists(test_path):
        return False, "Cartão não gravável: não foi possível limpar arquivo de teste.", drive

    return True, "ok", drive
