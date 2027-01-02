import unittest
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd

from backend.multibagger_ignition_scanner import (
    evaluate_multibagger_features,
    update_multibagger_ledger,
)

IST_TZ = timezone(timedelta(hours=5, minutes=30))


def _make_synthetic_stage2(
    n_days: int = 260,
    breakout: bool = True,
    rvol_mult: float = 3.5,
    day_gain_pct: float = 5.5,
    nifty_up_6m: float = 0.05,
):
    dates = pd.bdate_range(end="2026-12-31", periods=n_days)
    # Nifty steady mild climb
    n_prices = np.linspace(20000.0, 20000.0 * (1.0 + nifty_up_6m * 2), n_days)
    nifty_df = pd.DataFrame(
        {"Open": n_prices, "High": n_prices * 1.005, "Low": n_prices * 0.995, "Close": n_prices, "Volume": 1e6},
        index=dates,
    )

    # Stock steady Stage-2 climb for first n_days - 22 bars, then tight dry-up 20d box (~6% range)
    base_end = n_days - 22
    trend = np.linspace(100.0, 148.0, base_end)
    box = np.full(22, 146.0) + np.sin(np.linspace(0, 6, 22)) * 2.0  # tight ~2.8% band below 150
    closes = np.concatenate([trend, box])
    highs = closes * 1.01
    lows = closes * 0.99
    opens = closes * 0.998
    vols = np.full(n_days, 1_000_000.0)
    vols[-21:-1] = 750_000.0  # DryUp ratio ~0.75 <= 0.95

    if breakout:
        prev_c = closes[-2]
        new_c = prev_c * (1.0 + day_gain_pct / 100.0)
        closes[-1] = new_c
        opens[-1] = prev_c * 1.002
        lows[-1] = prev_c
        highs[-1] = new_c * 1.003  # Candle close near top >= 0.70
        vols[-1] = vols[-51:-1].mean() * rvol_mult

    df = pd.DataFrame(
        {"Open": opens, "High": highs, "Low": lows, "Close": closes, "Volume": vols},
        index=dates,
    )
    return df, nifty_df


class TestMultibaggerIgnition(unittest.TestCase):
    def test_detects_strict_vcp_ignition_and_rejects_low_rvol(self):
        df_ok, nifty_df = _make_synthetic_stage2(breakout=True, rvol_mult=3.5, day_gain_pct=5.5)
        sig = evaluate_multibagger_features(df_ok, nifty_df)
        self.assertIsNotNone(sig)
        self.assertEqual(sig["status"], "EARLY_IGNITION")
        self.assertGreaterEqual(sig["rvol"], 3.0)
        self.assertLessEqual(sig["volDryRatio"], 0.95)
        self.assertLessEqual(sig["base20Pct"], 16.0)

        # If volume surge is weak (1.5x instead of 3.0x), it stays WATCHLIST ONLY, never EARLY_IGNITION
        df_weak, nifty_df2 = _make_synthetic_stage2(breakout=True, rvol_mult=1.5, day_gain_pct=5.5)
        watch = evaluate_multibagger_features(df_weak, nifty_df2)
        self.assertIsNotNone(watch)
        self.assertEqual(watch["status"], "COILED_WATCH")

    def test_ledger_lifecycle_initial_sl_trail_stop_and_cooldown(self):
        now = datetime(2026, 10, 1, 15, 10, tzinfo=IST_TZ)
        df_ok, nifty_df = _make_synthetic_stage2(breakout=True, rvol_mult=3.5, day_gain_pct=5.5)
        sig = evaluate_multibagger_features(df_ok, nifty_df)
        sig["symbol"] = "KEI"

        trades, summary = update_multibagger_ledger([], [sig], {"KEI": df_ok}, now)
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0]["status"], "OPEN")
        entry_px = trades[0]["entryPrice"]

        # Same symbol cannot re-open while already OPEN or within cooldown
        trades2, _ = update_multibagger_ledger(trades, [sig], {"KEI": df_ok}, now + timedelta(days=5))
        self.assertEqual(len(trades2), 1)

        # Simulate +50% surge -> arms trail, then -26% pull from peak -> TRAIL_STOP win!
        df_surge = df_ok.copy()
        df_surge.iloc[-1, df_surge.columns.get_loc("High")] = entry_px * 1.55
        df_surge.iloc[-1, df_surge.columns.get_loc("Close")] = entry_px * 1.52
        trades, _ = update_multibagger_ledger(trades, [], {"KEI": df_surge}, now + timedelta(days=30))
        self.assertTrue(trades[0]["trailArmed"])
        self.assertEqual(trades[0]["status"], "OPEN")

        df_pull = df_ok.copy()
        df_pull.iloc[-1, df_pull.columns.get_loc("High")] = entry_px * 1.20
        df_pull.iloc[-1, df_pull.columns.get_loc("Close")] = entry_px * 1.14  # <= 1.55 * 0.75 = 1.1625
        trades, summary = update_multibagger_ledger(trades, [], {"KEI": df_pull}, now + timedelta(days=45))
        self.assertEqual(trades[0]["status"], "TRAIL_STOP")
        self.assertGreater(trades[0]["netPnl"], 0.0)
        self.assertEqual(summary["closedTrades"], 1)
        self.assertEqual(summary["winRatePct"], 100.0)


if __name__ == "__main__":
    unittest.main()
