"""Ponte da área 3DS: tipos, trava, redação e formato das respostas."""

from __future__ import annotations

import os
import sys
import types

import pytest

import app as app_mod
from core import dspico, dspico_uf2

SERIAL = "CW12345678"
BACKUP = f"201231_{SERIAL}_sysnand_000.bin"


@pytest.fixture
def api():
    return app_mod.Api()


@pytest.fixture
def sd(tmp_path, monkeypatch):
    card = tmp_path / "SD"
    card.mkdir()
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    return card


@pytest.fixture
def pre(monkeypatch):
    calls = []

    def fake(path, *, min_free_mb=32, **_k):
        calls.append(min_free_mb)
        return True, "ok", {}

    monkeypatch.setattr(app_mod, "preflight", fake)
    return calls


@pytest.fixture
def core(monkeypatch):
    """Módulos do core com as assinaturas do contrato."""
    seen = {}

    def recommend(model, version_text, has_dspico):
        seen["recommend"] = (model, version_text, has_dspico)
        return {"success": True, "already_cfw": False, "primary": None,
                "alternatives": [], "notes": []}

    def inspect_n3ds(mount_path):
        seen["locked"] = app_mod.OP_LOCK.locked()
        return {"success": True, "stage": "empty",
                "issues": [{"level": "warn", "text": f"veja {BACKUP}"}]}

    def prepare_method(mount_path, method, model="", version_text="",
                       replace_existing=False, log_callback=None):
        seen["prepare"] = (method, model, version_text, replace_existing)
        log_callback("copiando")
        if not replace_existing:
            return {"success": False, "needs_confirm": True, "error": "Já existe /luma/."}
        return {"success": True, "message": "pronto"}

    def copy_backups(mount_path, log_callback=None):
        log_callback(f"copiando /gm9/backups/{BACKUP}")
        return {"success": True, "message": f"ok {BACKUP}", "files": 3, "verified": 2,
                "dest": os.path.join(os.path.expanduser("~"), "Desktop", "3DS"),
                "names": [BACKUP], "sysnand_verified": True,
                "warnings": [f"sem .sha: {BACKUP}"]}

    mod = types.ModuleType("core.n3ds")
    mod.inspect_n3ds = inspect_n3ds
    mod.prepare_method = prepare_method
    mod.install_luma_phase = lambda m, log_callback=None: (True, "luma ok")

    def prepare_finalize(mount_path, luma_confirmed=False, log_callback=None):
        seen["finalize"] = luma_confirmed
        return {"success": True, "message": "finalização pronta"}

    mod.prepare_finalize = prepare_finalize
    mod.copy_backups = copy_backups
    methods = types.ModuleType("core.n3ds_methods")
    methods.recommend = recommend
    monkeypatch.setitem(sys.modules, "core.n3ds", mod)
    monkeypatch.setitem(sys.modules, "core.n3ds_methods", methods)
    mod.seen = seen
    return mod


def logs():
    return " ".join(e["msg"] for e in app_mod.SYSTEM_LOGS)


def test_recommendation_types(api, core):
    res = api.get_n3ds_recommendation("new", " Ver. 11.17.0-50U ", True)
    assert res["success"] is True
    assert core.seen["recommend"] == ("new", "Ver. 11.17.0-50U", True)
    api.get_n3ds_recommendation("old", "11.4.0-37E", "false")
    assert core.seen["recommend"][2] is False
    for args in (
        ("lite", "11.4.0-37E", False),
        (None, "11.4.0-37E", False),
        ("old", "", False),
        ("", "11.4.0-37E", False),
        ("", "", False),
        ("lite", "", True),
        ("", None, True),
        ("old", 11, False),
        ("old", "x" * 65, False),
        ("old", "11\0", False),
        ("old", "11.4.0-37E", None),
        ("old", "11.4.0-37E", "talvez"),
    ):
        res = api.get_n3ds_recommendation(*args)
        assert res["success"] is False and res["error"], args


def test_recommendation_with_dspico_accepts_empty(api, core):
    assert api.get_n3ds_recommendation("", "", True)["success"] is True
    assert core.seen["recommend"] == ("", "", True)
    # Versão preenchida segue para o core, que recusa a inválida.
    api.get_n3ds_recommendation("", "lixo", True)
    assert core.seen["recommend"] == ("", "lixo", True)


