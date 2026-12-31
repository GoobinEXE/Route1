"""Manutenção de um Nintendo 3DS já desbloqueado (cartão SD do console).

"Cartão do 3DS" é sempre o SD do console, nunca o microSD do DSPico. Este módulo
cobre o que vem depois do desbloqueio (core/n3ds.py): atualizar Luma3DS e GodMode9,
copiar a pasta "Nintendo 3DS" para o computador, importar os próprios .cia/.3dsx do
usuário, exportar as capturas do Luma3DS e instalar o TWiLight Menu++ do 3DS.

Regras do módulo (invariantes de AGENTS.md):
- Todo download passa por ``core.cache.active_artifact`` / ``ensure_cached``.
- Verificar cada cópia antes do replace; desfazer tudo em falha (UndoStack).
- Nunca perder dados do usuário: cópias aditivas, sem apagar o que não é do pacote.
- Nunca escrever em "Nintendo 3DS", /luma/config.ini, /luma/titles, nos /luma/payloads
  alheios, em /gm9/backups, /gm9/out nem nos scripts do usuário.
- Nunca pôr número de série nem nomes ID0/ID1 em log, resposta ou erro.
- Cancelamento cooperativo (core.progress) sem deixar cópia incompleta com nome de
  completa; recusar travessia de caminho e symlinks; nomes FAT sem diferenciar
  maiúsculas; arquivos ._ do macOS ignorados; checagem de espaço na origem e no destino.
"""

from __future__ import annotations

import errno
import hashlib
import os
import re
import shutil
import tempfile
from datetime import datetime
from typing import Any, Callable, NamedTuple, Optional

from core.cache import active_artifact, ensure_cache_dir
from core.disks import volume_identity
from core.latest import current_version, known_member_tag
from core.logging_util import emit_log
from core.privacy import redact_path
from core.progress import (
    OperationCancelled,
    ProgressTracker,
    check_cancelled,
)
from core.sdio import (
    UndoStack,
    copy_verified,
    flush_fd,
    sha256_from_media,
    sync_volume,
    uncache_fd,
)

# Reaproveita os utilitários já endurecidos do fluxo de desbloqueio.
from core.n3ds import (
    NINTENDO_DIR,
    N3dsError,
    _backup_original,
    _card_fs,
    _count,
    _desktop_dir,
    _drop_apple_double,
    _free_bytes,
    _fs_problem,
    _kept_text,
    _leftover_issue,
    _leftovers,
    _log_stale_partial,
    _preserve_boot_firm,
    _read_firm,
    _remove_quiet,
    _require_card,
    _require_same_card,
    _resolve,
    _rollback,
    _scan_ids,
    _sha256,
    _unique_path,
    _user_error,
    classify_firm,
)

_CHUNK = 1024 * 1024
_FAT32_MAX_FILE = 4 * 1024**3  # limite de tamanho de arquivo em FAT32
_FREE_MARGIN_BYTES = 32 * 1024 * 1024
_MAX_BMP_BYTES = 32 * 1024 * 1024
_FAT_FORBIDDEN_RE = re.compile(r'[<>:"|?*\x00-\x1f]')
_BAK_SUFFIX = ".bak_n3dsm"
_JUNK_NAMES = {".ds_store", "thumbs.db", "desktop.ini"}
# Nomes de dispositivo do Windows: "con.cia" não pode ser criado nem apagado lá.
_WINDOWS_RESERVED = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"{port}{n}" for port in ("com", "lpt") for n in range(1, 10)}
)

SCREENSHOTS_REL = "luma/screenshots"
GM9_REL = "gm9"
GODMODE9_PAYLOAD_REL = "luma/payloads/GodMode9.firm"

_LUMA_KEY = "n3ds_luma"
_GODMODE9_KEY = "n3ds_godmode9"
_TWILIGHT_3DS_KEY = "twilight_3ds_7z"

# O pin não passa pelo registro de core.latest: sem isto, o GodMode9 instalado a partir
# dele apareceria como versão desconhecida. Atualizar junto com o pin.
PINNED_GODMODE9_FIRM = {
    "596a3d5af92d60e6c39612a33a90c095c37e822f4a4351b4b4100e026249c9cc": "v2.2.3",
}


class _Item(NamedTuple):
    src: str
    rel: str
    sha256: str


# --- Validação de pacotes (usada por core.latest) -----------------------------


def locate_godmode9_root(root: str) -> str:
    """Pasta com GodMode9.firm + gm9/ (o zip oficial não aninha, mas aceitamos)."""
    if os.path.isfile(os.path.join(root, "GodMode9.firm")):
        return root
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return root
    for name in names:
        cand = os.path.join(root, name)
        if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, "GodMode9.firm")):
            return cand
    return root


def godmode9_tree_ok(path: str) -> tuple[bool, str]:
    """Pacote GodMode9 (d0k3/GodMode9): GodMode9.firm íntegro + pasta gm9/."""
    if not path or not os.path.isdir(path):
        return False, "pasta do GodMode9 inexistente"
    firm = os.path.join(path, "GodMode9.firm")
    if not os.path.isfile(firm):
        return False, "falta o GodMode9.firm"
    try:
        if _read_firm(firm) is None:
            return False, "o GodMode9.firm está corrompido"
    except OSError:
        return False, "não foi possível ler o GodMode9.firm"
    if not os.path.isdir(os.path.join(path, "gm9")):
        return False, "falta a pasta gm9"
    return True, "ok"


