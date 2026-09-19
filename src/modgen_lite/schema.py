"""Utilities for offline circuit classifier fixtures and report validation."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


REPORT_SCHEMA_VERSION = "circuit-classification-report-v1"
DEVICE_GRAPH_SCHEMA_VERSION = "circuit-device-graph-v1"
PDK_PROFILE_SCHEMA_VERSION = "circuit-classifier-pdk-profile-v1"
TEMPLATE_CATALOG_SCHEMA_VERSION = "circuit-classifier-template-catalog-v1"

PROMOTION_STATUSES: tuple[str, ...] = (
    "create_allowed",
    "recognized_report_only",
    "needs_template",
    "needs_user",
    "ignore_for_modgen",
    "unknown",
)

STRUCTURE_TYPES: tuple[str, ...] = (
    "current_mirror",
    "diff_pair",
    "common_gate_stack",
    "diode_connected",
    "switch_or_control_bank",
    "bias_single",
    "unknown_single",
    "cross_coupled_pair",
    "latch_pair",
    "self_tied_mos",
    "bias_control_single",
    "unclassified_single_mos",
    "unknown",
)


def load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def _require_mapping(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"{key} must be an object")
    return value


def _require_list(data: dict[str, Any], key: str) -> list[Any]:
    value = data.get(key)
    if not isinstance(value, list):
        raise ValueError(f"{key} must be a list")
    return value


def _require_string(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _require_int(data: dict[str, Any], key: str) -> int:
    value = data.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{key} must be an integer")
    return value


def validate_classification_report(report: dict[str, Any]) -> None:
    if report.get("schemaVersion") != REPORT_SCHEMA_VERSION:
        raise ValueError(
            "classificationReport.schemaVersion must be "
            f"{REPORT_SCHEMA_VERSION}"
        )

    for key in ("classifierVersion", "pdkProfile"):
        _require_string(report, key)
    report_mode = report.get("reportMode", "full")
    if report_mode not in ("full", "summary_only"):
        raise ValueError("reportMode must be full or summary_only")

    target = _require_mapping(report, "target")
    for key in ("lib", "cell", "view"):
        _require_string(target, key)

    graph_summary = _require_mapping(report, "graphSummary")
    for key in ("mappedDevices", "totalDevices"):
        count = _require_int(graph_summary, key)
        if count < 0:
            raise ValueError(f"graphSummary.{key} must be non-negative")
    if "unmappedDevices" in graph_summary:
        unmapped = _require_int(graph_summary, "unmappedDevices")
        if unmapped < 0:
            raise ValueError("graphSummary.unmappedDevices must be non-negative")

    if graph_summary["mappedDevices"] > graph_summary["totalDevices"]:
        raise ValueError("mappedDevices cannot exceed totalDevices")

    by_type = _require_mapping(graph_summary, "structuresByType")
    by_status = _require_mapping(graph_summary, "structuresByPromotionStatus")
    for status in by_status:
        if status not in PROMOTION_STATUSES:
            raise ValueError(f"unknown promotion status in summary: {status}")
    for structure_type in by_type:
        if structure_type not in STRUCTURE_TYPES:
            raise ValueError(f"unknown structure type in summary: {structure_type}")

    structures = _require_list(report, "structures")
    structure_ids: set[str] = set()
    status_counts: dict[str, int] = {}
    type_counts: dict[str, int] = {}

    for item in structures:
        if not isinstance(item, dict):
            raise ValueError("structures entries must be objects")
        if item.get("schemaVersion") != "circuit-structure-v1":
            raise ValueError("structure schemaVersion must be circuit-structure-v1")
        structure_id = _require_string(item, "structureId")
        if structure_id in structure_ids:
            raise ValueError(f"duplicate structureId: {structure_id}")
        structure_ids.add(structure_id)

        structure_type = _require_string(item, "structureType")
        if structure_type not in STRUCTURE_TYPES:
            raise ValueError(f"unknown structureType: {structure_type}")

        promotion_status = _require_string(item, "promotionStatus")
        if promotion_status not in PROMOTION_STATUSES:
            raise ValueError(f"unknown promotionStatus: {promotion_status}")

        if _require_string(item, "confidence") not in ("high", "medium", "low"):
            raise ValueError("confidence must be high, medium, or low")
        _require_string(item, "reason")
        _require_list(item, "deviceIds")
        _require_list(item, "memberNames")
        _require_mapping(item, "netRoles")
        _require_list(item, "evidence")

        status_counts[promotion_status] = status_counts.get(promotion_status, 0) + 1
        type_counts[structure_type] = type_counts.get(structure_type, 0) + 1

    for key, expected in by_type.items():
        if not isinstance(expected, int):
            raise ValueError(f"structuresByType.{key} must be an integer")
        if report_mode == "full" and type_counts.get(key, 0) != expected:
            raise ValueError(f"structuresByType.{key} does not match structures")

    for key, expected in by_status.items():
        if not isinstance(expected, int):
            raise ValueError(
                f"structuresByPromotionStatus.{key} must be an integer"
            )
        if report_mode == "full" and status_counts.get(key, 0) != expected:
            raise ValueError(
                f"structuresByPromotionStatus.{key} does not match structures"
            )

    _require_list(report, "unknownDevices")
    warnings = _require_list(report, "warnings")
    if any(not isinstance(item, str) for item in warnings):
        raise ValueError("warnings entries must be strings")

    create_allowed = _require_list(report, "createAllowedCandidates")
    for item in create_allowed:
        if not isinstance(item, dict):
            raise ValueError("createAllowedCandidates entries must be objects")
        if item.get("promotionStatus") != "create_allowed":
            raise ValueError("createAllowedCandidates may only contain create_allowed")
        structure_id = _require_string(item, "structureId")
        if structure_id not in structure_ids:
            raise ValueError(f"createAllowedCandidates references {structure_id}")

    if report_mode == "full" and by_status.get("create_allowed", 0) != len(create_allowed):
        raise ValueError("create_allowed summary must match createAllowedCandidates")


def validate_device_graph(graph: dict[str, Any]) -> None:
    if graph.get("schemaVersion") != DEVICE_GRAPH_SCHEMA_VERSION:
        raise ValueError(
            "deviceGraph.schemaVersion must be "
            f"{DEVICE_GRAPH_SCHEMA_VERSION}"
        )
    _require_string(graph, "pdkProfile")
    target = _require_mapping(graph, "target")
    for key in ("lib", "cell", "view"):
        _require_string(target, key)

    for key in ("deviceCount", "mappedDevices", "unmappedDevices"):
        count = _require_int(graph, key)
        if count < 0:
            raise ValueError(f"{key} must be non-negative")

    devices = _require_list(graph, "devices")
    structures = _require_list(graph, "structures")
    if len(devices) != graph["deviceCount"]:
        raise ValueError("deviceCount must match devices length")
    if graph["mappedDevices"] + graph["unmappedDevices"] != graph["deviceCount"]:
        raise ValueError("mappedDevices plus unmappedDevices must equal deviceCount")

    device_ids: set[str] = set()
    for item in devices:
        if not isinstance(item, dict):
            raise ValueError("device entries must be objects")
        if item.get("schemaVersion") != "circuit-device-v1":
            raise ValueError("device schemaVersion must be circuit-device-v1")
        device_id = _require_string(item, "deviceId")
        if device_id in device_ids:
            raise ValueError(f"duplicate deviceId: {device_id}")
        device_ids.add(device_id)
        if _require_string(item, "deviceKind") not in ("nmos", "pmos", "unknown"):
            raise ValueError("deviceKind must be nmos, pmos, or unknown")
        _require_string(item, "masterName")
        _require_mapping(item, "terminalNets")

    for item in structures:
        if not isinstance(item, dict):
            raise ValueError("structure entries must be objects")
        for device_id in _require_list(item, "deviceIds"):
            if device_id not in device_ids:
                raise ValueError(f"structure references unknown deviceId: {device_id}")


def validate_pdk_profile(profile: dict[str, Any]) -> None:
    if profile.get("schemaVersion") != PDK_PROFILE_SCHEMA_VERSION:
        raise ValueError(
            "pdkProfile.schemaVersion must be "
            f"{PDK_PROFILE_SCHEMA_VERSION}"
        )
    _require_string(profile, "pdkProfileId")
    _require_string(profile, "description")
    device_masters = _require_mapping(profile, "deviceMasters")
    for key in ("nmos", "pmos"):
        values = device_masters.get(key)
        if not isinstance(values, list) or not values:
            raise ValueError(f"deviceMasters.{key} must be a non-empty list")
    terminal_aliases = _require_mapping(profile, "terminalAliases")
    for key in ("drain", "gate", "source", "bulk"):
        values = terminal_aliases.get(key)
        if not isinstance(values, list) or not values:
            raise ValueError(f"terminalAliases.{key} must be a non-empty list")
    net_role_aliases = _require_mapping(profile, "netRoleAliases")
    for key in ("vdd", "vss", "bias"):
        values = net_role_aliases.get(key)
        if not isinstance(values, list):
            raise ValueError(f"netRoleAliases.{key} must be a list")
    template_eligibility = _require_mapping(profile, "templateEligibility")
    for key in ("current_mirror", "diff_pair", "common_gate_stack"):
        if not isinstance(template_eligibility.get(key), bool):
            raise ValueError(f"templateEligibility.{key} must be a boolean")
    template_layer_map = _require_mapping(profile, "templateLayerMap")
    for key in ("active", "poly", "metal1", "metal2", "metal3", "metalTop"):
        layer_entry = _require_mapping(template_layer_map, key)
        _require_string(layer_entry, "layer")
        _require_string(layer_entry, "purpose")
    template_guard_ring = _require_mapping(profile, "templateGuardRing")
    current_mirror_guard = _require_mapping(template_guard_ring, "current_mirror")
    for key in ("type", "subType", "netPolicy"):
        _require_string(current_mirror_guard, key)
    guard_def_name = current_mirror_guard.get("defName")
    if not isinstance(guard_def_name, str):
        raise ValueError("templateGuardRing.current_mirror.defName must be a string")


def _structure_device_kind(item: dict[str, Any]) -> str | None:
    device_type = item.get("deviceType")
    if isinstance(device_type, str) and device_type:
        return device_type
    classifier_fields = item.get("classifierFields", {})
    if isinstance(classifier_fields, dict):
        field_value = classifier_fields.get("device_type")
        if isinstance(field_value, str) and field_value:
            return field_value
    return None


def _structure_master_cell(item: dict[str, Any]) -> str | None:
    master_cell = item.get("masterCell")
    if isinstance(master_cell, str) and master_cell:
        return master_cell
    classifier_fields = item.get("classifierFields", {})
    if isinstance(classifier_fields, dict):
        field_value = classifier_fields.get("master")
        if isinstance(field_value, str) and field_value:
            return field_value
    return None


def validate_report_pdk_compatibility(
    report: dict[str, Any], profile: dict[str, Any]
) -> None:
    validate_classification_report(report)
    validate_pdk_profile(profile)

    if profile["pdkProfileId"] != report["pdkProfile"]:
        raise ValueError("pdkProfile.pdkProfileId must match classification report")

    device_masters = profile["deviceMasters"]
    for item in report["structures"]:
        device_kind = _structure_device_kind(item)
        master_cell = _structure_master_cell(item)
        if device_kind not in ("nmos", "pmos"):
            continue
        if master_cell is None:
            structure_id = item["structureId"]
            raise ValueError(
                f"structure {structure_id} missing masterCell for PDK profile "
                "validation"
            )
        if master_cell not in device_masters[device_kind]:
            structure_id = item["structureId"]
            raise ValueError(
                f"structure {structure_id} masterCell {master_cell} is not "
                f"declared in pdkProfile.deviceMasters.{device_kind}"
            )


def validate_template_catalog_pdk_compatibility(
    catalog: dict[str, Any], profile: dict[str, Any]
) -> None:
    validate_template_catalog(catalog)
    validate_pdk_profile(profile)

    if profile["pdkProfileId"] != catalog["pdkProfile"]:
        raise ValueError("pdkProfile.pdkProfileId must match template catalog")

    device_masters = profile["deviceMasters"]
    template_eligibility = profile["templateEligibility"]
    for item in catalog["templates"]:
        structure_type = item["structureType"]
        if (
            item["promotionStatusWhenMatched"] == "create_allowed"
            and structure_type in template_eligibility
            and not template_eligibility[structure_type]
        ):
            template_id = item["templateId"]
            raise ValueError(
                f"template {template_id} is create_allowed but "
                f"pdkProfile.templateEligibility.{structure_type} is false"
            )

        requirements = item.get("requirements", {})
        if not isinstance(requirements, dict):
            continue
        allowed_kinds = requirements.get("allowedDeviceKinds", [])
        allowed_masters = requirements.get("allowedMasterCells", [])
        if not allowed_masters:
            continue
        if not allowed_kinds:
            allowed_kinds = ["nmos", "pmos"]

        declared_masters: set[str] = set()
        for device_kind in allowed_kinds:
            declared_masters.update(device_masters[device_kind])
        for master_cell in allowed_masters:
            if master_cell not in declared_masters:
                template_id = item["templateId"]
                raise ValueError(
                    f"template {template_id} allowedMasterCell {master_cell} "
                    "is not declared by pdkProfile.deviceMasters"
                )


def validate_template_catalog(catalog: dict[str, Any]) -> None:
    if catalog.get("schemaVersion") != TEMPLATE_CATALOG_SCHEMA_VERSION:
        raise ValueError(
            "templateCatalog.schemaVersion must be "
            f"{TEMPLATE_CATALOG_SCHEMA_VERSION}"
        )
    _require_string(catalog, "catalogId")
    _require_string(catalog, "pdkProfile")
    templates = _require_list(catalog, "templates")
    seen: set[str] = set()
    for item in templates:
        if not isinstance(item, dict):
            raise ValueError("template entries must be objects")
        template_id = _require_string(item, "templateId")
        if template_id in seen:
            raise ValueError(f"duplicate templateId: {template_id}")
        seen.add(template_id)
        structure_type = _require_string(item, "structureType")
        if structure_type not in STRUCTURE_TYPES:
            raise ValueError(f"unknown template structureType: {structure_type}")
        _require_string(item, "variant")
        validation_status = _require_string(item, "validationStatus")
        if validation_status not in ("validated", "experimental", "disabled"):
            raise ValueError("validationStatus must be validated, experimental, or disabled")
        promotion = _require_string(item, "promotionStatusWhenMatched")
        if promotion not in PROMOTION_STATUSES:
            raise ValueError(f"unknown promotionStatusWhenMatched: {promotion}")
        requirements = item.get("requirements", {})
        if requirements:
            if not isinstance(requirements, dict):
                raise ValueError("template requirements must be an object")
            allowed_kinds = requirements.get("allowedDeviceKinds", [])
            if not isinstance(allowed_kinds, list):
                raise ValueError("requirements.allowedDeviceKinds must be a list")
            for device_kind in allowed_kinds:
                if device_kind not in ("nmos", "pmos"):
                    raise ValueError(f"unknown allowedDeviceKinds item: {device_kind}")
            allowed_masters = requirements.get("allowedMasterCells", [])
            if not isinstance(allowed_masters, list):
                raise ValueError("requirements.allowedMasterCells must be a list")
            for master_cell in allowed_masters:
                if not isinstance(master_cell, str) or not master_cell:
                    raise ValueError("allowedMasterCells entries must be strings")
            requires_profile = requirements.get("requiresValidatedIntentProfile", False)
            if not isinstance(requires_profile, bool):
                raise ValueError(
                    "requirements.requiresValidatedIntentProfile must be a boolean"
                )
