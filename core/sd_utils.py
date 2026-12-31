"""Utilitários extras do cartão: GodMode9i, cheats, cópia NAND."""

from __future__ import annotations

import os
import shutil
import tempfile
import zipfile
import zlib
from datetime import datetime
from typing import Optional

from core.cache import active_artifact
from core.disks import get_cluster_size_bytes, is_safe_mount_path
from core.inspect_sd import _find_nand_dumps, inspect_sd_card
from core.logging_util import emit_log
from core.n3ds_card import is_unlocked_card
from core.privacy import redact_path, redact_text
from core.sdio import UndoStack, copy_verified, sync_volume
from core.twilight import _cleanup_baks, _is_safe_archive_member, _stage_file_copy

_NOCASH_MAGIC = b"DSi eMMC CID/CPU"
_NOCASH_FOOTER_BYTES = 64
_CHEAT_ORDER = {".dat": 0, ".zip": 1, ".7z": 2}
_USRCHEAT_MIN = 1024 * 100  # DB real é dezenas de MB; mínimo defensivo
_ALLOWED_CHEAT_NAMES = frozenset({"usrcheat.dat"})
# O maior usrcheat.dat conhecido tem dezenas de MB; acima disto o .7z é recusado.
_USRCHEAT_MAX = 256 * 1024 * 1024


def _safe_under(root: str, path: str) -> bool:
    try:
        root_r = os.path.realpath(root)
        path_r = os.path.realpath(path)
        return os.path.commonpath([root_r, path_r]) == root_r
    except (ValueError, OSError):
        return False


def install_homebrew(
    mount_path: str, app_id: str, log_callback=None
) -> tuple[bool, str]:
    """Instala um app do catálogo com receita GameBrew/README."""
    from core.homebrew_catalog import get_app
    from core.homebrew_install import apply_install_recipe

    log = lambda msg: emit_log(log_callback, msg)
    if not is_safe_mount_path(mount_path):
        return False, "Unidade não reconhecida como volume removível/USB/SD."
    if not isinstance(app_id, str) or not app_id.strip():
        return False, "Aplicação inválida."

    app = get_app(app_id.strip())
    if not app:
        return False, "Aplicação não encontrada no catálogo."
    if not app.get("installable"):
        return False, f"{app['title']} não tem download conferido neste app."

    log(f"=== Instalar {app['title']} (guia GameBrew) ===")
    try:
        artifact = active_artifact(app["install_key"], log_callback=log_callback)
    except Exception as e:
        return False, f"Falha ao obter {app['title']}: {e}"

    ok, msg, notes = apply_install_recipe(
        mount_path, app, artifact["path"], artifact["sha256"], log_callback=log_callback
    )
    if not ok:
        return False, msg

    try:
        sync_volume(mount_path)
    except Exception as e:
        return False, f"{msg} (sync falhou: {e})"

    for note in notes:
        log(f"ℹ️ {note}")
    log(f"✅ {msg}")
    if notes:
        extra = " ".join(notes[:2])
        return True, f"{msg}. {extra}"
    return True, msg


def setup_godmode9i(mount_path: str, log_callback=None) -> tuple[bool, str]:
    """Compat: instala GodMode9i via catálogo."""
    return install_homebrew(mount_path, "godmode9i", log_callback=log_callback)


def _find_usrcheat_candidates() -> list[str]:
    """Procura usrcheat.dat (ou zip) em Desktop/Downloads."""
    home = os.path.expanduser("~")
    roots = [
        os.path.join(home, "Downloads"),
        os.path.join(home, "Desktop"),
        os.path.join(home, "Transferências"),  # macOS PT
        os.path.join(home, "Ambiente de Trabalho"),
    ]
    found: list[str] = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        try:
            for name in os.listdir(root):
                low = name.lower()
                path = os.path.join(root, name)
                if not _safe_under(root, path):
                    continue
                if low == "usrcheat.dat" and os.path.isfile(path):
                    found.append(path)
                elif low.endswith((".zip", ".7z")) and "cheat" in low and os.path.isfile(path):
                    found.append(path)
        except OSError:
            continue
    return found


