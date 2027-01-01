"""New York bills from the State Senate's Open Legislation API: every bill the Governor signed this week,
and every newly introduced bill that would affect the court system."""
from __future__ import annotations

import datetime as dt
import re
import time
from concurrent.futures import ThreadPoolExecutor

from . import net
from .budget import BudgetExceeded

EVENT_PATTERNS = {
    "signed": re.compile(r"SIGNED\s+CHAP\.?\s*(\d+)", re.I),
    "vetoed": re.compile(r"VETOED\s+MEMO\.?\s*(\d+)?", re.I),
    "delivered_to_governor": re.compile(r"DELIVERED\s+TO\s+GOVERNOR", re.I),
}
EVENT_ORDER = ["signed", "vetoed", "delivered_to_governor", "introduced"]
EVENT_LABELS = {
    "signed": "Signed into law",
    "vetoed": "Vetoed",
    "delivered_to_governor": "Delivered to the Governor",
    "introduced": "Newly introduced",
}


def bill_url(session: int, print_no: str) -> str:
    return f"https://www.nysenate.gov/legislation/bills/{session}/{print_no}"


def _items(obj) -> list:
    if isinstance(obj, dict):
        items = obj.get("items", [])
        return list(items.values()) if isinstance(items, dict) else list(items)
    return list(obj or [])


def flatten_bill(result: dict) -> dict:
    """The fields the tracker uses, from an Open Legislation bill response's `result`."""
    amendments = (result.get("amendments") or {}).get("items") or {}
    if isinstance(amendments, list):
        amendments = {a.get("version", ""): a for a in amendments}
    version = result.get("activeVersion", "")
    amend = amendments.get(version) or (amendments[sorted(amendments)[-1]] if amendments else {})
    sponsor = ((result.get("sponsor") or {}).get("member") or {})
    same_as = [s.get("printNo") or s.get("basePrintNo") for s in _items(amend.get("sameAs"))]
    return {
        "print_no": result.get("basePrintNo") or result.get("printNo", ""),
        "session": int(result.get("session") or 0),
        "title": result.get("title") or "",
        "summary": result.get("summary") or "",
        "status": ((result.get("status") or {}).get("statusDesc")) or "",
        "sponsor": sponsor.get("fullName") or sponsor.get("shortName") or "",
        "published": result.get("publishedDateTime") or "",
        "resolution": bool((result.get("billType") or {}).get("resolution")),
        "law_section": amend.get("lawSection") or "",
        "law_code": amend.get("lawCode") or "",
        "act_clause": amend.get("actClause") or "",
        "memo": amend.get("memo") or "",
        "full_text": amend.get("fullText") or "",
        "same_as": [s for s in same_as if s],
        "actions": [{"date": a.get("date", ""), "text": a.get("text", "")} for a in _items(result.get("actions"))],
    }


def events_in_window(bill: dict, start: str, end: str, wanted: list[str]) -> list[dict]:
    """Events (signed, introduced, ...) that happened to this bill between start and end (YYYY-MM-DD)."""
    found = []
    for a in bill["actions"]:
        if not (start <= a["date"] <= end):
            continue
        for kind, pat in EVENT_PATTERNS.items():
            m = pat.search(a["text"])
            if kind in wanted and m:
                found.append({"kind": kind, "date": a["date"],
                              "number": m.group(1) if m.groups() else None})
    pub = bill["published"][:10]
    if "introduced" in wanted and pub and start <= pub <= end:
        found.append({"kind": "introduced", "date": pub, "number": None})
    return found


def prefilter(bill: dict, config: dict) -> bool:
    pf = config["legislation"]["prefilter"]
    section = bill["law_section"].lower()
    if any(s.lower() in section for s in pf["law_sections"]):
        return True
    hay = f"{bill['title']} {bill['summary']} {bill['act_clause']}".lower()
    return any(k.lower() in hay for k in pf["keywords"])


def changed_bills(key: str, ua: str, since: str, until: str, cap: int, log) -> list[tuple[str, int]]:
    ids: dict[tuple[str, int], None] = {}
    offset = 1
    while True:
        resp = net.openleg(f"/bills/updates/{since}/{until}", key=key, user_agent=ua,
                           limit=1000, offset=offset, type="processed")
        result = resp.get("result") or {}
        items = _items(result)
        for it in items:
            ident = it.get("id") if isinstance(it.get("id"), dict) else it
            bp, sess = ident.get("basePrintNo"), ident.get("session")
            if bp and sess:
                ids[(bp, int(sess))] = None
        end, total = resp.get("offsetEnd") or 0, resp.get("total") or 0
        if not items or end >= total or len(ids) >= cap:
            break
        offset = end + 1
    log(f"legislation: {len(ids)} bill(s) changed since {since[:10]}")
    return list(ids)[:cap]


