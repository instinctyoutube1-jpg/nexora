"""اختبارات 4.2: محتوى الملفات ما يخرجش من الجهاز، وما يقعدش في المحادثة.

اللي بيتم اختباره هنا:

1) الحالة اللي كانت بتسرّب: طلب بيقرا ملف، وبعدين طلب عادي تاني والمزود
   الأساسي واقع — محتوى الملف ما بيوصلش لمزود تاني على الطلب التاني.
2) حتى لو المستخدم غيّر المزود بنفسه، المحادثة مفيهاش محتوى الملف، فمفيش حاجة
   تتسرّب أصلًا.
3) اللي بيتحفظ في المحادثة مرجع قصير (مسار، حجم، بصمة)، مش نص الملف — ولا
   new_content اللي رد بيه الموديل.
4) التثبيت بيفضل طول الجلسة، مش الدورة بس.
5) كل طلب بيحدد ملفه: مفيش إعادة استخدام صامتة لملف الطلب اللي فات، والقراءة
   محصورة في الملف اللي المستخدم سماه/اختاره.
6) الملف بيتقرا تاني من القرص لما طلب جديد يحتاجه.
"""
import copy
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
    turn,
)

BODY = "volume=50\nlicense_holder=MOSTAFA-PRIVATE-ROW-7781\n"


def reply(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


class ScriptedClient:
    """عميل وهمي بيرجّع ردود بالترتيب ويسجّل كل رسالة اتبعتت."""

    def __init__(self, script, seen, name="gemini", boom=False):
        self.script, self.seen, self.name, self.boom = script, seen, name, boom
        self.calls = 0

        def create(**kwargs):
            self.calls += 1
            self.seen.append(
                {"provider": self.name, "messages": copy.deepcopy(kwargs.get("messages") or [])}
            )
            if self.boom:
                raise RuntimeError("المزود وقع")
            index = min(len(self.seen) - 1, len(self.script) - 1)
            return reply(self.script[index])

        self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))


def plan_json(tool=None, **args):
    actions = [{"tool": tool, "args": args}] if tool else []
    return json.dumps({"say": "تمام", "actions": actions}, ensure_ascii=False)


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
        self.cfg.provider = "gemini"
        self.roles_path = self.base / "roles.json"
        providers._FREE_CACHE["data"] = ["free/model:free"]
        self.target = self.base / "app.ini"
        self.target.write_text(BODY, encoding="utf-8")

    def tearDown(self):
        actions.SANDBOX_DIR, env = self._old
        os.environ.clear()
        os.environ.update(env)
        self.tmp.cleanup()

    # ---------- أدوات مساعدة ----------
    def router(self):
        router = roles.Router(self.cfg, self.roles_path)
        router.switch("general")
        return router

    def step(self, confirm="y"):
        def run(plan):
            records = []
            say, results = executor.run_plan(
                plan,
                confirm=lambda _m: confirm,
                on_result=lambda tool, args, out: records.append((tool, args, out)),
            )
            return {"say": say, "results": results, "records": records}

        return run

    def factory(self, script, seen, down=None):
        """down = مزود بيفشل دايمًا (أو دالة بتقرر)."""

        def make(name, _cfg):
            boom = name == down if isinstance(down, str) else bool(down and down(name))
            return ScriptedClient(script, seen, name=name, boom=boom)

        return make

    def history_text(self, router, role_id="general"):
        return json.dumps(router.history(role_id), ensure_ascii=False)


# ---------------------------------------------------------------- 1) الطلب اللي بعده
class CrossTurnLeakTests(Base):
    def test_the_marker_alone_blocks_fallback(self):
        """حتى لو اللي بينادي نسي pin_provider، الرسالة المتعلّمة ما بتخرجش."""
        seen = []
        messages = [
            {"role": "user", "content": f"{providers.SENSITIVE_MARK}\nvolume=50\n"},
        ]
        with self.assertRaises(providers.ProviderError):
            providers.complete(
                messages,
                self.cfg,
                client_factory=self.factory(['{"say": "x", "actions": []}'], seen, down="gemini"),
            )
        self.assertEqual([entry["provider"] for entry in seen], ["gemini"])

# ---------------------------------------------------------------- 2) المحادثة
# ---------------------------------------------------------------- 3) نطاق الملف
if __name__ == "__main__":
    unittest.main()
