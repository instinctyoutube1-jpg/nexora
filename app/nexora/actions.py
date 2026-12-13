"""The tools Nexora can use on your machine.

Safety model:
- "safe" tools only read things or open a browser page -> run without asking.
- Every tool that writes files, moves files, sends your screen anywhere,
  changes the PC power state, or runs commands is NOT safe -> the executor
  asks you to confirm first.
- Text file operations are locked inside the nexora_files folder.
- Downloads sorting only ever MOVES files inside Downloads (never deletes).
- Backup only ever COPIES files (never deletes).
"""
import re
import sys
import time
import urllib.parse
import webbrowser
from datetime import datetime
from pathlib import Path

SANDBOX_DIR = Path(__file__).resolve().parent.parent / "nexora_files"

# ------------------------------------------------------------------ 5.11a
# النسخة دي نواة آمنة: أي مسار بيلمس ملفات برّه فولدر nexora_files مقفول،
# ومفيش مفتاح (ولا إعداد ولا متغير بيئة) بيفتحه. المقفول بيتشال من TOOLS فالموديل
# مش شايفه، ودالته بترجّع الرفض العربي ده لو اتنادت من أي مكان.
APP_DIR = SANDBOX_DIR.parent

# 5.11a: الحد بقى nexora_files نفسه، مش فولدر البرنامج كله. الأدوات اللي إعلانها
# فيه "config" هي الوحيدة اللي مسموح لها تلمس ملفات الإعداد دي بالمسار.
CONFIG_FILES = ("roles.json", "routing.json")

NOT_READY_TEXT = (
    "«{feature}» مش جاهزة في النسخة دي، فمش هعملها. النسخة الحالية نواة آمنة: "
    "الشات والترجمة والصوت الإيطالي والواجهة، وأي شغل على ملفات أو برامج الجهاز "
    "متوقف لحد ما يتبني من جديد."
)

DISABLED = {
    "read_file": "قراءة الملفات جوه نيكسورا",
    "search_files": "البحث في الملفات",
    "explain_code_file": "شرح ملفات الكود",
    "write_file": "كتابة الملفات",
    "create_project": "إنشاء المشاريع",
    "restore_backup": "رجوع النسخ الاحتياطية",
    "find_program": "البحث عن برامج على الجهاز",
    "inspect_target": "فحص برامج وملفات على الجهاز",
    "read_pc_file": "قراءة ملفات من على الجهاز",
    "preview_change": "معاينة تعديل ملفات على الجهاز",
    "apply_change": "تعديل ملفات على الجهاز",
    "show_changes": "مقارنة الملفات بنسخها الاحتياطية",
    "run_command": "تشغيل أوامر في الطرفية",
    "open_app": "فتح برامج الجهاز",
    "backup_folder": "النسخ الاحتياطي للفولدرات",
    "preview_downloads_sort": "ترتيب فولدر التنزيلات",
    "apply_downloads_sort": "تنفيذ ترتيب فولدر التنزيلات",
    "watch_folder": "مراقبة الفولدرات",
    "unwatch_folder": "إيقاف مراقبة الفولدرات",
    "list_watches": "عرض الفولدرات اللي تحت المراقبة",
    "yt_download": "تنزيل من يوتيوب",
    "music_download": "تنزيل الأغاني",
    "book_search": "البحث عن كتب",
    "book_download": "تنزيل الكتب",
    "convert_to_pdf": "التحويل لـ PDF",
    "read_pdf": "قراءة ملفات PDF",
    "screenshot_to_telegram": "لقطة الشاشة على تليجرام",
    "pc_power": "أوامر الطاقة (قفل/سكون/إطفاء)",
    "update_nexora": "التحديث من جوه البرنامج (التحديث في النسخة دي يدوي بس)",
    "ask_sara": "صندوق الصادر",
    "install_requirements": "تسطيب المكتبات",
}

REFUSE_OUTSIDE_APP = (
    "«{tool}» بتشتغل جوه فولدر nexora_files بس، والمسار ده برّه الفولدر: {path}\n"
    "النسخة دي مقفولة على ملفات نيكسورا هي بس، فمش هلمس حاجة برّه."
)

REFUSE_UNDECLARED = (
    "«{tool}» مبتاخدش المدخلات دي: {extra}. المدخلات المسموحة: {allowed}."
)

# مفاتيح في args معناها مسار على الجهاز: الحارس بيفحصها كلها.
PATH_ARG_KEYS = (
    "path",
    "file",
    "filepath",
    "folder",
    "dir",
    "directory",
    "source",
    "destination",
    "archive",
    "backup_path",
    "target",
)

_WIN_ABS = re.compile(r"^(?:[a-zA-Z]:[\\/]|\\\\)")


def not_ready(tool) -> str:
    """رسالة الرفض العربية لأداة مقفولة في النسخة دي."""
    feature = DISABLED.get(str(tool or ""), "الحاجة دي")
    return NOT_READY_TEXT.format(feature=feature)


def resolve_app_path(value):
    """المسار النهائي. المسار النسبي بيتحسب من nexora_files زي باقي الأدوات."""
    text = str(value or "").strip().strip('"')
    if not text:
        return None
    raw = text if sys.platform == "win32" else text.replace("\\", "/")
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = SANDBOX_DIR / path
    try:
        return path.resolve()
    except Exception:
        try:
            return path.absolute()
        except Exception:
            return None


def _inside(path, root) -> bool:
    """المسار ده جوه الفولدر ده؟ (نفسه أو تحتيه)"""
    try:
        path = Path(path).resolve()
        root = Path(root).resolve()
    except Exception:
        return False
    return path == root or root in path.parents


def declared_args(tool):
    """أسماء المدخلات اللي الأداة دي معلنة في السجل. أي مدخل تاني بيترفض."""
    meta = TOOLS.get(str(tool or "")) or {}
    return tuple(str(key) for key in (meta.get("args") or {}))


