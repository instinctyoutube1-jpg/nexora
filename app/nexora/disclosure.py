"""بوابة واحدة لكل نص خارجي بيوصل للموديل من أداة (5.11a).

- `screen`: تشويش الأسرار الأول، وبعدين علامة «ده محتوى جاي من برّه».
- `ask_plain`: أي سؤال للموديل فيه محتوى جاي من أداة (زي صفحة ويب) — مزود
  مثبّت، من غير أي بديل، عشان المحتوى ما يتوزّعش على مزودين.
"""
from __future__ import annotations

from . import providers, secret_guard

MARK = providers.SENSITIVE_MARK


def mark(text) -> str:
    """يحط علامة محتوى الملفات (مرة واحدة) على نص خارج من جهاز المستخدم."""
    body = str(text or "")
    if not body or body.startswith(MARK):
        return body
    return f"{MARK}\n{body}"


def screen(text) -> str:
    """الفحص الموحّد: تشويش الأسرار الأول، وبعدين العلامة."""
    return mark(secret_guard.redact(text))


def ask_plain(system, user_text, config, client_factory=None):
    """سؤال للموديل فيه محتوى ملفات المستخدم: مزود مثبّت، من غير بديل.

    بيرجع None لو مفيش مفتاح متظبط (زي ما كان)، وبيرفع ProviderError لو
    المزود المثبّت وقع — من غير ما يحاول مزود تاني.
    """
    from .brain import ask_plain as _ask

    if not config or not config.api_key:
        return None
    messages = [
        {"role": "system", "content": str(system or "")},
        {"role": "user", "content": screen(user_text)},
    ]
    return _ask(messages, config, client_factory=client_factory, pin_provider=True)
