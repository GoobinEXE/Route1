"""Tabelas pinadas de cache (SHA-256, URLs, nomes, tamanhos).

Carregadas sob demanda via ``core.cache`` (PEP 562) — não importar na inicialização
se só precisar de ``CACHE_DIR`` / ``USER_AGENT``.
"""

from __future__ import annotations

from typing import Sequence, Union

# Valor em URLS: uma URL HTTPS ou lista ordenada de mirrors (primeira = preferida).
UrlEntry = Union[str, Sequence[str]]

PINNED_SHA256 = {
    "pit_facebook": "ca4c197ef81283ad0c802fdc39bcb6c880e2e182cb7ac5c456a68368e50bbe14",
    "pit_no_facebook": "9f2b97bfb9569723ed5c0c48f314ab8c94e56e855acb468db727b8ecf059342b",
    "dumptool": "313b255a754bda4d06d6f761a7490b4f1675c957c41676119330520cb09a47ea",
    "unlaunch": "14ba0b4af84e801206e20cffdf55002e3b4b5dd8be18abf3c0977011b23f1aeb",
    "twilight_7z": "979980aa9ad13a6803abebd853006230d0654816ea515dd2134dc7cc8e1b4272",
    "twilight_vc_7z": "2ee80e97ca4c1c9cac1981a18c74a74cd6356ae6e4f36457c0948a3c5f33b74d",
    "akmenu_next_flashcart": "211d1d4c651155d63a5d30149fc8961a1305b60fa1fa58438acd8682d9f9287e",
    "nds_bootstrap_zip": "d4ff8d797787c42e820c6ec599f53e738ad9da7d8c3ce6ab9d86101c2e1cfbf8",
    "godmode9i": "4a80bc122113516c1df3b265a2436fc6b397b0f05b6463ef4c4d6b526e444b64",
    "ftpd": "63cf06c4e13772544630f60c91921c9fd616ad507b55174cb057fc3125fa8423",
    "pkmn_chest": "7e06166b565e89492a8489bfbf4d4c30e7e537de1517faa1ab2da5ec5f6ebf13",
    "ndsi_savedumper": "528df32883ca0380c37d81368eed8c40bb1346cae24e441c2fc28c2c9a9e9690",
    "ntm": "2563f8c0481c92ad361eccf7849f4bfeb1d6e6af3c88337f08d14ba2353b8797",
    "rocket_video": "b24016c684a6a8a10bfe0dbc177ea0c392c606927c6e11be977106e76a7e1396",
    "ds_micpassthrough": "fba5e4725d73ee96117fddca4d67d029659b6a76b15db25eddb3d6dd936c6d3e",
    "dsfetch": "13b2022c0603ac7b60e8903526bb8487d22a37a72a61f7c8d56e62227c5fbac4",
    "cart_flasher": "03145f84957afdee5c27ba1cada7fcd1e9b887fd39da8c5967ae60d6b787b59a",
    "fastvideo_ds": "88a54c52339ce973d4b5241f759cd3688ee71b08b959e12f6baf1c68e260b8d6",
    "dsidl": "23f56f0c6b9d0780f6b8306b25879c0ae2c1cc87fbb020d0fa4a1cd1897db30b",
    "kekatsu": "7e298996478fe22ffd1209a82aa153b859d104c0afae12aef77e716b0992aa87",
    "hiyacfw_7z": "1ba6d06b5fdbbf144d283dbdc63fd7975282c60adba1409c91b778aa8ce028b8",
    "twlmagician_macos": "e58afa025734dc74d8d98c49a51360841fe1aa671cbbd0bf036076afbee5e828",
    "twlmagician_linux": "7f037a5f34f7699b092930308f506f422ff524a812b1fe2d3acf1a86e7b80ff2",
    "twlmagician_win": "969ebb6a36cc7f1d875dbfd0a03f48f218d07d00d0326bc1ae5115267b695b87",
    "hiya_launcher_usa": "8efbed489e9e5fa1c7b98035d56c708402468ad96d98fc5556f420809e418ee2",
    "hiya_launcher_eur": "a36d915f096952db7b1b9c3cd6b59cc67baf78946fa34589ed837417ab4e8b6a",
    "hiya_launcher_jpn": "4c388bed2df210aee798dcadc53f8a98fb57dd285cada53d6ff33a4945cde0d0",
    "hiya_launcher_aus": "484f5016928bf78af9e0e38a1dec03d45b9156c0aaa1d9c79ea109d111b13806",
    "hiya_launcher_chn": "d89ec8b964ca249bed77892edaa8140f0e0c1cab63aa0b917dc601d013c8a162",
    "hiya_launcher_kor": "1b35b08524e7837a9434be1e9d9286bfb806bf957ac4f7231992e092c28a29bd",
    # Tools TWLMagician (repo R-YaTian/TWLMagician) — o zip macOS é só o GUI PyInstaller
    "twlm_twltool_darwin": "34f968229bb40828f5ea0e5cc9ef705365dc7a8338a95d1b01f051262fb77340",
    "twlm_7za_darwin": "c078ca13bfef2e954d19b2232df09f5d0b1bd893a1c28fe95892a7d84388d0d6",
    "twlm_ndsblc_darwin": "cabf4072221e8e94890c838ea4c6175ab3dda68dc649c4b5fdf1f9274f99cafa",
    "twlm_twltool_linux": "6784e0f2d89470c784e90c7acde5b498782f3d28dc5e7dfe1508d29e16050deb",
    "twlm_7za_linux": "6199da759c562bd66e1e65aa9bd37c316a5e3bfaea779317de5ff736109b5b4e",
    "twlm_ndsblc_linux": "d45e82760b4f0a1f36bf087c98199eb2303a6586c653b9d3a1b181daab748adf",
    "twlm_twltool_win": "a1d35ed51dd893ed65e2bf68eb73e40482fd60858b9de8b88b32caa7dc83769c",
    "twlm_7z_win": "b1e06a424f2e7e3b9a5bf676665bd14bc39785fbc48cfdcc54ab63c574de0b01",
    "twlm_7z_dll_win": "51075af59f6696d5dc5446ba39fabfd0022628cdcfa41c80e7cb66e3bf4ee55d",
    "twlm_fatcat_darwin": "b5e96931f46c032abd26b8554c2593d8742f1a9783d0f51d26f6ebceea9e4495",
    "twlm_fatcat_linux": "81b31a304cb9e61c9c43cd03137f2faadb3e536b10f70bd9abaca8444ada1d79",
    "twlm_fatcat_win": "44ffbcb2924b17d72e9059acbcf34be100ba358ec3a4e9ebec00ae93dbb3a1b6",
    # Emuladores DSPico / Pico-Launcher (pins 2026-12-27)
    "emu_gbarunner3": "59c85c0598ed44c53b3fdf6281f61faf32eaa697bb88972ac80743a4f46ed92a",
    "emu_gbarunner2": "992ab26fa4f2eecfca260092a0077996b0064888518687f073d6a822d81d43e4",
    "emu_gameyob": "917ba6db5e14d04c98adfaa53268236c42b9820b5a50b354a4692478cdea5697",
    "emu_nesds": "746bd85d0cd040e37e44438f06f9027a3221c57df0f8135abd46e6e2a6864da8",
    "emu_stellads": "541523ed405f5b7dd59cfc867cfbacc2042cd6420a414d7168abb39ac16a3e6d",
    "emu_a5200ds": "e05929835683978623ae32f1f5ac87298b9a638dc2e8b5d8fe01bb5793cfc865",
    "emu_a7800ds": "8a93662b257e1d82f675337878c98d70350e856a104397112bcb948516cfcd38",
    "emu_a8ds": "dcc3d3cdb1445d4377e7d58b766790168a361744504b2e9d44b4dd1f96a98a7c",
    "emu_picodrive_twl": "0db239d3e1000af21493d0fbaaae170d4133e93e697da124bd88c3702cafd36a",
    "emu_s8ds": "48ee068ba0e146edaef597f5d52cae4f8ff0ab18963ea6e017d28ace68092f57",
    "emu_ngpds": "7e8981155fa6ed01657334127a013cdb8d910d4747cf0ce0ea70a1281010711d",
    "emu_ngpds_settings": "2967052b827417d6df655c275b7c96c595d85ac097306c474b3c627080e67ecf",
    "emu_nitrografx": "2876cbe6b34a8e5f154f9be88c1e1e22260fafb7fa02af9ef79018563065fe3f",
    "emu_colecods": "565ea5cc6dbfd4651519d34199f62128fb8471366be870cfe0e11abe2a9a3fad",
    "emu_nintv_ds": "da1bb1640211fe892d0c92147c7ff6e15ae5134b9f41be5796d5f4d27e028865",
    "emu_snemulds_06a": "a34d2626ecaa8f8c12ac5c88434ca79dcaee353bb71b90f5f0d6c7fbdeb9dbd5",
    "emu_snemulds_06d": "001de2f70b9f54e0dd97c459079b53ceecee90b21b889aa3801a46a0e3e3ee3b",
    "emu_jenesisds": "74b5015414f06c8420e8cb198329bda294800838b4c7b707801f7a899e608d0f",
    "emu_neods": "7ea35938b4ca56c153585f1b63db2b5227dfb272f4861841d3459f7df82478ef",
    "emu_neods_ini": "4954c41e923b9dcd2b7a9d579beb6b9371b173b2e1670f76f14cca699a38710d",
    # Desbloqueio do 3DS (core/n3ds.py). Digests calculados no download oficial
    # (2026-12-27) e conferidos com o digest do GitHub Releases onde ele existe.
    "n3ds_luma": "c2b701143beaf4efd30794839d0802b58ea3d06355580485485bfe6806a0e2a3",
    # Manutenção do 3DS (core/n3ds_maintenance.py).
    "n3ds_godmode9": "3673b86240efa4b47769d2d22e1c9e234a906c40163ed54c821164143501beca",
    "twilight_3ds_7z": "88870508b9754e31813a4e8ab39079f2cc26c409c4d9cb69c35647328682255c",
    "n3ds_boot9strap": "7d2d1248115d5664cff190eefca2c5304b50e6c675f04543dba846d751b2c661",
    "n3ds_safeb9s": "d570ea7c214fd28c0885db61575eadc9243b30a09e79f9fe755d923e52644ca7",
    "n3ds_otherapp": "0ed82c5256dfb5bf1e3818e4fde0016c181a338097d1d309157b4c2f4359275e",
    "n3ds_finalize_romfs": "d1b76e58eba5b12d7c609e1f05edd5b245d5d74c86580d69d0f5ebc02529e404",
    "n3ds_finalize_helper": "1665e5e34a9a4214eded601647709509d2fca408db27902512a9163e087505a3",
    "n3ds_skaterhax_usa_v1117": "2361408536407385572e9ef7d9465f1801a256b7bb5f32d9a119590f515e79f3",
    "n3ds_skaterhax_usa_pre17": "0c8968234cf1e3e7cbd5c30278fd1a23322e6e297f0b30a766bd545647ff3eb1",
    "n3ds_skaterhax_eur_all": "e844e57e0c0d1bf066dea168982e73ecbef88dd2e62d9a491c215f2015845791",
    "n3ds_skaterhax_kor_pre17": "a5aa8c0e90ce5e4702781aaf394ee3f8f6ef64fd831b199b461cd5c32eb078c5",
    "n3ds_soundhax_usa_n3ds": "e3f284d34f24524c60f34553d77ef33722a3c1e3fdd217638129e531121c398d",
    "n3ds_soundhax_usa_o3ds_pre21": "465dc677c3a7de9eea8da593ca95f52fcd571a0e0eaa6071c9c6378143c215bc",
    "n3ds_soundhax_usa_o3ds_v21_22": "4ae78acb3bb17f82b90a7b1ffa40069f2b87022f885513e2e37462b4d3500425",
    "n3ds_soundhax_usa_o3ds_v3_4": "23fe27755c99c39deeea40605160349103d5134d2d7efce423644cda791a1c4a",
    "n3ds_soundhax_usa_o3ds_post5": "7dbe9dc6093dd012db1021594fb5736aaf54da5ee464fee3175c525598df07c1",
    "n3ds_soundhax_eur_n3ds": "7f02fffda93069c7a57e17a0b862009605549260a6c243ac106264b01be28726",
    "n3ds_soundhax_eur_o3ds_pre21": "6cb279b1e522c8875a014acdbc20d2f5505abae41edd628c0d0907b3aac842f9",
    "n3ds_soundhax_eur_o3ds_v21_22": "b158a7621342158c54892454f73d73df2fbf07710ad6c6bd0893703bada736c1",
    "n3ds_soundhax_eur_o3ds_v3_4": "6d86bddcf0d92ad88fb8eef3a96ce2fdd17be51ebbd4bd65659c1cfabe4dc262",
    "n3ds_soundhax_eur_o3ds_post5": "136ea30909845fcec00e26a174b26d9c5f46ebf093b53d146400d0ee66393a9c",
    "n3ds_soundhax_jpn_n3ds": "fc03759aa0ebfded6138fb94310016c557b5e27a8ef5a4a9d8e42c39ee28aaea",
    "n3ds_soundhax_jpn_o3ds_pre21": "734cfd578a57b5041afa52df77f52199cb18d61dcd7caaf607fb175d31c15401",
    "n3ds_soundhax_jpn_o3ds_v21_22": "1e53661ce224f6dd6fa1282b9751628cc72f9cb3ee0f8a9ec8fd57be259db9e2",
    "n3ds_soundhax_jpn_o3ds_v3_4": "7df2be02ad732690698dc88310f49922e655e12d3021fe5a6294872783d10122",
    "n3ds_soundhax_jpn_o3ds_post5": "13b814e99ebc0215d8080f408dad164787d3fd9e6ad0ad9f074f15c5d2f24718",
    "n3ds_soundhax_kor_n3ds": "471cce75a9bc44f149f44545cd9f3b41f0f46465e5174fffa8c41026ccc3f118",
    "n3ds_soundhax_kor_o3ds_v3_4": "4950d64c57a35da909d2438ce2a4f8b3e31ef5a07bf8c2905d9e51e9f336d64f",
    "n3ds_soundhax_kor_o3ds_post5": "f944e33ad0004c1050a100f714ac78db357af2ae6d0df21d0038082c8c94799e",
    "n3ds_soundhax_chn_o3ds_v3_4": "5e5cb55348721b49f8492c4fa13750a25aeb9db7fb8082a6c97d358352a462ee",
    "n3ds_soundhax_chn_o3ds_post5": "e3b52527650c9bf6de51c67952e2ea056028b5f313ad96c75516edeff77eaaed",
    "n3ds_soundhax_twn_o3ds_v3_4": "d5e01148c74aed324bda8111134bbba9924ee3363b31e8b923000dab63bdded2",
    "n3ds_soundhax_twn_o3ds_post5": "374ad7bf3f4f2bf2c1e625a3d4ef919a8e462fee054a77a29457274f29547e0b",
    # USB examples do DSPico (LNH-team): mass-storage.nds v1.2.0
    "dspico_mass_storage": "7bd09bd03d2e4e37634421984b22fc319936adb2e44a69b0a7fcd2e246cdeb6f",
    # Firmware híbrido (coderkei, não oficial). Só por ação explícita: ver
    # EXPLICIT_ONLY_KEYS em core/cache.py. Nunca embutir nem espelhar.
    "dspico_hybrid_uf2": "ad0299220fb148c6785c95ae9be54dee6b2df6532ab8f37f8ccadf84bdb3e89b",
    # xdelta3 oficial (jmacd/xdelta, Apache-2.0): aplicar patches locais
    "xdelta3_darwin_arm64": "ac09793448a22b526bdd493334891c6bdfb9cb6b6f1dcd3537f5d57da0920a5c",
    "xdelta3_darwin_x64": "b696be43d6b10ad5e1d4df987c69415ec8fe86d55f43452a382fe4736f3acf55",
    "xdelta3_linux_arm64": "630a51ac70910fbf63fae3e34e25fdea544807c3d4ed40199fe043f844a18430",
    "xdelta3_linux_x64": "e78bd1455091dfe4dd5f06773fe4333665424454a7274217cb0c26a2995552aa",
    "xdelta3_win_arm64": "4734924cc48de7305de6c76ba9f1f9704409efcffc0776c223d15eec205c2b54",
    "xdelta3_win_x64": "06e24bbefb3260242e5a183c81c8eef66734d595708a435d1df2087956438851",
}