def allowed_config_files(tool):
    """ملفات الإعداد اللي الأداة دي مسموح لها تلمسها (لو إعلانها فيه config)."""
    meta = TOOLS.get(str(tool or "")) or {}
    if "config" not in tuple(meta.get("paths") or ()):
        return ()
    return tuple(APP_DIR / name for name in CONFIG_FILES)


def outside_app(value, tool=None) -> bool:
    """المسار ده برّه المسموح للأداة دي؟ (nexora_files + ملفات إعداد معلنة)"""
    text = str(value or "").strip().strip('"')
    if not text:
        return False
    if _WIN_ABS.match(text) and sys.platform != "win32":
        # مسار ويندوز مطلق على غير ويندوز: مستحيل يكون جوه فولدر نيكسورا.
        return True
    resolved = resolve_app_path(text)
    if resolved is None:
        return True
    if _inside(resolved, SANDBOX_DIR):
        return False
    for extra in allowed_config_files(tool):
        if _inside(resolved, extra) or _inside(extra, resolved):
            return False
    return True


def app_guard(tool, args) -> str:
    """الحارس الواحد قدام كل أداة فاضلة: رفض عربي لو هتلمس حاجة برّه المسموح."""
    for key, value in dict(args or {}).items():
        if str(key).lower() not in PATH_ARG_KEYS:
            continue
        if isinstance(value, (list, tuple, set)):
            values = list(value)
        else:
            values = [value]
        for item in values:
            if not isinstance(item, str) or not item.strip():
                continue
            if outside_app(item, tool=tool):
                return REFUSE_OUTSIDE_APP.format(
                    tool=str(tool or ""), path=item.strip()
                )
    return ""

# Runtime wiring: main/telegram call configure() once at startup.
_CONFIG = None
_ROUTER = None
_TIMER_MANAGER = None
_VOCAB_BOOK = None

# الأصوات اللي اتولدت في آخر دورة: الواجهة بتعرضها مشغّل صوت، وتليجرام بيبعتها
# كرسالة صوتية. بتتفضّى بعد كل دورة.
_AUDIO_OUTBOX = []
AUDIO_SUBDIR = "audio"

# سطر تقدم بيوصل للمستخدم وهو شغال (الواجهة/تليجرام/الطرفية) — مثلاً وقت التنزيل.
_NOTIFIER = None


def configure(config=None, router=None, notifier=None):
    """Give the tools access to the runtime config (Telegram, model, city) والراوتر."""
    global _CONFIG, _ROUTER, _NOTIFIER
    if config is not None:
        _CONFIG = config
    if router is not None:
        _ROUTER = router
    if notifier is not None:
        _NOTIFIER = notifier


def note(text):
    """سطر تقدم للمستخدم. الواجهة بتعرضه كسطر نظام، وتليجرام بيبعته في الشات."""
    text = str(text or "").strip()
    if not text:
        return ""
    if _NOTIFIER is not None:
        try:
            _NOTIFIER(text)
            return text
        except Exception:
            pass
    print(text, flush=True)
    return text


def _send_telegram(text=None, photo_path=None, caption=None):
    """Send a message or photo to the owner's Telegram. Returns True if sent."""
    cfg = _CONFIG
    if not cfg or not cfg.telegram_token or not cfg.telegram_user_id:
        return False
    from . import telegram

    try:
        if photo_path is not None:
            telegram.send_photo(
                cfg.telegram_token, cfg.telegram_user_id, photo_path, caption=caption
            )
        else:
            telegram.call(
                cfg.telegram_token,
                "sendMessage",
                chat_id=cfg.telegram_user_id,
                text=str(text),
            )
        return True
    except Exception:
        return False


def _notify(title, message):
    """Desktop notification + Telegram message (whichever is available)."""
    from . import notify

    notify.notify_desktop(title, message)
    _send_telegram(f"{title}\n{message}")


def _timer_alerts_on():
    """صوت المنبّه على النت + تليجرام مفتوحين؟ (مقفولين افتراضيًا)."""
    cfg = _CONFIG
    checker = getattr(cfg, "timer_alerts_enabled", None)
    if callable(checker):
        try:
            return bool(checker())
        except Exception:
            return False
    from . import profile

    return not profile.is_manual()


def _notify_local(title, message):
    """إشعار على الجهاز بس (منبّه النسخة اليدوية): مفيش تليجرام."""
    from . import notify

    try:
        notify.notify_desktop(title, message)
    except Exception:
        pass


def _timers():
    global _TIMER_MANAGER
    if _TIMER_MANAGER is None:
        from .timers import TimerManager

        SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
        if _timer_alerts_on():
            _TIMER_MANAGER = TimerManager(
                notify_fn=_notify, path=SANDBOX_DIR / "timers.json"
            )
        else:
            # النسخة اليدوية: المنبّه محلي بس. مفيش صوت على النت ومفيش تليجرام
            # من غير ما المستخدم يفتحهم بنفسه (NEXORA_TIMER_ALERTS=on).
            _TIMER_MANAGER = TimerManager(
                notify_fn=_notify_local,
                path=SANDBOX_DIR / "timers.json",
                speak_fn=lambda text: None,
            )
        # 5.6: المنبّهات محفوظة، فبنرجّعها أول ما نلمسها.
        _TIMER_MANAGER.restore()
    return _TIMER_MANAGER


def start_timers():
    """عند التشغيل: يرجّع المنبّهات المحفوظة.

    في النسخة اليدوية المنبّه اللي فات موعده بيتقال محليًا بس (إشعار على
    الجهاز): مش بيتكلم على النت ومش بيتبعت على تليجرام، إلا لو المستخدم فتح
    NEXORA_TIMER_ALERTS=on بنفسه.
    """
    try:
        manager = _timers()
        count = len(manager.list())
    except Exception:
        return 0
    if not _timer_alerts_on():
        print(
            "(المنبّهات المحفوظة اترجعت. التنبيه محلي بس: مفيش صوت على النت ولا تليجرام.)",
            flush=True,
        )
    return count

