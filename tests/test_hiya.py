"""Testes de hiyaCFW (footer, markers, resolve nand, tools)."""

from __future__ import annotations

import os

import pytest

from core import exploits, hiya


def _write_fake_nand(path, *, with_footer=True, size_mb=120):
    """Cria nand.bin mínimo com ou sem footer No$GBA."""
    body = b"\x00" * (size_mb * 1024 * 1024 - 64)
    if with_footer:
        footer = (
            b"DSi eMMC CID/CPU"
            + bytes.fromhex("00112233445566778899aabbccddeeff")
            + bytes(reversed(bytes.fromhex("0123456789abcdef")))
            + b"\x00" * (64 - 16 - 16 - 8)
        )
        data = body + footer
    else:
        data = body + b"\x00" * 64
    path.write_bytes(data)


def test_hiya_markers_ok(tmp_path):
    assert hiya.hiya_markers_ok(str(tmp_path)) is False
    (tmp_path / "hiya.dsi").write_bytes(b"x")
    (tmp_path / "hiya").mkdir()
    assert hiya.hiya_markers_ok(str(tmp_path)) is True


def test_read_nocash_footer_ok(tmp_path):
    nand = tmp_path / "nand.bin"
    _write_fake_nand(nand, with_footer=True)
    cid, console_id = hiya.read_nocash_footer(str(nand))
    assert cid == "00112233445566778899AABBCCDDEEFF"
    assert console_id == "0123456789ABCDEF"


def test_read_nocash_footer_missing(tmp_path):
    nand = tmp_path / "nand.bin"
    _write_fake_nand(nand, with_footer=False)
    with pytest.raises(RuntimeError, match="No\\$GBA"):
        hiya.read_nocash_footer(str(nand))


def test_read_nocash_footer_too_small(tmp_path):
    nand = tmp_path / "nand.bin"
    nand.write_bytes(b"\x00" * 1024)
    with pytest.raises(RuntimeError, match="pequeno"):
        hiya.read_nocash_footer(str(nand))


def test_resolve_nand_from_dt(tmp_path):
    sd = tmp_path / "SD"
    sd.mkdir()
    dt = sd / "DTAABBCCDDEEFF0011"
    dt.mkdir()
    nand = dt / "nand.bin"
    _write_fake_nand(nand, with_footer=True)
    resolved = hiya.resolve_nand_path(str(sd), "")
    assert os.path.realpath(resolved) == os.path.realpath(str(nand))


def test_resolve_nand_allowlist_reject(tmp_path, monkeypatch):
    sd = tmp_path / "SD"
    sd.mkdir()
    outside = tmp_path / "outside" / "nand.bin"
    outside.parent.mkdir()
    _write_fake_nand(outside, with_footer=True)
    monkeypatch.setattr(hiya, "CACHE_DIR", str(tmp_path / "cache"))
    with pytest.raises(RuntimeError, match="allowlist"):
        hiya.resolve_nand_path(str(sd), str(outside))


