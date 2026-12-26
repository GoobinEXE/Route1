/**
 * Assistente passo a passo — máquina de estados + percursos.
 * Depende de app.js (selectedDrive, fetchDrives, runMountOp, getApi, waitForApi).
 */
const Wizard = (() => {
  const state = {
    goal: null, // flash-update | flash-new | sd-new | sd-update
    brand: null, // r4 | dspico | gei
    fixedBrand: false,
    geiMode: "akmenu", // akmenu | legacy
    geiSource: "",
    stepIndex: 0,
    hasFacebook: null,
    r4Source: null,
    skipNandRisk: false,
    lastError: null,
    inspect: null,
    kernels: null,
  };

  let steps = [];
  let hostId = "wizard-root";
  let scope = "guide";
  const SCOPE_GOALS = {
    guide: ["sd-new", "sd-update", "flash-update", "flash-new"],
    dsi: ["sd-new", "sd-update"],
    flash: ["flash-update", "flash-new"],
  };
  /** Incrementado a cada render(); async helpers abandonam resultados stale. */
  let renderGen = 0;

  function resetFlow() {
    state.goal = null;
    state.brand = null;
    state.fixedBrand = false;
    state.stepIndex = 0;
    state.hasFacebook = null;
    state.r4Source = null;
    state.skipNandRisk = false;
    state.lastError = null;
    state.inspect = null;
    state.kernels = null;
    steps = [];
  }

  function init() {
    render();
  }

  function onBusyChange() {
    // Re-render só se estamos em um CTA que muda estado visual
    const root = document.getElementById(hostId);
    if (root && !root.classList.contains("hidden")) {
      // botões já são desabilitados por setBusy
    }
  }

  function onDrivesUpdated() {
    bindDrivePanel();
  }

  function onDriveSelected() {
    bindDrivePanel();
  }

  function goalTitle(goal) {
    return (
      {
        "flash-update": "Atualizar flashcard",
        "flash-new": "Criar flashcard do zero",
        "sd-new": "Instalar softmod no SD do DSi",
        "sd-update": "Atualizar SD do DSi",
      }[goal] || "Assistente"
    );
  }

  function pathBadge(kind) {
    if (kind === "dsi") {
      return `<span class="path-badge path-badge--dsi">SD do DSi</span>`;
    }
    return `<span class="path-badge path-badge--flash">MicroSD do cartucho</span>`;
  }

  function glossBlock(term, body) {
    return `
      <details class="gloss">
        <summary>O que é ${term}?</summary>
        <div class="gloss-body">${body}</div>
      </details>`;
  }

  function writesList(items) {
    return `
      <div>
        <span class="opt-writes-label">Vai escrever no cartão</span>
        <ul class="opt-writes">
          ${items.map((i) => `<li>${i}</li>`).join("")}
        </ul>
      </div>`;
  }

  function buildSteps() {
    if (state.goal === "flash-update") return buildFlashSteps(false);
    if (state.goal === "flash-new") return buildFlashSteps(true);
    if (state.goal === "sd-new") return buildSdNewSteps();
    if (state.goal === "sd-update") return buildSdUpdateSteps();
    return [];
  }

  function buildFlashSteps(fromScratch) {
    const brandLabel =
      state.brand === "dspico"
        ? "DSPico"
        : state.brand === "gei"
          ? "Galaxy Eagle i (GEi)"
          : "R4";
    const list = [
      {
        id: "brand",
        title: "Qual é o seu flashcard?",
        where: "PC",
        render: renderBrandPick,
      },
      {
        id: "select-card",
        title: "Selecione o MicroSD do cartucho",
        where: "PC",
        render: renderDriveStep({
          warning:
            "Use o MicroSD que fica <strong>dentro do cartucho Slot-1</strong> (não o SD lateral do DSi).",
          nextLabel: "Continuar",
        }),
      },
    ];

    if (fromScratch) {
      list.push({
        id: "format-warn",
        title: "Formatar em FAT32",
        where: "PC",
        render: renderFormatWarn,
      });
      list.push({
        id: "reinsert-format",
        title: "Reinserir o cartão após formatar",
        where: "PC",
        render: renderReinsert({
          text: "Após formatar, o sistema pode mudar o nome/letra do volume. Atualize a lista e selecione o MicroSD de novo.",
        }),
      });
    } else {
      list.push({
        id: "backup",
        title: "Backup recomendado",
        where: "PC",
        render: renderBackupOptional,
      });
    }

    list.push({
      id: "kernel-prep",
      title:
        state.brand === "dspico"
          ? "Preparar pacote DSPico"
          : `Preparar kernel ${brandLabel}`,
      where: "PC",
      render: renderKernelPrep,
    });
    list.push({
      id: "kernel-install",
      title:
        state.brand === "dspico"
          ? "Instalar pacote DSPico"
          : `Instalar kernel ${brandLabel}`,
      where: "PC",
      render: renderKernelInstall,
    });
    list.push({
      id: "roms-opt",
      title:
        state.brand === "dspico"
          ? "Adicionar jogos a Games/ (opcional)"
          : "Organizar jogos (opcional)",
      where: "PC",
      render:
        state.brand === "dspico" ? renderDspicoGamesOptional : renderRomsOptional,
    });
    const doneLines =
      state.brand === "dspico"
        ? [
            "Ejete o MicroSD com segurança no sistema operativo.",
            "Insira-o no cartucho DSPico e o cartucho no DSi/DS.",
            "O microSD já tem Pico Launcher + Loader oficiais LNH.",
            "Gerencie jogos e capas em <strong>DSPico → Biblioteca</strong>; firmware fica em <strong>Cartão &amp; Saúde</strong> e DSiWare/Emunand em <strong>Emunand &amp; SDNAND</strong>.",
          ]
        : [
            "Ejete o MicroSD com segurança no sistema operativo.",
            `Coloque-o no cartucho ${brandLabel} e ligue o DSi/DS.`,
            "Se o menu não abrir, confirme que o kernel é do clone exato do cartucho.",
          ];
    list.push({
      id: "done-flash",
      title: "Pronto",
      where: "PC",
      render: renderDone({ lines: doneLines }),
    });
    return list;
  }

  function buildSdNewSteps() {
    return [
      {
        id: "model",
        title: "É um Nintendo DSi?",
        where: "PC",
        render: renderModelCheck,
      },
      {
        id: "camera",
        title: "Qual versão do app Câmera?",
        where: "PC",
        render: renderCameraPick,
      },
      {
        id: "select-lateral",
        title: "Selecione o SD do slot lateral",
        where: "PC",
        render: renderDriveStep({
          warning:
            "Use o cartão do <strong>slot lateral</strong> do DSi — não o MicroSD de um flashcard Slot-1.",
          nextLabel: "Continuar",
        }),
      },
      {
        id: "dcim-fat",
        title: "Preparar o cartão (DCIM e FAT32)",
        where: "PC",
        render: renderDcimFat,
      },
      {
        id: "stage1",
        title: "Passo 1 — preparar exploit e dumpTool",
        where: "PC",
        render: renderStage1,
      },
      {
        id: "exploit",
        title: "No DSi — abrir o exploit da Câmera",
        where: "DSi",
        render: renderExploitDsi,
      },
      {
        id: "nand-dump",
        title: "No DSi — salvar cópia da memória interna",
        where: "DSi",
        render: renderNandDumpDsi,
      },
      {
        id: "reinsert-nand",
        title: "No PC — verificar a cópia (nand.bin)",
        where: "PC",
        render: renderNandVerify,
      },
      {
        id: "stage2",
        title: "Passo 2 — menu e instalador Unlaunch",
        where: "PC",
        render: renderStage2,
      },
      {
        id: "unlaunch-dsi",
        title: "No DSi — instalar Unlaunch",
        where: "DSi",
        render: renderUnlaunchDsi,
      },
      {
        id: "unlaunch-opts",
        title: "No DSi — inicialização automática no menu",
        where: "DSi",
        render: renderUnlaunchOpts,
      },
      {
        id: "hiya-install",
        title: "hiyaCFW — sistema no cartão (recomendado)",
        where: "PC",
        render: renderHiyaInstall,
      },
      {
        id: "roms-opt",
        title: "Organizar jogos (opcional)",
        where: "PC",
        render: renderRomsOptional,
      },
      {
        id: "done-sd",
        title: "Instalação concluída",
        where: "PC",
        render: renderDone({
          lines: [
            "Ejete o SD com segurança.",
            "Insira-o no slot lateral do DSi e ligue o console.",
            "Se instalou hiyaCFW: Unlaunch A+B → OPTIONS → NO BUTTON → hiyaCFW. Não faça system update.",
            "Sem hiya: deve iniciar no TWiLight (NO BUTTON → BOOT.NDS).",
          ],
        }),
      },
    ];
  }

  function buildSdUpdateSteps() {
    return [
      {
        id: "select-lateral",
        title: "Selecione o SD do slot lateral",
        where: "PC",
        render: renderDriveStep({
          warning:
            "Cartão do <strong>slot lateral</strong> com Unlaunch/TWiLight já instalados.",
          nextLabel: "Inspecionar cartão",
          onNext: async () => {
            const ok = await refreshInspect();
            if (!ok) return false;
            if (!state.inspect?.has_twilight) {
              alert(
                "Não foi encontrado TWiLight Menu++ neste cartão. O assistente vai redirecioná-lo para a instalação completa."
              );
              startGoal("sd-new");
              return false;
            }
            return true;
          },
        }),
      },
      {
        id: "backup",
        title: "Backup recomendado",
        where: "PC",
        render: renderBackupOptional,
      },
      {
        id: "update-twl",
        title: "Atualizar TWiLight Menu++",
        where: "PC",
        render: renderUpdateTwilight,
      },
      {
        id: "hiya-install",
        title: "hiyaCFW (instalar ou atualizar)",
        where: "PC",
        render: renderHiyaInstall,
      },
      {
        id: "roms-opt",
        title: "Organizar jogos / limpar (opcional)",
        where: "PC",
        render: renderRomsAndCleanOptional,
      },
      {
        id: "done-upd",
        title: "Atualização concluída",
        where: "PC",
        render: renderDone({
          lines: [
            "Ejete o SD com segurança e volte a colocá-lo no DSi.",
            "Não é necessário reinstalar o Unlaunch se o console já inicia no menu.",
            "Se instalou/atualizou hiyaCFW: NO BUTTON → hiyaCFW; não faça system update.",
          ],
        }),
      },
    ];
  }

  /* ---------- navigation ---------- */

  function mount(id, sc) {
    if (hostId !== id) {
      const old = document.getElementById(hostId);
      if (old) old.innerHTML = "";
    }
    hostId = id || "wizard-root";
    scope = SCOPE_GOALS[sc] ? sc : "guide";
    if (state.goal && !SCOPE_GOALS[scope].includes(state.goal)) resetFlow();
    render();
  }

  function startGoal(goal, brand) {
    resetFlow();
    state.goal = goal;
    if ((goal === "flash-update" || goal === "flash-new") && (brand === "dspico" || brand === "r4" || brand === "gei")) {
      state.brand = brand;
      state.fixedBrand = true;
      steps = buildSteps();
      state.stepIndex = 1;
      render();
      return;
    }
    if (goal === "flash-update" || goal === "flash-new") {
      steps = [{ id: "brand", title: "Qual é o seu flashcard?", where: "PC", render: renderBrandPick }];
    } else {
      steps = buildSteps();
    }
    state.stepIndex = 0;
    render();
  }

  function openGoal(goal, brand) {
    if (window.R1K && R1K.shell && R1K.shell.current() !== "guide") {
      R1K.shell.navigate("guide");
    }
    startGoal(goal, brand);
  }

  function chooseBrand(brand) {
    state.brand = brand === "dspico" ? "dspico" : brand === "gei" ? "gei" : "r4";
    state.fixedBrand = false;
    steps = buildSteps();
    state.stepIndex = 1; // after brand
    render();
  }

  function goHome() {
    resetFlow();
    render();
  }

  function goBack() {
    if (state.fixedBrand && state.stepIndex <= 1) {
      goHome();
      return;
    }
    if (state.stepIndex <= 0) {
      goHome();
      return;
    }
    state.lastError = null;
    state.stepIndex -= 1;
    render();
  }

  async function goNext() {
    state.lastError = null;
    if (state.stepIndex < steps.length - 1) {
      state.stepIndex += 1;
      render();
    }
  }

  /* ---------- API helpers ---------- */

  async function refreshInspect() {
    if (!selectedDrive) {
      alert("Selecione um cartão SD primeiro.");
      return false;
    }
    const gen = renderGen;
    try {
      const api = getApi() || (await waitForApi());
      if (gen !== renderGen) return false;
      const res = await api.inspect_sd(selectedDrive.mount_path);
      if (gen !== renderGen) return false;
      if (!res.success) {
        state.lastError = res.error || "Falha ao inspecionar.";
        render();
        return false;
      }
      state.inspect = res;
      return true;
    } catch (e) {
      if (gen !== renderGen) return false;
      state.lastError = e.message;
      render();
      return false;
    }
  }

  async function refreshKernels() {
    const gen = renderGen;
    try {
      const api = getApi() || (await waitForApi());
      if (gen !== renderGen) return null;
      const res = await api.probe_kernels();
      if (gen !== renderGen) return null;
      state.kernels = res;
      return res;
    } catch (e) {
      if (gen !== renderGen) return null;
      state.kernels = { success: false, error: e.message, r4: [] };
      return state.kernels;
    }
  }

  /* ---------- chrome / render ---------- */

  function render() {
    const root = document.getElementById(hostId);
    if (!root) return;
    renderGen += 1;

    if (!state.goal) {
      root.innerHTML = renderGoalPicker();
      return;
    }

    if (!steps.length) steps = buildSteps();
    const step = steps[state.stepIndex];
    if (!step) {
      goHome();
      return;
    }

    const total = steps.length;
    const idx = state.stepIndex + 1;
    const whereChip =
      step.where === "DSi"
        ? '<span class="chip chip--warn">No DSi</span>'
        : '<span class="chip chip--accent">No PC</span>';

    root.innerHTML = `
      <div class="wizard-chrome space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p class="text-[11px] font-medium text-fg-mute">
              Etapa ${idx} de ${total} · ${escapeHtml(goalTitle(state.goal))}
            </p>
            <div class="wizard-progress mt-2" aria-hidden="true">
              <div class="wizard-progress-bar" style="width:${(idx / total) * 100}%"></div>
            </div>
          </div>
          <div class="flex items-center gap-2">
            ${whereChip}
            <button type="button" class="btn-ghost !text-[11px]" onclick="Wizard.goHome()">Sair</button>
          </div>
        </div>
        <h2 class="text-[17px] font-semibold text-fg leading-snug">${escapeHtml(step.title)}</h2>
        ${state.lastError ? `<div class="note note--warn"><strong>Erro:</strong> ${escapeHtml(state.lastError)}</div>` : ""}
        <div id="wizard-step-body" class="space-y-4"></div>
        <div class="flex flex-wrap gap-2 pt-1">
          <button type="button" class="btn-ghost" onclick="Wizard.goBack()">Etapa anterior</button>
        </div>
      </div>
    `;

    const body = document.getElementById("wizard-step-body");
    step.render(body);
  }

  function renderGoalPicker() {
    return `
      <div class="space-y-5">
        <div>
          <h2 class="wizard-title">O que você quer fazer?</h2>
          <p class="text-[12px] text-fg-mute mt-1.5 leading-relaxed max-w-2xl">
            Escolha o cenário pelo dispositivo ou cartão. O modo principal deste app é o <strong>DSPico</strong>;
            softmod de DSi, Emunand/SDNAND e Flashcards ficam separados para nunca confundir os arquivos do cartão.
          </p>
        </div>
        <div class="guide-grid">
          <article class="guide-choice guide-choice--featured">
            <div class="flex items-center justify-between gap-2 flex-wrap">
              <h3 class="text-[15px] font-semibold text-fg">Preparar ou atualizar DSPico</h3>
              <span class="badge badge--accent">Recomendado</span>
            </div>
            <p class="opt-does">MicroSD do cartucho Slot-1 RP2040 · Pico Launcher + Loader oficiais (SHA-256).</p>
            <p class="opt-when">Use «Preparar do zero» para cartão vazio/novo (formata FAT32) ou «Gerenciar cartão» se já usa DSPico.</p>
            <div class="flex flex-wrap gap-2 pt-1">
              <button type="button" class="btn-primary btn-sm" onclick="Wizard.openGoal('flash-new','dspico')">Preparar do zero</button>
              <button type="button" class="btn-secondary btn-sm" onclick="R1K.shell.go('dspico','cartao')">Atualizar / gerenciar</button>
            </div>
          </article>

          <article class="guide-choice">
            <h3 class="text-[15px] font-semibold text-fg">Desbloquear ou atualizar DSi</h3>
            <p class="opt-does">Cartão SD lateral do console: Memory Pit, cópia da NAND, Unlaunch e TWiLight Menu++.</p>
            <p class="opt-when">DSi / DSi XL. Não use para cartuchos Slot-1 (DSPico ou R4).</p>
            <div class="flex flex-wrap gap-2 pt-1">
              <button type="button" class="btn-primary btn-sm" onclick="Wizard.startGoal('sd-new')">Softmod completo</button>
              <button type="button" class="btn-secondary btn-sm" onclick="Wizard.startGoal('sd-update')">Atualizar menu</button>
            </div>
          </article>

          <article class="guide-choice">
            <h3 class="text-[15px] font-semibold text-fg">Configurar Emunand / SDNAND</h3>
            <p class="opt-does">Pastas Emunand + <code>biosnds7.rom</code> no DSPico, ou hiyaCFW no SD do DSi.</p>
            <p class="opt-when">Use para rodar DSiWare em Emunand ou iniciar a NAND redirecionada.</p>
            <div class="flex flex-wrap gap-2 pt-1">
              <button type="button" class="btn-secondary btn-sm" onclick="R1K.shell.go('emunand','dspico')">Emunand DSPico</button>
              <button type="button" class="btn-ghost btn-sm" onclick="R1K.shell.go('emunand','hiya')">hiyaCFW (SDNAND)</button>
            </div>
          </article>

          <article class="guide-choice">
            <h3 class="text-[15px] font-semibold text-fg">Preparar Flashcard R4</h3>
            <p class="opt-does">Cartuchos Slot-1: Galaxy Eagle i (ge.ndsi.in), R4 e clones compatíveis.</p>
            <p class="opt-when">Use o microSD que vai dentro do cartucho R4, nunca o SD lateral do DSi.</p>
            <div class="flex flex-wrap gap-2 pt-1">
              <button type="button" class="btn-secondary btn-sm" onclick="Wizard.openGoal('flash-new','r4')">Criar do zero</button>
              <button type="button" class="btn-ghost btn-sm" onclick="Wizard.openGoal('flash-update','r4')">Atualizar kernel</button>
            </div>
          </article>
        </div>
        <p class="text-[11px] text-fg-mute leading-relaxed">
          Já sabe exatamente o que gravar no DSi? Abra os
          <button type="button" class="text-accent-fg font-medium" onclick="Wizard.openManualSteps()">passos manuais do Softmod</button>.
        </p>
      </div>
    `;
  }

  /* ---------- step renderers ---------- */

  function renderBrandPick(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-3">
        ${pathBadge("flash")}
        <p class="text-[12px] text-fg-mute leading-relaxed flex-1 min-w-[12rem]">
          Confirme o modelo do cartucho Slot-1. O firmware do DSPico não serve para clones R4 e vice-versa.
        </p>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <button type="button" class="wizard-goal" onclick="Wizard.chooseBrand('dspico')">
          <span class="wizard-goal-text">
            <span class="wizard-goal-title">DSPico</span>
            <span class="opt-does">Pico Launcher + Loader oficiais no microSD (<code>_picoboot.nds</code>, <code>_pico/</code>).</span>
            <span class="opt-when">Cartucho RP2040 (LNH Team).</span>
          </span>
        </button>
        <button type="button" class="wizard-goal" onclick="Wizard.chooseBrand('r4')">
          <span class="wizard-goal-text">
            <span class="wizard-goal-title">R4 / clone R4</span>
            <span class="opt-does">Wood R4 1.62 ou cópia a partir de uma pasta local em Downloads.</span>
            <span class="opt-when">Cartuchos R4 / R4i originais ou clones compatíveis.</span>
          </span>
        </button>
        <button type="button" class="wizard-goal" onclick="Wizard.chooseBrand('gei')">
          <span class="wizard-goal-text">
            <span class="wizard-goal-title">Galaxy Eagle i (GEi)</span>
            <span class="opt-does">AKMenu-Next + nds-bootstrap (download automático) ou kernel GEi v4.2 local.</span>
            <span class="opt-when">Cartucho com <code>www.ge.ndsi.in</code> no adesivo.</span>
          </span>
        </button>
      </div>
    `;
  }

  function renderDriveStep({ warning, nextLabel, onNext }) {
    return (el) => {
      el.innerHTML = `
        <div class="note note--warn">${warning}</div>
        ${drivePanelHtml()}
        <button type="button" class="btn-primary wizard-cta" id="wiz-drive-next">${nextLabel || "Continuar"}</button>
      `;
      bindDrivePanel();
      document.getElementById("wiz-drive-next").onclick = async () => {
        if (!selectedDrive) {
          alert("Selecione um cartão SD primeiro.");
          return;
        }
        if (onNext) {
          const ok = await onNext();
          if (!ok) return;
        }
        goNext();
      };
    };
  }

  function driveSummaryText() {
    if (typeof selectedDrive === "undefined" || !selectedDrive) {
      return "Nenhum cartão escolhido. Conecte o SD e escolha-o na barra de cima.";
    }
    const d = selectedDrive;
    return `${d.name || d.mount_path} · ${d.fs_type || "?"} · ${d.total_size_gb} GB (livre ${d.free_size_gb} GB)`;
  }

  function drivePanelHtml() {
    return `
      <section class="panel p-4 drive-panel" id="wizard-drive-panel">
        <h3 class="section-label">Cartão SD</h3>
        <p id="wizard-drive-summary" class="text-[13px] text-fg mt-1">${escapeHtml(driveSummaryText())}</p>
        <p class="text-[11px] text-fg-mute mt-1">Para trocar de cartão, use o seletor na barra de cima.</p>
      </section>
    `;
  }

  function bindDrivePanel() {
    const el = document.getElementById("wizard-drive-summary");
    if (el) el.textContent = driveSummaryText();
  }

  function renderFormatWarn(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">
        ${pathBadge("flash")}
        <span class="risk-chip">Apaga tudo</span>
      </div>
      <p class="opt-does">
        Formata o MicroSD em <strong>FAT32</strong> (MBR, cluster 32&nbsp;KB), o formato esperado por flashcards e pela Câmera do DSi.
      </p>
      ${glossBlock(
        "FAT32",
        "Sistema de arquivos do cartão. A Câmera do DSi e a maioria dos flashcards só funcionam bem em FAT32 (não exFAT)."
      )}
      <div class="note note--warn mt-3">
        <strong>Atenção:</strong> formatar apaga <em>todos</em> os dados do volume selecionado.
        Confirme que é o MicroSD do cartucho — não o disco do sistema. No Windows pode ser necessário Administrador.
      </div>
      ${drivePanelHtml()}
      <ol class="guide-list list-decimal">
        <li>Confirme o volume selecionado abaixo.</li>
        <li>Clique em Formatar FAT32 e confirme o diálogo.</li>
        <li>Aguarde terminar — depois será preciso selecionar a unidade de novo.</li>
      </ol>
      <button type="button" class="btn-primary wizard-cta btn-primary--ok" id="wiz-format">Formatar FAT32 (apaga o cartão)</button>
    `;
    bindDrivePanel();
    document.getElementById("wiz-format").onclick = async () => {
      const res = await confirmFormat();
      if (res && res.success) goNext();
    };
  }

  function renderReinsert({ text }) {
    return (el) => {
      el.innerHTML = `
        <p class="text-[12px] text-fg-mute leading-relaxed">${text}</p>
        ${drivePanelHtml()}
        <button type="button" class="btn-primary wizard-cta" id="wiz-reinsert-next">Cartão selecionado — continuar</button>
      `;
      bindDrivePanel();
      document.getElementById("wiz-reinsert-next").onclick = () => {
        if (!selectedDrive) {
          alert("Atualize a lista e selecione o cartão.");
          return;
        }
        goNext();
      };
    };
  }

  function renderBackupOptional(el) {
    el.innerHTML = `
      <p class="opt-does">
        Copia o conteúdo do cartão para a Área de Trabalho antes de gravar. Recomendado se já tiver jogos ou saves.
      </p>
      <p class="opt-when">Pode pular se o cartão estiver vazio ou se já tiver cópia em outro lugar.</p>
      ${drivePanelHtml()}
      <div class="flex flex-col sm:flex-row gap-2">
        <button type="button" class="btn-primary wizard-cta" id="wiz-backup">Fazer backup para o Desktop</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-backup-skip">Pular backup</button>
      </div>
    `;
    bindDrivePanel();
    document.getElementById("wiz-backup").onclick = async () => {
      const res = await runMountOp({ method: "backup" });
      if (res.success) goNext();
    };
    document.getElementById("wiz-backup-skip").onclick = () => goNext();
  }

  function renderKernelPrep(el) {
    const isDspico = state.brand === "dspico";
    const isGei = state.brand === "gei";

    if (isDspico) {
      el.innerHTML = `
        <div class="flex items-center gap-2 flex-wrap mb-2">${pathBadge("flash")}</div>
        <p class="opt-does">
          O app baixa automaticamente o <strong>Pico Launcher</strong> e o <strong>Pico Loader DSPICO</strong>
          oficiais (SHA-256 pinado) e monta <code>_picoboot.nds</code> + <code>_pico/</code> no microSD.
        </p>
        <div class="note note--warn">
          O firmware <code>.uf2</code> do cartucho deve já estar gravado (fora deste assistente). Este passo só prepara o microSD.
        </div>
        <ol class="guide-list list-decimal">
          <li>Confirme que selecionou o MicroSD do cartucho DSPico.</li>
          <li>Continue para escrever o pacote no cartão.</li>
        </ol>
        <button type="button" class="btn-primary wizard-cta" id="wiz-kernel-next">Continuar para instalar</button>
      `;
      document.getElementById("wiz-kernel-next").onclick = () => goNext();
      return;
    }

    if (isGei) {
      el.innerHTML = `
        <div class="flex items-center gap-2 flex-wrap mb-2">${pathBadge("flash")}</div>
        <p class="opt-does">
          Escolha o sistema para o <strong>Galaxy Eagle i (www.ge.ndsi.in)</strong>:
          o <strong>AKMenu-Next + nds-bootstrap</strong> é baixado automaticamente com SHA-256 verificado e oferece a maior compatibilidade de jogos no DS/DSi.
        </p>
        <div class="space-y-2 my-3">
          <label class="choice">
            <input type="radio" name="gei-mode" value="akmenu" ${state.geiMode !== "legacy" ? "checked" : ""}>
            <span>
              <span class="choice-title">AKMenu-Next + nds-bootstrap (recomendado)</span>
              <span class="choice-sub">Download automático · autoboot Galaxy Eagle · jogos em <code>Games/</code></span>
            </span>
          </label>
          <label class="choice">
            <input type="radio" name="gei-mode" value="legacy" ${state.geiMode === "legacy" ? "checked" : ""}>
            <span>
              <span class="choice-title">Kernel original GEi v4.2 (pasta local)</span>
              <span class="choice-sub">Usa <code>~/Downloads/GEiv4.2_EN</code> ou pasta escolhida abaixo</span>
            </span>
          </label>
        </div>
        <div id="wiz-gei-local-box" class="${state.geiMode === "legacy" ? "" : "hidden"} space-y-2 mb-3">
          <div id="wiz-gei-status" class="text-[12px] text-fg-mute">Verificando pasta GEiv4.2_EN…</div>
          <button type="button" class="btn-secondary btn-sm" id="wiz-gei-pick">Escolher pasta GEiv4.2_EN…</button>
        </div>
        <button type="button" class="btn-primary wizard-cta" id="wiz-kernel-next">Continuar para instalar</button>
      `;
      const localBox = document.getElementById("wiz-gei-local-box");
      const statusEl = document.getElementById("wiz-gei-status");
      const syncBox = () => {
        if (localBox) localBox.classList.toggle("hidden", state.geiMode !== "legacy");
      };
      el.querySelectorAll('input[name="gei-mode"]').forEach((inp) => {
        inp.addEventListener("change", () => {
          state.geiMode = inp.value === "legacy" ? "legacy" : "akmenu";
          syncBox();
        });
      });
      const pickBtn = document.getElementById("wiz-gei-pick");
      if (pickBtn) {
        pickBtn.onclick = async () => {
          const api = getApi() || (await waitForApi());
          const picked = await api.pick_folder();
          if (!picked || picked.cancelled || !picked.path) return;
          state.geiSource = picked.path;
          if (statusEl) statusEl.textContent = `Pasta selecionada: ${picked.path}`;
        };
      }
      (async () => {
        const gen = renderGen;
        const res = await refreshKernels();
        if (gen !== renderGen || !statusEl || !statusEl.isConnected) return;
        if (state.geiSource) {
          statusEl.textContent = `Pasta selecionada: ${state.geiSource}`;
        } else if (res && res.gei && res.gei.ready) {
          statusEl.textContent = `Pasta detectada: ${res.gei.path}`;
        } else {
          statusEl.textContent =
            "Nenhuma pasta GEiv4.2_EN detectada em Downloads. Escolha uma pasta local ou use AKMenu-Next.";
        }
      })();
      document.getElementById("wiz-kernel-next").onclick = () => goNext();
      return;
    }

    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">${pathBadge("flash")}</div>
      <div class="note">
        O Wood R4 1.62 pode ser instalado direto na etapa seguinte. Se o seu clone exigir outro firmware,
        extraia o zip oficial do modelo para a pasta <code>Downloads</code> e selecione abaixo.
      </div>
      <ol class="guide-list list-decimal">
        <li>Opcional: extraia o firmware exato do seu clone R4 para Downloads.</li>
        <li>Clique em Procurar em Downloads para usar uma pasta local, ou avance direto para usar Wood R4.</li>
      </ol>
      <div id="wiz-kernel-status" class="text-[12px] text-fg-mute">Procurando em Downloads…</div>
      <div class="flex flex-col sm:flex-row gap-2">
        <button type="button" class="btn-secondary wizard-cta" id="wiz-probe">Procurar em Downloads</button>
        <button type="button" class="btn-primary wizard-cta" id="wiz-kernel-next">Continuar</button>
      </div>
    `;
    const next = document.getElementById("wiz-kernel-next");
    const status = document.getElementById("wiz-kernel-status");

    async function probe() {
      const gen = renderGen;
      const res = await refreshKernels();
      if (gen !== renderGen || !res || !status.isConnected) return;
      const list = res.r4 || [];
      if (!list.length) {
        status.innerHTML =
          '<span class="text-fg-mute">Nenhuma pasta R4 local encontrada em Downloads (será usado Wood R4 1.62).</span>';
        state.r4Source = "";
        return;
      }
      status.innerHTML =
        `<p class="mb-2">Pastas encontradas (ou deixe em Wood R4):</p>` +
        `<label class="choice mb-2">
          <input type="radio" name="r4-src" value="" checked>
          <span>
            <span class="choice-title">Wood R4 1.62 (oficial)</span>
            <span class="choice-sub">Instala Wood R4 v1.62 verificado</span>
          </span>
        </label>` +
        list
          .map(
            (k) => `
          <label class="choice mb-2">
            <input type="radio" name="r4-src" value="${escapeHtml(k.path)}">
            <span>
              <span class="choice-title">${escapeHtml(k.name)}</span>
              <span class="choice-sub">${escapeHtml(k.path)} · ${(k.files || []).length} arquivos, ${(k.dirs || []).length} pastas</span>
            </span>
          </label>`
          )
          .join("");
      state.r4Source = "";
      status.querySelectorAll('input[name="r4-src"]').forEach((inp) => {
        inp.addEventListener("change", () => {
          state.r4Source = inp.value;
        });
      });
    }

    document.getElementById("wiz-probe").onclick = probe;
    next.onclick = () => {
      const sel = document.querySelector('input[name="r4-src"]:checked');
      state.r4Source = sel ? sel.value : state.r4Source || "";
      goNext();
    };
    probe();
  }

  function renderKernelInstall(el) {
    const isDspico = state.brand === "dspico";
    const isGei = state.brand === "gei";
    const isGeiLegacy = isGei && state.geiMode === "legacy";
    const writes = isDspico
      ? [
          "<code>_picoboot.nds</code> e pasta <code>_pico/</code> (Pico Launcher + Loader)",
          "Pasta <code>Games/</code> para ROMs (se ainda não existir)",
        ]
      : isGei && !isGeiLegacy
        ? [
            "<code>boot.nds</code> e pasta <code>_nds/</code> (AKMenu-Next + nds-bootstrap)",
            "Autoboot Galaxy Eagle na raiz (<code>_ds_menu.dat</code>, <code>_DS_MENU.INI</code>, <code>_MENU_.nds</code>, <code>_MENU_B.nds</code>)",
            "Pastas <code>Games/</code> e <code>_nds/akmenunext/cheats/</code>",
          ]
        : isGeiLegacy
          ? [
              "Arquivos do kernel GEi v4.2 (<code>_DS_MENU.DAT</code>, <code>_DS_MSHL.NDS</code>, <code>_SYSTEM_/</code>)",
            ]
          : [
              "Arquivos do kernel R4 (Wood R4 1.62 ou pasta local selecionada)",
              "Não copia pastas <code>roms/</code> da origem",
            ];
    const originNote = isDspico
      ? ""
      : isGei && !isGeiLegacy
        ? `<div class="note">Origem: <code>AKMenu-Next + nds-bootstrap (pinado oficial)</code></div>`
        : isGeiLegacy
          ? `<div class="note">Origem: <code>${escapeHtml(state.geiSource || "Downloads/GEiv4.2_EN (auto)")}</code></div>`
          : `<div class="note">Origem: <code>${escapeHtml(state.r4Source || "Wood R4 1.62 (oficial)")}</code></div>`;
    const ctaLabel = isDspico
      ? "Escrever pacote DSPico no microSD"
      : isGei && !isGeiLegacy
        ? "Instalar AKMenu-Next + nds-bootstrap no microSD"
        : isGeiLegacy
          ? "Escrever kernel GEi v4.2 no microSD"
          : "Escrever kernel R4 no microSD";
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">${pathBadge("flash")}</div>
      <p class="opt-does">
        ${
          isDspico
            ? "Baixa (se necessário), verifica e copia o pacote DSPico oficial para o MicroSD do cartucho."
            : isGei && !isGeiLegacy
              ? "Baixa (se necessário), verifica SHA-256 e instala o AKMenu-Next + nds-bootstrap com autoboot Galaxy Eagle no MicroSD."
              : "Copia e verifica os arquivos do kernel para o MicroSD selecionado."
        }
      </p>
      ${writesList(writes)}
      ${
        isDspico
          ? `<div class="note note--warn">O firmware <code>.uf2</code> do cartucho não é gravado aqui — só o conteúdo do microSD.</div>`
          : ""
      }
      ${drivePanelHtml()}
      ${originNote}
      <button type="button" class="btn-primary wizard-cta" id="wiz-install-k">
        ${ctaLabel}
      </button>
    `;
    bindDrivePanel();
    document.getElementById("wiz-install-k").onclick = async () => {
      const res = isDspico
        ? await runMountOp({ method: "setup_dspico" })
        : isGei && !isGeiLegacy
          ? await runMountOp({ method: "setup_gei_akmenu" })
          : isGeiLegacy
            ? await runMountOp({ method: "setup_gei", sourceDir: state.geiSource || "" })
            : await runMountOp({ method: "setup_r4", sourceDir: state.r4Source || "" });
      if (res.success) {
        alert(
          isDspico
            ? "MicroSD DSPico pronto. Ejete com segurança e coloque-o no cartucho."
            : isGei && !isGeiLegacy
              ? "MicroSD Galaxy Eagle i pronto com AKMenu-Next + nds-bootstrap. Coloque suas ROMs .nds na pasta Games/ e ejete com segurança."
              : "Kernel instalado. Ejete o cartão com segurança quando terminar as etapas seguintes."
        );
        goNext();
      } else {
        state.lastError = res.error || "Falha na instalação.";
        render();
      }
    };
  }

  function renderHiyaInstall(el) {
    el.innerHTML = `
      <div class="note">Inspecionando o cartão…</div>
    `;
    (async () => {
      const gen = renderGen;
      await refreshInspect();
      if (gen !== renderGen || !el.isConnected) return;

      const hasHiya = !!(state.inspect && state.inspect.has_hiya);
      const dumps = (state.inspect && state.inspect.nand_dumps) || [];
      const plausible = dumps.filter((d) => d && d.plausible);
      const nandHint = plausible.length
        ? `Cópia no cartão: <code>${escapeHtml(plausible[0].rel_path)}</code> (${escapeHtml(String(plausible[0].size_mb))} MiB)`
        : "Sem <code>DT*/nand.bin</code> no cartão — copie o dump para o SD ou volte a fazer o dump no DSi.";

      el.innerHTML = `
        <div class="flex items-center gap-2 flex-wrap mb-2">
          ${pathBadge("dsi")}
          <span class="opt-tech">hiyaCFW · SDNAND</span>
        </div>
        <p class="opt-does">
          Monta uma cópia do sistema do DSi <strong>no cartão</strong> a partir do <code>nand.bin</code>.
          O app <strong>não</strong> grava na memória interna do console.
        </p>
        <p class="opt-when">Quando usar: depois do Unlaunch, com dump válido e ~512&nbsp;MB livres. Pode demorar vários minutos.</p>
        ${glossBlock(
          "hiyaCFW",
          "Permite rodar o menu do sistema a partir do SD (SDNAND), em vez de só da memória interna. Requer Unlaunch e o dump que fez com o dumpTool."
        )}
        ${glossBlock(
          "NAND",
          "Memória interna do DSi. O arquivo <code>nand.bin</code> é a backup (~240&nbsp;MiB) feita pelo dumpTool."
        )}
        ${writesList([
          "Árvore SDNAND e <code>hiya.dsi</code> (pipeline TWLMagician pinado)",
          "Não altera a SysNAND / Unlaunch já instalado",
        ])}
        <p class="text-[12px] text-fg-mute leading-relaxed">${nandHint}</p>
        ${drivePanelHtml()}
        <div class="flex flex-col sm:flex-row gap-2 flex-wrap">
          <button type="button" class="btn-primary wizard-cta btn-primary--ok" id="wiz-hiya" ${
            plausible.length || hasHiya ? "" : "disabled"
          }>
            ${hasHiya && !plausible.length ? "Atualizar hiyaCFW no SD" : "Escrever hiyaCFW no SD"}
          </button>
          <button type="button" class="btn-secondary wizard-cta" id="wiz-hiya-skip">Pular hiyaCFW</button>
        </div>
        <div class="note note--ok mt-3">
          Depois no DSi: Unlaunch <strong>A+B</strong> → OPTIONS → <strong>NO BUTTON</strong> → hiyaCFW.
          Não faça system update.
        </div>
      `;
      bindDrivePanel();
      document.getElementById("wiz-hiya-skip").onclick = () => goNext();
      document.getElementById("wiz-hiya").onclick = async () => {
        const nandRel = plausible.length ? plausible[0].rel_path : "";
        const res = await runMountOp({
          method: "setup_hiya",
          nandRelPath: nandRel,
          updateOnly: hasHiya && !plausible.length,
        });
        if (res && res.success) {
          alert(
            "hiyaCFW no SD. Configure Unlaunch: NO BUTTON → hiyaCFW. Não atualize o sistema."
          );
          goNext();
        } else if (res && res.error !== "cancelled") {
          state.lastError = (res && res.error) || "Falha na instalação hiyaCFW.";
          render();
        }
      };
    })();
  }

  function organizeLayoutChoicesHtml(namePrefix) {
    const name = namePrefix || "wiz-organize-layout";
    return `
      <p class="text-[11px] font-medium text-fg-soft mb-2">Como organizar</p>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-2 mb-3">
        <label class="choice">
          <input type="radio" name="${name}" value="console" checked>
          <span>
            <span class="choice-title">Por console</span>
            <span class="choice-sub"><code>/roms/nds/</code></span>
          </span>
        </label>
        <label class="choice">
          <input type="radio" name="${name}" value="franchise">
          <span>
            <span class="choice-title">Por franquia</span>
            <span class="choice-sub"><code>/roms/Pokemon/</code>…</span>
          </span>
        </label>
        <label class="choice">
          <input type="radio" name="${name}" value="both">
          <span>
            <span class="choice-title">Console + franquia</span>
            <span class="choice-sub"><code>/roms/nds/Pokemon/</code></span>
          </span>
        </label>
      </div>`;
  }

  function selectedOrganizeLayout(namePrefix) {
    const name = namePrefix || "wiz-organize-layout";
    return (
      document.querySelector(`input[name="${name}"]:checked`)?.value || "console"
    );
  }

  function renderRomsOptional(el) {
    el.innerHTML = `
      <p class="opt-does">
        Se já copiou jogos para o cartão, organiza-os conforme a opção abaixo (cria pastas e remove as vazias). Saves e estados GameYob vão com o jogo. Apps em <code>/roms/apps/</code>.
      </p>
      <p class="opt-when">Pode pular e copiar os jogos depois — esta etapa é opcional.</p>
      ${drivePanelHtml()}
      ${organizeLayoutChoicesHtml("wiz-organize-layout")}
      <div class="flex flex-col sm:flex-row gap-2">
        <button type="button" class="btn-primary wizard-cta" id="wiz-roms">Organizar jogos no cartão</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-roms-skip">Pular</button>
      </div>
    `;
    bindDrivePanel();
    document.getElementById("wiz-roms").onclick = async () => {
      const res = await runMountOp({
        method: "organize_roms",
        layout: selectedOrganizeLayout("wiz-organize-layout"),
      });
      if (res.success || res.error === "cancelled") {
        if (res.success) goNext();
      }
    };
    document.getElementById("wiz-roms-skip").onclick = () => goNext();
  }

  function renderDspicoGamesOptional(el) {
    el.innerHTML = `
      <p class="opt-does">
        O Pico Launcher navega o cartão pelas pastas por sistema em <code>Games/</code> (<code>nds</code>, <code>gba</code>, <code>gb</code>…).
        Ao adicionar jogos aqui, o app verifica duplicatas e baixa capas automáticas quando disponíveis.
      </p>
      <p class="opt-when">Opcional: pode avançar e gerenciar jogos e capas depois em <strong>DSPico → Biblioteca</strong>.</p>
      ${drivePanelHtml()}
      <div class="flex flex-col sm:flex-row gap-2 flex-wrap">
        <button type="button" class="btn-primary wizard-cta" id="wiz-dspico-games">Adicionar jogos…</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-roms-skip">Concluir</button>
        <button type="button" class="btn-ghost wizard-cta" id="wiz-open-dspico">Abrir Biblioteca</button>
      </div>
    `;
    bindDrivePanel();
    document.getElementById("wiz-dspico-games").onclick = async () => {
      if (typeof Dspico !== "undefined" && Dspico.addGames) {
        await Dspico.addGames();
      }
    };
    document.getElementById("wiz-roms-skip").onclick = () => goNext();
    document.getElementById("wiz-open-dspico").onclick = () => {
      if (window.R1K && R1K.shell) R1K.shell.go("dspico", "biblioteca");
    };
  }

  function renderRomsAndCleanOptional(el) {
    el.innerHTML = `
      <p class="opt-does">Opcional: organizar ROMs ou limpar arquivos lixo do macOS (<code>._*</code>, <code>.DS_Store</code>).</p>
      ${drivePanelHtml()}
      ${organizeLayoutChoicesHtml("wiz-organize-layout-clean")}
      <div class="flex flex-col sm:flex-row gap-2 flex-wrap">
        <button type="button" class="btn-primary wizard-cta" id="wiz-roms">Organizar jogos</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-clean">Limpar metadados</button>
        <button type="button" class="btn-ghost wizard-cta" id="wiz-roms-skip">Continuar sem alterar</button>
      </div>
    `;
    bindDrivePanel();
    document.getElementById("wiz-roms").onclick = async () => {
      await runMountOp({
        method: "organize_roms",
        layout: selectedOrganizeLayout("wiz-organize-layout-clean"),
      });
    };
    document.getElementById("wiz-clean").onclick = async () => {
      await runMountOp({ method: "clean_sd" });
    };
    document.getElementById("wiz-roms-skip").onclick = () => goNext();
  }

  function renderDone({ lines }) {
    return (el) => {
      el.innerHTML = `
        <div class="note note--ok">
          <strong>Concluído.</strong>
        </div>
        <ol class="guide-list list-decimal">
          ${lines.map((l) => `<li>${l}</li>`).join("")}
        </ol>
        <button type="button" class="btn-primary wizard-cta" onclick="Wizard.goHome()">Voltar ao início</button>
      `;
    };
  }

  function renderModelCheck(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">${pathBadge("dsi")}</div>
      <p class="opt-does">
        Este softmod (exploit da Câmera + Unlaunch) só funciona em <strong>Nintendo DSi</strong> ou <strong>DSi XL / LL</strong>
        (etiqueta <code>TWL-001</code> ou <code>UTL-001</code>).
      </p>
      <div class="note note--warn">
        DS, DS Lite, 3DS e DSi de desenvolvimento <strong>não</strong> são suportados aqui.
        Nas etapas longas, mantenha a bateria carregada (LED não vermelho).
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
        <button type="button" class="btn-primary wizard-cta" id="wiz-dsi-yes">Sim — é um DSi / DSi XL</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-dsi-no">Não — outro modelo</button>
      </div>
    `;
    document.getElementById("wiz-dsi-yes").onclick = () => goNext();
    document.getElementById("wiz-dsi-no").onclick = () => {
      alert(
        "Este assistente não se aplica ao seu modelo. Consulte guias específicos para DS Lite / 3DS."
      );
      goHome();
    };
  }

  function renderCameraPick(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">${pathBadge("dsi")}</div>
      <p class="opt-does">
        Isto escolhe o arquivo do exploit (<strong>Memory Pit</strong>) — <em>não</em> é sobre rede social.
        No DSi, abra a Câmera e veja se aparece o ícone do Facebook na barra inferior.
      </p>
      ${glossBlock(
        "Memory Pit",
        "Exploit que abre ao ver o Álbum da Câmera com o cartão SD. O arquivo <code>pit.bin</code> precisa corresponder à versão do app Câmera (com ou sem Facebook)."
      )}
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-2 mt-3">
        <label class="choice">
          <input type="radio" name="wiz-cam" value="facebook">
          <span>
            <span class="choice-title">Com Facebook</span>
            <span class="choice-sub">Típico 1.4+ EUA / Europa</span>
          </span>
        </label>
        <label class="choice">
          <input type="radio" name="wiz-cam" value="no-facebook">
          <span>
            <span class="choice-title">Sem Facebook</span>
            <span class="choice-sub">1.0–1.3 / maioria JP</span>
          </span>
        </label>
      </div>
      <button type="button" class="btn-primary wizard-cta mt-2" id="wiz-cam-next">Continuar com esta versão</button>
    `;
    document.getElementById("wiz-cam-next").onclick = () => {
      const v = document.querySelector('input[name="wiz-cam"]:checked')?.value;
      if (!v) {
        alert("Escolha se a câmera tem ou não Facebook.");
        return;
      }
      state.hasFacebook = v === "facebook";
      goNext();
    };
  }

  function renderDcimFat(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">${pathBadge("dsi")}</div>
      <p class="opt-does">
        A Câmera precisa de <strong>FAT32</strong>. A pasta <code>DCIM</code> na raiz bloqueia o exploit —
        o assistente pode renomeá-la (as fotos <strong>não</strong> são apagadas).
      </p>
      ${drivePanelHtml()}
      <div id="wiz-dcim-status" class="text-[12px] text-fg-mute">Clique em Verificar.</div>
      <div class="flex flex-col sm:flex-row gap-2 flex-wrap">
        <button type="button" class="btn-secondary wizard-cta" id="wiz-check">Verificar cartão</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-dcim" disabled>Mover pasta DCIM</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-fmt" disabled>Formatar FAT32</button>
        <button type="button" class="btn-primary wizard-cta" id="wiz-dcim-next" disabled>Cartão pronto — continuar</button>
      </div>
    `;
    bindDrivePanel();
    const status = document.getElementById("wiz-dcim-status");
    const btnDcim = document.getElementById("wiz-dcim");
    const btnFmt = document.getElementById("wiz-fmt");
    const btnNext = document.getElementById("wiz-dcim-next");

    async function check() {
      const gen = renderGen;
      const ok = await refreshInspect();
      if (gen !== renderGen || !ok || !status.isConnected) return;
      const i = state.inspect;
      let msgs = [];
      msgs.push(`Sistema: ${i.fs_type} ${i.is_fat32 ? "(FAT32 OK)" : "(precisa FAT32)"}`);
      if (i.over_32gb) {
        msgs.push(
          "Aviso: cartão &gt;32 GB — a Câmera/Unlaunch podem falhar; preferir SDHC até 32 GB."
        );
      }
      if (i.has_dcim) {
        msgs.push("Pasta DCIM na raiz — deve ser movida antes do Passo 1.");
        btnDcim.disabled = false;
      } else {
        btnDcim.disabled = true;
      }
      btnFmt.disabled = !!i.is_fat32;
      const ready = i.is_fat32 && !i.has_dcim;
      btnNext.disabled = !ready;
      status.innerHTML = msgs.map((m) => `<div>${m}</div>`).join("");
    }

    document.getElementById("wiz-check").onclick = check;
    btnDcim.onclick = async () => {
      const res = await runMountOp({ method: "quarantine_dcim" });
      if (res.success) await check();
    };
    btnFmt.onclick = async () => {
      const res = await confirmFormat();
      if (res && res.success) {
        alert("Cartão formatado. Atualize a lista, selecione de novo e Verifique.");
        await fetchDrives();
        await check();
      }
    };
    btnNext.onclick = () => goNext();
    check();
  }

  function renderStage1(el) {
    const fb =
      state.hasFacebook === true
        ? "Com Facebook"
        : state.hasFacebook === false
          ? "Sem Facebook"
          : "?";
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">
        ${pathBadge("dsi")}
        <span class="chip chip--accent">Passo 1</span>
      </div>
      <p class="opt-does">
        Prepara o SD para o exploit da Câmera e o programa que guarda a cópia da memória interna (dumpTool).
        Na 1ª vez precisa de Internet (downloads pinados).
      </p>
      ${glossBlock(
        "Memory Pit",
        "O arquivo <code>pit.bin</code> escolhido pela versão da Câmera (${fb}). Pit errado = Álbum normal, sem exploit."
      )}
      ${writesList([
        `<code>pit.bin</code> do Memory Pit (${fb})`,
        "<code>boot.nds</code> — dumpTool",
        "<code>unlaunch-installer.dsi</code> (preparado para o Passo 2)",
      ])}
      ${drivePanelHtml()}
      <button type="button" class="btn-primary wizard-cta" id="wiz-s1">Escrever Passo 1 no SD</button>
    `;
    bindDrivePanel();
    document.getElementById("wiz-s1").onclick = async () => {
      if (state.hasFacebook === null) {
        alert("Volte e escolha a versão da câmera.");
        return;
      }
      const res = await runMountOp({
        method: "setup_nand_dump",
        hasFacebook: state.hasFacebook,
      });
      if (res.success) {
        alert(
          "Passo 1 concluído. Ejete o SD com segurança e coloque-o no slot lateral do DSi."
        );
        goNext();
      } else {
        state.lastError = res.error || "Falha no Passo 1.";
        render();
      }
    };
  }

  function renderExploitDsi(el) {
    el.innerHTML = `
      <ol class="guide-list list-decimal">
        <li>Insira o SD no <strong>slot lateral</strong> do DSi e ligue o console.</li>
        <li>Abra a <strong>Câmera Nintendo DSi</strong>.</li>
        <li>Toque no ícone do <strong>cartão SD</strong> (canto superior direito).</li>
        <li>Abra o <strong>Álbum</strong> com o botão grande à direita.</li>
      </ol>
      <div class="space-y-2">
        <div class="note note--ok"><strong>Tela magenta</strong> — exploit correto; deve aparecer o dumpTool.</div>
        <div class="note note--warn"><strong>Tela verde</strong> — falta <code>boot.nds</code>. Volte ao PC e refaça o Passo 1.</div>
        <div class="note"><strong>Álbum normal</strong> — pit errado (Facebook) ou ainda existe pasta <code>DCIM</code>.</div>
      </div>
      <button type="button" class="btn-primary wizard-cta" id="wiz-exploit-next">Já abriu o dumpTool</button>
    `;
    document.getElementById("wiz-exploit-next").onclick = () => goNext();
  }

  function renderNandDumpDsi(el) {
    el.innerHTML = `
      <p class="opt-does">
        O dumpTool grava uma cópia da memória interna (~240&nbsp;MiB) em uma pasta <code>DT…</code> no SD.
        Salve-a depois em outro lugar — é a sua rede de segurança antes do Unlaunch.
      </p>
      ${glossBlock(
        "NAND",
        "Memória interna do DSi. O Unlaunch grava nesta memória; o dump (<code>nand.bin</code>) permite recuperar ou instalar hiyaCFW."
      )}
      <ol class="guide-list list-decimal">
        <li>No dumpTool, pressione <strong>A</strong> para iniciar o backup (~7 minutos).</li>
        <li><strong>Não desligue</strong> o console nem retire o SD.</li>
        <li>Quando terminar, pressione <strong>START</strong> e desligue o DSi.</li>
      </ol>
      <div class="note note--warn">Copie a pasta DT… para o Desktop no próximo passo, se ainda não o fez.</div>
      <button type="button" class="btn-primary wizard-cta" id="wiz-nand-next">Já terminei o dump — vou ao PC</button>
    `;
    document.getElementById("wiz-nand-next").onclick = () => goNext();
  }

  function renderNandVerify(el) {
    el.innerHTML = `
      <p class="opt-does">
        Volte a inserir o SD no PC e confirme que existe <code>DT…/nand.bin</code> (~240&nbsp;MB) antes de continuar.
      </p>
      ${drivePanelHtml()}
      <div id="wiz-nand-status" class="text-[12px] text-fg-mute">Ainda não verificado.</div>
      <label class="choice mt-2">
        <input type="checkbox" id="wiz-nand-risk">
        <span>
          <span class="choice-title text-warn">Avançar sem dump neste cartão (risco)</span>
          <span class="choice-sub">Só se já tiver nand.bin em outro lugar. Não recomendado.</span>
        </span>
      </label>
      <div class="flex flex-col sm:flex-row gap-2 mt-2">
        <button type="button" class="btn-secondary wizard-cta" id="wiz-nand-check">Verificar dump no SD</button>
        <button type="button" class="btn-primary wizard-cta" id="wiz-nand-go" disabled>Continuar</button>
      </div>
    `;
    bindDrivePanel();
    const status = document.getElementById("wiz-nand-status");
    const go = document.getElementById("wiz-nand-go");
    const risk = document.getElementById("wiz-nand-risk");

    function updateGate() {
      const has = state.inspect?.has_nand_dump;
      go.disabled = !(has || risk.checked);
    }

    document.getElementById("wiz-nand-check").onclick = async () => {
      const gen = renderGen;
      const ok = await refreshInspect();
      if (gen !== renderGen || !ok || !status.isConnected) return;
      const dumps = state.inspect.nand_dumps || [];
      if (state.inspect.has_nand_dump) {
        status.innerHTML = dumps
          .map(
            (d) =>
              `<div class="text-ok">Encontrado ${escapeHtml(d.folder)}/nand.bin (${d.size_mb} MB)${d.has_sha1 ? " + sha1" : ""}</div>`
          )
          .join("");
        status.innerHTML +=
          '<p class="mt-1 text-fg-mute">Copie a pasta DT… para o Desktop antes de continuar, se ainda não o fez.</p>';
      } else if (dumps.length) {
        status.innerHTML =
          '<span class="text-warn">Pasta DT encontrada mas nand.bin parece incompleto.</span>';
      } else {
        status.innerHTML =
          '<span class="text-warn">Nenhum DT…/nand.bin encontrado. Repita o dump no DSi.</span>';
      }
      updateGate();
    };
    risk.onchange = updateGate;
    go.onclick = () => {
      state.skipNandRisk = risk.checked && !state.inspect?.has_nand_dump;
      goNext();
    };
  }

  function renderStage2(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">
        ${pathBadge("dsi")}
        <span class="chip chip--ok">Passo 2</span>
      </div>
      <p class="opt-does">
        Coloca o menu de jogos (TWiLight Menu++) e o instalador seguro do Unlaunch no SD.
        Na 1ª vez precisa de Internet.
      </p>
      ${glossBlock(
        "Unlaunch",
        "Bootloader permanente na memória interna do DSi. É a <strong>única</strong> etapa deste kit que grava no console — há um risco pequeno de brick; só avance com o dump feito."
      )}
      ${writesList([
        "TWiLight Menu++ (<code>BOOT.NDS</code>, pasta <code>_nds/</code>, …)",
        "<code>unlaunch-installer.dsi</code> na raiz",
        "dumpTool movido para <code>dumptool.nds</code> (se existir)",
      ])}
      <div class="note note--warn">
        Se o firmware do DSi for exatamente <strong>1.4.2</strong>, o guia oficial recomenda atualizar o sistema nas Configurações antes do Unlaunch. Não automatizamos esse passo.
      </div>
      ${drivePanelHtml()}
      <button type="button" class="btn-primary wizard-cta btn-primary--ok" id="wiz-s2">Escrever Passo 2 no SD</button>
    `;
    bindDrivePanel();
    document.getElementById("wiz-s2").onclick = async () => {
      const res = await runMountOp({ method: "setup_unlaunch" });
      if (res.success) {
        alert("Passo 2 concluído. Ejete o SD e coloque-o no DSi.");
        goNext();
      } else {
        state.lastError = res.error || "Falha no Passo 2.";
        render();
      }
    };
  }

  function renderUnlaunchDsi(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">
        <span class="risk-chip">Memória interna</span>
      </div>
      <div class="note note--warn">
        <strong>Atenção:</strong> o Unlaunch grava na NAND do console — é a <strong>única escrita na memória interna</strong> deste fluxo.
        Há um risco pequeno de brick. Só continue se tiver o backup da NAND. Use o instalador seguro v2.6 preparado pelo app.
      </div>
      <ol class="guide-list list-decimal">
        <li>No DSi: Câmera → ícone SD → Álbum (agora deve abrir o TWiLight Menu++).</li>
        <li>Abra <code>unlaunch-installer.dsi</code> (Safe Unlaunch installer).</li>
        <li>Carregue em <strong>A</strong> após a mensagem WARNING.</li>
        <li>Se o LED da bateria estiver vermelho, ligue à corrente e continue.</li>
        <li><strong>Não</strong> escolha Uninstall / Restore launcher tmd.</li>
        <li>Escolha <strong>Install unlaunch</strong> → A; A no fim; POWER para reiniciar.</li>
      </ol>
      <button type="button" class="btn-primary wizard-cta" id="wiz-unl-next">Já instalei o Unlaunch</button>
    `;
    document.getElementById("wiz-unl-next").onclick = () => goNext();
  }

  function renderUnlaunchOpts(el) {
    el.innerHTML = `
      <p class="opt-does">
        Se ao ligar aparecer o Filemenu do Unlaunch (lista de arquivos), configure a inicialização automática no TWiLight.
        Sem isto, parece que “o menu não instalou”.
      </p>
      <ol class="guide-list list-decimal">
        <li>Ligue o DSi mantendo <strong>A + B</strong> premidos.</li>
        <li>Abra <strong>OPTIONS</strong>.</li>
        <li>Em <strong>NO BUTTON</strong>, escolha TWiLight Menu++ (<code>sdmc:/BOOT.NDS</code>).</li>
        <li><strong>SAVE &amp; EXIT</strong> e desligue.</li>
      </ol>
      <div class="note note--ok">Na próxima inicialização (sem botões) deve ir direto ao TWiLight.</div>
      <button type="button" class="btn-primary wizard-cta" id="wiz-opts-next">Já configurei / já inicia no TWiLight</button>
    `;
    document.getElementById("wiz-opts-next").onclick = () => goNext();
  }

  function renderUpdateTwilight(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">${pathBadge("dsi")}</div>
      <p class="opt-does">
        Atualiza o TWiLight Menu++ no cartão. <strong>Não</strong> reinstala o Unlaunch no console.
      </p>
      <div class="note note--warn">
        <strong>Não</strong> abra o instalador Unlaunch no DSi se o console já inicia no menu ou no Filemenu.
      </div>
      ${writesList([
        "Arquivos do TWiLight Menu++ atualizados",
        "Pode colocar de novo <code>unlaunch-installer.dsi</code> — ignore-o no DSi",
      ])}
      ${drivePanelHtml()}
      <button type="button" class="btn-primary wizard-cta btn-primary--ok" id="wiz-upd">Atualizar TWiLight no SD</button>
    `;
    bindDrivePanel();
    document.getElementById("wiz-upd").onclick = async () => {
      const res = await runMountOp({ method: "setup_unlaunch" });
      if (res.success) goNext();
      else {
        state.lastError = res.error || "Falha ao atualizar.";
        render();
      }
    };
  }

  return {
    init,
    mount,
    render,
    startGoal,
    openGoal,
    chooseBrand,
    goHome,
    goBack,
    goNext,
    onBusyChange,
    onDrivesUpdated,
    onDriveSelected,
    openManualSteps() {
      if (window.R1K && R1K.shell && R1K.shell.current() !== "dsi") {
        R1K.shell.go("dsi", "softmod");
      }
      const d = document.querySelector("#dsi-pane-softmod details.manual-steps");
      if (d) {
        d.open = true;
        d.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    },
  };
})();
