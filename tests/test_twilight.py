import hashlib
import os
from unittest.mock import MagicMock

import py7zr
import pytest

from core import twilight


def test_reject_unsafe_member_names(tmp_path):
    assert twilight._is_safe_archive_member("/etc/passwd", str(tmp_path)) is False
    assert twilight._is_safe_archive_member("..\\x", str(tmp_path)) is False
    assert twilight._is_safe_archive_member("../evil.txt", str(tmp_path)) is False
    assert twilight._is_safe_archive_member("_nds/TWiLightMenu/x", str(tmp_path)) is True


def test_reject_zip_slip_via_getnames(tmp_path, fake_cache, monkeypatch):
    monkeypatch.setattr("core.twilight.CACHE_DIR", str(fake_cache))
    archive = tmp_path / "evil.7z"
    # Arquivo 7z válido com nomes seguros; forçamos getnames() a reportar zip-slip
    with py7zr.SevenZipFile(archive, "w") as z:
        z.writestr(b"pwned", "ok.txt")

    real_cls = py7zr.SevenZipFile

    class EvilArchive(real_cls):
        def getnames(self):
            return ["../evil.txt", "ok.txt"]

    monkeypatch.setattr(py7zr, "SevenZipFile", EvilArchive)
    with pytest.raises(RuntimeError, match="inseguro|rejeitado"):
        twilight._extract_twilight_7z(str(archive), str(fake_cache / "out"))


def test_valid_extract_generates_manifest(tmp_path, fake_cache, monkeypatch):
    from tests.conftest import make_nds

    monkeypatch.setattr("core.twilight.CACHE_DIR", str(fake_cache))
    staging = tmp_path / "pkg"
    (staging / "_nds" / "TWiLightMenu").mkdir(parents=True)
    make_nds(staging / "BOOT.NDS")
    (staging / "_nds" / "TWiLightMenu" / "main.srldr").write_bytes(b"ok")

    archive = tmp_path / "good.7z"
    with py7zr.SevenZipFile(archive, "w") as z:
        for root, _dirs, files in os.walk(staging):
            for f in files:
                full = os.path.join(root, f)
                rel = os.path.relpath(full, staging)
                z.write(full, rel)

    out = fake_cache / "TWiLightMenu-DSi"
    result = twilight._extract_twilight_7z(str(archive), str(out))
    assert os.path.isfile(os.path.join(result, "BOOT.NDS"))
    assert os.path.isfile(os.path.join(result, ".route_1_kit_manifest"))


def test_cached_tree_is_replaced_when_the_package_changes(tmp_path, fake_cache, monkeypatch):
    monkeypatch.setattr("core.twilight.CACHE_DIR", str(fake_cache))
    extracted = []

    def extract(path, out, log_callback=None):
        extracted.append(path)
        os.makedirs(out, exist_ok=True)
        for name in os.listdir(out):
            os.remove(os.path.join(out, name))
        return out

    def tree(sha):
        ok = lambda path: (True, "ok")
        return twilight._tree_for({"path": sha, "sha256": sha * 64}, "X", ok, extract)

    (fake_cache / "X").mkdir()  # extração de um app antigo, sem o marcador de origem
    for sha in ("a", "a", "b", "b"):
        tree(sha)
    assert extracted == ["a", "b"]


def test_extract_vc_addon_requires_gameyob(tmp_path, fake_cache, monkeypatch):
    from tests.conftest import make_nds

    monkeypatch.setattr("core.twilight.CACHE_DIR", str(fake_cache))
    staging = tmp_path / "vc"
    emu = staging / "_nds" / "TWiLightMenu" / "emulators"
    emu.mkdir(parents=True)
    make_nds(emu / "gameyob.nds")
    (staging / "roms" / "gb").mkdir(parents=True)
    (staging / "roms" / "gb" / "Place GB here").write_text("x")

    archive = tmp_path / "vc.7z"
    with py7zr.SevenZipFile(archive, "w") as z:
        for root, _dirs, files in os.walk(staging):
            for f in files:
                full = os.path.join(root, f)
                rel = os.path.relpath(full, staging)
                z.write(full, rel)

    out = fake_cache / "TWiLightMenu-VC"
    result = twilight._extract_twilight_vc_7z(str(archive), str(out))
    assert os.path.isfile(
        os.path.join(result, "_nds", "TWiLightMenu", "emulators", "gameyob.nds")
    )
    assert os.path.isfile(os.path.join(result, ".route_1_kit_manifest"))


