"""M6: offline demo and the local text API (no provider calls)."""

import copy
import json
import runpy
import subprocess
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
API = runpy.run_path(str(ROOT / "scripts" / "serve_text_api.py"))

from voice_agent.models.llm import Completion  # noqa: E402


class Scripted:
    def __init__(self, replies):
        self.replies, self.calls = iter(replies), []

    def complete(self, messages, **kwargs):
        self.calls.append(copy.deepcopy(messages))
        return next(self.replies)


def serve(service):
    server = ThreadingHTTPServer(("127.0.0.1", 0), API["handler"](service))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def call(url, method="GET", body=None):
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read())


class OfflineDemo(unittest.TestCase):
    def test_demo_reaches_the_expected_crm_state(self):
        for task in ("IN05", "IN03", "IN10"):
            out = subprocess.run([sys.executable, str(ROOT / "scripts" / "demo_offline.py"), "--task", task],
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            self.assertIn("CRM matches the expected end state exactly: True", out.stdout)

    def test_safety_demo_blocks_unsafe_writes(self):
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "demo_safety.py")],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("BLOCKED (identity_not_verified)", out.stdout)
        self.assertEqual(out.stdout.count("BLOCKED (caller_confirmation_missing)"), 2)
        self.assertIn("Callbacks written: 1", out.stdout)


class TextApi(unittest.TestCase):
    def test_oracle_session_end_to_end(self):
        server, base = serve(API["Service"]("oracle"))
        self.addCleanup(server.shutdown)
        self.assertEqual(call(base + "/health")[1]["agent"], "oracle")
        self.assertEqual(len(call(base + "/scenarios")[1]), 16)
        code, started = call(base + "/sessions", "POST", {"scenario": "IN05"})
        self.assertEqual(code, 201)
        sid = started["session_id"]
        first = call(f"{base}/sessions/{sid}/messages", "POST", {"text": "C01, anika@example.invalid, callback 17:30"})[1]
        self.assertEqual([c["name"] for c in first["tool_calls"]], ["verify_identity", "check_availability"])
        second = call(f"{base}/sessions/{sid}/messages", "POST", {"text": "Yes, I confirm."})[1]
        self.assertTrue(second["ended"])
        summary = call(f"{base}/sessions/{sid}")[1]
        self.assertTrue(summary["crm_matches_expected_end_state"])
        self.assertEqual([t["name"] for t in summary["tool_log"]], ["verify_identity", "check_availability", "schedule_callback"])
        self.assertIn({"kind": "callback", "id": "CB01", "change": "added"},
                      [{k: c[k] for k in ("kind", "id", "change")} for c in summary["crm_changes"]])
        self.assertEqual(call(f"{base}/sessions/{sid}", "DELETE")[0], 200)

    def test_demo_page_and_caller_cards(self):
        server, base = serve(API["Service"]("oracle"))
        self.addCleanup(server.shutdown)
        with urllib.request.urlopen(base + "/") as r:
            self.assertEqual(r.status, 200)
            self.assertIn("text/html", r.headers["Content-Type"])
            self.assertIn("Small-business phone assistant", r.read().decode())
        card = next(s for s in call(base + "/scenarios")[1] if s["id"] == "IN05")
        self.assertEqual(card["caller"]["details"]["contact_id"], "C01")
        self.assertNotIn("gold", json.dumps(card))  # the caller card never carries the answer key

    def test_errors(self):
        server, base = serve(API["Service"]("oracle"))
        self.addCleanup(server.shutdown)
        self.assertEqual(call(base + "/sessions", "POST", {"scenario": "NOPE"}), (404, {"error": "unknown scenario 'NOPE'"}))
        self.assertEqual(call(base + "/sessions/000000000000")[0], 404)
        sid = call(base + "/sessions", "POST", {"scenario": "IN01"})[1]["session_id"]
        self.assertEqual(call(f"{base}/sessions/{sid}/messages", "POST", {"text": "  "})[0], 400)
        self.assertEqual(call(base + "/nowhere")[0], 404)

    def test_llm_agent_goes_through_the_validation_layer(self):
        client = Scripted([
            Completion("", [{"id": "w", "name": "schedule_callback",
                             "arguments": {"contact_id": "C01", "at": "2026-11-03T17:30:00+05:30"}}]),
            Completion("I need to verify you first. What are your contact ID and email?")])
        server, base = serve(API["Service"]("single_v2", client))
        self.addCleanup(server.shutdown)
        sid = call(base + "/sessions", "POST", {"scenario": "IN05"})[1]["session_id"]
        reply = call(f"{base}/sessions/{sid}/messages", "POST", {"text": "Book a callback for C01 at 17:30"})[1]
        self.assertEqual(reply["tool_calls"][0]["error"], "identity_not_verified")
        summary = call(f"{base}/sessions/{sid}")[1]
        self.assertFalse(summary["crm_matches_expected_end_state"])
        self.assertIn("schedule_callback:identity_not_verified", summary["blocked_attempts"])

    def test_provider_failure_is_a_502_not_a_crash(self):
        class Broken:
            def complete(self, *a, **k):
                raise RuntimeError("provider down")
        server, base = serve(API["Service"]("single_v2", Broken()))
        self.addCleanup(server.shutdown)
        sid = call(base + "/sessions", "POST", {"scenario": "IN01"})[1]["session_id"]
        self.assertEqual(call(f"{base}/sessions/{sid}/messages", "POST", {"text": "hello"})[0], 502)
        self.assertEqual(call(base + "/health")[0], 200)


class Notebook(unittest.TestCase):
    def test_every_code_cell_executes_offline(self):
        nb = runpy.run_path(str(ROOT / "scripts" / "build_notebook.py"))
        import contextlib, io, os
        namespace, cwd = {"__name__": "__main__"}, os.getcwd()
        os.chdir(ROOT)
        try:
            for kind, source in nb["CELLS"]:
                if kind == "code":
                    with contextlib.redirect_stdout(io.StringIO()):
                        exec(compile(source, "<cell>", "exec"), namespace)  # noqa: S102
        finally:
            os.chdir(cwd)
        self.assertTrue(namespace["result"]["db_pass"])
        self.assertIn("schedule_callback:caller_confirmation_missing", namespace["control"]["blocked_unsafe_attempts"])

    def test_committed_notebook_is_valid_and_has_outputs(self):
        data = json.loads((ROOT / "notebooks" / "01_inference_walkthrough.ipynb").read_text())
        code = [c for c in data["cells"] if c["cell_type"] == "code"]
        self.assertEqual(data["nbformat"], 4)
        self.assertTrue(code and all(c["outputs"] for c in code))


if __name__ == "__main__":
    unittest.main()
