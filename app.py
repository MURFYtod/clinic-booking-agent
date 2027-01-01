"""Web server. Run locally with: flask --app app run"""
import logging
import os
import threading
import time
from collections import defaultdict, deque

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

from agent import Agent
from store import Store
from understand import Reader

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


class Limit:
    """Requests allowed per visitor in a time window."""
    def __init__(self, most: int, seconds: int):
        self.most, self.seconds, self.seen, self.lock = most, seconds, defaultdict(deque), threading.Lock()

    def ok(self, who: str) -> bool:
        now = time.monotonic()
        with self.lock:
            if len(self.seen) > 5000:
                self.seen = defaultdict(deque, {k: v for k, v in self.seen.items() if v and v[-1] > now - self.seconds})
            hits = self.seen[who]
            while hits and hits[0] <= now - self.seconds:
                hits.popleft()
            if len(hits) >= self.most:
                return False
            hits.append(now)
            return True


def create_app(store: Store | None = None, reader: Reader | None = None) -> Flask:
    app = Flask(__name__, static_folder="static")
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=int(os.getenv("PROXY_HOPS", "1")))
    agent = Agent(store or Store(), reader or Reader())
    chats, starts = Limit(40, 60), Limit(20, 600)

    def busy():
        return jsonify(error="Too many messages. Please wait a minute."), 429

    @app.get("/")
    def home():
        return send_from_directory("static", "index.html")

    @app.get("/healthz")
    def health():
        return jsonify(ok=True, ai=bool(agent.reader.key))

    @app.post("/api/start")
    def start():
        return jsonify(agent.start()) if starts.ok(request.remote_addr or "") else busy()

    @app.post("/api/message")
    def message():
        if not chats.ok(request.remote_addr or ""):
            return busy()
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify(error="Send JSON."), 400
        text, slot = body.get("text", ""), body.get("slot")
        if not isinstance(text, str) or not (slot is None or isinstance(slot, dict)) or not (text.strip() or slot):
            return jsonify(error="Please type a message."), 400
        view = agent.message(str(body.get("session", ""))[:60], text.strip()[:500], slot)
        return jsonify(view) if view else (jsonify(error="This chat has ended."), 404)

    @app.after_request
    def secure(response):
        response.headers.update({"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
