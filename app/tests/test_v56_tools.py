"""اختبارات 5.6: التصريف، معنى/حفظ/مراجعة الكلمات، قراءة PDF، لقطة الشاشة، والمنبّهات."""
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, commands, conjugate, timers, vocab  # noqa: E402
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
        self._old_vocab = actions._VOCAB_BOOK
        actions._VOCAB_BOOK = None
        self._old_timers = actions._TIMER_MANAGER
        actions._TIMER_MANAGER = None
        actions.configure(self.cfg)

    def tearDown(self):
        actions.SANDBOX_DIR = self._old_sandbox
        actions._VOCAB_BOOK = self._old_vocab
        actions._TIMER_MANAGER = self._old_timers
        self.tmp.cleanup()


# ---------------------------------------------------------------- التصريف
class ConjugateTests(unittest.TestCase):
    def forms(self, verb, tense):
        return conjugate.analyze(verb)["forms"][tense]

    def test_regular_are(self):
        self.assertEqual(
            self.forms("parlare", "presente"),
            ["parlo", "parli", "parla", "parliamo", "parlate", "parlano"],
        )
        self.assertEqual(
            self.forms("parlare", "passato_prossimo"),
            ["ho parlato", "hai parlato", "ha parlato", "abbiamo parlato",
             "avete parlato", "hanno parlato"],
        )
        self.assertEqual(
            self.forms("parlare", "imperfetto"),
            ["parlavo", "parlavi", "parlava", "parlavamo", "parlavate", "parlavano"],
        )
        self.assertEqual(
            self.forms("parlare", "futuro"),
            ["parlerò", "parlerai", "parlerà", "parleremo", "parlerete", "parleranno"],
        )
        self.assertEqual(
            self.forms("parlare", "condizionale"),
            ["parlerei", "parleresti", "parlerebbe", "parleremmo", "parlereste",
             "parlerebbero"],
        )
        self.assertEqual(
            self.forms("parlare", "congiuntivo_presente"),
            ["parli", "parli", "parli", "parliamo", "parliate", "parlino"],
        )
        self.assertEqual(
            self.forms("parlare", "congiuntivo_imperfetto"),
            ["parlassi", "parlassi", "parlasse", "parlassimo", "parlaste",
             "parlassero"],
        )
        self.assertEqual(
            self.forms("parlare", "imperativo"),
            {"tu": "parla", "lei": "parli", "noi": "parliamo", "voi": "parlate",
             "loro": "parlino"},
        )
        self.assertTrue(conjugate.analyze("parlare")["regular"])

    def test_regular_ere_and_ire(self):
        self.assertEqual(self.forms("prendere", "presente")[0], "prendo")
        self.assertEqual(self.forms("prendere", "imperfetto")[3], "prendevamo")
        self.assertEqual(self.forms("prendere", "futuro")[0], "prenderò")
        self.assertEqual(self.forms("dormire", "presente"),
                         ["dormo", "dormi", "dorme", "dormiamo", "dormite", "dormono"])
        self.assertEqual(self.forms("dormire", "congiuntivo_imperfetto")[0], "dormissi")

    def test_ire_isc_verbs(self):
        self.assertEqual(
            self.forms("capire", "presente"),
            ["capisco", "capisci", "capisce", "capiamo", "capite", "capiscono"],
        )
        self.assertEqual(self.forms("capire", "congiuntivo_presente")[0], "capisca")
        self.assertEqual(self.forms("capire", "imperativo")["tu"], "capisci")
        self.assertEqual(self.forms("capire", "imperfetto")[0], "capivo")

    def test_spelling_changes(self):
        self.assertEqual(self.forms("pagare", "presente")[1], "paghi")
        self.assertEqual(self.forms("pagare", "presente")[3], "paghiamo")
        self.assertEqual(self.forms("pagare", "futuro")[0], "pagherò")
        self.assertEqual(self.forms("pagare", "imperfetto")[0], "pagavo")
        self.assertEqual(self.forms("mangiare", "presente")[1], "mangi")
        self.assertEqual(self.forms("mangiare", "presente")[3], "mangiamo")
        self.assertEqual(self.forms("mangiare", "futuro")[0], "mangerò")
        self.assertEqual(self.forms("cercare", "congiuntivo_presente")[3], "cerchiamo")

    def test_essere_is_right_and_visible(self):
        info = conjugate.analyze("essere")
        self.assertEqual(info["aux"], "essere")
        self.assertEqual(
            info["forms"]["presente"],
            ["sono", "sei", "è", "siamo", "siete", "sono"],
        )
        self.assertEqual(
            info["forms"]["imperfetto"], ["ero", "eri", "era", "eravamo", "eravate", "erano"]
        )
        self.assertEqual(
            info["forms"]["congiuntivo_presente"],
            ["sia", "sia", "sia", "siamo", "siate", "siano"],
        )
        self.assertEqual(
            info["forms"]["congiuntivo_imperfetto"],
            ["fossi", "fossi", "fosse", "fossimo", "foste", "fossero"],
        )
        self.assertEqual(info["forms"]["imperativo"]["tu"], "sii")
        self.assertEqual(info["forms"]["passato_prossimo"][0], "sono stato/stata")
        text = conjugate.conjugate("essere")
        self.assertIn("المساعد: essere", text)
        self.assertIn("congiuntivo presente", text)
        self.assertIn("congiuntivo imperfetto", text)

    def test_avere(self):
        info = conjugate.analyze("avere")
        self.assertEqual(info["forms"]["presente"],
                         ["ho", "hai", "ha", "abbiamo", "avete", "hanno"])
        self.assertEqual(info["forms"]["congiuntivo_presente"][0], "abbia")
        self.assertEqual(info["forms"]["futuro"][0], "avrò")
        self.assertEqual(info["aux"], "avere")

    def test_andare_uses_essere_and_agrees(self):
        info = conjugate.analyze("andare")
        self.assertEqual(info["aux"], "essere")
        self.assertEqual(info["forms"]["passato_prossimo"][0], "sono andato/andata")
        self.assertEqual(info["forms"]["passato_prossimo"][3], "siamo andati")
        self.assertIn("presente", info["irregular"])
        self.assertIn("participio", conjugate.analyze("prendere")["irregular"])

    def test_common_irregulars(self):
        self.assertEqual(conjugate.analyze("fare")["forms"]["presente"][0], "faccio")
        self.assertEqual(conjugate.analyze("fare")["forms"]["imperfetto"][0], "facevo")
        self.assertEqual(conjugate.analyze("dire")["forms"]["presente"][0], "dico")
        self.assertEqual(conjugate.analyze("bere")["forms"]["imperfetto"][0], "bevevo")
        self.assertEqual(conjugate.analyze("dare")["forms"]["presente"][2], "dà")
        self.assertEqual(conjugate.analyze("stare")["forms"]["presente"][0], "sto")
        self.assertEqual(conjugate.analyze("uscire")["forms"]["presente"][0], "esco")
        self.assertEqual(conjugate.analyze("venire")["forms"]["futuro"][0], "verrò")
        self.assertEqual(conjugate.analyze("rimanere")["forms"]["congiuntivo_presente"][2],
                         "rimanga")
        self.assertEqual(conjugate.analyze("morire")["forms"]["imperativo"]["lei"], "muoia")
        self.assertEqual(conjugate.analyze("tradurre")["forms"]["congiuntivo_imperfetto"][0],
                         "traducessi")
        self.assertEqual(conjugate.analyze("proporre")["forms"]["congiuntivo_imperfetto"][0],
                         "proponessi")

    def test_modal_verbs_have_no_imperative(self):
        text = conjugate.conjugate("potere")
        self.assertIn("مالهاش أمر", text)
        self.assertIn("possa", text)

    def test_infinitive_is_required(self):
        text = conjugate.conjugate("parlo")
        self.assertIn("مش فعل في المصدر", text)
        self.assertIn("parlare", text)
        self.assertEqual(conjugate.conjugate(""), conjugate.conjugate(""))

    def test_output_has_every_tensed_section(self):
        text = conjugate.conjugate("parlare")
        for label in ("presente", "passato prossimo", "imperfetto", "futuro semplice",
                      "condizionale presente", "congiuntivo presente",
                      "congiuntivo imperfetto", "imperativo"):
            self.assertIn(label, text)

    def test_tool_is_registered_and_safe(self):
        self.assertTrue(actions.TOOLS["conjugate_verb"]["safe"])
        self.assertEqual(actions.conjugate_verb("andare"), conjugate.conjugate("andare"))


