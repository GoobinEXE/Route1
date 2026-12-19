<p align="center">
  <img src="docs/media/banner.webp" alt="Route 1 Studio: janela do app com o Início no tema Dupla Tela, mostrando um microSD DSPico pronto com 3 jogos" width="100%">
</p>

<p align="center">
  <a href="https://github.com/GoobinEXE/Route1/releases/latest"><img alt="Versão" src="https://img.shields.io/github/v/release/GoobinEXE/Route1?label=vers%C3%A3o&color=2563eb&style=flat-square"></a>
  <a href="https://github.com/GoobinEXE/Route1/releases"><img alt="Downloads" src="https://img.shields.io/github/downloads/GoobinEXE/Route1/total?label=downloads&color=0ea5e9&style=flat-square"></a>
  <a href="https://github.com/GoobinEXE/Route1/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/GoobinEXE/Route1/ci.yml?branch=security-hardening&label=CI&style=flat-square"></a>
  <img alt="Plataformas" src="https://img.shields.io/badge/macOS%20%C2%B7%20Windows%20%C2%B7%20Linux-1e293b?style=flat-square">
  <a href="LICENSE"><img alt="Licença GPL-3.0" src="https://img.shields.io/badge/licen%C3%A7a-GPL--3.0-334155?style=flat-square"></a>
</p>

<p align="center">
  <a href="https://github.com/GoobinEXE/Route1/releases/download/v1.2.0/Route-Pico-1.2.0-macOS-arm64-installer.dmg"><b>Baixar para macOS</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/GoobinEXE/Route1/releases/download/v1.2.0/Route-Pico-1.2.0-windows-x64-setup.exe"><b>Baixar para Windows</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/GoobinEXE/Route1/releases/download/v1.2.0/Route-Pico-1.2.0-linux-x86_64-installer.tar.gz"><b>Baixar para Linux</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/GoobinEXE/Route1/releases">Todas as versões</a>
</p>

O **Route 1 Studio** é um app de computador que prepara e cuida do microSD do cartucho **DSPico**. Ele instala o Pico Launcher e o Pico Loader oficiais do LNH team, coloca cada jogo na pasta do seu sistema, busca capas, instala emuladores e avisa quando sai versão nova. Em modos separados, também monta o cartão SD lateral de um **Nintendo DSi** desbloqueado, a **Emunand / SDNAND** e o microSD de flashcards **R4**.

Você não precisa de terminal. O app abre num menu de blocos parecido com o de um console, mostra o estado do cartão no topo e diz qual é o próximo passo. Todo arquivo baixado tem o SHA-256 conferido antes de ir para o cartão.

> O nome anterior do projeto era **Route Pico** (e, antes disso, **Route 1 Kit**). Os arquivos da release 1.2.0 ainda se chamam `Route-Pico-1.2.0-*`.

## Destaques

