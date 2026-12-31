"""Manutenção do cartão do 3DS com pacotes sintéticos (sem rede)."""

import hashlib
import os
import struct
import zipfile
from types import SimpleNamespace

import pytest

import app as app_mod
from core import n3ds, n3ds_maintenance as care
from core.progress import OperationCancelled, get_last_progress
from tests.conftest import make_nds
from tests.test_n3ds import (
    ID0,
    ID1,
    LUMA,
    LUMA_ZIP,
    OLD_LUMA,
    OTHER,
    SB9_FIRM,
    break_restore,
    make_firm,
    tree,
)

GM9 = make_firm(b"GodMode9 v2.2.3")
GM9_ZIP = {
    "GodMode9.firm": GM9,
    "README.md": b"x",
    "ntrboot/GodMode9_ntr.firm": b"y",
    "gm9/languages/en.trf": b"en",
    "gm9/scripts/GM9Megascript.gm9": b"script",
}
CIA = struct.pack("<I", 0x2020) + b"cia"
APP = b"3DSX" + b"app"


@pytest.fixture
def env(tmp_path, fake_cache, fake_sd, monkeypatch):
    src = tmp_path / "src"
    src.mkdir()
    zips = {"n3ds_luma": LUMA_ZIP, "n3ds_godmode9": GM9_ZIP}
    on_download = []

    def artifact(key, log_callback=None):
        while on_download:
            on_download.pop()()
        path = src / key
        with zipfile.ZipFile(path, "w") as zf:
            for name, data in zips[key].items():
                zf.writestr(name, data)
        return {"path": str(path), "sha256": "", "tag": "v1"}

    monkeypatch.setattr(care, "active_artifact", artifact)
    fs = {"type": "FAT32"}
    monkeypatch.setattr(n3ds, "resolve_safe_drive", lambda _p: {"fs_type": fs["type"]})
    card = {"device_id": "disk9s1", "volume_id": "A", "total_size_gb": 32.0}
    monkeypatch.setattr("core.disks.resolve_safe_drive", lambda _p: dict(card))
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    monkeypatch.setattr(care, "_desktop_dir", lambda: str(desktop))
    free = {"bytes": 8 * 1024**3}
    monkeypatch.setattr(care, "_free_bytes", lambda _p: free["bytes"])
    return SimpleNamespace(
        sd=fake_sd, zips=zips, fs=fs, desktop=desktop, free=free, src=src, card=card,
        on_download=on_download,
    )


def put(root, files):
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def unlocked(env, boot=OLD_LUMA):
    put(env.sd, {"boot.firm": boot, "luma/config.ini": b"mine", "luma/payloads/other.firm": b"p"})


def update(env, component):
    return care.update_n3ds_component(str(env.sd), component)


# --- Luma3DS e GodMode9 -------------------------------------------------------


def test_update_luma_keeps_user_data(env):
    unlocked(env)
    assert update(env, "luma")["success"]
    files = tree(env.sd)
    assert files["boot.firm"] == LUMA and files["boot.3dsx"] == b"hbl"
    assert files["luma/config.ini"] == b"mine" and files["luma/payloads/other.firm"] == b"p"
    assert not [f for f in files if "bak" in f or f.endswith(".partial")]


def test_update_godmode9_only_writes_its_files(env):
    unlocked(env)
    mine = {
        "gm9/backups/x.bin": b"nand",
        "gm9/out/y.bin": b"out",
        "gm9/scripts/mine.gm9": b"mine",
    }
    put(env.sd, mine)
    before = tree(env.sd)
    env.zips["n3ds_godmode9"] = {**GM9_ZIP, "gm9/backups/x.bin": b"pacote"}
    assert update(env, "godmode9")["success"]
    after = tree(env.sd)
    assert {k: after[k] for k in before} == before
    assert set(after) - set(before) == {
        "luma/payloads/GodMode9.firm",
        "gm9/languages/en.trf",
        "gm9/scripts/GM9Megascript.gm9",
    }


@pytest.mark.parametrize("component", ["luma", "godmode9"])
def test_update_refused_before_unlock_ends(env, component):
    assert "luma" in update(env, component)["error"]
    unlocked(env, SB9_FIRM)
    before = tree(env.sd)
    assert "SafeB9SInstaller" in update(env, component)["error"]
    (env.sd / "boot.firm").write_bytes(OLD_LUMA)
    (env.sd / "Nintendo 3DS" / ID0 / f"{ID1}_user-id1").mkdir(parents=True)
    assert "MSET9" in update(env, component)["error"]
    assert tree(env.sd) == {**before, "boot.firm": OLD_LUMA}


