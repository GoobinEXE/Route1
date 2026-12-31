import os

import pytest

from core import disks


def test_macos_whole_disk_id():
    assert disks._macos_whole_disk_id("disk4") == "disk4"
    assert disks._macos_whole_disk_id("disk4s1") == "disk4"
    assert disks._macos_whole_disk_id("disk12s3") == "disk12"
    assert disks._macos_whole_disk_id("di") == ""
    assert disks._macos_whole_disk_id("disk4".split("s")[0]) == ""
    assert disks._macos_whole_disk_id("") == ""
    assert disks._macos_whole_disk_id(None) == ""


def test_format_rejects_bad_volume_name(monkeypatch):
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: {"device_id": "disk2", "is_removable": True})
    ok, msg = disks.format_sd_card("/Volumes/SD", volume_name="bad name!")
    assert ok is False
    assert "inválido" in msg.lower() or "invalid" in msg.lower() or "Nome" in msg


def test_format_rejects_unsafe_path(monkeypatch):
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: None)
    ok, msg = disks.format_sd_card("/")
    assert ok is False


def test_windows_letter_validation(monkeypatch):
    ok, msg = disks._format_sd_windows("C:\\", "DSI_SD", expected_device_id="C:")
    assert ok is False
    assert "recusada" in msg.lower() or "inválida" in msg.lower() or "C" in msg


def test_target_cluster_constant():
    assert disks.TARGET_CLUSTER_BYTES == 32768


def test_normalize_profile():
    assert disks.normalize_profile("default") == "default"
    assert disks.normalize_profile("n3ds") == "n3ds"
    assert disks.normalize_profile(" N3DS ") == "n3ds"
    assert disks.normalize_profile("bogus") == "default"
    assert disks.normalize_profile(None) == "default"
    assert disks.normalize_profile(123) == "default"


def test_cluster_bytes_for():
    GiB = 1024**3
    # default: sempre 32 KB, mesmo em cartão enorme.
    assert disks.cluster_bytes_for("default", 256 * GiB) == 32768
    assert disks.cluster_bytes_for("default", 0) == 32768
    # n3ds: 32 KB até ~64 GB, 64 KB em 128 GB+.
    assert disks.cluster_bytes_for("n3ds", 64_000_000_000) == 32768  # ~59,6 GiB
    assert disks.cluster_bytes_for("n3ds", 128_000_000_000) == 65536  # ~119 GiB
    assert disks.cluster_bytes_for("n3ds", 256 * GiB) == 65536
    # Sem tamanho conhecido: cai no padrão seguro de 32 KB.
    assert disks.cluster_bytes_for("n3ds", 0) == 32768


def test_sectors_per_cluster():
    assert disks._sectors_per_cluster(32768) == 64
    assert disks._sectors_per_cluster(65536) == 128
    assert disks._sectors_per_cluster(0) >= 1


def test_macos_newfs_argv_cluster():
    argv32 = disks._macos_newfs_argv("/sbin/newfs_msdos", "SD", "/dev/rdisk4s1")
    assert "-b" in argv32 and "32768" in argv32
    argv64 = disks._macos_newfs_argv("/sbin/newfs_msdos", "SD", "/dev/rdisk4s1", 65536)
    assert "65536" in argv64


def test_macos_admin_shell_c128_for_64k():
    sh = disks._macos_admin_newfs_shell(
        "/sbin/newfs_msdos", "SD", "disk4", "disk4s1", 65536
    )
    assert "-c 128" in sh


def test_format_linux_cmd_64k(monkeypatch, tmp_path):
    sd = tmp_path / "mnt"
    sd.mkdir()
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd

        class R:
            returncode = 0
            stderr = ""
            stdout = ""

        return R()

    monkeypatch.setattr(disks, "_resolve_linux_source", lambda p: "/dev/sdb1")
    monkeypatch.setattr(disks, "_unmount_linux", lambda m, d: (True, "ok"))
    monkeypatch.setattr(disks, "_linux_still_mounted", lambda p: False)
    monkeypatch.setattr(disks.shutil, "which", lambda n: "/usr/bin/mkfs.vfat" if "mkfs" in n else None)
    monkeypatch.setattr(disks.subprocess, "run", fake_run)

    ok, msg = disks._format_sd_linux(
        str(sd), "DSI_SD", expected_device_id="/dev/sdb1", cluster_bytes=65536
    )
    assert ok is True
    assert "128" in captured["cmd"]
    assert "64 KB" in msg


def test_format_windows_cluster_arg(monkeypatch):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd

        class R:
            returncode = 0
            stderr = ""
            stdout = ""

        return R()

    monkeypatch.setattr(disks.shutil, "which", lambda n: "format.com")
    monkeypatch.setattr(disks.subprocess, "run", fake_run)
    ok, msg = disks._format_sd_windows("E:\\", "DSI_SD", expected_device_id="E:", cluster_bytes=65536)
    assert ok is True
    assert "/A:65536" in captured["cmd"]
    assert "64 KB" in msg


def test_format_sd_card_n3ds_large_passes_64k(monkeypatch):
    drive = {"device_id": "disk4s1", "is_removable": True, "total_size_gb": 119.0}
    monkeypatch.setattr(disks, "invalidate_mounted_drives_cache", lambda: None)
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: dict(drive))
    monkeypatch.setattr(disks.sys, "platform", "darwin")
    monkeypatch.setattr(disks, "_macos_whole_disk_size", lambda d: 119 * 1024**3)
    captured = {}

    def fake_macos(mount_path, volume_name, expected_device_id="", cluster_bytes=32768, **_kw):
        captured["cluster_bytes"] = cluster_bytes
        return True, "ok"

    monkeypatch.setattr(disks, "_format_sd_macos", fake_macos)
    ok, msg = disks.format_sd_card("/Volumes/SD", "DSI_SD", profile="n3ds")
    assert ok is True
    assert captured["cluster_bytes"] == 65536


def test_format_sd_card_default_stays_32k(monkeypatch):
    drive = {"device_id": "disk4s1", "is_removable": True, "total_size_gb": 119.0}
    monkeypatch.setattr(disks, "invalidate_mounted_drives_cache", lambda: None)
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: dict(drive))
    monkeypatch.setattr(disks.sys, "platform", "darwin")
    monkeypatch.setattr(disks, "_macos_whole_disk_size", lambda d: 119 * 1024**3)
    captured = {}

    def fake_macos(mount_path, volume_name, expected_device_id="", cluster_bytes=32768, **_kw):
        captured["cluster_bytes"] = cluster_bytes
        return True, "ok"

    monkeypatch.setattr(disks, "_format_sd_macos", fake_macos)
    ok, _ = disks.format_sd_card("/Volumes/SD", "DSI_SD", profile="default")
    assert ok is True
    assert captured["cluster_bytes"] == 32768


def test_get_format_plan_unsafe(monkeypatch):
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: None)
    plan = disks.get_format_plan("/", "n3ds")
    assert plan["success"] is False
    assert plan["cluster_bytes"] is None


