# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Unit tests for pure-stdlib FDT parser and TB710FU 8 GiB / 12 GiB memory-map proofs."""
from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from tb710fu_lib.fdt_parser import (  # noqa: E402
    FdtNode,
    build_minimal_fdt,
    classify_tb710fu_cpu_layout,
    inspect_tb710fu_fdt,
    parse_fdt,
)
from tb710fu_lib.memory_map import (  # noqa: E402
    GIB,
    TB710FU_FIXED_RESERVED_REGIONS,
    max_data_seed_gib_for_partition,
    min_unixnu_bytes_for_data_seed,
    prove_tb710fu_memory_map,
)


def _make_tb710fu_fdt(enabled_mpidrs: list[int], disabled_mpidrs: list[int], *, ram_gib: int) -> bytes:
    cpu_children: list[FdtNode] = []
    for idx, m in enumerate(sorted(enabled_mpidrs + disabled_mpidrs)):
        status = b"okay\x00" if m in enabled_mpidrs else b"fail\x00"
        cpu_children.append(
            FdtNode(
                name=f"cpu@{m:x}",
                props={
                    "device_type": b"cpu\x00",
                    "reg": struct.pack(">I", m),
                    "status": status,
                },
            )
        )
    cpus = FdtNode(
        name="cpus",
        props={"#address-cells": struct.pack(">I", 1), "#size-cells": struct.pack(">I", 0)},
        children=cpu_children,
    )
    high_size = 5 * GIB if ram_gib == 8 else 9 * GIB
    mem = FdtNode(
        name="memory",
        props={
            "device_type": b"memory\x00",
            "reg": struct.pack(">QQQQ", 0x080000000, 2 * GIB, 0x8C0000000, high_size),
        },
    )
    rsv = FdtNode(
        name="reserved-memory",
        props={"#address-cells": struct.pack(">I", 2), "#size-cells": struct.pack(">I", 2)},
        children=[
            FdtNode(
                name="splash_region",
                props={"reg": struct.pack(">QQ", 0x0D5100000, 0x02B00000), "reusable": b""},
            )
        ],
    )
    root = FdtNode(
        name="",
        props={
            "#address-cells": struct.pack(">I", 2),
            "#size-cells": struct.pack(">I", 2),
            "model": b"Lenovo Xiaoxin Pad Pro GT (TB710FU)\x00",
            "compatible": b"lenovo,tb710fu\x00qcom,sm8650\x00",
        },
        children=[cpus, mem, rsv],
    )
    return build_minimal_fdt(root)


