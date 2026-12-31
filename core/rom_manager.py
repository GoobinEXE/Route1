"""Gestão de ROMs no cartão: listar, importar (cópia rápida) e remover com saves."""

from __future__ import annotations

import base64
import os
import re
import shutil
import time
from typing import Any, Optional

from core.logging_util import emit_log
from core.privacy import redact_path, redact_text
from core.rom_cleaner import (
    PLATFORM_BY_EXT,
    SAVES_DIRNAME,
    SKIP_DIR_NAMES,
    TWILIGHT_ROM_FOLDERS,
    _same_file,
    _twilight_save_location,
    _unique_path,
    classify_nds_kind,
    clean_rom_filename,
    companion_dir,
    companion_family,
    companion_index_keys,
    detect_franchise,
    detect_platform,
    get_nds_header_info,
    is_companion_ext,
    is_save_ext,
    normalize_layout,
    rom_dest_dir,
    save_family,
)
from core.sdio import UndoStack, copy_fast, copy_verified, sha256_from_media, sync_volume

SAVE_MODES = frozenset({"delete", "backup", "keep"})
SAVE_MODE_ALIASES = {
    "apagar": "delete",
    "remove": "delete",
    "backup_to_path": "backup",
    "backup_saves": "backup",
    "keep_on_sd": "keep",
    "manter": "keep",
}

DEFAULT_BACKUP_DIRNAME = "Route1Kit_Saves"
ARTWORK_KINDS = frozenset({"boxart", "icon"})
MAX_ARTWORK_BYTES = 2 * 1024 * 1024
MAX_PREVIEW_BYTES = 512 * 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

# Índice de duplicatas TWiLight (realpath → (monotonic_ts, index)); TTL alinhado ao DSPico.
_DUP_INDEX_TTL_S = 30.0
_DUP_INDEX_CACHE: dict[str, tuple[float, dict[str, list[dict[str, Any]]]]] = {}

_KNOWN_ROM_PARENTS = frozenset(
    {v for v in PLATFORM_BY_EXT.values() if v} | set(TWILIGHT_ROM_FOLDERS) | {"dsiware"}
)


def invalidate_rom_dup_index(mount_path: Optional[str] = None) -> None:
    """Invalida cache de duplicatas após mutações em /roms/."""
    if mount_path is None:
        _DUP_INDEX_CACHE.clear()
        return
    try:
        key = os.path.realpath(mount_path)
    except OSError:
        key = mount_path
    _DUP_INDEX_CACHE.pop(key, None)

# Como o TWiLight Menu++ roda cada plataforma (texto PT para a gaveta).
RUN_INFO_BY_PLATFORM = {
    "nds": {
        "title": "Nintendo DS (nativo)",
        "body": "Roda no hardware DS/DSi via nds-bootstrap do TWiLight Menu++.",
        "requirements": ["TWiLight Menu++", "nds-bootstrap"],
    },
    "dsi": {
        "title": "DSiWare / DSi",
        "body": "Títulos DSi rodam via nds-bootstrap / ambiente DSi do TWiLight.",
        "requirements": ["TWiLight Menu++", "nds-bootstrap"],
    },
    "apps": {
        "title": "Homebrew / app",
        "body": "Aplicativo NDS na pasta apps. Abre diretamente no TWiLight.",
        "requirements": ["TWiLight Menu++"],
    },
    "gba": {
        "title": "Game Boy Advance",
        "body": "Emulado pelo GBARunner2 incluído no TWiLight Menu++.",
        "requirements": ["TWiLight Menu++", "GBARunner2"],
    },
    "gb": {
        "title": "Game Boy",
        "body": "Emulado pelo GameYob (add-on Virtual Console do kit TWiLight).",
        "requirements": ["TWiLight Menu++", "Add-on Virtual Console (GameYob)"],
    },
    "gbc": {
        "title": "Game Boy Color",
        "body": "Emulado pelo GameYob (add-on Virtual Console do kit TWiLight).",
        "requirements": ["TWiLight Menu++", "Add-on Virtual Console (GameYob)"],
    },
    "nes": {
        "title": "NES / Famicom",
        "body": "Emulador NES do add-on Virtual Console no TWiLight.",
        "requirements": ["TWiLight Menu++", "Add-on Virtual Console"],
    },
    "snes": {
        "title": "Super Nintendo",
        "body": "Emulador SNES do add-on Virtual Console no TWiLight.",
        "requirements": ["TWiLight Menu++", "Add-on Virtual Console"],
    },
    "gen": {
        "title": "Mega Drive / Genesis",
        "body": "Emulador Mega Drive do add-on Virtual Console no TWiLight.",
        "requirements": ["TWiLight Menu++", "Add-on Virtual Console"],
    },
    "sms": {
        "title": "Master System",
        "body": "Emulador Master System do add-on Virtual Console no TWiLight.",
        "requirements": ["TWiLight Menu++", "Add-on Virtual Console"],
    },
    "gg": {
        "title": "Game Gear",
        "body": "Emulador Game Gear do add-on Virtual Console no TWiLight.",
        "requirements": ["TWiLight Menu++", "Add-on Virtual Console"],
    },
}

# Extensões de ROM importáveis (ambíguas excluídas — só se pasta de origem conhecida)
IMPORTABLE_EXTS = frozenset(
    ext for ext, plat in PLATFORM_BY_EXT.items() if plat is not None
) | {".ids", ".app", ".srl"}

CONFLICT_RESOLUTIONS = frozenset({"replace", "keep_both", "skip"})
NDS_ROM_EXTS = frozenset({".nds", ".dsi", ".ids", ".app"})
_HEADER_EXTS = NDS_ROM_EXTS | {".srl"}

# Descrevem o arquivo antigo byte a byte: não servem à ROM que o substitui.
_HASH_SIDECAR_EXTS = frozenset({".sha1", ".md5"})

_BAK_SUFFIX = ".bak_import"
_FREE_MARGIN_BYTES = 4 * 1024 * 1024


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def normalize_save_mode(mode) -> Optional[str]:
    if mode is None or mode == "":
        return "delete"
    if not isinstance(mode, str):
        return None
    low = mode.strip().lower()
    if low in SAVE_MODES:
        return low
    return SAVE_MODE_ALIASES.get(low)


def default_saves_backup_dir() -> str:
    """Pasta padrão no Desktop (ou Documents) para backup de saves."""
    home = os.path.expanduser("~")
    for name in ("Desktop", "Ambiente de Trabalho", "Documents", "Documentos"):
        parent = os.path.join(home, name)
        if os.path.isdir(parent):
            return os.path.join(parent, DEFAULT_BACKUP_DIRNAME)
    return os.path.join(home, DEFAULT_BACKUP_DIRNAME)


def _roms_root(mount_path: str) -> str:
    return os.path.join(mount_path, "roms")


def _resolve_under_roms(mount_path: str, rel_path: str) -> Optional[str]:
    """Resolve rel_path sob /roms/; None se path traversal / fora da árvore."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        return None
    if "\x00" in rel_path:
        return None
    rel = rel_path.replace("\\", "/").lstrip("/")
    if rel.startswith("..") or "/../" in f"/{rel}/":
        return None
    roms = os.path.realpath(_roms_root(mount_path))
    candidate = os.path.realpath(os.path.join(roms, *rel.split("/")))
    try:
        common = os.path.commonpath([roms, candidate])
    except ValueError:
        return None
    if os.path.normcase(common) != os.path.normcase(roms):
        return None
    return candidate


def _format_size(n: int) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "?"
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def _valid_nds_tid(game_code: Optional[str]) -> Optional[str]:
    code = (game_code or "").replace("\x00", "").strip().upper()
    if len(code) != 4 or not code.isalnum():
        return None
    return code


def _strip_unique_name_suffix(name: str) -> str:
    """Remove sufixos de cópia: «Game (2)» / «Game_2» → «Game»."""
    s = (name or "").strip()
    if not s:
        return s
    s = re.sub(r"\s*\(\d+\)$", "", s)
    s = re.sub(r"_\d+$", "", s)
    return s.strip() or name.strip()


def duplicate_key(
    platform: Optional[str],
    game_code: Optional[str],
    clean_name: Optional[str],
) -> Optional[str]:
    """
    Chave de identidade para «mesmo jogo».
    NDS/DSi com TID válido → tid:XXXX; senão platform:nome_limpo.
    """
    tid = _valid_nds_tid(game_code)
    if tid:
        return f"tid:{tid}"
    plat = (platform or "").strip().lower()
    name = _strip_unique_name_suffix((clean_name or "").strip()).lower()
    if not plat or not name:
        return None
    return f"name:{plat}:{name}"


def conflict_id_for(dup_key: str, src_basename: str) -> str:
    base = os.path.basename(src_basename or "").strip() or "?"
    return f"{dup_key}|{base}"


def normalize_conflict_resolutions(raw) -> Optional[dict[str, str]]:
    """Valida mapa conflict_id → replace|keep_both|skip. None se inválido."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        return None
    out: dict[str, str] = {}
    for k, v in raw.items():
        if not isinstance(k, str) or not k.strip():
            continue
        if not isinstance(v, str):
            return None
        low = v.strip().lower()
        if low not in CONFLICT_RESOLUTIONS:
            return None
        out[k.strip()] = low
    return out


