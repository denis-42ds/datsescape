from models.arena import Arena, Equipment, Mouse, Pocket
from strategy.base import NoopStrategy
from strategy.greedy import CoinEvacuationStrategy


def test_noop_strategy_returns_no_commands() -> None:
    assert NoopStrategy().decide({"any": "state"}) is None


def make_mouse(
    mouse_id: str,
    position: tuple[int, int],
    *,
    coins: int = 0,
    speed: int = 3,
) -> Mouse:
    return Mouse(
        id=mouse_id,
        position=position,
        facing="right",
        hp=100,
        speed=speed,
        immunity_turns=0,
        dash_cooldown=0,
        pocket=Pocket(coins=coins),
        equipment=Equipment(),
    )


def make_arena(
    mice: tuple[Mouse, ...],
    cells: set[tuple[int, int]],
    *,
    coins: tuple[tuple[int, int], ...] = (),
    exits: set[tuple[int, int]] | None = None,
    walls: set[tuple[int, int]] | None = None,
) -> Arena:
    return Arena(
        round_id="round-1",
        turn_no=10,
        next_turn_in=1.0,
        size=(10, 10),
        mice=mice,
        enemies=(),
        walls=frozenset(walls or set()),
        cells=frozenset(cells),
        coins=coins,
        cheese=(),
        bags=(),
        balls=(),
        evacuation_cells=frozenset(exits or set()),
        moves=(),
    )


def test_collects_nearest_visible_coin() -> None:
    mouse = make_mouse("mouse-1", (1, 1))
    arena = make_arena(
        (mouse,),
        {(1, 1), (2, 1), (3, 1), (1, 2), (1, 3)},
        coins=((3, 1), (1, 3)),
    )

    result = CoinEvacuationStrategy().decide(arena)

    assert result == {
        "roundId": "round-1",
        "turnNo": 10,
        "mice": [{"id": "mouse-1", "path": [[1, 2], [1, 3]]}],
    }


def test_evacuates_mouse_carrying_coins() -> None:
    mouse = make_mouse("mouse-1", (1, 1), coins=2)
    arena = make_arena(
        (mouse,),
        {(1, 1), (2, 1), (3, 1)},
        coins=((2, 1),),
        exits={(3, 1)},
    )

    result = CoinEvacuationStrategy().decide(arena)

    assert result is not None
    assert result["mice"] == [{"id": "mouse-1", "path": [[2, 1], [3, 1]]}]


def test_path_does_not_cross_walls() -> None:
    mouse = make_mouse("mouse-1", (1, 1))
    arena = make_arena(
        (mouse,),
        {(1, 1), (2, 1), (3, 1), (1, 2), (2, 2), (3, 2)},
        coins=((3, 1),),
        walls={(2, 1)},
    )

    result = CoinEvacuationStrategy().decide(arena)

    assert result is not None
    #  assert result["mice"][0]["path"] == [[1, 2], [2, 2], [3, 2], [3, 1]]
    assert result["mice"][0]["path"] == [[1, 2], [2, 2], [3, 2]]


def test_path_is_limited_by_mouse_speed() -> None:
    mouse = make_mouse("mouse-1", (1, 1), speed=2)
    arena = make_arena(
        (mouse,),
        {(1, 1), (2, 1), (3, 1), (4, 1)},
        coins=((4, 1),),
    )

    result = CoinEvacuationStrategy().decide(arena)

    assert result is not None
    assert result["mice"][0]["path"] == [[2, 1], [3, 1]]


def test_explores_when_no_coins_are_visible() -> None:
    mouse = make_mouse("mouse-1", (1, 1))
    arena = make_arena((mouse,), {(1, 1)})

    result = CoinEvacuationStrategy().decide(arena)

    assert result is not None
    assert result["mice"] == [{"id": "mouse-1", "facing": "down"}]


def test_does_not_send_commands_without_mice() -> None:
    arena = make_arena((), set())

    assert CoinEvacuationStrategy().decide(arena) is None


def test_mice_reserve_different_target_cells() -> None:
    mice = (
        make_mouse("mouse-1", (1, 1)),
        make_mouse("mouse-2", (3, 1)),
    )
    arena = make_arena(
        mice,
        {(1, 1), (2, 1), (3, 1)},
        coins=((2, 1),),
    )

    result = CoinEvacuationStrategy().decide(arena)

    assert result is not None
    assert result["mice"] == [
        {"id": "mouse-1", "path": [[2, 1]]},
        {"id": "mouse-2", "facing": "down"},
    ]


def test_explores_toward_center_when_no_coins_are_visible() -> None:
    mouse = make_mouse("mouse-1", (1, 1), speed=3)
    arena = make_arena(
        (mouse,),
        {(1, 1), (2, 1), (3, 1)},
    )

    result = CoinEvacuationStrategy().decide(arena)

    assert result is not None
    assert result["mice"][0]["path"] == [[2, 1], [3, 1]]


def test_does_not_explore_away_from_center() -> None:
    mouse = make_mouse("mouse-1", (5, 5))
    arena = make_arena((mouse,), {(5, 5)})

    assert CoinEvacuationStrategy().decide(arena) is None


def test_turns_clockwise_when_mouse_reaches_frontier() -> None:
    mouse = make_mouse("mouse-1", (1, 1))
    arena = make_arena((mouse,), {(1, 1)})

    result = CoinEvacuationStrategy().decide(arena)

    assert result is not None
    assert result["mice"] == [{"id": "mouse-1", "facing": "down"}]
