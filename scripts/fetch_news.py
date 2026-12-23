#!/usr/bin/env python3
"""Collect official space-agency news feeds and publish a structured JSON file.

Only items from configured official agency RSS feeds are published. Failed feeds
are reported but do not prevent other agencies from updating.
"""
from __future__ import annotations

import email.utils
import hashlib
import html
import json
import os
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

OUTPUT = Path("data/space_news.json")
USER_AGENT = "AstronomicalInstrumentationNewsBot/1.0 (+https://github.com/var324/Astronomical-Instrumentation-website-)"
MAX_PER_FEED = 12
MAX_AGE_DAYS = 45

# Verified official RSS endpoints. Expand this registry as more agency feeds
# are confirmed; do not substitute unofficial sources for agency statements.
AGENCIES = [
    {
        "country": "United States", "continent": "North America",
        "agency": "NASA", "feed": "https://www.nasa.gov/rss/dyn/breaking_news.rss",
        "website": "https://www.nasa.gov/", "domains": ["nasa.gov"],
    },
    {
        "country": "United States", "continent": "North America",
        "agency": "NASA Jet Propulsion Laboratory", "feed": "https://www.jpl.nasa.gov/feeds/news/",
        "website": "https://www.jpl.nasa.gov/", "domains": ["jpl.nasa.gov", "nasa.gov"],
    },
    {
        "country": "European Union", "continent": "Europe",
        "agency": "European Space Agency (ESA)", "feed": "https://www.esa.int/rss/TopNews.xml",
        "website": "https://www.esa.int/", "domains": ["esa.int"],
    },
    {
        "country": "Japan", "continent": "Asia",
        "agency": "Japan Aerospace Exploration Agency (JAXA)", "feed": "https://global.jaxa.jp/rss/press.rdf",
        "website": "https://global.jaxa.jp/", "domains": ["jaxa.jp"],
    },
]

RESEARCH_ONLY = re.compile(
    r"\\b(research paper|peer.reviewed|journal paper|preprint|arxiv|scientific paper|"
    r"study finds|researchers report|new study|published in the journal)\\b", re.I
)
HOT_TERMS = re.compile(
    r"\\b(launch|liftoff|rocket|mission failure|launch failure|explosion|"
    r"spacecraft lost|crew|astronaut|collision|emergency|rescue|agreement|"
    r"treaty|sanction|funding|budget|contract|partnership|deployment)\\b", re.I
)


class TextOnly(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
    def handle_data(self, data):
        if data.strip():
            self.parts.append(data.strip())


def clean(value: str) -> str:
    parser = TextOnly()
    parser.feed(value or "")
    return re.sub(r"\\s+", " ", html.unescape(" ".join(parser.parts))).strip()


def child_text(element, names):
    for name in names:
        found = element.find(name)
        if found is not None and found.text:
            return found.text.strip()
    return ""


def parse_date(value):
    if not value:
        return ""
    try:
        dt = email.utils.parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except Exception:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat()
        except Exception:
            return ""


def fetch_feed(source):
    request = urllib.request.Request(source["feed"], headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=25) as response:
        raw = response.read(5_000_000)
    root = ET.fromstring(raw)
    entries = root.findall(".//item")
    if not entries:
        entries = root.findall(".//{http://www.w3.org/2005/Atom}entry")
    results = []
    for item in entries[:MAX_PER_FEED]:
        title = child_text(item, ["title", "{http://www.w3.org/2005/Atom}title"])
        link = child_text(item, ["link", "{http://www.w3.org/2005/Atom}link"])
        if not link:
            link_el = item.find("{http://www.w3.org/2005/Atom}link")
            if link_el is not None:
                link = link_el.attrib.get("href", "")
        description = child_text(item, ["description", "{http://www.w3.org/2005/Atom}summary", "{http://www.w3.org/2005/Atom}content"])
        date = parse_date(child_text(item, ["pubDate", "published", "updated", "{http://www.w3.org/2005/Atom}published"]))
        image = ""
        for node in list(item):
            tag = node.tag.lower()
            if tag.endswith("thumbnail") or tag.endswith("content") or tag.endswith("enclosure"):
                candidate = node.attrib.get("url", "")
                if candidate and candidate.startswith("http"):
                    image = candidate
                    break
        if not title or not link:
            continue
        host = (urlparse(link).hostname or "").lower()
        if not any(host == d or host.endswith("." + d) for d in source["domains"]):
            # RSS links must resolve directly to the official agency domain.
            continue
        if date:
            try:
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(date)).days
                if age > MAX_AGE_DAYS:
                    continue
            except Exception:
                pass
        results.append({
            "title": clean(title),
            "url": link,
            "published_at": date,
            "description": clean(description)[:1800],
            "image": image,
        })
    return results


