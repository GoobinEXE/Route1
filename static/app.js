let currentDrives = [];
let selectedDrive = null;
let lastLogIndex = 0;
let apiReady = false;
let busy = false;
/** Soft busy: spinner/CTA sem bloquear tabs nem Atualizar (leituras / UI leve). */
let softBusy = false;
let logPollTimer = null;
let logPollInFlight = false;
let fetchDrivesInFlight = false;
let activeActionBtn = null;
let activeActionLabel = null;
/** MutationObserver ativo enquanto há operação (ver setBusy). */
let busyObserver = null;
let aboutLoadInFlight = false;
let homebrewCatalog = null;
let homebrewCatalogLoadInFlight = false;
let homebrewCategory = "all";

const LOG_DOM_MAX = 500;

const ACTION_MAP = {
  "setup-nand-dump": "setup_nand_dump",
  "setup-unlaunch": "setup_unlaunch",
  "update-twilight": "update_twilight",
  "setup-r4": "setup_r4",
  "setup-gei": "setup_gei",
  "setup-gei-akmenu": "setup_gei_akmenu",
  "setup-dspico": "setup_dspico",
  "setup-hiya": "setup_hiya",
  "organize-roms": "organize_roms",
  backup: "backup",
  "clean-sd": "clean_sd",
  "format-sd": "format_sd",
  "quarantine-dcim": "quarantine_dcim",
  "sd-report": "sd_report",
  "install-cheats": "install_cheats",
  "copy-nand": "copy_nand_backup",
};

/** Vista atual da shell (home | guide | dspico | emunand | dsi | n3ds | flashcards | maintenance | settings). */
function currentView() {
  return window.R1K && R1K.shell && R1K.shell.current ? R1K.shell.current() : "home";
}

/** Só considera pronta quando a bridge tem métodos (api começa como {}). */
function getApi() {
  const api = window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  return api && typeof api.get_disks === "function" ? api : null;
}