def _norm_real(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def _is_rom_name(name: str) -> bool:
    ext = os.path.splitext(name)[1].lower()
    return ext in PLATFORM_BY_EXT and not name.startswith("._") and not is_companion_ext(ext)


def _rom_files(roms_root: str) -> list[str]:
    """Caminhos das ROMs sob /roms/."""
    out: list[str] = []
    for root, dirs, files in os.walk(roms_root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIR_NAMES and not d.startswith(".")]
        out.extend(os.path.join(root, name) for name in files if _is_rom_name(name))
    return out


def _rom_platform(path: str) -> Optional[str]:
    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    header = kind = None
    if ext in _HEADER_EXTS:
        header = get_nds_header_info(path)
        kind = classify_nds_kind(header[0], header[1], header[3], name, at_sd_root=False)
    return detect_platform(path, name, ext, header_info=header, kind=kind)


def _find_sidecars(
    rom_path: str,
    roms_root: str,
    *,
    listing: Optional[dict[str, list[str]]] = None,
    all_roms: Optional[list[str]] = None,
    ignore=(),
) -> list[dict[str, Any]]:
    """
    Saves e extras com o mesmo stem: ao lado da ROM, em ``<pasta da ROM>/saves/``
    e em /roms/saves/.

    Com outra ROM de mesmo nome na pasta, o que é só dela fica de fora e o que
    serve às duas vem com ``shared: True``; quem apaga ou move deixa esses no lugar.
    ``all_roms`` estende a conferência a /roms/saves/, comum ao cartão inteiro.
    ``ignore``: ROMs que não contam como donas. ``listing``: cache de os.listdir.
    """
    base = os.path.basename(rom_path)
    stem_l = os.path.splitext(base)[0].lower()
    parent = os.path.dirname(rom_path)
    central = os.path.join(roms_root, SAVES_DIRNAME)
    at_root = os.path.normcase(parent) == os.path.normcase(roms_root)
    skip = {_norm_real(p) for p in (rom_path, *ignore)}

    def names_in(directory: str) -> list[str]:
        key = os.path.normcase(directory)
        if listing is not None and key in listing:
            return listing[key]
        try:
            names = os.listdir(directory)
        except OSError:
            names = []
        if listing is not None:
            listing[key] = names
        return names

    def family(name: str) -> str:
        ext = os.path.splitext(name)[1].lower()
        return save_family(PLATFORM_BY_EXT.get(ext) or ext)

    def rivals_in(paths) -> set[str]:
        return {
            family(p)
            for p in paths
            if os.path.splitext(os.path.basename(p))[0].lower() == stem_l
            and _is_rom_name(os.path.basename(p))
            and _norm_real(p) not in skip
        }

    mine = family(base)
    here = rivals_in(
        os.path.join(parent, n) for n in names_in(parent) if n.lower().startswith(stem_l)
    )
    found: list[dict[str, Any]] = []
    seen_dirs: set[str] = set()
    for directory in (parent, os.path.join(parent, SAVES_DIRNAME), central):
        real = _norm_real(directory)
        if real in seen_dirs:
            continue
        seen_dirs.add(real)
        is_central = directory == central and not at_root
        rivals = here if not is_central else rivals_in(all_roms or ())
        for name in names_in(directory):
            suffix = next((s for k, s in companion_index_keys(name) if k == stem_l), None)
            if not suffix:
                continue
            full = os.path.join(directory, name)
            if not os.path.isfile(full):
                continue
            shared = False
            if rivals:
                owner = companion_family(
                    suffix, in_saves_folder=directory != parent and not is_central
                )
                if owner in rivals and owner != mine:
                    continue
                shared = owner != mine or owner in rivals
            ext_l = os.path.splitext(name)[1].lower()
            try:
                size = os.path.getsize(full)
            except OSError:
                size = 0
            try:
                rel = os.path.relpath(full, roms_root).replace("\\", "/")
            except ValueError:
                rel = name
            found.append(
                {
                    "name": name,
                    "rel_path": rel,
                    "ext": ext_l,
                    "size": size,
                    "is_save": is_save_ext(ext_l),
                    "suffix": suffix,
                    "shared": shared,
                }
            )
    return found


def list_roms(mount_path: str, *, include_icons: bool = True) -> dict[str, Any]:
    """Lista jogos/apps sob /roms/ (só leitura).

    ``include_icons=False`` omite extração de ícones NDS (caminhos internos /
    duplicatas) — default True preserva o contrato da UI.
    """
    if not os.path.isdir(mount_path):
        return {"success": False, "error": "Cartão inexistente.", "roms": []}

    roms_root = _roms_root(mount_path)
    if not os.path.isdir(roms_root):
        return {"success": True, "roms": [], "count": 0, "message": "Pasta /roms/ ainda não existe."}

    known_parents = _KNOWN_ROM_PARENTS
    items: list[dict[str, Any]] = []
    listing: dict[str, list[str]] = {}
    for root, dirs, files in os.walk(roms_root, topdown=True):
        dirs[:] = [d for d in dirs if d not in SKIP_DIR_NAMES and not d.startswith(".")]
        for name in files:
            if name.startswith("._") or name.endswith(".partial") or name == ".DS_Store":
                continue
            ext = os.path.splitext(name)[1].lower()
            if is_companion_ext(ext):
                continue
            if ext not in PLATFORM_BY_EXT and ext not in (".ids", ".app", ".srl"):
                continue
            if PLATFORM_BY_EXT.get(ext) is None and ext not in (".ids", ".app", ".srl"):
                # .bin/.rom ambíguos: só se já estiverem sob pasta de plataforma
                parent = os.path.basename(root).lower()
                if parent not in known_parents:
                    continue

            full = os.path.join(root, name)
            if not os.path.isfile(full):
                continue

            header_info = None
            game_code = None
            raw_title = None
            kind = None
            if ext in (".nds", ".dsi", ".ids", ".app"):
                header_info = get_nds_header_info(full)
                raw_title, game_code, _uc, maker = header_info
                kind = classify_nds_kind(raw_title, game_code, maker, name, at_sd_root=False)

            platform = detect_platform(full, name, ext, header_info=header_info, kind=kind)
            if not platform:
                continue

            try:
                size = os.path.getsize(full)
            except OSError:
                size = 0
            try:
                rel = os.path.relpath(full, roms_root).replace("\\", "/")
            except ValueError:
                continue

            sidecars = _find_sidecars(full, roms_root, listing=listing)
            display = clean_rom_filename(name, game_code)
            icon_url = None
            if include_icons and ext in (".nds", ".dsi", ".ids", ".app"):
                try:
                    from core.nds_icon import nds_icon_data_url

                    icon_url = nds_icon_data_url(full)
                except Exception:
                    icon_url = None
            items.append(
                {
                    "rel_path": rel,
                    "name": name,
                    "display_name": display,
                    "platform": platform,
                    "kind": kind or "game",
                    "game_code": (game_code or "").replace("\x00", "").strip() or None,
                    "title": (raw_title or "").strip() or None,
                    "size": size,
                    "size_label": _format_size(size),
                    "has_save": any(s.get("is_save") for s in sidecars),
                    "sidecars": sidecars,
                    "icon": icon_url,
                }
            )

    items.sort(key=lambda r: ((r.get("platform") or ""), (r.get("display_name") or "").lower()))
    return {"success": True, "roms": items, "count": len(items)}

def _normalize_rel_dir(rel_dir) -> Optional[str]:
    """Normaliza pasta relativa sob /roms/; '' = raiz. None se inválido."""
    if rel_dir is None or rel_dir == "" or rel_dir == ".":
        return ""
    if not isinstance(rel_dir, str):
        return None
    if "\x00" in rel_dir:
        return None
    rel = rel_dir.replace("\\", "/").strip().strip("/")
    if not rel:
        return ""
    if rel.startswith("..") or "/../" in f"/{rel}/" or rel == "..":
        return None
    parts = [p for p in rel.split("/") if p and p != "."]
    for p in parts:
        if p.startswith(".") or p in SKIP_DIR_NAMES:
            return None
    return "/".join(parts)


def _sanitize_dir_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00]', "", name or "").strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:60]


def _file_entry(
    full: str, roms_root: str, listing: Optional[dict[str, list[str]]] = None
) -> Optional[dict[str, Any]]:
    """Metadados de um arquivo ROM (None se não for ROM listável)."""
    name = os.path.basename(full)
    if name.startswith("._") or name.endswith(".partial") or name == ".DS_Store":
        return None
    ext = os.path.splitext(name)[1].lower()
    if is_companion_ext(ext):
        return None
    if ext not in PLATFORM_BY_EXT and ext not in (".ids", ".app", ".srl"):
        return None
    if PLATFORM_BY_EXT.get(ext) is None and ext not in (".ids", ".app", ".srl"):
        parent = os.path.basename(os.path.dirname(full)).lower()
        known = {v for v in PLATFORM_BY_EXT.values() if v} | set(
            TWILIGHT_ROM_FOLDERS
        ) | {"dsiware"}
        if parent not in known:
            return None

    header_info = None
    game_code = None
    raw_title = None
    kind = None
    if ext in (".nds", ".dsi", ".ids", ".app"):
        header_info = get_nds_header_info(full)
        raw_title, game_code, _uc, maker = header_info
        kind = classify_nds_kind(raw_title, game_code, maker, name, at_sd_root=False)

    platform = detect_platform(full, name, ext, header_info=header_info, kind=kind)
    if not platform:
        return None

    try:
        size = os.path.getsize(full)
    except OSError:
        size = 0
    try:
        rel = os.path.relpath(full, roms_root).replace("\\", "/")
    except ValueError:
        return None

    sidecars = _find_sidecars(full, roms_root, listing=listing)
    display = clean_rom_filename(name, game_code)
    # Preferir ícone TWiLight custom; senão banner NDS.
    mount_path = os.path.dirname(roms_root)
    icon_url = None
    custom_icon = _custom_icon_path(mount_path, name)
    if custom_icon:
        icon_url = _png_data_url(custom_icon)
    if not icon_url and ext in (".nds", ".dsi", ".ids", ".app"):
        try:
            from core.nds_icon import nds_icon_data_url

            icon_url = nds_icon_data_url(full)
        except Exception:
            icon_url = None
    return {
        "rel_path": rel,
        "name": name,
        "display_name": display,
        "platform": platform,
        "kind": kind or "game",
        "game_code": (game_code or "").replace("\x00", "").strip() or None,
        "title": (raw_title or "").strip() or None,
        "size": size,
        "size_label": _format_size(size),
        "has_save": any(s.get("is_save") for s in sidecars),
        "sidecars": sidecars,
        "type": "file",
        "icon": icon_url,
    }


