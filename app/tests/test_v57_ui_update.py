"""اختبارات 5.7: مصدر التحديث الثابت، الرد الظاهر في الفقاعة، المهلات، والأصوات."""
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, commands, executor, profile, speak, webui  # noqa: E402
from nexora import config as config_mod  # noqa: E402

PROJECT = Path(__file__).resolve().parent.parent


def make_zip(path, version=None):
    version = version or updater.current_version()
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("nexora/nexora/__init__.py", f'__version__ = "{version}"\n')
        z.writestr("nexora/nexora/main.py", "# new main\n")
        z.writestr("nexora/nexora/actions.py", "# new actions\n")
        z.writestr("nexora/requirements.txt", "openai\n")
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.env = self.base / ".env"
        self.env.write_text(
            "GEMINI_API_KEY=g\nNEXORA_ALLOW_INSTALL=on\n"
            "NEXORA_UPDATE_URL=https://drive.usercontent.google.com/download"
            "?id=182oRPs48mdqyVRhqR3QKZxDB6X1pnKX5&export=download\n",
            encoding="utf-8",
        )
        # البروفايل القياسي قبل بناء الإعدادات: اللينك بيتقرا وقت البناء.
        self._old_profile = profile.PROFILE
        profile.PROFILE = profile.STANDARD
        self.cfg = config_mod.Config(env_path=self.env, state_path=self.base / "state.json")
        self._old_sandbox = actions.SANDBOX_DIR
        actions.SANDBOX_DIR = self.base / "nexora_files"
        actions.SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
        actions.configure(self.cfg)

    def tearDown(self):
        actions.SANDBOX_DIR = self._old_sandbox
        profile.PROFILE = self._old_profile
        self.tmp.cleanup()


