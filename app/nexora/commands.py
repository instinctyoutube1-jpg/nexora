"""أوامر الشات القصيرة اللي بتتنفّذ على طول من غير ما الموديل يشوفها (5.2.1).

«حدث» و«حدّث» و«حدث نيكسورا» و«تحديث» و«update» كلهم نفس الأمر. نفس الحكاية
لباقي الأوامر: تغيير الصوت، تكرار آخر جملة، تسطيب المكتبات الناقصة. المقارنة
بتحصل بعد التطبيع (شوف arabic.normalize)، فمفيش حد محتاج يكتب الشدّة صح.

اللي مبيتطابقش بالظبط بيرجع None، والموديل بيتعامل معاه عادي زي أي رسالة.
"""
from __future__ import annotations

import re

from .arabic import clean, normalize

# كل شكل من دول = «حدّث» من غير مدخلات.
UPDATE_WORDS = {
    "حدث",
    "حدث نيكسورا",
    "حدث نفسك",
    "حدث البرنامج",
    "حدث التطبيق",
    "حدث النسخه",
    "تحديث",
    "تحديث نيكسورا",
    "تحديث النسخه",
    "update",
    "update nexora",
    "upgrade",
}

VOICE_MALE_WORDS = {
    "غير الصوت لراجل",
    "غير الصوت لرجل",
    "غير صوتك لراجل",
    "غير صوتك لرجل",
    "خليه راجل",
    "خلي الصوت راجل",
    "صوت راجل",
    "صوت رجل",
    "عايز صوت راجل",
    "عاوز صوت راجل",
    "male",
    "voice male",
}

VOICE_FEMALE_WORDS = {
    "غير الصوت لبنت",
    "غير صوتك لبنت",
    "غير الصوت لانثى",
    "غير الصوت لست",
    "خليه بنت",
    "خليها بنت",
    "خلي الصوت بنت",
    "صوت بنت",
    "صوت انثى",
    "عايز صوت بنت",
    "عاوز صوت بنت",
    "female",
    "voice female",
}

REPEAT_WORDS = {
    "كرر",
    "كرر تاني",
    "كررها",
    "كرر اخر حاجه",
    "كرر اخر جمله",
    "انطق تاني",
    "انطقها تاني",
    "نطقها تاني",
    "قولها تاني",
    "تاني",
}

DEPS_WORDS = {
    "سطب الناقص",
    "سطب المكتبات",
    "سطب المكتبات الناقصه",
    "نزل المكتبات",
    "نزل الناقص",
    "سطب المتطلبات",
    "install requirements",
    "install deps",
    "pip install",
}

# «اتعلم: ...» و«دروسي» — طبقة الدروس.
LEARN_WORDS = {"اتعلم", "تعلم", "اتعلملي", "learn"}
SHOW_LESSONS_WORDS = {"دروسي", "الدروس", "اللي اتعلمته", "اتعلمت ايه", "دروسى", "lessons"}

# «ترجم ...»: الترجمة الطبيعية. الكلمة نفسها وأي كلمة اتجاه بعدها.
TRANSLATE_WORDS = {"ترجم", "ترجمه", "translate", "ترجملي", "اترجم"}
SPEAK_TRANSLATION_WORDS = {
    "انطقها",
    "انطق الترجمة",
    "انطق الترجمه",
    "اسمعها",
    "قولها بصوت",
    "نطق الترجمة",
}

# «اسأل سارة <السؤال>»: بيكتب السؤال في صندوق الصادر.
_ASK_RE = re.compile(
    r"^(?:اسال|اسالها|ask)\s+(?:ساره|سارا|sara)\s*[:\-،]?\s*(.*)$"
)
_ASK_SHORT_RE = re.compile(r"^(?:اسالها|اسال)\s*[:\-،]?\s*(.*)$")

# 5.6: التصريف، معنى كلمة، حفظ كلمة، مراجعة الكلمات، وقراءة PDF.
CONJUGATE_WORDS = {"صرف", "صرفلي", "صرّف", "conjugate"}
SAVE_WORD_WORDS = {"احفظ", "احفظلي", "ضيف", "save"}
REVIEW_WORDS = {
    "راجع كلماتي",
    "راجع الكلمات",
    "مراجعة الكلمات",
    "مراجعه الكلمات",
    "مراجعة كلماتي",
    "review words",
}
DEFINE_PREFIXES = ("معنى كلمة ", "معني كلمة ", "معنى كلمه ", "عرف كلمة ", "define ")
PDF_PREFIXES = ("اقرا pdf ", "اقرأ pdf ", "اقرا ال pdf ", "read pdf ")
_SAVE_WORD_RE = re.compile(
    r"^(?:احفظ|احفظلي|ضيف|ضيفلي|save)\s+(?:كلمة|كلمه|word)\s+(.+)$"
)
_MEANS_RE = re.compile(r"\s+(?:يعني|معناها|معنى|بمعنى|=)\s+")