def test_get_format_plan_n3ds_large_gpt_warns(monkeypatch):
    drive = {"device_id": "disk4s1", "is_removable": True, "total_size_gb": 119.0}
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: dict(drive))
    monkeypatch.setattr(disks, "_detect_partition_style", lambda m, d: "gpt")
    monkeypatch.setattr(disks, "_macos_whole_disk_size", lambda d: 119 * 1024**3)
    # No macOS a formatação refaz a tabela como MBR: nada a avisar.
    monkeypatch.setattr(disks.sys, "platform", "darwin")
    assert disks.get_format_plan("/Volumes/SD", "n3ds")["warnings"] == []
    monkeypatch.setattr(disks.sys, "platform", "linux")
    plan = disks.get_format_plan("/Volumes/SD", "n3ds")
    assert plan["success"] is True
    assert plan["cluster_bytes"] == 65536
    assert plan["partition_style"] == "gpt"
    assert any("GPT" in w for w in plan["warnings"])


def test_cluster_is_suitable():
    small, large = 64_000_000_000, 128_000_000_000
    assert disks.cluster_is_suitable(32768, large, False)
    assert disks.cluster_is_suitable(65536, large, True)
    assert not disks.cluster_is_suitable(65536, large, False)
    assert not disks.cluster_is_suitable(65536, small, True)


def test_get_format_plan_default_small(monkeypatch):
    drive = {"device_id": "disk4s1", "is_removable": True, "total_size_gb": 29.5}
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: dict(drive))
    monkeypatch.setattr(disks, "_detect_partition_style", lambda m, d: "mbr")
    monkeypatch.setattr(disks, "_macos_whole_disk_size", lambda d: 29 * 1024**3)
    monkeypatch.setattr(disks.sys, "platform", "darwin")
    plan = disks.get_format_plan("/Volumes/SD", "default")
    assert plan["cluster_bytes"] == 32768
    assert plan["partition_style"] == "mbr"
    assert plan["warnings"] == []


def test_macos_partition_style(monkeypatch):
    import plistlib

    def fake(cmd, **kw):
        return plistlib.dumps({"Content": "GUID_partition_scheme"})

    monkeypatch.setattr(disks.subprocess, "check_output", fake)
    assert disks._macos_partition_style("disk4") == "gpt"

    def fake_mbr(cmd, **kw):
        return plistlib.dumps({"Content": "FDisk_partition_scheme"})

    monkeypatch.setattr(disks.subprocess, "check_output", fake_mbr)
    assert disks._macos_partition_style("disk4") == "mbr"


def test_mounted_drives_cache_ttl(monkeypatch):
    calls = {"n": 0}

    def fake_macos():
        calls["n"] += 1
        return [{"name": "SD", "mount_path": "/Volumes/SD", "is_removable": True}]

    monkeypatch.setattr(disks, "_get_mounted_drives_macos", fake_macos)
    monkeypatch.setattr(disks, "_get_mounted_drives_windows", fake_macos)
    monkeypatch.setattr(disks, "_get_mounted_drives_linux", fake_macos)
    disks.invalidate_mounted_drives_cache()
    a = disks.get_mounted_drives()
    b = disks.get_mounted_drives()
    assert calls["n"] == 1
    assert a == b
    c = disks.get_mounted_drives(force_refresh=True)
    assert calls["n"] == 2
    assert c[0]["name"] == "SD"


def test_get_cluster_size_missing_path():
    assert disks.get_cluster_size_bytes("") is None
    assert disks.get_cluster_size_bytes("/nonexistent/path/xyz") is None


def test_format_linux_cmd_includes_sectors(monkeypatch, tmp_path):
    """Garante que mkfs.vfat recebe -s 64 (32 KB)."""
    sd = tmp_path / "mnt"
    sd.mkdir()
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        class R:
            returncode = 0
            stderr = ""
            stdout = ""
        return R()

    monkeypatch.setattr(disks, "_resolve_linux_source", lambda p: "/dev/sdb1")
    monkeypatch.setattr(disks, "_unmount_linux", lambda m, d: (True, "ok"))
    monkeypatch.setattr(disks, "_linux_still_mounted", lambda p: False)
    monkeypatch.setattr(disks.shutil, "which", lambda n: "/usr/bin/mkfs.vfat" if "mkfs" in n else None)
    monkeypatch.setattr(disks.subprocess, "run", fake_run)
    monkeypatch.setattr(disks.sys, "platform", "linux")

    ok, msg = disks._format_sd_linux(str(sd), "DSI_SD", expected_device_id="/dev/sdb1")
    assert ok is True
    assert "-s" in captured["cmd"]
    assert "64" in captured["cmd"]
    assert "32 KB" in msg or "32768" in msg or "cluster" in msg.lower()


def test_is_safe_requires_removable(monkeypatch):
    monkeypatch.setattr(
        disks,
        "get_mounted_drives",
        lambda: [
            {
                "mount_path": "/Volumes/Data",
                "is_removable": False,
                "device_id": "disk9",
            }
        ],
    )
    assert disks.is_safe_mount_path("/Volumes/Data") is False


def test_macos_newfs_needs_privilege():
    assert disks._macos_newfs_needs_privilege(
        1, "newfs_msdos: /dev/rdisk4s1: Permission denied", ""
    )
    assert disks._macos_newfs_needs_privilege(1, "Resource busy", "")
    assert not disks._macos_newfs_needs_privilege(1, "too few clusters for FAT32", "")
    assert not disks._macos_newfs_needs_privilege(0, "Permission denied", "")


class _Proc:
    def __init__(self, code=0, err="", out=""):
        self.returncode = code
        self.stderr = err
        self.stdout = out


def test_macos_force_cluster_retries_admin_on_permission(monkeypatch):
    term_calls = []

    monkeypatch.setattr(disks.subprocess, "run", lambda *a, **k: _Proc(0))
    monkeypatch.setattr(disks, "_macos_newfs_bin", lambda: "/sbin/newfs_msdos")
    monkeypatch.setattr(disks.os, "geteuid", lambda: 501, raising=False)
    monkeypatch.setattr(
        disks,
        "_macos_terminal_newfs",
        lambda *a, **k: term_calls.append(a) or (True, ""),
    )
    monkeypatch.setattr(
        disks,
        "_macos_run_admin_shell",
        lambda sh: (_ for _ in ()).throw(AssertionError("não deve usar osascript")),
    )
    ok, err = disks._macos_force_cluster32("disk4", "disk4s1", "DSI_SD")
    assert ok is True
    assert err == ""
    assert term_calls


def test_macos_force_cluster_terminal_fallback_on_eperm(monkeypatch):
    """Mantido: euid!=0 usa Terminal diretamente (sem osascript)."""
    term_calls = []

    monkeypatch.setattr(disks.subprocess, "run", lambda *a, **k: _Proc(0))
    monkeypatch.setattr(disks, "_macos_newfs_bin", lambda: "/sbin/newfs_msdos")
    monkeypatch.setattr(disks.os, "geteuid", lambda: 501, raising=False)
    monkeypatch.setattr(
        disks,
        "_macos_terminal_newfs",
        lambda *a, **k: term_calls.append(a) or (True, ""),
    )
    ok, err = disks._macos_force_cluster32("disk4", "disk4s1", "DSI_SD")
    assert ok is True
    assert term_calls