def test_update_refuses_foreign_boot_firm_exfat_and_unknown_component(env):
    unlocked(env, OTHER)
    assert "outro programa" in update(env, "luma")["error"]
    assert update(env, "x")["success"] is False
    env.fs["type"] = "exFAT"
    assert "FAT32" in update(env, "godmode9")["error"]
    assert (env.sd / "boot.firm").read_bytes() == OTHER


def test_failed_copy_rolls_back(env, monkeypatch):
    unlocked(env)
    before = tree(env.sd)
    real = care.copy_verified
    calls = []

    def flaky(*args, **kw):
        calls.append(1)
        if len(calls) == 3:
            raise OSError(5, "Input/output error", "/Volumes/SD/secreto")
        return real(*args, **kw)

    monkeypatch.setattr(care, "copy_verified", flaky)
    res = update(env, "luma")
    assert res["success"] is False and "secreto" not in res["error"]
    assert tree(env.sd) == before


def test_failed_restore_keeps_the_only_copy(env, monkeypatch):
    unlocked(env)
    real = care.copy_verified

    def flaky(src, dst, *args, **kw):
        real(src, dst, *args, **kw)
        if os.path.basename(dst) == "boot.firm":
            raise OSError(5, "Input/output error", "/Volumes/SD/x")

    monkeypatch.setattr(care, "copy_verified", flaky)
    break_restore(monkeypatch)
    res = update(env, "luma")
    assert res["success"] is False
    assert "incompleta" in res["error"] and "boot.firm.bak_n3dsm" in res["error"]
    assert (env.sd / "boot.firm.bak_n3dsm").read_bytes() == OLD_LUMA
    assert get_last_progress()["label"] == "Restauração incompleta"
    state = care.get_n3ds_maintenance(str(env.sd))
    assert state["leftovers"]["paths"] == ["boot.firm.bak_n3dsm"]
    assert any("gravação interrompida" in i["text"] for i in state["issues"])


def twilight(env, monkeypatch, tmp_path):
    """Pacote mínimo do TWiLight, baixado pelo mesmo caminho dos outros."""
    pkg = tmp_path / "pkg"
    put(pkg, {"_nds/TWiLightMenu/main.srldr": b"m", "TWiLight Menu.cia": CIA})
    make_nds(pkg / "BOOT.NDS")
    make_nds(pkg / "_nds" / "nds-bootstrap-release.nds")

    def extract(*_a, **_k):
        while env.on_download:
            env.on_download.pop()()
        return str(pkg), {}

    monkeypatch.setattr(care, "_extract_cached", extract)
    return pkg


@pytest.mark.parametrize("flow", ["luma", "godmode9", "twilight", "import"])
@pytest.mark.parametrize("change", ["card", "mset9"])
def test_card_is_checked_again_right_before_writing(env, monkeypatch, tmp_path, flow, change):
    unlocked(env)
    before = tree(env.sd)

    def swap():
        if change == "card":
            env.card["volume_id"] = "B"  # outro cartão, também válido para o fluxo
        else:
            (env.sd / "Nintendo 3DS" / ID0 / f"{ID1}_user-id1").mkdir(parents=True)

    if flow == "import":
        put(env.src, {"jogo.cia": CIA})
        real = care._import_plan_for
        monkeypatch.setattr(care, "_import_plan_for", lambda p: (real(p), swap())[0])
        res = care.import_n3ds_files(str(env.sd), [str(env.src / "jogo.cia")])
    elif flow == "twilight":
        twilight(env, monkeypatch, tmp_path)
        env.on_download.append(swap)
        res = care.install_n3ds_twilight(str(env.sd))
    else:
        env.on_download.append(swap)
        res = update(env, flow)
    assert res["success"] is False
    assert ("trocado" if change == "card" else "MSET9") in res["error"]
    assert tree(env.sd) == before


