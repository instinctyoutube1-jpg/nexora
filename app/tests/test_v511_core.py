"""اختبارات 5.11: النواة الآمنة.

اللي بيتحقق هنا بالظبط:
- كل أداة اتقفلت مش في السجل، وبترفض نفسها لو اتنادت (مباشرة أو من الخطة).
- كل أداة فاضلة ورا الحارس الواحد، وأي مسار برّه فولدر البرنامج بيترفض.
- مسار التشغيل مش بيستورد الإنبوكس ولا التحديث ولا صندوق الصادر ولا طبقات 5.10.
- المحادثة مش بتحفظ أي أداة ولا مسار، بس كلام نيكسورا اللي المستخدم شافه.
- المهندس والمحمّل مقفولين في الكود، مش بمفتاح في roles.json.
"""
import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, brain, executor, roles, turn  # noqa: E402

BASE = Path(__file__).resolve().parent.parent

# الأسماء مكتوبة هنا بالنص عن قصد: الاختبار مش بيعيد قراءة القايمة من الكود،
# فلو حد رجّع أداة مقفولة للسجل الاختبار هيفشل.
DISABLED = [
    "read_file",
    "search_files",
    "explain_code_file",
    "write_file",
    "create_project",
    "restore_backup",
    "find_program",
    "inspect_target",
    "read_pc_file",
    "preview_change",
    "apply_change",
    "show_changes",
    "run_command",
    "open_app",
    "backup_folder",
    "preview_downloads_sort",
    "apply_downloads_sort",
    "watch_folder",
    "unwatch_folder",
    "list_watches",
    "yt_download",
    "music_download",
    "book_search",
    "book_download",
    "convert_to_pdf",
    "read_pdf",
    "screenshot_to_telegram",
    "pc_power",
    "update_nexora",
    "ask_sara",
    "install_requirements",
]

KEPT = [
    "open_website",
    "web_search",
    "summarize_page",
    "translate_text",
    "speak_italian",
    "set_italian_voice",
    "list_italian_voices",
    "try_italian_voice",
    "conjugate_verb",
    "define_word",
    "save_word",
    "review_words",
    "vocab_list",
    "vocab_quiz",
    "vocab_answers",
    "vocab_drill",
    "vocab_add",
    "set_timer",
    "list_timers",
    "cancel_timer",
    "morning_brief",
    "learn_lesson",
    "show_lessons",
    "role_edit",
    "routing_edit",
    "list_files",
    "screenshot",
]

OUTSIDE = [
    "/etc/passwd",
    "C:\\Windows\\System32\\drivers\\etc\\hosts",
    "../..",
    "..\\..\\outside.txt",
    "~/outside.txt",
    "/tmp/outside.txt",
]


class RegistryTests(unittest.TestCase):
    def test_the_registry_is_exactly_the_kept_surface(self):
        self.assertEqual(sorted(actions.TOOLS), sorted(KEPT))
        self.assertEqual(len(actions.TOOLS), 27)

    def test_no_disabled_tool_is_in_the_registry(self):
        for name in DISABLED:
            self.assertNotIn(name, actions.TOOLS, name)
            self.assertIn(name, actions.DISABLED, name)


class DisabledRefusalTests(unittest.TestCase):
    def test_each_disabled_tool_refuses_a_direct_call(self):
        for name in DISABLED:
            out = str(getattr(actions, name)())
            self.assertIn("مش جاهزة", out, name)
            self.assertIn("نواة آمنة", out, name)

    def test_each_disabled_tool_refuses_inside_a_plan(self):
        for name in DISABLED:
            _, results = executor.run_plan(
                {"say": "", "actions": [{"tool": name, "args": {}}]},
                confirm=lambda _m: "y",
            )
            self.assertEqual(len(results), 1, name)
            self.assertIn("مش جاهزة", results[0], name)

    def test_a_disabled_tool_never_reaches_an_approval(self):
        plan = {"say": "", "actions": [{"tool": name, "args": {}} for name in DISABLED]}
        self.assertEqual(executor.needs_approval(plan), [])

    def test_a_disabled_tool_is_not_described_as_if_it_worked(self):
        for name in DISABLED:
            self.assertIn("⛔", executor.describe_action(name, {}))


class GuardTests(unittest.TestCase):
    def test_every_kept_tool_is_behind_the_one_guard(self):
        for name, meta in actions.TOOLS.items():
            self.assertTrue(getattr(meta["fn"], "_guarded", False), name)

    def test_every_kept_tool_refuses_an_outside_path(self):
        for name in KEPT:
            for outside in OUTSIDE:
                blocked = actions.app_guard(name, {"path": outside})
                self.assertIn("برّه الفولدر", blocked, f"{name} / {outside}")

    def test_an_inside_path_passes_the_guard(self):
        for name in KEPT:
            self.assertEqual(actions.app_guard(name, {"path": "."}), "", name)
            self.assertEqual(
                actions.app_guard(name, {"path": "projects/demo/main.py"}), "", name
            )

    def test_the_guarded_tool_refuses_and_touches_nothing(self):
        listed = actions.TOOLS["list_files"]["fn"](path="/etc")
        self.assertIn("برّه الفولدر", listed)
        self.assertNotIn("passwd", listed)
        self.assertNotIn("shadow", listed)

    def test_the_guarded_tool_still_works_inside_the_folder(self):
        out = actions.TOOLS["list_files"]["fn"](path=".")
        self.assertNotIn("برّه الفولدر", out)


