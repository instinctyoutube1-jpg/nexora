"""اختبارات الموظفين (الأدوار): ملف الإعداد، العزل، والراوتر."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import config as config_mod  # noqa: E402
from nexora import providers, roles  # noqa: E402


def reply(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


class FakeClient:
    def __init__(self, fn):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=fn))


class RoleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        env = self.dir / ".env"
        env.write_text("GEMINI_API_KEY=g\nCOHERE_API_KEY=c\n", encoding="utf-8")
        self.cfg = config_mod.Config(env_path=env, state_path=self.dir / "state.json")
        self.roles_path = self.dir / "roles.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_file_has_all_eleven_roles(self):
        roles.ensure_roles_file(self.roles_path)
        data = json.loads(self.roles_path.read_text(encoding="utf-8"))
        ids = [role["id"] for role in data["roles"]]
        for wanted in (
            "general",
            "researcher",
            "coder",
            "italian",
            "creator",
            "work",
            "gym",
            "secretary",
            "designer",
            "engineer",
            "downloader",
        ):
            self.assertIn(wanted, ids)
        # كل موظف ليه برومبت مصري ومكان للموديل بتاعه وعلم تشغيل
        for role in data["roles"]:
            self.assertTrue(role["prompt"].strip(), role["id"])
            self.assertIn("model", role)
            self.assertIn("enabled", role)
        # 5.11: 11 موظف في الملف، والمهندس والمحمّل متوقفين لحد ما يتبنوا تاني.
        self.assertEqual(len(ids), 11)
        paused = {"engineer", "downloader"}
        open_ids = {role["id"] for role in data["roles"] if role["enabled"]}
        self.assertEqual(open_ids, set(ids) - paused)

    def test_enable_a_role_by_editing_the_file(self):
        payload = {
            "default": "general",
            "roles": [
                {"id": "general", "name": "نيكسورا", "prompt": "الأساسي"},
                {
                    "id": "secretary",
                    "name": "سكرتير",
                    "emoji": "🗓",
                    "enabled": False,
                    "prompt": "دورك تنظيم يوم المستخدم",
                },
            ],
        }
        self.roles_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        router = roles.Router(self.cfg, self.roles_path)
        self.assertNotIn("secretary", [role.id for role in router.all_roles()])
        payload["roles"][1]["enabled"] = True
        self.roles_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        router.reload()
        self.assertIn("secretary", [role.id for role in router.all_roles()])
        router.switch("secretary")
        self.assertIn("تنظيم يوم المستخدم", router.system_prompt())

    def test_disabled_roles_are_not_offered(self):
        payload = {
            "default": "general",
            "roles": [
                {"id": "general", "name": "نيكسورا", "prompt": "الأساسي"},
                {"id": "gym", "name": "مدرب جيم", "enabled": False, "prompt": "تمرين"},
                {"id": "designer", "name": "مصمم", "enabled": False, "prompt": "تصميم"},
            ],
        }
        self.roles_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        router = roles.Router(self.cfg, self.roles_path)
        ids = [role.id for role in router.all_roles()]
        for off in ("gym", "designer"):
            self.assertNotIn(off, ids)
        with self.assertRaises(ValueError):
            router.switch("gym")

    def test_the_paused_roles_cannot_be_switched_to(self):
        # 5.11: المهندس والمحمّل متوقفين في الكود، ومهما كان مكتوب في الملف
        # مش بيرجعوا شغالين، وبرومبتهم مش بيوعد بحاجة.
        roles.ensure_roles_file(self.roles_path)
        router = roles.Router(self.cfg, self.roles_path)
        ids = [role.id for role in router.all_roles()]
        for paused in ("engineer", "downloader"):
            self.assertNotIn(paused, ids)
            with self.assertRaises(ValueError):
                router.switch(paused)
        router.switch("general")
        prompt = router.system_prompt()
        for gone in ("preview_change", "read_pc_file", "book_search", "yt_download"):
            self.assertNotIn(gone, prompt)
        self.assertIn("نواة آمنة", prompt)

    def test_reload_picks_up_new_file(self):
        router = roles.Router(self.cfg, self.roles_path)
        data = json.loads(self.roles_path.read_text(encoding="utf-8"))
        data["roles"].append(
            {"id": "accountant", "name": "محاسب", "emoji": "🧮", "prompt": "احسب المصاريف"}
        )
        self.roles_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        router.reload()
        self.assertIn("accountant", [role.id for role in router.all_roles()])

    def test_defaults_used_when_file_missing(self):
        default_id, loaded = roles.load_roles(self.dir / "nope.json")
        self.assertTrue(default_id)
        self.assertGreaterEqual(len(loaded), 4)

    def test_add_fifth_role_from_file(self):
        payload = {
            "default": "general",
            "roles": [
                {"id": "general", "name": "نيكسورا", "prompt": "الأساسي"},
                {"id": "accountant", "name": "محاسب", "emoji": "🧮", "prompt": "احسب المصاريف"},
            ],
        }
        self.roles_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        router = roles.Router(self.cfg, self.roles_path)
        self.assertEqual([r.id for r in router.all_roles()], ["general", "accountant"])
        router.switch("accountant")
        self.assertIn("احسب المصاريف", router.system_prompt())

    def test_broken_file_falls_back_to_defaults(self):
        self.roles_path.write_text("{ مش JSON", encoding="utf-8")
        _default, loaded = roles.load_roles(self.roles_path)
        self.assertGreaterEqual(len(loaded), 4)

    def test_each_role_has_its_own_history(self):
        router = roles.Router(self.cfg, self.roles_path)
        router.switch("researcher")
        router.ask(
            "ابحثلي عن حاجة",
            client_factory=lambda n, c: FakeClient(lambda **kw: reply('{"say": "بحث", "actions": []}')),
        )
        router.switch("coder")
        coder_history = router.history()
        self.assertEqual(len(coder_history), 1)  # البرومبت بس، من غير كلام الباحث
        self.assertNotIn("ابحثلي عن حاجة", json.dumps(coder_history, ensure_ascii=False))
        router.switch("researcher")
        self.assertEqual(len(router.history()), 2)  # سؤال الباحث محفوظ عنده لوحده

    def test_role_prompt_reaches_the_model(self):
        seen = {}

        def fn(**kw):
            seen["system"] = kw["messages"][0]["content"]
            return reply('{"say": "أهلا", "actions": []}')

        router = roles.Router(self.cfg, self.roles_path)
        router.switch("italian")
        router.ask("صححلي جملة", client_factory=lambda n, c: FakeClient(fn))
        self.assertIn("مدرّس إيطالي", seen["system"])

    def test_role_can_pin_its_own_model(self):
        payload = {
            "default": "general",
            "roles": [
                {"id": "general", "name": "نيكسورا", "prompt": "الأساسي"},
                {
                    "id": "coder",
                    "name": "مبرمج",
                    "prompt": "كود",
                    "provider": "cohere",
                    "model": "command-a-03-2025",
                },
            ],
        }
        self.roles_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        router = roles.Router(self.cfg, self.roles_path)
        role = router.role("coder")
        cfg = roles.role_config(self.cfg, role)
        self.assertEqual((cfg.provider, cfg.model), ("cohere", "command-a-03-2025"))
        # باقي الموظفين بيمشوا على الإعداد العام
        self.assertIs(roles.role_config(self.cfg, router.role("general")), self.cfg)

    def test_role_model_actually_used(self):
        payload = {
            "default": "general",
            "roles": [
                {"id": "general", "name": "نيكسورا", "prompt": "الأساسي"},
                {
                    "id": "coder",
                    "name": "مبرمج",
                    "prompt": "كود",
                    "provider": "cohere",
                    "model": "command-r7b-12-2024",
                },
            ],
        }
        self.roles_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        seen = {}

        def fn(**kw):
            seen["model"] = kw["model"]
            return reply('{"say": "تمام", "actions": []}')

        router = roles.Router(self.cfg, self.roles_path)
        router.switch("coder")
        router.ask("اكتب دالة", client_factory=lambda n, c: FakeClient(fn))
        self.assertEqual(seen["model"], "command-r7b-12-2024")

    def test_unknown_role_rejected(self):
        router = roles.Router(self.cfg, self.roles_path)
        with self.assertRaises(ValueError):
            router.switch("doctor")

    def test_failed_turn_does_not_stick_in_history(self):
        router = roles.Router(self.cfg, self.roles_path)

        def boom(**kw):
            raise RuntimeError("الشبكة قطعت")

        with self.assertRaises(RuntimeError):
            router.ask("كلام", client_factory=lambda n, c: FakeClient(boom))
        self.assertEqual(len(router.history()), 1)

    def test_describe_marks_active(self):
        router = roles.Router(self.cfg, self.roles_path)
        router.switch("creator")
        text = router.describe()
        self.assertIn("صانع محتوى", text)
        active_line = [line for line in text.splitlines() if "صانع محتوى" in line][0]
        self.assertIn("✅", active_line)

    def test_router_uses_provider_fallback(self):
        router = roles.Router(self.cfg, self.roles_path)
        providers._FREE_CACHE["data"] = ["free/model:free"]

        def factory(name, _cfg):
            if name == "gemini":
                return FakeClient(lambda **kw: (_ for _ in ()).throw(RuntimeError("boom")))
            return FakeClient(lambda **kw: reply('{"say": "من كوهير", "actions": []}'))

        raw, plan = router.ask("هاي", client_factory=factory)
        self.assertIn("كوهير", raw)
        self.assertEqual(plan["actions"], [])


if __name__ == "__main__":
    unittest.main()
