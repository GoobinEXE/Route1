"""EmuNAND do DSPico a partir do nand.bin, busca de nand.bin e BIOS ARM7."""

from __future__ import annotations

import os
from collections import namedtuple

import pytest

import app
from core import emunand, hiya

_FOOTER = (
    b"DSi eMMC CID/CPU"
    + bytes(16)
    + bytes(reversed(bytes.fromhex("0123456789abcdef")))
    + bytes(24)
)


def _nand(path, *, footer=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.truncate(120 * 1024 * 1024)
        if footer:
            f.seek(0, 2)
            f.write(_FOOTER)
    return path


@pytest.fixture
def home(tmp_path, monkeypatch):
    base = tmp_path / "home"
    (base / "Desktop").mkdir(parents=True)
    (base / "Downloads").mkdir()
    monkeypatch.setenv("HOME", str(base))
    monkeypatch.setenv("USERPROFILE", str(base))
    return base


@pytest.fixture
def card(tmp_path):
    sd = tmp_path / "SD"
    (sd / "_pico").mkdir(parents=True)
    return sd


@pytest.fixture
def extraction(monkeypatch, fake_cache):
    """Troca só as ferramentas externas; a cópia para o cartão é a de verdade."""
    tree = {
        "shared1/TWLCFG0.dat": b"cfg0",
        "shared1/TWLCFG1.dat": b"cfg1",
        "shared2/0000": b"sound",
        "sys/TWLFontTable.dat": b"font",
        "sys/HWINFO_S.dat": b"serial",
        "title/00030017/484e4145/data/private.sav": b"save",
    }

    def extract(work, *_args, **_kw):
        out = os.path.join(work, "sdnand_out")
        for rel, data in tree.items():
            path = os.path.join(out, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        return out

    monkeypatch.setattr(emunand, "CACHE_DIR", str(fake_cache))
    monkeypatch.setattr(hiya, "CACHE_DIR", str(fake_cache))
    monkeypatch.setattr(hiya, "ensure_twlmagician_tools", lambda log=None: {})
    monkeypatch.setattr(hiya, "_decrypt_and_extract_sdnand", extract)
    return tree


def _files(root):
    return {
        os.path.relpath(os.path.join(base, n), root).replace(os.sep, "/")
        for base, _dirs, names in os.walk(root)
        for n in names
    }


def test_install_copies_only_what_the_loader_needs(tmp_path, card, extraction, fake_cache):
    (card / "shared2" / "0000").mkdir(parents=True)  # sobra de versões antigas
    nand = _nand(tmp_path / "nand.bin")
    ok, msg, stats = emunand.install_emunand(str(card), str(nand))
    assert ok, msg
    assert stats == {"copied": 4, "kept": 0}
    assert _files(card) == {
        "shared1/TWLCFG0.dat", "shared1/TWLCFG1.dat", "shared2/0000", "sys/TWLFontTable.dat",
    }
    assert (card / "photo").is_dir()
    assert not [n for n in os.listdir(fake_cache) if n.startswith("hiya_work_")]


def test_install_keeps_what_the_user_already_has(tmp_path, card, extraction):
    (card / "shared1").mkdir()
    (card / "shared1" / "TWLCFG0.dat").write_bytes(b"mine")
    ok, msg, stats = emunand.install_emunand(str(card), str(_nand(tmp_path / "nand.bin")))
    assert ok, msg
    assert stats == {"copied": 3, "kept": 1}
    assert (card / "shared1" / "TWLCFG0.dat").read_bytes() == b"mine"


def test_install_failure_leaves_the_card_as_it_was(tmp_path, card, extraction, monkeypatch):
    real = emunand.copy_verified

    def fail_on_font(src, dst, **kw):
        if dst.endswith("TWLFontTable.dat"):
            raise OSError("cartão cheio")
        return real(src, dst, **kw)

    monkeypatch.setattr(emunand, "copy_verified", fail_on_font)
    ok, msg, _ = emunand.install_emunand(str(card), str(_nand(tmp_path / "nand.bin")))
    assert not ok and "cartão cheio" in msg
    assert sorted(os.listdir(card)) == ["_pico"]


def test_install_needs_the_font_and_room_on_the_computer(tmp_path, card, extraction, monkeypatch):
    nand = str(_nand(tmp_path / "nand.bin"))
    del extraction["sys/TWLFontTable.dat"]
    ok, msg, _ = emunand.install_emunand(str(card), nand)
    assert not ok and "TWLFontTable" in msg
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(emunand.shutil, "disk_usage", lambda p: usage(1, 1, 1024))
    ok, msg, _ = emunand.install_emunand(str(card), nand)
    assert not ok and "livres" in msg
    assert sorted(os.listdir(card)) == ["_pico"]


def test_install_clears_the_old_folder_that_only_holds_macos_litter(tmp_path, card, extraction):
    old = card / "shared2" / "0000"
    old.mkdir(parents=True)
    (old / ".DS_Store").write_bytes(b"x")
    (old / "._0000").write_bytes(b"x")
    ok, msg, stats = emunand.install_emunand(str(card), str(_nand(tmp_path / "nand.bin")))
    assert ok, msg
    assert (card / "shared2" / "0000").read_bytes() == b"sound"
    assert stats["copied"] == 4


def test_install_never_deletes_an_old_folder_with_real_content(tmp_path, card, extraction):
    old = card / "shared2" / "0000"
    old.mkdir(parents=True)
    (old / ".DS_Store").write_bytes(b"x")
    (old / "gravacao.m4a").write_bytes(b"meu audio")
    ok, msg, _ = emunand.install_emunand(str(card), str(_nand(tmp_path / "nand.bin")))
    assert not ok and "shared2/0000" in msg and "pasta" in msg
    assert (old / "gravacao.m4a").read_bytes() == b"meu audio"
    assert (old / ".DS_Store").is_file()
    assert sorted(os.listdir(card)) == ["_pico", "shared2"]


def test_install_checks_the_card_after_writing(tmp_path, card, extraction, monkeypatch):
    def lose_the_sound_file(mount):
        os.remove(os.path.join(mount, "shared2", "0000"))

    monkeypatch.setattr(emunand, "sync_volume", lose_the_sound_file)
    ok, msg, _ = emunand.install_emunand(str(card), str(_nand(tmp_path / "nand.bin")))
    assert not ok and "shared2/0000" in msg
    assert sorted(os.listdir(card)) == ["_pico"]


def test_find_nand_sources_covers_cards_and_user_folders(tmp_path, home, card):
    _nand(card / "DT0011223344" / "nand.bin")
    other = tmp_path / "OUTRO"
    _nand(other / "DTAABBCCDD" / "nand.bin")
    _nand(home / "Desktop" / "NAND_DT0011223344_20261230_220000" / "nand.bin")
    _nand(home / "Downloads" / "nand.bin", footer=False)
    _nand(home / "Documents" / "DSi_NAND_Backup" / "DT0011223344" / "nand.bin")
    _nand(home / "Documents" / "Fotos" / "DT0011223344" / "nand.bin")  # fora da busca
    found = emunand.find_nand_sources(str(card), [(str(other), "DSI")])
    assert [(n["where"], n["usable"]) for n in found] == [
        ("Cartão selecionado · DT0011223344", True),
        ("Cartão DSI · DTAABBCCDD", True),
        ("Área de Trabalho", True),
        ("Documentos", True),
        ("Downloads", False),
    ]
    assert found[0]["on_card"] and not found[1]["on_card"]
    assert "Rodapé" in found[4]["problem"]


@pytest.mark.parametrize(
    "size, ok, text", [(16384, True, "não reconhece"), (65536, False, "DSi"), (64, False, "16384")]
)
def test_bios_size(tmp_path, size, ok, text):
    bios = tmp_path / "bios.rom"
    bios.write_bytes((bytes(range(256)) * 256)[:size])
    result, msg = emunand.check_bios7(str(bios))
    assert result is ok and text in msg


def test_bios_is_recognized_by_hash(tmp_path, home, card, monkeypatch):
    import hashlib

    nds, gba = b"\x01\x02" * 8192, b"\x03\x04" * 8192
    monkeypatch.setattr(emunand, "_BIOS7_NDS_MD5", hashlib.md5(nds).hexdigest())
    monkeypatch.setattr(emunand, "_BIOS_GBA_MD5", hashlib.md5(gba).hexdigest())
    (card / "bios.bin").write_bytes(gba)
    ok, msg = emunand.check_bios7(str(card / "bios.bin"))
    assert not ok and "Game Boy Advance" in msg
    assert emunand.find_bios7(str(card)) == ""
    (home / "Downloads" / "qualquer.bin").write_bytes(nds)
    assert emunand.find_bios7(str(card)) == str(home / "Downloads" / "qualquer.bin")


# --- API ---------------------------------------------------------------------


@pytest.fixture
def api(card, monkeypatch):
    monkeypatch.setattr(app, "_reject_if_unsafe_mount", lambda m: None)
    monkeypatch.setattr(app, "preflight", lambda *a, **k: (True, "", {}))
    monkeypatch.setattr("core.disks.get_mounted_drives", lambda **k: [])
    return app.Api()


class _Picker:
    def __init__(self, path):
        self.path = path

    def open_files(self, **_kw):
        return (not self.path, [self.path] if self.path else [])


def test_api_hands_out_ids_instead_of_paths(api, home, card):
    _nand(home / "Desktop" / "nand.bin")
    res = api.find_nand_sources(str(card))
    assert res["success"] and len(res["sources"]) == 1
    source = res["sources"][0]
    assert source["id"].startswith("nand:") and "path" not in source
    assert str(home) not in repr(res)
    assert api.find_nand_sources(str(card))["sources"][0]["id"] == source["id"]


def test_api_picked_nand_reaches_the_installer(api, tmp_path, card, monkeypatch):
    nand = _nand(tmp_path / "pendrive" / "copia.bin")
    api.set_file_picker(_Picker(str(nand)))
    source = api.pick_nand_file()["source"]
    seen = {}

    def install(mount, **kw):
        seen.update(kw)
        return True, "ok"

    monkeypatch.setattr(hiya, "install_hiya_cfw", install)
    assert api.setup_hiya(str(card), source["id"])["success"]
    assert seen["nand_path"] == os.path.realpath(nand) and seen["trusted_nand"] is True
    # Um caminho escrito pela tela continua sujeito à lista de pastas aceitas.
    api.setup_hiya(str(card), str(nand))
    assert seen["trusted_nand"] is False
    os.remove(nand)
    assert "não está mais" in api.setup_hiya(str(card), source["id"])["error"]
    assert not api.setup_hiya(str(card), "nand:999")["success"]


def test_api_pick_rejects_a_file_without_footer(api, tmp_path):
    api.set_file_picker(_Picker(str(_nand(tmp_path / "x.bin", footer=False))))
    res = api.pick_nand_file()
    assert not res["success"] and "Rodapé" in res["error"]
    api.set_file_picker(_Picker(""))
    assert api.pick_nand_file() == {"success": True, "cancelled": True}


def test_api_emunand_requires_the_dspico_package(api, home, card, monkeypatch):
    _nand(home / "Desktop" / "nand.bin")
    ref = api.find_nand_sources(str(card))["sources"][0]["id"]
    res = api.setup_dspico_emunand(str(card), ref)
    assert not res["success"] and "pacote do DSPico" in res["error"]


def test_api_refuses_a_3ds_card(api, card):
    (card / "luma").mkdir()
    (card / "boot.firm").write_bytes(b"FIRM")
    before = _files(card)
    for call in (
        lambda: api.setup_dspico_emunand(str(card), "nand:1"),
        lambda: api.install_dumptool(str(card)),
        lambda: api.ensure_dspico_emunand(str(card)),
        lambda: api.import_dspico_bios(str(card), "auto"),
    ):
        assert not call()["success"]
    assert _files(card) == before


def test_dumptool_does_not_replace_the_menu(card, tmp_path, monkeypatch):
    import hashlib

    tool = tmp_path / "dumptool.nds"
    tool.write_bytes(b"dump")
    (card / "BOOT.NDS").write_bytes(b"menu")
    monkeypatch.setattr("core.cache.ensure_cached", lambda key, log=None: str(tool))
    monkeypatch.setitem(
        __import__("core.cache", fromlist=["x"]).PINNED_SHA256,
        "dumptool",
        hashlib.sha256(b"dump").hexdigest(),
    )
    ok, msg = emunand.install_dumptool(str(card))
    assert ok, msg
    assert (card / "BOOT.NDS").read_bytes() == b"menu"
    assert (card / "dumptool.nds").read_bytes() == b"dump"