def test_inspect_holds_lock_and_redacts(api, core, sd):
    res = api.inspect_n3ds_sd(str(sd))
    assert res["success"] is True and core.seen["locked"] is True
    assert SERIAL not in str(res)
    assert not app_mod.OP_LOCK.locked()
    with app_mod.OP_LOCK:
        assert "andamento" in api.inspect_n3ds_sd(str(sd))["error"]
    assert api.inspect_n3ds_sd(5)["success"] is False


def test_unsafe_mount_is_refused(api, core, monkeypatch, tmp_path):
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: False)
    p = str(tmp_path)
    for res in (
        api.inspect_n3ds_sd(p),
        api.prepare_n3ds_sd(p, "ntrboot", "old", "", False),
        api.install_n3ds_luma(p),
        api.prepare_n3ds_finalize(p),
        api.copy_n3ds_backups(p),
    ):
        assert res["success"] is False and "removível" in res["error"]


def test_prepare_confirm_flow(api, core, sd, pre):
    res = api.prepare_n3ds_sd(str(sd), "ntrboot", "old", "")
    assert res["success"] is False and res["needs_confirm"] is True and res["error"]
    res = api.prepare_n3ds_sd(str(sd), "ntrboot", "old", "", True)
    assert res == {"success": True, "message": "pronto"}
    assert core.seen["prepare"] == ("ntrboot", "old", "", True)
    for args in (
        ("", "old", "", True),
        ("ntrboot", "xl", "", True),
        ("ntrboot", "old", None, True),
        ("ntrboot", "old", "", "talvez"),
        ("ntrboot", "old", "", [1]),
    ):
        assert api.prepare_n3ds_sd(str(sd), *args)["success"] is False, args


def test_luma_and_finalize(api, core, sd, pre):
    assert api.install_n3ds_luma(str(sd)) == {
        "success": True, "message": "luma ok", "error": None}


def test_finalize_needs_native_true_before_any_write(api, core, sd, pre):
    (sd / "luma").mkdir()
    for args in ((), (False,)):
        res = api.prepare_n3ds_finalize(str(sd), *args)
        assert res["success"] is False and res["needs_confirm"] is True
        assert "SELECT" in res["error"]
    for bad in ("true", 1, None, [True]):
        res = api.prepare_n3ds_finalize(str(sd), bad)
        assert res["success"] is False and "needs_confirm" not in res
    # Nem o preflight (que grava um arquivo de teste) rodou.
    assert pre == [] and "finalize" not in core.seen
    res = api.prepare_n3ds_finalize(str(sd), True)
    assert res["success"] is True and core.seen["finalize"] is True
    assert pre == [1536]


def test_finalize_passes_core_needs_confirm(api, core, sd, pre):
    core.prepare_finalize = lambda m, luma_confirmed=False, log_callback=None: {
        "success": False, "needs_confirm": True, "error": "confirme"}
    res = api.prepare_n3ds_finalize(str(sd), True)
    assert res["needs_confirm"] is True and res["error"] == "confirme"


def test_copy_backups_reads_only_and_hides_serial(api, core, sd, pre):
    app_mod.SYSTEM_LOGS.clear()
    res = api.copy_n3ds_backups(str(sd))
    assert res["success"] is True
    assert (res["files"], res["verified"]) == (3, 2)
    assert res["dest"].startswith("~")
    assert "names" not in res
    assert res["sysnand_verified"] is True
    assert res["warnings"] == ["sem .sha: [backup do console]"]
    assert pre == []  # sem teste de escrita no cartão
    assert SERIAL not in str(res) and SERIAL not in logs()


def test_copy_backups_unverified_sysnand(api, core, sd, pre):
    core.copy_backups = lambda m, log_callback=None: {
        "success": False, "error": f"{BACKUP} sem .sha", "files": 1, "verified": 0,
        "sysnand_verified": "sim", "warnings": None}
    res = api.copy_n3ds_backups(str(sd))
    assert res["success"] is False and SERIAL not in res["error"]
    assert res["sysnand_verified"] is False and res["warnings"] == []