def locate_twilight_3ds_root(root: str) -> str:
    """Pasta com BOOT.NDS do TWiLight Menu++ do 3DS."""
    if os.path.isfile(os.path.join(root, "BOOT.NDS")):
        return root
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return root
    for name in names:
        cand = os.path.join(root, name)
        if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, "BOOT.NDS")):
            return cand
    return root


def twilight_3ds_tree_ok(path: str) -> tuple[bool, str]:
    """Pacote TWiLightMenu-3DS: BOOT.NDS + _nds/TWiLightMenu + nds-bootstrap."""
    from core.validate import validate_nds_header

    if not path or not os.path.isdir(path):
        return False, "pasta do TWiLight Menu++ (3DS) inexistente"
    boot = os.path.join(path, "BOOT.NDS")
    if not os.path.isfile(boot):
        return False, "falta o BOOT.NDS"
    ok, msg = validate_nds_header(boot)
    if not ok:
        return False, f"BOOT.NDS inválido: {msg}"
    if not os.path.isdir(os.path.join(path, "_nds", "TWiLightMenu")):
        return False, "falta _nds/TWiLightMenu"
    if not os.path.isfile(os.path.join(path, "_nds", "nds-bootstrap-release.nds")):
        return False, "falta _nds/nds-bootstrap-release.nds"
    return True, "ok"


# --- Helpers de caminho / cartão ----------------------------------------------


def _require_read_card(mount_path: str) -> str:
    """Confirma volume removível para leitura; devolve o tipo de FS. Não exige FAT32."""
    kind = _card_fs(mount_path)
    if kind is None:
        raise N3dsError(
            "Unidade não reconhecida como volume removível/USB/SD. Atualize a lista e "
            "selecione o cartão do 3DS de novo."
        )
    return kind


def _safe_component(name: str) -> bool:
    """Nome que o FAT aceita sem alterar (sem barra, reservado, ponto ou espaço final)."""
    return (
        bool(name)
        and name not in (".", "..")
        and "/" not in name
        and "\\" not in name
        and name == name.rstrip(" .")
        and name.split(".")[0].rstrip().lower() not in _WINDOWS_RESERVED
        and not _FAT_FORBIDDEN_RE.search(name)
    )


def _rel_is_safe(rel: str) -> bool:
    parts = rel.replace("\\", "/").split("/")
    if not parts or any(p in ("", ".", "..") or "\x00" in p for p in parts):
        return False
    return parts[0].lower() != NINTENDO_DIR.lower()


def _is_junk(name: str) -> bool:
    low = name.lower()
    return name.startswith("._") or low in _JUNK_NAMES


def _tree_items(root: str, rel_prefix: str = "") -> list[_Item]:
    """Itens (src, rel, sha) de uma árvore extraída, sem lixo do sistema nem symlinks."""
    items: list[_Item] = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not _is_junk(d))
        for name in sorted(files):
            if _is_junk(name):
                continue
            src = os.path.join(folder, name)
            if os.path.islink(src):
                raise N3dsError("O pacote oficial contém um symlink: recusado.")
            rel = os.path.relpath(src, root).replace(os.sep, "/")
            if rel_prefix:
                rel = f"{rel_prefix}/{rel}"
            items.append(_Item(src, rel, _sha256(src)))
    return items


def _extract_cached(key: str, kind: str, tmp: str, log_callback=None) -> tuple[str, dict[str, Any]]:
    """Baixa (porta única), extrai com segurança e devolve (pasta, artefato)."""
    from core.twilight import _extract_7z_safe, _extract_zip_safe

    artifact = active_artifact(key, log_callback)
    dest = os.path.join(tmp, key)
    os.makedirs(dest)
    if kind == "zip":
        _extract_zip_safe(artifact["path"], dest)
    else:
        _extract_7z_safe(artifact["path"], dest)
    return dest, artifact


# --- Gravação no cartão com rollback ------------------------------------------


def _make_parents(mount_path: str, dst: str, undo: UndoStack) -> None:
    missing = []
    folder = os.path.dirname(dst)
    while folder and folder != mount_path and not os.path.isdir(folder):
        missing.append(folder)
        folder = os.path.dirname(folder)
    if missing:
        undo.push_remove(missing[-1])
        os.makedirs(os.path.dirname(dst), exist_ok=True)


def _check_targets(mount_path: str, plan: list[_Item], forbid: Callable[[str], Optional[str]]) -> None:
    for item in plan:
        if not _rel_is_safe(item.rel):
            raise N3dsError("Destino recusado no cartão do 3DS.")
        reason = forbid(item.rel)
        if reason:
            raise N3dsError(reason)
        parts = item.rel.split("/")
        for depth in range(1, len(parts)):
            folder = _resolve(mount_path, "/".join(parts[:depth]))
            if os.path.exists(folder) and not os.path.isdir(folder):
                raise N3dsError(
                    f"No cartão do 3DS, \"{'/'.join(parts[:depth])}\" é um arquivo, mas o "
                    "pacote precisa de uma pasta com esse nome. Renomeie-o e tente de novo."
                )
        if os.path.isdir(_resolve(mount_path, item.rel)):
            raise N3dsError(
                f"No cartão do 3DS, \"{item.rel}\" é uma pasta, mas o pacote precisa de um "
                "arquivo com esse nome. Renomeie-a e tente de novo."
            )
    # Arquivo novo ocupa o próprio tamanho; o que substitui convive com a cópia de reserva.
    need = _FREE_MARGIN_BYTES
    for item in plan:
        old = _resolve(mount_path, item.rel)
        need += os.path.getsize(item.src)
        need += os.path.getsize(old) if os.path.isfile(old) else 0
    if _free_bytes(mount_path) < need:
        raise N3dsError(
            "Espaço livre insuficiente no cartão do 3DS: são necessários cerca de "
            f"{need // (1024 * 1024) + 1} MB."
        )


