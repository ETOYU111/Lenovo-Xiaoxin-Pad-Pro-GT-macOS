#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""100% Read-Only Prerequisite, Config, Memory-Map, and Device Readiness Checker for TB710FU.

Cross-platform (Windows / macOS / Linux). Never writes, flashes, erases, or modifies any device state.
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from device_guard import probe_device  # noqa: E402
from sku_profile import build_sku_bundle  # noqa: E402
from tb710fu_lib.board_data import (  # noqa: E402
    REPO_ROOT,
    list_sku_profiles,
    load_board,
    load_bootarg_registry,
    load_firmware_lock,
    load_upstream_lock,
    resolve_host_tool,
)
from tb710fu_lib.boot_args import validate_registry  # noqa: E402


def run_prereqs(*, probe_hw: bool = True, firmware_dir: Path | None = None) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def rec(level: str, area: str, msg: str) -> None:
        checks.append({"level": level, "area": area, "message": msg})

    # 1. Host environment & tools
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if sys.version_info >= (3, 11):
        rec("PASS", "host", f"Python {py_ver} on {platform.system()} ({platform.machine()})")
    else:
        rec("FAIL", "host", f"Python >= 3.11 required (found {py_ver})")

    for tool, required in (("git", True), ("adb", False), ("fastboot", False), ("zstd", False)):
        found = resolve_host_tool(tool)
        if found:
            rec("PASS", "tools", f"{tool} found")
        elif required:
            rec("FAIL", "tools", f"Missing required tool: {tool}")
        else:
            rec("WARN", "tools", f"Optional host tool not in PATH: {tool} (install Google Platform-Tools / zstd before flashing)")

    # 2. Board, pins, boot-arg registry
    try:
        board = load_board()
        lock = load_upstream_lock()
        reg = load_bootarg_registry()
        rec(
            "PASS",
            "config",
            f"Loaded {board['project']['model']} ({board['project']['soc']}, {lock['target']['os_profile']}, {len(lock['repos'])} pinned upstream repos)",
        )
        reg_errs = validate_registry(reg, board)
        if reg_errs:
            for e in reg_errs:
                rec("FAIL", "bootargs", e)
        else:
            rec("PASS", "bootargs", f"Boot-arg registry clean ({len(reg['bootarg'])} keys, 0 diagnostic leaks)")
    except Exception as exc:
        rec("FAIL", "config", f"Failed to parse board/lock/registry TOML: {exc}")

    # 3. Verify all built-in SKU memory maps & boot-arg budgets
    for sku_id in list_sku_profiles():
        parts = sku_id.replace("gb", "").split("-")
        ram_gib, storage_gib = int(parts[0]), int(parts[1])
        try:
            b = build_sku_bundle(ram_gib=ram_gib, storage_gib=storage_gib)
            mp = b["memory_proof"]
            ba = b["boot_args"]
            rec(
                "PASS",
                f"sku:{sku_id}",
                f"Memory proof {mp['checks_passed']}/{mp['checks_total']} OK; boot-args {ba['byte_length']}/{ba['limit_bytes']} B; "
                f"CPU default {b['cpu']['layout']} ({b['cpu']['core_count']} cores)",
            )
        except Exception as exc:
            rec("FAIL", f"sku:{sku_id}", str(exc))

    # 4. Local extracted vendor firmware check (if present)
    fw_root = firmware_dir or (REPO_ROOT / "local" / "firmware")
    fw_lock = load_firmware_lock()
    if fw_root.is_dir():
        missing_req: list[str] = []
        present_cnt = 0
        for item in fw_lock.get("firmware", []):
            p = fw_root / item["target_rel"]
            if p.is_file():
                present_cnt += 1
            elif item.get("required"):
                missing_req.append(item["target_rel"])
        if missing_req:
            rec("WARN", "firmware", f"local/firmware/ has {present_cnt} file(s); missing required: {', '.join(missing_req)}")
        else:
            rec("PASS", "firmware", f"All required local vendor firmware files present ({present_cnt} total)")
    else:
        rec("INFO", "firmware", "No local/firmware/ directory yet (extract from your own TB710FU with scripts/extract_vendor_fw.py)")

    # 5. Live hardware probe (read-only)
    hw_probe: dict[str, Any] | None = None
    if probe_hw:
        hw_probe = probe_device(timeout=3.0)
        if hw_probe.get("ok"):
            rec("PASS", "device", hw_probe["message"])
        elif hw_probe.get("transport") == "none":
            rec("INFO", "device", hw_probe["message"])
        else:
            rec("FAIL", "device", hw_probe["message"])

    counts = {lvl: sum(1 for c in checks if c["level"] == lvl) for lvl in ("PASS", "WARN", "FAIL", "INFO")}
    return {
        "ok": counts["FAIL"] == 0,
        "counts": counts,
        "checks": checks,
        "device": hw_probe,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-device", action="store_true", help="Skip live USB/ADB/Fastboot/EDL hardware probe")
    ap.add_argument("--firmware-dir", type=Path, default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    res = run_prereqs(probe_hw=not args.no_device, firmware_dir=args.firmware_dir)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print("=" * 74)
        print("  Lenovo Xiaoxin Pad Pro GT (TB710FU) macOS 27.3 — Read-Only Preflight")
        print("=" * 74)
        for item in res["checks"]:
            print(f"  [{item['level']:4s}] ({item['area']}) {item['message']}")
        c = res["counts"]
        print("-" * 74)
        print(f"  PASS: {c['PASS']}  |  WARN: {c['WARN']}  |  FAIL: {c['FAIL']}  |  INFO: {c['INFO']}")
        print("-" * 74)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
