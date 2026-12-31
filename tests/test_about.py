"""Testes do parser / payload da tela Sobre."""

from core.about import (
    EXTERNAL_URL_ALLOWLIST,
    build_about_payload,
    parse_latest_changelog,
)
from core import __version__

import app as app_mod


SAMPLE = """# Changelog

## [Unreleased]

### Adicionado

- Algo ainda não lançado

## [1.0.2] — 2026-09-08

### Corrigido

- Compatibilidade dos instaladores (Windows e macOS)
- Estabilidade na publicação das versões

### Desenvolvimento

- Spec PyInstaller só importa BUNDLE no macOS
- Script Windows usa cygpath para o ZIP

## [1.0.1] — 2026-09-08

### Corrigido

- Lock regenerado
"""


def test_parse_skips_unreleased_and_internal():
    latest = parse_latest_changelog(SAMPLE)
    assert latest is not None
    assert latest["version"] == "1.0.2"
    assert latest["date"] == "2026-09-08"
    assert latest["sections"] == [
        {
            "title": "Correções",
            "items": [
                "Compatibilidade dos instaladores (Windows e macOS)",
                "Estabilidade na publicação das versões",
            ],
        }
    ]
    joined = " ".join(latest["sections"][0]["items"])
    assert "PyInstaller" not in joined
    assert "cygpath" not in joined


def test_parse_omits_readme_and_repo_docs():
    text = """## [2.0.0] — 2026-09-09

### Corrigido

- App abre mais depressa
- Links do README apontam para o repositório certo
- Atualizado o CHANGELOG e o AGENTS.md

### Documentação

- Mais exemplos no guia do GitHub
"""
    latest = parse_latest_changelog(text)
    assert latest is not None
    assert latest["sections"] == [
        {"title": "Correções", "items": ["App abre mais depressa"]}
    ]


def test_parse_empty():
    assert parse_latest_changelog("") is None
    assert parse_latest_changelog(None) is None


def test_build_about_payload_user_facing_latest():
    data = build_about_payload(app_mod.BASE_DIR)
    assert data["success"] is True
    assert data["version"] == __version__
    release = data["latest_release"]
    assert release is not None
    assert release["version"] == __version__
    titles = [s["title"] for s in release["sections"]]
    assert "Desenvolvimento" not in titles
    assert "Correções" in titles
    blob = " ".join(
        item for sec in release["sections"] for item in sec["items"]
    ).lower()
    assert "pyinstaller" not in blob
    assert "cygpath" not in blob
    assert data["creator"]["name"] == "GoobinEXE"
    assert data["studio"]["name"] == "Dark Room"
    assert data["warnings"]
    assert data["legal"]


def test_api_get_about():
    api = app_mod.Api()
    res = api.get_about()
    assert res["success"] is True
    assert res["app_name"] == "Route 1 Studio"
    assert res["studio"]["name"] == "Dark Room"
    assert res["latest_release"]["version"]


def test_api_open_external_allowlist(monkeypatch):
    api = app_mod.Api()
    opened = []

    monkeypatch.setattr(
        app_mod.webbrowser, "open", lambda url: opened.append(url) or True
    )

    bad = api.open_external_url("https://evil.example/")
    assert bad["success"] is False
    assert opened == []

    url = next(iter(EXTERNAL_URL_ALLOWLIST))
    ok = api.open_external_url(url)
    assert ok["success"] is True
    assert opened == [url]

    gb = "https://www.gamebrew.org/wiki/GodMode9i"
    ok2 = api.open_external_url(gb)
    assert ok2["success"] is True
    assert opened[-1] == gb

    nested = api.open_external_url("https://www.gamebrew.org/wiki/foo/bar")
    assert nested["success"] is False

    gh = "https://github.com/DS-Homebrew/GodMode9i"
    ok3 = api.open_external_url(gh)
    assert ok3["success"] is True
    assert opened[-1] == gh

    evil_gh = api.open_external_url("https://github.com/evil/repo")
    assert evil_gh["success"] is False


def test_api_homebrew_catalog():
    api = app_mod.Api()
    res = api.get_homebrew_catalog()
    assert res["success"] is True
    assert res["apps"]
    assert all(a.get("installable") for a in res["apps"])



def test_n3ds_links_allowlist():
    from core.about import is_allowed_external_url as allowed

    for url in (
        "https://3ds.hacks.guide/",
        "https://3ds.hacks.guide/get-started",
        "https://3ds.hacks.guide/installing-boot9strap-(ntrboot).html",
        "https://3ds.hacks.guide/finalizing-setup#section-v",
        "https://github.com/coderkei/dspico-hybrid-fw/releases",
    ):
        assert allowed(url), url
    for url in (
        "http://3ds.hacks.guide/get-started",
        "https://3ds.hacks.guide.evil.example/",
        "https://3ds.hacks.guide/../x",
        "https://3ds.hacks.guide/a/b",
        "https://3ds.hacks.guide/x?next=https://evil.example",
        "https://3ds.hacks.guide/x\\y",
        # O app nunca aponta para o download direto do UF2.
        "https://github.com/coderkei/dspico-hybrid-fw/releases/download/1.4/x.uf2",
    ):
        assert not allowed(url), url


def test_every_credit_url_can_be_opened():
    from core.about import is_allowed_external_url

    data = build_about_payload(app_mod.BASE_DIR)
    names = {c["name"] for c in data["credits"]}
    assert {
        "Luma3DS",
        "boot9strap",
        "SafeB9SInstaller",
        "universal-otherapp",
        "Soundhax",
        "super-skaterhax",
        "SSLoth",
        "safecerthax",
        "finalize",
    } <= names
    for credit in data["credits"]:
        assert is_allowed_external_url(credit["url"]), credit["url"]


def test_about_no_longer_says_dsi_only():
    data = build_about_payload(app_mod.BASE_DIR)
    text = " ".join(w["text"] for w in data["warnings"])
    assert "Só DSi" not in text
    assert "cartão SD do console" in text


def test_release_page_of_version_in_use_is_allowed(monkeypatch):
    import core.latest as latest_mod
    from core.about import is_allowed_external_url as allowed

    # Um app mais novo que o pin: a versão em uso ainda não está no PIN_META.
    monkeypatch.setattr(
        latest_mod,
        "current_version",
        lambda key: {"tag": "v99.0.0", "sha256": "", "source": "latest_cached"},
    )
    # Tag em uso em repositório do registro: aceita.
    assert allowed("https://github.com/DS-Homebrew/TWiLightMenu/releases/tag/v99.0.0")
    # Outra tag do mesmo repositório (nem a em uso nem a pinada): recusa.
    assert not allowed("https://github.com/DS-Homebrew/TWiLightMenu/releases/tag/v98.0.0")
    # A mesma tag em repositório de fora do registro: recusa.
    assert not allowed("https://github.com/evil/TWiLightMenu/releases/tag/v99.0.0")


def test_release_page_check_fails_closed_when_state_is_unreadable(monkeypatch):
    import core.latest as latest_mod
    from core.about import is_allowed_external_url as allowed

    def broken(key):
        raise OSError("estado ilegível")

    monkeypatch.setattr(latest_mod, "current_version", broken)
    assert not allowed("https://github.com/DS-Homebrew/TWiLightMenu/releases/tag/v99.0.0")
