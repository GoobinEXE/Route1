"""Relatório semanal dos downloads, sem rede."""

import http.client
import io
import urllib.error

from core.cache import PIN_META, PINNED_SHA256, urls_for
from core.latest import SPECS
from tools import watch_downloads as watch

PIN_BY_URL = {urls_for(k)[0]: v for k, v in PINNED_SHA256.items()}


def current(repo):
    """Release igual aos pins do repositório."""
    if repo == "rasalopa/picodex":
        from core.upstreams import lock_entry

        return {"tag_name": lock_entry("picodex")["tag"], "assets": []}
    if repo == "LNH-team/dspico-firmware":
        return {"tag_name": "v1.0.1", "assets": []}
    keys = [k for k, m in PIN_META.items() if m["repo"] == repo]
    assets = [
        {"name": PIN_META[k]["asset"], "digest": "sha256:" + PINNED_SHA256[k].lower()} for k in keys
    ]
    return {"tag_name": PIN_META[keys[0]]["tag"], "assets": assets}


def report(fetch=current, sha256=PIN_BY_URL.__getitem__):
    return watch.build_report(fetch, sha256)


def test_silent_when_nothing_changed():
    assert report() == ""


def test_newer_release_is_reported_by_policy():
    def fetch(repo):
        rel = current(repo)
        if repo == "LumaTeam/Luma3DS":
            rel.update(tag_name="v99.0", assets=[{**rel["assets"][0], "name": "Luma3DSv99.0.zip"}])
        if repo == "SciresM/boot9strap":
            rel["tag_name"] = "9.9"
        return rel

    text = report(fetch)
    moving, fixed = text.split("## Versão fixa")
    assert "`n3ds_luma`" in moving and "`v99.0`" in moving
    assert "`n3ds_boot9strap`" in fixed and "conferência manual" in fixed


def test_renamed_asset_and_missing_digest():
    key = "n3ds_luma"
    tag = "v99.0"
    assert "nome esperado" in watch.check_latest_key(key, {"tag_name": tag, "assets": []})
    asset = {"name": "Luma3DSv99.0.zip", "digest": None}
    assert "SHA-256" in watch.check_latest_key(key, {"tag_name": tag, "assets": [asset]})
    assert watch.check_latest_key(key, None) is None


def test_changed_or_unreachable_pinned_file():
    key = next(k for k in PINNED_SHA256 if k.startswith("n3ds_skaterhax_"))
    assert key not in SPECS

    def boom(_url):
        raise OSError("x")

    assert "mudou" in watch.check_pinned_key(key, None, lambda _u: "0" * 64)[0]
    assert "não respondeu" in watch.check_pinned_key(key, None, boom)[0]


def test_failed_query_is_reported_not_hidden():
    def fetch(repo):
        if repo == "LumaTeam/Luma3DS":
            raise OSError("x")
        return current(repo)

    assert "LumaTeam/Luma3DS" in report(fetch).split("## Não consultados")[1]


def luma_release(tag, digest):
    return {
        "tag_name": tag,
        "assets": [{"name": PIN_META["n3ds_luma"]["asset"], "digest": digest}],
    }


def test_same_tag_with_a_replaced_asset_is_reported():
    key = "n3ds_luma"
    tag, pin = PIN_META[key]["tag"], PINNED_SHA256[key]
    assert watch.check_latest_key(key, luma_release(tag, "sha256:" + pin.lower())) is None
    assert watch.check_latest_key(key, luma_release(tag, "sha256:" + pin.upper())) is None
    assert watch.check_latest_key(key, luma_release(tag, None)) is None
    text = watch.check_latest_key(key, luma_release(tag, "sha256:" + "b" * 64))
    assert "trocado" in text and f"`{tag}`" in text


def test_release_text_from_third_parties_cannot_inject_markdown():
    hostile = "v99.0`\n# titulo @alguem [x](http://e.x) <b>"
    release = {
        "tag_name": hostile,
        "assets": [{"name": "Luma3DSv99.0.zip", "digest": "sha256:" + "a" * 64}],
    }
    # compare_tags não ordena a tag hostil; a mensagem sai com a tag filtrada.
    text = watch.check_latest_key("n3ds_luma", release)
    assert text and "@" not in text and "\n" not in text and "<" not in text and "[" not in text
    assert text.count("`") == 4  # tag filtrada e pin, cada um entre crases
    fixed = watch.check_pinned_key(
        "n3ds_boot9strap", {"tag_name": "9.9`@x\n"}, lambda _u: PINNED_SHA256["n3ds_boot9strap"]
    )
    assert fixed and all("@" not in t and "\n" not in t and t.count("`") == 4 for t in fixed)


