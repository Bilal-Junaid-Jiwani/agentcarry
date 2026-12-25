# Changelog

## [0.1.1] - 2026-12-25
- Fixed: `import` now extracts to a staging directory and verifies the
  seal there before replacing the existing bundle. Previously a tampered
  archive was extracted over the live bundle first and only then failed
  the seal check, leaving the good bundle clobbered; stale files from a
  previous bundle could also leak into an imported one.
- Fixed: import path validation rejects sibling-prefix escapes
  (`../.agentcarry-evil/…`), absolute paths, duplicate entries and
  symlink entries; a non-zip archive now fails with a clean error
  instead of a traceback.
- Tests: 12 → 16 (sibling-prefix escape, tampered-import no-clobber,
  invalid zip, stale-file replacement).

## 0.1.0 — 2026-12-25
- First release. Portable `.agentcarry/` bundle: identity, memory, rules,
  permissions, skills, MCP config, hash-chain sealed manifest.
- `init`, `adopt`, `sync` (Claude Code, Codex, Cursor, Gemini, Copilot,
  OpenCode), `doctor` (drift + secret scan), `export`/`import` (seal-verified,
  zip-slip safe), `verify`, `conformance`, `status`.
- Open bundle spec (SPEC.md), website + docs.
