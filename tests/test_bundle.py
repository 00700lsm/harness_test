import subprocess
import tempfile
import unittest
from pathlib import Path

from harness_test.bundle import build_audit_bundle, classify_noise_path
from harness_test.init_project import initialize
from harness_test.policies import add_policy


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def _init_git_repo(root: Path) -> None:
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.name", "Test User")
    _git(root, "config", "user.email", "test@example.com")


class BundleTests(unittest.TestCase):
    def test_classify_noise_path(self):
        self.assertEqual(classify_noise_path("package-lock.json"), "lockfile")
        self.assertEqual(classify_noise_path("backend/uv.lock"), "lockfile")
        self.assertEqual(classify_noise_path("gradle.lockfile"), "lockfile")
        self.assertEqual(classify_noise_path("assets/logo.png"), "binary")
        self.assertEqual(classify_noise_path("web/dist/app.bundle.js"), "generated")
        self.assertEqual(classify_noise_path("proto/user_pb2.py"), "generated")
        self.assertEqual(classify_noise_path(".harness_test/agent-install.json"), "tool-metadata")
        self.assertIsNone(classify_noise_path("src/main/java/com/acme/AccessPolicy.java"))
        self.assertIsNone(classify_noise_path("db/migration/V1__init.sql"))

    def test_bundle_working_tree_untracked_noise_filtering_context_and_policies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_git_repo(root)
            initialize(root)
            add_policy(root, "외부 사용자에게 타 프로젝트 투입 여부를 역추론할 수 있는 플래그를 반환하지 않는다.", date_str="2026-12-09")

            # Seed initial files (language-agnostic: Java + SQL).
            ddl = root / "db/migration/V1__init.sql"
            ddl.parent.mkdir(parents=True, exist_ok=True)
            ddl.write_text("CREATE TABLE rate (id BIGINT PRIMARY KEY, amount NUMERIC NOT NULL CHECK (amount >= 0));\n", encoding="utf-8")
            service = root / "src/main/java/com/acme/RateService.java"
            service.parent.mkdir(parents=True, exist_ok=True)
            service.write_text("class RateService { int getRate() { return 100; } }\n", encoding="utf-8")
            _git(root, "add", ".")
            _git(root, "commit", "-m", "initial")

            # Make tracked edit, untracked source file, and noise files.
            service.write_text("class RateService { int getRate() { return 200; } }\n", encoding="utf-8")
            (root / "src/main/java/com/acme/NewEndpoint.java").write_text(
                "class NewEndpoint { String get() { return \"ok\"; } }\n",
                encoding="utf-8",
            )
            (root / "uv.lock").write_text("version = 1\n" * 20, encoding="utf-8")
            (root / "assets").mkdir()
            (root / "assets/icon.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00")
            (root / "proto_pb2.py").write_text("# generated\n", encoding="utf-8")

            bundle = build_audit_bundle(root, context_paths=["db/migration/V1__init.sql"])
            self.assertIn("- Mode: `working-tree`", bundle)
            self.assertIn("- Truncated: `no`", bundle)
            self.assertIn("역추론할 수 있는 플래그", bundle)
            self.assertIn("### `db/migration/V1__init.sql`", bundle)
            self.assertIn("CHECK (amount >= 0)", bundle)
            self.assertIn("`src/main/java/com/acme/RateService.java`", bundle)
            self.assertIn("`src/main/java/com/acme/NewEndpoint.java`", bundle)
            self.assertIn("excluded (lockfile)", bundle)
            self.assertIn("excluded (binary)", bundle)
            self.assertIn("excluded (generated)", bundle)
            # Excluded lockfile/generated content must not appear in diff.
            self.assertNotIn("+version = 1", bundle)
            self.assertNotIn("+# generated", bundle)
            # Included tracked & untracked diffs appear.
            self.assertIn("+class RateService { int getRate() { return 200; } }", bundle)
            self.assertIn("+class NewEndpoint { String get() { return \"ok\"; } }", bundle)

    def test_bundle_staged_and_base_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_git_repo(root)
            f1 = root / "app.ts"
            f1.write_text("export const v = 1;\n", encoding="utf-8")
            _git(root, "add", "app.ts")
            _git(root, "commit", "-m", "base")
            base_sha = _git(root, "rev-parse", "HEAD").strip()

            # Commit on branch for --base test
            f1.write_text("export const v = 2;\n", encoding="utf-8")
            _git(root, "add", "app.ts")
            _git(root, "commit", "-m", "feat")

            # Stage one change, leave another unstaged
            f1.write_text("export const v = 3;\n", encoding="utf-8")
            _git(root, "add", "app.ts")
            f1.write_text("export const v = 4;\n", encoding="utf-8")
            (root / "untracked.ts").write_text("export const u = 1;\n", encoding="utf-8")

            staged_bundle = build_audit_bundle(root, staged=True)
            self.assertIn("- Mode: `staged`", staged_bundle)
            self.assertIn("+export const v = 3;", staged_bundle)
            self.assertNotIn("+export const v = 4;", staged_bundle)
            self.assertNotIn("untracked.ts", staged_bundle)

            base_bundle = build_audit_bundle(root, base=base_sha)
            self.assertIn(f"- Mode: `base:{base_sha}...HEAD`", base_bundle)
            self.assertIn("+export const v = 2;", base_bundle)
            self.assertNotIn("+export const v = 3;", base_bundle)

            with self.assertRaises(ValueError):
                build_audit_bundle(root, base=base_sha, staged=True)

    def test_bundle_size_guard_truncates_and_places_summary_at_top(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_git_repo(root)
            (root / "a.py").write_text("x = 1\n", encoding="utf-8")
            _git(root, "add", "a.py")
            _git(root, "commit", "-m", "init")

            (root / "a.py").write_text("".join(f"line_{i} = 'value_{i}'\n" for i in range(100)), encoding="utf-8")
            (root / "b.py").write_text("".join(f"other_{i} = 'value_{i}'\n" for i in range(100)), encoding="utf-8")

            bundle = build_audit_bundle(root, max_diff_bytes=400)
            self.assertIn("- Truncated: `yes`", bundle)
            self.assertIn("[TRUNCATED: diff exceeded 400 bytes", bundle)
            summary_pos = bundle.index("## Changed Files Summary")
            diff_pos = bundle.index("## Diff")
            self.assertLess(summary_pos, diff_pos)
            self.assertIn("`a.py`", bundle[summary_pos:diff_pos])
            self.assertIn("`b.py`", bundle[summary_pos:diff_pos])

    def test_bundle_rejects_missing_or_binary_context_and_non_git_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                build_audit_bundle(root)

            _init_git_repo(root)
            with self.assertRaises(ValueError):
                build_audit_bundle(root, context_paths=["missing.sql"])

            bin_file = root / "blob.bin"
            bin_file.write_bytes(b"\x00\x01\x02")
            with self.assertRaises(ValueError):
                build_audit_bundle(root, context_paths=["blob.bin"])


if __name__ == "__main__":
    unittest.main()
