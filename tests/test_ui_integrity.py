"""Testes de integridade da UI (Route 1 Studio), ponte JS <-> Api e invariantes corrigidos."""

from __future__ import annotations

import inspect
import json
import pathlib
import re
import shutil
import subprocess
from collections import Counter
from html.parser import HTMLParser

import pytest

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
    assert parser.tiles == 9, f"Esperados 9 blocos no Início, encontrados {parser.tiles}"
    assert len(parser.body_scripts) >= 10
    assert all(s["defer"] == "defer" for s in parser.body_scripts)
    for forbidden in (
        "setup_gei",
        "wizard-root-dspico",
        "wizard-root-flash",
        "dspico-set-theme",
    ):
        assert forbidden not in raw


def test_single_main_landmark_and_labelled_tabpanels():
    raw, _ = _parse_index()
    assert len(re.findall(r"<main\b", raw)) == 1 and raw.count("</main>") == 1
    panels = re.findall(r'<div id="([\w-]+)"[^>]*role="tabpanel"[^>]*>', raw)
    assert len(panels) == 6
    for panel in panels:
        tab = panel.replace("-pane-", "-tab-")
        assert re.search(rf'<div id="{panel}"[^>]*aria-labelledby="{tab}"', raw), panel
        assert re.search(rf'<button[^>]*id="{tab}"[^>]*aria-controls="{panel}"', raw), tab
    # A região viva é só o texto: o botão Cancelar fica fora dela.
    opening = re.search(r'<div id="r1k-op-progress"[^>]*>', raw).group(0)
    assert "aria-live" not in opening and "role=" not in opening
    assert re.search(r'<span id="r1k-op-progress-label"[^>]*role="status"', raw)


# DOM mínimo para o setBusy: botões com `disabled` e um MutationObserver como o do navegador
# (registra também quando um botão já desabilitado é desabilitado de novo).
_SET_BUSY_HARNESS = r"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");
const observers = [];
class FakeObserver {
  constructor(cb) { this.cb = cb; this.queue = []; this.on = false; observers.push(this); }
  observe() { this.on = true; }
  disconnect() { this.on = false; this.queue = []; }
  takeRecords() { return this.queue.splice(0); }
}
const deliver = () => observers.forEach((o) => { const r = o.takeRecords(); if (r.length) o.cb(r); });
let buttons = [];
function button(cls, id, disabled = false) {
  const classes = new Set(cls.split(" "));
  let off = disabled;
  return {
    id, innerHTML: id, dataset: {},
    classList: {
      contains: (c) => classes.has(c),
      add: (...c) => c.forEach((x) => classes.add(x)),
      remove: (...c) => c.forEach((x) => classes.delete(x)),
    },
    get disabled() { return off; },
    set disabled(v) {
      const was = off;
      off = !!v;
      if (was || off) observers.forEach((o) => o.on && o.queue.push({ target: this }));
    },
  };
}
const ctx = {
  console,
  window: {},
  document: {
    body: {},
    addEventListener() {},
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => buttons,
  },
  MutationObserver: FakeObserver,
  setInterval: () => 1,
  clearInterval() {},
  setTimeout: () => 1,
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), ctx);
const { setBusy } = ctx;
let gate, save, other, refresh, tab;
function reset() {
  gate = button("btn-primary wizard-cta", "gate", true);
  save = button("btn-primary", "save");
  other = button("btn-secondary", "other");
  refresh = button("btn-icon", "btn-refresh");
  tab = button("adv-tab", "tab");
  buttons = [gate, save, other, refresh, tab];
}
const state = () => buttons.map((b) => b.disabled);
const marks = () => buttons.filter((b) => b.dataset.busyLocked).length;

// Só volta o que estava habilitado; o evento busy repetido não perde a marca.
reset();
setBusy(true, save);
assert.deepStrictEqual(state(), [true, true, true, true, true]);
assert.ok(save.innerHTML.includes("Em andamento"));
setBusy(true);
setBusy(true, save);
setBusy(false);
assert.deepStrictEqual(state(), [true, false, false, false, false]);
assert.strictEqual(save.innerHTML, "save");
assert.strictEqual(marks(), 0);
setBusy(false);
assert.deepStrictEqual(state(), [true, false, false, false, false]);

// Outro botão de origem durante a operação: o rótulo anterior não fica preso.
reset();
setBusy(true, save);
setBusy(true, other);
assert.strictEqual(save.innerHTML, "save");
assert.ok(other.innerHTML.includes("Em andamento"));
setBusy(false);
assert.strictEqual(other.innerHTML, "other");

