"""المكتبات الناقصة: يقول اسمها بالظبط والأمر اللي يسطّبها (5.11a).

مفيش تسطيب من جوه البرنامج: الوظيفة الوحيدة اللي بتلمس السطر ده هي اللي
بتطبع الأمر للمستخدم.


بدل ما يقع بـ `ModuleNotFoundError` في وش المستخدم، نيكسورا بيبص على المكتبات
المطلوبة أول ما يفتح، ويقول اسم المكتبة الناقصة والأمر `pip install -r
requirements.txt`. التسطيب نفسه مش بيحصل من جوه البرنامج.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
REQUIREMENTS = BASE_DIR / "requirements.txt"

# (اسم الموديول في بايثون, اسم الحزمة في pip, بيفيد في إيه)
MODULES = (
    ("openai", "openai", "المزودين"),
    ("PIL", "Pillow", "لقطة الشاشة"),
    ("truststore", "truststore", "شهادات الاتصال"),
    ("edge_tts", "edge-tts", "الصوت الإيطالي"),
    ("gtts", "gTTS", "الصوت الإيطالي"),
)


def missing(modules=MODULES) -> list:
    """المكتبات الناقصة: [(موديول, حزمة, فايدة)]."""
    out = []
    for module, package, purpose in modules:
        try:
            found = importlib.util.find_spec(module) is not None
        except (ImportError, ValueError):
            found = False
        if not found:
            out.append((module, package, purpose))
    return out


def names(modules=MODULES) -> list:
    return [package for _module, package, _purpose in missing(modules)]


def message(modules=MODULES) -> str:
    """سطر عربي بيقول الناقص بالاسم. فاضي لو مفيش حاجة ناقصة."""
    gaps = missing(modules)
    if not gaps:
        return ""
    packages = "، ".join(f"`{package}`" for _m, package, _p in gaps)
    uses = "، ".join(sorted({purpose for _m, _p, purpose in gaps}))
    count = "مكتبة واحدة" if len(gaps) == 1 else f"{len(gaps)} مكتبات"
    return (
        f"⚠️ ناقصك {count}: {packages} (محتاجين لـ: {uses}). "
        "التسطيب مش من جوه البرنامج: افتح الطرفية في فولدر نيكسورا واكتب: "
        "pip install -r requirements.txt"
    )


def describe(modules=MODULES) -> str:
    """قايمة اللي ناقص بس — من غير أي وعد بتسطيب من جوه البرنامج."""
    gaps = missing(modules)
    if not gaps:
        return "كل المكتبات متسطّبة، مفيش حاجة محتاجة تسطيب."
    lines = ["المكتبات دي ناقصة في requirements.txt:"]
    for _module, package, purpose in gaps:
        lines.append(f"- {package} ({purpose})")
    lines.append("تسطّبها انت في الطرفية: pip install -r requirements.txt")
    return "\n".join(lines)
