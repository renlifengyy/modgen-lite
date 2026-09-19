"""CLI for offline Modgen L2 targetizer selection handoff."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence, TextIO

from modgen_lite.selector import (
    select_create_allowed_candidates,
    skill_literal_for_selection,
)
from modgen_lite.schema import load_json


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="modgen-l2-select",
        description=(
            "Build fail-closed Modgen L2 targetizer selection from an offline "
            "circuit-classifier report."
        ),
    )
    parser.add_argument(
        "--report",
        required=True,
        type=Path,
        help="Path to a circuit-classification-report-v1 JSON file.",
    )
    parser.add_argument(
        "--catalog",
        required=True,
        type=Path,
        help="Path to a circuit-classifier-template-catalog-v1 JSON file.",
    )
    parser.add_argument(
        "--pdk-profile",
        type=Path,
        help=(
            "Optional circuit-classifier-pdk-profile-v1 JSON gate. When set, "
            "report and catalog master cells must match this PDK profile."
        ),
    )
    parser.add_argument(
        "--format",
        choices=("json", "skill"),
        default="json",
        help="Output JSON selection contract or SKILL literal records.",
    )
    return parser


def render_selection(selection: dict, output_format: str) -> str:
    if output_format == "json":
        return json.dumps(selection, indent=2, ensure_ascii=False)
    if output_format == "skill":
        return skill_literal_for_selection(selection)
    raise ValueError(f"unsupported output format: {output_format}")


def run(args: argparse.Namespace, stdout: TextIO) -> int:
    report = load_json(args.report)
    catalog = load_json(args.catalog)
    pdk_profile = load_json(args.pdk_profile) if args.pdk_profile else None
    selection = select_create_allowed_candidates(report, catalog, pdk_profile)
    stdout.write(render_selection(selection, args.format))
    stdout.write("\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args, sys.stdout)
    except Exception as exc:  # pragma: no cover - exact exceptions tested upstream.
        print(f"modgen-l2-select: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
