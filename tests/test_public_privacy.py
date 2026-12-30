# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Synthetic tests: use no real logs, personal paths, device data or secrets."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from check_repo_hygiene import check_public_file  # noqa: E402
from collect_logs import collect_sanitized_report, counters  # noqa: E402


class PublicPrivacy(unittest.TestCase):
    def test_log_is_not_copied(self):
        sample = 'SYNTHETIC_PRIVATE_MARKER'
        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / (sample + '.log')
            source.write_text('\n'.join([
                json.dumps(dict.fromkeys(['unique_chip_id', 'SSID', 'password'], sample)),
                'Darwin ' + sample + '.local', 'Authorization: ' + 'Bearer ' + sample,
                'E' + ':/' + sample + ' Name/private/', 'github_' + 'pat_' + sample,
                'TB710FU GopDisplay: vblank count=12 interval_ns=8333166 hz=120 ' + sample,
                'TB710FU GopDisplay: swap flips=93 retires=92',
                'TB710FU GopDisplay: formats direct=92',
                'TB710FU A750: metal opens=3 grants=3',
                'TB710FU GopDisplay: vblank hz=9999',
            ]), encoding='utf8')
            report = collect_sanitized_report(log_files=[source])
            self.assertNotIn(sample, json.dumps(report))
            self.assertEqual(report['last_counters_per_log'], [dict(
                interval_ns=8333166, hz=120, flips=93, retires=92, direct=92, opens=3, grants=3)])
            self.assertTrue(report['manual_review_required'])

    def test_no_free_text_metadata(self):
        with self.assertRaises(ValueError):
            collect_sanitized_report(sku='unexpected note')
        with patch('collect_logs.run_prereqs', return_value={
                'checks': [{'message': 'private path'}],
                'counts': {'PASS': 2, 'FAIL': 0, 'INFO': 1, 'WARN': 1}}) as probe:
            report = collect_sanitized_report()
        probe.assert_called_once_with(probe_hw=False)
        self.assertNotIn('private path', json.dumps(report))
        self.assertEqual(counters('other app: hz=123\nTB710FU GopDisplay: vblank hz=0x40'), {})

    def test_reject_private_material(self):
        for path in ['local/cache.py', 'out/test.md', '.env', 'test.ips', 'note.p8',
                     'firmware.img', 'x.local.toml', '.github/workflows/publish.yml']:
            self.assertTrue(check_public_file(path, b'example'))
        for value in ['github_' + 'pat_' + 'A' * 30, '-----BEGIN ' + 'PRIVATE KEY-----',
                      'serial' + '=EXAMPLE012345', 'C' + ':/Private Name/example',
                      ':'.join(['ab'] * 6), 'abc' + '@example.invalid', 'x' * 600000]:
            self.assertTrue(check_public_file('sample.md', value.encode()))

    def test_host_only_ci(self):
        workflows = ROOT / '.github' / 'workflows'
        self.assertEqual([f.name for f in workflows.iterdir()], ['ci-verify.yml'])
        ci = (workflows / 'ci-verify.yml').read_text(encoding='utf8')
        self.assertIn('contents: read', ci)
        self.assertIn('persist-credentials: false', ci)
        for phrase in ('upload-artifact', 'contents: write', 'secrets.', 'pull_request_target', 'gh release'):
            self.assertNotIn(phrase, ci)
