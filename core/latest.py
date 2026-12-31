"""Canal "mais recente": releases oficiais do GitHub verificadas antes do uso.

Cada chave de ``SPECS`` segue a release estável mais nova do seu repositório. O
download só é aceito quando a API publica o SHA-256 do asset, o arquivo confere com
ele e o conteúdo tem tudo o que o instalador do app usa. O digest da API prova que o
arquivo é o que o repositório publicou; não prova que o repositório é confiável. Por
isso o que grava código de boot no console e o que é executado no computador fica
fora daqui, com hash fixo em ``core.cache_pins``.

``core.cache`` é a porta de entrada dos instaladores; este módulo só resolve versões.
Em falha de rede, limite da API ou release recusada, vale a última versão já validada
e, sem ela, o pin.
"""

from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, NamedTuple, Optional

from core import __version__
from core import cache as _cache
from core.logging_util import emit_log
from core.privacy import redact_text

USER_AGENT = f"Route1Studio/{__version__}"
API_HOST = "api.github.com"
DOWNLOAD_HOSTS = frozenset(
    {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
)

API_TTL_SECONDS = 3600
FORCE_MIN_AGE_SECONDS = 300
_API_TIMEOUT = 12
_DOWNLOAD_TIMEOUT = 60
_API_MAX_BYTES = 4 * 1024 * 1024
_CHUNK = 1024 * 1024
_OFFLINE_COOLDOWN = 60
_RATE_LIMIT_MAX_WAIT = 2 * 3600
# Subir quando um validador mudar: as releases recusadas são avaliadas de novo e as
# versões já aceitas (que guardam a revisão) passam pela conferência nova antes do uso.
VALIDATOR_REV = 2
# Digest divergente pode ser corrupção do download, então a recusa expira.
_DIGEST_REFUSAL_TTL = 24 * 3600
_KEEP_VERSIONS = 2
_MAX_LEDGER_TAGS = 40

_MIB = 1024 * 1024
_MAX_UNPACKED_BYTES = 1024 * _MIB
_MAX_ARCHIVE_MEMBERS = 20000

_TAG_SAFE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")
_NAME_SAFE_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._ +-]{0,127}")
_VERSION_RE = re.compile(r"([a-z][a-z-]*-)?v?(\d+(?:\.\d+)*)(.*)", re.IGNORECASE)
_PRE_RE = re.compile(r"[-_.]?(alpha|beta|pre|rc|dev|preview)[-_.]?(\d*)", re.IGNORECASE)
# Só estes três têm ordem entre si; "pre", "dev" e "preview" não têm.
_PRE_ORDER = {"alpha": 0, "beta": 1, "rc": 2}
_POST_RE = re.compile(r"[-_.]?(?:hotfix|patch|post|rev|r|p)[-_.]?(\d*)", re.IGNORECASE)


class ApiError(RuntimeError):
    """A consulta ao GitHub não pôde ser feita agora (rede, limite, resposta ruim)."""


class InvalidRelease(RuntimeError):
    """O arquivo foi baixado e não serve: a versão é recusada e lembrada."""


class Artifact(NamedTuple):
    path: str
    sha256: str
    tag: Optional[str]
    source: str  # "latest" | "latest_cached" | "pinned"


class Resolution(NamedTuple):
    """``artifacts`` None significa usar o pin; ``pin_is_latest`` diz se ele é o atual."""

    artifacts: Optional[dict[str, Artifact]]
    pin_is_latest: bool = False


class Spec(NamedTuple):
    asset_re: str
    kind: str  # "nds" | "zip" | "7z" | "file"
    check: Optional[Callable[[str], dict[str, str]]] = None
    group: Optional[str] = None
    max_bytes: int = 32 * _MIB


# --- Validadores --------------------------------------------------------------
# Recebem a pasta extraída (ou o arquivo) e devolvem {nome: caminho} dos arquivos que
# a inspeção de cartões precisa reconhecer. Usam as mesmas buscas dos instaladores:
# se um nome sumir do pacote, a release é recusada antes de qualquer escrita no cartão.


def _require(ok: bool, text: str) -> None:
    if not ok:
        raise InvalidRelease(text)


def _require_tree(result: tuple[bool, str]) -> None:
    _require(result[0], result[1])


def _require_nds(path: Optional[str], name: str) -> None:
    from core.validate import validate_nds_header

    _require(bool(path) and os.path.isfile(path or ""), f"falta {name}")
    ok, _msg = validate_nds_header(path or "")
    _require(ok, f"{name} não é um programa válido de DS")


def _check_twilight(root: str) -> dict[str, str]:
    from core.twilight import locate_twilight_root
    from core.validate import twilight_tree_ok

    src = locate_twilight_root(root)
    _require_tree(twilight_tree_ok(src))
    _require(os.path.isdir(os.path.join(src, "_nds", "TWiLightMenu")), "falta _nds/TWiLightMenu")
    _require_nds(
        os.path.join(src, "_nds", "nds-bootstrap-release.nds"), "nds-bootstrap-release.nds"
    )
    return {}


def _check_twilight_vc(root: str) -> dict[str, str]:
    from core.twilight import locate_twilight_vc_root, twilight_vc_tree_ok

    _require_tree(twilight_vc_tree_ok(locate_twilight_vc_root(root)))
    return {}


def _check_akmenu(root: str) -> dict[str, str]:
    from core.twilight import _GEI_AUTOBOOT_REL, akmenu_next_tree_ok, locate_akmenu_root

    src = locate_akmenu_root(root)
    _require_tree(akmenu_next_tree_ok(src))
    # O instalador recusa qualquer arquivo vazio de Autoboot/Galaxy Eagle, não só os três
    # que a árvore exige.
    folder = os.path.join(src, _GEI_AUTOBOOT_REL)
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not name.startswith(".") and os.path.isfile(path):
            _require(os.path.getsize(path) > 0, f"o arquivo de autoboot {name} está vazio")
    return {}


def _check_nds_bootstrap(root: str) -> dict[str, str]:
    from core.twilight import locate_nds_bootstrap_root, nds_bootstrap_tree_ok
    from core.validate import validate_nds_header

    src = locate_nds_bootstrap_root(root)
    _require_tree(nds_bootstrap_tree_ok(src))
    # O instalador confere o cabeçalho de todo .nds da pasta, não só dos dois exigidos.
    for name in sorted(os.listdir(src)):
        path = os.path.join(src, name)
        if not name.startswith(".") and name.lower().endswith(".nds") and os.path.isfile(path):
            _require(validate_nds_header(path)[0], f"{name} não é um programa válido de DS")
    return {}


def _check_hiyacfw(root: str) -> dict[str, str]:
    from core.hiya import hiyacfw_tree_ok

    _require_tree(hiyacfw_tree_ok(root))
    return {}


def _check_pico_launcher(root: str) -> dict[str, str]:
    from core.dspico import _find_dir, _find_file

    launcher = _find_file(root, ("LAUNCHER.nds", "_picoboot.nds"))
    _require_nds(launcher, "LAUNCHER.nds")
    _require(_find_dir(root, "_pico") is not None, "falta a pasta _pico")
    return {"LAUNCHER.nds": launcher or ""}


