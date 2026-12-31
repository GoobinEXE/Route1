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
  const VIEWS = ["home", "guide", "dspico", "emunand", "dsi", "n3ds", "flashcards", "maintenance", "settings"];
  const DSPICO_SECTIONS = ["cartao", "biblioteca", "launcher"];
  const EMUNAND_SECTIONS = ["dspico", "hiya"];
  const DSI_SECTIONS = ["softmod", "twilight"];

  // Compatibilidade com hashes/sessões antigas.
  const LEGACY_ROUTES = {
    softmod: ["dsi", "softmod"],
    card: ["dsi", "twilight"],
    others: ["flashcards", null],
    utilidades: ["dspico", "launcher"],
    "tools:softmod": ["dsi", "softmod"],
    "tools:twilight": ["dsi", "twilight"],
    "tools:homebrew": ["dsi", "twilight", "fold-homebrew"],
    "tools:flashcards": ["flashcards", null],
    "tools:card": ["maintenance", null],
    "dspico:games": ["dspico", "biblioteca"],
    "dspico:routedex": ["dspico", "biblioteca"],
    "dspico:extras": ["dspico", "launcher"],
    "dspico:avancado": ["emunand", "dspico"],
  };

  /** Título, texto e ícone de cada tela (alinhado aos 9 blocos do Início). */
  const SCREENS = {
    guide: ["Começar aqui", "Guia passo a passo para iniciantes (DSPico, DSi, 3DS, Emunand e Flashcards)", "i-guide", 2],
    "dspico:cartao": ["DSPico · Cartão", "Estado, pacote oficial LNH, saúde, atualizações e firmware", "i-card", 3],
    "dspico:biblioteca": ["DSPico · Biblioteca", "Jogos, pastas, capas, favoritos, estatísticas, capturas e cheats", "i-games", 1],
    "dspico:launcher": ["DSPico · Launcher", "Configurações, temas, associações, emuladores e apps USB", "i-launcher", 7],
    "emunand:dspico": ["Emunand & SDNAND", "EmuNAND/DSiWare do DSPico e hiyaCFW (SDNAND) do DSi", "i-emunand", 4],
    "emunand:hiya": ["Emunand & SDNAND", "EmuNAND/DSiWare do DSPico e hiyaCFW (SDNAND) do DSi", "i-emunand", 4],
    "dsi:softmod": ["DSi & TWiLight", "Softmod no SD lateral, biblioteca /roms/ e apps homebrew", "i-handheld", 3],
    "dsi:twilight": ["DSi & TWiLight", "Softmod no SD lateral, biblioteca /roms/ e apps homebrew", "i-moon", 7],
    n3ds: ["Nintendo 3DS", "Desbloqueio do 3DS e 2DS com o cartão SD do console", "i-n3ds", 7],
    flashcards: ["Flashcards", "Preparar cartuchos Slot-1 (Galaxy Eagle i / GEi, R4 e clones)", "i-flash", 6],
    maintenance: ["Manutenção", "Diagnóstico, backup, limpeza macOS e formatação FAT32", "i-wrench", 5],
    settings: ["Configurações", "Aparência, downloads, SteamGridDB e sobre o app", "i-gear", 0],
  };

  let current = "home";
  let dspicoSection = "cartao";
  let emunandSection = "dspico";
  let dsiSection = "softmod";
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
  };
  const _inflight = {
    dspico: Object.create(null),
    sd: Object.create(null),
    n3ds: Object.create(null),
  };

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
    const p = (async () => {
      try {
        const api = typeof getApi === "function" ? getApi() || (typeof waitForApi === "function" ? await waitForApi() : null) : null;
        if (!api || typeof api[apiMethod] !== "function") return null;
        let res = await api[apiMethod](mount);
        for (let i = 0; i < 3 && res && !res.success && /andamento/i.test(String(res.error || "")); i++) {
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
    })();
    _inflight[kind][mount] = p;
    return p;
  }

  function invalidateCache(mount) {
    if (!mount) {
      _inspectCache.dspico = Object.create(null);
      _inspectCache.sd = Object.create(null);
      _inspectCache.n3ds = Object.create(null);
      nextFor = null;
      nextData = null;
      return;
    }
    delete _inspectCache.dspico[mount];
    delete _inspectCache.sd[mount];
    delete _inspectCache.n3ds[mount];
    if (nextFor === mount) {
      nextFor = null;
      nextData = null;
    }
  }

  /* ------------------------------------------------------------ cabeçalho */

  function screenKey() {
    if (current === "dspico") return `dspico:${dspicoSection}`;
    if (current === "emunand") return `emunand:${emunandSection}`;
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

  function setEmunandSection(name, { silent } = {}) {
    if (hardBusy() && !silent) {
      alert("Aguarde a operação em andamento terminar antes de mudar de aba.");
      return;
    }
    if (!EMUNAND_SECTIONS.includes(name)) name = "dspico";
    emunandSection = name;
    _syncTabs("emunand", EMUNAND_SECTIONS, name);
    if (current === "emunand") {
      mountEmunandSection(name);
      syncScreen();
      pushRoute(false);
    }
    persist();
  }

  function mountEmunandSection(name) {
    const m = currentDriveMount();
    if (name === "dspico") {
      const host = $("emunand-section-dspico");
      if (host && typeof Dspico !== "undefined" && Dspico.renderEmunandInto) {
        Dspico.renderEmunandInto(host, m);
      }
    } else if (name === "hiya") {
      if (typeof renderEmunandHiya === "function") renderEmunandHiya(m);
    }
  }

  function setDsiSection(name, { silent } = {}) {
    if (hardBusy() && !silent) {
      alert("Aguarde a operação em andamento terminar antes de mudar de aba.");
      return;
    }
    let fold = null;
    if (name === "homebrew") {
      name = "twilight";
      fold = "fold-homebrew";
    }
    if (!DSI_SECTIONS.includes(name)) name = "softmod";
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
    if (name === "softmod") {
      if (typeof renderDsiSoftmodStatus === "function") renderDsiSoftmodStatus(m);
    } else if (name === "twilight") {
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
    if (view === "emunand") {
      mountEmunandSection(emunandSection);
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
    if (current === "home") refreshNextStep(false);
    if (!el) return;
    if (!info) {
      el.textContent = "Nenhum microSD escolhido. Conecte o cartão e escolha-o na barra de cima.";
      if (usage) usage.classList.add("hidden");
      return;
    }
    const d = info.d;
    el.textContent = `${driveRoleLabel()} · ${d.name || d.mount_path} · ${d.fs_type || "formato desconhecido"}`;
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

  /* ------------------------------------------------------------ próximo passo */

  let nextFor = null;
  let nextData = null;
  let nextLoading = false;

  async function refreshNextStep(force) {
    const box = $("home-next");
    if (!box) return;
    const d = typeof selectedDrive !== "undefined" ? selectedDrive : null;
    if (!d || !d.mount_path) {
      box.classList.add("hidden");
      nextFor = null;
      nextData = null;
      setBadge("dspico:cartao", "");
      setBadge("dspico:biblioteca", "");
      return;
    }
    if (!force && nextFor === d.mount_path && nextData) {
      paintNextStep(nextData);
      return;
    }
    if (nextLoading) return;
    nextLoading = true;
    let dspico = null;
    let sd = null;
    let n3ds = null;
    try {
      dspico = await _cachedInspect("dspico", "inspect_dspico", d.mount_path, force);
      if (!(dspico && dspico.success && dspico.markers_ok)) {
        sd = await _cachedInspect("sd", "inspect_sd", d.mount_path, force);
        // Cartão de 3DS pode ter TWiLight Menu++ (3DS): chamar inspect_n3ds_sd quando has_n3ds
        // ou quando não há outro sistema de DSi/flashcard no cartão.
        if (
          sd &&
          sd.success &&
          (sd.has_n3ds || !(sd.has_hiya || sd.r4_markers || sd.gei_markers || sd.has_akmenu_next))
        ) {
          n3ds = await _cachedInspect("n3ds", "inspect_n3ds_sd", d.mount_path, force);
        }
      }
    } catch (_e) {
      /* fallback */
    }
    nextLoading = false;
    nextFor = d.mount_path;
    nextData = { dspico: dspico && dspico.success ? dspico : null, sd: sd && sd.success ? sd : null, n3ds: n3ds && n3ds.success ? n3ds : null };
    const badge = $("drive-role-badge");
    if (badge) badge.textContent = driveRoleLabel();
    updateHomeDrive();
    paintNextStep(nextData);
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

  function paintNextStep(bundle) {
    const box = $("home-next");
    const textEl = $("home-next-text");
    const btn = $("home-next-btn");
    if (!box || !textEl || !btn) return;
    const data = bundle && bundle.dspico;
    const sd = bundle && bundle.sd;
    const n3ds = bundle && bundle.n3ds;
    const is3ds = !!(n3ds && (n3ds.has_nintendo_3ds || n3ds.has_luma_folder || n3ds.boot_firm));
    const role = driveRoleLabel();
    const ready = !!(data && data.markers_ok);
    const games = ready ? Number(data.games_count || 0) : 0;

    let text;
    let label;
    let act;

    if (role === "RPI-RP2") {
      text = "O cartucho está no modo de gravação do firmware (BOOTSEL).";
      label = "Gravar firmware";
      act = () => go("dspico", "cartao", { fold: "fold-firmware" });
    } else if (ready && games === 0) {
      text = "Cartão DSPico pronto. Agora adicione os seus jogos.";
      label = "Adicionar jogos";
      act = () => go("dspico", "biblioteca");
    } else if (ready) {
      text = `Cartão DSPico pronto, com ${games} ${games === 1 ? "jogo" : "jogos"} em Games/.`;
      label = "Abrir biblioteca";
      act = () => go("dspico", "biblioteca");
    } else if (role === "Galaxy Eagle i (GEi)" || (sd && (sd.gei_markers || sd.has_akmenu_next))) {
      text = sd && sd.has_akmenu_next
        ? "Cartão identificado como Galaxy Eagle i (GEi) com AKMenu-Next."
        : "Cartão identificado como microSD de flashcard Galaxy Eagle i (GEi).";
      label = "Abrir Flashcards";
      act = () => navigate("flashcards");
    } else if (role === "R4" || (sd && sd.r4_markers)) {
      text = "Cartão identificado como microSD de flashcard R4.";
      label = "Abrir Flashcards";
      act = () => navigate("flashcards");
    } else if (is3ds) {
      text = "Cartão SD de um console 3DS.";
      label = "Abrir Nintendo 3DS";
      act = () => navigate("n3ds");
    } else if (sd && (sd.has_hiya || sd.has_twilight || sd.has_pit || sd.has_nand_dump)) {
      text = sd.has_hiya
        ? "SD lateral do DSi com hiyaCFW / TWiLight."
        : "SD lateral do DSi detectado.";
      label = sd.has_hiya ? "Abrir Emunand & SDNAND" : "Abrir DSi & TWiLight";
      act = () => (sd.has_hiya ? go("emunand", "hiya") : go("dsi", "softmod"));
    } else if (role === "microSD DSPico") {
      text = "Este microSD ainda não tem o pacote completo do DSPico.";
      label = "Preparar DSPico";
      act = () => go("dspico", "cartao");
    } else {
      text = "Cartão sem sistema instalado. Comece pelo guia ou prepare o DSPico.";
      label = "Abrir guia";
      act = () => navigate("guide");
    }

    textEl.textContent = text;
    btn.textContent = label;
    btn.onclick = act;
    box.classList.remove("hidden");
    setBadge("dspico:cartao", ready || is3ds || role === "RPI-RP2" || (sd && (sd.has_twilight || sd.r4_markers)) ? "" : "Preparar");
    setBadge("dspico:biblioteca", ready ? String(games) : "");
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

  function isDetected3dsCard(d) {
    if (!d || !d.mount_path) return false;
    if (nextFor !== d.mount_path || !nextData) return false;
    const n3ds = nextData.n3ds;
    return !!(n3ds && (n3ds.has_nintendo_3ds || n3ds.has_luma_folder || n3ds.boot_firm));
  }

  function driveRoleLabel(drive) {
    const d = drive || (typeof selectedDrive !== "undefined" ? selectedDrive : null);
    if (!d) return "Sem volume";
    const name = String(d.name || "").toUpperCase();
    const path = String(d.mount_path || "").toUpperCase();
    if (name.includes("RPI-RP2") || path.includes("RPI-RP2")) return "RPI-RP2";
    if (isDetected3dsCard(d)) return "SD do console 3DS";
    if (d.dspico_likely || current === "dspico") return "microSD DSPico";
    if (current === "n3ds") return "SD do console 3DS";
    if (name.includes("R4")) return "R4";
    if (name.includes("GEI")) return "Galaxy Eagle i (GEi)";
    return "SD / microSD";
  }

  function refreshRoleBadge() {
    const badge = $("drive-role-badge");
    if (!badge) return;
    badge.textContent = driveRoleLabel();
    badge.className = "chip " + (selectedDrive ? "chip--ok" : "chip--idle");
    updateHomeDrive();
    const m = currentDriveMount();
    if (current === "dsi" && dsiSection === "twilight" && m !== explorerMount && typeof RomExplorer !== "undefined" && RomExplorer.refresh) {
      explorerMount = m;
      RomExplorer.refresh();
    }
    if (current === "emunand") mountEmunandSection(emunandSection);
    if (current === "dsi" && dsiSection === "softmod") mountDsiSection("softmod");
    if (current === "n3ds") mount("n3ds");
    if (current === "flashcards") mount("flashcards");
    if (current === "maintenance") mount("maintenance");
  }

  /* ------------------------------------------------------------ rotas */

  function persist() {
    try {
      sessionStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({ view: current, dspico: dspicoSection, emunand: emunandSection, dsi: dsiSection })
      );
    } catch (_e) {
      /* ignore */
    }
  }

  function routeHash() {
    if (current === "dspico") return `#dspico/${dspicoSection}`;
    if (current === "emunand") return `#emunand/${emunandSection}`;
    if (current === "dsi") return `#dsi/${dsiSection}`;
    return `#${current}`;
  }

  function pushRoute(push) {
    const hash = routeHash();
    if (location.hash === hash) return;
    try {
      const sec =
        current === "dspico" ? dspicoSection : current === "emunand" ? emunandSection : current === "dsi" ? dsiSection : null;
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
    if (view === "emunand" && section) {
      emunandSection = EMUNAND_SECTIONS.includes(section) ? section : emunandSection;
      setEmunandSection(emunandSection, { silent: true });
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
    }
    if (!VIEWS.includes(view)) view = "home";
    if (view === "dspico" && sec && DSPICO_SECTIONS.includes(sec)) {
      dspicoSection = sec;
      if (typeof Dspico !== "undefined" && Dspico.selectSection) Dspico.selectSection(sec);
    }
    if (view === "emunand" && sec && EMUNAND_SECTIONS.includes(sec)) setEmunandSection(sec, { silent: true });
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
      else if (n === 4) go("emunand", emunandSection);
      else if (n === 5) go("dsi", dsiSection);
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
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      const saved = raw ? JSON.parse(raw) : null;
      if (saved && VIEWS.includes(saved.view)) initial = saved.view;
      if (saved && DSPICO_SECTIONS.includes(saved.dspico)) dspicoSection = saved.dspico;
      if (saved && EMUNAND_SECTIONS.includes(saved.emunand)) emunandSection = saved.emunand;
      if (saved && DSI_SECTIONS.includes(saved.dsi)) dsiSection = saved.dsi;
    } catch (_e) {
      /* ignore */
    }
    const fromHash = (location.hash || "").slice(1).split("/");
    if (fromHash[0]) {
      const leg = _resolveLegacy(fromHash[0], fromHash[1] || null);
      if (leg) {
        initial = leg[0];
        if (initial === "dspico" && leg[1]) dspicoSection = leg[1];
        if (initial === "emunand" && leg[1]) emunandSection = leg[1];
        if (initial === "dsi" && leg[1]) dsiSection = leg[1];
      } else if (VIEWS.includes(fromHash[0])) {
        initial = fromHash[0];
        if (initial === "dspico" && DSPICO_SECTIONS.includes(fromHash[1])) dspicoSection = fromHash[1];
        if (initial === "emunand" && EMUNAND_SECTIONS.includes(fromHash[1])) emunandSection = fromHash[1];
        if (initial === "dsi" && DSI_SECTIONS.includes(fromHash[1])) dsiSection = fromHash[1];
      }
    }
    bindMenu();
    bindScrub();
    setEmunandSection(emunandSection, { silent: true });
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
          if (current === "home") setTimeout(() => refreshNextStep(true), 250);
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
    setEmunandSection,
    setDsiSection,
    onDspicoSection,
    openFold,
    toggleActivity,
    init,
    current: () => current,
    driveRoleLabel,
    refreshRoleBadge,
    updateHomeDrive,
  };

  document.addEventListener("DOMContentLoaded", () => {
    setTimeout(init, 0);
  });
})();
