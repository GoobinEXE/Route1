"""Canal "mais recente": resolução, validação e quedas para o pin, sem rede."""

from __future__ import annotations

import hashlib
import io
import json
import os
import threading
import time
import urllib.error
import urllib.request
import zipfile

import pytest

from core import cache, cache_pins, latest
from tests.conftest import make_nds

KEY = "godmode9i"
REPO = "DS-Homebrew/GodMode9i"
FINALIZE = ("n3ds_finalize_romfs", "n3ds_finalize_helper")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Resp(io.BytesIO):
    def __init__(self, body: bytes, headers=None):
        super().__init__(body)
        self.headers = headers or {}
        self.url = ""

    def geturl(self):
        return self.url


class FakeGitHub:
    """Responde releases/latest e downloads; conta cada acesso."""

    def __init__(self):
        self.releases: dict[str, dict] = {}
        self.files: dict[str, bytes] = {}
        self.calls: list[str] = []
        self.api_error: Exception | None = None
        self.api_code: tuple[int, dict] | None = None
        self.download_error: Exception | None = None
        self.web = False  # página pública /releases/latest disponível
        self.web_final: str | None = None

    def publish(self, repo, tag, assets, *, digests=None, **flags):
        items = []
        for name, body in assets.items():
            url = f"https://github.com/{repo}/releases/download/{tag}/{name}"
            self.files[url] = body
            digest = (digests or {}).get(name, "sha256:" + sha(body))
            items.append(
                {"name": name, "size": len(body), "digest": digest, "browser_download_url": url}
            )
        self.releases[repo] = {"tag_name": tag, "assets": items, **flags}

    def open(self, url, headers, timeout, redirect_hosts):
        assert timeout > 0
        self.calls.append(url)
        if url.startswith("https://api.github.com/"):
            if self.api_error:
                raise self.api_error
            if self.api_code:
                code, hdrs = self.api_code
                raise urllib.error.HTTPError(url, code, "x", hdrs, io.BytesIO())
            repo = url.split("/repos/")[1].removesuffix("/releases/latest")
            if repo not in self.releases:
                raise urllib.error.HTTPError(url, 404, "x", {}, io.BytesIO())
            body = json.dumps(self.releases[repo]).encode()
            etag = f'"{sha(body)}"'
            if headers.get("If-None-Match") == etag:
                raise urllib.error.HTTPError(url, 304, "x", {}, io.BytesIO())
            return Resp(body, {"ETag": etag})
        if url.endswith("/releases/latest"):
            repo = url.removeprefix("https://github.com/").removesuffix("/releases/latest")
            if not self.web or repo not in self.releases:
                raise urllib.error.HTTPError(url, 404, "x", {}, io.BytesIO())
            resp = Resp(b"")
            tag = self.releases[repo]["tag_name"]
            resp.url = self.web_final or f"https://github.com/{repo}/releases/tag/{tag}"
            return resp
        if self.download_error:
            raise self.download_error
        body = self.files[url]
        return Resp(body, {"Content-Length": str(len(body))})

    def count(self, part):
        return sum(part in c for c in self.calls)


def expire_api_cache():
    folder = os.path.join(latest.root_dir(), "api")
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if "fetched_at" in data:
            data["fetched_at"] -= latest.API_TTL_SECONDS + 1
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f)


@pytest.fixture
def gh(fake_cache, monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(latest, "_http_open", fake.open)
    # O pin baixa de um "servidor" local: conteúdo fixo por chave.
    for key in (KEY, "emu_s8ds", *FINALIZE):
        body = f"pin-{key}".encode()
        monkeypatch.setitem(cache_pins.PINNED_SHA256, key, sha(body))
        monkeypatch.setitem(cache_pins.MIN_SIZES, key, 1)

    def download(url, target, log_callback=None):
        key = next(k for k in cache_pins.URLS if url in cache.urls_for(k))
        with open(target, "wb") as f:
            f.write(f"pin-{key}".encode())

    monkeypatch.setattr(cache, "download_url", download)
    return fake


@pytest.fixture
def nds(tmp_path):
    def build(payload: bytes) -> bytes:
        path = tmp_path / "x.nds"
        make_nds(path, payload=payload + b"\x00" * 2048)
        return path.read_bytes()

    return build


def art(key=KEY, log=None, **kw):
    out = cache.active_artifact(key, log, **kw)
    with open(out["path"], "rb") as f:
        assert sha(f.read()) == out["sha256"]  # caminho e hash da mesma resolução
    return out


def test_newer_release_is_used_and_reused_from_cache(gh, nds):
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"nine")})
    first, second = art(), art()
    assert (first["tag"], first["source"]) == ("v9.0.0", "latest")
    assert first == second
    assert cache.ensure_cached(KEY) == first["path"]
    assert cache.current_version(KEY)["tag"] == "v9.0.0"
    assert gh.count("api.github.com") == 1 and gh.count("releases/download") == 1
    assert latest.ledger(KEY)["v9.0.0"]["sha256"] == first["sha256"]


