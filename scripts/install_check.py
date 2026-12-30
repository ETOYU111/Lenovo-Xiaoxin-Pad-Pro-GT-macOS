#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Offline TB710FU installation checkpoints. Never open a device or generate write commands."""
from __future__ import annotations

import argparse
import json
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backup_partitions import required_files  # noqa: E402
from device_guard import verify_backup_receipt  # noqa: E402
from tb710fu_lib.memory_map import GIB, min_unixnu_bytes_for_data_seed  # noqa: E402
from tb710fu_lib.board_data import load_sku_profile  # noqa: E402

SECTOR = 4096


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def read_gpt(folder: Path, lun: int) -> dict[str, int]:
    """Check both GPT snapshots. Return byte capacities, never IDs, flags or write locations."""
    copies = []
    for side in ('primary', 'backup'):
        prefix = folder / f'gpt_lun{lun}_{side}'
        header = prefix.with_name(prefix.name + '_header.bin')
        entries = prefix.with_name(prefix.name + '_table.bin')
        require(not header.is_symlink() and not entries.is_symlink() and header.is_file()
                and entries.is_file(), 'Missing or unsafe GPT snapshot')
        require(header.stat().st_size == SECTOR, 'Expected a single 4 KiB GPT header sector')
        h = header.read_bytes()
        require(h[:8] == b'EFI PART', 'Bad GPT magic')
        revision, size, crc, reserved = struct.unpack_from('<IIII', h, 8)
        require(revision == 0x10000 and size == 92 and reserved == 0, 'Unsupported GPT header')
        require(zlib.crc32(h[:16] + bytes(4) + h[20:size]) == crc, 'GPT header CRC mismatch')
        here, peer, first, last, guid, table_lba, count, width, checksum = struct.unpack_from('<QQQQ16sQIII', h, 24)
        require(0 < count <= 1024 and width == 128 and first <= last and guid != bytes(16), 'Bad GPT layout')
        sectors = (count * width + SECTOR - 1) // SECTOR
        require(entries.stat().st_size == sectors * SECTOR, 'GPT table must include whole sectors')
        if side == 'primary':
            require(here == 1 and 1 < table_lba and table_lba + sectors <= first and last < peer,
                    'Primary GPT metadata overlaps usable space')
        else:
            require(peer == 1 and last < table_lba and table_lba + sectors <= here,
                    'Backup GPT metadata overlaps usable space')
        table = entries.read_bytes()[:count * width]
        require(zlib.crc32(table) == checksum, 'GPT table CRC mismatch')
        copies.append((max(here, peer), first, last, guid, count, table))
    require(copies[0] == copies[1], 'Primary and backup GPT differ')
    ranges = []
    capacities = {}
    for offset in range(0, len(table), width):
        if table[offset:offset + 16] == bytes(16):
            continue
        start, end = struct.unpack_from('<QQ', table, offset + 32)
        name = table[offset + 56:offset + width].decode('utf-16-le').rstrip('\0')
        require(name and '\0' not in name and name not in capacities, 'Ambiguous GPT partition name')
        require(first <= start <= end <= last, 'Partition outside usable LBAs')
        capacities[name] = (end + 1 - start) * SECTOR
        ranges.append((start, end))
    ranges.sort()
    require(all(a[1] < b[0] for a, b in zip(ranges, ranges[1:])), 'GPT partition overlap')
    return capacities


def check_snapshot(folder: Path, mode: str, ram: int, storage: int, data: int) -> dict:
    require(mode in ('fresh', 'update') and data > 0, 'Invalid mode or Data capacity')
    profile = load_sku_profile(ram_gib=ram, storage_gib=storage)
    receipt = folder / 'SHA256SUMS.json'
    require(receipt.is_file() and not receipt.is_symlink() and receipt.stat().st_size <= 1024**2,
            'Missing or invalid receipt')
    manifest = json.loads(receipt.read_bytes())
    require(isinstance(manifest, dict) and manifest.get('device') == 'TB710FU', 'Wrong receipt device')
    rows = manifest.get('files')
    require(isinstance(rows, list) and all(isinstance(r, dict) and isinstance(r.get('file'), str) for r in rows),
            'Malformed receipt entries')
    names = {r['file'] for r in rows}
    require(len(names) == len(rows) and set(required_files()) <= names, 'Incomplete or duplicate backup list')
    require(verify_backup_receipt(receipt)[0], 'Backup hash or file size mismatch')
    user, boot = read_gpt(folder, 0), read_gpt(folder, 4)
    for file in required_files():
        if file.endswith('.img'):
            require(boot.get(file[:-4]) == (folder / file).stat().st_size, 'Boot backup length differs from GPT')
    require('userdata' in user, 'Missing Android userdata')
    require(('unixnu' in user) == (mode == 'update'), 'Mode conflicts with unixnu presence; stop and classify layout')
    needed = min_unixnu_bytes_for_data_seed(data)
    minimum = profile['storage']['min_android_userdata_gib'] * GIB
    if mode == 'fresh':
        require(user['userdata'] >= minimum + needed, 'Not enough nominal space for Android and macOS')
    else:
        require(user['unixnu'] >= needed, 'Existing unixnu too small; do not resize as an update')
        require(user['userdata'] >= minimum, 'Android userdata below profile minimum')
    return {'mode': mode, 'snapshot_consistent': True, 'android_partition_gib': round(user['userdata'] / GIB, 3),
            'existing_unixnu_bytes': user.get('unixnu'), 'required_unixnu_bytes': needed,
            'data_gib': data, 'ready_to_flash': False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, help='Private folder containing the sealed backup')
    parser.add_argument('--mode', choices=['fresh', 'update'], required=True)
    parser.add_argument('--ram-gib', type=int, choices=[8, 12], required=True)
    parser.add_argument('--storage-gib', type=int, choices=[128, 256], required=True)
    parser.add_argument('--data-gib', type=int, required=True)
    args = parser.parse_args()
    try:
        result = check_snapshot(args.folder, args.mode, args.ram_gib, args.storage_gib, args.data_gib)
    except (OSError, UnicodeError, json.JSONDecodeError):
        parser.exit(1, 'STOP: missing, unreadable or invalid local snapshot.\n')
    except ValueError as exc:
        parser.exit(1, f'STOP: {exc}\n')
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