def _vocab():
    global _VOCAB_BOOK
    if _VOCAB_BOOK is None:
        from .vocab import VocabBook

        SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
        _VOCAB_BOOK = VocabBook(SANDBOX_DIR / "italian_vocab.json")
    return _VOCAB_BOOK


def _ask_plain(system, user_text):
    """سؤال للموديل فيه محتوى من جهاز المستخدم: بوابة واحدة، مزود مثبّت.

    بيرجع None لو مفيش موديل متظبط. لو المزود المثبّت وقع بيرفع ProviderError
    (مفيش تحويل صامت لمزود تاني بمحتوى ملفاته).
    """
    from . import disclosure

    return disclosure.ask_plain(system, user_text, _CONFIG)


def _config_paths():
    """مسارات roles.json و routing.json (من الراوتر لو موجود، وإلا ملفات المشروع)."""
    from . import configedit

    router = _ROUTER
    if router is not None:
        return Path(router.roles_path), Path(router.routing_path)
    return Path(configedit.ROLES_PATH), Path(configedit.ROUTING_PATH)


def _reload_router():
    """بعد تعديل ملف إعدادات: الراوتر يقراه على طول (بدل ما يستنى المراقب)."""
    router = _ROUTER
    if router is None:
        return False
    try:
        router.reload()
    except Exception:
        return False
    return True


def _audio_dir():
    """فولدر الصوت: مؤقت في النظام (مش جوا المشروع ولا جوا أي حاجة بتتزامن)،
    والملفات بتتشال أول ما تخلص أو بعد ساعة."""
    from . import speak as speech

    return speech.audio_root()


def audio_dir():
    """فولدر الصوت المؤقت الحالي."""
    return _audio_dir()


def audio_outbox():
    """(وبيفضّيها) الأصوات اللي اتولدت في الدورة دي."""
    global _AUDIO_OUTBOX
    items, _AUDIO_OUTBOX = _AUDIO_OUTBOX, []
    return items


def _remember_audio(path, text, voice, engine):
    _AUDIO_OUTBOX.append(
        {
            "path": str(path),
            "name": Path(path).name,
            "text": str(text or ""),
            "voice": str(voice or ""),
            "engine": str(engine or ""),
        }
    )
    return _AUDIO_OUTBOX[-1]


# 5.11a: فولدر الملفات المسموح للأدوات (nexora_files). المسار لازم يكون جواه.
def _files_path(relative):
    """مسار جوا nexora_files بس — أي حاجة برّه بترفض برفع ValueError."""
    target = resolve_app_path(relative if str(relative or "").strip() else ".")
    if target is None:
        raise ValueError("المسار مش مفهوم")
    if not _inside(target, SANDBOX_DIR):
        raise ValueError("المسار لازم يكون جوا فولدر nexora_files بس")
    SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
    return target


def open_website(url):
    """يفتح رابط في المتصفح: http أو https بس (مفيش file:// ولا javascript:)."""
    from .webpage import UnsafeUrl, check_browser_url

    try:
        safe = check_browser_url(url)
    except UnsafeUrl as exc:
        return str(exc)
    webbrowser.open(safe)
    return f"اتفتح في المتصفح: {safe}"


def web_search(query):
    url = "https://www.google.com/search?q=" + urllib.parse.quote(str(query))
    webbrowser.open(url)
    return f"بحث جوجل اتفتح: {query}"


def list_files(path="."):
    target = _files_path(path)
    if not target.exists():
        return f"المسار مش موجود: {path}"
    entries = []
    for p in sorted(target.rglob("*")):
        if len(entries) >= 200:
            entries.append("... (أكتر من 200 عنصر)")
            break
        rel = p.relative_to(SANDBOX_DIR)
        entries.append(("[فولدر] " if p.is_dir() else "") + str(rel))
    return "\n".join(entries) if entries else "(فاضي)"


# ---- v2 tools ----


def set_timer(minutes, message):
    tid, seconds = _timers().set(minutes, message)
    mins = float(minutes)
    pretty = f"{int(mins)} دقيقة" if mins >= 1 else f"{int(seconds)} ثانية"
    return (
        f"اتظبط المنبّه ✅ بعد {pretty} هفكرك بـ: {message} (رقم {tid}). "
        "هينبّه بصوت وبينطق النص، وهيوصلك إشعار على الجهاز وعلى تليجرام. "
        "والموعد محفوظ: لو قفلت نيكسورا وفتحته، المنبّه لسه شغال."
    )


def list_timers():
    active = _timers().list()
    if not active:
        return "مفيش منبّهات شغالة دلوقتي."
    lines = ["المنبّهات الشغالة:"]
    for t in active:
        rem = t["remaining_seconds"]
        pretty = f"{rem // 60} دقيقة و {rem % 60} ثانية" if rem >= 60 else f"{rem} ثانية"
        lines.append(f"- رقم {t['id']}: {t['message']} (فاضل {pretty})")
    return "\n".join(lines)


def cancel_timer(timer_id):
    if _timers().cancel(timer_id):
        return f"اتلغى المنبّه رقم {timer_id} ✅"
    return f"مفيش منبّه بالرقم {timer_id}. قول «المنبهات» عشان تشوف الأرقام."


