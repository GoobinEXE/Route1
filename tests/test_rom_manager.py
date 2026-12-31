"""Testes do gerenciador de ROMs (listar / importar / remover)."""

import os

import pytest

from core import rom_manager
from core.sdio import copy_fast
from tests.conftest import make_nds


@pytest.fixture(autouse=True)
def saves_backup(tmp_path, monkeypatch):
    """Substituir um jogo guarda o save antigo no computador: aqui, numa pasta temporária."""
    folder = tmp_path / "saves_backup"
    monkeypatch.setattr(rom_manager, "default_saves_backup_dir", lambda: str(folder))
    return folder


def _set_save_location(sd, value):
    folder = sd / "_nds" / "TWiLightMenu"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "settings.ini").write_text(
        f"[SRLOADER]\nTHEME = 0\nSAVE_LOCATION = {value}\n", encoding="utf-8"
    )


def _kart(path, fill=0):
    """ROM de Mario Kart DS; ``fill`` muda o conteúdo sem mudar o código do jogo."""
    path.parent.mkdir(parents=True, exist_ok=True)
    make_nds(
        path, title=b"MARIOKARTDS", code=b"AMCE", maker=b"01", payload=bytes([fill]) * 2048
    )
    return path


def _put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _files(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def _replace_all(sd, paths, log=None):
    paths = [str(p) for p in paths]
    check = rom_manager.check_rom_import_conflicts(str(sd), paths)
    assert check["success"], check
    return check, rom_manager.import_roms(
        str(sd),
        paths,
        log_callback=log,
        conflict_resolutions={c["conflict_id"]: "replace" for c in check["conflicts"]},
    )


def test_copy_fast_size_match(tmp_path):
    src = tmp_path / "a.bin"
    src.write_bytes(b"hello-rom-data" * 100)
    dst = tmp_path / "out" / "a.bin"
    n = copy_fast(str(src), str(dst))
    assert n == src.stat().st_size
    assert dst.read_bytes() == src.read_bytes()
    assert not (tmp_path / "out" / "a.bin.partial").exists()


def test_list_roms_and_sidecars(fake_sd):
    nds = fake_sd / "roms" / "nds"
    nds.mkdir(parents=True)
    make_nds(nds / "Kart.nds", title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    (nds / "Kart.sav").write_bytes(b"save")
    (nds / "Kart.sha1").write_text("abc")

    data = rom_manager.list_roms(str(fake_sd))
    assert data["success"]
    assert data["count"] == 1
    item = data["roms"][0]
    assert item["platform"] == "nds"
    assert item["has_save"] is True
    assert item["game_code"] == "AMCE"
    assert any(s["ext"] == ".sav" for s in item["sidecars"])


def test_import_roms_fast(fake_sd, tmp_path):
    src = tmp_path / "Pearl.nds"
    make_nds(src, title=b"POKEMON P", code=b"APAE", maker=b"01")
    (tmp_path / "Pearl.sav").write_bytes(b"pearl-save")

    ok, msg, stats = rom_manager.import_roms(
        str(fake_sd), [str(src)], layout="console"
    )
    assert ok, msg
    assert stats["imported"] == 1
    assert stats["saves"] == 1
    assert list((fake_sd / "roms" / "nds").glob("*.nds"))
    assert list((fake_sd / "roms" / "nds" / "saves").glob("*.sav"))


def test_import_layout_both(fake_sd, tmp_path):
    src = tmp_path / "Pearl.nds"
    make_nds(src, title=b"POKEMON P", code=b"APAE", maker=b"01")
    ok, msg, _ = rom_manager.import_roms(str(fake_sd), [str(src)], layout="both")
    assert ok, msg
    assert list((fake_sd / "roms" / "nds" / "Pokemon").glob("*.nds"))


def test_delete_roms_with_save_delete(fake_sd):
    nds = fake_sd / "roms" / "nds"
    nds.mkdir(parents=True)
    make_nds(nds / "Kart.nds", title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    (nds / "Kart.sav").write_bytes(b"save")
    (nds / "Kart.nds.partial").write_bytes(b"ghost")

    ok, msg, stats = rom_manager.delete_roms(
        str(fake_sd), ["nds/Kart.nds"], save_mode="delete"
    )
    assert ok, msg
    assert stats["deleted"] == 1
    assert stats["saves_deleted"] == 1
    assert not (nds / "Kart.nds").exists()
    assert not (nds / "Kart.sav").exists()


def test_delete_roms_keep_saves(fake_sd):
    nds = fake_sd / "roms" / "nds"
    nds.mkdir(parents=True)
    make_nds(nds / "Kart.nds", title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    (nds / "Kart.sav").write_bytes(b"save")

    ok, msg, stats = rom_manager.delete_roms(
        str(fake_sd), ["nds/Kart.nds"], save_mode="keep"
    )
    assert ok, msg
    assert stats["saves_kept"] == 1
    assert not (nds / "Kart.nds").exists()
    assert list((fake_sd / "roms" / "saves").glob("*.sav"))


def test_delete_roms_backup_saves(fake_sd, tmp_path):
    nds = fake_sd / "roms" / "nds"
    nds.mkdir(parents=True)
    make_nds(nds / "Kart.nds", title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    (nds / "Kart.sav").write_bytes(b"save-data")
    backup = tmp_path / "bak"

    ok, msg, stats = rom_manager.delete_roms(
        str(fake_sd),
        ["nds/Kart.nds"],
        save_mode="backup",
        backup_dir=str(backup),
    )
    assert ok, msg
    assert stats["saves_backed"] == 1
    assert not (nds / "Kart.sav").exists()
    backed = list(backup.rglob("*.sav"))
    assert backed
    assert backed[0].read_bytes() == b"save-data"


def test_path_traversal_rejected(fake_sd):
    assert rom_manager._resolve_under_roms(str(fake_sd), "../boot.nds") is None
    assert rom_manager._resolve_under_roms(str(fake_sd), "nds/../../etc/passwd") is None


def test_normalize_save_mode():
    assert rom_manager.normalize_save_mode("keep_on_sd") == "keep"
    assert rom_manager.normalize_save_mode("nope") is None


def test_list_rom_dir_and_tree(fake_sd):
    nds = fake_sd / "roms" / "nds" / "Pokemon"
    nds.mkdir(parents=True)
    make_nds(nds / "Pearl.nds", title=b"POKEMON P", code=b"APAE", maker=b"01")

    root = rom_manager.list_rom_dir(str(fake_sd), "")
    assert root["success"]
    assert any(d["name"] == "nds" for d in root["dirs"])

    sub = rom_manager.list_rom_dir(str(fake_sd), "nds/Pokemon")
    assert sub["success"]
    assert len(sub["files"]) == 1
    assert sub["files"][0]["game_code"] == "APAE"

    tree = rom_manager.list_rom_tree(str(fake_sd))
    assert tree["success"]
    assert tree["tree"][0]["name"] == "roms"
    assert any(c["name"] == "nds" for c in tree["tree"][0]["children"])

    browse = rom_manager.browse_roms(str(fake_sd), "nds/Pokemon")
    assert browse["success"]
    assert len(browse["files"]) == 1
    assert browse["tree"][0]["name"] == "roms"


def test_mkdir_rom_dir(fake_sd):
    ok, msg, stats = rom_manager.mkdir_rom_dir(str(fake_sd), "", "Custom")
    assert ok, msg
    assert (fake_sd / "roms" / "Custom").is_dir()
    assert stats["rel_path"] == "Custom"


def test_move_roms_with_save(fake_sd):
    src = fake_sd / "roms" / "nds"
    src.mkdir(parents=True)
    make_nds(src / "Kart.nds", title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    (src / "Kart.sav").write_bytes(b"save")
    dest = fake_sd / "roms" / "Mario"
    dest.mkdir(parents=True)

    ok, msg, stats = rom_manager.move_roms(
        str(fake_sd), ["nds/Kart.nds"], dest_rel_dir="Mario"
    )
    assert ok, msg
    assert stats["moved"] == 1
    assert list(dest.glob("*.nds"))
    assert list((dest / "saves").glob("*.sav"))
    assert not (src / "Kart.nds").exists()


def test_move_roms_rejects_traversal(fake_sd):
    ok, msg, _ = rom_manager.move_roms(
        str(fake_sd), ["nds/x.nds"], dest_rel_dir="../etc"
    )
    assert not ok


def test_import_with_dest_rel_dir(fake_sd, tmp_path):
    (fake_sd / "roms" / "Inbox").mkdir(parents=True)
    src = tmp_path / "Game.nds"
    make_nds(src, title=b"TESTGAME", code=b"AMCE", maker=b"01")
    ok, msg, stats = rom_manager.import_roms(
        str(fake_sd), [str(src)], layout="console", dest_rel_dir="Inbox"
    )
    assert ok, msg
    assert stats["imported"] == 1
    assert list((fake_sd / "roms" / "Inbox").glob("*.nds"))
    assert not list((fake_sd / "roms" / "nds").glob("*.nds"))


def _tiny_png(path):
    """PNG 1×1 mínimo válido."""
    import struct
    import zlib

    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = b"\x00" + bytes((0, 128, 255, 255))
    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(data)


def test_rom_details_and_boxart_tid(fake_sd, tmp_path):
    nds = fake_sd / "roms" / "nds"
    nds.mkdir(parents=True)
    make_nds(nds / "Kart.nds", title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    box = fake_sd / "_nds" / "TWiLightMenu" / "boxart"
    box.mkdir(parents=True)
    _tiny_png(box / "AMCE.png")

    data = rom_manager.rom_details(str(fake_sd), "nds/Kart.nds")
    assert data["success"], data.get("error")
    assert data["rom"]["game_code"] == "AMCE"
    assert data["boxart"] and data["boxart"].startswith("data:image/png")
    assert data["run_info"]["title"]
    assert "nds-bootstrap" in " ".join(data["run_info"]["requirements"])


def test_rom_details_filename_boxart_gba(fake_sd):
    gba = fake_sd / "roms" / "gba"
    gba.mkdir(parents=True)
    (gba / "Minish.gba").write_bytes(b"GBA" * 20)
    box = fake_sd / "_nds" / "TWiLightMenu" / "boxart"
    box.mkdir(parents=True)
    _tiny_png(box / "Minish.gba.png")

    data = rom_manager.rom_details(str(fake_sd), "gba/Minish.gba")
    assert data["success"], data.get("error")
    assert data["rom"]["platform"] == "gba"
    assert data["boxart"]
    assert "GBARunner" in data["run_info"]["body"] or "GBARunner" in " ".join(
        data["run_info"]["requirements"]
    )


def test_set_rom_artwork_boxart_and_icon(fake_sd, tmp_path):
    nds = fake_sd / "roms" / "nds"
    nds.mkdir(parents=True)
    make_nds(nds / "Kart.nds", title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    png = tmp_path / "art.png"
    _tiny_png(png)

    ok, msg, stats = rom_manager.set_rom_artwork(
        str(fake_sd), "nds/Kart.nds", "boxart", str(png)
    )
    assert ok, msg
    dest = fake_sd / "_nds" / "TWiLightMenu" / "boxart" / "AMCE.png"
    assert dest.is_file()
    assert stats.get("preview")
    from core.pico_bmp import decode_png_rgba

    bw, bh, _ = decode_png_rgba(dest.read_bytes())
    assert (bw, bh) == (128, 115)

    ok, msg, stats = rom_manager.set_rom_artwork(
        str(fake_sd), "nds/Kart.nds", "icon", str(png)
    )
    assert ok, msg
    icon = fake_sd / "_nds" / "TWiLightMenu" / "icons" / "Kart.nds.png"
    assert icon.is_file()
    iw, ih, _ = decode_png_rgba(icon.read_bytes())
    assert (iw, ih) == (32, 32)

    details = rom_manager.rom_details(str(fake_sd), "nds/Kart.nds")
    assert details["custom_icon"]
    assert details["boxart"]


def test_set_rom_artwork_rejects_non_png(fake_sd, tmp_path):
    nds = fake_sd / "roms" / "nds"
    nds.mkdir(parents=True)
    make_nds(nds / "Kart.nds", title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    bad = tmp_path / "x.jpg"
    bad.write_bytes(b"not-a-png")
    ok, msg, _ = rom_manager.set_rom_artwork(
        str(fake_sd), "nds/Kart.nds", "boxart", str(bad)
    )
    assert not ok
    assert "PNG" in msg or "BMP" in msg


def test_set_rom_artwork_accepts_bmp(fake_sd, tmp_path):
    import struct

    nds = fake_sd / "roms" / "nds"
    nds.mkdir(parents=True)
    make_nds(nds / "Kart.nds", title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    bmp = tmp_path / "art.bmp"
    w, h = 2, 2
    row = b"\x00\x80\xff" * w + b"\x00\x00"  # BGR + pad
    pixels = row * h
    off = 54
    size = off + len(pixels)
    bmp.write_bytes(
        struct.pack("<2sIHHI", b"BM", size, 0, 0, off)
        + struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, len(pixels), 0, 0, 0, 0)
        + pixels
    )
    ok, msg, _ = rom_manager.set_rom_artwork(
        str(fake_sd), "nds/Kart.nds", "boxart", str(bmp)
    )
    assert ok, msg
    dest = fake_sd / "_nds" / "TWiLightMenu" / "boxart" / "AMCE.png"
    assert dest.is_file()
    assert dest.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_set_rom_artwork_rejects_traversal(fake_sd, tmp_path):
    png = tmp_path / "art.png"
    _tiny_png(png)
    ok, msg, _ = rom_manager.set_rom_artwork(
        str(fake_sd), "../boot.nds", "boxart", str(png)
    )
    assert not ok


def test_find_duplicate_roms_by_game_code(fake_sd):
    nds = fake_sd / "roms" / "nds"
    nds.mkdir(parents=True)
    make_nds(nds / "Kart.nds", title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    make_nds(nds / "Kart (2).nds", title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")
    make_nds(nds / "Other.nds", title=b"OTHERGAME", code=b"BBBB", maker=b"01")

    data = rom_manager.find_duplicate_roms(str(fake_sd))
    assert data["success"]
    assert data["count"] == 1
    group = data["groups"][0]
    assert group["key"] == "tid:AMCE"
    assert len(group["items"]) == 2


def test_find_duplicate_roms_gba_by_name(fake_sd):
    gba = fake_sd / "roms" / "gba"
    gba.mkdir(parents=True)
    (gba / "Minish.gba").write_bytes(b"GBA-ROM-A" * 20)
    (gba / "Minish (2).gba").write_bytes(b"GBA-ROM-B" * 20)

    data = rom_manager.find_duplicate_roms(str(fake_sd))
    assert data["success"]
    assert data["count"] == 1
    assert data["groups"][0]["key"].startswith("name:gba:")
    assert len(data["groups"][0]["items"]) == 2


def test_check_and_import_conflict_resolutions(fake_sd, tmp_path):
    nds = fake_sd / "roms" / "nds"
    nds.mkdir(parents=True)
    make_nds(nds / "Kart.nds", title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")

    src = tmp_path / "NewKart.nds"
    make_nds(src, title=b"MARIOKARTDS", code=b"AMCE", maker=b"01")

    check = rom_manager.check_rom_import_conflicts(
        str(fake_sd), [str(src)], layout="console"
    )
    assert check["success"]
    assert check["has_conflicts"]
    assert len(check["conflicts"]) == 1
    cid = check["conflicts"][0]["conflict_id"]
    assert cid.startswith("tid:AMCE|")

    ok, msg, stats = rom_manager.import_roms(
        str(fake_sd),
        [str(src)],
        layout="console",
        conflict_resolutions={cid: "skip"},
    )
    assert ok, msg
    assert stats["imported"] == 0
    assert stats["skipped"] >= 1
    assert len(list(nds.glob("*.nds"))) == 1

    ok, msg, stats = rom_manager.import_roms(
        str(fake_sd),
        [str(src)],
        layout="console",
        conflict_resolutions={cid: "keep_both"},
    )
    assert ok, msg
    assert stats["imported"] == 1
    assert len(list(nds.glob("*.nds"))) == 2

    for p in nds.glob("*.nds"):
        p.unlink()
    make_nds(
        nds / "Kart.nds",
        title=b"MARIOKARTDS",
        code=b"AMCE",
        maker=b"01",
        payload=b"\x00" * 100,
    )
    old_size = (nds / "Kart.nds").stat().st_size
    src2 = tmp_path / "Bigger.nds"
    make_nds(
        src2,
        title=b"MARIOKARTDS",
        code=b"AMCE",
        maker=b"01",
        payload=b"\x11" * 4096,
    )
    check2 = rom_manager.check_rom_import_conflicts(
        str(fake_sd), [str(src2)], layout="console"
    )
    cid2 = check2["conflicts"][0]["conflict_id"]
    ok, msg, stats = rom_manager.import_roms(
        str(fake_sd),
        [str(src2)],
        layout="console",
        conflict_resolutions={cid2: "replace"},
    )
    assert ok, msg
    assert stats["imported"] == 1
    assert stats.get("replaced", 0) >= 1
    files = list(nds.glob("*.nds"))
    assert len(files) == 1
    assert files[0].stat().st_size > old_size


def test_normalize_conflict_resolutions_rejects_bad():
    assert rom_manager.normalize_conflict_resolutions(None) == {}
    assert rom_manager.normalize_conflict_resolutions({"a": "skip"}) == {"a": "skip"}
    assert rom_manager.normalize_conflict_resolutions({"a": "nope"}) is None
    assert rom_manager.normalize_conflict_resolutions("x") is None


# --- Pasta de saves do TWiLight (SAVE_LOCATION) ---


@pytest.mark.parametrize(
    "location, expected",
    [(None, "nds/saves"), (0, "nds/saves"), (1, "nds"), (2, "saves")],
)
def test_import_puts_save_where_save_location_says(fake_sd, tmp_path, location, expected):
    if location is not None:
        _set_save_location(fake_sd, location)
    src = _kart(tmp_path / "pc" / "Kart.nds")
    _put(tmp_path / "pc" / "Kart.sav", b"save")

    ok, msg, stats = rom_manager.import_roms(str(fake_sd), [str(src)])
    assert ok, msg
    assert stats["saves"] == 1
    rom = next((fake_sd / "roms" / "nds").glob("*.nds"))
    assert [p.relative_to(fake_sd / "roms").as_posix() for p in fake_sd.rglob("*.sav")] == [
        f"{expected}/{rom.stem}.sav"
    ]


def test_import_retro_and_gba_saves_stay_beside_the_rom(fake_sd, tmp_path):
    pc = tmp_path / "pc"
    srcs = []
    for name in ("Minish.gba", "Zelda DX.gbc", "Bonk.pce"):
        srcs.append(str(_put(pc / name, b"ROM" + name.encode() * 20)))
        _put((pc / name).with_suffix(".sav"), name.encode())
    _put(pc / "Zelda DX.yss", b"state")

    ok, msg, _ = rom_manager.import_roms(str(fake_sd), srcs)
    assert ok, msg
    roms = fake_sd / "roms"
    for folder, name in (("gba", "Minish.gba"), ("gbc", "Zelda DX.gbc"), ("tg16", "Bonk.pce")):
        assert [p.read_bytes() for p in (roms / folder).glob("*.sav")] == [name.encode()]
        assert not (roms / folder / "saves").exists()
    assert list((roms / "gbc").glob("*.yss"))


def test_list_and_details_see_save_in_saves_folder(fake_sd):
    nds = fake_sd / "roms" / "nds"
    _kart(nds / "Kart.nds")
    _put(nds / "saves" / "Kart.sav", b"save")
    _put(nds / "saves" / "Outro.sav", b"alheio")

    item = rom_manager.list_roms(str(fake_sd))["roms"][0]
    assert item["has_save"] is True
    assert [s["rel_path"] for s in item["sidecars"]] == ["nds/saves/Kart.sav"]
    assert rom_manager.list_rom_dir(str(fake_sd), "nds")["files"][0]["has_save"] is True


def test_rom_at_roms_root_only_takes_its_own_save(fake_sd):
    roms = fake_sd / "roms"
    _kart(roms / "Kart.nds")
    _put(roms / "saves" / "Kart.sav", b"save")
    _put(roms / "saves" / "Outro.sav", b"alheio")

    side = rom_manager._find_sidecars(str(roms / "Kart.nds"), str(roms))
    assert [s["rel_path"] for s in side] == ["saves/Kart.sav"]

    ok, msg, _ = rom_manager.delete_roms(str(fake_sd), ["Kart.nds"], save_mode="delete")
    assert ok, msg
    assert _files(roms) == ["saves/Outro.sav"]


def test_move_roms_takes_saves_folder_along(fake_sd):
    roms = fake_sd / "roms"
    _kart(roms / "nds" / "Kart.nds")
    _put(roms / "nds" / "saves" / "Kart.sav", b"save")
    _put(roms / "nds" / "saves" / "Outro.sav", b"alheio")
    _put(roms / "nds" / "Kart.cht", b"cheat")
    (roms / "Mario").mkdir()

    ok, msg, stats = rom_manager.move_roms(str(fake_sd), ["nds/Kart.nds"], "Mario")
    assert ok, msg
    assert (stats["moved"], stats["sidecars"]) == (1, 2)
    assert _files(roms) == [
        "Mario/Kart.cht",
        "Mario/Kart.nds",
        "Mario/saves/Kart.sav",
        "nds/saves/Outro.sav",
    ]


def test_move_roms_respects_save_beside_rom_and_drops_empty_saves(fake_sd):
    _set_save_location(fake_sd, 1)
    roms = fake_sd / "roms"
    _kart(roms / "A" / "Kart.nds")
    _put(roms / "A" / "Kart.sav", b"save")
    _kart(roms / "B" / "Kart2.nds")
    _put(roms / "B" / "saves" / "Kart2.sav", b"save2")
    (roms / "Mario").mkdir()

    ok, msg, _ = rom_manager.move_roms(str(fake_sd), ["A/Kart.nds", "B/Kart2.nds"], "Mario")
    assert ok, msg
    assert _files(roms) == [
        "Mario/Kart.nds",
        "Mario/Kart.sav",
        "Mario/Kart2.nds",
        "Mario/saves/Kart2.sav",
    ]
    assert not (roms / "A").exists()
    assert not (roms / "B").exists()


def test_move_roms_keeps_retro_saves_and_states_beside_the_rom(fake_sd):
    roms = fake_sd / "roms"
    for name in ("Zelda.gbc", "Zelda.sav", "Zelda.yss", "Zelda.ys0"):
        _put(roms / "gbc" / name, name.encode())
    (roms / "Zelda").mkdir()

    ok, msg, _ = rom_manager.move_roms(str(fake_sd), ["gbc/Zelda.gbc"], "Zelda")
    assert ok, msg
    assert _files(roms) == [f"Zelda/Zelda.{e}" for e in ("gbc", "sav", "ys0", "yss")]


def test_move_roms_leaves_shared_save_and_says_so(fake_sd):
    """.nds e .smc de mesmo nome na pasta: o .sav pode ser de qualquer um dos dois."""
    roms = fake_sd / "roms"
    _kart(roms / "Mix" / "Jogo.nds")
    _put(roms / "Mix" / "Jogo.smc", b"SNES" * 50)
    _put(roms / "Mix" / "Jogo.sav", b"?")
    (roms / "Mario").mkdir()
    logs = []

    ok, msg, _ = rom_manager.move_roms(
        str(fake_sd), ["Mix/Jogo.nds"], "Mario", log_callback=logs.append
    )
    assert ok, msg
    assert _files(roms) == ["Mario/Jogo.nds", "Mix/Jogo.sav", "Mix/Jogo.smc"]
    assert any("Jogo.sav" in line and "ficou onde estava" in line for line in logs)


def test_delete_roms_backup_from_saves_folder(fake_sd, tmp_path):
    nds = fake_sd / "roms" / "nds"
    _kart(nds / "Kart.nds")
    _put(nds / "saves" / "Kart.sav", b"save-data")
    backup = tmp_path / "bak"

    ok, msg, stats = rom_manager.delete_roms(
        str(fake_sd), ["nds/Kart.nds"], save_mode="backup", backup_dir=str(backup)
    )
    assert ok, msg
    assert stats["saves_backed"] == 1
    assert [p.read_bytes() for p in backup.rglob("*.sav")] == [b"save-data"]
    assert not (nds / "saves").exists()
    assert msg.startswith("1 jogo removido; 1 save copiado para o computador")


def test_delete_roms_keep_does_not_rename_save_already_in_place(fake_sd):
    roms = fake_sd / "roms"
    _kart(roms / "nds" / "Kart.nds")
    _put(roms / "saves" / "Kart.sav", b"save")

    ok, msg, stats = rom_manager.delete_roms(str(fake_sd), ["nds/Kart.nds"], save_mode="keep")
    assert ok, msg
    assert stats["saves_kept"] == 1
    assert _files(roms) == ["saves/Kart.sav"]


# --- Substituição, rollback por jogo e lote com o mesmo código ---


def test_conflicts_tell_which_side_has_a_save(fake_sd, tmp_path):
    nds = fake_sd / "roms" / "nds"
    _kart(nds / "Kart.nds")
    src = _kart(tmp_path / "pc" / "Novo.nds", 1)

    def flags():
        c = rom_manager.check_rom_import_conflicts(str(fake_sd), [str(src)])["conflicts"][0]
        return c["existing_has_save"], c["incoming_has_save"]

    assert flags() == (False, False)
    _put(nds / "saves" / "Kart.sav", b"velho")
    assert flags() == (True, False)
    _put(tmp_path / "pc" / "Novo.sav", b"novo")
    assert flags() == (True, True)


@pytest.mark.parametrize("old_save", ["Antigo.sav", "saves/Antigo.sav"])
def test_replace_without_new_save_keeps_the_old_one(fake_sd, tmp_path, saves_backup, old_save):
    nds = fake_sd / "roms" / "nds"
    _kart(nds / "Antigo.nds")
    _put(nds / old_save, b"progresso")
    _put(nds / "Antigo.cht", b"cheat")
    _put(nds / "Antigo.sha1", b"hash da ROM antiga")
    src = _kart(tmp_path / "pc" / "Kart PT-BR.nds", 7)

    _check, (ok, msg, stats) = _replace_all(fake_sd, [src])
    assert ok, msg
    assert stats["replaced"] == 1
    rom = next(nds.glob("*.nds"))
    assert rom.read_bytes() == src.read_bytes()
    assert rom.stem != "Antigo"
    assert _files(nds) == sorted(
        [rom.name, f"{rom.stem}.cht", f"saves/{rom.stem}.sav"]
    )
    assert (nds / "saves" / f"{rom.stem}.sav").read_bytes() == b"progresso"
    assert not saves_backup.exists()


def test_replace_with_new_save_backs_up_the_old_one(fake_sd, tmp_path, saves_backup):
    nds = fake_sd / "roms" / "nds"
    _kart(nds / "Antigo.nds")
    _put(nds / "saves" / "Antigo.sav", b"velho")
    src = _kart(tmp_path / "pc" / "Novo.nds", 1)
    _put(tmp_path / "pc" / "Novo.sav", b"novo")
    logs = []

    _check, (ok, msg, _stats) = _replace_all(fake_sd, [src], logs.append)
    assert ok, msg
    assert [p.read_bytes() for p in nds.rglob("*.sav")] == [b"novo"]
    saved = list(saves_backup.glob("replace_*/Antigo.sav"))
    assert [p.read_bytes() for p in saved] == [b"velho"]
    assert any("Antigo.sav" in line and "guardado" in line for line in logs)
    assert not list(fake_sd.rglob("*.bak_import*"))


def test_replace_prefers_the_save_in_use(fake_sd, tmp_path, saves_backup):
    """Com dois saves, vale o da pasta que o console lê, mesmo com data mais antiga."""
    nds = fake_sd / "roms" / "nds"
    _kart(nds / "Antigo.nds")
    in_use = _put(nds / "saves" / "Antigo.sav", b"em uso")
    _put(nds / "Antigo.sav", b"esquecido")
    os.utime(in_use, (1, 1))

    _check, (ok, msg, _s) = _replace_all(fake_sd, [_kart(tmp_path / "pc" / "Novo.nds", 1)])
    assert ok, msg
    assert [p.read_bytes() for p in nds.rglob("*.sav")] == [b"em uso"]
    assert [p.read_bytes() for p in saves_backup.rglob("*.sav")] == [b"esquecido"]


def test_same_code_twice_in_a_batch_replaces_only_once(fake_sd, tmp_path):
    nds = fake_sd / "roms" / "nds"
    _kart(nds / "Antigo.nds")
    _put(nds / "saves" / "Antigo.sav", b"progresso")
    original = _kart(tmp_path / "pc" / "Original.nds", 1)
    hack = _kart(tmp_path / "pc" / "Hack.nds", 2)

    _check, (ok, msg, stats) = _replace_all(fake_sd, [original, hack])
    assert ok, msg
    assert (stats["imported"], stats["replaced"]) == (2, 1)
    assert {p.read_bytes() for p in nds.glob("*.nds")} == {
        original.read_bytes(),
        hack.read_bytes(),
    }
    assert [p.read_bytes() for p in nds.rglob("*.sav")] == [b"progresso"]


@pytest.mark.parametrize("broken", ["rom", "save", "backup"])
def test_failed_replace_undoes_only_that_game(
    fake_sd, tmp_path, monkeypatch, saves_backup, broken
):
    nds = fake_sd / "roms" / "nds"
    old = _kart(nds / "Antigo.nds").read_bytes()
    _put(nds / "saves" / "Antigo.sav", b"velho")
    first = tmp_path / "pc" / "Primeiro.nds"
    first.parent.mkdir()
    make_nds(first, title=b"FIRSTGAME", code=b"ZZ1E", maker=b"01")
    last = tmp_path / "pc" / "Ultimo.nds"
    make_nds(last, title=b"LASTGAME", code=b"ZZ2E", maker=b"01")
    src = _kart(tmp_path / "pc" / "Novo.nds", 1)
    _put(tmp_path / "pc" / "Novo.sav", b"novo")

    def failing(real, suffix):
        def run(origin, *args, **kwargs):
            if os.path.basename(origin) == suffix:
                raise OSError(28, "No space left on device")
            return real(origin, *args, **kwargs)

        return run

    monkeypatch.setattr(
        rom_manager,
        "copy_fast",
        failing(rom_manager.copy_fast, {"rom": "Novo.nds", "save": "Novo.sav"}.get(broken)),
    )
    if broken == "backup":
        monkeypatch.setattr(
            rom_manager, "copy_verified", failing(rom_manager.copy_verified, "Antigo.sav")
        )

    _check, (ok, msg, stats) = _replace_all(fake_sd, [first, src, last])
    assert ok, msg
    assert (stats["imported"], stats["failures"], stats["replaced"]) == (2, 1, 0)
    assert "2 jogos importados" in msg and "1 falha" in msg
    assert (nds / "Antigo.nds").read_bytes() == old
    assert (nds / "saves" / "Antigo.sav").read_bytes() == b"velho"
    assert len(list(nds.glob("*.nds"))) == 3
    assert len(list(nds.rglob("*.sav"))) == 1
    assert not list(fake_sd.rglob("*.bak_import*"))
    assert not list(fake_sd.rglob("*.partial"))


def test_folder_error_fails_only_that_game(fake_sd, tmp_path):
    """/roms/gba ocupado por um arquivo: o GBA falha e o NDS entra."""
    _put(fake_sd / "roms" / "gba", b"nao sou uma pasta")
    gba = _put(tmp_path / "pc" / "Minish.gba", b"GBA" * 50)
    nds = _kart(tmp_path / "pc" / "Kart.nds")

    ok, msg, stats = rom_manager.import_roms(str(fake_sd), [str(gba), str(nds)])
    assert ok, msg
    assert (stats["imported"], stats["failures"]) == (1, 1)
    assert list((fake_sd / "roms" / "nds").glob("*.nds"))


def test_import_refuses_when_card_is_full(fake_sd, tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        rom_manager.shutil, "disk_usage", lambda _p: SimpleNamespace(free=1024)
    )
    ok, msg, _ = rom_manager.import_roms(str(fake_sd), [str(_kart(tmp_path / "Kart.nds"))])
    assert not ok
    assert "Espaço insuficiente" in msg
    assert _files(fake_sd) == []


def test_replace_does_not_overwrite_older_bak(fake_sd, tmp_path):
    nds = fake_sd / "roms" / "nds"
    _kart(nds / "Antigo.nds")
    _put(nds / "Antigo.nds.bak_import", b"sobra de outra importacao")

    _check, (ok, msg, _s) = _replace_all(fake_sd, [_kart(tmp_path / "pc" / "Novo.nds", 1)])
    assert ok, msg
    assert (nds / "Antigo.nds.bak_import").read_bytes() == b"sobra de outra importacao"
    assert not (nds / "Antigo.nds").exists()


def test_import_message_uses_natural_plurals(fake_sd, tmp_path):
    import zipfile

    pack = tmp_path / "pack.zip"
    with zipfile.ZipFile(pack, "w") as zf:
        zf.write(_kart(tmp_path / "Kart.nds"), arcname="Kart.nds")
    ok, msg, _ = rom_manager.import_roms(str(fake_sd), [str(pack)])
    assert ok
    assert msg.startswith("1 jogo importado (") and msg.endswith("1 compactado.")
    assert "(s)" not in msg


# --- Duplicatas e capas compartilhadas ---


def test_duplicate_groups_tell_exact_copies_from_variants(fake_sd):
    nds = fake_sd / "roms" / "nds"
    _kart(nds / "Kart.nds")
    _kart(nds / "Kart (2).nds")
    _put(nds / "saves" / "Kart.sav", b"save")

    group = rom_manager.find_duplicate_roms(str(fake_sd))["groups"][0]
    items = {i["filename"]: i for i in group["items"]}
    assert group["kind"] == "exact"
    assert group["exact_hashes"] == [items["Kart.nds"]["sha256"]]
    assert items["Kart.nds"]["has_save"] is True
    assert items["Kart (2).nds"]["has_save"] is False

    _kart(nds / "Kart PT-BR.nds", 9)
    rom_manager.invalidate_rom_dup_index()
    group = rom_manager.find_duplicate_roms(str(fake_sd))["groups"][0]
    assert group["kind"] == "variant"
    assert group["exact_hashes"] == [items["Kart.nds"]["sha256"]]
    assert len(group["items"]) == 3


def test_unreadable_duplicate_is_never_called_exact(fake_sd, monkeypatch):
    nds = fake_sd / "roms" / "nds"
    _kart(nds / "Kart.nds")
    _kart(nds / "Kart (2).nds")

    def broken(_path, *_a):
        raise OSError("erro de leitura")

    monkeypatch.setattr(rom_manager, "sha256_from_media", broken)
    group = rom_manager.find_duplicate_roms(str(fake_sd))["groups"][0]
    assert group["kind"] == "variant"
    assert group["exact_hashes"] == []


def test_delete_keeps_boxart_while_another_copy_uses_it(fake_sd):
    roms = fake_sd / "roms"
    _kart(roms / "nds" / "Kart.nds")
    _kart(roms / "Mario" / "Kart PT-BR.nds", 5)
    box = fake_sd / "_nds" / "TWiLightMenu" / "boxart"
    box.mkdir(parents=True)
    _tiny_png(box / "AMCE.png")

    ok, msg, stats = rom_manager.delete_roms(str(fake_sd), ["nds/Kart.nds"])
    assert ok, msg
    assert stats["boxarts"] == 0
    assert (box / "AMCE.png").is_file()

    ok, msg, stats = rom_manager.delete_roms(str(fake_sd), ["Mario/Kart PT-BR.nds"])
    assert ok, msg
    assert stats["boxarts"] == 1
    assert not (box / "AMCE.png").exists()


def test_artwork_messages(fake_sd, tmp_path):
    _kart(fake_sd / "roms" / "nds" / "Kart.nds")
    png = tmp_path / "art.png"
    _tiny_png(png)
    for kind, text in (("boxart", "Capa atualizada ➔ /"), ("icon", "Ícone atualizado ➔ /")):
        ok, msg, _ = rom_manager.set_rom_artwork(str(fake_sd), "nds/Kart.nds", kind, str(png))
        assert ok and msg.startswith(text)