def test_incomplete_read_does_not_take_the_report_down():
    def fetch(repo):
        if repo == "LumaTeam/Luma3DS":
            raise http.client.IncompleteRead(b"x")
        return current(repo)

    assert "LumaTeam/Luma3DS" in report(fetch).split("## Não consultados")[1]

    key = next(k for k in PINNED_SHA256 if k.startswith("n3ds_skaterhax_"))

    def cut(_url):
        raise http.client.IncompleteRead(b"x")

    assert "não respondeu" in watch.check_pinned_key(key, None, cut)[0]


def test_token_goes_in_an_unredirected_header(monkeypatch):
    seen = {}

    def fake_open(self, req, timeout):
        seen["req"] = req
        return io.BytesIO(b"{}")

    monkeypatch.setattr(watch.urllib.request.OpenerDirector, "open", fake_open)
    monkeypatch.setenv("GITHUB_TOKEN", "segredo")
    assert watch.latest_release("LumaTeam/Luma3DS") == {}
    req = seen["req"]
    assert req.unredirected_hdrs["Authorization"] == "Bearer segredo"
    assert "Authorization" not in req.headers


def test_unexpected_api_body_is_a_failed_query(monkeypatch):
    monkeypatch.setattr(
        watch.urllib.request.OpenerDirector, "open", lambda self, req, timeout: io.BytesIO(b"[]")
    )
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    try:
        watch.latest_release("LumaTeam/Luma3DS")
    except ValueError:
        pass
    else:
        raise AssertionError("lista no lugar do objeto deveria falhar")


def test_missing_release_is_not_an_error(monkeypatch):
    def gone(self, req, timeout):
        raise urllib.error.HTTPError(req.full_url, 404, "x", {}, io.BytesIO())

    monkeypatch.setattr(watch.urllib.request.OpenerDirector, "open", gone)
    assert watch.latest_release("LumaTeam/Luma3DS") is None


def test_open_refuses_http_and_http_redirect():
    try:
        watch._open("http://example.com/file.zip")
    except ValueError as e:
        assert "https" in str(e)
    else:
        raise AssertionError("http deveria ser recusado")

    handler = watch._HttpsOnlyRedirect()
    req = watch.urllib.request.Request("https://api.github.com/repos/a/b/releases/latest")
    try:
        handler.redirect_request(req, None, 302, "Found", {}, "http://example.com/x")
    except ValueError as e:
        assert "https" in str(e)
    else:
        raise AssertionError("redirect para http deveria ser recusado")


def test_file_sha256_rejects_truncated_and_oversized_response(monkeypatch):
    class Resp:
        def __init__(self, body, headers):
            self._buf = io.BytesIO(body)
            self.headers = headers

        def read(self, n=-1):
            return self._buf.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(watch, "_open", lambda url: Resp(b"abc", {"Content-Length": "10"}))
    try:
        watch.file_sha256("https://example.com/a")
    except ValueError as e:
        assert "truncado" in str(e)
    else:
        raise AssertionError("resposta truncada deveria falhar")

    monkeypatch.setattr(watch, "_MAX_WATCH_BYTES", 2)
    monkeypatch.setattr(watch, "_open", lambda url: Resp(b"abc", {}))
    try:
        watch.file_sha256("https://example.com/b")
    except ValueError as e:
        assert "512 MiB" in str(e)
    else:
        raise AssertionError("resposta acima do limite deveria falhar")


def test_check_pinned_key_reports_value_error_reason():
    key = next(k for k in PINNED_SHA256 if k.startswith("n3ds_skaterhax_"))

    def truncated(_url):
        raise ValueError("download truncado")

    msgs = watch.check_pinned_key(key, None, truncated)
    assert msgs and "download recusado" in msgs[0] and "download" in msgs[0]


def test_firmware_and_picodex_are_watched_read_only():
    asked = []

    def fetch(repo):
        asked.append(repo)
        rel = current(repo)
        if repo == "LNH-team/dspico-firmware":
            rel["assets"] = [{"name": "dspico-firmware.uf2"}]
        if repo == "rasalopa/picodex":
            rel["tag_name"] = "v99.0.0"
        return rel

    text = report(fetch).split("## Fontes oficiais do DSPico")[1]
    assert "LNH-team/dspico-firmware" in asked and "rasalopa/picodex" in asked
    assert "`dspico-firmware`" in text and "dspico-firmware.uf2" in text
    assert "`picodex`" in text and "`v99.0.0`" in text
    assert report(current) == ""
