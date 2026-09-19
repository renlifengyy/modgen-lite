"""Deterministic topology rules for offline circuit structure recognition."""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
import re
from typing import Any

from modgen_lite.device_graph import is_rail_net, normalize_net


CONTROL_GATE_PREFIXES = (
    "clk",
    "clock",
    "en",
    "enable",
    "sw",
    "sample",
    "phi",
    "sel",
    "int_sw",
)
CONTROL_GATE_EXACT = ("rst",)
BIAS_NET_MARKERS = ("bias", "ibias", "vbias")

STRUCTURE_PREFIXES = {
    "current_mirror": "CM",
    "diff_pair": "DP",
    "common_gate_stack": "STACK",
    "diode_connected": "DIO",
    "switch_or_control_bank": "SW",
    "bias_single": "BIAS",
    "unknown_single": "UNK",
    "cross_coupled_pair": "XCP",
    "latch_pair": "LAT",
}


def _terminal(device: dict[str, Any], key: str) -> Any:
    terminals = device.get("terminalNets", {})
    if not isinstance(terminals, dict):
        return None
    return terminals.get(key)


def _device_row(device: dict[str, Any]) -> dict[str, Any]:
    return {
        "deviceId": device["deviceId"],
        "memberName": device.get("memberName") or device["deviceId"],
        "deviceKind": device.get("deviceKind", "unknown"),
        "masterName": device.get("masterName", "unknown"),
        "figGroupName": device.get("figGroupName"),
        "D": _terminal(device, "D"),
        "G": _terminal(device, "G"),
        "S": _terminal(device, "S"),
        "B": _terminal(device, "B"),
        "d": normalize_net(_terminal(device, "D")),
        "g": normalize_net(_terminal(device, "G")),
        "s": normalize_net(_terminal(device, "S")),
        "b": normalize_net(_terminal(device, "B")),
    }


def _numbered_digital_control_gates(rows: list[dict[str, Any]]) -> set[str]:
    gates = {
        normalize_net(row["G"])
        for row in rows
        if isinstance(row["G"], str) and re.fullmatch(r"D\d+", row["G"].strip())
    }
    if len(gates) < 2:
        return set()
    return {gate for gate in gates if gate is not None}


def _is_control_gate(
    net: Any,
    extra_control_gates: set[str] | None = None,
) -> bool:
    normalized = normalize_net(net)
    if normalized is None:
        return False
    if extra_control_gates and normalized in extra_control_gates:
        return True
    return normalized in CONTROL_GATE_EXACT or normalized.startswith(
        CONTROL_GATE_PREFIXES
    )


def _has_bias_marker(net: Any) -> bool:
    normalized = normalize_net(net)
    if normalized is None:
        return False
    return any(marker in normalized for marker in BIAS_NET_MARKERS)


def _structure_record(
    *,
    index: int,
    structure_type: str,
    variant: str,
    devices: list[dict[str, Any]],
    net_roles: dict[str, list[str]],
    reason: str,
    evidence: list[str],
    confidence: str = "high",
) -> dict[str, Any]:
    prefix = STRUCTURE_PREFIXES.get(structure_type, "STRUCT")
    device_ids = [item["deviceId"] for item in devices]
    member_names = [item["memberName"] for item in devices]
    return {
        "schemaVersion": "circuit-structure-v1",
        "structureId": f"TOPO_{prefix}_{index}",
        "structureType": structure_type,
        "variant": variant,
        "deviceIds": device_ids,
        "memberNames": member_names,
        "netRoles": net_roles,
        "promotionStatus": "recognized_report_only",
        "confidence": confidence,
        "reason": reason,
        "evidence": evidence,
        "deviceType": devices[0].get("deviceKind"),
        "masterCell": devices[0].get("masterName"),
        "classifierFields": {
            "device_type": devices[0].get("deviceKind"),
            "master": devices[0].get("masterName"),
            "member_count": len(devices),
            "members": member_names,
            "type": structure_type,
        },
    }


