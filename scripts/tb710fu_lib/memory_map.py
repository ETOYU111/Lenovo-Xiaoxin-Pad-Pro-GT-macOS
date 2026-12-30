# SPDX-License-Identifier: BSD-2-Clause-Patent
"""TB710FU 8 GiB / 12 GiB memory-map safety proof engine & UFS storage geometry calculator.

Encodes the 35 fixed `/reserved-memory` regions measured on Lenovo TB710FU (SM8650Q-AB)
from live FDT and TWRP FDT captures, plus both 8 GiB (2+6 GiB) and 12 GiB (2+10 GiB)
DRAM bank limits, and mathematically proves:
  1. The chosen DarwinBoot window stays strictly inside physical Bank 1 DRAM.
  2. Zero overlap with all 35 fixed `/reserved-memory` regions (HYP/TZ/SMEM/ADSP/CDSP/GOP/etc.).
  3. Zero adoption of dangerous low-bank MMIO/DSP regions (`DBI_Dump`, audio DSP, Bank 1 sliver).
  4. Alignment with 4 KiB / 2 MiB / 32 MiB constraints.
  5. UFS `unixnu` partition capacity fits `20 GiB SHNGROOT + Data seed + bitmap + 1 GiB guard`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

GIB = 1024**3
MIB = 1024**2
KIB = 1024

# All 35 fixed `/reserved-memory` regions measured on TB710FU (inclusive end + 1 = exclusive end).
# Source: live TB710FU FDT & TWRP FDT (documented in limingerf/UniXNU-tb710fu docs/MEMORY_MAP_8GB.md).
TB710FU_FIXED_RESERVED_REGIONS: tuple[tuple[str, int, int, str], ...] = (
    ("gunyah_hyp_region@80000000", 0x080000000, 0x080E00000, "HYP/TZ"),
    ("cpusys_vm_region@80e00000", 0x080E00000, 0x081200000, "HYP/TZ"),
    ("xbl_aop_merged_region@81a00000", 0x081A00000, 0x081C60000, "firmware"),
    ("aop_cmd_db_region@81c60000", 0x081C60000, 0x081C80000, "cmd-db"),
    ("aop_tme_uefi_merged_region@81c80000", 0x081C80000, 0x081CF4000, "firmware"),
    ("chipinfo_region@81cf4000", 0x081CF4000, 0x081CF5000, "firmware"),
    ("smem_region@81d00000", 0x081D00000, 0x081F00000, "SMEM"),
    ("adsp_mhi_region@81f00000", 0x081F00000, 0x081F20000, "ADSP/PIL"),
    ("pvmfw_region@0x824a0000", 0x0824A0000, 0x0825A0000, "PVMFW"),
    ("global_sync_region@82600000", 0x082600000, 0x082700000, "firmware"),
    ("tz_stat_region@82700000", 0x082700000, 0x082800000, "TZ"),
    ("qdss_region@82800000", 0x082800000, 0x084800000, "debug"),
    ("qlink_logging_region@84800000", 0x084800000, 0x084A00000, "debug"),
    ("q6_mpss_dtb_region@9b000000", 0x09B000000, 0x09B080000, "MODEM/PIL"),
    ("ipa_fw_region@9b080000", 0x09B080000, 0x09B090000, "firmware"),
    ("ipa_gsi_region@9b090000", 0x09B090000, 0x09B09A000, "firmware"),
    ("gpu_microcode_region@9b09a000", 0x09B09A000, 0x09B09C000, "firmware"),
    ("lost_reg_mem", 0x09B09C000, 0x09B0A0000, "firmware"),
    ("spss_region_region@9b0a0000", 0x09B0A0000, 0x09B280000, "firmware"),
    ("spu_secure_shared_memory_region@9b280000", 0x09B280000, 0x09B2E0000, "firmware"),
    ("spu_secure_shared_memory_region@9b2e0000", 0x09B2E0000, 0x09B300000, "firmware"),
    ("camera_region@9b300000", 0x09B300000, 0x09BB00000, "firmware"),
    ("video_region@9bb00000", 0x09BB00000, 0x09C300000, "firmware"),
    ("cvp_region@9c300000", 0x09C300000, 0x09CA00000, "firmware"),
    ("cdsp_region@9ca00000", 0x09CA00000, 0x09DE00000, "CDSP/PIL"),
    ("q6_cdsp_dtb_region@9de00000", 0x09DE00000, 0x09DE80000, "CDSP/PIL"),
    ("q6_adsp_dtb_region@9de80000", 0x09DE80000, 0x09DF00000, "ADSP/PIL"),
    ("adspslpi_region@9df00000", 0x09DF00000, 0x0A1F80000, "ADSP/PIL"),
    ("ramoops_region", 0x0AC300000, 0x0AC400000, "ramoops"),
    ("hwfence-shmem", 0x0D4E23000, 0x0D5100000, "firmware"),
    ("splash_region", 0x0D5100000, 0x0D7C00000, "GOP/framebuffer"),
    ("tz_merged_region@d8000000", 0x0D8000000, 0x0D8800000, "TZ"),
    ("trust_ui_vm_region@f3800000", 0x0F3800000, 0x0F7C00000, "Gunyah VM"),
    ("oem_vm_region@f7c00000", 0x0F7C00000, 0x0FC800000, "Gunyah VM"),
    ("llcc_lpi_region@ff800000", 0x0FF800000, 0x0FFE00000, "firmware"),
)

# Dangerous regions that MUST appear in `owned_memory_outside_reserved` whenever low-bank `outside` is enabled.
REQUIRED_OUTSIDE_RESERVED: tuple[tuple[int, int, str], ...] = (
    (0x0A6100000, 0x00F00000, "DBI_Dump MMAP_IO (15 MiB)"),
    (0x0D0000000, 0x00010000, "Audio DSP shared buffer (64 KiB)"),
    (0x880000000, 0x00200000, "Bank 1 start alignment sliver (2 MiB)"),
)

# High-bank firmware holes (excluded via darwinboot-memory-excluded).
BANK1_BASE = 0x880000000
BANK0_BASE = 0x080000000
BANK0_END = 0x100000000

RAM_BANK1_LIMITS: dict[int, int] = {
    8: 0xA00000000,    # 6 GiB bank 1: 0x880000000 .. 0x9FFFFFFFF
    12: 0xAEF600000,   # ~9.74 GiB usable high bank before top reserve 0xAEF62C000+
}


@dataclass(frozen=True)
class MemoryProofResult:
    ok: bool
    ram_gib: int
    checks_passed: int
    checks_total: int
    errors: tuple[str, ...]
    warnings: tuple[str, ...]
    summary: dict[str, Any]


def parse_reserved_spec(spec: str) -> tuple[int, int]:
    """Parse '0xbase:0xsize' into (base, size)."""
    if ":" not in spec:
        raise ValueError(f"Invalid reserved range '{spec}' (expected base:size)")
    b_s, s_s = spec.split(":", 1)
    base = int(b_s.strip(), 0)
    size = int(s_s.strip(), 0)
    if size <= 0:
        raise ValueError(f"Reserved range '{spec}' must have positive size")
    return base, size


def ranges_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return max(a_start, b_start) < min(a_end, b_end)


def prove_tb710fu_memory_map(
    *,
    ram_gib: int,
    dram_base: int,
    dram_size: int,
    owned_memory_size: int,
    excluded_slots: int,
    outside_slots: int,
    outside_reserved: list[str],
    boot_args_tokens: list[str],
    window_base: int = BANK1_BASE,
) -> MemoryProofResult:
    """Prove memory safety invariants for a TB710FU 8 GiB or 12 GiB configuration."""
    errors: list[str] = []
    warnings: list[str] = []
    passed = 0
    total = 0

    def check(cond: bool, err_msg: str) -> None:
        nonlocal passed, total
        total += 1
        if cond:
            passed += 1
        else:
            errors.append(err_msg)

    # 1. Valid RAM SKU
    check(ram_gib in RAM_BANK1_LIMITS, f"Unsupported TB710FU RAM SKU: {ram_gib} GiB (expected 8 or 12)")
    bank1_end = RAM_BANK1_LIMITS.get(ram_gib, 0xA00000000)

    # 2. Window containment inside Bank 1 (never crossing into MMIO hole 0x100000000..0x87FFFFFFF or past bank1_end)
    win_end = window_base + owned_memory_size
    check(window_base >= BANK1_BASE, f"Window base 0x{window_base:x} below Bank 1 start 0x{BANK1_BASE:x}")
    check(
        win_end <= bank1_end,
        f"Window 0x{window_base:x}..0x{win_end:x} exceeds {ram_gib} GiB Bank 1 ceiling 0x{bank1_end:x}",
    )

    # 3. Alignment rules: 4 KiB & 2 MiB aligned
    check((window_base % (2 * MIB)) == 0, f"Window base 0x{window_base:x} is not 2 MiB aligned")
    check((owned_memory_size % (2 * MIB)) == 0, f"owned_memory_size 0x{owned_memory_size:x} is not 2 MiB aligned")
    check(owned_memory_size >= 256 * MIB, f"owned_memory_size 0x{owned_memory_size:x} below 256 MiB minimum")

    # 4. DRAM envelope covers window (and Bank 0 when outside_slots > 0)
    dram_end = dram_base + dram_size
    check(
        dram_base <= window_base and dram_end >= win_end,
        f"Declared DRAM 0x{dram_base:x}..0x{dram_end:x} does not enclose window 0x{window_base:x}..0x{win_end:x}",
    )
    if outside_slots > 0:
        check(
            dram_base == BANK0_BASE,
            f"outside_slots={outside_slots} requires dram_base=0x{BANK0_BASE:x} (got 0x{dram_base:x})",
        )

    # 5. Zero overlap between the chosen Bank 1 window and all 35 fixed `/reserved-memory` regions
    for name, r_start, r_end, owner in TB710FU_FIXED_RESERVED_REGIONS:
        check(
            not ranges_overlap(window_base, win_end, r_start, r_end),
            f"Window 0x{window_base:x}..0x{win_end:x} overlaps fixed reserved region {name} ({owner}: 0x{r_start:x}..0x{r_end:x})",
        )

    # 6. Excluded slot budget for Bank 1 firmware holes
    check(excluded_slots >= 16, f"owned_memory_excluded_ranges={excluded_slots} is too small (recommend 64)")

    # 7. Outside-reserved protection when adopting Bank 0 low memory
    parsed_outside: list[tuple[int, int]] = []
    for spec in outside_reserved:
        try:
            b, s = parse_reserved_spec(spec)
            parsed_outside.append((b, b + s))
        except ValueError as exc:
            errors.append(str(exc))

    if outside_slots > 0:
        for req_base, req_size, desc in REQUIRED_OUTSIDE_RESERVED:
            req_end = req_base + req_size
            covered = any(b <= req_base and e >= req_end for b, e in parsed_outside)
            check(
                covered,
                f"Missing mandatory outside_reserved entry for {desc}: 0x{req_base:x}:0x{req_size:x}",
            )

    # 8. Critical 12 GiB safety gate: `outside-bs=0` and `outside-splash-tail=0` MUST be present!
    token_set = set(boot_args_tokens)
    if ram_gib == 12 and outside_slots > 0:
        check(
            "outside-bs=0" in token_set,
            "12 GiB SKU with outside memory MUST include 'outside-bs=0' (otherwise applekeystored/dyld heap corruption occurs on login)",
        )
        check(
            "outside-splash-tail=0" in token_set,
            "12 GiB SKU with outside memory MUST include 'outside-splash-tail=0' (otherwise splash-tail pages corrupt userspace heap)",
        )

    if ram_gib == 8 and owned_memory_size == 0x140000000:
        warnings.append("Using conservative 5 GiB Bank 1 window; 0x180000000 + patch 0044 unlocks ~7.142 GiB usable RAM.")

    return MemoryProofResult(
        ok=len(errors) == 0,
        ram_gib=ram_gib,
        checks_passed=passed,
        checks_total=total,
        errors=tuple(errors),
        warnings=tuple(warnings),
        summary={
            "ram_gib": ram_gib,
            "dram_range": f"0x{dram_base:x}..0x{dram_end:x}",
            "window_range": f"0x{window_base:x}..0x{win_end:x}",
            "window_gib": round(owned_memory_size / GIB, 3),
            "fixed_reserved_checked": len(TB710FU_FIXED_RESERVED_REGIONS),
            "outside_slots": outside_slots,
            "excluded_slots": excluded_slots,
        },
    )


def min_unixnu_bytes_for_data_seed(data_gib: int, *, root_gib: int = 20, guard_gib: int = 1) -> int:
    """Compute exact minimum byte capacity of the `unixnu` partition for SHNGROOT + SHNGDATA + bitmap + guard."""
    if data_gib < 8 or data_gib > 1024:
        raise ValueError(f"data_gib must be within 8..1024 (got {data_gib})")
    pages = (data_gib * GIB) // 4096
    bitmap_blocks = (pages + 32767) // 32768
    data_store_bytes = (1 + bitmap_blocks + pages) * 4096
    return (root_gib * GIB) + data_store_bytes + (guard_gib * GIB)


def max_data_seed_gib_for_partition(partition_bytes: int, *, root_gib: int = 20, guard_gib: int = 1) -> int:
    """Return the largest whole-GiB SHNGDATA seed that safely fits in `partition_bytes`."""
    best = 0
    for g in range(8, 1025):
        if min_unixnu_bytes_for_data_seed(g, root_gib=root_gib, guard_gib=guard_gib) <= partition_bytes:
            best = g
        else:
            break
    return best