def list_rom_dir(mount_path: str, rel_dir: str = "") -> dict[str, Any]:
    """Lista pastas e ROMs em um nível sob /roms/<rel_dir>."""
    if not os.path.isdir(mount_path):
        return {"success": False, "error": "Cartão inexistente.", "dirs": [], "files": []}

    norm = _normalize_rel_dir(rel_dir)
    if norm is None:
        return {"success": False, "error": "Pasta inválida.", "dirs": [], "files": []}

    roms_root = _roms_root(mount_path)
    if norm:
        target = _resolve_under_roms(mount_path, norm)
        if not target or not os.path.isdir(target):
            return {
                "success": False,
                "error": f"Pasta /roms/{norm}/ inexistente.",
                "dirs": [],
                "files": [],
                "rel_dir": norm,
            }
    else:
        target = os.path.realpath(roms_root)

    dirs_out: list[dict[str, Any]] = []
    files_out: list[dict[str, Any]] = []
    listing: dict[str, list[str]] = {}
    try:
        names = sorted(os.listdir(target), key=lambda n: n.lower())
    except FileNotFoundError:
        names = []  # cartão ainda sem /roms/: quem lista não cria a pasta
    except OSError as e:
        return {"success": False, "error": redact_text(e), "dirs": [], "files": []}

    for name in names:
        if name.startswith(".") or name in SKIP_DIR_NAMES:
            continue
        full = os.path.join(target, name)
        if os.path.isdir(full):
            try:
                child_count = sum(
                    1
                    for c in os.listdir(full)
                    if not c.startswith(".") and c not in SKIP_DIR_NAMES
                )
            except OSError:
                child_count = 0
            try:
                rel = os.path.relpath(full, roms_root).replace("\\", "/")
            except ValueError:
                continue
            dirs_out.append(
                {
                    "name": name,
                    "rel_path": rel,
                    "item_count": child_count,
                    "type": "dir",
                }
            )
        elif os.path.isfile(full):
            entry = _file_entry(full, roms_root, listing)
            if entry:
                files_out.append(entry)

    return {
        "success": True,
        "rel_dir": norm,
        "dirs": dirs_out,
        "files": files_out,
        "count": len(dirs_out) + len(files_out),
    }


def list_rom_tree(mount_path: str) -> dict[str, Any]:
    """Árvore de pastas sob /roms/ (só dirs)."""
    if not os.path.isdir(mount_path):
        return {"success": False, "error": "Cartão inexistente.", "tree": []}

    roms_root = _roms_root(mount_path)
    if not os.path.isdir(roms_root):
        return {
            "success": True,
            "tree": [{"name": "roms", "rel_path": "", "children": []}],
        }

    def walk_dirs(abs_dir: str, rel: str) -> list[dict[str, Any]]:
        children: list[dict[str, Any]] = []
        try:
            names = sorted(os.listdir(abs_dir), key=lambda n: n.lower())
        except OSError:
            return children
        for name in names:
            if name.startswith(".") or name in SKIP_DIR_NAMES:
                continue
            full = os.path.join(abs_dir, name)
            if not os.path.isdir(full):
                continue
            child_rel = f"{rel}/{name}" if rel else name
            children.append(
                {
                    "name": name,
                    "rel_path": child_rel,
                    "children": walk_dirs(full, child_rel),
                }
            )
        return children

    return {
        "success": True,
        "tree": [
            {
                "name": "roms",
                "rel_path": "",
                "children": walk_dirs(roms_root, ""),
            }
        ],
    }


def browse_roms(mount_path: str, rel_dir: str = "") -> dict[str, Any]:
    """
    Snapshot atómico do explorador: pasta atual + árvore.
    Uma só chamada evita corrida de OP_LOCK entre list_rom_dir e list_rom_tree.
    """
    dir_res = list_rom_dir(mount_path, rel_dir)
    if not dir_res.get("success"):
        return dir_res
    tree_res = list_rom_tree(mount_path)
    if not tree_res.get("success"):
        return {
            "success": False,
            "error": tree_res.get("error") or "Falha ao listar árvore.",
            "dirs": [],
            "files": [],
            "tree": [],
        }
    return {
        "success": True,
        "rel_dir": dir_res.get("rel_dir") or "",
        "dirs": dir_res.get("dirs") or [],
        "files": dir_res.get("files") or [],
        "count": dir_res.get("count") or 0,
        "tree": tree_res.get("tree") or [],
    }


def mkdir_rom_dir(
    mount_path: str, parent_rel: str = "", name: str = "", log_callback=None
) -> tuple[bool, str, dict]:
    """Cria subpasta sob /roms/<parent_rel>/<name>."""
    log = lambda msg: emit_log(log_callback, msg)
    parent = _normalize_rel_dir(parent_rel)
    if parent is None:
        return False, "Pasta pai inválida.", {}
    folder = _sanitize_dir_name(name if isinstance(name, str) else "")
    if not folder:
        return False, "Nome de pasta inválido.", {}
    if folder.startswith(".") or folder in SKIP_DIR_NAMES:
        return False, "Nome de pasta reservado.", {}

    roms_root = _roms_root(mount_path)
    if parent:
        base = _resolve_under_roms(mount_path, parent)
        if not base or not os.path.isdir(base):
            return False, f"Pasta /roms/{parent}/ inexistente.", {}
    else:
        os.makedirs(roms_root, exist_ok=True)
        base = roms_root

    dest = os.path.join(base, folder)
    # Revalidar que fica sob roms
    check_rel = f"{parent}/{folder}" if parent else folder
    if _resolve_under_roms(mount_path, check_rel) is None and not os.path.isdir(dest):
        # Antes de criar, validar path conceptual
        pass
    resolved = _resolve_under_roms(mount_path, check_rel)
    # Se ainda não existe, construir e validar parent+name
    if resolved is None:
        candidate = os.path.realpath(os.path.join(base, folder))
        try:
            common = os.path.commonpath([os.path.realpath(roms_root), candidate])
        except ValueError:
            return False, "Caminho fora de /roms/.", {}
        if os.path.normcase(common) != os.path.normcase(os.path.realpath(roms_root)):
            return False, "Caminho fora de /roms/.", {}

    if os.path.exists(dest):
        return False, f"Já existe: /roms/{check_rel}/", {}
    try:
        os.makedirs(dest, exist_ok=False)
        sync_volume(mount_path)
    except OSError as e:
        return False, f"Falha ao criar pasta: {e}", {}
    log(f"📁 Criada /roms/{check_rel}/")
    return True, f"Pasta /roms/{check_rel}/ criada.", {"rel_path": check_rel}


def move_roms(
    mount_path: str,
    rel_paths: list,
    dest_rel_dir: str = "",
    log_callback=None,
) -> tuple[bool, str, dict]:
    """
    Move ROMs (e sidecars com o mesmo stem) para /roms/<dest_rel_dir>/.

    Saves de ``<pasta antiga>/saves/`` vão para ``<pasta nova>/saves/``. Os de
    /roms/saves/, comuns ao cartão, ficam onde estão.
    """
    log = lambda msg: emit_log(log_callback, msg)
    dest_norm = _normalize_rel_dir(dest_rel_dir)
    if dest_norm is None:
        return False, "Pasta de destino inválida.", {}

    if not isinstance(rel_paths, (list, tuple)) or not rel_paths:
        return False, "Nenhum item selecionado.", {}

    roms_root = _roms_root(mount_path)
    if dest_norm:
        dest_dir = _resolve_under_roms(mount_path, dest_norm)
        if not dest_dir or not os.path.isdir(dest_dir):
            return False, f"Destino /roms/{dest_norm}/ inexistente.", {}
    else:
        os.makedirs(roms_root, exist_ok=True)
        dest_dir = os.path.realpath(roms_root)

    moved = 0
    sidecars_moved = 0
    failures = 0
    skipped = 0
    save_location = _twilight_save_location(mount_path)
    central_saves = _norm_real(os.path.join(roms_root, SAVES_DIRNAME))

    log(
        f"=== Mover {_count(len(rel_paths), 'item', 'itens')} ➔ "
        f"/roms/{dest_norm + '/' if dest_norm else ''} ==="
    )

    for rel in rel_paths:
        if not isinstance(rel, str):
            failures += 1
            continue
        src = _resolve_under_roms(mount_path, rel)
        if not src or not os.path.isfile(src):
            log(f"⚠️ Não encontrado: {rel}")
            failures += 1
            continue

        ext = os.path.splitext(src)[1].lower()
        if is_save_ext(ext) or is_companion_ext(ext):
            log(f"⚠️ Ignorado (save/sidecar avulso): {rel}")
            skipped += 1
            continue

        # Já no destino?
        if os.path.normcase(os.path.dirname(src)) == os.path.normcase(dest_dir):
            skipped += 1
            continue

        src_dir = os.path.dirname(src)
        src_at_root = _norm_real(src_dir) == _norm_real(roms_root)
        src_saves = _norm_real(os.path.join(src_dir, SAVES_DIRNAME))
        platform = _rom_platform(src)
        # (caminho, sufixo, veio de <pasta>/saves/)
        follow: list[tuple[str, str, bool]] = []
        for sc in _find_sidecars(src, roms_root):
            sc_path = _resolve_under_roms(mount_path, sc["rel_path"])
            if not sc_path or not os.path.isfile(sc_path):
                continue
            sc_dir = _norm_real(os.path.dirname(sc_path))
            if sc_dir == central_saves and (not src_at_root or save_location == 2):
                continue
            if sc["shared"]:
                log(
                    f"⚠️ {sc['name']} também serve a outro jogo de mesmo nome na pasta "
                    "e ficou onde estava."
                )
                continue
            follow.append((sc_path, sc["suffix"], sc_dir == src_saves))

        dest_rom = _unique_path(os.path.join(dest_dir, os.path.basename(src)))
        try:
            shutil.move(src, dest_rom)
            moved += 1
            try:
                new_rel = os.path.relpath(dest_rom, roms_root).replace("\\", "/")
            except ValueError:
                new_rel = os.path.basename(dest_rom)
            log(f"📦 {rel} ➔ /roms/{new_rel}")
        except Exception as e:
            failures += 1
            log(f"⚠️ Falha ao mover {rel}: {e}")
            continue

        final_stem = os.path.splitext(os.path.basename(dest_rom))[0]
        for sc_path, suffix, from_saves in follow:
            sc_dir = (
                os.path.join(dest_dir, SAVES_DIRNAME)
                if from_saves
                else companion_dir(dest_dir, roms_root, platform, suffix, save_location)
            )
            try:
                os.makedirs(sc_dir, exist_ok=True)
                shutil.move(sc_path, _unique_path(os.path.join(sc_dir, f"{final_stem}{suffix}")))
                sidecars_moved += 1
            except Exception as e:
                failures += 1
                log(f"⚠️ Falha ao mover {os.path.basename(sc_path)}: {e}")

        _drop_empty_saves_dir(src_dir, roms_root)
        _remove_empty_parents(src, roms_root)

    try:
        sync_volume(mount_path)
    except Exception:
        pass

    dest_label = f"/roms/{dest_norm}/" if dest_norm else "/roms/"
    msg = (
        _count(moved, "movido", "movidos")
        + (f", {_count(sidecars_moved, 'save ou extra', 'saves e extras')}" if sidecars_moved else "")
        + (f"; {_count(skipped, 'ignorado', 'ignorados')}" if skipped else "")
        + (f"; {_count(failures, 'falha', 'falhas')}" if failures else "")
        + f" ➔ {dest_label}"
    )
    log(f"✅ {msg}")
    if moved:
        invalidate_rom_dup_index(mount_path)
    if moved == 0 and failures:
        return False, msg, {"moved": 0, "failures": failures}
    return True, msg, {
        "moved": moved,
        "sidecars": sidecars_moved,
        "skipped": skipped,
        "failures": failures,
    }