def _loader_files(root: str, lists: bool) -> dict[str, str]:
    from core.dspico import _find_file

    names = {
        "picoLoader7.bin": ("picoLoader7.bin",),
        "picoLoader9.bin": ("picoLoader9.bin", "picoLoader9_DSPICO.bin"),
    }
    if lists:
        names["aplist.bin"] = ("aplist.bin",)
        names["savelist.bin"] = ("savelist.bin",)
    out = {}
    for name, options in names.items():
        path = _find_file(root, options)
        _require(bool(path) and os.path.getsize(path or "") > 0, f"falta {name}")
        out[name] = path or ""
    patchlist = _find_file(root, ("patchlist.bin",))
    if lists and patchlist:
        out["patchlist.bin"] = patchlist
    return out


def _check_pico_loader(root: str) -> dict[str, str]:
    return _loader_files(root, lists=True)


def _check_pico_loader_enhanced(root: str) -> dict[str, str]:
    return _loader_files(root, lists=False)


def _check_luma(root: str) -> dict[str, str]:
    from core.n3ds import classify_firm

    boot = os.path.join(root, "boot.firm")
    _require(os.path.isfile(boot), "falta o boot.firm")
    _require(classify_firm(boot)[0] == "luma", "o boot.firm não é um Luma3DS íntegro")
    _require(os.path.isfile(os.path.join(root, "boot.3dsx")), "falta o boot.3dsx")
    return {"boot.firm": boot}


def _check_godmode9(root: str) -> dict[str, str]:
    from core.n3ds_maintenance import godmode9_tree_ok, locate_godmode9_root

    src = locate_godmode9_root(root)
    _require_tree(godmode9_tree_ok(src))
    return {"GodMode9.firm": os.path.join(src, "GodMode9.firm")}


def _check_twilight_3ds(root: str) -> dict[str, str]:
    from core.n3ds_maintenance import locate_twilight_3ds_root, twilight_3ds_tree_ok

    _require_tree(twilight_3ds_tree_ok(locate_twilight_3ds_root(root)))
    return {}


def _check_finalize_romfs(path: str) -> dict[str, str]:
    with open(path, "rb") as f:
        _require(f.read(4) == b"IVFC", "o finalize.romfs não é uma imagem RomFS")
    return {}


def _check_finalize_helper(path: str) -> dict[str, str]:
    from core.n3ds import classify_firm

    _require(classify_firm(path)[0] != "corrupt", "o x_finalize_helper.firm está corrompido")
    return {}


def _emulator_check(member: str) -> Callable[[str], dict[str, str]]:
    def check(root: str) -> dict[str, str]:
        from core.dspico_emulators import _find_member

        _require_nds(_find_member(root, member), member)
        return {}

    return check


# --- Registro -----------------------------------------------------------------
# Repositório e tag conferida vêm de cache_pins.PIN_META. Aqui só o que muda de uma
# release para outra: o nome do asset e o que precisa existir dentro dele.


def _nds(name: str) -> Spec:
    return Spec(re.escape(name), "nds")


_PICO_ZIP = 16 * _MIB

SPECS: dict[str, Spec] = {
    "twilight_7z": Spec(
        r"TWiLightMenu-DSi\.7z", "7z", _check_twilight, "twilight", 128 * _MIB
    ),
    # O nome mudou de "DSi-Flashcard" para "DSi-or-Flashcard" na v27.25.
    "twilight_vc_7z": Spec(
        r"AddOn-VirtualConsole-DSi-(?:or-)?Flashcard\.7z",
        "7z",
        _check_twilight_vc,
        "twilight",
        64 * _MIB,
    ),
    "akmenu_next_flashcart": Spec(
        r"akmenu-next-flashcart\.zip", "zip", _check_akmenu, max_bytes=96 * _MIB
    ),
    "nds_bootstrap_zip": Spec(r"nds-bootstrap\.zip", "zip", _check_nds_bootstrap),
    "hiyacfw_7z": Spec(r"hiyaCFW\.7z", "7z", _check_hiyacfw),
    "godmode9i": _nds("GodMode9i.dsi"),
    "ftpd": _nds("ftpd.nds"),
    "pkmn_chest": _nds("pkmn-chest.nds"),
    "ndsi_savedumper": _nds("savedumper.nds"),
    "ntm": _nds("NTM.dsi"),
    "rocket_video": _nds("RocketVideoPlayer.dsi"),
    "ds_micpassthrough": _nds("ds-micpassthrough.nds"),
    "dsfetch": _nds("DSFetch.nds"),
    "cart_flasher": _nds("cart_flasher.nds"),
    "fastvideo_ds": _nds("FastVideoDS.nds"),
    "dsidl": _nds("dsidl.dsi"),
    "kekatsu": _nds("Kekatsu.nds"),
    "dspico_mass_storage": _nds("mass-storage.nds"),
    "pico_launcher": Spec(
        r"Pico[._]Launcher\.zip", "zip", _check_pico_launcher, max_bytes=_PICO_ZIP
    ),
    "pico_loader_dspico": Spec(
        r"Pico_Loader_DSPICO\.zip", "zip", _check_pico_loader, max_bytes=_PICO_ZIP
    ),
    "pico_launcher_enhanced": Spec(
        r"Pico_Launcher_Enhanced\.zip", "zip", _check_pico_launcher, max_bytes=_PICO_ZIP
    ),
    "pico_loader_enhanced_dspico": Spec(
        r"Pico_Loader_Enhanced_v[0-9.]+\.zip",
        "zip",
        _check_pico_loader_enhanced,
        max_bytes=_PICO_ZIP,
    ),
    "n3ds_luma": Spec(r"Luma3DSv[0-9]+(?:\.[0-9]+)*\.zip", "zip", _check_luma),
    "n3ds_godmode9": Spec(r"GodMode9-v[0-9.]+-[0-9]+\.zip", "zip", _check_godmode9),
    # Fora do grupo "twilight": o grupo é baixado inteiro, e quem só usa o DSi não
    # precisa dos 29 MB do pacote do 3DS.
    "twilight_3ds_7z": Spec(
        r"TWiLightMenu-3DS\.7z", "7z", _check_twilight_3ds, max_bytes=128 * _MIB
    ),
    "n3ds_finalize_romfs": Spec(
        r"finalize\.romfs", "file", _check_finalize_romfs, "finalize", 128 * _MIB
    ),
    "n3ds_finalize_helper": Spec(
        r"x_finalize_helper\.firm", "file", _check_finalize_helper, "finalize", 16 * _MIB
    ),
    "emu_gbarunner2": _nds("GBARunner2_arm9dldi_ds.nds"),
    "emu_gameyob": Spec(r"gameyob\.zip", "zip", _emulator_check("gameyob.nds")),
    "emu_nesds": _nds("nesDS.nds"),
    "emu_stellads": _nds("StellaDS.nds"),
    "emu_a5200ds": _nds("A5200DS.nds"),
    "emu_a7800ds": _nds("A7800DS.nds"),
    "emu_a8ds": _nds("A8DS.nds"),
    "emu_picodrive_twl": _nds("PicoDriveTWL.nds"),
    "emu_s8ds": Spec(r"S8DS\.zip", "zip", _emulator_check("S8DS.nds")),
    "emu_ngpds": Spec(r"NGPDS\.zip", "zip", _emulator_check("NGPDS.nds")),
    "emu_nitrografx": Spec(
        r"NitroGrafx[0-9]+(?:_[0-9]+)*\.zip", "zip", _emulator_check("NitroGrafx.nds")
    ),
    "emu_colecods": _nds("ColecoDS.nds"),
    "emu_nintv_ds": _nds("NINTV-DS.nds"),
}


