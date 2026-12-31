import hashlib
import os
import urllib.request

import pytest

from core import cache, progress


def test_reject_html_and_small(fake_cache, monkeypatch):
    target = os.path.join(str(fake_cache), "dumptool.nds")
    with open(target, "w") as f:
        f.write("<html>not a rom</html>")
    assert cache._is_valid_cached("dumptool", target) is False


def test_pin_mismatch_rejected(fake_cache, monkeypatch):
    target = os.path.join(str(fake_cache), "dumptool.nds")
    data = b"x" * 4096
    with open(target, "wb") as f:
        f.write(data)
    # sidecar com hash errado / pin diferente
    assert cache._is_valid_cached("dumptool", target) is False


def test_valid_pin_accepted(fake_cache, monkeypatch):
    key = "dumptool"
    target = os.path.join(str(fake_cache), cache.FILENAMES[key])
    # Escreve bytes cujo hash == pin (impossível facilmente) — mock do pin
    data = b"A" * 4096
    digest = hashlib.sha256(data).hexdigest()
    monkeypatch.setitem(cache.PINNED_SHA256, key, digest)
    with open(target, "wb") as f:
        f.write(data)
    assert cache._is_valid_cached(key, target) is True


def test_download_rejects_non_https(fake_cache):
    with pytest.raises(ValueError, match="HTTPS"):
        cache.download_url("http://example.com/x", os.path.join(str(fake_cache), "x.bin"))


def test_ensure_cached_requires_pin(fake_cache, monkeypatch):
    monkeypatch.delitem(cache.PINNED_SHA256, "dumptool", raising=False)
    with pytest.raises(ValueError, match="pin"):
        cache.ensure_cached("dumptool")


def test_urls_for_and_ensure_cached_tries_mirrors(fake_cache, monkeypatch):
    key = "dumptool"
    data = b"MIRROR-OK" + b"\x00" * 2048
    digest = hashlib.sha256(data).hexdigest()
    monkeypatch.setitem(cache.PINNED_SHA256, key, digest)
    monkeypatch.setitem(
        cache.URLS,
        key,
        [
            "https://example.invalid/missing.nds",
            "https://example.com/good.nds",
        ],
    )

    calls = []

    def fake_download(url, target_path, log_callback=None):
        calls.append(url)
        if "missing" in url:
            raise OSError("offline")
        with open(target_path, "wb") as f:
            f.write(data)

    monkeypatch.setattr(cache, "download_url", fake_download)
    path = cache.ensure_cached(key)
    assert os.path.isfile(path)
    assert len(calls) == 2
    assert calls[0].endswith("missing.nds")
    assert cache.urls_for(key) == [
        "https://example.invalid/missing.nds",
        "https://example.com/good.nds",
    ]


def test_sidecar_fastpath_skips_rehash(fake_cache, monkeypatch):
    key = "dumptool"
    target = os.path.join(str(fake_cache), cache.FILENAMES[key])
    data = b"FASTPATH" + b"\x00" * 2048
    digest = hashlib.sha256(data).hexdigest()
    monkeypatch.setitem(cache.PINNED_SHA256, key, digest)
    with open(target, "wb") as f:
        f.write(data)
    assert cache._is_valid_cached(key, target) is True
    side = cache._sidecar_path(target)
    assert os.path.isfile(side)
    parts = open(side, encoding="utf-8").read().strip().split()
    assert len(parts) == 3
    assert parts[0] == digest

    def boom(_path):
        raise AssertionError("não deve re-hashear em hit de sidecar")

    monkeypatch.setattr(cache, "_sha256_file", boom)
    assert cache._is_valid_cached(key, target) is True


def test_sidecar_stale_mtime_rehashes(fake_cache, monkeypatch):
    key = "dumptool"
    target = os.path.join(str(fake_cache), cache.FILENAMES[key])
    data = b"STALE" + b"\x00" * 2048
    digest = hashlib.sha256(data).hexdigest()
    monkeypatch.setitem(cache.PINNED_SHA256, key, digest)
    with open(target, "wb") as f:
        f.write(data)
    assert cache._is_valid_cached(key, target) is True

    # Sidecar com mtime falso → força caminho lento.
    st = os.stat(target)
    with open(cache._sidecar_path(target), "w", encoding="utf-8") as f:
        f.write(f"{digest} {st.st_size} {st.st_mtime_ns + 1}\n")

    calls = {"n": 0}
    real = cache._sha256_file

    def counted(path):
        calls["n"] += 1
        return real(path)

    monkeypatch.setattr(cache, "_sha256_file", counted)
    assert cache._is_valid_cached(key, target) is True
    assert calls["n"] == 1


def test_legacy_sidecar_digest_only_rewrites(fake_cache, monkeypatch):
    key = "dumptool"
    target = os.path.join(str(fake_cache), cache.FILENAMES[key])
    data = b"LEGACY" + b"\x00" * 2048
    digest = hashlib.sha256(data).hexdigest()
    monkeypatch.setitem(cache.PINNED_SHA256, key, digest)
    with open(target, "wb") as f:
        f.write(data)
    with open(cache._sidecar_path(target), "w", encoding="utf-8") as f:
        f.write(f"{digest}\n")
    assert cache._is_valid_cached(key, target) is True
    parts = open(cache._sidecar_path(target), encoding="utf-8").read().strip().split()
    assert len(parts) == 3


# --- Download fixo: cancelamento, HTTPS em todos os saltos, sidecar ruim --------------


