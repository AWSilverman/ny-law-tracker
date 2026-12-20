#!/usr/bin/env python3
"""New York Law Tracker.

  python run.py collect   find newly released decisions (daily; no API keys needed)
  python run.py digest    summarize the week's decisions and bills, then rebuild the pages (weekly)
  python run.py render    rebuild the pages from saved data
  python run.py check     test the court and Senate sources and print what was found; changes nothing

Keys come from environment variables ANTHROPIC_API_KEY and OPENLEG_API_KEY.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
import tomllib
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from tracker import courts, legislation, net, render  # noqa: E402
from tracker.ai import AI  # noqa: E402
from tracker.budget import Budget  # noqa: E402
from tracker.store import Store  # noqa: E402

TZ = ZoneInfo("America/New_York")


def load_config() -> dict:
    with open(ROOT / "config.toml", "rb") as f:
        return tomllib.load(f)


def merge_records(old: dict, new: dict) -> dict:
    """Combine two digests saved under the same date: entries added together (no duplicates),
    left-out counts summed, date range widened; the newer run's spend and carry-over win."""
    if not old:
        return new
    merged = dict(new)
    sample = (new.get("entries") or old.get("entries") or [{}])[0]
    key = "id" if "id" in sample else "print_no"
    seen = {e.get(key) for e in new.get("entries", [])}
    merged["entries"] = [e for e in old.get("entries", []) if e.get(key) not in seen] + new.get("entries", [])
    if "excluded" in old or "excluded" in new:
        counts = dict(old.get("excluded", {}))
        for k, v in new.get("excluded", {}).items():
            counts[k] = counts.get(k, 0) + v
        merged["excluded"] = counts
    ranges = [r for r in (old.get("range"), new.get("range")) if r]
    if ranges:
        merged["range"] = [min(r[0] for r in ranges), max(r[1] for r in ranges)]
    for k in ("unreadable", "dropped_stale"):
        if k in old or k in new:
            merged[k] = old.get(k, []) + new.get(k, [])
    merged["budget_hit"] = bool(old.get("budget_hit") or new.get("budget_hit"))
    merged["out_of_credit"] = bool(new.get("out_of_credit"))
    return merged


def cmd_collect(config, store, now):
    report = courts.collect(config, store, now.date())
    return 0 if report["feeds"] or report["index_pages"] else 1


def digest_date(store, today: dt.date) -> str:
    """The date a digest is filed under. A catch-up run the day after a digest (say, Sunday after the
    Saturday run) adds to that digest's page instead of starting a new, nearly empty one."""
    latest = store.weeks("decisions")[:1] + store.weeks("legislation")[:1]
    if latest:
        last = max(latest)
        if 0 <= (today - dt.date.fromisoformat(last)).days <= 1:
            return last
    return today.isoformat()


def cmd_digest(config, store, now):
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        print("ANTHROPIC_API_KEY is not set. Add it under Settings > Secrets and variables > Actions.")
        return 1
    budget = Budget(config, store, now.date())
    print(f"budget: ${budget.spent:.2f} of ${budget.limit:.2f} already spent in week {budget.week}")
    ai = AI(config, key, budget)
    week = digest_date(store, now.date())
    courts.collect(config, store, now.date())

    # Decisions may use the budget minus the legislation reserve; legislation may use the rest.
    budget.ceiling = budget.limit - budget.reserve
    dec = courts.digest(config, store, ai, now.date())
    budget.ceiling = budget.limit
    leg_key = os.environ.get("OPENLEG_API_KEY", "").strip() or None
    leg = legislation.digest(config, store, ai, now.replace(tzinfo=None), leg_key)

    dec["spend"] = leg["spend"] = budget.summary()
    dec["out_of_credit"] = leg["out_of_credit"] = budget.out_of_credit
    # A second digest on the same day adds to that day's page instead of replacing it.
    store.save_week("decisions", week, merge_records(store.load_week("decisions", week), dec))
    store.save_week("legislation", week, merge_records(store.load_week("legislation", week), leg))
    render.write_site(store, config)
    print(f"done: {ai.calls} AI call(s); ${budget.spent:.2f} of ${budget.limit:.2f} spent this week")
    return 0


def cmd_render(config, store, now):
    for path in render.write_site(store, config):
        print(f"wrote docs/{path}")
    return 0


def cmd_check(config, store, now):
    ua = config["general"]["user_agent"]
    c = config["courts"]
    ok = True
    print(f"Court RSS page: {c['rss_index_url']}")
    try:
        page = net.get_text(c["rss_index_url"], user_agent=ua)
        feeds = courts.discover_feeds(page, c["rss_index_url"], c["feeds"])
    except net.FetchError as e:
        print(f"  FAILED: {e}")
        feeds, ok = {}, False
    for o in c.get("feed_overrides", []):
        feeds[o["label"]] = o["url"]
    for f in c["feeds"]:
        url = feeds.get(f["label"])
        print(f"  {f['label']}: {url or 'NOT FOUND'}")
        if not url:
            ok = False
            continue
        try:
            items = courts.parse_feed(net.get_text(url, user_agent=ua))
            with_id = [i for i in items if courts.slip_id(i["link"])]
            print(f"    {len(items)} item(s), {len(with_id)} with slip-opinion links")
            for i in items[:3]:
                print(f"    - {i['date']}  {i['title'][:70]}  {i['link']}")
        except Exception as e:  # noqa: BLE001
            print(f"    FAILED: {e}")
            ok = False
    for p in c.get("index_pages", []):
        try:
            rows = courts.parse_index_page(net.get_text(p["url"], user_agent=ua), p["url"])
            print(f"  index {p['label']}: {len(rows)} row(s); newest {max((r['date'] or '' for r in rows), default='?')}")
        except net.FetchError as e:
            print(f"  index {p['label']}: FAILED {e}")
    key = os.environ.get("OPENLEG_API_KEY", "").strip()
    if key:
        since = (now - dt.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S")
        try:
            resp = net.openleg(f"/bills/updates/{since}", key=key, user_agent=ua, limit=5)
            print(f"Open Legislation: OK, {resp.get('total')} bill update(s) in the last two days")
        except net.FetchError as e:
            print(f"Open Legislation: FAILED {e}")
            ok = False
    else:
        print("Open Legislation: no OPENLEG_API_KEY set (skipped)")
    print("Anthropic key: " + ("set" if os.environ.get("ANTHROPIC_API_KEY") else "NOT SET"))
    try:
        b = Budget(config, store, now.date())
        print(f"Budget: ${b.spent:.2f} of ${b.limit:.2f} spent in week {b.week} "
              f"(${b.reserve:.2f} held for legislation)")
    except (ValueError, KeyError) as e:
        print(f"Budget settings: PROBLEM {e}")
        ok = False
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["collect", "digest", "render", "check"])
    args = ap.parse_args()
    config = load_config()
    store = Store(ROOT)
    now = dt.datetime.now(TZ)
    return {"collect": cmd_collect, "digest": cmd_digest, "render": cmd_render, "check": cmd_check}[args.command](
        config, store, now)


if __name__ == "__main__":
    sys.exit(main())
