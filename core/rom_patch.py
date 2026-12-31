"""Aplica um patch local (xdelta3 ou BPS) à cópia do jogo do próprio usuário.

O jogo e o patch vêm do diálogo nativo; não há catálogo nem download de patches.

- O original só é lido. O trabalho acontece em uma cópia temporária e o resultado
  recebe um nome que ainda não existe na pasta de destino.
- Roda na thread da biblioteca do computador, fora do ``OP_LOCK``, com o mesmo
  cancelamento e o mesmo limite para um NAS que parou de responder.
- O patch é entrada não confiável: tamanhos são limitados, o xdelta3 roda em
  processo separado e sem descompressor externo, e o BPS é lido em Python.
"""

from __future__ import annotations

import mmap
import os
import platform
import shutil
import subprocess
import tarfile
import threading
import time
import uuid
import zipfile
import zlib
from dataclasses import dataclass
from typing import Any, Optional

from core import host_library as hl
from core.host_library import LibraryError, _Job
from core.progress import OperationCancelled, ProgressTracker
from core.validate import validate_nds_header

# Maior cartucho de DS: 4 Gbit.
MAX_ROM_BYTES = 512 * 1024 * 1024
MAX_PATCH_BYTES = 512 * 1024 * 1024
XDELTA_TIMEOUT_SEC = 600
_MAX_TOOL_BYTES = 8 * 1024 * 1024
_MAX_PICKS = 60
_CRC_CHUNK = 4 * 1024 * 1024

PATCH_EXTS = (".xdelta", ".xdelta3", ".xd", ".xd3", ".vcdiff", ".bps")
KINDS = ("rom", "patch", "folder")

_WRONG_BASE = (
    "Este patch não corresponde ao jogo escolhido. Confira a região, a revisão e se a "
    "cópia está completa (ROM completa, sem trim). Nada foi gravado."
)
_ALREADY = "O jogo escolhido já está com este patch. Nada foi gravado."
_BROKEN = "O arquivo do patch está danificado ou incompleto. Baixe-o de novo."
_TOO_BIG = "O resultado passaria do tamanho máximo de um jogo (512 MB)."


@dataclass(frozen=True)
class _Pick:
    kind: str
    path: str


_LOCK = threading.Lock()
_picks: dict[str, _Pick] = {}


# ------------------------------------------------------------------ escolhas


def rom_exts() -> list[str]:
    from core.dspico import IMPORT_EXTS
    from core.rom_manager import IMPORTABLE_EXTS

    exts = {e.lower() for e in (*IMPORT_EXTS, *IMPORTABLE_EXTS)}
    return sorted(e for e in exts if not hl.is_archive_path(f"x{e}"))


def remember_pick(kind: str, path: str) -> dict[str, Any]:
    """Guarda o caminho vindo do diálogo. A UI recebe só id e nome."""
    if kind not in KINDS or not isinstance(path, str) or not path.strip() or "\x00" in path:
        raise LibraryError("Escolha inválida.")
    path = os.path.abspath(path)
    name = os.path.basename(path.rstrip("\\/")) or "Pasta"
    if kind == "rom" and os.path.splitext(name)[1].lower() not in rom_exts():
        raise LibraryError("Escolha o arquivo do jogo já extraído (por exemplo, .nds ou .gba).")
    pick_id = uuid.uuid4().hex
    with _LOCK:
        while len(_picks) >= _MAX_PICKS:
            _picks.pop(next(iter(_picks)))
        _picks[pick_id] = _Pick(kind, path)
    return {"id": pick_id, "name": name}


def _picked(kind: str, pick_id: Any) -> str:
    with _LOCK:
        pick = _picks.get(pick_id) if isinstance(pick_id, str) else None
    if pick is None or pick.kind != kind:
        what = {"rom": "o jogo", "patch": "o patch", "folder": "a pasta"}[kind]
        raise LibraryError(f"Escolha {what} de novo.")
    return pick.path


# ------------------------------------------------------------------ formato