def test_copy_backups_exception_hides_serial(api, core, sd, pre):
    app_mod.SYSTEM_LOGS.clear()

    def boom(mount_path, log_callback=None):
        raise OSError(5, "Input/output error", f"/Volumes/SD/gm9/backups/{BACKUP}")

    core.copy_backups = boom
    res = api.copy_n3ds_backups(str(sd))
    assert res["success"] is False and "Input/output" in res["error"]
    assert SERIAL not in str(res) and SERIAL not in logs()
    assert not app_mod.OP_LOCK.locked()


class Picker:
    def __init__(self, result):
        self.result = result

    def open_files(self, **_k):
        return self.result


def test_pick_uf2(api):
    assert api.pick_n3ds_uf2_file()["success"] is False
    api.set_file_picker(Picker((True, [])))
    assert api.pick_n3ds_uf2_file()["cancelled"] is True
    home = os.path.expanduser("~")
    api.set_file_picker(Picker((False, [os.path.join(home, "x.uf2")])))
    res = api.pick_n3ds_uf2_file()
    assert res["path"].startswith("~") and home not in res["path"]


def test_check_uf2(api, tmp_path, monkeypatch):
    bad = tmp_path / "a.uf2"
    bad.write_bytes(b"x" * 512)
    assert api.check_n3ds_uf2(str(bad))["success"] is False
    assert api.check_n3ds_uf2(None)["success"] is False
    # O caminho volta da UI como ~/…
    monkeypatch.setattr(app_mod, "expand_user_path", lambda p: str(bad))
    assert "UF2" in api.check_n3ds_uf2("~/a.uf2")["error"]


def test_flash_requires_listed_volume_and_lock(api, tmp_path, monkeypatch):
    src = tmp_path / "a.uf2"
    src.write_bytes(b"x")
    vol = tmp_path / "RPI-RP2"
    vol.mkdir()
    seen = []

    def fake(volume, path, log_callback=None):
        seen.append((volume, path, app_mod.OP_LOCK.locked()))
        return {"success": True, "message": "gravado", "error": None}

    monkeypatch.setattr(dspico_uf2, "flash_known_uf2", fake)
    monkeypatch.setattr(dspico, "list_rp2_volumes", lambda: [])
    assert api.flash_n3ds_uf2(str(vol), str(src))["success"] is False
    assert seen == []
    monkeypatch.setattr(
        dspico, "list_rp2_volumes", lambda: [{"name": "v", "mount_path": str(vol)}]
    )
    res = api.flash_n3ds_uf2(str(vol), str(src))
    assert res == {"success": True, "message": "gravado", "error": None}
    assert seen == [(str(vol), str(src), True)]
    with app_mod.OP_LOCK:
        assert "andamento" in api.flash_n3ds_uf2(str(vol), str(src))["error"]
    assert api.flash_n3ds_uf2(None, str(src))["success"] is False
    assert api.flash_n3ds_uf2(str(vol), ["a"])["success"] is False
    assert not app_mod.OP_LOCK.locked()


def test_flash_passes_uncertain(api, tmp_path, monkeypatch):
    src = tmp_path / "a.uf2"
    src.write_bytes(b"x")
    monkeypatch.setattr(dspico, "resolve_rp2_volume", lambda p: p)
    monkeypatch.setattr(
        dspico_uf2,
        "flash_known_uf2",
        lambda *a, **k: {"success": False, "message": None, "error": "Enviado",
                         "uncertain": True},
    )
    assert api.flash_n3ds_uf2("/Volumes/RPI-RP2", str(src)) == {
        "success": False, "message": None, "error": "Enviado", "uncertain": True}


def test_op_labels():
    from core.progress import OP_LABELS_PT

    assert {
        "prepare_n3ds_sd", "install_n3ds_luma", "prepare_n3ds_finalize",
        "copy_n3ds_backups", "flash_n3ds_uf2",
    } <= set(OP_LABELS_PT)


