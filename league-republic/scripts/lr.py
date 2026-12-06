#!/usr/bin/env python3
"""lr.py — query England Korfball results on League Republic (National League + London leagues).

Reads League Republic's public JSON feed (api.leaguerepublic.com). Standard library only; Python 3.8+.
The feed allows 60 requests a minute, so calls are paced at ~1.1s and cached on disk
(~/.cache/league-republic). The League Republic *website* blocks automated requests: use the feed only.
Respects HTTPS_PROXY / HTTP_PROXY automatically.
"""

import argparse
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request

API = "https://api.leaguerepublic.com/json"
CACHE = os.path.join(os.path.expanduser("~"), ".cache", "league-republic")

# Known seasons. A season ID lists every division via getFixtureGroupsForSeason; when only group IDs are
# known, they are listed directly. Find new IDs from a browser URL: matchHub/{seasonID}/1_{groupID}/...
SEASONS = {
    "2026/27": {"groups": {"EKA": 672187342, "LKA1": 983396586, "LKA2": 561266942, "LKA3S": 85011835}},
    "2025/26": {"season_id": 418421595, "groups": {
        "EKA": 3880571, "LKA1": 397928620, "LKA2": 846341950, "LKA3S": 170366835, "LKA3C": 110586764,
        "LKA3-Central": 762331143, "LKA3A": 927080271, "LKA3B": 420359133, "EKA-Playoffs": 602162078}},
}
CURRENT = "2026/27"
ALIASES = {"NLP": "EKA", "NL": "EKA", "PREMIER": "EKA", "LRL": "LKA1", "LKA3": "LKA3S"}
MIN, HOUR = 60, 3600

_last = [0.0]


def _ssl_context():
    """Default verified TLS context. SSL_CERT_FILE / REQUESTS_CA_BUNDLE select a CA bundle (e.g. a
    TLS-inspecting proxy's). LR_RELAX_X509_STRICT=1 drops only Python 3.13+'s extra strict-X.509 checks, which
    some TLS-inspecting proxy CAs fail; the certificate chain is still verified."""
    ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE") or None)
    if os.environ.get("LR_RELAX_X509_STRICT") == "1" and hasattr(ssl, "VERIFY_X509_STRICT"):
        ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return ctx


_CTX = _ssl_context()


def die(msg):
    print(msg, file=sys.stderr)
    sys.exit(1)


def get(path, ttl, no_cache=False):
    """Fetch API path with pacing, 429 retry and an on-disk cache."""
    fname = os.path.join(CACHE, re.sub(r"[^A-Za-z0-9]+", "_", path) + ".json")
    if not no_cache and ttl > 0 and os.path.exists(fname) and time.time() - os.path.getmtime(fname) < ttl:
        with open(fname) as f:
            return json.load(f)
    for _ in range(4):
        wait = _last[0] + 1.1 - time.time()
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        req = urllib.request.Request(f"{API}/{path}.json", headers={"Accept": "application/json", "User-Agent": "korf-skills/lr.py"})
        try:
            with urllib.request.urlopen(req, timeout=60, context=_CTX) as r:
                body = r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
        except urllib.error.URLError as e:
            hint = ""
            if "CERTIFICATE_VERIFY_FAILED" in str(e.reason):
                hint = ("\nBehind a TLS-inspecting proxy? Point SSL_CERT_FILE at its CA bundle, or set "
                        "LR_RELAX_X509_STRICT=1 if the error mentions 'key usage extension'.")
            die(f"Can't reach {API}: {e.reason}{hint}\n(In a Claude sandbox, api.leaguerepublic.com must be allowed for network access.)")
        try:
            data = json.loads(body)
        except ValueError:
            die(f"Not JSON from {path}")
        if isinstance(data, dict) and (data.get("code") == 429 or data.get("status") == "error"):
            time.sleep(61)
            continue
        if isinstance(data, dict) and data.get("error"):
            die(f"{path}: {data['error']}")
        os.makedirs(CACHE, exist_ok=True)
        with open(fname, "w") as f:
            json.dump(data, f)
        return data
    die(f"Rate-limited repeatedly on {path}")


def season_cfg(s):
    if s not in SEASONS:
        die(f"Unknown season {s}. Known: {', '.join(SEASONS)}")
    return SEASONS[s]