PIN_META = {
    "unlaunch": {
        "repo": "edo9300/unlaunch-installer",
        "tag": "v2.6",
        "asset": "unlaunch-installer.dsi",
    },
    "twilight_7z": {
        "repo": "DS-Homebrew/TWiLightMenu",
        "tag": "v27.25.1",
        "asset": "TWiLightMenu-DSi.7z",
    },
    "twilight_vc_7z": {
        "repo": "DS-Homebrew/TWiLightMenu",
        "tag": "v27.25.1",
        "asset": "AddOn-VirtualConsole-DSi-or-Flashcard.7z",
    },
    "akmenu_next_flashcart": {
        "repo": "coderkei/akmenu-next",
        "tag": "v3.2.0",
        "asset": "akmenu-next-flashcart.zip",
    },
    "nds_bootstrap_zip": {
        "repo": "DS-Homebrew/nds-bootstrap",
        "tag": "v2.17.0",
        "asset": "nds-bootstrap.zip",
    },
    "godmode9i": {
        "repo": "DS-Homebrew/GodMode9i",
        "tag": "v3.10.0",
        "asset": "GodMode9i.dsi",
    },
    "ftpd": {"repo": "mtheall/ftpd", "tag": "v3.2.1", "asset": "ftpd.nds"},
    "pkmn_chest": {
        "repo": "Universal-Team/pkmn-chest",
        "tag": "v2.2",
        "asset": "pkmn-chest.nds",
    },
    "ndsi_savedumper": {
        "repo": "edo9300/ndsi-savedumper",
        "tag": "1.2",
        "asset": "savedumper.nds",
    },
    "ntm": {"repo": "Epicpkmn11/NTM", "tag": "v0.5.1", "asset": "NTM.dsi"},
    "rocket_video": {
        "repo": "RocketRobz/RocketVideoPlayer",
        "tag": "v2.3.1",
        "asset": "RocketVideoPlayer.dsi",
    },
    "ds_micpassthrough": {
        "repo": "korbosoft/ds-micpassthrough",
        "tag": "v3.0.0",
        "asset": "ds-micpassthrough.nds",
    },
    "dsfetch": {
        "repo": "xPsycho999/DSFetch",
        "tag": "v1.0.0",
        "asset": "DSFetch.nds",
    },
    "cart_flasher": {
        "repo": "tasken/cart-flasher",
        "tag": "v0.8-tinkatuff",
        "asset": "cart_flasher.nds",
    },
    "fastvideo_ds": {
        "repo": "Mathos42/FastVideoDSPlayer-2",
        "tag": "v2.5",
        "asset": "FastVideoDS.nds",
    },
    "dsidl": {"repo": "Epicpkmn11/dsidl", "tag": "v0.1.1", "asset": "dsidl.dsi"},
    "kekatsu": {
        "repo": "cavv-dev/Kekatsu-DS",
        "tag": "v1.2.0",
        "asset": "Kekatsu.nds",
    },
    "hiyacfw_7z": {
        "repo": "DS-Homebrew/hiyaCFW",
        "tag": "v1.6.2",
        "asset": "hiyaCFW.7z",
    },
    "twlmagician_macos": {
        "repo": "R-YaTian/TWLMagician",
        "tag": "v1.6.3",
        "asset": "TWLMagician_macOS_universal2_v1.6.3.zip",
    },
    "twlmagician_linux": {
        "repo": "R-YaTian/TWLMagician",
        "tag": "v1.6.3",
        "asset": "TWLMagician_Linux_Py3_v1.6.3.zip",
    },
    "twlmagician_win": {
        "repo": "R-YaTian/TWLMagician",
        "tag": "v1.6.3",
        "asset": "TWLMagician_Win_v1.6.3_x64.msi",
    },
    "n3ds_luma": {
        "repo": "LumaTeam/Luma3DS",
        "tag": "v13.5",
        "asset": "Luma3DSv13.5.zip",
    },
    "n3ds_godmode9": {
        "repo": "d0k3/GodMode9",
        "tag": "v2.2.3",
        "asset": "GodMode9-v2.2.3-20260331144941.zip",
    },
    "twilight_3ds_7z": {
        "repo": "DS-Homebrew/TWiLightMenu",
        "tag": "v27.25.1",
        "asset": "TWiLightMenu-3DS.7z",
    },
    "n3ds_boot9strap": {
        "repo": "SciresM/boot9strap",
        "tag": "1.4",
        "asset": "boot9strap-1.4.zip",
    },
    "n3ds_safeb9s": {
        "repo": "d0k3/SafeB9SInstaller",
        "tag": "v0.0.7",
        "asset": "SafeB9SInstaller-20170605-122940.zip",
    },
    "n3ds_otherapp": {
        "repo": "TuxSH/universal-otherapp",
        "tag": "v1.4.0",
        "asset": "otherapp.bin",
    },
    "n3ds_finalize_romfs": {
        "repo": "hacks-guide/finalize",
        "tag": "v1.10.4-hotfix7",
        "asset": "finalize.romfs",
    },
    "n3ds_finalize_helper": {
        "repo": "hacks-guide/finalize",
        "tag": "v1.10.4-hotfix7",
        "asset": "x_finalize_helper.firm",
    },
    "dspico_mass_storage": {
        "repo": "LNH-team/dspico-usb-examples",
        "tag": "v1.2.0",
        "asset": "mass-storage.nds",
    },
    "dspico_hybrid_uf2": {
        "repo": "coderkei/dspico-hybrid-fw",
        "tag": "1.4",
        "asset": "DSpico_Hybrid_B9S-1.3_GCD.uf2",
    },
    "xdelta3_darwin_arm64": {
        "repo": "jmacd/xdelta",
        "tag": "v3.3.0",
        "asset": "xdelta3-3.3.0-macos-arm64.tar.gz",
    },
    "xdelta3_darwin_x64": {
        "repo": "jmacd/xdelta",
        "tag": "v3.3.0",
        "asset": "xdelta3-3.3.0-macos-x86_64.tar.gz",
    },
    "xdelta3_linux_arm64": {
        "repo": "jmacd/xdelta",
        "tag": "v3.3.0",
        "asset": "xdelta3-3.3.0-linux-arm64.tar.gz",
    },
    "xdelta3_linux_x64": {
        "repo": "jmacd/xdelta",
        "tag": "v3.3.0",
        "asset": "xdelta3-3.3.0-linux-x86_64.tar.gz",
    },
    "xdelta3_win_arm64": {
        "repo": "jmacd/xdelta",
        "tag": "v3.3.0",
        "asset": "xdelta3-3.3.0-windows-arm64.zip",
    },
    "xdelta3_win_x64": {
        "repo": "jmacd/xdelta",
        "tag": "v3.3.0",
        "asset": "xdelta3-3.3.0-windows-x86_64.zip",
    },
}

