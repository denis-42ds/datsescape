"""Rolling-ball motion model, fitted to test-server recordings (lane x=415, baseline3)."""

from collections.abc import Callable

from models.arena import Ball
from models.geometry import Point, step

BALL_SPEED = 6
OPPOSITE = {"up": "down", "down": "up", "left": "right", "right": "left"}

IsWall = Callable[[Point], bool]


def advance(
    position: Point, facing: str, steps: int, is_wall: IsWall
) -> tuple[Point, str, list[Point]]:
    """Move a ball `steps` cells along its lane, bouncing off walls.

    A bounce costs no step: when the next cell is a wall the ball turns around and
    enters the cell behind it within the same step. Returns the final position, the
    final facing and the cells entered, in order. An unknown facing leaves the ball in place.
    """
    entered: list[Point] = []
    if facing not in OPPOSITE:
        return position, facing, entered
    for _ in range(steps):
        target = step(position, facing)
        if is_wall(target):
            facing = OPPOSITE[facing]
            target = step(position, facing)
            if is_wall(target):
                break
        position = target
        entered.append(position)
    return position, facing, entered


def ball_sweeps(
    ball: Ball, is_wall: IsWall, turns: int = 1, *, speed: int = BALL_SPEED
) -> list[frozenset[Point]]:
    """Cells the ball touches during each of the next `turns` turns.

    The start cell counts: any crossing of mouse and ball paths within a turn is a hit.
    """
    position, facing = ball.position, ball.facing
    sweeps: list[frozenset[Point]] = []
    for _ in range(turns):
        cells = {position}
        position, facing, entered = advance(position, facing, speed, is_wall)
        cells.update(entered)
        sweeps.append(frozenset(cells))
    return sweeps
