"""Small end-to-end pipeline for the public Modgen Lite demo."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from modgen_lite.report_builder import build_report_from_device_graph
from modgen_lite.schema import load_json
from modgen_lite.selector import select_create_allowed_candidates
from modgen_lite.spice_importer import graph_from_spice


def classify_and_select(
    netlist: Path,
    *,
    catalog_path: Path,
    profile_path: Path,
) -> dict[str, Any]:
    """Parse one flat MOS netlist and return report plus selected candidates."""

    profile = load_json(profile_path)
    catalog = load_json(catalog_path)
    graph = graph_from_spice(
        netlist,
        pdk_profile=profile["pdkProfileId"],
        target={"lib": "demo", "cell": netlist.stem, "view": "netlist"},
    )
    report = build_report_from_device_graph(
        graph,
        classifier_version="modgen-lite-0.1",
        evidence=("synthetic_demo_input",),
    )
    selection = select_create_allowed_candidates(report, catalog, profile)
    return {"report": report, "selection": selection}


def write_json(value: dict[str, Any], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
