# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Offline installation scenarios with synthetic GPT sectors and tiny partition backups."""
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from backup_partitions import required_files, seal  # noqa: E402
from install_check import SECTOR, check_snapshot, read_gpt  # noqa: E402


def gpt(root, lun, rows, last):
    table = bytearray(SECTOR)
    for i, (name, first, end) in enumerate(rows):
        struct.pack_into('<16s16sQQQ72s', table, i * 128, b'type', bytes([i + 1]),
                         first, end, 0, name.encode('utf-16-le'))
    for side, here, peer, entries in [('primary', 1, last + 2, 2), ('backup', last + 2, 1, last + 1)]:
        h = bytearray(SECTOR)
        struct.pack_into('<8sIIIIQQQQ16sQIII', h, 0, b'EFI PART', 0x10000, 92, 0, 0,
                         here, peer, 4, last, b'disk', entries, 32, 128, zlib.crc32(table))
        struct.pack_into('<I', h, 16, zlib.crc32(h[:92]))
        (root / f'gpt_lun{lun}_{side}_header.bin').write_bytes(h)
        (root / f'gpt_lun{lun}_{side}_table.bin').write_bytes(table)


def snapshot(root, fresh=False):
    unit = 1024**3 // SECTOR
    rows = [('userdata', 4, 214 * unit if fresh else 64 * unit)]
    if not fresh:
        rows.append(('unixnu', 64 * unit + 1, 214 * unit))
    gpt(root, 0, rows, 214 * unit)
    parts = [name for name in required_files() if name.endswith('.img')]
    gpt(root, 4, [(name[:-4], i, i) for i, name in enumerate(parts, 4)], 32)
    for name in parts:
        (root / name).write_bytes(bytes(SECTOR))
    seal(root)


class TestInstallCheck(unittest.TestCase):
    def test_fresh_and_update_are_not_interchangeable(self):
        for mode, other in [('fresh', 'update'), ('update', 'fresh')]:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                snapshot(root, fresh=mode == 'fresh')
                result = check_snapshot(root, mode, 12, 256, 128)
                self.assertTrue(result['snapshot_consistent'])
                self.assertFalse(result['ready_to_flash'])
                self.assertEqual(result['required_unixnu_bytes'], 159991730176)
                with self.assertRaisesRegex(ValueError, 'Mode conflicts'):
                    check_snapshot(root, other, 12, 256, 128)
                with self.assertRaises(ValueError):
                    check_snapshot(root, mode, 12, 256, 180)

    def test_resealed_bad_geometry_and_truncated_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot(root)
            receipt = root / 'SHA256SUMS.json'
            receipt.unlink()
            (root / 'boot_b.img').write_bytes(b'short')
            seal(root)
            with self.assertRaisesRegex(ValueError, 'length differs'):
                check_snapshot(root, 'update', 12, 256, 128)
            data = json.loads(receipt.read_bytes())
            data['files'].pop()
            receipt.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, 'Incomplete'):
                check_snapshot(root, 'update', 12, 256, 128)

    def test_corrupt_gpt_or_mismatched_copies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gpt(root, 0, [('userdata', 4, 32)], 32)
            table = root / 'gpt_lun0_backup_table.bin'
            old = table.read_bytes()
            table.write_bytes(bytes(SECTOR))
            with self.assertRaisesRegex(ValueError, 'table CRC'):
                read_gpt(root, 0)
            header = root / 'gpt_lun0_backup_header.bin'
            saved = header.read_bytes()
            header.write_bytes(saved[:16] + bytes(4) + saved[20:])
            with self.assertRaisesRegex(ValueError, 'header CRC'):
                read_gpt(root, 0)
            gpt(root, 0, [('userdata', 5, 32)], 32)
            header.write_bytes(saved)
            table.write_bytes(old)
            with self.assertRaisesRegex(ValueError, 'GPT differ'):
                read_gpt(root, 0)

    def test_duplicate_overlapping_or_invalid_extents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for extra in [('userdata', 16, 32), ('unixnu', 15, 32), ('unixnu', 16, 33)]:
                gpt(root, 0, [('userdata', 4, 15), extra], 32)
                with self.assertRaises(ValueError):
                    read_gpt(root, 0)
