"""Metadados da tela Sobre e parsing da última entrada do CHANGELOG."""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Tuple

from core import __version__

REPO_URL = "https://github.com/GoobinEXE/Route1"
RELEASES_URL = f"{REPO_URL}/releases"
GUIDE_URL = "https://dsi.cfw.guide/"
GUIDE_3DS_URL = "https://3ds.hacks.guide/"
# Página do guia do 3DS: um só segmento, sem query (ex. "installing-boot9strap-(ntrboot)").
_GUIDE_3DS_SLUG_RE = re.compile(
    r"^[A-Za-z0-9()\-]+(?:\.html)?(?:#[A-Za-z0-9_\-]+)?$"
)
DSPICO_HYBRID_RELEASES_URL = "https://github.com/coderkei/dspico-hybrid-fw/releases"
LICENSE_URL = "https://www.gnu.org/licenses/gpl-3.0.html"
GAMEBREW_WIKI_PREFIX = "https://www.gamebrew.org/wiki/"
_GAMEBREW_SLUG_RE = re.compile(r"^[A-Za-z0-9_()%.\-]+$")
_GITHUB_REPO_RE = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/?$"
)
_GITHUB_RELEASE_TAG_RE = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)"
    r"/releases/tag/([A-Za-z0-9_.\-]+)$"
)

# URLs exatas que a UI pode abrir no browser do sistema (allowlist).
EXTERNAL_URL_ALLOWLIST = frozenset(
    {
        REPO_URL,
        RELEASES_URL,
        GUIDE_URL,
        LICENSE_URL,
        f"{REPO_URL}/blob/main/CHANGELOG.md",
        f"{REPO_URL}/blob/main/LICENSE",
        "https://www.gamebrew.org/wiki/List_of_DS_homebrew_applications",
        # DSPico — repositórios oficiais LNH-team + manual de referência
        "https://github.com/LNH-team/pico-launcher",
        "https://github.com/LNH-team/pico-loader",
        "https://github.com/LNH-team/dspico-firmware",
        "https://github.com/LNH-team/dspico-hardware",
        "https://github.com/LNH-team/dspico",
        "https://github.com/LNH-team/dspico/blob/develop/GUIDE.md",
        "https://github.com/LNH-team/pico-launcher/blob/develop/docs/Usage.md",
        # Manual de referência ChiScart (espelha DSPICO_USER_MANUAL_URL)
        "https://www.chiscart.com/manuals/DS_Pico_user_manual_87a632eec6.pdf",
        "https://github.com/LNH-team/pico-launcher/releases",
        "https://github.com/LNH-team/pico-loader/releases",
        "https://github.com/LNH-team/dspico-firmware/releases",
        "https://github.com/LNH-team/dspico-usb-examples/releases",
        # Créditos RouteDex / variante Enhanced (rasalopa)
        "https://github.com/rasalopa/picodex",
        "https://github.com/rasalopa/picodex/blob/main/LICENSE",
        "https://github.com/rasalopa/picodex/releases",
        "https://github.com/rasalopa/pico-loader/releases",
        "https://github.com/rasalopa/pico-loader/issues",
        "https://github.com/rasalopa/pico-launcher-enhanced",
        "https://github.com/rasalopa/pico-launcher-enhanced/releases",
        "https://github.com/rasalopa/pico-launcher-enhanced/issues",
        "https://github.com/rasalopa/pico-launcher-enhanced/blob/enhanced/docs/Enhanced.md",
        # Área 3DS: guia, firmware híbrido (o usuário baixa) e créditos
        GUIDE_3DS_URL,
        DSPICO_HYBRID_RELEASES_URL,
        "https://github.com/hacks-guide/Guide_3DS",
        "https://github.com/LumaTeam/Luma3DS",
        "https://github.com/d0k3/GodMode9",
        "https://github.com/SciresM/boot9strap",
        "https://github.com/d0k3/SafeB9SInstaller",
        "https://github.com/TuxSH/universal-otherapp",
        "https://github.com/nedwill/soundhax",
        "https://github.com/zoogie/super-skaterhax",
        "https://github.com/MrNbaYoh/safecerthax",
        "https://github.com/MrNbaYoh/3ds-ssloth",
        "https://github.com/hacks-guide/finalize",
    }
)