def test_macos_admin_shell_uses_disk_c64():
    sh = disks._macos_admin_newfs_shell(
        "/sbin/newfs_msdos", "DSI_SD", "disk4", "disk4s1"
    )
    assert "-c 64" in sh
    assert "/dev/disk4s1" in sh
    assert "unmountDisk force /dev/disk4" in sh
    ok, _ = disks._macos_force_cluster32("disk4;rm", "disk4s1", "DSI_SD")
    assert ok is False
    ok, _ = disks._macos_force_cluster32("disk4", "disk5s1", "DSI_SD")
    assert ok is False


def test_resolve_safe_drive_match(monkeypatch, tmp_path):
    sd = tmp_path / "SD"
    sd.mkdir()
    monkeypatch.setattr(
        disks,
        "get_mounted_drives",
        lambda: [
            {
                "mount_path": str(sd),
                "is_removable": True,
                "device_id": "disk3s1",
                "fs_type": "FAT32",
            }
        ],
    )
    d = disks.resolve_safe_drive(str(sd))
    assert d is not None
    assert d["device_id"] == "disk3s1"


def test_macos_rejects_mounted_disk_images():
    """Um .dmg montado (ex.: o instalador do app) não pode aparecer como cartão."""
    dmg = {
        "BusProtocol": "Disk Image",
        "Removable": True,
        "RemovableMedia": True,
        "Internal": False,
        "Ejectable": True,
        "TotalSize": 1_090_000_000,
    }
    assert disks._macos_volume_allowed(dmg) is False
    virtual = dict(dmg, BusProtocol="", VirtualOrPhysical="Virtual")
    assert disks._macos_volume_allowed(virtual) is False


def test_macos_accepts_sd_reader_and_usb():
    sd = {"BusProtocol": "Secure Digital", "Removable": True, "Internal": False, "TotalSize": 32_000_000_000}
    usb = {"BusProtocol": "USB", "RemovableMedia": True, "Internal": False, "TotalSize": 16_000_000_000}
    assert disks._macos_volume_allowed(sd) is True
    assert disks._macos_volume_allowed(usb) is True


def _fake_diskutil(info, layout):
    import plistlib

    def fake(cmd, **_kw):
        if cmd[:2] == ["diskutil", "info"]:
            return plistlib.dumps(info)
        if cmd[:2] == ["diskutil", "list"]:
            return plistlib.dumps(layout)
        raise AssertionError(cmd)

    return fake


def test_macos_refuses_multi_partition_whole_disk(monkeypatch):
    from core import disks

    info = {"BusProtocol": "USB", "Removable": True, "TotalSize": 64 * 1024**3}
    layout = {"AllDisksAndPartitions": [{"Partitions": [
        {"DeviceIdentifier": "disk4s1", "Content": "EFI"},
        {"DeviceIdentifier": "disk4s2", "Content": "DOS_FAT_32"},
        {"DeviceIdentifier": "disk4s3", "Content": "Apple_HFS"},
    ]}]}
    monkeypatch.setattr(disks.subprocess, "check_output", _fake_diskutil(info, layout))
    assert "mais de uma partição" in disks._macos_whole_disk_refusal("disk4")


def test_macos_refuses_oversized_whole_disk(monkeypatch):
    from core import disks

    info = {"BusProtocol": "USB", "Removable": True, "TotalSize": 2 * 1024**4}
    layout = {"AllDisksAndPartitions": [{"Partitions": [
        {"DeviceIdentifier": "disk4s1", "Content": "DOS_FAT_32"},
    ]}]}
    monkeypatch.setattr(disks.subprocess, "check_output", _fake_diskutil(info, layout))
    assert disks._macos_whole_disk_refusal("disk4")


def test_macos_accepts_single_partition_sd(monkeypatch):
    from core import disks

    info = {"BusProtocol": "Secure Digital", "Removable": True, "TotalSize": 32 * 1024**3}
    layout = {"AllDisksAndPartitions": [{"Partitions": [
        {"DeviceIdentifier": "disk4s1", "Content": "DOS_FAT_32"},
    ]}]}
    monkeypatch.setattr(disks.subprocess, "check_output", _fake_diskutil(info, layout))
    assert disks._macos_whole_disk_refusal("disk4") is None


# --- Identidade do volume e listagem por sistema (APIs simuladas) -------------

import ctypes
import io
import json
import plistlib
import shutil
import struct
import subprocess
import sys
import types
from ctypes import wintypes


class _FakeFn:
    """Função de DLL simulada que aceita argtypes/restype como a do ctypes."""

    def __init__(self, impl):
        self.impl = impl
        self.argtypes = None
        self.restype = None
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        return self.impl(*args)


def _fake_windll(monkeypatch, **fns):
    kernel32 = types.SimpleNamespace(**{k: _FakeFn(v) for k, v in fns.items()})
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(kernel32=kernel32), raising=False)
    return kernel32


def test_windows_bus_type_keeps_64bit_handle(monkeypatch):
    big_handle = 0x7FFF_0000_1234  # não cabe em int de 32 bits
    seen = {}

    def ioctl(handle, code, inbuf, insize, buf, bufsize, returned, overlapped):
        seen["ioctl_handle"] = handle
        raw = struct.pack("<IIBBBBIIIIII", 1, 36, 0, 0, 1, 0, 0, 0, 0, 0, 12, 0)
        ctypes.memmove(buf, raw, len(raw))
        returned._obj.value = len(raw)
        return 1

    k32 = _fake_windll(
        monkeypatch,
        CreateFileW=lambda *a: big_handle,
        DeviceIoControl=ioctl,
        CloseHandle=lambda h: seen.setdefault("closed", h) and 1,
    )
    assert disks._windows_bus_type("E:\\") == 12
    assert seen["ioctl_handle"] == big_handle
    assert seen["closed"] == big_handle
    # Sem estas declarações o ctypes real trunca o HANDLE.
    assert k32.DeviceIoControl.argtypes[0] is wintypes.HANDLE
    assert k32.DeviceIoControl.restype is wintypes.BOOL
    assert k32.CloseHandle.argtypes == [wintypes.HANDLE]
    assert k32.CloseHandle.restype is wintypes.BOOL


def test_windows_bus_type_short_reply_and_invalid_handle(monkeypatch):
    def short_ioctl(handle, code, inbuf, insize, buf, bufsize, returned, overlapped):
        returned._obj.value = 8
        return 1

    k32 = _fake_windll(
        monkeypatch,
        CreateFileW=lambda *a: 0x1000,
        DeviceIoControl=short_ioctl,
        CloseHandle=lambda h: 1,
    )
    assert disks._windows_bus_type("E:\\") is None
    assert k32.CloseHandle.calls == [(0x1000,)]

    _fake_windll(
        monkeypatch,
        CreateFileW=lambda *a: wintypes.HANDLE(-1).value,
        DeviceIoControl=lambda *a: 1,
        CloseHandle=lambda h: 1,
    )
    assert disks._windows_bus_type("E:\\") is None
    assert disks._windows_bus_type("bad") is None


