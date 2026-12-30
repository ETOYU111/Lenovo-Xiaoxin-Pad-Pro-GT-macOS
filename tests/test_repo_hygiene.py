# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Repository-wide hygiene, zero-binary-redistribution, and firmware validator tests."""
from __future__ import annotations

import plistlib
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_repo_hygiene import run_hygiene_audit  # noqa: E402
from extract_vendor_fw import verify_firmware_dir  # noqa: E402
from tb710fu_lib.board_data import REPO_ROOT  # noqa: E402


class TestRepoHygiene(unittest.TestCase):
    def test_repo_hygiene_passes_cleanly(self) -> None:
        res = run_hygiene_audit()
        self.assertTrue(res["ok"], "\n".join(res["errors"]))
        self.assertGreater(res["checked_files"], 15)

    def test_hidpi_override_plist_resolutions_match_16_10_panel(self) -> None:
        p = REPO_ROOT / "boards" / "tb710fu" / "hidpi" / "DisplayVendorID-610" / "DisplayProductID-710f"
        data = plistlib.loads(p.read_bytes())
        self.assertEqual(data["DisplayVendorID"], 0x610)
        self.assertEqual(data["DisplayProductID"], 0x710F)
        decoded = [struct.unpack(">IIII", item)[:2] for item in data["scale-resolutions"]]
        self.assertIn((3200, 2000), decoded)
        self.assertIn((1600, 1000), decoded)
        self.assertIn((2048, 1280), decoded)
        for w, h in decoded:
            self.assertEqual(w * 10, h * 16, f"Non-16:10 HiDPI mode {w}x{h}")

    def test_firmware_verifier_catches_missing_and_invalid_magic(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fw = Path(td)
            (fw / "gpu").mkdir(parents=True)
            # Wrong magic for gmu_gen70900.bin (expects ELF 7f454c46)
            (fw / "gpu" / "gmu_gen70900.bin").write_bytes(b"NOPE" + b"\x00" * 40000)
            rep = verify_firmware_dir(fw)
            self.assertFalse(rep["ok"])
            self.assertGreater(rep["missing_required"], 0)
            self.assertEqual(rep["invalid"], 1)


if __name__ == "__main__":
    unittest.main()
