"""Diz de qual aparelho é o cartão escolhido e qual é o próximo passo dele.

É a única fonte do selo da barra de cima, do Início, da trilha do DSi e do aviso
de cartão diferente do esperado. Só lê o cartão. A primeira regra que casar vence,
e a tela aberta, o nome do volume e o palpite usado para pré-selecionar o cartão
não entram na conta.
"""

from __future__ import annotations

import os
from typing import Any, Optional

from core import n3ds
from core.disks import get_partition_scheme
from core.dspico import _count_games, dspico_markers_ok
from core.dspico_uf2 import RP2040_BOARD_ID, read_board_id
from core.exploits import _is_dumptool, _root_boot_files
from core.inspect_sd import inspect_sd_card

_BADGES = {
    "rp2": "DSPico em modo de gravação",
    "n3ds": "SD do console · 3DS",
    "dspico": "MicroSD · DSPico",
    "gei": "MicroSD · GEi",
    "r4": "MicroSD · R4",
    "dsi": "SD lateral · DSi",
    "blank": "Cartão sem sistema",
    "unknown": "Cartão não identificado",
}
# Como a tela chama cada cartão no meio de uma frase.
_NAMES = {
    "rp2": "o cartucho DSPico em modo de gravação",
    "n3ds": "o SD do console de um Nintendo 3DS",
    "dspico": "o microSD do DSPico",
    "gei": "o microSD de um flashcard Galaxy Eagle i",
    "r4": "o microSD de um flashcard R4",
    "dsi": "o SD lateral do DSi",
}


def _root_names(mount_path: str) -> dict[str, str]:
    """Nomes da raiz em minúsculas → grafia do cartão. Levanta OSError."""
    return {n.lower(): n for n in os.listdir(mount_path) if not n.startswith("._")}


def _n3ds_evidence(mount_path: str, names: dict[str, str]) -> list[str]:
    found = [
        label
        for key, label in (
            ("boot.firm", "boot.firm"),
            ("luma", "luma/"),
            ("boot9strap", "boot9strap/"),
        )
        if key in names
    ]
    base = os.path.join(mount_path, names.get("gm9", "gm9"))
    if os.path.isdir(base):
        for name in os.listdir(base):
            if name.lower() == "backups" and os.listdir(os.path.join(base, name)):
                found.append("gm9/backups/")
    try:
        if n3ds._scan_ids(mount_path)["mset9"]:
            found.append("MSET9")
    except n3ds.N3dsError as e:
        raise OSError(str(e)) from e
    return found


def _dumptool_ready(mount_path: str) -> bool:
    """True se o boot.nds da raiz é o dumpTool que o exploit da Câmera abre."""
    return any(_is_dumptool(p) for p in _root_boot_files(mount_path))


def _next(label: str, view: str, section: Optional[str] = None, fold: Optional[str] = None):
    return {"view": view, "section": section, "fold": fold, "label": label}


def _plural_games(count: int) -> str:
    return "1 jogo" if count == 1 else f"{count} jogos"


