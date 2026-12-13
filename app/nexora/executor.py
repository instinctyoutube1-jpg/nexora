"""Turns the model's JSON plan into real actions.

5.11: النسخة دي نواة آمنة، والقواعد بقت قصيرة:
- الأداة لازم تكون في السجل (TOOLS). اللي مش في السجل بيترفض.
- الأداة المقفولة (actions.DISABLED) بترجّع رسالة عربية إنها مش جاهزة.
- الحارس الواحد (actions.app_guard) شغال جوه الأداة نفسها قبل أي تنفيذ،
  فمسار برّه فولدر البرنامج بيترفض حتى لو الأداة اتنادت من مكان تاني.
- الأداة اللي مش آمنة بتستأذن على الجهاز (الطرفية أو الواجهة) قبل التنفيذ.
"""
import json

from . import secret_guard
from .actions import DISABLED, TOOLS, not_ready

# 5.11a: الموافقة بكلمة كاملة بس. "y" أو "نعم" أو "تمام" — مش "yes please"
# ومش أي نص بيبدأ بحرف منهم.
YES = frozenset({"y", "yes", "نعم", "أيوه", "ايوه", "تمام"})


def extract_json(text):
    """Pull the first JSON object out of the model's reply."""
    text = (text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = [l for l in lines if not l.strip().startswith("```")]
        text = "\n".join(lines).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("رد الموديل مفيهوش JSON صالح")
    return json.loads(text[start : end + 1])


def normalize_actions(plan):
    """actions ممكن تيجي list أو object واحد أو أي حاجة تانية — نرجّع list دايمًا.

    ده اللي بيمنع إن خطة فيها "actions": {...} تعدّي من غير موافقة المستخدم.
    """
    actions = (plan or {}).get("actions")
    if actions is None:
        return []
    if isinstance(actions, dict):
        actions = [actions]
    elif not isinstance(actions, list):
        actions = [actions]
    return [item for item in actions if isinstance(item, dict)]


def approval_card(tool, args, extra=None):
    """كارت الموافقة: نص للطرفية/الواجهة + حقول منظّمة."""
    return {
        "tool": str(tool or ""),
        "title": "محتاج موافقتك",
        "text": describe_action(tool, args, extra),
        "fields": dict((extra or {}).get("fields") or {}),
    }


def describe_action(tool, args, extra=None):
    """Short human-readable summary shown before asking for confirmation."""
    args = args or {}
    if tool in DISABLED:
        return "⛔ " + not_ready(tool)
    if tool == "role_edit":
        from . import actions as actions_mod
        from . import configedit

        roles_path, _routing_path = actions_mod._config_paths()
        return configedit.role_edit(
            args.get("role_id"),
            name=args.get("name") or "",
            emoji=args.get("emoji") or "",
            prompt=args.get("prompt") or "",
            enabled=args.get("enabled"),
            provider=args.get("provider") or "",
            model=args.get("model") or "",
            create=bool(args.get("create")),
            dry_run=True,
            path=roles_path,
        )
    if tool == "routing_edit":
        from . import actions as actions_mod
        from . import configedit

        _roles_path, routing_path = actions_mod._config_paths()
        return configedit.routing_edit(
            args.get("kind"),
            provider=args.get("provider") or "",
            model=args.get("model") or "",
            position=args.get("position") or 1,
            label=args.get("label") or "",
            role_id=args.get("role_id") or "",
            dry_run=True,
            path=routing_path,
        )
    if tool == "learn_lesson":
        text = str(args.get("text") or "").strip()
        if not text:
            return "⛔ اكتب الدرس بعد كلمة «اتعلم»: «اتعلم: قوللي النتيجة الأول»."
        return f"هحفظ الدرس ده في nexora-lessons.md: «{text[:120]}»"
    if tool == "show_lessons":
        from . import lessons

        return f"هعرض دروسك المحفوظة (الحد {lessons.MAX_LINES} سطر)."
    if tool == "translate_text":
        text = str(args.get("text") or "").strip()
        if not text:
            return "هيسألك عن الجملة اللي عايز تترجمها."
        target = str(args.get("target") or "").strip()
        from . import translate

        source, goal = translate.direction(text, target)
        return (
            f"هيترجم من {translate.LANG_NAMES.get(source, source)} لـ"
            f"{translate.LANG_NAMES.get(goal, goal)}: «{text[:80]}»"
        )
    if tool == "summarize_page":
        url = str(args.get("url") or "").strip()
        if not url:
            return "⛔ محتاج رابط صفحة عشان ألخصها."
        return f"هفتح الصفحة دي من النت: {url[:200]}\nوهقرا محتواها وألخصه لك بالمصري."
    if tool == "screenshot":
        extra_note = ""
        if str(args.get("send_to_telegram")).lower() in ("true", "1", "yes"):
            extra_note = " وتبعت على تليجرام"
        return f"أخذ لقطة شاشة للشاشة الحالية وحفظها في nexora_files/screenshots{extra_note}"
    if tool == "vocab_add":
        return f"حفظ كلمة في دفتر الإيطالي: {args.get('word')} = {args.get('translation')}"
    return f"{tool} بالمدخلات: {args}"


def precheck(tool, args):
    """رسالة رفض لو العملية دي مش المفروض تتوافق عليها أصلًا."""
    if tool in DISABLED:
        return not_ready(tool)
    if tool == "summarize_page":
        # 5.11a: مفيش طلب موافقة على رابط ملف أو عنوان محلي — بيترفض قبل السؤال.
        from .webpage import UnsafeUrl, check_url_shape

        url = str((args or {}).get("url") or "").strip()
        if not url:
            return "⛔ محتاج رابط صفحة عشان ألخصها."
        try:
            check_url_shape(url)
        except UnsafeUrl as exc:
            return "⛔ " + str(exc)
        return ""
    if tool in {"role_edit", "routing_edit"}:
        preview = describe_action(tool, args)
        # المعاينة اللي مش ناجحة = مش بنطلب موافقة على حاجة مش هتحصل.
        return "" if preview.startswith("هيعدّل") else preview
    return ""


def guard(tool, args):
    """(رفض أو "", بيانات داخلية) — كل اللي precheck بيرفضه بيترفض قبل السؤال."""
    blocked = precheck(tool, args)
    if blocked:
        return blocked, {}
    return "", {}


def needs_approval(plan):
    """الخطوات اللي لازم المستخدم يوافق عليها، بعد تنضيف شكل actions."""
    out = []
    for act in normalize_actions(plan):
        tool = act.get("tool")
        if tool in DISABLED:
            continue
        meta = TOOLS.get(tool)
        if meta is None or meta["safe"]:
            continue
        if precheck(tool, act.get("args") or {}):
            continue
        out.append(act)
    return out


def ask_confirm(confirm, message, card):
    """بيسأل اللي بينادي: لو بياخد كارت منظّم بيبعتهوله، وإلا النص بس."""
    try:
        return confirm(message, approval=card)
    except TypeError:
        return confirm(message)


def approved(answer) -> bool:
    """موافقة صريحة: كلمة كاملة من القايمة، مفيش أي زيادة عليها."""
    if not isinstance(answer, str):
        return False
    return answer.strip().lower() in YES


def run_plan(plan, confirm=None, on_result=None, on_start=None):
    """Execute a validated plan. confirm(message) -> 'y' to approve."""
    if confirm is None:
        confirm = lambda msg: input(msg)  # noqa: E731

    say = secret_guard.redact(str(plan.get("say", "")))
    results = []

    def emit(tool, args, text):
        text = secret_guard.redact(text)
        results.append(text)
        if on_result is not None:
            try:
                on_result(tool, args, text)
            except Exception:
                pass
        return text

    for act in normalize_actions(plan):
        tool = act.get("tool")
        args = act.get("args") or {}
        if tool in DISABLED:
            emit(tool, args, not_ready(tool))
            continue
        meta = TOOLS.get(tool)
        if meta is None:
            emit(tool, args, f"أداة مش موجودة: {tool} (اتخطت)")
            continue
        blocked, _extra = guard(tool, args)
        if blocked:
            emit(tool, args, blocked)
            continue
        if not meta["safe"]:
            card = approval_card(tool, args)
            message = (
                "\nنيكسورا عايز يعمل حاجة محتاجة موافقتك:\n"
                + secret_guard.redact(card["text"])
                + "\nموافق؟ اكتب y للتنفيذ أو أي حاجة تانية للإلغاء: "
            )
            answer = ask_confirm(confirm, message, card)
            if not approved(answer):
                emit(tool, args, "اتلغى بطلبك، ومفيش حاجة اتعملت.")
                continue
        if on_start is not None:
            on_start(tool)
        try:
            emit(tool, args, str(meta["fn"](**args)))
        except TypeError:
            emit(tool, args, f"مدخلات غلط للأداة {tool}: {sorted(args)}")
        except Exception as exc:  # never let one action kill the loop
            emit(tool, args, f"حصل خطأ في {tool}: {exc}")
    return say, results
