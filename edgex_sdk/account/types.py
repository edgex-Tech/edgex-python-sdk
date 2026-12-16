from enum import Enum

from ..order.types import FillType, PositionSide


class PositionMode(str, Enum):
    ONE_WAY = "ONE_WAY"
    HEDGE = "HEDGE"

    def __str__(self) -> str:
        return self.value


__all__ = [
    "PositionMode",
    "PositionSide",
    "FillType",
]