def test_install_twilight_virtual_console(tmp_path, fake_cache, monkeypatch):
    from tests.conftest import make_nds

    monkeypatch.setattr("core.twilight.CACHE_DIR", str(fake_cache))
    monkeypatch.setattr("core.twilight.sync_volume", lambda *a, **k: None)

    vc = fake_cache / "TWiLightMenu-VC"
    emu = vc / "_nds" / "TWiLightMenu" / "emulators"
    emu.mkdir(parents=True)
    make_nds(emu / "gameyob.nds")
    (vc / "roms" / "gb").mkdir(parents=True)
    (vc / "roms" / "gb" / "Place ROMs").write_text("ok")
    (vc / ".route_1_kit_source").write_text("a" * 64)
    (vc / "snemul.cfg").write_text("cfg\n")
    monkeypatch.setattr(
        "core.twilight.active_artifact",
        lambda key, log_callback=None: {"path": "unused", "sha256": "a" * 64},
    )

    mount = tmp_path / "SD"
    (mount / "_nds" / "TWiLightMenu").mkdir(parents=True)

    ok, msg = twilight.install_twilight_virtual_console(str(mount))
    assert ok is True, msg
    assert (mount / "_nds" / "TWiLightMenu" / "emulators" / "gameyob.nds").is_file()
    assert (mount / "roms" / "gb").is_dir()
    assert (mount / "roms" / "gbc").is_dir()
    assert (mount / "roms" / "nes").is_dir()
    assert (mount / "roms" / "snes").is_dir()
    assert (mount / "roms" / "tg16").is_dir()
    assert (mount / "roms" / "cpc").is_dir()
    assert (mount / "snemul.cfg").is_file()


def test_is_gei_kernel_dir(tmp_path):
    gei = tmp_path / "GEiv4.2_EN"
    gei.mkdir()
    (gei / "_DS_MENU.DAT").write_bytes(b"x")
    (gei / "_DS_MSHL.NDS").write_bytes(b"y")
    assert twilight.is_gei_kernel_dir(str(gei)) is True

    r4 = tmp_path / "R4i"
    r4.mkdir()
    (r4 / "_DS_MENU.DAT").write_bytes(b"x")
    assert twilight.is_gei_kernel_dir(str(r4)) is False


def test_find_gei_source_prefers_complete_downloads(tmp_path, monkeypatch):
    """Downloads completa sobrescreve o vendor; incompleta cai no bundled."""
    root = tmp_path / "app"
    vendor = root / "vendor" / "GEiv4.2_EN"
    vendor.mkdir(parents=True)
    (vendor / "_DS_MENU.DAT").write_bytes(b"bundled-menu")
    (vendor / "_DS_MSHL.NDS").write_bytes(b"bundled-mshl")

    downloads = tmp_path / "Downloads"
    complete = downloads / "GEiv4.2_EN"
    complete.mkdir(parents=True)
    (complete / "_DS_MENU.DAT").write_bytes(b"dl-menu")
    (complete / "_DS_MSHL.NDS").write_bytes(b"dl-mshl")

    monkeypatch.setattr(twilight, "_app_root", lambda: str(root))
    monkeypatch.setattr(
        twilight.os.path,
        "expanduser",
        lambda p: str(complete) if "GEiv4.2_EN" in p else os.path.expanduser(p),
    )
    monkeypatch.setattr(twilight, "CACHE_DIR", str(tmp_path / "cache"))

    found = twilight.find_gei_source()
    assert found == str(complete)
    assert twilight.is_bundled_gei_path(found) is False

    # Sem _DS_MSHL.NDS em Downloads → usa vendor
    (complete / "_DS_MSHL.NDS").unlink()
    found = twilight.find_gei_source()
    assert found == str(vendor)
    assert twilight.is_bundled_gei_path(found) is True


