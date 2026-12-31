"""Patch local: base conferida, original intacto, resultado sempre em arquivo novo."""

from __future__ import annotations

import json
import os
import random
import threading
import time
import zlib

import pytest

import app as app_mod
from core import archive_roms, cache, disks, host_library as hl, progress, rom_patch as rp
from core.host_library import LibraryError
from tests.conftest import make_nds


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    folder = tmp_path / "cache"
    folder.mkdir()
    for mod in (hl, archive_roms):
        monkeypatch.setattr(mod, "CACHE_DIR", str(folder))
        monkeypatch.setattr(mod, "ensure_cache_dir", lambda: str(folder))
    monkeypatch.setattr(hl, "_batches", {})
    monkeypatch.setattr(rp, "_picks", {})
    monkeypatch.setattr(disks, "get_mounted_drives", lambda **_k: [])
    progress.end_operation()
    yield folder
    hl.shutdown()


def num(n):
    out = bytearray()
    while True:
        x = n & 0x7F
        n >>= 7
        if not n:
            out.append(0x80 | x)
            return bytes(out)
        out.append(x)
        n -= 1


def act(kind, length, rel=None, data=b""):
    out = num(((length - 1) << 2) | kind)
    if rel is not None:
        out += num((abs(rel) << 1) | (rel < 0))
    return out + data


def bps(src, dst, actions, *, dst_size=None, meta=b""):
    body = b"BPS1" + num(len(src)) + num(len(dst) if dst_size is None else dst_size)
    body += num(len(meta)) + meta + actions
    body += zlib.crc32(src).to_bytes(4, "little") + zlib.crc32(dst).to_bytes(4, "little")
    return body + zlib.crc32(body).to_bytes(4, "little")


SRC = random.Random(7).randbytes(5000)
# As quatro ações, com offsets negativos e repetição sobreposta.
DST = SRC[:1000] + b"TRADUZIDO" + SRC[3000:3500] + SRC[2900:3000] + b"ab" * 50
ACTIONS = (
    act(0, 1000)
    + act(1, 9, data=b"TRADUZIDO")
    + act(2, 500, 3000)
    + act(2, 100, -600)
    + act(1, 2, data=b"ab")
    + act(3, 98, 1609)
)


@pytest.fixture
def pc(tmp_path):
    folder = tmp_path / "Jogos"
    folder.mkdir()
    (folder / "Jogo.gba").write_bytes(SRC)
    (folder / "pt.bps").write_bytes(bps(SRC, DST, ACTIONS, meta=b"<xml/>"))
    return folder


def run(rom, patch, folder="", mount=""):
    fid = rp.remember_pick("folder", str(folder))["id"] if folder else ""
    return rp.apply_patch(
        rp.remember_pick("rom", str(rom))["id"], rp.remember_pick("patch", str(patch))["id"], fid, str(mount)
    )


def clean(pc, env, names=("Jogo.gba", "pt.bps")):
    """Nada novo na pasta, original igual e nenhuma sobra temporária."""
    assert sorted(os.listdir(pc)) == sorted(names)
    assert (pc / "Jogo.gba").read_bytes() == SRC
    assert not [n for n in os.listdir(env) if n.startswith("host_library_")]


# --- BPS


def test_bps_creates_new_file_and_card_copy(pc, env):
    res = run(pc / "Jogo.gba", pc / "pt.bps")
    assert res["name"] == "Jogo (com patch).gba" and res["verified"] is True
    assert (pc / res["name"]).read_bytes() == DST
    assert (pc / "Jogo.gba").read_bytes() == SRC
    (ready,) = hl.resolve_batch(res["token"])
    assert ready.startswith(str(env)) and open(ready, "rb").read() == DST
    hl.release_batch(res["token"])
    clean(pc, env, ("Jogo.gba", "pt.bps", res["name"]))


def test_never_overwrites_existing_result(pc):
    (pc / "Jogo (com patch).gba").write_bytes(b"meu")
    assert run(pc / "Jogo.gba", pc / "pt.bps")["name"] == "Jogo (com patch) (2).gba"
    assert (pc / "Jogo (com patch).gba").read_bytes() == b"meu"


