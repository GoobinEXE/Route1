# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — Route Pico (onedir + .app no macOS)."""

import importlib.util
import os
import sys

from PyInstaller.building.api import COLLECT, EXE, PYZ
from PyInstaller.building.build_main import Analysis
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
STATIC = os.path.join(ROOT, "static")
ICON_ICNS = os.path.join(STATIC, "assets", "app-icon.icns")
ICON_ICO = os.path.join(STATIC, "assets", "app-icon.ico")

# Versão única: core/__init__.py (o Info.plist e o instalador Windows leem daqui).
sys.path.insert(0, ROOT)
from core import __version__ as APP_VERSION  # noqa: E402

# Assinatura macOS (tools/build_macos_release.sh). Vazio = assinatura ad-hoc local.
# Com identidade "Developer ID Application", o PyInstaller assina cada binário de
# dentro para fora com hardened runtime + timestamp, como a notarização exige.
MAC_SIGN_IDENTITY = os.environ.get("ROUTE_PICO_CODESIGN_IDENTITY") or None
MAC_ENTITLEMENTS = (
    os.path.join(ROOT, "packaging", "macos", "entitlements.plist") if MAC_SIGN_IDENTITY else None
)

# Arquivos de static/ que não vão para o app: lixo do Finder (.DS_Store e os ._* do
# AppleDouble) e a fonte do Tailwind (o CSS compilado static/tailwind.css continua no pacote).
_STATIC_SKIP_NAMES = frozenset({".DS_Store", "tailwind.input.css"})


def _skip_static_file(name):
    return name in _STATIC_SKIP_NAMES or name.startswith("._")


def _static_datas(static_dir, dest="static"):
    """Um (origem, pasta de destino) por arquivo, no mesmo caminho que static/ já tinha."""
    out = []
    for dirpath, _dirnames, filenames in os.walk(static_dir):
        rel = os.path.relpath(dirpath, static_dir)
        target = dest if rel == os.curdir else os.path.join(dest, rel)
        for name in sorted(filenames):
            if not _skip_static_file(name):
                out.append((os.path.join(dirpath, name), target))
    return out


def _collect_required(pkg):
    """Coleta obrigatória: se o pacote falta, o build para aqui com a causa.

    Antes, um `except Exception: pass` gerava um app sem webview ou py7zr que só quebrava ao abrir.
    """
    if importlib.util.find_spec(pkg) is None:
        raise SystemExit(
            f"Build interrompido: o pacote '{pkg}' não está instalado neste ambiente. "
            "Rode: pip install -r requirements.lock.txt"
        )
    return collect_all(pkg)


def _collect_optional(pkg):
    """Coleta só se estiver instalado; ausente não é erro."""
    try:
        found = importlib.util.find_spec(pkg) is not None
    except ModuleNotFoundError:  # "backports.zstd" sem o pacote "backports"
        found = False
    return collect_all(pkg) if found else ([], [], [])


# Nomes de import (não de distribuição) dos módulos que py7zr/compressor.py carrega.
# O zstd vem da biblioteca padrão a partir do Python 3.14; antes, de backports.zstd.
_PY7ZR_OPTIONAL = (
    "pyppmd",
    "brotli",
    "inflate64",
    "bcj",
    "multivolumefile",
    "backports.zstd",
    "Cryptodome",
)

datas = [
    *_static_datas(STATIC),
    (os.path.join(ROOT, "CHANGELOG.md"), "."),
    # Manifesto de hashes Pico Loader/Launcher usado pelo RouteDex (offline).
    (os.path.join(ROOT, "core", "data"), os.path.join("core", "data")),
    # Licença do Route Pico e avisos de terceiros vão junto com o binário.
    (os.path.join(ROOT, "LICENSE"), "."),
    (os.path.join(ROOT, "docs", "licenses"), os.path.join("docs", "licenses")),
    # O pacote GEi (kernel/MoonShell) é software de terceiros sem licença de
    # redistribuição: NÃO entra no app; o usuário baixa o oficial (Downloads).
]
binaries = []
hiddenimports = list(collect_submodules("core")) + list(collect_submodules("services"))

for pkg in ("webview", "py7zr"):
    d, b, h = _collect_required(pkg)
    datas += d
    binaries += b
    hiddenimports += h

for pkg in _PY7ZR_OPTIONAL:
    d, b, h = _collect_optional(pkg)
    datas += d
    binaries += b
    hiddenimports += h

block_cipher = None

a = Analysis(
    [os.path.join(ROOT, "app.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PySide6", "shiboken6", "PySide6.QtWebEngine", "PySide6.QtWebEngineCore"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RoutePico",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=MAC_SIGN_IDENTITY if sys.platform == "darwin" else None,
    entitlements_file=MAC_ENTITLEMENTS if sys.platform == "darwin" else None,
    icon=ICON_ICO if sys.platform.startswith("win") else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="RoutePico",
)

if sys.platform == "darwin":
    from PyInstaller.building.osx import BUNDLE

    # O bundle continua "Route Pico.app": tools/build_macos_release.sh monta o caminho
    # APP="${DIST}/Route Pico.app" com esse nome. Para renomear, mude os dois juntos.
    app = BUNDLE(
        coll,
        name="Route Pico.app",
        icon=ICON_ICNS,
        # Identificador da Dark Room desde a 1.2.0. O macOS trata como app nova em
        # relação ao antigo com.route1kit.app (permissões de disco pedidas de novo).
        bundle_identifier="dev.darkroom.route1studio",
        info_plist={
            "CFBundleName": "Route 1 Studio",
            "CFBundleDisplayName": "Route 1 Studio",
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": APP_VERSION,
            "NSHumanReadableCopyright": "GPL-3.0 · Route 1 Studio",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
            "NSLocalNetworkUsageDescription": "O Route 1 Studio lê os jogos do NAS que você conectou na biblioteca.",
            "NSNetworkVolumesUsageDescription": "O Route 1 Studio lê os jogos da pasta de rede que você escolheu na biblioteca.",
            "NSRemovableVolumesUsageDescription": "O Route 1 Studio prepara o cartão SD e lê os jogos das pastas que você escolheu.",
            # Pastas que o código acessa: Mesa (cópias do cartão, NAND e capturas), Downloads
            # (kernel, cheats, capas e nand.bin) e Documentos (só como alternativa quando não há Mesa).
            "NSDesktopFolderUsageDescription": "O Route 1 Studio salva na Mesa as cópias do cartão, da NAND e das capturas.",
            "NSDownloadsFolderUsageDescription": "O Route 1 Studio procura na pasta Downloads os arquivos que você baixou: kernel do flashcard, cheats, capas e o backup da NAND.",
            "NSDocumentsFolderUsageDescription": "O Route 1 Studio lê e salva em Documentos quando você escolhe uma pasta de lá.",
            # Categoria do app no macOS (Utilitários), usada pelo Finder e pelo Launchpad.
            "LSApplicationCategoryType": "public.app-category.utilities",
        },
    )
