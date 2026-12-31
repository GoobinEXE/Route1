"""UF2 do DSPico: leitura estrita, allowlist do firmware híbrido e gravação no RPI-RP2.

O firmware híbrido (ntrboot + uso normal) não é oficial do LNH team. O usuário
fornece o arquivo ou pede o download, que é um hash fixo e fica fora dos caminhos
genéricos do cache. O app só grava quando o SHA-256 está em ``KNOWN_HYBRID_UF2``.
"""

from __future__ import annotations

import errno
import hashlib
import os
import re
import struct
import sys
import time
from typing import Any, Optional

from core.logging_util import emit_log
from core.privacy import redact_text

HYBRID_RELEASES_URL = "https://github.com/coderkei/dspico-hybrid-fw/releases"

UF2_BLOCK_SIZE = 512
UF2_MAGIC_START0 = 0x0A324655
UF2_MAGIC_START1 = 0x9E5D5157
UF2_MAGIC_END = 0x0AB16F30
UF2_FLAG_NOT_MAIN_FLASH = 0x00000001
UF2_FLAG_FILE_CONTAINER = 0x00001000
UF2_FLAG_FAMILY_ID = 0x00002000
RP2040_FAMILY_ID = 0xE48BFF56

FLASH_BASE = 0x10000000
FLASH_SIZE = 2 * 1024 * 1024
# A bootrom do RP2040 só grava blocos de 256 bytes alinhados à página.
UF2_PAYLOAD_SIZE = 256
MAX_UF2_BYTES = (FLASH_SIZE // UF2_PAYLOAD_SIZE) * UF2_BLOCK_SIZE

RP2040_BOARD_ID = "RPI-RP2"
_INFO_UF2_NAME = "INFO_UF2.TXT"
_INFO_UF2_MAX = 4096
_BOARD_ID_RE = re.compile(r"^\s*Board-ID\s*:\s*(\S+)\s*$", re.IGNORECASE | re.MULTILINE)

_WRITE_CHUNK = 64 * 1024
# Depois do último bloco o RP2040 reinicia e o volume some em poucos segundos.
EJECT_TIMEOUT_SEC = 15.0
EJECT_POLL_SEC = 0.25
# Leituras seguidas sem o volume antes de dar o reinício como certo.
EJECT_GONE_READS = 3
_GONE_ERRNOS = frozenset({errno.ENOENT, errno.ENODEV, errno.ENXIO})

# SHA-256 conferidos com o digest das releases de coderkei/dspico-hybrid-fw.
KNOWN_HYBRID_UF2: dict[str, dict[str, Any]] = {
    "ad0299220fb148c6785c95ae9be54dee6b2df6532ab8f37f8ccadf84bdb3e89b": {
        "label": "DSpico híbrido com boot9strap 1.3 (GCD)",
        "file_name": "DSpico_Hybrid_B9S-1.3_GCD.uf2",
        "size": 1416192,
        "ntrboot_retail": True,
    },
    "eb635f165462ffa277915514b7ec9db2ab8202a81f0588e249f863f59cfc3c00": {
        "label": "DSpico híbrido com boot9strap 1.4 (GCD)",
        "file_name": "dspico-hybrid-b9s1.4-gcd.1.uf2",
        "size": 1418240,
        "ntrboot_retail": True,
    },
}

# Builds do mesmo repositório que não servem: reconhecidos só para explicar a recusa.
REFUSED_HYBRID_UF2: dict[str, dict[str, str]] = {
    "840440af18f16c32cf4f94bdd30437132454d7bf76530c6434d26b0ea925fdb4": {
        "label": "DSpico profi200-dev",
        "reason": (
            "Este build é para consoles de desenvolvimento e não desbloqueia um 3DS "
            "de varejo. Use DSpico_Hybrid_B9S-1.3_GCD.uf2."
        ),
    },
    "9024c4b3af5eb200b130501e2da0066541a38fb3edb3872402adc38f68aafdd8": {
        "label": "DSpico híbrido sem boot9strap",
        "reason": (
            "Este build não traz o ntrboot com boot9strap, então não inicia o "
            "instalador no 3DS. Use DSpico_Hybrid_B9S-1.3_GCD.uf2."
        ),
    },
}

_UNKNOWN_REASON = (
    "Este arquivo é um UF2 válido, mas o app não o reconhece e não vai gravá-lo. "
    "Só são aceitos os builds híbridos conferidos por SHA-256 "
    "(DSpico_Hybrid_B9S-1.3_GCD.uf2 e dspico-hybrid-b9s1.4-gcd.1.uf2)."
)


class Uf2Error(ValueError):
    """UF2 ilegível, malformado ou para outro chip."""


def read_uf2_bytes(path: str) -> bytes:
    """Lê o arquivo inteiro uma única vez, com teto de tamanho."""
    if not isinstance(path, str) or not path.strip() or "\x00" in path:
        raise Uf2Error("Caminho do UF2 inválido.")
    if not os.path.isfile(path):
        raise Uf2Error("Arquivo UF2 não encontrado.")
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_UF2_BYTES + 1)
    except OSError as e:
        raise Uf2Error(
            f"Não foi possível ler o UF2: {e.strerror or type(e).__name__}."
        ) from e
    if len(data) > MAX_UF2_BYTES:
        raise Uf2Error("Arquivo grande demais para ser um firmware do DSPico.")
    return data


