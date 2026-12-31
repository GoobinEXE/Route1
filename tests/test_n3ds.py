"""Preparo do cartão do 3DS com pacotes sintéticos (sem rede, sem binário real)."""

import hashlib
import os
import struct
import zipfile
from types import SimpleNamespace

import pytest

from core import n3ds
from core.cache import FILENAMES, PINNED_SHA256
from core.progress import OperationCancelled, get_last_progress

ID0 = "a" * 32
ID1 = "b" * 32
SERIAL = "YW123456789"


def make_firm(payload: bytes) -> bytes:
    body = payload.ljust(0x400, b"\0")
    head = bytearray(0x200)
    head[:4] = b"FIRM"
    struct.pack_into("<IIII", head, 0x40, 0x200, 0x08000000, len(body), 0)
    head[0x50:0x70] = hashlib.sha256(body).digest()
    return bytes(head) + body


LUMA = make_firm(b"..Luma3DS v13.5 configuration..")
OLD_LUMA = make_firm(b"..Luma3DS v13.0.1 configuration..")
SB9_FIRM = make_firm(b"SafeB9SInstaller v0.0.7")
B9S = make_firm(b"b9s payload")
OTHER = make_firm(b"some other payload")
SB9_BIN = b"SafeB9S arm9 binary"
OTHERAPP = b"universal otherapp"
SKATER_CODE = b"skater arm11code"
HELPER = make_firm(b"finalize helper")
ROMFS = b"IVFC romfs"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


LUMA_ZIP = {"boot.firm": LUMA, "boot.3dsx": b"hbl", "config/ssl/cacert.pem": b"pem"}
B9S_FILES = {
    "boot9strap.firm": B9S,
    "boot9strap.firm.sha": hashlib.sha256(B9S).digest(),
}
SKATER_ZIP = {
    **LUMA_ZIP,
    "boot9strap/boot9strap.firm": B9S,
    "boot9strap/boot9strap.firm.sha": B9S_FILES["boot9strap.firm.sha"],
    "SafeB9SInstaller.bin": SB9_BIN,
    "arm11code.bin": SKATER_CODE,
    "browserhax_hblauncher_ropbin_payload.bin": b"rop",
    "3ds/nimdsphax/nimdsphax.3dsx": b"nim",
}


def write_zip(path, members):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)


@pytest.fixture
def env(tmp_path, fake_cache, fake_sd, monkeypatch):
    files = {
        "n3ds_luma": LUMA_ZIP,
        "n3ds_boot9strap": B9S_FILES,
        "n3ds_safeb9s": {
            "SafeB9SInstaller.firm": SB9_FIRM,
            "SafeB9SInstaller.bin": SB9_BIN,
            "README.md": b"x",
        },
        "n3ds_otherapp": OTHERAPP,
        "n3ds_finalize_romfs": ROMFS,
        "n3ds_finalize_helper": HELPER,
    }
    for key in PINNED_SHA256:
        if key.startswith("n3ds_soundhax_"):
            files[key] = key.encode()
        elif key.startswith("n3ds_skaterhax_"):
            files[key] = {**SKATER_ZIP, "browserhax_hblauncher_ropbin_payload.bin": key.encode()}
    src = tmp_path / "src"
    src.mkdir()
    downloads = []
    on_download = []

    def set_source(key, content):
        path = src / key
        write_zip(path, content) if isinstance(content, dict) else path.write_bytes(content)
        monkeypatch.setitem(PINNED_SHA256, key, sha(path.read_bytes()))

    for key, content in files.items():
        set_source(key, content)

    def ensure(key, log_callback=None):
        downloads.append(key)
        while on_download:
            on_download.pop()()
        return str(src / key)

    monkeypatch.setattr(n3ds, "ensure_cached", ensure)
    monkeypatch.setattr(
        n3ds,
        "active_artifacts",
        lambda keys, log_callback=None: {
            k: {"path": ensure(k), "sha256": PINNED_SHA256[k]} for k in keys
        },
    )
    monkeypatch.setattr(
        n3ds,
        "MEMBER_SHA256",
        {
            "boot9strap.firm": sha(B9S),
            "SafeB9SInstaller.firm": sha(SB9_FIRM),
            "SafeB9SInstaller.bin": sha(SB9_BIN),
            "luma_boot.firm": sha(LUMA),
            "skaterhax_arm11code.bin": sha(SKATER_CODE),
        },
    )
    fs = {"type": "FAT32"}
    monkeypatch.setattr(n3ds, "resolve_safe_drive", lambda _p: {"fs_type": fs["type"]})
    card = {"device_id": "disk9s1", "volume_id": "A", "total_size_gb": 32.0}
    monkeypatch.setattr("core.disks.resolve_safe_drive", lambda _p: dict(card))
    home = tmp_path / "home"
    (home / "Desktop").mkdir(parents=True)
    monkeypatch.setattr(os.path, "expanduser", lambda p: p.replace("~", str(home), 1))
    monkeypatch.setattr("core.privacy._home_prefixes", lambda: (str(home),))
    free = {"bytes": 8 * 1024**3}
    monkeypatch.setattr(
        n3ds.shutil,
        "disk_usage",
        lambda _p: SimpleNamespace(total=32 * 1024**3, used=0, free=free["bytes"]),
    )
    logs = []
    return SimpleNamespace(
        sd=fake_sd, fs=fs, free=free, logs=logs, log=logs.append, desktop=home / "Desktop",
        downloads=downloads, set_source=set_source, card=card, on_download=on_download,
    )


def tree(root):
    return {
        os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/"): open(
            os.path.join(d, f), "rb"
        ).read()
        for d, _s, fs in os.walk(root)
        for f in fs
    }