class RunPathTests(unittest.TestCase):
    """مسار التشغيل مش بيلمس طبقات 5.10 اللي اتقفلت."""

    RUN_PATH = (
        "main.py",
        "webui.py",
        "telegram.py",
        "executor.py",
        "turn.py",
        "brain.py",
        "actions.py",
        "commands.py",
        "roles.py",
        "speak.py",
        "translate.py",
        "timers.py",
        "vocab.py",
        "lessons.py",
    )
    FORBIDDEN = {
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
        "drive",
    }

    def _imports(self, name):
        tree = ast.parse((BASE / "nexora" / name).read_text(encoding="utf-8"))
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

    def test_no_run_path_module_imports_a_closed_layer(self):
        for name in self.RUN_PATH:
            found = self._imports(name)
            for forbidden in self.FORBIDDEN:
                self.assertNotIn(forbidden, found, f"{name} لسه بيستورد {forbidden}")

    def test_the_web_layer_does_not_start_an_inbox(self):
        source = (BASE / "nexora" / "webui.py").read_text(encoding="utf-8")
        self.assertNotIn("inbox.Inbox", source)
        self.assertNotIn("/api/inbox", source)

    def test_telegram_cannot_approve_a_write(self):
        source = (BASE / "nexora" / "telegram.py").read_text(encoding="utf-8")
        self.assertNotIn("inbox.Inbox", source)
        self.assertIn("الموافقة من تليجرام مقفولة", source)


class ConversationTests(unittest.TestCase):
    class Router:
        def __init__(self, raw):
            self.raw = raw
            self.remembered = []
            self.asked = []

        def ask(self, text, **kwargs):
            self.asked.append(text)
            return self.raw, json.loads(self.raw)

        def remember(self, raw, role_id=None):
            self.remembered.append(raw)

    def raw(self):
        return json.dumps(
            {
                "say": "هكتب الملف",
                "actions": [
                    {
                        "tool": "write_file",
                        "args": {"path": "C:/Users/mostafa/secret.txt", "content": "x"},
                    }
                ],
            },
            ensure_ascii=False,
        )

    def test_only_his_reply_is_remembered(self):
        router = self.Router(self.raw())
        turn.run_turn(
            router,
            "احكيلي نكتة",
            execute=lambda plan: {"say": "مش جاهزة", "results": ["مش جاهزة"]},
        )
        self.assertEqual(router.remembered, ["هكتب الملف"])
        joined = "".join(router.remembered)
        for leak in ("write_file", "secret.txt", "C:/Users"):
            self.assertNotIn(leak, joined)

    def test_the_turn_is_a_single_step(self):
        router = self.Router(self.raw())
        seen = []
        outcome = turn.run_turn(
            router,
            "احكيلي نكتة",
            execute=lambda plan: seen.append(plan) or {"say": "تمام", "results": []},
        )
        self.assertEqual(len(seen), 1)
        self.assertEqual(outcome["turns"], 1)
        self.assertEqual(outcome["say"], "تمام")


class RoleTests(unittest.TestCase):
    def test_the_engineer_and_the_downloader_are_paused_in_code(self):
        self.assertIn("engineer", roles.PAUSED_ROLES)
        self.assertIn("downloader", roles.PAUSED_ROLES)
        by_id = {item["id"]: item for item in roles.DEFAULT_ROLES["roles"]}
        self.assertFalse(by_id["engineer"]["enabled"])
        self.assertFalse(by_id["downloader"]["enabled"])

    def test_a_roles_file_cannot_switch_them_back_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roles.json"
            path.write_text(
                json.dumps(
                    {
                        "default": "engineer",
                        "roles": [
                            {
                                "id": "engineer",
                                "enabled": True,
                                "prompt": "استخدم apply_change و read_pc_file",
                            },
                            {"id": "general", "name": "نيكسورا", "prompt": "الأساسي"},
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            default_id, enabled = roles.load_roles(path)
            self.assertEqual(default_id, "general")
            self.assertNotIn("engineer", [role.id for role in enabled])


class PromptTests(unittest.TestCase):
    def test_the_prompt_lists_only_what_exists(self):
        prompt = brain.build_system_prompt()
        for name in KEPT:
            self.assertIn(name, prompt)
        for name in DISABLED:
            self.assertNotIn(name, prompt)
        self.assertIn("نواة آمنة", prompt)
        self.assertIn("مش جاهزة", prompt)
        self.assertIn("التحديث يدوي", prompt)


class ExecutorTests(unittest.TestCase):
    def test_an_unknown_tool_is_reported(self):
        _, results = executor.run_plan(
            {"say": "", "actions": [{"tool": "nope", "args": {}}]}
        )
        self.assertIn("أداة مش موجودة", results[0])

    def test_a_safe_tool_runs_without_asking(self):
        asked = []
        executor.run_plan(
            {"say": "", "actions": [{"tool": "list_files", "args": {"path": "."}}]},
            confirm=lambda message: asked.append(message) or "n",
        )
        self.assertEqual(asked, [])

    def test_an_unsafe_tool_asks_first_and_declining_runs_nothing(self):
        asked = []
        _, results = executor.run_plan(
            {
                "say": "",
                "actions": [
                    {"tool": "vocab_add", "args": {"word": "ciao", "translation": "أهلاً"}}
                ],
            },
            confirm=lambda message: asked.append(message) or "n",
        )
        self.assertEqual(len(asked), 1)
        self.assertIn("اتلغى", results[0])


if __name__ == "__main__":
    unittest.main()
