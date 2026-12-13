"""تعديل الموظفين وخريطة التوجيه من الشات (5.2).

الفكرة إن أغلب التعديلات ما تحتاجش نسخة جديدة: «زوّد موظف»، «اقفل الموظف
ده»، «خلي نوع الكود يمشي على موديل تاني». كل تعديل بيتحقق منه الأول، ولو
الملف هيتكتب بشكل بايظ بنرفض ومفيش أي كتابة.

كل الدوال ليها dry_run=True: بتحسب اللي هيتغير وترجّعه نص للمعاينة من غير ما
تكتب حاجة — ده اللي بيتعرض في كارت الموافقة قبل التنفيذ.
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from . import providers, routing

BASE_DIR = Path(__file__).resolve().parent.parent
ROLES_PATH = BASE_DIR / "roles.json"
ROUTING_PATH = BASE_DIR / "routing.json"

ROLE_ID_RE = re.compile(r"^[a-z0-9_-]{1,24}$")

_TRUE = {"true", "1", "yes", "y", "on", "مفتوح", "شغال", "فعل", "فعّل", "شغل", "شغّل"}
_FALSE = {"false", "0", "no", "n", "off", "مقفول", "قافل", "اتقفل", "اقفل", "قفل", "مش شغال"}


def as_bool(value):
    """True/False من قيمة جاية من الموديل، أو None لو مش مفهومة."""
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if not text:
        return None
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    return None


def read_json(path):
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON بايظ (سطر {exc.lineno}: {exc.msg})") from None
    return data if isinstance(data, dict) else {}


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def backup_to(path, folder):
    """نسخة من الملف الحالي في فولدر النسخ. بيرجع مسار النسخة أو None."""
    source = Path(path)
    if not source.is_file():
        return None
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = folder / f"{source.name}.{stamp}.bak"
    index = 2
    while target.exists():
        target = folder / f"{source.name}.{stamp}-{index}.bak"
        index += 1
    shutil.copy2(source, target)
    return target


# ---------------------------------------------------------------- الموظفين


def _roles_doc(path):
    data = read_json(path)
    if not isinstance(data.get("roles"), list) or not data["roles"]:
        data = json.loads(json.dumps(roles_default(), ensure_ascii=False))
    data.setdefault("default", "general")
    return data


def roles_default():
    from .roles import DEFAULT_ROLES

    return DEFAULT_ROLES


def _find_role(data, role_id):
    wanted = str(role_id or "").strip().lower()
    for index, item in enumerate(data.get("roles") or []):
        if isinstance(item, dict) and str(item.get("id") or "").strip().lower() == wanted:
            return index, item
    return -1, None


def _enabled_count(data, skip=None):
    total = 0
    for item in data.get("roles") or []:
        if not isinstance(item, dict):
            continue
        if skip is not None and item is skip:
            continue
        if as_bool(item.get("enabled", True)) is not False:
            total += 1
    return total


def role_edit(
    role_id,
    name="",
    emoji="",
    prompt="",
    enabled=None,
    provider="",
    model="",
    create=False,
    dry_run=False,
    path=None,
):
    """يضيف/يعدّل/يقفل موظف في roles.json. بيرجع نص عربي (معاينة أو نتيجة)."""
    path = Path(path or ROLES_PATH)
    rid = str(role_id or "").strip().lower()
    if not rid:
        return "محتاج id للموظف (حروف إنجليزي صغيرة وأرقام وشرطة، مثال: accountant)."
    if not ROLE_ID_RE.match(rid):
        return (
            f"الـ id «{role_id}» مش صالح. لازم حروف إنجليزي صغيرة وأرقام و - أو _ بس "
            "(مثال: accountant أو fitness_coach)."
        )
    wanted_enabled = as_bool(enabled) if enabled is not None else None
    if enabled is not None and wanted_enabled is None:
        return f"مفهمتش «{enabled}» — اكتب مفتوح/مقفول (أو true/false)."

    try:
        data = _roles_doc(path)
    except ValueError as exc:
        return f"⛔ مش هعدّل roles.json لأنه بايظ أصلاً: {exc}. صلّحه أو رجّعه من نسخة احتياطية."

    index, role = _find_role(data, rid)
    changes = []
    if role is None:
        if not (create or name or prompt):
            known = "، ".join(
                str(item.get("id")) for item in data.get("roles") or [] if isinstance(item, dict)
            )
            return (
                f"مفيش موظف بالـ id «{rid}». الموجودين: {known}. "
                "لو عايز تضيفه: قول «ضيف موظف جديد اسمه كذا» أو ابعت create=true."
            )
        role = {
            "id": rid,
            "name": str(name or rid).strip(),
            "emoji": str(emoji or "🤖").strip() or "🤖",
            "enabled": True if wanted_enabled is None else wanted_enabled,
            "prompt": str(prompt or "").strip(),
            "provider": str(provider or "").strip(),
            "model": str(model or "").strip(),
        }
        data.setdefault("roles", []).append(role)
        changes.append(f"موظف جديد: {role['name']} ({rid})")
        changes.append(f"عدد الموظفين بقى {len(data['roles'])}")
        action = "add"
    else:
        action = "edit"
        if name and str(name).strip() != str(role.get("name") or ""):
            changes.append(f"الاسم: {role.get('name') or '(فاضي)'} ← {str(name).strip()}")
            role["name"] = str(name).strip()
        if emoji and str(emoji).strip() != str(role.get("emoji") or ""):
            changes.append(f"الإيموجي: {role.get('emoji') or '🤖'} ← {str(emoji).strip()}")
            role["emoji"] = str(emoji).strip()
        if prompt and str(prompt).strip() != str(role.get("prompt") or ""):
            changes.append("البرومبت (تعليمات الموظف): اتغير")
            role["prompt"] = str(prompt).strip()
        if provider and str(provider).strip() != str(role.get("provider") or ""):
            changes.append(
                f"المزود: {role.get('provider') or '(حسب التوجيه)'} ← {str(provider).strip()}"
            )
            role["provider"] = str(provider).strip()
        if model and str(model).strip() != str(role.get("model") or ""):
            changes.append(f"الموديل: {role.get('model') or '(حسب التوجيه)'} ← {str(model).strip()}")
            role["model"] = str(model).strip()
        if wanted_enabled is not None and wanted_enabled != (as_bool(role.get("enabled", True)) is not False):
            changes.append(
                f"الحالة: {'مفتوح' if role.get('enabled', True) else 'مقفول'} ← "
                f"{'مفتوح' if wanted_enabled else 'مقفول'}"
            )
            role["enabled"] = bool(wanted_enabled)
        if not changes:
            return "مفيش حاجة اتغيرت — دي نفس القيم اللي موجودة بالفعل."

    if wanted_enabled is False and _enabled_count(data) == 0:
        return (
            "⛔ مينفعش أقفل كل الموظفين: لازم واحد مفتوح على الأقل، وإلا نيكسورا "
            "مش هيلاقي مين يرد."
        )

    from .roles import parse_roles

    try:
        parse_roles(data)
    except ValueError as exc:
        return f"⛔ التعديل ده بيخلي roles.json بايظ ({exc})، فمش هكتبه."

    head = "هيعدّل roles.json:" if dry_run else "تمام ✅"
    body = "\n".join(f"- {line}" for line in changes)
    tail = "" if dry_run else " (اتحفظ، وشغال من دلوقتي من غير إعادة تشغيل)"
    if dry_run:
        return f"{head}\n{body}"
    write_json(path, data)
    return f"{head}\n{body}{tail}"


# ---------------------------------------------------------------- الخريطة


def _routing_doc(path):
    try:
        data = read_json(path)
    except ValueError:
        raise
    if not isinstance(data.get("routes"), dict) or not data["routes"]:
        data = json.loads(json.dumps(routing.DEFAULT_ROUTING, ensure_ascii=False))
    return data


def routing_edit(
    kind,
    provider="",
    model="",
    position=1,
    label="",
    role_id="",
    dry_run=False,
    path=None,
):
    """يغيّر مرشح نوع مهمة (أو يربط موظف بنوع) في routing.json."""
    path = Path(path or ROUTING_PATH)
    key = str(kind or "").strip().lower()
    if not key:
        return "محتاج نوع المهمة (code / language / analysis / creative / chat، أو نوع جديد)."
    try:
        data = _routing_doc(path)
    except ValueError as exc:
        return f"⛔ مش هعدّل routing.json لأنه بايظ أصلاً: {exc}. صلّحه الأول."

    routes = data.setdefault("routes", {})
    created = False
    if key not in routes or not isinstance(routes.get(key), dict):
        routes[key] = {
            "label": str(label or kind).strip(),
            "why": "",
            "candidates": [],
        }
        created = True

    if role_id:
        data.setdefault("role_kinds", {})[str(role_id).strip()] = key
        changes = [f"الموظف «{role_id}» بقى بيستخدم نوع «{key}»."]
    else:
        name = str(provider or "").strip()
        if not name:
            return "محتاج اسم المزود (gemini / openrouter / cloudflare / cohere / zai / custom)."
        if name not in providers.PROVIDERS and name != "custom":
            known = ", ".join(providers.PROVIDERS)
            return f"مزود مش معروف: {name}. المتاح: {known}."
        try:
            index = int(position or 1)
        except (TypeError, ValueError):
            index = 1
        index = max(1, index)
        candidates = routes[key].setdefault("candidates", [])
        entry = {"provider": name, "model": str(model or "").strip()}
        while len(candidates) < index:
            candidates.append({"provider": "", "model": ""})
        old = candidates[index - 1]
        candidates[index - 1] = entry
        changes = [
            f"النوع «{routes[key].get('label') or key}» — المرشح رقم {index}: "
            f"{(old or {}).get('provider') or '(فاضي)'}:{(old or {}).get('model') or ''} ← "
            f"{name}:{entry['model']}"
        ]
        if created:
            changes.insert(0, f"نوع جديد: {routes[key].get('label')} ({key})")

    from .liveconfig import routing_problem

    merged = routing.RoutingMap(data, path)
    problem = routing_problem(merged)
    if problem:
        return f"⛔ التعديل ده بيخلي الخريطة بايظة ({problem})، فمش هكتبه."

    if dry_run:
        return "هيعدّل routing.json:\n" + "\n".join(f"- {line}" for line in changes)
    write_json(path, data)
    return (
        "تمام ✅\n"
        + "\n".join(f"- {line}" for line in changes)
        + "\n(اتحفظ، والتوجيه بيستخدمه من أول رسالة جاية — من غير إعادة تشغيل)"
    )


# ---------------------------------------------------------------- ملفات جاهزة


def install_config(source, kind="", backup_dir=None, path=None, payload=None):
    """ينزّل roles.json أو routing.json جاهز من برّه (إنبوكس) بعد التحقق منه.

    بيرجع (رسالة عربي, ok). الملف البايظ بيترفض من غير أي كتابة.

    payload: البايتات اللي اتحققت خلاص — لو جت، مفيش قراءة تانية للمسار.
    """
    source = Path(source)
    name = str(kind or source.name).strip().lower()
    if name.endswith(".json"):
        name = name[:-5]
    if name not in {"roles", "routing"}:
        return f"ملف إعدادات مش معروف: {source.name} (المسموح roles.json أو routing.json).", False
    target = Path(path or (ROLES_PATH if name == "roles" else ROUTING_PATH))
    try:
        if payload is None:
            text = source.read_text(encoding="utf-8")
        else:
            text = payload.decode("utf-8") if isinstance(payload, bytes) else str(payload)
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return f"⛔ {source.name} مش JSON سليم (سطر {exc.lineno}: {exc.msg}) — مفيش حاجة اتغيرت.", False
    except OSError as exc:
        return f"⛔ مش قادر أقرا {source.name} ({exc.strerror or exc}) — مفيش حاجة اتغيرت.", False
    if not isinstance(data, dict):
        return f"⛔ {source.name} لازم يكون JSON object — مفيش حاجة اتغيرت.", False

    if name == "roles":
        from .roles import parse_roles

        try:
            parse_roles(data)
        except ValueError as exc:
            return f"⛔ roles.json الجديد فيه غلط ({exc}) — مفيش حاجة اتغيرت.", False
    else:
        from .liveconfig import routing_problem

        problem = routing_problem(routing.RoutingMap(data, target))
        if problem:
            return f"⛔ routing.json الجديد فيه غلط ({problem}) — مفيش حاجة اتغيرت.", False

    backup = None
    if backup_dir is not None:
        backup = backup_to(target, backup_dir)
    write_json(target, data)
    tail = f"\nنسخة الملف القديم: {backup}" if backup else ""
    return f"تمام ✅ اتطبق {name}.json من الإنبوكس.{tail}", True
