import json
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

from core.logging_util import safe_print

# Capacidade acima disso quase certamente não é cartão SD / pendrive típico de DSi.
MAX_SAFE_VOLUME_GB = 256


def _drive_entry(
    name,
    mount_path,
    device_id="",
    fs_type="Desconhecido",
    total_bytes=0,
    free_bytes=0,
    bus_protocol="",
    is_removable=True,
    volume_id="",
):
    return {
        "name": name,
        "mount_path": mount_path,
        "device_id": device_id,
        "fs_type": fs_type or "Desconhecido",
        "total_size_gb": round(total_bytes / (1024**3), 2) if total_bytes else 0,
        "free_size_gb": round(free_bytes / (1024**3), 2) if free_bytes else 0,
        "bus_protocol": bus_protocol or "",
        "is_removable": bool(is_removable),
        # Número de série/UUID do sistema de arquivos: distingue dois cartões que
        # passam pelo mesmo leitor, letra ou ponto de montagem.
        "volume_id": str(volume_id or ""),
    }


def _statvfs_sizes(mount_path):
    st = os.statvfs(mount_path)
    total = st.f_blocks * st.f_frsize
    free = st.f_bavail * st.f_frsize
    return total, free


def _within_size_limit(total_bytes):
    if not total_bytes:
        return True
    return (total_bytes / (1024**3)) <= MAX_SAFE_VOLUME_GB


def _normalize_mount(path):
    """Normaliza mount para comparação (realpath; abspath se realpath falhar)."""
    if not path:
        return ""
    try:
        path = os.path.realpath(path)
    except OSError:
        path = os.path.abspath(path)
    if sys.platform == "win32":
        return path.rstrip("\\/") + "\\"
    return path.rstrip("/")


def is_safe_mount_path(mount_path):
    """True se o caminho ainda aparece na lista segura de unidades externas."""
    return resolve_safe_drive(mount_path) is not None


def resolve_safe_drive(mount_path):
    """
    Retorna a entrada de drive segura correspondente a mount_path, ou None.
    Exige is_removable=True e caminho normalizado igual.
    """
    if not mount_path or not isinstance(mount_path, str):
        return None
    if "\x00" in mount_path:
        return None
    if not os.path.exists(mount_path):
        return None
    target = _normalize_mount(mount_path)
    if not target:
        return None
    for d in get_mounted_drives():
        if _normalize_mount(d.get("mount_path", "")) == target and d.get("is_removable"):
            return d
    return None


# Timeouts: listagem/info curtos; formatação/desmontagem mais longos.
_SUBPROC_INFO_TIMEOUT = 30
_SUBPROC_FORMAT_TIMEOUT = 300

# dsi.cfw.guide / Unlaunch: FAT32 com cluster 32 KiB (evita "Clusters too large").
TARGET_CLUSTER_BYTES = 32768
# Setores de 512 bytes × 64 = 32768.
_FAT_SECTORS_PER_CLUSTER_32K = 64
_SECTOR_BYTES = 512
_CLUSTER_64K = 65536

# Perfis de cluster por capacidade. "default": 32 KB em qualquer cartão (DSi /
# DSPico, compatível com Unlaunch). "n3ds" (cartão do console 3DS): 32 KB até
# ~64 GB e 64 KB em cartões de 128 GB ou mais, como pede o 3ds.hacks.guide.
# 128 GB nominal ≈ 119 GiB e 64 GB ≈ 59,6 GiB, logo 100 GiB separa com folga as
# duas faixas, qualquer que seja a capacidade real de fábrica.
_N3DS_LARGE_CARD_THRESHOLD_BYTES = 100 * 1024**3
_VALID_PROFILES = ("default", "n3ds")


def normalize_profile(profile) -> str:
    """Coage o perfil vindo da UI para um valor conhecido (padrão ``default``)."""
    if isinstance(profile, str) and profile.strip().lower() in _VALID_PROFILES:
        return profile.strip().lower()
    return "default"


def cluster_bytes_for(profile: str, size_bytes: int = 0) -> int:
    """Tamanho de cluster (bytes) conforme perfil e capacidade do cartão."""
    if (
        profile == "n3ds"
        and size_bytes
        and size_bytes >= _N3DS_LARGE_CARD_THRESHOLD_BYTES
    ):
        return _CLUSTER_64K
    return TARGET_CLUSTER_BYTES


def cluster_is_suitable(cluster_bytes: int, size_bytes: int, is_3ds_card: bool) -> bool:
    """32 KB serve em qualquer cartão; 64 KB, só no do 3DS com 128 GB ou mais."""
    return cluster_bytes == TARGET_CLUSTER_BYTES or (
        is_3ds_card and cluster_bytes == cluster_bytes_for("n3ds", size_bytes)
    )


def _sectors_per_cluster(cluster_bytes: int) -> int:
    """Setores de 512 bytes por cluster (newfs_msdos/-c e mkfs.vfat/-s)."""
    try:
        spc = int(cluster_bytes) // _SECTOR_BYTES
    except (TypeError, ValueError):
        return _FAT_SECTORS_PER_CLUSTER_32K
    return max(1, spc)


def _resolve_linux_source(mount_path):
    if not shutil.which("findmnt"):
        return None
    try:
        return subprocess.check_output(
            ["findmnt", "-n", "-o", "SOURCE", mount_path],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=_SUBPROC_INFO_TIMEOUT,
        ).strip() or None
    except Exception:
        return None


def _linux_still_mounted(device_or_mount):
    """True se findmnt ainda encontra o device/mount."""
    if not shutil.which("findmnt"):
        return os.path.ismount(device_or_mount) if os.path.isdir(device_or_mount) else False
    try:
        out = subprocess.check_output(
            ["findmnt", "-n", device_or_mount],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=_SUBPROC_INFO_TIMEOUT,
        ).strip()
        return bool(out)
    except Exception:
        return False


# --- macOS -----------------------------------------------------------------


_MAC_SAFE_BUS = {
    "USB",
    "Secure Digital",
    "SD",
    "Secure Digital Card",
}


def _macos_volume_allowed(data):
    bus = (data.get("BusProtocol") or "").strip()
    # Imagens de disco montadas (.dmg, como o próprio instalador do app) dizem-se
    # removíveis e ejetáveis, mas nunca são o cartão no leitor.
    if bus.lower() == "disk image" or (data.get("VirtualOrPhysical") or "").lower() == "virtual":
        return False
    removable = bool(data.get("Removable") or data.get("RemovableMedia"))
    bus_ok = bus in _MAC_SAFE_BUS or bus.upper() == "USB"
    internal = bool(data.get("Internal"))
    ejectable = bool(data.get("Ejectable"))
    total = data.get("TotalSize", 0) or 0
    if not _within_size_limit(total):
        return False
    # Preferir removível / USB / SD; aceitar ejectable não-interno (leitores SD)
    if removable or bus_ok:
        return True
    if ejectable and not internal and bus_ok:
        return True
    return False


def _get_mounted_drives_macos():
    drives = []
    try:
        volumes = os.listdir("/Volumes")
    except Exception as e:
        safe_print(f"Erro ao listar drives: {e}")
        return drives

    for vol in volumes:
        if vol == "Macintosh HD" or vol.startswith("."):
            continue

        mount_path = os.path.join("/Volumes", vol)
        if not os.path.ismount(mount_path):
            continue

        try:
            out = subprocess.check_output(
                ["diskutil", "info", "-plist", mount_path],
                stderr=subprocess.DEVNULL,
                timeout=_SUBPROC_INFO_TIMEOUT,
            )
            data = plistlib.loads(out)
            if not _macos_volume_allowed(data):
                continue
            drives.append(
                _drive_entry(
                    name=vol,
                    mount_path=mount_path,
                    device_id=data.get("DeviceIdentifier", ""),
                    fs_type=data.get("FilesystemType", "Desconhecido"),
                    total_bytes=data.get("TotalSize", 0) or 0,
                    free_bytes=data.get("FreeSpace", 0) or 0,
                    bus_protocol=data.get("BusProtocol", ""),
                    is_removable=True,
                    volume_id=data.get("VolumeUUID", ""),
                )
            )
        except Exception:
            # Sem diskutil info confiável: não assumir removível
            pass

    return drives


# --- Windows ---------------------------------------------------------------


