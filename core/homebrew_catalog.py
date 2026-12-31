"""Catálogo de homebrew DS/DSi instalável (releases oficiais dos autores).

Curadoria baseada na lista GameBrew de apps, limitada a artefatos
``.nds``/``.dsi`` com URL HTTPS estável. A versão segue ``core.latest``, com o
SHA-256 fixo de ``core.cache_pins`` como reserva.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.cache import FILENAMES, PIN_META, PINNED_SHA256, current_version, urls_for
from core.homebrew_install import notes_for

GAMEBREW_WIKI_PREFIX = "https://www.gamebrew.org/wiki/"
GITHUB_PREFIX = "https://github.com/"


def _github_repo_url(install_key: str) -> Optional[str]:
    meta = PIN_META.get(install_key) or {}
    repo = meta.get("repo")
    if not isinstance(repo, str):
        return None
    repo = repo.strip().strip("/")
    if not repo or "/" not in repo or ".." in repo:
        return None
    return f"{GITHUB_PREFIX}{repo}"


def _github_release_page(install_key: str, tag: Optional[str]) -> Optional[str]:
    meta = PIN_META.get(install_key) or {}
    repo = meta.get("repo")
    if not isinstance(repo, str) or not isinstance(tag, str):
        return None
    repo = repo.strip().strip("/")
    tag = tag.strip()
    if not repo or "/" not in repo or not tag or ".." in repo or "/" in tag:
        return None
    return f"{GITHUB_PREFIX}{repo}/releases/tag/{tag}"


def _label_for_download_url(url: str) -> str:
    low = url.lower()
    if "github.com" in low and "/releases/" in low:
        return "GitHub Release"
    if "dsi.cfw.guide" in low:
        return "dsi.cfw.guide"
    return "Download"


def _download_sources(install_key: str, tag: Optional[str]) -> List[Dict[str, str]]:
    """Todas as URLs de download da versão em uso (sempre lista)."""
    release_page = _github_release_page(install_key, tag) or ""
    pin_tag = (PIN_META.get(install_key) or {}).get("tag")
    sources: List[Dict[str, str]] = []
    for url in urls_for(install_key):
        if tag and pin_tag:
            url = url.replace(f"/releases/download/{pin_tag}/", f"/releases/download/{tag}/")
        entry: Dict[str, str] = {
            "url": url,
            "label": _label_for_download_url(url),
        }
        if release_page and "github.com" in url.lower():
            entry["open_url"] = release_page
        sources.append(entry)
    return sources

# Categorias alinhadas à lista GameBrew (subset útil no DSi).
CATEGORIES: Dict[str, str] = {
    "media": "Reprodutores",
    "system": "Sistema",
    "files": "Arquivos",
    "saves": "Saves",
    "utilities": "Utilitários",
}

# Cada entrada: install_key deve existir em PINNED_SHA256 / FILENAMES.
_APPS: List[Dict[str, Any]] = [
    {
        "id": "godmode9i",
        "title": "GodMode9i",
        "description": "Explorador de arquivos com dump de cartuchos e acesso à NAND.",
        "category": "files",
        "author": "DS-Homebrew",
        "gamebrew_slug": "GodMode9i",
        "install_key": "godmode9i",
        "warn_nand": False,
    },
    {
        "id": "ntm",
        "title": "NAND Title Manager",
        "description": "Instala e gere títulos na SysNAND / SDNAND (hiyaCFW).",
        "category": "system",
        "author": "Epicpkmn11 (Pk11)",
        "gamebrew_slug": "NAND_Title_Manager",
        "install_key": "ntm",
        "warn_nand": True,
    },
    {
        "id": "cart_flasher",
        "title": "Cart-Flasher",
        "description": "Backup e restauro de imagens flash de flashcarts Slot-1.",
        "category": "system",
        "author": "Tasken (Nimbo)",
        "gamebrew_slug": "Cart-Flasher_DS",
        "install_key": "cart_flasher",
        "warn_nand": False,
    },
    {
        "id": "dsfetch",
        "title": "DSFetch",
        "description": "Informação do sistema no estilo fastfetch.",
        "category": "system",
        "author": "xPsycho999",
        "gamebrew_slug": "DSFetch",
        "install_key": "dsfetch",
        "warn_nand": False,
    },
    {
        "id": "rocket_video",
        "title": "Rocket Video Player",
        "description": "Reprodutor de vídeo (.rvid) para DS e DSi.",
        "category": "media",
        "author": "RocketRobz",
        "gamebrew_slug": "Rocket_Video_Player",
        "install_key": "rocket_video",
        "warn_nand": False,
    },
    {
        "id": "fastvideo_ds",
        "title": "FastVideoDSPlayer 2",
        "description": "Fork atualizado do FastVideoDS Player (.fv).",
        "category": "media",
        "author": "Mathos42",
        "gamebrew_slug": "FastVideoDSPlayer_2",
        "install_key": "fastvideo_ds",
        "warn_nand": False,
    },
    {
        "id": "ftpd",
        "title": "ftpd",
        "description": "Servidor FTP Wi‑Fi para transferir arquivos com o PC.",
        "category": "utilities",
        "author": "mtheall",
        "gamebrew_slug": "Ftpd_NDS",
        "install_key": "ftpd",
        "warn_nand": False,
    },
    {
        "id": "kekatsu",
        "title": "Kekatsu DS",
        "description": "Ferramenta de download de conteúdo no próprio console.",
        "category": "utilities",
        "author": "cavv-dev",
        "gamebrew_slug": "Kekatsu_DS",
        "install_key": "kekatsu",
        "warn_nand": False,
    },
    {
        "id": "dsidl",
        "title": "Dsidl",
        "description": "Baixa arquivos para o DSi via código QR.",
        "category": "utilities",
        "author": "Epicpkmn11",
        "gamebrew_slug": "Dsidl",
        "install_key": "dsidl",
        "warn_nand": False,
    },
    {
        "id": "ds_micpassthrough",
        "title": "ds-micpassthrough",
        "description": "Encaminha o microfone do DS/DSi para o PC.",
        "category": "utilities",
        "author": "korbosoft",
        "gamebrew_slug": "Ds-micpassthrough",
        "install_key": "ds_micpassthrough",
        "warn_nand": False,
    },
    {
        "id": "ndsi_savedumper",
        "title": "NDSi SaveDumper",
        "description": "Extrai e injeta saves de cartuchos originais no DSi.",
        "category": "saves",
        "author": "edo9300",
        "gamebrew_slug": "NDSi_SaveDumper",
        "install_key": "ndsi_savedumper",
        "warn_nand": False,
    },
    {
        "id": "pkmn_chest",
        "title": "pkmn-chest",
        "description": "Banco Pokémon para jogos das gerações 3 a 5.",
        "category": "saves",
        "author": "Universal-Team / Pk11",
        "gamebrew_slug": "Pkmn-chest",
        "install_key": "pkmn_chest",
        "warn_nand": False,
    },
]


def _normalize(entry: Dict[str, Any]) -> Dict[str, Any]:
    key = entry["install_key"]
    dest = FILENAMES.get(key) or f"{entry['id']}.nds"
    slug = entry["gamebrew_slug"]
    github_url = _github_repo_url(key)
    tag = current_version(key)["tag"]
    return {
        "id": entry["id"],
        "title": entry["title"],
        "description": entry["description"],
        "category": entry["category"],
        "category_label": CATEGORIES.get(entry["category"], entry["category"]),
        "author": entry["author"],
        "version": (tag or "").removeprefix("v"),
        "gamebrew_slug": slug,
        "gamebrew_url": f"{GAMEBREW_WIKI_PREFIX}{slug}",
        "github_url": github_url,
        "download_sources": _download_sources(key, tag),
        "install_key": key,
        "dest_filename": dest,
        "warn_nand": bool(entry.get("warn_nand")),
        "installable": (
            key in PINNED_SHA256 and key in FILENAMES and bool(urls_for(key))
        ),
        "setup_notes": notes_for(entry["id"]),
    }


def list_apps() -> List[Dict[str, Any]]:
    """Lista completa do catálogo (só leitura)."""
    return [_normalize(e) for e in _APPS]


def title_for(install_key: str) -> Optional[str]:
    """Nome do app que usa esta chave de download."""
    return next((e["title"] for e in _APPS if e["install_key"] == install_key), None)


def get_app(app_id: str) -> Optional[Dict[str, Any]]:
    if not isinstance(app_id, str) or not app_id.strip():
        return None
    want = app_id.strip().lower()
    for entry in _APPS:
        if entry["id"] == want:
            return _normalize(entry)
    return None


def build_catalog_payload() -> Dict[str, Any]:
    apps = list_apps()
    cats = [
        {"id": cid, "label": label}
        for cid, label in CATEGORIES.items()
        if any(a["category"] == cid for a in apps)
    ]
    return {
        "success": True,
        "apps": apps,
        "categories": cats,
        "attribution": (
            "Seleção baseada na lista de apps da GameBrew; "
            "downloads das releases oficiais no GitHub, conferidos por SHA-256. "
            "Cada app lista todas as fontes de download disponíveis."
        ),
    }


def installable_stems() -> frozenset:
    """Stems de arquivo (sem extensão) para classificação em rom_cleaner."""
    stems = set()
    for app in _APPS:
        name = FILENAMES.get(app["install_key"]) or ""
        stem = name.rsplit(".", 1)[0].lower() if name else ""
        if stem:
            stems.add(stem)
        stems.add(str(app["id"]).lower().replace("_", "-"))
        stems.add(str(app["id"]).lower().replace("_", ""))
    return frozenset(stems)