class TestFdtAndMemoryMap(unittest.TestCase):
    def test_fdt_roundtrip_all_three_tb710fu_cpu_layouts(self) -> None:
        cases = [
            ("x300", [0x000, 0x300, 0x400, 0x500, 0x600, 0x700], [0x100, 0x200], 8),
            ("x200", [0x000, 0x200, 0x400, 0x500, 0x600, 0x700], [0x100, 0x300], 8),
            ("x500_disabled", [0x000, 0x200, 0x300, 0x400, 0x600, 0x700], [0x100, 0x500], 12),
        ]
        for expected_layout, enabled, disabled, ram_gib in cases:
            blob = _make_tb710fu_fdt(enabled, disabled, ram_gib=ram_gib)
            info = inspect_tb710fu_fdt(blob)
            self.assertTrue(info["cpu"]["matched"])
            self.assertEqual(info["cpu"]["layout"], expected_layout)
            self.assertEqual(info["cpu"]["core_count"], 6)
            self.assertEqual(info["detected_ram_gib"], ram_gib)
            self.assertEqual(len(info["reserved_regions"]), 1)

    def test_fdt_rejects_bad_magic_and_unknown_cpu_layout(self) -> None:
        with self.assertRaises(ValueError):
            parse_fdt(b"NOTAFDT" + b"\x00" * 64)
        res = classify_tb710fu_cpu_layout([0x000, 0x100, 0x200, 0x300])
        self.assertFalse(res["matched"])
        self.assertEqual(res["layout"], "unknown")

    def test_memory_proof_8gb_passes_all_35_reserved_checks(self) -> None:
        self.assertEqual(len(TB710FU_FIXED_RESERVED_REGIONS), 35)
        res = prove_tb710fu_memory_map(
            ram_gib=8,
            dram_base=0x80000000,
            dram_size=0x980000000,
            owned_memory_size=0x180000000,
            excluded_slots=64,
            outside_slots=64,
            outside_reserved=["0xa6100000:0xf00000", "0xd0000000:0x10000", "0x880000000:0x200000"],
            boot_args_tokens=[],
        )
        self.assertTrue(res.ok, res.errors)
        self.assertGreaterEqual(res.checks_total, 45)

    def test_memory_proof_12gb_enforces_outside_bs_and_splash_tail(self) -> None:
        # Missing outside-bs=0 and outside-splash-tail=0 MUST fail!
        bad = prove_tb710fu_memory_map(
            ram_gib=12,
            dram_base=0x80000000,
            dram_size=0xA6F600000,
            owned_memory_size=0x26F600000,
            excluded_slots=64,
            outside_slots=64,
            outside_reserved=["0xa6100000:0xf00000", "0xd0000000:0x10000", "0x880000000:0x200000"],
            boot_args_tokens=[],
        )
        self.assertFalse(bad.ok)
        self.assertTrue(any("outside-bs=0" in e for e in bad.errors))
        self.assertTrue(any("outside-splash-tail=0" in e for e in bad.errors))

        good = prove_tb710fu_memory_map(
            ram_gib=12,
            dram_base=0x80000000,
            dram_size=0xA6F600000,
            owned_memory_size=0x26F600000,
            excluded_slots=64,
            outside_slots=64,
            outside_reserved=["0xa6100000:0xf00000", "0xd0000000:0x10000", "0x880000000:0x200000"],
            boot_args_tokens=["outside-bs=0", "outside-splash-tail=0"],
        )
        self.assertTrue(good.ok, good.errors)

    def test_memory_proof_rejects_impossible_6_5gib_on_8gb_bank(self) -> None:
        bad = prove_tb710fu_memory_map(
            ram_gib=8,
            dram_base=0x80000000,
            dram_size=0x9A0000000,
            owned_memory_size=0x1A0000000,  # 6.5 GiB exceeds 0xA00000000 ceiling!
            excluded_slots=64,
            outside_slots=64,
            outside_reserved=["0xa6100000:0xf00000", "0xd0000000:0x10000", "0x880000000:0x200000"],
            boot_args_tokens=[],
        )
        self.assertFalse(bad.ok)
        self.assertTrue(any("exceeds 8 GiB Bank 1 ceiling" in e for e in bad.errors))

    def test_memory_proof_rejects_missing_dbi_dump_outside_reserved(self) -> None:
        bad = prove_tb710fu_memory_map(
            ram_gib=8,
            dram_base=0x80000000,
            dram_size=0x980000000,
            owned_memory_size=0x180000000,
            excluded_slots=64,
            outside_slots=64,
            outside_reserved=["0xd0000000:0x10000"],  # missing DBI_Dump and Bank1 sliver
            boot_args_tokens=[],
        )
        self.assertFalse(bad.ok)
        self.assertTrue(any("DBI_Dump" in e for e in bad.errors))

    def test_ufs_partition_and_data_seed_math(self) -> None:
        min_96 = min_unixnu_bytes_for_data_seed(96)
        self.assertGreater(min_96, 117 * GIB)
        self.assertLess(min_96, 118 * GIB)
        self.assertEqual(max_data_seed_gib_for_partition(120 * GIB), 98)
        self.assertEqual(max_data_seed_gib_for_partition(64 * GIB), 42)


if __name__ == "__main__":
    unittest.main()