def prep(env, method, model="", version="", replace=False):
    return n3ds.prepare_method(
        str(env.sd), method, model, version, replace, log_callback=env.log
    )


def inspect(env):
    out = n3ds.inspect_n3ds(str(env.sd))
    assert out["success"], out
    return out


B9S_TREE = {f"boot9strap/{k}": v for k, v in B9S_FILES.items()}


# --- Layout por método --------------------------------------------------------


def test_ntrboot_layout_then_luma_phase(env):
    assert inspect(env)["stage"] == "empty"
    assert prep(env, "ntrboot")["success"]
    assert tree(env.sd) == {"boot.firm": SB9_FIRM, **B9S_TREE}
    state = inspect(env)
    assert (state["stage"], state["next_action"]) == ("ntrboot_ready", "console_install")
    assert state["boot_firm"] == "safeb9s" and state["boot9strap"] == "ok"

    # O instalador grava o backup do FIRM antes de instalar.
    (env.sd / "boot9strap" / "firm0_enc.bak").write_bytes(b"firm0")
    assert inspect(env)["next_action"] == "install_luma"

    ok, msg = n3ds.install_luma_phase(str(env.sd), env.log)
    assert ok, msg
    assert tree(env.sd) == {
        **LUMA_ZIP, **B9S_TREE, "boot9strap/firm0_enc.bak": b"firm0",
    }
    state = inspect(env)
    assert (state["stage"], state["next_action"]) == ("luma_ready", "boot_console")
    assert state["luma_version"] == "13.5"


def test_soundhax_layout(env):
    assert prep(env, "soundhax", "old", "Ver. 9.2.0-20E")["success"]
    name = "soundhax-eur-o3ds-post5.0.m4a"
    assert tree(env.sd) == {
        **LUMA_ZIP, **B9S_TREE, "SafeB9SInstaller.bin": SB9_BIN, "otherapp.bin": OTHERAPP,
        name: b"n3ds_soundhax_eur_o3ds_post5",
    }
    assert inspect(env)["stage"] == "exploit_ready"


def test_ssloth_and_safecerthax_layout(env):
    base = {**LUMA_ZIP, **B9S_TREE, "SafeB9SInstaller.bin": SB9_BIN}
    assert prep(env, "ssloth", "new", "11.13.0-45U")["success"]
    assert tree(env.sd) == {**base, "arm11code.bin": OTHERAPP}
    # Trocar de método retira o que era só do anterior.
    assert prep(env, "safecerthax", "old", "11.14.0-46U", replace=True)["success"]
    assert tree(env.sd) == base


@pytest.mark.parametrize(
    "version,key",
    [
        ("11.17.0-50U", "n3ds_skaterhax_usa_v1117"),
        ("11.16.0-49U", "n3ds_skaterhax_usa_pre17"),
        ("11.17.0-50E", "n3ds_skaterhax_eur_all"),
        ("11.16.0-41K", "n3ds_skaterhax_kor_pre17"),
    ],
)
def test_skaterhax_layout(env, version, key):
    assert prep(env, "skaterhax", "new", version)["success"]
    assert env.downloads == [key]
    assert tree(env.sd) == {
        **SKATER_ZIP, "browserhax_hblauncher_ropbin_payload.bin": key.encode()
    }
    assert inspect(env)["stage"] == "exploit_ready"


# --- Confirmação, restos e boot.firm desconhecido ------------------------------


def test_confirm_flow_does_not_touch_card_or_download(env):
    (env.sd / "luma").mkdir()
    (env.sd / "boot.firm").write_bytes(OLD_LUMA)
    before = tree(env.sd)
    out = prep(env, "ntrboot")
    assert out["success"] is False and out["needs_confirm"] is True
    assert prep(env, "ntrboot", replace="true")["needs_confirm"] is True  # bool estrito
    assert tree(env.sd) == before and env.downloads == []


@pytest.mark.parametrize("content", [OTHER, OLD_LUMA, b"FIRM broken"])
def test_unknown_boot_firm_is_kept(env, content):
    (env.sd / "BOOT.FIRM").write_bytes(content)
    out = prep(env, "ntrboot", replace=True)
    assert out["success"] and "boot_anterior.firm" in out["message"]
    assert (env.sd / "boot_anterior.firm").read_bytes() == content
    boots = [n for n in os.listdir(env.sd) if n.lower() == "boot.firm"]
    assert len(boots) == 1 and (env.sd / boots[0]).read_bytes() == SB9_FIRM
    # O mesmo arquivo não é guardado duas vezes; outro ganha nome próprio.
    (env.sd / boots[0]).write_bytes(content)
    prep(env, "ntrboot", replace=True)
    assert not (env.sd / "boot_anterior_2.firm").exists()
    (env.sd / boots[0]).write_bytes(make_firm(b"third"))
    assert "boot_anterior_2.firm" in prep(env, "ntrboot", replace=True)["message"]


def test_leftovers_from_other_methods(env):
    prep(env, "soundhax", "old", "9.2.0-20E")
    (env.sd / "soundhax-usa-n3ds.m4a").write_bytes(b"musica do usuario")
    (env.sd / "boot9strap" / "firm0_enc.bak").write_bytes(b"console data")
    assert prep(env, "ntrboot", replace=True)["success"]
    files = tree(env.sd)
    assert files["boot.firm"] == SB9_FIRM
    assert "soundhax-eur-o3ds-post5.0.m4a" not in files
    assert "otherapp.bin" not in files and "SafeB9SInstaller.bin" not in files
    # Conteúdo desconhecido e dados do console ficam.
    assert files["soundhax-usa-n3ds.m4a"] == b"musica do usuario"
    assert files["boot9strap/firm0_enc_anterior.bak"] == b"console data"
    assert not any(".bak_n3ds" in n or n.endswith(".partial") for n in files)
    assert inspect(env)["next_action"] == "console_install"


