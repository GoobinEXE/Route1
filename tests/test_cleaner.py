"""clean_macos_metadata: remove lixo do macOS mas mantém .fseventsd/no_log (impede o macOS de indexar o SD)."""

import os

import pytest

from core.cleaner import clean_macos_metadata


def test_keeps_prevention_only_fseventsd_and_removes_other_junk(fake_sd):
    (fake_sd / ".fseventsd").mkdir()
    (fake_sd / ".fseventsd" / "no_log").write_bytes(b"")
    (fake_sd / ".Spotlight-V100").mkdir()
    (fake_sd / "._game.nds").write_bytes(b"x")
    clean_macos_metadata(str(fake_sd))
    assert (fake_sd / ".fseventsd" / "no_log").exists()
    assert not (fake_sd / ".Spotlight-V100").exists()
    assert not (fake_sd / "._game.nds").exists()


def test_removes_fseventsd_with_event_logs(fake_sd):
    (fake_sd / ".fseventsd").mkdir()
    (fake_sd / ".fseventsd" / "0000000000a1b2c3").write_bytes(b"log")
    clean_macos_metadata(str(fake_sd))
    assert not (fake_sd / ".fseventsd").exists()


def test_backup_error_never_logs_console_serial(tmp_path, monkeypatch):
    """copytree devolve os caminhos completos no erro; o log só leva a contagem."""
    import shutil

    from core import cleaner

    card = tmp_path / "SD"
    name = "241231_CW12345678_sysnand_00.bin"
    (card / "gm9" / "backups").mkdir(parents=True)
    (card / "gm9" / "backups" / name).write_bytes(b"x")
    home = tmp_path / "home"
    (home / "Desktop").mkdir(parents=True)
    monkeypatch.setattr(cleaner.os.path, "expanduser", lambda p: str(home))

    def broken(src, dst, **_k):
        raise shutil.Error([(f"{src}/backups/{name}", str(dst), "[Errno 5] Input/output error: '"
                             + name + "'")])

    monkeypatch.setattr(cleaner.shutil, "copytree", broken)
    logs = []
    ok, _path = cleaner.backup_drive(str(card), log_callback=logs.append)
    text = "\n".join(logs)
    assert ok is False
    assert "CW12345678" not in text
    assert "1 arquivo falhou ([Errno 5] Input/output error)" in text


def test_trash_is_preserved(fake_sd, monkeypatch):
    from core import cleaner

    # O dot_clean do macOS é do sistema; aqui vale a varredura do app.
    monkeypatch.setattr(cleaner.subprocess, "run", lambda *a, **k: None)
    for trash in (".Trashes", ".Trash"):
        (fake_sd / trash / "501").mkdir(parents=True)
        (fake_sd / trash / "501" / "foto.jpg").write_bytes(b"x")
        (fake_sd / trash / "501" / "._foto.jpg").write_bytes(b"m")
    ok, _msg = clean_macos_metadata(str(fake_sd))
    assert ok is True
    for trash in (".Trashes", ".Trash"):
        assert (fake_sd / trash / "501" / "foto.jpg").is_file()
        assert (fake_sd / trash / "501" / "._foto.jpg").is_file()


def test_count_only_includes_removed_items(fake_sd, monkeypatch):
    from core import cleaner

    (fake_sd / ".Spotlight-V100").mkdir()
    (fake_sd / ".DS_Store").write_bytes(b"x")

    def refuse(path, **kwargs):
        assert not kwargs.get("ignore_errors")
        raise OSError("denied")

    monkeypatch.setattr(cleaner.shutil, "rmtree", refuse)
    _ok, msg = clean_macos_metadata(str(fake_sd))
    assert msg.startswith("1 ")


@pytest.mark.parametrize("when", ["between_items", "inside_folder", "inside_file"])
def test_backup_cancel(tmp_path, monkeypatch, when):
    from core import cleaner, progress

    card = tmp_path / "SD"
    (card / "folder").mkdir(parents=True)
    for i in range(4):
        (card / "folder" / f"{i}.bin").write_bytes(b"x" * 64)
    home = tmp_path / "home"
    (home / "Desktop").mkdir(parents=True)
    monkeypatch.setattr(cleaner.os.path, "expanduser", lambda p: str(home))
    monkeypatch.setattr(cleaner, "_COPY_CHUNK_BYTES", 16)

    if when == "between_items":
        logger = lambda m: progress.request_cancel() if "Copiando" in m else None
    else:
        logger = None
        real = progress.check_cancelled
        calls = {"n": 0}
        # "inside_folder" cancela ao começar o 2.º arquivo; "inside_file", no meio do 1.º.
        limit = {"inside_folder": 12, "inside_file": 7}[when]

        def counting():
            calls["n"] += 1
            if calls["n"] == limit:
                progress.request_cancel()
            real()

        monkeypatch.setattr(cleaner, "check_cancelled", counting)

    progress.begin_operation("backup")
    try:
        with pytest.raises(progress.OperationCancelled):
            cleaner.backup_drive(str(card), log_callback=logger)
    finally:
        progress.end_operation()

    copied = list((home / "Desktop").rglob("*.bin"))
    assert len(copied) < 4
    assert all(p.stat().st_size == 64 for p in copied)


def test_backup_copies_content_and_mtime(tmp_path, monkeypatch):
    from core import cleaner

    card = tmp_path / "SD"
    (card / "folder").mkdir(parents=True)
    source = card / "folder" / "a.bin"
    source.write_bytes(b"abc" * 100)
    os.utime(source, (1_600_000_000, 1_600_000_000))
    home = tmp_path / "home"
    (home / "Desktop").mkdir(parents=True)
    monkeypatch.setattr(cleaner.os.path, "expanduser", lambda p: str(home))
    ok, path = cleaner.backup_drive(str(card))
    assert ok is True
    copy = os.path.join(path, "folder", "a.bin")
    assert open(copy, "rb").read() == source.read_bytes()
    assert int(os.path.getmtime(copy)) == 1_600_000_000
