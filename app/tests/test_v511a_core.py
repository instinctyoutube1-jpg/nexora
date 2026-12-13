"""اختبارات 5.11a: الشبكة، الإعلان عن المدخلات، الحد، الموافقة، والطبقات المشالة.

اللي بيتحقق هنا بالظبط:
- summarize_page مش بيقرا أي حاجة غير صفحات http/https عامة: لا file://، ولا
  localhost، ولا عنوان محلي أو داخلي، ولا تحويل على واحد منهم.
- summarize_page بيستأذن على الجهاز قبل ما يفتح أي صفحة.
- كل أداة معلنة مدخلاتها، وأي مدخل مش معلن بيترفض قبل التنفيذ (ده اللي كان
  بيسمح لـ url إنه يعدّي).
- الحد بقى nexora_files، مش فولدر البرنامج كله.
- الموافقة كلمة كاملة بس، وطلب الويب لازم boolean حقيقي.
- طبقات 5.10 اتشالت من الفولدر نفسه، مش بس من مسار التشغيل.
- مفيش أمر محلي ولا سطر في الشاشة بيوجّه المستخدم لباب مقفول.
- اللقطات ليها سياسة احتفاظ زي الصوت.
"""
import ast
import contextlib
import io
import inspect
import os
import sys
import tempfile
import time
import types
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, brain, commands, deps, executor, main, webpage, webui  # noqa: E402

BASE = Path(__file__).resolve().parent.parent
NEXORA = BASE / "nexora"

# الطبقات اللي اتقفلت في 5.11 واتشالت من الفولدر في 5.11a.
DELETED = [
    "inbox",
    "outbox",
    "updater",
    "staging",
    "engineer",
    "downloader",
    "books",
    "pdfread",
    "backup",
    "downloads_sort",
    "power",
    "watcher",
    "scope",
]

LEFTOVERS = [
    "_readable_path",
    "reveal_file",
    "_resolve_reveal",
    "_open_in_file_manager",
    "KNOWN_APPS",
    "BLOCKED_COMMAND_PARTS",
    "_safe_path",
]


def imports_of(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module:
                found.add(node.module.split(".")[-1])
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name.split(".")[-1])
    return found


# ---------------------------------------------------------------- الطبقات المشالة
class DeletedLayerTests(unittest.TestCase):
    def test_the_closed_layers_are_gone_from_the_folder(self):
        for name in DELETED:
            self.assertFalse((NEXORA / f"{name}.py").exists(), name)

    def test_no_module_imports_a_deleted_layer(self):
        for path in sorted(NEXORA.glob("*.py")):
            found = imports_of(path)
            for name in DELETED:
                self.assertNotIn(name, found, f"{path.name} لسه بيستورد {name}")

    def test_no_test_imports_a_deleted_layer(self):
        for path in sorted((BASE / "tests").glob("test_*.py")):
            found = imports_of(path)
            for name in DELETED:
                self.assertNotIn(name, found, f"{path.name} لسه بيستورد {name}")

    def test_the_leftover_helpers_are_gone_from_actions(self):
        for name in LEFTOVERS:
            self.assertFalse(hasattr(actions, name), name)