def test_find_gei_source_skips_incomplete_downloads(tmp_path, monkeypatch):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    incomplete = downloads / "GEiv4.2_EN"
    incomplete.mkdir()
    (incomplete / "_DS_MENU.DAT").write_bytes(b"only-menu")

    monkeypatch.setattr(twilight, "bundled_gei_dir", lambda: None)
    monkeypatch.setattr(
        twilight.os.path,
        "expanduser",
        lambda p: str(incomplete) if "GEiv4.2_EN" in p else os.path.expanduser(p),
    )
    monkeypatch.setattr(twilight, "CACHE_DIR", str(tmp_path / "cache"))

    assert twilight.find_gei_source() is None


def test_probe_kernels_marks_bundled(tmp_path, monkeypatch):
    root = tmp_path / "app"
    vendor = root / "vendor" / "GEiv4.2_EN"
    vendor.mkdir(parents=True)
    (vendor / "_DS_MENU.DAT").write_bytes(b"m")
    (vendor / "_DS_MSHL.NDS").write_bytes(b"n")

    monkeypatch.setattr(twilight, "_app_root", lambda: str(root))
    monkeypatch.setattr(twilight, "find_r4_candidates", lambda: [])
    monkeypatch.setattr(twilight, "CACHE_DIR", str(tmp_path / "cache"))

    res = twilight.probe_kernels()
    assert res["success"] is True
    assert res["gei"]["bundled"] is True
    assert res["gei"]["path"] == "vendor/GEiv4.2_EN"


def test_find_r4_candidates_skips_gei_and_roms(tmp_path, monkeypatch):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    monkeypatch.setattr(
        twilight,
        "find_r4_candidates",
        twilight.find_r4_candidates,
    )

    gei = downloads / "GEiv4.2_EN"
    gei.mkdir()
    (gei / "_DS_MENU.DAT").write_bytes(b"g")
    (gei / "_DS_MSHL.NDS").write_bytes(b"g")

    r4 = downloads / "R4_kernel"
    r4.mkdir()
    (r4 / "_DS_MENU.DAT").write_bytes(b"r")
    (r4 / "system.ini").write_bytes(b"ini")
    (r4 / "roms").mkdir()
    (r4 / "roms" / "game.nds").write_bytes(b"game")
    (r4 / "SomeGame.nds").write_bytes(b"game")  # deve ser ignorado
    (r4 / "_SYSTEM_").mkdir()
    (r4 / "_SYSTEM_" / "x.bin").write_bytes(b"1")

    found = twilight.find_r4_candidates([str(downloads)])
    paths = [f["path"] for f in found]
    assert any(os.path.basename(p) == "R4_kernel" for p in paths)
    assert not any("GEiv4.2_EN" in p for p in paths)

    planned = twilight.list_r4_kernel_files(str(r4))
    assert "_DS_MENU.DAT" in planned["files"]
    assert "system.ini" in planned["files"]
    assert "SomeGame.nds" not in planned["files"]
    assert "_SYSTEM_" in planned["dirs"]
    assert "roms" not in planned["dirs"]


def test_install_r4_rejects_gei(tmp_path, monkeypatch):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    gei = downloads / "oops"
    gei.mkdir()
    (gei / "_DS_MENU.DAT").write_bytes(b"g")
    (gei / "_DS_MSHL.NDS").write_bytes(b"g")
    mount = tmp_path / "SD"
    mount.mkdir()

    monkeypatch.setattr(
        "core.twilight.os.path.expanduser",
        lambda p: str(downloads) if "Downloads" in str(p) else os.path.expanduser(p),
    )

    ok, msg = twilight.install_r4_kernel(str(mount), str(gei))
    assert ok is False
    assert "GEi" in msg