def _apply_items(
    mount_path: str,
    plan: list[_Item],
    op: str,
    log_callback=None,
    *,
    forbid: Callable[[str], Optional[str]] = lambda _rel: None,
) -> tuple[int, Optional[str]]:
    """Grava ``plan`` no cartão (aditivo, verify-before-replace, rollback).

    Devolve (arquivos escritos, nome do boot.firm guardado ou None).
    """
    mount_path = mount_path.rstrip("/\\") or mount_path
    if os.name == "nt" and mount_path.endswith(":"):
        mount_path += "\\"
    _check_targets(mount_path, plan, forbid)
    undo = UndoStack()
    baks: list[str] = []
    written = 0
    kept: Optional[str] = None
    tracker = ProgressTracker(
        op,
        label="Gravando no cartão do 3DS…",
        total_items=len(plan),
        total_bytes=sum(os.path.getsize(i.src) for i in plan),
    )
    tracker.tick(force=True)
    try:
        for item in plan:
            check_cancelled()
            size = os.path.getsize(item.src)
            dst = _resolve(mount_path, item.rel)
            if os.path.isfile(dst):
                if (
                    os.path.getsize(dst) == size
                    and _sha256(dst, check_cancelled) == item.sha256
                ):
                    tracker.advance_item(bytes_delta=size, skipped=True)
                    continue
                if item.rel.lower() == "boot.firm" and classify_firm(dst)[0] != "luma":
                    kept = _preserve_boot_firm(mount_path, undo, log_callback)
                baks.append(_backup_original(dst, _BAK_SUFFIX, undo))
            else:
                _make_parents(mount_path, dst, undo)
                undo.push_remove(dst)
                _log_stale_partial(mount_path, dst, log_callback)
            copy_verified(
                item.src, dst, item.sha256, log_callback, cancel_check=check_cancelled
            )
            written += 1
            tracker.advance_item(bytes_delta=size, label=item.rel, written=True)
        sync_volume(mount_path)
    except BaseException as e:
        _rollback(mount_path, undo, baks, e, tracker, log_callback)
        raise
    for bak in baks:
        _remove_quiet(bak)
    _drop_apple_double(mount_path, plan, kept)
    sync_volume(mount_path)
    tracker.finish("Concluído")
    return written, kept


# --- Estado (get_n3ds_maintenance) --------------------------------------------


def _luma_state(mount_path: str, latest_known: Optional[str]) -> dict[str, Any]:
    from core.latest import compare_tags

    boot = _resolve(mount_path, "boot.firm")
    if not os.path.isfile(boot):
        return {"installed": None, "latest_known": latest_known, "state": "missing"}
    kind, version = classify_firm(boot)
    if kind == "corrupt":
        return {"installed": None, "latest_known": latest_known, "state": "corrupt"}
    if kind != "luma":
        return {"installed": None, "latest_known": latest_known, "state": "unknown"}
    state = "unknown"
    if version and latest_known:
        order = compare_tags(version, latest_known)
        if order is None:
            state = "unknown"
        elif order < 0:
            state = "update"
        else:
            state = "current"
    installed = f"v{version}" if version else None
    return {"installed": installed, "latest_known": latest_known, "state": state}


def _godmode9_state(mount_path: str, latest_known: Optional[str]) -> dict[str, Any]:
    from core.latest import compare_tags

    firm = _resolve(mount_path, GODMODE9_PAYLOAD_REL)
    if not os.path.isfile(firm):
        return {"installed": None, "latest_known": latest_known, "state": "missing"}
    try:
        if _read_firm(firm) is None:
            return {"installed": None, "latest_known": latest_known, "state": "corrupt"}
        digest = _sha256(firm)
    except OSError:
        return {"installed": None, "latest_known": latest_known, "state": "unknown"}
    tag = known_member_tag(
        _GODMODE9_KEY, "GodMode9.firm", digest
    ) or PINNED_GODMODE9_FIRM.get(digest)
    if not tag:
        return {"installed": None, "latest_known": latest_known, "state": "unknown"}
    state = "current"
    if latest_known:
        order = compare_tags(tag, latest_known)
        if order is not None and order < 0:
            state = "update"
    return {"installed": tag, "latest_known": latest_known, "state": state}


def _screenshot_files(mount_path: str) -> list[str]:
    folder = _resolve(mount_path, SCREENSHOTS_REL)
    out: list[str] = []
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in sorted(names):
        if _is_junk(name) or not name.lower().endswith(".bmp"):
            continue
        path = os.path.join(folder, name)
        if os.path.isfile(path) and not os.path.islink(path):
            out.append(name)
    return out


def _walk_error(e: OSError) -> None:
    raise N3dsError(
        "Parte da pasta \"Nintendo 3DS\" não pôde ser lida. Verifique o cartão antes de "
        "continuar."
    ) from e


def _folder_size(root: str) -> tuple[int, int]:
    """(nº arquivos, bytes) de uma árvore, ignorando symlinks e lixo do sistema.

    Uma pasta ilegível é erro: um total menor passaria por backup completo.
    """
    files = total = 0
    for folder, dirs, names in os.walk(root, onerror=_walk_error):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(folder, d))]
        for name in names:
            path = os.path.join(folder, name)
            if os.path.islink(path) or _is_junk(name):
                continue
            total += os.path.getsize(path)
            files += 1
    return files, total


