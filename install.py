#!/usr/bin/env python3
# Copyright (C) 2026  36573259+Jacob10383@users.noreply.github.com
# This file may be distributed under the terms of the GNU GPLv3 license.

import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import zipfile
import time
import traceback
import urllib.request
import collections
from contextlib import contextmanager

FIRMWARE_VERSION = "6.18"
TELEMETRY_URL = "https://firmware.jacobean.xyz/telemetry/install"
TELEMETRY_TIMEOUT = 2
# Stable K2 hardware IDs used only to derive a pseudonymous install hash.
# The raw eMMC CID and MAC addresses are never included in telemetry payloads.
TELEMETRY_ID_PATHS = (
    "/sys/block/mmcblk0/device/cid",
    "/sys/class/net/eth0/address",
    "/sys/class/net/wlan0/address",
)

RELEASE_REPO = "Jacob10383/k2-plus-custom-firmware"
RELEASE_API_URL = f"https://api.github.com/repos/{RELEASE_REPO}/releases/latest"
# Files taken from the published GitHub release, with their install labels.
RELEASE_FILES = {
    "rootfs.sqsh": "root file system",
    "kernel.img": "kernel",
    "swap": "swap utility",
}
HELIX_VERSION = "v1.1.5"
HELIX_ARCHIVE = "helixscreen-k2.zip"
HELIX_URL = (
    "https://github.com/prestonbrown/helixscreen/releases/download/"
    f"{HELIX_VERSION}/{HELIX_ARCHIVE}"
)
HELIX_SHA256 = "c4baf23912ea8b94eaa9b3c1107225d49a314ff6962fad4f943aef0b0bfdbaad"
HELIX_SIZE = 39795894

RV_DATA_DEV = "/dev/mmcblk0p13"
KERNEL_SLOT_SIZE = 16 * 1024 * 1024

STAGING_DIR = "/mnt/UDISK/.install"
INSTALL_LOCK_PATH = "/tmp/k2-install.lock"
SWAP_INSTALL_PATH = "/usr/bin/swap"
UDISK = "/mnt/UDISK"
CUSTOM_ROOTFS_SENTINEL = "/etc/.k2_custom"
SLOTS_DIR = os.path.join(UDISK, ".slots")
CUSTOM_SLOT_DIR = os.path.join(SLOTS_DIR, "custom")
CUSTOM_HELIX_DIR = os.path.join(CUSTOM_SLOT_DIR, "helixscreen")
IMAGES_DIR = os.path.join(UDISK, ".k2-images")
CUSTOM_OVERLAY_DIR = os.path.join(UDISK, ".k2-custom-root-overlay")
# Paths bootstrap refuses to overwrite without --replace, relative to UDISK.
BOOTSTRAP_MANAGED_PATHS = (
    "klipper",
    "moonraker",
    "klippy-env",
    "moonraker-env",
    "fluidd",
    "mainsail",
    os.path.join("printer_data", "config"),
)
STOCK_WIFI_CONF = "/etc/wifi/wpa_supplicant/wpa_supplicant.conf"
STOCK_MODEL_SCRIPT = "/usr/bin/get_sn_mac.sh"
# Creality model codes from the stock keybox (get_sn_mac.sh model).
STOCK_MODELS = {"F008": "K2 Plus", "F028": "K2 Plus", "F012": "K2 Pro", "F021": "K2"}
# The kernel boots the K2 Pro hardware description only for this panel ID.
PRO_LCM_ID = "st7701_9bit_mipi_tjc_480_800"
CUSTOM_WIFI_CONF = os.path.join(CUSTOM_OVERLAY_DIR, "upper", "etc", "wpa_supplicant.conf")
CUSTOM_WIFI_HEADER = "ctrl_interface=/run/wpa_supplicant\nupdate_config=1\nap_scan=1\n"
# Network settings carried over from Creality firmware, in output order.
WIFI_NETWORK_KEYS = ("ssid", "scan_ssid", "key_mgmt", "psk", "sae_password", "ieee80211w", "priority")
WIFI_KEY_MGMT = {"WPA-PSK", "WPA-PSK-SHA256", "SAE", "NONE"}
SWAP_OUTPUT_LINES = 30
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
NETWORK_ATTEMPTS = 3
NETWORK_DELAY_SECONDS = 3
INSTALL_SPACE_MARGIN = 64 * 1024 * 1024
HELIX_PRESERVE_TOP_LEVEL = {
    "cache",
    "custom",
    "custom_images",
    "data",
    "logs",
    "state",
    "themes",
    "user",
    "user_themes",
    "userdata",
}

PARTITION_PAIRS = {
    "A": {"root": "/dev/mmcblk0p6", "boot_env": "bootA", "root_env": "rootfsA"},
    "B": {"root": "/dev/mmcblk0p7", "boot_env": "bootB", "root_env": "rootfsB"},
}
EXPECTED_CMDLINE_PARTITIONS = (
    "bootA@mmcblk0p4",
    "bootB@mmcblk0p5",
    "rootfsA@mmcblk0p6",
    "rootfsB@mmcblk0p7",
    "rv_data@mmcblk0p13",
    "UDISK@mmcblk0p14",
)

