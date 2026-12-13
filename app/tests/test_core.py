"""Tests for the parts that don't need an API key."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, config, executor  # noqa: E402


class TestExtractJson(unittest.TestCase):
    def test_plain(self):
        plan = executor.extract_json('{"say": "تمام", "actions": []}')
        self.assertEqual(plan["say"], "تمام")

    def test_fenced(self):
        text = 'تفضل:\n```json\n{"say": "أهلا", "actions": []}\n```'
        self.assertEqual(executor.extract_json(text)["say"], "أهلا")

    def test_garbage_raises(self):
        with self.assertRaises(ValueError):
            executor.extract_json("مفيش JSON هنا خالص")


class TestPaths(unittest.TestCase):
    def test_escape_rejected(self):
        with self.assertRaises(ValueError):
            actions._files_path("../../windows/system32/evil.txt")

    def test_inside_ok(self):
        p = actions._files_path("notes/todo.txt")
        self.assertIn("nexora_files", str(p))


class TestExecutor(unittest.TestCase):
    def test_unknown_tool(self):
        _, results = executor.run_plan(
            {"say": "x", "actions": [{"tool": "hack_everything", "args": {}}]},
            confirm=lambda msg: "y",
        )
        self.assertIn("مش موجودة", results[0])

class TestTelegram(unittest.TestCase):
    def test_allowed_lock(self):
        from nexora import telegram

        self.assertTrue(telegram.allowed(12345, "12345"))
        self.assertFalse(telegram.allowed(99999, "12345"))
        self.assertFalse(telegram.allowed(12345, ""))

    def test_split_message(self):
        from nexora import telegram

        short = "رسالة قصيرة"
        self.assertEqual(telegram.split_message(short), [short])
        long_text = "سطر\n" * 3000
        chunks = telegram.split_message(long_text)
        self.assertTrue(all(len(c) <= 4000 for c in chunks))
        self.assertEqual("".join(c + "\n" for c in chunks).strip(), long_text.strip())


class TestConfig(unittest.TestCase):
    def test_env_parse(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".env"
            p.write_text(
                "# تعليق\nNEXORA_API_KEY=abc123\nNEXORA_MODEL=test-model\n",
                encoding="utf-8",
            )
            env = config.load_env(p)
            self.assertEqual(env["NEXORA_API_KEY"], "abc123")
            self.assertEqual(env["NEXORA_MODEL"], "test-model")


if __name__ == "__main__":
    unittest.main()
