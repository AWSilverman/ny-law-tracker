"""Turns the stored weekly records into the static site GitHub Pages serves from docs/.

Pages: index.html (landing), decisions.html (latest week, by court), legislation.html (latest week,
by topic), archive.html (every week, by court), search.html (+ search.js and search-index.json),
and one page per week under decisions/ and legislation/.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
from html import escape
from pathlib import Path

# (label stored in the data, anchor slug, full name, short name)
COURTS = [
    ("Court of Appeals", "court-of-appeals", "Court of Appeals", "Court of Appeals"),  # tag line: "Highest court"
    ("App. Div., 1st Dept.", "first-department", "Appellate Division, First Department", "1st Dep't"),
    ("App. Div., 2d Dept.", "second-department", "Appellate Division, Second Department", "2d Dep't"),
    ("App. Div., 3d Dept.", "third-department", "Appellate Division, Third Department", "3d Dep't"),
    ("App. Div., 4th Dept.", "fourth-department", "Appellate Division, Fourth Department", "4th Dep't"),
]
COURT_ORDER = [c[0] for c in COURTS]
COURT_SLUG = {c[0]: c[1] for c in COURTS}
COURT_NAME = {c[0]: c[2] for c in COURTS}
COURT_SHORT = {c[0]: c[3] for c in COURTS}
UNSORTED = "Not summarized"

EXCLUDED_LABELS = {
    "criminal": "criminal", "family_court": "Family Court", "court_of_claims": "Court of Claims",
    "attorney_discipline": "attorney discipline", "admin_benefits": "workers' comp and unemployment",
    "surrogate": "Surrogate's Court", "other": "other",
}
EVENT_ORDER = ["signed", "vetoed", "delivered_to_governor", "introduced"]
EVENT_LABELS = {"signed": "Signed into law", "vetoed": "Vetoed",
                "delivered_to_governor": "Delivered to the Governor", "introduced": "Introduced"}

SERIF = '"Iowan Old Style","Charter","Georgia",serif'
CSS = """
:root{--paper:#fbfaf6;--card:#fff;--ink:#1c2230;--muted:#5d6676;--faint:#8a919d;--line:#e6e2d8;--accent:#1f3a68;
--accent-soft:#e8edf6;--navy:#1c3460;--navy-2:#14284d;--gold:#e4c47f;--gold-ink:#8a6516;--rev:#8a4b00;--rev-bg:#fbefdc;
--mod:#6b5a00;--mod-bg:#f6f0d2;--dis:#8b2331;--dis-bg:#f8e4e6;--neutral-bg:#efede7;--quote:#f4f2ec;--hdr:66px;
--shadow:0 1px 2px rgba(20,30,50,.05),0 4px 14px rgba(20,30,50,.05)}
@media (prefers-color-scheme:dark){:root{--paper:#13161c;--card:#1b1f27;--ink:#e8e6e0;--muted:#a6acb8;--faint:#7d8491;
--line:#2b303a;--accent:#9db6e6;--accent-soft:#222b3c;--gold-ink:#e4c47f;--rev:#f1b46a;--rev-bg:#3a2a14;--mod:#e5d27a;
--mod-bg:#353016;--dis:#f0959f;--dis-bg:#3b1f24;--neutral-bg:#262a33;--quote:#20242d;--shadow:none}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%;scroll-behavior:smooth}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
a{color:var(--accent)}
a,button{-webkit-tap-highlight-color:transparent}
mark{background:rgba(228,196,127,.45);color:inherit;border-radius:3px;padding:0 1px}
/* header */
.top{position:sticky;top:0;z-index:20;background:var(--navy);color:#f4ecd9;padding-top:env(safe-area-inset-top);box-shadow:0 1px 0 rgba(0,0,0,.12)}
.top-inner{max-width:1080px;margin:0 auto;height:var(--hdr);padding:0 max(20px,env(safe-area-inset-right)) 0 max(20px,env(safe-area-inset-left));
display:flex;align-items:center;gap:18px}
.brand{display:flex;align-items:center;gap:12px;text-decoration:none;color:#fff;margin-right:auto;white-space:nowrap}
.brand img{width:36px;height:36px;border-radius:9px;box-shadow:0 0 0 1px rgba(228,196,127,.35)}
.brand-text{display:flex;flex-direction:column;line-height:1}
.brand-name{font-family:""" + SERIF + """;font-weight:700;font-size:28px;letter-spacing:-.3px;color:#fff}
.brand-name em{font-style:normal;color:var(--gold)}
.brand small{font-size:10.5px;font-weight:700;color:var(--gold);letter-spacing:1.4px;text-transform:uppercase;margin-top:4px}
.topnav{display:flex;gap:2px}
.topnav a{text-decoration:none;color:rgba(244,236,217,.74);font-size:14px;font-weight:600;padding:7px 11px;border-radius:999px}
.topnav a:hover{color:#fff}
.topnav a.on{color:#fff;background:rgba(255,255,255,.14)}
.hsearch{position:relative}
.hsearch input{width:220px;height:34px;border-radius:999px;border:1px solid rgba(255,255,255,.18);background:rgba(255,255,255,.09);
color:#fff;padding:0 12px 0 34px;font:inherit;font-size:14px;outline:none}
.hsearch input::placeholder{color:rgba(244,236,217,.6)}
.hsearch input:focus{background:rgba(255,255,255,.16);border-color:rgba(228,196,127,.7)}
.hsearch svg{position:absolute;left:11px;top:9px;width:16px;height:16px;fill:none;stroke:rgba(244,236,217,.75);stroke-width:2;stroke-linecap:round}
.refresh{display:none;border:0;background:none;color:rgba(244,236,217,.85);width:36px;height:36px;border-radius:999px;padding:0;
align-items:center;justify-content:center;cursor:pointer}
.refresh:active{background:rgba(255,255,255,.14)}
.refresh svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
html.app .refresh{display:inline-flex}
.tabbar{display:none}
/* layout */
main{max-width:860px;margin:0 auto;padding:28px 20px 64px}
main.wide{max-width:1080px}
.eyebrow{color:var(--muted);font-size:12.5px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;margin:0 0 8px}
h1{font-family:""" + SERIF + """;font-size:34px;line-height:1.12;margin:0 0 10px;letter-spacing:-.2px}
h2{font-family:""" + SERIF + """;font-size:24px;line-height:1.2;margin:0}
.meta{color:var(--muted);font-size:14.5px;margin:0}
.lead{font-size:17px;color:var(--muted);margin:0 0 6px;max-width:640px}
/* sticky jump bar */
.jumpbar{position:sticky;top:calc(var(--hdr) + env(safe-area-inset-top));z-index:10;background:var(--paper);
margin:18px -20px 0;padding:10px 20px;border-bottom:1px solid var(--line);display:flex;gap:8px;overflow-x:auto;scrollbar-width:none}
.jumpbar::-webkit-scrollbar{display:none}
.jumpbar a{flex:none;font-size:13.5px;font-weight:600;text-decoration:none;color:var(--ink);background:var(--card);
border:1px solid var(--line);padding:6px 12px;border-radius:999px;white-space:nowrap;transition:background .15s,color .15s}
.jumpbar a b{color:var(--muted);font-weight:700;font-size:12px;margin-left:6px}
.jumpbar a.on{background:var(--navy);border-color:var(--navy);color:#fff}
.jumpbar a.on b{color:var(--gold)}
.jumpbar a.zero{color:var(--faint)}
.court,.topic,.arch{scroll-margin-top:calc(var(--hdr) + 64px + env(safe-area-inset-top))}
.court{margin-top:40px}
.court-head{display:flex;align-items:baseline;justify-content:space-between;gap:12px;flex-wrap:wrap;
padding-bottom:10px;border-bottom:2px solid var(--ink);margin-bottom:6px}
.court-head .tag-court{font-size:12px;font-weight:800;letter-spacing:.6px;text-transform:uppercase;color:var(--gold-ink)}
.court-head .count{color:var(--muted);font-size:13.5px;font-weight:600}
h3.ctype{font-size:13px;text-transform:uppercase;letter-spacing:.6px;color:var(--muted);margin:24px 0 10px;display:flex;gap:8px;align-items:center}
h3.ctype span{background:var(--neutral-bg);color:var(--muted);border-radius:999px;padding:0 7px;font-size:11.5px}
h3.ctype{scroll-margin-top:calc(var(--hdr) + 64px + env(safe-area-inset-top))}
.ctype-index{display:flex;flex-wrap:wrap;gap:6px;margin:14px 0 2px}
.ctype-index a{font-size:12.5px;font-weight:600;text-decoration:none;color:var(--accent);background:var(--accent-soft);
padding:4px 10px;border-radius:999px}
.ctype-index a b{font-weight:700;margin-left:5px;opacity:.7}
/* cards */
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin:0 0 12px;box-shadow:var(--shadow);
scroll-margin-top:calc(var(--hdr) + 70px + env(safe-area-inset-top))}
.card:target,li:target{outline:2px solid var(--gold);outline-offset:2px}
.name{font-family:""" + SERIF + """;font-size:19px;font-weight:700;line-height:1.3;text-decoration:none}
.name:hover{text-decoration:underline}
.sub-meta{color:var(--muted);font-size:13.5px;margin-top:3px}
.tags{display:flex;flex-wrap:wrap;gap:6px;margin-top:9px}
.tag{font-size:11.5px;font-weight:700;letter-spacing:.3px;padding:2px 8px;border-radius:6px;background:var(--neutral-bg);color:var(--muted)}
.tag.reversed{background:var(--rev-bg);color:var(--rev)}.tag.modified{background:var(--mod-bg);color:var(--mod)}
.tag.dissent{background:var(--dis-bg);color:var(--dis)}.tag.area{background:var(--accent-soft);color:var(--accent)}
.tag.signed{background:var(--rev-bg);color:var(--rev)}
.tag.std{background:#f3e3b8;color:#6e4f0c}
@media (prefers-color-scheme:dark){.tag.std{background:#3d3218;color:var(--gold)}}
.standards{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--gold);border-radius:14px;padding:14px 18px;margin-top:22px;box-shadow:var(--shadow)}
.standards h3{margin:0 0 4px;font-size:13px;text-transform:uppercase;letter-spacing:.6px;color:var(--gold-ink)}
.standards ul{list-style:none;margin:0;padding:0}
.standards li{padding:10px 0;border-top:1px solid var(--line)}
.standards li:first-child{border-top:0}
.standards li a{font-weight:700;text-decoration:none}
.standards li span{color:var(--muted);font-size:13px;margin-left:6px}
.standards li p{margin:4px 0 0;font-size:14.5px}
.section-sub{color:var(--muted);font-size:14px;margin:-8px 0 14px}
.takeaway{font-size:16.5px;font-weight:600;margin:12px 0 10px;line-height:1.5}
dl{margin:0}dt{font-size:11.5px;text-transform:uppercase;letter-spacing:.5px;color:var(--muted);font-weight:700;margin-top:10px}
dd{margin:2px 0 0}
blockquote{margin:12px 0 0;padding:10px 14px;background:var(--quote);border-left:3px solid var(--gold);border-radius:0 8px 8px 0;
font-family:""" + SERIF + """;font-size:15.5px}
blockquote cite{display:block;font-style:normal;font-family:-apple-system,BlinkMacSystemFont,sans-serif;font-size:12px;color:var(--muted);margin-top:4px}
.auth{font-size:13px;color:var(--muted);margin:10px 0 0}
.flag{font-size:12.5px;color:var(--muted);margin:10px 0 0;font-style:italic}
.official{font-size:13px;font-weight:600;text-decoration:none;margin-top:10px;display:inline-block}
details.also{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:2px 18px;margin:0 0 12px}
details.also summary{cursor:pointer;font-weight:600;font-size:14.5px;padding:11px 0;color:var(--muted)}
details.also ul{list-style:none;margin:0;padding:0 0 8px}
details.also li{padding:10px 0;border-top:1px solid var(--line);font-size:14.5px;scroll-margin-top:calc(var(--hdr) + 70px)}
details.also li a{font-weight:600;text-decoration:none}
details.also .sub-meta{margin:2px 0 3px}
.empty{background:var(--card);border:1px dashed var(--line);border-radius:14px;padding:22px;color:var(--muted);text-align:center;margin-top:14px}
.empty.small{padding:14px;font-size:14.5px;text-align:left}
.notice{background:var(--rev-bg);color:var(--rev);border-radius:10px;padding:10px 14px;font-size:14px;margin-top:16px}
main>.notice:first-child{margin:0 0 20px}
.foot-note{color:var(--muted);font-size:13.5px;margin-top:28px;border-top:1px solid var(--line);padding-top:14px}
/* landing */
.hero{background:radial-gradient(120% 140% at 10% 0%,#2b4c84 0%,var(--navy) 45%,var(--navy-2) 100%);color:#f4ecd9;position:relative;overflow:hidden}
.hero:after{content:"";position:absolute;right:-120px;top:-120px;width:420px;height:420px;border-radius:50%;
background:radial-gradient(circle,rgba(228,196,127,.18),rgba(228,196,127,0) 70%)}
.hero-inner{position:relative;z-index:1;max-width:1080px;margin:0 auto;padding:56px max(20px,env(safe-area-inset-right)) 44px max(20px,env(safe-area-inset-left))}
.hero .eyebrow{color:var(--gold)}
.hero h1{color:#fff;font-size:46px;max-width:760px;margin-bottom:14px}
.hero h1.masthead{font-size:76px;line-height:1;letter-spacing:-1px;margin:4px 0 6px}
.hero h1.masthead em{font-style:normal;color:var(--gold)}
.masthead-sub{font-family:""" + SERIF + """;font-size:22px;color:var(--gold);margin:0 0 18px;letter-spacing:.2px}
.hero p.sub{font-size:18px;color:rgba(244,236,217,.82);max-width:690px;margin:0 0 26px}
.bigsearch{display:flex;max-width:640px;background:#fff;border-radius:14px;padding:6px;box-shadow:0 10px 30px rgba(0,0,0,.25)}
.bigsearch input{flex:1;border:0;outline:none;font:inherit;font-size:16.5px;padding:10px 12px;color:#1c2230;background:transparent;min-width:0}
.bigsearch button{border:0;background:var(--navy);color:#fff;font:inherit;font-weight:700;font-size:15px;border-radius:10px;padding:0 18px;cursor:pointer}
.hero .hint{font-size:13px;color:rgba(244,236,217,.6);margin-top:10px}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-top:34px;max-width:860px}
.stat{background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.12);border-radius:14px;padding:14px 16px}
.stat b{display:block;font-family:""" + SERIF + """;font-size:30px;color:#fff;line-height:1.1}
.stat span{font-size:12.5px;color:rgba(244,236,217,.72);font-weight:600}
.section-head{display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin:44px 0 16px;flex-wrap:wrap}
.section-head a{font-weight:600;font-size:14.5px;text-decoration:none}
.courts-grid{display:grid;grid-template-columns:repeat(5,1fr);gap:12px}
.court-card{display:block;text-decoration:none;color:var(--ink);background:var(--card);border:1px solid var(--line);border-radius:14px;
padding:16px;box-shadow:var(--shadow);transition:transform .12s,border-color .12s}
.court-card:hover{transform:translateY(-2px);border-color:var(--gold)}
.court-card .short{font-size:12px;font-weight:800;letter-spacing:.6px;text-transform:uppercase;color:var(--gold-ink)}
.court-card .full{font-family:""" + SERIF + """;font-weight:700;font-size:16px;line-height:1.25;margin:6px 0 12px;min-height:40px}
.court-card .num{font-family:""" + SERIF + """;font-size:28px;font-weight:700;line-height:1}
.court-card .lbl{font-size:12.5px;color:var(--muted);font-weight:600}
.key-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.key{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px;box-shadow:var(--shadow);display:flex;flex-direction:column}
.key .court-pill{align-self:flex-start;font-size:11px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:var(--gold-ink);margin-bottom:6px}
.key a.name{font-size:17px}
.key p{margin:8px 0 0;font-size:15px;display:-webkit-box;-webkit-line-clamp:5;-webkit-box-orient:vertical;overflow:hidden}
.how{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.how div{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px}
.how b{display:inline-flex;width:28px;height:28px;border-radius:50%;background:var(--navy);color:var(--gold);align-items:center;justify-content:center;
font-family:""" + SERIF + """;margin-bottom:10px}
.how h4{margin:0 0 6px;font-size:16px}
.how p{margin:0;color:var(--muted);font-size:14.5px}
.bill-row{display:flex;gap:12px;align-items:flex-start;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px;margin-bottom:10px}
.bill-row .no{font-weight:800;font-size:13px;white-space:nowrap;text-decoration:none}
.bill-row p{margin:0;font-size:15px}
.bill-row .sub-meta{margin-top:2px}
/* archive */
.weeks{list-style:none;padding:0;margin:8px 0 0}
.weeks li{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 2px;border-bottom:1px solid var(--line)}
.weeks li a{font-weight:600;text-decoration:none}
.weeks li span{color:var(--muted);font-size:14px;text-align:right;white-space:nowrap}
.weeks li.zero a,.weeks li.zero{color:var(--faint)}
.arch{margin-top:36px}
/* search */
.searchbox{display:flex;align-items:center;gap:10px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:4px 6px 4px 14px;
box-shadow:var(--shadow);margin-top:16px}
.searchbox svg{width:19px;height:19px;fill:none;stroke:var(--muted);stroke-width:2;stroke-linecap:round;flex:none}
.searchbox input{flex:1;border:0;outline:none;background:transparent;color:var(--ink);font:inherit;font-size:17px;padding:10px 0;min-width:0}
.filters{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 4px;align-items:center}
.filters button{font:inherit;font-size:13.5px;font-weight:600;border:1px solid var(--line);background:var(--card);color:var(--ink);
padding:6px 12px;border-radius:999px;cursor:pointer}
.filters button.on{background:var(--navy);border-color:var(--navy);color:#fff}
.filters select{font:inherit;font-size:13.5px;border:1px solid var(--line);background:var(--card);color:var(--ink);padding:6px 10px;border-radius:999px}
.filters.range{margin-top:2px}
.filters.range[hidden]{display:none}
.filters.range label{display:flex;align-items:center;gap:6px;font-size:13px;color:var(--muted);font-weight:600}
.filters input[type=date]{font:inherit;font-size:13.5px;border:1px solid var(--line);background:var(--card);color:var(--ink);
padding:5px 9px;border-radius:999px;min-width:0}
#fulltext{margin:14px 0 0;font-size:14px;color:var(--muted)}
#fulltext a{font-weight:600}
#results .result{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px;margin-bottom:10px}
#results .kind{font-size:11px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:var(--gold-ink)}
#results .result a.name{font-size:17px}
#results .result p{margin:6px 0 0;font-size:15px}
#count{color:var(--muted);font-size:14px;margin:10px 0}
.tips{color:var(--muted);font-size:15px}
.tips code{background:var(--neutral-bg);padding:1px 6px;border-radius:5px;font-size:13.5px}
/* footer */
footer{border-top:1px solid var(--line);margin-top:20px}
.foot-inner{max-width:1080px;margin:0 auto;padding:24px 20px 40px;color:var(--muted);font-size:13px;display:flex;gap:24px;justify-content:space-between;flex-wrap:wrap}
.foot-inner p{margin:4px 0;max-width:560px}
.foot-inner nav a{color:var(--muted);margin-right:14px;text-decoration:none;font-weight:600}
@media (max-width:980px){.courts-grid{grid-template-columns:repeat(3,1fr)}.hsearch input{width:160px}}
@media (max-width:700px){
:root{--hdr:64px}
.top-inner{justify-content:center;position:relative}
.brand{margin:0 auto}
.brand img{width:32px;height:32px}
.brand-name{font-size:27px}
.brand small{font-size:9.5px;letter-spacing:1.2px}
.refresh{position:absolute;right:max(10px,env(safe-area-inset-right))}
.topnav,.hsearch{display:none}
.tabbar{display:flex;position:fixed;left:0;right:0;bottom:0;z-index:30;background:var(--paper);
background:color-mix(in srgb,var(--paper) 97%,transparent);-webkit-backdrop-filter:blur(12px);backdrop-filter:blur(12px);
border-top:1px solid var(--line);padding:6px max(4px,env(safe-area-inset-left)) calc(6px + env(safe-area-inset-bottom)) max(4px,env(safe-area-inset-right))}
.tabbar a{flex:1;display:flex;flex-direction:column;align-items:center;gap:2px;text-decoration:none;color:var(--muted);font-size:10.5px;font-weight:600;padding:3px 0}
.tabbar a.on{color:var(--accent)}
.tabbar svg{width:24px;height:24px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
body{padding-bottom:calc(64px + env(safe-area-inset-bottom))}
main{padding:20px 16px 36px}
.jumpbar{margin:16px -16px 0;padding:9px 16px}
h1{font-size:29px}
.hero-inner{padding:34px 18px 28px}
.hero h1{font-size:33px}
.hero h1.masthead{font-size:54px}
.masthead-sub{font-size:18px}
.hero p.sub{font-size:16px}
.stats{grid-template-columns:repeat(2,1fr);gap:10px;margin-top:24px}
.stat b{font-size:25px}
.courts-grid{grid-template-columns:repeat(2,1fr)}
.court-card .full{min-height:0}
.key-grid,.how{grid-template-columns:1fr}
.foot-inner{padding:20px 16px 24px}
}
"""

ICONS = {
    "home": '<path d="M3.5 10.5 12 4l8.5 6.5M5.5 9v11h13V9M10 20v-6h4v6"/>',
    "decisions": '<path d="M12 4v16M7.5 20h9M4.5 7.5h15M4.5 7.5 2 13a2.6 2.6 0 0 0 5 0L4.5 7.5zM19.5 7.5 17 13a2.6 2.6 0 0 0 5 0l-2.5-5.5z"/>',
    "legislation": '<path d="M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6"/>',
    "archive": '<path d="M4 4h16v4H4zM5.5 8v12h13V8M10 12h4"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/>',
}
TABS = (("home", "index.html", "Home"), ("decisions", "decisions.html", "Decisions"),
        ("legislation", "legislation.html", "Legislation"), ("archive", "archive.html", "Archive"),
        ("search", "search.html", "Search"))

APP_HEAD = """<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#1c3460">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="{short}">
<meta name="description" content="Every New York appellate decision each week, plus every bill the Governor signs and every proposed bill affecting the courts.">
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
  var shown = Date.now();
  document.addEventListener("visibilitychange", function(){
    if (document.visibilityState === "visible" && Date.now() - shown > 3600000) location.reload();
  });
  // Jump bar: highlight the section in view, and keep its chip scrolled into sight.
  var bar = document.querySelector(".jumpbar");
  if (bar && "IntersectionObserver" in window) {
    var links = {};
    bar.querySelectorAll('a[href^="#"]').forEach(function(a){ links[a.getAttribute("href").slice(1)] = a; });
    var current = null;
    var io = new IntersectionObserver(function(es){
      es.forEach(function(e){
        if (e.isIntersecting && links[e.target.id]) {
          if (current) current.classList.remove("on");
          current = links[e.target.id]; current.classList.add("on");
          var l = current.offsetLeft - 16;
          if (l < bar.scrollLeft || l + current.offsetWidth > bar.scrollLeft + bar.clientWidth) bar.scrollTo({left: l, behavior: "smooth"});
        }
      });
    }, {rootMargin: "-30% 0px -60% 0px"});
    Object.keys(links).forEach(function(id){ var s = document.getElementById(id); if (s) io.observe(s); });
  }
})();
</script>"""


# ------------------------------------------------------------- helpers

def fmt_date(iso: str | None, year: bool = True) -> str:
    if not iso:
        return ""
    d = dt.date.fromisoformat(iso[:10])
    return f"{d.strftime('%b')} {d.day}, {d.year}" if year else f"{d.strftime('%b')} {d.day}"


def fmt_long(iso: str) -> str:
    d = dt.date.fromisoformat(iso[:10])
    return f"{d.strftime('%A, %B')} {d.day}, {d.year}"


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


def court_rank(court: str) -> int:
    return COURT_ORDER.index(court) if court in COURT_ORDER else len(COURT_ORDER)


def bill_key(b: dict) -> str:
    return f"{b['print_no']}-{b['session']}"


def svg(name: str) -> str:
    return f'<svg viewBox="0 0 24 24" aria-hidden="true">{ICONS[name]}</svg>'


STANDARD_LABELS = {"new": "New standard", "changed": "Changes the standard", "clarified": "Clarifies the standard"}


def std_status(e: dict) -> str | None:
    """'new', 'changed' or 'clarified' when the full write-up says the decision moved the law."""
    st = ((e.get("full") or {}).get("standard") or {}).get("status")
    return st if st in STANDARD_LABELS else None


def writeup_rank(e: dict, always: list[str]) -> int:
    """Order of the landing page's key decisions."""
    st = std_status(e)
    if st in ("new", "changed"):
        return 0
    if st == "clarified":
        return 1
    if e["court"] == "Court of Appeals":
        return 2
    if e.get("dissent"):
        return 3
    if e["case_type"] in always:
        return 4
    if e.get("opinion"):
        return 5
    if e.get("disposition") == "reversed":
        return 6
    return 7


def page(title: str, site: str, active: str, root: str, body: str, sample: bool = False,
         wide: bool = False, before_main: str = "", scripts: str = "") -> str:
    nav = "".join(f'<a href="{root}{href}" class="{"on" if key == active else ""}">{label}</a>'
                  for key, href, label in TABS if key != "search")
    tabbar = "".join(
        f'<a href="{root}{href}" class="{"on" if key == active else ""}">{svg(key)}<span>{label}</span></a>'
        for key, href, label in TABS)
    banner = ('<div class="notice"><b>Sample layout.</b> The entries below are invented to show the design; '
              'they are not real decisions or bills.</div>') if sample else ""
    refresh = ('<button id="refresh" class="refresh" aria-label="Refresh"><svg viewBox="0 0 24 24" aria-hidden="true">'
               '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/></svg></button>')
    sub = escape(SUBTITLE)
    brand_name = (escape(site[:-1]) + "<em>!</em>") if site.endswith("!") else escape(site)
    hsearch = (f'<form class="hsearch" action="{root}search.html" role="search">{svg("search")}'
               f'<input name="q" type="search" placeholder="Search cases and bills" aria-label="Search"></form>')
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
{APP_HEAD.format(root=root, short=escape(SHORT_NAME))}
<meta name="robots" content="noindex,nofollow">
<title>{escape(title)} · {escape(site)} {sub}</title>
<style>{CSS}</style></head>
<body><header class="top"><div class="top-inner"><a class="brand" href="{root}index.html"><img src="{root}icons/icon-192.png" alt="">
<span class="brand-text"><span class="brand-name">{brand_name}</span><small>{sub}</small></span></a><nav class="topnav">{nav}</nav>{hsearch}{refresh}</div></header>
{before_main}<main class="{"wide" if wide else ""}">{banner}{body}</main>
<footer><div class="foot-inner"><div><p><b>Summaries are written by AI from the official text and can be wrong.</b> Read the decision or bill before relying on it.</p>
<p>Sources: NY State Law Reporting Bureau (Slip Opinion Service) · NY State Senate Open Legislation.</p></div>
<nav><a href="{root}decisions.html">Decisions</a><a href="{root}legislation.html">Legislation</a><a href="{root}archive.html">Archive</a><a href="{root}search.html">Search</a></nav></div></footer>
<nav class="tabbar" aria-label="Sections">{tabbar}</nav>
{APP_SCRIPT.replace("{root}", root)}{scripts}
</body></html>"""


# ------------------------------------------------------------- decision pieces

def _tags(e: dict) -> str:
    out = []
    st = std_status(e)
    if st:
        out.append(f'<span class="tag std">{STANDARD_LABELS[st]}</span>')
    elif e.get("sets_standard") and not e.get("full"):
        out.append('<span class="tag std">May set a standard</span>')
    disp = e.get("disposition")
    if disp and disp != "other":
        out.append(f'<span class="tag {disp}">{escape(disp.capitalize())}</span>')
    if e.get("dissent"):
        out.append('<span class="tag dissent">Dissent</span>')
    if e.get("opinion"):
        out.append('<span class="tag">Opinion</span>')
    return f'<div class="tags">{"".join(out)}</div>' if out else ""


def _meta(e: dict, short: bool = False) -> str:
    bits = [fmt_date(e.get("decided"))]
    if not short:
        bits.append(e["cite"])
    elif e.get("disposition") and e["disposition"] != "other":
        bits.append(e["disposition"].capitalize())
    return " · ".join(escape(b) for b in bits if b)


def _full_card(e: dict) -> str:
    f = e["full"]
    std_note = (f.get("standard") or {}).get("note") if std_status(e) else ""
    rows = [("The standard", std_note), ("Background", f.get("background")), ("Holding", f.get("holding")),
            ("Dissent", f.get("dissent"))]
    dl = "".join(f"<dt>{k}</dt><dd>{escape(v)}</dd>" for k, v in rows if v)
    quote = ""
    if f.get("quote"):
        quote = f'<blockquote>“{escape(f["quote"].strip().strip(chr(34)))}”<cite>From the decision</cite></blockquote>'
    flag = "" if f.get("quote") else '<p class="flag">No quotation could be checked against the text.</p>'
    if f.get("economy"):
        flag += '<p class="flag">Written by the lower-cost model to stay within the weekly budget.</p>'
    auth = f'<p class="auth">Turns on: {escape(" · ".join(f["authorities"]))}</p>' if f.get("authorities") else ""
    return (f'<article class="card" id="d-{escape(e["id"])}"><a class="name" href="{escape(e["url"])}">{escape(e["name"])}</a>'
            f'<div class="sub-meta">{_meta(e)}</div>{_tags(e)}'
            f'<p class="takeaway">{escape(f.get("takeaway") or e.get("one_line") or "")}</p>'
            f'<dl>{dl}</dl>{quote}{auth}{flag}</article>')


def _also_item(e: dict) -> str:
    note = ""
    if e.get("skipped_for_budget"):
        note = ' <i class="flag">Qualified for a full write-up; skipped when the weekly budget ran out.</i>'
    return (f'<li id="d-{escape(e["id"])}"><a href="{escape(e["url"])}">{escape(e["name"])}</a>'
            f'<div class="sub-meta">{_meta(e, short=True)}</div>{escape(e.get("one_line") or "")}{note}</li>')


def _spend_line(rec: dict) -> str:
    s = rec.get("spend")
    if not s:
        return ""
    return f'<p class="flag">AI cost this week: ${s["spent"]:.2f} of the ${s["limit"]:.2f} weekly cap.</p>'


def _links(items: list[dict]) -> str:
    return ", ".join(f'<a href="{escape(u["url"])}">{escape(u.get("title") or u["id"])}</a>' for u in items)


def court_counts(entries: list[dict]) -> dict[str, tuple[int, int]]:
    out = {}
    for label in COURT_ORDER:
        mine = [e for e in entries if e["court"] == label]
        out[label] = (len(mine), sum(1 for e in mine if e.get("full")))
    return out


def _court_section(label: str, entries: list[dict], case_types: list[str]) -> str:
    mine = [e for e in entries if e["court"] == label]
    full = sum(1 for e in mine if e.get("full"))
    tagline = "New York's highest court" if label == "Court of Appeals" else COURT_SHORT[label]
    head = (f'<div class="court-head"><div><div class="tag-court">{escape(tagline)}</div>'
            f'<h2>{escape(COURT_NAME[label])}</h2></div>'
            f'<span class="count">{len(mine)} decision{"s" if len(mine) != 1 else ""} · {full} full write-up{"s" if full != 1 else ""}</span></div>')
    if not mine:
        return (f'<section class="court" id="{COURT_SLUG[label]}">{head}'
                '<div class="empty small">No decisions in your categories were released this week.</div></section>')
    groups: dict[str, list] = {}
    for e in mine:
        groups.setdefault(e["case_type"], []).append(e)
    order = [t for t in case_types if t in groups] + sorted(t for t in groups if t not in case_types and t != UNSORTED)
    if UNSORTED in groups:
        order.append(UNSORTED)
    cslug = COURT_SLUG[label]
    html_ = ""
    if len(order) > 1:   # topic index for this court: tap a case type to jump to it
        html_ += ('<nav class="ctype-index" aria-label="Case types">' + "".join(
            f'<a href="#{cslug}-{slug(t)}">{escape(t)}<b>{len(groups[t])}</b></a>' for t in order) + '</nav>')
    for t in order:
        items = sorted(groups[t], key=lambda e: e.get("decided") or "", reverse=True)
        if t == UNSORTED:
            html_ += (f'<h3 class="ctype" id="{cslug}-{slug(t)}">{UNSORTED}<span>{len(items)}</span></h3>'
                      '<details class="also" open><summary>The AI could not sort these. Read them directly.</summary><ul>'
                      + "".join(f'<li id="d-{escape(e["id"])}"><a href="{escape(e["url"])}">{escape(e["name"])}</a>'
                                f'<div class="sub-meta">{_meta(e)}</div></li>' for e in items) + "</ul></details>")
            continue
        fulls = [e for e in items if e.get("full")]
        rest = [e for e in items if not e.get("full")]
        html_ += (f'<h3 class="ctype" id="{cslug}-{slug(t)}">{escape(t)}<span>{len(items)}</span></h3>'
                  + "".join(_full_card(e) for e in fulls))
        if rest:
            label_ = "Also decided" if fulls else "Decided"
            html_ += (f'<details class="also"{"" if fulls else " open"}><summary>{label_} ({len(rest)})</summary>'
                      f'<ul>{"".join(_also_item(e) for e in rest)}</ul></details>')
    return f'<section class="court" id="{COURT_SLUG[label]}">{head}{html_}</section>'


def decisions_body(rec: dict, case_types: list[str]) -> str:
    if not rec:
        return ('<p class="eyebrow">Appellate decisions</p><h1>Nothing yet</h1>'
                '<div class="empty">The first weekly digest will appear here after the Saturday run.</div>')
    entries = rec.get("entries", [])
    full = sum(1 for e in entries if e.get("full"))
    left_out = rec.get("excluded", {})
    left_txt = ""
    if sum(left_out.values()):
        parts = ", ".join(f"{n} {EXCLUDED_LABELS.get(k, k)}" for k, n in sorted(left_out.items(), key=lambda x: -x[1]))
        left_txt = f" · {sum(left_out.values())} left out ({parts})"
    counts = court_counts(entries)
    jump = "".join(
        f'<a href="#{COURT_SLUG[c]}" class="{"" if counts[c][0] else "zero"}">{escape(COURT_SHORT[c])}<b>{counts[c][0]}</b></a>'
        for c in COURT_ORDER)
    span = f' · decided {escape(fmt_range(rec.get("range")))}' if rec.get("range") else ""
    head = (f'<p class="eyebrow">Weekly digest · {escape(fmt_date(rec["generated"]))}</p>'
            f'<h1>Appellate decisions</h1>'
            f'<p class="meta">{len(entries)} decision{"s" if len(entries) != 1 else ""}{span} · {full} full write-ups{escape(left_txt)}</p>')
    if rec.get("out_of_credit"):
        head += ('<div class="notice">The Anthropic account ran out of credit during this run, so some decisions have only '
                 'a one-line note. Add credit at console.anthropic.com; the next run picks up where this one stopped.</div>')
    elif rec.get("budget_hit"):
        head += ('<div class="notice">The weekly cap was reached. Anything not yet sorted carries over to next week; '
                 'cases that qualified for a full write-up but missed it are marked below.</div>')
    moved = sorted((e for e in entries if std_status(e)),
                   key=lambda e: (["new", "changed", "clarified"].index(std_status(e)), court_rank(e["court"])))
    box = ""
    if moved:
        box = ('<div class="standards"><h3>New and changed standards this week</h3><ul>' + "".join(
            f'<li><a href="#d-{escape(e["id"])}">{escape(e["name"])}</a><span>{escape(COURT_SHORT.get(e["court"], e["court"]))} · '
            f'{STANDARD_LABELS[std_status(e)]}</span><p>{escape((e["full"].get("standard") or {}).get("note") or e["full"].get("takeaway") or "")}</p></li>'
            for e in moved) + '</ul></div>')
    sections = box + "".join(_court_section(c, entries, case_types) for c in COURT_ORDER)
    others = [e for e in entries if e["court"] not in COURT_ORDER]
    if others:
        sections += _court_section_misc(others, case_types)
    extra = ""
    if rec.get("unreadable"):
        extra += f'<div class="notice">Could not be read after three tries, so check these yourself: {_links(rec["unreadable"])}</div>'
    if rec.get("dropped_stale"):
        extra += f'<div class="notice">Waited three weeks without being read, and were dropped: {_links(rec["dropped_stale"])}</div>'
    if rec.get("carried_over"):
        extra += f'<p class="flag">{rec["carried_over"]} decision(s) will carry over to next week\'s digest.</p>'
    return head + f'<nav class="jumpbar" aria-label="Courts">{jump}</nav>' + sections + extra + _spend_line(rec)


def _court_section_misc(entries, case_types):
    items = "".join(_also_item(e) for e in entries)
    return (f'<section class="court" id="other-courts"><div class="court-head"><h2>Other courts</h2></div>'
            f'<details class="also" open><summary>Decided ({len(entries)})</summary><ul>{items}</ul></details></section>')


# ----------------------------------------------------------- legislation pieces

def _bill_numbers(b: dict) -> str:
    return " / ".join([b["print_no"]] + [s for s in b.get("same_as", []) if s != b["print_no"]])


def _bill_card(b: dict) -> str:
    meta = " · ".join(x for x in (b.get("sponsor"), b.get("law_section")) if x)
    tags = f'<span class="tag {"signed" if b["event"] == "signed" else ""}">{escape(b["stage"])}</span>'
    tags += "".join(f'<span class="tag area">{escape(a)}</span>' for a in b.get("areas", []))
    rows = [("Official summary", b.get("what_it_does") or "The AI summary is unavailable; open the bill for its text.")
            if b.get("official_summary") else ("What it does", b.get("what_it_does")),
            ("Effective", b.get("effective"))]
    dl = "".join(f"<dt>{k}</dt><dd>{escape(v)}</dd>" for k, v in rows if v)
    return (f'<article class="card" id="b-{escape(bill_key(b))}"><a class="name" href="{escape(b["url"])}">{escape(_bill_numbers(b))}</a>'
            f'<div class="sub-meta">{escape(meta)}</div><div class="tags">{tags}</div>'
            f'<p class="takeaway">{escape(b.get("takeaway") or b.get("title") or "")}</p>'
            f'<dl><dt>Title</dt><dd>{escape(b.get("title") or "")}</dd>{dl}</dl></article>')


def bill_topic(b: dict, topics: list[str]) -> str:
    t = b.get("topic")
    return t if t in topics else (topics[-1] if topics else "Other")


def legislation_body(rec: dict, areas: list[str], topics: list[str]) -> str:
    if not rec:
        return ('<p class="eyebrow">Legislation</p><h1>Nothing yet</h1>'
                '<div class="empty">The first weekly digest will appear here after the Saturday run.</div>')
    entries = rec.get("entries", [])
    signed = sum(1 for b in entries if b["event"] == "signed")
    proposed = sum(1 for b in entries if b["event"] != "signed")
    head = (f'<p class="eyebrow">Weekly digest · {escape(fmt_date(rec["generated"]))}</p>'
            f'<h1>Legislation</h1><p class="lead">Every bill the Governor signs, and every newly introduced bill '
            f'that would affect the court system.</p>'
            f'<p class="meta">{signed} signed into law · {proposed} proposed bill{"s" if proposed != 1 else ""} affecting the courts'
            f' · activity {escape(fmt_range(rec.get("range")))}</p>')
    ck = rec.get("checked") or {}
    if rec.get("out_of_credit"):
        head += ('<div class="notice">The Anthropic account ran out of credit during this run. Signed laws after that point '
                 'are listed with the Senate\'s own summary instead of an AI summary. Add credit at console.anthropic.com.</div>')
    elif ck.get("ai_errors"):
        head += (f'<div class="notice">The AI could not process {ck["ai_errors"]} bill{"s" if ck["ai_errors"] != 1 else ""} '
                 f'({escape(ck.get("first_ai_error") or "unknown error")}). Signed laws among them are listed with the '
                 'Senate\'s own summary.</div>')
    if rec.get("retry_queued"):
        head += (f'<div class="notice">{rec["retry_queued"]} proposed bill{"s" if rec["retry_queued"] != 1 else ""} could not be '
                 'screened and will be tried again in the next run.</div>')
    if rec.get("error"):
        head += f'<div class="notice">{escape(rec["error"])}</div>'
    if rec.get("unscreened"):
        head += (f'<div class="notice">The weekly cap was reached before {rec["unscreened"]} candidate bill(s) '
                 'could be screened. They are not shown.</div>')
    by_topic: dict[str, list] = {}
    for b in entries:
        by_topic.setdefault(bill_topic(b, topics), []).append(b)
    order = [t for t in topics if t in by_topic]
    body = ""
    if order:
        jump = "".join(f'<a href="#t-{slug(t)}">{escape(t)}<b>{len(by_topic[t])}</b></a>' for t in order)
        body += f'<nav class="jumpbar" aria-label="Topics">{jump}</nav>'
        for t in order:
            items = sorted(by_topic[t], key=lambda b: (EVENT_ORDER.index(b["event"]), b.get("event_date") or ""))
            body += (f'<section class="court topic" id="t-{slug(t)}"><div class="court-head"><h2>{escape(t)}</h2>'
                     f'<span class="count">{len(items)} bill{"s" if len(items) != 1 else ""}</span></div>'
                     + "".join(_bill_card(b) for b in items) + "</section>")
    elif not rec.get("error"):
        ck = rec.get("checked") or {}
        checked = ck.get("bills_read")
        detail = f" The tracker read {checked} bill{'s' if checked != 1 else ''} with activity in that window." if checked else ""
        if ck and not checked and not ck.get("changed_feed") and not ck.get("search"):
            detail = " The Senate's legislation service reported no bill activity for these dates."
        body += (f'<div class="empty">No bills were signed, and no bills affecting the courts were introduced, during '
                 f'{escape(fmt_range(rec.get("range")))}.{escape(detail)}</div>')
    return head + body + _spend_line(rec)


# ------------------------------------------------------------- landing

def landing_body(dec: dict, leg: dict, config: dict, topics: list[str]) -> tuple[str, str]:
    """Returns (hero html placed above <main>, main body)."""
    entries = dec.get("entries", []) if dec else []
    bills = leg.get("entries", []) if leg else []
    counts = court_counts(entries)
    full = sum(1 for e in entries if e.get("full"))
    updated = fmt_long(dec["generated"]) if dec else "after the first Saturday digest"
    stats = [(len(entries), "decisions this week"), (full, "full write-ups"),
             (sum(1 for b in bills if b["event"] == "signed"), "bills signed into law"),
             (sum(1 for b in bills if b["event"] != "signed"), "proposed court bills")]
    hero = (f'<section class="hero"><div class="hero-inner"><p class="eyebrow">Updated {escape(updated)}</p>'
            f'<h1 class="masthead">{escape(SITE.rstrip("!"))}<em>!</em></h1>'
            f'<p class="masthead-sub">{escape(SUBTITLE)}</p>'
            '<p class="sub">Every new decision from the Court of Appeals and all four Appellate Division departments: '
            'civil, criminal, Family Court, Court of Claims and more. Plus every bill the Governor signs and every '
            'proposed bill that would affect the courts. Sorted, summarized and linked to the official text.</p>'
            '<form class="bigsearch" action="search.html" role="search"><input name="q" type="search" '
            'placeholder="Search cases or bills" aria-label="Search"><button>Search</button></form>'
            '<p class="hint">Try “summary judgment”, “CPLR 3211”, “custody”, or a bill number such as “S1234”.</p>'
            '<div class="stats">' + "".join(f'<div class="stat"><b>{n}</b><span>{escape(l)}</span></div>' for n, l in stats)
            + '</div></div></section>')

    cards = "".join(
        f'<a class="court-card" href="decisions.html#{COURT_SLUG[c]}"><div class="short">{escape(COURT_SHORT[c])}</div>'
        f'<div class="full">{escape(COURT_NAME[c].replace("Appellate Division, ", ""))}</div>'
        f'<div class="num">{counts[c][0]}</div><div class="lbl">'
        f'{("decision" if counts[c][0] == 1 else "decisions") + " · " + str(counts[c][1]) + " full" if counts[c][0] else "none this week"}</div></a>'
        for c in COURT_ORDER)
    body = (f'<div class="section-head"><h2>This week by court</h2><a href="decisions.html">All decisions →</a></div>'
            f'<div class="courts-grid">{cards}</div>')

    always = config["courts"]["scope"].get("always_full_case_types", [])
    keys = sorted((e for e in entries if e.get("full")),
                  key=lambda e: (writeup_rank(e, always), court_rank(e["court"])))[:6]
    if keys:
        body += ('<div class="section-head"><h2>Key decisions</h2><a href="decisions.html">See all write-ups →</a></div>'
                 '<p class="section-sub">New and changed legal standards first, then Court of Appeals rulings, dissents, '
                 'Election Law, full opinions and reversals.</p>'
                 '<div class="key-grid">' + "".join(
                     f'<div class="key"><span class="court-pill">{escape(COURT_SHORT.get(e["court"], e["court"]))} · '
                     f'{escape(e["case_type"])}</span><a class="name" href="decisions.html#d-{escape(e["id"])}">{escape(e["name"])}</a>'
                     f'{_tags(e)}<p>{escape(e["full"].get("takeaway") or e.get("one_line") or "")}</p></div>' for e in keys)
                 + '</div>')

    body += '<div class="section-head"><h2>Legislation</h2><a href="legislation.html">All legislation →</a></div>'
    if bills:
        top = sorted(bills, key=lambda b: ("Court system" not in b.get("areas", []), EVENT_ORDER.index(b["event"]),
                                           b.get("event_date") or ""))[:4]
        body += "".join(
            f'<div class="bill-row"><a class="no" href="legislation.html#b-{escape(bill_key(b))}">{escape(_bill_numbers(b))}</a>'
            f'<div><p>{escape(b.get("takeaway") or b.get("title") or "")}</p>'
            f'<div class="sub-meta">{escape(bill_topic(b, topics))} · {escape(b["stage"])}</div></div></div>' for b in top)
    else:
        body += ('<div class="empty small">No bills were signed, and no bills affecting the courts were introduced, '
                 'this week. Introductions pick up when the Legislature returns in January.</div>')

    body += ('<div class="section-head"><h2>How it works</h2></div><div class="how">'
             '<div><b>1</b><h4>Collected every morning</h4><p>The tracker reads the Law Reporting Bureau’s decision feeds '
             'daily, and the State Senate’s legislation service each week.</p></div>'
             '<div><b>2</b><h4>Sorted and summarized</h4><p>Every decision is filed by court and case type. Decisions that '
             'announce or change a legal standard, Court of Appeals rulings, opinions, reversals and dissents get a full '
             'write-up; the rest get one line. Signed laws and court bills are filed by topic.</p></div>'
             '<div><b>3</b><h4>Checked against the source</h4><p>Quoted holdings are matched word for word against the '
             'decision, and every entry links to the official text.</p></div></div>')
    return hero, body


# ------------------------------------------------------------- archive

def archive_body(store, case_types) -> str:
    dweeks, lweeks = store.weeks("decisions"), store.weeks("legislation")
    recs = {d: store.load_week("decisions", d) for d in dweeks}
    lrecs = {d: store.load_week("legislation", d) for d in lweeks}
    jump = "".join(f'<a href="#a-{COURT_SLUG[c]}">{escape(COURT_SHORT[c])}</a>' for c in COURT_ORDER)
    jump += '<a href="#a-legislation">Legislation</a>'
    body = ('<p class="eyebrow">Every weekly digest</p><h1>Archive</h1>'
            '<p class="lead">Each court and legislation has its own section. Pick a week to open that court’s part of it, '
            'or <a href="search.html">search every week at once</a>.</p>'
            f'<nav class="jumpbar" aria-label="Archive sections">{jump}</nav>')
    if not dweeks and not lweeks:
        return body + '<div class="empty">No digests yet.</div>'
    for c in COURT_ORDER:
        rows = []
        tagline = "New York's highest court" if c == "Court of Appeals" else COURT_SHORT[c]
        for d in dweeks:
            r = recs[d]
            n, f = court_counts(r.get("entries", []))[c]
            when = escape(fmt_date(d))
            if n:
                rows.append(f'<li><a href="decisions/{d}.html#{COURT_SLUG[c]}">{when} digest</a>'
                            f'<span>{n} decision{"s" if n != 1 else ""} · {f} full</span></li>')
            else:
                rows.append(f'<li class="zero">{when} digest<span>none</span></li>')
        body += (f'<section class="arch" id="a-{COURT_SLUG[c]}"><div class="court-head"><div>'
                 f'<div class="tag-court">{escape(tagline)}</div><h2>{escape(COURT_NAME[c])}</h2></div></div>'
                 f'<ul class="weeks">{"".join(rows)}</ul></section>')
    rows = []
    for d in lweeks:
        r = lrecs[d]
        n = len(r.get("entries", []))
        when = escape(fmt_date(d))
        cls = "" if n else ' class="zero"'
        rows.append(f'<li{cls}><a href="legislation/{d}.html">{when} digest</a><span>{n} bill{"s" if n != 1 else ""}</span></li>')
    body += ('<section class="arch" id="a-legislation"><div class="court-head"><div><div class="tag-court">Legislation</div>'
             f'<h2>Bills by week</h2></div></div><ul class="weeks">{"".join(rows) or "<li>None yet</li>"}</ul></section>')
    return body


# ------------------------------------------------------------- search

def search_body() -> str:
    return ('<p class="eyebrow">Every week, every court</p><h1>Search</h1>'
            '<label class="searchbox">' + svg("search") +
            '<input id="q" type="search" placeholder="Case name, statute, topic or bill number" autocomplete="off" '
            'autocapitalize="off" spellcheck="false" aria-label="Search"></label>'
            '<div class="filters" id="filters"><button data-kind="all" class="on">All</button>'
            '<button data-kind="d">Decisions</button><button data-kind="b">Legislation</button>'
            '<select id="court" aria-label="Court"><option value="">All courts</option>'
            + "".join(f'<option value="{i}">{escape(c[3] if i else c[2])}</option>' for i, c in enumerate(COURTS))
            + '</select><select id="when" aria-label="Dates"><option value="0">Any time</option>'
            '<option value="30">Past 30 days</option><option value="90">Past 90 days</option>'
            '<option value="year">This year</option><option value="custom">Choose dates…</option></select></div>'
            '<div class="filters range" id="range" hidden><label>From <input id="from" type="date"></label>'
            '<label>To <input id="to" type="date"></label></div>'
            '<div id="count"></div><div id="results"></div><div id="fulltext"></div>'
            '<div class="tips" id="tips"><p>Search every summary the tracker has written: case names '
            '(<code>Patterson v Meta</code>), statutes (<code>CPLR 3212</code>, <code>Labor Law 240</code>), '
            'topics (<code>custody relocation</code>), or bill numbers (<code>S1234</code>).</p>'
            '<p>All words must match. Leave the box empty and pick a court or dates to browse everything in that range, '
            'newest first. Dates are decision dates for cases and action dates for bills.</p>'
            '<p>Results open the case in its weekly page; “Official text” opens the court’s copy.</p></div>')


def build_index(store, topics: list[str]) -> dict:
    d_rows, b_rows = [], []
    for week in store.weeks("decisions"):
        for e in store.load_week("decisions", week).get("entries", []):
            f = e.get("full") or {}
            d_rows.append({
                "i": e["id"], "n": e["name"], "c": court_rank(e["court"]), "t": e.get("decided") or week,
                "y": e.get("case_type", ""), "p": e.get("disposition", ""), "w": week, "u": e["url"],
                "s": f.get("takeaway") or e.get("one_line") or "", "h": f.get("holding") or "",
                "a": " ".join(f.get("authorities") or []), "f": 1 if f else 0,
                "z": STANDARD_LABELS.get(std_status(e) or "", ""),
            })
    for week in store.weeks("legislation"):
        for b in store.load_week("legislation", week).get("entries", []):
            b_rows.append({
                "k": bill_key(b), "n": _bill_numbers(b), "x": b.get("title", ""), "o": bill_topic(b, topics),
                "g": b.get("stage", ""), "s": b.get("takeaway") or b.get("what_it_does") or "", "w": week,
                "u": b["url"], "t": b.get("event_date") or week, "a": " ".join(b.get("areas", [])),
            })
    return {"v": 1, "courts": [c[3] for c in COURTS], "d": d_rows, "b": b_rows}


# ------------------------------------------------------------- writing

SITE, SUBTITLE, SHORT_NAME = "Hear Ye!", "The Weekly New York Appellate Digest", "Hear Ye!"


def write_site(store, config: dict, sample: bool = False) -> list[str]:
    global SITE, SUBTITLE, SHORT_NAME
    g = config["general"]
    SITE = g.get("site_title", SITE)
    SUBTITLE = g.get("site_subtitle", "")
    SHORT_NAME = g.get("short_name", SITE)
    site = SITE
    case_types = config["courts"]["scope"]["case_types"]
    areas = list(config["legislation"]["areas"].keys())
    topics = config["legislation"].get("topics") or ["Other"]
    docs = store.docs
    for sub in ("decisions", "legislation", "icons"):
        (docs / sub).mkdir(exist_ok=True)
    (docs / ".nojekyll").write_text("")
    written = []

    def out(path, text):
        (docs / path).write_text(text, encoding="utf-8")
        written.append(path)

    static = Path(__file__).resolve().parent / "static"
    for f in (static / "icons").glob("*.png"):
        shutil.copyfile(f, docs / "icons" / f.name)
    for name in ("sw.js", "search.js"):
        shutil.copyfile(static / name, docs / name)
        written.append(name)
    manifest = {
        "name": f"{site} {SUBTITLE}", "short_name": SHORT_NAME,
        "description": "Every New York appellate decision each week, plus signed laws and proposed bills affecting the courts",
        "start_url": "./index.html", "scope": "./", "display": "standalone", "orientation": "portrait",
        "background_color": "#fbfaf6", "theme_color": "#1c3460",
        "icons": [
            {"src": "icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": "icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
            {"src": "icons/apple-touch-icon.png", "sizes": "180x180", "type": "image/png"},
        ],
    }
    out("manifest.webmanifest", json.dumps(manifest, indent=1))

    dweeks, lweeks = store.weeks("decisions"), store.weeks("legislation")
    for d in dweeks:
        rec = store.load_week("decisions", d)
        out(f"decisions/{d}.html", page(f"Decisions, week of {fmt_date(d)}", site, "decisions", "../",
                                        decisions_body(rec, case_types), sample))
    for d in lweeks:
        rec = store.load_week("legislation", d)
        out(f"legislation/{d}.html", page(f"Legislation, week of {fmt_date(d)}", site, "legislation", "../",
                                          legislation_body(rec, areas, topics), sample))
    latest_d = store.load_week("decisions", dweeks[0]) if dweeks else {}
    latest_l = store.load_week("legislation", lweeks[0]) if lweeks else {}

    hero, body = landing_body(latest_d, latest_l, config, topics)
    out("index.html", page("Home", site, "home", "", body, sample, wide=True, before_main=hero))
    out("decisions.html", page("Decisions", site, "decisions", "", decisions_body(latest_d, case_types), sample))
    out("legislation.html", page("Legislation", site, "legislation", "", legislation_body(latest_l, areas, topics), sample))
    out("archive.html", page("Archive", site, "archive", "", archive_body(store, case_types), sample))
    out("search.html", page("Search", site, "search", "", search_body(), sample,
                            scripts='<script src="search.js" defer></script>'))
    out("search-index.json", json.dumps(build_index(store, topics), ensure_ascii=False, separators=(",", ":")))
    return written
