import os
import re
import shutil

from core.logging_util import emit_log
from core.n3ds_card import CARD_DIRS as N3DS_CARD_DIRS
from core.progress import OperationCancelled, ProgressTracker, check_cancelled
from core.sdio import sync_volume

# Títulos por Game Code (4 caracteres no cabeçalho NDS), conferidos no GameTDB
# (https://www.gametdb.com/dstdb.txt?LANG=EN).
KNOWN_GAME_CODES = {
    "AMCE": "Mario Kart DS",
    "YLGE": "LEGO Star Wars - The Complete Saga",
    "YLJE": "LEGO Indiana Jones - The Original Adventures",
    "ACVE": "Castlevania - Dawn of Sorrow",
    "ADME": "Animal Crossing - Wild World",
    "AWRE": "Advance Wars - Dual Strike",
    "AEKE": "Age of Empires - The Age of Kings",
    "YF4E": "Final Fantasy IV",
    "AXFE": "Final Fantasy XII - Revenant Wings",
    "AFXE": "Final Fantasy Crystal Chronicles - Rings of Fate",
    "ANDE": "Brain Age",
    "AYAE": "Big Brain Academy",
    "ABME": "Bomberman (US)",
    "ABMP": "Bomberman (EU)",
    "CR8P": "Crash - Mind Over Mutant",
    "AQJP": "Crash of the Titans",
    "YKFH": "Kung Fu Panda",
    "YQ3H": "Shrek - Ogres & Dronkeys",
    "AS3P": "Shrek SuperSlam",
    "ASQP": "Sudoku Master",
    "YWZP": "Zubo",
    "BEGP": "Jewel Master - Cradle of Egypt",
    "CRAX": "Jewel Master - Cradle of Rome",
    "YJQX": "Jewel Quest - Expeditions",
    "AU5P": "Uno 52",
    "AGEE": "GoldenEye - Rogue Agent",
    "AI8E": "Brothers in Arms DS",
    "YAHE": "Assassins Creed - Altairs Chronicles",
    "YYKE": "Trauma Center - Under the Knife 2",
    "YISE": "My Spanish Coach",
    "A2WE": "The Chronicles of Narnia",
    "AHBE": "4 Game Fun Pack - Monopoly, Boggle, Yahtzee, Battleship",
    "CEOD": "Emergency DS",
    "YKTJ": "Taiko no Tatsujin DS",
    "CW8E": "Winter Sports 2 - The Next Challenge",
    "CM5P": "Monster Jam - Urban Assault",
    "CMLE": "Major League Baseball 2K9",
    "YTLH": "THINK - Train Your Brain",
    "A2DE": "New Super Mario Bros",
    "APAE": "Pokemon Pearl",
    "ADAE": "Pokemon Diamond",
    "CPUE": "Pokemon Platinum",
    "IPKE": "Pokemon HeartGold",
    "IPGE": "Pokemon SoulSilver",
    "IRBO": "Pokemon Black",
    "IRAO": "Pokemon White",
    "AZEE": "The Legend of Zelda - Phantom Hourglass",
    "BKIE": "The Legend of Zelda - Spirit Tracks",
    "ASME": "Super Mario 64 DS",
    "CLJE": "Mario & Luigi - Bowsers Inside Story",
    "ARME": "Mario & Luigi - Partners in Time",
    "B3RE": "Pokemon Ranger",
    "YQUE": "Chrono Trigger",
}

# Layouts de organização (escolha do usuário)
LAYOUT_CONSOLE = "console"  # /roms/<plat>/jogo — padrão TWiLight
LAYOUT_FRANCHISE = "franchise"  # /roms/<franquia>/jogo
LAYOUT_BOTH = "both"  # /roms/<plat>/<franquia>/jogo
LAYOUT_MODES = frozenset({LAYOUT_CONSOLE, LAYOUT_FRANCHISE, LAYOUT_BOTH})
LAYOUT_ALIASES = {
    "platform": LAYOUT_CONSOLE,
    "plataforma": LAYOUT_CONSOLE,
    "franquia": LAYOUT_FRANCHISE,
    "series": LAYOUT_FRANCHISE,
    "ambos": LAYOUT_BOTH,
    "console_franchise": LAYOUT_BOTH,
    "platform_then_franchise": LAYOUT_BOTH,
}
UNKNOWN_FRANCHISE = "Outros"

# Franquia por Game Code NDS (quando o título limpo não chega)
FRANCHISE_BY_CODE = {
    "AMCE": "Mario",
    "A2DE": "Mario",
    "ASME": "Mario",
    "CLJE": "Mario",
    "ARME": "Mario",
    "APAE": "Pokemon",
    "ADAE": "Pokemon",
    "CPUE": "Pokemon",
    "IPKE": "Pokemon",
    "IPGE": "Pokemon",
    "IRBO": "Pokemon",
    "IRAO": "Pokemon",
    "B3RE": "Pokemon",
    "AZEE": "Zelda",
    "BKIE": "Zelda",
    "ADME": "Animal Crossing",
    "ACVE": "Castlevania",
    "YF4E": "Final Fantasy",
    "AXFE": "Final Fantasy",
    "AFXE": "Final Fantasy",
    "AWRE": "Advance Wars",
    "YQUE": "Chrono",
    "YLGE": "LEGO",
    "YLJE": "LEGO",
    "CR8P": "Crash",
    "AQJP": "Crash",
    "YAHE": "Assassins Creed",
    "AGEE": "James Bond",
    "ABME": "Bomberman",
    "ABMP": "Bomberman",
    "ANDE": "Brain Training",
    "AYAE": "Brain Training",
    "YYKE": "Trauma Center",
    "YQ3H": "Shrek",
    "AS3P": "Shrek",
}