function waitForApi(timeoutMs = 10000) {
  return new Promise((resolve, reject) => {
    const existing = getApi();
    if (existing) {
      apiReady = true;
      resolve(existing);
      return;
    }

    const started = Date.now();
    const onReady = () => {
      const api = getApi();
      if (api) {
        apiReady = true;
        window.removeEventListener("pywebviewready", onReady);
        resolve(api);
      }
    };
    window.addEventListener("pywebviewready", onReady);

    const poll = setInterval(() => {
      const api = getApi();
      if (api) {
        clearInterval(poll);
        window.removeEventListener("pywebviewready", onReady);
        apiReady = true;
        resolve(api);
      } else if (Date.now() - started > timeoutMs) {
        clearInterval(poll);
        window.removeEventListener("pywebviewready", onReady);
        reject(new Error("API do app não ficou disponível a tempo."));
      }
    }, 50);
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  if (window.R1K && R1K.events) {
    R1K.events.on("log", (p) => {
      if (p && p.message) appendLog(p.message, p.level || "info");
    });
    R1K.events.on("busy", (p) => {
      if (p && typeof p.busy === "boolean") {
        setBusy(!!p.busy);
        if (p.busy) {
          showBusyOpProgress(p);
        }
      }
    });
    R1K.events.on("progress", (p) => {
      updateOpProgress(p);
    });
  }

  try {
    await waitForApi();
    fetchDrives();
    // Fallback curto; push via web_events substitui o polling contínuo.
    startLogPolling();
    setTimeout(() => {
      if (window.R1K && R1K.events && logPollTimer) {
        clearInterval(logPollTimer);
        logPollTimer = null;
      }
    }, 2500);
    if (typeof Wizard !== "undefined" && Wizard.init) {
      Wizard.init();
    }
  } catch (err) {
    appendLog(`Falha ao iniciar bridge: ${err.message}`, "error");
  }
});

function stripLogDecorators(msg) {
  return String(msg)
    .replace(/[✅❌⚠️🎉💾🎮ℹ️🔍]/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();
}

function appendLog(msg, type = "info") {
  const containers = [document.getElementById("log-container")].filter(Boolean);

  const raw = String(msg ?? "");
  const clean = stripLogDecorators(raw);
  const time = new Date().toLocaleTimeString();
  let color = "text-fg-soft";
  if (type === "success" || raw.includes("✅") || raw.includes("🎉")) color = "text-ok";
  if (type === "error" || raw.includes("❌") || /erro/i.test(raw)) color = "text-danger";
  if (type === "warn" || raw.includes("⚠️")) color = "text-warn";
  if (raw.includes("===")) color = "text-accent-fg font-medium mt-2";

  containers.forEach((container) => {
    const div = document.createElement("div");
    div.className = `${color} leading-relaxed`;
    div.innerHTML = `<span class="text-fg-mute/70 mr-2">[${time}]</span>${escapeHtml(clean)}`;
    container.appendChild(div);
    while (container.childElementCount > LOG_DOM_MAX) {
      container.removeChild(container.firstElementChild);
    }
    container.scrollTop = container.scrollHeight;
  });
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function clearLogs() {
  const log = document.getElementById("log-container");
  if (log) log.innerHTML = '<div class="text-fg-mute">Atividade limpa.</div>';
  lastLogIndex = 0;
  try {
    const api = getApi();
    if (api) await api.clear_logs();
  } catch (e) {}
}

function setDriveStatus(hasDrive) {
  document.querySelectorAll("#drive-status-dot").forEach((dot) => {
    dot.classList.toggle("status-dot--live", !!hasDrive);
    dot.classList.toggle("status-dot--idle", !hasDrive);
  });
}

function actionButtons() {
  return Array.from(
    document.querySelectorAll(
      "button.btn-primary, button.btn-secondary, button.util-btn, button.action-row, #btn-refresh, .wizard-cta, .mode-tab, .adv-tab, .hb-install-btn"
    )
  );
}

function isHardBusy() {
  return !!busy && !softBusy;
}

/** Botão em que uma etapa mexeu durante a operação sai da trava: a regra dela vence. */
function releaseTouchedButtons(records) {
  (records || []).forEach((r) => {
    if (r.target && r.target.dataset) delete r.target.dataset.busyLocked;
  });
}

/** Vigia `disabled` só durante a operação; as mudanças do próprio setBusy não contam. */
function watchStepRules() {
  if (!busy) {
    if (busyObserver) busyObserver.disconnect();
    busyObserver = null;
  } else if (busyObserver) {
    busyObserver.takeRecords();
  } else if (typeof MutationObserver === "function") {
    busyObserver = new MutationObserver(releaseTouchedButtons);
    busyObserver.observe(document.body, {
      subtree: true,
      attributes: true,
      attributeFilter: ["disabled"],
    });
  }
}

function restoreActionLabel() {
  if (activeActionBtn && activeActionLabel != null) {
    activeActionBtn.innerHTML = activeActionLabel;
  }
  activeActionBtn = null;
  activeActionLabel = null;
}

function setBusy(isBusy, sourceBtn, options) {
  const soft = !!(options && options.soft);
  const opHint = options && options.op ? String(options.op) : "";
  const labelHint =
    options && options.label ? String(options.label) : "Iniciando…";
  busy = !!isBusy;
  softBusy = busy && soft;
  if (busyObserver) releaseTouchedButtons(busyObserver.takeRecords());
  actionButtons().forEach((btn) => {
    const isNavTab =
      btn.classList.contains("mode-tab") || btn.classList.contains("adv-tab");
    // Soft busy: tabs + Atualizar continuam usáveis (USB MSC / listagens).
    const keepUsable = softBusy && (isNavTab || btn.id === "btn-refresh");
    if (busy && !keepUsable) {
      // Só marca quem estava habilitado: os demais seguem a regra da própria etapa.
      if (!btn.disabled) {
        btn.dataset.busyLocked = "1";
        btn.disabled = true;
      }
      btn.classList.add("opacity-50", "pointer-events-none");
      return;
    }
    if (btn.dataset.busyLocked) {
      delete btn.dataset.busyLocked;
      btn.disabled = false;
    }
    btn.classList.remove("opacity-50", "pointer-events-none");
  });
  watchStepRules();

  if (!busy) {
    restoreActionLabel();
  } else if (sourceBtn && sourceBtn !== activeActionBtn) {
    restoreActionLabel();
    activeActionBtn = sourceBtn;
    activeActionLabel = sourceBtn.innerHTML;
    sourceBtn.innerHTML =
      '<span class="inline-flex items-center gap-2"><span class="spinning-dot" aria-hidden="true"></span> Em andamento…</span>';
  }

  if (busy) {
    showBusyOpProgress({
      busy: true,
      op: opHint,
      label: labelHint,
    });
  } else {
    hideOpProgress();
  }

  scheduleLogPolling();
  scheduleProgressPolling();
  if (typeof RomExplorer !== "undefined" && RomExplorer.updateRemoveBtn) {
    RomExplorer.updateRemoveBtn();
  }
  if (typeof Wizard !== "undefined" && Wizard.onBusyChange) {
    Wizard.onBusyChange(busy);
  }
  if (window.R1K && R1K.n3ds) R1K.n3ds.onBusyChange();
}

const _OP_LABELS_PT = {
  dspico_import_games: "Importar jogos",
  dspico_artwork_batch: "Capas DSPico",
  twilight_artwork_batch: "Capas TWiLight",
  generate_twilight_artwork_batch: "Capas TWiLight",
  dspico_organize: "Organizar DSPico",
  organize_dspico: "Organizar DSPico",
  import_roms: "Importar ROMs",
  library_fetch: "Copiar da biblioteca",
  organize_roms: "Organizar ROMs",
  setup_dspico: "Preparar DSPico",
  setup_r4: "Kernel R4",
  setup_gei: "Kernel GEi",
  setup_gei_akmenu: "AKMenu-Next (GEi)",
  setup_nand_dump: "Passo 1 (dump)",
  setup_unlaunch: "Passo 2 (Unlaunch)",
  update_twilight: "Atualizar TWiLight Menu++",
  setup_hiya: "hiyaCFW",
  setup_dspico_emunand: "EmuNAND do DSPico",
  install_dumptool: "dumpTool",
  eject_card: "Ejetar cartão",
  prepare_n3ds_sd: "Preparar SD do 3DS",
  install_n3ds_luma: "Luma3DS",
  prepare_n3ds_finalize: "Finalização do 3DS",
  copy_n3ds_backups: "Backups do 3DS",
  update_n3ds_component: "Atualizar o cartão do 3DS",
  backup_n3ds_folder: "Copiar a pasta Nintendo 3DS",
  import_n3ds_files: "Copiar arquivos para o 3DS",
  export_n3ds_screenshots: "Exportar capturas do 3DS",
  install_n3ds_twilight: "TWiLight Menu++ (3DS)",
  flash_n3ds_uf2: "Firmware do DSPico",
  format_sd: "Formatar cartão",
  backup_sd: "Backup do cartão",
  backup_drive: "Backup do cartão",
  backup: "Backup do cartão",
  download: "Baixar",
  cache_download: "Baixar",
};

function opLabelPt(op, fallback) {
  const key = String(op || "").trim();
  if (_OP_LABELS_PT[key]) return _OP_LABELS_PT[key];
  if (fallback) return String(fallback);
  return key ? key.replace(/_/g, " ") : "Operação";
}

function formatProgressBytes(n) {
  const v = Number(n);
  if (!Number.isFinite(v) || v < 0) return "";
  if (v < 1024) return `${Math.round(v)} B`;
  if (v < 1024 * 1024) return `${(v / 1024).toFixed(1)} KiB`;
  if (v < 1024 * 1024 * 1024) return `${(v / (1024 * 1024)).toFixed(1)} MiB`;
  return `${(v / (1024 * 1024 * 1024)).toFixed(2)} GiB`;
}

function formatProgressSpeed(payload) {
  const bps = Number(payload && payload.speed_bps);
  if (Number.isFinite(bps) && bps > 0) {
    if (bps < 1024) return `${Math.round(bps)} B/s`;
    if (bps < 1024 * 1024) return `${(bps / 1024).toFixed(1)} KiB/s`;
    return `${(bps / (1024 * 1024)).toFixed(1)} MiB/s`;
  }
  const ips = Number(payload && payload.speed_ips);
  if (Number.isFinite(ips) && ips > 0) {
    if (ips >= 10) return `${Math.round(ips)}/s`;
    return `${ips.toFixed(1)}/s`;
  }
  return "";
}

function formatProgressEta(sec) {
  const s = Math.max(0, Math.round(Number(sec)));
  if (!Number.isFinite(s)) return "";
  if (s < 60) return `~${s}s`;
  const m = Math.floor(s / 60);
  const r = s % 60;
  if (m < 60) return r ? `~${m}m ${r}s` : `~${m}m`;
  const h = Math.floor(m / 60);
  const rm = m % 60;
  return rm ? `~${h}h ${rm}m` : `~${h}h`;
}

const _CANCELLABLE_ARTWORK_OPS = {
  twilight_artwork_batch: true,
  dspico_artwork_batch: true,
  generate_twilight_artwork_batch: true,
  backup_n3ds_folder: true,
  export_n3ds_screenshots: true,
  import_n3ds_files: true,
};

function hideOpProgress() {
  const root = document.getElementById("r1k-op-progress");
  if (!root) return;
  root.classList.add("hidden");
  root.setAttribute("aria-hidden", "true");
  const bar = document.getElementById("r1k-op-progress-bar");
  if (bar) {
    bar.classList.remove("r1k-op-progress-bar--indeterminate");
    bar.style.width = "0%";
  }
  const cancelBtn = document.getElementById("r1k-op-progress-cancel");
  if (cancelBtn) {
    cancelBtn.classList.add("hidden");
    cancelBtn.disabled = false;
  }
}

async function cancelBusyOp() {
  const cancelBtn = document.getElementById("r1k-op-progress-cancel");
  if (cancelBtn) {
    cancelBtn.disabled = true;
    cancelBtn.textContent = "Cancelando…";
  }
  try {
    const api = typeof getApi === "function" ? getApi() : null;
    if (api && typeof api.cancel_op === "function") {
      await api.cancel_op();
    }
  } catch (e) {
    /* best-effort */
  }
}

function showBusyOpProgress(payload) {
  if (!payload || !payload.busy) return;
  updateOpProgress({
    op: payload.op || "",
    label: payload.label || "Iniciando…",
    done: false,
  });
}

function updateOpProgress(payload) {
  if (!payload || typeof payload !== "object") return;
  // Aceitar progresso mesmo se o evento busy ainda não chegou (race push/poll).

  const root = document.getElementById("r1k-op-progress");
  const bar = document.getElementById("r1k-op-progress-bar");
  const titleEl = document.getElementById("r1k-op-progress-title");
  const metricsEl = document.getElementById("r1k-op-progress-metrics");
  const labelEl = document.getElementById("r1k-op-progress-label");
  // Compat: HTML antigo só tinha count; HTML novo tem metrics.
  const countEl = document.getElementById("r1k-op-progress-count");
  if (!root || !bar || !labelEl) return;
  if (!metricsEl && !countEl) return;

  const op = payload.op || "";
  if (titleEl) titleEl.textContent = opLabelPt(op, payload.title);

  const total = Math.max(0, parseInt(payload.total, 10) || 0);
  const current = Math.max(0, parseInt(payload.current, 10) || 0);
  const bytesDone = Math.max(0, parseInt(payload.bytes_done, 10) || 0);
  const bytesTotal = Math.max(0, parseInt(payload.bytes_total, 10) || 0);
  let pct =
    payload.pct != null && payload.pct !== ""
      ? Math.max(0, Math.min(100, parseInt(payload.pct, 10) || 0))
      : null;
  if (pct == null) {
    if (bytesTotal > 0) {
      pct = Math.min(100, Math.round((bytesDone / bytesTotal) * 100));
    } else if (total > 0) {
      pct = Math.min(100, Math.round((current / total) * 100));
    }
  }
  if (payload.done && (total > 0 || bytesTotal > 0)) {
    pct = 100;
  }

  const parts = [];
  if (total > 0) {
    parts.push(`${payload.done ? total : current} / ${total}`);
  }
  if (pct != null) {
    parts.push(`${pct}%`);
  }
  if (bytesDone > 0 || bytesTotal > 0) {
    if (bytesTotal > 0) {
      parts.push(
        `${formatProgressBytes(bytesDone)} / ${formatProgressBytes(bytesTotal)}`
      );
    } else {
      parts.push(formatProgressBytes(bytesDone));
    }
  }
  if (!payload.done) {
    const speed = formatProgressSpeed(payload);
    if (speed) parts.push(speed);
    const eta = formatProgressEta(payload.eta_s);
    if (eta) parts.push(eta);
  } else if (parts.length === 0) {
    parts.push("Concluído");
  }

  const metricsText = parts.join(" · ");
  if (metricsEl) metricsEl.textContent = metricsText;
  if (countEl) countEl.textContent = metricsText || (payload.done ? "Concluído" : "…");
  labelEl.textContent = String(payload.label || (payload.done ? "Concluído" : "Processando…"));

  const determinate = pct != null;
  bar.classList.toggle("r1k-op-progress-bar--indeterminate", !determinate && !payload.done);
  if (determinate || payload.done) {
    bar.style.width = `${payload.done ? 100 : pct}%`;
  } else {
    bar.style.width = "36%";
  }

  const cancelBtn = document.getElementById("r1k-op-progress-cancel");
  if (cancelBtn) {
    const showCancel =
      !payload.done &&
      (payload.cancellable === true ||
        !!_CANCELLABLE_ARTWORK_OPS[op] ||
        !!_CANCELLABLE_ARTWORK_OPS[String(payload.op || "")]);
    cancelBtn.classList.toggle("hidden", !showCancel);
    if (payload.cancelling) {
      cancelBtn.disabled = true;
      cancelBtn.textContent = "Cancelando…";
    } else {
      cancelBtn.disabled = false;
      cancelBtn.textContent = "Cancelar";
    }
  }

  root.classList.remove("hidden");
  root.setAttribute("aria-hidden", "false");
}

let progressPollTimer = null;
let progressPollInFlight = false;

async function pollOpProgressOnce() {
  if (progressPollInFlight || !busy) return;
  const api = typeof getApi === "function" ? getApi() : null;
  if (!api || typeof api.get_op_progress !== "function") return;
  progressPollInFlight = true;
  try {
    const res = await api.get_op_progress();
    if (res && res.success && res.progress && typeof res.progress === "object") {
      updateOpProgress(res.progress);
    }
  } catch (e) {
    /* poll best-effort */
  } finally {
    progressPollInFlight = false;
  }
}

function scheduleProgressPolling() {
  if (progressPollTimer) {
    clearInterval(progressPollTimer);
    progressPollTimer = null;
  }
  if (!busy) return;
  // Fallback quando evaluate_js não chega durante a chamada API (comum no macOS).
  progressPollTimer = setInterval(pollOpProgressOnce, 400);
  pollOpProgressOnce();
}

function syncDriveSelects() {
  const selects = [document.getElementById("drive-select")].filter(Boolean);

  selects.forEach((select) => {
    const previous = select.value || (selectedDrive ? selectedDrive.mount_path : null);
    select.innerHTML = "";
    if (currentDrives.length === 0) {
      select.innerHTML =
        '<option value="">Nenhum cartão SD ou disco externo detectado</option>';
    } else {
      currentDrives.forEach((d) => {
        const opt = document.createElement("option");
        opt.value = d.mount_path;
        opt.textContent = `${d.name} · ${d.total_size_gb} GB · ${d.fs_type}`;
        select.appendChild(opt);
      });
      const keep = currentDrives.find((d) => d.mount_path === previous);
      const pick = keep || selectedDrive || currentDrives[0];
      if (pick) select.value = pick.mount_path;
    }
  });
}

async function fetchDrives(options) {
  const quiet = !!(options && options.quiet);
  // Hard busy bloqueia; soft busy e idle permitem (USB MSC a montar/desmontar).
  if (isHardBusy()) return;
  if (fetchDrivesInFlight) return;
  fetchDrivesInFlight = true;
  const refreshBtn = document.getElementById("btn-refresh");
  const refreshIcon = document.getElementById("refresh-icon");
  if (!quiet && refreshBtn) refreshBtn.classList.add("opacity-50", "pointer-events-none");
  if (!quiet && refreshIcon) refreshIcon.classList.add("spinning");

  try {
    const api = getApi() || (await waitForApi());
    const data = await api.get_disks();
    currentDrives = data && Array.isArray(data.drives) ? data.drives.filter(Boolean) : [];

    const previous = selectedDrive ? selectedDrive.mount_path : null;
    if (currentDrives.length === 0) {
      selectedDrive = null;
      setDriveStatus(false);
    } else {
      const keep = currentDrives.find((d) => d.mount_path === previous);
      // Sem escolha nesta sessão: o último cartão aberto (como a PicoDex), depois
      // um microSD com marcadores do DSPico.
      const last = lastDriveName();
      const remembered = last ? currentDrives.find((d) => d && d.name === last) : null;
      selectedDrive = keep || remembered || currentDrives.find((d) => d && d.dspico_likely) || currentDrives[0];
      setDriveStatus(true);
    }
    syncDriveSelects();
    if (window.R1K && R1K.n3ds && !(options && options.keepN3ds)) R1K.n3ds.onDrivesUpdated();
    if (window.R1K && R1K.shell) {
      R1K.shell.refreshRoleBadge();
      R1K.shell.updateHomeDrive();
    }
    if (typeof Wizard !== "undefined" && Wizard.onDrivesUpdated) {
      Wizard.onDrivesUpdated();
    }
    const nextMount = selectedDrive ? selectedDrive.mount_path : null;
    if (nextMount !== previous) {
      refreshActiveView(nextMount);
    } else if (currentView() === "dspico" && typeof Dspico !== "undefined" && Dspico.onDrivesUpdated) {
      Dspico.onDrivesUpdated();
    }
  } catch (err) {
    if (!quiet) appendLog(`Erro ao buscar unidades: ${err.message}`, "error");
    setDriveStatus(false);
  } finally {
    fetchDrivesInFlight = false;
    if (!isHardBusy() && refreshBtn) {
      refreshBtn.classList.remove("opacity-50", "pointer-events-none");
    }
    if (refreshIcon) refreshIcon.classList.remove("spinning");
  }
}

const LAST_DRIVE_KEY = "routepico.lastDrive";
function lastDriveName() {
  try {
    return localStorage.getItem(LAST_DRIVE_KEY) || "";
  } catch (_e) {
    return "";
  }
}

function onDriveSelected() {
  const select = document.getElementById("drive-select");
  if (!select) return;
  const path = select.value;
  selectedDrive = currentDrives.find((d) => d.mount_path === path) || null;
  if (selectedDrive && selectedDrive.name) {
    try {
      localStorage.setItem(LAST_DRIVE_KEY, String(selectedDrive.name).slice(0, 64));
    } catch (_e) {
      /* só nesta sessão */
    }
  }
  const m = selectedDrive ? selectedDrive.mount_path : null;
  if (window.R1K && R1K.cache) R1K.cache.invalidate(m);
  syncDriveSelects();
  setDriveStatus(!!selectedDrive);
  if (window.R1K && R1K.shell) {
    R1K.shell.refreshRoleBadge();
    R1K.shell.updateHomeDrive();
  }
  refreshActiveView(m);
  if (typeof Wizard !== "undefined" && Wizard.onDriveSelected) {
    Wizard.onDriveSelected();
  }
}

function findActionButton(endpoint) {
  const map = {
    "setup-nand-dump": "runAction('setup-nand-dump')",
    "setup-unlaunch": "runAction('setup-unlaunch')",
    "organize-roms": "runAction('organize-roms')",
    backup: "runAction('backup')",
    "clean-sd": "runAction('clean-sd')",
    "format-sd": "confirmFormat()",
    "quarantine-dcim": "runAction('quarantine-dcim')",
    "sd-report": "runAction('sd-report')",
    "install-cheats": "runAction('install-cheats')",
    "copy-nand": "runAction('copy-nand')",
  };
  const needle = map[endpoint];
  if (!needle) return null;
  return Array.from(document.querySelectorAll("main button")).find((b) =>
    (b.getAttribute("onclick") || "").includes(needle)
  );
}

/**
 * Operação compartilhada pelo painel avançado e pelo assistente.
 * options: {
 *   method: 'setup_nand_dump' | ...,
 *   hasFacebook?: boolean,
 *   sourceDir?: string,  // setup_r4
 *   nandPath?: string,   // setup_hiya
 *   updateOnly?: boolean,// setup_hiya
 *   confirmOrganize?: boolean,
 *   layout?: "console"|"franchise"|"both", // organize_roms
 *   sourceBtn?: HTMLElement,
 *   mountPath?: string,
 * }
 */
async function runMountOp(options = {}) {
  if (busy) {
    appendLog("Aguarde a operação em andamento terminar.", "warn");
    return { success: false, error: "busy" };
  }

  const methodName = options.method;
  if (!methodName) {
    appendLog("Ação desconhecida.", "error");
    return { success: false, error: "unknown" };
  }

  const mount =
    options.mountPath || (selectedDrive && selectedDrive.mount_path) || null;
  if (!mount) {
    alert("Selecione um cartão SD primeiro.");
    return { success: false, error: "no_drive" };
  }

  if (methodName === "organize_roms" && options.confirmOrganize !== false) {
    const layout = options.layout || "console";
    let layoutLine;
    if (layout === "franchise") {
      layoutLine = "• mover jogos para /roms/<franquia>/ (ex. Pokemon, Mario)\n";
    } else if (layout === "both") {
      layoutLine =
        "• mover jogos para /roms/<console>/<franquia>/ (ex. /roms/nds/Pokemon/)\n";
    } else {
      layoutLine = "• mover jogos para /roms/<console>/ (ex. /roms/nds/)\n";
    }
    const conf = confirm(
      "Organizar jogos e apps irá:\n" +
        layoutLine +
        "• criar as pastas de destino ausentes\n" +
        "• mover homebrew/apps para /roms/apps/\n" +
        "• sincronizar saves e estados de emuladores (GameYob .sav/.yss, …)\n" +
        "• remover pastas vazias sobrantes\n" +
        "• APAGAR .txt/.jpg/.nfo/.html etc. apenas dentro de /roms/\n\n" +
        "Continuar?"
    );
    if (!conf) return { success: false, error: "cancelled" };
  }

  if (methodName === "organize_dspico" && options.confirmOrganize !== false) {
    const layout = options.layout || "games";
    let layoutLine;
    if (layout === "franchise") {
      layoutLine =
        "• jogos e ROMs retro em Games/<franquia>/ (ex. Pokemon, Mario)\n";
    } else if (layout === "platform") {
      layoutLine =
        "• jogos e ROMs retro em Games/<plataforma>/ (nds, dsi, gb, gba, …)\n";
    } else if (layout === "root") {
      layoutLine =
        "• jogos e ROMs retro soltos na raiz, ao lado de _picoboot.nds\n";
    } else {
      layoutLine = "• jogos e ROMs retro soltos em Games/\n";
    }
    const conf = confirm(
      "Organizar pastas DSPico irá:\n" +
        layoutLine +
        "• apps/homebrew em Games/Apps/\n" +
        "• sincronizar saves junto de cada jogo\n" +
        "• MOVER pastas/arquivos de outros sistemas (_nds, MoonShell, hiya, kernels R4/GEi, …) para _r1_quarentena/ no cartão\n" +
        "• manter: _picoboot.nds, _pico/, Games/, Emulators/, _gba/, data/, emunand e snemul.cfg\n" +
        "• nunca mexer em: fotos (DCIM), dumps da NAND (DT…/nand.bin) e SDNAND (title, ticket, private)\n" +
        "  (ROMs/ só se tiver BIOS — jogos retro migram para Games/)\n\n" +
        "Confira _r1_quarentena/ depois e apague o que não precisar.\n\n" +
        "Continuar?"
    );
    if (!conf) return { success: false, error: "cancelled" };
  }

  if (methodName === "install_cheats") {
    const conf = confirm(
      "O app não baixa a base de cheats. Ele procura um usrcheat.dat seu em Downloads e na Área de Trabalho e copia para:\n" +
        "/_nds/TWiLightMenu/extras/usrcheat.dat\n\n" +
        "Continuar?"
    );
    if (!conf) return { success: false, error: "cancelled" };
  }

  if (methodName === "copy_nand_backup") {
    const conf = confirm(
      "Copiar dump(s) NAND (DT*/nand.bin) para uma pasta no Desktop?\n" +
        "O arquivo no cartão NÃO será apagado."
    );
    if (!conf) return { success: false, error: "cancelled" };
  }

  const driveName = selectedDrive?.name || mount;
  appendLog(`Iniciando: ${methodName} em ${driveName}…`, "info");
  setBusy(true, options.sourceBtn || null);

  try {
    const api = getApi() || (await waitForApi());
    let result;
    if (methodName === "setup_nand_dump") {
      const hasFacebook =
        typeof options.hasFacebook === "boolean" ? options.hasFacebook : true;
      result = await api.setup_nand_dump(mount, hasFacebook);
    } else if (methodName === "setup_r4") {
      result = await api.setup_r4(mount, options.sourceDir || "");
    } else if (methodName === "setup_gei") {
      result = await api.setup_gei(mount, options.sourceDir || "");
    } else if (methodName === "setup_gei_akmenu") {
      result = await api.setup_gei_akmenu(mount);
    } else if (methodName === "setup_hiya") {
      result = await api.setup_hiya(
        mount,
        options.nandPath || options.nandRelPath || "",
        typeof options.updateOnly === "boolean" ? options.updateOnly : false,
        typeof options.resetSaves === "boolean" ? options.resetSaves : false
      );
    } else if (methodName === "setup_dspico_emunand") {
      result = await api.setup_dspico_emunand(mount, options.nandRef || "");
    } else if (methodName === "import_dspico_bios" || methodName === "import_dspico_twl_font") {
      result = await api[methodName](mount, options.sourcePath || "");
    } else if (methodName === "install_homebrew") {
      result = await api.install_homebrew(mount, options.appId || "");
    } else if (methodName === "organize_roms") {
      result = await api.organize_roms(mount, options.layout || "console");
    } else if (methodName === "organize_dspico") {
      result = await api.organize_dspico(mount, options.layout || "games");
    } else if (methodName === "format_sd") {
      result = await api.format_sd(mount, options.profile || "default");
    } else {
      result = await api[methodName](mount);
    }

    if (result && result.success) {
      appendLog(result.message || "Operação concluída.", "success");
    } else {
      appendLog(`Erro: ${(result && result.error) || "resposta vazia da API"}`, "error");
    }
    return result || { success: false, error: "resposta vazia da API" };
  } catch (err) {
    appendLog(`Falha na operação: ${err.message}`, "error");
    return { success: false, error: err.message };
  } finally {
    setBusy(false);
    if (window.R1K && R1K.cache) R1K.cache.invalidate(mount);
    fetchDrives();
    refreshActiveView(mount);
  }
}

async function runAction(endpoint) {
  const methodName = ACTION_MAP[endpoint];
  if (!methodName) {
    appendLog(`Ação desconhecida: ${endpoint}`, "error");
    return;
  }

  const cameraVersion =
    document.querySelector('input[name="camera-version"]:checked')?.value ||
    "facebook";
  const hasFacebook = cameraVersion === "facebook";
  const sourceBtn = findActionButton(endpoint);
  const organizeLayout =
    document.querySelector('input[name="organize-layout"]:checked')?.value ||
    "console";

  await runMountOp({
    method: methodName,
    hasFacebook,
    sourceBtn,
    confirmOrganize: true,
    layout: organizeLayout,
  });
}

function toggleIdGuide() {
  // O guia é uma seção recolhível (<details>) na tela Softmod DSi.
  const panel = document.getElementById("id-guide-panel");
  const chevron = document.getElementById("id-guide-chevron");
  if (!panel) return;
  panel.open = !panel.open;
  if (chevron) chevron.classList.toggle("rotate-180", panel.open);
  if (panel.open) panel.scrollIntoView({ behavior: "smooth", block: "start" });
}

async function confirmFormat(profileId) {
  if (busy) {
    appendLog("Aguarde a operação em andamento terminar.", "warn");
    return { success: false, error: "busy" };
  }
  if (!selectedDrive) {
    alert("Selecione um cartão para formatar.");
    return { success: false, error: "no_drive" };
  }
  const bus = selectedDrive.bus_protocol || "USB/SD";
  const size =
    selectedDrive.total_size_gb != null ? `${selectedDrive.total_size_gb} GB` : "?";
  const fs = selectedDrive.fs_type || "?";
  const target = selectedDrive.mount_path;
  const profile = profileId === "n3ds" ? "n3ds" : "default";
  let plan = null;
  try {
    const api = getApi() || (await waitForApi());
    plan = await api.get_format_plan(target, profile);
  } catch (e) {
    plan = { success: false, error: (e && e.message) || String(e) };
  }
  if (!plan || !plan.success) {
    const error = (plan && plan.error) || "Não foi possível ler o cartão.";
    appendLog(`Erro: ${error}`, "error");
    alert(error);
    return { success: false, error };
  }
  // O plano é lido fora da tela: o cartão escolhido pode ter mudado nesse meio-tempo.
  if (busy || !selectedDrive || selectedDrive.mount_path !== target) {
    return { success: false, error: "changed" };
  }
  // Todos os avisos do plano entram no texto (ex.: backups ou dados de um 3DS no cartão).
  const warnings = Array.isArray(plan.warnings) ? plan.warnings.filter(Boolean) : [];
  const notes = warnings.map((w) => `Atenção: ${w}\n\n`).join("");
  const typed = prompt(
    `Formatar ${selectedDrive.name} em FAT32 (cluster ${Math.round(plan.cluster_bytes / 1024)} KB)?\n\n` +
      notes +
      `Caminho: ${selectedDrive.mount_path}\n` +
      `Capacidade: ${size}\n` +
      `Sistema: ${fs}\n` +
      `Barramento: ${bus}\n\n` +
      `Todos os dados do cartão serão apagados.\n\n` +
      `Digite FORMATAR para confirmar:`
  );
  if (!typed || String(typed).trim().toUpperCase() !== "FORMATAR") {
    return { success: false, error: "cancelled" };
  }

  return runMountOp({
    method: "format_sd",
    mountPath: target,
    profile,
    sourceBtn: findActionButton("format-sd"),
  });
}

async function loadHomebrewCatalog() {
  if (homebrewCatalog) {
    renderHomebrewCatalog();
    return;
  }
  if (homebrewCatalogLoadInFlight) return;
  homebrewCatalogLoadInFlight = true;
  const root = document.getElementById("hb-catalog");
  try {
    const api = getApi() || (await waitForApi());
    if (!api || typeof api.get_homebrew_catalog !== "function") {
      if (root) {
        root.innerHTML =
          '<p class="text-[12px] text-danger sm:col-span-2">Catálogo indisponível.</p>';
      }
      return;
    }
    const data = await api.get_homebrew_catalog();
    if (!data || !data.success) {
      if (root) {
        root.innerHTML = `<p class="text-[12px] text-danger sm:col-span-2">${escapeHtml(
          (data && data.error) || "Falha ao carregar catálogo."
        )}</p>`;
      }
      return;
    }
    homebrewCatalog = data;
    const attr = document.getElementById("hb-attribution");
    if (attr && data.attribution) {
      attr.textContent = data.attribution;
      attr.classList.remove("hidden");
    }
    renderHomebrewCategoryChips();
    renderHomebrewCatalog();
  } catch (err) {
    if (root) {
      root.innerHTML = `<p class="text-[12px] text-danger sm:col-span-2">${escapeHtml(
        err.message || "Erro"
      )}</p>`;
    }
  } finally {
    homebrewCatalogLoadInFlight = false;
  }
}

function renderHomebrewCategoryChips() {
  const wrap = document.getElementById("hb-category-chips");
  if (!wrap || !homebrewCatalog) return;
  const cats = Array.isArray(homebrewCatalog.categories)
    ? homebrewCatalog.categories
    : [];
  const items = [{ id: "all", label: "Todos" }].concat(cats.filter(Boolean));
  wrap.innerHTML = items
    .map((c) => {
      const on = homebrewCategory === c.id;
      return (
        `<button type="button" class="hb-chip${on ? " hb-chip--active" : ""}" ` +
        `data-cat="${escapeHtml(c.id)}" onclick="setHomebrewCategory(this.dataset.cat)">${escapeHtml(
          c.label
        )}</button>`
      );
    })
    .join("");
}

function setHomebrewCategory(catId) {
  homebrewCategory = catId || "all";
  renderHomebrewCategoryChips();
  renderHomebrewCatalog();
}

function renderHomebrewCatalog() {
  const root = document.getElementById("hb-catalog");
  if (!root || !homebrewCatalog) return;
  const apps = Array.isArray(homebrewCatalog.apps) ? homebrewCatalog.apps : [];
  const qEl = document.getElementById("hb-search");
  const q = (qEl && qEl.value ? qEl.value : "").trim().toLowerCase();

  const filtered = apps.filter((a) => {
    if (homebrewCategory !== "all" && a.category !== homebrewCategory) {
      return false;
    }
    if (!q) return true;
    const hay = [a.title, a.author, a.description, a.version]
      .map((x) => String(x || "").toLowerCase())
      .join(" ");
    return hay.includes(q);
  });

  if (!filtered.length) {
    root.innerHTML =
      '<p class="text-[12px] text-fg-mute sm:col-span-2">Nenhum app corresponde à pesquisa.</p>';
    return;
  }

  root.innerHTML = filtered
    .map((a) => {
      const warn = a.warn_nand
        ? `<span class="chip chip--warn">NAND</span>`
        : "";
      const ver = a.version
        ? `<span class="text-[11px] text-fg-mute">v${escapeHtml(a.version)}</span>`
        : "";
      const gbUrl = escapeHtml(a.gamebrew_url || "");
      const ghUrl = escapeHtml(a.github_url || "");
      const appId = escapeHtml(a.id || "");
      const notes = Array.isArray(a.setup_notes) ? a.setup_notes : [];
      const notesHtml = notes.length
        ? `<ul class="hb-notes">${notes
            .map((n) => `<li>${escapeHtml(n)}</li>`)
            .join("")}</ul>`
        : "";
      const sources = Array.isArray(a.download_sources) ? a.download_sources : [];
      const sourcesHtml = sources.length
        ? `<ul class="hb-sources" aria-label="Fontes de download">` +
          sources
            .map((s) => {
              const label = escapeHtml((s && s.label) || "Download");
              const openUrl = escapeHtml((s && s.open_url) || "");
              const rawUrl = String((s && s.url) || "");
              const shortUrl =
                rawUrl.length > 64 ? `${rawUrl.slice(0, 61)}…` : rawUrl;
              const openBtn = openUrl
                ? `<button type="button" class="hb-source-link" data-open-external="${openUrl}">abrir</button>`
                : "";
              return (
                `<li><span class="hb-source-label">${label}</span>` +
                (shortUrl
                  ? ` <code class="hb-source-url" title="${escapeHtml(
                      rawUrl
                    )}">${escapeHtml(shortUrl)}</code>`
                  : "") +
                (openBtn ? ` ${openBtn}` : "") +
                `</li>`
              );
            })
            .join("") +
          `</ul>`
        : "";
      return (
        `<article class="hb-card">` +
        `<div class="hb-card-body">` +
        `<div class="flex items-start justify-between gap-2">` +
        `<h4 class="text-[13px] font-semibold text-fg leading-snug">${escapeHtml(
          a.title || ""
        )}</h4>` +
        `<div class="flex items-center gap-1.5 shrink-0">${warn}${ver}</div>` +
        `</div>` +
        `<p class="text-[12px] text-fg-mute leading-relaxed mt-1">${escapeHtml(
          a.description || ""
        )}</p>` +
        `<p class="text-[11px] text-fg-soft mt-2">${escapeHtml(
          a.author || ""
        )} · ${escapeHtml(a.category_label || a.category || "")}</p>` +
        notesHtml +
        sourcesHtml +
        `</div>` +
        `<div class="hb-card-actions">` +
        `<button type="button" class="btn-secondary hb-install-btn !py-1.5 !px-3 text-[11px]" ` +
        `data-app-id="${appId}" data-warn-nand="${a.warn_nand ? "1" : "0"}" ` +
        `data-title="${escapeHtml(a.title || "")}" ` +
        `onclick="installHomebrewApp(this)">Instalar no SD</button>` +
        (ghUrl
          ? `<button type="button" class="btn-ghost !py-1.5 !px-2.5 text-[11px]" data-open-external="${ghUrl}">GitHub</button>`
          : "") +
        (gbUrl
          ? `<button type="button" class="btn-ghost !py-1.5 !px-2.5 text-[11px]" data-open-external="${gbUrl}">GameBrew</button>`
          : "") +
        `</div>` +
        `</article>`
      );
    })
    .join("");
}

async function installHomebrewApp(btn) {
  if (!btn || busy) return;
  const appId = btn.getAttribute("data-app-id") || "";
  const title = btn.getAttribute("data-title") || appId;
  const warnNand = btn.getAttribute("data-warn-nand") === "1";
  if (!appId) return;

  let msg =
    `Instalar ${title} no cartão?\n` +
    "O app será baixado com verificação SHA-256, copiado para /roms/apps/ e configurado conforme o guia GameBrew (pastas e arquivos).";
  if (warnNand) {
    msg +=
      "\n\nAVISO: esta ferramenta pode alterar a NAND do DSi. " +
      "Tenha backup da NAND e Unlaunch instalado antes de usá-la no console.";
  }
  if (!confirm(msg)) return;

  await runMountOp({
    method: "install_homebrew",
    appId,
    sourceBtn: btn,
  });
}

// Links externos dos cards: URL num atributo (escapado), nunca dentro de JS inline.
document.addEventListener("click", (ev) => {
  const btn = ev.target && ev.target.closest ? ev.target.closest("[data-open-external]") : null;
  if (!btn) return;
  const url = btn.getAttribute("data-open-external");
  if (url) openExternal(url);
});

async function openExternal(url) {
  try {
    const api = getApi();
    if (!api || typeof api.open_external_url !== "function") return;
    await api.open_external_url(url);
  } catch (_e) {
    /* best-effort */
  }
}

function renderAboutPage(data) {
  const root = document.getElementById("about-root");
  if (!root) return;

  const creator = data.creator || {};
  const project = data.project || {};
  const warnings = Array.isArray(data.warnings) ? data.warnings : [];
  const legal = Array.isArray(data.legal) ? data.legal : [];
  const goals = Array.isArray(project.goals) ? project.goals : [];
  const release = data.latest_release || null;
  const credits = Array.isArray(data.credits) ? data.credits : [];
  const creditsHtml = credits
    .map(
      (c) =>
        `<li><strong>${escapeHtml(c.name || "")}</strong> · ${escapeHtml(c.author || "")} · ${escapeHtml(
          c.license || ""
        )}<br><span class="text-fg-mute">${escapeHtml(c.text || "")}</span>
        <button type="button" class="btn-ghost !px-2 !py-1 text-[11px] mt-1" data-ext="${escapeHtml(c.url || "")}">Repositório</button></li>`
    )
    .join("");

  const goalsHtml = goals
    .map((g) => `<li>${escapeHtml(g)}</li>`)
    .join("");
  const warningsHtml = warnings
    .map(
      (w) =>
        `<li><strong>${escapeHtml(w.title || "")}</strong>${escapeHtml(
          w.text || ""
        )}</li>`
    )
    .join("");
  const legalHtml = legal
    .map((line) => `<li>${escapeHtml(line)}</li>`)
    .join("");

  let patchHtml = "";
  if (release) {
    const parts = [];
    if (release.summary) {
      parts.push(`<p>${escapeHtml(release.summary)}</p>`);
    }
    const sections = Array.isArray(release.sections) ? release.sections : [];
    sections.forEach((sec) => {
      parts.push(`<h4>${escapeHtml(sec.title || "")}</h4>`);
      const items = Array.isArray(sec.items) ? sec.items : [];
      parts.push(
        `<ul class="about-bullets">${items
          .map((it) => `<li>${escapeHtml(it)}</li>`)
          .join("")}</ul>`
      );
    });
    const verLabel = release.date
      ? `${escapeHtml(release.version)} · ${escapeHtml(release.date)}`
      : escapeHtml(release.version || "");
    patchHtml = `
      <section class="panel p-5">
        <div class="flex items-center justify-between gap-3 mb-2">
          <h2 class="section-label">Última versão</h2>
          <span class="chip chip--accent">${verLabel}</span>
        </div>
        <div class="about-patch">${parts.join("") || "<p>Sem notas nesta versão.</p>"}</div>
        <div class="about-links">
          <button type="button" class="btn-ghost !px-2.5 !py-1.5 text-[11px]" data-ext="${escapeHtml(
            data.releases_url || ""
          )}">Releases no GitHub</button>
        </div>
      </section>
    `;
  } else {
    patchHtml = `
      <section class="panel p-5">
        <h2 class="section-label mb-2">Última versão</h2>
        <p class="text-[12px] text-fg-mute">
          App <strong class="text-fg">${escapeHtml(data.version || "")}</strong>.
          ${
            data.changelog_error
              ? "Não foi possível ler o CHANGELOG neste build."
              : "Sem notas de versão disponíveis."
          }
        </p>
      </section>
    `;
  }

  root.innerHTML = `
    <section class="panel p-5">
      <div class="about-hero">
        <img src="assets/logo.svg?v=r1s1" alt="" width="48" height="48" class="brand-mark">
        <div class="min-w-0">
          <h2 class="text-[15px] font-semibold text-fg leading-none">${escapeHtml(
            data.app_name || "Route 1 Studio"
          )}</h2>
          <p class="text-[12px] text-fg-mute mt-1.5 leading-relaxed">
            ${escapeHtml(project.tagline || "")}
          </p>
          ${data.formerly ? `<p class="text-[11px] text-fg-mute mt-1">Antes ${escapeHtml(data.formerly)}.</p>` : ""}
          <div class="about-meta">
            <span class="chip chip--accent">v${escapeHtml(data.version || "")}</span>
            <span class="chip">${escapeHtml(data.license || "GPL-3.0")}</span>
            <span class="chip">${escapeHtml(
              (data.studio && data.studio.name) || "Dark Room"
            )}</span>
          </div>
        </div>
      </div>
      <div class="about-links">
        <button type="button" class="btn-ghost !px-2.5 !py-1.5 text-[11px]" data-ext="${escapeHtml(
          data.repo_url || ""
        )}">Repositório</button>
        <button type="button" class="btn-ghost !px-2.5 !py-1.5 text-[11px]" data-ext="${escapeHtml(
          data.guide_url || ""
        )}">dsi.cfw.guide</button>
        <button type="button" class="btn-ghost !px-2.5 !py-1.5 text-[11px]" data-ext="${escapeHtml(
          data.license_url || ""
        )}">Licença GPL-3.0</button>
      </div>
    </section>

    <div class="about-grid">
      <section class="panel p-5">
        <h2 class="section-label mb-2">Projeto</h2>
        <p class="text-[12px] text-fg-soft leading-relaxed">${escapeHtml(
          project.blurb || ""
        )}</p>
        <ul class="about-bullets">${goalsHtml}</ul>
      </section>

      <section class="panel p-5">
        <h2 class="section-label mb-2">Estúdio</h2>
        <p class="text-[13px] font-semibold text-fg">${escapeHtml(
          (data.studio && data.studio.name) || "Dark Room"
        )}</p>
        <p class="text-[11px] text-fg-mute mt-0.5">${escapeHtml(
          (data.studio && data.studio.role) || "Estúdio"
        )}</p>
        <p class="text-[12px] text-fg-soft leading-relaxed mt-2">${escapeHtml(
          (data.studio && data.studio.blurb) || ""
        )}</p>
        <div class="my-4 h-px" style="background: rgb(var(--c-line))"></div>
        <h2 class="section-label mb-2">Criador</h2>
        <p class="text-[13px] font-semibold text-fg">${escapeHtml(
          creator.name || ""
        )}</p>
        <p class="text-[11px] text-fg-mute mt-0.5">${escapeHtml(
          creator.role || ""
        )}</p>
        <p class="text-[12px] text-fg-soft leading-relaxed mt-2">${escapeHtml(
          creator.blurb || ""
        )}</p>
        <div class="about-links">
          <button type="button" class="btn-ghost !px-2.5 !py-1.5 text-[11px]" data-ext="${escapeHtml(
            creator.url || data.repo_url || ""
          )}">GitHub · ${escapeHtml(creator.name || "GoobinEXE")}</button>
        </div>
      </section>
    </div>

    ${
      creditsHtml
        ? `<section class="panel p-5">
      <h2 class="section-label mb-2">Créditos de terceiros</h2>
      <ul class="about-list">${creditsHtml}</ul>
    </section>`
        : ""
    }

    <section class="panel p-5">
      <h2 class="section-label mb-2">Avisos essenciais</h2>
      <ul class="about-list">${warningsHtml}</ul>
    </section>

    <section class="panel p-5">
      <h2 class="section-label mb-2">Legal (resumo)</h2>
      <ul class="about-list">${legalHtml}</ul>
    </section>

    ${patchHtml}
  `;

  root.querySelectorAll("[data-ext]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const url = btn.getAttribute("data-ext");
      if (url) openExternal(url);
    });
  });
}