def test_install_r4_copies_kernel_only(tmp_path, monkeypatch):
    from tests.conftest import make_nds

    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    src = downloads / "MyR4"
    src.mkdir()
    (src / "_DS_MENU.DAT").write_bytes(b"menu")
    (src / "system.ini").write_bytes(b"ini")
    make_nds(src / "AKMENU4.NDS")
    (src / "roms").mkdir()
    (src / "roms" / "game.nds").write_bytes(b"should-not-copy")
    (src / "Zelda.nds").write_bytes(b"game")

    mount = tmp_path / "SD"
    mount.mkdir()

    monkeypatch.setattr(
        "core.twilight.os.path.expanduser",
        lambda p: str(downloads) if "Downloads" in str(p) else os.path.expanduser(p),
    )
    monkeypatch.setattr("core.twilight.sync_volume", lambda *a, **k: None)

    def _copy(s, d, **k):
        os.makedirs(os.path.dirname(d) or ".", exist_ok=True)
        with open(s, "rb") as rf, open(d, "wb") as wf:
            wf.write(rf.read())

    monkeypatch.setattr("core.twilight.copy_verified", _copy)

    ok, msg = twilight.install_r4_kernel(str(mount), str(src))
    assert ok is True
    assert (mount / "_DS_MENU.DAT").is_file()
    assert (mount / "system.ini").is_file()
    assert (mount / "AKMENU4.NDS").is_file()
    assert not (mount / "Zelda.nds").exists()
    assert not (mount / "roms").exists()


def test_install_r4_rollback_on_mid_failure(tmp_path, monkeypatch):
    """Falha no meio deve reverter arquivos novos e restaurar os que existiam."""
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    src = downloads / "MyR4"
    src.mkdir()
    (src / "_DS_MENU.DAT").write_bytes(b"new-menu")
    (src / "system.ini").write_bytes(b"new-ini")

    mount = tmp_path / "SD"
    mount.mkdir()
    (mount / "_DS_MENU.DAT").write_bytes(b"old-menu")

    monkeypatch.setattr(
        "core.twilight.os.path.expanduser",
        lambda p: str(downloads) if "Downloads" in str(p) else os.path.expanduser(p),
    )
    monkeypatch.setattr("core.twilight.sync_volume", lambda *a, **k: None)

    calls = {"n": 0}
    real = twilight.copy_verified

    def flaky(s, d, **k):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise OSError("disk full")
        return real(s, d, **k)

    monkeypatch.setattr("core.twilight.copy_verified", flaky)

    ok, msg = twilight.install_r4_kernel(str(mount), str(src))
    assert ok is False
    assert "disk full" in msg.lower() or "disk full" in str(msg)
    # Destino antigo restaurado; system.ini novo removido
    assert (mount / "_DS_MENU.DAT").read_bytes() == b"old-menu"
    assert not (mount / "system.ini").exists()
    assert not list(mount.glob("*.bak_install"))


def test_extract_preserves_old_on_promote_failure(tmp_path, fake_cache, monkeypatch):
    """Se a promoção falhar a meio, a árvore antiga no cache deve voltar."""
    from tests.conftest import make_nds

    monkeypatch.setattr("core.twilight.CACHE_DIR", str(fake_cache))
    out = fake_cache / "TWiLightMenu-DSi"
    out.mkdir()
    (out / "OLD.txt").write_text("keep-me")
    make_nds(out / "BOOT.NDS")
    (out / "_nds" / "TWiLightMenu").mkdir(parents=True)
    (out / "_nds" / "TWiLightMenu" / "main.srldr").write_bytes(b"old")

    staging_pkg = tmp_path / "pkg"
    (staging_pkg / "_nds" / "TWiLightMenu").mkdir(parents=True)
    make_nds(staging_pkg / "BOOT.NDS")
    (staging_pkg / "_nds" / "TWiLightMenu" / "main.srldr").write_bytes(b"new")

    archive = tmp_path / "good.7z"
    with py7zr.SevenZipFile(archive, "w") as z:
        for root, _dirs, files in os.walk(staging_pkg):
            for f in files:
                full = os.path.join(root, f)
                rel = os.path.relpath(full, staging_pkg)
                z.write(full, rel)

    real_rename = os.rename
    state = {"n": 0}

    def flaky_rename(src, dst):
        state["n"] += 1
        # Deixa o rename extract→backup passar; falha no staging→extract
        if state["n"] >= 2:
            raise OSError("rename failed")
        return real_rename(src, dst)

    monkeypatch.setattr(os, "rename", flaky_rename)
    with pytest.raises(OSError, match="rename failed"):
        twilight._extract_twilight_7z(str(archive), str(out))
    assert (out / "OLD.txt").read_text() == "keep-me"


