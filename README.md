# DatsEscape bot

**Status:** the test server was shut down; see `docs/RETROSPECTIVE.md` for the outcome and lessons.

Algorithmic Python bot for the DatsEscape gamethon (HTTP + JSON game server).
The competition is over; the bot is being improved on the test server (`https://games-test.datsteam.dev`).

**📊 [Game statistics](https://gamethon.datsteam.dev/datsescape/stats)  ·  🔌 [Swagger](https://games.datsteam.dev/static/ratrace/docs/openapi)  ·  🎖️ [Certificate: 368 / 788](https://drive.google.com/file/d/14UtVOJp0HsbtJRcDRbUVj9kvqA-S74Wg/view?usp=sharing)**

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # then fill in DATS_API_URL and DATS_API_TOKEN
```

`.env` is read from the current directory, so run everything from the repo root.
Real environment variables win over `.env`. Never commit `.env`.

## Configuration

| Variable | Default | Meaning |
|----------|---------|---------|
| `DATS_API_URL` | required | Server base URL. The docs also allow plain `http://`; the token then travels unencrypted. |
| `DATS_API_TOKEN` | required | Team token, sent in the `X-Auth-Token` header. |
| `DATS_TICK_SECONDS` | required for the loop | Turn length, 1.5 s in the docs. |
| `DATS_AUTH_HEADER` | `X-Auth-Token` | Header name carrying the token. |
| `DATS_TIMEOUT_S` | 0.8 | Per-request timeout. |
| `DATS_MAX_RETRIES` | 2 | Retries of transient failures (429, 5xx, timeouts). |
| `DATS_RETRY_BUDGET_S` | 0.6 | Total time allowed for retries of one call. |
| `DATS_BACKOFF_BASE_S` / `DATS_BACKOFF_MAX_S` | 0.1 / 0.4 | Retry backoff. |
| `DATS_MIN_REQUEST_INTERVAL_S` | 0.34 | Keeps requests under the 3 req/s per-token limit. |
| `DATS_RECORD_PATH` | unset | JSONL file where every HTTP attempt is recorded (no auth header). |
| `DATS_LOG_LEVEL` | `INFO` | `DEBUG` also logs per-turn timings. |

## Checks (run before every commit)

```bash
ruff check .
ruff format --check .
pytest
```

One line, as used in practice:

```bash
git status -s && git diff --check && ruff check . && ruff format --check . && pytest
```

## Round clock

Rounds run back to back, 1350 s each. To see the current round and when the next one starts
(no token or network needed, times are local):

```bash
python -m tools.rounds                      # now
python -m tools.rounds --at 2026-12-17T12:02:40Z
```

The grid is an observation of the test server: `GET /api/rounds` stopped listing new rounds
(its list ends at round 344), while the computed number matches the site. Start the bot 10-20
seconds before the printed time and stop it with Ctrl+C a few seconds before the round ends,
otherwise the recording mixes two rounds.

## Running the bot

```bash
python main.py 2>&1 | tee baseline_r[round number].log
```

Stop with Ctrl+C: the last line, `loop stats: ...`, shows the counters:

- `ticks`, `errors` (failed fetch/send/decide), `rejected` (the server refused the command, usually a stale turn);
- `slow_ticks` (a tick took longer than a turn), `late_skips` (a send was skipped because it could not land in time),
  `repeated_turns` (the same turn was fetched twice).

The first arena request of a round creates the squad. Expect occasional `ReadTimeout` warnings: the loop skips the
turn instead of catching up.

## Investigating a run

Use three things together: a recording (what the bot saw and sent), the game log (why mice died) and the replay.

```bash
# terminal 1: collect /api/logs (the server keeps only recent messages and has no cursor)
python -m tools.logwatch            # appends to recordings/game.log, waits for the squad

# terminal 2: run the bot with a NEW recording file per run (the recorder appends)
DATS_RECORD_PATH=recordings/baseline_r[round number].jsonl python main.py 2>&1 | tee recordings/baseline_r[round number].log

# afterwards
python -m tools.render recordings/baseline_r[round number].jsonl  # summary + replay.html
python -m tools.render recordings/baseline_r[round number].jsonl --round ID -o other.html
python -m tools.peek start|depth|frontier|teeth|alive|traps --round ID
grep -E "died|ball|hatch|trap|teleport" recordings/game.log | head -40
```

`tools.render` renders the last round in the file (or `--round`). Reading the summary:

- `missing turns`: turns without a recorded arena state (the bot skipped them);
- per sortie: `closest to center` (Manhattan distance, lower is better), `idle` (share of mouse-turns without moving),
  `revisits` (share of moves onto already visited cells; high means going in circles);
- `gone ...`: mice that vanished, with last hp, distance walked and the nearest visible ball
  (last hp 25 = a ball hit, 50 = a hatch).

Replay (`replay.html`, open it in a browser): play/pause, slider, arrow keys step, space toggles play, mouse wheel
zooms, drag pans, "follow squad" centers on the squad. Colors: each mouse has its own color, white = rolling ball, red
squares = enemies, red cross = a mouse that vanished, yellow cross = hatch, cyan cross = teleport, light gray = walls,
dark gray = walkable cells, bright green static cells = exit cells.

## Probing the server

`tools.probe` is a manual tool for checking game behavior; it refuses non-test servers without `--allow-prod`.

```bash
python -m tools.probe auth                     # token works / missing token gives 400
python -m tools.probe rounds                   # GET /api/rounds
python -m tools.probe poll --count 10          # turn numbers and nextTurnIn (creates the squad)
python -m tools.probe latency [--with-http]    # request timings, https vs plain http
python -m tools.probe burst                    # five quick requests (rate limit)
python -m tools.probe mice                     # own mice, free neighbour cells, last turn results
python -m tools.probe logs --count 20          # GET /api/logs (needs a squad in the current round)
python -m tools.probe post-empty | post-stale | post-dup
python -m tools.probe step-test                # five command variants in one turn
python -m tools.probe send --body '{"mice":[{"id":"ID","facing":"left"}]}' [--no-turn] [--delay 1.7]
```

Squads in the start zone lose HP after 10 turns, so run the probes right after a sortie starts.

## Layout

- `client/` - settings (`config`, `dotenv`), HTTP client with retries and rate limit (`http`, `rate_limit`),
  JSONL recording (`recorder`), game-level responses (`responses`), turn clock (`pacing`), API wrapper (`api`)
- `models/` - strict response parsing (`base`, `arena`), grid geometry (`geometry`), round memory (`world`)
- `strategy/` - decision logic: state in, commands out (`base`, `greedy`)
- `tools/` - `probe`, `render` (+ `replay_template.html`), `logwatch`
- `tests/` - pytest suite, no network; `tests/fixtures/arena_sample.json` is a real recorded arena response
- `docs/` - `openapi.yml` (official Swagger export), `lb.png`
- `main.py` - game loop: fetch state -> decide -> send commands, locked to the server's turn clock

Game rules live in `GAME_RULES.md` and take priority over any other source. `STATE.md` is the handoff summary
(what is done, what was found, what is next).

## Results

![Leaderboard](https://github.com/denis-42ds/datsescape/blob/main/docs/lb.png)