def _extract_usrcheat_from_zip(zip_path: str, dest_dir: str) -> Optional[str]:
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for info in zf.infolist():
                base = os.path.basename(info.filename).lower()
                if base != "usrcheat.dat" or info.is_dir():
                    continue
                # Evitar path traversal no zip
                if ".." in info.filename.replace("\\", "/").split("/"):
                    continue
                zf.extract(info, dest_dir)
                extracted = os.path.join(dest_dir, info.filename)
                # Normalizar para dest_dir/usrcheat.dat
                final = os.path.join(dest_dir, "usrcheat.dat")
                if os.path.abspath(extracted) != os.path.abspath(final):
                    os.makedirs(dest_dir, exist_ok=True)
                    if os.path.exists(final):
                        os.remove(final)
                    shutil.move(extracted, final)
                return final
    except (OSError, zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError):
        # Zip corrompido, com senha ou compressão sem suporte: tentar o próximo.
        return None
    return None


def _extract_usrcheat_from_7z(archive_path: str, dest_dir: str) -> Optional[str]:
    """Extrai só o usrcheat.dat de um .7z, recusando caminhos inseguros e tamanho acima do limite."""
    try:
        import py7zr
        from py7zr.exceptions import ArchiveError, PasswordRequired
    except ImportError:
        return None
    try:
        with py7zr.SevenZipFile(archive_path, mode="r") as z:
            for info in z.list():
                name = info.filename.replace("\\", "/")
                if info.is_directory or os.path.basename(name).lower() not in _ALLOWED_CHEAT_NAMES:
                    continue
                if info.is_symlink or not _is_safe_archive_member(name, dest_dir):
                    continue
                if info.uncompressed > _USRCHEAT_MAX:
                    continue
                z.extract(path=dest_dir, targets=[info.filename])
                extracted = os.path.join(dest_dir, *name.split("/"))
                if (
                    not os.path.isfile(extracted)
                    or os.path.islink(extracted)
                    or not _safe_under(dest_dir, extracted)
                    or os.path.getsize(extracted) > _USRCHEAT_MAX
                ):
                    return None
                final = os.path.join(dest_dir, "usrcheat.dat")
                if os.path.abspath(extracted) != os.path.abspath(final):
                    if os.path.exists(final):
                        os.remove(final)
                    shutil.move(extracted, final)
                return final
    except (OSError, ArchiveError, PasswordRequired, ValueError, RuntimeError, NotImplementedError):
        # .7z corrompido, com senha ou compressão sem suporte: tentar o próximo.
        return None
    return None


def _pick_usrcheat(candidates: list[str], work_dir: str, log) -> tuple[str, str, str]:
    """
    Primeiro candidato utilizável, com .dat antes de .zip.

    Devolve (usrcheat.dat a copiar, arquivo de origem, motivo quando nenhum serve).
    """
    ordered = sorted(
        candidates,
        key=lambda p: _CHEAT_ORDER.get(os.path.splitext(p)[1].lower(), len(_CHEAT_ORDER)),
    )
    too_small = bad_zip = False
    for index, candidate in enumerate(ordered):
        ext = os.path.splitext(candidate)[1].lower()
        path = candidate
        if ext in (".zip", ".7z"):
            dest = os.path.join(work_dir, str(index))
            os.makedirs(dest, exist_ok=True)
            extract = _extract_usrcheat_from_zip if ext == ".zip" else _extract_usrcheat_from_7z
            path = extract(candidate, dest)
            if not path or not os.path.isfile(path):
                bad_zip = True
                log(f"Ignorado (sem usrcheat.dat válido): {redact_path(candidate)}")
                continue
        if os.path.basename(path).lower() not in _ALLOWED_CHEAT_NAMES:
            continue
        try:
            size = os.path.getsize(path)
        except OSError:
            continue
        if size < _USRCHEAT_MIN:
            too_small = True
            log(f"Ignorado (pequeno demais): {redact_path(candidate)}")
            continue
        return path, candidate, ""

    if too_small:
        reason = "usrcheat.dat pequeno demais — arquivo incompleto?"
    elif bad_zip:
        reason = "O .zip ou .7z não tem um usrcheat.dat válido."
    else:
        reason = "Arquivo de cheats inválido (nome esperado: usrcheat.dat)."
    return "", "", reason


