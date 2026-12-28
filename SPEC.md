# agentcarry bundle spec — v0.1

An agentcarry bundle is a directory (conventionally `.agentcarry/`) of plain
files. Any tool may read or write it. This document is the contract;
`agentcarry conformance` checks it.

## Files

| File | Required | Format |
|---|---|---|
| `identity.json` | yes | JSON: `id` (UUID), `name`, `owner`, `created` (ISO-8601 UTC), `spec` (`"0.1"`) |
| `memory.md` | yes | Markdown. Durable facts, one per line or section. |
| `rules.md` | yes | Markdown. Working rules for agents. |
| `permissions.json` | yes | JSON: `never`, `ask`, `allow` — each a list of strings. |
| `mcp.json` | yes | JSON: `{"mcpServers": {name: {command, args, env} \| {url, headers}}}` |
| `skills/` | yes | Directory of `SKILL.md` skill folders (Agent Skills format). |
| `manifest.json` | yes | Seal, see below. |

Secrets MUST NOT be stored in a bundle. Reference environment variables
(`${VAR}`) in MCP config instead. Tools SHOULD scan for secrets on
export/doctor and warn.

## Manifest seal

`manifest.json` contains `spec`, `tool`, `created`, `identity_id`, `files`
(map of relative POSIX path → SHA-256 of file bytes, excluding
`manifest.json` itself), `chain` and `seal`:

- `chain` folds files in sorted path order:
  `chain = sha256(chain + ":" + path + ":" + file_sha256)`, starting from `""`.
- `seal = sha256(chain + ":" + identity_id)`.

Verification recomputes both and reports missing, changed and unsealed files.
The seal is tamper-evidence, not a cryptographic identity signature.

## Compilation targets (sync)

A conforming tool compiles memory + rules + permissions into a managed block
delimited by `<!-- agentcarry:begin … -->` and `<!-- agentcarry:end -->`,
preserving content outside the block:

| Harness | Instructions | MCP config | Skills |
|---|---|---|---|
| Claude Code | `CLAUDE.md` | `.mcp.json` (`mcpServers`) | `.claude/skills/` |
| Codex | `AGENTS.md` | `.codex/config.toml` (`[mcp_servers.*]`) | `.agents/skills/` |
| Cursor | `.cursor/rules/agentcarry.mdc` (`alwaysApply: true`) | `.cursor/mcp.json` | `.agents/skills/` |
| Gemini CLI | `GEMINI.md` | `.gemini/settings.json` (`httpUrl` for remote) | `.agents/skills/` |
| Copilot | `.github/copilot-instructions.md` | `.vscode/mcp.json` (`servers`) | `.agents/skills/` |
| OpenCode | `AGENTS.md` | `opencode.json` (`mcp.servers`; legacy flat `mcp.<name>` preserved) | `.agents/skills/` |

Permissions render as three labelled lists: **Never**, **Ask first**,
**Allowed**. MCP merges must not delete servers the tool did not write.
An existing MCP config that does not parse as plain JSON (e.g. JSONC
comments) MUST be left untouched and reported as skipped, never
replaced.

## Transport

Export is a zip of the bundle directory (paths relative to the bundle root).
Import MUST reject entries escaping the bundle root (zip-slip, including
sibling-prefix paths), duplicate entries and symlink entries. It MUST
verify the seal in a staging directory before replacing any existing
bundle, so a tampered archive never clobbers a good one.

## Versioning

`spec` is `major.minor`. Additive changes bump minor; breaking layout changes
bump major. Tools should refuse bundles with a newer major than they know.
