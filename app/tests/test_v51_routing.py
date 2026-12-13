"""اختبارات 5.1: التوجيه التلقائي حسب نوع المهمة.

اللي بيتأكد منه هنا:

1) التصنيف: كود، إيطالي/ترجمة، تحليل طويل، محادثة سريعة، إبداع — وملف
   routing.json بيقدر يزوّد نوع جديد بكلماته.
2) الخريطة: ملف بيعدّله المستخدم، مرشحين بترتيب، والمزود اللي مالوش مفتاح
   بيتخطى، وموديل فاضي = الموديل الافتراضي للمزود.
3) التبريد: 429 أو «حد الاستخدام خلص» بيحط المزود في فترة تبريد، والتوجيه
   بيدور حواليه بدل ما يخبط فيه مع كل رسالة، والتبريد بيفضل بعد إعادة التشغيل.
4) الاختيار اليدوي: اختياره بيكسب على الخريطة لحد ما يرجع للتلقائي، ومزود
   الموظف (لو محدد) بيكسب كمان.
5) تثبيت الملفات: الجلسة اللي شافت محتوى ملفات بتفضل على مزود واحد، والتوجيه
   مش بيكسر التثبيت ده، ومحتوى الملفات عمره ما بيروح لمزود بديل.
6) العرض: الهيدر بيقول مين رد وليه («كود ← gemini-3.8-flash»).
"""
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import (  # noqa: E402
    actions,
    config as config_mod,
    executor,
    providers,
    roles,
    routing,
    telegram,
    turn,
    webui,
)


def reply(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


class ApiError(Exception):
    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


class Recorder:
    """عميل وهمي: بيسجّل (المزود، الموديل، الرسايل) وبيرد حسب الدالة اللي تتبعت."""

    def __init__(self, seen, name, script=None, fail=None):
        self.seen, self.name = seen, name
        self.script = script or ['{"say": "تمام", "actions": []}']
        self.fail = fail

        def create(**kwargs):
            self.seen.append(
                {
                    "provider": self.name,
                    "model": kwargs.get("model"),
                    "messages": json.loads(json.dumps(kwargs.get("messages") or [], ensure_ascii=False)),
                }
            )
            if self.fail:
                raise self.fail
            index = min(len(self.seen) - 1, len(self.script) - 1)
            return reply(self.script[index])

        self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))


def factory_for(seen, fail=None, script=None):
    """factory(name, cfg) بترجّع عميل بيرد، أو بيرفع fail لو المزود في القايمة."""

    def make(name, _cfg):
        boom = fail.get(name) if isinstance(fail, dict) else fail
        return Recorder(seen, name, script=script, fail=boom)

    return make


def plan_json(tool=None, **args):
    actions = [{"tool": tool, "args": args}] if tool else []
    return json.dumps({"say": "تمام", "actions": actions}, ensure_ascii=False)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.roles_path = self.base / "roles.json"
        self.routing_path = self.base / "routing.json"
        self._old = actions.SANDBOX_DIR
        actions.SANDBOX_DIR = self.base / "nexora_files"
        actions.SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
        self.env = self.base / ".env"
        self.env.write_text(
            "GEMINI_API_KEY=g\nCOHERE_API_KEY=c\nZAI_API_KEY=z\n", encoding="utf-8"
        )
        providers._FREE_CACHE["data"] = ["free/model:free"]

    def tearDown(self):
        actions.SANDBOX_DIR = self._old
        self.tmp.cleanup()

    # ---------- أدوات مساعدة ----------
    def config(self):
        return config_mod.Config(
            env_path=self.env, state_path=self.base / "state.json"
        )

    def map_file(self, data):
        self.routing_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def router(self, cfg=None):
        cfg = cfg or self.config()
        router = roles.Router(cfg, self.roles_path, routing_path=self.routing_path)
        return router, cfg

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