@pytest.mark.parametrize("boot,text", [(OTHER, "outro programa"), (SB9_FIRM, "SafeB9SInstaller")])
def test_boot_firm_changed_during_the_download_is_refused(env, boot, text):
    unlocked(env)
    env.on_download.append(lambda: put(env.sd, {"boot.firm": boot}))
    assert text in update(env, "luma")["error"]
    assert (env.sd / "boot.firm").read_bytes() == boot and "boot.3dsx" not in tree(env.sd)


def test_import_asks_again_if_the_file_appears_while_hashing(env, monkeypatch):
    put(env.src, {"jogo.cia": CIA})
    real = care._import_plan_for

    def slow(path):
        plan = real(path)
        put(env.sd, {"cias/jogo.cia": b"mine"})
        return plan

    monkeypatch.setattr(care, "_import_plan_for", slow)
    res = care.import_n3ds_files(str(env.sd), [str(env.src / "jogo.cia")])
    assert res["needs_confirm"] and tree(env.sd) == {"cias/jogo.cia": b"mine"}


def test_unrecognized_boot_firm_is_kept(env, monkeypatch, tmp_path):
    unlocked(env, b"FIRM desconhecido")
    res = update(env, "luma")
    assert res["success"] and "boot_anterior.firm" in res["message"]
    files = tree(env.sd)
    assert files["boot.firm"] == LUMA and files["boot_anterior.firm"] == b"FIRM desconhecido"
    # Vale para qualquer pacote que traga um boot.firm.
    put(twilight(env, monkeypatch, tmp_path), {"boot.firm": LUMA})
    put(env.sd, {"boot.firm": OTHER})
    assert "boot_anterior_2.firm" in care.install_n3ds_twilight(str(env.sd))["message"]
    assert (env.sd / "boot_anterior_2.firm").read_bytes() == OTHER


def test_apple_double_of_written_files_is_removed(env):
    meta = b"\x00\x05\x16\x07" + b"x" * 20
    unlocked(env)
    put(env.sd, {"._boot.firm": meta, "luma/._config.ini": meta, "._foto.jpg": meta})
    assert update(env, "luma")["success"]
    left = {f for f in tree(env.sd) if "._" in f}
    assert left == {"luma/._config.ini", "._foto.jpg"}


def test_state_and_versions(env, monkeypatch):
    unlocked(env)
    put(env.sd, {"luma/payloads/GodMode9.firm": GM9, "luma/screenshots/a.bmp": b"BM"})
    monkeypatch.setitem(care.PINNED_GODMODE9_FIRM, hashlib.sha256(GM9).hexdigest(), "v2.2.3")
    monkeypatch.setattr(care, "current_version", lambda k: {"tag": {"n3ds_luma": "v13.5"}.get(k, "v2.2.3")})
    out = care.get_n3ds_maintenance(str(env.sd))
    assert out["luma"] == {"installed": "v13.0.1", "latest_known": "v13.5", "state": "update"}
    assert out["godmode9"]["state"] == "current"
    assert out["screenshots"] == {"count": 1, "total_bytes": 2}
    assert out["nintendo_3ds"] == {"exists": False, "total_bytes": None}
    (env.sd / "boot.firm").write_bytes(LUMA[:-1] + b"x")
    assert care.get_n3ds_maintenance(str(env.sd))["luma"]["state"] == "corrupt"


def test_pinned_godmode9_matches_pin_tag():
    from core.cache import PIN_META

    assert PIN_META["n3ds_godmode9"]["tag"] in care.PINNED_GODMODE9_FIRM.values()


# --- Pasta Nintendo 3DS -------------------------------------------------------


def test_backup_folder_is_verified_and_hides_ids(env):
    files = {f"Nintendo 3DS/{ID0}/{ID1}/title/a.app": b"a" * 10, "Nintendo 3DS/Private/b": b"b"}
    put(env.sd, files)
    before = tree(env.sd)
    logs = []
    res = care.backup_n3ds_folder(str(env.sd), log_callback=logs.append)
    assert res["success"] and res["files"] == 2
    (folder,) = env.desktop.iterdir()
    assert {f"Nintendo 3DS/{k}": v for k, v in tree(folder).items()} == files
    assert ID0 not in str(res) + str(logs) and tree(env.sd) == before