def ai_enrich(article, client):
    """Summarize and classify without adding facts absent from the source text."""
    if not client:
        article["summary"] = article["description"] or article["title"]
        article["category"] = "Agency update"
        article["is_hot"] = bool(HOT_TERMS.search(article["title"]))
        return article
    prompt = (
        "You are an editor for a space-agency news service. Use ONLY the supplied title "
        "and description. Do not infer missing facts. Exclude academic/research-paper news. "
        "Return JSON with: relevant (boolean), summary (2 concise factual sentences), "
        "category (one of Mission, Launch, Policy, Funding, Partnership, Satellite, "
        "Human Spaceflight, Operations, Agency Update), hot (boolean). Mark hot only "
        "for major launches, failures, crew safety, major agreements, major funding, "
        "or significant operational events.\n\n"
        f"TITLE: {article['title']}\nDESCRIPTION: {article['description']}"
    )
    try:
        response = client.chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": "Return valid JSON only. Be conservative and factual."},
                {"role": "user", "content": prompt},
            ],
        )
        data = json.loads(response.choices[0].message.content or "{}")
        if not data.get("relevant", True):
            return None
        article["summary"] = clean(str(data.get("summary") or article["description"] or article["title"]))
        article["category"] = clean(str(data.get("category") or "Agency Update"))
        article["is_hot"] = bool(data.get("hot", False))
    except Exception as exc:
        print(f"AI enrichment failed for {article['url']}: {exc}")
        article["summary"] = article["description"] or article["title"]
        article["category"] = "Agency update"
        article["is_hot"] = bool(HOT_TERMS.search(article["title"]))
    return article


def main():
    client = None
    if os.getenv("OPENAI_API_KEY"):
        try:
            from openai import OpenAI
            client = OpenAI()
        except Exception as exc:
            print(f"OpenAI client unavailable; publishing feed descriptions: {exc}")

    continent_map = {}
    hot_news = []
    seen = set()
    errors = []
    total = 0

    for source in AGENCIES:
        try:
            articles = fetch_feed(source)
            agency_items = []
            for item in articles:
                key = hashlib.sha256(item["url"].split("?")[0].encode()).hexdigest()
                if key in seen or RESEARCH_ONLY.search(item["title"]):
                    continue
                seen.add(key)
                enriched = ai_enrich(item, client)
                if not enriched:
                    continue
                enriched.update({
                    "id": key[:16],
                    "country": source["country"],
                    "continent": source["continent"],
                    "agency": source["agency"],
                    "source": source["website"],
                    "credit": source["agency"],
                    "video": "",
                })
                agency_items.append(enriched)
                if enriched["is_hot"]:
                    hot_news.append(enriched)
            agency_items.sort(key=lambda a: a.get("published_at") or "", reverse=True)
            # Preserve the full country archive; the main page can show only 2.
            if agency_items:
                continent_map.setdefault(source["continent"], {}).setdefault(source["country"], []).append({
                    "country": source["country"],
                    "agency": source["agency"],
                    "website": source["website"],
                    "articles": agency_items,
                })
            total += len(agency_items)
            print(f"{source['agency']}: {len(agency_items)} usable articles")
        except Exception as exc:
            errors.append({"agency": source["agency"], "error": str(exc)})
            print(f"Feed failed for {source['agency']}: {exc}")

    # Sort articles within each agency; retain all gathered items in JSON.
    payload = {
        "schema_version": 1,
        "last_updated": datetime.now(timezone.utc).isoformat(),
        "update_interval_minutes": 10,
        "total_articles": total,
        "hot_news": hot_news[:12],
        "continents": continent_map,
        "feed_errors": errors,
        "coverage_note": "Only configured official agency feeds are included. Agency coverage expands as verified feeds are added.",
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Published {total} articles to {OUTPUT}; {len(errors)} feed errors.")


if __name__ == "__main__":
    main()
