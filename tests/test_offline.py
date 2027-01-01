"""Offline tests: the network and the AI are replaced with fixtures, so these run anywhere.

    python -m unittest discover -s tests
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tracker import ai as ai_mod, courts, legislation, net, render  # noqa: E402
from tracker.store import Store  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
CONFIG = tomllib.loads((ROOT / "config.toml").read_text())
CONFIG["general"]["request_delay_seconds"] = 0
CONFIG["courts"]["retry_pause_seconds"] = 0
# The live config has no backup index pages; the tests still exercise that code path.
CONFIG["courts"]["index_pages"] = [
    {"label": "App. Div., 2d Dept.", "url": "https://www.nycourts.gov/reporter/slipidx/aidxtable_2.shtml"}]

RSS_PAGE = """<html><body><h1>RSS Feeds</h1><ul>
<li><a href="rss/CourtOfAppeals.xml"><img src="rss.gif" alt="RSS"></a> Court of Appeals Decisions</li>
<li><a href="rss/CourtOfAppealsNewFilings.xml"><img src="rss.gif"></a> Court of Appeals New Filings</li>
<li><a href="rss/AD1.xml">Appellate Division, First Department, Decisions</a></li>
<li><a href="rss/AD2.xml">Appellate Division, Second Department, Decisions</a></li>
<li><a href="rss/AD3.xml">Appellate Division,
    Third Department, Decisions</a></li>
<li><a href="rss/AD4.xml">Appellate Division, Fourth Department, Decisions</a></li>
<li><a href="rss/AT1.xml">Appellate Term, First Department, Decisions</a></li>
<li><a href="rss/AT2.xml">Appellate Term, Second Department, Decisions</a></li>
</ul><a href="Decisions.shtml">Decisions</a></body></html>"""

FEED_AD3 = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>AD3</title>
<item><title>Sample Realty LLC v Example Corp.</title>
<link>https://www.nycourts.gov/reporter/current/3dseries/2026/2026_07001.shtml</link></item>
<item><title>People v Placeholder</title>
<link>https://www.nycourts.gov/reporter/3dseries/2026/2026_07002.htm</link>
<pubDate>Thu, 03 Dec 2026 10:00:00 EST</pubDate></item>
<item><title>Old v Case</title>
<link>https://www.nycourts.gov/reporter/3dseries/2025/2025_00001.htm</link>
<pubDate>Thu, 02 Jan 2025 10:00:00 EST</pubDate></item>
</channel></rss>"""

INDEX_AD2 = """<html><body><h2>Cases Decided December 2, 2026</h2>
<table><tr><th>Title</th><th>Judge</th><th>Docket No.</th><th>Slip Opinion No.</th></tr>
<tr><td><a href="/reporter/3dseries/2026/2026_06900.htm">Matter of Child A. (Parent B.)</a></td><td></td><td>2024-01234</td><td>2026 NY Slip Op 06900</td></tr>
<tr><td><a href="/reporter/3dseries/2026/2026_06901.htm">Demo Bank, N.A. v Homeowner</a></td><td></td><td>2023-05555</td><td>2026 NY Slip Op 06901</td></tr>
</table></body></html>"""


def decision_page(title, body):
    return f"<html><head><title>{title} (2026 NY Slip Op 07001)</title></head><body><p>{body}</p></body></html>"


PAGES = {
    "https://www.nycourts.gov/reporter/current/3dseries/2026/2026_07001.shtml": decision_page(
        "Sample Realty LLC v Example Corp.",
        "Decided and Entered: December 3, 2026. Appeal from an order of the Supreme Court (Albany County), "
        "which denied defendant's motion for summary judgment. A defendant moving for summary judgment on a "
        "notice-based claim must establish that it neither created nor had notice of the condition. "
        "ORDERED that the order is reversed. Smith, J., dissents and would affirm."),
    "https://www.nycourts.gov/reporter/3dseries/2026/2026_07002.htm": decision_page(
        "People v Placeholder", "Appeal from a judgment of the County Court convicting defendant. Affirmed."),
    "https://www.nycourts.gov/reporter/3dseries/2026/2026_06900.htm": decision_page(
        "Matter of Child A.", "Appeal from an order of the Family Court. Affirmed."),
    "https://www.nycourts.gov/reporter/3dseries/2026/2026_06901.htm": decision_page(
        "Demo Bank, N.A. v Homeowner", "Decided December 2, 2026. Appeal in a mortgage foreclosure action. "
        "ORDERED that the order is affirmed."),
}


