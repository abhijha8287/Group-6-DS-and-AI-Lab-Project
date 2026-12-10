"""Loopback-only staff page for the resumable-enquiry case store (standard library, offline).

    python3 scripts/serve_staff.py [--db data/cases/solar.sqlite] [--port 8790]

GET /            handoff queue
GET /handoff/H01 case page (same content as ``staff_cases.py show``) with a decision form
POST /handoff/H01/resolve  JSON {staff_id, text, documents: [..], callback_recommended, expected_version}

Requests must use the exact host 127.0.0.1:<port>; POSTs must be same-origin JSON (as scripts/serve_voice.py).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from staff_cases import DEFAULT_DB, render_list, render_show  # noqa: E402
from voice_agent.cases.store import CaseStore, CaseStoreError  # noqa: E402
from voice_agent.utils.common import BUSINESS_TZ  # noqa: E402

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>{title}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem}}
pre{{background:#f4f4f4;padding:1rem;overflow-x:auto}}label{{display:block;margin:.5rem 0}}
input[type=text],textarea{{width:100%}}</style></head><body>{body}</body></html>"""
FORM = """<h2>Record decision</h2><form id="f">
<label>Staff ID <input type="text" name="staff_id" required></label>
<label>Decision (as told to the caller) <textarea name="text" rows="3" required></textarea></label>
<label>Required documents, one per line <textarea name="documents" rows="4"></textarea></label>
<label><input type="checkbox" name="callback_recommended"> Callback recommended</label>
<button>Resolve</button> <span id="msg"></span></form>
<script>
document.getElementById('f').onsubmit = async (e) => {{
  e.preventDefault(); const f = e.target;
  const body = {{staff_id: f.staff_id.value, text: f.text.value, expected_version: {version},
    documents: f.documents.value.split('\\n').map(s => s.trim()).filter(Boolean),
    callback_recommended: f.callback_recommended.checked}};
  const r = await fetch('{action}', {{method: 'POST', headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify(body)}});
  const j = await r.json();
  if (r.ok) location.reload(); else document.getElementById('msg').textContent = j.error;
}};
</script>"""
HANDOFF_PATH = re.compile(r"^/handoff/(H\d+)(/resolve)?$")


def handler(db: Path, port: int):
    origin = f"http://127.0.0.1:{port}"

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body: str, kind="text/html; charset=utf-8"):
            data = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            for k, v in {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                         "Referrer-Policy": "no-referrer"}.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj), "application/json; charset=utf-8")

        def log_message(self, fmt, *args):  # keep case content out of the console log
            pass

        def _host_ok(self):
            if self.headers.get("Host") != f"127.0.0.1:{port}":
                self._send(403, "Use the exact loopback URL", "text/plain")
                return False
            return True

        def do_GET(self):
            if not self._host_ok():
                return
            store = CaseStore.open(db)
            try:
                if self.path == "/":
                    rows = store.list_handoffs()
                    links = "".join(f'<li><a href="/handoff/{r["id"]}">{r["id"]}</a> {html.escape(r["status"])} '
                                    f'{html.escape(r["reason_code"])} ({html.escape(r["contact_id"])})</li>'
                                    for r in rows)
                    body = f"<h1>Handoff queue</h1><ul>{links}</ul><pre>{html.escape(render_list(store))}</pre>"
                    return self._send(200, PAGE.format(title="Handoff queue", body=body))
                m = HANDOFF_PATH.match(self.path)
                if m and not m.group(2):
                    h = store.get_handoff(m.group(1))
                    if h is None:
                        return self._send(404, "Unknown handoff", "text/plain")
                    body = f'<p><a href="/">Queue</a></p><pre>{html.escape(render_show(store, h["id"]))}</pre>'
                    if h["status"] == "pending":
                        body += FORM.format(version=int(h["case_version"]), action=f"/handoff/{h['id']}/resolve")
                    return self._send(200, PAGE.format(title=f"Handoff {h['id']}", body=body))
                self._send(404, "Not found", "text/plain")
            finally:
                store.close()

        def do_POST(self):
            if not self._host_ok():
                return
            m = HANDOFF_PATH.match(self.path)
            if not m or not m.group(2):
                return self._json(404, {"error": "not_found"})
            if self.headers.get("Origin") != origin or \
                    self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                return self._json(403, {"error": "same_origin_json_required"})
            length = int(self.headers.get("Content-Length") or 0)
            if length > 8192:
                return self._json(413, {"error": "too_large"})
            try:
                body = json.loads(self.rfile.read(length) or b"null")
                assert isinstance(body, dict)
            except (ValueError, AssertionError):
                return self._json(400, {"error": "expected_json_object"})
            version = body.get("expected_version")
            decision = {"text": body.get("text"), "documents": body.get("documents", []),
                        "callback_recommended": body.get("callback_recommended") is True}
            store = CaseStore.open(db)
            try:
                store.resolve_handoff(m.group(1), str(body.get("staff_id") or ""), decision,
                                      version if isinstance(version, int) else None, datetime.now(BUSINESS_TZ).replace(microsecond=0))
            except CaseStoreError as err:
                return self._json(409 if err.code in ("handoff_already_resolved", "version_conflict") else 400,
                                  {"error": err.code})
            finally:
                store.close()
            self._json(200, {"resolved": m.group(1)})

    return Handler


def main():
    parser = argparse.ArgumentParser(description="Loopback staff page for the case store")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--port", type=int, default=8790)
    args = parser.parse_args()
    if not args.db.exists():
        sys.exit(f"No case store at {args.db}; run: python3 scripts/staff_cases.py init")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(args.db, args.port))
    print(f"Staff page on http://127.0.0.1:{args.port}/ (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
