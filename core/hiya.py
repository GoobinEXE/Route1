"""Instalação headless de hiyaCFW (SDNAND) com tools do TWLMagician pinado."""

from __future__ import annotations

import os
import platform
import shutil
import struct
import subprocess
import tempfile
from binascii import hexlify
from datetime import datetime
from typing import Optional

from core.cache import CACHE_DIR, digest_ok, ensure_cached, ensure_cache_dir, ensure_pinned
from core.logging_util import emit_log
from core.privacy import expand_user_path, redact_path
from core.sdio import UndoStack, copy_verified, sync_volume
from core.twilight import (
    _cleanup_baks,
    _extract_7z_safe,
    _find_case_insensitive,
    _free_backup_name,
    _safe_under,
    _stage_dir_copy,
    _stage_file_copy,
    install_twilight_menu,
)

_NAND_MIN_BYTES = 100 * 1024 * 1024
_NOCASH_MAGIC = b"DSi eMMC CID/CPU"
_REGION_CODES = {
    "484e4143": "CHN",
    "484e4145": "USA",
    "484e414a": "JPN",
    "484e414b": "KOR",
    "484e4150": "EUR",
    "484e4155": "AUS",
}
_LAUNCHER_PIN_KEYS = {
    "USA": "hiya_launcher_usa",
    "EUR": "hiya_launcher_eur",
    "JPN": "hiya_launcher_jpn",
    "AUS": "hiya_launcher_aus",
    "CHN": "hiya_launcher_chn",
    "KOR": "hiya_launcher_kor",
}
# O pacote do hiyaCFW acompanha a release mais recente, mas o ndstool.exe dele é
# executado no computador (Windows): só roda a cópia conferida, da v1.6.2.
_NDSTOOL_SHA256 = "8094eb1409907bdd4569ef2f7f3dcd47daafb2a4a283f0677466a6a7a79bdf95"
_TWL_TIMEOUT = 600
_EXTRACT_TIMEOUT = 600
# Offset da 1.ª partição FAT (TWLN) na NAND DSi — igual ao TWLMagician/fatcat
_TWLN_FAT_OFFSET = "1109504"


def hiya_markers_ok(mount_path: str) -> bool:
    """True se hiyaCFW parece instalado (hiya.dsi + pasta hiya)."""
    return os.path.isfile(os.path.join(mount_path, "hiya.dsi")) and os.path.isdir(
        os.path.join(mount_path, "hiya")
    )


def _run(cmd: list[str], *, cwd: str, timeout: int, log_callback=None) -> None:
    emit_log(log_callback, f"Exec: {os.path.basename(cmd[0])} …")
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"Timeout ({timeout}s) em {os.path.basename(cmd[0])}") from e
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(
            f"{os.path.basename(cmd[0])} falhou (código {proc.returncode})"
            + (f": {err[:200]}" if err else "")
        )