def get_n3ds_maintenance(mount_path: str) -> dict[str, Any]:
    """Estado de manutenção do cartão do 3DS (só leitura). Não acessa a rede."""
    if not mount_path or not isinstance(mount_path, str) or not os.path.isdir(mount_path):
        return {"success": False, "error": "Caminho do cartão do 3DS inexistente."}
    try:
        kind = _require_read_card(mount_path)
        issues: list[dict[str, str]] = []

        def issue(level: str, text: str) -> None:
            issues.append({"level": level, "text": text})

        ids = _scan_ids(mount_path)
        if ids["mset9"]:
            issue(
                "error",
                "O cartão está no meio do processo do MSET9. Conclua ou remova o MSET9 "
                "antes de usar a manutenção.",
            )
        fs_problem = _fs_problem(kind)
        if fs_problem:
            issue("warn", fs_problem)
        has_luma = os.path.isdir(_resolve(mount_path, "luma"))
        if not has_luma:
            issue(
                "info",
                "O cartão não tem a pasta luma. A manutenção assume um console já "
                "desbloqueado com o Luma3DS.",
            )

        luma_latest = current_version(_LUMA_KEY).get("tag")
        gm9_latest = current_version(_GODMODE9_KEY).get("tag")
        luma = _luma_state(mount_path, luma_latest)
        godmode9 = _godmode9_state(mount_path, gm9_latest)
        if luma["state"] == "corrupt":
            issue("error", "O boot.firm (Luma3DS) do cartão está corrompido.")
        if godmode9["state"] == "corrupt":
            issue("warn", "O GodMode9.firm do cartão está corrompido.")

        leftovers = _leftovers(mount_path)
        leftover_issue = _leftover_issue(leftovers)
        if leftover_issue:
            issue(*leftover_issue)

        shots = _screenshot_files(mount_path)
        shots_bytes = 0
        for name in shots:
            try:
                shots_bytes += os.path.getsize(_resolve(mount_path, f"{SCREENSHOTS_REL}/{name}"))
            except OSError:
                continue

        n3ds_root = _resolve(mount_path, NINTENDO_DIR)
        n3ds_exists = os.path.isdir(n3ds_root)
        n3ds_bytes: Optional[int] = None
        if n3ds_exists:
            try:
                _files, n3ds_bytes = _folder_size(n3ds_root)
            except (N3dsError, OSError):
                issue("warn", "Parte da pasta \"Nintendo 3DS\" não pôde ser lida.")

        return {
            "success": True,
            "luma": luma,
            "godmode9": godmode9,
            "screenshots": {"count": len(shots), "total_bytes": shots_bytes},
            "nintendo_3ds": {"exists": n3ds_exists, "total_bytes": n3ds_bytes},
            "leftovers": leftovers,
            "issues": issues,
        }
    except Exception as e:
        return {"success": False, "error": _user_error(e)}


# --- Atualizar componentes (update_n3ds_component) ----------------------------


def _ensure_updatable(mount_path: str, component: str) -> None:
    """Só atualiza com /luma presente e sem fase de desbloqueio/MSET9 pendente."""
    _require_card(mount_path, writing=True)  # FAT32 + recusa MSET9
    if not os.path.isdir(_resolve(mount_path, "luma")):
        raise N3dsError(
            "O cartão do 3DS não tem a pasta luma. A manutenção vale para um console já "
            "desbloqueado; ligue o console com este cartão até o Luma3DS abrir."
        )
    boot = _resolve(mount_path, "boot.firm")
    kind = classify_firm(boot)[0] if os.path.isfile(boot) else None
    if kind == "safeb9s":
        raise N3dsError(
            "O boot.firm do cartão ainda é o SafeB9SInstaller: o desbloqueio não terminou. "
            "Conclua a fase do Luma3DS antes de atualizar."
        )
    if kind == "other" and component == "luma":
        raise N3dsError(
            "O boot.firm do cartão é de outro programa. Guarde esse arquivo com outro nome "
            "antes de instalar o Luma3DS."
        )
    if os.path.isfile(_resolve(mount_path, "SafeB9SInstaller.bin")):
        raise N3dsError(
            "Há arquivos de desbloqueio no cartão. Conclua o desbloqueio antes de usar a "
            "manutenção."
        )


def _forbid_luma(rel: str) -> Optional[str]:
    low = rel.lower()
    if low == "luma/config.ini" or low.startswith("luma/titles/") or low.startswith("luma/payloads/"):
        return "A atualização do Luma3DS não altera a sua configuração nem os seus payloads."
    return None


def _forbid_godmode9(rel: str) -> Optional[str]:
    low = rel.lower()
    if low.startswith("gm9/backups/") or low.startswith("gm9/out/"):
        return "A atualização do GodMode9 não toca em gm9/backups nem em gm9/out."
    if low == "luma/config.ini" or low.startswith("luma/titles/"):
        return "A atualização não altera a configuração do Luma3DS."
    if low.startswith("luma/payloads/") and low != GODMODE9_PAYLOAD_REL.lower():
        return "A atualização do GodMode9 só grava o próprio payload."
    return None


def _luma_plan(tmp: str, log_callback=None) -> list[_Item]:
    root, _art = _extract_cached(_LUMA_KEY, "zip", tmp, log_callback)
    boot = os.path.join(root, "boot.firm")
    if not os.path.isfile(boot) or classify_firm(boot)[0] != "luma":
        raise N3dsError("O pacote do Luma3DS não traz um boot.firm válido.")
    if not os.path.isfile(os.path.join(root, "boot.3dsx")):
        raise N3dsError("O pacote do Luma3DS não traz o boot.3dsx.")
    return _tree_items(root)