def test_pin_equal_to_latest_needs_no_second_download(gh):
    tag = cache_pins.PIN_META[KEY]["tag"]
    gh.publish(REPO, tag, {"GodMode9i.dsi": b"pin-godmode9i"})
    out = art()
    assert (out["tag"], out["source"]) == (tag, "latest")
    assert gh.count("releases/download") == 0


def test_same_tag_with_another_file_keeps_the_pin(gh, nds):
    gh.publish(REPO, cache_pins.PIN_META[KEY]["tag"], {"GodMode9i.dsi": nds(b"swapped")})
    assert art()["source"] == "pinned"


@pytest.mark.parametrize("digest", [None, "", "sha512:" + "a" * 128, "sha256:xyz"])
def test_release_without_digest_uses_the_pin(gh, nds, digest):
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")}, digests={"GodMode9i.dsi": digest})
    logs = []
    assert art(log=logs.append)["source"] == "pinned"
    assert len([m for m in logs if "SHA-256" in m]) == 1
    # Quando o digest aparece, a versão passa a valer sem mudança no app.
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")})
    expire_api_cache()
    assert art()["tag"] == "v9.0.0"


def test_digest_mismatch_falls_back_and_is_not_retried(gh, nds):
    gh.publish(
        REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")},
        digests={"GodMode9i.dsi": "sha256:" + "a" * 64},
    )
    assert art()["source"] == "pinned"
    assert art()["source"] == "pinned"
    assert gh.count("releases/download") == 1
    assert not [n for n in os.listdir(latest.root_dir()) if n.startswith(".staging")]


@pytest.mark.parametrize("tag", ["v3.0.0", "v1", "nightly", "beta-v9.0.0", "../v9.0.0"])
def test_older_or_incomparable_tag_is_never_used(gh, nds, tag):
    gh.publish(REPO, tag, {"GodMode9i.dsi": nds(b"x")})
    assert art()["tag"] == cache_pins.PIN_META[KEY]["tag"]
    assert gh.count("releases/download") == 0


def test_release_withdrawn_after_validation_keeps_the_validated_one(gh, nds):
    gh.publish(REPO, "v9.1.0", {"GodMode9i.dsi": nds(b"new")})
    art()
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"old")})
    expire_api_cache()
    out = art()
    assert (out["tag"], out["source"]) == ("v9.1.0", "latest_cached")


@pytest.mark.parametrize("flag", ["draft", "prerelease"])
def test_drafts_and_prereleases_are_ignored(gh, nds, flag):
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")}, **{flag: True})
    assert art()["source"] == "pinned"


def test_repo_without_stable_release_uses_the_pin(gh):
    assert art()["source"] == "pinned"


def test_offline_uses_last_validated_then_pin(gh, nds):
    gh.api_error = OSError("no route")
    logs = []
    assert art(log=logs.append)["source"] == "pinned"
    assert sum("Sem conexão" in m for m in logs) == 1
    latest._offline_until = 0.0
    gh.api_error = None
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")})
    good = art()
    gh.api_error = OSError("no route")
    expire_api_cache()
    out = art()
    assert (out["path"], out["source"]) == (good["path"], "latest_cached")
    # Cópia estragada no disco não é usada, nem sem rede.
    with open(good["path"], "ab") as f:
        f.write(b"!")
    assert art()["source"] == "pinned"


def test_rate_limit_stops_queries_until_reset(gh):
    gh.api_code = (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(time.time() + 1800)})
    logs = []
    assert art(log=logs.append)["source"] == "pinned"
    assert any("limite de consultas" in m.lower() for m in logs)
    again = []
    assert art("emu_s8ds", log=again.append)["source"] == "pinned"
    assert any("tente novamente após as" in m for m in again)
    assert gh.count("api.github.com") == 1


