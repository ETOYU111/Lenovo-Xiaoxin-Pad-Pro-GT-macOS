# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Load authoritative TB710FU board, SKU profile, boot-arg registry, and pin lock files."""
from __future__ import annotations

import pathlib
import shutil
import tomllib
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
BOARD_TOML = REPO_ROOT / "boards" / "tb710fu" / "board.toml"
BOOTARGS_TOML = REPO_ROOT / "boards" / "tb710fu" / "bootargs.toml"
PROFILES_DIR = REPO_ROOT / "boards" / "tb710fu" / "profiles"
UPSTREAM_LOCK = REPO_ROOT / "pins" / "upstream.lock.toml"
FIRMWARE_LOCK = REPO_ROOT / "pins" / "firmware.lock.toml"
LOCAL_TOOLS_DIR = REPO_ROOT / "local" / "tools"


def resolve_host_tool(name: str, *, root: pathlib.Path = REPO_ROOT) -> str | None:
    """Resolve a host CLI tool from PATH first, then gitignored local/tools/."""
    in_path = shutil.which(name)
    if in_path:
        return in_path
    tools_root = root / "local" / "tools"
    if not tools_root.is_dir():
        return None
    candidates = [f"{name}.exe", name]
    for cand in candidates:
        for match in sorted(tools_root.rglob(cand)):
            if match.is_file():
                return str(match)
    return None


def load_toml(path: pathlib.Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def load_board(path: pathlib.Path = BOARD_TOML) -> dict[str, Any]:
    return load_toml(path)


def load_bootarg_registry(path: pathlib.Path = BOOTARGS_TOML) -> dict[str, Any]:
    return load_toml(path)


def load_upstream_lock(path: pathlib.Path = UPSTREAM_LOCK) -> dict[str, Any]:
    return load_toml(path)


def load_firmware_lock(path: pathlib.Path = FIRMWARE_LOCK) -> dict[str, Any]:
    return load_toml(path)


def list_sku_profiles(profiles_dir: pathlib.Path = PROFILES_DIR) -> list[str]:
    if not profiles_dir.is_dir():
        return []
    return sorted(p.stem for p in profiles_dir.glob("*.toml"))


def load_sku_profile(
    sku_id: str | None = None,
    *,
    ram_gib: int | None = None,
    storage_gib: int | None = None,
    profiles_dir: pathlib.Path = PROFILES_DIR,
) -> dict[str, Any]:
    if sku_id is None:
        if ram_gib is None or storage_gib is None:
            raise ValueError("Provide either sku_id or both ram_gib and storage_gib")
        sku_id = f"{ram_gib}gb-{storage_gib}gb"
    path = profiles_dir / f"{sku_id}.toml"
    if not path.is_file():
        available = ", ".join(list_sku_profiles(profiles_dir)) or "(none)"
        raise FileNotFoundError(f"Unknown TB710FU SKU profile '{sku_id}'. Available: {available}")
    return load_toml(path)
