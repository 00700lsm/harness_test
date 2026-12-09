import json
import tempfile
import unittest
from pathlib import Path

from harness_test import __version__
from harness_test.agent_setup import install_agents, install_local_cli, update_agents
from harness_test.core import digest_text
from harness_test.init_project import initialize
from harness_test.templates import AGENT_BLOCK, AUDIT_SKILL, DESIGN_SKILL


class AgentSetupTests(unittest.TestCase):
    def test_skills_and_agents_md_respect_conciseness_budgets(self):
        self.assertLessEqual(len(DESIGN_SKILL.splitlines()), 30)
        self.assertLessEqual(len(AUDIT_SKILL.splitlines()), 30)
        self.assertLessEqual(len(AGENT_BLOCK.splitlines()), 10)

    def test_install_creates_two_single_file_skills_and_selected_adapters(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            result = install_agents(root, "claude,cursor,codex")
            self.assertEqual(result["conflicts"], 0)
            self.assertTrue((root / "AGENTS.md").is_file())
            design_skill = root / ".agents/skills/harness_test-design/SKILL.md"
            audit_skill = root / ".agents/skills/harness_test-audit/SKILL.md"
            self.assertTrue(design_skill.is_file())
            self.assertTrue(audit_skill.is_file())
            # No references/ subdirectories.
            self.assertFalse((root / ".agents/skills/harness_test-design/references").exists())
            self.assertFalse((root / ".agents/skills/harness_test-audit/references").exists())

            self.assertIn("/harness_test-design", design_skill.read_text(encoding="utf-8"))
            self.assertIn("/harness_test-audit", audit_skill.read_text(encoding="utf-8"))
            self.assertIn(".harness_test/.venv/bin/harness_test", audit_skill.read_text(encoding="utf-8"))

            self.assertTrue((root / "CLAUDE.md").is_file())
            self.assertTrue((root / ".claude/skills/harness_test-design/SKILL.md").is_file())
            self.assertTrue((root / ".claude/skills/harness_test-audit/SKILL.md").is_file())
            self.assertTrue((root / ".cursor/rules/harness_test.mdc").is_file())
            self.assertTrue((root / ".cursor/skills/harness_test-design/SKILL.md").is_file())
            self.assertTrue((root / ".cursor/skills/harness_test-audit/SKILL.md").is_file())
            self.assertFalse((root / "GEMINI.md").exists())
            self.assertFalse((root / ".github/copilot-instructions.md").exists())

    def test_existing_instruction_file_is_preserved_and_managed_block_appended(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            original = "# My project\n\nKeep these custom instructions.\n"
            (root / "AGENTS.md").write_text(original, encoding="utf-8")
            install_agents(root, "generic")
            updated = (root / "AGENTS.md").read_text(encoding="utf-8")
            self.assertTrue(updated.startswith(original))
            self.assertIn("harness_test", updated)

    def test_update_preserves_user_edited_managed_file_as_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            install_agents(root, "generic")
            path = root / ".agents/skills/harness_test-audit/SKILL.md"
            path.write_text(path.read_text(encoding="utf-8") + "\n# local edit\n", encoding="utf-8")
            result = update_agents(root)
            self.assertEqual(result["conflicts"], 1)
            self.assertTrue(
                any(
                    item["path"] == ".agents/skills/harness_test-audit/SKILL.md" and item["action"] == "CONFLICT"
                    for item in result["actions"]
                )
            )
            self.assertIn("# local edit", path.read_text(encoding="utf-8"))

    def test_update_updates_unmodified_previous_managed_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            install_agents(root, "generic")
            rel = ".agents/skills/harness_test-design/SKILL.md"
            old_content = "# older template\n"
            (root / rel).write_text(old_content, encoding="utf-8")
            manifest_path = root / ".harness_test/agent-install.json"
            state = json.loads(manifest_path.read_text(encoding="utf-8"))
            state["files"][rel] = digest_text(old_content)
            manifest_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

            result = update_agents(root)
            self.assertEqual(result["conflicts"], 0)
            self.assertTrue(
                any(item["path"] == rel and item["action"] == "UPDATE" for item in result["actions"])
            )
            self.assertEqual((root / rel).read_text(encoding="utf-8"), DESIGN_SKILL)

    def test_update_never_conflicts_with_or_overwrites_policies_md(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            install_agents(root, "generic")
            policy_line = "- [2026-12-09] 민감 단가 변경 시 전후값 감사 로그를 남긴다.\n"
            (root / ".harness_test/policies.md").write_text(policy_line, encoding="utf-8")
            result = update_agents(root)
            self.assertEqual(result["conflicts"], 0)
            self.assertEqual((root / ".harness_test/policies.md").read_text(encoding="utf-8"), policy_line)

    def test_dry_run_does_not_write_files_or_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".harness_test").mkdir()
            result = install_agents(root, "generic", dry_run=True)
            self.assertGreater(result["installed"], 0)
            self.assertFalse((root / "AGENTS.md").exists())
            self.assertFalse((root / ".harness_test/agent-install.json").exists())

    def test_removed_managed_file_and_block_are_preserved_as_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            install_agents(root, "generic")
            skill_path = root / ".agents/skills/harness_test-design/SKILL.md"
            skill_path.unlink()
            agents_path = root / "AGENTS.md"
            agents_path.write_text("# custom only\n", encoding="utf-8")

            result = update_agents(root)
            actions = {item["path"]: item["action"] for item in result["actions"]}
            self.assertEqual(actions[".agents/skills/harness_test-design/SKILL.md"], "ABSENT")
            self.assertEqual(actions["AGENTS.md"], "ABSENT")
            self.assertFalse(skill_path.exists())
            self.assertEqual(agents_path.read_text(encoding="utf-8"), "# custom only\n")

    def test_manifest_tracks_installed_hashes_and_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            install_agents(root, "generic")
            state = json.loads((root / ".harness_test/agent-install.json").read_text(encoding="utf-8"))
            self.assertEqual(state["schema_version"], 1)
            self.assertEqual(state["version"], __version__)
            self.assertIn(".agents/skills/harness_test-design/SKILL.md", state["files"])
            self.assertIn(".agents/skills/harness_test-audit/SKILL.md", state["files"])
            self.assertIn(".harness_test/.gitignore", state["files"])
            self.assertNotIn(".harness_test/policies.md", state["files"])
            self.assertIn("AGENTS.md", state["blocks"])

    def test_install_local_cli_dry_run_reports_install_then_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".harness_test").mkdir()
            first = install_local_cli(root, dry_run=True)
            self.assertTrue(first["ok"])
            self.assertEqual(first["action"], "INSTALL")
            self.assertIn(".harness_test/.venv", first["path"])
            self.assertFalse((root / ".harness_test/.venv").exists())

            fake_bin = root / first["path"]
            fake_bin.parent.mkdir(parents=True, exist_ok=True)
            fake_bin.write_text("", encoding="utf-8")
            second = install_local_cli(root, dry_run=True)
            self.assertEqual(second["action"], "UPDATE")


if __name__ == "__main__":
    unittest.main()
