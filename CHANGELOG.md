# Changelog

## [0.2.6] - 2027-01-02
- Fixed: an MCP server marked `"enabled": false` in the bundle no
  longer comes back to life in Codex and OpenCode. Their translators
  rebuilt each entry from a fixed field list and dropped `enabled`,
  and both harnesses default a missing `enabled` to true — so a
  server deliberately switched off ran anyway in those two harnesses
  while staying off everywhere else. A real boolean `enabled` is now
  carried into Codex's `[mcp_servers.*]` table and both OpenCode
  shapes (local and remote); non-boolean values are dropped rather
  than written into configs whose schemas reject them.
- Fixed: Codex MCP sync now carries a stdio server's `cwd`. It was
  dropped, so the server started in Codex's working directory
  instead of its own and relative paths in its args/env resolved
  against the wrong place.
- Tests: 27 → 28 (disabled local/remote servers stay disabled in
  Codex + OpenCode, Codex `cwd`, non-boolean `enabled` dropped).

## [0.2.5] - 2027-01-01
- Fixed: OpenCode MCP sync now rewrites canonical `${VAR}` references
  to OpenCode's `{env:VAR}` in the `command`, `args`, `cwd` and remote
  `url` too, not only in `env`/`headers`. OpenCode interpolates only
  the `{env:VAR}` form, so a templated binary path, an API-key
  argument or a `${MCP_HOST}` URL reached OpenCode as literal text and
  the server failed to launch or authenticate there while working in
  every other harness.
- Tests: 26 → 27 (OpenCode env references in command/args/cwd/url).

## [0.2.4] - 2026-12-30
- Fixed: Codex MCP sync no longer writes canonical header env
  references as literal `http_headers` values. Codex treats
  `http_headers` as static and never expands `${VAR}`, so a remote
  server's `Authorization: Bearer ${TOKEN}` reached Codex as the
  literal text and auth failed there while working everywhere else.
  A Bearer authorization reference now becomes
  `bearer_token_env_var = "TOKEN"`, a header whose whole value is one
  `${VAR}` reference becomes `env_http_headers`, and genuinely static
  headers stay in `http_headers`. No secret values are written.
- Tests: 25 → 26 (Codex bearer/env/static header translation,
  case-insensitive header name and Bearer scheme).

## [0.2.3] - 2026-12-29
- Fixed: re-sync no longer crashes (or silently rewrites text) when
  `memory.md` / `rules.md` contain backslash sequences — Windows
  paths (`C:\Users\…`), regex backreferences (`\1`, `\g<0>`). The
  managed block was passed to `re.sub` as the replacement string, so
  user content was parsed as replacement escapes: `bad escape \U`
  and `invalid group reference` errors on every sync after the
  first. The block is now inserted literally.
- Fixed: a stray `agentcarry:end` marker appearing before the begin
  marker no longer makes sync report "updated" while writing
  nothing; a real managed block is appended instead.
- Tests: 23 → 25 (backslash content survives re-sync + doctor,
  stray end-marker append).

## [0.2.2] - 2026-12-28
- Fixed: MCP sync no longer clobbers an existing config it cannot
  parse. VS Code's `.vscode/mcp.json` (and Cursor/Gemini/OpenCode
  configs) commonly contain comments or trailing commas (JSONC);
  previously such a file failed the JSON parse, was treated as empty,
  and got overwritten — deleting every hand-written server in it.
  Now an unparseable file, a non-object document, or a non-object
  servers value is left byte-identical and sync reports it as
  `skipped — existing file is not plain JSON; merge MCP servers
  manually`. Parseable configs in the same run still merge normally.
- Tests: 21 → 23 (JSONC `.vscode`/`.cursor` configs preserved,
  non-object `servers` + commented `opencode.json` preserved).

## [0.2.1] - 2026-12-27
- Fixed: Cursor and Copilot MCP sync now rewrite canonical `${VAR}`
  references to `${env:VAR}` — the only form Cursor and VS Code
  interpolate. Previously the canonical form was copied verbatim, so
  env values and auth headers reached those harnesses as the literal
  text `${VAR}` instead of the secret. Rewriting covers `command`,
  `args`, `env`, `url` and `headers`; existing servers in the target
  file are preserved.
- Fixed: Copilot (`.vscode/mcp.json`) entries now carry an explicit
  transport `type` (`stdio` for commands, `http` for URLs; an explicit
  `sse`/`http` in the bundle is kept), which VS Code requires.
- Tests: 19 → 21 (Cursor env-prefixing + preservation, Copilot
  type + env-prefixing).

## [0.2.0] - 2026-12-26
- Added: OpenCode MCP sync. `sync` now writes `opencode.json`
  (`mcp.servers`, local/remote `type`, command arrays, `environment`,
  `headers`), rewriting canonical `${VAR}` references to OpenCode's
  `{env:VAR}`. Existing keys and servers are preserved, a legacy flat
  `mcp.<name>` layout is kept as-is, and a JSONC-only config is never
  shadowed by a new `opencode.json`. OpenCode was previously the only
  harness whose MCP config was not carried at all.
- Fixed: Codex MCP sync no longer drops `env` and `headers` —
  `${VAR}` references pass through via `env_vars` (no secret values
  written), literals go in `[mcp_servers.<name>.env]`, headers become
  `http_headers`, and server names that are not bare TOML keys are
  quoted instead of producing invalid nested tables.
- Tests: 16 → 19 (OpenCode translation + preservation, legacy flat
  shape + JSONC skip, Codex env/headers/quoted name).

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