def _windows_bus_type(root):
    """
    Consulta BusType via IOCTL_STORAGE_QUERY_PROPERTY.
    Retorna inteiro BusType ou None.
    BusType: 7=USB, 8=RAID, 11=SATA, 12=SD, 13=MMC, 17=NVMe, ...
    """
    try:
        import ctypes
        from ctypes import wintypes

        GENERIC_READ = 0x80000000
        FILE_SHARE_READ = 0x00000001
        FILE_SHARE_WRITE = 0x00000002
        OPEN_EXISTING = 3
        IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400

        # c_uint32 = DWORD do Windows; fixa o layout (fora do Windows o
        # wintypes.DWORD tem 8 bytes e os testes leriam outro offset).
        class STORAGE_PROPERTY_QUERY(ctypes.Structure):
            _fields_ = [
                ("PropertyId", ctypes.c_uint32),
                ("QueryType", ctypes.c_uint32),
                ("AdditionalParameters", ctypes.c_byte * 1),
            ]

        class STORAGE_DEVICE_DESCRIPTOR(ctypes.Structure):
            _fields_ = [
                ("Version", ctypes.c_uint32),
                ("Size", ctypes.c_uint32),
                ("DeviceType", ctypes.c_byte),
                ("DeviceTypeModifier", ctypes.c_byte),
                ("RemovableMedia", ctypes.c_byte),
                ("CommandQueueing", ctypes.c_byte),
                ("VendorIdOffset", ctypes.c_uint32),
                ("ProductIdOffset", ctypes.c_uint32),
                ("ProductRevisionOffset", ctypes.c_uint32),
                ("SerialNumberOffset", ctypes.c_uint32),
                # STORAGE_BUS_TYPE é um enum de 4 bytes, não um byte.
                ("BusType", ctypes.c_uint32),
                ("RawPropertiesLength", ctypes.c_uint32),
            ]

        letter = root.rstrip("\\/")
        if len(letter) < 2 or letter[1] != ":":
            return None
        path = f"\\\\.\\{letter[0]}:"

        kernel32 = ctypes.windll.kernel32
        CreateFileW = kernel32.CreateFileW
        CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        CreateFileW.restype = wintypes.HANDLE
        # Sem argtypes/restype o ctypes converte o HANDLE de 64 bits para int de
        # 32 bits e o IOCTL/CloseHandle recebem outro handle.
        DeviceIoControl = kernel32.DeviceIoControl
        DeviceIoControl.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPVOID,
        ]
        DeviceIoControl.restype = wintypes.BOOL
        CloseHandle = kernel32.CloseHandle
        CloseHandle.argtypes = [wintypes.HANDLE]
        CloseHandle.restype = wintypes.BOOL

        handle = CreateFileW(
            path,
            GENERIC_READ,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            0,
            None,
        )
        INVALID = wintypes.HANDLE(-1).value
        if handle == INVALID or handle is None:
            return None

        try:
            query = STORAGE_PROPERTY_QUERY()
            query.PropertyId = 0  # StorageDeviceProperty
            query.QueryType = 0  # PropertyStandardQuery
            buf_size = 1024
            buf = ctypes.create_string_buffer(buf_size)
            returned = wintypes.DWORD(0)
            ok = DeviceIoControl(
                handle,
                IOCTL_STORAGE_QUERY_PROPERTY,
                ctypes.byref(query),
                ctypes.sizeof(query),
                buf,
                buf_size,
                ctypes.byref(returned),
                None,
            )
            if not ok:
                return None
            # Resposta curta: o BusType não veio, e o resto do buffer é lixo.
            if returned.value < STORAGE_DEVICE_DESCRIPTOR.RawPropertiesLength.offset:
                return None
            desc = STORAGE_DEVICE_DESCRIPTOR.from_buffer_copy(buf.raw)
            return int(desc.BusType)
        finally:
            CloseHandle(handle)
    except Exception:
        return None


_WIN_SAFE_BUS = {7, 12, 13}  # USB, SD, MMC


def _windows_volume_info(root):
    """``(rótulo, sistema de arquivos, número de série)`` do volume em ``root``.

    Consulta nova a cada chamada (GetVolumeInformationW). Devolve None se a API
    falhar, por exemplo leitor sem cartão. O número de série muda a cada
    formatação, então dois cartões na mesma letra têm séries diferentes.
    """
    import ctypes
    from ctypes import wintypes

    fn = ctypes.windll.kernel32.GetVolumeInformationW
    fn.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    fn.restype = wintypes.BOOL
    vol_name_buf = ctypes.create_unicode_buffer(261)
    fs_name_buf = ctypes.create_unicode_buffer(261)
    serial = wintypes.DWORD(0)
    # nVolumeNameSize / nFileSystemNameSize são em TCHARs.
    ok = fn(
        root,
        vol_name_buf,
        len(vol_name_buf),
        ctypes.byref(serial),
        None,
        None,
        fs_name_buf,
        len(fs_name_buf),
    )
    if not ok:
        return None
    value = int(serial.value) & 0xFFFFFFFF
    return (
        vol_name_buf.value,
        fs_name_buf.value,
        f"{value >> 16:04X}-{value & 0xFFFF:04X}",
    )


def _get_mounted_drives_windows():
    drives = []
    try:
        import ctypes
        from ctypes import wintypes

        GetDriveTypeW = ctypes.windll.kernel32.GetDriveTypeW
        GetDiskFreeSpaceExW = ctypes.windll.kernel32.GetDiskFreeSpaceExW
        GetLogicalDriveStringsW = ctypes.windll.kernel32.GetLogicalDriveStringsW

        GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
        GetDriveTypeW.restype = wintypes.UINT
        GetLogicalDriveStringsW.argtypes = [wintypes.DWORD, wintypes.LPWSTR]
        GetLogicalDriveStringsW.restype = wintypes.DWORD
        GetDiskFreeSpaceExW.argtypes = [
            wintypes.LPCWSTR,
            ctypes.POINTER(ctypes.c_ulonglong),
            ctypes.POINTER(ctypes.c_ulonglong),
            ctypes.POINTER(ctypes.c_ulonglong),
        ]
        GetDiskFreeSpaceExW.restype = wintypes.BOOL

        # nBufferLength é em TCHARs (caracteres), NÃO em bytes — sizeof()
        # aqui provocaria escrita past-the-end do buffer.
        buf = ctypes.create_unicode_buffer(512)
        n_chars = len(buf)
        length = GetLogicalDriveStringsW(n_chars, buf)
        # Retorno maior que o buffer = buffer pequeno demais, e nada foi copiado.
        if not length or length > n_chars:
            return drives

        raw = buf[:length].split("\x00")
        for root in raw:
            if not root:
                continue
            # DRIVE_REMOVABLE = 2, DRIVE_FIXED = 3
            dtype = GetDriveTypeW(root)
            if dtype not in (2, 3):
                continue
            if root.upper().startswith("C:"):
                continue

            free_bytes = ctypes.c_ulonglong(0)
            total_bytes = ctypes.c_ulonglong(0)
            # Falha = leitor sem cartão ou volume ilegível: não é um cartão a listar.
            if not GetDiskFreeSpaceExW(
                root,
                None,
                ctypes.byref(total_bytes),
                ctypes.byref(free_bytes),
            ):
                continue

            if not _within_size_limit(total_bytes.value):
                continue

            is_removable = dtype == 2
            bus_type = _windows_bus_type(root)
            bus_label = "USB/SD"
            if dtype == 3:
                # FIXED: só se bus for USB/SD/MMC
                if bus_type not in _WIN_SAFE_BUS:
                    continue
                is_removable = True
                if bus_type == 7:
                    bus_label = "USB"
                elif bus_type in (12, 13):
                    bus_label = "SD/MMC"
            elif bus_type in _WIN_SAFE_BUS:
                if bus_type == 7:
                    bus_label = "USB"
                elif bus_type in (12, 13):
                    bus_label = "SD/MMC"

            vol_label, fs_name, serial = _windows_volume_info(root) or ("", "", "")
            label = vol_label or root.rstrip("\\")
            drives.append(
                _drive_entry(
                    name=label,
                    mount_path=root if root.endswith("\\") else root + "\\",
                    device_id=root.rstrip("\\"),
                    fs_type=fs_name or "Desconhecido",
                    total_bytes=total_bytes.value,
                    free_bytes=free_bytes.value,
                    bus_protocol=bus_label,
                    is_removable=is_removable,
                    volume_id=serial,
                )
            )
    except Exception as e:
        safe_print(f"Erro ao listar drives (Windows): {e}")

    return drives


# --- Linux -----------------------------------------------------------------


def _linux_mount_candidates():
    paths = []
    user = os.environ.get("USER") or os.environ.get("USERNAME") or ""
    for base in (f"/media/{user}", f"/run/media/{user}", "/media", "/mnt"):
        if os.path.isdir(base):
            paths.append(base)
    return paths