def _pinned_github_repos() -> frozenset:
    """Repositórios GitHub pinados em PIN_META (import lazy)."""
    from core.cache import PIN_META

    repos = set()
    for meta in PIN_META.values():
        repo = meta.get("repo") if isinstance(meta, dict) else None
        if isinstance(repo, str) and repo.strip() and "/" in repo:
            repos.add(repo.strip().strip("/"))
    return frozenset(repos)


def _pinned_github_release_pages() -> frozenset:
    from core.cache import PIN_META

    pages = set()
    for meta in PIN_META.values():
        if not isinstance(meta, dict):
            continue
        repo = meta.get("repo")
        tag = meta.get("tag")
        if not isinstance(repo, str) or not isinstance(tag, str):
            continue
        repo = repo.strip().strip("/")
        tag = tag.strip()
        if repo and tag and "/" in repo and "/" not in tag and ".." not in repo:
            pages.add(f"https://github.com/{repo}/releases/tag/{tag}")
    return frozenset(pages)


def _is_active_release_page(url: str) -> bool:
    """Página da versão em uso (a que o catálogo aponta), só para repositórios do registro."""
    from core.cache import PIN_META
    from core.latest import SPECS, current_version

    for key in SPECS:
        repo = (PIN_META.get(key) or {}).get("repo")
        if not isinstance(repo, str) or "/" not in repo:
            continue
        try:
            tag = current_version(key).get("tag")
        except Exception:  # estado local ilegível: essa chave fica de fora (falha fechada)
            continue
        if isinstance(tag, str) and tag and url == f"https://github.com/{repo}/releases/tag/{tag}":
            return True
    return False


def is_allowed_external_url(url: str) -> bool:
    """Allowlist exata + GameBrew wiki + guia do 3DS + repos/releases GitHub pinados."""
    if not isinstance(url, str):
        return False
    cleaned = url.strip()
    if cleaned in EXTERNAL_URL_ALLOWLIST:
        return True
    if cleaned.startswith(GAMEBREW_WIKI_PREFIX):
        slug = cleaned[len(GAMEBREW_WIKI_PREFIX) :]
        if not slug or "/" in slug or "\\" in slug or ".." in slug:
            return False
        return bool(_GAMEBREW_SLUG_RE.fullmatch(slug))
    if cleaned.startswith(GUIDE_3DS_URL):
        return bool(_GUIDE_3DS_SLUG_RE.fullmatch(cleaned[len(GUIDE_3DS_URL) :]))

    repo_m = _GITHUB_REPO_RE.fullmatch(cleaned.rstrip("/"))
    if repo_m:
        repo = f"{repo_m.group(1)}/{repo_m.group(2)}"
        if repo in _pinned_github_repos():
            return True
        # Org LNH-team (DSPico) — só repos oficiais conhecidos
        if repo_m.group(1) == "LNH-team" and repo_m.group(2) in {
            "pico-launcher",
            "pico-loader",
            "dspico-firmware",
            "dspico-hardware",
            "dspico",
            "dspico-bootloader",
            "dspico-dldi",
        }:
            return True

    if _GITHUB_RELEASE_TAG_RE.fullmatch(cleaned):
        if cleaned in _pinned_github_release_pages():
            return True
        # Versão mais recente já validada (o catálogo aponta para ela)
        if _is_active_release_page(cleaned):
            return True
        # Releases LNH pinadas / oficiais DSPico
        tag_m = _GITHUB_RELEASE_TAG_RE.fullmatch(cleaned)
        if tag_m and tag_m.group(1) == "LNH-team":
            return True

    # Paths blob/tree em repos LNH-team (GUIDE, Usage, etc.)
    if cleaned.startswith("https://github.com/LNH-team/"):
        rest = cleaned[len("https://github.com/LNH-team/") :]
        if ".." in rest or "\\" in rest:
            return False
        parts = rest.split("/")
        if parts and parts[0] in {
            "pico-launcher",
            "pico-loader",
            "dspico-firmware",
            "dspico-hardware",
            "dspico",
            "dspico-bootloader",
            "dspico-dldi",
        }:
            return True

    return False

_HEADING_RE = re.compile(
    r"^##\s+\[([^\]]+)\](?:\s*[—–-]\s*(\d{4}-\d{2}-\d{2}))?\s*$"
)
_BULLET_RE = re.compile(r"^[-*]\s+(.+)$")
_SECTION_RE = re.compile(r"^###\s+(.+)$")