def install_cheats(mount_path: str, log_callback=None, source: str = "") -> tuple[bool, str]:
    """
    Instala usrcheat.dat em /_nds/TWiLightMenu/extras/.
    Fonte: ``source`` (arquivo escolhido pelo usuário) ou o que houver em
    Downloads/Desktop (sem URL estável pinável).
    """
    log = lambda msg: emit_log(log_callback, msg)
    if not is_safe_mount_path(mount_path):
        return False, "Unidade não reconhecida como volume removível/USB/SD."

    log("=== Instalar cheats (usrcheat.dat) ===")
    candidates = [source] if source else _find_usrcheat_candidates()
    if not candidates:
        return (
            False,
            "Coloque usrcheat.dat (DeadSkullzJr) em Downloads ou Desktop e tente de novo. "
            "Ver FAQ TWiLight Menu++ / GBAtemp thread 488711.",
        )

    undo = UndoStack()
    try:
        with tempfile.TemporaryDirectory(prefix="route1_cheats_") as tmp_dir:
            src, origin, reason = _pick_usrcheat(candidates, tmp_dir, log)
            if not src:
                return False, reason
            log(f"Fonte: {redact_path(origin)}")

            extras = os.path.join(mount_path, "_nds", "TWiLightMenu", "extras")
            os.makedirs(extras, exist_ok=True)
            dst = os.path.join(extras, "usrcheat.dat")
            bak = _stage_file_copy(undo, src, dst, log_callback)
            sync_volume(mount_path)
            _cleanup_baks([bak])
        log("✅ Cheats instalados em /_nds/TWiLightMenu/extras/usrcheat.dat")
        return True, "Cheats instalados em /_nds/TWiLightMenu/extras/usrcheat.dat"
    except Exception as e:
        e = undo.rollback_error(e, log_callback, mount_path=mount_path)
        return False, f"Falha ao instalar cheats: {redact_text(e)}"


def _nand_sha1_matches(nand_path: str, sha1_path: str) -> Optional[bool]:
    """
    Compara o dump com o nand.bin.sha1 do dumpTool (None = ilegível).

    O dumpTool calcula o SHA-1 só dos dados da NAND e grava o rodapé No$GBA depois
    (arm9.c, dumpNAND). Com rodapé, vale o hash sem ele ou o do arquivo inteiro.
    """
    import hashlib
    import re

    try:
        with open(sha1_path, "r", encoding="ascii", errors="ignore") as f:
            m = re.search(r"\b([0-9a-fA-F]{40})\b", f.read(4096))
        if not m:
            return None
        size = os.path.getsize(nand_path)
        h = hashlib.sha1()
        with open(nand_path, "rb") as f:
            body = size
            if size >= _NOCASH_FOOTER_BYTES:
                f.seek(size - _NOCASH_FOOTER_BYTES)
                if f.read(len(_NOCASH_MAGIC)) == _NOCASH_MAGIC:
                    body = size - _NOCASH_FOOTER_BYTES
                f.seek(0)
            remaining = body
            while remaining > 0:
                chunk = f.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                h.update(chunk)
                remaining -= len(chunk)
            digests = {h.hexdigest()}
            if body != size:
                h.update(f.read())
                digests.add(h.hexdigest())
        return m.group(1).lower() in digests
    except OSError:
        return None


def copy_nand_backup(mount_path: str, log_callback=None) -> tuple[bool, str]:
    """Copia DT*/nand.bin (+sha1) para o Desktop. Não apaga do cartão."""
    log = lambda msg: emit_log(log_callback, msg)
    if not is_safe_mount_path(mount_path):
        return False, "Unidade não reconhecida como volume removível/USB/SD."

    dumps = [d for d in _find_nand_dumps(mount_path) if d.get("plausible")]
    if not dumps:
        return False, "Nenhum dump NAND plausível (DT*/nand.bin ≥100 MiB) encontrado."

    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(desktop):
        # macOS PT
        alt = os.path.join(os.path.expanduser("~"), "Ambiente de Trabalho")
        desktop = alt if os.path.isdir(alt) else os.path.expanduser("~")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    copied = 0
    mismatch = False
    unchecked = 0
    dests = []
    try:
        for d in dumps:
            folder = d["folder"]
            src = os.path.join(mount_path, folder, "nand.bin")
            if not os.path.isfile(src):
                continue
            out_dir = os.path.join(desktop, f"NAND_{folder}_{stamp}")
            os.makedirs(out_dir, exist_ok=True)
            dst = os.path.join(out_dir, "nand.bin")
            log(f"Copiando {folder}/nand.bin ({d.get('size_mb')} MiB)…")
            # Cópia de recuperação de brick: .partial + SHA-256 antes do replace.
            copy_verified(src, dst)
            sha_src = os.path.join(mount_path, folder, "nand.bin.sha1")
            if os.path.isfile(sha_src):
                shutil.copy2(sha_src, os.path.join(out_dir, "nand.bin.sha1"))
                if _nand_sha1_matches(dst, sha_src) is not True:
                    mismatch = True
                    log(
                        f"⚠️ {folder}/nand.bin não confere com nand.bin.sha1: "
                        "o dump no cartão pode estar corrompido; faça outro dump."
                    )
            else:
                unchecked += 1
                log(f"⚠️ {folder} não tem nand.bin.sha1: a cópia não pôde ser conferida.")
            copied += 1
            dests.append(redact_path(out_dir))
            log(f"✅ Copiado para {redact_path(out_dir)}")
    except (OSError, RuntimeError) as e:
        return False, f"Falha ao copiar NAND: {redact_text(e)}"

    if copied == 0:
        return False, "Não foi possível copiar nenhum dump NAND."
    if mismatch:
        return False, (
            "O dump da NAND foi copiado, mas não confere com o nand.bin.sha1 do "
            "dumpTool. Faça outro dump no console antes de instalar o Unlaunch."
        )
    msg = f"{copied} dump(s) NAND copiado(s): {', '.join(dests)}"
    if unchecked:
        msg += (
            f". {unchecked} sem nand.bin.sha1, então a cópia não foi conferida: "
            "repita o dump no console antes de instalar o Unlaunch."
        )
    return True, msg