def ensure_twlmagician_tools(log_callback=None) -> dict[str, str]:
    """
    Garante tools pinados do TWLMagician (twltool / 7za|7z / fatcat / ndsblc).

    O release macOS é só o GUI PyInstaller — as tools vêm de Darwin/ no
    repositório (pins SHA-256). A extração da NAND usa fatcat (o 7za
    standalone no Darwin não abre .img de NAND como arquivo).
    """
    system = platform.system()
    if system == "Darwin":
        specs = {
            "twltool": "twlm_twltool_darwin",
            "za": "twlm_7za_darwin",
            "fatcat": "twlm_fatcat_darwin",
            "ndsblc": "twlm_ndsblc_darwin",
        }
    elif system == "Windows":
        specs = {
            "twltool": "twlm_twltool_win",
            "za": "twlm_7z_win",
            "fatcat": "twlm_fatcat_win",
            "ndsblc": None,
            "dll": "twlm_7z_dll_win",
        }
    else:
        machine = platform.machine().lower()
        if machine not in ("x86_64", "amd64"):
            raise RuntimeError(
                "As ferramentas do TWLMagician para Linux só existem para x86_64 "
                f"(este computador é {platform.machine() or 'de arquitetura desconhecida'}). "
                "Use um computador com macOS, Windows ou Linux x86_64 para esta etapa."
            )
        specs = {
            "twltool": "twlm_twltool_linux",
            "za": "twlm_7za_linux",
            "fatcat": "twlm_fatcat_linux",
            "ndsblc": "twlm_ndsblc_linux",
        }

    emit_log(log_callback, "Preparando ferramentas do TWLMagician (versões conferidas)…")
    twltool = ensure_cached(specs["twltool"], log_callback)
    za = ensure_cached(specs["za"], log_callback)
    fatcat = ensure_cached(specs["fatcat"], log_callback)

    # Windows: 7z.dll tem de estar ao lado de 7z.exe
    if specs.get("dll"):
        dll_src = ensure_cached(specs["dll"], log_callback)
        dll_dst = os.path.join(os.path.dirname(za), "7z.dll")
        if os.path.realpath(dll_src) != os.path.realpath(dll_dst):
            try:
                shutil.copy2(dll_src, dll_dst)
            except OSError as e:
                raise RuntimeError(f"Não foi possível colocar 7z.dll junto de 7z.exe: {e}") from e

    ndsblc = ""
    if specs.get("ndsblc"):
        ndsblc = ensure_cached(specs["ndsblc"], log_callback)

    missing = []
    if not os.path.isfile(twltool):
        missing.append("twltool")
    if not os.path.isfile(za):
        missing.append("7za")
    if not os.path.isfile(fatcat):
        missing.append("fatcat")
    if missing:
        raise RuntimeError(
            "Tools TWLMagician incompletos após download: " + ", ".join(missing)
        )

    if platform.system() != "Windows":
        for p in (twltool, za, fatcat, ndsblc):
            if p and os.path.isfile(p):
                try:
                    os.chmod(p, 0o755)
                except OSError:
                    pass

    tool_dir = os.path.dirname(twltool)
    return {
        "root": tool_dir,
        "twltool": twltool,
        "za": za,
        "fatcat": fatcat,
        "ndsblc": ndsblc,
        "tool_dir": tool_dir,
    }


_HIYA_SDNAND_DIR = "for SDNAND SD card"
_HIYA_BOOTLOADER_FILES = (
    "bootloader arm7 patch.ips",
    "bootloader arm9 patch.ips",
    "bootloader arm9 append to start.bin",
    "banner.bin",
    "header.bin",
)


def locate_hiyacfw_root(root: str) -> Optional[str]:
    """Pasta do pacote que contém 'for SDNAND SD card' (a raiz ou um nível abaixo)."""
    for name in ("", *sorted(os.listdir(root))):
        cand = os.path.join(root, name) if name else root
        if os.path.isdir(os.path.join(cand, _HIYA_SDNAND_DIR)):
            return cand
    return None


def hiyacfw_tree_ok(root: str) -> tuple[bool, str]:
    """Confere se o pacote extraído tem tudo o que a instalação usa."""
    from core.validate import validate_nds_header

    base = locate_hiyacfw_root(root)
    if not base:
        return False, f"falta a pasta '{_HIYA_SDNAND_DIR}'"
    sdnand = os.path.join(base, _HIYA_SDNAND_DIR)
    if not validate_nds_header(os.path.join(sdnand, "hiya.dsi"))[0]:
        return False, "hiya.dsi ausente ou inválido"
    if not os.path.isdir(os.path.join(sdnand, "hiya")):
        return False, "falta a pasta hiya"
    for app_id in _REGION_CODES:
        tmd = os.path.join(sdnand, "title", "00030017", app_id, "content", "title.tmd")
        if not os.path.isfile(tmd):
            return False, f"falta o title.tmd da região {_REGION_CODES[app_id]}"
    for name in _HIYA_BOOTLOADER_FILES:
        path = os.path.join(base, "for PC", "bootloader files", name)
        if not os.path.isfile(path) or os.path.getsize(path) <= 0:
            return False, f"falta {name}"
    return True, "ok"


def _trusted_ndstool(pc: str, work: str, log_callback=None) -> str:
    """ndstool.exe com o hash conferido: o do pacote em uso ou o do pacote do pin."""
    exe = os.path.join(pc, "ndstool.exe")
    if os.path.isfile(exe) and digest_ok(exe, _NDSTOOL_SHA256):
        return exe
    emit_log(log_callback, "O ndstool.exe deste pacote não é o conferido; usando o da v1.6.2.")
    pinned = _extract_hiyacfw_7z(
        ensure_pinned("hiyacfw_7z", log_callback), os.path.join(work, "pinned_hiya"), log_callback
    )
    exe = os.path.join(pinned, "for PC", "bootloader files", "ndstool.exe")
    if not os.path.isfile(exe) or not digest_ok(exe, _NDSTOOL_SHA256):
        raise RuntimeError("ndstool.exe não confere com o hash fixo; bootloader não gerado.")
    return exe