def group_id(div, s):
    if str(div).isdigit():
        return int(div)
    key = ALIASES.get(div.upper(), div.upper())
    for k, v in season_cfg(s)["groups"].items():
        if k.upper() == key:
            return v
    die(f'Unknown division "{div}" for {s}. Known: {", ".join(season_cfg(s)["groups"])} (or pass a group ID)')


def divisions(arg, s):
    """'all' = every league division for the season (playoff groups excluded)."""
    if not arg or arg == "all":
        return [v for k, v in season_cfg(s)["groups"].items() if "playoff" not in k.lower()]
    return [group_id(arg, s)]


def ymd(d):
    return f"{d[0:4]}-{d[4:6]}-{d[6:8]}"


def scored(f):
    return f.get("result") and str(f.get("homeScore", "")).isdigit() and str(f.get("roadScore", "")).isdigit()


def team_match(name, t):
    return not t or name.lower() == t.lower() or name.lower().startswith(t.lower() + " ")


def side_stats(det, side):
    """-> {name: {start, sub, goals, pens}} from a fixture-details side."""
    out = {}
    for st in det.get(side + "LeagueStatTypes") or []:
        kind = st.get("leagueStatTypeName", "")
        for p in st.get("statistics") or []:
            n = f"{p.get('firstName', '')} {p.get('lastName', '')}".strip()
            rec = out.setdefault(n, {"start": False, "sub": False, "goals": 0.0, "pens": 0.0})
            v = float(p.get("statisticValue") or 0)
            if re.search("start", kind, re.I):
                rec["start"] = True
            elif re.search("sub", kind, re.I):
                rec["sub"] = True
            elif re.search("penal", kind, re.I):
                rec["goals"] += v
                rec["pens"] += v
            elif re.search("goal", kind, re.I):
                rec["goals"] += v
    return out


def fmt(n):
    return str(int(n)) if float(n).is_integer() else str(n)


def emit(rows, header, as_json):
    if as_json:
        print(json.dumps(rows, indent=2))
        return
    if header:
        print(header)
    for r in rows:
        print(r if isinstance(r, str) else " | ".join(str(v) for v in r.values()))


# ---------- commands ----------

def cmd_seasons(a):
    for s, c in SEASONS.items():
        sid = f"seasonId {c['season_id']}, " if c.get("season_id") else ""
        print(f"{s}{' (current)' if s == CURRENT else ''}: {sid}{', '.join(c['groups'])}")


def cmd_groups(a):
    c = season_cfg(a.season)
    if not c.get("season_id"):
        emit([f"{k} | {v}" for k, v in c["groups"].items()], f"{a.season} (season ID unknown; known groups):", a.json)
        return
    gs = get(f"getFixtureGroupsForSeason/{c['season_id']}", 24 * HOUR, a.no_cache)
    emit([{"id": f"{g['fixtureTypeID']}/{g['fixtureGroupIdentifier']}", "name": g["fixtureGroupDesc"], "type": g["fixtureTypeDesc"]} for g in gs],
         f"{a.season}: all fixture groups:", a.json)


def cmd_table(a):
    for g in divisions(a.div, a.season):
        s = get(f"getStandingsForFixtureGroup/1/{g}", 10 * MIN, a.no_cache)[0]
        rows = [{"pos": l["position"], "team": l["teamName"] + (" *" if l.get("adjustmentMade") else ""), "P": l["overallPlayed"],
                 "W": l["overallWon"], "D": l["overallTied"], "L": l["overallLoss"], "F": fmt(l["overallScoreFor"]),
                 "A": fmt(l["overallScoreAgainst"]), "GD": fmt(l["scoreDifference"]), "Pts": fmt(l["points"]),
                 "form": (l.get("recentForm") or "")[-6:]} for l in s["standingsLines"]]
        emit(rows, None if a.json else f"\n## {s['standingsDesc']} ({a.season}): pos | team | P | W | D | L | F | A | GD | Pts | form   (* = points adjustment)", a.json)


