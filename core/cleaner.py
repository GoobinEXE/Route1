import os
import sys
import shutil
import subprocess
from datetime import datetime

from core.logging_util import emit_log
from core.privacy import redact_console_text
from core.progress import OperationCancelled, ProgressTracker, check_cancelled

_BACKUP_IGNORE_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}
_TRASH_DIRS = {".trashes", ".trash"}
_COPY_CHUNK_BYTES = 4 * 1024 * 1024


def _backup_ignore(_dir, names):
    ignored = []
    for n in names:
        if n in _BACKUP_IGNORE_NAMES or n.startswith("._"):
            ignored.append(n)
    return ignored


def _copy_file(src, dst):
    """copy2 em blocos, para o Cancelar valer também no meio de um arquivo grande."""
    check_cancelled()
    if os.path.islink(src):
        return shutil.copy2(src, dst, follow_symlinks=False)
    try:
        with open(src, "rb") as fin, open(dst, "wb") as fout:
            while True:
                check_cancelled()
                chunk = fin.read(_COPY_CHUNK_BYTES)
                if not chunk:
                    break
                fout.write(chunk)
        shutil.copystat(src, dst)
    except OperationCancelled:
        try:
            os.remove(dst)  # nada de arquivo pela metade no backup
        except OSError:
            pass
        raise
    return dst


def clean_macos_metadata(mount_path, log_callback=None):
    """Remove arquivos ocultos do macOS e lixo comum de cartões SD (multiplataforma)."""
    log = lambda msg: emit_log(log_callback, msg)

    log(f"Iniciando limpeza de metadados em {mount_path}...")

    if sys.platform == "darwin":
        try:
            subprocess.run(
                ["dot_clean", mount_path],
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=120,
            )
            log("✅ dot_clean executado com sucesso.")
        except subprocess.TimeoutExpired:
            log("⚠️ Aviso: dot_clean excedeu o tempo limite.")
        except Exception as e:
            log(f"⚠️ Aviso ao rodar dot_clean: {e}")

    deleted_count = 0
    junk_files = {".DS_Store", "Thumbs.db", "desktop.ini"}
    junk_dirs = {".Spotlight-V100", ".fseventsd", ".TemporaryItems"}

    for root, dirs, files in os.walk(mount_path, topdown=False):
        # A lixeira do cartão guarda arquivos do usuário: nada dentro dela é tocado.
        parts = os.path.relpath(root, mount_path).split(os.sep)
        if any(part.lower() in _TRASH_DIRS for part in parts):
            continue
        for f in files:
            if f.startswith("._") or f in junk_files:
                p = os.path.join(root, f)
                try:
                    os.remove(p)
                    deleted_count += 1
                except Exception:
                    pass
        for d in dirs:
            if d in junk_dirs:
                p = os.path.join(root, d)
                if d == ".fseventsd":
                    try:
                        entries = os.listdir(p)
                        if entries and all(n.lower() == "no_log" for n in entries):
                            continue
                    except OSError:
                        pass
                try:
                    shutil.rmtree(p)
                    deleted_count += 1
                except OSError:
                    pass  # não removido: fica fora da contagem

    if sys.platform != "win32":
        try:
            subprocess.run(["sync"], check=False, timeout=60)
        except Exception:
            pass  # best-effort: sync pode falhar/timeout sem invalidar a limpeza

    log(
        f"✅ Limpeza finalizada! {deleted_count} "
        f"{'item temporário removido' if deleted_count == 1 else 'itens temporários removidos'}."
    )
    return (
        True,
        f"{deleted_count} {'item limpo' if deleted_count == 1 else 'itens limpos'} com sucesso.",
    )


def _count_files(path):
    total = 0
    for _root, _dirs, files in os.walk(path):
        check_cancelled()
        total += len(files)
    return total