def test_apple_double_of_written_files_is_removed(env):
    meta = b"\x00\x05\x16\x07" + b"x" * 20
    (env.sd / "._boot.firm").write_bytes(meta)
    (env.sd / "._boot9strap").write_bytes(b"nao e metadado")
    (env.sd / "._foto.jpg").write_bytes(meta)
    assert prep(env, "ntrboot")["success"]
    assert sorted(n for n in os.listdir(env.sd) if n.startswith("._")) == [
        "._boot9strap", "._foto.jpg",
    ]


def test_stale_safeb9s_boot_firm_is_replaced_by_exploit(env):
    prep(env, "ntrboot")
    out = prep(env, "ssloth", "old", "11.4.0-37E", replace=True)
    assert out["success"] and "guardado" not in out["message"]
    assert (env.sd / "boot.firm").read_bytes() == LUMA


# --- Rollback e validação -----------------------------------------------------


@pytest.mark.parametrize("fail_at", ["boot9strap.firm", "otherapp.bin", "boot.firm"])
@pytest.mark.parametrize("error", [OSError(5, "io", "/Volumes/X/f"), OperationCancelled()])
def test_rollback_restores_card(env, monkeypatch, fail_at, error):
    (env.sd / "boot.firm").write_bytes(OTHER)
    (env.sd / "boot.3dsx").write_bytes(b"old hbl")
    (env.sd / "arm11code.bin").write_bytes(OTHERAPP)
    (env.sd / "Nintendo 3DS" / ID0 / ID1).mkdir(parents=True)
    (env.sd / "Nintendo 3DS" / ID0 / ID1 / "x").write_bytes(b"data")
    before = tree(env.sd)
    dirs = sorted(d for d, _s, _f in os.walk(env.sd))
    real = n3ds.copy_verified

    def flaky(src, dst, *a, **k):
        if os.path.basename(dst) == fail_at:
            with open(dst + ".partial", "wb") as f:
                f.write(b"half")
            os.remove(dst + ".partial")
            raise error
        return real(src, dst, *a, **k)

    monkeypatch.setattr(n3ds, "copy_verified", flaky)
    if isinstance(error, OperationCancelled):
        with pytest.raises(OperationCancelled):
            prep(env, "soundhax", "old", "9.2.0-20E", replace=True)
    else:
        out = prep(env, "soundhax", "old", "9.2.0-20E", replace=True)
        assert out["success"] is False and "/Volumes" not in out["error"]
    assert tree(env.sd) == before
    assert sorted(d for d, _s, _f in os.walk(env.sd)) == dirs


def fail_after_replace(env, monkeypatch, error, name="boot.firm"):
    """A gravação de ``name`` termina e só depois a operação falha."""
    real = n3ds.copy_verified

    def flaky(src, dst, *a, **k):
        out = real(src, dst, *a, **k)
        if os.path.basename(dst) == name:
            raise error
        return out

    monkeypatch.setattr(n3ds, "copy_verified", flaky)


def break_restore(monkeypatch):
    """Trocar o backup de volta falha, como num cartão que passou a só leitura."""
    real = os.replace

    def stuck(src, dst):
        if ".bak_n3ds" in src and not src.endswith(".partial"):
            raise OSError(30, "Read-only file system", src)
        return real(src, dst)

    monkeypatch.setattr(os, "replace", stuck)


@pytest.mark.parametrize("cancel", [False, True])
def test_failed_restore_keeps_the_only_copy(env, monkeypatch, cancel):
    put(env, "boot.firm", OTHER)
    error = OperationCancelled() if cancel else OSError(5, "Input/output error", "/Volumes/X/f")
    fail_after_replace(env, monkeypatch, error)
    break_restore(monkeypatch)
    if cancel:
        with pytest.raises(OperationCancelled) as caught:
            prep(env, "ntrboot", replace=True)
        text = str(caught.value)
    else:
        out = prep(env, "ntrboot", replace=True)
        assert out["success"] is False
        text = out["error"]
    assert "incompleta" in text and "boot.firm.bak_n3ds" in text and str(env.sd) not in text
    assert get_last_progress()["label"] == "Restauração incompleta"
    files = tree(env.sd)
    assert files["boot.firm.bak_n3ds"] == OTHER
    # O resto foi desfeito, e a inspeção continua mostrando o backup.
    assert "boot9strap/boot9strap.firm" not in files
    assert inspect(env)["leftovers"]["paths"] == ["boot.firm.bak_n3ds"]


def test_complete_restore_says_so(env, monkeypatch):
    put(env, "boot.firm", OTHER)
    fail_after_replace(env, monkeypatch, OSError(5, "Input/output error"))
    out = prep(env, "ntrboot", replace=True)
    assert out["success"] is False and "incompleta" not in out["error"]
    assert get_last_progress()["label"] == "Operação desfeita"
    assert tree(env.sd) == {"boot.firm": OTHER}


def test_card_removed_before_the_rollback_is_reported(env, monkeypatch, tmp_path):
    put(env, "boot.firm", OTHER)
    away = tmp_path / "fora"
    real = n3ds.copy_verified

    def pull(src, dst, *a, **k):
        if os.path.basename(dst) == "boot.firm":
            os.rename(env.sd, away)
            raise OSError(6, "Device not configured", dst)
        return real(src, dst, *a, **k)

    monkeypatch.setattr(n3ds, "copy_verified", pull)
    out = prep(env, "ntrboot", replace=True)
    assert out["success"] is False
    assert "desconectado" in out["error"] and "boot.firm.bak_n3ds" in out["error"]
    assert get_last_progress()["label"] == "Restauração incompleta"
    assert (away / "boot.firm.bak_n3ds").read_bytes() == OTHER


