import unittest

from stocks.champion_reversal_alignment import (
    ALIGN_CALENDAR_DAYS,
    calendar_days_apart,
    within_alignment_window,
)
from stocks.reversal_scanner import RSI_LOW, _nan_min


class TestChampionReversalAlignment(unittest.TestCase):
    def test_calendar_window_plus_minus_five(self):
        self.assertTrue(within_alignment_window("2024-06-10", "2024-06-15"))
        self.assertTrue(within_alignment_window("2024-06-10", "2024-06-05"))
        self.assertEqual(calendar_days_apart("2024-06-10", "2024-06-15"), 5)
        self.assertFalse(within_alignment_window("2024-06-10", "2024-06-04"))
        self.assertFalse(
            within_alignment_window("2024-06-10", "2024-06-16", window=ALIGN_CALENDAR_DAYS)
        )

    def test_rsi_oversold_threshold_matches_scanner(self):
        self.assertEqual(RSI_LOW, 35)
        self.assertLess(_nan_min([40.0, 36.0, 34.5]), RSI_LOW)


if __name__ == "__main__":
    unittest.main()