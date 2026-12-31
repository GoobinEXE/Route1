"""Testes de boxart, cheats path helpers e relatório."""

import hashlib
import os
import zipfile

import pytest

from core import boxart, sd_utils
from tests.conftest import make_nds


def test_tid_region_and_urls():
    assert boxart.tid_region("AMCE") == "US"
    assert boxart.tid_region("AMCP") == "EN"
    urls = boxart.boxart_urls_for_tid("AMCE")
    assert urls
    assert "AMCE.png" in urls[0]
    assert urls[0].startswith("https://art.gametdb.com/")


def test_boxart_scan_roms(fake_sd):
    nds = fake_sd / "roms" / "nds"
    nds.mkdir(parents=True)
    make_nds(nds / "Mario.nds", title=b"MARIOKART", code=b"AMCE", maker=b"01")
    tids = boxart._scan_rom_tids(str(fake_sd))
    assert tids
    assert tids[0][0] == "AMCE"


def test_copy_nand_backup(tmp_path, monkeypatch):
    sd = tmp_path / "SD"
    sd.mkdir()
    dt = sd / "DTAABBCC"
    dt.mkdir()
    (dt / "nand.bin").write_bytes(b"\x00" * (120 * 1024 * 1024))
    digest = hashlib.sha1(b"\x00" * (120 * 1024 * 1024)).hexdigest()
    (dt / "nand.bin.sha1").write_text(f"{digest.upper()} *nand.bin\n")

    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(sd_utils, "is_safe_mount_path", lambda p: True)
    # expanduser("~") uses HOME
    ok, msg = sd_utils.copy_nand_backup(str(sd))
    assert ok is True
    found = list(desktop.glob("NAND_DTAABBCC_*/nand.bin"))
    assert found
    assert found[0].stat().st_size >= 120 * 1024 * 1024


