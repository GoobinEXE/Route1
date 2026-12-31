"""Testes do pacote DSPico (markers, Games/, settings, emunand, UF2)."""

from __future__ import annotations

import json
import os
import zipfile

import pytest

from core import dspico
from core.cache import DSPICO_CACHE_KEYS, dspico_firmware_uf2_ready


def test_dspico_markers_ok(tmp_path):
    assert dspico.dspico_markers_ok(str(tmp_path)) is False
    (tmp_path / "_picoboot.nds").write_bytes(b"NDS")
    pico = tmp_path / "_pico"
    pico.mkdir()
    (pico / "picoLoader7.bin").write_bytes(b"7")
    (pico / "picoLoader9.bin").write_bytes(b"9")
    assert dspico.dspico_markers_ok(str(tmp_path)) is True


def test_assemble_dspico_staging(tmp_path):
    launcher = tmp_path / "launcher"
    loader = tmp_path / "loader"
    launcher.mkdir()
    loader.mkdir()
    (launcher / "LAUNCHER.nds").write_bytes(b"LAUNCH")
    pico = launcher / "_pico"
    pico.mkdir()
    (pico / "themes").mkdir()
    (pico / "themes" / "x.txt").write_text("t")
    (loader / "picoLoader7.bin").write_bytes(b"7")
    (loader / "picoLoader9_DSPICO.bin").write_bytes(b"9")
    (loader / "aplist.bin").write_bytes(b"a")
    (loader / "savelist.bin").write_bytes(b"s")

    staging = tmp_path / "out"
    dspico._assemble_dspico_staging(str(launcher), str(loader), str(staging))
    assert dspico.dspico_markers_ok(str(staging))
    assert (staging / "Games").is_dir()
    assert (staging / "_pico" / "picoLoader9.bin").read_bytes() == b"9"


def test_extract_zip_rejects_slip(tmp_path, monkeypatch):
    monkeypatch.setattr(dspico, "CACHE_DIR", str(tmp_path / "cache"))
    os.makedirs(dspico.CACHE_DIR, exist_ok=True)
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../escape.txt", "nope")
    with pytest.raises(RuntimeError, match="inseguro"):
        dspico._extract_zip_safe(str(evil), str(tmp_path / "out"))


def test_official_links_only_lnh():
    links = dspico.official_links()
    assert links
    assert links.get("dspico_user_manual") == dspico.DSPICO_USER_MANUAL_URL
    for key, url in links.items():
        if key == "dspico_user_manual":
            assert url == (
                "https://www.chiscart.com/manuals/"
                "DS_Pico_user_manual_87a632eec6.pdf"
            )
            continue
        assert url.startswith("https://github.com/LNH-team/")


def test_cache_keys_allowlist():
    assert "pico_launcher" in DSPICO_CACHE_KEYS
    assert "pico_loader_dspico" in DSPICO_CACHE_KEYS
    assert "dspico_firmware_uf2" in DSPICO_CACHE_KEYS
    # Sem pin actual → UF2 não ready
    assert dspico_firmware_uf2_ready() is False


def test_assert_dspico_cache_key():
    dspico.assert_dspico_cache_key("pico_launcher")
    with pytest.raises(ValueError, match="allowlisted"):
        dspico.assert_dspico_cache_key("twilight_7z")


def _minimal_dspico_sd(root):
    (root / "_picoboot.nds").write_bytes(b"NDS")
    pico = root / "_pico"
    pico.mkdir()
    (pico / "picoLoader7.bin").write_bytes(b"7")
    (pico / "picoLoader9.bin").write_bytes(b"9")
    (pico / "aplist.bin").write_bytes(b"a")
    (pico / "savelist.bin").write_bytes(b"s")
    (root / "Games").mkdir()


def test_inspect_dspico(tmp_path):
    _minimal_dspico_sd(tmp_path)
    res = dspico.inspect_dspico(str(tmp_path))
    assert res["success"] is True
    assert res["markers_ok"] is True
    assert res["games_count"] == 0
    assert res["firmware_uf2_ready"] is False
    assert "pico_launcher" in (res.get("official_links") or {})


def test_resolve_under_games_rejects_traversal(tmp_path):
    _minimal_dspico_sd(tmp_path)
    assert dspico._resolve_under_games(str(tmp_path), "../_picoboot.nds") is None
    assert dspico._resolve_under_games(str(tmp_path), "a/../../etc/passwd") is None
    ok = dspico._resolve_under_games(str(tmp_path), "")
    assert ok is not None
    assert os.path.basename(ok) == "Games"