# ---------------------------------------------------------------- الروابط
class UrlSafetyTests(unittest.TestCase):
    PUBLIC = lambda self: (lambda host: ["93.184.216.34"])  # noqa: E731

    def test_file_and_other_schemes_are_refused(self):
        for url in (
            "file:///C:/Users/mostafa/notes.txt",
            "file:///etc/passwd",
            "ftp://example.com/x.zip",
            "javascript:alert(1)",
            "data:text/html,<h1>x</h1>",
            "",
        ):
            with self.assertRaises(webpage.UnsafeUrl, msg=url) as ctx:
                webpage.check_url(url, resolver=self.PUBLIC())
            self.assertIn("مش صفحة ويب عامة", str(ctx.exception), url)

    def test_local_and_private_addresses_are_refused(self):
        for url in (
            "http://localhost/admin",
            "http://LOCALHOST./admin",
            "http://127.0.0.1:8080/",
            "http://[::1]/",
            "http://10.0.0.5/",
            "http://172.16.4.4/",
            "http://192.168.1.1/",
            "http://169.254.169.254/latest/meta-data/",
            "http://100.64.0.1/",
            "http://100.127.255.254/",
            "http://198.18.0.5/",
            "http://0.0.0.0/",
            "http://printer.local/",
            "http://intranet.internal/",
            "http://nas.lan/",
            "http://user:pass@example.com/",
        ):
            with self.assertRaises(webpage.UnsafeUrl, msg=url):
                webpage.check_url(url, resolver=self.PUBLIC())

    def test_a_hostname_resolving_to_a_private_address_is_refused(self):
        with self.assertRaises(webpage.UnsafeUrl):
            webpage.check_url("http://example.com/", resolver=lambda host: ["10.1.2.3"])
        with self.assertRaises(webpage.UnsafeUrl):
            webpage.check_url(
                "http://example.com/", resolver=lambda host: ["93.184.216.34", "192.168.0.9"]
            )

    def test_a_name_that_cannot_be_resolved_is_refused_not_guessed(self):
        def boom(host):
            raise OSError("dns")

        with self.assertRaises(webpage.UnsafeUrl):
            webpage.check_url("http://example.com/", resolver=boom)
        with self.assertRaises(webpage.UnsafeUrl):
            webpage.check_url("http://example.com/", resolver=lambda host: [])

    def test_a_neighbour_of_the_cgnat_range_is_still_allowed(self):
        out = webpage.check_url("http://100.63.0.1/", resolver=lambda host: ["100.63.0.1"])
        self.assertEqual(out, "http://100.63.0.1/")

    def test_a_public_page_passes(self):
        out = webpage.check_url("https://it.wikipedia.org/wiki/Ciao", resolver=self.PUBLIC())
        self.assertEqual(out, "https://it.wikipedia.org/wiki/Ciao")

    def test_a_bare_domain_is_treated_as_https(self):
        out = webpage.check_url("it.wikipedia.org/wiki/Ciao", resolver=self.PUBLIC())
        self.assertTrue(out.startswith("https://"), out)

    def test_no_fetch_happens_for_a_refused_url(self):
        class Exploding:
            def open(self, *args, **kwargs):
                raise AssertionError("مفيش اتصال المفروض يحصل")

        for url in (
            "file:///C:/Users/mostafa/notes.txt",
            "http://127.0.0.1/",
            "http://localhost/",
            "http://192.168.1.10/x",
        ):
            with self.assertRaises(webpage.UnsafeUrl, msg=url):
                webpage.fetch_page_text(url, opener=Exploding())

    def test_a_redirect_to_a_private_address_is_refused(self):
        handler = webpage.SafeRedirectHandler(resolver=lambda host: ["127.0.0.1"])
        request = urllib.request.Request("http://example.com/")
        with self.assertRaises(webpage.UnsafeUrl):
            handler.redirect_request(request, None, 302, "Found", {}, "http://127.0.0.1/admin")
        with self.assertRaises(webpage.UnsafeUrl):
            handler.redirect_request(request, None, 302, "Found", {}, "file:///etc/passwd")

    def test_a_redirect_to_a_public_page_is_followed(self):
        handler = webpage.SafeRedirectHandler(resolver=lambda host: ["93.184.216.34"])
        request = urllib.request.Request("http://example.com/")
        followed = handler.redirect_request(
            request, None, 302, "Found", {}, "https://example.org/x"
        )
        self.assertIsNotNone(followed)

    def test_the_opener_carries_the_redirect_check(self):
        opener = webpage.build_opener(resolver=lambda host: ["93.184.216.34"])
        self.assertTrue(
            any(isinstance(item, webpage.SafeRedirectHandler) for item in opener.handlers)
        )

    def test_the_browser_tool_refuses_a_local_file(self):
        for url in ("file:///C:/Users/mostafa/notes.txt", "javascript:alert(1)"):
            with self.assertRaises(webpage.UnsafeUrl):
                webpage.check_browser_url(url)
        out = actions.TOOLS["open_website"]["fn"](url="file:///C:/Users/mostafa/notes.txt")
        self.assertIn("مش صفحة ويب عامة", out)