def is_latest_key(key: str) -> bool:
    return key in SPECS


def _meta(key: str) -> dict[str, str]:
    return _cache._pins().PIN_META[key]


def _group_id(key: str) -> str:
    return SPECS[key].group or key


def group_keys(key: str) -> tuple[str, ...]:
    """Chaves que precisam vir da mesma release que ``key`` (inclui a própria)."""
    gid = _group_id(key)
    return tuple(k for k in SPECS if _group_id(k) == gid)


def channel() -> str:
    from core.prefs import get_pref

    return "verified" if get_pref("download_channel", "latest") == "verified" else "latest"


# --- Comparação de versões ----------------------------------------------------


def _suffix_rank(text: str) -> Optional[tuple[int, str, int]]:
    """(classe, nome, número) do que vem depois dos números; None se não houver ordem.

    Classes: -1 pré-lançamento, 0 versão final, 1 letra (1.3b), 2 correção (hotfix).
    """
    if not text:
        return (0, "", 0)
    if re.fullmatch(r"[A-Za-z]", text):
        return (1, text.lower(), 0)
    m = _PRE_RE.fullmatch(text)
    if m:
        return (-1, m.group(1).lower(), int(m.group(2) or 0))
    m = _POST_RE.fullmatch(text)
    if m:
        return (2, "", int(m.group(1) or 0))
    return None


def compare_tags(a: str, b: str) -> Optional[int]:
    """-1, 0 ou 1; None quando as tags não têm ordem definida entre si."""
    if a == b:
        return 0
    ma, mb = _VERSION_RE.fullmatch(a), _VERSION_RE.fullmatch(b)
    if not ma or not mb or (ma.group(1) or "").lower() != (mb.group(1) or "").lower():
        return None
    na = [int(x) for x in ma.group(2).split(".")]
    nb = [int(x) for x in mb.group(2).split(".")]
    size = max(len(na), len(nb))
    na += [0] * (size - len(na))
    nb += [0] * (size - len(nb))
    if na != nb:
        return 1 if na > nb else -1
    if ma.group(3).lower() == mb.group(3).lower():
        return 0
    ra, rb = _suffix_rank(ma.group(3)), _suffix_rank(mb.group(3))
    if ra is None or rb is None:
        return None
    if ra[0] != rb[0]:
        # Classes diferentes só se comparam quando uma delas é a versão final.
        return (1 if ra[0] > rb[0] else -1) if 0 in (ra[0], rb[0]) else None
    if ra[0] == -1 and ra[1] != rb[1]:
        oa, ob = _PRE_ORDER.get(ra[1]), _PRE_ORDER.get(rb[1])
        if oa is None or ob is None:
            return None
        return 1 if oa > ob else -1
    if ra == rb:
        return 0
    return 1 if ra > rb else -1


# --- Estado em disco ----------------------------------------------------------

_STATE_LOCK = threading.RLock()
_LOCKS_GUARD = threading.Lock()
_LOCKS: dict[str, threading.RLock] = {}


def _lock_for(name: str) -> threading.RLock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(name, threading.RLock())


def root_dir() -> str:
    return os.path.join(_cache.CACHE_DIR, "latest")


def _read_json(path: str) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _replace(src: str, dst: str) -> None:
    """os.replace que insiste um pouco: no Windows, um leitor com ``dst`` aberto recusa a troca."""
    for _ in range(9):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            time.sleep(0.02)
    os.replace(src, dst)


