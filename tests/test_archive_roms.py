"""Testes de extracção segura de ROMs a partir de arquivos."""

from __future__ import annotations

import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import archive_roms, dspico, rom_manager
from services.file_picker import qt_filters_to_webview
from tests.conftest import make_nds


def test_expand_zip_with_rom(tmp_path):
    rom = tmp_path / "Kart.nds"
    make_nds(str(rom), title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    zpath = tmp_path / "pack.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.write(rom, arcname="Kart.nds")
        zf.writestr("readme.txt", "ignore me")

    paths, errors, stats = archive_roms.expand_rom_sources(
        [str(zpath)], {".nds", ".dsi", ".ids"}
    )
    try:
        assert stats["archives"] == 1
        assert stats["extracted_roms"] >= 1
        assert len(paths) == 1
        assert paths[0].endswith("Kart.nds")
        assert Path(paths[0]).is_file()
    finally:
        archive_roms.cleanup_expand_staging(stats)


def test_expand_rejects_zip_slip(tmp_path):
    zpath = tmp_path / "evil.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("../escape.nds", b"x" * 100)

    paths, errors, stats = archive_roms.expand_rom_sources(
        [str(zpath)], {".nds"}
    )
    try:
        assert paths == []
        assert errors
        assert any("inseguro" in e.lower() or "rejeitado" in e.lower() for e in errors)
    finally:
        archive_roms.cleanup_expand_staging(stats)


def test_expand_direct_rom_and_multi(tmp_path):
    a = tmp_path / "A.nds"
    b = tmp_path / "B.nds"
    make_nds(str(a), title=b"GAMEAAAAAA", code=b"AAAA", maker=b"01")
    make_nds(str(b), title=b"GAMEBBBBBB", code=b"BBBB", maker=b"01")
    paths, errors, stats = archive_roms.expand_rom_sources(
        [str(a), str(b)], {".nds"}
    )
    try:
        assert stats["direct"] == 2
        assert len(paths) == 2
        assert not errors
    finally:
        archive_roms.cleanup_expand_staging(stats)


def test_import_dspico_from_zip(fake_sd, tmp_path, monkeypatch):
    games = fake_sd / "Games"
    games.mkdir(exist_ok=True)
    (fake_sd / "_picoboot.nds").write_bytes(b"x")

    rom = tmp_path / "Kart.nds"
    make_nds(str(rom), title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    zpath = tmp_path / "games.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.write(rom, arcname="subdir/Kart.nds")

    monkeypatch.setattr(dspico, "sync_volume", lambda *a, **k: None)
    # is_safe_mount_path may reject tmp fake_sd — force OK for import path checks
    monkeypatch.setattr(
        "core.disks.is_safe_mount_path", lambda p: True, raising=False
    )

    ok, msg, stats = dspico.import_dspico_games(
        str(fake_sd), [str(zpath)], dest_rel_dir=""
    )
    assert ok, msg
    assert stats.get("copied") == 1
    assert stats.get("archives") == 1
    assert (fake_sd / "Games" / "Kart.nds").is_file()


def test_expand_unsupported_inside_zip(tmp_path):
    zpath = tmp_path / "empty.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("notes.txt", "no roms")

    paths, errors, stats = archive_roms.expand_rom_sources(
        [str(zpath)], {".nds"}
    )
    try:
        assert paths == []
        assert any("Sem ROMs" in e for e in errors)
    finally:
        archive_roms.cleanup_expand_staging(stats)


def test_import_dspico_gba_to_games_and_progress(fake_sd, tmp_path, monkeypatch):
    games = fake_sd / "Games"
    games.mkdir(exist_ok=True)
    (fake_sd / "_picoboot.nds").write_bytes(b"x")

    gba = tmp_path / "Zelda.gba"
    gba.write_bytes(b"GBA" + b"\x00" * 200)
    nds = tmp_path / "Kart.nds"
    make_nds(str(nds), title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")

    events = []
    monkeypatch.setattr(dspico, "sync_volume", lambda *a, **k: None)
    monkeypatch.setattr(
        dspico, "_emit_import_progress", lambda p: events.append(p)
    )

    ok, msg, stats = dspico.import_dspico_games(
        str(fake_sd), [str(gba), str(nds)], dest_rel_dir=""
    )
    assert ok, msg
    assert stats.get("copied") == 2
    assert stats.get("games") == 1
    assert stats.get("retro") == 1
    assert (fake_sd / "Games" / "Kart.nds").is_file()
    assert (fake_sd / "Games" / "Zelda.gba").is_file()
    assert not (fake_sd / "ROMs" / "GBA" / "Zelda.gba").exists()
    assert events
    assert events[-1].get("done") is True
    assert events[-1].get("op") == "dspico_import_games"


# --- .rar e limites de extração ---


def _expand(*paths):
    out = archive_roms.expand_rom_sources([str(p) for p in paths], {".nds"})
    archive_roms.cleanup_expand_staging(out[2])
    return out


def _zip(path, **members):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(f"{name}.nds", data)
    return path


def _sevenzip(path, data):
    py7zr = pytest.importorskip("py7zr")
    with py7zr.SevenZipFile(path, "w") as archive:
        archive.writestr(data, "Jogo.nds")
    return path


@pytest.mark.parametrize("name", ["Jogo.rar", "Jogo.RAR", "Jogo.zip", "Jogo.nds"])
def test_rar_is_refused_with_instructions(tmp_path, name):
    """Vale pela extensão e pelo conteúdo: um .rar renomeado também é recusado."""
    path = tmp_path / name
    path.write_bytes(b"Rar!\x1a\x07\x01\x00" + b"\x00" * 64)
    roms, errors, stats = _expand(path)
    assert roms == []
    assert errors == [f"{name}: {archive_roms.RAR_MESSAGE}"]
    assert stats["archives"] == 0


def test_rar_message_reaches_the_import_result(fake_sd, tmp_path):
    path = tmp_path / "Jogo.rar"
    path.write_bytes(b"Rar!\x1a\x07\x01\x00")
    ok, msg, _ = rom_manager.import_roms(str(fake_sd), [str(path)])
    assert not ok
    assert archive_roms.RAR_MESSAGE in msg
    check = rom_manager.check_rom_import_conflicts(str(fake_sd), [str(path)])
    assert archive_roms.RAR_MESSAGE in check["error"]


def test_file_picker_does_not_offer_rar():
    assert qt_filters_to_webview(["Jogos (*.nds *.zip *.RAR *.7z)", "RAR (*.rar)"]) == (
        "Jogos (*.nds;*.zip;*.7z)",
    )
    assert qt_filters_to_webview(["RAR (*.rar)"]) == ("Todos os arquivos (*.*)",)


@pytest.mark.parametrize("make", [lambda p, d: _zip(p, Jogo=d), _sevenzip], ids=["zip", "7z"])
def test_extracted_size_limit(tmp_path, monkeypatch, make):
    pack = make(tmp_path / ("a.zip" if make is not _sevenzip else "a.7z"), b"\x00" * 200_000)
    assert pack.stat().st_size < 10_000

    roms, errors, _ = _expand(pack)
    assert len(roms) == 1 and not errors

    monkeypatch.setattr(archive_roms, "_MAX_EXTRACTED_BYTES", 100_000)
    roms, errors, _ = _expand(pack)
    assert roms == []
    assert "passa do limite" in errors[0]


def test_extraction_needs_free_space_on_the_computer(tmp_path, monkeypatch):
    pack = _zip(tmp_path / "a.zip", Jogo=b"\x00" * 1000)
    monkeypatch.setattr(
        archive_roms.shutil, "disk_usage", lambda _p: SimpleNamespace(free=1024)
    )
    roms, errors, _ = _expand(pack)
    assert roms == []
    assert "Não há espaço livre no computador" in errors[0]


def test_7z_that_expands_past_its_declared_size_is_refused(tmp_path, monkeypatch):
    pack = _sevenzip(tmp_path / "a.7z", b"\x00" * 200_000)
    import py7zr

    real_list = py7zr.SevenZipFile.list

    def forged(self):
        members = real_list(self)
        for info in members:
            info.uncompressed = 10
        return members

    monkeypatch.setattr(py7zr.SevenZipFile, "list", forged)
    roms, errors, _ = _expand(pack)
    assert roms == []
    assert "mais dados do que declara" in errors[0]


def test_failed_archive_frees_its_staging_and_the_batch_goes_on(tmp_path, monkeypatch):
    bad = _zip(tmp_path / "ruim.zip", Grande=b"\x00" * 200_000)
    good = _zip(tmp_path / "bom.zip", Jogo=b"\x00" * 1000)
    monkeypatch.setattr(archive_roms, "_MAX_EXTRACTED_BYTES", 100_000)
    roms, errors, stats = archive_roms.expand_rom_sources([str(bad), str(good)], {".nds"})
    try:
        assert [Path(r).name for r in roms] == ["Jogo.nds"]
        assert len(errors) == 1
        assert len(list(Path(stats["_staging_dirs"][0]).iterdir())) == 1
    finally:
        archive_roms.cleanup_expand_staging(stats)
