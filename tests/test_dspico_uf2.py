"""UF2 do DSPico: parser estrito, allowlist do híbrido e gravação no RPI-RP2."""

from __future__ import annotations

import errno
import hashlib
import os
import struct
import sys

import pytest

from core import dspico, dspico_uf2 as uf2

posix_volume = pytest.mark.skipif(
    sys.platform == "win32",
    reason="no Windows a letra da unidade some junto com o volume",
)

INFO = "UF2 Bootloader v3.0\r\nModel: Raspberry Pi RP2\r\nBoard-ID: {}\r\n"


def make_block(i, count, **over):
    f = {
        "m0": uf2.UF2_MAGIC_START0,
        "m1": uf2.UF2_MAGIC_START1,
        "flags": uf2.UF2_FLAG_FAMILY_ID,
        "addr": uf2.FLASH_BASE + i * 256,
        "payload": 256,
        "no": i,
        "total": count,
        "family": uf2.RP2040_FAMILY_ID,
        "end": uf2.UF2_MAGIC_END,
    }
    f.update(over)
    head = struct.pack(
        "<8I", f["m0"], f["m1"], f["flags"], f["addr"], f["payload"], f["no"],
        f["total"], f["family"],
    )
    return head + bytes([i & 0xFF]) * 476 + struct.pack("<I", f["end"])


def make_uf2(count=300, bad=None, **over):
    return b"".join(
        make_block(i, count, **(over if i == bad else {})) for i in range(count)
    )


@pytest.fixture
def rp2(tmp_path):
    vol = tmp_path / "RPI-RP2"
    vol.mkdir()
    (vol / "INFO_UF2.TXT").write_text(INFO.format("RPI-RP2"))
    return vol


@pytest.fixture
def known(tmp_path, monkeypatch):
    """UF2 sintético na allowlist."""
    data = make_uf2()
    src = tmp_path / "hibrido.uf2"
    src.write_bytes(data)
    monkeypatch.setitem(
        uf2.KNOWN_HYBRID_UF2,
        hashlib.sha256(data).hexdigest(),
        {"label": "Teste", "file_name": "T.uf2", "size": len(data), "ntrboot_retail": True},
    )
    return src, data


@pytest.fixture(autouse=True)
def _fast_wait(monkeypatch):
    monkeypatch.setattr(uf2, "EJECT_TIMEOUT_SEC", 0.02)
    monkeypatch.setattr(uf2, "EJECT_POLL_SEC", 0.001)


def flash(*args):
    res = uf2.flash_known_uf2(*args)
    assert res["success"] is (res["error"] is None)
    assert not (res["success"] and res.get("uncertain"))
    return res["success"], res["message"] or res["error"]


class FakeOut:
    """Arquivo no volume; simula erros e o reinício do cartucho."""

    def __init__(self, path, vol, *, fail_at=None, vanish=None):
        self._f = open(path, "wb", buffering=0)
        self.vol, self.fail_at, self.vanish = vol, fail_at, vanish
        self.done = 0

    def _eject(self):
        info = self.vol / "INFO_UF2.TXT"
        if info.exists():
            info.unlink()

    def fileno(self):
        return self._f.fileno()

    def write(self, chunk):
        if self.fail_at is not None and self.done >= self.fail_at:
            if self.vanish == "write":
                self._eject()
            raise OSError(errno.EIO, "Input/output error")
        n = self._f.write(chunk)
        self.done += n
        return n

    def close(self):
        self._f.close()
        if self.vanish in ("clean", "close"):
            self._eject()
        if self.vanish == "close":
            raise OSError(errno.EIO, "Input/output error")


def patch_open(monkeypatch, vol, **kw):
    real = open

    def fake(path, mode="r", *a, **k):
        if mode == "wb" and str(path).startswith(str(vol)):
            return FakeOut(path, vol, **kw)
        return real(path, mode, *a, **k)

    monkeypatch.setattr(uf2, "open", fake, raising=False)


# --- Parser -----------------------------------------------------------------


def test_parse_ok():
    info = uf2.parse_uf2(make_uf2(4))
    assert info == {"blocks": 4, "start": 0x10000000, "end": 0x10000400}