_current_step = "preflight"
# Output inside a step is indented under its title.
_indent = "  "
_telemetry_context = {}
_telemetry_failure_done = False


def _fmt(seconds):
    if seconds < 60:
        return f"{seconds:.1f}s"
    m, s = divmod(int(seconds), 60)
    return f"{m}m{s:02d}s"


def header(message):
    bar = "─" * (len(message) + 4)
    print(f"  \033[36m╭{bar}╮\033[0m")
    print(f"  \033[36m│\033[0m  \033[1m{message}\033[0m  \033[36m│\033[0m")
    print(f"  \033[36m╰{bar}╯\033[0m", flush=True)


def section(message):
    print(f"\n  \033[1;36m▸\033[0m \033[1m{message}\033[0m", flush=True)


def log(message):
    print(f"{_indent}{message}", flush=True)


def log_warn(message):
    print(f"{_indent}\033[33m{message}\033[0m", flush=True)


def log_status(label, value):
    log(f"\033[2m{label:<12}\033[0m{value}")


def _telemetry_id_value(path):
    with open(path, encoding="utf-8", errors="ignore") as f:
        value = f.read().strip().lower()
    compact = value.replace(":", "").replace("-", "")
    if compact.startswith("0x"):
        compact = compact[2:]
    if not compact or set(compact) == {"0"}:
        return None
    return value


def telemetry_install_id():
    parts = []
    try:
        for path in TELEMETRY_ID_PATHS:
            try:
                value = _telemetry_id_value(path)
            except OSError:
                continue
            if value:
                parts.append(f"{path}={value}")
        if not parts:
            return None
        return hashlib.sha256(("k2cf-install-id-v1|" + "|".join(parts)).encode()).hexdigest()
    except BaseException:
        return None


def send_telemetry(event, **fields):
    try:
        if "--no-telemetry" in sys.argv[1:]:
            return
        payload = {
            "event": event,
            "version": FIRMWARE_VERSION,
            "step": _current_step,
            **_telemetry_context,
        }
        install_id = telemetry_install_id()
        if install_id:
            payload["install_id"] = install_id
        payload.update(fields)
        data = json.dumps(payload, sort_keys=True).encode()
        request = urllib.request.Request(
            TELEMETRY_URL,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=TELEMETRY_TIMEOUT):
            pass
    except BaseException:
        pass


def send_failure_telemetry(**fields):
    global _telemetry_failure_done
    if _telemetry_failure_done:
        return
    _telemetry_failure_done = True
    send_telemetry("install_error", **fields)


def ok(message):
    print(f"  \033[32m✓\033[0m {message}", flush=True)


@contextmanager
def step(title, done):
    """Run a step under a "▸ title" line, then print "✓ done" if it finished."""
    global _current_step, _indent
    previous_step = _current_step
    _current_step = title
    section(title)
    _indent = "    "
    try:
        yield
        ok(done)
    finally:
        _current_step = previous_step
        _indent = "  "


def success(message):
    print(f"\n  \033[1;32m✓ {message}\033[0m", flush=True)


def die(msg, **telemetry_fields):
    global _telemetry_failure_done
    if str(msg) == "install cancelled":
        _telemetry_failure_done = True
    else:
        send_failure_telemetry(error_kind="controlled", message=str(msg), **telemetry_fields)
    print(f"\n  \033[1;31mERROR:\033[0m {msg}")
    sys.exit(1)


def retry_network(label, action, attempts=NETWORK_ATTEMPTS, delay=NETWORK_DELAY_SECONDS):
    last_exc = None
    for attempt in range(1, attempts + 1):
        try:
            return action()
        except Exception as exc:
            last_exc = exc
            if attempt == attempts:
                break
            log_warn(
                f"{label} failed ({type(exc).__name__}: {exc}); "
                f"retrying in {delay}s ({attempt}/{attempts - 1})"
            )
            time.sleep(delay)
    raise last_exc


def check_root():
    if os.geteuid() != 0:
        die("Must run as root")


def ignore_sighup():
    try:
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
    except (AttributeError, OSError, ValueError):
        pass


def check_stock():
    if os.path.exists(CUSTOM_ROOTFS_SENTINEL):
        die("Already running Jacobean's firmware; run the full installer from stock firmware")


def check_udisk():
    if not os.path.isdir(UDISK):
        die(f"{UDISK} does not exist")
    if not os.path.ismount(UDISK):
        die(f"{UDISK} is not a mountpoint")


def get_active_stock_slot():
    with open("/proc/cmdline") as f:
        cmdline = f.read()

    if "root=/dev/mmcblk0p6" in cmdline:
        return "A"
    if "root=/dev/mmcblk0p7" in cmdline:
        return "B"
    die("Cannot determine active partition from /proc/cmdline")