def _linux_fs_type(mount_path):
    if shutil.which("findmnt"):
        try:
            out = subprocess.check_output(
                ["findmnt", "-n", "-o", "FSTYPE", mount_path],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=_SUBPROC_INFO_TIMEOUT,
            ).strip()
            if out:
                return out
        except Exception:
            pass
    return "vfat"


def _linux_is_removable_mount(mount_path):
    """Usa lsblk/findmnt para confirmar RM=1 no dispositivo."""
    if not shutil.which("lsblk"):
        return None  # desconhecido
    try:
        source = None
        if shutil.which("findmnt"):
            source = subprocess.check_output(
                ["findmnt", "-n", "-o", "SOURCE", mount_path],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=_SUBPROC_INFO_TIMEOUT,
            ).strip()
        if not source:
            return None
        # Resolver para o disco pai e checar RM
        out = subprocess.check_output(
            ["lsblk", "-n", "-o", "RM", "-p", source],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=_SUBPROC_INFO_TIMEOUT,
        ).strip()
        # Pode retornar várias linhas (part + disk); qualquer 1 basta
        for line in out.splitlines():
            if line.strip() in ("1", "true", "True"):
                return True
        return False
    except Exception:
        return None


_LINUX_BY_UUID = "/dev/disk/by-uuid"


def _linux_fs_uuid(device):
    """UUID do sistema de arquivos em ``device`` (``/dev/...``), ou "".

    ``lsblk`` com lista de args e timeout; sem ele, os links de
    ``/dev/disk/by-uuid`` mantidos pelo udev.
    """
    if not device or not isinstance(device, str) or not device.startswith("/dev/"):
        return ""
    if shutil.which("lsblk"):
        try:
            out = subprocess.check_output(
                ["lsblk", "-dno", "UUID", device],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=_SUBPROC_INFO_TIMEOUT,
            ).strip()
            if out:
                return out.splitlines()[0].strip()
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    try:
        target = os.path.realpath(device)
        names = os.listdir(_LINUX_BY_UUID)
    except OSError:
        return ""
    for name in sorted(names):
        try:
            if os.path.realpath(os.path.join(_LINUX_BY_UUID, name)) == target:
                return name
        except OSError:
            continue
    return ""


def _collect_lsblk_removable(block, drives, seen):
    children = block.get("children") or []
    for child in children:
        _collect_lsblk_removable(child, drives, seen)

    mount = block.get("mountpoint")
    if not mount or mount in seen:
        return
    if block.get("type") not in ("part", "disk"):
        return
    rm = block.get("rm")
    if str(rm) not in ("1", "true", "True"):
        return

    try:
        total, free = _statvfs_sizes(mount)
    except Exception:
        total, free = 0, 0
    if not _within_size_limit(total):
        return

    seen.add(mount)
    name = block.get("name", "") or ""
    # Normalizar para caminho de dispositivo absoluto (ex.: /dev/sdb1)
    if name and not name.startswith("/"):
        device_id = f"/dev/{name}"
    else:
        device_id = name
    drives.append(
        _drive_entry(
            name=os.path.basename(mount) or block.get("name", "SD"),
            mount_path=mount,
            device_id=device_id,
            fs_type=block.get("fstype") or "vfat",
            total_bytes=total,
            free_bytes=free,
            bus_protocol="USB/SD",
            is_removable=True,
            volume_id=block.get("uuid") or "",
        )
    )


def _get_mounted_drives_linux():
    drives = []
    seen = set()

    # Preferir lsblk (flag RM confiável)
    if shutil.which("lsblk"):
        try:
            out = subprocess.check_output(
                ["lsblk", "-J", "-o", "NAME,SIZE,FSTYPE,MOUNTPOINT,RM,TYPE,UUID"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=_SUBPROC_INFO_TIMEOUT,
            )
            data = json.loads(out)
            for block in data.get("blockdevices", []):
                _collect_lsblk_removable(block, drives, seen)
            if drives:
                return drives
        except Exception as e:
            safe_print(f"Erro ao listar drives (lsblk): {e}")

    # Fallback: pastas de mídia, mas só se RM confirmado (ou desconhecido e <256GB)
    for base in _linux_mount_candidates():
        try:
            entries = os.listdir(base)
        except Exception:
            continue

        for name in entries:
            if name.startswith("."):
                continue
            mount_path = os.path.join(base, name)

            candidates = []
            if os.path.ismount(mount_path):
                candidates.append((name, mount_path))
            elif os.path.isdir(mount_path):
                try:
                    for child in os.listdir(mount_path):
                        child_path = os.path.join(mount_path, child)
                        if os.path.ismount(child_path):
                            candidates.append((child, child_path))
                except Exception:
                    pass

            for label, path in candidates:
                if path in seen:
                    continue
                rm = _linux_is_removable_mount(path)
                if rm is False:
                    continue
                try:
                    total, free = _statvfs_sizes(path)
                except Exception:
                    continue
                if not _within_size_limit(total):
                    continue
                # Se RM desconhecido, listar sob /media|/run/media mas NÃO marcar removível
                # (format_sd / is_safe_mount_path recusam is_removable=False).
                if rm is None and not (
                    path.startswith("/media/") or path.startswith("/run/media/")
                ):
                    continue
                removable = True if rm is True else False
                seen.add(path)
                source = _resolve_linux_source(path) or ""
                drives.append(
                    _drive_entry(
                        name=label,
                        mount_path=path,
                        device_id=source,
                        fs_type=_linux_fs_type(path),
                        total_bytes=total,
                        free_bytes=free,
                        bus_protocol="USB/SD",
                        is_removable=removable,
                        volume_id=_linux_fs_uuid(source),
                    )
                )

    return drives


# TTL curto: preflight / is_safe_mount_path repetidos (ex. USB MSC) evitam
# N× diskutil/IOCTL na mesma janela. get_disks da UI usa force_refresh=True.
_MOUNTED_DRIVES_CACHE = None  # (monotonic_ts, drives_list) | None
_MOUNTED_DRIVES_TTL_S = 2.0


def invalidate_mounted_drives_cache() -> None:
    """Descarta o cache de volumes (após format/unmount ou refresh explícito)."""
    global _MOUNTED_DRIVES_CACHE
    _MOUNTED_DRIVES_CACHE = None


def get_mounted_drives(*, force_refresh: bool = False):
    """Retorna unidades externas / cartões SD montados (macOS, Windows, Linux)."""
    global _MOUNTED_DRIVES_CACHE
    now = time.monotonic()
    if (
        not force_refresh
        and _MOUNTED_DRIVES_CACHE is not None
        and now - _MOUNTED_DRIVES_CACHE[0] < _MOUNTED_DRIVES_TTL_S
    ):
        return list(_MOUNTED_DRIVES_CACHE[1])

    if sys.platform == "darwin":
        drives = _get_mounted_drives_macos()
    elif sys.platform == "win32":
        drives = _get_mounted_drives_windows()
    else:
        drives = _get_mounted_drives_linux()
    _MOUNTED_DRIVES_CACHE = (now, drives)
    return list(drives)


def eject_drive(mount_path: str) -> tuple[bool, str]:
    """Grava o que falta e desmonta o cartão, para poder retirá-lo sem perder dados."""
    from core.sdio import sync_volume

    drive = resolve_safe_drive(mount_path)
    if not drive:
        return False, "O cartão não está mais conectado."
    sync_volume(mount_path)
    in_use = (
        "O sistema não liberou o cartão. Feche as janelas e os programas que estejam "
        "usando arquivos dele e tente de novo."
    )
    try:
        if sys.platform == "win32":
            ok = _windows_eject(mount_path)
        else:
            if sys.platform == "darwin":
                cmd = [_DISKUTIL_BIN, "eject", mount_path]
            else:
                source = _resolve_linux_source(mount_path)
                if not source:
                    return False, "Não foi possível identificar o cartão."
                cmd = ["udisksctl", "unmount", "--no-user-interaction", "-b", source]
            ok = (
                subprocess.run(cmd, capture_output=True, text=True, timeout=60).returncode
                == 0
            )
    except subprocess.TimeoutExpired:
        return False, "O sistema demorou para liberar o cartão. Tente de novo."
    except OSError:
        return False, "Não foi possível ejetar pelo app. Use a opção de ejetar do sistema."
    finally:
        invalidate_mounted_drives_cache()
    if not ok:
        return False, in_use
    return True, "Cartão ejetado. Já pode retirar."


def _windows_eject(mount_path: str) -> bool:
    """Trava, desmonta e ejeta o volume. Falha se algum programa ainda o usa."""
    import ctypes
    from ctypes import wintypes

    letter = str(mount_path).rstrip("\\/")
    if len(letter) != 2 or letter[1] != ":":
        return False
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.DeviceIoControl.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
        wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    ]
    k32.DeviceIoControl.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    generic_rw, share_rw, open_existing = 0xC0000000, 0x3, 3
    handle = k32.CreateFileW(
        f"\\\\.\\{letter}", generic_rw, share_rw, None, open_existing, 0, None
    )
    if handle is None or handle == wintypes.HANDLE(-1).value:
        return False
    try:
        returned = wintypes.DWORD(0)

        def control(code: int) -> bool:
            return bool(
                k32.DeviceIoControl(
                    handle, code, None, 0, None, 0, ctypes.byref(returned), None
                )
            )

        fsctl_lock, fsctl_dismount, ioctl_eject = 0x00090018, 0x00090020, 0x002D4808
        if not control(fsctl_lock) or not control(fsctl_dismount):
            return False
        # Alguns leitores não aceitam «eject»; desmontado, o cartão já pode sair.
        control(ioctl_eject)
        return True
    finally:
        k32.CloseHandle(handle)


