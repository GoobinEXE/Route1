"""Cache local de downloads com verificação SHA-256."""

from __future__ import annotations

import hashlib
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, List, Optional, Sequence

from core import __version__ as _APP_VERSION
from core.logging_util import emit_log

CACHE_DIR = os.path.expanduser("~/.route_1_kit_cache")
USER_AGENT = (
    f"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Route-Pico/{_APP_VERSION}"
)

# Duas políticas por chave (core.latest.SPECS decide):
#   latest: segue a release estável do GitHub que publica SHA-256; o pin é a reserva.
#   pinned: só o hash fixo daqui (código de boot do console, binários executados no
#           computador e fontes sem versão com digest).
# Pins oficiais: atualizar com tools/update_pins.py após verificar digest no GitHub.
# Origem documentada:
#   pit_*:     dsi.cfw.guide Memory Pit (estável)
#   dumptool:  dsi.cfw.guide dumpTool boot.nds
#   unlaunch:  edo9300/unlaunch-installer v2.6 (digest GitHub Release)
#   twilight:  DS-Homebrew/TWiLightMenu v27.25.1 (digest GitHub Release)
#   twilight_vc: add-on Virtual Console (GameYob GB/GBC + outros) v27.25.1
#   godmode9i + apps do catálogo: releases GitHub (digest verificado no download)
#   hiyacfw / twlmagician_*: SDNAND via pipeline TWLMagician (tools pinados)
#   pico_*: LNH-team Pico Launcher + Loader DSPICO (só github.com/LNH-team/)
#   dspico_firmware_uf2: reservado — releases LNH ainda sem asset .uf2 (ver DSPICO_*)
#   hiya_launcher_*: launchers regionais do repo TWLMagician (pinados)

# Chaves de cache exclusivas do fluxo DSPico (allowlist — nunca mirrors de terceiros).
DSPICO_CACHE_KEYS = frozenset(
    {
        "pico_launcher",
        "pico_loader_dspico",
        "dspico_firmware_uf2",
    }
)
# Variantes Enhanced (rasalopa/pico-launcher-enhanced, Zlib): fork não oficial,
# instalado só quando o usuário escolhe. Allowlist própria para nunca se
# misturar com o pacote LNH oficial (DSPICO_CACHE_KEYS).
DSPICO_ENHANCED_CACHE_KEYS = frozenset(
    {
        "pico_launcher_enhanced",
        "pico_loader_enhanced_dspico",
    }
)
# dspico_firmware_uf2: não entra em PINNED_SHA256/URLS até o LNH publicar o .uf2
# oficial em https://github.com/LNH-team/dspico-firmware/releases — ver
# dspico_firmware_uf2_ready() abaixo.

# Emuladores Pico-Launcher (guia Sanrax) — fora do allowlist LNH-only.
# Digests verificados no download oficial (2026-10-08).
DSPICO_EMU_CACHE_KEYS = frozenset(
    {
        "emu_gbarunner3",
        "emu_gbarunner2",
        "emu_gameyob",
        "emu_nesds",
        "emu_stellads",
        "emu_a5200ds",
        "emu_a7800ds",
        "emu_a8ds",
        "emu_picodrive_twl",
        "emu_s8ds",
        "emu_ngpds",
        "emu_ngpds_settings",
        "emu_nitrografx",
        "emu_colecods",
        "emu_nintv_ds",
        "emu_snemulds_06a",
        "emu_snemulds_06d",
        "emu_jenesisds",
        "emu_neods",
        "emu_neods_ini",
    }
)

# Firmware não oficial do DSPico: nenhum instalador genérico pode chegar a ele. Só
# ensure_explicit(), chamado depois da confirmação do usuário.
EXPLICIT_ONLY_KEYS = frozenset({"dspico_hybrid_uf2"})

# Tabelas pesadas em core.cache_pins — acesso via __getattr__ / _pins().
_PIN_ATTRS = frozenset(
    {"PINNED_SHA256", "PIN_META", "URLS", "FILENAMES", "MIN_SIZES", "UrlEntry"}
)
_pins_mod = None


def _pins():
    """Import lazy de cache_pins (uma vez)."""
    global _pins_mod
    if _pins_mod is None:
        from core import cache_pins as mod

        _pins_mod = mod
    return _pins_mod


def __getattr__(name: str):
    if name in _PIN_ATTRS:
        return getattr(_pins(), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(_PIN_ATTRS))



