/**
 * Configurações → Downloads: canal (mais recente ou só versões conferidas) e
 * versão de cada componente. Abrir a tela só lê as preferências; a consulta ao
 * GitHub é do Python e começa pelo botão «Verificar versões».
 */
(function () {
  const CHANNELS = ["latest", "verified"];
  // Texto usado quando o app não informa o motivo.
  const REASONS = {
    update: "O app baixa esta versão na próxima instalação.",
    fallback: "A versão mais recente não pôde ser usada. O app continua com a última conferida.",
    pinned: "Versão fixa: o app só troca este item numa atualização do próprio app.",
    error: "Não foi possível conferir este item agora.",
  };
  const BADGES = {
    current: ["Em dia", "text-ok"],
    update: ["Há versão nova", "text-accent-fg"],
    fallback: ["Versão anterior", "text-warn"],
    pinned: ["Fixa", "text-fg-mute"],
    error: ["Sem resposta", "text-danger"],
  };

  let channel = "latest";
  let status = null;
  let error = "";
  let loading = false;
  let saving = false;
  let gen = 0;

  const $ = (id) => document.getElementById(id);
  const esc = (v) => escapeHtml(v == null ? "" : v);
  const host = () => $("downloads-status");

  async function bridge(method) {
    const api = getApi() || (await waitForApi());
    if (!api || typeof api[method] !== "function") throw new Error("Esta versão do app não tem essa função.");
    return api;
  }

  function say(text, bad) {
    const el = $("downloads-live");
    if (!el) return;
    el.textContent = text || "";
    el.className = `text-[12px] ${bad ? "text-danger" : "text-fg-mute"}`;
  }

  function syncRadios() {
    document.querySelectorAll('[name="download-channel"]').forEach((r) => {
      r.checked = r.value === channel;
      // Durante a gravação, setChannel recusa outra escolha; o foco fica no botão de opção.
      r.setAttribute("aria-disabled", String(saving));
    });
  }

  function when(v) {
    if (!v) return "";
    const d = new Date(typeof v === "number" ? v * 1000 : v);
    return Number.isNaN(d.getTime()) ? "" : d.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
  }

  function rowHtml(it, i) {
    const [label, tone] = BADGES[it.state] || BADGES.error;
    const reason = it.reason || REASONS[it.state] || "";
    const latest = it.latest_version || (it.policy === "pinned" ? "não consultada" : "desconhecida");
    return `<li class="py-2"${i ? ' style="border-top:1px solid rgb(var(--c-line) / .6)"' : ""}>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <span class="text-[13px] font-semibold text-fg min-w-0" style="overflow-wrap:anywhere">${esc(it.label || it.key)}</span>
          <span class="text-[12px] font-semibold ${tone}">${label}</span>
        </div>
        <p class="text-[12px] text-fg-soft" style="overflow-wrap:anywhere">Em uso: <strong>${esc(it.active_version || "desconhecida")}</strong> · Mais recente: ${esc(latest)}</p>
        ${reason && it.state !== "current" ? `<p class="text-[12px] text-fg-mute" style="overflow-wrap:anywhere">${esc(reason)}</p>` : ""}
      </li>`;
  }

  function groupHtml(name, items, open) {
    const count = (s) => items.filter((i) => i.state === s).length;
    const attention = count("fallback") + count("error");
    const parts = [items.length === 1 ? "1 item" : `${items.length} itens`];
    if (count("update")) parts.push(`${count("update")} com versão nova`);
    if (attention) parts.push(`${attention} com aviso`);
    if (count("pinned")) parts.push(count("pinned") === 1 ? "1 fixo" : `${count("pinned")} fixos`);
    return `<details class="fold panel"${open && (attention || count("update")) ? " open" : ""}>
        <summary class="fold-head"><span class="fold-title">${esc(name)}</span><span class="fold-sub">${parts.join(" · ")}</span></summary>
        <div class="fold-body"><ul>${items.map(rowHtml).join("")}</ul></div>
      </details>`;
  }

  /** Nenhum item do canal recente respondeu: é a rede, não um componente. */
  function noAnswer(items) {
    const online = items.filter((i) => i.policy === "latest");
    return !!status && status.channel !== "verified" && online.length > 0 && online.every((i) => ["fallback", "error"].includes(i.state));
  }

  function render() {
    const el = host();
    const btn = $("downloads-check");
    if (!el || !btn) return;
    // aria-disabled em vez de disabled: o foco fica no botão durante a consulta.
    const off = loading || saving;
    btn.setAttribute("aria-disabled", String(off));
    btn.classList.toggle("opacity-50", off);
    btn.textContent = loading ? "Verificando…" : "Verificar versões";
    el.setAttribute("aria-busy", String(loading));
    const items = status && Array.isArray(status.items) ? status.items.filter(Boolean) : [];
    let html = "";
    if (error) {
      html = `<div class="note note--warn"><strong>Não foi possível verificar as versões.</strong> ${esc(error)} Os downloads continuam com as versões já conferidas.</div>`;
    } else if (status && !items.length) {
      html = '<div class="note">Nenhum componente para mostrar.</div>';
    }
    const offline = noAnswer(items);
    if (offline) {
      html += '<div class="note note--warn"><strong>Sem resposta do GitHub.</strong> Confira a conexão e tente de novo. Enquanto isso, o app usa as versões já conferidas.</div>';
    }
    const groups = new Map();
    items.forEach((i) => {
      const g = i.group || "Outros";
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g).push(i);
    });
    groups.forEach((list, name) => (html += groupHtml(name, list, !offline)));
    el.innerHTML = html;
  }

  /** `force` consulta o GitHub agora; sem ele, o app responde com o que já sabe. */
  async function check(force) {
    if (loading || saving) return;
    const my = ++gen;
    loading = true;
    error = "";
    say("Verificando as versões…");
    render();
    try {
      const api = await bridge("get_download_status");
      const res = await api.get_download_status(force === true);
      if (my !== gen) return;
      if (!res || !res.success) throw new Error((res && res.error) || "O app não respondeu.");
      status = res;
      const items = (Array.isArray(res.items) ? res.items : []).filter(Boolean);
      const n = items.filter((i) => i.state === "update").length;
      const done = noAnswer(items) ? "Nenhuma versão nova pôde ser consultada." : "Verificação concluída.";
      const at = when(res.checked_at);
      say(`${n ? (n === 1 ? "1 item com versão nova." : `${n} itens com versão nova.`) : done}${at ? ` Última consulta: ${at}.` : ""}`);
    } catch (e) {
      if (my !== gen) return;
      status = null;
      error = (e && e.message) || String(e);
      say("A verificação falhou.", true);
    } finally {
      if (my === gen) {
        loading = false;
        render();
      }
    }
  }

  async function setChannel(value) {
    if (!CHANNELS.includes(value) || value === channel || saving) {
      syncRadios();
      return;
    }
    const before = channel;
    channel = value;
    saving = true;
    gen++; // uma consulta em curso ainda é do canal anterior
    loading = false;
    syncRadios();
    render();
    let ok = false;
    try {
      const api = await bridge("set_prefs");
      const res = await api.set_prefs({ download_channel: value });
      if (!res || !res.success) throw new Error((res && res.error) || "O app não respondeu.");
      ok = true;
      say(value === "latest" ? "Salvo. O app vai baixar a versão mais recente." : "Salvo. O app vai baixar só versões conferidas.");
    } catch (e) {
      channel = before;
      say(`A escolha não foi salva. ${(e && e.message) || e}`, true);
    } finally {
      saving = false;
      syncRadios();
      render();
    }
    if (ok && status) await check(false);
  }

  /** Chamado ao abrir Configurações: lê a preferência local, sem rede. */
  async function mount() {
    const root = $("downloads-panel");
    if (!root) return;
    if (!root.dataset.bound) {
      root.dataset.bound = "1";
      $("downloads-check").addEventListener("click", () => check(true));
      root.addEventListener("change", (ev) => {
        if (ev.target.name === "download-channel") setChannel(ev.target.value);
      });
    }
    render();
    const my = gen;
    try {
      const api = await bridge("get_prefs");
      const res = await api.get_prefs();
      if (my !== gen || saving) return;
      if (!res || !res.success) throw new Error((res && res.error) || "sem resposta");
      channel = res.prefs && res.prefs.download_channel === "verified" ? "verified" : "latest";
      syncRadios();
    } catch (e) {
      if (my === gen) say(`Não foi possível ler a preferência salva. ${(e && e.message) || e}`, true);
    }
  }

  window.R1K = window.R1K || {};
  window.R1K.downloads = { mount, check };
})();
