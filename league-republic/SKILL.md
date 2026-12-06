---
name: league-republic
description: Query England Korfball results on League Republic for the National League (EKA Premier) and the London Korfball Association leagues (LKA 1 / London Regional League, LKA 2, LKA 3 and others), for the current and previous seasons — league tables, fixtures, results, line-ups, starters and subs, scorers and player histories. Use for "league table", "results", "who scored", "top scorers", "fixtures", "is the result in yet", a player's record, or comparing seasons for any London or National League korfball team. Also covers the LKA competition rules (eligibility, guests, dummy line-ups, walkovers, tie-breakers, promotion, fixtures, appeals).
---

# League Republic (England Korfball)

England Korfball runs its leagues on League Republic. Its **public JSON feed** gives tables, fixtures,
results, line-ups and scorers without a login. The **website** (englandkorfball.leaguerepublic.com) blocks
automated requests with a bot check — **use only the feed and don't try to get round the block**.

## Quick start: the helper script

`scripts/lr.py` (Python 3.8+, standard library only) answers the common questions. It paces requests to
the feed's limit, retries when rate-limited, and caches responses in `~/.cache/league-republic`.

```bash
LR=scripts/lr.py        # path relative to this skill's folder
python3 $LR seasons                                   # known seasons + division codes
python3 $LR table all                                 # every table this season
python3 $LR table LKA2 --season 2025/26               # a previous season
python3 $LR fixtures LKA3S --team "Bromley 4" --upcoming
python3 $LR fixtures all --team Bromley --played --from 2026-11-01
python3 $LR game 45221986                             # line-ups, starters/subs, scorers for one game
python3 $LR scorers all --team Bromley                # a club prefix matches all its teams
python3 $LR scorers LKA3S                             # every scorer in a division
python3 $LR player "First Last" --season all          # game-by-game record across seasons
python3 $LR groups --season 2025/26                   # every fixture group that season
```

Add `--json` for machine-readable output, or `--no-cache` to force fresh data (for example, when checking
whether a result has just been entered).

Division codes: `EKA` (National League Premier; alias `NLP`), `LKA1` (London Regional League; alias `LRL`),
`LKA2`, `LKA3S` (LKA 3 South). 2025/26 also has `LKA3C`, `LKA3A`, `LKA3B`, `LKA3-Central` and
`EKA-Playoffs`. Any numeric group ID works too.

## When it can't connect

- **In a Claude sandbox** (Claude apps, Claude for Work): code execution needs network access to
  `api.leaguerepublic.com`. If it's blocked, ask the user (or their org admin) to allow that domain.
- **Behind a TLS-inspecting proxy**: point `SSL_CERT_FILE` at the proxy's CA bundle. If the error mentions
  "key usage extension" (Python 3.13+ strict checks), set `LR_RELAX_X509_STRICT=1`. Never disable
  certificate verification.

## IDs

| Season | Season ID | Group IDs |
|---|---|---|
| **2026/27** | not yet known | EKA `672187342`, LKA1 `983396586`, LKA2 `561266942`, LKA3S `85011835` |
| **2025/26** | `418421595` | EKA `3880571`, LKA1 `397928620`, LKA2 `846341950`, LKA3S `170366835`, LKA3C `110586764` (more via `groups`) |

To add a season, **ask the user to paste a League Republic URL from their browser**:
`…/matchHub/{seasonID}/1_{groupID}/…` gives both IDs; `…/fg/1_{groupID}.html` gives a group. With a season
ID, `getFixtureGroupsForSeason/{seasonID}` lists every division. Add the IDs to `SEASONS` in `scripts/lr.py`.

## Raw endpoints

All under `https://api.leaguerepublic.com/json/` (divisions use fixture type `1`):

| Endpoint | Returns |
|---|---|
| `getFixtureGroupsForSeason/{seasonID}.json` | every division/competition in a season |
| `getFixturesForFixtureGroup/1/{groupID}.json` | fixtures and results: `homeScore`, `roadScore`, `result`, `fixtureStatus`, `fixtureNote`, venue |
| `getStandingsForFixtureGroup/1/{groupID}.json` | table: `standingsLines[]` with points, P/W/D/L, F/A, form, `adjustmentMade` |
| `getFullFixtureDetails/{fixtureID}.json` | `homeLeagueStatTypes` / `roadLeagueStatTypes` (Started, Substitute, Open Goals, Penalties), `availableHomePlayers` / `availableRoadPlayers`, full venue address |
| `getFixturesForTeam/{teamID}/{seasonID}.json` | one team's fixtures (needs a season ID) |

There are no player endpoints: build player records from fixture details (the `player` command does).

## Limits

- **60 requests per minute.** Over that, the feed returns `{"code":429,"message":"Rate limit exceeded"}`;
  wait 60 seconds. A whole-season scorer pull is 100–300 detail calls, so it takes a few minutes.

## Data quirks

- **Walkovers** show as `H-W` / `A-W` (`fixtureStatus` 3 or 4) with no numeric score, but **count as 10–0 in
  the table**. Leave them out when working out goals per game.
- **`adjustmentMade: "Y"`** means points were added or taken away — usually −2 for conceding a game without
  playing a development match. The table's points already include it.
- **`fixtureDateStatusID` 2, or a time of `00:00`**, means the throw-off time isn't confirmed.
- **Scorers are often missing or entered late**, even though the rules say within 2 days. Always report
  **coverage** (goals with a named scorer ÷ goals scored); `scorers` and `game` print it.
- **Only subs who came on** should be entered. For eligibility, only **starting** ties a player to a team.
- **Results can lag** — the home club enters them, sometimes days late. Use `--no-cache` to check.
- **Names differ between systems** (e.g. "Harrow Vultrix 1" here, "Harrow 1" in some club apps). Match on
  date and team number rather than exact names.
- **There are no entry timestamps**, so you can't tell when a result or line-up was entered.
- `availableHomePlayers` / `availableRoadPlayers` list the players offered for that team's fixtures; they
  aren't necessarily the official eligibility rules.

## LKA rules

For rules questions, read [`references/lka-rules.md`](references/lka-rules.md) — a summary of the LKA
Senior Competition Rules (2024/25 edition) with rule numbers. It covers eligibility (assignment, drop-downs,
guests, dummy line-ups, match weeks, development teams, new players, transfers and youth players), points,
walkovers and tie-breakers, promotion, relegation and playoffs, fixtures, postponements and cancellations,
match admin deadlines, referees, appeals, match format and LKA playing-rule differences, kit and club
obligations. Check the current season's rules with the LKA before relying on it for a dispute.