def parse_uf2(data: bytes) -> dict[str, int]:
    """Valida todos os blocos. Devolve blocos e faixa de endereços ou levanta Uf2Error."""
    size = len(data)
    if size == 0:
        raise Uf2Error("Arquivo UF2 vazio.")
    if size > MAX_UF2_BYTES:
        raise Uf2Error("Arquivo grande demais para ser um firmware do DSPico.")
    if size % UF2_BLOCK_SIZE:
        raise Uf2Error("UF2 truncado: o tamanho não é múltiplo de 512 bytes.")
    total = size // UF2_BLOCK_SIZE
    seen: set[int] = set()
    for i in range(total):
        off = i * UF2_BLOCK_SIZE
        m0, m1, flags, addr, payload, block_no, num_blocks, family = struct.unpack_from(
            "<8I", data, off
        )
        (end,) = struct.unpack_from("<I", data, off + UF2_BLOCK_SIZE - 4)
        if (m0, m1, end) != (UF2_MAGIC_START0, UF2_MAGIC_START1, UF2_MAGIC_END):
            raise Uf2Error(f"O arquivo não é um UF2 válido (bloco {i}).")
        if block_no != i or num_blocks != total:
            raise Uf2Error(f"UF2 incompleto ou fora de ordem (bloco {i}).")
        if flags & (UF2_FLAG_NOT_MAIN_FLASH | UF2_FLAG_FILE_CONTAINER):
            raise Uf2Error(f"UF2 com tipo de bloco não suportado (bloco {i}).")
        if not flags & UF2_FLAG_FAMILY_ID or family != RP2040_FAMILY_ID:
            raise Uf2Error("Este UF2 não é para o RP2040, o chip do DSPico.")
        if payload != UF2_PAYLOAD_SIZE or addr % UF2_PAYLOAD_SIZE:
            raise Uf2Error(f"UF2 com bloco de tamanho inesperado (bloco {i}).")
        if addr < FLASH_BASE or addr + payload > FLASH_BASE + FLASH_SIZE:
            raise Uf2Error(f"UF2 com endereço fora da memória do DSPico (bloco {i}).")
        if addr in seen:
            raise Uf2Error(f"UF2 com endereço repetido (bloco {i}).")
        seen.add(addr)
    return {
        "blocks": total,
        "start": min(seen),
        "end": max(seen) + UF2_PAYLOAD_SIZE,
    }


def _identify(data: bytes) -> dict[str, Any]:
    parse_uf2(data)
    digest = hashlib.sha256(data).hexdigest()
    out: dict[str, Any] = {
        "success": True,
        "known": False,
        "label": "",
        "size": len(data),
        "sha256": digest,
        "ntrboot_retail": False,
        "message": "",
    }
    known = KNOWN_HYBRID_UF2.get(digest)
    if known and known["size"] == len(data):
        out["known"] = True
        out["label"] = known["label"]
        out["ntrboot_retail"] = bool(known["ntrboot_retail"])
        out["message"] = "Arquivo reconhecido. Firmware não oficial, feito por coderkei."
        return out
    refused = REFUSED_HYBRID_UF2.get(digest)
    if refused:
        out["label"] = refused["label"]
        out["message"] = refused["reason"]
    else:
        out["message"] = _UNKNOWN_REASON
    return out


def inspect_uf2(path: str) -> dict[str, Any]:
    """Valida e identifica um UF2 do computador. Não grava nada."""
    try:
        return _identify(read_uf2_bytes(path))
    except Uf2Error as e:
        return {"success": False, "known": False, "error": str(e)}


def download_hybrid_uf2(log_callback=None) -> dict[str, Any]:
    """Baixa o híbrido do repositório do autor. Quem chama já confirmou com o usuário."""
    from core.cache import ensure_explicit

    path = ensure_explicit("dspico_hybrid_uf2", log_callback)
    try:
        info = _identify(read_uf2_bytes(path))
    except Uf2Error as e:
        return {"success": False, "error": str(e)}
    if not info["known"]:
        return {"success": False, "error": info["message"]}
    return {
        "success": True,
        "path": path,
        "label": info["label"],
        "sha256": info["sha256"],
        "size": info["size"],
    }


