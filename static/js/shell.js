/**
 * Router da shell — menu de console (Route 1 Studio).
 *
 * O Início é um menu de 9 blocos (4 + 5); cada bloco abre uma tela com Voltar
 * e abas irmãs. Há histórico (hash), setas para mover entre blocos, Enter para
 * abrir, Esc/Backspace para voltar e Alt+1..9 para atalhos diretos.
 * Inclui R1K.cache para leitura compartilhada de inspect_dspico / inspect_sd /
 * inspect_n3ds_sd.
 */
(function () {
  const STORAGE_KEY = "route_1_studio_view_v1";
  const VIEWS = ["home", "guide", "dspico", "dsi", "n3ds", "flashcards", "maintenance", "settings"];
  const DSPICO_SECTIONS = ["cartao", "biblioteca", "launcher", "emunand"];
  const DSI_SECTIONS = ["preparar", "biblioteca"];

  // Compatibilidade com hashes/sessões antigas.
  const LEGACY_ROUTES = {
    softmod: ["dsi", "preparar"],
    card: ["dsi", "biblioteca"],
    others: ["flashcards", null],
    utilidades: ["dspico", "launcher"],
    emunand: ["dspico", "emunand"],
    "emunand:dspico": ["dspico", "emunand"],
    "emunand:hiya": ["dsi", "preparar", "dsi-step-hiya"],
    "dsi:softmod": ["dsi", "preparar"],
    "dsi:twilight": ["dsi", "biblioteca"],
    "dsi:homebrew": ["dsi", "biblioteca", "fold-homebrew"],
    "tools:softmod": ["dsi", "preparar"],
    "tools:twilight": ["dsi", "biblioteca"],
    "tools:homebrew": ["dsi", "biblioteca", "fold-homebrew"],
    "tools:flashcards": ["flashcards", null],
    "tools:card": ["maintenance", null],
    "dspico:games": ["dspico", "biblioteca"],
    "dspico:routedex": ["dspico", "biblioteca"],
    "dspico:extras": ["dspico", "launcher"],
    "dspico:avancado": ["dspico", "emunand"],
  };

  /** Título, texto e ícone de cada tela (alinhado aos 9 blocos do Início). */
  const SCREENS = {
    guide: ["Começar aqui", "Guia passo a passo para iniciantes (DSPico, DSi, 3DS e flashcards)", "i-guide", 2],
    "dspico:cartao": ["DSPico · Cartão", "Estado, pacote oficial LNH, saúde, atualizações e firmware", "i-card", 3],
    "dspico:biblioteca": ["DSPico · Biblioteca", "Jogos, pastas, capas, favoritos, estatísticas, capturas e cheats", "i-games", 1],
    "dspico:launcher": ["DSPico · Launcher", "Configurações, temas, associações, emuladores e apps USB", "i-launcher", 7],
    "dspico:emunand": ["DSPico · EmuNAND", "Arquivos do seu DSi e do seu DS para abrir DSiWare pelo cartucho", "i-emunand", 4],
    "dsi:preparar": ["DSi · Cartão SD", "SD lateral do console: desbloqueio, cópia da memória, Unlaunch e hiyaCFW", "i-handheld", 3],
    "dsi:biblioteca": ["DSi · Biblioteca", "Jogos em /roms/, capas, cheats e apps para o TWiLight Menu++", "i-moon", 4],
    n3ds: ["Nintendo 3DS", "Desbloqueio do 3DS e 2DS com o cartão SD do console", "i-n3ds", 7],
    flashcards: ["Flashcards", "Preparar cartuchos Slot-1 (Galaxy Eagle i / GEi, R4 e clones)", "i-flash", 6],
    maintenance: ["Manutenção", "Diagnóstico, backup, limpeza macOS e formatação FAT32", "i-wrench", 5],
    settings: ["Configurações", "Aparência, downloads, SteamGridDB e sobre o app", "i-gear", 0],
  };

  let current = "home";
  let dspicoSection = "cartao";
  let dsiSection = "preparar";
  let activityOpen = false;
  let lastTile = null;
  let depth = 0;
  let explorerMount = null;

  function $(id) {
    return document.getElementById(id);
  }

  function hardBusy() {
    return typeof isHardBusy === "function" ? isHardBusy() : typeof busy !== "undefined" && busy;
  }

  function currentDriveMount() {
    return (typeof selectedDrive !== "undefined" && selectedDrive && selectedDrive.mount_path) || null;
  }

  /* ------------------------------------------------------------ cache compartilhado (TTL 5s) */

  const CACHE_TTL_MS = 5000;
  const _inspectCache = {
    dspico: Object.create(null),
    sd: Object.create(null),
    n3ds: Object.create(null),
    card: Object.create(null),
  };
  const _inflight = {
    dspico: Object.create(null),
    sd: Object.create(null),
    n3ds: Object.create(null),
    card: Object.create(null),
  };
  // As leituras dividem a trava do Python: uma por vez evita que uma recuse a outra.
  let _readQueue = Promise.resolve();

  async function _cachedInspect(kind, apiMethod, mount, force) {
    if (!mount) return null;
    const now = Date.now();
    if (!force) {
      const hit = _inspectCache[kind][mount];
      if (hit && now - hit.ts < CACHE_TTL_MS && hit.data && hit.data.success) {
        return hit.data;
      }
    }
    // Leitura forçada não aproveita uma já em curso: ela pode ser do cartão anterior.
    if (force && _inflight[kind][mount]) await _inflight[kind][mount];
    if (_inflight[kind][mount]) return _inflight[kind][mount];
    const read = async () => {
      try {
        const api = typeof getApi === "function" ? getApi() || (typeof waitForApi === "function" ? await waitForApi() : null) : null;
        if (!api || typeof api[apiMethod] !== "function") return null;
        let res = await api[apiMethod](mount);
        for (let i = 0; i < 10 && res && !res.success && /andamento/i.test(String(res.error || "")); i++) {
          await new Promise((r) => setTimeout(r, 250));
          res = await api[apiMethod](mount);
        }
        if (res && res.success) {
          _inspectCache[kind][mount] = { ts: Date.now(), data: res };
        }
        return res;
      } catch (_e) {
        return null;
      } finally {
        delete _inflight[kind][mount];
      }
    };
    const p = _readQueue.then(read);
    _readQueue = p;
    _inflight[kind][mount] = p;
    return p;
  }

  function invalidateCache(mount) {
    for (const kind of Object.keys(_inspectCache)) {
      if (mount) delete _inspectCache[kind][mount];
      else _inspectCache[kind] = Object.create(null);
    }
    if (!mount || cardMount === mount) cardStale = true;
  }

  /* ------------------------------------------------------------ cabeçalho */

  function screenKey() {
    if (current === "dspico") return `dspico:${dspicoSection}`;
    if (current === "dsi") return `dsi:${dsiSection}`;
    return current;
  }

  function syncScreen() {
    const key = screenKey();
    const head = $("screen-head");
    const meta = SCREENS[key];
    document.documentElement.setAttribute("data-screen", current);
    if (head) head.classList.toggle("hidden", current === "home" || !meta);
    const where = $("status-where");
    if (where) where.textContent = meta ? meta[0] : "Início";
    if (meta) {
      const [title, sub, icon, hue] = meta;
      if ($("screen-title")) $("screen-title").textContent = title;
      if ($("screen-sub")) $("screen-sub").textContent = sub;
      const ic = $("screen-icon");
      if (ic) {
        ic.setAttribute("data-hue", String(hue));
        const use = ic.querySelector("use");
        if (use) use.setAttribute("href", `#${icon}`);
      }
    }
    document.querySelectorAll(".dock-btn[data-dock]").forEach((btn) => {
      const target = btn.getAttribute("data-dock");
      const on = target === current;
      btn.classList.toggle("dock-btn--active", on);
      if (target === "home" || target === "settings") {
        if (on) btn.setAttribute("aria-current", "page");
        else btn.removeAttribute("aria-current");
      }
    });
  }

  function showPane(view) {
    document.querySelectorAll("[data-view-pane]").forEach((pane) => {
      pane.classList.toggle("hidden", pane.getAttribute("data-view-pane") !== view);
    });
  }

  /* ------------------------------------------------------------ abas internas */

  function openFold(id) {
    const d = $(id);
    if (!d) return;
    d.open = true;
    requestAnimationFrame(() => d.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" }));
  }

  function _syncTabs(prefix, sections, active) {
    for (const key of sections) {
      const pane = $(`${prefix}-pane-${key}`);
      const tab = $(`${prefix}-tab-${key}`);
      const on = key === active;
      if (pane) pane.classList.toggle("hidden", !on);
      if (tab) {
        tab.classList.toggle("adv-tab--active", on);
        tab.setAttribute("aria-selected", on ? "true" : "false");
        tab.tabIndex = on ? 0 : -1;
      }
    }
  }

  function setDsiSection(name, { silent } = {}) {
    if (hardBusy() && !silent) {
      alert("Aguarde a operação em andamento terminar antes de mudar de aba.");
      return;
    }
    let fold = null;
    if (name === "homebrew") {
      name = "biblioteca";
      fold = "fold-homebrew";
    }
    if (!DSI_SECTIONS.includes(name)) name = "preparar";
    dsiSection = name;
    _syncTabs("dsi", DSI_SECTIONS, name);
    if (current === "dsi") {
      mountDsiSection(name);
      syncScreen();
      pushRoute(false);
    }
    if (fold) openFold(fold);
    persist();
  }

  function mountDsiSection(name) {
    const m = currentDriveMount();
    if (name === "preparar") {
      if (window.R1K.dsiTrail) R1K.dsiTrail.render(m);
    } else if (name === "biblioteca") {
      explorerMount = m;
      if (typeof RomExplorer !== "undefined" && RomExplorer.refresh) RomExplorer.refresh();
      const fold = $("fold-homebrew");
      if (fold && !fold.dataset.bound) {
        fold.dataset.bound = "1";
        fold.addEventListener("toggle", () => {
          if (fold.open && typeof loadHomebrewCatalog === "function") loadHomebrewCatalog();
        });
      }
      if (fold && fold.open && typeof loadHomebrewCatalog === "function") loadHomebrewCatalog();
    }
  }

  function onDspicoSection(name) {
    if (!DSPICO_SECTIONS.includes(name)) return;
    dspicoSection = name;
    if (current === "dspico") {
      syncScreen();
      pushRoute(false);
    }
    persist();
  }

  function mount(view) {
    if (view === "home") {
      updateHomeDrive();
      return;
    }
    if (view === "guide") {
      if (typeof Wizard !== "undefined" && Wizard.mount) Wizard.mount("wizard-root");
      return;
    }
    if (view === "dspico") {
      if (typeof Dspico !== "undefined" && Dspico.enter) Dspico.enter();
      return;
    }
    if (view === "dsi") {
      mountDsiSection(dsiSection);
      return;
    }
    if (view === "n3ds") {
      if (window.R1K.n3ds) R1K.n3ds.refresh(currentDriveMount());
      return;
    }
    if (view === "flashcards") {
      if (typeof renderFlashcardsR4 === "function") renderFlashcardsR4(currentDriveMount());
      return;
    }
    if (view === "maintenance") {
      if (typeof renderMaintenanceDiag === "function") renderMaintenanceDiag(currentDriveMount());
      return;
    }
    if (view === "settings") {
      if (typeof loadAboutPage === "function") loadAboutPage();
      if (typeof Theme !== "undefined" && Theme.renderList) Theme.renderList($("settings-theme-host"));
      if (window.R1K.downloads) R1K.downloads.mount();
      loadSteamGridDbPrefs();
    }
  }

  /* ------------------------------------------------------------ cartão */

  function driveUsage() {
    const d = typeof selectedDrive !== "undefined" ? selectedDrive : null;
    if (!d) return null;
    const total = Number(d.total_size_gb);
    const free = Number(d.free_size_gb);
    if (!(total > 0) || !(free >= 0)) return { d, used: null };
    return { d, total, free, used: Math.max(0, Math.min(100, Math.round(((total - free) / total) * 100))) };
  }

  function updateHomeDrive() {
    const info = driveUsage();
    const el = $("home-drive-summary");
    const usage = $("home-drive-usage");
    const homeEl = $("view-home");
    if (homeEl) homeEl.classList.toggle("home--nodrive", !info);
    updateStatusMeter(info);
    refreshCard(false);
    if (!el) return;
    if (!info) {
      el.textContent = "Nenhum microSD escolhido. Conecte o cartão e escolha-o na barra de cima.";
      if (usage) usage.classList.add("hidden");
      return;
    }
    const d = info.d;
    el.textContent = `${d.name || d.mount_path} · ${d.fs_type || "formato desconhecido"}`;
    if (!usage || info.used === null) {
      if (usage) usage.classList.add("hidden");
      return;
    }
    usage.classList.remove("hidden");
    const fill = $("home-usage-fill");
    if (fill) fill.style.width = `${info.used}%`;
    const meter = usage.querySelector('[role="meter"]');
    if (meter) meter.setAttribute("aria-valuenow", String(info.used));
    const text = $("home-usage-text");
    if (text) text.textContent = `${info.free.toFixed(1)} GB livres de ${info.total.toFixed(1)} GB · ${info.used}% usado`;
  }

  /* ------------------------------------------------------------ que cartão é este */

  // Resposta de inspect_card para o cartão em cardKey (caminho + identidade do volume).
  let card = null;
  let cardKey = "";
  let cardMount = null;
  let cardStale = true;
  let cardGen = 0;
  let cardLoading = null;
  const dismissed = new Set(); // «Continuar aqui»: cartão + tela, só nesta sessão

  const UNREADABLE = {
    success: true,
    family: "unknown",
    stage: "unreadable",
    badge: "Cartão não identificado",
    text: "Não foi possível ler o cartão. Atualize a lista para tentar de novo.",
    device: "",
    next: null,
    games: 0,
    warnings: [],
  };

  function driveKey() {
    const d = typeof selectedDrive !== "undefined" ? selectedDrive : null;
    return d && d.mount_path ? `${d.mount_path}|${d.volume_id || ""}` : "";
  }

  /** Lê o cartão quando ele muda ou depois de uma operação; respostas velhas são descartadas. */
  function refreshCard(force) {
    const key = driveKey();
    if (!key) {
      cardGen += 1;
      card = null;
      cardKey = "";
      cardMount = null;
      cardLoading = null;
      paintCard();
      return Promise.resolve(null);
    }
    const changed = key !== cardKey;
    if (!changed && !force && !cardStale) {
      if (cardLoading) return cardLoading;
      paintCard();
      return Promise.resolve(card);
    }
    const mine = ++cardGen;
    const m = currentDriveMount();
    if (changed) card = null;
    cardKey = key;
    cardMount = m;
    cardStale = false;
    paintCard();
    cardLoading = _cachedInspect("card", "inspect_card", m, true).then((res) => {
      if (mine !== cardGen) return cardLoading || card;
      cardLoading = null;
      card = res && res.success ? res : UNREADABLE;
      paintCard();
      return card;
    });
    return cardLoading;
  }

  const SCREEN_CARDS = {
    dspico: { families: ["dspico", "rp2"], device: "o microSD do DSPico" },
    dsi: { families: ["dsi"], device: "o SD lateral do DSi" },
    n3ds: { families: ["n3ds", "rp2"], device: "o SD do console 3DS" },
    flashcards: { families: ["gei", "r4"], device: "o microSD de um flashcard GEi ou R4" },
  };

  function paintContextBanner() {
    const box = $("card-context-banner");
    if (!box) return;
    const screen = SCREEN_CARDS[current];
    // A biblioteca /roms/ também serve ao TWiLight Menu++ de um 3DS.
    const shared = current === "dsi" && dsiSection === "biblioteca" && card && card.family === "n3ds";
    const seen = `${cardKey}|${current}`;
    const show =
      !!screen &&
      !!card &&
      !!card.device &&
      !screen.families.includes(card.family) &&
      !shared &&
      !dismissed.has(seen);
    box.classList.toggle("hidden", !show);
    if (!show) return;
    $("card-context-text").textContent = `Este cartão parece ser ${card.device}. A tela atual prepara ${screen.device}.`;
    const goBtn = $("card-context-go");
    goBtn.classList.toggle("hidden", !card.next);
    if (card.next) {
      goBtn.textContent = card.next.label;
      goBtn.onclick = () => goNextStep(card.next);
    }
    $("card-context-stay").onclick = () => {
      dismissed.add(seen);
      paintContextBanner();
    };
  }

  function goNextStep(next) {
    go(next.view, next.section, { fold: next.fold });
  }

  /** Selo, Início, aviso de cartão trocado e botões que dependem do aparelho. */
  function paintCard() {
    const badge = $("drive-role-badge");
    const has = !!driveKey();
    if (badge) {
      badge.textContent = driveRoleLabel();
      badge.className = `chip ${has ? "chip--ok" : "chip--idle"}`;
      badge.title = card && card.evidence && card.evidence.length ? `Encontrado no cartão: ${card.evidence.join(", ")}` : "";
    }
    const eject = $("btn-eject");
    if (eject) eject.classList.toggle("hidden", !has);
    paintContextBanner();
    paintNextStep();
    const is3ds = !!card && card.family === "n3ds";
    const organize = $("btn-organize-roms");
    if (organize && !hardBusy()) organize.disabled = is3ds;
    const note = $("organize-n3ds-note");
    if (note) note.classList.toggle("hidden", !is3ds);
  }

  function setBadge(target, text) {
    const tile = document.querySelector(`.tile[data-go="${target}"]`);
    if (!tile) return;
    let b = tile.querySelector(".tile-badge");
    if (!text) {
      if (b) b.remove();
      return;
    }
    if (!b) {
      b = document.createElement("span");
      b.className = "tile-badge";
      tile.appendChild(b);
    }
    b.textContent = text;
  }

  function paintNextStep() {
    const box = $("home-next");
    const textEl = $("home-next-text");
    const btn = $("home-next-btn");
    if (!box || !textEl || !btn) return;
    box.classList.toggle("hidden", !card);
    const family = card ? card.family : "";
    setBadge("dspico:cartao", family === "blank" || (family === "dspico" && card.stage === "partial") ? "Preparar" : "");
    setBadge("dspico:biblioteca", family === "dspico" && card.stage === "ready" ? String(card.games) : "");
    setBadge("dsi:preparar", family === "dsi" && card.next && card.next.section === "preparar" ? "Continuar" : "");
    setBadge("dsi:biblioteca", family === "dsi" && card.games ? String(card.games) : "");
    if (!card) return;
    textEl.textContent = [card.text, ...(card.warnings || [])].join(" ");
    btn.textContent = card.next ? card.next.label : "Ler de novo";
    btn.onclick = card.next ? () => goNextStep(card.next) : () => refreshCard(true);
  }

  function updateStatusMeter(info) {
    const meter = $("status-meter");
    const fill = $("status-meter-fill");
    if (!meter || !fill) return;
    if (!info || info.used === null) {
      fill.style.width = "0%";
      meter.classList.add("status-meter--empty");
      meter.setAttribute("aria-label", "Espaço usado no cartão: sem cartão");
      meter.title = "Sem cartão escolhido";
      return;
    }
    meter.classList.remove("status-meter--empty");
    meter.classList.toggle("status-meter--full", info.used >= 90);
    fill.style.width = `${info.used}%`;
    const label = `${info.free.toFixed(1)} GB livres (${info.used}% usado)`;
    meter.setAttribute("aria-label", `Espaço usado no cartão: ${label}`);
    meter.title = label;
  }

  function driveRoleLabel() {
    if (!driveKey()) return "Sem cartão";
    return card ? card.badge : "Lendo o cartão…";
  }

  function refreshRoleBadge() {
    updateHomeDrive();
    const m = currentDriveMount();
    if (current === "dsi" && dsiSection === "biblioteca" && m !== explorerMount && typeof RomExplorer !== "undefined" && RomExplorer.refresh) {
      explorerMount = m;
      RomExplorer.refresh();
    }
    if (current === "dsi" && dsiSection === "preparar") mountDsiSection("preparar");
    if (current === "n3ds") mount("n3ds");
    if (current === "flashcards") mount("flashcards");
    if (current === "maintenance") mount("maintenance");
  }

  /* ------------------------------------------------------------ rotas */

  function persist() {
    try {
      sessionStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ view: current, dspico: dspicoSection, dsi: dsiSection })
      );
    } catch (_e) {
      /* ignore */
    }
  }

  function routeHash() {
    if (current === "dspico") return `#dspico/${dspicoSection}`;
    if (current === "dsi") return `#dsi/${dsiSection}`;
    return `#${current}`;
  }

  function pushRoute(push) {
    const hash = routeHash();
    if (location.hash === hash) return;
    try {
      const sec =
        current === "dspico" ? dspicoSection : current === "dsi" ? dsiSection : null;
      const state = { r1k: true, view: current, sec };
      if (push) history.pushState(state, "", hash);
      else history.replaceState(state, "", hash);
    } catch (_e) {
      /* file:// sem histórico: ignorar */
    }
  }

  function _resolveLegacy(view, section) {
    const fullKey = section ? `${view}:${section}` : view;
    if (LEGACY_ROUTES[fullKey]) return LEGACY_ROUTES[fullKey];
    if (LEGACY_ROUTES[view]) return LEGACY_ROUTES[view];
    return null;
  }

  function navigate(view, { silent, fromHistory } = {}) {
    if (hardBusy() && !silent) {
      alert("Aguarde a operação em andamento terminar antes de mudar de tela.");
      if (fromHistory) pushRoute(true);
      return;
    }
    const leg = _resolveLegacy(view, null);
    if (leg) {
      go(leg[0], leg[1], { silent, fold: leg[2] });
      return;
    }
    if (!VIEWS.includes(view)) view = "home";
    const changed = view !== current;
    if (current === "dspico" && view !== "dspico" && typeof Dspico !== "undefined" && Dspico.leave) {
      Dspico.leave();
    }
    current = view;
    persist();
    showPane(view);
    mount(view);
    refreshRoleBadge();
    syncScreen();
    if (fromHistory) {
      depth = view === "home" ? 0 : Math.max(depth, 1);
    } else if (view === "home") {
      depth = 0;
      pushRoute(false);
    } else if (changed && depth === 0) {
      depth = 1;
      pushRoute(true);
    } else {
      pushRoute(false);
    }
    const content = $("app-content");
    if (content && changed) content.scrollTop = 0;
    if (changed) focusAfterNavigate(view);
  }

  function focusAfterNavigate(view) {
    requestAnimationFrame(() => {
      if (view === "home") {
        const t = lastTile && document.contains(lastTile) ? lastTile : document.querySelector(".tile");
        if (t && document.activeElement && document.activeElement !== document.body) t.focus({ preventScroll: true });
        return;
      }
      const back = document.querySelector(".screen-back");
      if (back && document.activeElement && document.activeElement.closest && document.activeElement.closest(".home-menu, .dock-bar")) {
        back.focus({ preventScroll: true });
      }
    });
  }

  /** Atalho: vista + aba (+ fold opcional). */
  function go(view, section, opts) {
    let fold = opts && opts.fold ? opts.fold : null;
    const leg = _resolveLegacy(view, section);
    if (leg) {
      view = leg[0];
      section = leg[1];
      if (!fold && leg[2]) fold = leg[2];
    }
    if (view === "dspico" && section) {
      if (DSPICO_SECTIONS.includes(section)) dspicoSection = section;
      if (typeof Dspico !== "undefined" && Dspico.selectSection) Dspico.selectSection(dspicoSection);
    }
    if (view === "dsi" && section) {
      dsiSection = DSI_SECTIONS.includes(section) ? section : dsiSection;
      setDsiSection(dsiSection, { silent: true });
    }
    navigate(view, opts);
    if (fold) setTimeout(() => openFold(fold), 0);
  }

  function back() {
    if (current === "home") return;
    if (hardBusy()) {
      alert("Aguarde a operação em andamento terminar antes de voltar.");
      return;
    }
    if (depth > 0) {
      try {
        history.back();
        return;
      } catch (_e) {
        /* sem histórico */
      }
    }
    navigate("home");
  }

  function onPopState() {
    const raw = (location.hash || "#home").slice(1).split("/");
    let view = raw[0] || "home";
    let sec = raw[1] || null;
    const leg = _resolveLegacy(view, sec);
    if (leg) {
      view = leg[0];
      sec = leg[1];
      if (leg[2]) setTimeout(() => openFold(leg[2]), 0);
    }
    if (!VIEWS.includes(view)) view = "home";
    if (view === "dspico" && sec && DSPICO_SECTIONS.includes(sec)) {
      dspicoSection = sec;
      if (typeof Dspico !== "undefined" && Dspico.selectSection) Dspico.selectSection(sec);
    }
    if (view === "dsi" && sec && DSI_SECTIONS.includes(sec)) setDsiSection(sec, { silent: true });
    navigate(view, { fromHistory: true });
  }

  /* ------------------------------------------------------------ menu */

  function setCaption(tile) {
    if (!tile) return;
    lastTile = tile;
    document.querySelectorAll(".tile--current").forEach((t) => t !== tile && t.classList.remove("tile--current"));
    tile.classList.add("tile--current");
    const label = tile.querySelector(".tile-label");
    const desc = tile.querySelector(".tile-desc");
    if ($("home-caption-title")) $("home-caption-title").textContent = label ? label.textContent : "";
    if ($("home-caption-text")) $("home-caption-text").textContent = desc ? desc.textContent : "";
    const cap = $("home-caption");
    if (cap) cap.setAttribute("data-hue", tile.getAttribute("data-hue") || "0");
    const row = [tile.closest(".home-tiles"), tile.closest(".home-menu")].find(
      (el) => el && el.scrollWidth > el.clientWidth + 2 && getComputedStyle(el).display !== "contents"
    );
    if (row) {
      const r = tile.getBoundingClientRect();
      const rr = row.getBoundingClientRect();
      if (r.left < rr.left + 24 || r.right > rr.right - 24) {
        const target = row.scrollLeft + (r.left - rr.left) - row.clientWidth / 2 + r.width / 2;
        row.scrollTo({ left: target, behavior: reducedMotion() ? "auto" : "smooth" });
      }
    }
  }

  function reducedMotion() {
    return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function openTile(tile) {
    const target = tile.getAttribute("data-go") || "";
    lastTile = tile;
    const [view, sec] = target.split(":");
    if (sec) go(view, sec);
    else navigate(view);
  }

  function bindScrub() {
    const menu = document.querySelector(".home-menu");
    const track = $("scrub-track");
    const thumb = $("scrub-thumb");
    if (!menu || !track || !thumb) return;
    const sync = () => {
      const max = menu.scrollWidth - menu.clientWidth;
      const ratio = menu.scrollWidth > 0 ? menu.clientWidth / menu.scrollWidth : 1;
      const w = Math.max(12, Math.min(100, ratio * 100));
      thumb.style.width = `${w}%`;
      thumb.style.left = max > 0 ? `${(menu.scrollLeft / max) * (100 - w)}%` : "0%";
    };
    menu.addEventListener("scroll", sync, { passive: true });
    window.addEventListener("resize", sync);
    track.addEventListener("click", (ev) => {
      const r = track.getBoundingClientRect();
      const f = Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width));
      menu.scrollTo({ left: f * (menu.scrollWidth - menu.clientWidth), behavior: reducedMotion() ? "auto" : "smooth" });
    });
    document.querySelectorAll("[data-scrub]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const step = Number(btn.getAttribute("data-scrub")) * menu.clientWidth * 0.6;
        menu.scrollBy({ left: step, behavior: reducedMotion() ? "auto" : "smooth" });
      })
    );
    sync();
    document.addEventListener("r1k-theme", sync);
    setTimeout(sync, 300);
  }

  function bindMenu() {
    document.querySelectorAll(".tile").forEach((tile) => {
      tile.addEventListener("click", () => openTile(tile));
      tile.addEventListener("focus", () => setCaption(tile));
      tile.addEventListener("mouseenter", () => setCaption(tile));
    });
    const first = document.querySelector(".tile");
    if (first) setCaption(first);
  }

  function spatialMove(ev) {
    if (current !== "home") return false;
    const from = ev.target;
    if (!from || !from.closest || !from.closest(".home-menu, .dock-bar")) return false;
    const dirs = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    const d = dirs[ev.key];
    if (!d) return false;
    const items = Array.from(document.querySelectorAll(".home-menu .tile, .dock-bar .dock-btn")).filter(
      (el) => el.offsetParent !== null
    );
    const a = from.getBoundingClientRect();
    const ax = a.left + a.width / 2;
    const ay = a.top + a.height / 2;
    let best = null;
    let bestScore = Infinity;
    for (const el of items) {
      if (el === from) continue;
      const b = el.getBoundingClientRect();
      const dx = b.left + b.width / 2 - ax;
      const dy = b.top + b.height / 2 - ay;
      const along = dx * d[0] + dy * d[1];
      if (along <= 4) continue;
      const across = Math.abs(dx * d[1]) + Math.abs(dy * d[0]);
      // Direita/esquerda ficam na mesma fileira: no fim dela, não saltam para a barra de ícones.
      if (d[0] && across > along) continue;
      const score = along + across * 2.2;
      if (score < bestScore) {
        bestScore = score;
        best = el;
      }
    }
    if (!best) return false;
    ev.preventDefault();
    best.focus();
    return true;
  }

  /* ------------------------------------------------------------ atividade */

  function toggleActivity(force) {
    activityOpen = typeof force === "boolean" ? force : !activityOpen;
    const drawer = $("activity-drawer");
    if (drawer) {
      drawer.classList.toggle("activity-drawer--open", activityOpen);
      drawer.setAttribute("aria-hidden", activityOpen ? "false" : "true");
    }
    const btn = $("btn-activity-toggle");
    if (btn) {
      btn.setAttribute("aria-expanded", activityOpen ? "true" : "false");
      btn.classList.toggle("dock-btn--active", activityOpen);
    }
  }

  /* ------------------------------------------------------------ teclado */

  function onTabKeys(ev) {
    const list = ev.target.closest && ev.target.closest('[role="tablist"]');
    if (!list || !ev.target.matches('[role="tab"]')) return;
    const tabs = Array.from(list.querySelectorAll('[role="tab"]')).filter((t) => !t.hidden);
    const i = tabs.indexOf(ev.target);
    let next = -1;
    if (ev.key === "ArrowRight") next = (i + 1) % tabs.length;
    else if (ev.key === "ArrowLeft") next = (i - 1 + tabs.length) % tabs.length;
    else if (ev.key === "Home") next = 0;
    else if (ev.key === "End") next = tabs.length - 1;
    if (next < 0) return;
    ev.preventDefault();
    tabs[next].focus();
    tabs[next].click();
  }

  function typingTarget(el) {
    if (!el) return false;
    const tag = (el.tagName || "").toLowerCase();
    return tag === "input" || tag === "textarea" || tag === "select" || el.isContentEditable;
  }

  function anyOverlayOpen() {
    return !!document.querySelector(".pdx-overlay");
  }

  function onGlobalKeys(ev) {
    if (ev.altKey && !ev.ctrlKey && !ev.metaKey && /^[1-9]$/.test(ev.key) && !anyOverlayOpen()) {
      ev.preventDefault();
      const n = Number(ev.key);
      if (n === 1) navigate("home");
      else if (n === 2) navigate("guide");
      else if (n === 3) go("dspico", "cartao");
      else if (n === 4) go("dsi", "preparar");
      else if (n === 5) go("dsi", "biblioteca");
      else if (n === 6) navigate("flashcards");
      else if (n === 7) navigate("maintenance");
      else if (n === 8) navigate("settings");
      else if (n === 9) navigate("n3ds");
      return;
    }
    if (ev.defaultPrevented) return;
    if (spatialMove(ev)) return;
    if (ev.key === "Escape") {
      if (activityOpen) {
        toggleActivity(false);
        const b = $("btn-activity-toggle");
        if (b) b.focus();
        return;
      }
      if (anyOverlayOpen()) return;
      if (current !== "home" && !typingTarget(ev.target)) {
        ev.preventDefault();
        back();
      }
      return;
    }
    if (ev.key === "Backspace" && current !== "home" && !typingTarget(ev.target) && !anyOverlayOpen()) {
      ev.preventDefault();
      back();
    }
  }

  /* ------------------------------------------------------------ relógio */

  const WEEK = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
  let clockTimer = null;

  function tickClock() {
    const now = new Date();
    const hh = String(now.getHours()).padStart(2, "0");
    const mm = String(now.getMinutes()).padStart(2, "0");
    const date = `${WEEK[now.getDay()]} ${String(now.getDate()).padStart(2, "0")}/${String(now.getMonth() + 1).padStart(2, "0")}`;
    document.querySelectorAll('[data-clock="time"]').forEach((el) => (el.textContent = `${hh}:${mm}`));
    document.querySelectorAll('[data-clock="date"]').forEach((el) => (el.textContent = date));
    clearTimeout(clockTimer);
    clockTimer = setTimeout(tickClock, 60000 - (now.getSeconds() * 1000 + now.getMilliseconds()) + 50);
  }

  /* ------------------------------------------------------------ SteamGridDB */

  function setSgdbStatus(text, ok) {
    const el = $("sgdb-api-status");
    if (!el) return;
    el.textContent = text || "";
    el.className = "text-[12px] " + (ok ? "text-ok" : "text-fg-mute");
  }

  async function loadSteamGridDbPrefs() {
    const input = $("sgdb-api-key");
    const saveBtn = $("sgdb-api-save");
    const clearBtn = $("sgdb-api-clear");
    if (!input || !saveBtn || !clearBtn) return;

    if (!input.dataset.bound) {
      input.dataset.bound = "1";
      saveBtn.addEventListener("click", async () => {
        const api = typeof getApi === "function" ? getApi() : null;
        if (!api || typeof api.set_prefs !== "function") {
          setSgdbStatus("API indisponível.", false);
          return;
        }
        const raw = String(input.value || "").trim();
        if (!raw) {
          setSgdbStatus("Cole uma chave ou use «Remover chave».", false);
          return;
        }
        try {
          const res = await api.set_prefs({ steamgriddb_api_key: raw });
          if (res && res.success) {
            input.value = "";
            input.placeholder = "Chave salva — cole outra para substituir";
            setSgdbStatus("Chave SteamGridDB salva. Capas/ícones a usam como fonte principal.", true);
          } else {
            setSgdbStatus((res && res.error) || "Não foi possível salvar a chave.", false);
          }
        } catch (_e) {
          setSgdbStatus("Falha ao salvar a chave.", false);
        }
      });
      clearBtn.addEventListener("click", async () => {
        const api = typeof getApi === "function" ? getApi() : null;
        if (!api || typeof api.set_prefs !== "function") {
          setSgdbStatus("API indisponível.", false);
          return;
        }
        try {
          const res = await api.set_prefs({ steamgriddb_api_key: "" });
          if (res && res.success) {
            input.value = "";
            input.placeholder = "Cole a chave aqui";
            setSgdbStatus("Chave removida. Fallback: GameTDB + Libretro.", true);
          } else {
            setSgdbStatus((res && res.error) || "Não foi possível remover a chave.", false);
          }
        } catch (_e) {
          setSgdbStatus("Falha ao remover a chave.", false);
        }
      });
    }

    const api = typeof getApi === "function" ? getApi() : null;
    if (!api || typeof api.get_prefs !== "function") {
      setSgdbStatus("API indisponível.", false);
      return;
    }
    try {
      const res = await api.get_prefs();
      const configured = res && res.success && res.prefs && res.prefs.steamgriddb_configured === true;
      if (configured) {
        input.placeholder = "Chave salva. Cole outra para substituir";
        setSgdbStatus("SteamGridDB ativo (fonte principal de capas e ícones).", true);
      } else {
        input.placeholder = "Cole a chave aqui";
        setSgdbStatus("Sem chave salva. As capas usam GameTDB (NDS) e Libretro.", false);
      }
    } catch (_e) {
      setSgdbStatus("Não foi possível ler as preferências.", false);
    }
  }

  /* ------------------------------------------------------------ arranque */

  function init() {
    let initial = "home";
    let fold = null;
    /** Aceita uma rota atual ou antiga; false se não for nenhuma das duas. */
    const start = (view, section) => {
      const leg = _resolveLegacy(view, section);
      if (leg) {
        view = leg[0];
        section = leg[1];
      }
      if (!VIEWS.includes(view)) return false;
      initial = view;
      fold = (leg && leg[2]) || null;
      if (view === "dspico" && DSPICO_SECTIONS.includes(section)) dspicoSection = section;
      if (view === "dsi" && DSI_SECTIONS.includes(section)) dsiSection = section;
      return true;
    };
    try {
      const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || "null");
      if (saved) {
        if (DSPICO_SECTIONS.includes(saved.dspico)) dspicoSection = saved.dspico;
        if (DSI_SECTIONS.includes(saved.dsi)) dsiSection = saved.dsi;
        start(saved.view, saved[saved.view] || null);
      }
    } catch (_e) {
      /* ignore */
    }
    const fromHash = (location.hash || "").slice(1).split("/");
    if (fromHash[0]) start(fromHash[0], fromHash[1] || null);
    bindMenu();
    bindScrub();
    setDsiSection(dsiSection, { silent: true });
    if (typeof Dspico !== "undefined" && Dspico.selectSection) Dspico.selectSection(dspicoSection);
    if (initial !== "home") {
      try {
        history.replaceState({ r1k: true, view: "home" }, "", "#home");
      } catch (_e) {
        /* ignore */
      }
      current = "home";
      showPane("home");
      navigate(initial, { silent: true });
      if (fold) setTimeout(() => openFold(fold), 0);
    } else {
      current = "__boot__";
      navigate("home", { silent: true, fromHistory: true });
      pushRoute(false);
    }
    tickClock();

    document.addEventListener("keydown", onTabKeys);
    document.addEventListener("keydown", onGlobalKeys);
    window.addEventListener("popstate", onPopState);

    if (window.R1K.events) {
      R1K.events.on("busy", (p) => {
        const badge = $("activity-badge");
        if (badge) badge.classList.toggle("hidden", !(p && p.busy));
        if (p && p.busy) toggleActivity(true);
        if (p && !p.busy) {
          invalidateCache(currentDriveMount());
          setTimeout(() => refreshCard(false), 250);
        }
      });
    }
  }

  window.R1K = window.R1K || {};
  window.R1K.cache = {
    getDspico: (m, force) => _cachedInspect("dspico", "inspect_dspico", m, force),
    getSd: (m, force) => _cachedInspect("sd", "inspect_sd", m, force),
    getN3ds: (m, force) => _cachedInspect("n3ds", "inspect_n3ds_sd", m, force),
    invalidate: invalidateCache,
  };
  window.R1K.shell = {
    navigate,
    go,
    back,
    setDsiSection,
    onDspicoSection,
    openFold,
    toggleActivity,
    init,
    current: () => current,
    driveRoleLabel,
    cardState: () => refreshCard(false),
    card: () => card,
    refreshRoleBadge,
    updateHomeDrive,
  };

  document.addEventListener("DOMContentLoaded", () => {
    setTimeout(init, 0);
  });
})();