def _godmode9_plan(tmp: str, log_callback=None) -> list[_Item]:
    root, _art = _extract_cached(_GODMODE9_KEY, "zip", tmp, log_callback)
    src = locate_godmode9_root(root)
    ok, msg = godmode9_tree_ok(src)
    if not ok:
        raise N3dsError(f"O pacote do GodMode9 está incompleto: {msg}.")
    firm = os.path.join(src, "GodMode9.firm")
    plan = [_Item(firm, GODMODE9_PAYLOAD_REL, _sha256(firm))]
    gm9_src = os.path.join(src, "gm9")
    for item in _tree_items(gm9_src, rel_prefix="gm9"):
        low = item.rel.lower()
        if low.startswith("gm9/backups/") or low.startswith("gm9/out/"):
            continue  # nunca sobrescreve backups/saídas do usuário
        plan.append(item)
    return plan


def update_n3ds_component(mount_path: str, component: str, log_callback=None) -> dict[str, Any]:
    """Atualiza "luma" ou "godmode9" no cartão do 3DS (download + verify + rollback)."""
    try:
        if component not in ("luma", "godmode9"):
            raise N3dsError("Componente de manutenção desconhecido.")
        card = volume_identity(mount_path)
        _ensure_updatable(mount_path, component)
        with tempfile.TemporaryDirectory(dir=ensure_cache_dir(), prefix="n3dsm_") as tmp:
            if component == "luma":
                plan = _luma_plan(tmp, log_callback)
                forbid = _forbid_luma
                op, label = "update_n3ds_luma", "Luma3DS"
            else:
                plan = _godmode9_plan(tmp, log_callback)
                forbid = _forbid_godmode9
                op, label = "update_n3ds_godmode9", "GodMode9"
            check_cancelled()
            _require_same_card(mount_path, card)
            _ensure_updatable(mount_path, component)
            written, kept = _apply_items(mount_path, plan, op, log_callback, forbid=forbid)
        message = (
            f"{label} atualizado no cartão do 3DS "
            f"({_count(written, 'arquivo gravado', 'arquivos gravados')})."
            + _kept_text(kept)
        )
        emit_log(log_callback, f"✅ {message}")
        return {"success": True, "message": message, "error": None}
    except OperationCancelled:
        raise
    except Exception as e:
        return {"success": False, "message": None, "error": _user_error(e)}


# --- Pasta "Nintendo 3DS": cópia para o computador ----------------------------


def _n3ds_folder(mount_path: str) -> Optional[str]:
    root = _resolve(mount_path, NINTENDO_DIR)
    return root if os.path.isdir(root) else None


def _copy_verified_cancellable(src: str, dst: str, tracker: ProgressTracker) -> None:
    """Cópia .partial → replace com releitura; cancelável entre blocos."""
    partial = dst + ".partial"
    h = hashlib.sha256()
    try:
        with open(src, "rb") as fin, open(partial, "wb") as fout:
            uncache_fd(fout.fileno())
            while True:
                check_cancelled()
                chunk = fin.read(_CHUNK)
                if not chunk:
                    break
                h.update(chunk)
                fout.write(chunk)
                tracker.add_bytes(len(chunk))
                tracker.tick()
            fout.flush()
            flush_fd(fout.fileno())
        if sha256_from_media(partial, check_cancelled) != h.hexdigest():
            raise N3dsError(
                "A cópia no computador não conferiu na releitura. Verifique o disco e "
                "tente de novo."
            )
        os.replace(partial, dst)
    finally:
        _remove_quiet(partial)


def backup_n3ds_folder(mount_path: str, log_callback=None) -> dict[str, Any]:
    """Copia a pasta "Nintendo 3DS" para o computador, com verificação e cancelamento.

    A cópia é feita numa pasta com o sufixo _INCOMPLETO, que só ganha o nome final
    quando todos os arquivos foram lidos e conferidos. Um arquivo ilegível não descarta
    os outros; o cancelamento apaga a pasta. Nenhum nome ID0/ID1 entra em log ou resposta.
    """
    staging = ""
    copied = 0
    reason = ""
    tracker: Optional[ProgressTracker] = None
    try:
        _require_read_card(mount_path)
        root = _n3ds_folder(mount_path)
        if root is None:
            raise N3dsError(
                "O cartão do 3DS não tem a pasta \"Nintendo 3DS\". Ligue o console com o "
                "cartão para criá-la."
            )
        files, total = _folder_size(root)
        if files == 0:
            raise N3dsError("A pasta \"Nintendo 3DS\" do cartão está vazia.")
        desktop = _desktop_dir()
        if _free_bytes(desktop) < total + 64 * 1024 * 1024:
            raise N3dsError(
                "Espaço insuficiente no computador: a pasta ocupa cerca de "
                f"{total // (1024 * 1024) + 1} MB."
            )
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        final_dir = _unique_path(desktop, f"Backup_Nintendo3DS_{stamp}", "")
        staging = _unique_path(desktop, f"{os.path.basename(final_dir)}_INCOMPLETO", "")
        os.makedirs(staging, mode=0o700)

        tracker = ProgressTracker(
            "backup_n3ds_folder",
            label="Copiando a pasta Nintendo 3DS…",
            total_items=files,
            total_bytes=total,
        )
        tracker.tick(force=True)
        for folder, dirs, names in os.walk(root, onerror=_walk_error):
            dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(folder, d)))
            rel_dir = os.path.relpath(folder, root)
            dst_dir = staging if rel_dir == "." else os.path.join(staging, rel_dir)
            os.makedirs(dst_dir, exist_ok=True)
            for name in sorted(names):
                src = os.path.join(folder, name)
                if os.path.islink(src) or _is_junk(name):
                    continue
                try:
                    _copy_verified_cancellable(src, os.path.join(dst_dir, name), tracker)
                except OSError as e:
                    reason = _host_write_error(e) if e.errno == errno.ENOSPC else _user_error(e)
                    tracker.advance_item(failed=True)
                    continue
                except N3dsError as e:
                    reason = _user_error(e)
                    tracker.advance_item(failed=True)
                    continue
                copied += 1
                tracker.advance_item(written=True)
        if reason:
            raise N3dsError(reason)
        if copied != files:
            raise N3dsError(
                "Faltaram arquivos na cópia em relação ao que existe no cartão."
            )
        os.replace(staging, final_dir)
        tracker.finish("Pasta copiada")
    except BaseException as e:
        cancelled = isinstance(e, OperationCancelled) or not isinstance(e, Exception)
        if staging and (cancelled or not copied):
            shutil.rmtree(staging, ignore_errors=True)
        if cancelled:
            raise
        error = _user_error(e)
        dest = ""
        if tracker is not None:
            tracker.finish("Cópia incompleta")
        if copied:
            dest = redact_path(staging)
            error = (
                f"A cópia da pasta \"Nintendo 3DS\" ficou incompleta. {error} Copiados e "
                f"conferidos: {copied} de {files}, em {dest}."
            )
        error += " Nada foi alterado no cartão."
        emit_log(log_callback, f"⚠️ {error}")
        return {
            "success": False,
            "message": None,
            "error": error,
            "dest": dest,
            "files": copied,
            "verified": copied,
            "incomplete": bool(copied),
        }

    dest = redact_path(final_dir)
    message = (
        f"{_count(copied, 'arquivo', 'arquivos')} da pasta \"Nintendo 3DS\" "
        f"{'copiado e conferido' if copied == 1 else 'copiados e conferidos'} para "
        f"{dest}. Nada foi alterado no cartão."
    )
    emit_log(log_callback, f"✅ {message}")
    return {"success": True, "message": message, "error": None, "dest": dest, "files": copied, "verified": copied}