def read_board_id(mount_path: str) -> Optional[str]:
    """Board-ID do INFO_UF2.TXT, ou None se o volume não for um bootloader UF2."""
    if not isinstance(mount_path, str) or not mount_path.strip() or "\x00" in mount_path:
        return None
    try:
        with open(os.path.join(mount_path, _INFO_UF2_NAME), "rb") as f:
            text = f.read(_INFO_UF2_MAX).decode("ascii", errors="replace")
    except OSError:
        return None
    match = _BOARD_ID_RE.search(text.replace("\r", "\n"))
    return match.group(1) if match else None


def check_rp2040_volume(mount_path: str) -> Optional[str]:
    """None se o volume for um RP2040 em BOOTSEL; senão, a mensagem de recusa."""
    board = read_board_id(mount_path)
    if board is None:
        return (
            "O volume não tem INFO_UF2.TXT legível, então não parece um DSPico em "
            "modo BOOTSEL. Reconecte o cartucho e atualize a lista."
        )
    if board.upper() != RP2040_BOARD_ID:
        return (
            f"Placa não suportada ({board[:32]}). O DSPico usa o RP2040, que aparece "
            "como RPI-RP2."
        )
    return None


def _volume_gone(mount_path: str) -> Optional[bool]:
    """True se o volume sumiu, False se ainda responde, None se não dá para saber."""
    try:
        os.stat(os.path.join(mount_path, _INFO_UF2_NAME))
        return False
    except OSError as e:
        if e.errno not in _GONE_ERRNOS:
            return None  # EIO e afins: o cabo pode estar com mau contato
        if e.errno != errno.ENOENT or sys.platform == "win32":
            return True  # no Windows, a unidade inteira some junto com o volume
    # Só o arquivo sumiu: com o volume ainda montado, isso não prova o reinício.
    return None if os.path.ismount(mount_path) else True


def _wait_volume_gone(mount_path: str) -> Optional[bool]:
    """Espera o volume sumir por EJECT_GONE_READS leituras seguidas.

    Devolve True se sumiu, False se continua conectado e None em caso de dúvida.
    """
    deadline = time.monotonic() + EJECT_TIMEOUT_SEC
    reads = 0
    while True:
        gone = _volume_gone(mount_path)
        reads = reads + 1 if gone else 0
        if reads >= EJECT_GONE_READS:
            return True
        if not gone and time.monotonic() >= deadline:
            return gone
        time.sleep(EJECT_POLL_SEC)


def _same_volume(mount_path: str, fileno: int) -> bool:
    """Falso se o ponto de montagem virou uma pasta comum entre a checagem e o open."""
    if sys.platform == "win32":
        return True  # letra de unidade some junto com o volume
    try:
        return os.fstat(fileno).st_dev == os.stat(
            os.path.join(mount_path, _INFO_UF2_NAME)
        ).st_dev
    except OSError:
        return False


def _remove_partial(dest: str) -> None:
    try:
        if os.path.exists(dest):
            os.remove(dest)
    except OSError:
        pass  # best-effort: o volume pode ter sumido


_UNCERTAIN_MSG = (
    "Enviado, mas sem confirmação do sistema: o cartucho se desconectou antes do fim da "
    "conferência, o que também acontece num reinício normal. Teste o DSPico no console. "
    "Se ele não iniciar, volte ao modo BOOTSEL e grave de novo."
)
_NO_ANSWER_MSG = (
    "Enviado, mas sem confirmação: o volume RPI-RP2 parou de responder, e o app não sabe "
    "se o cartucho reiniciou. Teste o DSPico no console. Se ele não iniciar, volte ao modo "
    "BOOTSEL e grave de novo."
)


def _failure(error: str) -> dict[str, Any]:
    return {"success": False, "message": None, "error": redact_text(error)}