def _windows_listing_fakes(monkeypatch, serial=0x1234ABCD):
    roots = "C:\\\x00E:\\\x00F:\\\x00\x00"

    def drive_strings(n, buf):
        buf[0:len(roots)] = roots
        return len(roots) - 1

    def free_space(root, _avail, total, free):
        if root == "F:\\":
            return 0  # leitor sem cartão
        total._obj.value = 32 * 1024**3
        free._obj.value = 30 * 1024**3
        return 1

    def volume_info(root, vol, nvol, ser, _mx, _flags, fs, nfs):
        vol.value = "SDCARD"
        fs.value = "FAT32"
        ser._obj.value = serial
        return 1

    k32 = _fake_windll(
        monkeypatch,
        GetLogicalDriveStringsW=drive_strings,
        GetDriveTypeW=lambda root: 3 if root.startswith("C:") else 2,
        GetDiskFreeSpaceExW=free_space,
        GetVolumeInformationW=volume_info,
    )
    monkeypatch.setattr(disks, "_windows_bus_type", lambda root: 12)
    return k32


def test_get_mounted_drives_windows_fills_serial(monkeypatch):
    k32 = _windows_listing_fakes(monkeypatch)
    drives = disks._get_mounted_drives_windows()
    assert [d["mount_path"] for d in drives] == ["E:\\"]
    d = drives[0]
    assert d["volume_id"] == "1234-ABCD"
    assert d["fs_type"] == "FAT32"
    assert d["name"] == "SDCARD"
    assert d["bus_protocol"] == "SD/MMC"
    assert d["total_size_gb"] == 32.0
    # Tamanhos dos buffers em TCHARs, número de série por ponteiro.
    vi = k32.GetVolumeInformationW
    assert vi.argtypes[3] is not None and vi.restype is wintypes.BOOL
    assert vi.calls[0][2] == 261 and vi.calls[0][7] == 261


def test_get_mounted_drives_windows_serial_failure_leaves_empty(monkeypatch):
    k32 = _windows_listing_fakes(monkeypatch)
    k32.GetVolumeInformationW.impl = lambda *a: 0
    drives = disks._get_mounted_drives_windows()
    assert drives and drives[0]["volume_id"] == ""
    assert drives[0]["name"] == "E:"


def test_linux_lsblk_listing_reads_uuid(monkeypatch):
    seen = {}
    payload = {
        "blockdevices": [
            {
                "name": "sdb", "type": "disk", "rm": True, "mountpoint": None,
                "children": [
                    {
                        "name": "sdb1", "type": "part", "rm": True,
                        "mountpoint": "/media/u/SD", "fstype": "vfat", "uuid": "ABCD-1234",
                    }
                ],
            },
            {"name": "sda1", "type": "part", "rm": False, "mountpoint": "/", "uuid": "x"},
        ]
    }

    def fake_check_output(cmd, **kw):
        seen["cmd"] = cmd
        seen["timeout"] = kw.get("timeout")
        return json.dumps(payload)

    monkeypatch.setattr(disks.shutil, "which", lambda n: "/usr/bin/lsblk" if n == "lsblk" else None)
    monkeypatch.setattr(disks.subprocess, "check_output", fake_check_output)
    monkeypatch.setattr(disks, "_statvfs_sizes", lambda m: (32 * 1024**3, 1024**3))
    drives = disks._get_mounted_drives_linux()
    assert len(drives) == 1
    assert drives[0]["device_id"] == "/dev/sdb1"
    assert drives[0]["volume_id"] == "ABCD-1234"
    assert "UUID" in seen["cmd"][-1]
    assert seen["timeout"]


def test_linux_fs_uuid_lsblk_then_by_uuid(monkeypatch):
    calls = []

    def fake_check_output(cmd, **kw):
        calls.append((cmd, kw.get("timeout")))
        return "ABCD-1234\n"

    monkeypatch.setattr(disks.shutil, "which", lambda n: "/usr/bin/lsblk")
    monkeypatch.setattr(disks.subprocess, "check_output", fake_check_output)
    assert disks._linux_fs_uuid("/dev/sdb1") == "ABCD-1234"
    assert calls == [(["lsblk", "-dno", "UUID", "/dev/sdb1"], disks._SUBPROC_INFO_TIMEOUT)]
    assert disks._linux_fs_uuid("sdb1") == ""
    assert disks._linux_fs_uuid(None) == ""

    # Sem lsblk: links de /dev/disk/by-uuid.
    links = {
        "/dev/sdb1": "/dev/sdb1",
        "/fake/by-uuid/AAAA-1111": "/dev/sda1",
        "/fake/by-uuid/BBBB-2222": "/dev/sdb1",
    }
    monkeypatch.setattr(disks.shutil, "which", lambda n: None)
    monkeypatch.setattr(disks, "_LINUX_BY_UUID", "/fake/by-uuid")
    monkeypatch.setattr(disks.os.path, "join", lambda a, b: f"{a}/{b}")
    monkeypatch.setattr(disks.os.path, "realpath", lambda p: links.get(p, p))
    monkeypatch.setattr(
        disks.os, "listdir",
        lambda p: ["AAAA-1111", "BBBB-2222"] if p == "/fake/by-uuid" else [],
    )
    assert disks._linux_fs_uuid("/dev/sdb1") == "BBBB-2222"


def test_linux_fallback_listing_fills_uuid(monkeypatch):
    monkeypatch.setattr(disks.shutil, "which", lambda n: None)
    monkeypatch.setattr(disks, "_linux_mount_candidates", lambda: ["/media/u"])
    monkeypatch.setattr(disks.os, "listdir", lambda p: ["SD"] if p == "/media/u" else [])
    monkeypatch.setattr(disks.os.path, "join", lambda a, b: f"{a}/{b}")
    monkeypatch.setattr(disks.os.path, "ismount", lambda p: p == "/media/u/SD")
    monkeypatch.setattr(disks, "_linux_is_removable_mount", lambda p: True)
    monkeypatch.setattr(disks, "_statvfs_sizes", lambda p: (16 * 1024**3, 1024**3))
    monkeypatch.setattr(disks, "_resolve_linux_source", lambda p: "/dev/sdc1")
    monkeypatch.setattr(disks, "_linux_fs_type", lambda p: "vfat")
    monkeypatch.setattr(disks, "_linux_fs_uuid", lambda d: "C0DE-0001" if d == "/dev/sdc1" else "")
    drives = disks._get_mounted_drives_linux()
    assert [(d["mount_path"], d["volume_id"]) for d in drives] == [("/media/u/SD", "C0DE-0001")]


def test_linux_partition_style(monkeypatch):
    outputs = iter(["\ndos\n", "gpt\n", ""])
    monkeypatch.setattr(disks.shutil, "which", lambda n: "/usr/bin/lsblk")
    monkeypatch.setattr(disks.subprocess, "check_output", lambda cmd, **kw: next(outputs))
    assert disks._linux_partition_style("/dev/sdb1") == "mbr"
    assert disks._linux_partition_style("/dev/sdb1") == "gpt"
    assert disks._linux_partition_style("/dev/sdb1") is None
    assert disks._linux_partition_style("") is None

    def boom(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 30)

    monkeypatch.setattr(disks.subprocess, "check_output", boom)
    assert disks._linux_partition_style("/dev/sdb1") is None
    monkeypatch.setattr(disks.shutil, "which", lambda n: None)
    assert disks._linux_partition_style("/dev/sdb1") is None