def test_backup_folder_leaves_nothing_when_cancelled_or_failed(env, monkeypatch):
    put(env.sd, {f"Nintendo 3DS/{ID0}/a": b"a"})
    env.free["bytes"] = 1
    assert "Espaço" in care.backup_n3ds_folder(str(env.sd))["error"]
    env.free["bytes"] = 8 * 1024**3

    def cancel():
        raise OperationCancelled()

    monkeypatch.setattr(care, "check_cancelled", cancel)
    with pytest.raises(OperationCancelled):
        care.backup_n3ds_folder(str(env.sd))
    assert list(env.desktop.iterdir()) == []


def test_read_error_keeps_what_was_copied_in_an_incomplete_folder(env, monkeypatch):
    put(env.sd, {f"Nintendo 3DS/{ID0}/{n}": n.encode() for n in ("a", "b", "c")})
    real = care._copy_verified_cancellable

    def flaky(src, dst, tracker):
        if os.path.basename(src) == "b":
            raise OSError(5, "Input/output error", src)
        real(src, dst, tracker)

    monkeypatch.setattr(care, "_copy_verified_cancellable", flaky)
    before = tree(env.sd)
    logs = []
    res = care.backup_n3ds_folder(str(env.sd), log_callback=logs.append)
    assert res["success"] is False and res["incomplete"] is True
    assert (res["files"], res["verified"]) == (2, 2) and "2 de 3" in res["error"]
    (folder,) = env.desktop.iterdir()
    assert folder.name.endswith("_INCOMPLETO") and res["dest"].endswith(folder.name)
    assert tree(folder) == {f"{ID0}/a": b"a", f"{ID0}/c": b"c"}
    assert ID0 not in str(res) + str(logs) and tree(env.sd) == before


def test_missing_files_never_get_the_final_name(env, monkeypatch):
    put(env.sd, {f"Nintendo 3DS/{ID0}/a": b"a"})
    monkeypatch.setattr(care, "_folder_size", lambda _r: (2, 2))
    res = care.backup_n3ds_folder(str(env.sd))
    assert "Faltaram arquivos na cópia em relação ao que existe no cartão." in res["error"]
    (folder,) = env.desktop.iterdir()
    assert res["success"] is False and folder.name.endswith("_INCOMPLETO")


def test_folder_copy_is_checked_against_the_media(env, monkeypatch):
    put(env.sd, {f"Nintendo 3DS/{ID0}/a": b"a"})
    monkeypatch.setattr(care, "sha256_from_media", lambda *_a: "0" * 64)
    res = care.backup_n3ds_folder(str(env.sd))
    assert res["success"] is False and "releitura" in res["error"]
    assert list(env.desktop.iterdir()) == []  # nada conferido, nada a guardar


def test_unreadable_folder_is_not_a_complete_backup(env, monkeypatch):
    put(env.sd, {f"Nintendo 3DS/{ID0}/a": b"a"})

    def walk(root, onerror=None):
        onerror(OSError(5, "Input/output error", ID0))
        return iter(())

    monkeypatch.setattr(care.os, "walk", walk)
    res = care.backup_n3ds_folder(str(env.sd))
    assert res["success"] is False and ID0 not in res["error"]
    assert list(env.desktop.iterdir()) == []


# --- Importação ---------------------------------------------------------------


def test_import_places_files_and_asks_before_replacing(env):
    put(env.src, {"jogo.cia": CIA, "app.3dsx": APP, "app.smdh": b"icon"})
    paths = [str(env.src / "jogo.cia"), str(env.src / "app.3dsx")]
    res = care.import_n3ds_files(str(env.sd), paths)
    assert res["success"] and "FBI" in res["message"]
    assert res["message"].startswith("3 arquivos copiados para o cartão do 3DS.")
    assert tree(env.sd) == {"cias/jogo.cia": CIA, "3ds/app/app.3dsx": APP, "3ds/app/app.smdh": b"icon"}
    (env.src / "jogo.cia").write_bytes(CIA + b"2")
    res = care.import_n3ds_files(str(env.sd), paths)
    assert res["needs_confirm"] and "cias/jogo.cia" in res["conflicts"]
    assert (env.sd / "cias/jogo.cia").read_bytes() == CIA
    assert care.import_n3ds_files(str(env.sd), paths, overwrite=True)["success"]
    assert (env.sd / "cias/jogo.cia").read_bytes() == CIA + b"2"


