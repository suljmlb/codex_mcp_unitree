"""Loopback-only, read-only camera viewer. No commands or uploads from a browser."""

import base64
import json
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from vision import ROOT


def encode(data):
    return base64.b64encode(data).decode("ascii") if data else None


def state(feed, codex):
    status = feed.status
    try:
        frame = feed.capture()[1]
    except RuntimeError as error:
        frame, status = None, str(error)
    return dict(
        source=feed.source,
        count=feed.count,
        image=encode(frame),
        selected=encode(feed.selected),
        answer=feed.result,
        status=status,
        panel=feed.panel,
        codex=codex,
        menu=getattr(feed, "menu", False),
    )


def serve(feed, codex, browser):
    page = (ROOT / "preview.html").read_bytes()
    base = "/" + secrets.token_urlsafe(24) + "/"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get("Host") != host:
                self.send_error(403)
                return
            if self.path == base:
                body, mime = page, "text/html; charset=utf-8"
            elif self.path == base + "state":
                body, mime = json.dumps(state(feed, codex)).encode(), "application/json"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'",
            )
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    host = "127.0.0.1:" + str(server.server_port)
    url = "http://" + host + base
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("Preview", url, flush=True)
    if browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    return server, url
