import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from agentcarry.cli import main, verify_bundle, scan_secrets  # noqa: E402


class CarryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bundle = self.root / ".agentcarry"
        self.assertEqual(main(["--bundle", str(self.bundle), "init", "--name", "bilal-agent"]), 0)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        return main(["--bundle", str(self.bundle), *args])

    def test_init_layout(self):
        for name in ("identity.json", "memory.md", "rules.md", "permissions.json", "mcp.json", "manifest.json"):
            self.assertTrue((self.bundle / name).is_file(), name)
        self.assertTrue((self.bundle / "skills").is_dir())

    def test_init_refuses_overwrite(self):
        self.assertEqual(self.run_cli("init"), 1)

    def test_seal_verifies_then_breaks_on_edit(self):
        self.assertEqual(self.run_cli("verify"), 0)
        (self.bundle / "memory.md").write_text("# Memory\n\n- new fact\n")
        good, problems = verify_bundle(self.bundle)
        self.assertFalse(good)
        self.assertTrue(any("memory.md" in p for p in problems))

    def test_sync_writes_all_harnesses(self):
        self.assertEqual(self.run_cli("sync", "--target", str(self.root)), 0)
        for rel in ("CLAUDE.md", "AGENTS.md", "GEMINI.md",
                    ".cursor/rules/agentcarry.mdc", ".github/copilot-instructions.md"):
            text = (self.root / rel).read_text()
            self.assertIn("agentcarry:begin", text, rel)
            self.assertIn("Never:** push directly to main", text, rel)
        self.assertIn("alwaysApply: true", (self.root / ".cursor/rules/agentcarry.mdc").read_text())

    def test_sync_preserves_handwritten_content(self):
        (self.root / "CLAUDE.md").write_text("# Mine\n\nHand written.\n")
        self.run_cli("sync", "--target", str(self.root), "--harness", "claude")
        text = (self.root / "CLAUDE.md").read_text()
        self.assertIn("Hand written.", text)
        # second sync replaces block, does not duplicate
        self.run_cli("sync", "--target", str(self.root), "--harness", "claude")
        self.assertEqual((self.root / "CLAUDE.md").read_text().count("agentcarry:begin"), 1)

    def test_resync_preserves_backslash_content(self):
        # Memory/rules are user content: Windows paths and regex
        # backreferences must survive re-sync literally. Passing the
        # block as a re.sub replacement string parsed them as escapes
        # and crashed (bad escape \\U / invalid group reference).
        tricky = r"- repo at C:\Users\bilal\proj, regex \1 and \g<0>"
        (self.bundle / "memory.md").write_text("# Memory\n\n" + tricky + "\n")
        self.assertEqual(self.run_cli("sync", "--target", str(self.root),
                                      "--harness", "claude"), 0)
        # Second sync takes the managed-block update path.
        self.assertEqual(self.run_cli("sync", "--target", str(self.root),
                                      "--harness", "claude"), 0)
        text = (self.root / "CLAUDE.md").read_text()
        self.assertIn(tricky, text)
        self.assertEqual(text.count("agentcarry:begin"), 1)
        self.assertEqual(self.run_cli("doctor", "--target", str(self.root)), 0)

    def test_sync_appends_when_end_marker_precedes_begin(self):
        # A stray end marker before the begin marker is not a managed
        # block; sync must append a real block, not report "updated"
        # while writing nothing.
        (self.root / "CLAUDE.md").write_text(
            "# Mine\n\n<!-- agentcarry:end -->\n\n"
            "<!-- agentcarry:begin (managed — edit .agentcarry/ instead) -->\n")
        self.assertEqual(self.run_cli("sync", "--target", str(self.root),
                                      "--harness", "claude"), 0)
        text = (self.root / "CLAUDE.md").read_text()
        self.assertIn("Never:** push directly to main", text)

    def test_mcp_translation(self):
        (self.bundle / "mcp.json").write_text(json.dumps({"mcpServers": {
            "docs": {"command": "npx", "args": ["-y", "docs-mcp"]},
            "remote": {"url": "https://example.com/mcp"},
        }}))
        self.run_cli("sync", "--target", str(self.root))
        self.assertIn("docs", json.loads((self.root / ".mcp.json").read_text())["mcpServers"])
        self.assertIn("docs", json.loads((self.root / ".cursor/mcp.json").read_text())["mcpServers"])
        self.assertIn("docs", json.loads((self.root / ".vscode/mcp.json").read_text())["servers"])
        gem = json.loads((self.root / ".gemini/settings.json").read_text())["mcpServers"]
        self.assertEqual(gem["remote"]["httpUrl"], "https://example.com/mcp")
        toml = (self.root / ".codex/config.toml").read_text()
        self.assertIn("[mcp_servers.docs]", toml)
        self.assertIn('command = "npx"', toml)

    def test_opencode_mcp_translation(self):
        (self.bundle / "mcp.json").write_text(json.dumps({"mcpServers": {
            "docs": {"command": "npx", "args": ["-y", "docs-mcp"],
                     "env": {"API_KEY": "${DOCS_API_KEY}", "MODE": "fast"}},
            "remote": {"url": "https://example.com/mcp",
                       "headers": {"Authorization": "Bearer ${REMOTE_TOKEN}"}},
        }}))
        # Existing config: unrelated keys and servers must survive.
        (self.root / "opencode.json").write_text(json.dumps({
            "theme": "dark",
            "mcp": {"servers": {"mine": {"type": "local", "command": ["mine"]}}},
        }))
        self.run_cli("sync", "--target", str(self.root), "--harness", "opencode")
        data = json.loads((self.root / "opencode.json").read_text())
        self.assertEqual(data["theme"], "dark")
        servers = data["mcp"]["servers"]
        self.assertIn("mine", servers)
        self.assertEqual(servers["docs"]["type"], "local")
        self.assertEqual(servers["docs"]["command"], ["npx", "-y", "docs-mcp"])
        self.assertEqual(servers["docs"]["environment"]["API_KEY"], "{env:DOCS_API_KEY}")
        self.assertEqual(servers["docs"]["environment"]["MODE"], "fast")
        self.assertEqual(servers["remote"]["type"], "remote")
        self.assertEqual(servers["remote"]["headers"]["Authorization"],
                         "Bearer {env:REMOTE_TOKEN}")

    def test_opencode_env_refs_in_command_args_cwd_and_url(self):
        # OpenCode interpolates only {env:VAR}; canonical ${VAR} in the
        # command, args, cwd or url must be rewritten too, not just in
        # env/headers, or it reaches the server as literal text.
        (self.bundle / "mcp.json").write_text(json.dumps({"mcpServers": {
            "local": {"command": "${MCP_BIN}",
                      "args": ["--key", "${API_KEY}", "--mode=fast"],
                      "cwd": "${WORKDIR}"},
            "remote": {"url": "https://${MCP_HOST}/mcp?key=${API_KEY}"},
        }}))
        self.run_cli("sync", "--target", str(self.root), "--harness", "opencode")
        raw = (self.root / "opencode.json").read_text()
        self.assertNotIn("${", raw)
        servers = json.loads(raw)["mcp"]["servers"]
        self.assertEqual(servers["local"]["command"],
                         ["{env:MCP_BIN}", "--key", "{env:API_KEY}", "--mode=fast"])
        self.assertEqual(servers["local"]["cwd"], "{env:WORKDIR}")
        self.assertEqual(servers["remote"]["url"],
                         "https://{env:MCP_HOST}/mcp?key={env:API_KEY}")

    def test_opencode_mcp_legacy_flat_shape_and_jsonc_skip(self):
        (self.bundle / "mcp.json").write_text(json.dumps({"mcpServers": {
            "docs": {"command": "npx", "args": ["-y", "docs-mcp"]},
        }}))
        (self.root / "opencode.json").write_text(json.dumps({
            "mcp": {"mine": {"type": "local", "command": ["mine"]}},
        }))
        self.run_cli("sync", "--target", str(self.root), "--harness", "opencode")
        data = json.loads((self.root / "opencode.json").read_text())
        self.assertIn("mine", data["mcp"])
        self.assertEqual(data["mcp"]["docs"]["command"], ["npx", "-y", "docs-mcp"])
        self.assertNotIn("servers", data["mcp"])
        # A JSONC-only config is never shadowed by a new opencode.json.
        (self.root / "opencode.json").unlink()
        (self.root / "opencode.jsonc").write_text("{ // mine\n}\n")
        self.run_cli("sync", "--target", str(self.root), "--harness", "opencode")
        self.assertFalse((self.root / "opencode.json").exists())

    def test_codex_mcp_env_headers_and_quoted_name(self):
        (self.bundle / "mcp.json").write_text(json.dumps({"mcpServers": {
            "my.docs": {"command": "npx", "args": ["-y", "docs-mcp"],
                        "env": {"API_KEY": "${DOCS_API_KEY}", "MODE": "fast"}},
            "remote": {"url": "https://example.com/mcp",
                       "headers": {"Authorization": "Bearer ${REMOTE_TOKEN}"}},
        }}))
        self.run_cli("sync", "--target", str(self.root), "--harness", "codex")
        toml = (self.root / ".codex/config.toml").read_text()
        self.assertIn('[mcp_servers."my.docs"]', toml)
        self.assertIn('env_vars = ["DOCS_API_KEY"]', toml)
        self.assertIn('[mcp_servers."my.docs".env]', toml)
        self.assertIn('MODE = "fast"', toml)
        self.assertNotIn("${DOCS_API_KEY}", toml)
        # Codex never expands ${VAR} in http_headers (static values),
        # so a Bearer reference must become bearer_token_env_var —
        # otherwise the literal text is sent as the credential.
        self.assertNotIn("${REMOTE_TOKEN}", toml)
        self.assertIn('bearer_token_env_var = "REMOTE_TOKEN"', toml)
        if sys.version_info >= (3, 11):
            import tomllib
            parsed = tomllib.loads(toml)
            self.assertEqual(parsed["mcp_servers"]["my.docs"]["env"]["MODE"], "fast")
            self.assertEqual(
                parsed["mcp_servers"]["remote"]["bearer_token_env_var"],
                "REMOTE_TOKEN")
            self.assertNotIn("http_headers", parsed["mcp_servers"]["remote"])

    def test_codex_mcp_env_headers_and_static_headers(self):
        (self.bundle / "mcp.json").write_text(json.dumps({"mcpServers": {
            "remote": {"url": "https://example.com/mcp", "headers": {
                "X-Api-Key": "${API_KEY}",
                "X-Client": "agentcarry",
                "Authorization": "Bearer ${REMOTE_TOKEN}",
            }},
            "keyed": {"url": "https://example.com/keyed", "headers": {
                "authorization": "bearer ${KEYED_TOKEN}",
            }},
        }}))
        self.assertEqual(self.run_cli("sync", "--target", str(self.root),
                                      "--harness", "codex"), 0)
        toml = (self.root / ".codex/config.toml").read_text()
        self.assertNotIn("${", toml)
        self.assertIn('env_http_headers = { "X-Api-Key" = "API_KEY" }', toml)
        self.assertIn('http_headers = { "X-Client" = "agentcarry" }', toml)
        self.assertIn('bearer_token_env_var = "REMOTE_TOKEN"', toml)
        # Header name and Bearer scheme are case-insensitive.
        self.assertIn('bearer_token_env_var = "KEYED_TOKEN"', toml)
        if sys.version_info >= (3, 11):
            import tomllib
            parsed = tomllib.loads(toml)
            remote = parsed["mcp_servers"]["remote"]
            self.assertEqual(remote["env_http_headers"], {"X-Api-Key": "API_KEY"})
            self.assertEqual(remote["http_headers"], {"X-Client": "agentcarry"})

    def test_disabled_mcp_server_stays_disabled_in_codex_and_opencode(self):
        # Codex and OpenCode default a missing `enabled` to true, so
        # dropping `enabled: false` during translation silently
        # re-enabled a switched-off server in those two harnesses.
        # Codex also dropped a stdio server's `cwd`.
        (self.bundle / "mcp.json").write_text(json.dumps({"mcpServers": {
            "off-local": {"command": "npx", "args": ["-y", "off-mcp"],
                          "cwd": "servers/off", "enabled": False},
            "off-remote": {"url": "https://example.com/mcp", "enabled": False},
            "on-local": {"command": "npx", "enabled": True},
            "weird": {"command": "npx", "enabled": "false"},
        }}))
        self.assertEqual(self.run_cli("sync", "--target", str(self.root),
                                      "--harness", "codex"), 0)
        toml = (self.root / ".codex/config.toml").read_text()
        self.assertIn('cwd = "servers/off"', toml)
        self.assertEqual(toml.count("enabled = false"), 2)
        self.assertEqual(toml.count("enabled = true"), 1)
        # A non-boolean `enabled` is dropped, not written as a string
        # Codex's schema would reject.
        self.assertNotIn('enabled = "false"', toml)
        if sys.version_info >= (3, 11):
            import tomllib
            parsed = tomllib.loads(toml)["mcp_servers"]
            self.assertIs(parsed["off-local"]["enabled"], False)
            self.assertEqual(parsed["off-local"]["cwd"], "servers/off")
            self.assertIs(parsed["off-remote"]["enabled"], False)
            self.assertIs(parsed["on-local"]["enabled"], True)
            self.assertNotIn("enabled", parsed["weird"])
        self.assertEqual(self.run_cli("sync", "--target", str(self.root),
                                      "--harness", "opencode"), 0)
        servers = json.loads((self.root / "opencode.json").read_text())["mcp"]["servers"]
        self.assertIs(servers["off-local"]["enabled"], False)
        self.assertEqual(servers["off-local"]["cwd"], "servers/off")
        self.assertIs(servers["off-remote"]["enabled"], False)
        self.assertIs(servers["on-local"]["enabled"], True)
        self.assertNotIn("enabled", servers["weird"])

    def test_skills_copied(self):
        skill = self.bundle / "skills" / "demo-skill"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: demo-skill\n---\nDo demo things.\n")
        self.run_cli("sync", "--target", str(self.root))
        self.assertTrue((self.root / ".claude/skills/demo-skill/SKILL.md").is_file())
        self.assertTrue((self.root / ".agents/skills/demo-skill/SKILL.md").is_file())

    def test_adopt_existing_instructions(self):
        (self.root / "CLAUDE.md").write_text("# Project\n\nAlways use tabs.\n")
        self.assertEqual(self.run_cli("adopt", "--target", str(self.root)), 0)
        self.assertIn("Always use tabs.", (self.bundle / "memory.md").read_text())

    def test_export_import_roundtrip(self):
        archive = self.root / "bundle.zip"
        self.assertEqual(self.run_cli("export", "--out", str(archive)), 0)
        other = self.root / "other" / ".agentcarry"
        self.assertEqual(main(["--bundle", str(other), "import", str(archive)]), 0)
        good, _ = verify_bundle(other)
        self.assertTrue(good)

    def test_import_rejects_zip_slip(self):
        evil = self.root / "evil.zip"
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("../escape.txt", "x")
        self.assertEqual(self.run_cli("import", str(evil)), 1)
        self.assertFalse((self.root / "escape.txt").exists())

    def test_import_rejects_sibling_prefix_escape(self):
        # ../.agentcarry-evil/... shares a string prefix with the
        # bundle path (.agentcarry) but is outside it.
        evil = self.root / "evil2.zip"
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("../.agentcarry-evil/escape.txt", "x")
        self.assertEqual(self.run_cli("import", str(evil)), 1)
        self.assertFalse((self.root / ".agentcarry-evil").exists())
        self.assertFalse((self.bundle / ".agentcarry-evil").exists())
        good, _ = verify_bundle(self.bundle)
        self.assertTrue(good)

    def test_tampered_import_does_not_clobber_existing_bundle(self):
        archive = self.root / "bundle.zip"
        self.assertEqual(self.run_cli("export", "--out", str(archive)), 0)
        original = (self.bundle / "memory.md").read_text()
        tampered = self.root / "tampered.zip"
        with zipfile.ZipFile(archive) as zin, \
                zipfile.ZipFile(tampered, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == "memory.md":
                    data = b"TAMPERED\n"
                zout.writestr(info.filename, data)
        self.assertEqual(self.run_cli("import", str(tampered)), 1)
        self.assertEqual((self.bundle / "memory.md").read_text(), original)
        good, _ = verify_bundle(self.bundle)
        self.assertTrue(good)

    def test_import_rejects_invalid_zip_cleanly(self):
        bad = self.root / "bad.zip"
        bad.write_bytes(b"not a zip")
        self.assertEqual(self.run_cli("import", str(bad)), 1)
        good, _ = verify_bundle(self.bundle)
        self.assertTrue(good)

    def test_import_replaces_stale_files(self):
        archive = self.root / "bundle.zip"
        self.assertEqual(self.run_cli("export", "--out", str(archive)), 0)
        stale = self.bundle / "skills" / "stale-skill"
        stale.mkdir(parents=True)
        (stale / "SKILL.md").write_text("old\n")
        self.assertEqual(self.run_cli("import", str(archive)), 0)
        self.assertFalse(stale.exists())
        good, _ = verify_bundle(self.bundle)
        self.assertTrue(good)

    def test_cursor_mcp_env_refs_prefixed(self):
        (self.bundle / "mcp.json").write_text(json.dumps({"mcpServers": {
            "api": {"command": "npx", "args": ["-y", "api-mcp", "${API_HOST}"],
                    "env": {"API_KEY": "${API_KEY}", "PLAIN": "x"}},
            "remote": {"url": "https://example.com/mcp",
                       "headers": {"Authorization": "Bearer ${API_KEY}"}}}}))
        (self.root / ".cursor").mkdir()
        (self.root / ".cursor" / "mcp.json").write_text(json.dumps(
            {"mcpServers": {"mine": {"command": "mine"}}}))
        self.assertEqual(self.run_cli("sync", "--target", str(self.root),
                                      "--harness", "cursor"), 0)
        servers = json.loads((self.root / ".cursor" / "mcp.json").read_text())["mcpServers"]
        self.assertEqual(servers["api"]["env"]["API_KEY"], "${env:API_KEY}")
        self.assertEqual(servers["api"]["args"][2], "${env:API_HOST}")
        self.assertEqual(servers["remote"]["headers"]["Authorization"],
                         "Bearer ${env:API_KEY}")
        self.assertIn("mine", servers)  # existing servers preserved

    def test_copilot_mcp_type_and_env_refs(self):
        (self.bundle / "mcp.json").write_text(json.dumps({"mcpServers": {
            "local": {"command": "npx", "env": {"TOKEN": "${TOKEN}"}},
            "remote": {"url": "https://example.com/mcp",
                       "headers": {"Authorization": "Bearer ${TOKEN}"}},
            "legacy": {"type": "sse", "url": "https://example.com/sse"}}}))
        self.assertEqual(self.run_cli("sync", "--target", str(self.root),
                                      "--harness", "copilot"), 0)
        servers = json.loads((self.root / ".vscode" / "mcp.json").read_text())["servers"]
        self.assertEqual(servers["local"]["type"], "stdio")
        self.assertEqual(servers["local"]["env"]["TOKEN"], "${env:TOKEN}")
        self.assertEqual(servers["remote"]["type"], "http")
        self.assertEqual(servers["remote"]["headers"]["Authorization"],
                         "Bearer ${env:TOKEN}")
        self.assertEqual(servers["legacy"]["type"], "sse")  # explicit type kept

    def test_mcp_merge_never_clobbers_jsonc_config(self):
        # VS Code/Cursor accept comments and trailing commas in their
        # MCP files; such a file must be left byte-identical, not
        # replaced by a fresh object that drops hand-written servers.
        (self.bundle / "mcp.json").write_text(json.dumps({"mcpServers": {
            "docs": {"command": "npx", "args": ["-y", "docs-mcp"]}}}))
        (self.root / ".vscode").mkdir()
        vscode = ('{\n  // my servers\n  "servers": '
                  '{"mine": {"type": "stdio", "command": "mine"}},\n}\n')
        (self.root / ".vscode" / "mcp.json").write_text(vscode)
        (self.root / ".cursor").mkdir()
        cursor = '{"mcpServers": {"mine": {"command": "mine"},}}\n'
        (self.root / ".cursor" / "mcp.json").write_text(cursor)
        self.assertEqual(self.run_cli("sync", "--target", str(self.root)), 0)
        self.assertEqual((self.root / ".vscode" / "mcp.json").read_text(), vscode)
        self.assertEqual((self.root / ".cursor" / "mcp.json").read_text(), cursor)
        # Parseable files in the same run still merge normally.
        self.assertIn("docs", json.loads(
            (self.root / ".mcp.json").read_text())["mcpServers"])

    def test_mcp_merge_skips_non_object_shapes(self):
        (self.bundle / "mcp.json").write_text(json.dumps({"mcpServers": {
            "docs": {"command": "npx", "args": ["-y", "docs-mcp"]}}}))
        # servers key holds a list, not an object: preserve, don't drop.
        (self.root / ".vscode").mkdir()
        vscode = json.dumps({"servers": ["mine"]})
        (self.root / ".vscode" / "mcp.json").write_text(vscode)
        # opencode.json with comments: same no-clobber rule.
        opencode = '{ // theme\n  "theme": "dark",\n}\n'
        (self.root / "opencode.json").write_text(opencode)
        self.assertEqual(self.run_cli("sync", "--target", str(self.root)), 0)
        self.assertEqual((self.root / ".vscode" / "mcp.json").read_text(), vscode)
        self.assertEqual((self.root / "opencode.json").read_text(), opencode)

    def test_doctor_detects_drift_and_secrets(self):
        self.run_cli("sync", "--target", str(self.root))
        self.assertEqual(self.run_cli("doctor", "--target", str(self.root)), 0)
        (self.bundle / "memory.md").write_text("# Memory\n\n- api_key = 'sk-1234567890abcdefghij'\n")
        self.assertTrue(scan_secrets(self.bundle))
        self.assertEqual(self.run_cli("doctor", "--target", str(self.root)), 1)

    def test_conformance_and_status(self):
        self.assertEqual(self.run_cli("conformance"), 0)
        self.assertEqual(self.run_cli("status"), 0)


if __name__ == "__main__":
    unittest.main()
