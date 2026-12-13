"""اختبارات 5.4 (٢): الصوت في فولدر مؤقت، وبيمسح ملفاته هو بس.

القاعدة اللي المستخدم شدّد عليها: نيكسورا يمسح **بس** الملفات اللي هو عملها
بالاسم المولّد (it-YYYYMMDD-HHMMSS-<slug>.mp3) وجوا فولدر الصوت. أي حاجة
تانية (أغنية، ملف mp3 بره النمط، أي ملف في المشروع) مش بتتلمس أبدًا.
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, speak  # noqa: E402
from nexora import config as config_mod  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.audio = self.base / "audio"
        self.audio.mkdir(parents=True, exist_ok=True)
        self.legacy = self.base / "nexora_files" / "audio"
        self.legacy.mkdir(parents=True, exist_ok=True)
        self.cfg = config_mod.Config(
            env_path=self.base / ".env", state_path=self.base / "state.json"
        )
        self._old_sandbox = actions.SANDBOX_DIR
        actions.SANDBOX_DIR = self.base / "nexora_files"
        actions.configure(self.cfg)
        self._old_playing = dict(speak._PLAYING)
        speak._PLAYING["path"] = ""
        speak._PLAYING["proc"] = None
        self._old_root = speak.audio_root
        self._old_legacy = speak.legacy_dir
        speak.audio_root = lambda: self.audio
        speak.legacy_dir = lambda: self.legacy
        os.environ.pop(speak.MAX_AGE_ENV, None)

    def tearDown(self):
        speak.audio_root = self._old_root
        speak.legacy_dir = self._old_legacy
        speak._PLAYING.update(self._old_playing)
        os.environ.pop(speak.MAX_AGE_ENV, None)
        actions.SANDBOX_DIR = self._old_sandbox
        self.tmp.cleanup()

    def generated(self, folder, count, age=7200, start=0, tag=0):
        folder = Path(folder)
        made = []
        for index in range(count):
            number = index + tag
            path = folder / f"it-20260101-0000{number:02d}-clip-{number:02d}.mp3"
            path.write_bytes(b"ID3")
            stamp = time.time() - age + start + index
            os.utime(path, (stamp, stamp))
            made.append(path)
        return made


class NamePatternTests(unittest.TestCase):
    def test_only_our_own_names_match(self):
        self.assertTrue(speak.is_generated("it-20261210-080112-ciao-come-stai.mp3"))
        self.assertTrue(speak.is_generated("it-20261210-080112-ciao-2.mp3"))
        self.assertFalse(speak.is_generated("song.mp3"))
        self.assertFalse(speak.is_generated("Ed Sheeran - Shape of You.mp3"))
        self.assertFalse(speak.is_generated("it-2026-ciao.mp3"))
        self.assertFalse(speak.is_generated("it-20261210-080112-ciao.wav"))
        self.assertFalse(speak.is_generated("notes.txt"))

    def test_what_synthesize_writes_matches_the_pattern(self):
        name = speak.audio_filename("Buongiorno, come stai?")
        self.assertTrue(speak.is_generated(name), name)


class TempFolderTests(Base):
    def test_new_audio_goes_to_the_system_temp_folder(self):
        folder = self._old_root()
        self.assertTrue(folder.is_dir())
        self.assertTrue(str(folder).startswith(str(Path(tempfile.gettempdir()))))
        self.assertIn("nexora-audio", str(folder))

    def test_the_project_audio_folder_is_not_used_for_new_files(self):
        def fake_edge(text, voice, path):
            Path(path).write_bytes(b"ID3")

        path, engine, _error = speak.synthesize(
            "ciao", out_dir=None, edge=fake_edge, gtts=fake_edge
        )
        self.assertIsNotNone(path)
        self.assertEqual(engine, "edge")
        self.assertEqual(Path(path).parent, speak.audio_root())
        self.assertEqual(list((self.base / "nexora_files" / "audio").glob("it-*.mp3")), [])


class SweepTests(Base):
    def test_old_generated_files_are_removed_and_fresh_ones_stay(self):
        old = self.generated(self.audio, 3, age=7200, tag=0)
        fresh = self.generated(self.audio, 2, age=60, start=100, tag=50)
        removed = speak.prune(self.audio, config=self.cfg)
        self.assertEqual(set(removed), set(old))
        for path in fresh:
            self.assertTrue(path.is_file())

    def test_a_foreign_mp3_in_the_audio_folder_survives_the_sweep(self):
        """ملف mp3 مش من عندنا (أغنية) لازم يفضل زي ما هو."""
        foreign = self.audio / "Ed Sheeran - Shape of You.mp3"
        foreign.write_bytes(b"ID3")
        other = self.audio / "recording.mp3"
        other.write_bytes(b"ID3")
        stamp = time.time() - 10 * 24 * 3600
        os.utime(foreign, (stamp, stamp))
        os.utime(other, (stamp, stamp))
        old = self.generated(self.audio, 4, age=7200)
        removed = speak.prune(self.audio, config=self.cfg)
        self.assertTrue(foreign.is_file())
        self.assertTrue(other.is_file())
        self.assertEqual(set(removed), set(old))

    def test_only_the_audio_folder_is_touched(self):
        """مفيش أي مسح بره فولدر الصوت: لا في nexora_files ولا في المشروع."""
        outside = self.base / "nexora_files" / "it-20260101-000000-old.mp3"
        outside.write_bytes(b"ID3")
        stamp = time.time() - 10 * 24 * 3600
        os.utime(outside, (stamp, stamp))
        inside = self.generated(self.audio, 1, age=7200)
        speak.prune(self.audio, config=self.cfg)
        self.assertTrue(outside.is_file())
        self.assertFalse(inside[0].exists())

    def test_the_file_playing_right_now_is_never_deleted(self):
        old = self.generated(self.audio, 3, age=7200)
        speak._PLAYING["path"] = str(old[0])
        speak._PLAYING["proc"] = None
        removed = speak.prune(self.audio, config=self.cfg)
        self.assertTrue(old[0].is_file())
        self.assertNotIn(old[0], removed)
        self.assertEqual(len(removed), 2)

    def test_a_locked_file_is_skipped_quietly_and_retried_next_time(self):
        old = self.generated(self.audio, 3, age=7200)
        locked = old[0]
        real_unlink = Path.unlink

        def unlink(self_path, *args, **kwargs):
            if self_path == locked:
                raise PermissionError("الملف مستخدم")
            return real_unlink(self_path, *args, **kwargs)

        Path.unlink = unlink
        try:
            removed = speak.prune(self.audio, config=self.cfg)
        finally:
            Path.unlink = real_unlink
        self.assertTrue(locked.is_file())
        self.assertEqual(len(removed), 2)
        # المرة الجاية بيتشال عادي
        self.assertIn(locked, speak.prune(self.audio, config=self.cfg))

    def test_age_limit_comes_from_env(self):
        self.assertEqual(speak.max_age(self.cfg), 3600.0)
        os.environ[speak.MAX_AGE_ENV] = "120"
        self.assertEqual(speak.max_age(self.cfg), 120.0)
        os.environ[speak.MAX_AGE_ENV] = "كتير"
        self.assertEqual(speak.max_age(self.cfg), 3600.0)

    def test_the_startup_sweep_covers_both_folders(self):
        old_temp = self.generated(self.audio, 2, age=7200)
        old_legacy = self.generated(self.legacy, 2, age=7200)
        foreign = self.legacy / "my-song.mp3"
        foreign.write_bytes(b"ID3")
        os.utime(foreign, (time.time() - 10 * 86400,) * 2)
        removed = speak.sweep_all(config=self.cfg)
        self.assertEqual(len(removed), 4)
        self.assertFalse(any(path.exists() for path in old_temp + old_legacy))
        self.assertTrue(foreign.is_file())

    def test_a_missing_folder_is_not_an_error(self):
        self.assertEqual(speak.prune(self.base / "nope", config=self.cfg), [])


class PlaybackCleanupTests(Base):
    def test_starting_a_new_clip_deletes_the_previous_generated_one(self):
        old = self.generated(self.audio, 1, age=30, tag=0)[0]
        new = self.generated(self.audio, 1, age=10, start=50, tag=50)[0]
        speak._PLAYING["path"] = str(old)
        self.assertTrue(speak.play_file(new))
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())

    def test_forget_deletes_only_generated_files(self):
        generated = self.generated(self.audio, 1, age=10)[0]
        foreign = self.audio / "song.mp3"
        foreign.write_bytes(b"ID3")
        self.assertTrue(speak.forget(generated))
        self.assertFalse(generated.exists())
        self.assertFalse(speak.forget(foreign))
        self.assertTrue(foreign.is_file())

    def test_forget_refuses_a_generated_name_outside_the_audio_folder(self):
        outside = self.base / "it-20260101-000000-ciao.mp3"
        outside.write_bytes(b"ID3")
        self.assertFalse(speak.forget(outside))
        self.assertTrue(outside.is_file())


class ActionsTests(Base):
    def test_the_tool_writes_into_the_temp_folder(self):
        self.assertEqual(actions.audio_dir(), speak.audio_root())
        self.assertTrue(actions.TOOLS["speak_italian"]["safe"])


if __name__ == "__main__":
    unittest.main()
