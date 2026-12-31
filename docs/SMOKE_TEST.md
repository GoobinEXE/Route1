# Teste manual antes de uma release

Roteiro para conferir cada build antes de publicar. Use um **microSD de teste** (ou faça antes o backup em Manutenção e confira que terminou sem erro): alguns passos gravam no cartão e a formatação apaga tudo.

## 1. Preparação

- [ ] `pytest -q` passa na máquina que gera o build, e o CI do GitHub está verde nos três sistemas.
- [ ] `docs/licenses/THIRD_PARTY_NOTICES.txt` foi gerado pelo build (data de hoje) e lista os pacotes desta plataforma.
- [ ] A versão em `core/__init__.py` é a mesma da entrada mais nova do `CHANGELOG.md` e da tag que vai ser criada.

## 2. Instalação e assinatura

- [ ] **macOS:** `spctl -a -vvv -t exec "/Applications/Route Pico.app"` responde `accepted` e `source=Notarized Developer ID`; o DMG passa em `spctl -a -vvv -t open --context context:primary-signature`.
- [ ] **macOS:** baixado do GitHub (com quarentena), o app abre com dois cliques e só pergunta se quer abrir um app da internet.
- [ ] **Windows:** o `setup.exe` instala e cria o atalho; se a assinatura Authenticode estiver ativa, as propriedades do arquivo mostram o publicador Dark Room.
- [ ] **Linux:** o `.tar.gz` portátil abre; o script do instalável cria o atalho `.desktop`.
- [ ] Configurações → Sobre mostra a versão certa e as novidades desta versão.

## 3. Início e cartão

- [ ] A lista de cartões mostra só o microSD de teste: nem o disco do sistema nem um DMG montado aparecem.
- [ ] O Início mostra o próximo passo certo para o estado do cartão.
- [ ] A barra de cima diz o aparelho certo para um cartão de DSi, um de DSPico e um de 3DS. Com o cartão do DSPico em DSi · Cartão SD, o aviso aparece e gravar pede confirmação.
- [ ] DSi · Cartão SD marca as etapas feitas e abre a pendente em um cartão recém-formatado, em um com o exploit e em um com o `nand.bin`.
- [ ] Cartão → Saúde do cartão identifica o launcher e o loader (com a versão da API) e não aponta problemas num cartão recém-preparado.

## 4. DSPico

- [ ] Jogos → Adicionar jogos com **Cada sistema na sua pasta** marcado: cada ROM vai para `Games/<sistema>/`, ganha capa quando há uma certa e o quadro de resultado aparece. Desmarcado, a ROM vai para a pasta aberta.
- [ ] Substituir um jogo existente em `Games/` preserva o save que já estava no cartão.
- [ ] Jogos → **Da pasta ou NAS…** com um NAS real em cada sistema: a lista aparece, a cópia leva o save junto e desligar a rede no meio não trava a janela nem deixa arquivo pela metade no cartão.
- [ ] **Conectar NAS…** com um NAS real (Synology, QNAP ou similar): a impressão digital bate com a do painel do NAS, a lista aparece, desligar a rede no meio e copiar de novo continua de onde parou.
- [ ] No app assinado do macOS, a primeira conexão WebDAV mostra o pedido de acesso à rede local e funciona depois de permitir.
- [ ] Jogos → **Aplicar patch…** em cada sistema, com um patch xdelta3 e um BPS: o jogo original continua igual, o arquivo novo abre no console e um patch de outra revisão é recusado.
- [ ] No app assinado do macOS, a pasta do NAS continua acessível depois de fechar e abrir o app.
- [ ] RouteDex → Biblioteca mostra os sistemas e a galeria; a janela de capa e ícone sugere a capa da região certa, gera o ícone a partir da capa e grava os dois.
- [ ] RouteDex → Capas busca só as capas que faltam e deixa sem capa os jogos sem par exato.
- [ ] RouteDex → Estatísticas, Associações (adicionar e salvar uma extensão), Capturas, Saúde do cartão, Pastas (banner com ícone procurado) e Cheats abrem sem erro.
- [ ] A ficha **Loader** de um jogo de DS comercial mostra save e correções; a de um homebrew diz que o loader pula esses passos.
- [ ] Verificar atualizações lista as versões do cartão, do app e do GitHub.
- [ ] Configurações → Downloads mostra a versão em uso e a publicada. Com a rede desligada, uma instalação já feita antes funciona de novo e a Atividade diz qual versão foi usada.
- [ ] Com o canal de versões conferidas, uma instalação usa a versão de reserva; ao voltar para o canal mais recente, usa a versão publicada.

## 5. Mais ferramentas

