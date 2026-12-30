# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Synthetic offline tests for backup_android.py (no real device, ADB, or firmware)."""
from __future__ import annotations

import hashlib
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import backup_android  # noqa: E402
from backup_partitions import required_files  # noqa: E402
from device_guard import verify_backup_receipt  # noqa: E402
from install_check import SECTOR, check_snapshot  # noqa: E402


def _be32(val: int) -> bytes:
    return struct.pack('>I', val)


def _pad4(raw: bytes) -> bytes:
    rem = len(raw) % 4
    return raw if rem == 0 else raw + b'\x00' * (4 - rem)


def build_synthetic_fdt(mpidrs: list[int], ram_gib: int = 12) -> bytes:
    """Build a minimal valid DTB v17 matching TB710FU 6-core topology + RAM."""
    strings = bytearray()
    offsets: dict[str, int] = {}

    def str_off(name: str) -> int:
        if name not in offsets:
            offsets[name] = len(strings)
            strings.extend(name.encode('ascii') + b'\x00')
        return offsets[name]

    struct_blk = bytearray()

    def begin_node(name: str) -> None:
        struct_blk.extend(_be32(1))
        struct_blk.extend(_pad4(name.encode('ascii') + b'\x00'))

    def prop(name: str, val: bytes) -> None:
        struct_blk.extend(_be32(3))
        struct_blk.extend(_be32(len(val)))
        struct_blk.extend(_be32(str_off(name)))
        struct_blk.extend(_pad4(val))

    def end_node() -> None:
        struct_blk.extend(_be32(2))

    begin_node('')
    prop('compatible', b'lenovo,tb710fu\x00qcom,pineapple\x00')
    begin_node('memory@80000000')
    prop('device_type', b'memory\x00')
    prop('reg', struct.pack('>QQ', 0x80000000, ram_gib * (1024**3)))
    end_node()
    begin_node('cpus')
    for idx, mpidr in enumerate(mpidrs):
        begin_node(f'cpu@{mpidr:x}')
        prop('device_type', b'cpu\x00')
        prop('reg', _be32(mpidr))
        prop('status', b'okay\x00')
        end_node()
    end_node()
    end_node()
    struct_blk.extend(_be32(9))  # FDT_END

    hdr_size = 40
    off_mem_rsvmap = hdr_size
    rsvmap = struct.pack('>QQ', 0, 0)
    off_dt_struct = off_mem_rsvmap + len(rsvmap)
    off_dt_strings = off_dt_struct + len(struct_blk)
    totalsize = off_dt_strings + len(strings)
    header = struct.pack(
        '>10I',
        0xD00DFEED,
        totalsize,
        off_dt_struct,
        off_dt_strings,
        off_mem_rsvmap,
        17,
        16,
        0,
        len(strings),
        len(struct_blk),
    )
    return header + rsvmap + bytes(struct_blk) + bytes(strings)


def build_disk_bytes(rows: list[tuple[str, int, int]], total_sectors: int) -> bytes:
    """Build a minimal 4 KiB-sector disk image with primary and backup GPT."""
    table = bytearray(SECTOR)
    for i, (name, first, end) in enumerate(rows):
        struct.pack_into(
            '<16s16sQQQ72s',
            table,
            i * 128,
            b'type-guid-16byte',
            bytes([i + 1]) + bytes(15),
            first,
            end,
            0,
            name.encode('utf-16-le'),
        )
    last_usable = total_sectors - 3
    disk = bytearray(total_sectors * SECTOR)

    def write_header(lba: int, peer: int, table_lba: int) -> None:
        h = bytearray(SECTOR)
        struct.pack_into(
            '<8sIIIIQQQQ16sQIII',
            h,
            0,
            b'EFI PART',
            0x10000,
            92,
            0,
            0,
            lba,
            peer,
            4,
            last_usable,
            b'disk-guid-16byte',
            table_lba,
            32,
            128,
            zlib.crc32(table),
        )
        struct.pack_into('<I', h, 16, zlib.crc32(h[:92]))
        disk[lba * SECTOR:(lba + 1) * SECTOR] = h

    write_header(1, total_sectors - 1, 2)
    disk[2 * SECTOR:3 * SECTOR] = table
    disk[(total_sectors - 2) * SECTOR:(total_sectors - 1) * SECTOR] = table
    write_header(total_sectors - 1, 1, total_sectors - 2)
    return bytes(disk)


