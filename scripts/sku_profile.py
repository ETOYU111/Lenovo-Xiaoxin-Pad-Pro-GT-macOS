#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Generate & mathematically verify TB710FU SKU profiles (8/12 GiB RAM, 128/256 GiB UFS, 6-core MPIDR).

Solves the top 3 real-world TB710FU bring-up failure modes:
  1. Selecting the wrong 6-core MPIDR layout (0x100/0x200 vs 0x100/0x300 vs 0x100/0x500)
     -> parses live `/sys/firmware/fdt` when provided.
  2. Booting 12 GiB TB710FU without `outside-bs=0 outside-splash-tail=0`
     -> automatically injects and enforces both DarwinBoot flags while staying < 1020 B.
  3. Sizing the `unixnu` partition / `SHNGDATA` seed wrong for 128 GB vs 256 GB UFS models.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tb710fu_lib.board_data import (  # noqa: E402
    REPO_ROOT,
    list_sku_profiles,
    load_board,
    load_bootarg_registry,
    load_sku_profile,
)
from tb710fu_lib.boot_args import compose_boot_args  # noqa: E402
from tb710fu_lib.fdt_parser import KNOWN_TB710FU_CPU_LAYOUTS, inspect_tb710fu_fdt  # noqa: E402
from tb710fu_lib.memory_map import (  # noqa: E402
    GIB,
    max_data_seed_gib_for_partition,
    min_unixnu_bytes_for_data_seed,
    prove_tb710fu_memory_map,
)