@pytest.mark.parametrize("rom", [SRC[:-1], SRC[:-1] + b"\x00", b"", SRC + b"\xff" * 10])
def test_bps_wrong_base(pc, env, rom):
    other = pc / "Outro.gba"
    other.write_bytes(rom)
    with pytest.raises(LibraryError, match="não corresponde"):
        run(other, pc / "pt.bps")
    clean(pc, env, ("Jogo.gba", "pt.bps", "Outro.gba"))


def test_bps_already_applied(pc):
    done = pc / "Pronto.gba"
    done.write_bytes(DST)
    with pytest.raises(LibraryError, match="já está com este patch"):
        run(done, pc / "pt.bps")


@pytest.mark.parametrize(
    "data",
    [
        bps(SRC, DST, ACTIONS)[:-5],
        bps(SRC, DST, ACTIONS)[:300] + b"\x00" + bps(SRC, DST, ACTIONS)[301:],
        b"BPS1",
        bps(SRC, DST, act(0, 6000)),
        bps(SRC, DST, act(1, 1000, data=b"x")),
        bps(SRC, DST, act(2, 10, -1)),
        bps(SRC, DST, act(2, 10, 4995)),
        bps(SRC, DST, act(3, 10, 0)),
        bps(SRC, DST, act(0, 100)),
        bps(SRC, DST, b"\x00" * 40),
        bps(SRC, DST, act(0, len(DST))),
        bps(SRC, b"", b""),
    ],
)
def test_bps_malformed(pc, env, data):
    (pc / "pt.bps").write_bytes(data)
    with pytest.raises(LibraryError, match="danificado"):
        run(pc / "Jogo.gba", pc / "pt.bps")
    clean(pc, env)


def test_bps_huge_declared_size_is_refused(pc, env):
    (pc / "pt.bps").write_bytes(bps(SRC, DST, ACTIONS, dst_size=1 << 40))
    with pytest.raises(LibraryError, match="tamanho máximo"):
        run(pc / "Jogo.gba", pc / "pt.bps")
    clean(pc, env)


# --- entrada


@pytest.mark.parametrize(
    ("head", "text"),
    [
        (b"UPS1", "UPS"),
        (b"PATCH", "IPS"),
        (b"%XDZ004%", "xdelta 1"),
        (b"PK\x03\x04", "compactado"),
        (b"MZ\x90\x00", "programa"),
        (b"", "não reconhecido"),
        (b"#!/bin/sh", "não reconhecido"),
    ],
)
def test_other_formats_are_explained(pc, env, head, text):
    (pc / "pt.bps").write_bytes(head)
    with pytest.raises(LibraryError, match=text):
        run(pc / "Jogo.gba", pc / "pt.bps")
    clean(pc, env)


def test_picks_hide_path_and_are_typed(pc):
    rom = rp.remember_pick("rom", str(pc / "Jogo.gba"))
    assert rom == {"id": rom["id"], "name": "Jogo.gba"}
    for kind, name in (("rom", "x.zip"), ("rom", "x.exe"), ("outro", "x.nds")):
        with pytest.raises(LibraryError):
            rp.remember_pick(kind, str(pc / name))
    for a, b in ((rom["id"], rom["id"]), ("../x", None)):
        with pytest.raises(LibraryError):
            rp.apply_patch(a, b)


def test_refuses_to_save_on_the_card(pc, env, tmp_path):
    card = tmp_path / "SD"
    card.mkdir()
    with pytest.raises(LibraryError, match="pasta do computador"):
        run(pc / "Jogo.gba", pc / "pt.bps", card, card)
    assert not os.listdir(card)
    clean(pc, env)


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="permissão POSIX")
def test_read_only_destination(pc, env, tmp_path):
    locked = tmp_path / "so_leitura"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        with pytest.raises(LibraryError, match="Escolha outra pasta") as e:
            run(pc / "Jogo.gba", pc / "pt.bps", locked)
        assert str(tmp_path) not in str(e.value)
    finally:
        locked.chmod(0o700)
    clean(pc, env)


def test_failed_promotion_leaves_nothing(pc, env, monkeypatch):
    monkeypatch.setattr(rp.os, "replace", lambda *a: (_ for _ in ()).throw(OSError("x")))
    with pytest.raises(LibraryError):
        run(pc / "Jogo.gba", pc / "pt.bps")
    clean(pc, env)


# --- xdelta3: ferramenta simulada