def make_fake_reader(
    *,
    fdt: bytes,
    corrupt_digest: str | None = None,
    wrong_sysfs_start: str | None = None,
    short_read: bool = False,
):
    """Return a synthetic read(cmd) callback emulating a rooted TB710FU ADB shell."""
    parts = [n[:-4] for n in required_files() if n.endswith('.img')]
    lun0_sectors = 64
    lun0_disk = build_disk_bytes([('userdata', 4, 60)], lun0_sectors)

    lun4_rows = []
    part_payloads: dict[str, bytes] = {}
    part_nodes: dict[str, tuple[str, int]] = {}
    cur_lba = 4
    for idx, pname in enumerate(parts, 1):
        lun4_rows.append((pname, cur_lba, cur_lba))
        payload = (f'PART:{pname}:'.encode('ascii') + bytes([idx])) * (SECTOR // 16)
        payload = payload[:SECTOR].ljust(SECTOR, b'\x5a')
        part_payloads[pname] = payload
        part_nodes[pname] = (f'sde{idx}', cur_lba)
        cur_lba += 1
    lun4_sectors = cur_lba + 8
    lun4_disk = build_disk_bytes(lun4_rows, lun4_sectors)

    def read(cmd: str) -> bytes:
        if cmd == 'cat /sys/firmware/fdt':
            return fdt
        if cmd.startswith('blockdev --getss '):
            return b'4096\n'
        if cmd == 'blockdev --getsize64 /dev/block/sda':
            return f'{len(lun0_disk)}\n'.encode()
        if cmd == 'blockdev --getsize64 /dev/block/sde':
            return f'{len(lun4_disk)}\n'.encode()
        if cmd.startswith('dd if='):
            tokens = dict(t.split('=', 1) for t in cmd.split()[1:] if '=' in t)
            dev = tokens['if']
            skip = int(tokens['skip'])
            count = int(tokens['count'])
            if dev == '/dev/block/sda':
                raw = lun0_disk[skip * SECTOR:(skip + count) * SECTOR]
            elif dev == '/dev/block/sde':
                raw = lun4_disk[skip * SECTOR:(skip + count) * SECTOR]
            elif dev.startswith('/dev/block/by-name/'):
                pname = dev.rsplit('/', 1)[-1]
                raw = part_payloads[pname][skip * SECTOR:(skip + count) * SECTOR]
            else:
                raise ValueError('Unknown dd target: ' + dev)
            return raw[:-1] if short_read else raw
        if cmd.startswith('readlink -f /dev/block/by-name/'):
            pname = cmd.rsplit('/', 1)[-1]
            node, _ = part_nodes[pname]
            return f'/dev/block/{node}\n'.encode()
        if cmd.startswith('cat /sys/class/block/') and cmd.endswith('/start'):
            node = cmd.split('/')[4]
            for pname, (pnode, start_lba) in part_nodes.items():
                if pnode == node:
                    # Linux sysfs start uses 512-byte sectors (8 per 4 KiB LBA)
                    val = start_lba * 8 + (8 if pname == wrong_sysfs_start else 0)
                    return f'{val}\n'.encode()
            raise ValueError('Unknown sysfs node: ' + node)
        if cmd.startswith('blockdev --getsize64 /dev/block/by-name/'):
            pname = cmd.rsplit('/', 1)[-1]
            return f'{len(part_payloads[pname])}\n'.encode()
        if cmd.startswith('sha256sum /dev/block/by-name/'):
            pname = cmd.rsplit('/', 1)[-1]
            digest = hashlib.sha256(part_payloads[pname]).hexdigest()
            if pname == corrupt_digest:
                digest = '0' * 64
            return f'{digest}  /dev/block/by-name/{pname}\n'.encode()
        raise ValueError('Unexpected command: ' + cmd)

    return read


class TestBackupAndroid(unittest.TestCase):
    def test_capture_succeeds_and_seals_verified_snapshot(self) -> None:
        fdt = build_synthetic_fdt([0x000, 0x300, 0x400, 0x500, 0x600, 0x700], ram_gib=12)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'snap_ok'
            backup_android.capture(target, make_fake_reader(fdt=fdt))
            self.assertTrue((target / 'live.dtb').is_file())
            receipt = target / 'SHA256SUMS.json'
            self.assertTrue(receipt.is_file())
            ok, errs = verify_backup_receipt(receipt)
            self.assertTrue(ok, errs)
            manifest = json.loads(receipt.read_text(encoding='utf8'))
            self.assertEqual(manifest['device'], 'TB710FU')
            self.assertEqual(len(manifest['files']), len(required_files()))
            # Synthetic LUN 0 is tiny, so fresh capacity check fails for 128 GiB Data as expected
            with self.assertRaisesRegex(ValueError, 'Not enough nominal space'):
                check_snapshot(target, 'fresh', 12, 256, 128)

    def test_rejects_digest_mismatch(self) -> None:
        fdt = build_synthetic_fdt([0x000, 0x300, 0x400, 0x500, 0x600, 0x700], ram_gib=12)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'snap_bad_hash'
            with self.assertRaisesRegex(ValueError, 'Device digest mismatch'):
                backup_android.capture(target, make_fake_reader(fdt=fdt, corrupt_digest='boot_a'))

    def test_rejects_gpt_sysfs_offset_mismatch(self) -> None:
        fdt = build_synthetic_fdt([0x000, 0x300, 0x400, 0x500, 0x600, 0x700], ram_gib=12)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'snap_bad_off'
            with self.assertRaisesRegex(ValueError, 'Partition offset differs from GPT'):
                backup_android.capture(target, make_fake_reader(fdt=fdt, wrong_sysfs_start='vendor_boot_a'))

    def test_rejects_short_raw_read(self) -> None:
        fdt = build_synthetic_fdt([0x000, 0x300, 0x400, 0x500, 0x600, 0x700], ram_gib=12)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'snap_short'
            with self.assertRaisesRegex(ValueError, 'Short or contaminated raw read'):
                backup_android.capture(target, make_fake_reader(fdt=fdt, short_read=True))

    def test_cli_rejects_path_traversal_and_existing_dir(self) -> None:
        with patch.object(sys, 'argv', ['backup_android.py', '--name', '../escape', '--read-only']):
            with self.assertRaises(SystemExit) as ctx:
                backup_android.main()
            self.assertNotEqual(ctx.exception.code, 0)

        with tempfile.TemporaryDirectory() as tmp:
            fake_repo = Path(tmp)
            existing = fake_repo / 'local' / 'backups' / 'taken'
            existing.mkdir(parents=True)
            with patch.object(backup_android, 'REPO_ROOT', fake_repo):
                with patch.object(sys, 'argv', ['backup_android.py', '--name', 'taken', '--read-only']):
                    with self.assertRaises(SystemExit) as ctx:
                        backup_android.main()
                    self.assertNotEqual(ctx.exception.code, 0)


if __name__ == '__main__':
    unittest.main()