def volume_identity(mount_path):
    """Identidade do cartão em ``mount_path``, sempre consultada de novo.

    Devolve ``(device_id, volume_id, total_size_gb)`` ou None se não houver um
    volume seguro ali. Guarde antes de uma espera longa (download, senha) e
    compare com ``is_same_volume`` logo antes de gravar.
    """
    invalidate_mounted_drives_cache()
    drive = resolve_safe_drive(mount_path)
    if drive is None:
        return None
    return (
        drive.get("device_id") or "",
        drive.get("volume_id") or "",
        drive.get("total_size_gb") or 0,
    )


def is_same_volume(mount_path, expected) -> bool:
    """True se o cartão em ``mount_path`` ainda é o de ``expected``."""
    return volume_identity(mount_path) == expected


# --- Formatação ------------------------------------------------------------

_VOLUME_NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,11}$")
_WIN_LETTER_RE = re.compile(r"^[D-Z]$")
_MACOS_DISK_ID_RE = re.compile(r"^(disk\d+)(?:s\d+)?$")
_MACOS_SLICE_RE = re.compile(r"^disk\d+s\d+$")
_NEWFS_MSDOS_BINS = ("/sbin/newfs_msdos", "/usr/sbin/newfs_msdos")
_DISKUTIL_BIN = "/usr/sbin/diskutil"


def _macos_whole_disk_id(identifier):
    """Extrai o disco inteiro (diskN) de diskN ou diskNsM. Evita split('s')."""
    if not identifier or not isinstance(identifier, str):
        return ""
    m = _MACOS_DISK_ID_RE.fullmatch(identifier.strip())
    return m.group(1) if m else ""


def get_cluster_size_bytes(mount_path: str):
    """
    Tenta ler o tamanho do cluster (allocation unit) do volume montado.
    Retorna int (bytes) ou None se indisponível.
    """
    if not mount_path or not os.path.isdir(mount_path):
        return None
    try:
        if sys.platform == "darwin":
            out = subprocess.check_output(
                ["diskutil", "info", "-plist", mount_path],
                stderr=subprocess.DEVNULL,
                timeout=_SUBPROC_INFO_TIMEOUT,
            )
            data = plistlib.loads(out)
            # Preferir AllocationBlockSize; fallback VolumeAllocationBlockSize.
            for key in ("AllocationBlockSize", "VolumeAllocationBlockSize"):
                val = data.get(key)
                if isinstance(val, int) and val > 0:
                    return val
            return None

        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            root = mount_path
            if len(root) >= 2 and root[1] == ":":
                root = root[:2] + "\\"
            spc = wintypes.DWORD()
            bps = wintypes.DWORD()
            free_c = wintypes.DWORD()
            total_c = wintypes.DWORD()
            ok = ctypes.windll.kernel32.GetDiskFreeSpaceW(
                ctypes.c_wchar_p(root),
                ctypes.byref(spc),
                ctypes.byref(bps),
                ctypes.byref(free_c),
                ctypes.byref(total_c),
            )
            if not ok:
                return None
            if spc.value and bps.value:
                return int(spc.value) * int(bps.value)
            return None

        # Linux: statvfs f_frsize is often the cluster/fragment size on vfat.
        st = os.statvfs(mount_path)
        fr = int(getattr(st, "f_frsize", 0) or 0)
        return fr if fr > 0 else None
    except Exception:
        return None


def _macos_newfs_bin():
    found = shutil.which("newfs_msdos") or "/sbin/newfs_msdos"
    if found in _NEWFS_MSDOS_BINS:
        return found
    return "/sbin/newfs_msdos"


def _macos_newfs_argv(newfs_bin, volume_name, dev, cluster_bytes=TARGET_CLUSTER_BYTES):
    return [
        newfs_bin,
        "-F",
        "32",
        "-b",
        str(int(cluster_bytes)),
        "-v",
        volume_name,
        dev,
    ]


def _macos_newfs_needs_privilege(returncode, stderr, stdout):
    """True se newfs falhou por permissão ou volume ainda montado (não por geometria)."""
    if returncode == 0:
        return False
    text = f"{stderr or ''} {stdout or ''}".lower()
    hints = (
        "permission denied",
        "operation not permitted",
        "not permitted",
        "resource busy",
        "device busy",
    )
    return any(h in text for h in hints)


def _macos_admin_cancelled(text):
    t = (text or "").lower()
    return (
        "user canceled" in t
        or "user cancelled" in t
        or "cancelou" in t
        or "(-128)" in t
    )


def _macos_admin_newfs_shell(
    newfs_bin, volume_name, parent_disk, part_id, cluster_bytes=TARGET_CLUSTER_BYTES
):
    """
    Shell elevado via osascript: desmontar + newfs em /dev/disk… (-c = setores/cluster).
    Em macOS recentes isto pode falhar com EPERM (TCC); o caminho normal é Terminal+sudo.
    Só chamar com ids/nome já validados (allowlist).
    """
    spc = _sectors_per_cluster(cluster_bytes)
    return (
        f"{_DISKUTIL_BIN} unmountDisk force /dev/{parent_disk} && "
        f"{newfs_bin} -F 32 -S 512 -c {spc} -v {volume_name} /dev/{part_id}"
    )


def _macos_run_admin_shell(shell_cmd, cluster_bytes=TARGET_CLUSTER_BYTES):
    """Executa um comando allowlisted com o diálogo de administrador do macOS."""
    timeout_s = int(_SUBPROC_FORMAT_TIMEOUT)
    kb = int(cluster_bytes) // 1024
    script = (
        f"with timeout of {timeout_s} seconds\n"
        f"do shell script {json.dumps(shell_cmd)} "
        f'with prompt "Route 1 Studio precisa de administrador para definir cluster {kb} KB." '
        f"with administrator privileges\n"
        "end timeout"
    )
    osa = shutil.which("osascript") or "/usr/bin/osascript"
    return subprocess.run(
        [osa, "-e", script],
        capture_output=True,
        text=True,
        timeout=timeout_s + 90,
    )


_SUDO_BIN = "/usr/bin/sudo"
# Depois que o script do Terminal começa a gravar, o app espera mais este tanto
# pelo resultado antes de dizer que o estado do cartão é incerto.
_TERMINAL_CLAIM_GRACE_S = 120
_TERMINAL_TOKEN_NAME = "token"
_TERMINAL_CLAIM_NAME = "claimed"

# Corpo do .command. Só usa variáveis definidas no cabeçalho (todas com
# shlex.quote). Ordem: sudo -v, token, identidade do disco, desmontar, identidade
# de novo, tomar o token com mv (rename atômico) e só então newfs. Se o app desistiu, o token
# sumiu e o mv falha: nada é gravado.
_TERMINAL_SCRIPT_BODY = r"""
r1_log() { echo "$1" | tee -a "$LOG"; }
r1_value() {
  awk -v k="<key>$1</key>" 'f { sub(/^[ \t]*<[^>]*>/, ""); sub(/<\/[^>]*>[ \t]*$/, ""); print; exit } index($0, k) { f = 1 }'
}
r1_same_disk() {
  disk_info="$("$DISKUTIL" info -plist "$DISK" 2>/dev/null)" || return 1
  [ "$(printf '%s\n' "$disk_info" | r1_value TotalSize)" = "$EXP_DISK_SIZE" ] || return 1
  part_info="$("$DISKUTIL" info -plist "$PART" 2>/dev/null)" || return 1
  [ "$(printf '%s\n' "$part_info" | r1_value TotalSize)" = "$EXP_PART_SIZE" ] || return 1
  if [ -n "$EXP_UUID" ]; then
    [ "$(printf '%s\n' "$part_info" | r1_value VolumeUUID)" = "$EXP_UUID" ] || return 1
  fi
  return 0
}
r1_cancelled() {
  echo "O Route 1 Studio cancelou esta formatação. Nada foi gravado no cartão."
  echo "Pode fechar esta janela do Terminal."
  exit 3
}
r1_fail() {
  r1_log "FAIL: $1"
  touch "$FAIL" 2>/dev/null
  echo "Pode fechar esta janela do Terminal."
  exit 1
}

OTHER="o cartão no leitor não é o que o app preparou. Nada foi gravado."
echo "Route 1 Studio: definindo cluster de $KB KB. Digite a senha do sudo." | tee "$LOG"
"$SUDO" -v || r1_fail "a senha do sudo não foi confirmada. Nada foi gravado."
[ -f "$TOKEN" ] || r1_cancelled
r1_same_disk || r1_fail "$OTHER"
"$DISKUTIL" unmountDisk force "$DISK" 2>&1 | tee -a "$LOG"
r1_same_disk || r1_fail "$OTHER"
mv "$TOKEN" "$CLAIM" 2>/dev/null || r1_cancelled
"$SUDO" "$NEWFS" -F 32 -S 512 -c "$SPC" -v "$NAME" "$PART" 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
if [ "$rc" -eq 0 ]; then touch "$OK"; r1_log OK; else touch "$FAIL"; r1_log "FAIL:$rc"; fi
echo "Pode fechar esta janela do Terminal."
exit $rc
"""


