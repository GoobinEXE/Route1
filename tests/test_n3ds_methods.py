"""Selecionador de método do 3DS: mesma tabela do guia oficial."""

import pytest

from core import n3ds_methods as m
from core.cache_pins import FILENAMES, MIN_SIZES, PINNED_SHA256, URLS


def _pick(model, text, dspico=False):
    out = m.recommend(model, text, dspico)
    assert out["success"], out
    return out["primary"]["id"] if out["primary"] else None


@pytest.mark.parametrize(
    "model,text,expected",
    [
        # Soundhax: 1.0 a 11.3
        ("old", "Ver. 1.0.0-0U", "soundhax"),
        ("old", "Ver. 9.2.0-20E", "soundhax"),
        ("old", "Ver. 11.3.0-36J", "soundhax"),
        ("new", "Ver. 11.3.0-36U", "soundhax"),
        ("new", "Ver. 10.7.0-32K", "soundhax"),
        ("old", "Ver. 4.5.0-10T", "soundhax"),
        ("old", "Ver. 11.0.0-33C", "soundhax"),
        # Sem arquivo do Soundhax: próximo que serve
        ("old", "Ver. 2.2.0-4K", "safecerthax"),
        ("old", "Ver. 1.1.0-1C", "safecerthax"),
        ("old", "Ver. 2.1.0-3T", "safecerthax"),
        # SSLoth com NVer exato
        ("old", "Ver. 11.4.0-37U", "ssloth"),
        ("new", "Ver. 11.13.0-45E", "ssloth"),
        ("new", "Ver. 11.10.0-43U", "ssloth"),
        ("new", "Ver. 11.11.0-43U", "ssloth"),
        ("old", "Ver. 11.13.0-39K", "ssloth"),
        ("new", "Ver. 11.4.0-33K", "ssloth"),
        ("old", "Ver. 11.4.0-33K", "safecerthax"),
        ("new", "Ver. 11.8.0-35K", "ssloth"),
        ("new", "Ver. 11.11.0-38K", "mset9"),
        ("old", "Ver. 11.13.0-44U", "safecerthax"),
        ("new", "Ver. 11.13.0-44U", "mset9"),
        ("new", "Ver. 11.13.0-45J", "mset9"),
        # safecerthax até 11.14, só Old
        ("old", "Ver. 11.14.0-46J", "safecerthax"),
        ("new", "Ver. 11.14.0-46U", "mset9"),
        ("old", "Ver. 11.15.0-47U", "mset9"),
        ("old", "Ver. 11.16.0-48C", "mset9"),
        # super-skaterhax: New USA/EUR/KOR
        ("new", "Ver. 11.15.0-47U", "skaterhax"),
        ("new", "Ver. 11.17.0-50E", "skaterhax"),
        ("new", "Ver. 11.16.0-41K", "skaterhax"),
        ("new", "Ver. 11.17.0-50J", "mset9"),
        ("old", "Ver. 11.17.0-50E", "mset9"),
    ],
)
def test_selector_matches_guide(model, text, expected):
    assert _pick(model, text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "11.17.0-50U",
        "  Ver. 11.17.0-50U  ",
        "ver 11.17.0-50u",
        "Ver.11.17.0 - 50U",
        "Ver. 11.17.0–50U",
    ],
)
def test_version_formats(text):
    v = m.parse_version(text)
    assert v and v["label"] == "11.17.0-50U" and not v["custom_prefix"]


@pytest.mark.parametrize(
    "text",
    ["", None, 11.17, "11.17", "11.17.0", "11.17.0-U", "Ver. 11.17.0-50X", "9" * 500,
     "Ver. 11.17.0-50U; rm", "-11.17.0-50U", "x" * 60],
)
def test_version_rejected(text):
    assert m.parse_version(text) is None
    assert m.recommend("old", text, False)["success"] is False


