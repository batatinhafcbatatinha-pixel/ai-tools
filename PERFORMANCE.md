# Performance

## 2026-12-16 — team/: idle polling cost (office server and boss_watch)

The office page polls `GET /api/state` every 1.5 s for as long as it is open, and `boss_watch.py` runs a
round every 5 s. Both were paying fixed per-call overhead that dwarfed the actual queries.

| Metric | Before | After |
|---|---|---|
| `server.state()` per poll (median, ms) | 12.5 | 4.3 |
| `store.connect()` + `close()` (median, ms) | 2.58 | 0.39 |
| SQLite commits (fsync) from the open page, per minute | 40 | 6 |
| `boss_watch` round, DB part (median, ms) | ~8.8 | ~2.2 |
| `tasklist` calls per `boss_watch` round with N lock dirs present | N (~450 ms each) | 1 |

Changes:
- `store.connect()` runs the schema script, the `journal_mode=WAL` pragma and the column migration once per
  process (per database file; redone if the file disappears). Later connections only set `busy_timeout`.
- `server.state()` writes the `ui_seen` heartbeat at most every 10 s instead of on every poll.
  `office.SEEN_AFTER` is 900 s, and a restarted server still writes on its first request, so
  `office.tab_returns()` and `page_open()` behave the same.
- `boss_watch.py` uses one connection per round instead of five, and calls `tasklist` at most once per round.

Method (Windows 11, Python 3.12.10): a benchmark database with 30 agents and 5000 messages (50–800 chars),
`server.state()` and `connect()/close()` timed 200 times each in-process (median), five runs interleaved
between the committed code (extracted with `git archive HEAD`) and the change; table shows the median run.
The boss_watch figure times its four per-round queries with a fresh connection each vs one shared connection,
200 rounds, three runs. Tests: `python -m unittest tests.test_team` (two tests added: schema re-creation
for a new file, heartbeat throttling). `boss_watch.py` was smoke-tested against a scratch database
(message, topic and status-change lines printed as before).

Not changed:
- Startup imports (~165 ms for `team.server`) are mostly stdlib `http.server`/`json`; nothing heavy to defer.
- The 1.5 s UI poll interval: it is what makes the office feel live, and hidden tabs already slow to 15 s.
- No real Claude/LLM sessions were started; end-to-end CPU% of a live office was not measured here.
