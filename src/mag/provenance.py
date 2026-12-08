"""Числа с меткой происхождения.

Метка показывает, насколько числу можно верить:
``измерено`` (из источника) > ``оценка`` (расчёт по данным) > ``допущение`` (ввёл человек).
Число, рассчитанное из нескольких, получает самую слабую метку.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

MEASURED = "измерено"
ESTIMATED = "оценка"
ASSUMED = "допущение"
NO_DATA = "нет данных"

_RANK = {MEASURED: 3, ESTIMATED: 2, ASSUMED: 1}


def weakest(*labels: str) -> str:
    present = [label for label in labels if label in _RANK]
    if not present:
        return MEASURED
    return min(present, key=_RANK.__getitem__)


def dec(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None or value == "":
        return Decimal(0)
    return Decimal(str(value))


@dataclass(frozen=True)
class Value:
    """Сумма с меткой. ``amount is None`` означает «нет данных», а не ноль."""

    amount: Decimal | None
    label: str = MEASURED

    @classmethod
    def missing(cls) -> Value:
        return cls(None, NO_DATA)

    @property
    def known(self) -> bool:
        return self.amount is not None

    def __add__(self, other: Value) -> Value:
        if not self.known or not other.known:
            return Value.missing()
        return Value(self.amount + other.amount, weakest(self.label, other.label))

    def __sub__(self, other: Value) -> Value:
        if not self.known or not other.known:
            return Value.missing()
        return Value(self.amount - other.amount, weakest(self.label, other.label))

    def scale(self, factor: Decimal) -> Value:
        if not self.known:
            return self
        return Value(self.amount * factor, self.label)

    def ratio(self, other: Value) -> Value:
        if not self.known or not other.known or other.amount == 0:
            return Value.missing()
        return Value(self.amount / other.amount, weakest(self.label, other.label))

    def rounded(self, places: int = 2) -> Decimal | None:
        if self.amount is None:
            return None
        return self.amount.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def total(values: list[Value], empty_label: str = MEASURED) -> Value:
    """Сумма известных значений. Записи без цены не входят в сумму: о них
    сообщает предупреждение отчёта. Недоступный источник обозначается
    отдельно — каналом «нет данных» (см. analysis)."""
    result = Value(Decimal(0), empty_label)
    for value in values:
        if value.known:
            result = result + value
    return result
