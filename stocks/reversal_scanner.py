"""VisserLabs/Nison-style reversal scan — parity with Reversal-Scanner ``scanner.ts`` / nison_scanner.py."""

from __future__ import annotations

import math
from dataclasses import dataclass

from stocks.feed import Bar

RSI_LEN = 14
RSI_LOW = 35
RSI_HIGH = 65
RSI_LOOKBACK = 3
TREND_LEN = 5
LONG_BODY_MULT = 1.0
DOJI_PCT = 0.1
TWEEZER_TOL = 0.0015

TIER: dict[str, int] = {
    "Bullish Engulfing": 3,
    "Bearish Engulfing": 3,
    "Morning Star": 3,
    "Morning Doji Star": 3,
    "Evening Star": 3,
    "Evening Doji Star": 3,
    "Piercing Line": 2,
    "Dark Cloud Cover": 2,
    "Hammer": 2,
    "Shooting Star": 2,
    "Bullish Harami Cross": 2,
    "Bearish Harami Cross": 2,
    "Tweezer Bottom": 1,
    "Tweezer Top": 1,
    "Bullish Harami": 1,
    "Bearish Harami": 1,
    "Inverted Hammer": 1,
    "Hanging Man": 1,
    "Dragonfly Doji": 1,
    "Gravestone Doji": 1,
}

_TWO_BAR = {
    "Bullish Engulfing",
    "Bearish Engulfing",
    "Piercing Line",
    "Dark Cloud Cover",
    "Bullish Harami",
    "Bearish Harami",
    "Bullish Harami Cross",
    "Bearish Harami Cross",
    "Tweezer Bottom",
    "Tweezer Top",
}


@dataclass(frozen=True)
class ReversalSignal:
    date: str
    pattern: str
    direction: str
    tier: int


def _ewm_wilder(values: list[float], period: int) -> list[float]:
    """pandas ewm(alpha=1/n, adjust=False, min_periods=n) — matches scanner.ts."""
    alpha = 1.0 / period
    out: list[float] = [math.nan] * len(values)
    y = math.nan
    count = 0
    for t, v in enumerate(values):
        if not math.isnan(v):
            y = v if math.isnan(y) else (1 - alpha) * y + alpha * v
            count += 1
        if count >= period:
            out[t] = y
    return out


def rsi_series(closes: list[float], period: int = RSI_LEN) -> list[float]:
    up: list[float] = []
    dn: list[float] = []
    for t, c in enumerate(closes):
        d = math.nan if t == 0 else c - closes[t - 1]
        up.append(math.nan if math.isnan(d) else max(d, 0.0))
        dn.append(math.nan if math.isnan(d) else -min(d, 0.0))
    au = _ewm_wilder(up, period)
    ad = _ewm_wilder(dn, period)
    out: list[float] = []
    for a, b in zip(au, ad):
        if math.isnan(a) or math.isnan(b) or b == 0:
            out.append(math.nan)
        else:
            out.append(100.0 - 100.0 / (1.0 + a / b))
    return out


def _nan_min(xs: list[float]) -> float:
    vals = [x for x in xs if not math.isnan(x)]
    return math.nan if not vals else min(vals)


def _nan_max(xs: list[float]) -> float:
    vals = [x for x in xs if not math.isnan(x)]
    return math.nan if not vals else max(vals)


class _Ctx:
    __slots__ = ("o", "h", "l", "c", "body", "rng", "upper", "lower", "avg_body", "white", "black", "doji")

    def __init__(self, bars: list[Bar]) -> None:
        self.o = [b.open for b in bars]
        self.h = [b.high for b in bars]
        self.l = [b.low for b in bars]
        self.c = [b.close for b in bars]
        self.body = [abs(c - o) for c, o in zip(self.c, self.o)]
        self.rng = [max(h - lo, 1e-9) for h, lo in zip(self.h, self.l)]
        self.upper = [h - max(o, c) for h, o, c in zip(self.h, self.o, self.c)]
        self.lower = [min(o, c) - lo for lo, o, c in zip(self.l, self.o, self.c)]
        self.avg_body: list[float] = []
        for k, _ in enumerate(self.body):
            if k < 9:
                self.avg_body.append(math.nan)
            else:
                self.avg_body.append(sum(self.body[k - 9 : k + 1]) / 10.0)
        self.white = [c > o for c, o in zip(self.c, self.o)]
        self.black = [c < o for c, o in zip(self.c, self.o)]
        self.doji = [b <= DOJI_PCT * r for b, r in zip(self.body, self.rng)]