def _companion_saves_near(host_path: str) -> list[str]:
    """Arquivos de save/estado com o mesmo stem ao lado da ROM no computador."""
    stem = os.path.splitext(os.path.basename(host_path))[0]
    stem_l = stem.lower()
    parent = os.path.dirname(host_path)
    out: list[str] = []
    try:
        for name in os.listdir(parent):
            for key, _suffix in companion_index_keys(name):
                if key != stem_l:
                    continue
                if not is_save_ext(os.path.splitext(name)[1]):
                    continue
                full = os.path.join(parent, name)
                if os.path.isfile(full):
                    out.append(full)
                break
    except OSError:
        pass
    return out


def _suffix_for(companion: str, rom: str) -> str:
    """Sufixo do save em relação à ROM: ``Sonic.gg.sav`` de ``Sonic.gg`` é ``.gg.sav``."""
    stem = os.path.splitext(os.path.basename(rom))[0].lower()
    for key, suffix in companion_index_keys(os.path.basename(companion)):
        if key == stem:
            return suffix
    return os.path.splitext(companion)[1].lower()


def _rom_dup_summary(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "rel_path": item.get("rel_path"),
        "name": item.get("name"),
        "display_name": item.get("display_name") or item.get("name"),
        "platform": item.get("platform"),
        "game_code": item.get("game_code"),
        "size": item.get("size") or 0,
        "size_label": item.get("size_label") or _format_size(item.get("size") or 0),
        "has_save": bool(item.get("has_save")),
    }


def _index_roms_by_dup_key(
    mount_path: str, *, use_cache: bool = True
) -> dict[str, list[dict[str, Any]]]:
    """Indexa ROMs do cartão por chave de duplicata (ignora system)."""
    try:
        cache_key = os.path.realpath(mount_path)
    except OSError:
        cache_key = mount_path
    now = time.monotonic()
    if use_cache:
        hit = _DUP_INDEX_CACHE.get(cache_key)
        if hit and now - hit[0] < _DUP_INDEX_TTL_S:
            return hit[1]

    listed = list_roms(mount_path, include_icons=False)
    if not listed.get("success"):
        return {}
    index: dict[str, list[dict[str, Any]]] = {}
    for item in listed.get("roms") or []:
        if not isinstance(item, dict):
            continue
        if (item.get("kind") or "game") == "system":
            continue
        key = duplicate_key(
            item.get("platform"),
            item.get("game_code"),
            item.get("display_name") or clean_rom_filename(
                item.get("name") or "", item.get("game_code")
            ),
        )
        if not key:
            continue
        index.setdefault(key, []).append(_rom_dup_summary(item))
    _DUP_INDEX_CACHE[cache_key] = (now, index)
    return index


def _index_item_path(mount_path: str, item: Any) -> Optional[str]:
    """Caminho de um item do índice; None se inválido ou se já não existe."""
    rel = item.get("rel_path") if isinstance(item, dict) else None
    if not isinstance(rel, str) or not rel.strip():
        return None
    path = _resolve_under_roms(mount_path, rel)
    return path if path and os.path.isfile(path) else None


def _rom_has_save(path: str, roms_root: str) -> bool:
    return any(s["is_save"] for s in _find_sidecars(path, roms_root))


def _duplicate_item(mount_path: str, item: dict[str, Any]) -> dict[str, Any]:
    path = _index_item_path(mount_path, item)
    digest = None
    if path:
        try:
            digest = sha256_from_media(path)
        except OSError:
            pass  # sem hash o grupo nunca é dado como cópia exata
    return {
        **item,
        "filename": os.path.basename(str(item.get("rel_path") or "")),
        "has_save": bool(path) and _rom_has_save(path, _roms_root(mount_path)),
        "sha256": digest,
    }


def find_duplicate_roms(mount_path: str) -> dict[str, Any]:
    """Grupos de jogos iguais sob /roms/ (≥2 arquivos por chave).

    ``kind`` é "exact" quando todos os arquivos têm o mesmo SHA-256 e "variant"
    quando só o jogo coincide (tradução, hack ou revisão). ``exact_hashes`` lista
    os SHA-256 repetidos dentro do grupo.
    """
    if not os.path.isdir(mount_path):
        return {"success": False, "error": "Cartão inexistente.", "groups": []}
    index = _index_roms_by_dup_key(mount_path)
    groups: list[dict[str, Any]] = []
    for key, items in sorted(index.items(), key=lambda kv: kv[0]):
        if len(items) < 2:
            continue
        label = items[0].get("display_name") or key
        tid = key[4:] if key.startswith("tid:") else None
        if tid:
            label = f"{label} ({tid})"
        detailed = [_duplicate_item(mount_path, item) for item in items]
        hashes = [d["sha256"] for d in detailed]
        exact = None not in hashes and len(set(hashes)) == 1
        groups.append(
            {
                "key": key,
                "label": label,
                "items": detailed,
                "kind": "exact" if exact else "variant",
                "exact_hashes": sorted({h for h in hashes if h and hashes.count(h) > 1}),
            }
        )
    return {"success": True, "groups": groups, "count": len(groups)}


def _collect_import_jobs(
    mount_path: str,
    host_paths: list,
    log=None,
    cancel_check=None,
) -> tuple[list[tuple], int, dict, list[str]]:
    """
    Expande arquivos e monta jobs de import.
    Devolve (jobs, skipped, expand_stats, expand_errors).
    Cada job: (src, clean, ext, platform, game_code, raw_title, kind, companions, bytes).
    Caller deve cleanup_expand_staging(expand_stats).
    """
    from core.archive_roms import expand_rom_sources

    jobs: list[tuple] = []
    skipped = 0
    expand_stats: dict = {}
    rom_paths, expand_errors, expand_stats = expand_rom_sources(
        list(host_paths), IMPORTABLE_EXTS, cancel_check=cancel_check
    )
    mount_real = os.path.realpath(mount_path)
    for src in rom_paths:
        if not os.path.isfile(src):
            if log:
                log(f"⚠️ Ignorado (não é arquivo): {redact_text(src)}")
            skipped += 1
            continue
        try:
            if os.path.commonpath([mount_real, src]) == mount_real:
                if log:
                    log(f"⚠️ Ignorado (já no cartão): {os.path.basename(src)}")
                skipped += 1
                continue
        except ValueError:
            pass

        name = os.path.basename(src)
        ext = os.path.splitext(name)[1].lower()
        if ext not in IMPORTABLE_EXTS and PLATFORM_BY_EXT.get(ext) is None:
            if log:
                log(f"⚠️ Extensão não suportada: {name}")
            skipped += 1
            continue

        header_info = None
        game_code = None
        raw_title = None
        kind = None
        if ext in NDS_ROM_EXTS:
            header_info = get_nds_header_info(src)
            raw_title, game_code, _uc, maker = header_info
            kind = classify_nds_kind(raw_title, game_code, maker, name, at_sd_root=False)
            if kind == "system":
                if log:
                    log(f"⚠️ Ignorado (bootloader/sistema): {name}")
                skipped += 1
                continue

        platform = detect_platform(src, name, ext, header_info=header_info, kind=kind)
        if not platform:
            if log:
                log(f"⚠️ Plataforma desconhecida: {name}")
            skipped += 1
            continue

        clean = clean_rom_filename(name, game_code)
        companions = _companion_saves_near(src)
        job_bytes = 0
        try:
            job_bytes += os.path.getsize(src)
            for c in companions:
                job_bytes += os.path.getsize(c)
        except OSError:
            pass
        jobs.append(
            (src, clean, ext, platform, game_code, raw_title, kind, companions, job_bytes)
        )
    return jobs, skipped, expand_stats, list(expand_errors)


