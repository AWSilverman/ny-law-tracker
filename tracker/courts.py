"""New decisions from the Law Reporting Bureau: find them, read them, sort them, summarize them."""
from __future__ import annotations

import datetime as dt
import html
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

from . import net
from .budget import BudgetExceeded

# Matches both https://www.nycourts.gov/reporter/3dseries/2026/2026_06933.htm and the
# "current" form the court's RSS feeds use: /reporter/current/3dseries/2026/2026_06933.shtml
SLIP_RE = re.compile(r"/reporter/(?:current/)?3dseries/(\d{4})/(\d{4})_(\d{5})\.s?html?", re.I)
HREF_RE = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.I)
MONTHS = ("january february march april may june july august september "
          "october november december").split()
DATE_RE = re.compile(r"(" + "|".join(m.capitalize() for m in MONTHS) + r")\.?\s+(\d{1,2}),\s*(\d{4})")


# ------------------------------------------------------------------ helpers

class _TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "blockquote", "center"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self.skip = max(0, self.skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


def html_to_text(page: str) -> tuple[str, str]:
    """Return (title, plain text) of an HTML page."""
    p = _TextExtractor()
    p.feed(page)
    text = "".join(p.parts).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return re.sub(r"\s+", " ", p.title).strip(), text


def strip_tags(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def slip_id(url: str) -> str | None:
    m = SLIP_RE.search(url or "")
    return f"{m.group(2)}_{m.group(3)}" if m else None


def slip_cite(sid: str) -> str:
    year, num = sid.split("_")
    return f"{year} NY Slip Op {num}"


def canonical_url(sid: str) -> str:
    year = sid.split("_")[0]
    return f"https://www.nycourts.gov/reporter/3dseries/{year}/{sid}.htm"


def parse_long_date(s: str) -> str | None:
    m = DATE_RE.search(s or "")
    if not m:
        return None
    month = MONTHS.index(m.group(1).lower()) + 1
    try:
        return dt.date(int(m.group(3)), month, int(m.group(2))).isoformat()
    except ValueError:
        return None


# ------------------------------------------------------------- discovery

def discover_feeds(page: str, base_url: str, feeds: list[dict]) -> dict[str, str]:
    """Map each wanted feed label to its RSS URL, found on the Law Reporting Bureau's RSS page.

    Pairs each feed name with the RSS link nearest to it (preferring a link just before the name,
    as in <a href="...xml">Name</a>).
    """
    flat = re.sub(r"\s+", " ", page.replace("&nbsp;", " ").replace("&amp;", "&"))
    links = []
    for m in HREF_RE.finditer(flat):
        href = m.group(1)
        if re.search(r"rss|\.xml($|\?)", href, re.I) and not href.lower().endswith((".htm", ".html", ".shtml")):
            links.append((m.start(), urllib.parse.urljoin(base_url, href)))
    # Block boundaries: a feed's name and its link normally sit in the same list item or table row.
    bounds = [m.start() for m in re.finditer(r"<(?:/?li|/?tr|/?p|br|/?div|/?ul|/?table)\b", flat, re.I)]
    found: dict[str, str] = {}
    used: set[str] = set()
    for feed in feeds:
        name = re.sub(r"\s+", " ", feed["name"])
        pattern = re.compile(r"\s*".join(re.escape(w) for w in name.split(" ")), re.I)
        best = None
        for nm in pattern.finditer(flat):
            # Skip a longer name that contains this one, e.g. "Appellate Term, First Department, Decisions".
            before = flat[max(0, nm.start() - 20):nm.start()]
            if re.search(r"Term,?\s*$", before, re.I):
                continue
            lo = max((b for b in bounds if b < nm.start()), default=0)
            hi = min((b for b in bounds if b >= nm.end()), default=len(flat))
            for pos, url in links:
                if url in used:
                    continue
                if lo <= pos < hi:
                    rank = 0                       # same list item or row
                elif pos <= nm.start() and nm.start() - pos <= 600:
                    rank = 1                       # just before the name
                elif pos > nm.end() and pos - nm.end() <= 300:
                    rank = 2                       # just after
                else:
                    continue
                key = (rank, abs(pos - nm.start()))
                if best is None or key < best[0]:
                    best = (key, url)
        if best:
            found[feed["label"]] = best[1]
            used.add(best[1])
    return found


def parse_feed(xml_text: str) -> list[dict]:
    """Items from an RSS 2.0 or Atom feed: title, link, date (YYYY-MM-DD or None)."""
    xml_text = xml_text.lstrip("﻿ \r\n\t")
    root = ET.fromstring(xml_text.encode("utf-8"))
    items = []
    for node in root.iter():
        tag = node.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        rec = {"title": "", "link": "", "date": None, "description": ""}
        for child in node:
            ctag = child.tag.split("}")[-1]
            text = (child.text or "").strip()
            if ctag == "title":
                rec["title"] = strip_tags(text)
            elif ctag == "link":
                rec["link"] = text or child.attrib.get("href", "")
            elif ctag == "guid" and not rec["link"] and text.startswith("http"):
                rec["link"] = text
            elif ctag in ("pubDate", "published", "updated", "date") and not rec["date"]:
                rec["date"] = _feed_date(text)
            elif ctag in ("description", "summary"):
                rec["description"] = strip_tags(text)
        if rec["link"]:
            items.append(rec)
    return items


def _feed_date(text: str) -> str | None:
    if not text:
        return None
    try:
        return parsedate_to_datetime(text).date().isoformat()
    except (TypeError, ValueError, IndexError):
        pass
    m = re.match(r"(\d{4}-\d{2}-\d{2})", text)
    return m.group(1) if m else parse_long_date(text)


def parse_index_page(page: str, base_url: str) -> list[dict]:
    """Decisions on a Law Reporting Bureau index table, grouped under 'Cases Decided <date>' headings."""
    out = []
    marks = [(m.start(), parse_long_date(m.group(0)))
             for m in re.finditer(r"Cases\s+Decided\s+[A-Z][a-z]+\.?\s+\d{1,2},\s*\d{4}", page)]
    for row in re.finditer(r"<tr\b.*?</tr>", page, re.I | re.S):
        hrefs = [urllib.parse.urljoin(base_url, h) for h in HREF_RE.findall(row.group(0))]
        hrefs = [h for h in hrefs if SLIP_RE.search(h)]
        if not hrefs:
            continue
        url = hrefs[0]
        cells = [strip_tags(c) for c in re.findall(r"<t[dh]\b.*?</t[dh]>", row.group(0), re.I | re.S)]
        cells = [c for c in cells if c]
        date = None
        for pos, d in marks:
            if pos < row.start():
                date = d
        docket = next((c for c in cells[1:] if "slip op" not in c.lower()
                       and re.match(r"^(?:[A-Z]{1,3}-)?\d[\d\-/]*[A-Z]?$", c)), "")
        out.append({"title": cells[0] if cells else "", "link": url, "date": date, "docket": docket})
    return out


# -------------------------------------------------------------- collect

def collect(config: dict, store, today: dt.date, log=print) -> dict:
    """Find newly released decisions and add them to the queue. No AI, no API keys."""
    g, c = config["general"], config["courts"]
    ua = g["user_agent"]
    seen: dict = store.load("decisions_seen.json", {})
    queue: list = store.load("decisions_queue.json", [])
    queued_ids = {q["id"] for q in queue}
    cutoff = (today - dt.timedelta(days=int(c["lookback_days"]))).isoformat()
    report = {"feeds": {}, "index_pages": {}, "new": 0, "errors": []}

    sources: list[tuple[str, str, str]] = []  # (label, url, kind)
    try:
        rss_page = net.get_text(c["rss_index_url"], user_agent=ua)
        feeds = discover_feeds(rss_page, c["rss_index_url"], c["feeds"])
    except net.FetchError as e:
        feeds = {}
        report["errors"].append(f"RSS page: {e}")
    for o in c.get("feed_overrides", []):
        feeds[o["label"]] = o["url"]
    for f in c["feeds"]:
        if f["label"] not in feeds:
            report["errors"].append(f"No RSS link found for '{f['name']}'")
    sources += [(label, url, "rss") for label, url in feeds.items()]
    sources += [(p["label"], p["url"], "index") for p in c.get("index_pages", [])]

    for label, url, kind in sources:
        try:
            body = net.get_text(url, user_agent=ua)
            items = parse_feed(body) if kind == "rss" else parse_index_page(body, url)
        except (net.FetchError, ET.ParseError) as e:
            report["errors"].append(f"{label} ({kind}): {e}")
            continue
        finally:
            time.sleep(float(g.get("request_delay_seconds", 1.0)))
        added = 0
        for it in items:
            sid = slip_id(it["link"])
            if not sid:
                continue
            if it.get("date") and it["date"] < cutoff:
                continue
            if sid in seen or sid in queued_ids:
                continue
            queue.append({
                "id": sid, "url": it["link"] if it["link"].startswith("http") else canonical_url(sid), "title": it.get("title", ""),
                "court": label, "date": it.get("date"), "docket": it.get("docket", ""),
                "collected": today.isoformat(), "attempts": 0,
            })
            queued_ids.add(sid)
            seen[sid] = today.isoformat()
            added += 1
        report["feeds" if kind == "rss" else "index_pages"][label] = {"items": len(items), "new": added}
        report["new"] += added

    # forget IDs older than 200 days so the file stays small
    old = (today - dt.timedelta(days=200)).isoformat()
    seen = {k: v for k, v in seen.items() if v >= old}
    store.save("decisions_seen.json", seen)
    store.save("decisions_queue.json", queue)
    log(f"collect: {report['new']} new decision(s); queue now {len(queue)}")
    for e in report["errors"]:
        log(f"  warning: {e}")
    return report


# --------------------------------------------------------------- digest

def is_full_writeup(tri: dict, court: str, config: dict) -> bool:
    return (
        court.startswith("Court of Appeals")
        or tri.get("sets_standard")
        or tri["is_full_opinion"]
        or tri["has_dissent"]
        or tri["disposition"] in ("reversed", "modified")
        or tri["case_type"] in config["courts"]["scope"].get("always_full_case_types", [])
    )


COURT_RANK = ["Court of Appeals", "App. Div., 1st Dept.", "App. Div., 2d Dept.",
              "App. Div., 3d Dept.", "App. Div., 4th Dept."]


def _court_rank(court: str) -> int:
    return COURT_RANK.index(court) if court in COURT_RANK else len(COURT_RANK)


def writeup_priority(e: dict, config: dict) -> int:
    """Lower runs first when the weekly budget is tight."""
    if e["court"].startswith("Court of Appeals"):
        return 0
    if e.get("sets_standard"):
        return 1
    if e["case_type"] in config["courts"]["scope"].get("always_full_case_types", []):
        return 2
    if e["opinion"]:
        return 3
    if e["dissent"]:
        return 4
    if e["disposition"] == "reversed":
        return 5
    return 6  # modified


def digest(config: dict, store, ai, today: dt.date, log=print) -> dict:
    """Read, sort and summarize everything in the queue; return this week's decisions record.

    Two passes, so a tight budget is spent where it matters: first every decision is read and sorted
    (cheap), then full write-ups are written in priority order (Court of Appeals first)."""
    g, c = config["general"], config["courts"]
    ua = g["user_agent"]
    exclude = set(c["scope"]["exclude"])
    queue: list = store.load("decisions_queue.json", [])
    queue.sort(key=lambda q: (_court_rank(q["court"]), q.get("date") or ""))
    stale = (today - dt.timedelta(days=int(c.get("carry_over_days", 21)))).isoformat()
    dropped = [q for q in queue if q.get("collected", "") < stale]
    queue = [q for q in queue if q.get("collected", "") >= stale]
    cap = int(config["models"]["max_decisions_per_digest"])
    work, later = queue[:cap], queue[cap:]
    entries, failed, keep, texts = [], [], [], {}
    excluded: dict[str, int] = {}
    budget_hit = False

    # Pass 1: read and sort every decision.
    def sort_one(item, last_chance: bool = False) -> str:
        """Returns 'done', 'fetch', 'ai' (AI call failed; worth retrying) or 'budget'.

        On the last chance the stronger model is tried; if that fails too, the decision is still
        listed (with its link, marked "not summarized") instead of disappearing."""
        nonlocal budget_hit
        try:
            page = net.get_text(item["url"], user_agent=ua)
            time.sleep(float(g.get("request_delay_seconds", 1.0)))
        except net.FetchError as e:
            item["attempts"] = item.get("attempts", 0) + 1
            (failed if item["attempts"] >= 3 else keep).append(item)
            log(f"  could not fetch {item['id']}: {e}")
            return "fetch"
        title, text = html_to_text(page)
        name = item.get("title") or re.sub(r"\s*\(\d{4} NY Slip Op \d+\)\s*$", "", title) or slip_cite(item["id"])
        decided = item.get("date") or _decided_date(text) or item["collected"]
        try:
            tri = ai.triage_decision(name, item["court"], text,
                                     model=config["models"]["summary"] if last_chance else None)
        except BudgetExceeded as e:
            log(f"  {e}; the rest carry over to next week")
            budget_hit = True
            return "budget"
        except net.AIError as e:
            log(f"  triage failed for {item['id']}: {e}")
            if not last_chance:
                return "ai"
            if "criminal" in exclude and re.match(r"People (?:v|ex rel)\b", name):
                excluded["criminal"] = excluded.get("criminal", 0) + 1   # titled as a criminal case
                return "done"
            entries.append({
                "id": item["id"], "cite": slip_cite(item["id"]), "url": item["url"], "name": name,
                "court": item["court"], "decided": decided, "docket": item.get("docket", ""),
                "category": "unsorted", "case_type": "Not summarized", "disposition": "other",
                "opinion": False, "dissent": False, "one_line": "", "full": None,
                "skipped_for_budget": False, "error": str(e)[:300],
            })
            return "done"
        if tri["category"] in exclude:
            excluded[tri["category"]] = excluded.get(tri["category"], 0) + 1
            return "done"
        entry = {
            "id": item["id"], "cite": slip_cite(item["id"]), "url": item["url"], "name": name,
            "court": item["court"], "decided": decided, "docket": item.get("docket", ""),
            "category": tri["category"], "case_type": tri["case_type"], "disposition": tri["disposition"],
            "opinion": tri["is_full_opinion"], "dissent": tri["has_dissent"], "one_line": tri["one_line"],
            "sets_standard": bool(tri.get("sets_standard")), "full": None, "skipped_for_budget": False,
        }
        if is_full_writeup(tri, item["court"], config):
            texts[item["id"]] = text
        entries.append(entry)
        return "done"

    retry: list = []
    for i, item in enumerate(work, 1):
        if budget_hit:
            keep.append(item)
            continue
        status = sort_one(item)
        if status == "ai":
            retry.append(item)
        elif status == "budget":
            keep.append(item)
        if i % 25 == 0:
            log(f"  {i}/{len(work)} read")

    # Second chance for decisions whose AI call failed (usually a brief rate limit on a new account).
    if retry and not budget_hit:
        log(f"  retrying {len(retry)} decision(s) after a pause")
        time.sleep(float(c.get("retry_pause_seconds", 90)))
        for item in retry:
            if budget_hit or sort_one(item, last_chance=True) == "budget":
                keep.append(item)
    else:
        keep.extend(retry)

    # Pass 2: full write-ups, most important first.
    wanted = sorted((e for e in entries if e["id"] in texts),
                    key=lambda e: (writeup_priority(e, config), _court_rank(e["court"])))
    for e in wanted:
        if budget_hit:
            e["skipped_for_budget"] = True
            continue
        try:
            e["full"] = ai.summarize_decision(e["name"], e["court"], texts[e["id"]])
        except BudgetExceeded as err:
            log(f"  {err}; remaining write-ups shown as one-liners")
            budget_hit = True
            e["skipped_for_budget"] = True
        except net.AIError as err:
            log(f"  summary failed for {e['id']}: {err} (kept as one-liner)")

    store.save("decisions_queue.json", keep + later)
    dates = sorted(e["decided"] for e in entries if e.get("decided"))
    record = {
        "generated": today.isoformat(),
        "range": [dates[0], dates[-1]] if dates else None,
        "entries": entries,
        "excluded": excluded,
        "unreadable": [{"id": f["id"], "url": f["url"], "title": f.get("title", ""), "court": f["court"]} for f in failed],
        "carried_over": len(keep) + len(later),
        "dropped_stale": [{"id": d["id"], "url": d["url"], "title": d.get("title", ""), "court": d["court"]} for d in dropped],
        "budget_hit": budget_hit,
    }
    log(f"digest: {len(entries)} decision(s), "
        f"{sum(1 for e in entries if e['full'])} with full write-ups; excluded {sum(excluded.values())}")
    return record


def _decided_date(text: str) -> str | None:
    m = re.search(r"Decided(?: and Entered)?:?\s*(?:on\s+)?([A-Z][a-z]+\.?\s+\d{1,2},\s*\d{4})", text)
    return parse_long_date(m.group(1)) if m else None