def _macos_disk_fingerprint(parent_disk, part_id):
    """Tamanho do disco, tamanho da partição e VolumeUUID, lidos agora.

    Devolve dict ou None. O script do Terminal confere os mesmos valores antes
    do newfs: outro cartão que recebeu o mesmo diskN não passa.
    """
    try:
        whole = plistlib.loads(
            subprocess.check_output(
                ["diskutil", "info", "-plist", f"/dev/{parent_disk}"],
                stderr=subprocess.DEVNULL,
                timeout=_SUBPROC_INFO_TIMEOUT,
            )
        )
        part = plistlib.loads(
            subprocess.check_output(
                ["diskutil", "info", "-plist", f"/dev/{part_id}"],
                stderr=subprocess.DEVNULL,
                timeout=_SUBPROC_INFO_TIMEOUT,
            )
        )
        disk_size = int(whole.get("TotalSize") or 0)
        part_size = int(part.get("TotalSize") or 0)
        volume_uuid = str(part.get("VolumeUUID") or "")
    except (
        OSError,
        subprocess.SubprocessError,
        plistlib.InvalidFileException,
        ValueError,
        TypeError,
        AttributeError,
    ):
        return None
    if disk_size <= 0 or part_size <= 0:
        return None
    return {"disk_size": disk_size, "part_size": part_size, "volume_uuid": volume_uuid}


def _macos_terminal_script(
    paths,
    newfs_bin,
    volume_name,
    parent_disk,
    part_id,
    cluster_bytes,
    fingerprint,
    diskutil_bin=_DISKUTIL_BIN,
    sudo_bin=_SUDO_BIN,
):
    """Texto do .command; todo valor variável passa por ``shlex.quote``."""
    q = shlex.quote
    header = [
        "#!/bin/bash",
        f"LOG={q(paths['log'])}",
        f"OK={q(paths['ok'])}",
        f"FAIL={q(paths['fail'])}",
        f"TOKEN={q(paths['token'])}",
        f"CLAIM={q(paths['claim'])}",
        f"DISKUTIL={q(diskutil_bin)}",
        f"SUDO={q(sudo_bin)}",
        f"NEWFS={q(newfs_bin)}",
        f"DISK={q('/dev/' + parent_disk)}",
        f"PART={q('/dev/' + part_id)}",
        f"NAME={q(volume_name)}",
        f"SPC={int(_sectors_per_cluster(cluster_bytes))}",
        f"KB={int(cluster_bytes) // 1024}",
        f"EXP_DISK_SIZE={int(fingerprint['disk_size'])}",
        f"EXP_PART_SIZE={int(fingerprint['part_size'])}",
        f"EXP_UUID={q(str(fingerprint.get('volume_uuid') or ''))}",
    ]
    return "\n".join(header) + "\n" + _TERMINAL_SCRIPT_BODY.lstrip("\n")


def _macos_terminal_newfs(
    newfs_bin, volume_name, parent_disk, part_id, cluster_bytes=TARGET_CLUSTER_BYTES
):
    """
    Abre um .command no Terminal com sudo (acesso fiável a /dev/disk* no macOS).
    Retorna (ok, mensagem_erro).

    O script só grava se o token ainda existir e o disco for o mesmo. No tempo
    esgotado o app apaga o token; se não conseguir (o script já o tomou), a
    gravação começou e a mensagem diz que o resultado é incerto.
    """
    fingerprint = _macos_disk_fingerprint(parent_disk, part_id)
    if fingerprint is None:
        return (
            False,
            "não foi possível ler o tamanho do cartão para conferir no Terminal. "
            "Nada foi gravado.",
        )
    work = tempfile.mkdtemp(prefix="route1_fmt_")
    paths = {
        "ok": os.path.join(work, "ok"),
        "fail": os.path.join(work, "fail"),
        "log": os.path.join(work, "log.txt"),
        "token": os.path.join(work, _TERMINAL_TOKEN_NAME),
        "claim": os.path.join(work, _TERMINAL_CLAIM_NAME),
    }
    cmd_path = os.path.join(work, "format_cluster32.command")

    def _fail_detail():
        try:
            with open(paths["log"], encoding="utf-8", errors="replace") as lf:
                return lf.read()[-400:]
        except OSError:
            return ""

    try:
        with open(paths["token"], "w", encoding="utf-8") as f:
            f.write("route1\n")
        script = _macos_terminal_script(
            paths, newfs_bin, volume_name, parent_disk, part_id, cluster_bytes,
            fingerprint,
        )
        with open(cmd_path, "w", encoding="utf-8") as f:
            f.write(script)
        os.chmod(cmd_path, 0o700)
        opened = subprocess.run(
            ["open", cmd_path],
            capture_output=True,
            text=True,
            timeout=_SUBPROC_INFO_TIMEOUT,
        )
        if opened.returncode != 0:
            return (
                False,
                f"não foi possível abrir o Terminal: "
                f"{(opened.stderr or opened.stdout or '').strip()}",
            )

        deadline = time.monotonic() + float(_SUBPROC_FORMAT_TIMEOUT)
        claimed_deadline = None
        while True:
            if os.path.isfile(paths["ok"]):
                return True, ""
            if os.path.isfile(paths["fail"]):
                return False, _fail_detail() or "sudo/newfs falhou no Terminal"
            now = time.monotonic()
            if claimed_deadline is None and now >= deadline:
                try:
                    os.remove(paths["token"])
                except FileNotFoundError:
                    # O script já tomou o token: o newfs começou.
                    claimed_deadline = now + float(_TERMINAL_CLAIM_GRACE_S)
                except OSError:
                    return (
                        False,
                        "tempo esgotado e o app não conseguiu cancelar o Terminal. "
                        "Feche a janela do Terminal sem digitar a senha e confira o "
                        "cartão antes de usar.",
                    )
                else:
                    return (
                        False,
                        "tempo esgotado esperando a senha no Terminal. O cluster não "
                        "foi alterado e a janela do Terminal não vai mais gravar no "
                        "cartão; pode fechá-la e tentar de novo.",
                    )
            elif claimed_deadline is not None and now >= claimed_deadline:
                return (
                    False,
                    "a gravação começou no Terminal e não terminou a tempo. Não remova "
                    "o cartão até a janela do Terminal mostrar o fim e depois formate "
                    "de novo.",
                )
            time.sleep(0.4)
    finally:
        # Apagar a pasta também apaga o token: o script não grava mais.
        try:
            for name in os.listdir(work):
                try:
                    os.remove(os.path.join(work, name))
                except OSError:
                    pass
            os.rmdir(work)
        except OSError:
            pass  # best-effort cleanup do staging


def _macos_first_fat_slice(parent_disk):
    """Identificador diskNsM da partição FAT após partitionDisk; fallback s1."""
    fallback = f"{parent_disk}s1"
    try:
        out = subprocess.check_output(
            ["diskutil", "list", "-plist", f"/dev/{parent_disk}"],
            stderr=subprocess.DEVNULL,
            timeout=_SUBPROC_INFO_TIMEOUT,
        )
        data = plistlib.loads(out)
        candidates = []
        for item in data.get("AllDisksAndPartitions") or []:
            for part in item.get("Partitions") or []:
                ident = part.get("DeviceIdentifier") or ""
                if not _MACOS_SLICE_RE.fullmatch(ident):
                    continue
                content = (part.get("Content") or "").upper()
                if "FAT" in content or "DOS_FAT" in content:
                    return ident
                candidates.append(ident)
        if candidates:
            return candidates[0]
        for ident in data.get("AllDisks") or []:
            if isinstance(ident, str) and _MACOS_SLICE_RE.fullmatch(ident):
                return ident
    except Exception:
        pass
    return fallback


