# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Pure Python standard-library Flattened Device Tree (FDT v17) parser & TB710FU CPU/memory inspector.

Used to inspect a live TB710FU `/sys/firmware/fdt` (captured from Linux/TWRP/Android)
and automatically identify:
  - Which of the 3 real 6-core SM8650Q-AB MPIDR layouts the tablet uses
    (disabled 0x100+0x200 vs 0x100+0x300 vs 0x100+0x500), preventing
    `cpu 1 failed to boot for the first time` on mismatched units.
  - Physical DRAM bank sizes (8 GiB vs 12 GiB).
  - Fixed `/reserved-memory` ranges.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Any

FDT_MAGIC = 0xD00DFEED
FDT_BEGIN_NODE = 0x00000001
FDT_END_NODE = 0x00000002
FDT_PROP = 0x00000003
FDT_NOP = 0x00000004
FDT_END = 0x00000009

# Observed real 6-core SM8650Q-AB MPIDR topologies on Lenovo TB710FU hardware.
KNOWN_TB710FU_CPU_LAYOUTS: dict[str, tuple[int, ...]] = {
    "x300": (0x000, 0x300, 0x400, 0x500, 0x600, 0x700),
    "x200": (0x000, 0x200, 0x400, 0x500, 0x600, 0x700),
    "x500_disabled": (0x000, 0x200, 0x300, 0x400, 0x600, 0x700),
}
ALL_SM8650_MPIDRS = (0x000, 0x100, 0x200, 0x300, 0x400, 0x500, 0x600, 0x700)


@dataclass
class FdtNode:
    name: str
    props: dict[str, bytes] = field(default_factory=dict)
    children: list["FdtNode"] = field(default_factory=list)

    def prop_str(self, key: str, default: str = "") -> str:
        raw = self.props.get(key)
        if raw is None:
            return default
        return raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace")

    def prop_u32(self, key: str, default: int | None = None) -> int | None:
        raw = self.props.get(key)
        if raw is None or len(raw) < 4:
            return default
        return struct.unpack_from(">I", raw, 0)[0]

    def prop_u32_list(self, key: str) -> list[int]:
        raw = self.props.get(key, b"")
        count = len(raw) // 4
        return list(struct.unpack_from(f">{count}I", raw, 0)) if count else []

    def child(self, name: str) -> "FdtNode | None":
        for ch in self.children:
            if ch.name == name:
                return ch
        return None


def _align4(offset: int) -> int:
    return (offset + 3) & ~3


def parse_fdt(blob: bytes) -> FdtNode:
    """Parse a binary FDT blob into a tree of FdtNode objects."""
    if len(blob) < 40:
        raise ValueError(f"FDT too small ({len(blob)} bytes)")
    (
        magic,
        totalsize,
        off_dt_struct,
        off_dt_strings,
        _off_mem_rsvmap,
        version,
        last_comp_version,
        _boot_cpuid_phys,
        size_dt_strings,
        size_dt_struct,
    ) = struct.unpack_from(">10I", blob, 0)
    if magic != FDT_MAGIC:
        raise ValueError(f"Invalid FDT magic: 0x{magic:08x} (expected 0x{FDT_MAGIC:08x})")
    if totalsize > len(blob):
        raise ValueError(f"Truncated FDT: header totalsize={totalsize} > buffer={len(blob)}")
    if version < 16 or last_comp_version > 17:
        raise ValueError(f"Unsupported FDT version {version} (compat {last_comp_version})")
    if off_dt_struct + size_dt_struct > totalsize or off_dt_strings + size_dt_strings > totalsize:
        raise ValueError("FDT structure or strings block exceeds totalsize")

    strings = blob[off_dt_strings : off_dt_strings + size_dt_strings]
    struct_end = off_dt_struct + size_dt_struct
    pos = off_dt_struct
    stack: list[FdtNode] = []
    root: FdtNode | None = None

    while pos + 4 <= struct_end:
        token = struct.unpack_from(">I", blob, pos)[0]
        pos += 4
        if token == FDT_NOP:
            continue
        if token == FDT_BEGIN_NODE:
            nul = blob.index(b"\x00", pos, struct_end)
            name = blob[pos:nul].decode("utf-8", errors="replace")
            pos = _align4(nul + 1)
            node = FdtNode(name=name)
            if stack:
                stack[-1].children.append(node)
            else:
                root = node
            stack.append(node)
        elif token == FDT_END_NODE:
            if not stack:
                raise ValueError("Unexpected FDT_END_NODE without matching BEGIN_NODE")
            stack.pop()
        elif token == FDT_PROP:
            if pos + 8 > struct_end:
                raise ValueError("Truncated FDT_PROP header")
            prop_len, nameoff = struct.unpack_from(">II", blob, pos)
            pos += 8
            if pos + prop_len > struct_end:
                raise ValueError("Truncated FDT_PROP payload")
            prop_val = blob[pos : pos + prop_len]
            pos = _align4(pos + prop_len)
            s_end = strings.index(b"\x00", nameoff)
            prop_name = strings[nameoff:s_end].decode("utf-8", errors="replace")
            if not stack:
                raise ValueError("FDT_PROP outside of any node")
            stack[-1].props[prop_name] = prop_val
        elif token == FDT_END:
            break
        else:
            raise ValueError(f"Unknown FDT token 0x{token:08x} at offset 0x{pos - 4:x}")

    if root is None:
        raise ValueError("FDT contained no root node")
    return root


