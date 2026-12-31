/**
 * Assistente passo a passo — máquina de estados + percursos.
 * Depende de app.js (selectedDrive, fetchDrives, runMountOp, getApi, waitForApi).
 */
const Wizard = (() => {
  const state = {
    goal: null, // flash-update | flash-new | sd-new | sd-update | hiya | emunand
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
    dspico: null, // última leitura do microSD do DSPico
    card: null, // cartão da última leitura, para avisar se ele for trocado
    nand: null, // nand.bin escolhido (id e textos; o caminho fica no Python)
    kernels: null,
  };

  let steps = [];
  let hostId = "wizard-root";
  let scope = "guide";
  const SCOPE_GOALS = {
    guide: ["sd-new", "sd-update", "flash-update", "flash-new", "hiya", "emunand"],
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
    state.exploitHelp = false;
    state.pitSwapped = false;
    state.r4Source = null;
    state.skipNandRisk = false;
    state.lastError = null;
    state.inspect = null;
    state.dspico = null;
    state.card = null;
    state.nand = null;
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
        hiya: "Sistema do DSi no cartão (SDNAND)",
        emunand: "EmuNAND no DSPico",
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
    if (state.goal === "hiya") return buildHiyaSteps();
    if (state.goal === "emunand") return buildEmunandSteps();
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
          text: "Após formatar, o sistema pode mudar o nome ou a letra do cartão. Confira abaixo se o MicroSD certo está selecionado.",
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
            "Ejete o MicroSD com segurança no sistema operacional.",
            "Insira-o no cartucho DSPico e o cartucho no DSi/DS.",
            "O microSD já tem Pico Launcher + Loader oficiais LNH.",
            "Gerencie jogos e capas em <strong>DSPico → Biblioteca</strong>; firmware fica em <strong>Cartão &amp; Saúde</strong> e DSiWare/Emunand em <strong>Emunand &amp; SDNAND</strong>.",
          ]
        : [
            "Ejete o MicroSD com segurança no sistema operacional.",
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
            "Use o cartão do <strong>slot lateral</strong> do DSi, não o MicroSD de um flashcard Slot-1.",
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
        title: "Passo 1: preparar exploit e dumpTool",
        where: "PC",
        render: renderStage1,
      },
      {
        id: "exploit",
        title: "No DSi: abrir o exploit da Câmera",
        where: "DSi",
        render: renderExploitDsi,
      },
      {
        id: "nand-dump",
        title: "No DSi: salvar cópia da memória interna",
        where: "DSi",
        render: renderNandDumpDsi,
      },
      {
        id: "reinsert-nand",
        title: "No PC: verificar a cópia (nand.bin)",
        where: "PC",
        render: renderNandVerify,
      },
      {
        id: "stage2",
        title: "Passo 2: menu e instalador Unlaunch",
        where: "PC",
        render: renderStage2,
      },
      {
        id: "unlaunch-dsi",
        title: "No DSi: instalar Unlaunch",
        where: "DSi",
        render: renderUnlaunchDsi,
      },
      {
        id: "unlaunch-opts",
        title: "No DSi: inicialização automática no menu",
        where: "DSi",
        render: renderUnlaunchOpts,
      },
      {
        id: "hiya-install",
        title: "hiyaCFW: sistema no cartão (recomendado)",
        where: "PC",
        render: renderHiyaInstall,
      },
      {
        id: "hiya-opts",
        title: "No DSi: iniciar pelo cartão",
        where: "DSi",
        render: renderHiyaOpts,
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
            "Se instalou o hiyaCFW: Unlaunch A+B → OPTIONS → NO BUTTON → hiyaCFW. Não atualize o sistema do console.",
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
            const res = await readCard();
            if (!res.ok) {
              state.lastError = res.error;
              render();
              return false;
            }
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
        id: "hiya-opts",
        title: "No DSi: iniciar pelo cartão",
        where: "DSi",
        render: renderHiyaOpts,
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
            "Ejete o SD com segurança e coloque-o de volta no DSi.",
            "Não é necessário reinstalar o Unlaunch se o console já inicia no menu.",
            "Se instalou/atualizou hiyaCFW: NO BUTTON → hiyaCFW; não faça system update.",
          ],
        }),
      },
    ];
  }

  function buildHiyaSteps() {
    return [
      {
        id: "hiya-unlaunch",
        title: "Seu DSi já tem o Unlaunch?",
        where: "PC",
        render: renderHiyaUnlaunch,
      },
      {
        id: "hiya-card",
        title: "Verificar o cartão SD do DSi",
        where: "PC",
        render: renderHiyaCard,
      },
      {
        id: "hiya-nand",
        title: "Cópia da memória do DSi (nand.bin)",
        where: "PC",
        render: renderHiyaNand,
      },
      {
        id: "hiya-install",
        title: "Gravar o sistema no cartão",
        where: "PC",
        render: renderHiyaInstall,
      },
      {
        id: "hiya-opts",
        title: "No DSi: iniciar pelo cartão",
        where: "DSi",
        render: renderHiyaOpts,
      },
      {
        id: "done-hiya",
        title: "SDNAND pronta",
        where: "PC",
        render: renderDone({
          lines: [
            "O DSi agora inicia o sistema que está no cartão. A memória interna não foi alterada por este guia.",
            "Segure <strong>SELECT</strong> ao ligar para abrir os ajustes do hiyaCFW.",
            "Não atualize o sistema pelas Configurações do DSi: isso remove as correções do hiyaCFW.",
            "Guarde o <code>nand.bin</code> em outro lugar além do cartão.",
          ],
        }),
      },
    ];
  }

  function buildEmunandSteps() {
    return [
      {
        id: "emu-card",
        title: "Verificar o microSD do DSPico",
        where: "PC",
        render: renderEmuCard,
      },
      {
        id: "emu-files",
        title: "Trazer os arquivos do seu DSi",
        where: "PC",
        render: renderEmuFiles,
      },
      {
        id: "emu-bios",
        title: "BIOS do Nintendo DS",
        where: "PC",
        render: renderEmuBios,
      },
      {
        id: "done-emu",
        title: "EmuNAND pronta",
        where: "PC",
        render: renderDone({
          lines: () => [
            ...(state.dspico?.files?.biosnds7
              ? []
              : [
                  "Falta a BIOS <code>biosnds7.rom</code>: sem ela, DSiWare e jogos de DS com área segura cifrada não abrem.",
                ]),
            "Ejete o microSD com segurança e coloque-o no cartucho DSPico.",
            "Adicione os seus DSiWare em <strong>DSPico → Biblioteca</strong> e abra-os pelo Pico Launcher.",
            "Os ajustes e as gravações desses jogos ficam no microSD, sem mexer na memória do DSi.",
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

  /** Avança; skipId pula a etapa seguinte quando ela não se aplica. */
  async function goNext(skipId) {
    state.lastError = null;
    if (state.stepIndex < steps.length - 1) {
      state.stepIndex += 1;
      if (skipId && steps[state.stepIndex].id === skipId) state.stepIndex += 1;
      render();
    }
  }

  /* ---------- API helpers ---------- */

  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  /** Relê a lista de cartões: quem acabou de recolocar o SD não precisa clicar em Atualizar. */
  async function refreshDrives() {
    for (let i = 0; i < 60 && fetchDrivesInFlight; i++) await pause(80);
    await fetchDrives({ quiet: true });
  }

  /** Leitura que divide a trava com outras telas: espera a vez em vez de falhar na hora. */
  async function readWhenFree(call) {
    let res = await call();
    for (let i = 0; i < 10 && res && !res.success && /andamento/i.test(String(res.error || "")); i++) {
      await pause(300);
      res = await call();
    }
    return res;
  }

  /**
   * Relê os cartões e inspeciona o selecionado (com o checklist do DSPico, se pedido).
   * Devolve { ok, error, changed }; changed traz o nome quando o cartão é outro.
   */
  async function readCard({ dspico = false } = {}) {
    try {
      await refreshDrives();
      const drive = selectedDrive;
      if (!drive) {
        return {
          ok: false,
          error: "Nenhum cartão encontrado. Conecte o cartão ao computador e verifique de novo.",
        };
      }
      const api = getApi() || (await waitForApi());
      const res = await readWhenFree(() => api.inspect_sd(drive.mount_path));
      if (!res || !res.success) {
        return { ok: false, error: (res && res.error) || "Não foi possível ler o cartão." };
      }
      if (dspico) {
        const info = await readWhenFree(() => api.inspect_dspico(drive.mount_path));
        if (!info || !info.success) {
          return { ok: false, error: (info && info.error) || "Não foi possível ler o pacote do DSPico." };
        }
        state.dspico = info;
      }
      const before = state.card;
      state.card = { id: drive.volume_id || "", name: drive.name || drive.mount_path };
      state.inspect = res;
      const changed = !!(before && before.id && state.card.id && before.id !== state.card.id);
      return { ok: true, changed: changed ? state.card.name : "" };
    } catch (e) {
      return { ok: false, error: (e && e.message) || String(e) };
    }
  }

  /**
   * Liga o botão de verificação da etapa. Todo clique responde: mostra o andamento, o
   * resultado e a hora, mesmo quando nada mudou desde a leitura anterior.
   * paint(inspect) devolve o HTML do resultado e ajusta os botões; recebe null em erro.
   */
  function wireCheck(btnId, statusId, paint, options) {
    const btn = document.getElementById(btnId);
    const status = document.getElementById(statusId);
    const label = btn.textContent;
    let running = false;
    const check = async () => {
      if (running) return;
      running = true;
      btn.disabled = true;
      btn.textContent = "Verificando…";
      status.innerHTML = '<p class="text-fg-mute">Lendo o cartão…</p>';
      const res = await readCard(options);
      running = false;
      if (!btn.isConnected) return;
      btn.disabled = false;
      btn.textContent = label;
      const body = paint(res.ok ? state.inspect : null);
      status.innerHTML = `
        ${res.changed ? `<p class="text-warn">O cartão selecionado agora é ${escapeHtml(res.changed)}. Confirme se é o certo antes de gravar.</p>` : ""}
        ${res.ok ? body : `<p class="text-danger">${escapeHtml(res.error)}</p>`}
        <p class="text-fg-mute mt-1">Verificado às ${new Date().toLocaleTimeString()}.</p>`;
    };
    btn.onclick = check;
    return check;
  }

  const OP_ERRORS = {
    busy: "Outra operação ainda está em andamento. Aguarde e tente de novo.",
    no_drive: "Nenhum cartão encontrado. Conecte o cartão ao computador.",
    changed: "O cartão mudou durante a operação. Verifique e tente de novo.",
  };

  /** Mostra a falha de uma gravação; cancelar não é erro. */
  function showOpError(res, fallback) {
    const code = res && res.error;
    if (code === "cancelled") return;
    state.lastError = OP_ERRORS[code] || code || fallback;
    render();
  }

  /** Linha de um item verificado (label é HTML fixo do app). */
  function checkRow(ok, label) {
    return _r1sStateRow(ok, label);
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

  /** Dumps da última inspeção, sem entradas nulas. */
  function nandDumps() {
    const list = state.inspect && state.inspect.nand_dumps;
    return Array.isArray(list) ? list.filter(Boolean) : [];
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
        ${step.where === "DSi" || step.id.startsWith("done") ? ejectHtml() : ""}
        <div id="wizard-step-body" class="space-y-4"></div>
        <div class="flex flex-wrap gap-2 pt-1">
          <button type="button" class="btn-ghost" onclick="Wizard.goBack()">Etapa anterior</button>
        </div>
      </div>
    `;

    const body = document.getElementById("wizard-step-body");
    step.render(body);
    bindEject();
  }

  /** O cartão puxado sem ejetar pode perder a última gravação. */
  function ejectHtml() {
    if (!selectedDrive) return "";
    return `
      <div class="note note--warn" id="wiz-eject-box">
        <p><strong>Antes de tirar o cartão, ejete-o.</strong> Se ele for puxado direto, a última gravação pode se perder.</p>
        <button type="button" class="btn-primary btn-sm mt-2" id="wiz-eject">Ejetar ${escapeHtml(selectedDrive.name || "cartão")}</button>
        <p id="wiz-eject-status" role="status"></p>
      </div>`;
  }

  function bindEject() {
    const btn = document.getElementById("wiz-eject");
    if (!btn) return;
    btn.onclick = async () => {
      btn.disabled = true;
      const res = await runMountOp({ method: "eject_card" });
      const box = document.getElementById("wiz-eject-box");
      if (!box || !btn.isConnected) return;
      if (res && res.success) {
        box.className = "note note--ok";
        box.innerHTML = "<strong>Cartão ejetado.</strong> Já pode retirar e colocar no console.";
        await refreshDrives();
        return;
      }
      btn.disabled = false;
      const status = document.getElementById("wiz-eject-status");
      status.className = "text-danger mt-1";
      status.textContent = OP_ERRORS[res && res.error] || (res && res.error) || "Não foi possível ejetar o cartão.";
    };
  }

  function renderGoalPicker() {
    return `
      <div class="space-y-5">
        <div>
          <h2 class="wizard-title">O que você quer fazer?</h2>
          <p class="text-[12px] text-fg-mute mt-1.5 leading-relaxed max-w-2xl">
            Escolha o cenário pelo dispositivo ou cartão. O modo principal deste app é o <strong>DSPico</strong>;
            softmod de DSi, desbloqueio de 3DS, Emunand/SDNAND e Flashcards ficam separados para nunca confundir os arquivos do cartão.
          </p>
        </div>
        <div class="guide-grid">
          <article class="guide-choice guide-choice--featured" style="grid-column: 1 / -1">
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
            <h3 class="text-[15px] font-semibold text-fg">Desbloquear Nintendo 3DS / 2DS</h3>
            <p class="opt-does">Cartão SD do console: método certo para a versão do sistema, Luma3DS e backups.</p>
            <p class="opt-when">Qualquer modelo de 3DS ou 2DS. Com um DSPico, o app também mostra o caminho por ntrboot.</p>
            <div class="flex flex-wrap gap-2 pt-1">
              <button type="button" class="btn-primary btn-sm" onclick="R1K.shell.navigate('n3ds')">Abrir Nintendo 3DS</button>
            </div>
          </article>

          <article class="guide-choice">
            <h3 class="text-[15px] font-semibold text-fg">Configurar Emunand / SDNAND</h3>
            <p class="opt-does">Usa uma cópia da memória do seu DSi (<code>nand.bin</code>) para montar o sistema no cartão. O guia encontra o arquivo e faz o resto.</p>
            <p class="opt-when">No DSPico, para abrir DSiWare pelo cartucho. No DSi, para iniciar o sistema a partir do SD (hiyaCFW).</p>
            <div class="flex flex-wrap gap-2 pt-1">
              <button type="button" class="btn-primary btn-sm" onclick="Wizard.startGoal('emunand')">EmuNAND no DSPico</button>
              <button type="button" class="btn-secondary btn-sm" onclick="Wizard.startGoal('hiya')">SDNAND no DSi</button>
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
            <span class="opt-does">Copia o kernel do seu modelo a partir de uma pasta em Downloads.</span>
            <span class="opt-when">Cartuchos R4 / R4i originais ou clones compatíveis.</span>
          </span>
        </button>
        <button type="button" class="wizard-goal" onclick="Wizard.chooseBrand('gei')">
          <span class="wizard-goal-text">
            <span class="wizard-goal-title">Galaxy Eagle i (GEi)</span>
            <span class="opt-does">AKMenu-Next + nds-bootstrap (download automático) ou o kernel GEi v4.2 que você já tenha.</span>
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
        if (!selectedDrive) await refreshDrives();
        if (!selectedDrive) {
          alert("Nenhum cartão encontrado. Conecte o cartão ao computador e tente de novo.");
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
        Confirme que é o MicroSD do cartucho, não o disco do sistema. No Windows pode ser necessário Administrador.
      </div>
      ${drivePanelHtml()}
      <ol class="guide-list list-decimal">
        <li>Confirme o volume selecionado abaixo.</li>
        <li>Clique em Formatar FAT32 e confirme o diálogo.</li>
        <li>Aguarde terminar. Depois será preciso selecionar a unidade de novo.</li>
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
        <button type="button" class="btn-primary wizard-cta" id="wiz-reinsert-next">Cartão selecionado, continuar</button>
      `;
      bindDrivePanel();
      document.getElementById("wiz-reinsert-next").onclick = async () => {
        await refreshDrives();
        if (!selectedDrive) {
          alert("Nenhum cartão encontrado. Conecte o cartão ao computador e tente de novo.");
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
        <button type="button" class="btn-primary wizard-cta" id="wiz-backup">Fazer backup na Área de Trabalho</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-backup-skip">Pular backup</button>
      </div>
    `;
    bindDrivePanel();
    document.getElementById("wiz-backup").onclick = async () => {
      const res = await runMountOp({ method: "backup" });
      if (res && res.success) goNext();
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
          oficiais, confere cada arquivo por SHA-256 e monta <code>_picoboot.nds</code> + <code>_pico/</code> no microSD.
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
              <span class="choice-title">Kernel original GEi v4.2 (pasta sua)</span>
              <span class="choice-sub">O app não baixa este kernel. Usa <code>~/Downloads/GEiv4.2_EN</code> ou a pasta escolhida abaixo</span>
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
          try {
            const api = getApi() || (await waitForApi());
            const picked = await api.pick_folder();
            if (picked && picked.success === false) throw new Error(picked.error || "diálogo indisponível");
            if (!picked || picked.cancelled || !picked.path) return;
            state.geiSource = picked.path;
            if (statusEl) statusEl.textContent = `Pasta selecionada: ${picked.path}`;
          } catch (e) {
            if (statusEl) statusEl.textContent = `Falha ao escolher a pasta: ${(e && e.message) || e}`;
          }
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
        Cada R4 ou clone usa um kernel próprio, e o app não baixa nenhum deles. Pegue o kernel indicado pelo
        fabricante do seu modelo: o de outro modelo pode não iniciar.
      </div>
      <ol class="guide-list list-decimal">
        <li>Extraia o kernel do seu modelo na pasta <code>Downloads</code>.</li>
        <li>Clique em Procurar em Downloads e escolha a pasta encontrada.</li>
      </ol>
      <div id="wiz-kernel-status" class="text-[12px] text-fg-mute">Procurando em Downloads…</div>
      <div class="flex flex-col sm:flex-row gap-2">
        <button type="button" class="btn-secondary wizard-cta" id="wiz-probe">Procurar em Downloads</button>
        <button type="button" class="btn-primary wizard-cta" id="wiz-kernel-next" disabled>Continuar</button>
      </div>
    `;
    const next = document.getElementById("wiz-kernel-next");
    const status = document.getElementById("wiz-kernel-status");

    async function probe() {
      const gen = renderGen;
      const res = await refreshKernels();
      if (gen !== renderGen || !res || !status.isConnected) return;
      const list = Array.isArray(res.r4) ? res.r4.filter(Boolean) : [];
      if (!list.length) {
        status.innerHTML =
          '<span class="text-fg-mute">Nenhum kernel R4 encontrado em Downloads. Extraia o do seu modelo e procure de novo.</span>';
        state.r4Source = "";
        next.disabled = true;
        return;
      }
      status.innerHTML =
        `<p class="mb-2">Pastas encontradas:</p>` +
        list
          .map(
            (k, i) => `
          <label class="choice mb-2">
            <input type="radio" name="r4-src" value="${escapeHtml(k.path)}"${i === 0 ? " checked" : ""}>
            <span>
              <span class="choice-title">${escapeHtml(k.name)}</span>
              <span class="choice-sub">${escapeHtml(k.path)} · ${(k.files || []).length} arquivos, ${(k.dirs || []).length} pastas</span>
            </span>
          </label>`
          )
          .join("");
      state.r4Source = list[0].path;
      next.disabled = false;
      status.querySelectorAll('input[name="r4-src"]').forEach((inp) => {
        inp.addEventListener("change", () => {
          state.r4Source = inp.value;
        });
      });
    }

    document.getElementById("wiz-probe").onclick = probe;
    next.onclick = () => {
      const sel = document.querySelector('input[name="r4-src"]:checked');
      state.r4Source = sel ? sel.value : "";
      if (state.r4Source) goNext();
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
              "Arquivos do kernel R4 da pasta escolhida",
              "Não copia pastas <code>roms/</code> da origem",
            ];
    const originNote = isDspico
      ? ""
      : isGei && !isGeiLegacy
        ? `<div class="note">Origem: <code>AKMenu-Next + nds-bootstrap (repositórios oficiais)</code></div>`
        : isGeiLegacy
          ? `<div class="note">Origem: <code>${escapeHtml(state.geiSource || "Downloads/GEiv4.2_EN (auto)")}</code></div>`
          : `<div class="note">Origem: <code>${escapeHtml(state.r4Source || "nenhuma pasta escolhida")}</code></div>`;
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
          ? `<div class="note note--warn">O firmware <code>.uf2</code> do cartucho não é gravado aqui. Este passo escreve só o conteúdo do microSD.</div>`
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
      if (res && res.success) {
        alert(
          isDspico
            ? "MicroSD DSPico pronto. Ejete com segurança e coloque-o no cartucho."
            : isGei && !isGeiLegacy
              ? "MicroSD Galaxy Eagle i pronto com AKMenu-Next + nds-bootstrap. Coloque suas ROMs .nds na pasta Games/ e ejete com segurança."
              : "Kernel instalado. Ejete o cartão com segurança quando terminar as etapas seguintes."
        );
        goNext();
      } else {
        showOpError(res, "Falha na instalação.");
      }
    };
  }

  /* ---------- nand.bin: busca automática e escolha ---------- */

  function nandPickerHtml() {
    return `
      <div id="wiz-nand-list" class="space-y-2 text-[12px]" role="status"></div>
      <div class="flex flex-col sm:flex-row gap-2 flex-wrap">
        <button type="button" class="btn-secondary wizard-cta" id="wiz-nand-search">Procurar de novo</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-nand-file">Escolher outro nand.bin…</button>
      </div>`;
  }

  /** Lista os nand.bin encontrados; o primeiro que serve já vem marcado. */
  function bindNandPicker(onChange) {
    const box = document.getElementById("wiz-nand-list");
    const searchBtn = document.getElementById("wiz-nand-search");
    const fileBtn = document.getElementById("wiz-nand-file");
    let found = [];
    let problem = "";

    const paint = () => {
      const good = found.filter((n) => n.usable);
      const bad = found.filter((n) => !n.usable);
      state.nand = good.find((n) => state.nand && n.id === state.nand.id) || good[0] || null;
      box.innerHTML = `
        ${problem ? `<p class="text-danger">${escapeHtml(problem)}</p>` : ""}
        ${good
          .map(
            (n) => `
            <label class="choice">
              <input type="radio" name="wiz-nand" value="${escapeHtml(n.id)}"${state.nand.id === n.id ? " checked" : ""}>
              <span>
                <span class="choice-title">${escapeHtml(n.where)}</span>
                <span class="choice-sub">nand.bin · ${escapeHtml(String(n.size_mb))} MB · ${escapeHtml(n.date)}</span>
              </span>
            </label>`
          )
          .join("")}
        ${bad.map((n) => `<p class="text-warn">${escapeHtml(n.where)}: ${escapeHtml(n.problem)}</p>`).join("")}
        ${good.length || problem ? "" : '<p class="text-warn">Nenhum nand.bin utilizável no cartão, na Área de Trabalho, em Downloads ou em Documentos. Se ele está em outra pasta, use «Escolher outro nand.bin».</p>'}
        <p class="text-fg-mute">Procurado às ${new Date().toLocaleTimeString()}.</p>`;
      box.querySelectorAll('input[name="wiz-nand"]').forEach((inp) => {
        inp.addEventListener("change", () => {
          state.nand = found.find((n) => n.id === inp.value) || null;
          onChange();
        });
      });
      onChange();
    };

    const search = async () => {
      searchBtn.disabled = true;
      box.innerHTML = '<p class="text-fg-mute">Procurando nand.bin no cartão, na Área de Trabalho, em Downloads e em Documentos…</p>';
      let res;
      try {
        await refreshDrives();
        const api = getApi() || (await waitForApi());
        res = selectedDrive
          ? await readWhenFree(() => api.find_nand_sources(selectedDrive.mount_path))
          : { success: false, error: OP_ERRORS.no_drive };
      } catch (e) {
        res = { success: false, error: (e && e.message) || String(e) };
      }
      if (!box.isConnected) return;
      searchBtn.disabled = false;
      const list = res && res.success && Array.isArray(res.sources) ? res.sources.filter(Boolean) : [];
      // O arquivo escolhido à mão continua na lista depois de uma nova busca.
      const picked = state.nand && state.nand.picked && !list.some((n) => n.id === state.nand.id) ? [state.nand] : [];
      found = [...picked, ...list];
      problem = res && res.success ? "" : (res && res.error) || "Não foi possível procurar o nand.bin.";
      paint();
    };

    searchBtn.onclick = search;
    fileBtn.onclick = async () => {
      let res;
      try {
        const api = getApi() || (await waitForApi());
        res = await api.pick_nand_file();
      } catch (e) {
        res = { success: false, error: (e && e.message) || String(e) };
      }
      if (!box.isConnected || (res && res.cancelled)) return;
      if (res && res.success && res.source) {
        state.nand = { ...res.source, picked: true };
        found = [state.nand, ...found.filter((n) => n.id !== state.nand.id)];
        problem = "";
      } else {
        problem = (res && res.error) || "Não foi possível abrir o arquivo.";
      }
      paint();
    };
    return search;
  }

  /* ---------- SDNAND no DSi (hiyaCFW) ---------- */

  function renderHiyaUnlaunch(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">${pathBadge("dsi")}</div>
      <p class="opt-does">
        A SDNAND é uma cópia do sistema do DSi que roda a partir do cartão SD. Quem a inicia é o <strong>Unlaunch</strong>.
        Para conferir, ligue o DSi segurando <strong>A + B</strong>: se abrir uma lista de arquivos, ele está instalado.
      </p>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
        <button type="button" class="btn-primary wizard-cta" id="wiz-unl-yes">Sim, já tem o Unlaunch</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-unl-no">Não tem, ou não sei</button>
      </div>
      <p class="opt-when">Sem o Unlaunch, o guia segue pelo softmod completo, que termina nesta mesma instalação.</p>
    `;
    document.getElementById("wiz-unl-yes").onclick = () => goNext();
    document.getElementById("wiz-unl-no").onclick = () => startGoal("sd-new");
  }

  function renderHiyaCard(el) {
    el.innerHTML = `
      <div class="note note--warn">Use o cartão do <strong>slot lateral</strong> do DSi, e não o microSD de um cartucho.</div>
      ${drivePanelHtml()}
      <div id="wiz-card-status" class="text-[12px]" role="status"></div>
      <div class="flex flex-col sm:flex-row gap-2 flex-wrap">
        <button type="button" class="btn-secondary wizard-cta" id="wiz-check">Verificar cartão</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-fmt" disabled>Formatar FAT32</button>
        <button type="button" class="btn-primary wizard-cta" id="wiz-card-next" disabled>Continuar</button>
      </div>
    `;
    bindDrivePanel();
    const fmt = document.getElementById("wiz-fmt");
    const next = document.getElementById("wiz-card-next");
    const check = wireCheck("wiz-check", "wiz-card-status", (i) => {
      const room = !!i && Number(i.free_size_gb) >= 0.6;
      const ready = !!i && !!i.is_fat32 && room;
      fmt.disabled = !i || !!i.is_fat32;
      next.disabled = !ready;
      if (!i) return "";
      return `
        <ul class="space-y-1">
          ${checkRow(i.is_fat32, i.is_fat32 ? "Formato FAT32" : `Formato ${escapeHtml(i.fs_type || "desconhecido")}: precisa ser FAT32. Use «Formatar FAT32» (apaga o cartão).`)}
          ${checkRow(room, room ? "Espaço livre suficiente" : "Libere pelo menos 600 MB no cartão")}
          ${i.has_hiya ? checkRow(true, "hiyaCFW já instalado: o guia vai atualizá-lo") : ""}
        </ul>
        ${ready ? '<p class="text-ok mt-1"><strong>Cartão pronto.</strong></p>' : ""}`;
    });
    fmt.onclick = async () => {
      const res = await confirmFormat();
      if (res && res.success) {
        state.card = null; // a formatação troca a identidade do cartão
        await check();
      }
    };
    next.onclick = () => goNext();
    check();
  }

  function renderHiyaNand(el) {
    el.innerHTML = `
      <p class="opt-does">
        O sistema do cartão é montado a partir de uma cópia da memória do <strong>seu</strong> DSi, feita pelo dumpTool.
        O app já procurou por ela.
      </p>
      ${nandPickerHtml()}
      <details class="gloss">
        <summary>Ainda não tenho essa cópia: fazer agora no DSi</summary>
        <div class="gloss-body space-y-2">
          <button type="button" class="btn-secondary btn-sm" id="wiz-dumptool">1. Colocar o dumpTool no cartão</button>
          <p id="wiz-dumptool-status" role="status"></p>
          <ol class="guide-list list-decimal" start="2">
            <li>Ejete o cartão, coloque-o no DSi e ligue segurando <strong>A + B</strong>.</li>
            <li>Na lista, abra <code>dumptool.nds</code> e aperte <strong>A</strong>. Leva cerca de 7 minutos.</li>
            <li>Ao terminar, aperte <strong>START</strong>, desligue e recoloque o cartão no computador.</li>
            <li>Clique em «Procurar de novo».</li>
          </ol>
        </div>
      </details>
      <button type="button" class="btn-primary wizard-cta" id="wiz-nand-next" disabled>Usar esta cópia</button>
    `;
    const next = document.getElementById("wiz-nand-next");
    const hasHiya = !!(state.inspect && state.inspect.has_hiya);
    const search = bindNandPicker(() => {
      next.disabled = !state.nand && !hasHiya;
      next.textContent = state.nand || !hasHiya ? "Usar esta cópia" : "Só atualizar o hiyaCFW";
    });
    document.getElementById("wiz-dumptool").onclick = async () => {
      const res = await runMountOp({ method: "install_dumptool" });
      const status = document.getElementById("wiz-dumptool-status");
      if (!status) return;
      const ok = !!(res && res.success);
      status.className = ok ? "text-ok" : "text-danger";
      status.textContent = ok
        ? "dumpTool no cartão. Siga os passos abaixo no DSi."
        : OP_ERRORS[res && res.error] || (res && res.error) || "Falha ao gravar o dumpTool.";
    };
    next.onclick = () => goNext();
    search();
  }

  function renderHiyaInstall(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">
        ${pathBadge("dsi")}
        <span class="opt-tech">hiyaCFW · SDNAND</span>
      </div>
      <p class="opt-does">
        Monta uma cópia do sistema do DSi <strong>no cartão</strong> a partir do <code>nand.bin</code>.
        O app <strong>não</strong> grava na memória interna do console.
      </p>
      <p class="opt-when">Precisa do Unlaunch já instalado no DSi. Pode demorar vários minutos.</p>
      ${glossBlock(
        "hiyaCFW",
        "Permite rodar o menu do sistema a partir do SD (SDNAND), em vez de só da memória interna. Requer Unlaunch e a cópia da NAND feita com o dumpTool."
      )}
      ${drivePanelHtml()}
      <div id="wiz-hiya-status" class="text-[12px]" role="status"></div>
      <div id="wiz-hiya-nand" class="hidden space-y-2">
        <h3 class="section-label">Cópia da NAND a usar</h3>
        ${nandPickerHtml()}
      </div>
      <div class="note note--warn hidden space-y-2" id="wiz-hiya-why">
        <p><strong>Falta o <code>nand.bin</code>, por isso o botão de gravar está bloqueado.</strong>
        Ele é a cópia da memória do seu DSi. Se você já tem uma, use «Escolher outro nand.bin» acima. Se não tem, faça no console:</p>
        <p>Ligue o DSi segurando <strong>A + B</strong>. Se abrir uma lista de arquivos, ele tem o Unlaunch.</p>
        <button type="button" class="btn-secondary btn-sm" id="wiz-why-unl">Tem o Unlaunch: fazer a cópia</button>
        <button type="button" class="btn-secondary btn-sm" id="wiz-why-new">Não tem o Unlaunch: começar o desbloqueio</button>
      </div>
      <div class="flex flex-col sm:flex-row gap-2 flex-wrap">
        <button type="button" class="btn-primary wizard-cta btn-primary--ok" id="wiz-hiya" disabled>Gravar hiyaCFW no SD</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-hiya-check">Verificar cartão</button>
        <button type="button" class="btn-ghost wizard-cta hidden" id="wiz-hiya-recreate" disabled>Recriar SDNAND inteira…</button>
        ${state.goal === "hiya" ? "" : '<button type="button" class="btn-ghost wizard-cta" id="wiz-hiya-skip">Pular hiyaCFW</button>'}
      </div>
    `;
    bindDrivePanel();
    const main = document.getElementById("wiz-hiya");
    const recreate = document.getElementById("wiz-hiya-recreate");
    const nandBox = document.getElementById("wiz-hiya-nand");
    const skip = document.getElementById("wiz-hiya-skip");
    let card = null;
    const why = document.getElementById("wiz-hiya-why");
    document.getElementById("wiz-why-unl").onclick = () => startGoal("hiya");
    document.getElementById("wiz-why-new").onclick = () => startGoal("sd-new");
    const gate = (searched = true) => {
      const hasHiya = !!(card && card.has_hiya);
      why.classList.toggle("hidden", !searched || !card || hasHiya || !!state.nand);
      main.textContent = hasHiya ? "Atualizar hiyaCFW (preserva jogos e saves)" : "Gravar hiyaCFW no SD";
      main.disabled = !card || !(hasHiya || state.nand);
      recreate.classList.toggle("hidden", !hasHiya);
      recreate.disabled = !state.nand;
    };
    const search = bindNandPicker(() => gate());
    const check = wireCheck("wiz-hiya-check", "wiz-hiya-status", (i) => {
      card = i;
      nandBox.classList.toggle("hidden", !i);
      gate(false); // a busca do nand.bin ainda vai responder
      if (!i) return "";
      search();
      return `<ul class="space-y-1">
        ${checkRow(i.is_fat32, i.is_fat32 ? "Formato FAT32" : "O cartão precisa estar em FAT32")}
        ${checkRow(i.has_hiya, i.has_hiya ? "hiyaCFW já instalado" : "hiyaCFW ainda não instalado")}
      </ul>`;
    });
    const run = async (updateOnly) => {
      const res = await runMountOp({
        method: "setup_hiya",
        nandPath: updateOnly || !state.nand ? "" : state.nand.id,
        updateOnly,
      });
      // Só a primeira gravação pede a configuração no DSi.
      if (res && res.success) goNext(updateOnly && state.goal !== "hiya" ? "hiya-opts" : "");
      else showOpError(res, "Falha na instalação do hiyaCFW.");
    };
    main.onclick = () => run(!!(card && card.has_hiya));
    recreate.onclick = async () => {
      if (
        !confirm(
          "Recriar a SDNAND inteira a partir do nand.bin?\n\n" +
            "Isso refaz os arquivos de sistema da SDNAND no cartão. " +
            "Os saves de DSiWare são preservados automaticamente, mas o processo leva vários minutos.\n\n" +
            "Deseja recriar a SDNAND inteira?"
        )
      ) {
        return;
      }
      await run(false);
    };
    if (skip) skip.onclick = () => goNext("hiya-opts");
    check();
  }

  function renderHiyaOpts(el) {
    el.innerHTML = `
      <ol class="guide-list list-decimal">
        <li>Ejete o cartão com segurança e coloque-o no slot lateral do DSi.</li>
        <li>Ligue o DSi segurando <strong>A + B</strong> para abrir o menu do Unlaunch.</li>
        <li>Abra <strong>OPTIONS</strong> e depois <strong>NO BUTTON</strong>.</li>
        <li>Escolha <strong>hiyaCFW</strong> e aperte <strong>A</strong>.</li>
        <li>Escolha <strong>SAVE &amp; EXIT</strong> e ligue o DSi de novo.</li>
      </ol>
      <div class="note"><strong>Se aparecer «An error has occurred»:</strong> volte ao computador e use «Recriar SDNAND inteira» na etapa anterior.</div>
      <button type="button" class="btn-primary wizard-cta" id="wiz-hopts-next">Já configurei, o DSi abriu o menu</button>
    `;
    document.getElementById("wiz-hopts-next").onclick = () => goNext();
  }

  /* ---------- EmuNAND no DSPico ---------- */

  function renderEmuCard(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">${pathBadge("flash")}</div>
      <p class="opt-does">
        Com a EmuNAND, os DSiWare abertos pelo DSPico usam pastas do microSD no lugar da memória do DSi.
        O DSi não é alterado.
      </p>
      ${drivePanelHtml()}
      <div id="wiz-card-status" class="text-[12px]" role="status"></div>
      <div class="flex flex-col sm:flex-row gap-2 flex-wrap">
        <button type="button" class="btn-secondary wizard-cta" id="wiz-check">Verificar cartão</button>
        <button type="button" class="btn-secondary wizard-cta hidden" id="wiz-emu-pack">Instalar pacote do DSPico</button>
        <button type="button" class="btn-secondary wizard-cta hidden" id="wiz-emu-zero">Preparar do zero (formata)</button>
        <button type="button" class="btn-primary wizard-cta" id="wiz-card-next" disabled>Continuar</button>
      </div>
    `;
    bindDrivePanel();
    const pack = document.getElementById("wiz-emu-pack");
    const zero = document.getElementById("wiz-emu-zero");
    const next = document.getElementById("wiz-card-next");
    const check = wireCheck(
      "wiz-check",
      "wiz-card-status",
      (i) => {
        const hasPack = !!(i && state.dspico && state.dspico.markers_ok);
        next.disabled = !(i && i.is_fat32 && hasPack);
        pack.classList.toggle("hidden", !i || !i.is_fat32 || hasPack);
        zero.classList.toggle("hidden", !i || !!i.is_fat32);
        if (!i) return "";
        return `
          <ul class="space-y-1">
            ${checkRow(i.is_fat32, i.is_fat32 ? "Formato FAT32" : `Formato ${escapeHtml(i.fs_type || "desconhecido")}: o DSPico precisa de FAT32`)}
            ${checkRow(hasPack, hasPack ? "Pico Launcher e Pico Loader instalados" : "Falta o pacote do DSPico. Confirme se este é o microSD do cartucho antes de instalar.")}
          </ul>
          ${next.disabled ? "" : '<p class="text-ok mt-1"><strong>Cartão pronto.</strong></p>'}`;
      },
      { dspico: true }
    );
    pack.onclick = async () => {
      const res = await runMountOp({ method: "setup_dspico" });
      if (res && res.success) await check();
      else showOpError(res, "Falha ao instalar o pacote do DSPico.");
    };
    zero.onclick = () => startGoal("flash-new", "dspico");
    next.onclick = () => goNext();
    check();
  }

  function emuFilesReady() {
    const d = state.dspico;
    return !!(d && d.files && d.files.twl_font && d.emunand && d.emunand.shared1 && d.emunand.photo);
  }

  function renderEmuFiles(el) {
    el.innerHTML = `
      <p class="opt-does">
        O app abre a cópia da memória do seu DSi (<code>nand.bin</code>) e leva para o microSD só o que o Pico Loader pede:
        ajustes do sistema, fonte e área de som. O <code>nand.bin</code> não é alterado.
      </p>
      ${emuFilesReady() ? '<div class="note note--ok">Este microSD já tem os arquivos da EmuNAND. Você pode continuar.</div>' : ""}
      ${nandPickerHtml()}
      <button type="button" class="btn-primary wizard-cta btn-primary--ok" id="wiz-emu-go" disabled>Preparar EmuNAND</button>
      <details class="gloss">
        <summary>Não tenho o nand.bin</summary>
        <div class="gloss-body space-y-2">
          <p>A cópia é feita no próprio DSi. O guia de softmod do DSi mostra como, e guarda o arquivo na Área de Trabalho, onde este guia o encontra.</p>
          <button type="button" class="btn-secondary btn-sm" id="wiz-emu-softmod">Fazer a cópia pelo guia do DSi</button>
          <p>Se você já tem a fonte <code>TWLFontTable.dat</code> do seu DSi, crie as pastas e importe só esse arquivo.</p>
          <button type="button" class="btn-ghost btn-sm" id="wiz-emu-font">Importar TWLFontTable.dat…</button>
        </div>
      </details>
      ${emuFilesReady() ? '<button type="button" class="btn-secondary wizard-cta" id="wiz-emu-next">Continuar sem alterar</button>' : ""}
    `;
    const go = document.getElementById("wiz-emu-go");
    const search = bindNandPicker(() => {
      go.disabled = !state.nand;
    });
    const reread = async () => {
      const res = await readCard({ dspico: true });
      if (!res.ok) state.lastError = res.error;
      return res.ok;
    };
    go.onclick = async () => {
      const res = await runMountOp({ method: "setup_dspico_emunand", nandRef: state.nand ? state.nand.id : "" });
      if (!(res && res.success)) return showOpError(res, "Falha ao preparar a EmuNAND.");
      await reread();
      await goNext();
    };
    document.getElementById("wiz-emu-softmod").onclick = () => startGoal("sd-new");
    document.getElementById("wiz-emu-font").onclick = async () => {
      const res = await importOwnFile("pick_dspico_font_file", "import_dspico_twl_font", "ensure_dspico_emunand");
      if (!res) return;
      if (!res.success) return showOpError(res, "Falha ao importar a fonte.");
      await reread();
      render();
    };
    const next = document.getElementById("wiz-emu-next");
    if (next) next.onclick = () => goNext();
    search();
  }

  /** Diálogo nativo e importação de um arquivo do usuário. Devolve null se ele cancelar. */
  async function importOwnFile(pickMethod, importMethod, beforeMethod) {
    if (!selectedDrive) return { success: false, error: "no_drive" };
    const mountPath = selectedDrive.mount_path;
    try {
      const api = getApi() || (await waitForApi());
      const picked = await api[pickMethod]();
      if (!picked || !picked.success) return picked;
      if (picked.cancelled || !picked.path) return null;
      if (beforeMethod) {
        const res = await runMountOp({ method: beforeMethod, mountPath });
        if (!res || !res.success) return res;
      }
      return await runMountOp({ method: importMethod, mountPath, sourcePath: picked.path });
    } catch (e) {
      return { success: false, error: (e && e.message) || String(e) };
    }
  }

  function renderEmuBios(el) {
    const has = !!(state.dspico && state.dspico.files && state.dspico.files.biosnds7);
    el.innerHTML = `
      <p class="opt-does">
        Para abrir DSiWare, o Pico Loader usa a BIOS ARM7 de um <strong>DS ou DS Lite</strong> (16 KB).
        A BIOS do DSi não serve, e ela não vem no <code>nand.bin</code>. O app não baixa esse arquivo: ele precisa sair de um console seu.
      </p>
      ${
        has
          ? '<div class="note note--ok"><code>_pico/biosnds7.rom</code> já está no microSD.</div>'
          : `<div class="flex flex-col sm:flex-row gap-2 flex-wrap">
              <button type="button" class="btn-primary wizard-cta" id="wiz-bios-auto">Procurar no cartão e no computador</button>
              <button type="button" class="btn-secondary wizard-cta" id="wiz-bios-pick">Escolher o arquivo…</button>
            </div>`
      }
      <button type="button" class="${has ? "btn-primary" : "btn-ghost"} wizard-cta" id="wiz-bios-next">${has ? "Continuar" : "Continuar sem a BIOS"}</button>
    `;
    const finish = async (res) => {
      if (!res) return;
      if (!res.success) return showOpError(res, "Falha ao importar a BIOS.");
      state.lastError = null;
      const read = await readCard({ dspico: true });
      if (!read.ok) state.lastError = read.error;
      render();
    };
    if (!has) {
      document.getElementById("wiz-bios-auto").onclick = async () =>
        finish(await runMountOp({ method: "import_dspico_bios", sourcePath: "auto" }));
      document.getElementById("wiz-bios-pick").onclick = async () =>
        finish(await importOwnFile("pick_dspico_bios_file", "import_dspico_bios"));
    }
    document.getElementById("wiz-bios-next").onclick = () => goNext();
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
        Se você já copiou jogos para o cartão, esta opção organiza tudo conforme o modelo abaixo (cria pastas e remove as vazias). Saves e estados do GameYob acompanham o jogo; apps vão para <code>/roms/apps/</code>.
      </p>
      <p class="opt-when">Pode pular e copiar os jogos depois. Esta etapa é opcional.</p>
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
      if (res && res.success) goNext();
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
          ${(typeof lines === "function" ? lines() : lines).map((l) => `<li>${l}</li>`).join("")}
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
        DS, DS Lite, 3DS e DSi de desenvolvimento <strong>não</strong> usam este softmod.
        Para 3DS e 2DS, <button type="button" class="text-accent-fg font-medium" onclick="R1K.shell.navigate('n3ds')">abra a tela Nintendo 3DS</button>.
        Nas etapas longas, mantenha a bateria carregada (LED não vermelho).
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
        <button type="button" class="btn-primary wizard-cta" id="wiz-dsi-yes">Sim, é um DSi / DSi XL</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-dsi-no">Não, é outro modelo</button>
      </div>
    `;
    document.getElementById("wiz-dsi-yes").onclick = () => goNext();
    document.getElementById("wiz-dsi-no").onclick = () => {
      alert(
        "Este softmod é só para DSi e DSi XL.\n\nPara 3DS e 2DS, abra a tela Nintendo 3DS no Início. DS e DS Lite usam um flashcard (telas DSPico e Flashcards)."
      );
      goHome();
    };
  }

  function renderCameraPick(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">${pathBadge("dsi")}</div>
      <p class="opt-does">
        Esta opção define qual arquivo do exploit (<strong>Memory Pit</strong>) será gravado e não tem relação com sua conta do Facebook.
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
      state.pitSwapped = false;
      goNext();
    };
  }

  function renderDcimFat(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">${pathBadge("dsi")}</div>
      <p class="opt-does">
        A Câmera precisa de <strong>FAT32</strong>. A pasta <code>DCIM</code> na raiz bloqueia o exploit.
        O assistente pode renomeá-la (as fotos <strong>não</strong> são apagadas).
      </p>
      ${drivePanelHtml()}
      <div id="wiz-dcim-status" class="text-[12px]" role="status"></div>
      <div class="flex flex-col sm:flex-row gap-2 flex-wrap">
        <button type="button" class="btn-secondary wizard-cta" id="wiz-check">Verificar cartão</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-dcim" disabled>Mover pasta DCIM</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-fmt" disabled>Formatar FAT32</button>
        <button type="button" class="btn-primary wizard-cta" id="wiz-dcim-next" disabled>Cartão pronto, continuar</button>
      </div>
    `;
    bindDrivePanel();
    const btnDcim = document.getElementById("wiz-dcim");
    const btnFmt = document.getElementById("wiz-fmt");
    const btnNext = document.getElementById("wiz-dcim-next");

    const check = wireCheck("wiz-check", "wiz-dcim-status", (i) => {
      const ready = !!i && !!i.is_fat32 && !i.has_dcim;
      btnDcim.disabled = !(i && i.has_dcim);
      btnFmt.disabled = !i || !!i.is_fat32;
      btnNext.disabled = !ready;
      if (!i) return "";
      return `
        <ul class="space-y-1">
          ${checkRow(i.is_fat32, i.is_fat32 ? "Formato FAT32" : `Formato ${escapeHtml(i.fs_type || "desconhecido")}: precisa ser FAT32. Use «Formatar FAT32» (apaga o cartão).`)}
          ${checkRow(!i.has_dcim, i.has_dcim ? "Há uma pasta <code>DCIM</code>: use «Mover pasta DCIM». As fotos não são apagadas." : "Sem pasta <code>DCIM</code> na raiz")}
        </ul>
        ${i.over_32gb ? '<p class="text-warn mt-1">Cartão maior que 32 GB: se a Câmera ou o Unlaunch não o lerem, use um de até 32 GB.</p>' : ""}
        ${ready ? '<p class="text-ok mt-1"><strong>Cartão pronto.</strong> Clique em «Cartão pronto, continuar».</p>' : ""}`;
    });

    btnDcim.onclick = async () => {
      const res = await runMountOp({ method: "quarantine_dcim" });
      if (res && res.success) await check();
    };
    btnFmt.onclick = async () => {
      const res = await confirmFormat();
      if (res && res.success) {
        state.card = null; // a formatação troca a identidade do cartão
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
        Na 1ª vez precisa de Internet (o app baixa versões fixas, conferidas por SHA-256).
      </p>
      ${glossBlock(
        "Memory Pit",
        `O arquivo <code>pit.bin</code> escolhido pela versão da Câmera (${fb}). Pit errado = Álbum normal, sem exploit.`
      )}
      ${writesList([
        `<code>pit.bin</code> do Memory Pit (${fb})`,
        "<code>boot.nds</code>: dumpTool",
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
      if (res && res.success) {
        alert(
          "Passo 1 concluído. Ejete o SD com segurança e coloque-o no slot lateral do DSi."
        );
        goNext();
      } else {
        showOpError(res, "Falha no Passo 1.");
      }
    };
  }

  function renderExploitDsi(el) {
    const withFb = state.hasFacebook !== false;
    el.innerHTML = `
      <ol class="guide-list list-decimal">
        <li>Insira o SD no <strong>slot lateral</strong> do DSi e ligue o console.</li>
        <li>Abra a <strong>Câmera Nintendo DSi</strong>.</li>
        <li>Toque no ícone do <strong>cartão SD</strong> (canto superior direito).</li>
        <li>Abra o <strong>Álbum</strong> com o botão grande à direita.</li>
      </ol>
      <div class="space-y-2">
        <div class="note note--ok"><strong>Tela magenta</strong>: exploit correto; deve aparecer o dumpTool.</div>
        <div class="note note--warn"><strong>Tela verde</strong>: falta <code>boot.nds</code>. Volte ao PC e refaça o Passo 1.</div>
      </div>
      <button type="button" class="btn-primary wizard-cta" id="wiz-exploit-next">Já abriu o dumpTool</button>
      <details class="gloss" id="wiz-exploit-help"${state.exploitHelp ? " open" : ""}>
        <summary>Apareceu uma mensagem de erro, ou nada aconteceu</summary>
        <div class="gloss-body space-y-3">
          <div class="space-y-2">
            <p><strong>Ao abrir o Álbum</strong> (mensagem sobre os dados, ou álbum normal): o mais provável é que o arquivo seja da outra versão da Câmera. O atual é o da Câmera <strong>${withFb ? "com" : "sem"} Facebook</strong>.</p>
            <p>Recoloque o cartão no computador e troque:</p>
            <button type="button" class="btn-secondary btn-sm" id="wiz-pit-swap">Trocar para a versão ${withFb ? "sem" : "com"} Facebook</button>
            <p id="wiz-pit-status" role="status">${state.pitSwapped ? '<span class="text-ok">Versão trocada. Ejete o cartão e repita os passos acima no DSi.</span>' : ""}</p>
          </div>
          <div class="space-y-2">
            <p><strong>Ao tocar no ícone do cartão SD</strong> (o cartão não pode ser usado ou não foi inserido): o DSi não aceitou o cartão. Desligue, retire e recoloque o cartão. Se repetir, use outro cartão, de preferência de até 32 GB.</p>
            <button type="button" class="btn-secondary btn-sm" id="wiz-other-card">Preparar outro cartão</button>
          </div>
          <div class="space-y-2">
            <p><strong>Outro caminho, sem a Câmera:</strong> se o seu DSi tem o <strong>Navegador Nintendo DSi</strong> e acessa o Wi-Fi, o mesmo cartão serve. O exploit se chama stylehax.</p>
            <ol class="guide-list list-decimal">
              <li>Com o cartão no DSi, abra o Navegador e toque no botão verde <strong>www</strong>.</li>
              <li>Digite <code>opera:about</code> e abra a página.</li>
              <li>Toque no ícone da casa, volte ao botão <strong>www</strong>, digite <code>stylehax.net</code> e abra.</li>
              <li>Espere cerca de 20 segundos. Se passar de 30, reinicie o DSi e tente de novo.</li>
            </ol>
          </div>
        </div>
      </details>
    `;
    document.getElementById("wiz-exploit-next").onclick = () => goNext();
    document.getElementById("wiz-exploit-help").ontoggle = (e) => {
      state.exploitHelp = e.target.open;
    };
    document.getElementById("wiz-other-card").onclick = () => {
      state.stepIndex = steps.findIndex((s) => s.id === "select-lateral");
      state.lastError = null;
      render();
    };
    const swap = document.getElementById("wiz-pit-swap");
    swap.onclick = async () => {
      swap.disabled = true;
      const read = await readCard();
      if (!read.ok) {
        if (!swap.isConnected) return;
        swap.disabled = false;
        document.getElementById("wiz-pit-status").innerHTML = `<span class="text-danger">${escapeHtml(read.error)}</span>`;
        return;
      }
      const res = await runMountOp({ method: "setup_nand_dump", hasFacebook: !withFb });
      if (res && res.success) {
        state.hasFacebook = !withFb;
        state.pitSwapped = true;
        state.lastError = null;
        render();
      } else if (res && res.error === "cancelled") {
        swap.disabled = false;
      } else {
        showOpError(res, "Falha ao trocar o arquivo do exploit.");
      }
    };
  }

  function renderNandDumpDsi(el) {
    el.innerHTML = `
      <p class="opt-does">
        O dumpTool grava uma cópia da memória interna (~240&nbsp;MiB) em uma pasta <code>DT…</code> no SD.
        Salve-a depois em outro lugar: é a sua rede de segurança antes do Unlaunch.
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
      <button type="button" class="btn-primary wizard-cta" id="wiz-nand-next">Já terminei o dump, vou ao PC</button>
    `;
    document.getElementById("wiz-nand-next").onclick = () => goNext();
  }

  function renderNandVerify(el) {
    el.innerHTML = `
      <p class="opt-does">
        Recoloque o SD no computador e clique em «Verificar cartão». O app procura a cópia <code>DT…/nand.bin</code> (~240&nbsp;MB) feita no DSi.
      </p>
      ${drivePanelHtml()}
      <div id="wiz-nand-status" class="text-[12px] text-fg-mute" role="status">Ainda não verificado.</div>
      <label class="choice mt-2">
        <input type="checkbox" id="wiz-nand-risk">
        <span>
          <span class="choice-title text-warn">Avançar sem dump neste cartão (risco)</span>
          <span class="choice-sub">Só se já tiver nand.bin em outro lugar. Não recomendado.</span>
        </span>
      </label>
      <div class="flex flex-col sm:flex-row gap-2 mt-2 flex-wrap">
        <button type="button" class="btn-secondary wizard-cta" id="wiz-nand-check">Verificar cartão</button>
        <button type="button" class="btn-secondary wizard-cta" id="wiz-nand-copy" disabled>Copiar e conferir SHA-1</button>
        <button type="button" class="btn-primary wizard-cta" id="wiz-nand-go" disabled>Continuar</button>
      </div>
    `;
    bindDrivePanel();
    const status = document.getElementById("wiz-nand-status");
    const copyBtn = document.getElementById("wiz-nand-copy");
    const go = document.getElementById("wiz-nand-go");
    const risk = document.getElementById("wiz-nand-risk");
    let backupFailed = false;
    state.nandBackupVerified = false;

    function updateGate(read = true) {
      const has = read && !!state.inspect?.has_nand_dump;
      if (copyBtn) copyBtn.disabled = !has;
      go.disabled = !((has && !backupFailed) || state.nandBackupVerified || risk.checked);
    }

    wireCheck("wiz-nand-check", "wiz-nand-status", (i) => {
      backupFailed = false;
      state.nandBackupVerified = false;
      const dumps = nandDumps();
      let html = "";
      if (i && i.has_nand_dump) {
        html =
          `<ul class="space-y-1">${dumps
            .map((d) =>
              checkRow(
                d.plausible,
                `${escapeHtml(d.folder || "DT…")}/nand.bin (${escapeHtml(String(d.size_mb ?? "?"))} MB)${d.plausible ? "" : ": incompleto"}`
              )
            )
            .join("")}</ul>` +
          '<p class="mt-1 text-fg-mute">Use «Copiar e conferir SHA-1» para guardar a cópia na Área de Trabalho e validar a integridade antes do Unlaunch.</p>';
      } else if (i) {
        html = dumps.length
          ? '<p class="text-warn">A pasta DT existe, mas o nand.bin está incompleto. Repita a cópia no DSi.</p>'
          : '<p class="text-warn">Nenhum DT…/nand.bin neste cartão. Confira se é o SD do DSi ou repita a cópia no console.</p>';
      }
      updateGate(!!i);
      return html;
    });
    copyBtn.onclick = async () => {
      const res = await runMountOp({ method: "copy_nand_backup" });
      if (!status.isConnected) return;
      if (res && res.success) {
        state.nandBackupVerified = true;
        backupFailed = false;
        status.innerHTML = `<div class="text-ok">${escapeHtml(
          res.message || "Backup da NAND copiado e verificado."
        )}</div>`;
      } else if (!res || res.error !== "cancelled") {
        state.nandBackupVerified = false;
        backupFailed = true;
        status.innerHTML = `<div class="text-danger">${escapeHtml(
          (res && res.error) ||
            "Falha ao verificar o backup da NAND. Faça outro dump no DSi antes de continuar."
        )}</div>`;
      }
      updateGate();
    };
    risk.onchange = () => updateGate();
    updateGate(false);
    go.onclick = () => {
      state.skipNandRisk = risk.checked && (!state.inspect?.has_nand_dump || backupFailed);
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
        "Bootloader permanente na memória interna do DSi. É a <strong>única</strong> etapa deste app que grava no console. Há um risco pequeno de brick; só avance com o backup da NAND pronto."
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
      if (res && res.success) {
        alert("Passo 2 concluído. Ejete o SD e coloque-o no DSi.");
        goNext();
      } else {
        showOpError(res, "Falha no Passo 2.");
      }
    };
  }

  function renderUnlaunchDsi(el) {
    el.innerHTML = `
      <div class="flex items-center gap-2 flex-wrap mb-2">
        <span class="risk-chip">Memória interna</span>
      </div>
      <div class="note note--warn">
        <strong>Atenção:</strong> o Unlaunch grava na NAND do console. É a <strong>única escrita na memória interna</strong> deste fluxo.
        Há um risco pequeno de brick. Só continue se tiver o backup da NAND. Use o instalador seguro v2.6 preparado pelo app.
      </div>
      <ol class="guide-list list-decimal">
        <li>No DSi: Câmera → ícone SD → Álbum (agora deve abrir o TWiLight Menu++).</li>
        <li>Abra <code>unlaunch-installer.dsi</code> (Safe Unlaunch installer).</li>
        <li>Aperte <strong>A</strong> após a mensagem WARNING.</li>
        <li>Se o LED da bateria estiver vermelho, conecte o carregador e continue.</li>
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
        <li>Ligue o DSi segurando <strong>A + B</strong>.</li>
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
        "Arquivos do TWiLight Menu++ atualizados (<code>BOOT.NDS</code> e pasta <code>_nds/</code>)",
        "Não coloca nem altera o instalador do Unlaunch",
      ])}
      ${drivePanelHtml()}
      <button type="button" class="btn-primary wizard-cta btn-primary--ok" id="wiz-upd">Atualizar TWiLight no SD</button>
    `;
    bindDrivePanel();
    document.getElementById("wiz-upd").onclick = async () => {
      const res = await runMountOp({ method: "update_twilight" });
      if (res && res.success) goNext();
      else {
        showOpError(res, "Falha ao atualizar.");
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
