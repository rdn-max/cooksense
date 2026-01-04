
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import time
from urllib.parse import urlparse

from engine import handle_message

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", "10000"))

BUILD_ID = "CookSense_Phase0_5_STABILIZE_V5"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

# In-memory sessions
SESSIONS = {}  # session_id -> {"turn": int, "memory": dict}

# Debug log (last 500)
DEBUG_LOG = []  # {ts, session_id, message, response}

# Simple in-memory analytics (best-effort; per instance)
METRICS = {
    "sessions_started": 0,
    "turns_total": 0,
    "recommend_turns": 0,
    "lead_questions_shown": 0,
    "leads_captured_phone": 0,
    "leads_captured_email": 0,
}
EVENTS = []  # last 500 events


def _read_json(handler: BaseHTTPRequestHandler):
    try:
        ln = int(handler.headers.get("content-length", "0") or "0")
    except Exception:
        ln = 0
    raw = handler.rfile.read(ln) if ln > 0 else b"{}"
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return {}


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, body, content_type="application/json; charset=utf-8"):
        b = body if isinstance(body, (bytes, bytearray)) else str(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _send_head(self, status, content_type="text/plain; charset=utf-8", content_length=0):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(content_length))
        self.end_headers()

    def do_HEAD(self):
        p = urlparse(self.path).path
        if p in ("/", "/index.html"):
            self._send_head(200, "text/html; charset=utf-8", 0)
            return
        if p in ("/healthz", "/api/healthz"):
            self._send_head(200, "text/plain; charset=utf-8", 0)
            return
        self._send_head(404, "text/plain; charset=utf-8", 0)

    def do_GET(self):
        p = urlparse(self.path).path

        if p in ("/healthz", "/api/healthz"):
            self._send(200, "ok", "text/plain; charset=utf-8")
            return

        if p == "/api/metrics":
            payload = {"ok": True, "build_id": BUILD_ID, "metrics": METRICS, "events_tail": EVENTS[-50:]}
            self._send(200, json.dumps(payload, ensure_ascii=False), "application/json; charset=utf-8")
            return
        if p == "/api/llm_test":
            # One-shot LLM connectivity test (never used by end-users)
            from interpreter import interpret_with_llm
            probe_text = (q.get("q") or "hello").strip()
            interp, trace = interpret_with_llm(probe_text, minimal_context={})
            body = {
                "ok": bool(interp),
                "interp": interp,
                "trace": trace,
            }
            self._send(200, json.dumps(body, ensure_ascii=False), "application/json; charset=utf-8")
            return



        if p == "/api/debug/export":
            self._send(200, json.dumps({"count": len(DEBUG_LOG), "items": DEBUG_LOG}, ensure_ascii=False), "application/json; charset=utf-8")
            return

        if p == "/" or p == "/index.html":
            fp = os.path.join(STATIC_DIR, "index.html")
            with open(fp, "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
            return

        if p.startswith("/static/"):
            rel = p.replace("/static/", "")
            fp = os.path.join(STATIC_DIR, rel)
            if not os.path.isfile(fp):
                self._send(404, "Not found", "text/plain; charset=utf-8")
                return
            ctype = "text/plain; charset=utf-8"
            if fp.endswith(".js"):
                ctype = "application/javascript; charset=utf-8"
            elif fp.endswith(".css"):
                ctype = "text/css; charset=utf-8"
            elif fp.endswith(".json"):
                ctype = "application/json; charset=utf-8"
            with open(fp, "rb") as f:
                self._send(200, f.read(), ctype)
            return

        self._send(404, "Not found", "text/plain; charset=utf-8")

    def do_POST(self):
        p = urlparse(self.path).path

        if p == "/api/event":
            payload = _read_json(self)
            ev = {
                "ts": int(time.time() * 1000),
                "type": payload.get("type") or "unknown",
                "session_id": payload.get("session_id"),
                "turn": payload.get("turn"),
                "meta": payload.get("meta") or {},
            }
            EVENTS.append(ev)
            if len(EVENTS) > 500:
                del EVENTS[:-500]
            self._send(200, json.dumps({"ok": True}, ensure_ascii=False), "application/json; charset=utf-8")
            return

        if p in ("/api/chat", "/api/recommend"):
            payload = _read_json(self)
            session_id = payload.get("session_id") or "default"
            message = (payload.get("message") or "").strip()
            debug = bool(payload.get("debug", True))

            if session_id not in SESSIONS:
                SESSIONS[session_id] = {"turn": 0, "memory": {}}
                METRICS["sessions_started"] += 1

            state = SESSIONS[session_id]

            try:
                out = handle_message(message, state, debug=debug)
            except Exception as e:
                # Never crash the server on request; return JSON error instead
                import traceback as _tb
                err = {
                    'ok': False,
                    'error': 'server_exception',
                    'type': type(e).__name__,
                    'message': str(e),
                    'traceback': _tb.format_exc().splitlines()[-20:],
                }
                self._send(500, json.dumps(err, ensure_ascii=False), 'application/json; charset=utf-8')
                return

            # Debug log tail
            DEBUG_LOG.append({
                "ts": int(time.time() * 1000),
                "session_id": session_id,
                "message": message,
                "response": out,
            })
            if len(DEBUG_LOG) > 500:
                del DEBUG_LOG[:-500]

            # Analytics (best-effort)
            try:
                METRICS["turns_total"] += 1
                if out.get("route") == "recommend":
                    METRICS["recommend_turns"] += 1
                fu = (out.get("follow_up_question") or "").lower()
                if "share your number" in fu or "whatsapp" in fu:
                    METRICS["lead_questions_shown"] += 1

                mem = state.get("memory") or {}
                if mem.get("lead_phone") and not mem.get("_analytics_phone_counted"):
                    METRICS["leads_captured_phone"] += 1
                    mem["_analytics_phone_counted"] = True
                if mem.get("lead_email") and not mem.get("_analytics_email_counted"):
                    METRICS["leads_captured_email"] += 1
                    mem["_analytics_email_counted"] = True
            except Exception:
                pass

            self._send(200, json.dumps(out, ensure_ascii=False), "application/json; charset=utf-8")
            return

        if p == "/api/debug/clear":
            DEBUG_LOG.clear()
            self._send(200, json.dumps({"ok": True}, ensure_ascii=False), "application/json; charset=utf-8")
            return

        self._send(404, json.dumps({"error": "not found"}), "application/json; charset=utf-8")


def run():
    print(f"CookSense running at http://{HOST}:{PORT} (build_id={BUILD_ID})")
    server = HTTPServer((HOST, PORT), Handler)
    server.serve_forever()


if __name__ == "__main__":
    run()