"""Small SPICE/Spectre MOS importer for offline topology fixtures."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from modgen_lite.device_graph import (
    build_device_graph,
    canonical_device_record,
)


_SPECTRE_MOS_RE = re.compile(
    r"^(?P<name>\S+)\s*\((?P<pins>[^)]*)\)\s*(?P<model>\S+)",
    re.IGNORECASE,
)


def _device_kind(model_name: str) -> str | None:
    model = model_name.lower()
    if "pmos" in model or "pfet" in model or model.startswith("pch"):
        return "pmos"
    if "nmos" in model or "nfet" in model or model.startswith("nch"):
        return "nmos"
    if re.match(r"^p\d", model):
        return "pmos"
    if re.match(r"^n\d", model):
        return "nmos"
    return None


def _strip_inline_comment(line: str) -> str:
    for marker in ("//", "$"):
        if marker in line:
            line = line.split(marker, 1)[0]
    return line.strip()


def _parse_spectre_line(line: str) -> dict[str, Any] | None:
    match = _SPECTRE_MOS_RE.match(line)
    if not match:
        return None
    pins = match.group("pins").split()
    if len(pins) < 4:
        return None
    model = match.group("model")
    kind = _device_kind(model)
    if kind is None:
        return None
    return {
        "name": match.group("name"),
        "kind": kind,
        "model": model,
        "terminals": {
            "D": pins[0],
            "G": pins[1],
            "S": pins[2],
            "B": pins[3],
        },
    }


def _parse_spice_line(line: str) -> dict[str, Any] | None:
    parts = line.split()
    if len(parts) < 6:
        return None
    name = parts[0]
    if not name or name[0].lower() not in {"m", "x"}:
        return None
    model = parts[5]
    kind = _device_kind(model)
    if kind is None:
        return None
    return {
        "name": name,
        "kind": kind,
        "model": model,
        "terminals": {
            "D": parts[1],
            "G": parts[2],
            "S": parts[3],
            "B": parts[4],
        },
    }


def parse_mos_device_line(line: str) -> dict[str, Any] | None:
    """Parse one cleaned or raw SPICE/Spectre line as a MOS primitive."""

    cleaned = _strip_inline_comment(line)
    if not cleaned or cleaned.startswith(("*", ".")):
        return None
    return _parse_spectre_line(cleaned) or _parse_spice_line(cleaned)


def parse_mos_devices(path: Path) -> list[dict[str, Any]]:
    """Parse flat MOS primitive lines from SPICE/HSPICE/Spectre text."""

    devices: list[dict[str, Any]] = []
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        parsed = parse_mos_device_line(raw_line)
        if parsed is None:
            continue
        devices.append(parsed)
    return devices


def graph_from_spice(
    path: Path,
    *,
    pdk_profile: str = "open_source_generic",
    target: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Parse a netlist into the classifier's canonical device graph schema."""

    raw_devices = parse_mos_devices(path)
    devices = [
        canonical_device_record(
            device_id=item["name"],
            member_name=item["name"],
            device_kind=item["kind"],
            master_name=item["model"],
            terminal_nets=item["terminals"],
        )
        for item in raw_devices
    ]
    graph_target = target or {
        "lib": "open_source",
        "cell": path.stem,
        "view": "netlist",
    }
    return build_device_graph(
        devices,
        pdk_profile=pdk_profile,
        target=graph_target,
    )
