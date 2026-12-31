"""Comportamento dos módulos de ``static/js`` em Node, com um DOM mínimo e uma API simulada.

O DOM abaixo cobre só o que esses módulos usam: innerHTML, seletores simples, foco e eventos.
Layout e navegação nativa do Tab continuam sendo conferidos no app.
"""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
JS = ROOT / "static" / "js"

DOM = r"""
const fs = require("fs");
const vm = require("vm");
const VOID = new Set(["input", "img", "br", "use", "hr"]);
const decode = (s) => s.replace(/&(lt|gt|quot|#39|amp);/g, (_, n) => ({ lt: "<", gt: ">", quot: '"', "#39": "'", amp: "&" })[n]);
let doc = null;

class Text { constructor(t) { this.text = t; this.parentNode = null; } get textContent() { return this.text; } }

class El {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.attrs = {}; this.childNodes = []; this.parentNode = null; this.style = {}; this.on = {};
    this.scrollTop = 0; this.clientHeight = 280;
    this.dataset = new Proxy({}, {
      get: (_, k) => this.attrs["data-" + k], set: (_, k, v) => ((this.attrs["data-" + k] = String(v)), true),
    });
    const el = this;
    this.classList = {
      get all() { return (el.attrs.class || "").split(/\s+/).filter(Boolean); },
      contains(c) { return this.all.includes(c); },
      add(...c) { el.attrs.class = [...new Set([...this.all, ...c])].join(" "); },
      remove(...c) { el.attrs.class = this.all.filter((x) => !c.includes(x)).join(" "); },
      toggle(c, f) { const want = f === undefined ? !this.contains(c) : !!f; want ? this.add(c) : this.remove(c); return want; },
    };
  }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  removeAttribute(k) { delete this.attrs[k]; }
  get id() { return this.attrs.id || ""; } set id(v) { this.attrs.id = v; }
  get name() { return this.attrs.name || ""; }
  get type() { return this.attrs.type || ""; } set type(v) { this.attrs.type = v; }
  get className() { return this.attrs.class || ""; } set className(v) { this.attrs.class = v; }
  get disabled() { return "disabled" in this.attrs; } set disabled(v) { v ? (this.attrs.disabled = "") : delete this.attrs.disabled; }
  get open() { return "open" in this.attrs; } set open(v) { v ? (this.attrs.open = "") : delete this.attrs.open; }
  get checked() { return this._checked === undefined ? "checked" in this.attrs : this._checked; } set checked(v) { this._checked = !!v; }
  get value() {
    if (this._value !== undefined) return this._value;
    if (this.tagName !== "SELECT") return this.attrs.value || "";
    const o = this.querySelectorAll("option");
    const hit = o.find((x) => "selected" in x.attrs) || o[0];
    return hit ? hit.attrs.value || "" : "";
  }
  set value(v) { this._value = String(v); }
  get tabIndex() {
    if ("tabindex" in this.attrs) return Number(this.attrs.tabindex);
    return ["BUTTON", "INPUT", "SELECT", "TEXTAREA", "SUMMARY"].includes(this.tagName) ? 0 : -1;
  }
  get children() { return this.childNodes.filter((n) => n instanceof El); }
  get firstElementChild() { return this.children[0] || null; }
  get textContent() { return this.childNodes.map((n) => n.textContent).join(""); }
  set textContent(t) { this.childNodes = []; if (t !== "") this.appendChild(new Text(String(t))); }
  get innerHTML() { return this._raw || ""; }
  set innerHTML(html) { this._raw = html; this._value = undefined; this.childNodes = []; parse(this, html); }
  appendChild(n) {
    if (n.tagName === "#FRAGMENT") { [...n.childNodes].forEach((c) => this.appendChild(c)); return n; }
    n.parentNode = this; this.childNodes.push(n); return n;
  }
  append(...n) { n.forEach((x) => this.appendChild(x)); }
  remove() { if (this.parentNode) this.parentNode.childNodes = this.parentNode.childNodes.filter((c) => c !== this); this.parentNode = null; }
  contains(n) { for (; n; n = n.parentNode) if (n === this) return true; return false; }
  walk() { return this.children.flatMap((c) => [c, ...c.walk()]); }
  matches(sel) { return sel.split(",").some((s) => matchPath(this, s.trim())); }
  closest(sel) { for (let n = this; n instanceof El; n = n.parentNode) if (n.matches(sel)) return n; return null; }
  querySelectorAll(sel) { return this.walk().filter((n) => n.matches(sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  getClientRects() {
    for (let n = this, kid = null; n; kid = n, n = n.parentNode) {
      if (n === doc.body) return [{}];
      if (n.classList.contains("hidden") || (n.tagName === "DETAILS" && !n.open && kid && kid.tagName !== "SUMMARY")) return [];
    }
    return [];
  }
  addEventListener(t, f) { (this.on[t] = this.on[t] || []).push(f); }
  removeEventListener(t, f) { this.on[t] = (this.on[t] || []).filter((x) => x !== f); }
  focus() {
    if (this.disabled || !this.getClientRects().length || !(this.tabIndex >= 0 || "tabindex" in this.attrs)) return;
    doc.active = this;
    fire(this, "focusin");
  }
  scrollIntoView() {}
  click() {
    if (this.disabled) return;
    if (this.type === "submit" && this.closest("form")) return fire(this.closest("form"), "submit");
    fire(this, "click");
  }
}

function matchOne(el, sel) {
  let m; let rest = sel;
  while (rest) {
    if ((m = /^:not\(([^)]*)\)/.exec(rest))) { if (matchOne(el, m[1])) return false; }
    else if ((m = /^:(checked|disabled)/.exec(rest))) { if (!el[m[1]]) return false; }
    else if ((m = /^\[([\w-]+)(?:="([^"]*)")?\]/.exec(rest))) { if (!(m[1] in el.attrs) || (m[2] !== undefined && el.attrs[m[1]] !== m[2])) return false; }
    else if ((m = /^#([\w-]+)/.exec(rest))) { if (el.id !== m[1]) return false; }
    else if ((m = /^\.([\w-]+)/.exec(rest))) { if (!el.classList.contains(m[1])) return false; }
    else if ((m = /^\w+/.exec(rest))) { if (el.tagName !== m[0].toUpperCase()) return false; }
    else throw new Error("seletor fora do DOM de teste: " + sel);
    rest = rest.slice(m[0].length);
  }
  return true;
}
function matchPath(el, sel) {
  const parts = sel.split(/\s+/);
  if (!matchOne(el, parts.pop())) return false;
  for (let n = el.parentNode; parts.length && n instanceof El; n = n.parentNode) if (matchOne(n, parts[parts.length - 1])) parts.pop();
  return !parts.length;
}
function parse(root, html) {
  const stack = [root];
  const re = /<\/([\w-]+)>|<([\w-]+)((?:\s+[\w:-]+(?:="[^"]*")?)*)\s*(\/?)>|([^<]+)/g;
  let end = 0;
  for (let m; (m = re.exec(html)); end = re.lastIndex) {
    if (m.index !== end) throw new Error("HTML inválido perto de: " + html.slice(end, end + 60));
    const top = stack[stack.length - 1];
    if (m[1]) { if (top.tagName !== m[1].toUpperCase()) throw new Error(`</${m[1]}> fecha <${top.tagName}>`); stack.pop(); }
    else if (m[2]) {
      const el = new El(m[2]);
      for (const a of m[3].matchAll(/([\w:-]+)(?:="([^"]*)")?/g)) el.attrs[a[1]] = decode(a[2] || "");
      top.appendChild(el);
      if (!VOID.has(m[2]) && !m[4]) stack.push(el);
    } else top.appendChild(new Text(decode(m[5])));
  }
  if (end !== html.length || stack.length !== 1) throw new Error("HTML incompleto: " + html.slice(end, end + 60));
}
/** Captura no document, alvo e subida, com stopPropagation e o on<evento> do elemento. */
function fire(target, type, extra) {
  const ev = { type, target, defaultPrevented: false, stopped: false, preventDefault() { this.defaultPrevented = true; }, stopPropagation() { this.stopped = true; }, ...extra };
  for (const [f, capture] of [...(doc.on[type] || [])]) if (capture) f(ev);
  for (let n = target; n && !ev.stopped; n = n.parentNode) {
    if (typeof n["on" + type] === "function") n["on" + type](ev);
    for (const f of [...(n.on[type] || [])]) f(ev);
  }
  if (!ev.stopped) for (const [f, capture] of [...(doc.on[type] || [])]) if (!capture) f(ev);
  return ev;
}

const html = new El("html");
const body = new El("body");
html.appendChild(body);
doc = {
  body, active: body, on: {},
  createElement: (t) => new El(t),
  createDocumentFragment: () => new El("#fragment"),
  getElementById: (id) => html.walk().find((n) => n.id === id) || null,
  querySelector: (s) => html.querySelector(s),
  querySelectorAll: (s) => html.querySelectorAll(s),
  addEventListener(t, f, c) { (this.on[t] = this.on[t] || []).push([f, !!c]); },
  removeEventListener(t, f) { this.on[t] = (this.on[t] || []).filter(([x]) => x !== f); },
  get activeElement() { return html.contains(this.active) && !this.active.disabled ? this.active : body; },
};

const calls = [];
const log = [];
const api = {};
/** Chama a resposta definida pelo cenário; método sem resposta devolve sucesso vazio. */
const bridgeApi = new Proxy({}, {
  get: (_, name) => (name === "then" ? undefined : (...args) => {
    calls.push([name, ...args]);
    return Promise.resolve().then(() => (api[name] ? api[name](...args) : { success: true }));
  }),
});
const store = {};
const g = {
  document: doc, console, setTimeout, clearTimeout,
  busy: false, selectedDrive: { mount_path: "/Volumes/SD", name: "SD" },
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
  getApi: () => bridgeApi, waitForApi: async () => bridgeApi,
  escapeHtml: (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"),
  formatProgressBytes: (n) => `${n} B`,
  appendLog: (text, kind) => log.push([kind, text]),
  setBusy: (on) => { g.busy = on; if (g.R1K.n3ds) g.R1K.n3ds.onBusyChange(); },
  _r1sStateRow: (ok, label) => `<li>${label}</li>`,
  fetchDrives: async () => {},
  alert: (t) => log.push(["alert", t]), confirm: () => true,
};
g.window = g;
g.R1K = { cache: { getN3ds: async () => null, invalidate() {} } };
vm.createContext(g);
const load = (...names) => names.forEach((n) => vm.runInContext(fs.readFileSync(`${process.argv[2]}/${n}.js`, "utf8"), g, { filename: n }));
const $ = (id) => doc.getElementById(id);
const tick = (ms) => new Promise((r) => setTimeout(r, ms || 5));
const defer = () => { const d = {}; d.promise = new Promise((ok, no) => { d.resolve = ok; d.reject = no; }); return d; };
const count = (name) => calls.filter((c) => c[0] === name).length;
const change = (el) => fire(el, "change");
const key = (k, extra) => fire(doc.activeElement, "keydown", { key: k, ...extra });
process.on("unhandledRejection", (e) => { console.error("rejeição sem tratamento:", e); process.exit(3); });
"""


