# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Synthetic ADT tests: no firmware, identifiers or physical device required."""
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from adt_timebase import corrected_copy, inspect_adt  # noqa: E402
from tb710fu_lib.fdt_parser import KNOWN_TB710FU_CPU_LAYOUTS  # noqa: E402


def fixture(rates, layout="x300"):
    def node(name, props, children=()):
        raw = struct.pack("<II", len(props) + 1, len(children))
        for key, value in [(b"name", name + b"\0"), *props]:
            raw += struct.pack("<32sI", key, len(value)) + value + bytes(-len(value) % 4)
        return raw + b"".join(children)

    cpus = [node(f"cpu{i}".encode(), [(b"reg", struct.pack("<I", reg)),
                                      (b"device_type", b"cpu\0"),
                                      (b"timebase-frequency", struct.pack("<I", rate))])
            for i, (reg, rate) in enumerate(zip(KNOWN_TB710FU_CPU_LAYOUTS[layout], rates))]
    # Deliberate non-CPU lookalike: never do a global integer replacement.
    return node(b"device-tree", [(b"compatible", b"qcom,pineapple\0lenovo,tb710fu\0"),
                                 (b"timebase-frequency", struct.pack("<I", 24_000_000))],
                [node(b"cpus", [], cpus)])


class TestTimebase(unittest.TestCase):
    def test_only_cpu_fields_change(self):
        for layout in KNOWN_TB710FU_CPU_LAYOUTS:
            before = fixture([24_000_000] * 6, layout)
            after = corrected_copy(before, layout)
            self.assertEqual(after, fixture([19_200_000] * 6, layout))
            self.assertEqual(sum(a != b for a, b in zip(before, after)), 12)

    def test_refuse_unknown_or_ambiguous_inputs(self):
        good = fixture([24_000_000] * 6)
        for bad in (good[:-1], good + b"junk", good.replace(b"tb710fu", b"unknown"),
                    good.replace(b"cpu1", b"cpu0"), fixture([24_000_000] * 5),
                    good.replace(b"timebase-frequency", b"missing".ljust(18, b"\0"))):
            with self.assertRaises(ValueError):
                inspect_adt(bad)
        for bad in (fixture([19_200_000] * 6), fixture([24_000_000] * 5 + [1]), fixture([24_000_000] * 6, 'x200')):
            with self.assertRaises(ValueError):
                corrected_copy(bad, 'x300')

    def test_cli_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / 'in.adt', Path(tmp) / 'out.adt'
            src.write_bytes(fixture([24_000_000] * 6))
            cmd = [sys.executable, str(SCRIPTS / 'adt_timebase.py'), str(src)]
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)
            self.assertFalse(dst.exists())
            cmd.extend(['--cpu-layout', 'x300', '--output', str(dst)])
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)
            self.assertEqual(dst.read_bytes(), fixture([19_200_000] * 6))
            self.assertEqual(src.read_bytes(), fixture([24_000_000] * 6))