def detect_format(path: str) -> str:
    """Formato pelos primeiros bytes; a extensão não é confiável."""
    with open(path, "rb") as f:
        head = f.read(8)
    if head[:3] == b"\xd6\xc3\xc4":
        return "xdelta3"
    if head[:4] == b"BPS1":
        return "bps"
    if head[:4] == b"UPS1" or head[:5] == b"PATCH":
        raise LibraryError("Patches UPS e IPS ainda não são aceitos. Use xdelta3 ou BPS.")
    if head[:4] in (b"%XDE", b"%XDZ"):
        raise LibraryError("Este patch é do xdelta 1, um formato antigo. Use xdelta3 ou BPS.")
    if head[:2] == b"PK" or head[:4] == b"Rar!" or head[:6] == b"7z\xbc\xaf\x27\x1c":
        raise LibraryError("O patch está compactado. Extraia o arquivo e escolha o patch.")
    if head[:2] == b"MZ":
        raise LibraryError("Este arquivo é um programa do Windows. O app só aceita o patch avulso.")
    raise LibraryError("Formato não reconhecido. Use um patch xdelta3 ou BPS.")


# ------------------------------------------------------------------ BPS


class _Reader:
    def __init__(self, data, end: int) -> None:
        self.data, self.pos, self.end = data, 4, end

    def number(self) -> int:
        value, shift = 0, 1
        while True:
            # 10 bytes cobrem 64 bits; mais que isso é lixo.
            if self.pos >= self.end or shift > 1 << 63:
                raise LibraryError(_BROKEN)
            byte = self.data[self.pos]
            self.pos += 1
            value += (byte & 0x7F) * shift
            if byte & 0x80:
                return value
            shift <<= 7
            value += shift

    def signed(self) -> int:
        n = self.number()
        return -(n >> 1) if n & 1 else n >> 1


def _crc32(data, end: int, job: _Job) -> int:
    crc = 0
    for start in range(0, end, _CRC_CHUNK):
        job.step()
        crc = zlib.crc32(data[start : min(start + _CRC_CHUNK, end)], crc)
    return crc


def apply_bps(base: str, patch: str, out: str, job: _Job) -> None:
    """Especificação: https://github.com/Alcaro/Flips/blob/master/bps_spec.md"""
    size = os.path.getsize(patch)
    base_size = os.path.getsize(base)
    if size < 19:
        raise LibraryError(_BROKEN)
    if not base_size:
        raise LibraryError(_WRONG_BASE)
    with (
        open(patch, "rb") as pf,
        mmap.mmap(pf.fileno(), 0, access=mmap.ACCESS_READ) as pat,
        open(base, "rb") as bf,
        mmap.mmap(bf.fileno(), 0, access=mmap.ACCESS_READ) as src,
        open(out, "x+b") as of,
    ):
        want_src, want_dst, want_pat = (
            int.from_bytes(pat[size - n : size - n + 4], "little") for n in (12, 8, 4)
        )
        if _crc32(pat, size - 4, job) != want_pat:
            raise LibraryError(_BROKEN)
        rd = _Reader(pat, size - 12)
        src_size, dst_size, meta = rd.number(), rd.number(), rd.number()
        rd.pos += meta
        if rd.pos > rd.end or not dst_size:
            raise LibraryError(_BROKEN)
        if dst_size > MAX_ROM_BYTES:
            raise LibraryError(_TOO_BIG)
        base_crc = _crc32(src, base_size, job)
        if (base_size, base_crc) != (src_size, want_src):
            same = (base_size, base_crc) == (dst_size, want_dst)
            raise LibraryError(_ALREADY if same else _WRONG_BASE)

        of.truncate(dst_size)
        with mmap.mmap(of.fileno(), dst_size) as dst:
            pos = src_rel = dst_rel = count = 0
            while rd.pos < rd.end:
                count += 1
                if count % 4096 == 0:
                    job.step()
                word = rd.number()
                action, length = word & 3, (word >> 2) + 1
                if pos + length > dst_size:
                    raise LibraryError(_BROKEN)
                if action == 0:
                    if pos + length > base_size:
                        raise LibraryError(_BROKEN)
                    dst[pos : pos + length] = src[pos : pos + length]
                elif action == 1:
                    if rd.pos + length > rd.end:
                        raise LibraryError(_BROKEN)
                    dst[pos : pos + length] = pat[rd.pos : rd.pos + length]
                    rd.pos += length
                elif action == 2:
                    src_rel += rd.signed()
                    if src_rel < 0 or src_rel + length > base_size:
                        raise LibraryError(_BROKEN)
                    dst[pos : pos + length] = src[src_rel : src_rel + length]
                    src_rel += length
                else:
                    dst_rel += rd.signed()
                    if dst_rel < 0 or dst_rel >= pos:
                        raise LibraryError(_BROKEN)
                    # A origem pode alcançar o destino (repetição): copia só o que já existe.
                    done = 0
                    while done < length:
                        n = min(length - done, pos + done - dst_rel)
                        dst[pos + done : pos + done + n] = dst[dst_rel : dst_rel + n]
                        done += n
                    dst_rel += length
                pos += length
            if pos != dst_size or _crc32(dst, dst_size, job) != want_dst:
                raise LibraryError(_BROKEN)
            dst.flush()