@pytest.mark.parametrize(
    "model,text",
    [
        ("old", "0.9.0-1U"),
        ("old", "3.2.0-1U"),
        ("old", "11.18.0-50U"),
        ("old", "11.17.0-50K"),
        ("old", "11.17.0-50T"),
        ("old", "12.0.0-1U"),
        ("new", "12.0.0-51U"),
        ("old", "99.0.0-1J"),
        ("new", "11.4.0-37C"),
        ("new", "9.0.0-20T"),
        ("2ds", "11.4.0-37U"),
        (None, "11.4.0-37U"),
    ],
)
def test_impossible_versions(model, text):
    out = m.recommend(model, text, False)
    assert out["success"] is False and out["error"]


def test_custom_prefix_means_cfw():
    out = m.recommend("new", "Sys. 11.17.0-50U", True)
    assert out["success"] and out["already_cfw"] is True
    assert out["primary"] is None and out["alternatives"] == []


def test_dspico_swaps_primary_and_contract_shape():
    without = m.recommend("new", "11.17.0-50U", False)
    assert [a["id"] for a in without["alternatives"]] == ["ntrboot"]
    out = m.recommend("new", "11.17.0-50U", True)
    assert out["primary"]["id"] == "ntrboot"
    assert [a["id"] for a in out["alternatives"]] == ["skaterhax"]
    assert set(out["version"]) == {"major", "minor", "patch", "nver", "region", "label"}
    # bool estrito: texto não liga o DSPico
    assert m.recommend("new", "11.17.0-50U", "false")["primary"]["id"] == "skaterhax"


def test_unknown_major_names_the_last_known_version():
    out = m.recommend("new", "12.0.0-1U", True)
    assert out["success"] is False and "11.17" in out["error"]


@pytest.mark.parametrize(
    "text,odd",
    [
        ("11.17.0-1U", True), ("11.17.0-50U", False), ("11.14.0-46E", False),
        ("11.14.0-44E", True), ("11.13.0-44U", True), ("11.13.0-45U", False),
        ("11.3.0-36U", False), ("11.3.0-38U", True), ("9.2.0-20E", False),
        ("9.2.0-50E", True), ("1.0.0-0U", False), ("10.7.0-32K", False),
        ("11.4.0-33K", False), ("11.11.0-38K", False), ("11.11.0-36K", True),
        ("11.16.0-41K", False), ("11.16.0-1K", True),
        # Sem tabela para a região, o módulo não opina.
        ("11.17.0-1J", False), ("11.16.0-1C", False),
    ],
)
def test_incoherent_nver_is_a_note_and_never_blocks(text, odd):
    out = m.recommend("old", text, False)
    assert out["success"] is True and out["primary"]
    assert any("não combina com a versão" in n for n in out["notes"]) is odd


def test_recommend_returns_copies():
    m.recommend("new", "11.17.0-50U", False)["primary"]["warnings"].clear()
    assert m.METHODS["skaterhax"]["warnings"]


def test_method_shape_and_safety_text():
    keys = {
        "id", "title", "summary", "automated", "guide_url",
        "requirements", "console_steps", "warnings",
    }
    for mid, info in m.METHODS.items():
        assert set(info) == keys and info["id"] == mid
        assert info["guide_url"].startswith("https://3ds.hacks.guide/")
        assert info["automated"] is (mid != "mset9")
        assert info["requirements"] and info["console_steps"] and info["warnings"]
        assert any("vermelho" in w for w in info["warnings"])
    ntr = " ".join(m.METHODS["ntrboot"]["requirements"] + m.METHODS["ntrboot"]["console_steps"])
    for needle in ("microSD vazio", "2DS antigo", "START + SELECT + X + POWER", "SafeB9SInstaller"):
        assert needle in ntr
    for mid in ("ssloth", "safecerthax"):
        steps = m.METHODS[mid]["console_steps"]
        text = " ".join(steps)
        assert "ssloth.nintendohomebrew.com" in text and "8080" in text
        off = next(i for i, s in enumerate(steps) if s.startswith("Desfaça o proxy"))
        end = next(i for i, s in enumerate(steps) if "Continue pela finalização" in s)
        assert off < end and "DNS em automático" in " ".join(steps[off:end])
        assert "atualiza" in " ".join(m.METHODS[mid]["warnings"])


