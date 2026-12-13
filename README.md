# DatsEscape bot

Algorithmic Python bot for the DatsEscape gamethon (HTTP + JSON game server).

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # then fill in DATS_API_URL and DATS_API_TOKEN
```

## Checks (run before every commit)

```bash
ruff check .
ruff format --check .
pytest
```

## Layout

- `client/` - HTTP client (timeouts, retries, rate limit, JSONL recording), settings, API wrapper stub
- `models/` - response parsing helpers (game models are added once the docs are out)
- `strategy/` - decision logic as pure functions (state in, commands out)
- `tests/` - pytest suite, no network
- `main.py` - game loop: fetch state -> decide -> send commands

Game rules live in `GAME_RULES.md` and take priority over any other source.

## Results:

![Leaderboard](https://github.com/denis-42ds/datsescape/blob/main/docs/lb.png)
