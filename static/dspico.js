/**
 * Área exclusiva DSPico — fontes só LNH-team.
 * Depende de getApi / selectedDrive / runMountOp / escapeHtml / setBusy (app.js).
 */

/** Ícones de estado (SVG, traço 2px, herdam a cor do texto). */
function stateIcon(ok) {
  const body = ok
    ? '<circle cx="8" cy="8" r="6.5"/><path d="M5 8.2l2 2 4-4.2"/>'
    : '<circle cx="8" cy="8" r="6.5" stroke-dasharray="2.4 2.2"/>';
  return `<svg class="state-icon" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg><span class="sr-only">${ok ? "Presente:" : "Faltando:"}</span>`;
}
const Dspico = (() => {
  let section = "cartao";
  let gamesCwd = "";
  let selectedRels = new Set();
  let lastLoadedFiles = [];
  let lastLoadedArea = "games";
  let dupesMount = null;
  let lastInspect = null;
  let renderGen = 0;
  let foldersHostEl = null;
  let gamesShellBuilt = false;
  let gamesShellMount = null;
  let gamesListVlist = null;
  let focusHandler = null;
  let lastFocusCheck = 0;
  let lastPolledMount = null;
  const GAMES_VIRTUAL_THRESHOLD = 80;
  // Aba → seções renderizadas dentro dela (ids dspico-section-<seção>).
  const TABS = {
    cartao: ["status", "health", "firmware", "setup", "links"],
    biblioteca: ["biblioteca"],
    launcher: ["settings", "picothemes", "night", "assoc", "emulators", "usbapps"],
    emunand: ["emunand"],
  };
  const SECTIONS = Object.keys(TABS);
  const LEGACY_SECTIONS = {
    status: "cartao",
    health: "cartao",
    setup: "cartao",
    firmware: "cartao",
    avancado: "emunand",
    games: "biblioteca",
    routedex: "biblioteca",
    settings: "launcher",
    emulators: "launcher",
    extras: "launcher",
  };

  function mount() {
    return (typeof selectedDrive !== "undefined" && selectedDrive && selectedDrive.mount_path) || null;
  }

  /** Destino relativo a Games/ para import/mkdir (cwd pode ser Games/… ou ROMs/…). */
  function gamesDestRel(cwd) {
    const c = String(cwd || "");
    if (!c || c === "Games") return "";
    if (c.startsWith("Games/")) return c.slice("Games/".length);
    return "";
  }

  function libraryArea(cwd) {
    const c = String(cwd || "");
    if (!c) return "root";
    if (c === "ROMs" || c.startsWith("ROMs/")) return "roms";
    if (c === "Games" || c.startsWith("Games/")) return "games";
    return "games";
  }

  function setSection(name) {
    const hard =
      typeof isHardBusy === "function"
        ? isHardBusy()
        : typeof busy !== "undefined" && busy;
    if (hard) {
      alert("Aguarde a operação em andamento terminar antes de mudar de seção.");
      return;
    }
    selectSection(name);
    refresh();
  }

  /** Muda a aba visível sem renderizar (usado antes de entrar na vista). */
  function selectSection(name) {
    if (LEGACY_SECTIONS[name]) name = LEGACY_SECTIONS[name];
    if (!SECTIONS.includes(name)) name = "cartao";
    if (section === "biblioteca" && name !== "biblioteca") {
      gamesShellBuilt = false;
      foldersHostEl = null;
    }
    section = name;
    for (const key of SECTIONS) {
      const pane = document.getElementById(`dspico-pane-${key}`);
      const tab = document.getElementById(`dspico-tab-${key}`);
      const on = section === key;
      if (pane) pane.classList.toggle("hidden", !on);
      if (tab) {
        tab.classList.toggle("adv-tab--active", on);
        tab.setAttribute("aria-selected", on ? "true" : "false");
        tab.tabIndex = on ? 0 : -1;
      }
    }
    if (window.R1K && R1K.shell && R1K.shell.onDspicoSection) R1K.shell.onDspicoSection(section);
  }

  function onFocusDriveCheck() {
    const now = Date.now();
    if (now - lastFocusCheck < 2000) return;
    lastFocusCheck = now;
    if (typeof isHardBusy === "function" ? isHardBusy() : typeof busy !== "undefined" && busy) return;
    if (typeof fetchDrives === "function") fetchDrives({ quiet: true });
  }

  function onDrivesUpdated() {
    const m = mount();
    if (m !== lastPolledMount) {
      lastPolledMount = m;
      gamesShellBuilt = false;
      if (m) refresh();
    }
  }

  function enter() {
    if (!focusHandler) {
      focusHandler = onFocusDriveCheck;
      window.addEventListener("focus", focusHandler);
    }
    lastPolledMount = mount();
    refresh();
  }

  function leave() {
    if (focusHandler) {
      window.removeEventListener("focus", focusHandler);
      focusHandler = null;
    }
  }

  async function refresh() {
    const gen = ++renderGen;
    await renderActive(gen);
  }

  async function renderActive(gen) {
    const m = mount();
    const renderers = {
      status: renderStatus,
      setup: renderSetup,
      biblioteca: renderBiblioteca,
      health: renderHealth,
      links: renderLinks,
      settings: renderSettings,
      picothemes: renderPicoThemes,
      assoc: async (gen, m) => {
        const el = document.getElementById("dspico-section-assoc");
        if (el && m && gen === renderGen && window.R1K && R1K.picodex) await R1K.picodex.renderAssociations(el, m);
      },
      night: renderNight,
      emulators: renderEmulators,
      usbapps: renderUsbApps,
      firmware: renderFirmware,
      emunand: renderEmunand,
    };
    const subs = TABS[section] || [];
    if (!m) {
      // Sem cartão: um único aviso por aba.
      subs.forEach((sub, i) => {
        const el = document.getElementById(`dspico-section-${sub}`);
        if (el) el.innerHTML = i === 0 ? needDriveHtml() : "";
      });
      return;
    }
    for (const sub of subs) {
      if (gen !== renderGen) return;
      if (typeof renderers[sub] === "function") await renderers[sub](gen, m);
    }
  }

  function needDriveHtml() {
    return `
      <section class="panel p-5">
        <p class="opt-does">Selecione o <strong>microSD do cartucho DSPico</strong> na barra de cima.</p>
        <p class="opt-when mt-1">Use o cartão que fica dentro do cartucho Slot-1, e não o SD lateral do DSi.</p>
      </section>`;
  }

  async function openOfficial(url) {
    try {
      const api = getApi() || (await waitForApi());
      const res = await api.open_external_url(url);
      if (!(res && res.success)) {
        alert((res && res.error) || "Não foi possível abrir o link.");
      }
    } catch (e) {
      alert(e.message || String(e));
    }
  }

  function linksHtml(links) {
    if (!links || typeof links !== "object") return "";
    const items = [
      ["dspico_user_manual", "Manual DSPico"],
      ["pico_launcher", "Pico Launcher"],
      ["pico_loader", "Pico Loader"],
      ["dspico_firmware", "Firmware"],
      ["dspico_guide", "GUIDE oficial"],
      ["dspico_hardware", "Hardware"],
      ["pico_launcher_usage", "Usage / settings"],
    ];
    return `<div class="flex flex-wrap gap-2 mt-3">${items
      .map(([k, label]) => {
        const u = links[k];
        if (!u) return "";
        return `<button type="button" class="btn-ghost !text-[11px]" data-url="${escapeHtml(
          u
        )}">${escapeHtml(label)}</button>`;
      })
      .join("")}</div>`;
  }

  function bindLinkButtons(root) {
    if (!root) return;
    root.querySelectorAll("button[data-url]").forEach((btn) => {
      btn.onclick = () => openOfficial(btn.getAttribute("data-url"));
    });
  }

  async function renderStatus(gen, m) {
    const el = document.getElementById("dspico-section-status");
    if (!el) return;
    bindUpdatesFold();
    if (!m) {
      el.innerHTML = needDriveHtml();
      return;
    }
    el.innerHTML = `<section class="panel p-5"><p class="text-fg-mute text-[12px]">Verificando o cartão…</p></section>`;
    try {
      let data = null;
      if (window.R1K && R1K.cache && R1K.cache.getDspico) {
        data = await R1K.cache.getDspico(m);
      } else {
        const api = getApi() || (await waitForApi());
        data = await api.inspect_dspico(m);
      }
      if (gen !== renderGen) return;
      if (!(data && data.success)) {
        el.innerHTML = `<section class="panel p-5"><p class="text-danger text-[12px]">${escapeHtml(
          (data && data.error) || "Falha ao verificar o cartão."
        )}</p></section>`;
        return;
      }
      lastInspect = data;
      const checklist = data.checklist || [];
      const pkgs = data.packages || {};
      const launcher = pkgs.pico_launcher || {};
      const loader = pkgs.pico_loader_dspico || {};
      const fw = pkgs.dspico_firmware_uf2 || {};

      el.innerHTML = `
        <section class="panel p-5 space-y-4">
          <div class="flex items-start justify-between gap-3 flex-wrap">
            <div>
              <h3 class="section-label">${data.markers_ok ? "Cartão pronto" : "Cartão sem o pacote completo"}</h3>
              <p class="text-[12px] text-fg-mute mt-1">
                Pacote: ${
                  data.markers_ok
                    ? '<span class="text-ok">mínimo OK</span>'
                    : '<span class="text-warn">incompleto</span>'
                }
                · Jogos em <code>Games/</code>: ${escapeHtml(String(data.games_count || 0))}
              </p>
            </div>
            <div class="flex flex-wrap gap-2">
              ${
                data.markers_ok
                  ? '<button type="button" class="btn-primary" id="dspico-status-main">Verificar atualizações</button>'
                  : '<button type="button" class="btn-primary" id="dspico-status-main">Instalar pacote oficial</button>'
              }
            </div>
          </div>
          <ul class="space-y-2">
            ${checklist
              .map((c) => {
                const opt = c.optional ? ' <span class="text-fg-mute">(opcional)</span>' : "";
                const icon = stateIcon(!!c.ok);
                const cls = c.ok ? "text-ok" : "text-fg-mute";
                return `<li class="state-row text-[13px] ${cls}">${icon} ${escapeHtml(
                  c.label || c.id
                )}${opt}</li>`;
              })
              .join("")}
          </ul>
          <div class="note">
            <strong>Versões conferidas neste app</strong><br>
            Launcher ${escapeHtml(launcher.tag || "?")} · Loader ${escapeHtml(
        loader.tag || "?"
      )} · Firmware do cartucho: ${
        fw.ready
          ? "pronto para gravar"
          : "o LNH team ainda não publica o arquivo pronto"
      }<br>
            Ao instalar, o app usa a versão escolhida em
            <button type="button" class="text-accent-fg font-medium" onclick="R1K.shell.navigate('settings')">Configurações, Downloads</button>.
          </div>
        </section>`;
      const main = document.getElementById("dspico-status-main");
      if (main) {
        main.onclick = data.markers_ok
          ? () => {
              // Abrir a seção já dispara a verificação (ver bindUpdatesFold).
              const fold = document.getElementById("fold-updates");
              if (!fold) return;
              if (fold.open && window.R1K && R1K.updates) R1K.updates.check();
              fold.open = true;
              fold.scrollIntoView({ behavior: "smooth", block: "start" });
            }
          : () => installOfficialPackage();
      }
    } catch (e) {
      if (gen !== renderGen) return;
      el.innerHTML = `<section class="panel p-5"><p class="text-danger text-[12px]">${escapeHtml(
        e.message || String(e)
      )}</p></section>`;
    }
  }

  async function renderBiblioteca(gen, m) {
    const el = document.getElementById("dspico-section-biblioteca");
    if (!el) return;
    if (!m) {
      el.innerHTML = needDriveHtml();
      return;
    }
    if (typeof RouteDex === "undefined") {
      el.innerHTML = `<section class="panel p-5"><p class="text-danger text-[12px]">RouteDex não carregou.</p></section>`;
      return;
    }
    if (gen !== renderGen) return;
    await RouteDex.render(gen, m, el, {
      only: ["library", "covers", "stats", "extras"],
      title: "Biblioteca",
      intro: "Gerencie jogos por sistema ou por pasta, capas, estatísticas, capturas, banners e cheats.",
    });
  }

  async function renderPicoThemes(gen, m) {
    const el = document.getElementById("dspico-section-picothemes");
    if (!el || !m || gen !== renderGen) {
      if (el && !m) el.innerHTML = "";
      return;
    }
    if (window.R1K && R1K.launcherExtras) await R1K.launcherExtras.renderPicoThemes(el);
  }

  async function renderNight(gen, m) {
    const el = document.getElementById("dspico-section-night");
    if (!el || !m || gen !== renderGen) {
      if (el && !m) el.innerHTML = "";
      return;
    }
    if (typeof RouteDex !== "undefined" && RouteDex.renderNight) await RouteDex.renderNight(m, el);
  }

  async function renderUsbApps(gen, m) {
    const el = document.getElementById("dspico-section-usbapps");
    if (!el || !m || gen !== renderGen) {
      if (el && !m) el.innerHTML = "";
      return;
    }
    if (window.R1K && R1K.launcherExtras) R1K.launcherExtras.renderUsbApps(el);
  }

  async function renderSetup(gen, m) {
    const el = document.getElementById("dspico-section-setup");
    if (!el || !foldIsOpen(el)) return;
    if (!m) {
      el.innerHTML = needDriveHtml();
      return;
    }
    el.innerHTML = `
      <section class="panel space-y-3">
        <p class="text-[13px] text-fg-soft leading-relaxed">
          Baixa e verifica (SHA-256) o <strong>Pico Launcher</strong> e o <strong>Pico Loader DSPICO</strong>
          oficiais do LNH team e reescreve <code>_picoboot.nds</code> e <code>_pico/</code>. Jogos e saves ficam.
        </p>
        <div class="flex flex-wrap gap-2">
          <button type="button" class="btn-secondary" id="dspico-btn-setup">Reinstalar pacote oficial</button>
          <button type="button" class="btn-ghost" id="dspico-open-wizard">Abrir assistente do zero</button>
        </div>
      </section>`;
    const btn = document.getElementById("dspico-btn-setup");
    if (btn) btn.onclick = () => installOfficialPackage();
    const wizBtn = document.getElementById("dspico-open-wizard");
    if (wizBtn) {
      wizBtn.onclick = () => {
        if (typeof Wizard !== "undefined" && Wizard.openGoal) {
          Wizard.openGoal("flash-new", "dspico");
        } else if (window.R1K && R1K.shell) {
          R1K.shell.navigate("guide");
        }
      };
    }
  }

  async function installOfficialPackage() {
    if (
      !confirm(
        "Escrever o pacote oficial DSPico neste microSD?\n\n" +
          "Serão atualizados _picoboot.nds e a pasta _pico/."
      )
    ) {
      return;
    }
    await runMountOp({ method: "setup_dspico" });
  }

  /** A seção Atualizações verifica sozinha na primeira abertura. */
  function bindUpdatesFold() {
    const fold = document.getElementById("fold-updates");
    if (!fold || fold.dataset.bound) return;
    fold.dataset.bound = "1";
    fold.addEventListener("toggle", () => {
      const panel = document.getElementById("updates-panel");
      const empty = !panel || panel.classList.contains("hidden") || !panel.textContent.trim();
      if (fold.open && empty && window.R1K && R1K.updates) R1K.updates.check();
    });
  }

  /** Seções recolhíveis: só carregam quando abertas (a saúde lê o cartão). */
  function foldIsOpen(el) {
    const d = el && el.closest("details");
    if (!d || d.open) return true;
    if (!d.dataset.lazyBound) {
      d.dataset.lazyBound = "1";
      d.addEventListener("toggle", () => {
        if (d.open && section === "cartao") refresh();
      });
    }
    el.innerHTML = "";
    return false;
  }

  async function renderHealth(gen, m) {
    const el = document.getElementById("dspico-section-health");
    if (!el || !foldIsOpen(el)) return;
    if (typeof RouteDex === "undefined") return;
    if (gen !== renderGen) return;
    // Dentro da seção recolhível: o resumo já dá título e descrição.
    await RouteDex.render(gen, m, el, { only: ["health"], bare: true });
  }

  async function renderLinks(gen, m) {
    const el = document.getElementById("dspico-section-links");
    if (!el || !foldIsOpen(el)) return;
    let links = (lastInspect && lastInspect.official_links) || null;
    if (!links) {
      try {
        const api = getApi() || (await waitForApi());
        const res = await api.get_dspico_official_links();
        links = (res && res.links) || {};
      } catch (_e) {
        links = {};
      }
    }
    if (gen !== renderGen) return;
    el.innerHTML = `<p class="text-[12px] text-fg-mute">Abrem no navegador do sistema.</p>${linksHtml(links)}`;
    bindLinkButtons(el);
  }

  function destroyGamesListVlist() {
    if (gamesListVlist && gamesListVlist.destroy) {
      try {
        gamesListVlist.destroy();
      } catch (e) {
        /* ignore */
      }
    }
    gamesListVlist = null;
  }

  function foldersChromeHtml() {
    return `
        <section class="panel p-4 space-y-3 relative" id="dspico-games-panel">
          <div class="flex items-center justify-between gap-2 flex-wrap">
            <div class="games-crumb text-[12px]" id="dspico-games-crumb">
              <button type="button" class="btn-ghost !px-2 !py-1" id="dspico-games-up" disabled aria-label="Pasta acima">↑</button>
              <code>SD/</code> <span class="text-fg-mute">biblioteca</span>
            </div>
            <div class="flex items-center gap-2 flex-wrap">
              <button type="button" class="btn-ghost btn-sm" id="dspico-games-mkdir">Nova pasta</button>
              <button type="button" class="btn-ghost btn-sm text-danger" id="dspico-games-del" disabled>Remover</button>
            </div>
          </div>
          <div id="dspico-games-drop" class="dspico-games-drop rounded-md border border-dashed border-line p-2">
            <p class="text-[11px] text-fg-mute mb-2" id="dspico-games-hint">Listando…</p>
            <div id="dspico-games-list" class="dspico-games-list space-y-0.5"></div>
          </div>
        </section>`;
  }

  function reloadFolders(invalidate) {
    const m = mount();
    if (invalidate && m && window.R1K && R1K.cache) R1K.cache.invalidate(m);
    if (foldersHostEl && foldersHostEl.isConnected && m) {
      return renderFoldersInto(foldersHostEl, m);
    }
    return refresh();
  }

  function bindGamesShellHandlers(m) {
    const mkdirBtn = document.getElementById("dspico-games-mkdir");
    if (mkdirBtn && !mkdirBtn._dspicoBound) {
      mkdirBtn._dspicoBound = true;
      mkdirBtn.onclick = async () => {
        const mountPath = mount();
        if (!mountPath || libraryArea(gamesCwd) !== "games") return;
        const name = prompt("Nome da pasta em Games/:");
        if (!name) return;
        setBusy(true);
        try {
          const api2 = getApi() || (await waitForApi());
          const res = await api2.mkdir_dspico_games(
            mountPath,
            gamesDestRel(gamesCwd),
            name
          );
          if (res && res.success) appendLog(res.message || "Pasta criada.", "success");
          else appendLog((res && res.error) || "Falha", "error");
        } finally {
          setBusy(false);
          reloadFolders(true);
        }
      };
    }
    const delBtn = document.getElementById("dspico-games-del");
    if (delBtn && !delBtn._dspicoBound) {
      delBtn._dspicoBound = true;
      delBtn.onclick = async () => {
        const mountPath = mount();
        if (!mountPath || !selectedRels.size) return;
        const n = selectedRels.size;
        if (!confirm(n === 1 ? "Remover 1 arquivo?" : `Remover ${n} arquivos?`)) return;
        setBusy(true);
        try {
          const api2 = getApi() || (await waitForApi());
          const areaByRel = new Map();
          for (const f of lastLoadedFiles) {
            if (f && f.rel_path) areaByRel.set(f.rel_path, f.area || lastLoadedArea);
          }
          const gamesPaths = [];
          const retroPaths = [];
          for (const rel of selectedRels) {
            const a =
              areaByRel.get(rel) ||
              (lastLoadedArea === "roms" || libraryArea(gamesCwd) === "roms"
                ? "roms"
                : "games");
            if (a === "roms") retroPaths.push(rel);
            else gamesPaths.push(rel);
          }
          if (gamesPaths.length || retroPaths.length) {
            const res = await api2.delete_dspico_games(mountPath, gamesPaths, retroPaths);
            if (res && res.success) {
              appendLog(res.message || "Removido.", "success");
              selectedRels.clear();
            } else {
              appendLog((res && res.error) || "Falha", "error");
            }
          }
        } finally {
          setBusy(false);
          reloadFolders(true);
        }
      };
    }
    const drop = document.getElementById("dspico-games-drop");
    if (drop && !drop._dspicoBound) {
      drop._dspicoBound = true;
      drop.ondragover = (e) => {
        e.preventDefault();
        drop.classList.add("ring-1", "ring-accent");
      };
      drop.ondragleave = () => drop.classList.remove("ring-1", "ring-accent");
      drop.ondrop = (e) => {
        e.preventDefault();
        drop.classList.remove("ring-1", "ring-accent");
        const paths = pathsFromDataTransfer(e.dataTransfer);
        if (paths.length) importPaths(paths);
        else
          appendLog(
            "Não foi possível ler os caminhos dos arquivos arrastados. Use Adicionar jogos…",
            "warn"
          );
      };
    }
    const up = document.getElementById("dspico-games-up");
    if (up && !up._dspicoBound) {
      up._dspicoBound = true;
      up.onclick = () => {
        if (!gamesCwd) return;
        const parts = gamesCwd.split("/").filter(Boolean);
        parts.pop();
        gamesCwd = parts.join("/");
        selectedRels.clear();
        reloadFolders(false);
      };
    }
  }

  function gameFileRowHtml(f, area, showArtBadges) {
    const fArea = f.area || area;
    const hasC = !!f.has_cover;
    const hasI = !!f.has_icon;
    const kind = f.kind || (fArea === "roms" ? "retro" : "game");
    const kindLabel =
      kind === "app" ? "app" : kind === "retro" ? "retro" : "jogo";
    const thumb = f.cover
      ? `<img class="dspico-game-thumb" src="${f.cover}" alt="" draggable="false">`
      : `<div class="dspico-game-thumb-ph">${escapeHtml(
          kind === "retro" || fArea === "roms"
            ? (f.platform || f.ext || "?").replace(/^\./, "")
            : "capa"
        )}</div>`;
    const kindBadge = `<span class="dspico-game-badge dspico-game-badge--kind">${escapeHtml(
      kindLabel
    )}</span>`;
    const platBadge =
      kind === "retro" || fArea === "roms"
        ? `<span class="text-[11px] text-fg-mute shrink-0">${escapeHtml(
            (f.platform || "").toUpperCase()
          )}</span>`
        : "";
    const badges = showArtBadges
      ? `<span class="dspico-game-badges">
            ${kindBadge}
            <span class="dspico-game-badge ${
              hasC ? "dspico-game-badge--ok" : ""
            }">capa</span>
            <span class="dspico-game-badge ${
              hasI ? "dspico-game-badge--ok" : ""
            }">ícone</span>
          </span>${platBadge}`
      : `<span class="dspico-game-badges">${kindBadge}</span>${platBadge}`;
    return `<div class="dspico-game-row" data-rel="${escapeHtml(f.rel_path)}">
        <input type="checkbox" class="dspico-game-cb shrink-0" data-area="${escapeHtml(
          fArea
        )}" value="${escapeHtml(
          f.rel_path
        )}" ${selectedRels.has(f.rel_path) ? "checked" : ""}>
        <button type="button" class="dspico-game-open flex items-center gap-2 min-w-0 flex-1 text-left" data-rel="${escapeHtml(
          f.rel_path
        )}" data-area="${escapeHtml(fArea)}">
          ${thumb}
          <span class="text-[13px] flex-1 truncate">${escapeHtml(
            f.display_name || f.name
          )}</span>
          ${badges}
          <span class="text-[11px] text-fg-mute shrink-0">${escapeHtml(
            f.size_label || ""
          )}</span>
        </button>
      </div>`;
  }

  function bindGamesListInteractions(listEl) {
    if (!listEl) return;
    const updateDel = () => {
      const del = document.getElementById("dspico-games-del");
      if (del) del.disabled = selectedRels.size === 0 || !!busy;
    };
    listEl.querySelectorAll("[data-nav]").forEach((b) => {
      b.onclick = () => {
        gamesCwd = b.getAttribute("data-nav") || "";
        selectedRels.clear();
        reloadFolders(false);
      };
    });
    listEl.querySelectorAll(".dspico-dir").forEach((row) => {
      row.onclick = () => {
        gamesCwd = row.getAttribute("data-rel") || "";
        selectedRels.clear();
        reloadFolders(false);
      };
    });
    listEl.querySelectorAll(".dspico-game-cb").forEach((cb) => {
      cb.onchange = () => {
        if (cb.checked) selectedRels.add(cb.value);
        else selectedRels.delete(cb.value);
        updateDel();
      };
      cb.onclick = (ev) => ev.stopPropagation();
    });
    listEl.querySelectorAll(".dspico-game-open").forEach((btn) => {
      btn.onclick = () => {
        const rel = btn.getAttribute("data-rel");
        if (rel) openArtPanel(rel);
      };
    });
    updateDel();
  }

  async function fillGamePreviews(m, files, listEl, gen) {
    if (!m || !files || !files.length) return;
    const api = getApi();
    if (!api || typeof api.get_dspico_game_previews !== "function") return;
    const candidates = files
      .filter((f) => f && (f.has_cover || f.has_icon) && f.rel_path)
      .slice(0, 24)
      .map((f) => f.rel_path);
    if (!candidates.length) return;
    try {
      const res = await api.get_dspico_game_previews(m, candidates);
      if (gen !== renderGen) return;
      const previews = (res && res.previews) || {};
      let changed = false;
      for (const f of files) {
        const prev = f && f.rel_path ? previews[f.rel_path] : null;
        if (!prev || !prev.cover) continue;
        f.cover = prev.cover;
        changed = true;
      }
      if (!changed) return;
      if (gamesListVlist && gamesListVlist.setItems) {
        gamesListVlist.setItems(files);
        return;
      }
      if (!listEl) return;
      listEl.querySelectorAll(".dspico-game-open").forEach((btn) => {
        const rel = btn.getAttribute("data-rel");
        const prev = rel ? previews[rel] : null;
        if (!prev || !prev.cover) return;
        const ph = btn.querySelector(".dspico-game-thumb-ph, .dspico-game-thumb");
        if (!ph) return;
        const img = document.createElement("img");
        img.className = "dspico-game-thumb";
        img.alt = "";
        img.draggable = false;
        img.src = prev.cover;
        ph.replaceWith(img);
      });
    } catch (e) {
      /* preview best-effort */
    }
  }

  async function renderFoldersInto(el, m) {
    if (!el) return;
    foldersHostEl = el;
    const gen = ++renderGen;
    if (!m) {
      destroyGamesListVlist();
      lastLoadedFiles = [];
      lastLoadedArea = "games";
      gamesShellBuilt = false;
      gamesShellMount = null;
      el.innerHTML = needDriveHtml();
      return;
    }
    if (!gamesShellBuilt || gamesShellMount !== m || !el.querySelector("#dspico-games-list")) {
      destroyGamesListVlist();
      el.innerHTML = foldersChromeHtml();
      gamesShellBuilt = true;
      gamesShellMount = m;
      bindGamesShellHandlers(m);
    }
    const listEl = el.querySelector("#dspico-games-list");
    const hint = el.querySelector("#dspico-games-hint");
    const crumbHost = el.querySelector("#dspico-games-crumb");
    if (listEl) {
      destroyGamesListVlist();
      listEl.innerHTML = `<p class="text-fg-mute text-[12px] p-2">Listando jogos…</p>`;
    }
    if (hint) hint.textContent = "Listando…";
    try {
      const api = getApi() || (await waitForApi());
      const data = await api.browse_dspico_games(m, gamesCwd);
      if (gen !== renderGen || !el.isConnected) return;
      if (!(data && data.success)) {
        if (listEl) {
          listEl.innerHTML = `<p class="text-danger text-[12px] p-2">${escapeHtml(
            (data && data.error) || "Falha."
          )}</p>`;
        }
        return;
      }
      const dirs = data.dirs || [];
      const files = data.files || [];
      const area = data.area || libraryArea(gamesCwd);
      lastLoadedFiles = files;
      lastLoadedArea = area;
      const nav = data.nav != null ? data.nav : gamesCwd;
      const crumb = nav
        ? nav
            .split("/")
            .filter(Boolean)
            .map((p, i, arr) => {
              const rel = arr.slice(0, i + 1).join("/");
              return `<button type="button" class="text-accent-fg" data-nav="${escapeHtml(
                rel
              )}">${escapeHtml(p)}</button>`;
            })
            .join(' <span class="text-fg-mute">/</span> ')
        : "";
      const canMkdir = area === "games";
      const showArtBadges = area === "games" || area === "roms";
      if (crumbHost) {
        crumbHost.innerHTML = `<button type="button" class="btn-ghost !px-2 !py-1" id="dspico-games-up" ${
          gamesCwd ? "" : "disabled"
        } aria-label="Pasta acima">↑</button>
              <code>SD/</code>${crumb ? " " + crumb : ' <span class="text-fg-mute">biblioteca</span>'}`;
        const up2 = crumbHost.querySelector("#dspico-games-up");
        if (up2) {
          up2.onclick = () => {
            if (!gamesCwd) return;
            const parts = gamesCwd.split("/").filter(Boolean);
            parts.pop();
            gamesCwd = parts.join("/");
            selectedRels.clear();
            reloadFolders(false);
          };
        }
        crumbHost.querySelectorAll("[data-nav]").forEach((b) => {
          b.onclick = () => {
            gamesCwd = b.getAttribute("data-nav") || "";
            selectedRels.clear();
            reloadFolders(false);
          };
        });
      }
      const mkdirBtn = el.querySelector("#dspico-games-mkdir");
      if (mkdirBtn) mkdirBtn.disabled = !canMkdir || !!busy;
      if (hint) {
        hint.textContent =
          dirs.length + files.length
            ? `${dirs.length === 1 ? "1 pasta" : `${dirs.length} pastas`} · ${files.length === 1 ? "1 arquivo" : `${files.length} arquivos`}. Arraste ROMs para cá`
            : "Pasta vazia. Arraste ROMs para cá ou use Adicionar jogos…";
      }
      if (!listEl) return;

      const dirHtml = dirs
        .map(
          (d) =>
            `<button type="button" class="dspico-dir flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px] hover:bg-surface-2" data-rel="${escapeHtml(
              d.rel_path
            )}">
                <span class="text-fg-mute">📁</span>
                <span class="flex-1 truncate">${escapeHtml(d.name)}</span>
                <span class="text-[11px] text-fg-mute">${escapeHtml(
                  String(d.item_count || 0)
                )}</span>
              </button>`
        )
        .join("");

      const items = files;
      const useVirtual =
        items.length > GAMES_VIRTUAL_THRESHOLD &&
        window.R1K &&
        R1K.virtual &&
        typeof R1K.virtual.createVirtualList === "function";

      destroyGamesListVlist();
      if (useVirtual) {
        listEl.innerHTML = dirHtml;
        const virtHost = document.createElement("div");
        virtHost.id = "dspico-games-vlist";
        virtHost.className = "dspico-games-vlist";
        listEl.appendChild(virtHost);
        gamesListVlist = R1K.virtual.createVirtualList(virtHost, items, {
          rowHeight: 52,
          renderRow: (f) => {
            const wrap = document.createElement("div");
            wrap.innerHTML = gameFileRowHtml(f, area, showArtBadges);
            const node = wrap.firstElementChild;
            if (!node) return null;
            const cb = node.querySelector(".dspico-game-cb");
            if (cb) {
              cb.onchange = () => {
                if (cb.checked) selectedRels.add(cb.value);
                else selectedRels.delete(cb.value);
                const del = document.getElementById("dspico-games-del");
                if (del) del.disabled = selectedRels.size === 0 || !!busy;
              };
              cb.onclick = (ev) => ev.stopPropagation();
            }
            const openBtn = node.querySelector(".dspico-game-open");
            if (openBtn) {
              openBtn.onclick = () => {
                const rel = openBtn.getAttribute("data-rel");
                if (rel) openArtPanel(rel);
              };
            }
            return node;
          },
        });
        listEl.querySelectorAll(".dspico-dir").forEach((row) => {
          row.onclick = () => {
            gamesCwd = row.getAttribute("data-rel") || "";
            selectedRels.clear();
            reloadFolders(false);
          };
        });
        fillGamePreviews(m, items, virtHost, gen);
      } else {
        listEl.innerHTML =
          dirHtml +
          items.map((f) => gameFileRowHtml(f, area, showArtBadges)).join("");
        bindGamesListInteractions(listEl);
        fillGamePreviews(m, items, listEl, gen);
      }
    } catch (e) {
      if (gen !== renderGen || !el.isConnected) return;
      if (listEl) {
        listEl.innerHTML = `<p class="text-danger text-[12px] p-2">${escapeHtml(
          e.message || String(e)
        )}</p>`;
      } else {
        el.innerHTML = `<section class="panel p-5"><p class="text-danger text-[12px]">${escapeHtml(
          e.message || String(e)
        )}</p></section>`;
        gamesShellBuilt = false;
      }
    }
  }


  function pathsFromDataTransfer(dt) {
    const out = [];
    if (!dt || !dt.files) return out;
    // pywebview / Chromium: File.path = caminho absoluto no host
    for (let i = 0; i < dt.files.length; i++) {
      const f = dt.files[i];
      if (f && typeof f.path === "string" && f.path) out.push(f.path);
    }
    return out;
  }

  async function addGames() {
    const m = mount();
    if (!m) {
      alert("Selecione o microSD primeiro.");
      return;
    }
    if (typeof isHardBusy === "function" ? isHardBusy() : busy) {
      appendLog("Aguarde a operação em andamento terminar.", "warn");
      return;
    }
    try {
      const api = getApi() || (await waitForApi());
      if (!api || typeof api.pick_dspico_rom_files !== "function") {
        appendLog("API de seleção de jogos indisponível.", "error");
        return;
      }
      const picked = await api.pick_dspico_rom_files();
      if (!picked || !picked.success) {
        appendLog(
          `Erro ao escolher arquivos: ${(picked && picked.error) || "falha"}`,
          "error"
        );
        return;
      }
      if (picked.cancelled) return;
      const paths = picked.paths || [];
      if (!paths.length) {
        appendLog("Nenhum arquivo selecionado.", "warn");
        return;
      }
      await importPaths(paths);
    } catch (e) {
      appendLog(e.message || String(e), "error");
    }
  }

  /** Capa e ícone de um jogo: janela portada da PicoDex (static/js/picodex-ui.js). */
  function openArtPanel(rel) {
    const m = mount();
    if (!rel || !m || !(window.R1K && R1K.picodex)) return;
    R1K.picodex.openCoverPicker(m, rel, {
      onSaved: () => reloadFolders(true),
    });
  }

  /** Capas em lote: a tela Biblioteca → Capas (lista o que falta, escolhe e busca só capas). */
  function runDspicoArtworkBatch() {
    if (typeof RouteDex !== "undefined" && RouteDex.showTab) RouteDex.showTab("covers");
    if (window.R1K && R1K.shell) R1K.shell.go("dspico", "biblioteca");
  }

  function ensureDspicoSheets() {
    if (!document.getElementById("dspico-conflict-sheet")) {
      const cf = document.createElement("div");
      cf.id = "dspico-conflict-sheet";
      cf.className = "rom-x-overlay hidden";
      cf.setAttribute("role", "dialog");
      cf.setAttribute("aria-modal", "true");
      cf.setAttribute("aria-hidden", "true");
      cf.innerHTML = `
        <div class="rom-x-sheet rom-x-sheet--wide">
          <p class="rom-x-sheet-title">Jogos já no cartão</p>
          <p class="rom-x-sheet-count" id="dspico-conflict-count"></p>
          <div id="dspico-conflict-list" class="rom-x-dupe-list"></div>
          <div class="rom-x-sheet-actions">
            <button type="button" class="btn-primary !py-1.5 !px-3 text-[11px]" id="dspico-conflict-ok">Continuar importação</button>
            <button type="button" class="btn-ghost !py-1.5 !px-3 text-[11px]" id="dspico-conflict-cancel">Cancelar</button>
          </div>
        </div>`;
      document.body.appendChild(cf);
    }
    if (!document.getElementById("dspico-dupes-sheet")) {
      const dp = document.createElement("div");
      dp.id = "dspico-dupes-sheet";
      dp.className = "rom-x-overlay hidden";
      dp.setAttribute("role", "dialog");
      dp.setAttribute("aria-modal", "true");
      dp.setAttribute("aria-hidden", "true");
      dp.innerHTML = `
        <div class="rom-x-sheet rom-x-sheet--wide">
          <p class="rom-x-sheet-title">Apagar duplicatas</p>
          <p class="rom-x-sheet-count" id="dspico-dupes-count"></p>
          <div id="dspico-dupes-list" class="rom-x-dupe-list"></div>
          <div class="rom-x-sheet-actions">
            <button type="button" class="btn-primary !py-1.5 !px-3 text-[11px]" id="dspico-dupes-ok">Aplicar</button>
            <button type="button" class="btn-ghost !py-1.5 !px-3 text-[11px]" id="dspico-dupes-cancel">Cancelar</button>
          </div>
        </div>`;
      document.body.appendChild(dp);
    }
  }

  function closeDspicoOverlay(id) {
    const sheet = document.getElementById(id);
    if (sheet) {
      sheet.classList.add("hidden");
      sheet.setAttribute("aria-hidden", "true");
    }
  }

  function openDspicoOverlay(id) {
    ensureDspicoSheets();
    const sheet = document.getElementById(id);
    if (sheet) {
      sheet.classList.remove("hidden");
      sheet.setAttribute("aria-hidden", "false");
    }
  }

  function askDspicoImportConflicts(conflicts) {
    ensureDspicoSheets();
    return new Promise((resolve) => {
      const list = document.getElementById("dspico-conflict-list");
      const count = document.getElementById("dspico-conflict-count");
      const okBtn = document.getElementById("dspico-conflict-ok");
      const cancelBtn = document.getElementById("dspico-conflict-cancel");
      if (!list || !okBtn || !cancelBtn) {
        resolve(null);
        return;
      }
      if (count) {
        count.textContent =
          conflicts.length === 1
            ? "1 jogo já existe no cartão. Escolha o que fazer."
            : `${conflicts.length} jogos já existem no cartão. Escolha o que fazer.`;
      }
      list.innerHTML = conflicts
        .map((c, i) => {
          const name = escapeHtml(c.display_name || c.src_name || "?");
          const src = escapeHtml(c.src_name || "");
          const existing = (c.existing || [])
            .map((e) => {
              const prefix = e.scope === "retro" ? "/" : "Games/";
              return (
                `<li><code>${prefix}${escapeHtml(e.rel_path || "")}</code>` +
                (e.size_label ? ` · ${escapeHtml(e.size_label)}` : "") +
                `</li>`
              );
            })
            .join("");
          const saveNotice =
            c.existing_has_save && !c.incoming_has_save
              ? `<p class="text-[11px] text-warn mb-2">O jogo no cartão tem save. Substituir preserva o save atual porque o arquivo novo não traz um save.</p>`
              : c.existing_has_save && c.incoming_has_save
                ? `<p class="text-[11px] text-warn mb-2">O jogo no cartão e o arquivo novo têm save. Substituir faz backup do save atual antes de copiar o novo.</p>`
                : !c.existing_has_save && c.incoming_has_save
                  ? `<p class="text-[11px] text-fg-mute mb-2">O arquivo novo traz um save que será copiado junto.</p>`
                  : "";
          return (
            `<div class="rom-x-dupe-group">` +
            `<p class="rom-x-dupe-group-title">${name}</p>` +
            `<p class="rom-x-dupe-group-sub">Importando: ${src}</p>` +
            (existing
              ? `<ul class="text-[11px] text-fg-mute mb-2 list-disc pl-4">${existing}</ul>`
              : "") +
            saveNotice +
            `<div class="rom-x-dupe-choices">` +
            `<label><input type="radio" name="dspico-cf-${i}" value="replace"> <span>Substituir</span></label>` +
            `<label><input type="radio" name="dspico-cf-${i}" value="keep_both" checked> <span>Manter ambos</span></label>` +
            `<label><input type="radio" name="dspico-cf-${i}" value="skip"> <span>Não importar este</span></label>` +
            `</div></div>`
          );
        })
        .join("");

      const sheet = document.getElementById("dspico-conflict-sheet");
      const finish = (value) => {
        okBtn.removeEventListener("click", onOk);
        cancelBtn.removeEventListener("click", onCancel);
        if (sheet) sheet.removeEventListener("click", onBackdrop);
        document.removeEventListener("keydown", onKey);
        closeDspicoOverlay("dspico-conflict-sheet");
        resolve(value);
      };
      const onOk = () => {
        const map = {};
        conflicts.forEach((c, i) => {
          if (!c.conflict_id) return;
          const sel = document.querySelector(
            `input[name="dspico-cf-${i}"]:checked`
          );
          map[c.conflict_id] = (sel && sel.value) || "keep_both";
        });
        finish(map);
      };
      const onCancel = () => finish(null);
      const onBackdrop = (ev) => {
        if (ev.target === sheet) finish(null);
      };
      const onKey = (ev) => {
        if (ev.key === "Escape") finish(null);
      };
      okBtn.addEventListener("click", onOk);
      cancelBtn.addEventListener("click", onCancel);
      if (sheet) sheet.addEventListener("click", onBackdrop);
      document.addEventListener("keydown", onKey);
      openDspicoOverlay("dspico-conflict-sheet");
    });
  }

  async function importPaths(paths) {
    const targetMount = mount();
    if (!targetMount || !paths || !paths.length) return;
    if (typeof busy !== "undefined" && busy) {
      appendLog("Aguarde a operação em andamento terminar.", "warn");
      return;
    }
    const list = Array.isArray(paths) ? paths.filter(Boolean) : [];
    if (!list.length) return;
    setBusy(true);
    appendLog("Verificando duplicatas…", "info");
    let resolutions = {};
    let importItems = null;
    let importCancelled = false;
    try {
      const api = getApi() || (await waitForApi());
      const bySystem = importBySystem();
      const destRel = bySystem ? "" : gamesDestRel(gamesCwd);
      const check = await api.check_dspico_import_conflicts(targetMount, list, destRel);
      if (!check || !check.success) {
        appendLog(
          (check && check.error) || "Falha na verificação de duplicatas.",
          "error"
        );
        return;
      }
      if (mount() !== targetMount) {
        appendLog("O cartão selecionado mudou durante a importação. Operação abortada.", "warn");
        return;
      }
      if (check.conflicts && check.conflicts.length) {
        setBusy(false);
        const chosen = await askDspicoImportConflicts(check.conflicts);
        if (!chosen) {
          appendLog("Importação cancelada.", "warn");
          return;
        }
        if (mount() !== targetMount) {
          appendLog("O cartão selecionado mudou durante a importação. Operação abortada.", "warn");
          return;
        }
        resolutions = chosen;
        setBusy(true);
      }
      appendLog(
        bySystem
          ? `Importando ${list.length === 1 ? "1 item" : `${list.length} itens`} para a pasta de cada sistema em Games/…`
          : `Importando ${list.length === 1 ? "1 item" : `${list.length} itens`} para Games/…`,
        "info"
      );
      const res = await api.import_dspico_games(
        targetMount,
        list,
        destRel,
        resolutions,
        bySystem,
        true
      );
      if (res && res.success) {
        appendLog(res.message || "Importado.", "success");
        if (window.R1K && R1K.cache) R1K.cache.invalidate(targetMount);
      } else if (res && res.stats && res.stats.cancelled) {
        importCancelled = true;
        appendLog(res.error || "Importação cancelada.", "warn");
        if (window.R1K && R1K.cache) R1K.cache.invalidate(targetMount);
      } else {
        appendLog((res && res.error) || "Falha ao importar.", "error");
      }
      importItems = (res && res.stats && res.stats.items) || [];
    } catch (e) {
      appendLog(e.message || String(e), "error");
    } finally {
      setBusy(false);
      if (!window.R1K || !R1K.shell || R1K.shell.current() === "dspico") {
        await refresh();
      }
      if (importItems && importItems.length) showImportResults(importItems, importCancelled);
    }
  }

  const IMPORT_KEY = "routepico.import.bySystem";
  function importBySystem() {
    const cb = document.getElementById("dspico-games-bysystem");
    if (cb) return !!cb.checked;
    try {
      return localStorage.getItem(IMPORT_KEY) !== "0";
    } catch (_e) {
      return true;
    }
  }

  /** Resultado de cada arquivo da importação (PicoDex DropImport). */
  function showImportResults(items, cancelled = false) {
    const box = document.getElementById("dspico-import-results");
    if (!box) return;
    if (!items.length) {
      box.classList.add("hidden");
      box.innerHTML = "";
      return;
    }
    const LABEL = {
      added: "Adicionado",
      duplicate: "Pulado (já está no cartão ou veio duas vezes)",
      "unknown-type": "Pulado (não é um ROM suportado)",
      skipped: "Pulado (arquivo de sistema)",
      failed: "Falhou",
    };
    const COVER = { fetched: ", capa encontrada", none: ", sem capa no catálogo", error: ", capa falhou" };
    const added = items.filter((i) => i.status === "added").length;
    box.className = "note pdx-import";
    box.innerHTML = `
      <div class="flex items-center justify-between gap-2"><strong>${cancelled ? "Importação cancelada" : "Importação concluída"} · ${added === 1 ? "1 adicionado" : `${added} adicionados`}</strong>
        <button type="button" class="btn-ghost btn-sm" id="dspico-import-dismiss">Fechar</button></div>
      <ul class="pdx-import-list" aria-label="Resultado da importação">${items
        .map(
          (i) => `<li><span class="truncate" title="${escapeHtml(i.rel || i.name)}">${escapeHtml(i.name)}</span>
            <span class="${i.status === "added" ? "text-ok" : i.status === "failed" ? "text-danger" : "text-fg-mute"}">${escapeHtml(
              (LABEL[i.status] || i.status) + (i.status === "added" ? COVER[i.cover] || "" : "") + (i.error ? ` (${i.error})` : "")
            )}</span></li>`
        )
        .join("")}</ul>`;
    box.querySelector("#dspico-import-dismiss").onclick = () => showImportResults([]);
  }

  async function openDspicoDupesSheet() {
    const m = mount();
    if (!m) {
      alert("Selecione um cartão SD primeiro.");
      return;
    }
    if (typeof busy !== "undefined" && busy) {
      appendLog("Aguarde a operação em andamento terminar.", "warn");
      return;
    }
    setBusy(true);
    try {
      const api = getApi() || (await waitForApi());
      const data = await api.find_duplicate_dspico_games(m);
      if (!data || !data.success) {
        appendLog(
          (data && data.error) || "Falha ao procurar duplicatas.",
          "error"
        );
        return;
      }
      const groups = data.groups || [];
      if (!groups.length) {
        appendLog("Não há jogos duplicados em Games/ ou ROMs/.", "info");
        alert("Não há jogos duplicados no cartão.");
        return;
      }
      ensureDspicoSheets();
      dupesMount = m;
      const list = document.getElementById("dspico-dupes-list");
      const count = document.getElementById("dspico-dupes-count");
      if (count) {
        count.textContent =
          groups.length === 1
            ? "1 grupo encontrado. Escolha qual manter ou mantenha ambos."
            : `${groups.length} grupos encontrados. Escolha qual manter ou mantenha ambos.`;
      }
      if (list) {
        list.innerHTML = groups
          .map((g, gi) => {
            const label = escapeHtml(g.label || g.key || "Grupo");
            const isVariant = g.kind === "variant";
            const kindNote = isVariant
              ? `<p class="rom-x-dupe-group-sub text-warn">Arquivos diferentes com o mesmo código do jogo (pode ser tradução, hack ou revisão).</p>`
              : `<p class="rom-x-dupe-group-sub">Cópias idênticas (mesmo SHA-256).</p>`;
            const items = g.items || [];
            const radios = items
              .map((it, ii) => {
                const rel = escapeHtml(it.rel_path || "");
                const scope = it.scope === "retro" ? "retro" : "games";
                const prefix = scope === "retro" ? "/" : "Games/";
                const fname = escapeHtml(it.filename || it.name || rel);
                const saveBadge = it.has_save
                  ? ` <span class="badge badge--warn">Tem save</span>`
                  : "";
                const checked = !isVariant && ii === 0 ? " checked" : "";
                const val = escapeHtml(`${scope}:${it.rel_path || ""}`);
                return (
                  `<label><input type="radio" name="dspico-dupe-${gi}" value="${val}" data-has-save="${
                    it.has_save ? "1" : "0"
                  }"${checked}>` +
                  `<span>${fname}${saveBadge}<br><code>${prefix}${rel}</code>` +
                  (it.size_label
                    ? ` · ${escapeHtml(it.size_label)}`
                    : "") +
                  `</span></label>`
                );
              })
              .join("");
            return (
              `<div class="rom-x-dupe-group" data-idx="${gi}">` +
              `<p class="rom-x-dupe-group-title">${label}</p>` +
              kindNote +
              `<div class="rom-x-dupe-choices">` +
              radios +
              `<label><input type="radio" name="dspico-dupe-${gi}" value="__keep_both__"${
                isVariant ? " checked" : ""
              }>` +
              `<span>Manter ambos</span></label>` +
              `</div></div>`
            );
          })
          .join("");
      }
      const okBtn = document.getElementById("dspico-dupes-ok");
      const cancelBtn = document.getElementById("dspico-dupes-cancel");
      if (okBtn) okBtn.onclick = () => confirmDspicoDupes();
      if (cancelBtn) {
        cancelBtn.onclick = () => closeDspicoOverlay("dspico-dupes-sheet");
      }
      openDspicoOverlay("dspico-dupes-sheet");
    } catch (e) {
      appendLog(e.message || String(e), "error");
    } finally {
      setBusy(false);
    }
  }

  async function confirmDspicoDupes() {
    const m = mount();
    const list = document.getElementById("dspico-dupes-list");
    if (!m || !list) {
      closeDspicoOverlay("dspico-dupes-sheet");
      return;
    }
    if (dupesMount && m !== dupesMount) {
      closeDspicoOverlay("dspico-dupes-sheet");
      appendLog("O cartão selecionado mudou. Operação abortada.", "warn");
      return;
    }
    const toDeleteGames = [];
    const toDeleteRetro = [];
    let deletingWithSaves = 0;
    list.querySelectorAll(".rom-x-dupe-group").forEach((group) => {
      const idx = group.getAttribute("data-idx");
      if (idx == null) return;
      const sel = group.querySelector(
        `input[name="dspico-dupe-${idx}"]:checked`
      );
      const keep = sel && sel.value;
      if (!keep || keep === "__keep_both__") return;
      group
        .querySelectorAll(`input[name="dspico-dupe-${idx}"]`)
        .forEach((inp) => {
          if (
            !inp.value ||
            inp.value === "__keep_both__" ||
            inp.value === keep
          ) {
            return;
          }
          if (inp.getAttribute("data-has-save") === "1") deletingWithSaves += 1;
          if (inp.value.startsWith("games:")) {
            toDeleteGames.push(inp.value.slice("games:".length));
          } else if (inp.value.startsWith("retro:")) {
            toDeleteRetro.push(inp.value.slice("retro:".length));
          }
        });
    });

    closeDspicoOverlay("dspico-dupes-sheet");
    if (!toDeleteGames.length && !toDeleteRetro.length) {
      appendLog("Nenhuma duplicata removida (manteve ambos).", "info");
      return;
    }
    const total = toDeleteGames.length + toDeleteRetro.length;
    const saveWarn = deletingWithSaves
      ? `\n\nAtenção: ${
          deletingWithSaves === 1
            ? "1 arquivo marcado para remoção tem save associado"
            : `${deletingWithSaves} arquivos marcados para remoção têm saves associados`
        }. Confirme que deseja apagar esta cópia.`
      : "";
    if (
      !confirm(
        `${
          total === 1
            ? "Apagar 1 arquivo duplicado?"
            : `Apagar ${total} arquivos duplicados?`
        }${saveWarn}`
      )
    ) {
      return;
    }

    setBusy(true);
    appendLog(`Removendo ${total} duplicata(s)…`, "info");
    try {
      const api = getApi() || (await waitForApi());
      const res = await api.delete_dspico_games(m, toDeleteGames, toDeleteRetro);
      if (res && res.success) {
        appendLog(res.message || "Duplicatas removidas.", "success");
        selectedRels.clear();
        if (window.R1K && R1K.cache) R1K.cache.invalidate(m);
      } else {
        appendLog((res && res.error) || "Falha ao remover duplicatas.", "error");
      }
    } catch (e) {
      appendLog(e.message || String(e), "error");
    } finally {
      setBusy(false);
      refresh();
    }
  }

  function onNativeDrop(paths) {
    if (!(window.R1K && R1K.shell)) return;
    if (R1K.shell.current() !== "dspico") {
      R1K.shell.go("dspico", "biblioteca");
    } else if (section !== "biblioteca") {
      setSection("biblioteca");
    }
    if (typeof RouteDex !== "undefined" && RouteDex.showTab) RouteDex.showTab("library");
    importPaths(paths);
  }

  async function renderEmulators(gen, m) {
    const el = document.getElementById("dspico-section-emulators");
    if (!el) return;
    if (!m) {
      el.innerHTML = needDriveHtml();
      return;
    }
    el.innerHTML = `<section class="panel p-5"><p class="text-fg-mute text-[12px]">Carregando catálogo…</p></section>`;
    try {
      const api = getApi() || (await waitForApi());
      const data = await api.list_dspico_emulators(m || "");
      if (gen !== renderGen) return;
      if (!(data && data.success)) {
        el.innerHTML = `<section class="panel p-5"><p class="text-danger text-[12px]">${escapeHtml(
          (data && data.error) || "Falha ao listar emuladores."
        )}</p></section>`;
        return;
      }
      const emus = data.emulators || [];
      const cats = data.categories || [];
      const available = emus.filter((e) => e && e.available);
      const byCat = {};
      for (const e of available) {
        const c = e.category || "misc";
        (byCat[c] = byCat[c] || []).push(e);
      }

      const catBlocks = cats
        .map((cat) => {
          const list = byCat[cat.id] || [];
          if (!list.length) return "";
          const rows = list
            .map((e) => {
              const modeBadge =
                e.install_mode === "manual"
                  ? `<span class="text-[10px] text-warn ml-1">manual</span>`
                  : `<span class="text-[10px] text-fg-mute ml-1">argv</span>`;
              const installedBadge = e.installed
                ? `<span class="text-[10px] text-accent-fg ml-1">Instalado</span>`
                : "";
              const notes = e.bios_notes
                ? `<p class="text-[11px] text-fg-mute mt-0.5 leading-snug">${escapeHtml(
                    e.bios_notes
                  )}</p>`
                : "";
              return `
              <label class="flex gap-2 items-start py-1.5 px-2 rounded hover:bg-surface-2 cursor-pointer">
                <input type="checkbox" class="dspico-emu-cb mt-1" value="${escapeHtml(
                  e.id
                )}" data-popular="${e.popular ? "1" : "0"}" data-installed="${
                e.installed ? "1" : "0"
              }" ${e.installed ? "checked" : ""}>
                <span class="min-w-0">
                  <span class="text-[13px] text-fg font-medium">${escapeHtml(
                    e.label
                  )}</span>${modeBadge}${installedBadge}
                  ${notes}
                </span>
              </label>`;
            })
            .join("");
          return `
            <div class="space-y-1">
              <h4 class="text-[12px] font-semibold text-fg-soft uppercase tracking-wide">${escapeHtml(
                cat.label
              )}</h4>
              <div class="border border-line rounded-lg divide-y divide-line/60">${rows}</div>
            </div>`;
        })
        .join("");

      el.innerHTML = `
        <section class="panel p-5 space-y-4">
          <div>
            <h3 class="section-label">Emuladores (Pico-Launcher)</h3>
            <p class="text-[12px] text-fg-mute mt-1 leading-relaxed">
              Copia NDS para <code>/_pico/emulators/</code> (ou <code>/Emulators/</code> se manual),
              cria <code>/ROMs/…</code> e configura <code>fileAssociations</code>.
              Jogos NDS/DSi ficam em <code>Games/</code>. O app não baixa BIOS: se um emulador pedir, copie a do seu próprio console.
              Se escolher GBARunner3 e 2, só o 3 fica associado a <code>.gba</code>.
            </p>
          </div>
          ${
            available.length
              ? catBlocks
              : `<div class="note note--warn">Nenhum emulador disponível nesta versão do app.</div>`
          }
          <label class="flex items-center gap-2 text-[12px] text-fg-soft cursor-pointer">
            <input type="checkbox" id="dspico-emu-reinstall">
            <span>Reinstalar também os emuladores já instalados</span>
          </label>
          <div class="sticky-actions">
            <span class="sticky-actions-note" id="dspico-emu-count">Nenhum selecionado</span>
            <button type="button" class="btn-ghost !text-[11px]" id="dspico-emu-popular">Selecionar populares</button>
            <button type="button" class="btn-ghost !text-[11px]" id="dspico-emu-clear">Limpar</button>
            <button type="button" class="btn-primary" id="dspico-emu-install" ${
              available.length ? "" : "disabled"
            }>Instalar selecionados</button>
          </div>
          <div id="dspico-emu-result" class="text-[12px] text-fg-mute hidden"></div>
        </section>`;

      const popularBtn = document.getElementById("dspico-emu-popular");
      const clearBtn = document.getElementById("dspico-emu-clear");
      const installBtn = document.getElementById("dspico-emu-install");
      const reinstallCb = document.getElementById("dspico-emu-reinstall");
      const countEl = document.getElementById("dspico-emu-count");
      const selectedIds = () => {
        const includeInstalled = !!(reinstallCb && reinstallCb.checked);
        return Array.from(el.querySelectorAll(".dspico-emu-cb:checked"))
          .filter((cb) => includeInstalled || cb.getAttribute("data-installed") !== "1")
          .map((cb) => cb.value);
      };
      const syncCount = () => {
        const n = selectedIds().length;
        if (countEl) {
          countEl.textContent = n
            ? `${n} ${n === 1 ? "selecionado" : "selecionados"}`
            : "Nenhum novo selecionado";
        }
      };
      el.querySelectorAll(".dspico-emu-cb").forEach((cb) => cb.addEventListener("change", syncCount));
      if (reinstallCb) reinstallCb.addEventListener("change", syncCount);
      syncCount();

      if (popularBtn) {
        popularBtn.onclick = () => {
          el.querySelectorAll(".dspico-emu-cb").forEach((cb) => {
            cb.checked = cb.getAttribute("data-popular") === "1";
          });
          syncCount();
        };
      }
      if (clearBtn) {
        clearBtn.onclick = () => {
          el.querySelectorAll(".dspico-emu-cb").forEach((cb) => {
            cb.checked = false;
          });
          syncCount();
        };
      }
      if (installBtn) {
        installBtn.onclick = async () => {
          const ids = selectedIds();
          if (!ids.length) {
            alert(
              "Selecione pelo menos um emulador novo (ou marque «Reinstalar também os emuladores já instalados»)."
            );
            return;
          }
          if (
            !confirm(
              `Instalar ${ids.length === 1 ? "1 emulador" : `${ids.length} emuladores`} no microSD?\n\n` +
                "Download com SHA-256 e criação de pastas /ROMs/. Configurações já existentes no cartão serão preservadas."
            )
          ) {
            return;
          }
          setBusy(true);
          const resultEl = document.getElementById("dspico-emu-result");
          try {
            const res = await api.install_dspico_emulators(m, ids, false);
            if (gen !== renderGen) return;
            if (res && res.success) {
              appendLog(res.message || "Emuladores instalados.", "success");
              const hints = (res.bios_hints || []).join("\n");
              if (resultEl) {
                resultEl.classList.remove("hidden");
                resultEl.innerHTML = `<div class="note note--ok space-y-1">
                  <p>${escapeHtml(res.message || "OK")}</p>
                  ${
                    hints
                      ? `<p class="text-[11px] whitespace-pre-wrap">${escapeHtml(
                          hints
                        )}</p>`
                      : ""
                  }
                </div>`;
              }
              // Re-render para marcar instalados
              await renderEmulators(gen, m);
            } else {
              appendLog((res && res.error) || "Falha", "error");
              if (resultEl) {
                resultEl.classList.remove("hidden");
                resultEl.innerHTML = `<div class="note note--warn">${escapeHtml(
                  (res && res.error) || "Falha"
                )}</div>`;
              }
            }
          } catch (e) {
            appendLog(e.message || String(e), "error");
          } finally {
            setBusy(false);
          }
        };
      }
    } catch (e) {
      if (gen !== renderGen) return;
      el.innerHTML = `<section class="panel p-5"><p class="text-danger text-[12px]">${escapeHtml(
        e.message || String(e)
      )}</p></section>`;
    }
  }

  let emuNand = null; // nand.bin escolhido; sobrevive à releitura do cartão

  /** Aba EmuNAND: estado dos arquivos, nand.bin do usuário e BIOS do DS. */
  async function renderEmunand(gen, m) {
    const el = document.getElementById("dspico-section-emunand");
    if (!el) return;
    el.innerHTML = '<section class="panel p-5"><p class="text-[12px] text-fg-mute">Lendo o cartão…</p></section>';
    const data = await R1K.cache.getDspico(m);
    if (gen !== renderGen || !el.isConnected) return;
    if (!(data && data.success)) {
      el.innerHTML = `<section class="panel p-5"><p class="text-[12px] text-danger">${escapeHtml(
        (data && data.error) || "Não foi possível ler o cartão."
      )}</p></section>`;
      return;
    }
    lastInspect = data;
    const files = data.files || {};
    const emu = data.emunand || {};
    const row = (ok, name, what) =>
      `<li class="state-row text-[13px] ${ok ? "text-ok" : "text-fg-mute"}">${stateIcon(!!ok)} <span><code>${name}</code> ${what}</span></li>`;
    el.innerHTML = `
      <section class="panel p-5 space-y-4">
        <div>
          <h3 class="section-label">Arquivos do seu DSi</h3>
          <p class="text-[12px] text-fg-mute mt-1 leading-relaxed">
            Para abrir DSiWare pelo cartucho, o Pico Loader usa no microSD os arquivos do sistema do seu DSi. O app tira todos do seu <code>nand.bin</code>, sem alterar esse arquivo nem o console.
          </p>
        </div>
        <ul class="space-y-1">
          ${row(emu.sys, "sys/", "ajustes do sistema")}
          ${row(files.twl_font, "sys/TWLFontTable.dat", "fonte")}
          ${row(emu.shared1, "shared1/", "dados compartilhados")}
          ${row(emu.shared2_0000, "shared2/0000", "área de som")}
          ${row(emu.photo, "photo/", "fotos")}
        </ul>
        ${data.markers_ok ? "" : '<div class="note note--warn">Este cartão ainda não tem o pacote do DSPico. Instale-o antes na aba Cartão e Saúde.</div>'}
        <div id="dspico-emunand-nand"></div>
        <div class="flex flex-col sm:flex-row gap-2 flex-wrap">
          <button type="button" class="btn-primary" id="dspico-emunand-go" disabled>Preparar EmuNAND</button>
          <button type="button" class="btn-ghost" id="dspico-emunand-guide">Abrir guia passo a passo</button>
        </div>
        <details class="gloss">
          <summary>Não tenho o nand.bin</summary>
          <div class="gloss-body space-y-2">
            <p>A cópia é feita no próprio DSi, pelas etapas 1 a 4 do cartão do DSi.</p>
            <button type="button" class="btn-ghost btn-sm" onclick="R1K.shell.go('dsi','preparar')">Abrir DSi · Cartão SD</button>
            <p>Se você só tem a fonte do seu DSi, crie as pastas e importe o arquivo.</p>
            <button type="button" class="btn-ghost btn-sm" id="dspico-emunand-skel">Criar só as pastas</button>
            <button type="button" class="btn-ghost btn-sm" id="dspico-import-font">Importar TWLFontTable.dat…</button>
          </div>
        </details>
      </section>
      <section class="panel p-5 space-y-3">
        <h3 class="section-label">BIOS do Nintendo DS</h3>
        <p class="text-[12px] text-fg-mute leading-relaxed">
          DSiWare e jogos de DS com área segura cifrada pedem a BIOS ARM7 de um <strong>DS ou DS Lite</strong> (16 KB). A do DSi não serve. O arquivo precisa sair de um console seu: o app não baixa BIOS.
        </p>
        <ul>${row(files.biosnds7, "_pico/biosnds7.rom", files.biosnds7 ? "instalada" : "ausente")}</ul>
        <div class="flex flex-col sm:flex-row gap-2 flex-wrap">
          <button type="button" class="btn-ghost" id="dspico-bios-auto">Procurar no cartão e no computador</button>
          <button type="button" class="btn-ghost" id="dspico-import-bios">Escolher o arquivo…</button>
        </div>
      </section>`;
    const on = (id, fn) => {
      const b = el.querySelector(`#${id}`);
      if (b) b.onclick = () => fn(b);
    };
    const goBtn = el.querySelector("#dspico-emunand-go");
    const picker = R1K.cardActions.nandPicker(el.querySelector("#dspico-emunand-nand"), {
      selected: emuNand,
      onChange: (nand) => {
        emuNand = nand;
        goBtn.disabled = !nand || !data.markers_ok;
      },
    });
    // A gravação e o erro aparecem na Atividade; cancelar o diálogo não faz nada.
    const importFile = async (...args) => {
      const res = await R1K.cardActions.importOwnFile(...args);
      if (res && !res.success && res.error !== "cancelled") alert(R1K.cardActions.errorText(res, "Falha ao importar o arquivo."));
    };
    goBtn.onclick = () => {
      const nand = picker.selected();
      if (nand) runMountOp({ method: "setup_dspico_emunand", nandRef: nand.id, sourceBtn: goBtn });
    };
    on("dspico-emunand-guide", () => Wizard.openGoal("emunand"));
    on("dspico-emunand-skel", (b) => runMountOp({ method: "ensure_dspico_emunand", sourceBtn: b }));
    on("dspico-import-font", () => importFile("pick_dspico_font_file", "import_dspico_twl_font", "ensure_dspico_emunand"));
    on("dspico-bios-auto", (b) => runMountOp({ method: "import_dspico_bios", sourcePath: "auto", sourceBtn: b }));
    on("dspico-import-bios", () => importFile("pick_dspico_bios_file", "import_dspico_bios"));
    picker.search();
  }

  async function renderSettings(gen, m) {
    const el = document.getElementById("dspico-section-settings");
    if (!el) return;
    if (!m) {
      el.innerHTML = needDriveHtml();
      return;
    }
    el.innerHTML = `<section class="panel p-5"><p class="text-fg-mute text-[12px]">Lendo settings…</p></section>`;
    try {
      const api = getApi() || (await waitForApi());
      const data = await api.get_dspico_settings(m);
      if (gen !== renderGen) return;
      if (!(data && data.success)) {
        el.innerHTML = `<section class="panel p-5"><p class="text-danger text-[12px]">${escapeHtml(
          (data && data.error) || "Falha"
        )}</p></section>`;
        return;
      }
      const s = data.settings || {};
      const layouts = data.layouts || [
        "Horizontal",
        "Vertical",
        "BannerList",
        "Coverflow",
      ];
      const sorts = data.sort_modes || ["NameAscending", "NameDescending"];
      el.innerHTML = `
        <section class="panel p-5 space-y-4">
          <div>
            <h3 class="section-label">Pico Launcher: settings.json</h3>
            <p class="text-[12px] text-fg-mute mt-1">Arquivo <code>/_pico/settings.json</code> (chaves documentadas no Usage oficial).</p>
          </div>
          <div class="flex items-center justify-between gap-2 text-[12px] rounded border border-line px-3 py-2">
            <div>
              <span class="text-fg-mute">Tema em uso:</span>
              <span id="dspico-active-theme-badge" class="badge badge--accent ml-1.5">${escapeHtml(
                s.theme || "padrão"
              )}</span>
            </div>
            <span class="text-[11px] text-fg-mute">Altere na seção Temas do launcher logo abaixo</span>
          </div>
          <label class="block text-[12px]">
            <span class="text-fg-mute">Layout do navegador de jogos</span>
            <select id="dspico-set-layout" class="field-select w-full mt-1">
              ${layouts
                .map(
                  (l) =>
                    `<option value="${escapeHtml(l)}" ${
                      s.romBrowserLayout === l ? "selected" : ""
                    }>${escapeHtml(l)}</option>`
                )
                .join("")}
            </select>
          </label>
          <label class="block text-[12px]">
            <span class="text-fg-mute">Ordenação</span>
            <select id="dspico-set-sort" class="field-select w-full mt-1">
              ${sorts
                .map(
                  (l) =>
                    `<option value="${escapeHtml(l)}" ${
                      s.romBrowserSortMode === l ? "selected" : ""
                    }>${escapeHtml(l)}</option>`
                )
                .join("")}
            </select>
          </label>
          <label class="block text-[12px]">
            <span class="text-fg-mute">Idioma</span>
            <input id="dspico-set-lang" class="field-select w-full mt-1" value="${escapeHtml(
              s.language || "english"
            )}">
          </label>
          <button type="button" class="btn-primary" id="dspico-save-settings">Salvar configurações</button>
        </section>`;
      document.getElementById("dspico-save-settings").onclick = async () => {
        const patch = {
          romBrowserLayout: document.getElementById("dspico-set-layout").value,
          romBrowserSortMode: document.getElementById("dspico-set-sort").value,
          language: document.getElementById("dspico-set-lang").value.trim() || "english",
        };
        setBusy(true);
        try {
          const res = await api.set_dspico_settings(m, patch);
          if (res && res.success) appendLog(res.message, "success");
          else appendLog((res && res.error) || "Falha", "error");
        } finally {
          setBusy(false);
          refresh();
        }
      };
    } catch (e) {
      if (gen !== renderGen) return;
      el.innerHTML = `<section class="panel p-5"><p class="text-danger text-[12px]">${escapeHtml(
        e.message || String(e)
      )}</p></section>`;
    }
  }

  async function renderFirmware(gen, m) {
    const el = document.getElementById("dspico-section-firmware");
    if (!el || !foldIsOpen(el)) return;
    // Firmware não precisa do SD selecionado, mas mostramos contexto
    el.innerHTML = `<section class="panel p-5"><p class="text-fg-mute text-[12px]">Procurando RPI-RP2…</p></section>`;
    try {
      const api = getApi() || (await waitForApi());
      const data = await api.list_rp2_volumes();
      if (gen !== renderGen) return;
      const ready = !!(data && data.firmware_uf2_ready);
      const vols = (data && data.volumes) || [];
      let links = {};
      try {
        const lr = await api.get_dspico_official_links();
        links = (lr && lr.links) || {};
      } catch (_e) {
        /* ignore */
      }

      const volOptions = vols.length
        ? vols
            .map(
              (v) =>
                `<option value="${escapeHtml(v.mount_path)}">${escapeHtml(
                  v.name
                )} — ${escapeHtml(v.mount_path)}</option>`
            )
            .join("")
        : '<option value="">Nenhum volume RPI-RP2 detectado</option>';

      el.innerHTML = `
        <section class="panel p-5 space-y-4">
          <div>
            <h3 class="section-label">Firmware do cartucho (RP2040)</h3>
            <p class="text-[12px] text-fg-mute mt-1 leading-relaxed">
              O firmware <strong>não</strong> vai no microSD. Em BOOTSEL aparece o volume
              <code>RPI-RP2</code>. Este botão só grava o <code>.uf2</code> publicado por
              <code>LNH-team/dspico-firmware</code> e conferido por SHA-256. O build híbrido usado no ntrboot do 3DS fica na tela
              <button type="button" class="text-accent-fg font-medium" onclick="R1K.shell.navigate('n3ds')">Nintendo 3DS</button>.
            </p>
          </div>
          <ol class="guide-list list-decimal text-[12px] text-fg-soft space-y-1">
            <li>Retire o microSD do cartucho (ou use BOOTSEL se o firmware já estiver instalado).</li>
            <li>Conecte o DSPico ao PC por USB até aparecer <code>RPI-RP2</code>.</li>
            <li>Atualize a lista abaixo e grave o UF2 oficial (quando o LNH team o publicar).</li>
          </ol>
          <div class="note ${ready ? "note--ok" : "note--warn"}">
            ${
              ready
                ? "Firmware oficial disponível. O app baixa e confere antes de gravar."
                : "O LNH team <strong>não publica</strong> o firmware oficial pronto; é preciso compilar pelo GUIDE. A gravação fica desativada até existir um arquivo oficial."
            }
          </div>
          <div class="flex flex-col sm:flex-row gap-2 items-stretch sm:items-end">
            <label class="flex-1 text-[12px]">
              <span class="text-fg-mute">Volume RPI-RP2</span>
              <select id="dspico-rp2-select" class="field-select w-full mt-1">${volOptions}</select>
            </label>
            <button type="button" class="btn-ghost" id="dspico-rp2-refresh">Procurar RPI-RP2</button>
          </div>
          <button type="button" class="btn-primary" id="dspico-flash-uf2" ${
            ready && vols.length ? "" : "disabled"
          }>Baixar e gravar UF2 oficial</button>
          ${linksHtml(links)}
        </section>`;
      bindLinkButtons(el);
      document.getElementById("dspico-rp2-refresh").onclick = () => refresh();
      const flash = document.getElementById("dspico-flash-uf2");
      if (flash) {
        flash.onclick = async () => {
          const sel = document.getElementById("dspico-rp2-select");
          const path = sel && sel.value;
          if (!path) {
            alert("Nenhum volume RPI-RP2 selecionado.");
            return;
          }
          if (
            !confirm(
              "Gravar o firmware DSPico oficial no cartucho?\n\n" +
                "O app baixa o arquivo de LNH-team/dspico-firmware e confere o SHA-256 antes de gravar."
            )
          ) {
            return;
          }
          setBusy(true);
          try {
            const res = await api.flash_dspico_firmware(path);
            if (res && res.success) appendLog(res.message, "success");
            else appendLog((res && res.error) || "Falha", "error");
          } finally {
            setBusy(false);
            refresh();
          }
        };
      }
    } catch (e) {
      if (gen !== renderGen) return;
      el.innerHTML = `<section class="panel p-5"><p class="text-danger text-[12px]">${escapeHtml(
        e.message || String(e)
      )}</p></section>`;
    }
  }

  return {
    enter,
    leave,
    refresh,
    setSection,
    selectSection,
    onDrivesUpdated,
    renderFoldersInto,
    onNativeDrop,
    addGames,
    openDupes: openDspicoDupesSheet,
    importPaths,
    openArtPanel,
    runDspicoArtworkBatch,
  };
})();
