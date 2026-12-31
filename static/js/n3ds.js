/**
 * Nintendo 3DS — desbloqueio guiado em quatro etapas.
 *
 * Identificar → Preparar o cartão → No console → Finalizar. A etapa atual vem do
 * que está gravado no cartão (inspect_n3ds_sd). «Cartão do 3DS» é sempre o SD do
 * console, nunca o microSD do DSPico.
 */
(function () {
  const STORE_KEY = "route1.n3ds";
  const GUIDE_URL = "https://3ds.hacks.guide/";
  const UF2_URL = "https://github.com/coderkei/dspico-hybrid-fw/releases";
  const STEPS = ["Identificar o console", "Preparar o cartão", "No console", "Finalizar e guardar os backups"];
  const BOOT_FIRM = {
    luma: "Luma3DS",
    safeb9s: "SafeB9SInstaller (instalador do boot9strap)",
    other: "arquivo de outro programa",
    corrupt: "arquivo corrompido",
  };
  const BOOT9STRAP = { ok: "arquivos conferidos", incomplete: "faltam arquivos", mismatch: "não confere com o SHA-256" };

  const form = { model: "", version: "", dspico: false };
  let rec = null;
  let recError = "";
  let recLoading = false;
  let method = "";
  let confirmed = false; // «Continuar para o cartão»: só então a etapa 1 fecha
  let mount = null;
  let info = null;
  let infoError = "";
  let ask = null; // confirmação aberta na etapa 2: { text, replace }
  let result = null; // resultado da última gravação: { step, ok, uncertain, text }
  let backup = null; // última cópia: { ok, dest, text, verified, warnings }
  // Declarações sobre o console, que o cartão não prova. Nunca persistidas; zeram a
  // cada troca ou releitura do cartão.
  let b9sOk = false; // «O boot9strap foi instalado no console»
  let selectOk = false; // teste do SELECT feito pelo usuário
  let stale = false; // a lista de unidades mudou: a próxima leitura ignora o cache
  let fw = { path: "", check: null, vols: null, error: "", ask: false };
  // Manutenção: lida só com a seção aberta. ask = { text, names, paths }.
  let care = { info: null, error: "", ask: null };
  let careGen = 0;
  let openStep = 0;
  let recGen = 0;
  let infoGen = 0;
  let picking = false; // seletor de arquivos aberto: um por vez
  let findingRp2 = false;
  let rp2Gen = 0;
  let uf2Gen = 0;

  const $ = (id) => document.getElementById(id);
  const esc = (v) => escapeHtml(v == null ? "" : v);
  const list = (v) => (Array.isArray(v) ? v : []);
  const drive = () => (selectedDrive && selectedDrive.mount_path) || null;
  const focusOn = (el, opts) => {
    if (el) el.focus(opts);
  };
  const known = (n) => n != null && n !== "" && Number.isFinite(Number(n)) && Number(n) >= 0;
  const gb = (n) => (known(n) ? `${(Number(n) / 1e9).toFixed(1).replace(".", ",")} GB` : "tamanho desconhecido");
  const size = (n) => (known(n) && Number(n) < 1e9 ? `${Math.max(1, Math.round(Number(n) / 1e3))} KB` : gb(n));
  const note = (kind, html) => `<div class="note ${kind ? `note--${kind}` : ""}">${html}</div>`;
  const bullets = (items, ordered) =>
    `<${ordered ? "ol" : "ul"} class="guide-list ${ordered ? "list-decimal" : "list-disc"}"${ordered ? ' style="font-size:13px"' : ""}>${items
      .map((t) => `<li>${esc(t)}</li>`)
      .join("")}</${ordered ? "ol" : "ul"}>`;
  const link = (url, label) =>
    `<button type="button" class="btn-ghost btn-sm" data-open-external="${esc(url)}">${esc(label)}</button>`;
  /** Botão de ação: `off` diz se a etapa permite usá-lo; busy soma-se em syncButtons. */
  const btn = (id, label, off, primary = true) =>
    `<button type="button" class="${primary ? "btn-primary" : "btn-ghost"}" id="${id}" data-act="${id}"${
      off ? ' data-off="1" disabled' : ""
    }>${esc(label)}</button>`;

  /* ------------------------------------------------------------ estado */

  function methods() {
    if (!rec || rec.already_cfw) return [];
    return [rec.primary, ...list(rec.alternatives)].filter((m) => m && m.id);
  }

  const chosen = () => methods().find((m) => m.id === method) || null;
  const needsLuma = () => !!(info && info.boot_firm === "safeb9s");
  /** O instalador no boot.firm manda sobre o método guardado: falta a fase do Luma3DS. */
  const isNtrboot = () => needsLuma() || method === "ntrboot";
  /** Método cujos passos valem agora na etapa 3. */
  const active = () => (isNtrboot() ? methods().find((m) => m.id === "ntrboot") || null : chosen());

  const finished = () => !!(info && info.stage === "done");
  /** Dá para fazer o teste do SELECT com este cartão? Só /luma não prova que o console está desbloqueado. */
  const canTest = () =>
    !!(info && info.has_luma_folder && !needsLuma() && info.stage !== "mset9_in_progress" && info.is_fat32 !== false);
  const confirmedLuma = () => selectOk && canTest();
  const wrongFormat = () => !!(info && info.is_fat32 === false && info.stage !== "mset9_in_progress");

  function currentStep() {
    const next = info && info.next_action;
    if (finished()) return 4;
    if (["prepare_finalize", "console_finalize", "copy_backups"].includes(next)) return 4;
    if (info && info.stage === "backups_ready") return 4;
    if (confirmedLuma() || (next === "boot_console" && canTest())) return 4;
    if (["console_install", "install_luma", "boot_console"].includes(next)) return 3;
    if (wrongFormat() && !next && info.stage !== "empty") return 2;
    const m = chosen();
    if (next === "guide" || !confirmed || !m || m.automated === false) return 1;
    return 2;
  }

  function headline() {
    const next = info && info.next_action;
    if (backup && backup.ok) return ["Backups guardados no computador", "Copie a pasta também para outro lugar, como um segundo disco ou a nuvem."];
    if (backup) return ["A cópia dos backups precisa de atenção", "Leia o aviso na etapa 4 e não apague nada do cartão."];
    if (finished()) return ["Desbloqueio concluído", "Confira se a cópia da NAND está guardada no computador. Ela já não está neste cartão."];
    if (wrongFormat() && currentStep() === 2) return ["O cartão não está em FAT32", "O 3DS não lê este formato. Copie o que quiser guardar e formate em FAT32."];
    if (next === "guide") return ["MSET9 em andamento neste cartão", "O app não mexe nesses arquivos. Continue pelo guia oficial até o fim."];
    if (next === "copy_backups") return ["Copie os backups para o computador", "Eles recuperam o console se algo der errado. Guarde antes de usar o cartão."];
    if (next === "console_finalize")
      return confirmedLuma()
        ? ["Rode o script no console", "Os arquivos da finalização estão no cartão. Siga os passos da etapa 4."]
        : ["Confirme o teste do SELECT", "Os arquivos da finalização estão no cartão. Os passos no console aparecem depois da confirmação na etapa 4."];
    if (confirmedLuma()) return ["Prepare a finalização", "Falta gravar o script que instala os apps e faz os backups."];
    if (canTest() && ["boot_console", "prepare_finalize"].includes(next))
      return ["Faça o teste do SELECT no console", "O cartão tem o Luma3DS, mas só o teste mostra se este console está desbloqueado."];
    if (next === "console_install")
      return isNtrboot()
        ? ["Instale o boot9strap pelo DSPico", "O cartão está pronto. Coloque-o no console e siga a etapa 3."]
        : ["Rode o desbloqueio no console", "O cartão está pronto. Coloque-o no console e siga a etapa 3."];
    if (next === "install_luma") return ["Troque o instalador pelo Luma3DS", "Só depois de instalar o boot9strap no console."];
    if (next === "boot_console")
      return ["Ligue o console segurando SELECT", "Use este cartão. Se o menu do Luma3DS abrir, aperte START para salvar e traga o cartão de volta ao computador."];
    if (rec && rec.already_cfw) return ["Este console já tem desbloqueio", "Não prepare o cartão. Leia o guia oficial antes de mudar qualquer coisa."];
    const m = chosen();
    if (m && m.automated === false) return ["Siga o guia oficial do MSET9", "Este método não é preparado pelo app."];
    if (m && confirmed && !drive()) return ["Conecte o cartão SD do console", "Escolha o cartão SD que vai no 3DS. O microSD do DSPico é outro cartão."];
    if (m && !confirmed) return ["Confira o método indicado", `${m.title || m.id}. Leia o que é preciso e continue para o cartão.`];
    if (m) return ["Prepare o cartão SD do console", `Método escolhido: ${m.title || m.id}.`];
    return ["Descubra o método do seu console", "Informe o modelo e a versão do sistema, ou marque que você tem um DSPico."];
  }

  function save() {
    try {
      localStorage.setItem(STORE_KEY, JSON.stringify({ ...form, method, confirmed }));
    } catch (_e) {
      /* só nesta sessão */
    }
  }

  function load() {
    try {
      const v = JSON.parse(localStorage.getItem(STORE_KEY) || "null");
      if (!v) return;
      form.model = v.model === "old" || v.model === "new" ? v.model : "";
      form.version = typeof v.version === "string" ? v.version.slice(0, 40) : "";
      form.dspico = v.dspico === true;
      method = typeof v.method === "string" ? v.method : "";
      confirmed = v.confirmed === true;
    } catch (_e) {
      /* recomeçar vazio */
    }
  }

  /* ------------------------------------------------------------ esqueleto */

  function shellHtml() {
    const model = (value, title, sub) => `
      <label class="choice">
        <input type="radio" name="n3ds-model" value="${value}"${form.model === value ? " checked" : ""}>
        <span><span class="choice-title">${title}</span><span class="choice-sub">${sub}</span></span>
      </label>`;
    const step = (n, body) => `
      <details class="fold panel" id="n3ds-step-${n}">
        <summary class="fold-head">
          <span class="fold-title">${n}. ${STEPS[n - 1]} <span class="badge" style="display:none" id="n3ds-badge-${n}"></span></span>
          <span class="fold-sub" id="n3ds-sub-${n}"></span>
        </summary>
        <div class="fold-body space-y-4">${body}<div id="n3ds-body-${n}" class="space-y-4"></div></div>
      </details>`;
    return `
      <section class="panel p-5 space-y-3">
        <div>
          <h2 class="section-label" id="n3ds-now-title"></h2>
          <p class="text-[13px] text-fg-soft mt-1" id="n3ds-now-text"></p>
        </div>
        <div class="note note--warn">
          <strong>Antes de começar:</strong> deixe a bateria carregada e não desligue o console durante a instalação.
          Se aparecer texto em vermelho na tela, pare e consulte o guia.
          Se o console já tem desbloqueio (CFW), leia o guia antes de seguir estes passos.
          <button type="button" class="text-accent-fg font-medium" data-open-external="${GUIDE_URL}">Abrir 3ds.hacks.guide</button>
        </div>
        <p class="vh" id="n3ds-live" role="status" aria-live="polite"></p>
      </section>
      ${step(
        1,
        `<form id="n3ds-form" class="space-y-4" novalidate>
          ${note(
            "",
            "<strong>Confira primeiro:</strong> desligue o console, segure <strong>SELECT</strong> e ligue. Se abrir uma tela de configuração do Luma3DS, ele já está desbloqueado."
          )}
          <fieldset style="border:0;padding:0;margin-inline:0">
            <legend class="text-[13px] font-semibold text-fg mb-2">Modelo</legend>
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
              ${model("old", "3DS, 3DS XL ou 2DS", "Modelos antigos, sem o segundo direcional (C)")}
              ${model("new", "New 3DS, New 3DS XL ou New 2DS XL", "Têm o direcional C e os botões ZL e ZR")}
            </div>
          </fieldset>
          <div>
            <label class="block text-[13px] font-semibold text-fg mb-1" for="n3ds-version">Versão do sistema</label>
            <input id="n3ds-version" class="field-select w-full max-w-xl" type="text" maxlength="40" autocomplete="off" spellcheck="false"
              placeholder="11.17.0-50U" aria-describedby="n3ds-version-hint" value="${esc(form.version)}">
            <p class="text-[12px] text-fg-mute mt-1" id="n3ds-version-hint">No console, abra Configurações do Console e copie o que aparece no canto da tela de cima, ex. <code>Ver. 11.17.0-50U</code>. A letra no fim é a região.</p>
          </div>
          <label class="choice">
            <input type="checkbox" id="n3ds-dspico"${form.dspico ? " checked" : ""}>
            <span><span class="choice-title">Tenho um DSPico</span><span class="choice-sub">Ele pode instalar o boot9strap por ntrboot, em qualquer versão do sistema. Modelo e versão ficam opcionais</span></span>
          </label>
          <button type="submit" class="btn-primary" id="n3ds-recommend">Ver o método indicado</button>
        </form>`
      )}
      ${step(2, "")}${step(3, "")}${step(4, "")}
      <details class="fold panel" id="n3ds-care">
        <summary class="fold-head">
          <span class="fold-title">Manutenção do console desbloqueado</span>
          <span class="fold-sub">Atualizar Luma3DS e GodMode9, copiar arquivos, capturas e a pasta Nintendo 3DS</span>
        </summary>
        <div class="fold-body space-y-5" id="n3ds-body-care"></div>
      </details>`;
  }

  /* ------------------------------------------------------------ etapas */

  function recHtml() {
    if (recLoading) return `<p class="text-[12px] text-fg-mute">Procurando o método…</p>`;
    if (recError) return note("warn", `<strong>Não deu para indicar um método.</strong> ${esc(recError)}`);
    if (!rec) return "";
    const v = rec.version || {};
    const notes = list(rec.notes).length ? note("", bullets(list(rec.notes))) : "";
    if (rec.already_cfw) {
      return `${note(
        "warn",
        "<strong>O texto da versão indica um console já desbloqueado.</strong> Repetir a instalação pode causar problemas. Leia o guia oficial."
      )}${notes}<div>${link(GUIDE_URL, "Abrir o guia oficial")}</div>`;
    }
    const all = methods();
    if (!all.length) return `${note("warn", "Nenhum método conhecido serve para esta combinação.")}${notes}<div>${link(GUIDE_URL, "Abrir o guia oficial")}</div>`;
    const m = chosen() || all[0];
    const options = all
      .map(
        (x) => `<label class="choice">
          <input type="radio" name="n3ds-method" id="n3ds-m-${esc(x.id)}" value="${esc(x.id)}"${x.id === m.id ? " checked" : ""}>
          <span><span class="choice-title">${esc(x.title || x.id)}${
          rec.primary && x.id === rec.primary.id ? ' <span class="badge badge--accent">Indicado</span>' : ""
        }</span><span class="choice-sub">${esc(x.summary)}</span></span>
        </label>`
      )
      .join("");
    const manual =
      m.automated === false
        ? note(
            "warn",
            `<strong>O app não prepara o MSET9.</strong> Ele muda dados de perfil dentro da pasta <code>Nintendo 3DS</code> com um script próprio, em várias idas e vindas entre o console e o computador. Siga o guia oficial do começo ao fim.`
          )
        : "";
    return `
      <fieldset style="border:0;padding:0;margin-inline:0">
        <legend class="text-[13px] font-semibold text-fg mb-2">Método${v.label ? ` para ${esc(v.label)}` : ""}</legend>
        <div class="grid grid-cols-1 ${all.length > 1 ? "sm:grid-cols-2" : ""} gap-2">${options}</div>
      </fieldset>
      ${manual}
      ${
        list(m.requirements).length
          ? `<div><h3 class="text-[13px] font-semibold text-fg mb-1">O que é preciso</h3>${bullets(list(m.requirements))}</div>`
          : ""
      }
      ${list(m.warnings).map((w) => note("warn", esc(w))).join("")}
      ${notes}
      <div class="flex flex-wrap gap-2">
        ${m.automated === false ? "" : btn("n3ds-to-card", "Continuar para o cartão", false)}
        ${m.guide_url ? link(m.guide_url, "Abrir o guia oficial deste método") : ""}
      </div>`;
  }

  function resultHtml(step) {
    if (!result || result.step !== step) return "";
    const lead = result.ok ? "Concluído." : result.uncertain ? "Falta confirmar no cartucho." : "Não foi feito.";
    return note(result.ok ? "ok" : "warn", `<strong>${lead}</strong> ${esc(result.text)}`);
  }

  function issuesHtml() {
    return list(info && info.issues)
      .map((i) => note(i.level === "info" ? "" : "warn", `${i.level === "error" ? "<strong>Erro:</strong> " : ""}${esc(i.text)}`))
      .join("");
  }

  function cardStatusHtml() {
    if (!drive()) return "";
    if (infoError) {
      return `${note("warn", `<strong>Não foi possível ler o cartão.</strong> ${esc(infoError)}`)}<div>${btn("n3ds-reload", "Tentar de novo", false, false)}</div>`;
    }
    if (!info) return `<p class="text-[12px] text-fg-mute">Lendo o cartão…</p>`;
    const row = (ok, label, value) => _r1sStateRow(ok, `${label}${value ? `: <strong>${esc(value)}</strong>` : ""}`);
    const b = info.backups;
    return `
      <ul class="space-y-1.5">
        ${row(info.is_fat32, "Formato", info.is_fat32 ? "FAT32" : `${info.fs_type || "desconhecido"} (o 3DS só lê FAT32)`)}
        ${row(info.has_nintendo_3ds, "Pasta <code>Nintendo 3DS</code>", info.has_nintendo_3ds ? "" : "ausente")}
        ${row(info.boot9strap === "ok", "boot9strap", BOOT9STRAP[info.boot9strap] || "ausente")}
        ${row(info.boot_firm === "luma" || info.boot_firm === "safeb9s", "<code>boot.firm</code>", BOOT_FIRM[info.boot_firm] || "ausente")}
        ${row(info.has_luma_folder, "Pasta <code>/luma/</code>", info.luma_version || (info.has_luma_folder ? "" : "criada pelo console na primeira vez"))}
        ${b && b.count ? row(true, "Backups em <code>/gm9/backups/</code>", `${b.count} · ${size(b.total_bytes)}`) : ""}
      </ul>
      ${issuesHtml()}
      ${
        info.is_fat32 === false
          ? `<div><button type="button" class="btn-ghost btn-sm" data-act="n3ds-format">Formatar em Manutenção</button></div>`
          : ""
      }`;
  }

  function prepareHtml() {
    const m = chosen();
    const d = drive();
    const head = `<div class="flex items-center gap-2 flex-wrap">
        <span class="path-badge path-badge--dsi">SD do console 3DS</span>
        <span class="text-[12px] text-fg-soft">${
          d ? `Cartão escolhido: <strong>${esc(selectedDrive.name || d)}</strong> (${esc(d)})` : "Nenhum cartão escolhido"
        }${info && known(info.free_bytes) ? ` · ${gb(info.free_bytes)} livres` : ""}</span>
      </div>
      <p class="text-[13px] text-fg-soft">Use o cartão SD que fica no 3DS. Não use o microSD do DSPico: são cartões diferentes.</p>`;
    if (!d) return head + note("warn", "Conecte o cartão SD do console ao computador e escolha-o na barra de cima.") + `<div>${btn("n3ds-prepare", "Preparar o cartão", true)}</div>`;
    const dspicoCard = selectedDrive.dspico_likely
      ? note("warn", "<strong>Este parece ser o microSD do DSPico.</strong> Troque pelo cartão SD do 3DS na barra de cima.")
      : "";
    let action;
    if (ask) {
      action = `<div class="note note--warn space-y-3" role="group" data-cancel="n3ds-ask-no" aria-labelledby="n3ds-ask-text">
          <p id="n3ds-ask-text" tabindex="-1"><strong>Confirme antes de gravar.</strong> ${esc(ask.text)}</p>
          <div class="flex flex-wrap gap-2">${btn("n3ds-ask-yes", ask.replace ? "Substituir e preparar" : "É o SD do 3DS, preparar", false)}${btn("n3ds-ask-no", "Cancelar", false, false)}</div>
        </div>`;
    } else if (m && m.automated === false) {
      action = note("", "O método escolhido não usa esta etapa. Siga o guia oficial ou escolha outro método na etapa 1.");
    } else {
      action = `${m ? "" : note("", "Escolha o método na etapa 1 para liberar o preparo.")}
        <div class="flex flex-wrap gap-2">
          ${btn("n3ds-prepare", m ? `Preparar para ${m.title || m.id}` : "Preparar o cartão", !m || !info || info.is_fat32 === false)}
          ${btn("n3ds-reload", "Ler o cartão de novo", false, false)}
        </div>`;
    }
    return head + dspicoCard + cardStatusHtml() + resultHtml(2) + action;
  }

  function firmwareHtml() {
    const c = fw.check;
    const vols = list(fw.vols);
    const checked = !c
      ? ""
      : c.known
      ? note("ok", `<strong>Arquivo reconhecido:</strong> ${esc(c.label)} · ${size(c.size)}<br><span class="font-mono text-[11px]">SHA-256 ${esc(String(c.sha256 || "").slice(0, 16))}…</span>`)
      : note(
          "warn",
          `<strong>O app não vai gravar este arquivo.</strong> ${esc(c.message || "Ele não está na lista de builds conferidos. Use Baixar firmware para pegar o build conferido.")}<br><span class="font-mono text-[11px]">SHA-256 ${esc(String(c.sha256 || "").slice(0, 16))}…</span>`
        );
    return `<section class="space-y-3">
        <h3 class="section-label">Firmware híbrido no DSPico</h3>
        <p class="text-[13px] text-fg-soft">O ntrboot só funciona com um firmware híbrido gravado no cartucho. Se o seu DSPico já tem um, pule para os passos no console.</p>
        ${note(
          "warn",
          "<strong>Build não oficial.</strong> Este firmware é da comunidade, sem licença nem código-fonte publicados, e não vem do LNH team. O app só grava um arquivo se o SHA-256 estiver na lista de builds conferidos."
        )}
        ${
          fw.ask
            ? `<div class="note note--warn space-y-3" role="group" data-cancel="n3ds-uf2-cancel" aria-labelledby="n3ds-fw-ask">
          <p id="n3ds-fw-ask" tabindex="-1"><strong>Baixar um firmware não oficial?</strong> O arquivo vem do GitHub do projeto dspico-hybrid-fw e fica no computador. Nada é gravado no cartucho agora.</p>
          <div class="flex flex-wrap gap-2">${btn("n3ds-uf2-accept", "Entendi, baixar", false)}${btn("n3ds-uf2-cancel", "Cancelar", false, false)}</div>
        </div>`
            : `<div class="flex flex-wrap gap-2">
          ${btn("n3ds-uf2-download", fw.check && fw.check.known ? "Baixar de novo" : "Baixar firmware", false, !(fw.check && fw.check.known))}
          ${btn("n3ds-uf2-pick", "Escolher arquivo", false, false)}
          ${link(UF2_URL, "Página do projeto")}
        </div>`
        }
        ${fw.path ? `<p class="text-[12px] text-fg-mute">Arquivo: <code>${esc(fw.path)}</code></p>` : ""}
        ${checked}
        ${fw.error ? note("warn", esc(fw.error)) : ""}
        <div class="flex flex-col sm:flex-row gap-2 items-stretch sm:items-end">
          <label class="flex-1 text-[12px]" for="n3ds-rp2"><span class="text-fg-mute">Volume RPI-RP2 (DSPico em BOOTSEL)</span>
            <select id="n3ds-rp2" class="field-select w-full mt-1">${
              vols.length
                ? vols.map((v) => `<option value="${esc(v.mount_path)}">${esc(v.name)} (${esc(v.mount_path)})</option>`).join("")
                : `<option value="">${fw.vols ? "Nenhum volume RPI-RP2 encontrado" : "Procure o volume com o DSPico conectado"}</option>`
            }</select>
          </label>
          ${btn("n3ds-rp2-find", "Procurar RPI-RP2", false, false)}
        </div>
        <div class="flex flex-wrap gap-2">
          ${btn("n3ds-flash", "Gravar firmware no DSPico", !(c && c.known && vols.length))}
          ${btn("n3ds-official-fw", "Voltar ao firmware oficial do DSPico", false, false)}
        </div>
        <p class="text-[12px] text-fg-mute">Para entrar em BOOTSEL, segure o botão BOOTSEL do DSPico e conecte o cabo USB. O mesmo caminho recupera o cartucho se a gravação falhar: conecte de novo com BOOTSEL e grave outra vez.</p>
      </section>`;
  }

  function lumaHtml() {
    const ready = needsLuma();
    const done = !!(info && info.boot_firm === "luma" && info.boot9strap);
    return `<section class="space-y-3">
        <h3 class="section-label">Depois de instalar: Luma3DS no cartão</h3>
        <p class="text-[13px] text-fg-soft">Com o boot9strap instalado, o console volta sempre à tela do instalador até este passo. Traga o SD do console ao computador e troque o instalador pelo Luma3DS.</p>
        ${
          done
            ? note("ok", "O Luma3DS já está neste cartão.")
            : `<label class="choice"><input type="checkbox" id="n3ds-b9s-done"${ready ? "" : " disabled"}${ready && b9sOk ? " checked" : ""}>
                <span><span class="choice-title">O boot9strap foi instalado no console</span><span class="choice-sub">A tela mostrou o fim da instalação, sem texto em vermelho</span></span></label>
              ${ready ? "" : `<p class="text-[12px] text-fg-mute">Disponível quando o cartão escolhido tiver o instalador gravado na etapa 2.</p>`}
              <div>${btn("n3ds-luma", "Trocar pelo Luma3DS", !(ready && b9sOk))}</div>`
        }
      </section>`;
  }

  function consoleHtml() {
    const m = active();
    const ntr = isNtrboot();
    const steps = m ? list(m.console_steps) : [];
    const missing = ntr
      ? "O cartão tem o instalador usado pelo ntrboot. Marque «Tenho um DSPico» na etapa 1 para ver os passos."
      : "Escolha o método na etapa 1 para ver os passos.";
    const boot = info && info.next_action === "boot_console" && !canTest();
    const test = info && info.next_action === "console_install" && canTest();
    return `
      ${m && m.automated === false ? note("", "Siga os passos do guia oficial para este método.") : ""}
      ${ntr ? firmwareHtml() : ""}
      <section class="space-y-3">
        <h3 class="section-label">${m ? `Passos no console: ${esc(m.title || m.id)}` : "Passos no console"}</h3>
        ${steps.length ? bullets(steps, true) : note("", missing)}
      </section>
      ${ntr ? lumaHtml() : ""}
      ${boot ? note("", "O Luma3DS está no cartão. Coloque-o no console e ligue segurando <strong>SELECT</strong>. Se o menu do Luma3DS abrir, aperte START para salvar, desligue e traga o cartão de volta para a etapa 4.") : ""}
      ${test ? note("", "Terminou a instalação? Faça o teste do SELECT, no começo da etapa 4. A pasta <code>/luma/</code> no cartão não confirma que este console está desbloqueado.") : ""}
      ${resultHtml(3)}
      <div>${btn("n3ds-recheck", "Já fiz no console: ler o cartão", !drive(), false)}</div>`;
  }

  const FINAL_STEPS = [
    "Coloque o cartão de volta no console e ligue. Atualize o sistema em Configurações do Console, Outras configurações, Atualização do sistema. Com o desbloqueio instalado, isso é seguro.",
    "Abra o menu Rosalina com L + direcional para baixo + SELECT. Em «Miscellaneous options», rode «Dump DSP firmware» e depois «Nullify user time offset», com B para voltar.",
    "Desligue. Segure X e ligue: o assistente de finalização abre e entra no GodMode9 em alguns segundos. Se abrir o Menu HOME, prepare a finalização de novo.",
    "Se o GodMode9 perguntar, escolha English, aceite o backup dos arquivos essenciais com A e acerte a data e a hora.",
    "Quando aparecer [root], aperte HOME, entre em «Scripts...» (não em «Lua scripts») e escolha «finalize». Responda às perguntas na tela.",
    "Se surgir «Information #05: No title database», aperte A e faça a combinação mostrada na tela de baixo.",
    "Espere «Setup complete!» e aperte A para desligar. Sem essa mensagem o script não terminou: segure START ao ligar para voltar ao GodMode9 e rode-o outra vez.",
    "Traga o cartão ao computador para copiar os backups.",
  ];

  function selectTestHtml() {
    const can = canTest();
    const why = needsLuma()
      ? "Disponível depois de trocar o instalador pelo Luma3DS na etapa 3."
      : "Disponível depois que o console ligar uma vez com o Luma3DS e criar a pasta <code>/luma/</code> no cartão.";
    return `<section class="space-y-3">
        <h3 class="section-label">Teste do SELECT</h3>
        <p class="text-[13px] text-fg-soft">Com este cartão no console, segure <strong>SELECT</strong> e ligue. O menu de configuração do Luma3DS precisa abrir; aperte START para salvar. Se o Menu HOME abrir direto, o console ainda não está desbloqueado: não atualize o sistema e volte à etapa 1.</p>
        <label class="choice"><input type="checkbox" id="n3ds-select-ok"${can ? "" : " disabled"}${confirmedLuma() ? " checked" : ""}>
          <span><span class="choice-title">Liguei o console segurando SELECT e o menu do Luma3DS abriu</span><span class="choice-sub">Marque só depois de ver o menu neste console, com este cartão</span></span></label>
        ${can ? "" : `<p class="text-[12px] text-fg-mute">${why}</p>`}
      </section>`;
  }

  function backupHtml() {
    if (!backup) return "";
    const more = backup.warnings.map((w) => note("warn", esc(w))).join("");
    const lead = backup.ok ? "Backups copiados" : "Cópia com problemas";
    const tail = !backup.ok
      ? "Não apague nada do cartão."
      : `Faça outra cópia em um segundo lugar.${
          backup.verified
            ? " Só então, se precisar de espaço, apague do cartão os arquivos SysNAND; o <code>essential.exefs</code> pode ficar."
            : ""
        }`;
    return (
      note(
        backup.ok ? "ok" : "warn",
        `<strong>${lead}${backup.dest ? ` para ${esc(backup.dest)}` : ""}.</strong> ${esc(backup.text)} ${tail}`
      ) + more
    );
  }

  const CARE_STATE = {
    current: "em dia",
    update: "há versão nova",
    corrupt: "arquivo corrompido",
    missing: "ausente",
    unknown: "versão não identificada",
  };

  function careRow(label, comp) {
    const c = comp || {};
    const state = `${CARE_STATE[c.state] || CARE_STATE.unknown}${c.state === "update" && c.latest_known ? `: ${c.latest_known}` : ""}`;
    return _r1sStateRow(c.state === "current", `${label}: <strong>${esc(c.installed ? `${c.installed} (${state})` : state)}</strong>`);
  }

  function careHtml() {
    const intro = `<p class="text-[13px] text-fg-soft">Para um 3DS que já tem o Luma3DS. Use o cartão SD do console. Estas funções ainda não foram testadas em um console real.</p>`;
    if (!drive()) return intro + note("", "Conecte o cartão SD do console e escolha-o na barra de cima.");
    const again = `<div>${btn("n3ds-care-reload", "Ler de novo", false, false)}</div>`;
    if (care.error) return `${intro}${note("warn", `<strong>Não foi possível ler o cartão.</strong> ${esc(care.error)}`)}${again}`;
    const c = care.info;
    if (!c) return `${intro}<p class="text-[12px] text-fg-mute">Lendo o cartão…</p>`;
    const mset9 = !!(info && info.stage === "mset9_in_progress");
    const off = !info || info.is_fat32 === false || mset9;
    const locked = off || !info.has_luma_folder || needsLuma();
    const shots = Math.max(0, Math.trunc(Number(c.screenshots && c.screenshots.count)) || 0);
    const luma = c.luma || {};
    const godmode9 = c.godmode9 || {};
    const folder = c.nintendo_3ds || {};
    const update = (id, name, s) => btn(id, s.state === "current" ? `Gravar o ${name} de novo` : s.state === "missing" ? `Instalar o ${name}` : `Atualizar o ${name}`, locked, s.state !== "current");
    return `${intro}
      ${resultHtml("care")}
      ${list(c.issues).map((i) => note(i.level === "info" ? "" : "warn", esc(i.text))).join("")}
      <section class="space-y-3">
        <h3 class="section-label">Luma3DS e GodMode9</h3>
        <ul class="space-y-1.5">${careRow("Luma3DS", luma)}${careRow("GodMode9", godmode9)}</ul>
        <p class="text-[12px] text-fg-mute">Sua configuração do Luma3DS, os outros payloads e os backups do GodMode9 ficam como estão.</p>
        <div class="flex flex-wrap gap-2">${update("n3ds-care-luma", "Luma3DS", luma)}${update("n3ds-care-godmode9", "GodMode9", godmode9)}</div>
      </section>
      <section class="space-y-3">
        <h3 class="section-label">Seus arquivos .cia e .3dsx</h3>
        <p class="text-[13px] text-fg-soft">O app só copia arquivos que você já tem. Os <code>.cia</code> vão para <code>/cias</code> e são instalados no console pelo FBI. Os <code>.3dsx</code> vão para <code>/3ds</code> e abrem no Homebrew Launcher.</p>
        ${
          care.ask
            ? `<div class="note note--warn space-y-3" role="group" data-cancel="n3ds-care-import-no" aria-labelledby="n3ds-care-ask">
          <p id="n3ds-care-ask" tabindex="-1"><strong>Substituir no cartão?</strong> ${esc(care.ask.text)}</p>
          ${bullets(care.ask.names)}
          <div class="flex flex-wrap gap-2">${btn("n3ds-care-import-yes", "Substituir", off)}${btn("n3ds-care-import-no", "Cancelar", false, false)}</div>
        </div>`
            : `<div>${btn("n3ds-care-import", "Escolher arquivos", off, false)}</div>`
        }
      </section>
      <section class="space-y-3">
        <h3 class="section-label">TWiLight Menu++</h3>
        <p class="text-[13px] text-fg-soft">Copia o pacote para 3DS e mantém suas configurações e saves. Depois, instale <code>TWiLight Menu.cia</code>, na raiz do cartão, pelo FBI.</p>
        <div class="flex flex-wrap gap-2">${btn("n3ds-care-twilight", "Copiar o TWiLight Menu++", locked, false)}${btn("n3ds-care-games", "Adicionar jogos em /roms/", locked, false)}</div>
      </section>
      <section class="space-y-3">
        <h3 class="section-label">Copiar para o computador</h3>
        <p class="text-[13px] text-fg-soft">${
          folder.exists
            ? `A pasta <code>Nintendo 3DS</code>${folder.total_bytes == null ? "" : ` ocupa ${size(folder.total_bytes)}. Ela`} guarda os jogos e aplicativos instalados e só funciona neste console.`
            : "O cartão não tem a pasta <code>Nintendo 3DS</code>."
        } ${shots ? `Há ${shots === 1 ? "1 captura" : `${shots} capturas`} do Luma3DS (${size(c.screenshots.total_bytes)}).` : "Não há capturas do Luma3DS."} Nada é apagado do cartão.</p>
        <div class="flex flex-wrap gap-2">${btn("n3ds-care-folder", "Copiar a pasta Nintendo 3DS", !folder.exists, false)}${btn("n3ds-care-shots", "Exportar capturas em PNG", !shots, false)}</div>
      </section>
      ${again}`;
  }

  function finalHtml() {
    const b = info && info.backups;
    const canPrepare = confirmedLuma();
    const ready = !!(info && (info.finalize === "ready" || info.stage === "finalize_ready"));
    const hasBackups = !!(b && b.count);
    return `
      ${selectTestHtml()}
      <section class="space-y-3">
        <h3 class="section-label">Arquivos da finalização</h3>
        <p class="text-[13px] text-fg-soft">Copia para o cartão do console o script do guia oficial, que instala os apps básicos e faz o backup da memória interna. Precisa de 1,5 GB livres.</p>
        ${ready ? note("ok", "Os arquivos da finalização já estão neste cartão.") : ""}
        ${canPrepare ? "" : `<p class="text-[12px] text-fg-mute">Disponível depois da confirmação do teste do SELECT.</p>`}
        <div>${btn("n3ds-finalize", ready ? "Gravar de novo" : "Preparar a finalização", !canPrepare, !ready)}</div>
      </section>
      <section class="space-y-3">
        <h3 class="section-label">Passos no console</h3>
        ${canPrepare ? bullets(FINAL_STEPS, true) : note("", "Os passos aparecem depois da confirmação do teste do SELECT. Até lá, não atualize o sistema do console.")}
      </section>
      <section class="space-y-3">
        <h3 class="section-label">Backups do console</h3>
        <p class="text-[13px] text-fg-soft">A pasta <code>/gm9/backups/</code> é única deste console e serve para recuperá-lo. Guarde-a em mais de um lugar, por exemplo no computador e na nuvem.</p>
        ${hasBackups && b.has_essential === false ? note("warn", "O arquivo <code>essential.exefs</code> não está na pasta. Rode o script até o fim antes de confiar nestes backups.") : ""}
        ${backupHtml()}
        ${hasBackups ? "" : `<p class="text-[12px] text-fg-mute">Disponível quando o script tiver criado os backups no cartão.</p>`}
        <div>${btn("n3ds-backup", "Copiar backups para o computador", !hasBackups)}</div>
      </section>
      ${resultHtml(4)}`;
  }

  /* ------------------------------------------------------------ render */

  /** Troca o conteúdo sem perder o foco do teclado nem o que já foi marcado. */
  function setBody(n, html) {
    const el = $(`n3ds-body-${n}`);
    if (!el || el._html === html) return;
    const active = document.activeElement;
    const focusId = active && el.contains(active) ? active.id : "";
    const rp2 = $("n3ds-rp2");
    const vol = rp2 && rp2.value;
    el._html = html;
    el.innerHTML = html;
    if (vol && $("n3ds-rp2") && list(fw.vols).some((v) => v.mount_path === vol)) $("n3ds-rp2").value = vol;
    const back = focusId && $(focusId);
    focusOn(back, { preventScroll: true });
  }

  function render() {
    if (!$("n3ds-now-title")) return;
    const cur = currentStep();
    // Antes da primeira leitura do cartão ainda não se sabe a etapa.
    const settled = !drive() || !!info || !!infoError;
    const [title, text] = settled ? headline() : ["", ""];
    const t = settled ? `Etapa ${cur} de 4 · ${title}` : "Lendo o cartão…";
    if ($("n3ds-now-title").textContent !== t) $("n3ds-now-title").textContent = t;
    if ($("n3ds-now-text").textContent !== text) $("n3ds-now-text").textContent = text;
    const m = chosen();
    const subs = [
      m ? `${m.title || m.id}${rec && rec.version && rec.version.label ? ` · ${rec.version.label}` : ""}` : "Modelo, versão do sistema e método",
      info ? info.stage_label || "Cartão lido" : "Arquivos no SD do console, conferidos por SHA-256",
      isNtrboot() ? "Firmware do DSPico, instalação do boot9strap e Luma3DS" : "O que fazer com o 3DS na mão",
      "Script do guia oficial, apps básicos e cópia dos backups",
    ];
    for (let n = 1; n <= 4 && settled; n++) {
      const d = $(`n3ds-step-${n}`);
      const badge = $(`n3ds-badge-${n}`);
      const done = n < cur || (n === 4 && (!!(backup && backup.ok) || finished()));
      badge.classList.toggle("badge--accent", !done);
      badge.style.display = done || n === cur ? "" : "none";
      badge.textContent = done ? "Feito" : "Etapa atual";
      // Chegar à etapa 4 pelo que há no cartão não prova que o console passou pela 3.
      if (n === 3 && done && canTest() && !selectOk && !finished()) badge.textContent = "Falta confirmar";
      const head = d.querySelector("summary"); // é ele que recebe o foco e o leitor de tela lê
      if (n === cur) head.setAttribute("aria-current", "step");
      else head.removeAttribute("aria-current");
      $(`n3ds-sub-${n}`).textContent = subs[n - 1];
      // Só abre e fecha quando a etapa muda; depois disso, quem manda é o usuário.
      if (openStep !== cur) d.open = n === cur;
    }
    if (settled) openStep = cur;
    setBody(1, recHtml());
    setBody(2, prepareHtml());
    setBody(3, (cur === 3 ? issuesHtml() : "") + consoleHtml());
    setBody(4, (cur === 4 ? issuesHtml() : "") + finalHtml());
    setBody("care", careHtml());
    syncButtons();
  }

  /** setBusy(false) do app religa todos os botões: aqui volta a regra de cada etapa. */
  function syncButtons() {
    const root = $("n3ds-root");
    if (!root) return;
    root.querySelectorAll("[data-act]").forEach((b) => {
      b.disabled = busy || b.dataset.off === "1";
    });
    // A tela só é montada na primeira visita; setBusy chama isto antes disso.
    const recommend = $("n3ds-recommend");
    if (recommend) recommend.disabled = busy;
  }

  function announce(text) {
    if ($("n3ds-live")) $("n3ds-live").textContent = text;
  }

  const cardRead = () => `Cartão lido: ${(info && info.stage_label) || "sem etapa identificada"}.`;

  function goStep(n) {
    const d = $(`n3ds-step-${n}`);
    if (!d) return;
    d.open = true;
    focusOn(d.querySelector("summary"), { preventScroll: true });
    d.scrollIntoView({ block: "start" });
  }

  /* ------------------------------------------------------------ leitura */

  /** O ntrboot não depende do modelo nem da versão. */
  const formReady = () => form.dspico || !!(form.model && form.version);

  async function recommend() {
    const gen = ++recGen;
    rec = null;
    recError = "";
    ask = null;
    if (!formReady()) {
      recLoading = false;
      render();
      return;
    }
    recLoading = true;
    render();
    let res = null;
    try {
      const api = getApi() || (await waitForApi());
      res = await api.get_n3ds_recommendation(form.model, form.version, form.dspico);
    } catch (e) {
      res = { success: false, error: (e && e.message) || String(e) };
    }
    if (gen !== recGen) return;
    recLoading = false;
    if (res && res.success) {
      rec = res;
      if (!chosen()) method = (rec.primary && rec.primary.id) || (methods()[0] || {}).id || "";
      announce(rec.already_cfw ? "Este console já tem desbloqueio." : chosen() ? `Método indicado: ${chosen().title}.` : "Nenhum método encontrado.");
    } else {
      recError = (res && res.error) || "Resposta vazia do app.";
      announce(recError);
    }
    save();
    render();
  }

  /** `keep`: releitura logo após a própria finalização, com o cartão ainda no leitor. */
  async function inspect(force, keep) {
    const m = drive();
    const gen = ++infoGen;
    if (!m) return;
    if (force) {
      stale = false;
      infoError = "";
      if (!keep) b9sOk = selectOk = false;
    }
    render();
    let res = null;
    try {
      res = await R1K.cache.getN3ds(m, force);
    } catch (e) {
      res = { success: false, error: (e && e.message) || String(e) };
    }
    // Resposta de um cartão que já não é o escolhido: ignorar.
    if (gen !== infoGen || drive() !== m) return;
    if (res && res.success) {
      // Leitura nova (não a do cache): o cartão pode ter ido ao console nesse meio-tempo.
      const fresh = res !== info;
      if (fresh && !keep) b9sOk = selectOk = false;
      info = res;
      infoError = "";
      // O resultado de uma gravação não pode ser trocado pelo aviso da releitura.
      if (fresh && !result && !backup) announce(cardRead());
    } else {
      info = null;
      infoError = (res && res.error) || "O app não respondeu.";
      if (!result && !backup) announce(infoError);
    }
    render();
  }

  function refresh(m) {
    const root = $("n3ds-root");
    if (!root) return;
    if (!root.firstElementChild) {
      load();
      root.innerHTML = shellHtml();
      bind(root);
      mount = m || null;
      if (formReady()) recommend();
    }
    if ((m || null) !== mount) {
      mount = m || null;
      info = null;
      infoError = "";
      clearCardState();
      infoGen++;
    }
    render();
    if (mount && !busy) inspect(stale).then(() => loadCare(false));
  }

  /** Mede a pasta Nintendo 3DS inteira: só com a seção aberta, uma vez por cartão. */
  async function loadCare(force) {
    const m = drive();
    const d = $("n3ds-care");
    // Sem a primeira leitura do cartão, refresh() volta aqui quando ela terminar.
    if (!m || busy || !d || !d.open || (!info && !infoError) || (!force && (care.info || care.error))) return;
    const gen = ++careGen;
    care = { ...care, info: null, error: "" };
    render();
    let res = null;
    try {
      const api = getApi() || (await waitForApi());
      res = await api.get_n3ds_maintenance(m);
    } catch (e) {
      res = { success: false, error: (e && e.message) || String(e) };
    }
    if (gen !== careGen || drive() !== m) return;
    if (res && res.success) care.info = res;
    else care.error = (res && res.error) || "O app não respondeu.";
    render();
  }

  async function careOp(id, call) {
    const target = drive();
    if (!target || busy) return;
    const res = await write(id, "care", target, (api) => call(api, target));
    if (!res) return dropped();
    if (res.needs_confirm) {
      care.ask = { ...care.ask, text: res.error || "Já existem arquivos com esses nomes.", names: list(res.conflicts) };
      render();
      if ($("n3ds-care-ask")) $("n3ds-care-ask").focus();
      return;
    }
    care.ask = null;
    await inspect(true, true);
    await loadCare(true);
    const b = $(id) || $("n3ds-care-import");
    if (b && !b.disabled) b.focus({ preventScroll: true });
    fetchDrives({ quiet: true, keepN3ds: true });
  }

  /** Um seletor de arquivos por vez: o segundo clique vale como cancelamento. */
  async function pickOnce(call) {
    if (picking) return { cancelled: true };
    picking = true;
    try {
      const api = getApi() || (await waitForApi());
      return await call(api);
    } finally {
      picking = false;
    }
  }

  async function pickImport() {
    const target = drive();
    if (!target) return;
    try {
      const picked = await pickOnce((api) => api.pick_n3ds_files());
      if (picked && picked.cancelled) return;
      if (!picked || !picked.success) throw new Error((picked && picked.error) || "Arquivos não escolhidos.");
      if (drive() !== target) throw new Error("O cartão mudou enquanto você escolhia os arquivos. Escolha de novo.");
      if (busy) throw new Error("Há outra operação em andamento. Escolha de novo quando ela terminar.");
      care.ask = null;
      const paths = list(picked.paths);
      await careOp("n3ds-care-import", async (a, m) => {
        const res = await a.import_n3ds_files(m, paths, false);
        if (res && res.needs_confirm) care.ask = { paths };
        return res;
      });
    } catch (e) {
      result = { step: "care", ok: false, text: (e && e.message) || String(e) };
      announce(result.text);
      render();
    }
  }

  function clearCardState() {
    ask = null;
    result = null;
    backup = null;
    b9sOk = selectOk = false;
    care = { info: null, error: "", ask: null };
    careGen++;
  }

  /** Lista de unidades relida: no mesmo caminho pode estar outro cartão. */
  function onDrivesUpdated() {
    clearCardState();
    stale = true;
    if (drive()) R1K.cache.invalidate(drive());
  }

  /* ------------------------------------------------------------ gravação */

  /** Escrita com estado ocupado; devolve null se o cartão mudou no meio. */
  async function write(id, step, target, call) {
    if (busy) return null;
    const b = $(id);
    let res = null;
    result = null;
    announce("Operação em andamento.");
    setBusy(true, b);
    try {
      const api = getApi() || (await waitForApi());
      res = await call(api);
    } catch (e) {
      res = { success: false, error: (e && e.message) || String(e) };
    } finally {
      setBusy(false);
    }
    res = res || { success: false, error: "Resposta vazia do app." };
    if (res.success) appendLog(res.message || "Operação concluída.", "success");
    else if (res.uncertain) appendLog(res.error || "Enviado, mas sem confirmação.", "warn");
    else if (!res.needs_confirm) appendLog(`Erro: ${res.error || "falha na operação"}`, "error");
    if (target) R1K.cache.invalidate(target);
    if (target && drive() !== target) return null;
    if (!res.needs_confirm) {
      result = { step, ok: !!res.success, uncertain: res.uncertain === true, text: res.success ? res.message || "" : res.error || "Falha na operação." };
      announce(result.text);
    }
    return res;
  }

  /** Relê o cartão e leva o foco para a etapa que passou a ser a atual. */
  async function afterWrite(id, keep) {
    const before = openStep;
    if (drive()) await inspect(true, keep);
    else render();
    loadCare(true);
    if (openStep === before && $(id) && !$(id).disabled) $(id).focus({ preventScroll: true });
    else goStep(openStep);
    fetchDrives({ quiet: true, keepN3ds: true }); // só espaço livre: não apaga o resultado
  }

  async function prepare(replace) {
    const m = chosen();
    const target = drive();
    if (!m || m.automated === false || !target || busy) return;
    if (!ask && selectedDrive.dspico_likely) {
      showAsk("Este cartão tem arquivos do DSPico. O desbloqueio usa o cartão SD do console 3DS, que é outro.", false);
      return;
    }
    const id = ask ? "n3ds-ask-yes" : "n3ds-prepare";
    const res = await write(id, 2, target, (api) => api.prepare_n3ds_sd(target, m.id, form.model, form.version, replace === true));
    if (!res) return dropped();
    if (res.needs_confirm) {
      showAsk(res.error || "O cartão já tem arquivos de desbloqueio. Substituir?", true);
      return;
    }
    ask = null;
    await afterWrite("n3ds-prepare");
  }

  /** A gravação terminou com outro cartão já escolhido: mostrar o cartão atual. */
  function dropped() {
    render();
    if (!busy) inspect(true);
  }

  function showAsk(text, replace) {
    ask = { text, replace };
    render();
    if ($("n3ds-ask-text")) $("n3ds-ask-text").focus();
  }

  async function cardOp(id, step, call) {
    const target = drive();
    if (!target) return null;
    const res = await write(id, step, target, (api) => call(api, target));
    if (!res) {
      dropped();
      return null;
    }
    if (res.needs_confirm) {
      selectOk = false;
      result = { step, ok: false, text: res.error || "Confirme o teste do SELECT antes de gravar." };
      announce(result.text);
      render();
      if ($("n3ds-select-ok")) $("n3ds-select-ok").focus();
      return res;
    }
    if (id === "n3ds-backup") {
      // Também há cópia no computador quando a SysNAND não pôde ser conferida.
      backup =
        res.success || res.dest
          ? {
              ok: !!res.success,
              dest: res.dest || "",
              text: (res.success ? res.message : res.error) || "",
              verified: res.sysnand_verified === true,
              warnings: list(res.warnings),
            }
          : null;
      if (backup) result = null;
    }
    await afterWrite(id, id === "n3ds-finalize" && !!res.success);
    return res;
  }

  async function pickUf2() {
    try {
      const picked = await pickOnce((api) => api.pick_n3ds_uf2_file());
      if (!picked || picked.cancelled) return;
      if (!picked.success || !picked.path) throw new Error(picked.error || "Arquivo não escolhido.");
      await checkUf2(getApi() || (await waitForApi()), picked.path);
    } catch (e) {
      fw.error = (e && e.message) || String(e);
      announce(fw.error);
    }
    render();
  }

  /** Mesma conferência para o arquivo baixado e para o escolhido pelo usuário. */
  async function checkUf2(api, path) {
    const gen = ++uf2Gen;
    fw = { ...fw, path, check: null, error: "", ask: false };
    render();
    let res = null;
    try {
      res = await api.check_n3ds_uf2(path);
    } catch (e) {
      res = { success: false, error: (e && e.message) || String(e) };
    }
    if (gen !== uf2Gen) return; // já há outro arquivo escolhido
    if (!res || !res.success) throw new Error((res && res.error) || "O arquivo não é um UF2 válido.");
    fw.check = res;
    announce(res.known ? `Arquivo reconhecido: ${res.label}.` : "Arquivo fora da lista de builds conferidos.");
  }

  function askUf2(open) {
    fw.ask = open;
    fw.error = "";
    render();
    const next = $(open ? "n3ds-fw-ask" : "n3ds-uf2-download");
    if (next) next.focus();
  }

  /** Só depois da confirmação na tela; a gravação continua sendo outro passo. */
  async function downloadUf2() {
    if (busy || !fw.ask) return;
    announce("Baixando o firmware.");
    fw.error = "";
    setBusy(true, $("n3ds-uf2-accept"));
    try {
      const api = getApi() || (await waitForApi());
      const res = await api.download_n3ds_uf2(true);
      if (!res || !res.success || !res.path) throw new Error((res && res.error) || "O download não terminou.");
      await checkUf2(api, res.path);
    } catch (e) {
      fw.ask = false;
      fw.error = (e && e.message) || String(e);
      announce(fw.error);
    } finally {
      setBusy(false);
    }
    render();
    const next = fw.check && fw.check.known ? $("n3ds-rp2-find") : $("n3ds-uf2-download");
    if (next) next.focus({ preventScroll: true });
  }

  async function findRp2() {
    if (findingRp2) return;
    findingRp2 = true;
    const gen = ++rp2Gen;
    fw.error = "";
    try {
      const api = getApi() || (await waitForApi());
      const res = await api.list_rp2_volumes();
      if (gen !== rp2Gen) return; // uma gravação terminou no meio: o volume já saiu
      if (!res || !res.success) throw new Error((res && res.error) || "Não foi possível procurar o volume.");
      fw.vols = list(res.volumes);
      announce(fw.vols.length ? "Volume RPI-RP2 encontrado." : "Nenhum volume RPI-RP2 encontrado.");
    } catch (e) {
      if (gen !== rp2Gen) return;
      fw.error = (e && e.message) || String(e);
      announce(fw.error);
    } finally {
      findingRp2 = false;
    }
    render();
  }

  async function flash() {
    const vol = $("n3ds-rp2") && $("n3ds-rp2").value;
    const path = fw.path;
    if (!vol || !path || !(fw.check && fw.check.known) || busy) return;
    if (
      !confirm(
        `Gravar ${fw.check.label || "o firmware híbrido"} no DSPico?\n\nVolume: ${vol}\n\nÉ um build não oficial e substitui o firmware atual do cartucho. Não desconecte o cabo durante a gravação.`
      )
    )
      return;
    const res = await write("n3ds-flash", 3, null, (api) => api.flash_n3ds_uf2(vol, path));
    if (res && (res.success || res.uncertain)) {
      fw.vols = null; // o volume ejeta sozinho depois da gravação
      rp2Gen++;
    }
    render();
    const again = $("n3ds-flash");
    focusOn(again && !again.disabled ? again : $("n3ds-rp2-find"), { preventScroll: true });
  }

  const ACTIONS = {
    "n3ds-format": () => {
      const profile = $("format-profile");
      if (profile) profile.value = "n3ds";
      R1K.shell.navigate("maintenance");
    },
    "n3ds-care-reload": async () => {
      await inspect(true, true);
      await loadCare(true);
    },
    "n3ds-care-luma": () => careOp("n3ds-care-luma", (api, m) => api.update_n3ds_component(m, "luma")),
    "n3ds-care-godmode9": () => careOp("n3ds-care-godmode9", (api, m) => api.update_n3ds_component(m, "godmode9")),
    "n3ds-care-import": pickImport,
    "n3ds-care-import-yes": () => {
      const paths = care.ask && care.ask.paths;
      if (paths) careOp("n3ds-care-import-yes", (api, m) => api.import_n3ds_files(m, paths, true));
    },
    "n3ds-care-import-no": () => {
      care.ask = null;
      render();
      if ($("n3ds-care-import")) $("n3ds-care-import").focus();
    },
    "n3ds-care-games": () => R1K.shell.go("dsi", "biblioteca"),
    "n3ds-care-twilight": () => careOp("n3ds-care-twilight", (api, m) => api.install_n3ds_twilight(m)),
    "n3ds-care-folder": () => careOp("n3ds-care-folder", (api, m) => api.backup_n3ds_folder(m)),
    "n3ds-care-shots": () => careOp("n3ds-care-shots", (api, m) => api.export_n3ds_screenshots(m)),
    "n3ds-to-card": () => {
      confirmed = true;
      save();
      render();
      goStep(openStep);
    },
    "n3ds-reload": () => inspect(true),
    "n3ds-recheck": async () => {
      const before = openStep;
      await inspect(true);
      if (openStep !== before) goStep(openStep);
      else announce(info ? cardRead() : infoError);
    },
    "n3ds-prepare": () => prepare(false),
    "n3ds-ask-yes": () => prepare(!!(ask && ask.replace)),
    "n3ds-ask-no": () => {
      ask = null;
      render();
      if ($("n3ds-prepare")) $("n3ds-prepare").focus();
    },
    "n3ds-uf2-download": () => askUf2(true),
    "n3ds-uf2-cancel": () => askUf2(false),
    "n3ds-uf2-accept": downloadUf2,
    "n3ds-uf2-pick": pickUf2,
    "n3ds-rp2-find": findRp2,
    "n3ds-flash": flash,
    "n3ds-official-fw": () => {
      if (window.R1K && R1K.shell && R1K.shell.go) {
        R1K.shell.go("dspico", "cartao", { fold: "fold-firmware" });
      }
    },
    "n3ds-luma": () => {
      if (!b9sOk || !needsLuma()) return;
      cardOp("n3ds-luma", 3, (api, m) => api.install_n3ds_luma(m));
    },
    "n3ds-finalize": () => {
      const ok = confirmedLuma();
      if (ok) cardOp("n3ds-finalize", 4, (api, m) => api.prepare_n3ds_finalize(m, ok));
    },
    "n3ds-backup": () => cardOp("n3ds-backup", 4, (api, m) => api.copy_n3ds_backups(m)),
  };

  function bind(root) {
    root.addEventListener("click", (ev) => {
      const b = ev.target.closest && ev.target.closest("[data-act]");
      if (b && !b.disabled && !busy && ACTIONS[b.dataset.act]) ACTIONS[b.dataset.act]();
    });
    root.addEventListener("change", (ev) => {
      const el = ev.target;
      if (el.name === "n3ds-method") {
        method = el.value;
        ask = null;
        save();
        render();
      } else if (el.id === "n3ds-b9s-done") {
        b9sOk = el.checked;
        render();
      } else if (el.id === "n3ds-select-ok") {
        selectOk = el.checked;
        // Marcar a caixa não abre nem fecha etapas: o usuário está lendo esta.
        openStep = currentStep();
        render();
      } else if (el.name === "n3ds-model" || el.id === "n3ds-version" || el.id === "n3ds-dspico") {
        readForm();
        method = "";
        confirmed = false;
        recommend();
      }
    });
    // Escape só cancela a confirmação que está com o foco; fora dela, continua sendo Voltar.
    root.addEventListener("keydown", (ev) => {
      const box = ev.key === "Escape" && ev.target.closest && ev.target.closest("[data-cancel]");
      if (!box || busy || !ACTIONS[box.dataset.cancel]) return;
      ev.preventDefault();
      ev.stopPropagation();
      ACTIONS[box.dataset.cancel]();
    });
    $("n3ds-care").addEventListener("toggle", () => loadCare(false));
    $("n3ds-form").addEventListener("submit", (ev) => {
      ev.preventDefault();
      readForm();
      if (!formReady()) {
        recommend();
        recError = !form.model ? "Escolha o modelo do console." : "Digite a versão do sistema.";
        announce(recError);
        render();
        const first = !form.model ? root.querySelector('[name="n3ds-model"]') : $("n3ds-version");
        focusOn(first);
        return;
      }
      if (!rec && !recLoading) recommend();
    });
  }

  function readForm() {
    const on = document.querySelector('[name="n3ds-model"]:checked');
    form.model = on ? on.value : "";
    form.version = $("n3ds-version").value.trim();
    form.dspico = $("n3ds-dspico").checked;
    save();
  }

  window.R1K = window.R1K || {};
  window.R1K.n3ds = { refresh, onDrivesUpdated, onBusyChange: syncButtons };
})();
