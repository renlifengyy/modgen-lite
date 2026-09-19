"""Build Modgen L2 candidate input from offline targetizer decisions."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from modgen_lite.targetizer import targetize_report


SELECTION_SCHEMA_VERSION = "modgen-l2-targetizer-selection-v1"
SELECTION_MODE = "targetizer_modgen_create_allowed"


def _as_string(value: Any) -> str | None:
    if isinstance(value, str) and value:
        return value
    return None


def _as_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def _first_string(value: Any) -> str | None:
    values = _as_string_list(value)
    if values:
        return values[0]
    return None


def _classifier_fields(structure: dict[str, Any]) -> dict[str, Any]:
    fields = structure.get("classifierFields", {})
    if isinstance(fields, dict):
        return fields
    return {}


def _net_role_values(structure: dict[str, Any], role: str) -> list[str]:
    net_roles = structure.get("netRoles", {})
    if not isinstance(net_roles, dict):
        return []
    return _as_string_list(net_roles.get(role))


def _current_mirror_subtype(structure: dict[str, Any]) -> str:
    fields = _classifier_fields(structure)
    gate_net = _as_string(fields.get("gate"))
    fanout_nets = _as_string_list(fields.get("fanout_nets"))
    gate_role = _as_string(fields.get("gate_role"))

    if gate_net and gate_net in fanout_nets:
        return "current_mirror_local_reference"
    if gate_role == "control":
        return "current_mirror_control_gated"
    return "current_mirror_external_bias"


def _diff_pair_subtype(structure: dict[str, Any]) -> str:
    fields = _classifier_fields(structure)
    evidence = _as_string(fields.get("evidence"))
    if evidence and "latch" in evidence:
        return "latch_cross_coupled_candidate"
    return "diff_pair_input_candidate"


def _structure_subtype(structure: dict[str, Any]) -> str:
    structure_type = structure["structureType"]
    if structure_type == "current_mirror":
        return _current_mirror_subtype(structure)
    if structure_type == "diff_pair":
        return _diff_pair_subtype(structure)
    return structure.get("variant", "unknown")


def _candidate_from_structure(
    structure: dict[str, Any], targetizer_record: dict[str, Any]
) -> dict[str, Any]:
    fields = _classifier_fields(structure)
    candidate_id = (
        _as_string(structure.get("sourceCandidateId"))
        or _as_string(structure.get("structureId"))
        or targetizer_record["structureId"]
    )
    template_validation = structure.get("templateValidation", {})
    if not isinstance(template_validation, dict):
        template_validation = {}

    return {
        "candidateId": candidate_id,
        "intentId": f"INTENT_{candidate_id}",
        "source": "modgen_lite_targetizer",
        "structureId": structure["structureId"],
        "structureType": structure["structureType"],
        "structureSubtype": _structure_subtype(structure),
        "variant": structure.get("variant", "unknown"),
        "promotionStatus": targetizer_record["promotionStatus"],
        "selectionReason": targetizer_record["selectionReason"],
        "blockedBy": list(targetizer_record.get("blockedBy", [])),
        "templateId": targetizer_record.get("templateId"),
        "templateApplyAllowed": targetizer_record.get(
            "templateApplyAllowed", False
        ),
        "templateBlockedBy": list(targetizer_record.get("templateBlockedBy", [])),
        "templateSelectionReason": targetizer_record.get(
            "templateSelectionReason"
        ),
        "templateValidation": deepcopy(template_validation),
        "memberNames": list(structure.get("memberNames", [])),
        "deviceIds": list(structure.get("deviceIds", [])),
        "figGroupNames": list(structure.get("figGroupNames", [])),
        "deviceType": structure.get("deviceType"),
        "masterCell": structure.get("masterCell"),
        "netRoles": deepcopy(structure.get("netRoles", {})),
        "gateNet": _as_string(fields.get("gate")),
        "sharedNet": _as_string(fields.get("shared_net")),
        "sharedSide": _as_string(fields.get("shared_side")),
        "sourceNet": _as_string(fields.get("source"))
        or _first_string(fields.get("source_nets"))
        or _first_string(_net_role_values(structure, "source")),
        "gateNets": _as_string_list(fields.get("gate_nets"))
        or _net_role_values(structure, "input"),
        "drainNets": _as_string_list(fields.get("drain_nets"))
        or _net_role_values(structure, "output"),
        "sourceNets": _as_string_list(fields.get("source_nets"))
        or _net_role_values(structure, "source"),
        "fanoutNets": _as_string_list(fields.get("fanout_nets")),
        "evidence": list(structure.get("evidence", [])),
    }


def select_create_allowed_candidates(
    report: dict[str, Any],
    catalog: dict[str, Any],
    pdk_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a fail-closed Modgen L2 selection from a classifier report.

    The selector is an offline adapter. It never calls a layout tool or writes
    external state; it only returns a deterministic candidate contract.
    """

    targetized = targetize_report(report, catalog, pdk_profile)
    structures_by_id = {
        structure["structureId"]: structure for structure in targetized["structures"]
    }
    candidates: list[dict[str, Any]] = []

    for record in targetized["createAllowedCandidates"]:
        if record["promotionStatus"] != "create_allowed":
            continue
        structure = structures_by_id.get(record["structureId"])
        if structure is None:
            raise ValueError(
                f"createAllowedCandidates references missing structure: "
                f"{record['structureId']}"
            )
        candidates.append(_candidate_from_structure(structure, record))

    status = "OK" if candidates else "NO_CREATE_ALLOWED"
    reason = (
        "targetizer_selected_modgen_create_allowed_candidates"
        if candidates
        else "no_create_allowed_candidates"
    )
    return {
        "schemaVersion": SELECTION_SCHEMA_VERSION,
        "selectionMode": SELECTION_MODE,
        "status": status,
        "reason": reason,
        "classifierVersion": targetized["classifierVersion"],
        "pdkProfile": targetized["pdkProfile"],
        "target": deepcopy(targetized["target"]),
        "candidateCount": len(candidates),
        "candidates": candidates,
    }


