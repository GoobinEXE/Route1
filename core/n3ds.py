"""Preparação do cartão SD do Nintendo 3DS para o desbloqueio.

"Cartão do 3DS" é sempre o SD do console, nunca o microSD do DSPico. O fluxo segue
o 3DS Hacks Guide (https://3ds.hacks.guide/, Nintendo Homebrew, MIT): arquivos do
método, fase do Luma3DS no ntrboot, finalização e cópia dos backups.

Regras do módulo: baixar e validar tudo antes de tocar no cartão; verificar cada
cópia antes do replace; desfazer tudo em falha; nunca escrever dentro de
"Nintendo 3DS"; nunca pôr o número de série do console em log, resposta ou erro
(ele aparece no nome dos backups).
"""

from __future__ import annotations

import hashlib
import os
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from datetime import datetime
from typing import Any, Callable, NamedTuple, Optional

from core import n3ds_methods
from core.cache import (
    FILENAMES,
    PIN_META,
    PINNED_SHA256,
    active_artifacts,
    ensure_cache_dir,
    ensure_cached,
)
from core.disks import is_same_volume, resolve_safe_drive, volume_identity
from core.latest import known_member_tag, ledger
from core.logging_util import emit_log
from core.privacy import redact_console_text, redact_path
from core.progress import OperationCancelled, ProgressTracker, check_cancelled
from core.sdio import (
    RollbackFailure,
    UndoStack,
    copy_verified,
    flush_fd,
    sha256_from_media,
    sync_volume,
    uncache_fd,
)

# SHA-256 dos membros que decidem o que o console executa. Vêm dos zips pinados em
# core/cache_pins.py: ao trocar um pin, atualizar aqui. O Luma3DS avulso segue a release
# mais recente (core.latest); luma_boot.firm é o do pin, que também vem no super-skaterhax.
MEMBER_SHA256 = {
    "boot9strap.firm": "72002296d1b8b1d4e462ea340124d836ba7f8d6bf16617f369ed90983c42bb98",
    "SafeB9SInstaller.firm": "157be2f24ddc99784a3cbde653b66ff3b93917dd67e5d293979507ef5467ba45",
    "SafeB9SInstaller.bin": "5c31f0feee8d5a7ae840b28456498797ada7384e5bc74750deb149f6fb9fd154",
    "luma_boot.firm": "0d563fcb82f066474ba7839b2be314829dde20d473290065210c255f7dda7ed9",
    "skaterhax_arm11code.bin": "5f035b3443e9f03ae7fe9925b87a3ed9239a2f8be7af14510003b78e7fe86a8e",
}

NINTENDO_DIR = "Nintendo 3DS"
BACKUPS_REL = "gm9/backups"
FINALIZE_ROMFS_REL = "finalize.romfs"
FINALIZE_HELPER_REL = "luma/payloads/x_finalize_helper.firm"
FINALIZE_FREE_BYTES = int(1.5 * 1024**3)

_SOUNDHAX_PREFIX = "n3ds_soundhax_"
# O SafeB9SInstaller exige 16 MB livres; o resto cobre backups de rollback.
_FREE_MARGIN_BYTES = 32 * 1024 * 1024
_FAT16_MAX_BYTES = 4 * 1024**3
_MAX_FIRM_BYTES = 16 * 1024 * 1024
_CHUNK = 1024 * 1024
_BAK_SUFFIX = ".bak_n3ds"
# Também reconhece o sufixo de core.n3ds_maintenance (".bak_n3dsm").
_BAK_RE = re.compile(r"((.+?)(?:_\d+)?)\.bak_n3dsm?", re.IGNORECASE)
# Pastas em que o app grava: a busca por restos não percorre o cartão inteiro.
_WRITTEN_DIRS = ("3ds", "_nds", "boot9strap", "cias", "config", "gm9", "luma")
_MAX_LISTED = 20
_INFO_TIMEOUT = 30

_HEX32_RE = re.compile(r"^[0-9A-Fa-f]{32}$")
_LUMA_RE = re.compile(rb"Luma3DS v(\d+(?:\.\d+){1,3}[0-9A-Za-z.+-]{0,32}) configuration")
_SAFEB9S_RE = re.compile(rb"SafeB9SInstaller v\d")
_JUNK_NAMES = {".ds_store", "thumbs.db", "desktop.ini"}

_MSET9_ERROR = (
    "O cartão do 3DS está no meio do processo do MSET9 (há uma pasta de dados "
    "renomeada por ele). Termine ou remova o MSET9 pelo guia oficial antes de usar "
    "este cartão no app. Nada foi alterado."
)

STAGE_LABELS = {
    "empty": "Cartão sem arquivos de desbloqueio",
    "ntrboot_ready": "Pronto para o ntrboot",
    "exploit_ready": "Pronto para o método escolhido",
    "luma_ready": "Luma3DS no cartão",
    "finalize_ready": "Pronto para a finalização",
    "backups_ready": "Backups do console no cartão",
    "done": "Desbloqueio concluído",
    "mset9_in_progress": "MSET9 em andamento",
    "incomplete": "Preparação incompleta",
}


class N3dsError(RuntimeError):
    """Falha com mensagem pronta para o usuário (sem caminho nem número de série)."""


class _Item(NamedTuple):
    src: str
    rel: str
    sha256: str


# --- Cartão -------------------------------------------------------------------


def _linux_mount_entry(mount_path: str) -> tuple[Optional[str], Optional[str]]:
    """(dispositivo, tipo) em /proc/self/mounts; a listagem de discos assume "vfat"
    quando não consegue ler o tipo, então ele é confirmado aqui."""
    found: tuple[Optional[str], Optional[str]] = (None, None)
    target = os.path.realpath(mount_path)
    try:
        with open("/proc/self/mounts", encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.split()
                if len(parts) < 3:
                    continue
                where = re.sub(
                    r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), parts[1]
                )
                if where == target:
                    found = (parts[0], parts[2].lower())
    except OSError:
        return None, None
    return found


def _fat_detail(mount_path: str) -> Optional[str]:
    """Distingue FAT32 de FAT12/16 quando o sistema só informa "msdos"/"vfat"."""
    try:
        if sys.platform == "darwin":
            out = subprocess.check_output(
                ["diskutil", "info", "-plist", mount_path],
                stderr=subprocess.DEVNULL,
                timeout=_INFO_TIMEOUT,
            )
            info = plistlib.loads(out)
            name = str(info.get("FilesystemName") or "")
            if "32" in name:
                return "fat32"
            if "16" in name or "12" in name:
                return "fat16"
        elif sys.platform.startswith("linux"):
            device, fs = _linux_mount_entry(mount_path)
            if fs is None:
                return "unknown"
            if fs == "exfat":
                return "exfat"
            if fs not in ("vfat", "msdos"):
                return "other"
            if device and device.startswith("/dev/") and shutil.which("lsblk"):
                version = subprocess.check_output(
                    ["lsblk", "-dno", "FSVER", device],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=_INFO_TIMEOUT,
                ).upper()
                if "FAT32" in version:
                    return "fat32"
                if "FAT16" in version or "FAT12" in version:
                    return "fat16"
    except (OSError, ValueError, subprocess.SubprocessError, plistlib.InvalidFileException):
        pass  # sem detalhe: quem chama decide pelo tamanho do volume
    return None


def _fs_kind(mount_path: str, drive: dict) -> str:
    """"fat32" | "fat16" | "exfat" | "other" | "unknown"."""
    raw = re.sub(r"[\s_()\-]", "", str(drive.get("fs_type") or "").lower())
    if raw in ("", "desconhecido", "unknown"):
        return "unknown"
    if "exfat" in raw:
        return "exfat"
    if "fat32" in raw:
        return "fat32"
    if "fat16" in raw or "fat12" in raw:
        return "fat16"
    if raw == "fat" and sys.platform == "win32":
        return "fat16"
    if raw in ("msdos", "msdosfat", "vfat", "fat"):
        detail = _fat_detail(mount_path)
        if detail:
            return detail
        # FAT12/16 não passa de 4 GB: acima disso, só pode ser FAT32.
        try:
            if shutil.disk_usage(mount_path).total > _FAT16_MAX_BYTES:
                return "fat32"
        except OSError:
            pass
        return "unknown"
    return "other"


