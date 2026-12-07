"""Turns the stored weekly records into the static pages GitHub Pages serves from docs/."""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
from html import escape
from pathlib import Path

COURT_ORDER = ["Court of Appeals", "App. Div., 1st Dept.", "App. Div., 2d Dept.",
               "App. Div., 3d Dept.", "App. Div., 4th Dept."]
EXCLUDED_LABELS = {
    "criminal": "criminal", "family_court": "Family Court", "court_of_claims": "Court of Claims",
    "attorney_discipline": "attorney discipline", "admin_benefits": "workers' comp and unemployment",
    "surrogate": "Surrogate's Court", "other": "other",
}

CSS = """
:root{--paper:#fbfaf6;--card:#fff;--ink:#1c2230;--muted:#5d6676;--line:#e4e1d8;--accent:#1f3a68;
--accent-soft:#e8edf6;--rev:#8a4b00;--rev-bg:#fbefdc;--mod:#6b5a00;--mod-bg:#f6f0d2;--dis:#8b2331;--dis-bg:#f8e4e6;
--neutral-bg:#eeede8;--quote:#f4f2ec}
@media (prefers-color-scheme:dark){:root{--paper:#14171d;--card:#1b1f27;--ink:#e7e5df;--muted:#a3a9b5;--line:#2c313b;
--accent:#9db6e6;--accent-soft:#232c3d;--rev:#f1b46a;--rev-bg:#3a2a14;--mod:#e5d27a;--mod-bg:#353016;--dis:#f0959f;
--dis-bg:#3b1f24;--neutral-bg:#262a33;--quote:#20242d}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
a{color:var(--accent)}
.top{position:sticky;top:0;z-index:5;background:#1c3460;color:#f4ecd9;padding-top:env(safe-area-inset-top);
box-shadow:0 1px 0 rgba(0,0,0,.08)}
.top-inner{max-width:780px;margin:0 auto;padding:10px max(20px,env(safe-area-inset-right)) 10px max(20px,env(safe-area-inset-left));
display:flex;align-items:center;gap:14px}
.brand{font-family:"Iowan Old Style","Charter","Georgia",serif;font-weight:700;font-size:17px;letter-spacing:.2px;margin-right:auto}
.topnav a{text-decoration:none;color:rgba(244,236,217,.72);font-size:14px;font-weight:600;padding:6px 10px;border-radius:999px}
.topnav a.on{color:#fff;background:rgba(255,255,255,.14)}
a,button{-webkit-tap-highlight-color:transparent}
.refresh{display:none;border:0;background:none;color:rgba(244,236,217,.85);width:36px;height:36px;border-radius:999px;padding:0;
align-items:center;justify-content:center;cursor:pointer}
.refresh:active{background:rgba(255,255,255,.14)}
.refresh svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
html.app .refresh{display:inline-flex}
.tabbar{display:none}
@media (max-width:700px){
.topnav{display:none}
.tabbar{display:flex;position:fixed;left:0;right:0;bottom:0;z-index:6;background:var(--paper);
background:color-mix(in srgb,var(--paper) 97%,transparent);-webkit-backdrop-filter:blur(12px);backdrop-filter:blur(12px);
border-top:1px solid var(--line);padding:6px max(8px,env(safe-area-inset-left)) calc(6px + env(safe-area-inset-bottom)) max(8px,env(safe-area-inset-right))}
.tabbar a{flex:1;display:flex;flex-direction:column;align-items:center;gap:2px;text-decoration:none;color:var(--muted);
font-size:11px;font-weight:600;padding:4px 0}
.tabbar a.on{color:var(--accent)}
.tabbar svg{width:25px;height:25px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
body{padding-bottom:calc(66px + env(safe-area-inset-bottom))}
main{padding:20px 16px 36px}
footer{padding:0 16px 20px}
h1{font-size:28px}
}
main{max-width:780px;margin:0 auto;padding:26px 20px 60px}
.eyebrow{color:var(--muted);font-size:13px;font-weight:600;letter-spacing:.4px;text-transform:uppercase;margin:0 0 6px}
h1{font-family:"Iowan Old Style","Charter","Georgia",serif;font-size:32px;line-height:1.15;margin:0 0 8px}
.meta{color:var(--muted);font-size:14.5px;margin:0}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 8px}
.chip{font-size:13.5px;text-decoration:none;color:var(--ink);background:var(--card);border:1px solid var(--line);
padding:5px 11px;border-radius:999px;white-space:nowrap}
.chip b{color:var(--muted);font-weight:700;font-size:12px;margin-left:7px;padding:1px 7px;border-radius:999px;background:var(--neutral-bg)}
.group{margin-top:34px;scroll-margin-top:calc(64px + env(safe-area-inset-top))}
h2{font-family:"Iowan Old Style","Charter","Georgia",serif;font-size:22px;margin:0 0 12px;padding-bottom:8px;border-bottom:2px solid var(--ink)}
h2 .count{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-size:13px;color:var(--muted);font-weight:600;margin-left:6px}
h3.sub{font-size:13px;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);margin:22px 0 10px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:0 0 14px}
.name{font-family:"Iowan Old Style","Charter","Georgia",serif;font-size:19px;font-weight:700;line-height:1.3;text-decoration:none}
.name:hover{text-decoration:underline}
.sub-meta{color:var(--muted);font-size:13.5px;margin-top:3px}
.tags{display:flex;flex-wrap:wrap;gap:6px;margin-top:9px}
.tag{font-size:12px;font-weight:700;letter-spacing:.3px;padding:2px 8px;border-radius:6px;background:var(--neutral-bg);color:var(--muted)}
.tag.reversed{background:var(--rev-bg);color:var(--rev)}.tag.modified{background:var(--mod-bg);color:var(--mod)}
.tag.dissent{background:var(--dis-bg);color:var(--dis)}.tag.area{background:var(--accent-soft);color:var(--accent)}
.takeaway{font-size:16.5px;font-weight:600;margin:12px 0 10px;line-height:1.5}
dl{margin:0}dt{font-size:12px;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);font-weight:700;margin-top:10px}
dd{margin:2px 0 0}
blockquote{margin:12px 0 0;padding:10px 14px;background:var(--quote);border-left:3px solid var(--accent);border-radius:0 8px 8px 0;
font-family:"Iowan Old Style","Charter","Georgia",serif;font-size:15.5px}
blockquote cite{display:block;font-style:normal;font-family:-apple-system,BlinkMacSystemFont,sans-serif;font-size:12px;color:var(--muted);margin-top:4px}
.auth{font-size:13px;color:var(--muted);margin:10px 0 0}
.flag{font-size:12.5px;color:var(--muted);margin:10px 0 0;font-style:italic}
details.also{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:4px 18px;margin:0 0 14px}
details.also summary{cursor:pointer;font-weight:600;font-size:14.5px;padding:10px 0;color:var(--muted)}
details.also ul{list-style:none;margin:0;padding:0 0 8px}
details.also li{padding:10px 0;border-top:1px solid var(--line);font-size:14.5px}
details.also li a{font-weight:600;text-decoration:none}
details.also .sub-meta{margin:2px 0 3px}
.empty{background:var(--card);border:1px dashed var(--line);border-radius:12px;padding:22px;color:var(--muted);text-align:center;margin-top:24px}
.notice{background:var(--rev-bg);color:var(--rev);border-radius:10px;padding:10px 14px;font-size:14px;margin-top:16px}
main>.notice:first-child{margin:0 0 20px}
footer{max-width:780px;margin:0 auto;padding:0 20px 40px;color:var(--muted);font-size:13px}
footer p{margin:6px 0}
.weeks{list-style:none;padding:0;margin:20px 0}
.weeks li{display:flex;justify-content:space-between;gap:12px;padding:12px 0;border-bottom:1px solid var(--line)}
.weeks li span{color:var(--muted);font-size:14px}
"""