class SummarizePageTests(unittest.TestCase):
    def test_a_file_url_is_refused_without_reading_the_file(self):
        out = actions.TOOLS["summarize_page"]["fn"](
            url="file:///C:/Users/mostafa/notes.txt"
        )
        self.assertIn("مش صفحة ويب عامة", out)

    def test_a_localhost_url_is_refused(self):
        out = actions.TOOLS["summarize_page"]["fn"](url="http://localhost:8765/state")
        self.assertIn("مش صفحة ويب عامة", out)

    def test_it_asks_on_the_device_before_opening_anything(self):
        self.assertFalse(actions.TOOLS["summarize_page"]["safe"])
        plan = {
            "say": "",
            "actions": [{"tool": "summarize_page", "args": {"url": "https://example.com/"}}],
        }
        self.assertEqual(len(executor.needs_approval(plan)), 1)
        asked = []
        _, results = executor.run_plan(plan, confirm=lambda message: asked.append(message) or "n")
        self.assertEqual(len(asked), 1)
        self.assertIn("اتلغى", results[0])

    def test_a_refused_url_never_even_reaches_an_approval_prompt(self):
        """مفيش كارت موافقة على رابط ملف أو عنوان محلي: الرفض بيحصل قبل السؤال."""
        for url in (
            "file:///C:/Users/mostafa/notes.txt",
            "http://localhost:8765/state",
            "http://192.168.1.5/",
            "javascript:alert(1)",
        ):
            plan = {"say": "", "actions": [{"tool": "summarize_page", "args": {"url": url}}]}
            self.assertEqual(executor.needs_approval(plan), [], url)
            asked = []
            _, results = executor.run_plan(
                plan, confirm=lambda message: asked.append(message) or "y"
            )
            self.assertEqual(asked, [], url)
            self.assertIn("⛔", results[0], url)

    def test_the_shape_check_does_no_lookup(self):
        def boom(host):
            raise AssertionError("مفيش DNS المفروض يحصل هنا")

        # الفحص الشكلي مالوش أي resolver أصلًا، فمستحيل يعمل DNS.
        self.assertNotIn("resolver", inspect.signature(webpage.check_url_shape).parameters)
        self.assertEqual(
            webpage.check_url_shape("https://example.com/"), "https://example.com/"
        )
        with self.assertRaises(webpage.UnsafeUrl):
            webpage.check_url("http://example.com/", resolver=boom)

    def test_the_approval_card_names_the_page(self):
        card = executor.describe_action("summarize_page", {"url": "https://example.com/a"})
        self.assertIn("https://example.com/a", card)
        self.assertIn("هستأذن" if False else "هفتح", card)


# ---------------------------------------------------------------- المدخلات المعلنة
class DeclaredArgumentsTests(unittest.TestCase):
    def test_every_declared_argument_exists_in_the_function(self):
        for name, meta in actions.TOOLS.items():
            params = inspect.signature(meta["fn"]._fn).parameters
            for arg in meta["args"]:
                self.assertIn(arg, params, f"{name}.{arg}")

    def test_every_function_parameter_is_declared(self):
        for name, meta in actions.TOOLS.items():
            params = {
                key
                for key, value in inspect.signature(meta["fn"]._fn).parameters.items()
                if value.kind
                in (value.POSITIONAL_OR_KEYWORD, value.KEYWORD_ONLY)
            }
            self.assertEqual(sorted(params), sorted(meta["args"]), name)

    def test_an_undeclared_argument_is_refused_by_every_tool(self):
        for name in actions.TOOLS:
            out = str(actions.TOOLS[name]["fn"](bogus="x"))
            self.assertIn("مبتاخدش المدخلات دي", out, name)
            self.assertIn("bogus", out, name)

    def test_the_url_that_slipped_past_is_refused_now(self):
        """اللي كان بيحصل: url بيوصل لأداة مش بتاخده، فالحارس مش شايفه."""
        plan = {"say": "", "actions": [{"tool": "list_files", "args": {"url": "file:///etc/passwd"}}]}
        _, results = executor.run_plan(plan, confirm=lambda _m: "y")
        self.assertIn("مبتاخدش المدخلات دي", results[0])
        self.assertNotIn("passwd", results[0])

    def test_a_declared_argument_still_works(self):
        out = actions.TOOLS["list_files"]["fn"](path=".")
        self.assertNotIn("مبتاخدش", out)