def _card_fs(mount_path: str) -> Optional[str]:
    """Tipo do sistema de arquivos, ou None se o volume não for um cartão seguro."""
    drive = resolve_safe_drive(mount_path)
    return _fs_kind(mount_path, drive) if drive else None


_FS_LABELS = {
    "fat32": "FAT32",
    "fat16": "FAT16",
    "exfat": "exFAT",
    "other": "Outro",
    "unknown": "Desconhecido",
}


def _fs_problem(kind: str) -> Optional[str]:
    if kind == "fat32":
        return None
    if kind == "unknown":
        return (
            "Não foi possível confirmar o sistema de arquivos do cartão do 3DS. O console "
            "só lê FAT32: reconecte o cartão ou formate-o em FAT32 antes de continuar."
        )
    if kind == "other":
        state = "O cartão do 3DS usa um sistema de arquivos que o console não lê."
    else:
        state = f"O cartão do 3DS está em {_FS_LABELS[kind]}."
    return (
        f"{state} O desbloqueio exige FAT32: copie seus arquivos para o computador e "
        "formate o cartão em FAT32."
    )


def _require_card(mount_path: str, *, writing: bool) -> None:
    kind = _card_fs(mount_path)
    if kind is None:
        raise N3dsError(
            "Unidade não reconhecida como volume removível/USB/SD. Atualize a lista e "
            "selecione o cartão do 3DS de novo."
        )
    if writing:
        problem = _fs_problem(kind)
        if problem:
            raise N3dsError(problem)
    if _scan_ids(mount_path)["mset9"]:
        raise N3dsError(_MSET9_ERROR)


def _require_same_card(mount_path: str, card: Optional[tuple]) -> None:
    """Recusa a gravação se o cartão não for mais o de ``card`` (volume_identity).

    Chamar logo antes de gravar, seguido das pré-condições do fluxo: o download pode
    levar minutos, e outro cartão pode aparecer no mesmo ponto de montagem.
    """
    if card is None or not is_same_volume(mount_path, card):
        raise N3dsError(
            "O cartão do 3DS foi trocado ou reconectado enquanto o app preparava os "
            "arquivos. Nada foi gravado. Atualize a lista, selecione o cartão certo e "
            "tente de novo."
        )


def _entry(parent: str, name: str) -> Optional[str]:
    """Nome real de ``name`` em ``parent`` sem diferenciar maiúsculas (regra do FAT)."""
    try:
        names = os.listdir(parent)
    except (FileNotFoundError, NotADirectoryError):
        return None
    if name in names:
        return name
    wanted = name.lower()
    return next((n for n in names if n.lower() == wanted), None)


def _resolve(mount_path: str, rel: str) -> str:
    """Caminho de ``rel`` no cartão, reaproveitando a grafia que já existir."""
    current = mount_path
    for part in rel.split("/"):
        current = os.path.join(current, _entry(current, part) or part)
    return current


def _scan_ids(mount_path: str) -> dict[str, Any]:
    """Lê os nomes em "Nintendo 3DS" (só leitura): pastas do console e MSET9."""
    out: dict[str, Any] = {"exists": False, "id0": 0, "max_id1": 0, "mset9": False}
    root = _resolve(mount_path, NINTENDO_DIR)
    if not os.path.isdir(root):
        return out
    out["exists"] = True
    try:
        id0s = [n for n in os.listdir(root) if _HEX32_RE.match(n)]
        for id0 in id0s:
            folder = os.path.join(root, id0)
            if not os.path.isdir(folder):
                continue
            out["id0"] += 1
            id1 = 0
            for name in os.listdir(folder):
                low = name.lower()
                if low.endswith("_user-id1") or "sdmc" in low:
                    out["mset9"] = True
                elif _HEX32_RE.match(name) and os.path.isdir(os.path.join(folder, name)):
                    id1 += 1
            out["max_id1"] = max(out["max_id1"], id1)
    except OSError as e:
        raise N3dsError(
            "Não foi possível ler a pasta \"Nintendo 3DS\" do cartão. Verifique o cartão "
            "antes de continuar."
        ) from e
    return out


# --- Validação de binários ----------------------------------------------------


def _sha256(path: str, cancel_check: Optional[Callable[[], None]] = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK), b""):
            if cancel_check is not None:
                cancel_check()
            h.update(chunk)
    return h.hexdigest()


def _firm_ok(data: bytes) -> bool:
    """Confere o magic FIRM e o SHA-256 de cada seção declarada no cabeçalho."""
    if len(data) < 0x200 or data[:4] != b"FIRM":
        return False
    sections = 0
    for i in range(4):
        base = 0x40 + i * 0x30
        offset, _addr, size, _method = struct.unpack_from("<IIII", data, base)
        if not size:
            continue
        if offset < 0x200 or offset + size > len(data):
            return False
        digest = hashlib.sha256(data[offset : offset + size]).digest()
        if digest != data[base + 0x10 : base + 0x30]:
            return False
        sections += 1
    return sections > 0


def _read_firm(path: str) -> Optional[bytes]:
    """Bytes do FIRM, ou None se ele for inválido. OSError sobe para o chamador."""
    if not 0x200 <= os.path.getsize(path) <= _MAX_FIRM_BYTES:
        return None
    with open(path, "rb") as f:
        data = f.read(_MAX_FIRM_BYTES + 1)
    return data if _firm_ok(data) else None


def classify_firm(path: str) -> tuple[str, Optional[str]]:
    """("luma"|"safeb9s"|"other"|"corrupt", versão do Luma3DS ou None)."""
    data = _read_firm(path)
    if data is None:
        return "corrupt", None
    m = _LUMA_RE.search(data)
    if m:
        return "luma", m.group(1).decode("ascii")
    if _SAFEB9S_RE.search(data):
        return "safeb9s", None
    return "other", None


def _read_sha_file(path: str) -> Optional[str]:
    """Digest de um .sha: 32 bytes crus (GodMode9, boot9strap) ou 64 dígitos hex."""
    with open(path, "rb") as f:
        raw = f.read(256)
    if len(raw) == 32:
        return raw.hex()
    m = re.match(rb"^\s*([0-9a-fA-F]{64})\b", raw)
    return m.group(1).decode("ascii").lower() if m else None


def _boot9strap_state(mount_path: str) -> Optional[str]:
    """"ok" | "incomplete" | "mismatch" | None para /boot9strap."""
    firm = _resolve(mount_path, "boot9strap/boot9strap.firm")
    sha = _resolve(mount_path, "boot9strap/boot9strap.firm.sha")
    present = (os.path.isfile(firm), os.path.isfile(sha))
    if not any(present):
        return None
    if not all(present):
        return "incomplete"
    data = _read_firm(firm)
    if data is None:
        return "mismatch"
    digest = hashlib.sha256(data).hexdigest()
    if digest != _read_sha_file(sha) or digest != MEMBER_SHA256["boot9strap.firm"]:
        return "mismatch"
    return "ok"


# --- Staging ------------------------------------------------------------------


def _extract(key: str, tmp: str, log_callback=None) -> str:
    from core.twilight import _extract_zip_safe

    archive = ensure_cached(key, log_callback)
    dest = os.path.join(tmp, key)
    os.makedirs(dest)
    _extract_zip_safe(archive, dest)
    return dest


def _check_member(path: str, member: str) -> str:
    """Exige que o arquivo exista e tenha o SHA-256 conhecido do membro."""
    if not os.path.isfile(path):
        raise N3dsError(f"Pacote oficial incompleto: falta {os.path.basename(path)}.")
    digest = _sha256(path)
    if digest != MEMBER_SHA256[member]:
        raise N3dsError(
            f"{os.path.basename(path)} não confere com a versão validada pelo app."
        )
    return digest


def _check_luma(path: str) -> None:
    """Assinatura e hashes de seção do FIRM; o .zip já foi conferido pelo cache."""
    if not os.path.isfile(path):
        raise N3dsError("Pacote oficial incompleto: falta o boot.firm do Luma3DS.")
    kind, _version = classify_firm(path)
    if kind != "luma":
        raise N3dsError("O boot.firm do pacote não é um Luma3DS válido.")


def _check_boot9strap(folder: str) -> None:
    firm = os.path.join(folder, "boot9strap.firm")
    sha = os.path.join(folder, "boot9strap.firm.sha")
    digest = _check_member(firm, "boot9strap.firm")
    if _read_firm(firm) is None:
        raise N3dsError("O boot9strap.firm do pacote está corrompido.")
    if not os.path.isfile(sha) or _read_sha_file(sha) != digest:
        raise N3dsError("O boot9strap.firm não confere com o arquivo .sha do pacote.")