# Secções só para maintainers — não entram na aba Sobre.
_INTERNAL_SECTIONS = frozenset(
    {
        "desenvolvimento",
        "interno",
        "técnico",
        "tecnico",
        "build",
        "ci",
        "documentação",
        "documentacao",
        "docs",
        "repositório",
        "repositorio",
    }
)

# Itens de docs/git que, se forem parar a uma seção de usuário por engano, são omitidos na UI.
_REPO_DOCS_ONLY_RE = re.compile(
    r"(?i)("
    r"\breadme\b|"
    r"\bchangelog\b|"
    r"\bagents\.md\b|"
    r"\bsecurity\.md\b|"
    r"\blicense\b|"
    r"aviso legal no (readme|guia)|"
    r"liga[cç][oõ]es? do (readme|guia|reposit)|"
    r"links? do (readme|guia|reposit|inno)|"
    r"reposit[oó]rio renomeado|"
    r"documenta[cç][aã]o (do )?(repo|git|projeto)|"
    r"apenas (no|para o) (git|reposit)|"
    r"pull request|\bprs?\b"
    r")"
)

# Títulos mostrados a usuários leigos / medianos.
_USER_SECTION_TITLES = {
    "adicionado": "Novidades",
    "alterado": "Melhorias",
    "corrigido": "Correções",
    "segurança": "Segurança",
    "seguranca": "Segurança",
    "removido": "Removido",
    "descontinuado": "Avisos",
    "geral": "Geral",
}


def _changelog_path(base_dir: str) -> str:
    return os.path.join(base_dir, "CHANGELOG.md")


def _is_internal_section(title: str) -> bool:
    key = (title or "").strip().lower()
    return key in _INTERNAL_SECTIONS


def _is_repo_docs_only(item: str) -> bool:
    """True para mudanças só de docs/git — não interessam no patch note do app."""
    return bool(_REPO_DOCS_ONLY_RE.search(item or ""))


def _user_section_title(title: str) -> str:
    key = (title or "").strip().lower()
    return _USER_SECTION_TITLES.get(key, (title or "").strip() or "Geral")


def _plain_user_text(text: str) -> str:
    """Remove markdown leve (**negrito**, `código`) das notas para a UI."""
    s = (text or "").strip()
    if not s:
        return ""
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    return s


def parse_latest_changelog(text: str) -> Optional[Dict[str, Any]]:
    """Extrai a primeira versão publicada (ignora Unreleased).

    Secções internas (ex. Desenvolvimento) são omitidas — a UI Sobre
    só mostra notas em linguagem de usuário.
    """
    if not text or not isinstance(text, str):
        return None

    lines = text.splitlines()
    i = 0
    while i < len(lines):
        m = _HEADING_RE.match(lines[i].strip())
        if not m:
            i += 1
            continue
        version = m.group(1).strip()
        date = (m.group(2) or "").strip() or None
        if version.lower() == "unreleased":
            i += 1
            continue

        i += 1
        body: List[str] = []
        while i < len(lines) and not lines[i].startswith("## "):
            body.append(lines[i])
            i += 1

        summary = ""
        sections: List[Dict[str, Any]] = []
        current: Optional[Dict[str, Any]] = None
        skip_section = False
        for raw in body:
            s = raw.strip()
            if not s or s.startswith(">"):
                continue
            sec = _SECTION_RE.match(s)
            if sec:
                raw_title = sec.group(1).strip()
                skip_section = _is_internal_section(raw_title)
                if skip_section:
                    current = None
                    continue
                current = {
                    "title": _user_section_title(raw_title),
                    "items": [],
                }
                sections.append(current)
                continue
            if skip_section:
                continue
            bullet = _BULLET_RE.match(s)
            if bullet:
                item = _plain_user_text(bullet.group(1))
                if not item or _is_repo_docs_only(item):
                    continue
                if current is not None:
                    current["items"].append(item)
                else:
                    if not summary:
                        summary = item
                    else:
                        if not sections or sections[0].get("title") != "Geral":
                            sections.insert(0, {"title": "Geral", "items": []})
                        sections[0]["items"].append(item)
                continue
            if not summary and not s.startswith("#"):
                plain = _plain_user_text(s)
                if plain and not _is_repo_docs_only(plain):
                    summary = plain

        sections = [s for s in sections if s.get("items")]
        return {
            "version": version,
            "date": date,
            "summary": summary,
            "sections": sections,
        }
    return None


