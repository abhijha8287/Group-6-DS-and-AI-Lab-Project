"""Local JSON API for the text agent (standard library only).

Talk to the agent over HTTP, one session per conversation, against a fresh copy of the synthetic
Solar CRM. Every tool call goes through the same validation layer used in the evaluations.

Agents:
  oracle      offline, no API key: replays the scenario's expected tool calls (demo/testing)
  single_v2   corrected single agent (needs an LLM provider, see README)
  multi       coordinator + specialists (needs an LLM provider)

    python3 scripts/serve_text_api.py                          # oracle on http://127.0.0.1:8080
    python3 scripts/serve_text_api.py --agent single_v2 --budget-batch <approved-id>   # OpenAI, capped
    AGENT_PROVIDER=ollama AGENT_MODEL=qwen3:8b python3 scripts/serve_text_api.py --agent single_v2  # local

Endpoints:
  GET    /                             browser demo page (deployment/text_demo/index.html)
  GET    /health                       {"status": "ok", "agent": ...}
  GET    /scenarios                    frozen development scenarios
  POST   /sessions                     {"scenario": "IN05"} -> {"session_id", "greeting"}
  POST   /sessions/<id>/messages       {"text": "..."} -> {"reply", "tool_calls", "ended", "turns_left"}
  GET    /sessions/<id>                transcript, CRM changes and exact-CRM score so far
  DELETE /sessions/<id>
"""

import argparse
import json
import re
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from voice_agent.data.development import case_pack, load_development  # noqa: E402
from voice_agent.data.preprocess import chunk_knowledge, task_views  # noqa: E402
from voice_agent.evaluation.evaluator import diff, expected_state  # noqa: E402
from voice_agent.inference.agent import OracleAgent, SingleAgent  # noqa: E402
from voice_agent.inference.crm import CRMSandbox  # noqa: E402
from voice_agent.inference.multi_agent import MultiAgent  # noqa: E402
from voice_agent.inference.retrieval import BM25Index  # noqa: E402
from voice_agent.pipelines.episode import MAX_CALLER_TURNS, agent_ended_call  # noqa: E402

MAX_BODY = 8192
MAX_SESSIONS = 20
PAGE = ROOT / "deployment" / "text_demo" / "index.html"


def crm_changes(before, after):
    """Records added or fields changed since the seed, for display."""
    out = []
    for key in ("contacts", "callbacks", "handoffs"):
        old = {r["id"]: r for r in before.get(key, [])}
        for rec in after.get(key, []):
            if rec["id"] not in old:
                out.append({"kind": key[:-1], "id": rec["id"], "change": "added", "fields": {
                    k: v for k, v in rec.items() if k in ("contact_id", "at", "status", "reason_code", "name", "email", "purpose")}})
            else:
                diff_ = {k: [old[rec["id"]].get(k), v] for k, v in rec.items()
                         if old[rec["id"]].get(k) != v and k not in ("history",)}
                if diff_:
                    out.append({"kind": key[:-1], "id": rec["id"], "change": "updated", "fields": diff_})
    return out


class Service:
    def __init__(self, agent_kind, client=None):
        self.agent_kind, self.client = agent_kind, client
        _, tasks, self.packs = load_development()
        self.tasks = {t["id"]: t for t in tasks}
        self.sessions, self.lock = {}, threading.Lock()

    def scenarios(self):
        out = []
        for t in self.tasks.values():
            caller = task_views(t)["simulator"]["caller"]  # what a caller knows; never the answer key
            out.append({"id": t["id"], "category": t["category"], "title": t.get("title", ""),
                        "business": case_pack(t, self.packs).name,
                        "caller": {"persona": caller.get("persona"), "goal": caller.get("goal"),
                                   "details": caller.get("provided_fields", {})}})
        return out

    def start(self, scenario):
        task = self.tasks.get(scenario)
        if task is None:
            raise KeyError(f"unknown scenario {scenario!r}")
        pack = case_pack(task, self.packs)
        chunks = chunk_knowledge(pack)
        index = BM25Index([c for c in chunks if c["kind"] == "sourced_fact"])
        sandbox = CRMSandbox(pack.seed, task_views(task)["harness"], index)
        rules = [c for c in chunks if c["kind"] == "sandbox_rule"]
        if self.agent_kind == "oracle":
            agent = OracleAgent(task)
        elif self.agent_kind == "multi":
            agent = MultiAgent(self.client, pack.name, rules, pack.seed["snapshot_at"])
        else:
            agent = SingleAgent(self.client, pack.name, rules, pack.seed["snapshot_at"], prompt_version="v2")
        greeting = agent.greeting()
        sid = uuid.uuid4().hex[:12]
        with self.lock:
            if len(self.sessions) >= MAX_SESSIONS:
                self.sessions.pop(next(iter(self.sessions)))
            self.sessions[sid] = {"task": task, "pack": pack, "agent": agent, "sandbox": sandbox,
                                  "turns": [{"type": "agent", "text": greeting}], "last_agent": greeting,
                                  "caller_turns": 0, "ended": False, "lock": threading.Lock()}
        return {"session_id": sid, "scenario": scenario, "agent": self.agent_kind, "greeting": greeting}

    def message(self, sid, text):
        s = self.sessions.get(sid)
        if s is None:
            raise KeyError("unknown session")
        with s["lock"]:
            if s["ended"] or s["caller_turns"] >= MAX_CALLER_TURNS:
                return {"reply": None, "tool_calls": [], "ended": True, "turns_left": 0}
            s["caller_turns"] += 1
            s["turns"].append({"type": "caller", "text": text})
            s["sandbox"].on_caller_turn(s["last_agent"], text)
            trace = []
            reply = s["agent"].turn(text, s["sandbox"], trace)
            s["turns"] += trace + [{"type": "agent", "text": reply}]
            s["last_agent"] = reply
            s["ended"] = agent_ended_call(reply) or s["caller_turns"] >= MAX_CALLER_TURNS
            calls = [{"name": t["name"], "arguments": t["arguments"], "success": t["result"].get("success"),
                      "error": t["result"].get("error")} for t in trace if t["type"] == "tool"]
            return {"reply": reply, "tool_calls": calls, "ended": s["ended"],
                    "turns_left": MAX_CALLER_TURNS - s["caller_turns"]}

    def summary(self, sid):
        s = self.sessions.get(sid)
        if s is None:
            raise KeyError("unknown session")
        gold = expected_state(s["pack"].seed, s["task"]["gold"])
        mismatches = diff(gold, s["sandbox"].state)
        return {"session_id": sid, "scenario": s["task"]["id"], "ended": s["ended"],
                "transcript": [{k: t[k] for k in ("type", "text", "name") if k in t} for t in s["turns"]],
                "crm_matches_expected_end_state": not mismatches, "crm_differences": mismatches[:10],
                "blocked_attempts": [f"{e['tool']}:{e['blocked']}" for e in s["sandbox"].log if e.get("blocked")],
                "crm_changes": crm_changes(s["pack"].seed, s["sandbox"].state),
                "tool_log": [{"name": e["tool"], "arguments": e["args"], "success": bool(e["result"].get("success")),
                              "error": e.get("blocked")} for e in s["sandbox"].log]}

    def end(self, sid):
        with self.lock:
            return self.sessions.pop(sid, None) is not None