def summarize_page(url):
    from .webpage import UnsafeUrl, fetch_page_text

    try:
        title, text = fetch_page_text(url)
    except UnsafeUrl as exc:
        return str(exc)
    except Exception as exc:
        return f"معرفتش أقرا الصفحة دي: {exc}"
    if not text:
        return "الصفحة مفيهاش محتوى أقدر أقراه."
    summary = _ask_plain(
        "أنت نيكسورا. لخّص محتوى صفحة الويب دي بالمصري في نقاط قصيرة (من 3 لـ 7 نقاط). "
        "لو المحتوى فاضي أو مش مفهوم قول كده. متخترعش معلومات مش في النص.",
        (f"عنوان الصفحة: {title}\n\n{text}" if title else text),
    )
    if summary:
        header = f"📄 ملخص «{title}»:\n" if title else "📄 الملخص:\n"
        return header + summary
    # No model configured (tests): hand back the extracted text.
    header = f"📄 {title}\n\n" if title else ""
    return header + text[:4000]


def conjugate_verb(verb):
    """تصريف فعل إيطالي: كل الصيغ، والمساعد، والشاذ بيتعلّم لوحده."""
    from .conjugate import conjugate

    return conjugate(verb)


def define_word(word):
    """معنى كلمة إيطالي بالمصري: المعنى، النوع، ومثال. لو مفيش مزود بيقول كده."""
    body = str(word or "").strip()
    if not body:
        return "قوللي الكلمة اللي عايز معناها، زي: معنى كلمة grazie."
    answer = _ask_plain(
        "أنت مدرّس إيطالي لمستخدم مصري. هتوصلك كلمة إيطالي، وردّك بالمصري "
        "في تلات سطور بالكتير وبالشكل ده بالظبط:\n"
        "المعنى: <المعنى بالعربي>\n"
        "النوع: <اسم مذكر/مؤنث والجمع لو اسم، أو فعل، أو صفة، أو تعبير>\n"
        "مثال: <جملة إيطالي قصيرة> — <ترجمتها>\n"
        "لو الكلمة مش إيطالي أو مش موجودة قول كده في سطر واحد. متخترعش معنى.",
        body,
    )
    if not answer:
        return (
            f"مقدرتش أدوّر على معنى «{body}» دلوقتي: مفيش مزود شغال "
            "(أو كل المزودين وقعوا). جرّب تاني بعد شوية."
        )
    return f"📖 «{body}»\n{answer.strip()}"


def _short_meaning(word):
    """ترجمة قصيرة للكلمة من الموديل (سطر واحد). None لو مفيش مزود."""
    answer = _ask_plain(
        "رجّع ترجمة الكلمة الإيطالي دي للعربي في سطر واحد بس، من غير أي شرح "
        "ومن غير أي كلام زيادة. لو مش إيطالي رجّع سطر فاضي.",
        str(word),
    )
    if not answer:
        return None
    first = ""
    for line in str(answer).splitlines():
        line = line.strip().strip("«»\"'").strip()
        if line:
            first = line
            break
    if not first:
        return None
    for prefix in ("المعنى:", "المعنى :", "الترجمة:", "الترجمة :"):
        if first.startswith(prefix):
            first = first[len(prefix):].strip()
    return first[:80] or None


def save_word(word, translation=""):
    """يحفظ كلمة في دفتر الإيطالي. لو مفيش ترجمة بيدوّر على معناها."""
    body = str(word or "").strip()
    if not body:
        return "قوللي الكلمة اللي أحفظها: «احفظ كلمة ciao يعني أهلاً»."
    meaning = str(translation or "").strip()
    if not meaning:
        meaning = _short_meaning(body)
        if not meaning:
            return (
                f"عايز معنى «{body}» معاها عشان الدفتر يبقى مفيد: "
                "«احفظ كلمة ciao يعني أهلاً»."
            )
    return _vocab().add(body, meaning)


def review_words(count=5):
    """مراجعة الكلمات المحفوظة: الأقل مراجعة الأول."""
    return _vocab().review(count)


SCREENSHOT_SUBDIR = "screenshots"
SCREENSHOT_RE = re.compile(r"^shot-\d{8}-\d{6}\.png$")
SCREENSHOT_KEEP = 20
SCREENSHOT_MAX_AGE = 3600  # ثانية: أي لقطة أقدم من كده بتتشال


def screenshot_folder() -> Path:
    """فولدر اللقطات (جوا nexora_files)."""
    return SANDBOX_DIR / SCREENSHOT_SUBDIR


def _screenshot_files(folder):
    """لقطات نيكسورا بس — أي صورة تانية في الفولدر مش بتتلمس."""
    folder = Path(folder)
    try:
        items = [item for item in folder.iterdir() if item.is_file()]
    except (OSError, AttributeError):
        return []
    return [item for item in items if SCREENSHOT_RE.match(item.name)]


def _shot_mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def prune_screenshots(folder=None, keep=None, max_age_seconds=None, now=None) -> list:
    """سياسة الاحتفاظ باللقطات، زي سياسة الصوت:

    - بتشيل **بس** الملفات اللي اسمها shot-YYYYMMDD-HHMMSS.png جوه فولدر
      اللقطات. أي صورة تانية للمستخدم مش بتتلمس.
    - اللي عمره فوق ساعة بيتشال، ولو عدّى الحد (٢٠) الأقدم بيتشال.
    """
    folder = Path(folder) if folder is not None else screenshot_folder()
    keep = SCREENSHOT_KEEP if keep is None else int(keep)
    limit = SCREENSHOT_MAX_AGE if max_age_seconds is None else float(max_age_seconds)
    moment = time.time() if now is None else float(now)
    files = sorted(_screenshot_files(folder), key=_shot_mtime)
    removed = []
    total = len(files)
    # الأحدث دايماً بيفضل: بنمشي من الأقدم للأحدث.
    for index, item in enumerate(files):
        age = moment - _shot_mtime(item)
        too_old = age > limit
        over_keep = (total - index) > keep
        if not too_old and not over_keep:
            continue
        try:
            item.unlink()
        except OSError:
            continue  # مقفولة دلوقتي: نحاول تاني في الفحص اللي بعده
        removed.append(item)
    return removed