# ------------------------------------------------------------------ xdelta3


def _xdelta_key() -> str:
    arm = platform.machine().lower() in ("arm64", "aarch64")
    system = {"Darwin": "darwin", "Windows": "win"}.get(platform.system(), "linux")
    return f"xdelta3_{system}_{'arm64' if arm else 'x64'}"


def _install_xdelta(folder: str) -> str:
    """Extrai só o executável do pacote oficial fixado por SHA-256."""
    from core.cache import ensure_cached

    try:
        package = ensure_cached(_xdelta_key())
    except OperationCancelled:
        raise
    except Exception as e:
        raise LibraryError(
            "Não foi possível baixar o xdelta3. Confira a conexão com a Internet e tente de novo."
        ) from e
    try:
        if zipfile.is_zipfile(package):
            name = "xdelta3.exe"
            with zipfile.ZipFile(package) as zf:
                info = next(i for i in zf.infolist() if i.filename.split("/")[-1] == name)
                with zf.open(info) as f:
                    data = f.read(_MAX_TOOL_BYTES + 1)
        else:
            name = "xdelta3"
            with tarfile.open(package, "r:gz") as tf:
                member = next(
                    m for m in tf.getmembers() if m.isfile() and m.name.split("/")[-1] == name
                )
                with tf.extractfile(member) as f:
                    data = f.read(_MAX_TOOL_BYTES + 1)
    except (StopIteration, tarfile.TarError, zipfile.BadZipFile) as e:
        raise LibraryError("O pacote do xdelta3 está incompleto.") from e
    if len(data) > _MAX_TOOL_BYTES:
        raise LibraryError("O pacote do xdelta3 está incompleto.")
    exe = os.path.join(folder, name)
    with open(exe, "xb") as f:
        f.write(data)
    os.chmod(exe, 0o700)
    return exe


