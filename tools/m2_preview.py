"""Serve the verified Model 2 report only. No file browsing or broker access."""

import argparse
import gzip
import hashlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1] / "artifacts" / "model2"


def report_handler(folder=ROOT):
    page = (folder / "report.html").read_bytes()
    digest = hashlib.sha256(page).hexdigest()
    if digest != json.loads((folder / "sha256.json").read_text())["report.html"]:
        raise ValueError("Dashboard does not match its release manifest")
    compressed = gzip.compress(page, compresslevel=5, mtime=0)

    class Report(BaseHTTPRequestHandler):
        def do_GET(self):
            self.serve(True)

        def do_HEAD(self):
            self.serve(False)

        def serve(self, include_body):
            path = urlsplit(self.path).path
            if path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if path not in ("/", "/index.html", "/report.html", "/download"):
                self.send_error(404)
                return
            encodings = self.headers.get("Accept-Encoding", "").lower().split(",")
            zipped = any(part.strip() == "gzip" for part in encodings)
            data = compressed if zipped else page
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Vary", "Accept-Encoding")
            if path == "/download":
                self.send_header("Content-Disposition", 'attachment; filename="Model-2.html"')
            if zipped:
                self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            if include_body:
                self.wfile.write(data)

    return Report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3000)
    args = parser.parse_args()
    with ThreadingHTTPServer((args.host, args.port), report_handler()) as server:
        server.serve_forever()
