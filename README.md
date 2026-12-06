# korf-skills

[Claude](https://claude.com) skills for korfball clubs in England.

| Skill | What it does |
|---|---|
| [`league-republic`](league-republic/) | Query England Korfball results on League Republic — National League and London leagues, current and previous seasons: tables, fixtures, results, line-ups, scorers and player histories. Includes a summary of the LKA player-eligibility rules. |

## Install

**Claude Code** — copy (or symlink) the skill folder into your skills directory:

```bash
git clone https://github.com/rmoorhouse/korf-skills.git
cp -R korf-skills/league-republic ~/.claude/skills/
```

**Claude apps (including Team / Enterprise)** — zip the skill folder and upload it under
**Settings → Capabilities → Skills** (code execution must be enabled):

```bash
cd korf-skills && zip -r league-republic.zip league-republic
```

**Network access:** the skill reads `https://api.leaguerepublic.com`. In Claude's sandbox, that domain must
be allowed for code execution; on Team / Enterprise plans an admin may need to allow it.

## Use

Just ask Claude, for example:

- "Show me the LKA 2 table."
- "Who are the top scorers in LKA 3 South this season?"
- "List Bromley's results since November."
- "Have the scores from Sunday's games been entered yet?"
- "Can a player who started for our 3s last week play for the 5s this week?"

The helper script also runs on its own (Python 3.8+, no dependencies):

```bash
python3 league-republic/scripts/lr.py table LKA2
python3 league-republic/scripts/lr.py scorers all --team Bromley
python3 league-republic/scripts/lr.py --help
```

## Notes

- This uses League Republic's public JSON feed and keeps to its rate limit (60 requests/minute). It doesn't
  scrape the League Republic website, which blocks automated access.
- Not affiliated with England Korfball, the London Korfball Association or League Republic.
- The LKA rules summary is unofficial; check the current rules with the LKA.

## Licence

MIT — see [LICENSE](LICENSE).
