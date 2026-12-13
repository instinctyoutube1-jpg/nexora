"""حماية الأسرار: ملفات ممنوعة على المهندس + تشويش المفاتيح قبل أي عرض.

القواعد:
- ملفات الأسرار (.env، *.pem، *.key، id_rsa*، credentials*، *secret*، *.pfx،
  ومجلدات زي .ssh و.aws) المهندس مش بيقراها ولا بيعرضها ولا بيعدّلها، وبيقول
  للمستخدم ليه بالمصري.
- أي حاجة شكلها مفتاح (sk-...، AIza...، ghp_...، xox...، AKIA...، توكن تليجرام،
  JWT، Bearer، أو سطر فيه key/token/secret/password وبعده قيمة طويلة) بتتشال
  من نص النتايج قبل ما تتعرض على الشاشة، أو تتبعت على تليجرام، أو ترجع للموديل.
- المفتاح بيتستبدل بعلامة [محجوب]. العلامة دي ممنوع تتكتب في أي ملف على الجهاز،
  عشان مستحيل نكتب فوق سر بقيمة إحنا مشوفناهاش أصلًا.
"""
from __future__ import annotations

import re
from fnmatch import fnmatch

REDACTED = "[محجوب]"

REFUSE_SECRET = (
    "الملف ده فيه أسرار (مفاتيح أو باسوردات أو توكنات)، وأنا مش بقراه ولا بعرضه "
    "ولا بعدّله. لو عايز تغيّر حاجة فيه، غيّرها بنفسك، أو قولّي اسم الإعداد اللي "
    "محتاجه وأنا أساعدك من غير ما أشوف المفتاح."
)

# أسماء ملفات محجوبة (المقارنة بحروف صغيرة على اسم الملف بس).
SECRET_PATTERNS = (
    ".env",
    ".env.*",
    ".nexora_state.json",
    "*.pem",
    "*.key",
    "*.pfx",
    "*.p12",
    "*.keystore",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "credentials*",
    "*secret*",
    "*_token*",
    "*.kdbx",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
)

# فولدرات كلها أسرار.
SECRET_DIRS = (".ssh", ".aws", ".gnupg", ".kube")


def is_secret_name(name) -> bool:
    """اسم الملف نفسه (من غير مسار) شكله ملف أسرار؟"""
    low = str(name or "").strip().lower()
    if not low:
        return False
    return any(fnmatch(low, pattern) for pattern in SECRET_PATTERNS)


def is_secret_path(path) -> bool:
    """المسار (اسم الملف أو الفولدر اللي جواه) ملف أسرار؟"""
    try:
        parts = [p for p in str(path).replace("\\", "/").split("/") if p]
    except Exception:
        return False
    if not parts:
        return False
    if is_secret_name(parts[-1]):
        return True
    return any(part.lower() in SECRET_DIRS for part in parts[:-1])


def secret_reason(path) -> str:
    """'' لو الملف عادي، أو رسالة الرفض بالمصري لو فيه أسرار."""
    return REFUSE_SECRET if is_secret_path(path) else ""


# ------------------------------------------------------------------ التشويش
_KEY_SHAPES = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{10,}"),
    re.compile(r"\brk_(?:live|test)_[A-Za-z0-9]{10,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{12,}"),
    # توكن بوت تليجرام: أرقام : حروف
    re.compile(r"\b\d{8,12}:[A-Za-z0-9_\-]{30,}"),
    # JWT
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{10,}"),
)

_KEYWORD = (
    r"api[_-]?key|apikey|access[_-]?key|private[_-]?key|auth[_-]?key|"
    r"token|secret|password|passwd|pwd"
)

# سطر فيه كلمة مفتاح وبعده قيمة: KEY=value أو "key": "value" أو password: value
_KEY_VALUE = re.compile(
    r"(?i)([A-Za-z0-9_.\-]*?(?:" + _KEYWORD + r")[A-Za-z0-9_.\-]*)"
    r"([\"']?\s*[:=]\s*)"
    r"(?P<q>[\"']?)(?P<value>[^\s\"'#,;}]{8,})(?P=q)"
)

_LONG_TOKEN = re.compile(r"\b[A-Za-z0-9_\-]{40,}\b")


def _mask_kv(match) -> str:
    quote = match.group("q") or ""
    return f"{match.group(1)}{match.group(2)}{quote}{REDACTED}{quote}"


def _mask_long(match) -> str:
    token = match.group(0)
    # الهاشات (hex) مش أسرار، ونسيبها زي ما هي عشان مبوّش الكود اللي بيتعدّل.
    if all(ch in "0123456789abcdefABCDEF" for ch in token):
        return token
    digits = sum(ch.isdigit() for ch in token)
    if digits >= 4 and any(ch.isupper() for ch in token) and any(ch.islower() for ch in token):
        return REDACTED
    return token


def redact(text) -> str:
    """يرجّع النص بعد ما يشيل أي مفتاح شكله مفتاح. غير النصوص بترجع زي ما هي."""
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    if not text:
        return text
    out = text
    for pattern in _KEY_SHAPES:
        out = pattern.sub(REDACTED, out)
    out = _KEY_VALUE.sub(_mask_kv, out)
    out = _LONG_TOKEN.sub(_mask_long, out)
    return out


def has_redaction(text) -> bool:
    """فيه علامة حجب في النص؟"""
    return isinstance(text, str) and REDACTED in text