def _free_bak_path(path: str) -> str:
    """``path.bak_import`` ou a primeira variação livre: um .bak nunca é sobrescrito."""
    bak = f"{path}{_BAK_SUFFIX}"
    n = 2
    while os.path.lexists(bak):
        bak = f"{path}{_BAK_SUFFIX}{n}"
        n += 1
    return bak


def _set_aside(path: str, undo: UndoStack, baks: list[str]) -> None:
    """Tira ``path`` do caminho sem apagar; o rollback devolve."""
    bak = _free_bak_path(path)
    os.replace(path, bak)
    undo.push_restore_file(bak, path)
    baks.append(bak)


def _retire_existing_roms(
    mount_path: str,
    existing_items: list[dict[str, Any]],
    new_path: str,
    save_location: int,
    undo: UndoStack,
    baks: list[str],
    log,
) -> tuple[int, list[tuple[bool, str, str]]]:
    """
    Troca as ROMs substituídas por ``.bak_import``; quem chama os apaga no fim do lote.

    Devolve quantas saíram e os saves/sidecars que eram só delas, como
    (é o save em uso no console, caminho, sufixo).
    """
    roms_root = _roms_root(mount_path)
    paths: list[str] = []
    for item in existing_items:
        path = _index_item_path(mount_path, item)
        if path and path not in paths:
            paths.append(path)

    all_roms = _rom_files(roms_root)
    companions: dict[str, tuple[bool, str, str]] = {}
    for path in paths:
        rom_dir = os.path.dirname(path)
        platform = _rom_platform(path)
        for sc in _find_sidecars(
            path, roms_root, all_roms=all_roms, ignore=(*paths, new_path)
        ):
            sc_path = _resolve_under_roms(mount_path, sc["rel_path"])
            if not sc_path or not os.path.isfile(sc_path):
                continue
            if sc["shared"]:
                log(
                    f"⚠️ {sc['name']} também serve a outro jogo de mesmo nome e ficou "
                    "onde estava."
                )
                continue
            in_use = companion_dir(rom_dir, roms_root, platform, sc["suffix"], save_location)
            companions.setdefault(
                sc_path,
                (_norm_real(os.path.dirname(sc_path)) == _norm_real(in_use), sc_path, sc["suffix"]),
            )
    for path in paths:
        _set_aside(path, undo, baks)
        rel = os.path.relpath(path, os.path.realpath(roms_root)).replace("\\", "/")
        log(f"♻️ Substituir: /roms/{rel}")
    return len(paths), list(companions.values())


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _place_companions(
    dest: str,
    platform: Optional[str],
    roms_root: str,
    save_location: int,
    old: list[tuple[bool, str, str]],
    incoming: list[tuple[str, str]],
    backup_dir: str,
    undo: UndoStack,
    baks: list[str],
    log,
    log_callback=None,
) -> tuple[int, int]:
    """
    Deixa saves e sidecars com o nome final do jogo ``dest``, na pasta que o console lê.

    Sem save novo, os do cartão continuam valendo. Com save novo, o anterior é
    copiado para ``backup_dir``, no computador, antes de sair do cartão.
    Devolve (saves copiados do computador, bytes).
    """
    dest_dir = os.path.dirname(dest)
    final_stem = os.path.splitext(os.path.basename(dest))[0]

    def rel(path: str) -> str:
        return os.path.relpath(path, roms_root).replace("\\", "/")

    def is_save(suffix: str) -> bool:
        return is_save_ext(os.path.splitext(suffix)[1] or suffix)

    def free_target(suffix: str) -> str:
        folder = companion_dir(dest_dir, roms_root, platform, suffix, save_location)
        os.makedirs(folder, exist_ok=True)
        return os.path.join(folder, f"{final_stem}{suffix}")

    incoming_save = any(is_save(suffix) for _p, suffix in incoming)
    kept: dict[str, str] = {}
    # O save em uso vem antes da data: o nds-bootstrap grava direto nos setores e
    # não atualiza a data do arquivo.
    for _in_use, path, suffix in sorted(old, key=lambda c: (not c[0], -_mtime(c[1]), c[1])):
        if suffix in _HASH_SIDECAR_EXTS:
            _set_aside(path, undo, baks)
            continue
        if suffix not in kept and not (incoming_save and is_save(suffix)):
            kept[suffix] = path
            continue
        os.makedirs(backup_dir, exist_ok=True)
        saved = _unique_path(os.path.join(backup_dir, os.path.basename(path)))
        copy_verified(path, saved)
        log(
            f"💾 {os.path.basename(path)} do cartão guardado em {redact_path(saved)} "
            "antes da substituição."
        )
        _set_aside(path, undo, baks)

    for suffix, path in kept.items():
        target = free_target(suffix)
        if os.path.abspath(path) == os.path.abspath(target):
            continue
        if os.path.exists(target) and not _same_file(path, target):
            target = _unique_path(target)
            log(
                f"⚠️ Já existe outro {final_stem}{suffix}; o de {os.path.basename(path)} "
                f"ficou como {os.path.basename(target)}."
            )
        os.replace(path, target)
        undo.push_restore_file(target, path)
        log(f"💾 {os.path.basename(path)} mantido ➔ /roms/{rel(target)}")

    copied = copied_bytes = 0
    for src, suffix in incoming:
        target = free_target(suffix)
        if os.path.exists(target):
            target = _unique_path(target)
            log(
                f"⚠️ Já existe outro {final_stem}{suffix}; o importado ficou como "
                f"{os.path.basename(target)}."
            )
        copied_bytes += copy_fast(src, target, log_callback=log_callback)
        undo.push_remove(target)
        copied += 1
        log(f"💾 Save ➔ /roms/{rel(target)}")
    return copied, copied_bytes


def check_rom_import_conflicts(
    mount_path: str,
    host_paths: list,
    layout: str = "console",
    dest_rel_dir: str = "",
) -> dict[str, Any]:
    """Pré-scan de import: conflitos por chave de duplicata (sem escrever)."""
    from core.archive_roms import cleanup_expand_staging

    mode = normalize_layout(layout)
    if mode is None:
        return {"success": False, "error": f"Layout inválido: {layout!r}.", "conflicts": []}
    dest_norm = _normalize_rel_dir(dest_rel_dir) if dest_rel_dir else ""
    if dest_norm is None:
        return {"success": False, "error": "Pasta de destino inválida.", "conflicts": []}
    if dest_norm:
        forced = _resolve_under_roms(mount_path, dest_norm)
        if not forced or not os.path.isdir(forced):
            return {
                "success": False,
                "error": f"Destino /roms/{dest_norm}/ inexistente.",
                "conflicts": [],
            }
    if not isinstance(host_paths, (list, tuple)) or not host_paths:
        return {"success": False, "error": "Nenhum arquivo selecionado.", "conflicts": []}
    if not os.path.isdir(mount_path):
        return {"success": False, "error": "Cartão inexistente.", "conflicts": []}

    expand_stats: dict = {}
    try:
        jobs, skipped, expand_stats, expand_errors = _collect_import_jobs(
            mount_path, list(host_paths)
        )
    except Exception as e:
        return {"success": False, "error": redact_text(f"Falha ao preparar arquivos: {e}"), "conflicts": []}

    try:
        if not jobs:
            return {
                "success": False,
                "error": " ".join(
                    ["Nenhuma ROM válida para importar.", "; ".join(expand_errors[:3])]
                ).strip(),
                "conflicts": [],
                "skipped": skipped,
                "expand_errors": expand_errors[:5],
            }
        index = _index_roms_by_dup_key(mount_path)
        roms_root = _roms_root(mount_path)
        conflicts: list[dict[str, Any]] = []
        for job in jobs:
            src, clean, _ext, platform, game_code, _rt, _kind, companions, _b = job
            key = duplicate_key(platform, game_code, clean)
            if not key:
                continue
            existing = index.get(key) or []
            if not existing:
                continue
            basename = os.path.basename(src)
            conflicts.append(
                {
                    "conflict_id": conflict_id_for(key, basename),
                    "key": key,
                    "src_name": basename,
                    "display_name": clean,
                    "platform": platform,
                    "game_code": _valid_nds_tid(game_code),
                    "existing": existing,
                    "existing_has_save": any(
                        _rom_has_save(path, roms_root)
                        for path in (_index_item_path(mount_path, e) for e in existing)
                        if path
                    ),
                    "incoming_has_save": any(
                        is_save_ext(os.path.splitext(c)[1]) for c in companions
                    ),
                }
            )
        return {
            "success": True,
            "conflicts": conflicts,
            "job_count": len(jobs),
            "skipped": skipped,
            "has_conflicts": bool(conflicts),
        }
    finally:
        cleanup_expand_staging(expand_stats)