def _tree_items(root: str) -> list[_Item]:
    items = []
    for folder, _dirs, files in os.walk(root):
        for name in sorted(files):
            if name.startswith("._") or name.lower() in _JUNK_NAMES:
                continue
            src = os.path.join(folder, name)
            rel = os.path.relpath(src, root).replace(os.sep, "/")
            items.append(_Item(src, rel, _sha256(src)))
    return items


def _luma_items(tmp: str, log_callback=None) -> list[_Item]:
    root = _extract("n3ds_luma", tmp, log_callback)
    _check_luma(os.path.join(root, "boot.firm"))
    if not os.path.isfile(os.path.join(root, "boot.3dsx")):
        raise N3dsError("Pacote oficial incompleto: falta o boot.3dsx do Luma3DS.")
    return _tree_items(root)


def _boot9strap_items(tmp: str, log_callback=None) -> list[_Item]:
    root = _extract("n3ds_boot9strap", tmp, log_callback)
    _check_boot9strap(root)
    return [
        _Item(src, f"boot9strap/{name}", _sha256(src))
        for name in ("boot9strap.firm", "boot9strap.firm.sha")
        for src in (os.path.join(root, name),)
    ]


def _safeb9s_item(tmp: str, member: str, rel: str, log_callback=None) -> _Item:
    root = _extract("n3ds_safeb9s", tmp, log_callback)
    src = os.path.join(root, member)
    digest = _check_member(src, member)
    if member.endswith(".firm") and classify_firm(src)[0] != "safeb9s":
        raise N3dsError("O SafeB9SInstaller.firm do pacote está corrompido.")
    return _Item(src, rel, digest)


def _cached_items(rels: dict[str, str], log_callback=None) -> list[_Item]:
    """{chave: destino} em itens. Chaves do mesmo grupo vêm da mesma release."""
    arts = active_artifacts(tuple(rels), log_callback)
    return [_Item(arts[key]["path"], rel, arts[key]["sha256"]) for key, rel in rels.items()]


def _known_releases(key: str) -> dict[str, str]:
    """{sha256: tag} do que o app já pode ter gravado: o pin e as versões validadas."""
    known = {entry["sha256"]: tag for tag, entry in ledger(key).items()}
    known[PINNED_SHA256[key].lower()] = PIN_META[key]["tag"]
    return known


def _skaterhax_items(key: str, tmp: str, log_callback=None) -> list[_Item]:
    root = _extract(key, tmp, log_callback)
    _check_luma(os.path.join(root, "boot.firm"))
    _check_member(os.path.join(root, "boot.firm"), "luma_boot.firm")
    _check_boot9strap(os.path.join(root, "boot9strap"))
    _check_member(os.path.join(root, "SafeB9SInstaller.bin"), "SafeB9SInstaller.bin")
    _check_member(os.path.join(root, "arm11code.bin"), "skaterhax_arm11code.bin")
    for rel in (
        "browserhax_hblauncher_ropbin_payload.bin",
        "boot.3dsx",
        "3ds/nimdsphax/nimdsphax.3dsx",
    ):
        if not os.path.isfile(os.path.join(root, *rel.split("/"))):
            raise N3dsError(f"Pacote oficial incompleto: falta {rel}.")
    return _tree_items(root)


def _stage_method(
    method: str, version: Optional[dict], model: str, tmp: str, log_callback=None
) -> list[_Item]:
    """Baixa, valida e devolve tudo o que o método grava no cartão."""
    if method == "ntrboot":
        return [
            *_boot9strap_items(tmp, log_callback),
            _safeb9s_item(tmp, "SafeB9SInstaller.firm", "boot.firm", log_callback),
        ]
    assert version is not None  # garantido por _check_request
    if method == "skaterhax":
        key = n3ds_methods.skaterhax_asset(version, model)
        return _skaterhax_items(key or "", tmp, log_callback)
    items = [
        *_luma_items(tmp, log_callback),
        *_boot9strap_items(tmp, log_callback),
        _safeb9s_item(tmp, "SafeB9SInstaller.bin", "SafeB9SInstaller.bin", log_callback),
    ]
    if method == "soundhax":
        key = n3ds_methods.soundhax_asset(version, model) or ""
        items += _cached_items(
            {"n3ds_otherapp": "otherapp.bin", key: FILENAMES[key]}, log_callback
        )
    elif method == "ssloth":
        items += _cached_items({"n3ds_otherapp": "arm11code.bin"}, log_callback)
    return items


# --- Aplicação no cartão ------------------------------------------------------


def _free_bytes(path: str) -> int:
    return int(shutil.disk_usage(path).free)


def _unique_path(folder: str, stem: str, ext: str) -> str:
    n = 1
    while True:
        name = f"{stem}{ext}" if n == 1 else f"{stem}_{n}{ext}"
        if _entry(folder, name) is None:
            return os.path.join(folder, name)
        n += 1


def _copy_plain(
    src: str, dst: str, cancel_check: Optional[Callable[[], None]] = None
) -> None:
    """Cópia .partial → replace, conferida por releitura, sem registrar o nome."""
    partial = dst + ".partial"
    h = hashlib.sha256()
    try:
        with open(src, "rb") as fin, open(partial, "wb") as fout:
            uncache_fd(fout.fileno())
            for chunk in iter(lambda: fin.read(_CHUNK), b""):
                if cancel_check is not None:
                    cancel_check()
                h.update(chunk)
                fout.write(chunk)
            fout.flush()
            flush_fd(fout.fileno())
        if sha256_from_media(partial, cancel_check) != h.hexdigest():
            raise N3dsError("A cópia de segurança não conferiu na releitura.")
        os.replace(partial, dst)
    finally:
        _remove_quiet(partial)


def _backup_original(dst: str, suffix: str, undo: UndoStack) -> str:
    """Copia ``dst`` para um backup ao lado e só então registra a restauração.

    Registrar a remoção do backup antes da cópia apagaria a única cópia do original
    se a restauração falhasse.
    """
    bak = _unique_path(os.path.dirname(dst), os.path.basename(dst), suffix)
    _copy_plain(dst, bak, check_cancelled)
    undo.push_restore_file(bak, dst)
    return bak


def _log_stale_partial(mount_path: str, dst: str, log_callback=None) -> None:
    """Avisa que a gravação vai substituir o resto de uma cópia interrompida."""
    partial = dst + ".partial"
    if os.path.lexists(partial):
        emit_log(
            log_callback,
            f"ℹ️ Resto de uma cópia interrompida substituído: {_rel(mount_path, partial)}",
        )


def _rel(mount_path: str, path: str) -> str:
    return os.path.relpath(path, mount_path).replace(os.sep, "/")


def _names(items: list[str], limit: int = 5) -> str:
    more = f" e mais {len(items) - limit}" if len(items) > limit else ""
    return ", ".join(items[:limit]) + more


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _rollback_text(mount_path: str, failures: list[RollbackFailure]) -> str:
    kept = [
        f"{_rel(mount_path, f.target)} (o original está em {_rel(mount_path, f.backup)})"
        for f in failures
        if f.backup
    ]
    left = [_rel(mount_path, f.target) for f in failures if f.target and not f.backup]
    text = "A restauração do cartão ficou incompleta."
    if kept:
        text += (
            f" Arquivos que não voltaram ao lugar: {_names(kept)}. Não apague o backup: "
            "no computador, renomeie-o para o nome original."
        )
    if left:
        text += f" Não foi possível remover: {_names(left)}."
    return text


def _rollback(
    mount_path: str,
    undo: UndoStack,
    baks: list[str],
    error: BaseException,
    tracker: ProgressTracker,
    log_callback=None,
) -> None:
    """Desfaz a gravação. Se algo não voltou, levanta ``error`` com o que ficou no cartão."""
    emit_log(log_callback, "⚠️ Falha ao gravar: desfazendo as mudanças no cartão do 3DS…")
    failures = undo.rollback(log_callback, mount_path=mount_path)
    if failures:
        text = _rollback_text(mount_path, failures)
    elif not os.path.isdir(mount_path):
        # Sem o cartão, as ações de rollback não encontram nada e não acusam falha.
        text = "O cartão foi desconectado antes de o app desfazer a gravação."
        if baks:
            names = _names([_rel(mount_path, bak) for bak in baks])
            text += f" Os arquivos originais estão nele com estes nomes: {names}."
    else:
        tracker.finish("Operação desfeita")
        return
    tracker.finish("Restauração incompleta")
    emit_log(log_callback, f"⚠️ {text}")
    if isinstance(error, OperationCancelled):
        raise OperationCancelled(f"{error} {text}") from error
    if isinstance(error, Exception):
        raise N3dsError(f"{_user_error(error)} {text}") from error


