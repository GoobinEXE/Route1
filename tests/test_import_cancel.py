"""Cancelamento cooperativo das importações: nada pela metade, nada perdido."""

from __future__ import annotations

import os
import zipfile

import pytest

from core import archive_roms, dspico, progress, rom_manager, sdio
from tests.conftest import make_nds


@pytest.fixture(autouse=True)
def _clean_cancel():
    progress.begin_operation("teste")
    yield
    progress.end_operation()


@pytest.fixture
def staging(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setattr(archive_roms, "CACHE_DIR", str(cache))
    monkeypatch.setattr(archive_roms, "ensure_cache_dir", lambda: str(cache))
    return cache


def _partials(root):
    return [f for _r, _d, fs in os.walk(root) for f in fs if f.endswith(".partial")]


def _roms(host):
    host.mkdir()
    out = []
    for name, code in (("Um", b"AAAE"), ("Dois", b"BBBE"), ("Tres", b"CCCE")):
        p = host / f"{name}.nds"
        make_nds(str(p), title=name.upper().encode(), code=code, maker=b"01",
                 payload=b"\x11" * 4096)
        (host / f"{name}.sav").write_bytes(b"save")
        out.append(str(p))
    return out


def _cancel_during(monkeypatch, module, target):
    """Pede o cancelamento depois do primeiro bloco do arquivo ``target``."""
    real = sdio.copy_fast

    def copy(src, dst, *a, cancel_check=None, **k):
        if os.path.basename(src) != target:
            return real(src, dst, *a, cancel_check=cancel_check, **k)
        calls = []

        def check():
            calls.append(1)
            if len(calls) == 2:
                assert os.path.exists(f"{dst}.partial")
                progress.request_cancel()
            if cancel_check is not None:
                cancel_check()

        return real(src, dst, *a, chunk_size=512, cancel_check=check, **k)

    monkeypatch.setattr(module, "copy_fast", copy)


def test_copy_fast_cancel_preserves_destination(tmp_path):
    src, dst = tmp_path / "a", tmp_path / "b"
    src.write_bytes(b"n" * 4096)
    dst.write_bytes(b"antigo")
    progress.request_cancel()
    with pytest.raises(progress.OperationCancelled):
        sdio.copy_fast(str(src), str(dst), cancel_check=progress.check_cancelled)
    assert dst.read_bytes() == b"antigo"
    assert not _partials(tmp_path)


def test_import_roms_cancel_keeps_finished_games(fake_sd, tmp_path, staging, monkeypatch):
    paths = _roms(tmp_path / "host")
    _cancel_during(monkeypatch, rom_manager, "Dois.nds")
    ok, msg, stats = rom_manager.import_roms(str(fake_sd), paths)
    assert not ok and "cancelada" in msg
    assert stats["cancelled"] is True and stats["imported"] == 1 and stats["saves"] == 1
    names = os.listdir(fake_sd / "roms" / "nds")
    assert sum(n.endswith(".nds") and ("Dois" in n or "Tres" in n) for n in names) == 0
    assert not _partials(fake_sd)
    assert not os.listdir(staging)


def test_import_dspico_cancel_keeps_finished_games(tmp_path, staging, monkeypatch):
    sd = tmp_path / "sd"
    (sd / "Games").mkdir(parents=True)
    paths = _roms(tmp_path / "host")
    _cancel_during(monkeypatch, dspico, "Dois.nds")
    ok, _msg, stats = dspico.import_dspico_games(str(sd), paths)
    assert not ok
    assert stats["cancelled"] is True and stats["copied"] == 1
    assert sorted(os.listdir(sd / "Games")) == ["Um.nds", "Um.sav"]
    assert not _partials(sd)
    assert not os.listdir(staging)


def test_cancel_while_replacing_keeps_old_game(tmp_path, staging, monkeypatch):
    sd = tmp_path / "sd"
    (sd / "Games").mkdir(parents=True)
    old = sd / "Games" / "Dois.nds"
    make_nds(str(old), title=b"DOIS", code=b"BBBE", maker=b"01")
    before = old.read_bytes()
    paths = _roms(tmp_path / "host")
    conflicts = dspico.check_dspico_import_conflicts(str(sd), paths)["conflicts"]
    _cancel_during(monkeypatch, dspico, "Dois.nds")
    dspico.import_dspico_games(
        str(sd), paths,
        conflict_resolutions={c["conflict_id"]: "replace" for c in conflicts},
    )
    assert old.read_bytes() == before


@pytest.mark.parametrize("which", ["roms", "dspico"])
def test_cancel_while_extracting_cleans_staging(fake_sd, tmp_path, staging, monkeypatch, which):
    paths = _roms(tmp_path / "host")
    zpath = tmp_path / "jogos.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        for p in paths:
            zf.write(p, arcname=os.path.basename(p))
    real = zipfile.ZipFile.extract
    extracted = []

    def extract(self, member, *a, **k):
        extracted.append(member)
        progress.request_cancel()
        return real(self, member, *a, **k)

    monkeypatch.setattr(zipfile.ZipFile, "extract", extract)
    fn = rom_manager.import_roms if which == "roms" else dspico.import_dspico_games
    ok, _msg, stats = fn(str(fake_sd), [str(zpath)])
    assert not ok and stats["cancelled"] is True
    assert len(extracted) == 1
    assert not os.listdir(staging)


def test_dspico_item_error_hides_nas(tmp_path, staging, monkeypatch):
    from core import privacy

    sd = tmp_path / "sd"
    (sd / "Games").mkdir(parents=True)
    paths = _roms(tmp_path / "host")[:1]
    monkeypatch.setattr(privacy, "_seen_network", {"/Volumes/cofre"})

    def boom(*_a, **_k):
        raise OSError(5, "I/O error", "/Volumes/cofre/Um.nds")

    monkeypatch.setattr(dspico, "copy_fast", boom)
    logs = []
    _ok, msg, stats = dspico.import_dspico_games(str(sd), paths, log_callback=logs.append)
    assert "cofre" not in f"{msg}{stats}{logs}"
    assert "[NAS]" in stats["items"][0]["error"]


def test_progress_keeps_cancelling_state():
    seen = []
    t = progress.ProgressTracker("import_roms", emit_fn=seen.append)
    t.tick(force=True)
    assert "cancelling" not in seen[-1]
    progress.request_cancel()
    t.tick(force=True)
    assert seen[-1]["cancelling"] is True
