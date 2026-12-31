"""Redação de paths com home do usuário."""

import os

import pytest

from core import privacy
from core.logging_util import emit_log


def test_redact_path_replaces_home(monkeypatch, tmp_path):
    home = str(tmp_path / "homeuser")
    os.makedirs(home, exist_ok=True)
    monkeypatch.setattr(privacy, "_home_prefixes", lambda: (home,))

    target = os.path.join(home, "Desktop", "Backup_SD")
    assert privacy.redact_path(target) == "~/Desktop/Backup_SD"
    assert privacy.redact_path(home) == "~"
    assert privacy.redact_path("/Volumes/SDCARD") == "/Volumes/SDCARD"


def test_redact_text_in_messages(monkeypatch, tmp_path):
    home = str(tmp_path / "alice")
    os.makedirs(home, exist_ok=True)
    monkeypatch.setattr(privacy, "_home_prefixes", lambda: (home,))

    msg = f"Backup concluído em: {home}/Desktop/Backup_X (3 itens)"
    out = privacy.redact_text(msg)
    assert home not in out
    assert "~/Desktop/Backup_X" in out


def test_emit_log_redacts(monkeypatch, tmp_path, capsys):
    home = str(tmp_path / "bob")
    os.makedirs(home, exist_ok=True)
    monkeypatch.setattr(privacy, "_home_prefixes", lambda: (home,))
    seen = []
    emit_log(seen.append, f"Origem: {home}/Downloads/R4")
    assert seen[0].startswith("Origem: ~/Downloads")
    assert home not in seen[0]
    assert home not in capsys.readouterr().out


def test_expand_user_path_roundtrip(monkeypatch, tmp_path):
    home = str(tmp_path / "carol")
    os.makedirs(home, exist_ok=True)

    def _expand(p):
        if isinstance(p, str) and p.startswith("~"):
            return home + p[1:]
        return p

    monkeypatch.setattr(os.path, "expanduser", _expand)
    assert privacy.expand_user_path("~/Downloads/R4") == os.path.join(
        home, "Downloads", "R4"
    )


def test_api_backup_message_redacts_home(monkeypatch, tmp_path):
    import app as app_mod

    home = str(tmp_path / "dave")
    os.makedirs(home, exist_ok=True)
    monkeypatch.setattr(app_mod, "is_safe_mount_path", lambda p: True)
    monkeypatch.setattr(app_mod, "preflight", lambda *a, **k: (True, "ok", {}))
    backup_dir = os.path.join(home, "Desktop", "Backup_SD_1")
    monkeypatch.setattr(
        app_mod, "backup_drive", lambda *a, **k: (True, backup_dir)
    )
    monkeypatch.setattr(app_mod, "redact_path", lambda p: privacy.redact_path(p))
    monkeypatch.setattr(privacy, "_home_prefixes", lambda: (home,))

    # app.redact_path is imported by name — patch module function used by app
    monkeypatch.setattr(
        "core.privacy._home_prefixes",
        lambda: (home,),
    )
    # Re-bind app's redact_path to use updated prefixes via privacy module
    from core.privacy import redact_path as rp

    monkeypatch.setattr(app_mod, "redact_path", rp)

    api = app_mod.Api()
    fake = tmp_path / "SD"
    fake.mkdir()
    res = api.backup(str(fake))
    assert res["success"] is True
    assert home not in res["message"]
    assert "~/Desktop/Backup_SD_1" in res["message"]


# --- Origem de rede (NAS) -------------------------------------------------

MAC_MOUNTS = (
    "/dev/disk3s1s1 on / (apfs, sealed, local)\n"
    "/dev/disk4s1 on /Volumes/DSPICO (msdos, local, nodev)\n"
    "//ana@cofre.local/Meus%20Jogos on /Volumes/Meus Jogos (smbfs, nodev, nosuid)\n"
    "cofre:/export/roms on /Volumes/roms (nfs, nodev)\n"
)


@pytest.fixture
def mounts(monkeypatch):
    """Tabela de montagem controlada, sem estado de outros testes."""
    table = {"now": set()}
    monkeypatch.setattr(privacy, "_seen_network", set())
    monkeypatch.setattr(privacy, "_last_mount_scan", None)
    monkeypatch.setattr(privacy, "_read_mount_table", lambda: set(table["now"]))
    return table