def startup_prune_screenshots() -> list:
    """تنظيف مرة واحدة أول ما البرنامج يفتح (نفس قاعدة الاحتفاظ)."""
    return prune_screenshots()


def screenshot(send_to_telegram=False):
    """لقطة شاشة تتخزن في nexora_files/screenshots (بتستأذن الأول)."""
    try:
        from PIL import ImageGrab
    except ImportError:
        return (
            "لقطة الشاشة محتاجة مكتبة Pillow. المكتبات مش بتتسطّب من جوه البرنامج: "
            "افتح الطرفية في فولدر نيكسورا واكتب: pip install -r requirements.txt"
        )
    try:
        img = ImageGrab.grab()
    except Exception as exc:
        return f"معرفتش آخد لقطة شاشة: {exc}"
    folder = screenshot_folder()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        prune_screenshots(folder)
        path = folder / f"shot-{datetime.now().strftime('%Y%m%d-%H%M%S')}.png"
        img.save(path)
    except Exception as exc:
        return f"معرفتش أحفظ اللقطة: {exc}"
    if send_to_telegram and _send_telegram(
        photo_path=path, caption="📸 لقطة شاشة من نيكسورا"
    ):
        return f"اللقطة اتعملت واتبعتت على تليجرام ✅\n{path}"
    return f"اللقطة جاهزة ✅\n{path}"


def vocab_add(word, translation, note=""):
    return _vocab().add(word, translation, note)


def vocab_list():
    return _vocab().list_words()


def vocab_quiz(count=5):
    return _vocab().quiz(count)


def vocab_answers():
    return _vocab().answers()


def vocab_drill(count=3):
    book = _vocab()
    if not book.words:
        return "مفيش كلمات محفوظة لسه. ضيف كلمات الأول بـ «ضيف كلمة ... يعني ...»"
    import random

    count = max(1, min(int(count or 3), len(book.words)))
    picked = random.sample(book.words, count)
    words = "، ".join(w["word"] for w in picked)
    return (
        f"✍️ تمرين إيطالي: اكتب جملة إيطالي بكل كلمة من دول: {words}\n"
        "ابعت الجمل وأنا هصححها لك واحدة واحدة بالمصري."
    )


def morning_brief():
    from .brief import build_brief

    city = getattr(_CONFIG, "city", "Cairo") if _CONFIG else "Cairo"
    text = "صباح الخير ☀️\n\n" + build_brief(city)
    if _send_telegram(text):
        return text + "\n\n(اتبعت على تليجرام ✅)"
    return text + "\n\n(تليجرام مش متظبط، فده نص الرسالة بس)"


# ---- v4 tools: مهندس (يصلّح ويحسّن أدوات موجودة على الجهاز) ----


# ---- v4 tools: محمّل (يوتيوب، أغاني، كتب مجانية) ----


# ---- v5.2: الصوت الإيطالي، التحديث، وتعديل الإعدادات من الشات ----


def speak_italian(text="", voice=""):
    """ينطق نص إيطالي بصوت إيطالي (mp3 في nexora_files/audio) ويشغّله على الجهاز.

    text فاضي = يكرر آخر حاجة اتكلمت. voice فاضي = الصوت المختار في الإعدادات.
    """
    from . import speak as speech

    cfg = _CONFIG
    body = str(text or "").strip()
    repeated = False
    if not body:
        body = (cfg.last_spoken() if cfg is not None else "") or ""
        repeated = True
        if not body:
            return (
                "مفيش جملة إيطالي قلتها قبل كده عشان أكررها. ابعتلي الكلمة أو الجملة "
                "وأنا هقولها بصوت إيطالي."
            )

    chosen = ""
    if str(voice or "").strip():
        chosen = speech.voice_id(voice)
        if not chosen:
            return (
                f"الصوت «{voice}» مش معروف. المتاح: بنت أو راجل، أو اسم صوت من "
                "«الأصوات» (Giuseppe / Isabella / Diego / Elsa)."
            )
    if not chosen:
        chosen = getattr(cfg, "it_voice", "") or speech.DEFAULT_VOICE_ID

    path, engine, error = speech.synthesize(body, chosen, _audio_dir())
    if path is None:
        return error
    if cfg is not None:
        try:
            cfg.remember_spoken(body)
        except Exception:
            pass
    played = speech.play_file(path)
    _remember_audio(path, body, chosen, engine)

    lines = [f"🔊 قلت: «{body}» بصوت {speech.voice_label(chosen, engine)}."]
    if repeated:
        lines.append("(دي آخر جملة اتكلمت.)")
    lines.append(f"الملف: {path}")
    if not played:
        lines.append("بس مش قادر أشغّله لوحده على الجهاز ده — افتح الملف اللي فوق.")
    if engine == "gtts":
        lines.append("⚠️ edge-tts مشتغلش دلوقتي، فاستخدمت gTTS كبديل (صوته ثابت، مفيش بنت/راجل فيه).")
    return "\n".join(lines)