# Padrões no nome (ordem = prioridade). Pastas FAT-safe.
_FRANCHISE_PATTERN_SPECS = (
    (r"pok[eé]mon|pkmn|vers[aã]o\s*(azul|vermelha?|amarela|cristal|ouro|prata)|rede\s*de\s*batalha", "Pokemon"),
    (r"mario\s*&\s*luigi|new\s*super\s*mario|super\s*mario|mario\s*kart|mario\s*party|\bmario\b|\bluigi\b|yoshi|wario(?!\s*ware)|donkey\s*kong", "Mario"),
    (r"wario\s*ware|warioware", "WarioWare"),
    (r"zelda|phantom\s*hourglass|spirit\s*tracks|minish\s*cap|link'?s?\s*awakening|oracle\s*of\s*(ages|seasons)|a\s*link\s*to\s*the\s*past", "Zelda"),
    (r"kirby", "Kirby"),
    (r"metroid", "Metroid"),
    (r"animal\s*crossing", "Animal Crossing"),
    (r"castlevania", "Castlevania"),
    (r"final\s*fantasy", "Final Fantasy"),
    (r"fire\s*emblem", "Fire Emblem"),
    (r"mega\s*man|rockman|battle\s*network", "Mega Man"),
    (r"\bsonic\b", "Sonic"),
    (r"dragon\s*quest", "Dragon Quest"),
    (r"ace\s*attorney|phoenix\s*wright|gyakuten", "Ace Attorney"),
    (r"professor\s*layton|\blayton\b", "Professor Layton"),
    (r"harvest\s*moon|story\s*of\s*seasons|rune\s*factory", "Harvest Moon"),
    (r"\blego\b", "LEGO"),
    (r"\bcrash\b", "Crash"),
    (r"\bspyro\b", "Spyro"),
    (r"tony\s*hawk", "Tony Hawk"),
    (r"need\s*for\s*speed|\bnfs\b", "Need for Speed"),
    (r"grand\s*theft\s*auto|\bgta\b", "Grand Theft Auto"),
    (r"call\s*of\s*duty|\bcod\b", "Call of Duty"),
    (r"assassin'?s?\s*creed", "Assassins Creed"),
    (r"resident\s*evil|biohazard", "Resident Evil"),
    (r"silent\s*hill", "Silent Hill"),
    (r"kingdom\s*hearts", "Kingdom Hearts"),
    (r"chrono\s*trigger|chrono\s*cross", "Chrono"),
    (r"bomberman", "Bomberman"),
    (r"advance\s*wars", "Advance Wars"),
    (r"brain\s*age|brain\s*training|dr\.?\s*kawashima", "Brain Training"),
    (r"nintendogs", "Nintendogs"),
    (r"cooking\s*mama", "Cooking Mama"),
    (r"style\s*savvy|girls\s*mode", "Style Savvy"),
    (r"trauma\s*center", "Trauma Center"),
    (r"yu-?gi-?oh", "Yu-Gi-Oh"),
    (r"digimon", "Digimon"),
    (r"\bnaruto\b", "Naruto"),
    (r"one\s*piece", "One Piece"),
    (r"dragon\s*ball", "Dragon Ball"),
    (r"\bshrek\b", "Shrek"),
    (r"\bbarbie\b", "Barbie"),
    (r"ben\s*10", "Ben 10"),
    (r"spider-?man|spiderman", "Spider-Man"),
    (r"\bbatman\b", "Batman"),
    (r"star\s*wars", "Star Wars"),
    (r"james\s*bond|goldeneye|\b007\b", "James Bond"),
    (r"the\s*sims|\bsims\b", "The Sims"),
    (r"\btetris\b", "Tetris"),
    (r"pac-?man", "Pac-Man"),
    (r"\brayman\b", "Rayman"),
    (r"prince\s*of\s*persia", "Prince of Persia"),
    (r"tomb\s*raider", "Tomb Raider"),
    (r"metal\s*gear", "Metal Gear"),
    (r"\bdisney\b", "Disney"),
)

FRANCHISE_PATTERNS = tuple(
    (re.compile(pat, re.IGNORECASE), name) for pat, name in _FRANCHISE_PATTERN_SPECS
)

# Extensão → pasta TWiLight Menu++ (/roms/<plataforma>/)
# Pastas alinhadas ao add-on Virtual Console (DSi/Flashcard) + base TWiLight
PLATFORM_BY_EXT = {
    ".nds": "nds",
    ".dsi": "dsi",
    ".ids": "nds",
    ".srl": "nds",
    ".app": "dsi",
    ".gba": "gba",
    ".agb": "gba",
    ".mb": "gba",
    ".gb": "gb",
    ".gbc": "gbc",
    ".sgb": "gb",
    ".nes": "nes",
    ".fds": "nes",  # Famicom Disk System — pasta oficial é /roms/nes/
    ".unf": "nes",
    ".smc": "snes",
    ".sfc": "snes",
    ".fig": "snes",
    ".md": "gen",
    ".gen": "gen",
    ".smd": "gen",
    ".bin": None,  # ambíguo — resolvido por pasta de origem
    ".sms": "sms",
    ".gg": "gg",
    ".sg": "sg",
    ".pce": "tg16",  # PC Engine / TurboGrafx-16 (pasta oficial do VC)
    ".sgx": "tg16",
    ".a26": "a26",
    ".a52": "a52",
    ".a78": "a78",
    ".col": "col",
    ".msx": "msx",
    ".m5": "m5",
    ".int": "int",
    ".dsk": "cpc",
    ".min": "min",  # Pokémon Mini (PokeMini)
    ".rom": None,  # ambíguo
    ".ngp": "ngp",
    ".ngc": "ngp",
    ".ws": "ws",
    ".wsc": "ws",
    ".xex": "xex",
    ".atr": "xex",
}

# Pastas /roms/ a criar no SD (base TWiLight + Virtual Console + extras)
# Fonte: AddOn-VirtualConsole-DSi-Flashcard + TWiLightMenu-DSi + emuladores no add-on
TWILIGHT_ROM_FOLDERS = (
    # Base
    "nds",
    "gba",
    "dsi",
    # Game Boy (oficial mistura GB/GBC/SGB em gb; gbc fica como alias útil)
    "gb",
    "gbc",
    # Virtual Console (pastas do add-on oficial)
    "nes",
    "snes",
    "gen",
    "gg",
    "sms",
    "sg",
    "a26",
    "a52",
    "a78",
    "col",
    "cpc",
    "m5",
    "ngp",
    "tg16",
    "ws",
    # Emuladores no add-on sem pasta no zip / aliases
    "int",
    "msx",
    "xex",
    "min",
    "pce",  # alias legado → preferir tg16 ao organizar
    "fds",
    # Utilitários
    "apps",
    "bios",
    "saves",
)

# Pastas do sistema / CFW que nunca devem ser varridas como “jogos soltos”
SKIP_DIR_NAMES = {
    "_nds",
    "_pico",
    "_SYSTEM_",
    "MOONSHL",
    "title",
    "ticket",
    "sys",
    "shared1",
    "shared2",
    "hiya",
    "photo",
    "private",
    "DCIM",
    "Nintendo DSi",
    # Dados do 3DS: jogos instalados e saves, Luma3DS, GodMode9, boot9strap.
    "Nintendo 3DS",
    "luma",
    "gm9",
    "boot9strap",
    "System Volume Information",
    ".Trash",
    ".Trashes",
    ".fseventsd",
    ".Spotlight-V100",
}

