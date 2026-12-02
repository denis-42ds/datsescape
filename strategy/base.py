"""Strategy interface: state in, commands out. No network calls allowed here."""

from typing import Protocol, TypeVar

S_contra = TypeVar("S_contra", contravariant=True)
C_co = TypeVar("C_co", covariant=True)


class Strategy(Protocol[S_contra, C_co]):
    """Pure decision function wrapped in an object so it can carry parameters."""

    def decide(self, state: S_contra) -> C_co: ...


class NoopStrategy:
    """Sends nothing. Used until a real strategy exists."""

    def decide(self, state: object) -> None:
        return None