def fake_get_text(url, **_):
    if url.endswith("RSS.shtml"):
        return RSS_PAGE
    if url.endswith("AD3.xml"):
        return FEED_AD3
    if url.endswith(".xml"):
        return '<?xml version="1.0"?><rss version="2.0"><channel></channel></rss>'
    if "aidxtable_2" in url:
        return INDEX_AD2
    if "aidxtable" in url:
        raise net.FetchError(f"{url}: HTTP Error 404")
    if url in PAGES:
        return PAGES[url]
    raise net.FetchError(f"{url}: not in fixtures")


class FakeAI:
    calls = 0

    def triage_decision(self, title, court, text, model=None):
        cat = "civil"
        if "County Court convicting" in text:
            cat = "criminal"
        elif "Family Court" in text:
            cat = "family_court"
        rev = "reversed" in text
        ctype = ("Criminal: Other" if cat == "criminal" else
                 "Real Property & Foreclosure" if "foreclosure" in text else "Torts & Personal Injury")
        return {"category": cat, "case_type": ctype,
                "disposition": "reversed" if rev else "affirmed", "is_full_opinion": False,
                "has_dissent": "dissents" in text, "sets_standard": False,
                "one_line": f"One-line summary of {title}."}

    def summarize_decision(self, title, court, text):
        quote = "A defendant moving for summary judgment on a notice-based claim must establish that it neither created nor had notice of the condition."
        bad = "This sentence is not in the decision at all, and must be dropped."
        return {"takeaway": "Movant must show lack of notice.", "background": "Slip and fall.",
                "holding": "Reversed.", "quote": quote if "Sample" in title else bad,
                "quote_verified": ai_mod.appears_in(quote if "Sample" in title else bad, text),
                "dissent": "Would affirm.", "authorities": ["CPLR 3212 (b)"],
                "standard": {"status": "new" if "Sample" in title else "applied",
                             "note": "Movants must show lack of notice." if "Sample" in title else ""}}

    def triage_bill(self, bill):
        rel = "court" in (bill["title"] + bill["law_section"]).lower()
        return {"relevant": rel, "areas": ["Court system"] if rel else [], "reason": "test",
                "topic": "Court of Claims & Claims Against the State" if rel else "Other"}

    def summarize_bill(self, bill, stage, tail, model=None):
        eff = "This act shall take effect on the ninetieth day after it shall have become a law."
        return {"takeaway": "Extends the time to file a claim.", "what_it_does": "Amends section 10.",
                "effective": eff if tail and ai_mod.appears_in(eff, tail) else None}


def bill_result(print_no, title, law_section, published, actions, same_as=(), full_text=""):
    return {"result": {
        "basePrintNo": print_no, "printNo": print_no, "session": 2025, "title": title, "summary": "",
        "publishedDateTime": published, "activeVersion": "", "billType": {"resolution": False},
        "status": {"statusDesc": "In Committee"}, "sponsor": {"member": {"fullName": "Test Sponsor"}},
        "amendments": {"items": {"": {"lawSection": law_section, "lawCode": "", "actClause": "AN ACT", "memo": "",
                                      "fullText": full_text,
                                      "sameAs": {"items": [{"basePrintNo": s, "printNo": s} for s in same_as]}}}},
        "actions": {"items": [{"date": d, "text": t} for d, t in actions]},
    }}


BILLS = {
    "S100": bill_result("S100", "Relates to the time to file a claim in the court of claims", "Court of Claims Act",
                        "2025-03-01T10:00:00", [("2025-03-01", "REFERRED TO JUDICIARY"), ("2026-12-02", "SIGNED CHAP.611")],
                        full_text="Section 1. ... S 2. This act shall take effect on the ninetieth day after it shall have become a law."),
    "S200": bill_result("S200", "Relates to claims in the court of claims for wrongful confinement", "Court of Claims Act",
                        "2026-12-01T09:00:00", [("2026-12-01", "REFERRED TO FINANCE")], same_as=["A300"]),
    "A300": bill_result("A300", "Relates to claims in the court of claims for wrongful confinement", "Court of Claims Act",
                        "2026-12-01T11:00:00", [("2026-12-01", "REFERRED TO JUDICIARY")], same_as=["S200"]),
    "S400": bill_result("S400", "Designates a state bird", "Executive Law", "2026-12-02T09:00:00",
                        [("2026-12-02", "REFERRED TO RULES")]),
    "S500": bill_result("S500", "Designates the state muffin", "Executive Law", "2025-02-01T09:00:00",
                        [("2025-02-01", "REFERRED TO RULES"), ("2026-12-03", "SIGNED CHAP.700")]),
}