def write_uf2_to_volume(
    mount_path: str, data: bytes, dest_name: str, log_callback=None
) -> dict[str, Any]:
    """
    Grava os bytes já validados e espera o cartucho reiniciar.

    Sucesso exige escrita e flush sem erro e o volume sumir dentro de
    EJECT_TIMEOUT_SEC. Erro antes do último byte é falha, mesmo que o volume suma.
    Erro no flush seguido de sumiço devolve ``uncertain``: os bytes podiam estar só
    no cache do sistema, e um cabo solto é indistinguível do reinício normal. Volume que
    só dá erro de leitura também é ``uncertain``, nunca sucesso.
    """
    log = lambda msg: emit_log(log_callback, msg)

    refusal = check_rp2040_volume(mount_path)
    if refusal:
        return _failure(refusal)
    total = len(data)
    if not total:
        return _failure("Firmware vazio.")
    from core.progress import OperationCancelled, check_cancelled

    try:
        check_cancelled()
    except OperationCancelled as e:
        return _failure(str(e))

    dest = os.path.join(mount_path, os.path.basename(dest_name))
    view = memoryview(data)
    written = 0
    write_error: Optional[OSError] = None
    late_error: Optional[OSError] = None
    try:
        # Sem buffer do Python: um erro em write() pertence àquele trecho.
        out = open(dest, "wb", buffering=0)
    except OSError as e:
        return _failure(
            f"Não foi possível gravar no RPI-RP2: {e.strerror or type(e).__name__}."
        )
    try:
        if not _same_volume(mount_path, out.fileno()):
            write_error = OSError("o volume mudou durante a gravação")
        else:
            while written < total:
                n = out.write(view[written : written + _WRITE_CHUNK])
                if not n:
                    raise OSError("escrita interrompida")
                written += n
    except OSError as e:
        write_error = e
    if write_error is None:
        try:
            os.fsync(out.fileno())
        except OSError as e:
            late_error = e  # o cartucho reinicia assim que recebe o último bloco
    try:
        out.close()
    except OSError as e:
        late_error = late_error or e

    if write_error is not None or written != total:
        _remove_partial(dest)
        reason = (
            (write_error.strerror or str(write_error))
            if write_error is not None
            else "escrita interrompida"
        )
        return _failure(
            f"A gravação parou em {written} de {total} bytes ({reason}). O firmware "
            "ficou incompleto: volte ao modo BOOTSEL e grave de novo."
        )

    log("Arquivo enviado. Esperando o cartucho reiniciar…")
    gone = _wait_volume_gone(mount_path)
    if gone is None:
        log("⚠️ O volume RPI-RP2 parou de responder, sem confirmar o reinício.")
        return {**_failure(_NO_ANSWER_MSG), "uncertain": True}
    if gone:
        if late_error is not None:
            log("⚠️ O volume RPI-RP2 desapareceu antes de o sistema confirmar a gravação.")
            return {**_failure(_UNCERTAIN_MSG), "uncertain": True}
        log("✅ O volume RPI-RP2 desapareceu: o cartucho reiniciou.")
        return {
            "success": True,
            "message": (
                "O cartucho reiniciou. Se ele não iniciar, volte ao modo BOOTSEL e "
                "grave de novo."
            ),
            "error": None,
        }
    if late_error is not None:
        _remove_partial(dest)
        return _failure(
            "O sistema não confirmou o fim da gravação "
            f"({late_error.strerror or type(late_error).__name__}) e o volume RPI-RP2 "
            "continua conectado. Reconecte o cartucho em BOOTSEL e grave de novo."
        )
    return _failure(
        "Os bytes foram gravados, mas o volume RPI-RP2 continua conectado e o cartucho "
        "não confirmou a gravação. Ejete o volume pelo sistema, reconecte o DSPico e "
        "confira se ele inicia; se não iniciar, grave de novo."
    )


def flash_known_uf2(
    rp2_mount_path: str, uf2_path: str, log_callback=None
) -> dict[str, Any]:
    """Grava um UF2 híbrido fornecido pelo usuário, só se o hash estiver na allowlist."""
    log = lambda msg: emit_log(log_callback, msg)

    refusal = check_rp2040_volume(rp2_mount_path)
    if refusal:
        return _failure(refusal)
    try:
        # Os mesmos bytes passam pelo parser, pelo hash e pela gravação.
        data = read_uf2_bytes(uf2_path)
        info = _identify(data)
    except Uf2Error as e:
        return _failure(str(e))
    if not info["known"]:
        return _failure(info["message"])
    if info["ntrboot_retail"] is not True:
        return _failure(
            f"{info['label']}: este build não traz o ntrboot para consoles de varejo e "
            "não desbloqueia um 3DS comum. Nada foi gravado."
        )

    known = KNOWN_HYBRID_UF2[info["sha256"]]
    log("=== Gravando firmware híbrido no DSPico (RPI-RP2) ===")
    log(f"ℹ️ {known['label']}. SHA-256 conferido. Firmware não oficial.")
    result = write_uf2_to_volume(
        rp2_mount_path, data, known["file_name"], log_callback
    )
    if result["success"]:
        result["message"] = f"{known['label']} gravado no DSPico. {result['message']}"
    return result