def cmd_fixtures(a):
    rows = []
    for g in divisions(a.div, a.season):
        for f in get(f"getFixturesForFixtureGroup/1/{g}", 10 * MIN, a.no_cache):
            if a.team and not (team_match(f["homeTeamName"], a.team) or team_match(f["roadTeamName"], a.team)):
                continue
            d = ymd(f["fixtureDate"])
            if (a.from_ and d < a.from_) or (a.to and d > a.to):
                continue
            if (a.played and not f.get("result")) or (a.upcoming and f.get("result")):
                continue
            score = f"{f['homeScore']}-{f['roadScore']}" if f.get("result") else (f"({f['fixtureDateStatusDesc']})" if f.get("fixtureDateStatusID") != 1 else "")
            rows.append({"date": f"{d} {f['fixtureDate'][9:]}", "div": f.get("shortCode", ""), "home": f["homeTeamName"], "away": f["roadTeamName"],
                         "score": score, "status": f["fixtureStatusDesc"] if f.get("fixtureStatus") else "",
                         "venue": f.get("venueAndSubVenueDesc") or "", "note": f.get("fixtureNote") or "", "id": f["fixtureID"]})
    rows.sort(key=lambda r: r["date"])
    emit(rows, None if a.json else "date | div | home | away | score | status | venue | note | fixtureID", a.json)


def cmd_game(a):
    det = get(f"getFullFixtureDetails/{a.fixture_id}", 6 * HOUR, a.no_cache)
    if a.json:
        print(json.dumps(det, indent=2))
        return
    f = det["fixture"]
    print(f"{ymd(f['fixtureDate'])} {f['fixtureDate'][9:]}  {f.get('fixtureGroupDesc', '')}")
    print(f"{f['homeTeamName']} {f.get('homeScore') or ''}-{f.get('roadScore') or ''} {f['roadTeamName']}  "
          f"{'[' + f['fixtureStatusDesc'] + ']' if f.get('fixtureStatus') else ''} {f.get('fixtureNote') or ''}")
    v = det.get("venue") or {}
    if v:
        print("Venue: " + ", ".join(x for x in [v.get("venueName"), v.get("venueAddr1"), v.get("venueCity"), v.get("venueZipOrPostCode")] if x))
    for side, t, sc in (("home", f["homeTeamName"], f.get("homeScore")), ("road", f["roadTeamName"], f.get("roadScore"))):
        P = side_stats(det, side)
        rec = sum(p["goals"] for p in P.values())
        cov = f"  ({fmt(rec)} of {sc} goals have scorers)" if str(sc or "").isdigit() else ""
        print(f"\n{t}: {'' if P else 'no line-up entered'}{cov}")
        for n, p in sorted(P.items(), key=lambda kv: -kv[1]["goals"]):
            role = "start" if p["start"] else "sub  " if p["sub"] else "?    "
            pens = f" ({fmt(p['pens'])} pen)" if p["pens"] else ""
            print(f"  {role}  {n:<26} {fmt(p['goals'])}{pens}")


def cmd_scorers(a):
    P, cov = {}, {}
    for g in divisions(a.div, a.season):
        for f in get(f"getFixturesForFixtureGroup/1/{g}", 10 * MIN, a.no_cache):
            if not scored(f):
                continue
            sides = [(s, t, int(sc)) for s, t, sc in (("home", f["homeTeamName"], f["homeScore"]), ("road", f["roadTeamName"], f["roadScore"])) if team_match(t, a.team)]
            if not sides:
                continue
            det = get(f"getFullFixtureDetails/{f['fixtureID']}", 6 * HOUR, a.no_cache)
            for side, t, sc in sides:
                c = cov.setdefault(t, {"goals": 0, "recorded": 0.0, "games": 0})
                c["goals"] += sc
                c["games"] += 1
                for n, p in side_stats(det, side).items():
                    r = P.setdefault(n, {"goals": 0.0, "pens": 0.0, "apps": 0, "teams": {}})
                    r["goals"] += p["goals"]
                    r["pens"] += p["pens"]
                    c["recorded"] += p["goals"]
                    if p["start"] or p["sub"]:
                        r["apps"] += 1
                    if p["goals"] or p["start"] or p["sub"]:
                        r["teams"][t] = r["teams"].get(t, 0) + p["goals"]
    rows = []
    for i, (n, v) in enumerate(sorted(((n, v) for n, v in P.items() if v["goals"] >= a.min), key=lambda kv: (-kv[1]["goals"], kv[1]["apps"]))):
        rows.append({"rank": i + 1, "player": n, "goals": fmt(v["goals"]), "apps": v["apps"],
                     "perGame": f"{v['goals'] / v['apps']:.2f}" if v["apps"] else "-", "pens": fmt(v["pens"]) if v["pens"] else "",
                     "teams": ", ".join(f"{t} {fmt(g)}" for t, g in v["teams"].items())})
    if a.json:
        print(json.dumps({"scorers": rows, "coverage": cov}, indent=2))
        return
    emit(rows, f"rank | player | goals | apps (subs count as a game) | per game | pens | by team   ({a.season})", False)
    print("\nScorer coverage (goals with a named scorer / goals scored):")
    for t, c in sorted(cov.items()):
        if c["recorded"] < c["goals"] or a.team:
            print(f"  {t}: {fmt(c['recorded'])}/{c['goals']} in {c['games']} games")


