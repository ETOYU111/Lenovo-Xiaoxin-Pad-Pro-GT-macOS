#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Read display and GPU counters from one explicitly identified TB710FU XNU console."""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect_logs import counters  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', required=True, help='Exact port selected locally')
    parser.add_argument('--cmd', choices=['disp', 'gpu'], required=True)
    args = parser.parse_args()
    try:
        import serial
        from serial.tools.list_ports import comports
    except ImportError:
        print('Install pyserial locally to use this optional tool.', file=sys.stderr)
        return 1
    try:
        matches = [p for p in comports() if (p.vid, p.pid) == (0x1209, 1)]
        if (len(matches) != 1 or matches[0].device != args.port or
                not (matches[0].serial_number or '').startswith('TB710FUCDC')):
            print('Unique matching XNU console not found; no query sent.', file=sys.stderr)
            return 1
        with serial.Serial(matches[0].device, 115200, timeout=0.1, write_timeout=1) as port:
            port.dtr = port.rts = True
            time.sleep(0.15)
            port.reset_input_buffer()
            port.write((args.cmd + '\r\n').encode('ascii'))
            end = time.monotonic() + 3
            data = bytearray()
            while time.monotonic() < end and len(data) < 2**20:
                data.extend(port.read(4096))
    except (OSError, ValueError):
        print('Local console unavailable; no raw output printed.', file=sys.stderr)
        return 1
    values = counters(data.decode('utf8', 'replace'))
    print(json.dumps(values))
    return 0 if values else 1


if __name__ == '__main__':
    raise SystemExit(main())
