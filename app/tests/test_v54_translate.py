"""اختبارات 5.4: الترجمة الطبيعية (مش الحرفية) بين العربي والإيطالي."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, commands, executor, translate  # noqa: E402
from nexora import config as config_mod  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.cfg = config_mod.Config(
            env_path=self.base / ".env", state_path=self.base / "state.json"
        )
        self._old_sandbox = actions.SANDBOX_DIR
        actions.SANDBOX_DIR = self.base / "nexora_files"
        actions.SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
        actions.configure(self.cfg)

    def tearDown(self):
        actions.SANDBOX_DIR = self._old_sandbox
        self.tmp.cleanup()

    def fake(self, payload):
        """مترجم وهمي بيرجع الرد اللي عايزينه وبيسجّل الرسايل اللي اتبعتت."""
        calls = []

        def completer(messages, config):
            calls.append(messages)
            if isinstance(payload, Exception):
                raise payload
            return payload

        return completer, calls


class DetectTests(unittest.TestCase):
    def test_arabic_text(self):
        self.assertEqual(translate.detect("أهلاً بيك، إزاي حالك؟"), "ar")

    def test_italian_text(self):
        self.assertEqual(translate.detect("Buongiorno, come stai oggi?"), "it")

    def test_english_text(self):
        self.assertEqual(translate.detect("How are you today, my friend?"), "en")

    def test_defaults_go_arabic_to_italian_and_back(self):
        self.assertEqual(translate.target_for("عايز أتمرن النهاردة"), "it")
        self.assertEqual(translate.target_for("Vorrei allenarmi oggi"), "ar")
        self.assertEqual(translate.target_for("I would like to train today"), "ar")

    def test_explicit_target_wins(self):
        self.assertEqual(translate.target_for("عايز أتمرن", "en"), "en")
        self.assertEqual(translate.target_for("Vorrei allenarmi", "it"), "it")
        self.assertEqual(translate.target_for("Vorrei allenarmi", "عربي"), "ar")


class CommandTests(unittest.TestCase):
    def test_the_three_shapes_he_types(self):
        cases = {
            "ترجم: أهلاً إزاي حالك؟": ("أهلاً إزاي حالك؟", ""),
            "ترجم أهلاً إزاي حالك؟": ("أهلاً إزاي حالك؟", ""),
            "ترجم للإيطالي: عايز أتمرن النهاردة": ("عايز أتمرن النهاردة", "it"),
            "ترجم للعربي: Buongiorno, come stai?": ("Buongiorno, come stai?", "ar"),
            "ترجم للانجليزي: بحب القهوة": ("بحب القهوة", "en"),
            "ترجم للايطالي: بحب القهوة": ("بحب القهوة", "it"),
        }
        for text, (body, target) in cases.items():
            plan = commands.plan_for(text)
            self.assertIsNotNone(plan, text)
            action = plan["actions"][0]
            self.assertEqual(action["tool"], "translate_text", text)
            self.assertEqual(action["args"]["text"], body, text)
            self.assertEqual(action["args"]["target"], target, text)

    def test_bare_command_asks_for_the_sentence(self):
        plan = commands.plan_for("ترجم")
        self.assertEqual(plan["actions"][0]["args"]["text"], "")
        message = translate.run("", config=None)
        self.assertIn("اكتب الجملة", message)

    def test_translation_runs_without_a_confirmation(self):
        plan = commands.plan_for("ترجم: أهلاً")
        self.assertEqual(executor.needs_approval(plan), [])


class QualityTests(Base):
    def test_the_prompt_asks_for_the_natural_version_not_a_literal_one(self):
        completer, calls = self.fake('{"translation": "Buongiorno, come stai?", "note": "", "literal": ""}')
        translate.run("أهلاً إزاي حالك؟", config=self.cfg, completer=completer)
        system = calls[0][0]["content"]
        user = calls[0][1]["content"]
        self.assertIn("مش ترجمة كلمة بكلمة", system)
        self.assertIn("المعنى الطبيعي", system)
        self.assertIn("سطر واحد", system)
        self.assertIn("ممنوع شرح نحو", system)
        self.assertIn("إلى الإيطالي", user)
        self.assertIn("أهلاً إزاي حالك؟", user)

    def test_the_block_shows_the_translation_first_then_one_short_note(self):
        payload = json.dumps(
            {
                "translation": "Buongiorno, come stai?",
                "note": "«أهلاً» هنا تحية عامية، والمناسب في الإيطالي هو Buongiorno.",
                "literal": "",
            },
            ensure_ascii=False,
        )
        completer, _calls = self.fake(payload)
        out = translate.run("أهلاً إزاي حالك؟", config=self.cfg, completer=completer)
        lines = out.splitlines()
        self.assertEqual(lines[0], "«Buongiorno, come stai?»")
        self.assertTrue(lines[1].startswith("ملاحظة: "))
        self.assertFalse(any(line.startswith("حرفي:") for line in lines))
        # بلوك مختصر: مفيش دروس نحو ولا فقرات
        self.assertLessEqual(len([line for line in lines if line.strip()]), 3)

    def test_the_literal_version_shows_only_when_it_matters(self):
        payload = json.dumps(
            {
                "translation": "Mi dispiace, non posso.",
                "note": "الأصل فيه اعتذار، فالترجمة خدت نفس النبرة.",
                "literal": "Sono spiacente, io non potere.",
            },
            ensure_ascii=False,
        )
        completer, _calls = self.fake(payload)
        out = translate.run("معلش مش هقدر", config=self.cfg, completer=completer)
        self.assertIn("حرفي: Sono spiacente", out)

    def test_italian_output_offers_to_say_it_and_remembers_it(self):
        payload = json.dumps({"translation": "Vorrei un caffè, per favore.", "note": "", "literal": ""})
        completer, _calls = self.fake(payload)
        out = translate.run("عايز قهوة لو سمحت", config=self.cfg, completer=completer)
        self.assertIn("انطقها", out)
        self.assertEqual(translate.last(self.cfg), "Vorrei un caffè, per favore.")
        plan = commands.plan_for("انطقها")
        self.assertEqual(
            plan["actions"][0],
            {"tool": "speak_italian", "args": {"text": "Vorrei un caffè, per favore."}},
        )

    def test_arabic_output_does_not_offer_speaking(self):
        payload = json.dumps({"translation": "أهلاً، إزاي حالك؟", "note": "", "literal": ""})
        completer, _calls = self.fake(payload)
        out = translate.run("Buongiorno, come stai?", config=self.cfg, completer=completer)
        self.assertNotIn("انطقها", out)
        self.assertEqual(translate.last(self.cfg), "")


class FailureTests(Base):
    def test_a_provider_failure_is_said_plainly_with_no_invented_translation(self):
        completer, _calls = self.fake(RuntimeError("كل المزودين وقعوا: حد الاستخدام خلص"))
        out = translate.run("أهلاً إزاي حالك؟", config=self.cfg, completer=completer)
        self.assertIn("⛔", out)
        self.assertIn("حد الاستخدام خلص", out)
        self.assertIn("مش هخترع", out)
        self.assertNotIn("«", out)

    def test_an_empty_reply_is_a_failure_not_an_empty_quote(self):
        completer, _calls = self.fake("")
        out = translate.run("أهلاً", config=self.cfg, completer=completer)
        self.assertIn("⛔", out)
        self.assertNotIn("«»", out)

    def test_a_reply_without_a_translation_is_a_failure(self):
        completer, _calls = self.fake('{"translation": "", "note": "النص ناقص"}')
        out = translate.run("...", config=self.cfg, completer=completer)
        self.assertIn("⛔", out)
        self.assertIn("النص ناقص", out)

    def test_nothing_is_remembered_after_a_failure(self):
        completer, _calls = self.fake(RuntimeError("الشبكة واقعة"))
        translate.run("عايز قهوة", config=self.cfg, completer=completer)
        self.assertEqual(translate.last(self.cfg), "")


class ParseTests(unittest.TestCase):
    def test_json_inside_a_code_fence(self):
        result = translate.parse('```json\n{"translation": "Ciao", "note": "", "literal": ""}\n```')
        self.assertEqual(result["translation"], "Ciao")

    def test_json_with_chatter_around_it(self):
        result = translate.parse('تمام: {"translation": "Ciao", "note": "تحية", "literal": ""} خلاص')
        self.assertEqual(result["translation"], "Ciao")
        self.assertEqual(result["note"], "تحية")

    def test_plain_text_falls_back_to_the_first_line(self):
        result = translate.parse("Ciao, come stai?\n\nملاحظة زيادة")
        self.assertEqual(result["translation"], "Ciao, come stai?")

    def test_block_skips_an_identical_literal(self):
        block = translate.format_block(
            {"translation": "Ciao", "note": "", "literal": "Ciao"}, "it"
        )
        self.assertNotIn("حرفي:", block)


class ToolTests(Base):
    def test_the_tool_is_registered_and_safe(self):
        self.assertIn("translate_text", actions.TOOLS)
        self.assertTrue(actions.TOOLS["translate_text"]["safe"])
        self.assertEqual(len(actions.TOOLS), 27)

    def test_the_preview_names_the_direction(self):
        preview = executor.describe_action(
            "translate_text", {"text": "عايز أتمرن النهاردة", "target": ""}
        )
        self.assertIn("الإيطالي", preview)
        self.assertIn("عايز أتمرن النهاردة", preview)


if __name__ == "__main__":
    unittest.main()
