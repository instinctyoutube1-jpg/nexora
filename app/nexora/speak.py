"""الصوت الإيطالي: بنحوّل النص لـ mp3 ونشغّله على جهاز المستخدم.

المحرّكين كلهم مجانيين ومن غير أي مفتاح:
1) edge-tts — أصوات مايكروسوفت العصبية: it-IT-GiuseppeMultilingualNeural (الافتراضي)
   و it-IT-DiegoNeural (راجل). ده الأساس.
2) gTTS — بديل لو edge-tts وقع (صوت جوجل الإيطالي، مفيش فيه اختيار بنت/راجل).

لو الاتنين وقعوا، بنرجّع رسالة عربي فيها السبب — عمرنا ما بنرمي traceback
على المستخدم. ومفيش أي خدمة مدفوعة في الطريق ده.

الصوت المختار بيتحفظ في .nexora_voice.json (زي باقي اختياراته)، وآخر جملة
اتكلمت بتتحفظ معاه عشان يقدر يقول «كرر اللي قلته».
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import hashlib
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

# 5.9: القايمة الحيّة من edge-tts فيها أربع أصوات إيطالي بس (اتأكدنا منها):
# GiuseppeMultilingual (أحدث جيل)، Isabella، Diego، Elsa (أقدمهم).
# الافتراضي Giuseppe، و«بنت» = Isabella، و«راجل» = Diego.
VOICES = {
    "best": "it-IT-GiuseppeMultilingualNeural",
    "female": "it-IT-IsabellaNeural",
    "male": "it-IT-DiegoNeural",
}
VOICE_LABELS = {
    "female": "بنت (Isabella)",
    "male": "راجل (Diego)",
}
DEFAULT_VOICE = "best"
DEFAULT_VOICE_ID = VOICES["best"]
# أسماء بتتحلّ محليًا (من غير أي نداء للنت).
VOICE_NAMES = {
    "giuseppe": "it-IT-GiuseppeMultilingualNeural",
    "giuseppemultilingual": "it-IT-GiuseppeMultilingualNeural",
    "جوزيبي": "it-IT-GiuseppeMultilingualNeural",
    "isabella": "it-IT-IsabellaNeural",
    "ايزابيلا": "it-IT-IsabellaNeural",
    "diego": "it-IT-DiegoNeural",
    "دييجو": "it-IT-DiegoNeural",
    "ديغو": "it-IT-DiegoNeural",
    "elsa": "it-IT-ElsaNeural",
    "السا": "it-IT-ElsaNeural",
}
GTTS_LABEL = "صوت جوجل الإيطالي"
MAX_CHARS = 1200

# ملف حالة صغير: الصوت المختار + آخر جملة اتكلمت.
STATE_NAME = ".nexora_voice.json"

# 5.4: الصوت بيتولد في فولدر مؤقت في النظام (مش جوا المشروع)، وبيتشال أول ما
# يخلص تشغيله أو أول ما صوت تاني يبدأ. وأي حاجة فاضلة بتتشال بعد ساعة.
# العمر ليه override من .env: NEXORA_AUDIO_MAX_AGE (بالثواني، الافتراضي 3600).
MAX_AGE_ENV = "NEXORA_AUDIO_MAX_AGE"
DEFAULT_MAX_AGE = 3600
AUDIO_SUFFIX = ".mp3"
TEMP_AUDIO_DIR = "nexora-audio"
# جذر التركيب: فولدر الصوت المؤقت بيتسمى باسم التركيب نفسه، فنسختين على نفس
# الجهاز مايتشاركوش نفس الفولدر، وتنضيف نسخة مايمسحش ملفات نسخة تانية.
INSTALL_ROOT = Path(__file__).resolve().parent.parent


def install_key() -> str:
    """مفتاح قصير ثابت للتركيب ده (من مساره الكامل)."""
    text = str(INSTALL_ROOT).replace("\\", "/").rstrip("/").lower()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]


def temp_audio_name() -> str:
    return f"{TEMP_AUDIO_DIR}-{install_key()}"

# أسماء الملفات اللي نيكسورا هو اللي عملها بالظبط: it-YYYYMMDD-HHMMSS-<slug>.mp3
# (و -2 / -3 لو نفس الثانية ونفس الكلمة). أي حاجة تانية مش بتتمسح أبدًا.
GENERATED_RE = re.compile(r"^it-\d{8}-\d{6}-[a-z0-9-]+\.mp3$")

# مجلدات بتتزامن مع السحابة: فولدر الصوت عمره ما يتعمل جواها.
SYNC_MARKERS = ("google drive", "my drive", "dropbox", "onedrive", "icloud", "box sync")

# الملف اللي بيتشغّل دلوقتي: مش بنمسحه.
_PLAYING = {"path": "", "proc": None}

# كلمات النوع بس — أسماء الأصوات ليها خريطة لوحدها فوق.
_FEMALE = {"female", "f", "girl", "woman", "donna", "femmina",
           "بنت", "بنتي", "نسائي", "انثي", "ست"}
_MALE = {"male", "m", "man", "boy", "uomo", "maschio",
         "راجل", "رجل", "ذكر", "دكر", "ولد"}


def _fold(value) -> str:
    """تطبيع بسيط: حروف صغيرة، من غير تشكيل، والهمزات/الياء/التاء موحّدة."""
    text = str(value or "").strip().lower()
    text = re.sub(r"[\u0617-\u061A\u064B-\u0652\u0640]", "", text)
    for old, new in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ٱ", "ا"), ("ى", "ي"), ("ة", "ه")):
        text = text.replace(old, new)
    return text.strip()


def _available_ids():
    """الأصوات المتاحة من كاش محلي بس (مفيش نداء للنت هنا).

    None = مفيش كاش، فمفيش دليل إن صوت معيّن مش متاح.
    """
    try:
        data = json.loads(cache_path().read_text(encoding="utf-8"))
    except Exception:
        return None
    rows = data.get("voices") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return None
    ids = {row.get("id") for row in rows if isinstance(row, dict)}
    ids = {item for item in ids if isinstance(item, str) and item}
    return ids or None


def voice_id(value) -> str:
    """المحلّل الوحيد للصوت: أي شكل -> معرّف edge الكامل، أو "" لو مش معروف.

    الأسماء بتتحلّ محليًا قبل أي نداء للقايمة. معرّف صوت صريح بيعدّي زي ما هو.
    كلمة نوع (بنت/راجل) بتروح لصوت النوع. فاضي = الافتراضي.
    """
    text = str(value or "").strip()
    if not text:
        return DEFAULT_VOICE_ID
    low = text.lower()
    if low.endswith("neural") and "-" in low:
        return text
    key = _fold(text)
    if key in ("best", "default", "افضل", "الافضل"):
        return DEFAULT_VOICE_ID
    folded = {_fold(name): target for name, target in VOICE_NAMES.items()}
    if key in folded:
        found = folded[key]
        known = _available_ids()
        if known is not None and found not in known:
            return ""  # مش في القايمة الحيّة، فمش بنوعد بيه
        return found
    if key in {_fold(item) for item in _FEMALE}:
        return VOICES["female"]
    if key in {_fold(item) for item in _MALE}:
        return VOICES["male"]
    return ""


def normalize_voice(value) -> str:
    """الشكل اللي بيتحفظ: كلمة نوع (female/male) أو معرّف صوت كامل، أو ""."""
    text = str(value or "").strip()
    if not text:
        return ""
    key = _fold(text)
    if key in {_fold(item) for item in _FEMALE}:
        return "female"
    if key in {_fold(item) for item in _MALE}:
        return "male"
    return voice_id(text)


# 5.7: قايمة الأصوات الإيطالي بتتجاب من edge-tts نفسه وقت التشغيل (مش تخمين)،
# وبتتحفظ في كاش عشان تشتغل حتى لو النت قطع بعد كده.
VOICE_CACHE = "voices-it.json"
VOICE_CACHE_VERSION = 1
VOICE_LIST_TIMEOUT = 20.0
EDGE_TIMEOUT = 25.0
# جملة إيطالي حقيقية (مش كلمة ورا كلمة) عشان الإيقاع يتقيّم.
SAMPLE_SENTENCE = (
    "Buongiorno! Oggi il cielo è sereno, quindi ho voglia di fare una "
    "passeggiata al parco prima di pranzo."
)
VOICE_NOTES = {
    "it-IT-GiuseppeMultilingualNeural": "راجل، أحدث جيل (Multilingual) — أنضف وأطبع من الأصوات القديمة",
    "it-IT-ElsaNeural": "بنت، أقدم صوت في القايمة — مسطّح شوية",
    "it-IT-DiegoNeural": "راجل، دافي وطبيعي",
    "it-IT-IsabellaNeural": "بنت، حيوية وسريعة شوية",
    "it-IT-PaoloNeural": "راجل، عميق ورسمي شوية",
    "it-IT-FabiolaNeural": "بنت، ناعمة وهادية",
    "it-IT-ImeldaNeural": "بنت، صوت راديو دافي",
    "it-IT-GianniNeural": "راجل، صوت شاب خفيف",
    "it-IT-BenignoNeural": "راجل، هادي ورسمي",
    "it-IT-CalimeroNeural": "راجل، صوت طفل مرح",
    "it-IT-CataldoNeural": "راجل، هادي",
    "it-IT-LisandroNeural": "راجل، واضح",
    "it-IT-PierinaNeural": "بنت، دافية",
    "it-IT-RinaldoNeural": "راجل، عميق",
}


def cache_path() -> Path:
    return Path(__file__).resolve().parent.parent / "nexora_files" / VOICE_CACHE


def resolve_voice(value):
    """(معرّف الصوت الكامل, اللافتة) — كل حاجة بتعدّي من voice_id.

    «الافتراضي» بتتقال بس لما الطلب فاضي، مش لما انت اخترت صوت بمعرّفه.
    """
    asked = str(value or "").strip()
    found = voice_id(asked)
    if not asked or not found:
        return DEFAULT_VOICE_ID, voice_label(DEFAULT_VOICE_ID) + " — الافتراضي"
    return found, voice_label(found)


def voice_name(found) -> str:
    """اسم قصير من المعرّف: it-IT-IsabellaNeural -> Isabella."""
    text = str(found or "").replace("it-IT-", "").replace("Neural", "")
    return text.replace("Multilingual", " (Multilingual)").strip()


def voice_note(voice_id, gender="") -> str:
    """وصف عربي قصير للصوت: من القايمة لو معروف، وإلا من نوعه."""
    note = VOICE_NOTES.get(str(voice_id or ""))
    if note:
        return note
    gender = str(gender or "").strip().lower()
    if gender == "female":
        return "بنت"
    if gender == "male":
        return "راجل"
    return "صوت إيطالي"


def _fetch_italian_voices(timeout=None):
    """بيسأل edge-tts نفسه عن الأصوات الإيطالي المتاحة."""
    from edge_tts import list_voices

    rows = _run_async(list_voices(), timeout=timeout or VOICE_LIST_TIMEOUT)
    found = []
    for row in rows or []:
        locale = str(row.get("Locale") or "")
        name = str(row.get("ShortName") or "")
        if not locale.lower().startswith("it-") or not name:
            continue
        found.append(
            {"id": name, "locale": locale, "gender": str(row.get("Gender") or "")}
        )
    found.sort(key=lambda item: (item["gender"] != "Female", item["id"]))
    return found


def italian_voices(refresh=False, fetch=None):
    """قايمة الأصوات الإيطالي: من الكاش، وإلا من edge-tts، وإلا [] (بدون استثناء)."""
    target = cache_path()
    cached = []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        rows = data.get("voices") if isinstance(data, dict) else None
        if isinstance(rows, list):
            cached = [row for row in rows if isinstance(row, dict) and isinstance(row.get("id"), str)]
        if cached and not refresh:
            return cached
    except Exception:
        pass
    fetcher = fetch or _fetch_italian_voices
    try:
        rows = fetcher()
    except Exception:
        rows = []
    if rows:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                json.dumps({"version": VOICE_CACHE_VERSION, "voices": rows},
                           ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass
    return rows or cached


def voice_label(voice, engine="edge") -> str:
    """لافتة الصوت: اسمه الحقيقي ووصفه. مش بتقول «الافتراضي» لصوت اختارته انت."""
    if engine == "gtts":
        return GTTS_LABEL + " (بديل)"
    found = voice_id(voice)
    if not found:
        return "صوت مش معروف"
    note = VOICE_NOTES.get(found, "")
    name = voice_name(found)
    return f"{name} — {note}" if note else name


def slug(text, limit=40) -> str:
    """اسم ملف آمن من النص: حروف إنجليزي وأرقام وشُرَط بس.

    الحروف المكسورة (à è ì ò ù) بتتحوّل لأصلها (a e i o u)، وأي حاجة تانية
    (رموز، `..`، `/`، `\\`) بتتشال، فمستحيل النص يعمل مسار.
    """
    raw = unicodedata.normalize("NFKD", str(text or ""))
    raw = raw.encode("ascii", "ignore").decode("ascii")
    raw = re.sub(r"[^A-Za-z0-9]+", "-", raw).strip("-").lower()
    return raw[:limit].strip("-") or "italian"


def audio_filename(text, when=None) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(when)) if when else time.strftime("%Y%m%d-%H%M%S")
    return f"it-{stamp}-{slug(text)}.mp3"


def unique_path(path) -> Path:
    """لو الاسم موجود (نفس الثانية ونفس الكلمة)، نزوّد رقم بدل ما نكتب فوقه."""
    path = Path(path)
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    for index in range(2, 1000):
        candidate = path.with_name(f"{stem}-{index}{suffix}")
        if not candidate.exists():
            return candidate
    return path.with_name(f"{stem}-{int(time.time())}{suffix}")


def _usable(path) -> bool:
    try:
        return Path(path).is_file() and Path(path).stat().st_size > 0
    except OSError:
        return False


def _drop(path) -> None:
    try:
        Path(path).unlink()
    except OSError:
        pass


def short_error(exc, limit=180) -> str:
    """سطر قصير يوصف الغلط من غير traceback."""
    text = f"{type(exc).__name__}: {exc}".replace("\n", " ").strip()
    return text[:limit] + ("…" if len(text) > limit else "")


# ---------------------------------------------------------------- المحرّكات


async def _edge_save(text, voice_id, path):
    import edge_tts

    await edge_tts.Communicate(text, voice_id).save(str(path))


def _run_async(coro, timeout=None):
    """asyncio.run، إلا لو فيه loop شغال في نفس الخيط (ساعتها في خيط لوحده).

    timeout: أقصى وقت للانتظار بالثواني. لو عدّى، بنرمي TimeoutError برسالة
    عربي — عشان نداء صوت معلّق ما يخليش الشات واقف على «بيفكر».
    """
    async def bounded():
        if timeout is None:
            return await coro
        return await asyncio.wait_for(coro, timeout)

    def run():
        try:
            return asyncio.run(bounded())
        except (asyncio.TimeoutError, TimeoutError) as exc:
            if timeout is None:
                raise
            raise TimeoutError(f"الصوت خد أكتر من {int(timeout)} ثانية ومردش (edge-tts).") from exc

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return run()

    box = {}

    def worker():
        try:
            box["value"] = run()
        except Exception as exc:
            box["error"] = exc

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box.get("value")


def edge_tts_save(text, voice=DEFAULT_VOICE, path=None):
    """edge-tts: بيحفظ mp3 في المسار. بيرفع استثناء لو المكتبة مش موجودة أو النت وقع."""
    voice_id, _label = resolve_voice(voice)
    _run_async(_edge_save(str(text), voice_id, Path(path)), timeout=EDGE_TIMEOUT)


def gtts_save(text, voice=DEFAULT_VOICE, path=None):
    """gTTS: بديل بسيط. مفيش فيه اختيار بنت/راجل، بس بيعمل mp3."""
    from gtts import gTTS

    gTTS(text=str(text), lang="it", slow=False, timeout=EDGE_TIMEOUT).save(str(path))


def synthesize(text, voice=DEFAULT_VOICE, out_dir=None, edge=None, gtts=None, allow_fallback=True):
    """يعمل mp3 ويرجع (path, engine, error).

    path=None معناها فشل، و error فيها رسالة عربي بالسبب (من غير traceback).
    المحرّكات بتتجاب من الموديول وقت النداء، فالتست بيستبدلها بسهولة.
    """
    body = str(text or "").strip()
    if not body:
        return None, "", "مفيش نص إيطالي أتكلم."
    body = body[:MAX_CHARS]
    folder = Path(out_dir) if out_dir else audio_root()
    folder.mkdir(parents=True, exist_ok=True)
    key = voice_id(voice)
    target = unique_path(folder / audio_filename(body))
    edge_fn = edge or edge_tts_save
    gtts_fn = gtts or gtts_save

    first = ""
    try:
        edge_fn(body, key, target)
        if _usable(target):
            prune(folder)
            return target, "edge", ""
        first = "مطلعش ملف (يمكن المكتبة مش متسطّبة)"
    except Exception as exc:
        first = short_error(exc)
    _drop(target)
    if not allow_fallback or "خد أكتر من" in first:
        return None, "", f"edge-tts: {first}"

    second = ""
    try:
        gtts_fn(body, key, target)
        if _usable(target):
            prune(folder)
            return target, "gtts", ""
        second = "مطلعش ملف (يمكن المكتبة مش متسطّبة)"
    except Exception as exc:
        second = short_error(exc)
    _drop(target)

    return None, "", (
        "مقدرتش أعمل الصوت الإيطالي. "
        f"edge-tts: {first} — gTTS: {second}. "
        "اتأكد إن النت شغال، وإن المكتبتين متسطّبين: pip install edge-tts gTTS"
    )


def say(text, voice_id, out_dir=None, play=True):
    """ينطق نص بأي معرّف صوت edge-tts (زي ar-EG-SalmaNeural) — من غير gTTS.

    المستخدم هنا المنبّهات (صوت عربي). بيرجع (path, engine, error).
    """
    body = str(text or "").strip()
    if not body:
        return None, "", "مفيش نص أتكلم."
    body = body[:MAX_CHARS]
    folder = Path(out_dir) if out_dir else audio_root()
    target = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        target = unique_path(folder / audio_filename(body))
        voice = str(voice_id or "").strip() or DEFAULT_VOICE_ID
        _run_async(_edge_save(body, voice, target), timeout=EDGE_TIMEOUT)
    except Exception as exc:
        if target is not None:
            _drop(target)
        return None, "", f"مقدرتش أنطق النص: {short_error(exc)}"
    if not _usable(target):
        _drop(target)
        return None, "", "مطلعش ملف صوت (يمكن edge-tts مش متسطّبة أو النت وقع)."
    prune(folder)
    if play:
        play_file(target)
    return target, "edge", ""


# ---------------------------------------------------------------- التشغيل


def play_file(path) -> bool:
    """يشغّل الملف على جهاز المستخدم. بيرجع True لو بدأ التشغيل."""
    target = Path(path)
    if not target.is_file():
        return False
    previous = str(_PLAYING.get("path") or "")
    _PLAYING["path"] = str(target)
    _PLAYING["proc"] = None
    if previous and previous != str(target):
        _drop_generated(previous)
    devnull = subprocess.DEVNULL
    try:
        if sys.platform == "win32":
            os.startfile(str(target))  # noqa: S606 - مسار ملف إحنا اللي عملناه
            return True
        if sys.platform == "darwin":
            subprocess.Popen(["afplay", str(target)], stdout=devnull, stderr=devnull)
            return True
        for cmd in (
            ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"],
            ["mpg123", "-q"],
            ["cvlc", "--play-and-exit"],
            ["xdg-open"],
        ):
            if shutil.which(cmd[0]):
                proc = subprocess.Popen(cmd + [str(target)], stdout=devnull, stderr=devnull)
                _PLAYING["proc"] = proc
                return True
    except Exception:
        return False
    return False


# ---------------------------------------------------------------- تنظيف الفولدر


def max_age(config=None, default=None) -> float:
    """قد إيه الملف المؤقت يعيش (بالثواني): .env الأول، وبعده ساعة."""
    raw = ""
    try:
        raw = str(getattr(config, "get_env", lambda *a: "")("NEXORA_AUDIO_MAX_AGE", "") or "")
    except Exception:
        raw = ""
    if not raw:
        raw = str(os.environ.get(MAX_AGE_ENV, "") or "")
    try:
        value = float(str(raw).strip())
    except (TypeError, ValueError):
        return float(default if default is not None else DEFAULT_MAX_AGE)
    return max(60.0, value)


def is_generated(path) -> bool:
    """الملف ده نيكسورا هو اللي عمله؟ (بالاسم بس، ومكانه بيتحدد بره)."""
    return bool(GENERATED_RE.match(Path(str(path)).name))


def is_playing(path) -> bool:
    """الملف ده بيتشغّل دلوقتي؟ (على ويندوز os.startfile مش بيرجّع عملية، فبنعتبره شغال
    لحد ما يجي ملف تاني يتشغّل — والأمان هنا أهم من المسح)."""
    current = str(_PLAYING.get("path") or "")
    if not current:
        return False
    if current != str(path):
        return False
    proc = _PLAYING.get("proc")
    if proc is not None:
        try:
            return proc.poll() is None
        except Exception:
            return True
    return True


def _is_synced(folder, config=None) -> bool:
    # 5.11: مفيش درايف في النسخة دي، فبنعتمد على علامات الاسم بس.
    text = str(folder).replace("\\", "/").lower()
    return any(marker in text for marker in SYNC_MARKERS)


def local_fallback_dir() -> Path:
    """مكان محلي بحت لو الفولدر الأصلي واقع جوه حاجة بتتزامن."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or ""
    root = Path(base) if base else Path.home() / ".cache"
    return root / temp_audio_name()


