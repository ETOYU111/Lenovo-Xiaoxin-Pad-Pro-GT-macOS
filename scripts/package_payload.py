#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Offline pre-flash payload verification gate for TB710FU macOS 27.3 images.

Checks all critical invariants BEFORE any payload is packed or flashed to the tablet:
  1. Mach-O 64-bit arm64e prelinked fileset header check (when --kernel is given).
  2. XNU PGSHIFT (16 KiB / 4 KiB) x DarwinBoot BLOCK_SIZE (32 MiB / 2 MiB) alignment compatibility.
  3. SKU memory-map mathematical proof (8 GiB or 12 GiB, zero overlap across 35 reserved regions).
  4. Boot-args length (< 1020 B), zero `text-fixup0=`, zero `data-reset=1`, 12 GiB `outside-bs=0` enforcement.
  5. Optional backup receipt SHA-256 verification before allowing flash readiness.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from device_guard import verify_backup_receipt  # noqa: E402
from sku_profile import build_sku_bundle  # noqa: E402
from tb710fu_lib.boot_layout import (  # noqa: E402
    ALIGN_2MIB,
    ALIGN_32MIB,
    inspect_macho_header,
    verify_boot_layout_compat,
)


def verify_payload_readiness(
    *,
    ram_gib: int,
    storage_gib: int,
    cpu_layout: str | None = None,
    page_size_kib: int = 16,
    darwinboot_align_mib: int = 32,
    native_cs_hash_cache: bool | None = None,
    kernel_path: Path | None = None,
    live_fdt: Path | None = None,
    backup_receipt: Path | None = None,
    enable_als: bool = False,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    pgshift = 14 if page_size_kib == 16 else 12 if page_size_kib == 4 else 0
    block_size = ALIGN_32MIB if darwinboot_align_mib == 32 else ALIGN_2MIB if darwinboot_align_mib == 2 else 0
    cs_cache = (page_size_kib == 4) if native_cs_hash_cache is None else native_cs_hash_cache

    layout_res = verify_boot_layout_compat(
        pgshift=pgshift,
        darwinboot_block_size=block_size,
        native_cs_hash_cache=cs_cache,
    )
    errors.extend(layout_res.errors)

    sku_bundle: dict[str, Any] | None = None
    try:
        sku_bundle = build_sku_bundle(
            ram_gib=ram_gib,
            storage_gib=storage_gib,
            cpu_layout=cpu_layout,
            live_fdt=live_fdt,
            enable_als=enable_als,
        )
    except (ValueError, FileNotFoundError) as exc:
        errors.append(f"SKU/Memory validation failed: {exc}")

    kernel_info: dict[str, Any] | None = None
    if kernel_path is not None:
        if not kernel_path.is_file():
            errors.append(f"Kernel binary not found: {kernel_path}")
        else:
            raw = kernel_path.read_bytes()
            try:
                kernel_info = inspect_macho_header(raw)
                kernel_info["bytes"] = len(raw)
                kernel_info["sha256"] = hashlib.sha256(raw).hexdigest()
                if not kernel_info["is_arm64e"]:
                    errors.append(f"Kernel is not arm64e (cputype={kernel_info['cputype']}, subtype={kernel_info['cpusubtype']})")
                if not kernel_info["is_prelinked_fileset"]:
                    warnings.append(
                        f"Kernel filetype is {kernel_info['filetype_name']}, NOT a prelinked MH_FILESET — cannot boot directly!"
                    )
            except ValueError as exc:
                errors.append(f"Invalid Mach-O kernel: {exc}")

    backup_ok: bool | None = None
    if backup_receipt is not None:
        b_ok, b_errs = verify_backup_receipt(backup_receipt)
        backup_ok = b_ok
        errors.extend(b_errs)

    return {
        "ok": len(errors) == 0,
        "ready_to_flash": False,  # Offline checks cannot establish device identity or authorize writes.
        "errors": errors,
        "warnings": warnings,
        "layout": {
            "pgshift": layout_res.pgshift,
            "page_bytes": layout_res.page_bytes,
            "darwinboot_block_size": layout_res.darwinboot_block_size,
            "native_cs_hash_cache": layout_res.native_cs_hash_cache,
            "notes": list(layout_res.notes),
        },
        "sku": sku_bundle,
        "kernel": kernel_info,
        "backup_verified": backup_ok,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ram-gib", type=int, required=True, choices=[8, 12])
    ap.add_argument("--storage-gib", type=int, required=True, choices=[128, 256])
    ap.add_argument("--cpu-layout", default=None)
    ap.add_argument("--page-size", type=int, default=16, choices=[4, 16])
    ap.add_argument("--darwinboot-align", type=int, default=32, choices=[2, 32])
    ap.add_argument("--cs-hash-cache", choices=["auto", "on", "off"], default="auto")
    ap.add_argument("--kernel", type=Path, default=None, help="Optional prelinked kernel.macho to verify")
    ap.add_argument("--live-fdt", type=Path, default=None, help="Optional live /sys/firmware/fdt binary")
    ap.add_argument("--backup-receipt", type=Path, default=None, help="Optional backup SHA256SUMS.json to verify")
    ap.add_argument("--als", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    cs_opt = None if args.cs_hash_cache == "auto" else (args.cs_hash_cache == "on")
    res = verify_payload_readiness(
        ram_gib=args.ram_gib,
        storage_gib=args.storage_gib,
        cpu_layout=args.cpu_layout,
        page_size_kib=args.page_size,
        darwinboot_align_mib=args.darwinboot_align,
        native_cs_hash_cache=cs_opt,
        kernel_path=args.kernel,
        live_fdt=args.live_fdt,
        backup_receipt=args.backup_receipt,
        enable_als=args.als,
    )
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if res["ok"] else "FAIL"
        print(f"[{status}] TB710FU Offline payload checks (ready_to_flash={res['ready_to_flash']})")
        for w in res["warnings"]:
            print(f"  WARN: {w}")
        for e in res["errors"]:
            print(f"  FAIL: {e}", file=sys.stderr)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
