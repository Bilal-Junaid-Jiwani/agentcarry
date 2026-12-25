# Contributing

Thanks for helping make agent context portable.

## Ground rules
- Stdlib-only core. No new runtime dependencies without discussion.
- Every harness format change needs a fixture test in `tests/`.
- Never execute candidate destructive commands in tests; fixtures are inert.
- Spec changes go in SPEC.md with a version note.

## Develop
```bash
PYTHONPATH=src python3 -m unittest discover -s tests
PYTHONPATH=src python3 -m agentcarry --help
```
