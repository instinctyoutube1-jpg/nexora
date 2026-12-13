"""المزودين (Providers): كل مكان بيجيب منه نيكسورا الموديل، ومفاتيحه، وموديلاته.

- كل مفتاح بيتقرأ من ملف .env اللي جنب المشروع. المفتاح عمره ما بيتكتب في الكود
  ولا بيتبعت لأي حد.
- المزود اللي انت مختاره هو اللي بيشتغل. لو وقع (مفتاح غلط، حد الاستخدام خلص،
  الشبكة قطعت) نيكسورا بيجرب المزودين التانيين اللي عندك مفاتيحهم، ولو كلهم
  وقعوا بيقولك السبب بالعربي بدل ما يقفل.
- اختيارك (المزود + الموديل) بيتحفظ في .nexora_state.json.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import tls

BASE_DIR = Path(__file__).resolve().parent.parent
STATE_PATH = BASE_DIR / ".nexora_state.json"


class ProviderConfigError(RuntimeError):
    """إعداد ناقص عند المستخدم (مفتاح أو Account ID)."""


class ProviderError(RuntimeError):
    """كل المزودين فشلوا. الرسالة جاهزة تتعرض للمستخدم."""


@dataclass(frozen=True)
class Provider:
    name: str
    label: str
    env_keys: tuple
    base_url: str
    models: tuple
    signup_url: str
    free_tier: str
    key_steps: str
    needs_account_id: bool = False


PROVIDERS = {
    "gemini": Provider(
        name="gemini",
        label="Gemini (Google AI Studio)",
        env_keys=("GEMINI_API_KEY", "GOOGLE_API_KEY", "NEXORA_API_KEY"),
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        models=(
            "gemini-3.8-flash",
            "gemini-3.6-flash",
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
        ),
        signup_url="https://aistudio.google.com/apikey",
        free_tier="الخطة المجانية: التوكنز مجانية لموديلات Flash وFlash-Lite (Gemini 3.8 Flash مجاني)، "
        "والحدود (RPM/RPD) بتظهر في صفحة Rate limits في AI Studio.",
        key_steps="افتح aistudio.google.com/apikey واعمل Create API key وانسخه.",
    ),
    "openrouter": Provider(
        name="openrouter",
        label="OpenRouter (موديلات :free)",
        env_keys=("OPENROUTER_API_KEY",),
        base_url="https://openrouter.ai/api/v1",
        models=(),
        signup_url="https://openrouter.ai/settings/keys",
        free_tier="موديلات :free: 20 طلب/دقيقة و50 طلب/يوم. لو شحنت 10 كريدت مرة واحدة "
        "الحد اليومي بيبقى 1000 طلب.",
        key_steps="افتح openrouter.ai/settings/keys واعمل Create Key وانسخه.",
    ),
    "cloudflare": Provider(
        name="cloudflare",
        label="Cloudflare Workers AI",
        env_keys=("CLOUDFLARE_API_TOKEN", "CF_API_TOKEN"),
        base_url="https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1",
        models=(
            "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
            "@cf/meta/llama-3.1-8b-instruct",
            "@cf/openai/gpt-oss-120b",
        ),
        signup_url="https://dash.cloudflare.com/?to=/:account/ai/workers-ai",
        free_tier="10,000 Neuron كل يوم مجانًا. بعد كده لازم خطة Workers Paid.",
        key_steps="من داشبورد Cloudflare افتح Workers AI > Use REST API > Create a Workers AI API Token، "
        "وخد الـ Account ID من نفس الصفحة.",
        needs_account_id=True,
    ),
    "cohere": Provider(
        name="cohere",
        label="Cohere (trial key)",
        env_keys=("COHERE_API_KEY", "CO_API_KEY"),
        base_url="https://api.cohere.ai/compatibility/v1",
        models=("command-a-plus-05-2026", "command-a-03-2025", "command-r7b-12-2024"),
        signup_url="https://dashboard.cohere.com/api-keys",
        free_tier="مفتاح Trial مجاني: 20 طلب/دقيقة و1000 طلب/شهر.",
        key_steps="سجّل في dashboard.cohere.com وانسخ الـ Trial key من صفحة API keys.",
    ),
    "zai": Provider(
        name="zai",
        label="Z.ai (GLM)",
        env_keys=("ZAI_API_KEY", "ZHIPU_API_KEY", "GLM_API_KEY"),
        base_url="https://api.z.ai/api/paas/v4/",
        models=("glm-4.5-flash", "glm-4.7-flash"),
        signup_url="https://z.ai/manage-apikey/apikey-list",
        free_tier="موديلات Flash (GLM-4.5-Flash وGLM-4.7-Flash) مجانية بالكامل.",
        key_steps="سجّل في z.ai واعمل Standard API Key من صفحة API Keys.",
    ),
}

# ترتيب المحاولة الافتراضي لو المزود الأساسي وقع.
DEFAULT_FALLBACK_ORDER = ("gemini", "openrouter", "cloudflare", "cohere", "zai")

# رسالة الدورة اللي فيها محتوى ملفات: مفيش إرسال صامت لمزود تاني.
PINNED_ERROR_INTRO = (
    "المزود اللي انت اختاره ({label}) مش راضي يرد، والطلب ده فيه محتوى ملفات من "
    "جهازك — فمش هبعته لمزود تاني من غير موافقتك."
)

# نفس الحكاية بس على مستوى الجلسة: الموظف ده شاف ملفات، فمحادثته كلها مقفولة
# على المزود اللي هو اختاره.
SESSION_PINNED_ERROR_INTRO = (
    "المزود اللي انت اختاره ({label}) مش راضي يرد. الموظف ده اشتغل على ملفات من "
    "جهازك في الجلسة دي، فمش هبعت محادثته لمزود تاني من غير موافقتك."
)

# علامة على الرسالة اللي فيها محتوى ملفات المستخدم. أي محادثة فيها العلامة دي
# عمرها ما بتتبعت لمزود تاني لو المزود اللي اختاره وقع.
SENSITIVE_MARK = "[[nexora:file-content]]"


def carries_file_content(messages) -> bool:
    """هل في الرسايل دي محتوى ملفات متعلّم إنه ممنوع يخرج لمزود تاني؟"""
    for message in messages or []:
        try:
            if SENSITIVE_MARK in str((message or {}).get("content") or ""):
                return True
        except Exception:
            continue
    return False


LEGACY_BASE_URLS = {
    "https://generativelanguage.googleapis.com/v1beta/openai": "gemini",
    "https://openrouter.ai/api/v1": "openrouter",
    "https://api.cohere.ai/compatibility/v1": "cohere",
    "https://api.z.ai/api/paas/v4": "zai",
}


def spec(name):
    return PROVIDERS.get(name)


def label(name):
    s = spec(name)
    return s.label if s else name


def env_value(config, key, default=""):
    getter = getattr(config, "get_env", None)
    if getter is not None:
        return getter(key, default)
    env = getattr(config, "env", {}) or {}
    return env.get(key) or os.environ.get(key) or default


def account_id(config):
    return env_value(config, "CLOUDFLARE_ACCOUNT_ID").strip()


def api_key(name, config):
    """مفتاح المزود من .env. فاضي = المزود مش متظبط."""
    s = spec(name)
    if s is None:  # مزود مخصص (NEXORA_BASE_URL القديم)
        return env_value(config, "NEXORA_API_KEY").strip()
    for key in s.env_keys:
        value = env_value(config, key).strip()
        if value:
            return value
    return ""


def is_ready(name, config):
    """المزود عنده كل اللي محتاجه عشان يشتغل."""
    if not api_key(name, config):
        return False
    s = spec(name)
    if s is not None and s.needs_account_id and not account_id(config):
        return False
    return True


def available(config):
    """أسماء المزودين اللي عندهم مفاتيح، بترتيب القائمة."""
    names = [name for name in PROVIDERS if is_ready(name, config)]
    if env_value(config, "NEXORA_BASE_URL").strip() and env_value(config, "NEXORA_API_KEY").strip():
        names.append("custom")
    return names


def legacy_provider(config):
    """لو .env القديم فيه NEXORA_BASE_URL، نعرف ده أي مزود."""
    base = env_value(config, "NEXORA_BASE_URL").strip().rstrip("/")
    if not base:
        return ""
    for url, name in LEGACY_BASE_URLS.items():
        if base == url.rstrip("/"):
            return name
    return "custom"


def base_url(name, config):
    if name == "custom":
        url = env_value(config, "NEXORA_BASE_URL").strip()
        if not url:
            raise ProviderConfigError("محتاج NEXORA_BASE_URL في .env للمزود المخصص")
        return url
    s = spec(name)
    if s is None:
        raise ProviderConfigError(f"مزود مش معروف: {name}")
    if s.needs_account_id:
        acct = account_id(config)
        if not acct:
            raise ProviderConfigError(
                "محتاج CLOUDFLARE_ACCOUNT_ID في .env (بتجيبه من صفحة Workers AI في داشبورد Cloudflare)"
            )
        return s.base_url.format(account_id=acct)
    return s.base_url


def models(name, config=None):
    """موديلات المزود المعروفة. OpenRouter بتتجاب لايف."""
    if name == "openrouter":
        try:
            return openrouter_free_models()
        except Exception:
            return []
    s = spec(name)
    return list(s.models) if s else []


def default_model(name, config):
    """الموديل الافتراضي لو المستخدم ماختارش."""
    if name == "custom":
        return env_value(config, "NEXORA_MODEL").strip()
    found = models(name, config)
    return found[0] if found else ""


_FREE_CACHE = {"data": None}


def openrouter_free_models(timeout=15, use_cache=True):
    """موديلات OpenRouter المجانية دلوقتي (اللي اسمها بينتهي بـ :free)."""
    if use_cache and _FREE_CACHE["data"] is not None:
        return list(_FREE_CACHE["data"])
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/models",
        headers={"User-Agent": "nexora"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    out = []
    for item in payload.get("data", []):
        model_id = str(item.get("id", ""))
        pricing = item.get("pricing") or {}
        free = model_id.endswith(":free") or (
            str(pricing.get("prompt")) in {"0", "0.0"} and str(pricing.get("completion")) in {"0", "0.0"}
        )
        if free and model_id:
            out.append(model_id)
    result = sorted(set(out))
    _FREE_CACHE["data"] = result
    return list(result)


def load_state(path=None):
    path = Path(path or STATE_PATH)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(provider_name, model, path=None, extra=None):
    """يحفظ المزود والموديل من غير ما يمسح أي حاجة تانية في الملف."""
    path = Path(path or STATE_PATH)
    data = load_state(path)
    data.update({"provider": provider_name, "model": model or ""})
    if extra:
        data.update(extra)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


# ---------------------------------------------------------------- التبريد
#
# لما مزود يقول «حد الاستخدام خلص» (429 / quota / daily limit) بنحطه في فترة
# تبريد: التوجيه بيدور عليه بدل ما يخبط فيه مع كل رسالة، فالفري تير بتاعه
# بيعيش أطول. التبريد بيتحفظ في ملف الحالة، فبيفضل بعد ما تقفل وتفتح.

def _cooling(config):
    store = getattr(config, "cooling", None)
    if store is None:
        store = {}
        try:
            config.cooling = store
        except Exception:
            pass
    return store


def cooling_until(config, name):
    """آخر لحظة تبريد للمزود ده (0 = مش في تبريد)."""
    try:
        return float(_cooling(config).get(name) or 0)
    except (TypeError, ValueError):
        return 0.0


def is_cooling(config, name, now=None):
    until = cooling_until(config, name)
    return until > (time.time() if now is None else now)


def mark_cooling(config, name, minutes=None):
    """يحط المزود في تبريد ويحفظ الحالة. بيرجع آخر لحظة التبريد."""
    if minutes is None:
        minutes = int(getattr(config, "cool_minutes", 20) or 20)
    until = time.time() + max(1, int(minutes)) * 60
    _cooling(config)[name] = until
    persist(config)
    return until


def clear_cooling(config, name=None):
    store = _cooling(config)
    if name is None:
        store.clear()
    else:
        store.pop(name, None)
    persist(config)
    return store


def persist(config):
    """يحفظ فترات التبريد في ملف التوجيه (ونفس الحالة في ملف المزود كاحتياطي)."""
    save_route = getattr(config, "save_route", None)
    if callable(save_route):
        try:
            save_route()
            return _cooling(config)
        except Exception:
            pass
    path = getattr(config, "state_path", None) or STATE_PATH
    try:
        save_state(
            getattr(config, "provider", ""),
            getattr(config, "model", ""),
            path,
            extra={"cooling": _cooling(config)},
        )
    except Exception:
        pass
    return _cooling(config)


RATE_LIMIT_WORDS = (
    "rate limit",
    "rate_limit",
    "ratelimit",
    "too many requests",
    "quota",
    "daily limit",
    "limit exceeded",
    "resource_exhausted",
    "exceeded your current quota",
    "insufficient_quota",
)


def is_rate_limit(exc) -> bool:
    """هل الخطأ معناه «حد الاستخدام خلص»؟ (429 أو نص بيرجّعه المزود)."""
    code = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    if code == 429:
        return True
    text = _error_text(exc).lower()
    return any(word in text for word in RATE_LIMIT_WORDS)


def attempt_order(config, now=None, include_cooling=False):
    """المزود المختار الأول، وبعده البدائل اللي عندها مفاتيح.

    المزود اللي في فترة تبريد بيتأخر للآخر: بنستخدمه بس لو كل المزودين
    التانيين كمان في تبريد (أحسن من إن الواحد يقعد من غير رد خالص).
    """
    primary = getattr(config, "provider", "") or ""
    fallbacks = list(getattr(config, "fallbacks", []) or [])
    if not fallbacks:
        fallbacks = list(DEFAULT_FALLBACK_ORDER)
    order = []
    for name in [primary] + fallbacks:
        if not name or name in order:
            continue
        if is_ready(name, config):
            order.append(name)
    if include_cooling:
        return order
    warm = [name for name in order if not is_cooling(config, name, now)]
    return warm or order


def status_line(config):
    """سطر قصير يبين المزود والموديل الحاليين (أو التلقائي)."""
    name = getattr(config, "provider", "")
    model = getattr(config, "model", "")
    base = f"{label(name)} — {model or 'اختار موديل'}"
    if str(getattr(config, "mode", "manual")) == "auto":
        return base + " · تلقائي حسب المهمة"
    return base


def _error_text(exc):
    """نص الخطأ + تفاصيل الرد من المزود، عشان نعرف السبب الحقيقي."""
    parts = [str(exc)]
    body = getattr(exc, "body", None)
    if body:
        try:
            parts.append(json.dumps(body, ensure_ascii=False))
        except Exception:
            parts.append(str(body))
    return " ".join(part for part in parts if part)


def friendly_error(name, exc):
    """سبب مقروء بالعربي بدل نص الخطأ الطويل."""
    if tls.is_cert_error(exc):
        # شهادة مرفوضة: الحل مش في اسم الموديل ولا المفتاح، فبنقول السبب بصراحة.
        return tls.short_error(exc)
    text = _error_text(exc)
    low = text.lower()
    code = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    key_words = ("api key", "api_key", "apikey", "key not valid", "invalid key", "invalid_api_key")
    if code in (401, 403) or "unauthorized" in low or "authentication" in low:
        return "المفتاح مش مقبول (اتأكد إنه صح في .env)"
    if code == 400 and any(word in low for word in key_words):
        return "المفتاح غلط أو مش متفعّل عند المزود"
    if code == 429 or "rate limit" in low or "quota" in low or "too many requests" in low:
        return "حد الاستخدام خلص دلوقتي"
    if code == 404 or "model_not_found" in low or "not found" in low or "no such model" in low or "does not exist" in low:
        return "الموديل مش موجود عند المزود ده"
    if isinstance(exc, TimeoutError) or "timed out" in low or "timeout" in low:
        return "الموديل خد وقت طويل ومردش"
    if "connection" in low or "getaddrinfo" in low or "ssl" in low:
        return "مش قادر أوصل للمزود (اتأكد من النت)"
    if code == 402 or "insufficient" in low or "credit" in low:
        return "مفيش رصيد كفاية عند المزود"
    if code == 400:
        return "المزود رفض الطلب (غالبًا اسم الموديل أو المفتاح)"
    if len(text) > 140:
        text = text[:140] + "..."
    return text or "خطأ مش معروف"


# مهلة نداء الموديل بالثواني (5.7). ٩٠ ثانية كفاية لرد طويل، وأقل من إن
# المستخدم يفتكر إن البرنامج وقع.
MODEL_TIMEOUT = 90.0


def _openai_client(name, config, client_factory=None):
    if client_factory is not None:
        return client_factory(name, config)
    try:
        from openai import OpenAI  # بيتعمل import هنا عشان الاختبارات تشتغل من غيره
    except ImportError as exc:  # noqa: F841
        raise ProviderConfigError(
            "مكتبة openai مش متسطبة. نفّذ في الطرفية: pip install -r requirements.txt"
        )

    # 5.7: مهلة صريحة للموديل. من غيرها النداء ممكن يعلّق للأبد والشات يفضل
    # على «بيفكر…». المهلة بتخلي النداء يرجع بخطأ عربي بدل ما يستنى.
    kwargs = {
        "api_key": api_key(name, config),
        "base_url": base_url(name, config),
        "timeout": MODEL_TIMEOUT,
        "max_retries": 0,
    }
    if name == "openrouter":
        # اختياري: بيعرّف التطبيق عند OpenRouter (مش مفتاح ولا سر).
        kwargs["default_headers"] = {
            "HTTP-Referer": "https://github.com/nexora",
            "X-Title": "Nexora Assistant",
        }
    return OpenAI(**kwargs)


def _call(name, model, messages, config, json_mode, temperature, client_factory):
    client = _openai_client(name, config, client_factory)
    base = {"model": model, "messages": messages, "temperature": temperature}
    if json_mode:
        try:
            resp = client.chat.completions.create(
                response_format={"type": "json_object"}, **base
            )
            return resp.choices[0].message.content or ""
        except Exception as exc:
            low = str(exc).lower()
            unsupported = (
                getattr(exc, "status_code", None) == 400
                or "response_format" in low
                or "json" in low
                or "unsupported" in low
                or "unknown field" in low
            )
            if not unsupported:
                raise
    resp = client.chat.completions.create(**base)
    return resp.choices[0].message.content or ""


def complete(
    messages,
    config,
    json_mode=False,
    temperature=0.3,
    client_factory=None,
    pin_provider=False,
    pin_reason="",
    info=None,
):
    """يرد من المزود المختار، ولو وقع بيجرب البدائل.

    بيرجع (النص, اسم المزود اللي رد, الموديل).
    لو كلهم وقعوا بيرفع ProviderError برسالة عربية فيها سبب كل واحد.

    pin_provider=True (الدورات اللي فيها محتوى ملفات المستخدم): بنبعت للمزود
    اللي هو اختاره بس. لو وقع بنقول له ونخليه هو اللي يختار، مش بنبعت ملفاته
    لمزود تاني من وراه.

    info: dict اختياري بيتعلّى فيه مين رد فعلاً وهل كان بديل، عشان الهيدر
    يقول للمستخدم مين جاوب وليه.
    """
    order = attempt_order(config)
    primary = getattr(config, "provider", "") or ""
    planned = str((info or {}).get("provider") or primary)
    # التثبيت مش بس بطلب من اللي بينادي: أي رسالة فيها محتوى ملفات متعلّم
    # بتتثبت لوحدها، حتى لو حد نسي يمرر pin_provider.
    pin_provider = bool(pin_provider) or carries_file_content(messages)
    # الكلام بيتغير حسب سبب التثبيت: الطلب ده فيه ملفات، ولا الجلسة كلها.
    intro = SESSION_PINNED_ERROR_INTRO if pin_reason == "session" else PINNED_ERROR_INTRO
    if pin_provider:
        # المزود المثبّت بيتسأل حتى لو في فترة تبريد: المحادثة مش هتخرج عنه.
        order = [primary] if is_ready(primary, config) else []
    if not order:
        if pin_provider:
            raise ProviderError(
                intro.format(label=label(primary))
                + "\n- مفيش مفتاح متظبط للمزود ده في .env.\n"
                + "ظبط المفتاح أو اختار مزود تاني من /providers."
            )
        raise ProviderError(
            "مفيش أي مفتاح API متظبط. حط مفتاحك في .env "
            "(شوف README_AR.md) أو اختار مزود من /providers."
        )

    problems = []
    for name in order:
        model = getattr(config, "model", "") if name == primary else ""
        if not model:
            try:
                model = default_model(name, config)
            except ProviderConfigError as exc:
                problems.append((name, str(exc)))
                continue
        if not model:
            problems.append((name, "مفيش موديل متحدد — اختار موديل من /providers"))
            continue
        try:
            text = _call(name, model, messages, config, json_mode, temperature, client_factory)
        except ProviderConfigError as exc:
            problems.append((name, str(exc)))
            continue
        except Exception as exc:
            problems.append((name, friendly_error(name, exc)))
            if is_rate_limit(exc):
                # الحد خلص: فترة تبريد، والتوجيه هيدور حواليه بعد كده.
                mark_cooling(config, name)
            continue
        if not text.strip():
            problems.append((name, "رد فاضي من الموديل"))
            continue
        if info is not None:
            info.update(
                {
                    "answered_provider": name,
                    "answered_model": model,
                    "fell_back": bool(problems) or bool(planned and name != planned),
                    "tried": [tried for tried, _reason in problems],
                }
            )
        return text, name, model

    lines = []
    if pin_provider:
        lines.append(intro.format(label=label(primary)))
    else:
        lines.append("معرفتش أرد من أي مزود:")
    for name, reason in problems:
        lines.append(f"- {label(name)}: {reason}")
    if pin_provider:
        lines.append("اختار مزود تاني من /providers أو جرّب تاني بعد شوية. مفيش حاجة اتبعتت لمزود تالت.")
    else:
        lines.append("تقدر تختار مزود تاني من /providers أو تظبط المفاتيح في .env.")
    raise ProviderError("\n".join(lines))


def describe(config):
    """قائمة المزودين مع حالة كل واحد، للعرض في الشات أو التليجرام."""
    lines = []
    active = getattr(config, "provider", "")
    for name, s in PROVIDERS.items():
        if is_ready(name, config):
            mark = "✅" if name == active else "•"
            extra = ""
            if name == active and getattr(config, "model", ""):
                extra = f" (الموديل: {config.model})"
            lines.append(f"{mark} {s.label}{extra}")
        else:
            need = "المفتاح" if not api_key(name, config) else "Account ID"
            lines.append(f"⚪ {s.label} — ناقص {need}")
    return "\n".join(lines)