def _voice_choice(value):
    """رقم من القايمة، أو اسم صوت، أو معرّف كامل -> (معرّف الصوت, الوصف) أو (None, رسالة).

    المحلّل المحلي (speak.voice_id) بيشتغل الأول، فالأسماء بتحلّ من غير أي نداء
    للقايمة. القايمة بتتقرا للأرقام بس، وللأسماء اللي مش في المحلّل.
    """
    from . import speak as speech

    text = str(value or "").strip()
    if not text:
        return None, "قوللي رقم الصوت أو اسمه من قايمة «الأصوات»."
    if text.isdigit():
        voices = speech.italian_voices()
        index = int(text)
        if 1 <= index <= len(voices):
            item = voices[index - 1]
            return item["id"], speech.voice_note(item["id"], item.get("gender"))
        return None, f"مفيش صوت بالرقم {index}. اكتب «الأصوات» وشوف الأرقام."
    found = speech.voice_id(text)
    if found:
        return found, speech.voice_note(found)
    voices = speech.italian_voices()
    low = text.lower()
    for item in voices:
        short = item["id"].replace("it-IT-", "").replace("Neural", "").lower()
        if low in (item["id"].lower(), short):
            return item["id"], speech.voice_note(item["id"], item.get("gender"))
    if low.endswith("neural") and "-" in low:
        return text, speech.voice_note(text)
    return None, (
        f"مش لاقي صوت اسمه «{text}». الصوت لازم يكون «بنت» أو «راجل»، "
        "أو رقم/اسم من قايمة «الأصوات»."
    )


def list_italian_voices():
    """«الأصوات»: كل أصوات إيطالي اللي edge-tts بيوفرها، بوصف قصير."""
    from . import speak as speech

    voices = speech.italian_voices(refresh=True)
    if not voices:
        return (
            "مقدرتش أجيب قايمة الأصوات دلوقتي: edge-tts مش متسطّب أو النت واقع. "
            "اكتب «سطّب الناقص» لو المكتبة ناقصة، أو جرّب تاني بعد شوية."
        )
    lines = ["🎙️ أصوات إيطالي المتاحة (من edge-tts نفسه):"]
    for index, item in enumerate(voices, 1):
        note = speech.voice_note(item["id"], item.get("gender"))
        short = item["id"].replace("it-IT-", "").replace("Neural", "")
        lines.append(f"{index}. {short} — {note}")
    lines.append("")
    lines.append("جرب واحد: «جرب الصوت 2». وعجبك؟ «اختار الصوت 2».")
    return "\n".join(lines)


def try_italian_voice(choice):
    """«جرب الصوت X»: بينطق جملة إيطالي حقيقية بالصوت ده من غير ما يحفظه."""
    from . import speak as speech

    voice_id, label = _voice_choice(choice)
    if voice_id is None:
        return label
    sample = speech.SAMPLE_SENTENCE
    path, engine, error = speech.synthesize(sample, voice_id, _audio_dir(), allow_fallback=False)
    if path is None:
        return f"⛔ مقدرتش أسمّعك الصوت ده: {error}"
    speech.play_file(path)
    _remember_audio(path, sample, voice_id, engine)
    return (
        f"🎧 عيّنة بصوت {voice_id} ({label}):\n{sample}\n\n"
        "عجبك؟ «اختار الصوت» بنفس الرقم وأنا أحفظه."
    )


def set_italian_voice(voice):
    """يغيّر صوت الإيطالي (بنت/راجل) ويحفظه، وبيسمّعه عيّنة."""
    from . import speak as speech

    cfg = _CONFIG
    key = speech.voice_id(voice)
    label = speech.voice_label(key) if key else ""
    if not key:
        # رقم أو اسم من قايمة «الأصوات».
        voice_id, note = _voice_choice(voice)
        if voice_id is None:
            return note
        key, label = voice_id, f"{voice_id} ({note})"
    if cfg is None:
        return "الإعدادات مش متظبطة، فمقدرتش أحفظ الصوت."
    try:
        cfg.set_it_voice(key)
    except Exception as exc:
        return f"مقدرتش أحفظ الصوت: {exc}"

    lines = [f"تمام ✅ الصوت الإيطالي بقى {label}."]
    lines.append("الاختيار اتحفظ، ويفضل زي ما هو بعد ما تقفل وتفتح نيكسورا.")
    sample = speech.SAMPLE_SENTENCE
    path, engine, error = speech.synthesize(sample, key, _audio_dir(), allow_fallback=False)
    if path is None:
        lines.append("بس مقدرتش أعملك عيّنة دلوقتي: " + error)
        return "\n".join(lines)
    speech.play_file(path)
    _remember_audio(path, sample, key, engine)
    lines.append(f"عيّنة: {path}")
    return "\n".join(lines)


def role_edit(role_id, name="", emoji="", prompt="", enabled=None, provider="", model="", create=False):
    """يضيف/يعدّل/يقفل موظف في roles.json من الشات."""
    from . import configedit

    roles_path, _routing_path = _config_paths()
    text = configedit.role_edit(
        role_id,
        name=name,
        emoji=emoji,
        prompt=prompt,
        enabled=enabled,
        provider=provider,
        model=model,
        create=create,
        path=roles_path,
    )
    if text.startswith("تمام ✅"):
        _reload_router()
    return text


def routing_edit(kind, provider="", model="", position=1, label="", role_id=""):
    """يغيّر مرشح نوع مهمة (أو يربط موظف بنوع) في routing.json من الشات."""
    from . import configedit

    _roles_path, routing_path = _config_paths()
    text = configedit.routing_edit(
        kind,
        provider=provider,
        model=model,
        position=position,
        label=label,
        role_id=role_id,
        path=routing_path,
    )
    if text.startswith("تمام ✅"):
        _reload_router()
    return text


def learn_lesson(text=""):
    """«اتعلم: ...»: يحفظ درس في nexora-lessons.md (وبيقول حفظ إيه بالظبط)."""
    from . import lessons

    result = lessons.add(text)
    return result["message"]


def show_lessons():
    """«دروسي»: يعرض الدروس المحفوظة."""
    from . import lessons

    return lessons.show()


def translate_text(text="", target=""):
    """«ترجم»: ترجمة طبيعية بين العربي والإيطالي (والإنجليزي)."""
    from . import translate

    return translate.run(text, target=target, config=_CONFIG)


