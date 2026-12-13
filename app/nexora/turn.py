"""دورة واحدة من الكلام: الموديل يخطط، الأدوات المسجّلة تشتغل، وخلاص.

5.11: النسخة دي نواة آمنة، فالدورة بقت خطوة واحدة:
- مفيش محتوى ملفات بيرجع للموديل، ومفيش مرجع ملف بيتحفظ في المحادثة.
- اللي بيتحفظ في المحادثة هو كلام نيكسورا اللي المستخدم شافه بس (say)، مش الخطة
  ولا أسماء الأدوات ولا أي مسار.
- مفيش إعادة استخدام صامتة لملف طلب قديم، لأن مفيش ملفات في الدورة أصلًا.
"""
from __future__ import annotations

from . import commands, secret_guard

MAX_STEPS = 1


def say_only(raw) -> str:
    """اللي يتحفظ في المحادثة: كلام نيكسورا للمستخدم بس، من غير أي أداة أو مسار."""
    from .brain import parse_plan

    try:
        plan = parse_plan(raw)
    except Exception:
        return ""
    return secret_guard.redact(str(plan.get("say") or "").strip())


def run_turn(router, user_text, execute, max_steps=MAX_STEPS, client_factory=None, on_progress=None):
    """دورة كاملة: سؤال -> خطة -> تنفيذ -> نتيجة. خطوة واحدة، مفيش تغذية راجعة.

    execute(plan) -> {"say": str, "results": [...], "pending": [...]}
    """
    local = commands.plan_for(user_text)
    if local is not None:
        raw, plan = "", local
        try:
            # 5.8: نص الأمر المحلي (ومعاه أي سر أو لينك أو سؤال خاص) عمره ما
            # بيتحفظ في المحادثة.
            router.remember(commands.LOCAL_MARKER)
        except Exception:
            pass
    else:
        raw, plan = router.ask(user_text, client_factory=client_factory)
        _remember(router, raw)

    result = execute(plan) or {}
    outcome = {
        "say": str(result.get("say") or ""),
        "results": list(result.get("results") or []),
        "pending": result.get("pending"),
        "plan": plan,
        "raw": raw,
        "turns": 1,
    }
    if on_progress is not None:
        on_progress(outcome["say"], outcome["results"])
    return outcome


def _remember(router, raw):
    """بيحفظ كلام نيكسورا بس. لو مفيش كلام، مش بيتحفظ أي حاجة."""
    text = say_only(raw)
    if not text:
        return
    try:
        router.remember(text)
    except Exception:
        pass