URLS = {
    "pit_facebook": "https://dsi.cfw.guide/assets/files/memory_pit/768_1024/pit.bin",
    "pit_no_facebook": "https://dsi.cfw.guide/assets/files/memory_pit/256/pit.bin",
    "dumptool": "https://dsi.cfw.guide/assets/files/dumptool/boot.nds",
    "unlaunch": (
        "https://github.com/edo9300/unlaunch-installer/releases/download/v2.6/"
        "unlaunch-installer.dsi"
    ),
    "twilight_7z": (
        "https://github.com/DS-Homebrew/TWiLightMenu/releases/download/v27.25.1/"
        "TWiLightMenu-DSi.7z"
    ),
    "twilight_vc_7z": (
        "https://github.com/DS-Homebrew/TWiLightMenu/releases/download/v27.25.1/"
        "AddOn-VirtualConsole-DSi-or-Flashcard.7z"
    ),
    "akmenu_next_flashcart": (
        "https://github.com/coderkei/akmenu-next/releases/download/v3.2.0/"
        "akmenu-next-flashcart.zip"
    ),
    "nds_bootstrap_zip": (
        "https://github.com/DS-Homebrew/nds-bootstrap/releases/download/v2.17.0/"
        "nds-bootstrap.zip"
    ),
    "godmode9i": (
        "https://github.com/DS-Homebrew/GodMode9i/releases/download/v3.10.0/"
        "GodMode9i.dsi"
    ),
    "ftpd": "https://github.com/mtheall/ftpd/releases/download/v3.2.1/ftpd.nds",
    "pkmn_chest": (
        "https://github.com/Universal-Team/pkmn-chest/releases/download/v2.2/"
        "pkmn-chest.nds"
    ),
    "ndsi_savedumper": (
        "https://github.com/edo9300/ndsi-savedumper/releases/download/1.2/"
        "savedumper.nds"
    ),
    "ntm": "https://github.com/Epicpkmn11/NTM/releases/download/v0.5.1/NTM.dsi",
    "rocket_video": (
        "https://github.com/RocketRobz/RocketVideoPlayer/releases/download/v2.3.1/"
        "RocketVideoPlayer.dsi"
    ),
    "ds_micpassthrough": (
        "https://github.com/korbosoft/ds-micpassthrough/releases/download/v3.0.0/"
        "ds-micpassthrough.nds"
    ),
    "dsfetch": (
        "https://github.com/xPsycho999/DSFetch/releases/download/v1.0.0/DSFetch.nds"
    ),
    "cart_flasher": (
        "https://github.com/tasken/cart-flasher/releases/download/v0.8-tinkatuff/"
        "cart_flasher.nds"
    ),
    "fastvideo_ds": (
        "https://github.com/Mathos42/FastVideoDSPlayer-2/releases/download/v2.5/"
        "FastVideoDS.nds"
    ),
    "dsidl": (
        "https://github.com/Epicpkmn11/dsidl/releases/download/v0.1.1/dsidl.dsi"
    ),
    "kekatsu": (
        "https://github.com/cavv-dev/Kekatsu-DS/releases/download/v1.2.0/Kekatsu.nds"
    ),
    "hiyacfw_7z": (
        "https://github.com/DS-Homebrew/hiyaCFW/releases/download/v1.6.2/hiyaCFW.7z"
    ),
    "twlmagician_macos": (
        "https://github.com/R-YaTian/TWLMagician/releases/download/v1.6.3/"
        "TWLMagician_macOS_universal2_v1.6.3.zip"
    ),
    "twlmagician_linux": (
        "https://github.com/R-YaTian/TWLMagician/releases/download/v1.6.3/"
        "TWLMagician_Linux_Py3_v1.6.3.zip"
    ),
    "twlmagician_win": (
        "https://github.com/R-YaTian/TWLMagician/releases/download/v1.6.3/"
        "TWLMagician_Win_v1.6.3_x64.msi"
    ),
    "hiya_launcher_usa": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/8e56ef4f54d3ec9e6d7df482dfc43740a09ce5ee/"
        "launchers/USA"
    ),
    "hiya_launcher_eur": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/8e56ef4f54d3ec9e6d7df482dfc43740a09ce5ee/"
        "launchers/EUR"
    ),
    "hiya_launcher_jpn": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/8e56ef4f54d3ec9e6d7df482dfc43740a09ce5ee/"
        "launchers/JPN"
    ),
    "hiya_launcher_aus": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/8e56ef4f54d3ec9e6d7df482dfc43740a09ce5ee/"
        "launchers/AUS"
    ),
    "hiya_launcher_chn": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/8e56ef4f54d3ec9e6d7df482dfc43740a09ce5ee/"
        "launchers/CHN"
    ),
    "hiya_launcher_kor": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/8e56ef4f54d3ec9e6d7df482dfc43740a09ce5ee/"
        "launchers/KOR"
    ),
    "twlm_twltool_darwin": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/aae51f19947cb0739e47bb5e8a2f5ece75aa96c3/"
        "Darwin/twltool"
    ),
    "twlm_7za_darwin": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/aae51f19947cb0739e47bb5e8a2f5ece75aa96c3/"
        "Darwin/7za"
    ),
    "twlm_ndsblc_darwin": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/aae51f19947cb0739e47bb5e8a2f5ece75aa96c3/"
        "Darwin/ndsblc"
    ),
    "twlm_twltool_linux": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/52e736f188fca96d0b84aa874971b5abdf2da5a3/"
        "Linux/twltool"
    ),
    "twlm_7za_linux": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/52e736f188fca96d0b84aa874971b5abdf2da5a3/"
        "Linux/7za"
    ),
    "twlm_ndsblc_linux": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/52e736f188fca96d0b84aa874971b5abdf2da5a3/"
        "Linux/ndsblc"
    ),
    "twlm_twltool_win": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/0e1c21feafbddb5ba04792e32b04a7af3858d011/"
        "Windows/twltool.exe"
    ),
    "twlm_7z_win": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/d91a1ec0e85016fec0de923925d4057128638728/"
        "Windows/7z.exe"
    ),
    "twlm_7z_dll_win": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/d91a1ec0e85016fec0de923925d4057128638728/"
        "Windows/7z.dll"
    ),
    "twlm_fatcat_darwin": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/50a88877f37bb16273f79917e00c5338ab970a5a/"
        "Darwin/fatcat"
    ),
    "twlm_fatcat_linux": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/52e736f188fca96d0b84aa874971b5abdf2da5a3/"
        "Linux/fatcat"
    ),
    "twlm_fatcat_win": (
        "https://raw.githubusercontent.com/R-YaTian/TWLMagician/0e1c21feafbddb5ba04792e32b04a7af3858d011/"
        "Windows/fatcat.exe"
    ),
    "emu_gbarunner3": "https://files.deletecat.com/GBARunner3-hicode.zip",
    "emu_gbarunner2": (
        "https://github.com/unresolvedsymbol/GBARunner2-DSL-Enhanced/releases/"
        "download/v20201019-DSL_97447fe/GBARunner2_arm9dldi_ds.nds"
    ),
    "emu_gameyob": (
        "https://github.com/Stewmath/GameYob/releases/download/v0.5.2/gameyob.zip"
    ),
    "emu_nesds": (
        "https://github.com/DS-Homebrew/NesDS/releases/download/v2.1/nesDS.nds"
    ),
    "emu_stellads": (
        "https://github.com/wavemotion-dave/StellaDS/releases/download/8.5/"
        "StellaDS.nds"
    ),
    "emu_a5200ds": (
        "https://github.com/wavemotion-dave/A5200DS/releases/download/4.0/"
        "A5200DS.nds"
    ),
    "emu_a7800ds": (
        "https://github.com/wavemotion-dave/A7800DS/releases/download/5.3/"
        "A7800DS.nds"
    ),
    "emu_a8ds": (
        "https://github.com/wavemotion-dave/A8DS/releases/download/4.2/A8DS.nds"
    ),
    "emu_picodrive_twl": (
        "https://github.com/DS-Homebrew/PicoDriveTWL/releases/download/v2.0.2/"
        "PicoDriveTWL.nds"
    ),
    "emu_s8ds": (
        "https://github.com/FluBBaOfWard/S8DS/releases/download/v1.1.9/S8DS.zip"
    ),
    "emu_ngpds": (
        "https://github.com/FluBBaOfWard/NGPDS/releases/download/v0.6.0/NGPDS.zip"
    ),
    "emu_ngpds_settings": (
        "https://raw.githubusercontent.com/Sanrax/flashcart-guides/9b6f8d54c89ae76c834cc0332f33650ec4335fce/"
        "docs/assets/NGPDS/settings.cfg"
    ),
    "emu_nitrografx": (
        "https://github.com/FluBBaOfWard/NitroGrafx/releases/download/v0.9.2/"
        "NitroGrafx0_9_2.zip"
    ),
    "emu_colecods": (
        "https://github.com/wavemotion-dave/ColecoDS/releases/download/11.2/"
        "ColecoDS.nds"
    ),
    "emu_nintv_ds": (
        "https://github.com/wavemotion-dave/NINTV-DS/releases/download/6.4/"
        "NINTV-DS.nds"
    ),
    "emu_snemulds_06a": (
        "https://raw.githubusercontent.com/Sanrax/flashcart-guides/f41f657d508789199ba46f4100d4325e94d4600b/"
        "docs/assets/snemulds_0.6a.zip"
    ),
    "emu_snemulds_06d": (
        # Commit fixo: o arquivo foi trocado na branch master sem mudar de versão.
        "https://raw.githubusercontent.com/Sanrax/flashcart-guides/"
        "01c63c8d0da4f8405147a0bebb597f73e298cace/"
        "docs/assets/SNEmulDS-0.6d-NTR-TGDS1.65.zip"
    ),
    "emu_jenesisds": (
        "https://raw.githubusercontent.com/Sanrax/flashcart-guides/8c3d4abfd12bfcc5c84e800e97652c5d22ebda82/"
        "docs/assets/jenesisds_0.7.4.zip"
    ),
    "emu_neods": (
        "https://raw.githubusercontent.com/flashcarts/AOS/effd8fc6c7144d493edbbbad70e7b0d9d73b5bf7/"
        "extras/APP/NeoDS.nds"
    ),
    "emu_neods_ini": (
        "https://raw.githubusercontent.com/Sanrax/flashcart-guides/74ea63ac12022db6c0b53fdaf24a42c5703b5222/"
        "docs/assets/_NeoDS.ini"
    ),
    # Super-skaterhax: o guia oficial só publica neste endereço, sem versão na URL;
    # se o pacote for refeito, o pin falha até ser atualizado.
    # Soundhax: fixado no commit, porque o repositório não publica releases.
    "n3ds_luma": (
        "https://github.com/LumaTeam/Luma3DS/releases/download/v13.5/"
        "Luma3DSv13.5.zip"
    ),
    "n3ds_godmode9": (
        "https://github.com/d0k3/GodMode9/releases/download/v2.2.3/"
        "GodMode9-v2.2.3-20260331144941.zip"
    ),
    "twilight_3ds_7z": (
        "https://github.com/DS-Homebrew/TWiLightMenu/releases/download/v27.25.1/"
        "TWiLightMenu-3DS.7z"
    ),
    "n3ds_boot9strap": (
        "https://github.com/SciresM/boot9strap/releases/download/1.4/"
        "boot9strap-1.4.zip"
    ),
    "n3ds_safeb9s": (
        "https://github.com/d0k3/SafeB9SInstaller/releases/download/v0.0.7/"
        "SafeB9SInstaller-20170605-122940.zip"
    ),
    "n3ds_otherapp": (
        "https://github.com/TuxSH/universal-otherapp/releases/download/v1.4.0/"
        "otherapp.bin"
    ),
    "n3ds_finalize_romfs": (
        "https://github.com/hacks-guide/finalize/releases/download/v1.10.4-hotfix7/"
        "finalize.romfs"
    ),
    "n3ds_finalize_helper": (
        "https://github.com/hacks-guide/finalize/releases/download/v1.10.4-hotfix7/"
        "x_finalize_helper.firm"
    ),
    "n3ds_skaterhax_usa_v1117": (
        "https://hacksguidewiki.sfo3.digitaloceanspaces.com/hacksguidewiki/"
        "Super-skaterhax-usa-v11.17.zip"
    ),
    "n3ds_skaterhax_usa_pre17": (
        "https://hacksguidewiki.sfo3.digitaloceanspaces.com/hacksguidewiki/"
        "Super-skaterhax-usa-pre17.zip"
    ),
    "n3ds_skaterhax_eur_all": (
        "https://hacksguidewiki.sfo3.digitaloceanspaces.com/hacksguidewiki/"
        "Super-skaterhax-eur-all.zip"
    ),
    "n3ds_skaterhax_kor_pre17": (
        "https://hacksguidewiki.sfo3.digitaloceanspaces.com/hacksguidewiki/"
        "Super-skaterhax-kor-pre17.zip"
    ),
    "n3ds_soundhax_usa_n3ds": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-usa-n3ds.m4a"
    ),
    "n3ds_soundhax_usa_o3ds_pre21": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-usa-o3ds-pre2.1.m4a"
    ),
    "n3ds_soundhax_usa_o3ds_v21_22": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-usa-o3ds-v2.1and2.2.m4a"
    ),
    "n3ds_soundhax_usa_o3ds_v3_4": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-usa-o3ds-v3.xand4.x.m4a"
    ),
    "n3ds_soundhax_usa_o3ds_post5": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-usa-o3ds-post5.0.m4a"
    ),
    "n3ds_soundhax_eur_n3ds": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-eur-n3ds.m4a"
    ),
    "n3ds_soundhax_eur_o3ds_pre21": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-eur-o3ds-pre2.1.m4a"
    ),
    "n3ds_soundhax_eur_o3ds_v21_22": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-eur-o3ds-v2.1and2.2.m4a"
    ),
    "n3ds_soundhax_eur_o3ds_v3_4": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-eur-o3ds-v3.xand4.x.m4a"
    ),
    "n3ds_soundhax_eur_o3ds_post5": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-eur-o3ds-post5.0.m4a"
    ),
    "n3ds_soundhax_jpn_n3ds": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-jpn-n3ds.m4a"
    ),
    "n3ds_soundhax_jpn_o3ds_pre21": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-jpn-o3ds-pre2.1.m4a"
    ),
    "n3ds_soundhax_jpn_o3ds_v21_22": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-jpn-o3ds-v2.1and2.2.m4a"
    ),
    "n3ds_soundhax_jpn_o3ds_v3_4": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-jpn-o3ds-v3.xand4.x.m4a"
    ),
    "n3ds_soundhax_jpn_o3ds_post5": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-jpn-o3ds-post5.0.m4a"
    ),
    "n3ds_soundhax_kor_n3ds": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-kor-n3ds.m4a"
    ),
    "n3ds_soundhax_kor_o3ds_v3_4": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-kor-o3ds-v3.xand4.x.m4a"
    ),
    "n3ds_soundhax_kor_o3ds_post5": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-kor-o3ds-post5.0.m4a"
    ),
    "n3ds_soundhax_chn_o3ds_v3_4": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-chn-o3ds-v3.xand4.x.m4a"
    ),
    "n3ds_soundhax_chn_o3ds_post5": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-chn-o3ds-post5.0.m4a"
    ),
    "n3ds_soundhax_twn_o3ds_v3_4": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-twn-o3ds-v3.xand4.x.m4a"
    ),
    "n3ds_soundhax_twn_o3ds_post5": (
        "https://raw.githubusercontent.com/nedwill/soundhax/653cbccb96a3990f2a6cec03511d45db0ce814d3/"
        "soundhax-twn-o3ds-post5.0.m4a"
    ),
    "dspico_mass_storage": (
        "https://github.com/LNH-team/dspico-usb-examples/releases/download/v1.2.0/"
        "mass-storage.nds"
    ),
    "dspico_hybrid_uf2": (
        "https://github.com/coderkei/dspico-hybrid-fw/releases/download/1.4/"
        "DSpico_Hybrid_B9S-1.3_GCD.uf2"
    ),
    "xdelta3_darwin_arm64": (
        "https://github.com/jmacd/xdelta/releases/download/v3.3.0/"
        "xdelta3-3.3.0-macos-arm64.tar.gz"
    ),
    "xdelta3_darwin_x64": (
        "https://github.com/jmacd/xdelta/releases/download/v3.3.0/"
        "xdelta3-3.3.0-macos-x86_64.tar.gz"
    ),
    "xdelta3_linux_arm64": (
        "https://github.com/jmacd/xdelta/releases/download/v3.3.0/"
        "xdelta3-3.3.0-linux-arm64.tar.gz"
    ),
    "xdelta3_linux_x64": (
        "https://github.com/jmacd/xdelta/releases/download/v3.3.0/"
        "xdelta3-3.3.0-linux-x86_64.tar.gz"
    ),
    "xdelta3_win_arm64": (
        "https://github.com/jmacd/xdelta/releases/download/v3.3.0/"
        "xdelta3-3.3.0-windows-arm64.zip"
    ),
    "xdelta3_win_x64": (
        "https://github.com/jmacd/xdelta/releases/download/v3.3.0/"
        "xdelta3-3.3.0-windows-x86_64.zip"
    ),
}

