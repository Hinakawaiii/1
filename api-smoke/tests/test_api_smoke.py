from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "api_smoke.py")


class _MockHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_GET(self):
        if self.path == "/health":
            body = json.dumps({"status": "ok", "version": "0.1.0"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        ln = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(ln).decode("utf-8") if ln else "{}"
        data = json.loads(raw)
        resp = json.dumps({"echo": data.get("msg"), "hdr": self.headers.get("X-Demo", "")}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(resp)


class ApiSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), _MockHandler)
        cls.port = cls.srv.server_address[1]
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_wait_and_run_suite(self):
        base = f"http://127.0.0.1:{self.port}"
        rw = subprocess.run(
            [sys.executable, "-B", SCRIPT, "wait", "--url", f"{base}/health",
             "--expect-json", "status=ok", "--timeout", "3", "--json"],
            capture_output=True, text=True, cwd=ROOT,
        )
        self.assertEqual(rw.returncode, 0, rw.stdout + rw.stderr)
        self.assertTrue(json.loads(rw.stdout)["ready"])

        tmp = tempfile.mkdtemp()
        suite = os.path.join(tmp, "suite.json")
        with open(suite, "w", encoding="utf-8") as f:
            json.dump([
                {"name": "health", "method": "GET", "path": "/health", "expect_status": 200,
                 "expect_keys": ["status", "version"], "expect_equals": {"status": "ok"}},
                {"name": "echo", "method": "POST", "path": "/echo",
                 "headers": {"X-Demo": "${SMOKE_HDR}"},
                 "json": {"msg": "hello"}, "expect_equals": {"echo": "hello", "hdr": "val1"}},
            ], f)

        env = dict(os.environ, SMOKE_HDR="val1")
        rr = subprocess.run(
            [sys.executable, "-B", SCRIPT, "run", "--suite", suite, "--base-url", base, "--repeat", "2", "--json"],
            capture_output=True, text=True, cwd=ROOT, env=env,
        )
        self.assertEqual(rr.returncode, 0, rr.stdout + rr.stderr)
        data = json.loads(rr.stdout)
        self.assertEqual(data["total"], 4)
        self.assertEqual(data["passed"], 4)

    def test_rejects_non_loopback_without_flag(self):
        r = subprocess.run(
            [sys.executable, "-B", SCRIPT, "wait", "--url", "https://example.com/health", "--timeout", "1"],
            capture_output=True, text=True, cwd=ROOT,
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("non-loopback", r.stderr)


if __name__ == "__main__":
    unittest.main()