# --- Cartão trocado ou alterado durante o download ----------------------------


FLOWS = {
    "prepare": lambda env: prep(env, "ntrboot", replace=True),
    "luma": lambda env: dict(
        zip(("success", "error"), n3ds.install_luma_phase(str(env.sd), env.log), strict=True)
    ),
    "finalize": lambda env: n3ds.prepare_finalize(str(env.sd), True, env.log),
}


@pytest.fixture(params=sorted(FLOWS))
def flow(request, env):
    """Um fluxo de escrita, com o cartão pronto para passar nas pré-condições dele."""
    put(env, "luma/config.ini")
    put(env, "boot.firm", SB9_FIRM if request.param == "luma" else LUMA)
    return lambda: FLOWS[request.param](env)


def test_another_card_during_the_download_is_never_written(env, flow):
    """O cartão novo passaria em todas as pré-condições: só a identidade o denuncia."""
    before = tree(env.sd)
    env.on_download.append(lambda: env.card.update(volume_id="B"))
    out = flow()
    assert out["success"] is False and "trocado" in out["error"]
    assert env.downloads and tree(env.sd) == before


def test_mset9_during_the_download_is_refused(env, flow):
    folder = env.sd / "Nintendo 3DS" / ID0 / (ID1 + "_user-id1")
    before = tree(env.sd)
    env.on_download.append(lambda: folder.mkdir(parents=True))
    out = flow()
    assert out["success"] is False and "MSET9" in out["error"]
    assert env.downloads and tree(env.sd) == before


def test_each_flow_repeats_its_own_checks_after_the_download(env):
    env.on_download.append(lambda: put(env, "luma/config.ini", b"mine"))
    out = prep(env, "ntrboot")
    assert out["needs_confirm"] is True and tree(env.sd) == {"luma/config.ini": b"mine"}

    put(env, "boot.firm", SB9_FIRM)
    env.on_download.append(lambda: put(env, "boot.firm", OTHER))
    ok, error = n3ds.install_luma_phase(str(env.sd), env.log)
    assert ok is False and "SafeB9SInstaller" in error
    assert (env.sd / "boot.firm").read_bytes() == OTHER

    for change, text in (
        (lambda: put(env, "boot.firm", SB9_FIRM), "Luma3DS"),
        (lambda: env.free.update(bytes=1024**3), "1,5 GB"),
        (lambda: os.rename(env.sd / "luma", env.sd / "outra"), "pasta luma"),
    ):
        put(env, "boot.firm", LUMA)
        env.free["bytes"] = 8 * 1024**3
        env.on_download.append(change)
        out = finalize(env)
        assert out["success"] is False and text in out["error"]
        assert "finalize.romfs" not in tree(env.sd)


# --- Restos de uma gravação interrompida --------------------------------------


def test_inspection_lists_leftovers_without_touching_them(env):
    assert inspect(env)["leftovers"] == {"count": 0, "paths": [], "missing_original": []}
    put(env, "luma/payloads/x.firm", b"new")
    put(env, "luma/payloads/x.firm.bak_n3dsm", b"old")
    put(env, "luma/payloads/x.firm_2.bak_n3ds", b"old")
    put(env, "cias/jogo.cia.partial", b"half")
    put(env, "gm9/backups/a.bin.partial", b"console")
    put(env, "Nintendo 3DS/a.partial", b"console")
    put(env, "foto_2.jpg", b"x")
    state = inspect(env)
    assert state["leftovers"] == {
        "count": 3,
        "paths": [
            "cias/jogo.cia.partial",
            "luma/payloads/x.firm.bak_n3dsm",
            "luma/payloads/x.firm_2.bak_n3ds",
        ],
        "missing_original": ["cias/jogo.cia.partial"],
    }
    assert not any("única cópia" in i["text"] for i in state["issues"])

    put(env, "boot.firm.bak_n3ds", OTHER)
    before = tree(env.sd)
    state = inspect(env)
    assert "boot.firm.bak_n3ds" in state["leftovers"]["missing_original"]
    (warning,) = [i for i in state["issues"] if "única" in i["text"]]
    assert warning["level"] == "warn" and "boot.firm.bak_n3ds" in warning["text"]
    assert tree(env.sd) == before


def test_next_write_keeps_old_backups_and_reports_old_partials(env):
    put(env, "boot.firm.bak_n3ds", OTHER)
    put(env, "boot9strap/boot9strap.firm.partial", b"half")
    assert prep(env, "ntrboot")["success"]
    assert tree(env.sd) == {"boot.firm": SB9_FIRM, "boot.firm.bak_n3ds": OTHER, **B9S_TREE}
    assert any("boot9strap/boot9strap.firm.partial" in line for line in env.logs)
    # Com o original no lugar, o backup antigo também não é reaproveitado.
    put(env, "boot.firm", LUMA)
    assert prep(env, "ntrboot", replace=True)["success"]
    assert (env.sd / "boot.firm.bak_n3ds").read_bytes() == OTHER


def test_cleanup_error_after_the_write_is_still_success(env, monkeypatch):
    real = n3ds._drop_apple_double

    def broken(*args):
        def eio(*_a):
            raise OSError(5, "Input/output error")

        with monkeypatch.context() as m:
            m.setattr(n3ds, "_resolve", eio)
            return real(*args)

    monkeypatch.setattr(n3ds, "_drop_apple_double", broken)
    assert prep(env, "ntrboot")["success"]
    assert tree(env.sd) == {"boot.firm": SB9_FIRM, **B9S_TREE}