def _extract_hiyacfw_7z(archive: str, dest: str, log_callback=None) -> str:
    emit_log(log_callback, "Extraindo hiyaCFW.7z…")
    with tempfile.TemporaryDirectory(dir=CACHE_DIR, prefix="hiya_7z_") as tmp:
        _extract_7z_safe(archive, tmp)

        staging = dest + f".staging_{os.getpid()}"
        if os.path.isdir(staging):
            shutil.rmtree(staging, ignore_errors=True)
        shutil.copytree(tmp, staging)
        if os.path.isdir(dest):
            shutil.rmtree(dest, ignore_errors=True)
        os.rename(staging, dest)

    found = locate_hiyacfw_root(dest)
    if not found:
        raise RuntimeError("Pacote hiyaCFW sem pasta 'for SDNAND SD card'.")
    return found


def read_nocash_footer(nand_path: str) -> tuple[str, str]:
    """
    Lê CID e Console ID do footer No$GBA.
    Devolve (cid_hex_upper, console_id_hex_upper).
    """
    size = os.path.getsize(nand_path)
    if size < _NAND_MIN_BYTES:
        raise RuntimeError(
            f"nand.bin pequeno demais ({size // (1024 * 1024)} MiB). "
            "É necessário um dump completo do dumpTool."
        )
    with open(nand_path, "rb") as f:
        f.seek(-64, 2)
        magic = f.read(0x10)
        if magic != _NOCASH_MAGIC:
            raise RuntimeError(
                "Rodapé No$GBA ausente no nand.bin. "
                "Use o backup do dumpTool (com rodapé), e não um dump bruto sem rodapé."
            )
        cid = hexlify(f.read(0x10)).upper().decode("ascii")
        console_raw = f.read(8)
        console_id = hexlify(bytearray(reversed(console_raw))).upper().decode("ascii")
    return cid, console_id


def resolve_nand_path(mount_path: str, nand_path: str = "") -> str:
    """
    Resolve path do nand.bin: argumento tipado, dump no cartão, ou allowlist
    Desktop/Downloads/cache.
    """
    if nand_path:
        cleaned = expand_user_path(nand_path) if nand_path.startswith("~") else nand_path
        cleaned = cleaned.strip()
        if not cleaned:
            raise RuntimeError("Caminho do nand.bin vazio.")
        # relativo ao mount?
        if not os.path.isabs(cleaned):
            cand = os.path.join(mount_path, cleaned.replace("\\", "/"))
            if os.path.isfile(cand):
                return os.path.realpath(cand)
        real = os.path.realpath(cleaned)
        if not os.path.isfile(real):
            raise RuntimeError(f"nand.bin não encontrado: {redact_path(cleaned)}")
        # allowlist: sob o mount, Desktop, Downloads ou cache
        allowed_roots = [
            mount_path,
            os.path.expanduser("~/Desktop"),
            os.path.expanduser("~/Downloads"),
            CACHE_DIR,
        ]
        if not any(_safe_under(root, real) for root in allowed_roots):
            raise RuntimeError(
                "nand.bin fora da allowlist (cartão, Desktop, Downloads ou cache)."
            )
        return real

    dumps = _find_nand_dumps(mount_path)
    plausible = [d for d in dumps if d.get("plausible")]
    if not plausible:
        raise RuntimeError(
            "Nenhum DT*/nand.bin válido no cartão. "
            "Faça o dump com dumpTool ou indique o caminho do nand.bin."
        )
    rel = plausible[0]["rel_path"]
    return os.path.realpath(os.path.join(mount_path, rel))


def _find_nand_dumps(mount_path: str) -> list:
    """Delega a inspect_sd (import local evita ciclo hiya↔inspect_sd)."""
    from core.inspect_sd import _find_nand_dumps as _find

    return _find(mount_path)