def _remove_quiet(path: str) -> None:
    try:
        if os.path.lexists(path):
            os.remove(path)
    except OSError:
        pass  # best-effort: sobra um temporário, nunca um arquivo do usuário


def _preserve_boot_firm(
    mount_path: str, undo: UndoStack, log_callback=None
) -> Optional[str]:
    """Guarda uma cópia do boot.firm atual se o app não souber recriá-lo."""
    boot = _resolve(mount_path, "boot.firm")
    if not os.path.isfile(boot):
        return None
    digest = _sha256(boot)
    if digest in (MEMBER_SHA256["luma_boot.firm"], MEMBER_SHA256["SafeB9SInstaller.firm"]):
        return None
    if known_member_tag("n3ds_luma", "boot.firm", digest):
        return None  # Luma3DS que o próprio app gravou
    for name in os.listdir(mount_path):
        if re.fullmatch(r"boot_anterior(_\d+)?\.firm", name, re.IGNORECASE):
            if _sha256(os.path.join(mount_path, name)) == digest:
                return name
    dst = _unique_path(mount_path, "boot_anterior", ".firm")
    _log_stale_partial(mount_path, dst, log_callback)
    undo.push_remove(dst)
    _copy_plain(boot, dst)
    return os.path.basename(dst)


def _stale_files(mount_path: str, plan: list[_Item]) -> list[str]:
    """Arquivos de uma preparação anterior, reconhecidos pelo SHA-256 exato.

    Dois .m4a do Soundhax aparecem com o mesmo título no console, e uma finalização
    antiga faria um cartão recém-preparado parecer pronto para ela.
    Arquivo com nome igual e conteúdo desconhecido fica onde está.
    """
    pinned = {k: v.lower() for k, v in PINNED_SHA256.items() if k.startswith("n3ds_")}
    known = {
        "safeb9sinstaller.bin": {MEMBER_SHA256["SafeB9SInstaller.bin"]},
        "otherapp.bin": {pinned.get("n3ds_otherapp", "")},
        "arm11code.bin": {
            pinned.get("n3ds_otherapp", ""),
            MEMBER_SHA256["skaterhax_arm11code.bin"],
        },
    }
    for key, digest in pinned.items():
        if key.startswith(_SOUNDHAX_PREFIX):
            known[FILENAMES[key].lower()] = {digest}
    keep = {item.rel.lower() for item in plan}
    stale = []
    known[FINALIZE_ROMFS_REL] = set(_known_releases("n3ds_finalize_romfs"))
    known[FINALIZE_HELPER_REL] = set(_known_releases("n3ds_finalize_helper"))
    for rel, digests in known.items():
        path = _resolve(mount_path, rel)
        if rel not in keep and os.path.isfile(path) and _sha256(path) in digests:
            stale.append(path)
    return stale


def _check_targets(mount_path: str, plan: list[_Item]) -> None:
    """Recusa conflitos de pasta/arquivo e falta de espaço antes de escrever."""
    for item in plan:
        parts = item.rel.split("/")
        if parts[0].lower() == NINTENDO_DIR.lower() or ".." in parts:
            raise N3dsError("Destino recusado no cartão do 3DS.")
        for depth in range(1, len(parts)):
            folder = _resolve(mount_path, "/".join(parts[:depth]))
            if os.path.exists(folder) and not os.path.isdir(folder):
                raise N3dsError(
                    f"No cartão do 3DS, \"{'/'.join(parts[:depth])}\" é um arquivo, mas o "
                    "método precisa de uma pasta com esse nome. Renomeie-o e tente de novo."
                )
        if os.path.isdir(_resolve(mount_path, item.rel)):
            raise N3dsError(
                f"No cartão do 3DS, \"{item.rel}\" é uma pasta, mas o método precisa de um "
                "arquivo com esse nome. Renomeie-a e tente de novo."
            )
    # Pior caso: arquivos novos, mais o backup de rollback dos atuais.
    need = 2 * sum(os.path.getsize(i.src) for i in plan) + _FREE_MARGIN_BYTES
    if _free_bytes(mount_path) < need:
        raise N3dsError(
            "Espaço livre insuficiente no cartão do 3DS: são necessários cerca de "
            f"{need // (1024 * 1024) + 1} MB."
        )


def _make_parents(mount_path: str, dst: str, undo: UndoStack) -> None:
    missing = []
    folder = os.path.dirname(dst)
    while folder != mount_path and not os.path.isdir(folder):
        missing.append(folder)
        folder = os.path.dirname(folder)
    if missing:
        undo.push_remove(missing[-1])
        os.makedirs(os.path.dirname(dst), exist_ok=True)


def _set_aside_firm_baks(mount_path: str, undo: UndoStack) -> None:
    """Renomeia backups de FIRM de uma instalação antiga (dados do console).

    A presença de firm0_enc.bak indica que o instalador já rodou; sem isto, uma
    preparação nova pareceria concluída e o console sobrescreveria os antigos.
    """
    folder = _resolve(mount_path, "boot9strap")
    for stem in ("firm0_enc", "firm1_enc", "sector0x96_enc"):
        src = _resolve(mount_path, f"boot9strap/{stem}.bak")
        if os.path.isfile(src):
            dst = _unique_path(folder, f"{stem}_anterior", ".bak")
            os.replace(src, dst)
            undo.push_restore_file(dst, src)


def _drop_apple_double(mount_path: str, plan: list[Any], kept: Optional[str]) -> None:
    """Remove os "._nome" que o macOS cria ao lado do que esta operação gravou.

    O aplicativo de som do console poderia listar o "._soundhax….m4a". Best-effort:
    a gravação já terminou, e um erro aqui não pode virar falha.
    """
    rels = {
        "/".join(i.rel.split("/")[:n])
        for i in plan
        for n in range(1, i.rel.count("/") + 2)
    }
    if kept:
        rels.add(kept)
    for rel in rels:
        try:
            path = _resolve(mount_path, rel)
            side = os.path.join(os.path.dirname(path), "._" + os.path.basename(path))
            with open(side, "rb") as f:
                is_apple_double = f.read(4) == b"\x00\x05\x16\x07"
        except OSError:
            continue
        if is_apple_double:
            _remove_quiet(side)


def _apply(
    mount_path: str,
    plan: list[_Item],
    op: str,
    log_callback=None,
    *,
    new_method: bool = False,
    drop_stale: bool = False,
) -> Optional[str]:
    """Grava ``plan`` no cartão com rollback. Devolve o nome do boot.firm guardado."""
    mount_path = mount_path.rstrip("/\\") or mount_path
    if sys.platform == "win32" and mount_path.endswith(":"):
        mount_path += "\\"
    _check_targets(mount_path, plan)
    # boot.firm por último: até lá o console continua com o que tinha.
    plan = sorted(plan, key=lambda i: i.rel.lower() == "boot.firm")
    undo = UndoStack()
    baks: list[str] = []
    kept: Optional[str] = None
    tracker = ProgressTracker(
        op,
        label="Gravando no cartão do 3DS…",
        total_items=len(plan),
        total_bytes=sum(os.path.getsize(i.src) for i in plan),
    )
    tracker.tick(force=True)
    try:
        if any(i.rel.lower() == "boot.firm" for i in plan):
            kept = _preserve_boot_firm(mount_path, undo, log_callback)
        if new_method:
            _set_aside_firm_baks(mount_path, undo)
        if drop_stale:
            for path in _stale_files(mount_path, plan):
                bak = _unique_path(os.path.dirname(path), os.path.basename(path), _BAK_SUFFIX)
                os.replace(path, bak)
                undo.push_restore_file(bak, path)
                baks.append(bak)
                emit_log(
                    log_callback,
                    f"ℹ️ Removido do cartão: {os.path.basename(path)} "
                    "(de uma preparação anterior).",
                )
        for item in plan:
            check_cancelled()
            size = os.path.getsize(item.src)
            dst = _resolve(mount_path, item.rel)
            if os.path.isfile(dst):
                if (
                    os.path.getsize(dst) == size
                    and _sha256(dst, check_cancelled) == item.sha256
                ):
                    tracker.advance_item(bytes_delta=size, skipped=True)
                    continue
                baks.append(_backup_original(dst, _BAK_SUFFIX, undo))
            else:
                _make_parents(mount_path, dst, undo)
                undo.push_remove(dst)
                _log_stale_partial(mount_path, dst, log_callback)
            copy_verified(
                item.src, dst, item.sha256, log_callback, cancel_check=check_cancelled
            )
            tracker.advance_item(bytes_delta=size, label=item.rel, written=True)
        sync_volume(mount_path)
    except BaseException as e:
        _rollback(mount_path, undo, baks, e, tracker, log_callback)
        raise
    for bak in baks:
        _remove_quiet(bak)
    _drop_apple_double(mount_path, plan, kept)
    sync_volume(mount_path)
    tracker.finish("Concluído")
    return kept