def test_import_refuses_bad_input(env, monkeypatch):
    put(env.src, {"a.cia": b"nope", "a.3dsx": b"nope", "a.txt": b"x", "x/j.cia": CIA, "y/J.cia": CIA})
    for name in ("a.cia", "a.3dsx", "a.txt", "sumiu.cia", "x"):
        assert care.import_n3ds_files(str(env.sd), [str(env.src / name)])["success"] is False, name
    for bad in (None, [], "a.cia", [1], ["a\0"]):
        assert care.import_n3ds_files(str(env.sd), bad)["success"] is False
    both = [str(env.src / "x/j.cia"), str(env.src / "y/J.cia")]
    assert "mesmo nome" in care.import_n3ds_files(str(env.sd), both)["error"]
    monkeypatch.setattr(care, "_FAT32_MAX_FILE", 4)
    assert "4 GB" in care.import_n3ds_files(str(env.sd), both[:1])["error"]
    assert tree(env.sd) == {}


@pytest.mark.parametrize("stop_at", [1, 3, 5])
def test_import_can_be_cancelled_inside_a_large_file(env, monkeypatch, stop_at):
    """Cancela no SHA-256 da origem, no meio da cópia e na releitura do cartão."""
    put(env.src, {"jogo.cia": CIA})
    put(env.sd, {"cias/jogo.cia": b"mine"})
    calls = []

    def check():
        calls.append(1)
        if len(calls) == stop_at:
            raise OperationCancelled()

    monkeypatch.setattr(care, "check_cancelled", check)
    with pytest.raises(OperationCancelled):
        care.import_n3ds_files(str(env.sd), [str(env.src / "jogo.cia")], overwrite=True)
    assert tree(env.sd) == {"cias/jogo.cia": b"mine"}


def test_every_slow_step_of_the_import_listens_to_cancel(env, monkeypatch):
    put(env.src, {"jogo.cia": CIA, "app.3dsx": APP})
    seen = []
    real = care.copy_verified

    def spy(*args, **kw):
        seen.append(kw.get("cancel_check"))
        return real(*args, **kw)

    monkeypatch.setattr(care, "copy_verified", spy)
    assert care.import_n3ds_files(str(env.sd), [str(env.src / "jogo.cia")])["success"]
    assert seen == [care.check_cancelled]

    def cancel():
        raise OperationCancelled()

    monkeypatch.setattr(care, "check_cancelled", cancel)
    for name in ("jogo.cia", "app.3dsx"):
        with pytest.raises(OperationCancelled):
            care._import_plan_for(str(env.src / name))


@pytest.mark.parametrize(
    "name,ok",
    [
        ("a.cia", True), ("a:b.cia", False), ("a.", False), ("..", False), ("a/b", False),
        ("con", False), ("CON.cia", False), ("aux.tar.cia", False), ("nul .cia", False),
        ("prn.3dsx", False), ("Com1.cia", False), ("lpt9.3dsx", False),
        ("com0.cia", True), ("com10.cia", True), ("console.cia", True),
    ],
)
def test_fat_names(name, ok):
    assert care._safe_component(name) is ok


@pytest.mark.parametrize("name", ["foo .3dsx", "foo..3dsx", "nul.3dsx", "com1.cia"])
def test_import_refuses_names_the_card_cannot_hold(env, name):
    put(env.src, {name: CIA if name.endswith(".cia") else APP})
    res = care.import_n3ds_files(str(env.sd), [str(env.src / name)])
    assert res["success"] is False and "Renomeie" in res["error"]
    assert tree(env.sd) == {}


# --- Capturas e TWiLight ------------------------------------------------------


def _valid_bmp():
    bmp = b"BM" + struct.pack("<IHHI", 62, 0, 0, 54)
    return bmp + struct.pack("<IiiHHIIiiII", 40, 2, 1, 1, 24, 0, 8, 0, 0, 0, 0) + b"\x01\x02\x03\x04\x05\x06\0\0"


def test_export_screenshots(env):
    put(env.sd, {"luma/screenshots/ok.bmp": _valid_bmp(), "luma/screenshots/ruim.bmp": b"BMx"})
    before = tree(env.sd)
    res = care.export_n3ds_screenshots(str(env.sd))
    assert res["success"] and res["exported"] == 1
    assert res["message"].startswith("1 captura exportada em PNG para ")
    assert res["message"].endswith(" 1 captura ignorada por BMP inválido.")
    (folder,) = env.desktop.iterdir()
    assert [p.name for p in folder.iterdir()] == ["ok.png"]
    assert (folder / "ok.png").read_bytes().startswith(b"\x89PNG") and tree(env.sd) == before