# FAT não diferencia maiúsculas. Inclui as pastas do cartão de um 3DS, que ficam
# fora de SKIP_DIR_NAMES porque o DSPico usa aquela lista para pastas de jogos.
_SKIP_DIRS_LOWER = frozenset(n.lower() for n in SKIP_DIR_NAMES) | N3DS_CARD_DIRS


def _is_skipped_dir(name: str) -> bool:
    return name.startswith(".") or name.lower() in _SKIP_DIRS_LOWER


# Saves de bateria / SRAM (NDS, GBA, GameYob, nesDS, SNEmulDS, jEnesis, …)
SAVE_EXTS = {
    ".sav",
    ".srm",
    ".sa1",
    ".sa2",
    ".duc",
    ".dss",
    ".dsv",
    ".mcr",
    ".eep",
    ".fla",
    ".rtc",
    ".pub",  # DSiWare
    ".prv",
    # GameYob save states (ao lado da ROM)
    ".yss",
    ".ys0",
    ".ys1",
    ".ys2",
    ".ys3",
    ".ys4",
    ".ys5",
    ".ys6",
    ".ys7",
    ".ys8",
    ".ys9",
}

# Sidecars com o mesmo stem (cheats, hashes, configs) — movidos com a ROM
EXTRA_SIDECAR_EXTS = frozenset({".sha1", ".md5", ".cht", ".xml", ".dpi", ".cfg"})

JUNK_EXTS = {".nfo", ".sfv", ".diz", ".jpg", ".jpeg", ".png", ".cc", ".db", ".txt", ".url", ".html", ".htm"}


def is_save_ext(ext: str) -> bool:
    """True para saves/SRAM/estados de emulador (incl. GameYob .yss / .ysN)."""
    if not ext or not isinstance(ext, str):
        return False
    low = ext.lower() if ext.startswith(".") else f".{ext.lower()}"
    if low in SAVE_EXTS:
        return True
    # .ysN futuros / variantes
    if len(low) == 4 and low.startswith(".ys") and low[3].isdigit():
        return True
    return False


def is_companion_ext(ext: str) -> bool:
    """Save ou sidecar que deve seguir a ROM na organização."""
    if not ext or not isinstance(ext, str):
        return False
    low = ext.lower() if ext.startswith(".") else f".{ext.lower()}"
    return is_save_ext(low) or low in EXTRA_SIDECAR_EXTS


_STATE_EXT_RE = re.compile(r"\.ys[s0-9]$", re.IGNORECASE)

SAVES_DIRNAME = "saves"

# SAVE_LOCATION em /_nds/TWiLightMenu/settings.ini
SAVE_LOCATION_SAVES_FOLDER = 0  # <pasta da ROM>/saves/ (padrão do TWiLight)
SAVE_LOCATION_ROM_FOLDER = 1  # ao lado da ROM
SAVE_LOCATION_SHARED_FOLDER = 2

# Só o nds-bootstrap obedece a SAVE_LOCATION. O GBARunner2, o GBARunner3 e o modo
# nativo do Slot-2 trocam a extensão da ROM por .sav e abrem o arquivo ao lado
# dela: um save de GBA em saves/ não seria lido.
_SAVES_FOLDER_PLATFORMS = frozenset({"nds", "dsi"})

# Formatos que só um sistema usa: decidem o dono quando duas ROMs de sistemas
# diferentes têm o mesmo nome na mesma pasta. ".sav" serve a vários.
_SAVE_EXT_FAMILY = {
    ".dsv": "nds",
    ".duc": "nds",
    ".dss": "nds",
    ".pub": "nds",
    ".prv": "nds",
}


def is_battery_save_ext(ext: str) -> bool:
    """Save do jogo, sem os estados do GameYob (.yss, .ys0 a .ys9)."""
    return is_save_ext(ext) and not _STATE_EXT_RE.search(ext)


def save_family(platform) -> str:
    """Agrupa as plataformas que dividem formato de save."""
    if platform in ("nds", "dsi", "apps", "dsiware"):
        return "nds"
    if platform in ("gb", "gbc"):
        return "gb"
    return platform or ""


def companion_family(suffix: str, in_saves_folder: bool = False):
    """Sistema indicado pelo sufixo (``.gg.sav``, ``.ys0``, ``.dsv``) ou None.

    ``in_saves_folder``: o arquivo está em ``<pasta da ROM>/saves/``, usada só por NDS/DSi.
    """
    inner, dot, last = suffix.lower().rpartition(".")
    ext = f"{dot}{last}"
    if PLATFORM_BY_EXT.get(inner):
        return save_family(PLATFORM_BY_EXT[inner])
    if _STATE_EXT_RE.search(ext):
        return "gb"
    if in_saves_folder and is_battery_save_ext(ext):
        return "nds"
    return _SAVE_EXT_FAMILY.get(ext)


def _child_ci(parent: str, name: str) -> str:
    """Caminho de ``name`` em ``parent`` sem diferenciar maiúsculas ("" se não existir)."""
    try:
        for entry in os.listdir(parent):
            if entry.lower() == name.lower():
                return os.path.join(parent, entry)
    except OSError:
        pass
    return ""


def _twilight_save_location(mount_path: str) -> int:
    """SAVE_LOCATION do TWiLight Menu++ neste cartão; 0 se ausente ou inválido."""
    path = mount_path
    for part in ("_nds", "TWiLightMenu", "settings.ini"):
        path = _child_ci(path, part)
        if not path:
            return SAVE_LOCATION_SAVES_FOLDER
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read(256 * 1024)
    except OSError:
        return SAVE_LOCATION_SAVES_FOLDER
    m = re.search(r"^[ \t]*SAVE_LOCATION[ \t]*=[ \t]*(\d+)", text, re.IGNORECASE | re.MULTILINE)
    value = m.group(1) if m else ""
    if value == "1":
        return SAVE_LOCATION_ROM_FOLDER
    if value == "2":
        return SAVE_LOCATION_SHARED_FOLDER
    return SAVE_LOCATION_SAVES_FOLDER


def companion_dir(rom_dir: str, roms_root: str, platform, suffix: str, save_location: int) -> str:
    """Pasta do save ou sidecar de uma ROM que está em ``rom_dir``."""
    ext = f".{suffix.rpartition('.')[2]}"
    if platform in _SAVES_FOLDER_PLATFORMS and is_battery_save_ext(ext):
        if save_location == SAVE_LOCATION_SAVES_FOLDER:
            return os.path.join(rom_dir, SAVES_DIRNAME)
        if save_location == SAVE_LOCATION_SHARED_FOLDER:
            return os.path.join(roms_root, SAVES_DIRNAME)
    return rom_dir


