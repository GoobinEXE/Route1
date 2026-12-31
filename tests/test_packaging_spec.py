"""Testes do packaging/RoutePico.spec sem importar o PyInstaller.

O spec é lido com ast. As partes puras (filtro de static/, coleta obrigatória e
opcional, chaves do Info.plist) são compiladas sozinhas, com um collect_all falso.

Também cobre as garantias de .github/workflows/release.yml (lido como texto, sem
PyYAML) e a fase package de tools/build_windows_release.sh, executada numa cópia
temporária com zip e ISCC falsos, sem tocar no repositório.
"""

from __future__ import annotations

import ast
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "packaging" / "RoutePico.spec"
BUILD_MACOS = ROOT / "tools" / "build_macos_release.sh"
BUILD_WINDOWS = ROOT / "tools" / "build_windows_release.sh"
RELEASE_YML = ROOT / ".github" / "workflows" / "release.yml"


def _spec_source() -> str:
    return SPEC_PATH.read_text(encoding="utf-8")


def _spec_tree() -> ast.Module:
    return ast.parse(_spec_source(), filename=str(SPEC_PATH))


def _node_name(node):
    if isinstance(node, ast.FunctionDef):
        return node.name
    if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
        return node.targets[0].id
    return None


def _load_functions(names, extra=None):
    """Compila só as definições (e constantes) pedidas do spec, sem executar o resto (que importa PyInstaller)."""
    defs = [node for node in _spec_tree().body if _node_name(node) in names]
    assert {_node_name(d) for d in defs} == set(names)
    ns = {"os": os, "importlib": importlib}
    ns.update(extra or {})
    module = ast.Module(body=defs, type_ignores=[])
    exec(compile(module, str(SPEC_PATH), "exec"), ns)
    return ns


def _info_plist() -> dict:
    for node in ast.walk(_spec_tree()):
        if isinstance(node, ast.keyword) and node.arg == "info_plist":
            assert isinstance(node.value, ast.Dict)
            plist = {}
            for key, value in zip(node.value.keys, node.value.values):
                if isinstance(key, ast.Constant) and isinstance(value, ast.Constant):
                    plist[key.value] = value.value
            return plist
    raise AssertionError("info_plist não encontrado no spec")


def _top_level_value(name: str):
    for node in _spec_tree().body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} não encontrado no spec")


def test_info_plist_declares_only_the_folders_the_app_uses():
    plist = _info_plist()
    assert plist["NSDesktopFolderUsageDescription"] == (
        "O Route 1 Studio salva na Mesa as cópias do cartão, da NAND e das capturas."
    )
    assert plist["NSDownloadsFolderUsageDescription"] == (
        "O Route 1 Studio procura na pasta Downloads os arquivos que você baixou: kernel do flashcard, cheats, capas e o backup da NAND."
    )
    assert plist["NSDocumentsFolderUsageDescription"] == (
        "O Route 1 Studio lê e salva em Documentos quando você escolhe uma pasta de lá."
    )


def test_info_plist_category_is_utilities():
    assert _info_plist()["LSApplicationCategoryType"] == "public.app-category.utilities"


def test_bundle_name_stays_in_sync_with_macos_script():
    assert 'APP="${DIST}/Route Pico.app"' in BUILD_MACOS.read_text(encoding="utf-8")
    assert 'name="Route Pico.app"' in _spec_source()
    assert "tools/build_macos_release.sh" in _spec_source()


def test_no_silent_exception_handlers_in_spec():
    for node in ast.walk(_spec_tree()):
        if isinstance(node, ast.ExceptHandler):
            body_is_pass = len(node.body) == 1 and isinstance(node.body[0], ast.Pass)
            assert not body_is_pass, f"except silencioso na linha {node.lineno}"


def test_static_datas_drops_finder_junk_and_tailwind_source(tmp_path):
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "js").mkdir()
    for rel in (
        ".DS_Store",
        "tailwind.input.css",
        "tailwind.css",
        "app.js",
        "assets/.DS_Store",
        "assets/._logo.svg",
        "assets/logo.svg",
        "js/routedex.js",
    ):
        (static / rel).write_text("x", encoding="utf-8")

    ns = _load_functions({"_STATIC_SKIP_NAMES", "_skip_static_file", "_static_datas"})
    pairs = ns["_static_datas"](str(static))

    got = {(Path(src).relative_to(static).as_posix(), dest) for src, dest in pairs}
    assert got == {
        ("tailwind.css", "static"),
        ("app.js", "static"),
        ("assets/logo.svg", os.path.join("static", "assets")),
        ("js/routedex.js", os.path.join("static", "js")),
    }
    assert "_static_datas(STATIC)" in _spec_source()


def test_required_package_missing_stops_build_with_clear_message():
    ns = _load_functions(
        {"_collect_required"}, {"collect_all": lambda pkg: (["d"], ["b"], ["h"])}
    )
    with pytest.raises(SystemExit, match="pacote 'pacote_inexistente_xyz'"):
        ns["_collect_required"]("pacote_inexistente_xyz")
    assert ns["_collect_required"]("json") == (["d"], ["b"], ["h"])


