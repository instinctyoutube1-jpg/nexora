"""واجهة الويب المحلية: شات حقيقي في المتصفح بدل شكل الطرفية.

قواعد ثابتة:
- السيرفر بيسمع على 127.0.0.1 بس. مفيش حاجة بتتعرض على الشبكة، ومفيش أي
  اعتماد على خدمة برة: الصفحة والستايل والسكربت كلهم ملفات محلية.
- كل طلب POST لازم معاه توكن عشوائي بيتولد كل مرة البرنامج يشتغل (بيتحط في
  الصفحة نفسها)، ولازم يكون جاي من نفس الأصل (Origin/Host محليين). ده بيمنع
  أي صفحة تانية مفتوحة في المتصفح إنها تتحكم في نيكسورا.
- نفس المحرك بالظبط زي v4.2: turn.run_turn و executor.run_plan. الواجهة
  بتستبدل input() بزرارين بس: موافق و إلغاء.
"""
from __future__ import annotations

import json
import secrets
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import deps, actions, liveconfig, providers, roles, secret_guard, speak, turn
from .actions import SANDBOX_DIR
from .executor import run_plan

WEB_DIR = Path(__file__).resolve().parent / "web"

# الموافقة اللي بتستنى أكتر من كده بتتلغي، عشان الشات ما يعلّقش للأبد.
APPROVAL_TIMEOUT = 15 * 60
MAX_BODY = 256 * 1024

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}

STAGE_THINKING = "بيفكر…"
STAGE_WORKING = "بينفذ…"
STAGE_WAITING = "مستني موافقتك"


def _models_for(name, config):
    """موديلات المزود من غير ما نعلّق الواجهة على النت.

    OpenRouter بتتجاب لايف، فبنرجع الكاش على طول وبنملّاه في الخلفية.
    """
    if name == "openrouter":
        cached = providers._FREE_CACHE.get("data")
        if cached is None:
            threading.Thread(target=_warm_openrouter, daemon=True).start()
            return []
        return list(cached)
    try:
        return providers.models(name, config)
    except Exception:
        return []


def _warm_openrouter():
    try:
        providers.openrouter_free_models(timeout=8)
    except Exception:
        return