def _macos_force_cluster32(
    parent_disk, part_id, volume_name, cluster_bytes=TARGET_CLUSTER_BYTES
):
    """
    Força FAT32 com o cluster pedido (``cluster_bytes``) via newfs_msdos.
    Usuário normal: Terminal + sudo (osascript admin leva EPERM em /dev/disk*).
    Root: tenta newfs direto; se falhar por permissão, osascript admin.
    Retorna (ok, mensagem_de_erro).
    """
    if _macos_whole_disk_id(parent_disk) != parent_disk:
        return False, "identificador de disco inválido"
    if not _MACOS_SLICE_RE.fullmatch(part_id or ""):
        return False, "identificador de partição inválido"
    if not _VOLUME_NAME_RE.fullmatch(volume_name or ""):
        return False, "nome de volume inválido"
    if not part_id.startswith(parent_disk + "s"):
        return False, "partição não pertence ao disco selecionado"

    newfs = _macos_newfs_bin()
    rpart = f"/dev/r{part_id}"
    part = f"/dev/{part_id}"
    whole = f"/dev/{parent_disk}"

    subprocess.run(
        ["diskutil", "unmountDisk", "force", whole],
        capture_output=True,
        text=True,
        timeout=_SUBPROC_INFO_TIMEOUT,
        check=False,
    )

    euid = os.geteuid() if hasattr(os, "geteuid") else None
    last_err = ""
    need_priv = euid not in (0, None)

    if euid == 0:
        nf = subprocess.run(
            _macos_newfs_argv(newfs, volume_name, rpart, cluster_bytes),
            capture_output=True,
            text=True,
            timeout=_SUBPROC_FORMAT_TIMEOUT,
        )
        if nf.returncode == 0:
            return True, ""

        nf2 = subprocess.run(
            _macos_newfs_argv(newfs, volume_name, part, cluster_bytes),
            capture_output=True,
            text=True,
            timeout=_SUBPROC_FORMAT_TIMEOUT,
        )
        if nf2.returncode == 0:
            return True, ""

        last_err = (nf2.stderr or nf.stderr or nf2.stdout or nf.stdout or "").strip()
        need_priv = _macos_newfs_needs_privilege(
            nf.returncode, nf.stderr, nf.stdout
        ) or _macos_newfs_needs_privilege(nf2.returncode, nf2.stderr, nf2.stdout)
    else:
        # Usuário normal: ir direto ao Terminal+sudo.
        last_err = "Permission denied (euid!=0)"

    if not need_priv:
        return False, last_err

    kb = int(cluster_bytes) // 1024
    # Preferir Terminal+sudo: osascript admin recebe EPERM ao abrir /dev/disk*.
    if euid not in (0, None):
        tok, terr = _macos_terminal_newfs(
            newfs, volume_name, parent_disk, part_id, cluster_bytes
        )
        if tok:
            return True, ""
        return (
            False,
            f"falha ao forçar cluster {kb} KB no Terminal (sudo): "
            f"{terr or last_err}",
        )

    admin = _macos_run_admin_shell(
        _macos_admin_newfs_shell(
            newfs, volume_name, parent_disk, part_id, cluster_bytes
        ),
        cluster_bytes,
    )
    if admin.returncode == 0:
        return True, ""
    admin_err = (admin.stderr or admin.stdout or last_err).strip()
    if _macos_admin_cancelled(admin_err):
        return (
            False,
            "autorização de administrador cancelada — "
            f"no macOS o cluster {kb} KB exige privilégios.",
        )
    return False, admin_err or last_err


def _macos_whole_disk_refusal(parent_disk):
    """Motivo para recusar formatar ``parent_disk`` inteiro, ou None.

    O volume escolhido já passou em ``_macos_volume_allowed``; aqui conferimos o
    disco físico: removível/USB/SD, dentro do limite de tamanho e com uma única
    partição de dados (um pendrive com outras partições perderia todas).
    """
    try:
        info = plistlib.loads(
            subprocess.check_output(
                ["diskutil", "info", "-plist", f"/dev/{parent_disk}"],
                stderr=subprocess.DEVNULL,
                timeout=_SUBPROC_INFO_TIMEOUT,
            )
        )
        layout = plistlib.loads(
            subprocess.check_output(
                ["diskutil", "list", "-plist", f"/dev/{parent_disk}"],
                stderr=subprocess.DEVNULL,
                timeout=_SUBPROC_INFO_TIMEOUT,
            )
        )
    except (OSError, subprocess.SubprocessError, plistlib.InvalidFileException, ValueError):
        return "Não foi possível ler o disco inteiro — formatação recusada."
    if not isinstance(info, dict) or not _macos_volume_allowed(info):
        return "O disco inteiro não parece um cartão SD/USB removível — formatação recusada."
    data_parts = 0
    for item in (layout.get("AllDisksAndPartitions") or []) if isinstance(layout, dict) else []:
        for part in item.get("Partitions") or []:
            content = str(part.get("Content") or "").upper()
            if content in {"EFI", "MICROSOFT RESERVED", "APPLE_BOOT"}:
                continue
            data_parts += 1
        data_parts += len(item.get("APFSVolumes") or [])
    if data_parts > 1:
        return (
            "Este disco tem mais de uma partição; formatar apagaria todas. "
            "Use um cartão SD com uma partição só."
        )
    return None


def _format_sd_macos(
    mount_path,
    volume_name,
    expected_device_id="",
    cluster_bytes=TARGET_CLUSTER_BYTES,
    expected_volume_id="",
):
    try:
        out = subprocess.check_output(
            ["diskutil", "info", "-plist", mount_path],
            stderr=subprocess.DEVNULL,
            timeout=_SUBPROC_INFO_TIMEOUT,
        )
        data = plistlib.loads(out)
        if not _macos_volume_allowed(data):
            return False, "Volume não parece removível/USB/SD — formatação recusada."

        device_id = data.get("DeviceIdentifier") or ""
        if expected_device_id and device_id and expected_device_id != device_id:
            return (
                False,
                f"Dispositivo mudou desde a seleção ({expected_device_id} → {device_id}). "
                "Atualize a lista e tente de novo.",
            )
        if expected_volume_id and str(data.get("VolumeUUID") or "") != expected_volume_id:
            return (
                False,
                "O cartão foi trocado desde a seleção. Atualize a lista e tente de novo.",
            )

        parent_disk = data.get("ParentWholeDisk") or device_id
        if not parent_disk:
            return False, "Identificador do disco não encontrado."

        # disk4s1 → disk4. NÃO usar split("s"): "disk" contém "s" → "di".
        raw_id = parent_disk
        parent_disk = _macos_whole_disk_id(parent_disk)
        if not parent_disk:
            return False, f"Identificador de disco inválido: {raw_id}"

        # partitionDisk apaga o disco físico inteiro, não só o volume escolhido.
        whole_err = _macos_whole_disk_refusal(parent_disk)
        if whole_err:
            return False, whole_err

        cmd = [
            "diskutil",
            "partitionDisk",
            f"/dev/{parent_disk}",
            "MBR",
            "FAT32",
            volume_name,
            "0b",
        ]
        res = subprocess.run(
            cmd, capture_output=True, text=True, timeout=_SUBPROC_FORMAT_TIMEOUT
        )
        if res.returncode != 0:
            return False, f"Erro ao formatar: {res.stderr or res.stdout}"

        # partitionDisk não garante cluster 32 KB — reforçar com newfs_msdos.
        part_id = _macos_first_fat_slice(parent_disk)
        part_dev = f"/dev/{part_id}"
        try:
            ok, err = _macos_force_cluster32(
                parent_disk, part_id, volume_name, cluster_bytes
            )
            if not ok:
                return (
                    False,
                    f"FAT32 criado, mas falhou ao forçar cluster {cluster_bytes // 1024} KB: "
                    f"{err or 'newfs_msdos recusou o dispositivo'}",
                )
        finally:
            # Remontar mesmo em falha — senão o cartão fica invisível no Finder.
            subprocess.run(
                ["diskutil", "mount", part_dev],
                capture_output=True,
                text=True,
                timeout=_SUBPROC_INFO_TIMEOUT,
                check=False,
            )
        return (
            True,
            f"Cartão formatado com sucesso como {volume_name} "
            f"(FAT32, cluster {cluster_bytes // 1024} KB)!",
        )
    except subprocess.TimeoutExpired:
        return False, "Formatação excedeu o tempo limite."
    except Exception as e:
        return False, str(e)


