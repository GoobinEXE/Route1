"""Receitas de instalação de homebrew: tudo ou nada no cartão."""

from __future__ import annotations

import hashlib

from core import homebrew_install


def _src(tmp_path, payload=b"PKMN" + b"\x00" * 2048):
    src = tmp_path / "app.nds"
    src.write_bytes(payload)
    return str(src), hashlib.sha256(payload).hexdigest()


APP = {"id": "pkmn_chest", "title": "pkmn-chest", "dest_filename": "pkmn-chest.nds"}


def test_second_copy_failing_leaves_the_card_as_it_was(fake_sd, tmp_path, monkeypatch):
    src, digest = _src(tmp_path)
    real = homebrew_install.copy_verified
    seen = []

    def flaky(s, d, **kw):
        seen.append(d)
        if len(seen) == 2:
            raise OSError("cartão cheio")
        return real(s, d, **kw)

    monkeypatch.setattr(homebrew_install, "copy_verified", flaky)
    ok, msg, _notes = homebrew_install.apply_install_recipe(str(fake_sd), APP, src, digest)
    assert ok is False and "cartão cheio" in msg
    assert list(fake_sd.iterdir()) == []


def test_failed_reinstall_restores_the_previous_binary(fake_sd, tmp_path, monkeypatch):
    src, digest = _src(tmp_path)
    old = fake_sd / "roms" / "apps" / "pkmn-chest.nds"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"versao antiga")
    real = homebrew_install.copy_verified
    calls = []

    def flaky(s, d, **kw):
        calls.append(d)
        if len(calls) == 2:
            raise OSError("falha")
        return real(s, d, **kw)

    monkeypatch.setattr(homebrew_install, "copy_verified", flaky)
    ok, _msg, _n = homebrew_install.apply_install_recipe(str(fake_sd), APP, src, digest)
    assert ok is False
    assert old.read_bytes() == b"versao antiga"
    assert not (fake_sd / "_nds").exists()
    assert not [p for p in old.parent.iterdir() if "bak" in p.name]


def test_success_leaves_no_backup_files(fake_sd, tmp_path):
    src, digest = _src(tmp_path)
    old = fake_sd / "roms" / "apps" / "pkmn-chest.nds"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"antigo")
    ok, _msg, _n = homebrew_install.apply_install_recipe(str(fake_sd), APP, src, digest)
    assert ok is True
    assert old.read_bytes().startswith(b"PKMN")
    assert [p.name for p in old.parent.iterdir()] == ["pkmn-chest.nds"]


def test_failure_after_the_config_file_removes_it(fake_sd, tmp_path, monkeypatch):
    src, digest = _src(tmp_path)
    app = {"id": "kekatsu", "title": "Kekatsu", "dest_filename": "Kekatsu.nds"}
    real = homebrew_install._write_text_if_missing
    created = []

    def write_then_fail(*a, **k):
        created.append(real(*a, **k))
        raise OSError("sem espaço")

    monkeypatch.setattr(homebrew_install, "_write_text_if_missing", write_then_fail)
    ok, _msg, _n = homebrew_install.apply_install_recipe(str(fake_sd), app, src, digest)
    assert ok is False and created == [True]
    assert list(fake_sd.iterdir()) == []
