"""اختبارات 5.2 (١): الصوت الإيطالي — الأداة، الصوت المختار، البديل، وتليجرام والواجهة."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, brain, executor, roles, speak, telegram, webui  # noqa: E402
from nexora import config as config_mod  # noqa: E402

PROJECT = Path(__file__).resolve().parent.parent
NAME_RE = re.compile(r"^it-\d{8}-\d{6}-[a-z0-9-]+\.mp3$")


def fake_edge(log=None, fail=False):
    """محرّك edge-tts وهمي: بيكتب mp3 صغير ويسجل الصوت المستخدم."""

    def engine(text, voice, path):
        if fail:
            raise RuntimeError("edge-tts: connection reset by peer")
        if log is not None:
            log.append({"text": text, "voice": voice})
        Path(path).write_bytes(b"ID3" + str(text).encode("utf-8")[:40])

    return engine


def fake_gtts(log=None, fail=False):
    def engine(text, voice, path):
        if fail:
            raise RuntimeError("gTTS: 429 Too Many Requests")
        if log is not None:
            log.append({"text": text, "voice": voice, "engine": "gtts"})
        Path(path).write_bytes(b"ID3gtts" + str(text).encode("utf-8")[:40])

    return engine


class VoiceBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.env = self.base / ".env"
        self.env.write_text("GEMINI_API_KEY=g\n", encoding="utf-8")
        self.cfg = config_mod.Config(env_path=self.env, state_path=self.base / "state.json")
        self._old_sandbox = actions.SANDBOX_DIR
        actions.SANDBOX_DIR = self.base / "nexora_files"
        actions.SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
        # 5.4: الصوت بيتولد في فولدر مؤقت في النظام، فكل تست ليه فولدره
        self._old_root = speak.audio_root
        speak.audio_root = lambda: self.base / "temp-audio"
        self.played = []
        self._old_play = speak.play_file
        self._old_edge = speak.edge_tts_save
        self._old_gtts = speak.gtts_save
        self._old_ffmpeg = speak.ffmpeg_path
        speak.play_file = lambda path: self.played.append(Path(path)) or True
        speak.edge_tts_save = fake_edge()
        speak.gtts_save = fake_gtts()
        actions.configure(self.cfg)
        actions.audio_outbox()

    def tearDown(self):
        speak.audio_root = self._old_root
        speak.play_file = self._old_play
        speak.edge_tts_save = self._old_edge
        speak.gtts_save = self._old_gtts
        speak.ffmpeg_path = self._old_ffmpeg
        actions.SANDBOX_DIR = self._old_sandbox
        actions._ROUTER = None
        actions.audio_outbox()
        self.tmp.cleanup()

    def audio_files(self):
        folder = actions.audio_dir()
        return sorted(folder.glob("*.mp3")) if folder.is_dir() else []

    def path_from(self, message):
        match = re.search(r"الملف: (.+)", message)
        self.assertIsNotNone(match, message)
        return Path(match.group(1).strip())


class SpeakToolTests(VoiceBase):
    def test_writes_mp3_in_audio_folder_and_reports_path(self):
        message = actions.speak_italian("Buongiorno, come stai?")
        path = self.path_from(message)
        self.assertTrue(path.is_file())
        self.assertEqual(path.suffix, ".mp3")
        self.assertEqual(path.parent, actions.audio_dir())
        self.assertEqual(path.parent, speak.audio_root())
        self.assertIn("Buongiorno", message)
        self.assertEqual(self.played, [path])

    def test_filename_is_sanitised_from_the_text(self):
        message = actions.speak_italian('Ciao! ../..\\ che bello àèì 100% "ok" -- ')
        path = self.path_from(message)
        self.assertRegex(path.name, NAME_RE)
        self.assertNotIn("..", path.name)
        self.assertNotIn("/", path.name)
        self.assertNotIn("\\", path.name)
        self.assertEqual(path.parent, actions.audio_dir())

    def test_accented_words_become_readable_slug(self):
        message = actions.speak_italian("Perché è così?")
        self.assertIn("-perche-e-cosi", self.path_from(message).name)

    def test_the_default_voice_is_the_newest_generation_one(self):
        """5.9: الافتراضي بقى أحدث جيل (Multilingual) مش Elsa القديم."""
        log = []
        speak.edge_tts_save = fake_edge(log)
        actions.speak_italian("grazie mille")
        self.assertEqual(log[0]["voice"], speak.VOICES["best"])
        self.assertEqual(speak.VOICES["best"], "it-IT-GiuseppeMultilingualNeural")
        self.assertEqual(speak.VOICES["female"], "it-IT-IsabellaNeural")
        self.assertEqual(speak.VOICES["male"], "it-IT-DiegoNeural")

    def test_male_voice_after_changing_it(self):
        log = []
        speak.edge_tts_save = fake_edge(log)
        self.cfg.set_it_voice("male")
        message = actions.speak_italian("buonasera")
        self.assertEqual(log[0]["voice"], speak.VOICES["male"])
        self.assertIn("Diego", message)

    def test_falls_back_to_gtts_when_edge_fails(self):
        speak.edge_tts_save = fake_edge(fail=True)
        log = []
        speak.gtts_save = fake_gtts(log)
        message = actions.speak_italian("arrivederci")
        self.assertEqual(len(log), 1)
        path = self.path_from(message)
        self.assertTrue(path.is_file())
        self.assertIn("gTTS", message)

    def test_both_engines_fail_is_an_arabic_message_without_traceback(self):
        speak.edge_tts_save = fake_edge(fail=True)
        speak.gtts_save = fake_gtts(fail=True)
        message = actions.speak_italian("ciao")
        self.assertIn("مقدرتش", message)
        self.assertIn("edge-tts", message)
        self.assertIn("gTTS", message)
        self.assertNotIn("Traceback", message)
        self.assertNotIn("File \"", message)
        self.assertEqual(self.audio_files(), [])
        self.assertEqual(self.played, [])

    def test_repeat_last_spoken_text(self):
        log = []
        speak.edge_tts_save = fake_edge(log)
        actions.speak_italian("che bella giornata")
        message = actions.speak_italian("")
        self.assertEqual([item["text"] for item in log], ["che bella giornata", "che bella giornata"])
        self.assertIn("آخر جملة", message)

    def test_repeat_with_nothing_spoken_yet(self):
        message = actions.speak_italian("")
        self.assertIn("مفيش جملة", message)
        self.assertEqual(self.audio_files(), [])

    def test_last_spoken_survives_a_restart(self):
        actions.speak_italian("domani mattina")
        again = config_mod.Config(env_path=self.env, state_path=self.base / "state.json")
        self.assertEqual(again.last_spoken(), "domani mattina")

    def test_tool_is_registered_as_safe(self):
        self.assertTrue(actions.TOOLS["speak_italian"]["safe"])
        self.assertTrue(actions.TOOLS["set_italian_voice"]["safe"])
        self.assertEqual(executor.needs_approval(
            {"say": "", "actions": [{"tool": "speak_italian", "args": {"text": "ciao"}}]}
        ), [])

    def test_audio_lands_in_the_shared_outbox(self):
        actions.speak_italian("uno due tre")
        items = actions.audio_outbox()
        self.assertEqual(len(items), 1)
        self.assertTrue(Path(items[0]["path"]).is_file())
        self.assertEqual(items[0]["text"], "uno due tre")
        self.assertEqual(actions.audio_outbox(), [])

    def test_too_long_text_is_cut(self):
        log = []
        speak.edge_tts_save = fake_edge(log)
        actions.speak_italian("a" * (speak.MAX_CHARS + 500))
        self.assertEqual(len(log[0]["text"]), speak.MAX_CHARS)


class VoiceSettingTests(VoiceBase):
    def test_env_sets_the_default_voice(self):
        env = self.base / ".env.voice"
        env.write_text("GEMINI_API_KEY=g\nNEXORA_IT_VOICE=راجل\n", encoding="utf-8")
        cfg = config_mod.Config(env_path=env, state_path=self.base / "v.json")
        self.assertEqual(cfg.it_voice, speak.VOICES["male"])

    def test_the_best_voice_is_the_default_when_nothing_is_set(self):
        self.assertEqual(self.cfg.it_voice, speak.DEFAULT_VOICE_ID)

    def test_saved_choice_beats_env(self):
        env = self.base / ".env.voice"
        env.write_text("GEMINI_API_KEY=g\nNEXORA_IT_VOICE=male\n", encoding="utf-8")
        cfg = config_mod.Config(env_path=env, state_path=self.base / "v.json")
        cfg.set_it_voice("بنت")
        again = config_mod.Config(env_path=env, state_path=self.base / "v.json")
        self.assertEqual(again.it_voice, speak.VOICES["female"])

    def test_set_italian_voice_tool_persists_and_plays_a_sample(self):
        message = actions.set_italian_voice("راجل")
        self.assertIn("تمام", message)
        self.assertIn("Diego", message)
        self.assertTrue(self.played, "لازم يسمّعه عيّنة")
        again = config_mod.Config(env_path=self.env, state_path=self.base / "state.json")
        self.assertEqual(again.it_voice, speak.VOICES["male"])

    def test_set_italian_voice_accepts_english_and_arabic_words(self):
        for value, expected in [
            ("male", "male"), ("female", "female"), ("راجل", "male"),
            ("بنت", "female"), ("Diego", "it-IT-DiegoNeural"),
            ("Isabella", "it-IT-IsabellaNeural"),
            ("جوزيبي", "it-IT-GiuseppeMultilingualNeural"),
        ]:
            self.assertEqual(speak.normalize_voice(value), expected, value)

    def test_unknown_voice_is_refused(self):
        before = self.cfg.it_voice
        message = actions.set_italian_voice("أزرق")
        self.assertIn("بنت", message)
        self.assertIn("راجل", message)
        self.assertEqual(self.cfg.it_voice, before)

    def test_italian_role_prompt_tells_the_model_how(self):
        prompt = None
        for role in roles.load_roles(PROJECT / "roles.json")[1]:
            if role.id == "italian":
                prompt = role.prompt
        self.assertIsNotNone(prompt)
        self.assertIn("speak_italian", prompt)
        self.assertIn("set_italian_voice", prompt)
        self.assertIn("غيّر الصوت لراجل", prompt)

    def test_global_prompt_lists_the_voice_tools(self):
        prompt = brain.build_system_prompt("")
        self.assertIn("speak_italian", prompt)
        self.assertIn("set_italian_voice", prompt)


class StubBot(telegram.Bot):
    def __init__(self, cfg):
        super().__init__(cfg)
        self.sent = []
        self.voices = []
        self.audios = []

    def send(self, chat_id, text, keyboard=None):
        self.sent.append({"chat_id": chat_id, "text": text, "keyboard": keyboard})

    def call(self, method, **params):
        return {"message_id": 1}

    def send_voice(self, chat_id, path, caption=None):
        self.voices.append({"path": Path(path), "caption": caption})
        return {"message_id": 2}

    def send_audio(self, chat_id, path, caption=None):
        self.audios.append({"path": Path(path), "caption": caption})
        return {"message_id": 3}

    def texts(self):
        return "\n".join(item["text"] for item in self.sent)


class TelegramVoiceTests(VoiceBase):
    def setUp(self):
        super().setUp()
        env = self.base / ".env.tg"
        env.write_text(
            "GEMINI_API_KEY=g\nNEXORA_TELEGRAM_USER_ID=42\n", encoding="utf-8"
        )
        self.tg_cfg = config_mod.Config(env_path=env, state_path=self.base / "tg.json")
        self.bot = StubBot(self.tg_cfg)

    def make_mp3(self):
        """mp3 حقيقي قصير بـ ffmpeg (لو متسطّب) عشان التحويل يتجرّب فعلًا."""
        out = actions.audio_dir() / "sample.mp3"
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                "-t", "0.3", "-q:a", "9", str(out),
            ],
            check=True,
            capture_output=True,
        )
        return out

    def test_voice_note_is_sent_as_ogg_when_ffmpeg_exists(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg مش موجود هنا")
        mp3 = self.make_mp3()
        self.bot.deliver_audio(1, [{"path": str(mp3), "text": "ciao", "voice": "female"}])
        self.assertEqual(len(self.bot.voices), 1)
        self.assertEqual(self.bot.voices[0]["path"].suffix, ".ogg")
        self.assertTrue(self.bot.voices[0]["path"].is_file())
        self.assertGreater(self.bot.voices[0]["path"].stat().st_size, 0)
        self.assertEqual(self.bot.audios, [])

    def test_says_plainly_when_ffmpeg_is_missing(self):
        speak.ffmpeg_path = lambda: None
        mp3 = actions.audio_dir() / "plain.mp3"
        mp3.parent.mkdir(parents=True, exist_ok=True)
        mp3.write_bytes(b"ID3noise")
        self.bot.deliver_audio(1, [{"path": str(mp3), "text": "ciao"}])
        self.assertEqual(self.bot.voices, [])
        self.assertEqual(len(self.bot.audios), 1)
        self.assertEqual(self.bot.audios[0]["path"].suffix, ".mp3")
        self.assertIn("ffmpeg", self.bot.texts())
        self.assertIn("winget install Gyan.FFmpeg", self.bot.texts())

    def test_italian_request_from_the_phone_comes_back_as_a_voice_note(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg مش موجود هنا")

        def real_edge(text, voice, path):
            # mp3 حقيقي عشان ffmpeg يقدر يحوّله
            subprocess.run(
                [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                    "-t", "0.3", "-q:a", "9", str(path),
                ],
                check=True,
                capture_output=True,
            )

        speak.edge_tts_save = real_edge
        plan = {
            "say": "تمام، هقولها",
            "actions": [{"tool": "speak_italian", "args": {"text": "Buongiorno"}}],
        }
        self.bot.router.switch("italian")
        self.bot.router.ask = lambda text, **kw: (json.dumps(plan, ensure_ascii=False), plan)
        self.bot.handle_message(
            {"chat": {"id": 1}, "from": {"id": 42}, "text": "قولي Buongiorno بصوت إيطالي"}
        )
        self.assertEqual(len(self.bot.voices), 1)
        self.assertEqual(self.bot.voices[0]["path"].suffix, ".ogg")
        self.assertIn("هقولها", self.bot.texts())


class WebAudioTests(VoiceBase):
    def setUp(self):
        super().setUp()
        self.httpd, self.url = webui.build_server(self.cfg, port=0)
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self.thread.start()
        self.session = self.httpd.session

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.url.rstrip("/") + path, timeout=15) as resp:
                return resp.status, resp.read(), resp.headers.get("Content-Type", "")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), exc.headers.get("Content-Type", "")

    def state(self):
        req = urllib.request.Request(self.url.rstrip("/") + "/api/state")
        req.add_header("X-Nexora-Token", self.httpd.token)
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_audio_endpoint_serves_the_mp3_with_a_token(self):
        folder = actions.audio_dir()
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "it-20260101-101010-ciao.mp3"
        target.write_bytes(b"ID3-audio-bytes")
        status, body, ctype = self.get(f"/audio/{target.name}?t={self.httpd.token}")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"ID3-audio-bytes")
        self.assertIn("audio/mpeg", ctype)

    def test_audio_endpoint_needs_the_token(self):
        folder = actions.audio_dir()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "x.mp3").write_bytes(b"ID3")
        status, _body, _ctype = self.get("/audio/x.mp3")
        self.assertEqual(status, 403)

    def test_audio_endpoint_refuses_other_paths(self):
        secret = actions.SANDBOX_DIR / "secret.txt"
        secret.write_text("top secret", encoding="utf-8")
        for attempt in ("..%2fsecret.txt", "%2e%2e%2fsecret.txt", "..\\secret.txt"):
            status, _body, _ctype = self.get(f"/audio/{attempt}?t={self.httpd.token}")
            self.assertEqual(status, 404, attempt)

    def test_audio_endpoint_supports_range_requests(self):
        folder = actions.audio_dir()
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "range.mp3"
        target.write_bytes(b"0123456789")
        req = urllib.request.Request(
            self.url.rstrip("/") + f"/audio/{target.name}?t={self.httpd.token}"
        )
        req.add_header("Range", "bytes=2-5")
        with urllib.request.urlopen(req, timeout=15) as resp:
            self.assertEqual(resp.status, 206)
            self.assertEqual(resp.read(), b"2345")

    def test_message_carries_an_audio_url_for_the_player(self):
        plan = {
            "say": "تمام",
            "actions": [{"tool": "speak_italian", "args": {"text": "ciao bella"}}],
        }
        self.session.router.ask = lambda text, **kw: (json.dumps(plan, ensure_ascii=False), plan)
        self.session.send("قولي ciao bella")
        for _ in range(200):
            data = self.state()
            if not data["busy"] and len(data["messages"]) >= 2:
                break
            time.sleep(0.05)
        last = data["messages"][-1]
        self.assertEqual(last["role"], "nexora")
        self.assertEqual(len(last["audio"]), 1)
        clip = last["audio"][0]
        self.assertTrue(clip["url"].startswith("/audio/"))
        self.assertEqual(clip["text"], "ciao bella")
        status, body, _ctype = self.get(clip["url"] + "?t=" + self.httpd.token)
        self.assertEqual(status, 200)
        self.assertTrue(body)

    def test_system_note_is_a_message_in_the_state(self):
        self.session.note("🔄 اتقرا roles.json من جديد ✅")
        data = self.state()
        self.assertEqual(data["messages"][-1]["role"], "system")
        self.assertIn("roles.json", data["messages"][-1]["text"])

    def test_ui_files_render_an_audio_player(self):
        js = (PROJECT / "nexora" / "web" / "app.js").read_text(encoding="utf-8")
        css = (PROJECT / "nexora" / "web" / "app.css").read_text(encoding="utf-8")
        self.assertIn('document.createElement("audio")', js)
        self.assertIn("player.controls = true", js)
        self.assertIn("message.audio", js)
        self.assertIn(".audio audio", css)


if __name__ == "__main__":
    unittest.main()
