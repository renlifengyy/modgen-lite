"""Canonical device graph helpers for offline topology classification."""
from __future__ import annotations

from typing import Any, Iterable


DEVICE_GRAPH_SCHEMA_VERSION = "circuit-device-graph-v1"
DEVICE_SCHEMA_VERSION = "circuit-device-v1"

TERMINAL_KEYS = ("D", "G", "S", "B")

RAIL_NETS = {
    "0",
    "gnd",
    "gnda",
    "vss",
    "vss!",
    "vssa",
    "vss_ota",
    "vdd",
    "vdd!",
    "vdda",
    "vdd_ota",
}


def normalize_net(net: Any) -> str | None:
    """Return a comparison-safe net name."""

    if net is None:
        return None
    value = str(net).strip()
    if not value:
        return None
    return value.lower()


def is_rail_net(net: Any) -> bool:
    normalized = normalize_net(net)
    return normalized in RAIL_NETS


def canonical_device_record(
    *,
    device_id: str,
    device_kind: str,
    master_name: str,
    terminal_nets: dict[str, Any],
    member_name: str | None = None,
    finger_count: int = 1,
    fig_group_name: str | None = None,
) -> dict[str, Any]:
    """Build a schema-compatible canonical MOS device record."""

    normalized_terminals = {
        key: terminal_nets.get(key) for key in TERMINAL_KEYS
    }
    record: dict[str, Any] = {
        "schemaVersion": DEVICE_SCHEMA_VERSION,
        "deviceId": device_id,
        "deviceKind": device_kind,
        "masterName": master_name,
        "memberName": member_name or device_id,
        "fingerCount": finger_count,
        "terminalNets": normalized_terminals,
        "roleHints": {
            "sourceDrainAmbiguous": True,
            "supplyRole": "unknown",
        },
    }
    if fig_group_name is not None:
        record["figGroupName"] = fig_group_name
    return record


def build_device_graph(
    devices: Iterable[dict[str, Any]],
    *,
    pdk_profile: str,
    target: dict[str, str],
    structures: Iterable[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Build a schema-compatible offline device graph."""

    device_list = list(devices)
    structure_list = list(structures)
    return {
        "schemaVersion": DEVICE_GRAPH_SCHEMA_VERSION,
        "pdkProfile": pdk_profile,
        "target": dict(target),
        "deviceCount": len(device_list),
        "mappedDevices": len(device_list),
        "unmappedDevices": 0,
        "devices": device_list,
        "structures": structure_list,
    }