def _apply_ips(patch_path: str, target_path: str) -> None:
    """Aplica patch IPS (formato usado pelo TWLMagician / hiyaCFW)."""
    patch_size = os.path.getsize(patch_path)
    with open(patch_path, "rb") as patchfile, open(target_path, "r+b") as target:
        if patchfile.read(5) != b"PATCH":
            raise RuntimeError(f"IPS inválido: {os.path.basename(patch_path)}")

        def unpack_int(bstr: bytes) -> int:
            (ret_val,) = struct.unpack_from(
                ">I", b"\x00" * (4 - len(bstr)) + bstr
            )
            return ret_val

        r = patchfile.read(3)
        while patchfile.tell() not in (patch_size, patch_size - 3):
            offset = unpack_int(r)
            r = patchfile.read(2)
            size = unpack_int(r)
            if size == 0:
                r = patchfile.read(2)
                rle_size = unpack_int(r)
                data = patchfile.read(1) * rle_size
            else:
                data = patchfile.read(size)
            target.seek(offset)
            target.write(data)
            r = patchfile.read(3)
        if patch_size - 3 == patchfile.tell():
            trim_size = unpack_int(patchfile.read(3))
            target.truncate(trim_size)


def _detect_region(sdnand_root: str) -> tuple[str, str]:
    """Devolve (app_id_hex, region_name) a partir de title/00030017."""
    base = os.path.join(sdnand_root, "title", "00030017")
    if not os.path.isdir(base):
        raise RuntimeError("SDNAND sem title/00030017 — extract incompleto.")
    for app in os.listdir(base):
        content = os.path.join(base, app, "content")
        if not os.path.isdir(content):
            continue
        for f in os.listdir(content):
            if f.lower().endswith(".app") and f.lower().startswith("0000000"):
                region = _REGION_CODES.get(app.lower())
                if not region:
                    raise RuntimeError(f"Launcher/região não suportada: {app}")
                return app, region
    raise RuntimeError("Não foi possível detectar a região do NAND.")


def _region_tmd(sdnand_pkg: str, app_id: str, region: str) -> str:
    """title.tmd da região no pacote, sem diferenciar maiúsculas; nunca de outra região.

    O fatcat entrega o app_id em maiúsculas (484E4145) e o pacote usa minúsculas.
    """
    titles = os.path.join(sdnand_pkg, "title", "00030017")
    folder = _find_case_insensitive(titles, app_id) if os.path.isdir(titles) else None
    content = _find_case_insensitive(folder, "content") if folder else None
    tmd = _find_case_insensitive(content, "title.tmd") if content else None
    if not tmd or not os.path.isfile(tmd):
        raise RuntimeError(
            f"O pacote do hiyaCFW não traz o title.tmd da região {region}. "
            "Nada foi gravado no cartão."
        )
    return tmd


def _drop_stale_launcher_apps(
    undo: UndoStack, mount_path: str, staged_content: str, app_id: str, baks: list, log
) -> None:
    """Tira do cartão os .app do launcher que a instalação nova não traz.

    Só o diretório do título do launcher é tocado. Cada arquivo vira um backup
    que o rollback devolve; quem chama apaga os backups depois da validação.
    """
    titles = os.path.join(mount_path, "title", "00030017")
    folder = _find_case_insensitive(titles, app_id) if os.path.isdir(titles) else None
    content = _find_case_insensitive(folder, "content") if folder else None
    if not content or not os.path.isdir(content):
        return
    wanted = {n.lower() for n in os.listdir(staged_content)}
    for name in sorted(os.listdir(content)):
        path = os.path.join(content, name)
        if (
            not name.lower().endswith(".app")
            or name.lower() in wanted
            or os.path.islink(path)
            or not os.path.isfile(path)
        ):
            continue
        bak = _free_backup_name(path)
        os.replace(path, bak)
        undo.push_restore_file(bak, path)
        baks.append(bak)
        log(f"Removido o launcher antigo {name}.")