@pytest.mark.parametrize(
    "over",
    [
        {"m0": 0},
        {"m1": 0},
        {"end": 0},
        {"no": 7},
        {"total": 9},
        {"flags": 0},
        {"flags": 0x2001},
        {"flags": 0x3000},
        {"family": 0xE48BFF59},  # RP2350
        {"payload": 0},
        {"payload": 477},
        {"addr": 0x10000001},
        {"addr": 0x0FFFFF00},
        {"addr": 0x10200000},
        {"addr": 0x10000000},  # repete o bloco 0
    ],
)
def test_parse_rejects_bad_block(over):
    with pytest.raises(uf2.Uf2Error):
        uf2.parse_uf2(make_uf2(4, bad=2, **over))


def test_parse_rejects_sizes():
    for data in (b"", make_uf2(2)[:-1], make_uf2(3)[:1024], b"\0" * 512):
        with pytest.raises(uf2.Uf2Error):
            uf2.parse_uf2(data)


def test_read_caps_size(tmp_path):
    big = tmp_path / "x.uf2"
    with open(big, "wb") as f:
        f.truncate(uf2.MAX_UF2_BYTES + 512)
    res = uf2.inspect_uf2(str(big))
    assert res["success"] is False
    assert "grande" in res["error"]


# --- Identificação ----------------------------------------------------------


def test_inspect_unknown_and_known(tmp_path, known):
    src, data = known
    res = uf2.inspect_uf2(str(src))
    assert res["success"] and res["known"] and res["label"] == "Teste"
    assert res["size"] == len(data)
    other = tmp_path / "outro.uf2"
    other.write_bytes(make_uf2(5))
    res = uf2.inspect_uf2(str(other))
    assert res["success"] is True and res["known"] is False
    assert res["sha256"] and res["message"]


def test_inspect_invalid_and_missing(tmp_path):
    assert uf2.inspect_uf2(str(tmp_path / "nada.uf2"))["success"] is False
    assert uf2.inspect_uf2("a\0b")["success"] is False
    bad = tmp_path / "rom.uf2"
    bad.write_bytes(b"x" * 1024)
    res = uf2.inspect_uf2(str(bad))
    assert res["success"] is False and res["error"]


def test_allowlist_is_exactly_the_two_retail_builds():
    assert {v["file_name"]: v["size"] for v in uf2.KNOWN_HYBRID_UF2.values()} == {
        "DSpico_Hybrid_B9S-1.3_GCD.uf2": 1416192,
        "dspico-hybrid-b9s1.4-gcd.1.uf2": 1418240,
    }
    assert not set(uf2.KNOWN_HYBRID_UF2) & set(uf2.REFUSED_HYBRID_UF2)


def test_refused_build_explains_and_is_not_written(tmp_path, rp2, monkeypatch):
    data = make_uf2(6)
    src = tmp_path / "dev.uf2"
    src.write_bytes(data)
    monkeypatch.setitem(
        uf2.REFUSED_HYBRID_UF2,
        hashlib.sha256(data).hexdigest(),
        {"label": "dev", "reason": "só para desenvolvimento"},
    )
    ok, msg = flash(str(rp2), str(src))
    assert ok is False and "desenvolvimento" in msg
    assert os.listdir(rp2) == ["INFO_UF2.TXT"]


# --- Gravação ---------------------------------------------------------------


def test_flash_success_needs_clean_flush_and_eject(rp2, known, monkeypatch):
    src, data = known
    patch_open(monkeypatch, rp2, vanish="clean")
    logs = []
    ok, msg = flash(str(rp2), str(src), logs.append)
    assert ok is True, msg
    assert (rp2 / "T.uf2").read_bytes() == data
    assert any("não oficial" in line for line in logs)


@pytest.mark.parametrize("where", ["fsync", "close"])
def test_late_error_with_eject_is_uncertain(rp2, known, monkeypatch, where):
    """Cabo solto no flush e reinício normal são indistinguíveis: não é sucesso."""
    src, _ = known

    def boom(_fd):
        (rp2 / "INFO_UF2.TXT").unlink()
        raise OSError(errno.ENXIO, "Device not configured")

    if where == "fsync":
        monkeypatch.setattr(uf2.os, "fsync", boom)
    else:
        patch_open(monkeypatch, rp2, vanish="close")
    logs = []
    res = uf2.flash_known_uf2(str(rp2), str(src), logs.append)
    assert res["success"] is False and res["uncertain"] is True
    assert res["message"] is None
    assert res["error"].startswith("Enviado, mas sem confirmação")
    assert "BOOTSEL" in res["error"]
    assert not any("✅" in line for line in logs)


