"""Staff CLI (scripts/staff_cases.py) on a temporary case store (offline)."""

import contextlib
import importlib.util
import io
import json
import socket
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.cases.store import CaseStore  # noqa: E402

spec = importlib.util.spec_from_file_location("staff_cases", ROOT / "scripts/staff_cases.py")
staff_cases = importlib.util.module_from_spec(spec)
spec.loader.exec_module(staff_cases)

NOW = "2026-11-02T11:00:00+05:30"
REASON = "bill_in_other_name_documents"


class StaffCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "cases.sqlite"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = staff_cases.main(["--db", str(self.db), *argv])
        return code, out.getvalue(), err.getvalue()

    def make_case(self):
        store = CaseStore.open(self.db)
        case_id = store.create_case("C13", REASON, NOW)
        store.begin_session("R01-S1", "C13", NOW)
        store.confirm_facts(case_id, {"bill_holder_relationship": "spouse", "property_owner": "joint",
                                      "application_type": "net_metering"}, "R01-S1", NOW)
        store.create_handoff(case_id, REASON, NOW, session_id="R01-S1", seed_context={"location": "Pune"})
        store.end_session("R01-S1", "dropped", NOW)
        store.close()

    def test_list_show_resolve(self):
        self.assertEqual(self.run_cli("list")[0], 2)  # no store yet
        code, out, _ = self.run_cli("init")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.run_cli("init")[0], 2)  # never overwrites
        self.make_case()
        code, out, _ = self.run_cli("list", "--status", "pending")
        self.assertEqual(code, 0)
        self.assertIn("H00", out)
        self.assertIn("H01   K01    C13", out)

        code, out, _ = self.run_cli("show", "H01")
        self.assertEqual(code, 0)
        confirmed, seed = out.split("NOT re-confirmed")
        self.assertIn("bill_holder_relationship = spouse", confirmed)
        self.assertIn("location = Pune", seed)
        self.assertIn("Resume step: handoff_pending", out)
        self.assertIn("R01-S1:", out)
        version = int(out.split(" v", 1)[1].split(",")[0])

        decision = ["--staff", "ST01", "--text", "Bring these documents to the visit.", "--document",
                    "Latest electricity bill (spouse's name)", "--document", "Spouse's signed consent letter",
                    "--callback-recommended", "--now", "2026-11-02T15:00:00+05:30"]
        code, _, err = self.run_cli("resolve", "H01", "--expected-version", str(version - 1), *decision)
        self.assertEqual((code, err.split()[1]), (1, "version_conflict"))
        code, out, _ = self.run_cli("resolve", "H01", "--expected-version", str(version), *decision)
        self.assertEqual((code, out.strip()), (0, "Resolved H01 by ST01."))
        code, _, err = self.run_cli("resolve", "H01", *decision)
        self.assertEqual((code, err.strip()), (1, "error: handoff_already_resolved"))

        code, out, _ = self.run_cli("show", "H01")
        self.assertIn("Decision by ST01 at 2026-11-02T15:00:00+05:30", out)
        self.assertIn("  - Spouse's signed consent letter", out)
        self.assertIn("Resume step: decision_ready", out)
        self.assertNotIn("H01", self.run_cli("list", "--status", "pending")[1])
        self.assertEqual(self.run_cli("show", "H09")[2].strip(), "error: unknown_handoff")

    def test_staff_page_loopback_json_only(self):
        self.run_cli("init")
        self.make_case()
        spec = importlib.util.spec_from_file_location("serve_staff", ROOT / "scripts/serve_staff.py")
        serve_staff = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(serve_staff)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        server = serve_staff.ThreadingHTTPServer(("127.0.0.1", port), serve_staff.handler(self.db, port))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{port}"

        def post(body, origin=base, kind="application/json"):
            req = urllib.request.Request(base + "/handoff/H01/resolve", data=json.dumps(body).encode(),
                                         headers={"Origin": origin, "Content-Type": kind}, method="POST")
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status
            except urllib.error.HTTPError as err:
                return err.code
        try:
            with urllib.request.urlopen(base + "/handoff/H01") as r:
                page = r.read().decode()
            self.assertIn("Caller-confirmed facts", page)
            self.assertIn("<form", page)
            decision = {"staff_id": "ST01", "text": "Bring the bill.", "documents": ["Latest bill"]}
            self.assertEqual(post(decision, origin="http://evil.example"), 403)
            self.assertEqual(post(decision, kind="text/plain"), 403)
            self.assertEqual(post(decision), 200)
            self.assertEqual(post(decision), 409)
            req = urllib.request.Request(base + "/", headers={"Host": "localhost"})
            with self.assertRaises(urllib.error.HTTPError) as err:
                urllib.request.urlopen(req)
            self.assertEqual(err.exception.code, 403)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