def import_roms(
    mount_path: str,
    host_paths: list,
    layout: str = "console",
    dest_rel_dir: str = "",
    log_callback=None,
    conflict_resolutions=None,
) -> tuple[bool, str, dict]:
    """
    Copia ROMs (e saves companheiros) do host para /roms/ com cópia rápida.
    Se dest_rel_dir for uma pasta existente sob /roms/, grava lá (ignora layout).
    Caso contrário usa rom_dest_dir + layout.

    conflict_resolutions: mapa conflict_id → replace|keep_both|skip.
    Sem entrada para um conflito → keep_both (comportamento histórico).

    Uma falha desfaz só o jogo em que ela aconteceu, com os saves; os outros do
    lote ficam. Cancelar descarta só o jogo em andamento. As ROMs substituídas
    ficam em ``.bak_import`` até o fim do lote, portanto ocupam espaço até lá.
    """
    from core.archive_roms import cleanup_expand_staging
    from core.progress import (
        OperationCancelled,
        ProgressTracker,
        check_cancelled,
        emit_progress,
    )

    log = lambda msg: emit_log(log_callback, msg)
    mode = normalize_layout(layout)
    if mode is None:
        return False, f"Layout inválido: {layout!r}.", {}

    resolutions = normalize_conflict_resolutions(conflict_resolutions)
    if resolutions is None:
        return False, "Resoluções de conflito inválidas.", {}

    forced_dest = None
    dest_norm = _normalize_rel_dir(dest_rel_dir) if dest_rel_dir else ""
    if dest_norm is None:
        return False, "Pasta de destino inválida.", {}
    if dest_norm:
        forced_dest = _resolve_under_roms(mount_path, dest_norm)
        if not forced_dest or not os.path.isdir(forced_dest):
            return False, f"Destino /roms/{dest_norm}/ inexistente.", {}

    if not isinstance(host_paths, (list, tuple)) or not host_paths:
        return False, "Nenhum arquivo selecionado.", {}

    roms_root = _roms_root(mount_path)
    os.makedirs(roms_root, exist_ok=True)

    expand_stats: dict = {}
    emit_progress(
        {"op": "import_roms", "label": "Preparando arquivos…", "cancellable": True}
    )
    try:
        jobs, skipped, expand_stats, expand_errors = _collect_import_jobs(
            mount_path, list(host_paths), log=log, cancel_check=check_cancelled
        )
    except OperationCancelled:
        msg = "Importação cancelada. Nenhum jogo foi copiado."
        log(f"⚠️ {msg}")
        return False, msg, {"imported": 0, "cancelled": True}
    except Exception as e:
        return False, f"Falha ao preparar arquivos: {e}", {}

    for err in expand_errors:
        log(f"⚠️ {err}")
        skipped += 1
    if expand_stats.get("archives"):
        log(
            f"Compactados: {expand_stats['archives']} · "
            f"ROMs extraídas: {expand_stats.get('extracted_roms', 0)}"
        )

    if not jobs:
        cleanup_expand_staging(expand_stats)
        msg = "Nenhuma ROM válida para importar."
        if expand_errors:
            msg += " " + "; ".join(expand_errors[:3])
        return False, msg, {"skipped": skipped}

    index = _index_roms_by_dup_key(mount_path)
    # Filtrar skips e calcular bytes a copiar
    active_jobs: list[tuple] = []
    total_bytes = 0
    for job in jobs:
        src, clean, ext, platform, game_code, raw_title, kind, companions, job_bytes = job
        key = duplicate_key(platform, game_code, clean)
        cid = conflict_id_for(key, os.path.basename(src)) if key else None
        existing = index.get(key) if key else None
        resolution = "keep_both"
        if existing and cid:
            resolution = resolutions.get(cid, "keep_both")
        if resolution == "skip":
            log(f"⏭️ Ignorado (duplicata): {os.path.basename(src)}")
            skipped += 1
            continue
        active_jobs.append(
            (src, clean, ext, platform, game_code, raw_title, kind, companions, resolution, existing or [])
        )
        total_bytes += job_bytes

    if not active_jobs:
        cleanup_expand_staging(expand_stats)
        return True, f"Nada a importar ({_count(skipped, 'ignorado', 'ignorados')}).", {
            "imported": 0,
            "skipped": skipped,
        }

    try:
        free = shutil.disk_usage(mount_path).free
    except OSError:
        free = None
    if free is not None and free < total_bytes + _FREE_MARGIN_BYTES:
        cleanup_expand_staging(expand_stats)
        need_mb = (total_bytes + _FREE_MARGIN_BYTES) / (1024 * 1024)
        return (
            False,
            f"Espaço insuficiente no cartão (precisa de ~{need_mb:.0f} MB livres).",
            {},
        )

    dest_note = f"pasta=/roms/{dest_norm}/" if forced_dest else f"layout={mode}"
    log(
        f"=== Importar {_count(len(active_jobs), 'ROM', 'ROMs')} "
        f"(cópia rápida, {dest_note}) ==="
    )
    save_location = _twilight_save_location(mount_path)
    saves_backup = os.path.join(
        default_saves_backup_dir(), f"replace_{time.strftime('%Y%m%d-%H%M%S')}"
    )
    baks: list[str] = []
    consumed_existing: set[str] = set()
    imported = 0
    saves_copied = 0
    failures = 0
    first_error = ""
    bytes_copied = 0
    replaced = 0

    tracker = ProgressTracker(
        "import_roms",
        label="Iniciando…",
        total_items=len(active_jobs),
        total_bytes=total_bytes,
    )
    tracker.tick(force=True)

    def settle() -> None:
        """Grava o lote no meio físico e só então apaga as ROMs substituídas."""
        if imported:
            invalidate_rom_dup_index(mount_path)
        sync_volume(mount_path)
        if not baks:
            return
        for bak in baks:
            try:
                os.remove(bak)
            except OSError as e:
                log(f"⚠️ Não foi possível apagar {os.path.basename(bak)}: {e}")
        for folder in {os.path.dirname(b) for b in baks}:
            if os.path.basename(folder).lower() == SAVES_DIRNAME:
                folder = os.path.dirname(folder)
            _drop_empty_saves_dir(folder, roms_root)
        baks.clear()
        sync_volume(mount_path)

    def result_stats(**extra) -> dict:
        return {
            "imported": imported,
            "saves": saves_copied,
            "skipped": skipped,
            "failures": failures,
            "bytes": bytes_copied,
            "replaced": replaced,
            **extra,
        }

    try:
        for i, (
            src,
            clean,
            ext,
            platform,
            game_code,
            raw_title,
            _kind,
            companions,
            resolution,
            existing,
        ) in enumerate(active_jobs, start=1):
            check_cancelled()
            base_name = os.path.basename(src)
            try:
                src_size = max(0, int(os.path.getsize(src)))
            except OSError:
                src_size = 0
            if forced_dest:
                dest_dir = forced_dest
            else:
                franchise = None
                if platform != "apps" and mode in ("franchise", "both"):
                    franchise = detect_franchise(
                        clean,
                        game_code=game_code,
                        raw_title=raw_title,
                        original_name=base_name,
                    )
                dest_dir = rom_dest_dir(roms_root, platform, franchise, mode)

            out_ext = ext
            if out_ext == ".ids":
                out_ext = ".nds"
            if out_ext == ".app":
                out_ext = ".dsi"

            intended = os.path.join(dest_dir, f"{clean}{out_ext}")
            # Cada jogo do cartão é substituído uma vez: o segundo arquivo do lote
            # com o mesmo código (original + hack) entra ao lado do primeiro.
            to_replace = {
                str(e.get("rel_path")): e
                for e in existing
                if resolution == "replace" and str(e.get("rel_path")) not in consumed_existing
            }
            undo = UndoStack()
            item_baks: list[str] = []
            try:
                os.makedirs(dest_dir, exist_ok=True)
                # Substituir: a cópia nova vai primeiro para um nome livre; o antigo
                # só sai do caminho depois que ela termina.
                dest = _unique_path(intended)
                n = copy_fast(
                    src, dest, log_callback=log_callback, cancel_check=check_cancelled
                )
                undo.push_remove(dest)
                # Daqui até o fim dos saves não se cancela: jogo e saves são um só.
                n_replaced = 0
                old_companions: list[tuple[bool, str, str]] = []
                if to_replace:
                    n_replaced, old_companions = _retire_existing_roms(
                        mount_path,
                        list(to_replace.values()),
                        dest,
                        save_location,
                        undo,
                        item_baks,
                        log,
                    )
                    if dest != intended and not os.path.exists(intended):
                        os.replace(dest, intended)
                        undo.push_remove(intended)
                        dest = intended
                n_saves, save_bytes = _place_companions(
                    dest,
                    platform,
                    roms_root,
                    save_location,
                    old_companions,
                    [(c, _suffix_for(c, src)) for c in companions],
                    saves_backup,
                    undo,
                    item_baks,
                    log,
                    log_callback,
                )
            except OperationCancelled:
                raise
            except Exception as e:
                e = undo.rollback_error(e, log_callback, mount_path=mount_path)
                _drop_empty_saves_dir(dest_dir, roms_root)
                failures += 1
                first_error = first_error or f"{base_name}: {redact_text(e)}"
                log(f"⚠️ Falha ao importar {base_name}: {e}")
                tracker.advance_item(
                    bytes_delta=src_size, label=base_name, failed=True
                )
                continue

            baks.extend(item_baks)
            consumed_existing.update(to_replace)
            replaced += n_replaced
            imported += 1
            saves_copied += n_saves
            bytes_copied += n + save_bytes
            rel = os.path.relpath(dest, roms_root).replace("\\", "/")
            log(f"📥 [{i}/{len(active_jobs)}] {base_name} ➔ /roms/{rel}")
            tracker.advance_item(
                bytes_delta=src_size or n, label=base_name, written=True
            )
        settle()
    except OperationCancelled:
        settle()
        if imported == 0:
            msg = "Importação cancelada. Nenhum jogo foi copiado."
        elif imported == 1:
            msg = "Importação cancelada. 1 jogo já copiado ficou no cartão."
        else:
            msg = f"Importação cancelada. {imported} jogos já copiados ficaram no cartão."
        log(f"⚠️ {msg}")
        tracker.finish(msg)
        return False, msg, result_stats(cancelled=True)
    finally:
        cleanup_expand_staging(expand_stats)
        if baks:  # erro inesperado no meio do lote
            settle()

    if imported == 0:
        msg = f"Nenhum jogo importado ({_count(failures, 'falha', 'falhas')}). {first_error}".strip()
        tracker.finish("Importação falhou")
        return False, msg, result_stats()

    archives = expand_stats.get("archives", 0)
    mb = bytes_copied / (1024 * 1024)
    msg = (
        f"{_count(imported, 'jogo importado', 'jogos importados')} ({mb:.1f} MB)"
        + (f", {_count(saves_copied, 'save', 'saves')}" if saves_copied else "")
        + (f"; {_count(replaced, 'substituído', 'substituídos')}" if replaced else "")
        + (f"; {_count(skipped, 'ignorado', 'ignorados')}" if skipped else "")
        + (f"; {_count(failures, 'falha', 'falhas')}" if failures else "")
        + (f"; {_count(archives, 'compactado', 'compactados')}" if archives else "")
        + "."
    )
    log(f"✅ {msg}")
    tracker.finish(msg)
    return True, msg, result_stats(archives=archives)


