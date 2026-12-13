"""اختبارات v5: واجهة المتصفح، أزرار الموافقة، أسماء الأغاني، وعرض الملف، وشهادة TLS."""
import json
import re
import ssl
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nexora import actions, executor, providers, tls, webui  # noqa: E402
from nexora import config as config_mod  # noqa: E402

PROJECT = Path(__file__).resolve().parent.parent


class WebBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        env = self.base / ".env"
        env.write_text("GEMINI_API_KEY=g\nCOHERE_API_KEY=c\n", encoding="utf-8")
        self.cfg = config_mod.Config(env_path=env, state_path=self.base / "state.json")
        self._old_sandbox = actions.SANDBOX_DIR
        actions.SANDBOX_DIR = self.base / "nexora_files"
        actions.SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
        self.httpd, self.url = webui.build_server(self.cfg, port=0)
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        self.thread.start()
        self.session = self.httpd.session

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        actions.SANDBOX_DIR = self._old_sandbox
        self.tmp.cleanup()

    # ---------- HTTP ----------
    def request(self, path, body=None, token=True, origin=None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.url.rstrip("/") + path, data=data)
        if token:
            req.add_header("X-Nexora-Token", self.httpd.token)
        if body is not None:
            req.add_header("Content-Type", "application/json")
        if origin:
            req.add_header("Origin", origin)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def state(self):
        status, body = self.request("/api/state")
        self.assertEqual(status, 200)
        return json.loads(body)

    def wait_for(self, predicate, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            data = self.state()
            if predicate(data):
                return data
            time.sleep(0.05)
        raise AssertionError("الدورة معلقة ومستنيتش")

    def script(self, plan):
        payload = json.dumps(plan, ensure_ascii=False)
        self.session.router.ask = lambda text, **kwargs: (payload, plan)


class ServerTests(WebBase):
    def test_binds_loopback_only(self):
        self.assertEqual(self.httpd.server_address[0], "127.0.0.1")

    def test_index_carries_token(self):
        status, body = self.request("/", token=False)
        self.assertEqual(status, 200)
        self.assertIn(self.httpd.token, body)
        self.assertIn("app.js", body)
        self.assertIn('dir="rtl"', body)

    def test_assets_are_local_only(self):
        for name in ("index.html", "app.css", "app.js"):
            text = (PROJECT / "nexora" / "web" / name).read_text(encoding="utf-8")
            self.assertNotIn("http://", text, name)
            self.assertNotIn("https://", text, name)
            self.assertNotIn("//cdn", text, name)

    def test_state_requires_token(self):
        status, _ = self.request("/api/state", token=False)
        self.assertEqual(status, 403)

    def test_post_requires_token(self):
        status, _ = self.request("/api/send", {"text": "hi"}, token=False)
        self.assertEqual(status, 403)

    def test_foreign_origin_is_refused(self):
        status, _ = self.request("/api/send", {"text": "hi"}, origin="http://evil.example")
        self.assertEqual(status, 403)

    def test_unknown_path_404(self):
        status, _ = self.request("/%2e%2e/nexora/config.py")
        self.assertEqual(status, 404)

    def test_state_lists_eleven_roles_and_provider(self):
        data = self.state()
        # 5.11: 11 موظف، والمهندس والمحمّل متوقفين فمش في قايمة المفتوحين.
        self.assertEqual(len(data["roles"]), 9)
        self.assertNotIn("engineer", [role["id"] for role in data["roles"]])
        self.assertEqual(data["provider"]["name"], "gemini")
        self.assertTrue(data["provider"]["options"])
        self.assertTrue(data["has_key"])


class ChatTests(WebBase):
    def test_plain_answer_appears_in_both_sides(self):
        self.script({"say": "تمام يا سيدي", "actions": []})
        status, _ = self.request("/api/send", {"text": "هاي"})
        self.assertEqual(status, 200)
        data = self.wait_for(lambda s: not s["busy"] and len(s["messages"]) >= 2)
        roles = [m["role"] for m in data["messages"]]
        self.assertEqual(roles[:2], ["user", "nexora"])
        self.assertEqual(data["messages"][0]["text"], "هاي")
        self.assertEqual(data["messages"][1]["text"], "تمام يا سيدي")

    def test_approval_button_runs_the_action(self):
        self.script(
            {
                "say": "هحفظ كلمة",
                "actions": [
                    {"tool": "vocab_add", "args": {"word": "ciao", "translation": "أهلاً"}}
                ],
            }
        )
        self.request("/api/send", {"text": "احفظ كلمة"})
        data = self.wait_for(lambda s: s["pending"] is not None)
        self.assertIn("دفتر", data["pending"]["body"])
        self.assertNotIn("اكتب y", data["pending"]["body"])

        status, body = self.request(
            "/api/approve", {"id": data["pending"]["id"], "approve": True}
        )
        self.assertEqual(status, 200)
        done = self.wait_for(lambda s: not s["busy"] and s["pending"] is None)
        self.assertIn("ciao", "\n".join(done["messages"][-1]["results"]))

    def test_cancel_button_blocks_the_action(self):
        self.script(
            {
                "say": "هحفظ كلمة",
                "actions": [
                    {"tool": "vocab_add", "args": {"word": "basta", "translation": "كفاية"}}
                ],
            }
        )
        self.request("/api/send", {"text": "احفظ كلمة"})
        data = self.wait_for(lambda s: s["pending"] is not None)
        self.request("/api/approve", {"id": data["pending"]["id"], "approve": False})
        done = self.wait_for(lambda s: not s["busy"] and s["pending"] is None)
        joined = "\n".join(done["messages"][-1]["results"])
        self.assertIn("اتلغى بطلبك", joined)
        self.assertNotIn("اتحفظت", joined)

    def test_stale_approval_id_is_refused(self):
        status, _ = self.request("/api/approve", {"id": "nope", "approve": True})
        self.assertEqual(status, 400)

    def test_roles_keep_separate_conversations(self):
        self.script({"say": "أهلاً", "actions": []})
        self.request("/api/send", {"text": "سؤال للنيكسورا"})
        self.wait_for(lambda s: not s["busy"] and s["messages"])

        status, body = self.request("/api/role", {"role": "coder"})
        self.assertEqual(status, 200)
        data = json.loads(body)["state"]
        self.assertEqual(data["active_role"], "coder")
        self.assertEqual(data["messages"], [])

        data = json.loads(self.request("/api/role", {"role": "general"})[1])["state"]
        self.assertEqual(len(data["messages"]), 2)

    def test_provider_switch_is_saved(self):
        status, body = self.request(
            "/api/provider", {"provider": "cohere", "model": "command-a-03-2025"}
        )
        self.assertEqual(status, 200)
        state = json.loads(body)["state"]
        self.assertEqual(state["provider"]["name"], "cohere")
        self.assertEqual(state["provider"]["model"], "command-a-03-2025")
        saved = json.loads((self.base / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["provider"], "cohere")

    def test_unknown_role_is_rejected(self):
        status, body = self.request("/api/role", {"role": "nope"})
        self.assertEqual(status, 400)
        self.assertIn("error", json.loads(body))

    def test_reset_clears_the_transcript(self):
        self.script({"say": "أهلاً", "actions": []})
        self.request("/api/send", {"text": "سؤال"})
        self.wait_for(lambda s: not s["busy"] and s["messages"])
        status, body = self.request("/api/reset", {})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["state"]["messages"], [])


class TlsTests(unittest.TestCase):
    def make_cert_error(self):
        return ssl.SSLCertVerificationError(
            1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
            "self-signed certificate in certificate chain (_ssl.c:1147)"
        )

    def test_cert_error_is_recognised(self):
        self.assertTrue(tls.is_cert_error(self.make_cert_error()))
        self.assertFalse(tls.is_cert_error(ValueError("something else")))

    def test_wrapped_cert_error_is_recognised(self):
        try:
            try:
                raise self.make_cert_error()
            except Exception as inner:
                raise urllib.error.URLError(inner)
        except urllib.error.URLError as outer:
            self.assertTrue(tls.is_cert_error(outer))

    def test_message_names_causes_and_the_fix(self):
        text = tls.certificate_error_text()
        for word in ("VPN", "أنتي فيرس", "الساعة", "truststore"):
            self.assertIn(word, text)
        self.assertIn("python -m pip install -U truststore", text)

    def test_provider_error_uses_the_arabic_message(self):
        reason = providers.friendly_error("gemini", self.make_cert_error())
        self.assertIn("truststore", reason)
        self.assertNotIn("Traceback", reason)

    def test_never_disables_verification(self):
        source = (PROJECT / "nexora" / "tls.py").read_text(encoding="utf-8")
        self.assertNotIn("CERT_NONE", source)
        self.assertNotIn("check_hostname = False", source)
        self.assertNotIn("_create_unverified", source)

    def test_trust_mode_is_one_of_three(self):
        self.assertIn(tls.enable_system_trust(), {"truststore", "certifi", "system"})

    def test_requirements_list_truststore(self):
        text = (PROJECT / "requirements.txt").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^truststore")


class BriefTlsTests(unittest.TestCase):
    def test_morning_message_survives_a_cert_failure(self):
        from nexora import brief

        def boom(_city):
            raise ssl.SSLCertVerificationError(1, "certificate verify failed: self-signed")

        text = brief.build_brief("Cairo", fetch_weather_fn=boom, fetch_news_fn=lambda n: [])
        self.assertIn("truststore", text)
        self.assertIn("شهادة", text)


if __name__ == "__main__":
    unittest.main()