# ---------------------------------------------------------------- 1) التصنيف
class ClassifyTests(unittest.TestCase):
    def setUp(self):
        self.mapping = routing.RoutingMap()

    def test_code(self):
        for text in (
            "اكتبلي سكريبت بايثون يقرا الملف",
            "صلحلي الخطأ اللي في الكود ده",
            "فيه bug في الدالة دي",
            "```python\nprint(1)\n```",
        ):
            self.assertEqual(self.mapping.classify(text), "code", text)

    def test_language(self):
        for text in (
            "صححلي الجملة دي بالإيطالي",
            "ترجملي الكلام ده",
            "عايز تمرين على الكلمات الجديدة",
        ):
            self.assertEqual(self.mapping.classify(text), "language", text)

    def test_analysis(self):
        for text in (
            "لخصلي المقال ده",
            "قارن بين الخطتين",
            "حلل التقرير ده وقولي رأيك",
        ):
            self.assertEqual(self.mapping.classify(text), "analysis", text)

    def test_creative(self):
        for text in (
            "اكتبلي بوست انستجرام عن القهوة",
            "اعملي عناوين فيديو يوتيوب",
            "عايز أفكار لوجو لمشروع صغير",
        ):
            self.assertEqual(self.mapping.classify(text), "creative", text)

    def test_plain_chat_is_the_default(self):
        for text in ("هاي عامل ايه", "تمام شكرا", "فكرني أطفي النار بعد 10 دقايق"):
            self.assertEqual(self.mapping.classify(text), "chat", text)

    def test_a_long_paste_counts_as_analysis(self):
        text = "بص، دي ملاحظات من الاجتماع. " + ("كلام كتير عن المشروع. " * 80)
        self.assertEqual(self.mapping.classify(text), "analysis")

    def test_the_role_decides_when_the_message_says_nothing(self):
        # رسالة محايدة في محادثة المبرمج = كود، وفي محادثة الإيطالي = ترجمة
        self.assertEqual(self.mapping.classify("تمام", "coder"), "code")
        self.assertEqual(self.mapping.classify("تمام", "italian"), "language")
        self.assertEqual(self.mapping.classify("تمام", "general"), "chat")

    def test_the_message_beats_the_role(self):
        # في محادثة المبرمج بس طلب بوست: التصنيف بيتبع الطلب نفسه
        self.assertEqual(self.mapping.classify("اكتبلي بوست انستجرام", "coder"), "creative")

    def test_a_new_kind_from_the_file_is_classified_too(self):
        mapping = routing.RoutingMap(
            {
                "routes": {
                    "video": {
                        "label": "مونتاج",
                        "hints": ["مونتاج", "كليب"],
                        "candidates": [{"provider": "zai", "model": "glm-4.5-flash"}],
                    }
                }
            }
        )
        self.assertEqual(mapping.classify("اعمل مونتاج سريع"), "video")
        self.assertIn("video", mapping.kinds())
        # والأنواع القديمة لسه شغالة زي ما هي
        self.assertEqual(mapping.classify("صلحلي الكود"), "code")

    def test_arabic_spelling_variants_match(self):
        # همزة/ياء/تاء مربوطة مش بتفرق
        self.assertEqual(self.mapping.classify("ترجملى الكلام"), "language")
        self.assertEqual(self.mapping.classify("إيطالي"), "language")


