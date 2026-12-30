# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Unit tests for TB710FU SKU profile generator and boot-args constraints."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sku_profile import build_sku_bundle, write_sku_bundle  # noqa: E402
from tb710fu_lib.board_data import load_board, load_bootarg_registry  # noqa: E402
from tb710fu_lib.boot_args import BOOT_ARGS_LIMIT, compose_boot_args, validate_registry  # noqa: E402


class TestSkuAndBootArgs(unittest.TestCase):
    def test_all_three_skus_generate_and_stay_within_budget(self) -> None:
        for ram_gib, sto_gib in ((8, 256), (8, 128), (12, 256)):
            b = build_sku_bundle(ram_gib=ram_gib, storage_gib=sto_gib, enable_als=True)
            self.assertTrue(b["memory_proof"]["ok"])
            self.assertLess(b["boot_args"]["byte_length"], BOOT_ARGS_LIMIT)
            if ram_gib == 12:
                self.assertIn("outside-bs=0", b["boot_args"]["joined"])
                self.assertIn("outside-splash-tail=0", b["boot_args"]["joined"])

    def test_hardware_and_virtual_clocks_are_distinct(self) -> None:
        bundle = build_sku_bundle(ram_gib=12, storage_gib=256, cpu_layout='x300')
        self.assertEqual(bundle['adt_overrides']['timebase_frequency_hz'], 19_200_000)
        args = bundle['boot_args']['joined'].split()
        self.assertIn('timebase-hz=24000000', args)
        self.assertIn('timebase-user=1', args)
        for override in ('timebase-hz=19200000', 'timebase-user=0'):
            with self.assertRaises(ValueError):
                compose_boot_args(args, extra=[override], ram_gib=12)

    def test_forbidden_text_fixup_and_data_reset_are_rejected(self) -> None:
        board = load_board()
        base = board["boot"]["canonical_args"]["args"]
        with self.assertRaises(ValueError):
            compose_boot_args(base, extra=["text-fixup0=dyld_shared_cache_arm64e.03,5de1134,08060037,1f2003d5"])
        with self.assertRaises(ValueError):
            compose_boot_args(base, extra=["data-reset=1"])

    def test_diagnostic_flag_blocked_in_release(self) -> None:
        board = load_board()
        reg = load_bootarg_registry()
        self.assertEqual(validate_registry(reg, board), [])
        with self.assertRaises(ValueError):
            compose_boot_args(board["boot"]["canonical_args"]["args"], extra=["tb710fu-bt-log=1"], registry=reg)

    def test_write_sku_bundle_outputs_all_files(self) -> None:
        b = build_sku_bundle(ram_gib=12, storage_gib=256, cpu_layout="x500_disabled", enable_als=True)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            write_sku_bundle(b, out)
            for name in ("sku-summary.json", "adt-overrides.json", "boot-args.txt", "partition-plan.json", "board-override.toml"):
                self.assertTrue((out / name).is_file(), f"Missing {name}")


if __name__ == "__main__":
    unittest.main()