def fmt_date(iso: str | None, year: bool = True) -> str:
    if not iso:
        return ""
    d = dt.date.fromisoformat(iso[:10])
    return f"{d.strftime('%b')} {d.day}, {d.year}" if year else f"{d.strftime('%b')} {d.day}"


def fmt_range(r) -> str:
    if not r:
        return ""
    a, b = r
    if a == b:
        return fmt_date(a)
    da, db = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    if da.year == db.year:
        return f"{fmt_date(a, False)} – {fmt_date(b)}"
    return f"{fmt_date(a)} – {fmt_date(b)}"


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


TABS = (("decisions", "index.html", "Decisions",
         '<path d="M12 4v16M7.5 20h9M4.5 7.5h15M4.5 7.5 2 13a2.6 2.6 0 0 0 5 0L4.5 7.5zM19.5 7.5 17 13a2.6 2.6 0 0 0 5 0l-2.5-5.5z"/>'),
        ("legislation", "legislation.html", "Legislation",
         '<path d="M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6"/>'),
        ("archive", "archive.html", "Archive",
         '<path d="M4 4h16v4H4zM5.5 8v12h13V8M10 12h4"/>'))

APP_HEAD = """<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#1c3460">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="{short}">
<link rel="manifest" href="{root}manifest.webmanifest">
<link rel="apple-touch-icon" href="{root}icons/apple-touch-icon.png">
<link rel="icon" type="image/png" href="{root}icons/icon-192.png">"""