def searched_bills(key: str, ua: str, start: str, end: str, events: list[str], cap: int, log) -> list[tuple[str, int]]:
    """Second route to this week's bills: ask the search index directly for bills signed, vetoed
    or first published in the window, in case the change feed comes back short."""
    terms = []
    if "signed" in events:
        terms.append(f"signed:true AND status.actionDate:[{start} TO {end}]")
    if "vetoed" in events:
        terms.append(f"status.statusType:VETOED AND status.actionDate:[{start} TO {end}]")
    if "delivered_to_governor" in events:
        terms.append(f"status.statusType:DELIVERED_TO_GOV AND status.actionDate:[{start} TO {end}]")
    if "introduced" in events:
        terms.append(f"publishedDateTime:[{start} TO {end}]")
    ids: dict[tuple[str, int], None] = {}
    for term in terms:
        offset = 1
        while len(ids) < cap:
            try:
                resp = net.openleg("/bills/search", key=key, user_agent=ua, term=term,
                                   idsOnly="true", limit=1000, offset=offset)
            except net.FetchError as e:
                log(f"  search failed for '{term}': {e}")
                break
            items = _items(resp.get("result") or {})
            for it in items:
                ident = it.get("result") if isinstance(it.get("result"), dict) else it
                bp, sess = ident.get("basePrintNo"), ident.get("session")
                if bp and sess:
                    ids[(bp, int(sess))] = None
            end_i, total = resp.get("offsetEnd") or 0, resp.get("total") or 0
            if not items or end_i >= total:
                break
            offset = end_i + 1
    log(f"legislation: {len(ids)} bill(s) found by search for {start} to {end}")
    return list(ids)[:cap]


