"""الإعدادات: بتقرأ ملف .env اللي جنب المشروع.

المفاتيح بتقعد على جهازك بس، وعمرها ما بتتبعت لأي حد ولا بتتكتب في أي شات.
المزود والموديل: اللي بتختاره من /providers هو اللي بيمشي (بيتحفظ في
.nexora_state.json)، وبعده اللي في .env، وبعده أول مزود عنده مفتاح.
"""
import json
import os
from pathlib import Path

from . import profile, providers, speak

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
STATE_PATH = providers.STATE_PATH
# حالة التوجيه التلقائي (الوضع + المزودين اللي في فترة تبريد).
ROUTE_NAME = ".nexora_route.json"
# الصوت الإيطالي المختار + آخر جملة اتكلمت (5.2).
VOICE_NAME = speak.STATE_NAME

# المزود الافتراضي لما يكون فيه أكتر من مفتاح ومفيش اختيار محفوظ.
DEFAULT_PROVIDER = "gemini"

UPDATE_URL_OFF = {"off", "none", "0", "false", "لا", "مقفول", "مقفولة"}

# النسخة اليدوية: التنزيل البرمجي وإنبوكس الدرايف وصندوق الصادر مش موجودين
# خالص (مفيش مفتاح بيفتحهم). اللي ليه مفتاح هو تنبيه المنبّه بس.
MANUAL = profile.is_manual()
TIMER_ALERTS_ENV = "NEXORA_TIMER_ALERTS"


def load_env(path=ENV_PATH):
    """قراءة ملف .env بسيط KEY=VALUE من غير أي مكتبات زيادة."""
    data = {}
    path = Path(path)
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            data[key.strip()] = value.strip().strip('"').strip("'")
    return data