def _skill_quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _skill_value(value: Any) -> str:
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "t" if value else "nil"
    if isinstance(value, str):
        return _skill_quote(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        if not value:
            return "nil"
        return "list(" + " ".join(_skill_value(item) for item in value) + ")"
    raise TypeError(f"unsupported SKILL literal value: {value!r}")


def _candidate_skill_fields(candidate: dict[str, Any]) -> list[tuple[str, Any]]:
    template_validation = candidate.get("templateValidation", {})
    profile_id = None
    if isinstance(template_validation, dict):
        profile_id = template_validation.get("profileId")
    return [
        ("candidateId", candidate["candidateId"]),
        ("intentId", candidate["intentId"]),
        ("source", candidate["source"]),
        ("structureId", candidate["structureId"]),
        ("structureType", candidate["structureType"]),
        ("structureSubtype", candidate["structureSubtype"]),
        ("promotionStatus", candidate["promotionStatus"]),
        ("selectionReason", candidate["selectionReason"]),
        ("templateId", candidate["templateId"]),
        ("templateApplyAllowed", candidate["templateApplyAllowed"]),
        ("templateBlockedBy", candidate["templateBlockedBy"]),
        ("templateValidationProfileId", profile_id),
        ("memberNames", candidate["memberNames"]),
        ("figGroupNames", candidate["figGroupNames"]),
        ("deviceType", candidate["deviceType"]),
        ("masterCell", candidate["masterCell"]),
        ("gateNet", candidate["gateNet"]),
        ("sharedNet", candidate["sharedNet"]),
        ("sharedSide", candidate["sharedSide"]),
        ("sourceNet", candidate["sourceNet"]),
        ("gateNets", candidate["gateNets"]),
        ("drainNets", candidate["drainNets"]),
        ("sourceNets", candidate["sourceNets"]),
        ("fanoutNets", candidate["fanoutNets"]),
    ]


def _candidate_skill_literal(candidate: dict[str, Any]) -> str:
    parts = ["list(nil"]
    for key, value in _candidate_skill_fields(candidate):
        if value in (None, [], {}):
            continue
        parts.append(f"'{key} {_skill_value(value)}")
    return "\n    ".join(parts) + ")"


def skill_literal_for_selection(selection: dict[str, Any]) -> str:
    """Return a SKILL literal list for modgen_l2_loadTargetizerCandidates."""

    candidates = selection.get("candidates", [])
    if not candidates:
        return "nil"
    records = [_candidate_skill_literal(candidate) for candidate in candidates]
    return "list(\n  " + "\n  ".join(records) + "\n)"