@pytest.mark.parametrize("copy", ["plain", "backup"])
def test_copies_are_checked_against_the_media(tmp_path, monkeypatch, copy):
    src, dst = tmp_path / "a", tmp_path / "b"
    src.write_bytes(b"data")
    flushed = []
    monkeypatch.setattr(n3ds, "flush_fd", flushed.append)
    monkeypatch.setattr(n3ds, "sha256_from_media", lambda *_a: "0" * 64)
    with pytest.raises(n3ds.N3dsError):
        if copy == "plain":
            n3ds._copy_plain(str(src), str(dst))
        else:
            n3ds._copy_backup_file(str(src), str(dst), None, n3ds.ProgressTracker("x"))
    assert flushed and os.listdir(tmp_path) == ["a"]


@pytest.mark.parametrize(
    "key,content",
    [
        ("n3ds_boot9strap", {**B9S_FILES, "boot9strap.firm.sha": b"\0" * 32}),
        ("n3ds_boot9strap", {**B9S_FILES, "boot9strap.firm": OTHER}),
        ("n3ds_boot9strap", {"boot9strap.firm": B9S}),
        ("n3ds_luma", {**LUMA_ZIP, "boot.firm": LUMA[:-1] + b"x"}),
        ("n3ds_luma", {**LUMA_ZIP, "boot.firm": OTHER}),
        ("n3ds_luma", {**LUMA_ZIP, "../evil.txt": b"x"}),
        ("n3ds_safeb9s", {"README.md": b"x"}),
    ],
)
def test_bad_package_never_reaches_card(env, key, content):
    env.set_source(key, content)
    out = prep(env, "ssloth", "old", "11.4.0-37U")
    assert out["success"] is False and out["error"]
    assert tree(env.sd) == {} and os.listdir(env.sd) == []


def test_path_conflict_and_low_space_refused_before_writing(env):
    (env.sd / "boot9strap").write_bytes(b"file, not folder")
    assert "arquivo" in prep(env, "ntrboot")["error"]
    (env.sd / "boot9strap").unlink()
    (env.sd / "BOOT.firm").mkdir()
    assert "pasta" in prep(env, "ntrboot", replace=True)["error"]
    (env.sd / "BOOT.firm").rmdir()
    env.free["bytes"] = 1024
    assert "Espaço" in prep(env, "ntrboot")["error"]
    assert os.listdir(env.sd) == []


def test_request_validation(env):
    for method, model, version in [
        ("mset9", "old", "11.17.0-50U"),
        ("../x", "", ""),
        ("soundhax", "old", "11.4.0-37U"),
        ("soundhax", "old", "2.1.0-4K"),
        ("safecerthax", "new", "11.4.0-37U"),
        ("skaterhax", "new", "11.17.0-50J"),
        ("ssloth", "old", ""),
        ("ssloth", "", "11.4.0-37U"),
        ("ssloth", "old", "Sys. 11.4.0-37U"),
    ]:
        out = prep(env, method, model, version)
        assert out["success"] is False and out["error"] and "needs_confirm" not in out
    assert env.downloads == [] and os.listdir(env.sd) == []


# --- Sistema de arquivos e MSET9 -----------------------------------------------


@pytest.mark.parametrize("fs", ["exFAT", "exfat", "FAT16", "apfs", "Desconhecido", ""])
def test_non_fat32_refused_for_writes(env, fs):
    env.fs["type"] = fs
    for error in (
        prep(env, "ntrboot")["error"],
        n3ds.install_luma_phase(str(env.sd))[1],
        n3ds.prepare_finalize(str(env.sd), True)["error"],
    ):
        assert "FAT32" in error
    assert os.listdir(env.sd) == [] and env.downloads == []
    state = inspect(env)
    assert state["is_fat32"] is False and state["next_action"] is None
    assert any(i["level"] == "error" for i in state["issues"])


def test_unreadable_file_system_text(env):
    env.fs["type"] = "ntfs"
    error = prep(env, "ntrboot")["error"]
    assert error.startswith("O cartão do 3DS usa um sistema de arquivos que o console não lê.")


def test_ambiguous_fat_is_refined(env, monkeypatch):
    env.fs["type"] = "msdos"
    for detail, ok in (("fat32", True), ("fat16", False), ("unknown", False)):
        monkeypatch.setattr(n3ds, "_fat_detail", lambda _p, d=detail: d)
        assert inspect(env)["is_fat32"] is ok
    # Sem detalhe: 32 GB só pode ser FAT32.
    monkeypatch.setattr(n3ds, "_fat_detail", lambda _p: None)
    assert inspect(env)["is_fat32"] is True


def test_unsafe_volume_refused(env, monkeypatch):
    monkeypatch.setattr(n3ds, "resolve_safe_drive", lambda _p: None)
    assert prep(env, "ntrboot")["success"] is False
    assert n3ds.inspect_n3ds(str(env.sd))["success"] is False
    assert n3ds.copy_backups(str(env.sd))["success"] is False


