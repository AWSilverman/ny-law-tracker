"""Prompts and calls to Claude. Every summary is checked against the source text where it can be."""
from __future__ import annotations

import re

from . import net
from .budget import Budget, BudgetExceeded  # noqa: F401  (re-exported for callers)

DECISION_CATEGORIES = [
    "civil", "criminal", "family_court", "court_of_claims",
    "attorney_discipline", "admin_benefits", "surrogate", "other",
]
DISPOSITIONS = ["affirmed", "reversed", "modified", "dismissed", "other"]
STANDARD_STATUSES = ["new", "changed", "clarified", "applied"]
# Phrases courts use when they make or move a rule; counted in the full text and passed to triage,
# which otherwise sees only the beginning and end of a long opinion.
SIGNAL_PATTERNS = {
    "first impression": r"first impression",
    "we now hold": r"\bwe (?:now )?hold\b",
    "overrule": r"\boverrul",
    "decline to follow": r"declin\w* to follow",
    "no longer be followed": r"no longer (?:be )?follow",
    "conflict/split among Departments": r"(?:conflict|split) (?:among|between) the (?:Departments|Appellate Divisions)",
    "we adopt": r"\bwe adopt\b",
    "clarify": r"\b(?:to|we) clarify\b",
    "abrogated": r"\babrogat",
    "as amended": r"\bas amended\b",
}

TRIAGE_SYSTEM = (
    "You sort New York appellate decisions for a trial judge's weekly reading list. "
    "Answer with one JSON object and nothing else."
)

TRIAGE_PROMPT = """Decision: {title}
Court: {court}
Hint: the word "dissent" appears {dissent_hits} time(s) in the full text, which runs about {words} words.
Phrases found in the full text that often signal a new or changed rule: {signals}

Allowed values
category: civil | criminal | family_court | court_of_claims | attorney_discipline | admin_benefits | surrogate | other
  criminal: prosecutions, CPL 440 motions, SORA, youthful offender, habeas corpus from criminal custody
  family_court: any Family Court proceeding (custody, visitation, neglect, abuse, support, PINS, juvenile delinquency, family offense, adoption, termination of parental rights)
  court_of_claims: an appeal from the Court of Claims, or any claim against the State heard there
  attorney_discipline: attorney discipline, reinstatement or admission matters
  admin_benefits: Workers' Compensation Board, Unemployment Insurance Appeal Board and similar benefit-agency appeals
  surrogate: Surrogate's Court proceedings
  civil: every other civil action or proceeding, including Supreme Court matrimonial actions, CPLR article 78 proceedings, Election Law proceedings, Mental Hygiene Law article 81, and civil enforcement actions brought by the People
  other: fits none of these
case_type: one of {case_types}
disposition: affirmed | reversed | modified | dismissed | other
is_full_opinion: true for a signed opinion of the court, false for an unsigned memorandum or decision and order
has_dissent: true only if a member of this court dissents in this case (ignore dissents quoted from other cases)
sets_standard: true only if this court announces, adopts, overrules, modifies or departs from a legal rule, test or standard; decides an issue of first impression; resolves a conflict among the Departments; or construes a statute or amendment for the first time. Applying settled law to new facts is false.

Reply with:
{{"category": "...", "case_type": "...", "disposition": "...", "is_full_opinion": false, "has_dissent": false, "sets_standard": false, "one_line": "At most 30 words: what the court decided and why. Plain English, no citations."}}

<decision>
{text}
</decision>"""

SUMMARY_SYSTEM = (
    "You write case summaries for a New York trial judge. Accuracy matters more than style: "
    "state only what the decision itself says, use no outside knowledge, and invent no citations. "
    "Answer with one JSON object and nothing else."
)

SUMMARY_PROMPT = """Summarize this {court} decision: {title}.

Reply with:
{{
 "takeaway": "One or two sentences: the rule or principle a trial judge should take from this decision, stated so it can be applied in other cases.",
 "background": "Two or three sentences: the essential facts and how the case reached this court.",
 "holding": "One or two sentences: what the court held and what it did with the order or judgment below.",
 "quote": "The single sentence from the decision that best states its holding, copied exactly, character for character.",
 "dissent": "One sentence on the dissent's position, or null if there is no dissent.",
 "authorities": ["Up to four statutes or rules the decision turns on, written as the decision cites them. Empty list if none."],
 "standard": {{"status": "new | changed | clarified | applied", "note": "One sentence stating the rule as the court announced it, or how it changed the earlier rule. Empty if status is applied."}}
}}
For standard.status use: new = a rule, test or standard this court announces for the first time, including issues of first impression; changed = the court overrules, modifies, departs from or resolves a conflict over an existing rule; clarified = the court restates or refines an existing rule in a way that settles an open question; applied = settled law applied to these facts.

<decision>
{text}
</decision>"""