@pytest.fixture
def run(tmp_path):
    """Executa um cenário assíncrono e devolve o objeto que ele retorna."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js não está instalado")

    def _run(scenario: str):
        script = tmp_path / "scenario.js"
        script.write_text(
            f"{DOM}\n(async () => {{\n{scenario}\n}})().then(\n"
            '  (r) => console.log("RESULT" + JSON.stringify(r)),\n'
            "  (e) => { console.error(e); process.exit(2); },\n);\n",
            encoding="utf-8",
        )
        done = subprocess.run(
            [node, str(script), str(JS)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout.rsplit("RESULT", 1)[1])

    return _run


# ------------------------------------------------------------------ janela da PicoDex


def test_modal_keeps_tab_inside_the_dialog(run):
    r = run(
        """
        load("picodex-ui");
        body.innerHTML = '<button id="fora">Fora</button>';
        $("fora").focus();
        const m = g.R1K.picodex.modal({ title: "Teste" });
        m.body.innerHTML = '<input id="a"><button id="off" disabled>x</button><div class="hidden"><button id="oculto">x</button></div><button id="b">B</button><button id="fim" disabled>x</button>';
        await tick();
        const out = { inicial: doc.activeElement.id };
        $("b").focus();
        out.tab = key("Tab").defaultPrevented && doc.activeElement.classList.contains("pdx-close");
        out.volta = key("Tab", { shiftKey: true }).defaultPrevented && doc.activeElement.id;
        $("a").focus();
        out.meio = key("Tab").defaultPrevented;
        $("fora").focus(); // Tab nativo que saiu do diálogo
        out.fuga = m.el.contains(doc.activeElement);
        key("Escape");
        out.fechou = !doc.querySelector(".pdx-overlay") && doc.activeElement.id;
        $("fora").focus();
        out.solto = doc.activeElement.id;
        return out;
        """
    )
    assert r == {
        "inicial": "a",
        "tab": True,
        "volta": "b",
        "meio": False,
        "fuga": True,
        "fechou": "fora",
        "solto": "fora",
    }


# ------------------------------------------------------------------ biblioteca do computador

HOST = """
load("virtual-grid", "picodex-ui", "host-library");
const SRC = { id: "s1", label: "Jogos" };
const GAME = { id: "g1", name: "A.nds", folder: "", size: 10, platform: "nds", targets: ["dspico"] };
api.list_library_sources = () => ({ success: true, sources: [SRC], cache: { limit_gb: 4, used: 5 } });
api.scan_library_source = () => ({ success: true, items: [GAME] });
const open = (fn) => g.R1K.hostLibrary.open("dspico", fn || (async () => {}));
"""


def test_library_opens_without_browser_storage(run):
    r = run(
        HOST
        + """
        g.localStorage = { getItem() { throw new Error("bloqueado"); }, setItem() { throw new Error("bloqueado"); } };
        open();
        await tick();
        return { status: $("hl-status").textContent, botao: $("hl-refresh").textContent, add: $("hl-add").disabled };
        """
    )
    assert r == {"status": "1 jogo", "botao": "Atualizar lista", "add": False}


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        ("{ success: true, items: null }", "Nenhum jogo compatível nesta pasta."),
        ("{ success: true, items: [null, { id: 'x' }] }", "Nenhum jogo compatível nesta pasta."),
        ("{ success: true, items: [], skipped_folders: 1 }", "Nenhum jogo compatível nesta pasta. 1 pasta não foi lida."),
        (
            "{ success: true, items: [], truncated: true, skipped_folders: 3 }",
            "Nenhum jogo compatível nesta pasta. A pasta é grande demais e a lista está incompleta "
            "(0 jogos). Adicione uma pasta menor para ver o resto. 3 pastas não foram lidas.",
        ),
        ("null", "Não foi possível ler a pasta."),
        ("Promise.reject(new Error('ponte caiu'))", "ponte caiu"),
    ],
)
def test_library_leaves_reading_state_on_bad_answers(run, answer, status):
    r = run(
        HOST
        + f"""
        api.scan_library_source = () => ({answer});
        open();
        await tick();
        return {{ status: $("hl-status").textContent, botao: $("hl-refresh").textContent }};
        """
    )
    assert r == {"status": status, "botao": "Atualizar lista"}


def test_library_tolerates_missing_source_and_error_text(run):
    r = run(
        HOST
        + """
        open();
        await tick();
        api.add_library_source = () => ({ success: true });
        $("hl-add").click();
        await tick();
        const semFonte = $("hl-status").textContent;
        api.add_library_source = () => ({ success: false });
        $("hl-add").click();
        await tick();
        const semTexto = $("hl-status").textContent;
        api.list_library_sources = () => ({ success: true, sources: null });
        api.add_library_source = () => ({ success: true, source: { id: "sumiu" } });
        $("hl-add").click();
        await tick();
        return { semFonte, semTexto, vazia: $("hl-status").textContent };
        """
    )
    assert r["semFonte"] == r["semTexto"] == "Não foi possível adicionar a pasta."
    assert r["vazia"] == "Escolha uma pasta para ver os jogos."


def test_library_handlers_report_bridge_failures(run):
    r = run(
        HOST
        + """
        const boom = (t) => () => Promise.reject(new Error(t));
        open();
        await tick();
        const out = {};
        api.set_library_cache = boom("limite");
        $("hl-limit").value = "16";
        change($("hl-limit"));
        await tick();
        out.limite = [$("hl-status").textContent, $("hl-limit").value];
        api.clear_library_cache = boom("limpar");
        $("hl-clear").click();
        await tick();
        out.limpar = $("hl-status").textContent;
        api.remove_library_source = boom("esquecer");
        $("hl-forget").click();
        await tick();
        out.esquecer = $("hl-status").textContent;
        const late = defer();
        api.scan_library_source = () => late.promise;
        $("hl-refresh").click();
        await tick();
        api.cancel_library_read = boom("parar");
        $("hl-refresh").click();
        await tick();
        out.parar = $("hl-status").textContent;
        late.resolve({ success: false, cancelled: true, error: "Leitura cancelada." });
        await tick();
        out.fim = $("hl-status").textContent;
        return out;
        """
    )
    assert r == {
        "limite": ["limite", "4"],
        "limpar": "limpar",
        "esquecer": "esquecer",
        "parar": "parar",
        "fim": "Leitura cancelada.",
    }


def test_library_focus_stays_on_an_enabled_control(run):
    r = run(
        HOST
        + """
        const late = defer();
        api.scan_library_source = () => late.promise;
        open();
        await tick(20);
        const lendo = doc.activeElement.id;
        late.resolve({ success: true, items: [GAME] });
        await tick();
        $("hl-source").focus();
        api.scan_library_source = () => defer().promise;
        change($("hl-source"));
        await tick();
        return { lendo, troca: doc.activeElement.id, texto: $("hl-refresh").textContent };
        """
    )
    assert r == {"lendo": "hl-refresh", "troca": "hl-refresh", "texto": "Parar leitura"}


def test_closing_the_library_cancels_a_pending_connection(run):
    r = run(
        HOST
        + """
        const late = defer();
        api.connect_library_webdav = () => late.promise;
        open();
        await tick();
        $("hl-dav").click();
        $("hl-url").value = "https://nas.local/jogos";
        $("hl-connect").click();
        await tick();
        const antes = count("cancel_library_read");
        doc.querySelector(".pdx-close").click();
        await tick();
        const depois = count("cancel_library_read");
        late.resolve({ success: false, cancelled: true });
        await tick();
        // Sem leitura em curso, fechar não cancela nada.
        open();
        await tick();
        doc.querySelector(".pdx-close").click();
        await tick();
        return [antes, depois, count("cancel_library_read")];
        """
    )
    assert r == [0, 1, 1]


def test_library_never_asks_to_trust_an_unreadable_certificate(run):
    r = run(
        HOST
        + """
        let perguntas = 0;
        g.confirm = () => { perguntas += 1; return true; };
        open();
        await tick();
        $("hl-dav").click();
        $("hl-url").value = "https://nas.local/jogos";
        api.connect_library_webdav = () => ({ success: true, needs_trust: 7 });
        $("hl-connect").click();
        await tick();
        const ruim = [perguntas, count("connect_library_webdav"), $("hl-connect").disabled];
        api.connect_library_webdav = (u, n, p, trust) => (trust ? { success: true, source: SRC } : { success: true, needs_trust: "abcd" });
        $("hl-connect").click();
        await tick();
        return { ruim, bom: [perguntas, calls.filter((c) => c[0] === "connect_library_webdav").pop()[4]] };
        """
    )
    assert r == {"ruim": [0, 1, False], "bom": [1, "abcd"]}


def test_library_copy_releases_the_batch_even_when_import_fails(run):
    r = run(
        HOST
        + """
        api.fetch_library_items = () => ({ success: true, token: "library:1" });
        api.release_library_batch = () => Promise.reject(new Error("ponte caiu"));
        open(async () => { throw new Error("importação falhou"); });
        await tick();
        $("hl-all").click();
        $("hl-copy").click();
        await tick();
        return { log: log.filter((l) => l[0] === "error"), liberou: count("release_library_batch"), busy: g.busy };
        """
    )
    assert r == {"log": [["error", "importação falhou"]], "liberou": 1, "busy": False}


# ------------------------------------------------------------------ patch local

PATCH = """
load("picodex-ui", "rom-patch");
api.pick_patch_input = (kind) => ({ success: true, pick: { id: kind, name: kind } });
let imports = [];
g.R1K.romPatch.open("dspico", async (t) => { imports.push(t); });
const choose = async () => { $("rp-rom").click(); $("rp-patch").click(); await tick(); };
"""


def test_patch_double_click_runs_once(run):
    r = run(
        PATCH
        + """
        const late = defer();
        api.apply_rom_patch = () => late.promise;
        await choose();
        $("rp-run").click();
        $("rp-run").click(); // antes de a ponte responder: vale como «Cancelar»
        await tick();
        const out = { execucoes: count("apply_rom_patch"), cancelou: count("cancel_library_read") };
        late.reject(new Error("ponte caiu"));
        await tick();
        out.fim = [$("rp-run").textContent, $("rp-status").textContent, $("rp-rom").disabled];
        return out;
        """
    )
    assert r == {
        "execucoes": 1,
        "cancelou": 1,
        "fim": ["Aplicar patch", "ponte caiu", False],
    }


def test_patch_tolerates_incomplete_answers(run):
    r = run(
        PATCH
        + """
        const out = {};
        api.pick_patch_input = () => ({ success: true });
        $("rp-rom").click();
        await tick();
        out.semEscolha = [$("rp-status").textContent, $("rp-run").disabled];
        api.pick_patch_input = (kind) => ({ success: true, pick: { id: kind, name: kind } });
        await choose();
        api.apply_rom_patch = () => ({ success: true, name: "x.nds", size: 1, verified: true });
        $("rp-run").click();
        await tick();
        out.semDestino = [$("rp-card").classList.contains("hidden"), count("release_library_batch")];
        api.apply_rom_patch = () => ({ success: true, name: "x.nds", size: 1, token: "library:1", targets: ["twilight"] });
        api.release_library_batch = () => Promise.reject(new Error("ponte caiu"));
        $("rp-run").click();
        await tick();
        out.outroDestino = [$("rp-card").classList.contains("hidden"), calls.filter((c) => c[0] === "release_library_batch")];
        api.apply_rom_patch = () => null;
        $("rp-run").click();
        await tick();
        out.vazio = $("rp-status").textContent;
        return out;
        """
    )
    assert r["semEscolha"] == ["Não foi possível abrir o que você escolheu.", True]
    assert r["semDestino"] == [True, 0]
    assert r["outroDestino"] == [True, [["release_library_batch", "library:1"]]]
    assert r["vazio"] == "Não foi possível aplicar o patch."


def test_patch_says_when_the_card_copy_is_missing(run):
    r = run(
        PATCH
        + """
        api.apply_rom_patch = () => ({ success: true, name: "x.nds", size: 1, token: "", targets: ["dspico"], verified: true, card_ready: false });
        await choose();
        $("rp-run").click();
        await tick();
        return { texto: $("rp-status").textContent, botao: $("rp-card").classList.contains("hidden") };
        """
    )
    assert r["texto"].startswith("Pronto: x.nds")
    assert "escolha este arquivo em «Adicionar jogos»" in r["texto"]
    assert r["botao"] is True


def test_patch_result_goes_to_the_card_once(run):
    r = run(
        PATCH
        + """
        api.apply_rom_patch = () => ({ success: true, name: "x.nds", size: 1, token: "library:1", targets: ["dspico"], verified: true });
        await choose();
        $("rp-run").click();
        await tick();
        const card = $("rp-card");
        g.busy = true;
        card.click();
        await tick();
        const ocupado = [imports.length, $("rp-status").textContent];
        g.busy = false;
        card.click();
        card.click();
        await tick();
        return { ocupado, imports, liberou: count("release_library_batch") };
        """
    )
    assert r["ocupado"] == [0, "Aguarde a operação em andamento terminar."]
    assert r["imports"] == ["library:1"]
    assert r["liberou"] == 1


# ------------------------------------------------------------------ downloads


def test_downloads_refuse_a_check_while_saving_the_channel(run):
    r = run(
        """
        load("downloads");
        body.innerHTML = '<section id="downloads-panel"><input type="radio" name="download-channel" value="latest" checked><input type="radio" name="download-channel" value="verified"><button id="downloads-check">Verificar versões</button><p id="downloads-live"></p><div id="downloads-status"></div></section>';
        api.get_prefs = () => ({ success: true, prefs: {} });
        await g.R1K.downloads.mount();
        const late = defer();
        api.set_prefs = () => late.promise;
        const radios = doc.querySelectorAll('[name="download-channel"]');
        const state = () => [$("downloads-check"), ...radios].map((e) => e.getAttribute("aria-disabled"));
        const out = { antes: state() };
        radios[0].checked = false;
        radios[1].checked = true;
        change(radios[1]);
        await tick();
        out.salvando = state();
        $("downloads-check").click();
        await tick();
        out.consultas = count("get_download_status");
        late.resolve({ success: true });
        await tick();
        out.depois = state();
        api.get_download_status = () => ({ success: true, items: [{ label: "<img src=x>", state: "update", reason: "<b>" }] });
        $("downloads-check").click();
        await tick();
        out.marcacao = $("downloads-status").querySelectorAll("img, b").length;
        return out;
        """
    )
    assert r == {
        "antes": ["false"] * 3,
        "salvando": ["true"] * 3,
        "consultas": 0,
        "depois": ["false"] * 3,
        "marcacao": 0,
    }


# ------------------------------------------------------------------ Nintendo 3DS

N3DS = """
load("n3ds");
body.innerHTML = '<div id="n3ds-root"></div>';
let card = { success: true, stage: "empty", stage_label: "Cartão vazio", next_action: "prepare", is_fat32: true, free_bytes: 4e9, issues: [] };
g.R1K.cache.getN3ds = async () => ({ ...card });
const METHOD = { id: "ntrboot", title: "ntrboot", automated: true };
api.get_n3ds_recommendation = () => ({ success: true, primary: METHOD, alternatives: [] });
const start = async (saved) => {
  store["route1.n3ds"] = JSON.stringify({ dspico: true, method: "ntrboot", confirmed: true, ...saved });
  g.R1K.n3ds.refresh("/Volumes/SD");
  await tick();
};
const openCare = async () => { $("n3ds-care").open = true; fire($("n3ds-care"), "toggle"); await tick(); };
"""


def test_n3ds_has_one_live_region_and_marks_the_step_on_the_summary(run):
    r = run(
        N3DS
        + """
        await start();
        return {
          vivas: $("n3ds-root").querySelectorAll("[aria-live]").map((e) => e.id),
          atual: $("n3ds-root").querySelectorAll('[aria-current="step"]').map((e) => [e.tagName, e.parentNode.id]),
          anuncio: $("n3ds-live").textContent,
        };
        """
    )
    assert r["vivas"] == ["n3ds-live"]
    assert r["atual"] == [["SUMMARY", "n3ds-step-2"]]
    assert r["anuncio"] == "Cartão lido: Cartão vazio."


def test_n3ds_hides_unknown_sizes_and_survives_a_failed_read(run):
    r = run(
        N3DS
        + """
        delete card.free_bytes;
        card.backups = { count: 2 };
        await start();
        const semTamanho = $("n3ds-body-2").textContent;
        g.R1K.cache.getN3ds = () => Promise.reject(new Error("ponte <caiu>"));
        $("n3ds-reload").click();
        await tick();
        return { semTamanho, falha: $("n3ds-body-2").textContent, anuncio: $("n3ds-live").textContent };
        """
    )
    assert "NaN" not in r["semTamanho"] and "livres" not in r["semTamanho"]
    assert "tamanho desconhecido" in r["semTamanho"]
    assert "ponte <caiu>" in r["falha"] and r["anuncio"] == "ponte <caiu>"


def test_n3ds_maintenance_accepts_missing_components(run):
    r = run(
        N3DS
        + """
        card = { ...card, has_luma_folder: true, stage: "luma_ready", next_action: "boot_console" };
        const care = { success: true, luma: null, screenshots: { count: "1", total_bytes: 5000 } };
        api.get_n3ds_maintenance = () => care;
        await start();
        await openCare();
        const um = $("n3ds-body-care").textContent;
        care.screenshots.count = 3;
        $("n3ds-care-reload").click();
        await tick();
        const tres = $("n3ds-body-care").textContent;
        care.screenshots.count = "<b>x</b>";
        $("n3ds-care-reload").click();
        await tick();
        return { um, tres, nenhuma: $("n3ds-body-care").textContent };
        """
    )
    assert "Luma3DS: versão não identificada" in r["um"]
    assert "Há 1 captura do Luma3DS (5 KB)" in r["um"]
    assert "Há 3 capturas do Luma3DS" in r["tres"]
    assert "Não há capturas do Luma3DS." in r["nenhuma"]


def test_n3ds_shows_leftover_warning_once_and_escaped(run):
    """O Python cita os restos de gravação em ``issues``, na leitura do cartão e na manutenção."""
    r = run(
        N3DS
        + """
        const text = "O cartão tem restos de uma gravação interrompida: <img src=x>.partial.";
        const left = { leftovers: { count: 1, paths: ["<img src=x>.partial"], missing_original: [] }, issues: [{ level: "info", text }] };
        card = { ...card, ...left };
        api.get_n3ds_maintenance = () => ({ success: true, ...left });
        await start();
        await openCare();
        return ["n3ds-body-2", "n3ds-body-care"].map((id) => [$(id).textContent.split(text).length - 1, $(id).querySelectorAll("img").length]);
        """
    )
    assert r == [[1, 0], [1, 0]]


def test_n3ds_partial_backup_shows_the_whole_error_and_never_suggests_deleting(run):
    r = run(
        N3DS
        + """
        card = { ...card, stage: "backups_ready", next_action: "copy_backups", backups: { count: 3, total_bytes: 1e9 } };
        const erro = "Falha ao ler 1 arquivo. Copiado para ~/Desktop/Backup_3DS: 2 arquivos. Nada foi apagado do cartão.";
        await start();
        const run = async (answer) => {
          api.copy_n3ds_backups = () => answer;
          $("n3ds-backup").click();
          await tick();
          return [$("n3ds-body-4").textContent, $("n3ds-live").textContent];
        };
        return {
          erro,
          parcial: await run({ success: false, error: erro, dest: "~/Desktop/Backup_3DS", sysnand_verified: true, warnings: [] }),
          nada: await run({ success: false, error: erro, sysnand_verified: false }),
          certo: await run({ success: true, message: "3 arquivos.", dest: "~/Desktop/B", sysnand_verified: true }),
        };
        """
    )
    for name in ("parcial", "nada"):
        screen, live = r[name]
        assert r["erro"] in screen and live == r["erro"]
        assert "apague do cartão" not in screen
    assert "Não apague nada do cartão." in r["parcial"][0]
    assert "apague do cartão" in r["certo"][0]


def test_n3ds_escape_closes_only_the_focused_confirmation(run):
    r = run(
        N3DS
        + """
        card.next_action = "console_install";
        api.prepare_n3ds_sd = () => ({ success: false, needs_confirm: true, error: "Substituir?" });
        let escapes = 0;
        doc.addEventListener("keydown", (e) => { if (e.key === "Escape" && !e.defaultPrevented) escapes += 1; });
        await start();
        $("n3ds-step-2").open = true;
        const out = {};
        $("n3ds-prepare").click();
        await tick();
        out.abriu = doc.activeElement.id;
        key("Escape");
        out.cartao = [doc.activeElement.id, !!$("n3ds-ask-text"), escapes];
        $("n3ds-uf2-download").click();
        out.firmware = [doc.activeElement.id];
        key("Escape");
        out.firmware.push(doc.activeElement.id, !!$("n3ds-fw-ask"), escapes);
        key("Escape"); // sem confirmação aberta, continua valendo Voltar
        out.voltar = escapes;
        return out;
        """
    )
    assert r == {
        "abriu": "n3ds-ask-text",
        "cartao": ["n3ds-prepare", False, 0],
        "firmware": ["n3ds-fw-ask", "n3ds-uf2-download", False, 0],
        "voltar": 1,
    }


def test_n3ds_firmware_steps_ignore_repeated_and_late_answers(run):
    r = run(
        N3DS
        + """
        card.next_action = "console_install";
        await start();
        const out = {};
        const vols = defer();
        api.list_rp2_volumes = () => vols.promise;
        $("n3ds-rp2-find").click();
        $("n3ds-rp2-find").click();
        await tick();
        out.buscas = count("list_rp2_volumes");
        vols.resolve({ success: true, volumes: [{ name: "RPI-RP2", mount_path: "/Volumes/RPI-RP2" }] });
        await tick();

        const dialog = defer();
        api.pick_n3ds_uf2_file = () => dialog.promise;
        $("n3ds-uf2-pick").click();
        $("n3ds-uf2-pick").click();
        await tick();
        out.seletores = count("pick_n3ds_uf2_file");
        const first = defer();
        api.check_n3ds_uf2 = (p) => (p === "/a.uf2" ? first.promise : { success: true, known: true, label: "Build B", size: 5000, sha256: "bb" });
        dialog.resolve({ success: true, path: "/a.uf2" });
        await tick();
        api.pick_n3ds_uf2_file = () => ({ success: true, path: "/b.uf2" });
        $("n3ds-uf2-pick").click();
        await tick();
        first.reject(new Error("arquivo A inválido"));
        await tick();
        out.arquivo = ["/b.uf2", "Build B"].every((t) => $("n3ds-body-3").textContent.includes(t));
        out.erroAntigo = $("n3ds-body-3").textContent.includes("arquivo A inválido");

        // A busca que começou antes da gravação não traz de volta o volume já ejetado.
        const lateVols = defer();
        api.list_rp2_volumes = () => lateVols.promise;
        $("n3ds-rp2-find").click();
        await tick();
        api.flash_n3ds_uf2 = () => ({ success: true, message: "Gravado." });
        $("n3ds-flash").click();
        await tick();
        lateVols.resolve({ success: true, volumes: [{ name: "RPI-RP2", mount_path: "/Volumes/RPI-RP2" }] });
        await tick();
        out.volume = $("n3ds-rp2").value;
        out.gravar = $("n3ds-flash").disabled;
        return out;
        """
    )
    assert r == {
        "buscas": 1,
        "seletores": 1,
        "arquivo": True,
        "erroAntigo": False,
        "volume": "",
        "gravar": True,
    }


def test_n3ds_import_stops_when_the_card_changes(run):
    r = run(
        N3DS
        + """
        api.get_n3ds_maintenance = () => ({ success: true });
        await start();
        await openCare();
        const dialog = defer();
        api.pick_n3ds_files = () => dialog.promise;
        $("n3ds-care-import").click();
        $("n3ds-care-import").click();
        await tick();
        const seletores = count("pick_n3ds_files");
        g.selectedDrive = { mount_path: "/Volumes/OUTRO", name: "OUTRO" };
        dialog.resolve({ success: true, paths: ["~/a.cia"] });
        await tick();
        return { seletores, copias: count("import_n3ds_files"), anuncio: $("n3ds-live").textContent };
        """
    )
    assert r["seletores"] == 1 and r["copias"] == 0
    assert r["anuncio"].startswith("O cartão mudou")


def test_n3ds_form_focus_survives_a_missing_field(run):
    r = run(
        N3DS
        + """
        await start({ dspico: false, method: "", confirmed: false });
        $("n3ds-root").querySelectorAll('[name="n3ds-model"]').forEach((e) => e.remove());
        fire($("n3ds-form"), "submit");
        await tick();
        return $("n3ds-body-1").textContent;
        """
    )
    assert "Escolha o modelo do console." in r