async function loadAboutPage() {
  const root = document.getElementById("about-root");
  if (!root) return;
  if (aboutLoadInFlight) return;
  aboutLoadInFlight = true;
  try {
    const api = getApi();
    if (!api || typeof api.get_about !== "function") {
      root.innerHTML =
        '<p class="text-[12px] text-danger">API Sobre indisponível.</p>';
      return;
    }
    const data = await api.get_about();
    if (!data || data.success === false) {
      root.innerHTML = `<p class="text-[12px] text-danger">${escapeHtml(
        (data && data.error) || "Falha ao carregar Sobre."
      )}</p>`;
      return;
    }
    renderAboutPage(data);
  } catch (err) {
    root.innerHTML = `<p class="text-[12px] text-danger">${escapeHtml(
      err && err.message ? err.message : "Falha ao carregar Sobre."
    )}</p>`;
  } finally {
    aboutLoadInFlight = false;
  }
}

async function pollLogsOnce() {
  if (logPollInFlight) return;
  logPollInFlight = true;
  try {
    const api = getApi();
    if (!api) return;
    const since = lastLogIndex;
    const data = await api.get_logs(since);
    if (!data) return;
    if (Array.isArray(data.logs)) {
      data.logs.forEach((l) => appendLog(l));
    }
    if (typeof data.next_index === "number") {
      lastLogIndex = Math.max(lastLogIndex, data.next_index);
    }
  } catch (e) {
    /* polling best-effort */
  } finally {
    logPollInFlight = false;
  }
}