# ---------------------------------------------------------------- الكلمات
class WordTests(Base):
    def fake_model(self, answer):
        old = actions._ask_plain
        actions._ask_plain = lambda system, user: answer
        self.addCleanup(lambda: setattr(actions, "_ask_plain", old))

    def test_define_word_shows_meaning(self):
        self.fake_model("المعنى: شكرًا\nالنوع: تعبير\nمثال: Grazie mille! — شكرًا جزيلًا")
        out = actions.define_word("grazie")
        self.assertIn("grazie", out)
        self.assertIn("شكرًا", out)

    def test_define_word_without_model_says_so(self):
        self.fake_model(None)
        out = actions.define_word("grazie")
        self.assertIn("مقدرتش", out)
        self.assertIn("مفيش مزود", out)

    def test_save_word_with_translation(self):
        out = actions.save_word("ciao", "أهلاً")
        self.assertIn("ciao", out)
        self.assertIn("أهلاً", out)
        data = json.loads((actions.SANDBOX_DIR / "italian_vocab.json").read_text(encoding="utf-8"))
        self.assertEqual(data[0]["word"], "ciao")

    def test_save_word_looks_up_the_meaning_when_missing(self):
        self.fake_model("شكرًا")
        out = actions.save_word("grazie")
        self.assertIn("grazie", out)
        self.assertIn("شكرًا", out)

    def test_save_word_without_meaning_asks_for_it(self):
        self.fake_model(None)
        out = actions.save_word("grazie")
        self.assertIn("احفظ كلمة", out)
        self.assertFalse((actions.SANDBOX_DIR / "italian_vocab.json").exists())

    def test_review_asks_the_least_reviewed_first(self):
        book = vocab.VocabBook(actions.SANDBOX_DIR / "italian_vocab.json")
        book.add("uno", "واحد")
        book.add("due", "اتنين")
        book.words[0]["reviews"] = 3
        book._save()
        actions._VOCAB_BOOK = None
        out = actions.review_words(1)
        self.assertIn("due", out)
        self.assertNotIn("1. uno", out)

    def test_review_with_empty_book_is_a_clear_line(self):
        out = actions.review_words()
        self.assertIn("مفيش كلمات", out)

    def test_answers_marks_words_as_reviewed(self):
        book = vocab.VocabBook(actions.SANDBOX_DIR / "italian_vocab.json")
        book.add("uno", "واحد")
        book.review(1)
        book.answers()
        again = vocab.VocabBook(actions.SANDBOX_DIR / "italian_vocab.json")
        self.assertEqual(again.words[0]["reviews"], 1)