def format_sd_report(mount_path: str, log_callback=None) -> tuple[bool, str]:
    """Gera relatório legível no log a partir de inspect_sd + cluster."""
    log = lambda msg: emit_log(log_callback, msg)
    info = inspect_sd_card(mount_path)
    if not info.get("success"):
        return False, info.get("error") or "Falha ao inspecionar o cartão."

    cluster = info.get("cluster_bytes")
    if cluster is None:
        cluster = get_cluster_size_bytes(mount_path)
    cluster_ok = info.get("cluster_ok")

    log("=== Relatório do cartão ===")
    log(f"Nome: {info.get('name')}")
    log(f"FS: {info.get('fs_type')} (FAT32: {'sim' if info.get('is_fat32') else 'não'})")
    if cluster:
        kb = cluster // 1024
        status = "OK" if cluster_ok else "AVISO — recomendado 32 KB (dsi.cfw.guide), ou 64 KB no 3DS a partir de 128 GB"
        log(f"Cluster: {kb} KB ({cluster} bytes) — {status}")
        info["cluster_bytes"] = cluster
        info["cluster_ok"] = bool(cluster_ok)
    else:
        log("Cluster: não foi possível ler neste sistema.")
        info["cluster_bytes"] = None
        info["cluster_ok"] = None

    log(f"Capacidade: {info.get('total_size_gb')} GB · Livre: {info.get('free_size_gb')} GB")
    log(f"TWiLight: {'sim' if info.get('has_twilight') else 'não'}")
    if not info.get("has_n3ds"):
        log("Nintendo 3DS: não")
    elif is_unlocked_card(mount_path):
        log("Nintendo 3DS: sim, cartão de console desbloqueado (boot.firm ou /luma)")
    else:
        log("Nintendo 3DS: sim, há a pasta Nintendo 3DS (sem boot.firm nem /luma)")
    log(f"boot.nds: {'sim' if info.get('has_boot_nds') else 'não'}")
    log(f"dumpTool: {'sim' if info.get('has_dumptool') else 'não'}")
    log(f"Unlaunch installer: {'sim' if info.get('has_unlaunch_installer') else 'não'}")
    log(f"DCIM na raiz: {'sim' if info.get('has_dcim') else 'não'}")
    nands = info.get("nand_dumps") or []
    if nands:
        for n in nands:
            flag = "OK" if n.get("plausible") else "pequeno?"
            log(f"NAND: {n.get('rel_path')} ({n.get('size_mb')} MiB) [{flag}]")
    else:
        log("NAND: nenhum DT*/nand.bin encontrado")
    log(f"ROMs sob /roms/: {info.get('roms_count', 0)}")
    if not info.get("is_fat32"):
        log("⚠️ Cartão não está em FAT32 — formate com cluster 32 KB.")
    elif cluster_ok is False:
        log("⚠️ Cluster ≠ 32 KB — Unlaunch pode mostrar 'Clusters too large'.")
    log("=== Fim do relatório ===")

    bits = [
        f"FS={info.get('fs_type')}",
        f"cluster={cluster // 1024 if cluster else '?'}KB",
        f"TWiLight={'sim' if info.get('has_twilight') else 'não'}",
        f"NAND={'sim' if info.get('has_nand_dump') else 'não'}",
        f"ROMs={info.get('roms_count', 0)}",
    ]
    return True, "Relatório: " + " · ".join(bits)