def test_windows_partition_style(monkeypatch):
    seen = []

    def fake(cmd, **kw):
        seen.append((cmd, kw.get("timeout")))
        return {"E": "MBR\r\n", "F": "GPT\r\n"}.get(cmd[-1].split()[2], "RAW")

    monkeypatch.setattr(disks.shutil, "which", lambda n: "powershell.exe" if n == "powershell" else None)
    monkeypatch.setattr(disks.subprocess, "check_output", fake)
    assert disks._windows_partition_style("E:") == "mbr"
    assert disks._windows_partition_style("F:\\") == "gpt"
    assert disks._windows_partition_style("G:") is None
    assert disks._windows_partition_style("1:") is None
    assert seen[0][0][:4] == ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command"]
    assert "-DriveLetter E " in seen[0][0][-1] and seen[0][1]
    monkeypatch.setattr(disks.shutil, "which", lambda n: None)
    assert disks._windows_partition_style("E:") is None


# --- Plano e formatação: tamanho e identidade --------------------------------


def test_macos_plan_and_format_use_whole_disk_size(monkeypatch):
    """Volume pequeno num cartão de 128 GB: o macOS apaga o disco inteiro."""
    drive = {"device_id": "disk4s1", "is_removable": True, "total_size_gb": 10.0}
    asked = []
    monkeypatch.setattr(disks.sys, "platform", "darwin")
    monkeypatch.setattr(disks, "invalidate_mounted_drives_cache", lambda: None)
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: dict(drive))
    monkeypatch.setattr(disks, "_detect_partition_style", lambda m, d: "mbr")
    monkeypatch.setattr(
        disks, "_macos_whole_disk_size", lambda d: asked.append(d) or 119 * 1024**3
    )
    plan = disks.get_format_plan("/Volumes/SD", "n3ds")
    assert plan["cluster_bytes"] == 65536
    assert plan["size_bytes"] == 119 * 1024**3
    captured = {}

    def fake_macos(mount_path, volume_name, cluster_bytes=32768, **kw):
        captured["cluster_bytes"] = cluster_bytes
        return True, "ok"

    monkeypatch.setattr(disks, "_format_sd_macos", fake_macos)
    ok, _ = disks.format_sd_card("/Volumes/SD", "DSI_SD", profile="n3ds")
    assert ok is True
    assert captured["cluster_bytes"] == plan["cluster_bytes"]
    assert asked == ["disk4", "disk4"]


def test_macos_whole_disk_size_reads_total(monkeypatch):
    seen = []

    def fake(cmd, **kw):
        seen.append(cmd)
        return plistlib.dumps({"TotalSize": 128_000_000_000})

    monkeypatch.setattr(disks.subprocess, "check_output", fake)
    assert disks._macos_whole_disk_size("disk4") == 128_000_000_000
    assert seen == [["diskutil", "info", "-plist", "/dev/disk4"]]
    assert disks._macos_whole_disk_size("") == 0
    monkeypatch.setattr(
        disks.subprocess, "check_output",
        lambda cmd, **kw: (_ for _ in ()).throw(subprocess.TimeoutExpired(cmd, 30)),
    )
    assert disks._macos_whole_disk_size("disk4") == 0


def test_linux_and_windows_keep_partition_size(monkeypatch):
    drive = {"device_id": "/dev/sdb1", "is_removable": True, "total_size_gb": 10.0}
    monkeypatch.setattr(
        disks, "_macos_whole_disk_size",
        lambda d: (_ for _ in ()).throw(AssertionError("só no macOS")),
    )
    for plat in ("linux", "win32"):
        monkeypatch.setattr(disks.sys, "platform", plat)
        assert disks._format_size_bytes(drive) == 10 * 1024**3


def test_plan_warns_when_size_unknown_for_n3ds(monkeypatch):
    drive = {"device_id": "disk4s1", "is_removable": True, "total_size_gb": 119.0}
    monkeypatch.setattr(disks.sys, "platform", "darwin")
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: dict(drive))
    monkeypatch.setattr(disks, "_detect_partition_style", lambda m, d: "mbr")
    monkeypatch.setattr(disks, "_macos_whole_disk_size", lambda d: 0)
    plan = disks.get_format_plan("/Volumes/SD", "n3ds")
    assert plan["cluster_bytes"] == 32768
    assert any("tamanho do cartão" in w for w in plan["warnings"])
    assert disks.get_format_plan("/Volumes/SD", "default")["warnings"] == []


def test_plan_windows_warns_above_32gb(monkeypatch):
    monkeypatch.setattr(disks.sys, "platform", "win32")
    monkeypatch.setattr(disks, "_detect_partition_style", lambda m, d: "mbr")
    big = {"device_id": "E:", "is_removable": True, "total_size_gb": 59.5}
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: dict(big))
    plan = disks.get_format_plan("E:\\", "default")
    assert any("32 GB" in w and "GUIFormat" in w and "32768" in w for w in plan["warnings"])
    small = dict(big, total_size_gb=29.7)
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: dict(small))
    assert disks.get_format_plan("E:\\", "default")["warnings"] == []


def _swap_after(n_calls, first, second):
    calls = {"n": 0}

    def resolve(_p):
        calls["n"] += 1
        return dict(first if calls["n"] <= n_calls else second)

    return resolve


@pytest.mark.parametrize("plat", ["darwin", "win32", "linux"])
def test_format_sd_card_refuses_card_swapped_before_format(monkeypatch, plat):
    first = {"device_id": "/dev/sdb1" if plat == "linux" else ("E:" if plat == "win32" else "disk4s1"),
             "is_removable": True, "total_size_gb": 29.5, "volume_id": "AAAA-1111"}
    second = dict(first, volume_id="BBBB-2222")
    monkeypatch.setattr(disks.sys, "platform", plat)
    monkeypatch.setattr(disks, "invalidate_mounted_drives_cache", lambda: None)
    # volume_identity + entrada do drive leem o 1º cartão; a consulta final, o 2º.
    monkeypatch.setattr(disks, "resolve_safe_drive", _swap_after(2, first, second))
    monkeypatch.setattr(disks, "_macos_whole_disk_size", lambda d: 29 * 1024**3)
    monkeypatch.setattr(disks, "_linux_is_removable_mount", lambda p: True)
    called = []
    for name in ("_format_sd_macos", "_format_sd_windows", "_format_sd_linux"):
        monkeypatch.setattr(disks, name, lambda *a, **k: called.append(a) or (True, "ok"))
    ok, msg = disks.format_sd_card("/mnt/SD", "DSI_SD")
    assert ok is False
    assert "mudou" in msg and "Nada foi gravado" in msg
    assert called == []


@pytest.mark.parametrize("plat", ["darwin", "win32", "linux"])
def test_format_sd_card_passes_volume_id_down(monkeypatch, plat):
    drive = {"device_id": "/dev/sdb1" if plat == "linux" else ("E:" if plat == "win32" else "disk4s1"),
             "is_removable": True, "total_size_gb": 29.5, "volume_id": "AAAA-1111"}
    monkeypatch.setattr(disks.sys, "platform", plat)
    monkeypatch.setattr(disks, "invalidate_mounted_drives_cache", lambda: None)
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: dict(drive))
    monkeypatch.setattr(disks, "_macos_whole_disk_size", lambda d: 29 * 1024**3)
    monkeypatch.setattr(disks, "_linux_is_removable_mount", lambda p: True)
    seen = {}
    for name in ("_format_sd_macos", "_format_sd_windows", "_format_sd_linux"):
        monkeypatch.setattr(disks, name, lambda *a, **k: seen.update(k) or (True, "ok"))
    ok, _ = disks.format_sd_card("/mnt/SD", "DSI_SD")
    assert ok is True
    assert seen["expected_volume_id"] == "AAAA-1111"


