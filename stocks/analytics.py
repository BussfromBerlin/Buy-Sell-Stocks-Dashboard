"""Full indicator analytics for dashboard tickers and Head-of-Staff EOD."""

from __future__ import annotations

from stocks.feed import Bar
from stocks.indicators import (
    ANALYTICS_TRIX_PERIODS,
    ICHIMOKU_DISPLACEMENT,
    accumulation_distribution,
    ema,
    ichimoku_series,
    rsi_wilder,
    trix_series,
    tsi_series,
)

ANALYTICS_VERSION = 1


def _last_finite(series: list[float | None]) -> tuple[int | None, float | None]:
    for i in range(len(series) - 1, -1, -1):
        if series[i] is not None:
            return i, series[i]
    return None, None


def _ichimoku_position(
    close: float,
    senkou_a: float | None,
    senkou_b: float | None,
) -> str | None:
    if senkou_a is None or senkou_b is None:
        return None
    top = max(senkou_a, senkou_b)
    bottom = min(senkou_a, senkou_b)
    if close > top:
        return "above_cloud"
    if close < bottom:
        return "below_cloud"
    return "inside_cloud"


def _slope(values: list[float | None], lookback: int = 4) -> float | None:
    idx, last = _last_finite(values)
    if idx is None or last is None or idx < lookback:
        return None
    prior = values[idx - lookback]
    if prior is None or prior == 0:
        return None
    return (last - prior) / abs(prior) * 100.0


def _price_slope(closes: list[float], lookback: int = 4) -> float | None:
    if len(closes) <= lookback:
        return None
    last = closes[-1]
    prior = closes[-1 - lookback]
    if prior == 0:
        return None
    return (last - prior) / abs(prior) * 100.0


def frame_snapshot(bars: list[Bar], interval: str) -> dict | None:
    """Latest indicator readings for one OHLCV series (weekly or daily)."""
    if not bars:
        return None
    highs = [bar.high for bar in bars]
    lows = [bar.low for bar in bars]
    closes = [bar.close for bar in bars]
    volumes = [bar.volume for bar in bars]
    last = bars[-1]

    ema200 = ema(closes, 200)
    ichi = ichimoku_series(highs, lows, closes)
    rsi = rsi_wilder(closes)
    tsi, tsi_signal = tsi_series(closes)
    trix = {str(p): trix_series(closes, p) for p in ANALYTICS_TRIX_PERIODS}
    ad = accumulation_distribution(highs, lows, closes, volumes)

    i = len(bars) - 1
    ema_val = ema200[i]
    price_vs_ema: str | None = None
    if ema_val is not None:
        if last.close > ema_val:
            price_vs_ema = "above"
        elif last.close < ema_val:
            price_vs_ema = "below"
        else:
            price_vs_ema = "at"

    cloud = _ichimoku_position(last.close, ichi["senkouA"][i], ichi["senkouB"][i])
    rsi_val = rsi[i]
    rsi_zone: str | None = None
    if rsi_val is not None:
        if rsi_val >= 70:
            rsi_zone = "overbought"
        elif rsi_val <= 30:
            rsi_zone = "oversold"
        else:
            rsi_zone = "neutral"

    tsi_val = tsi[i]
    tsi_sign: str | None = None
    if tsi_val is not None:
        tsi_sign = "positive" if tsi_val > 0 else "negative" if tsi_val < 0 else "flat"

    trix_vals = {key: series[i] for key, series in trix.items()}
    trix_stack: str | None = None
    t3, t5, t16 = trix_vals.get("3"), trix_vals.get("5"), trix_vals.get("16")
    if None not in (t3, t5, t16):
        if t3 > t5 > t16:
            trix_stack = "bull_stack"
        elif t3 < t5 < t16:
            trix_stack = "bear_stack"
        else:
            trix_stack = "mixed"

    ad_val = ad[i]
    ad_slope = _slope(ad)
    price_chg = _price_slope(closes)
    ad_vs_price: str | None = None
    if ad_slope is not None and price_chg is not None:
        if ad_slope > 0 and price_chg < 0:
            ad_vs_price = "accumulation_on_decline"
        elif ad_slope < 0 and price_chg > 0:
            ad_vs_price = "distribution_on_rally"
        elif ad_slope > 0:
            ad_vs_price = "accumulation"
        elif ad_slope < 0:
            ad_vs_price = "distribution"
        else:
            ad_vs_price = "flat"

    return {
        "interval": interval,
        "asOf": last.date,
        "ohlc": {
            "open": round(last.open, 4),
            "high": round(last.high, 4),
            "low": round(last.low, 4),
            "close": round(last.close, 4),
            "volume": round(last.volume, 2),
        },
        "indicators": {
            "ema200": None if ema_val is None else round(ema_val, 4),
            "ichimoku": {
                "tenkan": None if ichi["tenkan"][i] is None else round(ichi["tenkan"][i], 4),
                "kijun": None if ichi["kijun"][i] is None else round(ichi["kijun"][i], 4),
                "senkouA": None if ichi["senkouA"][i] is None else round(ichi["senkouA"][i], 4),
                "senkouB": None if ichi["senkouB"][i] is None else round(ichi["senkouB"][i], 4),
                "chikou": None if ichi["chikou"][i] is None else round(ichi["chikou"][i], 4),
                "displacement": ICHIMOKU_DISPLACEMENT,
            },
            "rsi14": None if rsi_val is None else round(rsi_val, 4),
            "tsi": {
                "value": None if tsi_val is None else round(tsi_val, 4),
                "signal": None if tsi_signal[i] is None else round(tsi_signal[i], 4),
            },
            "trix": {key: None if val is None else round(val, 4) for key, val in trix_vals.items()},
            "accumDist": None if ad_val is None else round(ad_val, 2),
            "accumDistSlopePct4": None if ad_slope is None else round(ad_slope, 4),
        },
        "readings": {
            "priceVsEma200": price_vs_ema,
            "ichimokuCloud": cloud,
            "rsiZone": rsi_zone,
            "tsiSign": tsi_sign,
            "trixStack": trix_stack,
            "accumDistVsPrice": ad_vs_price,
        },
    }