# ---------------------------------------------------------------- 2) الخريطة
class MapTests(Base):
    def test_defaults_cover_the_five_kinds(self):
        mapping = routing.RoutingMap()
        for kind in ("code", "language", "analysis", "chat", "creative"):
            self.assertIn(kind, mapping.kinds())
            self.assertTrue(mapping.label(kind))
            self.assertTrue(mapping.candidates(kind), kind)
        # أقوى موديل مجاني للكود والتحليل، وأسرع وأرخص واحد للمحادثة
        self.assertEqual(mapping.candidates("code")[0]["model"], "gemini-3.8-flash")
        self.assertEqual(mapping.candidates("analysis")[0]["model"], "gemini-3.8-flash")
        self.assertEqual(mapping.candidates("chat")[0]["model"], "gemini-3.5-flash-lite")

    def test_the_file_ships_with_the_project(self):
        project = Path(__file__).resolve().parent.parent
        data = json.loads((project / "routing.json").read_text(encoding="utf-8"))
        self.assertTrue(data["routes"])
        self.assertEqual(set(data["routes"]), {"code", "language", "analysis", "creative", "chat"})

    def test_the_file_can_reorder_candidates(self):
        self.map_file({"routes": {"code": [{"provider": "cohere", "model": "command-a-03-2025"}]}})
        mapping = routing.RoutingMap.load(self.routing_path)
        found = mapping.pick("code", ready=lambda name: True)
        self.assertEqual((found["provider"], found["model"]), ("cohere", "command-a-03-2025"))

    def test_the_file_can_add_a_kind_and_keep_the_rest(self):
        self.map_file({"routes": {"chat": [{"provider": "zai", "model": "glm-4.5-flash"}]}})
        mapping = routing.RoutingMap.load(self.routing_path)
        self.assertEqual(mapping.pick("chat", ready=lambda n: True)["provider"], "zai")
        # الباقي لسه على الافتراضي
        self.assertEqual(mapping.pick("code", ready=lambda n: True)["provider"], "gemini")

    def test_providers_without_a_key_are_skipped(self):
        self.map_file(
            {
                "routes": {
                    "code": [
                        {"provider": "openrouter", "model": ""},
                        {"provider": "cohere", "model": ""},
                    ]
                }
            }
        )
        cfg = self.config()
        mapping = routing.RoutingMap.load(self.routing_path)
        found = mapping.pick("code", ready=lambda name: providers.is_ready(name, cfg))
        self.assertEqual(found["provider"], "cohere")

    def test_an_empty_model_means_the_provider_default(self):
        mapping = routing.RoutingMap()
        found = mapping.pick("code", ready=lambda n: True)
        self.assertTrue(found["model"])
        mapping = routing.RoutingMap({"routes": {"code": [{"provider": "gemini", "model": ""}]}})
        self.assertEqual(mapping.pick("code", ready=lambda n: True)["model"], "")

    def test_string_candidates_are_accepted(self):
        mapping = routing.RoutingMap({"routes": {"code": ["cohere:command-r7b-12-2024"]}})
        found = mapping.pick("code", ready=lambda n: True)
        self.assertEqual((found["provider"], found["model"]), ("cohere", "command-r7b-12-2024"))

    def test_a_broken_file_falls_back_to_the_defaults(self):
        self.routing_path.write_text("{ مش JSON", encoding="utf-8")
        mapping = routing.RoutingMap.load(self.routing_path)
        self.assertTrue(mapping.candidates("code"))
        self.assertTrue(mapping.enabled)

    def test_the_file_is_created_if_missing(self):
        missing = self.base / "nope.json"
        routing.ensure_routing_file(missing)
        self.assertTrue(missing.exists())
        self.assertIn("routes", json.loads(missing.read_text(encoding="utf-8")))

    def test_routing_can_be_switched_off(self):
        self.map_file({"enabled": False})
        mapping = routing.RoutingMap.load(self.routing_path)
        self.assertFalse(mapping.enabled)
        self.assertEqual(mapping.classify("صلحلي الكود"), mapping.default_kind)