# --- Importar .cia / .3dsx do usuário -----------------------------------------


def _is_cia(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(4)
    except OSError:
        return False
    # Cabeçalho CIA: tamanho do header = 0x2020 (little-endian) nos 4 primeiros bytes.
    return len(head) == 4 and int.from_bytes(head, "little") == 0x2020


def _is_3dsx(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"3DSX"
    except OSError:
        return False


def _import_plan_for(path: str) -> list[_Item]:
    """(src, rel) do que um caminho escolhido grava no cartão. Levanta N3dsError."""
    if os.path.islink(path):
        raise N3dsError("Arquivo recusado: é um atalho/symlink.")
    if not os.path.isfile(path):
        raise N3dsError("Arquivo não encontrado.")
    name = os.path.basename(path)
    low = name.lower()
    # O .3dsx ganha uma pasta com o nome sem a extensão, que segue as mesmas regras.
    stem = os.path.splitext(name)[0]
    if not _safe_component(name) or (low.endswith(".3dsx") and not _safe_component(stem)):
        raise N3dsError(
            f"O cartão não aceita o nome \"{name}\". Renomeie o arquivo no computador e "
            "tente de novo."
        )
    if low.endswith(".cia"):
        if not _is_cia(path):
            raise N3dsError(f"\"{name}\" não é um arquivo CIA válido.")
        _check_fat_size(path, name)
        return [_Item(path, f"cias/{name}", _sha256(path, check_cancelled))]
    if low.endswith(".3dsx"):
        if not _is_3dsx(path):
            raise N3dsError(f"\"{name}\" não é um aplicativo 3DSX válido.")
        _check_fat_size(path, name)
        out = [_Item(path, f"3ds/{stem}/{name}", _sha256(path, check_cancelled))]
        smdh = os.path.join(os.path.dirname(path), f"{stem}.smdh")
        if os.path.isfile(smdh) and not os.path.islink(smdh):
            _check_fat_size(smdh, os.path.basename(smdh))
            digest = _sha256(smdh, check_cancelled)
            out.append(_Item(smdh, f"3ds/{stem}/{stem}.smdh", digest))
        return out
    raise N3dsError(f"\"{name}\" não é um .cia nem um .3dsx.")


def _check_fat_size(path: str, name: str) -> None:
    if os.path.getsize(path) >= _FAT32_MAX_FILE:
        raise N3dsError(
            f"\"{name}\" tem 4 GB ou mais: o cartão em FAT32 do 3DS não aceita arquivos "
            "desse tamanho."
        )


def import_n3ds_files(
    mount_path: str, paths: Any, overwrite: bool = False, log_callback=None
) -> dict[str, Any]:
    """Importa .cia (→ /cias) e .3dsx (→ /3ds/<nome>/) do próprio usuário.

    A instalação do .cia é feita no console pelo FBI; este app só copia os arquivos.
    """
    try:
        card = volume_identity(mount_path)
        _require_card(mount_path, writing=True)
        if not isinstance(paths, (list, tuple)) or not paths:
            raise N3dsError("Nenhum arquivo escolhido.")
        from core.privacy import expand_user_path

        plan: list[_Item] = []
        for raw in paths:
            if not isinstance(raw, str) or "\x00" in raw or not raw.strip():
                raise N3dsError("Caminho de arquivo inválido.")
            src = raw.strip()
            src = expand_user_path(src) if src.startswith("~") else src
            plan.extend(_import_plan_for(src))
        rels = [item.rel.lower() for item in plan]
        if len(set(rels)) != len(rels):
            raise N3dsError(
                "Dois dos arquivos escolhidos têm o mesmo nome no cartão. Renomeie um deles."
            )

        # O SHA-256 de um .cia grande demora: o cartão pode ter sido trocado.
        check_cancelled()
        _require_same_card(mount_path, card)
        _require_card(mount_path, writing=True)
        conflicts = [
            item.rel for item in plan if os.path.isfile(_resolve(mount_path, item.rel))
        ]
        if conflicts and overwrite is not True:
            return {
                "success": False,
                "needs_confirm": True,
                "message": None,
                "error": (
                    "O cartão já tem arquivos com estes nomes. Os atuais serão substituídos."
                ),
                "conflicts": conflicts,
            }
        written, _kept = _apply_items(mount_path, plan, "import_n3ds_files", log_callback)
        message = (
            f"{_count(written, 'arquivo copiado', 'arquivos copiados')} para o cartão do 3DS."
        )
        if written < len(plan):
            same = _count(len(plan) - written, "já estava igual", "já estavam iguais")
            message += f" {same} no cartão."
        if any(rel.startswith("cias/") for rel in rels):
            message += " Instale os .cia no console pelo FBI, na pasta cias."
        if any(rel.startswith("3ds/") for rel in rels):
            message += " Os .3dsx aparecem no Homebrew Launcher."
        emit_log(log_callback, f"✅ {message}")
        return {"success": True, "message": message, "error": None, "files": written}
    except OperationCancelled:
        raise
    except Exception as e:
        return {"success": False, "message": None, "error": _user_error(e)}


# --- Capturas do Luma3DS ------------------------------------------------------


def _host_write_error(e: OSError) -> str:
    """Mensagem de falha de gravação no computador, sem citar o cartão."""
    if e.errno == errno.ENOSPC:
        return "O disco do computador ficou sem espaço."
    reason = e.strerror or "erro de gravação"
    return f"Falha ao gravar no computador ({reason}). Verifique o disco e tente de novo."


def _check_bmp_complete(data: bytes) -> None:
    """Recusa BMP cujo arquivo termina antes do fim da paleta ou dos pixels declarados."""
    if len(data) < 54 or data[:2] != b"BM":
        raise ValueError("Não é BMP.")
    pixel_off = int.from_bytes(data[10:14], "little")
    hdr_size = int.from_bytes(data[14:18], "little")
    width = int.from_bytes(data[18:22], "little", signed=True)
    height_raw = int.from_bytes(data[22:26], "little", signed=True)
    bpp = int.from_bytes(data[28:30], "little")
    if hdr_size < 40 or width < 1 or abs(height_raw) < 1 or bpp not in (4, 8, 24, 32):
        return  # decode_bmp_rgba levanta o ValueError específico
    if bpp <= 8:
        colors = int.from_bytes(data[46:50], "little") or (1 << bpp)
        if len(data) < 14 + hdr_size + colors * 4:
            raise ValueError("Paleta BMP truncada.")
    row_bytes = ((width * bpp + 31) // 32) * 4
    if pixel_off < 14 + hdr_size or len(data) < pixel_off + row_bytes * abs(height_raw):
        raise ValueError("Pixels BMP truncados.")


def export_n3ds_screenshots(mount_path: str, log_callback=None) -> dict[str, Any]:
    """Converte capturas BMP do Luma3DS em PNG numa pasta do computador. Não apaga nada."""
    final_dir = ""
    staging = ""
    exported = 0
    bad: list[str] = []
    io_reason = ""
    tracker: Optional[ProgressTracker] = None
    try:
        from core.pico_bmp import decode_bmp_rgba, rgba_to_png

        _require_read_card(mount_path)
        wanted = _screenshot_files(mount_path)
        if not wanted:
            raise N3dsError("O cartão não tem capturas em /luma/screenshots.")
        total_bmp = sum(
            os.path.getsize(_resolve(mount_path, f"{SCREENSHOTS_REL}/{name}"))
            for name in wanted
        )
        desktop = _desktop_dir()
        if _free_bytes(desktop) < total_bmp + 16 * 1024 * 1024:
            raise N3dsError("Espaço insuficiente no computador para exportar as capturas.")
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        final_dir = _unique_path(desktop, f"Capturas_3DS_{stamp}", "")
        staging = _unique_path(desktop, f"{os.path.basename(final_dir)}_INCOMPLETO", "")
        os.makedirs(staging, mode=0o700)
        tracker = ProgressTracker(
            "export_n3ds_screenshots", label="Exportando capturas…", total_items=len(wanted)
        )
        for name in wanted:
            check_cancelled()
            src = _resolve(mount_path, f"{SCREENSHOTS_REL}/{name}")
            try:
                file_size = os.path.getsize(src)
                if file_size > _MAX_BMP_BYTES:
                    bad.append(name)
                    tracker.advance_item(failed=True)
                    continue
                with open(src, "rb") as f:
                    data = f.read()
            except OSError as e:
                io_reason = _user_error(e)
                tracker.advance_item(failed=True)
                continue
            try:
                _check_bmp_complete(data)
                w, h, rgba = decode_bmp_rgba(data)
                png = rgba_to_png(w, h, rgba)
            except ValueError:
                bad.append(name)
                tracker.advance_item(failed=True)
                continue
            dst = _unique_path(staging, os.path.splitext(name)[0], ".png")
            partial = dst + ".partial"
            expected = hashlib.sha256(png).hexdigest()
            try:
                with open(partial, "wb") as f:
                    uncache_fd(f.fileno())
                    f.write(png)
                    f.flush()
                    flush_fd(f.fileno())
                if sha256_from_media(partial, check_cancelled) != expected:
                    raise N3dsError(
                        "A cópia no computador não conferiu na releitura. Verifique o disco "
                        "e tente de novo."
                    )
                os.replace(partial, dst)
            except OSError as e:
                raise N3dsError(_host_write_error(e)) from e
            finally:
                _remove_quiet(partial)
            exported += 1
            tracker.advance_item(written=True)
        if io_reason:
            raise N3dsError(io_reason)
        if exported == 0:
            shutil.rmtree(staging, ignore_errors=True)
            tracker.finish("Nenhuma captura exportada")
            return {
                "success": False,
                "message": None,
                "error": "Nenhuma captura pôde ser convertida (BMP inválido ou ilegível).",
                "dest": "",
                "exported": 0,
                "incomplete": False,
            }
        try:
            os.replace(staging, final_dir)
        except OSError as e:
            raise N3dsError(_host_write_error(e)) from e
        tracker.finish("Capturas exportadas")
    except BaseException as e:
        cancelled = isinstance(e, OperationCancelled) or not isinstance(e, Exception)
        keep_partial = (not cancelled) and exported > 0
        if staging and not keep_partial and os.path.isdir(staging):
            shutil.rmtree(staging, ignore_errors=True)
        if cancelled:
            raise
        error = _host_write_error(e) if isinstance(e, OSError) and e.errno == errno.ENOSPC else _user_error(e)
        if tracker is not None:
            tracker.finish("Exportação incompleta" if keep_partial else "Falha ao exportar")
        if keep_partial:
            dest = redact_path(staging)
            error = (
                f"A exportação das capturas ficou incompleta. {error} "
                f"{_count(exported, 'captura exportada', 'capturas exportadas')} em {dest}. "
                "Nada foi apagado do cartão."
            )
            emit_log(log_callback, f"⚠️ {error}")
            return {
                "success": False,
                "message": None,
                "error": error,
                "dest": dest,
                "exported": exported,
                "incomplete": True,
            }
        return {
            "success": False,
            "message": None,
            "error": error,
            "dest": "",
            "exported": 0,
            "incomplete": False,
        }

    dest = redact_path(final_dir)
    message = (
        f"{_count(exported, 'captura exportada', 'capturas exportadas')} em PNG para {dest}."
    )
    if bad:
        ignored = _count(len(bad), "captura ignorada", "capturas ignoradas")
        message += f" {ignored} por BMP inválido."
    emit_log(log_callback, f"✅ {message}")
    return {
        "success": True,
        "message": message,
        "error": None,
        "dest": dest,
        "exported": exported,
    }


# --- TWiLight Menu++ do 3DS ---------------------------------------------------


def _require_no_pending_unlock(mount_path: str) -> None:
    """Recusa cartão cujo desbloqueio ainda não passou da fase SafeB9SInstaller."""
    boot = _resolve(mount_path, "boot.firm")
    if (os.path.isfile(boot) and classify_firm(boot)[0] == "safeb9s") or os.path.isfile(
        _resolve(mount_path, "SafeB9SInstaller.bin")
    ):
        raise N3dsError(
            "O desbloqueio deste cartão ainda não terminou. Conclua o desbloqueio antes "
            "de instalar o TWiLight Menu++."
        )


def _forbid_twilight(rel: str) -> Optional[str]:
    low = rel.lower()
    if low.startswith(("luma/", "gm9/", "boot9strap/")):
        return "O pacote do TWiLight Menu++ não altera arquivos do Luma3DS, do GodMode9 nem do boot9strap."
    return None


def install_n3ds_twilight(mount_path: str, log_callback=None) -> dict[str, Any]:
    """Instala o TWiLightMenu-3DS.7z no cartão, preservando o /_nds do usuário.

    O TWiLight Menu.cia vem no pacote e é instalado no console pelo FBI; o texto avisa.
    """
    try:
        card = volume_identity(mount_path)
        _require_card(mount_path, writing=True)
        _require_no_pending_unlock(mount_path)
        with tempfile.TemporaryDirectory(dir=ensure_cache_dir(), prefix="n3dsm_") as tmp:
            root, _art = _extract_cached(_TWILIGHT_3DS_KEY, "7z", tmp, log_callback)
            src = locate_twilight_3ds_root(root)
            ok, msg = twilight_3ds_tree_ok(src)
            if not ok:
                raise N3dsError(f"O pacote do TWiLight Menu++ (3DS) está incompleto: {msg}.")
            plan = _tree_items(src)
            check_cancelled()
            _require_same_card(mount_path, card)
            _require_card(mount_path, writing=True)
            _require_no_pending_unlock(mount_path)
            plan = [
                item
                for item in plan
                if not (
                    item.rel.lower() == "_nds/twilightmenu/settings.ini"
                    and os.path.isfile(_resolve(mount_path, item.rel))
                )
            ]
            written, kept = _apply_items(
                mount_path,
                plan,
                "install_n3ds_twilight",
                log_callback,
                forbid=_forbid_twilight,
            )
        message = (
            "TWiLight Menu++ do 3DS instalado no cartão "
            f"({_count(written, 'arquivo gravado', 'arquivos gravados')}). As suas pastas de "
            "dados em /_nds foram mantidas. Instale o \"TWiLight Menu.cia\" no console "
            "pelo FBI." + _kept_text(kept)
        )
        emit_log(log_callback, f"✅ {message}")
        return {"success": True, "message": message, "error": None, "files": written}
    except OperationCancelled:
        raise
    except Exception as e:
        return {"success": False, "message": None, "error": _user_error(e)}