def test_build_without_retail_ntrboot_is_refused(rp2, known, monkeypatch):
    src, data = known
    digest = hashlib.sha256(data).hexdigest()
    monkeypatch.setitem(uf2.KNOWN_HYBRID_UF2[digest], "ntrboot_retail", False)
    ok, msg = flash(str(rp2), str(src))
    assert ok is False and "varejo" in msg
    assert os.listdir(rp2) == ["INFO_UF2.TXT"]


def test_io_error_after_the_write_is_never_success(rp2, known, monkeypatch):
    """Cabo com mau contato: INFO_UF2.TXT ilegível não prova que o volume sumiu."""
    src, _ = known
    patch_open(monkeypatch, rp2)
    real = os.stat

    def stat(path, *a, **k):
        if str(path).endswith("INFO_UF2.TXT") and (rp2 / "T.uf2").exists():
            raise OSError(errno.EIO, "Input/output error")
        return real(path, *a, **k)

    monkeypatch.setattr(uf2, "_same_volume", lambda *_a: True)
    monkeypatch.setattr(uf2.os, "stat", stat)
    logs = []
    res = uf2.flash_known_uf2(str(rp2), str(src), logs.append)
    assert res["success"] is False and res["uncertain"] is True
    assert not any("✅" in line for line in logs)


@posix_volume
def test_missing_info_file_on_a_mounted_volume_is_uncertain(rp2, known, monkeypatch):
    src, _ = known
    patch_open(monkeypatch, rp2, vanish="clean")
    monkeypatch.setattr(uf2.os.path, "ismount", lambda p: str(p) == str(rp2))
    res = uf2.flash_known_uf2(str(rp2), str(src))
    assert res["success"] is False and res["uncertain"] is True


@pytest.mark.parametrize("code", [errno.ENOENT, errno.ENODEV, errno.ENXIO])
def test_volume_is_gone_only_after_consecutive_reads(monkeypatch, code):
    states = []
    real = os.stat

    def stat(path, *a, **k):
        if not str(path).startswith("/Volumes/RPI-RP2"):
            return real(path, *a, **k)
        if states.pop(0):
            raise OSError(code, "gone")

    monkeypatch.setattr(uf2.os, "stat", stat)
    monkeypatch.setattr(uf2.os.path, "ismount", lambda _p: False)
    monkeypatch.setattr(uf2, "EJECT_TIMEOUT_SEC", 60)
    states[:] = [1, 1, 0, 1, 1, 1]
    assert uf2._wait_volume_gone("/Volumes/RPI-RP2") is True and states == []
    monkeypatch.setattr(uf2, "EJECT_TIMEOUT_SEC", 0)
    states[:] = [1, 1, 0]  # sumiu por um instante e voltou
    assert uf2._wait_volume_gone("/Volumes/RPI-RP2") is False and states == []


def test_volume_swapped_before_the_write_is_failure(rp2, known, monkeypatch):
    src, data = known
    monkeypatch.setattr(uf2, "_same_volume", lambda *_a: False)
    ok, msg = flash(str(rp2), str(src))
    assert ok is False and "o volume mudou" in msg and f"0 de {len(data)}" in msg
    assert not (rp2 / "T.uf2").exists()


@posix_volume
def test_same_volume_compares_the_device(rp2, tmp_path, monkeypatch):
    with open(tmp_path / "x", "wb") as f:
        assert uf2._same_volume(str(rp2), f.fileno()) is True
        (rp2 / "INFO_UF2.TXT").unlink()
        assert uf2._same_volume(str(rp2), f.fileno()) is False


@pytest.mark.parametrize("stall", [False, True])
def test_short_writes_continue_and_a_stall_is_failure(rp2, known, monkeypatch, stall):
    src, data = known
    real = FakeOut.write

    def short(self, chunk):
        if stall and self.done >= 1000:
            return 0
        return real(self, chunk[:1000])

    monkeypatch.setattr(FakeOut, "write", short)
    patch_open(monkeypatch, rp2, vanish="clean")
    ok, msg = flash(str(rp2), str(src))
    assert ok is not stall, msg
    if stall:
        assert f"1000 de {len(data)}" in msg and "escrita interrompida" in msg
        assert not (rp2 / "T.uf2").exists()
    else:
        assert (rp2 / "T.uf2").read_bytes() == data


def test_flash_volume_still_there_is_distinct(rp2, known):
    src, _ = known
    ok, msg = flash(str(rp2), str(src))
    assert ok is False
    assert "Os bytes foram gravados" in msg and "continua conectado" in msg