# ---------------------------------------------------------------- لقطة الشاشة
class ScreenshotTests(Base):
    def install_fake_pil(self, fail=False):
        module = types.ModuleType("PIL")

        class FakeImage:
            def save(self, path):
                Path(path).write_bytes(b"png")

        class FakeGrab:
            @staticmethod
            def grab():
                if fail:
                    raise RuntimeError("مفيش شاشة")
                return FakeImage()

        module.ImageGrab = FakeGrab
        saved = sys.modules.get("PIL")
        saved_grab = sys.modules.get("PIL.ImageGrab")
        sys.modules["PIL"] = module
        sys.modules["PIL.ImageGrab"] = module

        def restore():
            for name, value in (("PIL", saved), ("PIL.ImageGrab", saved_grab)):
                if value is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value

        self.addCleanup(restore)

    def test_it_saves_a_shot_inside_nexora_files(self):
        self.install_fake_pil()
        out = actions.screenshot()
        self.assertIn("اللقطة جاهزة", out)
        shots = list((actions.SANDBOX_DIR / "screenshots").glob("*.png"))
        self.assertEqual(len(shots), 1)

    def test_it_asks_first(self):
        self.assertFalse(actions.TOOLS["screenshot"]["safe"])
        from nexora import executor

        preview = executor.describe_action("screenshot", {})
        self.assertIn("لقطة شاشة", preview)

    def test_a_broken_grab_is_an_arabic_line(self):
        self.install_fake_pil(fail=True)
        out = actions.screenshot()
        self.assertIn("معرفتش آخد لقطة شاشة", out)

    def test_missing_pillow_says_install_it(self):
        saved = sys.modules.get("PIL")
        sys.modules["PIL"] = None
        try:
            out = actions.screenshot()
        finally:
            if saved is None:
                sys.modules.pop("PIL", None)
            else:
                sys.modules["PIL"] = saved
        self.assertIn("Pillow", out)