def _write_json(path: str, data: dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    # Nome por processo e por thread: duas instâncias do app não disputam o mesmo .partial.
    partial = f"{path}.{os.getpid()}.{threading.get_ident()}.partial"
    try:
        with open(partial, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        _replace(partial, path)
    finally:
        if os.path.exists(partial):
            os.remove(partial)


def _state_path() -> str:
    return os.path.join(root_dir(), "state.json")


def _read_state_file(path: str) -> dict[str, Any]:
    """Lê o estado. Arquivo ilegível é guardado como ``.corrupt`` (um só) antes de recomeçar."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError:
        return {}
    except ValueError:  # JSON inválido ou bytes que não são UTF-8
        data = None
    if isinstance(data, dict):
        return data
    try:
        os.replace(path, path + ".corrupt")
    except OSError:
        pass
    return {}


@contextlib.contextmanager
def _state_file_lock(timeout: float = 5.0, stale: float = 30.0):
    """Trava entre instâncias do app (``O_EXCL``). Sem ela depois do prazo, segue assim mesmo:
    o estado é relido e mesclado antes de gravar e a escrita é atômica."""
    lock = _state_path() + ".lock"
    deadline = time.monotonic() + timeout
    held = False
    try:
        os.makedirs(os.path.dirname(lock), mode=0o700, exist_ok=True)
    except OSError:
        pass
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            held = True
            break
        except FileExistsError:
            try:
                if time.time() - os.stat(lock).st_mtime > stale:
                    os.remove(lock)  # dono sumiu sem soltar
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                break
            time.sleep(0.05)
        except OSError:
            break
    try:
        yield
    finally:
        if held:
            try:
                os.remove(lock)
            except OSError:
                pass


def _load_state() -> dict[str, Any]:
    with _STATE_LOCK:
        state = _read_state_file(_state_path())
    for name in ("versions", "refused", "ledger"):
        if not isinstance(state.get(name), dict):
            state[name] = {}
    return state


def _update_state(change: Callable[[dict[str, Any]], None]) -> None:
    """Relê o estado do disco, aplica ``change`` e grava de forma atômica."""
    with _STATE_LOCK, _state_file_lock():
        state = _load_state()
        change(state)
        _write_json(_state_path(), state)


def _records(key: str, *, stale: bool = False) -> list[dict[str, Any]]:
    """Versões validadas do grupo de ``key``, da mais nova para a mais antiga.

    Só entram as aceitas pela revisão atual dos validadores; com ``stale`` voltam só as
    de outra revisão (ou sem revisão), que precisam ser conferidas de novo antes do uso.
    """
    raw = _load_state()["versions"].get(_group_id(key))
    keys = group_keys(key)
    out = []
    for rec in raw if isinstance(raw, list) else []:
        files = rec.get("files") if isinstance(rec, dict) else None
        if (
            isinstance(files, dict)
            and _TAG_SAFE_RE.fullmatch(str(rec.get("tag") or ""))
            and all(
                isinstance(files.get(k), dict)
                and _NAME_SAFE_RE.fullmatch(str(files[k].get("name") or ""))
                and re.fullmatch(r"[0-9a-f]{64}", str(files[k].get("sha256") or ""))
                for k in keys
            )
            and compare_tags(rec["tag"], _meta(key)["tag"]) == 1
            and (rec.get("rev") == VALIDATOR_REV) != stale
        ):
            out.append(rec)
    return out


def _version_dir(key: str, tag: str) -> str:
    return os.path.join(root_dir(), key, tag)


def _artifacts_of(rec: dict[str, Any], source: str) -> Optional[dict[str, Artifact]]:
    """Arquivos de uma versão registrada, só se todos ainda conferirem no disco."""
    out = {}
    for key, info in rec["files"].items():
        if key not in SPECS:
            return None
        path = os.path.join(_version_dir(key, rec["tag"]), info["name"])
        if not _cache.digest_ok(path, info["sha256"]):
            return None
        out[key] = Artifact(path, info["sha256"], rec["tag"], source)
    return out


def _last_validated(key: str) -> Optional[dict[str, Artifact]]:
    for rec in _records(key):
        arts = _artifacts_of(rec, "latest_cached")
        if arts:
            return arts
    return None


def _revalidate_stale(key: str) -> None:
    """Versões aceitas por uma revisão antiga dos validadores: confere o cache de novo.

    Passou: a versão ganha a revisão atual e volta a valer, sem baixar. Reprovou ou sumiu
    do disco: sai do registro (e a recusa fica lembrada). Falha de leitura ou de
    biblioteca não decide nada: a versão continua fora de uso e a conferência se repete.
    """
    stale = _records(key, stale=True)
    if not stale:
        return
    verdict: dict[str, Any] = {}  # tag -> {chave: membros} | motivo (str) | None
    for rec in stale:
        arts = _artifacts_of(rec, "latest_cached")
        if not arts:
            verdict[rec["tag"]] = None
            continue
        members: dict[str, dict[str, str]] = {}
        try:
            with tempfile.TemporaryDirectory(dir=root_dir(), prefix=".staging_") as tmp:
                for k, art in arts.items():
                    members[k] = validate_file(k, art.path, tmp)
            verdict[rec["tag"]] = members
        except (OSError, ImportError, MemoryError):
            continue
        except InvalidRelease as e:
            verdict[rec["tag"]] = str(e)
        except Exception:  # zip/7z corrompido, membro inseguro
            verdict[rec["tag"]] = "o pacote está corrompido ou tem arquivos inseguros"
    if not verdict:
        return

    def change(state: dict[str, Any]) -> None:
        gid = _group_id(key)
        raw = state["versions"].get(gid)
        kept = []
        for rec in raw if isinstance(raw, list) else []:
            tag = rec.get("tag") if isinstance(rec, dict) else None
            if tag not in verdict:
                kept.append(rec)
                continue
            result = verdict[tag]
            if isinstance(result, dict):
                kept.append({**rec, "rev": VALIDATOR_REV})
                for k, found in result.items():
                    entry = state["ledger"].setdefault(k, {}).get(tag)
                    if isinstance(entry, dict):
                        entry["members"] = found
            elif isinstance(result, str):
                state["refused"][gid] = {
                    "tag": tag,
                    "digests": {k: f["sha256"] for k, f in rec["files"].items()},
                    "reason": result,
                    "rev": VALIDATOR_REV,
                    "expires": None,
                }
        state["versions"][gid] = kept

    _update_state(change)


def current_version(key: str) -> dict[str, Any]:
    """{tag, sha256, source} do que o app usaria agora, sem rede e sem baixar."""
    pins = _cache._pins()
    if key in SPECS and channel() == "latest":
        for rec in _records(key)[:1]:
            return {
                "tag": rec["tag"],
                "sha256": rec["files"][key]["sha256"],
                "source": "latest_cached",
            }
    return {
        "tag": (pins.PIN_META.get(key) or {}).get("tag"),
        "sha256": pins.PINNED_SHA256.get(key),
        "source": "pinned",
    }


def ledger(key: str) -> dict[str, dict[str, Any]]:
    """{tag: {"sha256", "members"}} das versões que o app já validou e pode ter gravado."""
    raw = _load_state()["ledger"].get(key)
    return {
        tag: {"sha256": str(e.get("sha256") or ""), "members": dict(e.get("members") or {})}
        for tag, e in (raw.items() if isinstance(raw, dict) else ())
        if isinstance(e, dict)
    }


def known_member_tag(key: str, member: str, digest: Optional[str]) -> Optional[str]:
    """Tag cujo ``member`` tem este SHA-256, segundo o registro local."""
    if not digest:
        return None
    for tag, entry in ledger(key).items():
        if entry["members"].get(member) == digest:
            return tag
    return None


# --- Cliente da API -----------------------------------------------------------

_offline_until = 0.0


def _allowed_repos() -> frozenset[str]:
    from core.upstreams import OFFICIAL_REPOS

    repos = {_meta(k)["repo"] for k in SPECS} | set(OFFICIAL_REPOS)
    repos.add("LNH-team/dspico-firmware")  # só consulta de versão, nunca download
    return frozenset(repos)


def is_allowed_url(url: Any) -> bool:
    """Só https, só api.github.com ou downloads de release dos repositórios do registro."""
    if not isinstance(url, str):
        return False
    try:
        parsed = urllib.parse.urlsplit(url)
        port = parsed.port
    except ValueError:
        return False
    path = urllib.parse.unquote(parsed.path)
    if parsed.scheme != "https" or port or parsed.username or parsed.password:
        return False
    if ".." in path.split("/") or "\\" in path:
        return False
    if parsed.hostname == API_HOST:
        return any(path.startswith(f"/repos/{r}/") for r in _allowed_repos())
    if parsed.hostname == "github.com":
        return any(
            path == f"/{r}/releases/latest" or path.startswith(f"/{r}/releases/download/")
            for r in _allowed_repos()
        )
    return False


class _RedirectGuard(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts: frozenset[str]) -> None:
        self._hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        target = urllib.parse.urlsplit(newurl)
        if (
            target.scheme != "https"
            or target.hostname not in self._hosts
            or target.port
            or target.username
        ):
            raise ApiError("o download foi redirecionado para um endereço não permitido")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _http_open(url: str, headers: dict[str, str], timeout: int, redirect_hosts: frozenset[str]):
    """Único ponto de rede do módulo (os testes o substituem)."""
    if not is_allowed_url(url):
        raise ApiError("endereço fora da lista de repositórios oficiais")
    opener = urllib.request.build_opener(_RedirectGuard(redirect_hosts))
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
    return opener.open(req, timeout=timeout)  # nosec B310  # nosemgrep: dynamic-urllib-use-detected


def _rate_path() -> str:
    return os.path.join(root_dir(), "api", "_rate.json")


def _check_quota() -> None:
    reset = _read_json(_rate_path()).get("reset")
    now = time.time()
    if isinstance(reset, (int, float)) and now < reset <= now + _RATE_LIMIT_MAX_WAIT:
        until = time.strftime("%H:%M", time.localtime(reset))
        raise ApiError(f"limite de consultas do GitHub atingido; tente novamente após as {until}")


def _note_rate_limit(headers: Any) -> None:
    now = time.time()

    def number(name: str) -> Optional[float]:
        try:
            return float(headers.get(name))
        except (TypeError, ValueError, AttributeError):
            return None

    retry, reset = number("Retry-After"), number("X-RateLimit-Reset")
    wait = retry if retry else (reset - now if reset else 900.0)
    wait = min(max(wait, 60.0), _RATE_LIMIT_MAX_WAIT)
    try:
        with _STATE_LOCK:
            _write_json(_rate_path(), {"reset": now + wait})
    except OSError:
        pass  # sem a anotação, a próxima consulta só recebe a mesma recusa do GitHub


def _api_get(url: str, etag: Optional[str] = None) -> tuple[int, bytes, Optional[str]]:
    """(status, corpo, etag). 304 e 404 voltam como status; o resto levanta ApiError."""
    global _offline_until

    _check_quota()
    if time.monotonic() < _offline_until:
        raise ApiError("sem conexão com o GitHub")
    headers = {"Accept": "application/vnd.github+json"}
    if etag:
        headers["If-None-Match"] = etag
    try:
        with _http_open(url, headers, _API_TIMEOUT, frozenset({API_HOST})) as resp:
            body = resp.read(_API_MAX_BYTES + 1)
            new_etag = resp.headers.get("ETag") if resp.headers else None
    except urllib.error.HTTPError as e:
        code, resp_headers = e.code, e.headers
        e.close()
        if code in (304, 404):
            return code, b"", etag
        if code == 429 or (
            code == 403
            and (
                str(resp_headers.get("X-RateLimit-Remaining")) == "0"
                or resp_headers.get("Retry-After")
            )
        ):
            _note_rate_limit(resp_headers)
            raise ApiError("limite de consultas do GitHub atingido") from e
        raise ApiError(f"o GitHub respondeu com erro {code}") from e
    except (OSError, ValueError, http.client.HTTPException) as e:  # rede, timeout, TLS
        _offline_until = time.monotonic() + _OFFLINE_COOLDOWN
        raise ApiError("sem conexão com o GitHub") from e
    if len(body) > _API_MAX_BYTES:
        raise ApiError("resposta do GitHub grande demais")
    return 200, body, new_etag


def api_get_json(url: str) -> dict[str, Any]:
    """GET pontual na API (sem cache), para dados que não são assets de release."""
    status, body, _etag = _api_get(url)
    if status != 200:
        raise ApiError("o GitHub não encontrou o arquivo pedido")
    try:
        data = json.loads(body.decode("utf-8"))
    except ValueError as e:
        raise ApiError("resposta inválida do GitHub") from e
    if not isinstance(data, dict):
        raise ApiError("resposta inválida do GitHub")
    return data


def _trim_release(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not isinstance(raw.get("tag_name"), str):
        raise ApiError("resposta inválida do GitHub")
    assets = []
    for item in raw.get("assets") if isinstance(raw.get("assets"), list) else []:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            size = item.get("size")
            assets.append(
                {
                    "name": item["name"],
                    "size": size if isinstance(size, int) and size > 0 else None,
                    "digest": parse_digest(item.get("digest")),
                    "url": item.get("browser_download_url"),
                }
            )
    return {
        "tag_name": raw["tag_name"].strip(),
        "draft": raw.get("draft") is True,
        "prerelease": raw.get("prerelease") is True,
        "assets": assets,
    }


def parse_digest(value: Any) -> Optional[str]:
    """SHA-256 em minúsculas do campo ``digest`` da API, ou None."""
    m = re.fullmatch(r"\s*sha256:([0-9a-fA-F]{64})\s*", value) if isinstance(value, str) else None
    return m.group(1).lower() if m else None


def _api_cache_path(repo: str) -> str:
    return os.path.join(root_dir(), "api", repo.replace("/", "__") + ".json")


def _cached_release(repo: str) -> Optional[dict[str, Any]]:
    entry = _read_json(_api_cache_path(repo))
    at = entry.get("fetched_at")
    release = entry.get("release", False)
    if not isinstance(at, (int, float)) or at > time.time() + 60:
        return None
    if release is not None and not (
        isinstance(release, dict) and isinstance(release.get("tag_name"), str)
    ):
        return None
    return entry


def _web_latest_tag(repo: str) -> Optional[str]:
    """Tag da release atual pela página pública, que não gasta a cota da API.

    ``/releases/latest`` redireciona para ``/releases/tag/<tag>``; só o endereço final
    interessa. Sem versão estável, o destino é ``/releases`` e o resultado é "".
    Qualquer resposta diferente devolve None e a API decide.
    """
    if time.monotonic() < _offline_until:
        return None
    url = f"https://github.com/{repo}/releases/latest"
    try:
        with _http_open(url, {}, _API_TIMEOUT, frozenset({"github.com"})) as resp:
            final = urllib.parse.urlsplit(resp.geturl())
    except urllib.error.HTTPError as e:
        e.close()
        return None
    except (ApiError, OSError, ValueError, http.client.HTTPException):
        return None
    prefix = f"/{repo}/releases/tag/"
    path = urllib.parse.unquote(final.path)
    if final.scheme != "https" or final.hostname != "github.com":
        return None
    if path == f"/{repo}/releases":
        return ""
    if not path.startswith(prefix):
        return None
    tag = path[len(prefix):]
    return tag if _TAG_SAFE_RE.fullmatch(tag) else None


def _tag_brings_nothing_new(repo: str, tag: str) -> bool:
    """True se nenhuma chave do repositório teria o que baixar nesta tag."""
    keys = [k for k in SPECS if _meta(k)["repo"] == repo]
    orders = [compare_tags(tag, _base_tag(k)) for k in keys]
    return bool(keys) and all(o is not None and o <= 0 for o in orders)


def _fetch_entry(repo: str, force: bool = False, full: bool = True) -> dict[str, Any]:
    """{"fetched_at", "etag", "release"}; release None = nenhuma versão estável.

    Com ``full=False`` basta saber a tag: se ela não traz novidade, a API não é consultada
    e a release volta marcada com ``tag_only``, sem a lista de arquivos.
    """
    with _lock_for(f"api:{repo}"):
        entry = _cached_release(repo)
        if full and entry and (entry["release"] or {}).get("tag_only"):
            entry = None
        max_age = FORCE_MIN_AGE_SECONDS if force else API_TTL_SECONDS
        if entry and time.time() - entry["fetched_at"] < max_age:
            return entry
        if not full:
            tag = _web_latest_tag(repo)
            if tag == "" or (tag and _tag_brings_nothing_new(repo, tag)):
                release = None if not tag else {
                    "tag_name": tag,
                    "draft": False,
                    "prerelease": False,
                    "assets": [],
                    "tag_only": True,
                }
                light = {"fetched_at": time.time(), "etag": None, "release": release}
                try:
                    _write_json(_api_cache_path(repo), light)
                except OSError:
                    pass  # sem cache em disco a consulta só se repete
                return light
            if entry and (entry["release"] or {}).get("tag_only"):
                entry = None
        etag = entry.get("etag") if entry else None
        status, body, new_etag = _api_get(
            f"https://{API_HOST}/repos/{repo}/releases/latest",
            etag if isinstance(etag, str) else None,
        )
        if status == 304 and entry:
            fresh = {**entry, "fetched_at": time.time()}
        elif status == 200:
            try:
                release = _trim_release(json.loads(body.decode("utf-8")))
            except ValueError as e:
                raise ApiError("resposta inválida do GitHub") from e
            fresh = {"fetched_at": time.time(), "etag": new_etag, "release": release}
        else:
            fresh = {"fetched_at": time.time(), "etag": None, "release": None}
        try:
            _write_json(_api_cache_path(repo), fresh)
        except OSError:
            pass  # sem cache em disco a consulta só se repete
        return fresh


def fetch_release(repo: str, force: bool = False, full: bool = True) -> Optional[dict[str, Any]]:
    """Release estável mais recente (resumida), ou None se não houver nenhuma."""
    return _fetch_entry(repo, force, full)["release"]


# --- Decisão ------------------------------------------------------------------


class _Plan(NamedTuple):
    action: str  # "pin" | "validated" | "download" | "keep"
    state: str  # estado para a UI
    reason: str
    tag: Optional[str] = None
    assets: dict[str, dict[str, Any]] = {}


def _match_assets(key: str, release: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Um asset por chave do grupo; levanta InvalidRelease com o motivo."""
    out = {}
    for k in group_keys(key):
        found = [a for a in release["assets"] if re.fullmatch(SPECS[k].asset_re, a["name"])]
        _require(len(found) == 1, "o arquivo que o app usa mudou de nome ou não foi publicado")
        out[k] = found[0]
    return out


def _refusal(key: str, tag: str, assets: dict[str, dict[str, Any]]) -> Optional[str]:
    rec = _load_state()["refused"].get(_group_id(key))
    if (
        isinstance(rec, dict)
        and rec.get("tag") == tag
        and rec.get("rev") == VALIDATOR_REV
        and rec.get("digests") == {k: a["digest"] for k, a in assets.items()}
        and (not rec.get("expires") or time.time() < rec["expires"])
    ):
        return str(rec.get("reason") or "o arquivo foi recusado na conferência")
    return None


def _base_tag(key: str) -> str:
    """Última versão validada, ou a do pin."""
    records = _records(key)
    return records[0]["tag"] if records else _meta(key)["tag"]


def _plan(key: str, release: Optional[dict[str, Any]]) -> _Plan:
    """O que fazer com a release publicada. Não acessa a rede."""
    if release is None or release["draft"] or release["prerelease"]:
        return _Plan("keep", "current", "O repositório não tem versão estável publicada.")
    tag = release["tag_name"]
    records = _records(key)
    base = _base_tag(key)
    if not _TAG_SAFE_RE.fullmatch(tag):
        return _Plan("keep", "fallback", "O nome da versão publicada não é aceito pelo app.")
    order = compare_tags(tag, base)
    if order is None:
        return _Plan(
            "keep", "fallback", f"Não há como saber se {tag} é mais nova que {base}.", tag
        )
    if order < 0:
        return _Plan(
            "keep", "current", f"A versão em uso é mais nova que a publicada ({tag}).", tag
        )
    if not order and release.get("tag_only"):
        return _Plan("validated" if records else "pin", "current", "", tag)
    try:
        assets = _match_assets(key, release)
    except InvalidRelease as e:
        return _Plan("keep", "fallback", f"Na versão {tag}, {e}.", tag)
    if any(not a["digest"] for a in assets.values()):
        reason = f"A versão {tag} não publica o SHA-256 do arquivo."
        return _Plan("keep", "fallback" if order else "current", reason, tag)
    if not order:
        if records:
            same = all(records[0]["files"][k]["sha256"] == a["digest"] for k, a in assets.items())
            action = "validated"
        else:
            pins = _cache._pins().PINNED_SHA256
            same = all(pins[k].lower() == a["digest"] for k, a in assets.items())
            action = "pin"
        if same:
            return _Plan(action, "current", "", tag, assets)
        reason = f"O arquivo da versão {tag} foi trocado sem mudar o número da versão."
        return _Plan("keep", "fallback", reason, tag)
    for k, a in assets.items():
        expected = f"https://github.com/{_meta(k)['repo']}/releases/download/{tag}/"
        if not _NAME_SAFE_RE.fullmatch(a["name"]) or a["url"] != expected + a["name"]:
            return _Plan("keep", "fallback", "O endereço do download não é o esperado.", tag)
        if a["size"] and a["size"] > SPECS[k].max_bytes:
            return _Plan("keep", "fallback", f"O arquivo da versão {tag} é grande demais.", tag)
    refused = _refusal(key, tag, assets)
    if refused:
        return _Plan("keep", "fallback", f"A versão {tag} foi recusada: {refused}.", tag)
    return _Plan("download", "update", "", tag, assets)


# --- Download e validação -----------------------------------------------------


def _download(key: str, asset: dict[str, Any], dest: str) -> None:
    """Baixa para ``dest`` conferindo tamanho e SHA-256. Falha de rede é ApiError."""
    from core.progress import ProgressTracker, check_cancelled

    limit = SPECS[key].max_bytes
    partial = dest + ".partial"
    h = hashlib.sha256()
    written = 0
    tracker = ProgressTracker("cache_download", label="Baixando…")
    if asset["size"]:
        tracker.set_totals(bytes=asset["size"])
    try:
        with _http_open(asset["url"], {}, _DOWNLOAD_TIMEOUT, DOWNLOAD_HOSTS) as resp, open(
            partial, "wb"
        ) as out:
            declared = resp.headers.get("Content-Length") if resp.headers else None
            while True:
                check_cancelled()
                chunk = resp.read(_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                _require(written <= limit, "o arquivo é grande demais")
                h.update(chunk)
                out.write(chunk)
                tracker.add_bytes(len(chunk))
                tracker.tick()
            out.flush()
            os.fsync(out.fileno())
        if declared and declared.isdigit() and int(declared) != written:
            raise ApiError("o download foi interrompido")
        if h.hexdigest() != asset["digest"]:
            raise _DigestMismatch("o arquivo não confere com o SHA-256 publicado")
        os.replace(partial, dest)
        tracker.finish("Download concluído")
    except urllib.error.HTTPError as e:
        e.close()
        raise ApiError(f"o GitHub respondeu com erro {e.code}") from e
    except http.client.HTTPException as e:
        raise ApiError("o download foi interrompido") from e
    finally:
        if os.path.exists(partial):
            os.remove(partial)


class _DigestMismatch(InvalidRelease):
    pass


def _extract(path: str, kind: str, dest: str) -> None:
    from core.twilight import _extract_7z_safe, _extract_zip_safe

    if kind == "zip":
        _require(zipfile.is_zipfile(path), "o arquivo não é um zip íntegro")
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
            total, count = sum(i.file_size for i in infos), len(infos)
    else:
        import py7zr

        _require(py7zr.is_7zfile(path), "o arquivo não é um 7z íntegro")
        with py7zr.SevenZipFile(path, mode="r") as archive:
            listing = archive.list()
            total, count = sum(i.uncompressed or 0 for i in listing), len(listing)
    _require(
        total <= _MAX_UNPACKED_BYTES and count <= _MAX_ARCHIVE_MEMBERS,
        "o pacote extraído é grande demais",
    )
    # A extração confere o CRC de cada membro e recusa caminhos fora da pasta.
    (_extract_zip_safe if kind == "zip" else _extract_7z_safe)(path, dest)


def validate_file(key: str, path: str, tmp_dir: str) -> dict[str, str]:
    """Confere um arquivo contra o que os instaladores usam. {membro: sha256}."""
    spec = SPECS[key]
    _require(
        os.path.getsize(path) >= _cache._pins().MIN_SIZES.get(key, 1), "o arquivo é pequeno demais"
    )
    _require(not _cache._looks_like_html(path), "veio uma página da web no lugar do arquivo")
    if spec.kind == "nds":
        _require_nds(path, os.path.basename(path))
        return {}
    if spec.kind == "file":
        return spec.check(path) if spec.check else {}
    with tempfile.TemporaryDirectory(dir=tmp_dir, prefix="check_") as tree:
        _extract(path, spec.kind, tree)
        found = spec.check(tree) if spec.check else {}
        return {name: _cache._sha256_file(p) for name, p in found.items()}


def _remember_refusal(key: str, plan: _Plan, reason: str, ttl: Optional[int]) -> None:
    def change(state: dict[str, Any]) -> None:
        state["refused"][_group_id(key)] = {
            "tag": plan.tag,
            "digests": {k: a["digest"] for k, a in plan.assets.items()},
            "reason": reason,
            "rev": VALIDATOR_REV,
            "expires": time.time() + ttl if ttl else None,
        }

    _update_state(change)


def _fetch_and_validate(key: str, plan: _Plan, log_callback=None) -> dict[str, Artifact]:
    """Baixa e valida o grupo inteiro; só então publica no cache, de uma vez."""
    from core.progress import OperationCancelled

    _cache.ensure_cache_dir()
    os.makedirs(root_dir(), mode=0o700, exist_ok=True)
    _sweep_staging()
    tag = plan.tag or ""
    files: dict[str, dict[str, Any]] = {}
    members: dict[str, dict[str, str]] = {}
    with tempfile.TemporaryDirectory(dir=root_dir(), prefix=".staging_") as staging:
        try:
            for k, asset in plan.assets.items():
                emit_log(log_callback, f"Baixando {label(k)} {tag} do GitHub…")
                folder = os.path.join(staging, k)
                os.mkdir(folder)
                path = os.path.join(folder, asset["name"])
                _download(k, asset, path)
                members[k] = validate_file(k, path, staging)
                files[k] = {"name": asset["name"], "sha256": asset["digest"]}
        except (OperationCancelled, ApiError, OSError, ImportError, MemoryError):
            raise  # nada a ver com o conteúdo: tenta de novo no próximo uso
        except _DigestMismatch as e:
            _remember_refusal(key, plan, str(e), _DIGEST_REFUSAL_TTL)
            raise
        except InvalidRelease as e:
            reason = str(e).replace(staging + os.sep, "")
            _remember_refusal(key, plan, reason, None)
            raise InvalidRelease(reason) from e
        except Exception as e:  # zip/7z corrompido, membro inseguro
            reason = "o pacote está corrompido ou tem arquivos inseguros"
            _remember_refusal(key, plan, reason, None)
            raise InvalidRelease(reason) from e

        for k in files:
            final = _version_dir(k, tag)
            os.makedirs(os.path.dirname(final), mode=0o700, exist_ok=True)
            if os.path.isdir(final):
                shutil.rmtree(final)  # cópia que deixou de conferir
            os.replace(os.path.join(staging, k), final)
            _cache._write_sidecar(os.path.join(final, files[k]["name"]), files[k]["sha256"])

    def change(state: dict[str, Any]) -> None:
        gid = _group_id(key)
        old = [r for r in _records(key) if r["tag"] != tag]
        state["versions"][gid] = [
            {"tag": tag, "rev": VALIDATOR_REV, "files": files},
            *old,
        ][:_KEEP_VERSIONS]
        state["refused"].pop(gid, None)
        for k in files:
            book = state["ledger"].setdefault(k, {})
            book.pop(tag, None)
            book[tag] = {"sha256": files[k]["sha256"], "members": members[k]}
            for extra in list(book)[:-_MAX_LEDGER_TAGS]:
                del book[extra]

    _update_state(change)
    _prune(key)
    return {
        k: Artifact(
            os.path.join(_version_dir(k, tag), f["name"]), f["sha256"], tag, "latest"
        )
        for k, f in files.items()
    }


def _sweep_staging() -> None:
    """Remove downloads interrompidos por um fechamento forçado do app."""
    try:
        with os.scandir(root_dir()) as it:
            stale = [
                e.path
                for e in it
                if e.name.startswith(".staging_") and time.time() - e.stat().st_mtime > 86400
            ]
    except OSError:
        return
    for path in stale:
        shutil.rmtree(path, ignore_errors=True)


def _prune(key: str) -> None:
    """Fica com a versão atual e a anterior; o resto do cache da chave sai."""
    keep = {r["tag"] for r in _records(key)}
    for k in group_keys(key):
        folder = os.path.join(root_dir(), k)
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if name not in keep:
                shutil.rmtree(os.path.join(folder, name), ignore_errors=True)


def resolve(key: str, log_callback=None, force_channel: Optional[str] = None) -> Resolution:
    """Versão a usar para ``key`` e para o seu grupo, sempre da mesma release."""
    if key not in SPECS or (force_channel or channel()) != "latest":
        return Resolution(None)
    with _lock_for(_group_id(key)):
        try:
            repo = _meta(key)["repo"]
            _revalidate_stale(key)
            plan = _plan(key, fetch_release(repo, full=False))
            why = plan.reason
            if plan.action == "pin":
                return Resolution(None, True)
            if plan.action == "validated":
                arts = _artifacts_of(_records(key)[0], "latest")
                if arts:
                    return Resolution(arts)
                if not plan.assets:
                    plan = _plan(key, fetch_release(repo))
                if plan.action == "validated":
                    plan = plan._replace(action="download")  # sumiu ou estragou no cache
            if plan.action == "download":
                return Resolution(_fetch_and_validate(key, plan, log_callback))
        except (ApiError, InvalidRelease) as e:
            why = f"{str(e)[:1].upper()}{str(e)[1:]}."
        except (OSError, ImportError) as e:
            why = f"Falha ao baixar a versão mais recente ({type(e).__name__})."
        arts = _last_validated(key)
        using = next(iter(arts.values())).tag if arts else _meta(key)["tag"]
        emit_log(log_callback, f"ℹ️ {label(key)}: usando {using}. {redact_text(why)}")
        return Resolution(arts)


# --- Situação para a tela de Configurações ------------------------------------

_BOOT = "Grava código de boot no console: o app só troca esta versão depois de conferida."
_HOST = "É executado no computador: o app só usa a versão com hash fixo."
_NO_DIGEST = "A fonte não publica versão com SHA-256: o app usa a cópia com hash fixo."

_G_SOFTMOD = "DSi: desbloqueio"
_G_MENU = "Menus e carregadores"
_G_DSPICO = "DSPico"
_G_APPS = "Apps homebrew"
_G_EMU = "Emuladores"
_G_3DS = "Nintendo 3DS"
_G_TOOLS = "Ferramentas do computador"

_LABELS: dict[str, tuple[str, str]] = {
    "twilight_7z": ("TWiLight Menu++", _G_MENU),
    "twilight_vc_7z": ("TWiLight: Virtual Console", _G_MENU),
    "akmenu_next_flashcart": ("AKMenu-Next", _G_MENU),
    "nds_bootstrap_zip": ("nds-bootstrap", _G_MENU),
    "hiyacfw_7z": ("hiyaCFW", _G_MENU),
    "pico_launcher": ("Pico Launcher", _G_DSPICO),
    "pico_loader_dspico": ("Pico Loader", _G_DSPICO),
    "pico_launcher_enhanced": ("Pico Launcher Enhanced (não oficial)", _G_DSPICO),
    "pico_loader_enhanced_dspico": ("Pico Loader Enhanced (não oficial)", _G_DSPICO),
    "dspico_mass_storage": ("USB examples (mass-storage)", _G_DSPICO),
    "n3ds_luma": ("Luma3DS", _G_3DS),
    "n3ds_godmode9": ("GodMode9", _G_3DS),
    "twilight_3ds_7z": ("TWiLight Menu++ (3DS)", _G_3DS),
    "n3ds_finalize_romfs": ("Finalização (finalize.romfs)", _G_3DS),
    "n3ds_finalize_helper": ("Finalização (x_finalize_helper)", _G_3DS),
}

# (chaves, nome, grupo, versão exibida quando o pin não tem tag, motivo)
_NO_VERSION = "sem número de versão"
_PINNED_ITEMS: tuple[tuple[str, str, str, str, str], ...] = (
    ("unlaunch", "Unlaunch (instalador)", _G_SOFTMOD, "", _BOOT),
    ("pit_facebook", "Memory Pit", _G_SOFTMOD, _NO_VERSION, _BOOT),
    ("dumptool", "dumpTool", _G_SOFTMOD, _NO_VERSION, _BOOT),
    ("hiya_launcher_usa", "Launchers regionais do hiyaCFW", _G_SOFTMOD, _NO_VERSION, _NO_DIGEST),
    ("n3ds_boot9strap", "boot9strap", _G_3DS, "", _BOOT),
    ("n3ds_safeb9s", "SafeB9SInstaller", _G_3DS, "", _BOOT),
    ("n3ds_otherapp", "universal-otherapp", _G_3DS, "", _BOOT),
    ("n3ds_soundhax_usa_n3ds", "Soundhax", _G_3DS, "commit 653cbcc", _NO_DIGEST),
    ("n3ds_skaterhax_usa_v1117", "super-skaterhax", _G_3DS, _NO_VERSION, _NO_DIGEST),
    ("emu_gbarunner3", "GBARunner3", _G_EMU, _NO_VERSION, _NO_DIGEST),
    ("emu_snemulds_06a", "SNEmulDS 0.6a", _G_EMU, "0.6a", _NO_DIGEST),
    ("emu_snemulds_06d", "SNEmulDS 0.6d (Coto)", _G_EMU, "0.6d", _NO_DIGEST),
    ("emu_jenesisds", "jEnesisDS", _G_EMU, "0.7.4", _NO_DIGEST),
    ("emu_neods", "NeoDS", _G_EMU, _NO_VERSION, _NO_DIGEST),
    ("twlm_twltool_darwin", "Ferramentas do TWLMagician", _G_TOOLS, _NO_VERSION, _HOST),
    ("xdelta3_darwin_arm64", "xdelta3", _G_TOOLS, "", _HOST),
)


def _describe(key: str) -> tuple[str, str]:
    """(nome, grupo) para a tela e para o log."""
    if key in _LABELS:
        return _LABELS[key]
    if key.startswith("emu_"):
        from core.dspico_emulators import EMULATOR_CATALOG

        return next((e["label"] for e in EMULATOR_CATALOG if e["cache_key"] == key), key), _G_EMU
    from core.homebrew_catalog import title_for

    return title_for(key) or key, _G_APPS


def label(key: str) -> str:
    return _describe(key)[0]


def _latest_item(key: str, current_channel: str, entry: Optional[dict], error: str) -> dict:
    name, group = _describe(key)
    release = entry.get("release") if entry else None
    item: dict[str, Any] = {
        "key": key,
        "label": name,
        "group": group,
        "policy": "latest",
        "active_version": current_version(key)["tag"],
        "latest_version": release["tag_name"] if release else None,
        "pinned_version": _meta(key)["tag"],
    }
    if current_channel == "verified":
        state, reason = "pinned", "O canal escolhido usa só as versões conferidas pelo app."
    elif error:
        state, reason = "error", f"{error[:1].upper()}{error[1:]}."
    else:
        plan = _plan(key, release)
        state, reason = plan.state, plan.reason
    return {**item, "state": state, "reason": reason}


def status(force: bool = False) -> dict[str, Any]:
    """Versão em uso e versão publicada de cada componente. Não baixa nenhum pacote.

    Consulta o GitHub no máximo uma vez por hora por repositório; ``force`` reduz esse
    prazo para cinco minutos. A tag vem da página pública; a API, que sem token aceita
    60 consultas por hora, só entra quando há versão nova.
    """
    global _offline_until

    current = channel()
    entries: dict[str, Optional[dict[str, Any]]] = {}
    errors: dict[str, str] = {}
    repos = sorted({_meta(k)["repo"] for k in SPECS})

    def load(repo: str) -> None:
        if current != "latest":
            entries[repo] = _cached_release(repo)
            return
        try:
            entries[repo] = _fetch_entry(repo, force, full=False)
        except ApiError as e:
            entry = entries[repo] = _cached_release(repo)
            # Uma resposta da última hora ainda vale: a consulta forçada só não saiu.
            if not entry or time.time() - entry["fetched_at"] >= API_TTL_SECONDS:
                errors[repo] = str(e)

    if force:
        _offline_until = 0.0
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(load, repos))

    items = [
        _latest_item(k, current, entries[_meta(k)["repo"]], errors.get(_meta(k)["repo"], ""))
        for k in SPECS
    ]
    pins = _cache._pins()
    for key, name, group, shown, reason in _PINNED_ITEMS:
        tag = (pins.PIN_META.get(key) or {}).get("tag") or shown
        items.append(
            {
                "key": key,
                "label": name,
                "group": group,
                "policy": "pinned",
                "active_version": tag,
                "latest_version": None,
                "pinned_version": tag,
                "state": "pinned",
                "reason": reason,
            }
        )
    checked = [e["fetched_at"] for e in entries.values() if e]
    return {
        "success": True,
        "channel": current,
        "checked_at": max(checked) if checked else None,
        "items": items,
    }
