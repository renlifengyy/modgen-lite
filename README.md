# Modgen Lite

Modgen Lite is a small, portable reference implementation for a useful part of
analog layout automation: turn a flat MOS netlist into deterministic topology
records, apply an explicit template policy, and emit a fail-closed candidate
contract.

This public edition is intentionally offline. It does not connect to a layout
editor, modify a cell view, contain a foundry PDK, or claim that topology
recognition alone is enough to authorize layout mutation.

## What it demonstrates

1. Parse a small SPICE/Spectre MOS netlist.
2. Build a canonical device graph.
3. Recognize current mirrors, differential pairs, common-gate stacks, and
   other structures with deterministic rules.
4. Require confidence, topology evidence, profile compatibility, and a matching
   template before returning `create_allowed`.
5. Keep report-only and ambiguous structures visible instead of guessing.

## Quick start

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -e . pytest
pytest -q
```

To run the complete demo from a netlist, use:

```powershell
py -3 -c "from pathlib import Path; from modgen_lite.pipeline import classify_and_select, write_json; write_json(classify_and_select(Path('examples/current_mirror.sp'), catalog_path=Path('config/template_catalog.json'), profile_path=Path('config/generic_profile.json')), Path('outputs/current_mirror.json'))"
```

## Scope and non-goals

The repository contains synthetic examples only. It deliberately excludes
company names, customer data, production library/cell names, foundry files,
layout database access, bridge credentials, screenshots, and internal run
evidence. The output is a research and contribution starting point, not a
production APR flow.

## Design principle

Recognition is not permission. A structure can be recognized and still remain
`needs_user`, `needs_template`, or `recognized_report_only`. Any downstream
tool must independently validate the target, environment, template, and
readback before mutation.

## License

MIT. See [LICENSE](LICENSE).