# name -> {"fn", "safe", "desc", "args"}
# safe=False means the executor asks for confirmation before running.
TOOLS = {
    "open_website": {
        "fn": open_website,
        "safe": True,
        "desc": "يفتح موقع في المتصفح",
        "args": {"url": "الرابط، مثال https://www.youtube.com"},
    },
    "web_search": {
        "fn": web_search,
        "safe": True,
        "desc": "بيعمل بحث جوجل في المتصفح",
        "args": {"query": "كلمات البحث"},
    },
    


    "list_files": {
        "fn": list_files,
        "safe": True,
        "desc": "بيوريك الملفات والفولدرات جوا nexora_files",
        "args": {"path": "مسار فولدر جوا nexora_files (اختياري، الافتراضي كل حاجة)"},
    },
    


    


    "summarize_page": {
        "fn": summarize_page,
        "safe": False,
        "desc": (
            "يلخّص صفحة ويب عامة (http/https بس) من رابطها بالمصري — "
            "بيستأذنك الأول قبل ما يفتح الصفحة"
        ),
        "args": {"url": "رابط الصفحة العامة (http أو https)"},
    },
    


    "set_timer": {
        "fn": set_timer,
        "safe": True,
        "desc": "يظبط منبّه/تذكير بعد عدد دقايق، ويوصل إشعار على الجهاز وتليجرام",
        "args": {"minutes": "عدد الدقايق (رقم)", "message": "نص التذكير"},
    },
    "list_timers": {
        "fn": list_timers,
        "safe": True,
        "desc": "يعرض المنبّهات الشغالة وأرقامها",
        "args": {},
    },
    "cancel_timer": {
        "fn": cancel_timer,
        "safe": True,
        "desc": "يلغي منبّه برقمه",
        "args": {"timer_id": "رقم المنبّه"},
    },
    "vocab_list": {
        "fn": vocab_list,
        "safe": True,
        "desc": "يعرض الكلمات الإيطالي المحفوظة في الدفتر",
        "args": {},
    },
    "vocab_quiz": {
        "fn": vocab_quiz,
        "safe": True,
        "desc": "يعمل اختبار سريع من الكلمات المحفوظة (أسئلة بس)",
        "args": {"count": "عدد الكلمات (اختياري، الافتراضي 5)"},
    },
    "vocab_answers": {
        "fn": vocab_answers,
        "safe": True,
        "desc": "يعرض إجابات آخر اختبار إيطالي",
        "args": {},
    },
    "vocab_drill": {
        "fn": vocab_drill,
        "safe": True,
        "desc": "تمرين كتابة جمل إيطالي بكلماته المحفوظة (وأنت بتصحح له بعدها)",
        "args": {"count": "عدد الكلمات (اختياري، الافتراضي 3)"},
    },
    


    


    


    "morning_brief": {
        "fn": morning_brief,
        "safe": True,
        "desc": "يجهز رسالة الصبح (طقس + أهم الأخبار) ويبعتها على تليجرام",
        "args": {},
    },
    


    


    


    


    


    


    


    "vocab_add": {
        "fn": vocab_add,
        "safe": False,
        "desc": "يحفظ كلمة إيطالي وترجمتها في دفتر الكلمات",
        "args": {
            "word": "الكلمة بالإيطالي",
            "translation": "المعنى بالعربي",
            "note": "ملاحظة اختيارية زي مثال أو تصريف",
        },
    },
    


    # ---- مهندس ----
    


    


    


    


    


    


    


    # ---- محمّل ----
    


    


    


    


    


    # ---- v5.2: الصوت الإيطالي ----
    "speak_italian": {
        "fn": speak_italian,
        "safe": True,
        "desc": (
            "ينطق كلمة أو جملة إيطالي بصوت إيطالي، يحفظها mp3 في nexora_files/audio، "
            "ويشغّلها على جهاز المستخدم ويقول مسار الملف. text فاضي = يكرر آخر جملة اتكلمت"
        ),
        "args": {
            "text": "النص الإيطالي زي ما هو (سيبه فاضي عشان يكرر آخر حاجة اتكلمت)",
            "voice": "male أو female (اختياري — الافتراضي الصوت المختار)",
        },
    },
    "set_italian_voice": {
        "fn": set_italian_voice,
        "safe": True,
        "desc": (
            "يغيّر صوت الإيطالي ويحفظه: «بنت» (Isabella) أو «راجل» (Diego)، أو اسم "
            "صوت زي Giuseppe، وبيسمّع عيّنة بعد التغيير"
        ),
        "args": {"voice": "بنت أو راجل أو اسم صوت (Giuseppe/Isabella/Diego/Elsa)"},
    },
    # ---- v5.2: تعديل الإعدادات والتحديث من الشات ----
    "role_edit": {
        "fn": role_edit,
        "safe": False,
        "desc": (
            "يضيف أو يعدّل أو يقفل موظف في roles.json (الاسم، الإيموجي، البرومبت، المزود، "
            "الموديل، مفتوح/مقفول). التغيير بيشتغل من غير إعادة تشغيل"
        ),
        "args": {
            "role_id": "id الموظف بحروف إنجليزي صغيرة (مثال: accountant) — نفسه لو بيضيف جديد",
            "name": "اسم الموظف اللي يظهر في القايمة (اختياري عند التعديل)",
            "emoji": "إيموجي واحد للموظف (اختياري)",
            "prompt": "تعليمات الموظف اللي بتتبعت للموديل (اختياري)",
            "enabled": "true عشان يتفتح أو false عشان يتقفل (اختياري)",
            "provider": "مزود خاص بالموظف زي gemini (اختياري)",
            "model": "موديل خاص بالموظف (اختياري)",
            "create": "true لو بيضيف موظف جديد مش موجود",
        },
    },
    "routing_edit": {
        "fn": routing_edit,
        "safe": False,
        "desc": (
            "يعدّل خريطة التوجيه في routing.json: يغيّر مزود/موديل مرشح لنوع مهمة "
            "(code/language/analysis/creative/chat)، أو يربط موظف بنوع"
        ),
        "args": {
            "kind": "نوع المهمة: code أو language أو analysis أو creative أو chat",
            "provider": "اسم المزود: gemini / openrouter / cloudflare / cohere / zai / custom",
            "model": "اسم الموديل (فاضي = الموديل الافتراضي للمزود)",
            "position": "ترتيب المرشح، 1 = الأول (اختياري)",
            "label": "اسم النوع اللي يظهر للمستخدم (اختياري، لنوع جديد)",
            "role_id": "لو عايز تربط موظف بنوع المهمة ده بدل ما تغيّر مرشح",
        },
    },
    "learn_lesson": {
        "fn": learn_lesson,
        "safe": False,
        "desc": (
            "يحفظ درس من تصحيح المستخدم في nexora-lessons.md (سطر بتاريخ)، والدروس دي "
            "بتتحمّل في برومبت كل موظف. بيرجّع رسالة فيها الدرس اللي اتحفظ"
        ),
        "args": {"text": "القاعدة بكلام مختصر وواضح"},
    },
    "show_lessons": {
        "fn": show_lessons,
        "safe": True,
        "desc": "يعرض دروس نيكسورا المحفوظة (اللي اتعلمها من المستخدم)",
        "args": {},
    },
    "translate_text": {
        "fn": translate_text,
        "safe": True,
        "desc": (
            "يترجم جملة ترجمة طبيعية زي ما ابن اللغة بيقولها (مش كلمة بكلمة) بين العربي "
            "والإيطالي والإنجليزي، وبيرجّع الترجمة وسطر ملاحظة قصير والحرفي لو يفرق"
        ),
        "args": {
            "text": "النص اللي هيتترجم زي ما هو",
            "target": "it أو ar أو en (اختياري — لو مش محدد بيتحدد من لغة النص)",
        },
    },
    


    


    "list_italian_voices": {
        "fn": list_italian_voices,
        "safe": True,
        "desc": "يعرض كل أصوات إيطالي المتاحة في edge-tts بوصف قصير لكل صوت",
        "args": {},
    },
    "try_italian_voice": {
        "fn": try_italian_voice,
        "safe": True,
        "desc": "ينطق جملة إيطالي حقيقية بصوت معيّن (رقم أو اسم) عشان المستخدم يقارن الأصوات",
        "args": {"choice": "رقم الصوت أو اسمه"},
    },
    "conjugate_verb": {
        "fn": conjugate_verb,
        "safe": True,
        "desc": "يصرّف فعل إيطالي في كل الصيغ (مضارع، ماضي قريب، ناقص، مستقبل، شرطي، شكية حاضرة وماضية، أمر) ويقول المساعد والشاذ",
        "args": {"verb": "الفعل في المصدر زي parlare أو essere"},
    },
    "define_word": {
        "fn": define_word,
        "safe": True,
        "desc": "يقول معنى كلمة إيطالي بالمصري: المعنى والنوع ومثال بترجمته",
        "args": {"word": "الكلمة الإيطالي"},
    },
    "save_word": {
        "fn": save_word,
        "safe": True,
        "desc": "يحفظ كلمة في دفتر الإيطالي (ولو مفيش ترجمة بيدوّر على معناها)",
        "args": {"word": "الكلمة الإيطالي", "translation": "معناها بالعربي (اختياري)"},
    },
    "review_words": {
        "fn": review_words,
        "safe": True,
        "desc": "يراجع الكلمات المحفوظة: بيسأل عن معانيها والأقل مراجعة الأول",
        "args": {"count": "عدد الكلمات (افتراضي 5)"},
    },
    


    "screenshot": {
        "fn": screenshot,
        "safe": False,
        "desc": "ياخد لقطة شاشة ويحفظها في nexora_files/screenshots (بيستأذن قبلها)",
        "args": {"send_to_telegram": "true لو عايزها تتبعت على تليجرام كمان"},
    },
    


}


