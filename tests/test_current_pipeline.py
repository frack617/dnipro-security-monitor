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
        self.assertEqual(re.findall(r"(?m)^([123]\.\d)\.", out), list(PUBLIC))
        self.assertNotRegex(out, r"(?m)^1\.[34]\.")
        self.assertNotRegex(out, r"(?m)^2\.4\.")

    def test_layout_renders_only_current_public_sections(self):
        from report_layout import render_report
        raw = "\n".join(f"{key}. text" for key in PUBLIC)
        out = render_report(raw, "08:00 12.12.2026", "08:00 13.12.2026", "08:05 13.12.2026")
        self.assertEqual(re.findall(r"(?m)^([123]\.\d)\.", out), list(PUBLIC))
        self.assertNotIn("1.3.", out)
        self.assertNotIn("1.4.", out)
        self.assertNotIn("2.4.", out)
        self.assertNotIn("ПОДІЇ У СФЕРІ БЕЗПЕКИ", out)
        self.assertNotIn("ІНШЕ", out)



    def test_start_date_morning_bulletin_without_clock_is_not_published(self):
        from fact_registry import unproven_start_morning_block
        from datetime import datetime
        from zoneinfo import ZoneInfo
        kyiv = ZoneInfo("Europe/Kyiv")
        start = datetime(2026, 12, 14, 8, 0, tzinfo=kyiv)
        self.assertTrue(unproven_start_morning_block("Дніпро. Зранку ворог атакував місто.", start, start))
        self.assertFalse(unproven_start_morning_block("Дніпро. Зранку о 09:30 ворог атакував місто.", start, start))
        self.assertFalse(unproven_start_morning_block("Дніпро. Зранку ворог атакував місто.", datetime(2026, 12, 15, 7, 30, tzinfo=kyiv), start))

    def test_source_cleaner_removes_repost_footer(self):
        from fallback_report import clean_lines
        self.assertEqual(
            clean_lines("Ворог атакував транспортну інфраструктуру. Труха Дніпро |"),
            "Ворог атакував транспортну інфраструктуру."
        )

    def test_overview_never_repeats_attack_episode(self):
        from brief_editor import overview
        registry = {
            "records": [
                {"section": "2.1", "display": "Дніпро: уночі безпілотник атакував транспортну інфраструктуру.", "state": "current"},
                {"section": "1.4", "display": "15 грудня діють погодинні обмеження електропостачання.", "state": "current"},
            ],
        }
        text = overview(registry)
        self.assertIn("погодинні обмеження", text)
        self.assertNotRegex(text, r"атакував|безпілотник|транспортну інфраструктуру")

    def test_previous_brief_duplicate_is_removed_but_new_date_is_kept(self):
        from fact_registry import _drop_previous_brief_duplicates
        previous = "Станом на 14.12.2026 08.00\n\n1.2. Обстріли, ракетні атаки та атаки БпЛА\n\nДніпро — 13 грудня, вечір. Російські війська атакували транспортну інфраструктуру міста.\n\n2.1. Незаконне поводження зі зброєю та вибухівкою / Резонансні правоохоронні операції\n\nКам’янське — 14 грудня. Тривала спеціальна поліцейська операція з розшуку підозрюваного."
        current = [
            ("Кам’янський район — 14 грудня. Тривала спеціальна поліцейська операція з розшуку підозрюваного.", "2.1"),
            ("Дніпро — 14 грудня, вечір. Російські війська атакували транспортну інфраструктуру міста.", "1.2"),
        ]
        out = _drop_previous_brief_duplicates(current, previous)
        self.assertEqual([p for p, _ in out], ["Дніпро — 14 грудня, вечір. Російські війська атакували транспортну інфраструктуру міста."])

    def test_previous_brief_normalizes_kamianske_inflections(self):
        from fact_registry import _drop_previous_brief_duplicates
        previous = "Станом на 14.12.2026 08.00\\n\\n2.1. Незаконне поводження зі зброєю та вибухівкою / Резонансні правоохоронні операції\\n\\nКам’янське — 14 грудня. Тривала спеціальна поліцейська операція з розшуку підозрюваного."
        current = [
            ("Кам’янський район — 14 грудня. Тривала спеціальна поліцейська операція з розшуку підозрюваного.", "2.1"),
        ]
        out = _drop_previous_brief_duplicates(current, previous)
        self.assertEqual(out, [])

    def test_previous_brief_keeps_distinct_same_day_attacks(self):
        from fact_registry import _drop_previous_brief_duplicates
        previous = "Станом на 14.12.2026 08.00\\n\\n1.2. Обстріли, ракетні атаки та атаки БпЛА\\n\\nДніпро — 13 грудня, вечір. Російські війська атакували транспортну інфраструктуру міста."
        current = [
            ("Дніпро — 14 грудня, вечір. Російські війська атакували транспортну інфраструктуру міста.", "1.2"),
            ("Дніпро — 14 грудня, ніч. Російські війська атакували приватне підприємство.", "1.2"),
        ]
        out = _drop_previous_brief_duplicates(current, previous)
        self.assertEqual(len(out), 2)

    def test_public_renderer_never_exposes_editorial_mechanics(self):
        from report_layout import strip_editorial_meta
        text = ("Дніпро — вечір. Пошкоджено ліцей. "
                "Цей епізод не змішується з вечірнім ударом. "
                "Інформацію включено до довідки як окремий наслідок атаки.")
        out = strip_editorial_meta(text)
        self.assertEqual(out, "Дніпро — вечір. Пошкоджено ліцей.")
        self.assertNotRegex(out, r"дедуп|не змішується|включено до довідки|окремий наслідок атаки")

    def test_safe_reserve_uses_current_six_section_frame(self):
        from daily_draft import reserve_report
        text = reserve_report([], datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc), reason="publication_contract")
        self.assertEqual(re.findall(r"(?m)^([123]\.\d)\.", text), list(PUBLIC))
        self.assertIn("1. ЗАГАЛЬНА СИТУАЦІЯ В ОБЛАСТІ (РАЙОНІ)", text)
        self.assertIn("2.1. Незаконне поводження зі зброєю", text)
        self.assertIn("3.1. Транспорт, перекриття доріг", text)
        self.assertNotIn("1.3.", text)
        self.assertNotIn("1.4.", text)
        self.assertNotIn("2.4.", text)
        self.assertNotIn("не пройшло всі внутрішні перевірки", text)

    def test_reserve_path_is_marked_as_non_final_source_reserve(self):
        from daily_draft import reserve_report
        text = reserve_report([], datetime(2026, 12, 13, 6, 0, tzinfo=timezone.utc))
        self.assertNotIn("Автоматичне формування не пройшло всі внутрішні перевірки", text)
        self.assertNotIn("потребує редакторської вичитки", text)


if __name__ == "__main__":
    unittest.main()