def test_export_screenshots_refuses_full_disk(env):
    put(env.sd, {"luma/screenshots/ok.bmp": _valid_bmp()})
    env.free["bytes"] = 1024
    res = care.export_n3ds_screenshots(str(env.sd))
    assert res["success"] is False and "Espaço insuficiente" in res["error"]
    assert list(env.desktop.iterdir()) == []


def test_export_screenshots_cleans_staging_on_cancel(env, monkeypatch):
    bmp = _valid_bmp()
    put(env.sd, {"luma/screenshots/a.bmp": bmp, "luma/screenshots/b.bmp": bmp})
    calls = 0

    def cancel_second():
        nonlocal calls
        calls += 1
        if calls >= 2:
            raise OperationCancelled("cancelado")

    monkeypatch.setattr(care, "check_cancelled", cancel_second)
    with pytest.raises(OperationCancelled):
        care.export_n3ds_screenshots(str(env.sd))
    assert list(env.desktop.iterdir()) == []


def test_export_screenshots_preserves_partial_on_write_oserror(env, monkeypatch):
    bmp = _valid_bmp()
    put(env.sd, {"luma/screenshots/a.bmp": bmp, "luma/screenshots/b.bmp": bmp})
    before = tree(env.sd)
    real_replace = care.os.replace
    calls = 0

    def fail_second(src, dst):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError(28, "No space left on device")
        return real_replace(src, dst)

    monkeypatch.setattr(care.os, "replace", fail_second)
    res = care.export_n3ds_screenshots(str(env.sd))
    assert res["success"] is False and res["incomplete"] is True and res["exported"] == 1
    assert "computador" in res["error"] and "cartão" not in res["error"].split(".")[0]
    (folder,) = env.desktop.iterdir()
    assert folder.name.endswith("_INCOMPLETO")
    assert [p.name for p in folder.iterdir()] == ["a.png"]
    assert (folder / "a.png").read_bytes().startswith(b"\x89PNG")
    assert tree(env.sd) == before


def test_export_screenshots_card_read_error_is_not_reported_as_bad_bmp(env, monkeypatch):
    bmp = _valid_bmp()
    put(env.sd, {"luma/screenshots/a.bmp": bmp, "luma/screenshots/b.bmp": bmp})
    import builtins

    real_open = builtins.open

    def fail_b(path, *args, **kwargs):
        if str(path).endswith("b.bmp"):
            raise OSError(5, "Input/output error")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", fail_b)
    res = care.export_n3ds_screenshots(str(env.sd))
    assert res["success"] is False and res["incomplete"] is True and res["exported"] == 1
    assert "BMP inválido" not in res["error"]
    (folder,) = env.desktop.iterdir()
    assert folder.name.endswith("_INCOMPLETO")
    assert [p.name for p in folder.iterdir()] == ["a.png"]


def test_export_screenshots_rejects_truncated_bmp(env):
    truncated = b"BM" + struct.pack("<IHHI", 54, 0, 0, 54)
    truncated += struct.pack("<IiiHHIIiiII", 40, 400, 240, 1, 24, 0, 0, 0, 0, 0, 0)
    put(env.sd, {"luma/screenshots/cortado.bmp": truncated})
    res = care.export_n3ds_screenshots(str(env.sd))
    assert res["success"] is False and "BMP inválido" in res["error"]
    assert list(env.desktop.iterdir()) == []


def test_twilight_keeps_settings(env, monkeypatch, tmp_path):
    pkg = tmp_path / "pkg"
    put(pkg, {"_nds/TWiLightMenu/main.srldr": b"m", "TWiLight Menu.cia": CIA})
    make_nds(pkg / "BOOT.NDS")
    monkeypatch.setattr(care, "_extract_cached", lambda *a, **k: (str(pkg), {}))
    put(env.sd, {"_nds/TWiLightMenu/settings.ini": b"mine"})
    assert "nds-bootstrap" in care.install_n3ds_twilight(str(env.sd))["error"]
    make_nds(pkg / "_nds" / "nds-bootstrap-release.nds")
    assert care.install_n3ds_twilight(str(env.sd))["success"]
    files = tree(env.sd)
    assert files["_nds/TWiLightMenu/settings.ini"] == b"mine"
    assert files["TWiLight Menu.cia"] == CIA and "BOOT.NDS" in files