def test_format_sd_card_windows_needs_serial(monkeypatch):
    drive = {"device_id": "E:", "is_removable": True, "total_size_gb": 29.5, "volume_id": ""}
    monkeypatch.setattr(disks.sys, "platform", "win32")
    monkeypatch.setattr(disks, "invalidate_mounted_drives_cache", lambda: None)
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda p: dict(drive))
    monkeypatch.setattr(
        disks, "_format_sd_windows",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deve formatar")),
    )
    ok, msg = disks.format_sd_card("E:\\", "DSI_SD")
    assert ok is False
    assert "número de série" in msg


def test_format_windows_refuses_swapped_card_same_letter(monkeypatch):
    runs = []
    monkeypatch.setattr(disks.shutil, "which", lambda n: "format.com")
    monkeypatch.setattr(disks.subprocess, "run", lambda cmd, **kw: runs.append(cmd) or _Proc(0))
    monkeypatch.setattr(disks, "_windows_volume_info", lambda root: ("SD", "FAT32", "BBBB-2222"))
    ok, msg = disks._format_sd_windows(
        "E:\\", "DSI_SD", expected_device_id="E:", expected_volume_id="AAAA-1111"
    )
    assert ok is False and "trocado" in msg
    monkeypatch.setattr(disks, "_windows_volume_info", lambda root: None)
    ok, _ = disks._format_sd_windows(
        "E:\\", "DSI_SD", expected_device_id="E:", expected_volume_id="AAAA-1111"
    )
    assert ok is False
    assert runs == []
    monkeypatch.setattr(disks, "_windows_volume_info", lambda root: ("SD", "FAT32", "AAAA-1111"))
    ok, _ = disks._format_sd_windows(
        "E:\\", "DSI_SD", expected_device_id="E:", expected_volume_id="AAAA-1111"
    )
    assert ok is True and len(runs) == 1


def test_format_macos_refuses_swapped_volume_uuid(monkeypatch):
    info = {
        "BusProtocol": "USB", "Removable": True, "TotalSize": 32 * 1024**3,
        "DeviceIdentifier": "disk4s1", "ParentWholeDisk": "disk4", "VolumeUUID": "NEW",
    }
    monkeypatch.setattr(disks.subprocess, "check_output", lambda cmd, **kw: plistlib.dumps(info))
    monkeypatch.setattr(
        disks.subprocess, "run",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deve particionar")),
    )
    ok, msg = disks._format_sd_macos(
        "/Volumes/SD", "DSI_SD", expected_device_id="disk4s1", expected_volume_id="OLD"
    )
    assert ok is False and "trocado" in msg


def test_format_linux_refuses_swapped_uuid(monkeypatch, tmp_path):
    monkeypatch.setattr(disks, "_resolve_linux_source", lambda p: "/dev/sdb1")
    monkeypatch.setattr(disks, "_linux_fs_uuid", lambda d: "BBBB-2222")
    monkeypatch.setattr(
        disks, "_unmount_linux",
        lambda *a: (_ for _ in ()).throw(AssertionError("não deve desmontar")),
    )
    ok, msg = disks._format_sd_linux(
        str(tmp_path), "DSI_SD", expected_device_id="/dev/sdb1",
        expected_volume_id="AAAA-1111",
    )
    assert ok is False and "trocado" in msg


# --- Terminal + sudo no macOS: token e identidade -----------------------------

_FP = {"disk_size": 128_000_000_000, "part_size": 127_000_000_000, "volume_uuid": "ABC-123"}


class _Clock:
    def __init__(self, step=50.0, on_sleep=None):
        self.now = 0.0
        self.step = step
        self.on_sleep = on_sleep
        self.sleeps = 0

    def monotonic(self):
        self.now += self.step
        return self.now

    def sleep(self, _s):
        self.sleeps += 1
        if self.on_sleep:
            self.on_sleep(self.sleeps)


def _terminal_env(monkeypatch, clock, fingerprint=_FP):
    state = {}

    def fake_run(cmd, **kw):
        assert cmd[0] == "open"
        state["cmd_path"] = cmd[1]
        state["work"] = os.path.dirname(cmd[1])
        with open(cmd[1], encoding="utf-8") as f:
            state["script"] = f.read()
        state["token_existed"] = os.path.isfile(os.path.join(state["work"], "token"))
        return _Proc(0)

    monkeypatch.setattr(disks, "_macos_disk_fingerprint", lambda d, p: fingerprint)
    monkeypatch.setattr(disks.subprocess, "run", fake_run)
    monkeypatch.setattr(disks, "time", types.SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep))
    return state


def test_terminal_newfs_without_fingerprint_does_not_open(monkeypatch):
    monkeypatch.setattr(disks, "_macos_disk_fingerprint", lambda d, p: None)
    monkeypatch.setattr(
        disks.subprocess, "run",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deve abrir o Terminal")),
    )
    ok, msg = disks._macos_terminal_newfs("/sbin/newfs_msdos", "DSI_SD", "disk4", "disk4s1")
    assert ok is False and "Nada foi gravado" in msg


def test_terminal_newfs_timeout_removes_token_first(monkeypatch):
    clock = _Clock()
    state = _terminal_env(monkeypatch, clock)
    removed = []
    real_remove = os.remove

    def tracking_remove(path):
        removed.append(os.path.basename(path))
        real_remove(path)

    monkeypatch.setattr(disks.os, "remove", tracking_remove)
    ok, msg = disks._macos_terminal_newfs("/sbin/newfs_msdos", "DSI_SD", "disk4", "disk4s1")
    assert ok is False
    assert "não foi alterado" in msg
    assert state["token_existed"] is True
    assert removed[0] == "token"
    assert not os.path.exists(state["work"])


def test_terminal_newfs_timeout_after_claim_is_uncertain(monkeypatch):
    holder = {}

    def script_claims(n):
        if n == 1:  # o script do Terminal tomou o token e começou o newfs
            w = holder["state"]["work"]
            os.rename(os.path.join(w, "token"), os.path.join(w, "claimed"))

    clock = _Clock(on_sleep=script_claims)
    holder["state"] = _terminal_env(monkeypatch, clock)
    ok, msg = disks._macos_terminal_newfs("/sbin/newfs_msdos", "DSI_SD", "disk4", "disk4s1")
    assert ok is False
    assert "começou" in msg
    assert "não foi alterado" not in msg
    # Esperou a folga depois do tempo esgotado antes de desistir.
    assert clock.now >= disks._SUBPROC_FORMAT_TIMEOUT + disks._TERMINAL_CLAIM_GRACE_S