def load_latest_changelog(base_dir: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    path = _changelog_path(base_dir)
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        return None, str(e)
    return parse_latest_changelog(text), None


def build_about_payload(base_dir: str) -> Dict[str, Any]:
    latest, err = load_latest_changelog(base_dir)
    return {
        "success": True,
        "app_name": "Route 1 Studio",
        "formerly": "Route Pico · Route 1 Kit",
        "version": __version__,
        "license": "GPL-3.0",
        "repo_url": REPO_URL,
        "releases_url": RELEASES_URL,
        "guide_url": GUIDE_URL,
        "guide_3ds_url": GUIDE_3DS_URL,
        "license_url": LICENSE_URL,
        "studio": {
            "name": "Dark Room",
            "role": "Estúdio",
            "blurb": (
                "Estúdio por trás do Route 1 Studio — builds oficiais e identidade "
                "do publisher no Windows."
            ),
        },
        "creator": {
            "name": "GoobinEXE",
            "role": "Criador e maintainer",
            "blurb": (
                "Projeto pessoal open source para tornar a preparação do cartucho "
                "DSPico, EmuNAND/SDNAND e cartão do DSi mais rápida e segura, com "
                "fluxos guiados e validação estrita de volumes."
            ),
            "url": REPO_URL,
        },
        "project": {
            "tagline": "Prepare e gerencie cartões SD e microSD para DSPico, Emunand, DSi e 3DS",
            "blurb": (
                "App desktop (macOS, Windows e Linux) que reúne em fluxos separados e "
                "diretos o cartucho DSPico (pacote oficial LNH, biblioteca RouteDex, "
                "capas, launcher e emuladores), Emunand & SDNAND (DSiWare e hiyaCFW), "
                "Softmod DSi / TWiLight Menu++, desbloqueio do Nintendo 3DS, "
                "flashcards R4 e manutenção."
            ),
            "goals": [
                "Guiar iniciantes passo a passo no modo Começar aqui (foco DSPico)",
                "Separar claramente DSPico, Emunand/SDNAND, DSi/TWiLight, 3DS, R4 e Manutenção",
                "Unificar biblioteca, capas, estatísticas e gerenciamento em um só fluxo",
                "Validar volumes removíveis e conferir cada download por SHA-256",
                "Reduzir erros comuns (slot errado, pit Facebook, format destrutivo)",
            ],
        },
        "warnings": [
            {
                "title": "Unlaunch / brick",
                "text": "O app só prepara o SD. O Unlaunch, no console, grava na NAND — risco pequeno de brick.",
            },
            {
                "title": "Backup da NAND",
                "text": "Não pule o nand.bin. Salve a pasta DT… no computador antes de instalar o Unlaunch ou o hiyaCFW.",
            },
            {
                "title": "hiyaCFW",
                "text": "A SDNAND usa o seu dump; o app não grava na SysNAND. Configure Unlaunch (NO BUTTON → hiyaCFW) e não faça system update.",
            },
            {
                "title": "Formatação",
                "text": "FAT32 apaga tudo no volume selecionado. Confirme sempre a unidade certa.",
            },
            {
                "title": "Console e slot",
                "text": (
                    "Softmod DSi (DSi e DSi XL) = SD lateral; desbloqueio do 3DS "
                    "(família 3DS e 2DS) = cartão SD do console; flashcard e DSPico = "
                    "microSD do cartucho Slot-1."
                ),
            },
            {
                "title": "Nintendo 3DS",
                "text": (
                    "O app só prepara o cartão SD. A instalação do boot9strap acontece no "
                    "console e grava na NAND: siga o 3ds.hacks.guide e guarde os backups. "
                    "Este fluxo ainda não foi testado em hardware real."
                ),
            },
            {
                "title": "Firmware híbrido do DSPico",
                "text": (
                    "É feito por terceiros, sem vínculo com o LNH team. Você baixa o UF2 e "
                    "o app só grava os arquivos que reconhece pelo SHA-256."
                ),
            },
        ],
        "legal": [
            "Software “como está” (AS IS), sem garantias. Você assume a responsabilidade pelo uso.",
            "Não afiliado à Nintendo. Marcas pertencem aos respetivos donos.",
            "Código do app: GPL-3.0. Binários baixados mantêm licenças dos projetos originais.",
            "O app não fornece ROMs; só organiza arquivos que você coloca no cartão.",
        ],
        "credits": [
            {
                "name": "PicoDex",
                "author": "rasalopa",
                "license": "MIT",
                "url": "https://github.com/rasalopa/picodex",
                "text": "A biblioteca integrada (RouteDex) é um port nativo das regras do PicoDex (gamedata.json, capas, banners de pasta, saúde do cartão, capturas, versão do loader).",
            },
            {
                "name": "Pico Launcher Enhanced / Pico Loader Enhanced",
                "author": "rasalopa",
                "license": "Zlib",
                "url": "https://github.com/rasalopa/pico-launcher-enhanced",
                "text": "Variantes opcionais e não oficiais, recomendadas no painel de atualizações. Fórmula dos fundos noturnos vinda de tools/make_night_bg.py.",
            },
            {
                "name": "Pico Launcher, Pico Loader e DSPico",
                "author": "LNH team",
                "license": "Zlib",
                "url": "https://github.com/LNH-team/dspico",
                "text": "Pacote oficial instalado por padrão.",
            },
            {
                "name": "xdelta3",
                "author": "Joshua MacDonald",
                "license": "Apache-2.0",
                "url": "https://github.com/jmacd/xdelta",
                "text": "Aplica os patches xdelta3 escolhidos pelo usuário.",
            },
            {
                "name": "3ds.hacks.guide",
                "author": "Nintendo Homebrew / hacks-guide",
                "license": "MIT",
                "url": "https://github.com/hacks-guide/Guide_3DS",
                "text": "Guia seguido pela área 3DS: escolha do método, arquivos no cartão e passos no console.",
            },
            {
                "name": "Luma3DS",
                "author": "LumaTeam",
                "license": "GPL-3.0",
                "url": "https://github.com/LumaTeam/Luma3DS",
                "text": "Custom firmware copiado para o cartão do 3DS.",
            },
            {
                "name": "GodMode9",
                "author": "d0k3",
                "license": "GPL-3.0",
                "url": "https://github.com/d0k3/GodMode9",
                "text": "Gerenciador de arquivos e backups do 3DS, copiado para o cartão.",
            },
            {
                "name": "boot9strap",
                "author": "SciresM",
                "license": "GPL-3.0",
                "url": "https://github.com/SciresM/boot9strap",
                "text": "Execução de código na inicialização do console.",
            },
            {
                "name": "SafeB9SInstaller",
                "author": "d0k3",
                "license": "GPL-3.0",
                "url": "https://github.com/d0k3/SafeB9SInstaller",
                "text": "Instalador do boot9strap, executado no console.",
            },
            {
                "name": "universal-otherapp",
                "author": "TuxSH",
                "license": "MIT",
                "url": "https://github.com/TuxSH/universal-otherapp",
                "text": "Payload usado pelos métodos Soundhax e SSLoth.",
            },
            {
                "name": "Soundhax",
                "author": "nedwill",
                "license": "sem licença declarada",
                "url": "https://github.com/nedwill/soundhax",
                "text": "Método pelo aplicativo Som do Nintendo 3DS.",
            },
            {
                "name": "super-skaterhax",
                "author": "zoogie",
                "license": "GPL-3.0",
                "url": "https://github.com/zoogie/super-skaterhax",
                "text": "Método pelo navegador do New Nintendo 3DS.",
            },
            {
                "name": "SSLoth",
                "author": "MrNbaYoh",
                "license": "sem licença declarada",
                "url": "https://github.com/MrNbaYoh/3ds-ssloth",
                "text": "Falha de verificação de certificados usada pelo método do navegador.",
            },
            {
                "name": "safecerthax",
                "author": "MrNbaYoh",
                "license": "MIT",
                "url": "https://github.com/MrNbaYoh/safecerthax",
                "text": "Método pelo SAFE_FIRM do Old Nintendo 3DS.",
            },
            {
                "name": "finalize",
                "author": "hacks-guide",
                "license": "sem licença declarada",
                "url": "https://github.com/hacks-guide/finalize",
                "text": "Scripts da finalização, executados no GodMode9 do console.",
            },
            {
                "name": "dspico-hybrid-fw",
                "author": "coderkei",
                "license": "sem licença declarada",
                "url": DSPICO_HYBRID_RELEASES_URL,
                "text": "Firmware híbrido não oficial do DSPico. O usuário baixa o arquivo; o app não o distribui.",
            },
        ],
        "latest_release": latest,
        "changelog_error": err,
    }