def test_etag_revalidates_without_a_new_body(gh, nds):
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")})
    art()
    expire_api_cache()
    assert art()["source"] == "latest"
    assert gh.count("api.github.com") == 2 and gh.count("releases/download") == 1


def test_download_failure_is_retried_later(gh, nds):
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")})
    gh.download_error = OSError("reset")
    assert art()["source"] == "pinned"
    gh.download_error = None
    assert art()["tag"] == "v9.0.0"


def test_repackaged_archive_is_refused_and_remembered(gh, nds):
    repo = cache_pins.PIN_META["emu_s8ds"]["repo"]

    def package(member):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(member, nds(b"s8"))
        return buf.getvalue()

    gh.publish(repo, "v9.0.0", {"S8DS.zip": package("outro-nome.nds")})
    logs = []
    assert art("emu_s8ds", logs.append)["source"] == "pinned"
    assert any("S8DS.nds" in m for m in logs)
    assert art("emu_s8ds")["source"] == "pinned"
    assert gh.count("releases/download") == 1
    # Corrigido com o mesmo número: o digest muda e a recusa deixa de valer.
    gh.publish(repo, "v9.0.0", {"S8DS.zip": package("S8DS.nds")})
    expire_api_cache()
    assert art("emu_s8ds")["tag"] == "v9.0.0"


@pytest.mark.parametrize("body", [b"PK\x03\x04 quebrado", b"<!DOCTYPE html><html>", b""])
def test_corrupt_archive_is_refused(gh, body):
    gh.publish(cache_pins.PIN_META["emu_s8ds"]["repo"], "v9.0.0", {"S8DS.zip": body})
    assert art("emu_s8ds")["source"] == "pinned"


def test_zip_slip_is_refused_without_writing_outside(gh, nds, tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("S8DS.nds", nds(b"s8"))
        zf.writestr("../../evil.txt", b"x")
    gh.publish(cache_pins.PIN_META["emu_s8ds"]["repo"], "v9.0.0", {"S8DS.zip": buf.getvalue()})
    assert art("emu_s8ds")["source"] == "pinned"
    assert not list(tmp_path.rglob("evil.txt"))


# --- Grupos -------------------------------------------------------------------


def finalize_repo():
    return cache_pins.PIN_META[FINALIZE[0]]["repo"]


@pytest.fixture
def helper_ok(monkeypatch):
    monkeypatch.setattr("core.n3ds.classify_firm", lambda _p: ("other", None))


def test_group_always_comes_from_one_tag(gh, helper_ok):
    gh.publish(
        finalize_repo(), "v9.0.0",
        {"finalize.romfs": b"IVFCnew", "x_finalize_helper.firm": b"FIRMnew"},
    )
    arts = cache.active_artifacts(FINALIZE)
    assert {a["tag"] for a in arts.values()} == {"v9.0.0"}


@pytest.mark.parametrize("problem", ["digest", "missing", "romfs"])
def test_group_falls_back_together(gh, helper_ok, problem):
    assets = {"finalize.romfs": b"IVFCnew", "x_finalize_helper.firm": b"FIRMnew"}
    digests = {}
    if problem == "digest":
        digests = {"x_finalize_helper.firm": "sha256:" + "0" * 64}
    elif problem == "missing":
        del assets["x_finalize_helper.firm"]
    else:
        assets["finalize.romfs"] = b"nada"
    gh.publish(finalize_repo(), "v9.0.0", assets, digests=digests)
    arts = cache.active_artifacts(FINALIZE)
    assert {a["source"] for a in arts.values()} == {"pinned"}
    assert {a["tag"] for a in arts.values()} == {cache_pins.PIN_META[FINALIZE[0]]["tag"]}


# --- Canal, concorrência e limpeza ---------------------------------------------


def test_verified_channel_never_touches_the_network(gh, nds):
    from core.prefs import save_prefs

    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")})
    art()
    save_prefs({"download_channel": "verified"})
    gh.calls.clear()
    assert art()["source"] == "pinned"
    assert cache.current_version(KEY)["source"] == "pinned"
    assert latest.status(force=True)["channel"] == "verified"
    assert gh.calls == []
    assert art(channel="latest")["tag"] == "v9.0.0"


def test_concurrent_calls_download_once(gh, nds):
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")})
    out, start = [], threading.Barrier(8)

    def run():
        start.wait()
        out.append(cache.active_artifact(KEY))

    threads = [threading.Thread(target=run) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert len(out) == 8 and {a["tag"] for a in out} == {"v9.0.0"}
    assert gh.count("releases/download") == 1 and gh.count("api.github.com") == 1


def test_old_versions_are_pruned_keeping_the_previous(gh, nds):
    for tag in ("v9.0.0", "v9.1.0", "v9.2.0"):
        gh.publish(REPO, tag, {"GodMode9i.dsi": nds(tag.encode())})
        if os.path.isdir(os.path.join(latest.root_dir(), "api")):
            expire_api_cache()
        assert art()["tag"] == tag
    assert sorted(os.listdir(os.path.join(latest.root_dir(), KEY))) == ["v9.1.0", "v9.2.0"]
    assert set(latest.ledger(KEY)) == {"v9.0.0", "v9.1.0", "v9.2.0"}


def test_corrupt_or_hostile_state_file_is_ignored(gh):
    os.makedirs(latest.root_dir(), exist_ok=True)
    rec = {"tag": "v9.0.0", "files": {KEY: {"name": "../../etc/passwd", "sha256": "a" * 64}}}
    for state in ("{", "[]", json.dumps({"versions": {KEY: [rec, 3]}, "ledger": 7})):
        with open(os.path.join(latest.root_dir(), "state.json"), "w", encoding="utf-8") as f:
            f.write(state)
        assert art()["source"] == "pinned"


# --- Rede -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://api.github.com/repos/DS-Homebrew/GodMode9i/releases/latest",
        "https://api.github.com/repos/evil/x/releases/latest",
        "https://github.com/DS-Homebrew/GodMode9i-evil/releases/download/v1/a",
        "https://github.com/DS-Homebrew/GodMode9i/releases/download/../../../../evil/x",
        "https://github.com/DS-Homebrew/GodMode9i/releases/download/%2e%2e/x",
        "https://github.com@evil.example/DS-Homebrew/GodMode9i/releases/download/v1/a",
        "https://github.com:444/DS-Homebrew/GodMode9i/releases/download/v1/a",
        "https://github.com.evil.example/DS-Homebrew/GodMode9i/releases/download/v1/a",
        None,
    ],
)
def test_foreign_urls_are_refused(url):
    assert not latest.is_allowed_url(url)