def test_terminal_newfs_reports_ok_and_fail(monkeypatch):
    holder = {}

    def mark(name):
        def _on_sleep(n):
            if n == 1:
                w = holder["state"]["work"]
                with open(os.path.join(w, name), "w") as f:
                    f.write("")
                if name == "fail":
                    with open(os.path.join(w, "log.txt"), "w", encoding="utf-8") as f:
                        f.write("FAIL: o cartão no leitor não é o que o app preparou.")
        return _on_sleep

    clock = _Clock(step=0.1, on_sleep=mark("ok"))
    holder["state"] = _terminal_env(monkeypatch, clock)
    assert disks._macos_terminal_newfs("/sbin/newfs_msdos", "DSI_SD", "disk4", "disk4s1") == (True, "")

    clock = _Clock(step=0.1, on_sleep=mark("fail"))
    holder["state"] = _terminal_env(monkeypatch, clock)
    ok, msg = disks._macos_terminal_newfs("/sbin/newfs_msdos", "DSI_SD", "disk4", "disk4s1")
    assert ok is False and "não é o que o app preparou" in msg


def test_terminal_script_order_and_quoting():
    paths = {k: f"/tmp/route 1/it's/{k}" for k in ("log", "ok", "fail", "token", "claim")}
    script = disks._macos_terminal_script(
        paths, "/sbin/newfs_msdos", "DSI_SD", "disk4", "disk4s1", 65536, _FP
    )
    order = [
        '"$SUDO" -v',
        '[ -f "$TOKEN" ]',
        'r1_same_disk || r1_fail "$OTHER"\n"$DISKUTIL" unmountDisk',
        'r1_same_disk || r1_fail "$OTHER"\nmv',
        'mv "$TOKEN" "$CLAIM"',
        '"$SUDO" "$NEWFS"',
    ]
    positions = [script.index(x) for x in order]
    assert positions == sorted(positions)
    assert "TOKEN='/tmp/route 1/it'\"'\"'s/token'" in script
    assert "SPC=128" in script
    assert "EXP_DISK_SIZE=128000000000" in script and "EXP_UUID=ABC-123" in script


def _write_exe(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


@pytest.mark.skipif(
    sys.platform == "win32" or not shutil.which("bash") or not shutil.which("awk"),
    reason="precisa de bash e awk",
)
@pytest.mark.parametrize(
    "case", ["ok", "no_token", "disk_size", "part_size", "uuid"],
)
def test_terminal_script_runs_with_fakes(tmp_path, case):
    """Roda o .command de verdade com diskutil, sudo e newfs falsos (disk999)."""
    fake = tmp_path / "fake dir"
    fake.mkdir()
    work = tmp_path / "work dir"
    work.mkdir()
    (fake / "disk.plist").write_bytes(plistlib.dumps({"TotalSize": 128_000_000_000}))
    (fake / "part.plist").write_bytes(
        plistlib.dumps({"TotalSize": 127_000_000_000, "VolumeUUID": "ABC-123"})
    )
    _write_exe(fake / "diskutil", """#!/bin/bash
case "$1" in
  info) case "$3" in
          /dev/disk999) cat "$R1_FAKE/disk.plist" ;;
          /dev/disk999s1) cat "$R1_FAKE/part.plist" ;;
          *) exit 1 ;;
        esac ;;
  unmountDisk) echo "unmounted $3" ;;
  *) exit 1 ;;
esac
""")
    _write_exe(fake / "sudo", '#!/bin/bash\n[ "$1" = "-v" ] && exit 0\nexec "$@"\n')
    _write_exe(fake / "newfs", '#!/bin/bash\necho "$@" > "$R1_FAKE/newfs_called"\nexit 0\n')

    fp = dict(_FP)
    if case == "disk_size":
        fp["disk_size"] = 64_000_000_000
    elif case == "part_size":
        fp["part_size"] = 1
    elif case == "uuid":
        fp["volume_uuid"] = "OUTRO-CARTAO"
    paths = {k: str(work / k) for k in ("log", "ok", "fail", "token", "claim")}
    script = disks._macos_terminal_script(
        paths, str(fake / "newfs"), "DSI_SD", "disk999", "disk999s1", 65536, fp,
        diskutil_bin=str(fake / "diskutil"), sudo_bin=str(fake / "sudo"),
    )
    # Nunca chamar as ferramentas reais contra um disco.
    assert "/usr/sbin/diskutil" not in script and "/usr/bin/sudo" not in script
    assert "/sbin/newfs_msdos" not in script
    if case != "no_token":
        (work / "token").write_text("route1\n")
    cmd = work / "format.command"
    cmd.write_text(script, encoding="utf-8")
    res = subprocess.run(
        ["bash", str(cmd)],
        env={"PATH": "/usr/bin:/bin", "R1_FAKE": str(fake)},
        capture_output=True,
        text=True,
        timeout=30,
    )
    newfs_called = fake / "newfs_called"
    if case == "ok":
        assert res.returncode == 0, res.stdout + res.stderr
        assert (work / "ok").exists() and (work / "claim").exists()
        assert not (work / "token").exists()
        assert newfs_called.read_text().split() == [
            "-F", "32", "-S", "512", "-c", "128", "-v", "DSI_SD", "/dev/disk999s1",
        ]
    elif case == "no_token":
        assert res.returncode == 3
        assert not newfs_called.exists()
        assert not (work / "ok").exists() and not (work / "fail").exists()
    else:
        assert res.returncode == 1
        assert not newfs_called.exists()
        assert (work / "fail").exists() and (work / "token").exists()
        assert "Nada foi gravado" in (work / "log").read_text(encoding="utf-8")


def test_macos_disk_fingerprint(monkeypatch):
    def fake(cmd, **kw):
        if cmd[-1] == "/dev/disk4":
            return plistlib.dumps({"TotalSize": 128_000_000_000})
        return plistlib.dumps({"TotalSize": 127_000_000_000, "VolumeUUID": "ABC"})

    monkeypatch.setattr(disks.subprocess, "check_output", fake)
    assert disks._macos_disk_fingerprint("disk4", "disk4s1") == {
        "disk_size": 128_000_000_000, "part_size": 127_000_000_000, "volume_uuid": "ABC",
    }
    monkeypatch.setattr(disks.subprocess, "check_output", lambda cmd, **kw: plistlib.dumps({}))
    assert disks._macos_disk_fingerprint("disk4", "disk4s1") is None


# --- core.n3ds: leitura real de /proc/self/mounts e do tipo FAT ---------------


def _fake_mounts(monkeypatch, n3ds, text):
    real_open = open

    def fake_open(path, *a, **k):
        if path == "/proc/self/mounts":
            if text is None:
                raise OSError("sem /proc")
            return io.StringIO(text)
        return real_open(path, *a, **k)

    monkeypatch.setattr(n3ds, "open", fake_open, raising=False)
    monkeypatch.setattr(n3ds.os.path, "realpath", lambda p: p)


def test_n3ds_linux_mount_entry_real(monkeypatch):
    from core import n3ds

    _fake_mounts(monkeypatch, n3ds, (
        "/dev/sda2 / ext4 rw 0 0\n"
        "/dev/sdb1 /media/u/MY\\040SD vfat rw 0 0\n"
        "short line\n"
        "/dev/sdc1 /media/u/MY\\040SD exFAT rw 0 0\n"
    ))
    # A última montagem no mesmo ponto é a que vale.
    assert n3ds._linux_mount_entry("/media/u/MY SD") == ("/dev/sdc1", "exfat")
    assert n3ds._linux_mount_entry("/media/u/NADA") == (None, None)
    _fake_mounts(monkeypatch, n3ds, None)
    assert n3ds._linux_mount_entry("/media/u/MY SD") == (None, None)


@pytest.mark.parametrize(
    "mounts, fsver, expected",
    [
        ("/dev/sdb1 /media/u/SD vfat rw 0 0\n", "FAT32\n", "fat32"),
        ("/dev/sdb1 /media/u/SD vfat rw 0 0\n", "FAT16\n", "fat16"),
        ("/dev/sdb1 /media/u/SD exfat rw 0 0\n", None, "exfat"),
        ("/dev/sdb1 /media/u/SD ext4 rw 0 0\n", None, "other"),
        ("", None, "unknown"),
        ("/dev/sdb1 /media/u/SD msdos rw 0 0\n", "", None),
    ],
)
def test_n3ds_fat_detail_linux_real(monkeypatch, mounts, fsver, expected):
    from core import n3ds

    _fake_mounts(monkeypatch, n3ds, mounts)
    monkeypatch.setattr(n3ds.sys, "platform", "linux")
    monkeypatch.setattr(n3ds.shutil, "which", lambda n: "/usr/bin/lsblk")
    seen = []

    def fake_lsblk(cmd, **kw):
        seen.append((cmd, kw.get("timeout")))
        return fsver

    monkeypatch.setattr(n3ds.subprocess, "check_output", fake_lsblk)
    assert n3ds._fat_detail("/media/u/SD") == expected
    if fsver is not None:
        assert seen == [(["lsblk", "-dno", "FSVER", "/dev/sdb1"], n3ds._INFO_TIMEOUT)]
    else:
        assert seen == []


def test_n3ds_fat_detail_macos_real(monkeypatch):
    from core import n3ds

    monkeypatch.setattr(n3ds.sys, "platform", "darwin")
    for name, expected in (("MS-DOS FAT32", "fat32"), ("MS-DOS FAT16", "fat16"), ("ExFAT", None)):
        monkeypatch.setattr(
            n3ds.subprocess, "check_output",
            lambda cmd, n=name, **kw: plistlib.dumps({"FilesystemName": n}),
        )
        assert n3ds._fat_detail("/Volumes/SD") == expected

    def boom(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 30)

    monkeypatch.setattr(n3ds.subprocess, "check_output", boom)
    assert n3ds._fat_detail("/Volumes/SD") is None


def test_eject_syncs_and_uses_the_system(monkeypatch):
    calls = []
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda m: {"mount_path": m})
    monkeypatch.setattr(disks.sys, "platform", "darwin")
    monkeypatch.setattr("core.sdio.sync_volume", lambda m: calls.append(("sync", m)) or True)

    def run(cmd, **kw):
        calls.append(("run", cmd))
        assert kw["timeout"]
        return type("R", (), {"returncode": 0})()

    monkeypatch.setattr(disks.subprocess, "run", run)
    ok, msg = disks.eject_drive("/Volumes/SD")
    assert ok and "retirar" in msg
    assert calls == [("sync", "/Volumes/SD"), ("run", ["/usr/sbin/diskutil", "eject", "/Volumes/SD"])]


