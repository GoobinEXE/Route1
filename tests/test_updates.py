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


def _every_link(payload):
    for item in payload["components"]:
        for holder in [item, *item.get("variants", [])]:
            for k in ("release_url", "issues_url"):
                if holder.get(k):
                    yield holder[k]


def test_every_update_link_passes_the_external_allowlist(fake_sd):
    from core.about import is_allowed_external_url

    links = set(_every_link(updates.check_dspico_updates(str(fake_sd))))
    assert "https://github.com/rasalopa/pico-loader/releases" in links
    assert "https://github.com/rasalopa/picodex/releases" in links
    for url in links:
        assert is_allowed_external_url(url), url


def _set_channel(value):
    from core.prefs import save_prefs

    save_prefs({"download_channel": value})


def test_verified_channel_checks_without_network(monkeypatch, fake_sd):
    _set_channel("verified")

    def boom(*_a, **_k):
        raise AssertionError("consulta de rede no canal verificado")

    monkeypatch.setattr(updates._latest, "fetch_release", boom)
    out = updates.check_dspico_updates(str(fake_sd))
    assert out["success"] is True and out["download_channel"] == "verified"
    for item in out["components"]:
        assert item["can_install_latest"] is False
        assert "latest_error" not in item
        for v in item["variants"]:
            assert v["can_install_latest"] is False
    assert out["components_by_id"]["pico-launcher"]["can_install_pinned"] is True


def test_latest_channel_uses_cached_response_not_forced(monkeypatch, fake_sd):
    _set_channel("latest")
    forced = []

    def fake(repo, force=False, full=True):
        forced.append(force)
        return {"tag_name": "v9.9.9", "assets": []}

    monkeypatch.setattr(updates._latest, "fetch_release", fake)
    out = updates.check_dspico_updates(str(fake_sd))
    assert out["download_channel"] == "latest"
    assert forced and not any(forced)


def test_verified_channel_refuses_latest_install(monkeypatch, fake_sd):
    _set_channel("verified")
    called = []
    monkeypatch.setattr(updates, "active_artifact", lambda *a, **k: called.append(a))
    monkeypatch.setattr(updates, "_install_picodex_data", lambda log: called.append("picodex"))
    for comp, variant in (
        ("pico-launcher", "official"),
        ("pico-launcher", "enhanced"),
        ("pico-loader", "enhanced"),
        ("dspico-usb-examples", "official"),
    ):
        out = updates.install_dspico_component(str(fake_sd), comp, "latest", None, variant)
        assert out["success"] is False and "conferidas" in out["error"]
    for ch in ("latest", "pinned"):
        out = updates.install_dspico_component(str(fake_sd), "picodex", ch)
        assert out["success"] is False and "conferidas" in out["error"]
    assert called == []


def test_verified_channel_still_installs_pinned(monkeypatch, fake_sd, tmp_path):
    _set_channel("verified")
    src = tmp_path / "mass-storage.nds"
    src.write_bytes(b"nds")
    monkeypatch.setattr(updates, "is_safe_mount_path", lambda _p: True)
    monkeypatch.setattr(updates, "sync_volume", lambda *_a: None)
    monkeypatch.setattr(updates, "ensure_pinned", lambda key, log=None: str(src))
    out = updates.install_dspico_component(str(fake_sd), "dspico-usb-examples", "pinned")
    assert out["success"] is True
