# Contributing

Issues and pull requests are welcome for the offline classifier, schema, test
fixtures, documentation, and deterministic policy behavior.

Please keep contributions portable and synthetic. Do not submit foundry PDK
files, customer netlists, proprietary layout databases, credentials, or
screenshots containing internal identifiers.

Before opening a pull request:

```powershell
py -3 -m pytest -q
```

Changes that alter topology recognition or promotion policy should include a
small regression fixture and explain whether the change affects recognition,
selection, or only reporting.
