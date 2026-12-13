"""Phone control: a Telegram bot locked to your own Telegram user ID.

- The bot token and your Telegram user ID live in .env on your PC.
  They are never sent to anyone or pasted in any chat.
- Until you set NEXORA_TELEGRAM_USER_ID, the bot only replies with
  your ID so you can finish the setup. After that, it ignores everyone
  else.
- The same rule as the terminal applies: anything that changes files or
  runs commands waits for your tap on a "موافق" button first.
"""
import io
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import deps, liveconfig, providers, roles, routing, secret_guard, speak, tls, turn
from . import actions
from .actions import SANDBOX_DIR, TOOLS
from .executor import describe_action, needs_approval, run_plan

API = "https://api.telegram.org"
MAX_LEN = 4000  # Telegram's message limit is 4096


def call(token, method, **params):
    params = {k: v for k, v in params.items() if v is not None}
    data = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(f"{API}/bot{token}/{method}", data=data)
    with urllib.request.urlopen(req, timeout=75) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram API error in {method}: {payload.get('description')}")
    return payload["result"]


def _encode_multipart(fields, files):
    """Build a multipart/form-data body without extra dependencies.

    fields: dict of name -> str value.
    files:  dict of name -> (filename, bytes, mime_type).
    Returns (content_type, body_bytes).
    """
    import secrets

    boundary = "----nexora" + secrets.token_hex(12)
    body = io.BytesIO()
    for name, value in fields.items():
        body.write(f"--{boundary}\r\n".encode())
        body.write(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        body.write(str(value).encode("utf-8"))
        body.write(b"\r\n")
    for name, (filename, data, mime) in files.items():
        body.write(f"--{boundary}\r\n".encode())
        body.write(
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode()
        )
        body.write(f"Content-Type: {mime}\r\n\r\n".encode())
        body.write(data)
        body.write(b"\r\n")
    body.write(f"--{boundary}--\r\n".encode())
    return f"multipart/form-data; boundary={boundary}", body.getvalue()


def send_photo(token, chat_id, photo_path, caption=None):
    """Send a photo file to a Telegram chat via sendPhoto."""
    path = Path(photo_path)
    content_type, body = _encode_multipart(
        {"chat_id": str(chat_id), "caption": caption or ""},
        {"photo": (path.name, path.read_bytes(), "image/png")},
    )
    req = urllib.request.Request(
        f"{API}/bot{token}/sendPhoto",
        data=body,
        headers={"Content-Type": content_type},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram sendPhoto error: {payload.get('description')}")
    return payload["result"]


def split_message(text, limit=MAX_LEN):
    '''Split long text on line boundaries so it fits Telegram messages.'''
    text = str(text)
    chunks = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")
    chunks.append(text)
    return chunks


def allowed(user_id, allowed_id):
    """The bot answers exactly one Telegram user ID."""
    return bool(allowed_id) and str(user_id) == str(allowed_id)


def render(say, results):
    parts = []
    if say:
        parts.append(str(say))
    parts.extend(str(r) for r in results)
    return "\n\n".join(parts) or "تمام ✅"


class Bot:
    def __init__(self, config):
        self.cfg = config
        self.router = roles.Router(config)
        self.expecting_model = None  # اسم المزود اللي مستنيين منه اسم موديل مكتوب
        # 5.11: إعادة قراءة الإعدادات بس. إنبوكس التحديثات مش جزء من النسخة دي.
        self.live = liveconfig.LiveConfig(self.router, on_event=self._config_note)

    def send(self, chat_id, text, keyboard=None):
        chunks = split_message(text)
        for i, chunk in enumerate(chunks):
            kb = keyboard if i == 0 else None
            self.call(
                "sendMessage",
                chat_id=chat_id,
                text=chunk,
                reply_markup=json.dumps(kb, ensure_ascii=False) if kb else None,
            )

    def call(self, method, **params):
        return call(self.cfg.telegram_token, method, **params)

    # ---------- الملفات الصوتية (5.2) ----------
    def _post_file(self, method, field, path, chat_id, mime, caption=None):
        """رفع ملف لتليجرام من غير مكتبات زيادة (multipart زي الصور)."""
        path = Path(path)
        fields = {"chat_id": str(chat_id)}
        if caption:
            fields["caption"] = caption
        content_type, body = _encode_multipart(
            fields, {field: (path.name, path.read_bytes(), mime)}
        )
        req = urllib.request.Request(
            f"{API}/bot{self.cfg.telegram_token}/{method}",
            data=body,
            headers={"Content-Type": content_type},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if not payload.get("ok"):
            raise RuntimeError(f"Telegram {method} error: {payload.get('description')}")
        return payload["result"]

    def send_voice(self, chat_id, path, caption=None):
        """رسالة صوتية حقيقية في تليجرام (لازم ogg/opus)."""
        return self._post_file("sendVoice", "voice", path, chat_id, "audio/ogg", caption)

    def send_audio(self, chat_id, path, caption=None):
        """ملف صوت عادي (mp3) — البديل لما ffmpeg مش متسطّب."""
        return self._post_file("sendAudio", "audio", path, chat_id, "audio/mpeg", caption)

    def deliver_audio(self, chat_id, items=None):
        """يبعت أي صوت اتولد في الدورة دي كرسالة صوتية بدل ملف."""
        items = actions.audio_outbox() if items is None else items
        for item in items:
            path = Path(str(item.get("path") or ""))
            if not path.is_file():
                continue
            note = speak.to_voice_note(path)
            if note is not None:
                try:
                    self.send_voice(chat_id, note, caption=item.get("text") or None)
                except Exception as exc:
                    self.send(
                        chat_id,
                        f"مقدرتش أبعت الرسالة الصوتية: {exc}\nالملف عندك على الجهاز: {path}",
                    )
                finally:
                    # الملف المؤقت بيتشال بعد الإرسال (أو بعد التحويل)
                    if note is not None:
                        speak.forget(note)
                    speak.forget(path)
                continue
            self.send(
                chat_id,
                "مقدرتش أحوّل الصوت لرسالة صوتية لأن ffmpeg مش متسطّب على جهازك، "
                "فبعتلك الملف mp3 بدل الرسالة الصوتية.\n"
                "تسطّبه بأمر واحد: winget install Gyan.FFmpeg",
            )
            try:
                self.send_audio(chat_id, path, caption=item.get("text") or None)
            except Exception as exc:
                self.send(chat_id, f"ومقدرتش أبعت الملف كمان: {exc}\nالمسار: {path}")
            finally:
                speak.forget(path)

    # ---------- إعادة قراءة الإعدادات والإنبوكس (5.2) ----------
    def _config_note(self, text):
        if self.cfg.telegram_user_id:
            try:
                self.send(self.cfg.telegram_user_id, text)
            except Exception:
                pass



    # ---------- اختيار المزود والموديل ----------
    def send_providers(self, chat_id, edit_message_id=None):
        rows = []
        for name, spec in providers.PROVIDERS.items():
            ready = providers.is_ready(name, self.cfg)
            active = name == self.cfg.provider
            mark = "✅ " if active else ("⚪ " if not ready else "")
            rows.append([{"text": f"{mark}{spec.label}"[:60], "callback_data": f"prov:{name}"}])
        auto = str(getattr(self.cfg, "mode", "manual")) == "auto"
        text = (
            "المزودين:\n"
            f"الحالي: {providers.status_line(self.cfg)}\n\n"
            "اضغط على المزود اللي عايزه. ⚪ = لسه محتاج مفتاح في .env.\n"
            + (
                "التوجيه التلقائي شغال: نيكسورا بيختار حسب نوع المهمة (/route تشوف الخريطة)."
                if auto
                else "انت مختار مزود بنفسك. عايز ترجع للتلقائي؟ ابعت /auto."
            )
        )
        self._show(chat_id, text, rows, edit_message_id)

    def send_roles(self, chat_id, edit_message_id=None):
        self.router.reload()  # تعديل roles.json يبان من غير ما تقفل البوت
        rows = []
        for role in self.router.all_roles():
            mark = "✅ " if role.id == self.router.active else ""
            rows.append([{"text": f"{mark}{role.title}"[:60], "callback_data": f"role:{role.id}"}]) 
        current = self.router.role()
        text = (
            "الموظفين:\n"
            f"الحالي: {current.title}\n\n"
            "كل موظف ليه شخصية ومحادثة لوحده. اضغط على اللي عايزه."
        )
        self._show(chat_id, text, rows, edit_message_id)

    def route_summary(self):
        """جدول قصير: كل نوع مهمة ومرشحينه، والتبريد لو فيه."""
        mapping = getattr(self.router, "routing", None) or routing.RoutingMap()
        mode = (
            "تلقائي حسب نوع المهمة"
            if str(getattr(self.cfg, "mode", "auto")) == "auto"
            else "انت مختار المزود بنفسك"
        )
        lines = [
            "خريطة التوجيه (routing.json):",
            f"الوضع: {mode}",
            routing.summary_line(
                mapping,
                ready=lambda name: providers.is_ready(name, self.cfg),
                cooling=lambda name: providers.is_cooling(self.cfg, name),
            ),
            "",
            "تعدّلها من ملف routing.json جنب المشروع، و/routing تشوفها تاني.",
        ]
        return "\n".join(lines)

    def send_models(self, chat_id, name, edit_message_id=None):
        found = providers.models(name, self.cfg)
        rows = [
            [{"text": model[:60], "callback_data": f"mod:{name}:{i}"}]
            for i, model in enumerate(found[:12])
        ]
        rows.append([{"text": "✏️ موديل تاني (اكتبه)", "callback_data": f"mc:{name}"}])
        rows.append([{"text": "⬅️ رجوع للمزودين", "callback_data": "provs"}])
        head = f"موديلات {providers.label(name)}:"
        spec = providers.PROVIDERS.get(name)
        if spec and not providers.is_ready(name, self.cfg):
            head += f"\n⚠️ لسه محتاج مفتاح في .env — {spec.key_steps}\n{spec.signup_url}"
        if not found:
            head += "\n(معرفتش أجيب القايمة دلوقتي — اكتب اسم الموديل بنفسك)"
        self._show(chat_id, head, rows, edit_message_id)

    def _show(self, chat_id, text, rows, edit_message_id=None):
        keyboard = {"inline_keyboard": rows}
        if edit_message_id:
            try:
                self.call(
                    "editMessageText",
                    chat_id=chat_id,
                    message_id=edit_message_id,
                    text=text[:MAX_LEN],
                    reply_markup=json.dumps(keyboard, ensure_ascii=False),
                )
                return
            except Exception:
                pass  # لو التعديل فشل، ابعت رسالة جديدة
        self.send(chat_id, text, keyboard=keyboard)

    def apply_provider(self, chat_id, name, model=None):
        try:
            chosen, model = self.cfg.use(name, model)
        except ValueError as exc:
            self.send(chat_id, str(exc))
            return
        lines = [
            "تمام ✅",
            f"المزود: {providers.label(chosen)}",
            f"الموديل: {model or 'لسه مش متحدد'}",
        ]
        if not providers.is_ready(chosen, self.cfg):
            spec = providers.PROVIDERS.get(chosen)
            if spec:
                lines.append(f"\nلسه محتاج مفتاح في .env:\n{spec.key_steps}\n{spec.signup_url}")
        self.send(chat_id, "\n".join(lines))

    def handle_picker(self, chat_id, data, cb=None):
        message_id = ((cb or {}).get("message") or {}).get("message_id")
        if data == "provs":
            self.send_providers(chat_id, edit_message_id=message_id)
            return
        kind, _, rest = data.partition(":")
        if kind == "role":
            try:
                role = self.router.switch(rest)
            except ValueError as exc:
                self.send(chat_id, str(exc))
                return
            self.send(
                chat_id,
                f"تمام ✅ الموظف الحالي: {role.title}\n(محادثته لوحده، مش بتختلط بغيره)",
            )
            return
        if kind == "prov":
            self.send_models(chat_id, rest, edit_message_id=message_id)
            return
        if kind == "mc":
            self.expecting_model = rest
            self.send(chat_id, f"اكتب اسم الموديل بتاع {providers.label(rest)} وابعته.")
            return
        if kind == "mod":
            name, _, idx = rest.partition(":")
            found = providers.models(name, self.cfg)
            try:
                model = found[int(idx)]
            except Exception:
                self.send(chat_id, "الموديل ده مش متاح، اختار تاني.")
                return
            self.apply_provider(chat_id, name, model)

    def handle_message(self, msg):
        chat = msg.get("chat") or {}
        sender = msg.get("from") or {}
        chat_id, uid = chat.get("id"), sender.get("id")
        text = (msg.get("text") or "").strip()
        if chat_id is None or uid is None or not text:
            return

        # Setup mode: no user ID configured yet -> just hand back the ID.
        if not self.cfg.telegram_user_id:
            self.send(
                chat_id,
                "أهلا! 👋\n"
                f"رقم الـ ID بتاعك هو: {uid}\n\n"
                "حطه في ملف .env قدام NEXORA_TELEGRAM_USER_ID= "
                "واقفل البرنامج وشغّله تاني، وبعدها البوت هيبقى ليك انت بس.",
            )
            return

        if not allowed(uid, self.cfg.telegram_user_id):
            self.send(chat_id, "البوت ده خاص بصاحبه بس.")
            return

        if text in {"/roles", "/role", "الموظفين", "موظفين", "الموظف"}:
            self.expecting_model = None
            self.send_roles(chat_id)
            return

        if text in {"/providers", "/provider", "المزودين", "مزودين", "المزود"}:
            self.expecting_model = None
            self.send_providers(chat_id)
            return

        if text in {"/model", "الموديل", "موديل"}:
            self.expecting_model = None
            self.send_models(chat_id, self.cfg.provider)
            return

        if text in {"/auto", "auto", "تلقائي", "اوتوماتيك", "تلقائي حسب المهمة"}:
            self.expecting_model = None
            self.cfg.use_auto()
            self.send(
                chat_id,
                "تمام ✅ رجعت للتوجيه التلقائي: كل طلب بيروح للمزود والموديل "
                "الأنسب لنوعه (كود، إيطالي/ترجمة، تحليل طويل، محادثة سريعة، إبداع).\n"
                "عايز تثبّت مزود بنفسك تاني؟ /providers",
            )
            return

        if text in {"/route", "/routing", "التوجيه", "الخريطة"}:
            self.expecting_model = None
            self.send(chat_id, self.route_summary())
            return

        if self.expecting_model:
            name = self.expecting_model
            self.expecting_model = None
            self.apply_provider(chat_id, name, text.strip())
            return

        if text in {"/start", "/help", "أدوات", "ادوات"}:
            lines = [
                "نيكسورا تحت أمرك.",
                f"الموظف: {self.router.role().title}",
                f"المزود: {providers.status_line(self.cfg)}",
                "للتبديل: /roles للموظفين — /providers للمزود — /model للموديل — /auto تلقائي — /route الخريطة",
                "الأدوات المتاحة:",
            ]
            for name, meta in TOOLS.items():
                lock = "بيستأذنك الأول" if not meta["safe"] else "فورًا"
                lines.append(f"- {name}: {meta['desc']} ({lock})")
            self.send(chat_id, "\n".join(lines))
            return

        actions.audio_outbox()  # صوت قديم من دورة فاتت مش بيتبعت تاني
        try:
            outcome = turn.run_turn(
                self.router, text, execute=lambda plan: self.run_step(plan)
            )
        except Exception as exc:
            self.send(chat_id, f"مشكلة: {exc}")
            return

        if outcome.get("pending"):
            self.ask_approval(
                chat_id, outcome.get("plan") or {}, outcome.get("pending"), outcome.get("raw") or ""
            )
            return

        self.send(chat_id, render(outcome.get("say", ""), outcome.get("results") or []))
        # أي صوت اتولد (speak_italian) بيتبعت رسالة صوتية حقيقية، مش ملف.
        self.deliver_audio(chat_id)

    def run_step(self, plan):
        """خطوة على الموبايل: اللي محتاج موافقة مش بيتنفذ، بيرجع pending."""
        approvals = needs_approval(plan)
        if approvals:
            return {"pending": approvals}
        records = []
        say, results = run_plan(
            plan,
            # مفيش input() على الموبايل أبدًا: أي حاجة محتاجة موافقة بتترجع فوق
            confirm=lambda _msg: "n",
            on_result=lambda tool, args, text: records.append((tool, args, text)),
        )
        return {"say": say, "results": results, "records": records}

    def ask_approval(self, chat_id, plan, approvals, raw=""):
        """5.11: الموافقة من تليجرام مقفولة — مفيش زرار بينفّذ أي حاجة."""
        lines = ["⛔ الموافقة من تليجرام مقفولة في النسخة دي، فمفيش حاجة اتنفذت."]
        for a in approvals:
            lines.append(
                "• "
                + secret_guard.redact(describe_action(a.get("tool"), a.get("args") or {}))
            )
        lines.append("لو عايز تنفّذ حاجة محتاجة موافقة، افتح واجهة نيكسورا على الجهاز.")
        self.send(chat_id, "\n\n".join(lines))

    def handle_callback(self, cb):
        """أزرار تليجرام: اختيار المزود/الموديل بس. مفيش تنفيذ ومفيش موافقة."""
        uid = (cb.get("from") or {}).get("id")
        if not allowed(uid, self.cfg.telegram_user_id):
            self.call("answerCallbackQuery", callback_query_id=cb["id"], text="غير مصرح")
            return
        self.call("answerCallbackQuery", callback_query_id=cb["id"])

        data = cb.get("data") or ""
        picker_chat = ((cb.get("message") or {}).get("chat") or {}).get("id")
        if picker_chat is not None and (
            data == "provs"
            or data.startswith("prov:")
            or data.startswith("mod:")
            or data.startswith("mc:")
            or data.startswith("role:")
        ):
            self.handle_picker(picker_chat, data, cb)
            return
        if data.startswith(("ok:", "no:")):
            self.send(
                picker_chat or self.cfg.telegram_user_id,
                "⛔ الموافقة من تليجرام مقفولة في النسخة دي، فمفيش حاجة اتنفذت. "
                "افتح واجهة نيكسورا على الجهاز لو عايز تنفّذ حاجة محتاجة موافقة.",
            )


def _morning_loop(bot):
    """Send the morning brief once a day at the configured time."""
    from datetime import datetime

    from .brief import build_brief

    last_sent_date = None
    while True:
        try:
            hh, mm = (int(x) for x in str(bot.cfg.morning_time or "07:30").split(":")[:2])
        except Exception:
            hh, mm = 7, 30
        now = datetime.now()
        due = (now.hour, now.minute) >= (hh, mm)
        if bot.cfg.telegram_user_id and due and last_sent_date != now.date():
            try:
                bot.send(bot.cfg.telegram_user_id, "صباح الخير ☀️\n\n" + build_brief(bot.cfg.city))
                last_sent_date = now.date()
                print("اتبعتت رسالة الصبح على تليجرام ✅")
            except Exception as exc:
                print(f"معرفتش أبعت رسالة الصبح: {tls.short_error(exc)}")
                last_sent_date = now.date()  # don't spam retries all day
        time.sleep(30)


def serve(config):
    # شهادات النظام الأول: لو فيه VPN أو أنتي فيرس بيفحص الاتصالات، ده اللي
    # بيخلي الاتصال بتليجرام والمزودين يعدي بدل ما يقع بـ CERTIFICATE_VERIFY_FAILED.
    tls.enable_system_trust()
    if not config.telegram_token:
        print(
            "وضع الموبايل محتاج توكن بوت تليجرام. افتح ملف .env وحط:\n"
            "NEXORA_TELEGRAM_TOKEN=التوكن-بتاعك\n"
            "(خطوات عمل البوت من BotFather في README_AR.md)"
        )
        return
    SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
    from . import actions

    bot = Bot(config)

    def _progress(text):
        if config.telegram_user_id:
            try:
                bot.send(config.telegram_user_id, text)
                return
            except Exception:
                pass
        print(text, flush=True)

    actions.configure(config, bot.router, notifier=_progress)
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
    if gap and config.telegram_user_id:
        try:
            bot.send(config.telegram_user_id, gap)
        except Exception:
            print(gap, flush=True)
    print("بوت تليجرام شغال ✅ — ابعت رسالة للبوت من موبايلك. اضغط Ctrl+C للإيقاف.")
    if not config.telegram_user_id:
        print("(لسه مفيش NEXORA_TELEGRAM_USER_ID في .env — البوت هيرد عليك برقمك عشان تكمل الإعداد)")
    else:
        import threading

        threading.Thread(target=_morning_loop, args=(bot,), daemon=True).start()
        print(f"(رسالة الصبح هتتبعت كل يوم الساعة {config.morning_time} — طقس {config.city} + الأخبار)")
    # 5.11: إعادة قراءة الإعدادات بس. مفيش إنبوكس تحديثات ولا تحديث من جوه البرنامج.
    bot.live.start()
    offset = 0
    cert_warned = False
    while True:
        try:
            updates = call(config.telegram_token, "getUpdates", offset=offset, timeout=30)
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            if tls.is_cert_error(exc):
                # الشهادة مش هتصلح لوحدها: نقول السبب والحل مرة واحدة، وبعدها
                # بنحاول كل دقيقة بدل ما نغرق الكونسول بنفس السطر.
                if not cert_warned:
                    print(tls.certificate_error_text())
                    cert_warned = True
                print("لسه الشهادة مرفوضة — هجرب تاني كل دقيقة.")
                time.sleep(60)
                continue
            print(f"مشكلة اتصال: {exc} — هعيد المحاولة بعد 5 ثواني")
            time.sleep(5)
            continue
        for upd in updates:
            offset = upd["update_id"] + 1
            try:
                if "message" in upd:
                    bot.handle_message(upd["message"])
                elif "callback_query" in upd:
                    bot.handle_callback(upd["callback_query"])
            except Exception as exc:
                print(f"خطأ أثناء تنفيذ رسالة: {exc}")
