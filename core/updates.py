"""Verificação e instalação de updates do ecossistema DSPico (LNH-team)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
from typing import Any, Callable, Optional

from core.cache import (
    CACHE_DIR,
    DSPICO_EMU_CACHE_KEYS,
    DSPICO_ENHANCED_CACHE_KEYS,
    PINNED_SHA256,
    PIN_META,
    active_artifact,
    ensure_pinned,
)
from core import latest as _latest
from core.disks import is_safe_mount_path
from core.dspico import (
    _extract_zip_safe,
    _find_file,
    _find_dir,
    _stage_file_with_bak,
    _stage_tree_with_baks,
    dspico_markers_ok,
    flash_dspico_firmware,
    is_rp2_volume,
)
from core.logging_util import emit_log
from core.privacy import redact_text
from core.sdio import UndoStack, sync_volume
from core.dspico_emulators import _makedirs_undo
from core.twilight import _cleanup_baks

LogFn = Callable[[str], None]

from core.upstreams import UPSTREAMS, lock_entry

# Fontes oficiais (core/upstreams.py). Os forks Enhanced (rasalopa) só entram
# quando o usuário escolhe a variante "enhanced".
ENHANCED_REPO = UPSTREAMS["pico_launcher_enhanced"]["repo"]
ENHANCED_LOADER_REPO = UPSTREAMS["pico_loader_enhanced"]["repo"]
PICODEX_REPO = UPSTREAMS["picodex"]["repo"]
ENHANCED_DISCLAIMER = (
    "Fork não oficial do Pico Launcher/Loader, mantido por rasalopa (licença Zlib). "
    "Não é suportado pelo LNH team: problemas com esta variante devem ser reportados em "
    "github.com/rasalopa/pico-launcher-enhanced/issues. O Loader Enhanced é só para o DSPico."
)

_COMPONENTS: dict[str, dict[str, Any]] = {
    "pico-launcher": {
        "repo": UPSTREAMS["pico_launcher"]["repo"],
        "cache_key": "pico_launcher",
        "variants": {
            "enhanced": {
                "repo": ENHANCED_REPO,
                "cache_key": "pico_launcher_enhanced",
                "asset_prefix": "Pico_Launcher_Enhanced",
                "label": "Pico Launcher Enhanced",
                "summary": (
                    "Favoritos, jogos concluídos, estatísticas e tempo de jogo, recentes, "
                    "jogo aleatório, capturas de tela (START), slots de save, fundos noturnos."
                ),
            }
        },
    },
    "pico-loader": {
        "repo": UPSTREAMS["pico_loader"]["repo"],
        "cache_key": "pico_loader_dspico",
        "variants": {
            "enhanced": {
                "repo": ENHANCED_LOADER_REPO,
                "cache_key": "pico_loader_enhanced_dspico",
                "asset_prefix": "Pico_Loader_Enhanced_v",
                "label": "Pico Loader Enhanced",
                "summary": (
                    "Volta ao launcher de dentro do jogo (L + R + Direita + Select) e conta o "
                    "tempo de jogo. Só DSPico; jogos DSi-enhanced/modo DSi ainda sem saída."
                ),
            }
        },
    },
    "picodex": {
        "repo": PICODEX_REPO,
        "cache_key": None,
        "kind": "data",
    },
    "dspico-firmware": {
        "repo": "LNH-team/dspico-firmware",
        "cache_key": "dspico_firmware_uf2",
    },
    "dspico-usb-examples": {
        "repo": "LNH-team/dspico-usb-examples",
        "cache_key": "dspico_mass_storage",
    },
}

def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_allowed_url(url: str) -> bool:
    return _latest.is_allowed_url(url)


VERIFIED_REFUSAL = (
    "O canal de downloads está em «Só versões conferidas». Use a versão fixada "
    "ou troque o canal em Configurações."
)


def _github_latest_release(repo: str, force: bool = False) -> dict[str, Any]:
    release = _latest.fetch_release(repo, force)
    if release is None:
        raise RuntimeError("Nenhuma versão estável publicada.")
    return release


def _component_meta(component: str) -> dict[str, Any]:
    meta = _COMPONENTS.get((component or "").strip().lower())
    if not meta:
        raise ValueError("Componente desconhecido.")
    return meta


def _variant_meta(component: str, variant: str) -> dict[str, Any]:
    """Meta da variante: 'official' devolve o próprio componente."""
    meta = _component_meta(component)
    v = (variant or "official").strip().lower()
    if v == "official":
        return meta
    vm = (meta.get("variants") or {}).get(v)
    if not vm:
        raise ValueError("Variante desconhecida para este componente.")
    if vm["cache_key"] not in DSPICO_ENHANCED_CACHE_KEYS:
        raise ValueError("Variante sem pin aprovado.")
    return vm


def _variant_asset_from_release(vm: dict[str, Any], release: dict[str, Any]) -> Optional[dict[str, Any]]:
    prefix = str(vm.get("asset_prefix") or "").lower()
    for item in release.get("assets") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").lower()
        if prefix and name.startswith(prefix) and name.endswith(".zip"):
            return item
    return None


def _pinned_version(component: str) -> str:
    cache_key = _component_meta(component).get("cache_key")
    pin = PIN_META.get(cache_key) if isinstance(cache_key, str) else None
    return str((pin or {}).get("tag") or "").strip() or "unknown"


def _detect_installed_version(mount_path: str, component: str) -> str:
    """Versão do mass-storage.nds no cartão, pelo pin ou pelas versões já validadas."""
    if component != "dspico-usb-examples":
        return "unknown"
    target = os.path.join(mount_path, "Games", "mass-storage.nds")
    try:
        current = _sha256_file(target)
    except OSError:
        return "unknown"
    key = "dspico_mass_storage"
    if current == PINNED_SHA256[key].lower():
        return PIN_META[key]["tag"]
    return next(
        (tag for tag, e in _latest.ledger(key).items() if e["sha256"] == current), "unknown"
    )


def _validate_mount_for_sd_writes(mount_path: str) -> None:
    if not isinstance(mount_path, str) or not mount_path.strip():
        raise RuntimeError("Caminho do cartão inválido.")
    if not is_safe_mount_path(mount_path):
        raise RuntimeError("Unidade não reconhecida como volume removível/USB/SD.")


def _finish_card_update(
    mount_path: str, expected: list[str], had_markers: bool, baks: list[str]
) -> None:
    """Confere o cartão e só então apaga os ``.bak_install``; em falha, levanta erro."""
    sync_volume(mount_path)
    missing = [
        os.path.basename(rel)
        for rel in expected
        if not os.path.isfile(os.path.join(mount_path, rel))
    ]
    if missing:
        raise RuntimeError(
            "Validação pós-atualização falhou: faltam no cartão " + ", ".join(missing) + "."
        )
    # Um cartão que já não tinha o pacote completo pode receber só um componente.
    if had_markers and not dspico_markers_ok(mount_path):
        raise RuntimeError("Validação pós-atualização falhou (markers DSPico).")
    _cleanup_baks(baks)


def _install_launcher_from_zip(mount_path: str, zip_path: str, log: LogFn) -> dict[str, Any]:
    _validate_mount_for_sd_writes(mount_path)
    extracted = _extract_zip_safe(
        zip_path,
        os.path.join(CACHE_DIR, "Update_Pico_Launcher"),
        log,
    )
    launcher_nds = _find_file(extracted, ("LAUNCHER.nds", "_picoboot.nds"))
    pico_src = _find_dir(extracted, "_pico")
    if not launcher_nds or not pico_src:
        raise RuntimeError("Pacote do Pico Launcher incompleto.")

    had_markers = dspico_markers_ok(mount_path)
    undo = UndoStack()
    baks: list[str] = []
    try:
        _stage_file_with_bak(
            undo, launcher_nds, os.path.join(mount_path, "_picoboot.nds"), baks, log
        )
        _stage_tree_with_baks(
            undo, pico_src, os.path.join(mount_path, "_pico"), baks, log
        )
        _finish_card_update(mount_path, ["_picoboot.nds"], had_markers, baks)
        return {"success": True, "message": "Launcher instalado no cartão (/_picoboot.nds)."}
    except Exception as e:
        raise undo.rollback_error(e, log, mount_path=mount_path)


def _install_loader_from_zip(
    mount_path: str, zip_path: str, log: LogFn, *, binaries_only: bool = False
) -> dict[str, Any]:
    """Instala o loader. ``binaries_only`` (Loader Enhanced): só picoLoader7/9.bin,
    mantendo aplist/savelist/patchlist do loader oficial já no cartão."""
    _validate_mount_for_sd_writes(mount_path)
    extracted = _extract_zip_safe(
        zip_path,
        os.path.join(CACHE_DIR, "Update_Pico_Loader_Enhanced" if binaries_only else "Update_Pico_Loader"),
        log,
    )
    loader7 = _find_file(extracted, ("picoLoader7.bin",))
    loader9 = _find_file(extracted, ("picoLoader9.bin", "picoLoader9_DSPICO.bin"))
    aplist = _find_file(extracted, ("aplist.bin",))
    savelist = _find_file(extracted, ("savelist.bin",))
    patchlist = _find_file(extracted, ("patchlist.bin",))
    if not loader7 or not loader9 or (not binaries_only and (not aplist or not savelist)):
        raise RuntimeError("Pacote do Pico Loader incompleto.")

    dst_pico = os.path.join(mount_path, "_pico")
    if binaries_only:
        missing = [n for n in ("aplist.bin", "savelist.bin") if not os.path.isfile(os.path.join(dst_pico, n))]
        if missing:
            raise RuntimeError(
                "O Loader Enhanced usa as listas do Pico Loader oficial, que faltam no cartão ("
                + ", ".join(missing)
                + "). Instale primeiro o Pico Loader oficial."
            )
    plan = [(loader7, "picoLoader7.bin"), (loader9, "picoLoader9.bin")]
    if not binaries_only:
        plan += [(aplist, "aplist.bin"), (savelist, "savelist.bin")]
        if patchlist:
            # Sem isto o patchlist.bin ficava de outra release e o cartão
            # passava a ter arquivos do loader de versões misturadas.
            plan.append((patchlist, "patchlist.bin"))
    had_markers = dspico_markers_ok(mount_path)
    undo = UndoStack()
    baks: list[str] = []
    try:
        _makedirs_undo(dst_pico, undo)
        for src, name in plan:
            _stage_file_with_bak(undo, src, os.path.join(dst_pico, name), baks, log)
        _finish_card_update(
            mount_path, [os.path.join("_pico", n) for _s, n in plan], had_markers, baks
        )
        label = "Pico Loader Enhanced" if binaries_only else "Pico Loader"
        return {"success": True, "message": f"{label} instalado no cartão."}
    except Exception as e:
        raise undo.rollback_error(e, log, mount_path=mount_path)


def _install_usb_examples_asset(mount_path: str, asset_path: str, log: LogFn) -> dict[str, Any]:
    _validate_mount_for_sd_writes(mount_path)
    dst_dir = os.path.join(mount_path, "Games")
    dst = os.path.join(dst_dir, "mass-storage.nds")
    undo = UndoStack()
    baks: list[str] = []
    try:
        _makedirs_undo(dst_dir, undo)
        _stage_file_with_bak(undo, asset_path, dst, baks, log)
        _finish_card_update(
            mount_path, [os.path.join("Games", "mass-storage.nds")], False, baks
        )
        return {
            "success": True,
            "message": "Apps USB instalados (Games/mass-storage.nds).",
        }
    except Exception as e:
        raise undo.rollback_error(e, log, mount_path=mount_path)


def _install_firmware(mount_path: str, channel: str, log: LogFn) -> dict[str, Any]:
    if channel == "pinned":
        if is_rp2_volume(mount_path):
            ok, msg = flash_dspico_firmware(mount_path, log)
            return {"success": bool(ok), "message": msg, "flashed": bool(ok)}
        return {
            "success": True,
            "message": (
                "Firmware não é gravado automaticamente no cartão SD. "
                "Use o volume RPI-RP2 (BOOTSEL) para flash."
            ),
            "flashed": False,
        }

    # Um UF2 errado inutiliza o cartucho: firmware só do cache com SHA-256 pinado
    # (dspico_firmware_uf2_ready), nunca do canal latest sem pin.
    raise RuntimeError(
        "Firmware só pelo canal pinado (SHA-256 verificado). "
        "Versões mais novas: https://github.com/LNH-team/dspico-firmware/releases"
    )


def _installed_variant_info(mount_path: str, name: str) -> dict[str, Any]:
    """Variante/versão instalada no cartão, identificada pelo RouteDex (offline)."""
    try:
        from core.routedex import identify_launcher, identify_loader

        if name == "pico-launcher":
            info = identify_launcher(mount_path)
            return {"variant": info.get("variant"), "version": info.get("version")}
        if name == "pico-loader":
            info = identify_loader(mount_path)
            if info.get("variant") == "enhanced":
                return {"variant": "enhanced", "version": info.get("enhanced_version")}
            cands = info.get("candidates") or []
            return {"variant": info.get("variant"), "version": cands[-1] if cands else None}
    except Exception:
        pass
    return {"variant": None, "version": None}


def _variant_version_label(asset_name: Any, tag: Any) -> str:
    """Versão legível da variante: a do zip (Loader Enhanced v1.0.1) ou a da tag sem prefixo."""
    m = re.search(r"_v(\d+(?:\.\d+)+)\.zip$", str(asset_name or ""))
    if m:
        return "v" + m.group(1)
    t = str(tag or "").strip()
    if t.startswith("enhanced-"):
        t = t[len("enhanced-") :]
    return t or "unknown"


def _variants_payload(
    name: str, meta: dict[str, Any], log: LogFn, verified: bool = False
) -> list[dict[str, Any]]:
    out = []
    for vid, vm in (meta.get("variants") or {}).items():
        pin = PIN_META.get(vm["cache_key"]) or {}
        latest = "unknown"
        err = None
        if not verified:
            try:
                release = _github_latest_release(vm["repo"])
                asset = _variant_asset_from_release(vm, release)
                if asset:
                    latest = _variant_version_label(asset.get("name"), release.get("tag_name"))
            except Exception as e:
                err = redact_text(e)
                log(f"⚠️ {name} ({vid}): falha ao consultar latest: {err}")
        item = {
            "id": vid,
            "label": vm["label"],
            "summary": vm["summary"],
            "pinned_version": _variant_version_label(pin.get("asset"), pin.get("tag")),
            "latest_version": latest,
            "can_install_pinned": bool(PINNED_SHA256.get(vm["cache_key"])),
            "can_install_latest": (
                not verified and latest not in {"", "unknown"} and err is None
            ),
            "release_url": f"https://github.com/{vm['repo']}/releases",
            "issues_url": f"https://github.com/{vm['repo']}/issues",
            "disclaimer": ENHANCED_DISCLAIMER,
            "recommended": True,
        }
        if err:
            item["latest_error"] = err
        out.append(item)
    return out


def check_dspico_updates(mount_path: str, log_callback=None) -> dict[str, Any]:
    """Verifica versões instaladas/pinadas/latest dos componentes DSPico e variantes."""
    log = lambda msg: emit_log(log_callback, msg)
    components: dict[str, Any] = {}
    try:
        verified = _latest.channel() == "verified"
        for name, meta in _COMPONENTS.items():
            if meta.get("kind") == "data":
                components[name] = _picodex_status(log, verified)
                continue
            pinned_version = _pinned_version(name)
            installed = _installed_variant_info(mount_path, name)
            installed_version = installed.get("version") or _detect_installed_version(mount_path, name)
            latest_version = "unknown"
            latest_error = None
            if not verified:
                try:
                    release = _github_latest_release(meta["repo"])
                    tag = release.get("tag_name")
                    latest_version = (
                        str(tag).strip() if isinstance(tag, str) and tag.strip() else "unknown"
                    )
                except Exception as e:
                    latest_error = redact_text(e)
                    log(f"⚠️ {name}: falha ao consultar latest: {latest_error}")

            has_pin = bool(_component_meta(name).get("cache_key")) or name == "dspico-firmware"
            can_latest = (
                latest_version not in {"", "unknown", None}
                and (latest_error is None)
                and name != "dspico-firmware"
            )
            item = {
                "id": name,
                "label": name,
                "installed_version": installed_version or "unknown",
                "installed_variant": installed.get("variant"),
                "pinned_version": pinned_version,
                "latest_version": latest_version,
                "can_install_pinned": has_pin and name != "dspico-firmware",
                "can_install_latest": bool(can_latest),
                "release_url": f"https://github.com/{meta['repo']}/releases",
                "variants": _variants_payload(name, meta, log, verified),
            }
            if latest_error:
                item["latest_error"] = latest_error
            components[name] = item

        emu_summary = {
            "total_keys": len(DSPICO_EMU_CACHE_KEYS),
            "pinned_keys": sum(1 for k in DSPICO_EMU_CACHE_KEYS if PINNED_SHA256.get(k)),
        }
        ordered = [components[k] for k in _COMPONENTS.keys() if k in components]
        return {
            "success": True,
            "components": ordered,
            "components_by_id": components,
            "emulator_pins": emu_summary,
            "download_channel": "verified" if verified else "latest",
        }
    except Exception as e:
        return {"success": False, "error": redact_text(e), "components": components}


def install_dspico_component(
    mount_path: str,
    component: str,
    channel: str,
    log_callback=None,
    variant: str = "official",
) -> dict[str, Any]:
    """Instala/atualiza um componente DSPico: ``pinned`` usa a versão do pin e
    ``latest`` a mais recente que passar na conferência (core.latest).

    ``variant``: "official" (LNH-team, padrão) ou "enhanced" (rasalopa, opt-in;
    só pico-launcher e pico-loader).
    """
    log = lambda msg: emit_log(log_callback, msg)
    try:
        comp = (component or "").strip().lower()
        ch = (channel or "").strip().lower()
        var = (variant or "official").strip().lower()
        if ch not in {"pinned", "latest"}:
            raise ValueError("Canal inválido (use pinned ou latest).")
        # O manifesto da PicoDex só existe na versão mais recente, então vale como "latest".
        if _latest.channel() == "verified" and (ch == "latest" or comp == "picodex"):
            raise ValueError(VERIFIED_REFUSAL)
        _component_meta(comp)
        vm = _variant_meta(comp, var)
        enhanced = var != "official"

        if comp == "dspico-firmware":
            return _install_firmware(mount_path, ch, log)
        if comp == "picodex":
            return _install_picodex_data(log)

        if enhanced:
            log(f"⚠️ {vm['label']}: {ENHANCED_DISCLAIMER}")
        cache_key = vm["cache_key"]
        if ch == "pinned":
            pkg, tag = ensure_pinned(cache_key, log_callback), PIN_META[cache_key]["tag"]
        else:
            # Se a publicada não servir, vem a última validada ou o pin, com o motivo no log.
            artifact = active_artifact(cache_key, log_callback, channel="latest")
            pkg, tag = artifact["path"], artifact["tag"]

        if comp == "pico-launcher":
            res = _install_launcher_from_zip(mount_path, pkg, log)
        elif comp == "pico-loader":
            res = _install_loader_from_zip(mount_path, pkg, log, binaries_only=enhanced)
        elif comp == "dspico-usb-examples":
            res = _install_usb_examples_asset(mount_path, pkg, log)
        else:
            raise RuntimeError("Componente não suportado.")
        res["message"] = f"{res['message']} Versão {tag}."
        res["variant"] = var
        return res
    except Exception as e:
        return {"success": False, "error": redact_text(e)}


# --------------------------------------------------------------------------- #
# PicoDex: dados que o RouteDex segue (manifesto do Pico Loader)
# --------------------------------------------------------------------------- #

_PICODEX_LOADER_FILE = "src/data/loaderReleases.json"


def _picodex_status(log: LogFn, verified: bool = False) -> dict[str, Any]:
    from core.routedex import load_picodex_loader_manifest

    manifest = load_picodex_loader_manifest()
    in_use = manifest.get("_picodex_tag") or "unknown"
    try:
        pinned = lock_entry("picodex").get("tag") or "unknown"
    except (OSError, ValueError, KeyError):
        pinned = "unknown"
    latest, err = "unknown", None
    if not verified:
        try:
            tag = _github_latest_release(PICODEX_REPO).get("tag_name")
            latest = str(tag).strip() if isinstance(tag, str) and tag.strip() else "unknown"
        except Exception as e:
            err = redact_text(e)
            log(f"⚠️ picodex: falha ao consultar latest: {err}")
    item = {
        "id": "picodex",
        "label": "PicoDex (dados do RouteDex)",
        "installed_version": in_use,
        "installed_variant": None,
        "pinned_version": pinned,
        "latest_version": latest,
        "can_install_pinned": False,
        "can_install_latest": (
            not verified and latest not in {"unknown", ""} and latest != in_use and err is None
        ),
        "release_url": f"https://github.com/{PICODEX_REPO}/releases",
        "note": "Manifesto de versões do Pico Loader usado pela Saúde do cartão; não grava no microSD.",
        "variants": [],
    }
    if err:
        item["latest_error"] = err
    return item


def _install_picodex_data(log: LogFn) -> dict[str, Any]:
    """Baixa o loaderReleases.json da release mais recente da PicoDex para o cache local."""
    import base64

    from core.routedex import PICODEX_USER_DIR, load_picodex_loader_manifest, reset_picodex_cache, validate_picodex_loader_manifest

    release = _github_latest_release(PICODEX_REPO)
    tag = str(release.get("tag_name") or "").strip()
    if not tag or "/" in tag or ".." in tag:
        raise RuntimeError("Release da PicoDex sem tag válida.")
    url = f"https://api.github.com/repos/{PICODEX_REPO}/contents/{_PICODEX_LOADER_FILE}?ref={urllib.parse.quote(tag)}"
    obj = _latest.api_get_json(url)
    if obj.get("encoding") != "base64":
        raise RuntimeError("Resposta inesperada da API do GitHub (PicoDex).")
    raw = base64.b64decode(obj.get("content") or "")
    if len(raw) > 4 * 1024 * 1024:
        raise RuntimeError("Manifesto da PicoDex grande demais.")
    data = validate_picodex_loader_manifest(json.loads(raw.decode("utf-8")))
    current = load_picodex_loader_manifest()
    if len(data["releases"]) < len(current.get("releases") or []):
        raise RuntimeError("O manifesto da PicoDex baixado tem menos releases do que o atual; mantido o atual.")
    os.makedirs(PICODEX_USER_DIR, exist_ok=True)
    for name, payload in (
        ("loaderReleases.json", raw),
        ("meta.json", json.dumps({"tag": tag, "sha256": hashlib.sha256(raw).hexdigest(), "fetched_at": time.time()}).encode()),
    ):
        dst = os.path.join(PICODEX_USER_DIR, name)
        tmp = dst + ".partial"
        with open(tmp, "wb") as f:
            f.write(payload)
        os.replace(tmp, dst)
    reset_picodex_cache()
    log(f"PicoDex {tag}: manifesto do Pico Loader atualizado ({len(data['releases'])} releases).")
    return {"success": True, "message": f"Dados da PicoDex atualizados para {tag}.", "variant": "official"}