def safe_audio_dir(preferred, config=None) -> Path:
    """فولدر الصوت: لو المكان اللي جاي من السحابة، بنحوّله لمكان محلي."""
    folder = Path(preferred)
    if _is_synced(folder, config):
        folder = local_fallback_dir()
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def prune(folder, config=None, protect=(), max_age_seconds=None) -> list:
    """يمسح بس ملفات نيكسورا اللي عملها وعمرها فوق الحد (افتراضي ساعة).

    - بيمسح **بس** اللي اسمه مطابق لـ GENERATED_RE، وجوا الفولدر ده بالظبط.
      أي mp3 تاني (أغنية، ملف المستخدم، أي حاجة) بيفضل زي ما هو.
    - اللي بيتشغّل دلوقتي مش بيتمسح.
    - لو المسح فشل (الملف مقفول/مستخدم) بنعديه في سكوت ونحاول تاني بعدين.
    """
    folder = Path(folder)
    limit = float(max_age_seconds if max_age_seconds is not None else max_age(config))
    guard = {str(Path(item)) for item in protect if item}
    cutoff = time.time() - limit
    try:
        files = [
            item
            for item in folder.iterdir()
            if item.is_file() and is_generated(item) and _mtime(item) < cutoff
        ]
    except (OSError, AttributeError):
        return []
    removed = []
    for item in files:
        if str(item) in guard or is_playing(item):
            continue
        try:
            item.unlink()
        except OSError:
            continue  # مستخدم دلوقتي أو مقفول: نحاول تاني في الفحص اللي بعده
        except Exception:
            continue
        removed.append(item)
    return removed


