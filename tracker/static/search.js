// Site search: loads search-index.json once, then filters it as you type. No server needed.
(function () {
  "use strict";
  var input = document.getElementById("q");
  var results = document.getElementById("results");
  var countEl = document.getElementById("count");
  var tips = document.getElementById("tips");
  var courtSel = document.getElementById("court");
  var kindButtons = document.querySelectorAll("#filters button");
  var whenSel = document.getElementById("when"), rangeRow = document.getElementById("range");
  var fromEl = document.getElementById("from"), toEl = document.getElementById("to");
  var fulltext = document.getElementById("fulltext");
  var kind = "all", index = null, docs = [], shown = 50, timer = null;

  function iso(d) { return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
  function preset(days) {
    var now = new Date();
    if (days === "0") { fromEl.value = ""; toEl.value = ""; }
    else if (days === "year") { fromEl.value = now.getFullYear() + "-01-01"; toEl.value = ""; }
    else { var d = new Date(now); d.setDate(d.getDate() - Number(days)); fromEl.value = iso(d); toEl.value = ""; }
  }
  function showRange(on) { rangeRow.hidden = !on; }

  function norm(s) {
    return (s || "").toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "")
      .replace(/[‘’]/g, "'").replace(/§/g, " § ").replace(/[^a-z0-9§']+/g, " ").trim();
  }
  function esc(s) {
    return (s || "").replace(/[&<>"]/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]; });
  }
  function reEsc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
  function mark(text, tokens) {
    var ts = tokens.filter(function (t) { return t.length > 1; }).map(reEsc);
    if (!ts.length) return esc(text);
    var parts = (text || "").split(new RegExp("(" + ts.join("|") + ")", "gi"));
    return parts.map(function (p, i) { return i % 2 ? "<mark>" + esc(p) + "</mark>" : esc(p); }).join("");
  }
  function fmtDate(iso) {
    if (!iso) return "";
    var d = new Date(iso + "T12:00:00");
    return d.toLocaleDateString("en-US", {month: "short", day: "numeric", year: "numeric"});
  }
  function cut(s, n) { return s && s.length > n ? s.slice(0, n - 1).replace(/\s+\S*$/, "") + "…" : (s || ""); }

  function prepare(data) {
    var courts = data.courts || [];
    (data.d || []).forEach(function (r) {
      docs.push({
        kind: "d", court: r.c, date: r.t, full: r.f,
        name: norm(r.n), facet: norm([courts[r.c] || "", r.y, r.a, r.z || ""].join(" ")), rest: norm([r.p, r.s, r.h, r.i].join(" ")),
        html: function (tokens) {
          var meta = [courts[r.c] || "", fmtDate(r.t), r.y, r.p && r.p !== "other" ? r.p[0].toUpperCase() + r.p.slice(1) : ""]
            .filter(Boolean).map(esc).join(" · ");
          return '<div class="result"><div class="kind">Decision' + (r.f ? " · full write-up" : "") + (r.z ? " · " + esc(r.z) : "") + '</div>' +
            '<a class="name" href="decisions/' + r.w + '.html#d-' + encodeURIComponent(r.i) + '">' + mark(r.n, tokens) + '</a>' +
            '<div class="sub-meta">' + meta + '</div>' +
            (r.s ? "<p>" + mark(cut(r.s, 280), tokens) + "</p>" : "") +
            '<a class="official" href="' + esc(r.u) + '">Official text ↗</a></div>';
        }
      });
    });
    (data.b || []).forEach(function (r) {
      docs.push({
        kind: "b", court: -1, date: r.t, full: 1,
        name: norm(r.n + " " + r.n.replace(/[^A-Za-z0-9]/g, "")), facet: norm([r.o, r.a].join(" ")), rest: norm([r.x, r.g, r.s].join(" ")),
        html: function (tokens) {
          return '<div class="result"><div class="kind">Bill · ' + esc(r.o) + '</div>' +
            '<a class="name" href="legislation/' + r.w + '.html#b-' + encodeURIComponent(r.k) + '">' + mark(r.n, tokens) + '</a>' +
            '<div class="sub-meta">' + esc(r.g) + '</div>' +
            "<p>" + mark(cut(r.s || r.x, 280), tokens) + "</p>" +
            '<a class="official" href="' + esc(r.u) + '">Bill on nysenate.gov ↗</a></div>';
        }
      });
    });
  }

  function run() {
    var q = input.value.trim();
    var from = fromEl.value, to = toEl.value;
    var params = new URLSearchParams();
    if (q) params.set("q", q);
    if (from) params.set("from", from);
    if (to) params.set("to", to);
    if (courtSel.value !== "") params.set("court", courtSel.value);
    if (kind !== "all") params.set("type", kind);
    history.replaceState(null, "", location.pathname + (params.toString() ? "?" + params : ""));
    var browsing = !q && (from || to || courtSel.value !== "" || kind !== "all");
    fulltext.innerHTML = q ? 'Looking for words inside the full opinions? <a href="https://www.google.com/search?q=' +
      encodeURIComponent("site:nycourts.gov/reporter " + q) + '" target="_blank" rel="noopener">Search the court\'s published opinions ↗</a>' : "";
    if (!q && !browsing) { results.innerHTML = ""; countEl.textContent = ""; tips.style.display = ""; return; }
    tips.style.display = "none";
    if (!index) { countEl.textContent = "Loading…"; return; }
    var tokens = norm(q).split(" ").filter(Boolean);
    var court = courtSel.value === "" ? null : Number(courtSel.value);
    var hits = [];
    docs.forEach(function (d) {
      if (kind !== "all" && d.kind !== kind) return;
      if (court !== null && d.court !== court) return;
      if (from && d.date < from) return;
      if (to && d.date > to) return;
      var score = 0;
      for (var i = 0; i < tokens.length; i++) {
        var t = tokens[i];
        if (d.name.indexOf(t) !== -1) score += 5;
        else if (d.facet.indexOf(t) !== -1) score += 3;
        else if (d.rest.indexOf(t) !== -1) score += 1;
        else return;
      }
      hits.push({d: d, score: score + (d.full ? 0.5 : 0)});
    });
    function byDate(a, b) { return b.d.date > a.d.date ? 1 : b.d.date < a.d.date ? -1 : 0; }
    hits.sort(tokens.length ? function (a, b) { return b.score - a.score || byDate(a, b); } : byDate);
    countEl.textContent = hits.length ? hits.length + " result" + (hits.length === 1 ? "" : "s") :
      (tokens.length ? "No matches. Try fewer or different words, or widen the dates." : "Nothing matches those filters.");
    var html = hits.slice(0, shown).map(function (h) { return h.d.html(tokens); }).join("");
    if (hits.length > shown) html += '<div class="filters"><button id="more">Show more</button></div>';
    results.innerHTML = html;
    var more = document.getElementById("more");
    if (more) more.addEventListener("click", function () { shown += 50; run(); });
  }
  function schedule() { shown = 50; clearTimeout(timer); timer = setTimeout(run, 120); }

  kindButtons.forEach(function (b) {
    b.addEventListener("click", function () {
      kindButtons.forEach(function (x) { x.classList.remove("on"); });
      b.classList.add("on"); kind = b.getAttribute("data-kind"); courtSel.disabled = kind === "b"; schedule();
    });
  });
  courtSel.addEventListener("change", schedule);
  input.addEventListener("input", schedule);
  whenSel.addEventListener("change", function () {
    var v = whenSel.value;
    if (v === "custom") { showRange(true); fromEl.focus(); return; }
    preset(v); showRange(false); schedule();
  });
  [fromEl, toEl].forEach(function (el) { el.addEventListener("change", schedule); });

  var startParams = new URLSearchParams(location.search);
  var start = startParams.get("q");
  if (start) input.value = start;
  if (startParams.get("from")) fromEl.value = startParams.get("from");
  if (startParams.get("to")) toEl.value = startParams.get("to");
  if (fromEl.value || toEl.value) { whenSel.value = "custom"; showRange(true); }
  if (startParams.get("court") !== null) courtSel.value = startParams.get("court");
  var startType = startParams.get("type");
  if (startType === "d" || startType === "b") {
    kind = startType;
    kindButtons.forEach(function (x) { x.classList.toggle("on", x.getAttribute("data-kind") === kind); });
    courtSel.disabled = kind === "b";
  }
  input.focus();
  run();
  fetch("search-index.json").then(function (r) { return r.json(); }).then(function (data) {
    index = data; prepare(data); run();
  }).catch(function () { countEl.textContent = "The search index could not be loaded. Check your connection and try again."; });
})();