def _find_current_mirrors(
    rows: list[dict[str, Any]], extra_control_gates: set[str]
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["deviceKind"] not in {"nmos", "pmos"}:
            continue
        if row["g"] is None or row["s"] is None:
            continue
        grouped[(row["deviceKind"], row["g"], row["s"])].append(row)

    structures: list[dict[str, Any]] = []
    for (_, gate, source), devices in grouped.items():
        if len(devices) < 2 or _is_control_gate(gate, extra_control_gates):
            continue
        diode = [item for item in devices if item["d"] == item["g"]]
        outputs = [item for item in devices if item["d"] != item["g"]]
        if not diode or not outputs:
            continue
        ordered = sorted(devices, key=lambda item: item["memberName"])
        drains = sorted(
            {
                item["D"]
                for item in ordered
                if item["D"] is not None
            },
            key=str,
        )
        structures.append(
            _structure_record(
                index=0,
                structure_type="current_mirror",
                variant="diode_reference_shared_source",
                devices=ordered,
                net_roles={
                    "input": [diode[0]["G"]],
                    "output": drains,
                    "bias": [diode[0]["G"]],
                    "source": [ordered[0]["S"]],
                    "supply": [ordered[0]["S"]] if is_rail_net(source) else [],
                },
                reason="same device kind, common gate/source, and at least one diode-connected reference device",
                evidence=[
                    "common_gate_shared_source",
                    "diode_reference_present",
                    "fanout_output_device_present",
                ],
            )
        )
    return sorted(
        structures,
        key=lambda item: tuple(item["memberNames"]),
    )


def _is_cross_coupled_pair(
    first: dict[str, Any], second: dict[str, Any]
) -> bool:
    if first["deviceKind"] != second["deviceKind"]:
        return False
    if first["deviceKind"] not in {"nmos", "pmos"}:
        return False
    if first["s"] is None or first["s"] != second["s"]:
        return False
    if first["d"] is None or first["g"] is None:
        return False
    if second["d"] is None or second["g"] is None:
        return False
    if first["d"] == second["d"] or first["g"] == second["g"]:
        return False
    return first["d"] == second["g"] and second["d"] == first["g"]


def _find_cross_coupled_pairs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    structures: list[dict[str, Any]] = []
    for first, second in combinations(rows, 2):
        if not _is_cross_coupled_pair(first, second):
            continue
        ordered = sorted([first, second], key=lambda item: item["memberName"])
        structures.append(
            _structure_record(
                index=0,
                structure_type="cross_coupled_pair",
                variant="gate_drain_reciprocal_pair",
                devices=ordered,
                net_roles={
                    "input": [first["G"], second["G"]],
                    "output": [first["D"], second["D"]],
                    "bias": [],
                    "source": [first["S"]],
                    "supply": [first["S"]] if is_rail_net(first["S"]) else [],
                },
                reason="two same-kind MOS devices have reciprocal gate/drain nets and a common source",
                evidence=[
                    "cross_coupled_gate_drain",
                    "same_kind_pair",
                    "common_source",
                ],
            )
        )
    return sorted(structures, key=lambda item: tuple(item["memberNames"]))


def _find_latch_pairs(
    rows: list[dict[str, Any]], cross_coupled_pairs: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    by_id = {row["deviceId"]: row for row in rows}
    structures: list[dict[str, Any]] = []
    for pair in cross_coupled_pairs:
        pair_rows = [by_id[device_id] for device_id in pair["deviceIds"]]
        source = pair_rows[0]["s"]
        output_nets = {row["d"] for row in pair_rows}
        diode_siblings = [
            row
            for row in rows
            if row["deviceId"] not in pair["deviceIds"]
            and row["deviceKind"] == pair_rows[0]["deviceKind"]
            and row["s"] == source
            and row["d"] == row["g"]
            and row["d"] in output_nets
        ]
        if len(diode_siblings) < 2:
            continue
        ordered = sorted(
            pair_rows + diode_siblings,
            key=lambda item: item["memberName"],
        )
        structures.append(
            _structure_record(
                index=0,
                structure_type="latch_pair",
                variant="cross_coupled_with_same_source_diode_siblings",
                devices=ordered,
                net_roles={
                    "input": sorted(
                        {row["G"] for row in pair_rows if row["G"] is not None},
                        key=str,
                    ),
                    "output": sorted(
                        {row["D"] for row in pair_rows if row["D"] is not None},
                        key=str,
                    ),
                    "bias": [],
                    "source": [pair_rows[0]["S"]],
                    "supply": (
                        [pair_rows[0]["S"]] if is_rail_net(pair_rows[0]["S"]) else []
                    ),
                },
                reason="cross-coupled pair has same-source diode siblings on the regenerative output nets",
                evidence=[
                    "cross_coupled_gate_drain",
                    "same_source_regenerative_cluster",
                    "report_only_structure_type",
                ],
            )
        )
    return sorted(structures, key=lambda item: tuple(item["memberNames"]))


def _find_diff_pairs(
    rows: list[dict[str, Any]],
    blocked_device_ids: set[str],
    extra_control_gates: set[str],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["deviceId"] in blocked_device_ids:
            continue
        if row["deviceKind"] not in {"nmos", "pmos"}:
            continue
        if row["s"] is None or is_rail_net(row["s"]):
            continue
        grouped[(row["deviceKind"], row["s"])].append(row)

    structures: list[dict[str, Any]] = []
    for (_, source), devices in grouped.items():
        for first, second in combinations(devices, 2):
            if first["g"] == second["g"] or first["d"] == second["d"]:
                continue
            if is_rail_net(first["G"]) or is_rail_net(second["G"]):
                continue
            if _is_control_gate(first["G"], extra_control_gates) or _is_control_gate(
                second["G"], extra_control_gates
            ):
                continue
            if _has_bias_marker(first["G"]) or _has_bias_marker(second["G"]):
                continue
            ordered = sorted([first, second], key=lambda item: item["memberName"])
            structures.append(
                _structure_record(
                    index=0,
                    structure_type="diff_pair",
                    variant="common_source_two_gate",
                    devices=ordered,
                    net_roles={
                        "input": [first["G"], second["G"]],
                        "output": [first["D"], second["D"]],
                        "bias": [],
                        "source": [first["S"]],
                        "supply": [],
                    },
                    reason="same device kind and source with two distinct gate nets and two distinct drain nets",
                    evidence=[
                        "common_source",
                        "two_gate_nets",
                        "two_drain_nets",
                    ],
                )
            )
    return sorted(
        structures,
        key=lambda item: tuple(item["memberNames"]),
    )


def _chain_net(first: dict[str, Any], second: dict[str, Any]) -> Any | None:
    if first["d"] is not None and first["d"] == second["s"]:
        return first["D"]
    if first["s"] is not None and first["s"] == second["d"]:
        return first["S"]
    return None


def _find_common_gate_stacks(
    rows: list[dict[str, Any]],
    blocked_device_ids: set[str],
    extra_control_gates: set[str],
) -> list[dict[str, Any]]:
    structures: list[dict[str, Any]] = []
    for first, second in combinations(rows, 2):
        if first["deviceId"] in blocked_device_ids:
            continue
        if second["deviceId"] in blocked_device_ids:
            continue
        if first["deviceKind"] != second["deviceKind"]:
            continue
        if first["deviceKind"] not in {"nmos", "pmos"}:
            continue
        if first["g"] is None or first["g"] != second["g"]:
            continue
        if _is_control_gate(first["G"], extra_control_gates):
            continue
        chain_net = _chain_net(first, second)
        if chain_net is None or is_rail_net(chain_net):
            continue
        ordered = sorted([first, second], key=lambda item: item["memberName"])
        structures.append(
            _structure_record(
                index=0,
                structure_type="common_gate_stack",
                variant="same_gate_sd_chain",
                devices=ordered,
                net_roles={
                    "input": [first["G"]],
                    "output": [],
                    "bias": [first["G"]],
                    "source": [],
                    "supply": [],
                },
                reason="same device kind/gate with source-drain chain net",
                evidence=[
                    "common_gate",
                    "source_drain_chain",
                    f"chain_net={chain_net}",
                ],
            )
        )
    return sorted(
        structures,
        key=lambda item: tuple(item["memberNames"]),
    )


def _find_switch_or_control_banks(
    rows: list[dict[str, Any]],
    blocked_device_ids: set[str],
    extra_control_gates: set[str],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["deviceId"] in blocked_device_ids:
            continue
        if row["deviceKind"] not in {"nmos", "pmos"}:
            continue
        if row["g"] is None or not _is_control_gate(row["G"], extra_control_gates):
            continue
        source = row["s"] or ""
        grouped[(row["deviceKind"], row["g"], source)].append(row)

    structures: list[dict[str, Any]] = []
    for (_, _, source), devices in grouped.items():
        ordered = sorted(devices, key=lambda item: item["memberName"])
        drains = sorted(
            {item["D"] for item in ordered if item["D"] is not None},
            key=str,
        )
        structures.append(
            _structure_record(
                index=0,
                structure_type="switch_or_control_bank",
                variant="control_gate_shared_source",
                devices=ordered,
                net_roles={
                    "input": [ordered[0]["G"]],
                    "output": drains,
                    "bias": [],
                    "source": [ordered[0]["S"]] if ordered[0]["S"] is not None else [],
                    "supply": [ordered[0]["S"]] if is_rail_net(source) else [],
                },
                reason="control-like gate net; report-only to avoid misclassifying switch/control devices as mirrors",
                evidence=["control_gate_name", "report_only_structure_type"],
            )
        )
    return sorted(structures, key=lambda item: tuple(item["memberNames"]))


def _is_diode_connected(row: dict[str, Any]) -> bool:
    if row["g"] is None:
        return False
    return row["g"] == row["d"] or row["g"] == row["s"]


def _find_diode_connected(
    rows: list[dict[str, Any]], blocked_device_ids: set[str]
) -> list[dict[str, Any]]:
    structures: list[dict[str, Any]] = []
    for row in rows:
        if row["deviceId"] in blocked_device_ids:
            continue
        if row["deviceKind"] not in {"nmos", "pmos"}:
            continue
        if not _is_diode_connected(row):
            continue
        tied_terminal = "D" if row["g"] == row["d"] else "S"
        structures.append(
            _structure_record(
                index=0,
                structure_type="diode_connected",
                variant=f"gate_{tied_terminal.lower()}_short",
                devices=[row],
                net_roles={
                    "input": [row["G"]],
                    "output": [row[tied_terminal]],
                    "bias": [row["G"]] if _has_bias_marker(row["G"]) else [],
                    "source": [row["S"]] if row["S"] is not None else [],
                    "supply": [row["S"]] if is_rail_net(row["S"]) else [],
                },
                reason="single MOS has gate shorted to a source/drain terminal",
                evidence=["gate_terminal_short", "report_only_structure_type"],
            )
        )
    return sorted(structures, key=lambda item: tuple(item["memberNames"]))


def _find_bias_singles(
    rows: list[dict[str, Any]], blocked_device_ids: set[str]
) -> list[dict[str, Any]]:
    structures: list[dict[str, Any]] = []
    for row in rows:
        if row["deviceId"] in blocked_device_ids:
            continue
        if row["deviceKind"] not in {"nmos", "pmos"}:
            continue
        bias_nets = [
            net
            for net in (row["D"], row["G"], row["S"])
            if _has_bias_marker(net)
        ]
        if not bias_nets:
            continue
        structures.append(
            _structure_record(
                index=0,
                structure_type="bias_single",
                variant="bias_named_single_device",
                devices=[row],
                net_roles={
                    "input": [row["G"]] if row["G"] is not None else [],
                    "output": [row["D"]] if row["D"] is not None else [],
                    "bias": sorted(set(bias_nets), key=str),
                    "source": [row["S"]] if row["S"] is not None else [],
                    "supply": [row["S"]] if is_rail_net(row["S"]) else [],
                },
                reason="single MOS touches a bias-named net and is not part of a higher-priority structure",
                evidence=["bias_net_name", "report_only_structure_type"],
            )
        )
    return sorted(structures, key=lambda item: tuple(item["memberNames"]))


def _find_unknown_singles(
    rows: list[dict[str, Any]], blocked_device_ids: set[str]
) -> list[dict[str, Any]]:
    structures: list[dict[str, Any]] = []
    for row in rows:
        if row["deviceId"] in blocked_device_ids:
            continue
        if row["deviceKind"] not in {"nmos", "pmos"}:
            continue
        structures.append(
            _structure_record(
                index=0,
                structure_type="unknown_single",
                variant="unclassified_single_mos",
                devices=[row],
                net_roles={
                    "input": [row["G"]] if row["G"] is not None else [],
                    "output": [row["D"]] if row["D"] is not None else [],
                    "bias": [],
                    "source": [row["S"]] if row["S"] is not None else [],
                    "supply": [row["S"]] if is_rail_net(row["S"]) else [],
                },
                reason="single MOS remained unclassified after known topology rules",
                evidence=["unknown_single", "report_only_structure_type"],
                confidence="low",
            )
        )
    return sorted(structures, key=lambda item: tuple(item["memberNames"]))


def classify_topologies(graph: dict[str, Any]) -> list[dict[str, Any]]:
    """Return deterministic structure records for a canonical device graph."""

    rows = [_device_row(item) for item in graph.get("devices", [])]
    extra_control_gates = _numbered_digital_control_gates(rows)
    cross_coupled = _find_cross_coupled_pairs(rows)
    cross_devices = {
        device_id
        for structure in cross_coupled
        for device_id in structure["deviceIds"]
    }
    latch_pairs = _find_latch_pairs(rows, cross_coupled)
    latch_devices = {
        device_id
        for structure in latch_pairs
        for device_id in structure["deviceIds"]
    }
    current_mirrors = _find_current_mirrors(rows, extra_control_gates)
    current_mirrors = [
        structure
        for structure in current_mirrors
        if not (set(structure["deviceIds"]) & (cross_devices | latch_devices))
    ]
    mirror_devices = {
        device_id
        for structure in current_mirrors
        for device_id in structure["deviceIds"]
    }
    diff_pairs = _find_diff_pairs(
        rows,
        mirror_devices | cross_devices | latch_devices,
        extra_control_gates,
    )
    diff_pair_devices = {
        device_id
        for structure in diff_pairs
        for device_id in structure["deviceIds"]
    }
    blocked = mirror_devices | diff_pair_devices | cross_devices | latch_devices
    stacks = _find_common_gate_stacks(rows, blocked, extra_control_gates)
    stack_devices = {
        device_id
        for structure in stacks
        for device_id in structure["deviceIds"]
    }
    blocked |= stack_devices
    switch_or_control = _find_switch_or_control_banks(
        rows,
        blocked,
        extra_control_gates,
    )
    switch_devices = {
        device_id
        for structure in switch_or_control
        for device_id in structure["deviceIds"]
    }
    blocked |= switch_devices
    diode_connected = _find_diode_connected(rows, blocked)
    diode_devices = {
        device_id
        for structure in diode_connected
        for device_id in structure["deviceIds"]
    }
    blocked |= diode_devices
    bias_singles = _find_bias_singles(rows, blocked)
    bias_devices = {
        device_id
        for structure in bias_singles
        for device_id in structure["deviceIds"]
    }
    blocked |= bias_devices
    unknown_singles = _find_unknown_singles(rows, blocked)

    structures = (
        cross_coupled
        + latch_pairs
        + current_mirrors
        + diff_pairs
        + stacks
        + switch_or_control
        + diode_connected
        + bias_singles
        + unknown_singles
    )
    counters: Counter[str] = Counter()
    for structure in structures:
        counters[structure["structureType"]] += 1
        prefix = STRUCTURE_PREFIXES[structure["structureType"]]
        structure["structureId"] = f"TOPO_{prefix}_{counters[structure['structureType']]}"
    return structures


def structures_by_type(structures: list[dict[str, Any]]) -> dict[str, int]:
    return dict(Counter(item["structureType"] for item in structures))