def companion_index_keys(filename: str):
    """
    Pares (stem_lower, suffix) para indexar um sidecar.
    Cobre S8DS: Pokemon.gg.sav ↔ ROM Pokemon.gg (suffix .sav) e Pokemon (suffix .gg.sav).
    """
    if not filename or not isinstance(filename, str):
        return []
    stem, ext = os.path.splitext(filename)
    ext_l = ext.lower()
    if not is_companion_ext(ext_l):
        return []
    keys = [(stem.lower(), ext_l)]
    inner, mid = os.path.splitext(stem)
    mid_l = mid.lower()
    if mid_l and PLATFORM_BY_EXT.get(mid_l):
        keys.append((inner.lower(), mid_l + ext_l))
    return keys


# Pastas de utilidade sob /roms/ — nunca apagar mesmo vazias.
UTILITY_ROM_FOLDERS = frozenset({"apps", "saves", "bios"})


def ensure_twilight_rom_folders(mount_path: str) -> list[str]:
    """Cria /roms/<pasta>/ para todas as plataformas do kit. Devolve pastas criadas."""
    roms_root = os.path.join(mount_path, "roms")
    created = []
    for name in TWILIGHT_ROM_FOLDERS:
        path = os.path.join(roms_root, name)
        if not os.path.isdir(path):
            os.makedirs(path, exist_ok=True)
            created.append(name)
        else:
            os.makedirs(path, exist_ok=True)
    return created


def ensure_layout_rom_folders(mount_path: str, layout=LAYOUT_CONSOLE) -> list[str]:
    """
    Garante pastas base conforme o layout de organização.
    - console / both: conjunto TWiLight completo (plataformas + utilitários)
    - franchise: só apps / saves / bios (franquias criadas ao mover jogos)
    """
    mode = normalize_layout(layout) or LAYOUT_CONSOLE
    if mode in (LAYOUT_CONSOLE, LAYOUT_BOTH):
        return ensure_twilight_rom_folders(mount_path)
    roms_root = os.path.join(mount_path, "roms")
    os.makedirs(roms_root, exist_ok=True)
    created = []
    for name in sorted(UTILITY_ROM_FOLDERS):
        path = os.path.join(roms_root, name)
        if not os.path.isdir(path):
            os.makedirs(path, exist_ok=True)
            created.append(name)
        else:
            os.makedirs(path, exist_ok=True)
    return created


def prune_empty_dirs(
    mount_path: str, layout=LAYOUT_CONSOLE, log_callback=None, touched_dirs=()
) -> int:
    """
    Remove pastas vazias sob /roms/ (após organizar).
    Conserva /roms/, pastas de utilidade e — em layout console/both —
    pastas canónicas de plataforma diretamente sob /roms/.
    Em layout franchise, pastas de console vazias (nds, gba, …) são removidas.
    Fora de /roms/ só saem as pastas de ``touched_dirs``, de onde a organização
    tirou arquivos: uma pasta que já estava vazia pertence a outro programa.
    Nunca toca em pastas de sistema (SKIP_DIR_NAMES / 3DS / ocultas).
    """
    log = (lambda msg: emit_log(log_callback, msg)) if log_callback else (lambda _msg: None)
    mode = normalize_layout(layout) or LAYOUT_CONSOLE

    try:
        mount_real = os.path.realpath(mount_path)
        roms_root = os.path.realpath(os.path.join(mount_path, "roms"))
    except OSError:
        return 0

    keep_roms_children = set(UTILITY_ROM_FOLDERS)
    if mode in (LAYOUT_CONSOLE, LAYOUT_BOTH):
        keep_roms_children |= set(TWILIGHT_ROM_FOLDERS)

    def drop(path: str) -> bool:
        try:
            if os.listdir(path):
                return False
            os.rmdir(path)
        except OSError:
            return False
        rel = os.path.relpath(path, mount_real).replace("\\", "/")
        log(f"🧹 Pasta vazia removida: {rel}/")
        return True

    def outside_roms(path: str) -> bool:
        try:
            parts = os.path.relpath(path, mount_real).replace("\\", "/").split("/")
        except ValueError:
            return False
        if parts[0] in (".", "..") or parts[0].lower() == "roms":
            return False
        return not any(_is_skipped_dir(p) for p in parts)

    def deepest_first(paths):
        return sorted(paths, key=lambda p: (-p.count(os.sep), p))

    candidates = []
    for root, dirs, _files in os.walk(roms_root, topdown=True):
        dirs[:] = [d for d in dirs if not _is_skipped_dir(d)]
        candidates.extend(os.path.join(root, d) for d in dirs)

    removed = 0
    for path in deepest_first(candidates):
        # Só proteger pastas canónicas como filhos diretos de /roms/
        if (
            os.path.dirname(path) == roms_root
            and os.path.basename(path).lower() in keep_roms_children
        ):
            continue
        removed += drop(path)

    for start in deepest_first({os.path.realpath(p) for p in touched_dirs}):
        # Sobe enquanto a pasta de cima também tiver ficado vazia.
        while outside_roms(start) and drop(start):
            removed += 1
            start = os.path.dirname(start)
    return removed


def get_nds_header_info(file_path):
    """
    Lê o cabeçalho NDS: título, Game Code, unitcode, maker code.
    Retorna (raw_title, game_code, unitcode, maker_code) ou Nones.
    """
    try:
        with open(file_path, "rb") as f:
            header = f.read(0x200)
            if len(header) < 0x20:
                return None, None, None, None
            raw_title = header[0:12].decode("latin1", errors="ignore").rstrip("\x00").strip()
            game_code = header[12:16].decode("latin1", errors="ignore").rstrip("\x00")
            maker_code = header[0x10:0x12].decode("latin1", errors="ignore").rstrip("\x00")
            unitcode = header[0x12]
            return raw_title, game_code, unitcode, maker_code
    except Exception:
        return None, None, None, None


# Bootloaders / instaladores na raiz do SD — nunca reorganizar.
SYSTEM_ROOT_NAMES = frozenset(
    {
        "boot.nds",
        "dumptool.nds",
        "twilightmenu.nds",
        "unlaunch-installer.dsi",
        "unlaunch.dsi",
        "_ds_menu.dat",
        "_ds_menu.ini",
        "_ds_mshl.nds",
        "_menu_.nds",
        "_menu_b.nds",
        "_picoboot.nds",
        "akmenu4.nds",
        "r4.nds",
        "ttmenu.nds",
        "godmode9i.nds",
        "godmode9i.dsi",
        "hiya.dsi",
        # Inicialização do 3DS desbloqueado
        "boot.firm",
        "boot.3dsx",
    }
)

