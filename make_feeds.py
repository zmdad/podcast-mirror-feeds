#!/usr/bin/env python3
"""Mirror three Xiaoyuzhou podcasts to standard podcast RSS.

Fetches each podcast page (mobile UA), parses __NEXT_DATA__, accumulates
episodes in state.json (so the mirror grows past the web page's latest 15),
and renders one RSS file per show into feeds/.
"""
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

BASE = Path(__file__).resolve().parent
FEEDS = BASE / "feeds"
STATE_DIR = BASE / "state"
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
      "AppleWebKit/605.1.15 Version/17.0 Mobile/15E148 Safari/604.1")

SHOWS = {
    "mianji": "6388760f22567e8ea6ad070f",        # 面基
    "tanji": "64d8b36380c9ec4c5f22d225",         # 碳基生物生存指南
    "zhengmian": "61a3847fc9d6793ec50e0e65",     # 正面连接
    "weijian": "629c8d615592c955700e7f87",       # Orpheus微见
    "xixifu": "665c17db078f60650296f455",        # 西西弗高速
}


def fetch_podcast(pid):
    url = f"https://www.xiaoyuzhoufm.com/podcast/{pid}"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
    m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
                  html, re.S)
    if not m:
        raise RuntimeError(f"__NEXT_DATA__ not found for {pid}")
    data = json.loads(m.group(1))
    return data["props"]["pageProps"]["podcast"]


def rfc822(iso):
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return format_datetime(dt.astimezone(timezone.utc))


def duration_hms(seconds):
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def render(show, episodes):
    title = escape(show.get("title", ""))
    author = escape(show.get("author", ""))
    desc = escape(show.get("description") or show.get("brief") or "")
    image = escape((show.get("image") or {}).get("picUrl", ""))
    link = f"https://www.xiaoyuzhoufm.com/podcast/{show['pid']}"
    now = format_datetime(datetime.now(timezone.utc))
    items = []
    for ep in episodes:
        media = ep.get("media") or {}
        audio = (ep.get("enclosure") or {}).get("url") or \
            ((media.get("source") or {}).get("url", ""))
        if not audio:
            continue
        size = media.get("size", 0)
        ep_link = f"https://www.xiaoyuzhoufm.com/episode/{ep['eid']}"
        ep_desc = (ep.get("description") or "").replace("]]>", "]] >")
        items.append(f"""    <item>
      <title>{escape(ep.get('title', ''))}</title>
      <link>{ep_link}</link>
      <guid isPermaLink="false">{ep['eid']}</guid>
      <pubDate>{rfc822(ep['pubDate'])}</pubDate>
      <description><![CDATA[{ep_desc}]]></description>
      <enclosure url="{escape(audio)}" length="{size}" type="audio/x-m4a"/>
      <itunes:duration>{duration_hms(ep.get('duration'))}</itunes:duration>
      <itunes:explicit>false</itunes:explicit>
    </item>""")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
  <channel>
    <title>{title}</title>
    <link>{link}</link>
    <description>{desc}</description>
    <language>zh-cn</language>
    <lastBuildDate>{now}</lastBuildDate>
    <itunes:author>{author}</itunes:author>
    <itunes:image href="{image}"/>
    <image><url>{image}</url><title>{title}</title><link>{link}</link></image>
{chr(10).join(items)}
  </channel>
</rss>
"""


def main():
    FEEDS.mkdir(parents=True, exist_ok=True)
    state = {}
    if STATE_DIR.exists():
        for f in STATE_DIR.glob("*.json"):
            state[f.stem] = json.loads(f.read_text())
    for known in state.values():
        for ep in known.values():
            ep["description"] = (ep.get("description") or "")[:1500]
            for key in list(ep):
                if key not in ("eid", "title", "description", "pubDate",
                               "duration", "enclosure", "media", "payType"):
                    del ep[key]
    for slug, pid in SHOWS.items():
        show = fetch_podcast(pid)
        known = state.setdefault(slug, {})
        new = 0
        for ep in show.get("episodes", []):
            if ep.get("payType") not in (None, "FREE"):
                continue
            if ep["eid"] not in known:
                new += 1
            kept = {k: ep.get(k) for k in
                    ("eid", "title", "description", "pubDate",
                     "duration", "enclosure", "media", "payType")}
            kept["description"] = (kept["description"] or "")[:1500]
            known[ep["eid"]] = kept
        episodes = sorted(known.values(), key=lambda e: e["pubDate"], reverse=True)
        out = FEEDS / f"{slug}.xml"
        out.write_text(render(show, episodes), encoding="utf-8")
        latest = episodes[0] if episodes else {}
        print(f"{show.get('title')}: {len(episodes)} episodes "
              f"({new} new), latest {latest.get('pubDate')} "
              f"{latest.get('title', '')[:40]} -> {out}")
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    for slug, known in state.items():
        (STATE_DIR / f"{slug}.json").write_text(
            json.dumps(known, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
