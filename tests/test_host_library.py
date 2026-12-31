"""Biblioteca do computador: pasta local ou NAS montado → lote → importação."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time

import pytest

import app as app_mod
from core import archive_roms, host_library as hl, progress
from tests.conftest import make_nds


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    for mod in (hl, archive_roms):
        monkeypatch.setattr(mod, "CACHE_DIR", str(cache))
        monkeypatch.setattr(mod, "ensure_cache_dir", lambda: str(cache))
    monkeypatch.setattr(hl, "_index", {})
    monkeypatch.setattr(hl, "_batches", {})
    # Por padrão tudo se comporta como NAS (passa pela cópia temporária).
    monkeypatch.setattr(hl, "_on_system_disk", lambda p: False)
    progress.end_operation()
    yield cache
    hl.shutdown()


@pytest.fixture
def nas(tmp_path):
    root = tmp_path / "cofre"
    (root / "DS").mkdir(parents=True)
    make_nds(str(root / "DS" / "Kart.nds"), title=b"KART", code=b"AMCE", maker=b"01")
    (root / "DS" / "Kart.sav").write_bytes(b"save")
    (root / "gba").mkdir()
    (root / "gba" / "Metroid.gba").write_bytes(b"\x01" * 5000)
    (root / "leia.txt").write_text("nada")
    (root / ".oculta").mkdir()
    (root / ".oculta" / "x.nds").write_bytes(b"x")
    return root


@pytest.fixture
def card(tmp_path):
    sd = tmp_path / "SD"
    (sd / "Games").mkdir(parents=True)
    return sd


def _scan(nas):
    sid = hl.add_source(str(nas))["id"]
    return sid, {i["name"]: i for i in hl.scan_source(sid)["items"]}


def _staging(cache):
    return [n for n in os.listdir(cache) if n.startswith("host_library_")]


# --- fontes


def test_sources_persist_without_exposing_path(nas):
    s = hl.add_source(str(nas))
    assert s == {"id": s["id"], "label": "cofre", "remote": False, "locked": False}
    assert hl.add_source(str(nas)) == s
    assert hl.list_sources() == [s]
    if os.name == "posix":
        assert os.stat(hl._store_path()).st_mode & 0o777 == 0o600
    hl.remove_source(s["id"])
    assert hl.list_sources() == [] and (nas / "DS" / "Kart.nds").exists()
    with pytest.raises(hl.LibraryError):
        hl.remove_source(s["id"])


def test_corrupt_store_is_never_overwritten(nas):
    with open(hl._store_path(), "w") as f:
        f.write("{quebrado")
    with pytest.raises(hl.LibraryError):
        hl.add_source(str(nas))
    assert open(hl._store_path()).read() == "{quebrado"


# --- índice


def test_scan_lists_only_games(nas):
    _sid, items = _scan(nas)
    assert set(items) == {"Kart.nds", "Metroid.gba"}
    assert items["Kart.nds"]["folder"] == "DS" and items["Kart.nds"]["saves"] == 1
    assert "dspico" in items["Kart.nds"]["targets"]
    assert str(nas) not in json.dumps(items)


@pytest.mark.skipif(os.name != "posix", reason="symlink")
def test_scan_and_fetch_refuse_symlinks(nas, card, tmp_path):
    secret = tmp_path / "fora.nds"
    secret.write_bytes(b"x")
    (nas / "link.nds").symlink_to(secret)
    sid, items = _scan(nas)
    assert "link.nds" not in items
    # Trocado por um atalho depois da listagem.
    (nas / "DS" / "Kart.nds").unlink()
    (nas / "DS" / "Kart.nds").symlink_to(secret)
    with pytest.raises(hl.LibraryError):
        hl.fetch_items(sid, [items["Kart.nds"]["id"]], str(card), "dspico")


def test_scan_missing_folder_is_clear_and_private(nas):
    sid = hl.add_source(str(nas / "sumiu"))["id"]
    with pytest.raises(hl.LibraryError) as e:
        hl.scan_source(sid)
    assert str(nas) not in str(e.value)


def test_scan_limit(nas, monkeypatch):
    monkeypatch.setattr(hl, "MAX_ITEMS", 1)
    sid = hl.add_source(str(nas))["id"]
    res = hl.scan_source(sid)
    assert res["truncated"] is True and len(res["items"]) == 1


# --- lote


def test_fetch_copies_game_with_save_and_releases(nas, card, env):
    sid, items = _scan(nas)
    res = hl.fetch_items(sid, [items["Kart.nds"]["id"]], str(card), "dspico")
    (path,) = hl.resolve_batch(res["token"])
    assert path.startswith(str(env))
    assert open(path, "rb").read() == (nas / "DS" / "Kart.nds").read_bytes()
    assert os.path.exists(os.path.splitext(path)[0] + ".sav")
    hl.release_batch(res["token"])
    assert not _staging(env) and hl.resolve_batch(res["token"]) == []
    assert (nas / "DS" / "Kart.nds").exists()


def test_same_name_in_two_folders_does_not_collide(nas, card):
    (nas / "outra").mkdir()
    (nas / "outra" / "Kart.nds").write_bytes(b"outro")
    sid = hl.add_source(str(nas))["id"]
    ids = [i["id"] for i in hl.scan_source(sid)["items"] if i["name"] == "Kart.nds"]
    paths = hl.resolve_batch(hl.fetch_items(sid, ids, str(card), "dspico")["token"])
    assert len({open(p, "rb").read() for p in paths}) == 2


def test_local_disk_skips_staging(nas, card, env, monkeypatch):
    monkeypatch.setattr(hl, "_on_system_disk", lambda p: True)
    sid, items = _scan(nas)
    token = hl.fetch_items(sid, [items["Kart.nds"]["id"]], str(card), "dspico")["token"]
    assert hl.resolve_batch(token) == [os.path.realpath(nas / "DS" / "Kart.nds")]
    hl.release_batch(token)
    assert (nas / "DS" / "Kart.nds").exists() and not _staging(env)


def test_fetch_rejects_bad_requests(nas, card, monkeypatch):
    sid, items = _scan(nas)
    ok = items["Kart.nds"]["id"]
    for ids, mount, target in (
        ([], card, "dspico"),
        (["../../etc/passwd"], card, "dspico"),
        ([ok], card, "outro"),
        ([ok], nas, "dspico"),  # a pasta é o próprio cartão
    ):
        with pytest.raises(hl.LibraryError):
            hl.fetch_items(sid, ids, str(mount), target)


def test_fetch_checks_free_space(nas, card, env, monkeypatch):
    sid, items = _scan(nas)
    usage = type("U", (), {"free": 10})
    monkeypatch.setattr(hl.shutil, "disk_usage", lambda p: usage)
    with pytest.raises(hl.LibraryError, match="espaço"):
        hl.fetch_items(sid, [items["Kart.nds"]["id"]], str(card), "dspico")
    assert not _staging(env)


def test_file_changing_during_copy_is_refused(nas, card, env, monkeypatch):
    sid, items = _scan(nas)
    src = nas / "gba" / "Metroid.gba"
    real = progress.ProgressTracker.add_bytes

    def grow(self, n):
        with open(src, "ab") as f:
            f.write(b"!")
        real(self, n)

    monkeypatch.setattr(progress.ProgressTracker, "add_bytes", grow)
    with pytest.raises(hl.LibraryError, match="mudou"):
        hl.fetch_items(sid, [items["Metroid.gba"]["id"]], str(card), "dspico")
    assert not _staging(env)


# --- NAS travado


@pytest.fixture
def frozen(monkeypatch):
    """Leitura presa no sistema, como um NAS que caiu."""
    entered, release = threading.Event(), threading.Event()
    real = hl._LocalFile.open_at

    def stuck(*a):
        entered.set()
        release.wait(10)
        return real(*a)

    monkeypatch.setattr(hl._LocalFile, "open_at", stuck)
    yield entered, release
    release.set()


def _wait_no_staging(cache):
    end = time.monotonic() + 5
    while _staging(cache) and time.monotonic() < end:
        time.sleep(0.02)
    assert not _staging(cache)


def test_stalled_source_gives_up_and_cleans_later(nas, card, env, frozen, monkeypatch):
    sid, items = _scan(nas)
    monkeypatch.setattr(hl, "STALL_SEC", 0.2)
    with pytest.raises(hl.LibraryError, match="parou de responder"):
        hl.fetch_items(sid, [items["Kart.nds"]["id"]], str(card), "dspico")
    assert not hl._JOB_LOCK.locked()
    frozen[1].set()
    _wait_no_staging(env)
    assert hl._batches == {}


def test_cancel_frozen_read_without_op_lock(nas, card, env, frozen, monkeypatch):
    """Durante a leitura o OP_LOCK está livre: a janela pode fechar."""
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    sid, items = _scan(nas)
    api = app_mod.Api()
    out = {}
    t = threading.Thread(
        target=lambda: out.update(
            api.fetch_library_items(str(card), sid, [items["Kart.nds"]["id"]], "dspico")
        )
    )
    t.start()
    assert frozen[0].wait(5)
    assert not app_mod.OP_LOCK.locked()
    api.cancel_op()
    t.join(2)
    assert not t.is_alive()
    assert out["success"] is False and out["cancelled"] is True
    # O pedido não pode vazar para a próxima operação no cartão.
    assert not progress.is_cancelled()
    frozen[1].set()
    _wait_no_staging(env)


# --- API


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(app_mod, "preflight", lambda *a, **k: (True, "ok", {}))
    return app_mod.Api()


@pytest.mark.parametrize("target", ["dspico", "twilight"])
def test_api_full_flow(api, nas, card, env, target):
    class Picker:
        def open_folder(self, **_k):
            return False, str(nas)

    api.set_file_picker(Picker())
    added = api.add_library_source()
    listed = api.list_library_sources()
    scanned = api.scan_library_source(added["source"]["id"])
    assert str(nas) not in json.dumps([added, listed, scanned])
    ids = [i["id"] for i in scanned["items"]]
    token = api.fetch_library_items(str(card), added["source"]["id"], ids, target)["token"]
    if target == "dspico":
        assert api.check_dspico_import_conflicts(str(card), [token])["job_count"] == 2
        res = api.import_dspico_games(str(card), [token], "", {}, True, False)
        root = card / "Games"
    else:
        assert api.check_rom_import_conflicts(str(card), [token])["job_count"] == 2
        res = api.import_roms(str(card), [token])
        root = card / "roms"
    assert res["success"], res
    names = {p.suffix for p in root.rglob("*") if p.is_file()}
    assert names == {".nds", ".sav", ".gba"}
    assert api.release_library_batch(token)["success"] and not _staging(env)
    assert api.import_dspico_games(str(card), [token])["success"] is False


def test_api_rejects_bad_types(api, card):
    for res in (
        api.scan_library_source(5),
        api.remove_library_source(None),
        api.fetch_library_items(str(card), "x", "abc", "dspico"),
        api.fetch_library_items(None, "x", [], "dspico"),
        api.add_library_source(),
    ):
        assert res["success"] is False and res["error"]


def test_shutdown_removes_batches(nas, card, env):
    sid, items = _scan(nas)
    hl.fetch_items(sid, [items["Kart.nds"]["id"]], str(card), "dspico")
    assert _staging(env)
    hl.shutdown()
    assert not _staging(env)


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="permissão POSIX")
def test_scan_counts_unreadable_folders(nas):
    locked = nas / "trancada"
    locked.mkdir()
    locked.chmod(0)
    try:
        sid = hl.add_source(str(nas))["id"]
        res = hl.scan_source(sid)
        assert (res["skipped_folders"], res["truncated"]) == (1, False)
        assert len(res["items"]) == 2
    finally:
        locked.chmod(0o700)


def test_shutdown_removes_staging_of_a_stuck_read(nas, card, env, frozen, monkeypatch):
    sid, items = _scan(nas)
    monkeypatch.setattr(hl, "_SHUTDOWN_WAIT_SEC", 0.2)
    out = []

    def fetch():
        try:
            hl.fetch_items(sid, [items["Kart.nds"]["id"]], str(card), "dspico")
        except progress.OperationCancelled:
            out.append("cancelado")

    t = threading.Thread(target=fetch)
    t.start()
    assert frozen[0].wait(5)
    hl.shutdown()
    assert not _staging(env)
    t.join(2)
    assert out == ["cancelado"]


def test_shutdown_kills_a_tool_whose_thread_is_stuck(monkeypatch):
    job = hl._Job()
    job.proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    monkeypatch.setattr(hl, "_live", [job])
    monkeypatch.setattr(hl, "_SHUTDOWN_WAIT_SEC", 0.1)
    try:
        hl.shutdown()
        assert job.abort.is_set() and job.proc.poll() is not None
    finally:
        job.proc.kill()
        job.proc.wait(5)