# Nomes tipicamente homebrew/utilitário (comparação sem extensão, lower).
KNOWN_APP_STEMS = frozenset(
    {
        "godmode9i",
        "godmode9",
        "ftpd",
        "nds-hb-menu",
        "hbmenu",
        "dumptool",
        "nitrohax",
        "wooddumper",
        "twlmagick",
        "hiyacfw",
        "hiya",
        "nandtitlemanager",
        "ntm",
        "picoboot",
        "picolauncher",
        "dspico",
        "cart_flasher",
        "cart-flasher",
        "dsfetch",
        "rocketvideoplayer",
        "fastvideods",
        "kekatsu",
        "dsidl",
        "ds-micpassthrough",
        "dsmicpassthrough",
        "savedumper",
        "ndsi-savedumper",
        "pkmn-chest",
        "pkmnchest",
    }
)


def _is_nullish_code(code: str) -> bool:
    if not code:
        return True
    cleaned = code.replace("\x00", "").strip()
    if not cleaned:
        return True
    low = cleaned.lower()
    return low in ("####", "0000", "00", "0", "null", "home")


def classify_nds_kind(title, game_code, maker_code, filename, *, at_sd_root=False):
    """
    Classifica um .nds/.dsi: 'system' | 'app' | 'game'.
    system = bootloaders na raiz; app = homebrew; game = comercial / DSiWare.
    """
    base = os.path.basename(filename or "")
    low = base.lower()
    stem = os.path.splitext(low)[0]

    if at_sd_root and low in SYSTEM_ROOT_NAMES:
        return "system"
    if low in SYSTEM_ROOT_NAMES or stem in KNOWN_APP_STEMS:
        # GodMode9i etc. na raiz = system; em outros lugares = app.
        if at_sd_root and low.startswith("godmode9i"):
            return "system"
        if stem in KNOWN_APP_STEMS or low.startswith("godmode9i"):
            return "app"

    maker = (maker_code or "").replace("\x00", "").strip()
    code = (game_code or "").replace("\x00", "").strip()

    if _is_nullish_code(maker) or _is_nullish_code(code):
        return "app"

    # Maker / game code tipicamente comerciais: alfanuméricos ASCII.
    if (
        len(code) == 4
        and code.isalnum()
        and code.isascii()
        and len(maker) == 2
        and maker.isalnum()
        and maker.isascii()
    ):
        return "game"

    # Códigos estranhos → tratar como app para não misturar com a lista de jogos.
    return "app"


def clean_rom_filename(filename, game_code=None):
    """
    Limpa o nome de arquivo de uma ROM, removendo tags de cena,
    números de lançamento e propagandas de sites.

    O título do ``game_code`` só entra quando o nome não diz nada (vazio, número
    ou o próprio código): traduções e hacks têm o código do jogo original.
    """
    name, _ = os.path.splitext(filename)

    name = re.sub(r"^\d{4}\s*-\s*", "", name)
    name = re.sub(r"\[.*?\]", "", name)
    name = re.sub(r"\((?:U|E|US|EU|J|PROPER|REPACK|v\d+\.\d+)\)", "", name, flags=re.IGNORECASE)
    name = name.replace("_", " ")
    name = re.sub(r"\s+", " ", name).strip()
    # Caracteres inválidos em FAT
    name = re.sub(r'[<>:"/\\|?*]', "", name).strip(" .")

    code = (game_code or "").replace("\x00", "").strip().upper()
    known = KNOWN_GAME_CODES.get(code)
    if known and (re.fullmatch(r"[\d\s]*", name) or name.upper() == code):
        return known

    return name if name else os.path.splitext(filename)[0]


def normalize_layout(layout):
    """Normaliza o modo de organização; default = console. None se inválido."""
    if layout is None or layout == "":
        return LAYOUT_CONSOLE
    if not isinstance(layout, str):
        return None
    low = layout.strip().lower()
    if low in LAYOUT_MODES:
        return low
    return LAYOUT_ALIASES.get(low)


def _sanitize_folder_name(name):
    """Nome de pasta seguro para FAT (sem path separators / chars inválidos)."""
    if not name or not isinstance(name, str):
        return UNKNOWN_FRANCHISE
    cleaned = re.sub(r'[<>:"/\\|?*\x00]', "", name).strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:60] if cleaned else UNKNOWN_FRANCHISE


def _match_franchise_patterns(text):
    if not text or not isinstance(text, str):
        return None
    for pattern, franchise in FRANCHISE_PATTERNS:
        if pattern.search(text):
            return franchise
    return None


def detect_franchise(clean_name, game_code=None, raw_title=None, original_name=None):
    """
    Infere franquia a partir do game code, título limpo ou nome do arquivo.
    Retorna None se não houver correspondência (caller decide 'Outros' ou flat).
    """
    code = (game_code or "").replace("\x00", "").strip()
    if code and code in FRANCHISE_BY_CODE:
        return FRANCHISE_BY_CODE[code]
    if code and code in KNOWN_GAME_CODES:
        hit = _match_franchise_patterns(KNOWN_GAME_CODES[code])
        if hit:
            return hit
    for text in (clean_name, raw_title, original_name):
        hit = _match_franchise_patterns(text)
        if hit:
            return hit
    return None


def rom_dest_dir(roms_root, platform, franchise, layout):
    """
    Pasta de destino sob /roms/ conforme o layout.
    Apps ficam sempre em /roms/apps/ (flat).
    - console:   /roms/<plat>/
    - franchise: /roms/<franquia>/  (sem franquia → Outros)
    - both:      /roms/<plat>/<franquia>/  (sem franquia → flat em <plat>/)
    """
    if platform == "apps":
        return os.path.join(roms_root, "apps")

    layout = normalize_layout(layout) or LAYOUT_CONSOLE
    franchise_folder = _sanitize_folder_name(franchise) if franchise else None

    if layout == LAYOUT_FRANCHISE:
        return os.path.join(roms_root, franchise_folder or UNKNOWN_FRANCHISE)

    if layout == LAYOUT_BOTH:
        base = os.path.join(roms_root, platform)
        if franchise_folder:
            return os.path.join(base, franchise_folder)
        return base

    # console (padrão)
    return os.path.join(roms_root, platform)


