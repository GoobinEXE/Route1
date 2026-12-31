# Paridade de UI — Route 1 Studio

Gate de cada iteração. Nenhuma funcionalidade essencial de usuário desaparece; redundâncias são mescladas e modos separados por dispositivo.

## Orçamento de performance

| Métrica | Alvo |
|---------|------|
| Inicialização até ficar interativo | &lt; 1,5 s |
| Troca de vista | só `hidden` / mount preguiçoso |
| Listas &gt; 200 itens | virtualizadas |
| Logs / busy em idle | push (`web_events`), zero polling em idle |
| Progresso de ops longas | faixa topbar `#r1k-op-progress` (n/total, %, barra, tamanho, velocidade, ETA) via `web_events` `progress` + `core.progress.ProgressTracker` |
| CSS carregado (7 arquivos) | &lt; 172 KB (`themes`, `tailwind`, `style`, `app`, `skins`, `console`, `picodex`) |
| Scripts | `defer` no final do `<body>`; módulos sob demanda |

## Navegação alvo

Menu de console: barra de status (tipo do cartão, seletor, **Ejetar**, progresso, hora, medidor), Início com 9 blocos (4 em **DSPico** e 5 em **Mais ferramentas**) + próximo passo inteligente, telas com Voltar e abas irmãs, barra de ícones (Início, Atividade, Configurações). Teclado: setas movem no Início e mudam de aba, Enter abre, Esc/Backspace voltam (ou fecham a Atividade), Alt+1…9 vão para Início, Começar aqui, DSPico · Cartão, DSi · Cartão SD, DSi · Biblioteca, Flashcards, Manutenção, Configurações e Nintendo 3DS. Histórico por hash (`#dspico/biblioteca`); os endereços antigos (`#emunand`, `#dsi/softmod`, `#dsi/twilight` e outros) levam à tela nova correspondente.

Cada tela pertence a um cartão. `inspect_card` diz de que aparelho é o cartão escolhido, em que etapa está e qual é a próxima; o Início, o rótulo da barra de cima e o selo de Manutenção usam essa mesma leitura. Se o cartão for de outro aparelho, a tela mostra um aviso com o atalho para a tela certa, e as gravações pedem confirmação.

| Vista | Conteúdo &amp; Abas |
|-------|---------------------|
| Início (`#view-home`) | Cartão detectado (nome, uso, próximo passo inteligente com CTA direto, 3 passos iniciais sem cartão); grade 4+5: `Começar aqui`, `DSPico · Cartão`, `DSPico · Biblioteca`, `DSPico · Launcher`, `DSi · Cartão SD`, `DSi · Biblioteca`, `Nintendo 3DS`, `Flashcards`, `Manutenção` |
| Começar aqui (`#view-guide`) | `#wizard-root` único com 4 cartões de cenário: **Preparar/atualizar DSPico** (destaque), **Softmod DSi**, **Emunand / SDNAND** (percursos `emunand` e `hiya`, completos dentro do guia), **Flashcard GEi ou R4** (pergunta o modelo antes); atalho **3DS** que abre `#n3ds`, sem passos no assistente |
| DSPico (`#view-dspico`) | **Cartão &amp; Saúde** (checklist LNH + atualizações/Enhanced + saúde do cartão + firmware UF2 preguiçoso + pacote oficial + manuais) · **Biblioteca** (barra unificada: Adicionar jogos, Sistemas ⇄ Pastas, Duplicatas, Organizar; abas RouteDex `Jogos`, `Capas`, `Estatísticas`, `Capturas, Pastas &amp; Cheats`) · **Launcher &amp; Extras** (`settings.json` com badge do tema ativo, temas do launcher, fundos noturnos, associações, emuladores, apps USB LNH) · **EmuNAND / DSiWare** (arquivos tirados do `nand.bin`, `biosnds7.rom`, `TWLFontTable.dat`) |
| DSi (`#view-dsi`) | **Cartão SD** (trilha em ordem, com o estado lido do cartão: 1 preparar o cartão, 2 exploit da Câmera, 3 cópia da memória no console, 4 guardar o `nand.bin`, 5 menu de jogos, 6 Unlaunch no console, 7 hiyaCFW opcional, 8 atalho para os jogos) · **Biblioteca** (`/roms/`, lotes de capas, organizar `/roms/`, cheats, apps homebrew) |
| Nintendo 3DS (`#view-n3ds`) | Método indicado por modelo e versão (MSET9 só com link para o guia) · estado do cartão SD do console e próxima ação · preparo do cartão, com confirmação quando já há Luma3DS · fase Luma do ntrboot · finalização, liberada pela confirmação do teste do SELECT · cópia dos backups · firmware híbrido do DSPico (UF2 escolhido pelo usuário, aviso de não oficial) · manutenção do console desbloqueado (Luma3DS, GodMode9, `.cia`/`.3dsx`, TWiLight Menu++, cópia da pasta `Nintendo 3DS` e das capturas) |
| Flashcards (`#view-flashcards`) | Galaxy Eagle i (AKMenu-Next + nds-bootstrap, ou o kernel v4.2 de uma pasta local) · R4 e clones (detecção de pastas de kernel locais e seletor de pasta) · atalho para o guia |
| Manutenção (`#view-maintenance`) | Diagnóstico rápido (volume, FS, cluster, livre/total, papel) + backup, limpeza macOS, relatório técnico e formatação FAT32 tipada `FORMATAR`, com o uso do cartão (DS/DSi/DSPico/R4 ou 3DS) |
| Configurações (`#view-settings`) | Aparência (7 temas × Original/Claro/Noturno/Sistema), Downloads (versão em uso e publicada, canal), chave SteamGridDB, Sobre (`get_about`) |