def _build_bootloader(
    work: str,
    hiya_root: str,
    tools: dict[str, str],
    nand_copy: str,
    log_callback=None,
) -> str:
    """Extrai BIOS, patcha e gera bootloader.nds. Devolve path do bootloader."""
    twltool = tools["twltool"]
    _run([twltool, "boot2", "--in", nand_copy], cwd=work, timeout=_TWL_TIMEOUT, log_callback=log_callback)

    for name in ("arm7.bin", "arm9.bin"):
        if not os.path.isfile(os.path.join(work, name)):
            raise RuntimeError(f"twltool boot2 não gerou {name}")

    pc = os.path.join(hiya_root, "for PC", "bootloader files")
    if not os.path.isdir(pc):
        # procurar
        for walk_root, dirs, _ in os.walk(hiya_root):
            if "bootloader files" in dirs:
                pc = os.path.join(walk_root, "bootloader files")
                break
    if not os.path.isdir(pc):
        raise RuntimeError("Pasta 'for PC/bootloader files' ausente no hiyaCFW.")

    _apply_ips(os.path.join(pc, "bootloader arm7 patch.ips"), os.path.join(work, "arm7.bin"))
    _apply_ips(os.path.join(pc, "bootloader arm9 patch.ips"), os.path.join(work, "arm9.bin"))

    prepend = os.path.join(pc, "bootloader arm9 append to start.bin")
    arm9 = os.path.join(work, "arm9.bin")
    with open(arm9, "rb") as f:
        data = f.read()
    with open(arm9, "wb") as f, open(prepend, "rb") as pre:
        f.write(pre.read())
        f.write(data)

    bootloader = os.path.join(work, "bootloader.nds")
    ndsblc = tools.get("ndsblc") or ""
    if ndsblc and os.path.isfile(ndsblc):
        exe = ndsblc
    else:
        exe = _trusted_ndstool(pc, work, log_callback)  # Windows

    _run(
        [
            exe,
            "-c",
            "bootloader.nds",
            "-9",
            "arm9.bin",
            "-7",
            "arm7.bin",
            "-t",
            os.path.join(pc, "banner.bin"),
            "-h",
            os.path.join(pc, "header.bin"),
        ],
        cwd=work,
        timeout=_TWL_TIMEOUT,
        log_callback=log_callback,
    )
    if not os.path.isfile(bootloader):
        raise RuntimeError("Falha ao gerar bootloader.nds")
    return bootloader


def _decrypt_and_extract_sdnand(
    work: str,
    tools: dict[str, str],
    nand_copy: str,
    console_id: str,
    log_callback=None,
) -> str:
    """
    nandcrypt + extração da partição TWLN via fatcat (offset 1109504).

    No Darwin o 7za pinado não abre .img de NAND como arquivo; o TWLMagician
    oficial usa fatcat neste passo.
    """
    img = os.path.join(work, f"{console_id}.img")
    twltool = tools["twltool"]
    fatcat = tools.get("fatcat") or ""
    if not fatcat or not os.path.isfile(fatcat):
        raise RuntimeError("fatcat ausente — necessário para extrair a SDNAND.")

    _run(
        [twltool, "nandcrypt", "--in", nand_copy, "--out", img],
        cwd=work,
        timeout=_TWL_TIMEOUT,
        log_callback=log_callback,
    )
    if not os.path.isfile(img):
        raise RuntimeError("nandcrypt não gerou a imagem descriptografada.")
    try:
        img_size = os.path.getsize(img)
    except OSError:
        img_size = 0
    if img_size < _NAND_MIN_BYTES:
        raise RuntimeError(
            f"Imagem descriptografada pequena demais ({img_size} bytes)."
        )

    sdnand = os.path.join(work, "sdnand_out")
    os.makedirs(sdnand, exist_ok=True)
    emit_log(log_callback, "Extraindo partição TWLN com fatcat…")
    # fatcat -O <offset> -x <outdir> <image>
    _run(
        [fatcat, "-O", _TWLN_FAT_OFFSET, "-x", sdnand, img],
        cwd=work,
        timeout=_EXTRACT_TIMEOUT,
        log_callback=log_callback,
    )
    # Sanidade mínima: sys/ ou title/ devem existir após extract
    if not (
        os.path.isdir(os.path.join(sdnand, "title"))
        or os.path.isdir(os.path.join(sdnand, "sys"))
    ):
        raise RuntimeError(
            "O fatcat foi executado, mas a SDNAND ficou vazia ou incompleta "
            "(sem title/ nem sys/). Verifique o nand.bin."
        )
    return sdnand


