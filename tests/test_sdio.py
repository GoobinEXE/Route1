import os

from core import sdio


def test_copy_verified_roundtrip(tmp_path):
    src = tmp_path / "src.bin"
    dst = tmp_path / "dst.bin"
    src.write_bytes(b"hello-sd-card" * 100)
    digest = sdio.copy_verified(str(src), str(dst))
    assert dst.read_bytes() == src.read_bytes()
    assert len(digest) == 64


def test_copy_verified_detects_mismatch(tmp_path):
    src = tmp_path / "src.bin"
    dst = tmp_path / "dst.bin"
    src.write_bytes(b"A" * 1024)
    import pytest

    with pytest.raises(RuntimeError, match="Integridade"):
        sdio.copy_verified(str(src), str(dst), expected_sha256="0" * 64)
    assert not dst.exists()
    assert not (tmp_path / "dst.bin.partial").exists()


def test_copy_verified_preserves_existing_on_mismatch(tmp_path):
    """Mismatch deve falhar sem destruir o destino já existente (verify-before-replace)."""
    src = tmp_path / "src.bin"
    dst = tmp_path / "dst.bin"
    src.write_bytes(b"NEW" * 256)
    dst.write_bytes(b"OLD-CONTENT-PRESERVE")
    import pytest

    with pytest.raises(RuntimeError, match="Integridade"):
        sdio.copy_verified(str(src), str(dst), expected_sha256="0" * 64)
    assert dst.read_bytes() == b"OLD-CONTENT-PRESERVE"
    assert not (tmp_path / "dst.bin.partial").exists()


def test_undo_stack_restores_and_syncs(tmp_path, monkeypatch):
    dst = tmp_path / "file.bin"
    bak = tmp_path / "file.bin.bak"
    dst.write_bytes(b"new")
    bak.write_bytes(b"old")
    synced = {"n": 0}
    monkeypatch.setattr(sdio, "sync_volume", lambda p: synced.__setitem__("n", synced["n"] + 1))

    undo = sdio.UndoStack()
    undo.push_restore_file(str(bak), str(dst))
    undo.rollback(mount_path=str(tmp_path))
    assert dst.read_bytes() == b"old"
    assert synced["n"] == 1


def test_preflight_rejects_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(sdio, "get_mounted_drives", lambda: [])
    ok, msg, _ = sdio.preflight(str(tmp_path / "nope"))
    assert ok is False


def test_rollback_keeps_backup_when_restore_fails(tmp_path, monkeypatch):
    """Se a restauração falha, o .bak é a única cópia do original: não pode sumir."""
    dst = tmp_path / "boot.firm"
    bak = tmp_path / "boot.firm.bak"
    dst.write_bytes(b"novo")
    bak.write_bytes(b"original")
    monkeypatch.setattr(sdio, "sync_volume", lambda p: True)

    def denied(_src, _dst):
        raise PermissionError(13, "arquivo em uso")

    monkeypatch.setattr(sdio.os, "replace", denied)
    logs = []
    undo = sdio.UndoStack()
    undo.push_restore_file(str(bak), str(dst))
    failures = undo.rollback(logs.append, mount_path=str(tmp_path))

    assert bak.read_bytes() == b"original"
    assert [(f.target, f.backup) for f in failures] == [(str(dst), str(bak))]
    assert any("boot.firm.bak" in line for line in logs)


def test_rollback_reports_clean_undo_and_failed_removal(tmp_path, monkeypatch):
    monkeypatch.setattr(sdio, "sync_volume", lambda p: True)
    folder = tmp_path / "nova"
    folder.mkdir()
    (folder / "a.bin").write_bytes(b"a")
    undo = sdio.UndoStack()
    undo.push_remove(str(folder))
    undo.push_remove(str(tmp_path / "inexistente"))
    assert undo.rollback() == []
    assert not folder.exists()

    folder.mkdir()

    def denied(*_a, **_k):
        raise PermissionError(13, "arquivo em uso")

    monkeypatch.setattr(sdio.shutil, "rmtree", denied)
    undo.push_remove(str(folder))
    assert [f.target for f in undo.rollback()] == [str(folder)]


def test_copy_verified_cancel_keeps_old_file(tmp_path):
    import pytest

    from core.progress import OperationCancelled

    src = tmp_path / "src.bin"
    dst = tmp_path / "dst.bin"
    src.write_bytes(b"N" * (3 * 1024 * 1024))
    dst.write_bytes(b"antigo")
    calls = {"n": 0}

    def cancel():
        calls["n"] += 1
        if calls["n"] == 6:  # já no meio da cópia, depois do hash da origem
            raise OperationCancelled()

    with pytest.raises(OperationCancelled):
        sdio.copy_verified(str(src), str(dst), cancel_check=cancel)
    assert dst.read_bytes() == b"antigo"
    assert not (tmp_path / "dst.bin.partial").exists()


def test_preflight_for_format_accepts_full_or_readonly_card(tmp_path, monkeypatch):
    drive = {"mount_path": str(tmp_path), "is_removable": True, "free_size_gb": 0,
             "fs_type": "ntfs"}
    monkeypatch.setattr(sdio, "get_mounted_drives", lambda: [drive])
    ok, _msg, found = sdio.preflight(str(tmp_path), for_format=True)
    assert ok is True and found == drive
    assert list(tmp_path.iterdir()) == []  # nenhum arquivo de teste

    drive["is_removable"] = False
    assert sdio.preflight(str(tmp_path), for_format=True)[0] is False


def test_rollback_error_keeps_the_error_when_the_card_is_back(tmp_path):
    new = tmp_path / "novo.bin"
    new.write_bytes(b"x")
    undo = sdio.UndoStack()
    undo.push_remove(str(new))
    error = RuntimeError("falhou")
    assert undo.rollback_error(error, mount_path=str(tmp_path)) is error
    assert not new.exists()


def test_rollback_error_names_what_was_left_and_keeps_cancellation(tmp_path, monkeypatch):
    from core.progress import OperationCancelled

    dst, bak = tmp_path / "boot.nds", tmp_path / "boot.nds.bak"
    bak.write_bytes(b"original")
    undo = sdio.UndoStack()
    undo.push_restore_file(str(bak), str(dst))
    monkeypatch.setattr(sdio.os, "replace", lambda *_a: (_ for _ in ()).throw(OSError(5, "E/S")))
    err = undo.rollback_error(OperationCancelled("Cancelado."), mount_path=str(tmp_path))
    assert isinstance(err, OperationCancelled)
    assert str(err).startswith("Cancelado. Não voltaram ao lugar: boot.nds (original em boot.nds.bak).")
    assert str(tmp_path) not in str(err)
    assert bak.read_bytes() == b"original"


def test_rollback_error_reports_a_card_that_is_gone(tmp_path):
    undo = sdio.UndoStack()
    err = undo.rollback_error(RuntimeError("falhou"), mount_path=str(tmp_path / "sumiu"))
    assert "foi desconectado" in str(err)


def test_rollback_reports_a_backup_that_vanished(tmp_path):
    undo = sdio.UndoStack()
    undo.push_restore_file(str(tmp_path / "boot.nds.bak"), str(tmp_path / "boot.nds"))
    logs = []
    err = undo.rollback_error(RuntimeError("falhou"), logs.append, mount_path=str(tmp_path))
    assert "Veja a Atividade" in str(err)
    assert any("boot.nds não está mais no cartão" in line for line in logs)
