/**
 * Aplicar um patch local (xdelta3 ou BPS) à cópia do jogo do usuário.
 *
 * O Python guarda os caminhos: a UI só recebe ids e nomes. O resultado é sempre
 * um arquivo novo; copiar para o cartão usa a importação normal.
 */
(() => {
  async function bridge() {
    return getApi() || (await waitForApi());
  }

  const cardMount = () => (typeof selectedDrive !== "undefined" && selectedDrive && selectedDrive.mount_path) || "";

  function open(target, importBatch) {
    if (busy) {
      appendLog("Aguarde a operação em andamento terminar.", "warn");
      return;
    }
    const picks = { rom: null, patch: null, folder: null };
    let running = false;
    let closed = false;
    let token = null;

    /** Só há lote para liberar com token; se falhar, o Python limpa ao fechar o app. */
    const free = async (t) => {
      if (!t) return;
      try {
        const api = await bridge();
        await api.release_library_batch(t);
      } catch (_e) {
        /* cópia temporária: não atrapalha o resultado */
      }
    };
    const release = () => {
      const t = token;
      token = null;
      free(t);
    };

    const dlg = R1K.picodex.modal({
      title: "Aplicar patch",
      kicker: target === "dspico" ? "DSPico · Biblioteca" : "Biblioteca TWiLight",
      onClose: () => {
        closed = true;
        if (running) bridge().then((api) => api.cancel_library_read()).catch(() => {});
        release();
      },
    });
    dlg.body.innerHTML = `
      <p class="pdx-hint">Escolha a sua cópia do jogo e o arquivo do patch (xdelta3 ou BPS). O app cria um arquivo novo e não altera o original.</p>
      <div class="flex items-center gap-2"><button type="button" class="btn-ghost btn-sm" id="rp-rom">Escolher jogo…</button><span class="truncate flex-1 min-w-0 text-[13px]" id="rp-rom-name"></span></div>
      <div class="flex items-center gap-2"><button type="button" class="btn-ghost btn-sm" id="rp-patch">Escolher patch…</button><span class="truncate flex-1 min-w-0 text-[13px]" id="rp-patch-name"></span></div>
      <div class="flex items-center gap-2"><button type="button" class="btn-ghost btn-sm" id="rp-folder">Salvar em…</button><span class="truncate flex-1 min-w-0 text-[13px]" id="rp-folder-name"></span></div>
      <div class="pdx-status" id="rp-status" role="status"></div>
      <div class="pdx-foot">
        <button type="button" class="btn-ghost btn-sm" id="rp-card">Copiar para o cartão</button>
        <button type="button" class="btn-primary btn-sm" id="rp-run">Aplicar patch</button>
      </div>`;
    const $ = (id) => dlg.body.querySelector(`#rp-${id}`);
    const status = (text) => {
      if (!closed) $("status").textContent = text;
    };

    function draw() {
      if (closed) return;
      const empty = { rom: "Nenhum jogo escolhido", patch: "Nenhum patch escolhido", folder: "Mesma pasta do jogo" };
      Object.keys(picks).forEach((k) => {
        const name = picks[k] ? picks[k].name : empty[k];
        $(`${k}-name`).textContent = name;
        $(`${k}-name`).title = name;
        $(k).disabled = running;
      });
      $("run").textContent = running ? "Cancelar" : "Aplicar patch";
      $("run").disabled = !running && !(picks.rom && picks.patch);
      $("card").classList.toggle("hidden", !token);
      $("card").disabled = running;
    }

    async function pick(kind) {
      try {
        const api = await bridge();
        const res = await api.pick_patch_input(kind);
        if (closed || !res || res.cancelled) return;
        if (!res.success || !res.pick) {
          status(res.error || "Não foi possível abrir o que você escolheu.");
          return;
        }
        picks[kind] = res.pick;
        release();
        status("");
        draw();
      } catch (e) {
        status(e.message || String(e));
      }
    }

    async function run() {
      // Checado antes de qualquer await: dois cliques seguidos não abrem duas execuções.
      if (running) {
        status("Cancelando…");
        const api = await bridge();
        if (running) await api.cancel_library_read();
        return;
      }
      if (!picks.rom || !picks.patch) return;
      running = true;
      release();
      let text = "";
      try {
        draw();
        status("Aplicando o patch…");
        const api = await bridge();
        if (closed) return;
        const res = await api.apply_rom_patch(picks.rom.id, picks.patch.id, picks.folder ? picks.folder.id : "", cardMount());
        if (res && res.success) {
          const size = formatProgressBytes(res.size);
          if (!closed && Array.isArray(res.targets) && res.targets.includes(target)) token = res.token || null;
          else free(res.token);
          text = res.verified
            ? `Pronto: ${res.name} (${size}). O resultado conferiu com o patch.`
            : `Criado: ${res.name} (${size}). Este patch não traz verificação, então o app não tem como confirmar se o jogo escolhido era o certo. Teste antes de usar.`;
          if (res.card_ready === false) {
            text += " A cópia para o cartão não ficou pronta. Para usar o jogo, escolha este arquivo em «Adicionar jogos».";
          }
          appendLog(text, res.verified ? "success" : "warn");
        } else if (res && res.cancelled) {
          text = "Cancelado. Nenhum arquivo foi criado.";
        } else {
          text = (res && res.error) || "Não foi possível aplicar o patch.";
        }
      } catch (e) {
        text = (e && e.message) || String(e);
      } finally {
        running = false;
        status(text);
        draw();
      }
    }

    async function toCard() {
      if (!cardMount()) {
        status("Selecione um cartão SD primeiro.");
        return;
      }
      if (busy) {
        status("Aguarde a operação em andamento terminar.");
        return;
      }
      const t = token;
      if (!t) return; // segundo clique: o primeiro já levou o lote
      token = null; // a partir daqui, quem libera é este fluxo
      dlg.close();
      try {
        await importBatch(t);
      } finally {
        await free(t);
      }
    }

    ["rom", "patch", "folder"].forEach((k) => {
      $(k).onclick = () => pick(k);
    });
    $("run").onclick = () => run().catch((e) => status(e.message || String(e)));
    $("card").onclick = () => toCard().catch((e) => appendLog(e.message || String(e), "error"));
    draw();
  }

  window.R1K = window.R1K || {};
  window.R1K.romPatch = { open };
})();
