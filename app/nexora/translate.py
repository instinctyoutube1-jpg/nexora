"""الترجمة (5.4): المعنى الطبيعي اللي ابن اللغة بيقوله، مش كلمة بكلمة.

الطلب بيتبعت لمزود واحد بسؤال مخصوص للترجمة (مش لشخصية الموظف)، ويرجع JSON
فيه الترجمة الطبيعية، وسطر واحد عن أي فرق في المعنى أو المستوى، والنسخة
الحرفية بس لو الفرق بينها وبين الطبيعية يفرق فعلًا.

الاتجاه بيتحدد لوحده: عربي ← إيطالي، إيطالي ← عربي، إنجليزي ← عربي. ولو حدد
«للإنجليزي» أو «للعربي» أو «للإيطالي» بكلامه، كلامه هو اللي يمشي.

لو المزود وقع أو رجّع فاضي، بنقول كده بصراحة ومبنخترعش ترجمة.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import providers

LANG_NAMES = {"ar": "العربي", "it": "الإيطالي", "en": "الإنجليزي"}
STATE_NAME = ".nexora_translate.json"

SYSTEM_PROMPT = """أنت مترجم محترف بين العربي والإيطالي والإنجليزي، وبتعلّم إيطالي لمصري.
قواعدك:
- اترجم المعنى الطبيعي اللي ابن اللغة بيقوله فعلًا في الموقف ده، مش ترجمة كلمة بكلمة. لو الترجمة الحرفية غلط أو غريبة، اكتب الطبيعية.
- خلي المستوى زي الأصل: عامية مصرية تفضل عامية، وفصحى تفضل فصحى، والرسمي يفضل رسمي.
- ردك JSON بس، بالشكل ده بالظبط:
{"translation": "الترجمة الطبيعية", "note": "سطر واحد قصير جدًا عن أي فرق في المعنى أو المستوى، أو فاضي", "literal": "النسخة الحرفية بس لو مختلفة عن الطبيعية في حاجة تفرق، وإلا فاضي"}
- note سطر واحد قصير. ممنوع شرح نحو أو دروس أو كلام زيادة.
- لو النص ناقص أو مش مفهوم: translation فاضي و note يقول السبب في سطر."""


def _script_counts(text):
    arabic = len(re.findall(r"[\u0600-\u06FF]", text))
    latin = len(re.findall(r"[A-Za-zÀ-ÿ]", text))
    return arabic, latin


# كلمات بتفرّق الإيطالي عن الإنجليزي (حروف جر وأدوات شائعة).
_ITALIAN_HINTS = (
    "il ", "lo ", "la ", "gli ", "le ", "di ", "che ", "non ", "per ", "con ",
    "sono", "sei", "è ", "sei ", "questo", "questa", "molto", "perché", "anche",
    "cosa", "come ", "dove ", "quando", "vorrei", "grazie", "ciao", "buongiorno",
)
_ENGLISH_HINTS = (
    "the ", "is ", "are ", "was ", "you ", "and ", "with ", "this ", "that ",
    "what ", "how ", "when ", "please", "thanks", "hello", "would ", "can ",
)
_ITALIAN_CHARS = set("àèéìòùÀÈÉÌÒÙ")


def detect(text) -> str:
    """لغة النص: ar أو it أو en."""
    body = str(text or "")
    arabic, latin = _script_counts(body)
    if arabic and arabic >= latin:
        return "ar"
    if not latin:
        return "ar"
    low = " " + body.lower() + " "
    italian = sum(1 for hint in _ITALIAN_HINTS if hint in low)
    italian += sum(2 for char in body if char in _ITALIAN_CHARS)
    english = sum(1 for hint in _ENGLISH_HINTS if hint in low)
    return "it" if italian >= english and italian > 0 else "en"


TARGET_WORDS = {
    "للايطالي": "it",
    "للايطاليه": "it",
    "ايطالي": "it",
    "ايطاليه": "it",
    "italian": "it",
    "it": "it",
    "للعربي": "ar",
    "للعربيه": "ar",
    "عربي": "ar",
    "عربيه": "ar",
    "arabic": "ar",
    "ar": "ar",
    "للانجليزي": "en",
    "للانجليزيه": "en",
    "انجليزي": "en",
    "انجليزيه": "en",
    "english": "en",
    "en": "en",
}


def target_for(text, target="") -> str:
    """الاتجاه: اللي هو حدده الأول، وبعده الافتراضي حسب لغة النص."""
    from .arabic import clean

    wanted = clean(target)
    if wanted in TARGET_WORDS:
        return TARGET_WORDS[wanted]
    source = detect(text)
    if source == "ar":
        return "it"
    if source == "it":
        return "ar"
    return "ar"


def direction(text, target="") -> tuple:
    source = detect(text)
    goal = target_for(text, target)
    if source == goal:
        # النص أصلًا بلغة الهدف: بنترجم للعربي إلا لو هو عايز العكس.
        goal = "ar" if source != "ar" else "it"
    return source, goal


def _user_prompt(text, source, goal) -> str:
    return (
        f"اترجِم النص ده من {LANG_NAMES.get(source, source)} إلى {LANG_NAMES.get(goal, goal)}.\n"
        f"النص:\n{text}"
    )


def parse(raw) -> dict:
    """يقرا رد الموديل. بيرجع {"translation", "note", "literal"}."""
    body = str(raw or "").strip()
    if body.startswith("```"):
        body = re.sub(r"^```[a-zA-Z]*\s*", "", body)
        body = re.sub(r"\s*```$", "", body).strip()
    data = None
    try:
        data = json.loads(body)
    except Exception:
        start, end = body.find("{"), body.rfind("}")
        if start != -1 and end > start:
            try:
                data = json.loads(body[start : end + 1])
            except Exception:
                data = None
    if not isinstance(data, dict):
        # مفيش JSON: بنعتبر أول سطر هو الترجمة بدل ما نضيع الرد كله.
        first = next((line.strip() for line in body.splitlines() if line.strip()), "")
        return {"translation": first, "note": "", "literal": ""}
    return {
        "translation": str(data.get("translation") or "").strip(),
        "note": str(data.get("note") or "").strip(),
        "literal": str(data.get("literal") or "").strip(),
    }


def format_block(result, goal) -> str:
    """بلوك مختصر: الترجمة، وبعدها سطر ملاحظة، والحرفي بس لو يفرق."""
    translation = str(result.get("translation") or "").strip()
    note = str(result.get("note") or "").strip()
    literal = str(result.get("literal") or "").strip()
    lines = [f"«{translation}»"]
    if note:
        lines.append(f"ملاحظة: {note}")
    if literal and literal != translation:
        lines.append(f"حرفي: {literal}")
    if goal == "it":
        lines.append("تحب تسمعها؟ اكتب «انطقها».")
    return "\n".join(lines)


# ---------------------------------------------------------------- الحفظ


def state_path(config=None) -> Path:
    base = Path(getattr(config, "state_path", "state.json"))
    return base.with_name(STATE_NAME)


def remember(text, config=None):
    try:
        path = state_path(config)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"last": str(text or "")}, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def last(config=None) -> str:
    """آخر ترجمة إيطالي اتقالت (عشان «انطقها»)."""
    try:
        data = json.loads(state_path(config).read_text(encoding="utf-8"))
    except Exception:
        return ""
    return str(data.get("last") or "").strip() if isinstance(data, dict) else ""


# ---------------------------------------------------------------- التنفيذ


def run(text, target="", config=None, completer=None) -> str:
    """يترجم ويرجع بلوك عربي جاهز للعرض. بيرفع؟ لأ: بيرجع رسالة واضحة."""
    body = str(text or "").strip()
    if not body:
        return (
            "اكتب الجملة اللي عايز تترجمها بعد كلمة «ترجم»، زي: "
            "«ترجم: أهلاً، إزاي حالك؟» أو «ترجم للإيطالي: عايز أتمرن النهاردة»."
        )
    source, goal = direction(body, target)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": _user_prompt(body, source, goal)},
    ]
    call = completer or _complete
    try:
        raw = call(messages, config)
    except Exception as exc:
        reason = str(exc).strip() or type(exc).__name__
        return (
            f"⛔ مقدرتش أترجم دلوقتي: {reason}\n"
            "مفيش ترجمة اتكتبت، ومش هخترع واحدة. جرّب تاني بعد شوية."
        )
    result = parse(raw)
    if not result["translation"]:
        reason = result["note"] or "المزود رجّع رد فاضي"
        return (
            f"⛔ مقدرتش أترجم الجملة دي: {reason}\n"
            "مفيش ترجمة اتكتبت، ومش هخترع واحدة."
        )
    if goal == "it":
        remember(result["translation"], config)
    return format_block(result, goal)


def _complete(messages, config):
    """نداء المزود بسؤال الترجمة (JSON) — نفس مسار الاحتياط بتاع البرنامج."""
    text, _provider, _model = providers.complete(
        messages, config, json_mode=True, temperature=0.2
    )
    return text
