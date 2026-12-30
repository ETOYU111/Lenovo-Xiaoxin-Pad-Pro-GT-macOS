#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Build a local issue summary from fixed counters. Never copy log lines or filenames."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_prereqs import run_prereqs  # noqa: E402

# A field is considered only on its corresponding driver record, never in free text.
FIELDS = {
    'TB710FU GopDisplay: vblank ': ('hz', 'interval_ns'),
    'TB710FU GopDisplay: panel ': ('measured_hz', 'boot_vsync'),
    'TB710FU GopDisplay: swap ': ('flips', 'latches', 'retires'),
    'TB710FU GopDisplay: formats ': ('direct',),
    'TB710FU A750: metal ': ('opens', 'grants'),
}
LIMITS = {'hz': 240, 'boot_vsync': 240, 'measured_hz': 240, 'interval_ns': 100_000_000}
SKUS = ('8gb-128gb', '8gb-256gb', '12gb-256gb')


def counters(text: str) -> dict[str, int]:
    result = {}
    for line in text.splitlines():
        for prefix, names in FIELDS.items():
            if not line.startswith(prefix):
                continue
            for item in line[len(prefix):].split():
                key, _, value = item.partition('=')
                if key in names and re.fullmatch('[0-9]{1,9}', value) and int(value) <= LIMITS.get(key, 99_999_999):
                    result[key] = int(value)
    return result


def collect_sanitized_report(*, log_files: list[Path] | None = None, sku: str | None = None) -> dict:
    if sku is not None and sku not in SKUS:
        raise ValueError('Unsupported SKU')
    checks = run_prereqs(probe_hw=False)
    totals = {key: int(checks['counts'][key]) for key in ('PASS', 'WARN', 'FAIL', 'INFO')}
    samples = []
    for path in log_files or []:
        if path.is_symlink() or not path.is_file():
            raise ValueError('Expected a local log file')
        with path.open('rb') as f:
            f.seek(max(0, f.seek(0, 2) - 2**20))
            samples.append(counters(f.read(2**20).decode('utf8', 'replace')))
    allowed = {name for fields in FIELDS.values() for name in fields}
    clean = all(k in allowed and type(v) is int and 0 <= v <= LIMITS.get(k, 99_999_999)
                for sample in samples for k, v in sample.items())
    if not clean:
        raise ValueError('Unexpected diagnostic field')
    return {'sku': sku, 'host_check_counts': totals, 'last_counters_per_log': samples,
            'privacy_audit_passed': True, 'manual_review_required': True}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sku', choices=SKUS)
    parser.add_argument('--log', type=Path, action='append', help='Read final 1 MiB; no log text is echoed')
    args = parser.parse_args()
    try:
        report = collect_sanitized_report(log_files=args.log, sku=args.sku)
    except (OSError, ValueError):
        print('Could not produce a safe summary. Check inputs locally.', file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