def apply_xdelta3(work: str, exe: str, job: _Job) -> bool:
    """Aplica ``patch`` a ``base`` em ``work``. False se o patch não traz checksum."""
    job.step()
    out, log = os.path.join(work, "out"), os.path.join(work, "xdelta.log")
    # A variável XDELTA injeta argumentos na linha de comando.
    env = {k: v for k, v in os.environ.items() if k.upper() != "XDELTA"}
    # -D/-R: o patch não pode acionar descompressores externos. Nomes relativos e
    # explícitos: os nomes gravados no cabeçalho do patch são ignorados.
    cmd = [exe, "-d", "-D", "-R", "-s", "base", "patch", "out"]
    deadline = time.monotonic() + XDELTA_TIMEOUT_SEC
    with open(log, "wb") as err:
        try:
            # No lock: o fechamento ou desiste antes de o processo nascer, ou o vê.
            with hl._STATE_LOCK:
                job.step()
                proc = job.proc = subprocess.Popen(
                    cmd,
                    cwd=work,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=err,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        except OSError as e:
            raise LibraryError("Não foi possível executar o xdelta3 neste computador.") from e
        try:
            while True:
                try:
                    code = proc.wait(timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
                    pass
                job.step()
                if os.path.exists(out) and os.path.getsize(out) > MAX_ROM_BYTES:
                    raise LibraryError(_TOO_BIG)
                if time.monotonic() > deadline:
                    raise LibraryError("O xdelta3 demorou demais e foi interrompido.")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)
    with open(log, encoding="utf-8", errors="replace") as f:
        text = f.read(8192)
    if code == 2:
        raise LibraryError(_ALREADY)
    if code != 0:
        wrong = "BLAKE3 mismatch" in text or "checksum mismatch" in text
        raise LibraryError(_WRONG_BASE if wrong else _BROKEN)
    if not os.path.isfile(out) or not os.path.getsize(out):
        raise LibraryError(_BROKEN)
    if os.path.getsize(out) > MAX_ROM_BYTES:
        raise LibraryError(_TOO_BIG)
    return "no integrity checksum" not in text


# ------------------------------------------------------------------ resultado


def _same_content(a: str, b: str, job: _Job) -> bool:
    if os.path.getsize(a) != os.path.getsize(b):
        return False
    with open(a, "rb") as fa, open(b, "rb") as fb:
        while True:
            job.step()
            chunk = fa.read(_CRC_CHUNK)
            if chunk != fb.read(_CRC_CHUNK):
                return False
            if not chunk:
                return True


def _save(result: str, folder: str, name: str, info: dict[str, Any], job: _Job) -> str:
    """Grava com verificação antes de promover, sem substituir nenhum arquivo.

    Depois da promoção, ``job.committed`` já descreve o arquivo criado.
    """
    if not os.path.isdir(folder):
        raise LibraryError("A pasta de destino não está acessível.")
    stem, ext = os.path.splitext(name)
    partial = os.path.join(folder, f"{stem}.{uuid.uuid4().hex[:8]}.partial")
    try:
        if shutil.disk_usage(folder).free < os.path.getsize(result) + 1024 * 1024:
            raise LibraryError("Falta espaço na pasta de destino.")
        with open(result, "rb") as fin, open(partial, "xb") as fout:
            while chunk := fin.read(_CRC_CHUNK):
                fout.write(chunk)
                fout.flush()
                os.fsync(fout.fileno())  # por bloco: um NAS lento continua dando sinal
                job.step()
        if not _same_content(result, partial, job):
            raise LibraryError("O arquivo gravado não conferiu. Tente de novo.")
        job.commit()
        n = 1
        while True:
            final_name = f"{stem}{ext}" if n == 1 else f"{stem} ({n}){ext}"
            final = os.path.join(folder, final_name)
            try:
                # Reserva o nome: o replace só pode cair sobre este arquivo vazio.
                os.close(os.open(final, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
                break
            except FileExistsError:
                n += 1
        try:
            os.replace(partial, final)
        except OSError:
            os.remove(final)
            raise
        job.committed = {**info, "name": final_name}
        return final_name
    except OSError as e:
        raise LibraryError(
            "Não foi possível gravar na pasta de destino. Escolha outra pasta."
        ) from e
    finally:
        try:
            os.remove(partial)
        except OSError:
            pass


def _on_card(folder: str, mount: str) -> bool:
    """True se ``folder`` fica no cartão da UI ou em qualquer volume removível."""
    from core.disks import get_mounted_drives

    roots = [mount, *(d.get("mount_path") for d in get_mounted_drives(force_refresh=True))]
    return any(hl._inside(os.path.realpath(r), folder) for r in roots if r)


def _apply(rom: str, patch: str, folder: str, mount: str, job: _Job) -> dict[str, Any]:
    if _on_card(folder, mount):
        raise LibraryError(
            "Salve em uma pasta do computador (botão «Salvar em…»). "
            "Depois copie o resultado para o cartão."
        )
    for path, limit, what in ((rom, MAX_ROM_BYTES, "O jogo"), (patch, MAX_PATCH_BYTES, "O patch")):
        job.step()
        if not os.path.isfile(path):
            raise LibraryError(f"{what} não está mais acessível. Escolha de novo.")
        if os.path.getsize(path) > limit:
            raise LibraryError(f"{what} passa do limite de 512 MB.")
    # Recusa um formato errado antes de copiar o jogo inteiro.
    fmt = detect_format(patch)

    tracker = ProgressTracker("rom_patch", emit_fn=lambda _p: None)
    staging = job.staging = hl._new_staging()
    try:
        need = 3 * os.path.getsize(rom) + 2 * os.path.getsize(patch) + hl._MIN_FREE_BYTES
        if shutil.disk_usage(staging).free < need:
            raise LibraryError(
                f"Falta espaço no computador para aplicar o patch (~{need / 1024**2:.0f} MB)."
            )
        work = os.path.join(staging, "work")
        ready = os.path.join(staging, "ready")
        os.mkdir(work)
        os.mkdir(ready)
        base, out = os.path.join(work, "base"), os.path.join(work, "out")
        exe = ""
        if fmt == "xdelta3":
            # Antes das cópias: o primeiro download pode passar do limite de travamento.
            with job.no_stall():
                exe = _install_xdelta(work)
        hl._copy_in(rom, base, job, tracker)
        hl._copy_in(patch, os.path.join(work, "patch"), job, tracker)
        if fmt == "bps":
            apply_bps(base, os.path.join(work, "patch"), out, job)
            verified = True
        else:
            verified = apply_xdelta3(work, exe, job)
        if _same_content(base, out, job):
            raise LibraryError(_ALREADY)
        stem, ext = os.path.splitext(os.path.basename(rom))
        if not verified and ext.lower() in (".nds", ".dsi"):
            # Sem checksum no patch, uma base errada produz lixo sem nenhum erro.
            if validate_nds_header(base)[0] and not validate_nds_header(out)[0]:
                raise LibraryError(_WRONG_BASE)
        info = {
            "size": os.path.getsize(out),
            "format": fmt,
            "verified": verified,
            "targets": list(hl._targets_for(f"{stem}{ext}", ext.lower())),
            "token": "",
            "card_ready": False,
        }
        name = _save(out, folder, f"{stem} (com patch){ext}", info, job)
        # Daqui em diante o arquivo existe: nenhuma falha pode virar "nada foi criado".
        card_copy = os.path.join(ready, name)
        os.replace(out, card_copy)
        shutil.rmtree(work, ignore_errors=True)
        token = uuid.uuid4().hex
        with hl._STATE_LOCK:
            if not job.gone:
                hl._batches[token] = (staging, [card_copy])
                job.committed = {
                    **job.committed,
                    "token": f"{hl.BATCH_PREFIX}{token}",
                    "card_ready": True,
                }
                return job.committed
        shutil.rmtree(staging, ignore_errors=True)
        return job.committed
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def apply_patch(
    rom_id: Any, patch_id: Any, folder_id: Any = "", mount_path: Optional[str] = ""
) -> dict[str, Any]:
    """Cria o jogo com patch. Sem pasta escolhida, salva ao lado do original.

    O token devolvido aponta para uma cópia local do resultado, pronta para a
    importação normal; quem chama libera com ``release_batch``.
    """
    rom, patch = _picked("rom", rom_id), _picked("patch", patch_id)
    folder = _picked("folder", folder_id) if folder_id else os.path.dirname(rom)
    hl._clean_stale_staging()
    return hl._run(lambda job: _apply(rom, patch, folder, mount_path or "", job))
