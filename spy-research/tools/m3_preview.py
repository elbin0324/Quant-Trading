"""Local review of the verified futures dashboards."""

import argparse
import gzip
import hashlib
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1] / "artifacts"


def report_handler(folder=ROOT, current=3):
    pages = {}
    if current in ("6c", 6, 7, 8, 9, 12, 13, 14, 15, 17, 18, 19, 20, 26):
        versions = [26, 20, 19, 18, 17, 15, 14, 13, 12, 9, 8, 7, "6c", 6, 5, 4, 3, 2]
        versions = versions[versions.index(current) :]
    else:
        versions = range(current, 1, -1)
    for version in versions:
        base = folder / f"model{version}"
        if version != current and not (base / "report.html").exists():
            continue
        raw = (base / "report.html").read_bytes()
        if (
            hashlib.sha256(raw).hexdigest()
            != json.loads((base / "sha256.json").read_text())["report.html"]
        ):
            raise ValueError("Invalid dashboard digest")
        pages[version] = (raw, gzip.compress(raw, compresslevel=5, mtime=0))

    if 7 in pages:
        base = folder / "model7"
        file = base / "x-review.html"
        if file.is_file():
            raw = file.read_bytes()
            if (
                hashlib.sha256(raw).hexdigest()
                != json.loads((base / "sha256.json").read_text())[file.name]
            ):
                raise ValueError("Invalid case study digest")
            pages["7/x"] = (raw, gzip.compress(raw, compresslevel=5, mtime=0))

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
            version = current if path in ("/", "/download", "/index.html", "/report.html") else None
            for v in pages:
                if path in (f"/model{v}", f"/model{v}/", f"/model{v}/download"):
                    version = v
                    break
            if version not in pages:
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
                    "Content-Disposition",
                    f'attachment; filename="Model-{str(version).replace("/", "-")}.html"',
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
    default = next(
        (
            v
            for v in (26, 20, 19, 18, 17, 15, 14, 13, 12, 9, 8, 7, "6c", 6, 5, 4)
            if (ROOT / f"model{v}" / "report.html").is_file()
        ),
        3,
    )
    cli.add_argument(
        "--current",
        type=lambda v: v if v == "6c" else int(v),
        choices=(3, 4, 5, 6, "6c", 7, 8, 9, 12, 13, 14, 15, 17, 18, 19, 20, 26),
        default=default,
    )
    args = cli.parse_args()
    with ThreadingHTTPServer(
        (args.host, args.port), report_handler(current=args.current)
    ) as server:
        server.serve_forever()
