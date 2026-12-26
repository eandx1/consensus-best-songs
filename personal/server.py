"""Zero-dependency local HTTP server and JSON API for the personal listening & ranking app.

Usage:
    uv run --directory python python ../personal/server.py --year 2026 --port 8765
"""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import sys
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse
import webbrowser

PERSONAL_DIR = Path(__file__).resolve().parent
REPO_ROOT = PERSONAL_DIR.parent
PYTHON_SRC = REPO_ROOT / "python" / "src"
SITE_DIR = REPO_ROOT / "site"
STATIC_DIR = PERSONAL_DIR / "static"

for p in (str(PERSONAL_DIR), str(PYTHON_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from db import PersonalStore  # noqa: E402


def create_app_server(
    *,
    year: int = 2026,
    host: str = "127.0.0.1",
    port: int = 8765,
    data_json_path: Path | None = None,
    db_path: Path | None = None,
) -> tuple[ThreadingHTTPServer, PersonalStore]:
    """Instantiate `PersonalStore` and return a configured `(httpd, store)` pair."""
    resolved_data = data_json_path or (SITE_DIR / "data" / str(year) / "data.json")
    resolved_db = db_path or (PERSONAL_DIR / "data" / f"{year}.sqlite")

    store = PersonalStore(year=year, data_json_path=resolved_data, db_path=resolved_db)
    lock = threading.Lock()

    class PersonalRequestHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, payload: Any, *, download_name: str | None = None) -> None:
            raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            if download_name:
                self.send_header(
                    "Content-Disposition", f'attachment; filename="{download_name}"'
                )
            self.end_headers()
            self.wfile.write(raw)

        def _send_text(
            self,
            status: int,
            body: str,
            content_type: str,
            *,
            download_name: str | None = None,
        ) -> None:
            raw = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            if download_name:
                self.send_header(
                    "Content-Disposition", f'attachment; filename="{download_name}"'
                )
            self.end_headers()
            self.wfile.write(raw)

        def _serve_file(self, base_dir: Path, rel_name: str) -> None:
            candidate = (base_dir / rel_name).resolve()
            if not str(candidate).startswith(str(base_dir.resolve())) or not candidate.is_file():
                self._send_json(404, {"error": "Not found"})
                return
            mime, _ = mimetypes.guess_type(str(candidate))
            if candidate.suffix == ".woff2":
                mime = "font/woff2"
            data = candidate.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Expected JSON object body")
            return data

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            try:
                if path in ("/", "/index.html"):
                    self._serve_file(STATIC_DIR, "index.html")
                    return
                if path == "/favicon.svg":
                    self._serve_file(SITE_DIR, "favicon.svg")
                    return
                if path.startswith("/static/"):
                    self._serve_file(STATIC_DIR, path.removeprefix("/static/"))
                    return
                if path.startswith("/fonts/"):
                    self._serve_file(SITE_DIR / "fonts", path.removeprefix("/fonts/"))
                    return

                if path == "/api/catalog":
                    raw_curve = (qs.get("curve") or [None])[0]
                    curve = (
                        int(float(raw_curve))
                        if raw_curve is not None and raw_curve != ""
                        else None
                    )
                    with lock:
                        payload = store.get_catalog_state(curve_position=curve)
                    self._send_json(200, payload)
                    return

                if path == "/api/next-pair":
                    inc_liked = (qs.get("include_liked") or ["0"])[0] in ("1", "true")
                    raw_target = (qs.get("target") or ["25"])[0]
                    target: int | str = (
                        int(raw_target) if raw_target.isdigit() else raw_target
                    )
                    with lock:
                        payload = store.get_next_comparison(
                            include_liked=inc_liked, target=target
                        )
                    self._send_json(200, payload)
                    return

                if path == "/api/rankings":
                    inc_liked = (qs.get("include_liked") or ["0"])[0] in ("1", "true")
                    with lock:
                        payload = store.get_rankings_view(include_liked=inc_liked)
                    self._send_json(200, payload)
                    return

                if path == "/api/export/backup":
                    with lock:
                        payload = store.export_backup_json(save_snapshot=True)
                    self._send_json(
                        200,
                        payload,
                        download_name=f"personal-songs-{store.year}-backup.json",
                    )
                    return

                if path == "/api/export/csv":
                    inc_liked = (qs.get("include_liked") or ["0"])[0] in ("1", "true")
                    raw_limit = (qs.get("limit") or [""])[0]
                    limit = int(raw_limit) if raw_limit.isdigit() else None
                    with lock:
                        csv_text = store.export_csv(include_liked=inc_liked, limit=limit)
                    suffix = f"top-{limit}" if limit else "all"
                    self._send_text(
                        200,
                        csv_text,
                        "text/csv; charset=utf-8",
                        download_name=f"my-best-songs-{store.year}-{suffix}.csv",
                    )
                    return

                if path == "/api/export/markdown":
                    inc_liked = (qs.get("include_liked") or ["0"])[0] in ("1", "true")
                    raw_limit = (qs.get("limit") or [""])[0]
                    limit = int(raw_limit) if raw_limit.isdigit() else None
                    with lock:
                        md_text = store.export_markdown(include_liked=inc_liked, limit=limit)
                    suffix = f"top-{limit}" if limit else "all"
                    self._send_text(
                        200,
                        md_text,
                        "text/markdown; charset=utf-8",
                        download_name=f"my-best-songs-{store.year}-{suffix}.md",
                    )
                    return

                self._send_json(404, {"error": f"Unknown endpoint: {path}"})
            except Exception as exc:  # noqa: BLE001
                self._send_json(400, {"error": str(exc)})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            try:
                body = self._read_json_body()

                if path == "/api/track":
                    song_id = str(body.get("song_id") or "")
                    kwargs: dict[str, Any] = {}
                    if "bucket" in body:
                        kwargs["bucket"] = body["bucket"]
                    if "revisit" in body:
                        kwargs["revisit"] = bool(body["revisit"])
                    if "start_sec" in body:
                        kwargs["start_sec"] = body["start_sec"]
                    if "pinned_rank" in body:
                        kwargs["pinned_rank"] = body["pinned_rank"]
                    if "notes" in body:
                        kwargs["notes"] = str(body["notes"] or "")
                    if "increment_listen" in body:
                        kwargs["increment_listen"] = bool(body["increment_listen"])

                    with lock:
                        updated = store.update_track(song_id, **kwargs)
                    self._send_json(200, {"track": updated})
                    return

                if path == "/api/compare":
                    song_a = str(body.get("song_a_id") or "")
                    song_b = str(body.get("song_b_id") or "")
                    outcome = str(body.get("outcome") or "")
                    sprint_id = body.get("sprint_id")
                    inc_liked = bool(body.get("include_liked", False))
                    raw_target = body.get("target", 25)
                    target: int | str = (
                        int(raw_target) if str(raw_target).isdigit() else str(raw_target)
                    )

                    with lock:
                        comp_id = store.record_comparison(
                            song_a,
                            song_b,
                            outcome,
                            sprint_id=str(sprint_id) if sprint_id else None,
                        )
                        next_state = store.get_next_comparison(
                            include_liked=inc_liked, target=target
                        )
                    next_state["recorded_id"] = comp_id
                    self._send_json(200, next_state)
                    return

                if path == "/api/undo":
                    inc_liked = bool(body.get("include_liked", False))
                    raw_target = body.get("target", 25)
                    target = (
                        int(raw_target) if str(raw_target).isdigit() else str(raw_target)
                    )
                    with lock:
                        undone = store.undo_last_comparison()
                        next_state = store.get_next_comparison(
                            include_liked=inc_liked, target=target
                        )
                    self._send_json(200, {"undone": undone, "next": next_state})
                    return

                if path == "/api/reload-data":
                    with lock:
                        info = store.reload_data_json()
                    self._send_json(200, info)
                    return

                if path == "/api/import/backup":
                    with lock:
                        summary = store.import_backup_json(body)
                    self._send_json(200, summary)
                    return

                self._send_json(404, {"error": f"Unknown endpoint: {path}"})
            except KeyError as exc:
                self._send_json(404, {"error": str(exc)})
            except Exception as exc:  # noqa: BLE001
                self._send_json(400, {"error": str(exc)})

    httpd = ThreadingHTTPServer((host, port), PersonalRequestHandler)
    return httpd, store


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Local personal listening tracker and Batch BTL song ranker."
    )
    parser.add_argument("--year", type=int, default=2026, help="Edition year (default: 2026)")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument(
        "--open",
        action="store_true",
        help="Automatically open the app in your default browser",
    )
    args = parser.parse_args()

    httpd, store = create_app_server(year=args.year, host=args.host, port=args.port)
    actual_port = httpd.server_address[1]
    display_host = "localhost" if args.host in ("127.0.0.1", "localhost") else args.host
    url = f"http://{display_host}:{actual_port}/"
    print(f"Personal Song Ranker ({args.year})")
    print(f"  Catalog : {store.data_json_path} ({len(store.songs_by_id)} songs)")
    print(f"  Database: {store.db_path}")
    if store.healed_ids:
        print(f"  Healed  : {len(store.healed_ids)} upgraded fallback song IDs")
    print(f"  URL     : {url}  (Ctrl+C to stop)")

    if args.open:
        webbrowser.open(url)

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