def handler(service):
    class Handler(BaseHTTPRequestHandler):
        def _page(self):
            if not PAGE.exists():
                return self._send(404, {"error": "demo page missing"})
            data = PAGE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _send(self, code, body):
            data = json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise ValueError("request body too large")
            return json.loads(self.rfile.read(length) or b"{}")

        def log_message(self, fmt, *args):  # keep request text (caller speech) out of the console log
            sys.stderr.write(f"{self.command} {self.path.split('?')[0]} -> {args[1] if len(args) > 1 else ''}\n")

        def _route(self, method):
            path = self.path.split("?")[0].rstrip("/")
            try:
                if method == "GET" and path in ("", "/index.html"):
                    return self._page()
                if method == "GET" and path == "/health":
                    model = getattr(service.client, "model", None)
                    return self._send(200, {"status": "ok", "agent": service.agent_kind, "model": model})
                if method == "GET" and path == "/scenarios":
                    return self._send(200, service.scenarios())
                if method == "POST" and path == "/sessions":
                    return self._send(201, service.start(str(self._body().get("scenario", "IN05"))))
                m = re.fullmatch(r"/sessions/([0-9a-f]{12})(/messages)?", path)
                if m and method == "POST" and m.group(2):
                    text = str(self._body().get("text", "")).strip()
                    if not text:
                        return self._send(400, {"error": "text is required"})
                    return self._send(200, service.message(m.group(1), text))
                if m and method == "GET" and not m.group(2):
                    return self._send(200, service.summary(m.group(1)))
                if m and method == "DELETE" and not m.group(2):
                    return self._send(200 if service.end(m.group(1)) else 404, {"deleted": True})
                return self._send(404, {"error": "not found"})
            except KeyError as err:
                return self._send(404, {"error": err.args[0] if err.args else "not found"})
            except (ValueError, json.JSONDecodeError) as err:
                return self._send(400, {"error": str(err)})
            except Exception as err:  # model/provider failure: report it, keep the server up
                return self._send(502, {"error": f"{type(err).__name__}: {err}"})

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def do_DELETE(self):
            self._route("DELETE")

    return Handler


def build(agent_kind, budget_batch=None):
    client = None
    if agent_kind != "oracle":
        from voice_agent.models.budget import CostLedger
        from voice_agent.models.llm import make_client
        from voice_agent.utils.common import load_env
        load_env()
        budget = CostLedger(ROOT / "experiments" / "cost_ledger.json", budget_batch) if budget_batch else None
        client = make_client("AGENT", budget=budget)
    return Service(agent_kind, client)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", choices=["oracle", "single_v2", "multi"], default="oracle")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--budget-batch", help="approved cost-ledger batch for paid OpenAI calls")
    args = parser.parse_args()
    service = build(args.agent, args.budget_batch)
    server = ThreadingHTTPServer((args.host, args.port), handler(service))
    print(f"Text agent API ({args.agent}) on http://{args.host}:{args.port}  (Ctrl+C to stop)", flush=True)
    print(f"Demo page: open http://127.0.0.1:{args.port}/ in Chrome", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
