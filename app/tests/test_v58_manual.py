"""اختبارات النسخة اليدوية (5.8): الافتراضيات المقفولة، الموافقة على البايتات،
خصوصية أوامر الشات المحلية، صندوق الصادر، المنبّهات، والنقل side-by-side."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "tools"))

from nexora import (  # noqa: E402
    actions,
    profile,
    speak,
    commands,
    config as config_mod,
    executor,
    notify,
    roles,
    turn,
    webui,
)

try:  # أداة النقل مش جزء من البناء المسلّم، فاختباراتها بتتخطّى لو مش موجودة
    import migrate_manual  # noqa: E402
except Exception:  # pragma: no cover
    migrate_manual = None


def make_zip(path, version="5.8.0", extra=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("nexora/nexora/__init__.py", f'__version__ = "{version}"\n')
        archive.writestr("nexora/nexora/main.py", f"# main {version}\n")
        archive.writestr("nexora/nexora/actions.py", "# actions\n")
        archive.writestr("nexora/requirements.txt", "openai\n")
        for name, data in (extra or {}).items():
            archive.writestr(f"nexora/{name}", data)
    return path


def reply(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


class FakeClient:
    def __init__(self, fn):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=fn))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.install = self.base / "install"
        (self.install / "nexora").mkdir(parents=True)
        (self.install / "nexora" / "__init__.py").write_text(
            '__version__ = "5.7.0"\n', encoding="utf-8"
        )
        (self.install / "nexora" / "main.py").write_text("# old main\n", encoding="utf-8")
        self.env = self.base / ".env"
        self.env.write_text("GEMINI_API_KEY=g\n", encoding="utf-8")
        self.cfg = config_mod.Config(env_path=self.env, state_path=self.base / "state.json")
        self._old_sandbox = actions.SANDBOX_DIR
        self._old_config = getattr(actions, "_CONFIG", None)
        actions.SANDBOX_DIR = self.install / "nexora_files"
        actions.SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
        actions.configure(self.cfg)
        actions._TIMER_MANAGER = None

    def tearDown(self):
        actions.SANDBOX_DIR = self._old_sandbox
        actions._CONFIG = self._old_config
        actions._TIMER_MANAGER = None
        self.tmp.cleanup()

    def enable(self, text):
        self.env.write_text(text, encoding="utf-8")
        self.cfg = config_mod.Config(env_path=self.env, state_path=self.base / "state.json")
        actions.configure(self.cfg)
        return self.cfg


# ---------------------------------------------------------------- الافتراضيات
class LocalCommandPrivacyTests(Base):
    def test_a_local_command_is_recognised(self):
        self.assertTrue(commands.looks_local("اتعلم: متقولش لحد"))
        self.assertTrue(commands.looks_local("حدث https://x.test/a.zip?id=1"))
        self.assertFalse(commands.looks_local("ازيك عامل ايه"))

    def test_the_history_scrub_replaces_commands_with_a_marker(self):
        messages = [
            {"role": "assistant", "content": "اتعلم: سري"},
            {"role": "user", "content": "سؤال عادي"},
        ]
        clean = roles._scrub_history(messages, current="سؤال عادي")
        self.assertEqual(clean[0]["content"], commands.LOCAL_MARKER)
        self.assertEqual(clean[1]["content"], "سؤال عادي")

    def test_a_remembered_command_never_reaches_the_provider(self):
        seen = {}

        def fn(**kw):
            seen["messages"] = kw["messages"]
            return reply('{"say": "تمام", "actions": []}')

        router = roles.Router(self.cfg, self.base / "roles.json")
        router.remember("اتعلم: حاجة خاصة جدا")
        router.ask("سؤال عادي", client_factory=lambda n, c: FakeClient(fn))
        dumped = json.dumps(seen["messages"], ensure_ascii=False)
        self.assertNotIn("حاجة خاصة جدا", dumped)
        self.assertIn(commands.LOCAL_MARKER, dumped)

    def test_the_turn_stores_the_marker_not_the_command(self):
        class FakeRouter:
            def __init__(self):
                self.asked = []
                self.remembered = []

            def ask(self, text, **kwargs):
                self.asked.append(text)
                return '{"say": "x", "actions": []}', {"say": "x", "actions": []}

            def remember(self, raw, role_id=None):
                self.remembered.append(raw)

        router = FakeRouter()
        turn.run_turn(
            router,
            "اتعلم: متقولش لحد",
            lambda plan: {"say": "", "results": [], "records": [], "pending": None},
        )
        self.assertEqual(router.asked, [])
        self.assertEqual(router.remembered, [commands.LOCAL_MARKER])


# ---------------------------------------------------------------- صندوق الصادر
class PerInstallAudioTests(Base):
    """فولدر الصوت المؤقت لازم يكون لكل تركيب لوحده، ومحدش ينضّف بتاع التاني."""

    def test_two_installs_get_different_folders(self):
        first = self.base / "nexora-a"
        second = self.base / "nexora-b"
        first.mkdir()
        second.mkdir()
        old_root = speak.INSTALL_ROOT
        old_tmp = tempfile.tempdir
        tempfile.tempdir = str(self.base / "tmp")
        (self.base / "tmp").mkdir()
        try:
            speak.INSTALL_ROOT = first
            name_a, root_a = speak.temp_audio_name(), speak.audio_root()
            speak.INSTALL_ROOT = second
            name_b, root_b = speak.temp_audio_name(), speak.audio_root()
        finally:
            speak.INSTALL_ROOT = old_root
            tempfile.tempdir = old_tmp
        self.assertNotEqual(name_a, name_b)
        self.assertNotEqual(root_a, root_b)
        self.assertIn(name_a, str(root_a))
        self.assertIn(name_b, str(root_b))

    def test_pruning_one_install_leaves_the_other_clips(self):
        old_tmp = tempfile.tempdir
        tempfile.tempdir = str(self.base / "tmp")
        (self.base / "tmp").mkdir()
        old_root = speak.INSTALL_ROOT
        try:
            speak.INSTALL_ROOT = self.base / "nexora-a"
            root_a = speak.audio_root()
            clip_a = root_a / "it-20260101-120000-ciao.mp3"
            clip_a.write_bytes(b"a")
            speak.INSTALL_ROOT = self.base / "nexora-b"
            root_b = speak.audio_root()
            clip_b = root_b / "it-20260101-120000-ciao.mp3"
            clip_b.write_bytes(b"b")
            # التنضيف بيحصل من التركيب الجديد: مش بيلمس بتاع التركيب القديم.
            speak.INSTALL_ROOT = self.base / "nexora-b"
            old_age = speak.max_age
            speak.max_age = lambda config=None: 0
            try:
                speak.sweep_all()
            finally:
                speak.max_age = old_age
        finally:
            speak.INSTALL_ROOT = old_root
            tempfile.tempdir = old_tmp
        self.assertFalse(clip_b.exists())
        self.assertTrue(clip_a.exists())
        self.assertEqual(clip_a.read_bytes(), b"a")


class TimerAlertTests(Base):
    def setUp(self):
        super().setUp()
        self.spoken = []
        self.sent = []
        self.desktop = []
        self._old_send = actions._send_telegram
        self._old_desktop = notify.notify_desktop
        actions._send_telegram = lambda text=None, photo_path=None, caption=None: (
            self.sent.append(text) or True
        )
        notify.notify_desktop = lambda title, message: self.desktop.append((title, message))

    def tearDown(self):
        actions._send_telegram = self._old_send
        notify.notify_desktop = self._old_desktop
        super().tearDown()

    def write_overdue(self):
        path = actions.SANDBOX_DIR / "timers.json"
        path.write_text(
            json.dumps(
                {"timers": [{"id": 1, "fires_at": time.time() - 600, "message": "اشرب مية"}]},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def test_a_restored_timer_stays_local_and_silent(self):
        self.write_overdue()
        actions.start_timers()
        time.sleep(0.4)
        self.assertEqual(self.sent, [])
        self.assertTrue(self.desktop)

    def test_the_alert_switch_only_follows_the_owner(self):
        """المفتاح الوحيد اللي بيفتح تنبيه الشبكة: NEXORA_TIMER_ALERTS."""
        self.assertFalse(actions._timer_alerts_on())
        self.enable("GEMINI_API_KEY=g\nNEXORA_TIMER_ALERTS=on\n")
        self.assertTrue(actions._timer_alerts_on())
        self.enable("GEMINI_API_KEY=g\nNEXORA_TIMER_ALERTS=off\n")
        self.assertFalse(actions._timer_alerts_on())


# ---------------------------------------------------------------- النقل side-by-side
@unittest.skipIf(migrate_manual is None, "أداة النقل مش في البناء المسلّم")
class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.old = self.base / "nexora-old"
        (self.old / "nexora").mkdir(parents=True)
        (self.old / "nexora" / "__init__.py").write_text('__version__ = "5.7.0"\n', encoding="utf-8")
        (self.old / ".env").write_text("GEMINI_API_KEY=old\n", encoding="utf-8")
        (self.old / "roles.json").write_text('{"roles": []}', encoding="utf-8")
        (self.old / "routing.json").write_text('{"old": true}', encoding="utf-8")
        (self.old / ".nexora_translate.json").write_text('{"last": "ciao"}', encoding="utf-8")
        files = self.old / "nexora_files"
        (files / "audio").mkdir(parents=True)
        (files / "backups").mkdir(parents=True)
        (files / "italian_vocab.json").write_text("{}", encoding="utf-8")
        (files / "timers.json").write_text('{"timers": []}', encoding="utf-8")
        (files / "audio" / "it-20260101-120000-abc.mp3").write_bytes(b"ID3")
        (files / "backups" / "old.zip").write_bytes(b"PK")
        (self.old / "docs").mkdir()
        (self.old / "docs" / "mine.md").write_text("ملاحظاتي", encoding="utf-8")
        self.new = self.base / "nexora-new"
        (self.new / "nexora").mkdir(parents=True)
        (self.new / "nexora" / "__init__.py").write_text('__version__ = "5.8.0"\n', encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_it_copies_the_user_data_and_leaves_the_old_folder_alone(self):
        before = {
            path: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in self.old.rglob("*")
            if path.is_file()
        }
        result = migrate_manual.run(self.old, self.new)
        copied = {Path(name).name for name in result["copied"]}
        for wanted in (
            ".env",
            "roles.json",
            ".nexora_translate.json",
            "italian_vocab.json",
            "timers.json",
            "mine.md",
        ):
            self.assertIn(wanted, copied)
        self.assertNotIn("it-20260101-120000-abc.mp3", copied)
        self.assertNotIn("old.zip", copied)
        self.assertEqual(
            (self.new / ".env").read_text(encoding="utf-8"), "GEMINI_API_KEY=old\n"
        )
        after = {
            path: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in self.old.rglob("*")
            if path.is_file()
        }
        self.assertEqual(before, after)

    def test_an_existing_file_is_never_overwritten(self):
        (self.new / ".env").write_text("GEMINI_API_KEY=new\n", encoding="utf-8")
        result = migrate_manual.run(self.old, self.new)
        self.assertEqual(
            (self.new / ".env").read_text(encoding="utf-8"), "GEMINI_API_KEY=new\n"
        )
        self.assertTrue(any(name == ".env" for name, _why in result["skipped"]))

    def test_it_refuses_a_synced_or_nested_destination(self):
        synced = self.base / "My Drive" / "nexora"
        (synced / "nexora").mkdir(parents=True)
        (synced / "nexora" / "__init__.py").write_text("", encoding="utf-8")
        with self.assertRaises(migrate_manual.MigrationError):
            migrate_manual.run(self.old, synced)
        migrate_manual.run(self.old, synced, allow_synced=True)
        with self.assertRaises(migrate_manual.MigrationError):
            migrate_manual.run(self.old, self.old / "inner")

    def test_a_shipped_default_is_replaced_but_a_customised_file_is_not(self):
        (self.new / "roles.json").write_text('{"default": "general", "roles": []}', encoding="utf-8")
        (self.new / "routing.json").write_text('{"mine": true}', encoding="utf-8")
        defaults = self.base / "defaults.json"
        defaults.write_text(
            json.dumps(
                {
                    "roles.json": hashlib.sha256(
                        (self.new / "roles.json").read_bytes()
                    ).hexdigest()
                }
            ),
            encoding="utf-8",
        )
        old_file = migrate_manual.DEFAULTS_FILE
        migrate_manual.DEFAULTS_FILE = defaults
        try:
            result = migrate_manual.run(self.old, self.new)
        finally:
            migrate_manual.DEFAULTS_FILE = old_file
        self.assertEqual(
            (self.new / "roles.json").read_text(encoding="utf-8"),
            (self.old / "roles.json").read_text(encoding="utf-8"),
        )
        self.assertIn("roles.json", result["replaced"])
        # routing.json في النسخة الجديدة معدّل (مش الافتراضي): بيتسيب زي ما هو
        self.assertEqual((self.new / "routing.json").read_text(encoding="utf-8"), '{"mine": true}')
        self.assertTrue(any(name == "routing.json" for name, _why in result["skipped"]))

    def test_a_dry_run_writes_nothing(self):
        result = migrate_manual.run(self.old, self.new, dry_run=True)
        self.assertTrue(result["copied"])
        self.assertFalse((self.new / ".env").exists())


if __name__ == "__main__":
    unittest.main()
