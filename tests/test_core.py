import re
import tempfile
import unittest
from pathlib import Path

from harness_test import __version__
from harness_test.core import digest_text
from harness_test.init_project import initialize
from harness_test.policies import add_policy


class CoreAndInitTests(unittest.TestCase):
    def test_package_version_matches_pyproject_and_readme(self):
        repo_root = Path(__file__).resolve().parents[1]
        pyproject = repo_root / "pyproject.toml"
        match = re.search(r'(?m)^version\s*=\s*"([^"]+)"$', pyproject.read_text(encoding="utf-8"))
        self.assertIsNotNone(match)
        self.assertEqual(__version__, match.group(1))
        self.assertEqual(__version__, "0.1.0")

        readme = (repo_root / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"version-{__version__}-", readme)

    def test_init_creates_empty_policies_and_gitignore_without_legacy_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            policies = root / ".harness_test/policies.md"
            gitignore = root / ".harness_test/.gitignore"
            self.assertTrue(policies.is_file())
            self.assertEqual(policies.read_text(encoding="utf-8"), "")
            self.assertEqual(gitignore.read_text(encoding="utf-8"), ".venv/\n")
            # Ensure dropped legacy concepts are completely absent.
            self.assertFalse((root / ".harness_test/sessions").exists())
            self.assertFalse((root / ".harness_test/heat.json").exists())
            self.assertFalse((root / ".harness_test/active_session").exists())
            self.assertFalse((root / ".rosetta").exists())

    def test_init_never_overwrites_existing_policies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            add_policy(root, "타 프로젝트 리소스 ID 조회는 항상 404로 응답한다.", date_str="2026-12-09")
            before = (root / ".harness_test/policies.md").read_text(encoding="utf-8")
            _, statuses = initialize(root)
            self.assertIn("kept .harness_test/policies.md", statuses)
            self.assertEqual((root / ".harness_test/policies.md").read_text(encoding="utf-8"), before)

    def test_init_rejects_symlinked_config_dir_or_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root / "outside"
            outside.mkdir()
            (root / ".harness_test").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(ValueError):
                initialize(root)
            self.assertEqual(list(outside.iterdir()), [])

    def test_digest_text_normalizes_crlf(self):
        self.assertEqual(digest_text("a\r\nb\r\n"), digest_text("a\nb\n"))


if __name__ == "__main__":
    unittest.main()
