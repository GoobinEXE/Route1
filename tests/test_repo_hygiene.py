"""Higiene do que vai para o GitHub público.

Falha se um arquivo versionado trouxer segredo, chave privada, e-mail pessoal,
caminho de home de uma pessoa real ou um tipo de arquivo que nunca deve ser
publicado (logs, chaves, certificados, dumps). Roda em todo CI; fora de um
checkout git (tarball de release) os testes são pulados.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path, PurePosixPath

import pytest

ROOT = Path(__file__).resolve().parent.parent
SELF = PurePosixPath("tests") / Path(__file__).name

# Nomes de usuário fictícios usados em testes e docs.
_FAKE_HOME_NAMES = {
    "x", "alice", "bob", "user", "username", "usuario", "you", "name", "nome",
    "example", "runner", "shared", "public", "<user>", "<usuario>", "...", "…",
}

_HOME_PATH = re.compile(
    r"(?:/Users/|/home/|\b[A-Za-z]:[\\/]{1,2}Users[\\/]{1,2})([^\s/\\\"'`<>)\]]+)"
)
_PRIVATE_KEY = re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY")
_TOKENS = {
    "GitHub token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "Slack token": re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    "OpenAI/Anthropic key": re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{32,}"),
}
_PERSONAL_EMAIL = re.compile(
    r"[A-Za-z0-9._%+-]+@(?:gmail|googlemail|hotmail|outlook|live|icloud|me|yahoo|"
    r"proton|protonmail|bol|uol|terra)\.(?:com|com\.br|me|net)\b",
    re.IGNORECASE,
)

_FORBIDDEN_SUFFIXES = {
    ".log", ".env", ".p12", ".pfx", ".pem", ".key", ".keychain", ".keychain-db",
    ".mobileprovision", ".provisionprofile", ".sqlite", ".sqlite3", ".db", ".dmg",
    ".r1partial", ".partial",
}
_FORBIDDEN_NAMES = {".ds_store", "nand.bin", ".env", "credentials.json", "secrets.json"}
_ALLOWED_BINARY_PREFIXES = ("nds/tests/fixtures/",)


def _tracked_files() -> list[str]:
    try:
        proc = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=ROOT,
            capture_output=True,
            timeout=30,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        pytest.skip("git indisponível ou fora de um checkout")
    files = [p for p in proc.stdout.decode("utf-8", "replace").split("\0") if p]
    if not files:
        pytest.skip("checkout sem arquivos versionados")
    return files


def _read_text(rel: str) -> str | None:
    path = ROOT / rel
    try:
        data = path.read_bytes()
    except OSError:
        return None  # removido na árvore de trabalho
    if b"\0" in data[:8192]:
        return None  # binário
    return data.decode("utf-8", "replace")


def test_no_forbidden_file_types_tracked():
    bad = []
    for rel in _tracked_files():
        p = PurePosixPath(rel)
        name = p.name.lower()
        if rel.startswith(_ALLOWED_BINARY_PREFIXES):
            continue
        if name in _FORBIDDEN_NAMES or p.suffix.lower() in _FORBIDDEN_SUFFIXES:
            bad.append(rel)
        elif name.endswith(".nds") or name.endswith(".elf"):
            bad.append(rel)
    assert not bad, f"arquivos que não devem ir para o GitHub: {bad}"


def test_no_secrets_or_personal_data_in_tracked_text():
    problems = []
    for rel in _tracked_files():
        if PurePosixPath(rel) == SELF:
            continue
        text = _read_text(rel)
        if text is None:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if _PRIVATE_KEY.search(line):
                problems.append(f"{rel}:{lineno}: chave privada")
            for label, rx in _TOKENS.items():
                if rx.search(line):
                    problems.append(f"{rel}:{lineno}: {label}")
            if _PERSONAL_EMAIL.search(line):
                problems.append(f"{rel}:{lineno}: e-mail pessoal")
            for m in _HOME_PATH.finditer(line):
                if m.group(1).lower() not in _FAKE_HOME_NAMES:
                    problems.append(f"{rel}:{lineno}: caminho de home de usuário real")
    # Só local e linha: o valor encontrado não entra na mensagem do CI.
    assert not problems, "dados sensíveis versionados:\n" + "\n".join(problems)


@pytest.mark.parametrize(
    "line",
    [
        "path = '/Users/" + "jdoe/Documents/rom.nds'",
        "C:\\\\Users\\\\" + "jdoe\\\\AppData",
        "-----BEGIN " + "OPENSSH PRIVATE KEY-----",
        "token = 'ghp_" + "a" * 36 + "'",
        "contato: alguem" + "@gmail.com",
    ],
)
def test_detectors_catch_known_leaks(line):
    hits = bool(_PRIVATE_KEY.search(line) or _PERSONAL_EMAIL.search(line))
    hits = hits or any(rx.search(line) for rx in _TOKENS.values())
    hits = hits or any(
        m.group(1).lower() not in _FAKE_HOME_NAMES for m in _HOME_PATH.finditer(line)
    )
    assert hits, line


@pytest.mark.parametrize("line", ["/Users/x/rom.nds", "/Users/alice/x", "@2x.png"])
def test_detectors_ignore_fixtures(line):
    assert not any(
        m.group(1).lower() not in _FAKE_HOME_NAMES for m in _HOME_PATH.finditer(line)
    )
    assert not _PERSONAL_EMAIL.search(line)
