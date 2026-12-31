"""Reconhece um cartão SD de Nintendo 3DS para os fluxos dos outros consoles.

Módulo folha, sem importar ``core.n3ds``: ``core.dspico`` e ``app.py`` usam estas
regras para não tratar arquivos do 3DS como sobra de outro sistema.
"""

from __future__ import annotations

import os

# Pastas da raiz com dados do 3DS: jogos e saves, configuração do Luma3DS,
# backups do GodMode9, homebrew e a finalização. Nomes em minúsculas.
CARD_DIRS = frozenset(
    {
        "nintendo 3ds",
        "luma",
        "gm9",
        "3ds",
        "cias",
        "boot9strap",
        "fbi",
        "checkpoint",
        "jksv",
    }
)
CARD_FILES = frozenset({"boot.firm", "boot.3dsx", "arm9loaderhax.bin"})
CARD_FILE_EXTS = (".firm", ".cia", ".3dsx")


def is_card_entry(name: str) -> bool:
    """True se ``name``, na raiz do cartão, pertence ao 3DS."""
    low = name.lower()
    return low in CARD_DIRS or low in CARD_FILES or low.endswith(CARD_FILE_EXTS)


def format_warning(mount_path: str) -> str:
    """Aviso para a confirmação da formatação, ou texto vazio. Só lê a raiz."""
    try:
        names = {n.lower(): n for n in os.listdir(mount_path)}
        gm9 = names.get("gm9")
        has_backups = bool(gm9) and any(
            n.lower() == "backups" and os.listdir(os.path.join(mount_path, gm9, n))
            for n in os.listdir(os.path.join(mount_path, gm9))
        )
    except OSError:
        return ""
    if has_backups:
        return (
            "O cartão guarda backups da memória interna de um Nintendo 3DS (gm9/backups). "
            "Eles servem para recuperar aquele console: copie-os para o computador antes."
        )
    if "nintendo 3ds" in names or "luma" in names or "boot.firm" in names:
        return (
            "O cartão tem dados de um Nintendo 3DS, como jogos instalados e saves. Copie a "
            "pasta Nintendo 3DS antes se quiser mantê-los."
        )
    return ""


def is_unlocked_card(mount_path: str) -> bool:
    """True se o cartão inicia um 3DS desbloqueado (``boot.firm`` ou ``/luma``).

    A pasta "Nintendo 3DS" sozinha não basta: o console a cria em qualquer cartão
    inserido nele, inclusive no de um DSi ou de um flashcard.
    """
    try:
        names = {n.lower() for n in os.listdir(mount_path)}
    except OSError:
        return False
    return "boot.firm" in names or "luma" in names