@pytest.mark.parametrize(
    ("target", "ok"),
    [
        ("https://release-assets.githubusercontent.com/x", True),
        ("https://objects.githubusercontent.com/x", True),
        ("http://objects.githubusercontent.com/x", False),
        ("https://evil.example/x", False),
        ("https://raw.githubusercontent.com/x", False),
        ("file:///etc/passwd", False),
    ],
)
def test_redirects_only_to_github_download_hosts(target, ok):
    guard = latest._RedirectGuard(latest.DOWNLOAD_HOSTS)
    req = urllib.request.Request("https://github.com/a/b/releases/download/v1/x")
    if ok:
        assert guard.redirect_request(req, None, 302, "", {}, target).full_url == target
    else:
        with pytest.raises(latest.ApiError):
            guard.redirect_request(req, None, 302, "", {}, target)


def test_asset_url_outside_the_release_is_refused(gh, nds):
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")})
    gh.releases[REPO]["assets"][0]["browser_download_url"] = "https://evil.example/GodMode9i.dsi"
    assert art()["source"] == "pinned"
    assert gh.count("evil") == 0


# --- Comparação de versões --------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("v1.10.0", "v1.9.9", 1),
        ("1.2", "v1.2.0", 0),
        ("v2.1.0", "v3.0.0", -1),
        ("v1.10.4-hotfix7", "v1.10.4-hotfix6", 1),
        ("v1.10.4-hotfix7", "v1.10.4", 1),
        ("v2.0.0-beta2", "v2.0.0", -1),
        ("1.3b", "1.3a", 1),
        ("enhanced-v1.12.0", "enhanced-v1.11.0", 1),
        ("enhanced-v1.12.0", "v1.11.0", None),
        ("latest", "v1.0", None),
        ("v1.0-foo", "v1.0-bar", None),
        ("v2.0.0-alpha2", "v2.0.0-beta1", -1),
        ("v2.0.0-beta1", "v2.0.0-rc1", -1),
        ("v2.0.0-beta1", "v2.0.0-alpha9", 1),
        ("v2.0.0-rc1", "v2.0.0", -1),
        ("v2.0.0-beta2", "v2.0.0-beta10", -1),
        ("v2.0.0-RC1", "v2.0.0-rc1", 0),
        ("v2.0.0-dev1", "v2.0.0-beta1", None),
        ("v2.0.0-pre1", "v2.0.0-rc1", None),
        ("v2.0.0-preview1", "v2.0.0-dev1", None),
        ("v2.0.0-preview1", "v2.0.0", -1),
        ("v2.0.0-rc1", "v2.0.0-hotfix1", None),
    ],
)
def test_compare_tags(a, b, expected):
    assert latest.compare_tags(a, b) == expected
    if expected is not None:
        assert latest.compare_tags(b, a) == -expected