# ---------------------------------------------------------------- 3) التبريد
class CoolingTests(Base):
    def test_a_429_marks_the_provider_cooling_and_saves_it(self):
        cfg = self.config()
        self.assertFalse(providers.is_cooling(cfg, "gemini"))
        providers.mark_cooling(cfg, "gemini", minutes=15)
        self.assertTrue(providers.is_cooling(cfg, "gemini"))
        saved = json.loads((self.base / ".nexora_route.json").read_text(encoding="utf-8"))
        self.assertIn("gemini", saved["cooling"])
        # وبيفضل بعد إعادة التشغيل
        again = self.config()
        self.assertTrue(providers.is_cooling(again, "gemini"))

    def test_cooling_expires(self):
        cfg = self.config()
        providers.mark_cooling(cfg, "gemini", minutes=10)
        self.assertFalse(providers.is_cooling(cfg, "gemini", now=time.time() + 11 * 60))

    def test_a_rate_limit_while_answering_cools_that_provider(self):
        seen = []
        cfg = self.config()
        boom = ApiError("429 Too Many Requests: quota exceeded", 429)
        text, name, _model = providers.complete(
            [{"role": "user", "content": "هاي"}],
            cfg,
            client_factory=factory_for(seen, {"gemini": boom}),
        )
        self.assertEqual(name, "cohere")
        self.assertTrue(providers.is_cooling(cfg, "gemini"))

    def test_an_auth_error_does_not_cool_anything(self):
        seen = []
        cfg = self.config()
        boom = ApiError("unauthorized", 401)
        providers.complete(
            [{"role": "user", "content": "هاي"}],
            cfg,
            client_factory=factory_for(seen, {"gemini": boom}),
        )
        self.assertFalse(providers.is_cooling(cfg, "gemini"))

    def test_routing_goes_around_a_cooling_provider_without_retrying_it(self):
        # الخريطة بتحب gemini، بس gemini في تبريد: cohere بيرد من غير ما نجرب gemini
        self.map_file(
            {
                "routes": {
                    "code": [
                        {"provider": "gemini", "model": "gemini-3.8-flash"},
                        {"provider": "cohere", "model": "command-a-03-2025"},
                    ]
                }
            }
        )
        router, cfg = self.router()
        providers.mark_cooling(cfg, "gemini", minutes=30)
        seen = []
        router.ask("صلحلي الكود ده", client_factory=factory_for(seen))
        self.assertEqual([entry["provider"] for entry in seen], ["cohere"])
        self.assertEqual(seen[0]["model"], "command-a-03-2025")
        # والتوجيه بيقول إنه بعد عن المزود اللي في تبريد
        route = router.last_route_for("general")
        self.assertTrue(route["avoided_cooling"])
        self.assertIn("تبريد", route["why"])

    def test_a_cooling_primary_is_not_hit_on_every_message(self):
        self.map_file(
            {
                "routes": {
                    "code": [
                        {"provider": "gemini", "model": ""},
                        {"provider": "cohere", "model": ""},
                    ]
                }
            }
        )
        router, cfg = self.router()
        seen = []
        boom = ApiError("quota exceeded", 429)
        router.ask("صلحلي الكود", client_factory=factory_for(seen, {"gemini": boom}))
        self.assertEqual([entry["provider"] for entry in seen], ["gemini", "cohere"])
        # الرسالة اللي بعدها: مفيش لمسة تانية لـ gemini
        seen.clear()
        router.ask("كمّل في نفس الكود", client_factory=factory_for(seen, {"gemini": boom}))
        self.assertEqual([entry["provider"] for entry in seen], ["cohere"])

    def test_when_everything_is_cooling_it_still_tries(self):
        self.map_file({"routes": {"code": [{"provider": "gemini", "model": ""}]}})
        cfg = self.config()
        for name in ("gemini", "cohere", "zai"):
            providers.mark_cooling(cfg, name, minutes=30)
        seen = []
        text, name, _ = providers.complete(
            [{"role": "user", "content": "هاي"}], cfg, client_factory=factory_for(seen)
        )
        self.assertTrue(seen)
        self.assertEqual(name, "gemini")

    def test_cooling_clears(self):
        cfg = self.config()
        providers.mark_cooling(cfg, "gemini")
        providers.clear_cooling(cfg, "gemini")
        self.assertFalse(providers.is_cooling(cfg, "gemini"))