def test_eject_reports_a_busy_or_missing_card(monkeypatch):
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda m: None)
    assert not disks.eject_drive("/Volumes/SD")[0]
    monkeypatch.setattr(disks, "resolve_safe_drive", lambda m: {"mount_path": m})
    monkeypatch.setattr(disks.sys, "platform", "darwin")
    monkeypatch.setattr("core.sdio.sync_volume", lambda m: True)
    monkeypatch.setattr(
        disks.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 1})()
    )
    ok, msg = disks.eject_drive("/Volumes/SD")
    assert not ok and "tente de novo" in msg


# --- get_partition_scheme -----------------------------------------------------


def test_get_partition_scheme_macos(monkeypatch):
    import plistlib

    seen = []

    def fake(cmd, **kw):
        seen.append((cmd, kw.get("timeout")))
        if cmd[-1] == "/Volumes/SD":
            return plistlib.dumps({"DeviceIdentifier": "disk4s1", "ParentWholeDisk": "disk4"})
        return plistlib.dumps({"Content": "FDisk_partition_scheme"})

    monkeypatch.setattr(disks.sys, "platform", "darwin")
    monkeypatch.setattr(disks.subprocess, "check_output", fake)
    assert disks.get_partition_scheme("/Volumes/SD") == "mbr"
    assert seen[1][0] == ["diskutil", "info", "-plist", "/dev/disk4"]
    assert all(t for _c, t in seen)

    def gpt(cmd, **kw):
        if cmd[-1] == "/Volumes/SD":
            return plistlib.dumps({"DeviceIdentifier": "disk5s2"})
        return plistlib.dumps({"Content": "GUID_partition_scheme"})

    monkeypatch.setattr(disks.subprocess, "check_output", gpt)
    assert disks.get_partition_scheme("/Volumes/SD") == "gpt"


def test_get_partition_scheme_linux(monkeypatch):
    seen = []

    def fake(cmd, **kw):
        seen.append(cmd)
        assert isinstance(cmd, list) and kw.get("timeout")
        if cmd[0] == "findmnt":
            return "/dev/sdb1\n"
        if "PKNAME" in cmd:
            return "sdb\n"
        return {"/dev/sdb1": "\n", "/dev/sdb": "dos\n"}[cmd[-1]]

    monkeypatch.setattr(disks.sys, "platform", "linux")
    monkeypatch.setattr(disks.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(disks.subprocess, "check_output", fake)
    assert disks.get_partition_scheme("/media/u/SD") == "mbr"
    assert any(c[:3] == ["lsblk", "-n", "-o"] for c in seen)

    monkeypatch.setattr(
        disks.subprocess,
        "check_output",
        lambda cmd, **kw: "/dev/sdc1\n" if cmd[0] == "findmnt" else "gpt\n",
    )
    assert disks.get_partition_scheme("/media/u/SD") == "gpt"


def test_get_partition_scheme_windows(monkeypatch):
    monkeypatch.setattr(disks.sys, "platform", "win32")
    monkeypatch.setattr(disks.shutil, "which", lambda n: "powershell.exe" if n == "powershell" else None)
    monkeypatch.setattr(disks.subprocess, "check_output", lambda cmd, **kw: "GPT\r\n")
    assert disks.get_partition_scheme("E:\\") == "gpt"
    monkeypatch.setattr(disks.subprocess, "check_output", lambda cmd, **kw: "MBR\r\n")
    assert disks.get_partition_scheme("F:") == "mbr"


def test_get_partition_scheme_never_raises(monkeypatch):
    def boom(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 30)

    monkeypatch.setattr(disks.subprocess, "check_output", boom)
    monkeypatch.setattr(disks.shutil, "which", lambda n: f"/usr/bin/{n}")
    for platform in ("darwin", "linux", "win32"):
        monkeypatch.setattr(disks.sys, "platform", platform)
        assert disks.get_partition_scheme("/x/SD") is None
    for bad in (None, "", "  ", 5, "a\x00b", b"/x"):
        assert disks.get_partition_scheme(bad) is None
    monkeypatch.setattr(disks.sys, "platform", "darwin")
    monkeypatch.setattr(disks.subprocess, "check_output", lambda cmd, **kw: b"nao e plist")
    assert disks.get_partition_scheme("/Volumes/SD") is None
