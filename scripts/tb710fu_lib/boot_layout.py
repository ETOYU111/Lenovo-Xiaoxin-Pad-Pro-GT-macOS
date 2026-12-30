# SPDX-License-Identifier: BSD-2-Clause-Patent
"""PGSHIFT (16 KiB / 4 KiB) x DarwinBoot BLOCK_SIZE compatibility & Mach-O arm64e inspector.

Prevents the silent post-UEFI black screen caused by pairing a 16 KiB XNU kernel
(PGSHIFT=14) with a legacy 2 MiB-aligned DarwinBoot loader, and checks the
CONFIG_XNU_NATIVE_CS_HASH_CACHE invariant required by 4 KiB XNU CodeDirectory validation.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any

MH_MAGIC_64 = 0xFEEDFACF
CPU_TYPE_ARM64 = 0x0100000C
CPU_SUBTYPE_MASK = 0x00FFFFFF
CPU_SUBTYPE_ARM64E = 2
MH_EXECUTE = 2
MH_FILESET = 12

ALIGN_2MIB = 2 * 1024 * 1024
ALIGN_32MIB = 32 * 1024 * 1024


@dataclass(frozen=True)
class LayoutCheckResult:
    ok: bool
    pgshift: int
    page_bytes: int
    darwinboot_block_size: int
    native_cs_hash_cache: bool
    errors: tuple[str, ...]
    notes: tuple[str, ...]


def verify_boot_layout_compat(
    *,
    pgshift: int,
    darwinboot_block_size: int,
    native_cs_hash_cache: bool,
) -> LayoutCheckResult:
    """Validate kernel PGSHIFT against DarwinBoot BLOCK_SIZE and CS hash cache policy."""
    errors: list[str] = []
    notes: list[str] = []

    if pgshift not in (12, 14):
        errors.append(f"Unsupported ARM64 PGSHIFT={pgshift} (expected 12 for 4 KiB or 14 for 16 KiB)")
    if darwinboot_block_size not in (ALIGN_2MIB, ALIGN_32MIB):
        errors.append(
            f"Unexpected DarwinBoot BLOCK_SIZE=0x{darwinboot_block_size:x} "
            f"(expected 0x{ALIGN_2MIB:x} or 0x{ALIGN_32MIB:x})"
        )

    if pgshift == 14:
        if darwinboot_block_size < ALIGN_32MIB:
            errors.append(
                "INCOMPATIBLE: 16 KiB XNU (PGSHIFT=14) CANNOT boot on 2 MiB-aligned legacy DarwinBoot! "
                "Update carrier UEFI/DarwinBoot to >= 65b337aa (32 MiB alignment) or rebuild 4 KiB XNU."
            )
        if native_cs_hash_cache:
            notes.append(
                "CONFIG_XNU_NATIVE_CS_HASH_CACHE=y is unnecessary on 16 KiB XNU (defaults to n on 16K)."
            )
    elif pgshift == 12:
        if not native_cs_hash_cache:
            errors.append(
                "INCOMPATIBLE: 4 KiB XNU (PGSHIFT=12) requires CONFIG_XNU_NATIVE_CS_HASH_CACHE=y "
                "to validate 16 KiB CodeDirectory blocks (otherwise cs_validate_codedirectory fails with EBADEXEC)."
            )
        notes.append("4 KiB XNU is compatible with both 2 MiB and 32 MiB DarwinBoot alignments.")

    return LayoutCheckResult(
        ok=len(errors) == 0,
        pgshift=pgshift,
        page_bytes=1 << pgshift if pgshift in (12, 14) else 0,
        darwinboot_block_size=darwinboot_block_size,
        native_cs_hash_cache=native_cs_hash_cache,
        errors=tuple(errors),
        notes=tuple(notes),
    )


def inspect_macho_header(data: bytes) -> dict[str, Any]:
    """Inspect a Mach-O 64-bit kernel / prelinked fileset header."""
    if len(data) < 32:
        raise ValueError(f"Mach-O buffer too small ({len(data)} bytes)")
    magic, cputype, cpusubtype, filetype, ncmds, sizeofcmds, flags, _reserved = struct.unpack_from(
        "<IIIIIIII", data, 0
    )
    if magic != MH_MAGIC_64:
        raise ValueError(f"Not a 64-bit little-endian Mach-O (magic=0x{magic:08x})")
    subtype_raw = cpusubtype & CPU_SUBTYPE_MASK
    is_arm64 = cputype == CPU_TYPE_ARM64
    is_arm64e = is_arm64 and subtype_raw == CPU_SUBTYPE_ARM64E
    ftype_name = {
        MH_EXECUTE: "MH_EXECUTE (native-only)",
        MH_FILESET: "MH_FILESET (prelinked kernelcache)",
    }.get(filetype, f"UNKNOWN({filetype})")
    return {
        "magic": f"0x{magic:08x}",
        "cputype": f"0x{cputype:08x}",
        "cpusubtype": subtype_raw,
        "is_arm64": is_arm64,
        "is_arm64e": is_arm64e,
        "filetype": filetype,
        "filetype_name": ftype_name,
        "is_prelinked_fileset": filetype == MH_FILESET,
        "ncmds": ncmds,
        "sizeofcmds": sizeofcmds,
        "flags": f"0x{flags:08x}",
    }