def test_flash_fsync_error_with_volume_present_is_failure(rp2, known, monkeypatch):
    src, _ = known

    def boom(_fd):
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(uf2.os, "fsync", boom)
    ok, msg = flash(str(rp2), str(src))
    assert ok is False and "não confirmou o fim" in msg
    assert not (rp2 / "T.uf2").exists()


@pytest.mark.parametrize("fail_at", [0, 65536])
@pytest.mark.parametrize("vanish", [None, "write"])
def test_early_write_error_is_failure(rp2, known, monkeypatch, fail_at, vanish):
    src, data = known
    assert len(data) > 65536
    patch_open(monkeypatch, rp2, fail_at=fail_at, vanish=vanish)
    ok, msg = flash(str(rp2), str(src))
    assert ok is False
    assert f"{fail_at} de {len(data)}" in msg
    assert not (rp2 / "T.uf2").exists()


def test_flash_refuses_rp2350_and_missing_info(tmp_path, known):
    src, _ = known
    vol = tmp_path / "RP2350"
    vol.mkdir()
    ok, msg = flash(str(vol), str(src))
    assert ok is False and "INFO_UF2" in msg
    (vol / "INFO_UF2.TXT").write_text(INFO.format("RP2350"))
    ok, msg = flash(str(vol), str(src))
    assert ok is False and "RP2350" in msg
    assert os.listdir(vol) == ["INFO_UF2.TXT"]


def test_flash_reads_source_once(rp2, known, monkeypatch):
    """Trocar o arquivo depois da leitura não muda o que é gravado."""
    src, data = known
    real = uf2.read_uf2_bytes
    calls = []

    def read_then_swap(path):
        out = real(path)
        calls.append(path)
        src.write_bytes(b"trocado")
        return out

    monkeypatch.setattr(uf2, "read_uf2_bytes", read_then_swap)
    patch_open(monkeypatch, rp2, vanish="clean")
    ok, _ = flash(str(rp2), str(src))
    assert ok and len(calls) == 1
    assert (rp2 / "T.uf2").read_bytes() == data


# --- Fluxo oficial (LNH) usa a mesma rotina ---------------------------------


@pytest.fixture
def official(tmp_path, monkeypatch):
    from core import cache_pins

    data = make_uf2()
    cached = tmp_path / "DSpico.uf2"
    cached.write_bytes(data)
    monkeypatch.setattr(dspico, "dspico_firmware_uf2_ready", lambda: True)
    monkeypatch.setattr(dspico, "ensure_cached", lambda *_a, **_k: str(cached))
    monkeypatch.setitem(
        cache_pins.PINNED_SHA256, "dspico_firmware_uf2", hashlib.sha256(data).hexdigest()
    )
    return cached


def test_official_early_io_error_is_not_success(rp2, official, monkeypatch):
    patch_open(monkeypatch, rp2, fail_at=0, vanish="write")
    ok, msg = dspico.flash_dspico_firmware(str(rp2))
    assert ok is False and "incompleto" in msg


def test_official_late_error_is_not_success(rp2, official, monkeypatch):
    patch_open(monkeypatch, rp2, vanish="close")
    ok, msg = dspico.flash_dspico_firmware(str(rp2))
    assert ok is False and "sem confirmação" in msg


def test_official_success_and_hash_check(rp2, official, monkeypatch):
    patch_open(monkeypatch, rp2, vanish="clean")
    ok, msg = dspico.flash_dspico_firmware(str(rp2))
    assert ok is True, msg
    (rp2 / "INFO_UF2.TXT").write_text(INFO.format("RPI-RP2"))
    official.write_bytes(make_uf2(7))
    ok, msg = dspico.flash_dspico_firmware(str(rp2))
    assert ok is False and "SHA-256" in msg


def test_resolve_rp2_volume_requires_listed(rp2, monkeypatch):
    monkeypatch.setattr(dspico, "list_rp2_volumes", lambda: [])
    assert dspico.resolve_rp2_volume(str(rp2)) is None
    monkeypatch.setattr(
        dspico, "list_rp2_volumes", lambda: [{"name": "x", "mount_path": str(rp2)}]
    )
    assert dspico.resolve_rp2_volume(str(rp2) + os.sep) == str(rp2)
    assert dspico.resolve_rp2_volume("/tmp\0") is None
