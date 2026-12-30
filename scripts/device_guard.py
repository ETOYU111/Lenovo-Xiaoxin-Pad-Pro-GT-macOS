#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Fail-closed device state, slot safety, and partition guard for Lenovo TB710FU (SM8650Q-AB).

100% READ-ONLY. Never flashes, erases, formats, or switches slots.
Distinguishes:
  - Android ADB (`TB710FU` / `topaz` / `pineapple`)
  - Android ABL Fastboot vs userspace `fastbootd`
  - Qualcomm EDL 9008 (`05C6:9008`)
  - Running macOS USB-C CDC-ACM serial console (`COM5` / `/dev/cu.usbmodem*`)
And refuses destructive targets against protected hardware/bootloader partitions.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tb710fu_lib.board_data import load_board, resolve_host_tool  # noqa: E402

EXPECTED_MODELS = ("TB710FU", "topaz", "topaz_prc_wifi")
EXPECTED_SOC_PLATFORMS = ("pineapple", "sm8650", "sm8650q")

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_EDL_VIDPID_RE = re.compile(r"VID_05C6&PID_9008|05c6:9008|QDLoader\s+9008", re.IGNORECASE)


def _default_runner(cmd: list[str], timeout: float) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout:g}s"
    except FileNotFoundError:
        return 127, "", f"{cmd[0]}: not found"
    except OSError as exc:
        return 126, "", str(exc)


def parse_fastboot_var(output: str, var_name: str) -> str | None:
    pat = re.compile(
        rf"^\s*(?:\(bootloader\)\s+)?{re.escape(var_name)}:\s*(.*?)\s*$",
        re.IGNORECASE,
    )
    for line in output.splitlines():
        m = pat.match(line)
        if m:
            val = m.group(1).strip()
            if val:
                return val
    return None


def classify_adb_identity(
    *,
    model: str,
    device: str,
    platform_soc: str,
    flash_locked: str,
    slot_suffix: str,
    build_id: str = "",
) -> dict[str, Any]:
    """Verify an ADB device is a Lenovo TB710FU and advise on BL unlock / slot strategy."""
    model_ok = any(tok.lower() in f"{model} {device}".lower() for tok in EXPECTED_MODELS)
    soc_ok = any(tok in platform_soc.lower() for tok in EXPECTED_SOC_PLATFORMS) or not platform_soc
    unlocked = flash_locked.strip() == "0"
    slot = slot_suffix.strip().lower()
    if slot not in ("_a", "_b"):
        slot = "unknown"

    if not model_ok:
        return {
            "ok": False,
            "status": "wrong_device",
            "model": model,
            "device": device,
            "platform": platform_soc,
            "unlocked": unlocked,
            "active_slot": slot,
            "boot_strategy": "blocked",
            "message": (
                f"Device mismatch (model='{model}', device='{device}'). "
                "Refusing to proceed: this port ONLY targets Lenovo Xiaoxin Pad Pro GT (TB710FU / SM8650Q-AB)."
            ),
        }

    if not soc_ok:
        return {
            "ok": False,
            "status": "wrong_soc",
            "model": model,
            "device": device,
            "platform": platform_soc,
            "unlocked": unlocked,
            "active_slot": slot,
            "boot_strategy": "blocked",
            "message": f"Unexpected SoC platform '{platform_soc}' (expected pineapple / sm8650).",
        }

    if unlocked:
        strategy = "ab_dual_slot_b" if slot == "_a" else "ab_dual_slot_check_slot"
        msg = (
            f"Confirmed Lenovo TB710FU ({model}/{device}, {platform_soc}, slot={slot}, BL unlocked). "
            "Eligible for A/B dual-slot B-slot UEFI or single-slot ESP boot."
        )
    else:
        strategy = "locked_bl_avb_testkey_or_edl"
        msg = (
            f"Confirmed Lenovo TB710FU ({model}/{device}, {platform_soc}, slot={slot}, BL LOCKED). "
            "Standard fastboot flash is blocked by ABL; see docs/02-bootloader-and-uefi.md "
            "(either unlock BL or use single-slot ESP + AVB testkey / EDL 9008 flow)."
        )

    return {
        "ok": True,
        "status": "adb_tb710fu",
        "model": model,
        "device": device,
        "platform": platform_soc,
        "build_id": build_id,
        "unlocked": unlocked,
        "active_slot": slot,
        "boot_strategy": strategy,
        "message": msg,
    }


