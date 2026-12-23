"""Display-only Champion × Reversal bullish alignment (±5 calendar days, 5y study parity)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from stocks.feed import Bar
from stocks.pulse_champion_blink import _daily_joint_signals
from stocks.reversal_scanner import bullish_reversal_signals

ALIGN_CALENDAR_DAYS = 5

NOTE_SUFFIX = (
    "Champion×Reversal alignment (display only): {pattern} on {pattern_date}, ±{days_apart}d "
    "— 5y study: joint +26w med ~18% vs ~13% BUY-only (not a gate)."
)


@dataclass(frozen=True)
class AlignmentInfo:
    alignment_active: bool
    pattern_name: str | None
    pattern_date: str | None
    days_apart: int | None
    session: str | None


def calendar_days_apart(a: str, b: str) -> int:
    return abs((date.fromisoformat(a[:10]) - date.fromisoformat(b[:10])).days)


def within_alignment_window(session: str, pattern_date: str, window: int = ALIGN_CALENDAR_DAYS) -> bool:
    return calendar_days_apart(session, pattern_date) <= window


def evaluate_champion_reversal_alignment(daily: list[Bar], weekly: list[Bar]) -> AlignmentInfo:
    """
    Active Champion BUY on the latest session plus a bullish reversal signal within ±5 calendar days.

    Champion uses ``scored_signal(..., tx_ok=False)`` on the latest daily bar (Stocks / book.py parity).
  """
    series = _daily_joint_signals(daily, weekly)
    if not series:
        return AlignmentInfo(False, None, None, None, None)

    session, champion, _pulse = series[-1]
    if champion != "BUY":
        return AlignmentInfo(False, None, None, None, session)

    bulls = bullish_reversal_signals(daily)
    candidates = [s for s in bulls if within_alignment_window(session, s.date)]
    if not candidates:
        return AlignmentInfo(False, None, None, None, session)

    best = min(
        candidates,
        key=lambda s: (
            calendar_days_apart(session, s.date),
            -s.tier,
            -date.fromisoformat(s.date[:10]).toordinal(),
        ),
    )
    apart = calendar_days_apart(session, best.date)
    return AlignmentInfo(True, best.pattern, best.date, apart, session)


def annotate_champion_reversal_alignment_row(
    row: dict,
    daily: list[Bar],
    weekly: list[Bar],
) -> None:
    """Append note text and row CSS when alignment is active (in-place)."""
    info = evaluate_champion_reversal_alignment(daily, weekly)
    if not info.alignment_active:
        row.pop("championReversalAlign", None)
        row.pop("championReversalRowClass", None)
        return

    row["championReversalAlign"] = True
    row["championReversalRowClass"] = "row-champion-reversal-align"
    suffix = NOTE_SUFFIX.format(
        pattern=info.pattern_name,
        pattern_date=info.pattern_date,
        days_apart=info.days_apart,
    )
    base = (row.get("note") or "").strip()
    row["note"] = f"{base} {suffix}".strip()