BILL_TRIAGE_SYSTEM = (
    "You screen New York bills for a judge who follows legislation in three areas. "
    "Answer with one JSON object and nothing else."
)

BILL_TRIAGE_PROMPT = """Areas
{areas}

Bill {print_no} ({session}-{session_end} session)
Title: {title}
Law section: {law_section}
Law code: {law_code}
Summary: {summary}

Topics: {topics}

A bill is relevant only if it would change law or practice within an area, not merely mention a court or agency in passing. If the summary is blank, decide from the title and law section.
Reply with: {{"relevant": true, "areas": ["zero or more area names, exactly as written above"], "topic": "the one topic above that fits best", "reason": "under 15 words"}}"""

BILL_SUMMARY_SYSTEM = (
    "You brief a New York judge on legislation. State only what the bill materials say, "
    "use no outside knowledge, and do not speculate about passage. Answer with one JSON object and nothing else."
)

BILL_SUMMARY_PROMPT = """Bill {print_no} ({session}-{session_end} session), {stage}
Title: {title}
Act clause: {act_clause}
Law section: {law_section}
Law code: {law_code}
Sponsor: {sponsor}
Summary: {summary}

Sponsor's memo (may be cut short):
<memo>
{memo}
</memo>
{text_block}
Reply with:
{{
 "takeaway": "One sentence: what changes for courts, litigants or agencies under this bill.",
 "what_it_does": "Two or three sentences on its main provisions.",
 "effective": {effective_instruction}
}}"""


def _norm(s: str) -> str:
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("§", "§").replace(" ", " ")
    return re.sub(r"\s+", " ", s).strip().lower()


def appears_in(snippet: str | None, text: str) -> bool:
    """True if snippet occurs in text, ignoring whitespace, case and curly quotes."""
    if not snippet:
        return False
    a = _norm(snippet).strip(' ."')
    return len(a) >= 20 and a in _norm(text)


def head_tail(text: str, head: int = 5000, tail: int = 3000) -> str:
    if len(text) <= head + tail + 200:
        return text
    return text[:head] + "\n\n[... middle omitted ...]\n\n" + text[-tail:]