FILENAMES = {
    "pit_facebook": "pit_facebook.bin",
    "pit_no_facebook": "pit_no_facebook.bin",
    "dumptool": "dumptool.nds",
    "unlaunch": "unlaunch.dsi",
    "twilight_7z": "TWiLightMenu-DSi.7z",
    "twilight_vc_7z": "AddOn-VirtualConsole-DSi-or-Flashcard.7z",
    "akmenu_next_flashcart": "akmenu-next-flashcart.zip",
    "nds_bootstrap_zip": "nds-bootstrap.zip",
    "godmode9i": "GodMode9i.dsi",
    "ftpd": "ftpd.nds",
    "pkmn_chest": "pkmn-chest.nds",
    "ndsi_savedumper": "savedumper.nds",
    "ntm": "NTM.dsi",
    "rocket_video": "RocketVideoPlayer.dsi",
    "ds_micpassthrough": "ds-micpassthrough.nds",
    "dsfetch": "DSFetch.nds",
    "cart_flasher": "cart_flasher.nds",
    "fastvideo_ds": "FastVideoDS.nds",
    "dsidl": "dsidl.dsi",
    "kekatsu": "Kekatsu.nds",
    "hiyacfw_7z": "hiyaCFW.7z",
    "twlmagician_macos": "TWLMagician_macOS_universal2_v1.6.3.zip",
    "twlmagician_linux": "TWLMagician_Linux_Py3_v1.6.3.zip",
    "twlmagician_win": "TWLMagician_Win_v1.6.3_x64.msi",
    "hiya_launcher_usa": "hiya_launcher_USA",
    "hiya_launcher_eur": "hiya_launcher_EUR",
    "hiya_launcher_jpn": "hiya_launcher_JPN",
    "hiya_launcher_aus": "hiya_launcher_AUS",
    "hiya_launcher_chn": "hiya_launcher_CHN",
    "hiya_launcher_kor": "hiya_launcher_KOR",
    "twlm_twltool_darwin": "twlm_darwin_twltool",
    "twlm_7za_darwin": "twlm_darwin_7za",
    "twlm_ndsblc_darwin": "twlm_darwin_ndsblc",
    "twlm_twltool_linux": "twlm_linux_twltool",
    "twlm_7za_linux": "twlm_linux_7za",
    "twlm_ndsblc_linux": "twlm_linux_ndsblc",
    "twlm_twltool_win": "twlm_win_twltool.exe",
    "twlm_7z_win": "twlm_win_7z.exe",
    "twlm_7z_dll_win": "twlm_win_7z.dll",
    "twlm_fatcat_darwin": "twlm_darwin_fatcat",
    "twlm_fatcat_linux": "twlm_linux_fatcat",
    "twlm_fatcat_win": "twlm_win_fatcat.exe",
    "emu_gbarunner3": "GBARunner3-hicode.zip",
    "emu_gbarunner2": "GBARunner2_arm9dldi_ds.nds",
    "emu_gameyob": "gameyob.zip",
    "emu_nesds": "nesDS.nds",
    "emu_stellads": "StellaDS.nds",
    "emu_a5200ds": "A5200DS.nds",
    "emu_a7800ds": "A7800DS.nds",
    "emu_a8ds": "A8DS.nds",
    "emu_picodrive_twl": "PicoDriveTWL.nds",
    "emu_s8ds": "S8DS.zip",
    "emu_ngpds": "NGPDS.zip",
    "emu_ngpds_settings": "ngpds_settings.cfg",
    "emu_nitrografx": "NitroGrafx0_9_2.zip",
    "emu_colecods": "ColecoDS.nds",
    "emu_nintv_ds": "NINTV-DS.nds",
    "emu_snemulds_06a": "snemulds_0.6a.zip",
    "emu_snemulds_06d": "SNEmulDS-0.6d-NTR-TGDS1.65.zip",
    "emu_jenesisds": "jenesisds_0.7.4.zip",
    "emu_neods": "NeoDS.nds",
    "emu_neods_ini": "_NeoDS.ini",
    "n3ds_luma": "Luma3DSv13.5.zip",
    "n3ds_godmode9": "GodMode9-v2.2.3.zip",
    "twilight_3ds_7z": "TWiLightMenu-3DS.7z",
    "n3ds_boot9strap": "boot9strap-1.4.zip",
    "n3ds_safeb9s": "SafeB9SInstaller-20170605-122940.zip",
    "n3ds_otherapp": "n3ds_otherapp_v1.4.0.bin",
    "n3ds_finalize_romfs": "n3ds_finalize_v1.10.4-hotfix7.romfs",
    "n3ds_finalize_helper": "n3ds_x_finalize_helper_v1.10.4-hotfix7.firm",
    "n3ds_skaterhax_usa_v1117": "Super-skaterhax-usa-v11.17.zip",
    "n3ds_skaterhax_usa_pre17": "Super-skaterhax-usa-pre17.zip",
    "n3ds_skaterhax_eur_all": "Super-skaterhax-eur-all.zip",
    "n3ds_skaterhax_kor_pre17": "Super-skaterhax-kor-pre17.zip",
    "n3ds_soundhax_usa_n3ds": "soundhax-usa-n3ds.m4a",
    "n3ds_soundhax_usa_o3ds_pre21": "soundhax-usa-o3ds-pre2.1.m4a",
    "n3ds_soundhax_usa_o3ds_v21_22": "soundhax-usa-o3ds-v2.1and2.2.m4a",
    "n3ds_soundhax_usa_o3ds_v3_4": "soundhax-usa-o3ds-v3.xand4.x.m4a",
    "n3ds_soundhax_usa_o3ds_post5": "soundhax-usa-o3ds-post5.0.m4a",
    "n3ds_soundhax_eur_n3ds": "soundhax-eur-n3ds.m4a",
    "n3ds_soundhax_eur_o3ds_pre21": "soundhax-eur-o3ds-pre2.1.m4a",
    "n3ds_soundhax_eur_o3ds_v21_22": "soundhax-eur-o3ds-v2.1and2.2.m4a",
    "n3ds_soundhax_eur_o3ds_v3_4": "soundhax-eur-o3ds-v3.xand4.x.m4a",
    "n3ds_soundhax_eur_o3ds_post5": "soundhax-eur-o3ds-post5.0.m4a",
    "n3ds_soundhax_jpn_n3ds": "soundhax-jpn-n3ds.m4a",
    "n3ds_soundhax_jpn_o3ds_pre21": "soundhax-jpn-o3ds-pre2.1.m4a",
    "n3ds_soundhax_jpn_o3ds_v21_22": "soundhax-jpn-o3ds-v2.1and2.2.m4a",
    "n3ds_soundhax_jpn_o3ds_v3_4": "soundhax-jpn-o3ds-v3.xand4.x.m4a",
    "n3ds_soundhax_jpn_o3ds_post5": "soundhax-jpn-o3ds-post5.0.m4a",
    "n3ds_soundhax_kor_n3ds": "soundhax-kor-n3ds.m4a",
    "n3ds_soundhax_kor_o3ds_v3_4": "soundhax-kor-o3ds-v3.xand4.x.m4a",
    "n3ds_soundhax_kor_o3ds_post5": "soundhax-kor-o3ds-post5.0.m4a",
    "n3ds_soundhax_chn_o3ds_v3_4": "soundhax-chn-o3ds-v3.xand4.x.m4a",
    "n3ds_soundhax_chn_o3ds_post5": "soundhax-chn-o3ds-post5.0.m4a",
    "n3ds_soundhax_twn_o3ds_v3_4": "soundhax-twn-o3ds-v3.xand4.x.m4a",
    "n3ds_soundhax_twn_o3ds_post5": "soundhax-twn-o3ds-post5.0.m4a",
    "dspico_mass_storage": "mass-storage.nds",
    "dspico_hybrid_uf2": "DSpico_Hybrid_B9S-1.3_GCD.uf2",
    "xdelta3_darwin_arm64": "xdelta3-3.3.0-macos-arm64.tar.gz",
    "xdelta3_darwin_x64": "xdelta3-3.3.0-macos-x86_64.tar.gz",
    "xdelta3_linux_arm64": "xdelta3-3.3.0-linux-arm64.tar.gz",
    "xdelta3_linux_x64": "xdelta3-3.3.0-linux-x86_64.tar.gz",
    "xdelta3_win_arm64": "xdelta3-3.3.0-windows-arm64.zip",
    "xdelta3_win_x64": "xdelta3-3.3.0-windows-x86_64.zip",
}

