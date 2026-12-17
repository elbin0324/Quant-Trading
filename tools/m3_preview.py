"""Local review of the verified Model 3 dashboard and optional Model 2 archive."""

import argparse
import gzip
import hashlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1] / "artifacts"


def report_handler(folder=ROOT):
    pages = {}
    for version in (3, 2):
        base = folder / f"model{version}"
        if version == 2 and not (base / "report.html").exists():
            continue
        raw = (base / "report.html").read_bytes()
        if (
            hashlib.sha256(raw).hexdigest()
            != json.loads((base / "sha256.json").read_text())["report.html"]
        ):
            raise ValueError("Invalid dashboard digest")
        pages[version] = (raw, gzip.compress(raw, compresslevel=5, mtime=0))

    class Review(BaseHTTPRequestHandler):
        def do_GET(self):
            self.serve(True)

        def do_HEAD(self):
            self.serve(False)

        def serve(self, body):
            path = urlsplit(self.path).path
            if path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            version = 2 if path in ("/model2", "/model2/", "/model2/download") else 3
            if version not in pages or (
                version == 3
                and path
                not in (
                    "/",
                    "/model3",
                    "/model3/",
                    "/download",
                    "/index.html",
                    "/report.html",
                    "/model3/download",
                )
            ):
                self.send_error(404)
                return
            zipped = "gzip" in {
                s.strip() for s in self.headers.get("Accept-Encoding", "").lower().split(",")
            }
            page = pages[version][int(zipped)]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.send_header("Cache-Control", "private, no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Vary", "Accept-Encoding")
            if path.endswith("/download"):
                self.send_header(
                    "Content-Disposition", f'attachment; filename="Model-{version}.html"'
                )
            if zipped:
                self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            if body:
                self.wfile.write(page)

    return Review


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--host", default="127.0.0.1")
    cli.add_argument("--port", type=int, default=3000)
    args = cli.parse_args()
    with ThreadingHTTPServer((args.host, args.port), report_handler()) as server:
        server.serve_forever()
