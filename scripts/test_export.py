#!/usr/bin/env python3
"""Offline unit test for export_daily_focus.py using a local mock ActivityWatch HTTP server."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parent.parent

# Simulated 2026-11-29 (UTC+8) timeline:
# 10:00-10:30 (UTC 02:00-02:30): Chrome on haoba.vip (active) -> 30m oi_study
# 10:30-10:40 (UTC 02:30-02:40): Chrome on bilibili.com, BUT AFK from 10:35-10:40 -> only 5m video_entertainment!
# 10:40-11:00 (UTC 02:40-03:00): Edge on atcoder.jp (active; Edge using Chrome Web Store watcher fallback) -> 20m oi_study
# 11:00-11:20 (UTC 03:00-03:20): devcpp.exe (active) -> 20m coding
# 21:00-21:15 (UTC 13:00-13:15): javaw.exe "Minecraft 26.3" (active) -> 15m games
# 21:17-21:30 (UTC 13:17-13:30): javaw.exe "Minecraft 26.3" (2m gap <= 5m -> merged into 1 session 21:00~21:30, 28m active!)
MOCK_BUCKETS = {
    "aw-watcher-window_WIN11": {"id": "aw-watcher-window_WIN11", "type": "currentwindow"},
    "aw-watcher-afk_WIN11": {"id": "aw-watcher-afk_WIN11", "type": "afkstatus"},
    "aw-watcher-web-chrome_WIN11": {"id": "aw-watcher-web-chrome_WIN11", "type": "web.tab.current"},
}

MOCK_EVENTS = {
    "aw-watcher-afk_WIN11": [
        {"timestamp": "2026-11-29T02:00:00Z", "duration": 2100.0, "data": {"status": "not-afk"}},  # 10:00-10:35
        {"timestamp": "2026-11-29T02:35:00Z", "duration": 300.0, "data": {"status": "afk"}},       # 10:35-10:40 AFK!
        {"timestamp": "2026-11-29T02:40:00Z", "duration": 2400.0, "data": {"status": "not-afk"}},  # 10:40-11:20
        {"timestamp": "2026-11-29T13:00:00Z", "duration": 1800.0, "data": {"status": "not-afk"}},  # 21:00-21:30
    ],
    "aw-watcher-window_WIN11": [
        {"timestamp": "2026-11-29T02:00:00Z", "duration": 1800.0, "data": {"app": "chrome.exe", "title": "设计历法 - 好吧 - Google Chrome"}},
        {"timestamp": "2026-11-29T02:30:00Z", "duration": 600.0, "data": {"app": "chrome.exe", "title": "哔哩哔哩 - Google Chrome"}},
        {"timestamp": "2026-11-29T02:40:00Z", "duration": 1200.0, "data": {"app": "msedge.exe", "title": "AtCoder Beginner Contest - Microsoft Edge"}},
        {"timestamp": "2026-11-29T03:00:00Z", "duration": 1200.0, "data": {"app": "devcpp.exe", "title": "main.cpp - Dev-C++"}},
        {"timestamp": "2026-11-29T13:00:00Z", "duration": 900.0, "data": {"app": "javaw.exe", "title": "Minecraft 26.3 - Multiplayer"}},
        {"timestamp": "2026-11-29T13:17:00Z", "duration": 780.0, "data": {"app": "javaw.exe", "title": "Minecraft 26.3 - Multiplayer"}},
    ],
    "aw-watcher-web-chrome_WIN11": [
        # Overlapping duplicate tab event to verify cursor prevents double-counting
        {"timestamp": "2026-11-29T02:00:00Z", "duration": 1800.0, "data": {"url": "https://haoba.vip/d/cpptrain/p/l13e02?secret_token=abc", "title": "设计历法"}},
        {"timestamp": "2026-11-29T02:05:00Z", "duration": 600.0, "data": {"url": "https://haoba.vip/d/cpptrain/p/l13e02?secret_token=xyz", "title": "设计历法"}},
        {"timestamp": "2026-11-29T02:30:00Z", "duration": 600.0, "data": {"url": "https://www.bilibili.com/video/BV123?p=1", "title": "B站视频"}},
        # Edge installed Chrome Web Store extension -> writes to chrome bucket
        {"timestamp": "2026-11-29T02:40:00Z", "duration": 1200.0, "data": {"url": "https://atcoder.jp/contests/abc486/tasks/abc486_d", "title": "D - ABC486"}},
    ],
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/0/buckets/":
            body = json.dumps(MOCK_BUCKETS).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return
        for bid, evs in MOCK_EVENTS.items():
            if path == f"/api/0/buckets/{bid}/events":
                body = json.dumps(evs).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return
        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):
        pass


def main() -> int:
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "reports"
            cmd = [
                sys.executable,
                str(REPO_ROOT / "scripts" / "export_daily_focus.py"),
                "--aw-url", f"http://127.0.0.1:{port}",
                "--date", "2026-11-29",
                "--out-dir", str(out_dir),
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            print(res.stdout.strip())

            data = json.loads((out_dir / "2026-11-29.json").read_text(encoding="utf-8"))
            md = (out_dir / "2026-11-29.md").read_text(encoding="utf-8")
            latest = (tmp_path / "LATEST.md").read_text(encoding="utf-8")
            assert md == latest, "LATEST.md should match daily markdown"

            # Check exact category durations (zero double-counting, AFK trimmed!)
            assert data["categories"]["oi_study"] == 3000.0, f"Expected 3000s (50m) oi_study, got {data['categories']['oi_study']}"
            assert data["categories"]["video_entertainment"] == 300.0, f"Expected 300s (5m) after AFK clip, got {data['categories']['video_entertainment']}"
            assert data["categories"]["coding"] == 1200.0, f"Expected 1200s (20m) coding, got {data['categories']['coding']}"
            assert data["categories"]["games"] == 1680.0, f"Expected 1680s (28m) games, got {data['categories']['games']}"

            # Check Minecraft launch session merged cleanly (21:00 ~ 21:30, 28m active)
            assert len(data["game_sessions"]) == 1, f"Expected 1 merged game session, got {data['game_sessions']}"
            gs = data["game_sessions"][0]
            assert gs["name"] == "Minecraft" and gs["start"] == "21:00" and gs["end"] == "21:30" and gs["active_seconds"] == 1680.0

            # Check privacy: zero URL query strings or paths leaked into JSON or Markdown
            raw_json = (out_dir / "2026-11-29.json").read_text(encoding="utf-8")
            assert "secret_token" not in raw_json and "BV123" not in raw_json and "abc486_d" not in raw_json
            assert "secret_token" not in md and "BV123" not in md

            # Check Edge fallback captured atcoder.jp
            domains = {d["domain"]: d for d in data["top_domains"]}
            assert "atcoder.jp" in domains and "EDGE" in domains["atcoder.jp"]["browsers"]
            assert "haoba.vip" in domains and "CHROME" in domains["haoba.vip"]["browsers"]

            # Check graceful exit=0 when ActivityWatch is offline
            res_off = subprocess.run(
                [sys.executable, str(REPO_ROOT / "scripts" / "export_daily_focus.py"), "--aw-url", "http://127.0.0.1:1", "--out-dir", str(out_dir)],
                capture_output=True, text=True,
            )
            assert res_off.returncode == 0, f"Expected graceful exit 0 when AW offline, got {res_off.returncode}"

            print("✅ ALL 8 focus-logs unit assertions PASSED!")
            print("\n--- SAMPLE GENERATED MARKDOWN ---")
            print(md)
    finally:
        srv.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
