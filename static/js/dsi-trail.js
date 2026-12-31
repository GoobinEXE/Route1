/**
 * Trilha do DSi (#dsi/preparar): oito etapas em ordem, do cartão vazio ao hiyaCFW.
 *
 * O estado de cada etapa vem do cartão. O que acontece dentro do console não aparece
 * nele, então as etapas 4 e 6 nunca são dadas como concluídas pelo app.
 */
(function () {
  const STEPS = ["format", "exploit", "dump", "copy", "menu", "unlaunch", "hiya"];
  const HIYA_ROOM_GB = 0.6;
  const $ = (id) => document.getElementById(id);
  let gen = 0;
  let chosenNand = null; // a escolha sobrevive à releitura do cartão
  let openedFor = ""; // cartão + etapa pendente já aberta: não reabre o que o usuário fechou

  function setState(key, text, kind) {
    const chip = document.querySelector(`#dsi-step-${key} [data-step-state]`);
    if (!chip) return;
    chip.textContent = text;
    chip.className = `chip chip--${kind || "idle"}${text ? "" : " hidden"}`;
  }

  /** Situação das etapas a partir da leitura do cartão. */
  function readSteps(sd, card) {
    const stage = card && card.family === "dsi" ? card.stage : "";
    const hasMenu = !!sd.has_twilight;
    const hasNand = !!sd.has_nand_dump;
    const formatOk = !!sd.is_fat32 && sd.cluster_ok !== false;
    // Depois do exploit, a pasta DCIM que a Câmera recria não atrapalha mais.
    const format = formatOk && (!sd.has_dcim || hasNand || hasMenu);
    const exploit = hasMenu || hasNand || (!!sd.has_pit && stage !== "pit_only");
    const dump = hasNand;
    let pending = "";
    if (!format) pending = "format";
    else if (!exploit) pending = "exploit";
    else if (!hasMenu) pending = dump ? "menu" : "dump";
    else if (sd.has_unlaunch_installer && !sd.has_hiya) pending = "unlaunch";
    return { format, exploit, dump, hasMenu, hasNand, hasHiya: !!sd.has_hiya, pending };
  }

  function paintSteps(sd, s) {
    const done = (ok) => (ok ? ["Feito", "ok"] : ["Pendente", "idle"]);
    setState("format", ...done(s.format));
    setState("exploit", ...done(s.exploit));
    setState("dump", ...(s.dump ? ["Feito", "ok"] : s.hasMenu ? ["Sem cópia no cartão", "warn"] : ["Pendente", "idle"]));
    setState("copy", s.hasNand ? "Recomendado" : "", "accent");
    setState("menu", ...done(s.hasMenu));
    setState("unlaunch", s.hasMenu ? "Confira no DSi" : "", "accent");
    setState("hiya", ...(s.hasHiya ? ["Feito", "ok"] : ["Opcional", "idle"]));

    const rows = $("dsi-format-rows");
    if (rows) {
      const kb = sd.cluster_bytes ? Math.round(sd.cluster_bytes / 1024) : 0;
      rows.innerHTML = [
        _r1sStateRow(sd.is_fat32, sd.is_fat32 ? "Formato FAT32" : `Formato ${escapeHtml(sd.fs_type || "desconhecido")}: precisa ser FAT32`),
        kb ? _r1sStateRow(sd.cluster_ok !== false, sd.cluster_ok !== false ? `Cluster de ${kb} KB` : `Cluster de ${kb} KB: o Unlaunch pede 32 KB`) : "",
        _r1sStateRow(!sd.has_dcim, sd.has_dcim ? "Há uma pasta <code>DCIM</code> na raiz" : "Sem pasta <code>DCIM</code> na raiz"),
      ].join("");
    }
    const redo = $("dsi-exploit-redo");
    if (redo) redo.classList.toggle("hidden", !s.hasMenu);
  }

  function clearSteps() {
    STEPS.forEach((key) => setState(key, ""));
    const rows = $("dsi-format-rows");
    if (rows) rows.innerHTML = "";
    const redo = $("dsi-exploit-redo");
    if (redo) redo.classList.add("hidden");
  }

  function renderHiya(sd) {
    const el = $("dsi-hiya-root");
    if (!el) return;
    if (!sd) {
      el.innerHTML = '<p class="text-[12px] text-fg-mute">Escolha o SD lateral do DSi na barra de cima.</p>';
      return;
    }
    const has = !!sd.has_hiya;
    const room = has || Number(sd.free_size_gb) >= HIYA_ROOM_GB;
    const okFormat = !!sd.is_fat32;
    el.innerHTML = `
      <p class="opt-does">O hiyaCFW copia o sistema do DSi para o cartão, e o console passa a usar essa cópia. Precisa do Unlaunch já instalado e do <code>nand.bin</code> do seu DSi.</p>
      <p class="text-[12px] text-fg-mute">Para saber se o Unlaunch está instalado, ligue o DSi segurando <strong>A + B</strong>: deve aparecer uma lista de arquivos.</p>
      <ul class="space-y-1.5">
        ${_r1sStateRow(has, has ? "hiyaCFW já está neste cartão" : "hiyaCFW ainda não instalado")}
        ${okFormat ? "" : _r1sStateRow(false, "O cartão precisa estar em FAT32 (etapa 1)")}
        ${room ? "" : _r1sStateRow(false, "Libere pelo menos 600 MB no cartão")}
      </ul>
      <div id="dsi-hiya-nand"></div>
      <div class="flex flex-wrap gap-2">
        ${has ? `<button type="button" class="btn-primary" data-hiya="update"${okFormat ? "" : " disabled"}>Atualizar hiyaCFW (preserva jogos e saves)</button>` : ""}
        <button type="button" class="${has ? "btn-ghost" : "btn-primary"}" data-hiya="install" disabled>${has ? "Recriar o sistema do cartão…" : "Gravar hiyaCFW no cartão"}</button>
        <button type="button" class="btn-ghost" data-hiya="dumptool">Colocar o dumpTool no cartão</button>
        <button type="button" class="btn-ghost" data-hiya="guide">Abrir o guia</button>
      </div>
      <p class="text-[12px] text-fg-mute">Sem o <code>nand.bin</code>? Coloque o dumpTool no cartão, ligue o DSi segurando A + B e abra <code>dumptool.nds</code>.</p>
      <p class="text-[12px] text-fg-mute">Depois de gravar, ligue o DSi com A + B e escolha hiyaCFW em OPTIONS → NO BUTTON. Não atualize o sistema pelas Configurações do DSi.</p>`;
    const button = (name) => el.querySelector(`[data-hiya="${name}"]`);
    const install = button("install");
    const picker = R1K.cardActions.nandPicker($("dsi-hiya-nand"), {
      selected: chosenNand,
      onChange: (nand) => {
        chosenNand = nand;
        install.disabled = !(nand && okFormat && (has || room));
      },
    });
    install.onclick = () => {
      const nand = picker.selected();
      if (!nand) return;
      if (
        has &&
        !confirm(
          "Recriar o sistema do cartão a partir do nand.bin?\n\n" +
            "Os arquivos do sistema são refeitos, e os saves de DSiWare são preservados. Leva vários minutos."
        )
      ) {
        return;
      }
      runMountOp({ method: "setup_hiya", nandPath: nand.id, updateOnly: false, sourceBtn: install });
    };
    if (button("update")) {
      button("update").onclick = (ev) => runMountOp({ method: "setup_hiya", updateOnly: true, sourceBtn: ev.currentTarget });
    }
    button("dumptool").onclick = (ev) => runMountOp({ method: "install_dumptool", sourceBtn: ev.currentTarget });
    button("guide").onclick = () => Wizard.openGoal("hiya");
    const step = $("dsi-step-hiya");
    // A busca lê pastas do computador: só com a etapa aberta.
    let searched = false;
    const searchOnce = () => {
      if (searched || !step.open) return;
      searched = true;
      picker.search();
    };
    step.ontoggle = searchOnce;
    searchOnce();
  }

  async function render(m) {
    const status = $("dsi-trail-status");
    if (!status) return;
    const mine = ++gen;
    const guide =
      '<button type="button" class="btn-primary btn-sm" onclick="Wizard.openGoal(\'sd-new\')">Abrir guia passo a passo</button>';
    if (!m) {
      status.innerHTML = `<p class="text-[13px] text-fg-mute">Escolha o <strong>SD lateral do DSi</strong> na barra de cima para ver em que etapa ele está.</p><div>${guide}</div>`;
      clearSteps();
      renderHiya(null);
      return;
    }
    status.innerHTML = '<p class="text-[13px] text-fg-mute">Lendo o cartão…</p>';
    const card = await R1K.shell.cardState();
    const sd = await R1K.cache.getSd(m);
    if (mine !== gen || !status.isConnected || (selectedDrive && selectedDrive.mount_path) !== m) return;
    if (!(sd && sd.success)) {
      status.innerHTML = `<p class="text-[13px] text-danger">${escapeHtml((sd && sd.error) || "Não foi possível ler o cartão.")}</p>`;
      clearSteps();
      renderHiya(null);
      return;
    }
    const s = readSteps(sd, card);
    const pendingTitle = s.pending ? document.querySelector(`#dsi-step-${s.pending} .fold-title`) : null;
    paintSteps(sd, s);
    const next = pendingTitle ? pendingTitle.firstChild.textContent.trim() : "";
    const warnings = card && card.family !== "n3ds" && Array.isArray(card.warnings) ? card.warnings : [];
    status.innerHTML = `
      <div class="flex items-start justify-between gap-3 flex-wrap">
        <p class="text-[13px] text-fg">${
          next
            ? `Próxima etapa: <strong>${escapeHtml(next)}</strong>`
            : "O cartão já tem o menu de jogos. Use a etapa 5 para atualizá-lo ou a 7 para o hiyaCFW."
        }</p>
        ${guide}
      </div>
      ${warnings.map((w) => `<div class="note note--warn">${escapeHtml(w)}</div>`).join("")}`;
    renderHiya(sd);
    const key = `${(selectedDrive && selectedDrive.volume_id) || m}|${s.pending}`;
    if (s.pending && key !== openedFor) {
      openedFor = key;
      const d = $(`dsi-step-${s.pending}`);
      if (d) d.open = true;
    }
  }

  window.R1K = window.R1K || {};
  window.R1K.dsiTrail = { render, readSteps };
})();