def check_rv_data():
    if not os.path.exists(RV_DATA_DEV):
        die(f"Dedicated kernel partition {RV_DATA_DEV} does not exist")
    try:
        with open(RV_DATA_DEV, "rb") as f:
            size = f.seek(0, os.SEEK_END)
    except OSError as exc:
        die(f"Could not inspect {RV_DATA_DEV}: {exc}")
    if size < 2 * KERNEL_SLOT_SIZE:
        die(
            f"{RV_DATA_DEV} is {size // (1024 * 1024)} MiB; "
            f"need at least {2 * KERNEL_SLOT_SIZE // (1024 * 1024)} MiB"
        )


def read_fw_env(key):
    result = subprocess.run(
        ["fw_printenv", key],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or "Bad CRC" in (result.stderr or ""):
        return None
    line = result.stdout.strip()
    prefix = f"{key}="
    if not line.startswith(prefix):
        return None
    return line[len(prefix):]


def _boot_contract_error(cmdline, active_slot, boot_partition, root_partition):
    missing = [token for token in EXPECTED_CMDLINE_PARTITIONS if token not in cmdline]
    if missing:
        return "Unexpected K2 partition map; missing " + ", ".join(missing)

    pair = PARTITION_PAIRS[active_slot]
    if boot_partition != pair["boot_env"] or root_partition != pair["root_env"]:
        return (
            f"U-Boot env does not match active rootfs{active_slot}: "
            f"expected {pair['boot_env']}/{pair['root_env']}, "
            f"got {boot_partition or '?'}/{root_partition or '?'}"
        )
    return None


def kernel_board(cmdline):
    """The board the custom kernel will boot as, by its own rule (k2_fdt.c).

    cmdline is /proc/cmdline as bytes. K2 Pro only when the bootloader passes
    exactly one lcm_id token naming the Pro panel, no quotes or NULs, and at
    most 1023 bytes; anything else boots as a K2 Plus.
    """
    if cmdline.endswith(b"\n"):
        cmdline = cmdline[:-1]  # /proc adds it
    if len(cmdline) >= 1024 or any(c in cmdline for c in (b"\0", b'"', b"'")):
        return "K2 Plus"
    tokens = [t for t in re.split(rb"[ \t\r\n]+", cmdline) if t]
    if b"lcm_id" in tokens:
        return "K2 Plus"
    ids = [t for t in tokens if t.startswith(b"lcm_id=")]
    return "K2 Pro" if ids == [b"lcm_id=" + PRO_LCM_ID.encode()] else "K2 Plus"


def stock_model():
    """Return (code, name) from the stock keybox; name is None when unknown."""
    try:
        code = subprocess.run(
            [STOCK_MODEL_SCRIPT, "model"], capture_output=True, text=True, timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        code = ""
    return code, STOCK_MODELS.get(code)


def check_model(release_label=None):
    """Show the target firmware/board and confirm any model mismatch."""
    with open("/proc/cmdline", "rb") as f:
        board = kernel_board(f.read())
    _code, name = stock_model()
    print()
    target = f"Jacobean's {release_label} ({board})" if release_label else f"Jacobean's firmware ({board})"
    log_status("Installing", target)
    if name == board:
        return
    print()
    if name is None:
        log_warn(f"Could not tell which K2 this is. Jacobean's firmware will run it as a {board}.")
    else:
        log_warn(f"This is a {name}, but Jacobean's firmware would run it as a {board}.")
        log_warn(f"Its {board} hardware settings would be wrong for this printer.")
    if _ask("Install anyway? [y/N]: ") not in {"y", "yes"}:
        die("install cancelled")
    print()


def check_boot_contract(active_slot):
    with open("/proc/cmdline") as f:
        cmdline = f.read()
    error = _boot_contract_error(
        cmdline,
        active_slot,
        read_fw_env("boot_partition"),
        read_fw_env("root_partition"),
    )
    if error:
        die(error)


@contextmanager
def install_lock():
    fd = os.open(INSTALL_LOCK_PATH, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            die("Another installer session is already running")
        yield
    finally:
        os.close(fd)


def prepare_staging_dir():
    if os.path.exists(STAGING_DIR):
        log(f"removing stale {STAGING_DIR}")
        shutil.rmtree(STAGING_DIR, ignore_errors=True)
    os.makedirs(STAGING_DIR, exist_ok=True)


def parse_release(release):
    """Return (tag, label, {name: {url, sha256, size}}) for RELEASE_FILES in one release."""
    tag = release.get("tag_name") if isinstance(release, dict) else None
    if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9._-]+", tag):
        die("GitHub release info has no usable tag")
    label = str(release.get("name") or "").strip() or tag
    assets = {
        asset.get("name"): asset
        for asset in release.get("assets") or []
        if isinstance(asset, dict)
    }
    files = {}
    for name in RELEASE_FILES:
        asset = assets.get(name)
        if asset is None:
            die(f"release {tag} has no {name}")
        match = re.fullmatch(r"sha256:([0-9a-f]{64})", str(asset.get("digest") or ""))
        size = asset.get("size")
        if not match or not isinstance(size, int) or size <= 0:
            die(f"release {tag} has no SHA-256 or size for {name}")
        files[name] = {
            # Built from the tag so every file comes from this one release.
            "url": f"https://github.com/{RELEASE_REPO}/releases/download/{tag}/{name}",
            "sha256": match.group(1),
            "size": size,
        }
    return tag, label, files


def fetch_release():
    def attempt():
        request = urllib.request.Request(
            RELEASE_API_URL, headers={"Accept": "application/vnd.github+json"}
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)

    try:
        release = retry_network("fetching release info", attempt)
    except Exception as exc:
        die(f"failed to fetch release info from GitHub: {exc}")
    return parse_release(release)


def check_staging_space(seed_helix, release_files):
    # rootfs.sqsh is renamed from staging into .k2-images/ on the same filesystem.
    sizes = [info["size"] for info in release_files.values()]
    if seed_helix:
        sizes.append(HELIX_SIZE)
    required = sum(sizes) + INSTALL_SPACE_MARGIN
    free = shutil.disk_usage(UDISK).free
    if free < required:
        die(
            f"{UDISK} has {free / 1024 / 1024:.1f} MB free; "
            f"need {(required) / 1024 / 1024:.1f} MB for installer staging"
        )


def download_sha256(url, dest, label, expected_sha256, quiet=False):
    if not expected_sha256:
        die(f"{label} has no expected SHA256 configured")

    def attempt():
        with urllib.request.urlopen(url) as response, open(dest, "wb") as out:
            total = int(response.headers.get("Content-Length", "0") or "0")
            downloaded = 0
            start = time.monotonic()
            show_eta = total >= 1024 * 1024
            sha256 = hashlib.sha256()
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                sha256.update(chunk)
                downloaded += len(chunk)
                if not quiet and total > 0:
                    pct = min(100, downloaded * 100 // total)
                    done = downloaded / 1024 / 1024
                    total_mb = total / 1024 / 1024
                    elapsed = max(time.monotonic() - start, 1e-6)
                    rate = downloaded / elapsed
                    line = (
                        f"\r\033[K{_indent}{pct:3d}%  {done:.1f}/{total_mb:.1f} MB  "
                        f"{rate / 1024 / 1024:.1f} MB/s"
                    )
                    if show_eta:
                        eta = (total - downloaded) / rate if rate > 0 else 0
                        line += f"  ETA {_fmt(eta)}"
                    print(line, end="", flush=True)

            if not quiet:
                if total > 0:
                    elapsed = max(time.monotonic() - start, 1e-6)
                    rate = downloaded / elapsed if downloaded else 0
                    done = downloaded / 1024 / 1024
                    total_mb = total / 1024 / 1024
                    line = (
                        f"\r\033[K{_indent}100%  {done:.1f}/{total_mb:.1f} MB  "
                        f"{rate / 1024 / 1024:.1f} MB/s"
                    )
                    if show_eta:
                        line += "  ETA 0.0s"
                    print(line, flush=True)
                else:
                    log(f"downloaded {label}")

        actual_sha256 = sha256.hexdigest()
        if actual_sha256 != expected_sha256:
            raise ValueError(
                f"{label} checksum mismatch "
                f"(expected {expected_sha256}, got {actual_sha256})"
            )

    try:
        retry_network(f"downloading {label}", attempt)
    except Exception as exc:
        try:
            os.remove(dest)
        except OSError:
            pass
        die(f"failed to download {label}: {exc}")


def download_release_file(release_files, name, dest, quiet=False):
    info = release_files[name]
    download_sha256(info["url"], dest, RELEASE_FILES[name], info["sha256"], quiet=quiet)


def _fsync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def flash_kernel_slot(image_path, slot):
    size = os.path.getsize(image_path)
    if size > KERNEL_SLOT_SIZE:
        die(f"kernel image is {size} bytes; exceeds {KERNEL_SLOT_SIZE}-byte limit")
    offset = slot * KERNEL_SLOT_SIZE
    with open(image_path, "rb") as fin, open(RV_DATA_DEV, "r+b") as fout:
        fout.seek(offset)
        written = 0
        while True:
            chunk = fin.read(1024 * 1024)
            if not chunk:
                break
            fout.write(chunk)
            written += len(chunk)
        if written != size:
            die(f"short write to {RV_DATA_DEV}: {written} != {size}")
        fout.flush()
        os.fsync(fout.fileno())


def choose_install_slot(fresh):
    """Install into the inactive custom slot on reinstalls so an interruption leaves the prior slot intact."""
    if fresh:
        return 0
    state_path = os.path.join(IMAGES_DIR, "active_slot")
    try:
        with open(state_path, encoding="utf-8") as f:
            raw = f.read().strip()
        if raw in ("0", "1"):
            return 1 - int(raw)
    except OSError:
        pass
    return 0


def install_rootfs_image(src_path, slot):
    slot_dir = os.path.join(IMAGES_DIR, str(slot))
    os.makedirs(slot_dir, exist_ok=True)
    dest = os.path.join(slot_dir, "rootfs.sqsh")
    with open(src_path, "rb") as f:
        os.fsync(f.fileno())
    os.replace(src_path, dest)
    _fsync_dir(slot_dir)


def write_slot_metadata(state_path, value):
    directory = os.path.dirname(state_path)
    os.makedirs(directory, exist_ok=True)
    state_tmp = state_path + ".tmp"
    with open(state_tmp, "w", encoding="utf-8") as f:
        f.write(f"{value}\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(state_tmp, state_path)
    _fsync_dir(directory)


def write_active_slot(slot):
    write_slot_metadata(os.path.join(IMAGES_DIR, "active_slot"), slot)


def _strip_wifi_comment(line):
    # wpa_supplicant drops "#" comments that are not inside double quotes.
    quoted = False
    for i, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == "#" and not quoted:
            return line[:i]
    return line


def parse_wifi_networks(text):
    networks = []
    block = None
    for raw in text.splitlines():
        line = _strip_wifi_comment(raw).strip()
        if not line:
            continue
        if block is None:
            if line.replace(" ", "") == "network={":
                block = {}
            continue
        if line == "}":
            networks.append(block)
            block = None
            continue
        key, sep, value = line.partition("=")
        if sep:
            block[key.strip()] = value.strip()
    return networks


def custom_wifi_network(network):
    """Return the settings Jacobean's firmware can use, or None to skip the network."""
    if "ssid" not in network or network.get("disabled") == "1":
        return None
    if any(key.startswith("wep_key") for key in network):
        return None
    key_mgmt = [m for m in network.get("key_mgmt", "WPA-PSK").split() if m in WIFI_KEY_MGMT]
    if not key_mgmt:
        return None
    if "NONE" not in key_mgmt and "psk" not in network and "sae_password" not in network:
        return None
    network = {**network, "key_mgmt": " ".join(key_mgmt)}
    return {key: network[key] for key in WIFI_NETWORK_KEYS if key in network}


def render_wifi_conf(networks):
    lines = [CUSTOM_WIFI_HEADER]
    for network in networks:
        lines.append("\nnetwork={\n")
        lines.extend(f"\t{key}={value}\n" for key, value in network.items())
        lines.append("}\n")
    return "".join(lines)


def custom_wifi_configured():
    if not os.path.isfile(CUSTOM_WIFI_CONF):
        return False
    with open(CUSTOM_WIFI_CONF, encoding="utf-8", errors="replace") as f:
        return bool(parse_wifi_networks(f.read()))


def copy_stock_wifi():
    if custom_wifi_configured():
        ok("Keeping existing Wi-Fi settings")
        return
    stock_networks = []
    if os.path.isfile(STOCK_WIFI_CONF):
        with open(STOCK_WIFI_CONF, encoding="utf-8", errors="replace") as f:
            stock_networks = parse_wifi_networks(f.read())
    if not stock_networks:
        log("no Wi-Fi saved in Creality firmware (set up from printer screen later)")
        return
    networks = [converted for converted in map(custom_wifi_network, stock_networks) if converted]
    if not networks:
        log_warn("Creality Wi-Fi uses an unsupported type (set up from printer screen later)")
        return

    os.makedirs(os.path.dirname(CUSTOM_WIFI_CONF), mode=0o755, exist_ok=True)
    tmp = CUSTOM_WIFI_CONF + ".install"
    if os.path.lexists(tmp):
        os.remove(tmp)
    # Created 0600 up front: it holds Wi-Fi passwords.
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(render_wifi_conf(networks))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, CUSTOM_WIFI_CONF)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    subprocess.run(["sync"], check=True)
    names = ", ".join(network["ssid"] for network in networks)
    ok(f"Wi-Fi copied ({names})")


def install_swap(script_path):
    shutil.copy2(script_path, SWAP_INSTALL_PATH)
    os.chmod(SWAP_INSTALL_PATH, 0o755)
    subprocess.run(["sync"], check=True)


def _safe_extract_zip(archive_path, dest_dir, label):
    """Extract a zip, keeping the Unix file modes zipfile would drop."""
    dest_dir = os.path.abspath(dest_dir)
    os.makedirs(dest_dir, exist_ok=True)
    with zipfile.ZipFile(archive_path) as zf:
        for info in zf.infolist():
            target = os.path.abspath(os.path.join(dest_dir, info.filename))
            if os.path.commonpath([dest_dir, target]) != dest_dir:
                die(f"{label} archive contains unsafe path {info.filename!r}")
            mode = info.external_attr >> 16
            if mode and not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                die(f"{label} archive contains unsupported entry {info.filename!r}")
        for info in zf.infolist():
            path = zf.extract(info, dest_dir)
            mode = (info.external_attr >> 16) & 0o777
            if mode and not info.is_dir():
                os.chmod(path, mode)


def _release_dir_from_extract(extract_dir):
    entries = [
        name for name in os.listdir(extract_dir)
        if name not in {".DS_Store", "__MACOSX"}
    ]
    if len(entries) == 1:
        candidate = os.path.join(extract_dir, entries[0])
        if os.path.isdir(candidate):
            return candidate
    return extract_dir


def _validate_helix_release(release_dir):
    required = [
        os.path.join(release_dir, "bin", "helix-screen"),
        os.path.join(release_dir, "bin", "helix-launcher.sh"),
    ]
    for path in required:
        if not os.path.isfile(path):
            die(f"HelixScreen archive is missing {path[len(release_dir) + 1:]}")
        if not os.access(path, os.X_OK):
            die(f"HelixScreen archive entry is not executable: {path}")


def _copy_path(src, dest):
    if os.path.isdir(src) and not os.path.islink(src):
        shutil.copytree(src, dest, symlinks=True, dirs_exist_ok=True)
    else:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        # HelixScreen's updater links its settings into printer_data, and copy2
        # cannot write a link over the release's own file.
        if os.path.islink(src) and os.path.lexists(dest):
            _remove_path(dest)
        shutil.copy2(src, dest, follow_symlinks=False)


def _preserve_existing_helix_state(existing_dir, new_dir):
    if not os.path.isdir(existing_dir):
        return

    release_top_level = set(os.listdir(new_dir))
    for name in sorted(os.listdir(existing_dir)):
        src = os.path.join(existing_dir, name)
        dest = os.path.join(new_dir, name)
        if name in HELIX_PRESERVE_TOP_LEVEL or name not in release_top_level:
            _copy_path(src, dest)

    existing_config = os.path.join(existing_dir, "config")
    new_config = os.path.join(new_dir, "config")
    if os.path.isdir(existing_config):
        os.makedirs(new_config, exist_ok=True)
        for name in sorted(os.listdir(existing_config)):
            src = os.path.join(existing_config, name)
            dest = os.path.join(new_config, name)
            _copy_path(src, dest)


def _helix_version_key(version):
    """(1, 0, 3) for "v1.0.3"; a pre-release like "v1.1.0-beta.4" counts as 1.1.0."""
    match = re.match(r"v?(\d+)\.(\d+)\.(\d+)", version or "")
    return tuple(map(int, match.groups())) if match else None


def installed_helix_version():
    """The custom slot's HelixScreen version, or None if it cannot be read."""
    try:
        with open(os.path.join(CUSTOM_HELIX_DIR, "release_info.json"), encoding="utf-8") as f:
            version = json.load(f).get("version")
    except (OSError, ValueError, AttributeError):
        return None
    return version if isinstance(version, str) else None


def helix_is_current(installed):
    """True when the installed HelixScreen is the pinned version or newer."""
    key = _helix_version_key(installed)
    return key is not None and key >= _helix_version_key(HELIX_VERSION)


def seed_custom_helix_archive(archive_path):
    extract_dir = os.path.join(STAGING_DIR, "helixscreen-extract")
    new_dir = os.path.join(CUSTOM_SLOT_DIR, ".helixscreen.new")
    old_dir = os.path.join(CUSTOM_SLOT_DIR, ".helixscreen.old")

    if not os.path.exists(CUSTOM_HELIX_DIR) and os.path.exists(old_dir):
        os.replace(old_dir, CUSTOM_HELIX_DIR)

    for path in (extract_dir, new_dir, old_dir):
        if os.path.exists(path):
            shutil.rmtree(path, ignore_errors=True)

    _safe_extract_zip(archive_path, extract_dir, "HelixScreen")
    release_dir = _release_dir_from_extract(extract_dir)
    _validate_helix_release(release_dir)

    os.makedirs(CUSTOM_SLOT_DIR, exist_ok=True)
    os.replace(release_dir, new_dir)
    _preserve_existing_helix_state(CUSTOM_HELIX_DIR, new_dir)

    try:
        if os.path.exists(CUSTOM_HELIX_DIR):
            os.replace(CUSTOM_HELIX_DIR, old_dir)
        os.replace(new_dir, CUSTOM_HELIX_DIR)
    except OSError:
        if os.path.exists(CUSTOM_HELIX_DIR):
            shutil.rmtree(CUSTOM_HELIX_DIR, ignore_errors=True)
        if os.path.exists(old_dir):
            os.replace(old_dir, CUSTOM_HELIX_DIR)
        raise
    finally:
        shutil.rmtree(extract_dir, ignore_errors=True)
        shutil.rmtree(new_dir, ignore_errors=True)

    shutil.rmtree(old_dir, ignore_errors=True)
    subprocess.run(["sync"], check=True)


def previous_install_found():
    return (
        os.path.lexists(CUSTOM_SLOT_DIR)
        or os.path.lexists(IMAGES_DIR)
        or os.path.lexists(CUSTOM_OVERLAY_DIR)
    )


def previous_bootstrap_paths():
    return [
        name for name in BOOTSTRAP_MANAGED_PATHS
        if os.path.lexists(os.path.join(CUSTOM_SLOT_DIR, name))
    ]


def _remove_path(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        os.remove(path)


def _wipe(paths):
    for path in paths:
        if not os.path.lexists(path):
            continue
        log(f"removing {path}")
        try:
            _remove_path(path)
        except OSError as exc:
            die(f"could not remove {path}: {exc}. Rerun the installer to try again.")
    subprocess.run(["sync"], check=True)


def wipe_previous_install():
    _wipe((CUSTOM_SLOT_DIR, IMAGES_DIR, CUSTOM_OVERLAY_DIR))


def reset_system_files():
    _wipe((CUSTOM_OVERLAY_DIR,))


def stale_helix_units():
    """HelixScreen unit files an earlier bootstrap copied over the image's ones."""
    unit_dir = os.path.join(CUSTOM_OVERLAY_DIR, "upper", "etc", "systemd", "system")
    names = (
        "helixscreen.service",
        "helixscreen.service.d",
        "helixscreen-update.service",
        "helixscreen-update.path",
    )
    return [path for path in (os.path.join(unit_dir, name) for name in names) if os.path.lexists(path)]


def cleanup_stale_install_state():
    # Clear any copied-up bootstrap/swap so the new image's versions take over,
    # remove obsolete HelixScreen units copied by older bootstrap versions, and
    # drop stale pre-dedicated-slot custom/env.bin if present.
    paths = [
        os.path.join(CUSTOM_OVERLAY_DIR, "upper", "usr", "bin", "bootstrap"),
        os.path.join(CUSTOM_OVERLAY_DIR, "upper", "usr", "bin", "swap"),
        os.path.join(CUSTOM_OVERLAY_DIR, "upper", "usr", "bin", "__pycache__"),
        os.path.join(CUSTOM_SLOT_DIR, "env.bin"),
        *stale_helix_units(),
    ]
    for path in paths:
        if os.path.lexists(path):
            _remove_path(path)
    os.makedirs(CUSTOM_SLOT_DIR, exist_ok=True)


def run_swap():
    # Show swap's output as it runs; keep the end of it for failure telemetry.
    tail = collections.deque(maxlen=SWAP_OUTPUT_LINES)
    proc = subprocess.Popen(
        [SWAP_INSTALL_PATH, "--no-reboot", "--yes", "--nested"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        text=True,
        errors="replace",
    )
    for line in proc.stdout:
        print(line, end="", flush=True)
        tail.append(ANSI_ESCAPE.sub("", line).rstrip())
    if proc.wait() != 0:
        die("swap failed; see the error above", output="\n".join(tail))


def _ask(prompt):
    """Return the lowercased answer, or None when input is closed."""
    try:
        return input(f"\n  \033[36m›\033[0m {prompt}").strip().lower()
    except EOFError:
        return None


MODE_INSTALL = "install"
MODE_KEEP = "keep"
MODE_RESET = "reset"
MODE_FRESH = "fresh"
MENU = (
    ("1", "Reinstall, keep my setup", MODE_KEEP),
    ("2", "Reinstall, reset system files", MODE_RESET),
    ("3", "Fresh install", MODE_FRESH),
    ("4", "Cancel", None),
)


def show_menu():
    print()
    log("Jacobean's firmware is already installed.")
    print()
    for number, label, _ in MENU:
        log(f"  \033[1;36m{number}\033[0m  {label}")


def choose_reinstall_mode():
    choices = {number: mode for number, _, mode in MENU}
    while True:
        answer = _ask(f"Choose 1-{len(MENU)}: ")
        if answer is None or (answer in choices and choices[answer] is None):
            die("install cancelled")
        if answer in choices:
            return choices[answer]
        log_warn(f"Enter a number from 1 to {len(MENU)}.")


def confirm_reset_system_files():
    print()
    log("\033[1;31mThis deletes every change made to the system files of Jacobean's firmware.\033[0m")
    log("Kalico, Moonraker, your printer config and print files are kept.")
    if _ask("Reset system files? [Y/n]: ") not in {"", "y", "yes"}:
        die("install cancelled")


def confirm_fresh_install():
    print()
    log("\033[1;31mThis deletes everything on Jacobean's firmware.\033[0m Nothing is backed up.")
    if _ask("Type erase to continue: ") != "erase":
        die("install cancelled")


def confirm_install():
    """Confirm the install and return the MODE_* to install with."""
    firmware_version = read_fw_env("version") or "unknown"
    log_status("Creality", f"{firmware_version} (kept untouched; run `swap` anytime to switch back)")

    found = previous_install_found()
    fresh_flag = "--fresh" in sys.argv[1:]
    if not found:
        if fresh_flag:
            print()
            log("No earlier install found; --fresh has nothing to erase.")
        if _ask("Install Jacobean's firmware? [Y/n]: ") not in {"", "y", "yes"}:
            die("install cancelled")
        return MODE_INSTALL

    if fresh_flag:
        mode = MODE_FRESH
    else:
        show_menu()
        mode = choose_reinstall_mode()
    if mode == MODE_FRESH:
        confirm_fresh_install()
    elif mode == MODE_RESET:
        confirm_reset_system_files()
    return mode


def local_ip():
    """The address the printer uses on its network, or None when offline."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("192.0.2.1", 9))  # picks a route; UDP sends nothing
            return sock.getsockname()[0]
        except OSError:
            return None


def shutdown_device():
    subprocess.run(["sync"], check=True)
    subprocess.run(["poweroff"], check=True)


def main():
    global _current_step
    header("Jacobean's K2 Firmware Installer")

    ignore_sighup()
    check_root()
    check_stock()
    check_udisk()
    active_slot = get_active_stock_slot()
    check_boot_contract(active_slot)
    check_rv_data()
    _telemetry_context.update({"active_slot": active_slot, "target_slot": "rv_data"})
    release_tag, release_label, release_files = fetch_release()
    _telemetry_context["release"] = release_tag
    check_model(release_label)

    mode = confirm_install()
    fresh = mode == MODE_FRESH
    kept_setup = [] if fresh else previous_bootstrap_paths()
    installed_helix = None if fresh else installed_helix_version()
    seed_helix = not helix_is_current(installed_helix)
    send_telemetry("install_started")

    with install_lock():
        check_boot_contract(active_slot)
        prepare_staging_dir()
        check_staging_space(seed_helix, release_files)
        rootfs_path = os.path.join(STAGING_DIR, "rootfs.sqsh")
        kernel_path = os.path.join(STAGING_DIR, "kernel.img")
        swap_path = os.path.join(STAGING_DIR, "swap")
        helix_path = os.path.join(STAGING_DIR, HELIX_ARCHIVE)

        try:
            with step("Downloading root file system", "Root file system downloaded"):
                download_release_file(release_files, "rootfs.sqsh", rootfs_path)
            with step("Downloading kernel", "Kernel downloaded"):
                download_release_file(release_files, "kernel.img", kernel_path)
            _current_step = "Downloading swap utility"
            download_release_file(release_files, "swap", swap_path, quiet=True)
            if seed_helix:
                with step("Downloading HelixScreen", "HelixScreen downloaded"):
                    download_sha256(HELIX_URL, helix_path, "HelixScreen", HELIX_SHA256)
            else:
                print()
                ok(f"HelixScreen {installed_helix} already installed, skipping")

            if fresh:
                with step("Erasing earlier install", "Earlier install erased"):
                    wipe_previous_install()

            target_slot = choose_install_slot(fresh)

            if seed_helix:
                with step("Installing HelixScreen", f"HelixScreen {HELIX_VERSION} installed"):
                    seed_custom_helix_archive(helix_path)

            print()
            _current_step = "Installing firmware"
            install_rootfs_image(rootfs_path, slot=target_slot)
            flash_kernel_slot(kernel_path, slot=target_slot)
            write_slot_metadata(os.path.join(IMAGES_DIR, str(target_slot), "release"), release_label)
            # After both images verify, so a failed install never wipes system changes.
            if mode == MODE_RESET:
                _current_step = "Resetting system files"
                reset_system_files()
            cleanup_stale_install_state()
            write_active_slot(target_slot)
            install_swap(swap_path)
            ok("Firmware installed")
            if mode == MODE_RESET:
                ok("System files reset")

            _current_step = "Copying Wi-Fi settings"
            try:
                copy_stock_wifi()
            except Exception as exc:
                log_warn(f"could not copy Wi-Fi settings ({exc}); set up Wi-Fi from the printer screen")

            _current_step = "Swapping to Jacobean's firmware"
            run_swap()
            ok("Switched boot to Jacobean's firmware")
        finally:
            shutil.rmtree(STAGING_DIR, ignore_errors=True)

    success("Install complete")
    send_telemetry("install_success", step="complete")
    if kept_setup:
        log("Hard power cycle your printer. Your earlier setup comes back after the restart.")
        log("If it worked before this reinstall, there is nothing else to run.")
        log("If 'bootstrap' never finished on it, run 'bootstrap --replace'.")
    else:
        address = f"http://{local_ip() or 'PRINTER_IP'}"
        log(f"Hard power cycle your printer, then open {address} in a browser to finish setup.")
        log("If it doesn't open, check the printer's IP address on its screen or your router.")
    shutdown_device()


if __name__ == "__main__":
    try:
        main()
    except SystemExit as exc:
        if exc.code not in (None, 0):
            send_failure_telemetry(error_kind="system_exit", message=str(exc.code))
        raise
    except Exception as exc:
        send_failure_telemetry(
            error_kind="exception",
            exception_type=type(exc).__name__,
            message=str(exc),
            traceback=traceback.format_exc(),
        )
        raise