## Métodos `Api` → destino

| Método | Destino |
|--------|---------|
| `get_disks` | Barra superior (volume) — global |
| `get_logs` / `clear_logs` | Gaveta Atividade (push via `web_events`) |
| `get_about` / `open_external_url` | Configurações → Sobre |
| `inspect_card` | Início, rótulo e aviso de cartão trocado, Manutenção |
| `inspect_sd` / `quarantine_dcim` | DSi → Cartão SD / Assistente / Manutenção |
| `probe_kernels` / `setup_r4` / `setup_gei` / `setup_gei_akmenu` | Flashcards / Começar aqui (assistente) |
| `setup_nand_dump` / `setup_unlaunch` / `setup_hiya` / `update_twilight` / `copy_nand_backup` | DSi → Cartão SD (etapas 2 a 7) / Assistente |
| `list_library_sources` / `add_library_source` / `remove_library_source` / `scan_library_source` / `cancel_library_read` / `fetch_library_items` / `release_library_batch` | DSPico → Biblioteca (Da pasta ou NAS…) e DSi → Biblioteca (Pasta ou NAS) |
| `connect_library_webdav` / `unlock_library_source` / `set_library_cache` / `clear_library_cache` | Janela Jogos da pasta ou NAS (Conectar NAS…, senha, Cópias guardadas, Limpar cópias) |
| `pick_patch_input` / `apply_rom_patch` | DSPico → Biblioteca (Aplicar patch…) e DSi → Biblioteca (Patch) |
| `organize_roms` / `browse_roms` / `list_roms` / `rom_details` / `mkdir_rom_dir` / `move_roms` / `import_roms` / `delete_roms` / `pick_cheats_file` / `install_cheats` / `default_saves_backup_dir` | DSi → Biblioteca |
| `search_rom_artwork` / `apply_rom_artwork_url` / `set_rom_artwork` / `generate_twilight_artwork_batch` / `install_boxarts` | DSi → Biblioteca |
| `get_homebrew_catalog` / `install_homebrew` | DSi → Biblioteca → Apps homebrew |
| `setup_dspico` / `inspect_dspico` / `get_dspico_official_links` | DSPico → Cartão &amp; Saúde |
| `get_download_status` / `set_prefs` (`download_channel`) | Configurações → Downloads |
| `check_dspico_updates` / `install_dspico_component` | DSPico → Cartão &amp; Saúde → Atualizações |
| `list_rp2_volumes` / `flash_dspico_firmware` | DSPico → Cartão &amp; Saúde → Firmware UF2 |
| `get_n3ds_recommendation` | Nintendo 3DS → Método |
| `inspect_n3ds_sd` / `prepare_n3ds_sd` / `install_n3ds_luma` | Nintendo 3DS → Cartão do console |
| `prepare_n3ds_finalize` / `copy_n3ds_backups` | Nintendo 3DS → Finalização e backups |
| `get_n3ds_maintenance` / `update_n3ds_component` / `pick_n3ds_files` / `import_n3ds_files` / `install_n3ds_twilight` / `backup_n3ds_folder` / `export_n3ds_screenshots` | Nintendo 3DS → Manutenção do console desbloqueado |
| `download_n3ds_uf2` / `pick_n3ds_uf2_file` / `check_n3ds_uf2` / `list_rp2_volumes` / `flash_n3ds_uf2` | Nintendo 3DS → Firmware híbrido do DSPico |
| `browse_dspico_games` / `import_dspico_games` / `delete_dspico_games` / `mkdir_dspico_games` / `organize_dspico` / `check_dspico_import_conflicts` / `find_duplicate_dspico_games` / `get_dspico_game_previews` | DSPico → Biblioteca (modo Pastas / ações unificadas) |
| `get_routedex_library` / `get_routedex_gallery` / `get_routedex_gallery_covers` / `toggle_routedex_flag` / `set_routedex_stats` / `prune_routedex_entries` | DSPico → Biblioteca (Jogos / Estatísticas) |
| `get_missing_covers` / `fetch_missing_covers` / `get_routedex_covers_by_name` / `get_routedex_compat` | DSPico → Biblioteca (Capas / Galeria / Estatísticas) |
| `list/get/export/delete_routedex_screenshot(s)` / `get_routedex_folder_art` / `write_routedex_folder_cover` / `remove_routedex_folder_art` / `get_routedex_cheats` / `pick_usrcheat_file` / `import_routedex_cheats` | DSPico → Biblioteca → Capturas, Pastas &amp; Cheats |
| `check_routedex_health` / `remove_routedex_items` | DSPico → Cartão &amp; Saúde → Saúde do cartão |
| `get_art_picker_context` / `search_art_catalog` / `get_art_catalog_thumbs` / `get_art_catalog_image` / `get_art_remote_image` / `pick_art_image` / `encode_art` / `get_icon_sources` / `save_game_art` | Modal CoverPicker |
| `get_banner_context` / `get_banner_icon_sources` / `save_folder_banner` | Modal BannerEditor |
| `get_dspico_settings` / `set_dspico_settings` / `get_file_associations` / `set_file_associations` / `list/set/import/create_pico_*_theme` / `list_routedex_night_themes` / `generate/remove_routedex_night_backgrounds` / `list_dspico_emulators` / `install_dspico_emulators` / `install_dspico_usb_apps` | DSPico → Launcher &amp; Extras |
| `ensure_dspico_emunand` / `import_dspico_bios` / `import_dspico_twl_font` | DSPico → EmuNAND / DSiWare / Começar aqui → EmuNAND |
| `find_nand_sources` / `pick_nand_file` | DSPico → EmuNAND, DSi → Cartão SD (hiyaCFW) e Começar aqui (escolha do `nand.bin`) |
| `setup_dspico_emunand` | DSPico → EmuNAND / DSiWare / Começar aqui → EmuNAND |
| `install_dumptool` | DSi → Cartão SD (hiyaCFW) / Começar aqui → SDNAND |
| `eject_card` | Barra de cima (Ejetar) / Começar aqui → etapas no DSi e telas de conclusão |
| `sd_report` / `backup` / `clean_sd` / `get_format_plan` / `format_sd` | Manutenção |
| `pick_*` / `get_prefs` / `set_prefs` | Diálogos e Configurações |

## Checklist de gate

- [x] Todos os métodos `Api` têm UI alcançável; métodos mortos removidos
- [x] Zero IDs duplicados em `static/index.html`; todos `api.*` em JS validados contra `app.Api`
- [x] Confirmação tipada `FORMATAR` preservada
- [x] 7 temas × Original/Claro/Noturno/Sistema em WCAG AA (`tests/test_themes.py`)
- [x] Sem polling em idle (`R1K.events` + check de foco no DSPico)