APP_SCRIPT = """<script>
(function(){
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function(){ navigator.serviceWorker.register("{root}sw.js").catch(function(){}); });
  }
  var standalone = window.navigator.standalone === true ||
    (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches);
  if (standalone) document.documentElement.classList.add("app");
  var btn = document.getElementById("refresh");
  if (btn) btn.addEventListener("click", function(){ location.reload(); });
  // Coming back to the app after an hour away: reload so a new digest shows.
  var shown = Date.now();
  document.addEventListener("visibilitychange", function(){
    if (document.visibilityState === "visible" && Date.now() - shown > 3600000) location.reload();
  });
})();
</script>"""


def page(title: str, site: str, active: str, root: str, body: str, sample: bool = False) -> str:
    nav = "".join(
        f'<a href="{root}{href}" class="{"on" if key == active else ""}">{label}</a>'
        for key, href, label, _ in TABS
    )
    tabbar = "".join(
        f'<a href="{root}{href}" class="{"on" if key == active else ""}"{" aria-current=page" if key == active else ""}>'
        f'<svg viewBox="0 0 24 24" aria-hidden="true">{icon}</svg><span>{label}</span></a>'
        for key, href, label, icon in TABS
    )
    banner = ('<div class="notice"><b>Sample layout.</b> The entries below are invented to show the design; '
              'they are not real decisions or bills.</div>') if sample else ""
    short = "Law Tracker"
    refresh = ('<button id="refresh" class="refresh" aria-label="Refresh"><svg viewBox="0 0 24 24" aria-hidden="true">'
               '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/></svg></button>')
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
{APP_HEAD.format(root=root, short=short)}
<meta name="robots" content="noindex,nofollow">
<title>{escape(title)} · {escape(site)}</title>
<style>{CSS}</style></head>
<body><header class="top"><div class="top-inner"><div class="brand">{escape(site)}</div><nav class="topnav">{nav}</nav>{refresh}</div></header>
<main>{banner}{body}</main>
<footer><p>Summaries are written by AI from the official text and can be wrong. Read the decision or bill before relying on it.</p>
<p>Sources: NY State Law Reporting Bureau (Slip Opinion Service) · NY State Senate Open Legislation.</p></footer>
<nav class="tabbar" aria-label="Sections">{tabbar}</nav>
{APP_SCRIPT.replace("{root}", root)}
</body></html>"""


# ------------------------------------------------------------- decisions

def _court_rank(court: str) -> int:
    return COURT_ORDER.index(court) if court in COURT_ORDER else len(COURT_ORDER)


def _tags(e: dict) -> str:
    out = []
    disp = e.get("disposition")
    if disp and disp != "other":
        out.append(f'<span class="tag {disp}">{escape(disp.capitalize())}</span>')
    if e.get("dissent"):
        out.append('<span class="tag dissent">Dissent</span>')
    if e.get("opinion"):
        out.append('<span class="tag">Opinion</span>')
    return f'<div class="tags">{"".join(out)}</div>' if out else ""


def _case_meta(e: dict, short: bool = False) -> str:
    bits = [e["court"], fmt_date(e.get("decided"))]
    if not short:
        bits.append(e["cite"])
    elif e.get("disposition") and e["disposition"] != "other":
        bits.append(e["disposition"].capitalize())
    return " · ".join(escape(b) for b in bits if b)


def _full_card(e: dict) -> str:
    f = e["full"]
    rows = [("Background", f.get("background")), ("Holding", f.get("holding")), ("Dissent", f.get("dissent"))]
    dl = "".join(f"<dt>{k}</dt><dd>{escape(v)}</dd>" for k, v in rows if v)
    quote = ""
    if f.get("quote"):
        quote = f'<blockquote>“{escape(f["quote"].strip().strip(chr(34)))}”<cite>From the decision</cite></blockquote>'
    flag = "" if f.get("quote") else '<p class="flag">No quotation could be checked against the text.</p>'
    if f.get("economy"):
        flag += '<p class="flag">Written by the lower-cost model to stay within the weekly budget.</p>'
    auth = ""
    if f.get("authorities"):
        auth = f'<p class="auth">Turns on: {escape(" · ".join(f["authorities"]))}</p>'
    return (f'<article class="card"><a class="name" href="{escape(e["url"])}">{escape(e["name"])}</a>'
            f'<div class="sub-meta">{_case_meta(e)}</div>{_tags(e)}'
            f'<p class="takeaway">{escape(f.get("takeaway") or e.get("one_line") or "")}</p>'
            f'<dl>{dl}</dl>{quote}{auth}{flag}</article>')


def _also_item(e: dict) -> str:
    note = ' <i class="flag">Qualified for a full write-up; skipped when the weekly budget ran out.</i>' \
        if e.get("skipped_for_budget") else ""
    return (f'<li><a href="{escape(e["url"])}">{escape(e["name"])}</a>'
            f'<div class="sub-meta">{_case_meta(e, short=True)}</div>{escape(e.get("one_line") or "")}{note}</li>')


def _spend_line(rec: dict) -> str:
    s = rec.get("spend")
    if not s:
        return ""
    return f'<p class="flag">AI cost this week: ${s["spent"]:.2f} of the ${s["limit"]:.2f} weekly cap.</p>'


def _links(items: list[dict]) -> str:
    return ", ".join(f'<a href="{escape(u["url"])}">{escape(u.get("title") or u["id"])}</a>' for u in items)


def decisions_body(rec: dict, case_types: list[str]) -> str:
    if not rec:
        return ('<p class="eyebrow">Appellate decisions</p><h1>Nothing yet</h1>'
                '<div class="empty">The first weekly digest will appear here after the Saturday run.</div>')
    entries = rec.get("entries", [])
    full = sum(1 for e in entries if e.get("full"))
    left_out = rec.get("excluded", {})
    left = sum(left_out.values())
    left_txt = ""
    if left:
        parts = ", ".join(f"{n} {EXCLUDED_LABELS.get(k, k)}" for k, n in sorted(left_out.items(), key=lambda x: -x[1]))
        left_txt = f" · {left} left out ({parts})"
    head = (f'<p class="eyebrow">Week of {escape(fmt_range(rec.get("range")))} · updated {escape(fmt_date(rec["generated"]))}</p>'
            f'<h1>Appellate decisions</h1>'
            f'<p class="meta">{len(entries)} decision{"s" if len(entries) != 1 else ""} · '
            f'{full} with full write-ups{escape(left_txt)}</p>')
    groups = {}
    for e in entries:
        groups.setdefault(e["case_type"], []).append(e)
    order = [t for t in case_types if t in groups] + sorted(t for t in groups if t not in case_types)
    chips = "".join(f'<a class="chip" href="#{slug(t)}">{escape(t)}<b>{len(groups[t])}</b></a>' for t in order)
    sections = []
    for t in order:
        items = sorted(groups[t], key=lambda e: (_court_rank(e["court"]), -(int(e["decided"].replace("-", "")) if e.get("decided") else 0)))
        full_items = [e for e in items if e.get("full")]
        rest = [e for e in items if not e.get("full")]
        html_ = "".join(_full_card(e) for e in full_items)
        if rest:
            label = "Also decided" if full_items else "Decided"
            open_ = "" if full_items else " open"
            html_ += (f'<details class="also"{open_}><summary>{label} ({len(rest)})</summary>'
                      f'<ul>{"".join(_also_item(e) for e in rest)}</ul></details>')
        sections.append(f'<section class="group" id="{slug(t)}"><h2>{escape(t)}<span class="count">{len(items)}</span></h2>{html_}</section>')
    if not entries:
        sections.append('<div class="empty">No decisions in your categories were released this week.</div>')
    if rec.get("budget_hit"):
        head += ('<div class="notice">The $' + f'{rec.get("spend", {}).get("limit", 2):.2f}'
                 + ' weekly cap was reached. Anything not yet sorted carries over to next week; '
                 'cases that qualified for a full write-up but missed it are marked below.</div>')
    extra = ""
    if rec.get("unreadable"):
        extra += f'<div class="notice">Could not be read after three tries, so check these yourself: {_links(rec["unreadable"])}</div>'
    if rec.get("dropped_stale"):
        extra += f'<div class="notice">Waited three weeks without being read, and were dropped: {_links(rec["dropped_stale"])}</div>'
    if rec.get("carried_over"):
        extra += f'<p class="flag">{rec["carried_over"]} decision(s) will carry over to next week\'s digest.</p>'
    return head + (f'<div class="chips">{chips}</div>' if chips else "") + "".join(sections) + extra + _spend_line(rec)


# ----------------------------------------------------------- legislation

EVENT_ORDER = ["signed", "vetoed", "delivered_to_governor", "introduced"]
EVENT_LABELS = {"signed": "Signed into law", "vetoed": "Vetoed",
                "delivered_to_governor": "Delivered to the Governor", "introduced": "Newly introduced"}


def _bill_card(b: dict) -> str:
    numbers = " / ".join([b["print_no"]] + [s for s in b.get("same_as", []) if s != b["print_no"]])
    meta = " · ".join(x for x in (b.get("sponsor"), b.get("law_section")) if x)
    tags = "".join(f'<span class="tag area">{escape(a)}</span>' for a in b.get("areas", []))
    stage_cls = "reversed" if b["event"] == "signed" else ""
    tags = f'<span class="tag {stage_cls}">{escape(b["stage"])}</span>' + tags
    rows = [("What it does", b.get("what_it_does")), ("Effective", b.get("effective"))]
    dl = "".join(f"<dt>{k}</dt><dd>{escape(v)}</dd>" for k, v in rows if v)
    return (f'<article class="card"><a class="name" href="{escape(b["url"])}">{escape(numbers)}</a>'
            f'<div class="sub-meta">{escape(meta)}</div><div class="tags">{tags}</div>'
            f'<p class="takeaway">{escape(b.get("takeaway") or b.get("title") or "")}</p>'
            f'<dl><dt>Title</dt><dd>{escape(b.get("title") or "")}</dd>{dl}</dl></article>')


def legislation_body(rec: dict, areas: list[str]) -> str:
    if not rec:
        return ('<p class="eyebrow">Legislation</p><h1>Nothing yet</h1>'
                '<div class="empty">The first weekly digest will appear here after the Saturday run.</div>')
    entries = rec.get("entries", [])
    head = (f'<p class="eyebrow">Week of {escape(fmt_range(rec.get("range")))} · updated {escape(fmt_date(rec["generated"]))}</p>'
            f'<h1>Legislation</h1><p class="meta">{len(entries)} bill{"s" if len(entries) != 1 else ""} affecting '
            f'{escape(", ".join(areas[:-1]) + " or " + areas[-1] if len(areas) > 1 else "".join(areas))}</p>')
    if rec.get("error"):
        head += f'<div class="notice">{escape(rec["error"])}</div>'
    by_event = {}
    for b in entries:
        by_event.setdefault(b["event"], []).append(b)
    chips = "".join(f'<a class="chip" href="#{ev}">{EVENT_LABELS[ev]}<b>{len(by_event[ev])}</b></a>'
                    for ev in EVENT_ORDER if ev in by_event)
    sections = []
    for ev in EVENT_ORDER:
        if ev not in by_event:
            continue
        inner = ""
        for area in areas + ["Other"]:
            group = [b for b in by_event[ev] if (b.get("areas") or ["Other"])[0] == area]
            if group:
                inner += f'<h3 class="sub">{escape(area)}</h3>' + "".join(_bill_card(b) for b in group)
        sections.append(f'<section class="group" id="{ev}"><h2>{EVENT_LABELS[ev]}'
                        f'<span class="count">{len(by_event[ev])}</span></h2>{inner}</section>')
    if rec.get("unscreened"):
        head += (f'<div class="notice">The weekly cap was reached before {rec["unscreened"]} candidate bill(s) '
                 'could be screened. They are not shown.</div>')
    if not entries and not rec.get("error"):
        sections.append('<div class="empty">No relevant bills were introduced or signed this week.</div>')
    return head + (f'<div class="chips">{chips}</div>' if chips else "") + "".join(sections) + _spend_line(rec)


# --------------------------------------------------------------- writing

def write_site(store, config: dict, sample: bool = False) -> list[str]:
    site = config["general"]["site_title"]
    case_types = config["courts"]["scope"]["case_types"]
    areas = list(config["legislation"]["areas"].keys())
    docs = store.docs
    (docs / "decisions").mkdir(exist_ok=True)
    (docs / "legislation").mkdir(exist_ok=True)
    (docs / ".nojekyll").write_text("")
    written = []

    def out(path, html_):
        (docs / path).write_text(html_, encoding="utf-8")
        written.append(path)

    # Home-screen app files: icons, offline worker, manifest.
    static = Path(__file__).resolve().parent / "static"
    (docs / "icons").mkdir(exist_ok=True)
    for f in (static / "icons").glob("*.png"):
        shutil.copyfile(f, docs / "icons" / f.name)
    shutil.copyfile(static / "sw.js", docs / "sw.js")
    manifest = {
        "name": site, "short_name": "Law Tracker", "description": "Weekly NY appellate decisions and legislation",
        "start_url": "./index.html", "scope": "./", "display": "standalone", "orientation": "portrait",
        "background_color": "#fbfaf6", "theme_color": "#1c3460",
        "icons": [
            {"src": "icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": "icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
            {"src": "icons/apple-touch-icon.png", "sizes": "180x180", "type": "image/png"},
        ],
    }
    (docs / "manifest.webmanifest").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    written += ["manifest.webmanifest", "sw.js"]

    dweeks, lweeks = store.weeks("decisions"), store.weeks("legislation")
    for d in dweeks:
        rec = store.load_week("decisions", d)
        out(f"decisions/{d}.html", page(f"Decisions, week of {fmt_date(d)}", site, "decisions", "../",
                                        decisions_body(rec, case_types), sample))
    for d in lweeks:
        rec = store.load_week("legislation", d)
        out(f"legislation/{d}.html", page(f"Legislation, week of {fmt_date(d)}", site, "legislation", "../",
                                          legislation_body(rec, areas), sample))
    latest_d = store.load_week("decisions", dweeks[0]) if dweeks else {}
    latest_l = store.load_week("legislation", lweeks[0]) if lweeks else {}
    out("index.html", page("Decisions", site, "decisions", "", decisions_body(latest_d, case_types), sample))
    out("legislation.html", page("Legislation", site, "legislation", "", legislation_body(latest_l, areas), sample))

    dates = sorted(set(dweeks) | set(lweeks), reverse=True)
    rows = []
    for d in dates:
        links = []
        if d in dweeks:
            n = len(store.load_week("decisions", d).get("entries", []))
            links.append(f'<a href="decisions/{d}.html">Decisions ({n})</a>')
        if d in lweeks:
            n = len(store.load_week("legislation", d).get("entries", []))
            links.append(f'<a href="legislation/{d}.html">Legislation ({n})</a>')
        rows.append(f'<li><b>{escape(fmt_date(d))}</b><span>{" · ".join(links)}</span></li>')
    body = ('<p class="eyebrow">Every weekly digest</p><h1>Archive</h1>'
            + (f'<ul class="weeks">{"".join(rows)}</ul>' if rows else '<div class="empty">No digests yet.</div>'))
    out("archive.html", page("Archive", site, "archive", "", body, sample))
    return written
