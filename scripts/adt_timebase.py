#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check a standalone TB710FU Apple Device Tree; optionally create a corrected copy."""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tb710fu_lib.board_data import load_board  # noqa: E402
from tb710fu_lib.fdt_parser import KNOWN_TB710FU_CPU_LAYOUTS  # noqa: E402

MAX_BYTES = 4 * 1024 * 1024
HARDWARE_HZ = load_board()["cpu"]["timebase_hz"]


def inspect_adt(data: bytes) -> tuple[str, list[int], list[int]]:
    """Return CPU layout, six hardware frequencies and their byte offsets, in CPU order."""
    if not 8 <= len(data) <= MAX_BYTES:
        raise ValueError("Expected a standalone ADT, not a boot image")
    pos = 0
    cpus: dict[bytes, tuple[int, int, int]] = {}
    seen: set[tuple[bytes, ...]] = set()

    def node(parent: tuple[bytes, ...]) -> None:
        nonlocal pos
        if len(parent) >= 64 or pos + 8 > len(data):
            raise ValueError("Truncated or excessively deep ADT")
        count, children = struct.unpack_from("<II", data, pos)
        pos += 8
        props: dict[bytes, tuple[int, int]] = {}
        for _ in range(count):
            if pos + 36 > len(data):
                raise ValueError("Truncated ADT property header")
            key, size = struct.unpack_from("<32sI", data, pos)
            pos += 36
            key = key.split(b"\0", 1)[0]
            size &= 0xFFFFFF  # high byte contains ADT property flags
            if not key or key in props or pos + size > len(data):
                raise ValueError("Invalid or duplicate ADT property")
            props[key] = (pos, size)
            pos += (size + 3) & ~3

        def value(key: bytes) -> bytes:
            start, length = props.get(key, (0, 0))
            return data[start:start + length]

        name = value(b"name").rstrip(b"\0")
        path = parent + (name,)
        if not name or b"\0" in name or path in seen:
            raise ValueError("Missing or ambiguous ADT node name")
        seen.add(path)
        if not parent and (name != b"device-tree" or b"lenovo,tb710fu" not in value(b"compatible").split(b"\0")):
            raise ValueError("Not a TB710FU ADT")
        if parent == (b"device-tree", b"cpus"):
            reg, freq = value(b"reg"), value(b"timebase-frequency")
            if value(b"device_type").rstrip(b"\0") != b"cpu" or len(reg) != 4 or len(freq) != 4:
                raise ValueError("Expected CPU with u32 reg and timebase-frequency")
            cpus[name] = (int.from_bytes(reg, "little"), int.from_bytes(freq, "little"),
                          props[b"timebase-frequency"][0])
        for _ in range(children):
            node(path)

    node(())
    names = [f"cpu{i}".encode() for i in range(6)]
    if pos != len(data) or set(cpus) != set(names):
        raise ValueError("Unexpected ADT length or CPU set")
    regs, rates, offsets = zip(*(cpus[name] for name in names))
    for layout, expected in KNOWN_TB710FU_CPU_LAYOUTS.items():
        if regs == expected:
            return layout, list(rates), list(offsets)
    raise ValueError("Unknown CPU layout or order; do not guess the MPIDRs")


def corrected_copy(data: bytes, layout: str) -> bytes:
    actual, rates, offsets = inspect_adt(data)
    if actual != layout or rates != [24_000_000] * 6:
        raise ValueError("Correction requires a matching layout and six 24 MHz source fields")
    result = bytearray(data)
    for offset in offsets:
        struct.pack_into("<I", result, offset, HARDWARE_HZ)
    return bytes(result)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("adt", type=Path, help="Extracted kernel.macho.adt (not Android DTB)")
    parser.add_argument("--cpu-layout", choices=KNOWN_TB710FU_CPU_LAYOUTS, help="Layout verified on this device")
    parser.add_argument("--output", type=Path, help="New standalone .adt file; never overwrites an existing file")
    args = parser.parse_args()
    if args.output and (not args.cpu_layout or args.output.suffix != ".adt"):
        parser.error("--output requires a new .adt path and --cpu-layout")
    try:
        with args.adt.open("rb") as src:
            data = src.read(MAX_BYTES + 1)
        layout, rates, _ = inspect_adt(data)
        print(f"TB710FU layout={layout} CPU timebase-frequency (Hz): {rates}")
        if args.cpu_layout and layout != args.cpu_layout:
            raise ValueError("Layout mismatch with --cpu-layout")
        if args.output:
            result = corrected_copy(data, args.cpu_layout)
            with args.output.open("xb") as dest:
                dest.write(result)
            print("Created a standalone ADT copy only; repack and verify separately.")
        elif rates != [HARDWARE_HZ] * 6:
            raise ValueError(f"Expected {HARDWARE_HZ} Hz on each CPU")
    except (ValueError, OSError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