# ---------------------------------------------------------------- المصدر الثابت
class ReplyVisibilityTests(Base):
    def make_session(self):
        cfg = self.cfg
        session = webui.Session.__new__(webui.Session)
        session.config = cfg
        session.lock = __import__("threading").RLock()
        session.messages = []
        session.stage = ""
        session.pending = None
        session._event = None
        session.busy = False
        session.version = 0
        session.role_id = ""
        session.ts = 0

        def add(role, text, results=None, audio=None, error=False):
            session.messages.append(
                {"role": role, "text": text, "results": results or [],
                 "audio": audio or [], "error": error}
            )

        session.add = add
        return session

    def test_tool_output_is_the_visible_reply_not_a_toggle(self):
        session = self.make_session()
        plan = {"say": "", "actions": [{"tool": "list_timers", "args": {}}]}
        session._step(plan)
        added = session.messages[-1]
        self.assertIn("منبّه", added["text"])
        # التفاصيل فيها اسم الأداة والوقت، مش نص الرد نفسه
        self.assertTrue(added["results"])
        self.assertIn("list_timers", added["results"][0])
        self.assertIn("ثانية", added["results"][0])
        self.assertTrue(added["results"][0].startswith("[1] list_timers("))

    def test_a_model_reply_stays_visible_and_details_hold_the_tool(self):
        session = self.make_session()
        plan = {"say": "تمام، عملت اللي طلبت.", "actions": [{"tool": "list_timers", "args": {}}]}
        session._step(plan)
        added = session.messages[-1]
        self.assertEqual(added["text"], "تمام، عملت اللي طلبت.")
        self.assertIn("list_timers", added["results"][0])

    def test_an_empty_turn_gets_an_honest_line(self):
        session = self.make_session()
        session._step({"say": "", "actions": []})
        self.assertTrue(session.messages[-1]["text"])

    def test_the_ui_renders_text_outside_the_details_block(self):
        """5.9a: الرد نصه في الفقاعة على طول، والتشخيص مقفول دايمًا."""
        js = (PROJECT / "nexora" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("if (message.text)", js)
        self.assertLess(js.index("if (message.text)"), js.index('className = "results"'))
        # مفيش أي مسار بيفتح التفاصيل لوحده (جواها مسارات ومخرجات أدوات).
        self.assertNotIn("details.open = true", js)


# ---------------------------------------------------------------- المهلات
class TimeoutTests(unittest.TestCase):
    def test_the_model_client_has_an_explicit_timeout(self):
        from nexora import providers

        self.assertGreater(providers.MODEL_TIMEOUT, 10)
        source = (PROJECT / "nexora" / "providers.py").read_text(encoding="utf-8")
        self.assertIn('"timeout": MODEL_TIMEOUT', source)
        self.assertIn('"max_retries": 0', source)

    def test_a_hung_speech_call_times_out_with_an_arabic_reason(self):
        async def never_returns():
            import asyncio

            await asyncio.sleep(30)

        started = time.time()
        with self.assertRaises(TimeoutError) as caught:
            speak._run_async(never_returns(), timeout=0.2)
        self.assertLess(time.time() - started, 5)
        self.assertIn("ثانية", str(caught.exception))

    def test_the_edge_call_uses_the_timeout(self):
        source = (PROJECT / "nexora" / "speak.py").read_text(encoding="utf-8")
        self.assertIn("EDGE_TIMEOUT", source)
        self.assertIn("timeout=EDGE_TIMEOUT", source)

    def test_the_chat_shows_a_running_clock_while_busy(self):
        js = (PROJECT / "nexora" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("startTicker", js)
        self.assertIn(" · \" + seconds + \" ث", js)


# ---------------------------------------------------------------- التمرير
class ScrollTests(unittest.TestCase):
    def setUp(self):
        self.js = (PROJECT / "nexora" / "web" / "app.js").read_text(encoding="utf-8")
        self.css = (PROJECT / "nexora" / "web" / "app.css").read_text(encoding="utf-8")
        self.html = (PROJECT / "nexora" / "web" / "index.html").read_text(encoding="utf-8")

    def test_the_list_is_renderered_incrementally(self):
        self.assertIn("function syncList", self.js)
        self.assertIn("data-key", self.js)
        self.assertNotIn('box.textContent = ""', self.js)

    def test_it_only_follows_when_he_is_near_the_bottom(self):
        self.assertIn("distanceFromBottom", self.js)
        self.assertIn("nearBottom", self.js)
        self.assertIn("NEAR_PX", self.js)

    def test_a_new_message_pill_exists_and_jumps_down(self):
        self.assertIn('id="new-pill"', self.html)
        self.assertIn("new-pill", self.css)
        self.assertIn("showPill", self.js)
        self.assertIn("scrollToBottom(\"smooth\")", self.js)

    def test_first_render_jumps_without_animation(self):
        self.assertIn('scrollToBottom("instant")', self.js)

    def test_the_messages_list_is_the_only_scroller(self):
        import re as _re

        match = _re.search(r"\nbody \{([^}]*)\}", self.css)
        self.assertIsNotNone(match)
        self.assertIn("overflow: hidden", match.group(1))
        block = self.css.split(".messages {")[1].split("}")[0]
        self.assertIn("overflow-y: auto", block)
        self.assertIn("min-height: 0", block)
        self.assertIn("overscroll-behavior: contain", block)


# ---------------------------------------------------------------- الأصوات
class VoiceTests(Base):
    FAKE = [
        {"id": "it-IT-ElsaNeural", "locale": "it-IT", "gender": "Female"},
        {"id": "it-IT-IsabellaNeural", "locale": "it-IT", "gender": "Female"},
        {"id": "it-IT-DiegoNeural", "locale": "it-IT", "gender": "Male"},
        {"id": "it-IT-GianniNeural", "locale": "it-IT", "gender": "Male"},
    ]

    def setUp(self):
        super().setUp()
        self._old_cache = speak.cache_path
        speak.cache_path = lambda: self.base / "nexora_files" / "voices-it.json"
        self._old_fetch = speak._fetch_italian_voices
        speak._fetch_italian_voices = lambda timeout=None: [dict(v) for v in self.FAKE]
        self._old_voices = dict(speak.italian_voices.__globals__) if False else None

    def tearDown(self):
        speak.cache_path = self._old_cache
        speak._fetch_italian_voices = self._old_fetch
        super().tearDown()

    def test_the_list_comes_from_the_engine_and_is_cached(self):
        rows = speak.italian_voices(refresh=True)
        self.assertEqual([row["id"] for row in rows], [v["id"] for v in self.FAKE])
        cache = self.base / "nexora_files" / "voices-it.json"
        self.assertTrue(cache.is_file())
        # من غير نت: الكاش بيشتغل
        speak._fetch_italian_voices = lambda timeout=None: (_ for _ in ()).throw(RuntimeError("offline"))
        again = speak.italian_voices(refresh=False)
        self.assertEqual([row["id"] for row in again], [v["id"] for v in self.FAKE])

    def test_the_list_command_names_every_voice(self):
        out = actions.list_italian_voices()
        for item in self.FAKE:
            short = item["id"].replace("it-IT-", "").replace("Neural", "")
            self.assertIn(short, out)
        self.assertIn("جرب الصوت", out)

    def test_trying_a_voice_speaks_a_real_sentence_without_saving_it(self):
        spoken = {}
        old_synth = speak.synthesize
        old_play = speak.play_file

        def fake_synth(text, voice="female", out_dir=None, **kw):
            spoken["text"] = text
            spoken["voice"] = voice
            path = self.base / "clip.mp3"
            path.write_bytes(b"ID3")
            return path, "edge", ""

        speak.synthesize = fake_synth
        speak.play_file = lambda path: True
        try:
            out = actions.try_italian_voice("2")
        finally:
            speak.synthesize = old_synth
            speak.play_file = old_play
        self.assertEqual(spoken["voice"], "it-IT-IsabellaNeural")
        self.assertIn("Buongiorno", spoken["text"])
        self.assertGreater(len(spoken["text"].split()), 10)
        self.assertIn("عيّنة", out)
        self.assertEqual(actions._CONFIG.it_voice, speak.DEFAULT_VOICE_ID)

    def test_choosing_a_voice_saves_it_and_survives_a_restart(self):
        old_synth = speak.synthesize
        old_play = speak.play_file
        clip = self.base / "c.mp3"
        clip.write_bytes(b"ID3")
        speak.synthesize = lambda text, voice="female", out_dir=None, **kw: (clip, "edge", "")
        speak.play_file = lambda path: True
        try:
            out = actions.set_italian_voice("3")
        finally:
            speak.synthesize = old_synth
            speak.play_file = old_play
        self.assertIn("it-IT-DiegoNeural", out)
        self.assertEqual(actions._CONFIG.it_voice, "it-IT-DiegoNeural")
        # إعادة تشغيل: نفس الملف بيتقرا تاني
        again = config_mod.Config(env_path=self.env, state_path=self.base / "state.json")
        self.assertEqual(again.it_voice, "it-IT-DiegoNeural")

    def test_the_voice_commands(self):
        self.assertEqual(commands.plan_for("الأصوات")["actions"][0]["tool"],
                         "list_italian_voices")
        self.assertEqual(commands.plan_for("جرب الصوت 2")["actions"][0]["args"],
                         {"choice": "2"})
        self.assertEqual(commands.plan_for("اختار الصوت 3")["actions"][0]["args"],
                         {"voice": "3"})

    def test_a_bad_choice_is_an_arabic_line(self):
        out = actions.try_italian_voice("99")
        self.assertIn("مفيش صوت", out)


class RegistryTests(unittest.TestCase):
    def test_the_new_tools_exist(self):
        for name in ("list_italian_voices", "try_italian_voice"):
            self.assertIn(name, actions.TOOLS)
            self.assertTrue(actions.TOOLS[name]["safe"])
        self.assertEqual(len(actions.TOOLS), 27)

    def test_the_prompt_knows_the_voice_tools(self):
        from nexora import brain

        prompt = brain.build_system_prompt("انت موظف الإيطالي.")
        for name in ("list_italian_voices", "try_italian_voice"):
            self.assertIn(name, prompt)


if __name__ == "__main__":
    unittest.main()