def detect_platform(file_path, filename, ext, header_info=None, kind=None):
    """
    Detecta a pasta de plataforma TWiLight para um arquivo de jogo.
    Jogos NDS/DSi → sempre 'nds' (lista flat, acesso rápido).
    Apps NDS → 'apps'.
    Extensões ambíguas (.bin/.rom) usam a pasta de origem se já for uma plataforma conhecida.

    header_info: tupla (raw_title, game_code, unitcode, maker_code).
    kind: 'game' | 'app' | None (não-NDS).
    """
    parent = os.path.basename(os.path.dirname(file_path)).lower()

    if ext in (".nds", ".ids", ".dsi", ".app"):
        if kind == "app":
            return "apps"
        # Jogos (incluindo DSiWare / unitcode 2) → /roms/nds/ flat
        return "nds"

    mapped = PLATFORM_BY_EXT.get(ext)
    if mapped:
        return mapped

    # Extensões ambíguas: respeitar pasta de origem se já for plataforma conhecida
    known_folders = {v for v in PLATFORM_BY_EXT.values() if v}
    known_folders |= set(TWILIGHT_ROM_FOLDERS)
    known_folders |= {"dsiware"}
    if parent in known_folders:
        if parent in ("dsiware", "dsi"):
            return "nds"
        if parent == "pce":
            return "tg16"
        if parent == "fds":
            return "nes"
        return parent

    if ext == ".bin":
        return "gen"  # comum em dumps de Mega Drive
    if ext == ".rom":
        return "msx"

    return None


def _is_under_skip(path, mount_path):
    """True se o caminho passa por pasta de sistema/CFW que não deve ser reorganizada."""
    try:
        rel = os.path.relpath(path, mount_path)
    except ValueError:
        return True
    parts = rel.replace("\\", "/").split("/")
    return any(_is_skipped_dir(p) for p in parts[:-1])  # ignora o nome do arquivo


def _unique_path(dest_path):
    """Evita sobrescrever: adiciona (2), (3)... se já existir."""
    if not os.path.exists(dest_path):
        return dest_path
    base, ext = os.path.splitext(dest_path)
    n = 2
    while True:
        candidate = f"{base} ({n}){ext}"
        if not os.path.exists(candidate):
            return candidate
        n += 1


