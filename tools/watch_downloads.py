#!/usr/bin/env python3
"""Relatório semanal dos downloads do app: o que mudou desde os pins.

    python tools/watch_downloads.py [--output relatorio.md]

Só lê. Para as chaves que seguem a versão mais recente (core/latest.py), mostra pin de
reserva atrasado, asset que mudou de nome e release sem digest. Para as chaves fixas,
baixa o arquivo, confere o SHA-256 e avisa quando o projeto publica versão nova. Pins
fixos nunca mudam aqui: a troca exige conferência manual (AGENTS.md, Downloads).

Sai 0 com ou sem achados; o arquivo de saída só é criado quando há algo a relatar.
Usa GITHUB_TOKEN se definido.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.cache import PIN_META, PINNED_SHA256, urls_for  # noqa: E402
from core.latest import SPECS, compare_tags, parse_digest  # noqa: E402

# Fontes oficiais sem arquivo pinado em PIN_META: o firmware do DSPico (sem .uf2 oficial
# publicado) e os dados da PicoDex (versão no lock de core/upstreams.py).
EXTRA_REPOS = ("LNH-team/dspico-firmware", "rasalopa/picodex")

_TIMEOUT = 120
_MAX_WATCH_BYTES = 512 * 1024 * 1024


class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    """Recusa qualquer redirecionamento que saia de HTTPS."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        if urllib.parse.urlsplit(newurl).scheme.lower() != "https":
            raise ValueError("o redirecionamento saiu de https")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, headers: dict[str, str] | None = None, token: str | None = None):
    if not url.startswith("https://"):
        raise ValueError("apenas https é permitido")
    req = urllib.request.Request(url, headers={"User-Agent": "Route1Studio-watch", **(headers or {})})
    if token:
        # Não segue o redirecionamento: o token nunca sai de api.github.com.
        req.add_unredirected_header("Authorization", f"Bearer {token}")
    opener = urllib.request.build_opener(_HttpsOnlyRedirect())
    return opener.open(req, timeout=_TIMEOUT)  # nosec B310


def _safe(text: object, limit: int = 64) -> str:
    """Texto de terceiros (tag de release) sem nada que vire menção ou marcação no Markdown."""
    return re.sub(r"[^A-Za-z0-9._+-]", "?", str(text))[:limit]


def latest_release(repo: str) -> dict | None:
    """Release estável mais recente, ou None quando o repositório não tem nenhuma."""
    headers = {"Accept": "application/vnd.github+json"}
    try:
        with _open(
            f"https://api.github.com/repos/{repo}/releases/latest",
            headers,
            os.environ.get("GITHUB_TOKEN"),
        ) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    if not isinstance(data, dict):
        raise ValueError("resposta inesperada do GitHub")
    return data


def file_sha256(url: str) -> str:
    h = hashlib.sha256()
    read_bytes = 0
    with _open(url) as r:
        headers = getattr(r, "headers", None)
        total_hdr = headers.get("Content-Length") if headers is not None else None
        while chunk := r.read(1024 * 1024):
            read_bytes += len(chunk)
            if read_bytes > _MAX_WATCH_BYTES:
                raise ValueError("arquivo excede o limite de 512 MiB")
            h.update(chunk)
        if total_hdr and str(total_hdr).isdigit() and int(total_hdr) != read_bytes:
            raise ValueError("download truncado")
    return h.hexdigest()


def check_latest_key(key: str, release: dict | None) -> str | None:
    if release is None:
        return None
    raw_tag, pin = str(release.get("tag_name") or ""), PIN_META[key]["tag"]
    tag = _safe(raw_tag)
    names = {
        str(a.get("name")): a
        for a in release.get("assets") or []
        if re.fullmatch(SPECS[key].asset_re, str(a.get("name") or ""))
    }
    if raw_tag == pin:
        # Mesma tag: só o digest mostra se o arquivo foi trocado sem mudar o número.
        digest = parse_digest(next(iter(names.values())).get("digest")) if len(names) == 1 else None
        pinned = str(PINNED_SHA256.get(key) or "").lower()
        if digest and pinned and digest != pinned:
            return (
                f"o arquivo da versão `{tag}` foi trocado sem mudar o número da versão: "
                "o SHA-256 publicado não confere com o pin."
            )
        return None
    if len(names) != 1:
        return f"`{tag}` não traz um único arquivo com o nome esperado; o app fica na versão anterior."
    if not parse_digest(next(iter(names.values())).get("digest")):
        return f"`{tag}` não tem SHA-256 publicado; o app fica na versão anterior."
    order = compare_tags(raw_tag, pin)
    if order is None:
        return f"`{tag}` não tem ordem definida em relação ao pin `{pin}`."
    return f"pin de reserva em `{pin}`, publicada `{tag}`." if order > 0 else None


