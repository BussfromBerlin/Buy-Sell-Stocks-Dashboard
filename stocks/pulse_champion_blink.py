"""Display-only Pulse+Champion rising-edge BUY blink and +26w marker for Stocks rows."""

from __future__ import annotations

import bisect
from datetime import date, timedelta

from stocks.feed import Bar
from stocks.indicators import (
    ADX_PERIOD,
    PULSE_DAILY,
    PULSE_WEEKLY,
    PRODUCTION_DAILY,
    PRODUCTION_WEEKLY,
    cmf_series,
    lightweight_call,
    log_ohlc,
    scored_signal,
    soft_score,
    trix_series,
    wilder_adx,
)
def _session_plus_weeks(session: str, weeks: int = 26) -> str:
    return (date.fromisoformat(session[:10]) + timedelta(weeks=weeks)).isoformat()


def _daily_joint_signals(
    daily: list[Bar], weekly: list[Bar]
) -> list[tuple[str, str, str]]:
    """End-of-day Champion and Pulse labels on each daily session (Stocks / Dash1 parity)."""
    if not daily or not weekly:
        return []

    closes = [bar.close for bar in daily]
    highs = [bar.high for bar in daily]
    lows = [bar.low for bar in daily]
    volumes = [bar.volume for bar in daily]
    dates = [bar.date for bar in daily]

    log_high: list[float | None] = []
    log_low: list[float | None] = []
    log_close: list[float | None] = []
    for bar in daily:
        logged = log_ohlc(bar.high, bar.low, bar.close)
        if logged is None:
            log_high.append(None)
            log_low.append(None)
            log_close.append(None)
        else:
            log_high.append(logged[0])
            log_low.append(logged[1])
            log_close.append(logged[2])

    daily_champion = {p: trix_series(log_close, p) for p in PRODUCTION_DAILY}
    daily_pulse = {p: trix_series(closes, p) for p in PULSE_DAILY}
    adx, _pdi, _mdi = wilder_adx(log_high, log_low, log_close, ADX_PERIOD)
    cmf20 = cmf_series(highs, lows, closes, volumes, 20)

    weekly_closes = [bar.close for bar in weekly]
    weekly_trix = {
        p: trix_series(weekly_closes, p) for p in set(PRODUCTION_WEEKLY + PULSE_WEEKLY)
    }

    week_starts = [bar.date for bar in weekly]
    out: list[tuple[str, str, str]] = []
    from stocks.book import _pulse  # noqa: WPS433 — shared Pulse column definition

    for i, d in enumerate(dates):
        w_idx = bisect.bisect_left(week_starts, d) - 1
        if w_idx < 0:
            continue
        trix2 = weekly_trix[2][w_idx]
        trix5 = weekly_trix[5][w_idx]
        trix7 = weekly_trix[7][w_idx]
        lite = lightweight_call(
            daily_champion[3][i],
            daily_champion[6][i],
            daily_champion[16][i],
        )
        champion = scored_signal(trix2, trix5, adx[i], lite, tx_ok=False) or "WAIT"

        pw = weekly_trix[PULSE_WEEKLY[0]][w_idx]
        w_call = lightweight_call(
            weekly_trix[PULSE_WEEKLY[0]][w_idx],
            weekly_trix[PULSE_WEEKLY[1]][w_idx],
            weekly_trix[PULSE_WEEKLY[2]][w_idx],
        )
        d_call = lightweight_call(
            daily_pulse[2][i],
            daily_pulse[5][i],
            daily_pulse[12][i],
        )
        spread = None
        if trix2 is not None and trix5 is not None:
            spread = trix2 - trix5
        soft = soft_score(adx[i], spread)
        pulse, _note = _pulse(w_call, d_call, pw, cmf20[i], soft)
        out.append((d, champion or "WAIT", pulse or "WAIT"))
    return out


def annotate_pulse_champion_blink_row(
    row: dict,
    daily: list[Bar],
    weekly: list[Bar],
) -> None:
    """Set ``pulseChampionRowClass`` / ``pulseChampionBlink`` on a book row (in-place)."""
    series = _daily_joint_signals(daily, weekly)
    if not series:
        row.pop("pulseChampionRowClass", None)
        row.pop("pulseChampionBlink", None)
        return

    session = series[-1][0]
    prev_both = False
    if len(series) >= 2:
        _pd, pc, pp = series[-2]
        prev_both = pc == "BUY" and pp == "BUY"

    _d, champ, pulse = series[-1]
    both_today = champ == "BUY" and pulse == "BUY"
    rising = both_today and not prev_both

    entry_dates: list[str] = []
    prev = False
    for d, c, p in series:
        both = c == "BUY" and p == "BUY"
        if both and not prev:
            entry_dates.append(d)
        prev = both

    target_26 = _session_plus_weeks(session, 26)
    is_26w = target_26 == session and not rising
    if not is_26w:
        is_26w = any(_session_plus_weeks(ed, 26) == session for ed in entry_dates) and not rising

    blink = "rising" if rising else ("26w" if is_26w else None)
    row["pulseChampionBlink"] = blink
    classes: list[str] = []
    if rising:
        classes.append("row-pulse-champion-buy")
    if is_26w:
        classes.append("pulse-champion-buy-26w")
    if classes:
        row["pulseChampionRowClass"] = " ".join(classes)
    else:
        row.pop("pulseChampionRowClass", None)