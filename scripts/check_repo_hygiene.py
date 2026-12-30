#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Repository compliance, zero-binary-redistribution, syntax, lockfile, and doc-link hygiene checker.

Modeled on onepluspad-2pro-macos `tools/pr-check` and OPPO-Pad-Mini `check_pr_hygiene.py`.
"""
from __future__ import annotations

import argparse
import ast
import json
import plistlib
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sku_profile import build_sku_bundle  # noqa: E402
from tb710fu_lib.board_data import (  # noqa: E402
    REPO_ROOT,
    list_sku_profiles,
    load_board,
    load_bootarg_registry,
    load_firmware_lock,
    load_upstream_lock,
)
from tb710fu_lib.boot_args import validate_registry  # noqa: E402

SKIP_DIRS = {".git", ".work", "work", "out", "local", "build", "__pycache__"}
MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)#\s]+)(?:#[^)\s]*)?\)")
PRIVATE_TEXT = {
    "personal path": re.compile(r"(?i)(?:\b[A-Z]:[\\/]|/(?:Users|home)/)[^<\s]"),
    "token": re.compile(r"(?i)\b(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{16,}|\bAKIA[0-9A-Z]{16}"),
    "private key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----"),
    "identity": re.compile(r"(?i)\b(?:serial(?:no|_number)?|ecid|udid|unique[_-]chip[_-]id|ssid)[\"']?\s*[:=]\s*[\"']?[\w-]{6,}"),
    "MAC": re.compile(r"(?i)\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b"),
    "UUID": re.compile(r"(?i)\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b"),
    "embedded credential": re.compile(r"(?i)https?://[^/\s]+@|\b(?:password|access_token)[\"']?\s*[:=]\s*[\"']?[\w-]{5,}|\bAuthorization:\s*Bearer\s+\S+"),
    "personal email": re.compile(r"(?i)\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b"),
}
ALLOWED_EXTENSIONS = {'.py', '.md', '.toml', '.sh'}
ALLOWED_FILES = {'LICENSE', '.gitignore', 'LICENSES/BSD-2-Clause-Patent.txt', 'LICENSES/MIT.txt',
                 'boards/tb710fu/hidpi/DisplayVendorID-610/DisplayProductID-710f',
                 '.github/workflows/ci-verify.yml', '.github/ISSUE_TEMPLATE/bug_report.yml'}


def check_public_file(rel: str, raw: bytes) -> list[str]:
    path = Path(rel)
    if any(part in SKIP_DIRS for part in path.parts):
        return [f"Private directory in release: {rel}"]
    if rel not in ALLOWED_FILES and (path.suffix not in ALLOWED_EXTENSIONS or
                                     path.name.endswith('.local.toml') or path.name == 'local.toml'):
        return [f"Not a public source file: {rel}"]
    if len(raw) > 512 * 1024 or b'\0' in raw:
        return [f"Unexpected large or binary file: {rel}"]
    try:
        text = raw.decode('utf8')
    except UnicodeDecodeError:
        return [f"Not UTF-8: {rel}"]
    return [f"Possible {label} in {rel}" for label, pattern in PRIVATE_TEXT.items() if pattern.search(text)]


HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def run_hygiene_audit(root: Path = REPO_ROOT) -> dict[str, Any]:
    errors: list[str] = []
    checked_files = 0

    # A forced add or staged content can differ from the working tree. An extracted
    # source ZIP has no .git, so only scan its files in that case.
    if (root / '.git').exists():
        entries = subprocess.check_output(['git', 'ls-files', '--stage', '-z'], cwd=root)
        for item in entries.split(b'\0'):
            if not item:
                continue
            metadata, name = item.split(b'\t', 1)
            mode, oid, stage = metadata.split()
            if mode not in (b'100644', b'100755') or stage != b'0':
                errors.append('Unsupported Git entry or unresolved conflict')
                continue
            blob = subprocess.check_output(['git', 'cat-file', 'blob', oid.decode('ascii')], cwd=root)
            errors.extend(check_public_file(name.decode('utf8'), blob))

    for p in root.rglob("*"):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        if p.is_symlink():
            errors.append("Symlink not allowed in public tree")
            continue
        if not p.is_file():
            continue
        checked_files += 1
        rel = p.relative_to(root).as_posix()

        if p.stat().st_size > 512 * 1024:
            errors.append(f"Source file too large: {rel}")
            continue
        raw = p.read_bytes()
        findings = check_public_file(rel, raw)
        if findings:
            errors.extend(findings)
            continue
        text = raw.decode('utf8')

        # 4. Syntax checks by file type
        if p.suffix == ".py":
            try:
                ast.parse(text, filename=rel)
            except SyntaxError as exc:
                errors.append(f"Python syntax error in {rel}:{exc.lineno}: {exc.msg}")
            if "SPDX-License-Identifier:" not in "\n".join(text.splitlines()[:5]):
                errors.append(f"Missing SPDX-License-Identifier header in {rel}")
        elif p.suffix == ".toml":
            try:
                tomllib.loads(text)
            except tomllib.TOMLDecodeError as exc:
                errors.append(f"TOML syntax error in {rel}: {exc}")
        elif p.suffix == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"JSON syntax error in {rel}: {exc}")
        elif p.suffix == ".plist" or p.name.startswith("DisplayProductID-"):
            try:
                plistlib.loads(raw)
            except Exception as exc:
                errors.append(f"Plist parse error in {rel}: {exc}")
        elif p.suffix == ".md":
            # Verify all local relative Markdown links resolve to real files/directories
            for m in MD_LINK_RE.finditer(text):
                target = m.group(1)
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                resolved = (p.parent / target).resolve()
                if not resolved.exists():
                    errors.append(f"Broken relative link in {rel}: '{target}'")

    # 5. Lockfile integrity checks
    try:
        up = load_upstream_lock(root / "pins" / "upstream.lock.toml")
        if not HEX64_RE.match(up["target"]["apple_kernelcache_sha256"]):
            errors.append("Invalid apple_kernelcache_sha256 in pins/upstream.lock.toml")
        for key, repo in up.get("repos", {}).items():
            if not HEX40_RE.match(repo.get("commit", "")):
                errors.append(f"Repo '{key}' in pins/upstream.lock.toml does not pin a full 40-char commit SHA")
            if not repo.get("url", "").startswith("https://"):
                errors.append(f"Repo '{key}' in pins/upstream.lock.toml must use https:// URL")
    except Exception as exc:
        errors.append(f"Upstream lock check failed: {exc}")

    try:
        fw = load_firmware_lock(root / "pins" / "firmware.lock.toml")
        if not fw.get("firmware"):
            errors.append("pins/firmware.lock.toml has no [[firmware]] entries")
    except Exception as exc:
        errors.append(f"Firmware lock check failed: {exc}")

    # 6. Board, boot-arg registry, and all SKU memory-map proofs
    try:
        board = load_board(root / "boards" / "tb710fu" / "board.toml")
        reg = load_bootarg_registry(root / "boards" / "tb710fu" / "bootargs.toml")
        errors.extend(validate_registry(reg, board))
        for sku_id in list_sku_profiles(root / "boards" / "tb710fu" / "profiles"):
            ram_s, sto_s = sku_id.replace("gb", "").split("-")
            build_sku_bundle(ram_gib=int(ram_s), storage_gib=int(sto_s))
    except Exception as exc:
        errors.append(f"Board/SKU validation failed: {exc}")

    return {
        "ok": len(errors) == 0,
        "checked_files": checked_files,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    res = run_hygiene_audit()
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    elif res["ok"]:
        print(f"PASS: Repository hygiene audit clean ({res['checked_files']} files checked, 0 errors)")
    else:
        print(f"FAIL: Repository hygiene audit found {len(res['errors'])} error(s):", file=sys.stderr)
        for e in res["errors"]:
            print(f"  - {e}", file=sys.stderr)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
