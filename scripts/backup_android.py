#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Capture a TB710FU boot snapshot with an already authorized, rooted Android ADB session."""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from backup_partitions import required_files, seal  # noqa: E402
from device_guard import verify_backup_receipt  # noqa: E402
from install_check import SECTOR, read_gpt, require  # noqa: E402
from tb710fu_lib.board_data import REPO_ROOT, resolve_host_tool  # noqa: E402
from tb710fu_lib.fdt_parser import inspect_tb710fu_fdt  # noqa: E402


def adb_reader():
    adb = resolve_host_tool('adb')
    require(adb is not None, 'Install Android Platform Tools')

    def run(*args: str) -> bytes:
        return subprocess.run([adb, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              check=True, timeout=180).stdout

    rows = [line.split() for line in run('devices', '-l').decode().splitlines()
            if line.strip() and not line.startswith('List of devices attached')]
    require(len(rows) == 1 and rows[0][1:2] == ['device'], 'Need exactly one authorized ADB device')
    ids = [v.partition(':')[2] for v in rows[0] if re.fullmatch('transport_id:[0-9]+', v)]
    require(len(ids) == 1, 'Need transport ID support; update Platform Tools')

    def query(command: str) -> bytes:
        return run('-t', ids[0], 'exec-out', command)

    def prop(key: str) -> str:
        return query('getprop ' + key).decode().strip().lower()

    require(re.fullmatch(r'(?:lenovo[ _-]+)?tb710fu', prop('ro.product.model')) is not None,
            'ADB model mismatch; no snapshot taken')
    require(prop('ro.board.platform') in ('pineapple', 'pineappleq', 'sm8650'), 'ADB platform mismatch')
    require(prop('ro.boot.slot_suffix') in ('_a', '_b'), 'Unknown active slot')
    require(prop('ro.boot.flash.locked') in ('0', '1'), 'Unknown lock status')

    def root_read(cmd: str) -> bytes:
        return query("su -c '" + cmd + "'")

    require(root_read('id -u').strip() == b'0', 'An existing authorized root session is required')
    return root_read


def capture(folder: Path, read) -> None:
    folder.mkdir(parents=True, exist_ok=False, mode=0o700)

    def save(name: str, data: bytes) -> None:
        with (folder / name).open('xb') as f:
            f.write(data)

    fdt = read('cat /sys/firmware/fdt')
    info = inspect_tb710fu_fdt(fdt)
    require(info['cpu']['matched'] and info['detected_ram_gib'] in (8, 12), 'FDT topology not recognized')
    save('live.dtb', fdt)
    print('FDT layout:', info['cpu']['layout'], 'RAM estimate (GiB):', info['detected_ram_gib'])

    def blocks(device: str, start: int, count: int) -> bytes:
        data = read(f'dd if={device} bs=4096 skip={start} count={count} 2>/dev/null')
        require(len(data) == count * SECTOR, 'Short or contaminated raw read')
        return data

    for lun, device in [(0, '/dev/block/sda'), (4, '/dev/block/sde')]:
        require(read('blockdev --getss ' + device).strip() == b'4096', 'Unexpected logical sector size')
        capacity = int(read('blockdev --getsize64 ' + device).strip())
        require(capacity > 4 * SECTOR and capacity % SECTOR == 0, 'Invalid LUN size')
        last = capacity // SECTOR - 1
        for side, lba, peer in [('primary', 1, last), ('backup', last, 1)]:
            h = blocks(device, lba, 1)
            require(h[:8] == b'EFI PART' and struct.unpack_from('<QQ', h, 24) == (lba, peer), 'Invalid GPT address')
            require(zlib.crc32(h[:16] + bytes(4) + h[20:92]) == struct.unpack_from('<I', h, 16)[0],
                    'GPT header checksum failed')
            base, n, width = struct.unpack_from('<QII', h, 72)
            require(0 < n <= 1024 and width == 128, 'Unsupported GPT format')
            sectors = (n * width + SECTOR - 1) // SECTOR
            require(base == 2 if side == 'primary' else last - sectors - 1 <= base <= last - sectors,
                    'Unexpected GPT placement')
            save(f'gpt_lun{lun}_{side}_header.bin', h)
            save(f'gpt_lun{lun}_{side}_table.bin', blocks(device, base, sectors))
        sizes = read_gpt(folder, lun)
        require(('userdata' if lun == 0 else 'boot_a') in sizes, 'Unexpected UFS LUN mapping')

    names = [n for n in required_files() if n.endswith('.img')]
    require(all(0 < sizes.get(n[:-4], 0) <= 256 * 1024**2 for n in names), 'Unexpected boot partition size')
    require(shutil.disk_usage(folder).free > sum(sizes[n[:-4]] for n in names) + 64 * 1024**2,
            'Insufficient host space')
    table = (folder / 'gpt_lun4_primary_table.bin').read_bytes()
    extents = {table[i+56:i+128].decode('utf-16-le').rstrip('\0'): struct.unpack_from('<Q', table, i+32)[0]
               for i in range(0, len(table), 128) if table[i:i+16] != bytes(16)}
    for name in names:
        dev = '/dev/block/by-name/' + name[:-4]
        resolved = read('readlink -f ' + dev).strip()
        require(re.fullmatch(rb'/dev/block/sde[0-9]+', resolved) is not None, 'Unexpected boot LUN')
        block = resolved.decode('ascii').split('/')[-1]
        # Linux sysfs start is in 512-byte units even on a 4 KiB logical disk.
        require(int(read(f'cat /sys/class/block/{block}/start')) * 512 == extents[name[:-4]] * SECTOR,
                'Partition offset differs from GPT')
        size = sizes[name[:-4]]
        require(int(read('blockdev --getsize64 ' + dev).strip()) == size, 'Partition size differs from GPT')
        data = blocks(dev, 0, size // SECTOR)
        expected = read('sha256sum ' + dev).split()
        require(expected and expected[0] == hashlib.sha256(data).hexdigest().encode(), 'Device digest mismatch')
        save(name, data)
        print('Verified:', name)
    seal(folder)
    require(verify_backup_receipt(folder / 'SHA256SUMS.json')[0], 'Host receipt failed verification')
    print('Boot snapshot complete. Personal files, OS data and recovery tools are NOT included.')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name', required=True, help='New directory name under local/backups')
    parser.add_argument('--read-only', action='store_true', required=True, help='Explicitly request ADB reads')
    args = parser.parse_args()
    if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,47}', args.name):
        parser.error('Use a simple local backup name')
    try:
        folder = REPO_ROOT / 'local' / 'backups' / args.name
        require(not folder.exists() and not folder.is_symlink(), 'Use a fresh folder name')
        capture(folder, adb_reader())
    except (OSError, ValueError, subprocess.SubprocessError, IndexError, struct.error):
        parser.exit(1, 'STOP: backup incomplete. Check ADB identity, root access, layout and free space. '
                       'Never use partial files as a recovery set.\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
