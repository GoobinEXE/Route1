# Changelog

Todas as mudanças notáveis deste projeto são documentadas neste arquivo.

O formato se inspira em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/),
e este projeto adere a [Versionamento Semântico](https://semver.org/lang/pt-BR/).

**Notas para usuários:** linguagem simples; **dizer o quê**, sem explicar o funcionamento.
Aparecem na aba **Sobre**. Build, CI, código, README e docs do Git ficam em **Desenvolvimento**.

## [Unreleased]

## [1.3.0] — 2026-12-31

### Adicionado

- **DSi · Cartão SD**: o desbloqueio do DSi virou uma lista de etapas em ordem. O app lê o cartão, marca o que já foi feito e abre a próxima. O hiyaCFW fica na mesma tela
- **EmuNAND / DSiWare** agora é uma aba do DSPico, ao lado de Launcher & Extras
- **Aviso de cartão trocado**: o app diz de que aparelho é o cartão, avisa quando a tela aberta é de outro e pede confirmação antes de gravar
- **Ejetar** na barra de cima, em qualquer tela
- **Nintendo 3DS**: bloco novo no Início para desbloquear o console pelo cartão SD, com o método indicado para o modelo e a versão, os arquivos copiados para o cartão, a instalação do Luma3DS e a finalização. Ainda não foi testado em um console real
- **Manutenção do 3DS desbloqueado**: atualize o Luma3DS e o GodMode9, copie seus `.cia` e `.3dsx`, instale o TWiLight Menu++ e guarde no computador a pasta Nintendo 3DS e as capturas em PNG. Ainda não foi testado em um console real
- **Formatar para o 3DS**: escolha o uso do cartão em Manutenção e o app usa o cluster de 64 KB nos cartões de 128 GB ou mais
- **Backups do 3DS** copiados para o computador e conferidos arquivo por arquivo, sem apagar nada do cartão
- **Firmware híbrido do DSPico** para o ntrboot: o app baixa do autor depois que você confirma, ou usa o `.uf2` que você já tem, e só grava os que reconhece. É um firmware não oficial
- **Versão mais recente automática**: TWiLight Menu++, AKMenu-Next, nds-bootstrap, hiyaCFW, Pico Launcher, Pico Loader, emuladores, apps homebrew, Luma3DS, GodMode9 e TWiLight Menu++ para 3DS são baixados na versão mais nova que passar na conferência. Sem internet, o app usa a última versão que já conferiu
- **Downloads** em Configurações: veja a versão em uso e a publicada de cada componente, ou escolha receber só as versões conferidas pelo projeto
- **Jogos da pasta ou NAS**: escolha uma pasta do computador ou de um NAS já conectado, procure, marque os jogos e copie para o cartão, no DSPico e no TWiLight
- **Conectar NAS**: leia os jogos do seu NAS por WebDAV, sem precisar montar a pasta no sistema. Só aceita `https://` na rede local ou por VPN, e a senha não é salva
- **Retomada**: uma cópia da pasta ou do NAS que foi interrompida continua de onde parou. Se o jogo mudou na origem, ela recomeça do zero
- **Cópias guardadas**: os jogos lidos do NAS ficam no computador até o limite que você escolher (4 GB de início) e não são baixados de novo
- **Aplicar patch**: escolha a sua cópia do jogo e um patch xdelta3 ou BPS, e o app cria um arquivo novo sem alterar o original. Patch que não corresponde ao jogo é recusado; quando o patch não traz verificação, o app avisa
- **Emunand e SDNAND no guia**: os dois processos agora têm passo a passo próprio em Começar aqui, da conferência do cartão até a configuração no console
- **EmuNAND do DSPico a partir do `nand.bin`**: o app encontra a cópia da memória do seu DSi, tira dela os arquivos que o Pico Loader pede e grava no microSD
- **Busca do `nand.bin`** no cartão, na Área de Trabalho, em Downloads e em Documentos, com a opção de escolher o arquivo
- **Ejetar cartão** no guia, antes de cada etapa no console
- **dumpTool pelo guia**: se faltar a cópia da memória, um botão coloca o programa no cartão e o guia mostra o que fazer no DSi
- **Atalhos**: Alt+4 abre DSi · Cartão SD, Alt+5 abre DSi · Biblioteca e Alt+9 abre o Nintendo 3DS
- Créditos dos projetos usados no desbloqueio do 3DS em Sobre

### Corrigido

- O SNEmulDS 0.6d volta a ser instalado
- Um pacote antigo guardado no computador não é mais instalado no lugar da versão nova
- Listas longas de jogos e a grade virtualizada mantêm a exibição atualizada ao rolar ou trocar de aba
- Substituir um jogo por outra versão no DSPico ou no TWiLight preserva os saves existentes no cartão
- Saves na subpasta `saves/` ao lado de cada jogo no TWiLight Menu++ passam a ser reconhecidos, copiados e removidos junto com o jogo
- A busca de capas e o pareamento entre jogos e saves usam os identificadores do GameTDB em ordem consistente
- Traduções, hacks e versões modificadas não são mais tratados como cópia idêntica de outro jogo na verificação de duplicatas
- A janela de conflitos ao importar jogos permite escolher corretamente entre substituir, manter ambos ou pular cada item
- Quando uma cópia ou substituição falha, apenas o item afetado é desfeito para manter o restante do lote íntegro
- **Cancelar** agora interrompe a importação desde a preparação e a extração de compactados. O jogo em andamento é descartado e os que já terminaram ficam no cartão
- O suporte a arquivos `.rar` foi removido, e arquivos compactados acima do limite de segurança são recusados na importação
- A importação de cheats (`usrcheat.dat`) no RouteDex e no TWiLight passa a gravar com verificação e cópia de segurança
- Atualizar o TWiLight Menu++ no cartão não deixa mais o `dumpTool` no lugar da inicialização do console
- O arquivo `hiya.dsi` do hiyaCFW e as pastas do Nintendo 3DS ficam protegidos contra limpeza e organização de outros modos
- No Windows, o RouteDex passa a aceitar normalmente cartões montados na raiz da unidade (como `E:\`)
- Instalar ou atualizar emuladores do DSPico preserva os arquivos de configuração já ajustados pelo usuário
- A conferência do backup da NAND aceita o `nand.bin.sha1` do dumpTool com ou sem o rodapé No$GBA e avisa quando o arquivo não confere
- A limpeza de metadados do macOS mantém as pastas de lixeira `.Trash` e `.Trashes` intactas
- O Início integra os atalhos e a leitura de cartão do Nintendo 3DS e do TWiLight Menu++, e a tela de atualizações do DSPico traz o atalho para voltar às versões oficiais
- Os registros de atividade não mostram mais o servidor, o usuário nem a pasta compartilhada de um NAS
- A gravação do firmware do DSPico não informa mais sucesso quando o cartucho se desconecta antes do fim
- **Formatar** confere se o cartão ainda é o mesmo logo antes de apagar, e um cartão com o sistema de arquivos danificado já pode ser formatado
- No macOS, a janela do Terminal não formata mais o cartão depois que o app desistiu de esperar a senha
- Os modos DSPico, DSi, hiyaCFW e flashcard recusam o cartão SD de um 3DS desbloqueado, e Organizar DSPico não move mais as pastas dele
- Formatar um cartão com dados de 3DS mostra um aviso sobre os saves e os backups do console
- Quando uma instalação falha e algum arquivo não volta ao lugar, a mensagem diz qual é e onde está o original
- Importar um tema do Pico Launcher devolve o tema anterior se a gravação falhar no fim
- **Verificar cartão** no guia agora responde a cada clique, com o resultado, a hora e o que falta fazer. Antes, quando nada mudava ou o mesmo erro se repetia, o botão parecia não funcionar
- O guia do DSi ajuda quando a Câmera mostra um erro ou o exploit não abre: troca o arquivo para a outra versão da Câmera com um clique, prepara outro cartão ou mostra o caminho pelo Navegador do DSi
- A etapa do hiyaCFW explica quando a gravação está bloqueada por falta do `nand.bin` e leva ao passo que faz a cópia
- No macOS, o app espera o cartão terminar de gravar antes de informar sucesso. Antes, um cartão retirado sem ejetar podia voltar com os arquivos antigos
- O guia reconhece um cartão conectado depois e avisa quando o cartão selecionado mudou
- A EmuNAND do DSPico não cria mais `shared2/0000` como pasta: no DSi, esse item é um arquivo
- A importação da BIOS do DS recusa arquivos de tamanho errado e a BIOS do DSi ou do Game Boy Advance
- O guia do DSi mostra como iniciar pelo cartão logo depois de instalar o hiyaCFW
- O assistente não repete mais a leitura do cartão sem parar quando ela falha
- Clicar em **Cancelar** depois que a operação terminou não cancela mais a operação seguinte
- No Windows, um leitor sem cartão não aparece mais na lista como cartão de 0 GB
- Os botões que uma etapa bloqueia continuam bloqueados quando outra operação termina, e o Tab não sai mais das janelas abertas
- O guia de flashcard pergunta se o cartucho é Galaxy Eagle i ou R4 antes de gravar
- A versão da Câmera do DSi precisa ser escolhida; antes, uma opção já vinha marcada
- Abrir a biblioteca ou o relatório não cria mais pastas nem arquivos de teste no cartão
- O preparo do DSi, do DSPico e dos flashcards recusa um cartão que não esteja em FAT32
- Guardar o `nand.bin` avisa quando falta o arquivo que permite conferir a cópia
- O hiyaCFW usa os arquivos da região do console e remove os da versão anterior ao atualizar
- A EmuNAND confere no cartão os arquivos que acabou de gravar
- O kernel de R4 leva as pastas de sistema de mais modelos e mantém a configuração do SNEmulDS
- Cheats do TWiLight aceitam um arquivo escolhido por você, também em `.7z`
- No Windows, a consulta de versões não falha mais quando duas leituras coincidem
- O canal **Só versões conferidas** vale também para as atualizações do DSPico
- Se a instalação de um app homebrew falha, os arquivos anteriores voltam ao lugar
- Textos de progresso, erros, catálogo de emuladores, dicas de homebrew e documentação foram padronizados para português do Brasil

### Desenvolvimento

- Sem os secrets da Apple, a tag cria a release como rascunho, à espera do app do macOS assinado num Mac
- `core/card_state.py` e `Api.inspect_card` classificam o cartão em um só lugar; `shell.js` redireciona os endereços das telas antigas
- `static/js/card-actions.js` reúne as peças que o guia e as telas repetiam, e `static/js/dsi-trail.js` desenha as etapas do DSi
- 23 URLs de reserva apontam para o commit em vez da branch, com o mesmo SHA-256
- `core/latest.py` resolve as versões, valida o conteúdo de cada pacote e registra os hashes aceitos; `core/updates.py` usa o mesmo caminho e perdeu o cliente HTTP próprio
- Pins de reserva atualizados: TWiLight Menu++ 27.25.1, GodMode9i 3.10.0, Rocket Video Player 2.3.1, FastVideoDS 2.5, StellaDS 8.5, A5200DS 4.0, A7800DS 5.3, S8DS 1.1.9, NitroGrafx 0.9.2, ColecoDS 11.2 e NINTV-DS 6.4
- O `ndstool.exe` do pacote do hiyaCFW só é executado com o hash fixo
- `core/host_library.py` lê a pasta em uma thread separada, fora do `OP_LOCK`, e entrega um lote à importação que já existia
- `core/library_store.py` guarda blocos conferidos por SHA-256 e apaga primeiro as cópias usadas há mais tempo; `core/webdav.py` usa só a biblioteca padrão do Python
- `core/rom_patch.py` lê BPS em Python e roda o xdelta3 3.3.0 oficial, fixado por SHA-256, em processo separado
- `core/n3ds_maintenance.py` cuida do 3DS já desbloqueado; chaves novas `n3ds_godmode9` e `twilight_3ds_7z`
- `tools/watch_downloads.py` e o workflow semanal `downloads-watch.yml` avisam em uma issue quando um pin fica atrás ou um arquivo fixo muda na origem
- `core/dspico_uf2.py` valida o UF2 bloco a bloco e concentra a gravação no `RPI-RP2`, também usada por `flash_dspico_firmware`
- Volumes de RP2350 são recusados pelo `Board-ID` do `INFO_UF2.TXT`
- `UndoStack.rollback()` devolve as falhas e mantém o `.bak` que não voltou; `rollback_error()` monta a mensagem usada por todos os modos
- `core/disks.py` identifica o volume (`volume_identity`) nos três sistemas; `core/n3ds_card.py` reúne os nomes que só existem no cartão do 3DS
- `core/rom_manager.py`, `core/rom_cleaner.py` e `core/dspico.py`: saves preservados na substituição, suporte à subpasta `<pasta>/saves/` no TWiLight, tabela GameTDB e pareamento determinístico de saves, diferenciação entre duplicatas e traduções/hacks, rollback por arquivo/item e proteção de `hiya.dsi` e das pastas do 3DS
- `core/exploits.py`: `update_twilight_sd` estaciona o `dumpTool` da raiz antes de atualizar o TWiLight Menu++ no cartão com rollback seguro
- `core/routedex.py`: `resolve_card_path` usa `os.path.commonpath` para aceitar unidades raiz no Windows como `E:\`
- `core/dspico_emulators.py`: instalação preserva configurações ajustadas pelo usuário e remove `*.rar` das máscaras do seletor
- `core/archive_roms.py`: suporte a `.rar` removido, limite anti-zip-bomb aplicado na extração e cancelamento ativo por arquivo e membro
- `core/sd_utils.py`: `_nand_sha1_matches` aceita o digest com ou sem o rodapé No$GBA, e `copy_nand_backup` retorna falha em divergência
- `core/cleaner.py`: `clean_macos_metadata` preserva `.Trash` e `.Trashes` e corrige concordância de contagem
- `static/`: correções no modal de conflitos de importação, na grade virtualizada (`virtual-grid`), na integração de 3DS e TWiLight no Início, no atalho de volta ao firmware oficial e na importação de cheats
- `.github/workflows/release.yml`: job `test` obrigatório antes do `build`, `persist-credentials: false` nos checkouts, `pyinstaller==6.19.0` e exigência dos 6 artefatos completos para publicar a release
- As conferências de escrita releem a mídia em vez do cache do sistema, e as cópias grandes podem ser canceladas no meio
- `core/cache.py` só segue redirecionamento `https`, e `core/latest.py` revalida os pacotes guardados quando a regra de validação muda
- Revisão de mensagens PT-BR em `core/`, `CHANGELOG.md`, `README.md`, `docs/SMOKE_TEST.md` e `docs/ui-parity.md`
- Os testes passaram de 880 para mais de 1.300, com as telas novas exercitadas em Node e o roteiro de formatação do macOS executado com comandos simulados

## [1.2.0] — 2026-12-10

### Adicionado

- **Tudo o que a PicoDex faz, dentro do Route Pico** (RouteDex): biblioteca por sistema com quantas capas cada um tem, galeria de capas com busca e filtros, estatísticas com as capas (mais jogados, recentes, favoritos) e a ficha de cada jogo de DS com o que o Pico Loader faz ao abri-lo (correção anti-pirataria, save, patches)
- **Nova janela de capa e ícone**: mostra o jogo como no console (capa em cima, linha da lista com os vizinhos embaixo), busca instantânea no catálogo de capas com a da região do jogo sugerida, e ícone de quatro fontes: gerado da capa, o do próprio jogo, SteamGridDB e logos do catálogo libretro
- **Novo editor de banner de pasta**, com prévia, busca de ícones e avisos de pasta dividida e do launcher v1.3.0
- **Capas que faltam**: lista os jogos sem capa e busca só as certas; um jogo sem par exato fica sem capa em vez de ganhar a de outro
- **Associações de arquivo** em Launcher: qual emulador abre cada extensão, sem editar o settings.json à mão
- **Importar por sistema**: cada ROM vai para a pasta do seu sistema, ganha a capa na hora e o resultado de cada arquivo aparece no fim
- A Saúde do cartão mostra as capas e ícones que o launcher não consegue mostrar, limpa o lixo do macOS ali mesmo e diz o que o Pico Loader instalado sabe fazer
- O app lembra o último cartão aberto
- **Temas novos**: Dupla Tela, Câmera Dupla, Canais, Tablet de Sala, Cubo, Estéreo 3D e Híbrido, inspirados em menus de consoles, cada um com paleta original e modos Claro (Catppuccin Latte), Noturno (Catppuccin Mocha) ou Sistema. Cada tema arruma o Início do seu jeito: duas telas com cantos azuis, fileira de ícones com balão, grade de canais com barra curva e relógio, grade de vidro com bloco ciano, painéis violeta com barra dourada, bandeja de blocos com cantos menta, ou fileira de blocos com doca redonda
- **Início** com o estado do microSD, o próximo passo (preparar, adicionar jogos, ver jogos) com um botão, dez blocos com ícones coloridos e selos, hora e medidor de espaço na barra de cima
- **Funções reunidas**: a saúde do cartão foi para a tela Cartão; as Apps homebrew entraram na Biblioteca TWiLight; o assistente se dividiu entre Softmod DSi (SD lateral) e Flashcards R4/GEi (cartucho); o pacote DSPico ficou só no Cartão, com o caminho «Começar do zero»; Configurações fica só na barra de baixo
- **Telas mais curtas**: cada tela abre com uma ação principal, e o que é raro (atualizações, reinstalação, manuais, organizar pastas, Sobre) fica em seções recolhíveis; Jogos abre pela biblioteca; Emuladores tem a barra «Instalar selecionados» fixa embaixo
- **Fonte Geist** em toda a interface (cantos retos, no lugar da Nunito arredondada) e **ícones sólidos** de cantos retos nos blocos, abas e barras
- **Ícone novo do programa**: a framboesa do DSPico (logo do LNH team, CC BY-SA 4.0) com a seta de rota, no lugar do antigo "1" do Route 1 Kit
- Interface mais limpa: títulos de seção em frase normal, ícones desenhados em vez de emojis no estado do microSD e no RouteDex, objetivos do assistente em lista, grafia atual (atualizar, selecionar, ativo)
- Textos em português do Brasil em todo o app e no app do console: arquivo, console, tela, Configurações, Baixar, Salvar
- **Fontes oficiais**: PicoDex, Pico Launcher, Pico Loader e as duas variantes Enhanced em um registro único, com versões fixadas, verificação semanal e PR automático; os dados da PicoDex podem ser atualizados em Verificar atualizações
- **RouteDex** (DSPico → RouteDex): favoritos, concluídos, partidas e tempo de jogo do Pico Launcher Enhanced, com edição à mão
- **Saúde do cartão**: versão do Pico Loader e do launcher, arquivos ausentes ou de releases misturadas, saves sem jogo ou duplicados, capas órfãs e lixo do macOS (com cópia no computador antes de remover)
- **Capturas** do Enhanced com as duas telas juntas, para salvar em PNG ou apagar
- **Banners e capas de pasta**, **fundos noturnos** dos temas e **importar cheats** (`usrcheat.dat`)
- **Pico Launcher Enhanced / Pico Loader Enhanced** como opção recomendada em Verificar Atualizações, com aviso de versão não oficial e «Voltar ao oficial»

### Alterado

- O RouteDex reúne todas as abas da PicoDex, na mesma ordem: Biblioteca, Capas, Estatísticas, Associações, Capturas e Saúde do cartão, mais Pastas e Cheats. A aba Biblioteca sempre volta à visão por sistema
- Capas mais nítidas: a imagem é reduzida com suavização e preenche a área da capa, como as capas da comunidade
- A capa sugerida respeita a região do jogo de DS (EUA, Europa, Japão) e a etiqueta de região do nome do arquivo
- A busca de capas em lote não troca mais o ícone dos jogos de DS pela capa encolhida
- As pastas que o macOS recria (como a lixeira do cartão) não são mais apagadas como lixo
- **Novo nome: Route 1 Studio** (antes Route Pico e Route 1 Kit). O app continua focado no cartucho DSPico, e o Início ganhou blocos próprios para Começar aqui (guia para iniciantes), Emunand & SDNAND, DSi & TWiLight, Flashcards R4 e Manutenção
- **Navegação de console**: o app abre num Início com blocos para cada tarefa, como o menu de um console; cada bloco abre uma tela com Voltar, e embaixo ficam a barra de ícones (Início, Atividade, Configurações). Setas movem a seleção, Enter abre, Esc volta. Utilidades deixa de existir (cada função foi para o lugar dela), o cartão é escolhido só na barra de cima e a gaveta Atividade abre sozinha durante operações
- **Regras da PicoDex primeiro**: capas escolhidas no catálogo libretro-thumbnails como na PicoDex (antes de SteamGridDB e GameTDB), cada capa/ícone gravado em um só destino, pastas `Games/` por sistema iguais às da PicoDex (GB e GBC em `gb/`, Mega Drive em `gen/`, `.dsi` em `nds/`) e versão do Pico Loader identificada pelo manifesto da PicoDex
- **Pico Loader 1.7.1** no pacote oficial; a atualização do loader passa a copiar também `patchlist.bin`
- O pacote do flashcard GEi (kernel e MoonShell do fabricante) não vem mais com o app: baixe o pacote oficial e deixe a pasta `GEiv4.2_EN` em Downloads; o assistente mostra onde

### Corrigido

- O Route Pico não grava mais por cima de um settings.json corrompido, o que apagava as associações de arquivo
- "Brain Age" e outros nomes curtos não recebem mais a capa de outro jogo parecido
- Campos de texto não mostram mais a seta de lista
- O app no macOS passa a ser assinado e notarizado pela Apple: abre sem o aviso de desenvolvedor não identificado
- A tela Cartão não mostra mais «Outra operação já está em andamento» ao abrir enquanto o Início ainda verifica o cartão
- A gaveta Atividade não abre mais por cima da lista de atualizações, e as colunas da lista ficaram alinhadas
- A Biblioteca TWiLight acompanha o cartão escolhido na barra de cima
- No macOS, imagens de disco montadas (como o DMG do instalador) não aparecem mais na lista de cartões
- Temas do Pico Launcher instalados no cartão (Win95, PiCardboard, Nitro Menu e o raspberry incluído) voltam a aparecer em Launcher → Temas e podem ser escolhidos

### Segurança

- **Organizar pastas DSPico não apaga mais nada**: o que é de outros sistemas (TWiLight, MoonShell, kernels de flashcard) vai para a pasta `_r1_quarentena/` no próprio cartão, e fotos (`DCIM`), dumps da NAND (`DT…/nand.bin`) e a SDNAND (`title`, `ticket`, `private`) nunca são tocados
- Substituir um jogo na importação só apaga o antigo depois que a cópia nova terminou
- A cópia do dump da NAND para o computador é verificada por SHA-256 e comparada com o `nand.bin.sha1` do dumpTool
- No macOS, o app recusa formatar um disco com mais de uma partição ou maior que o limite, porque a formatação apaga o disco inteiro
- Um código de jogo malformado no cabeçalho de uma ROM não consegue mais gravar a capa fora da pasta `_pico/`
- A chave do SteamGridDB e as preferências ficam num arquivo que só a sua conta do computador pode ler
- A chave do SteamGridDB só é enviada ao próprio SteamGridDB, mesmo que o servidor redirecione o pedido
- O firmware do DSPico só é gravado a partir da versão verificada pelo app; versões mais novas sem verificação não são mais aceitas
- Se uma instalação do hiyaCFW for interrompida, a cópia temporária do nand.bin é apagada do computador na próxima instalação
- Capas e ícones com imagem malformada não travam mais o app nem ocupam memória demais
- Mensagens de erro não mostram mais o caminho da sua pasta de usuário
- Cada release traz `SHA256SUMS.txt` e attestation de proveniência do GitHub para conferir os arquivos baixados

### Desenvolvimento

- Segurança da cadeia de build: actions do GitHub fixadas por commit SHA, `permissions` mínimas por job (CI só leitura), `persist-credentials: false` no checkout, `SHA256SUMS.txt` + `actions/attest-build-provenance` no workflow de release
- `requirements.lock.txt`: Brotli 1.2.1 (corrige PYSEC-2026-4322, escrita fora dos limites ao abrir `.7z` com Brotli)
- `tests/test_repo_hygiene.py` reprova o CI se um arquivo versionado trouxer token, chave privada, e-mail pessoal, caminho de home real ou tipo proibido (`.log`, `.env`, `.p12`, `nand.bin`…); `.gitignore` cobre logs, chaves, `graphify-out/` e `.impeccable/review/`
- `organize_dspico_sd` move para `_r1_quarentena/<data>/` (rename no mesmo volume) em vez de `rmtree`, com `_is_protected_root_entry`; import com substituição copia antes de remover; `copy_nand_backup` usa `copy_verified`; `_macos_whole_disk_refusal` antes de `partitionDisk`; `is_usable_game_code` recusa `/ \ : . * ? " < > |`
- `nds/`: `r1_path_normalize` recusa caminho maior que `R1_PATH_MAX` em vez de truncar; `r1_path_is_safe` recusa `..` com pontos/espaços no fim e qualquer `:`; `r1_protect_is_critical` cobre o alias 8.3 `_PICOB~1.NDS`
- `prefs.json` gravado 0600 e pasta de dados 0700 (POSIX); API do SteamGridDB recusa redirect para outro host; `decode_png_rgba` limita a descompressão ao tamanho declarado; downloads pinados com teto de 512 MiB; CSP sem `s3.amazonaws.com` inteiro, com `object-src`, `base-uri` e `form-action` fechados; links externos dos cards sem JS inline
- `core/loader_compat.py`, `core/art_picker.py`, `core/library_views.py`, `static/js/picodex-ui.js`, `static/picodex.css`; catálogo libretro com logos na mesma chamada da API; `validate_launcher_cover_bmp` / `validate_launcher_icon_bmp`; gravação de arte com verify-before-replace
- RouteDex baseado no PicoDex de rasalopa (MIT); licenças em `docs/licenses/`
- `tools/gen_pico_manifest.py` gera `core/data/pico_manifest.json`; pins `pico_launcher_enhanced` / `pico_loader_enhanced_dspico`
- Repositório Route1-DSi integrado: app do console em `nds/`, spec R1USB unificada em `protocol/R1USB.md`, plano e manuais em `docs/console/`; testes C e de conformidade do protocolo rodam no `pytest`
- Artefatos de build renomeados para `RoutePico` (AppId Windows e bundle id macOS mantidos para atualizar instalações existentes)
- Versão única em `core/__init__.py`: o Info.plist do macOS e o instalador Windows leem dali
- macOS: assinatura Developer ID com hardened runtime, notarização e staple no `tools/build_macos_release.sh` e no workflow de release (ver `docs/MACOS_SIGNING.md`)
- Testes isolados das preferências reais do usuário e da chave SteamGridDB do ambiente
- App leva `LICENSE` e `docs/licenses/` (inclui `THIRD_PARTY_NOTICES.txt`, gerado por `tools/gen_third_party_notices.py` em cada build, e `IBM-Plex-OFL.txt`)
- `vendor/GEiv4.2_EN` saiu do repositório e do pacote (sem licença de redistribuição)
- CI: testes C do app do console compilam no Linux (`-D_DEFAULT_SOURCE`) e são pulados no Windows; `expand_user_path` normaliza separadores; testes isolados de `HOME`/`USERPROFILE` e sem espera fixa em `web_events`

## [1.1.0] — 2026-10-11

### Alterado

- **UI redesenhada (pywebview + Tailwind)**: sidebar com DSPico e Softmod em destaque; GEi/R4 despromovidos; shell em `static/` + `services/FilePickerPort` / `web_events`

### Adicionado

- **Verificar Atualizações** (ecossistema DSPico): canal pinado e opt-in «mais recente» LNH com verificação por digest
- Área **Utilidades**: Emuladores, Apps (incl. DSPico USB), Capas/Ícones, Temas Pico Launcher

### Adicionado

- **Capas e ícones no DSPico**: pesquisa online (SteamGridDB + GameTDB + Libretro), opções semelhantes / campo de pesquisa, escolha manual PNG/BMP; grava BMP Pico Launcher em `/_pico/covers/` e `/_pico/icons/`
- **SteamGridDB**: fonte principal de capas/ícones (TWiLight e DSPico); chave API em Configurações (ou env `STEAMGRIDDB_API_KEY`); fallback GameTDB / Libretro
- Modo de topo **DSPico**: estado do microSD, instalar pacote oficial LNH, jogos em `Games/`, emunand, `settings.json` e firmware UF2 (só releases `LNH-team`)
- **Emuladores** no modo DSPico: seleção múltipla (GBARunner3/2, GameYob, nesDS, Atari, Sega, NGP, TurboGrafx, Coleco, Intellivision, SNEmulDS, jEnesisDS, NeoDS); instala em `/_pico/emulators/` ou `/Emulators/`, cria `/ROMs/…` e configura `fileAssociations` (SHA-256 pinado; sem BIOS proprietária)
- **Organizar pastas** no modo DSPico: remove conteúdo de outros sistemas e organiza jogos por franquia, plataforma (`nds`/`dsi`), soltos em `Games/` ou soltos na raiz ao lado do launcher; preserva `/ROMs/`, `_gba/`, `Emulators/` e `data/`
- Kit TWiLight inclui o add-on **Virtual Console** (GameYob para GB/GBC e outros emuladores retro)
- Organização de jogos sincroniza saves/estados dos emuladores (GameYob `.sav`/`.yss`/`.ysN`, cheats `.cht`, S8DS `.gg.sav`/`.sms.sav`) e cria todas as pastas `/roms/` do Virtual Console (nes, snes, tg16, cpc, …)
- Pacote base **GEi v4.2 EN** incluído em `vendor/GEiv4.2_EN` (kernel + `_SYSTEM_` + MoonShell) — instalação sem pasta em Downloads
- Instalação automatizada de **hiyaCFW** (SDNAND a partir do `nand.bin`, tools TWLMagician pinados)
- Instalação do pacote **DSPico** (Pico Launcher + Loader oficiais) no microSD
- Passos no Assistente e cards no Modo avançado para hiyaCFW e DSPico
- Organização de jogos com escolha de layout: **por console**, **por franquia**, ou **console + franquia** (`/roms/nds/Pokemon/`)
- **Gerenciador de jogos** no cartão: adicionar/remover ROMs no app (cópia rápida), com opções de save ao apagar (apagar / backup no PC / manter no SD)
- **Explorador visual** de `/roms/` (árvore + grade): arrastar entre pastas e soltar arquivos do computador; remoção com painel de opções de save
- Explorador: **tooltip** ao pairar 3s e **gaveta de detalhes** (capa, como roda, saves) com troca de capa/ícone TWiLight
- Capas/ícones multiconsole: GameTDB (NDS) + Libretro Thumbnails (GBA, NES, SNES, …); botão «Buscar capa e ícone» na gaveta; ícones de plataforma SVG (sem placeholders genéricos)

### Corrigido

- hiyaCFW no macOS: tools (`twltool` / `7za`) passam a vir de `Darwin/` pinado (o zip do release é só o GUI)
- hiyaCFW: extracção da SDNAND via `fatcat` (offset TWLN), porque o `7za` Darwin não abre `.img` de NAND
- Organizar jogos: cria as pastas do layout escolhido e remove pastas vazias (em «por franquia» limpa pastas de console vazias que ficavam para trás)

### Alterado

- Modo DSPico: botão **Manual DSPico** (PDF ChiScart) junto dos links GitHub oficiais LNH
- Agents: fontes oficiais DSPico (manual ChiScart + repos LNH) em `AGENTS.md` e `.cursor/rules/dspico-sources.mdc`
- UX/UI das telas de configuração do SD: opções com propósito, “o que escreve” e risco; Assistente e Avançado separam **SD do DSi** vs **MicroSD do cartucho**
- Explorador de jogos: chrome unificado, árvore com hierarquia, grade refinada, barra de estado e remoção em overlay
- Explorador: ícones SVG por plataforma (NDS, GBA, GB, NES, …) em vez de caixas CSS genéricas; listagem usa ícone TWiLight custom quando existir
- Explorador: pesquisa por nome em todo `/roms/` (campo na barra, Escape limpa)
- Organizar jogos: em layout **por franquia** só garante `apps`/`saves`/`bios` (não recria dezenas de pastas de console vazias)

### Desenvolvimento

- `core/pico_artwork.py` + `core/pico_bmp.py`: pesquisa/aplicação de arte DSPico (BMP 8/4 bpp); API `search_dspico_artwork` / `apply_dspico_artwork_url` / `set_dspico_artwork`
- `core/artwork.py`: pipeline multiconsole; `core/boxart.py` passa a reexportar
- Ícones de plataforma em `static/assets/platforms/` (silhuetas originais; ver NOTICE.txt)
- `vendor/GEiv4.2_EN` bundled; `find_gei_source` prioriza vendor e exige `_DS_MSHL.NDS`
- `core/hiya.py`, `core/dspico.py` (inspect/Games/emunand/settings/RP2), pins `DSPICO_CACHE_KEYS` em `core/cache.py`, flags `has_hiya` / `has_dspico` em `inspect_sd`
- UI `static/dspico.js` + tab `mode-dspico`; UF2 só quando `dspico_firmware_uf2_ready()` (asset oficial LNH)
- Componentes UI `.opt-card`, `.path-badge`, `.action-row`, glossário inline em `static/`
- `organize_roms_directory(..., layout=)` + `detect_franchise`; API `organize_roms(mount, layout)`
- `core/rom_manager.py` + `copy_fast` em `sdio`; API `list_roms` / `import_roms` / `delete_roms` / diálogos de arquivo
- Explorador: `list_rom_dir` / `list_rom_tree` / `move_roms` / `mkdir_rom_dir`; drop nativo pywebview; UI `rom_explorer.js`
## [1.0.3] — 2026-09-14

### Adicionado

- Aba **Sobre**
- Estúdio **Dark Room** na aba Sobre e no instalador Windows
- Catálogo **Apps** no modo Avançado: instalação autónoma (download + SHA-256) de homebrew em `/roms/apps/` (GodMode9i, ftpd, NTM, Rocket Video Player, pkmn-chest, etc.)
- Sub-navegação do modo Avançado: **Preparar** · **Cartão** · **Apps**
- Guias GameBrew/README aplicadas na instalação (pastas, `databases.txt` do Kekatsu, cópia nitroFS do pkmn-chest, pastas de vídeos/backups)
- Atalho **GitHub** em cada app do catálogo (abre o repositório oficial) e listagem de todas as fontes de download disponíveis

### Corrigido

- Formatação no macOS: o cluster 32 KB volta a ser aplicado (o sistema pede administrador; se o macOS bloquear, abre o Terminal com sudo)

### Desenvolvimento

- `core/about.py`, `Api.get_about` / `open_external_url`, e `CHANGELOG.md` incluído no build PyInstaller
- Pipeline Windows preparado para Authenticode (Azure Artifact Signing); ver `docs/WINDOWS_SIGNING.md`
- Script Windows com fases `build` / `package` / `all`
- `core/homebrew_catalog.py`, `core/homebrew_install.py`, `install_homebrew`, pins GitHub adicionais em `core/cache.py`
- Catálogo expõe `github_url` + `download_sources` (lista); `URLS` aceita uma ou várias fontes; allowlist GitHub em `open_external_url`

## [1.0.2] — 2026-09-08

### Corrigido

- Compatibilidade dos instaladores (Windows e macOS)
- Estabilidade na publicação das versões

### Desenvolvimento

- Spec PyInstaller só importa `BUNDLE` no macOS (quebrava o build Windows)
- Script Windows usa `cygpath` para o ZIP; workflow publica artefatos mesmo se um SO falhar

## [1.0.1] — 2026-09-08

### Corrigido

- Estabilidade na instalação e atualização

### Desenvolvimento

- `requirements.lock.txt` regenerado com `backports-zstd` (necessário em Python abaixo de 3.14) para `pip install --require-hashes` no CI
- Links do README / Inno apontam para o repositório renomeado [GoobinEXE/Route1](https://github.com/GoobinEXE/Route1)

## [1.0.0] — 2026-09-08

Primeira versão pública do **Route 1 Kit**.

> Se a **1.0.0** falhar, use a **1.0.1** (ou posterior) nas Releases.

### Adicionado

- Versões para Windows, macOS e Linux
- Capas de jogos, GodMode9i, cheats e relatório do cartão
- Assistente

### Alterado

- Fiabilidade do app instalado / portátil

### Segurança

- Verificação de arquivos oficiais
- Proteção ao gravar no cartão
- Privacidade nos registros

### Desenvolvimento

- Packaging PyInstaller (`packaging/Route1Kit.spec`) e scripts `tools/build_*_release.sh`
- Instalador Windows (Inno Setup) e DMG macOS; tarballs Linux (portátil + atalho)
- Workflow GitHub Actions `release.yml` (artefatos multiplataforma em tags `v*`)
- README com seção técnica; `app.py` resolve `BASE_DIR` em builds frozen (`sys._MEIPASS`)
- Pins SHA-256, preflight de montagem, rollback e redação de paths

## [0.9.0] — 2026-09-08

Pré-versão antes do lançamento oficial.

### Adicionado

- Assistente
- Temas
- Arranque no Linux

### Segurança

- Verificação de downloads
- Proteção de volumes removíveis
- Recuperação após falha
- Privacidade nos registros

### Alterado

- Nome do produto: **Route 1 Kit**
- Ícones e identidade visual

### Desenvolvimento

- Licença GPL-3.0 (`LICENSE`), aviso legal no README, `SECURITY.md` e checklist de smoke test
- Temas via tokens CSS (`static/themes.css` / `theme.js`)
- Módulos `core/sdio.py`, `core/validate.py`, `core/inspect_sd.py`, `core/privacy.py`
- Suite pytest (`tests/`) e `requirements.lock.txt` com hashes
- Ferramentas `tools/update_pins.py` e `tools/build_icons.py`
- Bridge `Api` em `app.py` com operações serializadas e erros estruturados