class FakeResp:
    def __init__(self, chunks, headers=None, on_read=None):
        self._chunks = list(chunks)
        self.headers = headers or {}
        self._on_read = on_read

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def read(self, _n):
        if self._on_read:
            self._on_read()
        return self._chunks.pop(0) if self._chunks else b""


@pytest.fixture
def no_pending_cancel():
    progress.end_operation()
    yield
    progress.end_operation()


def test_download_url_is_cancellable_and_removes_the_partial(
    fake_cache, monkeypatch, no_pending_cancel
):
    target = os.path.join(str(fake_cache), "x.bin")
    reads = {"n": 0}

    def on_read():
        reads["n"] += 1
        if reads["n"] == 2:
            progress.request_cancel()

    monkeypatch.setattr(
        cache, "_open_url", lambda req, timeout: FakeResp([b"a" * 10] * 5, on_read=on_read)
    )
    with pytest.raises(progress.OperationCancelled):
        cache.download_url("https://example.com/x.bin", target)
    assert reads["n"] == 2  # parou no bloco seguinte ao pedido
    assert os.listdir(str(fake_cache)) == []


def test_cancel_requested_before_the_download_never_opens_the_connection(
    fake_cache, monkeypatch, no_pending_cancel
):
    def boom(req, timeout):
        raise AssertionError("não deve abrir a conexão")

    monkeypatch.setattr(cache, "_open_url", boom)
    progress.request_cancel()
    with pytest.raises(progress.OperationCancelled):
        cache.download_url("https://example.com/x.bin", os.path.join(str(fake_cache), "x.bin"))


def test_cancel_does_not_fall_through_to_the_next_mirror(fake_cache, monkeypatch):
    key = "dumptool"
    monkeypatch.setitem(cache.PINNED_SHA256, key, "0" * 64)
    monkeypatch.setitem(
        cache.URLS, key, ["https://example.com/a.nds", "https://example.org/b.nds"]
    )
    calls = []

    def cancelled(url, target_path, log_callback=None):
        calls.append(url)
        raise progress.OperationCancelled()

    monkeypatch.setattr(cache, "download_url", cancelled)
    with pytest.raises(progress.OperationCancelled):
        cache.ensure_pinned(key)
    assert calls == ["https://example.com/a.nds"]


def test_download_partial_name_is_unique_per_process(fake_cache, monkeypatch):
    seen = []
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda src, dst: (seen.append(src), real(src, dst))[1])
    monkeypatch.setattr(os, "getpid", lambda: 424242)
    monkeypatch.setattr(cache, "_open_url", lambda req, timeout: FakeResp([b"data"]))
    target = os.path.join(str(fake_cache), "x.bin")
    cache.download_url("https://example.com/x.bin", target)
    assert any(".424242." in p and p.endswith(".partial") for p in seen)
    assert os.listdir(str(fake_cache)) == ["x.bin"]


def test_redirect_to_plain_http_is_refused_on_every_hop():
    handler = cache._HttpsOnlyRedirect()
    req = urllib.request.Request("https://example.com/a")
    with pytest.raises(ValueError, match="HTTPS"):
        handler.redirect_request(req, None, 302, "Found", {}, "http://example.com/b")
    ok = handler.redirect_request(req, None, 302, "Found", {}, "https://cdn.example.com/b")
    assert ok.full_url == "https://cdn.example.com/b"


def test_open_url_installs_the_https_only_redirect_handler(monkeypatch):
    seen = {}

    def fake_open(self, req, data=None, timeout=None):
        seen["handlers"] = list(self.handlers)
        seen["timeout"] = timeout
        return "resp"

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", fake_open)
    req = urllib.request.Request("https://example.com/a")
    assert cache._open_url(req, 7) == "resp"
    assert any(isinstance(h, cache._HttpsOnlyRedirect) for h in seen["handlers"])
    assert seen["timeout"] == 7


@pytest.mark.parametrize("raw", [b"\xff\xfe\x80garbage", b"\x00\xc3\x28"])
def test_binary_sidecar_is_ignored_instead_of_crashing(fake_cache, monkeypatch, raw):
    key = "dumptool"
    target = os.path.join(str(fake_cache), cache.FILENAMES[key])
    data = b"SIDECAR" + b"\x00" * 2048
    monkeypatch.setitem(cache.PINNED_SHA256, key, hashlib.sha256(data).hexdigest())
    with open(target, "wb") as f:
        f.write(data)
    with open(cache._sidecar_path(target), "wb") as f:
        f.write(raw)
    assert cache._read_sidecar_record(target) is None
    assert cache._is_valid_cached(key, target) is True
    # O arquivo confere, então o sidecar ruim foi reescrito.
    assert cache._read_sidecar_record(target)[0] == hashlib.sha256(data).hexdigest()


def test_raw_urls_are_pinned_to_a_commit_not_a_branch():
    """Branch mutável + SHA-256 fixo = o download quebra quando o autor atualiza o arquivo."""
    import re

    from core import cache_pins

    sha = re.compile(r"^https://raw\.githubusercontent\.com/[^/]+/[^/]+/[0-9a-f]{40}/.+")
    raw = {k: u for k, u in cache_pins.URLS.items() if "raw.githubusercontent.com" in u}
    assert raw
    for key, url in raw.items():
        assert sha.match(url), f"{key}: use um SHA de commit, não uma branch"
    for key, url in cache_pins.URLS.items():
        assert not re.search(r"/(main|master)/|refs/heads/", url), key