def _classify(mount_path: str, sd: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    """Regras em ordem de prioridade. Devolve family, stage, evidence, text e next."""

    def out(family, stage, evidence, text, nxt, games=0):
        return {
            "family": family,
            "stage": stage,
            "evidence": evidence,
            "text": text,
            "next": nxt,
            "games": games,
        }

    console = _n3ds_evidence(mount_path, names)
    if console:
        return out(
            "n3ds",
            "unlocked" if {"boot.firm", "luma/"} & set(console) else "seen",
            console,
            "Cartão SD de um console Nintendo 3DS.",
            _next("Abrir Nintendo 3DS", "n3ds"),
        )

    if dspico_markers_ok(mount_path):
        games = _count_games(mount_path)
        return out(
            "dspico",
            "ready",
            ["_picoboot.nds", "_pico/"],
            f"Cartão DSPico pronto, com {_plural_games(games)} em Games/."
            if games
            else "Cartão DSPico pronto. Agora adicione os seus jogos.",
            _next("Abrir biblioteca" if games else "Adicionar jogos", "dspico", "biblioteca"),
            games,
        )
    partial = [label for key, label in (("_picoboot.nds", "_picoboot.nds"), ("_pico", "_pico/")) if key in names]
    if partial:
        return out(
            "dspico",
            "partial",
            partial,
            "Este microSD tem só parte do pacote do DSPico.",
            _next("Completar o cartão do DSPico", "dspico", "cartao"),
        )

    # GEi e R4 antes do DSi: o AKMenu-Next e alguns kernels também criam _nds/ e boot.nds.
    if sd["gei_markers"] or sd["has_akmenu_next"]:
        return out(
            "gei",
            "ready",
            ["_nds/akmenunext/"] if sd["has_akmenu_next"] else ["arquivos de boot do GEi"],
            "MicroSD de flashcard Galaxy Eagle i (GEi)"
            + (" com AKMenu-Next." if sd["has_akmenu_next"] else "."),
            _next("Abrir Flashcards", "flashcards"),
        )
    if sd["r4_markers"]:
        return out(
            "r4",
            "ready",
            ["arquivos de boot do R4"],
            "MicroSD de flashcard R4.",
            _next("Abrir Flashcards", "flashcards"),
        )

    roms = sd["roms_count"]
    if sd["has_hiya"]:
        return out(
            "dsi",
            "sdnand",
            ["hiya.dsi", "hiya/"],
            "SD do DSi com o sistema no cartão (hiyaCFW).",
            _next("Abrir a biblioteca do DSi", "dsi", "biblioteca"),
            roms,
        )
    if sd["has_twilight"]:
        return out(
            "dsi",
            "ready",
            ["TWiLight Menu++"],
            f"SD do DSi com o TWiLight Menu++ e {_plural_games(roms)} em /roms/."
            if roms
            else "SD do DSi com o TWiLight Menu++. Agora adicione os seus jogos.",
            _next("Abrir a biblioteca do DSi", "dsi", "biblioteca"),
            roms,
        )
    if sd["has_nand_dump"]:
        return out(
            "dsi",
            "dumped",
            ["nand.bin"],
            "O cartão já tem a cópia da memória do DSi. Falta gravar o menu de jogos.",
            _next("Continuar a preparação", "dsi", "preparar", "dsi-step-menu"),
        )
    if sd["has_pit"]:
        ready = _dumptool_ready(mount_path)
        return out(
            "dsi",
            "awaiting_dump" if ready else "pit_only",
            ["pit.bin", "dumpTool"] if ready else ["pit.bin"],
            "Cartão pronto para a cópia da memória do DSi, que é feita no console."
            if ready
            else "O cartão tem o exploit da Câmera, mas falta o dumpTool.",
            _next(
                "Continuar a preparação",
                "dsi",
                "preparar",
                "dsi-step-dump" if ready else "dsi-step-exploit",
            ),
        )

    guide = _next("Abrir guia", "guide")
    if "nintendo 3ds" in names:
        return out(
            "unknown",
            "seen_3ds",
            ["Nintendo 3DS/"],
            "Este cartão já foi usado em um Nintendo 3DS, mas não tem desbloqueio instalado.",
            guide,
        )
    if roms or "games" in names:
        return out(
            "unknown",
            "has_games",
            ["roms/"] if roms else ["Games/"],
            "O cartão tem jogos, mas nenhum sistema instalado.",
            guide,
            roms,
        )
    return out(
        "blank",
        "blank",
        [],
        "Cartão sem sistema instalado. Escolha o aparelho e siga o guia.",
        guide,
    )


def _mixed(mount_path: str, family: str, sd: dict[str, Any]) -> list[str]:
    """Outros aparelhos com arquivos no mesmo cartão."""
    others = {
        "dspico": sd["has_dspico"],
        "gei": sd["gei_markers"] or sd["has_akmenu_next"],
        "r4": sd["r4_markers"],
        "dsi": sd["has_hiya"] or sd["has_pit"],
    }
    return [_BADGES[k] for k, present in others.items() if present and k != family]


def _warnings(family: str, sd: dict[str, Any], scheme: Optional[str], mixed: list[str]) -> list[str]:
    warnings = []
    if sd["fs_type"] != "Desconhecido" and not sd["is_fat32"]:
        warnings.append(
            f"O cartão está em {sd['fs_type']}, e o console só lê FAT32. "
            "Formate-o em Manutenção, o que apaga os arquivos."
        )
    elif sd["cluster_ok"] is False and family in ("dsi", "blank", "unknown"):
        warnings.append(
            "O cartão não usa cluster de 32 KB, o tamanho pedido para o Unlaunch no DSi. "
            "Formatar em Manutenção corrige isso e apaga os arquivos."
        )
    if scheme == "gpt":
        warnings.append(
            "O cartão usa tabela de partição GPT, e os consoles esperam MBR. "
            "Formatar em Manutenção corrige isso e apaga os arquivos."
        )
    if mixed:
        warnings.append(
            "O cartão também tem arquivos de outro aparelho: " + ", ".join(mixed) + "."
        )
    return warnings


def _result(state: dict[str, Any], fmt: dict[str, Any], warnings: list[str]) -> dict[str, Any]:
    family = state["family"]
    return {
        "success": True,
        **state,
        "badge": _BADGES[family],
        "device": _NAMES.get(family, ""),
        "format": fmt,
        "warnings": warnings,
    }


def _unreadable(text: str) -> dict[str, Any]:
    return _result(
        {
            "family": "unknown",
            "stage": "unreadable",
            "evidence": [],
            "text": text,
            "next": None,
            "games": 0,
        },
        {"fs": None, "is_fat32": None, "cluster": None, "cluster_ok": None, "scheme": None},
        [],
    )


def inspect_card(mount_path: str) -> dict[str, Any]:
    """Família, etapa, formato e próximo passo do cartão, sem caminho absoluto."""
    try:
        if (read_board_id(mount_path) or "").upper() == RP2040_BOARD_ID:
            return _result(
                {
                    "family": "rp2",
                    "stage": "bootsel",
                    "evidence": ["INFO_UF2.TXT"],
                    "text": "O cartucho DSPico está no modo de gravação do firmware (BOOTSEL).",
                    "next": _next("Gravar firmware", "dspico", "cartao", "fold-firmware"),
                    "games": 0,
                },
                {"fs": None, "is_fat32": None, "cluster": None, "cluster_ok": None, "scheme": None},
                [],
            )
        names = _root_names(mount_path)
        sd = inspect_sd_card(mount_path)
        if not sd.get("success"):
            return {"success": False, "error": sd.get("error") or "Falha ao ler o cartão."}
        state = _classify(mount_path, sd, names)
    except OSError:
        return _unreadable("Não foi possível ler o cartão. Reconecte-o e atualize a lista.")
    scheme = get_partition_scheme(mount_path)
    fmt = {
        "fs": sd["fs_type"],
        "is_fat32": sd["is_fat32"],
        "cluster": sd["cluster_bytes"],
        "cluster_ok": sd["cluster_ok"],
        "scheme": scheme,
    }
    return _result(
        state,
        fmt,
        _warnings(state["family"], sd, scheme, _mixed(mount_path, state["family"], sd)),
    )
