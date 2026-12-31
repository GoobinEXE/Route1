# AGENTS.md — Route 1 Studio

Guia para agentes (Cursor e similares) que trabalham neste repositório.

## O que é

App desktop **multiplataforma** (macOS / Windows / Linux) que prepara cartões SD/microSD para **DSPico**, **Emunand / SDNAND** (DSPico e hiyaCFW), **DSi / TWiLight Menu++**, **Nintendo 3DS** (desbloqueio e manutenção) e flashcards **R4**. Nome do produto: **Route 1 Studio** (antes Route Pico / Route 1 Kit). Foco: cartucho **DSPico**, mantendo uma área guiada **Começar aqui** para iniciantes e separando claramente os modos avançados e de manutenção.

- Duas partes no mesmo repositório: o **desktop** (descrito abaixo) e o **app do console** `.nds` em `nds/` (seção «App do console»), ligados pelo protocolo USB em `protocol/`
- Shell: Python 3.10+ + **pywebview** (janela nativa; **sem** servidor HTTP)
- UI: HTML/CSS/JS offline em `static/` (Tailwind compilado localmente, fontes embutidas)
- Lógica: módulos em `core/` (intocados pela shell)
- Bridge: classe `Api` em `app.py` exposta ao JS via `js_api`; `services/FilePickerPort` + `wizard_flow` + `web_events`

**Aviso de domínio:** o app não escreve na NAND do DSi nem na do 3DS, mas binários errados no cartão (Unlaunch, etc.) podem brickar o console. Tratar operações de escrita/format como destrutivas e exigir validação estrita de montagens.

## Mapa do repositório