# ---------------------------------------------------------------- المنبّهات
class TimerTests(Base):
    def make(self, notify=None):
        self.beeps = []
        self.spoken = []
        path = self.base / "nexora_files" / "timers.json"
        manager = timers.TimerManager(
            notify_fn=notify or (lambda title, message: None),
            path=path,
            beep_fn=lambda: self.beeps.append(True),
            speak_fn=lambda text: self.spoken.append(text),
        )
        return manager, path

    def test_the_deadline_is_written_to_the_file(self):
        manager, path = self.make()
        tid, seconds = manager.set(1, "سلّم الواجب")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["timers"][0]["id"], tid)
        self.assertEqual(data["timers"][0]["message"], "سلّم الواجب")
        self.assertGreater(data["timers"][0]["fires_at"], time.time())
        manager.cancel(tid)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["timers"], [])

    def test_a_saved_timer_comes_back_after_a_restart(self):
        manager, path = self.make()
        tid, _ = manager.set(30, "اشرب مية")
        # إعادة تشغيل: مدير جديد على نفس الملف
        again, _ = self.make()
        self.assertEqual(again.list(), [])
        self.assertEqual(again.restore(), 1)
        rows = again.list()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], tid)
        self.assertGreater(rows[0]["remaining_seconds"], 1500)
        again.cancel_all()

    def test_a_missed_timer_fires_and_says_it_was_missed(self):
        calls = []
        manager, path = self.make(notify=lambda title, message: calls.append(message))
        path.parent.mkdir(parents=True, exist_ok=True)
        past = time.time() - 600
        path.write_text(
            json.dumps({"timers": [{"id": 4, "fires_at": past, "message": "فاتك الاجتماع"}]}),
            encoding="utf-8",
        )
        again, _ = self.make(notify=lambda title, message: calls.append(message))
        self.assertEqual(again.restore(), 1)
        for _ in range(40):
            if calls:
                break
            time.sleep(0.05)
        self.assertTrue(calls, "المنبّه الفايت بينبّه على طول")
        self.assertIn("فاتك الاجتماع", calls[0])
        self.assertIn("كان المفروض ينبّه", calls[0])
        self.assertTrue(self.beeps)
        self.assertTrue(self.spoken)

    def test_ids_do_not_collide_after_a_restart(self):
        manager, path = self.make()
        tid, _ = manager.set(30, "أول")
        again, _ = self.make()
        again.restore()
        new_id, _ = again.set(30, "تاني")
        self.assertNotEqual(new_id, tid)
        self.assertEqual(sorted(row["id"] for row in again.list()), sorted([tid, new_id]))
        again.cancel_all()

    def test_a_broken_file_does_not_break_startup(self):
        path = self.base / "nexora_files" / "timers.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{مش json", encoding="utf-8")
        manager = timers.TimerManager(path=path, beep_fn=lambda: None, speak_fn=lambda t: None)
        self.assertEqual(manager.list(), [])
        tid, _ = manager.set(1, "لسه شغال")
        self.assertEqual(manager.list()[0]["id"], tid)
        manager.cancel_all()

    def test_the_action_layer_uses_the_saved_file(self):
        actions.start_timers()
        message = actions.set_timer(2, "قوللي السلام")
        self.assertIn("محفوظ", message)
        self.assertTrue((actions.SANDBOX_DIR / "timers.json").is_file())
        self.assertIn("قوللي السلام", actions.list_timers())
        actions._TIMER_MANAGER.cancel_all()


# ---------------------------------------------------------------- الأوامر
class CommandTests(unittest.TestCase):
    def test_conjugate_command(self):
        plan = commands.plan_for("صرف andare")
        self.assertEqual(plan["actions"][0], {"tool": "conjugate_verb", "args": {"verb": "andare"}})
        plan = commands.plan_for("صرّف الفعل essere")
        self.assertEqual(plan["actions"][0]["args"]["verb"], "essere")

    def test_save_word_command(self):
        plan = commands.plan_for("احفظ كلمة ciao يعني أهلاً")
        self.assertEqual(plan["actions"][0]["args"], {"word": "ciao", "translation": "أهلاً"})
        plan = commands.plan_for("احفظ كلمة grazie")
        self.assertEqual(plan["actions"][0]["args"], {"word": "grazie", "translation": ""})

    def test_review_and_define_commands(self):
        self.assertEqual(commands.plan_for("راجع كلماتي")["actions"][0]["tool"], "review_words")
        self.assertEqual(
            commands.plan_for("معنى كلمة grazie")["actions"][0],
            {"tool": "define_word", "args": {"word": "grazie"}},
        )

    def test_pdf_command_gets_a_plain_refusal(self):
        """5.11a: قراءة PDF مقفولة، فالأمر بيرد كلام بس من غير أداة."""
        plan = commands.plan_for("اقرا PDF /tmp/book.pdf من صفحة 5")
        self.assertEqual(plan["actions"], [])
        self.assertIn("PDF", plan["say"])

    def test_ordinary_text_is_not_hijacked(self):
        self.assertIsNone(commands.plan_for("عايز أتعلم إيطالي من الأول"))


class ToolRegistryTests(unittest.TestCase):
    def test_new_tools_are_registered(self):
        for name in ("conjugate_verb", "define_word", "save_word", "review_words",
                     "screenshot"):
            self.assertIn(name, actions.TOOLS, name)
            self.assertTrue(actions.TOOLS[name]["desc"])
            self.assertIn("fn", actions.TOOLS[name])
        # 5.11: قراءة PDF بتلمس مسارات برّه فولدر البرنامج، فاتشالت.
        self.assertNotIn("read_pdf", actions.TOOLS)
        self.assertEqual(len(actions.TOOLS), 27)

    def test_the_prompt_knows_the_new_tools(self):
        from nexora import brain

        prompt = brain.build_system_prompt("انت موظف الإيطالي.")
        for name in ("conjugate_verb", "define_word", "save_word", "review_words",
                     "screenshot"):
            self.assertIn(name, prompt)
        self.assertNotIn("read_pdf", prompt)


if __name__ == "__main__":
    unittest.main()
