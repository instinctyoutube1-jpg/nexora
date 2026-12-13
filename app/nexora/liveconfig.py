"""إعادة قراءة roles.json و routing.json وانت شغال — من غير إعادة تشغيل (5.2).

الفكرة: المستخدم بيعدّل الملفين بالنوت باد في أي وقت. بدل ما يقفل البرنامج
ويفتحه، بنبص على وقت آخر تعديل للملفين (mtime + الحجم) كل شوية، ولو اتغيروا
بنقراهم ونطبّقهم على طول، ونقول سطر صغير في الكونسول/الواجهة.

قاعدة الأمان: الملف البايظ مش بيكسر البرنامج. بنرفضه برسالة عربي بتقول الغلط
فين، والنسخة الشغالة بتفضل زي ما هي (آخر نسخة سليمة). والملف البايظ مش بنعيد
قراءته كل ثانية — بنستنى لحد ما يتعدّل تاني.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

from . import providers, roles, routing

DEFAULT_INTERVAL = 1.5


def _stamp(path):
    """بصمة الملف: (mtime بالنانو، الحجم). None لو الملف مش موجود."""
    try:
        info = Path(path).stat()
    except OSError:
        return None
    return (info.st_mtime_ns, info.st_size)


def routing_problem(mapping):
    """غلط في خريطة التوجيه؟ بيرجع نص عربي، أو '' لو سليمة."""
    kinds = mapping.kinds()
    if not kinds:
        return "مفيش أي نوع مهمة في routes"
    for kind in kinds:
        for candidate in mapping.candidates(kind):
            name = str(candidate.get("provider") or "")
            if name not in providers.PROVIDERS and name != "custom":
                return f"النوع «{mapping.label(kind)}» فيه مزود مش معروف: {name}"
    if mapping.default_kind not in kinds:
        return f"default_kind «{mapping.default_kind}» مش موجود في routes"
    return ""


def load_routing_file(path):
    """يقرا routing.json ويتحقق منه (بيرفع ValueError لو بايظ)."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON بايظ (سطر {exc.lineno}: {exc.msg})") from None
    except OSError as exc:
        raise ValueError(f"مش قادر أقرا الملف ({exc.strerror or exc})") from None
    if not isinstance(data, dict):
        raise ValueError("الملف لازم يكون JSON object")
    mapping = routing.RoutingMap(data, path)
    problem = routing_problem(mapping)
    if problem:
        raise ValueError(problem)
    return mapping


class LiveConfig:
    """بيراقب roles.json و routing.json ويطبّق التعديل وانت شغال."""

    def __init__(self, router, on_event=None, interval=DEFAULT_INTERVAL, out=print):
        self.router = router
        self.on_event = on_event
        self.interval = max(0.2, float(interval))
        self.out = out
        self._seen = {}
        self._bad = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self._snapshot()

    # ---------- الملفات ----------
    def paths(self):
        return {
            "roles": Path(self.router.roles_path),
            "routing": Path(self.router.routing_path),
        }

    def _snapshot(self):
        self._seen = {key: _stamp(path) for key, path in self.paths().items()}

    def status(self):
        with self._lock:
            return {
                key: {
                    "path": str(path),
                    "changed": _stamp(path) != self._seen.get(key),
                    "broken": key in self._bad,
                }
                for key, path in self.paths().items()
            }

    # ---------- التطبيق ----------
    def _apply_roles(self, path):
        try:
            default_id, loaded = roles.parse_roles_file(path)
        except Exception as exc:
            return False, (
                f"⚠️ roles.json فيه غلط فمش هطبقه: {exc}. النسخة الشغالة زي ما هي."
            )
        self.router.apply_roles(default_id, loaded)
        return True, f"🔄 اتقرا roles.json من جديد ✅ ({len(loaded)} موظف مفتوح)."

    def _apply_routing(self, path):
        try:
            mapping = load_routing_file(path)
        except Exception as exc:
            return False, (
                f"⚠️ routing.json فيه غلط فمش هطبقه: {exc}. الخريطة الشغالة زي ما هي."
            )
        self.router.routing = mapping
        return True, "🔄 اتقرا routing.json من جديد ✅ (خريطة التوجيه اتحدثت)."

    def check(self, force=False):
        """يبص على الملفين ويطبّق اللي اتغير. بيرجع قايمة الرسايل (عربي)."""
        events = []
        with self._lock:
            for key, path in self.paths().items():
                stamp = _stamp(path)
                if stamp is None:
                    continue  # الملف مش موجود: بنسيب آخر نسخة سليمة
                if not force and stamp == self._seen.get(key):
                    continue
                if self._bad.get(key) == stamp:
                    continue  # نفس الملف البايظ: مش بنكرر الرسالة
                apply = self._apply_roles if key == "roles" else self._apply_routing
                ok, text = apply(path)
                if ok:
                    self._seen[key] = stamp
                    self._bad.pop(key, None)
                else:
                    self._bad[key] = stamp
                events.append(text)
        for text in events:
            try:
                if self.out is not None:
                    self.out(text, flush=True)
            except TypeError:
                try:
                    self.out(text)
                except Exception:
                    pass
            except Exception:
                pass
            if self.on_event is not None:
                try:
                    self.on_event(text)
                except Exception:
                    pass
        return events

    # ---------- الخيط اللي بيبص لوحده ----------
    def _loop(self):
        while not self._stop.wait(self.interval):
            try:
                self.check()
            except Exception:
                continue

    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return self._thread
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="nexora-live-config", daemon=True)
        self._thread.start()
        return self._thread

    def stop(self):
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=2.0)
        return True

    @property
    def running(self):
        return bool(self._thread and self._thread.is_alive())
