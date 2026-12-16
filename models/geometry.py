"""Grid geometry shared by the parsers and the strategies."""

Point = tuple[int, int]

# `down` (+Y), `left` (-X) and `right` (+X) were seen on the test server; `up` (-Y) is the
# opposite of `down`. See GAME_RULES.md ("Observed on the test server").
FACING_DELTA: dict[str, Point] = {
    "up": (0, -1),
    "down": (0, 1),
    "left": (-1, 0),
    "right": (1, 0),
}
_NEIGHBOUR_DELTAS = tuple(FACING_DELTA.values())  # up, down, left, right


def step(point: Point, facing: str) -> Point:
    """The cell one step from `point` along `facing`."""
    try:
        dx, dy = FACING_DELTA[facing]
    except KeyError:
        raise ValueError(f"unknown facing: {facing!r}") from None
    return (point[0] + dx, point[1] + dy)


def neighbours(point: Point) -> tuple[Point, ...]:
    """The four side-adjacent cells."""
    x, y = point
    return tuple((x + dx, y + dy) for dx, dy in _NEIGHBOUR_DELTAS)


def manhattan(a: Point, b: Point) -> int:
    """Grid distance without diagonals."""
    return abs(a[0] - b[0]) + abs(a[1] - b[1])