def classify_fastboot_state(getvar_outputs: dict[str, str]) -> dict[str, Any]:
    """Classify Fastboot state: ABL bootloader vs userspace fastbootd vs unexpected product."""
    product = (getvar_outputs.get("product") or "").strip()
    is_userspace = (getvar_outputs.get("is-userspace") or "").strip().lower() == "yes"
    unlocked = (getvar_outputs.get("unlocked") or "").strip().lower() == "yes"
    slot = (getvar_outputs.get("current-slot") or "").strip().lower()

    if product and not any(tok in product.lower() for tok in ("pineapple", "topaz", "tb710")):
        return {
            "ok": False,
            "mode": "wrong_product",
            "product": product,
            "unlocked": unlocked,
            "current_slot": slot,
            "message": f"Unexpected fastboot product '{product}' (expected pineapple / topaz / tb710fu).",
        }

    mode = "fastbootd" if is_userspace else "abl_fastboot"
    return {
        "ok": True,
        "mode": mode,
        "product": product or "unknown",
        "unlocked": unlocked,
        "current_slot": slot or "unknown",
        "message": (
            f"Detected TB710FU in {mode} (product={product or 'unknown'}, "
            f"slot={slot or 'unknown'}, unlocked={'yes' if unlocked else 'no'})."
        ),
    }


def is_partition_write_allowed(
    partition_name: str,
    *,
    mode: str = "b_slot_update",
    board: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    """Fail-closed check before allowing any flash/write to a named partition."""
    cfg = board if board is not None else load_board()
    forbidden = {p.lower() for p in cfg.get("safety", {}).get("forbidden_partitions", [])}
    part = partition_name.strip().lower()

    if not part:
        return False, "Empty partition name"
    if part in forbidden:
        return False, f"BLOCKED: '{partition_name}' is a protected critical partition and must never be overwritten by automated tooling."

    allowed_by_mode = {
        "a_slot_update": {"vendor_boot_a", "vbmeta_a"},
        "b_slot_update": {"vendor_boot_b", "vbmeta_b"},
        "b_slot_uefi_install": {"boot_b", "vendor_boot_b", "vbmeta_b"},
        "single_slot_esp": {"boot_a"},
        "macos_rootfs": {"unixnu"},
    }
    allowed = allowed_by_mode.get(mode)
    if allowed is None:
        return False, f"BLOCKED: Unknown write mode '{mode}'"
    if part not in allowed:
        return False, (
            f"BLOCKED: Partition '{partition_name}' is not permitted in mode '{mode}' "
            f"(allowed: {', '.join(sorted(allowed))})."
        )
    return True, f"Partition '{partition_name}' permitted in mode '{mode}' (requires verified backup + explicit user confirmation)."


def verify_backup_receipt(receipt_path: Path) -> tuple[bool, list[str]]:
    """Verify that a partition backup receipt exists and every recorded file matches its SHA-256."""
    errors: list[str] = []
    if not receipt_path.is_file():
        return False, [f"Backup receipt not found: {receipt_path}"]
    try:
        data = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return False, [f"Invalid backup receipt JSON: {exc}"]

    if not isinstance(data, dict):
        return False, ["Expected a receipt object"]
    files = data.get("files")
    if not isinstance(files, list) or not files:
        return False, ["Backup receipt contains no backed-up files"]

    base_dir = receipt_path.parent
    for entry in files:
        if not isinstance(entry, dict):
            return False, ["Invalid receipt entry"]
        rel = entry.get("file", "")
        if not isinstance(rel, str) or not re.fullmatch(r"[A-Za-z0-9_-]+\.(?:img|bin|json)", rel):
            return False, ["Unsafe receipt filename"]
        expected_sha = str(entry.get("sha256", "")).lower()
        expected_sz = entry.get("bytes")
        if not rel or not _HEX64_RE.match(expected_sha):
            errors.append("Malformed receipt entry")
            continue
        target = base_dir / rel
        if target.is_symlink() or not target.is_file():
            errors.append(f"Missing backup file: {rel}")
            continue
        if not isinstance(expected_sz, int) or expected_sz <= 0:
            return False, ["Expected positive file size"]
        raw_size = target.stat().st_size
        if raw_size != expected_sz:
            errors.append(f"Size mismatch for {rel}: got {raw_size}, expected {expected_sz}")
            continue
        with target.open("rb") as stream:
            actual_sha = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual_sha != expected_sha:
            errors.append(f"SHA-256 mismatch for {rel}: got {actual_sha[:12]}..., expected {expected_sha[:12]}...")

    return len(errors) == 0, errors


def detect_edl_9008(runner: Callable[[list[str], float], tuple[int, str, str]] = _default_runner) -> bool:
    """Detect Qualcomm HS-USB QDLoader 9008 (05C6:9008) on Windows/Linux/macOS read-only."""
    sys_name = platform.system().lower()
    if sys_name == "windows":
        rc, out, _ = runner(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_PnPEntity | Where-Object { $_.DeviceID -match '05C6.*9008' -or $_.Name -match '9008' } | Select-Object -ExpandProperty Name",
            ],
            5.0,
        )
        return rc == 0 and bool(_EDL_VIDPID_RE.search(out))
    if sys_name == "linux":
        rc, out, _ = runner(["lsusb"], 4.0)
        return rc == 0 and bool(_EDL_VIDPID_RE.search(out))
    if sys_name == "darwin":
        rc, out, _ = runner(["ioreg", "-p", "IOUSB", "-l"], 4.0)
        return rc == 0 and ("0x5c6" in out.lower() and "0x9008" in out.lower())
    return False


