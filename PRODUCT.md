# Product

<!-- impeccable:product-schema 1 -->

<!-- Escrito sem entrevista: o usuário pediu autonomia total e saiu do computador.
     Tudo abaixo vem das decisões dele nesta conversa (marcadas "confirmado") ou de
     inferência a partir do código e do README (marcadas "inferido"). -->

## Platform

web

## Users

Quem tem um cartucho DSPico (e, secundariamente, um DSi para softmod, Emunand/SDNAND ou flashcard R4, ou um Nintendo 3DS para desbloquear) e prepara o cartão no computador: instala o Pico Launcher e o Pico Loader, organiza jogos, capas e emuladores, e acompanha a biblioteca. Público de fãs de consoles portáteis, de iniciantes a entusiastas; usa o app em sessões curtas com o cartão ligado ao leitor.

## Product Purpose

Preparar e manter o microSD do DSPico de forma rápida e intuitiva sem arriscar o volume errado, com downloads oficiais verificados por SHA-256. Os fluxos do DSi (desbloqueio, hiyaCFW e biblioteca), do Nintendo 3DS, dos flashcards e de Manutenção vivem em seções próprias e uma área **Começar aqui** guia iniciantes passo a passo com foco no DSPico.

## Positioning

App nativo (pywebview) que junta o pacote oficial do LNH team, as variantes Enhanced opcionais e a biblioteca RouteDex (port nativo das regras da PicoDex) em um só lugar, sempre a partir das cinco fontes oficiais fixadas em `core/data/upstreams.lock.json`.

## Operating Context

Desktop macOS, Windows e Linux; janela nativa com UI HTML/CSS/JS offline (sem CDN, sem servidor). O cartão é escolhido na barra de cima; operações de escrita bloqueiam a UI e abrem a gaveta Atividade. Há também um app de console (`nds/`) que conversa com o desktop por USB.

## Capabilities and Constraints

- Navegação: menu de console (Início em 9 blocos, 4 de DSPico e 5 de outras ferramentas, telas com Voltar, barra de ícones); Início, Começar aqui (guia), DSPico (Cartão & Saúde, Biblioteca unificada, Launcher & Extras, EmuNAND / DSiWare), DSi (Cartão SD em etapas, com hiyaCFW / Biblioteca `/roms/` + Homebrew), Nintendo 3DS, Flashcards R4, Manutenção, Configurações.
- Nintendo 3DS: cobre o desbloqueio (escolha do método, preparo do SD do console, Luma3DS, finalização e cópia dos backups), segundo o 3ds.hacks.guide, e a manutenção do console já desbloqueado (Luma3DS, GodMode9, TWiLight Menu++, arquivos do usuário, capturas e pasta Nintendo 3DS). O MSET9 é indicado com link para o guia, sem automação. O fluxo ainda não foi testado em hardware.
- Firmware híbrido do DSPico (ntrboot): não é oficial. O app o baixa do repositório do autor só depois de confirmação explícita, ou usa um UF2 do usuário, e grava apenas arquivos reconhecidos por SHA-256.
- UI 100% offline; fontes embutidas; nada de pedidos remotos a partir da UI (AGENTS.md).
- Idioma da UI: português.
- Temas: sete temas com nomes genéricos inspirados em menus de consoles (Dupla Tela é o padrão; Câmera Dupla, Canais, Tablet de Sala, Cubo, Estéreo 3D, Híbrido), cada um com paleta original e modos claro (Catppuccin Latte) e noturno (Catppuccin Mocha).

## Brand Commitments

- Nome: Route 1 Studio (antes Route Pico / Route 1 Kit); publisher Dark Room.
- Visual moderno e tátil inspirado nos menus de console, sem marcas registradas, logotipos, fontes ou sons de fabricantes.
- Catppuccin mantém-se como base dos modos claro e noturno.
- Crédito visível à PicoDex (rasalopa, MIT) e às variantes Enhanced.

## Evidence on Hand

Logotipo e ícones do app em `static/assets/`; imagens de referência dos menus dos consoles foram mostradas pelo usuário como inspiração e não fazem parte do produto. Não existem screenshots de marketing, testemunhos nem números de utilização: não inventar.

## Product Principles

1. O cartão do usuário primeiro: nenhuma escrita sem verificação, nenhum sucesso sem hash.
2. Oficial por padrão, opcional por escolha, sempre transparente sobre o que é não oficial.
3. Uma coisa em um só lugar: sem funções duplicadas entre vistas.
4. Familiar para quem cresceu com os consoles, mas uma ferramenta séria.

## Accessibility & Inclusion

Contraste WCAG AA em todos os temas e modos; navegação completa por teclado (setas no Início e nas abas, Enter abre, Esc volta, Alt+1…9); respeitar `prefers-reduced-motion` (inferido como requisito mínimo).
