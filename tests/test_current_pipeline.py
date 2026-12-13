import importlib
import re
import unittest
from datetime import datetime, timezone

PUBLIC = ("1.1", "1.2", "2.1", "2.2", "2.3", "3.1")


class CurrentPipelineSmokeTests(unittest.TestCase):
    def test_production_modules_import(self):
        modules = [
            "collector", "ai_report", "brief_editor", "event_brief",
            "fact_registry", "report_preparation", "report_contract",
            "report_layout", "daily_draft", "groq_report", "core_review",
        ]
        for name in modules:
            with self.subTest(module=name):
                importlib.import_module(name)

    def test_public_report_frame_is_exactly_six_sections(self):
        from ai_report import enforce_report_frame
        raw = """1.1. Огляд.\n1.2. Атаки.\n2.1. Зброя.\n2.2. Мінування.\n2.3. ВНП.\n3.1. Транспорт."""
        out = enforce_report_frame(raw, "08:00 12.12.2026", "08:00 13.12.2026", "08:05 13.12.2026")
        self.assertEqual(re.findall(r"(?m)^([123]\\.\\d)\\.", out), list(PUBLIC))
        self.assertNotRegex(out, r"(?m)^1\\.[34]\\.")
        self.assertNotRegex(out, r"(?m)^2\\.4\\.")

    def test_layout_renders_only_current_public_sections(self):
        from report_layout import render_report
        raw = "\\n".join(f"{key}. text" for key in PUBLIC)
        out = render_report(raw, "08:00 12.12.2026", "08:00 13.12.2026", "08:05 13.12.2026")
        self.assertEqual(re.findall(r"(?m)^([123]\\.\\d)\\.", out), list(PUBLIC))
        self.assertNotIn("1.3.", out)
        self.assertNotIn("1.4.", out)
        self.assertNotIn("2.4.", out)

    def test_reserve_path_is_marked_as_non_final_source_reserve(self):
        from daily_draft import reserve_report
        text = reserve_report([], datetime(2026, 12, 13, 6, 0, tzinfo=timezone.utc))
        self.assertIn("Резервна джерельна довідка", text)
        self.assertIn("потребують вичитки", text)


if __name__ == "__main__":
    unittest.main()
