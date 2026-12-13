"""اختبارات النسخة 4.1: الإصلاحات السبعة اللي طلعت من مراجعة v4.

1) الموديل بيشوف محتوى الملف اللي بيعدّله (والنتايج مقصوصة وبحد أقصى).
2) الملفات السرية مرفوضة، وأي مفتاح بيتحجب قبل الشاشة/تليجرام/الموديل.
3) restore_backup مش بيخرج من فولدر النسخ ولا بيرجّع لمسار محمي.
4) الفرق الكبير مش بيتوافق عليه، والمعاينة اللي فشلت مش بتتطلب موافقة.
5) خطة فيها "actions" object واحد برضه بتعدي على موافقة الموبايل.
6) الدورة اللي فيها محتوى ملفات بتتثبت على المزود اللي اختاره.
"""
import copy
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import (  # noqa: E402
    actions,
    config as config_mod,
    executor,
    providers,
    roles,
    secret_guard,
    telegram,
    turn,
)


def reply(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


class ScriptedClient:
    """عميل وهمي بيرجّع ردود بالترتيب ويسجّل كل اللي اتبعتله."""

    def __init__(self, script, seen, name="gemini", boom_from=None):
        self.script = script
        self.seen = seen
        self.name = name
        self.boom_from = boom_from
        self.calls = 0

        def create(**kwargs):
            self.calls += 1
            self.seen.append(
                {"provider": self.name, "messages": copy.deepcopy(kwargs.get("messages") or [])}
            )
            if self.boom_from is not None and self.calls >= self.boom_from:
                raise RuntimeError("المزود وقع")
            return reply(self.script[min(len(self.seen) - 1, len(self.script) - 1)])

        self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self._old = (actions.SANDBOX_DIR, dict(os.environ))
        actions.SANDBOX_DIR = self.base / "nexora_files"
        actions.SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
        env = self.base / ".env.test"
        env.write_text("GEMINI_API_KEY=g\nCOHERE_API_KEY=c\n", encoding="utf-8")
        self.cfg = config_mod.Config(env_path=env, state_path=self.base / "state.json")
        self.roles_path = self.base / "roles.json"
        providers._FREE_CACHE["data"] = ["free/model:free"]

    def tearDown(self):
        actions.SANDBOX_DIR, env = self._old
        os.environ.clear()
        os.environ.update(env)
        self.tmp.cleanup()

    def run_turn(self, text, script, confirm="y", seen=None, boom_from=None, factory=None):
        seen = seen if seen is not None else []
        router = roles.Router(self.cfg, self.roles_path)
        router.switch("general")

        def step(plan):
            records = []
            say, results = executor.run_plan(
                plan,
                confirm=lambda _m: confirm,
                on_result=lambda tool, args, out: records.append((tool, args, out)),
            )
            return {"say": say, "results": results, "records": records}

        def make_client(name, _cfg):
            return ScriptedClient(script, seen, name=name, boom_from=boom_from)

        outcome = turn.run_turn(
            router, text, execute=step, client_factory=factory or make_client
        )
        return router, outcome, seen


# ---------------------------------------------------------------- 1) الموديل بيشوف الملف
# ---------------------------------------------------------------- 2) الأسرار
class SecretTests(Base):
    def test_denylist_covers_what_he_asked_for(self):
        for name in (
            ".env",
            ".env.local",
            ".nexora_state.json",
            "server.pem",
            "app.key",
            "id_rsa",
            "id_rsa.pub",
            "credentials.json",
            "my_secret_notes.txt",
            "store.pfx",
        ):
            self.assertTrue(secret_guard.is_secret_path(str(self.base / name)), name)
        self.assertTrue(secret_guard.is_secret_path(str(self.base / ".ssh" / "config")))
        self.assertFalse(secret_guard.is_secret_path(str(self.base / "app.ini")))

    def test_key_shapes_are_redacted(self):
        samples = [
            "sk-abcdefghijklmnop1234567890",
            "AIzaSyA1234567890abcdefghijklmnopqrstu",
            "ghp_abcdefghijklmnopqrstuvwxyz0123",
            "xoxb-1234567890-abcdefghij",
            "AKIAIOSFODNN7EXAMPLE",
            "123456789:AAHfakefakefakefakefakefakefakefake12",
            "Bearer abcdefghijklmnopqrstu",
        ]
        for sample in samples:
            out = secret_guard.redact(f"قبل {sample} بعد")
            self.assertIn(secret_guard.REDACTED, out, sample)
            self.assertNotIn(sample, out, sample)

    def test_key_value_lines_keep_the_name_and_hide_the_value(self):
        out = secret_guard.redact('GEMINI_API_KEY=AIzaSyRealLookingKeyValue123456\n"token": "abcdef1234567890"')
        self.assertIn("GEMINI_API_KEY=", out)
        self.assertNotIn("AIzaSyRealLookingKeyValue123456", out)
        self.assertNotIn("abcdef1234567890", out)

    def test_ordinary_code_is_not_mangled(self):
        code = "def load_config(path):\n    return read(path)\nMAX_EDITS = 120\n"
        self.assertEqual(secret_guard.redact(code), code)
        self.assertEqual(secret_guard.redact("commit 053362c6ef3f032389f213a5b33d31c33f56c5417bbcb11"), "commit 053362c6ef3f032389f213a5b33d31c33f56c5417bbcb11")

# ---------------------------------------------------------------- 3) restore_backup
# ---------------------------------------------------------------- 4) الفرق الكبير
# ---------------------------------------------------------------- 5) موافقة تليجرام
class StubBot(telegram.Bot):
    def __init__(self, cfg):
        super().__init__(cfg)
        self.sent = []

    def send(self, chat_id, text, keyboard=None):
        self.sent.append({"chat_id": chat_id, "text": text, "keyboard": keyboard})

    def call(self, method, **params):
        return {"message_id": 1}


class TelegramApprovalTests(Base):
    """5.11: الموافقة من تليجرام مقفولة — مفيش زرار بينفّذ أي حاجة."""

    def setUp(self):
        super().setUp()
        env = self.base / ".env.telegram"
        env.write_text(
            "GEMINI_API_KEY=g\nCOHERE_API_KEY=c\nNEXORA_TELEGRAM_USER_ID=42\n", encoding="utf-8"
        )
        self.tg_cfg = config_mod.Config(env_path=env, state_path=self.base / "tg_state.json")
        self.bot = StubBot(self.tg_cfg)

    def _script_router(self, plan):
        self.bot.router.ask = lambda text, **kwargs: (json.dumps(plan, ensure_ascii=False), plan)

    def _message(self, text="اعمل حاجة"):
        self.bot.handle_message({"chat": {"id": 1}, "from": {"id": 42}, "text": text})

    def test_a_plan_needing_approval_gets_a_refusal_and_no_buttons(self):
        plan = {"say": "هاخد لقطة", "actions": {"tool": "screenshot", "args": {}}}
        self._script_router(plan)
        self.assertEqual(len(executor.needs_approval(plan)), 1)
        self._message("خد لقطة")
        last = self.bot.sent[-1]
        self.assertIn("مقفولة", last["text"])
        self.assertIsNone(last.get("keyboard"))

    def test_a_disabled_tool_never_runs_from_telegram(self):
        plan = {
            "say": "هكتب ملف",
            "actions": [{"tool": "write_file", "args": {"path": "note.txt", "content": "x"}}],
        }
        self._script_router(plan)
        self._message("اكتب ملف")
        self.assertIn("مش جاهزة", self.bot.sent[-1]["text"])

    def test_no_ok_button_executes_anything(self):
        self.bot.handle_callback(
            {
                "id": "cb",
                "from": {"id": 42},
                "data": "ok:abc123",
                "message": {"chat": {"id": 1}, "message_id": 5},
            }
        )
        self.assertIn("مقفولة", self.bot.sent[-1]["text"])


class ProviderPinningTests(Base):
    def test_pinned_call_does_not_reach_another_provider(self):
        seen = []

        def factory(name, _cfg):
            return ScriptedClient(["{}"], seen, name=name, boom_from=1)

        self.cfg.provider = "gemini"
        with self.assertRaises(providers.ProviderError) as caught:
            providers.complete(
                [{"role": "user", "content": "x"}],
                self.cfg,
                client_factory=factory,
                pin_provider=True,
            )
        message = str(caught.exception)
        self.assertIn("مش هبعته لمزود تاني", message)
        self.assertIn("Gemini", message)
        self.assertEqual([entry["provider"] for entry in seen], ["gemini"])

    def test_ordinary_chat_still_falls_back(self):
        seen = []

        def factory(name, _cfg):
            boom = 1 if name == "gemini" else None
            return ScriptedClient(['{"say": "من التاني", "actions": []}'], seen, name=name, boom_from=boom)

        self.cfg.provider = "gemini"
        text, name, _model = providers.complete(
            [{"role": "user", "content": "x"}], self.cfg, client_factory=factory
        )
        self.assertIn("من التاني", text)
        self.assertEqual(name, "cohere")

# ---------------------------------------------------------------- 7) السجل والبرومبت
if __name__ == "__main__":
    unittest.main()
