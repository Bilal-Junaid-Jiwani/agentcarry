<p align="center">
  <img src="site/assets/logo.svg" width="96" alt="agentcarry logo — carry arch over a coral dot">
</p>

<h1 align="center">agentcarry</h1>

<p align="center"><strong>One bundle. Every agent.</strong><br>
Identity, memory, skills, rules, MCP config and permissions — carried across
Claude Code, Codex, Cursor, Gemini CLI, Copilot and OpenCode.</p>

<p align="center">
  <a href="https://pypi.org/project/agentcarry/"><img src="https://img.shields.io/pypi/v/agentcarry.svg" alt="PyPI"></a>
  <img src="https://img.shields.io/pypi/pyversions/agentcarry.svg" alt="Python versions">
  <img src="https://img.shields.io/github/license/Bilal-Junaid-Jiwani/agentcarry.svg" alt="MIT license">
  <a href="https://bilal-junaid-jiwani.github.io/agentcarry/"><img src="https://img.shields.io/badge/website-live-FF5C38" alt="Website"></a>
  <a href="https://bilal-junaid-jiwani.github.io/agentcarry/docs.html"><img src="https://img.shields.io/badge/docs-read-141414" alt="Docs"></a>
</p>

---

Every coding agent keeps its own memory, its own rules file, its own MCP
config and its own idea of what it is allowed to do. Switch tools and you
start from zero — re-explaining your project, your preferences, your red
lines. Vendors will never fix this for you: lock-in is the business model.

**agentcarry** is the neutral layer. You keep one plain-file bundle,
`.agentcarry/`, and compile it into every harness's native format:

```bash
pip install agentcarry
agentcarry init          # create .agentcarry/ (identity, memory, rules, permissions, skills, MCP)
agentcarry adopt         # pull in your existing CLAUDE.md / AGENTS.md / memory
agentcarry sync          # write it into Claude Code, Codex, Cursor, Gemini, Copilot, OpenCode
agentcarry doctor        # drift + secret scan + seal check
```

```text
$ agentcarry sync
Claude Code  CLAUDE.md (created)
Codex        AGENTS.md (created)
Cursor       .cursor/rules/agentcarry.mdc (created)
Gemini CLI   GEMINI.md (created)
Copilot      .github/copilot-instructions.md (created)
sync complete — same memory, rules and permissions in every agent
```

## Why

- **Permissions portability** — write *"never push directly to main"* once in
  `permissions.json`; it is compiled into every agent's instructions. No other
  tool carries the policy layer across harnesses.
- **The full bundle** — identity + memory + skills + rules + MCP config +
  permissions in one open format ([SPEC.md](SPEC.md)), not one layer at a time.
- **Sealed, not just copied** — every bundle carries a hash-chain manifest.
  `agentcarry verify` proves nothing changed since sealing; export/import
  refuses tampered or path-escaping archives.
- **No clobbering** — sync writes inside managed blocks
  (`<!-- agentcarry:begin --> … <!-- agentcarry:end -->`). Your hand-written
  content outside the markers is preserved, and re-sync replaces, never duplicates.
  Block content is inserted literally — backslashes in your memory (Windows
  paths, regex backreferences) survive re-sync untouched.
- **Secret-safe** — `doctor` scans the bundle for API keys, tokens and private
  keys before you carry it to another machine. Env-var references only.
- **Plain files, zero dependencies** — Markdown + JSON, Python ≥3.10 stdlib
  only. No account, no cloud, no lock-in — including lock-in to us.

## Commands

| Command | What it does |
|---|---|
| `agentcarry init [--name X]` | Create `.agentcarry/` bundle with sealed manifest |
| `agentcarry adopt` | Import existing CLAUDE.md / AGENTS.md / GEMINI.md / Copilot instructions / Claude auto-memory |
| `agentcarry sync [--harness all\|claude\|codex\|cursor\|gemini\|copilot\|opencode]` | Compile bundle into native files (instructions, MCP config, skills) |
| `agentcarry doctor` | Detect harnesses, report drift, scan for secrets, check seal |
| `agentcarry export [--out bundle.zip]` | Zip the bundle for another machine |
| `agentcarry import bundle.zip` | Import + verify seal in staging first — a tampered archive never clobbers your existing bundle (rejects zip-slip) |
| `agentcarry verify` | Verify the manifest hash chain |
| `agentcarry conformance` | Run the open-spec self-check |
| `agentcarry status` | Bundle summary |

MCP config is translated per harness: `.mcp.json` (Claude), `.cursor/mcp.json`,
`.vscode/mcp.json` (`servers` key + explicit `type`, Copilot), `.gemini/settings.json`
(`httpUrl`), `.codex/config.toml` (`[mcp_servers.*]`, with `env`/`headers`
carried — `${VAR}` references pass through via `env_vars`,
`bearer_token_env_var` and `env_http_headers`, never as values, since
Codex does not expand references inside static `http_headers`),
Cursor and Copilot get `${VAR}` rewritten to their `${env:VAR}` form,
and `opencode.json` (`mcp.servers`, local/remote `type`, command arrays,
`environment`, and `${VAR}` rewritten to OpenCode's `{env:VAR}` in the
command, args, cwd, URL, env and headers alike). A server marked
`"enabled": false` in the bundle stays disabled in Codex and OpenCode too
(both default a missing `enabled` to true, so dropping it would silently
re-enable the server there), and a stdio server's `cwd` is carried into
Codex's `[mcp_servers.*]` table. An existing
legacy flat `mcp.<name>` OpenCode layout is kept as-is, and a JSONC-only
OpenCode config is never shadowed. An existing MCP config that is not
plain JSON (comments or trailing commas, common in VS Code's
`.vscode/mcp.json`) is never overwritten — sync leaves it untouched and
reports it as skipped so you can merge by hand. Skills in
`.agentcarry/skills/` are copied to `.claude/skills/` and `.agents/skills/`.

## The bundle

```text
.agentcarry/
  identity.json     who this agent context belongs to
  memory.md         durable facts, plain Markdown
  rules.md          how agents should work here
  permissions.json  never / ask / allow policy
  mcp.json          MCP servers, canonical mcpServers shape
  skills/           SKILL.md folders, carried as-is
  manifest.json     hash-chain seal over every file
```

The format is an open spec — see [SPEC.md](SPEC.md). Any tool can read or
write it; `agentcarry conformance` is the self-check.

## Roadmap

- Bidirectional sync with conflict detection (today: bundle → harness, plus `adopt`)
- Encrypted export for cross-machine carry without a cloud account
- Session handoff: resume the same task in a different harness
- Importers for mem0 / claude-mem / EverOS stores
- Conformance badge for compatible tools

## License

MIT © Bilal Junaid Jiwani

If agentcarry saves you from re-explaining yourself to a new agent, a ⭐ helps
other developers find it.