| Caminho | Papel |
|---------|--------|
| `app.py` | Entrada pywebview, `Api` (fachada de domínio), `OP_LOCK` / logs, preflight + ops de montagem |
| `services/` | `FilePickerPort`, `wizard_flow`, `web_events` (UI ↔ Api) |
| `static/` | Shell HTML/CSS/JS (Início com 9 blocos, Começar aqui, DSPico com EmuNAND, DSi Cartão SD e Biblioteca, Nintendo 3DS, Flashcards, Manutenção, Configurações) |
| `static/assets/` | Logo Route 1 Studio, ícones, plataformas, fontes |
| `core/disks.py` | Listagem e formatação de volumes removíveis |
| `core/sdio.py` | Pré-voo de escrita, sync de volume |
| `core/exploits.py` | Passo 1 (Memory Pit + dumpTool) e Passo 2 (Unlaunch) |
| `core/twilight.py` | TWiLight Menu++, AKMenu-Next + nds-bootstrap (GEi), kernel R4 de pasta local |
| `core/rom_cleaner.py` | Organização de ROMs / saves |
| `core/rom_manager.py` | Listar / importar / remover / mover jogos no SD (`/roms/`) |
| `core/host_library.py` + `static/js/host-library.js` | Biblioteca do computador: pasta local, NAS montado ou WebDAV → lote temporário → importação normal |
| `core/library_store.py` | Cópias guardadas da biblioteca: retomada por blocos com SHA-256 e limite de espaço |
| `core/webdav.py` | Cliente WebDAV só de leitura para o NAS do usuário (HTTPS, rede local ou VPN) |
| `core/rom_patch.py` + `static/js/rom-patch.js` | Patch local (xdelta3 / BPS) sobre a cópia do jogo do usuário → arquivo novo |
| `core/dspico.py` | Pacote DSPico LNH (`Games/`, emunand, settings, RPI-RP2, organizar pastas); pacote/firmware só `LNH-team`; `DSPICO_OFFICIAL_LINKS` (repos + [manual ChiScart](https://www.chiscart.com/manuals/DS_Pico_user_manual_87a632eec6.pdf)) — ver seção **Fontes oficiais DSPico** |
| `core/emunand.py` | EmuNAND do DSPico extraída do `nand.bin` do usuário, busca de `nand.bin` (a UI recebe ids `nand:n`, nunca o caminho), conferência da BIOS ARM7 e dumpTool avulso. `shared2/0000` é arquivo, não pasta |
| `core/dspico_uf2.py` | Parser estrito de UF2, allowlist por SHA-256 do firmware híbrido (`KNOWN_HYBRID_UF2`) e a rotina única de gravação no `RPI-RP2` |
| `core/n3ds_methods.py` | Métodos de desbloqueio do 3DS e recomendação por modelo e versão (regras do seletor do 3ds.hacks.guide) |
| `core/n3ds.py` | Cartão SD do 3DS: inspeção, preparo por método, fase Luma do ntrboot, finalização e cópia de `/gm9/backups/` |
| `core/n3ds_card.py` | Nomes que só existem no cartão do 3DS, reconhecimento de cartão desbloqueado e aviso antes de formatar (módulo folha, usado também pelo DSPico) |
| `core/n3ds_maintenance.py` | 3DS já desbloqueado: atualização do Luma3DS e do GodMode9, `.cia`/`.3dsx` do usuário, TWiLight para 3DS, cópia da pasta `Nintendo 3DS` e das capturas |
| `static/js/n3ds.js` | UI da tela Nintendo 3DS (`#n3ds`) |
| `core/dspico_emulators.py` | Catálogo + instalação de emuladores Pico-Launcher (pins `DSPICO_EMU_CACHE_KEYS`) |
| `core/updates.py` | Verificar / instalar atualizações do ecossistema DSPico (pinned + latest, este via `core/latest.py`); variante opt-in `enhanced` (rasalopa) para launcher/loader |
| `core/routedex.py` | RouteDex: `gamedata.json` sem perdas, saúde do cartão, versão do loader/launcher, capturas, banners/capas de pasta, fundos noturnos, `usrcheat.dat` (port do PicoDex, MIT) |
| `core/upstreams.py` + `core/data/upstreams.lock.json` | **Fontes oficiais** (PicoDex, Pico Launcher, Pico Loader, Launcher Enhanced, Loader Enhanced): repos, tags e SHA-256 em uso; `cache_pins`, `updates` e RouteDex leem daqui |
| `core/picodex_rules.py` | Regras da PicoDex onde o app faz o mesmo: sistemas e pastas `Games/<sistema>/`, destino da arte (`artPaths`), correspondência de capas no catálogo libretro-thumbnails (`matching`) |
| `core/data/picodex/loaderReleases.json` | Manifesto de versões do Pico Loader **mantido pela PicoDex** (cópia fixada no lock; o usuário pode atualizá-lo pelo painel) |
| `core/data/pico_manifest.json` | SHA-256 do `LAUNCHER.nds` (oficial + Enhanced) e do Loader Enhanced — só o que a PicoDex não cobre; `tools/gen_pico_manifest.py` |
| `static/js/routedex.js` | UI da aba DSPico → RouteDex (biblioteca por sistema, galeria, capas, estatísticas, capturas, pastas, cheats) |
| `core/library_views.py` | Vistas da PicoDex: biblioteca por sistema, galeria, capas que faltam (só par exato, nunca ícones), estatísticas |
| `core/art_picker.py` | Janela de capa e ícone + banner de pasta (PicoDex CoverPicker/BannerEditor): Python fornece imagens (data URL), a UI compõe no canvas, Python codifica/valida/grava com verify-before-replace |
| `core/loader_compat.py` | Compatibilidade por jogo com o Pico Loader (port de `loaderlists.ts`) |
| `static/js/picodex-ui.js` + `static/picodex.css` | Janelas da PicoDex: capa e ícone, banner de pasta, estatísticas, compatibilidade, associações de arquivo |
| `core/pico_themes.py` | Temas Pico Launcher (`/_pico/themes/`) |
| `core/artwork.py` | Capas/ícones: SteamGridDB (principal) → GameTDB + Libretro → TWiLight `boxart/` / `icons/` |
| `core/steamgriddb.py` | Cliente API SteamGridDB (chave em prefs / `STEAMGRIDDB_API_KEY`) |
| `core/pico_artwork.py` | Capas/ícones Pico Launcher (pesquisa + BMP em `/_pico/covers|icons/`) |
| `core/pico_bmp.py` | Conversão PNG/BMP → capa 128×96 8 bpp / ícone 32×32 4 bpp |
| `core/cleaner.py` | Backup do SD, limpeza de metadados macOS |
| `core/cache.py` | Entrada única dos downloads: `ensure_cached`, `active_artifact(s)`, `ensure_pinned`, `ensure_explicit` |
| `core/cache_pins.py` | Versões de reserva com URL e **SHA-256 pinados** |
| `core/latest.py` | Canal «mais recente»: registro `SPECS`, consulta ao GitHub, validadores, ledger e `status()` (ver **Downloads**) |
| `core/homebrew_catalog.py` | Catálogo de apps instaláveis (releases GitHub) |
| `core/homebrew_install.py` | Receitas GameBrew/README (pastas, configs) |
| `core/validate.py` | Validação NDS / integridade |
| `core/inspect_sd.py` | Inspeção do cartão (wizard) |
| `core/card_state.py` | Classificador único do cartão: aparelho, etapa e próxima ação (`inspect_card`, só leitura); alimenta Início, rótulo da barra, aviso de cartão trocado e Manutenção |
| `static/js/dsi-trail.js` | Etapas numeradas de DSi → Cartão SD, com o estado lido do cartão, e bloco do hiyaCFW |
| `static/js/card-actions.js` | Peças usadas pelo guia e pelas telas: seletor do `nand.bin`, importação de arquivo do usuário, leitura com nova tentativa |
| `core/privacy.py` | Redação de paths / PII em logs e respostas |
| `tests/` | pytest |
| `tools/update_pins.py` | Verificar / atualizar pins SHA-256 |
| `tools/watch_downloads.py` | Relatório de pins atrasados ou alterados, só leitura (workflow semanal `downloads-watch.yml` mantém uma issue) |
| `tools/sync_upstreams.py` | `--check` / `--apply`: alinhar o lock com as releases mais recentes das cinco fontes oficiais (workflow semanal `upstreams.yml` abre PR) |
| `tools/gen_pico_manifest.py` | Regenerar `core/data/pico_manifest.json` (corrido pelo `sync_upstreams.py --apply`) |
| `nds/` | App do console (C, libnds): gerenciador de arquivos do microSD + ponte USB (`make -C nds test`, `make -C nds nds`) |
| `protocol/` | Spec R1USB compartilhada desktop ↔ console (`R1USB.md` + `messages.json`) |
| `docs/console/` | Plano, arquitetura e manuais do app do console |
| `tools/build_icons.py` | Regenerar ícones a partir dos SVGs (`static/assets/`) |
| `packaging/` | Spec PyInstaller + Inno Setup (Windows; publisher **Dark Room**) |
| `docs/WINDOWS_SIGNING.md` | Authenticode / Azure Artifact Signing no CI |
| `docs/ui-parity.md` | Inventário de funcionalidades → navegação (gate de UI) |
| `.cursor/rules/*.mdc` | Regras detalhadas e sempre/parcialmente aplicadas (`dspico-sources` quando arquivos DSPico) |

## Como rodar

```bash
source .venv/bin/activate
pip install --require-hashes -r requirements.lock.txt
pip install -r requirements-dev.txt   # testes
python app.py
pytest -q          # inclui testes C do nds/ (make + cc) e conformidade do protocolo
```

Scripts: `start.command` (macOS) / `start.bat` (Windows).

CSS Tailwind após mudar classes na UI:

```bash
npx --yes tailwindcss@3.4.17 -i ./static/tailwind.input.css -o ./static/tailwind.css --minify
```

Pins upstream:

```bash
python tools/update_pins.py --check
```

## Arquitetura da bridge

1. JS chama métodos de `Api` (pywebview serializa JSON).
2. Cada chamada roda em uma **thread não-daemon**.
3. Escritas no SD passam por `_run_mount_op` + `OP_LOCK` (`blocking=False`); **`preflight` dentro do lock**.
4. Diálogos de arquivo: `FilePickerPort` (pywebview `create_file_dialog`), injetado na `Api`.
5. Cancelamento: `cancel_op` liga o sinal global só entre `begin_operation` e `end_operation`; a biblioteca e os patches têm o próprio sinal.
6. Eventos UI: `services/web_events.py` → `evaluate_js` (`R1K.events.dispatch`); `get_logs` é fallback.
7. Respostas tipicamente `{success: bool, error?: str, ...}` — erros via `_reject` / redação em `core.privacy`.
8. Fechamento da janela: se `OP_LOCK.locked()`, **bloquear** o close.

## Invariantes (não negociáveis)

Detalhe e exemplos: `.cursor/rules/` — não duplicar aqui; cumprir sempre.

1. **Concorrência** (`concurrency-safety`): timeouts em subprocess de disco; `finally` no lock; UI `busy` + `finally`; fechamento bloqueado com op em curso.
2. **Defensiva** (`defensive-programming`): `with` / cleanup; inputs da UI não confiáveis; nunca crashar a janela com exceção não tratada na fronteira.
3. **API segura** (`secure-api-boundary`): `_as_path_str`, `_as_bool` (nunca `bool("false")`), `is_safe_mount_path` / `resolve_safe_drive`; `subprocess` só com lista de args; XSS → `escapeHtml` / `textContent`.
4. **Privacidade** (`privacy-logging`): não logar home absoluto nem servidor, usuário ou compartilhamento de NAS; `redact_text` em todo log, erro e mensagem; `redact_path` só para caminhos que a UI devolve ao app (não oculta o NAS); não devolver conteúdo de `nand.bin` nem segredos.
5. **Cleanup** (`resource-cleanup`): `.partial` + `os.replace`; probes de escrita removidos em `finally`; handles Win32 fechados; backups de etapa limpos no sucesso.
6. **SD resiliente** (`resilient-sd-ops`): verify-before-replace; `UndoStack` + sync após rollback; em falha, o erro informado sai de `undo.rollback_error(e, …)`, que desfaz a gravação e diz o que não voltou ao lugar (o `.bak` que não voltou fica no cartão); promote atômico (staging); `inspect_sd` sob `OP_LOCK`.
7. **Null / buffers / tipos** (`null-safety-buffers`): Win32 tamanhos em TCHARs (`len(buf)`, não `sizeof`); sem `[0]`/`result.x` sem guarda; `float`/`int` com try; helpers de path não devolvem `None`.

## Convenções de código

- Preferir mudanças mínimas e alinhadas ao estilo existente (nomes, helpers de `app.py` / `core/` / `services/`).
- UI 100% **offline**: sem CDN, sem fetch remoto na UI (downloads oficiais só via `core/cache.py`; ver **Downloads**).
- Temas do app: sete temas (Dupla Tela, Câmera Dupla, Canais, Tablet de Sala, Cubo, Estéreo 3D, Híbrido) × modos Original / Claro (Catppuccin Latte) / Noturno (Catppuccin Mocha) / Sistema. Paletas em `tools/build_themes.py`, que gera `static/themes.css` + `static/theme-data.js` e falha se alguma combinação não passar em WCAG AA (`tests/test_themes.py`); nunca editar os gerados à mão. Painéis, botões, abas e o gesto de seleção de cada tema ficam em `static/skins.css`; o shell e o arranjo do Início de cada tema em `static/console.css`. As funções e os controles das telas de trabalho são os mesmos em todos. Fonte da UI: Geist embutida (OFL). Ícones do app: sólidos de cantos retos no sprite de `static/index.html`. Ícone do programa: emblema geométrico próprio do Route 1 Studio (`static/assets/logo.svg`). Nada de logotipos, ícones, fontes ou nomes de marcas da Nintendo.
- Navegação: menu de console (barra de status, Início com 9 blocos (4 de DSPico e 5 de outras ferramentas), telas com Voltar e abas irmãs, barra de ícones; histórico por hash em `static/js/shell.js`; `docs/ui-parity.md`). O arranjo do Início muda por tema em `static/console.css`; cada painel vive no HTML da sua vista; um só seletor de cartão (barra de cima) e um só log (gaveta Atividade); assistente único `#wizard-root` em `#view-guide`. Cada tela é de um cartão: EmuNAND fica em DSPico e hiyaCFW em DSi. Tela nova que grava entra em `SCREEN_CARDS` (`shell.js`) e em `OP_CARDS` (`app.js`), e rota removida entra em `LEGACY_ROUTES`. Nenhuma tela decide sozinha que cartão está conectado: use `R1K.shell.cardState()`.
- DSPico (pacote/firmware): só downloads `DSPICO_CACHE_KEYS` / `github.com/LNH-team/`; jogos NDS/DSi em `Games/`; UF2 só com `dspico_firmware_uf2_ready()`. A única exceção é o firmware híbrido da área 3DS, descrita em «Área Nintendo 3DS».
- DSPico Enhanced: só por escolha explícita (`variant="enhanced"`), pins `DSPICO_ENHANCED_CACHE_KEYS`, aviso `ENHANCED_DISCLAIMER` visível; o oficial continua o padrão e há sempre «Voltar ao oficial».
- Fontes oficiais: os pacotes do launcher/loader (oficial e Enhanced) e os dados da PicoDex vêm **só** dos repos de `core/upstreams.py`; nunca escrever pins/URLs destes pacotes à mão — usar `tools/sync_upstreams.py --apply`. `tests/test_upstreams.py` falha se um repo, pin ou URL sair do registro.
- PicoDex primeiro: onde o app e a PicoDex fazem a mesma coisa (pastas por sistema, destino da arte, escolha de capas, versão do loader, gamedata, saúde, banners, capturas), seguir `core/picodex_rules.py` / `core/routedex.py` e a PicoDex upstream.
- RouteDex: crédito ao PicoDex (rasalopa, MIT) visível na UI; nunca sobrescrever um `gamedata.json` que não faz parse; remoções copiam antes para `~/.route_1_kit_cache/routedex_backup/`.
- DSPico (emuladores): pins em `DSPICO_EMU_CACHE_KEYS` (guias Sanrax / autores oficiais); NDS em `/_pico/emulators/` ou `/Emulators/`; ROMs retro em `/ROMs/`; nunca baixar BIOS proprietária.
- Idioma do produto / README: português (pt); manter mensagens de UI e logs de usuário em PT.
- Não adicionar telemetria: o app não envia dados de uso a nenhum servidor.

## Fontes oficiais DSPico (agents)

Ao trabalhar no modo DSPico (`core/dspico*.py`, `core/pico_*.py`, `static/dspico.js`, `static/js/*`, testes associados), **usar estas fontes** — não inventar layout do SD, nomes de arquivos nem fluxo de firmware. Regra Cursor: `.cursor/rules/dspico-sources.mdc`. URLs também em `DSPICO_OFFICIAL_LINKS` (`core/dspico.py`).

| Fonte | URL |
|-------|-----|
| Manual usuário (ChiScart PDF) | https://www.chiscart.com/manuals/DS_Pico_user_manual_87a632eec6.pdf |
| GUIDE LNH | https://github.com/LNH-team/dspico/blob/develop/GUIDE.md |
| Usage Pico Launcher | https://github.com/LNH-team/pico-launcher/blob/develop/docs/Usage.md |
| Themes Pico Launcher | https://github.com/LNH-team/pico-launcher/blob/develop/docs/Themes.md |
| pico-launcher | https://github.com/LNH-team/pico-launcher |
| pico-loader | https://github.com/LNH-team/pico-loader |
| dspico-firmware | https://github.com/LNH-team/dspico-firmware |
| dspico-hardware | https://github.com/LNH-team/dspico-hardware |
| dspico (meta) | https://github.com/LNH-team/dspico |
| dspico-usb-examples | https://github.com/LNH-team/dspico-usb-examples |

Consultar o manual/GUIDE/Usage (ou o README dos repos) **antes** de alterar preparação do SD, markers (`_picoboot.nds`, `_pico/`), jogos, emunand ou flash UF2. Em conflito com código local, preferir a fonte oficial e atualizar o app com evidência.

## Biblioteca do computador

1. **Fonte:** só armazenamento do próprio usuário, ou seja, pasta escolhida no diálogo nativo ou NAS por WebDAV. Endereço que resolve para a Internet é recusado (`_is_local`). Nada de catálogo ou lista de fontes de terceiros.
2. **Trava:** a leitura da pasta nunca acontece sob `OP_LOCK`. Os jogos vão para uma cópia temporária e só a importação grava no cartão.
3. **Leitura presa:** toda leitura da origem roda na thread de `_run`, que desiste por cancelamento ou por 60 s sem progresso. `job.commit()` é o último ponto para desistir: depois dele o arquivo pode já existir, então a resposta sai de `job.committed`, mesmo com cancelamento pedido.
4. **Fronteira:** a UI recebe ids, nomes e o token `library:…`; o caminho da pasta e o endereço do NAS não saem do Python.
5. **WebDAV:** só HTTPS, sem seguir redirecionamento e sem escrever no servidor. A senha fica em `_passwords`, na memória, e só é enviada depois de conferir o certificado ou a impressão digital confirmada pelo usuário.
6. **Retomada:** só valem blocos que ainda batem com o SHA-256 registrado. Tamanho ou versão diferente na origem recomeça do zero, inclusive durante a cópia.
7. **Limite:** `trim` nunca apaga cópia em uso (`_active`). A leitura presa que acorda depois continua dona da própria cópia parcial.

## Patches locais

1. **Origem:** jogo e patch vêm só do diálogo nativo. Sem catálogo, busca ou download de patches.
2. **Original:** só é lido. O resultado ganha um nome livre e nunca substitui um arquivo; no cartão, só a importação grava.
3. **Conferência:** base errada é recusada. Patch xdelta3 sem checksum devolve `verified: false`, e a UI precisa mostrar esse aviso.
4. **xdelta3:** sempre com `-D -R`, nomes explícitos e sem a variável `XDELTA`. Sem isso, o patch ou o ambiente poderiam acionar programas externos ou mudar os argumentos.
5. **Execução:** usa a thread, o cancelamento e o limite de 60 s da biblioteca, fora do `OP_LOCK`. O download do xdelta3 roda antes das cópias, com o limite suspenso por `job.no_stall()`.
6. **Destino:** nenhum volume removível é aceito para salvar, nem a pasta do próprio jogo se ela estiver em um. `card_ready: false` significa arquivo criado sem a cópia pronta para o cartão, e a tela precisa dizer isso.

## Área Nintendo 3DS

Escopo: escolha do método, preparo do SD, fase Luma do ntrboot, finalização, cópia dos backups e manutenção do console já desbloqueado. Catálogo de homebrew e fontes de `.cia` ficam fora: a importação só aceita arquivos do usuário. Referência obrigatória: https://3ds.hacks.guide/. O fluxo ainda não foi testado em um console real; manter esse aviso na UI e na documentação até o roteiro de `docs/SMOKE_TEST.md` ser cumprido.

Invariantes:

1. **Cartão certo:** «cartão do 3DS» é o SD do console. Mensagens e telas dizem isso, porque o microSD do DSPico passa pelo mesmo seletor.
2. **Escritas:** `prepare_n3ds_sd`, `install_n3ds_luma` e `prepare_n3ds_finalize` passam por `_run_mount_op`. Um cartão com `/luma/` ou `boot.firm` só é alterado com `replace_existing=True`; sem isso a resposta traz `needs_confirm`.
3. **Ordem das fases:** o Luma3DS só substitui o `boot.firm` do ntrboot quando esse arquivo é o SafeB9SInstaller. `/luma` no cartão nunca prova que o console atual está desbloqueado: o cartão pode ter vindo de outro console. Só o teste do SELECT feito pelo usuário prova. Por isso `prepare_n3ds_finalize` exige `luma_confirmed=True` (bool nativo) antes de qualquer escrita, inclusive a do preflight, além de `/luma/` e 1,5 GB livres.
4. **Backups:** a UI só sugere apagar a SysNAND do cartão com `sysnand_verified: true`. SysNAND sem `.sha` é copiada, mas a resposta é `success: false`.
5. **Leitura:** `inspect_n3ds_sd` e `copy_n3ds_backups` nunca escrevem no cartão. A cópia usa `skip_preflight=True` porque o preflight grava um arquivo de teste.
6. **Privacidade:** os backups da SysNAND levam o número de série no nome. Esse nome nunca aparece em log, erro ou resposta; `app.py` filtra tudo por `_n3ds_text`.
7. **Downloads:** os binários do 3DS seguem a regra geral de `core/cache.py`, e o Luma3DS e o par da finalização acompanham a release mais recente. Código de exploit e de instalação do boot9strap continua com hash fixo, e a inspeção do cartão reconhece os hashes do pin e os do ledger.
8. **MSET9:** o app só detecta que é o método indicado e aponta para o guia oficial. Não automatizar antes de testar em hardware.
9. **Manutenção:** `update_n3ds_component` exige `/luma`, recusa cartão com o desbloqueio pendente, com MSET9 ou com `boot.firm` de outro programa, e nunca grava em `/luma/config.ini`, `/luma/titles`, payloads alheios, `/gm9/backups` ou `/gm9/out`. A cópia da pasta `Nintendo 3DS` só ganha o nome final quando todos os arquivos foram lidos e conferidos. Ao trocar o pin do GodMode9, atualizar `PINNED_GODMODE9_FIRM`.
10. **Cartão do 3DS nos outros modos:** `_run_mount_op(..., refuse_n3ds=True)` recusa um cartão com `/luma` ou `boot.firm` antes do preflight. Toda operação nova que prepara, organiza ou move arquivos para DSPico, DSi, hiyaCFW ou flashcard precisa desse argumento. `core/n3ds_card.py` é a única lista de pastas do 3DS; os organizadores leem dela.
11. **Formatação:** o perfil `n3ds` usa cluster de 64 KB a partir de 128 GB; o perfil padrão continua em 32 KB por causa do Unlaunch. Só a tela Manutenção escolhe o perfil, e o assistente sempre usa o padrão.

**Exceção ao firmware só LNH.** O ntrboot precisa do firmware híbrido de `coderkei/dspico-hybrid-fw`, que não é oficial. A exceção vale só para `flash_n3ds_uf2`, com todas estas condições:

- o usuário escolhe um arquivo dele ou chama `download_n3ds_uf2(True)` depois do aviso na tela; só o bool nativo `True` inicia o download, a chave `dspico_hybrid_uf2` tem hash fixo e está em `EXPLICIT_ONLY_KEYS`, recusada por `ensure_cached`, e o app nunca embute nem espelha esse UF2;
- o SHA-256 dos bytes lidos está em `KNOWN_HYBRID_UF2`, e são esses mesmos bytes que vão para o cartucho;
- o `INFO_UF2.TXT` do volume informa `Board-ID: RPI-RP2` (RP2350 é recusado);
- a tela mostra o aviso de firmware não oficial antes da gravação.

Incluir um build novo exige conferir o digest da release, rodar o parser e confirmar que ele traz o ntrboot para consoles de varejo. `flash_dspico_firmware` continua aceitando só o asset fixado do LNH team. As duas gravações usam `write_uf2_to_volume`, que só informa sucesso com escrita e flush sem erro e o volume desconectado. Erro no flush seguido de desconexão devolve `uncertain: true`, que a UI mostra como aviso.

## App do console (`nds/`)

Homebrew `.nds` aberto a partir do Pico Launcher. Plano e fases: `docs/console/PLAN.md`; regras detalhadas em `.cursor/rules/` (`defensive-nds`, `path-safety`, `integrity-transfers`, `protocol-versioning`). Identificadores em inglês com prefixo `r1_` / `R1_`; UI e mensagens em PT.

Invariantes:

1. **Integridade:** nunca promover sem hash OK; em falha apaga-se só o `.r1partial`.
2. **Concorrência:** uma escrita no SD de cada vez; USB e gerenciador local nunca escrevem em paralelo.
3. **Caminhos:** um só helper (`r1_path_is_safe`); rejeitar `..`, NUL e caminhos de outro volume; `_picoboot.nds` e `/_pico` exigem confirmação forte (`E_DENIED` sem ela).
4. **Protocolo:** mudança em `protocol/` sobe a versão em `messages.json`, `version.h` e `R1USB.md` no mesmo commit; `tests/test_protocol_messages.py` compara os dois lados.
5. **Timeouts:** I/O USB e SD com limite; a sessão aborta se o cartão desaparecer.

Fronteira: softmod, formatação, pins SHA-256 de upstream, temas, capas e RouteDex ficam no desktop; o console não os duplica. A ponte host vai para `core/r1usb_host.py` + `services/r1usb_bridge.py` (fase 3).

Fora do produto (desktop e console): loja ou agregador de ROMs (estilo Hydra/Overdrive), scrapers ou fontes pré-definidas de ROMs comerciais, download Wi‑Fi de jogos de terceiros, escrita na NAND do DSi ou do 3DS.

## Downloads: versão mais recente e versão fixa

`core/latest.py` decide a versão e `core/cache.py` entrega o arquivo. `SPECS` lista as chaves que seguem a release estável mais recente; qualquer chave fora dele usa só o pin.

| Política | O que entra | Motivo |
|----------|-------------|--------|
| `latest` | O que é copiado para o cartão e tem release no GitHub com SHA-256 na API | Correções chegam sem uma versão nova do app |
| `pinned` | Unlaunch, boot9strap, SafeB9SInstaller, universal-otherapp, Memory Pit, dumpTool | Grava código de boot no console: só muda depois de conferência manual |
| `pinned` | `twlmagician_*`, `twlm_*`, `xdelta3_*` e o `ndstool.exe` do hiyaCFW | É executado no computador do usuário |
| `pinned` | Soundhax, super-skaterhax, `hiya_launcher_*`, emuladores fora de releases | A fonte não publica versão com SHA-256 |

1. **Ordem:** release atual conferida, última versão validada no cache, pin. Cada queda gera uma linha na Atividade, e a operação só falha se o pin também falhar.
2. **Aceite:** digest da API igual ao do arquivo e validador da chave aprovado. O validador exige todos os nomes que o instalador lê; ao mudar um instalador, mudar o validador e subir `VALIDATOR_REV`. Release recusada fica registrada e não é baixada de novo.
3. **Limite do digest:** ele prova que o arquivo é o que o repositório publicou, sem dizer nada sobre a segurança da conta do mantenedor. Por isso as linhas `pinned` da tabela não migram para `latest` só porque passaram a ter digest.
4. **Sem downgrade:** tag menor ou sem ordem definida em relação ao pin ou à última validada é ignorada, assim como draft e prerelease.
5. **Uma resolução por operação:** quem confere a cópia usa caminho e hash do mesmo `active_artifact`; pares como TWiLight e Virtual Console, ou `finalize.romfs` e o helper, vêm de `active_artifacts` numa chamada só. `PINNED_SHA256` serve apenas para chaves `pinned`.
6. **Rede:** só `https`, repositórios do registro e redirecionamento para os hosts de download do GitHub. A resposta da API vale uma hora, com ETag, porque o limite sem token é de 60 consultas por hora. `status()` roda fora do `OP_LOCK` e nunca na abertura do app.
7. **Preferência:** `download_channel` vale `latest` (padrão) ou `verified`, que usa só os pins e não consulta a API.
8. **Testes:** `tests/conftest.py` desliga a rede de `core/latest.py`; use o `FakeGitHub` de `tests/test_latest.py`.

## Orçamento de performance (UI)

- Inicialização até ficar interativo &lt; 1,5 s
- Troca de vista: só `hidden` / mount preguiçoso (sem re-render total)
- Listas com mais de 200 itens usam a grade virtualizada de `static/js/virtual-grid.js`
- Sem polling em idle (logs/busy por push via `web_events`)
- CSS carregado total &lt; 172 KB (7 bundles: temas, Tailwind, componentes, app, peles, shell, picodex)
- Scripts `defer` no final do body; módulos sob demanda na primeira visita à vista

## Ao rever ou alterar código

Antes de refactors cosméticos, assinalar:

- [ ] subprocess sem `timeout=`
- [ ] preflight / escrita fora de `OP_LOCK`
- [ ] fechamento da janela sem guarda de lock
- [ ] path / bool da UI sem tipagem / revalidação
- [ ] path absoluto de home em log ou payload
- [ ] arquivo de probe / handle / `.partial` sem cleanup
- [ ] `copy_verified` verificando **depois** do replace, ou multi-write sem undo
- [ ] Win32 `ctypes.sizeof(buf)` onde a API pede TCHARs
- [ ] `split()[0]` / `result.success` / `float(...)` sem guarda
- [ ] área 3DS: nome de backup da NAND em log ou resposta; UF2 gravado sem hash da allowlist ou relido do disco depois da conferência
- [ ] XSS: `innerHTML` com input do usuário sem escape
- [ ] `nds/`: promote sem hash, escrita paralela no SD, path traversal, frame USB fora da spec ou sem bump de versão, sucesso reportado após falha parcial

## Fora de âmbito típico

- Não fazer commit sem pedido explícito do usuário.
- Não alterar pins SHA-256 / URLs em `core/cache.py` sem evidência (`update_pins.py` / digest oficial).
- Não formatar / escrever em volumes que falhem `is_safe_mount_path`.
- Não adicionar dependências sem atualizar `requirements.txt` + lock com hashes quando aplicável.