def _same_file(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _safe_move(src, dst):
    if os.path.abspath(src) == os.path.abspath(dst):
        return dst
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    # Em FAT, "Kart.SAV" e "Kart.sav" são o mesmo arquivo: só muda a grafia.
    if not _same_file(src, dst):
        dst = _unique_path(dst)
    shutil.move(src, dst)
    return dst


def _norm_path(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _plan_companions(roms, companions, roms_root):
    """
    Decide de qual ROM é cada save/sidecar antes de mover qualquer arquivo.

    ``roms``: lista de (pasta, stem original, nome limpo, plataforma), em ordem fixa.
    ``companions``: lista de (nome, caminho).

    A primeira regra que encontra uma ROM vale:
    1. o nome original, na mesma pasta ou em ``<pasta da ROM>/saves/``;
    2. o nome original em qualquer pasta, para saves guardados em /roms/saves/;
    3. o nome limpo, só quando nenhuma ROM tem esse nome como original.

    Devolve ``(plano, ambíguos, sem_dono)``. ``plano`` leva o índice da ROM a uma
    lista de (caminho, sufixo, é_da_pasta). Um arquivo que serve a mais de uma ROM
    é ambíguo e fica onde está.
    """
    by_place: dict = {}
    by_stem: dict = {}
    by_clean: dict = {}
    for idx, (rom_dir, stem, clean, _plat) in enumerate(roms):
        by_place.setdefault((_norm_path(rom_dir), stem.lower()), []).append(idx)
        by_stem.setdefault(stem.lower(), []).append(idx)
        by_clean.setdefault(clean.lower(), []).append(idx)

    shared_saves = _norm_path(os.path.join(roms_root, SAVES_DIRNAME))
    plan: dict = {}
    ambiguous = []
    ownerless = []

    for name, path in sorted(companions, key=lambda c: c[1]):
        folder = os.path.dirname(path)
        places = [_norm_path(folder)]
        in_saves = os.path.basename(folder).lower() == SAVES_DIRNAME
        if in_saves:
            places.append(_norm_path(os.path.dirname(folder)))
        keys = companion_index_keys(name)

        owners, suffix, local = [], "", True
        for place in places:
            for stem, sfx in keys:
                if not owners and (place, stem) in by_place:
                    owners, suffix = by_place[(place, stem)], sfx
        if not owners:
            local = False
            for stem, sfx in keys:
                if not owners and stem in by_stem:
                    owners, suffix = by_stem[stem], sfx
        if not owners:
            for stem, sfx in keys:
                if not owners and stem in by_clean:
                    owners, suffix = by_clean[stem], sfx
                    near = [i for i in owners if _norm_path(roms[i][0]) in places]
                    local = bool(near)
                    owners = near or owners
        if not owners:
            ownerless.append((name, path))
            continue

        if len(owners) > 1:
            # Em /roms/saves/ a pasta não diz o sistema: ela guarda saves de todos.
            family = companion_family(
                suffix, in_saves_folder=in_saves and _norm_path(folder) != shared_saves
            )
            owners = [i for i in owners if save_family(roms[i][3]) == family] or owners
        same_rom_name = len({(_norm_path(roms[i][0]), roms[i][1].lower(), roms[i][3]) for i in owners})
        if same_rom_name > 1:
            ambiguous.append((name, path))
            continue
        plan.setdefault(owners[0], []).append((path, suffix, local))
    return plan, ambiguous, ownerless


def organize_roms_directory(mount_path, log_callback=None, layout=LAYOUT_CONSOLE):
    """
    Varre o cartão SD e organiza ROMs conforme o layout:
    - console:   jogos em /roms/<plat>/; apps em /roms/apps/
    - franchise: jogos em /roms/<franquia>/; apps em /roms/apps/
    - both:      jogos em /roms/<plat>/<franquia>/; apps em /roms/apps/
    Cria as pastas de destino ausentes, sincroniza saves/sidecars e
    remove pastas vazias (em franchise, limpa pastas de console vazias).
    Saves de NDS/DSi vão para a pasta que o TWiLight lê (SAVE_LOCATION); estados do
    GameYob, sidecars (.cht, …) e saves dos outros sistemas ficam ao lado da ROM.
    Cancelar para entre um jogo e outro: o que já foi movido fica organizado.
    """
    log = lambda msg: emit_log(log_callback, msg)

    mode = normalize_layout(layout)
    if mode is None:
        return False, f"Layout de organização inválido: {layout!r}."

    layout_labels = {
        LAYOUT_CONSOLE: "por console (flat)",
        LAYOUT_FRANCHISE: "por franquia",
        LAYOUT_BOTH: "console → franquia",
    }
    log(f"=== Organização ({layout_labels.get(mode, mode)}) em: {mount_path} ===")

    if not os.path.exists(mount_path):
        return False, f"Diretório {mount_path} não existe."

    roms_root = os.path.join(mount_path, "roms")
    os.makedirs(roms_root, exist_ok=True)
    created_folders = ensure_layout_rom_folders(mount_path, mode)
    if created_folders:
        log(f"📁 Pastas base criadas: {', '.join(created_folders)}")

    # Coletar ROMs, saves/sidecars e lixo em um único walk
    # (name, full_path, ext, platform, game_code, kind, raw_title)
    rom_candidates = []
    companion_candidates = []  # (name, full_path)
    junk_paths = []

    mount_norm = mount_path.rstrip("/\\")
    roms_norm = os.path.normcase(roms_root)
    cancelled_early = "Organização cancelada. Nenhum arquivo foi movido."

    for root, dirs, files in os.walk(mount_path, topdown=True):
        try:
            check_cancelled()
        except OperationCancelled:
            log(f"⚠️ {cancelled_early}")
            return False, cancelled_early
        # Ordem fixa: o resultado não pode depender do sistema de arquivos.
        dirs[:] = sorted(d for d in dirs if not _is_skipped_dir(d))

        root_norm = os.path.normcase(root)
        under_roms = root_norm == roms_norm or root_norm.startswith(roms_norm + os.sep)
        skip_root = _is_under_skip(root, mount_path) and root != mount_path
        at_sd_root = root.rstrip("/\\") == mount_norm

        for f in sorted(files):
            full_path = os.path.join(root, f)
            ext = os.path.splitext(f)[1].lower()

            # Lixo: apenas dentro de /roms/ (nunca apagar .txt/.jpg fora dali)
            if f.startswith("._") or f == ".DS_Store" or ext in JUNK_EXTS:
                if under_roms:
                    junk_paths.append(full_path)
                continue

            if skip_root or _is_under_skip(full_path, mount_path):
                continue

            low_name = f.lower()
            if at_sd_root and low_name in SYSTEM_ROOT_NAMES:
                continue

            if is_companion_ext(ext):
                companion_candidates.append((f, full_path))
                continue

            if ext in (".bin", ".rom"):
                try:
                    rel = os.path.relpath(full_path, roms_root)
                    if rel.startswith(".."):
                        continue
                except ValueError:
                    continue

            if ext in PLATFORM_BY_EXT:
                header_info = None
                game_code = None
                kind = None
                raw_title = None
                if ext in (".nds", ".dsi", ".ids", ".app", ".srl"):
                    header_info = get_nds_header_info(full_path)
                    game_code = header_info[1]
                    maker_code = header_info[3]
                    raw_title = header_info[0]
                    kind = classify_nds_kind(
                        raw_title, game_code, maker_code, f, at_sd_root=at_sd_root
                    )
                    if kind == "system":
                        continue
                platform = detect_platform(
                    full_path, f, ext, header_info=header_info, kind=kind
                )
                if platform:
                    rom_candidates.append(
                        (f, full_path, ext, platform, game_code, kind, raw_title)
                    )

    by_plat = {}
    for _, _, _, plat, _, _, _ in rom_candidates:
        by_plat[plat] = by_plat.get(plat, 0) + 1

    summary = ", ".join(f"{n} {p}" for p, n in sorted(by_plat.items())) or "nenhum"
    log(
        f"Encontrados: {len(rom_candidates)} arquivos ({summary}) e "
        f"{len(companion_candidates)} saves/sidecars."
    )

    total_bytes = 0
    for _c in rom_candidates:
        try:
            total_bytes += max(0, int(os.path.getsize(_c[1])))
        except OSError:
            pass
    tracker = ProgressTracker(
        "organize_roms",
        label="Organizando…",
        total_items=len(rom_candidates),
        total_bytes=total_bytes,
    )
    tracker.set_phase("move", label="Organizando ROMs…")

    save_location = _twilight_save_location(mount_path)
    clean_names = [clean_rom_filename(c[0], c[4]) for c in rom_candidates]
    original_stems = {os.path.splitext(c[0])[0].lower() for c in rom_candidates}
    cleaned_stems = {c.lower() for c in clean_names}
    plan, ambiguous, ownerless = _plan_companions(
        [
            (os.path.dirname(c[1]), os.path.splitext(c[0])[0], clean, c[3])
            for c, clean in zip(rom_candidates, clean_names)
        ],
        companion_candidates,
        roms_root,
    )
    # Sem dono pelo nome original ou limpo: ainda podem casar com o nome final.
    ownerless_by_stem: dict = {}
    for comp_name, comp_path in ownerless:
        for key, suffix in companion_index_keys(comp_name):
            ownerless_by_stem.setdefault(key, []).append((comp_path, suffix, False))

    stay_put = {path for _name, path in ambiguous}
    touched_dirs = set()
    organized_count = 0
    matched_companions_count = 0
    orphan_count = 0
    move_failures = 0
    counts_moved = {}

    def rel_card(path):
        return os.path.relpath(path, mount_path).replace("\\", "/")

    def move_file(src, dst):
        """Move e registra a pasta que pode ter ficado vazia."""
        new_path = _safe_move(src, dst)
        if os.path.abspath(new_path) != os.path.abspath(src):
            touched_dirs.add(os.path.dirname(src))
        return new_path

    for comp_name, comp_path in ambiguous:
        log(
            f"⚠️ {comp_name} serve a mais de um jogo de mesmo nome e ficou em "
            f"/{rel_card(comp_path)}. Mova o arquivo para a pasta do jogo certo."
        )

    try:
        for idx, candidate in enumerate(rom_candidates):
            original_name, full_path, ext, platform, game_code, kind, raw_title = candidate
            check_cancelled()  # um jogo e os saves dele saem juntos
            if not os.path.exists(full_path):
                tracker.advance_item(label=original_name, skipped=True)
                continue
            try:
                item_size = max(0, int(os.path.getsize(full_path)))
            except OSError:
                item_size = 0

            clean_name = clean_names[idx]
            out_ext = ext if ext else ".nds"
            if out_ext == ".ids":
                out_ext = ".nds"
            if out_ext == ".app":
                out_ext = ".dsi"

            franchise = None
            if platform != "apps" and mode in (LAYOUT_FRANCHISE, LAYOUT_BOTH):
                franchise = detect_franchise(
                    clean_name,
                    game_code=game_code,
                    raw_title=raw_title,
                    original_name=original_name,
                )

            target_rom = os.path.join(
                rom_dest_dir(roms_root, platform, franchise, mode),
                f"{clean_name}{out_ext}",
            )
            try:
                new_rom_path = move_file(full_path, target_rom)
            except Exception as e:
                move_failures += 1
                # O save continua com o jogo, que não saiu do lugar.
                stay_put.update(path for path, _s, _l in plan.get(idx, ()))
                log(f"⚠️ Falha ao mover {original_name}: {e}")
                tracker.advance_item(
                    bytes_delta=item_size, label=original_name, failed=True
                )
                continue

            rel_dest = os.path.relpath(new_rom_path, roms_root).replace("\\", "/")
            label = "app" if platform == "apps" or kind == "app" else "jogo"
            if os.path.abspath(full_path) != os.path.abspath(new_rom_path):
                log(f"🎮 [{platform}/{label}] {original_name} ➔ /roms/{rel_dest}")
            else:
                log(f"🎮 [{platform}] {rel_dest} (já no lugar)")
            organized_count += 1
            if platform == "apps":
                bucket = "apps"
            elif mode == LAYOUT_FRANCHISE:
                bucket = franchise or UNKNOWN_FRANCHISE
            elif mode == LAYOUT_BOTH and franchise:
                bucket = f"{platform}/{franchise}"
            else:
                bucket = platform
            counts_moved[bucket] = counts_moved.get(bucket, 0) + 1
            tracker.advance_item(
                bytes_delta=item_size, label=original_name, written=True
            )

            rom_dir = os.path.dirname(new_rom_path)
            final_stem = os.path.splitext(os.path.basename(new_rom_path))[0]
            mine = list(plan.get(idx, ()))
            final_key = final_stem.lower()
            if final_key not in original_stems and final_key not in cleaned_stems:
                mine += ownerless_by_stem.pop(final_key, [])

            old_dir = os.path.dirname(full_path)

            def priority(comp):
                """Primeiro o save que o console lê hoje: é ele que fica com o nome exato."""
                path, suffix, local = comp
                in_use = companion_dir(old_dir, roms_root, platform, suffix, save_location)
                return (not local, _norm_path(os.path.dirname(path)) != _norm_path(in_use), path)

            for comp_path, suffix, local in sorted(mine, key=priority):
                if not os.path.exists(comp_path):
                    continue
                comp_name = os.path.basename(comp_path)
                target_comp = os.path.join(
                    companion_dir(rom_dir, roms_root, platform, suffix, save_location),
                    f"{final_stem}{suffix}",
                )
                follows = local and _norm_path(rom_dir) != _norm_path(old_dir)
                if (
                    not follows
                    and os.path.exists(target_comp)
                    and not _same_file(comp_path, target_comp)
                ):
                    stay_put.add(comp_path)
                    log(
                        f"⚠️ {final_stem} já tem esse save na pasta do jogo; o de "
                        f"/{rel_card(comp_path)} não foi movido."
                    )
                    continue
                try:
                    new_comp = move_file(comp_path, target_comp)
                except Exception as e:
                    move_failures += 1
                    stay_put.add(comp_path)
                    log(f"⚠️ Falha ao mover {comp_name}: {e}")
                    continue
                stay_put.add(new_comp)
                matched_companions_count += 1
                kind_label = "Save" if is_save_ext(os.path.splitext(comp_name)[1]) else "Sidecar"
                log(f"💾 {kind_label} ➔ /{rel_card(new_comp)}")

        orphan_dir = os.path.join(roms_root, SAVES_DIRNAME)
        for comp_name, comp_path in companion_candidates:
            if comp_path in stay_put or not os.path.exists(comp_path):
                continue
            # Só órfãos de save (não mover .cht/.sha1 soltos para saves/)
            if not is_save_ext(os.path.splitext(comp_name)[1].lower()):
                continue
            try:
                rel = os.path.relpath(comp_path, roms_root)
                parts = rel.replace("\\", "/").split("/")
                # Já sob /roms/<plat>/… (flat ou franquia) — não tratar como órfão
                if len(parts) >= 2 and parts[0] != SAVES_DIRNAME:
                    continue
            except ValueError:
                pass
            check_cancelled()
            try:
                move_file(comp_path, os.path.join(orphan_dir, comp_name))
                orphan_count += 1
            except Exception:
                move_failures += 1
    except OperationCancelled:
        sync_volume(mount_path)
        if organized_count:
            from core.rom_manager import invalidate_rom_dup_index

            invalidate_rom_dup_index(mount_path)
        if organized_count == 0:
            msg = cancelled_early
        elif organized_count == 1:
            msg = "Organização cancelada. 1 item já organizado ficou no lugar novo."
        else:
            msg = (
                f"Organização cancelada. {organized_count} itens já organizados "
                "ficaram no lugar novo."
            )
        log(f"⚠️ {msg}")
        tracker.finish(msg)
        return False, msg

    deleted_junk = 0
    for p in junk_paths:
        if not os.path.exists(p):
            continue
        try:
            os.remove(p)
            deleted_junk += 1
        except Exception:
            pass

    # Re-varrer e remover pastas vazias (incl. restos do layout anterior)
    removed_empty = prune_empty_dirs(
        mount_path, layout=mode, log_callback=log_callback, touched_dirs=touched_dirs
    )
    sync_volume(mount_path)

    log("✅ Organização finalizada!")
    if counts_moved:
        for bucket, n in sorted(counts_moved.items()):
            log(f"   - /roms/{bucket}/ → {n} arquivo(s)")
    log(f"   - {organized_count} organizados no total.")
    log(f"   - {matched_companions_count} saves/sidecars sincronizados.")
    if orphan_count > 0:
        log(f"   - {orphan_count} saves avulsos em /roms/saves/.")
    log(f"   - {deleted_junk} arquivos inúteis removidos.")
    log(f"   - {removed_empty} pasta(s) vazia(s) removida(s).")
    if move_failures:
        log(f"   - ⚠️ {move_failures} falha(s) ao mover (cartão pode estar parcialmente organizado).")

    detail = ", ".join(f"{n} {p}" for p, n in sorted(counts_moved.items())) or "0"
    if mode == LAYOUT_FRANCHISE:
        where = "Jogos em /roms/<franquia>/; apps em /roms/apps/."
    elif mode == LAYOUT_BOTH:
        where = "Jogos em /roms/<console>/<franquia>/; apps em /roms/apps/."
    else:
        where = "Jogos em /roms/<console>/ (incl. gb/gbc/nes/…); apps em /roms/apps/."
    msg = (
        f"{organized_count} itens organizados ({detail}); "
        f"{matched_companions_count} saves/sidecars sincronizados; "
        f"{removed_empty} pasta(s) vazia(s) removida(s). {where}"
    )
    if organized_count or matched_companions_count:
        from core.rom_manager import invalidate_rom_dup_index

        invalidate_rom_dup_index(mount_path)

    if move_failures and organized_count == 0 and rom_candidates:
        tracker.finish("Organização falhou")
        return False, f"Organização falhou ({move_failures} erro(s)). {msg}"
    if move_failures:
        tracker.finish(msg)
        return True, f"{msg} ({move_failures} item(ns) falharam — verifique o log.)"
    tracker.finish(msg)
    return True, msg