def _format_sd_windows(
    mount_path,
    volume_name,
    expected_device_id="",
    cluster_bytes=TARGET_CLUSTER_BYTES,
    expected_volume_id="",
):
    letter = mount_path.rstrip("\\/")
    if len(letter) >= 2 and letter[1] == ":":
        letter = letter[0].upper()
    else:
        return False, "Letra da unidade inválida."

    if not _WIN_LETTER_RE.match(letter):
        return False, f"Letra de unidade recusada: {letter} (use D–Z, nunca C:)."

    if expected_device_id:
        exp = expected_device_id.rstrip("\\/").upper()
        if exp and exp != f"{letter}:" and exp != letter:
            return (
                False,
                f"Dispositivo mudou desde a seleção ({expected_device_id} → {letter}:). "
                "Atualize a lista e tente de novo.",
            )

    if expected_volume_id:
        # A letra continua a mesma quando o cartão é trocado no leitor; o número
        # de série do volume, não. Consulta nova, sem o cache da listagem.
        try:
            info = _windows_volume_info(f"{letter}:\\")
        except Exception:
            info = None
        if not info or info[2] != expected_volume_id:
            return (
                False,
                f"O cartão em {letter}: foi trocado desde a seleção. "
                "Atualize a lista e tente de novo.",
            )

    try:
        # Lista de args — sem shell string interpolation
        format_bin = shutil.which("format.com") or shutil.which("format") or "format.com"
        cmd = [
            format_bin,
            f"{letter}:",
            "/FS:FAT32",
            f"/A:{int(cluster_bytes)}",
            f"/V:{volume_name}",
            "/Q",
            "/Y",
        ]
        res = subprocess.run(
            cmd, capture_output=True, text=True, timeout=_SUBPROC_FORMAT_TIMEOUT
        )
        if res.returncode == 0:
            return (
                True,
                f"Cartão formatado com sucesso como {volume_name} "
                f"(FAT32, cluster {cluster_bytes // 1024} KB)!",
            )
        err = (res.stderr or res.stdout or "").strip()
        hint = (
            " Execute o app como Administrador se a formatação falhar por permissão. "
            "Em cartões >32 GB o Windows pode recusar FAT32 — use uma ferramenta "
            f"como GUIFormat com allocation {int(cluster_bytes)}."
        )
        return False, f"Erro ao formatar: {err or 'código ' + str(res.returncode)}.{hint}"
    except subprocess.TimeoutExpired:
        return False, "Formatação excedeu o tempo limite."
    except Exception as e:
        return False, str(e)


def _unmount_linux(mount_path, device):
    """Tenta umount; se falhar, tenta udisksctl. Retorna (ok, mensagem)."""
    um = subprocess.run(
        ["umount", mount_path],
        capture_output=True,
        text=True,
        check=False,
        timeout=_SUBPROC_INFO_TIMEOUT,
    )
    if um.returncode == 0 or not _linux_still_mounted(mount_path):
        if not _linux_still_mounted(device) and not _linux_still_mounted(mount_path):
            return True, "ok"
        if um.returncode == 0:
            return True, "ok"

    if shutil.which("udisksctl") and device:
        ud = subprocess.run(
            ["udisksctl", "unmount", "-b", device],
            capture_output=True,
            text=True,
            check=False,
            timeout=_SUBPROC_INFO_TIMEOUT,
        )
        if ud.returncode == 0 or (
            not _linux_still_mounted(mount_path) and not _linux_still_mounted(device)
        ):
            return True, "ok"
        return False, (ud.stderr or ud.stdout or um.stderr or "falha ao desmontar").strip()

    return False, (um.stderr or um.stdout or "falha ao desmontar").strip()


def _format_sd_linux(
    mount_path,
    volume_name,
    expected_device_id="",
    cluster_bytes=TARGET_CLUSTER_BYTES,
    expected_volume_id="",
):
    device = _resolve_linux_source(mount_path)
    if not device:
        return (
            False,
            "Não foi possível determinar o dispositivo do volume. Use um gerenciador de discos.",
        )

    if expected_device_id:
        def _dev_key(d):
            d = (d or "").strip()
            if d.startswith("/dev/"):
                d = d[5:]
            return d

        if _dev_key(expected_device_id) != _dev_key(device):
            return (
                False,
                f"Dispositivo mudou desde a seleção ({expected_device_id} → {device}). "
                "Atualize a lista e tente de novo.",
            )

    if expected_volume_id and _linux_fs_uuid(device) != expected_volume_id:
        return (
            False,
            "O cartão foi trocado desde a seleção. Atualize a lista e tente de novo.",
        )

    if not shutil.which("mkfs.vfat"):
        return False, "mkfs.vfat não encontrado. Instale dosfstools."

    try:
        ok, umsg = _unmount_linux(mount_path, device)
        if not ok:
            return False, f"Não foi possível desmontar o volume antes de formatar: {umsg}"
        if _linux_still_mounted(mount_path) or _linux_still_mounted(device):
            return False, "Volume ainda montado após umount — formatação abortada."

        label = (volume_name or "DSI_SD")[:11]
        res = subprocess.run(
            [
                "mkfs.vfat",
                "-F",
                "32",
                "-s",
                str(_sectors_per_cluster(cluster_bytes)),
                "-n",
                label,
                device,
            ],
            capture_output=True,
            text=True,
            timeout=_SUBPROC_FORMAT_TIMEOUT,
        )
        if res.returncode == 0:
            return (
                True,
                f"Cartão formatado com sucesso como {label} "
                f"(FAT32, cluster {cluster_bytes // 1024} KB)!",
            )
        err = (res.stderr or res.stdout or "").strip()
        return False, f"Erro ao formatar (pode precisar de sudo): {err or res.returncode}"
    except subprocess.TimeoutExpired:
        return False, "Formatação excedeu o tempo limite."
    except Exception as e:
        return False, str(e)


# --- Plano de formatação (leitura) -----------------------------------------


def _macos_partition_style(parent_disk):
    """"mbr" | "gpt" | None lendo o esquema de partições do disco inteiro."""
    if not parent_disk:
        return None
    try:
        info = plistlib.loads(
            subprocess.check_output(
                ["diskutil", "info", "-plist", f"/dev/{parent_disk}"],
                stderr=subprocess.DEVNULL,
                timeout=_SUBPROC_INFO_TIMEOUT,
            )
        )
    except Exception:
        return None
    content = str((info or {}).get("Content") or "").upper()
    if "FDISK" in content:
        return "mbr"
    if "GUID" in content:
        return "gpt"
    return None


def _linux_partition_style(source):
    """"mbr" | "gpt" | None via ``lsblk -o PTTYPE`` (dos = MBR)."""
    if not source or not shutil.which("lsblk"):
        return None
    try:
        out = subprocess.check_output(
            ["lsblk", "-n", "-o", "PTTYPE", "-p", source],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=_SUBPROC_INFO_TIMEOUT,
        ).strip()
    except Exception:
        return None
    for line in out.splitlines():
        v = line.strip().lower()
        if v == "dos":
            return "mbr"
        if v == "gpt":
            return "gpt"
    return None


def _windows_partition_style(letter):
    """"mbr" | "gpt" | None via PowerShell Get-Disk (melhor esforço)."""
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        return None
    drive = (letter or "").strip().rstrip("\\/")[:1]
    if not drive.isalpha():
        return None
    script = f"(Get-Partition -DriveLetter {drive} | Get-Disk).PartitionStyle"
    try:
        out = subprocess.check_output(
            [ps, "-NoProfile", "-NonInteractive", "-Command", script],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=_SUBPROC_INFO_TIMEOUT,
        ).strip().lower()
    except Exception:
        return None
    if "mbr" in out:
        return "mbr"
    if "gpt" in out:
        return "gpt"
    return None


def _detect_partition_style(mount_path, drive):
    device_id = drive.get("device_id") or ""
    if sys.platform == "darwin":
        return _macos_partition_style(_macos_whole_disk_id(device_id))
    if sys.platform == "win32":
        return _windows_partition_style(device_id or mount_path)
    return _linux_partition_style(device_id or _resolve_linux_source(mount_path) or "")


def _macos_parent_disk(mount_path):
    """Disco inteiro (diskN) do volume montado em ``mount_path``, ou ""."""
    info = plistlib.loads(
        subprocess.check_output(
            ["diskutil", "info", "-plist", mount_path],
            stderr=subprocess.DEVNULL,
            timeout=_SUBPROC_INFO_TIMEOUT,
        )
    )
    parent = _macos_whole_disk_id(str((info or {}).get("ParentWholeDisk") or ""))
    return parent or _macos_whole_disk_id(str((info or {}).get("DeviceIdentifier") or ""))