- [ ] Softmod DSi: o assistente avança até o Passo 1 num SD de teste e não deixa pular o backup da NAND.
- [ ] Começar aqui, SDNAND: num DSi com Unlaunch, o guia grava o dumpTool, encontra o `nand.bin` depois da cópia, instala o hiyaCFW e o console inicia pelo cartão após a configuração em OPTIONS → NO BUTTON.
- [ ] Começar aqui, EmuNAND: o guia encontra o `nand.bin`, grava os arquivos no microSD do DSPico e um DSiWare do usuário abre pelo Pico Launcher com a BIOS do DS importada.
- [ ] «Verificar cartão» mostra resultado e hora a cada clique, também com o cartão removido e recolocado.
- [ ] Flashcards, Galaxy Eagle i: o modo recomendado baixa e instala o AKMenu-Next com o nds-bootstrap, e o cartucho abre o menu sozinho. O kernel v4.2 do fabricante só é oferecido quando a pasta `GEiv4.2_EN` existe em Downloads ou é escolhida.
- [ ] Flashcards, R4: sem pasta de kernel, o assistente explica onde colocá-la; com ela, instala.
- [ ] Biblioteca TWiLight e Manutenção (relatório, backup, limpeza) concluem com mensagem clara.
- [ ] Atualizar o TWiLight Menu++ no SD conclui sem deixar o `dumpTool` como `boot.nds`, e substituir ou remover um jogo em `/roms/` reconhece e preserva os saves em `<pasta>/saves/`.
- [ ] Formatar em cada sistema: o plano mostra o mesmo cluster que o cartão recebe, e trocar o cartão com a tela aberta faz o app recusar a formatação.
- [ ] No macOS, deixar o Terminal pedindo a senha até o tempo acabar e só então digitá-la: a janela informa o cancelamento e o cartão continua igual.
- [ ] Preparar DSPico, Softmod DSi, hiyaCFW ou flashcard com o cartão SD de um 3DS desbloqueado é recusado, e nada muda no cartão.
- [ ] Uma segunda operação enquanto outra grava é recusada com "Outra operação já está em andamento".

## 6. Nintendo 3DS

**Situação: nenhum destes passos foi executado em um console real até agora.** Os testes automáticos cobrem só o computador. Use um console sem dados importantes, siga o [3ds.hacks.guide](https://3ds.hacks.guide/) em paralelo e interrompa se a tela do console divergir do guia.

No computador, com um cartão SD de teste:

- [ ] A tela Nintendo 3DS abre pelo bloco do Início, pelo atalho do guia e por Alt+9, e deixa claro que o cartão é o SD do console.
- [ ] Para três combinações de modelo e versão, o método indicado é o mesmo do seletor do guia; quando é o MSET9, só aparece o link para o guia.
- [ ] Um cartão exFAT é recusado, e um cartão com `/luma/` ou `boot.firm` pede confirmação antes de qualquer escrita.
- [ ] Baixar o firmware híbrido pede confirmação antes de qualquer acesso à rede; depois do download, o arquivo aparece como reconhecido.
- [ ] Um `.uf2` desconhecido, o build `DSpico-profi200-dev.uf2` e o build sem boot9strap são recusados com explicação.
- [ ] Em Manutenção, um cartão de 128 GB formatado com o uso «Console 3DS / 2DS» fica com cluster de 64 KB; o de 64 GB e qualquer cartão no uso padrão ficam com 32 KB. Repita em macOS, Windows e Linux.
- [ ] Copiar a pasta `Nintendo 3DS` e cancelar no meio não deixa nenhuma pasta na Área de Trabalho e não altera o cartão.
- [ ] Trocar o cartão do leitor durante o download do preparo faz o app parar sem gravar no cartão novo.
- [ ] Remover o cartão no meio de uma gravação mostra quais originais ficaram guardados; ao reconectar, a tela avisa sobre os arquivos `.bak_n3ds`.

No console e no cartucho:

- [ ] **Firmware híbrido:** com o DSPico em BOOTSEL, a gravação termina, o volume `RPI-RP2` some e o Pico Launcher ainda abre num DS ou DSi. Desconectar o cabo no meio resulta em erro ou no aviso de envio sem confirmação, nunca em sucesso. Anote em cada sistema se a ejeção normal também gera esse aviso.
- [ ] **ntrboot:** com o cartão preparado e um microSD no DSPico, o console abre o SafeB9SInstaller. Depois do boot9strap, a fase Luma troca o `boot.firm` e o console abre o menu do Luma3DS.
- [ ] **Método sem cartucho:** pelo menos um entre Soundhax, SSLoth, safecerthax e super-skaterhax chega ao SafeB9SInstaller num console compatível.
- [ ] **Teste do SELECT:** com um cartão que já tem `/luma` de outro console, a finalização continua bloqueada até a confirmação na tela.
- [ ] **Finalização:** segurar X ao ligar abre o assistente e o script termina sem erro.
- [ ] **Manutenção:** depois de atualizar o Luma3DS e o GodMode9, o console liga, a configuração do Luma3DS é a mesma e START ao ligar abre o GodMode9.
- [ ] **Arquivos do usuário:** um `.cia` importado aparece no FBI, um `.3dsx` abre no Homebrew Launcher e o TWiLight Menu++ instalado pelo FBI abre com as configurações anteriores.
- [ ] **Backups:** a cópia para o computador confere com os `.sha`, os arquivos continuam no cartão e a Atividade não mostra o número de série do console.

Anote modelo, versão do sistema, método e resultado de cada console. O aviso de «não testado em hardware» só sai do app, do README e do AGENTS.md depois que esta seção for cumprida.

## 7. Aparência e encerramento

- [ ] Trocar o tema e o modo (claro, noturno, sistema) em Configurações → Aparência e reabrir o app: a escolha fica salva.
- [ ] Fechar a janela durante uma gravação é bloqueado; fechar parado encerra o processo.
- [ ] Anote qualquer falha com sistema, versão do app e o passo exato.

Não execute o Unlaunch nem o boot9strap num console de uso diário só para este roteiro: o foco é o computador e o cartão de teste.
