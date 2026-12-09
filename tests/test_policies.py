import tempfile
import unittest
from pathlib import Path

from harness_test.init_project import initialize
from harness_test.policies import add_policy, list_policies, read_policies_text


class PoliciesTests(unittest.TestCase):
    def test_empty_policies_on_init(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            self.assertEqual(list_policies(root), [])
            self.assertEqual(read_policies_text(root), "")

    def test_add_and_list_single_and_two_line_policies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            first = add_policy(
                root,
                "비권한 사용자가 타 프로젝트 리소스 ID 조회 시 존재 여부를 노출하지 않고 404를 반환한다.",
                date_str="2026-12-09",
            )
            second = add_policy(
                root,
                "단가·권한·금액 변경 시 변경 전후값 감사 로그를 같은 트랜잭션에 기록한다.\n실패 시 도메인 상태 변경도 함께 롤백한다.",
                date_str="2026-12-09",
            )
            self.assertEqual(first["index"], 1)
            self.assertEqual(second["index"], 2)

            entries = list_policies(root)
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["date"], "2026-12-09")
            self.assertIn("404", entries[0]["content"])
            self.assertEqual(len(entries[1]["content"].splitlines()), 2)
            self.assertIn("롤백", entries[1]["content"])

    def test_rejects_empty_or_more_than_two_lines_or_bad_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            with self.assertRaises(ValueError):
                add_policy(root, "   \n  ")
            with self.assertRaises(ValueError):
                add_policy(root, "line1\nline2\nline3")
            with self.assertRaises(ValueError):
                add_policy(root, "valid rule", date_str="2026/12/09")

    def test_list_supports_hand_edited_bullets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initialize(root)
            (root / ".harness_test/policies.md").write_text(
                "- 결제 금액은 음수를 허용하지 않는다.\n",
                encoding="utf-8",
            )
            entries = list_policies(root)
            self.assertEqual(len(entries), 1)
            self.assertIsNone(entries[0]["date"])
            self.assertEqual(entries[0]["content"], "결제 금액은 음수를 허용하지 않는다.")


if __name__ == "__main__":
    unittest.main()
