"""Regression tests use synthetic data only; never open real class records."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import audit


class AuditOutputTests(unittest.TestCase):
    def run_audit(self, *, show_details=False, invalid=True):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data_path = root / "data.js"
            schedule_path = root / "schedule_data.js"
            rules_path = root / ".privacy_patterns.local.json"
            data = {"archive": {"files": []}}
            schedule = {"entries": []}
            if invalid:
                data["test"] = "SYNTHETIC_SECRET sample@example.org"
                data["archive"]["files"] = [{"filename": "成绩_TEST_FIXTURE.pdf"}]
                schedule["entries"] = [{"text": "虚构者 1.23"}]
            data_path.write_text("window.CLASS_ARCHIVE = " + json.dumps(data, ensure_ascii=False) + ";", encoding="utf-8")
            schedule_path.write_text("window.COURSE_NOTICES = " + json.dumps(schedule, ensure_ascii=False) + ";", encoding="utf-8")
            rules_path.write_text(json.dumps({"forbidden_all_tokens": ["SYNTHETIC_SECRET"]}), encoding="utf-8")
            output = io.StringIO()
            with patch.multiple(audit, DATA_JS=data_path, SCHED_JS=schedule_path, LOCAL_RULES_PATH=rules_path):
                with contextlib.redirect_stdout(output):
                    code = audit.audit_site(show_details=show_details)
            return code, output.getvalue()

    def test_default_output_redacts_values_but_preserves_failure(self):
        code, output = self.run_audit()
        self.assertEqual(code, 1)
        for label in ("禁词", "邮箱地址", "受限文件名", "姓名生日后缀", "字符偏移", "档案文件记录 #1"):
            self.assertIn(label, output)
        for sensitive_value in ("SYNTHETIC_SECRET", "sample@example.org", "成绩_TEST_FIXTURE.pdf", "虚构者"):
            self.assertNotIn(sensitive_value, output)

    def test_details_can_be_enabled_locally(self):
        code, output = self.run_audit(show_details=True)
        self.assertEqual(code, 1)
        for value in ("SYNTHETIC_SECRET", "sample@example.org", "成绩_TEST_FIXTURE.pdf", "虚构者"):
            self.assertIn(value, output)

    def test_clean_fixture_passes(self):
        code, output = self.run_audit(invalid=False)
        self.assertEqual(code, 0)
        self.assertIn("审计通过", output)


if __name__ == "__main__":
    unittest.main()
