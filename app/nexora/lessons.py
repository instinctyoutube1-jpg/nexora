"""دروس نيكسورا (5.5): ملف صغير بيتعلّم منه، وبيتحمّل في كل موظف.

`nexora-lessons.md` في جذر المشروع: ملف نصي عادي، درس في كل سطر مع تاريخه.
بيتحمّل في البرومبت بتاع كل موظف فوق تعليمات الدور، فبيغيّر السلوك في كل دورة.

قواعد:
- سطر واحد لكل درس: `- YYYY-MM-DD: الدرس`.
- الحد ٦٠ سطر. لو زاد، الأقدم بيتشال، وبيقول كده.
- مفيش حفظ صامت: أي إضافة بترجع رسالة فيها الدرس اللي اتحفظ.
- الدمج من الإنبوكس: الاتنين بيتحفظوا، والتكرار الحرفي الأحدث تاريخًا بيكسب،
  ومفيش سطر بيتشال من عند المستخدم.
- الملف محمي من التحديث (updater.PROTECTED).
"""
from __future__ import annotations

import re
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FILE_NAME = "nexora-lessons.md"
MAX_LINES = 60
HEADER = "# دروس نيكسورا\n\nسطر واحد لكل درس، مع تاريخه. نيكسورا بيقرا الملف ده قبل كل رد.\n"

_LINE_RE = re.compile(r"^\s*[-*]\s*(?:(\d{4}-\d{2}-\d{2})\s*[:،-]\s*)?(.+?)\s*$")


def path_for(path=None) -> Path:
    return Path(path) if path else BASE_DIR / FILE_NAME


def today() -> str:
    return time.strftime("%Y-%m-%d")


def parse(text) -> list:
    """يقرا الملف ويرجع [{"date", "text"}] بالترتيب من الأقدم للأحدث."""
    out = []
    for raw in str(text or "").splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = _LINE_RE.match(line)
        if not match:
            continue
        body = match.group(2).strip()
        if not body:
            continue
        out.append({"date": match.group(1) or "", "text": body})
    return out


def render_lines(entries) -> str:
    rows = [HEADER]
    for entry in entries:
        date = entry.get("date") or today()
        rows.append(f"- {date}: {entry['text']}")
    return "\n".join(rows).rstrip() + "\n"