# --- Registro -----------------------------------------------------------------------


def test_registry_follows_the_policy():
    for key, spec in latest.SPECS.items():
        meta = cache_pins.PIN_META[key]
        assert latest.re.fullmatch(spec.asset_re, meta["asset"]), key
        assert cache_pins.PINNED_SHA256[key] and cache.urls_for(key)
    never = [
        k for k in cache_pins.PINNED_SHA256
        if k.startswith(("pit_", "twlm", "xdelta3", "hiya_launcher", "n3ds_soundhax", "n3ds_skaterhax"))
    ] + ["unlaunch", "dumptool", "n3ds_boot9strap", "n3ds_safeb9s", "n3ds_otherapp"]
    assert never and not set(never) & set(latest.SPECS)
    assert not cache.EXPLICIT_ONLY_KEYS & set(latest.SPECS)


def test_pinned_keys_never_query_the_network(gh, monkeypatch):
    monkeypatch.setitem(cache_pins.PINNED_SHA256, "unlaunch", sha(b"pin-unlaunch"))
    monkeypatch.setitem(cache_pins.MIN_SIZES, "unlaunch", 1)
    assert art("unlaunch", channel="latest")["source"] == "pinned"
    assert gh.calls == []


def test_status_reports_every_item_without_downloading(gh, nds):
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")})
    out = latest.status()
    items = {i["key"]: i for i in out["items"]}
    assert len(items) == len(out["items"]) and set(latest.SPECS) < set(items)
    fields = {"key", "label", "group", "policy", "active_version", "latest_version",
              "pinned_version", "state", "reason"}
    for item in out["items"]:
        assert set(item) == fields
        assert item["state"] in {"current", "update", "fallback", "pinned", "error"}
        assert item["label"] and item["group"]
        assert item["policy"] == "latest" or (item["state"] == "pinned" and item["reason"])
    assert items[KEY]["state"] == "update" and items[KEY]["latest_version"] == "v9.0.0"
    assert items["unlaunch"]["policy"] == "pinned"
    assert gh.count("releases/download") == 0
    art()
    assert {i["key"]: i for i in latest.status()["items"]}[KEY]["state"] == "current"


def test_status_offline_reports_errors(gh):
    gh.api_error = OSError("x")
    out = latest.status(force=True)
    assert out["success"] and out["checked_at"] is None
    assert {i["state"] for i in out["items"] if i["policy"] == "latest"} == {"error"}


# --- Bridge ---------------------------------------------------------------------------


def test_api_status_and_channel_pref(gh):
    import app as app_mod

    api = app_mod.Api()
    assert api.set_prefs({"download_channel": "nightly"})["success"] is False
    assert api.set_prefs({"download_channel": True})["success"] is False
    assert api.set_prefs({"download_channel": "verified"})["success"] is True
    assert app_mod.OP_LOCK.acquire(blocking=False)
    try:
        assert api.get_download_status()["channel"] == "verified"
    finally:
        app_mod.OP_LOCK.release()
    assert api.get_download_status("talvez")["success"] is False