def audio_root() -> Path:
    """فولدر الصوت المؤقت في النظام (مش جوا المشروع ولا جوا أي حاجة بتتزامن)."""
    import tempfile

    folder = Path(tempfile.gettempdir()) / temp_audio_name()
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def legacy_dir() -> Path:
    """مكان النسخ القديمة (nexora_files/audio) — بننضّفه كمان بنفس القاعدة الصارمة."""
    try:
        from . import actions

        return Path(actions.SANDBOX_DIR) / "audio"
    except Exception:
        return Path("")


def sweep_all(config=None) -> list:
    """تنظيف شامل: الفولدر المؤقت + المكان القديم (بس ملفات نيكسورا اللي فات عليها ساعة)."""
    removed = []
    for folder in (audio_root(), legacy_dir()):
        try:
            if str(folder) and Path(folder).is_dir():
                removed.extend(prune(folder, config=config))
        except Exception:
            continue
    return removed


def startup_prune(folder=None, config=None) -> list:
    """تنظيف مرة واحدة أول ما البرنامج يفتح."""
    if folder is not None:
        return prune(folder, config=config)
    return sweep_all(config)


def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _drop_generated(path, folders=None) -> bool:
    """يمسح ملف نيكسورا (بس لو اسمه مطابق وموجود في فولدر الصوت)."""
    target = Path(str(path))
    if not target.is_file() or not is_generated(target):
        return False
    roots = [Path(item) for item in (folders or [audio_root(), legacy_dir()]) if str(item)]
    inside = False
    for root in roots:
        try:
            target.resolve().relative_to(Path(root).resolve())
            inside = True
            break
        except (ValueError, OSError):
            continue
    if not inside:
        return False
    try:
        target.unlink()
        return True
    except OSError:
        return False


