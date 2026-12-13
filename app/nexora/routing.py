"""التوجيه التلقائي (5.1): كل طلب بيروح للمزود والموديل الأنسب لنوعه.

الفكرة ببساطة:
- بنصنّف رسالة المستخدم لنوع مهمة صغير: كود، إيطالي/ترجمة، تحليل طويل،
  محادثة سريعة، إبداع. (الأنواع في `routing.json`، وتقدر تزوّد نوع جديد).
- كل نوع ليه قائمة مرشحين مرتّبة (مزود + موديل). الأول اللي عنده مفتاح
  ومش في فترة تبريد هو اللي بيرد.
- الخريطة في ملف `routing.json` جنب المشروع: بتتعدل بالنوت باد من غير كود.
- اللي اختار مزود بنفسه (أو الموظف عنده مزود خاص) بيكسب على الخريطة، ويرجع
  للتلقائي لما يطلب كده.
- لو مزود قال «حد الاستخدام خلص» أو رجّع 429، بيتحط في فترة تبريد، والتوجيه
  بيدور حواليه بدل ما يخبط فيه مع كل رسالة.

قاعدة الأمان اللي مابتتغيرش: الطلب اللي فيه محتوى ملفات المستخدم بيفضل على
المزود اللي اتثبت في الجلسة — التوجيه عمره ما بيكسر التثبيت ده.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from . import arabic

BASE_DIR = Path(__file__).resolve().parent.parent
ROUTING_PATH = BASE_DIR / "routing.json"

# ترتيب الحسم لو نوعين اتساووا في النتيجة (الأول يفوز).
KIND_ORDER = ("code", "language", "analysis", "creative", "chat")

# كلمات التصنيف. كل نوع ليه كلمات قوية (وزن 2) وضعيفة (وزن 1).
# الكلمات متخزنة بعد التطبيع (شوف normalize) فمفيش همزات ولا تشكيل.
BUILTIN_HINTS = {
    "code": {
        "strong": (
            "كود", "اكواد", "برمج", "برمجه", "سكريبت", "داله", "فنكشن", "بايثون",
            "جافا", "جافاسكريبت", "typescript", "html", "css", "sql", "json", "api",
            "regex", "class", "debug", "ديباج", "compile", "refactor", "ارور",
            "ايرور", "error", "bug", "stack trace", "pip", "powershell", "bash",
            "git", "docker", "خوارزميه", "algorithm", "loop", "function", "variable",
            "database", "داتابيز", "استعلام", "موديول", "مكتبه برمجيه",
        ),
        "weak": (
            "صلح", "اصلح", "تصليح", "مشروع", "build", "fix", "program", "برنامج",
            "تطبيق", "app", "تست", "test", "unit test", "سكربت",
        ),
    },
    "language": {
        "strong": (
            "ايطالي", "italian", "italia", "italiano", "ترجم", "ترجمه", "translate",
            "translation", "صحح", "تصحيح", "correction", "جرامر", "grammar", "نطق",
            "pronounce", "vocab", "مفردات", "اسباني", "فرنساوي", "الماني", "انجليزي",
            "english", "لغه", "language",
        ),
        "weak": (
            "كلمه", "كلمات", "جمله", "جمل", "معني", "قاعده", "قواعد", "verb", "فعل",
            "حرف جر", "درس", "تمرين",
        ),
    },
    "analysis": {
        "strong": (
            "لخص", "تلخيص", "ملخص", "summarize", "summary", "حلل", "تحليل", "analyze",
            "analysis", "قارن", "مقارنه", "compare", "تقرير", "report", "ابحث", "بحث",
            "research", "منطق", "رياضيات", "math", "proof", "استنتاج", "reasoning",
            "دراسه", "مراجعه", "ورقه بحثيه",
        ),
        "weak": (
            "مستند", "وثيقه", "article", "مقال", "طويل", "تفاصيل", "بالتفصيل",
            "اشرح", "explain", "ليه", "لماذا", "اسباب", "خطه", "plan", "دوك",
        ),
    },
    "creative": {
        "strong": (
            "بوست", "كابشن", "caption", "هوك", "hook", "عنوان", "عناوين", "title",
            "سكريبت فيديو", "فيديو", "قناه", "يوتيوب", "youtube", "قصه", "قصيده",
            "poem", "شعار", "لوجو", "logo", "تصميم", "design", "الوان", "colors",
            "اعلان", "محتوي", "content", "انستجرام", "تيك توك", "تويتر", "براند",
        ),
        "weak": (
            "اكتب", "كتابه", "فكره", "افكار", "ideas", "slogan", "brand", "اسم",
            "tagline", "كلمات تسويق", "ريبورتاج",
        ),
    },
    "chat": {"strong": (), "weak": ()},
}

DEFAULT_ROUTING = {
    "enabled": True,
    "default_kind": "chat",
    "cool_minutes": 20,
    "role_kinds": {
        "general": "",
        "researcher": "analysis",
        "coder": "code",
        "engineer": "code",
        "italian": "language",
        "creator": "creative",
        "designer": "creative",
        "work": "creative",
        "secretary": "chat",
        "gym": "chat",
        "downloader": "chat",
    },
    "routes": {
        "code": {
            "label": "كود",
            "why": "أقوى موديل مجاني في الكود والتعديل",
            "candidates": [
                {"provider": "gemini", "model": "gemini-3.8-flash"},
                {"provider": "zai", "model": "glm-4.7-flash"},
                {"provider": "openrouter", "model": ""},
                {"provider": "cohere", "model": ""},
            ],
        },
        "language": {
            "label": "إيطالي/ترجمة",
            "why": "أحسن موديل في الترجمة والتصحيح",
            "candidates": [
                {"provider": "gemini", "model": "gemini-3.8-flash"},
                {"provider": "cohere", "model": "command-a-plus-05-2026"},
                {"provider": "zai", "model": "glm-4.7-flash"},
            ],
        },
        "analysis": {
            "label": "تحليل طويل",
            "why": "أقوى موديل في التحليل والنصوص الطويلة",
            "candidates": [
                {"provider": "gemini", "model": "gemini-3.8-flash"},
                {"provider": "cohere", "model": "command-a-plus-05-2026"},
                {"provider": "openrouter", "model": ""},
                {"provider": "zai", "model": "glm-4.7-flash"},
            ],
        },
        "creative": {
            "label": "إبداع",
            "why": "أحسن موديل في الكتابة والأفكار",
            "candidates": [
                {"provider": "gemini", "model": "gemini-3.8-flash"},
                {"provider": "openrouter", "model": ""},
                {"provider": "zai", "model": "glm-4.7-flash"},
            ],
        },
        "chat": {
            "label": "محادثة سريعة",
            "why": "أسرع وأرخص رد للكلام السريع",
            "candidates": [
                {"provider": "gemini", "model": "gemini-3.5-flash-lite"},
                {"provider": "zai", "model": "glm-4.5-flash"},
                {"provider": "cohere", "model": "command-r7b-12-2024"},
                {"provider": "openrouter", "model": ""},
            ],
        },
    },
}

# رسالة طويلة (مستند ملزوق) = تحليل، إلا لو فيها إشارة كود واضحة.
LONG_TEXT_CHARS = 1500
LONG_TEXT_WEIGHT = 2

_DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u0640]")


def normalize(text) -> str:
    """تطبيع عربي بسيط: من غير تشكيل، والهمزات والألف والياء والتاء المربوطة موحّدة."""
    return arabic.normalize(text)


# ---------------------------------------------------------------- الخريطة


def _candidate(item):
    """مرشح واحد: {"provider", "model"} أو نص "gemini:gemini-3.8-flash"."""
    if isinstance(item, dict):
        provider = str(item.get("provider") or "").strip()
        model = str(item.get("model") or "").strip()
    elif isinstance(item, str):
        provider, _, model = item.partition(":")
        provider, model = provider.strip(), model.strip()
    else:
        return None
    if not provider:
        return None
    return {"provider": provider, "model": model}


def _kind_entry(kind, entry):
    entry = entry if isinstance(entry, dict) else {"candidates": entry}
    hints = entry.get("hints") or ()
    if isinstance(hints, str):
        hints = (hints,)
    strong = entry.get("strong")
    weak = entry.get("weak")
    if isinstance(strong, str):
        strong = (strong,)
    if isinstance(weak, str):
        weak = (weak,)
    return {
        "id": kind,
        "label": str(entry.get("label") or kind),
        "why": str(entry.get("why") or ""),
        "candidates": [
            c for c in (_candidate(item) for item in (entry.get("candidates") or [])) if c
        ],
        "strong": tuple(strong) if strong else (),
        "weak": tuple(weak) if weak else (),
        "hints": tuple(hints),
    }


def merge_map(data):
    """الملف اللي عدّله المستخدم فوق الافتراضي: الناقص بيكمّل من الافتراضي."""
    data = data if isinstance(data, dict) else {}
    merged = {
        "enabled": True,
        "default_kind": DEFAULT_ROUTING["default_kind"],
        "cool_minutes": DEFAULT_ROUTING["cool_minutes"],
        "role_kinds": dict(DEFAULT_ROUTING["role_kinds"]),
        "routes": {},
    }
    if "enabled" in data:
        merged["enabled"] = bool(data.get("enabled"))
    for key in ("default_kind",):
        value = str(data.get(key) or "").strip()
        if value:
            merged[key] = value
    try:
        minutes = int(data.get("cool_minutes"))
        if minutes > 0:
            merged["cool_minutes"] = minutes
    except (TypeError, ValueError):
        pass
    role_kinds = data.get("role_kinds")
    if isinstance(role_kinds, dict):
        for role_id, kind in role_kinds.items():
            merged["role_kinds"][str(role_id)] = str(kind or "").strip()

    routes = {kind: _kind_entry(kind, entry) for kind, entry in DEFAULT_ROUTING["routes"].items()}
    given = data.get("routes")
    if isinstance(given, dict):
        for kind, entry in given.items():
            kind = str(kind).strip()
            if not kind or not isinstance(entry, (dict, list)):
                continue
            base = routes.get(kind, _kind_entry(kind, {}))
            if isinstance(entry, dict):
                patch = dict(base)
                for key, value in entry.items():
                    if value is not None:
                        patch[key] = value
                routes[kind] = _kind_entry(kind, patch)
            else:
                routes[kind] = _kind_entry(kind, {"candidates": entry, "label": base["label"],
                                                  "why": base["why"]})
    merged["routes"] = routes
    if merged["default_kind"] not in routes:
        merged["default_kind"] = "chat" if "chat" in routes else next(iter(routes), "")
    return merged


def ensure_routing_file(path=None):
    """لو مفيش routing.json، نكتب النسخة الافتراضية عشان يعدّلها بسهولة."""
    path = Path(path or ROUTING_PATH)
    if not path.exists():
        path.write_text(json.dumps(DEFAULT_ROUTING, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


class RoutingMap:
    """خريطة التوجيه: التصنيف، والمرشحين، واختيار اللي بيرد."""

    def __init__(self, data=None, path=None):
        self.path = Path(path or ROUTING_PATH)
        self.data = merge_map(data if data is not None else DEFAULT_ROUTING)

    @classmethod
    def load(cls, path=None):
        path = Path(path or ROUTING_PATH)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        return cls(data if isinstance(data, dict) else {}, path)

    # ---------- خصائص ----------
    @property
    def enabled(self):
        return bool(self.data.get("enabled", True))

    @property
    def default_kind(self):
        return self.data.get("default_kind") or "chat"

    @property
    def cool_minutes(self):
        return int(self.data.get("cool_minutes") or 20)

    def kinds(self):
        return list(self.data["routes"])

    def label(self, kind):
        entry = self.data["routes"].get(kind) or {}
        return entry.get("label") or kind or ""

    def why(self, kind):
        entry = self.data["routes"].get(kind) or {}
        return entry.get("why") or ""

    def candidates(self, kind):
        entry = self.data["routes"].get(kind) or {}
        found = list(entry.get("candidates") or [])
        if not found and kind != self.default_kind:
            found = list((self.data["routes"].get(self.default_kind) or {}).get("candidates") or [])
        return found

    def role_kind(self, role_id):
        return str(self.data.get("role_kinds", {}).get(str(role_id or "")) or "")

    # ---------- التصنيف ----------
    def _hints(self, kind):
        builtin = BUILTIN_HINTS.get(kind, {})
        entry = self.data["routes"].get(kind) or {}
        strong = tuple(builtin.get("strong", ())) + tuple(
            normalize(item) for item in (entry.get("strong") or ()) if item
        )
        weak = tuple(builtin.get("weak", ())) + tuple(
            normalize(item) for item in (entry.get("weak") or ()) if item
        )
        extra = tuple(normalize(item) for item in (entry.get("hints") or ()) if item)
        return strong, weak + extra

    def scores(self, text):
        """نتيجة كل نوع للرسالة دي. الأعلى هو اللي بيفوز."""
        body = normalize(text)
        scores = {kind: 0 for kind in self.data["routes"]}
        for kind in self.data["routes"]:
            strong, weak = self._hints(kind)
            score = 0
            for word in strong:
                if word and word in body:
                    score += 2
            for word in weak:
                if word and word in body:
                    score += 1
            scores[kind] = score
        if "```" in str(text or ""):
            scores["code"] = scores.get("code", 0) + 3
        if len(body) >= LONG_TEXT_CHARS and scores.get("code", 0) < 3:
            # رسالة طويلة ملزوقة = مستند للتحليل، إلا لو فيها إشارة كود واضحة.
            scores["analysis"] = scores.get("analysis", 0) + LONG_TEXT_WEIGHT
        return scores

    def classify(self, text, role_id=""):
        """نوع المهمة للرسالة. مفيش إشارة؟ نوع الموظف، وبعده الافتراضي."""
        if not self.enabled:
            return self.default_kind
        scores = self.scores(text)
        best, best_score = "", 0
        for kind in KIND_ORDER:
            if kind in scores and scores[kind] > best_score:
                best, best_score = kind, scores[kind]
        for kind, score in scores.items():
            if kind not in KIND_ORDER and score > best_score:
                best, best_score = kind, score
        if best and best_score > 0:
            return best
        by_role = self.role_kind(role_id)
        if by_role in self.data["routes"]:
            return by_role
        return self.default_kind

    # ---------- الاختيار ----------
    def pick(self, kind, ready, cooling=None, now=None):
        """أول مرشح جاهز للنوع ده. بيرجع dict أو None.

        ready(name) -> bool     المزود عنده مفتاح ومتظبط
        cooling(name) -> bool   المزود في فترة تبريد (حد استخدام خلص)
        """
        candidates = self.candidates(kind)
        usable = [c for c in candidates if ready(c["provider"])]
        if not usable:
            return None
        avoided = False
        if cooling is not None:
            warm = [c for c in usable if not cooling(c["provider"])]
            if warm:
                usable, avoided = warm, len(warm) < len(candidates)
            # كلهم في تبريد: بنجرب الأول برضه بدل ما نقعد من غير رد
        chosen = dict(usable[0])
        why = self.why(kind)
        if avoided:
            why = (why + " — " if why else "") + "المزود الأول في فترة تبريد دلوقتي"
        chosen.update(
            {
                "kind": kind,
                "label": self.label(kind),
                "why": why,
                "avoided_cooling": bool(avoided),
            }
        )
        return chosen


# ---------------------------------------------------------------- العرض


def describe_route(info) -> str:
    """سطر قصير في الهيدر: الرد ده جه من مين وليه («كود ← gemini-3.8-flash»)."""
    info = info if isinstance(info, dict) else {}
    model = str(info.get("answered_model") or info.get("model") or "")
    provider = str(info.get("answered_provider") or info.get("provider") or "")
    shown = model or provider
    if not shown:
        return ""
    mode = str(info.get("mode") or "auto")
    if mode == "pinned":
        text = f"ملفات ← {shown} (مثبّت)"
    elif mode == "manual":
        text = f"اختيارك ← {shown}"
    elif mode == "role":
        text = f"الموظف ← {shown}"
    else:
        label = str(info.get("kind_label") or "")
        text = f"{label} ← {shown}" if label else f"تلقائي ← {shown}"
    if info.get("fell_back"):
        text += " (بديل)"
    return text


def summary_line(mapping: RoutingMap, ready, cooling=None, now=None):
    """جدول قصير للأنواع والمرشحين — بيتعرض في الشات أو الطرفية."""
    lines = []
    for kind in mapping.kinds():
        entry = mapping.data["routes"][kind]
        label = entry.get("label") or kind
        names = []
        for candidate in entry.get("candidates") or []:
            name = candidate["provider"] + (f":{candidate['model']}" if candidate["model"] else "")
            if not ready(candidate["provider"]):
                name += " (ناقص مفتاح)"
            elif cooling is not None and cooling(candidate["provider"]):
                name += " (تبريد)"
            names.append(name)
        lines.append(f"- {label}: " + " ← ".join(names or ["(مفيش مرشحين)"]))
    return "\n".join(lines)


def cooling_left(config, name, now=None) -> int:
    """كام دقيقة فاضلة في تبريد المزود ده (0 = مش في تبريد)."""
    until = 0.0
    try:
        until = float((getattr(config, "cooling", {}) or {}).get(name) or 0)
    except (TypeError, ValueError):
        until = 0.0
    left = until - (time.time() if now is None else now)
    return max(0, int(round(left / 60.0)))