def test_twilight_keeps_settings_when_package_includes_default(env, monkeypatch, tmp_path):
    pkg = twilight(env, monkeypatch, tmp_path)
    put(pkg, {"_nds/TWiLightMenu/settings.ini": b"default"})
    put(env.sd, {"_nds/TWiLightMenu/settings.ini": b"mine"})
    assert care.install_n3ds_twilight(str(env.sd))["success"]
    assert (env.sd / "_nds/TWiLightMenu/settings.ini").read_bytes() == b"mine"


@pytest.mark.parametrize("marker", [{"boot.firm": SB9_FIRM}, {"SafeB9SInstaller.bin": b"sb9"}])
def test_twilight_refuses_pending_unlock(env, monkeypatch, tmp_path, marker):
    twilight(env, monkeypatch, tmp_path)
    put(env.sd, marker)
    before = tree(env.sd)
    env.on_download.append(lambda: pytest.fail("não deveria baixar com desbloqueio pendente"))
    res = care.install_n3ds_twilight(str(env.sd))
    assert res["success"] is False and "desbloqueio" in res["error"]
    assert tree(env.sd) == before


@pytest.mark.parametrize("marker", [{"boot.firm": SB9_FIRM}, {"SafeB9SInstaller.bin": b"sb9"}])
def test_twilight_refuses_pending_unlock_after_download(env, monkeypatch, tmp_path, marker):
    twilight(env, monkeypatch, tmp_path)
    env.on_download.append(lambda: put(env.sd, marker))
    res = care.install_n3ds_twilight(str(env.sd))
    assert res["success"] is False and "desbloqueio" in res["error"]
    assert tree(env.sd) == marker


@pytest.mark.parametrize("forbidden", ["luma/config.ini", "gm9/backups/x.bin", "boot9strap/firm0.bak"])
def test_twilight_forbids_luma_and_gm9_paths(env, monkeypatch, tmp_path, forbidden):
    pkg = twilight(env, monkeypatch, tmp_path)
    put(pkg, {forbidden: b"pacote"})
    put(env.sd, {forbidden: b"mine"})
    before = tree(env.sd)
    res = care.install_n3ds_twilight(str(env.sd))
    assert res["success"] is False and "TWiLight Menu++" in res["error"]
    assert tree(env.sd) == before


# --- Ponte --------------------------------------------------------------------


def test_api_locks_types_and_reads_without_preflight(env, monkeypatch):
    api = app_mod.Api()
    sd = str(env.sd)
    pre = []
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(app_mod, "preflight", lambda p, **k: (pre.append(k), (True, "ok", {}))[1])
    put(env.sd, {f"Nintendo 3DS/{ID0}/a": b"a"})
    assert api.get_n3ds_maintenance(sd)["success"] is True
    assert api.backup_n3ds_folder(sd)["success"] is True
    assert api.export_n3ds_screenshots(sd)["success"] is False
    assert pre == []
    assert api.update_n3ds_component(sd, 3)["success"] is False
    assert api.import_n3ds_files(sd, ["x"], "talvez")["success"] is False
    with app_mod.OP_LOCK:
        assert "andamento" in api.get_n3ds_maintenance(sd)["error"]
        assert "andamento" in api.install_n3ds_twilight(sd)["error"]
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: False)
    assert api.get_n3ds_maintenance(sd)["success"] is False
    assert api.pick_n3ds_files()["success"] is False
    assert not app_mod.OP_LOCK.locked()


def test_api_export_screenshots_forwards_partial_fields(env, monkeypatch):
    api = app_mod.Api()
    sd = str(env.sd)
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    bmp = _valid_bmp()
    put(env.sd, {"luma/screenshots/a.bmp": bmp, "luma/screenshots/b.bmp": bmp})
    import builtins

    real_open = builtins.open

    def fail_b(path, *args, **kwargs):
        if str(path).endswith("b.bmp"):
            raise OSError(5, "Input/output error")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", fail_b)
    res = api.export_n3ds_screenshots(sd)
    assert res["success"] is False and res["incomplete"] is True
    assert res["exported"] == 1 and res["dest"].endswith("_INCOMPLETO")
