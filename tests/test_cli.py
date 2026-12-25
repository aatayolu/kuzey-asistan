"""Zorunlu CLI sözleşmesi; gerçek SDK, yerel sahte bir HTTP sunucusuna karşı çalışır."""
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SEEN = []


class FakeAPI(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        SEEN.append(body)
        if self.headers.get("x-goog-api-key") == "bozuk":
            return self._send(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "API key not valid."}})
        if self.headers.get("x-goog-api-key") == "kotasiz" and "3.5" in self.path:
            return self._send(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED",
                                              "message": "requests per day limit exceeded on Free Tier"}})
        is_sql = "responseJsonSchema" in body["generationConfig"]
        text = json.dumps({"action": "sql", "sql": "SELECT COUNT(*) FROM orders", "assumptions": [],
                           "refusal_reason": "none", "message": ""}) if is_sql else "1.200 sipariş verildi."
        self._send(200, {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}],
                         "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5}})

    def _send(self, status, data):
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *_):
        pass


@pytest.fixture(scope="module")
def cli():
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAPI)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def run(*args, key="test"):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GEMINI", "GOOGLE", "KUZEY"))}
        env |= {"GOOGLE_GEMINI_BASE_URL": f"http://127.0.0.1:{server.server_port}", "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
        if key:
            env["GEMINI_API_KEY"] = key
        return subprocess.run([sys.executable, str(ROOT / "ask.py"), *args], env=env, capture_output=True,
                              text=True, encoding="utf-8", timeout=60)
    yield run
    server.shutdown()


def test_single_question(cli, db_path):
    p = cli("--db", db_path, "--question", "Kaç sipariş verildi?")
    assert (p.returncode, p.stdout.strip()) == (0, "1.200 sipariş verildi."), p.stderr
    assert SEEN[-2]["generationConfig"]["responseJsonSchema"]["required"]


def test_exhausted_quota_switches_to_backup_model(cli, db_path):
    p = cli("--db", db_path, "--question", "Kaç sipariş verildi?", key="kotasiz")
    assert p.stdout.strip() == "1.200 sipariş verildi.", p.stderr


def test_batch_contract(cli, db_path, tmp_path):
    questions, out = tmp_path / "q.json", tmp_path / "r.json"
    questions.write_text(json.dumps([{"id": f"Q{i}", "question": f"Soru {i}?"} for i in range(6)]
                                    + [{"id": "Q6", "question": ""}]), encoding="utf-8-sig")
    p = cli("--db", db_path, "--batch", str(questions), "--out", str(out))
    assert p.returncode == 0, p.stderr
    results = json.loads(out.read_text(encoding="utf-8"))
    assert [r["id"] for r in results] == [f"Q{i}" for i in range(7)]
    assert all(set(r) == {"id", "question", "sql", "rows", "answer"} for r in results)
    assert results[0]["rows"] == [[1200]] and results[6]["sql"] is None and results[6]["rows"] is None


def test_setup_errors_are_clear(cli, db_path):
    for key in ("bozuk", None):
        p = cli("--db", db_path, "--question", "x", key=key)
        assert p.returncode == 2 and "GEMINI_API_KEY" in p.stderr and "Traceback" not in p.stderr
    p = cli("--db", "yok.db", "--question", "x")
    assert p.returncode == 2 and "bulunamadı" in p.stderr
