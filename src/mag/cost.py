"""Цены по дате и себестоимость записей (спецификация margin-report).

Метка цены: поле ``label`` в prices.yaml. По умолчанию цена токена — «измерено»
(прайс провайдера), цена минуты CI и часа — «допущение» (ввёл человек).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from mag.provenance import ASSUMED, MEASURED, Value, dec
from mag.schema import parse_datetime

DEFAULT_LABEL = {"token": MEASURED, "ci_minute": ASSUMED, "hour": ASSUMED, "fx": MEASURED}
MILLION = Decimal(1_000_000)
TOKEN_FIELDS = {
    "input": "input_tokens",
    "output": "output_tokens",
    "cache_read": "cache_read_tokens",
    "cache_write": "cache_write_tokens",
}


def as_date(value: object) -> date | None:
    if value in (None, ""):
        return None
    parsed = parse_datetime(value)
    return parsed.date() if isinstance(parsed, datetime) else parsed


class PriceBook:
    def __init__(self, prices: list[dict]):
        self._prices: dict[tuple, list[tuple[date, Value]]] = defaultdict(list)
        for price in prices:
            kind = price["kind"]
            key = (kind, str(price["key"]), price.get("token_type"))
            label = price.get("label") or DEFAULT_LABEL[kind]
            self._prices[key].append(
                (as_date(price["valid_from"]), Value(dec(price["rub"]), label))
            )
        for versions in self._prices.values():
            versions.sort(key=lambda item: item[0])
        self.missing: dict[tuple, int] = defaultdict(int)

    def lookup(self, kind: str, key: str, on: date | None, token_type: str | None = None):
        versions = self._prices.get((kind, key, token_type))
        if not versions:
            return None
        chosen = None
        for valid_from, value in versions:
            if on is None or valid_from <= on:
                chosen = value
        return chosen

    def token_cost(self, run: dict) -> Value:
        on = as_date(run.get("started_at"))
        if run.get("cost_usd") is not None:
            # Цена, которую посчитал сам провайдер (Multica: cost_usd_ticks), — в рубли по курсу.
            rate = self.lookup("fx", "USD", on)
            if rate is None:
                self.missing[("fx", "USD")] += 1
                return Value.missing()
            return rate.scale(dec(run["cost_usd"]))
        model = str(run.get("model") or "unknown")
        result = Value(Decimal(0), MEASURED)
        for token_type, field in TOKEN_FIELDS.items():
            count = run.get(field) or 0
            if not count:
                continue
            price = self.lookup("token", model, on, token_type)
            if price is None:
                self.missing[("token", model)] += 1
                return Value.missing()
            result = result + price.scale(Decimal(count) / MILLION)
        return result

    def token_breakdown(self, run: dict) -> dict[str, Value]:
        """Стоимость токенов запуска по типам: input, output, cache_read, cache_write, provider."""
        if run.get("cost_usd") is not None:
            return {"provider": self.token_cost(run)}
        on = as_date(run.get("started_at"))
        model = str(run.get("model") or "unknown")
        out = {}
        for token_type, field in TOKEN_FIELDS.items():
            count = run.get(field) or 0
            if count:
                price = self.lookup("token", model, on, token_type)
                out[token_type] = (
                    price.scale(Decimal(count) / MILLION) if price else Value.missing()
                )
        return out

    def ci_cost(self, job: dict) -> Value:
        on = as_date(job.get("started_at"))
        price = self.lookup("ci_minute", str(job.get("runner") or "default"), on)
        if price is None:
            price = self.lookup("ci_minute", "default", on)
        if price is None:
            self.missing[("ci_minute", "default")] += 1
            return Value.missing()
        return price.scale(dec(job.get("duration_s")) / Decimal(60))

    def hour_cost(self, worklog: dict) -> Value:
        on = as_date(worklog.get("date"))
        role = worklog.get("role")
        price = self.lookup("hour", str(role), on) if role else None
        if price is None:
            price = self.lookup("hour", "default", on)
        if price is None:
            self.missing[("hour", str(role or "default"))] += 1
            return Value.missing()
        return price.scale(dec(worklog.get("hours")))

    def warnings(self) -> list[str]:
        names = {"token": "модель", "ci_minute": "минута CI", "hour": "роль", "fx": "курс"}
        return [
            f"Нет цены: {names[kind]} «{key}» — {count} записей не включены в сумму"
            for (kind, key), count in sorted(self.missing.items())
        ]