def _twilight_asset_dir(mount_path: str, kind: str) -> str:
    """kind: boxart | icons"""
    name = "boxart" if kind == "boxart" else "icons"
    return os.path.join(mount_path, "_nds", "TWiLightMenu", name)


def _boxart_path(mount_path: str, game_code: Optional[str]) -> Optional[str]:
    """Capa por TID (se existir no cartão)."""
    code = _valid_nds_tid(game_code)
    if not code:
        return None
    path = os.path.join(_twilight_asset_dir(mount_path, "boxart"), f"{code}.png")
    return path if os.path.isfile(path) else None


def _boxart_candidates(mount_path: str, rom_basename: str, game_code: Optional[str]) -> list[str]:
    """Candidatos de capa: TID.png depois {filename.ext}.png."""
    box_dir = _twilight_asset_dir(mount_path, "boxart")
    out: list[str] = []
    code = _valid_nds_tid(game_code)
    if code:
        out.append(os.path.join(box_dir, f"{code}.png"))
    if rom_basename:
        out.append(os.path.join(box_dir, f"{rom_basename}.png"))
    return out


def _resolve_boxart_file(
    mount_path: str, rom_basename: str, game_code: Optional[str]
) -> Optional[str]:
    for path in _boxart_candidates(mount_path, rom_basename, game_code):
        if os.path.isfile(path):
            return path
    return None


def _custom_icon_path(mount_path: str, rom_basename: str) -> Optional[str]:
    if not rom_basename:
        return None
    path = os.path.join(_twilight_asset_dir(mount_path, "icons"), f"{rom_basename}.png")
    return path if os.path.isfile(path) else None


def _is_png_file(path: str, max_bytes: int = MAX_ARTWORK_BYTES) -> tuple[bool, str]:
    if not isinstance(path, str) or not path.strip():
        return False, "Caminho de imagem inválido."
    if not os.path.isfile(path):
        return False, "Arquivo de imagem inexistente."
    try:
        size = os.path.getsize(path)
    except OSError as e:
        return False, f"Não foi possível ler a imagem: {e}"
    if size <= 0:
        return False, "Imagem vazia."
    if size > max_bytes:
        return False, f"Imagem grande demais (máx. {max_bytes // (1024 * 1024)} MB)."
    try:
        with open(path, "rb") as f:
            magic = f.read(8)
    except OSError as e:
        return False, f"Não foi possível ler a imagem: {e}"
    if magic != PNG_MAGIC:
        return False, "Só são aceitos arquivos PNG."
    return True, ""


def _read_image_as_png_bytes(
    path: str,
    max_bytes: int = MAX_ARTWORK_BYTES,
    *,
    kind: Optional[str] = None,
) -> tuple[Optional[bytes], str]:
    """Lê PNG/BMP e, se ``kind`` for boxart|icon, normaliza para TWiLight."""
    if not isinstance(path, str) or not path.strip():
        return None, "Caminho de imagem inválido."
    if not os.path.isfile(path):
        return None, "Arquivo de imagem inexistente."
    try:
        size = os.path.getsize(path)
    except OSError as e:
        return None, f"Não foi possível ler a imagem: {e}"
    if size <= 0:
        return None, "Imagem vazia."
    if size > max_bytes:
        return None, f"Imagem grande demais (máx. {max_bytes // (1024 * 1024)} MB)."
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        return None, f"Não foi possível ler a imagem: {e}"
    kind_n = (kind or "").strip().lower() if isinstance(kind, str) else ""
    if kind_n in ARTWORK_KINDS:
        try:
            from core.pico_bmp import image_bytes_to_twilight_png

            return image_bytes_to_twilight_png(raw, kind_n), ""
        except ValueError as e:
            return None, f"Imagem inválida: {e}"
    if raw.startswith(PNG_MAGIC):
        return raw, ""
    if raw[:2] == b"BM":
        try:
            from core.pico_bmp import image_bytes_to_preview_png

            return image_bytes_to_preview_png(raw, max_side=512), ""
        except ValueError as e:
            return None, f"BMP inválido: {e}"
    return None, "Só são aceitos arquivos PNG ou BMP (JPEG e WebP não são aceitos)."


def _png_data_url(path: Optional[str]) -> Optional[str]:
    if not path or not os.path.isfile(path):
        return None
    try:
        size = os.path.getsize(path)
        if size <= 0 or size > MAX_PREVIEW_BYTES:
            return None
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if not data.startswith(PNG_MAGIC):
        return None
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def run_info_for_platform(platform: Optional[str]) -> dict[str, Any]:
    plat = (platform or "").strip().lower()
    info = RUN_INFO_BY_PLATFORM.get(plat)
    if info:
        return {
            "title": info["title"],
            "body": info["body"],
            "requirements": list(info["requirements"]),
        }
    label = plat.upper() if plat else "desconhecida"
    return {
        "title": f"Plataforma {label}",
        "body": (
            "O TWiLight Menu++ tenta abrir este arquivo com o emulador "
            "associado à pasta/extensão, se o add-on Virtual Console estiver instalado."
        ),
        "requirements": ["TWiLight Menu++"],
    }


def _artwork_dest_path(
    mount_path: str,
    rom_basename: str,
    game_code: Optional[str],
    kind: str,
) -> Optional[str]:
    if kind == "icon":
        if not rom_basename:
            return None
        return os.path.join(_twilight_asset_dir(mount_path, "icons"), f"{rom_basename}.png")
    if kind == "boxart":
        code = _valid_nds_tid(game_code)
        if code:
            return os.path.join(_twilight_asset_dir(mount_path, "boxart"), f"{code}.png")
        if rom_basename:
            return os.path.join(
                _twilight_asset_dir(mount_path, "boxart"), f"{rom_basename}.png"
            )
    return None


def rom_details(mount_path: str, rel_path: str) -> dict[str, Any]:
    """Metadados + capa/ícone TWiLight + como roda (só leitura)."""
    if not os.path.isdir(mount_path):
        return {"success": False, "error": "Cartão inexistente."}
    if not isinstance(rel_path, str) or not rel_path.strip():
        return {"success": False, "error": "Caminho do jogo inválido."}

    roms_root = _roms_root(mount_path)
    full = _resolve_under_roms(mount_path, rel_path.replace("\\", "/").lstrip("/"))
    if not full or not os.path.isfile(full):
        return {"success": False, "error": "Jogo não encontrado em /roms/."}

    entry = _file_entry(full, roms_root)
    if not entry:
        return {"success": False, "error": "Arquivo não é uma ROM listável."}

    basename = os.path.basename(full)
    game_code = entry.get("game_code")
    box_file = _resolve_boxart_file(mount_path, basename, game_code)
    icon_file = _custom_icon_path(mount_path, basename)
    banner_icon = entry.get("icon")

    box_rel = None
    if box_file:
        try:
            box_rel = os.path.relpath(box_file, mount_path).replace("\\", "/")
        except ValueError:
            box_rel = None
    icon_rel = None
    if icon_file:
        try:
            icon_rel = os.path.relpath(icon_file, mount_path).replace("\\", "/")
        except ValueError:
            icon_rel = None

    return {
        "success": True,
        "rom": entry,
        "boxart": _png_data_url(box_file),
        "boxart_rel": box_rel,
        "custom_icon": _png_data_url(icon_file),
        "custom_icon_rel": icon_rel,
        "display_icon": _png_data_url(icon_file) or banner_icon,
        "run_info": run_info_for_platform(entry.get("platform")),
        "hints": {
            "boxart": (
                "Qualquer PNG/BMP: o app redimensiona para 128×115. "
                "Guardado em /_nds/TWiLightMenu/boxart/."
            ),
            "icon": (
                "Qualquer PNG/BMP: o app ajusta para 32×32 com ≤16 cores + transparência. "
                "Guardado em /_nds/TWiLightMenu/icons/{nome.ext}.png."
            ),
        },
    }


def set_rom_artwork(
    mount_path: str,
    rel_path: str,
    kind: str,
    source_path: str,
    log_callback=None,
) -> tuple[bool, str, dict]:
    """
    Grava PNG (ou BMP convertido) do PC em boxart/ ou icons/ do TWiLight.
    Redimensiona e ajusta (capa ~128×115; ícone 32×32 ≤16 cores).
    kind: 'boxart' | 'icon'
    """
    log = lambda msg: emit_log(log_callback, msg)
    if not isinstance(kind, str) or kind not in ARTWORK_KINDS:
        return False, "Tipo de arte inválido (boxart ou icon).", {}
    if not isinstance(rel_path, str) or not rel_path.strip():
        return False, "Caminho do jogo inválido.", {}

    full = _resolve_under_roms(mount_path, rel_path.replace("\\", "/").lstrip("/"))
    if not full or not os.path.isfile(full):
        return False, "Jogo não encontrado em /roms/.", {}

    png_bytes, img_err = _read_image_as_png_bytes(source_path, kind=kind)
    if not png_bytes:
        return False, img_err or "Imagem inválida.", {}

    basename = os.path.basename(full)
    game_code = None
    ext = os.path.splitext(basename)[1].lower()
    if ext in (".nds", ".dsi", ".ids", ".app", ".srl"):
        _t, game_code, _u, _m = get_nds_header_info(full)

    dest = _artwork_dest_path(mount_path, basename, game_code, kind)
    if not dest:
        return False, "Não foi possível determinar o destino da arte.", {}

    partial = dest + ".partial"
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(partial, "wb") as f:
            f.write(png_bytes)
            f.flush()
            os.fsync(f.fileno())
        os.replace(partial, dest)
        sync_volume(mount_path)
    except Exception as e:
        try:
            if os.path.exists(partial):
                os.remove(partial)
        except OSError:
            pass
        return False, f"Falha ao gravar arte: {e}", {}

    try:
        rel_asset = os.path.relpath(dest, mount_path).replace("\\", "/")
    except ValueError:
        rel_asset = os.path.basename(dest)

    label = "Capa atualizada" if kind == "boxart" else "Ícone atualizado"
    msg = f"{label} ➔ /{rel_asset}"
    log(f"✅ {msg}")
    return True, msg, {
        "kind": kind,
        "dest_rel": rel_asset,
        "preview": _png_data_url(dest),
    }