function scheduleLogPolling() {
  if (logPollTimer) {
    clearInterval(logPollTimer);
    logPollTimer = null;
  }
  if (!busy && window.R1K && R1K.events) return;
  const interval = busy ? 1000 : 4000;
  logPollTimer = setInterval(pollLogsOnce, interval);
}

function startLogPolling() {
  pollLogsOnce();
  scheduleLogPolling();
}

function refreshActiveView(m) {
  const view = currentView();
  if (view === "dspico") {
    if (typeof Dspico !== "undefined" && Dspico.refresh) Dspico.refresh();
    return;
  }
  if (view === "emunand") {
    const hiyaPane = document.getElementById("emunand-pane-hiya");
    if (hiyaPane && !hiyaPane.classList.contains("hidden")) {
      renderEmunandHiya(m);
    } else if (typeof Dspico !== "undefined" && Dspico.renderEmunandInto) {
      Dspico.renderEmunandInto(document.getElementById("emunand-section-dspico"), m);
    }
    return;
  }
  if (view === "dsi") {
    const twPane = document.getElementById("dsi-pane-twilight");
    if (twPane && !twPane.classList.contains("hidden")) {
      if (typeof RomExplorer !== "undefined" && RomExplorer.refresh) RomExplorer.refresh();
    } else {
      renderDsiSoftmodStatus(m);
    }
    return;
  }
  if (view === "n3ds") {
    if (window.R1K && R1K.n3ds) R1K.n3ds.refresh(m);
    return;
  }
  if (view === "flashcards") {
    renderFlashcardsR4(m);
    return;
  }
  if (view === "maintenance") {
    renderMaintenanceDiag(m);
  }
}

