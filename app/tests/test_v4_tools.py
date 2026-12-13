"""اختبارات أدوات النسخة 4 في السجل: التسجيل، الاستئذان، ونص الموافقة."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, brain, executor  # noqa: E402

# 5.11: السجل اتقلّص. دي الأدوات اللي فاضلة، ودي اللي اتشالت خالص.
KEPT_SAFE = [
    "list_files",
    "set_timer",
    "list_timers",
    "cancel_timer",
    "vocab_list",
    "vocab_quiz",
    "vocab_answers",
    "vocab_drill",
    "morning_brief",
    "show_lessons",
    "translate_text",
    "conjugate_verb",
    "define_word",
    "save_word",
    "review_words",
    "speak_italian",
    "set_italian_voice",
    "list_italian_voices",
    "try_italian_voice",
    "open_website",
    "web_search",
]
KEPT_UNSAFE = ["vocab_add", "role_edit", "routing_edit", "screenshot", "summarize_page",
              "learn_lesson"]
GONE = [
    "find_program",
    "inspect_target",
    "read_pc_file",
    "preview_change",
    "show_changes",
    "book_search",
    "apply_change",
    "restore_backup",
    "yt_download",
    "music_download",
    "book_download",
    "convert_to_pdf",
]


class RegistryTests(unittest.TestCase):
    def test_new_tools_registered(self):
        for name in KEPT_SAFE + KEPT_UNSAFE:
            self.assertIn(name, actions.TOOLS, name)
        for name in GONE:
            self.assertNotIn(name, actions.TOOLS, name)

    def test_safety_flags(self):
        for name in KEPT_SAFE:
            self.assertTrue(actions.TOOLS[name]["safe"], name)
        for name in KEPT_UNSAFE:
            self.assertFalse(actions.TOOLS[name]["safe"], name)

    def test_every_tool_has_desc_and_args(self):
        for name, meta in actions.TOOLS.items():
            self.assertTrue(meta["desc"].strip(), name)
            self.assertIsInstance(meta["args"], dict, name)

    def test_system_prompt_explains_the_new_flows(self):
        prompt = brain.build_system_prompt("عام")
        for name in KEPT_SAFE + KEPT_UNSAFE:
            self.assertIn(name, prompt)
        for name in GONE:
            self.assertNotIn(name, prompt)
        self.assertIn("نواة آمنة", prompt)


if __name__ == "__main__":
    unittest.main()