def _copy_error_text(exc: BaseException) -> str:
    """Motivo da falha sem caminhos.

    ``copytree`` junta tudo em um ``shutil.Error`` com a lista (origem, destino,
    motivo): num cartão de 3DS, esses caminhos trazem o número de série do console.
    """
    if isinstance(exc, shutil.Error) and exc.args and isinstance(exc.args[0], list):
        failed = exc.args[0]
        first = failed[0] if failed else None
        reason = ""
        if isinstance(first, (list, tuple)) and len(first) >= 3:
            reason = str(first[2]).split(": '", 1)[0]
        count = "1 arquivo falhou" if len(failed) == 1 else f"{len(failed)} arquivos falharam"
        return redact_console_text(f"{count} ({reason})" if reason else count)
    if isinstance(exc, OSError) and exc.strerror:
        return exc.strerror
    return redact_console_text(exc)


def _dir_total_bytes(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        check_cancelled()
        for name in files:
            if name in _BACKUP_IGNORE_NAMES or name.startswith("._"):
                continue
            try:
                total += max(0, int(os.path.getsize(os.path.join(root, name))))
            except OSError:
                pass
    return total


def backup_drive(mount_path, log_callback=None):
    """Cria um backup completo do cartão SD no Desktop do usuário."""
    log = lambda msg: emit_log(log_callback, msg)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    vol_name = os.path.basename(mount_path.rstrip("\\/")) or "SD"
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(desktop):
        for candidate in (
            os.path.join(os.path.expanduser("~"), "Área de Trabalho"),
            os.path.join(os.path.expanduser("~"), "OneDrive", "Desktop"),
            os.path.expanduser("~"),
        ):
            if os.path.isdir(candidate):
                desktop = candidate
                break

    backup_dir = os.path.join(desktop, f"Backup_{vol_name}_{timestamp}")

    log(f"Criando pasta de backup: {backup_dir}")
    os.makedirs(backup_dir, exist_ok=True)

    try:
        top_items = [n for n in os.listdir(mount_path) if not n.startswith(".")]
    except OSError as e:
        return False, str(e)

    total_bytes = 0
    for item in top_items:
        src = os.path.join(mount_path, item)
        try:
            if os.path.isdir(src):
                total_bytes += _dir_total_bytes(src)
            elif os.path.isfile(src):
                if item in _BACKUP_IGNORE_NAMES or item.startswith("._"):
                    continue
                total_bytes += max(0, int(os.path.getsize(src)))
        except OSError:
            pass

    tracker = ProgressTracker(
        "backup_sd",
        label="Iniciando backup…",
        total_items=len(top_items),
        total_bytes=total_bytes,
    )
    tracker.tick(force=True)

    copied = 0
    file_count = 0
    errors = 0
    for item in top_items:
        src = os.path.join(mount_path, item)
        dst = os.path.join(backup_dir, item)
        log(f"Copiando: {item} ...")
        try:
            check_cancelled()
            if os.path.isdir(src):
                n_files = _count_files(src)
                item_bytes = _dir_total_bytes(src)
                # symlinks=True: não seguir links (evita escapar do cartão)
                shutil.copytree(
                    src,
                    dst,
                    ignore=_backup_ignore,
                    symlinks=True,
                    copy_function=_copy_file,
                )
                file_count += n_files
                log(f"   ↳ {item}/ ({n_files} arquivos)")
                tracker.advance_item(
                    bytes_delta=item_bytes, label=item, written=True
                )
            else:
                if item in _BACKUP_IGNORE_NAMES or item.startswith("._"):
                    tracker.advance_item(label=item, skipped=True)
                    continue
                try:
                    item_bytes = max(0, int(os.path.getsize(src)))
                except OSError:
                    item_bytes = 0
                _copy_file(src, dst)
                file_count += 1
                tracker.advance_item(
                    bytes_delta=item_bytes, label=item, written=True
                )
            copied += 1
        except OperationCancelled:
            log(f"⚠️ Backup cancelado. Pasta incompleta em: {backup_dir}")
            tracker.finish("Backup cancelado")
            raise
        except Exception as e:
            errors += 1
            log(f"⚠️ Erro ao copiar {redact_console_text(item)}: {_copy_error_text(e)}")
            tracker.advance_item(label=item, failed=True)

    if errors or copied == 0:
        log(f"❌ Backup incompleto em: {backup_dir} ({copied} itens, {errors} erros)")
        tracker.finish("Backup incompleto")
        return False, backup_dir

    log(f"✅ Backup concluído em: {backup_dir} ({copied} itens, ~{file_count} arquivos)")
    tracker.finish("Backup concluído")
    return True, backup_dir
