import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


@pytest.fixture(autouse=True)
def _isolated_user_prefs(tmp_path_factory, monkeypatch):
    """Nenhum teste lê as preferências reais do usuário nem a chave SteamGridDB do ambiente.

    Sem isto, uma chave salva no app (prefs.json) ou exportada no shell faz os testes
    de capas chamarem a API real e o resultado passa a depender da rede.
    """
    prefs_dir = tmp_path_factory.mktemp("user_data")
    monkeypatch.setattr("core.prefs.user_data_dir", lambda: str(prefs_dir))
    monkeypatch.delenv("STEAMGRIDDB_API_KEY", raising=False)


@pytest.fixture(autouse=True)
def _offline_latest_channel(tmp_path_factory, monkeypatch):
    """O canal "mais recente" nunca acessa a rede: sem um cliente falso, vale o pin."""
    from core import latest

    def offline(url, headers, timeout, redirect_hosts):
        raise OSError("rede desligada nos testes")

    state_dir = tmp_path_factory.mktemp("latest")
    monkeypatch.setattr(latest, "_http_open", offline)
    monkeypatch.setattr(latest, "root_dir", lambda: str(state_dir))
    monkeypatch.setattr(latest, "_offline_until", 0.0)


@pytest.fixture
def fake_cache(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setattr("core.cache.CACHE_DIR", str(cache))
    return cache


@pytest.fixture
def fake_sd(tmp_path):
    sd = tmp_path / "SD"
    sd.mkdir()
    return sd


def make_nds(
    path,
    title=b"HOMEBREW",
    code=b"####",
    maker=b"00",
    unitcode=0,
    rom_size=None,
    payload=b"\x00" * 2048,
):
    """Cria um arquivo .nds mínimo com CRC de cabeçalho válido."""
    from core.validate import crc16_nds

    header = bytearray(0x200)
    header[0:12] = title.ljust(12, b"\x00")[:12]
    header[12:16] = code.ljust(4, b"\x00")[:4]
    header[0x10:0x12] = maker.ljust(2, b"\x00")[:2]
    header[0x12] = unitcode & 0xFF
    body = payload
    size = 0x200 + len(body)
    if rom_size is None:
        rom_size = size
    header[0x80:0x84] = int(rom_size).to_bytes(4, "little")
    crc = crc16_nds(bytes(header[:0x15E]))
    header[0x15E:0x160] = crc.to_bytes(2, "little")
    with open(path, "wb") as f:
        f.write(header)
        f.write(body)
    return path
