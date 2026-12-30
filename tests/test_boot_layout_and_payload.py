# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Unit tests for PGSHIFT x DarwinBoot compatibility matrix, Mach-O parser, and payload gate."""
from __future__ import annotations

import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from package_payload import verify_payload_readiness  # noqa: E402
from tb710fu_lib.boot_layout import (  # noqa: E402
    ALIGN_2MIB,
    ALIGN_32MIB,
    CPU_SUBTYPE_ARM64E,
    CPU_TYPE_ARM64,
    MH_EXECUTE,
    MH_FILESET,
    MH_MAGIC_64,
    inspect_macho_header,
    verify_boot_layout_compat,
)


def _fake_macho(cputype: int, subtype: int, filetype: int) -> bytes:
    return struct.pack("<IIIIIIII", MH_MAGIC_64, cputype, subtype, filetype, 4, 256, 0, 0) + b"\x00" * 64


class TestBootLayoutAndPayload(unittest.TestCase):
    def test_pgshift_darwinboot_alignment_matrix(self) -> None:
        # 16 KiB + 32 MiB -> PASS
        self.assertTrue(verify_boot_layout_compat(pgshift=14, darwinboot_block_size=ALIGN_32MIB, native_cs_hash_cache=False).ok)
        # 16 KiB + 2 MiB -> MUST FAIL (black screen trap!)
        bad_16k = verify_boot_layout_compat(pgshift=14, darwinboot_block_size=ALIGN_2MIB, native_cs_hash_cache=False)
        self.assertFalse(bad_16k.ok)
        self.assertTrue(any("16 KiB XNU" in e for e in bad_16k.errors))
        # 4 KiB + 2 MiB + cs_hash_cache=True -> PASS
        self.assertTrue(verify_boot_layout_compat(pgshift=12, darwinboot_block_size=ALIGN_2MIB, native_cs_hash_cache=True).ok)
        # 4 KiB + cs_hash_cache=False -> MUST FAIL (EBADEXEC trap!)
        bad_4k = verify_boot_layout_compat(pgshift=12, darwinboot_block_size=ALIGN_32MIB, native_cs_hash_cache=False)
        self.assertFalse(bad_4k.ok)
        self.assertTrue(any("EBADEXEC" in e for e in bad_4k.errors))

    def test_macho_header_inspection(self) -> None:
        prelinked = inspect_macho_header(_fake_macho(CPU_TYPE_ARM64, CPU_SUBTYPE_ARM64E, MH_FILESET))
        self.assertTrue(prelinked["is_arm64e"])
        self.assertTrue(prelinked["is_prelinked_fileset"])

        native = inspect_macho_header(_fake_macho(CPU_TYPE_ARM64, CPU_SUBTYPE_ARM64E, MH_EXECUTE))
        self.assertTrue(native["is_arm64e"])
        self.assertFalse(native["is_prelinked_fileset"])

    def test_payload_readiness_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            kpath = Path(td) / "kernel.macho"
            kpath.write_bytes(_fake_macho(CPU_TYPE_ARM64, CPU_SUBTYPE_ARM64E, MH_FILESET))
            res = verify_payload_readiness(
                ram_gib=12,
                storage_gib=256,
                cpu_layout="x500_disabled",
                page_size_kib=16,
                darwinboot_align_mib=32,
                kernel_path=kpath,
                enable_als=True,
            )
            self.assertTrue(res["ok"], res["errors"])
            self.assertFalse(res["ready_to_flash"])


if __name__ == "__main__":
    unittest.main()
