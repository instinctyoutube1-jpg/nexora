"""اختبارات 5.5: دروس نيكسورا (nexora-lessons.md) — الحفظ، الحد، والدمج."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, brain, commands, lessons, profile  # noqa: E402
from nexora import config as config_mod  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.file = self.base / lessons.FILE_NAME
        self.cfg = config_mod.Config(
            env_path=self.base / ".env", state_path=self.base / "state.json"
        )
        self._old_profile = profile.PROFILE
        profile.PROFILE = profile.STANDARD
        self._old_sandbox = actions.SANDBOX_DIR
        actions.SANDBOX_DIR = self.base / "nexora_files"
        actions.SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
        actions.configure(self.cfg)

    def tearDown(self):
        actions.SANDBOX_DIR = self._old_sandbox
        profile.PROFILE = self._old_profile
        self.tmp.cleanup()


class AddTests(Base):
    def test_a_lesson_is_one_dated_line(self):
        result = lessons.add("قوللي النتيجة الأول قبل ما تنفّذ", path=self.file, when="2026-12-10")
        self.assertTrue(result["ok"])
        self.assertIn("قوللي النتيجة الأول", result["message"])
        text = self.file.read_text(encoding="utf-8")
        self.assertIn("- 2026-12-10: قوللي النتيجة الأول قبل ما تنفّذ", text)
        self.assertEqual(len(lessons.load(self.file)), 1)

    def test_the_confirmation_names_what_was_saved(self):
        result = lessons.add("استخدم الفصحى في الإيميلات", path=self.file)
        self.assertIn("استخدم الفصحى في الإيميلات", result["message"])
        self.assertIn("✅", result["message"])

    def test_an_exact_duplicate_updates_the_date_not_the_count(self):
        lessons.add("متستخدمش اللهجة في الشغل", path=self.file, when="2026-01-01")
        result = lessons.add("متستخدمش اللهجة في الشغل", path=self.file, when="2026-12-10")
        entries = lessons.load(self.file)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["date"], "2026-12-10")
        self.assertIn("حدّثت تاريخه", result["message"])

    def test_empty_lesson_is_refused(self):
        result = lessons.add("   ", path=self.file)
        self.assertFalse(result["ok"])
        self.assertFalse(self.file.exists())

    def test_the_file_is_human_readable(self):
        lessons.add("اختصر الردود", path=self.file)
        text = self.file.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# دروس نيكسورا"))
        self.assertIn("- ", text)


class CapTests(Base):
    def test_it_keeps_the_newest_sixty_and_says_what_it_dropped(self):
        for index in range(lessons.MAX_LINES):
            lessons.add(f"درس رقم {index}", path=self.file, when="2026-01-01")
        self.assertEqual(len(lessons.load(self.file)), 60)
        result = lessons.add("درس جديد", path=self.file, when="2026-12-10")
        entries = lessons.load(self.file)
        self.assertEqual(len(entries), lessons.MAX_LINES)
        self.assertEqual(entries[-1]["text"], "درس جديد")
        self.assertEqual(result["dropped"], 1)
        self.assertIn("شلت 1 درس", result["message"])
        self.assertNotIn("درس رقم 0", [entry["text"] for entry in entries])

    def test_the_cap_constant_is_sixty(self):
        self.assertEqual(lessons.MAX_LINES, 60)


class BlockTests(Base):
    def test_lessons_are_loaded_into_every_prompt_above_the_role(self):
        old = lessons.BASE_DIR
        lessons.BASE_DIR = self.base
        try:
            lessons.add("متبدأش ردك بـ«تمام»", path=self.file)
            prompt = brain.build_system_prompt("انت موظف الإيطالي: علّم القواعد.")
        finally:
            lessons.BASE_DIR = old
        self.assertIn("متبدأش ردك", prompt)
        self.assertLess(prompt.index("متبدأش ردك"), prompt.index("انت موظف الإيطالي"))

    def test_untrusted_text_is_stored_as_data_but_not_sent_to_the_model(self):
        marker = "UNTRUSTED_LESSON_MARKER"
        lessons.merge(f"- 2026-11-01: {marker}", path=self.file)
        self.assertIn(marker, lessons.show(self.file))
        self.assertNotIn(marker, lessons.block(self.file))
        self.assertEqual(lessons.block(self.file), "")

    def test_no_lessons_means_no_block(self):
        self.assertEqual(lessons.block(self.file), "")


class MergeTests(Base):
    def test_new_lines_are_added_and_nothing_of_his_is_deleted(self):
        lessons.add("درسي أنا", path=self.file, when="2026-11-01")
        incoming = "# دروس\n\n- 2026-12-01: درس سارة الأول\n- 2026-12-02: درس سارة التاني\n"
        result = lessons.merge(incoming, path=self.file)
        self.assertTrue(result["ok"])
        texts = [entry["text"] for entry in lessons.load(self.file)]
        self.assertIn("درسي أنا", texts)
        self.assertIn("درس سارة الأول", texts)
        self.assertIn("درس سارة التاني", texts)
        self.assertEqual(len(result["added"]), 2)

    def test_an_exact_duplicate_keeps_the_newest_date(self):
        lessons.add("نفس الدرس", path=self.file, when="2026-01-01")
        result = lessons.merge("- 2026-12-10: نفس الدرس\n", path=self.file)
        entries = lessons.load(self.file)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["date"], "2026-12-10")
        self.assertEqual(result["updated"], ["نفس الدرس"])

    def test_an_older_duplicate_does_not_overwrite_a_newer_local_date(self):
        lessons.add("نفس الدرس", path=self.file, when="2026-12-10")
        lessons.merge("- 2026-01-01: نفس الدرس\n", path=self.file)
        self.assertEqual(lessons.load(self.file)[0]["date"], "2026-12-10")

    def test_the_merge_respects_the_cap_and_says_so(self):
        for index in range(58):
            lessons.add(f"درسي {index}", path=self.file, when="2026-01-01")
        incoming = "\n".join(f"- 2026-12-10: جديد {index}" for index in range(5))
        result = lessons.merge(incoming, path=self.file)
        self.assertEqual(len(lessons.load(self.file)), 60)
        self.assertEqual(result["dropped"], 3)
        self.assertIn("الحد 60", result["message"])

    def test_an_empty_inbox_file_changes_nothing(self):
        lessons.add("درسي أنا", path=self.file)
        result = lessons.merge("# مفيش دروس\n", path=self.file)
        self.assertFalse(result["ok"])
        self.assertEqual(len(lessons.load(self.file)), 1)

    def test_the_preview_lists_the_new_lines_before_merging(self):
        lessons.add("درسي أنا", path=self.file)
        preview = lessons.preview_merge("- 2026-12-10: درس جديد\n- 2026-12-11: درسي أنا\n", self.file)
        self.assertIn("درس جديد", preview)
        self.assertIn("1 جديد", preview)
        self.assertIn("الحد 60", preview)


class CommandTests(Base):
    def test_learn_and_show_commands(self):
        plan = commands.plan_for("اتعلم: قوللي النتيجة الأول")
        self.assertEqual(plan["actions"][0]["tool"], "learn_lesson")
        self.assertEqual(plan["actions"][0]["args"]["text"], "قوللي النتيجة الأول")
        self.assertEqual(commands.plan_for("اتعلم")["actions"][0]["args"]["text"], "")
        self.assertEqual(commands.plan_for("دروسي")["actions"][0]["tool"], "show_lessons")
        self.assertEqual(commands.plan_for("اللي اتعلمته")["actions"][0]["tool"], "show_lessons")

    def test_show_lists_what_is_saved(self):
        old = lessons.BASE_DIR
        lessons.BASE_DIR = self.base
        try:
            actions.learn_lesson("اختصر الردود")
            out = actions.show_lessons()
        finally:
            lessons.BASE_DIR = old
        self.assertIn("اختصر الردود", out)
        self.assertIn("دروسي", out)


if __name__ == "__main__":
    unittest.main()
