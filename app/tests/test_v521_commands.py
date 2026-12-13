"""اختبارات 5.2.1: أوامر الشات المتسامحة، والمكتبات الناقصة."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, arabic, commands, deps, executor, main, turn  # noqa: E402


class NormalizeTests(unittest.TestCase):
    def test_shadda_and_diacritics_do_not_matter(self):
        for form in ("حدث", "حدّث", "حَدِّث", "حَدَّث", "حدـث"):
            self.assertEqual(arabic.normalize(form), "حدث", form)

    def test_hamza_alef_forms_are_equal(self):
        self.assertEqual(arabic.normalize("أدوات"), arabic.normalize("ادوات"))
        self.assertEqual(arabic.normalize("إعداد"), arabic.normalize("اعداد"))
        self.assertEqual(arabic.normalize("آخر"), arabic.normalize("اخر"))

    def test_ya_and_taa_marbuta(self):
        self.assertEqual(arabic.normalize("خليه"), arabic.normalize("خليّة"))
        self.assertEqual(arabic.normalize("مصطفي"), arabic.normalize("مصطفى"))

    def test_clean_drops_edge_punctuation_and_spaces(self):
        self.assertEqual(arabic.clean("  حدث.  "), "حدث")
        self.assertEqual(arabic.clean("حدث؟"), "حدث")


class CommandPlanTests(unittest.TestCase):
    def test_every_update_spelling_gets_the_manual_answer(self):
        """5.11a: «حدّث» مبقاش بيوجّه لأداة مقفولة — بيرد بكلام بس."""
        for text in ("حدث", "حدّث", "حدث نيكسورا", "تحديث", "update", "UPDATE", "حدث."):
            plan = commands.plan_for(text)
            self.assertIsNotNone(plan, text)
            self.assertEqual(plan["actions"], [], text)
            self.assertIn("يدوي", plan["say"], text)

    def test_update_with_a_link_or_a_file_name_never_reaches_a_tool(self):
        for text in (
            "حدّث https://Drive.google.com/file/d/1AbC/view?usp=sharing",
            "حدث nexora-v5.3.zip",
        ):
            plan = commands.plan_for(text)
            self.assertEqual(plan["actions"], [], text)
            self.assertIn("يدوي", plan["say"], text)

    def test_voice_commands_both_spellings(self):
        self.assertEqual(
            commands.plan_for("غيّر الصوت لراجل")["actions"][0],
            {"tool": "set_italian_voice", "args": {"voice": "male"}},
        )
        self.assertEqual(
            commands.plan_for("خليه بنت")["actions"][0],
            {"tool": "set_italian_voice", "args": {"voice": "female"}},
        )

    def test_repeat_words(self):
        self.assertEqual(commands.plan_for("كرر تاني")["actions"][0]["tool"], "speak_italian")

    def test_install_words_print_the_command_instead_of_installing(self):
        plan = commands.plan_for("سطّب الناقص")
        self.assertEqual(plan["actions"], [])
        self.assertIn("pip install -r requirements.txt", plan["say"])

    def test_ordinary_sentences_are_left_to_the_model(self):
        for text in ("عايز أحدث الفيديو", "اعمل لي بحث", "علّمني كلمة إيطالي", ""):
            self.assertIsNone(commands.plan_for(text), text)

    def test_update_is_manual_only(self):
        """5.11a: مفيش تحديث من جوه البرنامج، ومفيش أداة مقفولة بتتنادى."""
        plan = commands.plan_for("حدث https://example.com/nexora.zip")
        self.assertEqual(executor.needs_approval(plan), [])
        say, results = executor.run_plan(plan, confirm=lambda _m: "n")
        self.assertEqual(results, [])
        self.assertIn("يدوي", say)

    def test_no_local_command_points_at_a_closed_tool(self):
        """كل خطة محلية لازم تكون أداة موجودة فعلًا في السجل."""
        for text in (
            "حدث", "تحديث", "update", "اسأل سارة إزاي حالك", "اقرا pdf book.pdf",
            "سطّب الناقص", "كرر تاني", "غيّر الصوت لراجل", "دروسي",
            "اتعلم: قوللي النتيجة الأول", "الأصوات", "صرف andare",
            "احفظ كلمة ciao يعني أهلاً", "معنى كلمة grazie", "ترجم صباح الخير",
        ):
            plan = commands.plan_for(text)
            if plan is None:
                continue
            for act in plan["actions"]:
                self.assertIn(act["tool"], actions.TOOLS, f"{text} -> {act['tool']}")

    def test_the_update_tool_is_not_in_the_registry(self):
        from nexora import actions

        self.assertNotIn("update_nexora", actions.TOOLS)
        self.assertIn("⛔", executor.describe_action("update_nexora", {}))


class FakeRouter:
    def __init__(self):
        self.asked = []
        self.remembered = []

    def ask(self, text, **kwargs):
        self.asked.append(text)
        return '{"say": "رد الموديل", "actions": []}', {"say": "رد الموديل", "actions": []}

    def remember(self, raw, role_id=None):
        self.remembered.append(raw)


class TurnLocalCommandTests(unittest.TestCase):
    def test_a_known_command_never_reaches_the_model(self):
        router = FakeRouter()
        seen = []

        def execute(plan):
            seen.append(plan)
            return {"say": "تمام", "results": ["ok"]}

        outcome = turn.run_turn(router, "حدث", execute)
        self.assertEqual(router.asked, [])
        self.assertEqual(seen[0]["actions"], [])
        self.assertEqual(outcome["say"], "تمام")

    def test_a_normal_message_still_goes_to_the_model(self):
        router = FakeRouter()
        turn.run_turn(router, "اعمل لي بحث عن القهوة", lambda plan: {"say": "", "results": []})
        self.assertEqual(router.asked, ["اعمل لي بحث عن القهوة"])


class DepsTests(unittest.TestCase):
    MODULES = (("totally_missing_mod_x", "pkg-x", "الصوت"), ("json", "never", "حاجة متسطّبة"))

    def test_missing_lists_only_what_is_missing(self):
        gaps = deps.missing(self.MODULES)
        self.assertEqual([package for _m, package, _p in gaps], ["pkg-x"])

    def test_message_names_the_package_and_the_command(self):
        note = deps.message(self.MODULES)
        self.assertIn("pkg-x", note)
        self.assertIn("pip install -r requirements.txt", note)
        self.assertNotIn("أسطّبهم", note)
        self.assertEqual(deps.message((("json", "never", "حاجة"),)), "")

    def test_there_is_no_installer_in_the_module(self):
        """5.11a: التسطيب اتشال من الكود، مش بس من الشات."""
        self.assertFalse(hasattr(deps, "install"))
        self.assertFalse(hasattr(deps, "_run"))
        self.assertFalse(hasattr(deps, "_tail"))

    def test_preview_lists_the_packages_and_the_command(self):
        text = deps.describe(self.MODULES)
        self.assertIn("pkg-x", text)
        self.assertIn("requirements.txt", text)
        self.assertIn("pip install -r requirements.txt", text)
        self.assertNotIn("هيسطّب", text)

    def test_installing_libraries_is_disabled(self):
        """5.11: مفيش تسطيب مكتبات من جوه البرنامج."""
        plan = {"say": "", "actions": [{"tool": "install_requirements", "args": {}}]}
        self.assertEqual(executor.needs_approval(plan), [])
        self.assertIn("مش جاهزة", executor.precheck("install_requirements", {}))


class CliWordTests(unittest.TestCase):
    def test_cli_words_are_forgiving(self):
        self.assertTrue(main._said("ادوات", {"أدوات"}))
        self.assertTrue(main._said("المزوّدين", main.PROVIDER_WORDS))
        self.assertTrue(main._said("الموظفين", main.ROLE_WORDS))
        self.assertFalse(main._said("حدث", main.ROLE_WORDS))


if __name__ == "__main__":
    unittest.main()
