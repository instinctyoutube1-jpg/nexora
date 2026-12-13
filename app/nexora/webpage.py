"""Fetch a public web page and turn its HTML into plain readable text.

5.11a: الطريق ده مقفول على صفحات الويب العامة بس:
- http و https بس. مفيش file:// ولا ftp:// ولا javascript: — يعني مفيش قراءة
  أي ملف على الجهاز عن طريق رابط.
- أي عنوان محلي (localhost، 127.0.0.1، ::1، 10.x، 172.16-31.x، 192.168.x،
  169.254.x، 100.64.x) أو اسم بينتهي بـ .local/.internal بيترفض، وكمان أي اسم
  DNS بيحل على عنوان من دول.
- أي تحويل (redirect) بيتفحص بنفس القواعد قبل ما يتبع، فمفيش تحويل لـ 127.0.0.1
  بيكمّل.
- لو معرفناش نتأكد من عنوان الموقع (DNS وقع)، بنرفض (مش بنكمل وخلاص).
"""
import html
import ipaddress
import re
import socket
import urllib.parse
import urllib.request

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
MAX_BYTES = 2_000_000
MAX_CHARS = 8000
ALLOWED_SCHEMES = ("http", "https")
TIMEOUT = 25

REFUSE_TEXT = (
    "الرابط ده مش صفحة ويب عامة، فمش هفتحه: {why}\n"
    "أنا بقرا صفحات http/https على النت بس — مش ملفات على الجهاز ولا عناوين محلية."
)

# أسماء محلية معروفة، وأي اسم بينتهي بواحد من اللواحق دي.
BLOCKED_NAMES = {
    "",
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "broadcasthost",
    "local",
}
BLOCKED_SUFFIXES = (
    ".localhost",
    ".local",
    ".localdomain",
    ".internal",
    ".intranet",
    ".lan",
    ".home.arpa",
)

_SCRIPTISH = re.compile(r"<(script|style|noscript|svg|head)[^>]*>.*?</\1>", re.S | re.I)
_TAGS = re.compile(r"<[^>]+>")
_BLANKS = re.compile(r"\n\s*\n\s*")


class UnsafeUrl(ValueError):
    """رابط مرفوض قبل أي اتصال بالشبكة."""


def _refuse(why):
    return UnsafeUrl(REFUSE_TEXT.format(why=why))


def html_to_text(raw_html):
    """Strip tags/scripts from HTML and return readable text."""
    text = _SCRIPTISH.sub(" ", raw_html)
    text = re.sub(r"<(br|p|div|li|tr|h[1-6])[^>]*>", "\n", text, flags=re.I)
    text = _TAGS.sub(" ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    text = "\n".join(line for line in lines if line)
    text = _BLANKS.sub("\n\n", text)
    return text.strip()


# مدايات مش «private» في بايثون 3.10 بس مش على النت برضه:
# 100.64.0.0/10 = CGNAT (وكمان Tailscale)، 198.18.0.0/15 = قياس أداء.
BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(item) for item in ("100.64.0.0/10", "198.18.0.0/15")
)


def _bad_ip(ip) -> bool:
    """العنوان ده محلي/داخلي؟ (loopback، private، link-local، CGNAT، محفوظ...)"""
    if any(ip.version == net.version and ip in net for net in BLOCKED_NETWORKS):
        return True
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _check_ip(value):
    try:
        ip = ipaddress.ip_address(str(value).strip().strip("[]"))
    except ValueError:
        raise _refuse("العنوان مش عنوان IP مفهوم")
    if _bad_ip(ip):
        raise _refuse("العنوان ده محلي أو داخلي (مش على النت)")
    return ip


def default_resolver(host):
    """كل العناوين اللي الاسم ده بيحل عليها (DNS)."""
    infos = socket.getaddrinfo(str(host), None)
    return [info[4][0] for info in infos]


