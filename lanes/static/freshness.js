/* What the page works out from the viewer's clock: how old each lane is, and which outages have begun or ended since
 * the page was built. GitHub runs the build every few hours, so a reading that was fresh then can be old when read. */
(function (root) {
  "use strict";
  var STALE_MINUTES = 90, RECENT_MS = 7 * 86400000;

  // Minutes from an ISO time to now. A missing time counts as infinitely old.
  function age(iso, now) { var t = Date.parse(iso || ""); return isFinite(t) ? (now - t) / 60000 : Infinity; }

  // The age of the oldest of the given times.
  function oldest(times, now) { return Math.max.apply(null, times.map(function (x) { return age(x, now); })); }

  function ageText(minutes) {
    if (!isFinite(minutes)) return "an unknown time";
    if (minutes < 120) return Math.round(minutes) + " minutes";
    if (minutes < 2880) return Math.round(minutes / 60) + " hours";
    return Math.round(minutes / 1440) + " days";
  }

  // The outage tables as they stand now, not as they stood at the build.
  function regroup(lane, now) {
    var out = { active: [], scheduled: [], recent: [] };
    (lane.active || []).concat(lane.scheduled || []).forEach(function (r) {
      var start = Date.parse(r.start || ""), stop = Date.parse(r.stop || "");
      if (start > now) out.scheduled.push(r);
      else if (!(stop <= now)) out.active.push(r);
      else out.recent.push(Object.assign({}, r, { note: "ended as planned; no final-times message yet" }));
    });
    out.recent = (lane.recent || []).concat(out.recent).filter(function (r) { return now - Date.parse(r.stop) <= RECENT_MS; });
    return out;
  }

  // Satellites named in the rows, each counted once.
  function satellites(rows) {
    var seen = {};
    rows.forEach(function (r) { seen[r.svn || r.prn || r.number] = 1; });
    return Object.keys(seen).length;
  }

  // HF is 3 to 30 MHz. A highest affected frequency of 3 MHz or less leaves the whole band clear.
  function reachesHF(mhz) { return mhz > 3; }

  // NOAA's raw status text in a plain sentence, with the original kept in brackets.
  function plain(text) {
    var m = /^NO NEW (X-RAY|PROTON) FLUX FOR (\d+) MINUTES?\.?$/i.exec((text || "").trim());
    if (!m) return text || "";
    return "NOAA had received no new " + (/x/i.test(m[1]) ? "X-ray" : "proton") + " measurement for " + m[2] +
      (m[2] === "1" ? " minute" : " minutes") + " (" + text.trim() + ")";
  }

  root.Freshness = { STALE_MINUTES: STALE_MINUTES, age: age, oldest: oldest, ageText: ageText, regroup: regroup,
    satellites: satellites, reachesHF: reachesHF, plain: plain };
})(typeof window === "undefined" ? globalThis : window);
