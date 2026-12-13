"""اختبارات اختيار المزود والموديل — من غير نت ولا مفاتيح حقيقية."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import config as config_mod  # noqa: E402
from nexora import providers  # noqa: E402
from nexora.actions import TOOLS  # noqa: E402


class ApiError(Exception):
    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def reply(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


class FakeClient:
    """بديل بسيط لعميل OpenAI: كل مزود بياخد دالة بترجع رد أو ترفع خطأ."""

    def __init__(self, fn):
        self._fn = fn
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        return self._fn(**kwargs)


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        providers._FREE_CACHE["data"] = None

    def tearDown(self):
        self.tmp.cleanup()

    def make_config(self, env_lines=()):
        env_path = self.dir / ".env"
        env_path.write_text("\n".join(env_lines), encoding="utf-8")
        return config_mod.Config(env_path=env_path, state_path=self.dir / "state.json")

    # ---------- السجل ----------
    def test_registry_has_all_providers(self):
        for name in ("gemini", "openrouter", "cloudflare", "cohere", "zai"):
            spec = providers.PROVIDERS[name]
            self.assertTrue(spec.env_keys, name)
            self.assertTrue(spec.base_url.startswith("https://"), name)
            self.assertTrue(spec.signup_url.startswith("https://"), name)
            self.assertTrue(spec.key_steps, name)
            self.assertTrue(spec.free_tier, name)

    def test_no_provider_named_muse(self):
        # Muse (Meta) مدفوع بالتوكن مش فيه خطة مجانية، فمش موجود في الليستة.
        self.assertNotIn("muse", providers.PROVIDERS)

    def test_the_registry_is_the_reduced_surface(self):
        # 5.11: السجل بقى 27 أداة بس. أي أداة بتلمس ملفات أو برامج الجهاز
        # اتشالت من السجل، ومش المفروض ترجع بالغلط.
        self.assertEqual(len(TOOLS), 27)
        for name in (
            "open_website", "web_search", "summarize_page", "translate_text",
            "speak_italian", "set_italian_voice", "list_italian_voices",
            "try_italian_voice", "conjugate_verb", "define_word", "save_word",
            "review_words", "vocab_list", "vocab_quiz", "vocab_answers",
            "vocab_drill", "vocab_add", "set_timer", "list_timers", "cancel_timer",
            "morning_brief", "learn_lesson", "show_lessons", "role_edit",
            "routing_edit", "list_files", "screenshot",
        ):
            self.assertIn(name, TOOLS)
        for name in (
            "read_file", "write_file", "search_files", "explain_code_file",
            "create_project", "restore_backup", "find_program", "read_pc_file",
            "apply_change", "preview_change", "run_command", "open_app",
            "backup_folder", "yt_download", "book_download", "read_pdf",
            "pc_power", "update_nexora", "ask_sara", "install_requirements",
            "screenshot_to_telegram", "watch_folder",
        ):
            self.assertNotIn(name, TOOLS)

    # ---------- المفاتيح ----------
    def test_key_per_provider(self):
        cfg = self.make_config(
            [
                "GEMINI_API_KEY=g-key",
                "OPENROUTER_API_KEY=or-key",
                "CLOUDFLARE_API_TOKEN=cf-key",
                "CLOUDFLARE_ACCOUNT_ID=acc123",
                "COHERE_API_KEY=co-key",
                "ZAI_API_KEY=z-key",
            ]
        )
        self.assertEqual(providers.api_key("gemini", cfg), "g-key")
        self.assertEqual(providers.api_key("openrouter", cfg), "or-key")
        self.assertEqual(providers.api_key("cloudflare", cfg), "cf-key")
        self.assertEqual(providers.api_key("cohere", cfg), "co-key")
        self.assertEqual(providers.api_key("zai", cfg), "z-key")

    def test_legacy_key_works_for_gemini(self):
        cfg = self.make_config(["NEXORA_API_KEY=old-key"])
        self.assertEqual(providers.api_key("gemini", cfg), "old-key")

    def test_cloudflare_needs_account_id(self):
        cfg = self.make_config(["CLOUDFLARE_API_TOKEN=cf-key"])
        self.assertFalse(providers.is_ready("cloudflare", cfg))
        with self.assertRaises(providers.ProviderConfigError):
            providers.base_url("cloudflare", cfg)
        cfg2 = self.make_config(["CLOUDFLARE_API_TOKEN=cf-key", "CLOUDFLARE_ACCOUNT_ID=abc"])
        self.assertTrue(providers.is_ready("cloudflare", cfg2))
        self.assertIn("/accounts/abc/ai/v1", providers.base_url("cloudflare", cfg2))

    def test_base_urls(self):
        cfg = self.make_config([])
        self.assertEqual(
            providers.base_url("gemini", cfg),
            "https://generativelanguage.googleapis.com/v1beta/openai/",
        )
        self.assertEqual(providers.base_url("openrouter", cfg), "https://openrouter.ai/api/v1")
        self.assertEqual(providers.base_url("cohere", cfg), "https://api.cohere.ai/compatibility/v1")
        self.assertEqual(providers.base_url("zai", cfg), "https://api.z.ai/api/paas/v4/")

    # ---------- الاختيار ----------
    def test_default_provider_is_gemini_when_keys_exist(self):
        cfg = self.make_config(["GEMINI_API_KEY=a", "COHERE_API_KEY=b"])
        self.assertEqual(cfg.provider, "gemini")
        self.assertEqual(cfg.model, "gemini-3.8-flash")

    def test_env_provider_beats_auto(self):
        cfg = self.make_config(["COHERE_API_KEY=b", "NEXORA_PROVIDER=cohere"])
        self.assertEqual(cfg.provider, "cohere")
        self.assertEqual(cfg.model, "command-a-plus-05-2026")

    def test_state_beats_env(self):
        (self.dir / "state.json").write_text(
            json.dumps({"provider": "cohere", "model": "command-a-03-2025"}), encoding="utf-8"
        )
        cfg = self.make_config(["GEMINI_API_KEY=a", "NEXORA_PROVIDER=gemini"])
        self.assertEqual(cfg.provider, "cohere")
        self.assertEqual(cfg.model, "command-a-03-2025")

    def test_legacy_base_url_maps_to_provider(self):
        cfg = self.make_config(
            [
                "NEXORA_BASE_URL=https://openrouter.ai/api/v1",
                "NEXORA_API_KEY=x",
                "NEXORA_MODEL=some/model:free",
            ]
        )
        self.assertEqual(cfg.provider, "openrouter")
        self.assertEqual(cfg.model, "some/model:free")

    def test_use_saves_state(self):
        cfg = self.make_config(["GEMINI_API_KEY=a", "COHERE_API_KEY=b"])
        cfg.use("cohere", "command-r7b-12-2024")
        saved = json.loads((self.dir / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["provider"], "cohere")
        self.assertEqual(saved["model"], "command-r7b-12-2024")
        again = self.make_config(["GEMINI_API_KEY=a", "COHERE_API_KEY=b"])
        self.assertEqual(again.provider, "cohere")
        self.assertEqual(again.model, "command-r7b-12-2024")

    def test_use_rejects_unknown(self):
        cfg = self.make_config(["GEMINI_API_KEY=a"])
        with self.assertRaises(ValueError):
            cfg.use("nope")

    def test_fallbacks_skip_providers_without_keys(self):
        cfg = self.make_config(["GEMINI_API_KEY=a", "COHERE_API_KEY=b"])
        self.assertEqual(providers.attempt_order(cfg), ["gemini", "cohere"])

    # ---------- الرد والبدائل ----------
    def test_primary_answers(self):
        cfg = self.make_config(["GEMINI_API_KEY=a"])
        text, name, model = providers.complete(
            [{"role": "user", "content": "hi"}],
            cfg,
            client_factory=lambda n, c: FakeClient(lambda **kw: reply(f"من {n}")),
        )
        self.assertEqual((text, name, model), ("من gemini", "gemini", "gemini-3.8-flash"))

    def test_falls_back_when_primary_fails(self):
        cfg = self.make_config(["GEMINI_API_KEY=a", "COHERE_API_KEY=b"])
        providers._FREE_CACHE["data"] = ["free/model:free"]

        def factory(name, _cfg):
            if name == "gemini":
                return FakeClient(lambda **kw: (_ for _ in ()).throw(ApiError("unauthorized", 401)))
            return FakeClient(lambda **kw: reply("من cohere"))

        text, name, _model = providers.complete(
            [{"role": "user", "content": "hi"}], cfg, client_factory=factory
        )
        self.assertEqual(text, "من cohere")
        self.assertEqual(name, "cohere")

    def test_all_fail_gives_clear_message(self):
        cfg = self.make_config(["GEMINI_API_KEY=a", "COHERE_API_KEY=b"])
        providers._FREE_CACHE["data"] = ["free/model:free"]

        def factory(name, _cfg):
            code = 401 if name == "gemini" else 429
            return FakeClient(lambda **kw: (_ for _ in ()).throw(ApiError("boom", code)))

        with self.assertRaises(providers.ProviderError) as ctx:
            providers.complete([{"role": "user", "content": "hi"}], cfg, client_factory=factory)
        msg = str(ctx.exception)
        self.assertIn("Gemini", msg)
        self.assertIn("Cohere", msg)
        self.assertIn("المفتاح مش مقبول", msg)
        self.assertIn("حد الاستخدام خلص", msg)

    def test_json_mode_retry_when_unsupported(self):
        cfg = self.make_config(["GEMINI_API_KEY=a"])
        calls = []

        def fn(**kw):
            calls.append(kw)
            if "response_format" in kw:
                raise ApiError("response_format is not supported", 400)
            return reply('{"say": "تمام", "actions": []}')

        text, name, _ = providers.complete(
            [{"role": "user", "content": "hi"}],
            cfg,
            json_mode=True,
            client_factory=lambda n, c: FakeClient(fn),
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(name, "gemini")
        self.assertIn("تمام", text)

    def test_empty_reply_tries_next(self):
        cfg = self.make_config(["GEMINI_API_KEY=a", "COHERE_API_KEY=b"])
        providers._FREE_CACHE["data"] = ["free/model:free"]

        def factory(name, _cfg):
            if name == "gemini":
                return FakeClient(lambda **kw: reply("   "))
            return FakeClient(lambda **kw: reply("ok"))

        text, name, _ = providers.complete(
            [{"role": "user", "content": "hi"}], cfg, client_factory=factory
        )
        self.assertEqual((text, name), ("ok", "cohere"))

    # ---------- OpenRouter ----------
    def test_openrouter_free_models_filter(self):
        payload = {
            "data": [
                {"id": "a/free-model:free", "pricing": {"prompt": "0", "completion": "0"}},
                {"id": "b/paid-model", "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
                {"id": "c/zero-priced", "pricing": {"prompt": "0", "completion": "0"}},
            ]
        }

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return json.dumps(payload).encode("utf-8")

        original = providers.urllib.request.urlopen
        providers.urllib.request.urlopen = lambda *a, **k: FakeResponse()
        try:
            found = providers.openrouter_free_models(use_cache=False)
        finally:
            providers.urllib.request.urlopen = original
        self.assertIn("a/free-model:free", found)
        self.assertIn("c/zero-priced", found)
        self.assertNotIn("b/paid-model", found)

    # ---------- العرض ----------
    def test_describe_shows_all(self):
        cfg = self.make_config(["GEMINI_API_KEY=a"])
        text = providers.describe(cfg)
        for spec in providers.PROVIDERS.values():
            self.assertIn(spec.label, text)
        self.assertIn("ناقص", text)

    def test_no_keys_raises_helpful_error(self):
        cfg = self.make_config([])
        self.assertEqual(providers.available(cfg), [])
        with self.assertRaises(providers.ProviderError) as ctx:
            providers.complete([{"role": "user", "content": "hi"}], cfg)
        self.assertIn(".env", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