function _r1sStateIcon(ok) {
  const body = ok
    ? '<circle cx="8" cy="8" r="6.5"/><path d="M5 8.2l2 2 4-4.2"/>'
    : '<circle cx="8" cy="8" r="6.5" stroke-dasharray="2.4 2.2"/>';
  return `<svg class="state-icon" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
}

function _r1sStateRow(ok, label, optText) {
  const opt = optText ? ` <span class="text-fg-mute">(${escapeHtml(optText)})</span>` : "";
  return `<li class="state-row text-[13px] ${ok ? "text-ok" : "text-fg-mute"}">${_r1sStateIcon(!!ok)} <span>${label}</span>${opt}</li>`;
}

async function _r1sInspectSd(m) {
  if (!m) return null;
  if (window.R1K && R1K.cache && R1K.cache.getSd) return await R1K.cache.getSd(m);
  const api = getApi() || (await waitForApi());
  return await api.inspect_sd(m);
}

async function renderEmunandHiya(m) {
  const el = document.getElementById("emunand-section-hiya");
  if (!el) return;
  if (!m) {
    el.innerHTML = `
      <section class="panel p-5">
        <p class="opt-does">Selecione o <strong>cartão SD lateral do DSi</strong> na barra de cima.</p>
        <p class="opt-when mt-1">Necessário para ler <code>nand.bin</code> e gravar o hiyaCFW.</p>
      </section>`;
    return;
  }
  el.innerHTML = `<section class="panel p-5"><p class="text-[12px] text-fg-mute">Verificando hiyaCFW e NAND no cartão…</p></section>`;
  let data = null;
  try {
    data = await _r1sInspectSd(m);
  } catch (e) {
    data = { success: false, error: (e && e.message) || String(e) };
  }
  if (!el.isConnected || (selectedDrive && selectedDrive.mount_path) !== m) return;
  if (!(data && data.success)) {
    el.innerHTML = `<section class="panel p-5"><p class="text-[12px] text-danger">${escapeHtml(
      (data && data.error) || "Falha ao ler o cartão."
    )}</p></section>`;
    return;
  }
  el.innerHTML = `
    <section class="panel p-5 space-y-4">
      <div>
        <h3 class="section-label">hiyaCFW (SDNAND do DSi)</h3>
        <p class="text-[12px] text-fg-mute mt-1 leading-relaxed">
          Redireciona o sistema original do DSi para rodar a partir do cartão SD (requer Unlaunch e um backup válido de <code>nand.bin</code>).
        </p>
      </div>
      <ul class="space-y-1.5">
        ${_r1sStateRow(data.has_nand_dump, "Backup <code>nand.bin</code> no cartão")}
        ${_r1sStateRow(data.has_unlaunch_installer || data.has_hiya, "Base Unlaunch / preparação")}
        ${_r1sStateRow(data.has_hiya, "<code>hiya.dsi</code> + pasta <code>hiya/</code>")}
        ${_r1sStateRow(data.has_twilight, "TWiLight Menu++")}
      </ul>
      ${
        data.has_nand_dump
          ? ""
          : `<div class="note note--warn">Nenhum <code>nand.bin</code> detectado no cartão. O guia procura no computador, deixa você escolher o arquivo e mostra como fazer a cópia no DSi.</div>`
      }
      <div class="flex flex-wrap gap-2">
        <button type="button" class="btn-primary" id="hiya-btn-install">Instalar pelo guia passo a passo</button>
        ${data.has_hiya ? '<button type="button" class="btn-secondary" id="hiya-btn-update">Atualizar hiyaCFW</button>' : ""}
        <button type="button" class="btn-ghost" id="hiya-btn-copy-nand">Copiar nand.bin para o PC</button>
      </div>
    </section>`;
  const ins = el.querySelector("#hiya-btn-install");
  if (ins) ins.onclick = () => Wizard.openGoal("hiya");
  const upd = el.querySelector("#hiya-btn-update");
  if (upd) upd.onclick = () => runMountOp({ method: "setup_hiya", updateOnly: true, sourceBtn: upd });
  const cp = el.querySelector("#hiya-btn-copy-nand");
  if (cp) cp.onclick = () => runAction("copy-nand");
}

async function renderDsiSoftmodStatus(m) {
  const el = document.getElementById("dsi-softmod-status");
  if (!el) return;
  if (!m) {
    el.innerHTML = `<p class="text-[12px] text-fg-mute">Selecione o <strong>SD lateral do DSi</strong> na barra de cima para ver o estado do softmod.</p>`;
    return;
  }
  el.innerHTML = `<p class="text-[12px] text-fg-mute">Verificando estado do SD do DSi…</p>`;
  let data = null;
  try {
    data = await _r1sInspectSd(m);
  } catch (e) {
    data = { success: false, error: (e && e.message) || String(e) };
  }
  if (!el.isConnected || (selectedDrive && selectedDrive.mount_path) !== m) return;
  if (!(data && data.success)) {
    el.innerHTML = `<p class="text-[12px] text-danger">${escapeHtml(
      (data && data.error) || "Falha ao verificar o SD."
    )}</p>`;
    return;
  }
  el.innerHTML = `
    <div class="flex items-start justify-between gap-3 flex-wrap">
      <div>
        <h3 class="section-label">Estado do SD para Softmod DSi</h3>
        <p class="text-[12px] text-fg-mute mt-1">${escapeHtml(data.name || m)} · ${escapeHtml(
    data.fs_type || "?"
  )} · ROMs: ${escapeHtml(String(data.roms_count || 0))}</p>
      </div>
      <button type="button" class="btn-primary btn-sm" id="dsi-open-wizard">Abrir guia passo a passo</button>
    </div>
    <ul class="space-y-1.5 pt-2">
      ${_r1sStateRow(data.is_fat32, "Formato FAT32")}
      ${_r1sStateRow(data.has_pit, "Memory Pit (<code>pit.bin</code>)")}
      ${_r1sStateRow(data.has_unlaunch_installer, "Instalador Unlaunch no cartão")}
      ${_r1sStateRow(data.has_twilight, "TWiLight Menu++")}
      ${_r1sStateRow(data.has_nand_dump, "Cópia de segurança <code>nand.bin</code>", "recomendado")}
    </ul>`;
  const btn = el.querySelector("#dsi-open-wizard");
  if (btn) {
    btn.onclick = () => {
      if (typeof Wizard !== "undefined" && Wizard.openGoal) Wizard.openGoal("sd-new");
      else if (window.R1K && R1K.shell) R1K.shell.navigate("guide");
    };
  }
}

async function renderFlashcardsR4(m) {
  const el = document.getElementById("flashcards-root");
  if (!el) return;
  el.innerHTML = `<section class="panel p-5"><p class="text-[12px] text-fg-mute">Procurando kernels R4 locais…</p></section>`;
  let kernels = null;
  try {
    const api = getApi() || (await waitForApi());
    kernels = await api.probe_kernels();
  } catch (e) {
    kernels = { success: false, error: (e && e.message) || String(e), r4: [] };
  }
  if (!el.isConnected) return;
  const r4List = (kernels && kernels.r4) || [];
  const geiDetected = kernels && kernels.gei && kernels.gei.ready ? kernels.gei : null;
  const driveMsg = m
    ? `<p class="text-[12px] text-fg-mute">Cartão alvo: <strong>${escapeHtml(
        (selectedDrive && selectedDrive.name) || m
      )}</strong> (${escapeHtml(m)})</p>`
    : `<p class="text-[12px] text-warn">Selecione o microSD que vai dentro do cartucho na barra de cima.</p>`;
  const geiDetectedHtml = geiDetected
    ? `<div class="flex items-center justify-between gap-2 rounded border border-line px-3 py-2 text-[12px]">
        <div class="min-w-0">
          <div class="font-medium text-fg truncate">Kernel GEi v4.2 encontrado (${escapeHtml(geiDetected.name || "GEiv4.2_EN")})</div>
          <div class="text-[11px] text-fg-mute truncate">${escapeHtml(geiDetected.path || "")}</div>
        </div>
        <button type="button" class="btn-ghost btn-sm" id="gei-use-detected">Instalar GEi v4.2</button>
      </div>`
    : "";
  const localListHtml = r4List.length
    ? `<div class="space-y-1.5 pt-1">
        <p class="text-[11px] text-fg-mute">Pastas de kernel encontradas em Downloads:</p>
        ${r4List
          .map(
            (k) => `<div class="flex items-center justify-between gap-2 rounded border border-line px-3 py-2 text-[12px]">
              <div class="min-w-0">
                <div class="font-medium text-fg truncate">${escapeHtml(k.name || "R4")}</div>
                <div class="text-[11px] text-fg-mute truncate">${escapeHtml(k.path || "")}</div>
              </div>
              <button type="button" class="btn-ghost btn-sm" data-r4-dir="${escapeHtml(k.path || "")}">Usar este</button>
            </div>`
          )
          .join("")}
      </div>`
    : `<p class="text-[11px] text-fg-mute">Nenhum kernel R4 encontrado em Downloads.</p>`;
  el.innerHTML = `
    <section class="panel p-5 space-y-4">
      <div>
        <h3 class="section-label">Galaxy Eagle i (GEi · www.ge.ndsi.in)</h3>
        <p class="text-[12px] text-fg-mute mt-1 leading-relaxed">
          Para cartuchos <strong>Galaxy Eagle / GEi</strong> (clone Acekard 2i). O modo recomendado baixa e instala
          <strong>AKMenu-Next + nds-bootstrap</strong> com autoboot pronto e SHA-256 verificado. Ele usa a interface Wood,
          aceita cheats (<code>_nds/akmenunext/cheats/</code>) e roda os jogos de <code>Games/</code>.
          O kernel GEi v4.2 do fabricante não pode ser distribuído pelo app: só funciona com uma pasta que você já tenha.
        </p>
      </div>
      ${driveMsg}
      <div class="flex flex-wrap gap-2">
        <button type="button" class="btn-primary" id="gei-install-akmenu">Instalar AKMenu-Next + nds-bootstrap</button>
        <button type="button" class="btn-ghost" id="gei-pick-dir">Usar kernel GEi v4.2 seu…</button>
        <button type="button" class="btn-ghost" id="gei-open-wizard">Abrir guia Galaxy Eagle i</button>
      </div>
      ${geiDetectedHtml}
    </section>
    <section class="panel p-5 space-y-4">
      <div>
        <h3 class="section-label">Flashcards R4 &amp; clones compatíveis</h3>
        <p class="text-[12px] text-fg-mute mt-1 leading-relaxed">
          Para cartuchos R4 no Slot-1. Cada clone usa um kernel próprio, e o app não baixa nenhum deles.
          Extraia o kernel do seu modelo em Downloads e escolha a pasta: o app confere os arquivos e copia para o cartão.
        </p>
      </div>
      ${driveMsg}
      <div class="flex flex-wrap gap-2">
        <button type="button" class="btn-primary" id="r4-pick-dir">Escolher pasta do kernel…</button>
        <button type="button" class="btn-ghost" id="r4-open-wizard">Abrir guia passo a passo</button>
      </div>
      ${localListHtml}
    </section>
    <section class="panel p-5 flex items-center justify-between gap-3 flex-wrap">
      <div>
        <h3 class="section-label">Usa cartucho DSPico?</h3>
        <p class="text-[12px] text-fg-mute mt-1">O DSPico (RP2040) usa área dedicada para Pico Launcher, Loader e RouteDex.</p>
      </div>
      <button type="button" class="btn-ghost btn-sm" onclick="R1K.shell.go('dspico','cartao')">Ir para DSPico</button>
    </section>`;
  const geiAkBtn = el.querySelector("#gei-install-akmenu");
  if (geiAkBtn) {
    geiAkBtn.onclick = () =>
      runMountOp({ method: "setup_gei_akmenu", sourceBtn: geiAkBtn });
  }
  const geiPickBtn = el.querySelector("#gei-pick-dir");
  if (geiPickBtn) {
    geiPickBtn.onclick = async () => {
      try {
        const api = getApi() || (await waitForApi());
        const picked = await api.pick_folder();
        if (picked && picked.success === false) throw new Error(picked.error || "diálogo indisponível");
        if (!picked || picked.cancelled || !picked.path) return;
        await runMountOp({ method: "setup_gei", sourceDir: picked.path, sourceBtn: geiPickBtn });
      } catch (e) {
        appendLog(`Falha ao escolher a pasta: ${(e && e.message) || e}`, "error");
      }
    };
  }
  const geiDetBtn = el.querySelector("#gei-use-detected");
  if (geiDetBtn) {
    geiDetBtn.onclick = () =>
      runMountOp({ method: "setup_gei", sourceDir: "", sourceBtn: geiDetBtn });
  }
  const geiWiz = el.querySelector("#gei-open-wizard");
  if (geiWiz) {
    geiWiz.onclick = () => {
      if (typeof Wizard !== "undefined" && Wizard.openGoal) Wizard.openGoal("flash-new", "gei");
      else if (window.R1K && R1K.shell) R1K.shell.navigate("guide");
    };
  }
  const pickBtn = el.querySelector("#r4-pick-dir");
  if (pickBtn) {
    pickBtn.onclick = async () => {
      try {
        const api = getApi() || (await waitForApi());
        const picked = await api.pick_folder();
        if (picked && picked.success === false) throw new Error(picked.error || "diálogo indisponível");
        if (!picked || picked.cancelled || !picked.path) return;
        await runMountOp({ method: "setup_r4", sourceDir: picked.path, sourceBtn: pickBtn });
      } catch (e) {
        appendLog(`Falha ao escolher a pasta: ${(e && e.message) || e}`, "error");
      }
    };
  }
  const wiz = el.querySelector("#r4-open-wizard");
  if (wiz) {
    wiz.onclick = () => {
      if (typeof Wizard !== "undefined" && Wizard.openGoal) Wizard.openGoal("flash-new", "r4");
      else if (window.R1K && R1K.shell) R1K.shell.navigate("guide");
    };
  }
  el.querySelectorAll("[data-r4-dir]").forEach((btn) => {
    btn.onclick = () =>
      runMountOp({ method: "setup_r4", sourceDir: btn.getAttribute("data-r4-dir") || "", sourceBtn: btn });
  });
}

async function renderMaintenanceDiag(m) {
  const el = document.getElementById("maintenance-diag-root");
  if (!el) return;
  if (!m) {
    el.innerHTML = `<p class="text-[12px] text-fg-mute">Selecione um cartão SD ou microSD na barra de cima para ver o diagnóstico.</p>`;
    return;
  }
  const d = selectedDrive || {};
  const role =
    window.R1K && R1K.shell && R1K.shell.driveRoleLabel
      ? R1K.shell.driveRoleLabel(d)
      : "Volume selecionado";
  let clusterText = "verificando…";
  let warnings = [];
  el.innerHTML = `<p class="text-[12px] text-fg-mute">Lendo parâmetros do cartão…</p>`;
  let sd = null;
  try {
    sd = await _r1sInspectSd(m);
  } catch (_e) {
    sd = null;
  }
  if (!el.isConnected || (selectedDrive && selectedDrive.mount_path) !== m) return;
  if (sd && sd.success) {
    const kb = sd.cluster_bytes ? Math.round(sd.cluster_bytes / 1024) : null;
    clusterText = kb != null ? `${kb} KB` : "?";
    if (sd.is_fat32 === false) warnings.push("O sistema de arquivos não é FAT32. O DS e o DSi exigem FAT32.");
    if (sd.cluster_ok === false) warnings.push(`Cluster atual (${clusterText}) difere do recomendado (32 KB; 64 KB só no cartão do 3DS a partir de 128 GB).`);
  } else {
    clusterText = "indisponível";
  }
  const warnHtml = warnings.length
    ? `<div class="note note--warn mt-3">${warnings.map((w) => `<div>${escapeHtml(w)}</div>`).join("")}</div>`
    : `<div class="note note--ok mt-3">Formato e cluster adequados.</div>`;
  el.innerHTML = `
    <div class="flex items-center justify-between gap-2 flex-wrap mb-3">
      <h3 class="section-label">Diagnóstico rápido do cartão</h3>
      <span class="badge">${escapeHtml(role)}</span>
    </div>
    <div class="diag-grid">
      <div class="routedex-stat"><span class="stat-label">Volume</span><span class="stat-value truncate">${escapeHtml(d.name || m)}</span></div>
      <div class="routedex-stat"><span class="stat-label">Formato</span><span class="stat-value">${escapeHtml(d.fs_type || "?")}</span></div>
      <div class="routedex-stat"><span class="stat-label">Cluster</span><span class="stat-value">${escapeHtml(clusterText)}</span></div>
      <div class="routedex-stat"><span class="stat-label">Livre / Total</span><span class="stat-value">${escapeHtml(
    d.free_size_gb != null ? `${d.free_size_gb} / ${d.total_size_gb} GB` : "?"
  )}</span></div>
    </div>
    ${warnHtml}`;
}