def test_parse_mount_table_only_network():
    found = privacy._parse_mount_table(MAC_MOUNTS, proc=False)
    assert "/Volumes/Meus Jogos" in found
    assert "/Volumes/roms" in found
    assert "/Volumes/DSPICO" not in found

    linux = (
        "/dev/sdb1 /media/SD vfat rw 0 0\n"
        "//cofre/jogos /mnt/meu\\040nas cifs rw 0 0\n"
    )
    assert privacy._parse_mount_table(linux, proc=True) == {"//cofre/jogos", "/mnt/meu nas"}


def test_redact_text_hides_mounted_share_but_not_sd(mounts):
    mounts["now"] = privacy._parse_mount_table(MAC_MOUNTS, proc=False)
    out = privacy.redact_text(
        "[Errno 5] I/O error: '/Volumes/Meus Jogos/DS/Kart.nds' -> '/Volumes/DSPICO/Games/Kart.nds'"
    )
    assert "Meus Jogos" not in out
    assert "[NAS]/DS/Kart.nds" in out
    assert "/Volumes/DSPICO/Games/Kart.nds" in out
    assert privacy.redact_text("Falha em /Volumes/roms.") == "Falha em [NAS]."
    assert privacy.redact_text("/Volumes/roms2/a") == "/Volumes/roms2/a"


def test_redact_text_remembers_share_after_disconnect(mounts):
    mounts["now"] = {"/Volumes/roms"}
    privacy.remember_network_mounts(force=True)
    mounts["now"] = set()
    privacy.remember_network_mounts(force=True)
    assert privacy.redact_text("sumiu: /Volumes/roms/a.nds") == "sumiu: [NAS]/a.nds"


@pytest.mark.parametrize(
    "msg",
    [
        "smb://ana:segredo@cofre.local/jogos/a.nds",
        "sftp://ana@cofre.local:22/jogos/a.nds",
        "//ana@cofre.local/jogos/a.nds",
        "/run/user/1000/gvfs/smb-share:server=cofre.local,share=jogos/a.nds",
        r"\\cofre.local\jogos\a.nds",
        r"\\?\UNC\cofre.local\jogos\a.nds",
        str(OSError(2, "x", r"\\cofre.local\meus jogos\a.nds")),
        str(OSError(2, "x", r"\\?\UNC\cofre.local\jogos\a.nds")),
    ],
)
def test_redact_text_hides_network_addresses(mounts, msg):
    out = privacy.redact_text(msg)
    for secret in ("ana", "segredo", "cofre", "jogos"):
        assert secret not in out
    assert "[NAS]" in out and "a.nds" in out
    assert privacy.redact_text(out) == out


@pytest.mark.parametrize(
    "msg",
    [
        r"C:\Jogos (1)\a.nds",
        str(OSError(2, "x", r"C:\Jogos (1)\DS\a.nds")),
        r"\\.\E:",
        "https://github.com/LNH-team/pico-launcher/releases",
        "/Volumes/DSPICO/Games/a.nds",
    ],
)
def test_redact_text_keeps_local_paths(mounts, msg):
    assert privacy.redact_text(msg) == msg


def test_redact_path_keeps_share_usable_by_picker(mounts):
    """O caminho do seletor volta da UI: ocultá-lo quebraria a importação."""
    mounts["now"] = {"/Volumes/roms"}
    assert privacy.redact_path("/Volumes/roms/a.nds") == "/Volumes/roms/a.nds"


def test_redact_text_hides_console_ids():
    from core.privacy import redact_text

    id0, id1 = "a1" * 16, "0F" * 16
    text = redact_text(
        f"/Volumes/SD/Nintendo 3DS/{id0}/{id1}_user-id1/title e "
        "'/Volumes/SD/gm9/backups/241231_CW12345678_sysnand_00.bin' e CW12345678_nand.bin"
    )
    for secret in (id0, id1, "CW12345678"):
        assert secret not in text
    digest = "ab" * 32
    assert digest in redact_text(f"SHA-256 {digest}")
    assert "Pokemon_Essentials_v19.nds" in redact_text("Pokemon_Essentials_v19.nds")


def test_redact_console_text_covers_loose_names():
    from core.privacy import redact_console_text

    for secret in ("movable", "CEM123456789", "meu3ds"):
        assert secret not in redact_console_text(
            "falha em CEM123456789 e meu3ds_movable.sed e meu3ds_otp.bin"
        )
