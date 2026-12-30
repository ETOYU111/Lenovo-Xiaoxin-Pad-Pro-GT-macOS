# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Unit tests for fail-closed device_guard and backup_partitions safety checks."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from backup_partitions import required_files, seal  # noqa: E402
from device_guard import (  # noqa: E402
    classify_adb_identity,
    classify_fastboot_state,
    is_partition_write_allowed,
    verify_backup_receipt,
)


class TestDeviceGuard(unittest.TestCase):
    def test_adb_accepts_tb710fu_and_rejects_other_models(self) -> None:
        ok_unlocked = classify_adb_identity(
            model="Lenovo TB710FU",
            device="topaz",
            platform_soc="pineapple",
            flash_locked="0",
            slot_suffix="_a",
        )
        self.assertTrue(ok_unlocked["ok"])
        self.assertTrue(ok_unlocked["unlocked"])
        self.assertEqual(ok_unlocked["boot_strategy"], "ab_dual_slot_b")

        ok_locked = classify_adb_identity(
            model="TB710FU",
            device="topaz_prc_wifi",
            platform_soc="pineapple",
            flash_locked="1",
            slot_suffix="_a",
        )
        self.assertTrue(ok_locked["ok"])
        self.assertFalse(ok_locked["unlocked"])
        self.assertEqual(ok_locked["boot_strategy"], "locked_bl_avb_testkey_or_edl")

        wrong = classify_adb_identity(
            model="OPD2515",
            device="OP6548L1",
            platform_soc="canoe",
            flash_locked="0",
            slot_suffix="_a",
        )
        self.assertFalse(wrong["ok"])
        self.assertEqual(wrong["status"], "wrong_device")

    def test_fastboot_distinguishes_abl_and_fastbootd(self) -> None:
        abl = classify_fastboot_state({"product": "pineapple", "is-userspace": "no", "current-slot": "a", "unlocked": "yes"})
        self.assertTrue(abl["ok"])
        self.assertEqual(abl["mode"], "abl_fastboot")

        fbd = classify_fastboot_state({"product": "pineapple", "is-userspace": "yes", "current-slot": "a", "unlocked": "yes"})
        self.assertTrue(fbd["ok"])
        self.assertEqual(fbd["mode"], "fastbootd")

        wrong = classify_fastboot_state({"product": "canoe", "is-userspace": "no"})
        self.assertFalse(wrong["ok"])

    def test_protected_partitions_always_blocked(self) -> None:
        for forbidden in ("xbl_a", "abl_a", "abl_b", "tz_a", "persist", "modemst1", "frp"):
            ok, _ = is_partition_write_allowed(forbidden, mode="b_slot_uefi_install")
            self.assertFalse(ok, f"Expected {forbidden} to be blocked")

        self.assertTrue(is_partition_write_allowed("vendor_boot_b", mode="b_slot_update")[0])
        self.assertFalse(is_partition_write_allowed("boot_a", mode="b_slot_update")[0])
        self.assertTrue(is_partition_write_allowed("boot_a", mode="single_slot_esp")[0])

    def test_a_slot_update_is_explicit_and_limited_to_display_boot_pair(self) -> None:
        for name in ('vendor_boot_a', 'vbmeta_a'):
            self.assertTrue(is_partition_write_allowed(name, mode='a_slot_update')[0])
            self.assertFalse(is_partition_write_allowed(name)[0])
            self.assertFalse(is_partition_write_allowed(name, mode='single_slot_esp')[0])
        for name in ('boot_a', 'boot_b', 'vendor_boot_b', 'vbmeta_b', 'gpt', 'unixnu',
                     'init_boot_a', 'dtbo_a', 'pvmfw_a', 'abl_a', 'persist', '', 'vbmeta_a.img'):
            self.assertFalse(is_partition_write_allowed(name, mode='a_slot_update')[0], name)

    def test_backup_seal_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bak = Path(td)
            with self.assertRaises(ValueError):
                seal(bak)
            for name in required_files():
                (bak / name).write_bytes(b"synthetic")
            seal(bak)
            self.assertFalse((bak / "rollback.ps1").exists())
            self.assertFalse((bak / "rollback.sh").exists())
            with self.assertRaises(FileExistsError):
                seal(bak)

            ok, errs = verify_backup_receipt(bak / "SHA256SUMS.json")
            self.assertTrue(ok, errs)

            # Tampering with a backed-up image MUST be caught!
            (bak / "boot_a.img").write_bytes(b"short")
            self.assertTrue(any("Size mismatch" in e for e in verify_backup_receipt(bak / "SHA256SUMS.json")[1]))
            (bak / "boot_a.img").write_bytes(b"CORRUPTED")
            ok2, errs2 = verify_backup_receipt(bak / "SHA256SUMS.json")
            self.assertFalse(ok2)
            self.assertTrue(any("SHA-256 mismatch" in e for e in errs2))

    def test_backup_plan_covers_all_required_partitions(self) -> None:
        names = required_files()
        for name in ("vendor_boot_a.img", "dtbo_b.img", "gpt_lun4_backup_table.bin"):
            self.assertIn(name, names)
        self.assertEqual(len(names), 16)

    def test_receipt_cannot_reference_files_outside_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "receipt.json"
            path.write_text('{"files":[{"file":"../bad.img","sha256":"' + '0'*64 + '"}]}')
            ok, errors = verify_backup_receipt(path)
            self.assertFalse(ok)
            self.assertIn('Unsafe receipt filename', errors)


if __name__ == "__main__":
    unittest.main()