def test_install_cheats_from_downloads(tmp_path, monkeypatch):
    sd = tmp_path / "SD"
    sd.mkdir()
    (sd / "_nds" / "TWiLightMenu").mkdir(parents=True)
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    cheat = downloads / "usrcheat.dat"
    cheat.write_bytes(b"C" * (200 * 1024))

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(sd_utils, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr("core.sdio.sync_volume", lambda *a, **k: None)

    ok, msg = sd_utils.install_cheats(str(sd))
    assert ok is True
    dest = sd / "_nds" / "TWiLightMenu" / "extras" / "usrcheat.dat"
    assert dest.is_file()
    assert dest.stat().st_size >= 200 * 1024


def test_setup_godmode9i(tmp_path, monkeypatch, fake_cache):
    sd = tmp_path / "SD"
    sd.mkdir()
    src = fake_cache / "GodMode9i.dsi"
    payload = b"GM9I" + b"\x00" * 2048
    src.write_bytes(payload)
    digest = __import__("hashlib").sha256(payload).hexdigest()

    monkeypatch.setattr(sd_utils, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(
        sd_utils,
        "active_artifact",
        lambda key, log_callback=None: {"path": str(src), "sha256": digest},
    )
    monkeypatch.setattr("core.sdio.sync_volume", lambda *a, **k: None)

    ok, msg = sd_utils.setup_godmode9i(str(sd))
    assert ok is True
    assert (sd / "roms" / "apps" / "GodMode9i.dsi").is_file()


def test_sd_report_logs(tmp_path, monkeypatch):
    sd = tmp_path / "SD"
    sd.mkdir()
    logs = []
    monkeypatch.setattr(sd_utils, "inspect_sd_card", lambda p: {
        "success": True,
        "name": "SD",
        "fs_type": "FAT32",
        "is_fat32": True,
        "total_size_gb": 8,
        "free_size_gb": 4,
        "has_twilight": True,
        "has_boot_nds": True,
        "has_dumptool": False,
        "has_unlaunch_installer": False,
        "has_dcim": False,
        "nand_dumps": [],
        "has_nand_dump": False,
        "roms_count": 3,
    })
    monkeypatch.setattr(sd_utils, "get_cluster_size_bytes", lambda p: 32768)
    ok, msg = sd_utils.format_sd_report(str(sd), log_callback=logs.append)
    assert ok is True
    assert any("32 KB" in m or "cluster" in m.lower() for m in logs)


_FOOTER = b"DSi eMMC CID/CPU" + b"\x01" * 48


def _cheat_env(tmp_path, monkeypatch):
    sd = tmp_path / "SD"
    sd.mkdir()
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(sd_utils, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(sd_utils, "sync_volume", lambda *a, **k: True)
    extras = sd / "_nds" / "TWiLightMenu" / "extras"
    return sd, downloads, extras


@pytest.mark.parametrize("footer", [True, False])
def test_nand_sha1_as_written_by_dumptool(tmp_path, footer):
    """O dumpTool calcula o SHA-1 antes de anexar o rodapé No$GBA."""
    data = b"N" * 5000
    nand = tmp_path / "nand.bin"
    nand.write_bytes(data + (_FOOTER if footer else b""))
    sha = tmp_path / "nand.bin.sha1"
    sha.write_text(hashlib.sha1(data).hexdigest().upper() + " *nand.bin\n")
    assert sd_utils._nand_sha1_matches(str(nand), str(sha)) is True
    nand.write_bytes(b"X" + data[1:] + (_FOOTER if footer else b""))
    assert sd_utils._nand_sha1_matches(str(nand), str(sha)) is False


@pytest.mark.parametrize("sha_text", ["0" * 40 + " *nand.bin\n", "ilegível"])
def test_copy_nand_backup_sha1_mismatch(tmp_path, monkeypatch, sha_text):
    sd = tmp_path / "SD"
    dt = sd / "DTAABBCC"
    dt.mkdir(parents=True)
    (dt / "nand.bin").write_bytes(b"\x00" * 4096)
    (dt / "nand.bin.sha1").write_text(sha_text, encoding="utf-8")
    (tmp_path / "Desktop").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(sd_utils, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(
        sd_utils,
        "_find_nand_dumps",
        lambda p: [{"folder": "DTAABBCC", "plausible": True, "size_mb": 0}],
    )
    logs = []
    ok, msg = sd_utils.copy_nand_backup(str(sd), log_callback=logs.append)
    assert ok is False
    assert msg == (
        "O dump da NAND foi copiado, mas não confere com o nand.bin.sha1 do "
        "dumpTool. Faça outro dump no console antes de instalar o Unlaunch."
    )
    assert list((tmp_path / "Desktop").glob("NAND_DTAABBCC_*/nand.bin"))
    assert any("não confere" in m for m in logs)


def test_cheats_skips_bad_candidates(tmp_path, monkeypatch):
    sd, downloads, extras = _cheat_env(tmp_path, monkeypatch)
    (downloads / "cheats-a.7z").write_bytes(b"7z")
    (downloads / "cheats-b.zip").write_bytes(b"not a zip")
    with zipfile.ZipFile(downloads / "cheats-c.zip", "w") as zf:
        zf.writestr("readme.txt", "x")
    with zipfile.ZipFile(downloads / "cheats-d.zip", "w") as zf:
        zf.writestr("db/usrcheat.dat", b"Z" * (200 * 1024))
    ok, msg = sd_utils.install_cheats(str(sd))
    assert ok is True, msg
    assert (extras / "usrcheat.dat").read_bytes()[:1] == b"Z"

    # .dat tem prioridade sobre .zip
    (downloads / "usrcheat.dat").write_bytes(b"D" * (200 * 1024))
    ok, msg = sd_utils.install_cheats(str(sd))
    assert ok is True, msg
    assert (extras / "usrcheat.dat").read_bytes()[:1] == b"D"
    assert not list(extras.glob("*.bak_install*"))


def test_cheats_bad_archive_message_only_without_usable_file(tmp_path, monkeypatch):
    sd, downloads, extras = _cheat_env(tmp_path, monkeypatch)
    (downloads / "cheats.7z").write_bytes(b"7z")
    ok, msg = sd_utils.install_cheats(str(sd))
    assert ok is False and ".7z" in msg
    (downloads / "usrcheat.dat").write_bytes(b"short")
    ok, msg = sd_utils.install_cheats(str(sd))
    assert ok is False and "pequeno" in msg
    assert not extras.exists()


def _seven_zip(path, members):
    import py7zr

    with py7zr.SevenZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr(data, name)


def test_cheats_install_from_7z(tmp_path, monkeypatch):
    sd, downloads, extras = _cheat_env(tmp_path, monkeypatch)
    _seven_zip(
        downloads / "cheats.7z",
        {"leia.txt": b"x", "db/usrcheat.dat": b"S" * (200 * 1024), "db/outro.dat": b"O" * 4096},
    )
    ok, msg = sd_utils.install_cheats(str(sd))
    assert ok is True, msg
    assert (extras / "usrcheat.dat").read_bytes() == b"S" * (200 * 1024)
    assert [p.name for p in extras.iterdir()] == ["usrcheat.dat"]


def test_cheats_7z_without_usrcheat_is_refused(tmp_path, monkeypatch):
    sd, downloads, extras = _cheat_env(tmp_path, monkeypatch)
    _seven_zip(downloads / "cheats.7z", {"leia.txt": b"x"})
    ok, msg = sd_utils.install_cheats(str(sd))
    assert ok is False and "usrcheat.dat" in msg
    assert not extras.exists()


def test_cheats_7z_over_the_size_limit_is_refused(tmp_path, monkeypatch):
    sd, downloads, extras = _cheat_env(tmp_path, monkeypatch)
    monkeypatch.setattr(sd_utils, "_USRCHEAT_MAX", 150 * 1024)
    _seven_zip(downloads / "cheats.7z", {"usrcheat.dat": b"S" * (200 * 1024)})
    ok, _msg = sd_utils.install_cheats(str(sd))
    assert ok is False
    assert not extras.exists()


def test_cheats_7z_with_unsafe_member_names_is_refused(tmp_path, monkeypatch):
    sd, downloads, extras = _cheat_env(tmp_path, monkeypatch)
    archive = downloads / "cheats.7z"
    _seven_zip(archive, {"usrcheat.dat": b"S" * (200 * 1024)})
    import py7zr

    class Evil(py7zr.SevenZipFile):
        def list(self):
            infos = super().list()
            for info in infos:
                info.filename = "../usrcheat.dat"
            return infos

    monkeypatch.setattr(py7zr, "SevenZipFile", Evil)
    ok, _msg = sd_utils.install_cheats(str(sd))
    assert ok is False
    assert not extras.exists()
    assert not (tmp_path / "usrcheat.dat").exists()


def test_cheats_failure_restores_existing_file(tmp_path, monkeypatch):
    sd, downloads, extras = _cheat_env(tmp_path, monkeypatch)
    extras.mkdir(parents=True)
    (extras / "usrcheat.dat").write_bytes(b"old")
    (downloads / "usrcheat.dat").write_bytes(b"D" * (200 * 1024))
    calls = []

    def sync(path):
        calls.append(path)
        if len(calls) == 1:
            raise OSError("card error")
        return True

    monkeypatch.setattr(sd_utils, "sync_volume", sync)
    ok, msg = sd_utils.install_cheats(str(sd))
    assert ok is False and "card error" in msg
    assert (extras / "usrcheat.dat").read_bytes() == b"old"
    assert not list(extras.glob("*.bak_install*"))


@pytest.mark.parametrize(
    "entries, expected",
    [(["boot.firm"], "desbloqueado"), (["nintendo 3ds/"], "há a pasta"), ([], "3DS: não")],
)
def test_report_records_3ds_state(tmp_path, monkeypatch, entries, expected):
    from core import inspect_sd

    sd = tmp_path / "SD"
    sd.mkdir()
    for name in entries:
        if name.endswith("/"):
            (sd / name).mkdir()
        else:
            (sd / name).write_bytes(b"x")
    monkeypatch.setattr(inspect_sd, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(inspect_sd, "get_cluster_size_bytes", lambda p: 32768)
    monkeypatch.setattr(inspect_sd, "get_mounted_drives", lambda: [])
    logs = []
    ok, _msg = sd_utils.format_sd_report(str(sd), log_callback=logs.append)
    assert ok is True
    assert any(expected in m for m in logs)


def test_copy_nand_backup_without_sha1_says_it_could_not_check(tmp_path, monkeypatch):
    sd = tmp_path / "SD"
    dt = sd / "DTAABBCC"
    dt.mkdir(parents=True)
    (dt / "nand.bin").write_bytes(b"\x00" * 4096)
    (tmp_path / "Desktop").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(sd_utils, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(
        sd_utils,
        "_find_nand_dumps",
        lambda p: [{"folder": "DTAABBCC", "plausible": True, "size_mb": 0}],
    )
    logs = []
    ok, msg = sd_utils.copy_nand_backup(str(sd), log_callback=logs.append)
    assert ok is True
    assert "nand.bin.sha1" in msg and "não foi conferida" in msg
    assert "repita o dump" in msg and "Unlaunch" in msg
    assert any("não tem nand.bin.sha1" in m for m in logs)
    assert list((tmp_path / "Desktop").glob("NAND_DTAABBCC_*/nand.bin"))
