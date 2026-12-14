# GAME_RULES: DatsEscape

Sources: official `DatsEscape.md` (docs release of 2026-12-12) and the OpenAPI spec `docs/openapi.yml`
(Swagger export; where the two differ, the spec wins for field names and shapes). This file wins over every other source
except the live game server: the docs say that on any mismatch the server behavior has priority, and
organizers may change rules, balance and world state during the competition (watch the news channel).
Marker `(!)` below is the docs' own marker for rules that can make a command behave unexpectedly.

## Facts

### Servers and access

- Test server: `https://games-test.datsteam.dev`. Prod server: `https://games.datsteam.dev`.
- Swagger: `https://games.datsteam.dev/static/ratrace/docs/openapi/` (does NOT contain `/api/rounds`).
- Stats: `https://gamethon.datsteam.dev/datsescape/stats`. Bug reports: "Support" topic, tag `@DatsHackathonsBot`.
- Auth: header `X-Auth-Token: <team token>` on every request. Missing token gives HTTP 400
  `{"error":"token is required","errCode":1}`.
- Rate limit: **3 requests per second per token** (not per IP). The docs suggest plain HTTP instead of HTTPS
  to save connection setup time.
- Multi-accounting is forbidden (disqualification).

### Rounds and turns

- Finals: about 3 hours total, 20 minutes per round, 5-minute technical breaks. Test rounds do not count.
- Planned turn length: **1.5 s** (may change after test rounds).
- Round length: **900 turns** (may change after test rounds).
- Each round starts on a new map with score 0. The squad appears on the **first arena request**.
- One `POST /api/move` per turn carries commands for all mice. A mouse without a command waits in place.
- `GET /api/rounds` (undocumented in Swagger): returns `eventId`, server `now` (UTC), and `rounds[]` with
  `name`, `status` (`active` / `finished`), `startAt`, `endAt`, `duration` (seconds), `repeat`.
  Use the domain that matches the round type (test vs final).

### Map and vision

- Round labyrinth. Exit (evacuation teleport) is in the **center**; start zones are along the **edge**.
  Two ring corridors: near the outer border and at about half the radius.
- You can leave a start zone, but cannot enter any start zone from outside.
- Traps are never placed in spawns or within roughly 19 cells of them toward the center.
- Vision: **180° sector** in front of the mouse, unlimited range, includes cells directly to the sides.
  Nearest walls and other mice block the view behind them.
- If a mouse is at a wall edge and faces parallel to it, vision also includes the view from the cell one step ahead.
- (!) Squad vision is merged by the server. Intermediate path points do not reveal the map.
- (!) For a visible enemy: position, head direction, exact HP and cargo, equipment, last 4 route cells, effects
  and timers are known. API reports which of your mice see it (`seenBy`). Out of sight, data stops updating.

### Squad and sortie