def build_sku_bundle(
    *,
    ram_gib: int,
    storage_gib: int,
    cpu_layout: str | None = None,
    live_fdt: Path | None = None,
    enable_als: bool = False,
    data_gib: int | None = None,
    extra_args: list[str] | None = None,
) -> dict[str, Any]:
    """Build and prove a complete TB710FU SKU configuration bundle."""
    board = load_board()
    registry = load_bootarg_registry()
    fdt_info: dict[str, Any] | None = None

    if live_fdt is not None:
        fdt_info = inspect_tb710fu_fdt(live_fdt.read_bytes())
        if not fdt_info["cpu"]["matched"]:
            raise ValueError(
                f"Live FDT reported unrecognized CPU MPIDRs {fdt_info['cpu']['enabled_mpidrs']} "
                "(refusing to guess CPU affinity)."
            )
        if cpu_layout is None:
            cpu_layout = fdt_info["cpu"]["layout"]
        elif cpu_layout != fdt_info["cpu"]["layout"]:
            raise ValueError(
                f"Requested --cpu-layout {cpu_layout} conflicts with live FDT layout {fdt_info['cpu']['layout']}"
            )
        if fdt_info["detected_ram_gib"] is not None and fdt_info["detected_ram_gib"] != ram_gib:
            raise ValueError(
                f"Requested --ram-gib {ram_gib} conflicts with live FDT detected RAM {fdt_info['detected_ram_gib']} GiB"
            )

    profile = load_sku_profile(ram_gib=ram_gib, storage_gib=storage_gib)
    selected_layout = cpu_layout or profile["sku"]["default_cpu_layout"]
    if selected_layout not in KNOWN_TB710FU_CPU_LAYOUTS:
        raise ValueError(
            f"Unknown CPU layout '{selected_layout}'. Known: {', '.join(sorted(KNOWN_TB710FU_CPU_LAYOUTS))}"
        )

    mpidrs = KNOWN_TB710FU_CPU_LAYOUTS[selected_layout]
    composed_extra = list(extra_args or [])
    if enable_als:
        composed_extra.append("tb710fu-als=1")

    boot_args = compose_boot_args(
        board["boot"]["canonical_args"]["args"],
        extra=composed_extra,
        ram_gib=ram_gib,
        registry=registry,
    )

    mem_cfg = profile["memory"]
    outside_reserved = list(board["adt"]["outside_reserved"])
    proof = prove_tb710fu_memory_map(
        ram_gib=ram_gib,
        dram_base=int(mem_cfg["dram_base"]),
        dram_size=int(mem_cfg["dram_size"]),
        owned_memory_size=int(mem_cfg["owned_memory_size"]),
        excluded_slots=int(mem_cfg["owned_memory_excluded_ranges"]),
        outside_slots=int(mem_cfg["owned_memory_outside_ranges"]),
        outside_reserved=outside_reserved,
        boot_args_tokens=list(boot_args.tokens),
    )
    if not proof.ok:
        raise ValueError("Memory map proof failed:\n  - " + "\n  - ".join(proof.errors))

    storage_cfg = profile["storage"]
    selected_data_gib = data_gib if data_gib is not None else int(storage_cfg["recommended_data_seed_gib"])
    min_unixnu_bytes = min_unixnu_bytes_for_data_seed(selected_data_gib)
    rec_unixnu_gib = max(int(storage_cfg["recommended_unixnu_gib"]), (min_unixnu_bytes + GIB - 1) // GIB)

    adt_overrides = {
        "chip_id": board["adt"]["chip_id"],
        "model": board["adt"]["model"],
        "product_soc_name": board["adt"]["product_soc_name"],
        "artwork_display_gamut": board["adt"]["artwork_display_gamut"],
        "ideal_screen_colorspace": board["adt"]["ideal_screen_colorspace"],
        "partially_occluded_display": board["adt"]["partially_occluded_display"],
        "syscfg_v2_data": board["adt"]["syscfg_v2_data"],
        "dram_base": f"0x{int(mem_cfg['dram_base']):x}",
        "dram_size": f"0x{int(mem_cfg['dram_size']):x}",
        "owned_memory_size": f"0x{int(mem_cfg['owned_memory_size']):x}",
        "owned_memory_excluded_ranges": int(mem_cfg["owned_memory_excluded_ranges"]),
        "owned_memory_outside_ranges": int(mem_cfg["owned_memory_outside_ranges"]),
        "owned_memory_outside_reserved": outside_reserved,
        "cpu_layout": selected_layout,
        "timebase_frequency_hz": board["cpu"]["timebase_hz"],
        "enabled_mpidrs": [f"0x{m:03x}" for m in mpidrs],
    }

    return {
        "sku_id": profile["sku"]["id"],
        "ram_gib": ram_gib,
        "storage_gib": storage_gib,
        "uefi_ram_gib": int(profile["sku"]["uefi_ram_gib"]),
        "expected_usable_ram_gib": profile["sku"]["expected_usable_ram_gib"],
        "hardware_verified": bool(profile["sku"]["hardware_verified"]),
        "cpu": {
            "layout": selected_layout,
            "core_count": len(mpidrs),
            "enabled_mpidrs": [f"0x{m:03x}" for m in mpidrs],
            "from_live_fdt": live_fdt is not None,
        },
        "boot_args": {
            "joined": boot_args.joined,
            "byte_length": boot_args.byte_length,
            "limit_bytes": 1020,
            "compacted_tokens": list(boot_args.compacted_tokens),
        },
        "memory_proof": {
            "ok": proof.ok,
            "checks_passed": proof.checks_passed,
            "checks_total": proof.checks_total,
            "warnings": list(proof.warnings),
            "summary": proof.summary,
        },
        "storage_plan": {
            "root_partition_name": board["storage"]["root_partition_name"],
            "recommended_unixnu_gib": rec_unixnu_gib,
            "data_seed_gib": selected_data_gib,
            "min_unixnu_bytes": min_unixnu_bytes,
            "min_unixnu_gib": round(min_unixnu_bytes / GIB, 3),
            "max_data_seed_in_recommended_gib": max_data_seed_gib_for_partition(rec_unixnu_gib * GIB),
            "min_android_userdata_gib": int(storage_cfg["min_android_userdata_gib"]),
        },
        "adt_overrides": adt_overrides,
        "live_fdt_inspection": fdt_info,
    }


def write_sku_bundle(bundle: dict[str, Any], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "sku-summary.json").write_text(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out_dir / "adt-overrides.json").write_text(
        json.dumps(bundle["adt_overrides"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out_dir / "boot-args.txt").write_text(bundle["boot_args"]["joined"] + "\n", encoding="utf-8")
    (out_dir / "partition-plan.json").write_text(
        json.dumps(bundle["storage_plan"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    # Emit a clean TOML override fragment ready to feed into UniXNU-tb710fu board.toml workflows.
    adt = bundle["adt_overrides"]
    reserved_toml = ", ".join(f'"{r}"' for r in adt["owned_memory_outside_reserved"])
    toml_lines = [
        "# Generated by scripts/sku_profile.py — do not edit by hand",
        f"# SKU: {bundle['sku_id']} | CPU layout: {bundle['cpu']['layout']} | Boot-args: {bundle['boot_args']['byte_length']} B",
        "",
        "[payload.adt]",
        f'chip_id = "{adt["chip_id"]}"',
        f'dram_base = "{adt["dram_base"]}"',
        f'dram_size = "{adt["dram_size"]}"',
        f'owned_memory_size = "{adt["owned_memory_size"]}"',
        f'owned_memory_excluded_ranges = {adt["owned_memory_excluded_ranges"]}',
        f'owned_memory_outside_ranges = {adt["owned_memory_outside_ranges"]}',
        f"owned_memory_outside_reserved = [{reserved_toml}]",
        "",
        "[cpu]",
        f'layout = "{bundle["cpu"]["layout"]}"',
        f'timebase_hz = {adt["timebase_frequency_hz"]}',
        f"enabled_mpidrs = [{', '.join(repr(x).replace(chr(39), chr(34)) for x in bundle['cpu']['enabled_mpidrs'])}]",
        "",
    ]
    (out_dir / "board-override.toml").write_text("\n".join(toml_lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="List available TB710FU SKU profiles")

    p_gen = sub.add_parser("generate", help="Generate and prove a TB710FU SKU profile bundle")
    p_gen.add_argument("--ram-gib", type=int, required=True, choices=[8, 12])
    p_gen.add_argument("--storage-gib", type=int, required=True, choices=[128, 256])
    p_gen.add_argument("--cpu-layout", choices=sorted(KNOWN_TB710FU_CPU_LAYOUTS), default=None)
    p_gen.add_argument("--live-fdt", type=Path, default=None, help="Optional live /sys/firmware/fdt binary for hardware CPU/RAM verification")
    p_gen.add_argument("--als", action="store_true", help="Include tb710fu-als=1 auto-brightness sensor flag")
    p_gen.add_argument("--data-gib", type=int, default=None, help="Override SHNGDATA seed size in GiB")
    p_gen.add_argument("--extra", action="append", default=[], help="Extra boot-arg(s)")
    p_gen.add_argument("--out", type=Path, default=None, help="Write generated files to this directory")
    p_gen.add_argument("--json", action="store_true")

    p_fdt = sub.add_parser("inspect-fdt", help="Inspect a live TB710FU /sys/firmware/fdt binary")
    p_fdt.add_argument("fdt_path", type=Path)
    p_fdt.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "list":
        for sku in list_sku_profiles():
            print(sku)
        return 0
    if args.cmd == "inspect-fdt":
        info = inspect_tb710fu_fdt(args.fdt_path.read_bytes())
        print(json.dumps(info, indent=2, ensure_ascii=False))
        return 0 if info["cpu"]["matched"] else 1
    if args.cmd == "generate":
        try:
            bundle = build_sku_bundle(
                ram_gib=args.ram_gib,
                storage_gib=args.storage_gib,
                cpu_layout=args.cpu_layout,
                live_fdt=args.live_fdt,
                enable_als=args.als,
                data_gib=args.data_gib,
                extra_args=args.extra,
            )
        except (ValueError, FileNotFoundError) as exc:
            print(f"FAIL: {exc}", file=sys.stderr)
            return 1
        out_dir = args.out or (REPO_ROOT / "out" / f"sku-{bundle['sku_id']}-{bundle['cpu']['layout']}")
        write_sku_bundle(bundle, out_dir)
        if args.json:
            print(json.dumps(bundle, indent=2, ensure_ascii=False))
        else:
            mp = bundle["memory_proof"]
            ba = bundle["boot_args"]
            sp = bundle["storage_plan"]
            print(f"PASS SKU {bundle['sku_id']} ({bundle['cpu']['layout']}: {', '.join(bundle['cpu']['enabled_mpidrs'])})")
            print(f"  Memory proof : {mp['checks_passed']}/{mp['checks_total']} passed ({mp['summary']['window_range']})")
            print(f"  Boot-args    : {ba['byte_length']}/{ba['limit_bytes']} B" + (f" (compacted: {', '.join(ba['compacted_tokens'])})" if ba["compacted_tokens"] else ""))
            print(f"  Storage plan : unixnu >= {sp['min_unixnu_gib']} GiB (recommended {sp['recommended_unixnu_gib']} GiB, Data seed {sp['data_seed_gib']} GiB)")
            print(f"  Output dir   : {out_dir}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
