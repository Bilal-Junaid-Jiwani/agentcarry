"""agentcarry — one portable bundle for every AI coding agent.

Stdlib only. A bundle is a plain directory (default ``.agentcarry/``)
holding identity, memory, rules, permissions, skills and MCP config.
``sync`` compiles that bundle into each harness's native files inside
managed blocks, so hand-written content outside the markers is kept.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import stat
import sys
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

VERSION = "0.2.6"
SPEC_VERSION = "0.1"
BEGIN = "<!-- agentcarry:begin (managed — edit .agentcarry/ instead) -->"
END = "<!-- agentcarry:end -->"

HARNESSES = {
    "claude": {"label": "Claude Code", "instructions": "CLAUDE.md", "detect": [".claude", "CLAUDE.md"]},
    "codex": {"label": "Codex", "instructions": "AGENTS.md", "detect": [".codex", "AGENTS.md"]},
    "cursor": {"label": "Cursor", "instructions": ".cursor/rules/agentcarry.mdc", "detect": [".cursor"]},
    "gemini": {"label": "Gemini CLI", "instructions": "GEMINI.md", "detect": [".gemini", "GEMINI.md"]},
    "copilot": {"label": "Copilot", "instructions": ".github/copilot-instructions.md", "detect": [".github/copilot-instructions.md"]},
    "opencode": {"label": "OpenCode", "instructions": "AGENTS.md", "detect": [".opencode", "opencode.json"]},
}

SECRET_PATTERNS = [
    (re.compile(r"sk-[A-Za-z0-9_-]{20,}"), "API key (sk-…)"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "GitHub token"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS access key"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private key block"),
    (re.compile(r"(?i)(password|passwd|secret|token)\s*[:=]\s*['\"][^'\"]{8,}['\"]"), "hardcoded secret assignment"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "Slack token"),
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def bundle_dir(args) -> Path:
    return Path(args.bundle)


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- manifest
def bundle_files(root: Path) -> list[Path]:
    return sorted(
        p for p in root.rglob("*")
        if p.is_file() and p.name != "manifest.json"
    )


def build_manifest(root: Path) -> dict:
    identity = _read_json(root / "identity.json", {})
    files, chain = {}, ""
    for p in bundle_files(root):
        rel = p.relative_to(root).as_posix()
        digest = _sha(p.read_bytes())
        files[rel] = digest
        chain = _sha(f"{chain}:{rel}:{digest}".encode())
    seal = _sha(f"{chain}:{identity.get('id', '')}".encode())
    return {
        "spec": SPEC_VERSION,
        "tool": f"agentcarry {VERSION}",
        "created": _now(),
        "identity_id": identity.get("id", ""),
        "files": files,
        "chain": chain,
        "seal": seal,
    }


def write_manifest(root: Path) -> dict:
    manifest = build_manifest(root)
    _write_json(root / "manifest.json", manifest)
    return manifest


def verify_bundle(root: Path) -> tuple[bool, list[str]]:
    problems = []
    stored = _read_json(root / "manifest.json", None)
    if stored is None:
        return False, ["manifest.json missing or unreadable"]
    fresh = build_manifest(root)
    for rel, digest in stored.get("files", {}).items():
        if rel not in fresh["files"]:
            problems.append(f"missing file: {rel}")
        elif fresh["files"][rel] != digest:
            problems.append(f"changed since seal: {rel}")
    for rel in fresh["files"]:
        if rel not in stored.get("files", {}):
            problems.append(f"unsealed new file: {rel}")
    if stored.get("chain") != fresh["chain"]:
        problems.append("hash chain mismatch (bundle was edited after sealing)")
    if stored.get("seal") != fresh["seal"]:
        problems.append("seal mismatch")
    return not problems, problems


# ------------------------------------------------------------------- init
def cmd_init(args) -> int:
    root = bundle_dir(args)
    if (root / "identity.json").exists() and not args.force:
        print(f"bundle already exists at {root} (use --force to overwrite)")
        return 1
    root.mkdir(parents=True, exist_ok=True)
    (root / "skills").mkdir(exist_ok=True)
    identity = {
        "id": str(uuid.uuid4()),
        "name": args.name or "agent",
        "owner": args.owner or "",
        "created": _now(),
        "spec": SPEC_VERSION,
    }
    _write_json(root / "identity.json", identity)
    files = {
        "memory.md": "# Memory\n\nDurable facts every agent should know. One fact per line.\n\n- \n",
        "rules.md": "# Rules\n\nHow agents should work in this project.\n\n- Keep changes small and tested.\n",
    }
    for name, text in files.items():
        if not (root / name).exists() or args.force:
            (root / name).write_text(text, encoding="utf-8")
    if not (root / "permissions.json").exists() or args.force:
        _write_json(root / "permissions.json", {
            "never": ["push directly to main", "delete files without asking"],
            "ask": ["install new dependencies", "change CI configuration"],
            "allow": ["run the test suite", "read any file in this repo"],
        })
    if not (root / "mcp.json").exists() or args.force:
        _write_json(root / "mcp.json", {"mcpServers": {}})
    (root / "skills" / ".gitkeep").write_text("", encoding="utf-8")
    manifest = write_manifest(root)
    print(f"bundle created at {root}  identity {identity['id'][:8]}…  seal {manifest['seal'][:12]}…")
    print("next: edit memory.md / rules.md / permissions.json, then `agentcarry sync`")
    return 0


# ------------------------------------------------------------------ adopt
ADOPT_SOURCES = ["CLAUDE.md", "AGENTS.md", "GEMINI.md",
                 ".github/copilot-instructions.md", ".cursorrules"]


def cmd_adopt(args) -> int:
    root, target = bundle_dir(args), Path(args.target)
    if not (root / "identity.json").exists():
        print("no bundle yet — run `agentcarry init` first")
        return 1
    adopted = []
    memory = (root / "memory.md").read_text(encoding="utf-8")
    for rel in ADOPT_SOURCES:
        src = target / rel
        if not src.is_file():
            continue
        text = src.read_text(encoding="utf-8", errors="replace")
        text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), "", text, flags=re.S).strip()
        if text and text not in memory:
            memory += f"\n## Adopted from {rel} ({_now()[:10]})\n\n{text}\n"
            adopted.append(rel)
    # Claude Code auto-memory topic files
    for mem in sorted(target.glob(".claude/projects/*/memory/*.md")):
        text = mem.read_text(encoding="utf-8", errors="replace").strip()
        if text and text not in memory:
            memory += f"\n## Adopted from {mem.name}\n\n{text}\n"
            adopted.append(str(mem.relative_to(target)))
    (root / "memory.md").write_text(memory, encoding="utf-8")
    write_manifest(root)
    print("adopted: " + (", ".join(adopted) if adopted else "nothing new found"))
    return 0


# ------------------------------------------------------------------- sync
def render_block(root: Path) -> str:
    identity = _read_json(root / "identity.json", {})
    memory = (root / "memory.md").read_text(encoding="utf-8").strip() if (root / "memory.md").exists() else ""
    rules = (root / "rules.md").read_text(encoding="utf-8").strip() if (root / "rules.md").exists() else ""
    perms = _read_json(root / "permissions.json", {})
    lines = [BEGIN,
             f"# Carried context (agentcarry · {identity.get('name', 'agent')})",
             "",
             "This block is compiled from `.agentcarry/` and is identical in every",
             "agent (Claude Code, Codex, Cursor, Gemini, Copilot, OpenCode).",
             "Edit the bundle, then run `agentcarry sync`.", ""]
    if memory:
        lines += [memory, ""]
    if rules:
        lines += [rules, ""]
    if perms:
        lines.append("## Permissions (portable policy)")
        for key, label in (("never", "Never"), ("ask", "Ask first"), ("allow", "Allowed")):
            for item in perms.get(key, []):
                lines.append(f"- **{label}:** {item}")
        lines.append("")
    lines.append(END)
    return "\n".join(lines) + "\n"


def apply_managed_block(path: Path, block: str, frontmatter: str = "") -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        text = path.read_text(encoding="utf-8", errors="replace")
        pattern = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?",
                             flags=re.S)
        if pattern.search(text):
            # The block is user content (memory/rules): pass it via a
            # function so backslash sequences in it (Windows paths,
            # regex backreferences like \1 or \g<0>) are inserted
            # literally instead of being parsed as replacement escapes,
            # which crashed re-sync or silently rewrote the text.
            new = pattern.sub(lambda _m: block, text)
            action = "updated"
        else:
            new = text.rstrip() + "\n\n" + block
            action = "appended"
    else:
        new = frontmatter + block
        action = "created"
    path.write_text(new, encoding="utf-8")
    return action


def _merge_json(path: Path, key: str, servers: dict) -> bool:
    """Merge ``servers`` under ``key``; return False (file untouched)
    when an existing file cannot be merged safely.

    Several harnesses accept JSONC (comments, trailing commas) in
    these files — VS Code's ``.vscode/mcp.json`` especially. Such a
    file does not parse as plain JSON, and replacing it with a fresh
    object would delete every hand-written server in it, so it is
    left exactly as-is and the caller reports the skip. The same
    applies when the file parses but is not an object, or ``key``
    already holds a non-object value."""
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return False
        if not isinstance(data, dict):
            return False
        if key in data and not isinstance(data[key], dict):
            return False
    else:
        data = {}
    merged = dict(data.get(key, {}))
    merged.update(servers)
    data[key] = merged
    _write_json(path, data)
    return True


_ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _opencode_env_ref(value):
    """Canonical ``${VAR}`` references become OpenCode ``{env:VAR}``."""
    if isinstance(value, str):
        return _ENV_REF.sub(r"{env:\1}", value)
    if isinstance(value, list):
        return [_opencode_env_ref(v) for v in value]
    if isinstance(value, dict):
        return {k: _opencode_env_ref(v) for k, v in value.items()}
    return value


def _opencode_server(cfg: dict) -> dict | None:
    # OpenCode interpolates only {env:VAR}; a canonical ${VAR} left
    # anywhere in the entry — command, args, cwd or url, not just
    # env/headers — reaches the server as literal text, so a binary
    # path, an API-key argument or a templated host silently breaks
    # in OpenCode while working in every other harness.
    if cfg.get("url"):
        server = {"type": "remote", "url": _opencode_env_ref(cfg["url"])}
        headers = cfg.get("headers")
        if isinstance(headers, dict) and headers:
            server["headers"] = _opencode_env_ref(headers)
    elif cfg.get("command"):
        args = cfg.get("args") if isinstance(cfg.get("args"), list) else []
        server = {"type": "local",
                  "command": _opencode_env_ref([cfg["command"], *args])}
        env = cfg.get("env")
        if isinstance(env, dict) and env:
            server["environment"] = _opencode_env_ref(env)
        if cfg.get("cwd"):
            server["cwd"] = _opencode_env_ref(cfg["cwd"])
    else:
        return None
    # A server the bundle disables must stay disabled here too:
    # OpenCode defaults a missing ``enabled`` to true, so dropping
    # ``enabled: false`` silently re-enabled it in this harness
    # while every verbatim-copy harness kept it off. Only a real
    # boolean is carried — anything else would fail OpenCode's
    # config schema.
    if isinstance(cfg.get("enabled"), bool):
        server["enabled"] = cfg["enabled"]
    return server


def _sync_opencode_mcp(target: Path, servers: dict) -> str:
    path = target / "opencode.json"
    if not path.exists() and (target / "opencode.jsonc").exists():
        # Never shadow a hand-written JSONC config with a second file;
        # merging comments safely is out of scope, so say so.
        return "opencode.jsonc (skipped — merge MCP servers manually)"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = None
        if not isinstance(data, dict) or (
                "mcp" in data and not isinstance(data["mcp"], dict)):
            # Same rule as _merge_json: never replace a config we
            # cannot parse (comments/trailing commas) or whose mcp
            # value is not an object — that would delete the user's
            # own settings and servers.
            return "opencode.json (skipped — existing file is not plain JSON; merge MCP servers manually)"
    else:
        data = {}
        data.setdefault("$schema", "https://opencode.ai/config.json")
    mcp = data.get("mcp") if isinstance(data.get("mcp"), dict) else {}
    translated = {}
    for name, cfg in servers.items():
        if isinstance(cfg, dict):
            server = _opencode_server(cfg)
            if server is not None:
                translated[name] = server
    if isinstance(mcp.get("servers"), dict) or not mcp:
        # Current OpenCode shape: servers nested under mcp.servers.
        merged = dict(mcp.get("servers", {}))
        merged.update(translated)
        mcp["servers"] = merged
    else:
        # Legacy flat shape (mcp.<name>): keep the file's own layout
        # instead of migrating it under the user's feet.
        mcp.update(translated)
    data["mcp"] = mcp
    _write_json(path, data)
    return "opencode.json"


def _env_prefixed(value):
    """Canonical ``${VAR}`` references become ``${env:VAR}`` (Cursor,
    VS Code). Already-prefixed and ``${VAR:-default}`` forms are left
    untouched — neither harness documents defaults."""
    if isinstance(value, str):
        return _ENV_REF.sub(r"${env:\1}", value)
    if isinstance(value, list):
        return [_env_prefixed(v) for v in value]
    if isinstance(value, dict):
        return {k: _env_prefixed(v) for k, v in value.items()}
    return value


def _copilot_server(cfg: dict) -> dict:
    server = _env_prefixed(dict(cfg))
    if cfg.get("url"):
        if server.get("type") not in ("http", "sse"):
            server["type"] = "http"
    elif cfg.get("command"):
        server.setdefault("type", "stdio")
    return server

def _toml_key(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else json.dumps(name)


def sync_mcp(root: Path, target: Path, harnesses: list[str]) -> list[str]:
    mcp = _read_json(root / "mcp.json", {})
    servers = mcp.get("mcpServers", {}) if isinstance(mcp, dict) else {}
    if not isinstance(servers, dict) or not servers:
        return []
    servers = {k: v for k, v in servers.items() if isinstance(v, dict)}
    if not servers:
        return []
    done = []

    def merged(rel: str, path: Path, key: str, translated: dict) -> None:
        if _merge_json(path, key, translated):
            done.append(rel)
        else:
            done.append(f"{rel} (skipped — existing file is not plain JSON; "
                        "merge MCP servers manually)")

    if "claude" in harnesses:
        merged(".mcp.json", target / ".mcp.json", "mcpServers", servers)
    if "cursor" in harnesses:
        # Cursor interpolates ${env:VAR}, not the canonical ${VAR};
        # a verbatim copy would send the literal text as the value.
        merged(".cursor/mcp.json", target / ".cursor" / "mcp.json", "mcpServers",
               {k: _env_prefixed(v) for k, v in servers.items()})
    if "copilot" in harnesses:
        # VS Code's .vscode/mcp.json also uses ${env:VAR}, and every
        # entry needs an explicit transport type.
        merged(".vscode/mcp.json", target / ".vscode" / "mcp.json", "servers",
               {k: _copilot_server(v) for k, v in servers.items()})
    if "gemini" in harnesses:
        gem = {}
        for name, cfg in servers.items():
            cfg = dict(cfg)
            if "url" in cfg and "httpUrl" not in cfg:
                cfg["httpUrl"] = cfg.pop("url")
            gem[name] = cfg
        merged(".gemini/settings.json", target / ".gemini" / "settings.json",
               "mcpServers", gem)
    if "opencode" in harnesses:
        done.append(_sync_opencode_mcp(target, servers))
    if "codex" in harnesses:
        lines = ["# agentcarry:begin (managed MCP servers)"]
        for name, cfg in sorted(servers.items()):
            key = _toml_key(name)
            lines.append(f"[mcp_servers.{key}]")
            if cfg.get("command"):
                lines.append(f'command = {json.dumps(cfg["command"])}')
            if isinstance(cfg.get("args"), list) and cfg["args"]:
                lines.append(f'args = {json.dumps(cfg["args"])}')
            if cfg.get("url"):
                lines.append(f'url = {json.dumps(cfg["url"])}')
            if cfg.get("command") and isinstance(cfg.get("cwd"), str) and cfg["cwd"]:
                # Codex starts a stdio server in its ``cwd``; dropping
                # it launched the server from the wrong directory
                # (relative paths in args/env then resolved wrongly).
                lines.append(f'cwd = {json.dumps(cfg["cwd"])}')
            if isinstance(cfg.get("enabled"), bool):
                # Same rule as OpenCode: a missing ``enabled``
                # defaults to true in Codex, so ``enabled: false``
                # in the bundle must be written, not dropped.
                lines.append(f"enabled = {str(cfg['enabled']).lower()}")
            headers = cfg.get("headers")
            if isinstance(headers, dict) and headers:
                # Codex does not expand ${VAR} inside http_headers —
                # those are static values, so a canonical
                # "Authorization: Bearer ${TOKEN}" copied verbatim
                # would send the literal text as the credential.
                # Codex's native forms name the variable instead:
                # bearer_token_env_var for a Bearer authorization,
                # env_http_headers for a header whose whole value is
                # one reference. Anything else stays a static header.
                static, env_headers, bearer = {}, {}, None
                for name_h, value_h in sorted(headers.items()):
                    value = str(value_h).strip()
                    match = re.fullmatch(
                        r"(?i)bearer\s+\$\{([A-Za-z_][A-Za-z0-9_]*)\}", value)
                    if name_h.lower() == "authorization" and match and bearer is None:
                        bearer = match.group(1)
                        continue
                    match = _ENV_REF.fullmatch(value)
                    if match:
                        env_headers[name_h] = match.group(1)
                    else:
                        static[name_h] = str(value_h)
                if bearer:
                    lines.append(f"bearer_token_env_var = {json.dumps(bearer)}")
                if static:
                    lines.append("http_headers = { " + ", ".join(
                        f"{json.dumps(k)} = {json.dumps(v)}"
                        for k, v in sorted(static.items())) + " }")
                if env_headers:
                    lines.append("env_http_headers = { " + ", ".join(
                        f"{json.dumps(k)} = {json.dumps(v)}"
                        for k, v in sorted(env_headers.items())) + " }")
            env = cfg.get("env")
            if isinstance(env, dict) and env:
                # ``${VAR}`` references pass through via env_vars so no
                # secret value is ever written; literals go in the
                # env table.
                passthrough, literal = [], {}
                for var, value in env.items():
                    match = _ENV_REF.fullmatch(value) if isinstance(value, str) else None
                    if match:
                        passthrough.append(match.group(1))
                    else:
                        literal[var] = str(value)
                if passthrough:
                    lines.append(f"env_vars = {json.dumps(passthrough)}")
                if literal:
                    lines.append(f"[mcp_servers.{key}.env]")
                    for var in sorted(literal):
                        lines.append(f"{_toml_key(var)} = {json.dumps(literal[var])}")
            lines.append("")
        lines.append("# agentcarry:end")
        path = target / ".codex" / "config.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        text = re.sub(r"# agentcarry:begin.*?# agentcarry:end\n?", "", text, flags=re.S)
        path.write_text(text.rstrip() + "\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
        done.append(".codex/config.toml")
    return done


def sync_skills(root: Path, target: Path, harnesses: list[str]) -> list[str]:
    skills = [p for p in (root / "skills").iterdir() if p.is_dir()] if (root / "skills").exists() else []
    if not skills:
        return []
    dests = []
    if "claude" in harnesses:
        dests.append(target / ".claude" / "skills")
    if set(harnesses) & {"codex", "cursor", "gemini", "copilot", "opencode"}:
        dests.append(target / ".agents" / "skills")
    done = []
    for dest in dests:
        for skill in skills:
            out = dest / skill.name
            if out.exists():
                shutil.rmtree(out)
            shutil.copytree(skill, out)
            done.append(str(out.relative_to(target)))
    return done


def cmd_sync(args) -> int:
    root, target = bundle_dir(args), Path(args.target)
    if not (root / "identity.json").exists():
        print("no bundle yet — run `agentcarry init` first")
        return 1
    harnesses = list(HARNESSES) if args.harness == "all" else [args.harness]
    block = render_block(root)
    seen_paths = set()
    for name in harnesses:
        rel = HARNESSES[name]["instructions"]
        if rel in seen_paths:
            continue
        seen_paths.add(rel)
        fm = ""
        if name == "cursor":
            fm = "---\ndescription: Carried agent context (agentcarry)\nalwaysApply: true\n---\n\n"
        action = apply_managed_block(target / rel, block, fm)
        print(f"{HARNESSES[name]['label']:<12} {rel} ({action})")
    for rel in sync_mcp(root, target, harnesses):
        print(f"{'MCP':<12} {rel}" + ("" if rel.endswith(")") else " (merged)"))
    for rel in sync_skills(root, target, harnesses):
        print(f"{'Skills':<12} {rel} (copied)")
    write_manifest(root)
    print("sync complete — same memory, rules and permissions in every agent")
    return 0


# ----------------------------------------------------------------- doctor
def scan_secrets(root: Path) -> list[str]:
    hits = []
    for p in bundle_files(root):
        try:
            text = p.read_text(encoding="utf-8")
        except Exception:
            continue
        for pattern, label in SECRET_PATTERNS:
            if pattern.search(text):
                hits.append(f"{p.relative_to(root).as_posix()}: possible {label} — use an env-var reference instead")
    return hits


def cmd_doctor(args) -> int:
    root, target = bundle_dir(args), Path(args.target)
    ok = True
    print("harnesses detected in", target)
    for name, spec in HARNESSES.items():
        found = any((target / d).exists() for d in spec["detect"])
        print(f"  {'✓' if found else '·'} {spec['label']}")
    if not (root / "identity.json").exists():
        print("bundle: MISSING — run `agentcarry init`")
        return 1
    good, problems = verify_bundle(root)
    print(f"bundle seal: {'OK' if good else 'BROKEN'}")
    for p in problems:
        print(f"  ! {p}"); ok = False
    block = render_block(root)
    for name, spec in HARNESSES.items():
        path = target / spec["instructions"]
        if path.exists() and BEGIN in path.read_text(encoding="utf-8", errors="replace"):
            current = re.search(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?",
                                path.read_text(encoding="utf-8", errors="replace"), flags=re.S)
            drift = not current or current.group(0) != block
            print(f"  {spec['label']}: {'DRIFT — run sync' if drift else 'in sync'}")
            ok = ok and not drift
    secrets = scan_secrets(root)
    for s in secrets:
        print(f"  ! secret scan: {s}"); ok = False
    if not secrets:
        print("secret scan: clean")
    print("doctor:", "healthy" if ok else "issues found")
    return 0 if ok else 1


# ------------------------------------------------------------ export/import
def cmd_export(args) -> int:
    root = bundle_dir(args)
    if not (root / "identity.json").exists():
        print("no bundle yet — run `agentcarry init` first")
        return 1
    write_manifest(root)
    out = Path(args.out)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(root.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(root).as_posix())
    print(f"exported {out} ({out.stat().st_size} bytes) — carry it to any machine")
    return 0


def cmd_import(args) -> int:
    root = bundle_dir(args)
    src = Path(args.archive)
    if not src.is_file():
        print(f"archive not found: {src}")
        return 1
    if root.resolve() in (Path.cwd().resolve(), Path(root.anchor)):
        print(f"refusing to import over {root} — pass a bundle directory")
        return 1
    # Extract into a staging directory and verify the seal there first.
    # The existing bundle is only replaced once the archive is known
    # good, so a tampered or corrupt archive can never clobber it.
    parent = root.resolve().parent
    parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".agentcarry-import-", dir=parent))
    try:
        try:
            with zipfile.ZipFile(src) as zf:
                seen = set()
                for info in zf.infolist():
                    name = info.filename
                    # Reject absolute paths, ``..`` escapes (including
                    # sibling-prefix tricks such as
                    # ``../.agentcarry-evil/x``), duplicates and
                    # symlink/hardlink entries before writing anything.
                    parts = Path(name).parts
                    dest = (staging / name).resolve()
                    if (not name or Path(name).is_absolute() or ".." in parts
                            or not dest.is_relative_to(staging.resolve())):
                        print(f"refusing unsafe path in archive: {name}")
                        return 1
                    if name in seen:
                        print(f"refusing duplicate entry in archive: {name}")
                        return 1
                    seen.add(name)
                    mode = info.external_attr >> 16
                    if stat.S_ISLNK(mode):
                        print(f"refusing symlink entry in archive: {name}")
                        return 1
                    if info.is_dir():
                        dest.mkdir(parents=True, exist_ok=True)
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info) as reader, open(dest, "wb") as writer:
                        shutil.copyfileobj(reader, writer)
        except zipfile.BadZipFile:
            print(f"not a valid zip archive: {src}")
            return 1
        good, problems = verify_bundle(staging)
        if not good:
            print("import refused — seal check FAILED (existing bundle untouched):")
            for p in problems:
                print(f"  ! {p}")
            return 1
        # Swap staging into place; keep the old bundle until the new
        # one is in, then drop it. Stale files from a previous bundle
        # therefore never leak into the imported one.
        backup = None
        if root.exists():
            backup = Path(tempfile.mkdtemp(prefix=".agentcarry-backup-", dir=parent))
            backup.rmdir()
            root.rename(backup)
        try:
            staging.rename(root)
        except OSError:
            if backup is not None and backup.exists() and not root.exists():
                backup.rename(root)
            raise
        staging = None  # moved into place; nothing to clean up
        if backup is not None:
            if backup.is_dir() and not backup.is_symlink():
                shutil.rmtree(backup, ignore_errors=True)
            else:
                backup.unlink(missing_ok=True)
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
    print(f"imported into {root} — seal verified, run `agentcarry sync`")
    return 0


def cmd_verify(args) -> int:
    root = bundle_dir(args)
    good, problems = verify_bundle(root)
    if good:
        manifest = _read_json(root / "manifest.json", {})
        print(f"seal OK · {len(manifest.get('files', {}))} files · chain {manifest.get('chain', '')[:12]}…")
        return 0
    print("seal BROKEN:")
    for p in problems:
        print(f"  ! {p}")
    return 1


def cmd_conformance(args) -> int:
    root = bundle_dir(args)
    checks = []
    def check(label, cond):
        checks.append((label, bool(cond)))
    identity = _read_json(root / "identity.json", {})
    check("identity.json with id+name", identity.get("id") and identity.get("name"))
    check("spec version declared", identity.get("spec") == SPEC_VERSION)
    check("memory.md present", (root / "memory.md").is_file())
    check("rules.md present", (root / "rules.md").is_file())
    perms = _read_json(root / "permissions.json", None)
    check("permissions.json never/ask/allow lists",
          isinstance(perms, dict) and all(isinstance(perms.get(k), list) for k in ("never", "ask", "allow")))
    mcp = _read_json(root / "mcp.json", None)
    check("mcp.json with mcpServers object", isinstance(mcp, dict) and isinstance(mcp.get("mcpServers"), dict))
    check("skills/ directory", (root / "skills").is_dir())
    good, _ = verify_bundle(root)
    check("manifest seal verifies", good)
    check("no secrets in bundle", not scan_secrets(root))
    for label, passed in checks:
        print(f"  {'✓' if passed else '✗'} {label}")
    score = sum(1 for _, p in checks if p)
    print(f"conformance: {score}/{len(checks)}" + (" — agentcarry-compatible ✓" if score == len(checks) else ""))
    return 0 if score == len(checks) else 1


def cmd_status(args) -> int:
    root = bundle_dir(args)
    if not (root / "identity.json").exists():
        print("no bundle yet — run `agentcarry init` first")
        return 1
    identity = _read_json(root / "identity.json", {})
    skills = [p.name for p in (root / "skills").iterdir() if p.is_dir()] if (root / "skills").exists() else []
    servers = list(_read_json(root / "mcp.json", {}).get("mcpServers", {}))
    good, _ = verify_bundle(root)
    print(f"agentcarry bundle at {root}")
    print(f"  identity : {identity.get('name')} ({identity.get('id', '')[:8]}…)")
    print(f"  skills   : {', '.join(skills) or 'none'}")
    print(f"  mcp      : {', '.join(servers) or 'none'}")
    print(f"  seal     : {'OK' if good else 'BROKEN — run sync to reseal'}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="agentcarry",
        description="One portable bundle — identity, memory, skills, rules, MCP, permissions — for every AI coding agent.")
    parser.add_argument("--version", action="version", version=f"agentcarry {VERSION}")
    parser.add_argument("--bundle", default=".agentcarry", help="bundle directory (default .agentcarry)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="create a bundle")
    p.add_argument("--name", default="agent"); p.add_argument("--owner", default="")
    p.add_argument("--force", action="store_true"); p.set_defaults(fn=cmd_init)

    p = sub.add_parser("adopt", help="import existing CLAUDE.md/AGENTS.md/memory into the bundle")
    p.add_argument("--target", default="."); p.set_defaults(fn=cmd_adopt)

    p = sub.add_parser("sync", help="compile the bundle into every harness's native files")
    p.add_argument("--target", default=".")
    p.add_argument("--harness", default="all", choices=["all", *HARNESSES])
    p.set_defaults(fn=cmd_sync)
    sub.add_parser("apply", help="alias for sync").set_defaults(fn=cmd_sync, target=".", harness="all")

    p = sub.add_parser("doctor", help="detect harnesses, drift and secrets")
    p.add_argument("--target", default="."); p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("export", help="zip the bundle for another machine")
    p.add_argument("--out", default="agentcarry-bundle.zip"); p.set_defaults(fn=cmd_export)

    p = sub.add_parser("import", help="import a bundle zip and verify its seal")
    p.add_argument("archive"); p.set_defaults(fn=cmd_import)

    sub.add_parser("verify", help="verify the manifest hash-chain seal").set_defaults(fn=cmd_verify)
    sub.add_parser("conformance", help="run the agentcarry spec self-check").set_defaults(fn=cmd_conformance)
    sub.add_parser("status", help="show bundle summary").set_defaults(fn=cmd_status)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