def fake_tool(monkeypatch, script):
    def install(folder):
        exe = os.path.join(folder, "xdelta3")
        with open(exe, "w") as f:
            f.write("#!/bin/sh\n" + script)
        os.chmod(exe, 0o700)
        return exe

    monkeypatch.setattr(rp, "_install_xdelta", install)


@pytest.fixture
def xd(pc):
    (pc / "pt.bps").write_bytes(b"\xd6\xc3\xc4\x00resto")
    return pc


posix = pytest.mark.skipif(os.name != "posix", reason="script sh")


@posix
def test_xdelta_command_is_isolated(xd, monkeypatch):
    fake_tool(monkeypatch, 'printf "%s|%s" "$*" "${XDELTA-vazio}" > out\n')
    monkeypatch.setenv("XDELTA", "-s /etc/passwd")
    res = run(xd / "Jogo.gba", xd / "pt.bps")
    assert (xd / res["name"]).read_text() == "-d -D -R -s base patch out|vazio"


@posix
@pytest.mark.parametrize(
    ("script", "text"),
    [
        ("echo 'source file BLAKE3 mismatch' >&2; exit 1", "não corresponde"),
        ("echo 'target window checksum mismatch' >&2; exit 1", "não corresponde"),
        ("echo 'XD3_INVALID_INPUT' >&2; exit 1", "danificado"),
        ("exit 2", "já está"),
        ("exit 0", "danificado"),
        ("cp base out", "já está"),
    ],
)
def test_xdelta_failures(xd, env, monkeypatch, script, text):
    fake_tool(monkeypatch, script)
    with pytest.raises(LibraryError, match=text):
        run(xd / "Jogo.gba", xd / "pt.bps")
    clean(xd, env)


@posix
def test_xdelta_timeout_and_output_limit(xd, env, monkeypatch):
    fake_tool(monkeypatch, "echo aaaaaaaaaaaaaaaaaaaa > out; exec sleep 30")
    monkeypatch.setattr(rp, "XDELTA_TIMEOUT_SEC", 0.3)
    with pytest.raises(LibraryError, match="demorou"):
        run(xd / "Jogo.gba", xd / "pt.bps")
    monkeypatch.setattr(rp, "XDELTA_TIMEOUT_SEC", 30)
    fake_tool(monkeypatch, "cat base base > out; exec sleep 30")
    monkeypatch.setattr(rp, "MAX_ROM_BYTES", len(SRC) + 1)
    with pytest.raises(LibraryError, match="tamanho máximo"):
        run(xd / "Jogo.gba", xd / "pt.bps")
    clean(xd, env)


@posix
def test_cancel_kills_the_tool(xd, env, monkeypatch):
    started = threading.Event()
    procs = []
    real = rp.subprocess.Popen

    def popen(*a, **k):
        procs.append(real(*a, **k))
        started.set()
        return procs[-1]

    fake_tool(monkeypatch, "exec sleep 30")
    monkeypatch.setattr(rp.subprocess, "Popen", popen)
    api = app_mod.Api()
    ids = [rp.remember_pick(k, str(xd / n))["id"] for k, n in (("rom", "Jogo.gba"), ("patch", "pt.bps"))]
    out = {}
    t = threading.Thread(target=lambda: out.update(api.apply_rom_patch(*ids)))
    t.start()
    assert started.wait(5) and not app_mod.OP_LOCK.locked()
    api.cancel_library_read()
    t.join(5)
    assert out["cancelled"] is True and out["success"] is False
    procs[0].wait(5)
    for _ in range(100):
        if not [n for n in os.listdir(env) if n.startswith("host_library_")]:
            break
        threading.Event().wait(0.02)
    clean(xd, env)


@posix
def test_patch_without_checksum(xd, env, monkeypatch):
    note = "echo 'WARNING: this delta has no integrity checksum' >&2\n"
    make_nds(str(xd / "DS.nds"), title=b"JOGO", code=b"AAAE", maker=b"01")
    fake_tool(monkeypatch, note + "cp base out; printf novo >> out")
    res = run(xd / "DS.nds", xd / "pt.bps")
    assert res["verified"] is False
    os.remove(xd / res["name"])
    # Cabeçalho destruído: só pode ser a base errada.
    fake_tool(monkeypatch, note + "head -c 9000 /dev/zero > out")
    with pytest.raises(LibraryError, match="não corresponde"):
        run(xd / "DS.nds", xd / "pt.bps")
    assert sorted(os.listdir(xd)) == ["DS.nds", "Jogo.gba", "pt.bps"]