@pytest.mark.parametrize("marker", ["boot.firm", "Luma"])
@pytest.mark.parametrize(
    "call",
    [
        lambda a, p: a.setup_dspico(p),
        lambda a, p: a.organize_dspico(p, "games"),
        lambda a, p: a.setup_nand_dump(p, True),
        lambda a, p: a.setup_unlaunch(p),
        lambda a, p: a.setup_hiya(p),
        lambda a, p: a.setup_r4(p),
        lambda a, p: a.setup_gei(p),
        lambda a, p: a.setup_gei_akmenu(p),
        lambda a, p: a.quarantine_dcim(p),
    ],
)
def test_other_console_setup_refuses_unlocked_3ds_card(api, sd, pre, marker, call):
    if marker == "boot.firm":
        (sd / marker).write_bytes(b"FIRM")
    else:
        (sd / marker).mkdir()
    before = sorted(p.name for p in sd.iterdir())
    result = call(api, str(sd))
    assert result["success"] is False
    assert "Nintendo 3DS" in result["error"]
    assert pre == []  # recusa antes do preflight, que grava um arquivo de teste
    assert sorted(p.name for p in sd.iterdir()) == before
    assert not app_mod.OP_LOCK.locked()


def test_plain_3ds_folder_does_not_block_other_consoles(sd):
    """O 3DS cria "Nintendo 3DS" em qualquer cartão; sozinha ela não prova nada."""
    from core.n3ds_card import is_unlocked_card

    (sd / "Nintendo 3DS").mkdir()
    assert is_unlocked_card(str(sd)) is False


def test_n3ds_text_hides_id_folders():
    id0 = "0123456789abcdef" * 2
    assert id0 not in app_mod._n3ds_text(f"Nintendo 3DS/{id0}/title")
    assert "CW12345678" not in app_mod._n3ds_text("erro em CW12345678_nand.bin")


def test_format_sd_works_on_full_card(api, sd, monkeypatch):
    from core import disks

    seen = {}
    monkeypatch.setattr(app_mod, "preflight",
                        lambda p, **k: (seen.update(k) or True, "ok", {}))
    monkeypatch.setattr(disks, "get_format_plan", lambda p, prof: {"cluster_bytes": 65536})
    monkeypatch.setattr(disks, "format_sd_card",
                        lambda p, profile="default": (True, f"formatado {profile}"))
    result = api.format_sd(str(sd), "n3ds")
    assert result["success"] is True and "n3ds" in result["message"]
    assert seen == {"for_format": True}


def test_format_plan_warns_about_3ds_data(api, sd, monkeypatch):
    from core import disks

    monkeypatch.setattr(disks, "get_format_plan",
                        lambda p, prof: {"success": True, "warnings": ["GPT"]})
    assert api.get_format_plan(str(sd))["warnings"] == ["GPT"]

    (sd / "Nintendo 3DS").mkdir()
    first, second = api.get_format_plan(str(sd))["warnings"]
    assert "jogos instalados" in first and second == "GPT"

    (sd / "gm9" / "backups").mkdir(parents=True)
    (sd / "gm9" / "backups" / BACKUP).write_bytes(b"x")
    first = api.get_format_plan(str(sd))["warnings"][0]
    assert "gm9/backups" in first and SERIAL not in first


def test_download_n3ds_uf2_holds_lock_and_supports_cancel(api, tmp_path, monkeypatch):
    from core import progress

    out = tmp_path / "hybrid.uf2"
    out.write_bytes(b"uf2")
    with app_mod.OP_LOCK:
        res = api.download_n3ds_uf2(True)
    assert res["success"] is False and "andamento" in res["error"]

    seen = {}

    def fake_download(log_callback=None):
        seen["locked"] = app_mod.OP_LOCK.locked()
        seen["active"] = progress.operation_active()
        seen["cancel"] = api.cancel_op()
        seen["cancelled"] = progress.is_cancelled()
        return {"success": True, "path": str(out), "label": "híbrido", "sha256": "0" * 64, "size": 3}

    monkeypatch.setattr(dspico_uf2, "download_hybrid_uf2", fake_download)
    res = api.download_n3ds_uf2(True)
    assert res["success"] is True
    assert seen["locked"] is True and seen["active"] is True
    assert seen["cancel"]["message"] == "Cancelamento pedido."
    assert seen["cancelled"] is True
    assert not app_mod.OP_LOCK.locked()
    assert not progress.operation_active()


def test_request_cancel_if_active_is_noop_when_idle():
    from core import progress

    progress.end_operation()
    assert progress.request_cancel_if_active() is False
    assert progress.is_cancelled() is False
