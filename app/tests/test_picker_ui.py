"""اختبار أزرار اختيار المزود/الموديل في تليجرام (من غير نت)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import config as config_mod  # noqa: E402
from nexora import providers, telegram  # noqa: E402


class StubBot(telegram.Bot):
    """بوت من غير تليجرام: بيسجل اللي كان هيتبعت."""

    def __init__(self, cfg):
        super().__init__(cfg)
        self.sent = []
        self.api_calls = []

    def send(self, chat_id, text, keyboard=None):
        self.sent.append({"chat_id": chat_id, "text": text, "keyboard": keyboard})

    def call(self, method, **params):
        self.api_calls.append((method, params))
        return {"message_id": 1}

    def last_keyboard(self):
        return self.sent[-1]["keyboard"]["inline_keyboard"]


class PickerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        env = self.dir / ".env"
        env.write_text(
            "GEMINI_API_KEY=g\nCOHERE_API_KEY=c\nNEXORA_TELEGRAM_USER_ID=42\n",
            encoding="utf-8",
        )
        self.cfg = config_mod.Config(env_path=env, state_path=self.dir / "state.json")
        self.bot = StubBot(self.cfg)
        providers._FREE_CACHE["data"] = ["free/model:free"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_provider_buttons_one_per_provider(self):
        self.bot.send_providers(1)
        rows = self.bot.last_keyboard()
        self.assertEqual(len(rows), len(providers.PROVIDERS))
        datas = [row[0]["callback_data"] for row in rows]
        for name in providers.PROVIDERS:
            self.assertIn(f"prov:{name}", datas)
        # المزود الحالي معلّم بـ ✅
        active = [row[0]["text"] for row in rows if row[0]["callback_data"] == "prov:gemini"][0]
        self.assertIn("✅", active)

    def test_tapping_provider_shows_models(self):
        self.bot.handle_picker(1, "prov:cohere")
        rows = self.bot.last_keyboard()
        datas = [row[0]["callback_data"] for row in rows]
        self.assertIn("mod:cohere:0", datas)
        self.assertIn("mc:cohere", datas)
        self.assertIn("provs", datas)

    def test_tapping_model_switches_and_saves(self):
        self.bot.handle_picker(1, "mod:cohere:1")
        self.assertEqual(self.cfg.provider, "cohere")
        self.assertEqual(self.cfg.model, "command-a-03-2025")
        saved = json.loads((self.dir / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, {"provider": "cohere", "model": "command-a-03-2025"})
        self.assertIn("command-a-03-2025", self.bot.sent[-1]["text"])

    def test_keyboard_edits_existing_message(self):
        self.bot.handle_picker(1, "prov:cohere", {"message": {"message_id": 5}})
        methods = [m for m, _p in self.bot.api_calls]
        self.assertIn("editMessageText", methods)
        self.assertEqual(self.bot.sent, [])

    def test_custom_model_text_flow(self):
        self.bot.handle_picker(1, "mc:gemini")
        self.assertEqual(self.bot.expecting_model, "gemini")
        self.bot.handle_message(
            {"chat": {"id": 1}, "from": {"id": 42}, "text": "gemini-3.6-flash"}
        )
        self.assertEqual(self.cfg.provider, "gemini")
        self.assertEqual(self.cfg.model, "gemini-3.6-flash")

    def test_providers_command(self):
        self.bot.handle_message({"chat": {"id": 1}, "from": {"id": 42}, "text": "/providers"})
        self.assertTrue(self.bot.last_keyboard())
        # مفيش رسالة اتضافت لمحادثة الموظف
        self.assertEqual(len(self.bot.router.history()), 1)

    def test_roles_command_and_switch(self):
        self.bot.handle_message({"chat": {"id": 1}, "from": {"id": 42}, "text": "/roles"})
        datas = [row[0]["callback_data"] for row in self.bot.last_keyboard()]
        self.assertIn("role:researcher", datas)
        self.assertIn("role:coder", datas)
        self.bot.handle_picker(1, "role:coder")
        self.assertEqual(self.bot.router.active, "coder")
        self.assertIn("مبرمج", self.bot.sent[-1]["text"])

    def test_help_shows_current_provider(self):
        self.bot.handle_message({"chat": {"id": 1}, "from": {"id": 42}, "text": "/help"})
        self.assertIn("Gemini", self.bot.sent[-1]["text"])

    def test_stranger_gets_nothing(self):
        self.bot.handle_message({"chat": {"id": 9}, "from": {"id": 99}, "text": "/providers"})
        self.assertIn("خاص بصاحبه", self.bot.sent[-1]["text"])


if __name__ == "__main__":
    unittest.main()