def test_tool_download_failure_is_clear(xd, env, monkeypatch):
    def offline(_key):
        raise OSError("/Users/x/xdelta")

    monkeypatch.setattr(cache, "ensure_cached", offline)
    with pytest.raises(LibraryError, match="conexão"):
        run(xd / "Jogo.gba", xd / "pt.bps")
    clean(xd, env)


@pytest.mark.parametrize("system", ["Darwin", "Windows", "Linux"])
@pytest.mark.parametrize("machine", ["arm64", "AMD64", "x86_64", "aarch64"])
def test_every_platform_has_a_pinned_tool(monkeypatch, system, machine):
    monkeypatch.setattr(rp.platform, "system", lambda: system)
    monkeypatch.setattr(rp.platform, "machine", lambda: machine)
    key = rp._xdelta_key()
    assert len(cache.PINNED_SHA256[key]) == 64
    assert cache.PIN_META[key]["repo"] == "jmacd/xdelta"
    assert cache.URLS[key].endswith(cache.FILENAMES[key]) and key in cache.MIN_SIZES


# --- API


def test_api_flow_hides_paths_and_imports(pc, tmp_path, monkeypatch):
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(app_mod, "preflight", lambda *a, **k: (True, "ok", {}))
    card = tmp_path / "SD"
    (card / "Games").mkdir(parents=True)
    chosen = iter([pc / "Jogo.gba", pc / "pt.bps"])

    class Picker:
        def open_files(self, **_k):
            return False, [str(next(chosen))]

        def open_folder(self, **_k):
            return True, ""

    api = app_mod.Api()
    api.set_file_picker(Picker())
    rom, patch = api.pick_patch_input("rom"), api.pick_patch_input("patch")
    assert api.pick_patch_input("folder")["cancelled"] is True
    res = api.apply_rom_patch(rom["pick"]["id"], patch["pick"]["id"], "", str(card))
    assert res["success"] and str(tmp_path) not in json.dumps([rom, patch, res])
    assert api.import_dspico_games(str(card), [res["token"]], "", {}, True, False)["success"]
    (copied,) = [p for p in card.rglob("*.gba")]
    assert copied.name == "Jogo (com patch).gba" and copied.read_bytes() == DST
    for bad in (api.pick_patch_input(3), api.apply_rom_patch(None, 1), api.apply_rom_patch("a", "b")):
        assert bad["success"] is False and bad["error"]


# --- cartão e volumes removíveis


@pytest.mark.parametrize("chosen", [True, False])
def test_refuses_any_removable_volume(pc, env, tmp_path, monkeypatch, chosen):
    card = tmp_path / "SD"
    card.mkdir()
    removable = card if chosen else pc  # sem pasta escolhida, o destino é a pasta do jogo
    monkeypatch.setattr(disks, "get_mounted_drives", lambda **_k: [{"mount_path": ""}, {"mount_path": str(removable)}])
    with pytest.raises(LibraryError, match="para o cartão"):
        run(pc / "Jogo.gba", pc / "pt.bps", card if chosen else "")
    assert not os.listdir(card)
    clean(pc, env)


# --- depois que o arquivo existe


RESULT = "Jogo (com patch).gba"


def _hook_replace(monkeypatch, source_suffix, before=lambda: None, after=lambda: None):
    real = os.replace

    def replace(src, dst):
        hit = str(src).endswith(source_suffix)
        if hit:
            before()
        real(src, dst)
        if hit:
            after()

    monkeypatch.setattr(rp.os, "replace", replace)


def _cancel_and_linger():
    hl.request_cancel()
    time.sleep(0.5)


def _no_staging(env):
    end = time.monotonic() + 5
    while time.monotonic() < end:
        if not [n for n in os.listdir(env) if n.startswith("host_library_")]:
            return True
        time.sleep(0.02)
    return False


@pytest.mark.parametrize("moment", ["before", "after"])
def test_cancel_during_promotion_reports_the_file(pc, monkeypatch, moment):
    _hook_replace(monkeypatch, ".partial", **{moment: _cancel_and_linger})
    res = run(pc / "Jogo.gba", pc / "pt.bps")
    assert res["name"] == RESULT and res["card_ready"] is True and res["token"]
    assert (pc / RESULT).read_bytes() == DST
    hl.release_batch(res["token"])