class AI:
    def __init__(self, config: dict, api_key: str, budget: Budget):
        self.models = config["models"]
        self.case_types = config["courts"]["scope"]["case_types"]
        self.areas = config["legislation"]["areas"]
        self.topics = config["legislation"].get("topics") or ["Other"]
        self.key = api_key
        self.budget = budget
        self.calls = 0

    def _ask(self, model: str, system: str, prompt: str, max_tokens: int,
             fallback: str | None = None) -> tuple[dict, str]:
        """Ask one model for JSON, within budget. Uses `fallback` if `model` would break the cap.
        Raises BudgetExceeded when neither fits. Returns (parsed reply, model used)."""
        system = system + " Start your reply with { and end it with }; write nothing before or after the JSON."
        chars = len(system) + len(prompt)
        options = [model] + ([fallback] if fallback and fallback != model and self.budget.fallback else [])
        last: Exception | None = None
        for _ in range(3):
            use = next((m for m in options if self.budget.affordable(m, chars, max_tokens)), None)
            if use is None:
                if self.budget.out_of_credit:
                    raise BudgetExceeded("the Anthropic account is out of credit")
                raise BudgetExceeded(f"weekly cap reached (${self.budget.spent:.2f} of ${self.budget.limit:.2f})")
            self.calls += 1
            try:
                reply, usage = net.claude(use, system, prompt, api_key=self.key, max_tokens=max_tokens)
            except net.RefusalError as e:
                self.budget.record(use, e.usage)
                raise
            except net.CreditError:
                self.budget.out_of_credit = True
                raise BudgetExceeded("the Anthropic account is out of credit")
            self.budget.record(use, usage)
            try:
                return net.parse_json_reply(reply), use
            except ValueError as e:
                stop = usage.get("stop_reason")
                last = f"{e} (stopped: {stop}; reply began {reply[:80]!r})"
                if stop == "max_tokens":
                    max_tokens = min(max_tokens * 2, 4096)   # cut off: try again with room to finish
        raise net.AIError(f"unreadable reply: {last}")

    # -- decisions --
    def triage_decision(self, title: str, court: str, text: str, model: str | None = None) -> dict:
        found = [name for name, pat in SIGNAL_PATTERNS.items() if re.search(pat, text, re.I)]
        prompt = TRIAGE_PROMPT.format(
            title=title, court=court, text=head_tail(text), signals=", ".join(found) or "none",
            dissent_hits=len(re.findall(r"\bdissent", text, re.I)),
            words=len(text.split()), case_types=" | ".join(self.case_types),
        )
        out, _ = self._ask(model or self.models["triage"], TRIAGE_SYSTEM, prompt, 800,
                           fallback=self.models["triage"] if model else None)
        if out.get("category") not in DECISION_CATEGORIES:
            out["category"] = "other"
        if out.get("case_type") not in self.case_types:
            out["case_type"] = self.case_types[-1]
        if out.get("disposition") not in DISPOSITIONS:
            out["disposition"] = "other"
        out["is_full_opinion"] = bool(out.get("is_full_opinion"))
        out["sets_standard"] = bool(out.get("sets_standard"))
        out["has_dissent"] = bool(out.get("has_dissent"))
        out["one_line"] = str(out.get("one_line") or "").strip()
        return out

    def summarize_decision(self, title: str, court: str, text: str) -> dict:
        prompt = SUMMARY_PROMPT.format(title=title, court=court, text=text[:120_000])
        out, used = self._ask(self.models["summary"], SUMMARY_SYSTEM, prompt, 2000,
                              fallback=self.models["triage"])
        out["model"] = used
        out["economy"] = used != self.models["summary"]
        quote = out.get("quote")
        out["quote_verified"] = appears_in(quote, text)
        if not out["quote_verified"]:
            out["quote"] = None
        auths = out.get("authorities") or []
        out["authorities"] = [a for a in auths if isinstance(a, str)][:4]
        std = out.get("standard") if isinstance(out.get("standard"), dict) else {}
        status = std.get("status") if std.get("status") in STANDARD_STATUSES else "applied"
        out["standard"] = {"status": status, "note": (std.get("note") or "").strip() if status != "applied" else ""}
        return out

    # -- legislation --
    def _areas_text(self) -> str:
        return "\n".join(f"- {name}: {desc}" for name, desc in self.areas.items())

    def triage_bill(self, bill: dict, model: str | None = None) -> dict:
        prompt = BILL_TRIAGE_PROMPT.format(areas=self._areas_text(), session_end=bill["session"] + 1,
                                           topics=" | ".join(self.topics), **{
            k: bill.get(k) or "" for k in ("print_no", "session", "title", "law_section", "law_code", "summary")
        })
        out, _ = self._ask(model or self.models["triage"], BILL_TRIAGE_SYSTEM, prompt, 600)
        out["relevant"] = bool(out.get("relevant"))
        out["areas"] = [a for a in (out.get("areas") or []) if a in self.areas]
        if out.get("topic") not in self.topics:
            out["topic"] = self.topics[-1]
        if out["relevant"] and not out["areas"]:
            out["relevant"] = False
        return out

    def summarize_bill(self, bill: dict, stage: str, full_text_tail: str | None, model: str | None = None) -> dict:
        if full_text_tail:
            text_block = f"\nEnd of the bill text:\n<text>\n{full_text_tail}\n</text>\n"
            effective_instruction = '"The effective-date clause, copied exactly from the bill text, or null if not shown."'
        else:
            text_block = ""
            effective_instruction = "null"
        prompt = BILL_SUMMARY_PROMPT.format(
            stage=stage, session_end=bill["session"] + 1, text_block=text_block,
            effective_instruction=effective_instruction, memo=(bill.get("memo") or "")[:8000],
            **{k: bill.get(k) or "" for k in (
                "print_no", "session", "title", "act_clause", "law_section", "law_code", "sponsor", "summary")},
        )
        out, used = self._ask(model or self.models["summary"], BILL_SUMMARY_SYSTEM, prompt, 1500,
                              fallback=self.models["triage"])
        out["model"] = used
        out["economy"] = used != self.models["summary"]
        eff = out.get("effective")
        if eff and not (full_text_tail and appears_in(eff, full_text_tail)):
            out["effective"] = None
        return out