- **Cartão DSPico pronto em um clique:** o pacote oficial vem só de `github.com/LNH-team/`, com versão e hash fixados; a tela Cartão & Saúde lista o que existe no cartão e o que falta.
- **Biblioteca por sistema:** jogos de DS, DSi, GBA, NES, Mega Drive e outros vão para `Games/<sistema>/` como na PicoDex, e cada jogo novo recebe a capa no formato BMP que o launcher lê.
- **RouteDex:** favoritos, tempo de jogo, capturas de tela, banners de pasta e cheats do Pico Launcher Enhanced, com crédito à [PicoDex](https://github.com/rasalopa/picodex) (rasalopa, MIT).
- **Saúde do cartão:** versão do loader e do launcher identificada por hash, arquivos de releases misturadas, saves sem jogo, capas fora do formato e lixo do macOS, com cópia no computador antes de qualquer remoção.
- **Escrita segura:** só volumes removíveis aparecem, cada arquivo é gravado como `.partial` e verificado antes de substituir o original, e operações com várias etapas desfazem tudo se uma falhar.
- **Sete temas** com modos Original, Claro, Noturno e Sistema, todos aprovados em contraste WCAG AA.
- **Sem telemetria:** a interface funciona offline e a internet só é usada para baixar arquivos oficiais, procurar capas e verificar atualizações.

## Telas

<table>
  <tr>
    <td width="50%"><img src="docs/media/comecar-aqui.webp" alt="Tela Começar aqui com quatro cenários: preparar DSPico, desbloquear DSi, configurar Emunand e preparar flashcard R4"></td>
    <td width="50%"><img src="docs/media/cartao.webp" alt="Tela DSPico Cartão mostrando Cartão pronto, com _picoboot.nds, Pico Loader, aplist e Games presentes"></td>
  </tr>
  <tr>
    <td><b>Começar aqui.</b> Quatro cenários, cada um com o seu fluxo, para que os arquivos de DSPico, DSi e R4 nunca se misturem no mesmo cartão.</td>
    <td><b>DSPico · Cartão.</b> Estado do pacote, saúde do cartão, atualizações, firmware e o caminho «Começar do zero».</td>
  </tr>
</table>

## Baixar e instalar

Baixe sempre pela página de [Releases](https://github.com/GoobinEXE/Route1/releases). Cada versão traz uma opção portátil (não instala nada) e uma instalável.

| Sistema | Instalável | Portátil |
|---------|------------|----------|
| **macOS** (Apple Silicon, M1 ou mais novo) | [`.dmg`](https://github.com/GoobinEXE/Route1/releases/download/v1.2.0/Route-Pico-1.2.0-macOS-arm64-installer.dmg): abra e arraste para Aplicações | [`.zip`](https://github.com/GoobinEXE/Route1/releases/download/v1.2.0/Route-Pico-1.2.0-macOS-arm64-portable.zip) com o `.app` |
| **Windows** (x64) | [`setup.exe`](https://github.com/GoobinEXE/Route1/releases/download/v1.2.0/Route-Pico-1.2.0-windows-x64-setup.exe), com atalho no menu Iniciar | [`.zip`](https://github.com/GoobinEXE/Route1/releases/download/v1.2.0/Route-Pico-1.2.0-windows-x64-portable.zip) com a pasta do app |
| **Linux** (x86_64) | [`.tar.gz`](https://github.com/GoobinEXE/Route1/releases/download/v1.2.0/Route-Pico-1.2.0-linux-x86_64-installer.tar.gz) com script que cria o atalho `.desktop` | [`.tar.gz`](https://github.com/GoobinEXE/Route1/releases/download/v1.2.0/Route-Pico-1.2.0-linux-x86_64-portable.tar.gz) com a pasta do app |

**macOS.** O app é assinado com Developer ID e notarizado pela Apple. Na primeira abertura o macOS só pergunta se você quer abrir um app baixado da internet: confirme com **Abrir**.

**Windows.** Se o SmartScreen mostrar "O Windows protegeu o computador", clique em **Mais informações** e depois em **Executar assim mesmo**. A assinatura Authenticode do publicador **Dark Room** entra quando estiver configurada no processo de publicação ([detalhes](docs/WINDOWS_SIGNING.md)).

**Linux.** Descompacte e rode o executável da pasta, ou use o script da versão instalável para o app aparecer no menu de aplicativos.

<details>
<summary><b>Conferir a integridade do download</b></summary>

Cada release tem um `SHA256SUMS.txt` e attestation de proveniência do GitHub gerada pelo workflow a partir da tag:

```bash
shasum -a 256 -c SHA256SUMS.txt --ignore-missing   # macOS
sha256sum -c SHA256SUMS.txt --ignore-missing       # Linux
gh attestation verify <arquivo> --repo GoobinEXE/Route1
```

</details>

## Primeiros passos com o DSPico

Você precisa do cartucho, de um microSD (de 2 GB a 32 GB em FAT32 é o caso mais simples), de um leitor de cartão e de internet na primeira vez que o app baixar os arquivos oficiais. Depois disso eles ficam guardados no computador.

1. **Coloque o microSD no leitor** e abra o Route 1 Studio.
2. **Escolha o cartão** no seletor da barra de cima. Só aparecem cartões e pendrives removíveis; o disco do computador nunca entra na lista.
3. **Abra Começar aqui → Preparar ou atualizar DSPico.** Use **Preparar do zero** num cartão vazio (formata em FAT32 e instala o pacote) ou **Atualizar / gerenciar** num cartão que já tem o DSPico.
4. **Adicione jogos** em **DSPico · Biblioteca → Adicionar jogos**, com **Cada sistema na sua pasta** marcado. No fim aparece o resultado de cada arquivo.
5. **Confira as capas** na aba **Capas**: o app busca só as que têm par exato no catálogo e deixa sem capa o jogo que não tem.
6. **Ejete o cartão** pelo sistema, ponha no DSPico e ligue o console. O Pico Launcher abre com os seus jogos.

Da próxima vez, o Início mostra se o cartão está pronto, quantos jogos há em `Games/` e o espaço livre.

> [!CAUTION]
> Formatar apaga tudo o que estiver no cartão. No DSi, o Route 1 Studio grava só no cartão SD, mas o instalador do Unlaunch roda no console e escreve na memória interna (NAND), com risco real, ainda que pequeno, de brick. O assistente exige o backup `nand.bin` antes dessa etapa. Leia o [dsi.cfw.guide](https://dsi.cfw.guide/) antes de começar.

## O que cada bloco faz

O Início tem oito blocos em dois grupos. Cada um abre uma tela com **Voltar** e, quando há telas irmãs, abas logo abaixo do título.

| Bloco | Para que serve |
|-------|----------------|
| **Começar aqui** | Guia para iniciantes com os quatro cenários: DSPico, DSi, Emunand / SDNAND e flashcard R4. |
| **DSPico · Cartão** | Estado do pacote oficial, **Saúde do cartão**, **Atualizações e variantes Enhanced**, firmware do cartucho (RP2040 / `RPI-RP2`), reinstalação e manuais do LNH team. |
| **DSPico · Biblioteca** | Jogos por sistema ou por pasta, capas que faltam, estatísticas, capturas, banners de pasta e cheats (`usrcheat.dat`). Abrir a capa de um jogo mostra a prévia como no console, com capa e ícone. |
| **DSPico · Launcher** | `_pico/settings.json` com campos explicados, temas do Pico Launcher, associações de arquivo (qual emulador abre cada extensão), emuladores do guia do Pico Launcher e apps USB oficiais do LNH team. |
| **Emunand & SDNAND** | EmuNAND / DSiWare do DSPico (`biosnds7.rom` e `TWLFontTable.dat` do **seu** console) e hiyaCFW (SDNAND) no SD do DSi. |
| **DSi & TWiLight** | Softmod pelo SD lateral (Memory Pit, dumpTool com cópia verificada da NAND, TWiLight Menu++ e Unlaunch), identificação do DSi, biblioteca `roms/` e catálogo de apps homebrew. |
| **Flashcards R4** | Preparar ou atualizar o microSD de um R4 ou clone (kernel Wood R4 1.62 ou pasta local). Cada clone precisa do sistema do seu modelo. |
| **Manutenção** | Relatório só de leitura, backup do cartão, limpeza de metadados do macOS e formatação FAT32 com cluster de 32 KB. |

A barra de baixo tem **Início**, **Atividade** (registro das operações, que abre sozinho durante cópias e downloads) e **Configurações** (aparência, chave opcional do SteamGridDB e Sobre).

**Teclado:** setas movem a seleção, Enter abre, Esc ou Backspace voltam, e **Alt+1** a **Alt+8** vão direto para Início, Começar aqui, Cartão, Emunand, DSi, Flashcards, Manutenção e Configurações.

Enquanto o app grava no cartão, os outros botões de escrita ficam bloqueados e a janela não fecha, para que nenhum arquivo fique pela metade.

## Temas

<p align="center"><img src="docs/media/temas.webp" alt="Galeria do Início em oito variações: Dupla Tela, Câmera Dupla, Canais, Tablet de Sala, Cubo, Estéreo 3D, Híbrido e Híbrido no modo Noturno" width="100%"></p>

Os sete temas (Dupla Tela, Câmera Dupla, Canais, Tablet de Sala, Cubo, Estéreo 3D e Híbrido) mudam o arranjo do Início e o estilo de painéis, botões e seleção. Funções e controles são os mesmos em todos. Cada tema tem os modos **Original**, **Claro** (Catppuccin Latte), **Noturno** (Catppuccin Mocha) e **Sistema**, que acompanha o computador.

## Seus dados e privacidade

| O quê | Onde fica |
|-------|-----------|
| Arquivos oficiais baixados | `~/.route_1_kit_cache/` (reaproveitados só se o hash continuar batendo) |
| Cópias feitas antes de o RouteDex ou a Saúde do cartão removerem algo | `~/.route_1_kit_cache/routedex_backup/` |
| Backup da NAND do DSi | Pasta `NAND_…` na Área de Trabalho |
| Backup do cartão (Manutenção) | Pasta na Área de Trabalho |
| Saves copiados ao remover ou mover jogos | `Route1Kit_Saves` na Área de Trabalho (ou em Documentos) |
| Preferências e chave do SteamGridDB | `prefs.json` em `~/Library/Application Support/Route1Kit/` (macOS), `%LOCALAPPDATA%\Route1Kit\` (Windows) ou `~/.local/share/Route1Kit/` (Linux), legível só pela sua conta |

Algumas pastas mantêm o nome antigo (Route 1 Kit) para que quem atualizou não perca nada. O app não envia dados de uso, nomes de jogos nem informações do computador, e os registros da Atividade escondem o caminho da sua pasta pessoal.

O Route 1 Studio não vende, não indica e não baixa jogos nem BIOS. Ele organiza os arquivos que você mesmo coloca no cartão.

## Problemas comuns

<details>
<summary><b>O cartão não aparece no seletor</b></summary>

O app lista só unidades removíveis. Se o cartão aparece no Finder, no Explorador ou no gerenciador de arquivos do Linux, clique no botão de atualizar ao lado do seletor. Alguns leitores embutidos em notebooks são vistos como discos internos e não entram na lista; nesse caso use um leitor USB.
</details>

<details>
<summary><b>"Outra operação já está em andamento"</b></summary>

O app faz uma escrita no cartão de cada vez. Espere a barra de progresso terminar e tente de novo.
</details>

<details>
<summary><b>O DSPico liga, mas o menu não abre ou um jogo não abre</b></summary>

Abra **DSPico · Cartão**. Se faltar algum item, use **Instalar pacote oficial**; se houver arquivos de versões diferentes, a **Saúde do cartão** aponta quais são. Jogos de DSi e DSiWare podem precisar da Emunand, e jogos de outros consoles precisam do emulador instalado em **DSPico · Launcher**.
</details>

<details>
<summary><b>Aparecem itens começando com <code>._</code> no menu do console</b></summary>

São arquivos invisíveis criados pelo macOS. Use **Manutenção → Limpar metadados do sistema** antes de ejetar o cartão.
</details>

<details>
<summary><b>A capa de um jogo não foi encontrada</b></summary>

Clique na capa do jogo na Biblioteca e busque com outro nome (o título em inglês costuma funcionar) ou escolha uma imagem do computador. Para consoles antigos, uma chave do SteamGridDB em Configurações aumenta as chances.
</details>

<details>
<summary><b>O cartucho R4 não liga depois de preparar o cartão</b></summary>

Quase sempre é o sistema de outro modelo de R4. Confira o site impresso no cartucho, formate em FAT32 com cluster de 32 KB e refaça com o modelo certo.
</details>

**Onde pedir ajuda:** problemas do app vão para as [issues](https://github.com/GoobinEXE/Route1/issues) deste repositório; do DSPico em si, para os repositórios do [LNH team](https://github.com/LNH-team); das variantes Enhanced, para os do [rasalopa](https://github.com/rasalopa); do desbloqueio no console, para o [dsi.cfw.guide](https://dsi.cfw.guide/). Vulnerabilidades: siga o [`SECURITY.md`](SECURITY.md).

---

## Para desenvolvedores

Regras completas para quem altera o código ficam em [`AGENTS.md`](AGENTS.md) e em `.cursor/rules/`. O sistema visual está em [`DESIGN.md`](DESIGN.md) e o contexto do produto em [`PRODUCT.md`](PRODUCT.md).

### Rodar a partir do código-fonte

Requisitos: Python 3.10 ou mais recente; Node.js (via `npx`) para compilar o CSS; `make` e um compilador C para os testes do app do console. As dependências de execução (`pywebview==6.2.1`, `py7zr==1.1.3`) são instaladas com verificação de hash.

```bash
git clone https://github.com/GoobinEXE/Route1.git
cd Route1
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install --upgrade "pip>=26.2"
pip install --require-hashes -r requirements.lock.txt
pip install -r requirements-dev.txt   # testes
python app.py
```

Os scripts `start.command` (macOS), `start.bat` (Windows) e `start.sh` (Linux, depois de `chmod +x start.sh`) fazem a mesma instalação e abrem a janela.

| SO | Observações |
|----|-------------|
| **macOS** | Listagem e formatação por `diskutil`; limpeza com `dot_clean`. Só volumes USB/SD removíveis aparecem. |
| **Windows** | Formatar em FAT32 pode exigir executar como Administrador. A unidade do sistema nunca é listada. |
| **Linux** | Formatação por `mkfs.vfat` (pacote `dosfstools`). O pywebview usa GTK ou Qt; instale o backend da sua distribuição. |

Depois de mudar classes Tailwind no HTML ou no JS:

```bash
npx --yes tailwindcss@3.4.17 -i ./static/tailwind.input.css -o ./static/tailwind.css --minify
```

### Arquitetura

| Camada | Onde | Papel |
|--------|------|-------|
| Shell | [`app.py`](app.py) | Janela nativa pywebview, sem servidor HTTP. A classe `Api` é exposta ao JS via `js_api`. |
| Bridge | [`services/`](services/) | `FilePickerPort` (diálogos), `wizard_flow` (estados dos assistentes), `web_events` (eventos para a UI via `evaluate_js`). |
| UI | [`static/`](static/) | HTML, CSS e JS offline, sem CDN e sem `fetch` remoto. |
| Domínio | [`core/`](core/) | Discos, escrita verificada, exploits, TWiLight, DSPico, RouteDex, capas, cache e privacidade. |
| Console | [`nds/`](nds/), [`protocol/`](protocol/) | App `.nds` em C (libnds) e especificação do protocolo USB R1USB. |

O JS chama um método de `Api`, que roda numa thread não-daemon. Escritas no cartão passam por `_run_mount_op`, que adquire `OP_LOCK` com `blocking=False` e executa o preflight do volume dentro do lock. As respostas seguem `{success: bool, error?: str, ...}`, com caminhos redigidos por [`core/privacy.py`](core/privacy.py). Progresso e logs chegam por push (`R1K.events.dispatch`), sem polling, e a janela recusa fechar enquanto `OP_LOCK` estiver ocupado.

<details>
<summary><b>Mapa do repositório</b></summary>

| Caminho | Papel |
|---------|-------|
| `core/disks.py` | Listagem de volumes removíveis e formatação FAT32 |
| `core/sdio.py` | Preflight de escrita, `copy_verified`, sync de volume, `UndoStack` |
| `core/inspect_sd.py` | Inspeção do cartão para os assistentes, sob `OP_LOCK` |
| `core/exploits.py` | Passo 1 (Memory Pit + dumpTool) e Passo 2 (Unlaunch) |
| `core/hiya.py` | hiyaCFW (SDNAND) |
| `core/twilight.py` | TWiLight Menu++ e kernels R4 |
| `core/dspico.py` | Pacote DSPico, `Games/`, emunand, `settings.json`, firmware `RPI-RP2`, links oficiais |
| `core/dspico_emulators.py` | Catálogo e instalação de emuladores do Pico Launcher |
| `core/updates.py` | Verificação e instalação de atualizações (fixada, mais recente, Enhanced) |
| `core/upstreams.py` | Registro das cinco fontes oficiais |
| `core/picodex_rules.py` | Sistemas, pastas, destino da arte e correspondência de capas da PicoDex |
| `core/routedex.py` | `gamedata.json`, saúde do cartão, capturas, banners, fundos noturnos, cheats |
| `core/library_views.py` | Biblioteca por sistema, galeria, capas que faltam, estatísticas |
| `core/art_picker.py` | Janela de capa e ícone e banner de pasta |
| `core/loader_compat.py` | Compatibilidade por jogo: `aplist.bin`, `savelist.bin`, `patchlist.bin` |
| `core/artwork.py`, `core/pico_artwork.py`, `core/pico_bmp.py`, `core/steamgriddb.py` | Busca e conversão de capas e ícones |
| `core/rom_manager.py`, `core/rom_cleaner.py` | Importar, mover, remover e organizar jogos; saves |
| `core/homebrew_catalog.py`, `core/homebrew_install.py` | Catálogo e receitas de instalação de homebrew |
| `core/cleaner.py`, `core/sd_utils.py` | Backup do cartão, limpeza de metadados, relatório, cópia do `nand.bin` |
| `core/cache.py` | Downloads com SHA-256 fixado |
| `core/privacy.py` | Redação de caminhos e dados pessoais em logs e respostas |
| `static/js/shell.js` | Navegação: rotas por hash (`#dspico/cartao`), histórico, teclado |
| `tests/` | Suíte pytest, incluindo os testes em C de `nds/` e a conformidade do protocolo |
| `tools/` | Pins, sincronização de fontes, temas, ícones e scripts de release |
| `packaging/` | Spec do PyInstaller e script do Inno Setup |

A correspondência entre funções e telas está em [`docs/ui-parity.md`](docs/ui-parity.md).
</details>

### Fontes oficiais e verificação de arquivos

O pacote do DSPico e os dados da PicoDex vêm só destes cinco repositórios, registrados em [`core/upstreams.py`](core/upstreams.py) com versões e SHA-256 em [`core/data/upstreams.lock.json`](core/data/upstreams.lock.json):

| Fonte | Repositório | Uso no app |
|-------|-------------|------------|
| PicoDex | [rasalopa/picodex](https://github.com/rasalopa/picodex) | Regras de pastas e de arte, manifesto de versões do Pico Loader |
| Pico Launcher | [LNH-team/pico-launcher](https://github.com/LNH-team/pico-launcher) | `_picoboot.nds` oficial e temas incluídos |
| Pico Loader | [LNH-team/pico-loader](https://github.com/LNH-team/pico-loader) | `picoLoader7.bin`, `picoLoader9.bin`, `patchlist.bin` |
| Pico Launcher Enhanced | [rasalopa/pico-launcher-enhanced](https://github.com/rasalopa/pico-launcher-enhanced) | Variante opcional do launcher |
| Pico Loader Enhanced | [rasalopa/pico-loader](https://github.com/rasalopa/pico-loader) | Variante opcional do loader |

Os demais downloads (Memory Pit, dumpTool, Unlaunch, TWiLight Menu++, kernels, emuladores, apps USB, catálogo homebrew) ficam em [`core/cache.py`](core/cache.py), cada um com URL e SHA-256 fixados. **Verificar atualizações** compara a versão no cartão (identificada por hash), a fixada no app e a release mais recente do GitHub, e só grava se o digest publicado conferir.

```bash
python tools/sync_upstreams.py --check   # o que mudou nas cinco fontes
python tools/sync_upstreams.py --apply   # baixa, calcula SHA-256, atualiza o lock e o pico_manifest
python tools/update_pins.py --check      # downloads de core/cache.py
```

O workflow semanal [`upstreams.yml`](.github/workflows/upstreams.yml) roda o `--apply` e abre um PR. Pins e URLs dessas fontes nunca são editados à mão: [`tests/test_upstreams.py`](tests/test_upstreams.py) falha se um repositório, pin ou URL sair do registro.

As variantes **Enhanced** (licença Zlib) são escolha explícita no painel de atualizações, com aviso de fork não oficial. O launcher substitui só `/_picoboot.nds` e os temas do zip; o loader, só `picoLoader7.bin` e `picoLoader9.bin`. **Voltar ao oficial** fica sempre disponível.

<details>
<summary><b>Layout do microSD do DSPico</b></summary>

Segue o [GUIDE](https://github.com/LNH-team/dspico/blob/develop/GUIDE.md) e o [Usage do Pico Launcher](https://github.com/LNH-team/pico-launcher/blob/develop/docs/Usage.md); onde o app e a PicoDex fazem a mesma coisa, vale a regra da PicoDex.

```text
/
├── _picoboot.nds              Pico Launcher (oficial ou Enhanced)
├── _pico/
│   ├── picoLoader7.bin        Pico Loader (ARM7)
│   ├── picoLoader9.bin        Pico Loader (ARM9)
│   ├── patchlist.bin
│   ├── settings.json          configuração do launcher
│   ├── gamedata.json          dados do Enhanced: favoritos, tempo de jogo
│   ├── biosnds7.rom           BIOS ARM7 do DS, importada pelo usuário
│   ├── themes/                temas do Pico Launcher
│   ├── covers/{nds,gba,user}/ capas BMP 128×96, 8 bpp
│   ├── icons/{nds,gba,user}/  ícones BMP 32×32, 4 bpp
│   ├── banners/               banners de pasta
│   └── emulators/             emuladores .nds instalados pelo app
├── Games/
│   ├── nds/                   .nds, .dsi, .srl
│   ├── gba/  gb/  gen/  sms/  gg/  nes/  snes/  ws/  ngp/
│   └── <franquia>/            no arranjo por franquia
├── ROMs/                      ROMs retro e BIOS de emuladores (legado)
└── photo/  shared1/  shared2/0000/  sys/   emunand (sys/TWLFontTable.dat)
```

Pastas por sistema seguem [`core/picodex_rules.py`](core/picodex_rules.py): Game Boy e Game Boy Color dividem `gb/`, Mega Drive fica em `gen/`, WonderSwan e WonderSwan Color dividem `ws/`, Neo Geo Pocket e Pocket Color dividem `ngp/`, e `.dsi` vai para `nds/`. Uma capa nova vai para um só destino (`user/` se já existir lá, senão `nds/<CODE>.bmp` ou `gba/<CODE>.bmp` para jogos com game code utilizável). A conversão em [`core/pico_bmp.py`](core/pico_bmp.py) passa pelas mesmas regras de leitura do launcher antes de gravar.

O firmware do RP2040 não fica no microSD: é gravado no volume `RPI-RP2` que o cartucho expõe em modo BOOTSEL, e só a partir de um `.uf2` fixado de [LNH-team/dspico-firmware](https://github.com/LNH-team/dspico-firmware).
</details>

<details>
<summary><b>RouteDex e as regras da PicoDex</b></summary>

O RouteDex ([`core/routedex.py`](core/routedex.py), UI em [`static/js/routedex.js`](static/js/routedex.js)) é um port nativo das regras da PicoDex. O `_pico/gamedata.json` é lido e gravado preservando campos desconhecidos, e um arquivo que não faz parse nunca é sobrescrito. A saúde do cartão identifica o Pico Loader pelo `loaderReleases.json` mantido pela PicoDex e lê a versão da API do loader (u16 em `0x0A` do `picoLoader7.bin`). [`core/loader_compat.py`](core/loader_compat.py) porta `loaderlists.ts` para dizer o que o loader faz com cada jogo (anti-pirataria, save, patches). `pick_boxart` segue a PicoDex e acrescenta a região pelo game code e a exigência de palavras iguais ("Brain Age" não vira "Brain Voyage"). Tudo o que o RouteDex remove é copiado antes para `~/.route_1_kit_cache/routedex_backup/<data>_<rótulo>/`.
</details>

### Segurança e integridade das escritas

O app não escreve na NAND do DSi, mas um binário errado no cartão pode inutilizar o console, então escrita e formatação são tratadas como destrutivas:

- **Volumes aceitos:** toda operação revalida a montagem com `is_safe_mount_path` / `resolve_safe_drive`, e volumes internos são recusados mesmo que o caminho venha da UI.
- **Cópia verificada:** arquivos são escritos como `.partial`, sincronizados, têm o hash conferido e só então são promovidos com `os.replace`.
- **Transações:** etapas com várias escritas registram cada mudança num `UndoStack` e desfazem tudo em caso de falha, com sync após o rollback.
- **Bootloaders:** o cabeçalho NDS, incluindo CRC, é validado antes de gravar qualquer `.nds` de inicialização.
- **Subprocessos e entradas:** chamadas a `diskutil` e `mkfs.vfat` usam lista de argumentos e `timeout=`; caminhos passam por `_as_path_str`, booleanos por `_as_bool`, e HTML dinâmico usa `escapeHtml` ou `textContent`.

### Testes, CI e release

```bash
pytest -q          # domínio, bridge, temas (WCAG AA), fontes oficiais, testes C de nds/ e protocolo
```

O [`ci.yml`](.github/workflows/ci.yml) roda o pytest em Ubuntu, macOS e Windows com Python 3.10 e 3.12. Antes de uma release, siga [`docs/SMOKE_TEST.md`](docs/SMOKE_TEST.md).

```bash
pip install "pyinstaller>=6.11,<7"
./tools/build_macos_release.sh     # ZIP portátil + DMG (assinatura e notarização)
./tools/build_linux_release.sh     # tar.gz portátil + tar.gz com atalho .desktop
./tools/build_windows_release.sh   # ZIP + setup.exe (Inno Setup 6)
```

A versão vem só de `core/__init__.py`. Tags `v*` disparam o [`release.yml`](.github/workflows/release.yml), que gera os pacotes dos três sistemas e publica na Release. Assinatura: [`docs/MACOS_SIGNING.md`](docs/MACOS_SIGNING.md) (Developer ID e `notarytool`; `ROUTE_PICO_REQUIRE_SIGNING=1` faz o build falhar sem notarização) e [`docs/WINDOWS_SIGNING.md`](docs/WINDOWS_SIGNING.md) (Authenticode via Azure Artifact Signing). Mudanças visíveis para o usuário entram no [`CHANGELOG.md`](CHANGELOG.md), que alimenta a seção Sobre do app.

### App do console (`nds/`) e protocolo R1USB

[`nds/`](nds/) é um gerenciador de arquivos do microSD em C com libnds, aberto pelo Pico Launcher. Ele protege `_picoboot.nds` e `_pico/` com confirmação forte, aceita uma escrita por vez, valida caminhos com um só helper (`r1_path_is_safe`) e só promove um arquivo recebido depois de conferir o hash. As próximas fases ligam o console ao desktop pelo USB do DSPico; a especificação está em [`protocol/R1USB.md`](protocol/R1USB.md) e [`protocol/messages.json`](protocol/messages.json), e o plano em [`docs/console/`](docs/console/). O `.nds` ainda não foi validado em hardware.

```bash
make -C nds test   # testes do núcleo em C no computador
make -C nds nds    # gera o .nds (devkitPro com DEVKITPRO exportado, libnds e libfat)
```

### Contribuir

Antes de abrir um PR, leia o checklist do [`AGENTS.md`](AGENTS.md): timeouts em subprocessos, escritas só sob `OP_LOCK`, tipagem de entradas da UI, redação de caminhos, limpeza de `.partial`, verificação antes de substituir e escape contra XSS. Textos de interface e documentação ficam em português do Brasil; dependências novas exigem atualizar `requirements.txt` e `requirements.lock.txt` com hashes. Ficam fora do escopo: loja ou agregador de ROMs, fontes pré-definidas de jogos comerciais, download de BIOS proprietária, escrita na NAND do DSi e telemetria.

---

## Aviso legal, licenças e créditos

**Sem garantia.** Este software é oferecido "como está", sem garantias de qualquer tipo, expressas ou implícitas. Na máxima extensão permitida pela lei, os autores não respondem por danos (perda de dados, dano a hardware, console inutilizável e outros) decorrentes do uso do Route 1 Studio. Ao usar o app, você assume a responsabilidade pelas operações no cartão e pelo que executar no console depois, incluindo o Unlaunch.

**Jogos e arquivos de sistema.** O app não fornece jogos, ROMs, BIOS nem dumps protegidos por direitos autorais. Cabe a você ter o direito legal de possuir e usar o conteúdo que coloca no cartão.

**Marcas.** O Route 1 Studio não é afiliado, endossado nem patrocinado pela Nintendo Co., Ltd. Nintendo, DS, DSi e marcas relacionadas pertencem aos seus titulares. Nomes de flashcards (DSPico, R4 e outros) e de projetos homebrew aparecem só para identificação.

**Licença.** O código-fonte está sob a [GNU General Public License v3.0](LICENSE). Os arquivos que o app baixa (Pico Launcher, Pico Loader, variantes Enhanced, Memory Pit, dumpTool, Unlaunch, TWiLight Menu++, emuladores, apps homebrew) mantêm as licenças dos projetos originais. O SHA-256 fixado garante a integridade do arquivo, e não a ausência de risco.

**Créditos.**

- **DSPico, Pico Launcher e Pico Loader:** [LNH team](https://github.com/LNH-team).
- **PicoDex, Pico Launcher Enhanced e Pico Loader Enhanced:** [rasalopa](https://github.com/rasalopa). O RouteDex é um port das regras da PicoDex (MIT); as variantes Enhanced usam licença Zlib.
- **Fontes Geist e IBM Plex Mono:** SIL Open Font License ([avisos](docs/licenses/)).
- **Paletas Claro e Noturno:** [Catppuccin](https://github.com/catppuccin/catppuccin) (MIT).
- **Guia de emuladores do Pico Launcher:** Sanrax ([flashcart-guides](https://sanrax.github.io/flashcart-guides/tutorials/emulators-pico/)).
- **Guia de desbloqueio do DSi:** comunidade do [dsi.cfw.guide](https://dsi.cfw.guide/).

Os avisos de licença completos estão em [`docs/licenses/`](docs/licenses/).
