"""Testes de integridade da UI (Route 1 Studio), ponte JS <-> Api e invariantes corrigidos."""

from __future__ import annotations

import inspect
import json
import pathlib
import re
from collections import Counter
from html.parser import HTMLParser

import app
from core import disks, dspico_emulators, library_views

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
INDEX_HTML = STATIC / "index.html"

JS_BUILTIN_METHODS = {
    "add",
    "addEventListener",
    "appendChild",
    "catch",
    "classList",
    "clear",
    "click",
    "concat",
    "delete",
    "every",
    "filter",
    "find",
    "focus",
    "forEach",
    "get",
    "getAttribute",
    "has",
    "includes",
    "indexOf",
    "join",
    "localeCompare",
    "map",
    "match",
    "pop",
    "preventDefault",
    "push",
    "querySelector",
    "querySelectorAll",
    "reduce",
    "remove",
    "replace",
    "set",
    "setAttribute",
    "slice",
    "some",
    "sort",
    "split",
    "startsWith",
    "stopPropagation",
    "test",
    "then",
    "toFixed",
    "toLowerCase",
    "toString",
    "toUpperCase",
    "trim",
    "endsWith",
}


class _HtmlAudit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids: list[str] = []
        self.tiles = 0
        self.title = ""
        self._in_title = False
        self.head_scripts: list[dict[str, str | None]] = []
        self.body_scripts: list[dict[str, str | None]] = []
        self._zone = "head"

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "body":
            self._zone = "body"
        elif tag == "title":
            self._in_title = True
        eid = d.get("id")
        if eid:
            self.ids.append(eid)
        cls = (d.get("class") or "").split()
        if "tile" in cls:
            self.tiles += 1
        if tag == "script" and d.get("src"):
            rec = {"src": d.get("src"), "defer": "defer" if "defer" in d else None}
            if self._zone == "head":
                self.head_scripts.append(rec)
            else:
                self.body_scripts.append(rec)

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def _parse_index() -> tuple[str, _HtmlAudit]:
    raw = INDEX_HTML.read_text(encoding="utf-8")
    parser = _HtmlAudit()
    parser.feed(raw)
    return raw, parser


def test_index_html_no_duplicate_ids():
    _, parser = _parse_index()
    counts = Counter(parser.ids)
    dups = {k: v for k, v in counts.items() if v > 1}
    assert not dups, f"IDs duplicados em static/index.html: {dups}"


def test_index_html_rebrand_structure_and_deferred_scripts():
    raw, parser = _parse_index()
    assert parser.title.strip() == "Route 1 Studio"
    assert parser.tiles == 8, f"Esperados 8 blocos no Início, encontrados {parser.tiles}"
    assert len(parser.body_scripts) >= 10
    assert all(s["defer"] == "defer" for s in parser.body_scripts)
    for forbidden in (
        "setup_gei",
        "wizard-root-dspico",
        "wizard-root-flash",
        "dspico-set-theme",
    ):
        assert forbidden not in raw


def test_all_js_api_calls_exist_on_app_api():
    api_methods = {
        name
        for name, _ in inspect.getmembers(app.Api, predicate=inspect.isfunction)
        if not name.startswith("_")
    }
    js_files = sorted(list(STATIC.glob("*.js")) + list((STATIC / "js").glob("*.js")))
    assert js_files
    missing: list[tuple[str, int, str]] = []
    for js_path in js_files:
        text = js_path.read_text(encoding="utf-8")
        for m in re.finditer(r"\b(?:api2?|a)\s*\.\s*([a-z][a-z0-9_]*)\s*\(", text):
            meth = m.group(1)
            if meth in JS_BUILTIN_METHODS:
                continue
            if meth not in api_methods:
                line = text.count("\n", 0, m.start()) + 1
                missing.append((str(js_path.relative_to(ROOT)), line, meth))
    assert not missing, f"Chamadas JS inexistentes em app.Api: {missing}"


def test_windows_drive_buffer_order():
    src = inspect.getsource(disks._get_mounted_drives_windows)
    pos_buf = src.index("ctypes.create_unicode_buffer(")
    pos_len = src.index("len(buf)")
    assert pos_buf < pos_len


def test_dspico_emulators_rejects_corrupt_or_bom_settings(tmp_path):
    pico = tmp_path / "_pico"
    pico.mkdir()
    settings = pico / "settings.json"
    emu_id = next(
        e["id"]
        for e in dspico_emulators.EMULATOR_CATALOG
        if dspico_emulators._pin_ready(e["cache_key"])
    )

    # JSON com BOM UTF-8
    raw_bom = b"\xef\xbb\xbf{}"
    settings.write_bytes(raw_bom)
    ok, msg, _ = dspico_emulators.install_dspico_emulators(str(tmp_path), [emu_id])
    assert not ok
    assert "BOM" in msg or "settings.json" in msg
    assert settings.read_bytes() == raw_bom

    # JSON corrompido
    raw_bad = b"{corrupt"
    settings.write_bytes(raw_bad)
    ok2, _msg2, _ = dspico_emulators.install_dspico_emulators(str(tmp_path), [emu_id])
    assert not ok2
    assert settings.read_bytes() == raw_bad


def test_library_overview_returns_folders_and_play_stats_returns_stale(tmp_path):
    (tmp_path / "_pico").mkdir()
    nds_dir = tmp_path / "Games" / "nds" / "Sub"
    nds_dir.mkdir(parents=True)
    (nds_dir / "Sample.nds").write_bytes(b"TEST")
    (tmp_path / "_pico" / "gamedata.json").write_text(
        json.dumps(
            {
                "games": {
                    "Sample.nds": {"launchCount": 2, "playMinutes": 15, "favorite": True},
                    "MissingGame.nds": {"launchCount": 1, "playMinutes": 5},
                }
            }
        ),
        encoding="utf-8",
    )

    ov = library_views.library_overview(str(tmp_path))
    assert ov["success"] is True
    assert "Games/nds" in ov["folders"]
    assert "Games/nds/Sub" in ov["folders"]

    st = library_views.play_stats(str(tmp_path))
    assert st["success"] is True
    stale_names = [e.get("fileName") for e in st["stale"]]
    assert "MissingGame.nds" in stale_names
    assert "Sample.nds" not in stale_names


def test_loaded_css_bundle_budget():
    loaded = [
        "themes.css",
        "tailwind.css",
        "style.css",
        "app.css",
        "skins.css",
        "console.css",
        "picodex.css",
    ]
    total = sum((STATIC / name).stat().st_size for name in loaded)
    assert total < 172_000, f"CSS carregado total = {total} bytes (limite < 172000)"
