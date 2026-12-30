# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Authoritative TB710FU boot-args composer, budget guard (<1020 B), and registry validator."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

BOOT_ARGS_LIMIT = 1020

# Hardware-verified desktop baseline pins (synchronized with limingerf/UniXNU-tb710fu).
REQUIRED_DESKTOP_ARGS: tuple[str, ...] = (
    "native-source-storage=1",
    "native-ufs-root=1",
    "tb710fu-cdc=1",
    "timebase-hz=24000000",
    "timebase-user=1",
    "data-persist=2",
    "sched_preemption_disable_debug_mode=0",
    "interrupt-masked-debug-mode=0",
    "tb710fu-gop=1",
    "tb710fu-gop-settle=2000",
    "offline-legacy-validate=1",
    "offline-legacy-transfer=1",
    "offline-legacy-pm=1",
    "offline-legacy-register=1",
    "offline-legacy-cpu-present=1",
    "vsync=120",
    "vsync-fixed=1",
    "fb-gamma=2",
    "gpu-power=9",
    "gpu-metal=1",
    "gpu-addon=1",
    "gpu-bundle-system=1",
    "gpu-stock-dvfs=1",
    "adsp=2",
    "battery=1",
    "tb710fu-cpufreq=4",
    "tb710fu-touch=3",
    "tb710fu-keys=1",
    "tb710fu-backlight=2",
    "dpu-scanout=2",
    "wifi=5",
    "bt=4",
)

# Forbidden arguments in shipping configurations:
# - text-fixup0= patches 1 of 4 pages inside a 16 KiB APFS decmpfs block -> EAUTH (error 94) SIGBUS.
# - data-reset=1 wipes persistent SHNGDATA back to seed on EVERY boot!
FORBIDDEN_SHIPPING_PREFIXES: tuple[str, ...] = (
    "text-fixup0=",
    "data-reset=",
)


@dataclass(frozen=True)
class BootArgsResult:
    joined: str
    tokens: tuple[str, ...]
    byte_length: int
    compacted_tokens: tuple[str, ...]


def compose_boot_args(
    base_args: list[str],
    *,
    extra: list[str] | None = None,
    ram_gib: int = 8,
    allow_diagnostic: bool = False,
    registry: dict[str, Any] | None = None,
    experimental_exempt: list[str] | None = None,
) -> BootArgsResult:
    """Compose, deduplicate, compact if necessary, and strictly validate TB710FU boot-args."""
    raw: list[str] = list(base_args)
    if ram_gib == 12:
        raw.extend(["outside-bs=0", "outside-splash-tail=0"])
    if extra:
        for item in extra:
            raw.extend(item.split())

    ordered: list[str] = []
    seen_idx: dict[str, int] = {}
    for tok in raw:
        tok = tok.strip()
        if not tok:
            continue
        key = tok.split("=", 1)[0] if "=" in tok else tok
        if key in seen_idx:
            ordered[seen_idx[key]] = tok
        else:
            seen_idx[key] = len(ordered)
            ordered.append(tok)

    # Check forbidden prefixes
    for tok in ordered:
        for bad in FORBIDDEN_SHIPPING_PREFIXES:
            if tok.startswith(bad):
                raise ValueError(f"Forbidden shipping boot-arg detected: '{tok}'")

    # Check diagnostic leak against registry
    if registry is not None and not allow_diagnostic:
        diag_keys = {
            e["name"] for e in registry.get("bootarg", []) if e.get("diagnostic") is True
        }
        for tok in ordered:
            key = tok.split("=", 1)[0] if "=" in tok else tok
            if key in diag_keys:
                raise ValueError(f"Diagnostic boot-arg '{key}' is forbidden in release boot-args")

    # Verify required desktop baseline
    exempt = set(experimental_exempt or ())
    pinned_keys = {req.split("=", 1)[0] for req in REQUIRED_DESKTOP_ARGS}
    unknown_exempt = exempt - pinned_keys
    if unknown_exempt:
        raise ValueError("Unknown experimental exempt key(s): " + ", ".join(sorted(unknown_exempt)))
    for req in REQUIRED_DESKTOP_ARGS:
        if req.split("=", 1)[0] in exempt:
            continue
        if req not in ordered:
            raise ValueError(f"Missing required TB710FU desktop boot-arg: '{req}'")

    # Enforce 12 GiB outside guards
    if ram_gib == 12:
        if "outside-bs=0" not in ordered or "outside-splash-tail=0" not in ordered:
            raise ValueError("12 GiB TB710FU boot-args must contain both outside-bs=0 and outside-splash-tail=0")

    # Safe budget compaction when extra flags (e.g. tb710fu-als=1 or 12 GiB outside-bs=0) exceed 1020 B.
    # Safe redundant defaults that match compiled kernel defaults:
    #   1. fb-gamma=2 (native_legacy_gamma_mode() defaults to 2)
    #   2. offline-legacy-gop=1 (already implied when tb710fu-gop=1 + offline-legacy-phase=4)
    #   3. tb710fu-gop-settle=2000 (default is 2000 ms in Tb710fuUsbCdc)
    compacted: list[str] = []
    compact_candidates = ("fb-gamma=2", "tb710fu-gop-settle=2000", "offline-legacy-gop=1")
    joined = " ".join(ordered)
    size = len(joined.encode("utf-8"))
    if size >= BOOT_ARGS_LIMIT:
        for cand in compact_candidates:
            if size < BOOT_ARGS_LIMIT:
                break
            if cand in ordered:
                ordered.remove(cand)
                compacted.append(cand)
                joined = " ".join(ordered)
                size = len(joined.encode("utf-8"))

    if size >= BOOT_ARGS_LIMIT:
        raise ValueError(
            f"Boot-args exceed DarwinBoot {BOOT_ARGS_LIMIT}-byte hard limit: {size} bytes"
        )

    return BootArgsResult(
        joined=joined,
        tokens=tuple(ordered),
        byte_length=size,
        compacted_tokens=tuple(compacted),
    )


def validate_registry(registry: dict[str, Any], board: dict[str, Any]) -> list[str]:
    """Validate boards/tb710fu/bootargs.toml schema and release hygiene against board.toml."""
    errors: list[str] = []
    entries = registry.get("bootarg", [])
    if not entries:
        return ["bootargs.toml contains no [[bootarg]] entries"]

    seen: set[str] = set()
    diag_keys: set[str] = set()
    for entry in entries:
        name = entry.get("name", "")
        if not name:
            errors.append("Registry entry missing 'name'")
            continue
        if not name.startswith("tb710fu-"):
            errors.append(f"Registry key '{name}' must start with 'tb710fu-'")
        if name in seen:
            errors.append(f"Duplicate registry entry '{name}'")
        seen.add(name)
        for field in ("type", "default", "layer", "diagnostic", "driver", "description"):
            if field not in entry:
                errors.append(f"Registry entry '{name}' missing required field '{field}'")
        if entry.get("diagnostic") is True:
            diag_keys.add(name)

    release_tokens = board.get("boot", {}).get("canonical_args", {}).get("args", [])
    for tok in release_tokens:
        key = tok.split("=", 1)[0] if "=" in tok else tok
        if key.startswith("tb710fu-"):
            if key not in seen:
                errors.append(f"board.toml release arg '{key}' is undocumented in bootargs.toml")
            if key in diag_keys:
                errors.append(f"Diagnostic arg '{key}' is forbidden in board.toml release args")
    return errors