class Config:
    def __init__(self, env_path=ENV_PATH, state_path=STATE_PATH, route_path=None):
        self.env = load_env(env_path)
        self.state_path = state_path
        self.state = providers.load_state(state_path)
        self.route_path = Path(route_path) if route_path else Path(state_path).with_name(ROUTE_NAME)
        route = providers.load_state(self.route_path)

        # "auto" = التوجيه التلقائي حسب نوع المهمة (الافتراضي من 5.1)،
        # "manual" = المستخدم اختار مزود/موديل بنفسه، واختياره بيكسب.
        self.mode = "manual" if str(route.get("mode") or "").lower() == "manual" else "auto"
        # المزودين اللي قالوا «حد الاستخدام خلص»: بنبعد عنهم شوية.
        self.cooling = {
            str(name): until
            for name, until in (route.get("cooling") or {}).items()
            if isinstance(until, (int, float))
        }
        self.cool_minutes = 20

        self.provider = self._pick_provider()
        self.model = self._pick_model()
        self.fallbacks = self._pick_fallbacks()

        # التحكم من الموبايل عن طريق بوت تليجرام. توكن فاضي = وضع الموبايل مقفول.
        self.telegram_token = self.get_env("NEXORA_TELEGRAM_TOKEN")
        self.telegram_user_id = self.get_env("NEXORA_TELEGRAM_USER_ID")
        # رسالة الصبح: المدينة والوقت.
        self.city = self.get_env("NEXORA_CITY", "Cairo")
        self.morning_time = self.get_env("NEXORA_MORNING_TIME", "07:30")

        # الصوت الإيطالي: بنت (الافتراضي) أو راجل. الترتيب: اللي اختاره من
        # الشات (بيتحفظ) ← NEXORA_IT_VOICE في .env ← بنت.
        self.voice_path = Path(state_path).with_name(VOICE_NAME)
        self.voice_state = speak.load_state(self.voice_path)
        self.it_voice = self._pick_it_voice()
        # مصدر التحديث الثابت (5.7): «حدّث» لوحده بينزّل من اللينك ده.
        self.update_url = self._pick_update_url()

    # ---------- قراءة القيم ----------
    def get_env(self, key, default=""):
        return self.env.get(key) or os.environ.get(key) or default

    def _pick_update_url(self):
        """مصدر التحديث الثابت. في البناء ده مقفول، ومفيش لينك مبني جوه الكود."""
        if not self.installs_enabled():
            return ""
        raw = str(self.get_env("NEXORA_UPDATE_URL", "") or "").strip()
        if not raw or raw.lower() in UPDATE_URL_OFF:
            return ""
        return raw

    # ---------- مفاتيح النسخة اليدوية ----------
    def _flag(self, key):
        return profile.flag(self.get_env(key, ""))

    def installs_enabled(self):
        """تنزيل/تطبيق نسخة برمجيًا: موجود من 5.10، والتطبيق مربوط بالبايتات."""
        return profile.installs_allowed()

    def outbox_enabled(self):
        """صندوق الصادر. مش موجود في البناء ده."""
        return not profile.is_manual()

    def timer_alerts_enabled(self):
        """صوت المنبّه على النت ورسالة تليجرام: مقفولين افتراضيًا."""
        return self._flag(TIMER_ALERTS_ENV) or not MANUAL

    @property
    def api_key(self):
        """مفتاح المزود الحالي (زي النسخة القديمة بالظبط)."""
        return providers.api_key(self.provider, self)

    @property
    def base_url(self):
        try:
            return providers.base_url(self.provider, self)
        except providers.ProviderConfigError:
            return ""

    # ---------- اختيار المزود والموديل ----------
    def _pick_provider(self):
        saved = str(self.state.get("provider") or "").strip()
        if saved and (saved in providers.PROVIDERS or saved == "custom"):
            return saved
        wanted = self.get_env("NEXORA_PROVIDER").strip()
        if wanted and (wanted in providers.PROVIDERS or wanted == "custom"):
            return wanted
        legacy = providers.legacy_provider(self)
        if legacy:
            return legacy
        ready = providers.available(self)
        if ready:
            if DEFAULT_PROVIDER in ready:
                return DEFAULT_PROVIDER
            return ready[0]
        return DEFAULT_PROVIDER

    def _pick_model(self):
        saved = str(self.state.get("model") or "").strip()
        if saved and str(self.state.get("provider") or "") == self.provider:
            return saved
        wanted = self.get_env("NEXORA_MODEL").strip()
        if wanted:
            env_provider = self.get_env("NEXORA_PROVIDER").strip() or providers.legacy_provider(self)
            if not env_provider or env_provider == self.provider:
                return wanted
        try:
            return providers.default_model(self.provider, self)
        except Exception:
            return ""

    def _pick_fallbacks(self):
        raw = self.get_env("NEXORA_FALLBACKS").strip()
        if raw:
            names = [part.strip() for part in raw.replace(";", ",").split(",") if part.strip()]
            return [n for n in names if n in providers.PROVIDERS or n == "custom"]
        return list(providers.DEFAULT_FALLBACK_ORDER)

    # ---------- تغيير المزود وقت التشغيل ----------
    def use(self, provider_name, model=None):
        """يغيّر المزود/الموديل ويحفظ الاختيار (وضع يدوي: اختياره بيكسب)."""
        if provider_name not in providers.PROVIDERS and provider_name != "custom":
            raise ValueError(f"مزود مش معروف: {provider_name}")
        self.provider = provider_name
        if model is None:
            try:
                model = providers.default_model(provider_name, self)
            except Exception:
                model = ""
        self.model = model or ""
        self.mode = "manual"
        providers.save_state(self.provider, self.model, self.state_path)
        self.save_route()
        return self.provider, self.model

    def use_auto(self):
        """يرجّع التوجيه التلقائي حسب نوع المهمة (اختيار المستخدم بيتلغى)."""
        self.mode = "auto"
        self.save_route()
        return self.mode

    # ---------- الصوت الإيطالي ----------
    def _pick_it_voice(self):
        """الصوت المختار: مفتاح (female/male) أو معرّف صوت edge كامل (5.7)."""
        for value in (self.voice_state.get("voice"), self.get_env("NEXORA_IT_VOICE")):
            text = str(value or "").strip()
            if not text:
                continue
            found = speak.voice_id(text)
            if found:
                return found
        return speak.DEFAULT_VOICE_ID

    def set_it_voice(self, value):
        """يغيّر صوت الإيطالي ويحفظه (بيفضل بعد ما يقفل ويفتح)."""
        key = speak.voice_id(value)
        if not key:
            raise ValueError(
                "الصوت لازم يكون «بنت» أو «راجل»، أو اسم صوت من «الأصوات» "
                "(Giuseppe / Isabella / Diego / Elsa)."
            )
        self.it_voice = key
        self.voice_state = speak.save_state(
            self.voice_path, {"voice": key, "last_text": self.last_spoken()}
        )
        return key

    def remember_spoken(self, text):
        """يحفظ آخر جملة اتكلمت عشان «كرر اللي قلته» تشتغل بعد إعادة التشغيل."""
        body = str(text or "").strip()[: speak.MAX_CHARS]
        if not body:
            return ""
        self.voice_state = speak.save_state(
            self.voice_path, {"voice": self.it_voice, "last_text": body}
        )
        return body

    def last_spoken(self):
        return str(self.voice_state.get("last_text") or "")

    def save_route(self):
        """يحفظ الوضع وفترات التبريد في ملف التوجيه."""
        data = {"mode": self.mode, "cooling": dict(self.cooling or {})}
        try:
            self.route_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception:
            pass
        return data
