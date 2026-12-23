# Retrospective: DatsEscape bot

## Outcome

- Finals: score 0 in every round (0 evacuated mice, 0 coins delivered).
- Test-server work after the finals: the bot went from "squad dies on the spot" to exploring
  300-700 cells per mouse, but no mouse ever saw the exit cells. Deepest known cell was at
  radius ~267 of ~411. The test server was shut down before the work could continue.
- Coins were picked up (hundreds over all runs) but never delivered: a coin counts only when
  its carrier evacuates, and every carrier died first.

## What worked

- A strict loop locked to the server turn clock (skip a send that cannot land in time).
- Persistent world map with an incremental frontier, one shared distance field per tick.
- Learning the map from the server's own results (`moves[]`): walls, spawn entrances, cells
  actually entered, trap cells.
- Heal rule, trap memory, rolling-ball model fitted to recordings.
- Recording every request to JSONL and diagnosing from recordings instead of guessing.

## What did not work / was not solved

- The exit was never reached. Exploration was too expensive: hidden traps killed explorers
  faster than the map opened (about 1.4% of new cells held a trap; 37 of 38 trap events were on
  cells nobody had entered before).
- Strategy changed four times (central frontier, wedges, nearest frontier, scout and trail)
  and each was judged on one noisy 10-20 minute round on a different map. No change could be
  compared fairly.
- Spawn-block deadlock reappeared in several forms (r631, r683). The last case (six mice
  dancing inside the 3x3 block for 12+ turns, r683 turns 273-285) is NOT diagnosed: the
  hypothesis "the block stays a frontier" was checked and refuted. Open suspicion: a mouse
  standing on the one-cell exit and never receiving a command.
- Dash and combat were never tried (geometry unverified).

## Process lessons (general)

1. Build an offline replay of the strategy on recorded states first. Most regressions here
   (idle squads, deadlocks) would have been caught in seconds instead of one round.
2. One recording file per run, named by round; rounds run back to back, so stop before the
   end or split files automatically. Several runs were lost to mixed or misnamed files.
3. Verify a hypothesis on data before changing code. Two confident explanations
   (hatch groups, blocked spawn) were wrong.
4. Keep helper scripts in the repo (`tools/peek.py`), not in `/tmp`.
5. Never give two alternative edits for one place; whole-file replacement or exact diff.
6. Write the handoff file (`docs/STATE.md`) early and update it per milestone.

## Reusable files (game-independent)

- `client/`: HTTP client with timeouts, retries and backoff, rate limit, JSONL recorder,
  turn pacer. Needs a request timeout derived from the time left in the turn (issue #6).
- `main.py`: turn-locked game loop with stats and safe fallbacks.
- `tools/render.py`: text summary and HTML replay from a recording.
- `tools/peek.py`: recording diagnostics (spawn, depth, frontier, branches, deaths, traps).
- `tools/probe.py`, `tools/rounds.py`, `tools/logwatch.py`: server probes, round clock, log
  collection.
- `models/world.py`, `strategy/pathing.py`: persistent grid map, frontier, BFS distance
  fields (adapt the rules, keep the structure).
- Docs pattern: `GAME_RULES.md` (facts / observations / unclear / assumptions to verify)
  and `STATE.md` (handoff), CI with ruff and pytest.

## If starting again

- Day 1: client, recorder, replay tool, rules file.
- Day 2: offline replay of strategies on recordings. Only then tune strategy, and test every change on the same recorded states.