def check_pinned_key(key: str, release: dict | None, sha256=file_sha256) -> list[str]:
    out = []
    try:
        if sha256(urls_for(key)[0]) != PINNED_SHA256[key]:
            out.append("o arquivo publicado mudou e não confere mais com o pin.")
    except ValueError as e:
        out.append(f"download recusado ({_safe(e, 80)}).")
    except (OSError, http.client.HTTPException) as e:
        out.append(f"o endereço não respondeu ({type(e).__name__}).")
    tag = str((release or {}).get("tag_name") or "")
    pin = (PIN_META.get(key) or {}).get("tag")
    if tag and pin and compare_tags(tag, pin) != 0 and compare_tags(tag, pin) != -1:
        out.append(f"versão fixa em `{pin}`, publicada `{_safe(tag)}`. Exige conferência manual.")
    return out


def check_extra_sources(releases: dict[str, dict | None]) -> list[str]:
    """Achados do firmware LNH e da PicoDex. Só lê: o app nunca troca nada sozinho."""
    from core.cache import dspico_firmware_uf2_ready
    from core.upstreams import lock_entry

    out = []
    fw = releases.get("LNH-team/dspico-firmware")
    if fw and not dspico_firmware_uf2_ready():
        uf2 = [str(a.get("name")) for a in fw.get("assets") or [] if str(a.get("name")).lower().endswith(".uf2")]
        if uf2:
            out.append(
                f"- `dspico-firmware`: a versão `{_safe(fw.get('tag_name'))}` publica um .uf2 "
                f"(`{_safe(uf2[0], 80)}`), e o app ainda não tem pin para ele. Exige conferência manual."
            )
    dex = releases.get("rasalopa/picodex")
    if dex:
        raw_tag = str(dex.get("tag_name") or "")
        try:
            pin = str(lock_entry("picodex").get("tag") or "")
        except (OSError, ValueError, KeyError):
            pin = ""
        order = compare_tags(raw_tag, pin) if raw_tag and pin else None
        if raw_tag and pin and raw_tag != pin and order != -1 and order != 0:
            out.append(
                f"- `picodex`: lock em `{_safe(pin)}`, publicada `{_safe(raw_tag)}`. "
                "Rode `tools/sync_upstreams.py --check`."
            )
    return out


def build_report(fetch=latest_release, sha256=file_sha256) -> str:
    """Markdown com os achados, ou texto vazio se nada mudou."""
    releases: dict[str, dict | None] = {}
    failed: list[str] = []
    for repo in sorted({m["repo"] for m in PIN_META.values()} | set(EXTRA_REPOS)):
        try:
            releases[repo] = fetch(repo)
        except (OSError, ValueError, http.client.HTTPException) as e:
            failed.append(f"- `{repo}`: a consulta falhou ({type(e).__name__}).")
    moving, fixed = [], []
    for key in PINNED_SHA256:
        repo = (PIN_META.get(key) or {}).get("repo")
        if key in SPECS:
            text = check_latest_key(key, releases[repo]) if repo in releases else None
            moving += [f"- `{key}`: {text}"] if text else []
        else:
            fixed += [f"- `{key}`: {t}" for t in check_pinned_key(key, releases.get(repo), sha256)]
    parts = []
    for title, lines in (
        ("Seguem a versão mais recente", moving),
        ("Versão fixa", fixed),
        ("Fontes oficiais do DSPico", check_extra_sources(releases)),
        ("Não consultados", failed),
    ):
        if lines:
            parts.append(f"## {title}\n\n" + "\n".join(lines))
    return "\n\n".join(parts) + "\n" if parts else ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--output", help="grava o relatório neste arquivo, se houver achados")
    args = ap.parse_args()
    report = build_report()
    print(report or "Nada mudou desde os pins.")
    if report and args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