def test_finalize_comes_last_and_once_after_the_select_test():
    for mid, info in m.METHODS.items():
        if mid == "mset9":
            continue
        steps = info["console_steps"]
        assert steps[-1] == "Continue pela finalização."
        assert " ".join(steps).count("Continue pela finalização") == 1
        assert "SELECT" in steps[-2]


@pytest.mark.parametrize("model", ["", "old", "new"])
@pytest.mark.parametrize("text", ["", "  "])
def test_dspico_does_not_need_model_or_version(model, text):
    out = m.recommend(model, text, True)
    assert out["success"] and out["primary"]["id"] == "ntrboot"
    assert out["alternatives"] == [] and out["version"] is None
    assert out["already_cfw"] is False and out["notes"]
    assert m.recommend(model, text, False)["success"] is False


def test_dspico_with_partial_input():
    assert m.recommend("", "abc", True)["success"] is False
    assert m.recommend("old", "11.18.0-50U", True)["success"] is False
    assert m.recommend("", "11.18.0-50U", True)["success"] is False
    assert m.recommend("2ds", "", True)["success"] is False
    out = m.recommend("", "11.17.0-50U", True)
    assert out["primary"]["id"] == "ntrboot" and out["version"]["label"] == "11.17.0-50U"
    assert m.recommend("", "Sys. 11.17.0-50U", True)["already_cfw"] is True


def test_soundhax_file_names():
    v = m.parse_version
    cases = {
        ("old", "1.1.0-1E"): "soundhax-eur-o3ds-pre2.1.m4a",
        ("old", "2.1.0-3U"): "soundhax-usa-o3ds-pre2.1.m4a",
        ("old", "2.1.0-4U"): "soundhax-usa-o3ds-v2.1and2.2.m4a",
        ("old", "2.0.0-2J"): "soundhax-jpn-o3ds-v2.1and2.2.m4a",
        ("old", "3.1.0-6K"): "soundhax-kor-o3ds-v3.xand4.x.m4a",
        ("old", "4.5.0-10C"): "soundhax-chn-o3ds-v3.xand4.x.m4a",
        ("old", "11.3.0-36T"): "soundhax-twn-o3ds-post5.0.m4a",
        ("new", "9.0.0-20J"): "soundhax-jpn-n3ds.m4a",
    }
    for (model, text), name in cases.items():
        assert FILENAMES[m.soundhax_asset(v(text), model)] == name


def test_every_asset_the_links_produce_is_pinned():
    keys = set()
    for model in m.MODELS:
        for region in m.REGION_LABELS:
            for major, top in m._MAX_MINOR.items():
                for minor in range(top + 1):
                    for nver in (0, 50):
                        v = m.parse_version(f"{major}.{minor}.0-{nver}{region}")
                        if m.version_problem(v, model):
                            continue
                        keys |= {m.soundhax_asset(v, model), m.skaterhax_asset(v, model)}
    keys.discard(None)
    for key in keys:
        assert len(PINNED_SHA256[key]) == 64
        assert key in URLS and key in MIN_SIZES and key in FILENAMES
    pinned = {k for k in PINNED_SHA256 if k.startswith(("n3ds_soundhax_", "n3ds_skaterhax_"))}
    assert keys == pinned


def test_n3ds_urls_are_official_and_soundhax_is_commit_pinned():
    allowed = (
        "https://github.com/LumaTeam/Luma3DS/releases/download/",
        "https://github.com/d0k3/GodMode9/releases/download/",
        "https://github.com/SciresM/boot9strap/releases/download/",
        "https://github.com/d0k3/SafeB9SInstaller/releases/download/",
        "https://github.com/TuxSH/universal-otherapp/releases/download/",
        "https://github.com/hacks-guide/finalize/releases/download/",
        "https://hacksguidewiki.sfo3.digitaloceanspaces.com/hacksguidewiki/Super-skaterhax-",
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/",
    )
    keys = [k for k in URLS if k.startswith("n3ds_")]
    assert len(keys) == 33
    assert all(URLS[k].startswith(allowed) for k in keys)
    assert len({FILENAMES[k] for k in FILENAMES}) == len(FILENAMES)