@pytest.mark.parametrize("name", [ID1 + "_user-id1", "Јsdmcꁱb9".ljust(32, "x")])
def test_mset9_leftover_blocks_everything(env, name):
    (env.sd / "Nintendo 3DS" / ID0 / name).mkdir(parents=True)
    (env.sd / "gm9" / "backups").mkdir(parents=True)
    (env.sd / "gm9" / "backups" / f"{SERIAL}_essential_00.exefs").write_bytes(b"e")
    before = tree(env.sd)
    for error in (
        prep(env, "ntrboot", replace=True)["error"],
        n3ds.install_luma_phase(str(env.sd))[1],
        n3ds.prepare_finalize(str(env.sd), True)["error"],
        n3ds.copy_backups(str(env.sd))["error"],
    ):
        assert "MSET9" in error and ID0 not in error
    assert tree(env.sd) == before and os.listdir(env.desktop) == []
    state = inspect(env)
    assert (state["stage"], state["next_action"]) == ("mset9_in_progress", "guide")


# --- Luma, finalização e etapas -------------------------------------------------


def test_luma_phase_requires_safeb9s(env):
    assert n3ds.install_luma_phase(str(env.sd))[0] is False
    (env.sd / "boot.firm").write_bytes(LUMA)
    assert n3ds.install_luma_phase(str(env.sd))[0] is False
    assert tree(env.sd) == {"boot.firm": LUMA}


def finalize(env, confirmed=True):
    return n3ds.prepare_finalize(str(env.sd), confirmed, env.log)


def put(env, rel, data=b"x"):
    path = env.sd / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def stage(env):
    state = inspect(env)
    return state["stage"], state["next_action"]


def issue_text(env):
    return " ".join(i["text"] for i in inspect(env)["issues"])


NAND_REL = f"gm9/backups/241231_{SERIAL}_sysnand_00.bin"
ESSENTIAL_REL = f"gm9/backups/{SERIAL}_essential_00.exefs"


def put_nand(env, data=b"nand", with_sha=True):
    put(env, NAND_REL, data)
    if with_sha:
        put(env, NAND_REL + ".sha", hashlib.sha256(data).digest())


def console_script(env, finish=True):
    """O que o helper e o script de finalização fazem no cartão."""
    (env.sd / "luma/payloads/x_finalize_helper.firm").unlink()
    put(env, "gm9/scripts/finalize.gm9")
    put(env, "luma/payloads/GodMode9.firm")
    if not finish:
        return
    for rel in ("SafeB9SInstaller.bin", "otherapp.bin", "boot9strap/boot9strap.firm",
                "boot9strap/boot9strap.firm.sha", "finalize.romfs"):
        (env.sd / rel).unlink(missing_ok=True)
    put(env, ESSENTIAL_REL, b"novo essential")
    put_nand(env, b"novo nand")


@pytest.mark.parametrize("method", ["ntrboot", "soundhax"])
def test_reused_card_goes_through_the_exploit_before_finalize(env, method):
    """/luma, backups e finalização antigos não pulam nenhuma etapa."""
    put(env, "luma/config.ini", b"de outro console")
    put(env, ESSENTIAL_REL, b"antigo")
    put_nand(env, b"nand antigo")
    put(env, "boot.firm", OLD_LUMA)
    put(env, "finalize.romfs", ROMFS)
    put(env, "luma/payloads/x_finalize_helper.firm", HELPER)

    if method == "ntrboot":
        assert prep(env, "ntrboot", replace=True)["success"]
        assert stage(env) == ("ntrboot_ready", "console_install")
        assert "Há backups" in issue_text(env)
        put(env, "boot9strap/firm0_enc.bak")
        assert stage(env) == ("ntrboot_ready", "install_luma")
        assert n3ds.install_luma_phase(str(env.sd))[0]
        assert stage(env) == ("luma_ready", "boot_console")
        assert "SELECT" in issue_text(env)
    else:
        assert prep(env, "soundhax", "old", "11.3.0-36U", replace=True)["success"]
        assert stage(env) == ("exploit_ready", "console_install")
    assert "Há backups" in issue_text(env)
    assert "finalize.romfs" not in tree(env.sd)

    before = tree(env.sd)
    for unconfirmed in (False, "true", 1, None):
        out = finalize(env, unconfirmed)
        assert out["success"] is False and out["needs_confirm"] is True
    assert n3ds.prepare_finalize(str(env.sd))["needs_confirm"] is True
    assert tree(env.sd) == before

    assert finalize(env)["success"]
    assert stage(env) == ("finalize_ready", "console_finalize")
    assert "Há backups" in issue_text(env)

    console_script(env, finish=False)
    assert stage(env) == ("finalize_ready", "console_finalize")
    assert "segurando START" in issue_text(env)

    put(env, "luma/payloads/x_finalize_helper.firm", HELPER)
    console_script(env)
    assert stage(env) == ("backups_ready", "copy_backups")
    assert n3ds.copy_backups(str(env.sd))["sysnand_verified"] is True

    (env.sd / NAND_REL).unlink()
    (env.sd / (NAND_REL + ".sha")).unlink()
    state = inspect(env)
    assert (state["stage"], state["next_action"]) == ("done", None)
    assert state["stage_label"] == "Desbloqueio concluído"
    assert any("SysNAND" in i["text"] and i["level"] == "info" for i in state["issues"])


def test_finalize_from_another_release_does_not_skip_the_exploit(env):
    put(env, "luma/config.ini")
    put(env, "gm9/scripts/x")
    put(env, "finalize.romfs", b"outro release")
    prep(env, "soundhax", "old", "11.3.0-36U", replace=True)
    assert stage(env) == ("exploit_ready", "console_install")
    prep(env, "ntrboot", replace=True)
    n3ds.install_luma_phase(str(env.sd))
    assert stage(env) == ("luma_ready", "boot_console")


