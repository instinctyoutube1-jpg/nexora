"""شهادة الأمان (TLS): نخلي بايثون يثق بنفس الشهادات اللي ويندوز واثق فيها.

المشكلة اللي ده بيحلها: على جهاز فيه VPN أو أنتي فيرس بيفحص الاتصالات، الشهادة
اللي بترجع مش من قائمة الشهادات اللي بايثون شايلها، فكل اتصال HTTPS بيقع بـ
CERTIFICATE_VERIFY_FAILED. الحل الصح إن بايثون يقرا مخزن شهادات ويندوز نفسه
(مكتبة truststore) — مش إننا نقفل التحقق.

مفيش هنا أي طريقة لتقفيل التحقق، ولا flag بيعمل كده. لو truststore مش متسطّب
بنرجع لـ certifi (نفس السلوك القديم)، ولو هو كمان مش موجود بنسيب النظام زي ما هو.
"""
from __future__ import annotations

import os
import ssl

TRUSTSTORE_HINT = "python -m pip install -U truststore"


def enable_system_trust() -> str:
    """يوصّل بايثون بمخزن شهادات النظام. بيرجع 'truststore' أو 'certifi' أو 'system'."""
    try:
        import truststore  # noqa: F401

        truststore.inject_into_ssl()
        return "truststore"
    except Exception:
        pass
    try:
        import certifi

        # لو حد ظابط مسار شهادات بنفسه، منلمسش اختياره.
        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
        return "certifi"
    except Exception:
        return "system"


def trust_label(mode: str) -> str:
    return {
        "truststore": "مخزن شهادات ويندوز (truststore)",
        "certifi": "قائمة certifi",
        "system": "إعدادات النظام",
    }.get(mode or "", mode or "إعدادات النظام")


def is_cert_error(exc) -> bool:
    """هل الخطأ ده مشكلة شهادة؟ (بيدور في سلسلة الأسباب كمان)."""
    seen = set()
    current = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ssl.SSLCertVerificationError):
            return True
        text = str(current).lower()
        if (
            "certificate_verify_failed" in text
            or "certificate verify failed" in text
            or "self-signed certificate" in text
            or "certificate chain" in text
            or "unable to get local issuer certificate" in text
        ):
            return True
        current = getattr(current, "__cause__", None) or getattr(current, "__context__", None)
    return False


def certificate_error_text(detail: str = "") -> str:
    """رسالة عربية كاملة بدل الـ traceback الخام."""
    text = (
        "🔒 الاتصال اتقفل: شهادة الأمان (SSL) اللي رجّعها السيرفر مرفوضة من بايثون.\n"
        "ده مش عطل في نيكسورا — معناه إن حد في نص الطريق بيغيّر الشهادة. أشهر ٣ أسباب:\n"
        "  1) VPN شغال (أو بروكسي) على الجهاز أو على الراوتر.\n"
        "  2) أنتي فيرس بيفحص اتصالات الويب (Web/Mail Shield أو HTTPS scanning).\n"
        "  3) تاريخ أو ساعة الويندوز غلط.\n"
        "الحل بالترتيب:\n"
        f"  • شغّل الأمر ده مرة واحدة: {TRUSTSTORE_HINT}\n"
        "    (بيخلي بايثون يثق بنفس الشهادات اللي ويندوز واثق فيها، فالشهادة الوسيطة بتتقبل)\n"
        "  • اقفل الـ VPN أو وقّف فحص الويب في الأنتي فيرس، وجرّب تاني.\n"
        "  • ظبط الساعة: Settings > Time & language > Date & time > Sync now.\n"
        "مفيش إعداد في نيكسورا بيقفل التحقق من الشهادة، ومش هيتضاف."
    )
    detail = str(detail or "").strip()
    if detail:
        text += f"\n\n(تفاصيل تقنية: {detail[:180]})"
    return text


def short_error(exc) -> str:
    """سطر واحد للاستخدام جوا رسالة أطول (زي رسالة الصبح)."""
    if is_cert_error(exc):
        return (
            "شهادة الأمان مرفوضة (VPN أو أنتي فيرس بيفحص الاتصالات أو ساعة غلط) — "
            f"الحل: {TRUSTSTORE_HINT}"
        )
    return str(exc)