def _read_cells(words: list[int], idx: int, n_cells: int) -> int:
    val = 0
    for i in range(n_cells):
        val = (val << 32) | words[idx + i]
    return val


def extract_enabled_cpu_mpidrs(root: FdtNode) -> list[int]:
    """Extract enabled ARM64 CPU MPIDR values from `/cpus/cpu@*`."""
    cpus = root.child("cpus")
    if cpus is None:
        raise ValueError("FDT has no /cpus node")
    addr_cells = cpus.prop_u32("#address-cells", 1) or 1
    mpidrs: list[int] = []
    for node in cpus.children:
        if node.prop_str("device_type") != "cpu" and not node.name.startswith("cpu@"):
            continue
        status = node.prop_str("status", "okay")
        if status not in ("okay", "ok", ""):
            continue
        words = node.prop_u32_list("reg")
        if len(words) < addr_cells:
            continue
        mpidrs.append(_read_cells(words, 0, addr_cells))
    return sorted(mpidrs)


def classify_tb710fu_cpu_layout(mpidrs: list[int] | tuple[int, ...]) -> dict[str, Any]:
    """Classify an observed enabled-MPIDR list against known TB710FU 6-core topologies."""
    ordered = tuple(sorted(mpidrs))
    for name, expected in KNOWN_TB710FU_CPU_LAYOUTS.items():
        if ordered == expected:
            disabled = [m for m in ALL_SM8650_MPIDRS if m not in ordered]
            return {
                "matched": True,
                "layout": name,
                "core_count": len(ordered),
                "enabled_mpidrs": [f"0x{m:03x}" for m in ordered],
                "disabled_mpidrs": [f"0x{m:03x}" for m in disabled],
                "cpu1_mpidr": f"0x{ordered[1]:03x}",
            }
    return {
        "matched": False,
        "layout": "unknown",
        "core_count": len(ordered),
        "enabled_mpidrs": [f"0x{m:03x}" for m in ordered],
        "disabled_mpidrs": [f"0x{m:03x}" for m in ALL_SM8650_MPIDRS if m not in ordered],
        "cpu1_mpidr": f"0x{ordered[1]:03x}" if len(ordered) > 1 else None,
    }


def extract_memory_runs(root: FdtNode) -> list[tuple[int, int]]:
    """Extract (base, size) pairs from top-level memory nodes."""
    addr_cells = root.prop_u32("#address-cells", 2) or 2
    size_cells = root.prop_u32("#size-cells", 2) or 2
    stride = addr_cells + size_cells
    runs: list[tuple[int, int]] = []
    for node in root.children:
        if node.prop_str("device_type") == "memory" or node.name == "memory" or node.name.startswith("memory@"):
            words = node.prop_u32_list("reg")
            for idx in range(0, len(words) - stride + 1, stride):
                base = _read_cells(words, idx, addr_cells)
                size = _read_cells(words, idx + addr_cells, size_cells)
                if size > 0:
                    runs.append((base, size))
    runs.sort()
    return runs