class Session:
    """حالة الشات: الرسايل لكل موظف، والدورة الشغالة، والموافقة المستنية."""

    def __init__(self, config, router=None, client_factory=None):
        self.config = config
        self.router = router or roles.Router(config)
        self.client_factory = client_factory
        self.lock = threading.RLock()
        self.version = 0
        self._messages = {}
        self._seq = 0
        self.busy = False
        self.stage = ""
        self.pending = None
        # 5.11: إعادة قراءة الإعدادات بس (إنبوكس التحديثات مش جزء من النسخة دي)
        self.live = None
        self._event = None
        self._answer = None
        self._thread = None

    # ---------- الحالة ----------
    def _touch(self):
        self.version += 1

    def _messages_for(self, role_id):
        return self._messages.setdefault(role_id, [])

    def add(self, role, text, results=None, error=False, audio=None):
        with self.lock:
            self._seq += 1
            message = {
                "id": self._seq,
                "role": role,
                "text": str(text or ""),
                "results": [str(r) for r in (results or [])],
                "audio": [dict(item) for item in (audio or [])],
                "error": bool(error),
                "ts": time.time(),
            }
            self._messages_for(self.router.role().id).append(message)
            self._touch()
            return message

    def state(self):
        with self.lock:
            role = self.router.role()
            name = self.config.provider
            models = _models_for(name, self.config)
            model = self.config.model or ""
            if model and model not in models:
                models = [model] + models
            return {
                "version": self.version,
                "busy": self.busy,
                "stage": self.stage,
                "pending": dict(self.pending) if self.pending else None,
                "active_role": role.id,
                "roles": [
                    {
                        "id": item.id,
                        "name": item.name,
                        "emoji": item.emoji,
                        "title": item.title,
                        "active": item.id == role.id,
                    }
                    for item in self.router.all_roles()
                ],
                "provider": {
                    "name": name,
                    "label": providers.label(name),
                    "model": model,
                    "models": models,
                    "status": providers.status_line(self.config),
                    # "auto" = التوجيه التلقائي حسب المهمة، "manual" = اختياره هو.
                    "mode": str(getattr(self.config, "mode", "manual")),
                    "selected": "auto" if str(getattr(self.config, "mode", "manual")) == "auto" else name,
                    "options": [
                        {"name": "auto", "label": "تلقائي — حسب نوع المهمة", "ready": True}
                    ]
                    + [
                        {
                            "name": key,
                            "label": spec.label,
                            "ready": providers.is_ready(key, self.config),
                        }
                        for key, spec in providers.PROVIDERS.items()
                    ],
                },
                # آخر توجيه: مين رد فعلاً وليه (بيتعرض في الهيدر).
                "route": self.router.last_route_for(role.id),
                "has_key": bool(providers.available(self.config)),
                "messages": [dict(m) for m in self._messages_for(role.id)],
                "sandbox": str(actions.SANDBOX_DIR),
            }

    # ---------- سطور النظام والصوت (5.2) ----------
    def note(self, text):
        """سطر صغير من النظام: إعدادات اتقرت، أو ملاحظة من أداة."""
        text = str(text or "").strip()
        if not text:
            return None
        return self.add("system", text)

    def audio_item(self, item):
        """رسالة الواجهة عن ملف صوت: رابط بيشتغل في مشغّل صوت جوا الشات."""
        name = str(item.get("name") or Path(str(item.get("path") or "")).name)
        return {
            "url": "/audio/" + quote(name),
            "name": name,
            "text": str(item.get("text") or ""),
            "voice": str(item.get("voice") or ""),
            "engine": str(item.get("engine") or ""),
        }

    # ---------- دورة الشات ----------
    def send(self, text):
        text = str(text or "").strip()
        if not text:
            return False, "اكتب طلبك الأول."
        with self.lock:
            if self.busy:
                return False, "لسه بيرد على الطلب اللي قبله."
            self.busy = True
            self.stage = STAGE_THINKING
            self._touch()
        self.add("user", text)
        self._thread = threading.Thread(target=self._run, args=(text,), daemon=True)
        self._thread.start()
        return True, ""

    def _run(self, text):
        actions.audio_outbox()  # صوت قديم من دورة فاتت مش بيتعرض تاني
        try:
            turn.run_turn(
                self.router,
                text,
                execute=self._step,
                client_factory=self.client_factory,
            )
        except Exception as exc:
            self.add("nexora", str(exc), error=True)
        finally:
            with self.lock:
                self.busy = False
                self.stage = ""
                self.pending = None
                self._event = None
                self._touch()

    def _step(self, plan):
        records = []
        started = time.monotonic()

        def remember(tool, args, text):
            records.append((tool, args, text, time.monotonic() - started))

        with self.lock:
            self.stage = STAGE_WORKING
            self._touch()
        def begin(tool):
            if tool in {"speak_italian", "try_italian_voice", "set_italian_voice"}:
                stage = "بيجهّز الصوت…"
            elif tool == "list_italian_voices":
                stage = "بيجيب الأصوات الإيطالي…"
            else:
                stage = STAGE_WORKING
            with self.lock:
                self.stage = stage
                self._touch()

        say, results = run_plan(plan, confirm=self._confirm, on_result=remember, on_start=begin)
        say = str(say or "").strip()
        clips = [self.audio_item(item) for item in actions.audio_outbox()]
        # 5.7: الرد الظاهر لازم يبقى في الفقاعة نفسها. لو الموديل مقالش حاجة
        # (أمر مباشر أو أداة ردّت لوحدها)، الرد هو نتيجة الأداة — مش حاجة
        # مستخبية ورا «تفاصيل التنفيذ».
        visible = say
        if not visible and results:
            visible = "\n\n".join(str(item) for item in results).strip()
        if not visible and clips:
            visible = "الصوت جاهز — دوس تشغيل."
        if not visible:
            # مفيش نص ولا تفاصيل: سطر صادق بدل فقاعة فاضية.
            visible = "التنفيذ مفيهوش نتيجة نصية. شوف التفاصيل تحت." if records else "مفيش رد جديد من الموديل في الدورة دي."
        details = self._detail_lines(records)
        if visible or details or clips:
            self.add("nexora", visible, results=details, audio=clips)
        with self.lock:
            self.stage = STAGE_THINKING
            self._touch()
        return {"say": say, "results": results, "records": records}

    @staticmethod
    def _detail_lines(records):
        """تفاصيل التنفيذ بس: الأداة، المدخلات، ووقت كل خطوة.

        نص الرد نفسه مش بيدخل هنا — مكانه الفقاعة.
        """
        lines = []
        previous = 0
        for index, (tool, args, text, seconds) in enumerate(records, 1):
            pairs = args.items() if isinstance(args, dict) else ()
            shown = secret_guard.redact(", ".join(f"{key}={value}" for key, value in pairs))
            if len(shown) > 500:
                shown = shown[:500] + "…"
            raw = secret_guard.redact(text).strip()
            if len(raw) > 4000:
                raw = raw[:4000] + "\n… (الناتج اتقص عشان حجمه)"
            lines.append(
                f"[{index}] {tool}({shown})، {max(0, seconds - previous):.1f} ثانية"
                + (f"\n{raw}" if raw else "")
            )
            previous = seconds
        return lines

    # ---------- الموافقة ----------
    def _confirm(self, message, approval=None):
        """بدل input(): كارت فيه نفس المعاينة، وبنستنى دوسة منه.

        5.10: الحقول بتيجي منظّمة من executor (المسار، البصمتين، الفرق)، ومفيش
        أي تقطيع بالجمل هنا. لو النداء جه من غير كارت (مسار قديم)، بنعرض النص
        زي ما هو من غير تقطيع كمان.
        """
        if isinstance(approval, dict):
            body = secret_guard.redact(str(approval.get("text") or message or ""))
            title = str(approval.get("title") or "محتاج موافقتك")
            fields = dict(approval.get("fields") or {})
            tool = str(approval.get("tool") or "")
        else:
            body = secret_guard.redact(str(message or ""))
            title = "محتاج موافقتك"
            fields = {}
            tool = ""
        body = body.strip()
        event = threading.Event()
        pid = secrets.token_urlsafe(6)
        with self.lock:
            self._event = event
            self._answer = None
            self.pending = {
                "id": pid,
                "title": title,
                "body": body,
                "fields": fields,
                "tool": tool,
                "since": time.time(),
            }
            self.stage = STAGE_WAITING
            self._touch()
        answered = event.wait(APPROVAL_TIMEOUT)
        with self.lock:
            answer = self._answer
            self.pending = None
            self._event = None
            self.stage = STAGE_WORKING
            self._touch()
        if not answered:
            self.add("nexora", "الموافقة استنت كتير، فالنيكسورا لغى الخطوة دي.", error=True)
            return "n"
        return "y" if answer else "n"

    def approve(self, pid, ok):
        with self.lock:
            if not self.pending or self.pending.get("id") != pid or self._event is None:
                return False
            self._answer = bool(ok)
            self.pending = None
            self._touch()
        self._event.set()
        return True

    # ---------- التبديل ----------
    def switch_role(self, role_id):
        with self.lock:
            if self.busy:
                return False, "استنى لما يخلص الرد الحالي."
            try:
                self.router.switch(role_id)
            except ValueError as exc:
                return False, str(exc)
            self._touch()
        return True, ""

    def switch_provider(self, name, model=None):
        with self.lock:
            if self.busy:
                return False, "استنى لما يخلص الرد الحالي."
            try:
                if str(name or "").strip().lower() in {"auto", "تلقائي"}:
                    # رجوع للتوجيه التلقائي حسب نوع المهمة.
                    self.config.use_auto()
                else:
                    self.config.use(name, model or None)
            except ValueError as exc:
                return False, str(exc)
            self._touch()
        return True, ""

    def reset(self):
        with self.lock:
            if self.busy:
                return False, "استنى لما يخلص الرد الحالي."
            role = self.router.role()
            self.router.reset(role.id)
            self._messages[role.id] = []
            self._touch()
        return True, ""


