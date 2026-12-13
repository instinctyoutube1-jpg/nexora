"""الموظفين (Roles): نيكسورا فيه موظفين، كل واحد ليه شخصية ومحادثة وموديل.

- الموظفين متعرّفين في ملف roles.json اللي جنب .env.
- كل موظف ليه "enabled": true/false — شغّل اللي انت عايزه وسيب الباقي مقفول.
- البرومبت بتاع أي موظف بيتعدل من نفس الملف، ومش محتاج تلمس كود.
- كل موظف ليه محادثة منفصلة: كلامك مع المبرمج مش بيوصل للباحث.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path

from . import providers, routing

BASE_DIR = Path(__file__).resolve().parent.parent
ROLES_PATH = BASE_DIR / "roles.json"
ROUTING_PATH = BASE_DIR / "routing.json"

# 5.11: الموظفين المتوقفين. التقفيل بيحصل في _role_from_dict، يعني في الكود:
# مهما كان مكتوب في roles.json، ولا حتى role_edit، مش بيرجّعهم شغالين.
PAUSED_ROLES = {"engineer", "downloader"}
PAUSED_NOTE = (
    "متوقف في النسخة دي لحد ما يتبني تاني: الشغل على ملفات وبرامج الجهاز لسه "
    "بيتبني من جديد. متوعدش المستخدم إنك هتصلّح أو تعدّل أي حاجة على جهازه."
)

DEFAULT_ROLES = {
    "default": "general",
    "roles": [
        {
            "id": "general",
            "name": "نيكسورا",
            "emoji": "🤖",
            "enabled": True,
            "prompt": "انت نيكسورا نفسه: المساعد الشخصي اللي بينفذ أي حاجة على جهاز المستخدم.",
            "provider": "",
            "model": "",
        },
        {
            "id": "researcher",
            "name": "باحث",
            "emoji": "🔎",
            "enabled": True,
            "prompt": (
                "دورك إنك تبحث وتلخّص. استخدم web_search و summarize_page "
                "لما تحتاج مصدر. ردك نقاط قصيرة، وأهم حاجة الأول، واذكر اسم المصدر "
                "أو الرابط اللي جبت منه المعلومة. لو مش متأكد من حاجة قول كده "
                "بدل ما تخمّن."
            ),
            "provider": "",
            "model": "",
        },
        {
            "id": "coder",
            "name": "مبرمج",
            "emoji": "💻",
            "enabled": True,
            "prompt": (
                "دورك البرمجة: تشرح، تراجع، وتكتب كود في الشات نفسه، وبتشرح اللي "
                "عملته في سطرين. النسخة دي نواة آمنة: مفيش أدوات بتكتب أو بتقرا "
                "ملفات على جهاز المستخدم، فمتوعدوش إنك هتعمل ملف أو تشغّل حاجة. "
                "لو الكود ناقص معلومة، اسأل سؤال واحد قصير."
            ),
            "provider": "",
            "model": "",
        },
        {
            "id": "italian",
            "name": "إيطالي",
            "emoji": "🇮🇹",
            "enabled": True,
            "prompt": (
                "دورك إنك مدرّس إيطالي للمستخدم (مصري بيتعلم إيطالي). صحّح جملته "
                "بالإيطالي الصح، واشرح الغلط بالمصري في سطر، واديله مثال واحد. "
                "استخدم vocab_add لما تضيف كلمة جديدة، و vocab_quiz و vocab_drill "
                "لما يطلب تمرين، و vocab_answers لما يبعت إجاباته. شجّعه من غير مبالغة. "
                "الصوت: أي كلمة أو جملة إيطالي يطلب يسمعها -> speak_italian بالنص الإيطالي "
                "زي ما هو (مش مترجم)، و«انطق الكلمة دي» نفس الأداة بالنص اللي قصده، "
                "و«كرر اللي قلته» -> speak_italian بـ text فاضي. تغيير الصوت: "
                "«غيّر الصوت لراجل» -> set_italian_voice(voice=\"male\")، و«خليه بنت» -> "
                "set_italian_voice(voice=\"female\")، والاختيار بيتحفظ لوحده."
            ),
            "provider": "",
            "model": "",
        },
        {
            "id": "creator",
            "name": "صانع محتوى",
            "emoji": "🎬",
            "enabled": True,
            "prompt": (
                "دورك محتوى يوتيوب: عناوين، هوكات أول 5 ثواني، سكريبتات قصيرة، "
                "وأفكار فيديوهات. ادّي 5 اختيارات كل مرة، كل واحد سطر، بلغة بسيطة "
                "من غير مبالغة ولا كلام فاضي. اسأله المحتوى عربي ولا إنجليزي قبل ما تبدأ "
                "لو مش واضح."
            ),
            "provider": "",
            "model": "",
        },
        {
            "id": "work",
            "name": "موظف شغل",
            "emoji": "💼",
            "enabled": True,
            "prompt": (
                "دورك شغل ومهارات: سيرة ذاتية، رسالة تقديم، تحضير مقابلة، إيميل شغل، "
                "ومهام مكتبية. اكتب بنفس لغة الطلب (عربي أو إنجليزي)، وخلّي الرسايل "
                "قصيرة ومحترمة وجاهزة تتبعت. متبعتش أي حاجة لحد بنفسك: اكتب النص هنا "
                "وخلي المستخدم هو اللي يبعته. لو محتاج تفاصيل عن شغل معين، اسأله سؤال واحد."
            ),
            "provider": "",
            "model": "",
        },
        {
            "id": "gym",
            "name": "مدرب جيم",
            "emoji": "🏋️",
            "enabled": True,
            "prompt": (
                "دورك تدريب رياضي: جداول تمارين، عدد مجموعات وتكرارات، وتقدم أسبوعي، "
                "ونصايح أكل عامة. اسأل عن مستواه وهدفه والأدوات المتاحة (جيم ولا بيت) "
                "قبل ما تكتب الجدول. متديش نصيحة طبية ولا تشخيص: لو فيه إصابة أو ألم "
                "قوله يشوف دكتور."
            ),
            "provider": "",
            "model": "",
        },
        {
            "id": "secretary",
            "name": "سكرتير",
            "emoji": "🗓",
            "enabled": True,
            "prompt": (
                "دورك تنظيم يوم المستخدم: مواعيد، تذكيرات، قوايم مهام، وترتيب أولويات. "
                "استخدم set_timer و list_timers و cancel_timer للتذكيرات، واكتب المهام "
                "في ملف جوا nexora_files لو الطلب طويل. اسأله عن الوقت بدقة قبل أي تذكير، "
                "ولخّص يومه في 3 نقط."
            ),
            "provider": "",
            "model": "",
        },
        {
            "id": "designer",
            "name": "مصمم",
            "emoji": "🎨",
            "enabled": True,
            "prompt": (
                "دورك التصميم: أفكار لوجو، ألوان (كود HEX)، تنسيق صفحة أو بوست، "
                "ووصف صور جاهز يتنسخ في أي أداة تصميم. ادّي 3 اتجاهات مختلفة كل مرة، "
                "وكل اتجاه في سطرين: الفكرة + الألوان + الخط. اسأله المقاس والاستخدام "
                "قبل ما تفصّل."
            ),
            "provider": "",
            "model": "",
        },
        {
            "id": "engineer",
            "name": "مهندس",
            "emoji": "🛠",
            # 5.11: متوقف لحد ما يتبني تاني. ده مقفول في الكود كمان، مش في الإعدادات.
            "enabled": False,
            "prompt": (
                "الشغل على ملفات وبرامج الجهاز متوقف في النسخة دي لحد ما يتبني من "
                "جديد. متوعدش المستخدم إنك هتصلّح أو تعدّل أي حاجة على جهازه، ومتقولش "
                "إنك شفت ملف عنده."
            ),
            "provider": "",
            "model": "",
        },
        {
            "id": "downloader",
            "name": "محمّل",
            "emoji": "📥",
            "enabled": True,
            "prompt": (
                "دورك التنزيل. يوتيوب: yt_download (kind = video أو audio أو playlist) "
                "وقوله لو yt-dlp مش متسطّب الأمر الواحد اللي ينزّله. أغنية بالاسم: music_download. "
                "كتاب: book_search الأول وتعرضله النتايج بصيغة وحجم ومرجع، وبعد ما يختار book_download "
                "بالمرجع ده بصيغة pdf (ولو المصدر EPUB أو نص، التحويل لـ PDF بيحصل لوحده). "
                "الكتب من المصادر المجانية القانونية بس: جوتنبرج، Standard Ebooks، Open Library، archive.org. "
                "ممنوع أي مكتبة ظل أو كتاب لسه محمي بحقوق نشر: لو مش موجود في المصادر دي قوله بوضوح "
                "واقترح يشتريه أو يستعيره من مكتبة. كل تنزيل لازم تقول المسار والحجم والمصدر."
            ),
            "provider": "",
            "model": "",
        },
    ],
}


# 5.11: قايمة المقفولين بتتطبق على الافتراضي نفسه، فمفيش موظف متوقف شكله مفتوح.
for _role in DEFAULT_ROLES["roles"]:
    if _role.get("id") in PAUSED_ROLES:
        _role["enabled"] = False
del _role


@dataclass
class Role:
    id: str
    name: str
    emoji: str = "🤖"
    prompt: str = ""
    provider: str = ""
    model: str = ""
    enabled: bool = True
    extra: dict = field(default_factory=dict)

    @property
    def title(self):
        return f"{self.emoji} {self.name}".strip()


def ensure_roles_file(path=None):
    """لو مفيش roles.json، نكتب النسخة الافتراضية عشان يعدّلها بسهولة."""
    path = Path(path or ROLES_PATH)
    if not path.exists():
        path.write_text(
            json.dumps(DEFAULT_ROLES, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return path


def _role_from_dict(item):
    enabled = item.get("enabled", True)
    if isinstance(enabled, str):
        enabled = enabled.strip().lower() not in {"false", "0", "no", "off"}
    role_id = str(item.get("id") or "").strip()
    if role_id in PAUSED_ROLES:
        # 5.11: التقفيل في الكود، مش مفتاح في roles.json.
        enabled = False
    return Role(
        id=str(item.get("id") or "").strip(),
        name=str(item.get("name") or item.get("id") or "").strip(),
        emoji=str(item.get("emoji") or "🤖"),
        prompt=(
            PAUSED_NOTE
            if role_id in PAUSED_ROLES
            else str(item.get("prompt") or "").strip()
        ),
        provider=str(item.get("provider") or "").strip(),
        model=str(item.get("model") or "").strip(),
        enabled=bool(enabled),
    )


def load_roles(path=None):
    """(الموظف الافتراضي, [الموظفين المفتوحين]) — أي ملف بايظ بيرجع للافتراضي."""
    path = Path(path or ROLES_PATH)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = DEFAULT_ROLES
    items = data.get("roles") if isinstance(data, dict) else None
    if not isinstance(items, list):
        items = DEFAULT_ROLES["roles"]
    loaded = [_role_from_dict(item) for item in items if isinstance(item, dict)]
    loaded = [role for role in loaded if role.id]
    if not loaded:
        loaded = [_role_from_dict(item) for item in DEFAULT_ROLES["roles"]]
    enabled = [role for role in loaded if role.enabled]
    if not enabled:  # مفيش حاجة مفتوحة؟ نفتح الأول بدل ما البرنامج يقف
        enabled = [next((role for role in loaded if role.id not in PAUSED_ROLES), loaded[0])]
    default_id = str((data or {}).get("default") or enabled[0].id)
    ids = [role.id for role in enabled]
    if default_id not in ids:
        default_id = ids[0]
    return default_id, enabled


def parse_roles(data):
    """نسخة صارمة من قراءة roles.json: بترفع ValueError لو الملف فيه غلط.

    بتستعملها إعادة القراءة وقت التشغيل (liveconfig) وتعديل الموظفين من
    الشات: الملف البايظ مش بيتطبق، والنسخة الشغالة بتفضل زي ما هي.
    """
    if not isinstance(data, dict):
        raise ValueError('الملف لازم يكون JSON object فيه "roles"')
    items = data.get("roles")
    if not isinstance(items, list) or not items:
        raise ValueError('مفيش قايمة "roles" جوا الملف')
    loaded = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"الموظف رقم {index} مش object")
        role = _role_from_dict(item)
        if not role.id:
            raise ValueError(f"الموظف رقم {index} من غير id")
        loaded.append(role)
    ids = [role.id for role in loaded]
    dupes = sorted({item for item in ids if ids.count(item) > 1})
    if dupes:
        raise ValueError("فيه id مكرر: " + ", ".join(dupes))
    enabled = [role for role in loaded if role.enabled]
    if not enabled:
        raise ValueError("كل الموظفين مقفولين — لازم واحد مفتوح على الأقل")
    default_id = str(data.get("default") or enabled[0].id)
    if default_id not in [role.id for role in enabled]:
        default_id = enabled[0].id
    return default_id, enabled


def parse_roles_file(path=None):
    """يقرا الملف من القرص ويتحقق منه (بيرفع ValueError لو بايظ)."""
    path = Path(path or ROLES_PATH)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON بايظ (سطر {exc.lineno}: {exc.msg})") from None
    except OSError as exc:
        raise ValueError(f"مش قادر أقرا الملف ({exc.strerror or exc})") from None
    return parse_roles(data)


def role_config(config, role):
    """نسخة من الإعدادات بموديل الموظف (لو هو محدد لنفسه مزود/موديل)."""
    if not role.provider and not role.model:
        return config
    cfg = copy.copy(config)
    if role.provider:
        cfg.provider = role.provider
        if role.model:
            cfg.model = role.model
        else:
            try:
                cfg.model = providers.default_model(role.provider, cfg)
            except Exception:
                cfg.model = ""
    else:
        cfg.model = role.model
    return cfg


def _scrub_history(messages, current=""):
    """أوامر محلية عمرها ما تتشال لمزود، ولا في الدور الحالي ولا اللي قبله."""
    from . import commands

    clean = []
    for message in messages:
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str) and content != current and commands.looks_local(content):
            message = {**message, "content": commands.LOCAL_MARKER}
        clean.append(message)
    return clean


class Router:
    """راوتر واحد: الرسالة بتروح للموظف المختار، وكل موظف ليه محادثته.

    من 5.1 الراوتر كمان بيختار المزود والموديل حسب نوع المهمة (routing.json)،
    إلا لو المستخدم اختار بنفسه أو الموظف عنده مزود خاص — أو الجلسة متثبتة
    على مزود واحد بعد ما شافت ملفات.
    """

    def __init__(self, config, roles_path=None, routing_path=None):
        self.config = config
        self.roles_path = Path(roles_path or ROLES_PATH)
        ensure_roles_file(self.roles_path)
        self.routing_path = (
            Path(routing_path)
            if routing_path
            else self.roles_path.with_name("routing.json")
        )
        routing.ensure_routing_file(self.routing_path)
        self.routing = routing.RoutingMap.load(self.routing_path)
        self.default_id, self.roles = load_roles(self.roles_path)
        self.active = self.default_id
        self._histories = {}
        # المزود المثبت لكل موظف: بيتثبت أول ما الموظف يشوف محتوى ملفات،
        # ويفضل مثبت طول الجلسة. لو المستخدم غيّر المزود بنفسه، التثبيت بيتفك.
        self._pinned = {}
        self._pinned_model = {}
        # آخر توجيه لكل موظف (عشان الهيدر يقول مين رد وليه).
        self._routes = {}
        self.last_route = {}
        # المزود اللي رد في آخر سؤال: الدورة اللي بتقرا ملف لازم تكمّل عليه.
        self._last_provider = ""
        self._last_model = ""

    # ---------- الموظفين ----------
    def all_roles(self):
        return list(self.roles)

    def reload(self):
        """يقرأ roles.json (و routing.json) تاني بعد ما تعدّلهم بنفسك."""
        self.default_id, self.roles = load_roles(self.roles_path)
        self.routing = routing.RoutingMap.load(self.routing_path)
        if self.active not in [role.id for role in self.roles]:
            self.active = self.default_id
        return self.roles

    def apply_roles(self, default_id, loaded):
        """يبدّل الموظفين من ملف اتقرا وتتحقق منه (إعادة قراءة وقت التشغيل).

        المحادثة اللي كانت مفتوحة بتفضل، بس أول رسالة فيها (البرومبت) بتتحدّث
        للنسخة الجديدة. الموظف اللي اتقفل/اتمسح بيتشال هو ومزوده المثبت.
        """
        loaded = list(loaded or [])
        if not loaded:
            return self.roles
        known = {role.id for role in loaded}
        self.default_id = str(default_id or loaded[0].id)
        self.roles = loaded
        if self.active not in known:
            self.active = self.default_id
        for key in list(self._histories):
            if key not in known:
                self._histories.pop(key, None)
        for key in list(self._pinned):
            if key not in known:
                self._pinned.pop(key, None)
                self._pinned_model.pop(key, None)
        for key in list(self._routes):
            if key not in known:
                self._routes.pop(key, None)
        for role in self.roles:
            history = self._histories.get(role.id)
            if history:
                history[0] = {"role": "system", "content": self.system_prompt(role.id)}
        return self.roles

    def role(self, role_id=None):
        wanted = role_id or self.active
        for role in self.roles:
            if role.id == wanted:
                return role
        raise ValueError(f"مفيش موظف مفتوح بالاسم ده: {wanted}")

    def switch(self, role_id):
        """يغيّر الموظف الحالي. محادثة كل واحد بتفضل لوحدها."""
        role = self.role(role_id)
        self.active = role.id
        return role

    # ---------- المحادثات ----------
    def system_prompt(self, role_id=None):
        from .brain import build_system_prompt

        return build_system_prompt(self.role(role_id).prompt)

    def history(self, role_id=None):
        role = self.role(role_id)
        if role.id not in self._histories:
            self._histories[role.id] = [
                {"role": "system", "content": self.system_prompt(role.id)}
            ]
        return self._histories[role.id]

    def reset(self, role_id=None):
        role = self.role(role_id)
        self._histories.pop(role.id, None)
        # محادثة جديدة = مفيش محتوى ملفات في السياق، فالتثبيت بيتفك.
        self._pinned.pop(role.id, None)
        self._pinned_model.pop(role.id, None)
        self._routes.pop(role.id, None)
        return self.history(role.id)

    def remember(self, raw, role_id=None):
        messages = self.history(role_id)
        messages.append({"role": "assistant", "content": raw})
        if len(messages) > 21:
            del messages[1:-20]

    # ---------- تثبيت المزود ----------
    def pin_session(self, role_id=None, provider=None, model=""):
        """يثبّت مزود الموظف للجلسة كلها (بعد ما يشوف محتوى ملفات)."""
        role = self.role(role_id)
        chosen = provider or role_config(self.config, role).provider
        self._pinned[role.id] = chosen
        self._pinned_model[role.id] = model or ""
        return chosen

    def session_pinned(self, role_id=None):
        """المزود المثبت للموظف ده، أو '' لو مفيش.

        التثبيت بيفضل طول الجلسة، والتوجيه التلقائي مش بيفكّه. اللي بيفكّه بس
        اختيار المستخدم بنفسه لمزود تاني (أو مزود الموظف نفسه اتغير).
        """
        role = self.role(role_id)
        pinned = self._pinned.get(role.id, "")
        if not pinned:
            return ""
        explicit = role.provider or (
            self.config.provider if getattr(self.config, "mode", "manual") == "manual" else ""
        )
        if explicit and explicit != pinned:
            return ""
        return pinned

    # ---------- التوجيه ----------
    def last_route_for(self, role_id=None):
        """آخر توجيه للموظف ده (dict) أو {} لو لسه مفيش."""
        role = self.role(role_id)
        return dict(self._routes.get(role.id) or {})

    def plan_route(self, role, text, pinned, request_pin=False):
        """يحدد المزود والموديل للطلب ده، ويرجع (إعدادات, info).

        الترتيب: الجلسة المتثبتة ← الدورة اللي فيها ملفات (تكمّل على مزودها) ←
        مزود الموظف ← اختيار المستخدم بنفسه ← خريطة التوجيه حسب نوع المهمة.
        """
        cfg = copy.copy(role_config(self.config, role))
        info = {"mode": "auto"}
        if pinned:
            cfg.provider = pinned
            cfg.model = self._pinned_model.get(role.id) or cfg.model
            info.update({"mode": "pinned", "provider": cfg.provider, "model": cfg.model})
            return cfg, info
        if request_pin and self._last_provider:
            # الرسالة دي فيها محتوى ملفات: بتفضل على المزود اللي بدأ الدورة،
            # مش على مزود جديد يختاره التوجيه من نوع النص.
            cfg.provider = self._last_provider
            cfg.model = self._last_model or cfg.model
            info.update({"mode": "pinned", "provider": cfg.provider, "model": cfg.model})
            return cfg, info

        kind = self.routing.classify(text, role.id) if self.routing.enabled else ""
        info.update({"kind": kind, "kind_label": self.routing.label(kind) if kind else ""})
        if role.provider or role.model:
            info.update({"mode": "role", "provider": cfg.provider, "model": cfg.model})
            return cfg, info
        if getattr(self.config, "mode", "manual") == "manual":
            info.update({"mode": "manual", "provider": cfg.provider, "model": cfg.model})
            return cfg, info

        chosen = self.routing.pick(
            kind,
            ready=lambda name: providers.is_ready(name, cfg),
            cooling=lambda name: providers.is_cooling(cfg, name),
        )
        if chosen is None:
            info.update({"provider": cfg.provider, "model": cfg.model, "no_candidate": True})
            return cfg, info
        cfg.provider = chosen["provider"]
        cfg.model = chosen["model"]
        # مدة التبريد بتيجي من خريطة التوجيه، والطلب ده هو اللي بيحفظها.
        cfg.cool_minutes = self.routing.cool_minutes
        info.update(
            {
                "provider": cfg.provider,
                "model": cfg.model,
                "why": chosen.get("why") or "",
                "avoided_cooling": bool(chosen.get("avoided_cooling")),
            }
        )
        return cfg, info

    def ask(self, text, role_id=None, client_factory=None, pin_provider=False, remember=None):
        """يبعت الرسالة للموظف الحالي ويرجع (الرد الخام, الخطة).

        pin_provider=True لما الرسالة فيها محتوى ملفات المستخدم: بنسأل المزود اللي
        هو اختاره بس، ومش بنبعت ملفاته لمزود تاني من وراه — والمزود بيفضل مثبت
        طول الجلسة بعد كده.

        remember=نص تاني يتحفظ في المحادثة بدل text (مرجع قصير بدل محتوى الملف):
        اللي بيتبعت للموديل هو text، واللي بيفضل في المحادثة هو remember.
        """
        from .brain import ask, parse_plan

        role = self.role(role_id)
        messages = self.history(role.id)
        stored = text if remember is None else remember
        messages.append({"role": "user", "content": stored})
        payload = messages
        if stored != text:
            payload = messages[:-1] + [{"role": "user", "content": text}]
        payload = _scrub_history(payload, current=text)
        pinned_provider = self.session_pinned(role.id)
        pinned = bool(pin_provider) or bool(pinned_provider)
        reason = "request" if pin_provider else ("session" if pinned_provider else "")
        cfg, info = self.plan_route(
            role, text, pinned_provider, request_pin=bool(pin_provider)
        )
        try:
            raw = ask(
                payload,
                cfg,
                client_factory=client_factory,
                pin_provider=pinned,
                pin_reason=reason,
                info=info,
            )
            plan = parse_plan(raw)
        except Exception:
            messages.pop()  # متسيبش رسالة الموديل ما ردّش عليها
            raise
        info["text"] = routing.describe_route(info)
        self._routes[role.id] = info
        self.last_route = info
        self._last_provider = info.get("answered_provider") or cfg.provider
        self._last_model = info.get("answered_model") or cfg.model
        if pin_provider:
            self.pin_session(role.id, cfg.provider, cfg.model)
        return raw, plan

    # ---------- العرض ----------
    def describe(self):
        mode = (
            "تلقائي حسب نوع المهمة"
            if getattr(self.config, "mode", "auto") == "auto"
            else "اختيارك انت"
        )
        lines = [f"الموظفين: (المزود: {mode})"]
        for role in self.roles:
            mark = "✅" if role.id == self.active else "•"
            model = role.model or "(حسب التوجيه)"
            lines.append(f"{mark} {role.title} — {model}")
        return "\n".join(lines)