# ---------------------------------------------------------------- 4) الاختيار اليدوي
class OverrideTests(Base):
    def test_his_own_pick_wins_over_the_map(self):
        router, cfg = self.router()
        self.assertEqual(cfg.mode, "auto")
        cfg.use("cohere", "command-r7b-12-2024")
        seen = []
        router.ask("صلحلي الكود ده", client_factory=factory_for(seen))
        self.assertEqual(seen[0]["provider"], "cohere")
        self.assertEqual(seen[0]["model"], "command-r7b-12-2024")
        self.assertIn("اختيارك", router.last_route_for("general")["text"])

    def test_auto_again_returns_to_the_map(self):
        router, cfg = self.router()
        cfg.use("cohere", "command-r7b-12-2024")
        cfg.use_auto()
        self.assertEqual(cfg.mode, "auto")
        seen = []
        router.ask("صلحلي الكود ده", client_factory=factory_for(seen))
        self.assertEqual(seen[0]["provider"], "gemini")
        self.assertEqual(seen[0]["model"], "gemini-3.8-flash")

    def test_the_choice_survives_a_restart(self):
        cfg = self.config()
        cfg.use("cohere", "command-a-03-2025")
        again = self.config()
        self.assertEqual(again.mode, "manual")
        self.assertEqual((again.provider, again.model), ("cohere", "command-a-03-2025"))
        again.use_auto()
        self.assertEqual(self.config().mode, "auto")

    def test_a_role_with_its_own_model_wins(self):
        self.roles_path.write_text(
            json.dumps(
                {
                    "default": "general",
                    "roles": [
                        {"id": "general", "name": "نيكسورا", "prompt": "الأساسي"},
                        {
                            "id": "coder",
                            "name": "مبرمج",
                            "prompt": "كود",
                            "provider": "zai",
                            "model": "glm-4.7-flash",
                        },
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        router, _cfg = self.router()
        router.switch("coder")
        seen = []
        router.ask("صلحلي الكود", client_factory=factory_for(seen))
        self.assertEqual(seen[0]["provider"], "zai")
        self.assertEqual(seen[0]["model"], "glm-4.7-flash")
        self.assertIn("الموظف", router.last_route_for("coder")["text"])

    def test_every_kind_lands_on_its_own_model(self):
        router, _cfg = self.router()
        seen = []
        cases = {
            "اكتبلي سكريبت بايثون": "gemini-3.8-flash",
            "ترجملي الجملة دي": "gemini-3.8-flash",
            "لخصلي المقال ده": "gemini-3.8-flash",
            "اكتبلي بوست انستجرام": "gemini-3.8-flash",
            "هاي عامل ايه": "gemini-3.5-flash-lite",
        }
        for text, model in cases.items():
            seen.clear()
            router.ask(text, client_factory=factory_for(seen))
            self.assertEqual(seen[0]["model"], model, text)


# ---------------------------------------------------------------- 5) تثبيت الملفات
class RouteLabelTests(unittest.TestCase):
    def test_the_label_names_the_kind_and_the_model(self):
        info = {
            "mode": "auto",
            "kind": "code",
            "kind_label": "كود",
            "provider": "gemini",
            "model": "gemini-3.8-flash",
            "answered_provider": "gemini",
            "answered_model": "gemini-3.8-flash",
        }
        self.assertEqual(routing.describe_route(info), "كود ← gemini-3.8-flash")

    def test_a_fallback_says_so(self):
        info = {
            "mode": "auto",
            "kind_label": "كود",
            "answered_provider": "cohere",
            "answered_model": "command-a-03-2025",
            "fell_back": True,
        }
        self.assertEqual(routing.describe_route(info), "كود ← command-a-03-2025 (بديل)")

    def test_manual_and_pinned_modes(self):
        self.assertEqual(
            routing.describe_route({"mode": "manual", "answered_model": "command-a-03-2025"}),
            "اختيارك ← command-a-03-2025",
        )
        self.assertEqual(
            routing.describe_route({"mode": "pinned", "answered_model": "gemini-3.8-flash"}),
            "ملفات ← gemini-3.8-flash (مثبّت)",
        )

    def test_nothing_to_say_before_the_first_answer(self):
        self.assertEqual(routing.describe_route({}), "")
        self.assertEqual(routing.describe_route(None), "")

    def test_the_summary_lists_the_kinds(self):
        text = routing.summary_line(routing.RoutingMap(), ready=lambda n: True)
        for label in ("كود", "إيطالي/ترجمة", "تحليل طويل", "إبداع", "محادثة سريعة"):
            self.assertIn(label, text)

    def test_the_web_header_uses_the_route(self):
        project = Path(__file__).resolve().parent.parent
        app = (project / "nexora" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn("route.text", app)
        self.assertIn("info.selected", app)


class WebStateTests(Base):
    def setUp(self):
        super().setUp()
        self.httpd, self.url = webui.build_server(self.config(), port=0)
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def request(self, path, body=None):
        data = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.url.rstrip("/") + path, data=data)
        req.add_header("X-Nexora-Token", self.httpd.token)
        req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def state(self):
        req = urllib.request.Request(self.url.rstrip("/") + "/api/state")
        req.add_header("X-Nexora-Token", self.httpd.token)
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_the_ui_offers_auto(self):
        data = self.state()
        names = [option["name"] for option in data["provider"]["options"]]
        self.assertEqual(names[0], "auto")
        self.assertEqual(data["provider"]["mode"], "auto")
        self.assertEqual(data["provider"]["selected"], "auto")

    def test_picking_a_provider_and_going_back_to_auto(self):
        data = self.request("/api/provider", {"provider": "cohere", "model": "command-a-03-2025"})
        self.assertEqual(data["state"]["provider"]["selected"], "cohere")
        self.assertEqual(data["state"]["provider"]["mode"], "manual")
        data = self.request("/api/provider", {"provider": "auto", "model": None})
        self.assertEqual(data["state"]["provider"]["mode"], "auto")
        self.assertEqual(data["state"]["provider"]["selected"], "auto")

    def test_the_state_carries_the_last_route(self):
        self.httpd.session.router._routes["general"] = {
            "mode": "auto",
            "kind_label": "كود",
            "answered_model": "gemini-3.8-flash",
            "text": "كود ← gemini-3.8-flash",
        }
        data = self.state()
        self.assertEqual(data["route"]["text"], "كود ← gemini-3.8-flash")


class PhoneTests(Base):
    """التحكم من الموبايل: /auto و /route."""

    def setUp(self):
        super().setUp()
        self.env.write_text(
            "GEMINI_API_KEY=g\nCOHERE_API_KEY=c\nNEXORA_TELEGRAM_USER_ID=42\n",
            encoding="utf-8",
        )
        self.cfg = self.config()
        self.bot = _StubBot(self.cfg)

    def say(self, text):
        self.bot.handle_message({"chat": {"id": 1}, "from": {"id": 42}, "text": text})

    def test_auto_command_brings_back_the_routing(self):
        self.cfg.use("cohere", "command-a-03-2025")
        self.assertEqual(self.cfg.mode, "manual")
        self.say("/auto")
        self.assertEqual(self.cfg.mode, "auto")
        self.assertIn("التلقائي", self.bot.sent[-1]["text"])

    def test_route_shows_the_map(self):
        self.say("/route")
        text = self.bot.sent[-1]["text"]
        self.assertIn("كود", text)
        self.assertIn("gemini", text)

    def test_status_line_says_when_it_is_automatic(self):
        self.assertIn("تلقائي", providers.status_line(self.cfg))
        self.cfg.use("cohere")
        self.assertNotIn("تلقائي", providers.status_line(self.cfg))


class _StubBot(telegram.Bot):
    """بوت من غير تليجرام: بيسجل اللي كان هيتبعت."""

    def __init__(self, cfg):
        super().__init__(cfg)
        self.sent = []

    def send(self, chat_id, text, keyboard=None):
        self.sent.append({"chat_id": chat_id, "text": text, "keyboard": keyboard})

    def call(self, method, **params):
        return {"message_id": 1}


class EndToEndWebTests(Base):
    """رسالة حقيقية من الواجهة لحد الهيدر: مين رد وليه."""

    def setUp(self):
        super().setUp()
        self.seen = []
        self.httpd, self.url = webui.build_server(
            self.config(), port=0, client_factory=factory_for(self.seen)
        )
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def post(self, path, body):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.url.rstrip("/") + path, data=data)
        req.add_header("X-Nexora-Token", self.httpd.token)
        req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def state(self):
        req = urllib.request.Request(self.url.rstrip("/") + "/api/state")
        req.add_header("X-Nexora-Token", self.httpd.token)
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_a_code_question_says_which_model_answered(self):
        self.post("/api/send", {"text": "اكتبلي سكريبت بايثون"})
        for _ in range(200):
            data = self.state()
            if not data["busy"] and data["messages"]:
                break
            time.sleep(0.05)
        self.assertEqual(data["route"]["text"], "كود ← gemini-3.8-flash")
        self.assertEqual(self.seen[0]["model"], "gemini-3.8-flash")
        self.assertEqual(data["provider"]["selected"], "auto")

    def test_a_quick_chat_goes_to_the_fast_model(self):
        self.post("/api/send", {"text": "هاي عامل ايه"})
        for _ in range(200):
            data = self.state()
            if not data["busy"] and data["messages"]:
                break
            time.sleep(0.05)
        self.assertEqual(data["route"]["text"], "محادثة سريعة ← gemini-3.5-flash-lite")


if __name__ == "__main__":
    unittest.main()
