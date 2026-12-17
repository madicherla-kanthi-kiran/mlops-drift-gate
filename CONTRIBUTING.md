# Contributing

- Python 3.10+, no runtime dependencies. Keep it that way; test-only
  tooling is pytest.
- Run `make test` before sending a change. New statistics need a
  known-case test (identical samples, shifted samples, edge cases),
  not just a smoke test.
- Threshold or gate-rule changes should say why in the commit message
  and update docs/FAILURE_MODES.md if behaviour changes.