class Server(ThreadingHTTPServer):
    """سيرفر محلي بيسكت عن أخطاء قطع الاتصال.

    المتصفح بيسيب الاتصال (أو بيعمل refresh) وسط الطلب، والقراءة أو الكتابة
    بتقع بـ ConnectionResetError. ده مش خطأ في نيكسورا ومش محتاج traceback
    على شاشة المستخدم: بنتخطاه وخلاص.
    """

    daemon_threads = True

    def handle_error(self, request, client_address):
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "NexoraUI/5.2"

    def log_message(self, fmt, *args):  # الكونسول يفضل نضيف
        return

    # ---------- قطع الاتصال (5.2) ----------
    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            return

    def finish(self):
        try:
            super().finish()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            return

    # ---------- أدوات الرد ----------
    def _send(self, code, body=b"", ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if body:
            try:
                self.wfile.write(body)
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                return

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _allowed_hosts(self):
        port = self.server.server_port
        return {
            f"127.0.0.1:{port}",
            f"localhost:{port}",
            f"[::1]:{port}",
        }

    def _origin_ok(self):
        """منع أي صفحة تانية إنها تكلم السيرفر (DNS rebinding / CSRF)."""
        host = (self.headers.get("Host") or "").strip()
        allowed = self._allowed_hosts()
        if host and host not in allowed:
            return False
        origin = (self.headers.get("Origin") or "").strip()
        if origin and origin not in {f"http://{h}" for h in allowed}:
            return False
        return True

    def _token_ok(self, query=None):
        got = str(self.headers.get("X-Nexora-Token") or "")
        if not got and query:
            got = str((query.get("t") or [""])[0])
        return secrets.compare_digest(got, self.server.token)

    def _send_audio(self, raw_name, query):
        """يقدّم ملف صوت من nexora_files/audio بس (مشغّل الصوت في الشات)."""
        if not self._token_ok(query):
            return self._json({"error": "غير مصرح"}, 403)
        name = unquote(str(raw_name or ""))
        if (
            not name
            or name.startswith(".")
            or "/" in name
            or "\\" in name
            or name != Path(name).name
        ):
            return self._send(404, b"not found", "text/plain; charset=utf-8")
        folder = Path(actions.audio_dir()).resolve()
        target = (folder / name).resolve()
        if folder not in target.parents or not target.is_file():
            return self._send(404, b"not found", "text/plain; charset=utf-8")
        try:
            data = target.read_bytes()
        except OSError:
            return self._send(404, b"not found", "text/plain; charset=utf-8")

        start, end, partial = 0, len(data) - 1, False
        header = str(self.headers.get("Range") or "")
        if header.startswith("bytes=") and data:
            spec = header[6:].split(",")[0].strip()
            first, _, last = spec.partition("-")
            try:
                if first:
                    start = int(first)
                if last:
                    end = int(last)
            except ValueError:
                start, end = 0, len(data) - 1
            start = max(0, min(start, len(data) - 1))
            end = max(start, min(end, len(data) - 1))
            partial = True
        chunk = data[start : end + 1] if data else b""

        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Content-Length", str(len(chunk)))
        self.send_header("Accept-Ranges", "bytes")
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(chunk)
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            return

    # ---------- GET ----------
    def do_GET(self):
        if not self._origin_ok():
            return self._send(403, b"forbidden", "text/plain; charset=utf-8")
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        if path == "/favicon.ico":
            return self._send(204)
        if path == "/api/state":
            if not self._token_ok(query):
                return self._json({"error": "غير مصرح"}, 403)
            return self._json(self.server.session.state())
        if path.startswith("/audio/"):
            return self._send_audio(path[len("/audio/") :], query)
        entry = STATIC.get(path)
        if entry is None:
            return self._send(404, b"not found", "text/plain; charset=utf-8")
        name, ctype = entry
        try:
            data = (WEB_DIR / name).read_text(encoding="utf-8")
        except OSError:
            return self._send(500, b"missing file", "text/plain; charset=utf-8")
        if name == "index.html":
            data = data.replace("__NEXORA_TOKEN__", self.server.token)
        self._send(200, data.encode("utf-8"), ctype)

    # ---------- POST ----------
    def do_POST(self):
        if not self._origin_ok():
            return self._send(403, b"forbidden", "text/plain; charset=utf-8")
        if not self._token_ok():
            return self._json({"error": "غير مصرح"}, 403)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY:
            return self._json({"error": "الطلب كبير أوي"}, 413)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            return self._json({"error": "الطلب مش JSON سليم"}, 400)
        if not isinstance(data, dict):
            data = {}

        session = self.server.session
        path = urlparse(self.path).path
        ok, error = False, "مسار مش معروف"
        if path == "/api/send":
            ok, error = session.send(data.get("text"))
        elif path == "/api/approve":
            # 5.11a: الموافقة لازم boolean حقيقي. النص "false" مش موافقة.
            flag = approval_flag(data)
            if flag is None:
                return self._json(
                    {
                        "error": "الموافقة لازم تكون true أو false (مش نص).",
                        "state": session.state(),
                    },
                    400,
                )
            ok = session.approve(data.get("id"), flag)
            error = "" if ok else "الطلب ده خلص أو اتلغى قبل كده."
        elif path == "/api/role":
            ok, error = session.switch_role(data.get("role"))
        elif path == "/api/provider":
            ok, error = session.switch_provider(data.get("provider"), data.get("model"))
        elif path == "/api/reset":
            ok, error = session.reset()
        payload = {"ok": bool(ok), "state": session.state()}
        if error:
            payload["error"] = error
        return self._json(payload, 200 if ok else 400)


def approval_flag(data):
    """قيمة الموافقة من طلب الويب: True/False بس، أو None لو مش boolean.

    قبل 5.11a كان أي نص جاي في المكان ده بيتحوّل لـ True، فالنص "false" نفسه
    كان بيوافق على الخطوة. دلوقتي لازم boolean حقيقي.
    """
    if not isinstance(data, dict):
        return None
    value = data.get("approve")
    if value is True or value is False:
        return value
    return None


def _port_candidates(port):
    port = int(port or 0)
    if port <= 0:
        return [0]
    return list(range(port, port + 10)) + [0]


def build_server(config, port=8765, router=None, client_factory=None, host="127.0.0.1"):
    """سيرفر جاهز للتشغيل (أو للاختبار على بورت 0). بيرجع (httpd, url)."""
    actions.SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
    session = Session(config, router=router, client_factory=client_factory)
    # الأدوات بتاخد الراوتر عشان تعديل الموظفين/الخريطة يشتغل من الشات فورًا.
    actions.configure(config, session.router, notifier=session.note)
    # إعادة قراءة roles.json و routing.json، وإنبوكس التحديثات: بيبدأوا في serve()
    session.live = liveconfig.LiveConfig(session.router, on_event=session.note)
    httpd = None
    last_error = None
    for candidate in _port_candidates(port):
        try:
            httpd = Server((host, candidate), Handler)
            break
        except OSError as exc:
            last_error = exc
    if httpd is None:
        raise RuntimeError(f"معرفتش أفتح بورت محلي ({last_error})")
    httpd.daemon_threads = True
    httpd.session = session
    httpd.token = secrets.token_urlsafe(24)
    url = f"http://127.0.0.1:{httpd.server_port}/"
    return httpd, url


def serve(config, port=8765, open_browser=True):
    """يشغّل الواجهة ويفتح المتصفح. Ctrl+C بيقفل."""
    httpd, url = build_server(config, port=port)
    print("=" * 46, flush=True)
    print("  نيكسورا — الواجهة المحلية", flush=True)
    print(f"  افتح: {url}", flush=True)
    print("  (شغالة على جهازك بس: 127.0.0.1)", flush=True)
    print("  اقفلها بـ Ctrl+C. الطرفية القديمة: python -m nexora --cli", flush=True)
    print("=" * 46, flush=True)
    session = httpd.session
    # 5.11: إعادة قراءة الإعدادات بس. مفيش إنبوكس تحديثات: التحديث يدوي.
    session.live.start()
    print("  التحديث في النسخة دي يدوي (مفيش إنبوكس ولا تحديث من جوه البرنامج).", flush=True)
    print("  تعديل roles.json أو routing.json بيشتغل من غير إعادة تشغيل.", flush=True)
    try:
        speak.startup_prune(config=config)
    except Exception:
        pass
    # 5.11a: اللقطات بنفس سياسة الصوت (أحدث ٢٠، والأقدم من ساعة بيتشال).
    try:
        actions.startup_prune_screenshots()
    except Exception:
        pass
    # 5.6: المنبّهات المحفوظة بترجع شغالة، واللي فات موعده بينبّه على طول.
    try:
        actions.start_timers()
    except Exception:
        pass
    gap = deps.message()
    if gap:
        session.note(gap)
        print(f"  {gap}", flush=True)
    if open_browser:
        threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\nمع السلامة!")
    finally:
        try:
            session.live.stop()
        except Exception:
            pass
        try:
            httpd.shutdown()
        except Exception:
            pass
        httpd.server_close()
    return 0