def test_api_setup_r4(monkeypatch, tmp_path):
    import app as app_mod

    seen = []

    api = app_mod.Api()
    fake = tmp_path / "SD"
    fake.mkdir()
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(app_mod, "preflight", lambda *a, **k: (True, "ok", {}))
    monkeypatch.setattr(
        app_mod,
        "install_r4_kernel",
        lambda mount, src, log_callback=None, *, trusted_source=False: (
            seen.append(trusted_source) or (True, "Kernel R4 instalado.")
        ),
    )
    kernel = tmp_path / "kernel"
    kernel.mkdir()
    assert api.setup_r4(str(fake), str(kernel))["success"] is True

    class Picker:
        def open_folder(self, caption=""):
            return False, str(kernel)

    api.set_file_picker(Picker())
    picked = api.pick_folder()["path"]
    assert api.setup_r4(str(fake), picked)["success"] is True
    # Só a pasta que saiu do diálogo nativo dispensa a allowlist.
    assert seen == [False, True]


def test_extract_zip_safe_rejects_zip_slip(tmp_path):
    import zipfile

    bad_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../escape.txt", b"nope")
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(RuntimeError, match="inseguro|rejeitado"):
        twilight._extract_zip_safe(str(bad_zip), str(out))


def test_install_gei_akmenu_next(tmp_path, fake_cache, monkeypatch):
    import zipfile

    from tests.conftest import make_nds

    monkeypatch.setattr("core.twilight.CACHE_DIR", str(fake_cache))
    monkeypatch.setattr("core.twilight.sync_volume", lambda *a, **k: None)

    ak_stage = tmp_path / "ak_stage"
    (ak_stage / "_nds" / "akmenunext" / "cheats").mkdir(parents=True)
    (ak_stage / "_nds" / "akmenunext" / "globalsettings-init.ini").write_text(
        "[system]\nnds-bootstrap = true\n"
    )
    make_nds(ak_stage / "boot.nds")
    ge_ab = ak_stage / "Autoboot" / "Galaxy Eagle"
    ge_ab.mkdir(parents=True)
    (ge_ab / "_ds_menu.dat").write_bytes(b"GEI-AUTOBOOT")
    (ge_ab / "_DS_MENU.INI").write_text("[system]\nsoftreset = 1\n")
    make_nds(ge_ab / "_MENU_.nds")
    make_nds(ge_ab / "_MENU_B.nds")

    ak_zip = fake_cache / "akmenu-next-flashcart.zip"
    with zipfile.ZipFile(ak_zip, "w") as zf:
        for root, _dirs, files in os.walk(ak_stage):
            for f in files:
                full = os.path.join(root, f)
                zf.write(full, os.path.relpath(full, ak_stage))

    bs_stage = tmp_path / "bs_stage"
    bs_stage.mkdir()
    make_nds(bs_stage / "nds-bootstrap-release.nds")
    make_nds(bs_stage / "nds-bootstrap-hb-release.nds")
    (bs_stage / "release-bootstrap.ver").write_text("v2.17.0\n")

    bs_zip = fake_cache / "nds-bootstrap.zip"
    with zipfile.ZipFile(bs_zip, "w") as zf:
        for f in os.listdir(bs_stage):
            zf.write(bs_stage / f, f)

    def fake_artifact(key, log_callback=None):
        path = {"akmenu_next_flashcart": ak_zip, "nds_bootstrap_zip": bs_zip}[key]
        return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    monkeypatch.setattr("core.twilight.active_artifact", fake_artifact)

    mount = tmp_path / "SD"
    mount.mkdir()
    ok, msg = twilight.install_gei_akmenu_next(str(mount))
    assert ok is True, msg
    assert (mount / "boot.nds").is_file()
    assert (mount / "_ds_menu.dat").is_file()
    assert (mount / "_DS_MENU.INI").is_file()
    assert (mount / "_MENU_.nds").is_file()
    assert (mount / "_MENU_B.nds").is_file()
    assert (mount / "_nds" / "akmenunext" / "globalsettings-init.ini").is_file()
    assert (mount / "_nds" / "nds-bootstrap-release.nds").is_file()
    assert (mount / "_nds" / "nds-bootstrap-hb-release.nds").is_file()
    assert (mount / "_nds" / "release-bootstrap.ver").is_file()
    assert (mount / "Games").is_dir()
    assert (mount / "_nds" / "akmenunext" / "cheats").is_dir()