# 5.7: الأصوات الإيطالي: عرض، تجربة، واختيار.
VOICES_WORDS = {"الاصوات", "الأصوات", "اصوات ايطالي", "أصوات إيطالي", "voices", "voices it"}
_TRY_VOICE_RE = re.compile(r"^(?:جرب|جرّب|try)\s+(?:الصوت|صوت)\s+(.+)$")
_PICK_VOICE_RE = re.compile(
    r"^(?:اختار|اختر|حط|خلي|pick)\s+(?:الصوت|صوت)\s+(.+)$"
)

# كلمات بادئة لأوامر ليها مدخلات (لينك أو اسم ملف).
_UPDATE_PREFIXES = ("حدث ", "تحديث ", "update ", "upgrade ")


def _config():
    try:
        from . import actions

        return getattr(actions, "_CONFIG", None)
    except Exception:
        return None


def _strip_lead(text):
    return str(text or "").lstrip(":\-،, ").strip()


def _learn_plan(text):
    """«اتعلم: الدرس» / «اتعلم الدرس»."""
    words = str(text or "").strip().split(None, 1)
    if not words or clean(words[0]) not in LEARN_WORDS:
        return None
    rest = _strip_lead(words[1]) if len(words) > 1 else ""
    return _plan("learn_lesson", {"text": rest})


def _translate_plan(text):
    """«ترجم» / «ترجم: نص» / «ترجم للإيطالي: نص» / «ترجم للعربي: نص»."""
    words = str(text or "").strip().split()
    if not words or clean(words[0]) not in TRANSLATE_WORDS:
        return None
    from .translate import TARGET_WORDS

    target = ""
    rest = words[1:]
    if rest and clean(rest[0]) in TARGET_WORDS:
        target = TARGET_WORDS[clean(rest[0])]
        rest = rest[1:]
    body = _strip_lead(" ".join(rest))
    return _plan("translate_text", {"text": body, "target": target})


def _conjugate_plan(text):
    """«صرف andare» / «صرّف الفعل andare» / «conjugate andare»."""
    words = str(text or "").strip().split()
    if not words or clean(words[0]) not in CONJUGATE_WORDS:
        return None
    rest = [w for w in words[1:] if clean(w) not in {"الفعل", "كلمه", "كلمة"}]
    verb = " ".join(rest).strip()
    return _plan("conjugate_verb", {"verb": verb})


def _save_word_plan(text):
    """«احفظ كلمة ciao يعني أهلاً» / «احفظ كلمة ciao»."""
    match = _SAVE_WORD_RE.match(str(text or "").strip())
    if not match:
        return None
    body = match.group(1).strip()
    if not body:
        return None
    parts = _MEANS_RE.split(body, maxsplit=1)
    word = parts[0].strip()
    translation = parts[1].strip() if len(parts) > 1 else ""
    if not word:
        return None
    return _plan("save_word", {"word": word, "translation": translation})


def _define_plan(text):
    raw = str(text or "")
    lowered = raw.strip().lower()
    for prefix in DEFINE_PREFIXES:
        if lowered.startswith(prefix):
            word = raw.strip()[len(prefix):].strip()
            if word:
                return _plan("define_word", {"word": word})
    return None


def _pdf_plan(text):
    raw = str(text or "").strip()
    lowered = raw.lower()
    for prefix in PDF_PREFIXES:
        if lowered.startswith(prefix):
            rest = raw[len(prefix):].strip()
            if not rest:
                return None
            pages = ""
            match = re.search(r"(?:من\s+)?صفح(?:ة|ه)\s+(\d+(?:\s*-\s*\d+)?)\s*$", rest)
            if match:
                pages = match.group(1).replace(" ", "")
                rest = rest[: match.start()].strip()
            return _say(PDF_OFF_TEXT)
    return None


def _plan(tool, args=None):
    return {"say": "", "actions": [{"tool": tool, "args": args or {}}]}


