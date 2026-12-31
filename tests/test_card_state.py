"""Classificador do cartão: uma situação por regra, na ordem de prioridade."""

import os

import pytest

import app as app_mod
from core import card_state, inspect_sd

DUMPTOOL = b"dumptool"


@pytest.fixture
def card(tmp_path, monkeypatch):
    """Cartão em tmp_path. ``make(files, dirs, **drive)`` monta e classifica."""
    sd = tmp_path / "SD"
    sd.mkdir()
    drive = {
        "mount_path": str(sd),
        "name": "SD",
        "fs_type": "FAT32",
        "total_size_gb": 32,
        "free_size_gb": 20,
    }
    state = {"cluster": 32768, "scheme": "mbr"}
    monkeypatch.setattr(inspect_sd, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(inspect_sd, "get_mounted_drives", lambda: [drive])
    monkeypatch.setattr(inspect_sd, "get_cluster_size_bytes", lambda p: state["cluster"])
    monkeypatch.setattr(card_state, "get_partition_scheme", lambda p: state["scheme"])
    monkeypatch.setattr(inspect_sd, "_NAND_MIN_BYTES", 4)
    is_dumptool = lambda p: open(p, "rb").read() == DUMPTOOL  # noqa: E731
    monkeypatch.setattr("core.exploits._is_dumptool", is_dumptool)
    monkeypatch.setattr(card_state, "_is_dumptool", is_dumptool)

    def make(files=(), dirs=(), cluster=32768, scheme="mbr", **over):
        for item in files:
            rel, data = item if isinstance(item, tuple) else (item, b"data")
            path = sd / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        for rel in dirs:
            (sd / rel).mkdir(parents=True, exist_ok=True)
        drive.update(over)
        state.update(cluster=cluster, scheme=scheme)
        return card_state.inspect_card(str(sd))

    make.root = sd
    return make


PIT = "private/ds/app/484E494A/pit.bin"
DSPICO = ("_picoboot.nds", "_pico/picoLoader7.bin", "_pico/picoLoader9.bin")
NAND = "DT010203040A0B0C0D/nand.bin"
DUMP_BOOT = ("boot.nds", DUMPTOOL)


@pytest.mark.parametrize(
    "files, dirs, family, stage, target",
    [
        ([("INFO_UF2.TXT", b"UF2\r\nBoard-ID: RPI-RP2\r\n")], [], "rp2", "bootsel", ("dspico", "cartao", "fold-firmware")),
        (["boot.firm"], [], "n3ds", "unlocked", ("n3ds", None, None)),
        ([], ["luma"], "n3ds", "unlocked", ("n3ds", None, None)),
        ([], ["boot9strap"], "n3ds", "seen", ("n3ds", None, None)),
        (["gm9/backups/x.bin"], [], "n3ds", "seen", ("n3ds", None, None)),
        ([], [f"Nintendo 3DS/{'a' * 32}/{'b' * 32}_user-id1"], "n3ds", "seen", ("n3ds", None, None)),
        (DSPICO, [], "dspico", "ready", ("dspico", "biblioteca", None)),
        (["_picoboot.nds"], [], "dspico", "partial", ("dspico", "cartao", None)),
        (["boot.nds"], ["_nds/akmenunext"], "gei", "ready", ("flashcards", None, None)),
        (["_DS_MENU.DAT", "boot.nds"], ["_nds"], "r4", "ready", ("flashcards", None, None)),
        (["hiya.dsi", "boot.nds"], ["hiya", "_nds"], "dsi", "sdnand", ("dsi", "biblioteca", None)),
        (["boot.nds", NAND], ["_nds"], "dsi", "ready", ("dsi", "biblioteca", None)),
        ([NAND, PIT, DUMP_BOOT], [], "dsi", "dumped", ("dsi", "preparar", "dsi-step-menu")),
        ([PIT, DUMP_BOOT], [], "dsi", "awaiting_dump", ("dsi", "preparar", "dsi-step-dump")),
        ([PIT], [], "dsi", "pit_only", ("dsi", "preparar", "dsi-step-exploit")),
        ([], ["Nintendo 3DS"], "unknown", "seen_3ds", ("guide", None, None)),
        (["roms/nds/a.nds"], [], "unknown", "has_games", ("guide", None, None)),
        ([], ["Games"], "unknown", "has_games", ("guide", None, None)),
        ([], [], "blank", "blank", ("guide", None, None)),
    ],
)
def test_each_rule(card, files, dirs, family, stage, target):
    res = card(files, dirs)
    assert res["success"] is True
    assert (res["family"], res["stage"]) == (family, stage)
    nxt = res["next"]
    assert (nxt["view"], nxt["section"], nxt["fold"]) == target
    assert nxt["label"] and res["text"] and res["badge"]


def test_folder_created_by_a_3ds_does_not_hide_a_dsi_card(card):
    res = card([PIT, DUMP_BOOT], ["Nintendo 3DS"])
    assert (res["family"], res["stage"]) == ("dsi", "awaiting_dump")


def test_unlocked_3ds_wins_over_twilight_and_reports_the_mix(card):
    res = card(["boot.firm", "boot.nds", PIT], ["luma", "_nds"])
    assert res["family"] == "n3ds"
    assert any("outro aparelho" in w for w in res["warnings"])


def test_format_warnings_depend_on_the_device(card):
    assert card()["warnings"] == []
    assert any("exfat" in w for w in card(fs_type="exfat")["warnings"])
    assert any("32 KB" in w for w in card(fs_type="FAT32", cluster=65536)["warnings"])
    assert any("GPT" in w for w in card(scheme="gpt")["warnings"])
    # Valor ilegível não vira aviso, e o cluster só pesa no DSi e no cartão vazio.
    assert card(cluster=None, scheme=None)["warnings"] == []
    assert card(DSPICO, cluster=65536)["warnings"] == []


def test_answer_never_carries_the_mount_path(card):
    assert str(card.root) not in repr(card([PIT]))


def test_unreadable_card_has_no_next_step(card, monkeypatch):
    def broken(_path):
        raise OSError("falha de leitura")

    monkeypatch.setattr(card_state, "_root_names", broken)
    res = card()
    assert (res["family"], res["stage"], res["next"]) == ("unknown", "unreadable", None)


def test_reading_writes_nothing(card):
    card([PIT, NAND, DUMP_BOOT])
    before = sorted(os.walk(card.root))
    card()
    assert sorted(os.walk(card.root)) == before


def test_api_refuses_unsafe_mount_and_busy_card(tmp_path, monkeypatch):
    api = app_mod.Api()
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: False)
    assert api.inspect_card(str(tmp_path))["success"] is False
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    assert app_mod.OP_LOCK.acquire(blocking=False)
    try:
        res = api.inspect_card(str(tmp_path))
    finally:
        app_mod.OP_LOCK.release()
    assert res["success"] is False and "andamento" in res["error"]