def cmd_player(a):
    name = a.name.lower()
    seasons = list(SEASONS) if a.season == "all" else [a.season]
    rows = []
    for s in seasons:
        for g in divisions(a.div or "all", s):
            for f in get(f"getFixturesForFixtureGroup/1/{g}", 10 * MIN, a.no_cache):
                if not f.get("result"):
                    continue
                det = get(f"getFullFixtureDetails/{f['fixtureID']}", 6 * HOUR, a.no_cache)
                for side, t, sc, oc, opp in (("home", f["homeTeamName"], f["homeScore"], f["roadScore"], f["roadTeamName"]),
                                             ("road", f["roadTeamName"], f["roadScore"], f["homeScore"], f["homeTeamName"])):
                    for n, p in side_stats(det, side).items():
                        if n.lower() == name:
                            rows.append({"season": s, "date": ymd(f["fixtureDate"]), "div": f.get("shortCode", ""), "team": t, "opponent": opp,
                                         "result": f"{sc}-{oc}", "role": "start" if p["start"] else "sub" if p["sub"] else "?", "goals": fmt(p["goals"])})
    rows.sort(key=lambda r: r["date"])
    emit(rows, None if a.json else "season | date | div | team | opponent | result | role | goals", a.json)
    if not a.json:
        print(f"\n{len(rows)} appearances, {fmt(sum(float(r['goals']) for r in rows))} goals")


def main():
    ap = argparse.ArgumentParser(description="League Republic (England Korfball) helper")
    ap.add_argument("--season", default=CURRENT, help=f"season, e.g. 2025/26 (default {CURRENT}); 'all' for player")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--no-cache", dest="no_cache", action="store_true", help="force fresh data")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seasons", help="known seasons and division codes").set_defaults(fn=cmd_seasons)
    sub.add_parser("groups", help="all fixture groups for --season").set_defaults(fn=cmd_groups)
    p = sub.add_parser("table", help="league table(s)"); p.add_argument("div", nargs="?", default="all"); p.set_defaults(fn=cmd_table)
    p = sub.add_parser("fixtures", help="fixtures and results"); p.add_argument("div", nargs="?", default="all")
    p.add_argument("--team"); p.add_argument("--played", action="store_true"); p.add_argument("--upcoming", action="store_true")
    p.add_argument("--from", dest="from_"); p.add_argument("--to"); p.set_defaults(fn=cmd_fixtures)
    p = sub.add_parser("game", help="line-ups and scorers for one game"); p.add_argument("fixture_id"); p.set_defaults(fn=cmd_game)
    p = sub.add_parser("scorers", help="scorer list"); p.add_argument("div", nargs="?", default="all")
    p.add_argument("--team", help='team or club prefix, e.g. "Bromley" or "Bromley 4"'); p.add_argument("--min", type=float, default=1); p.set_defaults(fn=cmd_scorers)
    p = sub.add_parser("player", help="game-by-game record"); p.add_argument("name"); p.add_argument("--div"); p.set_defaults(fn=cmd_player)
    # allow --season/--json/--no-cache after the subcommand too
    for sp in sub.choices.values():
        sp.add_argument("--season", default=argparse.SUPPRESS); sp.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        sp.add_argument("--no-cache", dest="no_cache", action="store_true", default=argparse.SUPPRESS)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