- **7** mice spawn together (organizers' news of 2026-12-12: raised from 5; the docs text still says 5).
  Each: 100 HP, head up, empty cargo and slots.
- Spawn grace: first **10 turns** after appearing in the start zone are free. From turn 11, each mouse still in the
  start zone loses **10% of max HP at the start of every turn**.
- After leaving the start zone a mouse is **immune to rival attacks** for **8** turns (news of 2026-12-12: raised from 5; docs text says 5) or until it first attacks, whichever
  is earlier.
- Evacuation: a mouse hands in its coins and leaves the map; remaining cheese and equipment vanish.
- Death: everything carried and worn drops into a **bag** on the death cell; any mouse can pick it up.
  Bag contents are hidden from others.
- Recall: if at the start of a turn **at most 2** of your mice remain on the map, you may recall all of them.
  They skip actions and are removed. A penalty applies (counted as lost, see scoring).
- Next sortie: when none of your mice are on the map, the whole squad waits **5 turns** and respawns together in a
  random suitable start zone. If there is no room, the server retries every turn.

### Actions per mouse (one per turn)

Wait, turn in place, heal, normal move, attack dash. Loot pickup is automatic. Equipment swap can be given in the
same turn.

- **Normal move**: up to **8 steps** (news of 2026-12-12: raised from 5; docs text says 5; arena `speed`, includes boots). Each step is a side-adjacent cell. Turning,
  moving backward and stepping into unseen cells is allowed. Head turns along the last executed step. Empty path:
  stay and keep direction.
- Diagonal step, gap or too long path makes the whole mouse command **invalid**. A valid path is truncated before a
  wall, the border or a spawn entrance. An active stationary trap truncates the path to its cell and triggers only if
  the mouse really reached it.
- Passing through allies and enemies is allowed. End-cell conflicts: shortest remaining path wins, others are
  shortened by one step; ties make all contenders lose a step; repeated simultaneously until end cells differ.
  A standing mouse keeps its cell.
- **Turn in place**: `facing` in `up/down/left/right`, no path.
- **Heal**: `heal = N` pieces of cheese (1..carried). Each restores **50 HP** (capped at max). If HP is not full, all N
  are spent even if fewer would do. At full HP nothing is spent and the action is skipped.
- **Attack dash**: base range **11 cells** (news of 2026-12-12: raised from 8; docs text says 8, and 11 with 1 cheese;
  the boosted range after the change is not announced; `boost: true`). Boots add +2.
  Target must be **in the mouse's field of view at the start of the turn**. Path = route to the cell from which the
  target is directly in front of the head, then the target's cell as the last entry (the mouse does not enter it).
  If the target is already directly ahead, `path` is just the target cell.
  The target cell does not count toward range. Head direction after a dash stays as at the start of the dash.
  Cooldown: **4 turns** (dash on turn N, next on N+4), applies to dashes without movement too.
  (!) If the hit fails or the dash is interrupted by a hatch or teleport, spent cheese is NOT refunded and the cooldown
  still runs, even if the trap fired before the first step.
- **Damage** depends on the hit side relative to the target's head: front **20**, side **30**, back **50**.
  A hit always lands if all conditions hold, unless absorbed by armor. Hits are simultaneous, so mutual kills are possible.
- **Recall**: `recall: true`.

### Turn processing order (server)

1. Active traps trigger on mice standing on them.
2. Start-zone delay damage.
3. Turn-in-place and heal.
4. All attack dashes execute, traps on their paths fire.
5. All strikes land simultaneously.
6. Recall of surviving mice that requested it.
7. Normal moves execute; trap effects on paths, then rolling-ball damage.
8. Survivors pick up loot on end cells and hand in coins at the exit. Server ends sorties, applies penalties,
   respawns squads, updates timers, replenishes resources.

(!) Turning in place can change which side gets hit. A normal move cannot dodge a strike in the same turn, because moves
run after strikes.

### Loot and equipment

- Pickup only from the **end cell** of a route. Equipment fills its slot automatically.
- Default capacity: **5 coins, 2 cheese** per mouse.
- Equipment: **Cap** fully absorbs one trap hit, then breaks. **Armor** fully absorbs one rival strike, then breaks.
  **Boots** +2 steps for normal move and dash. **Belt** +2 capacity for coins and cheese.

### Traps

- Stationary traps (hatch, teleport) are hidden until triggered. Triggers appear in the log / `trapEvents`.
- After a trigger on turn N a trap is disabled for everyone for the rest of N and five more full turns. Active again at
  the start of **N+6**. If a mouse stands on it at that moment, the effect applies.
- **Hatch**: interrupts move and attack, deals 50% of max HP.
- **Teleport**: interrupts move and attack, moves the mouse to a random free passable cell within radius 10.
- **Rolling ball**: visible in vision, rolls wall to wall at **6 cells/turn**, deals 75% of max HP on collision.
  No other trap lies anywhere along a ball's path (news of 2026-12-12).
  Any crossing of mouse and ball paths within one turn counts as a collision.

### Scoring

- Evacuation: **+1 per evacuated mouse**, **+15 per coin** carried out. Everything else is destroyed.
  Evacuation requires entering the special teleport at the map center. After the last mouse evacuates, a new set
  spawns at a random start zone.
- Combat: +1 to the team with the **single largest total damage** to a mouse in the lethal strike phase (damage after
  protection). On a tie at the maximum, or death from a trap, nobody scores.
- Loss penalty, each time the team's last mouse leaves the map: `ceil(S * 0.005 * L)`, where S is the round score after
  this turn's gains and L is the number of dead and recalled mice in this sortie. Example: S=105, L=3 gives 2, left 103.
- Round end: the last turn is processed fully. Uncarried coins burn. In an unfinished sortie only already dead or recalled
  mice are penalized; living mice are not counted as losses.
- Placement by descending score. Tournament points by table (1st: 150, 2nd: 114, 3rd: 89, 4th: 69, 5th: 58, 6th: 50,
  7th: 44, 8th: 43, then -1 per place down to 3 points for 48th, 2 for 49th, **0 for 50th and below**).
  **0 game score gives 0 tournament points** regardless of place.
- Round tie-breakers, in order: more rival mice killed, fewer own mice lost, smaller total distance walked.
- Final winner: highest sum of tournament points over final rounds. Ties: the same three criteria summed over all
  final rounds.
- "Active participant": team whose mice walked more than **500 cells** in a round, in half (rounded up) of the final
  rounds.
- Achievements (prizes): "Running in circles" (longest distance on the first ring by one mouse in one sortie, final
  round 1), "Lucky one" (finish exactly 77th, final round 2), "One more, one less" (most mice killed by balls, final
  round 3).

### API

Spec: `docs/openapi.yml` (3 endpoints only; `GET /api/rounds` is NOT in it). Auth: `X-Auth-Token` (apiKey scheme, confirmed).
Flow per turn: `GET /api/arena`, then one `POST /api/move`; `GET /api/logs` for details.

Error shapes: HTTP 400 is either `{"code": int, "errors": [str]}` (game) or `{"error": str, "errCode": int}` (gateway);
403 is a gateway error (bad token or account status); 429 is a gateway error (rate limit). `Retry-After` is not documented.

- `GET /api/arena` (no params). Required fields: `roundId`, `turnNo`, `nextTurnIn` (seconds, float), `size` ([width, height]).
  Empty lists may be omitted (treat as `[]`). Every coordinate is `[x, y]` with integers.
  - `mice[]` (own living mice only; an evacuated mouse is already absent): `id`, `position`, `facing`, `hp`, `speed`
    (boots included), `pocket {coins, cheese}`, `equipment {cap, armor, boots, belt}` (1 = worn, 0 = empty),
    `dashCooldown` (turns until a dash is allowed, 0 = ready next turn), `immunityTurns`.
  - `enemy[]`: same fields as `mice[]` plus `teamId`, `seenBy` (own mouse ids that personally see it) and `walked`
    (up to 4 cells entered last turn, oldest first, may be outside your vision; omitted if it did not move).
  - `cells` (visible walkable), `walls` (visible walls): lists of `[x, y]`.
  - `coins`, `cheese`: single items on the ground as `[x, y]`; several on one cell are reported in `bags`.
  - `bags[]`: `{position, coins, cheese, boots, belt, armor, cap}`. Counts are zero while closed; real contents show only
    when one of your mice stands on the cell. Ground equipment also appears here. Legacy fields `armors`, `belts`,
    `boots`, `caps` are always omitted.
  - `evacuationCells`: visible cells of the central exit zone (omitted when none are visible).
    A living mouse evacuates only if it **finishes the turn** on one of them; crossing and leaving does not count.
  - `traps[]`: only rolling balls: `{type: "ball", position, facing}` (omitted if none visible).
  - `moves[]` (results of the last turn, one per commanded mouse): `mouseId`, `action`
    (`move|dash|turn|heal|wait|recall`), `requested`, `steps`, `completed`, `alive`, `position`, `facing`, optional
    `reason` (`border|wall|spawn|collision|trap|teleport|invalid|noCheese|dead|recalled`).
    With `reason: teleport`, `steps` includes stepping onto the entrance; if `steps > 0` the entrance is
    `path[steps-1]` of the submitted path; the jump itself adds zero steps; if `steps == 0` the entrance reactivated
    under the mouse at its start cell. `position` is the landing cell.
  - The docs mention `trapEvents`, but the spec has no such field; treat it as optional and unknown.
- `POST /api/move`: body `{roundId?, turnNo?, mice: [...], recall?}`. `roundId` and `turnNo` are optional in the
  schema but must match `GET /api/arena` when given: always send them. Per mouse (`id` required):
  - move: `path` = every cell in order, **excluding the start cell**; at most `speed` cells. Example: from [187,50] to
    [187,52] send `[[187,51],[187,52]]`.
  - turn in place: `facing` only (`up|down|left|right`); ignored when a `path` is present.
  - heal: `heal` (int) without `path` or `facing`.
  - dash: `target` (= `enemy[].id`) + `path` ending on the target's cell; the attacker stops before it, head unchanged,
    so the last step must match the facing; optional `boost: true` (costs cheese; `reason: noCheese` if it cannot be paid).
  - recall: top-level boolean `recall`, valid only while fewer than `recallThreshold` mice are active.
  - Not listed mouse waits. No field exists for equipment swap: equipment is picked up only when its slot is empty.
  - Response HTTP 200 body `{code, errors}`: empty `errors` = queued for the next turn. A second command in the same
    turn is NOT applied: HTTP 200 with `errors: ["command already submitted this turn"]` (first command wins).
    So 200 does not mean accepted: always inspect `errors`.
  - Rejected: malformed commands, unknown mouse ids, mismatched round or turn (status code for stale turns not stated).
- `GET /api/logs`: recent messages oldest first, `[{time, message}]`; includes trap messages (ball hits with mouse id and
  impact cell, also hits absorbed by a cap) and evacuation messages with awarded points. No pagination or cursor
  is documented: dedupe by (time, message).
- `GET /api/rounds`: see "Rounds and turns" (docs only).

### Observed on the test server (probes of 2026-12-12)

- Auth: `X-Auth-Token` works. Without it: HTTP 400 `{"error":"token is required","errCode":1}`.
- Rounds: `GET /api/rounds` has `eventId`, `rounds[]` (`name` like `dats-escape-test-N`, `status`, `startAt`, `endAt`,
  `duration`, `repeat`). `duration` is **1350 s = 900 turns x 1.5 s**; rounds follow each other back to back.
- Turn is 1.5 s: `turnNo` grows by 1, `nextTurnIn` counts down. Map `size` is [823, 823].
- Latency from the dev machine: the first request takes 1.4-2 s (connection setup), later ones 270-670 ms
  (median about 400 ms); spikes of 1.2-4.6 s happen, once with a read timeout. A GET plus a POST needs
  about 0.6-0.7 s of the 1.5 s turn: keep the connection warm, skip a tick instead of catching up.
- Axes: `up` = -Y, `down` = +Y, `left` = -X, `right` = +X (a +1 Y step gave `facing: down`, a -1 X step `left`).
- `facing` together with `path`: `facing` is ignored, the head follows the path.
- A start cell at the front of `path` is tolerated (the step count was right), but do not send it.
- Diagonal step: `reason: invalid`; the log says `invalid step from [x y] to [x y]: each path cell must be adjacent ...`.
- A standing mouse occupies its cell: a path ending on it is cut, `reason: collision`, log
  `path limited to 0/1 steps: cell [x y] is taken by another mouse`.
- `POST /api/move` always answers HTTP 200 in these cases, with the reason in `errors`:
  empty `mice: []` gives `empty command: no mouse moves provided`; a wrong turn gives
  `command is for turn N, the current turn is M`; a second command in the same turn gives
  `command already submitted this turn` (the first one stays).
- The squad has 7 mice, ids stayed the same across sorties. Between sorties `mice` can be empty
  (respawn takes 5 turns): do not send commands then.
- Log texts seen: `took 10 spawn damage for overstaying (HP n)`, `mouse <id> died at [x y]`,
  `no mice left in the maze - the squad respawns in 5 turn(s)`, `respawned 7 in respawn room N`,
  `was hit in the side, blocked by immunity or the spawn, for 0 from [x y]`.
- Arena sample (`tests/fixtures/arena_sample.json`): `speed` is 8; `bags`, `coins`, `cheese`, `traps`,
  `evacuationCells` are omitted when empty; enemy ids are 32-char hex (own mice use UUIDs); enemy entries carry
  `teamId`, `seenBy`, `walked`; a `moves[]` entry has no `reason` when the action completed.
- More log texts: `mouse <id> fell into a hatch at [x y] and took damage 50 (HP 50/100)`,
  `... fell into a hatch at [x y] and died (HP 50 of 100, at or below half max)`,
  `... hit by rolling ball at [x y], damage 75 (HP 25/100)`, `... was crushed by a rolling ball at [x y] (damage 75)`,
  `... died at [x y], dropped a bag: 1 cheese, 1 coins`.
- A mouse that survives a hatch or a ball hit is hit again if it keeps standing on the trap cell or in the ball's
  lane: three mice died within ~30 turns in one vertical corridor lane (x=415). The ball moves in a straight line
  (vertical in that corridor).
- Deaths logged only as `died at [x y]` without a cause line, clustered near the start zone, are most likely spawn
  damage (inferred, not confirmed).
- `GET /api/logs` before the squad exists in a round (no arena request yet): HTTP 400
  `{'code': 3, 'errors': ['you are not registered in the game, please register first']}`.
- A late command sent without `turnNo` is answered with `errors: []` (accepted); whether it is applied is unverified.
- Not reproduced: HTTP 429 (five calls about 0.3 s apart stay under the limit).
- Log text `mouse <id> died from overstaying in the spawn` confirms spawn-damage deaths (was inferred).
- A hatch at HP <= 50 kills: `... fell into a hatch at [x y] and died (HP 50 of 100, at or below half max)`.
  Two hatches in a row are lethal from full HP. A mouse that stays on a fired hatch dies when it re-arms.
- Enemies kill by repeated hits from adjacent cells (30 side, 50 back) while our mice stand still.
- Hatches are dense in some corridors: five within about 45 cells on one diagonal ring corridor.
- A test round with score 0 showed 34 in the stats "points" column; this contradicts "0 score = 0
  tournament points". Unverified: the column may not be tournament points, or test rounds differ.
- Network: with `ReadTimeout` at 0.8 s about 31% of turns had no recorded state in one long run.

## Unclear points

1. ~~Timing vs round length.~~ Resolved: `duration` is 1350 s = 900 turns x 1.5 s (the docs' "20 minutes" is approximate).
2. ~~Axis orientation.~~ Resolved by probes: `up` = -Y, `down` = +Y, `left` = -X, `right` = +X.
3. **Dash geometry.** Spec: the head keeps its facing, so the last step (stop cell to target cell) must match it. Most
   likely the facing at the start of the turn, so the target must be straight ahead of the stop cell along that
   facing. Not confirmed; the docs wording ("a cell from which the target is directly in front of the head") is looser.
4. **Recall threshold.** Docs: "at most 2 mice on the map". Spec: "while fewer than `recallThreshold` are active"
   (value not exposed). `<=2` and `<N` may differ. Penalty size is only implied by the loss formula.
5. ~~Stale POST.~~ Resolved: HTTP 200 with `errors: ["command is for turn N, the current turn is M"]`.
6. **Combined fields.** `facing` + `path`: facing is ignored (observed). Other combinations (`heal` + `path`, `heal` + dash)
   are not stated explicitly; the spec says heal is "without path or facing".
7. **Map and exit.** Exit cells are only known when visible (`evacuationCells`); start-zone coordinates are not in the API
   (only `size`). Max HP is not exposed (docs: 100). No field for the ball's speed (docs: 6 cells per turn).
8. **Request counting.** Whether `GET /api/logs` and `GET /api/rounds` count against the 3 req/s limit (assume yes),
   and the 429 details (no `Retry-After` documented).
9. **Spawn timing.** The squad appears at the first arena request of a round; what `turnNo`/`roundId` look like
   before and between rounds (breaks) is not documented.
10. **"Active participant" consequences.** The docs define it but do not say what being (in)active gives or costs.
    Also unclear whether 500 cells is a team total or per mouse.
11. **Equipment swap.** The docs say a swap can be given in the same turn, but the spec has no field and says items
    are picked up only into empty slots. Assume no swap; a dropped or replaced item is not described.
12. **Logs volume.** "Recent messages" has no stated size or window; a long round may truncate old events.
13. **Doc vs spec drift.** Docs mention `trapEvents`; spec does not. Organizers may change rules during the game.

14. **Boosted dash range.** The base range became 11, which used to be the boosted value. The new boosted range and
    the cheese cost (`dash.boostCost`) are not announced; read them off `moves[]` or the news.

## Assumptions to verify

Each row: assumption, then a server request or measurement that checks it. Do all of this on the test server first.

| # | Assumption | How to verify |
|---|------------|---------------|
| A1 | Auth header `X-Auth-Token` works (docs and spec agree) | `GET /api/arena` or `/api/rounds` with the token: 200; without it: 400 `errCode 1` |
| A2 | The same token works on test and prod | Same call against both domains |
| A3 | Plain `http://` works and is faster | Time 20 calls over `http` and `https`, compare |
| A4 | Tick is 1.5 s and `nextTurnIn` counts down to the next turn | Poll `GET /api/arena` a few times, log `turnNo` and `nextTurnIn`, record with `DATS_RECORD_PATH` |
| A5 | Rate-limit overflow returns 429 (gateway error body) | Short burst of 5 quick GETs; record status, body and headers |
| A6 | `up` means `-Y` (or `+Y`) | Send `facing: "up"` for one mouse; check `facing` in the next arena; then move one step and compare coordinates |
| A7 | (Resolved by spec) a second POST in the same turn is ignored with an `errors` entry | Confirm: two different commands in one turn; `moves[]` must show the first one |
| A8 | A stale `turnNo` is rejected; check status code and body | POST with `turnNo - 1`; record the response |
| A9 | Empty `mice: []` is accepted (everybody waits) | POST with an empty list |
| A10 | `recall` works at top level; find the real threshold | Test round only, when mice are few: send `recall: true`, read `errors` and `moves[]` |
| A11 | `path` with the start cell included is rejected or gets truncated | Send a path starting from the current cell, read `errors`/`moves[]`/logs |
| A12 | Round length matches `900 turns` | Watch `turnNo` at the end of a test round vs `endAt` from `/api/rounds` |
| A13 | Dash geometry (unclear point 3) | Dash at a visible enemy straight ahead, then one needing a turn; read `moves[]` `reason` and logs |
| A14 | 500+ cells per round is cheap to satisfy | Count total path length in the recorded run |
| A15 | Evacuation needs the turn to end on `evacuationCells` | Send a mouse through the zone, then one that stops on it; compare |

Probe status. Verified on the test server: A1, A4, A6, A7, A8, A9, A11. Still open: A2, A3, A5, A10, A12, A13,
A14, A15 (A3: http vs https latency was not measured; A5: no 429 seen yet).

## Numbers at a glance

| Item | Value |
|------|-------|
| Squad | 7 mice (news of 2026-12-12), 100 HP each |
| Turn / round (planned) | 1.5 s / 900 turns |
| Request limit | 3 per second per token |
| Normal move | 8 steps (news of 2026-12-12; +2 with boots) |
| Dash | range 11 (news of 2026-12-12; boosted range unknown, +2 boots), cooldown 4 turns |
| Damage | front 20, side 30, back 50 |
| Heal | 50 HP per cheese |
| Capacity | 5 coins, 2 cheese (+2 each with belt) |
| Start zone grace | 10 turns, then 10% max HP per turn |
| Post-exit immunity | 8 turns (news of 2026-12-12) or until first attack |
| Respawn delay | 5 turns |
| Trap cooldown | active again at N+6 |
| Hatch / ball | 50% / 75% of max HP |
| Teleport radius | 10 |
| Ball speed | 6 cells per turn |
| Score | +15 per coin, +1 per evacuated mouse, +1 per kill, loss penalty ceil(S*0.005*L) |
