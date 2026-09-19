"""Offline targetizer policy for circuit classifier reports."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from modgen_lite.schema import (
    PROMOTION_STATUSES,
    validate_classification_report,
    validate_report_pdk_compatibility,
    validate_template_catalog,
    validate_template_catalog_pdk_compatibility,
)


REPORT_ONLY_TYPES = {
    "diode_connected",
    "switch_or_control_bank",
    "bias_single",
    "unknown_single",
    "latch_pair",
    "self_tied_mos",
    "bias_control_single",
    "unknown",
}

MODGEN_CREATE_TYPES = {
    "current_mirror",
    "diff_pair",
    "common_gate_stack",
    "cross_coupled_pair",
}

REQUIRED_TOPOLOGY_EVIDENCE = {
    "current_mirror": (
        "common_gate_shared_source",
        "diode_reference_present",
        "fanout_output_device_present",
    ),
    "diff_pair": (
        "common_source",
        "two_gate_nets",
        "two_drain_nets",
    ),
    "common_gate_stack": (
        "common_gate",
        "source_drain_chain",
        "chain_net=",
    ),
    "cross_coupled_pair": (
        "cross_coupled_gate_drain",
        "same_kind_pair",
        "common_source",
    ),
}

COMPOUND_TOPOLOGY_EVIDENCE = {
    "common_source_two_gate_nets": (
        "common_source",
        "two_gate_nets",
        "two_drain_nets",
    ),
    "common_gate_sd_chain": (
        "common_gate",
        "source_drain_chain",
    ),
}


def _match_template(
    structure: dict[str, Any], catalog: dict[str, Any]
) -> dict[str, Any] | None:
    structure_type = structure["structureType"]
    variant = structure.get("variant", "")
    for item in catalog["templates"]:
        if item["structureType"] != structure_type:
            continue
        if item["variant"] not in ("any", variant):
            continue
        return item
    return None


def _targetizer_record(
    structure: dict[str, Any],
    *,
    promotion_status: str,
    template_id: str | None,
    selection_reason: str,
    blocked_by: tuple[str, ...] = (),
    template_apply_allowed: bool = False,
    template_blocked_by: tuple[str, ...] = (),
    template_selection_reason: str | None = None,
) -> dict[str, Any]:
    if promotion_status not in PROMOTION_STATUSES:
        raise ValueError(f"unknown promotion_status: {promotion_status}")
    return {
        "structureId": structure["structureId"],
        "structureType": structure["structureType"],
        "promotionStatus": promotion_status,
        "templateId": template_id,
        "selectionReason": selection_reason,
        "blockedBy": list(blocked_by),
        "templateApplyAllowed": template_apply_allowed,
        "templateBlockedBy": list(template_blocked_by),
        "templateSelectionReason": (
            template_selection_reason
            or "Reuse Template application is not allowed for this record."
        ),
    }


def _structure_device_kind(structure: dict[str, Any]) -> str | None:
    device_type = structure.get("deviceType")
    if isinstance(device_type, str):
        return device_type
    classifier_fields = structure.get("classifierFields", {})
    if isinstance(classifier_fields, dict):
        field_value = classifier_fields.get("device_type")
        if isinstance(field_value, str):
            return field_value
    return None


def _structure_master_cell(structure: dict[str, Any]) -> str | None:
    master_cell = structure.get("masterCell")
    if isinstance(master_cell, str):
        return master_cell
    classifier_fields = structure.get("classifierFields", {})
    if isinstance(classifier_fields, dict):
        field_value = classifier_fields.get("master")
        if isinstance(field_value, str):
            return field_value
    return None


def _classifier_fields(structure: dict[str, Any]) -> dict[str, Any]:
    fields = structure.get("classifierFields", {})
    if isinstance(fields, dict):
        return fields
    return {}


def _string_items(value: Any) -> list[str]:
    if isinstance(value, str) and value:
        return [value]
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item]


def _topology_evidence_items(structure: dict[str, Any]) -> list[str]:
    evidence = _string_items(structure.get("evidence", []))
    fields = _classifier_fields(structure)
    evidence.extend(_string_items(fields.get("evidence")))
    for item in tuple(evidence):
        evidence.extend(COMPOUND_TOPOLOGY_EVIDENCE.get(item, ()))
    chain_net = fields.get("chain_net")
    if isinstance(chain_net, str) and chain_net:
        evidence.append(f"chain_net={chain_net}")
    return evidence


def _has_required_topology_evidence(structure: dict[str, Any]) -> bool:
    required = REQUIRED_TOPOLOGY_EVIDENCE.get(structure["structureType"], ())
    if not required:
        return True

    evidence = _topology_evidence_items(structure)
    for token in required:
        if token.endswith("="):
            if not any(item.startswith(token) for item in evidence):
                return False
            continue
        if token not in evidence:
            return False
    return True


def _profile_control_aliases(pdk_profile: dict[str, Any] | None) -> set[str]:
    if pdk_profile is None:
        return set()
    net_role_aliases = pdk_profile.get("netRoleAliases", {})
    if not isinstance(net_role_aliases, dict):
        return set()
    return {
        item.lower()
        for item in _string_items(net_role_aliases.get("control", []))
    }


def _structure_gate_nets(structure: dict[str, Any]) -> list[str]:
    fields = _classifier_fields(structure)
    gates = _string_items(fields.get("gate"))
    gates.extend(_string_items(fields.get("gate_nets")))
    net_roles = structure.get("netRoles", {})
    if isinstance(net_roles, dict):
        gates.extend(_string_items(net_roles.get("input", [])))
    return gates


def _has_control_like_gate(
    structure: dict[str, Any], pdk_profile: dict[str, Any] | None
) -> bool:
    fields = _classifier_fields(structure)
    if fields.get("gate_role") == "control":
        return True

    control_aliases = _profile_control_aliases(pdk_profile)
    if not control_aliases:
        return False
    return any(
        gate.lower() in control_aliases
        for gate in _structure_gate_nets(structure)
    )


def _validated_template_profile(
    structure: dict[str, Any], template: dict[str, Any]
) -> dict[str, Any] | None:
    validation = structure.get("templateValidation")
    if not isinstance(validation, dict):
        return None
    if validation.get("templateId") != template["templateId"]:
        return None
    evidence = validation.get("evidence", [])
    if not isinstance(evidence, list) or not evidence:
        return None
    profile_id = validation.get("profileId")
    if not isinstance(profile_id, str) or not profile_id:
        return None
    return validation


def _template_blockers(
    structure: dict[str, Any], template: dict[str, Any]
) -> tuple[str, ...]:
    blockers: list[str] = []
    requirements = template.get("requirements", {})
    if not isinstance(requirements, dict):
        requirements = {}

    allowed_kinds = requirements.get("allowedDeviceKinds", [])
    device_kind = _structure_device_kind(structure)
    if allowed_kinds and device_kind not in allowed_kinds:
        blockers.append("device_kind_not_supported")

    allowed_masters = requirements.get("allowedMasterCells", [])
    master_cell = _structure_master_cell(structure)
    if allowed_masters and master_cell not in allowed_masters:
        blockers.append("master_cell_not_supported")

    if requirements.get("requiresValidatedIntentProfile", False):
        if _validated_template_profile(structure, template) is None:
            blockers.append("missing_validated_intent_profile")

    return tuple(blockers)


def _template_apply_decision(
    structure: dict[str, Any], template: dict[str, Any] | None
) -> tuple[str | None, bool, tuple[str, ...], str]:
    if template is None:
        return (
            None,
            False,
            ("missing_template",),
            "No Reuse Template catalog entry matched this structure.",
        )

    template_id = template["templateId"]
    if template["validationStatus"] != "validated":
        status = template["validationStatus"]
        return (
            template_id,
            False,
            (f"template_{status}",),
            "Matched Reuse Template is not validated for apply.",
        )

    blockers = _template_blockers(structure, template)
    if blockers:
        return (
            template_id,
            False,
            blockers,
            (
                "Matched Reuse Template exists, but apply requirements are "
                "not satisfied."
            ),
        )

    if template["promotionStatusWhenMatched"] != "create_allowed":
        return (
            template_id,
            False,
            ("template_policy_blocks_apply",),
            "Matched Reuse Template policy does not allow automatic apply.",
        )

    return (
        template_id,
        True,
        (),
        "Validated Reuse Template matched structure and PDK profile.",
    )


def _create_policy_blockers(
    structure: dict[str, Any], pdk_profile: dict[str, Any] | None
) -> tuple[str, ...]:
    blockers: list[str] = []

    if structure.get("confidence") != "high":
        blockers.append("topology_confidence_not_high")

    evidence = structure.get("evidence", [])
    if not isinstance(evidence, list) or not evidence:
        blockers.append("missing_topology_evidence")
    elif not _has_required_topology_evidence(structure):
        structure_type = structure["structureType"]
        blockers.append(f"missing_{structure_type}_topology_evidence")

    device_ids = structure.get("deviceIds", [])
    if not isinstance(device_ids, list) or len(device_ids) < 2:
        blockers.append("insufficient_devices_for_modgen_create")

    member_names = structure.get("memberNames", [])
    if not isinstance(member_names, list) or len(member_names) < 2:
        blockers.append("insufficient_members_for_modgen_create")

    if structure["structureType"] == "cross_coupled_pair":
        if structure.get("variant") != "gate_drain_reciprocal_pair":
            blockers.append("unsupported_cross_coupled_pair_variant")
        if (
            not isinstance(device_ids, list)
            or not isinstance(member_names, list)
            or len(device_ids) != 2
            or len(member_names) != 2
        ):
            blockers.append("cross_coupled_pair_requires_two_device_core")

    if pdk_profile is not None:
        template_eligibility = pdk_profile.get("templateEligibility", {})
        if (
            not isinstance(template_eligibility, dict)
            or template_eligibility.get(structure["structureType"]) is not True
        ):
            blockers.append("pdk_profile_blocks_structure_type")

    if _has_control_like_gate(structure, pdk_profile):
        blockers.append("control_like_gate_net")

    return tuple(blockers)


def _decide_structure(
    structure: dict[str, Any],
    catalog: dict[str, Any],
    pdk_profile: dict[str, Any] | None,
) -> dict[str, Any]:
    if structure["promotionStatus"] == "needs_user":
        return _targetizer_record(
            structure,
            promotion_status="needs_user",
            template_id=None,
            selection_reason="Classifier marked this structure as needs_user.",
            blocked_by=("ambiguous_intent",),
        )

    if structure["structureType"] in REPORT_ONLY_TYPES:
        return _targetizer_record(
            structure,
            promotion_status="recognized_report_only",
            template_id=None,
            selection_reason="Structure type is report-only for Modgen v1.",
            blocked_by=("report_only_structure_type",),
        )

    if structure["structureType"] == "unclassified_single_mos":
        return _targetizer_record(
            structure,
            promotion_status="unknown",
            template_id=None,
            selection_reason="Single MOS remained unclassified after known patterns.",
            blocked_by=("unclassified_single_mos",),
        )

    if structure["structureType"] not in MODGEN_CREATE_TYPES:
        return _targetizer_record(
            structure,
            promotion_status="recognized_report_only",
            template_id=None,
            selection_reason="Structure type is not a Modgen create target.",
            blocked_by=("not_modgen_create_type",),
        )

    create_blockers = _create_policy_blockers(structure, pdk_profile)
    if create_blockers:
        return _targetizer_record(
            structure,
            promotion_status="needs_user",
            template_id=None,
            selection_reason=(
                "Structure matches a Modgen-create topology, but create "
                "policy evidence is incomplete."
            ),
            blocked_by=create_blockers,
        )

    template = _match_template(structure, catalog)
    (
        template_id,
        template_apply_allowed,
        template_blocked_by,
        template_selection_reason,
    ) = _template_apply_decision(structure, template)

    return _targetizer_record(
        structure,
        promotion_status="create_allowed",
        template_id=template_id,
        selection_reason=(
            "Structure is eligible for Modgen constraint creation; Reuse "
            "Template application is tracked separately."
        ),
        template_apply_allowed=template_apply_allowed,
        template_blocked_by=template_blocked_by,
        template_selection_reason=template_selection_reason,
    )


def _rebuild_promotion_summary(report: dict[str, Any]) -> None:
    counts: dict[str, int] = {}
    for structure in report["structures"]:
        status = structure["promotionStatus"]
        counts[status] = counts.get(status, 0) + 1
    report["graphSummary"]["structuresByPromotionStatus"] = counts


def targetize_report(
    report: dict[str, Any],
    catalog: dict[str, Any],
    pdk_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a report copy with targetizer decisions applied.

    This function is an offline policy mirror. It never calls an external layout
    tool and never writes external state.
    """

    validate_classification_report(report)
    validate_template_catalog(catalog)
    if pdk_profile is not None:
        validate_report_pdk_compatibility(report, pdk_profile)
        validate_template_catalog_pdk_compatibility(catalog, pdk_profile)

    if catalog["pdkProfile"] != report["pdkProfile"]:
        raise ValueError(
            "template catalog pdkProfile must match classification report pdkProfile"
        )

    updated = deepcopy(report)
    create_allowed: list[dict[str, Any]] = []
    targetizer_records: list[dict[str, Any]] = []

    for structure in updated["structures"]:
        record = _decide_structure(structure, catalog, pdk_profile)
        structure["promotionStatus"] = record["promotionStatus"]
        targetizer_records.append(record)
        if record["promotionStatus"] == "create_allowed":
            create_allowed.append(record)

    updated["targetizerRecords"] = targetizer_records
    updated["createAllowedCandidates"] = create_allowed
    if updated.get("reportMode", "full") == "full":
        _rebuild_promotion_summary(updated)
    else:
        updated["graphSummary"]["structuresByPromotionStatus"]["create_allowed"] = (
            len(create_allowed)
        )

    validate_classification_report(updated)
    return updated