def forget(path) -> bool:
    """بعد ما الصوت يخلص (أو بعد ما تليجرام بعته): امسحه لو هو ملف نيكسورا."""
    return _drop_generated(path)


def ffmpeg_path():
    """مسار ffmpeg لو متسطّب، وإلا None."""
    return shutil.which("ffmpeg")


def to_voice_note(mp3_path, ffmpeg=None):
    """يحوّل الـ mp3 لـ ogg/opus (رسالة صوتية حقيقية في تليجرام).

    بيرجع مسار الـ ogg، أو None لو ffmpeg مش متسطّب أو التحويل فشل.
    """
    exe = ffmpeg if ffmpeg is not None else ffmpeg_path()
    source = Path(mp3_path)
    if not exe or not source.is_file():
        return None
    target = source.with_suffix(".ogg")
    cmd = [
        str(exe), "-y", "-loglevel", "error",
        "-i", str(source),
        "-vn", "-c:a", "libopus", "-b:a", "48k", "-ar", "48000", "-ac", "1",
        "-f", "ogg", str(target),
    ]
    try:
        subprocess.run(cmd, capture_output=True, timeout=180, check=False)
    except Exception:
        return None
    return target if _usable(target) else None


# ---------------------------------------------------------------- الحالة


def load_state(path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def save_state(path, data) -> dict:
    payload = data if isinstance(data, dict) else {}
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        return payload
    return payload