def _linux_parent_device(source):
    """Disco que contém a partição ``source`` (``lsblk -no PKNAME``), ou ""."""
    if not source or not shutil.which("lsblk"):
        return ""
    out = subprocess.check_output(
        ["lsblk", "-n", "-o", "PKNAME", source],
        text=True,
        stderr=subprocess.DEVNULL,
        timeout=_SUBPROC_INFO_TIMEOUT,
    )
    name = next((ln.strip() for ln in out.splitlines() if ln.strip()), "")
    return f"/dev/{name}" if re.fullmatch(r"[A-Za-z0-9._\-]+", name) else ""


def get_partition_scheme(mount_path):
    """"mbr" | "gpt" | None (ilegível) do disco que contém ``mount_path``.

    Só lê, com timeout e sem shell, e nunca levanta exceção.
    """
    try:
        if not isinstance(mount_path, str) or not mount_path.strip() or "\x00" in mount_path:
            return None
        if sys.platform == "darwin":
            return _macos_partition_style(_macos_parent_disk(mount_path))
        if sys.platform == "win32":
            return _windows_partition_style(mount_path)
        source = _resolve_linux_source(mount_path)
        style = _linux_partition_style(source)
        if style is None and source:
            # Em partição, o PTTYPE costuma vir vazio: a tabela está no disco pai.
            style = _linux_partition_style(_linux_parent_device(source))
        return style
    except Exception:
        return None


def _macos_whole_disk_size(parent_disk):
    """TotalSize (bytes) do disco inteiro ``diskN``, ou 0 se não der para ler."""
    if not parent_disk:
        return 0
    try:
        info = plistlib.loads(
            subprocess.check_output(
                ["diskutil", "info", "-plist", f"/dev/{parent_disk}"],
                stderr=subprocess.DEVNULL,
                timeout=_SUBPROC_INFO_TIMEOUT,
            )
        )
        size = int(info.get("TotalSize") or 0)
    except (
        OSError,
        subprocess.SubprocessError,
        plistlib.InvalidFileException,
        ValueError,
        TypeError,
        AttributeError,
    ):
        return 0
    return size if size > 0 else 0


def _format_size_bytes(drive):
    """Bytes que a formatação vai ocupar (base do cluster), ou 0 se desconhecido.

    macOS: ``partitionDisk`` refaz o disco inteiro, então vale o TotalSize do
    diskN, não o do volume. Windows (``format.com``) e Linux (``mkfs.vfat`` no
    SOURCE do mount) formatam só a partição, então vale o tamanho dela.
    """
    if sys.platform == "darwin":
        return _macos_whole_disk_size(_macos_whole_disk_id(drive.get("device_id") or ""))
    try:
        return max(0, int(round(float(drive.get("total_size_gb") or 0) * (1024**3))))
    except (TypeError, ValueError):
        return 0


def get_format_plan(mount_path, profile="default"):
    """Leitura: plano de formatação (cluster, partição, tamanho e avisos)."""
    profile = normalize_profile(profile)
    drive = resolve_safe_drive(mount_path)
    if not drive:
        return {
            "success": False,
            "error": "O caminho não é um volume removível/USB/SD reconhecido.",
            "cluster_bytes": None,
            "partition_style": None,
            "size_bytes": 0,
            "warnings": [],
        }

    size_bytes = _format_size_bytes(drive)
    cluster_bytes = cluster_bytes_for(profile, size_bytes)
    style = _detect_partition_style(mount_path, drive)

    warnings = []
    if profile == "n3ds" and not size_bytes:
        warnings.append(
            "Não foi possível ler o tamanho do cartão, então o perfil 3DS vai usar "
            "cluster de 32 KB. Em cartões de 128 GB ou mais o guia pede 64 KB: "
            "atualize a lista e confira de novo antes de formatar."
        )
    # No macOS a formatação refaz a tabela como MBR; nos outros, só o volume é formatado.
    if style == "gpt" and sys.platform != "darwin":
        warnings.append(
            "O cartão usa tabela de partições GPT, e a formatação do app não muda isso. O "
            "console espera MBR com uma única partição FAT32: recrie a partição como MBR no "
            "gerenciador de discos do sistema."
        )
    if sys.platform == "win32" and size_bytes > 32 * 1024**3:
        warnings.append(
            "O Windows pode recusar FAT32 em cartões acima de 32 GB. Se isso acontecer, use "
            f"o GUIFormat com allocation {cluster_bytes}."
        )

    return {
        "success": True,
        "cluster_bytes": cluster_bytes,
        "partition_style": style,
        "size_bytes": size_bytes,
        "warnings": warnings,
    }


def format_sd_card(mount_path, volume_name="DSi_SD", profile="default"):
    """Formata o cartão para FAT32 (cluster conforme ``profile`` e capacidade)."""
    from core.progress import ProgressTracker

    profile = normalize_profile(profile)

    tracker = ProgressTracker(
        "format_sd",
        label="Validando volume…",
        total_items=3,
    )
    tracker.cancellable = False
    tracker.set_phase("validate", label="Validando volume…", cancellable=False)

    if not _VOLUME_NAME_RE.match(volume_name or ""):
        tracker.finish("Nome de volume inválido")
        return False, "Nome de volume inválido (use 1–11 caracteres A-Z, 0-9 ou _)."

    # volume_identity descarta o cache: consulta nova do sistema.
    identity = volume_identity(mount_path)
    drive = resolve_safe_drive(mount_path) if identity is not None else None
    if identity is None or not drive:
        tracker.finish("Volume não reconhecido")
        return (
            False,
            "Formatação recusada: o caminho não é um volume removível/USB/SD reconhecido.",
        )

    device_id2, volume_id, _size_gb = identity
    if sys.platform == "win32" and not volume_id:
        tracker.finish("Volume sem número de série")
        return (
            False,
            "Não foi possível ler o número de série do volume. Sem ele o app não "
            "consegue notar a troca de cartão na mesma letra, então a formatação foi "
            "recusada.",
        )

    # Mesmo cálculo do plano (get_format_plan): disco inteiro no macOS.
    size_bytes = _format_size_bytes(drive)
    cluster_bytes = cluster_bytes_for(profile, size_bytes)

    def _changed():
        # Consulta nova logo antes de formatar: o cache de 2 s não serve aqui.
        if volume_identity(mount_path) != identity:
            tracker.finish("Cartão mudou")
            return (
                False,
                "O cartão mudou entre a validação e a formatação. Nada foi gravado; "
                "atualize a lista e tente de novo.",
            )
        return None

    tracker.advance_item(label="Volume validado", written=True)
    tracker.set_phase(
        "format", label=f"Formatando FAT32 (cluster {cluster_bytes // 1024} KB)…"
    )

    if sys.platform == "darwin":
        changed = _changed()
        if changed:
            return changed
        ok, msg = _format_sd_macos(
            mount_path, volume_name, expected_device_id=device_id2,
            cluster_bytes=cluster_bytes, expected_volume_id=volume_id,
        )
    elif sys.platform == "win32":
        changed = _changed()
        if changed:
            return changed
        ok, msg = _format_sd_windows(
            mount_path, volume_name, expected_device_id=device_id2,
            cluster_bytes=cluster_bytes, expected_volume_id=volume_id,
        )
    else:
        # Linux: exigir device_id resolvido e revalidar RM=1
        if not device_id2:
            device_id2 = _resolve_linux_source(mount_path) or ""
        if not device_id2:
            tracker.finish("Dispositivo não encontrado")
            return False, "Não foi possível identificar o dispositivo do cartão (findmnt sem SOURCE)."
        rm = _linux_is_removable_mount(mount_path)
        if rm is False:
            tracker.finish("Não removível")
            return False, "Dispositivo não é removível (lsblk RM=0) — formatação abortada."
        if not device_id2.startswith("/dev/"):
            tracker.finish("Dispositivo inválido")
            return False, f"Caminho de dispositivo inválido: {device_id2}"
        changed = _changed()
        if changed:
            return changed
        ok, msg = _format_sd_linux(
            mount_path, volume_name, expected_device_id=device_id2,
            cluster_bytes=cluster_bytes, expected_volume_id=volume_id,
        )

    if ok:
        tracker.advance_item(label="Formatação concluída", written=True)
        tracker.advance_item(label="Pronto", written=True)
        tracker.finish("Formatação concluída")
    else:
        tracker.finish(str(msg or "Formatação falhou")[:80])
    return ok, msg
