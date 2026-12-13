"""منبّهات/تذكيرات بتفضل شغالة بعد ما نيكسورا يتقفل ويتفتح (5.6).

زمان كان المنبّه مجرد threading.Timer في الذاكرة: لو قفلت البرنامج (أو حدّثته)
المنبّه كان بيضيع. دلوقتي الموعد نفسه بيتكتب في ملف JSON
(`nexora_files/timers.json`)، وعند التشغيل بيتقرا تاني:

- الموعد اللي لسه جاي: بيتظبط من جديد بالوقت الفاضل.
- الموعد اللي فات وهو مقفول: بينبّه على طول، وبيقوله إنه كان المفروض ينبّه
  الساعة كذا (مش بيسكت عنها).

كل منبّه بينبّه بصوت (بيب) وبينطق النص بالعربي لو edge-tts متاح، وبعد كده
بيوصل الإشعار العادي (سطح المكتب + تليجرام). أي واحدة من التلاتة تقع،
الباقي بيكمّل.
"""
from __future__ import annotations

import itertools
import json
import threading
import time
from pathlib import Path

# صوت عربي مجاني من نفس مكتبة edge-tts اللي مستخدمة في الإيطالي.
ARABIC_VOICE = "ar-EG-SalmaNeural"


def beep():
    """بيب على ويندوز؛ ولو مش متاح، جرس الطرفية. مش بيرفع استثناء."""
    try:
        import winsound

        winsound.Beep(880, 220)
        winsound.Beep(1180, 320)
        return True
    except Exception:
        pass
    try:
        print("\a", end="", flush=True)
        return True
    except Exception:
        return False


def speak_text(text):
    """ينطق نص عربي بصوت edge-tts. بيرجع True/False، ومش بيرفع استثناء."""
    body = str(text or "").strip()
    if not body:
        return False
    try:
        from . import speak as speech

        path, engine, error = speech.say(body, ARABIC_VOICE)
        if path is None:
            return False
        return True
    except Exception:
        return False


def _human(seconds):
    seconds = max(0, int(seconds))
    if seconds >= 3600:
        return f"{seconds // 3600} ساعة و {(seconds % 3600) // 60} دقيقة"
    if seconds >= 60:
        return f"{seconds // 60} دقيقة و {seconds % 60} ثانية"
    return f"{seconds} ثانية"


class TimerManager:
    def __init__(self, notify_fn=None, path=None, beep_fn=None, speak_fn=None):
        self._notify = notify_fn or (lambda title, message: None)
        self._beep = beep_fn if beep_fn is not None else beep
        self._speak = speak_fn if speak_fn is not None else speak_text
        self.path = Path(path) if path else None
        self._timers = {}  # id -> {"fires_at": float, "message": str, "timer": Timer}
        self._stored = []  # [{"id", "fires_at", "message"}] من الملف
        self._lock = threading.Lock()
        self._restored = False
        self._ids = itertools.count(1)
        self._load()

    # ------------------------------------------------------------ الملف
    def _load(self):
        self._stored = []
        if not self.path or not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            # ملف بايظ: بنسيبه في حاله وبنسيب المنبّهات فاضية بدل ما نقع.
            return
        rows = data.get("timers") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            return
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                tid = int(row.get("id"))
                fires_at = float(row.get("fires_at"))
            except (TypeError, ValueError):
                continue
            self._stored.append(
                {"id": tid, "fires_at": fires_at, "message": str(row.get("message") or "")}
            )
        if self._stored:
            self._ids = itertools.count(max(row["id"] for row in self._stored) + 1)

    def _save(self):
        if not self.path:
            return False
        rows = [
            {"id": tid, "fires_at": round(info["fires_at"], 3), "message": info["message"]}
            for tid, info in sorted(self._timers.items())
        ]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(
                json.dumps({"timers": rows}, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            tmp.replace(self.path)
            return True
        except OSError:
            return False

    # ------------------------------------------------------------ التشغيل
    def set(self, minutes, message):
        """يظبط منبّه. بيرجع (رقم المنبّه, الثواني)."""
        try:
            minutes = float(minutes)
        except (TypeError, ValueError):
            raise ValueError("عدد الدقايق لازم يكون رقم")
        if minutes <= 0:
            raise ValueError("عدد الدقايق لازم يكون أكبر من صفر")
        seconds = max(0.05, minutes * 60.0)
        message = str(message or "المنبّه خلص ⏰")
        with self._lock:
            tid = next(self._ids)
        fires_at = time.time() + seconds
        with self._lock:
            self._timers[tid] = {"fires_at": fires_at, "message": message}
        self._save()
        self._arm(tid, fires_at, message)
        return tid, seconds

    def _arm(self, tid, fires_at, message, late=0.0):
        seconds = max(0.05, fires_at - time.time())

        def fire():
            self._fire(tid, message, late)

        timer = threading.Timer(seconds, fire)
        timer.daemon = True
        timer.start()
        with self._lock:
            info = self._timers.get(tid)
            if info is not None:
                info["timer"] = timer
        return timer

    def _fire(self, tid, message, late=0.0):
        with self._lock:
            self._timers.pop(tid, None)
        self._save()
        try:
            self._beep()
        except Exception:
            pass
        try:
            self._speak(message)
        except Exception:
            pass
        text = message
        if late >= 60:
            text = (
                f"{message}\n(كان المفروض ينبّه قبل {_human(late)} — "
                "نيكسورا كان مقفول، فبيبلغك دلوقتي)"
            )
        try:
            self._notify("⏰ نيكسورا", text)
        except Exception:
            pass  # إشعار واقع مينفعش يوقّع أي حاجة

    def restore(self):
        """يعيد تشغيل المنبّهات اللي كانت محفوظة. بيرجع عدد اللي رجعوا."""
        if self._restored:
            return 0
        self._restored = True
        now = time.time()
        count = 0
        for row in list(self._stored):
            tid = row["id"]
            with self._lock:
                if tid in self._timers:
                    continue
                self._timers[tid] = {"fires_at": row["fires_at"], "message": row["message"]}
            if row["fires_at"] <= now:
                late = now - row["fires_at"]
                thread = threading.Thread(
                    target=self._fire, args=(tid, row["message"], late), daemon=True
                )
                thread.start()
            else:
                self._arm(tid, row["fires_at"], row["message"])
            count += 1
        self._stored = []
        self._save()
        return count

    def list(self):
        """المنبّهات الشغالة، بالثواني الفاضلة."""
        now = time.time()
        with self._lock:
            return [
                {
                    "id": tid,
                    "message": info["message"],
                    "remaining_seconds": max(0, int(info["fires_at"] - now)),
                }
                for tid, info in sorted(self._timers.items())
            ]

    def cancel(self, timer_id):
        try:
            timer_id = int(timer_id)
        except (TypeError, ValueError):
            return False
        with self._lock:
            info = self._timers.pop(timer_id, None)
        if info is None:
            return False
        timer = info.get("timer")
        if timer is not None:
            timer.cancel()
        self._save()
        return True

    def cancel_all(self):
        with self._lock:
            infos = list(self._timers.values())
            self._timers.clear()
        for info in infos:
            timer = info.get("timer")
            if timer is not None:
                timer.cancel()
        self._save()
