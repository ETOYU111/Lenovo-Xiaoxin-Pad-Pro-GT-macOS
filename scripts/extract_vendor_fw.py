#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Read-only proprietary vendor firmware extractor & validator for Lenovo TB710FU.

Proprietary Qualcomm / Lenovo firmware blobs are NEVER stored in this repository.
This script extracts them from the user's own TB710FU (via ADB root or a local
unpacked stock image directory) into gitignored `local/firmware/` and validates
magic headers and size bounds against `pins/firmware.lock.toml`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tb710fu_lib.board_data import REPO_ROOT, load_firmware_lock, resolve_host_tool  # noqa: E402


def validate_firmware_file(path: Path, spec: dict[str, Any]) -> tuple[bool, str]:
    if not path.is_file():
        return False, f"Missing file: {path}"
    data = path.read_bytes()
    size = len(data)
    min_b = int(spec.get("min_bytes", 1))
    max_b = int(spec.get("max_bytes", 256 * 1024 * 1024))
    if size < min_b or size > max_b:
        return False, f"Size out of range for {spec['name']}: {size} B (expected {min_b}..{max_b} B)"
    if "magic_hex" in spec:
        expected = bytes.fromhex(spec["magic_hex"])
        if not data.startswith(expected):
            return False, f"Header magic mismatch for {spec['name']}: got {data[:len(expected)].hex()}, expected {spec['magic_hex']}"
    if "magic_ascii" in spec:
        expected = spec["magic_ascii"].encode("ascii")
        if not data.startswith(expected):
            return False, f"ASCII magic mismatch for {spec['name']}: expected prefix '{spec['magic_ascii']}'"
    return True, f"OK ({size} B, sha256={hashlib.sha256(data).hexdigest()[:12]}...)"


def verify_firmware_dir(fw_dir: Path) -> dict[str, Any]:
    lock = load_firmware_lock()
    results: list[dict[str, Any]] = []
    missing_required = 0
    invalid = 0
    receipt_files: list[dict[str, Any]] = []

    for spec in lock.get("firmware", []):
        target = fw_dir / spec["target_rel"]
        req = bool(spec.get("required", False))
        if not target.is_file():
            status = "MISSING_REQUIRED" if req else "MISSING_OPTIONAL"
            if req:
                missing_required += 1
            results.append({"id": spec["id"], "target_rel": spec["target_rel"], "status": status, "detail": "not found"})
            continue
        ok, detail = validate_firmware_file(target, spec)
        if not ok:
            invalid += 1
            results.append({"id": spec["id"], "target_rel": spec["target_rel"], "status": "INVALID", "detail": detail})
        else:
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            results.append({"id": spec["id"], "target_rel": spec["target_rel"], "status": "OK", "detail": detail, "sha256": digest})
            receipt_files.append({"id": spec["id"], "file": spec["target_rel"], "bytes": target.stat().st_size, "sha256": digest})

    return {
        "ok": missing_required == 0 and invalid == 0,
        "missing_required": missing_required,
        "invalid": invalid,
        "results": results,
        "receipt": {"schema_version": 1, "files": receipt_files},
    }


def import_from_local_dir(src_dir: Path, out_dir: Path) -> int:
    lock = load_firmware_lock()
    copied = 0
    for spec in lock.get("firmware", []):
        dst = out_dir / spec["target_rel"]
        candidates = [src_dir / spec["name"], src_dir / spec["target_rel"]]
        for dev_path in spec.get("device_sources", []):
            candidates.append(src_dir / dev_path.lstrip("/"))
        found = next((c for c in candidates if c.is_file()), None)
        if found is None:
            matches = list(src_dir.rglob(spec["name"]))
            if matches:
                found = matches[0]
        if found is not None:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(found, dst)
            copied += 1
    return copied


def pull_from_adb(out_dir: Path) -> int:
    adb_bin = resolve_host_tool("adb") or "adb"
    lock = load_firmware_lock()
    copied = 0
    for spec in lock.get("firmware", []):
        dst = out_dir / spec["target_rel"]
        for dev_path in spec.get("device_sources", []):
            chk = subprocess.run(
                [adb_bin, "shell", f"su -c 'test -f {dev_path} && echo YES'"],
                capture_output=True,
                text=True,
                timeout=8,
            )
            if "YES" in chk.stdout:
                dst.parent.mkdir(parents=True, exist_ok=True)
                raw = subprocess.check_output(
                    [adb_bin, "exec-out", f"su -c 'cat {dev_path}'"],
                    timeout=30,
                )
                dst.write_bytes(raw)
                copied += 1
                break
    return copied


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ver = sub.add_parser("verify", help="Verify extracted firmware files in local/firmware/")
    p_ver.add_argument("--dir", type=Path, default=REPO_ROOT / "local" / "firmware")
    p_ver.add_argument("--json", action="store_true")

    p_dir = sub.add_parser("from-dir", help="Import & verify firmware from a local unpacked stock ROM directory")
    p_dir.add_argument("src_dir", type=Path)
    p_dir.add_argument("--out", type=Path, default=REPO_ROOT / "local" / "firmware")
    p_dir.add_argument("--json", action="store_true")

    p_adb = sub.add_parser("from-adb", help="Read-only pull firmware from a rooted TB710FU over ADB")
    p_adb.add_argument("--out", type=Path, default=REPO_ROOT / "local" / "firmware")
    p_adb.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    target_dir = args.dir if args.cmd == "verify" else args.out
    if args.cmd == "from-dir":
        import_from_local_dir(args.src_dir, target_dir)
    elif args.cmd == "from-adb":
        pull_from_adb(target_dir)

    report = verify_firmware_dir(target_dir)
    if target_dir.is_dir() and report["receipt"]["files"]:
        (target_dir / "SHA256SUMS.json").write_text(
            json.dumps(report["receipt"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        for item in report["results"]:
            print(f"  [{item['status']:16s}] {item['target_rel']:32s} {item['detail']}")
        print(f"Summary: ok={report['ok']} missing_required={report['missing_required']} invalid={report['invalid']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