def _kept_text(kept: Optional[str]) -> str:
    if not kept:
        return ""
    return f" O boot.firm que estava no cartão foi guardado como {kept}, na raiz."


def _user_error(e: BaseException) -> str:
    """Mensagem de falha sem caminhos: OSError traz o nome do arquivo no texto."""
    if isinstance(e, N3dsError):
        return str(e)
    if isinstance(e, OSError):
        reason = e.strerror or "erro de leitura ou gravação"
        return f"Falha de leitura ou gravação ({reason}). Verifique o cartão e tente de novo."
    return redact_console_text(e)


# --- Operações ----------------------------------------------------------------


def _check_request(
    method: str, model: str, version_text: str
) -> tuple[Optional[dict], str]:
    """Valida método, modelo e versão. Devolve (versão, modelo)."""
    info = n3ds_methods.METHODS.get(method) if isinstance(method, str) else None
    if info is None:
        raise N3dsError("Método de desbloqueio desconhecido.")
    if not info["automated"]:
        raise N3dsError(
            f"O app não prepara o {info['title']}. Siga o guia oficial: {info['guide_url']}"
        )
    if method == "ntrboot":
        return None, ""
    if model not in n3ds_methods.MODELS:
        raise N3dsError("Informe o modelo do console (Old ou New) para este método.")
    version = n3ds_methods.parse_version(version_text)
    if version is None:
        raise N3dsError(
            "Informe a versão do sistema como aparece em Configurações do Console, por "
            "exemplo: Ver. 11.13.0-45U."
        )
    if version["custom_prefix"]:
        raise N3dsError(
            "A versão informada é de um console que já tem CFW. Ele não precisa deste "
            "método."
        )
    problem = n3ds_methods.version_problem(version, model)
    if problem:
        raise N3dsError(problem)
    if not n3ds_methods.method_fits(method, version, model):
        raise N3dsError(
            f"O {info['title']} não funciona neste modelo com a versão "
            f"{version['label']}. Use o método recomendado pelo app."
        )
    return version, model


_PREPARED = {
    "ntrboot": (
        "Cartão do 3DS pronto para o ntrboot. Instale o boot9strap no console e volte ao "
        "app para a fase do Luma3DS: até lá, o console só abre no SafeB9SInstaller."
    ),
    "other": "Cartão do 3DS pronto para o {title}. Siga os passos no console.",
}


def _prepare_blocked(mount_path: str, replace_existing: bool) -> Optional[dict[str, Any]]:
    """Pré-condições do preparo. Devolve o pedido de confirmação, se ele faltar."""
    _require_card(mount_path, writing=True)
    existing = [
        label
        for label, rel in (("a pasta luma", "luma"), ("um boot.firm", "boot.firm"))
        if os.path.exists(_resolve(mount_path, rel))
    ]
    if not existing or replace_existing is True:
        return None
    return {
        "success": False,
        "needs_confirm": True,
        "message": None,
        "error": (
            f"O cartão do 3DS já tem {' e '.join(existing)}: o console pode já "
            "estar desbloqueado. Continuar troca o boot.firm e os arquivos do "
            "método; suas pastas de dados não são alteradas."
        ),
    }


def prepare_method(
    mount_path: str,
    method: str,
    model: str = "",
    version_text: str = "",
    replace_existing: bool = False,
    log_callback=None,
) -> dict[str, Any]:
    """Grava no cartão do 3DS os arquivos do método escolhido."""
    try:
        version, model = _check_request(method, model, version_text)
        card = volume_identity(mount_path)
        blocked = _prepare_blocked(mount_path, replace_existing)
        if blocked:
            return blocked
        title = n3ds_methods.METHODS[method]["title"]
        emit_log(log_callback, f"Preparando o cartão do 3DS: {title}")
        with tempfile.TemporaryDirectory(dir=ensure_cache_dir(), prefix="n3ds_") as tmp:
            plan = _stage_method(method, version, model, tmp, log_callback)
            check_cancelled()
            _require_same_card(mount_path, card)
            blocked = _prepare_blocked(mount_path, replace_existing)
            if blocked:
                return blocked
            kept = _apply(
                mount_path,
                plan,
                "prepare_n3ds_sd",
                log_callback,
                new_method=True,
                drop_stale=True,
            )
        text = _PREPARED.get(method, _PREPARED["other"]).format(title=title)
        message = text + _kept_text(kept)
        emit_log(log_callback, f"✅ {message}")
        return {"success": True, "message": message, "error": None}
    except OperationCancelled:
        raise
    except Exception as e:
        return {"success": False, "message": None, "error": _user_error(e)}


def _require_luma_phase(mount_path: str) -> None:
    _require_card(mount_path, writing=True)
    boot = _resolve(mount_path, "boot.firm")
    if not os.path.isfile(boot) or classify_firm(boot)[0] != "safeb9s":
        raise N3dsError(
            "O boot.firm deste cartão não é o SafeB9SInstaller. A fase do Luma3DS só "
            "vale depois do preparo para o ntrboot."
        )


def install_luma_phase(mount_path: str, log_callback=None) -> tuple[bool, str]:
    """Fase 2 do ntrboot: troca o SafeB9SInstaller pelo Luma3DS completo."""
    try:
        card = volume_identity(mount_path)
        _require_luma_phase(mount_path)
        with tempfile.TemporaryDirectory(dir=ensure_cache_dir(), prefix="n3ds_") as tmp:
            plan = _luma_items(tmp, log_callback)
            check_cancelled()
            _require_same_card(mount_path, card)
            _require_luma_phase(mount_path)
            ran = _installer_ran(mount_path)
            kept = _apply(
                mount_path, plan, "install_n3ds_luma", log_callback, drop_stale=True
            )
        message = (
            "Luma3DS copiado para o cartão do 3DS. Ligue o console, deixe as opções do "
            "Luma3DS como estão e aperte START." + _kept_text(kept)
        )
        if not ran:
            message += (
                " Não há no cartão sinal de que o SafeB9SInstaller concluiu a instalação: "
                "se o console não abrir o Luma3DS, prepare o ntrboot de novo."
            )
        emit_log(log_callback, f"✅ {message}")
        return True, message
    except OperationCancelled:
        raise
    except Exception as e:
        return False, _user_error(e)


def _other_x_payloads(mount_path: str) -> bool:
    try:
        names = os.listdir(_resolve(mount_path, "luma/payloads"))
    except OSError:
        return False  # só decide um aviso: a finalização já foi gravada
    return any(
        n.lower().startswith("x_")
        and n.lower().endswith(".firm")
        and not n.lower().endswith("_finalize_helper.firm")
        for n in names
    )


def _require_finalize(mount_path: str) -> None:
    _require_card(mount_path, writing=True)
    if not os.path.isdir(_resolve(mount_path, "luma")):
        raise N3dsError(
            "O cartão do 3DS não tem a pasta luma. Ligue o console com este cartão "
            "até o Luma3DS abrir e tente de novo."
        )
    boot = _resolve(mount_path, "boot.firm")
    kind = classify_firm(boot)[0] if os.path.isfile(boot) else None
    if kind in ("safeb9s", "corrupt"):
        raise N3dsError(
            "O boot.firm deste cartão ainda não é o Luma3DS. Conclua essa etapa antes "
            "da finalização."
        )
    if _free_bytes(mount_path) < FINALIZE_FREE_BYTES:
        raise N3dsError(
            "A finalização precisa de 1,5 GB livres no cartão do 3DS para o backup da "
            "memória interna. Libere espaço e tente de novo."
        )