def test_install_gei_kernel_explicit_source_dir(tmp_path, monkeypatch):
    from tests.conftest import make_nds

    monkeypatch.setattr("core.twilight.sync_volume", lambda *a, **k: None)
    src = tmp_path / "GEiv4.2_EN"
    src.mkdir()
    (src / "_DS_MENU.DAT").write_bytes(b"GEI-DAT")
    make_nds(src / "_DS_MSHL.NDS")
    (src / "_SYSTEM_").mkdir()
    (src / "_SYSTEM_" / "cfg.ini").write_text("ok\n")

    mount = tmp_path / "SD"
    mount.mkdir()
    ok, msg = twilight.install_gei_kernel(str(mount), source_dir=str(src))
    assert ok is True, msg
    assert (mount / "_DS_MENU.DAT").is_file()
    assert (mount / "_DS_MSHL.NDS").is_file()
    assert (mount / "_SYSTEM_" / "cfg.ini").is_file()


def test_api_setup_gei_endpoints(monkeypatch, tmp_path):
    import app as app_mod

    api = app_mod.Api()
    fake = tmp_path / "SD"
    fake.mkdir()
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(app_mod, "preflight", lambda *a, **k: (True, "ok", {}))
    monkeypatch.setattr(
        app_mod,
        "install_gei_akmenu_next",
        lambda mount, log_callback=None: (True, "AKMenu-Next ok"),
    )
    monkeypatch.setattr(
        app_mod,
        "install_gei_kernel",
        lambda mount, log_callback=None, source_dir="": (True, f"GEi ok ({source_dir})"),
    )
    assert api.setup_gei_akmenu(str(fake))["success"] is True
    res_legacy = api.setup_gei(str(fake), "/tmp/GEiv4.2_EN")
    assert res_legacy["success"] is True


def _tree(root, files):
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def _snapshot(root):
    return {
        str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()
    }


def _fail_on(monkeypatch, name):
    real = twilight.copy_verified

    def flaky(src, dst, **kwargs):
        if os.path.basename(dst) == name:
            raise OSError("disk full")
        return real(src, dst, **kwargs)

    monkeypatch.setattr(twilight, "copy_verified", flaky)


@pytest.mark.parametrize("with_baks", [True, False])
def test_stage_dir_copy_rolls_back_without_mixed_versions(tmp_path, monkeypatch, with_baks):
    src, dst = tmp_path / "src", tmp_path / "dst"
    _tree(src, {"a.bin": b"new-a", "new.bin": b"n", "sub/b.bin": b"new-b",
                "fresh/c.bin": b"c", "z/fail.bin": b"x"})
    _tree(dst, {"a.bin": b"old-a", "sub/b.bin": b"old-b", "keep.bin": b"k",
                "z/other.bin": b"o"})
    before = _snapshot(dst)
    real_walk = os.walk
    # Ordem fixa: a falha vem depois de tudo o que já foi sobrescrito.
    monkeypatch.setattr(
        twilight.os, "walk",
        # O rmtree do Windows também usa os.walk, com argumentos próprios.
        lambda root, *a, **k: real_walk(root, *a, **k) if a or k
        else sorted(real_walk(root), key=lambda x: x[0]),
    )
    _fail_on(monkeypatch, "fail.bin")

    undo = twilight.UndoStack()
    baks = [] if with_baks else None
    with pytest.raises(OSError, match="disk full"):
        twilight._stage_dir_copy(undo, str(src), str(dst), baks=baks)
    assert undo.rollback() == []
    assert _snapshot(dst) == before
    assert not (dst / "fresh").exists()


