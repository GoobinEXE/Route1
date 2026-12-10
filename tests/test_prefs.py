"""prefs.json guarda a chave do SteamGridDB: só o dono pode ler."""
import os
import stat

import pytest

from core import prefs

posix_only = pytest.mark.skipif(os.name != "posix", reason="permissões POSIX")


@posix_only
def test_save_prefs_writes_owner_only_file():
    ok, err, _ = prefs.save_prefs({"steamgriddb_api_key": "testkey12345678"})  # gitleaks:allow (chave fictícia)
    assert ok, err
    mode = stat.S_IMODE(os.stat(prefs.prefs_path()).st_mode)
    assert mode == 0o600


@posix_only
def test_load_prefs_tightens_world_readable_file():
    path = prefs.prefs_path()
    with open(path, "w", encoding="utf-8") as f:
        f.write('{"theme": "dupla"}')
    os.chmod(path, 0o644)
    assert prefs.load_prefs() == {"theme": "dupla"}
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


@posix_only
def test_restrict_mode_tightens_data_dir(tmp_path):
    d = tmp_path / "Route1Kit"
    d.mkdir(mode=0o755)
    os.chmod(d, 0o755)
    prefs._restrict_mode(str(d), 0o700)
    assert stat.S_IMODE(os.stat(d).st_mode) == 0o700
