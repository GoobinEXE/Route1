#!/usr/bin/env python3
"""
Route 1 Studio — App desktop multiplataforma (pywebview + HTML/CSS/JS).
"""

import contextlib
import os
import re
import sys
import threading
import webbrowser
from collections import deque
from functools import wraps

import webview

def _resolve_base_dir():
    """Raiz do app: pasta do fonte, ou _MEIPASS quando empacotado (PyInstaller)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


BASE_DIR = _resolve_base_dir()
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from core import __version__
from core.privacy import expand_user_path, redact_console_text, redact_path, redact_text

LOG_MAX = 500
SYSTEM_LOGS = deque(maxlen=LOG_MAX)
LOG_LOCK = threading.Lock()
OP_LOCK = threading.Lock()
_LOG_SEQ = 0

# Fronteira UI↔Python: rejeitar tipos inesperados.
_TRUE_LITERALS = frozenset({"1", "true", "yes", "on"})
_FALSE_LITERALS = frozenset({"0", "false", "no", "off", ""})


# --- Wrappers lazy (inicialização leve; monkeypatch em testes via app.<nome>) ----


def is_safe_mount_path(path):
    from core.disks import is_safe_mount_path as _impl

    return _impl(path)


def preflight(*args, **kwargs):
    from core.sdio import preflight as _impl

    return _impl(*args, **kwargs)


def setup_nand_backup_stage(*args, **kwargs):
    from core.exploits import setup_nand_backup_stage as _impl

    return _impl(*args, **kwargs)


def backup_drive(*args, **kwargs):
    from core.cleaner import backup_drive as _impl

    return _impl(*args, **kwargs)


def inspect_sd_card(*args, **kwargs):
    from core.inspect_sd import inspect_sd_card as _impl

    return _impl(*args, **kwargs)


def probe_kernels(*args, **kwargs):
    from core.twilight import probe_kernels as _impl

    return _impl(*args, **kwargs)


def install_r4_kernel(*args, **kwargs):
    from core.twilight import install_r4_kernel as _impl

    return _impl(*args, **kwargs)


def install_gei_kernel(*args, **kwargs):
    from core.twilight import install_gei_kernel as _impl

    return _impl(*args, **kwargs)


def install_gei_akmenu_next(*args, **kwargs):
    from core.twilight import install_gei_akmenu_next as _impl

    return _impl(*args, **kwargs)


def add_log(msg):
    global _LOG_SEQ
    safe_msg = redact_text(msg)
    with LOG_LOCK:
        _LOG_SEQ += 1
        SYSTEM_LOGS.append({"id": _LOG_SEQ, "msg": safe_msg})
    try:
        from services import web_events

        web_events.emit("log", {"message": safe_msg})
    except ImportError:
        pass
    except Exception:
        pass


def _reject(error):
    return {"success": False, "error": redact_text(error)}


def _as_path_str(value, *, label="caminho"):
    """Exige str não vazia sem NUL (path traversal / injeção via bytes)."""
    if not isinstance(value, str):
        return None, f"{label.capitalize()} inválido (tipo)."
    if "\x00" in value:
        return None, f"{label.capitalize()} inválido."
    cleaned = value.strip()
    if not cleaned:
        return None, f"{label.capitalize()} não especificado."
    return cleaned, None


def _as_bool(value, *, default=None):
    """
    Tipagem estrita para flags vindas do JS.
    Aceita bool nativo; 0/1; e literais comuns em string.
    Rejeita o resto (evita bool('false') == True em Python).
    """
    if isinstance(value, bool):
        return value, None
    if isinstance(value, int) and value in (0, 1):
        return bool(value), None
    if isinstance(value, str):
        low = value.strip().lower()
        if low in _TRUE_LITERALS:
            return True, None
        if low in _FALSE_LITERALS:
            return False, None
    if default is not None and value is None:
        return default, None
    return None, "Flag booleana inválida."


def _expand_host_paths(host_paths):
    """Caminhos do host vindos da UI; ``library:<token>`` vira os arquivos do lote."""
    from core.host_library import BATCH_PREFIX, resolve_batch

    out = []
    for raw in host_paths:
        p, err = _as_path_str(raw, label="arquivo")
        if err:
            continue
        if p.startswith(BATCH_PREFIX):
            out.extend(resolve_batch(p))
        else:
            out.append(expand_user_path(p) if p.startswith("~") else p)
    return out


def _library_call(fn):
    """Biblioteca do computador: fora do OP_LOCK e com erros já redigidos."""

    @wraps(fn)
    def wrapper(self, *args, **kwargs):
        from core import host_library
        from core.progress import OperationCancelled

        try:
            return {"success": True, "cancelled": False, **fn(self, *args, **kwargs)}
        except OperationCancelled:
            return {"success": False, "cancelled": True, "error": "Leitura cancelada."}
        except Exception as e:
            text = host_library.error_text(e)
            add_log(f"⚠️ Biblioteca: {text}")
            return _reject(text)

    return wrapper


def _reject_if_unsafe_mount(mount_path):
    """Valida volume removível; None se OK, senão payload de erro."""
    if not is_safe_mount_path(mount_path):
        return _reject(
            "Unidade não reconhecida como volume removível/USB/SD. "
            "Atualize a lista e selecione o cartão novamente."
        )
    return None


_N3DS_CARD_REFUSED = (
    "Este é o cartão SD de um Nintendo 3DS desbloqueado (tem boot.firm ou a pasta luma). "
    "Esta operação prepara o cartão de outro aparelho e poderia impedir o 3DS de ligar. "
    "Escolha outro cartão. Para reaproveitar este, faça o backup e formate-o em Manutenção."
)


@contextlib.contextmanager
def _track_op(op_name):
    """Registra operação ativa, emite eventos busy/progress e limpa ao sair."""
    try:
        from core.progress import (
            begin_operation,
            emit_progress,
            op_label_pt,
        )
        from services import web_events

        begin_operation(op_name)
        label = op_label_pt(op_name)
        web_events.emit(
            "busy",
            {
                "busy": True,
                "op": op_name,
                "label": label,
            },
        )
        # Snapshot imediato para fallback caso o push falhe.
        emit_progress(
            {
                "op": op_name,
                "label": label,
                "done": False,
            }
        )
    except Exception:
        pass
    try:
        yield
    finally:
        try:
            from core.progress import clear_last_progress, end_operation
            from services import web_events

            web_events.emit("busy", {"busy": False, "op": op_name})
            clear_last_progress()
            end_operation()
        except Exception:
            pass


def _run_mount_op(
    require_safe=True,
    min_free_mb=32,
    skip_preflight=False,
    refuse_n3ds=False,
    fat32_only=False,
    op_name=None,
):
    """Decorator: valida mount_path, preflight, serializa operações e padroniza erros.

    ``refuse_n3ds`` barra as preparações de outros consoles no cartão de um 3DS
    desbloqueado, antes de qualquer escrita (inclusive a do preflight).
    ``fat32_only`` recusa exFAT nas preparações de DSi, DSPico e flashcards.
    ``op_name`` mantém o nome público da operação quando o método é interno.
    """

    def decorator(fn):
        @wraps(fn)
        def wrapper(self, mount_path, *args, **kwargs):
            mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
            if err:
                return _reject(err)
            if require_safe:
                unsafe = _reject_if_unsafe_mount(mount_path)
                if unsafe:
                    return unsafe
            if not OP_LOCK.acquire(blocking=False):
                return _reject("Outra operação já está em andamento. Aguarde.")
            try:
                with _track_op(op_name or fn.__name__):
                    if refuse_n3ds:
                        from core.n3ds_card import is_unlocked_card

                        if is_unlocked_card(mount_path):
                            add_log(f"⚠️ {_N3DS_CARD_REFUSED}")
                            return _reject(_N3DS_CARD_REFUSED)
                    # Preflight dentro do lock: evita I/O paralelo no cartão com outra op.
                    if not skip_preflight:
                        ok, msg, _drive = preflight(
                            mount_path, min_free_mb=min_free_mb, fat32_only=fat32_only
                        )
                        if not ok:
                            return _reject(msg)
                    return fn(self, mount_path, *args, **kwargs)
            except Exception as e:
                add_log(f"❌ Erro na operação: {redact_text(e)}")
                return _reject(e)
            finally:
                OP_LOCK.release()

        return wrapper

    return decorator


def _api_result(success, msg):
    """Padroniza message/error com redação de paths."""
    safe = redact_text(msg) if msg else msg
    return {
        "success": success,
        "message": safe if success else None,
        "error": None if success else safe,
    }


def _n3ds_text(value):
    """Redige home, nomes de backup da NAND, número de série e pastas ID0/ID1."""
    return redact_console_text(value)


def _n3ds_clean(value):
    """Aplica _n3ds_text a todas as strings de uma resposta de core/n3ds*."""
    if isinstance(value, str):
        return _n3ds_text(value)
    if isinstance(value, dict):
        return {k: _n3ds_clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_n3ds_clean(v) for v in value]
    return value


def _n3ds_log(msg):
    add_log(_n3ds_text(msg))


def _n3ds_payload(result):
    """Normaliza o dict de core/n3ds* para o contrato da UI."""
    if not isinstance(result, dict):
        return _reject("Resposta inesperada do módulo 3DS.")
    out = _n3ds_clean(result)
    out["success"] = result.get("success") is True
    if not out["success"] and not out.get("error"):
        out["error"] = out.get("message") or "A operação não foi concluída."
    return out


def _requires_luma_confirmation(fn):
    """
    Barra a finalização antes do preflight (que grava um arquivo de teste) enquanto o
    usuário não confirmar o teste do SELECT. /luma no cartão não prova que este
    console está desbloqueado.
    """

    @wraps(fn)
    def wrapper(self, mount_path, luma_confirmed=False):
        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        # Só bool nativo: é uma confirmação de segurança, sem coerção de texto.
        if not isinstance(luma_confirmed, bool):
            return _reject("Confirmação do Luma3DS inválida.")
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if not luma_confirmed:
            out = _reject(
                "Ligue o console segurando SELECT e confirme que o menu do Luma3DS abriu "
                "antes de preparar a finalização."
            )
            out["needs_confirm"] = True
            return out
        return fn(self, mount_path, luma_confirmed)

    return wrapper


def _as_optional_text(value, *, label, max_len=64):
    """String curta que pode vir vazia (modelo, versão do sistema)."""
    if not isinstance(value, str):
        return None, f"{label.capitalize()} inválido (tipo)."
    cleaned = value.strip()
    if "\x00" in cleaned or len(cleaned) > max_len:
        return None, f"{label.capitalize()} inválido."
    return cleaned, None


class Api:
    """Fachada de domínio para a UI nativa (e testes)."""

    def __init__(self):
        self._picker = None
        # id → caminho dos nand.bin mostrados na tela: a UI só recebe o id.
        self._nand_paths = {}
        # Pastas escolhidas no diálogo nativo: só elas dispensam a allowlist do R4.
        self._picked_folders = set()

    def set_file_picker(self, picker):
        """Injeta FilePickerPort (diálogos nativos)."""
        self._picker = picker

    def get_disks(self):
        from core.disks import get_mounted_drives

        drives = get_mounted_drives(force_refresh=True)
        for d in drives:
            mp = d.get("mount_path") or ""
            try:
                d["dspico_likely"] = bool(
                    mp
                    and (
                        os.path.isfile(os.path.join(mp, "_picoboot.nds"))
                        or os.path.isdir(os.path.join(mp, "_pico"))
                    )
                )
            except OSError:
                d["dspico_likely"] = False
        return {"success": True, "drives": drives}

    def get_logs(self, since=0):
        try:
            since_id = int(since or 0)
        except (TypeError, ValueError):
            since_id = 0
        with LOG_LOCK:
            sliced = [e["msg"] for e in SYSTEM_LOGS if e["id"] > since_id]
            next_id = _LOG_SEQ
        return {"logs": sliced, "next_index": next_id}

    def get_op_progress(self):
        """Último snapshot de progresso (fallback se o push web_events falhar)."""
        try:
            from core.progress import get_last_progress

            payload = get_last_progress()
            return {"success": True, "progress": payload}
        except Exception as e:
            return _reject(e)

    def cancel_op(self):
        """Pede cancelamento cooperativo da op sob OP_LOCK (ponto seguro)."""
        try:
            from core import host_library
            from core.progress import request_cancel_if_active

            asked = host_library.request_cancel()
            # Checa e ativa sob o mesmo lock: evita vazar cancelamento para o próximo download.
            asked = request_cancel_if_active() or asked
            return {
                "success": True,
                "message": "Cancelamento pedido." if asked else "Nenhuma operação em andamento.",
            }
        except Exception as e:
            return _reject(e)

    def get_about(self):
        """Metadados da tela Sobre + última entrada do CHANGELOG.md."""
        from core.about import build_about_payload

        try:
            return build_about_payload(BASE_DIR)
        except Exception as e:
            return _reject(e)

    def open_external_url(self, url):
        """Abre URL allowlisted no browser do sistema (Sobre / GameBrew)."""
        from core.about import is_allowed_external_url

        if not isinstance(url, str):
            return _reject("URL inválida.")
        cleaned = url.strip()
        if not is_allowed_external_url(cleaned):
            return _reject("URL não permitida.")
        try:
            webbrowser.open(cleaned)
            return {"success": True}
        except Exception as e:
            return _reject(e)

    def get_homebrew_catalog(self):
        """Catálogo de apps instaláveis (só leitura)."""
        from core.homebrew_catalog import build_catalog_payload

        try:
            return build_catalog_payload()
        except Exception as e:
            return _reject(e)

    def clear_logs(self):
        with LOG_LOCK:
            SYSTEM_LOGS.clear()
        return {"success": True}

    def inspect_card(self, mount_path):
        """Aparelho do cartão, formato e próximo passo. Só leitura, sob OP_LOCK."""
        from core.card_state import inspect_card as do_inspect_card

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return do_inspect_card(mount_path)
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    def inspect_sd(self, mount_path):
        """Somente leitura — sem preflight de escrita; ainda exige volume removível.

        Serializa com OP_LOCK (non-blocking): evita snapshot inconsistente
        enquanto outra thread escreve no cartão.
        """
        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return inspect_sd_card(mount_path)
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    def probe_kernels(self):
        try:
            return probe_kernels()
        except Exception as e:
            return {
                "success": False,
                "error": redact_text(e),
                "gei": None,
                "r4": [],
            }

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def quarantine_dcim(self, mount_path):
        from core.inspect_sd import quarantine_dcim as do_quarantine_dcim

        success, msg = do_quarantine_dcim(mount_path, log_callback=add_log)
        return _api_result(success, msg)

    @_run_mount_op(min_free_mb=8, refuse_n3ds=True, fat32_only=True)
    def setup_nand_dump(self, mount_path, has_facebook=True):
        flag, err = _as_bool(has_facebook, default=True)
        if err:
            return _reject(err)
        setup_nand_backup_stage(
            mount_path,
            has_facebook=flag,
            log_callback=add_log,
        )
        return {
            "success": True,
            "message": "Etapa 1 (Memory Pit + dumpTool) configurada com sucesso!",
        }

    @_run_mount_op(min_free_mb=64, refuse_n3ds=True, fat32_only=True)
    def setup_unlaunch(self, mount_path):
        from core.exploits import setup_unlaunch_stage

        setup_unlaunch_stage(mount_path, log_callback=add_log)
        return {
            "success": True,
            "message": "Etapa 2 (TWiLight Menu++ & Unlaunch) configurada com sucesso!",
        }

    @_run_mount_op(min_free_mb=64, refuse_n3ds=True, fat32_only=True)
    def update_twilight(self, mount_path):
        from core.exploits import update_twilight_sd

        success, msg = update_twilight_sd(mount_path, log_callback=add_log)
        return _api_result(success, msg)

    @_run_mount_op(min_free_mb=8, refuse_n3ds=True, fat32_only=True)
    def setup_dspico(self, mount_path):
        from core.dspico import install_dspico_package

        success, msg = install_dspico_package(mount_path, log_callback=add_log)
        return _api_result(success, msg)

    def get_dspico_official_links(self):
        """URLs oficiais LNH (só allowlist)."""
        from core.dspico import official_links as dspico_official_links

        return {"success": True, "links": dspico_official_links()}

    def inspect_dspico(self, mount_path):
        """Checklist / estado do microSD DSPico (leitura sob OP_LOCK)."""
        from core.dspico import inspect_dspico as do_inspect_dspico

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return do_inspect_dspico(mount_path)
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    def browse_dspico_games(self, mount_path, rel_dir=""):
        from core.dspico import browse_dspico_games as do_browse_dspico_games

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            rel = rel_dir if isinstance(rel_dir, str) else ""
            if "\x00" in rel:
                return _reject("Pasta inválida.")
            return do_browse_dspico_games(mount_path, rel)
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    @_run_mount_op(min_free_mb=8, refuse_n3ds=True)
    def import_dspico_games(
        self,
        mount_path,
        host_paths=None,
        dest_rel_dir="",
        conflict_resolutions=None,
        by_system=False,
        fetch_covers=False,
    ):
        from core.dspico import import_dspico_games as do_import_dspico_games
        from core.rom_manager import normalize_conflict_resolutions

        if host_paths is None:
            host_paths = []
        if not isinstance(host_paths, (list, tuple)):
            return _reject("Lista de arquivos inválida.")
        expanded = _expand_host_paths(host_paths)
        if not expanded:
            return _reject("Nenhum arquivo válido selecionado.")
        dest = dest_rel_dir if isinstance(dest_rel_dir, str) else ""
        if "\x00" in dest:
            return _reject("Destino inválido.")
        resolutions = normalize_conflict_resolutions(conflict_resolutions)
        if resolutions is None:
            return _reject("Resoluções de conflito inválidas.")
        by_system_b, err = _as_bool(by_system, default=False)
        if err:
            return _reject(err)
        fetch_covers_b, err = _as_bool(fetch_covers, default=False)
        if err:
            return _reject(err)
        success, msg, stats = do_import_dspico_games(
            mount_path,
            expanded,
            dest_rel_dir=dest,
            log_callback=add_log,
            conflict_resolutions=resolutions,
            by_system=by_system_b,
        )
        stats = stats or {}
        # Como a PicoDex: logo após copiar, busca a capa dos jogos novos (só o par
        # exato do catálogo; nunca sobrescreve). Ainda dentro do OP_LOCK.
        if success and fetch_covers_b:
            from core.library_views import fetch_missing_covers

            added = [i for i in stats.get("items", []) if i.get("status") == "added" and i.get("bucket") != "apps"]
            if added:
                try:
                    covers = fetch_missing_covers(mount_path, [i["rel"] for i in added], log=add_log)
                    by_rel = {r["rel"]: r["status"] for r in covers.get("results", [])}
                    for i in added:
                        st = by_rel.get(i["rel"])
                        i["cover"] = "fetched" if st == "written" else ("none" if st in ("no-match", None) else "error")
                except Exception as e:  # capas são um bônus: nunca derrubam a importação
                    add_log(f"⚠️ Capas após importar: {redact_text(str(e))}")
        result = _api_result(success, msg)
        result["stats"] = stats
        return result

    def find_duplicate_dspico_games(self, mount_path):
        from core.dspico import find_duplicate_dspico_games as do_find_duplicate_dspico_games

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return do_find_duplicate_dspico_games(mount_path)
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    def check_dspico_import_conflicts(self, mount_path, host_paths=None, dest_rel_dir=""):
        from core.dspico import check_dspico_import_conflicts as do_check_dspico_import_conflicts

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if host_paths is None:
            host_paths = []
        if not isinstance(host_paths, (list, tuple)):
            return _reject("Lista de arquivos inválida.")
        expanded = _expand_host_paths(host_paths)
        if not expanded:
            return _reject("Nenhum arquivo válido selecionado.")
        dest = dest_rel_dir if isinstance(dest_rel_dir, str) else ""
        if "\x00" in dest:
            return _reject("Destino inválido.")
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return do_check_dspico_import_conflicts(
                mount_path, expanded, dest_rel_dir=dest
            )
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def delete_dspico_games(self, mount_path, rel_paths=None, retro_rel_paths=None):
        from core.dspico import delete_dspico_games as do_delete_dspico_games

        if rel_paths is None:
            rel_paths = []
        if retro_rel_paths is None:
            retro_rel_paths = []
        if not isinstance(rel_paths, (list, tuple)) or not isinstance(retro_rel_paths, (list, tuple)):
            return _reject("Lista inválida.")
        cleaned = [p for p in rel_paths if isinstance(p, str) and p.strip()]
        cleaned_retro = [p for p in retro_rel_paths if isinstance(p, str) and p.strip()]
        success, msg, stats = do_delete_dspico_games(
            mount_path, cleaned, log_callback=add_log, retro_rel_paths=cleaned_retro
        )
        result = _api_result(success, msg)
        result["stats"] = stats or {}
        return result

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def delete_dspico_retro_roms(self, mount_path, rel_paths=None):
        from core.dspico import delete_dspico_retro_roms as do_delete_dspico_retro_roms

        if rel_paths is None:
            rel_paths = []
        if not isinstance(rel_paths, (list, tuple)):
            return _reject("Lista inválida.")
        cleaned = [p for p in rel_paths if isinstance(p, str) and p.strip()]
        success, msg, stats = do_delete_dspico_retro_roms(
            mount_path, cleaned, log_callback=add_log
        )
        result = _api_result(success, msg)
        result["stats"] = stats or {}
        return result

    @_run_mount_op(min_free_mb=4, refuse_n3ds=True)
    def organize_dspico(self, mount_path, layout="games"):
        """Remove conteúdo de outros sistemas e organiza jogos no layout DSPico."""
        from core.dspico import normalize_dspico_layout, organize_dspico_sd as do_organize_dspico_sd

        mode = normalize_dspico_layout(layout)
        if mode is None:
            return _reject(
                "Layout inválido. Use: franchise, platform, games ou root."
            )
        success, msg, stats = do_organize_dspico_sd(
            mount_path, layout=mode, log_callback=add_log
        )
        result = _api_result(success, msg)
        result["stats"] = stats or {}
        return result

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def mkdir_dspico_games(self, mount_path, parent_rel="", name=""):
        from core.dspico import mkdir_dspico_games as do_mkdir_dspico_games

        parent = parent_rel if isinstance(parent_rel, str) else ""
        folder = name if isinstance(name, str) else ""
        if "\x00" in parent or "\x00" in folder:
            return _reject("Nome inválido.")
        success, msg, stats = do_mkdir_dspico_games(
            mount_path, parent, folder, log_callback=add_log
        )
        result = _api_result(success, msg)
        result.update(stats or {})
        return result

    def get_dspico_game_previews(self, mount_path, rel_paths=None):
        """Thumbs lazy (BMP→PNG data-URL) para linhas visíveis da lista DSPico."""
        from core.pico_artwork import get_dspico_game_previews as do_get_dspico_game_previews

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if rel_paths is None:
            rel_paths = []
        if not isinstance(rel_paths, list):
            return _reject("Lista de caminhos inválida.")
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return do_get_dspico_game_previews(mount_path, rel_paths)
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    def search_dspico_artwork(
        self, mount_path, rel_path="", kind="cover", query=""
    ):
        """Pesquisa capas/ícones online (GameTDB + Libretro) com pré-visualizações.

        Só rede + leitura — não segura OP_LOCK (a gravação usa apply/set).
        """
        from core.pico_artwork import search_dspico_artwork as do_search_dspico_artwork

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        rel, err = _as_path_str(rel_path, label="caminho do jogo")
        if err:
            return _reject(err)
        if "\x00" in rel:
            return _reject("Caminho do jogo inválido.")
        kind_s = kind if isinstance(kind, str) else "cover"
        q = query if isinstance(query, str) else ""
        if "\x00" in kind_s or "\x00" in q:
            return _reject("Parâmetros inválidos.")
        try:
            return do_search_dspico_artwork(
                mount_path,
                rel.replace("\\", "/").lstrip("/"),
                kind=kind_s.strip().lower(),
                query=q,
                log_callback=add_log,
            )
        except Exception as e:
            return _reject(e)

    def _nand_item(self, item):
        """Troca o caminho de um nand.bin pelo id que a tela usa."""
        path = item["path"]
        ref = next((k for k, v in self._nand_paths.items() if v == path), None)
        if ref is None:
            ref = f"nand:{len(self._nand_paths) + 1}"
            self._nand_paths[ref] = path
        out = {k: v for k, v in item.items() if k != "path"}
        out["problem"] = redact_text(out["problem"])
        return {"id": ref, **out}

    def _nand_from_ref(self, ref):
        """Caminho de um id emitido por esta sessão, se o arquivo ainda existe."""
        path = self._nand_paths.get(ref) if isinstance(ref, str) else None
        if not path:
            return None, _reject("Escolha o nand.bin de novo.")
        if not os.path.isfile(path):
            return None, _reject(
                "O nand.bin escolhido não está mais disponível. Reconecte o cartão "
                "ou o disco dele, ou escolha outro."
            )
        return path, None

    def find_nand_sources(self, mount_path):
        """nand.bin no cartão, em outros cartões, na Área de Trabalho e em Downloads."""
        from core.disks import get_mounted_drives
        from core.emunand import find_nand_sources as do_find

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            others = [
                (d["mount_path"], d.get("name") or "removível")
                for d in get_mounted_drives()
                if d.get("mount_path") and d["mount_path"] != mount_path
            ]
            items = do_find(mount_path, others)
            return {"success": True, "sources": [self._nand_item(i) for i in items]}
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    def pick_nand_file(self):
        """Escolher no computador um nand.bin feito pelo dumpTool."""
        from core.emunand import describe_nand

        if self._picker is None:
            return _reject("Diálogo de arquivos indisponível.")
        try:
            cancelled, paths = self._picker.open_files(
                caption="Cópia da NAND do DSi",
                filters=("Cópia da NAND (*.bin)", "Todos os arquivos (*.*)"),
                multiple=False,
            )
            if cancelled or not paths:
                return {"success": True, "cancelled": True}
            item = describe_nand(os.path.realpath(paths[0]), "Escolhido no computador")
        except Exception as e:
            return _reject(e)
        if not item["usable"]:
            return _reject(item["problem"])
        return {"success": True, "cancelled": False, "source": self._nand_item(item)}

    @_run_mount_op(min_free_mb=2, refuse_n3ds=True, fat32_only=True)
    def install_dumptool(self, mount_path):
        from core.emunand import install_dumptool as do_install

        return _api_result(*do_install(mount_path, log_callback=add_log))

    @_run_mount_op(min_free_mb=16, refuse_n3ds=True, fat32_only=True)
    def setup_dspico_emunand(self, mount_path, nand_ref=""):
        """EmuNAND do DSPico a partir do nand.bin, com a BIOS se ela for encontrada."""
        from core.dspico import dspico_markers_ok, import_biosnds7
        from core.emunand import find_bios7, install_emunand

        nand, rejected = self._nand_from_ref(nand_ref)
        if rejected:
            return rejected
        if not dspico_markers_ok(mount_path):
            return _reject("Este cartão ainda não tem o pacote do DSPico. Instale-o antes.")
        success, msg, stats = install_emunand(mount_path, nand, log_callback=add_log)
        result = _api_result(success, msg)
        result.update(stats)
        bios = os.path.join(mount_path, "_pico", "biosnds7.rom")
        if success and not os.path.isfile(bios):
            found = find_bios7(mount_path)
            if found:
                ok, note = import_biosnds7(mount_path, found, log_callback=add_log)
                if not ok:
                    add_log(f"⚠️ {note}")
        return result

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def ensure_dspico_emunand(self, mount_path):
        from core.dspico import ensure_emunand_skeleton as do_ensure_emunand_skeleton

        success, msg, stats = do_ensure_emunand_skeleton(
            mount_path, log_callback=add_log
        )
        result = _api_result(success, msg)
        result["checklist"] = stats or {}
        return result

    def pick_dspico_bios_file(self):
        """Escolher dump local biosnds7.rom (não baixa da rede)."""
        if self._picker is None:
            return _reject("Diálogo de arquivos indisponível.")
        try:
            cancelled, paths = self._picker.open_files(
                caption="BIOS ARM7",
                filters=("BIOS ARM7 (*.rom *.bin)", "Todos os arquivos (*.*)"),
                multiple=False,
            )
        except Exception as e:
            return _reject(e)
        if cancelled or not paths:
            return {"success": True, "cancelled": True, "path": ""}
        return {
            "success": True,
            "cancelled": False,
            "path": redact_path(paths[0]),
        }

    def pick_dspico_font_file(self):
        """Escolher TWLFontTable.dat local."""
        if self._picker is None:
            return _reject("Diálogo de arquivos indisponível.")
        try:
            cancelled, paths = self._picker.open_files(
                caption="TWLFontTable",
                filters=("TWLFontTable (*.dat)", "Todos os arquivos (*.*)"),
                multiple=False,
            )
        except Exception as e:
            return _reject(e)
        if cancelled or not paths:
            return {"success": True, "cancelled": True, "path": ""}
        return {
            "success": True,
            "cancelled": False,
            "path": redact_path(paths[0]),
        }

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def import_dspico_bios(self, mount_path, source_path=""):
        from core.dspico import import_biosnds7 as do_import_biosnds7

        source_path, err = _as_path_str(source_path, label="caminho do BIOS")
        if err:
            return _reject(err)
        if source_path == "auto":
            from core.emunand import find_bios7

            source_path = find_bios7(mount_path)
            if not source_path:
                return _reject(
                    "Nenhuma BIOS ARM7 de DS reconhecida no cartão, na Área de Trabalho "
                    "ou em Downloads. Use «Escolher o arquivo»."
                )
        src = expand_user_path(source_path) if source_path.startswith("~") else source_path
        success, msg = do_import_biosnds7(mount_path, src, log_callback=add_log)
        return _api_result(success, msg)

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def import_dspico_twl_font(self, mount_path, source_path=""):
        from core.dspico import import_twl_font as do_import_twl_font

        source_path, err = _as_path_str(source_path, label="caminho da fonte")
        if err:
            return _reject(err)
        src = expand_user_path(source_path) if source_path.startswith("~") else source_path
        success, msg = do_import_twl_font(mount_path, src, log_callback=add_log)
        return _api_result(success, msg)

    def get_dspico_settings(self, mount_path):
        from core.dspico import get_dspico_settings as do_get_dspico_settings

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return do_get_dspico_settings(mount_path)
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def set_dspico_settings(self, mount_path, patch=None):
        from core.dspico import set_dspico_settings as do_set_dspico_settings

        if patch is None:
            patch = {}
        if not isinstance(patch, dict):
            return _reject("Patch de settings inválido.")
        success, msg = do_set_dspico_settings(
            mount_path, patch, log_callback=add_log
        )
        return _api_result(success, msg)

    def list_dspico_emulators(self, mount_path=""):
        """Catálogo de emuladores; com cartão, marca installed se o NDS existir."""
        from core.dspico_emulators import list_emulators as do_list_dspico_emulators

        mount = ""
        if mount_path is not None and mount_path != "":
            mount, err = _as_path_str(mount_path, label="caminho do cartão")
            if err:
                return _reject(err)
            unsafe = _reject_if_unsafe_mount(mount)
            if unsafe:
                return unsafe
            if not OP_LOCK.acquire(blocking=False):
                return _reject("Outra operação já está em andamento. Aguarde.")
            try:
                return do_list_dspico_emulators(mount)
            except Exception as e:
                return _reject(e)
            finally:
                OP_LOCK.release()
        try:
            return do_list_dspico_emulators(None)
        except Exception as e:
            return _reject(e)

    @_run_mount_op(min_free_mb=16, refuse_n3ds=True)
    def install_dspico_emulators(self, mount_path, emulator_ids=None, overwrite_configs=False):
        from core.dspico_emulators import install_dspico_emulators as do_install_dspico_emulators

        if emulator_ids is None:
            emulator_ids = []
        if not isinstance(emulator_ids, (list, tuple)):
            return _reject("Lista de emuladores inválida.")
        overwrite_flag, err = _as_bool(overwrite_configs, default=False)
        if err:
            return _reject(err)
        clean_ids = []
        for raw in emulator_ids:
            if not isinstance(raw, str):
                continue
            eid = raw.strip()
            if not eid or "\x00" in eid:
                continue
            clean_ids.append(eid)
        if not clean_ids:
            return _reject("Selecione pelo menos um emulador.")
        success, msg, details = do_install_dspico_emulators(
            mount_path,
            clean_ids,
            log_callback=add_log,
            overwrite_configs=overwrite_flag,
        )
        result = _api_result(success, msg)
        if isinstance(details, dict):
            result.update(details)
        return result

    def list_rp2_volumes(self):
        """Volumes BOOTSEL RPI-RP2 (não é SD do cartucho)."""
        from core.dspico import list_rp2_volumes as do_list_rp2_volumes
        from core.cache import dspico_firmware_uf2_ready

        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            vols = do_list_rp2_volumes()
            return {
                "success": True,
                "volumes": vols,
                "firmware_uf2_ready": dspico_firmware_uf2_ready(),
            }
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    def flash_dspico_firmware(self, rp2_mount_path):
        """Grava UF2 oficial LNH no RPI-RP2 — sem path de arquivo da UI."""
        from core.dspico import (
            flash_dspico_firmware as do_flash_dspico_firmware,
            resolve_rp2_volume,
        )

        rp2_mount_path, err = _as_path_str(
            rp2_mount_path, label="caminho do volume RPI-RP2"
        )
        if err:
            return _reject(err)
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            with _track_op("flash_dspico_firmware"):
                volume = resolve_rp2_volume(rp2_mount_path)
                if not volume:
                    return _reject("Volume não reconhecido como RPI-RP2 (BOOTSEL).")
                success, msg = do_flash_dspico_firmware(volume, log_callback=add_log)
                return _api_result(success, msg)
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    # --- Nintendo 3DS (desbloqueio) ----------------------------------------
    # "Cartão do 3DS" é sempre o SD do console, nunca o microSD do DSPico.

    def get_n3ds_recommendation(self, model, version_text, has_dspico):
        """Método indicado para o modelo e a versão. Não toca no cartão.

        Modelo e versão só podem vir vazios com has_dspico: o ntrboot não depende deles.
        """
        flag, err = _as_bool(has_dspico)
        if err:
            return _reject(err)
        model, err = _as_optional_text(model, label="modelo do console")
        if err:
            return _reject(err)
        if model not in (("", "old", "new") if flag else ("old", "new")):
            return _reject("Modelo do console inválido.")
        version, err = _as_optional_text(version_text, label="texto da versão")
        if err:
            return _reject(err)
        if not version and not flag:
            return _reject("Informe a versão do sistema mostrada em Configurações do Console.")
        try:
            from core.n3ds_methods import recommend

            return _n3ds_payload(recommend(model, version, flag))
        except Exception as e:
            return _reject(_n3ds_text(e))

    def inspect_n3ds_sd(self, mount_path):
        """Estado do cartão SD do 3DS (só leitura, sob OP_LOCK)."""
        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            from core.n3ds import inspect_n3ds

            return _n3ds_payload(inspect_n3ds(mount_path))
        except Exception as e:
            return _reject(_n3ds_text(e))
        finally:
            OP_LOCK.release()

    @_run_mount_op(min_free_mb=32)
    def prepare_n3ds_sd(
        self, mount_path, method="", model="", version_text="", replace_existing=False
    ):
        """Grava no cartão do 3DS os arquivos do método escolhido."""
        from core.n3ds import prepare_method

        method, err = _as_path_str(method, label="método")
        if err:
            return _reject(err)
        model, err = _as_optional_text(model, label="modelo do console")
        if err:
            return _reject(err)
        if model not in ("", "old", "new"):
            return _reject("Modelo do console inválido.")
        version, err = _as_optional_text(version_text, label="texto da versão")
        if err:
            return _reject(err)
        replace, err = _as_bool(replace_existing, default=False)
        if err:
            return _reject(err)
        return _n3ds_payload(
            prepare_method(
                mount_path,
                method,
                model=model,
                version_text=version,
                replace_existing=replace,
                log_callback=_n3ds_log,
            )
        )

    @_run_mount_op(min_free_mb=32)
    def install_n3ds_luma(self, mount_path):
        """Fase 2 do ntrboot: troca o instalador pelo Luma3DS."""
        from core.n3ds import install_luma_phase

        success, msg = install_luma_phase(mount_path, log_callback=_n3ds_log)
        return _api_result(success, msg)

    @_requires_luma_confirmation
    @_run_mount_op(min_free_mb=1536)
    def prepare_n3ds_finalize(self, mount_path, luma_confirmed=False):
        """Arquivos da finalização. O backup feito no console precisa de 1,5 GB livre."""
        from core.n3ds import prepare_finalize

        return _n3ds_payload(
            prepare_finalize(
                mount_path, luma_confirmed=luma_confirmed, log_callback=_n3ds_log
            )
        )

    # Só lê o cartão: o preflight faria um teste de escrita e exigiria espaço livre.
    @_run_mount_op(skip_preflight=True)
    def copy_n3ds_backups(self, mount_path):
        """Copia /gm9/backups/ para o computador, sem apagar nada do cartão."""
        from core.n3ds import copy_backups

        try:
            result = _n3ds_payload(copy_backups(mount_path, log_callback=_n3ds_log))
        except Exception as e:
            # OSError traz o nome do arquivo, que contém o número de série.
            safe = _n3ds_text(e)
            add_log(f"❌ Erro ao copiar os backups do 3DS: {safe}")
            return _reject(safe)
        allowed = ("success", "message", "error", "dest", "files", "verified")
        out = {k: result[k] for k in allowed if k in result}
        # A UI só sugere apagar a SysNAND do cartão com True explícito.
        out["sysnand_verified"] = result.get("sysnand_verified") is True
        warnings = result.get("warnings")
        out["warnings"] = (
            [w for w in warnings if isinstance(w, str)]
            if isinstance(warnings, list)
            else []
        )
        return out

    # --- 3DS: manutenção de um console já desbloqueado ---------------------

    def get_n3ds_maintenance(self, mount_path):
        """Versões e conteúdo do cartão do 3DS (só leitura, sob OP_LOCK)."""
        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            from core.n3ds_maintenance import get_n3ds_maintenance as _get

            return _n3ds_payload(_get(mount_path))
        except Exception as e:
            return _reject(_n3ds_text(e))
        finally:
            OP_LOCK.release()

    @_run_mount_op(min_free_mb=32)
    def update_n3ds_component(self, mount_path, component=""):
        """Atualiza o Luma3DS ou o GodMode9 do cartão."""
        from core.n3ds_maintenance import update_n3ds_component as _update

        component, err = _as_path_str(component, label="componente")
        if err:
            return _reject(err)
        return _n3ds_payload(_update(mount_path, component, log_callback=_n3ds_log))

    @_run_mount_op(min_free_mb=128)
    def install_n3ds_twilight(self, mount_path):
        """TWiLight Menu++ para 3DS, sem apagar as configurações do usuário."""
        from core.n3ds_maintenance import install_n3ds_twilight as _install

        return _n3ds_payload(_install(mount_path, log_callback=_n3ds_log))

    def pick_n3ds_files(self):
        """Escolher .cia e .3dsx do próprio usuário."""
        if self._picker is None:
            return _reject("Diálogo de arquivos indisponível.")
        try:
            cancelled, paths = self._picker.open_files(
                caption="Arquivos para o 3DS",
                filters=("Aplicativos do 3DS (*.cia *.3dsx)",),
                multiple=True,
            )
        except Exception as e:
            return _reject(e)
        if cancelled or not paths:
            return {"success": True, "cancelled": True, "paths": []}
        return {
            "success": True,
            "cancelled": False,
            "paths": [redact_path(p) for p in paths],
        }

    @_run_mount_op(min_free_mb=32)
    def import_n3ds_files(self, mount_path, paths=None, overwrite=False):
        """Copia .cia para /cias e .3dsx para /3ds."""
        from core.n3ds_maintenance import import_n3ds_files as _import

        flag, err = _as_bool(overwrite, default=False)
        if err:
            return _reject(err)
        return _n3ds_payload(
            _import(mount_path, paths, overwrite=flag, log_callback=_n3ds_log)
        )

    # As duas cópias para o computador só leem o cartão: sem teste de escrita.
    @_run_mount_op(skip_preflight=True)
    def backup_n3ds_folder(self, mount_path):
        """Copia a pasta Nintendo 3DS para o computador."""
        from core.n3ds_maintenance import backup_n3ds_folder as _backup

        return _n3ds_payload(_backup(mount_path, log_callback=_n3ds_log))

    @_run_mount_op(skip_preflight=True)
    def export_n3ds_screenshots(self, mount_path):
        """Converte as capturas do Luma3DS em PNG no computador."""
        from core.n3ds_maintenance import export_n3ds_screenshots as _export

        return _n3ds_payload(_export(mount_path, log_callback=_n3ds_log))

    def pick_n3ds_uf2_file(self):
        """Escolher o UF2 híbrido que o usuário já baixou."""
        if self._picker is None:
            return _reject("Diálogo de arquivos indisponível.")
        try:
            cancelled, paths = self._picker.open_files(
                caption="Firmware híbrido do DSPico",
                filters=("Firmware UF2 (*.uf2)", "Todos os arquivos (*.*)"),
                multiple=False,
            )
        except Exception as e:
            return _reject(e)
        if cancelled or not paths:
            return {"success": True, "cancelled": True, "path": ""}
        return {"success": True, "cancelled": False, "path": redact_path(paths[0])}

    def download_n3ds_uf2(self, accept_unofficial=False):
        """Baixa o firmware híbrido (não oficial) do autor, só com True explícito da UI."""
        from core.dspico_uf2 import download_hybrid_uf2

        if accept_unofficial is not True:
            out = _reject(
                "Este firmware é feito por coderkei, sem ligação com o LNH team. "
                "Confirme que quer baixá-lo."
            )
            out["needs_confirm"] = True
            return out
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            with _track_op("download_n3ds_uf2"):
                result = download_hybrid_uf2(log_callback=add_log)
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()
        if not result["success"]:
            return _reject(result["error"])
        return {**result, "path": redact_path(result["path"])}

    def check_n3ds_uf2(self, uf2_path):
        """Valida e identifica o UF2 escolhido, sem gravar."""
        from core.dspico_uf2 import inspect_uf2

        src, err = self._host_file(uf2_path, "Arquivo UF2")
        if err:
            return _reject(err)
        try:
            return inspect_uf2(src)
        except Exception as e:
            return _reject(e)

    def flash_n3ds_uf2(self, rp2_mount_path, uf2_path):
        """Grava no DSPico em BOOTSEL um UF2 híbrido da allowlist."""
        from core.dspico import resolve_rp2_volume
        from core.dspico_uf2 import flash_known_uf2

        rp2_mount_path, err = _as_path_str(
            rp2_mount_path, label="caminho do volume RPI-RP2"
        )
        if err:
            return _reject(err)
        src, err = self._host_file(uf2_path, "Arquivo UF2")
        if err:
            return _reject(err)
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            with _track_op("flash_n3ds_uf2"):
                volume = resolve_rp2_volume(rp2_mount_path)
                if not volume:
                    return _reject(
                        "Volume não reconhecido como RPI-RP2 (BOOTSEL). Atualize a lista."
                    )
                result = flash_known_uf2(volume, src, log_callback=add_log)
                out = _api_result(
                    result["success"],
                    result["message"] if result["success"] else result["error"],
                )
                if result.get("uncertain"):
                    out["uncertain"] = True
                return out
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    def pick_dspico_rom_files(self):
        """Diálogo multiarquivo: ROMs DSPico (todos os emuladores) e arquivos."""
        if self._picker is None:
            return _reject("Diálogo de arquivos indisponível.")
        try:
            from core.dspico_emulators import dspico_rom_picker_filter_labels

            cancelled, paths = self._picker.open_files(
                caption="ROMs / arquivos DSPico",
                # pywebview rejeita '/' no rótulo do filtro (interpreta como separador).
                filters=dspico_rom_picker_filter_labels(),
                multiple=True,
            )
        except Exception as e:
            return _reject(e)
        if cancelled or not paths:
            return {"success": True, "cancelled": True, "paths": []}
        return {
            "success": True,
            "cancelled": False,
            "paths": [redact_path(p) for p in paths],
        }

    @_run_mount_op(min_free_mb=8, refuse_n3ds=True, fat32_only=True)
    def setup_hiya(self, mount_path, nand_path="", update_only=False, reset_saves=False):
        from core.hiya import install_hiya_cfw

        nand_path, err = _as_path_str(nand_path, label="caminho do nand.bin") if nand_path else ("", None)
        if err:
            return _reject(err)
        trusted = bool(nand_path) and nand_path.startswith("nand:")
        if trusted:
            nand_path, rejected = self._nand_from_ref(nand_path)
            if rejected:
                return rejected
        # nand_path opcional: string vazia = auto-detectar no cartão
        if nand_path is None:
            nand_path = ""
        flag, err = _as_bool(update_only, default=False)
        if err:
            return _reject(err)
        reset_flag, err = _as_bool(reset_saves, default=False)
        if err:
            return _reject(err)
        if not flag:
            # Só a instalação completa copia a SDNAND; atualizar troca um arquivo pequeno.
            ok, msg, _drive = preflight(mount_path, min_free_mb=512, fat32_only=True)
            if not ok:
                return _reject(msg)
        success, msg = install_hiya_cfw(
            mount_path,
            nand_path=nand_path or "",
            update_only=flag,
            reset_saves=reset_flag,
            trusted_nand=trusted,
            log_callback=add_log,
        )
        return _api_result(success, msg)

    @_run_mount_op(min_free_mb=8, refuse_n3ds=True, fat32_only=True)
    def setup_r4(self, mount_path, source_dir=""):
        # source_dir vem do JS (pode ser ~/… redigido); tipar + expanduser. Fora de
        # Downloads e do cache, só vale a pasta que saiu do diálogo nativo.
        if source_dir is None or source_dir == "":
            source_dir = ""
        else:
            source_dir, err = _as_path_str(source_dir, label="diretório de origem")
            if err:
                return _reject(err)
            source_dir = expand_user_path(source_dir)
        trusted = bool(source_dir) and os.path.realpath(source_dir) in self._picked_folders
        success, msg = install_r4_kernel(
            mount_path, source_dir, log_callback=add_log, trusted_source=trusted
        )
        return _api_result(success, msg)

    @_run_mount_op(min_free_mb=8, refuse_n3ds=True, fat32_only=True)
    def setup_gei(self, mount_path, source_dir=""):
        if source_dir is None or source_dir == "":
            source_dir = ""
        else:
            source_dir, err = _as_path_str(source_dir, label="diretório de origem")
            if err:
                return _reject(err)
            source_dir = expand_user_path(source_dir)
        success, msg = install_gei_kernel(
            mount_path, log_callback=add_log, source_dir=source_dir
        )
        return _api_result(success, msg)

    @_run_mount_op(min_free_mb=32, refuse_n3ds=True, fat32_only=True)
    def setup_gei_akmenu(self, mount_path):
        success, msg = install_gei_akmenu_next(mount_path, log_callback=add_log)
        return _api_result(success, msg)

    @_run_mount_op(min_free_mb=4, refuse_n3ds=True)
    def organize_roms(self, mount_path, layout="console"):
        from core.rom_cleaner import normalize_layout, organize_roms_directory

        mode = normalize_layout(layout)
        if mode is None:
            return _reject(
                "Layout inválido. Use: console, franchise ou both."
            )
        success, msg = organize_roms_directory(
            mount_path, log_callback=add_log, layout=mode
        )
        return _api_result(success, msg)

    def list_roms(self, mount_path):
        """Lista jogos/apps em /roms/ (leitura; OP_LOCK)."""
        from core.rom_manager import list_roms as do_list_roms

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return do_list_roms(mount_path)
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    def browse_roms(self, mount_path, rel_dir=""):
        """Pasta atual + árvore em uma só aquisição de OP_LOCK (evita falso 'em andamento')."""
        from core.rom_manager import browse_roms as do_browse_roms

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if rel_dir is None:
            rel_dir = ""
        if not isinstance(rel_dir, str) or "\x00" in rel_dir:
            return _reject("Pasta relativa inválida.")
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return do_browse_roms(mount_path, rel_dir)
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    def rom_details(self, mount_path, rel_path=""):
        """Detalhes de um jogo (capa, ícone, como roda) — leitura sob OP_LOCK."""
        from core.rom_manager import rom_details as do_rom_details

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        rel, err = _as_path_str(rel_path, label="caminho do jogo")
        if err:
            return _reject(err)
        if "\x00" in rel:
            return _reject("Caminho do jogo inválido.")
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return do_rom_details(mount_path, rel.replace("\\", "/").lstrip("/"))
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    @_run_mount_op(min_free_mb=1)
    def set_rom_artwork(self, mount_path, rel_path="", kind="boxart", source_path=""):
        """Grava capa ou ícone PNG no TWiLight (boxart/icons)."""
        from core.rom_manager import set_rom_artwork as do_set_rom_artwork

        rel, err = _as_path_str(rel_path, label="caminho do jogo")
        if err:
            return _reject(err)
        if "\x00" in rel:
            return _reject("Caminho do jogo inválido.")
        kind_s, err = _as_path_str(kind, label="tipo de arte")
        if err:
            return _reject(err)
        src, err = _as_path_str(source_path, label="imagem")
        if err:
            return _reject(err)
        src = expand_user_path(src) if src.startswith("~") else src
        success, msg, stats = do_set_rom_artwork(
            mount_path,
            rel.replace("\\", "/").lstrip("/"),
            kind_s.strip().lower(),
            src,
            log_callback=add_log,
        )
        result = _api_result(success, msg)
        result["stats"] = stats or {}
        return result

    def pick_image_file(self):
        """Diálogo para escolher PNG/BMP (capa/ícone TWiLight ou DSPico)."""
        if self._picker is None:
            return _reject("Diálogo de arquivos indisponível.")
        try:
            cancelled, paths = self._picker.open_files(
                caption="Capa ou ícone (PNG ou BMP)",
                filters=(
                    "PNG ou BMP (*.png *.bmp)",
                    "PNG (*.png)",
                    "BMP (*.bmp)",
                    "Todos os arquivos (*.*)",
                ),
                multiple=False,
            )
        except Exception as e:
            return _reject(e)
        if cancelled or not paths:
            return {"success": True, "cancelled": True, "path": ""}
        path = paths[0]
        low = path.lower()
        if not (low.endswith(".png") or low.endswith(".bmp")):
            return _reject(
                "Formato não suportado — use PNG ou BMP (não JPEG/WebP)."
            )
        return {
            "success": True,
            "cancelled": False,
            "path": redact_path(path),
        }

    @_run_mount_op(min_free_mb=1)
    def mkdir_rom_dir(self, mount_path, parent_rel="", name=""):
        from core.rom_manager import mkdir_rom_dir as do_mkdir_rom_dir

        parent = parent_rel if isinstance(parent_rel, str) else ""
        if "\x00" in parent:
            return _reject("Pasta pai inválida.")
        folder, err = _as_path_str(name, label="nome da pasta")
        if err:
            return _reject(err)
        success, msg, stats = do_mkdir_rom_dir(
            mount_path, parent, folder, log_callback=add_log
        )
        result = _api_result(success, msg)
        result["stats"] = stats or {}
        return result

    @_run_mount_op(min_free_mb=1)
    def move_roms(self, mount_path, rel_paths=None, dest_rel_dir=""):
        from core.rom_manager import move_roms as do_move_roms

        if rel_paths is None:
            rel_paths = []
        if not isinstance(rel_paths, (list, tuple)):
            return _reject("Lista de jogos inválida.")
        cleaned = []
        for raw in rel_paths:
            if not isinstance(raw, str):
                continue
            p, err = _as_path_str(raw, label="caminho relativo")
            if err:
                continue
            cleaned.append(p.replace("\\", "/").lstrip("/"))
        if not cleaned:
            return _reject("Nenhum jogo selecionado.")
        dest = dest_rel_dir if isinstance(dest_rel_dir, str) else ""
        if "\x00" in dest:
            return _reject("Destino inválido.")
        success, msg, stats = do_move_roms(
            mount_path, cleaned, dest_rel_dir=dest, log_callback=add_log
        )
        result = _api_result(success, msg)
        result["stats"] = stats or {}
        return result

    def pick_rom_files(self):
        """Diálogo multiarquivo: ROMs e compactados (.zip/.7z)."""
        if self._picker is None:
            return _reject("Diálogo de arquivos indisponível.")
        try:
            cancelled, paths = self._picker.open_files(
                caption="Importar ROMs e compactados",
                filters=(
                    "ROMs e compactados (*.nds *.dsi *.ids *.gba *.gb *.gbc *.nes "
                    "*.sfc *.smc *.md *.gen *.sms *.gg *.pce *.col *.a26 *.ws "
                    "*.ngp *.zip *.7z *.7zip)",
                    "ROMs (*.nds *.dsi *.ids *.gba *.gb *.gbc *.nes *.sfc *.smc "
                    "*.md *.gen *.sms *.gg *.pce *.col *.a26 *.ws *.ngp)",
                    "Compactados (*.zip *.7z *.7zip)",
                    "Todos os arquivos (*.*)",
                ),
                multiple=True,
            )
        except Exception as e:
            return _reject(e)
        if cancelled or not paths:
            return {"success": True, "cancelled": True, "paths": []}
        return {
            "success": True,
            "cancelled": False,
            "paths": [redact_path(p) for p in paths],
        }

    @_library_call
    def list_library_sources(self):
        from core.host_library import cache_info, list_sources

        return {"sources": list_sources(), "cache": cache_info()}

    @_library_call
    def connect_library_webdav(self, url, user="", password="", trust=""):
        """Cadastra o NAS do usuário. A senha fica só na memória."""
        from core.host_library import LibraryError, connect_webdav

        if not all(isinstance(v, str) and len(v) <= 2000 for v in (url, user, password, trust)):
            raise LibraryError("Dados do NAS inválidos.")
        return connect_webdav(url, user.strip(), password, trust)

    @_library_call
    def unlock_library_source(self, source_id, password):
        from core.host_library import LibraryError, unlock_source

        if not isinstance(source_id, str) or not isinstance(password, str) or len(password) > 2000:
            raise LibraryError("Dados do NAS inválidos.")
        return unlock_source(source_id, password)

    @_library_call
    def set_library_cache(self, limit_gb):
        from core.host_library import set_cache_limit

        return {"cache": set_cache_limit(limit_gb)}

    @_library_call
    def clear_library_cache(self):
        from core.host_library import clear_cache

        return {"cache": clear_cache()}

    @_library_call
    def add_library_source(self):
        """Abre o diálogo de pasta. O caminho fica no Python; a UI recebe id e nome."""
        from core.host_library import LibraryError, add_source

        if self._picker is None:
            raise LibraryError("Diálogo de pastas indisponível.")
        cancelled, folder = self._picker.open_folder(caption="Pasta com os seus jogos")
        if cancelled or not folder:
            return {"cancelled": True}
        return {"source": add_source(folder)}

    @_library_call
    def remove_library_source(self, source_id):
        from core.host_library import LibraryError, remove_source

        sid, err = _as_path_str(source_id, label="pasta")
        if err:
            raise LibraryError(err)
        remove_source(sid)
        return {}

    @_library_call
    def scan_library_source(self, source_id):
        from core.host_library import LibraryError, scan_source

        sid, err = _as_path_str(source_id, label="pasta")
        if err:
            raise LibraryError(err)
        return scan_source(sid)

    @_library_call
    def cancel_library_read(self):
        from core.host_library import request_cancel

        return {"active": request_cancel()}

    @_library_call
    def fetch_library_items(self, mount_path, source_id, item_ids=None, target="dspico"):
        """Traz os jogos para o computador, sem OP_LOCK. O lote vai para a importação."""
        from core.host_library import LibraryError, fetch_items

        mount, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            raise LibraryError(err)
        if not is_safe_mount_path(mount):
            raise LibraryError("Selecione o cartão novamente.")
        sid, err = _as_path_str(source_id, label="pasta")
        if err:
            raise LibraryError(err)
        if not isinstance(item_ids, (list, tuple)) or not isinstance(target, str):
            raise LibraryError("Lista de jogos inválida.")
        return fetch_items(sid, list(item_ids), mount, target)

    @_library_call
    def release_library_batch(self, token):
        from core.host_library import release_batch

        if isinstance(token, str):
            release_batch(token)
        return {}

    @_library_call
    def pick_patch_input(self, kind):
        """Escolhe o jogo, o patch ou a pasta do resultado. A UI recebe id e nome."""
        from core.host_library import LibraryError
        from core.rom_patch import KINDS, PATCH_EXTS, remember_pick, rom_exts

        if self._picker is None:
            raise LibraryError("Diálogo de arquivos indisponível.")
        if not isinstance(kind, str) or kind not in KINDS:
            raise LibraryError("Escolha inválida.")
        if kind == "folder":
            cancelled, path = self._picker.open_folder(caption="Pasta do resultado")
        else:
            label, exts = ("Jogos", rom_exts()) if kind == "rom" else ("Patches", PATCH_EXTS)
            cancelled, paths = self._picker.open_files(
                caption=label,
                filters=[
                    f"{label} ({' '.join('*' + e for e in exts)})",
                    "Todos os arquivos (*.*)",
                ],
                multiple=False,
            )
            path = paths[0] if paths else ""
        if cancelled or not path:
            return {"cancelled": True}
        return {"pick": remember_pick(kind, path)}

    @_library_call
    def apply_rom_patch(self, rom_id, patch_id, folder_id="", mount_path=""):
        """Aplica o patch em uma cópia nova, sem OP_LOCK. O original não é alterado."""
        from core.host_library import LibraryError
        from core.rom_patch import apply_patch

        if not all(isinstance(v, str) for v in (rom_id, patch_id, folder_id, mount_path)):
            raise LibraryError("Escolha inválida.")
        return apply_patch(rom_id, patch_id, folder_id, mount_path)

    def pick_folder(self):
        """Diálogo para escolher pasta (ex.: backup de saves)."""
        if self._picker is None:
            return _reject("Diálogo de pastas indisponível.")
        try:
            cancelled, folder = self._picker.open_folder(caption="Escolher pasta")
        except Exception as e:
            return _reject(e)
        if cancelled or not folder:
            return {"success": True, "cancelled": True, "path": ""}
        self._picked_folders.add(os.path.realpath(folder))
        return {
            "success": True,
            "cancelled": False,
            "path": redact_path(folder),
        }

    def default_saves_backup_dir(self):
        """Pasta padrão sugerida para backup de saves (redigida)."""
        from core.rom_manager import default_saves_backup_dir

        try:
            return {
                "success": True,
                "path": redact_path(default_saves_backup_dir()),
            }
        except Exception as e:
            return _reject(e)

    @_run_mount_op(min_free_mb=8)
    def import_roms(
        self,
        mount_path,
        host_paths=None,
        layout="console",
        dest_rel_dir="",
        conflict_resolutions=None,
    ):
        from core.rom_cleaner import normalize_layout
        from core.rom_manager import (
            import_roms as do_import_roms,
            normalize_conflict_resolutions,
        )

        mode = normalize_layout(layout)
        if mode is None:
            return _reject("Layout inválido. Use: console, franchise ou both.")
        if host_paths is None:
            host_paths = []
        if not isinstance(host_paths, (list, tuple)):
            return _reject("Lista de arquivos inválida.")
        expanded = _expand_host_paths(host_paths)
        if not expanded:
            return _reject("Nenhum arquivo válido selecionado.")
        dest = dest_rel_dir if isinstance(dest_rel_dir, str) else ""
        if "\x00" in dest:
            return _reject("Destino inválido.")
        resolutions = normalize_conflict_resolutions(conflict_resolutions)
        if resolutions is None:
            return _reject("Resoluções de conflito inválidas.")
        success, msg, stats = do_import_roms(
            mount_path,
            expanded,
            layout=mode,
            dest_rel_dir=dest,
            log_callback=add_log,
            conflict_resolutions=resolutions,
        )
        result = _api_result(success, msg)
        result["stats"] = stats or {}
        return result

    def find_duplicate_roms(self, mount_path):
        from core.rom_manager import find_duplicate_roms as do_find_duplicate_roms

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return do_find_duplicate_roms(mount_path)
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    def check_rom_import_conflicts(
        self, mount_path, host_paths=None, layout="console", dest_rel_dir=""
    ):
        from core.rom_cleaner import normalize_layout
        from core.rom_manager import check_rom_import_conflicts as do_check_rom_import_conflicts

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        mode = normalize_layout(layout)
        if mode is None:
            return _reject("Layout inválido. Use: console, franchise ou both.")
        if host_paths is None:
            host_paths = []
        if not isinstance(host_paths, (list, tuple)):
            return _reject("Lista de arquivos inválida.")
        expanded = _expand_host_paths(host_paths)
        if not expanded:
            return _reject("Nenhum arquivo válido selecionado.")
        dest = dest_rel_dir if isinstance(dest_rel_dir, str) else ""
        if "\x00" in dest:
            return _reject("Destino inválido.")
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return do_check_rom_import_conflicts(
                mount_path, expanded, layout=mode, dest_rel_dir=dest
            )
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    @_run_mount_op(min_free_mb=1)
    def delete_roms(
        self,
        mount_path,
        rel_paths=None,
        save_mode="delete",
        backup_dir="",
        remove_boxart=True,
    ):
        from core.rom_manager import (
            default_saves_backup_dir,
            delete_roms as do_delete_roms,
            normalize_save_mode,
        )

        mode = normalize_save_mode(save_mode)
        if mode is None:
            return _reject("Modo de save inválido. Use: delete, backup ou keep.")
        if rel_paths is None:
            rel_paths = []
        if not isinstance(rel_paths, (list, tuple)):
            return _reject("Lista de jogos inválida.")
        cleaned_rels = []
        for raw in rel_paths:
            if not isinstance(raw, str):
                continue
            p, err = _as_path_str(raw, label="caminho relativo")
            if err:
                continue
            cleaned_rels.append(p.replace("\\", "/").lstrip("/"))
        if not cleaned_rels:
            return _reject("Nenhum jogo selecionado.")

        backup = ""
        if mode == "backup":
            if backup_dir:
                backup, err = _as_path_str(backup_dir, label="pasta de backup")
                if err:
                    return _reject(err)
                backup = expand_user_path(backup) if backup.startswith("~") else backup
            else:
                backup = default_saves_backup_dir()

        flag, err = _as_bool(remove_boxart, default=True)
        if err:
            return _reject(err)

        success, msg, stats = do_delete_roms(
            mount_path,
            cleaned_rels,
            save_mode=mode,
            backup_dir=backup,
            remove_boxart=flag,
            log_callback=add_log,
        )
        result = _api_result(success, msg)
        result["stats"] = stats or {}
        return result

    @_run_mount_op(skip_preflight=True)
    def sd_report(self, mount_path):
        from core.sd_utils import format_sd_report as do_sd_report

        success, msg = do_sd_report(mount_path, log_callback=add_log)
        return _api_result(success, msg)

    @_run_mount_op(min_free_mb=16)
    def install_homebrew(self, mount_path, app_id):
        from core.sd_utils import install_homebrew as do_install_homebrew

        app_id, err = _as_path_str(app_id, label="aplicação")
        if err:
            return _reject(err)
        success, msg = do_install_homebrew(
            mount_path, app_id, log_callback=add_log
        )
        return _api_result(success, msg)

    @_run_mount_op(min_free_mb=64)
    def install_cheats(self, mount_path, source_path=""):
        from core.sd_utils import install_cheats as do_install_cheats

        source = ""
        if source_path:
            source, err = self._host_file(source_path, "arquivo de cheats")
            if err:
                return _reject(err)
        success, msg = do_install_cheats(mount_path, log_callback=add_log, source=source)
        return _api_result(success, msg)

    @_run_mount_op(skip_preflight=True)
    def copy_nand_backup(self, mount_path):
        from core.sd_utils import copy_nand_backup as do_copy_nand_backup

        success, msg = do_copy_nand_backup(mount_path, log_callback=add_log)
        return _api_result(success, msg)

    @_run_mount_op(min_free_mb=32)
    def install_boxarts(self, mount_path):
        from core.artwork import install_boxarts as do_install_boxarts

        success, msg = do_install_boxarts(mount_path, log_callback=add_log)
        return _api_result(success, msg)

    def search_rom_artwork(
        self, mount_path, rel_path="", kind="boxart", query=""
    ):
        """Pesquisa capas/ícones TWiLight online (sem gravar)."""
        from core.artwork import search_rom_artwork as do_search_rom_artwork

        mount_path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(mount_path)
        if unsafe:
            return unsafe
        rel, err = _as_path_str(rel_path, label="caminho do jogo")
        if err:
            return _reject(err)
        if "\x00" in rel:
            return _reject("Caminho do jogo inválido.")
        kind_s = kind if isinstance(kind, str) else "boxart"
        q = query if isinstance(query, str) else ""
        if "\x00" in kind_s or "\x00" in q:
            return _reject("Parâmetros inválidos.")
        try:
            return do_search_rom_artwork(
                mount_path,
                rel.replace("\\", "/").lstrip("/"),
                kind=kind_s.strip().lower(),
                query=q,
                log_callback=add_log,
            )
        except Exception as e:
            return _reject(e)

    @_run_mount_op(min_free_mb=1)
    def apply_rom_artwork_url(
        self, mount_path, rel_path="", kind="boxart", url=""
    ):
        """Aplica capa/ícone TWiLight a partir de URL allowlisted."""
        from core.artwork import apply_rom_artwork_url as do_apply_rom_artwork_url

        rel, err = _as_path_str(rel_path, label="caminho do jogo")
        if err:
            return _reject(err)
        if "\x00" in rel:
            return _reject("Caminho do jogo inválido.")
        kind_s, err = _as_path_str(kind, label="tipo de arte")
        if err:
            return _reject(err)
        url_s, err = _as_path_str(url, label="URL")
        if err:
            return _reject(err)
        success, msg, stats = do_apply_rom_artwork_url(
            mount_path,
            rel.replace("\\", "/").lstrip("/"),
            kind_s.strip().lower(),
            url_s.strip(),
            log_callback=add_log,
        )
        result = _api_result(success, msg)
        result["stats"] = stats or {}
        return result

    @_run_mount_op(skip_preflight=True)
    def backup(self, mount_path):
        success, path = backup_drive(mount_path, log_callback=add_log)
        shown = redact_text(redact_path(path)) if path else path
        if success:
            return {"success": True, "message": f"Backup salvo em: {shown}"}
        return {
            "success": False,
            "error": f"Backup incompleto ou falhou. Pasta parcial: {shown}",
        }

    @_run_mount_op(min_free_mb=1)
    def clean_sd(self, mount_path):
        from core.cleaner import clean_macos_metadata

        success, msg = clean_macos_metadata(mount_path, log_callback=add_log)
        out = _api_result(success, msg)
        # clean_sd historicamente devolve message também em falha
        if not success:
            out["message"] = out.get("error")
        return out

    @_run_mount_op(min_free_mb=1, skip_preflight=True)
    def format_sd(self, mount_path, profile="default"):
        from core.disks import (
            cluster_bytes_for,
            format_sd_card,
            get_format_plan,
            normalize_profile,
        )

        prof = normalize_profile(profile)
        # Formatação: não exigir FAT no preflight (o objetivo é converter para FAT32).
        # Ainda valida removível via is_safe_mount_path no decorator e format_sd_card.
        plan = get_format_plan(mount_path, prof)
        cluster_bytes = plan.get("cluster_bytes") or cluster_bytes_for(prof)
        cluster_kb = int(cluster_bytes) // 1024
        add_log(f"Formatando unidade {mount_path} em FAT32 (cluster {cluster_kb} KB)...")
        if sys.platform == "darwin":
            add_log(
                "O macOS pode abrir uma janela do Terminal e pedir a senha de "
                f"administrador (cluster {cluster_kb} KB)."
            )
        # Cartão cheio ou com erro de escrita também precisa poder ser formatado.
        ok, msg, _drive = preflight(mount_path, for_format=True)
        if not ok:
            return _reject(msg)
        success, msg = format_sd_card(mount_path, profile=prof)
        add_log(msg)
        return _api_result(success, msg)

    @_run_mount_op(skip_preflight=True)
    def eject_card(self, mount_path):
        """Desmonta o cartão para ele poder ser retirado. Não altera arquivos."""
        from core.disks import eject_drive

        success, msg = eject_drive(mount_path)
        add_log(("⏏️ " if success else "⚠️ ") + msg)
        return _api_result(success, msg)

    def get_format_plan(self, mount_path, profile="default"):
        """Leitura: cluster, estilo de partição, tamanho e avisos. Fora do OP_LOCK."""
        from core.disks import get_format_plan as _plan, normalize_profile

        path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(path)
        if unsafe:
            return unsafe
        try:
            result = _plan(path, normalize_profile(profile))
        except Exception as e:
            return _reject(e)
        warnings = [redact_text(w) for w in result.get("warnings", [])]
        if result.get("success"):
            from core.n3ds_card import format_warning

            note = format_warning(path)
            if note:
                warnings.insert(0, note)
        result["warnings"] = warnings
        return result

    # --- Atualizações DSPico / Utilidades / prefs --------------------------

    def get_download_status(self, force=False):
        """Versão em uso e publicada de cada download. Só consulta, fora do OP_LOCK."""
        from core.latest import status

        flag, err = _as_bool(force, default=False)
        if err:
            return _reject(err)
        try:
            result = status(force=flag)
        except Exception as e:
            return _reject(e)
        for item in result["items"]:
            item["reason"] = redact_text(item["reason"])
        return result

    def check_dspico_updates(self, mount_path=""):
        from core.updates import check_dspico_updates as _check

        path = ""
        if isinstance(mount_path, str) and mount_path.strip():
            path, err = _as_path_str(mount_path, label="caminho do cartão")
            if err:
                return _reject(err)
        try:
            return _check(path or "", log_callback=add_log)
        except Exception as e:
            return _reject(e)

    def install_dspico_component(self, mount_path, component, channel="pinned", variant="official"):
        # Os dados da PicoDex ficam no computador: não tocam no cartão inserido.
        host_only = isinstance(component, str) and component.strip().lower() == "picodex"
        install = self._install_picodex_data if host_only else self._install_card_component
        return install(mount_path, component, channel, variant)

    @_run_mount_op(skip_preflight=True, op_name="install_dspico_component")
    def _install_picodex_data(self, mount_path, component, channel, variant):
        return self._install_component(mount_path, component, channel, variant)

    @_run_mount_op(min_free_mb=8, refuse_n3ds=True, op_name="install_dspico_component")
    def _install_card_component(self, mount_path, component, channel, variant):
        return self._install_component(mount_path, component, channel, variant)

    def _install_component(self, mount_path, component, channel, variant):
        from core.updates import install_dspico_component as _install

        if not isinstance(component, str) or not component.strip():
            return _reject("Componente inválido.")
        if not isinstance(channel, str) or channel.strip().lower() not in (
            "pinned",
            "latest",
        ):
            return _reject("Canal inválido (pinned ou latest).")
        if not isinstance(variant, str) or variant.strip().lower() not in ("official", "enhanced"):
            return _reject("Variante inválida (official ou enhanced).")
        return _install(
            mount_path,
            component.strip(),
            channel.strip().lower(),
            log_callback=add_log,
            variant=variant.strip().lower(),
        )

    @_run_mount_op(min_free_mb=4, refuse_n3ds=True)
    def install_dspico_usb_apps(self, mount_path):
        from core.latest import channel
        from core.updates import install_dspico_component as _install

        return _install(
            mount_path,
            "dspico-usb-examples",
            "latest" if channel() == "latest" else "pinned",
            log_callback=add_log,
        )

    def list_pico_themes(self, mount_path):
        from core.pico_themes import list_pico_themes as _list

        path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(path)
        if unsafe:
            return unsafe
        try:
            res = _list(path)
            if res.get("success") and "active" not in res:
                res["active"] = res.get("active_theme") or ""
            return res
        except Exception as e:
            return _reject(e)

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def set_pico_theme(self, mount_path, theme_folder):
        from core.pico_themes import set_pico_theme as _set

        if not isinstance(theme_folder, str) or not theme_folder.strip():
            return _reject("Pasta de tema inválida.")
        ok, msg, stats = _set(mount_path, theme_folder.strip())
        out = _api_result(ok, msg)
        out.update(stats or {})
        return out

    @_run_mount_op(min_free_mb=2, refuse_n3ds=True)
    def import_pico_theme(self, mount_path, source_path):
        from core.pico_themes import import_pico_theme as _import

        src, err = _as_path_str(source_path, label="fonte do tema")
        if err:
            return _reject(err)
        src = expand_user_path(src) if src.startswith("~") else src
        ok, msg, stats = _import(mount_path, src)
        out = _api_result(ok, msg)
        out.update(stats or {})
        return out

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def create_pico_material_theme(
        self, mount_path, name, r=109, g=139, b=255, dark=True
    ):
        from core.pico_themes import create_pico_material_theme as _create

        if not isinstance(name, str) or not name.strip():
            return _reject("Nome do tema inválido.")
        dark_b, err = _as_bool(dark, default=True)
        if err:
            return _reject(err)
        try:
            ri, gi, bi = int(r), int(g), int(b)
        except (TypeError, ValueError):
            return _reject("Cor RGB inválida.")
        ok, msg, stats = _create(mount_path, name.strip(), ri, gi, bi, dark=bool(dark_b))
        out = _api_result(ok, msg)
        out.update(stats or {})
        return out

    @_run_mount_op(min_free_mb=8)
    def generate_twilight_artwork_batch(self, mount_path):
        """Lote isolado TWiLight: boxart + ícones PNG com missing[]."""
        from core.artwork import generate_twilight_artwork_batch as do_generate_twilight_artwork_batch

        return do_generate_twilight_artwork_batch(mount_path, log_callback=add_log)

    # --- RouteDex (biblioteca nativa; baseado no PicoDex de rasalopa, MIT) ---

    def _routedex_read(self, mount_path, fn, *args):
        """Leitura RouteDex: valida a montagem, roda sob OP_LOCK sem preflight de escrita."""
        from core.routedex import RouteDexError

        path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(path)
        if unsafe:
            return unsafe
        if not OP_LOCK.acquire(blocking=False):
            return _reject("Outra operação já está em andamento. Aguarde.")
        try:
            return fn(path, *args)
        except RouteDexError as e:
            return _reject(str(e))
        except Exception as e:
            return _reject(e)
        finally:
            OP_LOCK.release()

    @staticmethod
    def _host_file(path_value, label):
        p, err = _as_path_str(path_value, label=label)
        if err:
            return None, err
        p = expand_user_path(p) if p.startswith("~") else p
        if not os.path.isfile(p):
            return None, f"{label}: arquivo não encontrado."
        return p, None

    def get_routedex_overview(self, mount_path):
        from core.routedex import gamedata_overview

        return self._routedex_read(mount_path, gamedata_overview)

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def toggle_routedex_flag(self, mount_path, rel, flag="favorite"):
        from core.routedex import toggle_flag

        r, err = _as_path_str(rel, label="jogo")
        if err:
            return _reject(err)
        return toggle_flag(mount_path, r, str(flag or ""), log=add_log)

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def set_routedex_stats(self, mount_path, rel, launch_count, play_minutes):
        from core.routedex import set_stats

        r, err = _as_path_str(rel, label="jogo")
        if err:
            return _reject(err)
        return set_stats(mount_path, r, launch_count, play_minutes, log=add_log)

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def prune_routedex_entries(self, mount_path, file_names):
        from core.routedex import prune_stale_entries

        if not isinstance(file_names, list):
            return _reject("Lista inválida.")
        return prune_stale_entries(mount_path, [str(n) for n in file_names][:5000], log=add_log)

    def check_routedex_health(self, mount_path):
        from core.routedex import check_health

        return self._routedex_read(mount_path, check_health)

    def get_routedex_compat(self, mount_path, rel):
        """Ficha de compatibilidade do Pico Loader para um jogo NDS (só leitura)."""
        from core.loader_compat import game_compat
        from core.routedex import resolve_card_path

        r, err = _as_path_str(rel, label="jogo")
        if err:
            return _reject(err)
        if not r.lower().endswith((".nds", ".dsi", ".srl")):
            return _reject("A ficha de compatibilidade é só para jogos de DS.")
        return self._routedex_read(mount_path, lambda p: game_compat(p, resolve_card_path(p, r)))

    # --- Vistas da PicoDex: biblioteca por sistema, galeria, capas, estatísticas

    def get_routedex_library(self, mount_path):
        from core.library_views import library_overview

        return self._routedex_read(mount_path, library_overview)

    def get_routedex_gallery(self, mount_path, system_id):
        from core.library_views import system_gallery

        return self._routedex_read(mount_path, system_gallery, str(system_id or "")[:16])

    def get_routedex_gallery_covers(self, mount_path, rels):
        from core.library_views import gallery_covers

        return self._routedex_read(mount_path, gallery_covers, rels if isinstance(rels, list) else [])

    def get_routedex_covers_by_name(self, mount_path, file_names):
        from core.library_views import gallery_covers_by_name

        return self._routedex_read(mount_path, gallery_covers_by_name, file_names if isinstance(file_names, list) else [])

    def get_missing_covers(self, mount_path):
        from core.library_views import missing_covers

        return self._routedex_read(mount_path, missing_covers)

    @_run_mount_op(min_free_mb=8, refuse_n3ds=True)
    def fetch_missing_covers(self, mount_path, rels):
        from core.library_views import fetch_missing_covers

        if not isinstance(rels, list):
            return _reject("Lista inválida.")
        return fetch_missing_covers(mount_path, [str(r) for r in rels][:500], log=add_log)

    def get_routedex_stats(self, mount_path):
        from core.library_views import play_stats

        return self._routedex_read(mount_path, play_stats)

    # --- Associações de arquivo (settings.json → fileAssociations)

    def get_file_associations(self, mount_path):
        from core.dspico import get_file_associations

        return self._routedex_read(mount_path, get_file_associations)

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def set_file_associations(self, mount_path, items):
        from core.dspico import set_file_associations

        ok, msg = set_file_associations(mount_path, items, log_callback=add_log)
        return _api_result(ok, msg)

    # --- Janela de capa e ícone / banner de pasta (PicoDex CoverPicker, BannerEditor)

    def _art_call(self, fn, *args):
        from core.art_picker import ArtPickerError
        from core.routedex import RouteDexError

        try:
            return fn(*args)
        except (ArtPickerError, RouteDexError) as e:
            return _reject(str(e))
        except Exception as e:
            return _reject(e)

    def get_art_picker_context(self, mount_path, rel):
        from core.art_picker import ArtPickerError, picker_context

        r, err = _as_path_str(rel, label="jogo")
        if err:
            return _reject(err)

        def run(p):
            try:
                return picker_context(p, r)
            except ArtPickerError as e:
                return _reject(str(e))

        return self._routedex_read(mount_path, run)

    def search_art_catalog(self, repo, query="", kind="boxarts", title="", game_code="", system_id=""):
        from core.art_picker import catalog_search

        return self._art_call(
            catalog_search, str(repo or ""), str(query or "")[:120], str(kind or "boxarts"),
            str(title or "")[:200], str(game_code or "")[:8], str(system_id or "")[:16],
        )

    def get_art_catalog_thumbs(self, repo, names, kind="boxarts"):
        from core.art_picker import catalog_thumbs

        return self._art_call(catalog_thumbs, str(repo or ""), names, str(kind or "boxarts"))

    def get_art_catalog_image(self, repo, name, kind="boxarts"):
        from core.art_picker import catalog_image

        return self._art_call(catalog_image, str(repo or ""), str(name or ""), str(kind or "boxarts"))

    def get_art_remote_image(self, url):
        from core.art_picker import remote_image

        return self._art_call(remote_image, str(url or ""))

    def pick_art_image(self):
        """Escolhe uma imagem do computador e devolve-a como data URL (a UI compõe)."""
        from core.art_picker import host_image

        if self._picker is None:
            return _reject("Diálogo de arquivos indisponível.")
        try:
            cancelled, paths = self._picker.open_files(
                caption="Escolher imagem",
                filters=("Imagens (*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp)", "Todos os arquivos (*.*)"),
                multiple=False,
            )
        except Exception as e:
            return _reject(e)
        if cancelled or not paths:
            return {"success": True, "cancelled": True}
        out = host_image(paths[0])
        if out.get("success"):
            out["name"] = os.path.basename(paths[0])
        return out

    def encode_art(self, kind, rgba_b64):
        from core.art_picker import encode_art

        return self._art_call(encode_art, str(kind or ""), rgba_b64)

    def get_icon_sources(self, mount_path, rel, query=""):
        """Candidatas a ícone (ROM, SteamGridDB, logos libretro). Rede sem OP_LOCK."""
        from core.art_picker import icon_sources

        path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(path)
        if unsafe:
            return unsafe
        r, err = _as_path_str(rel, label="jogo")
        if err:
            return _reject(err)
        return self._art_call(icon_sources, path, r, str(query or "")[:120])

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def save_game_art(self, mount_path, rel, cover_token=None, icon_token=None):
        from core.art_picker import save_art

        r, err = _as_path_str(rel, label="jogo")
        if err:
            return _reject(err)
        return self._art_call(save_art, mount_path, r, cover_token, icon_token, add_log)

    def get_banner_context(self, mount_path, rel_folder):
        from core.art_picker import ArtPickerError, banner_context

        rf, err = _as_path_str(rel_folder, label="pasta")
        if err:
            return _reject(err)

        def run(p):
            try:
                return banner_context(p, rf)
            except ArtPickerError as e:
                return _reject(str(e))

        return self._routedex_read(mount_path, run)

    def get_banner_icon_sources(self, mount_path, rel_folder, query="", game=""):
        from core.art_picker import banner_icon_sources

        path, err = _as_path_str(mount_path, label="caminho do cartão")
        if err:
            return _reject(err)
        unsafe = _reject_if_unsafe_mount(path)
        if unsafe:
            return unsafe
        rf, err = _as_path_str(rel_folder, label="pasta")
        if err:
            return _reject(err)
        return self._art_call(banner_icon_sources, path, rf, str(query or "")[:120], str(game or "")[:255])

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def save_folder_banner(self, mount_path, rel_folder, title, icon_token=None, keep_icon=False):
        from core.art_picker import save_banner

        rf, err = _as_path_str(rel_folder, label="pasta")
        if err:
            return _reject(err)
        keep, err = _as_bool(keep_icon, default=False)
        if err:
            return _reject(err)
        return self._art_call(save_banner, mount_path, rf, str(title or "")[:127], icon_token, keep, add_log)

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def remove_routedex_items(self, mount_path, rels):
        from core.routedex import remove_card_items

        if not isinstance(rels, list):
            return _reject("Lista inválida.")
        return remove_card_items(mount_path, [str(r) for r in rels][:5000], log=add_log)

    def list_routedex_screenshots(self, mount_path):
        from core.routedex import list_screenshots

        return self._routedex_read(mount_path, list_screenshots)

    def get_routedex_screenshot(self, mount_path, shot_id):
        from core.routedex import screenshot_data_url

        return self._routedex_read(
            mount_path, lambda p, s: {"success": True, "image": screenshot_data_url(p, s)}, str(shot_id or "")
        )

    def export_routedex_screenshot(self, mount_path, shot_id):
        from core.routedex import export_screenshot

        if self._picker is None:
            return _reject("Diálogo de arquivos indisponível.")
        cancelled, folder = self._picker.open_folder(caption="Salvar captura em")
        if cancelled or not folder:
            return {"success": True, "cancelled": True}
        sid = str(shot_id or "")
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", sid) or "captura"
        dest = os.path.join(folder, f"RoutePico_{safe}.png")
        return self._routedex_read(mount_path, export_screenshot, sid, dest)

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def delete_routedex_screenshot(self, mount_path, shot_id):
        from core.routedex import delete_screenshot

        return delete_screenshot(mount_path, str(shot_id or ""), log=add_log)

    def get_routedex_folder_art(self, mount_path, rel_folder):
        from core.routedex import folder_art_status

        rf, err = _as_path_str(rel_folder, label="pasta")
        if err:
            return _reject(err)
        return self._routedex_read(mount_path, folder_art_status, rf)

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def write_routedex_folder_cover(self, mount_path, rel_folder, image_path):
        from core.routedex import write_folder_cover

        rf, err = _as_path_str(rel_folder, label="pasta")
        if err:
            return _reject(err)
        img, err = self._host_file(image_path, "imagem")
        if err:
            return _reject(err)
        return write_folder_cover(mount_path, rf, img, log=add_log)

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def remove_routedex_folder_art(self, mount_path, rel_folder, kind):
        from core.routedex import remove_folder_art

        rf, err = _as_path_str(rel_folder, label="pasta")
        if err:
            return _reject(err)
        return remove_folder_art(mount_path, rf, str(kind or ""), log=add_log)

    def list_routedex_night_themes(self, mount_path):
        from core.routedex import list_night_themes

        return self._routedex_read(mount_path, list_night_themes)

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def generate_routedex_night_backgrounds(self, mount_path, theme_folder):
        from core.routedex import generate_night_backgrounds

        return generate_night_backgrounds(mount_path, str(theme_folder or ""), log=add_log)

    @_run_mount_op(min_free_mb=1, refuse_n3ds=True)
    def remove_routedex_night_backgrounds(self, mount_path, theme_folder):
        from core.routedex import remove_night_backgrounds

        return remove_night_backgrounds(mount_path, str(theme_folder or ""), log=add_log)

    def get_routedex_cheats(self, mount_path):
        from core.routedex import cheats_status

        return self._routedex_read(mount_path, cheats_status)

    def pick_cheats_file(self):
        """Escolher a base de cheats do TWiLight: usrcheat.dat, .zip ou .7z."""
        return self._pick_cheats("Base de cheats (*.dat;*.zip;*.7z)")

    def pick_usrcheat_file(self):
        """Escolher usrcheat.dat local (base de cheats R4/Pico Launcher)."""
        return self._pick_cheats("Base de cheats (*.dat)")

    def _pick_cheats(self, file_filter):
        if self._picker is None:
            return _reject("Diálogo de arquivos indisponível.")
        try:
            cancelled, paths = self._picker.open_files(
                caption="Base de cheats",
                filters=(file_filter, "Todos os arquivos (*.*)"),
                multiple=False,
            )
        except Exception as e:
            return _reject(e)
        if cancelled or not paths:
            return {"success": True, "cancelled": True, "path": ""}
        return {"success": True, "cancelled": False, "path": redact_path(paths[0])}

    @_run_mount_op(min_free_mb=64, refuse_n3ds=True)
    def import_routedex_cheats(self, mount_path, source_path):
        from core.routedex import RouteDexError, import_usrcheat

        src, err = self._host_file(source_path, "usrcheat.dat")
        if err:
            return _reject(err)
        try:
            return import_usrcheat(mount_path, src, log=add_log)
        except RouteDexError as e:
            return _reject(str(e))

    def get_prefs(self):
        from core.prefs import load_prefs
        from core.steamgriddb import normalize_api_key

        try:
            prefs = load_prefs()
            # Não devolver a chave em claro — só o estado configurado.
            out = {
                k: v for k, v in prefs.items() if k != "steamgriddb_api_key"
            }
            out["steamgriddb_configured"] = bool(
                normalize_api_key(prefs.get("steamgriddb_api_key"))
            )
            return {"success": True, "prefs": out}
        except Exception as e:
            return _reject(e)

    def set_prefs(self, prefs):
        from core.prefs import load_prefs, save_prefs
        from core.steamgriddb import normalize_api_key

        if not isinstance(prefs, dict):
            return _reject("Preferências inválidas.")
        # Merge com prefs existentes (UI pode enviar só o delta).
        merged = dict(load_prefs())
        for k, v in list(prefs.items())[:64]:
            if not isinstance(k, str) or len(k) > 64:
                continue
            if k == "steamgriddb_configured":
                continue
            if k == "download_channel" and v not in ("latest", "verified", None):
                return _reject("Canal de download inválido.")
            if k == "steamgriddb_api_key":
                if v is None or v == "":
                    merged.pop("steamgriddb_api_key", None)
                    continue
                key = normalize_api_key(v)
                if not key:
                    return _reject(
                        "Chave SteamGridDB inválida "
                        "(8–256 caracteres alfanuméricos)."
                    )
                merged["steamgriddb_api_key"] = key
                continue
            if isinstance(v, (str, int, float, bool)) or v is None:
                if isinstance(v, str) and len(v) > 2048:
                    continue
                if v is None:
                    merged.pop(k, None)
                else:
                    merged[k] = v
        ok, err, clean = save_prefs(merged)
        if not ok:
            return _reject(err or "Falha ao gravar preferências.")
        configured = bool(normalize_api_key(clean.get("steamgriddb_api_key")))
        safe = {k: v for k, v in clean.items() if k != "steamgriddb_api_key"}
        safe["steamgriddb_configured"] = configured
        return {"success": True, "prefs": safe}


def _user_data_dir() -> str:
    """Pasta de dados do usuário (compat; preferir core.prefs.user_data_dir)."""
    from core.prefs import user_data_dir

    return user_data_dir()


def start_app():
    from services import web_events
    from services.file_picker import FilePickerPort

    index_path = os.path.join(BASE_DIR, "static", "index.html")
    api = Api()
    picker = FilePickerPort()
    api.set_file_picker(picker)
    web_events.start()

    from core.logging_util import safe_print

    safe_print("\n=======================================================")
    safe_print(f"  Route 1 Studio {__version__} — App Desktop")
    safe_print("  Feche a janela para encerrar.")
    safe_print("=======================================================\n")
    add_log(f"Route 1 Studio {__version__} iniciado (pywebview).")

    icon_path = None
    for candidate in ("app-icon-512.png", "app-icon-256.png", "app-icon.png"):
        path = os.path.join(BASE_DIR, "static", "assets", candidate)
        if os.path.isfile(path):
            icon_path = path
            break

    storage = _user_data_dir()
    # Mesma cor do tema padrão (Studio Escuro, --c-bg) para não piscar branco
    # antes do HTML carregar.
    window = webview.create_window(
        "Route 1 Studio",
        url=index_path,
        js_api=api,
        width=1180,
        height=820,
        min_size=(960, 640),
        background_color="#0F1116",
    )
    picker.set_window(window)

    def on_closing():
        # Threads js_api não são daemon: fechar a meio de uma op deixa o processo
        # vivo (e o cartão a meio). Cancelar o fecho até a op terminar.
        if OP_LOCK.locked():
            add_log(
                "⚠️ Operação em andamento — aguarde terminar antes de fechar a janela."
            )
            return False
        try:
            from core import host_library

            host_library.shutdown()
        except Exception:
            pass
        try:
            web_events.stop(timeout=0.5)
        except Exception:
            pass
        return True

    window.events.closing += on_closing
    try:
        webview.start(
            icon=icon_path,
            private_mode=False,
            storage_path=storage,
        )
    finally:
        try:
            web_events.stop(timeout=1.0)
        except Exception:
            pass


if __name__ == "__main__":
    # Necessário em builds Windows (PyInstaller) para evitar reentrada do bootloader.
    if sys.platform.startswith("win"):
        import multiprocessing

        multiprocessing.freeze_support()
    start_app()