# ---------------------------------------------------------------- الحد
class BoundaryTests(unittest.TestCase):
    def test_the_program_folder_is_outside_the_boundary(self):
        for path in (
            "..",
            "../roles.json",
            "../routing.json",
            "../.env",
            "../nexora/actions.py",
            "../README.md",
            "/etc/passwd",
            "C:\\Windows\\System32\\drivers\\etc\\hosts",
            "..\\..\\outside.txt",
            "~/outside.txt",
            "/tmp/outside.txt",
        ):
            blocked = actions.app_guard("list_files", {"path": path})
            self.assertIn("برّه الفولدر", blocked, path)

    def test_nexora_files_is_the_boundary(self):
        for path in (".", "notes/a.txt", "projects/demo/main.py", "screenshots"):
            self.assertEqual(actions.app_guard("list_files", {"path": path}), "", path)

    def test_no_tool_declares_config_paths(self):
        for name in actions.TOOLS:
            self.assertEqual(actions.allowed_config_files(name), (), name)

    def test_a_config_path_can_only_be_allowed_by_declaration(self):
        # role_edit بيكتب roles.json من غير ما ياخد مسار، فمفيش مسار إعداد مسموح لأي أداة.
        self.assertEqual(actions.CONFIG_FILES, ("roles.json", "routing.json"))
        self.assertIn(
            "برّه الفولدر", actions.app_guard("role_edit", {"path": "../roles.json"})
        )


# ---------------------------------------------------------------- الموافقة
class ApprovalTests(unittest.TestCase):
    def test_only_a_whole_word_approves(self):
        for word in ("y", "Y", "yes", "YES", "نعم", "تمام", "أيوه", "ايوه", "  نعم  "):
            self.assertTrue(executor.approved(word), word)
        for word in (
            "yes please",
            "yalla",
            "نعم أكيد",
            "نعم.",
            "true",
            "1",
            "",
            None,
            True,
            1,
        ):
            self.assertFalse(executor.approved(word), repr(word))

    def test_the_web_flag_must_be_a_real_boolean(self):
        self.assertIs(webui.approval_flag({"approve": True}), True)
        self.assertIs(webui.approval_flag({"approve": False}), False)
        for bad in ("false", "true", "0", "", 1, 0, None, "no"):
            self.assertIsNone(webui.approval_flag({"approve": bad}), repr(bad))

    def test_the_approve_endpoint_uses_the_flag(self):
        source = (NEXORA / "webui.py").read_text(encoding="utf-8")
        self.assertIn("approval_flag(data)", source)
        self.assertNotIn('bool(data.get("approve"))', source)


# ---------------------------------------------------------------- الأبواب المقفولة
class ClosedDoorCopyTests(unittest.TestCase):
    def test_the_banner_does_not_point_at_a_bricked_door(self):
        banner = main.BANNER
        self.assertNotIn("حدّث", banner)
        self.assertNotIn("حدث", banner)
        self.assertNotIn("مهندس", banner)
        self.assertNotIn("محمّل", banner)
        self.assertIn("يدوي", banner)

    def test_the_cli_prints_the_install_command_instead_of_installing(self):
        self.assertFalse(hasattr(deps, "install"))
        old_message = deps.message
        deps.message = lambda *a, **k: "ناقص: pkg-x"
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                main._offer_missing_packages(None)
        finally:
            deps.message = old_message
        self.assertIn("pip install -r requirements.txt", out.getvalue())

    def test_local_replies_never_call_a_closed_tool(self):
        for text in (
            "حدث",
            "حدّث https://example.com/nexora.zip",
            "اسأل سارة إزاي حالك",
            "اقرا pdf book.pdf",
            "سطّب الناقص",
        ):
            plan = commands.plan_for(text)
            self.assertIsNotNone(plan, text)
            self.assertEqual(plan["actions"], [], text)
            self.assertTrue(str(plan["say"]).strip(), text)

    def test_the_ui_assets_have_no_dead_inbox_card(self):
        for name in ("app.js", "index.html", "app.css"):
            text = (NEXORA / "web" / name).read_text(encoding="utf-8")
            self.assertNotIn("/api/inbox", text, name)
            self.assertNotIn("إنبوكس", text, name)
            self.assertNotIn("مهندس", text, name)
            self.assertNotIn("محمّل", text, name)

    def test_the_prompt_names_the_manual_update_and_the_page_rule(self):
        prompt = brain.build_system_prompt()
        self.assertIn("التحديث يدوي", prompt)
        self.assertIn("summarize_page", prompt)
        self.assertIn("localhost", prompt)