def _remove_empty_parents(path: str, stop_dir: str) -> None:
    """Remove pastas vazias até stop_dir (exclusive)."""
    try:
        stop = os.path.realpath(stop_dir)
        current = os.path.dirname(os.path.realpath(path))
    except OSError:
        return
    while True:
        try:
            if os.path.normcase(current) == os.path.normcase(stop):
                break
            if not current.startswith(stop):
                break
            os.rmdir(current)
            current = os.path.dirname(current)
        except OSError:
            break


def _drop_empty_saves_dir(rom_dir: str, roms_root: str) -> None:
    """Remove ``<pasta da ROM>/saves/`` se ficou vazia; /roms/saves/ sempre fica."""
    folder = os.path.join(rom_dir, SAVES_DIRNAME)
    if _norm_real(folder) == _norm_real(os.path.join(roms_root, SAVES_DIRNAME)):
        return
    try:
        os.rmdir(folder)
    except OSError:
        pass  # não existe ou ainda guarda saves


def _cleanup_ghosts_near(rom_path: str) -> int:
    """Remove .partial / AppleDouble fantasma ao lado da ROM."""
    parent = os.path.dirname(rom_path)
    base = os.path.basename(rom_path)
    removed = 0
    ghosts = [
        rom_path + ".partial",
        os.path.join(parent, "._" + base),
        os.path.join(parent, ".DS_Store"),
    ]
    for g in ghosts:
        if os.path.isfile(g):
            try:
                os.remove(g)
                removed += 1
            except OSError:
                pass
    return removed


def delete_roms(
    mount_path: str,
    rel_paths: list,
    save_mode: str = "delete",
    backup_dir: str = "",
    remove_boxart: bool = True,
    log_callback=None,
) -> tuple[bool, str, dict]:
    """
    Remove ROMs de /roms/ e trata saves conforme save_mode:
    - delete: apaga saves/sidecars
    - backup: copia saves para backup_dir (ou pasta padrão) e apaga no SD
    - keep: move saves para /roms/saves/
    """
    log = lambda msg: emit_log(log_callback, msg)
    mode = normalize_save_mode(save_mode)
    if mode is None:
        return False, f"Modo de save inválido: {save_mode!r}.", {}

    if not isinstance(rel_paths, (list, tuple)) or not rel_paths:
        return False, "Nenhum jogo selecionado.", {}

    roms_root = _roms_root(mount_path)
    if not os.path.isdir(roms_root):
        return False, "Pasta /roms/ inexistente.", {}

    host_backup = ""
    if mode == "backup":
        if isinstance(backup_dir, str) and backup_dir.strip():
            host_backup = backup_dir.strip()
        else:
            host_backup = default_saves_backup_dir()
        try:
            os.makedirs(host_backup, exist_ok=True)
        except OSError as e:
            return False, f"Não foi possível criar pasta de backup: {e}", {}
        log(f"Backup de saves em: {redact_path(host_backup)}")

    keep_dir = os.path.join(roms_root, "saves")
    deleted = 0
    saves_deleted = 0
    saves_backed = 0
    saves_kept = 0
    ghosts = 0
    boxarts = 0
    failures = 0
    remaining = {_norm_real(path): path for path in _rom_files(roms_root)}
    by_code: Optional[dict[str, list[str]]] = None

    def code_still_used(code: str) -> bool:
        """True se outra ROM do cartão usa a mesma capa (original + tradução)."""
        nonlocal by_code
        if by_code is None:
            by_code = {}
            for path in remaining.values():
                if os.path.splitext(path)[1].lower() in _HEADER_EXTS:
                    tid = _valid_nds_tid(get_nds_header_info(path)[1])
                    if tid:
                        by_code.setdefault(tid, []).append(path)
        return any(os.path.isfile(path) for path in by_code.get(code, ()))

    log(f"=== Remover {_count(len(rel_paths), 'item', 'itens')} (saves={mode}) ===")

    for rel in rel_paths:
        if not isinstance(rel, str):
            failures += 1
            continue
        rom_path = _resolve_under_roms(mount_path, rel)
        if not rom_path or not os.path.isfile(rom_path):
            log(f"⚠️ Não encontrado: {rel}")
            failures += 1
            continue

        ext = os.path.splitext(rom_path)[1].lower()
        if is_save_ext(ext) or is_companion_ext(ext):
            log(f"⚠️ Ignorado (é um save/sidecar, não ROM): {rel}")
            failures += 1
            continue

        game_code = None
        if ext in (".nds", ".dsi", ".ids", ".app", ".srl"):
            _t, game_code, _u, _m = get_nds_header_info(rom_path)

        sidecars = _find_sidecars(rom_path, roms_root, all_roms=list(remaining.values()))
        stem = os.path.splitext(os.path.basename(rom_path))[0]

        # Tratar saves primeiro
        for sc in sidecars:
            sc_path = _resolve_under_roms(mount_path, sc["rel_path"])
            if not sc_path or not os.path.isfile(sc_path):
                continue
            if sc.get("shared"):
                log(
                    f"⚠️ {sc['name']} também serve a outro jogo de mesmo nome e ficou "
                    "onde estava."
                )
                continue
            is_save = bool(sc.get("is_save"))
            try:
                if mode == "keep" and is_save:
                    os.makedirs(keep_dir, exist_ok=True)
                    dest = os.path.join(keep_dir, os.path.basename(sc_path))
                    if not _same_file(sc_path, dest):
                        dest = _unique_path(dest)
                        shutil.move(sc_path, dest)
                    saves_kept += 1
                    log(f"💾 Save mantido ➔ /roms/saves/{os.path.basename(dest)}")
                elif mode == "backup" and is_save:
                    dest_dir = os.path.join(host_backup, stem)
                    os.makedirs(dest_dir, exist_ok=True)
                    dest = _unique_path(os.path.join(dest_dir, os.path.basename(sc_path)))
                    copy_fast(sc_path, dest)
                    os.remove(sc_path)
                    saves_backed += 1
                    log(f"💾 Save backup ➔ {redact_path(dest)}")
                else:
                    # delete mode, ou sidecar não-save em qualquer modo
                    os.remove(sc_path)
                    if is_save:
                        saves_deleted += 1
                    log(f"🗑️ Removido sidecar: {sc['rel_path']}")
            except Exception as e:
                failures += 1
                log(f"⚠️ Falha no sidecar {sc.get('name')}: {e}")

        ghosts += _cleanup_ghosts_near(rom_path)

        try:
            rom_key = _norm_real(rom_path)
            os.remove(rom_path)
            remaining.pop(rom_key, None)
            deleted += 1
            log(f"🗑️ Removido: /roms/{rel}")
        except Exception as e:
            failures += 1
            log(f"⚠️ Falha ao apagar {rel}: {e}")
            continue

        if remove_boxart:
            ba = _boxart_path(mount_path, game_code)
            if ba and code_still_used(_valid_nds_tid(game_code) or ""):
                log(f"🖼️ Capa {os.path.basename(ba)} mantida: outro jogo no cartão a usa.")
            elif ba:
                try:
                    os.remove(ba)
                    boxarts += 1
                except OSError:
                    pass

        _drop_empty_saves_dir(os.path.dirname(rom_path), roms_root)
        _remove_empty_parents(rom_path, roms_root)

    # Limpar .partial órfãos sob /roms/
    for root, _dirs, files in os.walk(roms_root):
        for name in files:
            if name.endswith(".partial") or name.startswith("._"):
                try:
                    os.remove(os.path.join(root, name))
                    ghosts += 1
                except OSError:
                    pass

    try:
        sync_volume(mount_path)
    except Exception:
        pass

    parts = [_count(deleted, "jogo removido", "jogos removidos")]
    if saves_deleted:
        parts.append(_count(saves_deleted, "save apagado", "saves apagados"))
    if saves_backed:
        parts.append(
            _count(saves_backed, "save copiado", "saves copiados") + " para o computador"
        )
    if saves_kept:
        parts.append(_count(saves_kept, "save", "saves") + " em /roms/saves/")
    if boxarts:
        parts.append(_count(boxarts, "capa removida", "capas removidas"))
    if ghosts:
        parts.append(
            _count(ghosts, "arquivo residual limpo", "arquivos residuais limpos")
        )
    if failures:
        parts.append(_count(failures, "falha", "falhas"))
    msg = "; ".join(parts) + "."
    log(f"✅ {msg}")
    ok = deleted > 0 or (not rel_paths)
    if deleted:
        invalidate_rom_dup_index(mount_path)
    if deleted == 0 and failures:
        return False, msg, {"deleted": 0, "failures": failures}
    return True, msg, {
        "deleted": deleted,
        "saves_deleted": saves_deleted,
        "saves_backed": saves_backed,
        "saves_kept": saves_kept,
        "boxarts": boxarts,
        "ghosts": ghosts,
        "failures": failures,
        "backup_dir": redact_path(host_backup) if host_backup else "",
    }