def test_finalize_pair_must_come_from_one_validated_release(env, monkeypatch):
    new = {"n3ds_finalize_romfs": b"IVFC novo", "n3ds_finalize_helper": b"helper novo"}
    monkeypatch.setattr(
        n3ds,
        "ledger",
        lambda key: {"v9.0.0": {"sha256": sha(new[key]), "members": {}}} if key in new else {},
    )
    state = lambda: n3ds._finalize_state(str(env.sd))
    put(env, "finalize.romfs", new["n3ds_finalize_romfs"])
    put(env, "luma/payloads/x_finalize_helper.firm", new["n3ds_finalize_helper"])
    assert state() == "ready"
    put(env, "luma/payloads/x_finalize_helper.firm", HELPER)  # o do pin, de outra release
    assert state() == "incomplete"
    put(env, "finalize.romfs", ROMFS)
    assert state() == "ready"


def test_luma_folder_alone_is_never_proof(env):
    put(env, "boot.firm", LUMA)
    assert stage(env) == ("luma_ready", "boot_console")
    put(env, "luma/config.ini")
    put(env, "gm9/scripts/x")
    assert stage(env) == ("luma_ready", "boot_console")


def test_old_essential_without_luma_is_not_done(env):
    put(env, ESSENTIAL_REL)
    assert stage(env) == ("empty", "prepare")
    assert "Há backups" in issue_text(env)


def test_finalize_requirements(env):
    out = finalize(env)
    assert not out["success"] and "luma" in out["error"] and "needs_confirm" not in out
    prep(env, "ssloth", "old", "11.4.0-37U")
    put(env, "luma/payloads/x_meu.firm", b"u")
    env.free["bytes"] = 1024**3
    assert "1,5 GB" in finalize(env)["error"]
    env.free["bytes"] = 2 * 1024**3
    out = finalize(env)
    assert out["success"] and "x_" in out["message"]
    files = tree(env.sd)
    assert files["finalize.romfs"] == ROMFS
    assert files["luma/payloads/x_finalize_helper.firm"] == HELPER
    assert files["luma/payloads/x_meu.firm"] == b"u"


def test_finalize_refuses_safeb9s_card(env):
    prep(env, "ntrboot")
    (env.sd / "luma").mkdir()
    out = finalize(env)
    assert not out["success"] and "Luma3DS" in out["error"]


def test_inspect_problems(env):
    (env.sd / "boot.firm").write_bytes(LUMA[:-1] + b"x")
    (env.sd / "boot9strap").mkdir()
    (env.sd / "boot9strap" / "boot9strap.firm").write_bytes(B9S)
    for other in ("c" * 32, "d" * 32):
        (env.sd / "Nintendo 3DS" / ID0 / other).mkdir(parents=True)
    state = inspect(env)
    assert state["stage"] == "incomplete" and state["boot_firm"] == "corrupt"
    assert state["boot9strap"] == "incomplete" and state["has_nintendo_3ds"] is True
    assert any(i["level"] == "info" and "mais de um" in i["text"] for i in state["issues"])
    (env.sd / "boot9strap" / "boot9strap.firm.sha").write_bytes(b"\1" * 32)
    assert inspect(env)["boot9strap"] == "mismatch"
    (env.sd / "boot.firm").write_bytes(OTHER)
    assert inspect(env)["boot_firm"] == "other"


def test_old_backups_do_not_hide_new_preparation(env):
    (env.sd / "gm9" / "backups").mkdir(parents=True)
    (env.sd / "gm9" / "backups" / "x_sysnand_00.bin").write_bytes(b"n")
    prep(env, "ntrboot")
    assert inspect(env)["stage"] == "ntrboot_ready"


# --- Backups --------------------------------------------------------------------


@pytest.fixture
def backups(env):
    folder = env.sd / "gm9" / "backups"
    folder.mkdir(parents=True)
    nand = b"N" * (3 * 1024 * 1024 + 7)
    name = f"241231_{SERIAL}_sysnand_00.bin"
    (folder / name).write_bytes(nand)
    (folder / (name + ".sha")).write_bytes(hashlib.sha256(nand).digest())
    (folder / f"{SERIAL}_essential_00.exefs").write_bytes(b"essential")
    (folder / "._junk").write_bytes(b"x")
    return SimpleNamespace(folder=folder, nand=name)


def assert_private(env, out, capsys):
    text = repr(out) + "".join(env.logs) + "".join(capsys.readouterr())
    assert SERIAL not in text and str(env.desktop) not in text


def test_copy_backups_verified(env, backups, capsys):
    before = tree(env.sd)
    out = n3ds.copy_backups(str(env.sd), env.log)
    assert out["success"] and (out["files"], out["verified"]) == (2, 1)
    assert out["message"].startswith("2 arquivos de backup copiados para ~/Desktop/")
    assert out["sysnand_verified"] is True and out["warnings"] == []
    dest = env.desktop / os.path.basename(out["dest"])
    expected = {
        k.split("/")[-1]: v for k, v in before.items() if not k.endswith("._junk")
    }
    assert tree(dest) == expected and tree(env.sd) == before
    assert_private(env, out, capsys)


def test_copy_backups_corrupt_nand(env, backups, capsys):
    path = backups.folder / backups.nand
    path.write_bytes(b"X" + path.read_bytes()[1:])
    before = tree(env.sd)
    out = n3ds.copy_backups(str(env.sd), env.log)
    assert out["success"] is False and "SysNAND" in out["error"]
    assert (out["files"], out["verified"]) == (1, 0)
    assert out["sysnand_verified"] is False
    dest = env.desktop / os.path.basename(out["dest"])
    assert list(tree(dest)) == [f"{SERIAL}_essential_00.exefs"]
    assert tree(env.sd) == before
    assert_private(env, out, capsys)