def test_cancel_before_promotion_creates_nothing(pc, env, monkeypatch):
    real = hl._Job.commit

    def commit(job):
        hl.request_cancel()
        real(job)

    monkeypatch.setattr(hl._Job, "commit", commit)
    with pytest.raises(progress.OperationCancelled):
        run(pc / "Jogo.gba", pc / "pt.bps")
    assert _no_staging(env)
    clean(pc, env)


def test_stall_after_promotion_still_reports_the_file(pc, env, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(hl, "STALL_SEC", 0.2)
    _hook_replace(monkeypatch, os.sep + "out", before=lambda: release.wait(10))
    res = run(pc / "Jogo.gba", pc / "pt.bps")
    release.set()
    assert res["name"] == RESULT and (res["token"], res["card_ready"]) == ("", False)
    assert _no_staging(env) and hl._batches == {}


def test_stall_during_promotion_does_not_claim_nothing_was_created(pc, env, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(hl, "STALL_SEC", 0.2)
    _hook_replace(monkeypatch, ".partial", before=lambda: release.wait(10))
    with pytest.raises(LibraryError, match="Confira a pasta antes"):
        run(pc / "Jogo.gba", pc / "pt.bps")
    release.set()
    assert _no_staging(env)
    assert (pc / RESULT).read_bytes() == DST


def test_failure_after_promotion_still_reports_the_file(pc, env, monkeypatch):
    def fail():
        raise OSError("x")

    _hook_replace(monkeypatch, os.sep + "out", before=fail)
    res = run(pc / "Jogo.gba", pc / "pt.bps")
    assert res["name"] == RESULT and res["card_ready"] is False and (pc / RESULT).read_bytes() == DST
    assert _no_staging(env) and hl._batches == {}


# --- download do xdelta3 e fechamento


@posix
def test_slow_tool_download_is_not_a_stalled_folder(xd, monkeypatch):
    fake_tool(monkeypatch, "cp base out; printf novo >> out")
    install = rp._install_xdelta

    def slow(folder):
        time.sleep(0.6)
        return install(folder)

    monkeypatch.setattr(rp, "_install_xdelta", slow)
    monkeypatch.setattr(hl, "STALL_SEC", 0.3)
    assert run(xd / "Jogo.gba", xd / "pt.bps")["name"] == RESULT


def test_cancel_during_tool_download(xd, env, monkeypatch):
    entered, release, out = threading.Event(), threading.Event(), []

    def download(_folder):
        entered.set()
        release.wait(10)
        raise progress.OperationCancelled()

    monkeypatch.setattr(rp, "_install_xdelta", download)

    def apply():
        try:
            run(xd / "Jogo.gba", xd / "pt.bps")
        except progress.OperationCancelled:
            out.append("cancelado")

    t = threading.Thread(target=apply)
    t.start()
    assert entered.wait(5)
    hl.request_cancel()
    t.join(2)
    assert out == ["cancelado"]
    release.set()
    assert _no_staging(env)
    clean(xd, env)


def test_cancelled_download_is_not_a_network_error(xd, env, monkeypatch):
    def cancelled(_key):
        raise progress.OperationCancelled()

    monkeypatch.setattr(cache, "ensure_cached", cancelled)
    with pytest.raises(progress.OperationCancelled):
        run(xd / "Jogo.gba", xd / "pt.bps")
    clean(xd, env)


@posix
def test_shutdown_leaves_no_tool_running(xd, env, monkeypatch):
    started, procs = threading.Event(), []
    real = rp.subprocess.Popen

    def popen(*a, **k):
        procs.append(real(*a, **k))
        started.set()
        return procs[-1]

    fake_tool(monkeypatch, "exec sleep 30")
    monkeypatch.setattr(rp.subprocess, "Popen", popen)

    def apply():
        try:
            run(xd / "Jogo.gba", xd / "pt.bps")
        except (progress.OperationCancelled, LibraryError):
            pass

    t = threading.Thread(target=apply)
    t.start()
    assert started.wait(5)
    hl.shutdown()
    # Sem esperar nada depois: o app já pode estar saindo.
    assert procs[0].poll() is not None
    assert not [n for n in os.listdir(env) if n.startswith("host_library_")]
    t.join(5)
    clean(xd, env)