def digest(config: dict, store, ai, now: dt.datetime, key: str | None, log=print) -> dict:
    g, leg = config["general"], config["legislation"]
    ua = g["user_agent"]
    state = store.load("state.json", {})
    since = state.get("legislation_through") or (now - dt.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S")
    until = now.strftime("%Y-%m-%dT%H:%M:%S")
    record = {"generated": now.date().isoformat(), "range": [since[:10], until[:10]],
              "entries": [], "screened": 0, "error": None}
    if not key:
        record["error"] = "No Open Legislation API key is set, so legislation was skipped this week."
        return record

    reported: dict = store.load("bills_reported.json", {})
    # Proposed bills the AI could not screen last time, retried for up to three weeks.
    retry: dict = store.load("bills_retry.json", {})
    stale = (now - dt.timedelta(days=21)).date().isoformat()
    retry = {k: v for k, v in retry.items() if v.get("from", "") >= stale}
    cap = int(config["models"]["max_bills_per_digest"])
    checked = {"changed_feed": 0, "search": 0, "bills_read": 0, "read_errors": 0, "first_error": None,
               "with_events": 0, "candidates": 0, "ai_errors": 0, "first_ai_error": None,
               "official_summary": 0, "retried": len(retry)}
    record["checked"] = checked
    ids: dict[tuple[str, int], None] = {}
    feed_error = None
    try:
        for i in changed_bills(key, ua, since, until, cap, log):
            ids[i] = None
        checked["changed_feed"] = len(ids)
    except net.FetchError as e:
        feed_error = str(e)
        log(f"  change feed failed: {e}")
    found = searched_bills(key, ua, since[:10], until[:10], leg["events"], cap, log)
    checked["search"] = len(found)
    for i in found:
        ids[i] = None
    retry_from: dict[tuple[str, int], str] = {}
    for v in retry.values():
        ident = (v["print_no"], int(v["session"]))
        ids[ident] = None
        retry_from[ident] = min(v["from"], retry_from.get(ident, v["from"]))
    if not ids and feed_error:
        record["error"] = f"Could not reach the Open Legislation API: {feed_error}"
        checked["first_error"] = feed_error[:300]
        return record

    def fetch(ident):
        bp, sess = ident
        time.sleep(0.15)
        try:
            resp = net.openleg(f"/bills/{sess}/{bp}", key=key, user_agent=ua, view="no_fulltext")
            return flatten_bill(resp.get("result") or {})
        except net.FetchError as e:
            log(f"  could not fetch {bp}-{sess}: {e}")
            checked["read_errors"] += 1
            checked["first_error"] = checked["first_error"] or str(e)[:300]
            return None

    with ThreadPoolExecutor(max_workers=3) as pool:
        bills = [b for b in pool.map(fetch, list(ids)[:cap]) if b and not b["resolution"]]
    checked["bills_read"] = len(bills)

    candidates = []
    for b in bills:
        start = min(since[:10], retry_from.get((b["print_no"], int(b["session"])), since[:10]))
        evs = [e for e in events_in_window(b, start, until[:10], leg["events"])
               if f"{b['print_no']}-{b['session']}:{e['kind']}" not in reported]
        if evs:
            checked["with_events"] += 1
            first = sorted(evs, key=lambda e: EVENT_ORDER.index(e["kind"]))[0]
            signed_all = leg.get("signed_all") and first["kind"] == "signed"
            if signed_all or prefilter(b, config):
                candidates.append((b, first))
    checked["candidates"] = len(candidates)
    record["screened"] = len(candidates)
    log(f"legislation: {len(candidates)} candidate(s) after the keyword screen")
    # Signed laws first, and among them the ones that look court-related, so a tight budget goes to them.
    candidates.sort(key=lambda be: (EVENT_ORDER.index(be[1]["kind"]), not prefilter(be[0], config)))

    entries: list[dict] = []
    by_print: dict[tuple[str, str], dict] = {}
    unscreened = 0
    budget_hit = False
    topics = list(leg.get("topics") or ["Other"])

    def note_error(err) -> None:
        checked["ai_errors"] += 1
        checked["first_ai_error"] = checked["first_ai_error"] or str(err)[:300]

    def keep_for_later(b, ev) -> None:
        k = f"{b['print_no']}-{b['session']}:{ev['kind']}"
        retry[k] = {"print_no": b["print_no"], "session": b["session"], "kind": ev["kind"],
                    "from": retry.get(k, {}).get("from") or ev["date"]}

    for b, ev in candidates:
        rkey = f"{b['print_no']}-{b['session']}:{ev['kind']}"
        signed_kept = ev["kind"] == "signed" and leg.get("signed_all")
        # One entry for a Senate/Assembly pair at the same stage.
        twin = next((by_print[(base_print(s), ev["kind"])] for s in b["same_as"]
                     if (base_print(s), ev["kind"]) in by_print), None)
        if not twin and any(f"{base_print(s)}-{b['session']}:{ev['kind']}" in reported for s in b["same_as"]):
            # Its twin was already reported (in an earlier run): this is the same law, so skip it.
            reported[rkey] = until[:10]
            retry.pop(rkey, None)
            continue
        if twin:
            twin["same_as"] = sorted(set(twin["same_as"]) | {b["print_no"]})
            reported[f"{b['print_no']}-{b['session']}:{ev['kind']}"] = until[:10]
            continue
        tri = None
        if not budget_hit:
            try:
                tri = ai.triage_bill(b)
            except BudgetExceeded as e:
                log(f"  {e}; remaining bills not screened")
                budget_hit = True
            except net.AIError as e:
                log(f"  screen failed for {b['print_no']}: {e}; trying the other model")
                try:
                    tri = ai.triage_bill(b, model=config["models"]["summary"])
                except BudgetExceeded as e2:
                    log(f"  {e2}; remaining bills not screened")
                    budget_hit = True
                except net.AIError as e2:
                    log(f"  screen failed again for {b['print_no']}: {e2}")
                    note_error(e2)
        if tri is None:
            if not signed_kept:
                # A proposed bill nobody could screen: try it again next week rather than lose it.
                unscreened += 1
                keep_for_later(b, ev)
                continue
            # A signed law is always listed, with the Senate's own summary if the AI is unavailable.
            tri = {"relevant": False, "areas": [], "topic": guess_topic(b, topics), "unscreened": True}
        court = tri["relevant"]
        if not court and not (ev["kind"] == "signed" and leg.get("signed_all")):
            continue
        tail = None
        if ev["kind"] == "signed":
            try:
                full = net.openleg(f"/bills/{b['session']}/{b['print_no']}", key=key, user_agent=ua)
                tail = flatten_bill(full.get("result") or {})["full_text"][-3000:] or None
            except net.FetchError:
                pass
        stage = _stage(ev)
        official = False
        try:
            if tri.get("unscreened"):
                raise BudgetExceeded("not screened")
            # Court-system bills get the stronger model; other signed laws a shorter, cheaper write-up.
            summ = ai.summarize_bill(b, stage, tail, model=None if court else config["models"]["triage"])
        except BudgetExceeded as e:
            if not tri.get("unscreened"):
                log(f"  {e}; showing the official summary for {b['print_no']}")
                budget_hit = True
            summ = {"takeaway": "", "what_it_does": b["summary"], "effective": None}
            official = True
        except net.AIError as e:
            log(f"  summary failed for {b['print_no']}: {e}")
            note_error(e)
            summ = {"takeaway": "", "what_it_does": b["summary"], "effective": None}
            official = True
        if official:
            checked["official_summary"] += 1
        entry = {
            "print_no": b["print_no"], "session": b["session"], "url": bill_url(b["session"], b["print_no"]),
            "same_as": [s for s in b["same_as"]], "title": b["title"], "sponsor": b["sponsor"],
            "law_section": b["law_section"], "status": b["status"], "event": ev["kind"],
            "event_date": ev["date"], "chapter": ev["number"] if ev["kind"] == "signed" else None,
            "stage": stage, "areas": tri["areas"], "topic": tri.get("topic") or "Other",
            "takeaway": summ.get("takeaway") or "",
            "what_it_does": summ.get("what_it_does") or "", "effective": summ.get("effective"),
            "official_summary": official,
        }
        entries.append(entry)
        by_print[(b["print_no"], ev["kind"])] = entry
        reported[rkey] = until[:10]
        retry.pop(rkey, None)

    if not budget_hit and key:
        checked["upgraded"] = upgrade_official(config, store, ai, key, ua, topics, log)

    # Keep the "already reported" list to about two years.
    old = (now - dt.timedelta(days=760)).date().isoformat()
    store.save("bills_reported.json", {k: v for k, v in reported.items() if v >= old})
    store.save("bills_retry.json", {k: v for k, v in retry.items() if k not in reported})
    state["legislation_through"] = until
    store.save("state.json", state)
    record["entries"] = entries
    record["unscreened"] = unscreened
    record["budget_hit"] = budget_hit
    record["retry_queued"] = len([k for k in retry if k not in reported])
    record["out_of_credit"] = bool(getattr(getattr(ai, "budget", None), "out_of_credit", False))
    log(f"legislation: {len(entries)} relevant bill(s)")
    return record


def upgrade_official(config: dict, store, ai, key: str, ua: str, topics: list[str], log,
                     weeks: int = 4, limit: int = 200) -> int:
    """Replace the Senate's own summary with an AI summary for signed laws in recent digests that were
    listed that way because the AI was unavailable. Stops quietly at the weekly cap; the rest wait a week."""
    done = 0
    for week in store.weeks("legislation")[:weeks]:
        rec = store.load_week("legislation", week)
        changed = False
        for e in rec.get("entries", []):
            if not e.get("official_summary") or done >= limit:
                continue
            try:
                full = net.openleg(f"/bills/{e['session']}/{e['print_no']}", key=key, user_agent=ua)
                b = flatten_bill(full.get("result") or {})
            except net.FetchError:
                continue
            try:
                tri = ai.triage_bill(b)
                court = tri["relevant"]
                tail = (b.get("full_text") or "")[-3000:] or None
                summ = ai.summarize_bill(b, e.get("stage") or "Signed into law", tail,
                                         model=None if court else config["models"]["triage"])
            except BudgetExceeded:
                if changed:
                    store.save_week("legislation", week, rec)
                log(f"legislation: upgraded {done} earlier summaries before the weekly cap")
                return done
            except net.AIError as err:
                log(f"  upgrade failed for {e['print_no']}: {err}")
                continue
            e.update({"areas": tri["areas"], "topic": tri.get("topic") or e.get("topic") or guess_topic(b, topics),
                      "takeaway": summ.get("takeaway") or "", "what_it_does": summ.get("what_it_does") or b["summary"],
                      "effective": summ.get("effective"), "official_summary": False})
            changed = True
            done += 1
        if changed:
            store.save_week("legislation", week, rec)
    if done:
        log(f"legislation: upgraded {done} earlier summaries")
    return done


def base_print(print_no: str) -> str:
    """S5998C -> S5998: the Senate lists a twin by its amended number, but bills are keyed by the base number."""
    return re.sub(r"(?<=\d)[A-Z]$", "", print_no or "")


def guess_topic(bill: dict, topics: list[str]) -> str:
    """A topic for a bill the AI could not sort: the first topic whose words appear in its title or law."""
    hay = f"{bill.get('title', '')} {bill.get('law_section', '')}".lower()
    for t in topics:
        words = [w[:6] for w in re.findall(r"[a-z]{5,}", t.lower())]
        if any(w in hay for w in words):
            return t
    return topics[-1] if topics else "Other"


def _stage(ev: dict) -> str:
    when = dt.date.fromisoformat(ev["date"]).strftime("%b %-d, %Y")
    if ev["kind"] == "signed":
        return f"Signed {when}" + (f", Chapter {ev['number']}" if ev["number"] else "")
    if ev["kind"] == "vetoed":
        return f"Vetoed {when}" + (f" (Veto Memo {ev['number']})" if ev["number"] else "")
    if ev["kind"] == "delivered_to_governor":
        return f"Delivered to the Governor {when}"
    return f"Introduced {when}"
