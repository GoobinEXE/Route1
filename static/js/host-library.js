/**
 * Biblioteca do computador: jogos de uma pasta local ou de um NAS já conectado.
 *
 * A UI só conhece ids e nomes; o caminho da pasta e o endereço do NAS ficam no Python. Os jogos vêm
 * primeiro para o computador (fetch_library_items) e o lote, um token
 * "library:…", segue pela importação normal, com duplicatas e resultado.
 */
(() => {
  const esc = (s) => escapeHtml(String(s == null ? "" : s));
  const ROW = 44;
  const LAST_KEY = "r1s.hostlib.source";
  const PLATFORM = { nds: "DS", dsi: "DSi", gba: "GBA", gb: "GB", gbc: "GBC", nes: "NES", snes: "SNES", gen: "Mega Drive", sms: "Master System", gg: "Game Gear", tg16: "PC Engine", arquivo: "Compactado", outros: "Outros" };
  const platformName = (p) => PLATFORM[p] || String(p || "").toUpperCase();
  const fold = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const count = (n) => (n === 1 ? "1 jogo" : `${n} jogos`);
  const arr = (v) => (Array.isArray(v) ? v.filter(Boolean) : []);
  const errText = (e) => (e && e.message) || String(e);

  function rememberSource(current) {
    try {
      localStorage.setItem(LAST_KEY, current);
    } catch (_e) {
      /* só nesta sessão */
    }
  }

  function lastSource() {
    try {
      return localStorage.getItem(LAST_KEY) || "";
    } catch (_e) {
      return "";
    }
  }

  async function bridge() {
    return getApi() || (await waitForApi());
  }

  function open(target, importBatch) {
    const mount = typeof selectedDrive !== "undefined" && selectedDrive && selectedDrive.mount_path;
    if (!mount) {
      alert("Selecione um cartão SD primeiro.");
      return;
    }
    if (busy) {
      appendLog("Aguarde a operação em andamento terminar.", "warn");
      return;
    }

    let sources = [];
    let current = "";
    let items = [];
    let shown = [];
    let scanning = false;
    let connecting = false;
    let cacheInfo = null;
    let closed = false;
    let gen = 0;
    let form = ""; // "" | "new" | "unlock"
    const currentSource = () => sources.find((s) => s.id === current);
    const picked = new Set();

    const dlg = R1K.picodex.modal({
      title: "Jogos da pasta ou NAS",
      kicker: target === "dspico" ? "DSPico · Biblioteca" : "Biblioteca TWiLight",
      wide: true,
      onClose: () => {
        closed = true;
        gen += 1;
        if (scanning || connecting) bridge().then((api) => api.cancel_library_read()).catch(() => {});
      },
    });
    dlg.body.innerHTML = `
      <p class="pdx-hint">Escolha uma pasta deste computador ou de um NAS já conectado ao sistema, ou conecte o seu NAS por WebDAV. Use cópias dos seus próprios jogos ou homebrew. Os arquivos da pasta não são alterados.</p>
      <div class="flex items-center gap-2 flex-wrap">
        <select id="hl-source" class="field-select" aria-label="Pasta"></select>
        <button type="button" class="btn-ghost btn-sm" id="hl-add">Escolher pasta…</button>
        <button type="button" class="btn-ghost btn-sm" id="hl-dav">Conectar NAS…</button>
        <button type="button" class="btn-ghost btn-sm" id="hl-refresh">Atualizar lista</button>
        <button type="button" class="btn-ghost btn-sm" id="hl-forget">Esquecer pasta</button>
      </div>
      <form class="flex items-center gap-2 flex-wrap hidden" id="hl-form" autocomplete="off">
        <input type="text" id="hl-url" class="field-select" placeholder="https://nas.local:5006/jogos" aria-label="Endereço WebDAV" spellcheck="false" autocapitalize="off">
        <input type="text" id="hl-user" class="field-select" placeholder="Usuário" aria-label="Usuário" spellcheck="false" autocapitalize="off">
        <input type="password" id="hl-pass" class="field-select" placeholder="Senha" aria-label="Senha" autocomplete="off">
        <button type="submit" class="btn-primary btn-sm" id="hl-connect">Conectar</button>
        <button type="button" class="btn-ghost btn-sm" id="hl-form-close">Voltar</button>
        <p class="pdx-hint">O endereço precisa ser https:// e ficar na sua rede local ou VPN. A senha não é salva: o app pede de novo quando for reaberto.</p>
      </form>
      <div class="flex items-center gap-2 flex-wrap" id="hl-filters">
        <input type="search" id="hl-query" class="field-select" placeholder="Procurar jogo…" aria-label="Procurar jogo">
        <select id="hl-platform" class="field-select" aria-label="Sistema"></select>
        <button type="button" class="btn-ghost btn-sm" id="hl-all">Marcar todos</button>
      </div>
      <div class="pdx-status" id="hl-status" role="status"></div>
      <div id="hl-list" style="height:280px" tabindex="0" role="group" aria-label="Jogos da pasta"></div>
      <div class="flex items-center gap-2 flex-wrap" id="hl-cache">
        <label class="text-[12px] text-fg-mute flex items-center gap-2">Cópias guardadas no computador
          <select id="hl-limit" class="field-select">
            <option value="0">Não guardar</option>
            <option value="2">Até 2 GB</option>
            <option value="4">Até 4 GB</option>
            <option value="8">Até 8 GB</option>
            <option value="16">Até 16 GB</option>
          </select></label>
        <span class="text-[12px] text-fg-mute" id="hl-used"></span>
        <button type="button" class="btn-ghost btn-sm" id="hl-clear">Limpar cópias</button>
      </div>
      <div class="pdx-foot">
        <span class="pdx-writes" id="hl-total" aria-live="polite"></span>
        <button type="button" class="btn-primary btn-sm" id="hl-copy">Copiar para o cartão</button>
      </div>`;
    const $ = (id) => dlg.body.querySelector(`#hl-${id}`);
    const fail = (e) => {
      if (!closed) $("status").textContent = errText(e);
    };

    const list = R1K.virtual.createVirtualList($("list"), [], {
      rowHeight: ROW,
      renderRow: (it) => {
        const row = document.createElement("label");
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = picked.has(it.id);
        cb.onchange = () => {
          if (cb.checked) picked.add(it.id);
          else picked.delete(it.id);
          drawTotal();
        };
        const name = document.createElement("span");
        name.className = "truncate flex-1 min-w-0 text-[13px]";
        name.textContent = it.name;
        name.title = it.folder ? `${it.folder}/${it.name}` : it.name;
        const meta = document.createElement("span");
        meta.className = "text-[12px] text-fg-mute";
        meta.textContent = `${platformName(it.platform)} · ${formatProgressBytes(it.size)}${it.saves ? " · com save" : ""}`;
        row.append(cb, name, meta);
        return row;
      },
    });

    function drawTotal() {
      let size = 0;
      items.forEach((i) => {
        if (picked.has(i.id)) size += Number(i.size) || 0;
      });
      $("total").textContent = picked.size ? `${count(picked.size)} · ${formatProgressBytes(size)}` : "Nenhum jogo marcado";
      $("copy").disabled = !picked.size || scanning;
      const all = shown.length > 0 && shown.every((i) => picked.has(i.id));
      $("all").textContent = all ? "Desmarcar todos" : "Marcar todos";
      $("all").disabled = !shown.length;
    }

    function drawList() {
      const q = fold($("query").value.trim());
      const p = $("platform").value;
      shown = items.filter((i) => (!p || i.platform === p) && (!q || fold(`${i.folder}/${i.name}`).includes(q)));
      $("list").scrollTop = 0;
      list.setItems(shown);
      if (items.length && !shown.length) $("status").textContent = "Nenhum jogo com esse filtro.";
      else if (items.length) $("status").textContent = shown.length === items.length ? count(items.length) : `${shown.length} de ${count(items.length)}`;
      drawTotal();
    }

    function drawSources() {
      $("source").innerHTML = sources.length
        ? sources.map((s) => `<option value="${esc(s.id)}"${s.id === current ? " selected" : ""}>${esc(s.label)}</option>`).join("")
        : `<option value="">Nenhuma pasta</option>`;
      const idle = !scanning;
      const focused = document.activeElement;
      $("source").disabled = !sources.length || !idle;
      $("add").disabled = !idle;
      $("forget").disabled = !current || !idle;
      $("refresh").disabled = !current;
      $("refresh").textContent = scanning ? "Parar leitura" : "Atualizar lista";
      $("dav").disabled = !idle;
      $("form").classList.toggle("hidden", !form);
      $("url").classList.toggle("hidden", form !== "new");
      $("user").classList.toggle("hidden", form !== "new");
      $("form-close").classList.toggle("hidden", form !== "new");
      $("filters").classList.toggle("hidden", !items.length || !!form);
      $("list").classList.toggle("hidden", !items.length || !!form);
      $("cache").classList.toggle("hidden", !!form);
      // Controle desabilitado ou escondido perde o foco: ele segue para o primeiro que ainda serve.
      if (focused && dlg.body.contains(focused) && (focused.disabled || !focused.getClientRects().length)) dlg.focusFirst();
    }

    function drawCache(cache) {
      if (!cache || closed) return;
      cacheInfo = cache;
      $("limit").value = String(cache.limit_gb);
      $("used").textContent = cache.used ? `${formatProgressBytes(cache.used)} em uso` : "Nada guardado";
      $("clear").disabled = !cache.used;
    }

    async function scan() {
      const my = ++gen;
      scanning = false;
      items = [];
      picked.clear();
      if (!current) {
        drawSources();
        drawList();
        $("status").textContent = "Escolha uma pasta para ver os jogos.";
        return;
      }
      form = "";
      const src = currentSource();
      if (src && src.locked) {
        form = "unlock";
        drawSources();
        drawList();
        $("status").textContent = `Informe a senha de ${src.label || "sua pasta"}.`;
        $("pass").focus();
        return;
      }
      scanning = true;
      let message = "";
      try {
        rememberSource(current);
        drawSources();
        drawList();
        $("status").textContent = "Lendo a pasta…";
        const api = await bridge();
        const res = await api.scan_library_source(current);
        if (my !== gen) return;
        if (res && res.success) {
          items = arr(res.items).filter((i) => arr(i.targets).includes(target));
          const kinds = [...new Set(items.map((i) => i.platform))].sort((a, b) => platformName(a).localeCompare(platformName(b)));
          $("platform").innerHTML = `<option value="">Todos os sistemas</option>${kinds.map((k) => `<option value="${esc(k)}">${esc(platformName(k))}</option>`).join("")}`;
          $("query").value = "";
          const notes = [];
          if (!items.length) notes.push("Nenhum jogo compatível nesta pasta.");
          if (res.truncated) notes.push(`A pasta é grande demais e a lista está incompleta (${count(items.length)}). Adicione uma pasta menor para ver o resto.`);
          const skipped = Number(res.skipped_folders) || 0;
          if (skipped > 0) notes.push(skipped === 1 ? "1 pasta não foi lida." : `${skipped} pastas não foram lidas.`);
          message = notes.join(" ");
        } else {
          message = (res && res.error) || "Não foi possível ler a pasta.";
          // Senha recusada: o Python a esqueceu e a fonte volta a ficar bloqueada.
          const again = await api.list_library_sources();
          if (my !== gen) return;
          if (again && again.success) sources = arr(again.sources);
          if (currentSource() && currentSource().locked) form = "unlock";
        }
      } catch (e) {
        message = errText(e);
      } finally {
        // Outra leitura, ou o fechamento da janela, já cuida do próprio estado.
        if (my === gen) {
          scanning = false;
          drawSources();
          drawList();
          if (message) $("status").textContent = message;
        }
      }
    }

    async function loadSources(select) {
      const api = await bridge();
      const res = await api.list_library_sources();
      if (closed) return;
      sources = arr(res && res.sources);
      drawCache(res && res.cache);
      const want = select || lastSource();
      current = (sources.find((s) => s.id === want) || sources[0] || { id: "" }).id;
      if (!current) form = "";
      await scan();
      if (!(res && res.success) && !closed) $("status").textContent = (res && res.error) || "Não foi possível abrir a biblioteca.";
    }

    $("source").onchange = () => {
      current = $("source").value;
      scan();
    };
    $("add").onclick = async () => {
      try {
        const api = await bridge();
        const res = await api.add_library_source();
        if (closed || !res || res.cancelled) return;
        if (res.success && res.source) await loadSources(res.source.id);
        else $("status").textContent = res.error || "Não foi possível adicionar a pasta.";
      } catch (e) {
        fail(e);
      }
    };
    $("dav").onclick = () => {
      form = "new";
      $("pass").value = "";
      $("status").textContent = "";
      drawSources();
      $("url").focus();
    };
    $("form-close").onclick = () => {
      form = "";
      $("pass").value = "";
      scan();
    };
    $("form").onsubmit = async (ev) => {
      ev.preventDefault();
      if ($("connect").disabled) return;
      const mode = form;
      const url = $("url").value.trim();
      const user = $("user").value.trim();
      const pass = $("pass").value;
      const id = current;
      if (mode === "new" && !url) {
        $("status").textContent = "Informe o endereço do NAS.";
        return;
      }
      $("connect").disabled = true;
      connecting = true;
      $("status").textContent = "Conectando ao NAS…";
      try {
        const api = await bridge();
        if (closed) return;
        const send = (trust) => (mode === "new" ? api.connect_library_webdav(url, user, pass, trust) : api.unlock_library_source(id, pass));
        let res = await send("");
        if (!closed && res && res.success && res.needs_trust) {
          if (mode !== "new") {
            $("status").textContent = "O certificado do NAS mudou. Se foi você que trocou, use Conectar NAS… com o mesmo endereço.";
            return;
          }
          const fp = (String(res.needs_trust).match(/../g) || []).join(":").toUpperCase();
          if (!fp) {
            // Sem a impressão digital não há o que comparar: nada de pedir confiança.
            $("status").textContent = "O app não conseguiu ler o certificado do NAS. Tente de novo.";
            return;
          }
          const why = res.changed ? "O certificado deste NAS mudou desde a última vez." : "O certificado deste NAS não é reconhecido pelo sistema. Isso é comum em NAS doméstico.";
          if (!confirm(`${why}\n\nCompare a impressão digital SHA-256 com a que aparece no painel do NAS:\n${fp}\n\nConfiar neste certificado?`)) {
            $("status").textContent = "Conexão cancelada. Nenhuma senha foi enviada.";
            return;
          }
          res = await send(res.needs_trust);
        }
        if (closed) return;
        if (res && res.success && res.source) {
          $("pass").value = "";
          form = "";
          connecting = false; // daqui em diante quem responde pela leitura é o scan
          await loadSources(res.source.id);
        } else {
          $("status").textContent = (res && res.error) || "Não foi possível conectar ao NAS.";
        }
      } catch (e) {
        fail(e);
      } finally {
        connecting = false;
        if (!closed) $("connect").disabled = false;
      }
    };
    $("limit").onchange = async () => {
      try {
        const api = await bridge();
        const res = await api.set_library_cache(Number($("limit").value));
        if (closed) return;
        if (!res || !res.success) throw new Error((res && res.error) || "Não foi possível mudar o limite.");
        drawCache(res.cache);
      } catch (e) {
        drawCache(cacheInfo); // o seletor volta ao limite que está valendo
        fail(e);
      }
    };
    $("clear").onclick = async () => {
      try {
        const api = await bridge();
        const res = await api.clear_library_cache();
        if (closed) return;
        if (!res || !res.success) throw new Error((res && res.error) || "Não foi possível limpar as cópias.");
        drawCache(res.cache);
      } catch (e) {
        fail(e);
      }
    };
    $("refresh").onclick = async () => {
      if (!scanning) {
        scan();
        return;
      }
      try {
        const api = await bridge();
        await api.cancel_library_read();
      } catch (e) {
        fail(e);
      }
    };
    $("forget").onclick = async () => {
      if (!confirm("Tirar esta pasta da biblioteca? Os arquivos dela continuam onde estão.")) return;
      try {
        const api = await bridge();
        const res = await api.remove_library_source(current);
        if (closed) return;
        if (!res || !res.success) throw new Error((res && res.error) || "Falha ao tirar a pasta.");
        await loadSources();
      } catch (e) {
        fail(e);
      }
    };
    $("query").oninput = drawList;
    $("platform").onchange = drawList;
    $("all").onclick = () => {
      const all = shown.every((i) => picked.has(i.id));
      shown.forEach((i) => (all ? picked.delete(i.id) : picked.add(i.id)));
      list.refresh();
      drawTotal();
    };
    $("copy").onclick = () => {
      const ids = [...picked];
      // Fecha antes: a barra de progresso, com o Cancelar, fica atrás da janela.
      dlg.close();
      copy(mount, current, ids, target, importBatch);
    };

    drawSources();
    drawTotal();
    loadSources().catch(fail);
  }

  async function copy(mount, source, ids, target, importBatch) {
    if (busy) {
      appendLog("Aguarde a operação em andamento terminar.", "warn");
      return;
    }
    let token = null;
    let api = null;
    try {
      setBusy(true, null, { op: "library_fetch", label: "Preparando a cópia…" });
      api = await bridge();
      appendLog(`Lendo ${count(ids.length)} da biblioteca…`, "info");
      const res = await api.fetch_library_items(mount, source, ids, target);
      if (res && res.success) token = res.token;
      else if (res && res.cancelled) appendLog("Cópia cancelada. Nada foi gravado no cartão.", "warn");
      else appendLog((res && res.error) || "Falha ao ler a biblioteca.", "error");
    } catch (e) {
      appendLog(errText(e), "error");
    } finally {
      setBusy(false);
    }
    if (!token) return;
    try {
      const now = typeof selectedDrive !== "undefined" && selectedDrive && selectedDrive.mount_path;
      if (now !== mount) appendLog("O cartão selecionado mudou. Nada foi gravado.", "warn");
      else await importBatch(token);
    } catch (e) {
      appendLog(errText(e), "error");
    } finally {
      await Promise.resolve(api.release_library_batch(token)).catch(() => {});
    }
  }

  window.R1K = window.R1K || {};
  window.R1K.hostLibrary = { open };
})();
