# Paridade de UI — Route 1 Studio

Gate de cada iteração. Nenhuma funcionalidade essencial de usuário desaparece; redundâncias são mescladas e modos separados por dispositivo.

## Orçamento de performance

| Métrica | Alvo |
|---------|------|
| Arranque até interactivo | &lt; 1,5 s |
| Troca de vista | só `hidden` / mount preguiçoso |
| Listas &gt; 200 itens | virtualizadas |
| Logs / busy em idle | push (`web_events`), zero polling em idle |
| Progresso de ops longas | faixa topbar `#r1k-op-progress` (n/total, %, barra, tamanho, velocidade, ETA) via `web_events` `progress` + `core.progress.ProgressTracker` |
| CSS carregado (7 arquivos) | &lt; 172 KB (`themes`, `tailwind`, `style`, `app`, `skins`, `console`, `picodex`) |
| Scripts | `defer` no final do `<body>`; módulos sob demanda |

## Navegação alvo

Menu de console: barra de status (seletor do cartão SD/microSD, progresso, hora, medidor), Início com 8 blocos (4+4: **DSPico** e **Mais ferramentas**) + próximo passo inteligente, telas com Voltar e abas irmãs, barra de ícones (Início, Atividade, Configurações). Teclado: setas movem no Início e mudam de aba, Enter abre, Esc/Backspace voltam (ou fecham a Atividade), Alt+1…8 vão para Início, Começar aqui, DSPico, Emunand, DSi, Flashcards, Manutenção, Configurações. Histórico por hash (`#dspico/biblioteca`).

| Vista | Conteúdo &amp; Abas |
|-------|---------------------|
| Início (`#view-home`) | Cartão detectado (nome, uso, próximo passo inteligente com CTA direto, 3 passos iniciais sem cartão); grade 4+4: `Começar aqui`, `DSPico · Cartão`, `DSPico · Biblioteca`, `DSPico · Launcher`, `Emunand &amp; SDNAND`, `DSi &amp; TWiLight`, `Flashcards R4`, `Manutenção` |
| Começar aqui (`#view-guide`) | `#wizard-root` único com 4 cartões de cenário: **Preparar/atualizar DSPico** (destaque), **Softmod DSi**, **Emunand / SDNAND** (atalhos diretos), **Flashcard R4** |
| DSPico (`#view-dspico`) | **Cartão &amp; Saúde** (checklist LNH + atualizações/Enhanced + saúde do cartão + firmware UF2 preguiçoso + pacote oficial + manuais) · **Biblioteca** (barra unificada: Adicionar jogos, Sistemas ⇄ Pastas, Duplicatas, Organizar; abas RouteDex `Jogos`, `Capas`, `Estatísticas`, `Capturas, Pastas &amp; Cheats`) · **Launcher &amp; Extras** (`settings.json` com badge do tema ativo, temas do launcher, fundos noturnos, associações, emuladores, apps USB LNH) |
| Emunand &amp; SDNAND (`#view-emunand`) | **DSPico · EmuNAND / DSiWare** (`biosnds7.rom`, `TWLFontTable.dat`, pastas NAND) · **DSi · hiyaCFW (SDNAND)** (`nand.bin`, Unlaunch, instalar/atualizar hiyaCFW, copiar NAND) |
| DSi &amp; TWiLight (`#view-dsi`) | **Softmod DSi** (status ao vivo do SD, identificar DSi, passos manuais Memory Pit → Unlaunch → DCIM/NAND) · **Biblioteca TWiLight** (`/roms/`, lotes de capas, organizar `/roms/`, cheats, apps homebrew) |
| Flashcards R4 (`#view-flashcards`) | Cartão Wood R4 1.62 + detecção de pastas locais + seletor de pasta local + atalho para guia (GEi removido) |
| Manutenção (`#view-maintenance`) | Diagnóstico rápido (volume, FS, cluster 32 KB, livre/total, papel) + backup, limpeza macOS, relatório técnico e formatação FAT32 tipada `FORMATAR` |
| Configurações (`#view-settings`) | Aparência (7 temas × Original/Claro/Noturno/Sistema), chave SteamGridDB, Sobre (`get_about`) |

## Métodos `Api` → destino