MIN_SIZES = {
    "pit_facebook": 48032,
    "pit_no_facebook": 48032,
    "dumptool": 1024,
    "unlaunch": 1024,
    "twilight_7z": 1024 * 100,
    "twilight_vc_7z": 1024 * 100,
    "akmenu_next_flashcart": 1024 * 1024,
    "nds_bootstrap_zip": 1024 * 100,
    "godmode9i": 1024,
    "ftpd": 1024,
    "pkmn_chest": 1024 * 100,
    "ndsi_savedumper": 1024,
    "ntm": 1024,
    "rocket_video": 1024,
    "ds_micpassthrough": 1024,
    "dsfetch": 1024,
    "cart_flasher": 1024,
    "fastvideo_ds": 1024,
    "dsidl": 1024,
    "kekatsu": 1024,
    "hiyacfw_7z": 1024 * 50,
    "twlmagician_macos": 1024 * 100,
    "twlmagician_linux": 1024 * 100,
    "twlmagician_win": 1024 * 100,
    "pico_launcher": 1024 * 50,
    "pico_loader_dspico": 1024 * 10,
    "pico_launcher_enhanced": 1024 * 50,
    "pico_loader_enhanced_dspico": 1024 * 10,
    "hiya_launcher_usa": 1024,
    "hiya_launcher_eur": 1024,
    "hiya_launcher_jpn": 1024,
    "hiya_launcher_aus": 1024,
    "hiya_launcher_chn": 1024,
    "hiya_launcher_kor": 1024,
    "twlm_twltool_darwin": 1024 * 50,
    "twlm_7za_darwin": 1024 * 100,
    "twlm_ndsblc_darwin": 1024 * 10,
    "twlm_twltool_linux": 1024 * 50,
    "twlm_7za_linux": 1024 * 100,
    "twlm_ndsblc_linux": 1024 * 10,
    "twlm_twltool_win": 1024 * 50,
    "twlm_7z_win": 1024 * 100,
    "twlm_7z_dll_win": 1024 * 100,
    "twlm_fatcat_darwin": 1024 * 100,
    "twlm_fatcat_linux": 1024 * 50,
    "twlm_fatcat_win": 1024 * 100,
    "emu_gbarunner3": 1024 * 50,
    "emu_gbarunner2": 1024 * 50,
    "emu_gameyob": 1024 * 50,
    "emu_nesds": 1024 * 50,
    "emu_stellads": 1024 * 100,
    "emu_a5200ds": 1024 * 50,
    "emu_a7800ds": 1024 * 50,
    "emu_a8ds": 1024 * 50,
    "emu_picodrive_twl": 1024 * 50,
    "emu_s8ds": 1024 * 50,
    "emu_ngpds": 1024 * 10,
    "emu_ngpds_settings": 64,
    "emu_nitrografx": 1024 * 50,
    "emu_colecods": 1024 * 100,
    "emu_nintv_ds": 1024 * 50,
    "emu_snemulds_06a": 1024 * 50,
    "emu_snemulds_06d": 1024 * 50,
    "emu_jenesisds": 1024 * 50,
    "emu_neods": 1024 * 50,
    "emu_neods_ini": 8,
    "n3ds_luma": 1024 * 100,
    "n3ds_godmode9": 1024 * 500,
    "twilight_3ds_7z": 1024 * 1024,
    "n3ds_boot9strap": 1024 * 5,
    "n3ds_safeb9s": 1024 * 100,
    "n3ds_otherapp": 1024 * 10,
    "n3ds_finalize_romfs": 1024 * 1024,
    "n3ds_finalize_helper": 1024 * 100,
    "n3ds_skaterhax_usa_v1117": 1024 * 100,
    "n3ds_skaterhax_usa_pre17": 1024 * 100,
    "n3ds_skaterhax_eur_all": 1024 * 100,
    "n3ds_skaterhax_kor_pre17": 1024 * 100,
    "n3ds_soundhax_usa_n3ds": 2048,
    "n3ds_soundhax_usa_o3ds_pre21": 2048,
    "n3ds_soundhax_usa_o3ds_v21_22": 2048,
    "n3ds_soundhax_usa_o3ds_v3_4": 2048,
    "n3ds_soundhax_usa_o3ds_post5": 2048,
    "n3ds_soundhax_eur_n3ds": 2048,
    "n3ds_soundhax_eur_o3ds_pre21": 2048,
    "n3ds_soundhax_eur_o3ds_v21_22": 2048,
    "n3ds_soundhax_eur_o3ds_v3_4": 2048,
    "n3ds_soundhax_eur_o3ds_post5": 2048,
    "n3ds_soundhax_jpn_n3ds": 2048,
    "n3ds_soundhax_jpn_o3ds_pre21": 2048,
    "n3ds_soundhax_jpn_o3ds_v21_22": 2048,
    "n3ds_soundhax_jpn_o3ds_v3_4": 2048,
    "n3ds_soundhax_jpn_o3ds_post5": 2048,
    "n3ds_soundhax_kor_n3ds": 2048,
    "n3ds_soundhax_kor_o3ds_v3_4": 2048,
    "n3ds_soundhax_kor_o3ds_post5": 2048,
    "n3ds_soundhax_chn_o3ds_v3_4": 2048,
    "n3ds_soundhax_chn_o3ds_post5": 2048,
    "n3ds_soundhax_twn_o3ds_v3_4": 2048,
    "n3ds_soundhax_twn_o3ds_post5": 2048,
    "dspico_mass_storage": 1024 * 10,
    "dspico_hybrid_uf2": 1024 * 512,
    "xdelta3_darwin_arm64": 1024 * 100,
    "xdelta3_darwin_x64": 1024 * 100,
    "xdelta3_linux_arm64": 1024 * 100,
    "xdelta3_linux_x64": 1024 * 100,
    "xdelta3_win_arm64": 1024 * 100,
    "xdelta3_win_x64": 1024 * 100,
}