def test_optional_package_missing_is_not_an_error():
    calls = []

    def fake_collect(pkg):
        calls.append(pkg)
        return (["d"], ["b"], ["h"])

    ns = _load_functions({"_collect_optional"}, {"collect_all": fake_collect})
    assert ns["_collect_optional"]("modulo_opcional_inexistente_xyz") == ([], [], [])
    assert calls == []
    assert ns["_collect_optional"]("json") == (["d"], ["b"], ["h"])
    assert calls == ["json"]


def test_py7zr_optional_modules_are_listed_by_import_name():
    names = _top_level_value("_PY7ZR_OPTIONAL")
    assert {"pyppmd", "brotli", "inflate64", "bcj", "multivolumefile", "Cryptodome"} <= set(names)
    assert "pycryptodomex" not in names  # nome de distribuição, não de import


def test_optional_modules_match_what_py7zr_imports():
    """Nome de distribuição no lugar do de import deixaria o módulo fora em silêncio."""
    import re

    py7zr = pytest.importorskip("py7zr")
    source = (Path(py7zr.__file__).parent / "compressor.py").read_text(encoding="utf-8")
    optional = _top_level_value("_PY7ZR_OPTIONAL")
    for name in ("pyppmd", "brotli", "inflate64", "bcj"):
        assert re.search(rf"^\s*import {name}\b", source, re.MULTILINE), name
        assert name in optional
    assert "backports.zstd" in optional


# --- .github/workflows/release.yml -----------------------------------------


def _workflow_text() -> str:
    return RELEASE_YML.read_text(encoding="utf-8")


def _workflow_jobs() -> dict[str, str]:
    """Separa os jobs pelo texto: cada job começa numa linha de dois espaços sob 'jobs:'."""
    lines = _workflow_text().splitlines()
    start = lines.index("jobs:")
    bodies: dict[str, list[str]] = {}
    current = None
    for line in lines[start + 1:]:
        match = re.match(r"^  ([A-Za-z_][\w-]*):\s*$", line)
        if match:
            current = match.group(1)
            bodies[current] = []
        elif current is not None:
            bodies[current].append(line)
    return {name: "\n".join(body) for name, body in bodies.items()}


def test_release_workflow_has_test_job_before_build():
    jobs = _workflow_jobs()
    assert {"test", "build", "publish"} <= set(jobs)

    test_job = jobs["test"]
    assert re.search(r"^    runs-on: ubuntu-latest$", test_job, re.M)
    assert re.search(r"^    permissions:\n      contents: read\s*$", test_job, re.M)
    assert "contents: write" not in test_job
    assert 'python-version: "3.12"' in test_job
    assert "python -m pip install --require-hashes -r requirements.lock.txt" in test_job
    assert "python -m pip install -r requirements-dev.txt" in test_job
    assert re.search(r"^        run: python -m pytest -q\s*$", test_job, re.M)

    assert re.search(r"^    needs: test$", jobs["build"], re.M)


def test_publish_runs_only_after_successful_build_on_version_tags():
    publish = _workflow_jobs()["publish"]
    assert re.search(r"^    needs: build$", publish, re.M)
    if_lines = re.findall(r"^    if: (.+)$", publish, re.M)
    assert if_lines == [
        "needs.build.result == 'success' && startsWith(github.ref, 'refs/tags/v')"
    ]
    assert "always()" not in publish


def test_pyinstaller_and_inno_setup_versions_are_pinned():
    text = _workflow_text()
    specs = re.findall(r'"(pyinstaller[^"]*)"', text, re.I)
    assert specs == ["pyinstaller==6.19.0"]
    assert re.search(r"choco install innosetup --version=\d+\.\d+\.\d+ -y", text)
    assert "Inno Setup 6/ISCC.exe" in text


def test_publish_requires_all_six_artefacts_before_checksums_and_release():
    publish = _workflow_jobs()["publish"]
    check = publish.index("- name: Require all release artefacts")
    checksums = publish.index("- name: SHA256SUMS")
    release = publish.index("- name: Create / update release")
    assert check < checksums < release
    for pattern in (
        "Route-Pico-${VERSION}-macOS-*-portable.zip",
        "Route-Pico-${VERSION}-macOS-*-installer.dmg",
        "Route-Pico-${VERSION}-windows-x64-portable.zip",
        "Route-Pico-${VERSION}-windows-x64-setup.exe",
        "Route-Pico-${VERSION}-linux-*-portable.tar.gz",
        "Route-Pico-${VERSION}-linux-*-installer.tar.gz",
    ):
        assert pattern in publish, pattern