def prepare_finalize(
    mount_path: str, luma_confirmed: bool = False, log_callback=None
) -> dict[str, Any]:
    """Copia finalize.romfs e x_finalize_helper.firm (sempre do mesmo release).

    A finalização manda atualizar o sistema, o que fecha as brechas de um console sem
    CFW. A pasta /luma pode ser de outro console: só o teste do SELECT, informado em
    ``luma_confirmed``, vale como prova.
    """
    if luma_confirmed is not True:
        return {
            "success": False,
            "needs_confirm": True,
            "message": None,
            "error": (
                "Antes da finalização, ligue o console segurando SELECT e confirme que o "
                "menu do Luma3DS abriu. Se não abriu, o console não está desbloqueado: "
                "não atualize o sistema."
            ),
        }
    try:
        card = volume_identity(mount_path)
        _require_finalize(mount_path)
        plan = [
            *_cached_items(
                {
                    "n3ds_finalize_romfs": FINALIZE_ROMFS_REL,
                    "n3ds_finalize_helper": FINALIZE_HELPER_REL,
                },
                log_callback,
            ),
        ]
        if _read_firm(plan[1].src) is None:
            raise N3dsError("O x_finalize_helper.firm baixado está corrompido.")
        check_cancelled()
        _require_same_card(mount_path, card)
        _require_finalize(mount_path)
        _apply(mount_path, plan, "prepare_n3ds_finalize", log_callback)
        message = (
            "Arquivos da finalização copiados para o cartão do 3DS. Siga a página de "
            "finalização do guia no console e depois volte para copiar os backups."
        )
        if _other_x_payloads(mount_path):
            message += (
                " Há outro arquivo com nome iniciado em x_ em /luma/payloads: ele pode "
                "abrir no lugar da finalização quando você ligar o console segurando X."
            )
        emit_log(log_callback, f"✅ {message}")
        return {"success": True, "message": message, "error": None}
    except OperationCancelled:
        raise
    except Exception as e:
        return {"success": False, "message": None, "error": _user_error(e)}


# --- Backups ------------------------------------------------------------------


def _backup_files(mount_path: str) -> list[tuple[str, str, int]]:
    """(caminho, relativo, tamanho) de tudo em /gm9/backups, sem lixo do sistema."""

    def fail(error: OSError) -> None:
        raise error

    root = _resolve(mount_path, BACKUPS_REL)
    out: list[tuple[str, str, int]] = []
    if not os.path.isdir(root):
        return out
    for folder, dirs, files in os.walk(root, onerror=fail):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(folder, name)
            low = name.lower()
            if (
                low.startswith("._")
                or low in _JUNK_NAMES
                or low.endswith(".partial")
                or os.path.islink(path)
            ):
                continue
            out.append((path, os.path.relpath(path, root), os.path.getsize(path)))
    return out


# Nome de cada tipo, no singular e no plural: o nome do arquivo traz o número de série.
_BACKUP_KINDS = {
    "sysnand": ("backup da memória interna (SysNAND)", "backups da memória interna (SysNAND)"),
    "essential": ("backup dos arquivos essenciais", "backups dos arquivos essenciais"),
    "other": ("outro arquivo de backup", "outros arquivos de backup"),
}


def _backup_kind(name: str) -> str:
    low = name.lower()
    return next((k for k in ("sysnand", "essential") if k in low), "other")


def _by_kind(kinds: list[str]) -> dict[str, int]:
    return {kind: kinds.count(kind) for kind in _BACKUP_KINDS}


def _kinds_text(kinds: list[str]) -> str:
    return ", ".join(
        _count(kinds.count(kind), *text)
        for kind, text in _BACKUP_KINDS.items()
        if kind in kinds
    )


def _is_sysnand(rel: str) -> bool:
    low = rel.lower()
    return "sysnand" in os.path.basename(low) and low.endswith(".bin")


def _backup_summary(entries: list[tuple[str, str, int]]) -> Optional[dict[str, Any]]:
    """Resumo para a UI. O GodMode9 só grava o .sha quando o dump termina."""
    shas = {rel.lower() for _p, rel, _s in entries if rel.lower().endswith(".sha")}
    saved = [(rel.lower(), size) for _p, rel, size in entries if rel.lower() not in shas]
    if not saved:
        return None
    nands = [(rel, size) for rel, size in saved if _is_sysnand(rel)]
    return {
        "count": len(saved),
        "total_bytes": sum(size for _p, _r, size in entries),
        "has_essential": any(
            "essential" in os.path.basename(rel) and rel.endswith(".exefs") and size > 0
            for rel, size in saved
        ),
        "has_sysnand": bool(nands),
        "sysnand_complete": bool(nands)
        and all(size > 0 and rel + ".sha" in shas for rel, size in nands),
    }


def _desktop_dir() -> str:
    home = os.path.expanduser("~")
    for parts in (
        ("Desktop",),
        ("Área de Trabalho",),
        ("Ambiente de Trabalho",),
        ("OneDrive", "Desktop"),
    ):
        candidate = os.path.join(home, *parts)
        if os.path.isdir(candidate):
            return candidate
    return home


def _copy_backup_file(
    src: str, dst: str, expected: Optional[str], tracker: ProgressTracker
) -> bool:
    """Copia conferindo origem (.sha) e gravação (releitura).

    Devolve False se a origem não bater com o .sha; nesse caso nada é promovido.
    copy_verified não serve aqui: ele registra o nome do arquivo no log.
    """
    partial = dst + ".partial"
    h = hashlib.sha256()
    try:
        with open(src, "rb") as fin, open(partial, "wb") as fout:
            uncache_fd(fout.fileno())
            while True:
                check_cancelled()
                chunk = fin.read(_CHUNK)
                if not chunk:
                    break
                h.update(chunk)
                fout.write(chunk)
                tracker.add_bytes(len(chunk))
                tracker.tick()
            fout.flush()
            flush_fd(fout.fileno())
        digest = h.hexdigest()
        if expected is not None and digest != expected:
            return False
        if sha256_from_media(partial, check_cancelled) != digest:
            raise N3dsError(
                "A cópia no computador não conferiu na releitura. Verifique o disco e "
                "tente de novo."
            )
        os.replace(partial, dst)
        return True
    finally:
        _remove_quiet(partial)


