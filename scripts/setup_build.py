#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Bootstrap a reproducible TB710FU macOS 27.3 build workspace from pins/upstream.lock.toml.

Clones and verifies exact locked commit SHAs for:
  - UniXNU/UniXNU
  - limingerf/UniXNU-tb710fu
  - UniXNU/Adreno740
  - limingerf/unixnu-tb710uefi (A/B dual-slot OR single-slot ESP)
And writes a verified SKU bundle (`8gb-256gb` / `8gb-128gb` / `12gb-256gb`) into the workspace.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sku_profile import build_sku_bundle, write_sku_bundle  # noqa: E402
from tb710fu_lib.board_data import REPO_ROOT, load_upstream_lock  # noqa: E402


def build_git_cmd(args: list[str], *, proxy: str | None = None, use_openssl: bool = False) -> list[str]:
    cmd = ["git", "-c", "core.longpaths=true"]
    if use_openssl:
        cmd.extend(["-c", "http.sslBackend=openssl"])
    if proxy:
        cmd.extend(["-c", f"http.proxy={proxy}", "-c", f"https.proxy={proxy}"])
    cmd.extend(args)
    return cmd


def plan_workspace(
    *,
    work_dir: Path,
    uefi_mode: str = "ab-slot",
    include_linux_ref: bool = False,
) -> list[dict[str, str]]:
    """Return the exact list of pinned repositories and target directories."""
    lock = load_upstream_lock()
    repos = lock["repos"]
    selected_keys = ["unixnu", "tb710fu_board", "adreno740"]
    selected_keys.append("tb710fu_uefi_ab" if uefi_mode == "ab-slot" else "tb710fu_uefi_single_slot")
    if include_linux_ref:
        selected_keys.append("linux_reference")

    entries: list[dict[str, str]] = []
    for key in selected_keys:
        info = repos[key]
        entries.append({
            "key": key,
            "url": info["url"],
            "commit": info["commit"],
            "branch": info.get("branch", "main"),
            "dest": str(work_dir / key),
            "role": info["role"],
        })
    return entries


def checkout_pinned(entry: dict[str, str], *, proxy: str | None, use_openssl: bool) -> str:
    dest = Path(entry["dest"])
    commit = entry["commit"]
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            build_git_cmd(["init", str(dest)], proxy=proxy, use_openssl=use_openssl),
            check=True,
        )
        subprocess.run(
            build_git_cmd(["-C", str(dest), "remote", "add", "origin", entry["url"]], proxy=proxy, use_openssl=use_openssl),
            check=True,
        )
    subprocess.run(
        build_git_cmd(["-C", str(dest), "fetch", "--depth", "1", "origin", commit], proxy=proxy, use_openssl=use_openssl),
        check=True,
    )
    subprocess.run(
        build_git_cmd(["-C", str(dest), "checkout", "--detach", "FETCH_HEAD"], proxy=proxy, use_openssl=use_openssl),
        check=True,
    )
    actual = subprocess.check_output(["git", "-C", str(dest), "rev-parse", "HEAD"], text=True).strip()
    if actual != commit:
        raise RuntimeError(f"Commit mismatch for {entry['key']}: got {actual}, expected {commit}")
    return actual


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work-dir", type=Path, default=REPO_ROOT / "work")
    ap.add_argument("--ram-gib", type=int, default=8, choices=[8, 12])
    ap.add_argument("--storage-gib", type=int, default=256, choices=[128, 256])
    ap.add_argument("--cpu-layout", default=None)
    ap.add_argument("--uefi-mode", choices=["ab-slot", "single-slot"], default="ab-slot")
    ap.add_argument("--include-linux-ref", action="store_true")
    ap.add_argument("--proxy", default=None, help="Optional HTTP/HTTPS proxy URL (e.g. http://127.0.0.1:7897)")
    ap.add_argument("--openssl", action="store_true", help="Force git http.sslBackend=openssl (helpful on Windows behind proxy)")
    ap.add_argument("--execute", action="store_true", help="Actually clone/fetch repositories (default is dry-run plan)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    plan = plan_workspace(
        work_dir=args.work_dir,
        uefi_mode=args.uefi_mode,
        include_linux_ref=args.include_linux_ref,
    )
    sku_bundle = build_sku_bundle(
        ram_gib=args.ram_gib,
        storage_gib=args.storage_gib,
        cpu_layout=args.cpu_layout,
    )

    if not args.execute:
        out: dict[str, Any] = {
            "mode": "dry-run",
            "work_dir": str(args.work_dir),
            "sku": sku_bundle["sku_id"],
            "cpu_layout": sku_bundle["cpu"]["layout"],
            "repos": plan,
        }
        if args.json:
            print(json.dumps(out, indent=2, ensure_ascii=False))
        else:
            print("Dry-run workspace plan (add --execute to fetch pinned repositories):")
            print(f"  SKU        : {sku_bundle['sku_id']} (CPU layout: {sku_bundle['cpu']['layout']})")
            print(f"  UEFI mode  : {args.uefi_mode}")
            for e in plan:
                print(f"  - {e['key']:24s} @ {e['commit'][:12]} -> {e['dest']}")
        return 0

    for entry in plan:
        print(f"==> Fetching {entry['key']} @ {entry['commit'][:12]} ...")
        checkout_pinned(entry, proxy=args.proxy, use_openssl=args.openssl)

    sku_out = args.work_dir / "sku-profile"
    write_sku_bundle(sku_bundle, sku_out)
    print(f"PASS: Workspace ready at {args.work_dir}")
    print(f"PASS: SKU profile written to {sku_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