def test_ensure_twlmagician_tools_darwin(tmp_path, monkeypatch):
    monkeypatch.setattr(hiya.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(hiya, "CACHE_DIR", str(tmp_path))

    paths = {}
    for name in ("twltool", "7za", "ndsblc", "fatcat"):
        p = tmp_path / name
        p.write_bytes(b"#!/bin/sh\n")
        paths[name] = str(p)

    def fake_cached(key, log_callback=None):
        mapping = {
            "twlm_twltool_darwin": paths["twltool"],
            "twlm_7za_darwin": paths["7za"],
            "twlm_ndsblc_darwin": paths["ndsblc"],
            "twlm_fatcat_darwin": paths["fatcat"],
        }
        return mapping[key]

    monkeypatch.setattr(hiya, "ensure_cached", fake_cached)
    tools = hiya.ensure_twlmagician_tools()
    assert tools["twltool"] == paths["twltool"]
    assert tools["za"] == paths["7za"]
    assert tools["fatcat"] == paths["fatcat"]
    assert tools["ndsblc"] == paths["ndsblc"]
    assert os.access(tools["twltool"], os.X_OK)


def test_decrypt_extract_uses_fatcat(tmp_path, monkeypatch):
    """Garante que a extracção SDNAND chama fatcat com o offset TWLN."""
    work = tmp_path / "work"
    work.mkdir()
    nand = work / "nand.bin"
    nand.write_bytes(b"\x00" * (120 * 1024 * 1024))
    img = work / "ABC.img"
    fake_fatcat = tmp_path / "fatcat"
    fake_twl = tmp_path / "twltool"
    fake_fatcat.write_bytes(b"x")
    fake_twl.write_bytes(b"x")
    calls = []

    def fake_run(cmd, *, cwd, timeout, log_callback=None):
        calls.append(list(cmd))
        if "nandcrypt" in cmd:
            img.write_bytes(b"\x00" * (120 * 1024 * 1024))
        elif str(cmd[0]).endswith("fatcat"):
            out = cmd[cmd.index("-x") + 1]
            os.makedirs(os.path.join(out, "title"), exist_ok=True)
            os.makedirs(os.path.join(out, "sys"), exist_ok=True)

    monkeypatch.setattr(hiya, "_run", fake_run)
    tools = {
        "twltool": str(fake_twl),
        "fatcat": str(fake_fatcat),
        "za": str(tmp_path / "7za"),
    }
    out = hiya._decrypt_and_extract_sdnand(
        str(work), tools, str(nand), "ABC", log_callback=None
    )
    assert os.path.isdir(os.path.join(out, "title"))
    fat_cmds = [c for c in calls if c and str(c[0]).endswith("fatcat")]
    assert fat_cmds, calls
    assert hiya._TWLN_FAT_OFFSET in fat_cmds[0]


def test_apply_ips_rle(tmp_path):
    target = tmp_path / "t.bin"
    target.write_bytes(b"\x00" * 16)
    # IPS: PATCH + offset 0x000002 size 0 RLE size 3 byte 0xAB + EOF
    patch = tmp_path / "p.ips"
    patch.write_bytes(
        b"PATCH"
        + b"\x00\x00\x02"  # offset 2
        + b"\x00\x00"  # size 0 = RLE
        + b"\x00\x03"  # rle length 3
        + b"\xab"
        + b"EOF"
    )
    hiya._apply_ips(str(patch), str(target))
    data = target.read_bytes()
    assert data[2:5] == b"\xab\xab\xab"


def test_sweep_removes_stale_nand_staging(fake_cache, monkeypatch):
    from core import hiya

    monkeypatch.setattr(hiya, "CACHE_DIR", str(fake_cache))
    stale = fake_cache / "hiya_work_abc123"
    stale.mkdir()
    (stale / "nand.bin").write_bytes(b"\0" * 64)
    keep = fake_cache / "hiyaCFW_extract"
    keep.mkdir()
    logs = []
    hiya._sweep_stale_hiya_work(logs.append)
    assert not stale.exists()
    assert keep.exists()
    assert logs and "1" in logs[0]


def test_only_the_checked_ndstool_is_executed(tmp_path, monkeypatch):
    """O ndstool.exe de um pacote mais novo nunca roda; vale o do pacote fixo."""
    import hashlib

    pc, pinned = tmp_path / "pc", tmp_path / "pinned"
    tool = pinned / "for PC" / "bootloader files" / "ndstool.exe"
    pc.mkdir()
    tool.parent.mkdir(parents=True)
    tool.write_bytes(b"conferido")
    monkeypatch.setattr(hiya, "_NDSTOOL_SHA256", hashlib.sha256(b"conferido").hexdigest())
    monkeypatch.setattr(hiya, "ensure_pinned", lambda key, log=None: "pinned.7z")
    monkeypatch.setattr(hiya, "_extract_hiyacfw_7z", lambda *a: str(pinned))
    (pc / "ndstool.exe").write_bytes(b"trocado")
    assert hiya._trusted_ndstool(str(pc), str(tmp_path)) == str(tool)
    (pc / "ndstool.exe").write_bytes(b"conferido")
    assert hiya._trusted_ndstool(str(pc), str(tmp_path)) == str(pc / "ndstool.exe")
    (pc / "ndstool.exe").unlink()
    tool.write_bytes(b"trocado")
    with pytest.raises(RuntimeError):
        hiya._trusted_ndstool(str(pc), str(tmp_path))


def _fake_install(tmp_path, monkeypatch, fake_cache):
    """install_hiya_cfw com NAND, tools e pacote simulados; só a promoção é real."""
    sd = tmp_path / "SD"
    for rel, data in {
        "title/00030004/4b344445/data/public.sav": b"card-save",
        "title/00030004/4b344445/data/private.sav": b"card-private",
        "title/00030004/4b344445/content/title.tmd": b"old-tmd",
        "shared1/TWLCFG0.dat": b"card-cfg",
    }.items():
        (sd / rel).parent.mkdir(parents=True, exist_ok=True)
        (sd / rel).write_bytes(data)

    nand = tmp_path / "nand.bin"
    nand.write_bytes(b"n")
    pkg = tmp_path / "pkg" / "for SDNAND SD card"
    (pkg / "hiya").mkdir(parents=True)
    (pkg / "hiya.dsi").write_bytes(b"hiya")

    def extract_sdnand(work, *args, **kwargs):
        out = os.path.join(work, "sdnand_out")
        for rel, data in {
            "title/00030004/4b344445/data/public.sav": b"nand-save",
            "title/00030004/4b344445/content/title.tmd": b"new-tmd",
            "shared1/TWLCFG0.dat": b"nand-cfg",
        }.items():
            path = os.path.join(out, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        return out

    def bootloader(work, *args, **kwargs):
        path = os.path.join(work, "bootloader.nds")
        with open(path, "wb") as f:
            f.write(b"boot")
        return path

    monkeypatch.setattr(hiya, "CACHE_DIR", str(fake_cache))
    monkeypatch.setattr(hiya, "resolve_nand_path", lambda m, p: str(nand))
    monkeypatch.setattr(hiya, "read_nocash_footer", lambda p: ("C" * 32, "0" * 16))
    monkeypatch.setattr(hiya, "ensure_twlmagician_tools", lambda log=None: {})
    monkeypatch.setattr(hiya, "ensure_cached", lambda key, log=None: "pkg.7z")
    monkeypatch.setattr(hiya, "_extract_hiyacfw_7z", lambda *a: str(tmp_path / "pkg"))
    monkeypatch.setattr(hiya, "_build_bootloader", bootloader)
    monkeypatch.setattr(hiya, "_decrypt_and_extract_sdnand", extract_sdnand)
    monkeypatch.setattr(hiya, "_detect_region", lambda p: ("484e4145", "USA"))
    monkeypatch.setattr(hiya, "_install_launcher_app", lambda *a: "00000002.app")
    monkeypatch.setattr(hiya, "sync_volume", lambda p: True)
    monkeypatch.setattr(exploits, "_twilight_present", lambda p: True)
    return sd


def _save(sd, name="public.sav"):
    return (sd / "title" / "00030004" / "4b344445" / "data" / name).read_bytes()


@pytest.mark.parametrize("reset", [False, True])
def test_reinstall_backs_up_and_restores_dsiware_saves(
    tmp_path, monkeypatch, fake_cache, reset
):
    sd = _fake_install(tmp_path, monkeypatch, fake_cache)
    logs = []
    ok, msg = hiya.install_hiya_cfw(str(sd), reset_saves=reset, log_callback=logs.append)
    assert ok is True, msg
    assert _save(sd) == (b"nand-save" if reset else b"card-save")
    assert _save(sd, "private.sav") == b"card-private"
    assert (sd / "shared1" / "TWLCFG0.dat").read_bytes() == b"nand-cfg"
    (backup,) = (fake_cache / "hiya_backup").iterdir()
    assert (backup / "title/00030004/4b344445/data/public.sav").read_bytes() == b"card-save"
    assert (backup / "shared1" / "TWLCFG0.dat").read_bytes() == b"card-cfg"
    assert not (backup / "title/00030004/4b344445/content").exists()
    assert not list(sd.rglob("*.bak_install*"))
    assert any("preservados" in m for m in logs) is not reset


def test_failed_validation_restores_the_card(tmp_path, monkeypatch, fake_cache):
    """Os backups só são apagados depois de conferir hiya.dsi e hiya/."""
    sd = _fake_install(tmp_path, monkeypatch, fake_cache)
    monkeypatch.setattr(hiya, "hiya_markers_ok", lambda p: False)
    ok, msg = hiya.install_hiya_cfw(str(sd))
    assert ok is False
    assert "Validação pós-install" in msg
    assert "Não voltaram" not in msg and "não pôde ser desfeita" not in msg
    assert _save(sd) == b"card-save"
    assert (sd / "shared1" / "TWLCFG0.dat").read_bytes() == b"card-cfg"
    assert (sd / "title/00030004/4b344445/content/title.tmd").read_bytes() == b"old-tmd"
    assert not (sd / "hiya.dsi").exists()
    assert not list(sd.rglob("*.bak_install*"))


def test_backup_failure_writes_nothing(tmp_path, monkeypatch, fake_cache):
    sd = _fake_install(tmp_path, monkeypatch, fake_cache)

    def broken(*args, **kwargs):
        raise OSError("sem espaço")

    monkeypatch.setattr(hiya, "copy_verified", broken)
    ok, _msg = hiya.install_hiya_cfw(str(sd))
    assert ok is False
    assert _save(sd) == b"card-save"
    assert not (sd / "hiya.dsi").exists()