def test_sysnand_without_sha_is_copied_but_not_success(env, backups, capsys):
    (backups.folder / (backups.nand + ".sha")).unlink()
    state = inspect(env)["backups"]
    assert state["has_sysnand"] is True and state["sysnand_complete"] is False
    out = n3ds.copy_backups(str(env.sd), env.log)
    assert out["success"] is False and ".sha" in out["error"]
    assert (out["files"], out["verified"], out["sysnand_verified"]) == (2, 0, False)
    assert backups.nand in tree(env.desktop / os.path.basename(out["dest"]))
    assert_private(env, out, capsys)


def test_empty_sysnand_is_incomplete(env, backups):
    (backups.folder / backups.nand).write_bytes(b"")
    (backups.folder / (backups.nand + ".sha")).write_bytes(hashlib.sha256(b"").digest())
    assert inspect(env)["backups"]["sysnand_complete"] is False
    out = n3ds.copy_backups(str(env.sd))
    assert out["success"] is False and out["sysnand_verified"] is False


def test_one_unverified_sysnand_among_two_blocks_verified(env, backups):
    (backups.folder / f"250101_{SERIAL}_sysnand_01.bin").write_bytes(b"parcial")
    assert inspect(env)["backups"]["sysnand_complete"] is False
    out = n3ds.copy_backups(str(env.sd))
    assert out["success"] is False and out["sysnand_verified"] is False


def test_no_sysnand_is_success_with_warning(env, backups):
    (backups.folder / backups.nand).unlink()
    (backups.folder / (backups.nand + ".sha")).unlink()
    out = n3ds.copy_backups(str(env.sd))
    assert out["success"] is True and out["sysnand_verified"] is False
    assert any("SysNAND" in w for w in out["warnings"])


def test_copy_backups_all_corrupt_or_bad_sha_leaves_nothing(env, backups):
    (backups.folder / f"{SERIAL}_essential_00.exefs").unlink()
    (backups.folder / (backups.nand + ".sha")).write_bytes(b"short")
    out = n3ds.copy_backups(str(env.sd), env.log)
    assert out["success"] is False and out["files"] == 0
    assert os.listdir(env.desktop) == []


def test_copy_backups_cancel_leaves_nothing(env, backups, monkeypatch, capsys):
    calls = []

    def cancel():
        calls.append(1)
        if len(calls) > 2:
            raise OperationCancelled()

    monkeypatch.setattr(n3ds, "check_cancelled", cancel)
    with pytest.raises(OperationCancelled):
        n3ds.copy_backups(str(env.sd), env.log)
    assert os.listdir(env.desktop) == []
    assert_private(env, {}, capsys)


def bad_sector(monkeypatch, path):
    """A leitura de ``path`` falha depois do primeiro bloco."""

    class Bad:
        def __init__(self, f):
            self.f, self.reads = f, 0

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            self.f.close()

        def read(self, size):
            self.reads += 1
            if self.reads > 1:
                raise OSError(5, "Input/output error", str(path))
            return self.f.read(min(size, 4))

    def fake(name, mode="r", *a, **k):
        f = open(name, mode, *a, **k)
        return Bad(f) if str(name) == str(path) else f

    monkeypatch.setattr(n3ds, "open", fake, raising=False)


def test_read_error_keeps_the_verified_sysnand(env, backups, monkeypatch, capsys):
    before = tree(env.sd)
    bad_sector(monkeypatch, backups.folder / f"{SERIAL}_essential_00.exefs")
    out = n3ds.copy_backups(str(env.sd), env.log)
    assert out["success"] is False
    assert (out["files"], out["verified"], out["sysnand_verified"]) == (1, 1, True)
    assert out["copied_by_type"] == {"sysnand": 1, "essential": 0, "other": 0}
    assert out["failed_by_type"] == {"sysnand": 0, "essential": 1, "other": 0}
    assert "1 backup dos arquivos essenciais" in out["error"]
    dest = env.desktop / os.path.basename(out["dest"])
    assert sorted(tree(dest)) == [backups.nand, backups.nand + ".sha"]
    assert tree(env.sd) == before
    assert_private(env, out, capsys)


def test_read_error_in_the_sysnand_keeps_the_others(env, backups, monkeypatch, capsys):
    bad_sector(monkeypatch, backups.folder / backups.nand)
    out = n3ds.copy_backups(str(env.sd), env.log)
    assert out["success"] is False and "SysNAND" in out["error"]
    assert out["sysnand_verified"] is False and out["failed_by_type"]["sysnand"] == 1
    dest = env.desktop / os.path.basename(out["dest"])
    assert list(tree(dest)) == [f"{SERIAL}_essential_00.exefs"]
    assert_private(env, out, capsys)


def test_failed_sha_copy_does_not_discard_the_backup(env, backups, monkeypatch, capsys):
    (backups.folder / f"{SERIAL}_essential_00.exefs").unlink()

    def full(*_a):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(n3ds, "_copy_plain", full)
    out = n3ds.copy_backups(str(env.sd), env.log)
    assert out["success"] is False and "1 arquivo .sha" in out["error"]
    assert out["sysnand_verified"] is True
    assert list(tree(env.desktop / os.path.basename(out["dest"]))) == [backups.nand]
    assert_private(env, out, capsys)


def test_copy_backups_space_and_empty(env, backups):
    env.free["bytes"] = 1024
    assert "Espaço" in n3ds.copy_backups(str(env.sd))["error"]
    for p in backups.folder.iterdir():
        p.unlink()
    assert "Nenhum backup" in n3ds.copy_backups(str(env.sd))["error"]
    assert os.listdir(env.desktop) == []


def test_soundhax_card_name_is_the_official_one():
    assert FILENAMES["n3ds_soundhax_usa_n3ds"] == "soundhax-usa-n3ds.m4a"