FEED_EMPTY = {"on": False}


def fake_openleg(path, *, key, user_agent, **params):
    if path.startswith("/bills/updates/"):
        items = [] if FEED_EMPTY["on"] else [{"id": {"basePrintNo": p, "session": 2025}} for p in BILLS]
        return {"result": {"items": items}, "total": len(items), "offsetEnd": len(items)}
    if path == "/bills/search":
        items = [{"result": {"basePrintNo": p, "session": 2025}} for p in BILLS]
        return {"result": {"items": items}, "total": len(items), "offsetEnd": len(items)}
    print_no = path.rsplit("/", 1)[-1]
    return BILLS[print_no]


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self._orig = (net.get_text, net.openleg)
        net.get_text = fake_get_text
        net.openleg = fake_openleg
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name))
        self.today = dt.date(2026, 12, 5)

    def tearDown(self):
        net.get_text, net.openleg = self._orig
        self.tmp.cleanup()

    def test_feed_discovery_avoids_appellate_term(self):
        feeds = courts.discover_feeds(RSS_PAGE, "https://www.nycourts.gov/reporter/RSS.shtml", CONFIG["courts"]["feeds"])
        self.assertEqual(feeds["App. Div., 1st Dept."], "https://www.nycourts.gov/reporter/rss/AD1.xml")
        self.assertEqual(feeds["App. Div., 3d Dept."], "https://www.nycourts.gov/reporter/rss/AD3.xml")
        self.assertEqual(feeds["Court of Appeals"], "https://www.nycourts.gov/reporter/rss/CourtOfAppeals.xml")
        self.assertEqual(len(feeds), 5)

    def test_feed_discovery_table_layout(self):
        page = ("<table>"
                "<tr><td>Court of Appeals Decisions</td><td><a href='/rss/coa.xml'><img alt='rss'></a></td></tr>"
                "<tr><td>Court of Appeals New Filings</td><td><a href='/rss/coanf.xml'><img alt='rss'></a></td></tr>"
                "<tr><td>Appellate Term, First Department, Decisions</td><td><a href='/rss/at1.xml'>RSS</a></td></tr>"
                "<tr><td>Appellate Division, First Department, Decisions</td><td><a href='/rss/ad1.xml'>RSS</a></td></tr>"
                "</table>")
        feeds = courts.discover_feeds(page, "https://www.nycourts.gov/reporter/RSS.shtml", CONFIG["courts"]["feeds"])
        self.assertEqual(feeds["Court of Appeals"], "https://www.nycourts.gov/rss/coa.xml")
        self.assertEqual(feeds["App. Div., 1st Dept."], "https://www.nycourts.gov/rss/ad1.xml")

    def test_index_page(self):
        rows = courts.parse_index_page(INDEX_AD2, "https://www.nycourts.gov/reporter/slipidx/aidxtable_2.shtml")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["date"], "2026-12-02")
        self.assertEqual(rows[1]["docket"], "2023-05555")
        self.assertEqual(courts.slip_id(rows[1]["link"]), "2026_06901")

    def test_collect_then_digest(self):
        rep = courts.collect(CONFIG, self.store, self.today, log=lambda *_: None)
        self.assertEqual(rep["new"], 4)  # old 2025 case skipped by lookback
        again = courts.collect(CONFIG, self.store, self.today, log=lambda *_: None)
        self.assertEqual(again["new"], 0)  # no duplicates
        rec = courts.digest(CONFIG, self.store, FakeAI(), self.today, log=lambda *_: None)
        names = {e["name"]: e for e in rec["entries"]}
        self.assertEqual(set(names), {"Sample Realty LLC v Example Corp.", "Demo Bank, N.A. v Homeowner",
                                      "Matter of Child A. (Parent B.)", "People v Placeholder"})  # every decision
        self.assertEqual(names["Matter of Child A. (Parent B.)"]["category"], "family_court")
        self.assertEqual(names["People v Placeholder"]["case_type"], "Criminal: Other")
        self.assertEqual(rec["excluded"], {})
        sample = names["Sample Realty LLC v Example Corp."]
        self.assertIsNotNone(sample["full"])  # reversed + dissent => full write-up
        self.assertEqual(sample["decided"], "2026-12-03")
        self.assertIsNone(names["Demo Bank, N.A. v Homeowner"]["full"])  # routine affirmance => one line
        self.assertEqual(self.store.load("decisions_queue.json", None), [])

    def test_failed_ai_call_is_retried(self):
        class Flaky(FakeAI):
            seen = set()
            def triage_decision(self, title, court, text, model=None):
                if title not in self.seen:
                    self.seen.add(title)
                    raise net.AIError("HTTP 429: rate limited")
                return super().triage_decision(title, court, text, model)
        courts.collect(CONFIG, self.store, self.today, log=lambda *_: None)
        rec = courts.digest(CONFIG, self.store, Flaky(), self.today, log=lambda *_: None)
        self.assertEqual(len(rec["entries"]), 4)
        self.assertEqual(rec["carried_over"], 0)

    def test_same_day_digests_merge(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("runmod", ROOT / "run.py")
        runmod = importlib.util.module_from_spec(spec); spec.loader.exec_module(runmod)
        first = {"entries": [{"id": "a"}, {"id": "b"}], "excluded": {"criminal": 5, "family_court": 3},
                 "range": ["2026-12-01", "2026-12-04"], "carried_over": 23}
        second = {"entries": [{"id": "c"}, {"id": "b"}], "excluded": {"criminal": 2},
                  "range": ["2026-11-26", "2026-12-03"], "carried_over": 14}
        m = runmod.merge_records(first, second)
        self.assertEqual([e["id"] for e in m["entries"]], ["a", "c", "b"])
        self.assertEqual(m["excluded"], {"criminal": 7, "family_court": 3})
        self.assertEqual(m["range"], ["2026-11-26", "2026-12-04"])
        self.assertEqual(m["carried_over"], 14)
        self.assertEqual(runmod.merge_records({}, second), second)

    def test_search_finds_bills_when_feed_is_empty(self):
        FEED_EMPTY["on"] = True
        try:
            rec = legislation.digest(CONFIG, self.store, FakeAI(), dt.datetime(2026, 12, 5, 7), key="k", log=lambda *_: None)
        finally:
            FEED_EMPTY["on"] = False
        self.assertEqual(rec["checked"]["changed_feed"], 0)
        self.assertEqual(rec["checked"]["search"], len(BILLS))
        self.assertIn("S100", {e["print_no"] for e in rec["entries"]})
        self.assertEqual(rec["entries"][0]["topic"], "Court of Claims & Claims Against the State")

    def test_unsortable_decision_still_listed(self):
        class Refuses(FakeAI):
            def triage_decision(self, title, court, text, model=None):
                raise net.RefusalError("the AI declined to process this text", {})
        courts.collect(CONFIG, self.store, self.today, log=lambda *_: None)
        rec = courts.digest(CONFIG, self.store, Refuses(), self.today, log=lambda *_: None)
        by = {e["name"]: e for e in rec["entries"]}
        self.assertEqual(by["Sample Realty LLC v Example Corp."]["category"], "unsorted")
        self.assertIn("declined", by["Sample Realty LLC v Example Corp."]["error"])
        self.assertEqual(by["People v Placeholder"]["category"], "unsorted")   # criminal cases covered too
        self.assertEqual(rec["carried_over"], 0)
        # With criminal cases switched off in the settings, a criminal-titled case is left out instead.
        cfg = json.loads(json.dumps(CONFIG)); cfg["courts"]["scope"]["exclude"] = ["criminal"]
        store2 = Store(Path(self.tmp.name) / "second")
        courts.collect(cfg, store2, self.today, log=lambda *_: None)
        rec2 = courts.digest(cfg, store2, Refuses(), self.today, log=lambda *_: None)
        self.assertNotIn("People v Placeholder", {e["name"] for e in rec2["entries"]})
        self.assertEqual(rec2["excluded"].get("criminal"), 1)

    def test_new_standard_gets_full_writeup_even_when_affirmed(self):
        class Flags(FakeAI):
            def triage_decision(self, title, court, text, model=None):
                out = super().triage_decision(title, court, text, model)
                out["sets_standard"] = "Demo Bank" in title
                return out
        courts.collect(CONFIG, self.store, self.today, log=lambda *_: None)
        rec = courts.digest(CONFIG, self.store, Flags(), self.today, log=lambda *_: None)
        demo = next(e for e in rec["entries"] if e["name"].startswith("Demo Bank"))
        self.assertEqual(demo["disposition"], "affirmed")
        self.assertTrue(demo["sets_standard"])
        self.assertIsNotNone(demo["full"])

    def test_signals_reach_triage_prompt(self):
        from tracker.budget import Budget
        seen = {}
        def capture(model, system, prompt, *, api_key, max_tokens=1500, retries=5):
            seen["prompt"] = prompt
            return json.dumps({"category": "civil", "case_type": "Other Civil", "disposition": "affirmed",
                               "is_full_opinion": False, "has_dissent": False, "sets_standard": True,
                               "one_line": "x"}), {"input_tokens": 10, "output_tokens": 10}
        orig = net.claude
        net.claude = capture
        try:
            bot = ai_mod.AI(CONFIG, "k", Budget(CONFIG, self.store, self.today))
            out = bot.triage_decision("A v B", "App. Div., 3d Dept.", "This is an issue of first impression. We now hold that X.")
        finally:
            net.claude = orig
        self.assertTrue(out["sets_standard"])
        self.assertIn("first impression", seen["prompt"])
        self.assertIn("we now hold", seen["prompt"])

    def test_quote_check(self):
        text = "The court held that a party must show notice. Other words follow."
        self.assertTrue(ai_mod.appears_in("the court held that a party   must show notice.", text))
        self.assertFalse(ai_mod.appears_in("The court held something it never said here.", text))

    def test_legislation(self):
        now = dt.datetime(2026, 12, 5, 7, 0)
        rec = legislation.digest(CONFIG, self.store, FakeAI(), now, key="k", log=lambda *_: None)
        by = {e["print_no"]: e for e in rec["entries"]}
        self.assertIn("S100", by)
        self.assertEqual(by["S100"]["event"], "signed")
        self.assertEqual(by["S100"]["chapter"], "611")
        self.assertTrue(by["S100"]["effective"].startswith("This act shall take effect"))
        self.assertIn("S200", by)  # introduced, with A300 merged in
        self.assertIn("A300", by["S200"]["same_as"])
        self.assertNotIn("A300", by)
        self.assertNotIn("S400", by)  # introduced, not about the courts: left out
        self.assertIn("S500", by)     # signed law, not about the courts: still reported
        self.assertEqual(by["S500"]["areas"], [])
        self.assertIn("Court system", by["S100"]["areas"])
        # A second run the same week reports nothing twice.
        rec2 = legislation.digest(CONFIG, self.store, FakeAI(), now + dt.timedelta(hours=1), key="k", log=lambda *_: None)
        self.assertEqual(rec2["entries"], [])

    def test_twins_listed_by_amended_number_merge(self):
        self.assertEqual(legislation.base_print("A1566B"), "A1566")
        self.assertEqual(legislation.base_print("S900"), "S900")

    def test_legislation_survives_ai_failures(self):
        """A failed AI call must never drop a signed law, and an unscreened proposed bill is retried next run."""
        class FlakyAI(FakeAI):
            fail = True
            def triage_bill(self, bill, model=None):
                if self.fail:
                    raise net.AIError("HTTP 400: something went wrong")
                return FakeAI.triage_bill(self, bill)
        now = dt.datetime(2026, 12, 5, 7, 0)
        rec = legislation.digest(CONFIG, self.store, FlakyAI(), now, key="k", log=lambda *_: None)
        by = {e["print_no"]: e for e in rec["entries"]}
        self.assertIn("S100", by)                       # signed laws are still listed...
        self.assertIn("S500", by)
        self.assertTrue(by["S100"]["official_summary"])  # ...with the Senate's own summary
        self.assertNotIn("S200", by)                     # the proposed bill could not be screened
        self.assertEqual(rec["retry_queued"], 2)        # S200 and its Assembly twin A300
        self.assertGreater(rec["checked"]["ai_errors"], 0)
        self.assertIn("something went wrong", rec["checked"]["first_ai_error"])
        # Next week the AI works again: the queued bill is screened even though its date is now outside the window.
        good = FlakyAI(); good.fail = False
        rec2 = legislation.digest(CONFIG, self.store, good, now + dt.timedelta(days=7), key="k", log=lambda *_: None)
        by2 = {e["print_no"]: e for e in rec2["entries"]}
        self.assertIn("S200", by2)
        self.assertNotIn("S100", by2)                    # signed laws are not reported twice
        self.assertEqual(rec2["retry_queued"], 0)

    def test_out_of_credit_stops_ai_but_keeps_signed_laws(self):
        from tracker.budget import Budget
        orig = net.claude
        calls = []
        def broke(model, system, prompt, **kw):
            calls.append(model)
            raise net.CreditError("HTTP 400: Your credit balance is too low to access the Anthropic API.")
        net.claude = broke
        try:
            budget = Budget(CONFIG, self.store, self.today)
            bot = ai_mod.AI(CONFIG, "k", budget)
            rec = legislation.digest(CONFIG, self.store, bot, dt.datetime(2026, 12, 5, 7, 0), key="k", log=lambda *_: None)
        finally:
            net.claude = orig
        by = {e["print_no"]: e for e in rec["entries"]}
        self.assertTrue(rec["out_of_credit"])
        self.assertIn("S100", by)
        self.assertIn("S500", by)
        self.assertEqual(len(calls), 1)                  # one failed call, then no more attempts
        self.store.save_week("legislation", "2026-12-05", rec)
        render.write_site(self.store, CONFIG)
        page_ = (self.store.docs / "legislation.html").read_text()
        self.assertIn("ran out of credit", page_)
        self.assertIn("Official summary", page_)

    def test_cut_off_reply_is_retried_with_more_room(self):
        from tracker.budget import Budget
        orig = net.claude
        seen = []
        def flaky(model, system, prompt, *, api_key, max_tokens=1500, retries=7):
            seen.append(max_tokens)
            if len(seen) == 1:
                return '{"relevant": true, "areas": ["Cou', {"input_tokens": 100, "output_tokens": 10, "stop_reason": "max_tokens"}
            return '{"relevant": false, "areas": [], "topic": "Other", "reason": "x"}', {"input_tokens": 100, "output_tokens": 20, "stop_reason": "end_turn"}
        net.claude = flaky
        try:
            bot = ai_mod.AI(CONFIG, "k", Budget(CONFIG, self.store, self.today))
            out = bot.triage_bill({"print_no": "S1", "session": 2025, "title": "t", "law_section": "", "law_code": "", "summary": ""})
        finally:
            net.claude = orig
        self.assertEqual(out["relevant"], False)
        self.assertEqual(seen[1], seen[0] * 2)

    def test_unreadable_reply_error_says_why(self):
        from tracker.budget import Budget
        orig = net.claude
        net.claude = lambda *a, **k: ("I cannot tell from this.", {"input_tokens": 50, "output_tokens": 5, "stop_reason": "end_turn"})
        try:
            bot = ai_mod.AI(CONFIG, "k", Budget(CONFIG, self.store, self.today))
            with self.assertRaises(net.AIError) as cm:
                bot.triage_bill({"print_no": "S1", "session": 2025, "title": "t", "law_section": "", "law_code": "", "summary": ""})
        finally:
            net.claude = orig
        self.assertIn("I cannot tell", str(cm.exception))
        self.assertIn("end_turn", str(cm.exception))

    def test_official_summaries_are_upgraded_later(self):
        earlier = {"kind": "legislation", "entries": [{
            "print_no": "S100", "session": 2025, "url": "u", "same_as": [], "title": "Court of claims filing time",
            "sponsor": "", "law_section": "Court of Claims Act", "status": "", "event": "signed", "event_date": "2026-11-20",
            "chapter": "600", "stage": "Signed into law", "areas": [], "topic": "Other", "takeaway": "",
            "what_it_does": "Senate summary.", "effective": None, "official_summary": True}]}
        self.store.save_week("legislation", "2026-11-21", earlier)
        legislation.digest(CONFIG, self.store, FakeAI(), dt.datetime(2026, 12, 5, 7, 0), key="k", log=lambda *_: None)
        e = self.store.load_week("legislation", "2026-11-21")["entries"][0]
        self.assertFalse(e["official_summary"])
        self.assertEqual(e["takeaway"], "Extends the time to file a claim.")

    def test_render(self):
        courts.collect(CONFIG, self.store, self.today, log=lambda *_: None)
        self.store.save_week("decisions", "2026-12-05", courts.digest(CONFIG, self.store, FakeAI(), self.today, log=lambda *_: None))
        self.store.save_week("legislation", "2026-12-05", legislation.digest(
            CONFIG, self.store, FakeAI(), dt.datetime(2026, 12, 5, 7), key="k", log=lambda *_: None))
        written = render.write_site(self.store, CONFIG)
        docs = self.store.docs
        for page_ in ("index.html", "decisions.html", "legislation.html", "archive.html", "search.html",
                      "search.js", "search-index.json", "sw.js", "manifest.webmanifest"):
            self.assertIn(page_, written)
        home = (docs / "index.html").read_text()
        self.assertIn('class="masthead">Hear Ye<em>!</em>', home)
        self.assertIn("The Weekly New York Appellate Digest", home)
        self.assertIn('class="brand-name">Hear Ye<em>!</em>', home)                 # header masthead on every page
        self.assertIn('apple-mobile-web-app-title" content="Hear Ye!"', home)
        self.assertIn("New standard", home)                                    # standard badge on key decisions
        self.assertIn('href="decisions.html#court-of-appeals"', home)
        self.assertIn('href="decisions.html#third-department"', home)
        self.assertIn("Sample Realty LLC v Example Corp.", home)           # key decision on the landing page
        self.assertIn('action="search.html"', home)
        self.assertIn("civil, criminal, Family Court, Court of Claims and more", home)
        self.assertIn("bills signed into law", home)
        dec = (docs / "decisions.html").read_text()
        order = [dec.index(f'id="{s_}"') for s_ in ("court-of-appeals", "first-department", "second-department",
                                                     "third-department", "fourth-department")]
        self.assertEqual(order, sorted(order))                              # courts in order
        self.assertIn('class="jumpbar"', dec)
        self.assertIn('id="d-2026_07001"', dec)
        self.assertIn("New and changed standards this week", dec)
        self.assertIn("Movants must show lack of notice.", dec)
        self.assertIn('id="third-department-torts-personal-injury"', dec)      # case-type anchor inside a court
        self.assertIn("2026 NY Slip Op 07001", dec)
        self.assertIn("Reversed", dec)
        self.assertIn("People v Placeholder", dec)                             # criminal decisions now covered
        self.assertIn("Matter of Child A.", dec)
        leg = (docs / "legislation.html").read_text()
        self.assertIn("S200 / A300", leg)
        self.assertIn("Chapter 611", leg)
        self.assertIn('id="t-court-of-claims-claims-against-the-state"', leg)   # grouped by topic
        arch = (docs / "archive.html").read_text()
        for s_ in ("a-court-of-appeals", "a-first-department", "a-fourth-department", "a-legislation"):
            self.assertIn(f'id="{s_}"', arch)
        self.assertIn('href="decisions/2026-12-05.html#third-department"', arch)
        idx = json.loads((docs / "search-index.json").read_text())
        self.assertIn("2026_07001", {r["i"] for r in idx["d"]})
        self.assertIn("S100-2025", {r["k"] for r in idx["b"]})
        manifest = json.loads((docs / "manifest.webmanifest").read_text())
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["short_name"], "Hear Ye!")
        for icon in manifest["icons"]:
            self.assertTrue((docs / icon["src"]).exists(), icon["src"])
        self.assertIn('rel="apple-touch-icon" href="icons/apple-touch-icon.png"', home)
        self.assertIn('register("sw.js")', home)
        week = (docs / "decisions" / "2026-12-05.html").read_text()
        self.assertIn('href="../manifest.webmanifest"', week)
        self.assertIn('register("../sw.js")', week)
        self.assertIn('class="tabbar"', week)