def test_release_without_macos_files_stays_a_draft():
    """Sem os secrets da Apple a release espera, como rascunho, o app assinado num Mac."""
    jobs = _workflow_jobs()
    build, publish = jobs["build"], jobs["publish"]
    assert (
        "if: runner.os == 'macOS' && (steps.mac_sign.outputs.enabled == 'true' "
        "|| !startsWith(github.ref, 'refs/tags/v'))"
    ) in build
    assert "ROUTE_PICO_REQUIRE_SIGNING: ${{ startsWith(github.ref, 'refs/tags/v') && '1' || '0' }}" in build
    assert "if: runner.os != 'macOS' || steps.mac_build.outcome == 'success'" in build
    assert "draft: ${{ steps.artefacts.outputs.draft }}" in publish
    assert publish.count("draft=true") == 1


def test_every_action_is_pinned_to_a_commit_sha():
    for line in _workflow_text().splitlines():
        match = re.search(r"uses: \S+@(\S+)", line)
        if match:
            assert re.fullmatch(r"[0-9a-f]{40}", match.group(1)), line


# --- tools/build_windows_release.sh (fase package) --------------------------

_SETUP_NAME = "Route-Pico-1.2.3-windows-x64-setup.exe"
_FAKE_ZIP = '#!/bin/sh\n: > "$2"\n'
_FAKE_ISCC_OK = (
    "#!/bin/sh\n"
    "mkdir -p release_artifacts\n"
    f": > release_artifacts/{_SETUP_NAME}\n"
)
_FAKE_ISCC_SILENT = "#!/bin/sh\nexit 0\n"

needs_posix_bash = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("bash") is None,
    reason="precisa de bash POSIX",
)


def _write_exe(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def _windows_sandbox(tmp_path: Path, iscc_body: str | None) -> tuple[Path, Path]:
    """Cópia do script com core/ e dist/ mínimos, e um PATH de comandos falsos."""
    root = tmp_path / "repo"
    (root / "tools").mkdir(parents=True)
    (root / "core").mkdir()
    (root / "core" / "__init__.py").write_text('__version__ = "1.2.3"\n', encoding="utf-8")
    (root / "dist" / "RoutePico").mkdir(parents=True)
    (root / "dist" / "RoutePico" / "RoutePico.exe").write_bytes(b"MZ")
    shutil.copy2(BUILD_WINDOWS, root / "tools" / "build_windows_release.sh")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_exe(bin_dir / "zip", _FAKE_ZIP)
    if iscc_body is not None:
        _write_exe(bin_dir / "iscc", iscc_body)
    return root, bin_dir


def _run_windows_package(root: Path, bin_dir: Path, extra_env: dict[str, str]) -> subprocess.CompletedProcess:
    env = {
        # Sem Inno nem powershell: só o que o teste põe no PATH (fake bin, python do venv e o sistema).
        "PATH": os.pathsep.join([str(bin_dir), str(Path(sys.executable).parent), "/usr/bin", "/bin"]),
        "HOME": str(root),
        "ROUTE1KIT_WIN_PHASE": "package",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    env.update(extra_env)
    return subprocess.run(
        ["bash", str(root / "tools" / "build_windows_release.sh")],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


@needs_posix_bash
@pytest.mark.parametrize(
    "ci_env",
    [{"CI": "true"}, {"GITHUB_ACTIONS": "true"}, {"ROUTE1KIT_REQUIRE_ISCC": "1"}],
)
def test_windows_package_fails_when_iscc_missing_in_ci(tmp_path, ci_env):
    root, bin_dir = _windows_sandbox(tmp_path, iscc_body=None)
    result = _run_windows_package(root, bin_dir, ci_env)
    assert result.returncode == 1, result.stderr
    assert "ISCC.exe" in result.stderr
    assert not (root / "release_artifacts" / _SETUP_NAME).exists()


@needs_posix_bash
def test_windows_package_without_ci_keeps_zip_only_warning(tmp_path):
    root, bin_dir = _windows_sandbox(tmp_path, iscc_body=None)
    result = _run_windows_package(root, bin_dir, {})
    assert result.returncode == 0, result.stderr
    assert "Aviso: Inno Setup" in result.stderr
    assert (root / "release_artifacts" / "Route-Pico-1.2.3-windows-x64-portable.zip").exists()


@needs_posix_bash
def test_windows_package_ci_succeeds_when_setup_is_produced(tmp_path):
    root, bin_dir = _windows_sandbox(tmp_path, iscc_body=_FAKE_ISCC_OK)
    result = _run_windows_package(root, bin_dir, {"CI": "true"})
    assert result.returncode == 0, result.stderr
    assert (root / "release_artifacts" / _SETUP_NAME).exists()


@needs_posix_bash
def test_windows_package_ci_fails_when_setup_is_not_produced(tmp_path):
    root, bin_dir = _windows_sandbox(tmp_path, iscc_body=_FAKE_ISCC_SILENT)
    result = _run_windows_package(root, bin_dir, {"CI": "true"})
    assert result.returncode == 1, result.stderr
    assert f"{_SETUP_NAME} não foi gerado" in result.stderr

