"""اختبارات 5.9a: محلّل صوت واحد (محلي الأول) + الواجهة (تشخيص مقفول، سايدبار RTL، متابعة وقت الشغل)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, config as config_mod, speak  # noqa: E402

PROJECT = Path(__file__).resolve().parent.parent


class LocalResolverTests(unittest.TestCase):
    """الأسماء بتتحلّ محليًا، وGiuseppe مش بيروح لصوت راجل تاني."""

    def setUp(self):
        self._cache = speak.cache_path
        # مفيش كاش صوت خالص: أي محاولة تروح للقايمة هتقع.
        speak.cache_path = lambda: Path("/nonexistent/voices-it.json")

    def tearDown(self):
        speak.cache_path = self._cache

    def test_giuseppe_is_giuseppe_not_diego(self):
        self.assertEqual(speak.voice_id("Giuseppe"), "it-IT-GiuseppeMultilingualNeural")
        self.assertEqual(speak.voice_id("جوزيبي"), "it-IT-GiuseppeMultilingualNeural")
        self.assertNotEqual(speak.voice_id("Giuseppe"), speak.VOICES["male"])

    def test_named_voices_resolve_without_touching_the_catalog(self):
        old = speak.italian_voices

        def boom(*args, **kwargs):
            raise AssertionError("مفيش نداء للقايمة في محلّ الحل المحلي")

        speak.italian_voices = boom
        try:
            self.assertEqual(speak.voice_id("Isabella"), "it-IT-IsabellaNeural")
            self.assertEqual(speak.voice_id("Elsa"), "it-IT-ElsaNeural")
            self.assertEqual(speak.voice_id("Diego"), "it-IT-DiegoNeural")
        finally:
            speak.italian_voices = old

    def test_an_explicit_id_is_never_labelled_as_the_default(self):
        label = speak.voice_label("it-IT-IsabellaNeural")
        self.assertIn("Isabella", label)
        self.assertNotIn("الافتراضي", label)
        found, default_label = speak.resolve_voice("")
        self.assertEqual(found, speak.DEFAULT_VOICE_ID)
        self.assertIn("الافتراضي", default_label)

    def test_gender_words_go_to_the_voice_of_that_gender(self):
        self.assertEqual(speak.voice_id("بنت"), speak.VOICES["female"])
        self.assertEqual(speak.voice_id("راجل"), speak.VOICES["male"])
        self.assertEqual(speak.voice_id("female"), speak.VOICES["female"])

    def test_an_unknown_voice_stays_unknown(self):
        self.assertEqual(speak.voice_id("أزرق"), "")
        self.assertEqual(speak.normalize_voice("أزرق"), "")


class CatalogGatingTests(unittest.TestCase):
    """Elsa بتتقبل بس لو هي فعلاً في القايمة اللي عندنا."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self.tmp.name) / "voices-it.json"
        self._cache = speak.cache_path
        speak.cache_path = lambda: self.cache

    def tearDown(self):
        speak.cache_path = self._cache
        self.tmp.cleanup()

    def write(self, ids):
        self.cache.write_text(
            json.dumps({"version": 1, "voices": [{"id": item} for item in ids]}),
            encoding="utf-8",
        )

    def test_elsa_is_refused_when_the_catalog_has_no_elsa(self):
        self.write([
            "it-IT-GiuseppeMultilingualNeural",
            "it-IT-IsabellaNeural",
            "it-IT-DiegoNeural",
        ])
        self.assertEqual(speak.voice_id("Elsa"), "")
        self.assertEqual(speak.voice_id("Giuseppe"), "it-IT-GiuseppeMultilingualNeural")

    def test_elsa_is_accepted_when_the_catalog_has_it(self):
        self.write(["it-IT-ElsaNeural", "it-IT-DiegoNeural"])
        self.assertEqual(speak.voice_id("Elsa"), "it-IT-ElsaNeural")


class VoiceSettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.env = self.base / ".env"
        self.env.write_text("GEMINI_API_KEY=g\n", encoding="utf-8")
        self._old_config = getattr(actions, "_CONFIG", None)
        self._old_cache = speak.cache_path
        speak.cache_path = lambda: self.base / "voices-it.json"
        self.cfg = config_mod.Config(env_path=self.env, state_path=self.base / "state.json")
        actions.configure(self.cfg)

    def tearDown(self):
        actions._CONFIG = self._old_config
        speak.cache_path = self._old_cache
        self.tmp.cleanup()

    def test_a_named_voice_is_saved_as_its_own_id_and_survives_a_restart(self):
        self.cfg.set_it_voice("جوزيبي")
        again = config_mod.Config(env_path=self.env, state_path=self.base / "state.json")
        self.assertEqual(again.it_voice, "it-IT-GiuseppeMultilingualNeural")

    def test_an_explicit_id_can_be_set_directly(self):
        self.cfg.set_it_voice("it-IT-IsabellaNeural")
        self.assertEqual(self.cfg.it_voice, "it-IT-IsabellaNeural")

    def test_the_tool_takes_giuseppe_by_name_and_keeps_giuseppe(self):
        """الاسم في الشات لازم يوصل لصوت Giuseppe نفسه، مش لصوت راجل تاني."""
        old_synth, old_play = speak.synthesize, speak.play_file
        speak.synthesize = lambda *a, **k: (self.base / "sample.mp3", "edge", "")
        speak.play_file = lambda path: True
        try:
            message = actions.set_italian_voice("جوزيبي")
        finally:
            speak.synthesize, speak.play_file = old_synth, old_play
        self.assertIn("تمام", message)
        self.assertIn("Giuseppe", message)
        self.assertNotIn("Diego", message)
        self.assertEqual(self.cfg.it_voice, "it-IT-GiuseppeMultilingualNeural")

    def test_an_unknown_voice_is_refused_and_nothing_changes(self):
        before = self.cfg.it_voice
        with self.assertRaises(ValueError):
            self.cfg.set_it_voice("أزرق")
        self.assertEqual(self.cfg.it_voice, before)


class ThreadUiTests(unittest.TestCase):
    """الواجهة: مفيش حاجة بتفتح لوحدها، والسايدبار بيتخبّى بره الشات في RTL."""

    def js(self):
        return (PROJECT / "nexora" / "web" / "app.js").read_text(encoding="utf-8")

    def css(self):
        return (PROJECT / "nexora" / "web" / "app.css").read_text(encoding="utf-8")

    def test_diagnostics_never_open_by_themselves(self):
        js = self.js()
        self.assertNotIn("details.open", js)

    def test_the_growth_observer_follows_without_smooth_while_busy(self):
        js = self.js()
        start = js.index("var growthObserver")
        block = js[start:js.index("listObserver", start)]
        self.assertIn('scrollToBottom(state && state.busy ? "instant" : "smooth")', block)

    def test_the_sidebar_hides_off_screen_right_in_rtl(self):
        css = self.css()
        self.assertIn('[dir="rtl"] .sidebar { transform: translateX(100%); }', css)
        self.assertIn(".app.nav-open .sidebar", css)

    def test_a_hidden_sidebar_takes_no_keyboard_focus(self):
        css = self.css()
        start = css.index("@media (max-width: 880px)")
        block = css[start:css.index("/* سكرول نضيف */")]
        self.assertIn("visibility: hidden", block)
        self.assertIn("visibility: visible", block)


if __name__ == "__main__":
    unittest.main()