def _patterns_on(x: _Ctx, i: int) -> list[tuple[str, str]]:
    o, h, l, c = x.o, x.h, x.l, x.c
    body, rng, upper, lower = x.body, x.rng, x.upper, x.lower
    avg_body = x.avg_body
    white, black, doji = x.white, x.black, x.doji

    def long_body(k: int) -> bool:
        return (
            k >= 1
            and not math.isnan(avg_body[k - 1])
            and body[k] >= LONG_BODY_MULT * avg_body[k - 1]
        )

    def small_body(k: int) -> bool:
        return (
            k >= 1
            and not math.isnan(avg_body[k - 1])
            and body[k] <= 0.5 * avg_body[k - 1]
        )

    def downtrend(k: int) -> bool:
        return k - TREND_LEN >= 0 and c[k] < c[k - TREND_LEN]

    def uptrend(k: int) -> bool:
        return k - TREND_LEN >= 0 and c[k] > c[k - TREND_LEN]

    found: list[tuple[str, str]] = []
    p, q = i - 1, i - 2

    hammer_shape = (
        lower[i] >= 2 * body[i]
        and upper[i] <= 0.3 * max(body[i], 0.1 * rng[i])
        and not doji[i]
    )
    star_shape = (
        upper[i] >= 2 * body[i]
        and lower[i] <= 0.3 * max(body[i], 0.1 * rng[i])
        and not doji[i]
    )
    if hammer_shape and downtrend(p):
        found.append(("Hammer", "bull"))
    if hammer_shape and uptrend(p):
        found.append(("Hanging Man", "bear"))
    if star_shape and uptrend(p):
        found.append(("Shooting Star", "bear"))
    if star_shape and downtrend(p):
        found.append(("Inverted Hammer", "bull"))
    if doji[i] and lower[i] >= 0.6 * rng[i] and downtrend(p):
        found.append(("Dragonfly Doji", "bull"))
    if doji[i] and upper[i] >= 0.6 * rng[i] and uptrend(p):
        found.append(("Gravestone Doji", "bear"))

    if p >= 0:
        if (
            black[p]
            and white[i]
            and o[i] <= c[p]
            and c[i] >= o[p]
            and body[i] > body[p]
            and downtrend(q)
        ):
            found.append(("Bullish Engulfing", "bull"))
        if (
            white[p]
            and black[i]
            and o[i] >= c[p]
            and c[i] <= o[p]
            and body[i] > body[p]
            and uptrend(q)
        ):
            found.append(("Bearish Engulfing", "bear"))
        mid_p = (o[p] + c[p]) / 2
        if (
            black[p]
            and long_body(p)
            and white[i]
            and o[i] < c[p]
            and mid_p < c[i] < o[p]
            and downtrend(q)
        ):
            found.append(("Piercing Line", "bull"))
        if (
            white[p]
            and long_body(p)
            and black[i]
            and o[i] > c[p]
            and o[p] < c[i] < mid_p
            and uptrend(q)
        ):
            found.append(("Dark Cloud Cover", "bear"))
        inside = max(o[i], c[i]) <= max(o[p], c[p]) and min(o[i], c[i]) >= min(o[p], c[p])
        if black[p] and long_body(p) and inside and downtrend(q):
            found.append(("Bullish Harami Cross" if doji[i] else "Bullish Harami", "bull"))
        if white[p] and long_body(p) and inside and uptrend(q):
            found.append(("Bearish Harami Cross" if doji[i] else "Bearish Harami", "bear"))
        if abs(l[i] - l[p]) <= TWEEZER_TOL * l[p] and downtrend(q) and white[i]:
            found.append(("Tweezer Bottom", "bull"))
        if abs(h[i] - h[p]) <= TWEEZER_TOL * h[p] and uptrend(q) and black[i]:
            found.append(("Tweezer Top", "bear"))

    if q >= 0:
        mid_q = (o[q] + c[q]) / 2
        star_low = max(o[p], c[p]) <= c[q]
        star_high = min(o[p], c[p]) >= c[q]
        if (
            black[q]
            and long_body(q)
            and (small_body(p) or doji[p])
            and star_low
            and white[i]
            and c[i] > mid_q
            and downtrend(q - 1)
        ):
            found.append(("Morning Doji Star" if doji[p] else "Morning Star", "bull"))
        if (
            white[q]
            and long_body(q)
            and (small_body(p) or doji[p])
            and star_high
            and black[i]
            and c[i] < mid_q
            and uptrend(q - 1)
        ):
            found.append(("Evening Doji Star" if doji[p] else "Evening Star", "bear"))
    return found


def bullish_reversal_signals(bars: list[Bar]) -> list[ReversalSignal]:
    """All sessions with RSI oversold stretch + bullish candlestick (scanner.ts parity)."""
    n = len(bars)
    if n == 0:
        return []
    x = _Ctx(bars)
    r = rsi_series(x.c)
    dates = [b.date for b in bars]
    out: list[ReversalSignal] = []
    start = max(TREND_LEN + 3, 0)
    for i in range(start, n):
        pats = _patterns_on(x, i)
        if not pats:
            continue
        window = r[max(0, i - RSI_LOOKBACK) : i + 1]
        for name, direction in pats:
            if direction != "bull":
                continue
            if _nan_min(window) >= RSI_LOW:
                continue
            out.append(
                ReversalSignal(
                    date=dates[i],
                    pattern=name,
                    direction=direction,
                    tier=TIER.get(name, 0),
                )
            )
    return out