# --- Pacotes DSPico: fonte única em core/data/upstreams.lock.json ---------------
# Launcher/Loader oficiais (LNH-team) e Enhanced (rasalopa). Não editar aqui:
# atualizar com tools/sync_upstreams.py --apply.
def _merge_upstream_pins() -> None:
    from core.upstreams import pinned_assets

    for key, pin in pinned_assets().items():
        PINNED_SHA256[key] = pin["sha256"]
        PIN_META[key] = {"repo": pin["repo"], "tag": pin["tag"], "asset": pin["asset"]}
        URLS[key] = pin["url"]
        FILENAMES[key] = pin["asset"]


_merge_upstream_pins()


# --- Repositório e tag dos demais assets do GitHub ------------------------------
# Emuladores e outros pins só com URL: o canal latest compara a tag publicada com
# a do pin, então ela é lida da própria URL para não existir em dois lugares.
def _fill_release_meta() -> None:
    import re

    pattern = re.compile(
        r"https://github\.com/([^/]+/[^/]+)/releases/download/([^/]+)/([^/]+)"
    )
    for key, url in URLS.items():
        match = pattern.fullmatch(url) if isinstance(url, str) else None
        if match and key not in PIN_META:
            repo, tag, asset = match.groups()
            PIN_META[key] = {"repo": repo, "tag": tag, "asset": asset}


_fill_release_meta()
