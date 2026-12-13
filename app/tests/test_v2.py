"""Tests for the v2 tools - everything that doesn't need an API key or network."""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, brief, telegram  # noqa: E402
from nexora import timers, vocab, webpage, executor  # noqa: E402


class TestVocab(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.book = vocab.VocabBook(Path(self.tmp.name) / "v.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_and_list(self):
        self.assertIn("اتحفظت", self.book.add("gatto", "قط"))
        self.book.add("ciao", "أهلا", "تحية")
        listing = self.book.list_words()
        self.assertIn("gatto", listing)
        self.assertIn("ciao", listing)

    def test_add_updates_existing(self):
        self.book.add("gatto", "قط")
        msg = self.book.add("gatto", "قطة")
        self.assertIn("حدّثتها", msg)
        self.assertEqual(len(self.book.words), 1)

    def test_persistence(self):
        self.book.add("grazie", "شكرًا")
        again = vocab.VocabBook(Path(self.tmp.name) / "v.json")
        self.assertEqual(again.words[0]["translation"], "شكرًا")

    def test_quiz_and_answers(self):
        for w, t in [("gatto", "قط"), ("cane", "كلب"), ("sole", "شمس")]:
            self.book.add(w, t)
        q = self.book.quiz(2)
        self.assertIn("اختبار", q)
        self.assertNotIn("= قط", q)  # answers must not leak in the quiz
        a = self.book.answers()
        self.assertIn("الإجابات", a)
        self.assertIn("=", a)
        self.assertIn("مفيش اختبار", self.book.answers())

    def test_empty_quiz(self):
        self.assertIn("ضيف", self.book.quiz(3))


class TestTimers(unittest.TestCase):
    def test_set_fire_and_list(self):
        fired = []
        mgr = timers.TimerManager(notify_fn=lambda t, m: fired.append((t, m)))
        tid, _ = mgr.set(0.001, "قوم اشرب مية")  # ~0.06s after clamp
        self.assertEqual(len(mgr.list()), 1)
        time.sleep(1.5)
        self.assertEqual(fired, [("⏰ نيكسورا", "قوم اشرب مية")])
        self.assertEqual(mgr.list(), [])

    def test_cancel(self):
        mgr = timers.TimerManager()
        tid, _ = mgr.set(10, "لاحقًا")
        self.assertTrue(mgr.cancel(tid))
        self.assertFalse(mgr.cancel(tid))
        self.assertFalse(mgr.cancel("مش-رقم"))

    def test_bad_minutes(self):
        mgr = timers.TimerManager()
        with self.assertRaises(ValueError):
            mgr.set("كتير", "x")
        with self.assertRaises(ValueError):
            mgr.set(-5, "x")


class TestWebpage(unittest.TestCase):
    def test_html_to_text(self):
        raw = """
        <html><head><title>صفحة تجربة</title><style>body{color:red}</style></head>
        <body><h1>عنوان كبير</h1><p>فقرة فيها <b>كلام</b> مهم.</p>
        <script>var x = 1;</script></body></html>
        """
        text = webpage.html_to_text(raw)
        self.assertIn("عنوان كبير", text)
        self.assertIn("كلام مهم", text)
        self.assertNotIn("var x", text)
        self.assertNotIn("<p>", text)

    def test_a_file_url_is_refused_before_any_fetch(self):
        """5.11a: مفيش قراءة ملفات من رابط. الرفض بيحصل قبل أي اتصال."""
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "page.html"
            p.write_text("<html><body><p>سري</p></body></html>", encoding="utf-8")

            class Exploding:
                def open(self, *a, **kw):
                    raise AssertionError("مفيش اتصال المفروض يحصل")

            with self.assertRaises(webpage.UnsafeUrl) as ctx:
                webpage.fetch_page_text(p.as_uri(), opener=Exploding())
            self.assertIn("مش صفحة ويب عامة", str(ctx.exception))


class TestBrief(unittest.TestCase):
    def test_build_with_fakes(self):
        text = brief.build_brief(
            "Cairo",
            fetch_weather_fn=lambda city: f"{city}: مشمس +25°C",
            fetch_news_fn=lambda n: ["خبر أول", "خبر تاني"],
        )
        self.assertIn("مشمس +25°C", text)
        self.assertIn("1. خبر أول", text)
        self.assertIn("2. خبر تاني", text)

    def test_failures_are_soft(self):
        def boom(_):
            raise RuntimeError("no network")

        text = brief.build_brief("Cairo", fetch_weather_fn=boom, fetch_news_fn=boom)
        self.assertIn("معرفتش", text)


class TestTelegramMultipart(unittest.TestCase):
    def test_encode(self):
        ct, body = telegram._encode_multipart(
            {"chat_id": "123", "caption": "لقطة"},
            {"photo": ("s.png", b"\x89PNG-data", "image/png")},
        )
        self.assertIn("multipart/form-data; boundary=", ct)
        self.assertIn(b'name="chat_id"', body)
        self.assertIn(b"123", body)
        self.assertIn(b'filename="s.png"', body)
        self.assertIn(b"\x89PNG-data", body)


class TestNewToolRegistry(unittest.TestCase):
    def test_all_v2_tools_registered(self):
        # 5.11: اللي فاضل من أدوات 2 مسجّل، والباقي اتشال من السجل.
        for name in [
            "set_timer", "list_timers", "cancel_timer", "summarize_page",
            "vocab_add", "vocab_list", "vocab_quiz", "vocab_answers",
            "vocab_drill", "morning_brief",
        ]:
            self.assertIn(name, actions.TOOLS)
        for name in [
            "preview_downloads_sort", "apply_downloads_sort",
            "screenshot_to_telegram", "pc_power", "watch_folder",
            "unwatch_folder", "list_watches", "backup_folder", "search_files",
            "explain_code_file",
        ]:
            self.assertNotIn(name, actions.TOOLS)

    def test_unsafe_tools_require_confirm(self):
        for name in ["vocab_add", "role_edit", "routing_edit", "screenshot"]:
            self.assertFalse(actions.TOOLS[name]["safe"], name)

if __name__ == "__main__":
    unittest.main()