def test_browse_import_delete_games(tmp_path):
    from tests.conftest import make_nds

    _minimal_dspico_sd(tmp_path)
    src = tmp_path / "host"
    src.mkdir()
    rom = src / "Kart.nds"
    make_nds(str(rom), title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")

    ok, msg, stats = dspico.import_dspico_games(
        str(tmp_path), [str(rom)], dest_rel_dir=""
    )
    assert ok, msg
    assert stats.get("copied") == 1
    root = dspico.browse_dspico_games(str(tmp_path), "")
    assert root["success"]
    assert root.get("area") == "root"
    assert "Games" in {d.get("name") for d in root.get("dirs") or []}
    # ROMs/ só aparece se já existir no cartão (legado)
    assert "ROMs" not in {d.get("name") for d in root.get("dirs") or []}

    browse = dspico.browse_dspico_games(str(tmp_path), "Games")
    assert browse["success"]
    assert browse.get("area") == "games"
    files = browse.get("files") or []
    assert any(f.get("name") == "Kart.nds" for f in files)
    kart = next(f for f in files if f.get("name") == "Kart.nds")
    assert kart.get("kind") == "game"

    ok, msg, stats = dspico.delete_dspico_games(
        str(tmp_path), ["Kart.nds"]
    )
    assert ok, msg
    assert stats.get("removed") == 1


def test_browse_lists_retro_in_games(tmp_path):
    _minimal_dspico_sd(tmp_path)
    (tmp_path / "Games" / "Tetris.gb").write_bytes(b"GBROM")
    (tmp_path / "Games" / "Zelda.gba").write_bytes(b"GBAROM")

    browse = dspico.browse_dspico_games(str(tmp_path), "Games")
    assert browse["success"]
    assert browse.get("area") == "games"
    files = browse.get("files") or []
    by_name = {f.get("name"): f for f in files}
    assert "Tetris.gb" in by_name
    assert by_name["Tetris.gb"].get("kind") == "retro"
    assert by_name["Tetris.gb"].get("platform") == "gb"
    assert by_name["Tetris.gb"].get("rel_path") == "Tetris.gb"
    assert "Zelda.gba" in by_name
    assert by_name["Zelda.gba"].get("kind") == "retro"


def test_dup_index_cache_reused(tmp_path):
    """Índice de duplicatas compartilha o mesmo objeto em cache (TTL)."""
    from tests.conftest import make_nds

    _minimal_dspico_sd(tmp_path)
    make_nds(
        str(tmp_path / "Games" / "Kart.nds"),
        title=b"MARIOKARTDS",
        code=b"AMCE",
        maker=b"01",
    )
    dspico.invalidate_dspico_library_caches()
    a = dspico._index_dspico_by_dup_key(str(tmp_path))
    b = dspico._index_dspico_by_dup_key(str(tmp_path))
    assert a is b
    dspico.invalidate_dspico_library_caches(str(tmp_path))
    c = dspico._index_dspico_by_dup_key(str(tmp_path))
    assert c is not a


def test_browse_lists_legacy_roms_folder(tmp_path):
    """ROMs/ legado continua browsável se existir."""
    _minimal_dspico_sd(tmp_path)
    gb = tmp_path / "ROMs" / "GB"
    gb.mkdir(parents=True)
    (gb / "Tetris.gb").write_bytes(b"GBROM")

    root = dspico.browse_dspico_games(str(tmp_path), "")
    assert "ROMs" in {d.get("name") for d in root.get("dirs") or []}
    gb_list = dspico.browse_dspico_games(str(tmp_path), "ROMs/GB")
    assert gb_list["success"]
    tetris = next(f for f in gb_list.get("files") or [] if f.get("name") == "Tetris.gb")
    assert tetris.get("area") == "roms"
    assert tetris.get("rel_path") == "ROMs/GB/Tetris.gb"


def test_mkdir_and_move_games(tmp_path):
    _minimal_dspico_sd(tmp_path)
    ok, msg, stats = dspico.mkdir_dspico_games(str(tmp_path), "", "NDS")
    assert ok, msg
    rom = tmp_path / "Games" / "A.nds"
    rom.write_bytes(b"x")
    ok, msg, stats = dspico.move_dspico_games(
        str(tmp_path), ["A.nds"], dest_rel_dir="NDS"
    )
    assert ok, msg
    assert (tmp_path / "Games" / "NDS" / "A.nds").is_file()


def test_emunand_skeleton(tmp_path):
    _minimal_dspico_sd(tmp_path)
    ok, msg, stats = dspico.ensure_emunand_skeleton(str(tmp_path))
    assert ok, msg
    assert (tmp_path / "photo").is_dir()
    # No DSi, shared2/0000 é um arquivo: a pasta vazia de versões antigas sai.
    assert not (tmp_path / "shared2" / "0000").exists()
    (tmp_path / "shared2" / "0000").mkdir()
    assert dspico.ensure_emunand_skeleton(str(tmp_path))[0]
    assert (tmp_path / "shared2").is_dir()
    assert not (tmp_path / "shared2" / "0000").exists()
    assert (tmp_path / "sys").is_dir()


def test_import_bios_and_font(tmp_path):
    _minimal_dspico_sd(tmp_path)
    bios = tmp_path / "biosnds7.rom"
    data = bytes(range(256)) * 64
    bios.write_bytes(data)
    ok, msg = dspico.import_biosnds7(str(tmp_path), str(bios))
    assert ok, msg
    assert (tmp_path / "_pico" / "biosnds7.rom").read_bytes() == data

    font = tmp_path / "TWLFontTable.dat"
    font.write_bytes(b"F" * 32)
    ok, msg = dspico.import_twl_font(str(tmp_path), str(font))
    assert ok, msg
    assert (tmp_path / "sys" / "TWLFontTable.dat").is_file()


def test_settings_allowlist(tmp_path):
    _minimal_dspico_sd(tmp_path)
    ok, msg = dspico.set_dspico_settings(
        str(tmp_path),
        {
            "theme": "raspberry",
            "romBrowserLayout": "Coverflow",
            "romBrowserSortMode": "NameAscending",
            "language": "english",
        },
    )
    assert ok, msg
    got = dspico.get_dspico_settings(str(tmp_path))
    assert got["success"]
    assert got["settings"]["theme"] == "raspberry"
    assert got["settings"]["romBrowserLayout"] == "Coverflow"

    ok, msg = dspico.set_dspico_settings(
        str(tmp_path), {"evilKey": "nope"}
    )
    assert ok is False
    assert "não permitida" in msg


def test_flash_refuses_without_pin(tmp_path):
    fake_rp2 = tmp_path / "RPI-RP2"
    fake_rp2.mkdir()
    (fake_rp2 / "INFO_UF2.TXT").write_text("UF2 Bootloader v1\n")
    ok, msg = dspico.flash_dspico_firmware(str(fake_rp2))
    assert ok is False
    assert "oficial" in msg.lower() or "LNH" in msg


def test_looks_like_rp2(tmp_path):
    vol = tmp_path / "RPI-RP2"
    vol.mkdir()
    (vol / "INFO_UF2.TXT").write_text("x")
    assert dspico.is_rp2_volume(str(vol)) is True
    other = tmp_path / "NOPE"
    other.mkdir()
    assert dspico.is_rp2_volume(str(other)) is False


def test_normalize_dspico_layout():
    assert dspico.normalize_dspico_layout(None) == dspico.LAYOUT_GAMES
    assert dspico.normalize_dspico_layout("franchise") == dspico.LAYOUT_FRANCHISE
    assert dspico.normalize_dspico_layout("console") == dspico.LAYOUT_PLATFORM
    assert dspico.normalize_dspico_layout("raiz") == dspico.LAYOUT_ROOT
    assert dspico.normalize_dspico_layout("nope") is None


def test_organize_dspico_removes_foreign_and_layouts(tmp_path):
    from tests.conftest import make_nds

    _minimal_dspico_sd(tmp_path)
    # Conteúdo de outros sistemas (incl. jogo dentro de _nds — single-pass)
    (tmp_path / "_nds").mkdir()
    (tmp_path / "_nds" / "TWiLightMenu").mkdir()
    make_nds(
        str(tmp_path / "_nds" / "Hidden.nds"),
        title=b"HIDDEN GAME",
        code=b"AHDE",
        maker=b"01",
    )
    (tmp_path / "roms").mkdir()
    (tmp_path / "MOONSHL").mkdir()
    (tmp_path / "boot.nds").write_bytes(b"BOOT")

    pearl = tmp_path / "roms" / "Pearl.nds"
    make_nds(str(pearl), title=b"POKEMON PEAR", code=b"APAE", maker=b"01")
    (tmp_path / "roms" / "Pearl.sav").write_bytes(b"SAVE")
    kart = tmp_path / "Games" / "Kart.nds"
    make_nds(str(kart), title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")

    ok, msg, stats = dspico.organize_dspico_sd(
        str(tmp_path), layout="franchise"
    )
    assert ok, msg
    assert not (tmp_path / "_nds").exists()
    # /roms/ (lower) é preservado em KEEP; jogos NDS migrados
    assert not (tmp_path / "MOONSHL").exists()
    assert not (tmp_path / "boot.nds").exists()
    assert (tmp_path / "_picoboot.nds").is_file()
    assert (tmp_path / "_pico").is_dir()
    assert (tmp_path / "Games" / "Pokemon" / "Pokemon Pearl.nds").is_file() or (
        tmp_path / "Games" / "Pokemon"
    ).is_dir()
    pokemon_dir = tmp_path / "Games" / "Pokemon"
    assert pokemon_dir.is_dir()
    savs = list(pokemon_dir.glob("*.sav"))
    assert savs, "save deveria acompanhar o jogo"
    assert stats.get("removed_foreign", 0) >= 2
    # Jogo dentro de _nds foi recolhido no único walk
    assert stats.get("games", 0) >= 3

    ok, msg, stats = dspico.organize_dspico_sd(str(tmp_path), layout="games")
    assert ok, msg
    flat = list((tmp_path / "Games").glob("*.nds"))
    assert len(flat) >= 2

    ok, msg, stats = dspico.organize_dspico_sd(str(tmp_path), layout="root")
    assert ok, msg
    root_nds = [
        p
        for p in tmp_path.glob("*.nds")
        if p.name.lower() != "_picoboot.nds"
    ]
    assert len(root_nds) >= 2
    assert (tmp_path / "_picoboot.nds").is_file()


def test_organize_dspico_apps_to_apps_folder(tmp_path):
    from tests.conftest import make_nds

    _minimal_dspico_sd(tmp_path)
    make_nds(
        str(tmp_path / "Games" / "Kart.nds"),
        title=b"MARIOKARTDS",
        code=b"AMCE",
        maker=b"01",
    )
    (tmp_path / "misc").mkdir()
    make_nds(
        str(tmp_path / "misc" / "GodMode9i.nds"),
        title=b"GODMODE9I",
        code=b"####",
        maker=b"00",
    )

    ok, msg, stats = dspico.organize_dspico_sd(str(tmp_path), layout="franchise")
    assert ok, msg
    assert (tmp_path / "Games" / "Apps").is_dir()
    apps = list((tmp_path / "Games" / "Apps").glob("*.nds"))
    assert apps, "app deveria ir para Games/Apps/"
    assert stats.get("apps", 0) >= 1
    assert not any(
        "mario" in p.name.lower() or p.name.lower().startswith("kart") for p in apps
    )


def test_organize_dspico_platform_layout(tmp_path):
    from tests.conftest import make_nds

    _minimal_dspico_sd(tmp_path)
    make_nds(
        str(tmp_path / "Games" / "Kart.nds"),
        title=b"MARIOKARTDS",
        code=b"AMCE",
        maker=b"01",
    )
    make_nds(
        str(tmp_path / "Games" / "Ware.dsi"),
        title=b"DSIWARE",
        code=b"KXXE",
        maker=b"01",
        unitcode=2,
    )
    (tmp_path / "Games" / "Tetris.gb").write_bytes(b"GBROM")
    ok, msg, stats = dspico.organize_dspico_sd(
        str(tmp_path), layout="platform"
    )
    assert ok, msg
    assert (tmp_path / "Games" / "nds").is_dir()
    assert any((tmp_path / "Games" / "nds").glob("*.nds"))
    # PicoDex: .dsi pertence ao sistema "nds" → Games/nds/ (sem pasta dsi/).
    assert any((tmp_path / "Games" / "nds").glob("*.dsi"))
    assert not (tmp_path / "Games" / "dsi").exists()
    assert (tmp_path / "Games" / "gb").is_dir()
    assert any((tmp_path / "Games" / "gb").glob("*.gb"))


def test_organize_dspico_collects_retro_into_games(tmp_path):
    _minimal_dspico_sd(tmp_path)
    (tmp_path / "Downloads").mkdir()
    (tmp_path / "Downloads" / "Tetris.gb").write_bytes(b"GBROM")
    (tmp_path / "Downloads" / "Tetris.sav").write_bytes(b"SAVE")
    (tmp_path / "Games" / "Zelda.gba").write_bytes(b"GBAROM")
    (tmp_path / "misc").mkdir()
    (tmp_path / "misc" / "Mario.sfc").write_bytes(b"SNESROM")
    (tmp_path / "misc" / "Mega.nes").write_bytes(b"NESROM")
    (tmp_path / "misc" / "Sonic.gen").write_bytes(b"GENROM")
    (tmp_path / "misc" / "Pitfall.a26").write_bytes(b"A26ROM")
    already = tmp_path / "ROMs" / "GB"
    already.mkdir(parents=True)
    (already / "Kirby.gb").write_bytes(b"KIRBY")

    ok, msg, stats = dspico.organize_dspico_sd(str(tmp_path), layout="games")
    assert ok, msg
    assert (tmp_path / "Games" / "Tetris.gb").is_file()
    assert (tmp_path / "Games" / "Tetris.sav").is_file()
    assert (tmp_path / "Games" / "Zelda.gba").is_file()
    assert (tmp_path / "Games" / "Mario.sfc").is_file()
    assert (tmp_path / "Games" / "Mega.nes").is_file()
    assert (tmp_path / "Games" / "Sonic.gen").is_file()
    assert (tmp_path / "Games" / "Pitfall.a26").is_file()
    assert (tmp_path / "Games" / "Kirby.gb").is_file()
    assert not (tmp_path / "ROMs" / "GB" / "Kirby.gb").exists()
    assert stats.get("retro", 0) >= 6


def test_import_dspico_all_emulator_extensions(tmp_path, monkeypatch):
    _minimal_dspico_sd(tmp_path)
    monkeypatch.setattr(dspico, "sync_volume", lambda *a, **k: None)
    host = tmp_path / "host"
    host.mkdir()
    files = [
        "Zelda.gba",
        "Mega.nes",
        "Sonic.gen",
        "Pitfall.a26",
        "Basic.car",
        "Astro.int",
        "Donkey.col",
        "Mario.sfc",
        "Metal.neo",
        "Alex.sms",
    ]
    paths = []
    for name in files:
        p = host / name
        p.write_bytes(b"ROMDATA" + name.encode())
        paths.append(str(p))

    ok, msg, stats = dspico.import_dspico_games(str(tmp_path), paths, dest_rel_dir="")
    assert ok, msg
    assert stats.get("copied") == len(files)
    assert stats.get("retro") == len(files)
    for name in files:
        assert (tmp_path / "Games" / name).is_file()


def test_find_duplicate_dspico_games(tmp_path):
    from tests.conftest import make_nds

    _minimal_dspico_sd(tmp_path)
    games = tmp_path / "Games"
    make_nds(str(games / "Kart.nds"), title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    make_nds(str(games / "Kart_2.nds"), title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    make_nds(str(games / "Other.nds"), title=b"OTHERGAME", code=b"ZZZZ", maker=b"01")

    data = dspico.find_duplicate_dspico_games(str(tmp_path))
    assert data["success"]
    assert data["count"] == 1
    assert data["groups"][0]["key"] == "tid:AMCE"
    assert len(data["groups"][0]["items"]) == 2


def test_dspico_import_conflict_skip_and_replace(tmp_path):
    from tests.conftest import make_nds

    _minimal_dspico_sd(tmp_path)
    games = tmp_path / "Games"
    make_nds(
        str(games / "Kart.nds"),
        title=b"MARIOKARTDS",
        code=b"AMCE",
        maker=b"01",
        payload=b"\x00" * 100,
    )
    src = tmp_path / "host" / "New.nds"
    src.parent.mkdir()
    make_nds(
        str(src),
        title=b"MARIOKARTDS",
        code=b"AMCE",
        maker=b"01",
        payload=b"\x22" * 2048,
    )

    check = dspico.check_dspico_import_conflicts(str(tmp_path), [str(src)])
    assert check["success"]
    assert check["has_conflicts"]
    cid = check["conflicts"][0]["conflict_id"]

    ok, msg, stats = dspico.import_dspico_games(
        str(tmp_path), [str(src)], conflict_resolutions={cid: "skip"}
    )
    assert ok, msg
    assert stats["copied"] == 0
    assert len(list(games.glob("*.nds"))) == 1

    ok, msg, stats = dspico.import_dspico_games(
        str(tmp_path), [str(src)], conflict_resolutions={cid: "replace"}
    )
    assert ok, msg
    assert stats["copied"] == 1
    assert stats.get("replaced", 0) >= 1
    files = list(games.glob("*.nds"))
    assert len(files) == 1
    assert files[0].stat().st_size > 0x200 + 100


def test_import_by_system_places_each_rom_in_its_system_folder(tmp_path):
    """PicoDex importer: Games/<pasta do sistema>/, resultado por arquivo."""
    from tests.conftest import make_nds

    _minimal_dspico_sd(tmp_path)
    (tmp_path / "Games" / "Aberta").mkdir(parents=True, exist_ok=True)
    src = tmp_path / "host"
    src.mkdir()
    make_nds(str(src / "Kart.nds"), title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    (src / "Tetris.gb").write_bytes(b"GB" * 64)
    (src / "Zelda.gbc").write_bytes(b"GBC" * 64)
    (src / "notes.txt").write_text("x")

    ok, msg, stats = dspico.import_dspico_games(
        str(tmp_path), [str(p) for p in sorted(src.iterdir())], dest_rel_dir="Aberta", by_system=True
    )
    assert ok, msg
    assert (tmp_path / "Games" / "nds" / "Kart.nds").is_file()
    assert (tmp_path / "Games" / "gb" / "Tetris.gb").is_file()
    assert (tmp_path / "Games" / "gb" / "Zelda.gbc").is_file()  # gb e gbc dividem a pasta
    assert not any((tmp_path / "Games" / "Aberta").iterdir())
    added = {i["name"]: i for i in stats["items"] if i["status"] == "added"}
    assert added["Kart.nds"]["rel"] == "Games/nds/Kart.nds"
    assert set(added) == {"Kart.nds", "Tetris.gb", "Zelda.gbc"}


def test_organize_never_deletes_user_data_and_quarantines_foreign(tmp_path):
    """Dumps da NAND, fotos e SDNAND ficam; outros sistemas vão para a quarentena."""
    (tmp_path / "_picoboot.nds").write_bytes(b"PICO")
    (tmp_path / "_pico").mkdir()
    dump = tmp_path / "DT1234ABCD"
    dump.mkdir()
    (dump / "nand.bin").write_bytes(b"N" * 64)
    (tmp_path / "nand_backup.bin").write_bytes(b"N" * 64)
    (tmp_path / "DCIM").mkdir()
    (tmp_path / "DCIM" / "foto.jpg").write_bytes(b"JPG")
    for d in ("title", "ticket", "private"):
        (tmp_path / d).mkdir()
    (tmp_path / "Backups").mkdir()
    (tmp_path / "Backups" / "nand.bin").write_bytes(b"N" * 64)
    (tmp_path / "_nds").mkdir()
    (tmp_path / "_nds" / "config.ini").write_text("x")
    (tmp_path / "boot.nds").write_bytes(b"BOOT")

    ok, msg, stats = dspico.organize_dspico_sd(str(tmp_path), layout="games")
    assert ok, msg

    for kept in ("DT1234ABCD/nand.bin", "nand_backup.bin", "DCIM/foto.jpg",
                 "title", "ticket", "private", "Backups/nand.bin"):
        assert (tmp_path / kept).exists(), kept
    assert not (tmp_path / "_nds").exists()
    assert not (tmp_path / "boot.nds").exists()
    q = tmp_path / stats["quarantine"]
    assert q.parent.name == dspico.QUARANTINE_DIRNAME
    assert (q / "_nds" / "config.ini").read_text() == "x"
    assert (q / "boot.nds").read_bytes() == b"BOOT"

    # Segunda passagem não aninha nem esvazia a quarentena.
    ok, msg, stats2 = dspico.organize_dspico_sd(str(tmp_path), layout="games")
    assert ok, msg
    assert (q / "boot.nds").is_file()
    assert stats2["quarantine"] is None


def test_replace_keeps_old_game_when_copy_fails(tmp_path, monkeypatch):
    from tests.conftest import make_nds

    _minimal_dspico_sd(tmp_path)
    games = tmp_path / "Games"
    old = games / "Kart.nds"
    make_nds(str(old), title=b"MARIOKARTDS", code=b"AMCE", maker=b"01",
             payload=b"\x00" * 100)
    before = old.read_bytes()
    src = tmp_path / "host" / "New.nds"
    src.parent.mkdir()
    make_nds(str(src), title=b"MARIOKARTDS", code=b"AMCE", maker=b"01",
             payload=b"\x22" * 2048)
    cid = dspico.check_dspico_import_conflicts(str(tmp_path), [str(src)])[
        "conflicts"][0]["conflict_id"]

    def boom(*_a, **_k):
        raise OSError("cartão removido")

    monkeypatch.setattr(dspico, "copy_fast", boom)
    dspico.import_dspico_games(
        str(tmp_path), [str(src)], conflict_resolutions={cid: "replace"}
    )
    assert old.read_bytes() == before


def test_organize_keeps_nintendo_3ds_data_in_place(tmp_path):
    """Dados do 3DS não são sobra de outro sistema: sem eles o console não abre o Luma."""
    from core.dspico import organize_dspico_sd

    title = "Nintendo 3DS/" + "a" * 32 + "/" + "b" * 32 + "/title/00040000/0f700e00"
    kept = [
        f"{title}/content/00000000.app", f"{title}/data/00000001.sav", "boot.firm",
        "luma/config.ini", "gm9/backups/dump.bin", "3ds/app/app.3dsx", "cias/jogo.cia",
        "jogo.cia",
    ]
    for rel in kept + ["_picoboot.nds", "OutroSistema/lixo.txt"]:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * 64)
    ok, _msg, _stats = organize_dspico_sd(str(tmp_path), layout="games")
    assert ok
    for rel in kept:
        assert (tmp_path / rel).is_file(), rel
    assert not (tmp_path / "OutroSistema").exists()  # o resto continua indo para a quarentena


# --- Substituição, saves e pareamento ----------------------------------------


def _kart(path, payload=b"\x00" * 100):
    from tests.conftest import make_nds

    path.parent.mkdir(parents=True, exist_ok=True)
    make_nds(str(path), title=b"MARIOKARTDS", code=b"AMCE", maker=b"01", payload=payload)
    return path


def _tree(root):
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


@pytest.fixture
def card(tmp_path, monkeypatch):
    sd = tmp_path / "sd"
    sd.mkdir()
    _minimal_dspico_sd(sd)
    monkeypatch.setattr(dspico, "CACHE_DIR", str(tmp_path / "cache"))
    dspico.invalidate_dspico_library_caches()
    return sd


def _replace_all(sd, paths, log=None):
    check = dspico.check_dspico_import_conflicts(str(sd), paths)
    res = {c["conflict_id"]: "replace" for c in check["conflicts"]}
    return check, dspico.import_dspico_games(
        str(sd), paths, conflict_resolutions=res, log_callback=log
    )


def test_replace_without_new_save_keeps_old_save_under_new_name(card, tmp_path):
    _kart(card / "Games" / "Kart.nds")
    (card / "Games" / "Kart.sav").write_bytes(b"PROGRESSO")
    (card / "Games" / "Kart.cht").write_bytes(b"CHEAT")
    src = _kart(tmp_path / "host" / "Kart PT-BR.nds", b"\x22" * 512)
    check, (ok, msg, stats) = _replace_all(card, [str(src)])
    assert check["conflicts"][0]["existing_has_save"] is True
    assert check["conflicts"][0]["incoming_has_save"] is False
    assert ok, msg
    assert stats["replaced"] == 1
    assert _tree(card / "Games") == {
        "Kart PT-BR.nds": src.read_bytes(),
        "Kart PT-BR.sav": b"PROGRESSO",
        "Kart PT-BR.cht": b"CHEAT",
    }
    assert not (tmp_path / "cache" / "saves_backup").exists()


def test_replace_with_new_save_backs_up_old_one_on_host(card, tmp_path):
    _kart(card / "Games" / "Kart.nds")
    (card / "Games" / "Kart.sav").write_bytes(b"ANTIGO")
    src = _kart(tmp_path / "host" / "Kart.nds", b"\x22" * 512)
    (tmp_path / "host" / "Kart.sav").write_bytes(b"NOVO")
    logs = []
    check, (ok, msg, _stats) = _replace_all(card, [str(src)], logs.append)
    assert check["conflicts"][0]["incoming_has_save"] is True
    assert ok, msg
    assert _tree(card / "Games") == {"Kart.nds": src.read_bytes(), "Kart.sav": b"NOVO"}
    saved = list((tmp_path / "cache" / "saves_backup").glob("dspico_replace_*/Kart.sav"))
    assert [p.read_bytes() for p in saved] == [b"ANTIGO"]
    assert any("guardado em" in line for line in logs)


def test_failed_replace_puts_game_and_saves_back(card, tmp_path, monkeypatch):
    _kart(card / "Games" / "Kart.nds")
    (card / "Games" / "Kart.sav").write_bytes(b"ANTIGO")
    before = _tree(card)
    src = _kart(tmp_path / "host" / "Kart.nds", b"\x22" * 512)
    (tmp_path / "host" / "Kart.sav").write_bytes(b"NOVO")
    real = dspico.copy_fast

    def full(s, d, *a, **k):
        if s == str(tmp_path / "host" / "Kart.sav"):
            raise OSError(28, "No space left on device")
        return real(s, d, *a, **k)

    monkeypatch.setattr(dspico, "copy_fast", full)
    _check, (ok, _msg, stats) = _replace_all(card, [str(src)])
    assert not ok and stats["copied"] == 0 and stats["replaced"] == 0
    assert [i["status"] for i in stats["items"]] == ["failed"]
    assert _tree(card) == before


def test_unrestored_original_survives_batch_cleanup(card, tmp_path, monkeypatch):
    """Se nem o rollback devolve a ROM antiga, o .bak_import é a única cópia dela."""
    old = _kart(card / "Games" / "Kart.nds")
    original = old.read_bytes()
    src = _kart(tmp_path / "host" / "Kart.nds", b"\x22" * 512)
    real = os.replace
    gone = []

    def flaky(s, d):
        if str(s).endswith(".bak_import") or gone and str(d).endswith("Kart.nds"):
            gone.append(1)
            raise OSError(5, "I/O error")
        if str(d).endswith(".bak_import"):
            gone.append(1)
        return real(s, d)

    monkeypatch.setattr(dspico.os, "replace", flaky)
    _check, (ok, msg, _stats) = _replace_all(card, [str(src)])
    assert not ok and "Kart.nds.bak_import" in msg
    assert (card / "Games" / "Kart.nds.bak_import").read_bytes() == original


def test_old_roms_stay_until_the_end_of_the_batch(card, tmp_path, monkeypatch):
    _kart(card / "Games" / "Kart.nds")
    (card / "Games" / "Tetris.gb").write_bytes(b"GB")
    a = _kart(tmp_path / "host" / "Kart.nds", b"\x22" * 512)
    b = tmp_path / "host" / "Tetris.gb"
    b.write_bytes(b"GB-NOVO")
    seen = []
    monkeypatch.setattr(
        dspico, "sync_volume",
        lambda *_a: seen.append(sorted(p.name for p in card.rglob("*.bak_import"))),
    )
    _check, (ok, msg, _stats) = _replace_all(card, [str(a), str(b)])
    assert ok, msg
    assert seen[0] == ["Kart.nds.bak_import", "Tetris.gb.bak_import"]
    assert not list(card.rglob("*.bak_import"))


def test_two_files_of_same_game_do_not_erase_each_other(card, tmp_path):
    _kart(card / "Games" / "Kart.nds")
    original = _kart(tmp_path / "host" / "Kart.nds", b"\x11" * 512)
    hack = _kart(tmp_path / "host" / "Kart Hack.nds", b"\x22" * 512)
    _check, (ok, msg, stats) = _replace_all(card, [str(original), str(hack)])
    assert ok, msg
    assert stats["copied"] == 2 and stats["replaced"] == 1
    assert _tree(card / "Games") == {
        "Kart.nds": original.read_bytes(), "Kart Hack.nds": hack.read_bytes(),
    }


def test_keep_both_gives_the_save_the_final_name(card, tmp_path):
    old = _kart(card / "Games" / "Kart.nds")
    (card / "Games" / "Kart.sav").write_bytes(b"ANTIGO")
    before = old.read_bytes()
    src = _kart(tmp_path / "host" / "Kart.nds", b"\x22" * 512)
    (tmp_path / "host" / "Kart.sav").write_bytes(b"NOVO")
    ok, msg, _stats = dspico.import_dspico_games(str(card), [str(src)])
    assert ok, msg
    assert _tree(card / "Games") == {
        "Kart.nds": before, "Kart.sav": b"ANTIGO",
        "Kart_2.nds": src.read_bytes(), "Kart_2.sav": b"NOVO",
    }


def test_replace_does_not_take_save_shared_with_other_system(card, tmp_path):
    _kart(card / "Games" / "Kart.nds")
    (card / "Games" / "Kart.gba").write_bytes(b"GBA")
    (card / "Games" / "Kart.sav").write_bytes(b"DE QUEM?")
    src = _kart(tmp_path / "host" / "Kart PT.nds", b"\x22" * 512)
    logs = []
    _check, (ok, msg, _stats) = _replace_all(card, [str(src)], logs.append)
    assert ok, msg
    assert (card / "Games" / "Kart.sav").read_bytes() == b"DE QUEM?"
    assert any("também serve a outro jogo" in line for line in logs)


def test_organize_pairs_saves_by_original_name(card):
    """O save de «Foo» não vai para «Foo [x]», que só fica com esse nome depois de limpo."""
    games = card / "Games"
    (games / "Foo [x].gba").write_bytes(b"ROM X")
    (games / "Foo [x].sav").write_bytes(b"SAVE X")
    (games / "Foo.gba").write_bytes(b"ROM FOO")
    (games / "Foo.sav").write_bytes(b"SAVE FOO")
    ok, msg, _stats = dspico.organize_dspico_sd(str(card), layout="platform")
    assert ok, msg
    tree = _tree(games)
    pairs = {tree[k]: tree[k.replace(".gba", ".sav")] for k in tree if k.endswith(".gba")}
    assert pairs == {b"ROM X": b"SAVE X", b"ROM FOO": b"SAVE FOO"}


def test_organize_leaves_ambiguous_sav_and_warns(card):
    games = card / "Games"
    _kart(games / "Kart.nds")
    (games / "Kart.gb").write_bytes(b"GB")
    (games / "Kart.sav").write_bytes(b"SAVE")
    (games / "Kart.ys0").write_bytes(b"ESTADO GB")
    logs = []
    ok, msg, stats = dspico.organize_dspico_sd(
        str(card), layout="platform", log_callback=logs.append
    )
    assert ok, msg
    assert (games / "Kart.sav").read_bytes() == b"SAVE"
    assert (games / "gb" / "Kart.ys0").read_bytes() == b"ESTADO GB"
    assert stats["ambiguous_saves"] == 1
    assert any("mais de um sistema" in line for line in logs)


def test_organize_finds_save_in_saves_subfolder(card):
    from tests.conftest import make_nds

    nds = card / "roms" / "nds"
    (nds / "saves").mkdir(parents=True)
    make_nds(str(nds / "Pearl.nds"), title=b"POKEMON PEAR", code=b"APAE", maker=b"01")
    (nds / "saves" / "Pearl.sav").write_bytes(b"SAVE")
    ok, msg, _stats = dspico.organize_dspico_sd(str(card), layout="games")
    assert ok, msg
    rom = next((card / "Games").glob("*.nds"))
    assert rom.with_suffix(".sav").read_bytes() == b"SAVE"


def test_organize_quarantines_extras_and_deletes_only_os_junk(card):
    sub = card / "Games" / "RPG"
    sub.mkdir()
    for name in ("capa.jpg", "guia.txt", "._capa.jpg", ".DS_Store", "Thumbs.db", "desktop.ini"):
        (sub / name).write_bytes(name.encode())
    ok, msg, stats = dspico.organize_dspico_sd(str(card), layout="games")
    assert ok, msg
    assert stats["junk"] == 4 and stats["extras"] == 2
    assert _tree(card / stats["quarantine"] / "Games_extras") == {
        "RPG/capa.jpg": b"capa.jpg", "RPG/guia.txt": b"guia.txt",
    }
    assert not sub.exists()


def test_organize_cancel_stops_between_games(card, monkeypatch):
    from core import progress

    for name in ("A", "B"):
        (card / f"{name}.gba").write_bytes(name.encode())
        (card / f"{name}.sav").write_bytes(b"S" + name.encode())
    (card / "_nds").mkdir()
    real = dspico._safe_move

    def move(src, dst):
        progress.request_cancel()
        return real(src, dst)

    monkeypatch.setattr(dspico, "_safe_move", move)
    progress.begin_operation("teste")
    try:
        ok, msg, stats = dspico.organize_dspico_sd(str(card), layout="games")
    finally:
        progress.end_operation()
    assert not ok and "cancelada" in msg
    assert stats["cancelled"] is True and stats["organized"] == 1
    assert _tree(card / "Games") == {"A.gba": b"A", "A.sav": b"SA"}
    assert (card / "B.gba").is_file() and (card / "B.sav").is_file()
    assert (card / "_nds").is_dir()


def test_duplicate_groups_tell_exact_copies_from_variants(card):
    games = card / "Games"
    _kart(games / "Kart.nds")
    _kart(games / "RPG" / "Kart copia.nds")
    (games / "Kart.sav").write_bytes(b"S")
    (group,) = dspico.find_duplicate_dspico_games(str(card))["groups"]
    assert group["kind"] == "exact"
    by_name = {i["filename"]: i for i in group["items"]}
    assert by_name["Kart.nds"]["has_save"] is True
    assert by_name["Kart copia.nds"]["has_save"] is False
    digest = by_name["Kart.nds"]["sha256"]
    assert len(digest) == 64 and group["exact_hashes"] == [digest]

    _kart(games / "Kart PT.nds", b"\x33" * 100)
    dspico.invalidate_dspico_library_caches()
    (group,) = dspico.find_duplicate_dspico_games(str(card))["groups"]
    assert group["kind"] == "variant" and group["exact_hashes"] == [digest]


# --- Instalação do pacote ----------------------------------------------------


@pytest.fixture
def package(tmp_path, monkeypatch):
    launcher, loader = tmp_path / "launcher.zip", tmp_path / "loader.zip"
    with zipfile.ZipFile(launcher, "w") as zf:
        zf.writestr("LAUNCHER.nds", "NOVO")
        zf.writestr("_pico/themes/a/theme.json", "NOVO")
        zf.writestr("_pico/themes/b/theme.json", "NOVO")
    with zipfile.ZipFile(loader, "w") as zf:
        for name in ("picoLoader7.bin", "picoLoader9.bin", "aplist.bin", "savelist.bin"):
            zf.writestr(name, "NOVO")
    paths = {"pico_launcher": str(launcher), "pico_loader_dspico": str(loader)}
    monkeypatch.setattr(dspico, "ensure_cached", lambda key, *_a: paths[key])


@pytest.mark.parametrize("failure", ["copy", "markers"])
def test_package_install_failure_restores_every_file(card, package, monkeypatch, failure):
    theme = card / "_pico" / "themes" / "a" / "theme.json"
    theme.parent.mkdir(parents=True)
    theme.write_bytes(b"DO USUARIO")
    before = _tree(card)
    if failure == "copy":
        real = dspico.copy_verified

        def full(src, dst, **k):
            if dst.endswith(os.path.join("b", "theme.json")):
                raise OSError(28, "No space left on device")
            return real(src, dst, **k)

        monkeypatch.setattr(dspico, "copy_verified", full)
    else:
        real_ok = dspico.dspico_markers_ok
        monkeypatch.setattr(
            dspico, "dspico_markers_ok", lambda p: p != str(card) and real_ok(p)
        )
    ok, _msg = dspico.install_dspico_package(str(card))
    assert not ok
    assert _tree(card) == before
    assert not (card / "_pico" / "themes" / "b").exists()


def test_package_install_is_not_cancellable_and_leaves_no_backups(card, package, monkeypatch):
    from core import progress

    seen = []
    monkeypatch.setattr(progress, "emit_progress", seen.append)
    ok, msg = dspico.install_dspico_package(str(card))
    assert ok, msg
    assert (card / "_picoboot.nds").read_bytes() == b"NOVO"
    assert not list(card.rglob("*.bak_install*"))
    assert seen and all(not p.get("cancellable") for p in seen)