# 5.11a: مفيش أمر محلي بيوجّه لأداة مقفولة. الأوامر اللي كان ليها أداة اتقفلت
# بقت رد كلام بس، بيقول الحقيقة وبس.
UPDATE_MANUAL_TEXT = (
    "التحديث في النسخة دي يدوي: اقفل نيكسورا، فك ضغط النسخة الجديدة في فولدر جديد، "
    "وشغّله من هناك. مفيش تحديث من جوه البرنامج."
)
OUTBOX_OFF_TEXT = (
    "صندوق الصادر (سارة) مش في النسخة دي، فمش هبعت سؤال. لو محتاج حاجة منها قولّي "
    "وأنا أقولك تعملها إزاي."
)
PDF_OFF_TEXT = (
    "قراءة ملفات PDF مش جاهزة في النسخة دي. النسخة الحالية نواة آمنة، والشغل على "
    "ملفات الجهاز متوقف."
)
DEPS_TEXT = (
    "المكتبات مش بتتسطّب من جوه البرنامج. افتح الطرفية في فولدر نيكسورا واكتب:\n"
    "pip install -r requirements.txt"
)


def _say(text):
    """رد محلي كلام بس: مفيش أداة هتتنفذ."""
    return {"say": text, "actions": []}


def plan_for(text):
    """خطة جاهزة لو الرسالة أمر معروف، أو None لو دي رسالة عادية."""
    body = clean(text)
    if not body:
        return None
    if body in UPDATE_WORDS:
        return _say(UPDATE_MANUAL_TEXT)
    if body in VOICE_MALE_WORDS:
        return _plan("set_italian_voice", {"voice": "male"})
    if body in VOICE_FEMALE_WORDS:
        return _plan("set_italian_voice", {"voice": "female"})
    if body in REPEAT_WORDS:
        return _plan("speak_italian", {"text": ""})
    if body in DEPS_WORDS:
        return _say(DEPS_TEXT)
    if body in SHOW_LESSONS_WORDS:
        return _plan("show_lessons")
    learned = _learn_plan(text)
    if learned is not None:
        return learned
    if body in SPEAK_TRANSLATION_WORDS:
        from . import translate

        last = translate.last(_config())
        if last:
            return _plan("speak_italian", {"text": last})
        return None
    translated = _translate_plan(text)
    if translated is not None:
        return translated
    if body in VOICES_WORDS:
        return _plan("list_italian_voices")
    for pattern, tool in ((_TRY_VOICE_RE, "try_italian_voice"),
                          (_PICK_VOICE_RE, "set_italian_voice")):
        match = pattern.match(str(text or "").strip())
        if match:
            choice = match.group(1).strip()
            if choice:
                if tool == "try_italian_voice":
                    return _plan(tool, {"choice": choice})
                return _plan(tool, {"voice": choice})
    if body in REVIEW_WORDS:
        return _plan("review_words")
    conjugated = _conjugate_plan(text)
    if conjugated is not None:
        return conjugated
    saved = _save_word_plan(text)
    if saved is not None:
        return saved
    defined = _define_plan(text)
    if defined is not None:
        return defined
    pdf = _pdf_plan(text)
    if pdf is not None:
        return pdf
    match = _ASK_RE.match(body)
    if match and match.group(1).strip():
        # السؤال بناخده من النص الأصلي (عشان كلامه يفضل زي ما هو).
        words = str(text or "").strip().split(None, 2)
        rest = words[2].strip() if len(words) > 2 else ""
        rest = rest.lstrip(":-،, ").strip()
        if rest:
            return _say(OUTBOX_OFF_TEXT)
    for prefix in _UPDATE_PREFIXES:
        if body.startswith(prefix):
            # المدخل (لينك أو اسم ملف) بناخده من النص الأصلي: اللينكات حساسة لحالة الحروف.
            parts = str(text or "").strip().split(None, 1)
            rest = parts[1].strip() if len(parts) > 1 else ""
            if rest:
                return _say(UPDATE_MANUAL_TEXT)
    return None


# علامة بتتحفظ في المحادثة بدل نص الأمر المحلي نفسه (خصوصية).
LOCAL_MARKER = "(أمر مباشر محلي — المحتوى مش محفوظ في المحادثة)"


def looks_local(text):
    """النص ده أمر محلي (أو علامته)؟ الأمر المحلي عمره ما بيتشال لمزود."""
    body = str(text or "").strip()
    if not body:
        return False
    if body.startswith("(أمر مباشر"):
        return True
    try:
        return plan_for(body) is not None
    except Exception:
        return False