def urls_for(key: str) -> List[str]:
    """Lista ordenada de URLs HTTPS para ``key`` (sempre lista, mesmo com 1 fonte)."""
    raw = _pins().URLS.get(key)
    if raw is None:
        return []
    if isinstance(raw, str):
        u = raw.strip()
        return [u] if u else []
    out: List[str] = []
    seen = set()
    for item in raw:
        if not isinstance(item, str):
            continue
        u = item.strip()
        if not u or u in seen:
            continue
        seen.add(u)
        out.append(u)
    return out

def dspico_firmware_uf2_ready() -> bool:
    """
    True só quando existir pin + URL HTTPS em github.com/LNH-team/ para o UF2.
    Releases atuais do firmware não publicam asset .uf2 (compilar via GUIDE).
    """
    pins = _pins()
    pin = pins.PINNED_SHA256.get("dspico_firmware_uf2")
    urls = pins.URLS.get("dspico_firmware_uf2")
    name = pins.FILENAMES.get("dspico_firmware_uf2")
    if not pin or not name:
        return False
    if isinstance(urls, str):
        return urls.startswith("https://github.com/LNH-team/")
    if isinstance(urls, (list, tuple)) and urls:
        return all(
            isinstance(u, str) and u.startswith("https://github.com/LNH-team/")
            for u in urls
        )
    return False


def ensure_cache_dir() -> str:
    """Cria o diretório de cache com permissões restritas (0o700)."""
    os.makedirs(CACHE_DIR, mode=0o700, exist_ok=True)
    try:
        os.chmod(CACHE_DIR, 0o700)  # nosemgrep: insecure-file-permissions — 0o700 é mais restritivo (só o dono)
    except OSError:
        pass
    return CACHE_DIR


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sidecar_path(target_path: str) -> str:
    return f"{target_path}.sha256"


def _read_sidecar_record(target_path: str) -> Optional[tuple[str, Optional[int], Optional[int]]]:
    """Lê sidecar: (digest, size|None, mtime_ns|None). Formato antigo = só digest."""
    side = _sidecar_path(target_path)
    if not os.path.isfile(side):
        return None
    try:
        with open(side, "r", encoding="utf-8") as f:
            parts = f.read().strip().split()
        if not parts:
            return None
        digest = parts[0].lower()
        size: Optional[int] = None
        mtime_ns: Optional[int] = None
        if len(parts) >= 3:
            try:
                size = int(parts[1])
                mtime_ns = int(parts[2])
            except (TypeError, ValueError):
                size = None
                mtime_ns = None
        return digest, size, mtime_ns
    except (OSError, ValueError):  # ValueError inclui UnicodeDecodeError de sidecar corrompido
        return None


def _read_sidecar(target_path: str) -> Optional[str]:
    """Compat: só o digest do sidecar, ou None."""
    rec = _read_sidecar_record(target_path)
    return rec[0] if rec else None


def _write_sidecar(target_path: str, digest: str) -> None:
    """Grava digest + size + mtime_ns (fast-path na próxima validação)."""
    try:
        st = os.stat(target_path)
        payload = f"{digest} {st.st_size} {st.st_mtime_ns}\n"
    except OSError:
        payload = f"{digest}\n"
    with open(_sidecar_path(target_path), "w", encoding="utf-8") as f:
        f.write(payload)


