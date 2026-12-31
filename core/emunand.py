"""EmuNAND do DSPico a partir do nand.bin do usuário, e busca de nand.bin e BIOS.

O Pico Loader redireciona a NAND para o microSD do cartucho e espera, na raiz,
``photo/``, ``shared1/``, ``shared2/0000`` e ``sys/TWLFontTable.dat``, vindos de
uma NAND de DSi, e ``_pico/biosnds7.rom``, vindo de um DS. ``shared2/0000`` é um
arquivo de 2 MB (gravador do DSi Sound), e não uma pasta.

Nada daqui é baixado: o app só lê arquivos do próprio usuário.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from datetime import datetime
from typing import Any, Iterable, Optional

from core.cache import CACHE_DIR, ensure_cache_dir
from core.inspect_sd import _find_nand_dumps
from core.logging_util import emit_log
from core.sdio import UndoStack, copy_verified, sync_volume

BIOS7_SIZE = 16384
# MD5 publicados pelo libretro (melonDS DS e mGBA) para reconhecer cada BIOS.
_BIOS7_NDS_MD5 = "df692a80a5b1bc90728bc3dfc76cd948"
_BIOS_GBA_MD5 = "a860e8c0b6d573d191e4ec7db1b1e4f6"
_BIOS_EXTS = (".rom", ".bin")

_NAND_FILES = (
    os.path.join("shared2", "0000"),
    os.path.join("sys", "TWLFontTable.dat"),
)
_NAND_FOLDERS = ("photo", "shared1", "shared2", "sys")
# Cópia do nand.bin e imagem decifrada, cada uma com cerca de 240 MB, mais folga.
WORK_SPACE_BYTES = 900 * 1024 * 1024


def _user_folders() -> list[tuple[str, str]]:
    home = os.path.expanduser("~")
    found = []
    for name, label in (
        ("Desktop", "Área de Trabalho"),
        ("Ambiente de Trabalho", "Área de Trabalho"),
        ("Área de Trabalho", "Área de Trabalho"),
        ("Downloads", "Downloads"),
        ("Documents", "Documentos"),
        ("Documentos", "Documentos"),
    ):
        path = os.path.join(home, name)
        if os.path.isdir(path):
            found.append((path, label))
    return found


def nand_problem(path: str) -> str:
    """Motivo para recusar o nand.bin, ou texto vazio se ele serve."""
    from core.hiya import read_nocash_footer

    try:
        read_nocash_footer(path)
    except (OSError, RuntimeError) as e:
        return str(e) or "Não foi possível ler o nand.bin."
    return ""


def describe_nand(path: str, where: str, *, on_card: bool = False) -> dict[str, Any]:
    """Dados de um nand.bin para a tela. ``path`` não sai do Python."""
    stat = os.stat(path)
    problem = nand_problem(path)
    return {
        "path": path,
        "where": where,
        "on_card": on_card,
        "size_mb": round(stat.st_size / (1024 * 1024), 1),
        "date": datetime.fromtimestamp(stat.st_mtime).strftime("%d/%m/%Y"),
        "usable": not problem,
        "problem": problem,
    }


def _nands_in_folder(folder: str, depth: int = 2) -> list[str]:
    """nand.bin da pasta e das subpastas DT… ou com NAND no nome, até dois níveis."""
    paths = [os.path.join(folder, "nand.bin")]
    try:
        names = sorted(os.listdir(folder), reverse=True)
    except OSError:
        return []
    for name in names:
        sub = os.path.join(folder, name)
        looks_like_dump = name.upper().startswith("DT") or "NAND" in name.upper()
        if depth and looks_like_dump and os.path.isdir(sub) and not os.path.islink(sub):
            paths += _nands_in_folder(sub, depth - 1)
    return [p for p in paths if os.path.isfile(p)]


def find_nand_sources(
    mount_path: str, other_mounts: Iterable[tuple[str, str]] = ()
) -> list[dict[str, Any]]:
    """
    nand.bin do usuário: cartão escolhido, outros cartões, Área de Trabalho,
    Downloads e Documentos. Só leitura; os que servem vêm primeiro.
    """
    candidates: list[tuple[str, str, bool]] = []
    for mount, label, on_card in [
        (mount_path, "Cartão selecionado", True),
        *((m, f"Cartão {name}", False) for m, name in other_mounts),
    ]:
        candidates += [
            (os.path.join(mount, *d["rel_path"].split("/")), f"{label} · {d['folder']}", on_card)
            for d in _find_nand_dumps(mount)
        ]
    for folder, label in _user_folders():
        candidates += [(p, label, False) for p in _nands_in_folder(folder)]

    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for path, label, on_card in candidates:
        real = os.path.realpath(path)
        if real in seen:
            continue
        seen.add(real)
        try:
            found.append(describe_nand(real, label, on_card=on_card))
        except OSError:
            continue
    return sorted(found, key=lambda item: not item["usable"])


def require_work_space() -> None:
    """Falha cedo quando o computador não comporta a NAND decifrada."""
    ensure_cache_dir()
    free = shutil.disk_usage(CACHE_DIR).free
    if free < WORK_SPACE_BYTES:
        raise RuntimeError(
            f"O computador precisa de {WORK_SPACE_BYTES // (1024 * 1024)} MB livres para "
            f"abrir o nand.bin (há {free // (1024 * 1024)} MB)."
        )


# --- BIOS ARM7 do DS --------------------------------------------------------


def check_bios7(path: str) -> tuple[bool, str]:
    """Confere se o arquivo pode ser a BIOS ARM7 de um DS."""
    try:
        size = os.path.getsize(path)
        if size == 65536:
            return False, (
                "Esta é uma BIOS de DSi (64 KB). O Pico Loader pede a BIOS ARM7 de um "
                "DS ou DS Lite, com 16 KB."
            )
        if size != BIOS7_SIZE:
            return False, f"A BIOS ARM7 do DS tem 16384 bytes; este arquivo tem {size}."
        with open(path, "rb") as f:
            data = f.read(BIOS7_SIZE)
    except OSError as e:
        return False, f"Não foi possível ler a BIOS: {e.strerror or e}"
    digest = hashlib.md5(data, usedforsecurity=False).hexdigest()
    if digest == _BIOS_GBA_MD5:
        return False, (
            "Esta é a BIOS do Game Boy Advance, que tem o mesmo tamanho. O Pico Loader "
            "pede a BIOS ARM7 de um DS ou DS Lite."
        )
    if len(set(data)) == 1:
        return False, "O arquivo está vazio: refaça a cópia da BIOS no DS."
    if digest == _BIOS7_NDS_MD5:
        return True, "BIOS ARM7 do DS reconhecida."
    return True, (
        "O tamanho está certo, mas o app não reconhece esta BIOS. Se os DSiWare não "
        "abrirem, refaça a cópia em um DS ou DS Lite."
    )


def find_bios7(mount_path: str) -> str:
    """BIOS ARM7 do DS reconhecida no cartão ou nas pastas do usuário, ou texto vazio."""
    for folder in (mount_path, *(path for path, _label in _user_folders())):
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            path = os.path.join(folder, name)
            if not name.lower().endswith(_BIOS_EXTS) or name.startswith("._"):
                continue
            try:
                if not os.path.isfile(path) or os.path.getsize(path) != BIOS7_SIZE:
                    continue
                with open(path, "rb") as f:
                    digest = hashlib.md5(f.read(), usedforsecurity=False).hexdigest()
            except OSError:
                continue
            if digest == _BIOS7_NDS_MD5:
                return path
    return ""


# --- EmuNAND ----------------------------------------------------------------


def prepare_folders(mount_path: str, undo: UndoStack, log_callback=None) -> list[str]:
    """Cria as pastas da EmuNAND que faltam. Devolve as criadas."""
    created = []
    for rel in _NAND_FOLDERS:
        path = os.path.join(mount_path, rel)
        if not os.path.isdir(path):
            undo.push_remove(path)
            os.makedirs(path)
            created.append(rel)
            emit_log(log_callback, f"📁 Criada {rel}/")
    # Versões anteriores do app criavam uma pasta vazia no lugar deste arquivo.
    wrong = os.path.join(mount_path, "shared2", "0000")
    if os.path.isdir(wrong) and not os.path.islink(wrong):
        names = os.listdir(wrong)
        paths = [os.path.join(wrong, n) for n in names]
        if not all(_is_mac_litter(n, p) for n, p in zip(names, paths)):
            raise RuntimeError(
                "No cartão, shared2/0000 é uma pasta com arquivos. O DSi usa um arquivo "
                "com esse nome. Confira o conteúdo, mova ou apague a pasta e tente de novo."
            )
        for path in paths:
            os.remove(path)
        os.rmdir(wrong)
        undo.push(lambda: os.makedirs(wrong, exist_ok=True))
        emit_log(log_callback, "Removida a pasta shared2/0000 sem conteúdo útil (o DSi usa um arquivo).")
    return created


def _is_mac_litter(name: str, path: str) -> bool:
    """.DS_Store e ``._*`` que o macOS deixa em volumes FAT."""
    return (name == ".DS_Store" or name.startswith("._")) and os.path.isfile(path) and not os.path.islink(path)


def _check_installed(mount_path: str, rels: list[str]) -> None:
    """Confere no cartão shared2/0000 e shared1/*: arquivos comuns, não vazios."""
    problems = []
    for rel in rels:
        dst = os.path.join(mount_path, rel)
        if not os.path.isfile(dst) or os.path.islink(dst) or os.path.getsize(dst) <= 0:
            problems.append(rel.replace(os.sep, "/"))
    zero = os.path.join(mount_path, "shared2", "0000")
    if os.path.isdir(zero):
        problems.append("shared2/0000")
    if problems:
        raise RuntimeError(
            "A EmuNAND não ficou completa no cartão: " + ", ".join(sorted(set(problems))) + "."
        )


def _files_to_copy(sdnand: str) -> list[str]:
    shared1 = os.path.join(sdnand, "shared1")
    names = sorted(os.listdir(shared1)) if os.path.isdir(shared1) else []
    rels = [os.path.join("shared1", n) for n in names]
    return [r for r in (*rels, *_NAND_FILES) if os.path.isfile(os.path.join(sdnand, r))]


def install_emunand(
    mount_path: str, nand_path: str, log_callback=None
) -> tuple[bool, str, dict[str, Any]]:
    """
    Extrai do nand.bin os arquivos que o Pico Loader pede e grava no microSD.

    Um arquivo que já existe no cartão é mantido: ele pode ter gravações e ajustes
    feitos na EmuNAND. O nand.bin só é lido.
    """
    from core import hiya

    log = lambda msg: emit_log(log_callback, msg)
    log("=== Preparando a EmuNAND do DSPico ===")
    try:
        _cid, console_id = hiya.read_nocash_footer(nand_path)
        require_work_space()
        tools = hiya.ensure_twlmagician_tools(log_callback)
    except Exception as e:
        return False, str(e), {}

    hiya._sweep_stale_hiya_work(log)
    undo = UndoStack()
    try:
        # Mesmo prefixo do hiyaCFW: uma sobra deste trabalho é apagada pela limpeza dele.
        with tempfile.TemporaryDirectory(dir=CACHE_DIR, prefix="hiya_work_") as work:
            nand_copy = os.path.join(work, "nand.bin")
            log("Copiando o nand.bin para uma pasta temporária…")
            shutil.copy2(nand_path, nand_copy)
            log("Abrindo a cópia da memória do DSi (pode levar um minuto)…")
            sdnand = hiya._decrypt_and_extract_sdnand(
                work, tools, nand_copy, console_id, log_callback
            )
            rels = _files_to_copy(sdnand)
            if _NAND_FILES[1] not in rels:
                raise RuntimeError(
                    "O nand.bin não tem a fonte do sistema (sys/TWLFontTable.dat). "
                    "Faça outra cópia da NAND no DSi."
                )
            prepare_folders(mount_path, undo, log_callback)
            copied = kept = 0
            for rel in rels:
                dst = os.path.join(mount_path, rel)
                if os.path.isfile(dst) and os.path.getsize(dst) > 0:
                    kept += 1
                    continue
                if not os.path.exists(dst):
                    undo.push_remove(dst)
                copy_verified(os.path.join(sdnand, rel), dst, log_callback=log_callback)
                copied += 1
            sync_volume(mount_path)
            _check_installed(mount_path, rels)
    except Exception as e:
        e = undo.rollback_error(e, log_callback, mount_path=mount_path)
        return False, str(e), {}

    msg = f"EmuNAND pronta: {copied} {'arquivo copiado' if copied == 1 else 'arquivos copiados'}"
    if kept:
        msg += f", {kept} já {'estava' if kept == 1 else 'estavam'} no cartão e não {'mudou' if kept == 1 else 'mudaram'}"
    log(f"✅ {msg}.")
    return True, f"{msg}.", {"copied": copied, "kept": kept}


def install_dumptool(mount_path: str, log_callback=None) -> tuple[bool, str]:
    """Põe o dumpTool no cartão como dumptool.nds, sem tocar no menu (BOOT.NDS)."""
    from core.cache import PINNED_SHA256, ensure_cached
    from core.twilight import _cleanup_baks, _stage_file_copy

    undo = UndoStack()
    try:
        src = ensure_cached("dumptool", log_callback)
        bak: Optional[str] = _stage_file_copy(
            undo,
            src,
            os.path.join(mount_path, "dumptool.nds"),
            log_callback,
            expected_sha256=PINNED_SHA256["dumptool"],
        )
        sync_volume(mount_path)
        _cleanup_baks([bak])
    except Exception as e:
        e = undo.rollback_error(e, log_callback, mount_path=mount_path)
        return False, str(e)
    return True, "dumpTool pronto no cartão (dumptool.nds)."
