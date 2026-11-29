#!/usr/bin/env python3
"""
Read-only daily screen-time & game-launch exporter for ActivityWatch.
- Uses ONLY Python standard library (zero pip dependencies).
- Queries local ActivityWatch REST API (default http://127.0.0.1:5600).
- Supports BOTH Chrome and Edge web watchers simultaneously, intersecting with
  aw-watcher-afk (not-afk) so idle/away time is excluded and multi-browser time
  is never double-counted.
- Privacy-minimized: stores only hostnames (no URL paths/queries), app names,
  coarse category totals, and game launch time spans.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_AW_URL = "http://127.0.0.1:5600"


def parse_iso(ts: str) -> datetime:
    s = ts.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def http_get_json(url: str, timeout: float = 8.0) -> Any:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_bucket_events(aw_url: str, bucket_id: str, start_utc: datetime, end_utc: datetime) -> list[dict[str, Any]]:
    qs = urllib.parse.urlencode({
        "start": start_utc.isoformat(),
        "end": end_utc.isoformat(),
        "limit": "-1",
    })
    url = f"{aw_url.rstrip('/')}/api/0/buckets/{urllib.parse.quote(bucket_id, safe='')}/events?{qs}"
    data = http_get_json(url)
    return data if isinstance(data, list) else []


def merge_intervals(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged = [ordered[0]]
    for s, e in ordered[1:]:
        ps, pe = merged[-1]
        if s <= pe:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


def intersect_with_masks(start_ts: float, end_ts: float, masks: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if end_ts <= start_ts:
        return []
    if not masks:
        return [(start_ts, end_ts)]
    out: list[tuple[float, float]] = []
    for ms, me in masks:
        if me <= start_ts:
            continue
        if ms >= end_ts:
            break
        s = max(start_ts, ms)
        e = min(end_ts, me)
        if e > s:
            out.append((s, e))
    return out


def extract_hostname(raw_url: str) -> str:
    if not raw_url:
        return ""
    try:
        parsed = urllib.parse.urlparse(raw_url)
        host = (parsed.hostname or "").lower().strip()
        if host.startswith("www."):
            return host
        return host
    except Exception:
        return ""


def normalize_domain_match(host: str, domain_list: list[str]) -> bool:
    if not host:
        return False
    h = host.lower()
    for d in domain_list:
        dl = d.lower()
        if h == dl or h.endswith("." + dl):
            return True
    return False


def classify_event(app: str, title: str, host: str, rules: dict[str, Any]) -> str:
    app_l = (app or "").lower().strip()
    title_l = (title or "").lower()
    host_l = (host or "").lower().strip()
    cats = rules.get("categories") or {}

    # Priority order: games > oi_study > coding > video_entertainment > other
    # 1. Games check (explicit game app, game domain, or Java running Minecraft/launcher)
    g = cats.get("games") or {}
    if normalize_domain_match(host_l, g.get("domains") or []):
        return "games"
    if any(a.lower() in app_l for a in (g.get("apps") or [])):
        return "games"
    if any(j.lower() == app_l for j in (g.get("java_game_apps") or [])):
        if any(kw.lower() in title_l for kw in (g.get("title_keywords") or [])) or "1." in title_l or "26." in title_l:
            return "games"
    if any(kw.lower() in title_l for kw in (g.get("title_keywords") or [])):
        return "games"

    # 2. OI study & online classes
    oi = cats.get("oi_study") or {}
    if normalize_domain_match(host_l, oi.get("domains") or []):
        return "oi_study"
    if any(a.lower() in app_l for a in (oi.get("apps") or [])):
        return "oi_study"
    if any(kw.lower() in title_l for kw in (oi.get("title_keywords") or [])):
        return "oi_study"

    # 3. Video & entertainment websites/apps
    vid = cats.get("video_entertainment") or {}
    if normalize_domain_match(host_l, vid.get("domains") or []):
        return "video_entertainment"
    if any(a.lower() in app_l for a in (vid.get("apps") or [])):
        return "video_entertainment"
    if any(kw.lower() in title_l for kw in (vid.get("title_keywords") or [])):
        return "video_entertainment"

    # 4. Coding & dev tools
    cod = cats.get("coding") or {}
    if normalize_domain_match(host_l, cod.get("domains") or []):
        return "coding"
    if any(a.lower() in app_l for a in (cod.get("apps") or [])):
        return "coding"
    if any(kw.lower() in title_l for kw in (cod.get("title_keywords") or [])):
        return "coding"

    return "other"


def format_duration(seconds: float) -> str:
    mins = int(round(seconds / 60.0))
    if mins <= 0:
        return f"{int(round(seconds))}秒"
    h, m = divmod(mins, 60)
    if h > 0:
        return f"{h}小时{m}分" if m > 0 else f"{h}小时"
    return f"{m}分钟"


def build_daily_report(
    aw_url: str,
    target_date: str,
    rules: dict[str, Any],
    tz_offset_hours: int = 8,
) -> dict[str, Any]:
    local_tz = timezone(timedelta(hours=tz_offset_hours))
    day_start_local = datetime.strptime(target_date, "%Y-%m-%d").replace(tzinfo=local_tz)
    day_end_local = day_start_local + timedelta(days=1)
    start_utc = day_start_local.astimezone(timezone.utc)
    end_utc = day_end_local.astimezone(timezone.utc)
    clip_s = start_utc.timestamp()
    clip_e = end_utc.timestamp()

    buckets = http_get_json(f"{aw_url.rstrip('/')}/api/0/buckets/")
    if not isinstance(buckets, dict):
        raise RuntimeError("Invalid buckets response from ActivityWatch")

    window_buckets = [bid for bid in buckets if bid.startswith("aw-watcher-window")]
    afk_buckets = [bid for bid in buckets if bid.startswith("aw-watcher-afk")]
    chrome_buckets = [bid for bid in buckets if bid.startswith("aw-watcher-web-chrome")]
    edge_buckets = [bid for bid in buckets if bid.startswith("aw-watcher-web-edge")]
    other_web_buckets = [
        bid for bid in buckets
        if bid.startswith("aw-watcher-web-") and bid not in chrome_buckets and bid not in edge_buckets
    ]

    # 1. Build active (not-afk) mask
    not_afk_raw: list[tuple[float, float]] = []
    for bid in afk_buckets:
        for ev in fetch_bucket_events(aw_url, bid, start_utc, end_utc):
            data = ev.get("data") or {}
            if data.get("status") != "not-afk":
                continue
            dur = float(ev.get("duration") or 0.0)
            if dur <= 0:
                continue
            s = max(clip_s, parse_iso(ev["timestamp"]).timestamp())
            e = min(clip_e, parse_iso(ev["timestamp"]).timestamp() + dur)
            if e > s:
                not_afk_raw.append((s, e))
    active_masks = merge_intervals(not_afk_raw)
    afk_available = bool(afk_buckets)

    # 2. Load web events by browser kind (Chrome / Edge / other)
    def load_web_spans(b_ids: list[str]) -> list[tuple[float, float, str, str]]:
        spans: list[tuple[float, float, str, str]] = []
        for bid in b_ids:
            for ev in fetch_bucket_events(aw_url, bid, start_utc, end_utc):
                dur = float(ev.get("duration") or 0.0)
                if dur <= 0:
                    continue
                s = max(clip_s, parse_iso(ev["timestamp"]).timestamp())
                e = min(clip_e, parse_iso(ev["timestamp"]).timestamp() + dur)
                if e <= s:
                    continue
                data = ev.get("data") or {}
                host = extract_hostname(str(data.get("url") or ""))
                title = str(data.get("title") or "")
                spans.append((s, e, host, title))
        spans.sort(key=lambda x: x[0])
        return spans

    web_by_browser = {
        "chrome": load_web_spans(chrome_buckets),
        "edge": load_web_spans(edge_buckets),
        "other": load_web_spans(other_web_buckets),
    }

    browser_apps = {a.lower() for a in (rules.get("browser_apps") or [])}
    category_seconds: dict[str, float] = defaultdict(float)
    app_seconds: dict[str, float] = defaultdict(float)
    domain_seconds: dict[str, float] = defaultdict(float)
    domain_browser: dict[str, set[str]] = defaultdict(set)
    game_spans: dict[str, list[tuple[float, float]]] = defaultdict(list)

    def detect_browser_kind(app_name: str) -> str:
        al = app_name.lower()
        if "chrome" in al:
            return "chrome"
        if "edge" in al or "msedge" in al:
            return "edge"
        if al in browser_apps:
            return "other"
        return ""

    # 3. Walk window events intersected with active_masks (if afk bucket exists)
    for bid in window_buckets:
        for ev in fetch_bucket_events(aw_url, bid, start_utc, end_utc):
            dur = float(ev.get("duration") or 0.0)
            if dur <= 0:
                continue
            raw_s = max(clip_s, parse_iso(ev["timestamp"]).timestamp())
            raw_e = min(clip_e, parse_iso(ev["timestamp"]).timestamp() + dur)
            if raw_e <= raw_s:
                continue
            data = ev.get("data") or {}
            app = str(data.get("app") or "unknown").strip()
            title = str(data.get("title") or "").strip()

            valid_segs = intersect_with_masks(raw_s, raw_e, active_masks) if afk_available else [(raw_s, raw_e)]
            bkind = detect_browser_kind(app)

            for seg_s, seg_e in valid_segs:
                seg_dur = seg_e - seg_s
                if seg_dur <= 0:
                    continue
                app_seconds[app] += seg_dur

                if bkind:
                    # Attribute browser segment to matching web watcher spans (cursor prevents double-counting)
                    # Note: Edge running the Chrome Web Store extension may write to aw-watcher-web-chrome_*
                    candidates = web_by_browser.get(bkind) or []
                    if not candidates and bkind == "edge":
                        candidates = web_by_browser.get("chrome") or []
                    if not candidates:
                        candidates = web_by_browser.get("other") or []
                    matched_time = 0.0
                    cursor = seg_s
                    for ws, we, host, wtitle in candidates:
                        if we <= cursor:
                            continue
                        if ws >= seg_e:
                            break
                        ov_s = max(cursor, ws)
                        ov_e = min(seg_e, we)
                        ov = ov_e - ov_s
                        if ov <= 0:
                            continue
                        cursor = ov_e
                        matched_time += ov
                        if host:
                            domain_seconds[host] += ov
                            domain_browser[host].add(bkind.upper())
                        cat = classify_event(app, wtitle or title, host, rules)
                        category_seconds[cat] += ov
                        if cat == "games":
                            game_key = host or f"{app} ({(wtitle or title)[:30]})"
                            game_spans[game_key].append((ov_s, ov_e))

                    rem = seg_dur - matched_time
                    if rem > 0.5:
                        cat = classify_event(app, title, "", rules)
                        category_seconds[cat] += rem
                        if cat == "games":
                            game_key = f"{app} ({title[:30]})" if title else app
                            game_spans[game_key].append((cursor, seg_e))
                else:
                    cat = classify_event(app, title, "", rules)
                    category_seconds[cat] += seg_dur
                    if cat == "games":
                        # Friendly label for Minecraft / Java / game executable
                        label = "Minecraft" if ("minecraft" in title.lower() or "minecraft" in app.lower()) else app
                        game_spans[label].append((seg_s, seg_e))

    # 4. Merge game launch sessions
    gap = float(rules.get("game_merge_gap_seconds") or 300)
    min_secs = float(rules.get("min_item_seconds") or 30)
    game_sessions: list[dict[str, Any]] = []
    for gname, raw_spans in game_spans.items():
        if not raw_spans:
            continue
        raw_spans.sort()
        cur_s, cur_e = raw_spans[0]
        cur_active = cur_e - cur_s
        for s, e in raw_spans[1:]:
            if s - cur_e <= gap:
                cur_e = max(cur_e, e)
                cur_active += max(0.0, e - s)
            else:
                if cur_active >= min_secs:
                    game_sessions.append({
                        "name": gname,
                        "start": datetime.fromtimestamp(cur_s, tz=local_tz).strftime("%H:%M"),
                        "end": datetime.fromtimestamp(cur_e, tz=local_tz).strftime("%H:%M"),
                        "active_seconds": round(cur_active, 1),
                    })
                cur_s, cur_e = s, e
                cur_active = e - s
        if cur_active >= min_secs:
            game_sessions.append({
                "name": gname,
                "start": datetime.fromtimestamp(cur_s, tz=local_tz).strftime("%H:%M"),
                "end": datetime.fromtimestamp(cur_e, tz=local_tz).strftime("%H:%M"),
                "active_seconds": round(cur_active, 1),
            })
    game_sessions.sort(key=lambda x: x["start"])

    total_active = sum(category_seconds.values())
    top_apps = [
        {"app": k, "seconds": round(v, 1)}
        for k, v in sorted(app_seconds.items(), key=lambda kv: kv[1], reverse=True)
        if v >= min_secs
    ][:15]
    top_domains = [
        {
            "domain": k,
            "seconds": round(v, 1),
            "category": classify_event("chrome.exe", "", k, rules),
            "browsers": sorted(domain_browser.get(k) or []),
        }
        for k, v in sorted(domain_seconds.items(), key=lambda kv: kv[1], reverse=True)
        if v >= min_secs
    ][:20]

    return {
        "date": target_date,
        "generated_at": datetime.now(local_tz).strftime("%Y-%m-%d %H:%M:%S"),
        "afk_filtered": afk_available,
        "watchers": {
            "window": len(window_buckets),
            "afk": len(afk_buckets),
            "chrome_web": len(chrome_buckets),
            "edge_web": len(edge_buckets),
        },
        "total_active_seconds": round(total_active, 1),
        "categories": {k: round(category_seconds.get(k, 0.0), 1) for k in ["oi_study", "coding", "games", "video_entertainment", "other"]},
        "game_sessions": game_sessions,
        "top_domains": top_domains,
        "top_apps": top_apps,
    }


def render_markdown(report: dict[str, Any], rules: dict[str, Any]) -> str:
    cats_meta = rules.get("categories") or {}
    cats = report["categories"]
    total = report["total_active_seconds"]
    w = report["watchers"]
    lines = [
        f"# 每日电脑使用时间账本（{report['date']}）",
        "",
        f"- **统计更新时间**：{report['generated_at']}",
        f"- **有效在机总时长**：**{format_duration(total)}**（{'已剔除离开挂机时间' if report['afk_filtered'] else '未检测到 AFK 采样器'}）",
        f"- **数据源状态**：窗口监控 {w['window']} 个 · AFK {w['afk']} 个 · Chrome 扩展 {w['chrome_web']} 个 · Edge 扩展 {w['edge_web']} 个",
        "",
        "## 一、四大分类时长汇总",
        "",
        "| 分类 | 有效时长 | 占比 |",
        "|---|---:|---:|",
    ]
    order = [
        ("oi_study", cats_meta.get("oi_study", {}).get("label", "💻 OI 刷题与网课")),
        ("coding", cats_meta.get("coding", {}).get("label", "⌨️ 编程与开发工具")),
        ("games", cats_meta.get("games", {}).get("label", "🎮 游戏进程与游戏网页")),
        ("video_entertainment", cats_meta.get("video_entertainment", {}).get("label", "📺 视频与泛娱乐网页")),
        ("other", "📁 其他应用与网页"),
    ]
    for key, label in order:
        sec = cats.get(key, 0.0)
        pct = f"{(sec / total * 100):.1f}%" if total > 0 else "0.0%"
        lines.append(f"| {label} | {format_duration(sec)} | {pct} |")

    lines.extend(["", "## 二、🎮 游戏启动与运行时段", ""])
    if report["game_sessions"]:
        lines.append("| 游戏 / 网页 | 起止时段 | 有效游玩时长 |")
        lines.append("|---|---|---:|")
        for g in report["game_sessions"]:
            lines.append(f"| `{g['name']}` | {g['start']} ~ {g['end']} | {format_duration(g['active_seconds'])} |")
    else:
        lines.append("今日暂未检测到游戏启动记录。")

    lines.extend(["", "## 三、🌐 浏览器高频网站（Chrome + Edge，仅记录域名）", ""])
    if report["top_domains"]:
        lines.append("| 域名 | 浏览器 | 归类 | 有效停留 |")
        lines.append("|---|---|---|---:|")
        cat_short = {
            "oi_study": "OI/网课",
            "coding": "编程",
            "games": "游戏",
            "video_entertainment": "视频/娱乐",
            "other": "其他",
        }
        for d in report["top_domains"]:
            bstr = "/".join(d["browsers"]) or "-"
            lines.append(f"| `{d['domain']}` | {bstr} | {cat_short.get(d['category'], '其他')} | {format_duration(d['seconds'])} |")
    else:
        lines.append("暂无浏览器扩展域名记录（请确认 Chrome / Edge 已安装 ActivityWatch Web Watcher 扩展）。")

    lines.extend(["", "## 四、🖥️ 高频应用软件 Top 15", ""])
    if report["top_apps"]:
        lines.append("| 应用进程 | 有效时长 |")
        lines.append("|---|---:|")
        for a in report["top_apps"]:
            lines.append(f"| `{a['app']}` | {format_duration(a['seconds'])} |")
    else:
        lines.append("今日暂无有效应用记录。")

    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Export daily ActivityWatch summary to Markdown & JSON.")
    parser.add_argument("--aw-url", default=DEFAULT_AW_URL, help="ActivityWatch local API URL")
    parser.add_argument("--date", default="", help="Target date YYYY-MM-DD (default: today UTC+8)")
    parser.add_argument("--rules", default=str(REPO_ROOT / "rules.json"), help="Path to rules.json")
    parser.add_argument("--out-dir", default=str(REPO_ROOT / "reports"), help="Output directory for daily reports")
    parser.add_argument("--tz", type=int, default=8, help="Local timezone offset in hours (default: 8)")
    args = parser.parse_args()

    local_tz = timezone(timedelta(hours=args.tz))
    target_date = args.date or datetime.now(local_tz).strftime("%Y-%m-%d")
    rules = json.loads(Path(args.rules).read_text(encoding="utf-8"))

    try:
        report = build_daily_report(args.aw_url, target_date, rules, tz_offset_hours=args.tz)
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        print(f"[focus-logs] ActivityWatch not reachable at {args.aw_url}: {exc}", file=sys.stderr)
        return 0

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    md = render_markdown(report, rules)

    (out_dir / f"{target_date}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / f"{target_date}.md").write_text(md, encoding="utf-8")
    # Also write LATEST.md at repo root (parent of out_dir)
    (out_dir.parent / "LATEST.md").write_text(md, encoding="utf-8")
    print(f"[focus-logs] Exported {target_date}: total={format_duration(report['total_active_seconds'])}, games={len(report['game_sessions'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
