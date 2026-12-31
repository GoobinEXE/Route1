"""Testes de inspeção somente-leitura do cartão."""

import os

import pytest

import app as app_mod
from core import inspect_sd
from tests.strict_case import make_case_sensitive


def test_inspect_finds_dt_nand(tmp_path, monkeypatch):
    sd = tmp_path / "SD"
    sd.mkdir()
    dt = sd / "DT010203040A0B0C0D"
    dt.mkdir()
    nand = dt / "nand.bin"
    nand.write_bytes(b"\x00" * (120 * 1024 * 1024))
    (dt / "nand.bin.sha1").write_text("abc")

    monkeypatch.setattr(inspect_sd, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(inspect_sd, "get_cluster_size_bytes", lambda p: 32768)
    monkeypatch.setattr(
        inspect_sd,
        "get_mounted_drives",
        lambda: [
            {
                "mount_path": str(sd),
                "name": "SD",
                "fs_type": "FAT32",
                "total_size_gb": 8,
                "free_size_gb": 4,
                "is_removable": True,
            }
        ],
    )
    monkeypatch.setattr(inspect_sd, "_twilight_present", lambda p: False)

    res = inspect_sd.inspect_sd_card(str(sd))
    assert res["success"] is True
    assert res["is_fat32"] is True
    assert res["has_nand_dump"] is True
    assert res["nand_dumps"][0]["folder"].startswith("DT")
    assert res["nand_dumps"][0]["rel_path"].endswith("/nand.bin")
    assert "path" not in res["nand_dumps"][0]
    assert res["nand_dumps"][0]["has_sha1"] is True
    assert res["has_dcim"] is False
    assert res["has_hiya"] is False
    assert res["has_dspico"] is False


def test_inspect_hiya_and_dspico_flags(tmp_path, monkeypatch):
    sd = tmp_path / "SD"
    sd.mkdir()
    (sd / "hiya.dsi").write_bytes(b"h")
    (sd / "hiya").mkdir()
    (sd / "_picoboot.nds").write_bytes(b"p")
    pico = sd / "_pico"
    pico.mkdir()
    (pico / "picoLoader7.bin").write_bytes(b"7")
    (pico / "picoLoader9.bin").write_bytes(b"9")

    monkeypatch.setattr(inspect_sd, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(inspect_sd, "get_cluster_size_bytes", lambda p: 32768)
    monkeypatch.setattr(
        inspect_sd,
        "get_mounted_drives",
        lambda: [
            {
                "mount_path": str(sd),
                "name": "SD",
                "fs_type": "FAT32",
                "total_size_gb": 8,
                "free_size_gb": 4,
                "is_removable": True,
            }
        ],
    )
    monkeypatch.setattr(inspect_sd, "_twilight_present", lambda p: False)

    res = inspect_sd.inspect_sd_card(str(sd))
    assert res["success"] is True
    assert res["has_hiya"] is True
    assert res["has_dspico"] is True


def test_inspect_rejects_unsafe(monkeypatch):
    monkeypatch.setattr(inspect_sd, "is_safe_mount_path", lambda p: False)
    res = inspect_sd.inspect_sd_card("/tmp/not-a-drive")
    assert res["success"] is False


def test_quarantine_dcim(tmp_path, monkeypatch):
    sd = tmp_path / "SD"
    sd.mkdir()
    dcim = sd / "DCIM"
    dcim.mkdir()
    (dcim / "photo.jpg").write_bytes(b"x")

    monkeypatch.setattr("core.sdio.sync_volume", lambda *a, **k: None)
    ok, msg = inspect_sd.quarantine_dcim(str(sd))
    assert ok is True
    assert not (sd / "DCIM").exists()
    assert (sd / "DCIM_backup_1" / "photo.jpg").is_file()


def test_api_inspect_sd(monkeypatch, tmp_path):
    api = app_mod.Api()
    fake = tmp_path / "SD"
    fake.mkdir()
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(
        app_mod,
        "inspect_sd_card",
        lambda p: {"success": True, "has_nand_dump": False, "mount_path": p},
    )
    res = api.inspect_sd(str(fake))
    assert res["success"] is True


def test_api_probe_kernels(monkeypatch):
    api = app_mod.Api()
    monkeypatch.setattr(
        app_mod,
        "probe_kernels",
        lambda: {"success": True, "gei": None, "r4": []},
    )
    res = api.probe_kernels()
    assert res["success"] is True
    assert res["r4"] == []


@pytest.mark.parametrize(
    "folders, files, expected",
    [
        (["NINTENDO 3DS"], [], True),
        (["luma"], [], True),
        ([], ["boot.firm"], True),
        ([], ["Nintendo 3DS"], False),
        (["roms"], [], False),
    ],
)
def test_inspect_has_n3ds(tmp_path, monkeypatch, folders, files, expected):
    sd = tmp_path / "SD"
    sd.mkdir()
    for name in folders:
        (sd / name).mkdir()
    for name in files:
        (sd / name).write_bytes(b"x")
    monkeypatch.setattr(inspect_sd, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(inspect_sd, "get_cluster_size_bytes", lambda p: 32768)
    monkeypatch.setattr(inspect_sd, "get_mounted_drives", lambda: [])
    res = inspect_sd.inspect_sd_card(str(sd))
    assert res["has_n3ds"] is expected


@pytest.mark.parametrize("name", ["boot.nds", "BOOT.NDS", "Boot.nds"])
def test_inspect_has_boot_nds_ignores_case(tmp_path, monkeypatch, name):
    make_case_sensitive(monkeypatch)
    sd = tmp_path / "SD"
    sd.mkdir()
    (sd / name).write_bytes(b"x")
    monkeypatch.setattr(inspect_sd, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(inspect_sd, "get_cluster_size_bytes", lambda p: 32768)
    monkeypatch.setattr(inspect_sd, "get_mounted_drives", lambda: [])
    assert inspect_sd.inspect_sd_card(str(sd))["has_boot_nds"] is True