| Método | Destino |
|--------|---------|
| `get_disks` | Barra superior (volume) — global |
| `get_logs` / `clear_logs` | Gaveta Atividade (push via `web_events`) |
| `get_about` / `open_external_url` | Configurações → Sobre |
| `inspect_sd` / `quarantine_dcim` | Emunand → hiyaCFW / DSi → Softmod / Manutenção |
| `probe_kernels` / `setup_r4` | Flashcards R4 / Começar aqui (assistente) |
| `setup_nand_dump` / `setup_unlaunch` / `setup_hiya` / `copy_nand_backup` | DSi → Softmod / Emunand → hiyaCFW / Assistente |
| `organize_roms` / `browse_roms` / `list_roms` / `rom_details` / `mkdir_rom_dir` / `move_roms` / `import_roms` / `delete_roms` / `install_cheats` / `default_saves_backup_dir` | DSi → Biblioteca TWiLight |
| `search_rom_artwork` / `apply_rom_artwork_url` / `set_rom_artwork` / `generate_twilight_artwork_batch` / `install_boxarts` | DSi → Biblioteca TWiLight |
| `get_homebrew_catalog` / `install_homebrew` | DSi → Biblioteca TWiLight → Apps homebrew |
| `setup_dspico` / `inspect_dspico` / `get_dspico_official_links` | DSPico → Cartão &amp; Saúde |
| `check_dspico_updates` / `install_dspico_component` | DSPico → Cartão &amp; Saúde → Atualizações |
| `list_rp2_volumes` / `flash_dspico_firmware` | DSPico → Cartão &amp; Saúde → Firmware UF2 |
| `browse_dspico_games` / `import_dspico_games` / `delete_dspico_games` / `mkdir_dspico_games` / `organize_dspico` / `check_dspico_import_conflicts` / `find_duplicate_dspico_games` / `get_dspico_game_previews` | DSPico → Biblioteca (modo Pastas / ações unificadas) |
| `get_routedex_library` / `get_routedex_gallery` / `get_routedex_gallery_covers` / `toggle_routedex_flag` / `set_routedex_stats` / `prune_routedex_entries` | DSPico → Biblioteca (Jogos / Estatísticas) |
| `get_missing_covers` / `fetch_missing_covers` / `get_routedex_covers_by_name` / `get_routedex_compat` | DSPico → Biblioteca (Capas / Galeria / Estatísticas) |
| `list/get/export/delete_routedex_screenshot(s)` / `get_routedex_folder_art` / `write_routedex_folder_cover` / `remove_routedex_folder_art` / `get_routedex_cheats` / `pick_usrcheat_file` / `import_routedex_cheats` | DSPico → Biblioteca → Capturas, Pastas &amp; Cheats |
| `check_routedex_health` / `remove_routedex_items` | DSPico → Cartão &amp; Saúde → Saúde do cartão |
| `get_art_picker_context` / `search_art_catalog` / `get_art_catalog_thumbs` / `get_art_catalog_image` / `get_art_remote_image` / `pick_art_image` / `encode_art` / `get_icon_sources` / `save_game_art` | Modal CoverPicker |
| `get_banner_context` / `get_banner_icon_sources` / `save_folder_banner` | Modal BannerEditor |
| `get_dspico_settings` / `set_dspico_settings` / `get_file_associations` / `set_file_associations` / `list/set/import/create_pico_*_theme` / `list_routedex_night_themes` / `generate/remove_routedex_night_backgrounds` / `list_dspico_emulators` / `install_dspico_emulators` / `install_dspico_usb_apps` | DSPico → Launcher &amp; Extras |
| `ensure_dspico_emunand` / `import_dspico_bios` / `import_dspico_twl_font` | Emunand &amp; SDNAND → DSPico |
| `sd_report` / `backup` / `clean_sd` / `format_sd` | Manutenção |
| `pick_*` / `get_prefs` / `set_prefs` | Diálogos e Configurações |

## Checklist de gate

- [x] Todos os métodos `Api` têm UI alcançável; métodos mortos e suporte GEi removidos
- [x] Zero IDs duplicados em `static/index.html`; todos `api.*` em JS validados contra `app.Api`
- [x] Confirmação tipada `FORMATAR` preservada
- [x] 7 temas × Original/Claro/Noturno/Sistema em WCAG AA (`tests/test_themes.py`)
- [x] Sem polling em idle (`R1K.events` + check de foco no DSPico)
