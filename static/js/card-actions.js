/**
 * Peças usadas pelo assistente e pelas telas diretas: escolha do nand.bin,
 * ejeção do cartão e importação de um arquivo do usuário.
 */
(function () {
  const ERRORS = {
    busy: "Outra operação ainda está em andamento. Aguarde e tente de novo.",
    no_drive: "Nenhum cartão encontrado. Conecte o cartão ao computador.",
    changed: "O cartão mudou durante a operação. Verifique e tente de novo.",
  };
  const errorText = (res, fallback) => ERRORS[res && res.error] || (res && res.error) || fallback;
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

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
   * Lista os nand.bin encontrados em `host`; o primeiro que serve já vem marcado.
   * options: { selected, onChange(nand), beforeSearch() }. A tela recebe só ids e
   * textos: o caminho fica no Python.
   */
  function nandPicker(host, options = {}) {
    let selected = options.selected || null;
    let found = [];
    let problem = "";
    host.innerHTML = `
      <div class="space-y-2 text-[12px]" data-nand="list" role="status"></div>
      <div class="flex flex-col sm:flex-row gap-2 flex-wrap mt-2">
        <button type="button" class="btn-secondary wizard-cta" data-nand="search">Procurar de novo</button>
        <button type="button" class="btn-secondary wizard-cta" data-nand="file">Escolher outro nand.bin…</button>
      </div>`;
    const box = host.querySelector('[data-nand="list"]');
    const searchBtn = host.querySelector('[data-nand="search"]');
    const fileBtn = host.querySelector('[data-nand="file"]');
    const group = `nand-${host.id || "picker"}`;
    const changed = () => {
      if (options.onChange) options.onChange(selected);
    };

    const paint = () => {
      const good = found.filter((n) => n.usable);
      const bad = found.filter((n) => !n.usable);
      selected = good.find((n) => selected && n.id === selected.id) || good[0] || null;
      box.innerHTML = `
        ${problem ? `<p class="text-danger">${escapeHtml(problem)}</p>` : ""}
        ${good
          .map(
            (n) => `
            <label class="choice">
              <input type="radio" name="${escapeHtml(group)}" value="${escapeHtml(n.id)}"${selected.id === n.id ? " checked" : ""}>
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
      box.querySelectorAll('input[type="radio"]').forEach((inp) => {
        inp.addEventListener("change", () => {
          selected = found.find((n) => n.id === inp.value) || null;
          changed();
        });
      });
      changed();
    };

    const search = async () => {
      searchBtn.disabled = true;
      box.innerHTML = '<p class="text-fg-mute">Procurando nand.bin no cartão, na Área de Trabalho, em Downloads e em Documentos…</p>';
      let res;
      try {
        if (options.beforeSearch) await options.beforeSearch();
        const api = getApi() || (await waitForApi());
        res = selectedDrive
          ? await readWhenFree(() => api.find_nand_sources(selectedDrive.mount_path))
          : { success: false, error: ERRORS.no_drive };
      } catch (e) {
        res = { success: false, error: (e && e.message) || String(e) };
      }
      if (!box.isConnected) return;
      searchBtn.disabled = false;
      const list = res && res.success && Array.isArray(res.sources) ? res.sources.filter(Boolean) : [];
      // O arquivo escolhido à mão continua na lista depois de uma nova busca.
      const picked = selected && selected.picked && !list.some((n) => n.id === selected.id) ? [selected] : [];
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
        selected = { ...res.source, picked: true };
        found = [selected, ...found.filter((n) => n.id !== selected.id)];
        problem = "";
      } else {
        problem = (res && res.error) || "Não foi possível abrir o arquivo.";
      }
      paint();
    };
    return { search, selected: () => selected };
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

  window.R1K = window.R1K || {};
  window.R1K.cardActions = { nandPicker, importOwnFile, readWhenFree, errorText, ERRORS };
})();
