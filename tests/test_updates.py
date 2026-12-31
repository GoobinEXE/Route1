from __future__ import annotations

from core import cache_pins, updates


def _artifact(path, tag):
    return lambda key, log=None, channel=None: {"path": str(path), "sha256": "", "tag": tag}


def test_install_latest_reports_the_version_really_installed(monkeypatch, fake_sd, tmp_path):
    """Sem release aproveitável, o canal latest instala o que core.latest devolver."""
    src = tmp_path / "mass-storage.nds"
    src.write_bytes(b"nds")
    monkeypatch.setattr(updates, "is_safe_mount_path", lambda _p: True)
    monkeypatch.setattr(updates, "sync_volume", lambda *_a: None)
    monkeypatch.setattr(updates, "active_artifact", _artifact(src, "v1.2.0"))
    out = updates.install_dspico_component(str(fake_sd), "dspico-usb-examples", "latest")
    assert out["success"] is True and "v1.2.0" in out["message"]
    assert (fake_sd / "Games" / "mass-storage.nds").read_bytes() == b"nds"


def test_channels_use_the_right_source(monkeypatch, fake_sd):
    seen = []

    def pinned(key, log=None):
        seen.append(("pinned", key))
        raise RuntimeError("parar aqui")

    def newest(key, log=None, channel=None):
        seen.append((channel, key))
        raise RuntimeError("parar aqui")

    monkeypatch.setattr(updates, "ensure_pinned", pinned)
    monkeypatch.setattr(updates, "active_artifact", newest)
    for channel in ("pinned", "latest"):
        out = updates.install_dspico_component(str(fake_sd), "pico-launcher", channel, None, "enhanced")
        assert out["success"] is False
    assert seen == [("pinned", "pico_launcher_enhanced"), ("latest", "pico_launcher_enhanced")]


def test_firmware_is_never_installed_from_latest(fake_sd):
    out = updates.install_dspico_component(str(fake_sd), "dspico-firmware", "latest")
    assert out["success"] is False


def test_check_offline_keeps_the_ui_shape(fake_sd):
    out = updates.check_dspico_updates(str(fake_sd))
    assert out["success"] is True
    item = out["components_by_id"]["pico-launcher"]
    assert item["pinned_version"] == cache_pins.PIN_META["pico_launcher"]["tag"]
    assert item["latest_version"] == "unknown" and item["latest_error"]
    assert item["can_install_latest"] is False and item["can_install_pinned"] is True
    assert item["variants"][0]["id"] == "enhanced"


def test_usb_examples_version_comes_from_the_pin(monkeypatch, fake_sd):
    import hashlib

    (fake_sd / "Games").mkdir()
    (fake_sd / "Games" / "mass-storage.nds").write_bytes(b"x")
    assert updates._detect_installed_version(str(fake_sd), "dspico-usb-examples") == "unknown"
    monkeypatch.setitem(
        cache_pins.PINNED_SHA256, "dspico_mass_storage", hashlib.sha256(b"x").hexdigest()
    )
    tag = cache_pins.PIN_META["dspico_mass_storage"]["tag"]
    assert updates._detect_installed_version(str(fake_sd), "dspico-usb-examples") == tag


def _zip(path, files):
    import zipfile

    with zipfile.ZipFile(path, "w") as zf:
        for rel, text in files.items():
            zf.writestr(rel, text)
    return str(path)


def _full_card(sd):
    for rel in ("_picoboot.nds", "_pico/picoLoader7.bin", "_pico/picoLoader9.bin",
                "_pico/aplist.bin", "_pico/savelist.bin", "_pico/themes/a.json"):
        (sd / rel).parent.mkdir(parents=True, exist_ok=True)
        (sd / rel).write_bytes(b"VELHO")
    return {p: p.read_bytes() for p in sd.rglob("*") if p.is_file()}


def _files(sd):
    return {p: p.read_bytes() for p in sd.rglob("*") if p.is_file()}


def test_launcher_update_is_all_or_nothing(monkeypatch, fake_sd, tmp_path):
    from core import dspico

    before = _full_card(fake_sd)
    pkg = _zip(tmp_path / "l.zip", {
        "LAUNCHER.nds": "NOVO", "_pico/themes/a.json": "NOVO", "_pico/themes/b.json": "NOVO",
    })
    monkeypatch.setattr(dspico, "CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(updates, "CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(updates, "is_safe_mount_path", lambda _p: True)
    monkeypatch.setattr(updates, "active_artifact", _artifact(pkg, "v9"))
    real = dspico.copy_verified

    def full(src, dst, **k):
        if dst.endswith("b.json"):
            raise OSError(28, "No space left on device")
        return real(src, dst, **k)

    monkeypatch.setattr(dspico, "copy_verified", full)
    out = updates.install_dspico_component(str(fake_sd), "pico-launcher", "latest")
    assert out["success"] is False
    assert _files(fake_sd) == before

    monkeypatch.setattr(dspico, "copy_verified", real)
    out = updates.install_dspico_component(str(fake_sd), "pico-launcher", "latest")
    assert out["success"] is True, out
    assert (fake_sd / "_pico" / "themes" / "a.json").read_bytes() == b"NOVO"
    assert not list(fake_sd.rglob("*.bak_install*"))


def test_backups_survive_until_the_card_is_validated(monkeypatch, fake_sd, tmp_path):
    from core import dspico

    before = _full_card(fake_sd)
    names = ("picoLoader7.bin", "picoLoader9.bin", "aplist.bin", "savelist.bin")
    pkg = _zip(tmp_path / "p.zip", dict.fromkeys(names, "NOVO"))
    monkeypatch.setattr(dspico, "CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(updates, "CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(updates, "is_safe_mount_path", lambda _p: True)
    monkeypatch.setattr(updates, "active_artifact", _artifact(pkg, "v9"))
    answers = iter([True, False])
    monkeypatch.setattr(updates, "dspico_markers_ok", lambda _p: next(answers))
    out = updates.install_dspico_component(str(fake_sd), "pico-loader", "latest")
    assert out["success"] is False
    assert _files(fake_sd) == before
