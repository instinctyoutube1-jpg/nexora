"""Desktop notifications.

On Windows we show a real toast notification through PowerShell (no extra
packages needed). Anywhere else, or if the toast fails, we fall back to a
console message (+ beep on Windows).
"""
import base64
import subprocess
import sys

_TOAST_PS = """$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml('<toast><visual><binding template="ToastGeneric"><text>{title}</text><text>{message}</text></binding></visual></toast>')
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Nexora').Show($toast)
"""


def _xml_escape(text):
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def notify_desktop(title, message):
    """Show a desktop notification. Returns True if a toast was shown."""
    title, message = str(title), str(message)
    shown = False
    if sys.platform == "win32":
        script = _TOAST_PS.format(title=_xml_escape(title), message=_xml_escape(message))
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-EncodedCommand", encoded],
                capture_output=True,
                timeout=20,
            )
            shown = True
        except Exception:
            shown = False
        if not shown:
            try:
                import winsound

                winsound.MessageBeep()
            except Exception:
                pass
    if not shown:
        print(f"\n🔔 {title}: {message}")
    return shown
