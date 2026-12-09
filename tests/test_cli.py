import io
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from harness_test.cli import main


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True)


class CliE2ETests(unittest.TestCase):
    def test_cli_init_policy_bundle_update_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _git(root, "init", "-b", "main")
            _git(root, "config", "user.name", "Test")
            _git(root, "config", "user.email", "test@example.com")

            prev_cwd = Path.cwd()
            try:
                os.chdir(root)
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["init", "--here", "--agents", "claude,codex", "--no-local-cli"])
                self.assertEqual(rc, 0)
                self.assertTrue((root / ".harness_test/policies.md").is_file())
                self.assertTrue((root / ".agents/skills/harness_test-design/SKILL.md").is_file())
                self.assertTrue((root / ".agents/skills/harness_test-audit/SKILL.md").is_file())

                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["policy", "add", "권한 없는 리소스 접근은 404로 응답한다.", "--date", "2026-12-09"])
                self.assertEqual(rc, 0)
                self.assertIn("#001", buf.getvalue())

                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["policy", "list"])
                self.assertEqual(rc, 0)
                self.assertIn("404", buf.getvalue())

                (root / "schema.sql").write_text("CREATE TABLE t (id INT PRIMARY KEY);\n", encoding="utf-8")
                (root / "app.py").write_text("def handle():\n    return 404\n", encoding="utf-8")

                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["bundle", "--context", "schema.sql"])
                self.assertEqual(rc, 0)
                out = buf.getvalue()
                self.assertIn("# Blind Audit Bundle", out)
                self.assertIn("404로 응답한다", out)
                self.assertIn("CREATE TABLE t", out)
                self.assertIn("`app.py`", out)

                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["update", "--root", str(root), "--dry-run", "--no-local-cli"])
                self.assertEqual(rc, 0)
                self.assertIn("0개 충돌", buf.getvalue())
            finally:
                os.chdir(prev_cwd)


if __name__ == "__main__":
    unittest.main()