def copy_backups(mount_path: str, log_callback=None) -> dict[str, Any]:
    """Copia /gm9/backups para o computador e confere com os .sha.

    Só há sucesso se tudo foi copiado e toda SysNAND presente confere com o seu .sha.
    Cartão sem SysNAND é sucesso com aviso. Um arquivo ilegível não descarta os outros:
    a pasta só é apagada no cancelamento ou se nada foi copiado. Nada é apagado do
    cartão. Os nomes ficam iguais no destino, mas nunca entram em log, resposta ou
    erro: eles contêm o número de série.
    """
    out_dir = ""
    copied: list[str] = []
    failed: list[str] = []
    try:
        _require_card(mount_path, writing=False)
        entries = _backup_files(mount_path)
        shas = {rel.lower(): path for path, rel, _ in entries if rel.lower().endswith(".sha")}
        backups = [e for e in entries if not e[1].lower().endswith(".sha")]
        if not backups:
            raise N3dsError(
                "Nenhum backup em /gm9/backups no cartão do 3DS. Conclua a finalização no "
                "console primeiro."
            )
        total = sum(size for _path, _rel, size in entries)
        desktop = _desktop_dir()
        if _free_bytes(desktop) < total + 64 * 1024 * 1024:
            raise N3dsError(
                "Espaço insuficiente no computador: os backups ocupam cerca de "
                f"{total // (1024 * 1024) + 1} MB."
            )
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = _unique_path(desktop, f"Backup_3DS_{stamp}", "")
        os.makedirs(out_dir, mode=0o700)

        tracker = ProgressTracker(
            "copy_n3ds_backups",
            label="Copiando backups do 3DS…",
            total_items=len(backups),
            total_bytes=sum(size for _path, _rel, size in backups),
        )
        tracker.tick(force=True)
        verified = sha_failed = 0
        nand_total = nand_verified = nand_unverified = 0
        bad: list[str] = []
        reason = ""
        for index, (src, rel, size) in enumerate(backups, 1):
            kind = _backup_kind(os.path.basename(rel))
            emit_log(
                log_callback,
                f"Copiando {index}/{len(backups)}: {_BACKUP_KINDS[kind][0]} "
                f"({size / (1024 * 1024):.1f} MB)…",
            )
            nand_total += _is_sysnand(rel)
            sha_src = shas.get(rel.lower() + ".sha")
            dst = os.path.join(out_dir, rel)
            try:
                # .sha ilegível conta como divergência: "" nunca é um digest.
                expected = (_read_sha_file(sha_src) or "") if sha_src else None
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                intact = size > 0 and _copy_backup_file(src, dst, expected, tracker)
            except (OSError, N3dsError) as e:
                reason = _user_error(e)
                emit_log(log_callback, f"⚠️ {_BACKUP_KINDS[kind][0]}: {reason}")
                failed.append(kind)
                tracker.advance_item(failed=True)
                continue
            if not intact:
                bad.append(kind)
                tracker.advance_item(failed=True)
                continue
            copied.append(kind)
            if sha_src:
                verified += 1
                nand_verified += _is_sysnand(rel)
                try:
                    _copy_plain(sha_src, dst + ".sha")
                except (OSError, N3dsError):
                    sha_failed += 1  # o conteúdo já foi conferido com ele
            else:
                nand_unverified += _is_sysnand(rel)
            tracker.advance_item(written=True)
    except BaseException as e:
        cancelled = isinstance(e, OperationCancelled) or not isinstance(e, Exception)
        # Pasta recém-criada por esta operação; os originais continuam no cartão.
        if out_dir and (cancelled or not copied):
            shutil.rmtree(out_dir, ignore_errors=True)
        if cancelled:
            raise
        error = _user_error(e)
        if copied:
            error += f" Arquivos copiados: {len(copied)}, em {redact_path(out_dir)}."
        error += " Nada foi apagado do cartão."
        emit_log(log_callback, f"⚠️ {error}")
        return {
            "success": False,
            "message": None,
            "error": error,
            "dest": redact_path(out_dir) if copied else "",
            "files": len(copied),
            "verified": 0,
            "sysnand_verified": False,
            "copied_by_type": _by_kind(copied),
            "failed_by_type": _by_kind(failed),
            "warnings": [],
        }

    dest = redact_path(out_dir)
    if not copied:
        shutil.rmtree(out_dir, ignore_errors=True)
        dest = ""
    summary = _backup_summary(entries) or {}
    warnings = []
    if not summary.get("has_sysnand"):
        warnings.append(
            "Não há backup da memória interna (SysNAND) no cartão: só ele recupera o "
            "console de uma falha grave. Se você ainda não o guardou, faça-o no GodMode9."
        )
    if not summary.get("has_essential"):
        warnings.append(
            "Não há backup dos arquivos essenciais (essential.exefs) no cartão."
        )
    problems = []
    if failed:
        problems.append(f"Não foi possível copiar: {_kinds_text(failed)}. {reason}")
    if bad:
        problems.append(
            f"Vazio ou diferente do .sha: {_kinds_text(bad)}. Essa cópia foi descartada. "
            "Tente outro leitor de cartão; se repetir, refaça o backup no GodMode9."
        )
    if nand_unverified:
        problems.append(
            "O backup da memória interna (SysNAND) não tem o arquivo .sha e pode estar "
            "incompleto. Ele foi copiado, mas não foi verificado: refaça-o no GodMode9 "
            "antes de confiar nele."
        )
    if sha_failed:
        problems.append(
            "Não foi possível guardar no computador "
            f"{_count(sha_failed, 'arquivo .sha', 'arquivos .sha')}. O backup "
            "correspondente foi copiado e conferido."
        )
    result = {
        "dest": dest,
        "files": len(copied),
        "verified": verified,
        "sysnand_verified": nand_total > 0 and nand_verified == nand_total,
        "copied_by_type": _by_kind(copied),
        "failed_by_type": _by_kind(failed + bad),
        "warnings": warnings,
    }
    for text in warnings:
        emit_log(log_callback, f"⚠️ {text}")
    if problems:
        tracker.finish("Backup incompleto")
        if copied:
            problems.append(f"Copiado para {dest}: {_kinds_text(copied)}.")
        error = " ".join([*problems, "Nada foi apagado do cartão."])
        emit_log(log_callback, f"⚠️ {error}")
        return {"success": False, "message": None, "error": error, **result}
    tracker.finish("Backups copiados")
    message = (
        f"{_count(len(copied), 'arquivo de backup copiado', 'arquivos de backup copiados')} "
        f"para {dest}. Conferidos com o .sha do console: {verified}. Guarde outra cópia em "
        "lugar seguro. Nada foi apagado do cartão."
    )
    emit_log(log_callback, f"✅ {message}")
    return {"success": True, "message": message, "error": None, **result}


# --- Inspeção -----------------------------------------------------------------


def _leftover_originals(name: str) -> list[str]:
    """Nomes que o original de um resto de gravação do app pode ter; [] se não for resto."""
    stem = name[: -len(".partial")] if name.lower().endswith(".partial") else name
    m = _BAK_RE.fullmatch(stem)
    if m:
        return [m.group(1), m.group(2)]  # com e sem o "_2" de _unique_path
    return [stem] if stem and stem != name else []


def _leftovers(mount_path: str) -> dict[str, Any]:
    """Restos de uma gravação do app interrompida (só leitura), com caminhos relativos.

    ``missing_original`` traz os que não têm mais o arquivo original ao lado: um backup
    desses pode ser a única cópia, e o app nunca o apaga nem o renomeia.
    """
    paths: list[str] = []
    orphans: list[str] = []
    skip = {_resolve(mount_path, rel) for rel in (BACKUPS_REL, "gm9/out")}
    for top in ("", *_WRITTEN_DIRS):
        root = _resolve(mount_path, top) if top else mount_path
        for folder, dirs, files in os.walk(root):
            dirs[:] = sorted(
                d for d in dirs if top and os.path.join(folder, d) not in skip
            )
            present = {n.lower() for n in files}
            for name in sorted(files):
                originals = [] if name.startswith("._") else _leftover_originals(name)
                if not originals:
                    continue
                rel = _rel(mount_path, os.path.join(folder, name))
                paths.append(rel)
                if not any(o.lower() in present for o in originals):
                    orphans.append(rel)
    return {
        "count": len(paths),
        "paths": paths[:_MAX_LISTED],
        "missing_original": orphans[:_MAX_LISTED],
    }


def _leftover_issue(leftovers: dict[str, Any]) -> Optional[tuple[str, str]]:
    """(nível, texto) do aviso sobre os restos, ou None se não houver nenhum."""
    alone = [p for p in leftovers["missing_original"] if not p.lower().endswith(".partial")]
    if alone:
        return "warn", (
            "Uma gravação anterior foi interrompida, e estes backups podem ser a única "
            f"cópia do arquivo original: {_names(alone)}. Copie-os para o computador. Para "
            "recuperar um deles, tire do nome o final que começa em .bak_n3ds."
        )
    if leftovers["count"]:
        return "info", (
            "O cartão tem restos de uma gravação interrompida: "
            f"{_names(leftovers['paths'])}. Repita a operação. Apague-os só depois de "
            "conferir que o console funciona."
        )
    return None


def _installer_ran(mount_path: str) -> bool:
    """O SafeB9SInstaller grava estes backups antes de instalar o boot9strap."""
    return os.path.isfile(_resolve(mount_path, "boot9strap/firm0_enc.bak"))


def _finalize_state(mount_path: str) -> Optional[str]:
    romfs = _resolve(mount_path, FINALIZE_ROMFS_REL)
    helper = _resolve(mount_path, FINALIZE_HELPER_REL)
    present = (os.path.isfile(romfs), os.path.isfile(helper))
    if not any(present):
        return None
    if not all(present):
        return "incomplete"
    # O helper e o romfs só funcionam juntos se forem da mesma release.
    tag = _known_releases("n3ds_finalize_romfs").get(_sha256(romfs))
    same = tag and tag == _known_releases("n3ds_finalize_helper").get(_sha256(helper))
    return "ready" if same else "incomplete"


