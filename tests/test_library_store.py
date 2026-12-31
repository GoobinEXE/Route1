"""Retomada de cópia e limite de espaço da biblioteca."""

from __future__ import annotations

import io
import os
import threading

import pytest

from core import library_store as ls


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(ls, "BLOCK", 1000)
    monkeypatch.setattr(ls, "_CHUNK", 300)
    monkeypatch.setattr(ls, "_RETRY_WAIT_SEC", 0)
    monkeypatch.setattr(ls, "_active", set())


class Src:
    """Origem que registra de onde foi lida e pode cair em um ponto."""

    name, ident, retries = "Jogo.nds", "fonte1:DS/Jogo.nds", 0

    def __init__(self, data, version="v1", resume=True):
        self.data, self.version, self.resume = data, version, resume
        self.fail_at = None
        self.on_read = None
        self.opened = []

    def stat(self):
        return len(self.data), self.version

    def open_at(self, offset):
        offset = offset if self.resume else 0
        self.opened.append(offset)
        src = self

        class Body(io.RawIOBase):
            pos = offset

            def read(self, n=-1):
                if src.on_read:
                    src.on_read(self.pos)
                if src.fail_at is not None:
                    if self.pos >= src.fail_at:
                        raise ls.SourceLost()
                    n = min(n, src.fail_at - self.pos)
                out = src.data[self.pos : self.pos + n]
                self.pos += len(out)
                return out

        return Body(), offset


DATA = bytes(range(256)) * 20  # 5120 bytes: 5 blocos e um pedaço


def pull(src, tmp_path, name="saida", keep=True, progress=None):
    dst = tmp_path / name
    ls.pull(src, str(dst), str(tmp_path), keep=keep, step=lambda: None, progress=progress or (lambda n: None))
    return dst.read_bytes()


def store(tmp_path):
    return sorted(os.listdir(tmp_path / ls.STORE_DIR))


def interrupted(tmp_path, at=2500):
    src = Src(DATA)
    src.fail_at = at
    with pytest.raises(ls.SourceLost):
        pull(src, tmp_path)
    src.fail_at = None
    src.opened.clear()
    return src


def test_resumes_from_last_verified_block(tmp_path):
    src = interrupted(tmp_path)
    seen = []
    assert pull(src, tmp_path, progress=seen.append) == DATA
    assert src.opened == [2000] and seen[0] == 2000 and seen[-1] == len(DATA)


def test_second_copy_does_not_read_the_source(tmp_path):
    src = Src(DATA)
    pull(src, tmp_path, "a")
    assert pull(src, tmp_path, "b") == DATA and src.opened == [0]


@pytest.mark.parametrize("size", [0, 1, 1000, 1001, 3000])
def test_sizes(tmp_path, size):
    src = Src(DATA[:size])
    assert pull(src, tmp_path, "a") == pull(src, tmp_path, "b") == DATA[:size]


def test_corrupt_partial_is_copied_again(tmp_path):
    src = interrupted(tmp_path)
    (part,) = (tmp_path / ls.STORE_DIR).glob("*.part")
    raw = bytearray(part.read_bytes())
    raw[1500] ^= 1
    part.write_bytes(raw)
    assert pull(src, tmp_path) == DATA and src.opened == [1000]


def test_corrupt_finished_copy_is_not_used(tmp_path):
    src = Src(DATA)
    pull(src, tmp_path, "a")
    os.remove(tmp_path / "a")
    (done,) = (tmp_path / ls.STORE_DIR).glob("*.bin")
    done.write_bytes(b"x" * len(DATA))
    assert pull(src, tmp_path, "b") == DATA and src.opened == [0, 0]


def test_changed_between_attempts_starts_from_zero(tmp_path):
    src = interrupted(tmp_path)
    src.data, src.version = DATA[::-1], "v2"
    assert pull(src, tmp_path) == DATA[::-1] and src.opened == [0]


def test_changed_during_copy_starts_from_zero(tmp_path):
    src = Src(DATA)

    def change(pos):
        if pos >= 2000 and src.version == "v1":
            src.data, src.version = DATA[::-1], "v2"

    src.on_read = change
    assert pull(src, tmp_path) == DATA[::-1] and src.opened == [0, 0]
    assert len([n for n in store(tmp_path) if n.endswith(".bin")]) == 1