# --------------------------------------------------- 5.11: تقليص السجل والحارس
def _refuse_disabled(name):
    """الأداة المقفولة بترفض نفسها لو اتنادت من أي مكان: مش بتشتغل خالص."""

    def call(*_args, **_kwargs):
        return not_ready(name)

    call.__name__ = str(name)
    call.__doc__ = "مقفولة في النسخة دي (5.11)."
    call._disabled = True
    return call


def _guarded(name, meta):
    """كل أداة فاضلة بتعدي من الحارس الواحد قبل ما تنفّذ أي حاجة.

    5.11a: قبل الحارس، الأداة بترفض أي مدخل مش معلن في السجل بتاعها. ده اللي
    كان بيسمح لـ url إنه يوصل لأداة مش بتاخده أصلًا.
    """
    fn = meta["fn"]
    declared = tuple(str(key) for key in (meta.get("args") or {}))
    allowed_text = ", ".join(declared) if declared else "مفيش"

    def call(**kwargs):
        extra = sorted(str(key) for key in kwargs if str(key) not in declared)
        if extra:
            return REFUSE_UNDECLARED.format(
                tool=str(name), extra=", ".join(extra), allowed=allowed_text
            )
        blocked = app_guard(name, kwargs)
        if blocked:
            return blocked
        return fn(**kwargs)

    call.__name__ = getattr(fn, "__name__", str(name))
    call.__doc__ = getattr(fn, "__doc__", "") or ""
    call._guarded = True
    call._declared = declared
    call._fn = fn
    return call


for _name in DISABLED:
    globals()[_name] = _refuse_disabled(_name)

TOOLS = {
    _name: dict(_meta, fn=_guarded(_name, _meta))
    for _name, _meta in TOOLS.items()
      }