def test_hybrid_uf2_only_by_explicit_confirmation(gh, monkeypatch):
    import app as app_mod
    from core import dspico_uf2
    from tests.test_dspico_uf2 import make_uf2

    key = "dspico_hybrid_uf2"
    for call in (cache.ensure_cached, cache.ensure_pinned, cache.active_artifact):
        with pytest.raises(ValueError):
            call(key)
    with pytest.raises(ValueError):
        cache.ensure_explicit("godmode9i")

    data = make_uf2()
    monkeypatch.setitem(cache_pins.PINNED_SHA256, key, sha(data))
    monkeypatch.setitem(cache_pins.MIN_SIZES, key, 1)
    monkeypatch.setattr(
        dspico_uf2, "KNOWN_HYBRID_UF2",
        {sha(data): {"label": "híbrido", "size": len(data), "ntrboot_retail": True}},
    )
    fetched = []

    def download(url, target, log_callback=None):
        fetched.append(url)
        with open(target, "wb") as f:
            f.write(data)

    monkeypatch.setattr(cache, "download_url", download)
    api = app_mod.Api()
    for answer in (False, None, "true", 1):
        out = api.download_n3ds_uf2(answer)
        assert out["success"] is False and out["needs_confirm"] is True and out["error"]
    assert fetched == []
    out = api.download_n3ds_uf2(True)
    assert out["success"] and out["sha256"] == sha(data) and out["size"] == len(data)
    assert fetched and fetched[0].startswith("https://github.com/coderkei/dspico-hybrid-fw/")
    assert api.check_n3ds_uf2(out["path"])["known"] is True

    monkeypatch.setattr(dspico_uf2, "KNOWN_HYBRID_UF2", {})
    assert api.download_n3ds_uf2(True)["success"] is False


def test_hybrid_pin_is_in_the_flash_allowlist():
    from core.dspico_uf2 import KNOWN_HYBRID_UF2

    assert cache_pins.PINNED_SHA256["dspico_hybrid_uf2"] in KNOWN_HYBRID_UF2


# --- Tag pela página pública, sem gastar a cota da API ---


def test_up_to_date_component_does_not_use_the_api(gh):
    gh.web = True
    gh.publish(REPO, cache_pins.PIN_META[KEY]["tag"], {"GodMode9i.dsi": b"pin-godmode9i"})
    assert art()["source"] == "latest"
    item = next(i for i in latest.status(True)["items"] if i["key"] == KEY)
    assert (item["state"], item["latest_version"]) == ("current", item["active_version"])
    assert gh.count(f"api.github.com/repos/{REPO}/") == 0


def test_new_tag_uses_the_api_once_then_only_the_page(gh, nds):
    gh.web = True
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"nine")})
    assert art()["tag"] == "v9.0.0"
    expire_api_cache()
    assert art()["tag"] == "v9.0.0"
    assert gh.count("api.github.com") == 1 and gh.count("releases/download") == 1


def test_validated_file_missing_from_cache_is_downloaded_again(gh, nds):
    gh.web = True
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"nine")})
    path = art()["path"]
    expire_api_cache()
    art()  # a resposta guardada passa a ter só a tag
    os.remove(path)
    assert art()["tag"] == "v9.0.0"
    assert gh.count("releases/download") == 2


def test_json_write_survives_a_reader_holding_the_file(tmp_path, monkeypatch):
    """No Windows, os.replace falha enquanto outra thread lê o destino."""
    real, refusals = os.replace, [1, 1]

    def replace(src, dst):
        if refusals:
            refusals.pop()
            raise PermissionError(13, "Access is denied")
        real(src, dst)

    monkeypatch.setattr(latest.os, "replace", replace)
    latest._write_json(str(tmp_path / "a.json"), {"x": 1})
    assert latest._read_json(str(tmp_path / "a.json")) == {"x": 1}
    assert os.listdir(tmp_path) == ["a.json"]


def test_rate_limit_note_failure_keeps_the_api_error(gh, monkeypatch):
    def broken(*_a):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(latest, "_write_json", broken)
    latest._note_rate_limit({"X-RateLimit-Remaining": "0"})


def test_rate_limited_api_does_not_turn_current_item_into_error(gh):
    gh.web = True
    gh.api_code = (403, {"X-RateLimit-Remaining": "0"})
    gh.publish(REPO, cache_pins.PIN_META[KEY]["tag"], {"GodMode9i.dsi": b"pin-godmode9i"})
    item = next(i for i in latest.status(True)["items"] if i["key"] == KEY)
    assert item["state"] == "current"


def test_page_with_older_tag_never_downgrades(gh, nds):
    gh.web = True
    gh.publish(REPO, "v0.0.1", {"GodMode9i.dsi": nds(b"old")})
    assert art()["tag"] == cache_pins.PIN_META[KEY]["tag"]
    assert gh.count("releases/download") == 0