def eod_bullets(weekly: dict | None, daily: dict | None) -> list[str]:
    """Narrative bullets for Head-of-Staff (brief § EOD narrative)."""
    bullets: list[str] = []
    frame = weekly or daily
    if not frame:
        return ["No price history for indicator analytics."]

    def add_trend(label: str, snap: dict | None) -> None:
        if not snap:
            return
        r = snap["readings"]
        ind = snap["indicators"]
        close = snap["ohlc"]["close"]
        ema_v = ind["ema200"]
        if ema_v is not None and r["priceVsEma200"]:
            bullets.append(
                f"{label}: close {close} is {r['priceVsEma200']} EMA200 ({ema_v})."
            )
        cloud = r.get("ichimokuCloud")
        if cloud:
            bullets.append(f"{label} Ichimoku: price is {cloud.replace('_', ' ')}.")

    def add_momentum(label: str, snap: dict | None) -> None:
        if not snap:
            return
        r = snap["readings"]
        ind = snap["indicators"]
        if ind["rsi14"] is not None:
            bullets.append(f"{label} RSI14 {ind['rsi14']} ({r.get('rsiZone') or 'n/a'}).")
        if ind["tsi"]["value"] is not None:
            bullets.append(
                f"{label} TSI {ind['tsi']['value']} (signal {ind['tsi']['signal']}, {r.get('tsiSign')})."
            )
        trix = ind["trix"]
        if all(trix.get(k) is not None for k in ("3", "5", "16")):
            bullets.append(
                f"{label} TRIX 3/5/16: {trix['3']} / {trix['5']} / {trix['16']} ({r.get('trixStack')})."
            )

    def add_flow(label: str, snap: dict | None) -> None:
        if not snap:
            return
        ind = snap["indicators"]
        r = snap["readings"]
        if ind["accumDist"] is not None:
            bullets.append(
                f"{label} A/D {ind['accumDist']}: {r.get('accumDistVsPrice') or 'slope n/a'}."
            )

    add_trend("Weekly trend", weekly)
    add_momentum("Weekly momentum", weekly)
    add_flow("Weekly money flow", weekly)
    if daily:
        add_trend("Daily trend", daily)
        add_momentum("Daily momentum", daily)
        add_flow("Daily money flow", daily)
    return bullets


def ticker_analytics(ticker: str, daily: list[Bar], weekly: list[Bar]) -> dict:
    weekly_snap = frame_snapshot(weekly, "1wk")
    daily_snap = frame_snapshot(daily, "1d")
    missing = weekly_snap is None and daily_snap is None
    return {
        "ticker": ticker,
        "missing": missing,
        "weekly": weekly_snap,
        "daily": daily_snap,
        "eodBullets": eod_bullets(weekly_snap, daily_snap),
    }


def build_indicator_analytics(
    tickers: list[str],
    frames: dict[tuple[str, str], list[Bar]],
    yahoo_for,
) -> dict:
    """Payload shape documented in Project store docs/stocks-dashboard-indicator-api.md."""
    rows = []
    for ticker in tickers:
        yahoo = yahoo_for(ticker)
        rows.append(
            ticker_analytics(
                ticker,
                frames.get((yahoo, "1d"), []),
                frames.get((yahoo, "1wk"), []),
            )
        )
    return {
        "version": ANALYTICS_VERSION,
        "tickers": rows,
    }