// A etapa mexe durante a operação: a regra dela vence, com ou sem o callback já entregue.
for (const delivered of [false, true]) {
  reset();
  setBusy(true);
  other.disabled = true;
  gate.disabled = false;
  if (delivered) deliver();
  setBusy(false);
  assert.deepStrictEqual(state(), [false, false, true, false, false]);
}
reset();
setBusy(true);
other.disabled = true;
setBusy(true);
setBusy(false);
assert.strictEqual(other.disabled, true);

// Soft busy mantém abas e Atualizar usáveis, mesmo depois de uma trava total.
reset();
setBusy(true);
setBusy(true, null, { soft: true });
assert.deepStrictEqual(state(), [true, true, true, false, false]);
setBusy(false);
assert.deepStrictEqual(state(), [true, false, false, false, false]);
"""


def test_set_busy_restores_only_what_it_locked(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node não instalado")
    script = tmp_path / "set_busy.js"
    script.write_text(_SET_BUSY_HARNESS, encoding="utf-8")
    run = subprocess.run(
        [node, str(script), str(STATIC / "app.js")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert run.returncode == 0, run.stderr


def test_n3ds_view_tile_route_and_shortcuts():
    raw, parser = _parse_index()
    tiles = re.findall(r'class="tile" data-go="([^"]+)"', raw)
    assert tiles[4:7] == ["dsi:preparar", "dsi:biblioteca", "n3ds"] and tiles[7] == "flashcards"
    assert '<section id="view-n3ds" class="view-pane hidden" data-view-pane="n3ds">' in raw
    assert "n3ds-root" in parser.ids
    assert parser.ids.count("i-n3ds") == 1
    srcs = [str(s["src"]).split("?")[0] for s in parser.body_scripts]
    assert srcs.index("app.js") < srcs.index("js/n3ds.js")

    shell = (STATIC / "js" / "shell.js").read_text(encoding="utf-8")
    views = re.search(r"const VIEWS = \[(.*?)\]", shell)
    assert views and '"n3ds"' in views.group(1)
    assert re.search(r'\bn3ds: \["Nintendo 3DS",', shell)
    assert 'if (n === 1) navigate("home")' in shell
    assert 'n === 4) go("dsi", "preparar")' in shell
    assert 'n === 5) go("dsi", "biblioteca")' in shell
    assert 'n === 8) navigate("settings")' in shell
    assert 'n === 9) navigate("n3ds")' in shell

    wizard = (STATIC / "wizard.js").read_text(encoding="utf-8")
    assert "R1K.shell.navigate('n3ds')" in wizard


def test_old_routes_land_on_existing_screens_and_steps():
    """Cada rota antiga aponta direto para uma tela atual, sem passar por outra antiga."""
    _, parser = _parse_index()
    shell = (STATIC / "js" / "shell.js").read_text(encoding="utf-8")

    def names(const):
        found = re.search(rf"const {const} = \[(.*?)\]", shell).group(1)
        return re.findall(r'"([^"]+)"', found)

    views = names("VIEWS")
    sections = {"dspico": names("DSPICO_SECTIONS"), "dsi": names("DSI_SECTIONS")}
    assert "emunand" not in views and "view-emunand" not in parser.ids
    table = re.search(r"const LEGACY_ROUTES = \{(.*?)\n  \};", shell, re.S).group(1)
    routes = {
        key: json.loads(f"[{target}]")
        for key, target in re.findall(r'^\s*"?([\w:]+)"?: \[(.*?)\],$', table, re.M)
    }
    assert routes["emunand"] == ["dspico", "emunand"]
    assert routes["emunand:hiya"] == ["dsi", "preparar", "dsi-step-hiya"]
    assert routes["dsi:softmod"] == ["dsi", "preparar"]
    assert routes["dsi:twilight"] == ["dsi", "biblioteca"]
    assert routes["tools:homebrew"] == ["dsi", "biblioteca", "fold-homebrew"]
    for key, target in routes.items():
        view, section = target[0], target[1]
        assert view in views, key
        assert section is None or section in sections[view], key
        assert f"{view}:{section}" not in routes and view not in routes, key
        if len(target) > 2:
            assert target[2] in parser.ids, key
    for view, keys in sections.items():
        for section in keys:
            assert f"{view}-pane-{section}" in parser.ids and f'"{view}:{section}": [' in shell


def test_card_state_drives_badge_home_and_dsi_trail():
    from core import card_state

    _, parser = _parse_index()
    shell = (STATIC / "js" / "shell.js").read_text(encoding="utf-8")
    trail = (STATIC / "js" / "dsi-trail.js").read_text(encoding="utf-8")
    assert hasattr(app.Api, "inspect_card") and '"inspect_card"' in shell
    # O selo não pode depender da tela aberta nem do nome do volume.
    label = shell[shell.index("function driveRoleLabel()") :]
    label = label[: label.index("\n  }\n")]
    assert "current" not in label and "name" not in label
    steps = re.findall(r'"(\w+)"', re.search(r"const STEPS = \[(.*?)\]", trail).group(1))
    for step in steps:
        assert f"dsi-step-{step}" in parser.ids
    source = inspect.getsource(card_state)
    for fold in re.findall(r'"((?:dsi-step|fold)-[\w-]+)"', source):
        assert fold in parser.ids, fold


def test_every_direct_screen_offers_the_wizard_writes():
    """O que o guia grava também precisa existir fora dele."""
    screens = "".join(
        p.read_text(encoding="utf-8")
        for p in [INDEX_HTML, STATIC / "app.js", STATIC / "dspico.js", STATIC / "js" / "dsi-trail.js"]
    )
    for method in ("setup_hiya", "install_dumptool", "setup_dspico_emunand", "import_dspico_bios"):
        assert f'method: "{method}"' in screens, method
    for action in ("setup-nand-dump", "setup-unlaunch", "update-twilight", "copy-nand", "quarantine-dcim"):
        assert f"runAction('{action}')" in screens, action
    assert "pick_cheats_file" in screens and "ejectSelectedCard()" in screens


def test_n3ds_screen_uses_contract_api_and_stays_offline():
    js = (STATIC / "js" / "n3ds.js").read_text(encoding="utf-8")
    shell = (STATIC / "js" / "shell.js").read_text(encoding="utf-8")
    assert '"inspect_n3ds_sd"' in shell
    for method in (
        "get_n3ds_recommendation",
        "prepare_n3ds_sd",
        "install_n3ds_luma",
        "prepare_n3ds_finalize",
        "copy_n3ds_backups",
        "pick_n3ds_uf2_file",
        "check_n3ds_uf2",
        "download_n3ds_uf2",
        "flash_n3ds_uf2",
        "list_rp2_volumes",
    ):
        assert f"api.{method}(" in js, method
    # Chamada por nome (R1K.cache): não é vista pelo teste das chamadas api.x().
    assert hasattr(app.Api, "inspect_n3ds_sd")
    for forbidden in ("fetch(", "XMLHttpRequest", "setInterval(", "window.open("):
        assert forbidden not in js


def test_n3ds_maintenance_and_format_profile_are_wired():
    raw, _ = _parse_index()
    js = (STATIC / "js" / "n3ds.js").read_text(encoding="utf-8")
    for method in (
        "get_n3ds_maintenance",
        "update_n3ds_component",
        "pick_n3ds_files",
        "install_n3ds_twilight",
        "backup_n3ds_folder",
        "export_n3ds_screenshots",
    ):
        assert f"api.{method}(" in js, method
    # Substituir arquivos do cartão só depois da confirmação na tela.
    assert js.count("import_n3ds_files(m, paths, true)") == 1
    assert "import_n3ds_files(m, paths, false)" in js
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'id="format-profile"' in raw and "api.get_format_plan(target, profile)" in app_js
    assert 'api.format_sd(mount, options.profile || "default")' in app_js


def test_n3ds_screen_never_treats_luma_folder_as_proof():
    """Só o teste do SELECT libera a finalização, que manda atualizar o sistema."""
    js = (STATIC / "js" / "n3ds.js").read_text(encoding="utf-8")
    assert "Liguei o console segurando SELECT e o menu do Luma3DS abriu" in js
    assert re.search(r"const ok = confirmedLuma\(\);\s+if \(ok\).*prepare_n3ds_finalize\(m, ok\)", js)
    assert "canPrepare ? bullets(FINAL_STEPS, true)" in js
    assert "já rodou neste console" not in js
    # A sugestão de apagar a SysNAND do cartão depende da conferência com o .sha.
    assert js.count("apague do cartão") == 1
    assert re.search(r"backup\.verified\s+\? \"[^\"]*apague do cartão", js)
    saved = re.search(r"localStorage\.setItem\(STORE_KEY, (.*)\);", js)
    assert saved and "selectOk" not in saved.group(1) and "b9sOk" not in saved.group(1)
    # Atualizar as unidades zera confirmações mesmo no mesmo caminho.
    assert "R1K.n3ds.onDrivesUpdated()" in (STATIC / "app.js").read_text(encoding="utf-8")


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


def test_host_library_ui_is_wired_and_offline():
    raw, _ = _parse_index()
    js = (STATIC / "js" / "host-library.js").read_text(encoding="utf-8")
    assert "js/host-library.js" in raw and 'id="rom-x-library"' in raw
    assert 'id="dspico-games-library"' in (STATIC / "js" / "routedex.js").read_text(encoding="utf-8")
    for method in (
        "fetch_library_items",
        "release_library_batch",
        "cancel_library_read",
        "connect_library_webdav",
        "unlock_library_source",
        "set_library_cache",
        "clear_library_cache",
    ):
        assert f"api.{method}(" in js
    # A conexão com o NAS é do Python; aqui só há o exemplo de endereço no campo.
    for forbidden in ("fetch(", "XMLHttpRequest", "http://"):
        assert forbidden not in js
    assert set(re.findall(r"https://[^\s\"<]*", js)) <= {"https://nas.local:5006/jogos", "https://"}
    # A senha nunca vai para o armazenamento do navegador.
    assert re.findall(r"localStorage\.setItem\(([^)]*)\)", js) == ["LAST_KEY, current"]


def test_virtual_list_starts_at_the_top():
    """Sem top, as linhas ficam depois do espaçador e a lista parece vazia."""
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert re.search(r"\.vgrid-window \{[^}]*\btop: 0;", css)


def test_set_busy_works_before_3ds_screen_is_mounted():
    js = (STATIC / "js" / "n3ds.js").read_text(encoding="utf-8")
    assert '$("n3ds-recommend").disabled' not in js


def test_rom_patch_ui_is_wired_and_warns_when_unverified():
    raw, _ = _parse_index()
    js = (STATIC / "js" / "rom-patch.js").read_text(encoding="utf-8")
    assert "js/rom-patch.js" in raw and 'id="rom-x-patch"' in raw
    assert 'id="dspico-games-patch"' in (STATIC / "js" / "routedex.js").read_text(encoding="utf-8")
    for method in ("pick_patch_input", "apply_rom_patch", "release_library_batch", "cancel_library_read"):
        assert f"api.{method}(" in js
    assert "res.verified" in js and "não traz verificação" in js
    for forbidden in ("fetch(", "XMLHttpRequest", "http://", "https://", "innerHTML +="):
        assert forbidden not in js


def test_downloads_settings_only_ask_the_network_on_click():
    raw, parser = _parse_index()
    js = (STATIC / "js" / "downloads.js").read_text(encoding="utf-8")
    shell = (STATIC / "js" / "shell.js").read_text(encoding="utf-8")
    assert {"downloads-panel", "downloads-check", "downloads-status", "downloads-live"} <= set(parser.ids)
    assert re.findall(r'name="download-channel" value="(\w+)"', raw) == ["latest", "verified"]
    assert "js/downloads.js" in raw and "R1K.downloads.mount()" in shell
    # Só o campo do canal vai para set_prefs, que junta com as outras preferências.
    assert "api.set_prefs({ download_channel: value })" in js
    # Abrir a tela lê a preferência local; a consulta vem do botão.
    mount = js[js.index("async function mount()"):]
    assert "get_download_status" not in mount and "api.get_prefs()" in mount
    assert mount.count("check(") == 1 and 'addEventListener("click", () => check(true))' in mount
    for forbidden in ("fetch(", "XMLHttpRequest", "setInterval(", "setTimeout(", "http://", "https://"):
        assert forbidden not in js


def test_n3ds_firmware_download_needs_explicit_confirmation():
    js = (STATIC / "js" / "n3ds.js").read_text(encoding="utf-8")
    assert js.count("api.download_n3ds_uf2(true)") == 1
    assert '"n3ds-uf2-download": () => askUf2(true)' in js
    assert '"n3ds-uf2-accept": downloadUf2' in js
    assert "if (busy || !fw.ask) return;" in js
    assert "sem licença nem código-fonte publicados" in js
    assert "O app não o baixa" not in js


def test_flashcard_screens_do_not_offer_a_kernel_the_core_cannot_install():
    """setup_r4 exige uma pasta do usuário: nenhum kernel R4 vem do app."""
    for name in ("app.js", "wizard.js"):
        assert "Wood R4" not in (STATIC / name).read_text(encoding="utf-8")