def extract_reserved_memory(root: FdtNode) -> list[dict[str, Any]]:
    """Extract fixed `/reserved-memory` child regions with non-zero `reg`."""
    rsv = root.child("reserved-memory")
    if rsv is None:
        return []
    addr_cells = rsv.prop_u32("#address-cells", 2) or 2
    size_cells = rsv.prop_u32("#size-cells", 2) or 2
    stride = addr_cells + size_cells
    regions: list[dict[str, Any]] = []
    for node in rsv.children:
        words = node.prop_u32_list("reg")
        if len(words) < stride:
            continue
        base = _read_cells(words, 0, addr_cells)
        size = _read_cells(words, addr_cells, size_cells)
        if size > 0:
            regions.append({
                "name": node.name,
                "base": base,
                "size": size,
                "no_map": "no-map" in node.props,
                "reusable": "reusable" in node.props,
            })
    regions.sort(key=lambda item: item["base"])
    return regions


def inspect_tb710fu_fdt(blob: bytes) -> dict[str, Any]:
    """Run full TB710FU inspection on a raw FDT binary."""
    root = parse_fdt(blob)
    mpidrs = extract_enabled_cpu_mpidrs(root)
    cpu_info = classify_tb710fu_cpu_layout(mpidrs)
    mem_runs = extract_memory_runs(root)
    total_mem_bytes = sum(sz for _, sz in mem_runs)
    # Heuristic RAM SKU detection from reported System RAM + high-bank end address.
    max_end = max((base + sz for base, sz in mem_runs), default=0)
    if max_end > 0xA00000000 or total_mem_bytes > 9 * (1024**3):
        detected_ram_gib = 12
    elif total_mem_bytes > 0:
        detected_ram_gib = 8
    else:
        detected_ram_gib = None

    return {
        "model": root.prop_str("model"),
        "compatible": [s for s in root.props.get("compatible", b"").decode("utf-8", errors="replace").split("\x00") if s],
        "cpu": cpu_info,
        "memory_run_count": len(mem_runs),
        "memory_total_mib": round(total_mem_bytes / (1024 * 1024), 1),
        "high_bank_end": f"0x{max_end:x}" if max_end else None,
        "detected_ram_gib": detected_ram_gib,
        "reserved_regions": extract_reserved_memory(root),
    }


def build_minimal_fdt(root: FdtNode) -> bytes:
    """Serialize an FdtNode tree into a valid FDT v17 blob (used for unit tests and fixtures)."""
    strings = bytearray()
    string_offsets: dict[str, int] = {}

    def intern(name: str) -> int:
        if name not in string_offsets:
            string_offsets[name] = len(strings)
            strings.extend(name.encode("utf-8") + b"\x00")
        return string_offsets[name]

    struct_buf = bytearray()

    def emit_node(node: FdtNode) -> None:
        struct_buf.extend(struct.pack(">I", FDT_BEGIN_NODE))
        name_b = node.name.encode("utf-8") + b"\x00"
        struct_buf.extend(name_b)
        while len(struct_buf) % 4:
            struct_buf.append(0)
        for k, v in node.props.items():
            off = intern(k)
            struct_buf.extend(struct.pack(">III", FDT_PROP, len(v), off))
            struct_buf.extend(v)
            while len(struct_buf) % 4:
                struct_buf.append(0)
        for ch in node.children:
            emit_node(ch)
        struct_buf.extend(struct.pack(">I", FDT_END_NODE))

    emit_node(root)
    struct_buf.extend(struct.pack(">I", FDT_END))

    header_size = 40
    mem_rsvmap = b"\x00" * 16  # single terminating (0, 0) entry
    off_mem_rsvmap = header_size
    off_dt_struct = off_mem_rsvmap + len(mem_rsvmap)
    off_dt_strings = off_dt_struct + len(struct_buf)
    totalsize = off_dt_strings + len(strings)

    header = struct.pack(
        ">10I",
        FDT_MAGIC,
        totalsize,
        off_dt_struct,
        off_dt_strings,
        off_mem_rsvmap,
        17,  # version
        16,  # last_comp_version
        0,   # boot_cpuid_phys
        len(strings),
        len(struct_buf),
    )
    return bytes(header + mem_rsvmap + struct_buf + strings)