def _looks_like_html(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(256).lstrip().lower()
        return head.startswith(b"<!doctype") or head.startswith(b"<html")
    except OSError:
        return False


def _is_valid_cached(key: str, path: str) -> bool:
    if not os.path.isfile(path):
        return False
    try:
        st = os.stat(path)
    except OSError:
        return False
    size = st.st_size
    pins = _pins()
    min_size = pins.MIN_SIZES.get(key, 1)
    # Para pits, exigir tamanho exato
    if key in ("pit_facebook", "pit_no_facebook") and size != min_size:
        return False
    if size < min_size:
        return False
    if _looks_like_html(path):
        return False

    pinned = pins.PINNED_SHA256.get(key)
    if not pinned:
        # Todos os artefatos oficiais devem ter pin; recusar aceitar sem pin.
        return False
    return digest_ok(path, pinned)


def digest_ok(path: str, expected: str) -> bool:
    """True se o arquivo tem este SHA-256; o sidecar evita reler o que não mudou."""
    pinned_l = expected.lower()
    try:
        st = os.stat(path)
    except OSError:
        return False
    size = st.st_size

    # Fast-path: sidecar completo com digest==pin e size/mtime intactos.
    rec = _read_sidecar_record(path)
    if (
        rec
        and rec[1] is not None
        and rec[2] is not None
        and rec[0] == pinned_l
        and rec[1] == size
        and rec[2] == st.st_mtime_ns
    ):
        return True

    digest = _sha256_file(path)
    if digest != pinned_l:
        return False

    # Sidecar antigo/stale: reescrever; se digest diverge do arquivo, inválido.
    if rec and rec[0] != digest:
        return False
    _write_sidecar(path, digest)
    return True


_DOWNLOAD_CHUNK = 1024 * 1024  # 1 MiB — progresso sem abrandar I/O
# O maior pacote pinado tem ~30 MB; o teto impede que um servidor ou redirect
# hostil encha o disco antes de o SHA-256 rejeitar o arquivo.
_MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024


class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    """Recusa qualquer salto de redirecionamento que não seja HTTPS."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        if urllib.parse.urlsplit(newurl).scheme.lower() != "https":
            raise ValueError("O download foi redirecionado para um endereço sem HTTPS.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_url(req: urllib.request.Request, timeout: int):
    """Único ponto de rede dos downloads fixos (os testes o substituem)."""
    opener = urllib.request.build_opener(_HttpsOnlyRedirect())
    # URLs vêm exclusivamente de URLS (constantes); não há input do usuário.
    return opener.open(req, timeout=timeout)  # nosec B310  # nosemgrep: dynamic-urllib-use-detected


def download_url(url: str, target_path: str, log_callback=None) -> None:
    """Baixa URL HTTPS (em todos os saltos) para target_path; cancelável a cada bloco."""
    if not url.startswith("https://"):
        raise ValueError(f"Apenas HTTPS é permitido: {url}")
    from core.progress import ProgressTracker, check_cancelled

    check_cancelled()
    emit_log(log_callback, f"Baixando de {url}...")
    headers = {"User-Agent": USER_AGENT}
    req = urllib.request.Request(url, headers=headers)
    # Nome por processo: duas instâncias do app não escrevem no mesmo .partial.
    tmp_path = f"{target_path}.{os.getpid()}.partial"

    tracker = ProgressTracker("cache_download", label="Baixando…")
    try:
        with _open_url(req, 120) as resp, open(tmp_path, "wb") as out:
            total_hdr = resp.headers.get("Content-Length")
            if total_hdr:
                try:
                    tracker.set_totals(bytes=max(0, int(total_hdr)))
                except (TypeError, ValueError):
                    pass
            tracker.tick(force=True)
            written = 0
            while True:
                check_cancelled()
                chunk = resp.read(_DOWNLOAD_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if written > _MAX_DOWNLOAD_BYTES:
                    raise RuntimeError("Download excede o tamanho máximo permitido.")
                out.write(chunk)
                tracker.add_bytes(len(chunk))
                tracker.tick()
            out.flush()
            os.fsync(out.fileno())
        # read() devolve menos bytes sem erro quando a conexão cai no meio.
        if total_hdr and str(total_hdr).isdigit() and int(total_hdr) != written:
            raise RuntimeError("Download interrompido antes do fim.")
        os.replace(tmp_path, target_path)
        tracker.finish("Download concluído")
    except BaseException:
        # Inclui OperationCancelled: o .partial nunca fica para trás.
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


_PIN_LOCKS_GUARD = threading.Lock()
_PIN_LOCKS: dict[str, threading.Lock] = {}


def _pin_lock(key: str) -> threading.Lock:
    with _PIN_LOCKS_GUARD:
        return _PIN_LOCKS.setdefault(key, threading.Lock())


def _refuse_explicit(key: str) -> None:
    if key in EXPLICIT_ONLY_KEYS:
        raise ValueError(f"'{key}' só pode ser baixado por ação explícita do usuário.")


def active_artifacts(
    keys: Sequence[str], log_callback=None, channel: Optional[str] = None
) -> dict[str, dict[str, Any]]:
    """
    {chave: {path, sha256, tag, source}} de UMA resolução: caminho, hash e versão
    combinam entre si, e chaves do mesmo grupo vêm sempre da mesma release.

    ``channel`` força "latest" ou "verified" e ignora a preferência do usuário.
    """
    from core import latest

    for key in keys:
        _refuse_explicit(key)
    out: dict[str, dict[str, Any]] = {}
    pin_source: dict[tuple[str, ...], Optional[str]] = {}
    for key in keys:
        if key in out:
            continue
        group = latest.group_keys(key) if latest.is_latest_key(key) else (key,)
        if group not in pin_source:
            res = latest.resolve(key, log_callback, channel)
            pin_source[group] = "latest" if res.pin_is_latest else "pinned"
            if res.artifacts:
                pin_source[group] = None
                out.update({k: a._asdict() for k, a in res.artifacts.items() if k in keys})
        source = pin_source[group]
        if source is not None:
            pins = _pins()
            out[key] = {
                "path": ensure_pinned(key, log_callback),
                "sha256": pins.PINNED_SHA256[key].lower(),
                "tag": (pins.PIN_META.get(key) or {}).get("tag"),
                "source": source,
            }
    return out


def active_artifact(
    key: str, log_callback=None, channel: Optional[str] = None
) -> dict[str, Any]:
    """{path, sha256, tag, source} do artefato, baixando se preciso."""
    return active_artifacts((key,), log_callback, channel)[key]


def current_version(key: str) -> dict[str, Any]:
    """{tag, sha256, source} do que seria usado agora, sem rede e sem baixar."""
    from core import latest

    return latest.current_version(key)


def ensure_cached(key: str, log_callback=None) -> str:
    """
    Garante que o artefato `key` esteja no cache local e íntegro e devolve o caminho.
    A versão segue a política da chave (core.latest); quem precisa do hash ou da
    versão usa active_artifact(), para não resolver duas vezes.
    """
    return active_artifact(key, log_callback)["path"]


def ensure_explicit(key: str, log_callback=None) -> str:
    """Baixa uma chave de EXPLICIT_ONLY_KEYS, depois da confirmação do usuário."""
    if key not in EXPLICIT_ONLY_KEYS:
        raise ValueError(f"'{key}' não é um download de ação explícita.")
    with _pin_lock(key):
        return _ensure_pinned(key, log_callback)


def ensure_pinned(key: str, log_callback=None) -> str:
    """Sempre a versão do pin, qualquer que seja o canal escolhido."""
    _refuse_explicit(key)
    with _pin_lock(key):
        return _ensure_pinned(key, log_callback)


def _ensure_pinned(key: str, log_callback=None) -> str:
    """Invalida e rebaixa se o arquivo estiver vazio, for HTML ou falhar no pin."""
    ensure_cache_dir()
    pins = _pins()
    filename = pins.FILENAMES.get(key)
    if not filename:
        raise ValueError(f"Arquivo de cache desconhecido para a chave: {key}")
    target_path = os.path.join(CACHE_DIR, filename)

    pinned = pins.PINNED_SHA256.get(key)
    if not pinned:
        raise ValueError(
            f"Sem pin SHA-256 para '{key}'. Atualize PINNED_SHA256 via tools/update_pins.py."
        )

    if _is_valid_cached(key, target_path):
        return target_path

    # Cache inválido → remover e baixar de novo
    for p in (target_path, _sidecar_path(target_path)):
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass

    urls = urls_for(key)
    if not urls:
        raise ValueError(f"URL desconhecida para a chave: {key}")

    emit_log(
        log_callback,
        f"Baixando componente {key} ({len(urls)} fonte(s) disponível(is))...",
    )
    from core.progress import OperationCancelled

    last_error: Optional[Exception] = None
    for idx, url in enumerate(urls):
        if len(urls) > 1:
            emit_log(log_callback, f"Tentativa {idx + 1}/{len(urls)}…")
        try:
            download_url(url, target_path, log_callback)
        except OperationCancelled:
            raise  # cancelar não é falha da fonte: não tenta o próximo espelho
        except Exception as e:
            last_error = e
            emit_log(log_callback, f"Falha na fonte {idx + 1}: {e}")
            continue

        if not os.path.isfile(target_path) or os.path.getsize(target_path) < pins.MIN_SIZES.get(
            key, 1
        ):
            last_error = RuntimeError(
                f"Download de {key} falhou: arquivo vazio ou muito pequeno."
            )
            try:
                os.remove(target_path)
            except OSError:
                pass
            continue
        if _looks_like_html(target_path):
            try:
                os.remove(target_path)
            except OSError:
                pass
            last_error = RuntimeError(
                f"Download de {key} retornou HTML (possível erro 404/rate-limit)."
            )
            continue

        digest = _sha256_file(target_path)
        if digest != pinned.lower():
            try:
                os.remove(target_path)
            except OSError:
                pass
            last_error = RuntimeError(
                f"Integridade de {key} falhou (SHA-256 diferente do esperado)."
            )
            emit_log(log_callback, str(last_error))
            continue

        _write_sidecar(target_path, digest)
        emit_log(
            log_callback,
            f"✅ {key} baixado com sucesso ({os.path.getsize(target_path)} bytes).",
        )
        return target_path

    if last_error is not None:
        raise RuntimeError(
            f"Não foi possível baixar {key}: a fonte está fora do ar, a internet caiu ou o "
            "arquivo publicado não é mais o conferido pelo app."
        ) from last_error
    raise RuntimeError(f"Download de {key} falhou sem fontes válidas.")
