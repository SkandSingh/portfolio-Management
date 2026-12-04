from dataclasses import dataclass
from math import sqrt
from statistics import mean, stdev


@dataclass(frozen=True)
class Metrics:
    total_return: float
    annual_volatility: float
    sharpe: float | None
    max_drawdown: float


def metrics(nav: list[int]) -> Metrics:
    if not nav or min(nav) <= 0:
        raise ValueError("Metrics require positive NAV observations")
    daily = [after / before - 1 for before, after in zip(nav, nav[1:])]
    sigma = stdev(daily) if len(daily) >= 2 else 0.0
    peak = nav[0]
    drawdown = 0.0
    for value in nav:
        peak = max(peak, value)
        drawdown = max(drawdown, 1 - value / peak)
    return Metrics(nav[-1] / nav[0] - 1, sigma * sqrt(252),
                   mean(daily) / sigma * sqrt(252) if sigma else None, drawdown)
