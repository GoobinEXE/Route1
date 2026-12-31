/**
 * Verificar Atualizações — ecossistema DSPico.
 */
(function () {
  let lastComponents = [];
  function escapeHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function panel() {
    return document.getElementById("updates-panel");
  }

  function drivePath() {
    if (typeof selectedDrive !== "undefined" && selectedDrive && selectedDrive.mount_path) {
      return selectedDrive.mount_path;
    }
    return "";
  }

  async function check() {
    const el = panel();
    if (!el) return;
    el.classList.remove("hidden");
    // O progresso aparece aqui mesmo; a gaveta Atividade fica para as escritas no cartão.
    el.innerHTML = '<p class="text-[12px] text-fg-mute">Verificando versões no cartão, no app e no GitHub…</p>';

    try {
      const api = typeof waitForApi === "function" ? await waitForApi() : window.pywebview && pywebview.api;
      if (!api || typeof api.check_dspico_updates !== "function") {
        el.innerHTML =
          '<p class="text-[12px] text-fg-mute">Esta versão do app não verifica atualizações aqui. Use Reinstalar pacote oficial.</p>';
        return;
      }
      const path = drivePath();
      const res = await api.check_dspico_updates(path || "");
      render(res);
    } catch (e) {
      el.innerHTML = `<p class="text-[12px] text-danger">Falha ao verificar: ${escapeHtml(e.message || e)}</p>`;
    }
  }

  function render(res) {
    const el = panel();
    if (!el) return;
    if (!res || res.success === false) {
      el.innerHTML = `<p class="text-[12px] text-danger">${escapeHtml((res && res.error) || "Sem resposta")}</p>`;
      return;
    }
    const comps = res.components || [];
    lastComponents = comps;
    if (!comps.length) {
      el.innerHTML = '<p class="text-[12px] text-fg-mute">Nenhum componente reportado.</p>';
      return;
    }
    const head =
      '<div class="updates-row text-fg-mute font-medium">' +
      "<span>Componente</span><span>No cartão</span><span>Conferida no app</span><span>Mais recente</span><span></span></div>";
    const rows = comps
      .map((c) => {
        const id = escapeHtml(c.id || c.name || "");
        const name = escapeHtml(c.label || c.name || c.id || "");
        const installed = escapeHtml(c.installed_version && c.installed_version !== "unknown" ? c.installed_version : "desconhecida");
        const pinned = escapeHtml(c.pinned_version && c.pinned_version !== "unknown" ? c.pinned_version : "—");
        const latest = escapeHtml(c.latest_version && c.latest_version !== "unknown" ? c.latest_version : "—");
        const actions = [];
        if (c.can_install_pinned) {
          actions.push(
            `<button type="button" class="btn-ghost !text-[11px]" onclick="R1K.updates.install('${id}','pinned')">Instalar conferida</button>`
          );
        }
        if (c.can_install_latest) {
          actions.push(
            `<button type="button" class="btn-primary !text-[11px] !px-2 !py-1" onclick="R1K.updates.install('${id}','latest')">Instalar mais recente</button>`
          );
        }
        if (c.release_url) {
          actions.push(
            `<button type="button" class="btn-ghost !text-[11px]" onclick="R1K.updates.openUrl('${escapeHtml(c.release_url)}')">Abrir</button>`
          );
        }
        const variantTag =
          c.installed_variant === "enhanced"
            ? ' <span class="enhanced-tag">Enhanced</span>'
            : c.installed_variant === "official"
            ? ' <span class="text-fg-mute">(oficial)</span>'
            : "";
        const note = c.note ? `<div class="text-[11px] text-fg-mute">${escapeHtml(c.note)}</div>` : "";
        return (
          `<div class="updates-row"><span>${name}${note}</span><span>${installed}${variantTag}</span><span>${pinned}</span><span>${latest}</span>` +
          `<span class="flex flex-wrap gap-1 justify-end">${actions.join("")}</span></div>`
        );
      })
      .join("");
    const pinnedOnly =
      res.download_channel === "verified"
        ? '<div class="note mb-2">O app está em «Só versões conferidas», por isso não consulta nem instala as mais recentes. <button type="button" class="text-accent-fg font-medium" onclick="R1K.shell.navigate(\'settings\')">Mudar em Configurações</button></div>'
        : "";
    el.innerHTML = pinnedOnly + head + rows + enhancedHtml(comps);
  }

  /** Cartão de recomendação das variantes Enhanced (opt-in, nunca o padrão). */
  function enhancedHtml(comps) {
    const cards = [];
    for (const c of comps) {
      for (const v of c.variants || []) {
        const id = escapeHtml(c.id);
        const on = c.installed_variant === "enhanced";
        const btns = [];
        if (v.can_install_pinned) {
          btns.push(
            `<button type="button" class="btn-primary !text-[11px] !px-2 !py-1" onclick="R1K.updates.install('${id}','pinned','enhanced')">${
              on ? "Reinstalar" : "Instalar"
            } ${escapeHtml(v.pinned_version)}</button>`
          );
        }
        if (v.can_install_latest && v.latest_version !== v.pinned_version) {
          btns.push(
            `<button type="button" class="btn-ghost !text-[11px]" onclick="R1K.updates.install('${id}','latest','enhanced')">Mais recente (${escapeHtml(
              v.latest_version
            )})</button>`
          );
        }
        if (on && c.can_install_pinned) {
          btns.push(
            `<button type="button" class="btn-ghost btn-ghost--muted !text-[11px]" onclick="R1K.updates.install('${id}','pinned','official')">Voltar ao oficial</button>`
          );
        }
        btns.push(
          `<button type="button" class="btn-ghost !text-[11px]" onclick="R1K.updates.openUrl('${escapeHtml(v.release_url)}')">Notas da release</button>`
        );
        cards.push(`<div class="enhanced-card">
            <h4>${escapeHtml(v.label)}
              ${v.recommended ? '<span class="enhanced-tag">Recomendado</span>' : ""}
              <span class="enhanced-tag enhanced-tag--warn">Não oficial</span>
              ${on ? '<span class="text-ok text-[11px]">instalado neste cartão</span>' : ""}
            </h4>
            <p>${escapeHtml(v.summary)}</p>
            <p class="enhanced-disclaimer">${escapeHtml(v.disclaimer)}</p>
            <div class="flex flex-wrap gap-1">${btns.join("")}</div>
          </div>`);
      }
    }
    if (!cards.length) return "";
    return `<div class="space-y-2 pt-3">
        <p class="text-[12px] text-fg-mute">Variantes opcionais. O Route 1 Studio instala sempre o oficial do LNH team por padrão; estas versões trazem mais funções e o RouteDex tira proveito delas.</p>
        ${cards.join("")}
      </div>`;
  }

  const ENHANCED_CONFIRM = {
    "pico-launcher":
      "Instalar o Pico Launcher Enhanced (fork de rasalopa, não oficial)?\n\n" +
      "• Substitui só /_picoboot.nds e os temas incluídos; jogos, saves, capas e configurações ficam.\n" +
      "• Grava favoritos e estatísticas em /_pico/gamedata.json.\n" +
      "• Problemas desta versão vão para github.com/rasalopa/pico-launcher-enhanced, não para o LNH team.\n" +
      "• Pode voltar ao oficial a qualquer momento neste painel.",
    "pico-loader":
      "Instalar o Pico Loader Enhanced (fork de rasalopa, não oficial)?\n\n" +
      "• Só para o DSPico: em outro flashcard mantenha o loader feito para ele.\n" +
      "• Substitui picoLoader7.bin e picoLoader9.bin; aplist/savelist/patchlist do oficial ficam.\n" +
      "• Volta ao launcher dentro do jogo com L + R + Direita + Select; jogos DSi-enhanced e modo DSi ainda não.\n" +
      "• Problemas desta versão vão para o rasalopa, não para o LNH team.",
  };

  async function install(component, channel, variant) {
    const path = drivePath();
    const v = variant || "official";
    if (!path) {
      alert("Selecione o microSD do DSPico.");
      return;
    }
    if (v === "enhanced") {
      if (!confirm(ENHANCED_CONFIRM[component] || "Instalar a variante Enhanced (não oficial)?")) return;
    } else if (channel === "latest") {
      const comp = (lastComponents || []).find((c) => c.id === component) || {};
      const repo = String(comp.release_url || "").replace(/^https:\/\/github\.com\//, "").replace(/\/releases$/, "");
      const what =
        component === "picodex"
          ? "Atualizar os dados da PicoDex (manifesto de versões do Pico Loader) para a release mais recente?\n\nNão grava nada no microSD."
          : `Instalar a versão mais recente de ${comp.label || component} a partir de github.com/${repo || "LNH-team"}?\n\nO arquivo será verificado pelo hash SHA-256 da release.`;
      if (!confirm(what)) return;
    }
    try {
      const api = typeof waitForApi === "function" ? await waitForApi() : window.pywebview && pywebview.api;
      if (!api || typeof api.install_dspico_component !== "function") {
        alert("Instalação de componentes indisponível.");
        return;
      }
      if (typeof setBusy === "function") setBusy(true);
      const res = await api.install_dspico_component(path, component, channel, v);
      if (res && res.success) {
        if (window.R1K && R1K.cache) R1K.cache.invalidate(path);
        if (typeof appendLog === "function") appendLog(res.message || "Componente instalado.", "ok");
        await check();
      } else {
        alert((res && res.error) || "Falha na instalação.");
      }
    } catch (e) {
      alert(String(e.message || e));
    } finally {
      if (typeof setBusy === "function") setBusy(false);
    }
  }

  async function openUrl(url) {
    try {
      const api = typeof waitForApi === "function" ? await waitForApi() : window.pywebview && pywebview.api;
      if (api && typeof api.open_external_url === "function") {
        await api.open_external_url(url);
      }
    } catch (e) {
      /* ignore */
    }
  }

  window.R1K = window.R1K || {};
  window.R1K.updates = { check, install, openUrl, render };
})();