def _install_launcher_app(
    work: str,
    tools: dict[str, str],
    region: str,
    app_id: str,
    launcher_folder: str,
    log_callback=None,
) -> str:
    """Baixa launcher pinado, extrai .app, copia para launcher_folder. Devolve nome do .app."""
    pin_key = _LAUNCHER_PIN_KEYS.get(region)
    if not pin_key:
        raise RuntimeError(f"Sem pin de launcher para região {region}.")
    launcher_arc = ensure_cached(pin_key, log_callback)
    # copiar para work com nome da região (7za espera esse nome)
    local_arc = os.path.join(work, region)
    shutil.copy2(launcher_arc, local_arc)

    if region in ("CHN", "KOR"):
        launcher_app = "00000000.app"
    else:
        launcher_app = "00000002.app"

    password = app_id.lower()
    za = tools["za"]
    _run(
        [za, "x", "-bso0", "-y", f"-p{password}", local_arc, launcher_app],
        cwd=work,
        timeout=120,
        log_callback=log_callback,
    )
    app_path = os.path.join(work, launcher_app)
    if not os.path.isfile(app_path):
        raise RuntimeError(f"Falha ao extrair {launcher_app} do launcher {region}.")

    os.makedirs(launcher_folder, exist_ok=True)
    # limpar apps antigos (exceto title.tmd se update)
    for name in os.listdir(launcher_folder):
        if name.lower() == "title.tmd":
            continue
        fp = os.path.join(launcher_folder, name)
        try:
            if os.path.isfile(fp):
                os.chmod(fp, 0o666)
                os.remove(fp)
        except OSError:
            pass
    shutil.copy2(app_path, os.path.join(launcher_folder, launcher_app))
    return launcher_app


def update_hiya_only(mount_path: str, log_callback=None) -> tuple[bool, str]:
    """Substitui só hiya.dsi a partir do pacote em uso (update leve)."""
    log = lambda msg: emit_log(log_callback, msg)
    if not hiya_markers_ok(mount_path):
        return False, "hiyaCFW não detectado no cartão — use a instalação completa."

    try:
        archive = ensure_cached("hiyacfw_7z", log_callback)
        hiya_root = _extract_hiyacfw_7z(
            archive, os.path.join(CACHE_DIR, "hiyaCFW_extract"), log_callback
        )
    except Exception as e:
        return False, f"Não foi possível obter hiyaCFW: {e}"

    src = os.path.join(hiya_root, "for SDNAND SD card", "hiya.dsi")
    if not os.path.isfile(src):
        # procurar
        found = None
        for walk_root, _d, files in os.walk(hiya_root):
            if "hiya.dsi" in files:
                found = os.path.join(walk_root, "hiya.dsi")
                break
        if not found:
            return False, "hiya.dsi ausente no pacote."
        src = found

    undo = UndoStack()
    baks: list[Optional[str]] = []
    try:
        bak = _stage_file_copy(
            undo, src, os.path.join(mount_path, "hiya.dsi"), log_callback
        )
        baks.append(bak)
        sync_volume(mount_path)
        _cleanup_baks(baks)
        log("✅ hiya.dsi atualizado.")
        return True, "hiyaCFW atualizado (hiya.dsi)."
    except Exception as e:
        e = undo.rollback_error(e, log_callback, mount_path=mount_path)
        return False, str(e)


def _sweep_stale_hiya_work(log) -> None:
    """Remove pastas hiya_work_* órfãs (com cópia do nand.bin) do cache.

    Roda sob OP_LOCK, então nenhuma outra instalação usa essas pastas agora.
    """
    try:
        names = os.listdir(CACHE_DIR)
    except OSError:
        return
    removed = 0
    for name in names:
        if not name.startswith("hiya_work_"):
            continue
        path = os.path.join(CACHE_DIR, name)
        if os.path.islink(path) or not os.path.isdir(path):
            continue
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            removed += 1
    if removed:
        log(f"Removidas {removed} cópias temporárias antigas do nand.bin.")


def _raise_walk_error(error: OSError) -> None:
    raise error


def _files_under(mount_path: str, folder: str) -> list[str]:
    """Arquivos de ``folder``, relativos ao cartão. Falha de leitura levanta."""
    found: list[str] = []
    for root, _dirs, files in os.walk(folder, onerror=_raise_walk_error):
        for name in files:
            if name.startswith("._") or name == ".DS_Store":
                continue
            found.append(os.path.relpath(os.path.join(root, name), mount_path))
    return sorted(found)


def _dsiware_save_files(mount_path: str) -> list[str]:
    """Arquivos sob title/<hi>/<lo>/data/ da SDNAND que já está no cartão."""
    title = os.path.join(mount_path, "title")
    if not os.path.isdir(title):
        return []
    saves: list[str] = []
    for hi in sorted(os.listdir(title)):
        hi_dir = os.path.join(title, hi)
        if not os.path.isdir(hi_dir):
            continue
        for lo in sorted(os.listdir(hi_dir)):
            data = os.path.join(hi_dir, lo, "data")
            if os.path.isdir(data):
                saves.extend(_files_under(mount_path, data))
    return saves