@pytest.mark.parametrize(
    "final",
    [
        "https://github.com/outro/repo/releases/tag/v9.0.0",
        "https://example.com/DS-Homebrew/GodMode9i/releases/tag/v9.0.0",
        f"https://github.com/{REPO}/releases/tag/../../x",
    ],
)
def test_unexpected_page_address_falls_back_to_the_api(gh, nds, final):
    gh.web, gh.web_final = True, final
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"nine")})
    assert art()["tag"] == "v9.0.0"
    assert gh.count("api.github.com") == 1


def test_full_release_is_fetched_when_only_the_tag_is_cached(gh):
    gh.web = True
    gh.publish(REPO, cache_pins.PIN_META[KEY]["tag"], {"GodMode9i.dsi": b"pin-godmode9i"})
    assert latest.fetch_release(REPO, full=False)["tag_only"]
    assert latest.fetch_release(REPO)["assets"]


def test_page_without_stable_release_keeps_the_pin_without_the_api(gh, nds):
    gh.web, gh.web_final = True, f"https://github.com/{REPO}/releases"
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"pre")}, prerelease=True)
    assert art()["tag"] == cache_pins.PIN_META[KEY]["tag"]
    assert gh.count("api.github.com") == 0


# --- Revisão dos validadores --------------------------------------------------------


def _state_path():
    return os.path.join(latest.root_dir(), "state.json")


def _read_state():
    with open(_state_path(), encoding="utf-8") as f:
        return json.load(f)


def _write_state(state):
    with open(_state_path(), "w", encoding="utf-8") as f:
        json.dump(state, f)


def test_validated_versions_record_the_validator_revision(gh, nds):
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")})
    art()
    assert [r["rev"] for r in _read_state()["versions"][KEY]] == [latest.VALIDATOR_REV]


@pytest.mark.parametrize("old_rev", ["missing", 0, latest.VALIDATOR_REV - 1])
def test_version_from_an_older_validator_is_rechecked_before_use(gh, nds, old_rev):
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")})
    art()
    state = _read_state()
    for rec in state["versions"][KEY]:
        rec.pop("rev") if old_rev == "missing" else rec.update(rev=old_rev)
    _write_state(state)
    assert art()["source"] == "latest"  # passou na conferência atual: não baixa de novo
    assert [r["rev"] for r in _read_state()["versions"][KEY]] == [latest.VALIDATOR_REV]
    assert gh.count("releases/download") == 1


def test_version_failing_the_new_validator_is_dropped_and_not_downloaded_again(
    gh, nds, monkeypatch
):
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")})
    art()
    state = _read_state()
    state["versions"][KEY][0]["rev"] = latest.VALIDATOR_REV - 1
    _write_state(state)

    def stricter(key, path, tmp):
        raise latest.InvalidRelease("falta um arquivo que o instalador agora lê")

    monkeypatch.setattr(latest, "validate_file", stricter)
    logs = []
    assert art(log=logs.append)["source"] == "pinned"
    after = _read_state()
    assert after["versions"][KEY] == []
    assert "falta um arquivo" in after["refused"][KEY]["reason"]
    assert art()["source"] == "pinned"
    assert gh.count("releases/download") == 1
    assert latest.current_version(KEY)["source"] == "pinned"


def test_recheck_that_cannot_run_keeps_the_record_out_of_use_without_dropping_it(
    gh, nds, monkeypatch
):
    gh.publish(REPO, "v9.0.0", {"GodMode9i.dsi": nds(b"x")})
    art()
    state = _read_state()
    state["versions"][KEY][0]["rev"] = 0
    _write_state(state)

    def broken(key, path, tmp):
        raise ImportError("py7zr")

    monkeypatch.setattr(latest, "validate_file", broken)
    latest._revalidate_stale(KEY)
    assert len(_read_state()["versions"][KEY]) == 1
    assert latest._records(KEY) == []


# --- Estado em disco ----------------------------------------------------------------


@pytest.mark.parametrize("content", [b"{", b"[]", b"\xff\xfe\x00garbage"])
def test_unreadable_state_is_kept_aside_before_starting_over(gh, content):
    os.makedirs(latest.root_dir(), exist_ok=True)
    with open(_state_path(), "wb") as f:
        f.write(content)
    assert latest._load_state()["versions"] == {}
    folder = os.listdir(latest.root_dir())
    assert "state.json" not in folder
    with open(_state_path() + ".corrupt", "rb") as f:
        assert f.read() == content
    # Um segundo arquivo ruim substitui o guardado: nada se acumula.
    with open(_state_path(), "wb") as f:
        f.write(b"[1]")
    latest._load_state()
    assert sorted(n for n in os.listdir(latest.root_dir()) if "corrupt" in n) == [
        "state.json.corrupt"
    ]
    with open(_state_path() + ".corrupt", "rb") as f:
        assert f.read() == b"[1]"