def check_url_shape(url):
    """فحص الرابط من غير أي اتصال ولا DNS: النوع والاسم والعنوان الحرفي.

    ده اللي بيتنادى قبل ما نطلب موافقة المستخدم: لو الرابط ملف على جهازه أو
    عنوان محلي، مش بنسأله أصلًا.
    """
    text = str(url or "").strip().strip('"').strip("'")
    if not text:
        raise _refuse("مفيش رابط")
    parts = urllib.parse.urlsplit(text)
    if not parts.scheme:
        text = "https://" + text
        parts = urllib.parse.urlsplit(text)
    scheme = (parts.scheme or "").lower()
    if scheme not in ALLOWED_SCHEMES:
        raise _refuse("المسموح http أو https بس")
    if parts.username or parts.password:
        raise _refuse("روابط فيها اسم مستخدم أو كلمة سر مش مسموحة")
    host = (parts.hostname or "").strip().lower().rstrip(".")
    if host in BLOCKED_NAMES:
        raise _refuse("ده عنوان محلي مش موقع على النت")
    if host.endswith(BLOCKED_SUFFIXES):
        raise _refuse("ده عنوان محلي مش موقع على النت")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        _check_ip(ip)
    return text


def check_url(url, resolver=None):
    """يرجّع الرابط بعد التأكد إنه صفحة ويب عامة، أو يرفع UnsafeUrl."""
    text = check_url_shape(url)
    parts = urllib.parse.urlsplit(text)
    host = (parts.hostname or "").strip().lower().rstrip(".")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is None:
        resolve = resolver or default_resolver
        try:
            addresses = list(resolve(host) or [])
        except Exception:
            raise _refuse("معرفتش أتأكد إن الموقع ده على النت")
        if not addresses:
            raise _refuse("معرفتش أتأكد إن الموقع ده على النت")
        for address in addresses:
            _check_ip(address)
    return text


def check_browser_url(url):
    """رابط المتصفح: http/https بس (ده بيمنع file:// و javascript:)."""
    text = str(url or "").strip().strip('"').strip("'")
    if not text:
        raise _refuse("مفيش رابط")
    parts = urllib.parse.urlsplit(text)
    if not parts.scheme:
        text = "https://" + text
        parts = urllib.parse.urlsplit(text)
    if (parts.scheme or "").lower() not in ALLOWED_SCHEMES:
        raise _refuse("المسموح http أو https بس")
    if not parts.hostname:
        raise _refuse("الرابط مفيهوش اسم موقع")
    return text


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """أي تحويل بيتفحص بنفس قواعد الرابط قبل ما يتبع."""

    def __init__(self, resolver=None):
        super().__init__()
        self._resolver = resolver

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, resolver=self._resolver)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def build_opener(resolver=None):
    """opener بيرفض التحويلات على عناوين محلية."""
    return urllib.request.build_opener(SafeRedirectHandler(resolver))


def fetch_page_text(url, limit=MAX_CHARS, resolver=None, opener=None):
    """Download a public page and return (title_guess, plain_text), truncated."""
    from . import tls

    safe = check_url(url, resolver=resolver)
    request = urllib.request.Request(safe, headers={"User-Agent": USER_AGENT})
    open_url = opener.open if opener is not None else build_opener(resolver).open
    try:
        with open_url(request, timeout=TIMEOUT) as resp:
            raw = resp.read(MAX_BYTES)
            ctype = resp.headers.get("Content-Type", "") or ""
    except UnsafeUrl:
        raise
    except Exception as exc:
        if tls.is_cert_error(exc):
            raise RuntimeError(tls.certificate_error_text()) from exc
        raise
    charset = "utf-8"
    match = re.search(r"charset=([\w\-]+)", ctype)
    if match:
        charset = match.group(1)
    raw_html = raw.decode(charset, errors="replace")
    title = ""
    title_match = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.S | re.I)
    if title_match:
        title = html.unescape(" ".join(title_match.group(1).split()))
    text = html_to_text(raw_html)
    if len(text) > limit:
        text = text[:limit] + "\n... (الصفحة طويلة، اتلخص أول جزء)"
    return title, text
