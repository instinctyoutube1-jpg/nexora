"""Morning brief: weather + top news headlines, composed in Egyptian Arabic.

Weather comes from wttr.in and news from Google News RSS - no API keys needed.
Both fetchers are injectable so tests never touch the network.
"""
import json
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

USER_AGENT = "nexora/0.2"


def fetch_weather(city):
    """One friendly weather line for the city, e.g. 'مشمس +25°C ↖ 10 km/h'."""
    city = str(city or "Cairo").strip() or "Cairo"
    # Try the compact one-line format first.
    url = f"https://wttr.in/{urllib.parse.quote(city)}?format=%C+%t+%w&lang=ar"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            line = resp.read().decode("utf-8", errors="replace").strip()
        if line and "Unknown location" not in line:
            return f"{city}: {line}"
    except Exception:
        pass
    # Fallback: JSON endpoint, current condition only.
    url = f"https://wttr.in/{urllib.parse.quote(city)}?format=j1"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    cur = (data.get("current_condition") or [{}])[0]
    desc = (cur.get("weatherDesc") or [{}])[0].get("value", "")
    return f"{city}: {desc}، الحرارة {cur.get('temp_C', '?')}°C (الإحساس {cur.get('FeelsLikeC', '?')}°C)"


def fetch_news(count=5):
    """Top Arabic headlines from Google News (Egypt edition)."""
    url = "https://news.google.com/rss?hl=ar&gl=EG&ceid=EG:ar"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read()
    root = ET.fromstring(raw)
    titles = []
    for item in root.iter("item"):
        title = item.findtext("title")
        if title:
            titles.append(title.strip())
        if len(titles) >= int(count):
            break
    return titles


def build_brief(city="Cairo", count=5, fetch_weather_fn=None, fetch_news_fn=None):
    """Compose the full morning message."""
    from . import tls

    fetch_weather_fn = fetch_weather_fn or fetch_weather
    fetch_news_fn = fetch_news_fn or fetch_news

    lines = ["☀️ طقس النهاردة:"]
    try:
        lines.append(fetch_weather_fn(city))
    except Exception as exc:
        lines.append(f"(معرفتش أجيب الطقس دلوقتي: {tls.short_error(exc)})")

    lines.append("")
    lines.append("📰 أهم الأخبار:")
    try:
        titles = fetch_news_fn(count)
        if titles:
            lines.extend(f"{i}. {t}" for i, t in enumerate(titles, 1))
        else:
            lines.append("(مفيش أخبار اتلقطت دلوقتي)")
    except Exception as exc:
        lines.append(f"(معرفتش أجيب الأخبار دلوقتي: {tls.short_error(exc)})")
    return "\n".join(lines)
