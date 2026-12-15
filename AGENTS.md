# AGENTS.md

Modgen Lite is an offline reference implementation for analog layout automation.
It turns a flat SPICE or Spectre MOS netlist into deterministic topology records and applies a template policy to produce a fail-closed candidate contract. See [README.md](README.md).

## Repository map

- `src/modgen_lite/` contains the Python package. Start with `pipeline.py` for the netlist-to-selection flow, `topology_rules.py` for recognition, and `targetizer.py` and `selector.py` for candidate policy.
- `config/` contains the generic profile and template catalog.
- `examples/` contains synthetic current-mirror and differential-pair netlists.
- `tests/` contains pytest coverage for the pipeline. `.github/workflows/ci.yml` runs it on Python 3.10–3.12.

## Install and test

Run from the repository root with Python 3.10 or newer. These commands use a POSIX shell.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e . pytest
python -m pytest -q
```

## Run the netlist demo

Use the checked-in `examples/synthetic_current_mirror.sp` fixture. The `examples/current_mirror.sp` path in the README quick start raises `FileNotFoundError`.

```sh
python - <<'PY'
from pathlib import Path

from modgen_lite.pipeline import classify_and_select, write_json

result = classify_and_select(
    Path("examples/synthetic_current_mirror.sp"),
    catalog_path=Path("config/template_catalog.json"),
    profile_path=Path("config/generic_profile.json"),
)
write_json(result, Path("outputs/current_mirror.json"))
PY
```

The demo writes the classification report and one selected candidate to `outputs/current_mirror.json`. Run `modgen-lite --help` for the CLI that takes an existing classification report.

## Contributing

- Before opening a PR, follow [CONTRIBUTING.md](CONTRIBUTING.md) for synthetic fixtures, tests, and changes to recognition or promotion policy.
- For suspected vulnerabilities, follow [SECURITY.md](SECURITY.md).
- Submit changes through a pull request. Merging into the default branch requires maintainer authorization.