def _backup_sdnand(mount_path: str, log_callback=None) -> tuple[str, list[str]]:
    """
    Copia title/*/*/data/ e shared1/ do cartão para o cache antes da SDNAND nova.

    Devolve (pasta do backup, saves relativos ao cartão); pasta vazia quando não
    há o que guardar.
    """
    saves = _dsiware_save_files(mount_path)
    shared = os.path.join(mount_path, "shared1")
    shared_files = _files_under(mount_path, shared) if os.path.isdir(shared) else []
    if not saves and not shared_files:
        return "", []

    base = os.path.join(CACHE_DIR, "hiya_backup")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = os.path.join(base, stamp)
    n = 2
    while os.path.exists(dest):
        dest = os.path.join(base, f"{stamp}_{n}")
        n += 1
    os.makedirs(dest)
    for rel in saves + shared_files:
        copy_verified(os.path.join(mount_path, rel), os.path.join(dest, rel))
    emit_log(
        log_callback,
        f"💾 Backup da SDNAND atual (saves e shared1): {redact_path(dest)}",
    )
    return dest, saves


def install_hiya_cfw(
    mount_path: str,
    nand_path: str = "",
    *,
    update_only: bool = False,
    reset_saves: bool = False,
    trusted_nand: bool = False,
    log_callback=None,
) -> tuple[bool, str]:
    """
    Instala hiyaCFW + SDNAND no cartão a partir do nand.bin do usuário.
    Nunca escreve na SysNAND do console.

    Numa reinstalação, os saves de DSiWare do cartão são guardados no cache e
    devolvidos por cima da SDNAND nova, salvo com ``reset_saves=True``.

    ``trusted_nand`` vale para um arquivo que o usuário escolheu no diálogo nativo
    ou que o app encontrou: ele pode estar fora das pastas aceitas de um caminho
    vindo da tela.
    """
    log = lambda msg: emit_log(log_callback, msg)

    if update_only and hiya_markers_ok(mount_path):
        return update_hiya_only(mount_path, log_callback)

    log("=== Instalando hiyaCFW (SDNAND) ===")
    log("O app não grava na NAND do console — só no cartão SD.")

    try:
        if trusted_nand:
            nand = os.path.realpath(nand_path)
        else:
            nand = resolve_nand_path(mount_path, nand_path)
        cid, console_id = read_nocash_footer(nand)
        log(f"NAND OK (footer No$GBA). Console ID: {console_id[:4]}…")
        # cid não é logado na íntegra por privacidade — só prefixo curto
        _ = cid
    except Exception as e:
        return False, str(e)

    try:
        from core.emunand import require_work_space

        require_work_space()
        tools = ensure_twlmagician_tools(log_callback)
        archive = ensure_cached("hiyacfw_7z", log_callback)
        hiya_root = _extract_hiyacfw_7z(
            archive, os.path.join(CACHE_DIR, "hiyaCFW_extract"), log_callback
        )
    except Exception as e:
        return False, f"Falha ao preparar tools/pacote: {e}"

    # Uma execução interrompida (app fechado à força, queda de energia) deixa a
    # cópia decifrada do nand.bin no cache; apagar antes de criar outra.
    _sweep_stale_hiya_work(log)

    # Trabalho em staging — nunca decrypt in-place no nand do usuário
    with tempfile.TemporaryDirectory(dir=CACHE_DIR, prefix="hiya_work_") as work:
        try:
            nand_copy = os.path.join(work, "nand.bin")
            log("Copiando nand.bin para staging…")
            shutil.copy2(nand, nand_copy)

            log("Gerando bootloader…")
            bootloader = _build_bootloader(
                work, hiya_root, tools, nand_copy, log_callback
            )

            log("Descriptografando NAND e extraindo SDNAND (pode demorar)…")
            sdnand = _decrypt_and_extract_sdnand(
                work, tools, nand_copy, console_id, log_callback
            )

            app_id, region = _detect_region(sdnand)
            log(f"Região detectada: {region}")

            # Mesclar arquivos hiyaCFW no sdnand staging
            sdnand_pkg = os.path.join(hiya_root, "for SDNAND SD card")
            if not os.path.isdir(sdnand_pkg):
                for walk_root, dirs, _ in os.walk(hiya_root):
                    if "for SDNAND SD card" in dirs:
                        sdnand_pkg = os.path.join(walk_root, "for SDNAND SD card")
                        break

            # Copiar hiya/ photo/ hiya.dsi para sdnand staging
            for name in ("hiya", "photo"):
                src = os.path.join(sdnand_pkg, name)
                if os.path.isdir(src):
                    dst = os.path.join(sdnand, name)
                    if os.path.isdir(dst):
                        shutil.rmtree(dst)
                    shutil.copytree(src, dst)
            hiya_dsi = os.path.join(sdnand_pkg, "hiya.dsi")
            if os.path.isfile(hiya_dsi):
                shutil.copy2(hiya_dsi, os.path.join(sdnand, "hiya.dsi"))

            # bootloader
            hiya_dir = os.path.join(sdnand, "hiya")
            os.makedirs(hiya_dir, exist_ok=True)
            shutil.copy2(bootloader, os.path.join(hiya_dir, "bootloader.nds"))

            launcher_folder = os.path.join(
                sdnand, "title", "00030017", app_id, "content"
            )
            launcher_app = _install_launcher_app(
                work, tools, region, app_id, launcher_folder, log_callback
            )

            # title.tmd do pacote: falha antes de qualquer escrita no cartão
            shutil.copy2(
                _region_tmd(sdnand_pkg, app_id, region),
                os.path.join(launcher_folder, "title.tmd"),
            )

            log(f"Launcher {region} ({launcher_app}) instalado no staging.")

            # Promote SDNAND para o cartão (pastas críticas)
            undo = UndoStack()
            baks: list[Optional[str]] = []
            critical_dirs = (
                "title",
                "ticket",
                "sys",
                "shared1",
                "shared2",
                "hiya",
                "photo",
            )
            try:
                # Antes de qualquer escrita: sem backup completo, nada é gravado.
                backup_dir, saves = _backup_sdnand(mount_path, log_callback)

                for dname in critical_dirs:
                    src = os.path.join(sdnand, dname)
                    if not os.path.isdir(src):
                        continue
                    dst = os.path.join(mount_path, dname)
                    log(f"Copiando {dname}/…")
                    n = _stage_dir_copy(undo, src, dst, log_callback, baks=baks)
                    log(f"✅ {dname}/ ({n} arquivos).")
                    if dname == "title":
                        _drop_stale_launcher_apps(
                            undo, mount_path, launcher_folder, app_id, baks, log
                        )

                if saves and reset_saves:
                    log("Saves de DSiWare não restaurados (reinício pedido).")
                elif saves:
                    for rel in saves:
                        bak = _stage_file_copy(
                            undo,
                            os.path.join(backup_dir, rel),
                            os.path.join(mount_path, rel),
                            log_callback,
                        )
                        baks.append(bak)
                    log(f"✅ Saves de DSiWare preservados ({len(saves)} arquivos).")

                # arquivos na raiz do SDNAND relevantes
                for fname in ("hiya.dsi",):
                    src = os.path.join(sdnand, fname)
                    if os.path.isfile(src):
                        bak = _stage_file_copy(
                            undo,
                            src,
                            os.path.join(mount_path, fname),
                            log_callback,
                        )
                        baks.append(bak)
                        log(f"✅ {fname} copiado.")

                # TWiLight se faltar
                from core.exploits import _twilight_present

                if not _twilight_present(mount_path):
                    log("TWiLight ausente — instalando…")
                    ok, msg = install_twilight_menu(
                        mount_path, log_callback=log_callback, undo=undo, baks=baks
                    )
                    if not ok:
                        raise RuntimeError(f"hiya OK parcial, mas TWiLight falhou: {msg}")

                sync_volume(mount_path)

                if not hiya_markers_ok(mount_path):
                    raise RuntimeError("Validação pós-install: hiya.dsi/hiya ausente.")
                # Só depois da validação: até aqui o rollback precisa dos backups.
                _cleanup_baks(baks)

                log("🎉 hiyaCFW + SDNAND instalados no SD.")
                log(
                    "No DSi (Unlaunch): A+B → OPTIONS → NO BUTTON → hiyaCFW. "
                    "Não faça system update."
                )
                return True, (
                    "hiyaCFW instalado. Configure Unlaunch: NO BUTTON → hiyaCFW. "
                    "Não atualize o sistema."
                )
            except Exception as e:
                log(f"⚠️ Falha ao promover para o SD — revertendo: {e}")
                e = undo.rollback_error(e, log_callback, mount_path=mount_path)
                return False, str(e)

        except Exception as e:
            log(f"⚠️ Falha no pipeline hiyaCFW: {e}")
            return False, str(e)