# ---------------------------------------------------------------- اللقطات
class LearnedRuleTests(unittest.TestCase):
    def test_a_lesson_asks_before_it_changes_every_later_reply(self):
        self.assertFalse(actions.TOOLS["learn_lesson"]["safe"])
        plan = {"say": "", "actions": [{"tool": "learn_lesson", "args": {"text": "اختصر"}}]}
        self.assertEqual(len(executor.needs_approval(plan)), 1)
        asked = []
        _, results = executor.run_plan(plan, confirm=lambda message: asked.append(message) or "n")
        self.assertEqual(len(asked), 1)
        self.assertIn("اتلغى", results[0])


class ScreenshotRetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def make(self, name, age=0):
        path = self.folder / name
        path.write_bytes(b"png")
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))
        return path

    def test_an_old_shot_is_removed(self):
        old = self.make("shot-20260101-120000.png", age=7200)
        fresh = self.make("shot-20260101-130000.png", age=60)
        removed = actions.prune_screenshots(self.folder)
        self.assertEqual([item.name for item in removed], [old.name])
        self.assertTrue(fresh.exists())

    def test_only_the_newest_twenty_stay(self):
        for index in range(25):
            self.make(f"shot-20260101-12{index:04d}.png", age=10 + index)
        actions.prune_screenshots(self.folder)
        left = sorted(item.name for item in self.folder.glob("shot-*.png"))
        self.assertEqual(len(left), actions.SCREENSHOT_KEEP)
        self.assertIn("shot-20260101-120000.png", left)  # الأحدث
        self.assertNotIn("shot-20260101-120024.png", left)  # الأقدم

    def test_a_user_image_is_never_touched(self):
        mine = self.make("my-photo.png", age=999999)
        other = self.make("notes.txt", age=999999)
        actions.prune_screenshots(self.folder)
        self.assertTrue(mine.exists())
        self.assertTrue(other.exists())

    def test_the_shot_tool_prunes_before_it_saves(self):
        old = self.make("shot-20260101-120000.png", age=7200)
        module = types.ModuleType("PIL")

        class FakeImage:
            def save(self, path):
                Path(path).write_bytes(b"png")

        class FakeGrab:
            @staticmethod
            def grab():
                return FakeImage()

        module.ImageGrab = FakeGrab
        saved = {name: sys.modules.get(name) for name in ("PIL", "PIL.ImageGrab")}
        sys.modules["PIL"] = module
        sys.modules["PIL.ImageGrab"] = module
        old_sandbox = actions.SANDBOX_DIR
        actions.SANDBOX_DIR = self.folder.parent / "nexora_files"
        (actions.SANDBOX_DIR / "screenshots").mkdir(parents=True, exist_ok=True)
        try:
            for item in (actions.SANDBOX_DIR / "screenshots").glob("*.png"):
                item.unlink()
            old.rename(actions.SANDBOX_DIR / "screenshots" / old.name)
            out = actions.screenshot()
        finally:
            actions.SANDBOX_DIR = old_sandbox
            for name, value in saved.items():
                if value is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value
        self.assertIn("اللقطة جاهزة", out)
        left = [item.name for item in (self.folder.parent / "nexora_files" / "screenshots").glob("*.png")]
        self.assertEqual(len(left), 1)
        self.assertNotIn(old.name, left)


if __name__ == "__main__":
    unittest.main()