def _script_interrupted(mount_path: str, installing: bool) -> bool:
    """O script de finalização começou (o helper se apaga) e parou antes do fim.

    Com arquivos do instalador no cartão, só vale o finalize.romfs que o app grava:
    um de outra versão é resto de uso anterior.
    """
    romfs = _resolve(mount_path, FINALIZE_ROMFS_REL)
    if (
        not os.path.isfile(romfs)
        or os.path.isfile(_resolve(mount_path, FINALIZE_HELPER_REL))
        or not os.path.isdir(_resolve(mount_path, "gm9"))
    ):
        return False
    return not installing or _sha256(romfs) in _known_releases("n3ds_finalize_romfs")


def _stage(
    boot: Optional[str],
    b9s: Optional[str],
    finalize: Optional[str],
    has_luma: bool,
    backups: Optional[dict[str, Any]],
    has_sb9_bin: bool,
    installer_ran: bool,
    interrupted: bool,
) -> tuple[str, Optional[str]]:
    """Etapa e próxima ação. /luma nunca conta como prova de console desbloqueado."""
    if boot == "safeb9s":
        if b9s != "ok":
            return "incomplete", "prepare"
        return "ntrboot_ready", "install_luma" if installer_ran else "console_install"
    if boot == "luma":
        if finalize == "ready" or interrupted:
            return "finalize_ready", "console_finalize"
        if has_sb9_bin:
            if b9s == "ok":
                return "exploit_ready", "console_install"
            return "incomplete", "prepare"
        # O script de finalização apaga o boot9strap antes de criar os backups: se ele
        # está no cartão, os backups (e uma finalização de outra versão) são antigos.
        if b9s is None:
            if finalize == "incomplete":
                return "incomplete", "prepare_finalize" if has_luma else "boot_console"
            if backups:
                if backups["has_essential"] and not backups["has_sysnand"]:
                    return "done", None
                return "backups_ready", "copy_backups"
        return "luma_ready", "boot_console"
    if boot is None and not (b9s or finalize or has_luma or has_sb9_bin):
        return "empty", "prepare"
    return "incomplete", "prepare"


def inspect_n3ds(mount_path: str) -> dict[str, Any]:
    """Estado do cartão do 3DS, só leitura (contrato de ``inspect_n3ds_sd``)."""
    if not mount_path or not isinstance(mount_path, str) or not os.path.isdir(mount_path):
        return {"success": False, "error": "Caminho do cartão do 3DS inexistente."}
    try:
        return _inspect(mount_path)
    except Exception as e:
        return {"success": False, "error": _user_error(e)}


def _inspect(mount_path: str) -> dict[str, Any]:
    fs_kind = _card_fs(mount_path)
    if fs_kind is None:
        raise N3dsError(
            "Unidade não reconhecida como volume removível/USB/SD. Atualize a lista e "
            "selecione o cartão do 3DS de novo."
        )
    usage = shutil.disk_usage(mount_path)
    issues: list[dict[str, str]] = []

    def issue(level: str, text: str) -> None:
        issues.append({"level": level, "text": text})

    ids = _scan_ids(mount_path)
    has_luma = os.path.isdir(_resolve(mount_path, "luma"))
    has_sb9_bin = os.path.isfile(_resolve(mount_path, "SafeB9SInstaller.bin"))
    boot_path = _resolve(mount_path, "boot.firm")
    boot, luma_version = (
        classify_firm(boot_path) if os.path.isfile(boot_path) else (None, None)
    )
    b9s = _boot9strap_state(mount_path)
    finalize = _finalize_state(mount_path)
    ran = _installer_ran(mount_path)

    backups = _backup_summary(_backup_files(mount_path))
    interrupted = _script_interrupted(mount_path, bool(b9s or has_sb9_bin))

    stage, action = _stage(
        boot, b9s, finalize, has_luma, backups, has_sb9_bin, ran, interrupted
    )

    fs_problem = _fs_problem(fs_kind)
    if fs_problem:
        issue("error", fs_problem)
        if action in ("prepare", "install_luma", "prepare_finalize"):
            action = None
    if ids["mset9"]:
        stage, action = "mset9_in_progress", "guide"
        issue("error", _MSET9_ERROR)
    leftovers = _leftovers(mount_path)
    leftover_issue = _leftover_issue(leftovers)
    if leftover_issue:
        issue(*leftover_issue)
    if boot == "corrupt":
        issue(
            "error",
            "O boot.firm do cartão está corrompido: o console não vai ligar com ele. "
            "Prepare o cartão de novo.",
        )
    elif boot == "other":
        issue(
            "warn",
            "O boot.firm do cartão não é o Luma3DS nem o SafeB9SInstaller. Se você "
            "preparar o cartão, uma cópia dele fica guardada na raiz.",
        )
    if b9s == "mismatch":
        issue(
            "warn",
            "O boot9strap do cartão está corrompido ou não é a versão 1.4 usada pelo app. "
            "Prepare o cartão de novo antes de instalar no console.",
        )
    elif b9s == "incomplete":
        issue("warn", "A pasta boot9strap está incompleta. Prepare o cartão de novo.")
    if stage == "ntrboot_ready":
        issue(
            "info",
            "O SafeB9SInstaller já rodou com este cartão. Se ele confirmou a instalação, "
            "faça a fase do Luma3DS."
            if ran
            else "O console só abre no SafeB9SInstaller até a fase do Luma3DS. Se você já "
            "instalou o boot9strap no console, faça essa fase agora.",
        )
    if stage == "luma_ready" and has_luma:
        issue(
            "info",
            "A pasta luma pode ter vindo de outro console. Para saber se este está "
            "desbloqueado, ligue-o segurando SELECT: o menu do Luma3DS precisa abrir.",
        )
    if stage == "finalize_ready" and interrupted:
        issue(
            "info",
            "A finalização começou e não terminou. Ligue o console segurando START, abra "
            "Scripts > finalize no GodMode9 e rode o script outra vez.",
        )
    elif finalize == "incomplete":
        issue(
            "warn",
            "Os arquivos da finalização no cartão estão incompletos ou são de outra "
            "versão. Quando chegar a essa etapa, prepare-a de novo pelo app.",
        )
    if action in ("prepare_finalize", "console_finalize") and usage.free < FINALIZE_FREE_BYTES:
        issue("warn", "A finalização precisa de 1,5 GB livres no cartão do 3DS.")
    if stage == "done":
        issue(
            "info",
            "O backup da memória interna (SysNAND) não está no cartão. Confira se você o "
            "guardou no computador.",
        )
    elif backups:
        if stage not in ("backups_ready", "mset9_in_progress"):
            issue(
                "info",
                "Há backups em /gm9/backups, talvez de um uso anterior do cartão. Você pode "
                "copiá-los para o computador em qualquer etapa.",
            )
        if backups["has_sysnand"] and not backups["sysnand_complete"]:
            issue(
                "warn",
                "Há backup da memória interna (SysNAND) sem o arquivo .sha: ele pode estar "
                "incompleto. Refaça-o no GodMode9.",
            )
        if stage == "backups_ready":
            if not backups["has_sysnand"]:
                issue("warn", "Não há backup da memória interna (SysNAND) em /gm9/backups.")
            if not backups["has_essential"]:
                issue(
                    "warn",
                    "Não há backup dos arquivos essenciais (essential.exefs) em /gm9/backups.",
                )
    if not ids["exists"]:
        issue(
            "info",
            "O cartão não tem a pasta \"Nintendo 3DS\". O console a cria ao ligar com o "
            "cartão inserido.",
        )
    elif ids["id0"] > 1 or ids["max_id1"] > 1:
        issue(
            "info",
            "Há mais de um conjunto de dados em \"Nintendo 3DS\", o que acontece quando o "
            "cartão passou por mais de um console ou juntou dois cartões. O console usa só "
            "um deles; o app não mexe nessa pasta.",
        )

    return {
        "success": True,
        "stage": stage,
        "stage_label": STAGE_LABELS[stage],
        "next_action": action,
        "fs_type": _FS_LABELS[fs_kind],
        "is_fat32": fs_kind == "fat32",
        "total_bytes": int(usage.total),
        "free_bytes": int(usage.free),
        "has_nintendo_3ds": ids["exists"],
        "has_luma_folder": has_luma,
        "luma_version": luma_version,
        "boot_firm": boot,
        "boot9strap": b9s,
        "finalize": finalize,
        "backups": backups,
        "leftovers": leftovers,
        "issues": issues,
    }