def test_file_that_never_stops_changing_is_refused(tmp_path):
    src = Src(DATA)

    def change(_pos):
        src.version += "x"

    src.on_read = change
    with pytest.raises(ls.SourceChanged):
        pull(src, tmp_path)
    assert not (tmp_path / "saida").exists() and store(tmp_path) == []


def test_source_shrinking_is_a_change(tmp_path):
    src = Src(DATA)

    def shrink(pos):
        if pos >= 2000 and src.version == "v1":
            src.data, src.version = DATA[:2000], "v2"

    src.on_read = shrink
    assert pull(src, tmp_path) == DATA[:2000]


def test_server_without_range_restarts(tmp_path):
    src = interrupted(tmp_path)
    src.resume = False
    assert pull(src, tmp_path) == DATA


def test_automatic_retry_resumes(tmp_path):
    src = Src(DATA)
    src.retries, src.fail_at = 1, 2500

    def heal(pos):
        if len(src.opened) == 2:
            src.fail_at = None

    src.on_read = heal
    assert pull(src, tmp_path) == DATA and src.opened == [0, 2000]


@pytest.mark.parametrize(("keep", "version"), [(False, "v1"), (True, "")])
def test_nothing_is_kept(tmp_path, keep, version):
    src = Src(DATA, version)
    assert pull(src, tmp_path, "a", keep) == DATA and store(tmp_path) == []
    src.fail_at = 2500
    with pytest.raises(ls.SourceLost):
        pull(src, tmp_path, "b", keep)
    assert store(tmp_path) == []


def test_without_hardlink_still_delivers(tmp_path, monkeypatch):
    monkeypatch.setattr(ls.os, "link", lambda *a: (_ for _ in ()).throw(OSError()))
    assert pull(Src(DATA), tmp_path) == DATA and store(tmp_path) == []


def test_frozen_read_keeps_its_partial_to_itself(tmp_path):
    """Uma leitura presa que acorda depois não pode misturar bytes na cópia nova."""
    entered, release, result = threading.Event(), threading.Event(), []
    gone = threading.Event()
    slow = Src(DATA)

    def freeze(pos):
        if pos >= 1500:
            entered.set()
            release.wait(10)

    slow.on_read = freeze

    def step():
        if gone.is_set():
            raise InterruptedError

    def old():
        try:
            ls.pull(slow, str(tmp_path / "velha"), str(tmp_path), keep=True, step=step, progress=lambda n: None)
        except InterruptedError:
            result.append("saiu")

    t = threading.Thread(target=old)
    t.start()
    assert entered.wait(5)
    gone.set()
    assert pull(Src(DATA), tmp_path, "nova") == DATA
    ls.trim(str(tmp_path), 0)
    assert any(n.endswith(".part") for n in store(tmp_path))
    release.set()
    t.join(5)
    assert result == ["saiu"] and pull(Src(DATA), tmp_path, "outra") == DATA


def test_trim_removes_least_recently_used(tmp_path):
    for n in range(4):
        src = Src(DATA)
        src.ident = f"fonte{n % 2}:{n}"
        pull(src, tmp_path, f"d{n}")
        for f in (tmp_path / ls.STORE_DIR).iterdir():
            if f.stat().st_mtime > 1000:
                os.utime(f, (n + 1, n + 1))
    first = Src(DATA)
    first.ident = "fonte0:0"
    pull(first, tmp_path, "usado")  # o mais antigo volta a ser o mais novo
    assert first.opened == []
    each = ls.used_bytes(str(tmp_path)) // 4
    ls.trim(str(tmp_path), each * 2)
    assert ls.used_bytes(str(tmp_path)) == each * 2
    pull(first, tmp_path, "usado2")
    assert first.opened == []
    assert (tmp_path / "d1").read_bytes() == DATA  # lote em uso não é afetado
    ls.forget(str(tmp_path), "fonte0")
    assert all(n.startswith("fonte1-") for n in store(tmp_path)) and store(tmp_path)


def test_key_is_released_when_the_store_cannot_be_created(tmp_path, monkeypatch):
    def full(_root):
        raise OSError("sem espaço")

    monkeypatch.setattr(ls, "_store", full)
    with pytest.raises(OSError):
        pull(Src(DATA), tmp_path)
    assert ls._active == set()