def load(path=None) -> list:
    target = path_for(path)
    try:
        return parse(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except Exception:
        return []


def _write(entries, path=None) -> bool:
    target = path_for(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(render_lines(entries), encoding="utf-8")
        tmp.replace(target)
        return True
    except OSError:
        return False


def cap(entries) -> tuple:
    """يقصّ لأحدث MAX_LINES. بيرجع (entries, عدد اللي اتشال)."""
    if len(entries) <= MAX_LINES:
        return entries, 0
    dropped = len(entries) - MAX_LINES
    return entries[dropped:], dropped


# النص الخام مش تعليمات للموديل. بس تفضيلات عرض محددة بتتحول لجمل ثابتة.
STYLE_PREFERENCES = {
    "متبدأش ردك بـ«تمام»": "متبدأش ردك بـ«تمام».",
    "قوللي النتيجة الأول": "قول النتيجة الأول في الرد.",
    "جاوبني باختصار": "خلّي الرد مختصر.",
    "كلمني بالمصري": "اكتب الرد بالمصري.",
}


def block(path=None) -> str:
    """تفضيلات عرض ثابتة بس. نصوص الدروس التانية محفوظة للمراجعة اليدوية."""
    choices = list(dict.fromkeys(
        STYLE_PREFERENCES[e["text"]] for e in load(path)[-MAX_LINES:]
        if e["text"] in STYLE_PREFERENCES
    ))
    if not choices:
        return ""
    return "تفضيلات في شكل الرد بس، مش موافقة على أي أداة:\n" + "\n".join(choices)


def add(text, path=None, when=None, source="") -> dict:
    """يضيف درس. بيرجع {"ok", "text", "message", "dropped"}."""
    body = " ".join(str(text or "").split())
    if not body:
        return {"ok": False, "text": "", "dropped": 0, "message": "مفيش درس يتكتب."}
    body = body[:300]
    date = str(when or today())
    entries = load(path)
    # تكرار حرفي: التاريخ بيتحدّث (الأحدث بيكسب) ومفيش سطر جديد.
    same = next((item for item in entries if item["text"] == body), None)
    if same is not None:
        same["date"] = date
        _write(entries, path)
        return {
            "ok": True,
            "text": body,
            "dropped": 0,
            "message": f"الدرس ده كان محفوظ قبل كده، حدّثت تاريخه: «{body}»",
        }
    entries.append({"date": date, "text": body})
    entries, dropped = cap(entries)
    if not _write(entries, path):
        return {
            "ok": False,
            "text": body,
            "dropped": 0,
            "message": f"⛔ مقدرتش أكتب في {FILE_NAME}. اتأكد إن الفولدر مش مقفول.",
        }
    message = f"تمام ✅ حفظت الدرس ({date}): «{body}»"
    if dropped:
        message += f"\n(الملف وصل {MAX_LINES} سطر، فشلت {dropped} درس من الأقدم)"
    return {"ok": True, "text": body, "dropped": dropped, "message": message}


def merge(incoming_text, path=None, when=None) -> dict:
    """يدمج دروس جاية من الإنبوكس مع اللي عنده من غير ما يمسح حاجة.

    بيرجع {"ok", "added": [نصوص], "updated": [نصوص], "dropped": n, "total": n, "message"}.
    """
    theirs = parse(incoming_text)
    if not theirs:
        return {
            "ok": False,
            "added": [],
            "updated": [],
            "dropped": 0,
            "total": len(load(path)),
            "message": f"ملف الدروس اللي في الإنبوكس مفيهوش أي سطر درس.",
        }
    mine = load(path)
    index = {item["text"]: item for item in mine}
    added, updated = [], []
    for entry in theirs:
        existing = index.get(entry["text"])
        if existing is None:
            mine.append({"date": entry["date"] or str(when or today()), "text": entry["text"]})
            index[entry["text"]] = mine[-1]
            added.append(entry["text"])
        elif (entry["date"] or "") > (existing.get("date") or ""):
            existing["date"] = entry["date"]
            updated.append(entry["text"])
    mine, dropped = cap(mine)
    if not _write(mine, path):
        return {
            "ok": False,
            "added": [],
            "updated": [],
            "dropped": 0,
            "total": len(load(path)),
            "message": f"⛔ مقدرتش أكتب في {FILE_NAME}.",
        }
    parts = [f"✅ ادمجت دروس الإنبوكس: {len(added)} جديد، {len(updated)} اتحدّث تاريخه."]
    if added:
        parts.append("جديد: " + " | ".join(added[:5]) + (" …" if len(added) > 5 else ""))
    if dropped:
        parts.append(f"(شلت {dropped} درس قديم عشان الحد {MAX_LINES} سطر)")
    parts.append(f"المجموع عندك دلوقتي: {len(mine)} درس.")
    return {
        "ok": True,
        "added": added,
        "updated": updated,
        "dropped": dropped,
        "total": len(mine),
        "message": "\n".join(parts),
    }


def preview_merge(incoming_text, path=None) -> str:
    """معاينة قبل الموافقة على دمج دروس من الإنبوكس."""
    theirs = parse(incoming_text)
    mine = load(path)
    if not theirs:
        return "⛔ الملف مفيهوش أي سطر درس."
    known = {item["text"] for item in mine}
    new = [entry["text"] for entry in theirs if entry["text"] not in known]
    head = f"ملف دروس في الإنبوكس: {len(theirs)} سطر، منهم {len(new)} جديد."
    lines = [head]
    if new:
        lines.append("الجديد:")
        for text in new[:8]:
            lines.append(f"- {text}")
        if len(new) > 8:
            lines.append(f"… و{len(new) - 8} كمان")
    if not new:
        lines.append("كله موجود عندك بالفعل — مفيش حاجة هتتغير غير التواريخ لو أحدث.")
    lines.append(f"عندك دلوقتي {len(mine)} درس، والحد {MAX_LINES} سطر.")
    return "\n".join(lines)


def show(path=None) -> str:
    """«دروسي»: عرض اللي اتعلمه."""
    entries = load(path)
    if not entries:
        return (
            "لسه مفيش دروس محفوظة. لما تصححلي حاجة أو تقول «اتعلم: ...» "
            f"هحفظها في {FILE_NAME} وهطبّقها بعد كده."
        )
    lines = [f"دروسي ({len(entries)} من {MAX_LINES} سطر):"]
    for entry in entries:
        lines.append(f"- {entry['date'] or '—'}: {entry['text']}")
    return "\n".join(lines)