def fake_claude(model, system, prompt, *, api_key, max_tokens=1500, retries=5):
    """Stands in for the Anthropic API: plausible JSON plus token counts like the real API's."""
    usage = {"input_tokens": int((len(system) + len(prompt)) / 3.8), "output_tokens": min(max_tokens, 300)}
    if "Allowed values" in prompt:  # decision triage
        body = prompt.split("<decision>")[-1]
        crim = "County Court convicting" in body
        fam = "Family Court" in body
        reply = {"category": "criminal" if crim else "family_court" if fam else "civil",
                 "case_type": "Torts & Personal Injury", "disposition": "reversed" if "reversed" in body else "affirmed",
                 "is_full_opinion": False, "has_dissent": "dissents" in body, "one_line": "One line."}
    elif "Summarize this" in prompt:
        reply = {"takeaway": "T.", "background": "B.", "holding": "H.", "quote": None, "dissent": None, "authorities": []}
    elif "A bill is relevant only if" in prompt:
        reply = {"relevant": "court of claims" in prompt.lower(), "areas": ["Court system"], "reason": "x",
                 "topic": "Court of Claims & Claims Against the State"}
    else:
        reply = {"takeaway": "T.", "what_it_does": "W.", "effective": None}
    return json.dumps(reply), usage


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self._orig = (net.get_text, net.openleg, net.claude)
        net.get_text, net.openleg, net.claude = fake_get_text, fake_openleg, fake_claude
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name))
        self.today = dt.date(2026, 12, 5)

    def tearDown(self):
        net.get_text, net.openleg, net.claude = self._orig
        self.tmp.cleanup()

    def cfg(self, weekly):
        c = json.loads(json.dumps(CONFIG))
        c["budget"]["weekly_usd"] = weekly
        return c

    def test_never_passes_cap(self):
        from tracker.budget import Budget, BudgetExceeded
        cfg = self.cfg(0.01)
        b = Budget(cfg, self.store, self.today)
        bot = ai_mod.AI(cfg, "k", b)
        text = "word " * 4000
        n = 0
        with self.assertRaises(BudgetExceeded):
            for _ in range(10_000):
                bot.summarize_decision("Case", "App. Div., 3d Dept.", text)
                n += 1
        self.assertGreater(n, 0)
        self.assertLessEqual(b.spent, 0.01)

    def test_falls_back_to_cheaper_model(self):
        from tracker.budget import Budget
        cfg = self.cfg(0.004)  # too little for a long Sonnet write-up, enough for Haiku
        b = Budget(cfg, self.store, self.today)
        out = ai_mod.AI(cfg, "k", b).summarize_decision("Case", "Court of Appeals", "word " * 3000)
        self.assertEqual(out["model"], "claude-haiku-5-5")
        self.assertTrue(out["economy"])

    def test_spend_shared_within_week_and_resets(self):
        from tracker.budget import Budget
        cfg = self.cfg(2.0)
        b1 = Budget(cfg, self.store, self.today)
        b1.record("claude-sonnet-5-5", {"input_tokens": 100_000, "output_tokens": 10_000})  # $0.30
        b2 = Budget(cfg, self.store, self.today + dt.timedelta(days=1))  # Sunday, same ISO week
        self.assertAlmostEqual(b2.spent, 0.30, places=4)
        b3 = Budget(cfg, self.store, self.today + dt.timedelta(days=2))  # Monday, new week
        self.assertEqual(b3.spent, 0.0)

    def test_full_digest_respects_cap_and_reserve(self):
        from tracker.budget import Budget
        cfg = self.cfg(2.0)
        b = Budget(cfg, self.store, self.today)
        bot = ai_mod.AI(cfg, "k", b)
        courts.collect(cfg, self.store, self.today, log=lambda *_: None)
        b.ceiling = b.limit - b.reserve
        rec = courts.digest(cfg, self.store, bot, self.today, log=lambda *_: None)
        self.assertLessEqual(b.spent, 1.60)
        b.ceiling = b.limit
        legislation.digest(cfg, self.store, bot, dt.datetime(2026, 12, 5, 7), key="k", log=lambda *_: None)
        self.assertLessEqual(b.spent, 2.0)
        self.assertTrue(any(e["full"] for e in rec["entries"]))

    def test_cap_reached_marks_skipped(self):
        from tracker.budget import Budget
        cfg = self.cfg(0.0006)  # room for triage only
        cfg["budget"]["legislation_reserve_usd"] = 0
        cfg["budget"]["fallback_to_triage_model"] = False
        b = Budget(cfg, self.store, self.today)
        courts.collect(cfg, self.store, self.today, log=lambda *_: None)
        rec = courts.digest(cfg, self.store, ai_mod.AI(cfg, "k", b), self.today, log=lambda *_: None)
        self.assertTrue(rec["budget_hit"])
        self.assertLessEqual(b.spent, 0.0006)
        rec["spend"] = b.summary()
        html_ = render.decisions_body(rec, cfg["courts"]["scope"]["case_types"])
        self.assertIn("weekly cap was reached", html_)


if __name__ == "__main__":
    unittest.main()