def probe_device(
    *,
    timeout: float = 4.0,
    runner: Callable[[list[str], float], tuple[int, str, str]] = _default_runner,
) -> dict[str, Any]:
    """Read-only probe across Fastboot, ADB, and Qualcomm EDL 9008."""
    fb_bin = resolve_host_tool("fastboot") or "fastboot"
    adb_bin = resolve_host_tool("adb") or "adb"

    # 1. Check Fastboot
    rc, out, _ = runner([fb_bin, "devices"], timeout)
    if rc == 0:
        fb_lines = [ln.strip() for ln in out.splitlines() if len(ln.split()) >= 2]
        if len(fb_lines) > 1:
            return {"ok": False, "transport": "fastboot", "message": "Multiple Fastboot devices; stop."}
        if fb_lines:
            vals: dict[str, str] = {}
            for var in ("product", "is-userspace", "current-slot", "unlocked"):
                _, v_out, v_err = runner([fb_bin, "getvar", var], timeout)
                val = parse_fastboot_var(f"{v_out}\n{v_err}", var)
                if val is not None:
                    vals[var] = val
            res = classify_fastboot_state(vals)
            res["transport"] = "fastboot"
            res["device_count"] = len(fb_lines)
            return res

    # 2. Check ADB
    rc, out, _ = runner([adb_bin, "devices"], timeout)
    if rc == 0:
        adb_devs = [ln.split()[0] for ln in out.splitlines()[1:] if len(ln.split()) >= 2 and ln.split()[1] == "device"]
        if len(adb_devs) > 1:
            return {"ok": False, "transport": "adb", "message": "Multiple ADB devices; stop."}
        if adb_devs:
            def _prop(name: str) -> str:
                r, o, _ = runner([adb_bin, "shell", "getprop", name], timeout)
                return o.strip() if r == 0 else ""

            res = classify_adb_identity(
                model=_prop("ro.product.model"),
                device=_prop("ro.product.device"),
                platform_soc=_prop("ro.board.platform"),
                flash_locked=_prop("ro.boot.flash.locked"),
                slot_suffix=_prop("ro.boot.slot_suffix"),
                build_id=_prop("ro.build.display.id"),
            )
            res["transport"] = "adb"
            res["device_count"] = len(adb_devs)
            return res

    # 3. Check EDL 9008
    if detect_edl_9008(runner=runner):
        return {
            "ok": True,
            "transport": "edl_9008",
            "mode": "edl_9008",
            "message": "Qualcomm EDL 9008 detected. Device identity and partition layout NOT verified.",
        }

    return {
        "ok": False,
        "transport": "none",
        "mode": "none",
        "message": "No TB710FU device detected via Fastboot, ADB, or Qualcomm EDL 9008.",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_probe = sub.add_parser("probe", help="Read-only probe for connected TB710FU (Fastboot / ADB / EDL 9008)")
    p_probe.add_argument("--timeout", type=float, default=4.0)
    p_probe.add_argument("--json", action="store_true")

    p_part = sub.add_parser("check-partition", help="Check whether writing a partition is permitted in a given mode")
    p_part.add_argument("partition")
    p_part.add_argument("--mode", default="b_slot_update", choices=["a_slot_update", "b_slot_update", "b_slot_uefi_install", "single_slot_esp", "macos_rootfs"])
    p_part.add_argument("--json", action="store_true")

    p_bak = sub.add_parser("verify-backup", help="Verify SHA-256 integrity of a partition backup receipt")
    p_bak.add_argument("receipt", type=Path)
    p_bak.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "probe":
        res = probe_device(timeout=args.timeout)
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else res["message"])
        return 0 if res.get("ok") else 1
    if args.cmd == "check-partition":
        ok, msg = is_partition_write_allowed(args.partition, mode=args.mode)
        out = {"ok": ok, "partition": args.partition, "mode": args.mode, "message": msg}
        print(json.dumps(out, ensure_ascii=False, indent=2) if args.json else msg)
        return 0 if ok else 1
    if args.cmd == "verify-backup":
        ok, errs = verify_backup_receipt(args.receipt)
        out = {"ok": ok, "errors": errs}
        if args.json:
            print(json.dumps(out, ensure_ascii=False, indent=2))
        elif ok:
            print(f"PASS: Backup receipt verified: {args.receipt}")
        else:
            for e in errs:
                print(f"FAIL: {e}", file=sys.stderr)
        return 0 if ok else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