def test_stage_dir_copy_keeps_backups_only_for_the_caller(tmp_path):
    src, dst = tmp_path / "src", tmp_path / "dst"
    _tree(src, {"a.bin": b"new"})
    _tree(dst, {"a.bin": b"old"})
    undo, baks = twilight.UndoStack(), []
    assert twilight._stage_dir_copy(undo, str(src), str(dst), baks=baks) == 1
    assert (dst / "a.bin.bak_install").read_bytes() == b"old"
    # Falha posterior de quem chama: o backup ainda existe e é restaurado.
    assert undo.rollback() == []
    assert (dst / "a.bin").read_bytes() == b"old"

    # Sem lista (core/dspico.py e core/updates.py): nada sobra e nada falha depois.
    undo = twilight.UndoStack()
    twilight._stage_dir_copy(undo, str(src), str(dst))
    assert not list(dst.glob("*.bak_install*"))
    assert undo.rollback() == []
    assert (dst / "a.bin").read_bytes() == b"new"


def test_same_file_staged_twice_restores_the_original(tmp_path):
    """Menu e add-on gravam o mesmo destino: o segundo backup não pode apagar o 1.º."""
    dst = tmp_path / "f.bin"
    dst.write_bytes(b"original")
    (tmp_path / "f.bin.bak_install").write_bytes(b"sobra")
    undo = twilight.UndoStack()
    baks = []
    for name in ("v1", "v2"):
        (tmp_path / name).write_bytes(name.encode())
        baks.append(twilight._stage_file_copy(undo, str(tmp_path / name), str(dst)))
    assert undo.rollback() == []
    assert dst.read_bytes() == b"original"
    assert (tmp_path / "f.bin.bak_install").read_bytes() == b"sobra"


def _r4_source(root, name="MyR4"):
    src = root / name
    src.mkdir(parents=True)
    (src / "_DS_MENU.DAT").write_bytes(b"menu")
    return src


@pytest.mark.parametrize("folder", ["__rpg", "__RPG", "R4iMenu", "_ak2", "_AK2", "_nds"])
def test_r4_kernel_includes_the_extra_kernel_folders(tmp_path, folder):
    src = _r4_source(tmp_path)
    (src / folder).mkdir()
    (src / folder / "kernel.bin").write_bytes(b"k")
    assert twilight.list_r4_kernel_files(str(src))["dirs"] == [folder]


def test_install_r4_copies_the_extra_folders_and_logs_the_ignored_ones(tmp_path, monkeypatch):
    downloads = tmp_path / "Downloads"
    src = _r4_source(downloads)
    for folder in ("__rpg", "R4iMenu"):
        (src / folder).mkdir()
        (src / folder / "kernel.bin").write_bytes(b"k")
    (src / "Extras").mkdir()
    (src / "Extras" / "x.bin").write_bytes(b"x")
    (src / "roms").mkdir()
    mount = tmp_path / "SD"
    mount.mkdir()
    monkeypatch.setattr(
        "core.twilight.os.path.expanduser",
        lambda p: str(downloads) if "Downloads" in str(p) else os.path.expanduser(p),
    )
    monkeypatch.setattr("core.twilight.sync_volume", lambda *a, **k: None)
    logs = []
    ok, msg = twilight.install_r4_kernel(str(mount), str(src), log_callback=logs.append)
    assert ok is True, msg
    assert (mount / "__rpg" / "kernel.bin").is_file()
    assert (mount / "R4iMenu" / "kernel.bin").is_file()
    assert not (mount / "Extras").exists()
    ignored = [m for m in logs if "ignoradas" in m]
    assert len(ignored) == 1 and "Extras" in ignored[0] and "roms" in ignored[0]


