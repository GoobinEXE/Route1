"""Proteções de app.py: cartão de 3DS, exFAT, espaço livre e leituras que não gravam."""

import re
from collections import namedtuple
from pathlib import Path

import pytest

import app as app_mod
from core import sdio

DSPICO_WRITES = """
import_dspico_games delete_dspico_games delete_dspico_retro_roms mkdir_dspico_games
set_dspico_settings install_dspico_emulators install_dspico_usb_apps set_pico_theme
import_pico_theme create_pico_material_theme toggle_routedex_flag set_routedex_stats
prune_routedex_entries fetch_missing_covers set_file_associations save_game_art
save_folder_banner remove_routedex_items delete_routedex_screenshot
write_routedex_folder_cover remove_routedex_folder_art
generate_routedex_night_backgrounds remove_routedex_night_backgrounds
import_routedex_cheats install_dspico_component
""".split()


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    return app_mod.Api()


@pytest.fixture
def sd(tmp_path):
    card = tmp_path / "SD"
    card.mkdir()
    return card


@pytest.fixture
def pre(monkeypatch):
    calls = []

    def fake(path, **kw):
        calls.append(kw)
        return True, "ok", {}

    monkeypatch.setattr(app_mod, "preflight", fake)
    return calls


def _args(name):
    """Argumentos mínimos para chamar cada rota; a recusa vem antes de lê-los."""
    import inspect

    params = list(inspect.signature(getattr(app_mod.Api, name)).parameters.values())[2:]
    return ["x" for p in params if p.default is p.empty]


@pytest.mark.parametrize("name", DSPICO_WRITES)
def test_dspico_writes_refuse_unlocked_3ds_card(api, sd, pre, name):
    (sd / "luma").mkdir()
    result = getattr(api, name)(str(sd), *_args(name))
    assert result["success"] is False
    assert "Nintendo 3DS" in result["error"]
    assert pre == []  # antes do preflight, que grava um arquivo de teste
    assert [p.name for p in sd.iterdir()] == ["luma"]


def test_picodex_data_works_with_a_3ds_card_inserted(api, sd, pre, monkeypatch):
    """Os dados da PicoDex ficam no computador."""
    (sd / "luma").mkdir()
    monkeypatch.setattr(
        "core.updates.install_dspico_component",
        lambda *a, **k: {"success": True, "component": a[1]},
    )
    assert api.install_dspico_component(str(sd), "picodex", "latest")["success"] is True
    assert pre == []


def test_every_dspico_route_is_covered_here():
    """Rota nova de escrita do DSPico ou RouteDex precisa recusar o cartão do 3DS."""
    src = Path(app_mod.__file__).read_text(encoding="utf-8")
    loose = [
        name
        for args, name in re.findall(r"@_run_mount_op\(([^)]*)\)\n    def (\w+)\(", src)
        if re.search(r"dspico|routedex|pico_", name)
        and "refuse_n3ds=True" not in args
        and name != "_install_picodex_data"
    ]
    assert loose == []


@pytest.fixture
def drive(monkeypatch, sd):
    info = {"mount_path": str(sd), "is_removable": True, "fs_type": "FAT32", "free_size_gb": 8}
    monkeypatch.setattr(sdio, "get_mounted_drives", lambda: [info])
    return info


@pytest.mark.parametrize("fs", ["exFAT", "ExFAT", "exfat"])
def test_console_setup_refuses_exfat(api, sd, drive, fs):
    drive["fs_type"] = fs
    for call in (api.setup_nand_dump, api.setup_unlaunch, api.update_twilight,
                 api.setup_hiya, api.setup_dspico, api.setup_r4):
        result = call(str(sd))
        assert result["success"] is False
        assert "FAT32" in result["error"]
    assert list(sd.iterdir()) == []


def test_generic_preflight_still_accepts_exfat(sd, drive):
    drive["fs_type"] = "exfat"
    assert sdio.preflight(str(sd))[0] is True


Usage = namedtuple("Usage", "total used free")


def test_free_space_is_checked_without_statvfs(sd, drive, monkeypatch):
    """O Windows não tem os.statvfs: a checagem não pode depender dele."""
    drive["free_size_gb"] = 0
    monkeypatch.delattr(sdio.os, "statvfs", raising=False)
    monkeypatch.setattr(sdio.shutil, "disk_usage", lambda p: Usage(10, 10, 0))
    ok, msg, _ = sdio.preflight(str(sd), min_free_mb=8)
    assert ok is False and "Espaço livre insuficiente" in msg
    monkeypatch.setattr(sdio.shutil, "disk_usage", lambda p: Usage(10, 0, 64 * 1024 * 1024))
    assert sdio.preflight(str(sd), min_free_mb=8)[0] is True


def test_unreadable_free_space_refuses(sd, drive, monkeypatch):
    drive["free_size_gb"] = None

    def broken(_path):
        raise OSError("E/S")

    monkeypatch.setattr(sdio.shutil, "disk_usage", broken)
    assert sdio.preflight(str(sd))[0] is False


def test_hiya_update_does_not_need_the_full_install_space(api, sd, pre, monkeypatch):
    monkeypatch.setattr("core.hiya.install_hiya_cfw", lambda *a, **k: (True, "ok"))
    assert api.setup_hiya(str(sd), "", True)["success"] is True
    assert max(c["min_free_mb"] for c in pre) < 64
    pre.clear()
    assert api.setup_hiya(str(sd), "", False)["success"] is True
    assert max(c["min_free_mb"] for c in pre) == 512


@pytest.mark.parametrize(
    "name, target",
    [
        ("copy_nand_backup", "core.sd_utils.copy_nand_backup"),
        ("sd_report", "core.sd_utils.format_sd_report"),
    ],
)
def test_read_only_operations_skip_the_write_probe(api, sd, pre, monkeypatch, name, target):
    monkeypatch.setattr(target, lambda *a, **k: (True, "ok"))
    assert getattr(api, name)(str(sd))["success"] is True
    assert pre == []


def test_backup_skips_the_write_probe(api, sd, pre, monkeypatch):
    monkeypatch.setattr(app_mod, "backup_drive", lambda *a, **k: (True, "/x"))
    assert api.backup(str(sd))["success"] is True
    assert pre == []


def test_listing_does_not_create_folders(api, sd):
    assert api.browse_roms(str(sd))["success"] is True
    assert api.browse_dspico_games(str(sd))["success"] is True
    assert api.browse_dspico_games(str(sd), "Games")["success"] is True
    assert api.list_pico_themes(str(sd))["success"] is True
    assert list(sd.iterdir()) == []


def test_cheats_from_the_file_dialog(api, sd, pre, tmp_path, monkeypatch):
    import zipfile

    monkeypatch.setattr("core.sd_utils.is_safe_mount_path", lambda p: True)

    class Picker:
        def open_files(self, caption="", filters=(), multiple=True):
            assert "*.7z" in filters[0]
            return False, [str(archive)]

    archive = tmp_path / "base.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("usrcheat.dat", b"R4 CheatCode" + b"\0" * (200 * 1024))
    api.set_file_picker(Picker())
    picked = api.pick_cheats_file()
    assert picked["success"] is True and picked["cancelled"] is False
    result = api.install_cheats(str(sd), picked["path"])
    assert result["success"] is True, result
    assert (sd / "_nds/TWiLightMenu/extras/usrcheat.dat").is_file()