def test_update_state_rereads_and_keeps_what_another_instance_wrote(gh):
    latest._update_state(lambda st: st["ledger"].update(a={"v1": {"sha256": "x", "members": {}}}))
    other = _read_state()
    other["ledger"]["b"] = {"v2": {"sha256": "y", "members": {}}}
    _write_state(other)  # a outra instância gravou depois da nossa leitura anterior
    latest._update_state(lambda st: st["refused"].update(g={"tag": "v3"}))
    final = _read_state()
    assert set(final["ledger"]) == {"a", "b"} and final["refused"] == {"g": {"tag": "v3"}}


def test_state_partial_name_is_unique_per_process(gh, monkeypatch):
    seen = []
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda src, dst: (seen.append(src), real(src, dst))[1])
    monkeypatch.setattr(os, "getpid", lambda: 424242)
    latest._update_state(lambda st: None)
    assert any(".424242." in p and p.endswith(".partial") for p in seen)


def test_state_write_waits_for_another_instance_lock(gh, monkeypatch):
    os.makedirs(latest.root_dir(), exist_ok=True)
    lock = _state_path() + ".lock"
    open(lock, "w").close()
    sleeps = []

    def release(_seconds):
        sleeps.append(1)
        if os.path.exists(lock):
            os.remove(lock)

    monkeypatch.setattr(latest.time, "sleep", release)
    latest._update_state(lambda st: st["refused"].update(g={"tag": "v3"}))
    assert sleeps and _read_state()["refused"] == {"g": {"tag": "v3"}}
    assert not os.path.exists(lock)


def test_stale_state_lock_is_broken(gh):
    os.makedirs(latest.root_dir(), exist_ok=True)
    lock = _state_path() + ".lock"
    open(lock, "w").close()
    old = time.time() - 3600
    os.utime(lock, (old, old))
    latest._update_state(lambda st: st["refused"].update(g={"tag": "v3"}))
    assert _read_state()["refused"] == {"g": {"tag": "v3"}} and not os.path.exists(lock)


def test_lock_that_never_frees_does_not_block_forever(gh, monkeypatch):
    os.makedirs(latest.root_dir(), exist_ok=True)
    lock = _state_path() + ".lock"
    open(lock, "w").close()
    monkeypatch.setattr(latest.time, "sleep", lambda _s: None)
    clock = iter(range(0, 10_000))
    monkeypatch.setattr(latest.time, "monotonic", lambda: next(clock))
    latest._update_state(lambda st: st["refused"].update(g={"tag": "v3"}))
    assert _read_state()["refused"] == {"g": {"tag": "v3"}}
    assert os.path.exists(lock)  # não era nossa: não é removida


# --- Validadores: o que o instalador também exige -----------------------------------


def _akmenu_tree(root):
    from core.twilight import _GEI_AUTOBOOT_REL

    make_nds(root / "boot.nds")
    (root / "_nds" / "akmenunext").mkdir(parents=True)
    auto = root / _GEI_AUTOBOOT_REL
    auto.mkdir(parents=True)
    for name in ("_ds_menu.dat", "_MENU_.nds", "_MENU_B.nds"):
        (auto / name).write_bytes(b"x" * 16)
    return auto


def test_akmenu_check_rejects_any_empty_autoboot_file(tmp_path):
    auto = _akmenu_tree(tmp_path)
    assert latest._check_akmenu(str(tmp_path)) == {}
    (auto / "extra.bin").write_bytes(b"")
    with pytest.raises(latest.InvalidRelease, match="extra.bin"):
        latest._check_akmenu(str(tmp_path))


def test_nds_bootstrap_check_rejects_any_broken_nds(tmp_path):
    for name in ("nds-bootstrap-release.nds", "nds-bootstrap-hb-release.nds"):
        make_nds(tmp_path / name)
    assert latest._check_nds_bootstrap(str(tmp_path)) == {}
    (tmp_path / "extra.nds").write_bytes(b"not a rom" * 100)
    with pytest.raises(latest.InvalidRelease, match="extra.nds"):
        latest._check_nds_bootstrap(str(tmp_path))
