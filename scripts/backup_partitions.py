#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Offline backup inventory only. Never connect to a device or generate shell commands."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tb710fu_lib.board_data import REPO_ROOT, load_board  # noqa: E402


def required_files() -> list[str]:
    parts = load_board()['safety']['backup_required_partitions']
    return [f'{p}.img' for p in parts] + [
        f'gpt_lun{lun}_{side}_{kind}.bin' for lun in (0, 4)
        for side in ('primary', 'backup') for kind in ('header', 'table')
    ]


def seal(folder: Path) -> None:
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError('Expected an existing local backup directory')
    entries = []
    for name in required_files():
        p = folder / name
        if p.is_symlink() or not p.is_file() or not p.stat().st_size:
            raise ValueError('Missing, empty or unsafe input: ' + name)
        with p.open('rb') as src:
            digest = hashlib.file_digest(src, 'sha256').hexdigest()
        entries.append({'file': name, 'bytes': p.stat().st_size, 'sha256': digest})
    receipt = {'schema_version': 1, 'device': 'TB710FU', 'files': entries}
    with (folder / 'SHA256SUMS.json').open('x', encoding='utf8') as dest:
        json.dump(receipt, dest, indent=2)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='cmd', required=True)
    subs.add_parser('plan', help='List minimum expected files without device access')
    subs.add_parser('seal', help='Hash existing files only').add_argument('backup_dir', type=Path)
    args = parser.parse_args()
    if args.cmd == 'plan':
        print('\n'.join(required_files()))
    else:
        if not args.backup_dir.resolve().is_relative_to((REPO_ROOT / 'local' / 'backups').resolve()):
            parser.error('Use a private directory under local/backups/')
        try:
            seal(args.backup_dir)
        except (OSError, ValueError):
            print('Cannot seal: check required files and ensure receipt does not already exist.', file=sys.stderr)
            return 1
        print('Local receipt created. This does not prove recoverability or authorize flashing.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