def test_install_r4_trusted_source_accepts_a_folder_outside_downloads(tmp_path, monkeypatch):
    src = _r4_source(tmp_path / "pendrive")
    mount = tmp_path / "SD"
    mount.mkdir()
    monkeypatch.setattr("core.twilight.sync_volume", lambda *a, **k: None)
    monkeypatch.setattr("core.twilight.CACHE_DIR", str(tmp_path / "cache"))
    ok, msg = twilight.install_r4_kernel(str(mount), str(src))
    assert ok is False and "Downloads" in msg
    assert not (mount / "_DS_MENU.DAT").exists()
    ok, msg = twilight.install_r4_kernel(str(mount), str(src), trusted_source=True)
    assert ok is True, msg
    assert (mount / "_DS_MENU.DAT").read_bytes() == b"menu"


def test_install_r4_trusted_source_still_refuses_card_links_and_missing(tmp_path, monkeypatch):
    mount = tmp_path / "SD"
    mount.mkdir()
    inside = _r4_source(mount, "kernel")
    real = _r4_source(tmp_path / "pendrive")
    link = tmp_path / "atalho"
    link.symlink_to(real, target_is_directory=True)
    monkeypatch.setattr("core.twilight.sync_volume", lambda *a, **k: None)
    ok, msg = twilight.install_r4_kernel(str(mount), str(inside), trusted_source=True)
    assert ok is False and "cartão" in msg
    ok, msg = twilight.install_r4_kernel(str(mount), str(link), trusted_source=True)
    assert ok is False and "link" in msg
    ok, _msg = twilight.install_r4_kernel(
        str(mount), str(tmp_path / "nao-existe"), trusted_source=True
    )
    assert ok is False
    assert not (mount / "_DS_MENU.DAT").exists()


@pytest.fixture
def twilight_sources(tmp_path, monkeypatch):
    src, vc = tmp_path / "twl", tmp_path / "vc"
    (src / "_nds").mkdir(parents=True)
    (src / "BOOT.NDS").write_bytes(b"twilight-menu")
    (src / "_nds" / "menu.bin").write_bytes(b"m")
    (vc / "_nds").mkdir(parents=True)
    (vc / "_nds" / "gameyob.nds").write_bytes(b"g")
    (vc / "snemul.cfg").write_text("ROMPath = /roms/snes\n")
    monkeypatch.setattr("core.twilight.sync_volume", lambda *a, **k: None)
    monkeypatch.setattr("core.twilight.ensure_twilight_sources", lambda log=None: (str(src), str(vc)))
    monkeypatch.setattr("core.twilight.ensure_twilight_vc_source", lambda log=None: str(vc))
    return str(src), str(vc)


@pytest.mark.parametrize("installer", ["menu", "virtual_console"])
def test_twilight_keeps_the_snemul_cfg_already_on_the_card(tmp_path, twilight_sources, installer):
    mount = tmp_path / "SD"
    mount.mkdir()
    (mount / "snemul.cfg").write_text("ROMPath = /ROMs/SNES\n# meu ajuste\n")
    if installer == "menu":
        ok, msg = twilight.install_twilight_menu(str(mount), sources=twilight_sources)
    else:
        ok, msg = twilight.install_twilight_virtual_console(str(mount))
    assert ok is True, msg
    assert (mount / "snemul.cfg").read_text() == "ROMPath = /ROMs/SNES\n# meu ajuste\n"
    assert (mount / "_nds" / "gameyob.nds").is_file()
    assert not list(mount.glob("*.bak_install*"))


@pytest.mark.parametrize("installer", ["menu", "virtual_console"])
def test_twilight_writes_snemul_cfg_when_the_card_has_none(tmp_path, twilight_sources, installer):
    mount = tmp_path / "SD"
    mount.mkdir()
    if installer == "menu":
        ok, msg = twilight.install_twilight_menu(str(mount), sources=twilight_sources)
    else:
        ok, msg = twilight.install_twilight_virtual_console(str(mount))
    assert ok is True, msg
    assert (mount / "snemul.cfg").read_text() == "ROMPath = /roms/snes\n"
